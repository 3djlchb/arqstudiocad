//! `CadView`: a document seen through a camera, rendered on the CPU into an
//! image Qt can show (ADR 0013, D5.3), or presented by the GPU straight into
//! a native window (ADR 0034).
//!
//! The view keeps its own render scene (derived data, never the source of
//! truth) and camera behind one lock. Building the scene and rendering run
//! with the GIL released. Lock order: the view first, then the document,
//! never the other way, and neither needs the GIL while held.

use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

use arq_render::{
    Camera, ComplexGlyph, Desk, GlyphRotationMode, GpuBackend, GpuRenderer, Grid, GridLook, Image,
    LineweightDisplay, Overlay, OverlayItem, OverlayLabel, Scene, SheetFrame, SheetScene,
    SheetWindow, Style, View, VisualStyle, render_over, render_sheet,
};
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::changes::CadChangeSet;
use crate::documents::CadDocument;
use crate::errors::IntoPy;
use crate::hatching::{CadHatchArea, CadHatchLook};
use crate::plot_styles::CadPlotStyles;
use crate::scale_places::CadOtherPlaces;
use crate::values::{CadBounds2, PyPoint, PyVector};
use arq_core::{KeptView, PlotStyleTable};
use arq_geometry::{Bounds2, Line};

type GridColors = (Rgba, Rgba);
/// Some pixels of the view: left, top, width and height.
type PixelBox = (u32, u32, u32, u32);

type SpatialSnap = (&'static str, (f64, f64, f64), (f64, f64));

type ProjectedAxes = ((f64, f64), [(f64, f64); 3]);
pub(crate) type PyComplexGlyph = (
    String,
    usize,
    f64,
    f64,
    String,
    f64,
    f64,
    Vec<Vec<(f64, f64)>>,
);

/// Left, top, right and bottom, in pixels.
type PixelRect = (f64, f64, f64, f64);

/// The parts of the polyline `path` inside `rect`.
fn cut_to(path: &[(f64, f64)], rect: PixelRect) -> Vec<Vec<(f64, f64)>> {
    let (left, top, right, bottom) = rect;
    let inside = |p: &(f64, f64)| p.0 >= left && p.0 <= right && p.1 >= top && p.1 <= bottom;
    if path.iter().all(inside) {
        return vec![path.to_vec()];
    }
    let mut parts: Vec<Vec<(f64, f64)>> = Vec::new();
    // Whether the last part goes on into the next segment.
    let mut open = false;
    for ends in path.windows(2) {
        let (a, b) = (ends[0], ends[1]);
        let d = (b.0 - a.0, b.1 - a.1);
        let (mut from, mut to) = (0.0_f64, 1.0_f64);
        let mut seen = true;
        for (step, room) in [
            (-d.0, a.0 - left),
            (d.0, right - a.0),
            (-d.1, a.1 - top),
            (d.1, bottom - a.1),
        ] {
            if step == 0.0 {
                seen &= room >= 0.0;
            } else if step < 0.0 {
                from = from.max(room / step);
            } else {
                to = to.min(room / step);
            }
        }
        if !seen || from > to {
            open = false;
            continue;
        }
        let at = |t: f64| (a.0 + d.0 * t, a.1 + d.1 * t);
        if !(open && from == 0.0) {
            parts.push(vec![at(from)]);
        }
        if let Some(part) = parts.last_mut() {
            part.push(at(to));
        }
        open = to == 1.0;
    }
    parts
}

/// What a view draws.
enum Drawn {
    /// Model space, as one of its viewports sees it.
    Model(Box<Scene>),
    /// A layout's sheet (ADR 0072).
    Sheet(Box<Sheet>),
}

struct Sheet {
    scene: SheetScene,
    desk: Desk,
    /// The paper of the layouts that have none.
    given: arq_core::Page,
}

struct State {
    drawn: Drawn,
    camera: Camera,
    /// The viewport of the sheet entered, to work on the model through it
    /// (ADR 0072 D4), as the drawing says.
    entered: Option<u64>,
    /// The viewport entered when it takes the whole view, seen as the model
    /// is, and the camera the sheet had, to go back to it (ADR 0072 D4,
    /// VPMAX). Nothing of it is in the drawing.
    alone: Option<(u64, Camera)>,
    /// What zooming and panning in it changed, until it is taken.
    changed: Option<arq_core::CadChangeSet>,
    style: Style,
    /// The GPU presenting into a window, when attached.
    gpu: Option<GpuRenderer>,
    /// The grid's colors, or `None`: no grid drawn (02.18).
    grid: Option<GridLook>,
    /// Whether the CPU paints the shaded styles and the GPU shows its
    /// image (ADR 0064 D1).
    shade_on_cpu: bool,
}

impl State {
    /// The scene worked on: model space's, the paper's, or the one seen
    /// through the viewport entered.
    fn scene(&self) -> &Scene {
        self.eye().1
    }

    /// The camera it is seen through. A pixel is the same one for all.
    fn lens(&self) -> Camera {
        self.eye().0
    }

    fn eye(&self) -> (Camera, &Scene) {
        match &self.drawn {
            Drawn::Model(scene) => (self.camera, scene),
            Drawn::Sheet(sheet) => {
                if let Some(scene) = self.whole() {
                    return (self.camera, scene);
                }
                let through = self.window().and_then(|window| {
                    let scene = sheet.scene.scene_of(window.viewport.id)?;
                    Some((window.camera(&self.camera), scene))
                });
                through.unwrap_or((self.camera, sheet.scene.paper()))
            }
        }
    }

    /// The scene that takes the whole view: model space's, or that of the
    /// viewport maximized; `None` on a sheet.
    fn whole(&self) -> Option<&Scene> {
        match &self.drawn {
            Drawn::Model(scene) => Some(scene),
            Drawn::Sheet(sheet) => sheet.scene.scene_of(self.alone?.0),
        }
    }

    /// Goes back to the sheet as it was seen, unless the viewport maximized
    /// is still entered and there.
    fn follow_alone(&mut self) {
        let Some((id, mut sheet)) = self.alone else {
            return;
        };
        if self.entered != Some(id) || self.whole().is_none() {
            let (width, height) = self.camera.size();
            sheet.resize(width, height);
            (self.camera, self.alone) = (sheet, None);
        }
    }

    /// The viewport entered, when it shows something of the model and is
    /// seen on its sheet.
    fn window(&self) -> Option<&SheetWindow> {
        let Drawn::Sheet(sheet) = &self.drawn else {
            return None;
        };
        if self.alone.is_some() {
            return None;
        }
        let window = sheet.scene.window(self.entered?)?;
        window.shows().then_some(window)
    }

    /// The box in pixels what is drawn over the model stays in: that of
    /// the viewport entered.
    fn within(&self) -> Option<PixelRect> {
        let place = self.window()?.place;
        let (left, top) = self.camera.to_screen(place.min().x(), place.max().y());
        let (right, bottom) = self.camera.to_screen(place.max().x(), place.min().y());
        Some((left, top, right, bottom))
    }

    /// Whether the current space is seen at pixel `(x, y)`: always, but
    /// for a viewport entered, whose edge ends it.
    fn sees(&self, x: f64, y: f64) -> bool {
        let (u, v) = self.camera.to_world(x, y);
        self.window()
            .is_none_or(|w| arq_geometry::Point2::new(u, v).is_ok_and(|at| w.holds(at)))
    }

    /// Pixel `(x, y)`, or the closest one of the viewport entered.
    fn held(&self, x: f64, y: f64) -> (f64, f64) {
        self.within().map_or((x, y), |(left, top, right, bottom)| {
            (
                x.clamp(left, right.max(left)),
                y.clamp(top, bottom.max(top)),
            )
        })
    }

    /// `paths` in pixels, without what falls outside the viewport entered.
    fn trimmed(&self, paths: Vec<Vec<(f64, f64)>>) -> Vec<Vec<(f64, f64)>> {
        match self.within() {
            Some(rect) => paths.iter().flat_map(|p| cut_to(p, rect)).collect(),
            None => paths,
        }
    }

    /// The outlines of `shapes` as the view shows them.
    fn outlined(&self, shapes: &[arq_core::Shape]) -> Vec<Vec<(f64, f64)>> {
        self.trimmed(arq_render::shapes_outline(shapes, &self.lens()))
    }

    /// The outlines of these entities as the view shows them, moved then by
    /// `moved`, when given.
    fn outlined_ids(&self, ids: &[u64], moved: Option<AffineMap>) -> Vec<Vec<(f64, f64)>> {
        let mut paths = self.trimmed(arq_render::outline(self.scene(), &self.lens(), ids));
        if let Some((m11, m12, m21, m22, dx, dy)) = moved {
            for (x, y) in paths.iter_mut().flatten() {
                (*x, *y) = (*x * m11 + *y * m21 + dx, *x * m12 + *y * m22 + dy);
            }
        }
        paths
    }

    /// Model space's own scene, to be seen another way; a sheet is seen
    /// from above and no other way.
    fn model(&self) -> PyResult<&Scene> {
        match &self.drawn {
            Drawn::Model(scene) => Ok(scene),
            Drawn::Sheet(_) => Err(arq_core::CadError::InvalidOperation(
                "a layout's sheet has no view of its own".into(),
            ))
            .py(),
        }
    }

    /// The box around everything drawn, the paper of a sheet too.
    fn bounds(&self) -> Option<Bounds2> {
        match (self.whole(), &self.drawn) {
            (None, Drawn::Sheet(sheet)) => sheet.scene.bounds(),
            (scene, _) => scene.and_then(Scene::bounds),
        }
    }

    /// Whether something in it is drawn shaded.
    fn shaded(&self, ratio: f32) -> bool {
        match (self.whole(), &self.drawn) {
            (None, Drawn::Sheet(sheet)) => sheet.frame(&self.camera, self.style, ratio).shaded(),
            (scene, _) => scene.is_some_and(Scene::shaded),
        }
    }

    /// Everything painted by the CPU, `under` over the background.
    fn painted(&self, under: &[OverlayItem], ratio: f32) -> Image {
        match &self.drawn {
            Drawn::Sheet(sheet) if self.alone.is_none() => {
                render_sheet(&sheet.frame(&self.camera, self.style, ratio))
            }
            _ => render_over(self.scene(), &self.camera, self.style, under, ratio),
        }
    }
}

impl Sheet {
    fn frame(&self, camera: &Camera, style: Style, ratio: f32) -> SheetFrame<'_> {
        self.scene
            .frame(camera, style, &self.desk, Vec::new(), ratio)
    }
}

/// A view of a document: what it draws, where the camera looks, and the
/// rendered image. Pixel coordinates have their origin at the top-left
/// corner and grow down; world coordinates grow up.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadView {
    document: Py<CadDocument>,
    /// The tiled viewport it shows (ADR 0052), or `None`: the current one.
    viewport: Option<u64>,
    /// The layout whose sheet it shows, instead of model space (ADR 0072).
    layout: Option<u64>,
    state: Mutex<State>,
}

impl CadView {
    fn state(&self) -> MutexGuard<'_, State> {
        // Nothing in the view can be left half-updated by a panic: recover.
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    /// `lines` of the plan as the view shows them, in pixels.
    fn outlines_of(&self, lines: Vec<[arq_geometry::Point2; 2]>) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let shapes = lines
            .into_iter()
            .map(|[a, b]| Ok(arq_core::Shape::Line(Line::new(a, b).py()?)))
            .collect::<PyResult<Vec<_>>>()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// The grid's lines as the view shows them, `ratio` physical pixels a
    /// logical one, from the drawing's settings read now; none when the
    /// view draws no grid or the drawing is closed.
    fn grid_lines(&self, state: &State, ratio: f32) -> Vec<OverlayItem> {
        let Some(look) = state.grid.filter(|_| self.layout.is_none()) else {
            return Vec::new();
        };
        let read = self.document.get().read_core(|cad| {
            let doc = cad.document();
            let settings = self
                .viewport
                .and_then(|id| doc.grid_snap_of(id))
                .unwrap_or_else(|| doc.grid_snap());
            (settings, doc.limits())
        });
        let Ok((settings, limits)) = read else {
            return Vec::new();
        };
        Grid {
            settings,
            limits,
            look,
        }
        .strokes(state.scene().view(), &state.camera, ratio)
    }
}

impl CadView {
    /// Sees the model from `view`, showing all of it, and keeps it. The
    /// view already seen keeps its zoom unless `always`.
    fn see(&self, py: Python<'_>, view: View, always: bool) -> PyResult<()> {
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            if state.model()?.view() == view {
                if !always {
                    return Ok(());
                }
            } else {
                let turned = {
                    let scene = state.model()?;
                    doc.read_core(|cad| scene.turned(cad.document(), view))
                        .py()?
                };
                state.drawn = Drawn::Model(Box::new(turned));
            }
            if let Some(bounds) = state.bounds() {
                state.camera.fit(bounds);
            }
            // What is shown, as AutoCAD would show it on opening.
            let camera = state.camera;
            doc.edit_core(|cad| keep_in(cad, self.viewport, view, camera))
                .py()
        })
    }

    /// The viewport entered, when it is of the sheet shown here.
    fn entered_in(&self, doc: &arq_core::Document) -> Option<u64> {
        let here = arq_core::Space::Layout(self.layout?);
        doc.viewport_entered()
            .filter(|_| doc.space_in_front() == here)
    }

    /// Has the viewport entered show what `seen` says of it, in the drawing
    /// and here, when it is not locked: an edit. `false` when none is, or it
    /// is locked, and the sheet is what moves (ADR 0072 D4).
    fn look_through(
        &self,
        state: &mut State,
        seen: impl FnOnce(&SheetWindow, &Camera, &Scene) -> Option<((f64, f64), f64)>,
    ) -> PyResult<bool> {
        let Some(window) = state.window().filter(|w| !w.viewport.locked) else {
            return Ok(false);
        };
        let id = window.viewport.id;
        let Some((center, height)) = seen(window, &state.camera, state.scene()) else {
            return Ok(false);
        };
        let Drawn::Sheet(sheet) = &mut state.drawn else {
            return Ok(false);
        };
        let Sheet { scene, given, .. } = &mut **sheet;
        let changes = self
            .document
            .get()
            .edit_core(|cad| {
                let changes = cad.see_through(id, center, height)?;
                scene.update(cad.document(), &changes, given);
                Ok::<_, arq_core::CadError>(changes)
            })
            .py()?;
        state.changed = Some(match state.changed.take() {
            Some(before) => before.then(&changes),
            None => changes,
        });
        Ok(true)
    }

    /// Keeps what the camera shows in the drawing, its view, center and
    /// height (ADR 0030 D2): not an edit, saved with its next save.
    fn keep(&self, state: &State) -> PyResult<()> {
        if state.alone.is_some() {
            return Ok(());
        }
        let (view, camera) = (state.model().map_or(View::Top, Scene::view), state.camera);
        self.document
            .get()
            .edit_core(|cad| match self.layout {
                None => keep_in(cad, self.viewport, view, camera),
                Some(id) if cad.document().layout(id).is_some() => {
                    let (center, height) = (camera.center(), camera.shown_height());
                    let width = f64::from(camera.size().0) / camera.scale();
                    cad.keep_sheet_view(id, center, width, height)
                }
                Some(_) => Ok(()),
            })
            .py()
    }
}

/// Keeps what `camera` shows from `view` in the tiled viewport
/// `viewport`, or in the current one; nothing when that viewport is gone.
fn keep_in(
    cad: &mut arq_core::CadDocument,
    viewport: Option<u64>,
    view: View,
    camera: Camera,
) -> arq_core::CadResult<()> {
    let (direction, center, height) = (view.direction(), camera.center(), camera.shown_height());
    match viewport {
        None => cad.keep_view(direction, center, height),
        Some(id) if cad.document().kept_view_of(id).is_some() => {
            cad.keep_view_in(id, direction, center, height)
        }
        Some(_) => Ok(()),
    }
}

/// The view the tiled viewport `viewport` keeps, or the current one.
fn kept_of(doc: &arq_core::Document, viewport: Option<u64>) -> Option<KeptView> {
    match viewport {
        None => doc.kept_view(),
        Some(id) => doc.kept_view_of(id),
    }
}

/// The height to show so that a view `height` high and `width` wide is all
/// in sight in `camera`'s window, as AutoCAD fits a restored view.
fn fitted(camera: &Camera, height: f64, width: f64) -> f64 {
    let (w, h) = camera.size();
    let across = if width.is_finite() && width > 0.0 {
        width * f64::from(h) / f64::from(w)
    } else {
        0.0
    };
    height.max(across)
}

/// The view seen from `direction`, or `ValueError`.
fn looking((x, y, z): (f64, f64, f64)) -> PyResult<View> {
    View::looking([x, y, z])
        .ok_or_else(|| PyValueError::new_err(format!("no view direction: ({x}, {y}, {z})")))
}

fn dot3(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn unit3(v: [f64; 3]) -> [f64; 3] {
    let length = dot3(v, v).sqrt();
    v.map(|c| c / length)
}

/// Shows on `camera` what `kept` keeps when its view is `scene`'s and it
/// shows some of the drawing; else all of the drawing. Whether the kept
/// view was shown.
fn show_kept(camera: &mut Camera, scene: &Scene, kept: Option<KeptView>) -> bool {
    let frame = kept
        .filter(|k| View::of_kept(*k) == scene.view())
        .and_then(View::kept_frame);
    if let Some((center, height)) = frame {
        let mut shown = *camera;
        shown.show(center, height);
        // A kept view that shows none of the drawing (a file's default
        // viewport, say) would open on an empty screen: all is shown then.
        let sees = match (scene.bounds(), shown.visible()) {
            (Some(drawn), Some(seen)) => drawn.intersects(seen, arq_geometry::Tolerance::default()),
            _ => true,
        };
        if sees {
            *camera = shown;
            return true;
        }
    }
    if let Some(bounds) = scene.bounds() {
        camera.fit(bounds);
    }
    false
}

/// Shows on `camera` what the drawing keeps of the sheet's view when it
/// shows some of the sheet; else all of it. Whether the kept one was shown.
fn show_kept_sheet(
    camera: &mut Camera,
    sheet: &SheetScene,
    kept: Option<((f64, f64), f64)>,
) -> bool {
    if let Some((center, height)) = kept {
        let mut shown = *camera;
        shown.show(center, height);
        let sees = match (sheet.bounds(), shown.visible()) {
            (Some(drawn), Some(seen)) => drawn.intersects(seen, arq_geometry::Tolerance::default()),
            _ => true,
        };
        if sees {
            *camera = shown;
            return true;
        }
    }
    if let Some(bounds) = sheet.bounds() {
        camera.fit(bounds);
    }
    false
}

/// What complex linetypes draw, as the application gives it.
pub(crate) fn complex_glyphs(glyphs: Vec<PyComplexGlyph>) -> PyResult<Vec<ComplexGlyph>> {
    glyphs
        .into_iter()
        .map(
            |(linetype, segment_index, scale, rotation, mode, x, y, paths)| {
                let rotation_mode = match mode.as_str() {
                    "relative" => GlyphRotationMode::Relative,
                    "absolute" => GlyphRotationMode::Absolute,
                    "upright" => GlyphRotationMode::Upright,
                    _ => {
                        return Err(PyValueError::new_err(
                            "linetype glyph rotation mode is invalid",
                        ));
                    }
                };
                Ok(ComplexGlyph {
                    linetype,
                    segment_index,
                    scale,
                    rotation,
                    rotation_mode,
                    offset: [x, y],
                    paths,
                })
            },
        )
        .collect()
}

/// The paper given to the layouts without one: `(width, height)` and its
/// margins, left, bottom, right and top, all in millimetres.
pub(crate) type GivenPaper = ((f64, f64), (f64, f64, f64, f64));

pub(crate) fn given_page(paper: Option<GivenPaper>) -> arq_core::Page {
    arq_core::Page {
        size: paper.map(|(size, _)| size),
        margins: paper.map_or([0.0; 4], |(_, m)| [m.0, m.1, m.2, m.3]),
        paper: None,
        unit: 1.0,
        inches: false,
        paper_name: String::new(),
        printer: String::new(),
        plot_styles: String::new(),
        plot_styles_shown: false,
        options: arq_core::PlotOptions::default(),
        placing: arq_core::PlotPlacing::default(),
        setup: String::new(),
    }
}

impl CadView {
    /// The view of the sheet of `layout`.
    fn of_sheet(
        py: Python<'_>,
        document: Py<CadDocument>,
        (width, height): (u32, u32),
        layout: u64,
        paper: Option<GivenPaper>,
        plot_styles: Option<Arc<PlotStyleTable>>,
    ) -> PyResult<Self> {
        let given = given_page(paper);
        let doc = document.get();
        let (scene, kept) = py
            .detach(|| {
                doc.read_core(|cad| {
                    let doc = cad.document();
                    (
                        SheetScene::build_plotted(doc, layout, &given, plot_styles),
                        doc.sheet_view(layout),
                    )
                })
            })
            .py()?;
        let scene = scene.ok_or_else(|| PyValueError::new_err(format!("no layout {layout}")))?;
        let mut camera = Camera::new(width, height);
        show_kept_sheet(&mut camera, &scene, kept);
        Ok(Self {
            document,
            viewport: None,
            layout: Some(layout),
            state: Mutex::new(State {
                drawn: Drawn::Sheet(Box::new(Sheet {
                    scene,
                    desk: Desk {
                        background: [128, 128, 128],
                        paper: [255, 255, 255],
                        shown: true,
                        margins: true,
                    },
                    given,
                })),
                camera,
                entered: None,
                alone: None,
                changed: None,
                style: Style::default(),
                gpu: None,
                grid: None,
                shade_on_cpu: false,
            }),
        })
    }
}

#[pymethods]
impl CadView {
    /// A `width` × `height` view of `document`, showing all of it from the
    /// view the drawing keeps (ADR 0030 D2): the tiled viewport
    /// `viewport`'s (ADR 0052), or the current one's. With `layout`, of the
    /// sheet of that layout instead (ADR 0072), on `paper`, its size and
    /// its margins in millimeters, when the drawing gives it none, and as
    /// `plot_styles` plots it, if given (ADR 0074 D4). Raises when the
    /// drawing has no such viewport or layout.
    #[new]
    #[pyo3(signature = (document, width, height, viewport = None, layout = None, paper = None, plot_styles = None))]
    #[expect(clippy::too_many_arguments, reason = "all but three are optional")]
    fn new(
        py: Python<'_>,
        document: Py<CadDocument>,
        width: u32,
        height: u32,
        viewport: Option<u64>,
        layout: Option<u64>,
        paper: Option<GivenPaper>,
        plot_styles: Option<PyRef<'_, CadPlotStyles>>,
    ) -> PyResult<Self> {
        let table = plot_styles.map(|table| table.0.clone());
        if let Some(layout) = layout {
            return Self::of_sheet(py, document, (width, height), layout, paper, table);
        }
        let doc = document.get();
        let kept = doc
            .read_core(|cad| kept_of(cad.document(), viewport))
            .py()?;
        if let (Some(id), None) = (viewport, kept) {
            return Err(PyValueError::new_err(format!("no viewport {id}")));
        }
        let scene = py
            .detach(|| {
                doc.read_core(|cad| {
                    let view = kept.map_or_else(View::default, View::of_kept);
                    Scene::build_in(cad.document(), view)
                })
            })
            .py()?;
        let mut camera = Camera::new(width, height);
        show_kept(&mut camera, &scene, kept);
        Ok(Self {
            document,
            viewport,
            layout: None,
            state: Mutex::new(State {
                drawn: Drawn::Model(Box::new(scene)),
                camera,
                entered: None,
                alone: None,
                changed: None,
                style: Style::default(),
                gpu: None,
                grid: None,
                shade_on_cpu: false,
            }),
        })
    }

    /// The document shown.
    #[getter]
    fn document(&self, py: Python<'_>) -> Py<CadDocument> {
        self.document.clone_ref(py)
    }

    /// The tiled viewport shown (ADR 0052), or `None`: the current one.
    #[getter]
    fn viewport(&self) -> Option<u64> {
        self.viewport
    }

    /// The layout whose sheet it shows (ADR 0072), or `None`: model space.
    #[getter]
    fn layout(&self) -> Option<u64> {
        self.layout
    }

    /// How a sheet is laid on the screen (ADR 0072 D3): the color around the
    /// paper, the paper's own, whether the paper's edge and its shadow are
    /// shown, else all is of its color, and whether the edge of its
    /// printable area is. Nothing on model space.
    fn set_desk(&self, background: (u8, u8, u8), paper: (u8, u8, u8), shown: bool, margins: bool) {
        if let Drawn::Sheet(sheet) = &mut self.state().drawn {
            sheet.desk = Desk {
                background: background.into(),
                paper: paper.into(),
                shown,
                margins,
            };
        }
    }

    /// The viewports of the sheet shown, in drawing order: each its id, its
    /// left, top, right and bottom in pixels, and why it shows nothing of
    /// the model, ``None`` when it does: ``"off"``, ``"perspective"``, not
    /// drawn yet, or ``"empty"``. None on model space.
    #[allow(clippy::type_complexity)]
    fn sheet_windows(&self) -> Vec<(u64, (f64, f64, f64, f64), Option<&'static str>)> {
        let state = self.state();
        let Drawn::Sheet(sheet) = &state.drawn else {
            return Vec::new();
        };
        if state.alone.is_some() {
            return Vec::new();
        }
        let windows = sheet.scene.windows().iter();
        windows
            .map(|w| {
                let (min, max) = (w.place.min(), w.place.max());
                let (left, top) = state.camera.to_screen(min.x(), max.y());
                let (right, bottom) = state.camera.to_screen(max.x(), min.y());
                let why = if w.shows() {
                    None
                } else if !w.viewport.on {
                    Some("off")
                } else if w.viewport.perspective {
                    Some("perspective")
                } else {
                    Some("empty")
                };
                (w.viewport.id, (left, top, right, bottom), why)
            })
            .collect()
    }

    /// How many different scenes of the model its viewports show: those
    /// alike share one.
    #[getter]
    fn sheet_scene_count(&self) -> usize {
        match &self.state().drawn {
            Drawn::Sheet(sheet) => sheet.scene.scene_count(),
            Drawn::Model(_) => 0,
        }
    }

    /// Brings the view up to date after a change; returns whether anything
    /// it shows changed. A sheet is seen from then on as `plot_styles`
    /// plots it, or in the drawing's own colors without one.
    #[pyo3(signature = (changes, plot_styles = None))]
    fn update(
        &self,
        py: Python<'_>,
        changes: &CadChangeSet,
        plot_styles: Option<PyRef<'_, CadPlotStyles>>,
    ) -> PyResult<bool> {
        let changes = changes.0.clone();
        let table = plot_styles.map(|table| table.0.clone());
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            doc.read_core(|cad| {
                state.entered = self.entered_in(cad.document());
                let changed = match &mut state.drawn {
                    Drawn::Model(scene) => {
                        // At another annotation scale it is built again, the
                        // changes in it.
                        let doc = cad.document();
                        scene.look(doc, doc.model_sight()) || scene.update(doc, &changes)
                    }
                    Drawn::Sheet(sheet) => {
                        let Sheet { scene, given, .. } = &mut **sheet;
                        scene.update_plotted(cad.document(), &changes, given, table)
                    }
                };
                state.follow_alone();
                changed
            })
        })
        .py()
    }

    /// Shows the model's annotations as the drawing says now: its current
    /// scale, all or only those with it, and its linetypes (ADR 0073 D5,
    /// D8). Whether anything is seen otherwise; a sheet does not go by them.
    fn show_annotations(&self, py: Python<'_>) -> PyResult<bool> {
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            doc.read_core(|cad| match &mut state.drawn {
                Drawn::Model(scene) => {
                    let doc = cad.document();
                    scene.look(doc, doc.model_sight())
                }
                Drawn::Sheet(_) => false,
            })
        })
        .py()
    }

    /// Builds the scene again from the whole document; a sheet's, seen from
    /// then on as `plot_styles` plots it, or in the drawing's own colors.
    #[pyo3(signature = (plot_styles = None))]
    fn rebuild(
        &self,
        py: Python<'_>,
        plot_styles: Option<PyRef<'_, CadPlotStyles>>,
    ) -> PyResult<()> {
        let table = plot_styles.map(|table| table.0.clone());
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            let glyphs = state.scene().complex_glyphs();
            match &mut state.drawn {
                Drawn::Model(scene) => {
                    let (view, style) = (scene.view(), scene.visual_style());
                    **scene =
                        doc.read_core(|cad| Scene::build_in_style(cad.document(), view, style))?;
                    scene.set_complex_glyphs(glyphs);
                }
                Drawn::Sheet(sheet) => {
                    let id = sheet.scene.layout();
                    let built = doc.read_core(|cad| {
                        SheetScene::build_plotted(cad.document(), id, &sheet.given, table)
                    })?;
                    // A layout that is no more stays as it was.
                    if let Some(built) = built {
                        sheet.scene = built;
                        sheet.scene.set_complex_glyphs(&glyphs);
                    }
                }
            }
            state.entered = doc.read_core(|cad| self.entered_in(cad.document()))?;
            state.follow_alone();
            Ok::<_, arq_core::CadError>(())
        })
        .py()
    }

    /// Supplies vector strokes for SHX shape elements in loaded linetypes.
    /// The application resolves files; the renderer receives copied geometry.
    fn set_linetype_glyphs(&self, glyphs: Vec<PyComplexGlyph>) -> PyResult<bool> {
        let glyphs = complex_glyphs(glyphs)?;
        Ok(match &mut self.state().drawn {
            Drawn::Model(scene) => scene.set_complex_glyphs(glyphs),
            Drawn::Sheet(sheet) => sheet.scene.set_complex_glyphs(&glyphs),
        })
    }

    /// Which way the model is seen (ADR 0030): `"top"` (the plan),
    /// `"bottom"`, `"front"`, `"back"`, `"left"`, `"right"`, `"swiso"`,
    /// `"seiso"`, `"neiso"` or `"nwiso"`; `"custom"` from any other
    /// direction (ADR 0050 D7).
    #[getter]
    fn view(&self) -> &'static str {
        self.state().scene().view().name()
    }

    /// Whether the view is drawn shaded (ADR 0057): faces lit, hiding what
    /// lies behind them, every view projected from space, the plan
    /// included; else in wireframe.
    #[getter]
    fn shaded(&self) -> bool {
        self.state().scene().shaded()
    }

    /// Draws the view shaded or in wireframe; the camera stays.
    #[setter]
    fn set_shaded(&self, py: Python<'_>, shaded: bool) -> PyResult<()> {
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            let styled = {
                let scene = state.model()?;
                doc.read_core(|cad| scene.styled(cad.document(), shaded))
                    .py()?
            };
            state.drawn = Drawn::Model(Box::new(styled));
            Ok(())
        })
    }

    /// The visual style drawn (ADR 0057), by the application's name:
    /// `"wireframe"` (for both wireframes), `"shaded"`, `"shadededges"` or
    /// `"hidden"`.
    #[getter]
    fn visual_style(&self) -> &'static str {
        self.state().scene().visual_style().name()
    }

    /// Draws the view in another visual style, by the application's name
    /// (`"2dwireframe"` and `"wireframe"` alike); the camera stays. Between
    /// two shaded styles the document is not read again. A style not drawn
    /// yet raises `ValueError`.
    #[setter]
    fn set_visual_style(&self, py: Python<'_>, name: &str) -> PyResult<()> {
        let style = VisualStyle::from_name(name)
            .ok_or_else(|| PyValueError::new_err(format!("no visual style {name:?} drawn")))?;
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            let styled = {
                let scene = state.model()?;
                doc.read_core(|cad| scene.in_style(cad.document(), style))
                    .py()?
            };
            state.drawn = Drawn::Model(Box::new(styled));
            Ok(())
        })
    }

    /// Sees the model from another preset view, showing all of it, and
    /// keeps that view in the drawing, saved with it (ADR 0030 D2; not an
    /// edit). The same view keeps the zoom. An unknown name, `"custom"`
    /// among them, raises `ValueError`.
    #[setter]
    fn set_view(&self, py: Python<'_>, name: &str) -> PyResult<()> {
        let view = View::from_name(name)
            .ok_or_else(|| PyValueError::new_err(format!("unknown view {name:?}")))?;
        self.see(py, view, false)
    }

    /// From the model toward the viewer, of length one: the view's own
    /// direction, preset or custom (ADR 0050 D7).
    #[getter]
    fn view_direction(&self) -> (f64, f64, f64) {
        let [x, y, z] = unit3(self.state().scene().view().direction());
        (x, y, z)
    }

    /// Sees the model from `direction` (toward the viewer, of any length),
    /// a preset's or any other, showing all of it, and keeps that view in
    /// the drawing, as setting `view` does; all of it even when already
    /// seen from there, as the view cube and Home show it. A direction of
    /// no length or not finite raises `ValueError`.
    fn see_from(&self, py: Python<'_>, direction: (f64, f64, f64)) -> PyResult<()> {
        self.see(py, looking(direction)?, true)
    }

    /// Turns the view to `direction` about the point at the screen's
    /// center, keeping the zoom: a step of an orbit or of an animated
    /// change of view (ADR 0050 D7). Fast when the scene keeps its
    /// entities in space (after the first view other than the plan). Kept
    /// nowhere: :meth:`keep_view` keeps the view where it ends.
    fn turn(&self, py: Python<'_>, direction: (f64, f64, f64)) -> PyResult<()> {
        let view = looking(direction)?;
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            let before = state.model()?.view();
            if before == view {
                return Ok(());
            }
            let turned = {
                let scene = state.model()?;
                doc.read_core(|cad| scene.turned(cad.document(), view))
                    .py()?
            };
            // The point at the screen's center, on the old view's plane
            // through the origin, stays at the center.
            let (across, up) = state.camera.center();
            let (right, top) = before.axes();
            let at: [f64; 3] = std::array::from_fn(|i| across * right[i] + up * top[i]);
            let (right, top) = view.axes();
            let height = state.camera.shown_height();
            state.camera.show((dot3(at, right), dot3(at, top)), height);
            state.drawn = Drawn::Model(Box::new(turned));
            Ok(())
        })
    }

    /// Keeps the view shown now in the drawing, its direction, center and
    /// height (ADR 0030 D2): where an orbit or an animation ends.
    fn keep_view(&self) -> PyResult<()> {
        self.keep(&self.state())
    }

    /// What is shown now, as a named view keeps it (ADR 0051): the
    /// direction it is seen from (toward the viewer, of length one), the
    /// middle on the view's plane (across and up), and how many model
    /// units it shows high and wide.
    fn frame(&self) -> ((f64, f64, f64), (f64, f64), f64, f64) {
        let state = self.state();
        let [x, y, z] = unit3(state.scene().view().direction());
        let camera = state.camera;
        let width = f64::from(camera.size().0) / camera.scale();
        ((x, y, z), camera.center(), camera.shown_height(), width)
    }

    /// Shows what :meth:`frame` said, seen from there, all of it in sight,
    /// high and wide, and keeps it: a view gone back to. A direction of no
    /// length or not finite raises `ValueError`.
    fn show_frame(
        &self,
        py: Python<'_>,
        direction: (f64, f64, f64),
        center: (f64, f64),
        height: f64,
        width: f64,
    ) -> PyResult<()> {
        let view = looking(direction)?;
        let sizes = [center.0, center.1, height, width];
        if sizes.iter().any(|v| !v.is_finite()) || height <= 0.0 || width <= 0.0 {
            return Err(PyValueError::new_err("a frame is finite and has a size"));
        }
        let doc = self.document.get();
        py.detach(|| {
            let mut state = self.state();
            // A sheet is always seen from above.
            if self.layout.is_none() && state.model()?.view() != view {
                let turned = {
                    let scene = state.model()?;
                    doc.read_core(|cad| scene.turned(cad.document(), view))
                        .py()?
                };
                state.drawn = Drawn::Model(Box::new(turned));
            }
            let shown = fitted(&state.camera, height, width);
            state.camera.show(center, shown);
            self.keep(&state)
        })
    }

    /// Shows the drawing's named view `name` (ADR 0051), all it kept in
    /// sight, high and wide, and keeps it, as AutoCAD restores one; returns
    /// whether it was shown: not when there is none of that name, or it is
    /// turned (a twist, which these views do not draw).
    fn see_named(&self, py: Python<'_>, name: &str) -> PyResult<bool> {
        let doc = self.document.get();
        let named = doc.read_core(|cad| cad.document().named_view(name)).py()?;
        let Some(named) = named else {
            return Ok(false);
        };
        let Some((center, height)) = View::frame(named.view) else {
            return Ok(false);
        };
        let view = View::of_kept(named.view);
        py.detach(|| {
            let mut state = self.state();
            if state.model()?.view() != view {
                let turned = {
                    let scene = state.model()?;
                    doc.read_core(|cad| scene.turned(cad.document(), view))
                        .py()?
                };
                state.drawn = Drawn::Model(Box::new(turned));
            }
            let shown = fitted(&state.camera, height, named.width);
            state.camera.show(center, shown);
            let camera = state.camera;
            doc.edit_core(|cad| keep_in(cad, self.viewport, view, camera))
                .py()
        })?;
        Ok(true)
    }

    /// The named view shown now, as :meth:`see_named` shows it (ADR 0051):
    /// the same direction, middle and size; `None` once the view is
    /// turned, zoomed or panned away from every one.
    #[getter]
    fn named_view(&self) -> PyResult<Option<String>> {
        let views = self
            .document
            .get()
            .read_core(|cad| cad.document().named_views())
            .py()?;
        let state = self.state();
        let (view, camera) = (state.scene().view(), state.camera);
        let near = |a: f64, b: f64, size: f64| (a - b).abs() <= 1e-6 * size;
        Ok(views.into_iter().find_map(|named| {
            let (center, height) = View::frame(named.view)?;
            let shown = fitted(&camera, height, named.width);
            let same = View::of_kept(named.view) == view
                && near(camera.shown_height(), shown, shown)
                && near(camera.center().0, center.0, shown)
                && near(camera.center().1, center.1, shown);
            same.then_some(named.name)
        }))
    }

    /// Whether the scene keeps its entities' polylines in space, so
    /// :meth:`turn` only projects them.
    #[getter]
    fn keeps_space(&self) -> bool {
        self.state().scene().keeps_space()
    }

    /// The image: `width * height * 4` bytes, RGBA, premultiplied alpha
    /// (`QImage.Format.Format_RGBA8888_Premultiplied`), rows top to bottom;
    /// the grid under the drawing, its lines spaced for `ratio`, Qt's
    /// device pixel ratio.
    #[pyo3(signature = (ratio = 1.0))]
    fn render<'py>(&self, py: Python<'py>, ratio: f32) -> Bound<'py, PyBytes> {
        let image = py.detach(|| {
            let state = self.state();
            let under = self.grid_lines(&state, ratio);
            state.painted(&under, ratio)
        });
        PyBytes::new(py, &image.pixels)
    }

    /// The hatch `areas` would make as `look` says, still not made, as it
    /// would be seen: over the drawing's fills and under its lines, painted
    /// again over it, on a transparent background. Its place in the view,
    /// `(left, top, width, height)` in pixels, and those pixels as
    /// `render()` gives them; None when nothing of it is in the view or the
    /// view is not the plan.
    #[allow(clippy::needless_pass_by_value)]
    fn hatch_preview<'py>(
        &self,
        py: Python<'py>,
        areas: Vec<PyRef<'_, CadHatchArea>>,
        look: PyRef<'_, CadHatchLook>,
    ) -> PyResult<Option<(PixelBox, Bound<'py, PyBytes>)>> {
        let areas: Vec<_> = areas.iter().map(|area| area.0.clone()).collect();
        let around = areas.iter().map(arq_core::FoundArea::bounds);
        let Some(bounds) = around.reduce(arq_geometry::Bounds2::union) else {
            return Ok(None);
        };
        let place = {
            let state = self.state();
            if state.scene().view() != View::Top {
                return Ok(None);
            }
            let (min, max) = (bounds.min(), bounds.max());
            let (left, top) = state.lens().to_screen(min.x(), max.y());
            let (right, bottom) = state.lens().to_screen(max.x(), min.y());
            let (width, height) = state.lens().size();
            // A pixel more all round, for the smoothing of its edges.
            let near = |from: f64, size: u32| (from.floor() - 1.0).clamp(0.0, f64::from(size));
            let far = |to: f64, size: u32| (to.ceil() + 1.0).clamp(0.0, f64::from(size));
            let (left, top) = (near(left, width) as u32, near(top, height) as u32);
            let (right, bottom) = (far(right, width) as u32, far(bottom, height) as u32);
            (
                left,
                top,
                right.saturating_sub(left),
                bottom.saturating_sub(top),
            )
        };
        let (left, top, width, height) = place;
        if width == 0 || height == 0 {
            return Ok(None);
        }
        let items = self
            .document
            .get()
            .read(|cad| cad.document().hatches_preview(&areas, &look.0))?
            .py()?;
        let image = py.detach(|| {
            let state = self.state();
            let camera = state.lens().part(left, top, width, height);
            arq_render::render_hatch(items, state.scene(), &camera, state.style)
        });
        Ok(Some((place, PyBytes::new(py, &image.pixels))))
    }

    /// Presents the view with the GPU straight into a native window (ADR
    /// 0034), `QWidget.winId()` as an integer, of the window `system`:
    /// `"x11"`, with `display` Qt's `Display*`
    /// (`QGuiApplication.nativeInterface().display()`); `"win32"`, the
    /// window an `HWND`; or `"appkit"`, an `NSView*`; `display` is ignored
    /// but on X11. `antialias` asks for 4× multisampling, where a hardware
    /// adapter offers it; it doubles a frame's time on the reference
    /// machine. `adapter` is the graphics card to draw with, `(index, name)`
    /// as `list_gpu_adapters` lists it, the name checked; None takes the one
    /// `backend` prefers, the discrete card where there are two. Returns
    /// `(backend, adapter, device_type)`. The window
    /// and the connection must outlive the attachment: call
    /// `detach_window()` before the widget goes. An unknown backend raises
    /// `ValueError`; a GPU that cannot draw there, `RuntimeError`, and the
    /// view stays as it was.
    #[pyo3(signature = (backend, display, window, antialias = false, system = "x11", adapter = None))]
    #[allow(clippy::too_many_arguments)]
    fn attach_window(
        &self,
        py: Python<'_>,
        backend: &str,
        display: usize,
        window: u64,
        antialias: bool,
        system: &str,
        adapter: Option<(usize, String)>,
    ) -> PyResult<(String, String, String)> {
        let backend = GpuBackend::parse(backend).map_err(PyValueError::new_err)?;
        let system = crate::gpu::WindowSystem::parse(system).map_err(PyValueError::new_err)?;
        let (width, height) = self.state().camera.size();
        let renderer = py
            .detach(|| {
                // SAFETY: the caller's contract above: Qt keeps the window
                // and its display alive until `detach_window`.
                let (instance, surface) =
                    unsafe { crate::gpu::window_surface(backend, system, display, window) }?;
                GpuRenderer::for_surface(
                    backend,
                    instance,
                    surface,
                    (width, height),
                    antialias,
                    adapter.as_ref().map(|(i, name)| (*i, name.as_str())),
                )
            })
            .map_err(PyRuntimeError::new_err)?;
        let adapter = renderer.adapter().clone();
        self.state().gpu = Some(renderer);
        Ok((adapter.backend, adapter.adapter, adapter.device_type))
    }

    /// Stops presenting into the window; `render()` keeps working.
    fn detach_window(&self) {
        self.state().gpu = None;
    }

    /// Whether the CPU paints the shaded styles and the GPU, presenting,
    /// shows its image with the overlay over it (ADR 0064 D1). The
    /// wireframe styles stay the GPU's.
    #[getter]
    fn shade_on_cpu(&self) -> bool {
        self.state().shade_on_cpu
    }

    /// Lets the CPU paint the shaded styles while the GPU presents, or not.
    fn set_shade_on_cpu(&self, on: bool) {
        self.state().shade_on_cpu = on;
    }

    /// `(backend, adapter, device_type)` of the GPU presenting into a window,
    /// or `None` when no window is attached.
    #[getter]
    fn gpu(&self) -> Option<(String, String, String)> {
        let state = self.state();
        let adapter = state.gpu.as_ref()?.adapter();
        Some((
            adapter.backend.clone(),
            adapter.adapter.clone(),
            adapter.device_type.clone(),
        ))
    }

    /// Draws the view into the attached window with the GPU, the overlays
    /// over it (ADR 0034 D3, D4), in logical pixels scaled by `ratio`:
    /// `items` in order, each `("stroke", points, (r, g, b, a), width,
    /// dashed, closed, crisp)`, `("fill", (x0, y0), (x1, y1), (r, g, b,
    /// a))`, `("polygon", points, (r, g, b, a))` (convex), `("picture",
    /// width, height, pixels, at, across, down)`, an RGBA premultiplied
    /// image on the parallelogram from `at` along `across` and `down`
    /// (ADR 0050 D5), or `("outlines", entity_ids, (r, g, b, a), width,
    /// moved)`, the strokes [`Self::outline_image`] paints; `labels` as `(x, y, width, height, pixels)` in physical pixels,
    /// RGBA premultiplied, as Qt painted them. Panning and zooming only move
    /// what the GPU keeps. With `shade_on_cpu`, or on a card that cannot
    /// shade (no clamped depth bias), and a shaded style the CPU
    /// paints the drawing and the grid, and the GPU shows its picture with
    /// the overlay over it (ADR 0064 D1); `fresh` False says nothing changed
    /// but the overlay since the last frame, so the picture on the card is
    /// drawn again. On an error the window is detached and `RuntimeError`
    /// raised, so the caller draws with `render()` instead (ADR 0034 D5); a
    /// malformed item raises `ValueError`.
    #[pyo3(signature = (items = Vec::new(), labels = Vec::new(), ratio = 1.0, fresh = true))]
    fn present(
        &self,
        py: Python<'_>,
        items: Vec<Bound<'_, PyAny>>,
        labels: Vec<(i32, i32, u32, u32, Vec<u8>)>,
        ratio: f32,
        fresh: bool,
    ) -> PyResult<()> {
        let overlay = overlay(&items, labels, ratio, |ids, moved| {
            self.state().outlined_ids(ids, moved)
        })?;
        py.detach(|| {
            let mut state = self.state();
            // Also where the card cannot shade (the GT 730, ADR 0064 D1).
            let asked = state.shade_on_cpu;
            let on_cpu =
                state.shaded(ratio) && state.gpu.as_ref().is_some_and(|g| g.shades_on_cpu(asked));
            // The CPU paints again only what changed: else the GPU draws
            // the picture it has.
            let painted = (on_cpu
                && (fresh
                    || !state
                        .gpu
                        .as_ref()
                        .is_some_and(|g| g.holds_image(state.camera.size()))))
            .then(|| {
                let under = self.grid_lines(&state, ratio);
                state.painted(&under, ratio)
            });
            let under = if on_cpu {
                Overlay::default()
            } else {
                Overlay {
                    items: self.grid_lines(&state, ratio),
                    labels: Vec::new(),
                    ratio,
                }
            };
            let State {
                drawn,
                camera,
                style,
                gpu,
                alone,
                ..
            } = &mut *state;
            let Some(renderer) = gpu.as_mut() else {
                return Err("no window attached".to_owned());
            };
            let result = if on_cpu {
                renderer.present_image(painted.as_ref(), camera, &overlay)
            } else {
                let mut whole =
                    |scene| renderer.present_over(scene, camera, *style, &under, &overlay);
                match drawn {
                    Drawn::Model(scene) => whole(scene),
                    Drawn::Sheet(sheet) => {
                        match alone.and_then(|(id, _)| sheet.scene.scene_of(id)) {
                            Some(scene) => whole(scene),
                            None => renderer
                                .present_sheet(&sheet.frame(camera, *style, ratio), &overlay),
                        }
                    }
                }
            };
            if result.is_err() {
                *gpu = None;
            }
            result
        })
        .map_err(PyRuntimeError::new_err)
    }

    /// A new size in pixels; the center and scale stay.
    fn resize(&self, width: u32, height: u32) {
        self.state().camera.resize(width, height);
    }

    /// Shows everything drawn (zoom extents); `False` when nothing is.
    /// What it shows is kept in the drawing (ADR 0030 D2).
    /// Through a viewport entered and not locked, everything of the model
    /// it sees: an edit, see :meth:`take_changes`.
    fn zoom_extents(&self) -> PyResult<bool> {
        let mut state = self.state();
        let through = self.look_through(&mut state, |window, sheet, scene| {
            scene
                .bounds()
                .map(|bounds| window.view_of_all(sheet, bounds))
        })?;
        if through {
            return Ok(true);
        }
        let Some(bounds) = state.bounds() else {
            return Ok(false);
        };
        state.camera.fit(bounds);
        self.keep(&state)?;
        Ok(true)
    }

    /// Shows what the drawing keeps (ADR 0030 D2, as AutoCAD opens it):
    /// its center and height, when its view is the one shown and they
    /// show some of the drawing; else everything drawn. Keeps nothing:
    /// for opening, and for a window still finding its size. Returns
    /// whether the kept view was shown.
    fn zoom_kept(&self) -> PyResult<bool> {
        let (kept, sheet) = self
            .document
            .get()
            .read_core(|cad| {
                let doc = cad.document();
                (
                    kept_of(doc, self.viewport),
                    self.layout.and_then(|id| doc.sheet_view(id)),
                )
            })
            .py()?;
        let mut state = self.state();
        if state.alone.is_some() {
            return Ok(true);
        }
        let State { drawn, camera, .. } = &mut *state;
        Ok(match drawn {
            Drawn::Model(scene) => show_kept(camera, scene, kept),
            Drawn::Sheet(own) => show_kept_sheet(camera, &own.scene, sheet),
        })
    }

    /// What zooming and panning through a viewport of the sheet changed in
    /// the drawing since this was last asked, already shown here; ``None``
    /// when nothing. They are edits, one undo step while they go on.
    fn take_changes(&self) -> Option<CadChangeSet> {
        self.state().changed.take().map(CadChangeSet)
    }

    /// Reads again which viewport of the sheet the drawing says is
    /// entered: from then on pixels are the model's as it shows it, and
    /// what is picked too; with none, the paper's.
    fn follow_entered(&self) -> PyResult<()> {
        let mut state = self.state();
        state.entered = self
            .document
            .get()
            .read_core(|cad| self.entered_in(cad.document()))
            .py()?;
        state.follow_alone();
        Ok(())
    }

    /// Has the viewport entered take the whole view, its middle in the
    /// middle and all of it in sight (ADR 0072 D4): nothing of the drawing changes, whatever is then
    /// zoomed or panned. It ends when that viewport is left. Whether one is
    /// maximized.
    fn maximize(&self) -> bool {
        let mut state = self.state();
        if state.alone.is_some() {
            return true;
        }
        let Some(window) = state.window() else {
            return false;
        };
        let (sheet, eye) = (state.camera, window.camera(&state.camera));
        let middle = window.place.center();
        let (x, y) = sheet.to_screen(middle.x(), middle.y());
        let units = sheet.scale() / eye.scale();
        let size = (window.place.width() * units, window.place.height() * units);
        let id = window.viewport.id;
        state
            .camera
            .show(eye.to_world(x, y), fitted(&sheet, size.1, size.0));
        state.alone = Some((id, sheet));
        true
    }

    /// The viewport maximized; ``None`` when none is.
    #[getter]
    fn maximized(&self) -> Option<u64> {
        self.state().alone.map(|(id, _)| id)
    }

    /// Pixel ``(x, y)``, or the closest one of the viewport entered: where
    /// a window of selection ends, which takes nothing out of sight.
    fn held(&self, x: f64, y: f64) -> (f64, f64) {
        self.state().held(x, y)
    }

    /// Whether pixel ``(x, y)`` is where the current space is seen: always,
    /// but for a viewport entered, whose edge ends it.
    fn shows_at(&self, x: f64, y: f64) -> bool {
        self.state().sees(x, y)
    }

    /// The viewport of the sheet entered; ``None`` on the paper, and on
    /// model space.
    #[getter]
    fn entered(&self) -> Option<u64> {
        let state = self.state();
        let alone = state.alone.map(|(id, _)| id);
        alone.or_else(|| state.window().map(|w| w.viewport.id))
    }

    /// The viewport under pixel ``(x, y)`` that shows something of the
    /// model, the last drawn first; ``None`` when there is none.
    fn window_at(&self, x: f64, y: f64) -> Option<u64> {
        let state = self.state();
        let Drawn::Sheet(sheet) = &state.drawn else {
            return None;
        };
        if state.alone.is_some() {
            return None;
        }
        let (u, v) = state.camera.to_world(x, y);
        let at = arq_geometry::Point2::new(u, v).ok()?;
        let mut windows = sheet.scene.windows().iter().rev();
        windows
            .find(|w| w.shows() && w.holds(at))
            .map(|w| w.viewport.id)
    }

    /// The edge of the viewport entered in pixels, as closed paths: its
    /// rectangle, or the shape it is clipped to; empty on the paper.
    fn entered_edge(&self) -> Vec<Vec<(f64, f64)>> {
        let state = self.state();
        state
            .window()
            .map_or_else(Vec::new, |w| w.edge(&state.camera))
    }

    /// Zooms by `factor` (above 1 closer) about the pixel `(x, y)`, which
    /// keeps showing the same world point: zooming with the wheel. Kept in
    /// the drawing (ADR 0030 D2).
    /// Through a viewport entered and not locked, the model in it: an edit,
    /// see :meth:`take_changes`.
    fn zoom_at(&self, x: f64, y: f64, factor: f64) -> PyResult<()> {
        let mut state = self.state();
        let through = self.look_through(&mut state, |window, sheet, _| {
            let mut eye = window.camera(sheet);
            eye.zoom_at(x, y, factor);
            Some(window.view_as(sheet, &eye))
        })?;
        if through {
            return Ok(());
        }
        state.camera.zoom_at(x, y, factor);
        self.keep(&state)
    }

    /// Moves the view by a drag of `(dx, dy)` pixels. Kept in the drawing
    /// (ADR 0030 D2).
    /// Through a viewport entered and not locked, the model in it: an edit,
    /// see :meth:`take_changes`.
    fn pan(&self, dx: f64, dy: f64) -> PyResult<()> {
        let mut state = self.state();
        let through = self.look_through(&mut state, |window, sheet, _| {
            let mut eye = window.camera(sheet);
            eye.pan(dx, dy);
            Some(window.view_as(sheet, &eye))
        })?;
        if through {
            return Ok(());
        }
        state.camera.pan(dx, dy);
        self.keep(&state)
    }

    /// Pixel `(x, y)` to world coordinates; outside the plan, to the
    /// view's plane (across, up).
    fn to_world(&self, x: f64, y: f64) -> (f64, f64) {
        self.state().lens().to_world(x, y)
    }

    /// World `(x, y)` to pixels.
    fn to_screen(&self, x: f64, y: f64) -> (f64, f64) {
        self.state().lens().to_screen(x, y)
    }

    /// World origin in physical pixels and projected positive X/Y/Z directions.
    /// Directions use screen coordinates (Y down), independent of zoom, so a
    /// presentation overlay can keep a fixed logical-pixel size.
    #[getter]
    fn world_axes(&self) -> ProjectedAxes {
        let state = self.state();
        let (right, up) = state.scene().view().axes();
        (
            state.lens().to_screen(0.0, 0.0),
            std::array::from_fn(|i| (right[i], -up[i])),
        )
    }

    /// Exact XYZ reference point nearest the cursor in screen pixels: the
    /// first of [`Self::snap_points3`], or `None`.
    fn snap_point3(
        &self,
        x: f64,
        y: f64,
        aperture: f64,
        modes: Vec<String>,
    ) -> PyResult<Option<SpatialSnap>> {
        Ok(self
            .snap_points3(x, y, aperture, modes, false)?
            .into_iter()
            .next())
    }

    /// Every snap in space for the cursor, the one to take first, the rest
    /// what Tab steps through (milestone 02.16). END/MID/CEN/GCE/NOD/QUA/INS
    /// and APP only; other modes do not invent a depth. The points within
    /// the aperture come closest first, each place once, the one nearest
    /// the viewer kept (a point snap rather than APP); then CEN, INS and
    /// GCE of the object under the cursor, wherever their point is. APP
    /// is where two of what is drawn seem to cross, on the nearer one
    /// ([`arq_render::apparent_intersections`]). With `every`, all of
    /// them; without, the points within the aperture when there are any,
    /// else the object's, as cheap as finding the first. No document
    /// mutation.
    #[pyo3(signature = (x, y, aperture, modes, every = false))]
    fn snap_points3(
        &self,
        x: f64,
        y: f64,
        aperture: f64,
        modes: Vec<String>,
        every: bool,
    ) -> PyResult<Vec<SpatialSnap>> {
        if ![x, y, aperture].iter().all(|v| v.is_finite()) || aperture < 0.0 {
            return Err(PyValueError::new_err(
                "cursor and aperture must be finite; aperture must be nonnegative",
            ));
        }
        if modes.is_empty() {
            return Ok(Vec::new());
        }
        let wanted = |kind: arq_core::SnapKind| {
            modes
                .iter()
                .any(|mode| mode.eq_ignore_ascii_case(kind.name()))
        };
        let state = self.state();
        let (u, v) = state.lens().to_world(x, y);
        let radius = aperture / state.lens().scale();
        let view = state.scene().view();
        let (right, up) = view.axes();
        let origin = arq_geometry::Point3::new(
            u * right[0] + v * up[0],
            u * right[1] + v * up[1],
            u * right[2] + v * up[2],
        )
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
        let dir = view.direction();
        let direction = arq_geometry::Vector3::new(dir[0], dir[1], dir[2])
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        let apparent = wanted(arq_core::SnapKind::ApparentIntersection);
        let doc = self.document.get();
        let (ids, points, paths) = doc
            .read_core(|cad| {
                let ids = cad.query_point_ray(origin, direction, radius)?;
                let document = cad.document();
                let points = document.reference_points3(&ids);
                let paths: Vec<Vec<arq_geometry::Point3>> = if apparent {
                    document
                        .space_drawing_of(&ids)
                        .into_iter()
                        .filter(|item| !item.text_box)
                        .map(|item| item.points().into_owned())
                        .collect()
                } else {
                    Vec::new()
                };
                Ok::<_, arq_core::CadError>((ids, points, paths))
            })
            .py()?
            .py()?;
        let depth_of = |p: arq_geometry::Point3| p.x() * dir[0] + p.y() * dir[1] + p.z() * dir[2];
        // (distance, depth, whether a point snap, the snap)
        let mut near: Vec<(f64, f64, bool, SpatialSnap)> = Vec::new();
        for (kind, point) in points {
            if !wanted(kind) {
                continue;
            }
            let (pu, pv) = view.project(point);
            let screen = state.lens().to_screen(pu, pv);
            let distance = (screen.0 - x).hypot(screen.1 - y);
            if distance <= aperture {
                near.push((
                    distance,
                    depth_of(point),
                    true,
                    (kind.name(), (point.x(), point.y(), point.z()), screen),
                ));
            }
        }
        for found in arq_render::apparent_intersections(&paths, view, (u, v), radius) {
            let screen = state.lens().to_screen(found.at.0, found.at.1);
            let distance = (screen.0 - x).hypot(screen.1 - y);
            let p = found.point;
            near.push((
                distance,
                depth_of(p),
                false,
                (
                    arq_core::SnapKind::ApparentIntersection.name(),
                    (p.x(), p.y(), p.z()),
                    screen,
                ),
            ));
        }
        near.sort_by(|a, b| a.0.total_cmp(&b.0).then(b.1.total_cmp(&a.1)));
        let tie = arq_geometry::Tolerance::default().linear();
        let mut out: Vec<(f64, f64, bool, SpatialSnap)> = Vec::with_capacity(near.len());
        for item in near {
            let same = |kept: &&mut (f64, f64, bool, SpatialSnap)| {
                (kept.3.2.0 - item.3.2.0).hypot(kept.3.2.1 - item.3.2.1) <= tie
            };
            match out.iter_mut().find(same) {
                // A point snap wins over APP at one place, then the
                // point nearest the viewer.
                Some(kept)
                    if (item.2 && !kept.2) || (item.2 == kept.2 && item.1 > kept.1 + tie) =>
                {
                    *kept = item;
                }
                Some(_) => {}
                None => out.push(item),
            }
        }
        let mut out: Vec<SpatialSnap> = out.into_iter().map(|item| item.3).collect();
        if !every && !out.is_empty() {
            return Ok(out);
        }
        let whole = [
            arq_core::SnapKind::Center,
            arq_core::SnapKind::Insertion,
            arq_core::SnapKind::GeometricCenter,
        ];
        if whole.into_iter().any(wanted) {
            let at = arq_geometry::Point2::new(u, v)
                .map_err(|e| PyValueError::new_err(e.to_string()))?;
            if let Some(id) = state.scene().pick_candidates(&ids, at, radius) {
                let found = doc
                    .read_core(|cad| {
                        let document = cad.document();
                        let mut points = document.reference_points3(&[id]);
                        points.retain(|(kind, _)| *kind == arq_core::SnapKind::Center);
                        points.extend(document.object_points3(id));
                        points
                    })
                    .py()?;
                let mut object: Vec<(f64, SpatialSnap)> = Vec::new();
                for (kind, point) in found {
                    if !whole.contains(&kind) || !wanted(kind) {
                        continue;
                    }
                    let (pu, pv) = view.project(point);
                    let screen = state.lens().to_screen(pu, pv);
                    let distance = (screen.0 - x).hypot(screen.1 - y);
                    object.push((
                        distance,
                        (kind.name(), (point.x(), point.y(), point.z()), screen),
                    ));
                }
                object.sort_by(|a, b| a.0.total_cmp(&b.0));
                for (_, snap) in object {
                    if !out
                        .iter()
                        .any(|kept| (kept.2.0 - snap.2.0).hypot(kept.2.1 - snap.2.1) <= tie)
                    {
                        out.push(snap);
                    }
                }
            }
        }
        Ok(out)
    }

    /// The entity drawn under pixel `(x, y)`, within `aperture` pixels, in
    /// any view (ADR 0030); `None` if none is that close.
    fn pick(&self, x: f64, y: f64, aperture: f64) -> Option<u64> {
        let state = self.state();
        let (u, v) = state.lens().to_world(x, y);
        let at = arq_geometry::Point2::new(u, v).ok()?;
        if !state.sees(x, y) {
            return None;
        }
        state.scene().pick(at, aperture / state.lens().scale())
    }

    /// What a window from pixel `(x0, y0)` to `(x1, y1)` selects, or with
    /// `crossing` a crossing, in any view (ADR 0030), in drawing order.
    fn select_window(&self, x0: f64, y0: f64, x1: f64, y1: f64, crossing: bool) -> Vec<u64> {
        let state = self.state();
        // Through a viewport, what it shows and no more.
        let corner = |x: f64, y: f64| {
            let (x, y) = state.held(x, y);
            let (u, v) = state.lens().to_world(x, y);
            arq_geometry::Point2::new(u, v).ok()
        };
        match (corner(x0, y0), corner(x1, y1)) {
            (Some(a), Some(b)) => state
                .scene()
                .select_window(arq_geometry::Bounds2::new(a, b), crossing),
            _ => Vec::new(),
        }
    }

    /// The point of the XY plane (z = 0) under pixel `(x, y)`, where a
    /// picked point falls in any view (ADR 0030 D4); in plan, as
    /// `to_world`. `None` where the view sees the plane edge on.
    fn plane_point(&self, x: f64, y: f64) -> Option<(f64, f64)> {
        let state = self.state();
        let (u, v) = state.lens().to_world(x, y);
        state.scene().view().plane_point(u, v)
    }

    /// A point of the XY plane (z = 0) to pixels, in any view; in plan, as
    /// `to_screen`.
    fn plane_to_screen(&self, x: f64, y: f64) -> (f64, f64) {
        let state = self.state();
        let view = state.scene().view();
        let (right, up) = view.axes();
        let (u, v) = (x * right[0] + y * right[1], x * up[0] + y * up[1]);
        state.lens().to_screen(u, v)
    }

    /// A path of the XY plane, each vertex with the bulge of the segment
    /// leaving it, in pixels as this view sees it, closed back to its first
    /// point when `closed`: a shape being drawn, before it is an entity
    /// (RECTANG's preview).
    #[pyo3(signature = (vertices, closed = true))]
    fn path_outline(&self, vertices: Vec<(PyPoint, f64)>, closed: bool) -> Vec<(f64, f64)> {
        let state = self.state();
        let path: Vec<_> = vertices.into_iter().map(|(p, b)| (p.0, b)).collect();
        arq_render::path_outline(&state.lens(), state.scene().view(), &path, closed)
    }

    /// The outlines of these entities in pixels, as polylines, for an
    /// overlay painted over the image (selection, highlight; ADR 0016 D4):
    /// curves fine enough for their size on screen, texts and entities not
    /// drawn yet as their boxes. Hidden or unknown entities give nothing.
    fn outlines(&self, entity_ids: Vec<u64>) -> Vec<Vec<(f64, f64)>> {
        self.state().outlined_ids(&entity_ids, None)
    }

    /// :meth:`outlines` painted in ``rgba``, ``width`` pixels wide, on a
    /// transparent background: ``width * height * 4`` bytes of the view's
    /// size, as :meth:`render` gives them, to lay thousands of them over the
    /// drawing at once. Moved first by ``moved``, an affine map in pixels
    /// ``(m11, m12, m21, m22, dx, dy)`` as Qt's, when given.
    #[allow(clippy::needless_pass_by_value)]
    #[pyo3(signature = (entity_ids, rgba, width, moved = None))]
    fn outline_image<'py>(
        &self,
        py: Python<'py>,
        entity_ids: Vec<u64>,
        rgba: Rgba,
        width: f32,
        moved: Option<AffineMap>,
    ) -> Bound<'py, PyBytes> {
        let image = py.detach(|| {
            let (paths, size) = {
                let state = self.state();
                (state.outlined_ids(&entity_ids, moved), state.camera.size())
            };
            arq_render::outline_image(&paths, size, [rgba.0, rgba.1, rgba.2, rgba.3], width)
        });
        PyBytes::new(py, &image.pixels)
    }

    /// Bounded read-only ARRAYRECT outlines, shown/total copied cells.
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn rectangular_array_outlines(
        &self,
        entity_ids: Vec<u64>,
        rows: usize,
        columns: usize,
        row_spacing: f64,
        column_spacing: f64,
        angle: f64,
    ) -> PyResult<(Vec<Vec<(f64, f64)>>, usize, usize)> {
        if self.state().scene().view() != View::Top {
            return Err(arq_core::CadError::InvalidOperation(
                "ARRAYRECT preview requires the Top view".into(),
            ))
            .py();
        }
        let (grid, ids) = self
            .document
            .get()
            .read(|cad| {
                cad.rectangular_array_preview_plan(
                    &entity_ids,
                    rows,
                    columns,
                    row_spacing,
                    column_spacing,
                    angle,
                )
            })?
            .py()?;
        let state = self.state();
        let result =
            arq_render::rectangular_array_outline(state.scene(), &state.lens(), &ids, grid)
                .map_err(arq_core::CadError::from)
                .py()?;
        Ok((result.paths, result.shown_cells, result.total_cells))
    }

    /// Top-view read-only STRETCH outlines; errors leave document and view alone.
    fn stretch_outlines(
        &self,
        entity_ids: Vec<u64>,
        offset: PyVector,
        crossing: Vec<(u64, CadBounds2)>,
        polygons: Vec<(u64, Vec<PyPoint>)>,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        if self.state().scene().view() != View::Top {
            return Err(arq_core::CadError::InvalidOperation(
                "STRETCH preview requires the Top view".into(),
            ))
            .py();
        }
        let areas: Vec<_> = crossing.into_iter().map(|(id, b)| (id, b.0)).collect();
        // One validation per distinct polygon: the viewport repeats the
        // selection's polygon for every entity, on every cursor move.
        let polygons = arq_geometry::selection_polygons(
            polygons
                .into_iter()
                .map(|(id, points)| (id, points.into_iter().map(|p| p.0).collect())),
            arq_geometry::Tolerance::DEFAULT,
        )
        .map_err(arq_core::CadError::from)
        .py()?;
        let shapes = self
            .document
            .get()
            .read(|cad| cad.stretch_preview(&entity_ids, offset.0, &areas, &polygons))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// The grid of the table TABLE would make at `at`, in pixels, as
    /// polylines, following the cursor (arguments as
    /// `CadDocument.add_table`): or, from a window's first `corner` to `at`,
    /// the one that fills it, where the columns or the data rows may be
    /// None (as `CadDocument.table_in_window`). Changes nothing.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (at, columns, column_width, data_rows, row_lines = 1, style = None, corner = None, row_kinds = None, extras = None))]
    fn table_outlines(
        &self,
        at: PyPoint,
        columns: Option<usize>,
        column_width: f64,
        data_rows: Option<usize>,
        row_lines: usize,
        style: Option<String>,
        corner: Option<PyPoint>,
        row_kinds: Option<[String; 3]>,
        extras: Option<crate::table_styles::Extras>,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let extras: arq_core::TableExtras = extras.map(Into::into).unwrap_or_default();
        let row_kinds = row_kinds.map(crate::documents::row_kinds_of).transpose()?;
        let grid = self
            .document
            .get()
            .read(|cad| {
                let doc = cad.document();
                let spec = match corner {
                    Some(corner) => doc.table_in_window(&arq_core::TableWindow {
                        first: corner.0,
                        second: at.0,
                        columns,
                        column_width,
                        data_rows,
                        row_lines,
                        style,
                        row_kinds,
                        extras,
                    })?,
                    None => arq_core::TableSpec {
                        insertion: at.0,
                        columns: columns.unwrap_or(1),
                        column_width,
                        data_rows: data_rows.unwrap_or(1),
                        row_lines,
                        style,
                        texts: Vec::new(),
                        row_kinds,
                        extras,
                    },
                };
                doc.table_preview(&spec)
            })?
            .map_err(arq_core::CadError::from)
            .py()?;
        self.outlines_of(grid)
    }

    /// The dimension DIMLINEAR or DIMALIGNED would make, in pixels, as
    /// polylines: its preview following the cursor (arguments as
    /// `CadDocument.add_dimension`). Changes nothing.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (first, second, location, aligned = false, rotation = 0.0, text = None, text_angle = None))]
    fn dimension_outlines(
        &self,
        first: PyPoint,
        second: PyPoint,
        location: PyPoint,
        aligned: bool,
        rotation: f64,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let spec = crate::documents::dimension_spec(
            first, second, location, aligned, rotation, text, text_angle,
        );
        let (shapes, _) = self
            .document
            .get()
            .read(|cad| cad.dimension_preview(&spec))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// The radius or diameter DIMRADIUS or DIMDIAMETER would make, in
    /// pixels, as polylines: its preview following the cursor (arguments
    /// as `CadDocument.add_radial_dimension`). Changes nothing.
    #[pyo3(signature = (center, radius, location, diameter = false, text = None, text_angle = None))]
    fn radial_dimension_outlines(
        &self,
        center: PyPoint,
        radius: f64,
        location: PyPoint,
        diameter: bool,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let spec =
            crate::documents::radial_spec(center, radius, location, diameter, text, text_angle);
        let (shapes, _) = self
            .document
            .get()
            .read(|cad| cad.radial_dimension_preview(&spec))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// The angular dimension DIMANGULAR would make, in pixels, as
    /// polylines: its preview following the cursor (arguments as
    /// `CadDocument.add_angular_dimension`). Changes nothing.
    #[pyo3(signature = (points, location, lines = false, quadrant = None, text = None, text_angle = None))]
    fn angular_dimension_outlines(
        &self,
        points: Vec<PyPoint>,
        location: PyPoint,
        lines: bool,
        quadrant: Option<PyPoint>,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let spec =
            crate::documents::angular_spec(&points, location, lines, quadrant, text, text_angle)?;
        let (shapes, _) = self
            .document
            .get()
            .read(|cad| cad.angular_dimension_preview(&spec))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// The dimension DIMBASELINE or DIMCONTINUE would make, in pixels, as
    /// polylines: its preview following the cursor (arguments as
    /// `CadDocument.add_chained_dimension`). Changes nothing.
    #[pyo3(signature = (base, point, continued = false, from_point = 0))]
    fn chained_dimension_outlines(
        &self,
        base: u64,
        point: PyPoint,
        continued: bool,
        from_point: usize,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let spec = crate::documents::chained_spec(base, point, continued, from_point);
        let (shapes, _) = self
            .document
            .get()
            .read(|cad| cad.chained_dimension_preview(&spec))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// Dimension `entity_id` with grip `index` dragged to `point`, in
    /// pixels, as polylines: the grip's preview (`CadDocument.
    /// set_dimension_grip`). Changes nothing.
    fn dimension_grip_outlines(
        &self,
        entity_id: u64,
        index: usize,
        point: PyPoint,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let shapes = self
            .document
            .get()
            .read(|cad| cad.dimension_grip_preview(entity_id, index, point.0))?
            .py()?;
        let state = self.state();
        Ok(state.outlined(&shapes))
    }

    /// What some objects draw at their other scales, in pixels, as polylines,
    /// texts as their boxes: to be laid over the drawing while they are
    /// selected.
    fn other_places_outlines(&self, places: &CadOtherPlaces) -> Vec<Vec<(f64, f64)>> {
        self.state().outlined(&places.0)
    }

    /// Table `entity_id` with grip `index` dragged to `point`, in pixels: the
    /// lines of its rows and columns, the grip's preview (`CadDocument.
    /// set_table_grip`). Changes nothing.
    fn table_grip_outlines(
        &self,
        entity_id: u64,
        index: usize,
        point: PyPoint,
    ) -> PyResult<Vec<Vec<(f64, f64)>>> {
        let lines = self
            .document
            .get()
            .read(|cad| cad.table_grip_preview(entity_id, index, point.0))?
            .py()?;
        self.outlines_of(lines)
    }

    /// Width in pixels.
    #[getter]
    fn width(&self) -> u32 {
        self.state().lens().size().0
    }

    /// Height in pixels.
    #[getter]
    fn height(&self) -> u32 {
        self.state().lens().size().1
    }

    /// Pixels per model unit.
    #[getter]
    fn scale(&self) -> f64 {
        self.state().lens().scale()
    }

    /// The world point at the middle of the view.
    #[getter]
    fn center(&self) -> (f64, f64) {
        self.state().lens().center()
    }

    /// The box around everything drawn; `None` when nothing is.
    #[getter]
    fn bounds(&self) -> Option<CadBounds2> {
        self.state().bounds().map(CadBounds2)
    }

    /// How many shapes the view draws.
    #[getter]
    fn shape_count(&self) -> usize {
        self.state().scene().shape_count()
    }

    /// Background color, `(r, g, b)`.
    #[getter]
    fn background(&self) -> (u8, u8, u8) {
        let [r, g, b] = self.state().style.background;
        (r, g, b)
    }

    #[setter]
    fn set_background(&self, rgb: (u8, u8, u8)) {
        self.state().style.background = [rgb.0, rgb.1, rgb.2];
    }

    /// The grid's colors, `(minor, major)`, each `(r, g, b, a)` straight
    /// alpha; or `None`, no grid drawn, as at first. Drawn under the
    /// drawing, on its XY plane, as the drawing's grid settings say when
    /// the view is drawn (02.18).
    #[getter]
    fn grid_colors(&self) -> Option<GridColors> {
        self.state().grid.map(|look| {
            let t = |c: [u8; 4]| (c[0], c[1], c[2], c[3]);
            (t(look.minor), t(look.major))
        })
    }

    #[setter]
    fn set_grid_colors(&self, colors: Option<GridColors>) {
        let a = |c: Rgba| [c.0, c.1, c.2, c.3];
        self.state().grid = colors.map(|(minor, major)| GridLook {
            minor: a(minor),
            major: a(major),
        });
    }

    /// How lineweights are shown (ADR 0047): `(default_mm, scale,
    /// pixel_ratio)`, LWDEFAULT in millimetres, the display scale (1.0 is
    /// 100 %) and Qt's device pixel ratio; or `None`, every stroke one pixel
    /// wide (LWDISPLAY off, as at first). A value not finite, or not
    /// positive (but LWDEFAULT, which may be 0.00 mm, as AutoCAD's), raises
    /// `ValueError`.
    #[getter]
    fn lineweights(&self) -> Option<(f64, f64, f64)> {
        self.state()
            .style
            .lineweights
            .map(|d| (d.default_mm, d.scale, d.pixel_ratio))
    }

    #[setter]
    fn set_lineweights(&self, shown: Option<(f64, f64, f64)>) -> PyResult<()> {
        let display = match shown {
            None => None,
            Some((default_mm, scale, pixel_ratio)) => {
                let usable = |v: f64| v.is_finite() && v > 0.0;
                let default_usable = default_mm.is_finite() && default_mm >= 0.0;
                if !(default_usable && usable(scale) && usable(pixel_ratio)) {
                    return Err(PyValueError::new_err(format!(
                        "lineweights {shown:?}: a default of 0 mm or more, a scale and a \
                         pixel ratio above 0, all finite"
                    )));
                }
                Some(LineweightDisplay {
                    default_mm,
                    scale,
                    pixel_ratio,
                    paper: false,
                })
            }
        };
        self.state().style.lineweights = display;
        Ok(())
    }

    /// Whether transparency is shown (TRANSPARENCYDISPLAY, ADR 0048): each
    /// entity blended at its own; when not, every entity opaque. Shown at
    /// first, as AutoCAD's.
    #[getter]
    fn transparency(&self) -> bool {
        self.state().style.transparency
    }

    #[setter]
    fn set_transparency(&self, shown: bool) {
        self.state().style.transparency = shown;
    }

    fn __repr__(&self) -> String {
        let state = self.state();
        let (w, h) = state.camera.size();
        format!("CadView({w}x{h}, {} shapes)", state.scene().shape_count())
    }
}

/// A color as Python gives it: red, green, blue, alpha.
type Rgba = (u8, u8, u8, u8);
/// `("stroke", points, rgba, width, dashed, closed, crisp)`.
type StrokeTuple = (String, Vec<(f32, f32)>, Rgba, f32, bool, bool, bool);
/// `("fill", (x0, y0), (x1, y1), rgba)`.
type FillTuple = (String, (f32, f32), (f32, f32), Rgba);
/// `("polygon", points, rgba)`.
type PolygonTuple = (String, Vec<(f32, f32)>, Rgba);
/// `("picture", width, height, pixels, at, across, down)`.
type PictureTuple = (
    String,
    u32,
    u32,
    Vec<u8>,
    (f32, f32),
    (f32, f32),
    (f32, f32),
);

/// An affine map in pixels, `(m11, m12, m21, m22, dx, dy)` as Qt's.
type AffineMap = (f64, f64, f64, f64, f64, f64);
/// `("outlines", entity ids, rgba, width, moved)`.
type OutlinesTuple = (String, Vec<u64>, Rgba, f32, Option<AffineMap>);

/// The overlay the viewport described, from Python's tagged tuples;
/// `outlines` gives those of the entities named, in physical pixels.
fn overlay(
    items: &[Bound<'_, PyAny>],
    labels: Vec<(i32, i32, u32, u32, Vec<u8>)>,
    ratio: f32,
    outlines: impl Fn(&[u64], Option<AffineMap>) -> Vec<Vec<(f64, f64)>>,
) -> PyResult<Overlay> {
    let point = |p: (f32, f32)| [p.0, p.1];
    let mut parsed = Vec::with_capacity(items.len());
    for item in items {
        let kind: String = item.get_item(0)?.extract()?;
        if kind == "outlines" {
            // Made here: thousands of them as Python's strokes took more
            // than a frame to hand over.
            let (_, ids, rgba, width, moved): OutlinesTuple = item.extract()?;
            let logical = |v: f64| (v / f64::from(ratio)) as f32;
            parsed.extend(outlines(&ids, moved).into_iter().map(|path| {
                let points = path.into_iter().map(|(x, y)| [logical(x), logical(y)]);
                OverlayItem::Stroke {
                    points: points.collect(),
                    rgba: [rgba.0, rgba.1, rgba.2, rgba.3],
                    width,
                    dashed: false,
                    closed: false,
                    crisp: false,
                }
            }));
            continue;
        }
        parsed.push(match kind.as_str() {
            "stroke" => {
                let (_, points, rgba, width, dashed, closed, crisp): StrokeTuple =
                    item.extract()?;
                OverlayItem::Stroke {
                    points: points.into_iter().map(point).collect(),
                    rgba: [rgba.0, rgba.1, rgba.2, rgba.3],
                    width,
                    dashed,
                    closed,
                    crisp,
                }
            }
            "fill" => {
                let (_, min, max, rgba): FillTuple = item.extract()?;
                OverlayItem::Fill {
                    min: point(min),
                    max: point(max),
                    rgba: [rgba.0, rgba.1, rgba.2, rgba.3],
                }
            }
            "polygon" => {
                let (_, points, rgba): PolygonTuple = item.extract()?;
                OverlayItem::Polygon {
                    points: points.into_iter().map(point).collect(),
                    rgba: [rgba.0, rgba.1, rgba.2, rgba.3],
                }
            }
            "picture" => {
                let (_, width, height, pixels, at, across, down): PictureTuple = item.extract()?;
                if pixels.len() != width as usize * height as usize * 4 {
                    return Err(PyValueError::new_err(format!(
                        "a {width}x{height} picture needs {} bytes, not {}",
                        width as usize * height as usize * 4,
                        pixels.len()
                    )));
                }
                OverlayItem::Picture {
                    width,
                    height,
                    pixels,
                    at: point(at),
                    across: point(across),
                    down: point(down),
                }
            }
            other => {
                return Err(PyValueError::new_err(format!(
                    "unknown overlay item {other:?}"
                )));
            }
        });
    }
    let mut out = Vec::with_capacity(labels.len());
    for (x, y, width, height, pixels) in labels {
        if pixels.len() != width as usize * height as usize * 4 {
            return Err(PyValueError::new_err(format!(
                "a {width}x{height} label needs {} bytes, not {}",
                width as usize * height as usize * 4,
                pixels.len()
            )));
        }
        out.push(OverlayLabel {
            at: [x, y],
            width,
            height,
            pixels,
        });
    }
    Ok(Overlay {
        items: parsed,
        labels: out,
        ratio,
    })
}

/// Adds the class to the module.
pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadView>()
}
