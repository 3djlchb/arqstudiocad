//! `CadAnnotations` and `CadAnnotationScale`: at which scale annotations are
//! seen in the model and in each viewport (milestone 04.12, ADR 0073 D5), and
//! the scales of the objects themselves (D6; `object_scales`).

use arq_core::{CurrentScale, EntityId};
use pyo3::prelude::*;

use crate::changes::CadChangeSet;
use crate::documents::CadDocument;
use crate::errors::IntoPy;
use crate::missing_scales::CadScalesThrough;
use crate::object_scales::{CadObjectScales, CadScalesChange};
use crate::scale_places::{CadOtherPlaces, CadPlacesReset};
use crate::values::PyVector;

/// A scale annotations are seen at.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadAnnotationScale {
    scale: CurrentScale,
    matches: bool,
}

impl CadAnnotationScale {
    /// The scale itself, the model being seen at it.
    pub fn exact(scale: CurrentScale) -> Self {
        Self {
            scale,
            matches: true,
        }
    }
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
        self.0.get().read(read).map(CadAnnotationScale::exact)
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

    /// What the viewport `id` of a layout shows of them, and which it leaves
    /// out because they lack its scale (ADR 0073 D4). ``CadError`` when there
    /// is no such viewport.
    fn through(&self, id: u64) -> PyResult<CadScalesThrough> {
        let read = |cad: &arq_core::CadDocument| cad.document().scales_through(id);
        let seen = self.0.get().read(read)?;
        seen.map(CadScalesThrough)
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// The ids of the model's annotations, on layers that show and wherever
    /// they are, that lack the scale the viewport `id` shows them at, or with
    /// None the model's current one; and that scale, 50 for 1:50, to be given
    /// them. ``CadError`` when there is no such viewport.
    #[pyo3(signature = (id = None))]
    fn without(&self, id: Option<u64>) -> PyResult<(f64, Vec<EntityId>)> {
        let read = |cad: &arq_core::CadDocument| cad.document().annotations_without(id);
        let found = self.0.get().read(read)?;
        found.map_err(arq_core::CadError::from).py()
    }

    /// What each of the annotations `ids` would draw through the viewport
    /// `id` with its scale, for `CadView.other_places_outlines`, its texts
    /// with their letters unless there are many; false for one that cannot be
    /// given it. Changes nothing.
    fn places_given(&self, id: u64, ids: Vec<EntityId>) -> PyResult<Vec<CadOtherPlaces>> {
        let read = |cad: &arq_core::CadDocument| cad.document().places_given(id, &ids);
        let places = self.0.get().read(read)?;
        let places = places.map_err(arq_core::CadError::from).py()?;
        Ok(places.into_iter().map(CadOtherPlaces).collect())
    }

    // The objects' own (ADR 0073 D6)

    /// What the objects `ids` have of annotation scales, together. One that
    /// is not there counts for nothing.
    fn of_objects(&self, ids: Vec<EntityId>) -> PyResult<CadObjectScales> {
        let read = |cad: &arq_core::CadDocument| cad.document().object_scales(&ids);
        self.0.get().read(read).map(CadObjectScales)
    }

    /// Gives the annotative objects `ids` the scales of `add` they lack, 50
    /// for 1:50, and takes from them those of `remove`, in one undo step. A
    /// scale the drawing's list lacks is put in it; an object keeps its last;
    /// one on a locked layer, or not annotative, stays as it is.
    fn change_scales(
        &self,
        ids: Vec<EntityId>,
        add: Vec<f64>,
        remove: Vec<f64>,
    ) -> PyResult<CadScalesChange> {
        let change =
            |cad: &mut arq_core::CadDocument| cad.change_object_scales(&ids, &add, &remove);
        let (changed, locked, changes) = self.0.get().edit(change)?;
        Ok(CadScalesChange {
            changed,
            locked,
            changes,
        })
    }

    /// Makes the texts `ids` annotative, for the scale current where one
    /// works, or no longer so: then each stays as it is seen there.
    /// ``CadError`` for what is no text, or on the paper of a sheet.
    fn set_annotative(&self, ids: Vec<EntityId>, annotative: bool) -> PyResult<CadChangeSet> {
        let set = |cad: &mut arq_core::CadDocument| cad.set_annotative(&ids, annotative);
        self.0.get().edit(set).map(CadChangeSet)
    }

    /// Has the annotative texts `ids` be so high: on the paper, or in the
    /// drawing at the scale they are seen where one works.
    #[pyo3(signature = (ids, height, *, on_paper))]
    fn set_height(
        &self,
        ids: Vec<EntityId>,
        height: f64,
        on_paper: bool,
    ) -> PyResult<CadChangeSet> {
        let set =
            |cad: &mut arq_core::CadDocument| cad.set_annotative_height(&ids, height, on_paper);
        self.0.get().edit(set).map(CadChangeSet)
    }

    /// Moves the objects `ids` by `offset` as their grips do: an annotative
    /// one only at the scale it is seen at where one works, staying where it
    /// is at its others; any other as `CadDocument.move_entities`.
    fn move_where_seen(&self, ids: Vec<EntityId>, offset: PyVector) -> PyResult<CadChangeSet> {
        let moved = |cad: &mut arq_core::CadDocument| cad.move_where_seen(&ids, offset.0);
        self.0.get().edit(moved).map(CadChangeSet)
    }

    /// Puts the objects `ids`, at each of their scales, where they are at the
    /// one they are seen at, in one undo step (ANNORESET). One on a locked
    /// layer stays as it is.
    fn reset_places(&self, ids: Vec<EntityId>) -> PyResult<CadPlacesReset> {
        let reset = |cad: &mut arq_core::CadDocument| cad.reset_places(&ids);
        let (count, changes) = self.0.get().edit(reset)?;
        Ok(CadPlacesReset { count, changes })
    }

    /// What the objects `ids` draw at the scales they are not seen at where
    /// one works, for `CadView.other_places_outlines`.
    fn other_places(&self, ids: Vec<EntityId>) -> PyResult<CadOtherPlaces> {
        let read = |cad: &arq_core::CadDocument| cad.other_places(&ids);
        self.0.get().read(read).map(CadOtherPlaces)
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadAnnotations>()?;
    m.add_class::<CadAnnotationScale>()?;
    Ok(())
}
