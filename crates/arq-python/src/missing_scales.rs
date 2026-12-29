//! `CadScalesThrough`: what a viewport of a layout shows of the annotations,
//! and which it leaves out for lack of its scale (milestone 04.12, ADR 0073
//! D4). It is asked through `CadAnnotations`.

use arq_core::{EntityId, ScalesThrough};
use pyo3::prelude::*;

use crate::annotation::CadAnnotationScale;

/// The annotations of the model as a viewport shows them.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadScalesThrough(pub ScalesThrough);

#[pymethods]
impl CadScalesThrough {
    /// The scale it shows them at.
    #[getter]
    fn scale(&self) -> CadAnnotationScale {
        CadAnnotationScale::exact(self.0.scale.clone())
    }

    /// Whether it is one of the drawing's list, and not what a zoom left.
    #[getter]
    fn listed(&self) -> bool {
        self.0.listed
    }

    /// How many are seen.
    #[getter]
    fn shown(&self) -> usize {
        self.0.with
    }

    /// The ids of those left out that can be given the scale.
    #[getter]
    fn lacking(&self) -> Vec<EntityId> {
        self.0.lacking.clone()
    }

    /// How many are left out and cannot: of a kind not made at another scale
    /// yet.
    #[getter]
    fn unable(&self) -> usize {
        self.0.unable.len()
    }

    fn __repr__(&self) -> String {
        let (scale, lacking) = (&self.0.scale.name, &self.0.lacking);
        format!("CadScalesThrough(scale={scale:?}, lacking={lacking:?})")
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadScalesThrough>()
}
