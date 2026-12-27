//! REGION (ADR 0066 D4): the closed loops the chosen objects make, each a
//! REGION of its own written in ACIS, as AutoCAD's. Closed polylines and
//! circles are loops by themselves; lines, arcs and open polylines are
//! chained where their ends meet, never where they cross (maintainer,
//! 2026-12-22). A loop that crosses itself is refused. Nested loops are not
//! subtracted: each is a region, and SUBTRACT makes the holes.
//!
//! Each region goes on the layer of its loop's first object, as EXTRUDE's
//! solids go on their profile's. The objects that made regions are erased
//! when DELOBJ is 1 (the default) and kept when it is 0.

use std::f64::consts::PI;

use acadrust::EntityType;
use arq_geometry::{Arc, Geometry2, Line, Point2, Run, Tolerance, closed_loops};
use arq_kernel::{Body, ProfilePiece};

use crate::document::Document;
use crate::entity::{Entity, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::translate::handle;

/// What REGION made: the new regions, and the objects refused.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Regions {
    /// The regions made, one per loop.
    pub regions: Vec<EntityId>,
    /// The objects that are closed but make no region (one that crosses
    /// itself, a closed ellipse or spline, one not in plan), and those of a
    /// loop that crosses itself: AutoCAD's "closed, degenerate or
    /// unsupported objects rejected".
    pub rejected: Vec<EntityId>,
}

/// An object in plan and its runs.
type Chain = (EntityId, Vec<Run>);

/// How a chosen object takes part in REGION (and BOUNDARY).
pub(crate) enum Part {
    /// Its runs, in plan at a height.
    Runs(Vec<Run>, f64),
    /// Closed, but it makes no region here.
    Rejected,
    /// Not a curve REGION takes, or an open one it cannot chain: left out.
    Ignored,
}

impl Document {
    /// DELOBJ: whether REGION and EXTRUDE erase the objects they are made
    /// from, as the drawing's header keeps it (1 erases, 0 keeps).
    pub fn delete_objects(&self) -> bool {
        self.cad().header.delete_objects
    }

    /// Sets DELOBJ.
    pub fn set_delete_objects(&mut self, delete: bool) {
        if self.delete_objects() != delete {
            // The header is structure: undo brings it back from a snapshot.
            self.touch_structure();
            self.cad_mut().header.delete_objects = delete;
            self.note_document();
        }
    }

    /// REGION: a region for each closed loop objects `ids` make; the
    /// objects of the regions made are erased when DELOBJ is 1. An id the
    /// drawing does not hold is [`DocumentError::EntityNotFound`] and
    /// changes nothing.
    pub fn make_regions(&mut self, ids: &[EntityId]) -> DocumentResult<Regions> {
        let tol = Tolerance::DEFAULT;
        let mut out = Regions::default();
        // The objects in plan, grouped by height: only those at one height
        // can make a loop together.
        let mut levels: Vec<(f64, Vec<Chain>)> = Vec::new();
        for &id in ids {
            match self.region_part(id)? {
                Part::Runs(runs, height) => {
                    match levels
                        .iter_mut()
                        .find(|(h, _)| (h - height).abs() <= tol.linear())
                    {
                        Some((_, objects)) => objects.push((id, runs)),
                        None => levels.push((height, vec![(id, runs)])),
                    }
                }
                Part::Rejected => out.rejected.push(id),
                Part::Ignored => {}
            }
        }
        let mut made = Vec::new();
        for (height, objects) in &levels {
            let chains: Vec<Vec<Run>> = objects.iter().map(|(_, runs)| runs.clone()).collect();
            for found in closed_loops(&chains, tol) {
                let members: Vec<EntityId> = found.objects.iter().map(|&k| objects[k].0).collect();
                let pieces: Vec<ProfilePiece> = found
                    .runs
                    .into_iter()
                    .map(|r| ProfilePiece {
                        curve: r.curve,
                        backward: r.backward,
                    })
                    .collect();
                match Body::region(&pieces, *height) {
                    Ok(body) => made.push((body, members)),
                    Err(_) => out.rejected.extend(members),
                }
            }
        }
        let erase = self.delete_objects();
        for (body, members) in made {
            let layer = self.layer_of(members[0])?;
            out.regions.push(self.add_region_on(&body, &layer)?);
            if erase {
                for id in members {
                    self.delete_entity(id)?;
                }
            }
        }
        Ok(out)
    }

    /// How object `id` takes part in REGION.
    pub(crate) fn region_part(&self, id: EntityId) -> DocumentResult<Part> {
        let entity = self.entity(id).ok_or(DocumentError::EntityNotFound(id))?;
        let raw = self.cad().get_entity(handle(id));
        Self::region_part_as(raw.ok_or(DocumentError::EntityNotFound(id))?, &entity)
    }

    /// How object `raw`, read as `entity`, takes part in REGION: as it is in
    /// the drawing, or as it was.
    pub(crate) fn region_part_as(raw: &EntityType, entity: &Entity) -> DocumentResult<Part> {
        let kind = entity.kind();
        if let EntityType::LwPolyline(own) = raw {
            let Ok(polyline) = Self::world_polyline(raw) else {
                return Ok(if own.is_closed {
                    Part::Rejected
                } else {
                    Part::Ignored
                });
            };
            let (_, _, height) = polyline.normal.map_point(0.0, 0.0, polyline.elevation);
            let runs = polyline_runs(&polyline.vertices, polyline.closed, Tolerance::DEFAULT);
            return Ok(match runs {
                Some(runs) if !runs.is_empty() => Part::Runs(runs, height),
                _ if polyline.closed => Part::Rejected,
                _ => Part::Ignored,
            });
        }
        let Some(plan) = entity.plan() else {
            // A circle or curve on a tilted plane, or anything else.
            return Ok(match kind {
                "CIRCLE" => Part::Rejected,
                _ => Part::Ignored,
            });
        };
        let height = plan.elevation();
        Ok(match plan.geometry() {
            Geometry2::Line(l) => Part::Runs(vec![run(Geometry2::Line(l), false)], height),
            Geometry2::Arc(a) => Part::Runs(vec![run(Geometry2::Arc(a), false)], height),
            Geometry2::Circle(c) => {
                // Two half circles from its angle 0, counterclockwise.
                let half = |from: f64| Arc::new(c.center(), c.radius(), from, from + PI);
                match (half(0.0), half(PI)) {
                    (Ok(a), Ok(b)) => Part::Runs(
                        vec![run(Geometry2::Arc(a), false), run(Geometry2::Arc(b), false)],
                        height,
                    ),
                    _ => Part::Rejected,
                }
            }
            // Ellipses and splines wait for NURBS in the ACIS writer (D6).
            Geometry2::Ellipse(e) if e.ends().is_none() => Part::Rejected,
            Geometry2::Spline(s) if s.is_closed() => Part::Rejected,
            _ => Part::Ignored,
        })
    }

    /// The layer object `id` is on.
    fn layer_of(&self, id: EntityId) -> DocumentResult<String> {
        Ok(self
            .cad()
            .get_entity(handle(id))
            .ok_or(DocumentError::EntityNotFound(id))?
            .as_entity()
            .layer()
            .to_owned())
    }
}

fn run(curve: Geometry2, backward: bool) -> Run {
    Run { curve, backward }
}

/// A polyline's runs, from its vertices in plan with the bulge of the
/// segment leaving each, back to the first when `closed`; repeated vertices
/// are skipped. `None` when a segment cannot be made.
fn polyline_runs(vertices: &[(Point2, f64)], closed: bool, tol: Tolerance) -> Option<Vec<Run>> {
    let n = vertices.len();
    let segments = if closed { n } else { n.saturating_sub(1) };
    let mut runs = Vec::with_capacity(segments);
    for k in 0..segments {
        let ((a, bulge), (b, _)) = (vertices[k], vertices[(k + 1) % n]);
        if a.approx_eq(b, tol) {
            continue;
        }
        if bulge == 0.0 || !bulge.is_finite() {
            runs.push(run(Geometry2::Line(Line::new(a, b).ok()?), false));
        } else {
            let (arc, backward) = Arc::from_bulge(a, b, bulge).ok()?;
            runs.push(run(Geometry2::Arc(arc), backward));
        }
    }
    Some(runs)
}

#[cfg(test)]
#[path = "regions_tests.rs"]
mod tests;
