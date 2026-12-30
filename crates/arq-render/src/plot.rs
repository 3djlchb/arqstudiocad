//! What a sheet draws on paper (ADR 0074 D7), as marks: areas to fill,
//! lines and curves to draw at their width, each on its layer, and the
//! pictures of the shaded viewports. Whoever writes them to a file is a
//! [`PlotSink`]: nothing here knows of PDF.
//!
//! Everything is in points, 72 to an inch, from the paper's lower left
//! corner, y up, in `f64`. Curves are curves: an arc, a circle and an
//! ellipse are given exactly, so they are round however close one looks.
//!
//! The order is the screen's: the fills, the hatches over them, and every
//! line over both; what the viewports show, under the paper's own objects or
//! over them, as the page says. Lines go in the drawing's order.

use std::sync::Arc;

use arq_core::{
    Color, DrawItem, GradientFill, Lineweight, PlotEnd, PlotJoin, PlotLine, Shape, Transparency,
};
use arq_geometry::{Bounds2, HatchPattern, Point2, Tolerance};

use crate::linetype::{Fit, PatternPart, fit, glyph_segments, split_fitted, too_fine};
use crate::patterns;
use crate::plot_path::{Ends, Reach, Strokes};
use crate::raster::{alpha, clip, contains, ink};
use crate::scene::{Entry, EntryStyle, Scene, shape_bounds};
use crate::shading::mix;
use crate::sheet::{SheetScene, SheetWindow};

/// Points in a millimetre.
pub const POINTS_PER_MM: f64 = 72.0 / 25.4;
/// The dot of a good printer, 600 to an inch: what is finer than a couple
/// of them cannot be told apart on paper.
const DOT: f64 = 72.0 / 600.0;
/// The thinnest line drawn, in millimetres: a lineweight of 0, and all of
/// them when the lineweights are not plotted.
const THINNEST: f64 = 0.05;
/// The dashes of what is not drawn yet, a box in its place: on and off.
const BOX_DASHES: [f64; 2] = [3.0, -2.0];
/// How far beyond what is seen lines still go, so none ends on its edge.
const PAD: f64 = 12.0;
/// How far a curve cut in chords may stray, where it has to be cut.
const CHORDS: f64 = 0.01;
const PAPER: [u8; 3] = [255; 3];

/// What a mark is painted in: its color, and how opaque it is, 255 all.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PlotInk {
    /// Red, green and blue.
    pub rgb: [u8; 3],
    /// From 0, not seen, to 255.
    pub opacity: u8,
}

/// A step of a path.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlotStep {
    /// Begins a line here.
    Move([f64; 2]),
    /// A straight piece to here.
    Line([f64; 2]),
    /// A cubic Bézier curve: its two control points and its end.
    Curve([f64; 2], [f64; 2], [f64; 2]),
    /// Back to where it began.
    Close,
}

/// How the lines of a path are drawn.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotStroke {
    /// How wide they are.
    pub width: f64,
    /// How they end.
    pub end: PlotEnd,
    /// How they meet.
    pub join: PlotJoin,
}

impl PlotStroke {
    /// `width` wide, drawn as `line` says.
    pub(crate) fn new(width: f64, line: Option<&PlotLine>) -> Self {
        let line = line.copied().unwrap_or_default();
        Self {
            width,
            end: line.end,
            join: line.join,
        }
    }
}

/// Which side of a path is inside.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PlotInside {
    /// What an odd number of its outlines hold.
    Odd,
    /// What any holds: they all turn the same way.
    Any,
}

/// A triangle whose color goes evenly from corner to corner.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotTriangle {
    /// Its corners.
    pub corners: [[f64; 2]; 3],
    /// The color at each.
    pub colors: [[u8; 3]; 3],
}

/// Where a sheet's marks go.
///
/// Each call is one mark: a translucent one covers each place once.
pub trait PlotSink {
    /// What follows is seen only inside these closed outlines, by
    /// [`PlotInside::Odd`], until [`leave`](Self::leave).
    fn enter(&mut self, outlines: &[Vec<[f64; 2]>]);
    /// Ends what [`enter`](Self::enter) began.
    fn leave(&mut self);
    /// What follows is on this layer, or on none.
    fn layer(&mut self, name: Option<&str>);
    /// The area inside `path`.
    fn fill(&mut self, ink: PlotInk, path: &[PlotStep], inside: PlotInside);
    /// The lines of `path`.
    fn stroke(&mut self, ink: PlotInk, stroke: PlotStroke, path: &[PlotStep]);
    /// Triangles of a gradient, none over another.
    fn shade(&mut self, opacity: u8, triangles: &[PlotTriangle]);
    /// A picture `columns` by `rows` from `from`, its lower left corner, to
    /// `to`, whose rows [`picture_rows`](Self::picture_rows) gives. With
    /// `bare`, its pure white is not painted.
    fn picture(&mut self, from: [f64; 2], to: [f64; 2], columns: u32, rows: u32, bare: bool);
    /// The next rows of the picture, from its top: red, green and blue.
    fn picture_rows(&mut self, rgb: &[u8]);
}

/// Where a sheet goes on the paper.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotPlace {
    /// The sheet's point at the paper's lower left corner.
    pub origin: (f64, f64),
    /// Points to a unit of the sheet.
    pub scale: f64,
    /// What of the paper is plotted, its lower left corner and its upper
    /// right one, in points.
    pub seen: [f64; 4],
}

/// How a sheet is plotted.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotLook {
    /// How wide a line of the default lineweight is, in millimetres.
    pub default_mm: f64,
    /// Whether lines are as wide as their lineweights; else as thin as can
    /// be.
    pub lineweights: bool,
    /// How many times as wide they are.
    pub widths: f64,
    /// Whether what is translucent is plotted so.
    pub transparency: bool,
    /// Whether the paper's own objects go over what the viewports show.
    pub paper_on_top: bool,
    /// Dots in a point of the pictures of the shaded viewports, and of how
    /// finely the hidden ones cut their lines.
    pub dots: f64,
}

impl PlotLook {
    /// How wide a line of `lineweight` is, in points.
    pub(crate) fn width(&self, lineweight: Lineweight) -> f64 {
        let own = if self.lineweights {
            lineweight.millimetres(self.default_mm) * self.widths
        } else {
            0.0
        };
        own.max(THINNEST) * POINTS_PER_MM
    }
}

/// How a plane of the drawing goes onto the paper.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Onto {
    /// A point of it, and where it is on the paper.
    pub(crate) middle: (f64, f64),
    pub(crate) at: (f64, f64),
    /// Points to a unit.
    pub(crate) scale: f64,
    /// What is seen of the paper.
    pub(crate) seen: [f64; 4],
    /// The height of all of it, seen or not, in points.
    pub(crate) tall: f64,
}

impl Onto {
    pub(crate) fn place(&self, x: f64, y: f64) -> (f64, f64) {
        (
            (x - self.middle.0) * self.scale + self.at.0,
            (y - self.middle.1) * self.scale + self.at.1,
        )
    }

    pub(crate) fn of(&self, p: Point2) -> (f64, f64) {
        self.place(p.x(), p.y())
    }

    /// What of the drawing's plane is seen, and a little more.
    pub(crate) fn world(&self) -> Option<Bounds2> {
        let [x0, y0, x1, y1] = self.seen;
        let back = |x: f64, y: f64| {
            Point2::new(
                self.middle.0 + (x - self.at.0) / self.scale,
                self.middle.1 + (y - self.at.1) / self.scale,
            )
            .ok()
        };
        Some(Bounds2::new(
            back(x0 - PAD, y0 - PAD)?,
            back(x1 + PAD, y1 + PAD)?,
        ))
    }
}

impl SheetScene {
    /// Gives `sink` what the sheet draws, placed on paper as `place` says.
    /// How many of its objects are not drawn yet, a dashed box in their
    /// place.
    pub fn plot(&self, place: &PlotPlace, look: &PlotLook, sink: &mut dyn PlotSink) -> usize {
        let paper = Onto {
            middle: place.origin,
            at: (0.0, 0.0),
            scale: place.scale,
            seen: place.seen,
            tall: place.seen[3] - place.seen[1],
        };
        if self.windows().is_empty() {
            // Model space, in its visual style, or a sheet's paper alone.
            let missing = plot_styled(self.paper(), &paper, false, 1.0, look, sink);
            sink.layer(None);
            return missing;
        }
        let mut missing = 0;
        if !look.paper_on_top {
            missing += plot_scene(self.paper(), &paper, 1.0, look, sink);
        }
        for (i, window) in self.windows().iter().enumerate() {
            let Some(scene) = self.scene_shown(window) else {
                continue;
            };
            let Some((onto, edge)) = window_onto(window, &paper) else {
                continue;
            };
            sink.layer(None);
            sink.enter(&edge);
            // Over another viewport, or over the paper's objects, only what a
            // picture draws is painted.
            let bare = !look.paper_on_top || self.overlaps_another(i);
            missing += plot_styled(scene, &onto, bare, window.linetypes(), look, sink);
            sink.layer(None);
            sink.leave();
        }
        if look.paper_on_top {
            missing += plot_scene(self.paper(), &paper, 1.0, look, sink);
        }
        sink.layer(None);
        missing
    }

    /// Whether the window `i` has another of them in some part of it.
    fn overlaps_another(&self, i: usize) -> bool {
        let place = self.windows()[i].place;
        self.windows().iter().enumerate().any(|(j, other)| {
            let (a, b) = (place, other.place);
            j != i
                && other.shows()
                && a.min().x() < b.max().x()
                && b.min().x() < a.max().x()
                && a.min().y() < b.max().y()
                && b.min().y() < a.max().y()
        })
    }
}

/// How `window` shows its view on the paper, and its edge there; `None` when
/// none of it is on what is plotted.
fn window_onto(window: &SheetWindow, paper: &Onto) -> Option<(Onto, Vec<Vec<[f64; 2]>>)> {
    let (min, max) = (paper.of(window.place.min()), paper.of(window.place.max()));
    let [x0, y0, x1, y1] = paper.seen;
    let seen = [min.0.max(x0), min.1.max(y0), max.0.min(x1), max.1.min(y1)];
    if seen[0] >= seen[2] || seen[1] >= seen[3] {
        return None;
    }
    let (middle, factor) = window.view_plane();
    let at = window.viewport.center;
    let edge = match window.shape() {
        Some(shape) => {
            let point = |p: &Point2| <[f64; 2]>::from(paper.of(*p));
            let outlines = &shape.filled(0.0).outlines;
            outlines
                .iter()
                .map(|line| line.iter().map(point).collect())
                .collect()
        }
        None => vec![vec![
            [min.0, min.1],
            [max.0, min.1],
            [max.0, max.1],
            [min.0, max.1],
        ]],
    };
    let onto = Onto {
        middle,
        at: paper.place(at.0, at.1),
        scale: paper.scale * factor,
        seen,
        tall: max.1 - min.1,
    };
    Some((onto, edge))
}

/// What of the marks is being given.
#[derive(Clone, Copy, PartialEq)]
enum Pass {
    Fills,
    Hatches,
    Lines,
}

/// Gives `sink` what `scene` draws in its visual style, its linetypes
/// `longer` times as long; how many objects have a box in their place. A
/// `bare` picture has nothing where nothing is drawn.
fn plot_styled(
    scene: &Scene,
    onto: &Onto,
    bare: bool,
    longer: f64,
    look: &PlotLook,
    sink: &mut dyn PlotSink,
) -> usize {
    let style = scene.visual_style();
    if style.lit() {
        crate::plot_picture::plot_picture(scene, onto, look, bare, sink);
        return 0;
    }
    if style.hidden() {
        crate::plot_hidden::plot_hidden(scene, onto, look, sink);
        return 0;
    }
    plot_scene(scene, onto, longer, look, sink)
}

/// Gives `sink` what `scene` draws, its linetypes `longer` times as long;
/// how many objects have a box in their place.
fn plot_scene(
    scene: &Scene,
    onto: &Onto,
    longer: f64,
    look: &PlotLook,
    sink: &mut dyn PlotSink,
) -> usize {
    let Some(world) = onto.world() else {
        return 0;
    };
    let tol = Tolerance::default();
    let mut plotter = Plotter {
        onto: *onto,
        world,
        look: *look,
        reach: Reach::around(onto.seen, PAD),
        strokes: Strokes::new(sink),
        dashes: Dashes::default(),
    };
    let mut missing = 0;
    for pass in [Pass::Fills, Pass::Hatches, Pass::Lines] {
        for entry in scene.entries() {
            if pass != Pass::Lines && !entry.fills {
                continue;
            }
            if !entry.bounds().is_some_and(|b| b.intersects(world, tol)) {
                continue;
            }
            let whole = entry.bounds().is_some_and(|b| contains(world, b));
            let seen = |item: &DrawItem| whole || shape_bounds(&item.shape).intersects(world, tol);
            let items = entry.items.iter().filter(|item| seen(item));
            match pass {
                Pass::Fills => plotter.fills(entry, items),
                Pass::Hatches => plotter.hatches(entry, items),
                Pass::Lines => {
                    let mut boxes = 0;
                    for item in items {
                        boxes += usize::from(matches!(item.shape, Shape::Placeholder(_)));
                        plotter.line(scene, entry, item, onto.scale * longer);
                    }
                    missing += usize::from(boxes > 0);
                    plotter.dashes.of = None;
                }
            }
            plotter.strokes.end_object();
        }
        plotter.strokes.flush();
    }
    missing
}

/// The linetype being drawn.
#[derive(Default)]
struct Dashes {
    /// The entry's style or the item's it is of, by where they are.
    of: Option<usize>,
    pattern: Vec<f64>,
    scale: f64,
    glyphs: Vec<Arc<crate::linetype::ComplexGlyph>>,
    /// The elements of the pattern with a shape.
    marked: Vec<usize>,
}

struct Plotter<'a> {
    onto: Onto,
    world: Bounds2,
    look: PlotLook,
    reach: Reach,
    strokes: Strokes<'a>,
    dashes: Dashes,
}

impl Plotter<'_> {
    fn ink(&self, color: Color, transparency: Transparency) -> PlotInk {
        PlotInk {
            rgb: ink(color, PAPER),
            opacity: alpha(transparency.seen(self.look.transparency)),
        }
    }

    /// How the lines of `item`, of `entry`, are drawn.
    fn stroke_of(&self, entry: &Entry, item: &DrawItem) -> PlotStroke {
        let (lineweight, line) = match item.linetype.as_deref() {
            Some(own) => (own.lineweight, own.plotted.as_deref()),
            None => (entry.style.lineweight, entry.style.plotted.as_deref()),
        };
        PlotStroke::new(self.look.width(lineweight), line)
    }

    /// The transparency and the layer of `item`, of `entry`.
    fn style_of<'e>(entry: &'e Entry, item: &'e DrawItem) -> (Transparency, Option<&'e Arc<str>>) {
        match item.linetype.as_deref() {
            Some(own) => (own.transparency, own.layer.as_ref()),
            None => (entry.style.transparency, entry.style.layer.as_ref()),
        }
    }

    /// The areas of `entry` that are filled whole.
    fn fills<'e>(&mut self, entry: &'e Entry, items: impl Iterator<Item = &'e DrawItem>) {
        for item in items {
            let (transparency, layer) = Self::style_of(entry, item);
            let ink = self.ink(item.color, transparency);
            match &item.shape {
                Shape::Triangle(corners) => {
                    let corners = corners.map(|p| self.onto.of(p));
                    self.strokes.triangle(layer, ink, corners);
                }
                Shape::Fill(area) => self.area(layer, ink, area),
                Shape::Gradient(fill) => self.gradient(layer, ink.opacity, fill),
                _ => {}
            }
        }
    }

    fn area(&mut self, layer: Option<&Arc<str>>, ink: PlotInk, area: &arq_geometry::HatchArea) {
        let filled = area.filled(0.0);
        if !area.is_odd_filled() {
            for &t in &filled.triangles {
                let corners = t.map(|p| self.onto.of(p));
                self.strokes.triangle(layer, ink, corners);
            }
            return;
        }
        let mut path = Vec::new();
        for outline in &filled.outlines {
            let mut points = outline.iter().map(|&p| <[f64; 2]>::from(self.onto.of(p)));
            let Some(first) = points.next() else { continue };
            path.push(PlotStep::Move(first));
            path.extend(points.map(PlotStep::Line));
            path.push(PlotStep::Close);
        }
        let sink = self.strokes.on(layer);
        sink.fill(ink, &path, PlotInside::Odd);
    }

    fn gradient(&mut self, layer: Option<&Arc<str>>, opacity: u8, fill: &GradientFill) {
        let ends = fill.colors.map(|c| ink(c, PAPER));
        let color = |shade| mix(ends, shade).map(|c| (c + 0.5) as u8);
        let triangles: Vec<_> = fill
            .gradient
            .shaded(0.0)
            .triangles
            .iter()
            .map(|t| PlotTriangle {
                corners: t.corners.map(|p| self.onto.of(p).into()),
                colors: t.shades.map(color),
            })
            .collect();
        self.strokes.on(layer).shade(opacity, &triangles);
    }

    /// The patterns of `entry`: their strokes, over the tone of those too
    /// fine for a printer to tell apart.
    fn hatches<'e>(&mut self, entry: &'e Entry, items: impl Iterator<Item = &'e DrawItem>) {
        for item in items {
            let Shape::Pattern(pattern) = &item.shape else {
                continue;
            };
            let (transparency, layer) = Self::style_of(entry, item);
            let ink = self.ink(item.color, transparency);
            self.pattern(layer, ink, self.stroke_of(entry, item), pattern);
        }
    }

    fn pattern(
        &mut self,
        layer: Option<&Arc<str>>,
        ink: PlotInk,
        stroke: PlotStroke,
        pattern: &HatchPattern,
    ) {
        let level = patterns::level(self.onto.scale / DOT);
        let (strokes, tone) = patterns::drawn(pattern, level, self.world);
        let tone = PlotInk {
            opacity: patterns::tone_alpha(ink.opacity, tone),
            ..ink
        };
        if tone.opacity > 0 {
            self.area(layer, tone, &pattern.area);
            self.strokes.end_object();
        }
        self.strokes.style(layer, ink, stroke);
        for stroke in strokes {
            match stroke {
                arq_geometry::PatternStroke::Dash(a, b) => {
                    let (a, b) = (self.onto.of(a), self.onto.of(b));
                    if let Some((a, b)) = self.reach.cut(a, b) {
                        self.strokes.line(a, b);
                    }
                }
                arq_geometry::PatternStroke::Dot(p) => {
                    self.strokes.dot(self.onto.of(p), (1.0, 0.0));
                }
            }
        }
        self.strokes.end_object();
    }

    /// The lines `item` of `entry` draws; its linetype's unit is `unit`
    /// points long.
    fn line(&mut self, scene: &Scene, entry: &Entry, item: &DrawItem, unit: f64) {
        match item.shape {
            // Areas, given already; what is never drawn, only picked.
            Shape::Triangle(_)
            | Shape::Fill(_)
            | Shape::Gradient(_)
            | Shape::Pattern(_)
            | Shape::Edge(_)
            | Shape::Text(_) => return,
            _ => {}
        }
        let (transparency, layer) = Self::style_of(entry, item);
        let ink = self.ink(item.color, transparency);
        self.strokes.style(layer, ink, self.stroke_of(entry, item));
        self.dashes.take(scene, &entry.style, item, unit);
        let onto = self.onto;
        match &item.shape {
            Shape::Line(l) => {
                let (a, b) = (onto.of(l.start()), onto.of(l.end()));
                let length = (b.0 - a.0).hypot(b.1 - a.1);
                let fit = self.dashes.fit(item, onto.scale, length);
                self.segment(a, b, fit);
            }
            Shape::Circle(c) => {
                self.arc(item, c.center(), c.radius(), 0.0, std::f64::consts::TAU);
            }
            Shape::Arc(a) => {
                self.arc(item, a.center(), a.radius(), a.start_angle(), a.sweep());
            }
            Shape::Ellipse(e) => self.ellipse(item, e),
            Shape::Spline(s) => self.spline(item, s),
            Shape::Point(p) => self.strokes.dot(onto.of(*p), (1.0, 0.0)),
            Shape::Marker(marker) => self.marker(marker),
            Shape::Placeholder(around) => {
                let corners = around.corners().map(|p| onto.of(p));
                let thin = PlotStroke::new(THINNEST * POINTS_PER_MM, None);
                self.strokes.style(layer, ink, thin);
                self.dashes.of = None;
                self.dashes.glyphs.clear();
                self.dashes.marked.clear();
                self.dashes.pattern = BOX_DASHES.to_vec();
                self.dashes.scale = 1.0;
                for i in 0..4 {
                    let (a, b) = (corners[i], corners[(i + 1) % 4]);
                    let length = (b.0 - a.0).hypot(b.1 - a.1);
                    self.segment(a, b, Some((fit(&BOX_DASHES, 1.0, length), 0.0)));
                }
            }
            _ => {}
        }
    }

    /// A straight piece, its dashes laid as `laid` says: how, and how far
    /// along its curve it starts.
    fn segment(&mut self, a: (f64, f64), b: (f64, f64), laid: Option<(Fit, f64)>) {
        let Some((fit, at)) = laid else {
            if let Some((a, b)) = self.reach.cut(a, b) {
                self.strokes.line(a, b);
            }
            return;
        };
        let way = (b.0 - a.0, b.1 - a.1);
        let mut parts = Vec::new();
        let seen = self.reach.cut(a, b);
        self.dashes
            .split(a, b, at, &fit, seen, |part| parts.push(part));
        for part in parts {
            match part {
                PatternPart::Dash(a, b) => self.strokes.line(a, b),
                PatternPart::Dot(p) => self.strokes.dot(p, way),
                PatternPart::Marker(index, p, tangent) => self.glyph(index, p, tangent),
            }
        }
    }

    /// The shape of the element `index` of the linetype, at `p`.
    fn glyph(&mut self, index: usize, p: (f64, f64), tangent: f64) {
        let found = self.dashes.glyphs.iter().find(|g| g.segment_index == index);
        let Some(glyph) = found.cloned() else { return };
        for (a, b) in glyph_segments(&glyph, p, tangent, self.dashes.scale, false) {
            if let Some((a, b)) = self.reach.cut(a, b) {
                self.strokes.line(a, b);
            }
        }
    }

    /// Straight pieces from point to point, one curve for its dashes.
    fn chain(&mut self, item: &DrawItem, points: &[(f64, f64)]) {
        let long = |w: &[(f64, f64)]| (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1);
        let length = points.windows(2).map(long).sum();
        let laid = self.dashes.fit(item, self.onto.scale, length);
        let mut at = laid.map_or(0.0, |(_, at)| at);
        for w in points.windows(2) {
            if w[0] != w[1] {
                self.segment(w[0], w[1], laid.map(|(fit, _)| (fit, at)));
                at += long(w);
            }
        }
    }

    fn arc(&mut self, item: &DrawItem, center: Point2, radius: f64, start: f64, sweep: f64) {
        let r = radius * self.onto.scale;
        let (cx, cy) = self.onto.of(center);
        let laid = self.dashes.fit(item, self.onto.scale, r * sweep.abs());
        let round = Ends::arc((cx, cy), r);
        if !self.reach.keeps(r) {
            // Seen from so close that its ends are far away: only what is
            // near is drawn, in chords.
            let n = chords(r, sweep);
            let at = |i: usize| {
                let (sin, cos) = (start + sweep * i as f64 / n as f64).sin_cos();
                (cx + r * cos, cy + r * sin)
            };
            let step = r * sweep.abs() / n as f64;
            let mut from = at(0);
            for i in 1..=n {
                let to = at(i);
                let laid = laid.map(|(fit, at)| (fit, at + step * (i - 1) as f64));
                self.segment(from, to, laid);
                from = to;
            }
            return;
        }
        let Some((fit, at)) = laid else {
            return self.strokes.curve(&round, start, sweep);
        };
        // Its dashes, worked out along a straight line as long: each is an
        // arc too.
        let length = r * sweep.abs();
        let (a, b) = ((0.0, 0.0), (length, 0.0));
        let mut parts = Vec::new();
        self.dashes
            .split(a, b, at, &fit, Some((a, b)), |part| parts.push(part));
        let angle = |d: f64| start + sweep * d / length;
        for part in parts {
            match part {
                PatternPart::Dash(from, to) => {
                    let (from, to) = (angle(from.0), angle(to.0));
                    self.strokes.curve(&round, from, to - from);
                }
                PatternPart::Dot(p) => {
                    let (at, way) = round.at(angle(p.0));
                    self.strokes.dot(at, way);
                }
                PatternPart::Marker(index, p, _) => {
                    let (at, way) = round.at(angle(p.0));
                    let way = (way.0 * sweep.signum(), way.1 * sweep.signum());
                    self.glyph(index, at, way.1.atan2(way.0));
                }
            }
        }
    }

    fn ellipse(&mut self, item: &DrawItem, e: &arq_geometry::Ellipse) {
        let scale = self.onto.scale;
        let (major, minor) = (e.major_axis(), e.minor_axis());
        let round = Ends {
            center: self.onto.of(e.center()),
            u: (major.x() * scale, major.y() * scale),
            v: (minor.x() * scale, minor.y() * scale),
        };
        let r = major.length() * scale;
        if self.dashes.pattern.is_empty() && self.reach.keeps(r) {
            return self.strokes.curve(&round, e.start_param(), e.sweep());
        }
        let n = chords(r, e.sweep());
        let point = |i: usize| {
            round
                .at(e.start_param() + e.sweep() * i as f64 / n as f64)
                .0
        };
        let points: Vec<_> = (0..=n).map(point).collect();
        self.chain(item, &points);
    }

    fn spline(&mut self, item: &DrawItem, s: &arq_geometry::Spline) {
        let points: Vec<_> = s.flatten().iter().map(|&p| self.onto.of(p)).collect();
        let near = |p: &(f64, f64)| self.reach.near(*p);
        if !self.dashes.pattern.is_empty() || !points.iter().all(near) {
            return self.chain(item, &points);
        }
        // Exact when it is a cubic without weights, as almost all are; any
        // other in pieces so short that it cannot be told.
        let pieces = if s.degree() <= 3 && s.weights().is_empty() {
            1
        } else {
            8
        };
        let breaks = s.span_breaks();
        for span in breaks.windows(2) {
            let step = (span[1] - span[0]) / f64::from(pieces);
            // A hair inside, where the span's own derivative is.
            let inside = step * 1e-9;
            for i in 0..pieces {
                let from = span[0] + step * f64::from(i);
                let to = if i + 1 == pieces {
                    span[1]
                } else {
                    from + step
                };
                let (a, da) = s.point_and_derivative(from + inside);
                let (b, db) = s.point_and_derivative(to - inside);
                let (a, b) = (self.onto.of(a), self.onto.of(b));
                let third = step * self.onto.scale / 3.0;
                self.strokes.bezier(
                    a,
                    (a.0 + da.x() * third, a.1 + da.y() * third),
                    (b.0 - db.x() * third, b.1 - db.y() * third),
                    b,
                );
            }
        }
        if s.is_closed()
            && let (Some(&first), Some(&last)) = (points.first(), points.last())
        {
            let end = self.onto.of(s.ends().1);
            if first == last && (end.0 - first.0).hypot(end.1 - first.1) > CHORDS {
                self.strokes.line(end, first);
            }
        }
    }

    /// A point in its figure (PDMODE).
    fn marker(&mut self, marker: &arq_core::Marker) {
        let (x, y) = self.onto.of(marker.at);
        let half = match marker.size {
            arq_core::MarkerSize::Units(size) => size / 2.0 * self.onto.scale,
            arq_core::MarkerSize::View(part) => part * self.onto.tall / 2.0,
        };
        let figure = marker.figure();
        let place = |p: [f64; 2]| (x + p[0] * half, y + p[1] * half);
        for (a, b) in figure.strokes {
            if a == b {
                self.strokes.dot(place(a), (1.0, 0.0));
            } else if let Some((a, b)) = self.reach.cut(place(a), place(b)) {
                self.strokes.line(a, b);
            }
        }
        if figure.circle {
            let round = Ends::arc((x, y), half);
            self.strokes.curve(&round, 0.0, std::f64::consts::TAU);
        }
    }
}

impl Dashes {
    /// Takes the linetype `item` is drawn in: its own, or its entity's.
    fn take(&mut self, scene: &Scene, style: &Arc<EntryStyle>, item: &DrawItem, unit: f64) {
        let of = match &item.linetype {
            Some(own) => Arc::as_ptr(own).addr(),
            None => Arc::as_ptr(style).addr(),
        };
        if self.of == Some(of) {
            return;
        }
        self.of = Some(of);
        self.pattern.clear();
        self.glyphs.clear();
        self.marked.clear();
        let plotted = match item.linetype.as_deref() {
            Some(own) => own.plotted.as_deref(),
            None => style.plotted.as_deref(),
        };
        // A table's own linetype is as long on any paper, at any scale.
        if let Some(dashes) = plotted.and_then(PlotLine::dashes) {
            self.scale = POINTS_PER_MM;
            if !dashes.is_empty() && !too_fine(&dashes, self.scale / DOT) {
                self.pattern = dashes;
            }
            return;
        }
        let glyphs;
        let (pattern, scale, glyphs) = match item.linetype.as_deref() {
            Some(own) => {
                let (pattern, scale, found) = scene.item_linetype(own);
                glyphs = found;
                (pattern, scale, &glyphs)
            }
            None => (&*style.pattern, style.scale, &style.complex_glyphs),
        };
        self.scale = scale * unit;
        // Too fine for a printer: drawn whole, as on screen from far.
        if !pattern.is_empty() && !too_fine(pattern, self.scale / DOT) {
            self.pattern.extend_from_slice(pattern);
            self.glyphs.extend_from_slice(glyphs);
            self.marked.extend(glyphs.iter().map(|g| g.segment_index));
        }
    }

    /// How the pattern is laid on `item`, `length` points long, or on the
    /// curve it is a part of, and how far along that it starts; `None`
    /// without a pattern.
    fn fit(&self, item: &DrawItem, scale: f64, length: f64) -> Option<(Fit, f64)> {
        if self.pattern.is_empty() {
            return None;
        }
        Some(match item.run.as_deref() {
            Some(part) => (
                fit(&self.pattern, self.scale, part.length * scale),
                part.from * scale,
            ),
            None => (fit(&self.pattern, self.scale, length), 0.0),
        })
    }

    fn split(
        &self,
        a: (f64, f64),
        b: (f64, f64),
        at: f64,
        fit: &Fit,
        seen: Option<((f64, f64), (f64, f64))>,
        emit: impl FnMut(PatternPart),
    ) {
        split_fitted(
            a,
            b,
            at,
            fit,
            &self.pattern,
            self.scale,
            seen,
            &self.marked,
            emit,
        );
    }
}

/// In how many chords an arc of `radius` points is cut.
fn chords(radius: f64, sweep: f64) -> usize {
    let step = 2.0 * (1.0 - (CHORDS / radius).min(1.0)).acos();
    ((sweep.abs() / step).ceil() as usize).clamp(8, 1 << 17)
}

/// The part of `a`–`b` in the box `within`.
pub(crate) fn cut(
    a: (f64, f64),
    b: (f64, f64),
    within: [f64; 4],
) -> Option<((f64, f64), (f64, f64))> {
    clip(a, b, within[0], within[1], within[2], within[3])
}

#[cfg(test)]
#[path = "plot_tests.rs"]
pub(crate) mod tests;
