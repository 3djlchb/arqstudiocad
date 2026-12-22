//! Baseline and continued dimensions (ADR 0059 delivery 7a), as AutoCAD's
//! DIMBASELINE and DIMCONTINUE make them from a linear or aligned one.
//!
//! The new dimension shares a point with the one it comes from, its base:
//! - continued, its first point is the base's point it continues from
//!   (the second, unless the user picked the base by its first), and its
//!   line is the base's;
//! - baseline, its first point is the base's point it starts from (the
//!   first, unless the user picked the base by its second), and its line
//!   is DIMDLI (by DIMSCALE) further from the points than the base's.
//!
//! A linear one keeps the base's direction; an aligned one runs along its
//! own two points, its line on the same side as the base's. It is made
//! with the current dimension style on the current layer, as the base's
//! command makes one (AutoCAD's DIMCONTINUEMODE 0). With DIMASSOC 2 the
//! point it shares follows what the base's follows there (the maintainer's
//! choice, 2026-12-22: as AutoCAD), the new point what it was picked on.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::Point2;

use crate::dimension_block::{is_constraint, line_ends};
use crate::dimension_style::DimensionStyle;
use crate::dimensions::DimensionSpec;
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// What DIMBASELINE or DIMCONTINUE makes next.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ChainedDimensionSpec {
    /// The dimension it comes from: a linear or aligned one.
    pub base: EntityId,
    /// Which of the base's points it shares: 0 its first, 1 its second.
    pub from: usize,
    /// Its new point, its second.
    pub point: Point2,
    /// Continued (DIMCONTINUE), else baseline (DIMBASELINE).
    pub continued: bool,
}

/// The base's measured points, its line's ends and its direction, when it
/// is a linear or aligned dimension.
struct Base {
    points: [Vector3; 2],
    line: [Vector3; 2],
    aligned: bool,
    rotation: f64,
}

fn flat(v: Vector3) -> Vector3 {
    Vector3::new(v.x, v.y, 0.0)
}

impl Document {
    fn chain_base(&self, id: EntityId) -> DocumentResult<Base> {
        let refused = || {
            DocumentError::UnsupportedOperation(
                "the base must be a linear or aligned dimension".to_owned(),
            )
        };
        let e = self
            .cad()
            .get_entity(Handle::new(id))
            .ok_or(DocumentError::EntityNotFound(id))?;
        let EntityType::Dimension(dim) = e else {
            return Err(refused());
        };
        if is_constraint(self.cad(), e) {
            return Err(refused());
        }
        let line = line_ends(dim).ok_or_else(refused)?;
        match dim.as_ref() {
            Dimension::Linear(l) => Ok(Base {
                points: [l.first_point, l.second_point],
                line,
                aligned: false,
                rotation: l.rotation,
            }),
            Dimension::Aligned(a) => Ok(Base {
                points: [a.first_point, a.second_point],
                line,
                aligned: true,
                rotation: 0.0,
            }),
            _ => Err(refused()),
        }
    }

    /// The dimension `spec` describes, as DIMLINEAR or DIMALIGNED would
    /// make it.
    fn chained_spec(&self, spec: &ChainedDimensionSpec) -> DocumentResult<DimensionSpec> {
        if spec.from > 1 {
            return Err(DocumentError::UnsupportedOperation(
                "a dimension has a first and a second point".to_owned(),
            ));
        }
        let base = self.chain_base(spec.base)?;
        let shared = base.points[spec.from];
        let end = base.line[spec.from];
        let point = Vector3::new(spec.point.x(), spec.point.y(), shared.z);
        // The new dimension's direction along, and the side its line is on.
        let along = if base.aligned {
            flat(point - shared)
        } else {
            Vector3::new(base.rotation.cos(), base.rotation.sin(), 0.0)
        };
        if along.length() <= 1e-12 {
            return Err(DocumentError::UnsupportedOperation(
                "the two points are the same".to_owned(),
            ));
        }
        let along = along.normalize();
        let across = Vector3::new(-along.y, along.x, 0.0);
        // The base's side: from its points toward its line.
        let [p1, p2] = base.points;
        let base_along = flat(p2 - p1);
        let base_across = if base.aligned && base_along.length() > 1e-12 {
            let u = base_along.normalize();
            Vector3::new(-u.y, u.x, 0.0)
        } else {
            Vector3::new(-base.rotation.sin(), base.rotation.cos(), 0.0)
        };
        let lift = flat(end - shared).dot(&base_across);
        let side = if lift < 0.0 { -1.0 } else { 1.0 };
        let side = if across.dot(&base_across) * side < 0.0 {
            across * -1.0
        } else {
            across
        };
        let mut through = end;
        if !spec.continued {
            let current =
                DimensionStyle::resolve(self.cad(), &self.cad().header.current_dimstyle_name, &[]);
            through = through + side * (current.line_increment.max(0.0) * current.factor());
        }
        let plan = |v: Vector3| Point2::new(v.x, v.y);
        Ok(DimensionSpec {
            first: plan(shared)?,
            second: spec.point,
            location: plan(through)?,
            aligned: base.aligned,
            rotation: base.rotation,
            text: None,
            text_angle: None,
        })
    }

    /// What the dimension `spec` describes draws, for the preview of
    /// DIMBASELINE and DIMCONTINUE, as [`Document::dimension_shapes`].
    pub fn chained_dimension_shapes(
        &self,
        spec: &ChainedDimensionSpec,
    ) -> DocumentResult<Vec<Shape>> {
        self.dimension_shapes(&self.chained_spec(spec)?)
    }

    /// The text the dimension `spec` describes shows, as
    /// [`Document::dimension_text`].
    pub fn chained_dimension_text(
        &self,
        spec: &ChainedDimensionSpec,
    ) -> DocumentResult<Option<String>> {
        self.dimension_text(&self.chained_spec(spec)?)
    }

    /// Makes the dimension `spec` describes (see the module): one entity,
    /// or its parts with DIMASSOC 0. With DIMASSOC 2 its shared point
    /// follows what the base's follows there, and its new point what
    /// `anchor` names.
    pub fn add_chained_dimension(
        &mut self,
        spec: &ChainedDimensionSpec,
        anchor: Option<crate::DimensionAnchor>,
    ) -> DocumentResult<Vec<EntityId>> {
        let made = self.chained_spec(spec)?;
        let copied = self.dimension_reference(spec.base, spec.from);
        let ids = self.add_dimension_anchored(&made, [None, None])?;
        if let [id] = ids[..]
            && self.cad().header.dimension_associativity == 2
            && (copied.is_some() || anchor.is_some())
        {
            self.associate_dimension_with(id, &[None, anchor], &[copied])?;
        }
        Ok(ids)
    }
}

#[cfg(test)]
#[path = "dimension_chain_tests.rs"]
mod tests;
