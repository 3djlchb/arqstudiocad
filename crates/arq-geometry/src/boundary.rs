//! The loop around a point, as BOUNDARY finds it (ADR 0066 D3, D5): the
//! objects are split where they cross or touch, the pieces that lead
//! nowhere are dropped, and the rest bound faces of the plane. The loop
//! around a point is the smallest face it is in; its islands are the
//! outlines of the other groups of pieces directly inside that face.
//!
//! Each face is traced by turning as far left as possible at each joint,
//! the rule REGION chains its loops by ([`closed_loops`](crate::closed_loops)).

use std::f64::consts::TAU;

use crate::arc::Arc;
use crate::bounds::Bounds2;
use crate::geometry::Geometry2;
use crate::intersect::intersect;
use crate::line::Line;
use crate::loops::{Run, left_of, turn};
use crate::point::Point2;
use crate::tolerance::Tolerance;

/// What BOUNDARY finds around a point: the loop it is in and, when asked
/// for, the islands inside that loop.
#[derive(Clone, Debug, PartialEq)]
pub struct Boundary {
    /// The loop around the point, counterclockwise.
    pub outer: Vec<Run>,
    /// The area the loop encloses, its islands not taken off.
    pub area: f64,
    /// The outlines of the islands directly inside it.
    pub islands: Vec<Vec<Run>>,
}

/// The loop around `point` that `objects` make, each a chain of runs, split
/// where they cross or touch; with `islands`, the outlines of what lies
/// inside it too. `None` when no loop goes round the point.
pub fn boundary_around(
    objects: &[Vec<Run>],
    point: Point2,
    islands: bool,
    tol: Tolerance,
) -> Option<Boundary> {
    let plane = Plane::of(objects, tol);
    let faces = plane.faces();
    // The smallest bounded face the point is in.
    let inside = |f: &Face| f.area > 0.0 && contains(&f.runs, point);
    let chosen = faces
        .iter()
        .filter(|f| inside(f))
        .min_by(|a, b| a.area.total_cmp(&b.area))?;
    let mut found = Vec::new();
    if islands {
        // Each group's outline, its one clockwise face, when the chosen
        // face is the smallest face of the other groups around it. The
        // chosen face's own group never is: only other groups count.
        for (k, outline) in faces.iter().enumerate() {
            if outline.area >= 0.0 {
                continue;
            }
            let at = outline.runs[0].start();
            let around = faces
                .iter()
                .filter(|f| f.area > 0.0 && f.group != outline.group && contains(&f.runs, at))
                .min_by(|a, b| a.area.total_cmp(&b.area));
            if around.is_some_and(|f| std::ptr::eq(f, chosen)) {
                found.push(tidy(faces[k].runs.clone(), tol));
            }
        }
    }
    Some(Boundary {
        outer: tidy(chosen.runs.clone(), tol),
        area: chosen.area,
        islands: found,
    })
}

/// A face of the plane the pieces bound: its runs, counterclockwise round a
/// bounded face, clockwise round a group's outline; its signed area; and
/// the group of connected pieces it belongs to.
struct Face {
    runs: Vec<Run>,
    area: f64,
    group: usize,
}

/// The pieces of the objects, split where they cross or touch, that bound
/// faces: their joints, and each piece's ends and group.
struct Plane {
    pieces: Vec<Run>,
    ends: Vec<(usize, usize)>,
    group: Vec<usize>,
    joints: usize,
}

impl Plane {
    fn of(objects: &[Vec<Run>], tol: Tolerance) -> Self {
        let runs: Vec<Run> = objects
            .iter()
            .flatten()
            .filter(|r| matches!(r.curve, Geometry2::Line(_) | Geometry2::Arc(_)))
            .map(|r| Run {
                curve: r.curve.clone(),
                backward: false,
            })
            .collect();
        let pieces = dedupe(split(&runs, tol), tol);
        // Joints, and the pieces between them.
        let mut joints: Vec<Point2> = Vec::new();
        let mut joint = |p: Point2| match joints.iter().position(|q| q.approx_eq(p, tol)) {
            Some(k) => k,
            None => {
                joints.push(p);
                joints.len() - 1
            }
        };
        let mut ends: Vec<(usize, usize)> = pieces
            .iter()
            .map(|r| (joint(r.start()), joint(r.end())))
            .collect();
        let mut kept: Vec<bool> = ends.iter().map(|(a, b)| a != b).collect();
        // Pieces that lead nowhere bound no face: drop them until none is left.
        loop {
            let mut degree = vec![0usize; joints.len()];
            for (k, &(a, b)) in ends.iter().enumerate() {
                if kept[k] {
                    degree[a] += 1;
                    degree[b] += 1;
                }
            }
            let mut dropped = false;
            for (k, &(a, b)) in ends.iter().enumerate() {
                if kept[k] && (degree[a] < 2 || degree[b] < 2) {
                    kept[k] = false;
                    dropped = true;
                }
            }
            if !dropped {
                break;
            }
        }
        let pieces: Vec<Run> = pieces
            .into_iter()
            .zip(&kept)
            .filter_map(|(r, &k)| k.then_some(r))
            .collect();
        ends = ends
            .into_iter()
            .zip(&kept)
            .filter_map(|(e, &k)| k.then_some(e))
            .collect();
        // Groups of connected pieces.
        let mut parent: Vec<usize> = (0..joints.len()).collect();
        fn root(parent: &mut [usize], mut k: usize) -> usize {
            while parent[k] != k {
                parent[k] = parent[parent[k]];
                k = parent[k];
            }
            k
        }
        for &(a, b) in &ends {
            let (ra, rb) = (root(&mut parent, a), root(&mut parent, b));
            parent[ra] = rb;
        }
        let group = ends.iter().map(|&(a, _)| root(&mut parent, a)).collect();
        Self {
            pieces,
            ends,
            group,
            joints: joints.len(),
        }
    }

    /// Piece `k` run `ahead` (from its start) or back, and the joints it
    /// leaves and reaches.
    fn half(&self, k: usize, ahead: bool) -> (Run, usize, usize) {
        let (a, b) = self.ends[k];
        if ahead {
            (self.pieces[k].clone(), a, b)
        } else {
            (self.pieces[k].reversed(), b, a)
        }
    }

    /// Every face, each traced once along each piece's either side.
    fn faces(&self) -> Vec<Face> {
        let mut leaving: Vec<Vec<(usize, bool)>> = vec![Vec::new(); self.joints];
        for (k, &(a, b)) in self.ends.iter().enumerate() {
            leaving[a].push((k, true));
            leaving[b].push((k, false));
        }
        let mut seen = vec![[false; 2]; self.pieces.len()];
        let mut faces = Vec::new();
        for k in 0..self.pieces.len() {
            for ahead in [true, false] {
                if seen[k][usize::from(ahead)] {
                    continue;
                }
                let mut runs = Vec::new();
                let (mut at, mut way) = (k, ahead);
                // Each half is in one face: the walk ends where it began.
                for _ in 0..=2 * self.pieces.len() {
                    seen[at][usize::from(way)] = true;
                    let (run, _, to) = self.half(at, way);
                    let mut best: Option<((usize, bool), (f64, f64))> = None;
                    for &(next, next_way) in &leaving[to] {
                        if next == at {
                            continue; // back along the same piece
                        }
                        let key = turn(&run, &self.half(next, next_way).0);
                        if best.is_none_or(|(_, b)| left_of(key, b)) {
                            best = Some(((next, next_way), key));
                        }
                    }
                    runs.push(run);
                    let Some(((next, next_way), _)) = best else {
                        break;
                    };
                    (at, way) = (next, next_way);
                    if (at, way) == (k, ahead) {
                        break;
                    }
                }
                let area = runs.iter().map(swept).sum::<f64>() / 2.0;
                faces.push(Face {
                    runs,
                    area,
                    group: self.group[k],
                });
            }
        }
        faces
    }
}

/// The runs split where they cross, touch or overlap one another.
fn split(runs: &[Run], tol: Tolerance) -> Vec<Run> {
    let bounds: Vec<Option<Bounds2>> = runs
        .iter()
        .map(|r| r.curve.bounds().expanded(tol.linear()).ok())
        .collect();
    let mut cuts: Vec<Vec<Point2>> = vec![Vec::new(); runs.len()];
    for i in 0..runs.len() {
        for j in i + 1..runs.len() {
            if let (Some(a), Some(b)) = (bounds[i], bounds[j])
                && !a.intersects(b, tol)
            {
                continue;
            }
            let meet = intersect(&runs[i].curve, &runs[j].curve, tol);
            let mut at: Vec<Point2> = meet.points().to_vec();
            for shared in meet.overlaps() {
                if let Some((a, b)) = ends_of(shared) {
                    at.extend([a, b]);
                }
            }
            cuts[i].extend(at.iter().copied());
            cuts[j].extend(at);
        }
    }
    runs.iter()
        .zip(cuts)
        .flat_map(|(r, at)| cut(r, &at, tol))
        .collect()
}

/// A segment's or an arc's ends.
fn ends_of(curve: &Geometry2) -> Option<(Point2, Point2)> {
    match *curve {
        Geometry2::Line(l) => Some((l.start(), l.end())),
        Geometry2::Arc(a) => Some((a.start_point(), a.end_point())),
        _ => None,
    }
}

/// Run `r` (forward) cut at the points `at` along it.
fn cut(r: &Run, at: &[Point2], tol: Tolerance) -> Vec<Run> {
    let piece = |curve| Run {
        curve,
        backward: false,
    };
    match r.curve {
        Geometry2::Line(l) => {
            let length = l.length();
            let mut ts: Vec<f64> = at
                .iter()
                .map(|&p| l.closest_parameter(p))
                .filter(|t| t * length > tol.linear() && (1.0 - t) * length > tol.linear())
                .collect();
            ts.sort_by(f64::total_cmp);
            ts.dedup_by(|a, b| (*a - *b) * length <= tol.linear());
            let mut out = Vec::with_capacity(ts.len() + 1);
            let mut from = l.start();
            for t in ts {
                let to = l.point_at(t);
                if let Ok(line) = Line::new(from, to) {
                    out.push(piece(Geometry2::Line(line)));
                }
                from = to;
            }
            if let Ok(line) = Line::new(from, l.end()) {
                out.push(piece(Geometry2::Line(line)));
            }
            out
        }
        Geometry2::Arc(a) => {
            let sweep = a.sweep();
            let reach = |p: Point2| {
                let angle = (p - a.center()).angle() - a.start_angle();
                angle.rem_euclid(TAU)
            };
            let mut ts: Vec<f64> = at
                .iter()
                .map(|&p| reach(p))
                .filter(|t| {
                    t * a.radius() > tol.linear() && (sweep - t) * a.radius() > tol.linear()
                })
                .collect();
            ts.sort_by(f64::total_cmp);
            ts.dedup_by(|x, y| (*x - *y) * a.radius() <= tol.linear());
            let mut out = Vec::with_capacity(ts.len() + 1);
            let mut from = a.start_angle();
            for t in ts {
                let to = a.start_angle() + t;
                if let Ok(arc) = Arc::new(a.center(), a.radius(), from, to) {
                    out.push(piece(Geometry2::Arc(arc)));
                }
                from = to;
            }
            if let Ok(arc) = Arc::new(a.center(), a.radius(), from, a.start_angle() + sweep) {
                out.push(piece(Geometry2::Arc(arc)));
            }
            out
        }
        _ => Vec::new(),
    }
}

/// The pieces with those that run along another dropped: two are one when
/// they share their ends and their middle.
fn dedupe(pieces: Vec<Run>, tol: Tolerance) -> Vec<Run> {
    let mut out: Vec<Run> = Vec::with_capacity(pieces.len());
    for p in pieces {
        let (a, b, m) = (p.start(), p.end(), middle(&p));
        let same = out.iter().any(|q| {
            let (c, d) = (q.start(), q.end());
            let ends = (a.approx_eq(c, tol) && b.approx_eq(d, tol))
                || (a.approx_eq(d, tol) && b.approx_eq(c, tol));
            ends && m.approx_eq(middle(q), tol)
        });
        if !same && p.curve.length() > tol.linear() {
            out.push(p);
        }
    }
    out
}

/// The middle of a segment or an arc.
fn middle(r: &Run) -> Point2 {
    match r.curve {
        Geometry2::Line(l) => l.midpoint(),
        Geometry2::Arc(a) => a.midpoint(),
        _ => r.start(),
    }
}

/// Twice the area run `r` sweeps about the origin, counterclockwise
/// positive, with an arc's bulge beyond its chord.
fn swept(r: &Run) -> f64 {
    let (p, q) = (r.start(), r.end());
    let chord = p.x() * q.y() - q.x() * p.y();
    let bulge = match r.curve {
        Geometry2::Arc(a) => {
            let t = a.sweep();
            let segment = a.radius() * a.radius() * (t - t.sin());
            if r.backward { -segment } else { segment }
        }
        _ => 0.0,
    };
    chord + bulge
}

/// Whether `p` is inside the closed loop of `runs`, its arcs followed
/// closely enough for a point picked away from them.
fn contains(runs: &[Run], p: Point2) -> bool {
    let mut outline = Vec::new();
    for r in runs {
        match r.curve {
            Geometry2::Arc(a) => {
                let steps = ((a.sweep() / (TAU / 256.0)).ceil() as usize).max(4);
                for k in 0..steps {
                    let t = k as f64 / steps as f64;
                    let t = if r.backward { 1.0 - t } else { t };
                    outline.push(a.point_at(t));
                }
            }
            _ => outline.push(r.start()),
        }
    }
    let n = outline.len();
    let mut inside = false;
    for k in 0..n {
        let (a, b) = (outline[k], outline[(k + 1) % n]);
        if (a.y() > p.y()) != (b.y() > p.y()) {
            let x = a.x() + (p.y() - a.y()) / (b.y() - a.y()) * (b.x() - a.x());
            if x > p.x() {
                inside = !inside;
            }
        }
    }
    inside
}

/// The loop with consecutive runs of one segment or one arc joined again.
fn tidy(runs: Vec<Run>, tol: Tolerance) -> Vec<Run> {
    let mut out: Vec<Run> = Vec::with_capacity(runs.len());
    for r in runs {
        if let Some(last) = out.last_mut()
            && let Some(joined) = join(last, &r, tol)
        {
            *last = joined;
            continue;
        }
        out.push(r);
    }
    // The last and the first, round the loop's start.
    if out.len() > 2
        && let Some(joined) = join(&out[out.len() - 1], &out[0], tol)
    {
        out[0] = joined;
        out.pop();
    }
    out
}

/// Runs `a` then `b` as one, when they are one segment or one arc.
fn join(a: &Run, b: &Run, tol: Tolerance) -> Option<Run> {
    match (&a.curve, &b.curve) {
        (Geometry2::Line(_), Geometry2::Line(_)) => {
            let (p, q, s) = (a.start(), a.end(), b.end());
            let along = (q - p).cross(s - q).abs() <= tol.linear() * (s - p).length()
                && (q - p).dot(s - q) > 0.0;
            if !along {
                return None;
            }
            Some(Run {
                curve: Geometry2::Line(Line::new(p, s).ok()?),
                backward: false,
            })
        }
        (Geometry2::Arc(x), Geometry2::Arc(y))
            if a.backward == b.backward
                && x.center().approx_eq(y.center(), tol)
                && (x.radius() - y.radius()).abs() <= tol.linear() =>
        {
            // Counterclockwise from the earlier start to the later end.
            let (from, to) = if a.backward {
                (y.start_angle(), x.end_angle())
            } else {
                (x.start_angle(), y.end_angle())
            };
            let whole = Arc::new(x.center(), x.radius(), from, to).ok()?;
            // A whole circle stays in its two pieces.
            if (whole.sweep() - (x.sweep() + y.sweep())).abs() > 1e-9 {
                return None;
            }
            Some(Run {
                curve: Geometry2::Arc(whole),
                backward: a.backward,
            })
        }
        _ => None,
    }
}

#[cfg(test)]
#[path = "boundary_tests.rs"]
mod tests;
