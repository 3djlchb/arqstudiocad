//! The lightweight polylines the own model owns (ADR 0018 D2, stage 2).
//!
//! An LWPOLYLINE drawn in plan is read once into an [`OwnedPolyline`]: its
//! vertices in the world's plan, their bulges turned the world's way, their
//! widths, whether it is closed, its constant width, elevation and thickness.
//! The model keeps it, and every operation that asks for a polyline by its id
//! reads it from there. What it does not own (PLINEGEN, the vertices'
//! identifiers, XDATA, the linetype…) stays in the engine's record.
//!
//! One on a tilted plane, or with a value that is not finite, is not owned:
//! the engine keeps it whole, as any other kind.

use std::sync::Arc as Shared;

use acadrust::EntityType;
use acadrust::entities::LwPolyline;
use arq_geometry::{Arc, BandVertex, Bounds2, GeometryError, Point2, Tolerance, band};

use crate::document::Document;
use crate::entities::WorldPolyline;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::ocs::{PlanNormal, plan_normal};
use crate::translate::handle;

/// A lightweight polyline in plan. Cloning it shares its vertices.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct OwnedPolyline {
    /// In the world's plan, each with its bulge turned the world's way and
    /// the widths of the segment leaving it, as the polyline holds them.
    vertices: Shared<[BandVertex]>,
    closed: bool,
    normal: PlanNormal,
    /// Along its own normal, as the polyline holds it.
    elevation: f64,
    constant_width: f64,
    thickness: f64,
}

impl OwnedPolyline {
    /// `p` as the model keeps it; refused on a tilted plane and with a
    /// value that is not finite.
    pub(crate) fn read(p: &LwPolyline) -> DocumentResult<Self> {
        let normal =
            plan_normal(p.normal.x, p.normal.y, p.normal.z).ok_or(DocumentError::NotEditable {
                id: p.common.handle.value(),
                kind: "LWPOLYLINE",
            })?;
        let finite = |what: &'static str, value: f64| {
            if value.is_finite() {
                Ok(value)
            } else {
                Err(GeometryError::NonFinite { what })
            }
        };
        for v in &p.vertices {
            Point2::new(v.location.x, v.location.y)?;
            finite("bulge", v.bulge)?;
            finite("width", v.start_width)?;
            finite("width", v.end_width)?;
        }
        // Checked first, they go straight into their shared place.
        let turn = normal.turn();
        let vertices = p.vertices.iter().map(|v| {
            let (x, y, _) = normal.map_point(v.location.x, v.location.y, 0.0);
            BandVertex {
                point: Point2::new(x, y).expect("checked above"),
                bulge: v.bulge * turn,
                start_width: v.start_width,
                end_width: v.end_width,
            }
        });
        let vertices = vertices.collect();
        Ok(Self {
            vertices,
            closed: p.is_closed,
            normal,
            elevation: finite("elevation", p.elevation)?,
            constant_width: finite("width", p.constant_width)?,
            thickness: finite("thickness", p.thickness)?,
        })
    }

    /// Its vertices, in the world's plan.
    pub(crate) fn vertices(&self) -> &[BandVertex] {
        &self.vertices
    }

    /// Whether a segment joins its last vertex to its first.
    pub(crate) fn is_closed(&self) -> bool {
        self.closed
    }

    /// Its height along its own normal, as Properties shows it.
    pub(crate) fn elevation(&self) -> f64 {
        self.elevation
    }

    /// The width of every segment; 0 when each has its own.
    pub(crate) fn constant_width(&self) -> f64 {
        self.constant_width
    }

    /// How far its sides rise along its own normal.
    pub(crate) fn thickness(&self) -> f64 {
        self.thickness
    }

    /// The path the 2D operations work on, and what writes it back.
    pub(crate) fn path(&self) -> WorldPolyline {
        WorldPolyline {
            vertices: self.vertices.iter().map(|v| (v.point, v.bulge)).collect(),
            closed: self.closed,
            normal: self.normal,
            elevation: self.elevation,
        }
    }

    /// The start and end width each vertex's segment is drawn with: the
    /// constant one when there is one.
    pub(crate) fn widths(&self) -> Vec<(f64, f64)> {
        self.vertices.iter().map(|v| self.width_of(v)).collect()
    }

    fn width_of(&self, v: &BandVertex) -> (f64, f64) {
        if self.constant_width > 0.0 {
            (self.constant_width, self.constant_width)
        } else {
            (v.start_width, v.end_width)
        }
    }

    /// The triangles its width covers (ADR 0038); none without width.
    pub(crate) fn band(&self) -> Vec<[Point2; 3]> {
        let wide = |v: &BandVertex| {
            let (start, end) = self.width_of(v);
            start > 0.0 || end > 0.0
        };
        if !self.vertices.iter().any(wide) {
            return Vec::new();
        }
        let vertices: Vec<BandVertex> = self
            .vertices
            .iter()
            .map(|v| {
                let (start_width, end_width) = self.width_of(v);
                BandVertex {
                    start_width,
                    end_width,
                    ..*v
                }
            })
            .collect();
        band(&vertices, self.closed, Tolerance::DEFAULT)
    }

    /// The box of what it draws: its segments, its arcs whole, and the band
    /// its width covers. `None` with no vertices.
    pub(crate) fn bounds(&self) -> Option<Bounds2> {
        let n = self.vertices.len();
        let points = self.vertices.iter().map(|v| v.point);
        let mut bounds = Bounds2::from_points(points.chain(self.band().into_iter().flatten()))?;
        let segments = if self.closed { n } else { n - 1 };
        for (i, v) in self.vertices[..segments].iter().enumerate() {
            if v.bulge != 0.0
                && let Ok((arc, _)) =
                    Arc::from_bulge(v.point, self.vertices[(i + 1) % n].point, v.bulge)
            {
                bounds = bounds.union(arc.bounds());
            }
        }
        Some(bounds)
    }
}

impl Document {
    /// The lightweight polyline `id` as the own model keeps it, or read from
    /// the engine when the model does not own it (its layer is not in the
    /// table); refused for anything else and on a tilted plane.
    pub(crate) fn polyline(&self, id: EntityId) -> DocumentResult<OwnedPolyline> {
        if let Some(owned) = self.owned_polyline(id) {
            return Ok(owned.clone());
        }
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::LwPolyline(p)) => OwnedPolyline::read(p),
            Some(other) => Err(DocumentError::NotEditable {
                id,
                kind: other.as_entity().entity_type(),
            }),
            None => Err(DocumentError::EntityNotFound(id)),
        }
    }
}

#[cfg(test)]
#[path = "owned_polyline_tests.rs"]
mod tests;
