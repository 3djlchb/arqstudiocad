//! A sphere's face in its stereographic image (ADR 0033 delivery 3.1).
//!
//! The image is taken from a point of the sphere, the pole `p*`, onto the
//! plane through the center square to it, scaled by twice the radius:
//!
//! - a point `X` of the sphere, `d = (X − C) / R`, goes to
//!   `q = 2R (d·e1, d·e2) / (1 − d·p*)`; the point opposite the pole goes
//!   to the origin, where a unit of the image is a unit of the model;
//! - every circle on the sphere goes to a circle, or to a line when it
//!   passes through the pole, which is chosen away from every curve, so a
//!   plane's section stays exact;
//! - the map keeps angles, and turns with the face's outward normal, so a
//!   region on the left of its curves on the sphere is on their left in the
//!   image too.
//!
//! The part of a face round the pole goes to the outside of the others'
//! images: in a region it is closed by a square far beyond them, whose
//! sides are not edges of the face and are dropped when the parts are
//! lifted back.

use arq_geometry::{Point2, Point3, Trim, Vector2, Vector3};

use super::Span;
use crate::boolean::BooleanError;

/// The frame of a sphere's image: the pole and two directions square to
/// it, `e1 × e2` the outward normal at the point opposite the pole.
#[derive(Clone, Copy, Debug)]
pub(super) struct Image {
    pub(super) center: Point3,
    pub(super) r: f64,
    pub(super) pole: Vector3,
    pub(super) e1: Vector3,
    pub(super) e2: Vector3,
    /// +1 when the face's outside is away from the center, −1 toward it.
    pub(super) sigma: f64,
    /// Half the side of the square closing the part round the pole: beyond
    /// every curve's image.
    pub(super) reach: f64,
}

impl Image {
    /// The image of a sphere with its pole along `pole` (a unit vector),
    /// its outside away from the center when `sigma` is +1.
    pub(super) fn new(center: Point3, r: f64, pole: Vector3, sigma: f64, reach: f64) -> Self {
        let e1 = any_square_to(pole);
        // e1 × e2 = −pole for sigma +1: outward at the point opposite the
        // pole, where the image is centered.
        let e2 = e1.cross(pole) * sigma;
        Self {
            center,
            r,
            pole,
            e1,
            e2,
            sigma,
            reach,
        }
    }

    /// `p`, on the sphere, in the image.
    pub(super) fn flat(&self, p: Point3) -> [f64; 2] {
        let d = (p - self.center) / self.r;
        let s = d.dot(self.pole);
        let k = 2.0 * self.r / (1.0 - s).max(1e-300);
        [d.dot(self.e1) * k, d.dot(self.e2) * k]
    }

    /// The point of the sphere at `q` of the image.
    pub(super) fn lift(&self, q: [f64; 2]) -> Point3 {
        let (x, y) = (q[0] / (2.0 * self.r), q[1] / (2.0 * self.r));
        let rho2 = x * x + y * y;
        let d =
            (self.e1 * (2.0 * x) + self.e2 * (2.0 * y) + self.pole * (rho2 - 1.0)) / (rho2 + 1.0);
        self.center + d * self.r
    }

    /// The outward unit normal at `p`.
    pub(super) fn normal(&self, p: Point3) -> Vector3 {
        ((p - self.center) / self.r) * self.sigma
    }

    /// How far `p` lies outside the sphere, along its outward normal.
    pub(super) fn height(&self, p: Point3) -> f64 {
        self.sigma * ((p - self.center).length() - self.r)
    }
}

/// A unit vector square to the unit `v`.
fn any_square_to(v: Vector3) -> Vector3 {
    let pick = if v.x().abs() < 0.9 {
        Vector3::new(1.0, 0.0, 0.0)
    } else {
        Vector3::new(0.0, 1.0, 0.0)
    }
    .expect("finite");
    let w = pick - v * pick.dot(v);
    w.normalized().expect("not parallel")
}

/// The pole for a sphere about `center` farthest from every point of
/// `points` on it: the candidate whose nearest point makes the widest
/// angle from the center. Its angle, in radians, beside it.
pub(super) fn quiet_pole(center: Point3, points: &[Point3]) -> (Vector3, f64) {
    let dirs: Vec<Vector3> = points
        .iter()
        .filter_map(|p| (*p - center).normalized().ok())
        .collect();
    // Points spread evenly over the sphere (a Fibonacci lattice).
    let n = 400;
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let mut best = (Vector3::new(0.0, 0.0, 1.0).expect("finite"), -1.0);
    for i in 0..n {
        let z = 1.0 - 2.0 * (i as f64 + 0.5) / n as f64;
        let (s, c) = (golden * i as f64).sin_cos();
        let rho = (1.0 - z * z).sqrt();
        let Ok(candidate) = Vector3::new(rho * c, rho * s, z) else {
            continue;
        };
        let nearest = dirs
            .iter()
            .map(|d| d.dot(candidate).clamp(-1.0, 1.0).acos())
            .fold(std::f64::consts::PI, f64::min);
        if nearest > best.1 {
            best = (candidate, nearest);
        }
    }
    best
}

/// The axis for a sphere about `center` whose two poles lie farthest from
/// every point of `points` on it, so no edge of a face passes near a pole
/// of the surface's own angles, where measuring it converges slowly.
pub(super) fn quiet_axis(center: Point3, points: &[Point3]) -> Option<Vector3> {
    let dirs: Vec<Vector3> = points
        .iter()
        .filter_map(|p| (*p - center).normalized().ok())
        .collect();
    if dirs.is_empty() {
        return None;
    }
    let n = 400;
    let golden = std::f64::consts::PI * (3.0 - 5f64.sqrt());
    let mut best = (None, -1.0);
    for i in 0..n {
        // Half the sphere: an axis and its opposite are one.
        let z = 1.0 - (i as f64 + 0.5) / n as f64;
        let (s, c) = (golden * i as f64).sin_cos();
        let rho = (1.0 - z * z).sqrt();
        let Ok(candidate) = Vector3::new(rho * c, rho * s, z) else {
            continue;
        };
        let nearest = dirs
            .iter()
            .map(|d| d.dot(candidate).abs().clamp(0.0, 1.0).acos())
            .fold(std::f64::consts::FRAC_PI_2, f64::min);
        if nearest > best.1 {
            best = (Some(candidate), nearest);
        }
    }
    best.0
}

/// The half side of a square beyond the image of every point at least
/// `angle` from the pole: `2R cot(angle / 2)`, with room.
pub(super) fn reach_for(r: f64, angle: f64) -> f64 {
    let half = (angle / 2.0).max(1e-3);
    4.0 * r * (half.cos() / half.sin()) + 2.0 * r
}

/// The circle where the plane through `o` with unit normal `n` cuts the
/// sphere about `center` of radius `r`, a whole turn; none when the plane
/// misses it or touches it within `t`.
pub(super) fn plane_sphere(o: Point3, n: Vector3, center: Point3, r: f64, t: f64) -> Option<Span> {
    let dist = (o - center).dot(n);
    if dist.abs() >= r - t {
        return None;
    }
    let rho = (r * r - dist * dist).sqrt();
    let a = any_square_to(n);
    let b = n.cross(a);
    Some(Span::Arc {
        center: center + n * dist,
        a: a * rho,
        b: b * rho,
        start: 0.0,
        sweep: std::f64::consts::TAU,
    })
}

/// The circle through three points of a plane, its center and radius; none
/// when they lie on a line.
fn circle_through(p: [f64; 2], q: [f64; 2], s: [f64; 2]) -> Option<([f64; 2], f64)> {
    let (ax, ay) = (q[0] - p[0], q[1] - p[1]);
    let (bx, by) = (s[0] - p[0], s[1] - p[1]);
    let d = 2.0 * (ax * by - ay * bx);
    if d.abs() <= 1e-300 {
        return None;
    }
    let (a2, b2) = (ax * ax + ay * ay, bx * bx + by * by);
    let cx = (by * a2 - ay * b2) / d;
    let cy = (ax * b2 - bx * a2) / d;
    let radius = cx.hypot(cy);
    (radius.is_finite() && radius > 0.0).then_some(([p[0] + cx, p[1] + cy], radius))
}

/// The arc of a circle through `p` at its start, `m` within it and `s` at
/// its end, run from `p` through `m` to `s`, as a trim; a whole turn when
/// `whole`, `m` and `s` then two more points round it.
fn arc_trim(p: [f64; 2], m: [f64; 2], s: [f64; 2], whole: bool) -> Result<Trim, BooleanError> {
    let (c, _radius) = circle_through(p, m, s).ok_or(BooleanError::NonManifold)?;
    let angle = |q: [f64; 2]| (q[1] - c[1]).atan2(q[0] - c[0]);
    let (a0, am, a1) = (angle(p), angle(m), angle(s));
    // Counterclockwise when m lies on the way from p to s turning left.
    let ccw = ((m[0] - p[0]) * (s[1] - m[1]) - (m[1] - p[1]) * (s[0] - m[0])) > 0.0;
    let turn = |from: f64, to: f64| {
        let d = (to - from).rem_euclid(std::f64::consts::TAU);
        if ccw {
            d
        } else {
            -(std::f64::consts::TAU - d) % std::f64::consts::TAU
        }
    };
    let sweep = if whole {
        if ccw {
            std::f64::consts::TAU
        } else {
            -std::f64::consts::TAU
        }
    } else {
        let to_mid = turn(a0, am);
        let to_end = turn(a0, a1);
        // m lies between: the sweep to the end passes it.
        if to_end.abs() < to_mid.abs() {
            return Err(BooleanError::NonManifold);
        }
        to_end
    };
    let pt = |q: [f64; 2]| Point2::new(q[0], q[1]).map_err(super::geometry);
    let a = Vector2::new(p[0] - c[0], p[1] - c[1]).map_err(super::geometry)?;
    Ok(Trim::Ellipse {
        center: pt(c)?,
        a,
        b: a.perp(),
        start: 0.0,
        sweep,
    })
}

/// A circle's arc on the sphere, in the image: the circle through the
/// images of its start, middle and end.
pub(super) fn trim_of(image: &Image, span: &Span) -> Result<Trim, BooleanError> {
    let Span::Arc { sweep, .. } = *span else {
        return Err(BooleanError::NotSolid);
    };
    let whole = (sweep.abs() - std::f64::consts::TAU).abs() <= 1e-9;
    let f = |w: f64| image.flat(span.point(w));
    if whole {
        arc_trim(f(0.0), f(1.0 / 3.0), f(2.0 / 3.0), true)
    } else {
        arc_trim(f(0.0), f(0.5), f(1.0), false)
    }
}

/// A trim of the image lifted back to its circle's arc on the sphere; none
/// for a side of the square closing the part round the pole.
pub(super) fn span_of(image: &Image, trim: &Trim) -> Result<Option<Span>, BooleanError> {
    let Trim::Ellipse { sweep, .. } = *trim else {
        return Ok(None);
    };
    let lift = |w: f64| image.lift([trim.point(w).x(), trim.point(w).y()]);
    let whole = (sweep.abs() - std::f64::consts::TAU).abs() <= 1e-9;
    let (p, m, s) = if whole {
        (lift(0.0), lift(1.0 / 3.0), lift(2.0 / 3.0))
    } else {
        (lift(0.0), lift(0.5), lift(1.0))
    };
    // The circle in space through the three points: in their plane.
    let n = (m - p).cross(s - p).normalized().map_err(super::geometry)?;
    let u = (m - p).normalized().map_err(super::geometry)?;
    let v = n.cross(u);
    let to2 = |x: Point3| [(x - p).dot(u), (x - p).dot(v)];
    let (c2, radius) =
        circle_through([0.0, 0.0], to2(m), to2(s)).ok_or(BooleanError::NonManifold)?;
    let center = p + u * c2[0] + v * c2[1];
    let a = p - center;
    let b = n.cross(a);
    // b is a turned a quarter about n: from p through m, then, the arc
    // runs the way m lies from p.
    let angle = |x: Point3| {
        let w = x - center;
        w.dot(b).atan2(w.dot(a))
    };
    let tau = std::f64::consts::TAU;
    let (am, a1) = (angle(m).rem_euclid(tau), angle(s).rem_euclid(tau));
    let sweep = if whole {
        tau
    } else if am <= a1 {
        a1
    } else {
        a1 - tau
    };
    let _ = radius;
    Ok(Some(Span::Arc {
        center,
        a,
        b,
        start: 0.0,
        sweep,
    }))
}
