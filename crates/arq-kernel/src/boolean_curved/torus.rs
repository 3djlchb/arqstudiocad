//! A torus's face in its two angles (ADR 0033 delivery 3.2).
//!
//! A point of the torus is `C + (R + r cos v) e(u) + r sin v a`, `u` the
//! angle round the axis `a` from `e1`, `v` the angle round the tube from
//! its outside. The domain is `(x, y) = (σu, v)`, σ = ±1 so the domain
//! turns about the face's outward normal, in a window of one turn each way
//! that starts where nothing happens: `[x0, x0 + 2π] × [y0, y0 + 2π]`.
//!
//! - **Its circles are lines there:** a circle round the axis (a plane
//!   across it cuts the torus in two) is `y` constant; a circle round the
//!   tube (a plane through the axis cuts it in two) is `x` constant; a
//!   cylinder or a cone on the axis cuts it in circles round the axis too
//!   (delivery 3.3). Other curves (a plane at an angle, or along the axis
//!   off it, cuts a quartic) are refused until delivery 4.
//! - **Two seams:** a region crossing the window's edges is closed along
//!   them. Which side of an edge is inside follows from the way each curve
//!   crosses it, the region on its left; an edge no curve crosses is inside
//!   or outside as the window's corner is.
//! - **Only ring tori:** a torus whose tube crosses its axis (an apple or a
//!   lemon) is refused.

use std::f64::consts::{PI, TAU};

use arq_geometry::{CurvedRegion, Point2, Point3, Tolerance, Trim, Vector3};

use super::{Span, geometry};
use crate::boolean::BooleanError;

/// A torus's frame and window.
#[derive(Clone, Copy, Debug)]
pub(super) struct Grid {
    pub(super) center: Point3,
    pub(super) axis: Vector3,
    pub(super) e1: Vector3,
    pub(super) e2: Vector3,
    /// The distance from the center to the tube's center circle.
    pub(super) big: f64,
    /// The tube's radius.
    pub(super) small: f64,
    /// +1 when the face's outside is away from the tube's center circle,
    /// −1 toward it.
    pub(super) sigma: f64,
    /// Where the window starts in `x` and in `y`.
    pub(super) x0: f64,
    pub(super) y0: f64,
}

impl Grid {
    /// The tube's center circle's point nearest `p`.
    fn core(&self, p: Point3) -> Point3 {
        let d = p - self.center;
        let radial = d - self.axis * d.dot(self.axis);
        let e = radial.normalized().unwrap_or(self.e1);
        self.center + e * self.big
    }

    /// `p`, on the torus, in the window.
    pub(super) fn flat(&self, p: Point3) -> [f64; 2] {
        let d = p - self.center;
        let h = d.dot(self.axis);
        let radial = d - self.axis * h;
        let u = d.dot(self.e2).atan2(d.dot(self.e1));
        let v = h.atan2(radial.length() - self.big);
        let x = self.sigma * u;
        [
            self.x0 + (x - self.x0).rem_euclid(TAU),
            self.y0 + (v - self.y0).rem_euclid(TAU),
        ]
    }

    /// The point of the torus at `q` of the domain.
    pub(super) fn lift(&self, q: [f64; 2]) -> Point3 {
        let (s, c) = (self.sigma * q[0]).sin_cos();
        let (sv, cv) = q[1].sin_cos();
        self.center
            + (self.e1 * c + self.e2 * s) * (self.big + self.small * cv)
            + self.axis * (self.small * sv)
    }

    /// The outward unit normal at `p`.
    pub(super) fn normal(&self, p: Point3) -> Vector3 {
        let out = p - self.core(p);
        out.normalized().unwrap_or(self.axis) * self.sigma
    }

    /// How far `p` lies outside the torus, along its outward normal.
    pub(super) fn height(&self, p: Point3) -> f64 {
        self.sigma * ((p - self.core(p)).length() - self.small)
    }

    /// How long a step of `x` and of `y` is on the surface at `y`.
    pub(super) fn scales(&self, y: f64) -> (f64, f64) {
        (self.big + self.small * y.cos(), self.small)
    }

    /// Half the side of a box round the whole torus.
    pub(super) fn reach(&self) -> f64 {
        self.big + self.small
    }
}

/// The angle `p` turns round `around` along `span`, from its start, by
/// `angle` read at each of its points: how far it turns, its sign the way.
fn turned(span: &Span, angle: impl Fn(Point3) -> f64) -> (f64, f64) {
    let first = angle(span.point(0.0));
    let mut last = first;
    let mut total = 0.0;
    let n = 64;
    for i in 1..=n {
        let now = angle(span.point(i as f64 / n as f64));
        let mut d = now - last;
        if d > PI {
            d -= TAU;
        } else if d < -PI {
            d += TAU;
        }
        total += d;
        last = now;
    }
    (first, total)
}

/// `span`, a circle's arc on the torus, in its domain, not yet brought into
/// the window: a line of `y` constant for a circle round the axis, of `x`
/// constant for one round the tube. Other curves are refused.
pub(super) fn trim_of(grid: &Grid, span: &Span) -> Result<Trim, BooleanError> {
    // Lying on the axis, or on the tube's center circle, to rounding.
    let t = 1e-9 * grid.reach();
    let Span::Arc { center, a, b, .. } = *span else {
        return Err(BooleanError::Curved);
    };
    let pt = |x: f64, y: f64| Point2::new(x, y).map_err(geometry);
    let normal = a.cross(b).normalized().map_err(geometry)?;
    let along = normal.dot(grid.axis).abs();
    let d = center - grid.center;
    let off = (d - grid.axis * d.dot(grid.axis)).length();
    let u_of = |p: Point3| {
        let w = p - grid.center;
        w.dot(grid.e2).atan2(w.dot(grid.e1))
    };
    let v_of = |p: Point3| {
        let w = p - grid.center;
        let h = w.dot(grid.axis);
        h.atan2((w - grid.axis * h).length() - grid.big)
    };
    if (along - 1.0).abs() <= 1e-9 && off <= t {
        // Round the axis: one v.
        let (u, du) = turned(span, u_of);
        let y = v_of(span.point(0.0));
        let x = grid.sigma * u;
        return Ok(Trim::Segment {
            from: pt(x, y)?,
            to: pt(x + grid.sigma * du, y)?,
        });
    }
    if along <= 1e-9 && normal.dot(d).abs() <= t && (d.length() - grid.big).abs() <= t {
        // Round the tube, in a plane through the axis: one u.
        let x = grid.sigma * u_of(center);
        let (v, dv) = turned(span, v_of);
        return Ok(Trim::Segment {
            from: pt(x, v)?,
            to: pt(x, v + dv)?,
        });
    }
    Err(BooleanError::Curved)
}

/// The middle of the widest gap between angles, as a window's start.
fn widest_gap(mut events: Vec<f64>) -> f64 {
    events.iter_mut().for_each(|e| *e = e.rem_euclid(TAU));
    events.sort_by(f64::total_cmp);
    events.dedup_by(|a, b| (*a - *b).abs() < 1e-12);
    if events.is_empty() {
        return 0.0;
    }
    let mut best = (
        events[0] + TAU - events[events.len() - 1],
        events[events.len() - 1],
    );
    for w in events.windows(2) {
        if w[1] - w[0] > best.0 {
            best = (w[1] - w[0], w[0]);
        }
    }
    (best.1 + best.0 / 2.0).rem_euclid(TAU)
}

/// A window's start away from every trim's ends and lines, in `x` and `y`.
pub(super) fn quiet<'a>(trims: impl Iterator<Item = &'a Trim> + Clone) -> (f64, f64) {
    let ends = |k: usize| {
        trims
            .clone()
            .flat_map(|t| [t.start(), t.end()])
            .map(|p| if k == 0 { p.x() } else { p.y() })
            .collect::<Vec<_>>()
    };
    (widest_gap(ends(0)), widest_gap(ends(1)))
}

/// The parts of `trim`, a line of the domain, in the window, each shifted
/// into it, with the share of the trim each runs from and to.
pub(super) fn window(
    grid: &Grid,
    trim: &Trim,
    t: f64,
) -> Result<Vec<(Trim, f64, f64)>, BooleanError> {
    let Trim::Segment { from, to } = *trim else {
        return Err(BooleanError::NonManifold);
    };
    let (a, b) = ([from.x(), from.y()], [to.x(), to.y()]);
    let starts = [grid.x0, grid.y0];
    // The coordinate that runs, and the one that stays.
    let k = if (b[0] - a[0]).abs() >= (b[1] - a[1]).abs() {
        0
    } else {
        1
    };
    let fixed = 1 - k;
    let into = |c: f64, s: f64| s + (c - s).rem_euclid(TAU);
    let stay = into(a[fixed], starts[fixed]);
    let (lo, hi) = (a[k].min(b[k]), a[k].max(b[k]));
    if hi - lo <= t {
        return Ok(Vec::new());
    }
    let s0 = starts[k];
    let k0 = ((lo - s0) / TAU).floor() as i64;
    let k1 = ((hi - s0) / TAU).ceil() as i64;
    let mut cuts: Vec<f64> = (k0..=k1)
        .map(|j| s0 + TAU * j as f64)
        .filter(|&c| c > lo + t && c < hi - t)
        .map(|c| (c - a[k]) / (b[k] - a[k]))
        .collect();
    cuts.sort_by(f64::total_cmp);
    let mut out = Vec::new();
    let mut w0 = 0.0;
    for w1 in cuts.into_iter().chain([1.0]) {
        let (c0, c1) = (a[k] + (b[k] - a[k]) * w0, a[k] + (b[k] - a[k]) * w1);
        let shift = TAU * (((c0 + c1) / 2.0 - s0) / TAU).floor();
        let point = |c: f64| {
            let mut q = [0.0; 2];
            q[k] = c - shift;
            q[fixed] = stay;
            Point2::new(q[0], q[1]).map_err(geometry)
        };
        out.push((
            Trim::Segment {
                from: point(c0)?,
                to: point(c1)?,
            },
            w0,
            w1,
        ));
        w0 = w1;
    }
    Ok(out)
}

/// A crossing of a window's edge: where along it, and whether the region
/// lies after it along the edge (above it on an edge of `x`, to its right
/// on an edge of `y`).
type Crossing = (f64, bool);

/// The region bounded by `trims` (not yet in the window) on the torus, the
/// face on their left, closed along the window's edges; the whole torus
/// when there are none and `whole`.
pub(super) fn close(
    grid: &Grid,
    trims: &[Trim],
    whole: bool,
    tol: Tolerance,
) -> Result<CurvedRegion, BooleanError> {
    let t = tol.linear();
    let mut inside: Vec<Trim> = Vec::new();
    for trim in trims {
        inside.extend(window(grid, trim, t)?.into_iter().map(|(p, _, _)| p));
    }
    let (x0, y0) = (grid.x0, grid.y0);
    let on = |c: f64, s: f64| (c - s).abs() <= t || (c - s - TAU).abs() <= t;
    // Where the trims cross the edges of x (along y) and of y (along x).
    let mut across_x: Vec<Crossing> = Vec::new();
    let mut across_y: Vec<Crossing> = Vec::new();
    for trim in &inside {
        let (p, q) = (trim.start(), trim.end());
        let (dx, dy) = (q.x() - p.x(), q.y() - p.y());
        if dx.abs() > dy.abs() {
            for e in [p, q] {
                if on(e.x(), x0) {
                    // Running +x, the region is above (on its left).
                    across_x.push((e.y(), dx > 0.0));
                }
            }
        } else {
            for e in [p, q] {
                if on(e.y(), y0) {
                    // Running +y, the region is to its left, before it.
                    across_y.push((e.x(), dy < 0.0));
                }
            }
        }
    }
    let tidy = |c: &mut Vec<Crossing>| {
        c.sort_by(|a, b| a.0.total_cmp(&b.0));
        c.dedup_by(|a, b| (a.0 - b.0).abs() <= t);
    };
    tidy(&mut across_x);
    tidy(&mut across_y);
    // Whether the window's corner is inside: from the last crossing of
    // either edge, whose side runs on round to the corner.
    let corner = if let Some(&(_, after)) = across_x.last() {
        after
    } else if let Some(&(_, after)) = across_y.last() {
        after
    } else if inside.is_empty() {
        whole
    } else {
        // Curves inside the window only: holes in the whole torus when they
        // bound nothing on their own.
        CurvedRegion::from_trims(&inside, tol).area() <= 0.0
    };
    let point = |x: f64, y: f64| Point2::new(x, y).map_err(geometry);
    // The stretches of an edge inside, from its crossings and the corner.
    let stretches = |c: &[Crossing], s: f64| -> Vec<(f64, f64)> {
        if c.is_empty() {
            return if corner {
                vec![(s, s + TAU)]
            } else {
                Vec::new()
            };
        }
        let mut out = Vec::new();
        for (i, &(at, after)) in c.iter().enumerate() {
            if !after {
                continue;
            }
            match c.get(i + 1) {
                Some(&(next, _)) => out.push((at, next)),
                None => {
                    // Round the corner: to the window's end, and from its
                    // start to the first crossing.
                    out.push((at, s + TAU));
                    out.push((s, c[0].0));
                }
            }
        }
        out.retain(|(a, b)| b - a > t);
        out
    };
    for (a, b) in stretches(&across_x, y0) {
        // The left edge runs down, the right one up: the region on the left.
        inside.push(Trim::Segment {
            from: point(x0, b)?,
            to: point(x0, a)?,
        });
        inside.push(Trim::Segment {
            from: point(x0 + TAU, a)?,
            to: point(x0 + TAU, b)?,
        });
    }
    for (a, b) in stretches(&across_y, x0) {
        // The bottom edge runs +x, the top one back.
        inside.push(Trim::Segment {
            from: point(a, y0)?,
            to: point(b, y0)?,
        });
        inside.push(Trim::Segment {
            from: point(b, y0 + TAU)?,
            to: point(a, y0 + TAU)?,
        });
    }
    Ok(CurvedRegion::from_trims(&inside, tol))
}

/// A torus's pieces joined again where an edge of the window cut one face:
/// a piece meeting the right edge over some heights is one face with the
/// piece meeting the left edge over the same heights, and so for the top
/// and the bottom.
pub(super) fn across_seams(
    grid: &Grid,
    pieces: Vec<CurvedRegion>,
    tol: Tolerance,
) -> Vec<CurvedRegion> {
    let t = tol.linear();
    // A piece's stretches along one edge: where the coordinate `k` is `c`.
    let stretches = |piece: &CurvedRegion, k: usize, c: f64| -> Vec<(f64, f64)> {
        piece
            .contours()
            .iter()
            .flatten()
            .filter_map(|trim| match trim {
                Trim::Segment { from, to } => {
                    let (f, g) = ([from.x(), from.y()], [to.x(), to.y()]);
                    ((f[k] - c).abs() <= t && (g[k] - c).abs() <= t)
                        .then(|| (f[1 - k].min(g[1 - k]), f[1 - k].max(g[1 - k])))
                }
                _ => None,
            })
            .collect()
    };
    let mut parent: Vec<usize> = (0..pieces.len()).collect();
    fn root(parent: &mut [usize], mut i: usize) -> usize {
        while parent[i] != i {
            parent[i] = parent[parent[i]];
            i = parent[i];
        }
        i
    }
    for (k, s) in [(0, grid.x0), (1, grid.y0)] {
        let low: Vec<_> = pieces.iter().map(|p| stretches(p, k, s)).collect();
        let high: Vec<_> = pieces.iter().map(|p| stretches(p, k, s + TAU)).collect();
        for (i, hi) in high.iter().enumerate() {
            for (j, lo) in low.iter().enumerate() {
                let meets = hi
                    .iter()
                    .any(|&(a, b)| lo.iter().any(|&(c, d)| a.max(c) < b.min(d) - t));
                if meets {
                    let (ri, rj) = (root(&mut parent, i), root(&mut parent, j));
                    parent[ri] = rj;
                }
            }
        }
    }
    let mut groups: Vec<(usize, Vec<Vec<Trim>>)> = Vec::new();
    for (i, piece) in pieces.iter().enumerate() {
        let r = root(&mut parent, i);
        match groups.iter_mut().find(|g| g.0 == r) {
            Some(g) => g.1.extend(piece.contours().iter().cloned()),
            None => groups.push((r, piece.contours().to_vec())),
        }
    }
    groups
        .into_iter()
        .filter_map(|(_, contours)| CurvedRegion::new(contours, tol).ok())
        .collect()
}

/// A trim of the domain lifted back to its circle's arc; none for a piece
/// of the window's edge.
pub(super) fn span_of(grid: &Grid, trim: &Trim, t: f64) -> Result<Option<Span>, BooleanError> {
    let Trim::Segment { from, to } = *trim else {
        return Err(BooleanError::NonManifold);
    };
    let on = |c: f64, s: f64| (c - s).abs() <= t || (c - s - TAU).abs() <= t;
    if (from.y() - to.y()).abs() <= t {
        if on(from.y(), grid.y0) {
            return Ok(None);
        }
        // Round the axis at one v.
        let (sv, cv) = from.y().sin_cos();
        let rho = grid.big + grid.small * cv;
        return Ok(Some(Span::Arc {
            center: grid.center + grid.axis * (grid.small * sv),
            a: grid.e1 * rho,
            b: grid.e2 * rho,
            start: grid.sigma * from.x(),
            sweep: grid.sigma * (to.x() - from.x()),
        }));
    }
    if (from.x() - to.x()).abs() <= t {
        if on(from.x(), grid.x0) {
            return Ok(None);
        }
        // Round the tube at one u.
        let (s, c) = (grid.sigma * from.x()).sin_cos();
        let e = grid.e1 * c + grid.e2 * s;
        return Ok(Some(Span::Arc {
            center: grid.center + e * grid.big,
            a: e * grid.small,
            b: grid.axis * grid.small,
            start: from.y(),
            sweep: to.y() - from.y(),
        }));
    }
    Err(BooleanError::NonManifold)
}

/// Where the plane through `o` with unit normal `n` cuts the torus: two
/// circles round the axis for a plane across it, two round the tube for
/// one through it, none where it misses the torus or touches it; a quartic
/// otherwise, refused until delivery 4.
pub(super) fn plane_torus(
    o: Point3,
    n: Vector3,
    grid: &Grid,
    t: f64,
) -> Result<Vec<Span>, BooleanError> {
    let along = n.dot(grid.axis);
    let dist = (grid.center - o).dot(n);
    let whole = |center: Point3, a: Vector3, b: Vector3| Span::Arc {
        center,
        a,
        b,
        start: 0.0,
        sweep: TAU,
    };
    if (along.abs() - 1.0).abs() <= 1e-9 {
        // Across the axis, at height h from the center.
        let h = -dist / along;
        if h.abs() >= grid.small - t {
            return Ok(Vec::new());
        }
        let v = (h / grid.small).asin();
        let center = grid.center + grid.axis * h;
        return Ok([v, PI - v]
            .into_iter()
            .map(|v| {
                let rho = grid.big + grid.small * v.cos();
                whole(center, grid.e1 * rho, grid.e2 * rho)
            })
            .collect());
    }
    // How near the plane comes to the tube's center circle: it misses the
    // torus when that is beyond the tube.
    let slant = (1.0 - along * along).max(0.0).sqrt();
    if dist.abs() - grid.big * slant >= grid.small - t {
        return Ok(Vec::new());
    }
    if along.abs() <= 1e-9 && dist.abs() <= t {
        // Through the axis: round the tube, on both sides of it.
        let e = grid.axis.cross(n).normalized().map_err(geometry)?;
        return Ok([e, -e]
            .into_iter()
            .map(|e| {
                whole(
                    grid.center + e * grid.big,
                    e * grid.small,
                    grid.axis * grid.small,
                )
            })
            .collect());
    }
    Err(BooleanError::Curved)
}

/// Where the ray from `p` along the unit `w` meets the torus, as distances
/// along it: the roots of a quartic, found where it changes sign along the
/// stretch of the ray within the torus's ball.
pub(super) fn ray_hits(grid: &Grid, p: Point3, w: Vector3) -> Vec<f64> {
    let d = p - grid.center;
    let (b, dd) = (d.dot(w), d.dot(d));
    // Within the ball of radius R + r: s² + 2bs + dd ≤ (R + r)².
    let out = grid.reach();
    let disc = b * b - (dd - out * out);
    if disc <= 0.0 {
        return Vec::new();
    }
    let (s0, s1) = (-b - disc.sqrt(), -b + disc.sqrt());
    let (da, wa) = (d.dot(grid.axis), w.dot(grid.axis));
    let (big, small) = (grid.big, grid.small);
    // (|q|² + R² − r²)² − 4R² (|q|² − (q·a)²) at q = d + s w.
    let f = |s: f64| {
        let q2 = s * s + 2.0 * b * s + dd;
        let qa = da + s * wa;
        let k = q2 + big * big - small * small;
        k * k - 4.0 * big * big * (q2 - qa * qa)
    };
    let n = 512;
    let mut hits = Vec::new();
    let mut last = (s0, f(s0));
    for i in 1..=n {
        let s = s0 + (s1 - s0) * i as f64 / n as f64;
        let now = (s, f(s));
        if now.1 == 0.0 {
            hits.push(s);
        } else if last.1 * now.1 < 0.0 {
            let (mut lo, mut hi) = (last, now);
            for _ in 0..100 {
                let mid = (lo.0 + hi.0) / 2.0;
                let fm = f(mid);
                if fm == 0.0 || (hi.0 - lo.0).abs() <= 1e-15 * (1.0 + mid.abs()) {
                    lo = (mid, fm);
                    break;
                }
                if lo.1 * fm < 0.0 {
                    hi = (mid, fm);
                } else {
                    lo = (mid, fm);
                }
            }
            hits.push(lo.0);
        }
        last = now;
    }
    hits
}

/// The points of the domain just beside `q` across any edge of the window
/// it lies on: itself when on none.
pub(super) fn beside(grid: &Grid, q: Point2, t: f64) -> Vec<Point2> {
    let on = |c: f64, s: f64| (c - s).abs() <= t || (c - s - TAU).abs() <= t;
    let (sx, sy) = grid.scales(q.y());
    let hair = |scale: f64| (100.0 * t / scale.max(t)).min(0.1);
    let xs = if on(q.x(), grid.x0) {
        let h = hair(sx);
        vec![grid.x0 + h, grid.x0 + TAU - h]
    } else {
        vec![q.x()]
    };
    let ys = if on(q.y(), grid.y0) {
        let h = hair(sy);
        vec![grid.y0 + h, grid.y0 + TAU - h]
    } else {
        vec![q.y()]
    };
    xs.iter()
        .flat_map(|&x| ys.iter().filter_map(move |&y| Point2::new(x, y).ok()))
        .collect()
}

/// Whether a flat face whose loops pass through `points` lies clear of the
/// torus, wholly inside its tube or wholly outside it: the distance to the
/// tube's center circle changes no faster than the point moves, so it stays
/// on one side of the tube's radius over the ball round the face's points.
pub(super) fn clear(grid: &Grid, points: &[Point3], t: f64) -> bool {
    if points.is_empty() {
        return false;
    }
    let sum = points
        .iter()
        .fold(Vector3::new(0.0, 0.0, 0.0).expect("finite"), |s, p| {
            s + (*p - Point3::ORIGIN)
        });
    let middle = Point3::ORIGIN + sum / points.len() as f64;
    let ball = points
        .iter()
        .map(|p| (*p - middle).length())
        .fold(0.0, f64::max);
    let gap = ((middle - grid.core(middle)).length() - grid.small).abs();
    gap > ball + t
}

/// Whether the torus is a ring: its tube clear of its axis.
pub(super) fn is_ring(big: f64, small: f64) -> bool {
    small > 0.0 && big > small
}
