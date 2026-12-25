//! The loop around a point, as BOUNDARY finds it (ADR 0066 D3, D5): the
//! objects are split where they cross or touch, the pieces that lead
//! nowhere are dropped, and the rest bound faces of the plane. The loop
//! around a point is the smallest face it is in; its islands are the
//! outlines of the other groups of pieces directly inside that face.
//!
//! Each face is traced by turning as far left as possible at each joint,
//! the rule REGION chains its loops by ([`closed_loops`](crate::closed_loops)).

use std::collections::HashMap;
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
    /// The indices of the objects its loop runs along, in order: of two
    /// that lie on one another, only one.
    pub objects: Vec<usize>,
    /// Those of each of its islands.
    pub island_objects: Vec<Vec<usize>>,
}

/// One closed outline of the plane some objects divide, with the objects it
/// runs along: a hatch looks among them for its own once they have changed.
#[derive(Clone, Debug, PartialEq)]
pub struct Outline {
    /// Its runs, counterclockwise.
    pub runs: Vec<Run>,
    /// Which objects it runs along, and how.
    pub trail: Trail,
}

/// The way round an outline by the objects it follows, whatever their
/// sizes and places: it tells one outline from the others the same objects
/// make, before and after they change.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Trail {
    /// Whether it goes round a group of objects, and not a face inside.
    pub around: bool,
    steps: Vec<Step>,
}

/// One stretch of a [`Trail`].
#[derive(Clone, Debug, PartialEq, Eq)]
struct Step {
    /// The objects that lie there; none, a gap that was closed.
    objects: Vec<usize>,
    arc: bool,
    /// Whether it goes as the segment does, or counterclockwise as the arc.
    ahead: bool,
}

impl Trail {
    /// The objects it follows, in order.
    pub fn objects(&self) -> Vec<usize> {
        let mut all: Vec<usize> = self.steps.iter().flat_map(|s| s.objects.clone()).collect();
        all.sort_unstable();
        all.dedup();
        all
    }

    /// Whether both go the same way round the same objects, from wherever
    /// each starts.
    pub fn is_same(&self, other: &Self) -> bool {
        self.around == other.around && self.turns_into(&other.steps)
    }

    /// Whether one goes as the other does in a mirror. It may be so of two
    /// outlines of the same objects: the two sides of a chord.
    pub fn is_mirrored(&self, other: &Self) -> bool {
        self.around == other.around && self.turns_into(&other.mirrored())
    }

    fn turns_into(&self, other: &[Step]) -> bool {
        let count = self.steps.len();
        count == other.len()
            && (0..count.max(1)).any(|from| {
                let turned = self.steps.iter().cycle().skip(from).take(count);
                turned.eq(other)
            })
    }

    /// As a mirror leaves it: the other way round, along segments that keep
    /// their start and arcs that go counterclockwise again.
    fn mirrored(&self) -> Vec<Step> {
        let turned = self.steps.iter().rev().map(|step| Step {
            ahead: step.ahead == step.arc,
            ..step.clone()
        });
        turned.collect()
    }
}

/// Which of the outlines inside a loop are its islands.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Nested {
    /// None is looked for.
    None,
    /// Those directly inside it.
    Direct,
    /// Those too, and what is inside them, however deep.
    All,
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
    let nested = if islands {
        Nested::Direct
    } else {
        Nested::None
    };
    BoundaryFinder::new(objects, 0.0, tol).around(point, nested)
}

/// The faces some objects bound, worked out once to look for the loop
/// around any number of points: under the cursor as it moves, for one.
pub struct BoundaryFinder {
    faces: Vec<Face>,
    /// The objects each piece of the faces lies on.
    owners: Vec<Vec<usize>>,
    /// Whether each piece is an arc.
    arcs: Vec<bool>,
    tol: Tolerance,
}

impl BoundaryFinder {
    /// The faces `objects` bound, each a chain of runs, split where they
    /// cross or touch. An end that touches nothing is joined to the nearest
    /// end, or else to the nearest point of another object, when it is
    /// `gap` away at most; 0 joins none.
    pub fn new(objects: &[Vec<Run>], gap: f64, tol: Tolerance) -> Self {
        let plane = Plane::of(objects, gap, tol);
        Self {
            faces: plane.faces(),
            arcs: plane
                .pieces
                .iter()
                .map(|r| matches!(r.curve, Geometry2::Arc(_)))
                .collect(),
            owners: plane.owners,
            tol,
        }
    }

    /// Every closed outline of the plane: those of its faces, and those
    /// around each group of objects.
    pub fn outlines(&self) -> Vec<Outline> {
        self.faces
            .iter()
            .filter(|face| face.area != 0.0)
            .map(|face| {
                let around = face.area < 0.0;
                let mut runs = tidy(face.runs.clone(), self.tol);
                let mut way = face.way.clone();
                if around {
                    runs = runs.iter().rev().map(Run::reversed).collect();
                    way = way
                        .into_iter()
                        .rev()
                        .map(|(k, ahead)| (k, !ahead))
                        .collect();
                }
                Outline {
                    runs,
                    trail: self.trail(&way, around),
                }
            })
            .collect()
    }

    fn trail(&self, way: &[(usize, bool)], around: bool) -> Trail {
        let mut steps: Vec<Step> = Vec::with_capacity(way.len());
        for &(k, ahead) in way {
            let step = Step {
                objects: self.owners[k].clone(),
                arc: self.arcs[k],
                ahead,
            };
            if steps.last() != Some(&step) {
                steps.push(step);
            }
        }
        while steps.len() > 1 && steps.first() == steps.last() {
            steps.pop();
        }
        Trail { around, steps }
    }

    /// The fewest objects that a loop along `way` runs on, more or less:
    /// first those with a piece of their own, then, for a piece where some
    /// lie on one another, the one that is there the longest.
    fn objects_along(&self, way: &[(usize, bool)]) -> Vec<usize> {
        let owners = || way.iter().map(|&(k, _)| &self.owners[k]);
        let mut found: Vec<usize> = owners()
            .filter_map(|own| match own.as_slice() {
                [one] => Some(*one),
                _ => None,
            })
            .collect();
        for shared in owners().filter(|own| own.len() > 1) {
            if shared.iter().any(|one| found.contains(one)) {
                continue;
            }
            let times = |one: &usize| owners().filter(|own| own.contains(one)).count();
            found.extend(shared.iter().rev().copied().max_by_key(times));
        }
        found.sort_unstable();
        found.dedup();
        found
    }

    /// The smallest loop around `point`, and its islands; `None` when no
    /// loop goes round it.
    pub fn around(&self, point: Point2, nested: Nested) -> Option<Boundary> {
        let (faces, tol) = (&self.faces, self.tol);
        // The smallest bounded face the point is in.
        let chosen = faces
            .iter()
            .filter(|f| f.area > 0.0 && f.holds(point, tol))
            .min_by(|a, b| a.area.total_cmp(&b.area))?;
        let mut islands = Vec::new();
        let mut island_objects = Vec::new();
        if nested != Nested::None {
            // Each group's outline, its one clockwise face, when the chosen
            // face is the smallest face of the other groups around it. The
            // chosen face's own group never is: only other groups count.
            for outline in faces {
                let at = outline.runs[0].start();
                // Only an outline the chosen face holds can have it around:
                // the others are left before the faces are searched.
                if outline.area >= 0.0 || outline.group == chosen.group || !chosen.holds(at, tol) {
                    continue;
                }
                let direct = || {
                    faces
                        .iter()
                        .filter(|f| f.area > 0.0 && f.group != outline.group && f.holds(at, tol))
                        .min_by(|a, b| a.area.total_cmp(&b.area))
                        .is_some_and(|f| std::ptr::eq(f, chosen))
                };
                if nested == Nested::All || direct() {
                    islands.push(tidy(outline.runs.clone(), tol));
                    island_objects.push(self.objects_along(&outline.way));
                }
            }
        }
        Some(Boundary {
            outer: tidy(chosen.runs.clone(), tol),
            area: chosen.area,
            islands,
            objects: self.objects_along(&chosen.way),
            island_objects,
        })
    }
}

/// A face of the plane the pieces bound: its runs, counterclockwise round a
/// bounded face, clockwise round a group's outline; its signed area; and
/// the group of connected pieces it belongs to.
struct Face {
    runs: Vec<Run>,
    /// The piece of each run, and whether it goes as the piece does.
    way: Vec<(usize, bool)>,
    area: f64,
    group: usize,
    /// The box round its runs: a point outside it is outside the face.
    bounds: Bounds2,
}

impl Face {
    /// Whether `p` is inside the face, as [`contains`] finds it: its box
    /// first, which holds every point of the runs [`contains`] follows.
    fn holds(&self, p: Point2, tol: Tolerance) -> bool {
        self.bounds.contains_point(p, tol) && contains(&self.runs, p)
    }
}

/// Indices of points, by the cells of a grid twice the tolerance wide: a
/// point within the tolerance of another is in its cell or one next to it,
/// so finding it looks at a few points, not all.
struct Near {
    cell: f64,
    cells: HashMap<(i64, i64), Vec<usize>>,
}

impl Near {
    fn new(tol: Tolerance) -> Self {
        Self {
            cell: 2.0 * tol.linear(),
            cells: HashMap::new(),
        }
    }

    fn key(&self, p: Point2) -> (i64, i64) {
        // Saturating: far apart points may share a cell, never the reverse.
        (
            (p.x() / self.cell).floor() as i64,
            (p.y() / self.cell).floor() as i64,
        )
    }

    fn insert(&mut self, p: Point2, index: usize) {
        self.cells.entry(self.key(p)).or_default().push(index);
    }

    /// The indices put in at points near `p`, and maybe some farther.
    fn around(&self, p: Point2) -> impl Iterator<Item = usize> + '_ {
        let (x, y) = self.key(p);
        (-1..=1)
            .flat_map(move |dx| {
                (-1..=1).map(move |dy| (x.saturating_add(dx), y.saturating_add(dy)))
            })
            .filter_map(|key| self.cells.get(&key))
            .flatten()
            .copied()
    }
}

/// The pieces of the objects, split where they cross or touch, that bound
/// faces: their joints, and each piece's ends and group.
struct Plane {
    pieces: Vec<Run>,
    /// The objects each piece lies on; none for one that closes a gap.
    owners: Vec<Vec<usize>>,
    ends: Vec<(usize, usize)>,
    group: Vec<usize>,
    joints: usize,
}

impl Plane {
    fn of(objects: &[Vec<Run>], gap: f64, tol: Tolerance) -> Self {
        let (mut runs, mut owners): (Vec<Run>, Vec<Vec<usize>>) = objects
            .iter()
            .enumerate()
            .flat_map(|(n, object)| object.iter().map(move |r| (n, r)))
            .filter(|(_, r)| matches!(r.curve, Geometry2::Line(_) | Geometry2::Arc(_)))
            .map(|(n, r)| {
                let run = Run {
                    curve: r.curve.clone(),
                    backward: false,
                };
                (run, vec![n])
            })
            .unzip();
        if gap > tol.linear() {
            runs.extend(bridges(&runs, gap, tol));
            owners.resize(runs.len(), Vec::new());
        }
        let (pieces, owners) = dedupe(split(&runs, &owners, tol), tol);
        // Joints, and the pieces between them.
        let mut joints: Vec<Point2> = Vec::new();
        let mut near = Near::new(tol);
        // The first joint within the tolerance, as a search of them all.
        let mut joint = |p: Point2| match near
            .around(p)
            .filter(|&k| joints[k].approx_eq(p, tol))
            .min()
        {
            Some(k) => k,
            None => {
                joints.push(p);
                near.insert(p, joints.len() - 1);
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
        let (pieces, owners) = pieces
            .into_iter()
            .zip(owners)
            .zip(&kept)
            .filter_map(|(piece, &k)| k.then_some(piece))
            .unzip();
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
            owners,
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
                let (mut runs, mut walked) = (Vec::new(), Vec::new());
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
                    walked.push((at, way));
                    let Some(((next, next_way), _)) = best else {
                        break;
                    };
                    (at, way) = (next, next_way);
                    if (at, way) == (k, ahead) {
                        break;
                    }
                }
                let area = runs.iter().map(swept).sum::<f64>() / 2.0;
                let bounds = runs
                    .iter()
                    .map(|r| r.curve.bounds())
                    .reduce(Bounds2::union)
                    .unwrap_or_else(|| Bounds2::from_point(self.pieces[k].start()));
                faces.push(Face {
                    runs,
                    way: walked,
                    area,
                    group: self.group[k],
                    bounds,
                });
            }
        }
        faces
    }
}

/// The segments that close the gaps of `runs`: one from each end that
/// touches no other run, to the nearest end of another that does not
/// either, or else to the nearest point of another, `gap` away at most.
fn bridges(runs: &[Run], gap: f64, tol: Tolerance) -> Vec<Run> {
    let boxes: Vec<Bounds2> = runs.iter().map(|r| r.curve.bounds()).collect();
    let near = |k: usize, p: Point2, by: f64| {
        boxes[k]
            .expanded(by)
            .is_ok_and(|b| b.contains_point(p, tol))
    };
    // Most ends meet another end: those are found by their place from left
    // to right, before looking at every run.
    let mut ends: Vec<(Point2, usize)> = runs
        .iter()
        .enumerate()
        .flat_map(|(k, run)| [(run.start(), k), (run.end(), k)])
        .collect();
    ends.sort_by(|a, b| a.0.x().total_cmp(&b.0.x()));
    let meets_end = |k: usize, p: Point2| {
        let from = ends.partition_point(|(q, _)| q.x() < p.x() - tol.linear());
        ends[from..]
            .iter()
            .take_while(|(q, _)| q.x() <= p.x() + tol.linear())
            .any(|&(q, n)| n != k && q.approx_eq(p, tol))
    };
    let mut loose: Vec<(usize, Point2)> = Vec::new();
    for (k, run) in runs.iter().enumerate() {
        for (p, other) in [(run.start(), run.end()), (run.end(), run.start())] {
            let touches = p.approx_eq(other, tol)
                || meets_end(k, p)
                || (0..runs.len()).any(|n| {
                    n != k
                        && near(n, p, tol.linear())
                        && runs[n].curve.closest_point(p).approx_eq(p, tol)
                });
            if !touches {
                loose.push((k, p));
            }
        }
    }
    let closest = |points: &mut dyn Iterator<Item = Point2>, p: Point2| {
        points
            .map(|q| (p.distance_to(q), q))
            .filter(|&(d, _)| d > tol.linear() && d <= gap)
            .min_by(|a, b| a.0.total_cmp(&b.0))
            .map(|(_, q)| q)
    };
    let mut out = Vec::new();
    for (at, &(k, p)) in loose.iter().enumerate() {
        let mut ends = loose
            .iter()
            .enumerate()
            // A segment's own other end closes nothing; an arc's does.
            .filter(|&(n, &(own, _))| {
                n != at && (own != k || !matches!(runs[k].curve, Geometry2::Line(_)))
            })
            .map(|(_, &(_, q))| q);
        let mut sides = (0..runs.len())
            .filter(|&n| n != k && near(n, p, gap))
            .map(|n| runs[n].curve.closest_point(p));
        let to = closest(&mut ends, p).or_else(|| closest(&mut sides, p));
        if let Some(line) = to.and_then(|q| Line::new(p, q).ok()) {
            out.push(Run {
                curve: Geometry2::Line(line),
                backward: false,
            });
        }
    }
    out
}

/// The runs split where they cross, touch or overlap one another, each
/// piece with the owners of its run.
fn split(runs: &[Run], owners: &[Vec<usize>], tol: Tolerance) -> Vec<(Run, Vec<usize>)> {
    let bounds: Vec<Option<Bounds2>> = runs
        .iter()
        .map(|r| r.curve.bounds().expanded(tol.linear()).ok())
        .collect();
    let mut cuts: Vec<Vec<Point2>> = vec![Vec::new(); runs.len()];
    // From left to right: once one starts past the end of another, so do
    // those after it. One whose box has no size to it is met with them all.
    let left = |k: usize| bounds[k].map_or(f64::NEG_INFINITY, |b| b.min().x());
    let mut order: Vec<usize> = (0..runs.len()).collect();
    order.sort_by(|&a, &b| left(a).total_cmp(&left(b)));
    for (n, &i) in order.iter().enumerate() {
        for &j in &order[n + 1..] {
            if let (Some(a), Some(b)) = (bounds[i], bounds[j]) {
                if b.min().x() > a.max().x() + tol.linear() {
                    break;
                }
                if !a.intersects(b, tol) {
                    continue;
                }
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
        .zip(owners)
        .flat_map(|((r, at), own)| {
            let pieces = cut(r, &at, tol).into_iter();
            pieces.map(|piece| (piece, own.clone()))
        })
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
/// they share their ends and their middle. The one kept has the owners of
/// both.
fn dedupe(pieces: Vec<(Run, Vec<usize>)>, tol: Tolerance) -> (Vec<Run>, Vec<Vec<usize>>) {
    let mut out: Vec<Run> = Vec::with_capacity(pieces.len());
    let mut owners: Vec<Vec<usize>> = Vec::with_capacity(pieces.len());
    // Each kept piece by both its ends: one sharing them has an end near.
    let mut near = Near::new(tol);
    for (p, own) in pieces {
        let (a, b, m) = (p.start(), p.end(), middle(&p));
        let same = near.around(a).find(|&k| {
            let q = &out[k];
            let (c, d) = (q.start(), q.end());
            let ends = (a.approx_eq(c, tol) && b.approx_eq(d, tol))
                || (a.approx_eq(d, tol) && b.approx_eq(c, tol));
            ends && m.approx_eq(middle(q), tol)
        });
        if let Some(same) = same {
            for one in own {
                if let Err(at) = owners[same].binary_search(&one) {
                    owners[same].insert(at, one);
                }
            }
        } else if p.curve.length() > tol.linear() {
            near.insert(a, out.len());
            near.insert(b, out.len());
            out.push(p);
            owners.push(own);
        }
    }
    (out, owners)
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
