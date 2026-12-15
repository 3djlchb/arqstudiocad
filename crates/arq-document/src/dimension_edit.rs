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
//! Dimensions the generator does not make (annotative ones, ones with
//! tolerances, other kinds, dimensional constraints) have no grips and are
//! only moved whole.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::{GeometryError, Point2};

use crate::dimension_block::{generate, is_constraint, line_ends};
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

/// Which points of a dimension an edit moves, and where.
#[derive(Clone, Copy, Debug, Default)]
pub(crate) struct DimensionEdit {
    first: Option<Point2>,
    second: Option<Point2>,
    /// A point the dimension line is to pass through.
    line: Option<Point2>,
    text: Option<Point2>,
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
            _ => {
                return Err(DocumentError::UnsupportedOperation(format!(
                    "a dimension has no grip {index}"
                )));
            }
        }
        Ok(edit)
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
        _ => {
            return Err(DocumentError::UnsupportedOperation(
                "only linear and aligned dimensions are edited by their points yet".to_owned(),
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

impl Document {
    /// Dimension `id`, when the generator makes it again after an edit of
    /// its points: a linear or aligned one, not a dimensional constraint.
    fn editable_dimension(&self, id: EntityId) -> Option<(&EntityType, &Dimension)> {
        let e = self.cad().get_entity(Handle::new(id))?;
        let EntityType::Dimension(dim) = e else {
            return None;
        };
        if !matches!(dim.as_ref(), Dimension::Linear(_) | Dimension::Aligned(_))
            || is_constraint(self.cad(), e)
        {
            return None;
        }
        generate(self.cad(), dim, &dim.base().common.layer)?;
        Some((e, dim))
    }

    /// The grips of dimension `id`, by index (`DIMENSION_FIRST`…), or
    /// `None` when its points are not edited (see the module).
    pub(crate) fn dimension_grip_points(&self, id: EntityId) -> Option<[Point2; 5]> {
        let (_, dim) = self.editable_dimension(id)?;
        let [d1, d2] = line_ends(dim)?;
        let (p1, p2) = match dim {
            Dimension::Linear(l) => (l.first_point, l.second_point),
            Dimension::Aligned(a) => (a.first_point, a.second_point),
            _ => return None,
        };
        let text = dim.base().text_middle_point;
        Some([plan(p1)?, plan(p2)?, plan(d1)?, plan(d2)?, plan(text)?])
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
        let mut e = e.clone();
        let EntityType::Dimension(dim) = &mut e else {
            unreachable!("an editable dimension");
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

    /// Drags grip `index` of dimension `id` to `point` (see the module):
    /// one point moved and the block made again.
    pub fn set_dimension_grip(
        &mut self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<()> {
        let entity = self.dimension_edited(id, &DimensionEdit::grip(index, point)?)?;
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
        let entity = self.dimension_edited(id, &DimensionEdit::grip(index, point)?)?;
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
            .filter(|shape| !matches!(shape, Shape::Point(_) | Shape::Text(_)))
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
