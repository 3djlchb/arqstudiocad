//! The strokes a hatch pattern draws inside its boundary (ADR 0070 D3).
//!
//! A pattern is a set of line families ([`PatternLine`]), each a row of
//! parallel lines repeated for ever, whole or in dashes. [`pattern_strokes`]
//! gives the parts of them that fall in the hatched area, for whoever draws
//! them: the drawing, a picture of the pattern, EXPLODE.
//!
//! Each family is worked out in its own frame, `u` along its lines and `v`
//! across them, about a point near what is drawn: a hatch far from the
//! origin keeps its precision, and an arc of the boundary is met exactly.

use crate::arc::Arc;
use crate::bounds::Bounds2;
use crate::error::{GeometryError, GeometryResult};
use crate::point::Point2;
use crate::vector::Vector2;

/// Which of the areas inside one another a hatch fills, as AutoCAD's
/// island detection.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub enum Islands {
    /// Every other one, from the outermost inwards.
    #[default]
    Normal,
    /// The outermost only, up to its islands.
    Outer,
    /// All of it, as if there were no islands.
    Ignore,
}

impl Islands {
    /// Whether a point inside `depth` loops is filled.
    pub(crate) fn fills(self, depth: usize) -> bool {
        match self {
            Self::Normal => depth % 2 == 1,
            Self::Outer => depth == 1,
            Self::Ignore => depth > 0,
        }
    }
}

/// A family of parallel lines of a hatch pattern, as a line of a `.pat`
/// file gives it: its first line, how far the next one lies, and its dashes.
#[derive(Clone, Debug, PartialEq)]
pub struct PatternLine {
    angle: f64,
    base: Point2,
    along: f64,
    across: f64,
    dashes: Vec<f64>,
}

impl PatternLine {
    /// The family whose first line goes through `base` at `angle` (radians).
    /// Each next line is moved `along` it and `across` it, to its left; with
    /// `across` 0 there is only the first. `dashes` repeat along each line
    /// from its base: positive a dash, negative a gap, 0 a dot; none is a
    /// whole line. Refused with a value that is not finite.
    pub fn new(
        angle: f64,
        base: Point2,
        along: f64,
        across: f64,
        dashes: Vec<f64>,
    ) -> GeometryResult<Self> {
        for (what, value) in [
            ("pattern angle", angle),
            ("pattern shift", along),
            ("pattern spacing", across),
        ] {
            if !value.is_finite() {
                return Err(GeometryError::NonFinite { what });
            }
        }
        if !dashes.iter().map(|d| d.abs()).sum::<f64>().is_finite() {
            return Err(GeometryError::NonFinite {
                what: "pattern dashes",
            });
        }
        Ok(Self {
            angle,
            base,
            along,
            across,
            dashes,
        })
    }

    /// The same, with the way to the next line as a displacement in the
    /// drawing's axes, as a hatch in a DWG keeps it.
    pub fn with_offset(
        angle: f64,
        base: Point2,
        offset: Vector2,
        dashes: Vec<f64>,
    ) -> GeometryResult<Self> {
        let (sin, cos) = angle.sin_cos();
        Self::new(
            angle,
            base,
            offset.x() * cos + offset.y() * sin,
            offset.y() * cos - offset.x() * sin,
            dashes,
        )
    }

    /// The family that draws a dash from `start` to `end` in every tile of a
    /// `width` by `height` grid: how a drawing becomes a pattern (ADR 0070
    /// D2). `start` on `end` is a dot.
    ///
    /// A line repeats on the tiles only when it goes a whole number of them
    /// across while it goes a whole number up, [`MOST_TILES`] of either at
    /// most. One that does not is turned about its middle to the nearest that
    /// does; the angle it was turned by comes second, 0 when it fits.
    pub fn tiled(
        start: Point2,
        end: Point2,
        width: f64,
        height: f64,
    ) -> GeometryResult<(Self, f64)> {
        if !(width.is_finite() && height.is_finite() && width > 0.0 && height > 0.0) {
            return Err(GeometryError::OutOfRange { what: "tile" });
        }
        let way = end - start;
        let length = way.length();
        if length <= 1e-9 * width.min(height) {
            let dot = Self::new(0.0, start, 0.0, height, vec![0.0, -width])?;
            return Ok((dot, 0.0));
        }
        // The nearest way that repeats.
        let mut best = (f64::INFINITY, 0, 0);
        for m in -MOST_TILES..=MOST_TILES {
            for n in 0..=MOST_TILES {
                if common_divisor(m, n) != 1 || (n == 0 && m < 0) {
                    continue;
                }
                let (x, y) = (f64::from(m) * width, f64::from(n) * height);
                let off = (way.x() * y - way.y() * x).abs() / x.hypot(y) / length;
                if off < best.0 - 1e-9 {
                    best = (off, m, n);
                }
            }
        }
        let (off, mut m, mut n) = best;
        if way.x() * f64::from(m) * width + way.y() * f64::from(n) * height < 0.0 {
            (m, n) = (-m, -n);
        }
        let repeat = Vector2::new(f64::from(m) * width, f64::from(n) * height)?;
        let period = repeat.length();
        // The tile whose dash is on the next line: one of those with
        // m·j − n·i = 1.
        let (i, j) = next_tile(m, n);
        let next = Vector2::new(f64::from(i) * width, f64::from(j) * height)?;
        let turned = off > 1e-9;
        let base = if turned {
            let middle = start + way * 0.5;
            middle - repeat * (length / period / 2.0)
        } else {
            start
        };
        let along = next.dot(repeat) / period;
        let line = Self::new(
            repeat.angle(),
            base,
            // The nearest of the dashes of the next line.
            along - (along / period).round() * period,
            width * height / period,
            if length < period - 1e-9 * period {
                vec![length, length - period]
            } else {
                Vec::new()
            },
        )?;
        Ok((line, if turned { off.min(1.0).asin() } else { 0.0 }))
    }

    /// The angle of its lines, in radians.
    pub fn angle(&self) -> f64 {
        self.angle
    }

    /// A point of its first line, where its dashes start.
    pub fn base(&self) -> Point2 {
        self.base
    }

    /// How far each next line is moved along itself.
    pub fn along(&self) -> f64 {
        self.along
    }

    /// The distance to the next line, to the left of its direction when
    /// positive.
    pub fn across(&self) -> f64 {
        self.across
    }

    /// Its dashes: positive a dash, negative a gap, 0 a dot.
    pub fn dashes(&self) -> &[f64] {
        &self.dashes
    }

    /// The way to the next line in the drawing's axes, as a DWG keeps it.
    pub fn offset(&self) -> GeometryResult<Vector2> {
        let (sin, cos) = self.angle.sin_cos();
        Vector2::new(
            self.along * cos - self.across * sin,
            self.along * sin + self.across * cos,
        )
    }

    /// The family as a hatch has it: `scale` times as large, turned by
    /// `rotation` (radians), its pattern starting at `origin`.
    pub fn placed(&self, scale: f64, rotation: f64, origin: Point2) -> GeometryResult<Self> {
        if !(scale.is_finite() && scale > 0.0) {
            return Err(GeometryError::InvalidScale);
        }
        let (sin, cos) = rotation.sin_cos();
        let (x, y) = (self.base.x() * scale, self.base.y() * scale);
        Self::new(
            self.angle + rotation,
            Point2::new(
                origin.x() + x * cos - y * sin,
                origin.y() + x * sin + y * cos,
            )?,
            self.along * scale,
            self.across * scale,
            self.dashes.iter().map(|d| d * scale).collect(),
        )
    }
}

/// The most tiles a line of [`PatternLine::tiled`] crosses before it
/// repeats, either way.
pub const MOST_TILES: i32 = 48;

fn common_divisor(a: i32, b: i32) -> i32 {
    let (mut a, mut b) = (a.abs(), b.abs());
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}

/// `(i, j)` with `m·j − n·i = 1`, for `m` and `n` with no common divisor.
fn next_tile(m: i32, n: i32) -> (i32, i32) {
    // Euclid's algorithm, keeping r = m·x + n·y.
    let (mut r, mut x, mut y) = ((m, n), (1, 0), (0, 1));
    while r.1 != 0 {
        let q = r.0 / r.1;
        r = (r.1, r.0 - q * r.1);
        x = (x.1, x.0 - q * x.1);
        y = (y.1, y.0 - q * y.1);
    }
    // m·x + n·y = ±1.
    (-y.0 * r.0, x.0 * r.0)
}

/// A piece of a pattern inside the hatched area.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PatternStroke {
    /// A dash, or the part of one, from one point to another.
    Dash(Point2, Point2),
    /// A dot.
    Dot(Point2),
}

/// The strokes of `lines` inside `loops`, each a closed outline: its
/// vertices in order, each with the bulge of the segment that leaves it, the
/// last one running back to the first. `islands` tells which of the areas
/// inside one another are filled.
///
/// With `region`, only the strokes in it, cut at its sides: what a view
/// shows of a large hatch. `None` when there would be more than `limit`,
/// which is found out without making them all.
pub fn pattern_strokes(
    loops: &[Vec<(Point2, f64)>],
    islands: Islands,
    lines: &[PatternLine],
    region: Option<Bounds2>,
    limit: usize,
) -> Option<Vec<PatternStroke>> {
    strokes_of(loops, islands, lines, region, limit)
}

/// [`pattern_strokes`], of `lines` from anywhere.
pub(crate) fn strokes_of<'a>(
    loops: &[Vec<(Point2, f64)>],
    islands: Islands,
    lines: impl IntoIterator<Item = &'a PatternLine>,
    region: Option<Bounds2>,
    limit: usize,
) -> Option<Vec<PatternStroke>> {
    let mut strokes = Vec::new();
    let Some(extent) = Bounds2::from_points(loops.iter().flatten().map(|&(p, _)| p)) else {
        return Some(strokes);
    };
    let near = region.unwrap_or(extent).center();
    for line in lines {
        let frame = Frame::new(near, line.angle);
        frame.strokes(loops, islands, line, region, limit, &mut strokes)?;
    }
    Some(strokes)
}

/// How many of `loops` `p` is inside of.
pub(crate) fn depth_at(loops: &[Vec<(Point2, f64)>], p: Point2) -> usize {
    let mut inside = vec![false; loops.len()];
    for piece in Frame::new(p, 0.0).pieces(loops) {
        if piece.low <= 0.0 && piece.high > 0.0 && piece.at(0.0) < 0.0 {
            inside[piece.outline] = !inside[piece.outline];
        }
    }
    inside.iter().filter(|&&within| within).count()
}

/// A family's own axes: `u` along its lines, `v` across them.
struct Frame {
    origin: Point2,
    cos: f64,
    sin: f64,
}

/// A piece of the boundary that only rises or only falls across the lines,
/// from `low` to `high`, so that a line meets it once at most. The line at
/// `high` itself is the next piece's.
struct Piece {
    low: f64,
    high: f64,
    outline: usize,
    path: Path,
}

/// How a [`Piece`] goes.
enum Path {
    /// Straight, through (`u`, `v`), `u` growing `slope` for each `v`.
    Straight { u: f64, v: f64, slope: f64 },
    /// One side of a circle: to the right of its center, or to its left.
    Round {
        u: f64,
        v: f64,
        radius: f64,
        right: bool,
    },
}

impl Piece {
    /// Where the line at `v` meets it.
    fn at(&self, line: f64) -> f64 {
        match self.path {
            Path::Straight { u, v, slope } => u + (line - v) * slope,
            Path::Round {
                u,
                v,
                radius,
                right,
            } => {
                let h = line - v;
                let half = ((radius - h) * (radius + h)).max(0.0).sqrt();
                if right { u + half } else { u - half }
            }
        }
    }
}

impl Frame {
    fn new(origin: Point2, angle: f64) -> Self {
        let (sin, cos) = angle.sin_cos();
        Self { origin, cos, sin }
    }

    /// `p` in the family's axes.
    fn of(&self, p: Point2) -> (f64, f64) {
        let (x, y) = (p.x() - self.origin.x(), p.y() - self.origin.y());
        (x * self.cos + y * self.sin, y * self.cos - x * self.sin)
    }

    /// The point at (`u`, `v`), back in the drawing.
    fn point(&self, u: f64, v: f64) -> Option<Point2> {
        Point2::new(
            self.origin.x() + u * self.cos - v * self.sin,
            self.origin.y() + u * self.sin + v * self.cos,
        )
        .ok()
    }

    /// The part of the line at `v` inside `region`, as its `u` from and to.
    fn within(&self, region: Bounds2, v: f64) -> Option<(f64, f64)> {
        let (x, y) = (
            self.origin.x() - v * self.sin,
            self.origin.y() + v * self.cos,
        );
        let (mut from, mut to) = (f64::NEG_INFINITY, f64::INFINITY);
        for (at, way, min, max) in [
            (x, self.cos, region.min().x(), region.max().x()),
            (y, self.sin, region.min().y(), region.max().y()),
        ] {
            if way == 0.0 {
                if at < min || at > max {
                    return None;
                }
                continue;
            }
            let (a, b) = ((min - at) / way, (max - at) / way);
            from = from.max(a.min(b));
            to = to.min(a.max(b));
        }
        (from < to).then_some((from, to))
    }

    /// The boundary cut where it turns back across the lines. The pieces of
    /// an outline share their ends to the last digit, so every line meets it
    /// an even number of times.
    fn pieces(&self, loops: &[Vec<(Point2, f64)>]) -> Vec<Piece> {
        let mut pieces = Vec::new();
        for (outline, vertices) in loops.iter().enumerate() {
            let mut add = |from: f64, to: f64, path: Path| {
                if from != to {
                    pieces.push(Piece {
                        low: from.min(to),
                        high: from.max(to),
                        outline,
                        path,
                    });
                }
            };
            for (i, &(start, bulge)) in vertices.iter().enumerate() {
                let (end, _) = vertices[(i + 1) % vertices.len()];
                let (a, b) = (self.of(start), self.of(end));
                // Too flat to tell from its chord: as an arc, its far center
                // would cost more precision than its bend is worth.
                let bulge = if bulge.abs() < 1e-8 { 0.0 } else { bulge };
                let arc = Point2::new(a.0, a.1)
                    .and_then(|p| Ok((p, Point2::new(b.0, b.1)?)))
                    .and_then(|(p, q)| Arc::from_bulge(p, q, bulge));
                let Ok((arc, backward)) = arc else {
                    let slope = (b.0 - a.0) / (b.1 - a.1);
                    add(
                        a.1,
                        b.1,
                        Path::Straight {
                            u: a.0,
                            v: a.1,
                            slope,
                        },
                    );
                    continue;
                };
                // Counterclockwise from here on: the way does not matter.
                let (first, last) = if backward { (b.1, a.1) } else { (a.1, b.1) };
                let (u, v, radius) = (arc.center().x(), arc.center().y(), arc.radius());
                let (from, to) = (arc.start_angle(), arc.start_angle() + arc.sweep());
                let mut at = (from, first);
                // It turns back at its top and its bottom, half turns apart.
                let quarter = std::f64::consts::FRAC_PI_2;
                for k in [1.0, 3.0, 5.0, 7.0] {
                    let turn = k * quarter;
                    if turn <= from || turn >= to {
                        continue;
                    }
                    let extreme = if k == 1.0 || k == 5.0 {
                        v + radius
                    } else {
                        v - radius
                    };
                    let right = f64::midpoint(at.0, turn).cos() > 0.0;
                    add(
                        at.1,
                        extreme,
                        Path::Round {
                            u,
                            v,
                            radius,
                            right,
                        },
                    );
                    at = (turn, extreme);
                }
                let right = f64::midpoint(at.0, to).cos() > 0.0;
                add(
                    at.1,
                    last,
                    Path::Round {
                        u,
                        v,
                        radius,
                        right,
                    },
                );
            }
        }
        pieces.sort_by(|a, b| a.low.total_cmp(&b.low));
        pieces
    }

    /// Adds the strokes of one family; `None` past `limit` in all.
    fn strokes(
        &self,
        loops: &[Vec<(Point2, f64)>],
        islands: Islands,
        line: &PatternLine,
        region: Option<Bounds2>,
        limit: usize,
        strokes: &mut Vec<PatternStroke>,
    ) -> Option<()> {
        let period: f64 = line.dashes.iter().map(|d| d.abs()).sum();
        if period > 0.0 && line.dashes.iter().all(|&d| d < 0.0) {
            return Some(());
        }
        let pieces = self.pieces(loops);
        let mut low = pieces.first().map_or(f64::INFINITY, |p| p.low);
        let mut high = pieces
            .iter()
            .fold(f64::NEG_INFINITY, |high, p| high.max(p.high));
        if let Some(region) = region {
            let sides = region.corners().map(|c| self.of(c).1);
            low = low.max(sides.iter().copied().fold(f64::INFINITY, f64::min));
            high = high.min(sides.iter().copied().fold(f64::NEG_INFINITY, f64::max));
        }
        if low > high {
            return Some(());
        }
        // The lines from the lowest to the highest, whichever way they go.
        let (base_u, base_v) = self.of(line.base);
        let (along, across) = if line.across < 0.0 {
            (-line.along, -line.across)
        } else {
            (line.along, line.across)
        };
        let (first, last) = if across > 0.0 {
            (
                ((low - base_v) / across).ceil(),
                ((high - base_v) / across).floor(),
            )
        } else {
            (0.0, 0.0)
        };
        if last - first >= limit as f64 {
            return None;
        }
        // Nothing shorter than this is a stroke: two edges met at a corner.
        let speck = 1e-12 * (high - low).max(across);
        let mut next = 0;
        let mut active: Vec<&Piece> = Vec::new();
        let mut meets: Vec<(f64, usize)> = Vec::new();
        let mut inside = vec![false; loops.len()];
        let mut k = first;
        while k <= last {
            let v = base_v + k * across;
            let start = base_u + k * along;
            k += 1.0;
            while pieces.get(next).is_some_and(|p| p.low <= v) {
                active.push(&pieces[next]);
                next += 1;
            }
            active.retain(|p| p.high > v);
            meets.clear();
            meets.extend(active.iter().map(|p| (p.at(v), p.outline)));
            meets.sort_by(|a, b| a.0.total_cmp(&b.0));
            let Some(window) = region.map_or(Some((f64::NEG_INFINITY, f64::INFINITY)), |r| {
                self.within(r, v)
            }) else {
                continue;
            };
            let mut depth: usize = 0;
            let mut filled_from = None;
            for &(u, outline) in &meets {
                inside[outline] = !inside[outline];
                if inside[outline] {
                    depth += 1;
                } else {
                    depth -= 1;
                }
                match (filled_from, islands.fills(depth)) {
                    (None, true) => filled_from = Some(u),
                    (Some(from), false) => {
                        filled_from = None;
                        let (a, b) = (f64::max(from, window.0), u.min(window.1));
                        if b - a > speck {
                            self.dashes(line, period, (start, v), (a, b), limit, strokes)?;
                        }
                    }
                    _ => {}
                }
            }
        }
        Some(())
    }

    /// Adds the dashes of the line at `v` that fall between `a` and `b`,
    /// the pattern starting at `start`.
    fn dashes(
        &self,
        line: &PatternLine,
        period: f64,
        (start, v): (f64, f64),
        (a, b): (f64, f64),
        limit: usize,
        strokes: &mut Vec<PatternStroke>,
    ) -> Option<()> {
        let mut add = |stroke: Option<PatternStroke>| {
            strokes.extend(stroke);
            (strokes.len() <= limit).then_some(())
        };
        let dash = |a: f64, b: f64| Some(PatternStroke::Dash(self.point(a, v)?, self.point(b, v)?));
        if period <= 0.0 {
            return add(dash(a, b));
        }
        let (first, last) = (
            ((a - start) / period).floor(),
            ((b - start) / period).floor(),
        );
        if last - first > limit as f64 {
            return None;
        }
        let speck = 1e-9 * period;
        let mut n = first;
        while n <= last {
            let mut u = start + n * period;
            n += 1.0;
            for &d in &line.dashes {
                if d == 0.0 {
                    if u >= a && u <= b {
                        add(self.point(u, v).map(PatternStroke::Dot))?;
                    }
                } else if d > 0.0 {
                    let (from, to) = (u.max(a), (u + d).min(b));
                    if to - from > speck {
                        add(dash(from, to))?;
                    }
                }
                u += d.abs();
            }
        }
        Some(())
    }
}

#[cfg(test)]
#[path = "hatch_tests.rs"]
mod tests;
