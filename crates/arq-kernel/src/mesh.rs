//! Shading a body (ADR 0057 D3): its faces as triangles that stray at most
//! a chord from their surfaces, each vertex with the surface's outward
//! normal, so curved faces shade smoothly.
//!
//! # How
//!
//! Each face is triangulated in its surface's parameters `(u, v)` (see
//! [`Chart`]), then lifted to space:
//!
//! 1. **Its loops** are the edges' polylines, the very points
//!    [`Body::wireframe`] draws, so a face meets its neighbors and its
//!    edges without cracks. Each loop is lifted to `(u, v)` continuously;
//!    where it passes through a pole (a sphere's, a cone's apex) it runs
//!    along the pole's line from the meridian it arrives by to the one it
//!    leaves by.
//! 2. **Cut open.** On a closed surface the loops are cut where they cross
//!    the seam (`u = u₀`, and `v = v₀` on a torus) and brought into one
//!    period, the domain's rectangle. A loop that goes round the axis
//!    becomes a piece from one side of the rectangle to the other. The
//!    pieces are joined into polygons along the rectangle's sides, the face
//!    on their left (as ACIS has it seen from outside): along a seam, or a
//!    pole's line. A surface with no loop at all (a whole sphere or torus)
//!    is the whole rectangle.
//! 3. **Ear clipping** triangulates each polygon with its holes, the holes
//!    bridged to it first (after Eberly's "Triangulation by ear clipping",
//!    the idea Mapbox's earcut also follows; see `THIRD_PARTY.md`).
//! 4. **Cells.** Before that, each polygon is cut by a grid of lines of
//!    constant `u` and `v`, fine enough for the chord along both (the
//!    same steps the seams and poles' lines were cut at), clipping it to
//!    each cell in turn (Sutherland–Hodgman, convex cells): the cells
//!    share the points where a line crosses the polygon, so the triangles
//!    of neighboring cells meet without a crack. A point where a grid
//!    line crosses an edge lies on the edge's chord, where the neighboring
//!    face has it too; any other lies on the surface.

use std::collections::HashSet;

use arq_geometry::{Point3, Vector3};

use crate::brep::{Body, Face};
use crate::chart::Chart;
use crate::tessellate::{edge_polyline, outward};

/// A body's faces as triangles.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Mesh {
    /// The vertices.
    pub points: Vec<Point3>,
    /// Each vertex's unit normal, out of the face it belongs to: each face
    /// has vertices of its own, so an edge between two faces stays sharp.
    pub normals: Vec<Vector3>,
    /// Indices into `points`, counterclockwise seen from outside.
    pub triangles: Vec<[u32; 3]>,
}

impl Mesh {
    /// Its area: the triangles' in all.
    pub fn area(&self) -> f64 {
        self.triangles
            .iter()
            .map(|t| {
                let [a, b, c] = t.map(|i| self.points[i as usize]);
                (b - a).cross(c - a).length() / 2.0
            })
            .sum()
    }
}

/// Steps a seam or a pole's line is cut into, at most.
const MOST_STEPS: usize = 1024;

impl Body {
    /// The body's faces as triangles within `chord` of their surfaces, on
    /// the same edge polylines as [`Body::wireframe`] with that chord. A
    /// face whose loops make no polygon is left out.
    pub fn mesh(&self, chord: f64) -> Mesh {
        let edges: Vec<Vec<Point3>> = self
            .edges()
            .iter()
            .map(|e| edge_polyline(self, e, chord))
            .collect();
        let mut mesh = Mesh::default();
        for face in self.faces() {
            face_mesh(self, face, &edges, chord.max(f64::MIN_POSITIVE), &mut mesh);
        }
        mesh
    }
}

/// A point in a surface's parameters.
type Uv = (f64, f64);

/// A vertex of a face being triangulated: where it is in the parameters and
/// in space. A loop's vertices keep their points on the edges' polylines.
#[derive(Clone, Copy, Debug)]
struct V {
    uv: Uv,
    p: Point3,
}

/// A polyline of vertices, closed or not.
#[derive(Clone, Debug)]
struct Path {
    points: Vec<V>,
    closed: bool,
    /// Open only for going round a period: its end is its start a period
    /// on, so the pieces it is cut into at its two ends are one.
    wraps: bool,
}

/// The rectangle of one period: `u` and `v` from `lo` to `hi`.
#[derive(Clone, Copy, Debug)]
struct Domain {
    lo: Uv,
    hi: Uv,
}

fn face_mesh(body: &Body, face: &Face, edges: &[Vec<Point3>], chord: f64, out: &mut Mesh) {
    let chart = Chart::new(&face.surface);
    let (pu, pv) = chart.periods();
    let poles = chart.poles();
    let loops: Vec<Vec<Point3>> = face
        .loops
        .iter()
        .map(|lp| loop_points(body, lp.index(), edges))
        .collect();
    let Some(sigma) = orientation(&chart, face, &loops) else {
        return;
    };
    // The loops in (u, v), the face on their left.
    let mut paths: Vec<Path> = Vec::new();
    for points in &loops {
        if let Some(mut path) = lift(&chart, points, &poles) {
            if sigma < 0.0 {
                path.points.reverse();
            }
            paths.push(path);
        }
    }
    let periods = [pu, pv];
    let starts = [chart.u_start(), chart.v_start()];
    for axis in 0..2 {
        if let Some(period) = periods[axis] {
            paths = cut(paths, axis, starts[axis], period);
        }
    }
    let Some(domain) = domain_of(&paths, periods, starts, &poles) else {
        return;
    };
    let steps = [
        side_steps(&chart, 0, domain, chord),
        side_steps(&chart, 1, domain, chord),
    ];
    let mut verts: Vec<V> = Vec::new();
    let mut rings: Vec<Vec<u32>> = Vec::new();
    // For each ring, whether the segment from each of its vertices is an
    // edge's chord.
    let mut chord_flags: Vec<Vec<bool>> = Vec::new();
    let (closed, open): (Vec<Path>, Vec<Path>) = paths.into_iter().partition(|p| p.closed);
    let bounded = |axis: usize| periods[axis].is_some() || (axis == 1 && !poles.is_empty());
    for ring in walk(&open, domain, steps, &chart) {
        let (points, flags): (Vec<V>, Vec<bool>) = ring.into_iter().unzip();
        push_ring(&mut verts, &mut rings, &mut chord_flags, points, flags);
    }
    for path in closed {
        let points = along_poles(&path.points, &poles, domain, steps[0], &chart);
        let flags = (0..points.len())
            .map(|i| {
                let (a, b) = (points[i].uv, points[(i + 1) % points.len()].uv);
                !(a.1 == b.1 && poles.contains(&a.1))
            })
            .collect();
        push_ring(&mut verts, &mut rings, &mut chord_flags, points, flags);
    }
    let area = |ring: &[u32]| signed_area(ring.iter().map(|&i| verts[i as usize].uv));
    if rings.iter().all(|r| area(r) <= 0.0) {
        // Only holes, or nothing: the rest of a closed surface.
        if !(bounded(0) && bounded(1)) {
            return;
        }
        let whole = border(domain, steps, &chart);
        let flags = vec![false; whole.len()];
        push_ring(&mut verts, &mut rings, &mut chord_flags, whole, flags);
    }
    // Which segments of the rings are edges' chords, by their ends.
    let chords: HashSet<(u32, u32)> = rings
        .iter()
        .zip(&chord_flags)
        .flat_map(|(r, f)| {
            (0..r.len())
                .filter(|&i| f[i])
                .map(move |i| (r[i], r[(i + 1) % r.len()]))
        })
        .collect();
    let mut cells: Vec<V> = Vec::new();
    let mut triangles = Vec::new();
    let lines = |axis: usize| -> Vec<f64> {
        let (lo, hi) = if axis == 0 {
            (domain.lo.0, domain.hi.0)
        } else {
            (domain.lo.1, domain.hi.1)
        };
        (0..=steps[axis])
            .map(|i| {
                if i == steps[axis] {
                    hi
                } else {
                    lo + (hi - lo) * i as f64 / steps[axis] as f64
                }
            })
            .collect()
    };
    let (us, vs) = (lines(0), lines(1));
    for (outer, holes) in nest(&rings, &verts) {
        let ring = bridge(outer, holes, &verts);
        let polygon: Vec<(V, bool)> = (0..ring.len())
            .map(|i| {
                let (a, b) = (ring[i], ring[(i + 1) % ring.len()]);
                (verts[a as usize], chords.contains(&(a, b)))
            })
            .collect();
        for w in us.windows(2) {
            let column = clip(
                &clip(&polygon, 0, w[0], true, &chart),
                0,
                w[1],
                false,
                &chart,
            );
            if column.len() < 3 {
                continue;
            }
            for h in vs.windows(2) {
                let cell = clip(
                    &clip(&column, 1, h[0], true, &chart),
                    1,
                    h[1],
                    false,
                    &chart,
                );
                if cell.len() < 3 {
                    continue;
                }
                let indices = add(&mut cells, cell.into_iter().map(|(v, _)| v).collect());
                ear_clip(&indices, &cells, &mut triangles);
            }
        }
    }
    let verts = cells;
    // Out to the mesh, each vertex with its normal.
    let base = out.points.len() as u32;
    for v in &verts {
        let (su, sv) = chart.partials(v.uv.0, v.uv.1);
        let n = su
            .cross(sv)
            .normalized()
            .ok()
            .map(|n| n * sigma)
            .or_else(|| outward(face, v.p))
            .unwrap_or(Vector3::Z);
        out.points.push(v.p);
        out.normals.push(n);
    }
    for t in triangles.into_iter().flatten() {
        let [a, b, c] = t.map(|i| verts[i as usize].p);
        if (b - a).cross(c - a).length_squared() == 0.0 {
            continue;
        }
        let [a, b, c] = t.map(|i| base + i);
        out.triangles
            .push(if sigma > 0.0 { [a, b, c] } else { [a, c, b] });
    }
}

/// A loop's points from its coedges' polylines, in its direction, each
/// once.
fn loop_points(body: &Body, lp: usize, edges: &[Vec<Point3>]) -> Vec<Point3> {
    let mut points: Vec<Point3> = Vec::new();
    let mut push = |p: Point3| {
        if points.last() != Some(&p) {
            points.push(p);
        }
    };
    for &c in &body.loops()[lp].coedges {
        let coedge = body.coedges()[c.index()];
        let line = &edges[coedge.edge.index()];
        if coedge.reversed {
            line.iter().rev().for_each(|&p| push(p));
        } else {
            line.iter().for_each(|&p| push(p));
        }
    }
    if points.len() > 1 && points.first() == points.last() {
        points.pop();
    }
    points
}

/// `1` when the chart's normal `∂S/∂u × ∂S/∂v` points out of the face, `-1`
/// when in; `None` when it cannot be told.
fn orientation(chart: &Chart, face: &Face, loops: &[Vec<Point3>]) -> Option<f64> {
    let mut probes: Vec<Point3> = loops.iter().flatten().copied().collect();
    if probes.is_empty() {
        let (pu, pv) = chart.periods();
        let u = chart.u_start() + pu.unwrap_or(0.0) / 3.0;
        let v = chart.v_start() + pv.unwrap_or(0.0) / 3.0;
        probes.push(chart.point(u, v));
    }
    for p in probes {
        let (u, v) = chart.uv(p);
        let (su, sv) = chart.partials(u, v);
        let (Ok(n), Some(out)) = (su.cross(sv).normalized(), outward(face, p)) else {
            continue;
        };
        let d = n.dot(out);
        if d.abs() > 1e-6 {
            return Some(d.signum());
        }
    }
    None
}

/// The `v` of the pole `p` lies on, if it lies on one.
fn pole_of(chart: &Chart, poles: &[f64], p: Point3) -> Option<f64> {
    let scale = 1.0 + p.x().abs().max(p.y().abs()).max(p.z().abs());
    poles
        .iter()
        .copied()
        .find(|&v| chart.point(0.0, v).distance_to(p) <= 1e-9 * scale)
}

/// `x` moved by whole periods to lie nearest `near`.
fn nearest(x: f64, near: f64, period: Option<f64>) -> f64 {
    period.map_or(x, |p| x + p * ((near - x) / p).round())
}

/// A loop lifted to `(u, v)`, each point near the one before; through a
/// pole along the pole's line. A loop that goes round a period ends a
/// whole period from where it began: then it is open, its first point
/// repeated at its end, so that cutting it at the seam leaves pieces from
/// side to side. `None` for a loop of fewer than two points off the poles.
fn lift(chart: &Chart, points: &[Point3], poles: &[f64]) -> Option<Path> {
    let (pu, pv) = chart.periods();
    let at_pole: Vec<Option<f64>> = points.iter().map(|&p| pole_of(chart, poles, p)).collect();
    // Begin at a point off the poles.
    let first = at_pole.iter().position(Option::is_none)?;
    let n = points.len();
    let order: Vec<usize> = (0..n).map(|i| (first + i) % n).collect();
    let mut lifted: Vec<V> = Vec::with_capacity(n + 2);
    let mut last: Option<Uv> = None;
    for (k, &i) in order.iter().enumerate() {
        let p = points[i];
        match at_pole[i] {
            None => {
                let (mut u, mut v) = chart.uv(p);
                if let Some((lu, lv)) = last {
                    u = nearest(u, lu, pu);
                    v = nearest(v, lv, pv);
                }
                lifted.push(V { uv: (u, v), p });
                last = Some((u, v));
            }
            Some(pole) => {
                // Along the pole's line, from the meridian it came by to
                // the one it leaves by.
                let before = last.map(|l| l.0)?;
                let next = order[k + 1..]
                    .iter()
                    .chain(order.iter())
                    .find(|&&j| at_pole[j].is_none())
                    .map(|&j| chart.uv(points[j]).0)
                    .map(|u| nearest(u, before, pu))?;
                lifted.push(V {
                    uv: (before, pole),
                    p,
                });
                if next != before {
                    lifted.push(V {
                        uv: (next, pole),
                        p,
                    });
                }
            }
        }
    }
    if lifted.len() < 2 {
        return None;
    }
    // Round once more to the first point: a whole period on, or not.
    let start = lifted[0];
    let (lu, lv) = last?;
    let (u0, v0) = chart.uv(start.p);
    let again = (nearest(u0, lu, pu), nearest(v0, lv, pv));
    let turned = (again.0 - start.uv.0).abs() > 1e-9 || (again.1 - start.uv.1).abs() > 1e-9;
    if turned {
        lifted.push(V {
            uv: again,
            p: start.p,
        });
    }
    Some(Path {
        points: lifted,
        closed: !turned,
        wraps: turned,
    })
}

/// The paths cut where they cross the seams along `axis` (`0` for `u`),
/// every `period` from `start`, each piece brought into the period from
/// `start`. A closed path within one period stays whole.
fn cut(paths: Vec<Path>, axis: usize, start: f64, period: f64) -> Vec<Path> {
    let coord = |uv: Uv| if axis == 0 { uv.0 } else { uv.1 };
    let cell = |x: f64| ((x - start) / period + 1e-9).floor();
    let mut out = Vec::new();
    for path in paths {
        let xs: Vec<f64> = path.points.iter().map(|v| coord(v.uv)).collect();
        let lo = xs.iter().copied().fold(f64::INFINITY, f64::min);
        let hi = xs.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        let m = cell(lo);
        if hi <= start + (m + 1.0) * period + 1e-9 * period {
            out.push(Path {
                points: shifted(&path.points, axis, m * period, start, period),
                closed: path.closed,
                wraps: path.wraps,
            });
            continue;
        }
        // Each segment broken at the seams it crosses, each part given to
        // the period its middle lies in; a part along a seam to the one
        // before it.
        let mut pts = path.points.clone();
        if path.closed {
            pts.push(pts[0]);
        }
        let mut pieces: Vec<(f64, Vec<V>)> = Vec::new();
        for w in pts.windows(2) {
            let (a, b) = (w[0], w[1]);
            let (xa, xb) = (coord(a.uv), coord(b.uv));
            let mut cuts: Vec<f64> = Vec::new();
            let (l, h) = (xa.min(xb), xa.max(xb));
            let mut k = ((l - start) / period).ceil();
            while start + k * period < h {
                let x = start + k * period;
                if x > l {
                    cuts.push((x - xa) / (xb - xa));
                }
                k += 1.0;
            }
            cuts.sort_by(f64::total_cmp);
            let mut from = a;
            let mut ts = cuts.clone();
            ts.push(1.0);
            for t in ts {
                let to = if t >= 1.0 {
                    b
                } else {
                    let uv = (
                        a.uv.0 + (b.uv.0 - a.uv.0) * t,
                        a.uv.1 + (b.uv.1 - a.uv.1) * t,
                    );
                    // Exactly on the seam.
                    let x = start + ((coord(uv) - start) / period).round() * period;
                    let uv = if axis == 0 { (x, uv.1) } else { (uv.0, x) };
                    V {
                        uv,
                        p: a.p.lerp(b.p, t),
                    }
                };
                let middle = (coord(from.uv) + coord(to.uv)) / 2.0;
                let along_seam = (coord(to.uv) - coord(from.uv)).abs() <= 1e-12 * period
                    && (((middle - start) / period).round() * period + start - middle).abs()
                        <= 1e-9 * period;
                let c = match pieces.last() {
                    Some(&(c, _)) if along_seam => c,
                    _ if along_seam => cell(middle),
                    _ => ((middle - start) / period).floor(),
                };
                match pieces.last_mut() {
                    Some((last, pts)) if *last == c => pts.push(to),
                    _ => pieces.push((c, vec![from, to])),
                }
                from = to;
            }
        }
        let mut pieces: Vec<Vec<V>> = pieces
            .into_iter()
            .map(|(c, pts)| shifted(&pts, axis, c * period, start, period))
            .collect();
        // A closed or wrapping path's first and last pieces are one,
        // through its start, unless it starts on a seam.
        if (path.closed || path.wraps) && pieces.len() > 1 {
            let (head, tail) = (
                pieces[0][0].uv,
                pieces[pieces.len() - 1].last().expect("a piece").uv,
            );
            if (head.0 - tail.0).abs() <= 1e-9 * period && (head.1 - tail.1).abs() <= 1e-9 * period
            {
                let first = pieces.remove(0);
                let last = pieces.last_mut().expect("more than one piece");
                last.extend(first.into_iter().skip(1));
            }
        }
        for pts in pieces {
            out.push(Path {
                points: pts,
                closed: false,
                wraps: false,
            });
        }
    }
    out
}

/// `points` moved back by `by` along `axis`, values on the period's ends
/// set exactly on them.
fn shifted(points: &[V], axis: usize, by: f64, start: f64, period: f64) -> Vec<V> {
    points
        .iter()
        .map(|v| {
            let mut x = if axis == 0 { v.uv.0 } else { v.uv.1 } - by;
            for end in [start, start + period] {
                if (x - end).abs() <= 1e-9 * period {
                    x = end;
                }
            }
            V {
                uv: if axis == 0 { (x, v.uv.1) } else { (v.uv.0, x) },
                p: v.p,
            }
        })
        .collect()
}

/// The rectangle the paths lie in: a period where the surface closes;
/// else from the paths' least to their greatest value, or out to the
/// nearest pole beyond.
fn domain_of(
    paths: &[Path],
    periods: [Option<f64>; 2],
    starts: [f64; 2],
    poles: &[f64],
) -> Option<Domain> {
    let mut lo = [f64::INFINITY; 2];
    let mut hi = [f64::NEG_INFINITY; 2];
    for v in paths.iter().flat_map(|p| &p.points) {
        let c = [v.uv.0, v.uv.1];
        for a in 0..2 {
            lo[a] = lo[a].min(c[a]);
            hi[a] = hi[a].max(c[a]);
        }
    }
    for a in 0..2 {
        if let Some(p) = periods[a] {
            lo[a] = starts[a];
            hi[a] = starts[a] + p;
        } else if a == 1 && !poles.is_empty() {
            let below = poles.iter().copied().filter(|&v| v <= lo[1] + 1e-12);
            let above = poles.iter().copied().filter(|&v| v >= hi[1] - 1e-12);
            let (b, t) = (
                below.fold(f64::NAN, f64::max),
                above.fold(f64::NAN, f64::min),
            );
            if paths.is_empty() {
                lo[1] = poles.iter().copied().fold(f64::INFINITY, f64::min);
                hi[1] = poles.iter().copied().fold(f64::NEG_INFINITY, f64::max);
            } else {
                if !b.is_nan() {
                    lo[1] = b;
                }
                if !t.is_nan() {
                    hi[1] = t;
                }
            }
        }
    }
    (lo.iter().chain(&hi).all(|x| x.is_finite()) && lo[0] < hi[0] && lo[1] < hi[1]).then_some(
        Domain {
            lo: (lo[0], lo[1]),
            hi: (hi[0], hi[1]),
        },
    )
}

/// How many steps the rectangle's sides along `axis` are cut into, so
/// that lines along that axis, anywhere across the rectangle, stray at
/// most `chord` from the surface between steps.
fn side_steps(chart: &Chart, axis: usize, d: Domain, chord: f64) -> usize {
    let (a0, a1, b0, b1) = if axis == 0 {
        (d.lo.0, d.hi.0, d.lo.1, d.hi.1)
    } else {
        (d.lo.1, d.hi.1, d.lo.0, d.hi.0)
    };
    let at = |a: f64, b: f64| {
        if axis == 0 {
            chart.point(a, b)
        } else {
            chart.point(b, a)
        }
    };
    let mut n = 1;
    while n < MOST_STEPS {
        let mut worst: f64 = 0.0;
        for j in 0..=4 {
            let b = b0 + (b1 - b0) * j as f64 / 4.0;
            for i in 0..n {
                let x = a0 + (a1 - a0) * i as f64 / n as f64;
                let y = a0 + (a1 - a0) * (i + 1) as f64 / n as f64;
                let (p, q, m) = (at(x, b), at(y, b), at((x + y) / 2.0, b));
                worst = worst.max(m.distance_to(p.midpoint(q)));
            }
        }
        if worst <= chord {
            break;
        }
        n *= 2;
    }
    n
}

/// The vertices on the rectangle's sides: its corners and the steps
/// between, each with its place along the perimeter counterclockwise from
/// the lower left corner.
fn border_nodes(d: Domain, steps: [usize; 2], chart: &Chart) -> Vec<(f64, V)> {
    let (w, h) = (d.hi.0 - d.lo.0, d.hi.1 - d.lo.1);
    let mut nodes = Vec::new();
    let mut node = |t: f64, u: f64, v: f64| {
        nodes.push((
            t,
            V {
                uv: (u, v),
                p: chart.point(u, v),
            },
        ));
    };
    let (nu, nv) = (steps[0], steps[1]);
    for i in 0..nu {
        let s = i as f64 / nu as f64;
        node(s * w, d.lo.0 + s * w, d.lo.1);
    }
    for i in 0..nv {
        let s = i as f64 / nv as f64;
        node(w + s * h, d.hi.0, d.lo.1 + s * h);
    }
    for i in 0..nu {
        let s = i as f64 / nu as f64;
        node(w + h + s * w, d.hi.0 - s * w, d.hi.1);
    }
    for i in 0..nv {
        let s = i as f64 / nv as f64;
        node(2.0 * w + h + s * h, d.lo.0, d.hi.1 - s * h);
    }
    nodes
}

/// The whole rectangle, counterclockwise.
fn border(d: Domain, steps: [usize; 2], chart: &Chart) -> Vec<V> {
    border_nodes(d, steps, chart)
        .into_iter()
        .map(|(_, v)| v)
        .collect()
}

/// Where `uv`, on the rectangle's sides, lies along its perimeter.
fn perimeter_at(d: Domain, (u, v): Uv) -> f64 {
    let (w, h) = (d.hi.0 - d.lo.0, d.hi.1 - d.lo.1);
    let sides = [
        ((v - d.lo.1).abs() / h, u - d.lo.0),
        ((u - d.hi.0).abs() / w, w + (v - d.lo.1)),
        ((v - d.hi.1).abs() / h, w + h + (d.hi.0 - u)),
        ((u - d.lo.0).abs() / w, 2.0 * w + h + (d.hi.1 - v)),
    ];
    sides
        .iter()
        .min_by(|a, b| a.0.total_cmp(&b.0))
        .map_or(0.0, |s| s.1)
}

/// The open pieces joined into closed polygons along the rectangle's
/// sides: from where a piece ends, counterclockwise to where the next one
/// begins, so the face stays on the left.
fn walk(open: &[Path], d: Domain, steps: [usize; 2], chart: &Chart) -> Vec<Vec<(V, bool)>> {
    if open.is_empty() {
        return Vec::new();
    }
    let (w, h) = (d.hi.0 - d.lo.0, d.hi.1 - d.lo.1);
    let around = 2.0 * (w + h);
    let nodes = border_nodes(d, steps, chart);
    let starts: Vec<f64> = open
        .iter()
        .map(|p| perimeter_at(d, p.points[0].uv))
        .collect();
    let mut used = vec![false; open.len()];
    let mut rings = Vec::new();
    for first in 0..open.len() {
        if used[first] {
            continue;
        }
        let mut ring: Vec<(V, bool)> = Vec::new();
        let mut current = first;
        for _ in 0..=open.len() {
            used[current] = true;
            let piece = &open[current].points;
            ring.extend(
                piece
                    .iter()
                    .enumerate()
                    .map(|(i, &v)| (v, i + 1 < piece.len())),
            );
            let end = perimeter_at(d, open[current].points.last().expect("a piece").uv);
            let gap = |t: f64| (t - end).rem_euclid(around);
            let next = (0..open.len())
                .filter(|&j| !used[j] || j == first)
                .min_by(|&a, &b| gap(starts[a]).total_cmp(&gap(starts[b])));
            let Some(next) = next else { break };
            let reach = gap(starts[next]);
            let mut between: Vec<&(f64, V)> = nodes
                .iter()
                .filter(|(t, _)| {
                    let g = gap(*t);
                    g > 1e-12 * around && g < reach - 1e-12 * around
                })
                .collect();
            between.sort_by(|a, b| gap(a.0).total_cmp(&gap(b.0)));
            ring.extend(between.into_iter().map(|(_, v)| (*v, false)));
            if next == first {
                break;
            }
            current = next;
        }
        rings.push(ring);
    }
    rings
}

/// A closed loop's stretches along a pole's line cut at the rectangle's
/// steps in `u`, as the line is on the rectangle's sides.
fn along_poles(points: &[V], poles: &[f64], d: Domain, nu: usize, chart: &Chart) -> Vec<V> {
    let mut out = Vec::with_capacity(points.len());
    for i in 0..points.len() {
        let (a, b) = (points[i], points[(i + 1) % points.len()]);
        out.push(a);
        if a.uv.1 == b.uv.1 && poles.contains(&a.uv.1) {
            let step = (d.hi.0 - d.lo.0) / nu as f64;
            let (lo, hi) = (a.uv.0.min(b.uv.0), a.uv.0.max(b.uv.0));
            let mut us: Vec<f64> = Vec::new();
            let mut k = ((lo - d.lo.0) / step).floor() + 1.0;
            while d.lo.0 + k * step < hi - 1e-12 * step {
                us.push(d.lo.0 + k * step);
                k += 1.0;
            }
            if b.uv.0 < a.uv.0 {
                us.reverse();
            }
            out.extend(us.into_iter().map(|u| V {
                uv: (u, a.uv.1),
                p: chart.point(u, a.uv.1),
            }));
        }
    }
    out
}

/// The ring's vertices added to `verts`, consecutive repeats dropped.
fn add(verts: &mut Vec<V>, ring: Vec<V>) -> Vec<u32> {
    let mut indices: Vec<u32> = Vec::with_capacity(ring.len());
    for v in ring {
        if let Some(&last) = indices.last()
            && verts[last as usize].uv == v.uv
        {
            continue;
        }
        indices.push(verts.len() as u32);
        verts.push(v);
    }
    while indices.len() > 1
        && verts[indices[0] as usize].uv == verts[*indices.last().unwrap() as usize].uv
    {
        indices.pop();
    }
    indices
}

/// The area of a polygon, positive counterclockwise.
fn signed_area(points: impl Iterator<Item = Uv> + Clone) -> f64 {
    let first = points.clone().next();
    let mut sum = 0.0;
    let mut previous: Option<Uv> = None;
    for p in points {
        if let Some(q) = previous {
            sum += q.0 * p.1 - p.0 * q.1;
        }
        previous = Some(p);
    }
    if let (Some(q), Some(p)) = (previous, first) {
        sum += q.0 * p.1 - p.0 * q.1;
    }
    sum / 2.0
}

/// Each outer ring (counterclockwise) with the holes (clockwise) inside
/// it; a hole goes to the smallest ring holding it.
fn nest<'a>(rings: &'a [Vec<u32>], verts: &[V]) -> Vec<Nested<'a>> {
    let area = |r: &[u32]| signed_area(r.iter().map(|&i| verts[i as usize].uv));
    let mut outers: Vec<(Nested<'a>, f64)> = rings
        .iter()
        .filter(|r| r.len() >= 3 && area(r) > 0.0)
        .map(|r| ((r.as_slice(), Vec::new()), area(r)))
        .collect();
    for hole in rings.iter().filter(|r| r.len() >= 3 && area(r) < 0.0) {
        let probe = verts[hole[0] as usize].uv;
        let home = outers
            .iter_mut()
            .filter(|((o, _), _)| inside(probe, o, verts))
            .min_by(|a, b| a.1.total_cmp(&b.1));
        if let Some(((_, holes), _)) = home {
            holes.push(hole);
        }
    }
    outers.into_iter().map(|(nested, _)| nested).collect()
}

/// An outer ring and the holes in it.
type Nested<'a> = (&'a [u32], Vec<&'a [u32]>);

/// Whether `p` lies inside the ring, by the crossings of a ray to `+u`.
fn inside(p: Uv, ring: &[u32], verts: &[V]) -> bool {
    let mut odd = false;
    for i in 0..ring.len() {
        let a = verts[ring[i] as usize].uv;
        let b = verts[ring[(i + 1) % ring.len()] as usize].uv;
        if (a.1 > p.1) != (b.1 > p.1) {
            let x = a.0 + (p.1 - a.1) / (b.1 - a.1) * (b.0 - a.0);
            if x > p.0 {
                odd = !odd;
            }
        }
    }
    odd
}

/// `(b − a) × (c − a)`: positive when `a, b, c` turn counterclockwise.
fn cross(a: Uv, b: Uv, c: Uv) -> f64 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}

/// The outer ring with its holes bridged in, one ring: each hole from its
/// rightmost vertex to a vertex of the ring it can see (Eberly).
fn bridge(outer: &[u32], mut holes: Vec<&[u32]>, verts: &[V]) -> Vec<u32> {
    let uv = |i: u32| verts[i as usize].uv;
    let rightmost = |h: &[u32]| {
        (0..h.len())
            .max_by(|&a, &b| uv(h[a]).0.total_cmp(&uv(h[b]).0))
            .unwrap_or(0)
    };
    holes.sort_by(|a, b| uv(b[rightmost(b)]).0.total_cmp(&uv(a[rightmost(a)]).0));
    let mut ring: Vec<u32> = outer.to_vec();
    for hole in holes {
        let start = rightmost(hole);
        let m = uv(hole[start]);
        // The nearest crossing of the ray from m to +u.
        let mut best: Option<(f64, usize)> = None;
        for i in 0..ring.len() {
            let (a, b) = (uv(ring[i]), uv(ring[(i + 1) % ring.len()]));
            if (a.1 - m.1) * (b.1 - m.1) > 0.0 || a.1 == b.1 {
                continue;
            }
            let x = a.0 + (m.1 - a.1) / (b.1 - a.1) * (b.0 - a.0);
            if x >= m.0 && best.is_none_or(|(bx, _)| x < bx) {
                let j = if a.0 >= b.0 { i } else { (i + 1) % ring.len() };
                best = Some((x, j));
            }
        }
        let Some((x, mut pick)) = best else {
            continue;
        };
        let p = uv(ring[pick]);
        let hit = (x, m.1);
        // A vertex inside the triangle m, hit, p hides p: the one at the
        // least angle from the ray is seen instead.
        let mut angle = f64::INFINITY;
        for (j, &k) in ring.iter().enumerate() {
            let q = uv(k);
            if q == p || q.0 < m.0 {
                continue;
            }
            let (s1, s2, s3) = (cross(m, hit, q), cross(hit, p, q), cross(p, m, q));
            let neg = s1 < 0.0 || s2 < 0.0 || s3 < 0.0;
            let pos = s1 > 0.0 || s2 > 0.0 || s3 > 0.0;
            if neg && pos {
                continue;
            }
            let a = (q.1 - m.1).abs().atan2(q.0 - m.0);
            if a < angle {
                angle = a;
                pick = j;
            }
        }
        // Of a vertex in the ring twice, the place whose corner holds m.
        let target = ring[pick];
        let places: Vec<usize> = (0..ring.len()).filter(|&j| ring[j] == target).collect();
        if places.len() > 1 {
            for &j in &places {
                let (a, b, c) = (
                    uv(ring[(j + ring.len() - 1) % ring.len()]),
                    uv(ring[j]),
                    uv(ring[(j + 1) % ring.len()]),
                );
                let inside = if cross(a, b, c) >= 0.0 {
                    cross(a, b, m) >= 0.0 && cross(b, c, m) >= 0.0
                } else {
                    cross(a, b, m) >= 0.0 || cross(b, c, m) >= 0.0
                };
                if inside {
                    pick = j;
                    break;
                }
            }
        }
        let mut spliced: Vec<u32> = Vec::with_capacity(ring.len() + hole.len() + 2);
        spliced.extend_from_slice(&ring[..=pick]);
        spliced.extend((0..=hole.len()).map(|k| hole[(start + k) % hole.len()]));
        spliced.extend_from_slice(&ring[pick..]);
        ring = spliced;
    }
    ring
}

/// A simple polygon cut into triangles, as indices into `points`; either
/// winding. A cap of a closed outline (ADR 0057 D2). Nothing for fewer than
/// three points.
pub fn triangulate_polygon(points: &[(f64, f64)]) -> Vec<[u32; 3]> {
    let verts: Vec<V> = points
        .iter()
        .map(|&uv| V {
            uv,
            p: Point3::ORIGIN,
        })
        .collect();
    let mut ring: Vec<u32> = (0..points.len() as u32).collect();
    if signed_area(points.iter().copied()) < 0.0 {
        ring.reverse();
    }
    let mut out = Vec::new();
    ear_clip(&ring, &verts, &mut out);
    out.into_iter().flatten().collect()
}

/// The ring cut into triangles, counterclockwise in `(u, v)`, by clipping
/// ears; vertices are looked for through a grid of buckets.
fn ear_clip(ring: &[u32], verts: &[V], out: &mut Vec<Option<[u32; 3]>>) {
    let n = ring.len();
    if n < 3 {
        return;
    }
    let uv = |k: usize| verts[ring[k] as usize].uv;
    let mut prev: Vec<usize> = (0..n).map(|i| (i + n - 1) % n).collect();
    let mut next: Vec<usize> = (0..n).map(|i| (i + 1) % n).collect();
    let mut alive = vec![true; n];
    let grid = Buckets::new((0..n).map(uv).collect());
    let mut left = n;
    let mut i = 0;
    let mut stalled = 0;
    let size = grid.size;
    let eps = 1e-14 * size * size;
    while left > 3 {
        let (a, c) = (prev[i], next[i]);
        let (pa, pb, pc) = (uv(a), uv(i), uv(c));
        let convex = cross(pa, pb, pc) > eps;
        let ear = convex
            && !grid.any_in(pa, pb, pc, |k| {
                alive[k] && k != a && k != i && k != c && {
                    let q = uv(k);
                    q != pa && q != pb && q != pc
                }
            });
        let forced = stalled > left;
        if ear || forced {
            if convex || !forced {
                out.push(Some([ring[a], ring[i], ring[c]]));
            }
            alive[i] = false;
            next[a] = c;
            prev[c] = a;
            left -= 1;
            i = c;
            stalled = 0;
        } else {
            i = next[i];
            stalled += 1;
        }
    }
    let (a, c) = (prev[i], next[i]);
    if cross(uv(a), uv(i), uv(c)) > 0.0 {
        out.push(Some([ring[a], ring[i], ring[c]]));
    }
}

/// A ring's vertices sorted into a grid, to find those in a triangle.
struct Buckets {
    lo: Uv,
    cell: Uv,
    side: usize,
    cells: Vec<Vec<usize>>,
    points: Vec<Uv>,
    /// The ring's extent: its larger side.
    size: f64,
}

impl Buckets {
    fn new(points: Vec<Uv>) -> Self {
        let mut lo = (f64::INFINITY, f64::INFINITY);
        let mut hi = (f64::NEG_INFINITY, f64::NEG_INFINITY);
        for p in &points {
            lo = (lo.0.min(p.0), lo.1.min(p.1));
            hi = (hi.0.max(p.0), hi.1.max(p.1));
        }
        let side = ((points.len() as f64).sqrt().ceil() as usize).clamp(1, 512);
        let cell = (
            ((hi.0 - lo.0) / side as f64).max(f64::MIN_POSITIVE),
            ((hi.1 - lo.1) / side as f64).max(f64::MIN_POSITIVE),
        );
        let mut cells = vec![Vec::new(); side * side];
        let size = (hi.0 - lo.0).max(hi.1 - lo.1);
        let mut grid = Self {
            lo,
            cell,
            side,
            cells: Vec::new(),
            points,
            size,
        };
        for (k, &p) in grid.points.iter().enumerate() {
            let (x, y) = grid.at(p);
            cells[y * side + x].push(k);
        }
        grid.cells = cells;
        grid
    }

    fn at(&self, p: Uv) -> (usize, usize) {
        let f = |x: f64, lo: f64, c: f64| (((x - lo) / c) as usize).min(self.side - 1);
        (
            f(p.0, self.lo.0, self.cell.0),
            f(p.1, self.lo.1, self.cell.1),
        )
    }

    /// Whether a point `keep` accepts lies in triangle `a, b, c`
    /// (counterclockwise), its sides included.
    fn any_in(&self, a: Uv, b: Uv, c: Uv, keep: impl Fn(usize) -> bool) -> bool {
        let lo = (a.0.min(b.0).min(c.0), a.1.min(b.1).min(c.1));
        let hi = (a.0.max(b.0).max(c.0), a.1.max(b.1).max(c.1));
        let (x0, y0) = self.at(lo);
        let (x1, y1) = self.at(hi);
        for y in y0..=y1 {
            for x in x0..=x1 {
                for &k in &self.cells[y * self.side + x] {
                    let q = self.points[k];
                    if q.0 < lo.0 || q.0 > hi.0 || q.1 < lo.1 || q.1 > hi.1 {
                        continue;
                    }
                    if cross(a, b, q) >= 0.0
                        && cross(b, c, q) >= 0.0
                        && cross(c, a, q) >= 0.0
                        && keep(k)
                    {
                        return true;
                    }
                }
            }
        }
        false
    }
}

/// Adds a ring and the chord flags of its segments, its consecutive
/// repeats dropped with their flags.
fn push_ring(
    verts: &mut Vec<V>,
    rings: &mut Vec<Vec<u32>>,
    flags: &mut Vec<Vec<bool>>,
    points: Vec<V>,
    chords: Vec<bool>,
) {
    let mut ring: Vec<u32> = Vec::with_capacity(points.len());
    let mut kept: Vec<bool> = Vec::with_capacity(points.len());
    for (v, chord) in points.into_iter().zip(chords) {
        if let Some(&last) = ring.last()
            && verts[last as usize].uv == v.uv
        {
            *kept.last_mut().expect("kept with ring") = chord;
            continue;
        }
        ring.push(verts.len() as u32);
        kept.push(chord);
        verts.push(v);
    }
    while ring.len() > 1 && verts[ring[0] as usize].uv == verts[ring[ring.len() - 1] as usize].uv {
        ring.pop();
        let last = kept.pop().expect("kept with ring");
        if let Some(k) = kept.last_mut() {
            *k = last;
        }
    }
    rings.push(ring);
    flags.push(kept);
}

/// `polygon` (each vertex with whether the segment from it is an edge's
/// chord) clipped to the side of the line `coordinate[axis] = at` above
/// it (`above`) or below (Sutherland–Hodgman). A point where the line
/// crosses a chord lies on the chord; any other on the surface.
fn clip(polygon: &[(V, bool)], axis: usize, at: f64, above: bool, chart: &Chart) -> Vec<(V, bool)> {
    let coord = |v: &V| if axis == 0 { v.uv.0 } else { v.uv.1 };
    let inside = |v: &V| {
        if above {
            coord(v) >= at
        } else {
            coord(v) <= at
        }
    };
    let n = polygon.len();
    let mut out = Vec::with_capacity(n + 4);
    for i in 0..n {
        let (a, chord) = polygon[i];
        let (b, _) = polygon[(i + 1) % n];
        let (ia, ib) = (inside(&a), inside(&b));
        if ia {
            out.push((a, chord));
        }
        if ia != ib {
            let t = (at - coord(&a)) / (coord(&b) - coord(&a));
            let other = if axis == 0 {
                a.uv.1 + (b.uv.1 - a.uv.1) * t
            } else {
                a.uv.0 + (b.uv.0 - a.uv.0) * t
            };
            let uv = if axis == 0 { (at, other) } else { (other, at) };
            let p = if chord {
                a.p.lerp(b.p, t)
            } else {
                chart.point(uv.0, uv.1)
            };
            // Leaving, the next segment runs along the line.
            out.push((V { uv, p }, chord && ib));
        }
    }
    out
}

#[cfg(test)]
#[path = "mesh_tests.rs"]
mod tests;
