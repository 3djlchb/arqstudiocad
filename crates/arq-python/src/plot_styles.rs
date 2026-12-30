//! `CadPlotStyles`: a plot style table (`.ctb`, ADR 0074), what each index
//! color is plotted as. The application finds its file; a sheet's view is
//! shown with it.

use std::sync::Arc;

use arq_core::{Lineweight, PlotStyleProblem, PlotStyleTable, PlotStyleValue};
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

    /// As offices plot: colors 1 to 249 in black, 250 to 255, which are
    /// grays, in their own.
    #[staticmethod]
    fn office() -> Self {
        Self(Arc::new(PlotStyleTable::office()))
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

    /// This table saying `text` of itself.
    fn with_description(&self, text: &str) -> Self {
        self.changed(|table| table.set_description(text))
    }

    /// How many times as long it makes the linetypes that are not ISO's;
    /// `None`: it leaves them.
    #[getter]
    fn linetype_scale(&self) -> Option<f64> {
        self.0.linetype_scale()
    }

    /// This table making them `factor` times as long, or leaving them.
    /// Raises `ValueError` unless it is a positive number.
    fn with_linetype_scale(&self, factor: Option<f64>) -> PyResult<Self> {
        if factor.is_some_and(|factor| !(factor.is_finite() && factor > 0.0)) {
            return Err(PyValueError::new_err("the scale must be a positive number"));
        }
        Ok(self.changed(|table| table.set_linetype_scale(factor)))
    }

    /// The widths it offers, in hundredths of a millimeter.
    #[getter]
    fn widths(&self) -> Vec<u16> {
        self.0.widths()
    }

    /// This table offering `widths`, each color still as wide as it was.
    /// Raises `ValueError` when one that a color has is missing.
    fn with_widths(&self, widths: Vec<u16>) -> PyResult<Self> {
        let mut table = PlotStyleTable::clone(&self.0);
        if table.set_widths(&widths) {
            Ok(Self(Arc::new(table)))
        } else {
            Err(PyValueError::new_err("a color has a width that is missing"))
        }
    }

    /// What it says of the index color `color`.
    fn style(&self, color: u8) -> CadPlotStyle {
        let pen = self.0.pen(color);
        let value = |value| self.0.value(color, value);
        CadPlotStyle {
            color: pen.color.map(<(u8, u8, u8)>::from),
            ink: pen.ink(arq_render::aci_rgb_on(color, [255; 3])).into(),
            width: pen.lineweight.and_then(hundredths),
            grayscale: value(PlotStyleValue::Grayscale) != 0,
            dithering: value(PlotStyleValue::Dithering) != 0,
            adaptive: value(PlotStyleValue::Adaptive) != 0,
            screening: value(PlotStyleValue::Screening),
            linetype: value(PlotStyleValue::Linetype),
            end: value(PlotStyleValue::End),
            join: value(PlotStyleValue::Join),
            fill: value(PlotStyleValue::Fill),
            pen: value(PlotStyleValue::Pen),
            virtual_pen: value(PlotStyleValue::VirtualPen),
            dashes: pen.line.dashes(),
        }
    }

    /// This table plotting `colors` in the red, green and blue `rgb`, or in
    /// the object's.
    fn with_color(&self, colors: Vec<u8>, rgb: Option<(u8, u8, u8)>) -> Self {
        let rgb = rgb.map(<[u8; 3]>::from);
        self.changed(|table| colors.iter().for_each(|c| table.set_color(*c, rgb)))
    }

    /// This table plotting `colors` as wide as `width`, in hundredths of a
    /// millimeter, or as the object says.
    fn with_width(&self, colors: Vec<u8>, width: Option<u16>) -> Self {
        self.changed(|table| colors.iter().for_each(|c| table.set_width(*c, width)))
    }

    /// This table saying `value` of `colors` for `what`: `"grayscale"`,
    /// `"dithering"` or `"adaptive"` (1 or 0), `"screening"`, `"linetype"`,
    /// `"end"`, `"join"`, `"fill"`, `"pen"` or `"virtual_pen"`. Raises
    /// `ValueError` for a value it cannot have.
    fn with_value(&self, colors: Vec<u8>, what: &str, value: i32) -> PyResult<Self> {
        let known = match what {
            "grayscale" => PlotStyleValue::Grayscale,
            "dithering" => PlotStyleValue::Dithering,
            "adaptive" => PlotStyleValue::Adaptive,
            "screening" => PlotStyleValue::Screening,
            "linetype" => PlotStyleValue::Linetype,
            "end" => PlotStyleValue::End,
            "join" => PlotStyleValue::Join,
            "fill" => PlotStyleValue::Fill,
            "pen" => PlotStyleValue::Pen,
            "virtual_pen" => PlotStyleValue::VirtualPen,
            _ => return Err(PyValueError::new_err(format!("no value called {what:?}"))),
        };
        let mut table = PlotStyleTable::clone(&self.0);
        if colors.iter().all(|c| table.set_value(*c, known, value)) {
            Ok(Self(Arc::new(table)))
        } else {
            Err(PyValueError::new_err(format!("{what} cannot be {value}")))
        }
    }

    /// This table plotting `colors` as the objects say in everything.
    fn without(&self, colors: Vec<u8>) -> Self {
        self.changed(|table| colors.iter().for_each(|c| table.reset(*c)))
    }

    /// How the index color `color` is plotted: its red, green and blue
    /// (`None`: the object's), whether it is turned to gray, its ink in
    /// percent, and its width in hundredths of a millimeter (`None`: the
    /// object's).
    fn pen(&self, color: u8) -> PyPen {
        let pen = self.0.pen(color);
        let width = pen.lineweight.and_then(hundredths);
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

impl CadPlotStyles {
    fn changed(&self, change: impl FnOnce(&mut PlotStyleTable)) -> Self {
        let mut table = PlotStyleTable::clone(&self.0);
        change(&mut table);
        Self(Arc::new(table))
    }
}

/// Everything a table says of a color. What it is a number of is that of the
/// file: `CadPlotStyles.with_value` tells which.
#[pyclass(
    frozen,
    eq,
    get_all,
    skip_from_py_object,
    module = "arqstudiocad._core"
)]
#[derive(Clone, PartialEq)]
pub struct CadPlotStyle {
    /// Red, green and blue; `None`: the object's.
    color: Option<(u8, u8, u8)>,
    /// The red, green and blue it comes out in, on white paper.
    ink: (u8, u8, u8),
    /// In hundredths of a millimeter; `None`: the object's.
    width: Option<u16>,
    grayscale: bool,
    dithering: bool,
    adaptive: bool,
    screening: i32,
    linetype: i32,
    end: i32,
    join: i32,
    fill: i32,
    pen: i32,
    virtual_pen: i32,
    /// The dashes, gaps (negative) and dots (0) of its linetype, in
    /// millimeters; none when it is whole, `None` when it is the object's.
    dashes: Option<Vec<f64>>,
}

fn hundredths(lineweight: Lineweight) -> Option<u16> {
    match lineweight {
        Lineweight::Hundredths(width) => Some(width),
        Lineweight::Default => None,
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPlotStyle>()?;
    m.add_class::<CadPlotStyles>()
}
