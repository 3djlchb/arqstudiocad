//! `CadObjectScales` and `CadScalesChange`: the scales of annotative objects,
//! and what became of them (milestone 04.12, ADR 0073 D6). They are asked
//! and changed through `CadAnnotations`.

use arq_core::{EntityId, ObjectScales, ScalesChanged};
use pyo3::prelude::*;

use crate::annotation::CadAnnotationScale;
use crate::changes::CadChangeSet;

/// What some objects have of annotation scales, together.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadObjectScales(pub ObjectScales);

#[pymethods]
impl CadObjectScales {
    /// The ids of those that are annotative.
    #[getter]
    fn annotative(&self) -> Vec<EntityId> {
        self.0.annotative.clone()
    }

    /// How many can be made annotative, or no longer so: the texts.
    #[getter]
    fn switchable(&self) -> usize {
        self.0.switchable
    }

    /// The scales of the drawing's list, and any other they have, from the
    /// largest to the smallest: the name, how many times smaller than life,
    /// and how many of them have it.
    #[getter]
    fn scales(&self) -> Vec<(String, f64, usize)> {
        let said = |s: &arq_core::HeldScale| (s.scale.name.clone(), s.scale.reduction, s.objects);
        self.0.scales.iter().map(said).collect()
    }

    /// Each different set of scales one of them has, by how many times
    /// smaller than life each is.
    #[getter]
    fn sets(&self) -> Vec<Vec<f64>> {
        self.0.sets.clone()
    }

    /// The scale current where one works: the model's, or that of the
    /// viewport entered; None on the paper of a sheet.
    #[getter]
    fn current(&self) -> Option<CadAnnotationScale> {
        self.0.current.clone().map(CadAnnotationScale::exact)
    }

    /// How many of them have it.
    #[getter]
    fn with_current(&self) -> usize {
        self.0.with_current
    }

    /// The heights the annotative texts have on the paper, in units of the
    /// paper, each once.
    #[getter]
    fn paper_heights(&self) -> Vec<f64> {
        self.0.paper_heights.clone()
    }

    /// Those they have in the drawing where one works: at the current scale,
    /// or at the nearest of theirs.
    #[getter]
    fn heights(&self) -> Vec<f64> {
        self.0.heights.clone()
    }

    fn __repr__(&self) -> String {
        format!("CadObjectScales(annotative={:?})", self.0.annotative)
    }
}

/// What `CadAnnotations.change_scales` did, in objects.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadScalesChange {
    pub changed: ScalesChanged,
    pub locked: usize,
    pub changes: arq_core::CadChangeSet,
}

#[pymethods]
impl CadScalesChange {
    /// How many were given some scale.
    #[getter]
    fn added(&self) -> usize {
        self.changed.added
    }

    /// How many lost some.
    #[getter]
    fn removed(&self) -> usize {
        self.changed.removed
    }

    /// How many kept one they would have lost, their last.
    #[getter]
    fn last(&self) -> usize {
        self.changed.last
    }

    /// How many could not be given one: of a kind not made at another scale
    /// yet.
    #[getter]
    fn unable(&self) -> usize {
        self.changed.unable
    }

    /// How many were left, on a locked layer.
    #[getter]
    fn locked(&self) -> usize {
        self.locked
    }

    /// What changed in the drawing.
    #[getter]
    fn changes(&self) -> CadChangeSet {
        CadChangeSet(self.changes.clone())
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadObjectScales>()?;
    m.add_class::<CadScalesChange>()?;
    Ok(())
}
