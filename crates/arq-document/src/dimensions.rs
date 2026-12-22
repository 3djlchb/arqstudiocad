//! Dimensions made and edited (ADR 0059 D2, D5, D6; delivery 3a): a
//! linear or aligned dimension made from two points and where its line
//! goes, its block written as AutoCAD writes it, and the dimensions of a
//! drawing moved, turned, mirrored, scaled, copied and exploded.
//!
//! A dimension the generator makes (`dimension_block`) is made again
//! after each edit; one it does not make yet (an annotative one, one with
//! tolerances, another kind) is carried with the block it has, and is not
//! scaled (the maintainer's choice, 2026-12-14): its measurement and text
//! would no longer agree.

use acadrust::entities::{
    Dimension, DimensionAligned, DimensionAngular2Ln, DimensionAngular3Pt, DimensionDiameter,
    DimensionLinear, DimensionRadius,
};
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::{Point2, Transform2};

use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// What DIMLINEAR and DIMALIGNED make: the two points measured, a point
/// the dimension line passes through, and its text.
#[derive(Clone, Debug, PartialEq)]
pub struct DimensionSpec {
    /// Aligned with the two points (DIMALIGNED); otherwise linear, its line
    /// at `rotation`.
    pub aligned: bool,
    /// The first extension line's origin.
    pub first: Point2,
    /// The second extension line's origin.
    pub second: Point2,
    /// A point the dimension line passes through.
    pub location: Point2,
    /// A linear dimension's line direction, radians: 0 horizontal, π/2
    /// vertical, or any.
    pub rotation: f64,
    /// The text instead of the measurement; `<>` stands for it, a single
    /// space shows none.
    pub text: Option<String>,
    /// The text's angle, radians, when the user gave one.
    pub text_angle: Option<f64>,
}

/// What DIMRADIUS and DIMDIAMETER make (ADR 0059 delivery 5b): the arc or
/// circle measured, where the text goes, and the text; its arrow is where
/// the line from the center toward the text meets the circle.
#[derive(Clone, Debug, PartialEq)]
pub struct RadialDimensionSpec {
    /// The diameter (DIMDIAMETER); otherwise the radius.
    pub diameter: bool,
    /// The arc's or circle's center.
    pub center: Point2,
    /// Its radius.
    pub radius: f64,
    /// Where the text goes.
    pub location: Point2,
    /// The text instead of the measurement; `<>` stands for it, a single
    /// space shows none.
    pub text: Option<String>,
    /// The text's angle, radians, when the user gave one.
    pub text_angle: Option<f64>,
}

/// What an angular dimension measures (ADR 0059 delivery 6b).
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum AngularMeasured {
    /// The angle between two lines, each by its start and end.
    Lines {
        /// The first line's start and end.
        first: [Point2; 2],
        /// The second line's start and end.
        second: [Point2; 2],
    },
    /// The angle at `vertex` from `first` to `second`: three points, an
    /// arc (its center and ends) or a circle (its center and two points).
    Points {
        /// The angle's vertex.
        vertex: Point2,
        /// A point on the angle's first side.
        first: Point2,
        /// A point on the angle's second side.
        second: Point2,
    },
}

/// What DIMANGULAR makes (ADR 0059 delivery 6b): what it measures, where
/// its arc goes, and its text. The arc goes through `location` over the
/// sector that holds it; with `quadrant`, over the sector that holds that
/// point instead, at `location`'s distance from the vertex, its text at
/// `location` when that lies outside (AutoCAD's Quadrant option).
#[derive(Clone, Debug, PartialEq)]
pub struct AngularDimensionSpec {
    /// What it measures.
    pub measured: AngularMeasured,
    /// Where the dimension arc goes.
    pub location: Point2,
    /// A point in the sector measured, when the user fixed it.
    pub quadrant: Option<Point2>,
    /// The text instead of the measurement; `<>` stands for it, a single
    /// space shows none.
    pub text: Option<String>,
    /// The text's angle, radians, when the user gave one.
    pub text_angle: Option<f64>,
}

impl Document {
    /// The dimension `spec` describes, with the drawing's current dimension
    /// style and the current layer and properties, not yet in the drawing.
    pub(crate) fn dimension_of(&self, spec: &DimensionSpec) -> DocumentResult<Dimension> {
        let finite = [spec.rotation, spec.text_angle.unwrap_or(0.0)];
        if !finite.iter().all(|v| v.is_finite()) {
            return Err(DocumentError::Geometry(
                arq_geometry::GeometryError::NonFinite { what: "angle" },
            ));
        }
        let v = |p: Point2| Vector3::new(p.x(), p.y(), 0.0);
        let (p1, p2, at) = (v(spec.first), v(spec.second), v(spec.location));
        if (p2 - p1).length() <= 1e-12 {
            return Err(DocumentError::UnsupportedOperation(
                "the two points are the same".to_owned(),
            ));
        }
        let dim = if spec.aligned {
            let along = (p2 - p1).normalize();
            let across = Vector3::new(-along.y, along.x, 0.0);
            let offset = across * (at - p1).dot(&across);
            let mut d = DimensionAligned::new(p1, p2);
            d.definition_point = p2 + offset;
            d.base.definition_point = d.definition_point;
            Dimension::Aligned(d)
        } else {
            let u = Vector3::new(spec.rotation.cos(), spec.rotation.sin(), 0.0);
            let mut d = DimensionLinear::rotated(p1, p2, spec.rotation);
            if d.measurement() <= 1e-12 {
                return Err(DocumentError::UnsupportedOperation(
                    "the points measure nothing along that direction".to_owned(),
                ));
            }
            d.definition_point = at + u * (p2 - at).dot(&u);
            d.base.definition_point = d.definition_point;
            Dimension::Linear(d)
        };
        Ok(self.styled(dim, spec.text.clone(), spec.text_angle))
    }

    /// The radius or diameter `spec` describes, as [`Self::dimension_of`].
    pub(crate) fn radial_dimension_of(
        &self,
        spec: &RadialDimensionSpec,
    ) -> DocumentResult<Dimension> {
        let finite = [spec.radius, spec.text_angle.unwrap_or(0.0)];
        if !finite.iter().all(|v| v.is_finite()) {
            return Err(DocumentError::Geometry(
                arq_geometry::GeometryError::NonFinite { what: "radius" },
            ));
        }
        if spec.radius <= 1e-12 {
            return Err(DocumentError::UnsupportedOperation(
                "the radius must be positive".to_owned(),
            ));
        }
        let v = |p: Point2| Vector3::new(p.x(), p.y(), 0.0);
        let (center, at) = (v(spec.center), v(spec.location));
        if (at - center).length() <= 1e-12 * (1.0 + spec.radius) {
            return Err(DocumentError::UnsupportedOperation(
                "the text cannot go at the center".to_owned(),
            ));
        }
        // Toward the text, as AutoCAD's: the arrow where that line meets
        // the circle; a diameter's other end across it.
        let u = (at - center).normalize();
        let tip = center + u * spec.radius;
        let mut dim = if spec.diameter {
            Dimension::Diameter(DimensionDiameter::new(tip, center - u * spec.radius))
        } else {
            let mut d = DimensionRadius::new(center, tip);
            // The base keeps the chord point, as the readers keep it.
            d.base.definition_point = tip;
            Dimension::Radius(d)
        };
        dim.base_mut().text_middle_point = at;
        Ok(self.styled(dim, spec.text.clone(), spec.text_angle))
    }

    /// The angular dimension `spec` describes, as [`Self::dimension_of`].
    pub(crate) fn angular_dimension_of(
        &self,
        spec: &AngularDimensionSpec,
    ) -> DocumentResult<Dimension> {
        if !spec.text_angle.unwrap_or(0.0).is_finite() {
            return Err(DocumentError::Geometry(
                arq_geometry::GeometryError::NonFinite { what: "angle" },
            ));
        }
        let v = |p: Point2| Vector3::new(p.x(), p.y(), 0.0);
        let at = v(spec.location);
        let no_angle =
            || DocumentError::UnsupportedOperation("the lines or points make no angle".to_owned());
        // The arc's point: toward the quadrant, else the location, at the
        // location's distance from the vertex.
        let arc = |vertex: Vector3| -> DocumentResult<Vector3> {
            let toward = v(spec.quadrant.unwrap_or(spec.location)) - vertex;
            let radius = (at - vertex).length();
            if toward.length() <= 1e-12 || radius <= 1e-12 {
                return Err(DocumentError::UnsupportedOperation(
                    "the dimension arc cannot go through the vertex".to_owned(),
                ));
            }
            Ok(vertex + toward.normalize() * radius)
        };
        let mut dim = match spec.measured {
            AngularMeasured::Lines { first, second } => {
                let (a1, a2, b1, b2) = (v(first[0]), v(first[1]), v(second[0]), v(second[1]));
                let vertex =
                    crate::dimension_block::lines_meet(a1, a2, b1, b2).ok_or_else(no_angle)?;
                let mut d = DimensionAngular2Ln {
                    first_point: a1,
                    second_point: a2,
                    angle_vertex: b1,
                    definition_point: b2,
                    dimension_arc: arc(vertex)?,
                    ..DimensionAngular2Ln::default()
                };
                d.base.definition_point = b2;
                Dimension::Angular2Ln(d)
            }
            AngularMeasured::Points {
                vertex,
                first,
                second,
            } => {
                let vertex = v(vertex);
                let q = arc(vertex)?;
                let mut d = DimensionAngular3Pt {
                    angle_vertex: vertex,
                    first_point: v(first),
                    second_point: v(second),
                    definition_point: q,
                    ..DimensionAngular3Pt::default()
                };
                d.base.definition_point = q;
                Dimension::Angular3Pt(d)
            }
        };
        if crate::dimension_block::angular_sweep(&dim).is_none() {
            return Err(no_angle());
        }
        // Quadrant: a location outside the sector holds the text.
        if spec.quadrant.is_some() && !crate::dimension_block::angular_contains(&dim, at) {
            let base = dim.base_mut();
            base.text_middle_point = at;
            base.text_user_positioned = true;
        }
        Ok(self.styled(dim, spec.text.clone(), spec.text_angle))
    }

    /// `dim` with the drawing's current dimension style, the current
    /// layer and properties, and its text.
    fn styled(&self, mut dim: Dimension, text: Option<String>, angle: Option<f64>) -> Dimension {
        let base = dim.base_mut();
        base.style_name = self.cad().header.current_dimstyle_name.clone();
        if base.style_name.is_empty() {
            base.style_name = "Standard".to_owned();
        }
        base.set_text_override(text);
        base.text_rotation = angle.unwrap_or(0.0);
        base.common.layer = self.current_layer_uncounted().name().to_owned();
        let EntityType::Dimension(dim) = self.drawn(EntityType::Dimension(Box::new(dim))) else {
            unreachable!("drawn keeps the kind");
        };
        *dim
    }

    /// What the dimension `spec` describes draws, for its preview: what
    /// DIMLINEAR and DIMALIGNED show following the cursor, its definition
    /// points and texts' boxes left out (its letters come as lines).
    pub fn dimension_shapes(&self, spec: &DimensionSpec) -> DocumentResult<Vec<Shape>> {
        Ok(self.preview_of(self.dimension_of(spec)?))
    }

    /// What the radius or diameter `spec` describes draws, for the preview
    /// of DIMRADIUS and DIMDIAMETER, as [`Self::dimension_shapes`].
    pub fn radial_dimension_shapes(
        &self,
        spec: &RadialDimensionSpec,
    ) -> DocumentResult<Vec<Shape>> {
        Ok(self.preview_of(self.radial_dimension_of(spec)?))
    }

    /// What the angular dimension `spec` describes draws, for the preview
    /// of DIMANGULAR, as [`Self::dimension_shapes`].
    pub fn angular_dimension_shapes(
        &self,
        spec: &AngularDimensionSpec,
    ) -> DocumentResult<Vec<Shape>> {
        Ok(self.preview_of(self.angular_dimension_of(spec)?))
    }

    /// The text the angular dimension `spec` describes shows, as
    /// [`Self::dimension_text`].
    pub fn angular_dimension_text(
        &self,
        spec: &AngularDimensionSpec,
    ) -> DocumentResult<Option<String>> {
        Ok(self.text_of(&self.angular_dimension_of(spec)?))
    }

    pub(crate) fn preview_of(&self, dim: Dimension) -> Vec<Shape> {
        self.entity_drawing(&EntityType::Dimension(Box::new(dim)))
            .into_iter()
            .map(|item| item.shape)
            .filter(|shape| !matches!(shape, Shape::Point(_) | Shape::Marker(_) | Shape::Text(_)))
            .collect()
    }

    /// The measurement the dimension `spec` describes shows, as its style
    /// writes it; `None` when its text hides it.
    pub fn dimension_text(&self, spec: &DimensionSpec) -> DocumentResult<Option<String>> {
        Ok(self.text_of(&self.dimension_of(spec)?))
    }

    /// The text the radius or diameter `spec` describes shows, as
    /// [`Self::dimension_text`].
    pub fn radial_dimension_text(
        &self,
        spec: &RadialDimensionSpec,
    ) -> DocumentResult<Option<String>> {
        Ok(self.text_of(&self.radial_dimension_of(spec)?))
    }

    fn text_of(&self, dim: &Dimension) -> Option<String> {
        let parts = crate::dimension_block::generate(self.cad(), dim, "0").unwrap_or_default();
        parts.into_iter().find_map(|e| match e {
            EntityType::MText(m) => Some(m.value),
            _ => None,
        })
    }

    /// Makes the dimension `spec` describes, on the current layer with the
    /// current dimension style; returns what it added. With DIMASSOC 0 the
    /// dimension is made exploded, as its block's lines, arrows and text
    /// (ADR 0059 D4); otherwise it is one entity with its block.
    pub fn add_dimension(&mut self, spec: &DimensionSpec) -> DocumentResult<Vec<EntityId>> {
        self.add_dimension_anchored(spec, [None, None])
    }

    /// As [`Document::add_dimension`], its points given by `anchors` (the
    /// object snaps they were picked with): with DIMASSOC 2 the dimension
    /// is made associative to the objects they name, as AutoCAD's (ADR
    /// 0059 D4); a point picked with no snap, or none an object gives, is
    /// left free.
    pub fn add_dimension_anchored(
        &mut self,
        spec: &DimensionSpec,
        anchors: [Option<crate::DimensionAnchor>; 2],
    ) -> DocumentResult<Vec<EntityId>> {
        let dim = self.dimension_of(spec)?;
        let ids = self.insert_dimension(dim)?;
        if let [id] = ids[..]
            && self.cad().header.dimension_associativity == 2
            && anchors.iter().any(Option::is_some)
        {
            self.associate_dimension(id, &anchors)?;
        }
        Ok(ids)
    }

    /// Makes the radius or diameter `spec` describes, as
    /// [`Document::add_dimension`]; with DIMASSOC 2 associative to `of`,
    /// the arc or circle it measures, as AutoCAD writes it: by its center.
    pub fn add_radial_dimension(
        &mut self,
        spec: &RadialDimensionSpec,
        of: Option<EntityId>,
    ) -> DocumentResult<Vec<EntityId>> {
        let dim = self.radial_dimension_of(spec)?;
        let ids = self.insert_dimension(dim)?;
        if let ([id], Some(of)) = (&ids[..], of)
            && self.cad().header.dimension_associativity == 2
        {
            let anchor = crate::DimensionAnchor {
                snap: arq_geometry::snap::SnapKind::Center,
                entity: Some(of),
            };
            self.associate_dimension(*id, &[None, Some(anchor)])?;
        }
        Ok(ids)
    }

    /// Makes the angular dimension `spec` describes (DIMANGULAR, ADR 0059
    /// delivery 6b), as [`Document::add_dimension`]; with DIMASSOC 2
    /// associative by `anchors`, in the slots of AutoCAD's `AcDbDimAssoc`
    /// (ObjectARX's `dbdimassoc.h`): by two lines, the first line's start
    /// and end, then the second's; by three points, the first and second
    /// points, then the vertex. A point no object gives is left free.
    pub fn add_angular_dimension(
        &mut self,
        spec: &AngularDimensionSpec,
        anchors: [Option<crate::DimensionAnchor>; 4],
    ) -> DocumentResult<Vec<EntityId>> {
        let dim = self.angular_dimension_of(spec)?;
        let ids = self.insert_dimension(dim)?;
        if let [id] = ids[..]
            && self.cad().header.dimension_associativity == 2
            && anchors.iter().any(Option::is_some)
        {
            self.associate_dimension(id, &anchors)?;
        }
        Ok(ids)
    }

    /// Marks the center of arc or circle `of` (DIMCENTER, ADR 0059
    /// delivery 5b), as AutoCAD's: lines on the current layer, a cross as
    /// large as the current dimension style's DIMCEN, with center lines
    /// past the circle when it is negative; nothing when it is zero.
    pub fn add_center_mark(&mut self, of: EntityId) -> DocumentResult<Vec<EntityId>> {
        let (center, radius) = crate::dimension_assoc::circle_of(self.cad(), Handle::new(of))
            .ok_or_else(|| {
                DocumentError::UnsupportedOperation("select an arc or a circle".to_owned())
            })?;
        let at = Vector3::new(center.x(), center.y(), 0.0);
        let layer = self.current_layer_uncounted().id();
        let mut ids = Vec::new();
        for [a, b] in crate::dimension_block::center_mark(self.cad(), at, radius) {
            let p = |v: Vector3| Point2::new(v.x, v.y);
            let line = arq_geometry::Line::new(p(a)?, p(b)?)?;
            ids.push(self.add_entity(crate::PlanGeometry::new(line.into()), layer)?);
        }
        Ok(ids)
    }

    /// Adds `dim` with its block, or with DIMASSOC 0 its parts.
    fn insert_dimension(&mut self, dim: Dimension) -> DocumentResult<Vec<EntityId>> {
        let layer = dim.base().common.layer.clone();
        self.ensure_defpoints()?;
        if self.cad().header.dimension_associativity == 0 {
            let parts =
                crate::dimension_block::generate(self.cad(), &dim, &layer).ok_or_else(|| {
                    DocumentError::UnsupportedOperation(
                        "the current dimension style is not drawn yet".to_owned(),
                    )
                })?;
            let entity = EntityType::Dimension(Box::new(dim));
            let mut ids = Vec::new();
            for part in parts {
                let part = exploded_part(part, &entity);
                ids.push(self.add_copy(part, Handle::NULL)?);
            }
            return Ok(ids);
        }
        let h = self
            .cad_mut()
            .add_entity(EntityType::Dimension(Box::new(dim)))?;
        if !self.write_dimension_block(h)? {
            return Err(DocumentError::UnsupportedOperation(
                "the current dimension style is not drawn yet".to_owned(),
            ));
        }
        self.sync_entity(h.value());
        Ok(vec![h.value()])
    }

    /// Makes dimension `h`'s block again from its points and style; false
    /// when the generator does not make this dimension, its block left as
    /// it is. A block the dimension shares with another (a copy) is left to
    /// it, and a new one written.
    pub(crate) fn write_dimension_block(&mut self, h: Handle) -> DocumentResult<bool> {
        let Some(EntityType::Dimension(dim)) = self.cad().get_entity(h) else {
            return Err(DocumentError::EntityNotFound(h.value()));
        };
        let layer = dim.base().common.layer.clone();
        let Some(parts) = crate::dimension_block::generate(self.cad(), dim, &layer) else {
            return Ok(false);
        };
        let text_middle = parts.iter().find_map(|e| match e {
            EntityType::MText(m) => Some(m.insertion_point),
            _ => None,
        });
        // An angle is stored in radians (DXF 42), the one the block shows.
        let measurement = crate::dimension_block::angular_sweep(dim).unwrap_or(dim.measurement());
        let follows = crate::dimension_block::text_point_follows_block(dim);
        let name = dim.base().block_name.clone();
        self.ensure_defpoints()?;
        let owner = self.own_dimension_block(h, &name)?;
        for part in parts {
            self.add_copy(part, owner.1)?;
        }
        if let Some(EntityType::Dimension(dim)) = self.cad_mut().get_entity_mut(h) {
            let base = dim.base_mut();
            base.block_name = owner.0;
            base.actual_measurement = measurement;
            // Where the text is drawn, which its grip shows (see
            // `text_point_follows_block`).
            if let Some(at) = text_middle.filter(|_| follows) {
                base.text_middle_point = at;
            }
        }
        Ok(true)
    }

    /// Dimension `h`'s own block, emptied, or a new one: its name and
    /// handle.
    fn own_dimension_block(&mut self, h: Handle, name: &str) -> DocumentResult<(String, Handle)> {
        let shared = !name.is_empty()
            && self.cad().entities().any(|e| {
                e.as_entity().handle() != h
                    && matches!(e, EntityType::Dimension(d)
                        if d.base().block_name.eq_ignore_ascii_case(name))
            });
        self.touch_structure();
        if !name.is_empty() && !shared && self.cad().block_records.get(name).is_some() {
            let owner = self.clear_block(name)?;
            let name = self
                .cad()
                .block_records
                .get(name)
                .map_or_else(|| name.to_owned(), |r| r.name.clone());
            return Ok((name, owner));
        }
        let name = self.free_dimension_block_name();
        let owner = self.add_block_record(&name, Vector3::new(0.0, 0.0, 0.0))?;
        if let Some(record) = self.cad_mut().block_records.get_mut(&name) {
            record.flags.anonymous = true;
        }
        Ok((name, owner))
    }

    /// Makes layer Defpoints, where dimensions' definition points go, if
    /// the drawing has none yet: AutoCAD makes it with the first dimension.
    fn ensure_defpoints(&mut self) -> DocumentResult<()> {
        if !self
            .cad()
            .layers
            .contains(crate::dimension_block::DEFPOINTS)
        {
            self.create_layer(crate::dimension_block::DEFPOINTS)?;
        }
        Ok(())
    }

    /// The first `*Dn` no block of the drawing is called.
    fn free_dimension_block_name(&self) -> String {
        let used = self
            .cad()
            .block_records
            .iter()
            .filter_map(|r| {
                let rest = r
                    .name
                    .strip_prefix("*D")
                    .or_else(|| r.name.strip_prefix("*d"))?;
                rest.parse::<u64>().ok()
            })
            .max()
            .unwrap_or(0);
        format!("*D{}", used + 1)
    }

    /// Refuses to transform dimension `id` by `t` when it is a scale and
    /// the generator does not make the dimension again: its text would
    /// no longer say its measurement. Checked before anything changes.
    pub(crate) fn check_dimension_transform(
        &self,
        id: EntityId,
        t: Transform2,
    ) -> DocumentResult<()> {
        let Some(e @ EntityType::Dimension(dim)) = self.cad().get_entity(Handle::new(id)) else {
            return Err(DocumentError::EntityNotFound(id));
        };
        if (t.scale_factor() - 1.0).abs() <= 1e-12 {
            return Ok(());
        }
        if crate::dimension_block::is_constraint(self.cad(), e) {
            // Decomposed from its points when it has no block; its stored
            // block is only carried.
            if !self.has_dimension_block(dim) {
                return Ok(());
            }
        } else {
            let layer = &dim.base().common.layer;
            if crate::dimension_block::generate(self.cad(), dim, layer).is_some() {
                return Ok(());
            }
        }
        Err(DocumentError::UnsupportedOperation(
            "this dimension cannot be scaled yet: it is not one the program makes again".to_owned(),
        ))
    }

    /// After dimension `id` was transformed by `t`: its block made again,
    /// or, when the generator does not make it, its block carried by `t`.
    /// The latter is refused for a scale: its text would no longer say
    /// its measurement.
    pub(crate) fn follow_dimension(&mut self, id: EntityId, t: Transform2) -> DocumentResult<()> {
        let h = Handle::new(id);
        let Some(e @ EntityType::Dimension(_)) = self.cad().get_entity(h) else {
            return Err(DocumentError::EntityNotFound(id));
        };
        // A dimensional constraint is not made again (ADR 0059): drawn
        // as the codec decomposes it, or by the block it was stored with,
        // which is carried.
        let constraint = crate::dimension_block::is_constraint(self.cad(), e);
        if !constraint && self.write_dimension_block(h)? {
            return Ok(());
        }
        self.check_dimension_transform(id, t)?;
        let Some(EntityType::Dimension(dim)) = self.cad().get_entity(h) else {
            return Err(DocumentError::EntityNotFound(id));
        };
        if !self.has_dimension_block(dim) {
            return Ok(());
        }
        let name = dim.base().block_name.clone();
        // A copy gets a block of its own before its contents move.
        let contents: Vec<EntityType> = self.cad().entities_in_block(&name).cloned().collect();
        let (own, owner) = self.own_dimension_block(h, &name)?;
        for mut part in contents {
            crate::translate::transform_whole(&mut part, t);
            self.add_copy(part, owner)?;
        }
        if let Some(EntityType::Dimension(dim)) = self.cad_mut().get_entity_mut(h) {
            dim.base_mut().block_name = own;
        }
        Ok(())
    }

    /// Whether `dim` names a block the drawing has.
    fn has_dimension_block(&self, dim: &acadrust::entities::Dimension) -> bool {
        let name = &dim.base().block_name;
        !name.is_empty() && self.cad().block_records.get(name).is_some()
    }

    /// Gives copy `id` of a dimension a block of its own: made again, or a
    /// copy of the block it shares.
    pub(crate) fn own_dimension_copy(&mut self, id: EntityId) -> DocumentResult<()> {
        let h = Handle::new(id);
        if self.write_dimension_block(h)? {
            return Ok(());
        }
        self.follow_dimension(id, Transform2::IDENTITY)
    }

    /// Replaces dimension `id` with what its block draws (EXPLODE, ADR 0059
    /// D5): its lines, arrows and text, on its layer, ByBlock taking its
    /// own color, linetype and lineweight, and its definition points on
    /// Defpoints, as AutoCAD leaves them. Returns the parts' ids.
    pub fn explode_dimension(&mut self, id: EntityId) -> DocumentResult<Vec<EntityId>> {
        let Some(entity @ EntityType::Dimension(dim)) = self.cad().get_entity(Handle::new(id))
        else {
            return Err(DocumentError::EntityNotFound(id));
        };
        let entity = entity.clone();
        let name = dim.base().block_name.clone();
        let layer = dim.base().common.layer.clone();
        let parts: Vec<EntityType> = if self.cad().block_records.get(&name).is_some() {
            self.cad().entities_in_block(&name).cloned().collect()
        } else {
            crate::dimension_block::generate(self.cad(), dim, &layer).unwrap_or_default()
        };
        if parts.is_empty() {
            return Err(DocumentError::UnsupportedOperation(
                "the dimension has nothing to explode into".to_owned(),
            ));
        }
        let mut ids = Vec::with_capacity(parts.len());
        for part in parts {
            ids.push(self.add_copy(exploded_part(part, &entity), Handle::NULL)?);
        }
        self.delete_entity(id)?;
        Ok(ids)
    }
}

/// A part of a dimension's block made an entity of its own: on the
/// dimension's layer when on layer 0, ByBlock properties taking the
/// dimension's.
fn exploded_part(mut part: EntityType, dimension: &EntityType) -> EntityType {
    use acadrust::types::{Color, LineWeight};
    let own = dimension.as_entity().common();
    let common = part.common_mut();
    if common.layer == "0" {
        common.layer = own.layer.clone();
    }
    if common.color == Color::ByBlock {
        common.color = own.color;
    }
    if common.linetype.eq_ignore_ascii_case("ByBlock") {
        common.linetype = own.linetype.clone();
        common.linetype_handle = own.linetype_handle;
    }
    if common.line_weight == LineWeight::ByBlock {
        common.line_weight = own.line_weight;
    }
    part
}

#[cfg(test)]
#[path = "dimensions_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "dimension_radial_made_tests.rs"]
mod radial_made_tests;

#[cfg(test)]
#[path = "dimension_angular_made_tests.rs"]
mod angular_made_tests;
