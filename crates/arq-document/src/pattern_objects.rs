//! The objects of a drawing as the strokes a hatch pattern is made of (ADR
//! 0070 D2). A pattern has only straight lines and dots, so a curve becomes
//! short chords, as many as asked for.

use std::f64::consts::TAU;

use acadrust::entities::EntityType;
use arq_geometry::{Arc, Geometry2, Point2};

use crate::translate::handle;
use crate::{Document, DocumentError, DocumentResult, EntityId};

/// A chord of an object; a point has both ends on itself.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Chord {
    /// Where it starts.
    pub start: Point2,
    /// Where it ends.
    pub end: Point2,
    /// Whether it is a piece of a curve, not a straight side.
    pub curved: bool,
}

impl Chord {
    fn straight(start: Point2, end: Point2) -> Self {
        Self {
            start,
            end,
            curved: false,
        }
    }

    fn piece(start: Point2, end: Point2) -> Self {
        Self {
            start,
            end,
            curved: true,
        }
    }
}

impl Document {
    /// Object `id` as chords, a whole circle in `pieces` of them, from 3:
    /// a line, an arc, a circle, an ellipse or its arc, a spline, a
    /// lightweight polyline or a point. Refused for anything else, and for
    /// what is not drawn in plan.
    pub fn chords(&self, id: EntityId, pieces: usize) -> DocumentResult<Vec<Chord>> {
        let pieces = pieces.max(3);
        let raw = self
            .cad()
            .get_entity(handle(id))
            .ok_or(DocumentError::EntityNotFound(id))?;
        if let EntityType::Point(point) = raw {
            let at = Point2::new(point.location.x, point.location.y)?;
            return Ok(vec![Chord::straight(at, at)]);
        }
        let entity = self.entity(id).ok_or(DocumentError::EntityNotFound(id))?;
        if entity.kind() != "LWPOLYLINE" {
            let plan = entity.plan().ok_or(DocumentError::NotEditable {
                id,
                kind: entity.kind(),
            })?;
            return Ok(chords_of(&plan.geometry(), pieces));
        }
        let polyline = self.polyline_in_world(id)?;
        let mut vertices = polyline.vertices;
        if polyline.closed
            && let Some(&first) = vertices.first()
        {
            vertices.push(first);
        }
        let mut chords = Vec::new();
        for pair in vertices.windows(2) {
            let ((a, bulge), (b, _)) = (pair[0], pair[1]);
            if a == b {
                continue;
            }
            // A bulge too flat for an arc is its chord.
            let arc = if bulge == 0.0 {
                None
            } else {
                Arc::from_bulge(a, b, bulge).ok()
            };
            let Some((arc, reversed)) = arc else {
                chords.push(Chord::straight(a, b));
                continue;
            };
            let count = share(pieces, arc.sweep());
            let at = |i: usize| match i {
                0 => a,
                _ if i == count => b,
                _ => {
                    let part = fraction(i, count);
                    arc.point_at(if reversed { 1.0 - part } else { part })
                }
            };
            chords.extend((0..count).map(|i| Chord::piece(at(i), at(i + 1))));
        }
        Ok(chords)
    }

    /// How many millimetres a unit of the drawing is: by its insertion units
    /// (INSUNITS); without any, 1 in a metric drawing and 25.4 in another.
    pub fn millimetres_per_unit(&self) -> f64 {
        let header = &self.cad().header;
        1000.0 * crate::light_glyph::metres_per_unit(header.insertion_units, header.measurement)
    }
}

/// `curve` as chords, a whole turn in `pieces`.
pub(crate) fn chords_of(curve: &Geometry2, pieces: usize) -> Vec<Chord> {
    let count = match curve {
        Geometry2::Line(line) => return vec![Chord::straight(line.start(), line.end())],
        Geometry2::Circle(_) => pieces,
        Geometry2::Arc(arc) => share(pieces, arc.sweep()),
        Geometry2::Ellipse(ellipse) => share(pieces, ellipse.sweep()),
        // Each way from one of its vertices to the next, as a quarter turn.
        Geometry2::Spline(spline) => (pieces * spline.points().len().saturating_sub(1)).div_ceil(4),
    };
    let first = curve.start_point().unwrap_or_else(|| curve.point_at(0.0));
    let last = curve.end_point().unwrap_or(first);
    let at = |i: usize| match i {
        0 => first,
        _ if i == count => last,
        _ => curve.point_at(fraction(i, count)),
    };
    (0..count).map(|i| Chord::piece(at(i), at(i + 1))).collect()
}

/// How many of a circle's `pieces` a `sweep` takes, 1 at least.
fn share(pieces: usize, sweep: f64) -> usize {
    #[allow(clippy::cast_precision_loss)]
    let wanted = pieces as f64 * (sweep / TAU);
    // Not a piece more for what is left in the last digits.
    #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
    let count = (wanted - 1e-9).ceil() as usize;
    count.max(1)
}

#[allow(clippy::cast_precision_loss)]
fn fraction(i: usize, count: usize) -> f64 {
    i as f64 / count as f64
}

#[cfg(test)]
#[path = "pattern_objects_tests.rs"]
mod tests;
