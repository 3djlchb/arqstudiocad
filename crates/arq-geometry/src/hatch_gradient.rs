//! An area filled from one color to another (ADR 0070 D3): AutoCAD's nine
//! gradients, five figures and four of them with their colors changed over.
//!
//! What a color is, nobody here knows: a gradient gives its *shade* at each
//! point, 0 where the first color is and 1 where the second is. It is drawn
//! as triangles with a shade at each corner, small enough for the shade to
//! run evenly between them.

use std::f64::consts::PI;
use std::sync::{Arc, OnceLock};

use crate::hatch_area::HatchArea;
use crate::point::Point2;
use crate::transform::Transform2;
use crate::vector::Vector2;

/// How far a triangle's shade, even between its corners, may stray from the
/// gradient's: about two of the 255 steps of a color.
const FINE: f64 = 0.008;
/// And where it is seen small.
const ROUGH: f64 = 0.03;
/// Seen smaller than this many times the error allowed, it is small: 40
/// pixels at the quarter of a pixel the renderers allow.
const SMALL: f64 = 160.0;
/// No side is cut shorter than this part of the area's size.
const SHORTEST: f64 = 1.0 / 256.0;

/// The figure a gradient draws, seen with its angle at 0.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum GradientFigure {
    /// From the first color at the left to the second at the right.
    Linear,
    /// The second color down the middle, the first at both sides.
    Cylinder,
    /// The second color at the center, the first at the corners.
    Spherical,
    /// The second color at the middle of the bottom, the first at the top.
    Hemispherical,
    /// The second color along the bottom, the first along the top, a little
    /// higher in the middle.
    Curved,
}

/// How an area goes from one color to the other.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Gradient {
    /// The figure it draws.
    pub figure: GradientFigure,
    /// Whether its two colors change places.
    pub inverted: bool,
    /// How far the figure is turned, in radians.
    pub angle: f64,
    /// Whether what is up in the figure is down, once turned: the mirror
    /// image of a figure is not one turned.
    pub mirrored: bool,
    /// How far the figure moves up and to the left, from 0, centered, to 1:
    /// as if the light came from there.
    pub shift: f64,
}

/// An area and the gradient that fills it, whole within its box.
#[derive(Clone, Debug)]
pub struct HatchGradient {
    area: Arc<HatchArea>,
    gradient: Gradient,
    frame: Frame,
    /// Worked out when first asked for.
    fine: OnceLock<ShadedArea>,
    rough: OnceLock<ShadedArea>,
}

/// An area as a gradient fills it, cut so that the shade runs evenly between
/// the points given.
#[derive(Clone, Debug)]
pub struct ShadedArea {
    /// Its loops, each closed without repeating its first point, and the
    /// shade at each point.
    pub outlines: Vec<Vec<(Point2, f64)>>,
    /// The triangles that fill it, none over another.
    pub triangles: Vec<ShadedTriangle>,
}

/// A triangle and the shade at each of its corners.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ShadedTriangle {
    /// Its corners, counterclockwise.
    pub corners: [Point2; 3],
    /// How far each is from the first color, 0, to the second, 1.
    pub shades: [f64; 3],
}

/// The box around the area, turned as the figure is.
#[derive(Clone, Copy, Debug)]
struct Frame {
    center: Point2,
    right: Vector2,
    up: Vector2,
    /// Half its width and half its height, never 0.
    half: (f64, f64),
}

impl PartialEq for HatchGradient {
    fn eq(&self, other: &Self) -> bool {
        self.area == other.area && self.gradient == other.gradient
    }
}

impl HatchGradient {
    /// `area` filled with `gradient`; `None` when its numbers are not finite.
    pub fn new(area: Arc<HatchArea>, gradient: Gradient) -> Option<Self> {
        if !gradient.shift.is_finite() {
            return None;
        }
        let (sin, cos) = gradient.angle.sin_cos();
        let right = Vector2::new(cos, sin).ok()?;
        let up = if gradient.mirrored {
            Vector2::new(sin, -cos)
        } else {
            Vector2::new(-sin, cos)
        }
        .ok()?;
        let origin = area.bounds().center();
        let (mut low, mut high) = ((f64::MAX, f64::MAX), (f64::MIN, f64::MIN));
        for &p in area.filled(0.0).outlines.iter().flatten() {
            let from = p - origin;
            let (x, y) = (from.dot(right), from.dot(up));
            low = (low.0.min(x), low.1.min(y));
            high = (high.0.max(x), high.1.max(y));
        }
        let middle = ((low.0 + high.0) / 2.0, (low.1 + high.1) / 2.0);
        let center = origin + right * middle.0 + up * middle.1;
        let tiny = f64::MIN_POSITIVE;
        Some(Self {
            area,
            gradient: Gradient {
                shift: gradient.shift.clamp(0.0, 1.0),
                ..gradient
            },
            frame: Frame {
                center: Point2::new(center.x(), center.y()).ok()?,
                right,
                up,
                half: (
                    ((high.0 - low.0) / 2.0).max(tiny),
                    ((high.1 - low.1) / 2.0).max(tiny),
                ),
            },
            fine: OnceLock::new(),
            rough: OnceLock::new(),
        })
    }

    /// The area it fills.
    pub fn area(&self) -> &Arc<HatchArea> {
        &self.area
    }

    /// The same turned by `angle` radians about `center`; `None` when it
    /// goes out of reach.
    pub fn turned(&self, center: Point2, angle: f64) -> Option<Self> {
        let turn = Transform2::rotation(center, angle).ok()?;
        Self::new(
            Arc::new(self.area.transformed(turn)?),
            Gradient {
                angle: self.gradient.angle + angle,
                ..self.gradient
            },
        )
    }

    /// How far `p` is from the first color, 0, to the second, 1.
    pub fn shade(&self, p: Point2) -> f64 {
        let Frame {
            center,
            right,
            up,
            half: (wide, high),
        } = self.frame;
        let from = p - center;
        // From -1 at the left and at the bottom to 1; the figure, moved half
        // way to the corner at most.
        let moved = self.gradient.shift / 2.0;
        let x = from.dot(right) / wide + moved;
        let y = from.dot(up) / high - moved;
        // The second color's place is `x`, `y`, and the first's the corner
        // farthest from it: how far one is from the other.
        let round = |y: f64, reach: f64| {
            let far = (wide * (1.0 + moved)).hypot(high * reach);
            fade((x * wide).hypot(y * high) / far)
        };
        let shade = match self.gradient.figure {
            GradientFigure::Linear => (x + 1.0) / 2.0,
            // A fifth of it, in the middle, is all of the second color.
            GradientFigure::Cylinder => (1.0 - x.abs()) / 0.8,
            GradientFigure::Spherical => round(y, 1.0 + moved),
            GradientFigure::Hemispherical => round(y + 1.0, 2.0),
            GradientFigure::Curved => {
                let ridge = 1.0 - 0.13 * fade(x.abs());
                fade(((y + 1.0) / 2.0).abs() * ridge)
            }
        }
        .clamp(0.0, 1.0);
        if self.gradient.inverted {
            1.0 - shade
        } else {
            shade
        }
    }

    /// How it is filled: its arcs and shades coarser when it is seen so small
    /// that a stray of `error` is much of it.
    pub fn shaded(&self, error: f64) -> &ShadedArea {
        let bounds = self.area.bounds();
        let extent = bounds.width().max(bounds.height());
        let (kept, stray, arcs) = if extent <= SMALL * error {
            (&self.rough, ROUGH, error)
        } else {
            (&self.fine, FINE, 0.0)
        };
        kept.get_or_init(|| {
            let filled = self.area.filled(arcs);
            let limits = (stray, extent * SHORTEST);
            let mut triangles = Vec::new();
            for &corners in &filled.triangles {
                self.cut(corners, limits, &mut triangles);
            }
            let outlines = filled.outlines.iter().map(|points| {
                let sides = (0..points.len()).map(|i| (points[i], points[(i + 1) % points.len()]));
                let cut = sides.flat_map(|(a, b)| self.along(a, b, limits));
                cut.map(|p| (p, self.shade(p))).collect()
            });
            ShadedArea {
                outlines: outlines.collect(),
                triangles,
            }
        })
    }

    /// The straight line from `a` to `b` in pieces along which the shade
    /// runs evenly: where each starts.
    fn along(&self, a: Point2, b: Point2, limits: (f64, f64)) -> Vec<Point2> {
        let mut starts = Vec::new();
        let mut left = vec![(a, b)];
        while let Some((from, to)) = left.pop() {
            if let Some(middle) = self.bend(from, to, limits) {
                left.push((middle, to));
                left.push((from, middle));
            } else {
                starts.push(from);
            }
        }
        starts
    }

    /// `corners` in triangles whose sides' shades run evenly. A side is cut
    /// or not by itself alone, so the two triangles that share it agree.
    fn cut(&self, corners: [Point2; 3], limits: (f64, f64), out: &mut Vec<ShadedTriangle>) {
        let mut left = vec![corners];
        while let Some([a, b, c]) = left.pop() {
            let (ab, bc, ca) = (
                self.bend(a, b, limits),
                self.bend(b, c, limits),
                self.bend(c, a, limits),
            );
            match (ab, bc, ca) {
                (None, None, None) => out.push(ShadedTriangle {
                    corners: [a, b, c],
                    shades: [a, b, c].map(|p| self.shade(p)),
                }),
                (Some(m), None, None) => left.extend([[a, m, c], [m, b, c]]),
                (None, Some(m), None) => left.extend([[b, m, a], [m, c, a]]),
                (None, None, Some(m)) => left.extend([[c, m, b], [m, a, b]]),
                (Some(m), Some(n), None) => left.extend([[m, b, n], [a, m, n], [a, n, c]]),
                (None, Some(m), Some(n)) => left.extend([[m, c, n], [b, m, n], [b, n, a]]),
                (Some(n), None, Some(m)) => left.extend([[m, a, n], [c, m, n], [c, n, b]]),
                (Some(m), Some(n), Some(o)) => {
                    left.extend([[a, m, o], [m, b, n], [o, n, c], [m, n, o]]);
                }
            }
        }
    }

    /// The middle of the side from `a` to `b`, when the shade does not run
    /// evenly along it.
    fn bend(&self, a: Point2, b: Point2, (stray, shortest): (f64, f64)) -> Option<Point2> {
        if a.distance_to(b) <= shortest {
            return None;
        }
        let (from, to) = (self.shade(a), self.shade(b));
        // The same points, whichever of its ends comes first.
        let strays = [1.0, 2.0, 3.0].iter().any(|quarter| {
            let t = quarter / 4.0;
            (self.shade(a.lerp(b, t)) - (from + (to - from) * t)).abs() > stray
        });
        let middle = Point2::new((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0);
        strays.then_some(middle.ok()).flatten()
    }
}

/// From 1 at 0 to 0 at 1 and beyond, slowly at both ends.
fn fade(distance: f64) -> f64 {
    (1.0 + (PI * distance.min(1.0)).cos()) / 2.0
}

#[cfg(test)]
#[path = "hatch_gradient_tests.rs"]
mod tests;
