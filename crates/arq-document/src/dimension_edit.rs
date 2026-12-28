//! Dimensions edited by their points (ADR 0059 D5, delivery 3b): their
//! grips and STRETCH, as AutoCAD's.
//!
//! A linear or aligned dimension the generator draws has five grips: the
//! extension lines' origins, the dimension line's ends and its text. An
//! origin moves the measured point, the dimension line kept where it is
//! (a linear one) or as far from the points (an aligned one); a line end
//! moves the dimension line through it; the text moves by DIMTMOVE, the
//! dimension line following it (0), or left where it is (1, with a
//! leader, and 2). STRETCH moves the points inside its window the same
//! way. The dimension's block is made again in the same change.
//!
//! A radius or diameter (delivery 5c, the maintainer's choice of
//! 2026-12-21) has three grips: a radius its center, its arrow and its
//! text, a diameter its two arrows and its text. They keep it on its
//! circle: the text moves where it is put, the arrow following it round
//! the circle, the line always through the center, as the dimension is
//! made; an arrow slides round the circle, its radius kept, the text
//! turning with it; the center moves the whole dimension. STRETCH moves
//! them the same way, the text first.
//!
//! An angular dimension (delivery 6c, the maintainer's choice of
//! 2026-12-21: as AutoCAD) has a grip on each point it measures (by two
//! lines the lines' ends, by three points the two points and the vertex),
//! one on its arc's definition point and one on its text. A measured
//! point moves alone, the arc's point staying where it is, so the sector
//! measured is the one that holds it; the arc's grip moves the arc
//! through it, choosing the sector; the text moves by DIMTMOVE, the arc
//! following it at its distance from the vertex (0), or left where it is
//! (1, 2). STRETCH moves the points inside its window the same way.
//!
//! An annotative linear or aligned dimension has those of the scale it is
//! seen at (ADR 0073 D6): `scale_places` puts its line and its text there
//! alone, and the points it measures at all of its scales.
//!
//! Dimensions the generator does not make (other annotative ones, ones with
//! tolerances, other kinds, dimensional constraints) have no grips and are
//! only moved whole.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::{GeometryError, Point2};

use crate::dimension_block::{generate, generate_at, is_constraint, line_ends};
use crate::dimension_style::{DimensionStyle, overrides};
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// The first extension line's origin, as a dimension grip's index.
pub const DIMENSION_FIRST: usize = 0;
/// The second extension line's origin.
pub const DIMENSION_SECOND: usize = 1;
/// The dimension line's end at the first extension line.
pub const DIMENSION_LINE_FIRST: usize = 2;
/// The dimension line's end at the second extension line.
pub const DIMENSION_LINE_SECOND: usize = 3;
/// The text's middle.
pub const DIMENSION_TEXT: usize = 4;
/// A radius's center.
pub const RADIAL_CENTER: usize = 5;
/// A radius's or diameter's arrow, by its text.
pub const RADIAL_ARROW: usize = 6;
/// A diameter's other arrow, across the circle.
pub const RADIAL_FAR: usize = 7;
/// An angular dimension's arc, at its definition point.
pub const ANGULAR_ARC: usize = 8;
/// An angular dimension's measured points, in the slots of AutoCAD's
/// `AcDbDimAssoc`: by two lines the first line's start and end, then the
/// second's; by three points the first and second points, then the
/// vertex.
pub const ANGULAR_POINTS: [usize; 4] = [9, 10, 11, 12];

/// Which points of a dimension an edit moves, and where.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct DimensionEdit {
    first: Option<Point2>,
    second: Option<Point2>,
    /// A point the dimension line is to pass through.
    line: Option<Point2>,
    text: Option<Point2>,
    /// A radius's or diameter's center, arrow and other arrow.
    center: Option<Point2>,
    arrow: Option<Point2>,
    far: Option<Point2>,
    /// An angular dimension's measured points, by slot, and its arc's.
    angular: [Option<Point2>; 4],
    arc: Option<Point2>,
}

impl DimensionEdit {
    /// The edit grip `index` makes when dragged to `point`.
    fn grip(index: usize, point: Point2) -> DocumentResult<Self> {
        let mut edit = Self::default();
        match index {
            DIMENSION_FIRST => edit.first = Some(point),
            DIMENSION_SECOND => edit.second = Some(point),
            DIMENSION_LINE_FIRST | DIMENSION_LINE_SECOND => edit.line = Some(point),
            DIMENSION_TEXT => edit.text = Some(point),
            RADIAL_CENTER => edit.center = Some(point),
            RADIAL_ARROW => edit.arrow = Some(point),
            RADIAL_FAR => edit.far = Some(point),
            ANGULAR_ARC => edit.arc = Some(point),
            i if ANGULAR_POINTS.contains(&i) => edit.angular[i - ANGULAR_POINTS[0]] = Some(point),
            _ => {
                return Err(DocumentError::UnsupportedOperation(format!(
                    "a dimension has no grip {index}"
                )));
            }
        }
        Ok(edit)
    }

    /// [`DimensionEdit::grip`], refused for a grip `e` does not have.
    pub(crate) fn grip_of(e: &EntityType, index: usize, point: Point2) -> DocumentResult<Self> {
        if let EntityType::Dimension(dim) = e
            && let Some(grips) = grips_of(dim)
            && !grips.iter().any(|(i, _)| *i == index)
        {
            return Err(DocumentError::UnsupportedOperation(format!(
                "this dimension has no grip {index}"
            )));
        }
        Self::grip(index, point)
    }
}

/// `v`'s plan point.
fn plan(v: Vector3) -> Option<Point2> {
    Point2::new(v.x, v.y).ok()
}

/// `v` moved to `p` in plan, its height kept.
fn put(v: &mut Vector3, p: Point2) {
    v.x = p.x();
    v.y = p.y();
}

/// `v` turned a quarter turn counterclockwise, in the XY plane.
fn perpendicular(v: Vector3) -> Vector3 {
    Vector3::new(-v.y, v.x, 0.0)
}

fn degenerate() -> DocumentError {
    DocumentError::Geometry(GeometryError::ZeroLength)
}

/// Gives `dim` the points `edit` moves: a linear dimension's line stays
/// where it is, an aligned one's as far from its points, unless the edit
/// moves it; a moved text is placed where the user put it.
fn apply(dim: &mut Dimension, edit: &DimensionEdit) -> DocumentResult<()> {
    match dim {
        Dimension::Linear(l) => {
            if let Some(p) = edit.first {
                put(&mut l.first_point, p);
            }
            if let Some(p) = edit.second {
                put(&mut l.second_point, p);
            }
            let mut through = l.definition_point;
            if let Some(p) = edit.line {
                put(&mut through, p);
            }
            let u = Vector3::new(l.rotation.cos(), l.rotation.sin(), 0.0);
            l.definition_point = through + u * (l.second_point - through).dot(&u);
            l.base.definition_point = l.definition_point;
            if l.measurement() <= 1e-12 {
                return Err(degenerate());
            }
        }
        Dimension::Aligned(a) => {
            let flat = |v: Vector3| Vector3::new(v.x, v.y, 0.0);
            let across_of = |a: Vector3, b: Vector3| {
                let along = flat(b - a);
                (along.length() > 1e-12).then(|| perpendicular(along.normalize()))
            };
            let old = across_of(a.first_point, a.second_point).ok_or_else(degenerate)?;
            let offset = flat(a.definition_point - a.second_point).dot(&old);
            if let Some(p) = edit.first {
                put(&mut a.first_point, p);
            }
            if let Some(p) = edit.second {
                put(&mut a.second_point, p);
            }
            let across = across_of(a.first_point, a.second_point).ok_or_else(degenerate)?;
            let offset = match edit.line {
                Some(p) => {
                    Vector3::new(p.x() - a.first_point.x, p.y() - a.first_point.y, 0.0).dot(&across)
                }
                None => offset,
            };
            let z = a.definition_point.z;
            a.definition_point = a.second_point + across * offset;
            a.definition_point.z = z;
            a.base.definition_point = a.definition_point;
        }
        Dimension::Radius(_) | Dimension::Diameter(_) => return apply_radial(dim, edit),
        Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_) => apply_angular(dim, edit),
        _ => {
            return Err(DocumentError::UnsupportedOperation(
                "only linear, aligned, radius, diameter and angular dimensions are edited by their points yet".to_owned(),
            ));
        }
    }
    if let Some(p) = edit.text {
        let base = dim.base_mut();
        put(&mut base.text_middle_point, p);
        base.text_user_positioned = true;
    }
    Ok(())
}

/// Gives angular dimension `dim` the points `edit` moves, each alone (see
/// the module): its arc's point stays where it is unless the edit moves
/// it.
fn apply_angular(dim: &mut Dimension, edit: &DimensionEdit) {
    let set = |v: &mut Vector3, p: Option<Point2>| {
        if let Some(p) = p {
            put(v, p);
        }
    };
    let [a, b, c, d] = edit.angular;
    match dim {
        Dimension::Angular3Pt(g) => {
            set(&mut g.first_point, a);
            set(&mut g.second_point, b);
            set(&mut g.angle_vertex, c);
            set(&mut g.definition_point, edit.arc);
            g.base.definition_point = g.definition_point;
        }
        Dimension::Angular2Ln(g) => {
            set(&mut g.first_point, a);
            set(&mut g.second_point, b);
            set(&mut g.angle_vertex, c);
            set(&mut g.definition_point, d);
            g.base.definition_point = g.definition_point;
            set(&mut g.dimension_arc, edit.arc);
        }
        _ => {}
    }
}

/// Angular dimension `dim`'s arc moved to `radius` from the vertex, its
/// point in the same direction.
fn arc_at_radius(dim: &mut Dimension, radius: f64) -> DocumentResult<()> {
    let (v, q) = crate::dimension_block::angular_arc(dim).ok_or_else(degenerate)?;
    let toward = Vector3::new(q.x - v.x, q.y - v.y, 0.0);
    if radius <= 1e-12 || toward.length() <= 1e-12 {
        return Err(degenerate());
    }
    let q = v + toward.normalize() * radius;
    let q = Vector3::new(q.x, q.y, v.z);
    match dim {
        Dimension::Angular3Pt(g) => {
            g.definition_point = q;
            g.base.definition_point = q;
        }
        Dimension::Angular2Ln(g) => g.dimension_arc = q,
        _ => return Err(degenerate()),
    }
    Ok(())
}

/// `v` turned by `angle` radians about `about`, in the XY plane.
fn turned(v: Vector3, about: Vector3, angle: f64) -> Vector3 {
    let (sin, cos) = angle.sin_cos();
    let d = v - about;
    Vector3::new(
        about.x + d.x * cos - d.y * sin,
        about.y + d.x * sin + d.y * cos,
        v.z,
    )
}

/// The direction from `from` to `p` in plan; refused, as a shape that
/// measures nothing, when they meet.
fn toward(from: Vector3, p: Point2) -> DocumentResult<Vector3> {
    let d = Vector3::new(p.x() - from.x, p.y() - from.y, 0.0);
    if d.length() <= 1e-12 * (1.0 + from.x.abs().max(from.y.abs())) {
        return Err(degenerate());
    }
    Ok(d.normalize())
}

/// Gives radius or diameter `dim` the points `edit` moves, on its circle
/// (see the module): the center moves it whole; then a moved text sets
/// the line's direction, else a moved arrow does, the text turning with
/// it.
fn apply_radial(dim: &mut Dimension, edit: &DimensionEdit) -> DocumentResult<()> {
    let r = crate::dimension_block::radial_of(dim).ok_or_else(degenerate)?;
    let (mut c, mut tip) = (r.center, r.tip);
    let mut text = dim.base().text_middle_point;
    if let Some(p) = edit.center {
        let d = Vector3::new(p.x() - c.x, p.y() - c.y, 0.0);
        (c, tip, text) = (c + d, tip + d, text + d);
    }
    let was = tip - c;
    let along = if let Some(p) = edit.text {
        put(&mut text, p);
        toward(c, p)?
    } else if let Some(p) = edit.arrow.or(edit.far) {
        let u = toward(c, p)?;
        let u = if edit.arrow.is_some() { u } else { u * -1.0 };
        let angle = u.y.atan2(u.x) - was.y.atan2(was.x);
        text = turned(text, c, angle);
        u
    } else {
        was * (1.0 / r.radius)
    };
    let tip = c + along * r.radius;
    match dim {
        Dimension::Radius(d) => {
            d.angle_vertex = c;
            d.definition_point = tip;
            d.base.definition_point = tip;
        }
        Dimension::Diameter(d) => {
            d.angle_vertex = tip;
            d.definition_point = c - along * r.radius;
            d.base.definition_point = d.definition_point;
        }
        _ => return Err(degenerate()),
    }
    let base = dim.base_mut();
    base.text_middle_point = text;
    if edit.text.is_some() {
        base.text_user_positioned = true;
    }
    Ok(())
}

/// Moves `dim`'s measured points to `first` and `second`, those given, as
/// an associative dimension follows its objects (ADR 0059 D4): a linear
/// dimension's line moves with the point nearer to it, its shorter
/// extension line keeping its length; an aligned one's stays as far from
/// its points. A text the user placed moves as the line does. Refused for
/// a dimension that would measure nothing.
pub(crate) fn follow(
    dim: &mut Dimension,
    first: Option<Point2>,
    second: Option<Point2>,
) -> DocumentResult<()> {
    let before = line_ends(dim);
    let mut edit = DimensionEdit {
        first,
        second,
        ..DimensionEdit::default()
    };
    if let Dimension::Linear(l) = dim {
        let n = Vector3::new(-l.rotation.sin(), l.rotation.cos(), 0.0);
        let lift = |p: Vector3| (l.definition_point - p).dot(&n);
        let (a, b) = (lift(l.first_point), lift(l.second_point));
        let (from, to) = if a.abs() <= b.abs() {
            (l.first_point, first)
        } else {
            (l.second_point, second)
        };
        if let Some(to) = to {
            let moved = Vector3::new(to.x(), to.y(), from.z) - from;
            edit.line = plan(l.definition_point + n * moved.dot(&n));
        }
    }
    apply(dim, &edit)?;
    let after = line_ends(dim);
    let base = dim.base_mut();
    if base.text_user_positioned
        && let (Some([a0, b0]), Some([a1, b1])) = (before, after)
    {
        let shift = ((a1 - a0) + (b1 - b0)) * 0.5;
        base.text_middle_point = base.text_middle_point + Vector3::new(shift.x, shift.y, 0.0);
    }
    Ok(())
}

/// The direction of `dim`'s dimension line.
fn line_direction(dim: &Dimension) -> Option<Vector3> {
    let [a, b] = line_ends(dim)?;
    let along = Vector3::new(b.x - a.x, b.y - a.y, 0.0);
    (along.length() > 1e-12).then(|| along.normalize())
}

/// The grips of `dim`, each by its index and where it is; none for a kind
/// whose points are not edited.
pub(crate) fn grips_of(dim: &Dimension) -> Option<Vec<(usize, Point2)>> {
    let text = plan(dim.base().text_middle_point)?;
    let (p1, p2) = match dim {
        Dimension::Linear(l) => (l.first_point, l.second_point),
        Dimension::Aligned(a) => (a.first_point, a.second_point),
        Dimension::Radius(r) => {
            return Some(vec![
                (RADIAL_CENTER, plan(r.angle_vertex)?),
                (RADIAL_ARROW, plan(r.definition_point)?),
                (DIMENSION_TEXT, text),
            ]);
        }
        Dimension::Diameter(d) => {
            return Some(vec![
                (RADIAL_ARROW, plan(d.angle_vertex)?),
                (RADIAL_FAR, plan(d.definition_point)?),
                (DIMENSION_TEXT, text),
            ]);
        }
        Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_) => {
            let mut grips: Vec<(usize, Point2)> = angular_points(dim)
                .into_iter()
                .zip(ANGULAR_POINTS)
                .filter_map(|(p, i)| Some((i, plan(p?)?)))
                .collect();
            let (_, arc) = crate::dimension_block::angular_arc(dim)?;
            grips.push((ANGULAR_ARC, plan(arc)?));
            grips.push((DIMENSION_TEXT, text));
            return Some(grips);
        }
        _ => return None,
    };
    let [d1, d2] = line_ends(dim)?;
    Some(vec![
        (DIMENSION_FIRST, plan(p1)?),
        (DIMENSION_SECOND, plan(p2)?),
        (DIMENSION_LINE_FIRST, plan(d1)?),
        (DIMENSION_LINE_SECOND, plan(d2)?),
        (DIMENSION_TEXT, text),
    ])
}

impl Document {
    /// Dimension `id`, when the generator makes it again after an edit of
    /// its points: a linear or aligned one, not a dimensional constraint.
    fn editable_dimension(&self, id: EntityId) -> Option<(&EntityType, &Dimension)> {
        let e = self.cad().get_entity(Handle::new(id))?;
        let EntityType::Dimension(dim) = e else {
            return None;
        };
        if !matches!(
            dim.as_ref(),
            Dimension::Linear(_)
                | Dimension::Aligned(_)
                | Dimension::Radius(_)
                | Dimension::Diameter(_)
                | Dimension::Angular2Ln(_)
                | Dimension::Angular3Pt(_)
        ) || is_constraint(self.cad(), e)
        {
            return None;
        }
        generate(self.cad(), dim, &dim.base().common.layer)?;
        Some((e, dim))
    }

    /// The grips of dimension `id`, each by its index (`DIMENSION_FIRST`…,
    /// `RADIAL_CENTER`…) and where it is, or `None` when its points are
    /// not edited (see the module).
    pub(crate) fn dimension_grip_points(&self, id: EntityId) -> Option<Vec<(usize, Point2)>> {
        let (_, dim) = self.editable_dimension(id)?;
        grips_of(dim)
    }

    /// Dimension `id` as `edit` leaves it, its block not made yet; refused
    /// for one whose points are not edited, or a shape that measures
    /// nothing.
    pub(crate) fn dimension_edited(
        &self,
        id: EntityId,
        edit: &DimensionEdit,
    ) -> DocumentResult<EntityType> {
        let Some((e, _)) = self.editable_dimension(id) else {
            let kind = self
                .entity(id)
                .ok_or(DocumentError::EntityNotFound(id))?
                .kind();
            return Err(DocumentError::NotEditable { id, kind });
        };
        self.dimension_moved(e.clone(), edit, None)
    }

    /// The dimension `e` as `edit` leaves it, its block not made yet: drawn
    /// for the annotation scale of `size`, when it is annotative.
    pub(crate) fn dimension_moved(
        &self,
        mut e: EntityType,
        edit: &DimensionEdit,
        size: Option<f64>,
    ) -> DocumentResult<EntityType> {
        let generate = |cad: &_, dim: &Dimension, layer: &str| match size {
            Some(size) => generate_at(cad, dim, layer, size),
            None => generate(cad, dim, layer),
        };
        let EntityType::Dimension(dim) = &mut e else {
            return Err(degenerate());
        };
        apply(dim, edit)?;
        let base = dim.base();
        let style = DimensionStyle::resolve(
            self.cad(),
            &base.style_name,
            overrides(&base.common.extended_data),
        );
        // A text moved with its line (DIMTMOVE 0): the line goes where the
        // text sits on it, as its style places a text, so that the text's
        // middle is where it was put.
        if let Some(at) = edit.text
            && style.text_movement == 0
            && line_ends(dim).is_some()
        {
            let line = DimensionEdit {
                line: Some(at),
                ..DimensionEdit::default()
            };
            apply(dim, &line)?;
            let layer = dim.base().common.layer.clone();
            let middle = generate(self.cad(), dim, &layer)
                .and_then(|parts| {
                    parts.into_iter().find_map(|p| match p {
                        EntityType::MText(m) => Some(m.insertion_point),
                        _ => None,
                    })
                })
                .zip(line_direction(dim));
            if let Some((middle, u)) = middle {
                let n = perpendicular(u);
                let lift = (at.x() - middle.x) * n.x + (at.y() - middle.y) * n.y;
                let through = Vector3::new(at.x(), at.y(), 0.0) + n * lift;
                let line = DimensionEdit {
                    line: plan(through),
                    ..DimensionEdit::default()
                };
                apply(dim, &line)?;
            }
        }
        // An angle's text moved with its arc (DIMTMOVE 0): the arc goes
        // where the text, at its place round the vertex, sits above it.
        if let Some(at) = edit.text
            && style.text_movement == 0
            && let Some((v, _)) = crate::dimension_block::angular_arc(dim)
        {
            let reach = ((at.x() - v.x).powi(2) + (at.y() - v.y).powi(2)).sqrt();
            arc_at_radius(dim, reach)?;
            let layer = dim.base().common.layer.clone();
            let middle = generate(self.cad(), dim, &layer).and_then(|parts| {
                parts.into_iter().find_map(|p| match p {
                    EntityType::MText(m) => Some(m.insertion_point),
                    _ => None,
                })
            });
            if let Some(m) = middle {
                let lift = ((m.x - v.x).powi(2) + (m.y - v.y).powi(2)).sqrt() - reach;
                arc_at_radius(dim, reach - lift)?;
            }
        }
        if generate(self.cad(), dim, &dim.base().common.layer).is_none() {
            return Err(degenerate());
        }
        Ok(e)
    }

    /// Puts dimension `entity`, an edit of dimension `id`, in its place and
    /// makes its block again.
    pub(crate) fn put_dimension(
        &mut self,
        id: EntityId,
        mut entity: EntityType,
    ) -> DocumentResult<()> {
        let h = Handle::new(id);
        // Written from its fields: the bytes it was read from would say
        // where it was.
        entity.common_mut().raw_record = None;
        let slot = self
            .cad_mut()
            .get_entity_mut(h)
            .ok_or(DocumentError::EntityNotFound(id))?;
        *slot = entity;
        if !self.write_dimension_block(h)? {
            return Err(degenerate());
        }
        self.sync_entity(id);
        Ok(())
    }

    /// The edit grip `index` of dimension `id` makes when dragged to
    /// `point`; refused for a grip its kind does not have.
    fn grip_edit(
        &self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<DimensionEdit> {
        match self.editable_dimension(id) {
            Some((e, _)) => DimensionEdit::grip_of(e, index, point),
            None => DimensionEdit::grip(index, point),
        }
    }

    /// Drags grip `index` of dimension `id` to `point` (see the module):
    /// one point moved and the block made again.
    pub fn set_dimension_grip(
        &mut self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<()> {
        if self.set_grip_where_seen(id, index, point)?.is_some() {
            return Ok(());
        }
        let entity = self.dimension_edited(id, &self.grip_edit(id, index, point)?)?;
        self.put_dimension(id, entity)
    }

    /// What dimension `id` draws with grip `index` at `point`, for the
    /// grip's preview: its definition points and texts' boxes left out.
    pub fn dimension_grip_shapes(
        &self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<Vec<Shape>> {
        if let Some(shapes) = self.grip_shapes_where_seen(id, index, point)? {
            return Ok(shapes);
        }
        let entity = self.dimension_edited(id, &self.grip_edit(id, index, point)?)?;
        Ok(self.dimension_entity_shapes(&entity))
    }

    /// What dimension `entity` draws, made by the generator, for a
    /// preview: the block it names was made before the edit.
    pub(crate) fn dimension_entity_shapes(&self, entity: &EntityType) -> Vec<Shape> {
        let mut entity = entity.clone();
        if let EntityType::Dimension(dim) = &mut entity {
            dim.base_mut().block_name.clear();
        }
        self.entity_drawing(&entity)
            .into_iter()
            .map(|item| item.shape)
            .filter(|shape| !matches!(shape, Shape::Point(_) | Shape::Marker(_) | Shape::Text(_)))
            .collect()
    }

    /// STRETCH of dimension `id` by `offset`, its points inside the window
    /// moved: `None` when none is, the whole dimension when its measured
    /// points and line are, otherwise the dimension as it is left.
    pub(crate) fn dimension_stretched(
        &self,
        id: EntityId,
        inside: &dyn Fn(Point2) -> bool,
        offset: arq_geometry::Vector2,
    ) -> DocumentResult<Option<Stretched>> {
        let e = self
            .cad()
            .get_entity(Handle::new(id))
            .ok_or(DocumentError::EntityNotFound(id))?;
        let EntityType::Dimension(dim) = e else {
            return Err(DocumentError::EntityNotFound(id));
        };
        let base = dim.base();
        if let Some(r) = crate::dimension_block::radial_of(dim) {
            return self.radial_stretched(id, dim, &r, inside, offset);
        }
        if matches!(
            dim.as_ref(),
            Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_)
        ) {
            return self.angular_stretched(id, dim, inside, offset);
        }
        let (p1, p2) = match dim.as_ref() {
            Dimension::Linear(l) => (l.first_point, l.second_point),
            Dimension::Aligned(a) => (a.first_point, a.second_point),
            _ => (base.definition_point, base.definition_point),
        };
        let points = [p1, p2, base.definition_point].map(plan);
        let text = plan(base.text_middle_point);
        let within = |p: Option<Point2>| p.is_some_and(inside);
        let measured = points.iter().all(|&p| within(p));
        if measured {
            return Ok(Some(Stretched::Whole));
        }
        if !points.iter().any(|&p| within(p)) && !within(text) {
            return Ok(None);
        }
        let moved = |p: Option<Point2>| -> DocumentResult<Option<Point2>> {
            match p.filter(|&p| inside(p)) {
                Some(p) => Ok(Some(Point2::new(p.x() + offset.x(), p.y() + offset.y())?)),
                None => Ok(None),
            }
        };
        let edit = DimensionEdit {
            first: moved(points[0])?,
            second: moved(points[1])?,
            line: moved(points[2])?,
            text: moved(text)?,
            ..DimensionEdit::default()
        };
        Ok(Some(Stretched::Edited(Box::new(
            self.dimension_edited(id, &edit)?,
        ))))
    }
}

impl Document {
    /// STRETCH of radius or diameter `id`, `r` its points, as
    /// [`Document::dimension_stretched`]: whole when its center, arrows
    /// and text are all inside, otherwise its points inside moved as its
    /// grips move them.
    fn radial_stretched(
        &self,
        id: EntityId,
        dim: &Dimension,
        r: &crate::dimension_block::RadialPoints,
        inside: &dyn Fn(Point2) -> bool,
        offset: arq_geometry::Vector2,
    ) -> DocumentResult<Option<Stretched>> {
        let far = match dim {
            Dimension::Diameter(d) => plan(d.definition_point),
            _ => None,
        };
        let center = plan(r.center).filter(|_| far.is_none());
        let points = [center, plan(r.tip), far, plan(dim.base().text_middle_point)];
        let within = |p: &Option<Point2>| p.is_some_and(inside);
        if points.iter().all(|p| p.is_none() || within(p)) {
            return Ok(Some(Stretched::Whole));
        }
        if !points.iter().any(within) {
            return Ok(None);
        }
        let moved = |p: Option<Point2>| -> DocumentResult<Option<Point2>> {
            match p.filter(|&p| inside(p)) {
                Some(p) => Ok(Some(Point2::new(p.x() + offset.x(), p.y() + offset.y())?)),
                None => Ok(None),
            }
        };
        let edit = DimensionEdit {
            center: moved(points[0])?,
            arrow: moved(points[1])?,
            far: moved(points[2])?,
            text: moved(points[3])?,
            ..DimensionEdit::default()
        };
        Ok(Some(Stretched::Edited(Box::new(
            self.dimension_edited(id, &edit)?,
        ))))
    }
}

/// Angular dimension `dim`'s measured points, in the slots of
/// [`ANGULAR_POINTS`].
fn angular_points(dim: &Dimension) -> [Option<Vector3>; 4] {
    match dim {
        Dimension::Angular2Ln(g) => [
            Some(g.first_point),
            Some(g.second_point),
            Some(g.angle_vertex),
            Some(g.definition_point),
        ],
        Dimension::Angular3Pt(g) => [
            Some(g.first_point),
            Some(g.second_point),
            Some(g.angle_vertex),
            None,
        ],
        _ => [None; 4],
    }
}

impl Document {
    /// STRETCH of angular dimension `id`, as [`Document::dimension_stretched`]:
    /// whole when its measured points and its arc's are all inside,
    /// otherwise its points inside moved as its grips move them.
    fn angular_stretched(
        &self,
        id: EntityId,
        dim: &Dimension,
        inside: &dyn Fn(Point2) -> bool,
        offset: arq_geometry::Vector2,
    ) -> DocumentResult<Option<Stretched>> {
        let points = angular_points(dim).map(|p| p.and_then(plan));
        let arc = crate::dimension_block::angular_arc(dim).and_then(|(_, q)| plan(q));
        let text = plan(dim.base().text_middle_point);
        let within = |p: &Option<Point2>| p.is_some_and(inside);
        let measured = points.iter().chain([&arc]).filter(|p| p.is_some());
        if measured.clone().all(within) {
            return Ok(Some(Stretched::Whole));
        }
        if !measured.clone().any(within) && !within(&text) {
            return Ok(None);
        }
        let moved = |p: Option<Point2>| -> DocumentResult<Option<Point2>> {
            match p.filter(|&p| inside(p)) {
                Some(p) => Ok(Some(Point2::new(p.x() + offset.x(), p.y() + offset.y())?)),
                None => Ok(None),
            }
        };
        let edit = DimensionEdit {
            angular: [
                moved(points[0])?,
                moved(points[1])?,
                moved(points[2])?,
                moved(points[3])?,
            ],
            arc: moved(arc)?,
            text: moved(text)?,
            ..DimensionEdit::default()
        };
        Ok(Some(Stretched::Edited(Box::new(
            self.dimension_edited(id, &edit)?,
        ))))
    }
}

/// What STRETCH does to a dimension with points inside its window.
pub(crate) enum Stretched {
    /// Moved whole.
    Whole,
    /// Left as this.
    Edited(Box<EntityType>),
}

#[cfg(test)]
#[path = "dimension_edit_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "dimension_radial_edit_tests.rs"]
mod radial_tests;

#[cfg(test)]
#[path = "dimension_angular_edit_tests.rs"]
mod angular_tests;
