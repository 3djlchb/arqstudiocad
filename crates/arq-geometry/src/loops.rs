//! The closed loops a set of objects makes (ADR 0066 D3), as REGION finds
//! them, AutoCAD's way: objects are joined only where their ends meet, never
//! where they cross (maintainer, 2026-12-22). An object that closes on itself
//! (a closed polyline, a circle) is a loop of its own; open objects (lines,
//! arcs, open polylines) are chained end to end, turning as far left as
//! possible at each junction, so loops that touch at a point stay apart.
//!
//! The loops are given as they run, either way round; whether one crosses
//! itself is for whoever makes it a face to check.

use crate::geometry::Geometry2;
use crate::point::Point2;
use crate::tolerance::Tolerance;
use crate::vector::Vector2;

/// A segment or an arc a loop runs along, from the curve's start to its end
/// or, `backward`, from its end to its start. An arc is stored
/// counterclockwise, as [`Arc`](crate::Arc) is.
#[derive(Clone, Debug, PartialEq)]
pub struct Run {
    /// The segment or arc.
    pub curve: Geometry2,
    /// Whether it is run from its end to its start.
    pub backward: bool,
}

impl Run {
    /// Where the run starts.
    pub fn start(&self) -> Point2 {
        let (a, b) = self.ends();
        if self.backward { b } else { a }
    }

    /// Where the run ends.
    pub fn end(&self) -> Point2 {
        let (a, b) = self.ends();
        if self.backward { a } else { b }
    }

    /// The same run, the other way.
    #[must_use]
    pub fn reversed(&self) -> Self {
        Self {
            curve: self.curve.clone(),
            backward: !self.backward,
        }
    }

    fn ends(&self) -> (Point2, Point2) {
        match self.curve {
            Geometry2::Line(l) => (l.start(), l.end()),
            Geometry2::Arc(a) => (a.start_point(), a.end_point()),
            // Only segments and arcs are run; anything else has no ends.
            _ => (Point2::ORIGIN, Point2::ORIGIN),
        }
    }

    /// The direction it runs at `p`, one of its points, of unit length.
    fn direction_at(&self, p: Point2) -> Vector2 {
        let forward = match self.curve {
            Geometry2::Line(l) => l.direction(),
            Geometry2::Arc(a) => (p - a.center()).perp().normalized().unwrap_or(Vector2::X),
            _ => Vector2::X,
        };
        if self.backward { -forward } else { forward }
    }

    /// How sharply it bends to its left: 1/r on an arc run counterclockwise,
    /// −1/r clockwise, 0 on a segment.
    fn bend(&self) -> f64 {
        match self.curve {
            Geometry2::Arc(a) if self.backward => -1.0 / a.radius(),
            Geometry2::Arc(a) => 1.0 / a.radius(),
            _ => 0.0,
        }
    }
}

/// A closed loop: the objects it is made of (their indices in the input,
/// in the order it runs them) and its runs, each starting where the one
/// before ends, the last back to the first.
#[derive(Clone, Debug, PartialEq)]
pub struct ClosedLoop {
    /// The indices of its objects.
    pub objects: Vec<usize>,
    /// Its runs.
    pub runs: Vec<Run>,
}

/// The closed loops `objects` make, each object a chain of runs, its own
/// start to its own end. Each object is in one loop at most; one in none is
/// left out. Ends within `tol` of each other meet.
pub fn closed_loops(objects: &[Vec<Run>], tol: Tolerance) -> Vec<ClosedLoop> {
    let mut loops = Vec::new();
    // The open objects: where each starts and ends, as joints.
    let mut joints: Vec<Point2> = Vec::new();
    let mut joint = |p: Point2| match joints.iter().position(|q| q.approx_eq(p, tol)) {
        Some(k) => k,
        None => {
            joints.push(p);
            joints.len() - 1
        }
    };
    let mut open = Vec::new();
    for (k, runs) in objects.iter().enumerate() {
        let (Some(first), Some(last)) = (runs.first(), runs.last()) else {
            continue;
        };
        if first.start().approx_eq(last.end(), tol) {
            loops.push(ClosedLoop {
                objects: vec![k],
                runs: runs.clone(),
            });
        } else {
            open.push(Link {
                object: k,
                from: joint(first.start()),
                to: joint(last.end()),
                first: first.clone(),
                last: last.clone(),
            });
        }
    }
    let mut used = vec![false; open.len()];
    for start in 0..open.len() {
        for forward in [true, false] {
            if used[start] {
                break;
            }
            if let Some(walk) = walk(&open, &used, start, forward) {
                let mut runs = Vec::new();
                let mut indices = Vec::with_capacity(walk.len());
                for &(link, ahead) in &walk {
                    used[link] = true;
                    let chain = &objects[open[link].object];
                    indices.push(open[link].object);
                    if ahead {
                        runs.extend(chain.iter().cloned());
                    } else {
                        runs.extend(chain.iter().rev().map(Run::reversed));
                    }
                }
                loops.push(ClosedLoop {
                    objects: indices,
                    runs,
                });
            }
        }
    }
    loops
}

/// An open object between two joints, with its first and last runs.
struct Link {
    object: usize,
    from: usize,
    to: usize,
    first: Run,
    last: Run,
}

impl Link {
    /// The joint it leaves from and the one it reaches, run `ahead` or not.
    fn way(&self, ahead: bool) -> (usize, usize) {
        if ahead {
            (self.from, self.to)
        } else {
            (self.to, self.from)
        }
    }

    /// The run it leaves its start joint by, run `ahead` or not.
    fn leaving(&self, ahead: bool) -> Run {
        if ahead {
            self.first.clone()
        } else {
            self.last.reversed()
        }
    }

    /// The run it reaches its end joint by, run `ahead` or not.
    fn arriving(&self, ahead: bool) -> Run {
        if ahead {
            self.last.clone()
        } else {
            self.first.reversed()
        }
    }
}

/// The loop that starts along link `start` (`forward` or back) and turns as
/// far left as it can at each joint, if it comes back to where it started
/// without passing a joint twice; its links and which way each is run.
fn walk(open: &[Link], used: &[bool], start: usize, forward: bool) -> Option<Vec<(usize, bool)>> {
    let (home, mut at) = open[start].way(forward);
    let mut path = vec![(start, forward)];
    let mut passed = vec![home];
    while at != home {
        if passed.contains(&at) {
            return None; // a tail into a loop that does not start here
        }
        passed.push(at);
        let &(last, ahead) = path.last()?;
        let mut best: Option<((usize, bool), (f64, f64))> = None;
        for (k, link) in open.iter().enumerate() {
            if used[k] || path.iter().any(|&(p, _)| p == k) {
                continue;
            }
            for way in [true, false] {
                if link.way(way).0 != at {
                    continue;
                }
                let key = turn(&open[last].arriving(ahead), &link.leaving(way));
                if best.is_none_or(|(_, b)| left_of(key, b)) {
                    best = Some(((k, way), key));
                }
            }
        }
        let ((k, way), _) = best?;
        path.push((k, way));
        at = open[k].way(way).1;
    }
    Some(path)
}

/// How far left a walk turns from run `from` into run `into`, where one
/// ends and the other starts: the angle between their directions there,
/// counterclockwise positive, then how sharply `into` bends to the left.
pub(crate) fn turn(from: &Run, into: &Run) -> (f64, f64) {
    let d = from.direction_at(from.end());
    let e = into.direction_at(into.start());
    (d.cross(e).atan2(d.dot(e)), into.bend())
}

/// Whether turn `a` is further left than `b`.
pub(crate) fn left_of(a: (f64, f64), b: (f64, f64)) -> bool {
    const SAME: f64 = 1e-9;
    if (a.0 - b.0).abs() > SAME {
        a.0 > b.0
    } else {
        a.1 > b.1
    }
}

#[cfg(test)]
#[path = "loops_tests.rs"]
mod tests;
