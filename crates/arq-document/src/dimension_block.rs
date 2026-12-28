//! Our own generator of a dimension's block (ADR 0059 D2): what AutoCAD
//! stores in a dimension's anonymous `*Dn` block, made from the
//! dimension's definition points and its style, in world coordinates and
//! in AutoCAD's order: the extension lines, the dimension line, the
//! arrowheads, the text and the definition points on layer Defpoints.
//!
//! It is a pure function of the drawing as it is: the same dimension and
//! style always give the same entities. It makes linear and aligned
//! dimensions (ADR 0059 D1), radius and diameter ones
//! (`dimension_radial.rs`) and angular ones (`dimension_angular.rs`); for
//! any other kind, a dimension out of the XY plane, an oblique one, or one
//! whose style asks for what it does not draw yet (tolerances, alternate
//! units), it gives nothing, and the dimension keeps what it had.
//!
//! The measures follow AutoCAD's own blocks (LibreDWG's `example_2000.dwg`
//! samples, ISO-25): the extension lines start DIMEXO from the measured
//! point and pass DIMEXE beyond the dimension line; a closed filled arrow
//! is a SOLID DIMASZ long and DIMASZ/3 wide, the dimension line running
//! between the arrows; a text above the line has its middle DIMGAP plus
//! 7/12 of its height from it.

use acadrust::entities::{Dimension, Insert, Line, LwPolyline, LwVertex, Point, Solid};
use acadrust::objects::ObjectType;
use acadrust::types::{Color, LineWeight, Vector2, Vector3};
use acadrust::{CadDocument, EntityType, MText};

use crate::dimension_arrows::colored_arrow;
use crate::dimension_style::{DimensionStyle, overrides};
use crate::dimension_text::dimension_text;
use crate::translate::color_to_codec;

#[path = "dimension_radial.rs"]
mod radial;

#[path = "dimension_angular.rs"]
mod angular;

/// Half an arrow's width, in arrow sizes: AutoCAD's closed filled arrow
/// is three times as long as it is wide.
const HALF_WIDTH: f64 = 1.0 / 6.0;
/// Where a text above its dimension line has its middle, past DIMGAP, in
/// text heights.
const ABOVE: f64 = 7.0 / 12.0;
/// The layer AutoCAD puts a dimension's definition points on.
pub(crate) const DEFPOINTS: &str = "Defpoints";

/// What a dimension's ends are drawn with.
#[derive(Clone, Debug, PartialEq)]
enum Arrow {
    ClosedFilled,
    /// Its outline, the dimension line running through it.
    Closed,
    ClosedBlank,
    Open,
    Oblique,
    ArchTick,
    /// As wide as an arrow is long.
    Dot,
    SmallDot,
    None,
    /// A block of the drawing, inserted at the end.
    Block(String),
    /// One in a color of its own ([`crate::dimension_arrows`]).
    Colored(Box<Arrow>, Color),
}

impl Arrow {
    /// The arrow at a `style`'s end `i`, by its block's name. A named block the drawing has
    /// is inserted, as AutoCAD inserts it; AutoCAD's own arrows, when the
    /// drawing lacks their block, are drawn as AutoCAD defines them.
    fn of(cad: &CadDocument, style: &DimensionStyle, i: usize) -> Self {
        let name = &style.arrows[i];
        if let Some(ink) = style.arrow_ink {
            return Self::Colored(Box::new(Self::named(cad, name)), ink);
        }
        match colored_arrow(cad, name) {
            Some((arrow, color)) => Self::Colored(
                Box::new(Self::builtin(arrow).unwrap_or(Self::ClosedFilled)),
                color_to_codec(color),
            ),
            None => Self::named(cad, name),
        }
    }

    fn named(cad: &CadDocument, name: &str) -> Self {
        if name.is_empty() {
            return Self::ClosedFilled;
        }
        if cad.block_records.get(name).is_some() {
            return Self::Block(name.to_owned());
        }
        Self::builtin(name).unwrap_or(Self::ClosedFilled)
    }

    /// One of AutoCAD's own arrows, by its block's name.
    fn builtin(name: &str) -> Option<Self> {
        Some(match name.to_ascii_uppercase().as_str() {
            "_CLOSED" => Self::Closed,
            "_CLOSEDBLANK" => Self::ClosedBlank,
            "_OPEN" | "_OPEN90" | "_OPEN30" => Self::Open,
            "_OBLIQUE" => Self::Oblique,
            "_ARCHTICK" => Self::ArchTick,
            "_DOT" => Self::Dot,
            "_DOTSMALL" | "_DOTBLANK" => Self::SmallDot,
            "_NONE" => Self::None,
            _ => return None,
        })
    }

    /// A tick, which the dimension line runs through and which never goes
    /// outside the extension lines. An AutoCAD arrow's block is what its
    /// name says.
    fn is_tick(&self) -> bool {
        match self {
            Self::Oblique | Self::ArchTick => true,
            Self::Block(name) => Self::builtin(name).is_some_and(|a| a.is_tick()),
            Self::Colored(arrow, _) => arrow.is_tick(),
            _ => false,
        }
    }

    /// How far from the end the dimension line stops, in arrow sizes.
    fn inset(&self) -> f64 {
        match self {
            Self::ClosedFilled | Self::ClosedBlank => 1.0,
            Self::Block(name) => Self::builtin(name).map_or(0.0, |a| a.inset()),
            Self::Colored(arrow, _) => arrow.inset(),
            _ => 0.0,
        }
    }
}

/// The geometry of a linear or aligned dimension, in its plane.
struct Frame {
    /// The measured points.
    p: [Vector3; 2],
    /// Where the extension lines meet the dimension line.
    d: [Vector3; 2],
    /// The definition point on the dimension line, as stored.
    definition: Vector3,
    /// The measurement, before DIMLFAC.
    measured: f64,
    /// Text placed where the user put it.
    text_at: Option<Vector3>,
    /// The text's own angle (DIMLINEAR's Angle option), if any.
    text_angle: Option<f64>,
}

impl Frame {
    /// No linear frame: what a builder drawing something else is given.
    const NONE: Self = Self {
        p: [Vector3::new(0.0, 0.0, 0.0); 2],
        d: [Vector3::new(-1.0, 0.0, 0.0), Vector3::new(0.0, 0.0, 0.0)],
        definition: Vector3::new(0.0, 0.0, 0.0),
        measured: 1.0,
        text_at: None,
        text_angle: None,
    };
}

/// Whether `dim` is one of AutoCAD's dimensional constraints, a dimension
/// the associative network drives (2D constraints, milestone 04.1): drawn
/// as the codec decomposes it until constraints are made (the
/// maintainer's choice, 2026-12-14).
pub(crate) fn is_constraint(cad: &CadDocument, entity: &EntityType) -> bool {
    entity.as_entity().common().reactors.iter().any(|h| {
        matches!(cad.objects.get(h), Some(ObjectType::Associative(a))
            if a.dxf_name.eq_ignore_ascii_case("ACDBASSOCDEPENDENCY"))
    })
}

/// What goes between the extension lines, the arrows and the text, when
/// `room` holds `both` together, `arrows` alone or `text` alone, as
/// DIMATFIT `fit` says (ADR 0059 delivery 8b): 0 moves both out, 1 the
/// arrows first, 2 the text first, 3 whichever fits best, the arrows or
/// the text first as `arrows_first` (AutoCAD fits an angle's arrows
/// first, a length's text). DIMTIX (`text_inside`) keeps the text in, and
/// ticks (`ticks`) are never moved out for it.
#[allow(clippy::too_many_arguments)]
pub(crate) fn fitted(
    fit: i16,
    room: f64,
    both: f64,
    arrows: f64,
    text: f64,
    text_inside: bool,
    ticks: bool,
    arrows_first: bool,
) -> (bool, bool) {
    let arrows_fit = room >= arrows;
    let text_fits = room >= text && !ticks;
    if room >= both || (text_inside && arrows_fit) {
        return (true, true);
    }
    let arrows_only = (true, text_inside);
    let text_only = (false, true);
    let neither = (false, text_inside);
    match fit {
        0 => neither,
        1 if text_fits => text_only,
        2 if arrows_fit => arrows_only,
        1 | 2 => neither,
        _ if arrows_first && arrows_fit => arrows_only,
        _ if text_fits => text_only,
        _ if arrows_fit => arrows_only,
        _ => neither,
    }
}

/// The entities of `dim`'s block, on `layer`, or `None` when the
/// generator does not make this dimension.
pub(crate) fn generate(cad: &CadDocument, dim: &Dimension, layer: &str) -> Option<Vec<EntityType>> {
    let base = dim.base();
    // Annotative dimensions scale with the annotation scale (milestone
    // 04.14): not made yet.
    if !in_plan(dim)
        || base
            .common
            .extended_data
            .get_record("AcadAnnotative")
            .is_some()
    {
        return None;
    }
    let style =
        DimensionStyle::resolve(cad, &base.style_name, overrides(&base.common.extended_data));
    generate_with(cad, dim, layer, &style)
}

/// What annotative `dim` draws at a scale, `size` units of the drawing for
/// one of the paper (ADR 0073 D6): with its style's sizes on the paper.
pub(crate) fn generate_at(
    cad: &CadDocument,
    dim: &Dimension,
    layer: &str,
    size: f64,
) -> Option<Vec<EntityType>> {
    if !in_plan(dim) {
        return None;
    }
    let base = dim.base();
    let own = overrides(&base.common.extended_data);
    let mut style = DimensionStyle::resolve(cad, &base.style_name, own);
    style.scale = size;
    generate_with(cad, dim, layer, &style)
}

/// Whether `dim` is seen from above.
fn in_plan(dim: &Dimension) -> bool {
    let n = dim.base().normal;
    n.x.abs() <= 1e-9 && n.y.abs() <= 1e-9 && n.z > 0.0
}

/// [`generate`] with `style` instead of the one `dim` names: a style's
/// preview with values not set yet (ADR 0059 delivery 8b).
pub(crate) fn generate_with(
    cad: &CadDocument,
    dim: &Dimension,
    layer: &str,
    style: &DimensionStyle,
) -> Option<Vec<EntityType>> {
    let base = dim.base();
    if style.unsupported {
        return None;
    }
    let mut out = Vec::new();
    if let Some(r) = radial::radial(dim) {
        Builder {
            cad,
            style,
            layer,
            frame: &Frame::NONE,
            user: base.text_override(),
            out: &mut out,
        }
        .build_radial(&r)?;
        return Some(out);
    }
    if let Some(a) = angular::angular(dim) {
        Builder {
            cad,
            style,
            layer,
            frame: &Frame::NONE,
            user: base.text_override(),
            out: &mut out,
        }
        .build_angular(&a)?;
        return Some(out);
    }
    let frame = frame(dim)?;
    Builder {
        cad,
        style,
        layer,
        frame: &frame,
        user: base.text_override(),
        out: &mut out,
    }
    .build()?;
    Some(out)
}

/// DIMCENTER's mark of a circle at `center` of `radius`, as the current
/// dimension style's DIMCEN draws it: its lines' ends; none for zero.
pub(crate) fn center_mark(cad: &CadDocument, center: Vector3, radius: f64) -> Vec<[Vector3; 2]> {
    let name = &cad.header.current_dimstyle_name;
    let name = if name.is_empty() { "Standard" } else { name };
    let style = DimensionStyle::resolve(cad, name, &[]);
    radial::center_mark(center, radius, style.center_mark * style.factor())
        .into_iter()
        .map(|l| [l.start, l.end])
        .collect()
}

/// A radius's or diameter's points: what its associativity follows.
pub(crate) struct RadialPoints {
    pub(crate) center: Vector3,
    /// Where its arrow is on the circle (a diameter's, by its text).
    pub(crate) tip: Vector3,
    pub(crate) radius: f64,
}

/// `dim`'s points when it is a radius or diameter that makes a circle.
pub(crate) fn radial_of(dim: &Dimension) -> Option<RadialPoints> {
    radial::radial(dim).map(|r| RadialPoints {
        center: r.center,
        tip: r.tip,
        radius: (r.tip - r.center).length(),
    })
}

/// The angle an angular dimension the generator draws measures, radians:
/// what its file stores (DXF 42).
pub(crate) fn angular_sweep(dim: &Dimension) -> Option<f64> {
    angular::angular(dim).map(|a| a.sweep)
}

/// Where the line through `a1` and `a2` meets the one through `b1` and
/// `b2`, in the plan; `None` for parallel lines.
pub(crate) fn lines_meet(a1: Vector3, a2: Vector3, b1: Vector3, b2: Vector3) -> Option<Vector3> {
    angular::meeting(a1, a2, b1, b2)
}

/// Angular dimension `dim`'s vertex and the point its arc passes
/// through, or `None` when its points make no angle.
pub(crate) fn angular_arc(dim: &Dimension) -> Option<(Vector3, Vector3)> {
    let g = angular::angular(dim)?;
    Some((g.vertex, angular::arc_point(dim)?))
}

/// An angular dimension's sides, for DIMBASELINE and DIMCONTINUE (ADR
/// 0059 delivery 7b).
pub(crate) struct AngularSides {
    pub(crate) vertex: Vector3,
    /// The sector's start, radians; it runs counterclockwise.
    pub(crate) start: f64,
    /// The angle measured, radians.
    pub(crate) sweep: f64,
    /// The arc's radius.
    pub(crate) radius: f64,
    /// What is measured at the sector's start and at its end: a line's
    /// two ends, or a point twice.
    pub(crate) ends: [[Vector3; 2]; 2],
    /// Which end is the dimension's second point or line.
    pub(crate) second: usize,
}

/// Angular dimension `dim`'s sides, or `None` when its points make no
/// angle.
pub(crate) fn angular_sides(dim: &Dimension) -> Option<AngularSides> {
    angular::angular(dim).map(|g| AngularSides {
        vertex: g.vertex,
        start: g.start,
        sweep: g.sweep,
        radius: g.radius,
        ends: g.ends,
        second: g.second,
    })
}

/// Whether `p` lies in the sector angular dimension `dim` measures.
pub(crate) fn angular_contains(dim: &Dimension, p: Vector3) -> bool {
    angular::contains(dim, p)
}

/// Angular dimension `dim` following its objects: its measured points, in
/// its association's slots, moved to `moved` (see `dimension_angular.rs`).
pub(crate) fn angular_followed(dim: &Dimension, moved: [Option<Vector3>; 4]) -> Option<Dimension> {
    angular::followed(dim, moved)
}

/// Whether `dim`'s text middle point is where its block draws the text:
/// a linear one's always (a moved text the line follows sits where its
/// style places it), an angular one's when the user did not place it. A
/// radius or diameter's text, and a moved angular one's, stay where they
/// were put.
pub(crate) fn text_point_follows_block(dim: &Dimension) -> bool {
    line_ends(dim).is_some() || (angular_sweep(dim).is_some() && !dim.base().text_user_positioned)
}

/// Where `dim`'s dimension line meets its extension lines, first then
/// second, for a linear or aligned dimension the generator draws.
pub(crate) fn line_ends(dim: &Dimension) -> Option<[Vector3; 2]> {
    frame(dim).map(|f| f.d)
}

fn frame(dim: &Dimension) -> Option<Frame> {
    let (p1, p2, definition, user) = match dim {
        Dimension::Linear(l) => {
            if l.ext_line_rotation.abs() > 1e-12 {
                return None;
            }
            let u = Vector3::new(l.rotation.cos(), l.rotation.sin(), 0.0);
            let on = |p: Vector3| {
                let along = (p - l.definition_point).dot(&u);
                l.definition_point + u * along
            };
            let d = [on(l.first_point), on(l.second_point)];
            let measured = (d[1] - d[0]).length();
            return finite(Frame {
                p: [l.first_point, l.second_point],
                d,
                definition: l.definition_point,
                measured,
                text_at: l
                    .base
                    .text_user_positioned
                    .then_some(l.base.text_middle_point),
                text_angle: own_angle(l.base.text_rotation),
            });
        }
        Dimension::Aligned(a) => {
            if a.ext_line_rotation.abs() > 1e-12 {
                return None;
            }
            (a.first_point, a.second_point, a.definition_point, &a.base)
        }
        _ => return None,
    };
    let offset = definition - p2;
    finite(Frame {
        p: [p1, p2],
        d: [p1 + offset, definition],
        definition,
        measured: (p2 - p1).length(),
        text_at: user.text_user_positioned.then_some(user.text_middle_point),
        text_angle: own_angle(user.text_rotation),
    })
}

/// A text rotation the user gave, or `None` for the style's own.
fn own_angle(rotation: f64) -> Option<f64> {
    (rotation.is_finite() && rotation.abs() > 1e-12).then_some(rotation)
}

fn finite(frame: Frame) -> Option<Frame> {
    let points = frame
        .p
        .iter()
        .chain(&frame.d)
        .chain(std::iter::once(&frame.definition));
    let ok = points
        .into_iter()
        .all(|v| v.x.is_finite() && v.y.is_finite() && v.z.is_finite())
        && frame.measured.is_finite()
        && (frame.d[1] - frame.d[0]).length() > 1e-12;
    ok.then_some(frame)
}

struct Builder<'a> {
    cad: &'a CadDocument,
    style: &'a DimensionStyle,
    layer: &'a str,
    frame: &'a Frame,
    user: Option<&'a str>,
    out: &'a mut Vec<EntityType>,
}

/// Where the text goes and how big it is.
struct Placed {
    middle: Vector3,
    /// Its reading direction.
    along: Vector3,
    width: f64,
    height: f64,
}

impl Builder<'_> {
    fn build(mut self) -> Option<()> {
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
        let f = self.frame;
        let span = f.d[1] - f.d[0];
        let length = span.length();
        let u = span * (1.0 / length);
        let arrows = if tsz > 0.0 {
            [Arrow::Oblique, Arrow::Oblique]
        } else {
            [Arrow::of(self.cad, s, 0), Arrow::of(self.cad, s, 1)]
        };
        let arrow_size = if tsz > 0.0 { tsz } else { asz };
        let ticks = arrows.iter().all(Arrow::is_tick);
        let factor = if s.length_factor.is_finite() {
            s.length_factor
        } else {
            1.0
        };
        let text = dimension_text(self.user, f.measured * factor, s);
        let text_style = self.cad.text_styles.get(&s.text_style);
        let width_factor = text_style.map_or(1.0, |t| t.width_factor);
        let width = text.as_deref().map_or(0.0, |t| {
            crate::text_layout::mtext_width(t, txt, width_factor)
        });
        let text_room = if text.is_some() {
            width + 2.0 * gap
        } else {
            0.0
        };
        let centred = s.text_above == 0;
        // A text the user moved (DIMTMOVE): it takes no room between the
        // extension lines, and is inside them when it lies between them.
        let moved_inside = f
            .text_at
            .is_some_and(|at| (0.0..=length).contains(&(at - f.d[0]).dot(&u)));
        // The dimension line follows a moved text (DIMTMOVE 0).
        let follows = f.text_at.is_none() || s.text_movement == 0;

        // What fits between the extension lines (DIMATFIT).
        let arrows_room = if ticks { 0.0 } else { 2.0 * arrow_size };
        let both = if centred {
            arrows_room + text_room
        } else {
            arrows_room.max(text_room)
        };
        let (arrows_in, text_in) = if f.text_at.is_some() {
            (length >= arrows_room, moved_inside)
        } else {
            fitted(
                s.fit,
                length,
                both,
                arrows_room,
                text_room,
                s.text_inside,
                ticks,
                false,
            )
        };

        // Extension lines.
        for i in 0..2 {
            if s.suppress_ext[i] {
                continue;
            }
            let (p, d) = (f.p[i], f.d[i]);
            let reach = d - p;
            let far = reach.length();
            if far <= 1e-12 {
                continue;
            }
            let e = reach * (1.0 / far);
            if exo >= far + exe {
                continue;
            }
            let mut line = Line::from_points(p + e * exo, d + e * exe);
            self.lines_style(
                &mut line.common,
                s.ext_color,
                s.ext_weight,
                &s.ext_linetypes[i],
            );
            self.out.push(EntityType::Line(line));
        }

        // The text's place.
        let placed = text
            .as_ref()
            .map(|_| self.place(u, length, width, txt, gap, arrow_size, text_in, arrows_in));

        // Dimension line, and a moved text's leader (DIMTMOVE 1).
        let mut leader = None;
        let mut pieces: Vec<(f64, f64)> = Vec::new();
        if ticks {
            pieces.push((-dle, length + dle));
        } else if arrows_in {
            pieces.push((
                arrows[0].inset() * arrow_size,
                length - arrows[1].inset() * arrow_size,
            ));
        } else {
            pieces.push((-2.0 * arrow_size, -arrows[0].inset() * arrow_size));
            pieces.push((
                length + arrows[1].inset() * arrow_size,
                length + 2.0 * arrow_size,
            ));
            if s.line_inside {
                pieces.push((0.0, length));
            }
        }
        if let Some(t) = &placed {
            let at = (t.middle - f.d[0]).dot(&u);
            let half = t.width / 2.0 * t.along.dot(&u).abs()
                + t.height * ABOVE * perpendicular(t.along).dot(&u).abs();
            let n = perpendicular(u);
            let across = t.width / 2.0 * t.along.dot(&n).abs()
                + t.height * ABOVE * perpendicular(t.along).dot(&n).abs();
            let off = (t.middle - f.d[0]).dot(&n).abs();
            let on_line = off <= across + gap + 1e-9 * (1.0 + length);
            if !text_in && !centred && follows {
                // The line runs on under a text placed outside, a gap past
                // its end.
                // With the arrows outside too, the piece past the arrow
                // runs on: one line, as AutoCAD and ProgeCAD draw it.
                let reach = at + half + gap;
                let back = at - half - gap;
                if reach > length {
                    match pieces.iter_mut().find(|p| !arrows_in && p.0 >= length) {
                        Some(p) => p.1 = p.1.max(reach),
                        None => pieces.push((length, reach)),
                    }
                } else if back < 0.0 {
                    match pieces.iter_mut().find(|p| !arrows_in && p.1 <= 0.0) {
                        Some(p) => p.0 = p.0.min(back),
                        None => pieces.push((back, 0.0)),
                    }
                }
            }
            if centred && on_line {
                pieces = cut(&pieces, at - half - gap, at + half + gap);
            }
            if s.text_movement == 1 && !follows && !on_line {
                leader = Some(self.leader_end(f.d[0] + u * (length / 2.0), t, gap));
            }
        }
        if s.suppress_line[0] {
            pieces = cut(&pieces, f64::NEG_INFINITY, length / 2.0);
        }
        if s.suppress_line[1] {
            pieces = cut(&pieces, length / 2.0, f64::INFINITY);
        }
        for (a, b) in pieces {
            if b - a <= 1e-12 {
                continue;
            }
            let mut line = Line::from_points(f.d[0] + u * a, f.d[0] + u * b);
            self.lines_style(
                &mut line.common,
                s.line_color,
                s.line_weight,
                &s.line_linetype,
            );
            self.out.push(EntityType::Line(line));
        }
        if let Some(end) = leader {
            self.line(f.d[0] + u * (length / 2.0), end);
        }

        // Arrowheads: each points out of the dimension, or in when outside.
        for (i, arrow) in arrows.iter().enumerate() {
            if s.suppress_line[i] {
                continue;
            }
            let outward = if i == 0 { u * -1.0 } else { u };
            let points = if arrows_in || arrow.is_tick() {
                outward
            } else {
                outward * -1.0
            };
            self.arrow(arrow, f.d[i], points, u, arrow_size);
        }

        // Text.
        if let (Some(value), Some(t)) = (text, placed) {
            let mut m = MText::new();
            m.value = value;
            m.insertion_point = t.middle;
            m.height = txt;
            m.rotation = t.along.y.atan2(t.along.x).rem_euclid(std::f64::consts::TAU);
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
        for at in [f.p[0], f.p[1], f.definition] {
            let mut point = Point::new();
            point.location = at;
            point.common.layer = layer.clone();
            point.common.color = Color::ByBlock;
            self.out.push(EntityType::Point(point));
        }
        Some(())
    }

    /// Where the text's middle goes, and its reading direction.
    #[allow(clippy::too_many_arguments)]
    fn place(
        &self,
        u: Vector3,
        length: f64,
        width: f64,
        height: f64,
        gap: f64,
        arrow_size: f64,
        inside: bool,
        arrows_in: bool,
    ) -> Placed {
        let s = self.style;
        let f = self.frame;
        let horizontal = if inside {
            s.inside_horizontal
        } else {
            s.outside_horizontal
        };
        let line = readable(u);
        let along = match f.text_angle {
            Some(a) => Vector3::new(a.cos(), a.sin(), 0.0),
            None if horizontal => Vector3::new(1.0, 0.0, 0.0),
            None => line,
        };
        // Left where it was put (DIMTMOVE 1 and 2); with its line, where
        // along it it was put (DIMTMOVE 0).
        if let Some(at) = f.text_at
            && s.text_movement != 0
        {
            return Placed {
                middle: at,
                along,
                width,
                height,
            };
        }
        let half_along =
            width / 2.0 * along.dot(&u).abs() + height * ABOVE * perpendicular(along).dot(&u).abs();
        // Outside, past the second arrow: one arrow size from it when the
        // arrows are inside, two when they are outside too, then the gap
        // (as AutoCAD and ProgeCAD place it).
        let at = if let Some(user) = f.text_at {
            (user - f.d[0]).dot(&u)
        } else if !inside {
            let past = if arrows_in { 1.0 } else { 2.0 };
            length + past * arrow_size + gap + half_along
        } else {
            match s.justification {
                1 => arrow_size + gap + half_along,
                2 => length - arrow_size - gap - half_along,
                _ => length / 2.0,
            }
        };
        let mut middle = f.d[0] + u * at;
        if s.text_above != 0 {
            let up = perpendicular(line);
            let clear = width / 2.0 * along.dot(&up).abs()
                + height * ABOVE * perpendicular(along).dot(&up).abs();
            middle = middle + up * (gap + clear);
        }
        Placed {
            middle,
            along,
            width,
            height,
        }
    }

    /// Where a leader from `from` meets text `t`: the nearer of its two
    /// ends, `gap` beyond it.
    fn leader_end(&self, from: Vector3, t: &Placed, gap: f64) -> Vector3 {
        let reach = t.along * (t.width / 2.0 + gap);
        let (a, b) = (t.middle - reach, t.middle + reach);
        if (a - from).length() <= (b - from).length() {
            a
        } else {
            b
        }
    }

    /// Draws `arrow` with its tip at `tip`, pointing along `points`; a
    /// SOLID's corners in AutoCAD's order, across the dimension line `u`.
    fn arrow(&mut self, arrow: &Arrow, tip: Vector3, points: Vector3, u: Vector3, size: f64) {
        let s = self.style;
        let across = perpendicular(u);
        let back = tip - points * size;
        // `local(x, y)`: x along the arrow (its tip at 0, its tail at −1),
        // y across it, in arrow sizes.
        let side = perpendicular(points);
        let local = |x: f64, y: f64| tip + points * (x * size) + side * (y * size);
        match arrow {
            Arrow::None => {}
            Arrow::Colored(arrow, color) => {
                // Its lines, as those of a block: not in the dimension
                // line's linetype.
                let first = self.out.len();
                self.arrow(arrow, tip, points, u, size);
                for e in &mut self.out[first..] {
                    let common = e.as_entity_mut().common_mut();
                    common.color = *color;
                    common.linetype = "ByLayer".to_owned();
                }
            }
            Arrow::ClosedFilled => {
                let hw = across * (HALF_WIDTH * size);
                let mut solid = Solid::new(back + hw, back - hw, tip, tip);
                self.common(&mut solid.common, s.line_color, s.line_weight);
                self.out.push(EntityType::Solid(solid));
            }
            Arrow::Closed | Arrow::ClosedBlank => {
                let (a, b) = (local(-1.0, HALF_WIDTH), local(-1.0, -HALF_WIDTH));
                for (from, to) in [(tip, a), (a, b), (b, tip)] {
                    self.line(from, to);
                }
            }
            Arrow::Open => {
                self.line(tip, local(-1.0, HALF_WIDTH));
                self.line(tip, local(-1.0, -HALF_WIDTH));
            }
            Arrow::Oblique => self.line(local(-0.5, -0.5), local(0.5, 0.5)),
            Arrow::ArchTick => {
                let mut pl =
                    LwPolyline::from_points(vec![flat(local(-0.5, -0.5)), flat(local(0.5, 0.5))]);
                pl.constant_width = 0.15 * size;
                pl.elevation = tip.z;
                self.common(&mut pl.common, s.line_color, s.line_weight);
                self.out.push(EntityType::LwPolyline(pl));
            }
            Arrow::Dot | Arrow::SmallDot => {
                // A donut: two half circles, as wide as they are round.
                let part = if *arrow == Arrow::Dot { 0.25 } else { 0.125 };
                let radius = part * size;
                let mut pl = LwPolyline::new();
                for x in [-radius, radius] {
                    let mut v = LwVertex::new(flat(tip + points * x));
                    v.bulge = 1.0;
                    pl.vertices.push(v);
                }
                pl.is_closed = true;
                pl.constant_width = 2.0 * radius;
                pl.elevation = tip.z;
                self.common(&mut pl.common, s.line_color, s.line_weight);
                self.out.push(EntityType::LwPolyline(pl));
            }
            Arrow::Block(name) => {
                let mut insert = Insert::new(name.clone(), tip).with_scale(size, size, size);
                insert.rotation = points.y.atan2(points.x).rem_euclid(std::f64::consts::TAU);
                self.common(&mut insert.common, s.line_color, s.line_weight);
                self.out.push(EntityType::Insert(insert));
            }
        }
    }

    fn line(&mut self, from: Vector3, to: Vector3) {
        let s = self.style;
        let mut line = Line::from_points(from, to);
        self.lines_style(
            &mut line.common,
            s.line_color,
            s.line_weight,
            &s.line_linetype,
        );
        self.out.push(EntityType::Line(line));
    }

    fn lines_style(
        &self,
        common: &mut acadrust::entities::EntityCommon,
        color: i16,
        weight: i16,
        linetype: &str,
    ) {
        self.common(common, color, weight);
        common.linetype = if linetype.is_empty() {
            "ByBlock".to_owned()
        } else {
            linetype.to_owned()
        };
    }

    fn common(&self, common: &mut acadrust::entities::EntityCommon, color: i16, weight: i16) {
        common.layer = self.layer.to_owned();
        common.color = Color::from_index(color);
        common.line_weight = LineWeight::from_value(weight);
    }
}

/// `v` turned a quarter turn counterclockwise, in the XY plane.
fn perpendicular(v: Vector3) -> Vector3 {
    Vector3::new(-v.y, v.x, 0.0)
}

/// The direction a text along `u` reads in: left to right, or upwards
/// when vertical, as AutoCAD keeps a dimension's text readable.
fn readable(u: Vector3) -> Vector3 {
    let eps = 1e-9;
    if u.x < -eps || (u.x.abs() <= eps && u.y < 0.0) {
        Vector3::new(-u.x, -u.y, 0.0)
    } else {
        Vector3::new(u.x, u.y, 0.0)
    }
}

/// `pieces`, intervals along the dimension line, without `[from, to]`.
fn cut(pieces: &[(f64, f64)], from: f64, to: f64) -> Vec<(f64, f64)> {
    let mut out = Vec::new();
    for &(a, b) in pieces {
        if to <= a || from >= b {
            out.push((a, b));
            continue;
        }
        if from > a {
            out.push((a, from));
        }
        if to < b {
            out.push((to, b));
        }
    }
    out
}

/// The contents of AutoCAD's arrow block `name` (`_ArchTick`…), one unit
/// long, its tip at the origin pointing along +X, as the generator draws
/// that arrow: what a dimension inserts at its ends when its style names
/// the block. `None` for a name that is not one of AutoCAD's arrows.
pub(crate) fn arrow_block(cad: &CadDocument, name: &str) -> Option<Vec<EntityType>> {
    let arrow = if name.is_empty() {
        Arrow::ClosedFilled
    } else {
        Arrow::builtin(name)?
    };
    let style = DimensionStyle::resolve(cad, "", &[]);
    let style = DimensionStyle {
        line_color: 0,
        line_weight: -2,
        line_linetype: String::new(),
        ..style
    };
    let frame = Frame::NONE;
    let mut out = Vec::new();
    let mut builder = Builder {
        cad,
        style: &style,
        layer: "0",
        frame: &frame,
        user: None,
        out: &mut out,
    };
    let x = Vector3::new(1.0, 0.0, 0.0);
    builder.arrow(&arrow, Vector3::new(0.0, 0.0, 0.0), x, x, 1.0);
    Some(out)
}

/// The dimension line that arrow `name`'s block brings behind it, one unit
/// long as [`arrow_block`]: AutoCAD and ProgeCAD end theirs at the tail of
/// an arrow that is a block, and draw it through these. In a block of ours,
/// `colored`, the ticks need it too: they do not know it for one. The part
/// of it that shows is ByBlock, the dimension line's color.
pub(crate) fn arrow_tail(name: &str, colored: bool) -> Option<EntityType> {
    let to = match Arrow::builtin(name)? {
        Arrow::Open | Arrow::Closed => 0.0,
        Arrow::Dot => -0.5,
        Arrow::Oblique | Arrow::ArchTick if colored => 0.0,
        _ => return None,
    };
    let mut line = Line::from_points(Vector3::new(-1.0, 0.0, 0.0), Vector3::new(to, 0.0, 0.0));
    line.common.layer = "0".to_owned();
    line.common.color = Color::ByBlock;
    line.common.linetype = "ByBlock".to_owned();
    line.common.line_weight = LineWeight::ByBlock;
    Some(EntityType::Line(line))
}

fn flat(v: Vector3) -> Vector2 {
    Vector2::new(v.x, v.y)
}

#[cfg(test)]
#[path = "dimension_radial_tests.rs"]
mod radial_tests;

#[cfg(test)]
#[path = "dimension_angular_tests.rs"]
mod angular_tests;

#[cfg(test)]
#[path = "dimension_block_tests.rs"]
mod tests;
