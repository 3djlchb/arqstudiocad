//! Angular dimensions' blocks (ADR 0059 delivery 6a), as AutoCAD writes
//! them: by two lines (`AcDb2LineAngularDimension`) or by a vertex and
//! two points (`AcDb3PointAngularDimension`).
//!
//! The rules come from the blocks AutoCAD stored in public DXF drawings
//! (listed in ADR 0059 D8):
//! - the dimension arc is centred on the vertex, through the arc's
//!   definition point, over the sector that holds that point: for two
//!   lines, between the halves of the lines it lies between; for three
//!   points, from one point's direction to the other's, the way round
//!   that passes through it. Its first end is where the sector starts,
//!   counterclockwise;
//! - each end has an extension line when the arc does not meet what is
//!   measured there: from the line's end nearer the arc (from the vertex
//!   when the line lies behind it, or from the point) an offset (DIMEXO)
//!   away, to past the arc (DIMEXE);
//! - an arrow is a chord of the arc, one arrow size long, its tip where
//!   the arc meets the extension line; the arc runs between the arrows'
//!   tails;
//! - the text is at the arc's middle, along the arc and readable, a gap
//!   and half its height above it (DIMTAD), or centred on the arc, which
//!   is broken round it (DIMTAD 0); kept horizontal by DIMTIH inside and
//!   DIMTOH outside;
//! - the measurement is written in DIMAUNIT's units with DIMADEC's
//!   precision and AutoCAD's degree sign;
//! - the definition points are on Defpoints: for two lines the arc's, the
//!   second line's start, the first line's ends and the second line's
//!   end; for three points the vertex, the point where the arc starts,
//!   the one where it ends and the arc's.

use std::f64::consts::TAU;

use acadrust::entities::{Arc, Dimension, Point};
use acadrust::types::{Color, Vector3};
use acadrust::{EntityType, MText};

use super::{ABOVE, Arrow, Builder, DEFPOINTS, own_angle, perpendicular, readable};
use crate::dimension_text::angle_text;

/// An angular dimension's geometry, in the plan.
pub(super) struct Angular {
    pub(super) vertex: Vector3,
    /// The sector's start, radians; it runs counterclockwise.
    pub(super) start: f64,
    /// The angle measured, radians, in (0, 2π).
    pub(super) sweep: f64,
    /// The arc's radius.
    pub(super) radius: f64,
    /// What is measured at the start and at the end: a line's two ends,
    /// or a point twice.
    pub(super) ends: [[Vector3; 2]; 2],
    /// Which end is the dimension's second point or line: a text that
    /// does not fit goes past it.
    pub(super) second: usize,
    /// Where the user put the text, if they did.
    text_at: Option<Vector3>,
    text_angle: Option<f64>,
    /// The definition points, in AutoCAD's order.
    defpoints: Vec<Vector3>,
}

fn angle_of(v: Vector3) -> f64 {
    v.y.atan2(v.x)
}

/// How far counterclockwise from `a` to `b`, in [0, 2π).
fn ccw(a: f64, b: f64) -> f64 {
    (b - a).rem_euclid(TAU)
}

fn flat(v: Vector3) -> Vector3 {
    Vector3::new(v.x, v.y, 0.0)
}

/// Where the line through `a1` and `a2` meets the one through `b1` and
/// `b2`; `None` for parallel lines or a line of no length.
pub(super) fn meeting(a1: Vector3, a2: Vector3, b1: Vector3, b2: Vector3) -> Option<Vector3> {
    let (da, db) = (flat(a2 - a1), flat(b2 - b1));
    if da.length() <= 1e-12 || db.length() <= 1e-12 {
        return None;
    }
    let (da, db) = (da.normalize(), db.normalize());
    let det = da.x * db.y - da.y * db.x;
    if det.abs() <= 1e-12 {
        return None; // parallel: no vertex
    }
    let w = b1 - a1;
    let t = (w.x * db.y - w.y * db.x) / det;
    Some(Vector3::new(a1.x + da.x * t, a1.y + da.y * t, a1.z))
}

/// Where the arc of angular dimension `dim` passes: its definition point.
pub(super) fn arc_point(dim: &Dimension) -> Option<Vector3> {
    match dim {
        Dimension::Angular3Pt(d) => Some(d.definition_point),
        Dimension::Angular2Ln(d) => Some(d.dimension_arc),
        _ => None,
    }
}

/// Whether `p` lies in the sector angular dimension `dim` measures.
pub(super) fn contains(dim: &Dimension, p: Vector3) -> bool {
    angular(dim).is_some_and(|g| {
        let toward = flat(p - g.vertex);
        toward.length() > 1e-12 && ccw(g.start, angle_of(toward)) <= g.sweep
    })
}

/// Angular dimension `dim` with its measured points moved to `moved`, in
/// the slots of AutoCAD's `AcDbDimAssoc` (ObjectARX's `dbdimassoc.h`): by
/// two lines, the first line's start and end, then the second's; by three
/// points, the first and second points, then the vertex. Its arc keeps its
/// radius and its place across the sector, from where the sector starts;
/// a text the user put moves with the vertex. `None` when the points no
/// longer make an angle.
pub(super) fn followed(dim: &Dimension, moved: [Option<Vector3>; 4]) -> Option<Dimension> {
    let old = angular(dim)?;
    let across = ccw(old.start, angle_of(flat(arc_point(dim)? - old.vertex))) / old.sweep;
    let mut new = dim.clone();
    let set = |p: &mut Vector3, m: Option<Vector3>| {
        if let Some(m) = m {
            *p = Vector3::new(m.x, m.y, p.z);
        }
    };
    let ray = |angle: f64| Vector3::new(angle.cos(), angle.sin(), 0.0);
    let (vertex, start, end) = match &mut new {
        Dimension::Angular3Pt(d) => {
            set(&mut d.first_point, moved[0]);
            set(&mut d.second_point, moved[1]);
            set(&mut d.angle_vertex, moved[2]);
            let v = d.angle_vertex;
            let (from, to) = if old.second == 1 {
                (d.first_point, d.second_point)
            } else {
                (d.second_point, d.first_point)
            };
            if flat(from - v).length() <= 1e-12 || flat(to - v).length() <= 1e-12 {
                return None;
            }
            (v, angle_of(from - v), angle_of(to - v))
        }
        Dimension::Angular2Ln(d) => {
            let was = [
                flat(d.second_point - d.first_point),
                flat(d.definition_point - d.angle_vertex),
            ];
            set(&mut d.first_point, moved[0]);
            set(&mut d.second_point, moved[1]);
            set(&mut d.angle_vertex, moved[2]);
            set(&mut d.definition_point, moved[3]);
            d.base.definition_point = d.definition_point;
            let v = meeting(
                d.first_point,
                d.second_point,
                d.angle_vertex,
                d.definition_point,
            )?;
            let now = [
                flat(d.second_point - d.first_point),
                flat(d.definition_point - d.angle_vertex),
            ];
            // Each end's half of its line, kept: the same way along it.
            let (first, last) = if old.second == 1 { (0, 1) } else { (1, 0) };
            let half = |line: usize, angle: f64| {
                if was[line].dot(&ray(angle)) < 0.0 {
                    now[line] * -1.0
                } else {
                    now[line]
                }
            };
            let from = half(first, old.start);
            let to = half(last, old.start + old.sweep);
            (v, angle_of(from), angle_of(to))
        }
        _ => return None,
    };
    let sweep = ccw(start, end);
    if sweep <= 1e-12 {
        return None;
    }
    let q = vertex + ray(start + across * sweep) * old.radius;
    let shift = vertex - old.vertex;
    match &mut new {
        Dimension::Angular3Pt(d) => {
            d.definition_point = q;
            d.base.definition_point = q;
        }
        Dimension::Angular2Ln(d) => d.dimension_arc = q,
        _ => return None,
    }
    let base = new.base_mut();
    if base.text_user_positioned {
        base.text_middle_point = base.text_middle_point + shift;
    }
    angular(&new)?;
    Some(new)
}

/// `dim` as an angular dimension the generator draws, or `None` for
/// another kind or one whose points make no angle.
pub(super) fn angular(dim: &Dimension) -> Option<Angular> {
    let tiny = |v: Vector3| flat(v).length() <= 1e-12;
    let (vertex, start, sweep, radius, ends, second, defpoints, base) = match dim {
        Dimension::Angular3Pt(d) => {
            let (v, p1, p2, q) = (
                d.angle_vertex,
                d.first_point,
                d.second_point,
                d.definition_point,
            );
            if tiny(p1 - v) || tiny(p2 - v) || tiny(q - v) {
                return None;
            }
            let (a1, a2, aq) = (angle_of(p1 - v), angle_of(p2 - v), angle_of(q - v));
            let (start, sweep, ends, second) = if ccw(a1, aq) <= ccw(a1, a2) {
                (a1, ccw(a1, a2), [[p1, p1], [p2, p2]], 1)
            } else {
                (a2, ccw(a2, a1), [[p2, p2], [p1, p1]], 0)
            };
            let defpoints = vec![v, ends[0][0], ends[1][0], q];
            let r = flat(q - v).length();
            (v, start, sweep, r, ends, second, defpoints, &d.base)
        }
        Dimension::Angular2Ln(d) => {
            let (a1, a2) = (d.first_point, d.second_point);
            let (b1, b2) = (d.angle_vertex, d.definition_point);
            let q = d.dimension_arc;
            let (da, db) = (flat(a2 - a1), flat(b2 - b1));
            if da.length() <= 1e-12 || db.length() <= 1e-12 {
                return None;
            }
            let (da, db) = (da.normalize(), db.normalize());
            let det = da.x * db.y - da.y * db.x;
            let v = meeting(a1, a2, b1, b2)?;
            let toward = flat(q - v);
            if toward.length() <= 1e-12 {
                return None;
            }
            // The halves of the lines the arc's point lies between.
            let alpha = (toward.x * db.y - toward.y * db.x) / det;
            let beta = (da.x * toward.y - da.y * toward.x) / det;
            let ra = if alpha < 0.0 { da * -1.0 } else { da };
            let rb = if beta < 0.0 { db * -1.0 } else { db };
            let a_first = ra.x * rb.y - ra.y * rb.x >= 0.0;
            let (first, last) = if a_first {
                ((ra, [a1, a2]), (rb, [b1, b2]))
            } else {
                ((rb, [b1, b2]), (ra, [a1, a2]))
            };
            let start = angle_of(first.0);
            let sweep = ccw(start, angle_of(last.0));
            (
                v,
                start,
                sweep,
                toward.length(),
                [first.1, last.1],
                usize::from(a_first),
                vec![q, b1, a1, a2, b2],
                &d.base,
            )
        }
        _ => return None,
    };
    let finite = |v: &Vector3| v.x.is_finite() && v.y.is_finite() && v.z.is_finite();
    let ok = defpoints.iter().all(finite)
        && finite(&base.text_middle_point)
        && radius.is_finite()
        && radius > 1e-12
        && sweep.is_finite()
        && sweep > 1e-12;
    ok.then(|| Angular {
        vertex,
        start,
        sweep,
        radius,
        ends,
        second,
        text_at: base.text_user_positioned.then_some(base.text_middle_point),
        text_angle: own_angle(base.text_rotation),
        defpoints,
    })
}

/// What the text needs: its middle, reading direction and size.
struct Text {
    middle: Vector3,
    along: Vector3,
    width: f64,
    height: f64,
}

impl Builder<'_> {
    /// Draws angular dimension `g` (see the module).
    #[allow(clippy::too_many_lines)]
    pub(super) fn build_angular(mut self, g: &Angular) -> Option<()> {
        let s = self.style;
        let k = s.factor();
        let size = |v: f64| if v.is_finite() { v.max(0.0) * k } else { 0.0 };
        let (asz, gap, txt) = (size(s.arrow_size), size(s.gap), size(s.text_height));
        let (exo, exe, dle, tsz) = (
            size(s.ext_offset),
            size(s.ext_extension),
            size(s.line_extension),
            size(s.tick_size),
        );
        let r = g.radius;
        let at =
            |angle: f64, rho: f64| g.vertex + Vector3::new(angle.cos(), angle.sin(), 0.0) * rho;
        let tangent = |angle: f64| Vector3::new(-angle.sin(), angle.cos(), 0.0);
        // The angle a chord `length` long spans on the arc.
        let chord = |length: f64| 2.0 * (length / (2.0 * r)).clamp(-1.0, 1.0).asin();
        let arrows = if tsz > 0.0 {
            [Arrow::Oblique, Arrow::Oblique]
        } else {
            [
                Arrow::of(self.cad, &s.arrows[0]),
                Arrow::of(self.cad, &s.arrows[1]),
            ]
        };
        let arrow_size = if tsz > 0.0 { tsz } else { asz };
        let ticks = arrows.iter().all(Arrow::is_tick);

        let text = angle_text(self.user, g.sweep, s);
        let text_style = self.cad.text_styles.get(&s.text_style);
        let width_factor = text_style.map_or(1.0, |t| t.width_factor);
        let width = text.as_deref().map_or(0.0, |t| {
            crate::text_layout::mtext_width(t, txt, width_factor)
        });
        let centred = s.text_above == 0;
        let inside_sector = |p: Vector3| ccw(g.start, angle_of(flat(p - g.vertex))) <= g.sweep;
        let follows = g.text_at.is_none() || s.text_movement == 0;

        // What fits in the sector, in angles: an arrow takes the chord it
        // is, the text the chord under it. The arrows go in first, as
        // AutoCAD fits an angle (DIMATFIT 3).
        let one = chord(arrow_size);
        let arrows_room = if ticks { 0.0 } else { 2.0 * one };
        let sweep = g.sweep;
        let middle = g.start + sweep / 2.0;
        // A text not along the arc crosses it, so it takes room beside
        // the arrows even above the arc.
        let mut crosses = false;
        let text_room = if text.is_some() {
            // As long along the arc as the text is there, read as it is
            // inside.
            let along = match g.text_angle {
                Some(a) => Vector3::new(a.cos(), a.sin(), 0.0),
                None if s.inside_horizontal => Vector3::new(1.0, 0.0, 0.0),
                None => readable(tangent(middle)),
            };
            let t = tangent(middle);
            crosses = along.dot(&t).abs() < 1.0 - 1e-9;
            let extent = width * along.dot(&t).abs()
                + 2.0 * txt * ABOVE * perpendicular(along).dot(&t).abs();
            chord(extent + 2.0 * gap)
        } else {
            0.0
        };
        let both = if centred || crosses {
            arrows_room + text_room
        } else {
            arrows_room.max(text_room)
        };
        let (arrows_in, text_in) = if let Some(t) = g.text_at {
            // A text the user put inside takes its room there.
            let inside = inside_sector(t);
            let room = if inside { both } else { arrows_room };
            (sweep >= room, inside)
        } else if sweep >= both || (s.text_inside && sweep >= arrows_room) {
            (true, true)
        } else if sweep >= arrows_room {
            (true, s.text_inside)
        } else if sweep >= text_room && !ticks {
            (false, true)
        } else {
            (false, s.text_inside)
        };

        // Extension lines, where the arc does not meet what is measured.
        let tips = [at(g.start, r), at(g.start + g.sweep, r)];
        for (i, &tip) in tips.iter().enumerate() {
            if s.suppress_ext[i] {
                continue;
            }
            let [e1, e2] = g.ends[i];
            let from = if flat(e2 - e1).length() > 1e-12 {
                // How far along the end's ray each end of the line is: the
                // line runs through the vertex, and may lie behind it.
                let ray = flat(tip - g.vertex) * (1.0 / r);
                let (s1, s2) = (flat(e1 - g.vertex).dot(&ray), flat(e2 - g.vertex).dot(&ray));
                let (near, far) = (s1.min(s2), s1.max(s2));
                let slack = 1e-9 * (1.0 + r);
                if near - slack <= r && r <= far + slack {
                    continue; // the arc meets the line
                }
                // From the line's end nearer the arc, or from the vertex
                // for a line behind it, as AutoCAD draws it.
                let s = if r > far { far.max(0.0) } else { near };
                g.vertex + ray * s
            } else {
                e1
            };
            let reach = flat(tip - from);
            let far = reach.length();
            if far <= 1e-12 {
                continue;
            }
            let e = reach * (1.0 / far);
            let mut line = acadrust::entities::Line::from_points(from + e * exo, tip + e * exe);
            self.lines_style(
                &mut line.common,
                s.ext_color,
                s.ext_weight,
                &s.ext_linetypes[i],
            );
            self.out.push(EntityType::Line(line));
        }

        // The text's place: an angle along the arc, then off it.
        let horizontal = if text_in {
            s.inside_horizontal
        } else {
            s.outside_horizontal
        };
        let reading = |angle: f64| match g.text_angle {
            Some(a) => Vector3::new(a.cos(), a.sin(), 0.0),
            None if horizontal => Vector3::new(1.0, 0.0, 0.0),
            None => readable(tangent(angle)),
        };
        let half_along = |angle: f64| {
            let along = reading(angle);
            let t = tangent(angle);
            width / 2.0 * along.dot(&t).abs() + txt * ABOVE * perpendicular(along).dot(&t).abs()
        };
        // A text that does not fit goes past the second end: the arc runs
        // on an arrow's chord past the arrows, then a landing an arrow
        // long leads to it, along the text and away from the arc.
        let past = g.second as f64 * sweep;
        let outward = if g.second == 0 { -1.0 } else { 1.0 };
        let run_on = past + outward * if arrows_in { one } else { 2.0 * one };
        let landing = (text.is_some() && !text_in && g.text_at.is_none()).then(|| {
            let end = g.start + run_on;
            let from = at(end, r);
            let along = reading(g.start + past);
            let away = Vector3::new(end.cos(), end.sin(), 0.0) + tangent(end) * outward;
            let along = if along.dot(&away) < 0.0 {
                along * -1.0
            } else {
                along
            };
            (from, from + along * arrow_size, along)
        });
        let placed = text.as_ref().map(|_| {
            if let Some(user) = g.text_at
                && s.text_movement != 0
            {
                let angle = angle_of(flat(user - g.vertex));
                return Text {
                    middle: user,
                    along: reading(angle),
                    width,
                    height: txt,
                };
            }
            if let Some((_, to, along)) = landing {
                // Beyond the landing, a gap from its end.
                let mut middle = to + along * (gap + width / 2.0);
                if s.text_above != 0 {
                    middle = middle + perpendicular(along) * (gap + txt / 2.0);
                }
                return Text {
                    middle,
                    along,
                    width,
                    height: txt,
                };
            }
            let angle = if let Some(user) = g.text_at {
                angle_of(flat(user - g.vertex))
            } else {
                match s.justification {
                    1 => g.start + (arrow_size + gap + half_along(g.start)) / r,
                    2 => {
                        let end = g.start + g.sweep;
                        end - (arrow_size + gap + half_along(end)) / r
                    }
                    _ => g.start + g.sweep / 2.0,
                }
            };
            let along = reading(angle);
            let mut middle = at(angle, r);
            if s.text_above != 0 {
                let up = perpendicular(readable(tangent(angle)));
                // Half its height clear of the arc, as AutoCAD's.
                let clear = width / 2.0 * along.dot(&up).abs()
                    + txt / 2.0 * perpendicular(along).dot(&up).abs();
                middle = middle + up * (gap + clear);
            }
            Text {
                middle,
                along,
                width,
                height: txt,
            }
        });

        // The arc, in angles from the start, and a moved text's leader.
        let inset = |i: usize| chord(arrows[i].inset() * arrow_size);
        let outer = 2.0 * one;
        let mut pieces: Vec<(f64, f64)> = Vec::new();
        if ticks {
            pieces.push((-dle / r, g.sweep + dle / r));
        } else if arrows_in {
            pieces.push((inset(0), g.sweep - inset(1)));
        } else {
            pieces.push((-outer, -inset(0)));
            pieces.push((g.sweep + inset(1), g.sweep + outer));
            if s.line_inside {
                pieces.push((0.0, g.sweep));
            }
        }
        let mut leader = None;
        if let Some(t) = &placed {
            let toward = flat(t.middle - g.vertex);
            // Where the text is round the arc, from the start; one past
            // the end is counted on from it, one before the start back.
            let mut angle = ccw(g.start, angle_of(toward));
            if angle > g.sweep && angle - g.sweep > TAU - angle {
                angle -= TAU;
            }
            let tg = tangent(g.start + angle);
            let half = t.width / 2.0 * t.along.dot(&tg).abs()
                + t.height * ABOVE * perpendicular(t.along).dot(&tg).abs();
            let n = perpendicular(tg);
            let across = t.width / 2.0 * t.along.dot(&n).abs()
                + t.height * ABOVE * perpendicular(t.along).dot(&n).abs();
            let off = (toward.length() - r).abs();
            let on_arc = off <= across + gap + 1e-9 * (1.0 + r);
            let (half, gap_angle) = (half / r, gap / r);
            if g.text_at.is_some() && !text_in && !centred && follows {
                // A text the user put outside (DIMANGULAR's Quadrant): the
                // arc runs on to it, a gap past its far end, as a linear
                // dimension's line does.
                let reach = angle + half + gap_angle;
                let back = angle - half - gap_angle;
                if angle > sweep {
                    match pieces.iter_mut().find(|p| !arrows_in && p.0 >= sweep) {
                        Some(p) => p.1 = p.1.max(reach),
                        None => pieces.push((sweep, reach)),
                    }
                } else if angle < 0.0 {
                    match pieces.iter_mut().find(|p| !arrows_in && p.1 <= 0.0) {
                        Some(p) => p.0 = p.0.min(back),
                        None => pieces.push((back, 0.0)),
                    }
                }
            }
            if landing.is_some() && arrows_in {
                pieces.push((past.min(run_on), past.max(run_on)));
            }
            if centred && on_arc && landing.is_none() {
                pieces = super::cut(&pieces, angle - half - gap_angle, angle + half + gap_angle);
            }
            if s.text_movement == 1 && !follows && !on_arc {
                let from = at(g.start + g.sweep / 2.0, r);
                let reach = t.along * (t.width / 2.0 + gap);
                let (a, b) = (t.middle - reach, t.middle + reach);
                leader = Some((
                    from,
                    if (a - from).length() <= (b - from).length() {
                        a
                    } else {
                        b
                    },
                ));
            }
        }
        if s.suppress_line[0] {
            pieces = super::cut(&pieces, f64::NEG_INFINITY, g.sweep / 2.0);
        }
        if s.suppress_line[1] {
            pieces = super::cut(&pieces, g.sweep / 2.0, f64::INFINITY);
        }
        for (a, b) in pieces {
            if b - a <= 1e-12 {
                continue;
            }
            let mut arc = Arc::new();
            arc.center = g.vertex;
            arc.radius = r;
            arc.start_angle = (g.start + a).rem_euclid(TAU);
            arc.end_angle = (g.start + b).rem_euclid(TAU);
            self.lines_style(
                &mut arc.common,
                s.line_color,
                s.line_weight,
                &s.line_linetype,
            );
            self.out.push(EntityType::Arc(arc));
        }
        if let Some((from, to)) = leader {
            self.line(from, to);
        }
        if let Some((from, to, _)) = landing {
            self.line(from, to);
        }

        // Arrowheads: chords from the tail to the tip, inside the sector
        // or, outside, pointing in.
        for (i, arrow) in arrows.iter().enumerate() {
            if s.suppress_line[i] {
                continue;
            }
            let end = if i == 0 { g.start } else { g.start + g.sweep };
            let inward = if i == 0 { 1.0 } else { -1.0 };
            let points = if arrow.is_tick() {
                tangent(end) * -inward
            } else {
                let toward = if arrows_in { inward } else { -inward };
                let tail = at(end + toward * chord(arrow_size), r);
                let d = tips[i] - tail;
                if d.length() <= 1e-12 {
                    continue;
                }
                d.normalize()
            };
            self.arrow(arrow, tips[i], points, points, arrow_size);
        }

        // Text.
        if let (Some(value), Some(t)) = (text, placed) {
            let mut m = MText::new();
            m.value = value;
            m.insertion_point = t.middle;
            m.height = txt;
            m.rotation = t.along.y.atan2(t.along.x).rem_euclid(TAU);
            m.dwg_x_direction = None;
            m.style = text_style.map_or_else(|| s.text_style.clone(), |t| t.name.clone());
            m.attachment_point = acadrust::entities::AttachmentPoint::MiddleCenter;
            m.rectangle_width = 0.0;
            self.common(&mut m.common, s.text_color, -2);
            self.out.push(EntityType::MText(Box::new(m)));
        }

        // Definition points.
        let layer = self
            .cad
            .layers
            .iter()
            .find(|l| l.name.eq_ignore_ascii_case(DEFPOINTS))
            .map_or_else(|| DEFPOINTS.to_owned(), |l| l.name.clone());
        for &location in &g.defpoints {
            let mut point = Point::new();
            point.location = location;
            point.common.layer = layer.clone();
            point.common.color = Color::ByBlock;
            self.out.push(EntityType::Point(point));
        }
        Some(())
    }
}
