//! `CadScaleList` and `CadScale`: the drawing's list of scales (milestone
//! 04.12, ADR 0073 D2), as read; it is written with
//! `CadDocument.set_scale_list`.

use arq_core::{ListedScale, ScaleList};
use pyo3::prelude::*;

/// A scale of the drawing's list: so many units of paper are so many of the
/// drawing.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadScale(ListedScale);

#[pymethods]
impl CadScale {
    /// The object that keeps it; `None` for a usual one the drawing does not
    /// have yet.
    #[getter]
    fn id(&self) -> Option<u64> {
        self.0.id
    }

    /// Its name, as it is kept: `"1:50"`.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// Units of the paper: millimeters, or inches in an imperial drawing.
    #[getter]
    fn paper(&self) -> f64 {
        self.0.paper
    }

    /// Units of the drawing they are.
    #[getter]
    fn drawing(&self) -> f64 {
        self.0.drawing
    }

    /// How many times smaller than life it is: 50 for 1:50.
    #[getter]
    fn reduction(&self) -> f64 {
        self.0.reduction
    }

    /// How many annotations have a look at it.
    #[getter]
    fn annotations(&self) -> usize {
        self.0.annotations
    }

    /// How many viewports are at it.
    #[getter]
    fn viewports(&self) -> usize {
        self.0.viewports
    }

    /// Whether anything of the drawing is at it: it is not changed then.
    #[getter]
    fn in_use(&self) -> bool {
        self.0.in_use()
    }

    fn __repr__(&self) -> String {
        format!(
            "CadScale({:?}, {} = {})",
            self.0.name, self.0.paper, self.0.drawing
        )
    }
}

/// The drawing's list of scales, configured by the unit it is in.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadScaleList {
    measure: f64,
    configured: bool,
    scales: Vec<CadScale>,
}

impl From<ScaleList> for CadScaleList {
    fn from(list: ScaleList) -> Self {
        Self {
            measure: list.measure,
            configured: list.configured,
            scales: list.scales.into_iter().map(CadScale).collect(),
        }
    }
}

#[pymethods]
impl CadScaleList {
    /// How many units of paper, millimeters or inches, one of the drawing is
    /// in its scales: 1000 in meters.
    #[getter]
    fn measure(&self) -> f64 {
        self.measure
    }

    /// Whether that is as long as the unit is; not so in a drawing whose
    /// annotations were sized otherwise.
    #[getter]
    fn configured(&self) -> bool {
        self.configured
    }

    /// The scales, from the largest.
    #[getter]
    fn scales(&self) -> Vec<CadScale> {
        self.scales.clone()
    }

    fn __repr__(&self) -> String {
        format!("CadScaleList({} scales)", self.scales.len())
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadScale>()?;
    m.add_class::<CadScaleList>()
}
