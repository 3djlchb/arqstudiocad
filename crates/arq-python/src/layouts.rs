//! `CadLayout` and `CadLayoutViewport`: the sheets of paper a drawing keeps
//! and the windows on them that show model space (ADR 0072), as they were
//! when read.

use arq_core::{EntityId, Layout, LayoutViewport, PlotArea, PlotOffset, PlotScale};
use pyo3::prelude::*;

use crate::values::CadBounds2;

/// What of a sheet is plotted, as Python has it.
#[derive(IntoPyObject)]
pub enum PyPlotArea {
    Named(&'static str),
    Window((f64, f64, f64, f64)),
}

/// A layout: its name and its paper, already turned as the page says.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadLayout(pub Layout);

#[pymethods]
impl CadLayout {
    /// Its identity: its DWG handle, stable across save and open.
    #[getter]
    fn id(&self) -> u64 {
        self.0.id
    }

    /// Its name, as its tab shows it.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// Whether it is model space, or a page setup for it.
    #[getter]
    fn is_model(&self) -> bool {
        self.0.model
    }

    /// The paper's width and height in millimeters; `None` when the
    /// drawing gives it none.
    #[getter]
    fn paper_size(&self) -> Option<(f64, f64)> {
        self.0.page.size
    }

    /// What the printer cannot reach, in millimeters: left, bottom, right
    /// and top.
    #[getter]
    fn margins(&self) -> (f64, f64, f64, f64) {
        self.0.page.margins.into()
    }

    /// The paper on the sheet, in the sheet's units; `None` without a size.
    #[getter]
    fn paper(&self) -> Option<CadBounds2> {
        self.0.page.paper.map(CadBounds2)
    }

    /// How many millimeters of paper a unit of the sheet is.
    #[getter]
    fn unit(&self) -> f64 {
        self.0.page.unit
    }

    /// Whether the sheet is in inches.
    #[getter]
    fn in_inches(&self) -> bool {
        self.0.page.inches
    }

    /// The paper's name, as the printer gives it.
    #[getter]
    fn paper_name(&self) -> &str {
        &self.0.page.paper_name
    }

    /// The printer it names.
    #[getter]
    fn printer(&self) -> &str {
        &self.0.page.printer
    }

    /// The plot style table it names.
    #[getter]
    fn plot_styles(&self) -> &str {
        &self.0.page.plot_styles
    }

    /// Whether the sheet is seen with that table while working on it, as it
    /// will be plotted.
    #[getter]
    fn plot_styles_shown(&self) -> bool {
        self.0.page.plot_styles_shown
    }

    /// Whether it is plotted with that table.
    #[getter]
    fn plots_styles(&self) -> bool {
        self.0.page.options.plot_styles
    }

    /// Whether its lines are plotted as wide as their lineweights.
    #[getter]
    fn plots_lineweights(&self) -> bool {
        self.0.page.options.lineweights
    }

    /// Whether the lineweights are reduced with the sheet.
    #[getter]
    fn scales_lineweights(&self) -> bool {
        self.0.page.options.scale_lineweights
    }

    /// Whether what is translucent is plotted so; `None` when its page does
    /// not say.
    #[getter]
    fn plots_transparency(&self) -> Option<bool> {
        self.0.page.options.transparency
    }

    /// Whether the paper's own objects are plotted over what the viewports
    /// show, else under it.
    #[getter]
    fn paper_on_top(&self) -> bool {
        self.0.page.options.paper_on_top
    }

    /// What of it its page plots: `"layout"`, all of it; `"extents"`, what is
    /// drawn; or a box of it, its lower left corner and its upper right one.
    /// Of model space, never the first, and `"display"`, what the screen
    /// shows; a box of it is on the plane it is seen on.
    #[getter]
    fn plot_area(&self) -> PyPlotArea {
        match self.0.page.placing.area {
            PlotArea::Layout => PyPlotArea::Named("layout"),
            PlotArea::Extents => PyPlotArea::Named("extents"),
            PlotArea::Display => PyPlotArea::Named("display"),
            PlotArea::Window(window) => {
                let (from, to) = (window.min(), window.max());
                PyPlotArea::Window((from.x(), from.y(), to.x(), to.y()))
            }
        }
    }

    /// Whether its page says another area, one that is plotted as the
    /// extents: the limits, what the screen shows or a named view.
    #[getter]
    fn other_plot_area(&self) -> bool {
        self.0.page.placing.other_area
    }

    /// Millimeters of paper for each of the sheet; `None` to fit it.
    #[getter]
    fn plot_scale(&self) -> Option<f64> {
        match self.0.page.placing.scale {
            PlotScale::Fit => None,
            PlotScale::Ratio(ratio) => Some(ratio),
        }
    }

    /// How far from the corner it is plotted, in millimeters; `None` when it
    /// is centered.
    #[getter]
    fn plot_offset(&self) -> Option<(f64, f64)> {
        match self.0.page.placing.offset {
            PlotOffset::Centred => None,
            PlotOffset::At(x, y) => Some((x, y)),
        }
    }

    /// Whether its page is turned half around when it is plotted.
    #[getter]
    fn plots_upside_down(&self) -> bool {
        self.0.page.placing.upside_down
    }

    /// The page setup with a name it uses, by that name; empty when its page
    /// is its own. The drawing may have none called so.
    #[getter]
    fn page_setup(&self) -> &str {
        &self.0.page.setup
    }

    /// What of its paper the printer reaches, on the sheet; `None` without a
    /// size.
    #[getter]
    fn printable(&self) -> Option<CadBounds2> {
        self.0.page.printable().map(CadBounds2)
    }

    fn __repr__(&self) -> String {
        format!("CadLayout(id={}, name={:?})", self.0.id, self.0.name)
    }
}

/// A viewport of a layout: where it is on the sheet, how model space is
/// seen through it, and what is hidden in it. Lengths on the sheet are in
/// the sheet's units.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadLayoutViewport(pub LayoutViewport);

#[pymethods]
impl CadLayoutViewport {
    /// Its id, as any other object's.
    #[getter]
    fn id(&self) -> EntityId {
        self.0.id
    }

    /// Its middle on the sheet.
    #[getter]
    fn center(&self) -> (f64, f64) {
        self.0.center
    }

    /// Its width on the sheet.
    #[getter]
    fn width(&self) -> f64 {
        self.0.width
    }

    /// Its height on the sheet.
    #[getter]
    fn height(&self) -> f64 {
        self.0.height
    }

    /// From the point looked at toward the viewer.
    #[getter]
    fn view_direction(&self) -> (f64, f64, f64) {
        self.0.view.direction.into()
    }

    /// The point of the model looked at.
    #[getter]
    fn view_target(&self) -> (f64, f64, f64) {
        self.0.view.target.into()
    }

    /// The view's turn about its direction, in radians.
    #[getter]
    fn view_twist(&self) -> f64 {
        self.0.view.twist
    }

    /// The view's middle on its plane, from the target.
    #[getter]
    fn view_center(&self) -> (f64, f64) {
        self.0.view.center
    }

    /// How many model units it shows, top to bottom.
    #[getter]
    fn view_height(&self) -> f64 {
        self.0.view.height
    }

    /// Units of the sheet for each model unit; `None` when it shows none.
    #[getter]
    fn factor(&self) -> Option<f64> {
        self.0.factor()
    }

    /// How many times smaller than life it shows the model: 50 at 1:50.
    /// `None` when the drawing says no units.
    #[getter]
    fn reduction(&self) -> Option<f64> {
        self.0.reduction
    }

    /// Whether it is seen in perspective.
    #[getter]
    fn perspective(&self) -> bool {
        self.0.perspective
    }

    /// Its visual style: `"2dwireframe"`, `"wireframe"`, `"hidden"`…
    #[getter]
    fn visual_style(&self) -> &'static str {
        self.0.visual_style
    }

    /// Whether it shows model space.
    #[getter]
    fn on(&self) -> bool {
        self.0.on
    }

    /// Whether its view and scale are locked.
    #[getter]
    fn locked(&self) -> bool {
        self.0.locked
    }

    /// The ids of the layers frozen in it alone.
    #[getter]
    fn frozen_layers(&self) -> Vec<u64> {
        self.0.frozen_layers.clone()
    }

    /// The id of the object that clips it; `None` for a plain rectangle.
    #[getter]
    fn boundary(&self) -> Option<EntityId> {
        self.0.boundary
    }

    fn __repr__(&self) -> String {
        format!(
            "CadLayoutViewport(id={}, center={:?}, width={:?}, height={:?})",
            self.0.id, self.0.center, self.0.width, self.0.height
        )
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadLayout>()?;
    m.add_class::<CadLayoutViewport>()
}
