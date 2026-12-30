//! `CadPlotPreview`: a sheet as it will be plotted, painted for the screen
//! (ADR 0074 D1).

use std::collections::BTreeMap;
use std::sync::Arc;

use arq_core::PlotStyleTable;
use arq_plot::{PlotSetup, PreviewView, preview};
use arq_render::SheetScene;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

use crate::documents::CadDocument;
use crate::errors::IntoPy;
use crate::plot_styles::CadPlotStyles;
use crate::plotting::{CadPlottedSheet, PyArea, box_of, placed_as, refused, to_plot, width_of};
use crate::view::{GivenPaper, PyComplexGlyph, complex_glyphs, given_page};

/// The sheet of a layout as it was when this was made, with a plot style
/// table, to see how it comes out with one setting and another.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadPlotPreview(SheetScene);

#[pymethods]
impl CadPlotPreview {
    /// The sheet of `layout`, or model space for its own; `given` is the paper of one that has none. On
    /// any thread. Raises `ValueError` when there is no such layout.
    #[new]
    #[pyo3(signature = (document, layout, *, given=None, plot_styles=None,
        linetype_glyphs=Vec::new()))]
    fn new(
        py: Python<'_>,
        document: &CadDocument,
        layout: u64,
        given: Option<GivenPaper>,
        plot_styles: Option<&CadPlotStyles>,
        linetype_glyphs: Vec<PyComplexGlyph>,
    ) -> PyResult<Self> {
        let given = given_page(given);
        let table: Option<Arc<PlotStyleTable>> = plot_styles.map(|t| Arc::clone(&t.0));
        let glyphs = complex_glyphs(linetype_glyphs)?;
        py.detach(|| {
            let sheet = document
                .read_core(|cad| to_plot(cad.document(), layout, &given, table))
                .py()?;
            let mut sheet =
                sheet.ok_or_else(|| PyValueError::new_err(format!("no layout {layout}")))?;
            sheet.set_complex_glyphs(&glyphs);
            Ok(Self(sheet))
        })
    }

    /// The box around what is drawn on the sheet, in its units: its lower
    /// left corner and its upper right one; `None` when nothing is.
    #[getter]
    fn extents(&self) -> Option<(f64, f64, f64, f64)> {
        let drawn = arq_plot::drawn(&self.0)?;
        let (from, to) = (drawn.min(), drawn.max());
        Some((from.x(), from.y(), to.x(), to.y()))
    }

    /// How many objects of the sheet show each index color, and how many a
    /// true one, which a table does not change; each once, however many
    /// viewports show it. Of a sheet made without `plot_styles`: with them,
    /// its objects are in the colors they are plotted in. On any thread.
    #[getter]
    fn colors(&self, py: Python<'_>) -> (BTreeMap<u8, usize>, usize) {
        let colors = py.detach(|| self.0.colors());
        (colors.indexed, colors.true_colors)
    }

    /// Paints it as `CadPlotter.add_sheet` plots it with the same settings:
    /// where the sheet went, and `width` by `height` dots, red, green, blue
    /// and how opaque, the first three multiplied by the last. Out of the
    /// paper there is nothing.
    ///
    /// `on_sheet` is where the paper is on the sheet, its lower left corner
    /// and its upper right one in the sheet's units, to see it as the sheet's
    /// own; without it, the sheet has the paper it has.
    ///
    /// `zoom` is how many dots a millimeter of paper is, and `corner` where the
    /// paper's upper left corner goes. On any thread. Raises `ValueError` as
    /// `add_sheet`, or when the view has no size.
    #[pyo3(signature = (width, height, zoom, corner, *, paper=None, margins=None,
        on_sheet=None,
        area=PyArea::Named("layout".to_owned()), scale=Some(1.0), offset=Some((0.0, 0.0)),
        upside_down=false, lineweights=true, scale_lineweights=false, transparency=true,
        paper_on_top=true, lineweight_default=0.25))]
    #[allow(clippy::too_many_arguments, clippy::fn_params_excessive_bools)]
    fn draw<'py>(
        &self,
        py: Python<'py>,
        width: u32,
        height: u32,
        zoom: f64,
        corner: (f64, f64),
        paper: Option<(f64, f64)>,
        margins: Option<(f64, f64, f64, f64)>,
        on_sheet: Option<(f64, f64, f64, f64)>,
        area: PyArea,
        scale: Option<f64>,
        offset: Option<(f64, f64)>,
        upside_down: bool,
        lineweights: bool,
        scale_lineweights: bool,
        transparency: bool,
        paper_on_top: bool,
        lineweight_default: f64,
    ) -> PyResult<(CadPlottedSheet, Bound<'py, PyBytes>)> {
        let setup = PlotSetup {
            paper,
            margins: margins.map(|(l, b, r, t)| [l, b, r, t]),
            on_sheet: on_sheet.map(box_of).transpose()?,
            upside_down,
            lineweights,
            scale_lineweights,
            transparency,
            paper_on_top,
            default_mm: width_of(lineweight_default)?,
            ..placed_as(area, scale, offset)?
        };
        let view = PreviewView {
            width,
            height,
            scale: zoom,
            left: corner.0,
            top: corner.1,
        };
        let seen = py
            .detach(|| preview(&self.0, &setup, &view))
            .map_err(refused)?;
        let sheet = CadPlottedSheet {
            placed: seen.placed,
            missing: seen.missing,
        };
        Ok((sheet, PyBytes::new(py, &seen.pixels)))
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPlotPreview>()
}
