//! BOUNDARY (ADR 0066 D5): the loop around a point picked inside, among
//! the objects of a boundary set, made a closed polyline or a region on the
//! current layer, as AutoCAD's. The objects are split where they cross;
//! with island detection, the outlines directly inside the loop are made
//! too. The objects themselves are kept.
//!
//! Only lines, arcs, circles and lightweight polylines bound a loop for
//! now; ellipses and splines wait for NURBS in the ACIS writer (D6).

use arq_geometry::{Boundary, Geometry2, Point2, Run, Tolerance, boundary_around};
use arq_kernel::{Body, ProfilePiece};

use crate::document::Document;
use crate::entity::{EntityId, PolylineStyle};
use crate::error::{DocumentError, DocumentResult};
use crate::regions::Part;

/// What BOUNDARY makes of each loop.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BoundaryKind {
    /// A closed lightweight polyline, its arcs as bulges.
    Polyline,
    /// A REGION.
    Region,
}

impl Document {
    /// How many loops BOUNDARY would make for `point` among objects `ids`:
    /// the loop around it and, with `islands`, those directly inside it;
    /// 0 when no loop goes round the point. Changes nothing.
    pub fn boundary_loops(
        &self,
        point: Point2,
        ids: &[EntityId],
        islands: bool,
    ) -> DocumentResult<usize> {
        Ok(self
            .boundary_at(point, ids, islands)?
            .map_or(0, |(found, _)| 1 + found.islands.len()))
    }

    /// BOUNDARY: for each of `points`, the loop around it among objects
    /// `ids` and, with `islands`, the outlines directly inside it, each
    /// made a `kind` on the current layer at the objects' height. A loop
    /// found again for another point is made once. A point in no loop is
    /// [`DocumentError::NoBoundary`] and nothing is made.
    pub fn make_boundaries(
        &mut self,
        points: &[Point2],
        ids: &[EntityId],
        islands: bool,
        kind: BoundaryKind,
    ) -> DocumentResult<Vec<EntityId>> {
        let mut loops: Vec<(Vec<Run>, f64)> = Vec::new();
        for &point in points {
            let (found, height) = self
                .boundary_at(point, ids, islands)?
                .ok_or(DocumentError::NoBoundary)?;
            for runs in std::iter::once(found.outer).chain(found.islands) {
                if !loops.iter().any(|(seen, _)| same_loop(seen, &runs)) {
                    loops.push((runs, height));
                }
            }
        }
        self.make_loops(loops, kind)
    }

    /// BOUNDARY's Select objects (maintainer, 2026-12-22, as HATCH's): each
    /// of objects `ids` that is closed gives its own boundary, a `kind` on
    /// the current layer at its height; the others, open, crossing
    /// themselves or not supported yet, are returned as rejected and
    /// nothing is made of them. The objects are kept.
    pub fn make_object_boundaries(
        &mut self,
        ids: &[EntityId],
        kind: BoundaryKind,
    ) -> DocumentResult<(Vec<EntityId>, Vec<EntityId>)> {
        let mut loops = Vec::new();
        let mut rejected = Vec::new();
        for &id in ids {
            let closed = match self.region_part(id)? {
                // The kernel refuses a loop that does not close or crosses
                // itself, as REGION's.
                Part::Runs(runs, height) => Body::region(&pieces(&runs), height)
                    .is_ok()
                    .then_some((runs, height)),
                Part::Rejected | Part::Ignored => None,
            };
            match closed {
                Some(found) => loops.push(found),
                None => rejected.push(id),
            }
        }
        Ok((self.make_loops(loops, kind)?, rejected))
    }

    /// Each loop made a `kind` on the current layer, at its height.
    fn make_loops(
        &mut self,
        loops: Vec<(Vec<Run>, f64)>,
        kind: BoundaryKind,
    ) -> DocumentResult<Vec<EntityId>> {
        let layer = self.current_layer_uncounted().name().to_owned();
        let mut made = Vec::with_capacity(loops.len());
        for (runs, height) in loops {
            made.push(match kind {
                BoundaryKind::Polyline => {
                    let style = PolylineStyle {
                        elevation: height,
                        ..PolylineStyle::default()
                    };
                    self.add_polyline_with(&vertices(&runs), true, style)?
                }
                BoundaryKind::Region => {
                    let body = Body::region(&pieces(&runs), height)
                        .map_err(|e| DocumentError::UnsupportedOperation(e.to_string()))?;
                    self.add_region_on(&body, &layer)?
                }
            });
        }
        Ok(made)
    }

    /// The loop around `point` among objects `ids`, and its height: at each
    /// height the objects are at, the loop around the point, the smallest
    /// of them taken.
    fn boundary_at(
        &self,
        point: Point2,
        ids: &[EntityId],
        islands: bool,
    ) -> DocumentResult<Option<(Boundary, f64)>> {
        let tol = Tolerance::DEFAULT;
        let mut levels: Vec<(f64, Vec<Vec<Run>>)> = Vec::new();
        for &id in ids {
            if let Part::Runs(runs, height) = self.region_part(id)? {
                match levels
                    .iter_mut()
                    .find(|(h, _)| (h - height).abs() <= tol.linear())
                {
                    Some((_, objects)) => objects.push(runs),
                    None => levels.push((height, vec![runs])),
                }
            }
        }
        Ok(levels
            .iter()
            .filter_map(|(height, objects)| {
                boundary_around(objects, point, islands, tol).map(|b| (b, *height))
            })
            .min_by(|a, b| a.0.area.total_cmp(&b.0.area)))
    }
}

/// A loop's runs as the kernel's profile pieces.
fn pieces(runs: &[Run]) -> Vec<ProfilePiece> {
    runs.iter()
        .map(|r| ProfilePiece {
            curve: r.curve.clone(),
            backward: r.backward,
        })
        .collect()
}

/// A loop's vertices, each with the bulge of the run leaving it.
pub(crate) fn vertices(runs: &[Run]) -> Vec<(Point2, f64)> {
    runs.iter()
        .map(|r| {
            let bulge = match r.curve {
                Geometry2::Arc(a) => {
                    let b = (a.sweep() / 4.0).tan();
                    if r.backward { -b } else { b }
                }
                _ => 0.0,
            };
            (r.start(), bulge)
        })
        .collect()
}

/// Whether two loops run through the same corners, from any start, either
/// way round.
pub(crate) fn same_loop(a: &[Run], b: &[Run]) -> bool {
    let corners = |runs: &[Run]| runs.iter().map(Run::start).collect::<Vec<_>>();
    same_corners(&corners(a), corners(b))
}

/// [`same_loop`], of outlines as their vertices with their bulges.
pub(crate) fn same_outline(a: &[(Point2, f64)], b: &[(Point2, f64)]) -> bool {
    let corners = |v: &[(Point2, f64)]| v.iter().map(|&(p, _)| p).collect::<Vec<_>>();
    same_corners(&corners(a), corners(b))
}

fn same_corners(a: &[Point2], mut b: Vec<Point2>) -> bool {
    let tol = Tolerance::DEFAULT;
    let n = a.len();
    if n != b.len() {
        return false;
    }
    for _ in 0..2 {
        for shift in 0..n {
            if (0..n).all(|k| a[k].approx_eq(b[(k + shift) % n], tol)) {
                return true;
            }
        }
        b.reverse();
    }
    false
}

#[cfg(test)]
#[path = "boundary_tests.rs"]
mod tests;
