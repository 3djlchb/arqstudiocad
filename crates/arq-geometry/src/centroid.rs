//! The geometric center of a closed shape: the centroid of the area it
//! encloses, where AutoCAD's Geometric Center object snap (GCE) goes.
//!
//! Both are measured as a fan of triangles from the shape's first point,
//! so that coordinates far from the origin keep their precision: an
//! element of the fan has area `(x dy - y dx) / 2` and its centroid two
//! thirds of the way out.

use crate::arc::Arc;
use crate::point::Point2;
use crate::spline::Spline;
use crate::spline_curve::{GAUSS_W, GAUSS_X};
use crate::vector::Vector2;

/// Pieces each span of a spline is integrated in: five-point Gauss is exact
/// on each for a cubic, and within rounding for the rest.
const PIECES_PER_SPAN: usize = 8;

/// The area enclosed, signed (positive counterclockwise), and its first
/// moments about the fan's origin.
#[derive(Clone, Copy, Default)]
struct Moments {
    area: f64,
    x: f64,
    y: f64,
}

impl Moments {
    /// The centroid, from `origin`; none when the shape encloses no area
    /// next to its size.
    fn centroid(self, origin: Point2, size: f64) -> Option<Point2> {
        let area_floor = 1e-12 * size * size;
        if !(self.area.abs() > area_floor && self.x.is_finite() && self.y.is_finite()) {
            return None;
        }
        let offset = Vector2::new(self.x / self.area, self.y / self.area).ok()?;
        Some(origin + offset)
    }

    /// A piece of area `area` whose centroid is at `at` from the origin.
    fn add(&mut self, area: f64, at: Vector2) {
        self.area += area;
        self.x += area * at.x();
        self.y += area * at.y();
    }
}

/// The geometric center of a closed polyline: `vertices` in order, each
/// with the bulge of the segment that leaves it, the last segment running
/// back to the first vertex. Exact: its triangles and its arcs' circular
/// segments. `None` when it encloses no area (fewer than three vertices
/// in a line, or a path that cancels itself).
pub fn polyline_centroid(vertices: &[(Point2, f64)]) -> Option<Point2> {
    let (origin, _) = *vertices.first()?;
    let mut moments = Moments::default();
    let mut size: f64 = 0.0;
    for (i, &(start, bulge)) in vertices.iter().enumerate() {
        let (end, _) = vertices[(i + 1) % vertices.len()];
        let (a, b) = (start - origin, end - origin);
        size = size.max(a.length());
        moments.add(a.cross(b) / 2.0, (a + b) * (1.0 / 3.0));
        if bulge == 0.0 {
            continue;
        }
        let Ok((arc, _)) = Arc::from_bulge(start, end, bulge) else {
            continue;
        };
        // The circular segment between the chord and the arc: outside the
        // chord on the right of the way for a positive bulge, which adds
        // to a counterclockwise path's area.
        let (r, sweep) = (arc.radius(), arc.sweep());
        let area = r * r / 2.0 * sweep_minus_sine(sweep);
        let reach = 4.0 * r * (sweep / 2.0).sin().powi(3) / (3.0 * sweep_minus_sine(sweep));
        let Ok(out) = (arc.midpoint() - arc.center()).normalized() else {
            continue;
        };
        let at = (arc.center() - origin) + out * reach;
        moments.add(bulge.signum() * area, at);
        size = size.max(at.length());
    }
    moments.centroid(origin, size)
}

/// `t - sin t`, without the cancellation of the two for a small `t`.
fn sweep_minus_sine(t: f64) -> f64 {
    if t.abs() < 1e-2 {
        let t2 = t * t;
        t * t2 / 6.0 * (1.0 - t2 / 20.0 * (1.0 - t2 / 42.0 * (1.0 - t2 / 72.0)))
    } else {
        t - t.sin()
    }
}

impl Spline {
    /// Its geometric center: the centroid of the area it encloses, run
    /// back to its start by a straight line if it does not end there.
    /// `None` when it encloses no area next to its size.
    pub fn centroid(&self) -> Option<Point2> {
        let (from, _) = self.domain();
        let origin = self.point_at(from);
        let mut moments = Moments::default();
        let breaks = self.span_breaks();
        for span in breaks.windows(2) {
            let step = (span[1] - span[0]) / PIECES_PER_SPAN as f64;
            for piece in 0..PIECES_PER_SPAN {
                let a = span[0] + step * piece as f64;
                let (mid, half) = (a + step / 2.0, step / 2.0);
                for (x, w) in GAUSS_X.iter().zip(GAUSS_W) {
                    let (p, d) = self.point_and_derivative(mid + half * x);
                    let v = p - origin;
                    // The fan's element: area (v × d) du / 2, centroid
                    // two thirds of the way to v.
                    let element = v.cross(d) / 2.0 * w * half;
                    moments.add(element, v * (2.0 / 3.0));
                }
            }
        }
        // The closing chord runs through the fan's origin: it adds nothing.
        let b = self.bounds();
        moments.centroid(origin, b.width().hypot(b.height()))
    }
}

#[cfg(test)]
#[path = "centroid_tests.rs"]
mod tests;
