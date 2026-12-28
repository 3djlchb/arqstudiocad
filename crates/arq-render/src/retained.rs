//! The drawing kept on the GPU (ADR 0034 D2): a scene's segments in world
//! coordinates, so that panning and zooming change only the camera.
//!
//! The geometry covers a *region* around the view: the view and four more
//! on each side. It is clipped to that region in `f64` and kept relative to
//! the region's center, so its `f32` coordinates stay small. Survey
//! coordinates keep their precision, and a long line seen a million times
//! closer has no endpoint millions of pixels away to round. Arcs are
//! flattened for a *band* of zoom, finely enough for twice the scale built
//! for. The geometry is built again when the scene changes, the background
//! changes, the zoom leaves the band (a factor of two either way), or the
//! view leaves the region.
//!
//! Colors, the arc rule, points and dashes are the CPU rasterizer's, so
//! both draw the same thing (ADR 0013 D5.8).

use arq_core::Shape;
use arq_geometry::{Bounds2, HatchArea, HatchGradient, Point2, Tolerance};

use crate::camera::Camera;
use crate::lineweights::stroke_pixels;
use crate::patterns::{contour, contour_of};
use crate::raster::{ARC_TOLERANCE_PX, POINT_PX, Style, alpha, clip, clip_polygon, contains, ink};
use crate::scene::{Scene, shape_bounds};
use crate::shading::{Shading, mix};

/// How many views the region reaches beyond the view on each side.
const REGION_VIEWS: f64 = 4.0;
/// The zoom may change by this factor either way before arcs are
/// flattened again.
const BAND: f64 = 2.0;
/// `along` of a solid segment: not dashed.
pub(crate) const SOLID: f32 = -1.0;
/// `along` of a wide stroke, solid too: its offsets are drawn wider or
/// thinner as the paper of a sheet is zoomed.
pub(crate) const WIDE: f32 = -2.0;
/// Runs are counted up to this, then from 1 again: every key below 2^24,
/// exact as a depth (ADR 0048 D3).
pub(crate) const RUNS: u32 = (1 << 24) - 1;

/// One vertex of a line, as the GPU reads it.
#[derive(Clone, Copy, Debug, PartialEq)]
#[repr(C)]
pub(crate) struct Vertex {
    /// World position relative to the region's center.
    pub(crate) at: [f32; 2],
    /// Added on screen after the camera, in pixels (y down): a point's
    /// cross.
    pub(crate) offset: [f32; 2],
    /// World distance from the segment's start, for dashes; [`SOLID`] when
    /// not dashed.
    pub(crate) along: f32,
    /// The color, its alpha the opacity (ADR 0048 D3).
    pub(crate) rgba: [u8; 4],
    /// The key of the run it belongs to, when translucent colors are
    /// drawn: each pixel is blended once a key (ADR 0048 D3). A run is an
    /// entity's in one color, its fills and strokes alike. 0 otherwise.
    pub(crate) key: u32,
}

/// What the geometry was built for.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Key {
    revision: u64,
    background: [u8; 3],
    /// How lineweights were shown, or not (ADR 0047). On the paper of a
    /// sheet they serve other scales too: see [`Retained::widths`].
    lineweights: Option<crate::LineweightDisplay>,
    /// Whether transparency was shown (ADR 0048).
    transparency: bool,
    /// How much longer the linetypes were drawn (PSLTSCALE).
    linetypes: f64,
    /// The scale arcs were flattened for.
    scale: f64,
    region: Bounds2,
    /// The view's height in pixels, when points are drawn by it (PDSIZE 0
    /// or below, ADR 0066 D1): a view of another height builds again.
    height: Option<u32>,
}

/// Strokes a pixel wide, in the lists the GPU draws them from.
#[derive(Clone, Debug, Default)]
pub(crate) struct Strokes {
    /// Line-list vertices: two per segment.
    pub(crate) lines: Vec<Vertex>,
    /// Point-list vertices: see [`Retained::dots`].
    pub(crate) dots: Vec<Vertex>,
    /// Point-list vertices: see [`Retained::ends`].
    pub(crate) ends: Vec<Vertex>,
}

/// A scene's segments around a view, relative to the region's center.
#[derive(Clone, Debug)]
pub(crate) struct Retained {
    key: Key,
    /// The region's center, in world coordinates.
    pub(crate) origin: (f64, f64),
    /// Triangle-list vertices: three per filled triangle, clipped to the
    /// region, drawn under the lines (ADR 0038); then six per wide stroke
    /// (ADR 0047 D4), over the fills and under the one-pixel lines.
    pub(crate) triangles: Vec<Vertex>,
    /// How many of `triangles` are the fills': the rest are wide strokes.
    pub(crate) fills: usize,
    /// The solid hatches' outlines (ADR 0070 D3): over the fills, under
    /// every other stroke.
    pub(crate) contours: Strokes,
    /// The entries with a hatch's pattern in the region, by their place in
    /// the scene: [`crate::retained_patterns`] keeps their strokes.
    pub(crate) hatched: Vec<usize>,
    /// Line-list vertices: two per segment.
    pub(crate) vertices: Vec<Vertex>,
    /// Point-list vertices: one pixel for each line that can be shorter than
    /// a pixel within the band, and each circle or arc smaller than one. A
    /// line that short makes no fragment on the GPU, while the CPU still
    /// shows it as a dot.
    pub(crate) dots: Vec<Vertex>,
    /// Point-list vertices: the ends of each line and arc. Without
    /// multisampling a line leaves out its last pixel (the diamond-exit
    /// rule), which the CPU draws; the joints between an arc's chords need
    /// none, the next chord draws them.
    pub(crate) ends: Vec<Vertex>,
    /// On the paper of a sheet, the lineweights drawn, each once: another
    /// scale is served while the same ones are wider than a pixel.
    weights: Vec<arq_core::Lineweight>,
    /// Whether some color is translucent: then each vertex has its key, and
    /// the GPU blends and keeps the keys in its depth (ADR 0048 D3).
    pub(crate) translucent: bool,
}

impl Retained {
    /// The geometry of `scene` around what `camera` shows, in `style`'s
    /// colors. `None` when the camera shows nothing finite.
    pub(crate) fn build(scene: &Scene, camera: &Camera, style: Style) -> Option<Self> {
        let view = camera.visible()?;
        let region = around(view)?;
        let center = region.center();
        let key = Key {
            revision: scene.revision(),
            background: style.background,
            lineweights: style.lineweights,
            transparency: style.transparency,
            linetypes: style.linetypes,
            scale: camera.scale(),
            region,
            height: None,
        };
        let translucent = scene.translucent(style.transparency);
        let mut builder = Builder::new(
            (center.x(), center.y()),
            region,
            camera.whole_height(),
            (camera.scale() / BAND, camera.scale() * BAND),
        );
        let mut hatched = Vec::new();
        let on_paper = style.lineweights.is_some_and(|d| d.paper);
        let mut weights = Vec::new();
        let mut runs = 0;
        let tol = Tolerance::default();
        for (index, entry) in scene.entries().iter().enumerate() {
            if !entry.bounds().is_some_and(|b| b.intersects(region, tol)) {
                continue;
            }
            // As the CPU: an entry seen whole, or of one shape, is not boxed
            // shape by shape.
            let whole =
                entry.items.len() == 1 || entry.bounds().is_some_and(|b| contains(region, b));
            builder.set_linetype(
                &entry.style.pattern,
                entry.style.scale * style.linetypes,
                &entry.style.complex_glyphs,
                camera.scale(),
            );
            // Each entity blends on its own, opaque ones too: with keys in
            // the depth, every fragment of a run is tested, and a pixel an
            // opaque entity painted must not stop the next one.
            let mut last_rgba = None;
            let mut current: Option<&arq_core::LineStyle> = None;
            for item in &entry.items {
                if !(whole || shape_bounds(&item.shape).intersects(region, tol)) {
                    continue;
                }
                let lineweight = item
                    .linetype
                    .as_deref()
                    .map_or(entry.style.lineweight, |l| l.lineweight);
                if on_paper && weights.last() != Some(&lineweight) && !weights.contains(&lineweight)
                {
                    weights.push(lineweight);
                }
                match item.shape {
                    Shape::Edge(_) => continue,
                    Shape::Pattern(_) => {
                        if hatched.last() != Some(&index) {
                            hatched.push(index);
                        }
                        continue;
                    }
                    _ => {}
                }
                if item.linetype.as_deref() != current {
                    current = item.linetype.as_deref();
                    match current {
                        Some(own) => {
                            let (pattern, scale, glyphs) = scene.item_linetype(own);
                            let scale = scale * style.linetypes;
                            builder.set_linetype(pattern, scale, &glyphs, camera.scale());
                        }
                        None => builder.set_linetype(
                            &entry.style.pattern,
                            entry.style.scale * style.linetypes,
                            &entry.style.complex_glyphs,
                            camera.scale(),
                        ),
                    }
                }
                // As the CPU: a placeholder's dashes and a point's cross
                // stay one pixel wide (ADR 0047 D4).
                let px = match item.shape {
                    Shape::Placeholder(_) | Shape::Point(_) | Shape::Marker(_) => 1,
                    _ => stroke_pixels(style.lineweights, lineweight),
                };
                builder.width = (px > 1).then_some(px as f32);
                let [r, g, b] = ink(item.color, style.background);
                let opacity = if translucent {
                    let transparency = item
                        .linetype
                        .as_deref()
                        .map_or(entry.style.transparency, |l| l.transparency);
                    alpha(transparency.seen(style.transparency))
                } else {
                    255
                };
                builder.rgba = [r, g, b, opacity];
                if let Shape::Gradient(fill) = &item.shape {
                    builder.ends = fill.colors.map(|c| ink(c, style.background));
                    // A run of its own: what overlaps it in its entity is
                    // seldom of its colors.
                    last_rgba = None;
                }
                if translucent && last_rgba != Some(builder.rgba) {
                    last_rgba = Some(builder.rgba);
                    runs = if runs >= RUNS { 1 } else { runs + 1 };
                    builder.run = runs;
                }
                builder.add(&item.shape, item.run.as_deref().copied());
                if matches!(item.shape, Shape::Gradient(_)) {
                    last_rgba = None;
                }
            }
        }
        let mut triangles = builder.triangles;
        let fills = triangles.len();
        triangles.append(&mut builder.wide);
        let key = Key {
            height: builder.view_sized.then_some(builder.height),
            ..key
        };
        Some(Self {
            key,
            origin: builder.origin,
            triangles,
            fills,
            contours: builder.contours,
            hatched,
            vertices: builder.strokes.lines,
            dots: builder.strokes.dots,
            ends: builder.strokes.ends,
            weights,
            translucent,
        })
    }

    /// Whether this geometry still serves `scene` seen through `camera`.
    pub(crate) fn serves(&self, scene: &Scene, camera: &Camera, style: Style) -> bool {
        let key = &self.key;
        let scale = camera.scale();
        key.revision == scene.revision()
            && key.background == style.background
            && self.serves_widths(style)
            && key.transparency == style.transparency
            && key.linetypes == style.linetypes
            && scale <= key.scale * BAND
            && scale >= key.scale / BAND
            && camera
                .visible()
                .is_some_and(|view| contains(key.region, view))
            && key.height.is_none_or(|h| h == camera.whole_height())
    }

    /// Whether the lineweights are drawn as `style` shows them: as they
    /// were built, or, on the paper of a sheet, wider or thinner alike.
    fn serves_widths(&self, style: Style) -> bool {
        match (self.key.lineweights, style.lineweights) {
            (Some(built), Some(shown)) if built.paper && shown.paper => {
                built.default_mm == shown.default_mm
                    && self
                        .weights
                        .iter()
                        .all(|&w| (built.pixels(w) > 1) == (shown.pixels(w) > 1))
            }
            (built, shown) => built == shown,
        }
    }

    /// How much wider than they were built the wide strokes are drawn.
    pub(crate) fn widths(&self, style: Style) -> f32 {
        match (self.key.lineweights, style.lineweights) {
            (Some(built), Some(shown)) if shown.paper => (shown.scale / built.scale) as f32,
            _ => 1.0,
        }
    }

    /// How the lineweights were shown when it was built.
    pub(crate) fn lineweights(&self) -> Option<crate::LineweightDisplay> {
        self.key.lineweights
    }

    /// The camera's center relative to the region's center.
    pub(crate) fn center(&self, camera: &Camera) -> (f64, f64) {
        let (x, y) = camera.center();
        (x - self.origin.0, y - self.origin.1)
    }
}

/// The view and [`REGION_VIEWS`] more on each side.
fn around(view: Bounds2) -> Option<Bounds2> {
    let (w, h) = (view.width(), view.height());
    view.expanded(REGION_VIEWS * w.max(h)).ok()
}

/// The geometry in the making.
pub(crate) struct Builder {
    origin: (f64, f64),
    region: Bounds2,
    /// The view's height in pixels, for points drawn by it.
    height: u32,
    /// Whether some point was drawn by the view's height.
    view_sized: bool,
    /// Arcs are flattened for this scale, the band's finest.
    fine_scale: f64,
    /// The band's smallest scale, where segments are shortest on screen.
    coarse_scale: f64,
    pub(crate) rgba: [u8; 4],
    linetype: Vec<f64>,
    linetype_scale: f64,
    complex_glyphs: Vec<std::sync::Arc<super::linetype::ComplexGlyph>>,
    marker_indices: Vec<usize>,
    /// The pattern's fit on the curve being drawn, and how far along it the
    /// next segment starts, in drawing units; None: drawn solid.
    fit: Option<super::linetype::Fit>,
    run_at: f64,
    pub(crate) triangles: Vec<Vertex>,
    /// The wide strokes' triangles, drawn after the fills (ADR 0047 D4).
    pub(crate) wide: Vec<Vertex>,
    /// The width of the strokes being added, in pixels, when wider than one.
    pub(crate) width: Option<f32>,
    pub(crate) strokes: Strokes,
    /// The solid hatches' outlines.
    contours: Strokes,
    /// The colors of the gradient being added, and how they lie, in drawing
    /// units; None: in one color.
    ends: [[u8; 3]; 2],
    shading: Option<Shading>,
    /// The run what is added belongs to, when translucent colors are drawn.
    pub(crate) run: u32,
}

impl Builder {
    /// For the geometry in `region`, relative to `origin`, seen at any scale
    /// from the first of `scales` to the second in a view `height` pixels
    /// high.
    pub(crate) fn new(
        origin: (f64, f64),
        region: Bounds2,
        height: u32,
        (coarse_scale, fine_scale): (f64, f64),
    ) -> Self {
        Self {
            origin,
            region,
            height,
            view_sized: false,
            fine_scale,
            coarse_scale,
            rgba: [0, 0, 0, 255],
            linetype: Vec::new(),
            linetype_scale: 1.0,
            complex_glyphs: Vec::new(),
            marker_indices: Vec::new(),
            fit: None,
            run_at: 0.0,
            triangles: Vec::new(),
            wide: Vec::new(),
            width: None,
            strokes: Strokes::default(),
            contours: Strokes::default(),
            ends: [[0; 3]; 2],
            shading: None,
            run: 0,
        }
    }

    /// Draws what follows with `pattern` at `scale` (world units), its
    /// shapes `glyphs`; continuous when too fine to show at `px_per_unit`,
    /// as the CPU draws it. Its phase starts over.
    fn set_linetype(
        &mut self,
        pattern: &[f64],
        scale: f64,
        glyphs: &[std::sync::Arc<super::linetype::ComplexGlyph>],
        px_per_unit: f64,
    ) {
        self.linetype.clear();
        self.complex_glyphs.clear();
        if !super::linetype::too_fine(pattern, scale * px_per_unit) {
            self.linetype.extend_from_slice(pattern);
            self.complex_glyphs.extend_from_slice(glyphs);
        }
        self.linetype_scale = scale;
        self.marker_indices = self
            .complex_glyphs
            .iter()
            .map(|glyph| glyph.segment_index)
            .collect();
        self.fit = None;
    }

    /// Lays the pattern held on a curve `length` long, the next segment
    /// `from` along it: each curve's pattern its own, fitted to its ends,
    /// as the CPU lays it.
    /// The length is only measured for a pattern: most lines have none.
    fn begin_run(&mut self, length: impl FnOnce() -> f64, from: f64) {
        self.fit = (!self.linetype.is_empty())
            .then(|| super::linetype::fit(&self.linetype, self.linetype_scale, length()));
        self.run_at = from;
    }

    /// `shape`, its pattern fitted to it, or to the curve `run` says it is
    /// part of.
    fn add(&mut self, shape: &Shape, run: Option<arq_core::RunPart>) {
        // A point's cross, a placeholder's box: solid.
        self.fit = None;
        match *shape {
            Shape::Line(l) => {
                match run {
                    Some(part) => self.begin_run(|| part.length, part.from),
                    None => self.begin_run(|| l.length(), 0.0),
                }
                self.draw(shape);
            }
            Shape::Circle(c) => {
                if !self.linetype.is_empty()
                    && let Some(length) = self.arc_length(c.radius(), std::f64::consts::TAU)
                {
                    self.begin_run(|| length, 0.0);
                }
                self.draw(shape);
            }
            Shape::Arc(a) => {
                match run {
                    Some(part) => self.begin_run(|| part.length, part.from),
                    None if !self.linetype.is_empty() => {
                        if let Some(length) = self.arc_length(a.radius(), a.sweep()) {
                            self.begin_run(|| length, 0.0);
                        }
                    }
                    None => {}
                }
                self.draw(shape);
            }
            Shape::Ellipse(e) => self.chords(&e.flatten()),
            Shape::Spline(ref s) => self.chords(s.flatten()),
            _ => self.draw(shape),
        }
    }

    /// A curve by its points, chord by chord, each as the line it used to
    /// be (ADR 0040, ADR 0042), its pattern fitted to it whole.
    fn chords(&mut self, points: &[Point2]) {
        self.begin_run(
            || points.windows(2).map(|w| w[0].distance_to(w[1])).sum(),
            0.0,
        );
        for w in points.windows(2) {
            if let Ok(chord) = arq_geometry::Line::new(w[0], w[1]) {
                self.draw(&Shape::Line(chord));
            }
        }
    }

    /// How many chords an arc of `radius` and `sweep` is drawn with; None
    /// when it is smaller than a pixel and drawn with none.
    fn arc_chords(&self, radius: f64, sweep: f64) -> Option<usize> {
        let r_px = radius * self.fine_scale;
        if r_px < 0.5 {
            return None;
        }
        // Largest angle step whose chord stays within the tolerance.
        let step = 2.0 * (1.0 - (ARC_TOLERANCE_PX / r_px).min(1.0)).acos();
        Some(((sweep / step).ceil() as usize).clamp(2, 4096))
    }

    /// The length of the chords an arc is drawn with, which its pattern is
    /// fitted to.
    fn arc_length(&self, radius: f64, sweep: f64) -> Option<f64> {
        let n = self.arc_chords(radius, sweep)? as f64;
        Some(n * 2.0 * radius * (sweep.abs() / (2.0 * n)).sin())
    }

    fn draw(&mut self, shape: &Shape) {
        match *shape {
            Shape::Line(l) => {
                self.segment(l.start(), l.end(), false);
                if self.linetype.is_empty() {
                    self.dot_if_tiny(l.start(), l.end());
                    self.end(l.start());
                    self.end(l.end());
                }
            }
            Shape::Circle(c) => self.arc(c.center(), c.radius(), 0.0, std::f64::consts::TAU),
            Shape::Arc(a) => self.arc(a.center(), a.radius(), a.start_angle(), a.sweep()),
            Shape::Point(p) => {
                let d = POINT_PX as f32;
                self.mark(p, [-d, 0.0], [d, 0.0]);
                self.mark(p, [0.0, -d], [0.0, d]);
            }
            Shape::Marker(ref m) => self.marker(m),
            // A text's letters come as lines; its box only picks it.
            Shape::Text(_) => {}
            Shape::Placeholder(b) => {
                let [p0, p1, p2, p3] = b.corners();
                self.segment(p0, p1, true);
                self.segment(p1, p2, true);
                self.segment(p2, p3, true);
                self.segment(p3, p0, true);
            }
            Shape::Triangle(t) => self.triangle(t),
            Shape::Fill(ref area) => self.solid(area, None),
            Shape::Gradient(ref fill) => self.solid(fill.gradient.area(), Some(&fill.gradient)),
            // Not drawn; and kept apart, in `retained_patterns`.
            Shape::Edge(_) | Shape::Pattern(_) => {}
            // Chord by chord (ADR 0040, ADR 0042), laid by `add`.
            Shape::Ellipse(e) => self.chords(&e.flatten()),
            Shape::Spline(ref s) => self.chords(s.flatten()),
        }
    }

    /// A solid hatch, or a gradient: its triangles, and its outline a pixel
    /// wide.
    fn solid(&mut self, area: &HatchArea, gradient: Option<&HatchGradient>) {
        let error = ARC_TOLERANCE_PX / self.fine_scale;
        let ends = self.ends;
        let shaded = gradient.map(|g| g.shaded(error));
        if let Some(shaded) = shaded {
            for t in &shaded.triangles {
                self.shading = Some(Shading::across(
                    t.corners.map(|p| (p.x(), p.y())),
                    t.shades.map(|s| mix(ends, s)),
                ));
                self.triangle(t.corners);
            }
        } else {
            for &t in &area.filled(error).triangles {
                self.triangle(t);
            }
        }
        let drawing = std::mem::replace(&mut self.strokes, std::mem::take(&mut self.contours));
        let width = self.width.take();
        let bounds = area.bounds();
        // Smaller than a pixel within the band: one dot, as an arc's.
        let extent = bounds.width().max(bounds.height());
        if extent * self.coarse_scale < 1.0
            && self
                .region
                .contains_point(bounds.center(), Tolerance::default())
        {
            let center = bounds.center();
            self.shading = gradient.map(|g| Shading::flat(mix(ends, g.shade(center))));
            self.dot((center.x(), center.y()));
        }
        if extent * self.fine_scale >= 1.0 {
            let least = 1.0 / self.fine_scale;
            match shaded {
                None => {
                    for outline in &area.filled(error).outlines {
                        for (a, b) in contour(outline, least) {
                            self.segment(a, b, false);
                        }
                    }
                }
                Some(shaded) => {
                    for outline in &shaded.outlines {
                        for (a, b) in contour_of(outline, |corner| corner.0, least) {
                            self.shading = Some(Shading::along(
                                (a.0.x(), a.0.y()),
                                (b.0.x(), b.0.y()),
                                [a, b].map(|(_, shade)| mix(ends, shade)),
                            ));
                            self.segment(a.0, b.0, false);
                        }
                    }
                }
            }
        }
        self.shading = None;
        self.width = width;
        self.contours = std::mem::replace(&mut self.strokes, drawing);
    }

    /// A stroke of a pattern, already within the region.
    pub(crate) fn dash(&mut self, a: Point2, b: Point2) {
        self.push_clipped_segment(a, b, false);
        self.dot_if_tiny(a, b);
        self.end(a);
        self.end(b);
    }

    /// A filled triangle, clipped to the region in `f64` as the lines are,
    /// so no corner lies far from the region's center in `f32`.
    pub(crate) fn triangle(&mut self, t: [Point2; 3]) {
        let (min, max) = (self.region.min(), self.region.max());
        let corners = t.map(|p| (p.x(), p.y()));
        let kept = clip_polygon(&corners, min.x(), min.y(), max.x(), max.y());
        for i in 1..kept.len().saturating_sub(1) {
            for at in [kept[0], kept[i], kept[i + 1]] {
                let vertex = self.vertex(at, [0.0, 0.0], SOLID);
                self.triangles.push(vertex);
            }
        }
    }

    /// An arc as a polyline fine enough for the band's largest scale, or a
    /// dot when it is smaller than a pixel there, as the CPU draws it.
    fn arc(&mut self, center: Point2, radius: f64, start: f64, sweep: f64) {
        // Smaller than a pixel within the band: one dot, as the CPU's
        // faint smudge; never a dot per chord, which would light the whole
        // neighbourhood of a drawing full of small circles.
        if 2.0 * radius * self.coarse_scale < 1.0
            && self.region.contains_point(center, Tolerance::default())
        {
            self.dot((center.x(), center.y()));
        }
        let Some(n) = self.arc_chords(radius, sweep) else {
            return;
        };
        let (cx, cy) = (center.x(), center.y());
        let point = |i: usize| {
            let a = start + sweep * (i as f64) / (n as f64);
            Point2::new(cx + radius * a.cos(), cy + radius * a.sin()).ok()
        };
        let mut previous = point(0);
        for i in 1..=n {
            let next = point(i);
            if let (Some(a), Some(b)) = (previous, next) {
                self.segment(a, b, false);
            }
            previous = next;
        }
        // A circle has no ends; an arc, its first and last points.
        if sweep < std::f64::consts::TAU {
            for p in [point(0), point(n)].into_iter().flatten() {
                self.end(p);
            }
        }
    }

    /// A segment clipped to the region in `f64`.
    fn segment(&mut self, a: Point2, b: Point2, dashed: bool) {
        let (min, max) = (self.region.min(), self.region.max());
        let clipped = clip(
            (a.x(), a.y()),
            (b.x(), b.y()),
            min.x(),
            min.y(),
            max.x(),
            max.y(),
        );
        if let Some(fit) = self.fit.filter(|_| !dashed && !self.linetype.is_empty()) {
            let mut parts = Vec::new();
            super::linetype::split_fitted(
                (a.x(), a.y()),
                (b.x(), b.y()),
                self.run_at,
                &fit,
                &self.linetype,
                self.linetype_scale,
                clipped,
                &self.marker_indices,
                |part| parts.push(part),
            );
            self.run_at += a.distance_to(b);
            for part in parts {
                match part {
                    super::linetype::PatternPart::Dash(start, end) => {
                        if let (Ok(start), Ok(end)) =
                            (Point2::new(start.0, start.1), Point2::new(end.0, end.1))
                        {
                            self.push_clipped_segment(start, end, false);
                            self.dot_if_tiny(start, end);
                            self.end(start);
                            self.end(end);
                        }
                    }
                    super::linetype::PatternPart::Dot(point) => {
                        if let Ok(point) = Point2::new(point.0, point.1) {
                            self.dot((point.x(), point.y()));
                        }
                    }
                    super::linetype::PatternPart::Marker(index, point, tangent) => {
                        // A complex linetype's shapes stay one pixel wide,
                        // as AutoCAD draws them (ADR 0047 D4).
                        let width = self.width.take();
                        if let Some(glyph) = self
                            .complex_glyphs
                            .iter()
                            .find(|glyph| glyph.segment_index == index)
                        {
                            for (start, end) in super::linetype::glyph_segments(
                                glyph,
                                point,
                                tangent,
                                self.linetype_scale,
                                false,
                            ) {
                                let visible = clip(start, end, min.x(), min.y(), max.x(), max.y());
                                if let Some((a, b)) = visible
                                    && let (Ok(a), Ok(b)) =
                                        (Point2::new(a.0, a.1), Point2::new(b.0, b.1))
                                {
                                    self.push_clipped_segment(a, b, false);
                                    self.dot_if_tiny(a, b);
                                    self.end(a);
                                    self.end(b);
                                }
                            }
                        }
                        self.width = width;
                    }
                }
            }
            return;
        }
        let Some((a, b)) = clipped else { return };
        self.push_clipped_segment(
            Point2::new(a.0, a.1).expect("clipped finite point"),
            Point2::new(b.0, b.1).expect("clipped finite point"),
            dashed,
        );
    }

    fn push_clipped_segment(&mut self, a: Point2, b: Point2, dashed: bool) {
        if let Some(width) = self.width
            && !dashed
        {
            let direction = (b.x() - a.x(), a.y() - b.y()); // on screen, y down
            self.wide_quad((a.x(), a.y()), (b.x(), b.y()), direction, width, 0.0);
            return;
        }
        // Only a dashed segment needs its length, a square root.
        let (start, end) = if dashed {
            (0.0, a.distance_to(b) as f32)
        } else {
            (SOLID, SOLID)
        };
        self.push((a.x(), a.y()), [0.0, 0.0], start);
        self.push((b.x(), b.y()), [0.0, 0.0], end);
    }

    /// A wide stroke from `a` to `b` (world), `direction` its direction on
    /// screen: two triangles, their corners offset on screen, so the stroke
    /// keeps its width in pixels at any zoom. `reach` lengthens it at each
    /// end, in pixels: half a pixel for a dot, as the CPU's.
    fn wide_quad(
        &mut self,
        a: (f64, f64),
        b: (f64, f64),
        direction: (f64, f64),
        width: f32,
        reach: f32,
    ) {
        let [s0, s1, e0, e1] = crate::lineweights::corner_offsets(direction, width);
        let length = direction.0.hypot(direction.1);
        let (ux, uy) = if length > 0.0 && length.is_finite() {
            ((direction.0 / length) as f32, (direction.1 / length) as f32)
        } else {
            (1.0, 0.0)
        };
        let out = |o: [f32; 2], sign: f32| [o[0] + sign * reach * ux, o[1] + sign * reach * uy];
        let corners = [
            self.vertex(a, out(s0, -1.0), WIDE),
            self.vertex(a, out(s1, -1.0), WIDE),
            self.vertex(b, out(e0, 1.0), WIDE),
            self.vertex(b, out(e1, 1.0), WIDE),
        ];
        for i in [0, 1, 2, 0, 2, 3] {
            self.wide.push(corners[i]);
        }
    }

    /// A dot at the middle of a line that can be shorter than a pixel
    /// within the band, when that middle is in the region.
    fn dot_if_tiny(&mut self, a: Point2, b: Point2) {
        if self.width.is_some() {
            return; // a wide stroke is never thinner than its width
        }
        // Shorter than a pixel, squared: no square root for each line.
        let (dx, dy) = (b.x() - a.x(), b.y() - a.y());
        let tiny = (dx * dx + dy * dy) * (self.coarse_scale * self.coarse_scale) < 1.0;
        if !tiny {
            return;
        }
        let mid = Point2::new((a.x() + b.x()) / 2.0, (a.y() + b.y()) / 2.0);
        if let Ok(mid) = mid
            && self.region.contains_point(mid, Tolerance::default())
        {
            self.dot((mid.x(), mid.y()));
        }
    }

    /// An end of a line or an arc, when it is in the region.
    fn end(&mut self, p: Point2) {
        if self.width.is_none() && self.region.contains_point(p, Tolerance::default()) {
            let vertex = self.vertex((p.x(), p.y()), [0.0, 0.0], SOLID);
            self.strokes.ends.push(vertex);
        }
    }

    /// One pixel at `p`; a square as wide as a wide stroke, as the CPU
    /// draws a dot: a pixel-long stroke.
    pub(crate) fn dot(&mut self, (x, y): (f64, f64)) {
        if let Some(width) = self.width {
            self.wide_quad((x, y), (x, y), (1.0, 0.0), width, 0.5);
            return;
        }
        let vertex = self.vertex((x, y), [0.0, 0.0], SOLID);
        self.strokes.dots.push(vertex);
    }

    /// A short mark of fixed size on screen at `p`: a point's arm.
    /// A point with the drawing's point style (ADR 0066 D1), solid: in
    /// drawing units a figure in the world, which zooms with it; by the
    /// view a figure in pixels, built for the view's height ([`Key`]).
    fn marker(&mut self, m: &arq_core::Marker) {
        let lines = crate::markers::figure_lines(m.mode);
        match m.size {
            arq_core::MarkerSize::Units(size) => {
                let half = size / 2.0;
                for line in lines {
                    if let [_] = line.as_slice() {
                        self.mark(m.at, [-0.5, 0.0], [0.5, 0.0]);
                        continue;
                    }
                    let world: Vec<Point2> = line
                        .iter()
                        .filter_map(|p| {
                            Point2::new(m.at.x() + p[0] * half, m.at.y() + p[1] * half).ok()
                        })
                        .collect();
                    for w in world.windows(2) {
                        self.segment(w[0], w[1], false);
                    }
                }
            }
            arq_core::MarkerSize::View(part) => {
                let half = (part * f64::from(self.height) / 2.0) as f32;
                for line in lines {
                    if let [_] = line.as_slice() {
                        self.mark(m.at, [-0.5, 0.0], [0.5, 0.0]);
                        continue;
                    }
                    let px: Vec<[f32; 2]> = line
                        .iter()
                        .map(|p| [p[0] as f32 * half, -(p[1] as f32) * half])
                        .collect();
                    for w in px.windows(2) {
                        self.mark(m.at, w[0], w[1]);
                    }
                }
                self.view_sized = true;
            }
        }
    }

    fn mark(&mut self, p: Point2, from: [f32; 2], to: [f32; 2]) {
        if !self.region.contains_point(p, Tolerance::default()) {
            return;
        }
        self.push((p.x(), p.y()), from, SOLID);
        self.push((p.x(), p.y()), to, SOLID);
    }

    fn push(&mut self, at: (f64, f64), offset: [f32; 2], along: f32) {
        let vertex = self.vertex(at, offset, along);
        self.strokes.lines.push(vertex);
    }

    fn vertex(&self, (x, y): (f64, f64), offset: [f32; 2], along: f32) -> Vertex {
        Vertex {
            at: [(x - self.origin.0) as f32, (y - self.origin.1) as f32],
            offset,
            along,
            rgba: match &self.shading {
                Some(shading) => {
                    let [r, g, b] = shading.rgb(x, y);
                    [r, g, b, self.rgba[3]]
                }
                None => self.rgba,
            },
            key: self.run,
        }
    }
}

#[cfg(test)]
#[path = "retained_tests.rs"]
mod tests;
