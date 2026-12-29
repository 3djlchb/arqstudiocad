//! A layout's sheet (ADR 0072 D3, D4, D10): the paper, its printable area,
//! what every viewport on it shows of the model at its own scale, and over
//! them the paper's own objects.
//!
//! A sheet is several scenes: the paper's, and one of the model for each
//! different way its viewports see it (direction, turn, visual style and
//! layers), which the viewports alike share. Seen through the sheet's
//! camera it becomes a [`SheetFrame`], what the CPU and the GPU both paint:
//! each scene with the camera, the place in the picture and the outline it
//! is seen through, worked out once for both.

use std::sync::Arc;

use arq_core::{CadChangeSet, Document, LayoutId, LayoutViewport, Page, PlotStyleTable, Sight};
use arq_geometry::{Bounds2, HatchArea, Point2};

use crate::camera::Camera;
use crate::linetype::ComplexGlyph;
use crate::lineweights::LineweightDisplay;
use crate::overlay::OverlayItem;
use crate::raster::{Image, Style, paint_sheet};
use crate::scene::Scene;
use crate::view::View;
use crate::visual_style::VisualStyle;

/// The dashes of the printable area's edge, in logical pixels: on and off.
const MARGIN_DASH: [f64; 2] = [6.0, 4.0];
/// How far the paper's shadow falls, in logical pixels.
const SHADOW: f64 = 4.0;

/// What is around the sheet, and what of the sheet itself is marked.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Desk {
    /// The color around the paper.
    pub background: [u8; 3],
    /// The paper's own color: the style's color 7 is told by it.
    pub paper: [u8; 3],
    /// Whether the paper is shown: else all is of the paper's color.
    pub shown: bool,
    /// Whether the edge of its printable area is.
    pub margins: bool,
}

/// A viewport as the sheet shows it.
#[derive(Clone, Debug)]
pub struct SheetWindow {
    /// The viewport.
    pub viewport: LayoutViewport,
    /// Its place on the sheet.
    pub place: Bounds2,
    /// Which of the sheet's scenes it shows; `None` when it is off, or its
    /// view cannot be drawn.
    scene: Option<usize>,
    /// The middle of what it shows, on its view's plane.
    middle: (f64, f64),
    /// Units of the sheet for each model unit.
    factor: f64,
    /// What it is clipped to, when that is not its rectangle.
    shape: Option<Arc<HatchArea>>,
    /// How much longer its linetypes are drawn (PSLTSCALE).
    linetypes: f64,
}

impl SheetWindow {
    /// Whether it shows anything of the model.
    pub fn shows(&self) -> bool {
        self.scene.is_some()
    }

    /// Its camera when the sheet is seen through `sheet`: the view is the
    /// whole sheet's, so a pixel is the same one in both.
    pub fn camera(&self, sheet: &Camera) -> Camera {
        let (width, height) = sheet.size();
        let scale = sheet.scale() * self.factor;
        // Its middle on the sheet shows its view's: from there, as far as
        // the middle of the screen is.
        let (x, y) = sheet.center();
        let at = self.viewport.center;
        let center = (
            self.middle.0 + (x - at.0) / self.factor,
            self.middle.1 + (y - at.1) / self.factor,
        );
        let tall = self.place.height() * sheet.scale();
        Camera::at(center, scale, width, height).within(tall.round().clamp(1.0, 1e9) as u32)
    }

    /// What it has to keep (its center and how much it shows high) for its
    /// camera to be `eye` when the sheet is seen through `sheet`: `eye` is
    /// its own, zoomed or panned.
    pub fn view_as(&self, sheet: &Camera, eye: &Camera) -> ((f64, f64), f64) {
        let (x, y) = sheet.to_screen(self.viewport.center.0, self.viewport.center.1);
        self.view_showing(eye.to_world(x, y), eye.scale() / sheet.scale())
    }

    /// The same for the point `middle` of its view's plane to be at its
    /// middle, `factor` units of the sheet a model unit.
    fn view_showing(&self, middle: (f64, f64), factor: f64) -> ((f64, f64), f64) {
        let kept = self.viewport.view.center;
        let center = (
            kept.0 + middle.0 - self.middle.0,
            kept.1 + middle.1 - self.middle.1,
        );
        (center, self.viewport.height / factor)
    }

    /// The same for it to show all of `bounds`, with a small margin.
    pub fn view_of_all(&self, sheet: &Camera, bounds: Bounds2) -> ((f64, f64), f64) {
        let pixels = |length: f64| (length * sheet.scale()).round().clamp(1.0, 1e6) as u32;
        let mut whole = Camera::new(pixels(self.place.width()), pixels(self.place.height()));
        whole.fit(bounds);
        self.view_showing(whole.center(), whole.scale() / sheet.scale())
    }

    /// The middle of what it shows on its view's plane, and how many units of
    /// the sheet a unit of that is.
    pub(crate) fn view_plane(&self) -> ((f64, f64), f64) {
        (self.middle, self.factor)
    }

    /// What it is clipped to, when that is not its rectangle.
    pub(crate) fn shape(&self) -> Option<&HatchArea> {
        self.shape.as_deref()
    }

    /// How many times longer the linetypes are through it.
    pub(crate) fn linetypes(&self) -> f64 {
        self.linetypes
    }

    /// Its edge in pixels when the sheet is seen through `sheet`, as closed
    /// paths: its rectangle, or the shape it is clipped to.
    pub fn edge(&self, sheet: &Camera) -> Vec<Vec<(f64, f64)>> {
        let at = |p: &Point2| sheet.to_screen(p.x(), p.y());
        match &self.shape {
            Some(shape) => {
                let filled = shape.filled(0.25 / sheet.scale());
                let closed = |ring: &Vec<Point2>| ring.iter().chain(ring.first()).map(at).collect();
                filled.outlines.iter().map(closed).collect()
            }
            None => {
                let (min, max) = (self.place.min(), self.place.max());
                let [(l, t), (r, b)] = [
                    sheet.to_screen(min.x(), max.y()),
                    sheet.to_screen(max.x(), min.y()),
                ];
                vec![vec![(l, t), (r, t), (r, b), (l, b), (l, t)]]
            }
        }
    }

    /// Whether the point of the sheet is inside it, its edge included.
    pub fn holds(&self, at: Point2) -> bool {
        match &self.shape {
            Some(shape) => shape.contains(at),
            None => self
                .place
                .contains_point(at, arq_geometry::Tolerance::default()),
        }
    }
}

/// A sheet and everything seen on it.
#[derive(Clone, Debug)]
pub struct SheetScene {
    layout: LayoutId,
    page: Page,
    paper: Scene,
    /// The model as the windows see it, one for each different way.
    scenes: Vec<Scene>,
    windows: Vec<SheetWindow>,
    /// The table it is seen with, as it will be plotted (ADR 0074 D4).
    plot_styles: Option<Arc<PlotStyleTable>>,
    /// Whether it shows only what is plotted ([`Sight::plotted`]).
    plotted: bool,
}

/// How a window sees the model.
type Look = (View, VisualStyle, Sight);

impl SheetScene {
    /// The sheet of `layout`; `None` when there is no such layout. `page`
    /// is the paper it is shown with when the drawing gives it none.
    pub fn build(doc: &Document, layout: LayoutId, page: &Page) -> Option<Self> {
        Self::build_plotted(doc, layout, page, None)
    }

    /// The same, in the colors and widths of `plot_styles`, as it will be
    /// plotted (ADR 0074 D4); in the drawing's own without a table.
    pub fn build_plotted(
        doc: &Document,
        layout: LayoutId,
        page: &Page,
        plot_styles: Option<Arc<PlotStyleTable>>,
    ) -> Option<Self> {
        Self::build_with(doc, layout, page, plot_styles, false)
    }

    /// The sheet to be plotted ([`SheetScene::plot`]): without what is on a
    /// layer that is not, and knowing the layer of each thing.
    pub fn build_to_plot(
        doc: &Document,
        layout: LayoutId,
        page: &Page,
        plot_styles: Option<Arc<PlotStyleTable>>,
    ) -> Option<Self> {
        Self::build_with(doc, layout, page, plot_styles, true)
    }

    /// Model space to be plotted, as if it were on a sheet of its own, as
    /// large as it is: seen as the drawing keeps it, from where and in its
    /// visual style. `given` is the paper it goes on when the drawing says
    /// none.
    pub fn build_model_to_plot(
        doc: &Document,
        given: &Page,
        plot_styles: Option<Arc<PlotStyleTable>>,
    ) -> Self {
        let style = doc
            .current_viewport()
            .and_then(|viewport| doc.visual_style_of(viewport))
            .and_then(VisualStyle::from_name)
            .unwrap_or_default();
        // Lit faces are a picture: they keep their colors, as in a viewport.
        let plot_styles = plot_styles.filter(|_| !style.lit());
        let sight = Sight {
            plot_styles: plot_styles.clone(),
            plotted: true,
            ..doc.model_sight()
        };
        let model = doc.model_layout();
        let mut page = model.page;
        if page.size.is_none() {
            (page.size, page.margins) = (given.size, given.margins);
        }
        Self {
            layout: model.id,
            page,
            paper: Scene::build_seen(doc, View::kept_in(doc), style, sight),
            scenes: Vec::new(),
            windows: Vec::new(),
            plot_styles,
            plotted: true,
        }
    }

    fn build_with(
        doc: &Document,
        layout: LayoutId,
        page: &Page,
        plot_styles: Option<Arc<PlotStyleTable>>,
        plotted: bool,
    ) -> Option<Self> {
        let sight = Sight {
            plot_styles: plot_styles.clone(),
            plotted,
            ..doc.sheet_sight(layout)?
        };
        let paper = Scene::build_seen(doc, View::Top, VisualStyle::Wireframe, sight);
        let mut sheet = Self {
            layout,
            page: page_of(doc, layout, page)?,
            paper,
            scenes: Vec::new(),
            windows: Vec::new(),
            plot_styles,
            plotted,
        };
        sheet.look_again(doc, Vec::new());
        Some(sheet)
    }

    /// Brings it up to date after `changes`; whether anything it shows
    /// changed. `false` as well when its layout is gone: it stays as it was.
    pub fn update(&mut self, doc: &Document, changes: &CadChangeSet, page: &Page) -> bool {
        let plot_styles = self.plot_styles.clone();
        self.update_plotted(doc, changes, page, plot_styles)
    }

    /// The same, shown from now on in the colors and widths of
    /// `plot_styles`, or in the drawing's own: what is seen otherwise is
    /// built once, not for the changes and again for the table.
    pub fn update_plotted(
        &mut self,
        doc: &Document,
        changes: &CadChangeSet,
        page: &Page,
        plot_styles: Option<Arc<PlotStyleTable>>,
    ) -> bool {
        if changes.is_empty() {
            return self.set_plot_styles(doc, plot_styles);
        }
        let Some(sight) = doc.sheet_sight(self.layout) else {
            return false;
        };
        if let Some(page) = page_of(doc, self.layout, page) {
            self.page = page;
        }
        self.plot_styles = plot_styles;
        if !self.see_paper(doc, sight) {
            self.paper.update(doc, changes);
        }
        let mut kept = std::mem::take(&mut self.scenes);
        kept.retain(|s| s.visual_style().lit() || s.sight().plot_styles == self.plot_styles);
        for scene in &mut kept {
            scene.update(doc, changes);
        }
        self.look_again(doc, kept);
        true
    }

    /// Sees the paper's own objects as `sight` says, with the table it has;
    /// whether they were seen otherwise.
    fn see_paper(&mut self, doc: &Document, sight: Sight) -> bool {
        let sight = Sight {
            plot_styles: self.plot_styles.clone(),
            plotted: self.plotted,
            ..sight
        };
        if *self.paper.sight() == sight {
            return false;
        }
        let glyphs = self.paper.complex_glyphs();
        self.paper = Scene::build_seen(doc, View::Top, VisualStyle::Wireframe, sight);
        self.paper.set_complex_glyphs(glyphs);
        true
    }

    /// Shows it in the colors and widths of `table`, as it will be plotted
    /// (ADR 0074 D4), or in the drawing's own; whether it was shown
    /// otherwise. `doc` must be the one it shows, up to date.
    pub fn set_plot_styles(&mut self, doc: &Document, table: Option<Arc<PlotStyleTable>>) -> bool {
        if self.plot_styles == table {
            return false;
        }
        let Some(sight) = doc.sheet_sight(self.layout) else {
            return false;
        };
        self.plot_styles = table;
        self.see_paper(doc, sight);
        let kept = std::mem::take(&mut self.scenes);
        self.look_again(doc, kept);
        true
    }

    /// The table it is shown with, if any.
    pub fn plot_styles(&self) -> Option<&Arc<PlotStyleTable>> {
        self.plot_styles.as_ref()
    }

    /// Reads the windows again, each with the scene of `kept` that sees the
    /// model as it does, or one built now.
    fn look_again(&mut self, doc: &Document, mut kept: Vec<Scene>) {
        let viewports = doc.layout_viewports(self.layout).unwrap_or_default();
        let paper_linetypes = doc.paper_linetypes(self.layout);
        let glyphs = self.paper.complex_glyphs();
        self.scenes = Vec::new();
        self.windows = viewports
            .into_iter()
            .filter_map(|viewport| window(doc, viewport, paper_linetypes))
            .map(|(mut window, mut look)| {
                // Lit faces are a picture: they keep their colors, as every
                // program plots them. A table of blacks would leave a blot.
                if let Some((_, style, sight)) = &mut look {
                    sight.plotted = self.plotted;
                    if !style.lit() {
                        sight.plot_styles.clone_from(&self.plot_styles);
                    }
                }
                window.scene = look.map(|look| {
                    let alike = |s: &Scene| {
                        (s.view(), s.visual_style(), s.sight()) == (look.0, look.1, &look.2)
                    };
                    if let Some(found) = self.scenes.iter().position(alike) {
                        return found;
                    }
                    let scene = match kept.iter().position(alike) {
                        Some(found) => kept.swap_remove(found),
                        None => {
                            // Turned from one that keeps its objects in
                            // space, when it sees the same layers.
                            let near = |s: &&Scene| s.keeps_space() && *s.sight() == look.2;
                            let mut made = match self.scenes.iter().chain(&kept).find(near) {
                                Some(near) => near.turned(doc, look.0).in_style(doc, look.1),
                                None => Scene::build_seen(doc, look.0, look.1, look.2.clone()),
                            };
                            made.set_complex_glyphs(glyphs.clone());
                            made
                        }
                    };
                    self.scenes.push(scene);
                    self.scenes.len() - 1
                });
                window
            })
            .collect();
    }

    /// Gives every scene the shapes of the complex linetypes; whether any
    /// changed.
    pub fn set_complex_glyphs(&mut self, glyphs: &[ComplexGlyph]) -> bool {
        let mut changed = self.paper.set_complex_glyphs(glyphs.to_vec());
        for scene in &mut self.scenes {
            changed |= scene.set_complex_glyphs(glyphs.to_vec());
        }
        changed
    }

    /// The layout it is of.
    pub fn layout(&self) -> LayoutId {
        self.layout
    }

    /// Its paper.
    pub fn page(&self) -> &Page {
        &self.page
    }

    /// The scene of the paper's own objects; of model space, all of it.
    pub fn paper(&self) -> &Scene {
        &self.paper
    }

    /// Its viewports, in drawing order.
    pub fn windows(&self) -> &[SheetWindow] {
        &self.windows
    }

    /// The viewport `id` of it.
    pub fn window(&self, id: u64) -> Option<&SheetWindow> {
        self.windows.iter().find(|w| w.viewport.id == id)
    }

    /// The scene the viewport `id` shows; `None` when it shows none.
    pub fn scene_of(&self, id: u64) -> Option<&Scene> {
        self.scenes.get(self.window(id)?.scene?)
    }

    /// What `window`, one of its own, shows.
    pub(crate) fn scene_shown(&self, window: &SheetWindow) -> Option<&Scene> {
        self.scenes.get(window.scene?)
    }

    /// How many scenes of the model it keeps.
    pub fn scene_count(&self) -> usize {
        self.scenes.len()
    }

    /// Everything on it: its paper and what is drawn, on it and beside it.
    pub fn bounds(&self) -> Option<Bounds2> {
        self.page
            .paper
            .into_iter()
            .chain(self.paper.bounds())
            .reduce(Bounds2::union)
    }

    /// What is painted of it through `camera`, over `desk`: `under` over
    /// the paper and under all that is on it (the grid), its strokes in
    /// logical pixels, `ratio` physical ones each. The lineweights of
    /// `style`, when shown, are as wide as they are on the paper.
    pub fn frame(
        &self,
        camera: &Camera,
        style: Style,
        desk: &Desk,
        under: Vec<OverlayItem>,
        ratio: f32,
    ) -> SheetFrame<'_> {
        let millimetre = camera.scale() / self.page.unit;
        let style = Style {
            background: desk.paper,
            lineweights: style
                .lineweights
                .map(|d| LineweightDisplay::on_paper(d.default_mm, millimetre)),
            ..style
        };
        let mut items = self.desk_items(camera, desk, f64::from(ratio));
        items.extend(under);
        let windows = self
            .windows
            .iter()
            .filter_map(|window| self.seen_through(window, camera, style))
            .collect();
        SheetFrame {
            background: if desk.shown {
                desk.background
            } else {
                desk.paper
            },
            under: items,
            ratio,
            ids: self.windows.iter().map(|w| w.viewport.id).collect(),
            windows,
            paper: SheetLayer {
                id: self.layout,
                scene: &self.paper,
                camera: *camera,
                at: (0, 0),
                style,
                cut: None,
            },
        }
    }

    /// What `window` shows of its scene, in the part of the picture it
    /// takes; `None` when that is none.
    fn seen_through(
        &self,
        window: &SheetWindow,
        camera: &Camera,
        style: Style,
    ) -> Option<SheetLayer<'_>> {
        let scene = self.scenes.get(window.scene?)?;
        let (width, height) = camera.size();
        let (min, max) = (window.place.min(), window.place.max());
        let (left, top) = camera.to_screen(min.x(), max.y());
        let (right, bottom) = camera.to_screen(max.x(), min.y());
        let whole = |v: f64, size: u32| v.round().clamp(0.0, f64::from(size)) as u32;
        let (left, right) = (whole(left, width), whole(right, width));
        let (top, bottom) = (whole(top, height), whole(bottom, height));
        if left >= right || top >= bottom {
            return None;
        }
        let cut = window.shape.as_ref().map(|shape| {
            let filled = shape.filled(0.25 / camera.scale());
            let place = |p: Point2| {
                let (x, y) = camera.to_screen(p.x(), p.y());
                [x as f32, y as f32]
            };
            Cut {
                outlines: filled
                    .outlines
                    .iter()
                    .map(|line| line.iter().copied().map(place).collect())
                    .collect(),
                triangles: filled.triangles.iter().map(|t| t.map(place)).collect(),
            }
        });
        Some(SheetLayer {
            id: window.viewport.id,
            scene,
            camera: window
                .camera(camera)
                .part(left, top, right - left, bottom - top),
            at: (left, top),
            style: Style {
                linetypes: window.linetypes,
                lineweights: match style.lineweights {
                    Some(display) if scene.shaded() => Some(display.stepped()),
                    display => display,
                },
                ..style
            },
            cut,
        })
    }

    /// The paper, its shadow, its edge and its printable area's, as the
    /// strokes and fills of an overlay.
    fn desk_items(&self, camera: &Camera, desk: &Desk, ratio: f64) -> Vec<OverlayItem> {
        let Some(paper) = self.page.paper else {
            return Vec::new();
        };
        let (width, height) = camera.size();
        let (width, height) = (f64::from(width) / ratio, f64::from(height) / ratio);
        // Kept near the picture: a paper seen from very close has corners
        // farther than an `f32` pixel tells apart.
        let place = |x: f64, y: f64| {
            let (x, y) = camera.to_screen(x, y);
            [x / ratio, y / ratio]
        };
        let near = |p: [f64; 2]| {
            let near = |v: f64, size: f64| v.clamp(-2.0 * SHADOW, size + 2.0 * SHADOW);
            [near(p[0], width), near(p[1], height)]
        };
        let corners = |b: Bounds2| {
            (
                place(b.min().x(), b.max().y()),
                place(b.max().x(), b.min().y()),
            )
        };
        let pixel = |p: [f64; 2]| p.map(|v| v as f32);
        let mut items = Vec::new();
        let (a, c) = corners(paper);
        let (a, c) = (near(a), near(c));
        let fill = |a: [f64; 2], c: [f64; 2], rgb: [u8; 3], alpha| OverlayItem::Fill {
            min: pixel(a),
            max: pixel(c),
            rgba: [rgb[0], rgb[1], rgb[2], alpha],
        };
        if desk.shown {
            let fallen = |p: [f64; 2]| p.map(|v| v + SHADOW);
            items.push(fill(fallen(a), fallen(c), [0, 0, 0], 80));
            items.push(fill(a, c, desk.paper, 255));
            items.push(OverlayItem::Stroke {
                points: ring(a, c).map(pixel).to_vec(),
                rgba: [90, 90, 90, 255],
                width: 1.0,
                dashed: false,
                closed: false,
                crisp: true,
            });
        }
        if desk.margins
            && let Some(area) = self.printable()
        {
            let (a, c) = corners(area);
            let ring = ring(a, c);
            for side in ring.windows(2) {
                dashes(side[0], side[1], [width, height], |from, to| {
                    items.push(OverlayItem::Stroke {
                        points: vec![pixel(from), pixel(to)],
                        rgba: [150, 150, 150, 255],
                        width: 1.0,
                        dashed: false,
                        closed: false,
                        crisp: true,
                    });
                });
            }
        }
        items
    }

    /// The part of the paper the printer reaches, when it is not all of it.
    fn printable(&self) -> Option<Bounds2> {
        let paper = self.page.paper?;
        let [left, bottom, right, top] = self.page.margins.map(|mm| mm / self.page.unit);
        if [left, bottom, right, top].iter().all(|m| *m <= 0.0) {
            return None;
        }
        let (x0, y0) = (paper.min().x() + left, paper.min().y() + bottom);
        let (x1, y1) = (paper.max().x() - right, paper.max().y() - top);
        if x0 >= x1 || y0 >= y1 {
            return None;
        }
        Some(Bounds2::new(
            Point2::new(x0, y0).ok()?,
            Point2::new(x1, y1).ok()?,
        ))
    }
}

/// The page of `layout`, on `given`'s paper when it has none of its own.
fn page_of(doc: &Document, layout: LayoutId, given: &Page) -> Option<Page> {
    let page = doc.layout(layout)?.page;
    if page.paper.is_some() {
        return Some(page);
    }
    // In the sheet's own units, as its viewports are.
    let paper = given.size.and_then(|(width, height)| {
        let [left, bottom, ..] = given.margins;
        let at = |x: f64, y: f64| Point2::new(x / page.unit, y / page.unit).ok();
        Some(Bounds2::new(
            at(-left, -bottom)?,
            at(width - left, height - bottom)?,
        ))
    });
    Some(Page {
        size: given.size,
        margins: given.margins,
        paper,
        ..page
    })
}

/// `viewport` as its sheet shows it, still without its scene, and how it
/// sees the model; `None` when it has no size.
fn window(
    doc: &Document,
    viewport: LayoutViewport,
    paper_linetypes: bool,
) -> Option<(SheetWindow, Option<Look>)> {
    let (x, y) = viewport.center;
    let (w, h) = (viewport.width / 2.0, viewport.height / 2.0);
    if !(w > 0.0 && h > 0.0) {
        return None;
    }
    let place = Bounds2::new(
        Point2::new(x - w, y - h).ok()?,
        Point2::new(x + w, y + h).ok()?,
    );
    let view = View::through(viewport.view);
    let factor = viewport.factor();
    let style = VisualStyle::from_name(viewport.visual_style).unwrap_or_default();
    let look = view
        .filter(|_| viewport.on && !viewport.perspective && factor.is_some())
        .map(|view| (view, style, doc.viewport_sight(viewport.id)));
    let factor = factor.unwrap_or(1.0);
    let shape = doc.viewport_shape(viewport.id).map(Arc::new);
    Some((
        SheetWindow {
            place,
            scene: None,
            middle: view.map_or((0.0, 0.0), |v| v.middle_of(viewport.view)),
            factor,
            shape,
            linetypes: if paper_linetypes { 1.0 / factor } else { 1.0 },
            viewport,
        },
        look,
    ))
}

/// The corners of a rectangle all the way round.
fn ring(a: [f64; 2], c: [f64; 2]) -> [[f64; 2]; 5] {
    [a, [c[0], a[1]], c, [a[0], c[1]], a]
}

/// Each dash of [`MARGIN_DASH`] from `a` to `b`, level or upright, that a
/// picture of `size` shows some of.
fn dashes(a: [f64; 2], b: [f64; 2], size: [f64; 2], mut each: impl FnMut([f64; 2], [f64; 2])) {
    let (along, across) = if a[1] == b[1] { (0, 1) } else { (1, 0) };
    if !(-1.0..=size[across] + 1.0).contains(&a[across]) {
        return;
    }
    let length = (b[along] - a[along]).abs();
    let way = (b[along] - a[along]).signum();
    // How far along it the picture's two edges are.
    let (one, other) = (-a[along] * way, (size[along] - a[along]) * way);
    let (first, last) = (one.min(other).max(0.0), one.max(other).min(length));
    let at = |t: f64| {
        let mut p = a;
        p[along] += way * t.min(length);
        p
    };
    let [on, off] = MARGIN_DASH;
    let mut from = (first / (on + off)).floor() * (on + off);
    while from < last {
        each(at(from), at(from + on));
        from += on + off;
    }
}

/// One scene of a sheet, where and how it is painted.
#[derive(Clone, Debug)]
pub struct SheetLayer<'a> {
    /// The viewport it is seen through, or the layout of the paper.
    pub(crate) id: u64,
    pub(crate) scene: &'a Scene,
    /// What is seen of it in its part of the picture, and that part's size.
    pub(crate) camera: Camera,
    /// Where that part is, in pixels from the picture's top left corner.
    pub(crate) at: (u32, u32),
    pub(crate) style: Style,
    /// What it is clipped to, when that is not its part of the picture.
    pub(crate) cut: Option<Cut>,
}

impl SheetLayer<'_> {
    /// Whether some pixel of the picture is of both.
    fn overlaps(&self, other: &SheetLayer<'_>) -> bool {
        let sides = |l: &SheetLayer<'_>| {
            let ((x, y), (width, height)) = (l.at, l.camera.size());
            (x, y, x + width, y + height)
        };
        let (a, b) = (sides(self), sides(other));
        a.0 < b.2 && b.0 < a.2 && a.1 < b.3 && b.1 < a.3
    }
}

/// An outline to clip to, in pixels of the picture.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Cut {
    pub(crate) outlines: Vec<Vec<[f32; 2]>>,
    pub(crate) triangles: Vec<[[f32; 2]; 3]>,
}

/// A sheet as its camera sees it, ready to be painted.
#[derive(Clone, Debug)]
pub struct SheetFrame<'a> {
    /// The color all is painted over.
    pub(crate) background: [u8; 3],
    /// The paper and what is under all that is drawn, in logical pixels.
    pub(crate) under: Vec<OverlayItem>,
    pub(crate) ratio: f32,
    /// Every viewport of the sheet, those out of sight too.
    pub(crate) ids: Vec<u64>,
    /// What the viewports show, in drawing order.
    pub(crate) windows: Vec<SheetLayer<'a>>,
    /// The paper's own objects, over them.
    pub(crate) paper: SheetLayer<'a>,
}

impl<'a> SheetFrame<'a> {
    /// The windows in runs, in their order, none of a run over another of
    /// it: a run is painted in any order, or all of it at once.
    pub(crate) fn runs_apart(&self) -> Vec<&[SheetLayer<'a>]> {
        let mut runs = Vec::new();
        let mut start = 0;
        for (i, layer) in self.windows.iter().enumerate() {
            if self.windows[start..i].iter().any(|l| l.overlaps(layer)) {
                runs.push(&self.windows[start..i]);
                start = i;
            }
        }
        if start < self.windows.len() {
            runs.push(&self.windows[start..]);
        }
        runs
    }

    /// How many viewports it shows something of.
    pub fn window_count(&self) -> usize {
        self.windows.len()
    }

    /// Whether some viewport is drawn shaded.
    pub fn shaded(&self) -> bool {
        self.windows.iter().any(|w| w.scene.shaded())
    }
}

/// Paints a sheet on the CPU.
pub fn render_sheet(frame: &SheetFrame<'_>) -> Image {
    paint_sheet(frame)
}

#[cfg(test)]
#[path = "sheet_tests.rs"]
pub(crate) mod tests;

#[cfg(test)]
#[path = "sheet_plotted_tests.rs"]
mod plotted_tests;
