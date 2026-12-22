//! Marks along a curve by true length, as DIVIDE and MEASURE place them
//! (ADR 0066 D2): a line, an arc, a circle, an ellipse or its arc, a
//! spline, or a lightweight polyline of straight and bulged segments, open
//! or closed. Each mark is a point on the curve and the direction it runs
//! there. Lengths are measured along the curve itself, never along chords.

use crate::{Arc, Ellipse, Geometry2, GeometryError, GeometryResult, Line, Point2};
use std::f64::consts::{FRAC_PI_2, TAU};

/// The most marks one command places.
pub const MOST_STATIONS: usize = 100_000;

/// A mark on a curve: where it is, and the angle the curve runs at there
/// (radians, counterclockwise from East), which a block aligned with the
/// curve is turned to.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Station {
    /// The point on the curve.
    pub at: Point2,
    /// The direction the curve runs there.
    pub angle: f64,
}

/// One piece of a course: a curve, run backward when `reversed` (a
/// polyline's clockwise arc, stored counterclockwise).
#[derive(Clone, Debug)]
struct Piece {
    curve: Geometry2,
    reversed: bool,
    length: f64,
}

impl Piece {
    fn new(curve: Geometry2, reversed: bool) -> GeometryResult<Self> {
        let length = curve.length();
        if !length.is_finite() {
            return Err(GeometryError::NonFinite { what: "length" });
        }
        Ok(Self {
            curve,
            reversed,
            length,
        })
    }

    /// The station `distance` along the piece, in its running direction.
    fn station(&self, distance: f64) -> GeometryResult<Station> {
        let distance = distance.clamp(0.0, self.length);
        let along = if self.reversed {
            self.length - distance
        } else {
            distance
        };
        let (at, angle) = match self.curve {
            Geometry2::Line(line) => (line.point_at_distance(along)?, line.direction().angle()),
            Geometry2::Circle(circle) => {
                let turn = along / circle.radius();
                (circle.point_at_distance(along)?, turn + FRAC_PI_2)
            }
            Geometry2::Arc(arc) => {
                let at = arc.point_at_distance(along)?;
                (at, (at - arc.center()).angle() + FRAC_PI_2)
            }
            Geometry2::Ellipse(ellipse) => {
                let t = ellipse.param_at_distance(along);
                (ellipse.point_at_param(t), ellipse.derivative_at(t).angle())
            }
            Geometry2::Spline(ref spline) => {
                let u = spline.param_at_distance(along)?;
                (spline.point_at(u), spline.derivative_at(u).angle())
            }
        };
        let angle = if self.reversed {
            angle + TAU / 2.0
        } else {
            angle
        };
        Ok(Station {
            at,
            angle: crate::angle::normalize(angle),
        })
    }
}

/// A curve to mark, run from its start: a closed one from where AutoCAD
/// starts it (a circle at East, a closed polyline at its first vertex, a
/// whole ellipse at the end of its major axis).
#[derive(Clone, Debug)]
pub struct Course {
    pieces: Vec<Piece>,
    closed: bool,
    length: f64,
}

impl Course {
    /// The course of one curve.
    pub fn of_curve(curve: &Geometry2) -> GeometryResult<Self> {
        let curve = match *curve {
            // A whole ellipse starts at the end of its major axis.
            Geometry2::Ellipse(e) if e.is_full() => Geometry2::Ellipse(Ellipse::new(
                e.center(),
                e.major_axis(),
                e.ratio(),
                0.0,
                0.0,
            )?),
            ref other => other.clone(),
        };
        let closed = curve.is_closed();
        Self::of(vec![Piece::new(curve, false)?], closed)
    }

    /// The course of a lightweight polyline's vertices and bulges, the last
    /// vertex's bulge closing it when `closed`.
    pub fn of_polyline(vertices: &[(Point2, f64)], closed: bool) -> GeometryResult<Self> {
        let mut pieces = Vec::with_capacity(vertices.len());
        let count = if closed {
            vertices.len()
        } else {
            vertices.len().saturating_sub(1)
        };
        for i in 0..count {
            let (start, bulge) = vertices[i];
            let end = vertices[(i + 1) % vertices.len()].0;
            if start == end {
                continue; // a repeated vertex adds nothing
            }
            let piece = if bulge == 0.0 {
                Piece::new(Geometry2::Line(Line::new(start, end)?), false)?
            } else {
                let (arc, reversed) = Arc::from_bulge(start, end, bulge)?;
                Piece::new(Geometry2::Arc(arc), reversed)?
            };
            pieces.push(piece);
        }
        Self::of(pieces, closed)
    }

    fn of(pieces: Vec<Piece>, closed: bool) -> GeometryResult<Self> {
        let length: f64 = pieces.iter().map(|p| p.length).sum();
        if !length.is_finite() {
            return Err(GeometryError::NonFinite { what: "length" });
        }
        if pieces.is_empty() || length <= 0.0 {
            return Err(GeometryError::ZeroLength);
        }
        Ok(Self {
            pieces,
            closed,
            length,
        })
    }

    /// Its length.
    pub fn length(&self) -> f64 {
        self.length
    }

    /// Whether it comes back to its start.
    pub fn is_closed(&self) -> bool {
        self.closed
    }

    /// Where it starts and ends (one point when closed).
    pub fn ends(&self) -> GeometryResult<(Point2, Point2)> {
        Ok((self.station(0.0)?.at, self.station(self.length)?.at))
    }

    /// The station `distance` along it from its start; at a vertex, the
    /// piece that leaves it.
    pub fn station(&self, distance: f64) -> GeometryResult<Station> {
        if !distance.is_finite() {
            return Err(GeometryError::NonFinite { what: "distance" });
        }
        let mut left = distance.clamp(0.0, self.length);
        let last = self.pieces.len() - 1;
        for (i, piece) in self.pieces.iter().enumerate() {
            if left < piece.length || i == last {
                return piece.station(left);
            }
            left -= piece.length;
        }
        unreachable!("a course has a piece")
    }

    /// DIVIDE: the marks cutting it into `count` parts of equal length:
    /// `count - 1` when open, `count` when closed, the first at its start.
    pub fn divide(&self, count: usize) -> GeometryResult<Vec<Station>> {
        if !(2..=MOST_STATIONS).contains(&count) {
            return Err(GeometryError::OutOfRange {
                what: "number of segments",
            });
        }
        let step = self.length / count as f64;
        let first = usize::from(!self.closed);
        (first..count)
            .map(|k| self.station(step * k as f64))
            .collect()
    }

    /// MEASURE: a mark every `length` along it, from its start, or from
    /// its end when `from_end` (an open curve picked nearer its end); the
    /// remainder is left at the far end, and neither end is marked.
    pub fn measure(&self, length: f64, from_end: bool) -> GeometryResult<Vec<Station>> {
        if !(length.is_finite() && length > 0.0) {
            return Err(GeometryError::OutOfRange {
                what: "segment length",
            });
        }
        // A mark within roundoff of the far end is that end, not a mark.
        let slack = 1e-9 * self.length;
        let marks = ((self.length - slack) / length).floor();
        if marks > MOST_STATIONS as f64 {
            return Err(GeometryError::OutOfRange {
                what: "number of marks",
            });
        }
        let from_end = from_end && !self.closed;
        (1..=marks as usize)
            .map(|k| {
                let distance = length * k as f64;
                self.station(if from_end {
                    self.length - distance
                } else {
                    distance
                })
            })
            .collect()
    }
}

#[cfg(test)]
#[path = "stations_tests.rs"]
mod tests;
