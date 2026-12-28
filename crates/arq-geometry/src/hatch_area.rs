//! The area a hatch fills (ADR 0070 D3): its boundary's loops and which of
//! the areas inside one another count. It gives the triangles that fill it
//! and the strokes of a pattern inside it, and tells which points it holds.

use std::collections::HashMap;
use std::f64::consts::TAU;
use std::sync::OnceLock;

use crate::arc::Arc;
use crate::bounds::Bounds2;
use crate::hatch::{Islands, PatternLine, PatternStroke, depth_at, strokes_of};
use crate::point::Point2;
use crate::transform::Transform2;

/// Steps an arc of the boundary takes per full turn when it is filled: a
/// wide polyline's (`band.rs`), fine to a sagitta of 0.03% of the radius.
const TURN_STEPS: f64 = 128.0;
/// And seen so small that no more would show: to 2% of the radius.
const FEW_STEPS: f64 = 16.0;

/// The area inside closed loops, islands left out as the hatch says.
#[derive(Clone, Debug)]
pub struct HatchArea {
    loops: Vec<Vec<(Point2, f64)>>,
    islands: Islands,
    bounds: Bounds2,
    /// The radius of its largest arc, 0 with none.
    radius: f64,
    /// Worked out when first asked for.
    fine: OnceLock<FilledArea>,
    rough: OnceLock<FilledArea>,
}

/// An area as it is filled, its arcs as chords.
#[derive(Clone, Debug)]
pub struct FilledArea {
    /// Its loops, each closed without repeating its first point.
    pub outlines: Vec<Vec<Point2>>,
    /// The triangles that fill it, counterclockwise. None overlaps another,
    /// whatever its loops do: they may cross themselves and one another.
    pub triangles: Vec<[Point2; 3]>,
}

impl PartialEq for HatchArea {
    fn eq(&self, other: &Self) -> bool {
        self.islands == other.islands && self.loops == other.loops
    }
}

impl HatchArea {
    /// The area inside `loops`, each a closed outline: its vertices in
    /// order, each with the bulge of the segment that leaves it, the last
    /// one running back to the first. A loop of one vertex encloses nothing
    /// and is left out; `None` when none is left.
    pub fn new(mut loops: Vec<Vec<(Point2, f64)>>, islands: Islands) -> Option<Self> {
        loops.retain(|vertices| vertices.len() > 1);
        let mut radius: f64 = 0.0;
        let bounds = loops
            .iter()
            .flat_map(|vertices| segments(vertices))
            .map(|(a, b, bulge)| match Arc::from_bulge(a, b, bulge) {
                Ok((arc, _)) => {
                    radius = radius.max(arc.radius());
                    arc.bounds()
                }
                Err(_) => Bounds2::new(a, b),
            })
            .reduce(Bounds2::union)?;
        Some(Self {
            loops,
            islands,
            bounds,
            radius,
            fine: OnceLock::new(),
            rough: OnceLock::new(),
        })
    }

    /// The box around it.
    pub fn bounds(&self) -> Bounds2 {
        self.bounds
    }

    /// The same area moved, turned, scaled or mirrored; `None` when it goes
    /// out of reach.
    pub fn transformed(&self, t: Transform2) -> Option<Self> {
        let side = if t.is_reflection() { -1.0 } else { 1.0 };
        let loops = self
            .loops
            .iter()
            .map(|vertices| {
                vertices
                    .iter()
                    .map(|&(p, bulge)| Some((t.checked_apply_point(p).ok()?, bulge * side)))
                    .collect::<Option<Vec<_>>>()
            })
            .collect::<Option<Vec<_>>>()?;
        Self::new(loops, self.islands)
    }

    /// Whether its outlines alone say what is filled: what an odd number of
    /// them hold, as every program that fills a path can tell.
    pub fn is_odd_filled(&self) -> bool {
        self.islands == Islands::Normal || self.loops.len() == 1
    }

    /// Whether `p` lies in it: an island's inside does not.
    pub fn contains(&self, p: Point2) -> bool {
        self.islands.fills(depth_at(&self.loops, p))
    }

    /// How it is filled, each arc in the drawing's usual 128 chords a turn;
    /// in 16, sooner drawn, when they stray `error` from it at most.
    pub fn filled(&self, error: f64) -> &FilledArea {
        let sagitta = self.radius * (1.0 - (TAU / FEW_STEPS / 2.0).cos());
        let (kept, steps) = if self.radius > 0.0 && sagitta <= error {
            (&self.rough, FEW_STEPS)
        } else {
            (&self.fine, TURN_STEPS)
        };
        kept.get_or_init(|| {
            let outlines: Vec<_> = self.loops.iter().map(|l| chords(l, steps)).collect();
            let triangles = fill(&outlines, self.islands);
            FilledArea {
                outlines,
                triangles,
            }
        })
    }

    /// The strokes of `lines` inside it, as
    /// [`pattern_strokes`](crate::pattern_strokes) gives them: only those in
    /// `region`, and `None` when they are more than `limit`.
    pub fn strokes<'a>(
        &self,
        lines: impl IntoIterator<Item = &'a PatternLine>,
        region: Option<Bounds2>,
        limit: usize,
    ) -> Option<Vec<PatternStroke>> {
        strokes_of(&self.loops, self.islands, lines, region, limit)
    }
}

/// An area filled with a pattern: what a hatch draws, not its strokes.
#[derive(Clone, Debug, PartialEq)]
pub struct HatchPattern {
    /// Where it is.
    pub area: std::sync::Arc<HatchArea>,
    /// Its line families, as large and as turned as they are drawn.
    pub lines: Vec<PatternLine>,
}

impl HatchPattern {
    /// The same pattern turned by `angle` radians about `center`; `None`
    /// when it goes out of reach.
    pub fn turned(&self, center: Point2, angle: f64) -> Option<Self> {
        let turn = Transform2::rotation(center, angle).ok()?;
        let line = |l: &PatternLine| {
            PatternLine::new(
                l.angle() + angle,
                turn.checked_apply_point(l.base()).ok()?,
                l.along(),
                l.across(),
                l.dashes().to_vec(),
            )
            .ok()
        };
        Some(Self {
            area: std::sync::Arc::new(self.area.transformed(turn)?),
            lines: self.lines.iter().map(line).collect::<Option<_>>()?,
        })
    }
}

/// A closed loop's segments: from, to and bulge.
fn segments(vertices: &[(Point2, f64)]) -> impl Iterator<Item = (Point2, Point2, f64)> + '_ {
    vertices
        .iter()
        .enumerate()
        .map(|(i, &(a, bulge))| (a, vertices[(i + 1) % vertices.len()].0, bulge))
}

/// A closed loop's points, its arcs in `turn_steps` a turn.
fn chords(vertices: &[(Point2, f64)], turn_steps: f64) -> Vec<Point2> {
    let mut points = Vec::with_capacity(vertices.len());
    for (a, b, bulge) in segments(vertices) {
        points.push(a);
        let Ok((arc, backward)) = Arc::from_bulge(a, b, bulge) else {
            continue;
        };
        let steps = (arc.sweep() / (TAU / turn_steps)).ceil().max(1.0) as usize;
        points.extend((1..steps).map(|k| {
            let t = k as f64 / steps as f64;
            arc.point_at(if backward { 1.0 - t } else { t })
        }));
    }
    points
}

/// A side of the area, from its lower end to its higher one. A level one is
/// not a side: the ones it joins say all.
struct Side {
    low: Point2,
    high: Point2,
    outline: usize,
}

impl Side {
    /// Its `x` at the height `y`, exact at its ends.
    fn at(&self, y: f64) -> f64 {
        if y <= self.low.y() {
            self.low.x()
        } else if y >= self.high.y() {
            self.high.x()
        } else {
            let t = (y - self.low.y()) / (self.high.y() - self.low.y());
            self.low.x() + (self.high.x() - self.low.x()) * t
        }
    }
}

/// Fills `outlines`: cut into bands at every vertex and every crossing, the
/// area is trapezoids between two sides. One goes on through the bands while
/// its two sides stay together, so they are about as many as the vertices.
fn fill(outlines: &[Vec<Point2>], islands: Islands) -> Vec<[Point2; 3]> {
    let mut sides = Vec::new();
    let mut levels = Vec::new();
    for (outline, points) in outlines.iter().enumerate() {
        for (i, &a) in points.iter().enumerate() {
            let b = points[(i + 1) % points.len()];
            levels.push(a.y());
            if a.y() != b.y() {
                let (low, high) = if a.y() < b.y() { (a, b) } else { (b, a) };
                sides.push(Side { low, high, outline });
            }
        }
    }
    sides.sort_by(|a, b| a.low.y().total_cmp(&b.low.y()));
    levels.sort_by(f64::total_cmp);
    levels.dedup();

    let mut triangles = Vec::new();
    let mut next = 0;
    let mut active: Vec<usize> = Vec::new();
    // The trapezoids still growing: their two sides, and where they began.
    let mut growing: HashMap<(usize, usize), f64> = HashMap::new();
    for band in levels.windows(2) {
        let (from, to) = (band[0], band[1]);
        active.retain(|&s| sides[s].high.y() > from);
        while next < sides.len() && sides[next].low.y() <= from {
            active.push(next);
            next += 1;
        }
        let mut cuts = crossings(&sides, &mut active, from, to);
        cuts.push(to);
        let mut low = from;
        for high in cuts {
            if high <= low {
                continue;
            }
            let middle = f64::midpoint(low, high);
            active.sort_by(|&a, &b| sides[a].at(middle).total_cmp(&sides[b].at(middle)));
            let mut going = HashMap::with_capacity(growing.len());
            for (left, right) in spans(&sides, &active, outlines.len(), islands) {
                let began = growing.remove(&(left, right)).unwrap_or(low);
                going.insert((left, right), began);
            }
            close(&sides, &mut growing, low, &mut triangles);
            growing = going;
            low = high;
        }
    }
    if let Some(&top) = levels.last() {
        close(&sides, &mut growing, top, &mut triangles);
    }
    triangles
}

/// The heights between `from` and `to` where two of the `active` sides
/// cross, in order.
fn crossings(sides: &[Side], active: &mut [usize], from: f64, to: f64) -> Vec<f64> {
    active.sort_by(|&a, &b| {
        let (a, b) = (&sides[a], &sides[b]);
        a.at(from)
            .total_cmp(&b.at(from))
            .then(a.at(to).total_cmp(&b.at(to)))
    });
    let mut cuts = Vec::new();
    // Ordered by their upper ends, one swap at a time: each is a crossing.
    let mut order: Vec<usize> = Vec::with_capacity(active.len());
    for &s in active.iter() {
        let mut place = order.len();
        while place > 0 && sides[order[place - 1]].at(to) > sides[s].at(to) {
            let left = &sides[order[place - 1]];
            let (below, above) = (
                sides[s].at(from) - left.at(from),
                left.at(to) - sides[s].at(to),
            );
            let cut = from + (to - from) * (below / (below + above));
            if cut > from && cut < to {
                cuts.push(cut);
            }
            place -= 1;
        }
        order.insert(place, s);
    }
    cuts.sort_by(f64::total_cmp);
    cuts
}

/// What is filled between the `active` sides, in order across: from which
/// to which.
fn spans(
    sides: &[Side],
    active: &[usize],
    outlines: usize,
    islands: Islands,
) -> Vec<(usize, usize)> {
    let mut found = Vec::new();
    let mut inside = vec![false; outlines];
    let mut depth = 0;
    let mut left = None;
    for &s in active {
        let within = &mut inside[sides[s].outline];
        *within = !*within;
        depth = if *within { depth + 1 } else { depth - 1 };
        match (left, islands.fills(depth)) {
            (None, true) => left = Some(s),
            (Some(from), false) => {
                found.push((from, s));
                left = None;
            }
            _ => {}
        }
    }
    found
}

/// Ends the trapezoids `growing` at the height `top`, as two triangles
/// each, or one where its sides meet.
fn close(
    sides: &[Side],
    growing: &mut HashMap<(usize, usize), f64>,
    top: f64,
    triangles: &mut Vec<[Point2; 3]>,
) {
    let start = triangles.len();
    for ((left, right), bottom) in growing.drain() {
        let at = |s: usize, y: f64| Point2::new(sides[s].at(y), y);
        let corners = (
            at(left, bottom),
            at(right, bottom),
            at(right, top),
            at(left, top),
        );
        let (Ok(a), Ok(b), Ok(c), Ok(d)) = corners else {
            continue;
        };
        if b.x() > a.x() {
            triangles.push([a, b, c]);
        }
        if c.x() > d.x() {
            triangles.push([a, c, d]);
        }
    }
    // The map gives them in any order: one drawing, one result.
    triangles[start..].sort_by(|a, b| {
        let key = |t: &[Point2; 3]| [t[0].x(), t[0].y(), t[2].x()];
        let (a, b) = (key(a), key(b));
        a[0].total_cmp(&b[0])
            .then(a[1].total_cmp(&b[1]))
            .then(a[2].total_cmp(&b[2]))
    });
}

#[cfg(test)]
#[path = "hatch_area_tests.rs"]
mod tests;
