//! `CadPlacesReset` and `CadOtherPlaces`: where annotative objects are at each
//! of their scales (milestone 04.12, ADR 0073 D6). They are asked and changed
//! through `CadAnnotations`.

use arq_core::{ResetCount, Shape};
use pyo3::prelude::*;

use crate::changes::CadChangeSet;

/// What `CadAnnotations.reset_places` did, in objects.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadPlacesReset {
    pub count: ResetCount,
    pub changes: arq_core::CadChangeSet,
}

#[pymethods]
impl CadPlacesReset {
    /// How many were elsewhere at some scale, and no longer are.
    #[getter]
    fn moved(&self) -> usize {
        self.count.moved
    }

    /// How many were in one place already, or are not annotative.
    #[getter]
    fn together(&self) -> usize {
        self.count.together
    }

    /// How many are of a kind not put in its place at each scale yet.
    #[getter]
    fn unable(&self) -> usize {
        self.count.unable
    }

    /// How many were left, on a locked layer.
    #[getter]
    fn locked(&self) -> usize {
        self.count.locked
    }

    /// What changed in the drawing.
    #[getter]
    fn changes(&self) -> CadChangeSet {
        CadChangeSet(self.changes.clone())
    }
}

/// What some objects draw at the scales they are not seen at: for
/// `CadView.other_places_outlines`. False when it is nothing.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadOtherPlaces(pub Vec<Shape>);

#[pymethods]
impl CadOtherPlaces {
    fn __bool__(&self) -> bool {
        !self.0.is_empty()
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPlacesReset>()?;
    m.add_class::<CadOtherPlaces>()?;
    Ok(())
}
