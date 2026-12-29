//! `CadAnnotations` and `CadAnnotationScale`: at which scale annotations are
//! seen in the model and in each viewport (milestone 04.12, ADR 0073 D5).

use arq_core::CurrentScale;
use pyo3::prelude::*;

use crate::documents::CadDocument;
use crate::errors::IntoPy;

/// A scale annotations are seen at.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadAnnotationScale {
    scale: CurrentScale,
    matches: bool,
}

#[pymethods]
impl CadAnnotationScale {
    /// Its name in the drawing's list; what it is, `"≈1:98"`, when the list
    /// lacks it.
    #[getter]
    fn name(&self) -> &str {
        &self.scale.name
    }

    /// How many times smaller than life it is: 50 for 1:50.
    #[getter]
    fn reduction(&self) -> f64 {
        self.scale.reduction
    }

    /// Whether the viewport shows the model at it too; always so of the
    /// model's.
    #[getter]
    fn matches(&self) -> bool {
        self.matches
    }

    fn __repr__(&self) -> String {
        format!("CadAnnotationScale({:?})", self.scale.name)
    }
}

/// How a drawing's annotations are seen: `CadDocument.annotations`. None of
/// what is set here is an undo step; it is saved with the drawing.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadAnnotations(Py<CadDocument>);

impl CadAnnotations {
    pub fn of(document: Py<CadDocument>) -> Self {
        Self(document)
    }
}

#[pymethods]
impl CadAnnotations {
    /// The model's current scale (CANNOSCALE).
    #[getter]
    fn current(&self) -> PyResult<CadAnnotationScale> {
        let read = |cad: &arq_core::CadDocument| cad.document().current_annotation_scale();
        self.0.get().read(read).map(|scale| CadAnnotationScale {
            scale,
            matches: true,
        })
    }

    /// Makes the scale a text says the current one: a name of the drawing's
    /// list, or `1:35`. ``CadError`` when it says none.
    fn set_current(&self, scale: &str) -> PyResult<()> {
        let set = |cad: &mut arq_core::CadDocument| cad.set_current_annotation_scale(scale);
        self.0.get().edit(set)
    }

    /// Whether the model shows, dimmed, the annotations without the current
    /// scale (ANNOALLVISIBLE).
    #[getter]
    fn all_visible(&self) -> PyResult<bool> {
        let read = |cad: &arq_core::CadDocument| cad.document().all_annotations_visible();
        self.0.get().read(read)
    }

    /// Shows them, or not.
    fn set_all_visible(&self, visible: bool) -> PyResult<()> {
        let set = |cad: &mut arq_core::CadDocument| cad.set_all_annotations_visible(visible);
        self.0.get().edit(set)
    }

    /// Whether the model's linetypes are drawn for the current scale
    /// (MSLTSCALE).
    #[getter]
    fn scales_linetypes(&self) -> PyResult<bool> {
        let read = |cad: &arq_core::CadDocument| cad.document().linetypes_follow_scale();
        self.0.get().read(read)
    }

    /// Has them drawn so, or not.
    fn set_scales_linetypes(&self, follow: bool) -> PyResult<()> {
        let set = |cad: &mut arq_core::CadDocument| cad.set_linetypes_follow_scale(follow);
        self.0.get().edit(set)
    }

    /// Whether some object is annotative.
    #[getter]
    fn exist(&self) -> PyResult<bool> {
        self.0.get().read(|cad| cad.document().has_annotations())
    }

    /// The scale the viewport `id` of a layout shows them at. ``CadError``
    /// when there is no such viewport.
    fn of_viewport(&self, id: u64) -> PyResult<CadAnnotationScale> {
        let seen = self
            .0
            .get()
            .read(|cad| cad.document().viewport_annotations(id))?
            .map_err(arq_core::CadError::from)
            .py()?;
        Ok(CadAnnotationScale {
            scale: seen.scale,
            matches: seen.matches,
        })
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadAnnotations>()?;
    m.add_class::<CadAnnotationScale>()?;
    Ok(())
}
