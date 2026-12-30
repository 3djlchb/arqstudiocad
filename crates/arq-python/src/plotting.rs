//! `CadPlotter`: sheets plotted to a PDF (ADR 0074 D7), a page each. Writing
//! its bytes to a file is the application's.

use std::sync::{Arc, Mutex, PoisonError};

use arq_core::{Document, Page, PlotStyleTable};
use arq_geometry::{Bounds2, Point2};
use arq_plot::{PdfFile, Placed, PlotArea, PlotOffset, PlotProblem, PlotScale, PlotSetup};
use arq_render::SheetScene;
use pyo3::exceptions::{PyRuntimeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::documents::CadDocument;
use crate::errors::IntoPy;
use crate::plot_styles::CadPlotStyles;
use crate::view::{GivenPaper, PyComplexGlyph, complex_glyphs, given_page};

/// What of a sheet is plotted: `"layout"`, `"extents"`, of model space also
/// `"display"`, kept in its page, or a box of it, its
/// lower left corner and its upper right one.
#[derive(FromPyObject)]
pub(crate) enum PyArea {
    Named(String),
    Window((f64, f64, f64, f64)),
}

/// A sheet that was plotted: its paper, its scale and what there is to say.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadPlottedSheet {
    pub(crate) placed: Placed,
    pub(crate) missing: usize,
}

#[pymethods]
impl CadPlottedSheet {
    /// The page's width and height, in millimeters.
    #[getter]
    fn paper(&self) -> (f64, f64) {
        self.placed.paper
    }

    /// Millimeters of paper for each millimeter of the sheet.
    #[getter]
    fn scale(&self) -> f64 {
        self.placed.scale
    }

    /// Whether all that was asked for is on the paper.
    #[getter]
    fn fits(&self) -> bool {
        self.placed.fits
    }

    /// How many objects have a dashed box in their place, as they are not
    /// drawn yet.
    #[getter]
    fn missing(&self) -> usize {
        self.missing
    }

    fn __repr__(&self) -> String {
        let (width, height) = self.placed.paper;
        format!(
            "CadPlottedSheet({width} x {height} mm, scale={})",
            self.placed.scale
        )
    }
}

/// A PDF being made, a page for each sheet.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadPlotter {
    title: String,
    creator: String,
    file: Mutex<Option<PdfFile>>,
}

#[pymethods]
impl CadPlotter {
    /// A PDF titled `title`, made by `creator`, without pages yet.
    #[new]
    #[pyo3(signature = (title="", creator=""))]
    fn new(title: &str, creator: &str) -> Self {
        Self {
            title: title.to_owned(),
            creator: creator.to_owned(),
            file: Mutex::new(Some(PdfFile::new(title, creator))),
        }
    }

    /// Plots the sheet of `layout` on a page after the others, or model space
    /// for `CadDocument.model_layout`'s id: as the drawing keeps it seen, its
    /// unit as long as the drawing's. On any thread.
    ///
    /// `paper` is the page's width and height in millimeters, the sheet's own
    /// when `None`, and `margins` what stays free of it: left, bottom, right
    /// and top. `given` is the paper of a layout that has none. `area` is
    /// `"layout"`, `"extents"` or a box of the sheet; `scale`, millimeters of
    /// paper for each of the sheet, or `None` to fit it; `offset`, how far
    /// from the corner it goes in millimeters, or `None` to centre it. A
    /// sheet as large as its paper is plotted as it is.
    ///
    /// Raises `ValueError` when there is no such layout, nothing to plot, or
    /// the paper, the area or the scale is not a possible one; the PDF stays
    /// as it was.
    #[pyo3(signature = (document, layout, *, given=None, paper=None, margins=None,
        area=PyArea::Named("layout".to_owned()), scale=Some(1.0), offset=Some((0.0, 0.0)),
        upside_down=false, plot_styles=None, lineweights=true, scale_lineweights=false,
        transparency=true, layers=true, paper_on_top=true, lineweight_default=0.25,
        linetype_glyphs=Vec::new()))]
    #[allow(clippy::too_many_arguments, clippy::fn_params_excessive_bools)]
    fn add_sheet(
        &self,
        py: Python<'_>,
        document: &CadDocument,
        layout: u64,
        given: Option<GivenPaper>,
        paper: Option<(f64, f64)>,
        margins: Option<(f64, f64, f64, f64)>,
        area: PyArea,
        scale: Option<f64>,
        offset: Option<(f64, f64)>,
        upside_down: bool,
        plot_styles: Option<&CadPlotStyles>,
        lineweights: bool,
        scale_lineweights: bool,
        transparency: bool,
        layers: bool,
        paper_on_top: bool,
        lineweight_default: f64,
        linetype_glyphs: Vec<PyComplexGlyph>,
    ) -> PyResult<CadPlottedSheet> {
        let setup = PlotSetup {
            paper,
            margins: margins.map(|(l, b, r, t)| [l, b, r, t]),
            upside_down,
            lineweights,
            scale_lineweights,
            transparency,
            layers,
            paper_on_top,
            default_mm: width_of(lineweight_default)?,
            title: self.title.clone(),
            creator: self.creator.clone(),
            ..placed_as(area, scale, offset)?
        };
        let given = given_page(given);
        let table: Option<Arc<PlotStyleTable>> = plot_styles.map(|t| Arc::clone(&t.0));
        let glyphs = complex_glyphs(linetype_glyphs)?;
        py.detach(|| {
            // Read at once: the drawing is free while the page is written.
            let sheet = document
                .read_core(|cad| to_plot(cad.document(), layout, &given, table))
                .py()?;
            let mut sheet =
                sheet.ok_or_else(|| PyValueError::new_err(format!("no layout {layout}")))?;
            sheet.set_complex_glyphs(&glyphs);
            let mut file = self.file.lock().unwrap_or_else(PoisonError::into_inner);
            let file = file.as_mut().ok_or_else(finished)?;
            let (placed, missing) = arq_plot::plot_page(file, &sheet, &setup).map_err(refused)?;
            Ok(CadPlottedSheet { placed, missing })
        })
    }

    /// The PDF, and the names of its layers. Nothing can be added after.
    fn finish<'py>(&self, py: Python<'py>) -> PyResult<(Bound<'py, PyBytes>, Vec<String>)> {
        let (pdf, layers) = py.detach(|| {
            let mut file = self.file.lock().unwrap_or_else(PoisonError::into_inner);
            file.take().map(PdfFile::finish).ok_or_else(finished)
        })?;
        Ok((PyBytes::new(py, &pdf), layers))
    }
}

/// What is plotted of `layout`, model space for its own; `None` when there is
/// no such layout.
pub(crate) fn to_plot(
    doc: &Document,
    layout: u64,
    given: &Page,
    table: Option<Arc<PlotStyleTable>>,
) -> Option<SheetScene> {
    if layout == doc.model_layout().id {
        return Some(SheetScene::build_model_to_plot(doc, given, table));
    }
    SheetScene::build_to_plot(doc, layout, given, table)
}

/// A setup that plots this, at this scale and there.
pub(crate) fn placed_as(
    area: PyArea,
    scale: Option<f64>,
    offset: Option<(f64, f64)>,
) -> PyResult<PlotSetup> {
    Ok(PlotSetup {
        area: read_area(area)?,
        scale: scale.map_or(PlotScale::Fit, PlotScale::Ratio),
        offset: offset.map_or(PlotOffset::Centred, |(x, y)| PlotOffset::At(x, y)),
        ..PlotSetup::default()
    })
}

/// `width`, when a line may be so wide.
pub(crate) fn width_of(width: f64) -> PyResult<f64> {
    if width.is_finite() && width >= 0.0 {
        Ok(width)
    } else {
        Err(PyValueError::new_err(
            "the default lineweight is not a width",
        ))
    }
}

fn read_area(area: PyArea) -> PyResult<PlotArea> {
    match area {
        PyArea::Named(name) => match name.as_str() {
            "layout" => Ok(PlotArea::Layout),
            "extents" => Ok(PlotArea::Extents),
            "display" => Ok(PlotArea::Display),
            _ => Err(PyValueError::new_err(format!("no plot area {name:?}"))),
        },
        PyArea::Window(window) => box_of(window).map(PlotArea::Window),
    }
}

/// The box from one corner to the other.
pub(crate) fn box_of((x0, y0, x1, y1): (f64, f64, f64, f64)) -> PyResult<Bounds2> {
    let point = |x, y| Point2::new(x, y).map_err(|e| PyValueError::new_err(e.to_string()));
    Ok(Bounds2::new(point(x0, y0)?, point(x1, y1)?))
}

pub(crate) fn refused(problem: PlotProblem) -> PyErr {
    PyValueError::new_err(problem.to_string())
}

fn finished() -> PyErr {
    PyRuntimeError::new_err("the PDF is finished")
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPlottedSheet>()?;
    m.add_class::<CadPlotter>()
}
