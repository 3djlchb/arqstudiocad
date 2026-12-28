//! `CadPlotStyles`: a plot style table (`.ctb`, ADR 0074), what each index
//! color is plotted as. The application finds its file; a sheet's view is
//! shown with it.

use std::sync::Arc;

use arq_core::{PlotStyleProblem, PlotStyleTable};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// A pen: its red, green and blue, `None` for the object's; whether it is
/// turned to gray; its ink in percent; and its width in hundredths of a
/// millimeter, `None` for the object's.
type PyPen = (Option<(u8, u8, u8)>, bool, u8, Option<u16>);

/// What each index color is plotted as.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadPlotStyles(pub Arc<PlotStyleTable>);

#[pymethods]
impl CadPlotStyles {
    /// The table a `.ctb` holds, given its bytes. Raises `ValueError` when it
    /// holds none we can use, whose message is why: `"not_a_table"`,
    /// `"by_name"` (a `.stb`) or `"damaged"`.
    #[staticmethod]
    fn read(contents: &[u8]) -> PyResult<Self> {
        let table = PlotStyleTable::read(contents).map_err(|problem| {
            PyValueError::new_err(match problem {
                PlotStyleProblem::NotATable => "not_a_table",
                PlotStyleProblem::ByName => "by_name",
                PlotStyleProblem::Damaged => "damaged",
            })
        })?;
        Ok(Self(Arc::new(table)))
    }

    /// Every color plotted in black.
    #[staticmethod]
    fn monochrome() -> Self {
        Self(Arc::new(PlotStyleTable::monochrome()))
    }

    /// Every color plotted in its gray.
    #[staticmethod]
    fn grayscale() -> Self {
        Self(Arc::new(PlotStyleTable::grayscale()))
    }

    /// Every color in its own, with `percent` of its ink; with all of it, a
    /// table that changes nothing.
    #[staticmethod]
    fn screened(percent: u8) -> Self {
        Self(Arc::new(PlotStyleTable::screened(percent)))
    }

    /// The bytes of its `.ctb`.
    fn file<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        PyBytes::new(py, &self.0.file())
    }

    /// What it says of itself.
    #[getter]
    fn description(&self) -> &str {
        self.0.description()
    }

    /// How the index color `color` is plotted: its red, green and blue
    /// (`None`: the object's), whether it is turned to gray, its ink in
    /// percent, and its width in hundredths of a millimeter (`None`: the
    /// object's).
    fn pen(&self, color: u8) -> PyPen {
        let pen = self.0.pen(color);
        let width = pen.lineweight.and_then(|w| match w {
            arq_core::Lineweight::Hundredths(width) => Some(width),
            arq_core::Lineweight::Default => None,
        });
        (
            pen.color.map(<(u8, u8, u8)>::from),
            pen.grayscale,
            pen.screening,
            width,
        )
    }

    fn __repr__(&self) -> String {
        format!("CadPlotStyles(description={:?})", self.0.description())
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPlotStyles>()
}
