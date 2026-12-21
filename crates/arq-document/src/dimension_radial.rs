//! The generator's radius and diameter dimensions (ADR 0059 D1, delivery
//! 5a): what AutoCAD stores in their `*Dn` blocks, made from the circle's
//! center, the point the arrow is on and the text's place.
//!
//! As AutoCAD's own blocks draw them (public AutoCAD DXF samples in the
//! Standard, ISO-25 and JIS styles):
//! - the text is outside when it lies outside the circle. The arrow is then
//!   outside too, pointing in at the circle, unless a diameter's line runs
//!   inside (DIMTOFL), where both its arrows are inside, pointing out;
//! - a horizontal text (DIMTIH inside, DIMTOH outside) has a landing: one
//!   arrow size beside a text centered on it (DIMTAD 0), or the length of
//!   the text above it, and a leader from the landing to the arrow;
//! - an aligned text sits along the line from the center, above it with
//!   DIMTAD, the line running a gap past its end;
//! - DIMTOFL also draws a radius's line from the center when its text is
//!   outside; with it, no center mark. Otherwise a text outside brings
//!   DIMCEN's center mark, with center lines when it is negative;
//! - the text is "R" or "∅" before the measurement, where `<>` stands for
//!   it in a user text.

use acadrust::entities::{Dimension, Line, Point};
use acadrust::types::{Color, Vector3};
use acadrust::{EntityType, MText};

use super::{ABOVE, Arrow, Builder, DEFPOINTS, own_angle, perpendicular, readable};
use crate::dimension_text::measurement_text;

/// A radius or diameter dimension, in the XY plane.
pub(super) struct Radial {
    pub(super) center: Vector3,
    /// The point on the circle the arrow is on (a diameter's first).
    pub(super) tip: Vector3,
    /// A diameter's other point on the circle.
    pub(super) far: Option<Vector3>,
    /// The measurement, before DIMLFAC.
    pub(super) measured: f64,
    /// Where the text was put.
    pub(super) text_at: Vector3,
    /// The text's own angle, if any.
    pub(super) text_angle: Option<f64>,
}

/// `dim` as a radius or diameter dimension, or `None` for another kind or
/// one whose points do not make a circle.
pub(super) fn radial(dim: &Dimension) -> Option<Radial> {
    let (center, tip, far, base) = match dim {
        Dimension::Radius(r) => (r.angle_vertex, r.definition_point, None, &r.base),
        Dimension::Diameter(d) => (
            d.center(),
            d.angle_vertex,
            Some(d.definition_point),
            &d.base,
        ),
        _ => return None,
    };
    let finite = |v: &Vector3| v.x.is_finite() && v.y.is_finite() && v.z.is_finite();
    let points = [center, tip, far.unwrap_or(center), base.text_middle_point];
    let radius = (tip - center).length();
    (points.iter().all(finite) && radius.is_finite() && radius > 1e-12).then(|| Radial {
        center,
        tip,
        far,
        measured: match far {
            Some(far) => (tip - far).length(),
            None => radius,
        },
        text_at: Vector3::new(base.text_middle_point.x, base.text_middle_point.y, tip.z),
        text_angle: own_angle(base.text_rotation),
    })
}

/// A radial dimension's text: AutoCAD's "R" or "∅" before the measurement,
/// where `<>` stands for it in a user text; `None` for a single space.
fn radial_text(
    user: Option<&str>,
    value: f64,
    s: &crate::dimension_style::DimensionStyle,
    diameter: bool,
) -> Option<String> {
    let prefix = if diameter { "\u{2205}" } else { "R" };
    let measured = || format!("{prefix}{}", measurement_text(value, s));
    match user {
        None | Some("") => Some(measured()),
        Some(" ") => None,
        Some(text) if text.contains("<>") => Some(text.replace("<>", &measured())),
        Some(text) => Some(text.to_owned()),
    }
}

impl Builder<'_> {
    /// Draws radial dimension `r`.
    pub(super) fn build_radial(mut self, r: &Radial) -> Option<()> {
        let s = self.style;
        let k = s.factor();
        let size = |v: f64| if v.is_finite() { v.max(0.0) * k } else { 0.0 };
        let (asz, gap, txt, tsz) = (
            size(s.arrow_size),
            size(s.gap),
            size(s.text_height),
            size(s.tick_size),
        );
        let (arrow, arrow_size) = if tsz > 0.0 {
            (Arrow::Oblique, tsz)
        } else {
            (Arrow::of(self.cad, &s.arrows[0]), asz)
        };
        let inset = arrow.inset() * arrow_size;
        let radius = (r.tip - r.center).length();
        let u = (r.tip - r.center) * (1.0 / radius);
        let diameter = r.far.is_some();
        let factor = if s.length_factor.is_finite() {
            s.length_factor
        } else {
            1.0
        };
        let text = radial_text(self.user, r.measured * factor, s, diameter);
        let text_style = self.cad.text_styles.get(&s.text_style);
        let width_factor = text_style.map_or(1.0, |t| t.width_factor);
        let width = text.as_deref().map_or(0.0, |t| {
            crate::text_layout::mtext_width(t, txt, width_factor)
        });
        let t = r.text_at;
        let flat = |v: Vector3| Vector3::new(v.x, v.y, 0.0);
        let outside = flat(t - r.center).length() > radius;
        let horizontal = r.text_angle.is_none()
            && if outside {
                s.outside_horizontal
            } else {
                s.inside_horizontal
            };
        let centred = s.text_above == 0;
        // DIMTOFL: the line inside the circle, a text outside.
        let through = outside && s.line_inside;
        // A diameter's line through the circle has its arrows inside.
        let both = through && diameter;
        // How far past the arrow's point, outward, the text is: an arrow
        // outside points in at a text beyond it; one inside points out, at
        // a text inside or past the center.
        let a = (t - r.tip).dot(&u);
        let arrow_out = a > 0.0 && !both;
        let tail = if arrow_out {
            r.tip + u * inset
        } else {
            r.tip - u * inset
        };

        // The line inside the circle.
        if let (true, Some(far)) = (both, r.far) {
            self.line(far + u * inset, r.tip - u * inset);
        } else if through {
            self.line(r.center, r.tip);
        }

        // The text's place, its landing or line, and the leader.
        let half = width / 2.0;
        let (middle, along) = if horizontal {
            let x = Vector3::new(1.0, 0.0, 0.0);
            // Toward the arrow.
            let side = if r.tip.x < t.x { -1.0 } else { 1.0 };
            let near = t + x * (side * (half + gap));
            let middle = if centred {
                t
            } else {
                t + perpendicular(x) * (gap + txt * ABOVE)
            };
            let end = if centred {
                // One arrow size beside the text.
                let end = near + x * (side * arrow_size);
                self.line(near, end);
                end
            } else {
                // Under the text, a gap past it on the leader's side.
                self.line(t - x * (side * half), near);
                near
            };
            self.line(end, if both { r.tip } else { tail });
            (middle, x)
        } else {
            let line = readable(u);
            let along = match r.text_angle {
                Some(a) => Vector3::new(a.cos(), a.sin(), 0.0),
                None => line,
            };
            let up = perpendicular(line);
            let clear =
                half * along.dot(&up).abs() + txt * ABOVE * perpendicular(along).dot(&up).abs();
            let on = r.tip + u * a;
            let middle = if centred { on } else { on + up * (gap + clear) };
            let reach =
                half * along.dot(&u).abs() + txt * ABOVE * perpendicular(along).dot(&u).abs();
            let from = if both { r.tip } else { tail };
            // The line runs under a text above it to its far end, a gap
            // past it, or stops a gap before a centred one.
            let away = if a >= 0.0 { 1.0 } else { -1.0 };
            let to = if centred {
                a - away * (reach + gap)
            } else {
                a + away * (reach + gap)
            };
            let end = r.tip + u * to;
            if (end - from).length() > 1e-12 {
                if a >= 0.0 {
                    self.line(from, end);
                } else {
                    self.line(end, from);
                }
            }
            (middle, along)
        };

        // Arrowheads.
        if both {
            self.arrow(&arrow, r.tip, u, u, arrow_size);
            if let Some(far) = r.far {
                self.arrow(&arrow, far, u * -1.0, u, arrow_size);
            }
        } else {
            let points = if arrow_out && !arrow.is_tick() {
                u * -1.0
            } else {
                u
            };
            self.arrow(&arrow, r.tip, points, u, arrow_size);
        }

        // Text.
        if let Some(value) = text {
            let mut m = MText::new();
            m.value = value;
            m.insertion_point = middle;
            m.height = txt;
            m.rotation = along.y.atan2(along.x).rem_euclid(std::f64::consts::TAU);
            m.dwg_x_direction = None;
            m.style = text_style.map_or_else(|| s.text_style.clone(), |t| t.name.clone());
            m.attachment_point = acadrust::entities::AttachmentPoint::MiddleCenter;
            m.rectangle_width = 0.0;
            self.common(&mut m.common, s.text_color, -2);
            self.out.push(EntityType::MText(Box::new(m)));
        }

        // The center mark, with the line outside.
        if outside && !s.line_inside {
            for line in center_mark(r.center, radius, s.center_mark * k) {
                let mut line = line;
                self.lines_style(
                    &mut line.common,
                    s.line_color,
                    s.line_weight,
                    &s.line_linetype,
                );
                self.out.push(EntityType::Line(line));
            }
        }

        // Definition points: the arrow's, then the center or the far point.
        let layer = self
            .cad
            .layers
            .iter()
            .find(|l| l.name.eq_ignore_ascii_case(DEFPOINTS))
            .map_or_else(|| DEFPOINTS.to_owned(), |l| l.name.clone());
        for at in [r.tip, r.far.unwrap_or(r.center)] {
            let mut point = Point::new();
            point.location = at;
            point.common.layer = layer.clone();
            point.common.color = Color::ByBlock;
            self.out.push(EntityType::Point(point));
        }
        Some(())
    }
}

/// DIMCEN's center mark at `center` of a circle of `radius`: a cross
/// `size` from the center each way, and, when `size` is negative, center
/// lines from a gap of that size past the cross to that far past the
/// circle (backwards on a small circle, as AutoCAD draws them). Nothing
/// for zero.
pub(crate) fn center_mark(center: Vector3, radius: f64, size: f64) -> Vec<Line> {
    let mark = size.abs();
    if !(mark.is_finite() && mark > 0.0) {
        return Vec::new();
    }
    let x = Vector3::new(1.0, 0.0, 0.0);
    let y = Vector3::new(0.0, 1.0, 0.0);
    let mut lines = vec![
        Line::from_points(center - x * mark, center + x * mark),
        Line::from_points(center - y * mark, center + y * mark),
    ];
    if size < 0.0 {
        for d in [x * -1.0, x, y * -1.0, y] {
            lines.push(Line::from_points(
                center + d * (2.0 * mark),
                center + d * (radius + mark),
            ));
        }
    }
    lines
}
