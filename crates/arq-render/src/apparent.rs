//! Apparent intersection in the 3D views (milestone 02.16): where two of
//! what is drawn seem to cross as the view sees them, though they may lie
//! at different depths, as AutoCAD's APP.
//!
//! What a view draws comes as polylines in space. A two-point one is a
//! straight edge, crossed exactly; one whose points all lie on one circle
//! is that circle's arc, crossed exactly with a straight edge (the plane
//! through the edge along the line of sight cuts the circle) and refined
//! by Newton's method from where its chords cross with another arc. Other
//! curves (ellipses, splines, a solid's curved edges that are not
//! circles) are crossed by the chords they are drawn with.

use arq_geometry::Point3;

use crate::View;

type V3 = [f64; 3];

/// An apparent intersection near the cursor.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Apparent {
    /// The point of the nearer of the two where they seem to cross.
    pub point: Point3,
    /// Where it is seen on the view's plane: across, and up.
    pub at: (f64, f64),
    /// How far that is from the cursor, on the view's plane.
    pub distance: f64,
}

/// The apparent intersections of `paths` (what candidate entities draw in
/// space, each a polyline) within `radius` of `cursor` on the view's plane
/// (across, up; world units), closest first, each place once. Two pieces
/// of one polyline are not crossed with each other.
pub fn apparent_intersections(
    paths: &[Vec<Point3>],
    view: View,
    cursor: (f64, f64),
    radius: f64,
) -> Vec<Apparent> {
    if !(radius.is_finite() && radius >= 0.0 && cursor.0.is_finite() && cursor.1.is_finite()) {
        return Vec::new();
    }
    let sight = unit(view.direction());
    let (right, up) = view.axes();
    let frame = Frame { sight, right, up };
    let pieces: Vec<Piece> = paths
        .iter()
        .filter_map(|path| Piece::of(path, &frame, cursor, radius))
        .collect();
    let mut found: Vec<Apparent> = Vec::new();
    for (k, a) in pieces.iter().enumerate() {
        for b in &pieces[k + 1..] {
            for (pa, pb) in a.crossings(b, &frame) {
                let at = frame.project(pa);
                let distance = (at.0 - cursor.0).hypot(at.1 - cursor.1);
                if distance > radius {
                    continue;
                }
                let nearer = if dot(pa, sight) >= dot(pb, sight) {
                    pa
                } else {
                    pb
                };
                if let Ok(point) = Point3::new(nearer[0], nearer[1], nearer[2]) {
                    found.push(Apparent {
                        point,
                        at,
                        distance,
                    });
                }
            }
        }
    }
    found.sort_by(|a, b| a.distance.total_cmp(&b.distance));
    // One a place, the nearest the viewer: a curve seen edge on shows two
    // of its points at one place.
    let depth =
        |a: &Apparent| a.point.x() * sight[0] + a.point.y() * sight[1] + a.point.z() * sight[2];
    let tie = 1e-9 * radius.max(1e-9);
    let mut out: Vec<Apparent> = Vec::with_capacity(found.len());
    for item in found {
        match out
            .iter_mut()
            .find(|q| (q.at.0 - item.at.0).hypot(q.at.1 - item.at.1) <= tie)
        {
            Some(kept) if depth(&item) > depth(kept) => *kept = item,
            Some(_) => {}
            None => out.push(item),
        }
    }
    out
}

/// The view's line of sight (toward the viewer) and its plane's axes.
struct Frame {
    sight: V3,
    right: V3,
    up: V3,
}

impl Frame {
    fn project(&self, p: V3) -> (f64, f64) {
        (dot(p, self.right), dot(p, self.up))
    }
}

/// A circle's arc in space, from `e1` toward `e2` by `sweep`.
struct Circle {
    center: V3,
    radius: f64,
    e1: V3,
    e2: V3,
    sweep: f64,
}

impl Circle {
    fn at(&self, t: f64) -> V3 {
        let (s, c) = t.sin_cos();
        add(
            self.center,
            add(
                scale(self.e1, self.radius * c),
                scale(self.e2, self.radius * s),
            ),
        )
    }

    fn tangent(&self, t: f64) -> V3 {
        let (s, c) = t.sin_cos();
        add(
            scale(self.e1, -self.radius * s),
            scale(self.e2, self.radius * c),
        )
    }

    /// The angle of `p`, a point on the circle, in `[0, 2π)`.
    fn angle(&self, p: V3) -> f64 {
        let d = sub(p, self.center);
        dot(d, self.e2)
            .atan2(dot(d, self.e1))
            .rem_euclid(std::f64::consts::TAU)
    }

    /// Whether angle `t` (any turn) is on the arc; the angle in its range.
    fn on_arc(&self, t: f64) -> Option<f64> {
        let tau = std::f64::consts::TAU;
        let t = t.rem_euclid(tau);
        let eps = 1e-9;
        if t <= self.sweep + eps {
            Some(t)
        } else if t >= tau - eps {
            Some(0.0)
        } else {
            None
        }
    }
}

/// One polyline near the cursor: its straight segments, or its circle.
/// Only pieces of different polylines are crossed.
struct Piece {
    /// Its chords near the cursor (all of them, for a circle's).
    chords: Vec<(V3, V3)>,
    circle: Option<Circle>,
}

impl Piece {
    fn of(points: &[Point3], frame: &Frame, cursor: (f64, f64), radius: f64) -> Option<Self> {
        let points: Vec<V3> = points.iter().map(|p| [p.x(), p.y(), p.z()]).collect();
        let all: Vec<(V3, V3)> = points.windows(2).map(|w| (w[0], w[1])).collect();
        let near = |&(a, b): &(V3, V3)| {
            segment_distance(frame.project(a), frame.project(b), cursor) <= radius
        };
        if !all.iter().any(near) {
            return None;
        }
        match circle_through(&points) {
            Some(circle) => Some(Self {
                chords: all,
                circle: Some(circle),
            }),
            None => Some(Self {
                chords: all.into_iter().filter(near).collect(),
                circle: None,
            }),
        }
    }

    /// The pairs of points, one on each, that the view sees at one place.
    fn crossings(&self, other: &Piece, frame: &Frame) -> Vec<(V3, V3)> {
        match (&self.circle, &other.circle) {
            (None, None) => self
                .chords
                .iter()
                .flat_map(|&a| {
                    other
                        .chords
                        .iter()
                        .filter_map(move |&b| segments(a, b, frame))
                })
                .collect(),
            (Some(c), None) => other
                .chords
                .iter()
                .flat_map(|&s| segment_circle(s, c, frame))
                .map(|(on_segment, on_circle)| (on_circle, on_segment))
                .collect(),
            (None, Some(c)) => self
                .chords
                .iter()
                .flat_map(|&s| segment_circle(s, c, frame))
                .collect(),
            (Some(a), Some(b)) => circles(self, a, other, b, frame),
        }
    }
}

/// Where two segments seem to cross: the point of each.
fn segments((a1, b1): (V3, V3), (a2, b2): (V3, V3), frame: &Frame) -> Option<(V3, V3)> {
    let (p, q) = (frame.project(a1), frame.project(a2));
    let r = (frame.project(b1).0 - p.0, frame.project(b1).1 - p.1);
    let s = (frame.project(b2).0 - q.0, frame.project(b2).1 - q.1);
    let denom = cross2(r, s);
    let size = (r.0.hypot(r.1)) * (s.0.hypot(s.1));
    if !above(size, 0.0) || denom.abs() <= 1e-12 * size {
        return None;
    }
    let qp = (q.0 - p.0, q.1 - p.1);
    let t = cross2(qp, s) / denom;
    let u = cross2(qp, r) / denom;
    let eps = 1e-9;
    if !(-eps..=1.0 + eps).contains(&t) || !(-eps..=1.0 + eps).contains(&u) {
        return None;
    }
    let (t, u) = (t.clamp(0.0, 1.0), u.clamp(0.0, 1.0));
    Some((lerp(a1, b1, t), lerp(a2, b2, u)))
}

/// Where a segment seems to cross a circle's arc, exactly: the plane
/// through the segment along the line of sight cuts the circle. The point
/// of the segment, then the circle's.
fn segment_circle((a, b): (V3, V3), c: &Circle, frame: &Frame) -> Vec<(V3, V3)> {
    let normal = cross(sub(b, a), frame.sight);
    let size = norm(normal);
    if !above(size, 0.0) {
        return Vec::new();
    }
    let m = scale(normal, 1.0 / size);
    // m·(center − a) + r (cos t m·e1 + sin t m·e2) = 0
    let ca = c.radius * dot(m, c.e1);
    let cb = c.radius * dot(m, c.e2);
    let rhs = -dot(m, sub(c.center, a));
    let amplitude = ca.hypot(cb);
    if !above(amplitude, 1e-12 * c.radius.max(1.0)) {
        return Vec::new();
    }
    let ratio = rhs / amplitude;
    if ratio.abs() > 1.0 + 1e-12 {
        return Vec::new();
    }
    let phase = cb.atan2(ca);
    let spread = ratio.clamp(-1.0, 1.0).acos();
    let (pa, pb) = (frame.project(a), frame.project(b));
    let along = (pb.0 - pa.0, pb.1 - pa.1);
    let length2 = along.0 * along.0 + along.1 * along.1;
    if !above(length2, 0.0) {
        return Vec::new();
    }
    let mut out = Vec::new();
    for t in [phase + spread, phase - spread] {
        let Some(t) = c.on_arc(t) else { continue };
        let p = c.at(t);
        let seen = frame.project(p);
        let s = ((seen.0 - pa.0) * along.0 + (seen.1 - pa.1) * along.1) / length2;
        if !(-1e-9..=1.0 + 1e-9).contains(&s) {
            continue;
        }
        out.push((lerp(a, b, s.clamp(0.0, 1.0)), p));
        if spread == 0.0 {
            break;
        }
    }
    out
}

/// Where two circles' arcs seem to cross: from where their chords cross,
/// refined by Newton's method on the two angles.
fn circles(pa: &Piece, a: &Circle, pb: &Piece, b: &Circle, frame: &Frame) -> Vec<(V3, V3)> {
    let mut out: Vec<(V3, V3)> = Vec::new();
    for &ca in &pa.chords {
        for &cb in &pb.chords {
            let Some((sa, sb)) = segments(ca, cb, frame) else {
                continue;
            };
            let Some((ta, tb)) = newton(a, a.angle(sa), b, b.angle(sb), frame) else {
                continue;
            };
            let (Some(ta), Some(tb)) = (a.on_arc(ta), b.on_arc(tb)) else {
                continue;
            };
            let found = (a.at(ta), b.at(tb));
            let tie = 1e-9 * a.radius.max(b.radius).max(1.0);
            if !out.iter().any(|(p, _)| norm(sub(*p, found.0)) <= tie) {
                out.push(found);
            }
        }
    }
    out
}

/// The angles at which the arcs are seen at one place, from `ta`, `tb`.
fn newton(a: &Circle, mut ta: f64, b: &Circle, mut tb: f64, frame: &Frame) -> Option<(f64, f64)> {
    let size = a.radius.max(b.radius).max(1.0);
    for _ in 0..32 {
        let (fa, fb) = (frame.project(a.at(ta)), frame.project(b.at(tb)));
        let f = (fa.0 - fb.0, fa.1 - fb.1);
        if f.0.hypot(f.1) <= 1e-13 * size {
            return Some((ta, tb));
        }
        let (da, db) = (frame.project(a.tangent(ta)), frame.project(b.tangent(tb)));
        // [da, −db] (Δa, Δb)ᵀ = −f
        let det = -da.0 * db.1 + db.0 * da.1;
        if det.abs() <= 1e-15 * size * size {
            return None;
        }
        let step_a = (-f.0 * -db.1 - (-db.0) * -f.1) / det;
        let step_b = (da.0 * -f.1 - (-f.0) * da.1) / det;
        ta += step_a;
        tb += step_b;
    }
    let (fa, fb) = (frame.project(a.at(ta)), frame.project(b.at(tb)));
    ((fa.0 - fb.0).hypot(fa.1 - fb.1) <= 1e-9 * size).then_some((ta, tb))
}

/// The circle a polyline is drawn on, when all its points (five at least,
/// as the views draw an arc) lie on one.
fn circle_through(points: &[V3]) -> Option<Circle> {
    let n = points.len();
    if n < 5 {
        return None;
    }
    let first = points[0];
    let last = points[n - 1];
    let closed = norm(sub(first, last)) <= 1e-12 * (1.0 + norm(first));
    let (p1, p2) = if closed {
        (points[n / 3], points[2 * n / 3])
    } else {
        (points[n / 2], last)
    };
    let a = sub(p1, first);
    let b = sub(p2, first);
    let axb = cross(a, b);
    let axb2 = dot(axb, axb);
    if !above(axb2, 0.0) {
        return None;
    }
    let center = add(
        first,
        scale(
            add(
                scale(cross(b, axb), dot(a, a)),
                scale(cross(axb, a), dot(b, b)),
            ),
            0.5 / axb2,
        ),
    );
    let radius = norm(sub(first, center));
    let normal = scale(axb, 1.0 / axb2.sqrt());
    let tol = 1e-9 * radius.max(norm(center)).max(1.0);
    let on = |p: &V3| {
        let d = sub(*p, center);
        (norm(d) - radius).abs() <= tol && dot(d, normal).abs() <= tol
    };
    if !(radius.is_finite() && radius > 0.0) || !points.iter().all(on) {
        return None;
    }
    let e1 = scale(sub(first, center), 1.0 / radius);
    let e2 = cross(normal, e1);
    let mut circle = Circle {
        center,
        radius,
        e1,
        e2,
        sweep: std::f64::consts::TAU,
    };
    if !closed {
        let end = circle.angle(last);
        circle.sweep = if end <= 1e-12 {
            std::f64::consts::TAU
        } else {
            end
        };
    }
    Some(circle)
}

/// Whether `x` is greater than `limit`: false for NaN, which then fails
/// every check it should pass.
fn above(x: f64, limit: f64) -> bool {
    x > limit
}

fn segment_distance(a: (f64, f64), b: (f64, f64), p: (f64, f64)) -> f64 {
    let d = (b.0 - a.0, b.1 - a.1);
    let length2 = d.0 * d.0 + d.1 * d.1;
    let t = if length2 > 0.0 {
        (((p.0 - a.0) * d.0 + (p.1 - a.1) * d.1) / length2).clamp(0.0, 1.0)
    } else {
        0.0
    };
    (a.0 + t * d.0 - p.0).hypot(a.1 + t * d.1 - p.1)
}

fn cross2(a: (f64, f64), b: (f64, f64)) -> f64 {
    a.0 * b.1 - a.1 * b.0
}

fn dot(a: V3, b: V3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn cross(a: V3, b: V3) -> V3 {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn add(a: V3, b: V3) -> V3 {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

fn sub(a: V3, b: V3) -> V3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

fn scale(a: V3, k: f64) -> V3 {
    [a[0] * k, a[1] * k, a[2] * k]
}

fn norm(a: V3) -> f64 {
    dot(a, a).sqrt()
}

fn unit(a: V3) -> V3 {
    scale(a, 1.0 / norm(a))
}

fn lerp(a: V3, b: V3, t: f64) -> V3 {
    add(a, scale(sub(b, a), t))
}

#[cfg(test)]
#[path = "apparent_tests.rs"]
mod tests;
