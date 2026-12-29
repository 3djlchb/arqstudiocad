//! `CadApplication` and the `CadDocument` handle (ADR 0012 D4.3, D4.6).
//!
//! A `CadDocument` is the shared store plus a document id: it holds no
//! reference into the drawing, and every call locks the document for that
//! call only. Opening and saving release the GIL while the file is read or
//! written.
//!
//! Rule for every call: never run Python code while a document is locked.
//! A thread that released the GIL may hold that lock, and it must be able to
//! finish without needing the GIL back. Even creating Python objects counts:
//! it may run the garbage collector, whose finalizers may call back into the
//! same document. So the closures given to `read`/`edit` copy Rust values
//! out, and Python objects are built after the lock is released.

use std::path::PathBuf;
use std::sync::Arc;

use arq_core::{
    BlockData, BlockDefinition, BlockObjects, BlockTableSpec, CadApplication as CoreApplication,
    CadChangeSet as ChangeSet, CadDocument as CoreDocument, CadError, Calculation, CellBorders,
    CellFormat, CellFunction, CellList, CellLocks, CellOut, CellRule, CellSide, ClashChoice,
    Currencies, DocumentId, EntityId, Fitting, Held, KnownBlock, LayerId, LinetypeComplexContent,
    LinetypeComplexDefinition, LinetypeDefinition, LinetypeRotationMode, MatchSettings, MergeHow,
    Money, Over, RuleChange, RuleProblem, SheetKind, Space, Subtotals, TableEdit, TableExtras,
    TableSample, TableSpec, TableWindow, TrackCurve, ValueChange,
};
use arq_geometry::{Bounds2, Geometry2, Line, SelectionPolygon, Tolerance, selection_polygons};
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyDict;

use crate::block_tables::CadBlockTable;
use crate::changes::{CadChangeSet, CadGroup};
use crate::errors::IntoPy;
use crate::grid_snap::CadGridSnap;
use crate::hatching::{
    CadAreaFinder, CadHatchArea, CadHatchLook, PyPattern, hatch_parts_from_py, islands_from_py,
    pattern_to_py,
};
use crate::info::{
    CadBlockData, CadBlockInfo, CadCellClip, CadCellSums, CadCellsLook, CadCurrency, CadDimension,
    CadEntityInfo, CadLayerInfo, CadNumberFormat, CadSolidMeasures, CadTableCell, CadTableGrid,
    CadTableSheet, CadValueList,
};
use crate::layouts::{CadLayout, CadLayoutViewport};
use crate::page_setups::{CadPage, from_the_target, on_the_plane};
use crate::plotting::{PyArea, placed_as};
use crate::scales::CadScaleList;
use crate::table_styles;
use crate::text_styles::CadTextStyle;
use crate::units::CadUnits;
use crate::values::{
    CadArc, CadBounds2, CadCircle, CadColor, CadEllipse, CadGrip, CadLine, CadSnap, CadSpline,
    PyPoint, PyVector, snap_kinds,
};

/// A table's insertion, columns, column width, data rows and row lines.
type FittedTable = ((f64, f64), usize, f64, usize, usize);
/// A box, or the two ends of a line: x and y, x and y.
type FourNumbers = (f64, f64, f64, f64);

/// What a cell holds for a spreadsheet, when it is no text.
#[derive(IntoPyObject)]
enum PyHeld {
    Number(f64),
    Truth(bool),
}

/// A cell for a spreadsheet: what it shows and holds, its format and formula.
type PyCellOut = (String, Option<PyHeld>, String, Option<String>);
/// Where a cell's text goes, and what it says.
type SaidCell = (&'static str, (f64, f64), u8, f64, f64, CadColor, String);
/// What `table_sample` returns: the size, the fills, the borders, the texts.
type SampledTable = (
    (f64, f64),
    Vec<(FourNumbers, CadColor)>,
    Vec<(FourNumbers, CadColor, i16)>,
    Vec<SaidCell>,
);

/// A row of a table made from the blocks: its top and bottom edges, what it
/// is, which one, and the group it is in.
type SampledRow = (f64, f64, &'static str, String, String);
/// What `block_table_sample` returns: `table_sample`'s, the lines of the blocks in its cells, the edges of its columns,
/// and its rows.
type SampledBlockTable = (
    (f64, f64),
    Vec<(FourNumbers, CadColor)>,
    Vec<(FourNumbers, CadColor, i16)>,
    Vec<SaidCell>,
    Vec<(FourNumbers, CadColor)>,
    Vec<(f64, f64)>,
    Vec<SampledRow>,
);

/// A sample of a table with what it says, for Python.
fn sampled(sample: TableSample) -> SampledBlockTable {
    let lines = sample.lines.into_iter();
    let texts = sample.texts.into_iter().map(|t| {
        let kind = row_kind_name(t.kind);
        let color = CadColor(t.color);
        (kind, t.at, t.attachment, t.width, t.height, color, t.says)
    });
    let rows = sample.rows.into_iter();
    (
        (sample.width, sample.height),
        colored(sample.fills),
        lines
            .map(|(at, color, weight)| (at.into(), CadColor(color), weight))
            .collect(),
        texts.collect(),
        colored(sample.pictures),
        sample.columns,
        rows.map(|r| (r.top, r.bottom, r.kind.name(), r.name, r.group))
            .collect(),
    )
}

/// What AutoSum works out, by its name.
fn cell_function(name: &str) -> PyResult<CellFunction> {
    CellFunction::read(name)
        .ok_or_else(|| PyValueError::new_err(format!("{name:?} adds up nothing")))
}

/// Boxes or lines with their colors, for Python.
fn colored(parts: Vec<([f64; 4], arq_core::Color)>) -> Vec<(FourNumbers, CadColor)> {
    let given = |(at, color): ([f64; 4], _)| (at.into(), CadColor(color));
    parts.into_iter().map(given).collect()
}

/// What Python calls a row's cell style.
fn row_kind_name(kind: arq_core::RowKind) -> &'static str {
    match kind {
        arq_core::RowKind::Title => "title",
        arq_core::RowKind::Header => "header",
        arq_core::RowKind::Data => "data",
    }
}

/// The cell styles of a table's first row, its second and the rest, by the
/// names [`row_kind_name`] gives.
pub(crate) fn row_kinds_of(names: [String; 3]) -> PyResult<[arq_core::RowKind; 3]> {
    let mut kinds = [arq_core::RowKind::Data; 3];
    for (kind, name) in kinds.iter_mut().zip(names) {
        *kind = match name.as_str() {
            "title" => arq_core::RowKind::Title,
            "header" => arq_core::RowKind::Header,
            "data" => arq_core::RowKind::Data,
            _ => {
                return Err(PyValueError::new_err(format!(
                    "not a row's cell style: {name:?}"
                )));
            }
        };
    }
    Ok(kinds)
}
type PyLinetypeComplex = (usize, String, String, String, f64, f64, String, f64, f64);
type PyLinetypeDefinition = (String, String, Vec<f64>, Vec<PyLinetypeComplex>);

fn linetype_to_py(item: LinetypeDefinition) -> PyLinetypeDefinition {
    let complex = item
        .complex
        .into_iter()
        .map(|element| {
            let (kind, content, reference) = match element.content {
                LinetypeComplexContent::Text { text, style_name } => {
                    ("text".to_owned(), text, style_name)
                }
                LinetypeComplexContent::Shape { name, shape_file } => {
                    ("shape".to_owned(), name, shape_file)
                }
            };
            let rotation_mode = match element.rotation_mode {
                LinetypeRotationMode::Relative => "relative",
                LinetypeRotationMode::Absolute => "absolute",
                LinetypeRotationMode::Upright => "upright",
            };
            (
                element.segment_index,
                kind,
                content,
                reference,
                element.scale,
                element.rotation,
                rotation_mode.to_owned(),
                element.offset[0],
                element.offset[1],
            )
        })
        .collect();
    (item.name, item.description, item.pattern, complex)
}

fn linetype_from_py(
    (name, description, pattern, complex): PyLinetypeDefinition,
) -> PyResult<LinetypeDefinition> {
    let complex = complex
        .into_iter()
        .map(
            |(segment_index, kind, content, reference, scale, rotation, mode, x, y)| {
                let content = match kind.as_str() {
                    "text" => LinetypeComplexContent::Text {
                        text: content,
                        style_name: reference,
                    },
                    "shape" => LinetypeComplexContent::Shape {
                        name: content,
                        shape_file: reference,
                    },
                    _ => {
                        return Err(PyValueError::new_err(
                            "complex linetype content must be text or shape",
                        ));
                    }
                };
                let rotation_mode = match mode.as_str() {
                    "relative" => LinetypeRotationMode::Relative,
                    "absolute" => LinetypeRotationMode::Absolute,
                    "upright" => LinetypeRotationMode::Upright,
                    _ => {
                        return Err(PyValueError::new_err(
                            "complex linetype rotation mode is invalid",
                        ));
                    }
                };
                Ok(LinetypeComplexDefinition {
                    segment_index,
                    content,
                    scale,
                    rotation,
                    rotation_mode,
                    offset: [x, y],
                })
            },
        )
        .collect::<PyResult<Vec<_>>>()?;
    Ok(LinetypeDefinition {
        name,
        description,
        pattern,
        complex,
    })
}

/// What of a sheet is plotted, its scale, how far from the corner and
/// whether upside down, as Python gives them.
type PyPlacing = (PyArea, Option<f64>, Option<(f64, f64)>, bool);

/// The open documents of one application.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadApplication {
    store: Arc<CoreApplication>,
}

#[pymethods]
impl CadApplication {
    #[new]
    fn new() -> Self {
        Self {
            store: Arc::new(CoreApplication::new()),
        }
    }

    /// Makes the formulas of the tables of every document say `yes` and `no`
    /// for what is true or not, and tell the time so many `minutes` ahead of
    /// the world's: the user's language and time. `data` is what the user
    /// calls what is known of a block, each with its field's name. What they
    /// gave before stays until their table changes.
    #[pyo3(signature = (yes, no, minutes, data=Vec::new()))]
    fn set_calculation(&self, yes: String, no: String, minutes: i32, data: Vec<(String, String)>) {
        self.store.set_calculation(&Calculation {
            yes,
            no,
            ahead: minutes,
            data,
        });
    }

    /// Creates an empty drawing called `name` (its title until saved).
    fn create_document(&self, name: &str) -> CadDocument {
        let id = self.store.create_document(name);
        self.handle(id)
    }

    /// Opens a DWG or DXF file; the extension decides the format. Other
    /// Python threads keep running while the file is read.
    fn open_document(&self, py: Python<'_>, path: PathBuf) -> PyResult<CadDocument> {
        let store = Arc::clone(&self.store);
        let id = py.detach(move || store.open_document(path)).py()?;
        Ok(self.handle(id))
    }

    /// Saves a document as DWG or DXF, by the file extension. Other Python
    /// threads keep running while the file is written. With `preview`,
    /// `(background, view, style)`, a DWG keeps a preview of the model
    /// space drawn so (ADR 0063 D5): `background` an RGB triple, `view` a
    /// name as `Viewport.view` gives it (`"custom"` draws the plan),
    /// `style` a visual style's name as `CadView.visual_style` takes it;
    /// without, the preview it holds.
    #[pyo3(signature = (document_id, path, preview=None))]
    fn save_document(
        &self,
        py: Python<'_>,
        document_id: DocumentId,
        path: PathBuf,
        preview: Option<PreviewLook>,
    ) -> PyResult<()> {
        save(py, &self.store, document_id, path, preview)
    }

    /// Closes a document, discarding unsaved changes; check
    /// `CadDocument.is_modified` first.
    fn close_document(&self, document_id: DocumentId) -> PyResult<()> {
        self.store.close_document(document_id).py()
    }

    /// The open document with this id.
    fn document(&self, document_id: DocumentId) -> PyResult<CadDocument> {
        // Asking for the name checks that it is open.
        self.store.document_name(document_id).py()?;
        Ok(self.handle(document_id))
    }

    /// Ids of the open documents, in opening order.
    fn document_ids(&self) -> Vec<DocumentId> {
        self.store.document_ids()
    }

    /// The open documents, in opening order.
    fn documents(&self) -> Vec<CadDocument> {
        self.store
            .document_ids()
            .into_iter()
            .map(|id| self.handle(id))
            .collect()
    }

    fn __repr__(&self) -> String {
        format!("CadApplication(documents={:?})", self.store.document_ids())
    }
}

impl CadApplication {
    fn handle(&self, id: DocumentId) -> CadDocument {
        CadDocument {
            store: Arc::clone(&self.store),
            id,
        }
    }
}

/// How a saved drawing's preview is drawn: its background, its view's name
/// and its visual style's name (`CadApplication.save_document`).
type PreviewLook = ((u8, u8, u8), String, String);

fn save(
    py: Python<'_>,
    store: &Arc<CoreApplication>,
    id: DocumentId,
    path: PathBuf,
    preview: Option<PreviewLook>,
) -> PyResult<()> {
    let look = match preview {
        None => None,
        Some(((r, g, b), name, style)) => {
            let view = if name.eq_ignore_ascii_case("custom") {
                arq_render::View::Top
            } else {
                arq_render::View::from_name(&name).ok_or_else(|| {
                    pyo3::exceptions::PyValueError::new_err(format!("no view called {name:?}"))
                })?
            };
            let style = arq_render::VisualStyle::from_name(&style).ok_or_else(|| {
                pyo3::exceptions::PyValueError::new_err(format!("no visual style {style:?} drawn"))
            })?;
            Some((view, style, [r, g, b]))
        }
    };
    let store = Arc::clone(store);
    py.detach(move || {
        store.save_document_with(id, path, |doc| {
            let (view, style, background) = look?;
            arq_render::thumbnail(doc, view, style, background)
        })
    })
    .py()
}

/// How HATCH looks for the areas to fill, from what Python gives.
fn area_search(islands: &str, texts: bool, gap: f64) -> PyResult<arq_core::AreaSearch> {
    Ok(arq_core::AreaSearch {
        islands: islands_from_py(islands)?,
        texts,
        gap,
    })
}

/// A chord of an object: its ends, and whether it is a piece of a curve.
type PyChord = ((f64, f64), (f64, f64), bool);

/// What `extrude` and `revolve` give back: the solids made, the entities
/// left with why, and what changed.
type Extrusions = (Vec<EntityId>, Vec<(EntityId, &'static str)>, CadChangeSet);

/// One open drawing, by id. Calls on a closed document raise
/// `DocumentNotFoundError`.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadDocument {
    store: Arc<CoreApplication>,
    id: DocumentId,
}

/// A tiled viewport, as Python sees it: its identity, lower left and
/// upper right corners.
type PyTile = (u64, (f64, f64), (f64, f64));

/// A line of a dimension style's sample: whose it is, its linetype, whether
/// it is a filled area, and its points in pixels.
type SampleLine = (&'static str, String, bool, Vec<(f64, f64)>);

/// A text of it: what it says, its middle and height in pixels, its angle.
type SampleText = (String, (f64, f64), f64, f64);

fn tiles(shown: Vec<arq_core::TiledViewport>) -> Vec<PyTile> {
    shown
        .into_iter()
        .map(|v| (v.id, v.lower_left, v.upper_right))
        .collect()
}

fn no_viewport(viewport: u64) -> PyErr {
    PyValueError::new_err(format!("no viewport {viewport}"))
}

impl CadDocument {
    /// Runs `f` with read access, for this call only.
    pub fn read<R>(&self, f: impl FnOnce(&CoreDocument) -> R) -> PyResult<R> {
        self.store.read(self.id, f).py()
    }

    /// Like [`read`](Self::read) but touching no Python at all, so it can
    /// run with the GIL released (inside `py.detach`).
    pub fn read_core<R>(&self, f: impl FnOnce(&CoreDocument) -> R) -> arq_core::CadResult<R> {
        self.store.read(self.id, f)
    }

    /// Like [`edit`](Self::edit) but touching no Python at all, so it can
    /// run with the GIL released (inside `py.detach`).
    pub fn edit_core<R>(
        &self,
        f: impl FnOnce(&mut CoreDocument) -> arq_core::CadResult<R>,
    ) -> arq_core::CadResult<R> {
        self.store.edit(self.id, f)
    }

    /// Runs `f` with write access, for this call only.
    pub fn edit<R>(
        &self,
        f: impl FnOnce(&mut CoreDocument) -> arq_core::CadResult<R>,
    ) -> PyResult<R> {
        self.store.edit(self.id, f).py()
    }

    /// Dimension style `name`'s settings with the values `changes` gives,
    /// by AutoCAD's variable names.
    fn settings_with(
        &self,
        name: &str,
        changes: &Bound<'_, PyDict>,
    ) -> PyResult<arq_core::DimensionStyleSettings> {
        let base = self
            .read(|cad| cad.document().dimension_style_settings(name))?
            .py()?;
        crate::dimension_styles::with_changes(base, changes)
    }

    fn edit_table(&self, id: EntityId, edit: &TableEdit) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.edit_table(id, edit))
    }

    fn format_table(
        &self,
        id: EntityId,
        cells: [usize; 4],
        format: CellFormat,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(id, &TableEdit::Format(cells, format))
    }

    /// One operation that returns only a change set.
    fn change(
        &self,
        f: impl FnOnce(&mut CoreDocument) -> arq_core::CadResult<ChangeSet>,
    ) -> PyResult<CadChangeSet> {
        self.edit(f).map(CadChangeSet)
    }

    /// One operation that creates something and returns its id too.
    fn create(
        &self,
        f: impl FnOnce(&mut CoreDocument) -> arq_core::CadResult<(u64, ChangeSet)>,
    ) -> PyResult<(u64, CadChangeSet)> {
        self.edit(f)
            .map(|(id, changes)| (id, CadChangeSet(changes)))
    }

    /// Group plumbing for `CadGroup`.
    pub fn begin(&self, name: &str) -> PyResult<()> {
        self.edit(|cad| {
            cad.begin_group(name);
            Ok(())
        })
    }

    pub fn end(&self) -> PyResult<ChangeSet> {
        self.edit(CoreDocument::end_group)
    }

    pub fn cancel(&self) -> PyResult<ChangeSet> {
        self.edit(CoreDocument::cancel_group)
    }

    pub fn group_open(&self) -> PyResult<bool> {
        self.read(CoreDocument::in_group)
    }
}

/// The rule `pairs` say.
fn read_rule(pairs: &[(String, String)]) -> PyResult<CellRule> {
    CellRule::read(pairs).ok_or_else(|| PyValueError::new_err("the pairs say no rule of a table"))
}

/// Two opposite corners of a rectangle.
type PyFrame = (PyPoint, PyPoint);
type PlainFrame = ((f64, f64), (f64, f64));
/// A view of the model: from where, its middle on the view's plane, and how
/// many units it shows, top to bottom.
type PySeen = ((f64, f64, f64), (f64, f64), f64);

fn plain_frame(frame: Bounds2) -> PlainFrame {
    let (a, b) = (frame.min(), frame.max());
    ((a.x(), a.y()), (b.x(), b.y()))
}

fn kept_view((direction, center, height): PySeen) -> arq_core::KeptView {
    arq_core::KeptView {
        direction: direction.into(),
        target: [0.0; 3],
        twist: 0.0,
        center,
        height,
    }
}

fn page_setup(size: (f64, f64), margins: (f64, f64, f64, f64)) -> arq_core::PageSetup {
    arq_core::PageSetup {
        size,
        margins: margins.into(),
    }
}

#[pymethods]
impl CadDocument {
    /// Session id of the document; never reused while the application runs.
    #[getter]
    fn id(&self) -> DocumentId {
        self.id
    }

    /// Title: the file name, or the name it was created with.
    #[getter]
    fn name(&self) -> PyResult<String> {
        self.store.document_name(self.id).py()
    }

    /// The file it was opened from or last saved to, if any.
    #[getter]
    fn path(&self) -> PyResult<Option<PathBuf>> {
        self.store.document_path(self.id).py()
    }

    /// Whether it differs from the last saved or opened state.
    #[getter]
    fn is_modified(&self) -> PyResult<bool> {
        self.read(CoreDocument::is_modified)
    }

    /// Whether it is still open.
    #[getter]
    fn is_open(&self) -> bool {
        self.store.document_ids().contains(&self.id)
    }

    /// File-format version code of the drawing, e.g. `"AC1032"` (2018).
    #[getter]
    fn version(&self) -> PyResult<String> {
        self.read(|cad| cad.document().version_code())
    }

    /// What was wrong with the damaged file this drawing was recovered
    /// from, in English as the reader reports it; empty for a drawing read
    /// intact or created here.
    #[getter]
    fn recovery_problems(&self) -> PyResult<Vec<String>> {
        self.read(|cad| {
            cad.document()
                .recovery()
                .map(|r| r.problems().to_vec())
                .unwrap_or_default()
        })
    }

    /// Objects of the file the engine could not decode and keeps verbatim,
    /// as `"ACDBASSOC2DCONSTRAINTGROUP (3E3)"`: a save in the drawing's own
    /// version writes them back unchanged.
    #[getter]
    fn undecoded_objects(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().undecoded_objects().to_vec())
    }

    /// How many gradients other programs show as solid fills in the DWG this
    /// drawing is saved as: 0 from the version of 2004 on. Opened here, they
    /// are gradients again.
    #[getter]
    fn gradients_saved_solid(&self) -> PyResult<usize> {
        self.read(|cad| cad.document().gradients_saved_solid())
    }

    /// The program the drawing was read from, as its file says (ADR 0045
    /// D1): `"autocad"`, `"intellicad"`, `"bricscad"`, `"ares"`,
    /// `"gstarcad"`, `"edificius"`, `"vectorworks"`, `"oda"`, `"ours"`,
    /// `"other"` or `"unknown"`, and the name the file gives it (empty when
    /// it gives none).
    #[getter]
    fn producer(&self) -> PyResult<(String, String)> {
        self.read(|cad| {
            let producer = cad.document().producer();
            let name = match producer {
                arq_core::Producer::Other(name) => name.clone(),
                _ => cad.document().app_info_name().unwrap_or_default(),
            };
            (producer.key().to_owned(), name)
        })
    }

    /// The user accepts the recovered drawing: saving may now replace the
    /// damaged file it came from (otherwise `OverwritesDamagedError`).
    fn allow_overwriting_damaged(&self) -> PyResult<()> {
        self.store.allow_overwriting_damaged(self.id).py()
    }

    /// The user agrees that saving this document loses these kinds of data
    /// (`LossyConversionError.loss_kinds`); later saves stop only for other
    /// losses, until the document is closed.
    fn accept_losses(&self, kinds: Vec<String>) -> PyResult<()> {
        self.store.accept_losses(self.id, &kinds).py()
    }

    /// The kinds of data the user agreed to lose when saving it, sorted.
    #[getter]
    fn accepted_losses(&self) -> PyResult<Vec<String>> {
        self.store.accepted_losses(self.id).py()
    }

    /// How many entities model space holds, without reading them.
    #[getter]
    fn entity_count(&self) -> PyResult<usize> {
        self.read(|cad| cad.document().model_entity_count())
    }

    // Queries (contract §4). Each copies what it needs under the lock and
    // builds the Python objects after.

    /// The entity with this id, in any space.
    fn get_entity(&self, entity_id: EntityId) -> PyResult<CadEntityInfo> {
        self.read(|cad| cad.document().entity(entity_id))?
            .map(CadEntityInfo)
            .ok_or(CadError::EntityNotFound(entity_id))
            .py()
    }

    /// The entities with these ids, in that order; without ids, every entity
    /// of the current space, in drawing order. A missing id raises
    /// `EntityNotFoundError`.
    #[pyo3(signature = (entity_ids = None))]
    fn get_entities(&self, entity_ids: Option<Vec<EntityId>>) -> PyResult<Vec<CadEntityInfo>> {
        let found = self.read(|cad| {
            let doc = cad.document();
            match entity_ids {
                None => Ok(doc.entities_of(doc.current_space())),
                Some(ids) => ids
                    .into_iter()
                    .map(|id| doc.entity(id).ok_or(CadError::EntityNotFound(id)))
                    .collect(),
            }
        })?;
        Ok(found.py()?.into_iter().map(CadEntityInfo).collect())
    }

    /// The box around every entity of the current space; `None` when empty.
    fn get_bounds(&self) -> PyResult<Option<CadBounds2>> {
        Ok(self.read(CoreDocument::bounds)?.map(CadBounds2))
    }

    /// Ids of the model-space entities whose bounding box touches `area`, in
    /// drawing order: candidates, whatever their layer state.
    fn query_entities(&self, area: CadBounds2) -> PyResult<Vec<EntityId>> {
        self.read(|cad| cad.query_entities(area.0))
    }

    /// The entity whose drawn geometry passes closest to `point` within
    /// `aperture` (world units), the one drawn last on a tie; `None` if
    /// none. Blocks count as a whole; off and frozen layers are skipped,
    /// locked ones are not (ADR 0016 D2).
    fn pick(&self, point: PyPoint, aperture: f64) -> PyResult<Option<EntityId>> {
        self.read(|cad| cad.pick(point.0, aperture))?.py()
    }

    /// The hatch over any other that fills `point`, on its strokes or
    /// between them; None where there is none (ADR 0070 D4).
    fn hatch_at(&self, point: PyPoint) -> PyResult<Option<EntityId>> {
        self.read(|cad| cad.hatch_at(point.0))
    }

    /// Those of `entity_ids` that are hatches `change_hatches` changes.
    #[allow(clippy::needless_pass_by_value)]
    fn hatches_among(&self, entity_ids: Vec<EntityId>) -> PyResult<Vec<EntityId>> {
        self.read(|cad| cad.document().hatches_among(&entity_ids))
    }

    /// Entities wholly inside `area` or, with `crossing`, those whose drawn
    /// geometry touches it, exactly; in drawing order (ADR 0016 D2).
    #[pyo3(signature = (area, crossing = false))]
    fn select_window(&self, area: CadBounds2, crossing: bool) -> PyResult<Vec<EntityId>> {
        self.read(|cad| cad.select_window(area.0, crossing))
    }

    /// Visible objects touching or enclosed by a simple crossing polygon.
    fn select_crossing_polygon(&self, points: Vec<PyPoint>) -> PyResult<Vec<EntityId>> {
        let polygon = SelectionPolygon::new(
            points.into_iter().map(|p| p.0).collect(),
            Tolerance::DEFAULT,
        )
        .map_err(CadError::from)
        .py()?;
        self.read(|cad| cad.select_crossing_polygon(&polygon))
    }

    /// Visible objects wholly inside a simple polygon (WP, the window lasso).
    fn select_window_polygon(&self, points: Vec<PyPoint>) -> PyResult<Vec<EntityId>> {
        let polygon = SelectionPolygon::new(
            points.into_iter().map(|p| p.0).collect(),
            Tolerance::DEFAULT,
        )
        .map_err(CadError::from)
        .py()?;
        self.read(|cad| cad.select_window_polygon(&polygon))
    }

    /// Visible objects meeting a fence path (F, the fence lasso).
    fn select_fence(&self, points: Vec<PyPoint>) -> PyResult<Vec<EntityId>> {
        let path: Vec<_> = points.into_iter().map(|p| p.0).collect();
        self.read(|cad| cad.select_fence(&path))
    }

    /// Exact ordered TRIM/EXTEND fence picks; crossing uses two corners.
    #[pyo3(signature = (points, crossing = false))]
    fn fence_picks(
        &self,
        points: Vec<PyPoint>,
        crossing: bool,
    ) -> PyResult<Vec<(EntityId, (f64, f64))>> {
        let path: Vec<_> = points.into_iter().map(|p| p.0).collect();
        let hits = self.read(|cad| cad.fence_picks(&path, crossing))?.py()?;
        Ok(hits
            .into_iter()
            .map(|(id, p)| (id, (p.x(), p.y())))
            .collect())
    }

    /// The object snap under `cursor` within `aperture` (world units) among
    /// the active `modes` (AutoCAD keys: END, MID, CEN, GCE, NOD, QUA, INT,
    /// INS, PER, TAN, NEA, APP); `last_point` is needed for PER and TAN (ADR 0016
    /// D5).
    #[pyo3(signature = (cursor, aperture, modes, last_point = None))]
    fn snap(
        &self,
        cursor: PyPoint,
        aperture: f64,
        modes: Vec<String>,
        last_point: Option<PyPoint>,
    ) -> PyResult<Option<CadSnap>> {
        let modes = snap_kinds(&modes)?;
        let from = last_point.map(|p| p.0);
        let found = self
            .read(|cad| cad.snap(cursor.0, aperture, &modes, from))?
            .py()?;
        Ok(found.map(CadSnap))
    }

    /// The object snaps for the cursor, as :meth:`snap` takes them: the
    /// first is :meth:`snap`'s, the rest what Tab steps through
    /// (milestone 02.16), each place once; with `every` all of them, else
    /// only those of the first kind that finds one, as cheap as :meth:`snap`.
    #[pyo3(signature = (cursor, aperture, modes, last_point = None, every = false))]
    fn snaps(
        &self,
        cursor: PyPoint,
        aperture: f64,
        modes: Vec<String>,
        last_point: Option<PyPoint>,
        every: bool,
    ) -> PyResult<Vec<CadSnap>> {
        let modes = snap_kinds(&modes)?;
        let from = last_point.map(|p| p.0);
        let found = self
            .read(|cad| cad.snaps(cursor.0, aperture, &modes, from, every))?
            .py()?;
        Ok(found.into_iter().map(CadSnap).collect())
    }

    /// The line or arc drawn under `cursor` within `aperture` (world
    /// units), for object snap tracking's Extension and Parallel (milestone
    /// 02.16): `("line", start, end)` or `("arc", center, radius,
    /// start_angle, end_angle)`, the arc counterclockwise, angles in
    /// radians; None if there is none.
    fn track_curve(&self, cursor: PyPoint, aperture: f64) -> PyResult<Option<PyTrackCurve>> {
        let found = self.read(|cad| cad.track_curve(cursor.0, aperture))?.py()?;
        Ok(found.map(|curve| match curve {
            TrackCurve::Line(l) => PyTrackCurve::Line((
                "line",
                (l.start().x(), l.start().y()),
                (l.end().x(), l.end().y()),
            )),
            TrackCurve::Arc(a) => PyTrackCurve::Arc((
                "arc",
                (a.center().x(), a.center().y()),
                a.radius(),
                a.start_angle(),
                a.end_angle(),
            )),
        }))
    }

    /// The grips of `entity_ids` (ADR 0016 D7), entity by entity in the
    /// order given; kinds without grips yet (texts…) have none.
    fn grips(&self, entity_ids: Vec<EntityId>) -> PyResult<Vec<CadGrip>> {
        let grips = self.read(|cad| cad.grips(&entity_ids))?;
        Ok(grips.into_iter().map(CadGrip).collect())
    }

    /// Every layer: "0" first, then by name ignoring case. Each counts its
    /// objects by going through the whole drawing, unless `count_objects`
    /// is false: then each count is 0, and the call costs nothing that
    /// grows with the drawing.
    #[pyo3(signature = (count_objects = true))]
    fn get_layers(&self, count_objects: bool) -> PyResult<Vec<CadLayerInfo>> {
        let layers = self.read(|cad| {
            let doc = cad.document();
            if count_objects {
                doc.layers()
            } else {
                doc.layers_uncounted()
            }
        })?;
        Ok(layers.into_iter().map(CadLayerInfo).collect())
    }

    /// The line types loaded in the drawing, excluding `ByLayer` and `ByBlock`.
    fn get_linetypes(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().linetypes())
    }

    /// Loaded simple definitions as `(name, description, pattern)` tuples.
    fn get_linetype_definitions(&self) -> PyResult<Vec<(String, String, Vec<f64>)>> {
        Ok(self
            .read(|cad| cad.linetype_definitions())?
            .into_iter()
            .filter(|item| item.complex.is_empty())
            .map(|item| (item.name, item.description, item.pattern))
            .collect())
    }

    /// Loaded linetype definitions, including text and shape descriptors.
    fn get_linetype_definition_details(&self) -> PyResult<Vec<PyLinetypeDefinition>> {
        Ok(self
            .read(|cad| cad.linetype_definitions())?
            .into_iter()
            .map(linetype_to_py)
            .collect())
    }

    /// Parses simple AutoCAD `.lin` records; complex text/shape records are rejected.
    #[staticmethod]
    fn parse_linetype_file(contents: &str) -> PyResult<Vec<(String, String, Vec<f64>)>> {
        let items = arq_core::Document::parse_linetype_file(contents)
            .map_err(|error| PyValueError::new_err(error.to_string()))?;
        if items.iter().any(|item| !item.complex.is_empty()) {
            return Err(PyValueError::new_err(
                "complex text/shape definitions require parse_linetype_file_full",
            ));
        }
        Ok(items
            .into_iter()
            .map(|item| (item.name, item.description, item.pattern))
            .collect())
    }

    /// Parses simple and complex AutoCAD `.lin` records.
    #[staticmethod]
    fn parse_linetype_file_full(contents: &str) -> PyResult<Vec<PyLinetypeDefinition>> {
        arq_core::Document::parse_linetype_file(contents)
            .map(|items| items.into_iter().map(linetype_to_py).collect())
            .map_err(|error| PyValueError::new_err(error.to_string()))
    }

    /// Loads selected simple definitions from a `.lin` file in one undo step.
    fn load_linetypes(
        &self,
        definitions: Vec<(String, String, Vec<f64>)>,
    ) -> PyResult<CadChangeSet> {
        let definitions = definitions
            .into_iter()
            .map(|(name, description, pattern)| LinetypeDefinition {
                name,
                description,
                pattern,
                complex: Vec::new(),
            })
            .collect::<Vec<_>>();
        self.change(|cad| cad.load_linetypes(&definitions))
    }

    /// Loads selected simple and complex definitions from a `.lin` file.
    fn load_linetypes_full(
        &self,
        definitions: Vec<PyLinetypeDefinition>,
    ) -> PyResult<CadChangeSet> {
        let definitions = definitions
            .into_iter()
            .map(linetype_from_py)
            .collect::<PyResult<Vec<_>>>()?;
        self.change(|cad| cad.load_linetypes(&definitions))
    }

    /// Creates or edits a simple definition.
    fn set_linetype(
        &self,
        name: &str,
        description: &str,
        pattern: Vec<f64>,
    ) -> PyResult<CadChangeSet> {
        let definition = LinetypeDefinition {
            name: name.to_owned(),
            description: description.to_owned(),
            pattern,
            complex: Vec::new(),
        };
        self.change(|cad| cad.set_linetype(&definition))
    }

    /// Creates or replaces a simple or complex definition.
    fn set_linetype_full(&self, definition: PyLinetypeDefinition) -> PyResult<CadChangeSet> {
        let definition = linetype_from_py(definition)?;
        self.change(|cad| cad.set_linetype(&definition))
    }

    /// Renames a definition and updates its layer/entity references.
    fn rename_linetype(&self, old_name: &str, new_name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_linetype(old_name, new_name))
    }

    /// Deletes an unused custom definition.
    fn delete_linetype(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_linetype(name))
    }

    /// The loaded linetypes a layer or an entity uses, in model space or
    /// inside a block (ByLayer, ByBlock and Continuous left out).
    fn used_linetypes(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().used_linetypes())
    }

    /// The colors the drawing uses, as `(color, layers, objects)`: how many
    /// layers have each, and how many objects of their own, a hatch's
    /// gradient and background too (ByLayer and ByBlock left out).
    fn used_colors(&self) -> PyResult<Vec<(CadColor, usize, usize)>> {
        self.read(|cad| {
            let used = cad.document().used_colors().into_iter();
            used.map(|each| (CadColor(each.color), each.layers, each.objects))
                .collect()
        })
    }

    /// The current linetype (CELTYPE), which what is drawn next takes.
    #[getter]
    fn current_linetype(&self) -> PyResult<String> {
        self.read(|cad| cad.document().current_linetype())
    }

    /// Sets the current linetype (CELTYPE): `ByLayer`, `ByBlock` or one
    /// loaded, in one undo step.
    fn set_current_linetype(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_linetype(name))
    }

    /// The current color (CECOLOR), which what is drawn next takes.
    #[getter]
    fn current_color(&self) -> PyResult<CadColor> {
        self.read(|cad| CadColor(cad.document().current_color()))
    }

    /// Sets the current color (CECOLOR): ByLayer, ByBlock, an index or
    /// RGB, in one undo step.
    fn set_current_color(&self, color: CadColor) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_color(color.0))
    }

    /// DIMASSOC (ADR 0059 D4), kept in the drawing: 2 associative (a new
    /// drawing's), 1 non-associative, 0 exploded.
    #[getter]
    fn dimension_associativity(&self) -> PyResult<i16> {
        self.read(|cad| cad.document().dimension_associativity())
    }

    /// Sets DIMASSOC, in one undo step; a value other than 0, 1 or 2
    /// raises, the drawing unchanged.
    fn set_dimension_associativity(&self, value: i16) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_dimension_associativity(value))
    }

    /// The current lineweight (CELWEIGHT), which what is drawn next takes:
    /// `ByLayer`, `ByBlock`, `Default` or `"0.25 mm"`.
    #[getter]
    fn current_lineweight(&self) -> PyResult<String> {
        self.read(|cad| cad.document().current_lineweight())
    }

    /// Sets the current lineweight (CELWEIGHT), as `current_lineweight`
    /// shows it, in one undo step.
    fn set_current_lineweight(&self, value: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_lineweight(value))
    }

    /// The current linetype scale (CELTSCALE), which what is drawn next takes.
    #[getter]
    fn current_linetype_scale(&self) -> PyResult<f64> {
        self.read(|cad| cad.document().current_linetype_scale())
    }

    /// Sets the current linetype scale (CELTSCALE), a number above zero,
    /// in one undo step.
    fn set_current_linetype_scale(&self, scale: f64) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_linetype_scale(scale))
    }

    /// The drawing's global linetype scale (LTSCALE).
    #[getter]
    fn global_linetype_scale(&self) -> PyResult<f64> {
        self.read(|cad| cad.document().global_linetype_scale())
    }

    /// Sets the drawing's global linetype scale (LTSCALE), a finite number
    /// above zero, in one undo step.
    fn set_global_linetype_scale(&self, scale: f64) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_global_linetype_scale(scale))
    }

    /// The drawing's point style (ADR 0066 D1): PDMODE, the figure every
    /// point is drawn as, and PDSIZE, its size (above 0 in drawing units,
    /// 0 or below a percentage of the view's height).
    fn point_style(&self) -> PyResult<(i16, f64)> {
        self.read(|cad| cad.document().point_style())
    }

    /// Sets PDMODE and PDSIZE (PTYPE), in one undo step.
    fn set_point_style(&self, mode: i16, size: f64) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_point_style(mode, size))
    }

    /// DELOBJ (ADR 0066 D4): whether REGION and EXTRUDE erase the objects
    /// they are made from.
    fn delete_objects(&self) -> PyResult<bool> {
        self.read(|cad| cad.document().delete_objects())
    }

    /// Sets DELOBJ, in one undo step.
    fn set_delete_objects(&self, delete: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_delete_objects(delete))
    }

    /// REGION (ADR 0066 D4): a region for each closed loop `entity_ids`
    /// make, on the layer of its first object, erasing those objects unless
    /// DELOBJ is 0: the regions made, the objects rejected (closed but
    /// making no region, or in a loop that crosses itself), and what
    /// changed.
    fn make_regions(
        &self,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<(Vec<EntityId>, Vec<EntityId>, CadChangeSet)> {
        let (out, changes) = self.edit(|cad| cad.make_regions(&entity_ids))?;
        Ok((out.regions, out.rejected, CadChangeSet(changes)))
    }

    /// How many loops BOUNDARY would make for `point` among `entity_ids`
    /// (ADR 0066 D5): the loop around it and, with `islands`, those
    /// directly inside; 0 when no loop goes round it.
    fn boundary_loops(
        &self,
        point: PyPoint,
        entity_ids: Vec<EntityId>,
        islands: bool,
    ) -> PyResult<usize> {
        self.read(|cad| cad.document().boundary_loops(point.0, &entity_ids, islands))?
            .py()
    }

    /// BOUNDARY: for each of `points`, the loop around it among
    /// `entity_ids` and, with `islands`, the outlines inside it, each made
    /// a closed polyline or, with `regions`, a region on the current layer;
    /// one undo step. A point in no loop raises and makes nothing.
    fn make_boundaries(
        &self,
        points: Vec<PyPoint>,
        entity_ids: Vec<EntityId>,
        islands: bool,
        regions: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let at: Vec<_> = points.iter().map(|p| p.0).collect();
        let kind = if regions {
            arq_core::BoundaryKind::Region
        } else {
            arq_core::BoundaryKind::Polyline
        };
        let (made, changes) =
            self.edit(|cad| cad.make_boundaries(&at, &entity_ids, islands, kind))?;
        Ok((made, CadChangeSet(changes)))
    }

    /// BOUNDARY's Select objects: each closed object of `entity_ids` made a
    /// closed polyline or, with `regions`, a region on the current layer;
    /// the boundaries made and the objects rejected. One undo step.
    fn make_object_boundaries(
        &self,
        entity_ids: Vec<EntityId>,
        regions: bool,
    ) -> PyResult<(Vec<EntityId>, Vec<EntityId>, CadChangeSet)> {
        let kind = if regions {
            arq_core::BoundaryKind::Region
        } else {
            arq_core::BoundaryKind::Polyline
        };
        let (made, rejected, changes) =
            self.edit(|cad| cad.make_object_boundaries(&entity_ids, kind))?;
        Ok((made, rejected, CadChangeSet(changes)))
    }

    /// What finds the area HATCH fills around a point among `entity_ids`
    /// (ADR 0070 D4): with which `islands` ("normal", "outer" or "ignore"),
    /// whether `texts` are left clear, and the widest `gap` closed.
    fn hatch_area_finder(
        &self,
        entity_ids: Vec<EntityId>,
        islands: &str,
        texts: bool,
        gap: f64,
    ) -> PyResult<CadAreaFinder> {
        let search = area_search(islands, texts, gap)?;
        self.read(|cad| cad.document().area_finder(&entity_ids, search))?
            .py()
            .map(CadAreaFinder)
    }

    /// The areas `entity_ids` close, each alone or chained end to end, those
    /// inside another its islands; and the objects that close none.
    fn hatch_areas_of(
        &self,
        entity_ids: Vec<EntityId>,
        islands: &str,
        texts: bool,
        gap: f64,
    ) -> PyResult<(Vec<CadHatchArea>, Vec<EntityId>)> {
        let search = area_search(islands, texts, gap)?;
        let (areas, rejected) = self
            .read(|cad| cad.document().areas_of(&entity_ids, search))?
            .py()?;
        Ok((areas.into_iter().map(CadHatchArea).collect(), rejected))
    }

    /// HATCH: `areas` filled as `look` says, all of them one hatch, or one
    /// each when `separate`; one undo step.
    #[pyo3(signature = (areas, look, separate = false))]
    #[allow(clippy::needless_pass_by_value)]
    fn add_hatches(
        &self,
        areas: Vec<PyRef<'_, CadHatchArea>>,
        look: PyRef<'_, CadHatchLook>,
        separate: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let areas: Vec<_> = areas.iter().map(|area| area.0.clone()).collect();
        let (made, changes) = self.edit(|cad| cad.add_hatches(&areas, &look.0, separate))?;
        Ok((made, CadChangeSet(changes)))
    }

    /// HATCHEDIT: gives each hatch the `parts` of its look ("fill",
    /// "islands", "origin", "background", "color", "layer",
    /// "transparency"); one undo step, or none when nothing changes.
    #[allow(clippy::needless_pass_by_value)]
    fn change_hatches(
        &self,
        changes: Vec<(EntityId, PyRef<'_, CadHatchLook>)>,
        parts: Vec<String>,
    ) -> PyResult<CadChangeSet> {
        let parts = hatch_parts_from_py(&parts)?;
        let changes: Vec<_> = changes
            .iter()
            .map(|(id, look)| (*id, look.0.clone()))
            .collect();
        self.edit(|cad| cad.change_hatches(&changes, parts))
            .map(CadChangeSet)
    }

    /// The areas hatch `entity_id` fills; none when it is no hatch, or not
    /// in the plan of the drawing.
    fn areas_of_hatch(&self, entity_id: EntityId) -> PyResult<Vec<CadHatchArea>> {
        let areas = self.read(|cad| cad.document().areas_of_hatch(entity_id))?;
        Ok(areas.into_iter().map(CadHatchArea).collect())
    }

    /// HATCHEDIT: hatch `entity_id` fills `areas` from now on; one undo
    /// step, or none when it does already.
    #[allow(clippy::needless_pass_by_value)]
    fn change_hatch_area(
        &self,
        entity_id: EntityId,
        areas: Vec<PyRef<'_, CadHatchArea>>,
    ) -> PyResult<CadChangeSet> {
        let areas: Vec<_> = areas.iter().map(|area| area.0.clone()).collect();
        self.edit(|cad| cad.change_hatch_area(entity_id, &areas))
            .map(CadChangeSet)
    }

    /// HATCHEDIT: each hatch split into one for each area it fills; the new
    /// ones, in one undo step.
    #[allow(clippy::needless_pass_by_value)]
    fn separate_hatches(
        &self,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let (made, changes) = self.edit(|cad| cad.separate_hatches(&entity_ids))?;
        Ok((made, CadChangeSet(changes)))
    }

    /// HATCHEDIT: the boundary of each hatch made again on the current
    /// layer, of closed polylines or, with `regions`, of regions; one undo
    /// step. With `associate`, each hatch follows its new one from now on.
    #[allow(clippy::needless_pass_by_value)]
    fn make_hatch_boundaries(
        &self,
        entity_ids: Vec<EntityId>,
        regions: bool,
        associate: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let kind = if regions {
            arq_core::BoundaryKind::Region
        } else {
            arq_core::BoundaryKind::Polyline
        };
        let (made, changes) =
            self.edit(|cad| cad.make_hatch_boundaries(&entity_ids, kind, associate))?;
        Ok((made, CadChangeSet(changes)))
    }

    /// How hatch `entity_id` is made, to make others like it; None when it
    /// is no hatch, or one with nothing to draw.
    fn hatch_look(&self, entity_id: EntityId) -> PyResult<Option<CadHatchLook>> {
        self.read(|cad| cad.document().hatch_look(entity_id).map(CadHatchLook))
    }

    /// Draws a POINT at `at` `(x, y, z)` on the current layer (POINT).
    fn add_point(&self, at: (f64, f64, f64)) -> PyResult<(EntityId, CadChangeSet)> {
        let (x, y, z) = at;
        self.create(|cad| cad.add_point(arq_geometry::Point3::new(x, y, z)?))
    }

    /// DIVIDE: marks cutting object `entity_id` into `count` equal parts,
    /// points or references to `block` (turned along it when `align`); one
    /// undo step. Returns the marks' ids, in order along it.
    #[pyo3(signature = (entity_id, count, block = None, align = true))]
    fn divide(
        &self,
        entity_id: EntityId,
        count: usize,
        block: Option<String>,
        align: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let with = mark_with(block, align);
        self.edit(|cad| cad.divide_entity(entity_id, count, &with))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// MEASURE: a mark every `length` along object `entity_id` from the end
    /// nearer `picked`, points or references to `block`; one undo step.
    #[pyo3(signature = (entity_id, length, picked, block = None, align = true))]
    fn measure(
        &self,
        entity_id: EntityId,
        length: f64,
        picked: PyPoint,
        block: Option<String>,
        align: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let with = mark_with(block, align);
        self.edit(|cad| cad.measure_entity(entity_id, length, picked.0, &with))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// The layer with this id.
    fn get_layer(&self, layer_id: LayerId) -> PyResult<CadLayerInfo> {
        self.read(|cad| cad.document().layer(layer_id))?
            .map(CadLayerInfo)
            .ok_or(CadError::LayerNotFound(layer_id))
            .py()
    }

    /// The layer with this name, ignoring case; `None` if there is none.
    fn get_layer_by_name(&self, name: &str) -> PyResult<Option<CadLayerInfo>> {
        Ok(self
            .read(|cad| cad.document().layer_by_name(name))?
            .map(CadLayerInfo))
    }

    /// The drawing's default text height (TEXTSIZE).
    #[getter]
    fn text_size(&self) -> PyResult<f64> {
        self.read(|cad| cad.document().text_size())
    }

    /// Whether the drawing shows lineweights (LWDISPLAY, ADR 0047 D1): kept
    /// in the file, off in a new drawing. Setting it is not an edit: no undo
    /// step, and the drawing stays as modified as it was.
    #[getter]
    fn lineweight_display(&self) -> PyResult<bool> {
        self.read(|cad| cad.document().lineweight_display())
    }

    #[setter]
    fn set_lineweight_display(&self, shown: bool) -> PyResult<()> {
        self.edit(|cad| {
            cad.set_lineweight_display(shown);
            Ok(())
        })
    }

    /// The grid and the snap the drawing keeps (02.18): AutoCAD's
    /// template's in a new drawing, the file's in one opened.
    #[getter]
    fn grid_snap(&self) -> PyResult<CadGridSnap> {
        Ok(CadGridSnap(self.read(|cad| cad.document().grid_snap())?))
    }

    /// Keeps the grid and the snap in the drawing. Not an edit: no undo
    /// step, and the drawing stays as modified as it was. Raises, and
    /// keeps nothing, when a value is not one it can keep: a snap spacing
    /// not above zero, a negative grid spacing, a value not finite, a major
    /// lines' interval outside 1 to 100.
    fn set_grid_snap(&self, settings: CadGridSnap) -> PyResult<()> {
        self.edit(|cad| cad.set_grid_snap(settings.0))
    }

    /// The grid and the snap of the tiled viewport `viewport` (ADR 0052
    /// D2). Raises when there is no such viewport.
    fn grid_snap_of(&self, viewport: u64) -> PyResult<CadGridSnap> {
        self.read(|cad| cad.document().grid_snap_of(viewport))?
            .map(CadGridSnap)
            .ok_or_else(|| no_viewport(viewport))
    }

    /// Keeps the grid and the snap of the tiled viewport `viewport`, as
    /// :meth:`set_grid_snap` keeps the current one's. Not an edit.
    fn set_grid_snap_of(&self, viewport: u64, settings: CadGridSnap) -> PyResult<()> {
        self.edit(|cad| cad.set_grid_snap_of(viewport, settings.0))
    }

    /// The tiled viewports (ADR 0052), the current one first: each its
    /// identity and its lower left and upper right corners on model
    /// space's unit square, Y up. One filling it when the drawing's do not
    /// tile it.
    #[getter]
    fn viewports(&self) -> PyResult<Vec<PyTile>> {
        self.read(|cad| tiles(cad.document().tiled_viewports()))
    }

    /// The current viewport's identity, if the drawing has one.
    #[getter]
    fn current_viewport(&self) -> PyResult<Option<u64>> {
        self.read(|cad| cad.document().current_viewport())
    }

    /// The drawing's layouts (ADR 0072), in the order of their tabs,
    /// without Model.
    #[getter]
    fn layouts(&self) -> PyResult<Vec<CadLayout>> {
        self.read(|cad| {
            let found = cad.document().layouts();
            found.into_iter().map(CadLayout).collect()
        })
    }

    /// The papers known by name, upright: their name, and their width and
    /// height in millimeters.
    #[staticmethod]
    fn papers() -> Vec<(&'static str, (f64, f64))> {
        arq_core::PAPERS.iter().map(|p| (p.name, p.size)).collect()
    }

    /// Adds a layout after the others (ADR 0072 D6), empty, on a paper of
    /// `size`, its width and height as it is seen, with `margins`, left,
    /// bottom, right and top, all in millimeters; returns its id. Raises
    /// for a name that is taken or cannot be. It does not come to the
    /// front.
    #[pyo3(signature = (name, size, margins = (0.0, 0.0, 0.0, 0.0)))]
    fn add_layout(
        &self,
        name: &str,
        size: (f64, f64),
        margins: (f64, f64, f64, f64),
    ) -> PyResult<(u64, CadChangeSet)> {
        self.create(|cad| cad.add_layout(name, Some(page_setup(size, margins))))
    }

    /// Gives a layout another paper; what is drawn on its sheet stays where
    /// it is, and the printer it names is kept.
    #[pyo3(signature = (layout, size, margins = (0.0, 0.0, 0.0, 0.0)))]
    fn set_page(
        &self,
        layout: u64,
        size: (f64, f64),
        margins: (f64, f64, f64, f64),
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_page(layout, page_setup(size, margins)))
    }

    /// Gives layouts the plot style table `name`, a file's name without its
    /// folder; empty, none. One undo step. Raises for a name no file can
    /// have; whether there is such a file is not asked.
    fn set_plot_styles(&self, layouts: Vec<u64>, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_plot_styles(&layouts, name))
    }

    /// Keeps in the page of a layout how it is plotted, one undo step: its
    /// table, as `set_plot_styles`; its options, and with `placing` what of
    /// it, at what scale, how far from the corner and whether upside down,
    /// as `CadLayout` says them. The sheet stays as it is seen. `transparency`
    /// is left unsaid with `None`.
    ///
    /// Raises for a name no file can have, or an impossible placing. One that
    /// its page cannot say without changing the sheet, plotted at a scale
    /// already, is left as it was: the layout tells.
    #[pyo3(signature = (layout, plot_styles, *, uses_plot_styles, lineweights,
        scale_lineweights, transparency, paper_on_top, placing=None))]
    #[allow(clippy::too_many_arguments, clippy::fn_params_excessive_bools)]
    fn set_plot_setup(
        &self,
        layout: u64,
        plot_styles: &str,
        uses_plot_styles: bool,
        lineweights: bool,
        scale_lineweights: bool,
        transparency: Option<bool>,
        paper_on_top: bool,
        placing: Option<PyPlacing>,
    ) -> PyResult<CadChangeSet> {
        let options = arq_core::PlotOptions {
            lineweights,
            scale_lineweights,
            transparency,
            plot_styles: uses_plot_styles,
            paper_on_top,
        };
        let placing = placing
            .map(|(area, scale, offset, upside_down)| {
                let said = placed_as(area, scale, offset)?;
                Ok::<_, PyErr>(arq_core::PlotPlacing {
                    area: said.area,
                    other_area: false,
                    scale: said.scale,
                    offset: said.offset,
                    upside_down,
                })
            })
            .transpose()?;
        self.change(|cad| {
            // One we do not offer, said as the extents, stays what it was.
            let other = cad
                .document()
                .layout(layout)
                .is_some_and(|l| l.page.placing.other_area);
            let placing = placing.map(|placing| arq_core::PlotPlacing {
                other_area: other && placing.area == arq_core::PlotArea::Extents,
                ..placing
            });
            cad.set_plot_setup(layout, plot_styles, options, placing.as_ref())
        })
    }

    /// Gives layouts a page of their own and how it is plotted, one undo
    /// step. Raises for one that cannot be.
    fn change_page(&self, layouts: Vec<u64>, page: &CadPage) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.change_setup(&layouts, &page.0))
    }

    /// A layout as `change_page` would leave it, changing nothing. Raises as
    /// it does.
    fn layout_with(&self, layout: u64, page: &CadPage) -> PyResult<CadLayout> {
        self.read(|cad| cad.document().layout_with(layout, &page.0))?
            .py()
            .map(CadLayout)
    }

    /// The page setups with a name that sheets can use (ADR 0074 D11), by
    /// their names, each as a layout with its page and nothing on it.
    #[getter]
    fn page_setups(&self) -> PyResult<Vec<CadLayout>> {
        self.read(|cad| {
            let found = cad.document().page_setups();
            found.into_iter().map(CadLayout).collect()
        })
    }

    /// Keeps a page setup called `name`; `instead_of` another it changes that
    /// one, and the layouts that use it. One undo step. Raises for a name
    /// that is another's or cannot be, and for a page that cannot be.
    #[pyo3(signature = (name, page, instead_of=None))]
    fn put_page_setup(
        &self,
        name: &str,
        page: &CadPage,
        instead_of: Option<&str>,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.put_page_setup(name, &page.0, instead_of))
    }

    /// Model space as a layout: what its page says of how it is plotted, its
    /// unit as long as the drawing's, and no paper on it. Its id is what
    /// `CadPlotter.add_sheet` takes to plot it.
    #[getter]
    fn model_layout(&self) -> PyResult<CadLayout> {
        self.read(|cad| {
            let doc = cad.document();
            CadLayout(on_the_plane(doc, doc.model_layout()))
        })
    }

    /// What the drawing says the screen shows of model space: a box on the
    /// plane it is seen on; `None` when it says nothing.
    #[getter]
    fn model_shown(&self) -> PyResult<Option<(f64, f64, f64, f64)>> {
        self.read(|cad| {
            let doc = cad.document();
            let ((x, y), height) = arq_render::View::kept_frame(doc.kept_view()?)?;
            let (wide, high) = (height * doc.shown_aspect()? / 2.0, height / 2.0);
            Some((x - wide, y - high, x + wide, y + high))
        })
    }

    /// Where a point of the plan is on the plane model space is seen on.
    fn seen_from_plan(&self, point: (f64, f64)) -> PyResult<(f64, f64)> {
        let at = arq_geometry::Point3::new(point.0, point.1, 0.0).py()?;
        self.read(|cad| arq_render::View::kept_in(cad.document()).project(at))
    }

    /// Gives model space a page and how it is plotted, one undo step. Raises
    /// for one that cannot be.
    fn set_model_page(&self, page: &CadPage) -> PyResult<CadChangeSet> {
        self.change(|cad| {
            let given = from_the_target(cad.document(), &page.0);
            cad.set_model_page(&given)
        })
    }

    /// The drawing's page setups for model space, by their names, each as
    /// `model_layout` says its page.
    #[getter]
    fn model_page_setups(&self) -> PyResult<Vec<CadLayout>> {
        self.read(|cad| {
            let doc = cad.document();
            let found = doc.model_page_setups().into_iter();
            found.map(|s| CadLayout(on_the_plane(doc, s))).collect()
        })
    }

    /// Keeps a page setup for model space called `name`, in the place of the
    /// one there is by it. One undo step. Raises for a name that is a
    /// sheet's or cannot be, and for a page that cannot be.
    fn put_model_page_setup(&self, name: &str, page: &CadPage) -> PyResult<CadChangeSet> {
        self.change(|cad| {
            let given = from_the_target(cad.document(), &page.0);
            cad.put_model_page_setup(name, &given)
        })
    }

    /// Whether there is a page setup called `name`, for sheets or for model
    /// space, whatever its capitals.
    fn has_page_setup(&self, name: &str) -> PyResult<bool> {
        self.read(|cad| cad.document().has_page_setup(name))
    }

    /// Gives layouts the page setup `name`; empty, they stay as they are and
    /// use none. One undo step. Raises when there is none called so.
    fn use_page_setup(&self, layouts: Vec<u64>, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.use_page_setup(&layouts, name))
    }

    /// Removes the page setup `name`; the layouts that use it stay as they
    /// are. One undo step. Raises when there is none.
    fn remove_page_setup(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.remove_page_setup(name))
    }

    /// Whether some layout or page setup names the plot style table `table`.
    fn names_plot_styles(&self, table: &str) -> PyResult<bool> {
        self.read(|cad| cad.document().names_plot_styles(table))
    }

    /// Has every layout and page setup that names the plot style table `old`
    /// name `new`: the same one called something else. One undo step. Raises
    /// when none names it, or for a name that cannot be.
    fn rename_plot_styles(&self, old: &str, new: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_plot_styles(old, new))
    }

    /// Brings page setups of `source`, another drawing, one whose name is
    /// taken with a number after it. One undo step. Returns what each is
    /// called here.
    fn bring_page_setups(
        &self,
        source: &CadDocument,
        names: Vec<String>,
    ) -> PyResult<(Vec<String>, CadChangeSet)> {
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        self.store
            .bring_page_setups(source.id, self.id, &names)
            .py()
            .map(|(brought, changes)| (brought, CadChangeSet(changes)))
    }

    /// `name`, with a number after it when it is another page setup's.
    fn free_setup_name(&self, name: &str) -> PyResult<String> {
        self.read(|cad| cad.document().free_setup_name(name))
    }

    /// The viewports of a layout that a part of falls out of what is printed
    /// of its paper. Raises when there is no such layout.
    fn viewports_cut(&self, layout: u64) -> PyResult<Vec<u64>> {
        self.read(|cad| cad.document().viewports_cut(layout))?.py()
    }

    /// Puts the viewports of a layout on its paper as they were in `before`,
    /// what was printed of another (`CadLayout.printable`): moved and
    /// trimmed, at the scale they had. ``into`` is the part of the paper
    /// they fill, when it is not all that is printed. One undo step.
    #[pyo3(signature = (layout, before, into = None))]
    fn fit_viewports(
        &self,
        layout: u64,
        before: CadBounds2,
        into: Option<CadBounds2>,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.fit_viewports(layout, before.0, into.map(|room| room.0)))
    }

    /// Shows a layout as it will be plotted, with the plot styles it names,
    /// or with the drawing's own colors.
    fn show_plot_styles(&self, layout: u64, shown: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.show_plot_styles(layout, shown))
    }

    /// Renames a layout. Raises for a name that is taken or cannot be.
    fn rename_layout(&self, layout: u64, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_layout(layout, name))
    }

    /// Puts a layout at `position` among the layouts, 0 the first.
    fn move_layout(&self, layout: u64, position: usize) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.move_layout(layout, position))
    }

    /// Deletes a layout with what is on it. Raises for the only one.
    fn delete_layout(&self, layout: u64) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_layout(layout))
    }

    /// Copies a layout after the others, called `name`: its page, its
    /// viewports and what is drawn on it. Returns the copy's id and the
    /// kinds of the objects that could not be copied, each with how many.
    fn copy_layout(
        &self,
        layout: u64,
        name: &str,
    ) -> PyResult<(u64, std::collections::BTreeMap<String, usize>, CadChangeSet)> {
        self.edit(|cad| cad.copy_layout(layout, name))
            .map(|(made, changes)| (made.id, made.left_out, CadChangeSet(changes)))
    }

    /// Brings a layout of `source`, another drawing, after the ones here,
    /// called `name`, with the blocks, layers, linetypes and text styles it
    /// uses that this drawing lacks; its viewports show this drawing's
    /// model. Returns what `copy_layout` does.
    fn bring_layout(
        &self,
        source: &CadDocument,
        layout: u64,
        name: &str,
    ) -> PyResult<(u64, std::collections::BTreeMap<String, usize>, CadChangeSet)> {
        self.store
            .bring_layout(source.id, self.id, layout, name)
            .py()
            .map(|(made, changes)| (made.id, made.left_out, CadChangeSet(changes)))
    }

    /// The template of the user's the sheet of ``layout`` was made with, by
    /// its name; `None` when none is said.
    fn sheet_template(&self, layout: u64) -> PyResult<Option<String>> {
        self.read(|cad| cad.document().sheet_template(layout))
    }

    /// Says that the sheets of ``layouts`` were made with the template
    /// ``name``, or with none: one undo step. Raises when there is no such
    /// layout.
    fn set_sheet_template(&self, layouts: Vec<u64>, name: Option<&str>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_sheet_template(&layouts, name))
    }

    /// What is said of the title block of the sheet of ``layout``, a text of
    /// the application's; `None` when nothing is.
    fn sheet_title(&self, layout: u64) -> PyResult<Option<String>> {
        self.read(|cad| cad.document().sheet_title(layout))
    }

    /// Says ``said`` of the title block of the sheet of ``layout``, or
    /// nothing: one undo step. Raises when there is no such layout.
    fn set_sheet_title(&self, layout: u64, said: Option<&str>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_sheet_title(layout, said))
    }

    /// The kind of plan the sheet of ``layout`` is: its name, what its
    /// numbers start with and how many figures they have; `None` when none
    /// is said.
    fn sheet_kind(&self, layout: u64) -> PyResult<Option<(String, String, u8)>> {
        self.read(|cad| {
            let kind = cad.document().sheet_kind(layout)?;
            Some((kind.name, kind.prefix, kind.digits))
        })
    }

    /// Says which kind of plan the sheet of ``layout`` is, as
    /// :meth:`sheet_kind` gives it, or that it is none: one undo step.
    /// Raises for one that could not number a layout.
    #[pyo3(signature = (layout, kind))]
    fn set_sheet_kind(
        &self,
        layout: u64,
        kind: Option<(String, String, u8)>,
    ) -> PyResult<CadChangeSet> {
        let kind = kind.map(|(name, prefix, digits)| SheetKind {
            name,
            prefix,
            digits,
        });
        self.change(|cad| cad.set_sheet_kind(&[layout], kind.as_ref()))
    }

    /// Renames several layouts at once: each may take the name another one
    /// leaves. Raises, with nothing renamed, when two would be called alike.
    fn rename_layouts(&self, names: Vec<(u64, String)>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_layouts(&names))
    }

    /// Brings the tab of a layout to the front, or Model's with `None`: the
    /// one the drawing opens on once saved. Not an edit, as the views are
    /// not (ADR 0072 D1). Raises when there is no such layout.
    fn bring_to_front(&self, layout: Option<u64>) -> PyResult<()> {
        self.edit(|cad| cad.bring_to_front(layout.map_or(Space::Model, Space::Layout)))
    }

    /// The layout whose tab is in front: the last one brought there, or the
    /// one that was when the drawing was saved; `None` for Model.
    #[getter]
    fn front_layout(&self) -> PyResult<Option<u64>> {
        self.read(|cad| match cad.document().space_in_front() {
            Space::Model => None,
            Space::Layout(id) => Some(id),
        })
    }

    /// The current space, where what is made goes and objects are picked
    /// (ADR 0072 D9): the layout whose paper it is, or `None` for model
    /// space, its tab in front or seen through a viewport entered.
    #[getter]
    fn current_layout(&self) -> PyResult<Option<u64>> {
        self.read(|cad| match cad.document().current_space() {
            Space::Model => None,
            Space::Layout(id) => Some(id),
        })
    }

    /// Enters the viewport `viewport` of the layout in front, or with
    /// `None` goes back to its paper. Not an edit. Raises when there is no
    /// such viewport there, or it shows nothing of the model.
    fn enter_viewport(&self, viewport: Option<u64>) -> PyResult<()> {
        self.edit(|cad| cad.enter_viewport(viewport))
    }

    /// The viewport entered; `None` on the paper and in model space's tab.
    #[getter]
    fn entered_viewport(&self) -> PyResult<Option<u64>> {
        self.read(|cad| cad.document().viewport_entered())
    }

    /// The viewports of a layout, in drawing order, without the one that
    /// keeps how the sheet itself is seen.
    fn layout_viewports(&self, layout: u64) -> PyResult<Vec<CadLayoutViewport>> {
        self.read(|cad| cad.document().layout_viewports(layout))?
            .map(|found| found.into_iter().map(CadLayoutViewport).collect())
            .ok_or_else(|| PyValueError::new_err(format!("no layout {layout}")))
    }

    /// Puts viewports on the paper of the layout in front, on the current
    /// layer, one for each pair of opposite corners: one undo step. They
    /// show the model as `view` says, ``(direction, center, height)`` as
    /// `CadView.frame` gives them, or all of it from above at the largest
    /// scale in use. Returns their ids. Refused in model space.
    #[pyo3(signature = (frames, *, view = None, visual_style = "2dwireframe", locked = false))]
    fn add_viewports(
        &self,
        frames: Vec<PyFrame>,
        view: Option<PySeen>,
        visual_style: &str,
        locked: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let new: Vec<_> = frames
            .into_iter()
            .map(|(a, b)| arq_core::NewViewport {
                edge: arq_core::ViewportEdge::Frame(Bounds2::new(a.0, b.0)),
                view: view.map(kept_view),
                visual_style: visual_style.to_owned(),
                locked,
            })
            .collect();
        self.edit(|cad| cad.add_viewports(&new))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Puts on the paper of the layout in front a viewport clipped to
    /// `edge`, a closed object drawn there: one undo step. The rest is as in
    /// `add_viewports`. They are moved, copied and erased together from then
    /// on. Refused for an object that is not closed or is the edge of
    /// another (`can_be_edge`).
    #[pyo3(signature = (edge, *, view = None, visual_style = "2dwireframe", locked = false))]
    fn add_clipped_viewport(
        &self,
        edge: EntityId,
        view: Option<PySeen>,
        visual_style: &str,
        locked: bool,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let new = arq_core::NewViewport {
            edge: arq_core::ViewportEdge::Object(edge),
            view: view.map(kept_view),
            visual_style: visual_style.to_owned(),
            locked,
        };
        self.edit(|cad| cad.add_viewports(std::slice::from_ref(&new)))
            .map(|(ids, changes)| (ids[0], CadChangeSet(changes)))
    }

    /// Whether an object of the sheet in front can be the edge of a new
    /// viewport: it is closed, and not the edge of another.
    fn can_be_edge(&self, entity: EntityId) -> PyResult<bool> {
        self.read(|cad| cad.document().can_be_edge(entity))
    }

    /// The viewports clipped to an object in the current space, each with
    /// that object, its edge; none in model space.
    fn clipped_viewports(&self) -> PyResult<Vec<(EntityId, EntityId)>> {
        self.read(|cad| cad.document().clipped_pairs())
    }

    /// Freezes layers in viewports of the layouts (`frozen` true), thaws
    /// them there (false), or leaves each as in a new viewport (`None`): one
    /// undo step (VPLAYER). Elsewhere they stay as they are.
    #[pyo3(signature = (viewports, layers, frozen))]
    fn freeze_layers_in(
        &self,
        viewports: Vec<EntityId>,
        layers: Vec<LayerId>,
        frozen: Option<bool>,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.freeze_layers_in(&viewports, &layers, frozen))
    }

    /// Whether layers are frozen in the viewports made from now on: one undo
    /// step.
    fn freeze_layers_in_new_viewports(
        &self,
        layers: Vec<LayerId>,
        frozen: bool,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.freeze_layers_in_new_viewports(&layers, frozen))
    }

    /// Makes layers frozen in every viewport of the drawing and in those to
    /// come (VPLAYER's Newfrz): one undo step. Returns their ids.
    fn create_frozen_layers(&self, names: Vec<String>) -> PyResult<(Vec<LayerId>, CadChangeSet)> {
        self.edit(|cad| cad.create_frozen_layers(&names))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Drops the colors, linetypes, lineweights and transparencies that
    /// viewports give the layers of their own: one undo step (MVIEW's
    /// LAyer). The layers frozen in them stay so.
    fn drop_layer_looks(&self, viewports: Vec<EntityId>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.drop_layer_looks(&viewports))
    }

    /// Changes viewports of a layout, one undo step for all; what is not
    /// given stays. `frame` is its rectangle, by two opposite corners: what
    /// it shows stays where it is on the paper, at its scale. `reduction` is
    /// a scale, 50 for 1:50, refused when the drawing says no units;
    /// `factor`, units of the sheet for each of the model. `direction` is
    /// where to see the model from, what is in the middle staying there.
    /// `whole`, all of the model as a new viewport shows it.
    #[pyo3(signature = (
        viewports, *, frame = None, view = None, direction = None, whole = false,
        reduction = None, factor = None, visual_style = None, locked = None, on = None,
    ))]
    #[expect(clippy::too_many_arguments, reason = "keywords of one change")]
    fn change_viewports(
        &self,
        viewports: Vec<EntityId>,
        frame: Option<PyFrame>,
        view: Option<PySeen>,
        direction: Option<(f64, f64, f64)>,
        whole: bool,
        reduction: Option<f64>,
        factor: Option<f64>,
        visual_style: Option<String>,
        locked: Option<bool>,
        on: Option<bool>,
    ) -> PyResult<CadChangeSet> {
        let change = arq_core::ViewportChange {
            frame: frame.map(|(a, b)| Bounds2::new(a.0, b.0)),
            view: view.map(kept_view),
            direction: direction.map(|(x, y, z)| [x, y, z]),
            whole,
            factor,
            reduction,
            visual_style,
            locked,
            on,
        };
        self.change(|cad| cad.change_viewports(&viewports, &change))
    }

    /// The rectangle a viewport has with its corner `index` (from the lower
    /// left one, counterclockwise; `grips`, kind "VP") at `point`, for
    /// `change_viewports`. Refused where it would have no size.
    fn viewport_with_corner(
        &self,
        viewport: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<PlainFrame> {
        self.read(|cad| {
            cad.document()
                .viewport_with_corner(viewport, index, point.0)
        })?
        .map(plain_frame)
        .map_err(arq_core::CadError::from)
        .py()
    }

    /// A rectangle of the sheet in front shared by several viewports as the
    /// arrangement `name` says (`viewport_layouts`), with a gap between
    /// them.
    fn viewport_frames(
        &self,
        corner: PyPoint,
        opposite: PyPoint,
        name: &str,
    ) -> PyResult<Vec<PlainFrame>> {
        let arrangement = arq_core::ViewportLayout::from_name(name)
            .ok_or_else(|| PyValueError::new_err(format!("no viewport layout {name:?}")))?;
        let whole = Bounds2::new(corner.0, opposite.0);
        self.read(|cad| cad.document().viewport_frames(whole, arrangement))?
            .map(|frames| frames.into_iter().map(plain_frame).collect())
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// The scales in use, from the largest: how each is said and how many
    /// times smaller than life it is, ``("1:50", 50.0)``.
    fn usual_scales(&self) -> PyResult<Vec<(String, f64)>> {
        self.read(|cad| {
            let usual = cad.document().usual_scales();
            usual.into_iter().map(|s| (s.name, s.reduction)).collect()
        })
    }

    /// The drawing's list of scales, configured by its unit: those it
    /// keeps, and the usual ones unless it was edited.
    fn scale_list(&self) -> PyResult<CadScaleList> {
        self.read(|cad| cad.document().scale_list().into())
    }

    /// The usual scales as this drawing has them: name, units of paper and
    /// units of the drawing.
    fn usual_scale_rows(&self) -> PyResult<Vec<(String, f64, f64)>> {
        self.read(|cad| {
            let usual = cad.document().usual_scale_rows();
            let row = |r: arq_core::ScaleRow| (r.name, r.paper, r.drawing);
            usual.into_iter().map(row).collect()
        })
    }

    /// The units of paper and of the drawing that make the scale a text
    /// says in this drawing: 1000 and 30 for `1:30` in meters; None when it
    /// says none.
    fn configure_scale(&self, text: &str) -> PyResult<Option<(f64, f64)>> {
        self.read(|cad| cad.document().configure_scale(text))
    }

    /// Leaves the list of scales as `rows` say, all of it: the scale each
    /// was, or None, its name, and its units of paper and of the drawing.
    /// Refused when a name is missing or twice, a number is not above zero,
    /// or one in use is changed or gone. One undo step.
    fn set_scale_list(&self, rows: Vec<(Option<u64>, String, f64, f64)>) -> PyResult<CadChangeSet> {
        let row = |(id, name, paper, drawing)| arq_core::ScaleRow {
            id,
            name,
            paper,
            drawing,
        };
        let rows: Vec<_> = rows.into_iter().map(row).collect();
        self.change(|cad| cad.set_scale_list(&rows))
    }

    /// At which scale its annotations are seen, in the model and in each
    /// viewport.
    #[getter]
    fn annotations(slf: Py<Self>) -> crate::annotation::CadAnnotations {
        crate::annotation::CadAnnotations::of(slf)
    }

    /// How a scale is said: `1:50`, `≈1:98.3`, `5:1`.
    fn scale_name(&self, reduction: f64) -> PyResult<String> {
        self.read(|cad| cad.document().scale_name(reduction))
    }

    /// The scale a text says, how many times smaller than life: 75 for
    /// `1:75` or `75`, 50 for `0.02`; None when it says none.
    fn parse_scale(&self, text: &str) -> PyResult<Option<f64>> {
        self.read(|cad| cad.document().parse_scale(text))
    }

    /// The largest scale in use at which `size` of the model fits in `room`
    /// of a layout's sheet; None when the drawing says no units.
    fn usual_scale_for(
        &self,
        size: (f64, f64),
        room: (f64, f64),
        layout: u64,
    ) -> PyResult<Option<f64>> {
        self.read(|cad| {
            let doc = cad.document();
            let page = doc.layouts().into_iter().find(|l| l.id == layout)?.page;
            doc.usual_scale_for(size, room, page.unit)
                .map(|s| s.reduction)
        })
    }

    /// How many millimeters a model unit is: as the user said
    /// (`set_scale_unit`), or as the drawing's units say; None when neither
    /// does.
    #[getter]
    fn model_unit(&self) -> PyResult<Option<f64>> {
        self.read(|cad| cad.document().model_unit())
    }

    /// What a model unit is, as INSUNITS numbers it: as the user said, or as
    /// the drawing's units say; 0 when neither does.
    #[getter]
    fn model_unit_code(&self) -> PyResult<i16> {
        self.read(|cad| cad.document().model_unit_code())
    }

    /// What the user said a model unit is, as INSUNITS numbers it, for all
    /// that measures paper or a real thing; None when nobody did.
    #[getter]
    fn scale_unit(&self) -> PyResult<Option<i16>> {
        self.read(|cad| cad.document().scale_unit())
    }

    /// The box around all that is drawn in the model, seen from above; None
    /// when nothing is.
    #[getter]
    fn model_bounds(&self) -> PyResult<Option<CadBounds2>> {
        self.read(|cad| cad.document().model_bounds().map(CadBounds2))
    }

    /// Keeps in the drawing what a model unit is, as INSUNITS numbers it: 1
    /// inches, 2 feet, 4 millimeters, 5 centimeters or 6 meters; None has
    /// INSUNITS say it. Scales, new sheets, hatches and patterns go by it,
    /// and a block inserted by INSUNITS still; `set_units` with other
    /// insertion units replaces it. One undo step.
    fn set_scale_unit(&self, unit: Option<i16>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_scale_unit(unit))
    }

    /// Makes `viewport` the current one. Not an edit.
    fn set_current_viewport(&self, viewport: u64) -> PyResult<()> {
        self.edit(|cad| cad.set_current_viewport(viewport))
    }

    /// The viewport layouts, in AutoCAD's order: ``"single"``,
    /// ``"two-vertical"`` and the rest.
    #[staticmethod]
    fn viewport_layouts() -> Vec<&'static str> {
        arq_core::ViewportLayout::ALL
            .iter()
            .map(|l| l.name())
            .collect()
    }

    /// The viewports of the layout named `layout` on model space's unit
    /// square, each ``(x0, y0, x1, y1)``, Y up, read left to right and top
    /// to bottom. Raises for a name not in :meth:`viewport_layouts`.
    #[staticmethod]
    fn viewport_layout_tiles(layout: &str) -> PyResult<Vec<(f64, f64, f64, f64)>> {
        let layout = arq_core::ViewportLayout::from_name(layout)
            .ok_or_else(|| PyValueError::new_err(format!("no viewport layout {layout:?}")))?;
        Ok(layout
            .tiles()
            .into_iter()
            .map(|[a, b, c, d]| (a, b, c, d))
            .collect())
    }

    /// Applies the layout named `layout` (see :meth:`viewport_layouts`) to
    /// model space, or within the viewport `within`, which it divides.
    /// Every new viewport takes the view, grid and snap of the one
    /// divided; the largest becomes current. Returns the viewports, as
    /// :attr:`viewports`. Not an edit.
    #[pyo3(signature = (layout, within = None))]
    fn apply_viewport_layout(&self, layout: &str, within: Option<u64>) -> PyResult<Vec<PyTile>> {
        let layout = arq_core::ViewportLayout::from_name(layout)
            .ok_or_else(|| PyValueError::new_err(format!("no viewport layout {layout:?}")))?;
        self.edit(|cad| cad.apply_viewport_layout(layout, within))
            .map(tiles)
    }

    /// The visual style the tiled viewport `viewport` keeps
    /// (``"2dwireframe"``, ``"wireframe"``...), saved with the drawing;
    /// `None` when there is no such viewport.
    fn visual_style_of(&self, viewport: u64) -> PyResult<Option<&'static str>> {
        self.read(|cad| cad.document().visual_style_of(viewport))
    }

    /// Keeps `style` as the tiled viewport `viewport`'s visual style,
    /// saved with the drawing. Not an edit; another style makes the
    /// drawing modified.
    fn set_visual_style_of(&self, viewport: u64, style: &str) -> PyResult<()> {
        self.edit(|cad| cad.set_visual_style_of(viewport, style))
    }

    /// Joins `other` to `dominant`, which keeps its view, grid and snap;
    /// they must share a whole side. Not an edit.
    fn join_viewports(&self, dominant: u64, other: u64) -> PyResult<()> {
        self.edit(|cad| cad.join_viewports(dominant, other))
    }

    /// The model's limits (LIMMIN, LIMMAX): lower left and upper right.
    #[getter]
    fn limits(&self) -> PyResult<((f64, f64), (f64, f64))> {
        self.read(|cad| cad.document().limits())
    }

    /// The layer new entities go to.
    #[getter]
    fn current_layer(&self) -> PyResult<CadLayerInfo> {
        Ok(CadLayerInfo(
            self.read(|cad| cad.document().current_layer())?,
        ))
    }

    // Operations (contract §4 and §6). Each is one transaction: one undo
    // step, or no change at all when it raises. Ids may be any sequence of
    // ints; repeats are edited once; an empty list changes nothing.

    /// Draws a line on the current layer; returns its id and what changed.
    fn add_line(&self, start: PyPoint, end: PyPoint) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_line(start.0, end.0))
    }

    /// Makes a box between two opposite corners `(x, y, z)`, its sides
    /// along the axes, on the current layer (BOX, ADR 0024 step 4a): a
    /// 3DSOLID whose ACIS is written by the core.
    fn add_box(
        &self,
        corner: (f64, f64, f64),
        opposite: (f64, f64, f64),
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let point = |(x, y, z): (f64, f64, f64)| arq_geometry::Point3::new(x, y, z);
        self.create(|cad| cad.add_box(point(corner)?, point(opposite)?))
    }

    /// Makes a cylinder standing on its base circle at `center` `(x, y,
    /// z)`, `height` along Z (negative: downward) (CYLINDER, ADR 0024 step
    /// 4b).
    fn add_cylinder(
        &self,
        center: (f64, f64, f64),
        radius: f64,
        height: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let (x, y, z) = center;
        self.create(|cad| cad.add_cylinder(arq_geometry::Point3::new(x, y, z)?, radius, height))
    }

    /// Makes a cone standing on its base circle at `center`, of radius
    /// `base`, its top of radius `top` (0: a point), `height` along Z
    /// (CONE, ADR 0024 step 4b).
    fn add_cone(
        &self,
        center: (f64, f64, f64),
        base: f64,
        top: f64,
        height: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let (x, y, z) = center;
        self.create(|cad| cad.add_cone(arq_geometry::Point3::new(x, y, z)?, base, top, height))
    }

    /// Extrudes the closed polylines and circles among `entity_ids`
    /// `height` along Z (negative: downward) into solids on their layers,
    /// erasing them (EXTRUDE, ADR 0024 step 4c): the solids made, the
    /// entities left as `(id, why)` (`"not_a_profile"`, `"open"`,
    /// `"tilted"`, `"crossing"`, `"flat"`), and what changed.
    fn extrude(&self, entity_ids: Vec<EntityId>, height: f64) -> PyResult<Extrusions> {
        let (out, changes) = self.edit(|cad| cad.extrude_entities(&entity_ids, height))?;
        let refused = out
            .refused
            .iter()
            .map(|(id, why)| {
                let code = match why {
                    arq_core::Unextruded::NotAProfile => "not_a_profile",
                    arq_core::Unextruded::Open => "open",
                    arq_core::Unextruded::Tilted => "tilted",
                    arq_core::Unextruded::Profile(arq_core::ProfileError::Crossing) => "crossing",
                    arq_core::Unextruded::Profile(_) => "flat",
                };
                (*id, code)
            })
            .collect();
        Ok((out.solids, refused, CadChangeSet(changes)))
    }

    /// Turns the closed polylines and circles among `entity_ids` `angle`
    /// radians about the axis from `axis_start` to `axis_end` (in plan;
    /// negative the other way) into solids on their layers, erasing them
    /// (REVOLVE, ADR 0024 step 4d): the solids made, the entities left as
    /// `(id, why)` (`"not_a_profile"`, `"open"`, `"tilted"`, `"crossing"`,
    /// `"flat"`, `"crosses_axis"`, `"self_crossing_torus"`), and what
    /// changed.
    fn revolve(
        &self,
        entity_ids: Vec<EntityId>,
        axis_start: PyPoint,
        axis_end: PyPoint,
        angle: f64,
    ) -> PyResult<Extrusions> {
        let (out, changes) =
            self.edit(|cad| cad.revolve_entities(&entity_ids, axis_start.0, axis_end.0, angle))?;
        let refused = out
            .refused
            .iter()
            .map(|(id, why)| {
                let code = match why {
                    arq_core::Unrevolved::NotAProfile => "not_a_profile",
                    arq_core::Unrevolved::Open => "open",
                    arq_core::Unrevolved::Tilted => "tilted",
                    arq_core::Unrevolved::Profile(arq_core::ProfileError::Crossing) => "crossing",
                    arq_core::Unrevolved::Profile(_) => "flat",
                    arq_core::Unrevolved::CrossesAxis => "crosses_axis",
                    arq_core::Unrevolved::SelfCrossingTorus => "self_crossing_torus",
                };
                (*id, code)
            })
            .collect();
        Ok((out.solids, refused, CadChangeSet(changes)))
    }

    /// Unites the 3D solids among `entity_ids` into the first of them,
    /// erasing the others (UNION, ADR 0032 D5); see [`combination`] for
    /// what it returns.
    fn union_solids(&self, entity_ids: Vec<EntityId>) -> PyResult<Combination> {
        let (out, changes) = self.edit(|cad| cad.union_solids(&entity_ids))?;
        Ok(combination(out, changes))
    }

    /// What the 3D solids among `entity_ids` share, in the first of them,
    /// the others erased (INTERSECT, ADR 0032 D5).
    fn intersect_solids(&self, entity_ids: Vec<EntityId>) -> PyResult<Combination> {
        let (out, changes) = self.edit(|cad| cad.intersect_solids(&entity_ids))?;
        Ok(combination(out, changes))
    }

    /// The 3D solids among `from_ids` united, less every 3D solid among
    /// `subtract_ids`, in the first of `from_ids`, the others erased
    /// (SUBTRACT, ADR 0032 D5).
    fn subtract_solids(
        &self,
        from_ids: Vec<EntityId>,
        subtract_ids: Vec<EntityId>,
    ) -> PyResult<Combination> {
        let (out, changes) = self.edit(|cad| cad.subtract_solids(&from_ids, &subtract_ids))?;
        Ok(combination(out, changes))
    }

    /// Makes a sphere around `center` `(x, y, z)` (SPHERE, ADR 0024 step
    /// 4b).
    fn add_sphere(
        &self,
        center: (f64, f64, f64),
        radius: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let (x, y, z) = center;
        self.create(|cad| cad.add_sphere(arq_geometry::Point3::new(x, y, z)?, radius))
    }

    /// Makes a torus around the Z axis through `center` `(x, y, z)`: a tube
    /// of radius `tube` swept round at `radius` (TORUS, ADR 0024 step 4b).
    fn add_torus(
        &self,
        center: (f64, f64, f64),
        radius: f64,
        tube: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let (x, y, z) = center;
        self.create(|cad| cad.add_torus(arq_geometry::Point3::new(x, y, z)?, radius, tube))
    }

    /// Makes a wedge in the box between two opposite corners `(x, y, z)`:
    /// its base at `first`'s height, upright at `first`'s X, sloping down
    /// toward `opposite`'s X, as tall as `opposite`'s height (WEDGE, ADR
    /// 0024 step 4b).
    fn add_wedge(
        &self,
        first: (f64, f64, f64),
        opposite: (f64, f64, f64),
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let point = |(x, y, z): (f64, f64, f64)| arq_geometry::Point3::new(x, y, z);
        self.create(|cad| cad.add_wedge(point(first)?, point(opposite)?))
    }

    /// Writes a single-line text, left-justified on the baseline at
    /// `anchor`, on the current layer with the current text style (TEXT,
    /// ADR 0022); `rotation` in radians.
    fn add_text(
        &self,
        content: &str,
        anchor: PyPoint,
        height: f64,
        rotation: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_text(content, anchor.0, height, rotation))
    }

    /// Draws a polyline on the current layer (PLINE): `vertices` as
    /// `(point, bulge)` pairs, the bulge of the segment leaving each vertex
    /// (0 straight, positive counterclockwise); `closed` joins the last
    /// vertex to the first. At `elevation`, with `thickness` and a constant
    /// `width` (RECTANG's options): finite, the width not negative.
    #[pyo3(signature = (vertices, closed = false, elevation = 0.0, thickness = 0.0, width = 0.0))]
    fn add_polyline(
        &self,
        vertices: Vec<(PyPoint, f64)>,
        closed: bool,
        elevation: f64,
        thickness: f64,
        width: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let vertices: Vec<_> = vertices.into_iter().map(|(p, b)| (p.0, b)).collect();
        let style = arq_core::PolylineStyle {
            elevation,
            thickness,
            width,
        };
        self.create(|cad| cad.add_polyline_with(&vertices, closed, style))
    }

    /// Makes block `name` from `entity_ids` with its base point at `base`,
    /// and puts a reference to it in their place (BLOCK, ADR 0023); returns
    /// the reference's id.
    fn create_block(
        &self,
        name: &str,
        base: PyPoint,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.create_block(name, base.0, &entity_ids))
    }

    /// Makes block `name` from `entity_ids` as the Block Definition dialog
    /// says (BLOCK, ADR 0023 D2a): `objects` is "retain", "convert" or
    /// "delete"; the description, units (INSUNITS code) and flags go to the
    /// block's record; with `redefine` an existing block's contents are
    /// replaced. Returns the reference placed by "convert", else None.
    #[pyo3(signature = (
        name, base, entity_ids, objects = "convert", description = "", units = 0,
        scale_uniformly = false, explodable = true, redefine = false
    ))]
    #[allow(clippy::too_many_arguments)]
    fn define_block(
        &self,
        name: &str,
        base: PyPoint,
        entity_ids: Vec<EntityId>,
        objects: &str,
        description: &str,
        units: i16,
        scale_uniformly: bool,
        explodable: bool,
        redefine: bool,
    ) -> PyResult<(Option<EntityId>, CadChangeSet)> {
        let objects = match objects {
            "retain" => BlockObjects::Retain,
            "convert" => BlockObjects::Convert,
            "delete" => BlockObjects::Delete,
            other => {
                return Err(PyValueError::new_err(format!(
                    "objects must be \"retain\", \"convert\" or \"delete\", not {other:?}"
                )));
            }
        };
        let definition = BlockDefinition {
            description: description.to_owned(),
            units,
            scale_uniformly,
            explodable,
        };
        self.edit(|cad| cad.define_block(name, base.0, &entity_ids, objects, &definition, redefine))
            .map(|(id, changes)| (id, CadChangeSet(changes)))
    }

    /// Renames block `name` to `new_name`, every reference following
    /// (RENAME): one undo step.
    fn rename_block(&self, name: &str, new_name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_block(name, new_name))
    }

    /// Places block `name` at `point`, scaled and turned (radians), on the
    /// current layer; its attributes take their default values (INSERT).
    #[pyo3(signature = (name, point, scale = 1.0, rotation = 0.0))]
    fn insert_block(
        &self,
        name: &str,
        point: PyPoint,
        scale: f64,
        rotation: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.insert_block(name, point.0, scale, rotation))
    }

    /// The drawing's units (ADR 0053); a value AutoCAD does not offer is
    /// read as the nearest one it does.
    #[getter]
    fn units(&self) -> PyResult<CadUnits> {
        Ok(CadUnits(self.read(|cad| cad.document().units())?))
    }

    /// Sets the drawing's units, as UNITS: an edit, one undo step named
    /// ``UNITS``. Units equal to the drawing's change nothing. Raises, and
    /// changes nothing, when a value is not one the drawing can keep: a
    /// precision above 8, an angle base not finite, an INSUNITS code out of
    /// 0 to 24, a unit mode other than 0 or 1.
    fn set_units(&self, units: CadUnits) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_units(units.0))
    }

    /// The drawing's insertion units, as DWG's INSUNITS code: a new
    /// block's units by default (ADR 0023 D2a).
    #[getter]
    fn insertion_units(&self) -> PyResult<i16> {
        self.read(|cad| cad.document().insertion_units())
    }

    /// How many decimals the drawing shows of a length (LUPREC, 0 to 8):
    /// the precision of what is written for other CAD applications.
    #[getter]
    fn linear_precision(&self) -> PyResult<u8> {
        self.read(|cad| cad.document().linear_precision())
    }

    /// Whether the drawing is plainly imperial (MEASUREMENT 0 and imperial
    /// INSUNITS): millimetre linetypes are then loaded in inches.
    #[getter]
    fn is_imperial(&self) -> PyResult<bool> {
        self.read(|cad| cad.document().is_imperial())
    }

    /// The blocks INSERT can place, sorted: not anonymous, layouts or
    /// external references.
    #[getter]
    fn block_names(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().block_names())
    }

    /// What the Blocks palette shows of block `name` (found ignoring
    /// case), or None unless INSERT can place it (ADR 0025 D1).
    fn block_info(&self, name: &str) -> PyResult<Option<CadBlockInfo>> {
        self.read(|cad| cad.document().block_info(name).map(CadBlockInfo))
    }

    /// How many references each block has anywhere in the drawing, a
    /// dynamic block's anonymous copies included; blocks without any are
    /// left out.
    #[getter]
    fn block_references(&self) -> PyResult<std::collections::HashMap<String, usize>> {
        self.read(|cad| cad.document().block_references())
    }

    /// Where block `name`'s references are (SELECTBLOCK, ADR 0025 step
    /// 8d): the ids of those in the current space that can be selected, in
    /// the order drawn, then how many are on off or frozen layers, inside
    /// other blocks, and in the other spaces.
    fn find_block_references(&self, name: &str) -> PyResult<(Vec<EntityId>, usize, usize, usize)> {
        let found = self
            .read(|cad| {
                cad.document()
                    .find_block_references(name)
                    .map_err(arq_core::CadError::from)
            })?
            .py()?;
        Ok((found.shown, found.hidden, found.nested, found.elsewhere))
    }

    /// How many times each block is placed in model space, for the budget
    /// (ADR 0028 D3): references inside other blocks count once for each
    /// placement of the block holding them, a dynamic block's anonymous
    /// copies count for it, layouts do not count. Blocks placed nowhere
    /// there are left out.
    #[getter]
    fn block_quantities(&self) -> PyResult<std::collections::HashMap<String, u64>> {
        self.read(|cad| cad.document().block_quantities())
    }

    /// As `block_quantities`, counting only references `entity_ids` and
    /// what they hold (ADR 0028 D5); other entities are ignored.
    fn block_quantities_of(
        &self,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<std::collections::HashMap<String, u64>> {
        self.read(|cad| {
            cad.document()
                .block_quantities_of(&entity_ids)
                .map_err(arq_core::CadError::from)
        })?
        .py()
    }

    /// The solids among `entity_ids`, and those inside the block references
    /// among them, measured together (MASSPROP, ADR 0024 step 3). Other
    /// Python threads keep running while they are measured.
    fn measure_solids(
        &self,
        py: Python<'_>,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<CadSolidMeasures> {
        let (store, id) = (Arc::clone(&self.store), self.id);
        py.detach(move || {
            store.read(id, |cad| {
                cad.document()
                    .measure_solids(&entity_ids)
                    .map_err(arq_core::CadError::from)
            })
        })
        .py()?
        .py()
        .map(CadSolidMeasures)
    }

    /// The blocks INSERT can place that nothing references, dynamic ones
    /// included (PURGE, ADR 0025 step 8e).
    #[getter]
    fn unused_blocks(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().unused_blocks())
    }

    /// Purges unused blocks `names`, and with `nested` the blocks they held
    /// that nothing else uses: one undo step. Returns the blocks purged.
    #[pyo3(signature = (names, nested = true))]
    fn purge_blocks(
        &self,
        names: Vec<String>,
        nested: bool,
    ) -> PyResult<(Vec<String>, CadChangeSet)> {
        self.edit(|cad| cad.purge_blocks(&names, nested))
            .map(|(purged, changes)| (purged, CadChangeSet(changes)))
    }

    /// Block `name`'s data for budgets (ADR 0027); None when it has none.
    /// Data the drawing holds and does not read is an error.
    fn block_data(&self, name: &str) -> PyResult<Option<CadBlockData>> {
        let data = self
            .read(|cad| cad.document().block_data(name).map_err(CadError::from))?
            .py()?;
        Ok(data.map(CadBlockData::from_core))
    }

    /// Every block's data that reads, by the block's name.
    #[getter]
    fn blocks_data(&self) -> PyResult<std::collections::HashMap<String, CadBlockData>> {
        let all = self.read(|cad| cad.document().blocks_data())?;
        Ok(all
            .into_iter()
            .map(|(name, data)| (name, CadBlockData::from_core(data)))
            .collect())
    }

    /// Sets block `name`'s data; empty data removes it (BLOCKDATA). The
    /// cost is decimal text, with at most its currency's decimals, in an
    /// active currency of the register. One undo step.
    fn set_block_data(&self, name: &str, data: CadBlockData) -> PyResult<CadChangeSet> {
        self.change(|cad| {
            let cost = match &data.cost {
                None => None,
                Some((amount, code)) => {
                    let decimals = cad
                        .document()
                        .currencies()?
                        .get(code)
                        .map(|c| c.decimals)
                        .ok_or_else(|| {
                            CadError::InvalidOperation(format!(
                                "{code} is not an active currency of the drawing"
                            ))
                        })?;
                    Some(Money::parse(amount, decimals, code)?)
                }
            };
            let data = BlockData {
                code: data.code.clone(),
                category: data.category.clone(),
                subcategory: data.subcategory.clone(),
                kind: data.kind.clone(),
                model: data.model.clone(),
                material: data.material.clone(),
                supplier: data.supplier.clone(),
                cost,
            };
            Ok(cad.set_block_data(name, &data)?.1)
        })
    }

    /// The drawing's lists of values, by name (ADR 0060 D6). One that does
    /// not read is left out, and kept in the file.
    #[getter]
    fn value_lists(&self) -> PyResult<Vec<CadValueList>> {
        let lists = self.read(|cad| cad.document().value_lists())?;
        Ok(lists.into_iter().map(CadValueList).collect())
    }

    /// Replaces the drawing's lists of values. `changes` are the values the
    /// blocks change with them: `(block, field, new value)`. A list keeps
    /// its id; one without gets its own. One undo step.
    #[pyo3(signature = (lists, changes = vec![]))]
    fn set_value_lists(
        &self,
        lists: Vec<CadValueList>,
        changes: Vec<(String, String, String)>,
    ) -> PyResult<CadChangeSet> {
        let lists: Vec<_> = lists.into_iter().map(|l| l.0).collect();
        let changes: Vec<_> = changes
            .into_iter()
            .map(|(block, field, to)| ValueChange { block, field, to })
            .collect();
        self.change(|cad| cad.set_value_lists(&lists, &changes))
    }

    /// The drawing's currency register and its principal currency's code;
    /// US dollars alone when the drawing has none (ADR 0027 D3).
    #[getter]
    fn currencies(&self) -> PyResult<(Vec<CadCurrency>, String)> {
        let register = self
            .read(|cad| cad.document().currencies().map_err(CadError::from))?
            .py()?;
        Ok((
            register.list.into_iter().map(CadCurrency).collect(),
            register.principal,
        ))
    }

    /// How many blocks' costs use each currency, by code.
    #[getter]
    fn currency_uses(&self) -> PyResult<std::collections::BTreeMap<String, usize>> {
        self.read(|cad| cad.document().currency_uses())
    }

    /// How the drawing writes amounts: its thousands separator (`","`,
    /// `"."` or `" "`) and its decimal one (`"."` or `","`).
    #[getter]
    fn number_format(&self) -> PyResult<(String, String)> {
        let register = self
            .read(|cad| cad.document().currencies().map_err(CadError::from))?
            .py()?;
        Ok((register.thousands.to_string(), register.decimal.to_string()))
    }

    /// Replaces the currency register (CURRENCIES): `principal` is the code
    /// of one of `currencies`, active. A currency a block's cost uses stays,
    /// active, with its decimals. `thousands` and `decimal` change how
    /// amounts are written; None keeps them. One undo step.
    #[pyo3(signature = (currencies, principal, thousands = None, decimal = None))]
    fn set_currencies(
        &self,
        currencies: Vec<CadCurrency>,
        principal: &str,
        thousands: Option<&str>,
        decimal: Option<&str>,
    ) -> PyResult<CadChangeSet> {
        let one = |text: Option<&str>| -> PyResult<Option<char>> {
            text.map(|t| {
                let mut chars = t.chars();
                match (chars.next(), chars.next()) {
                    (Some(c), None) => Ok(c),
                    _ => Err(PyValueError::new_err("a separator is one character")),
                }
            })
            .transpose()
        };
        let (thousands, decimal) = (one(thousands)?, one(decimal)?);
        let list: Vec<_> = currencies.into_iter().map(|c| c.0).collect();
        let principal = principal.to_owned();
        self.change(|cad| {
            let now = cad.document().currencies()?;
            let register = Currencies {
                list,
                principal,
                thousands: thousands.unwrap_or(now.thousands),
                decimal: decimal.unwrap_or(now.decimal),
            };
            cad.set_currencies(&register)
        })
    }

    /// Block `name`'s preview for the Blocks palette (ADR 0025 D3): a
    /// `size` × `size` RGBA image (premultiplied, rows top to bottom), its
    /// drawing fitted in on transparency, in its own colors as seen over
    /// `background`, or all in `ink`. None unless INSERT can place it.
    #[pyo3(signature = (name, size, background, ink=None))]
    fn block_preview<'py>(
        &self,
        py: Python<'py>,
        name: &str,
        size: u32,
        background: (u8, u8, u8),
        ink: Option<(u8, u8, u8)>,
    ) -> PyResult<Option<Bound<'py, pyo3::types::PyBytes>>> {
        if !(1..=1024).contains(&size) {
            return Err(pyo3::exceptions::PyValueError::new_err(
                "a preview is 1 to 1024 pixels wide",
            ));
        }
        let items = self.read(|cad| cad.document().block_drawing(name))?;
        Ok(items.map(|items| {
            let image = arq_render::preview(
                &items,
                size,
                [background.0, background.1, background.2],
                ink.map(|(r, g, b)| [r, g, b]),
            );
            pyo3::types::PyBytes::new(py, &image.pixels)
        }))
    }

    /// Whether block `name` is dynamic, so the block editor refuses it
    /// (ADR 0023 D3a).
    fn is_dynamic_block(&self, name: &str) -> PyResult<bool> {
        self.read(|cad| cad.document().is_dynamic_block(name))
    }

    /// Opens block `name` alone in a new document, the block editor, called
    /// `title` (BEDIT, ADR 0023 D3); it is never saved to a file.
    fn open_block_editor(&self, name: &str, title: &str) -> PyResult<CadDocument> {
        let id = self.store.open_block_editor(self.id, name, title).py()?;
        Ok(CadDocument {
            store: Arc::clone(&self.store),
            id,
        })
    }

    /// Makes what block editor `editor` holds the contents of block `name`:
    /// one undo step here; the editor is then unmodified.
    fn save_block(&self, name: &str, editor: &CadDocument) -> PyResult<CadChangeSet> {
        self.store
            .save_block(editor.id, self.id, name)
            .py()
            .map(CadChangeSet)
    }

    /// The blocks copying block `name` from `source` would bring whose
    /// names this drawing uses for other contents, `name` first if it is
    /// one: each needs a choice (ADR 0025 D6).
    fn block_clashes(&self, name: &str, source: &CadDocument) -> PyResult<Vec<String>> {
        self.store.block_clashes(source.id, self.id, name).py()
    }

    /// Copies block `name` from `source` with the blocks it nests and the
    /// layers, linetypes and text styles they use that this drawing lacks;
    /// returns its name here and the changes (ADR 0025 D6). Each clashing
    /// block is kept as this drawing has it (`keep`), redefined from
    /// `source` (`redefine`) or copied under a new name (`rename`, old to
    /// new); one left out is an error. One undo step, or part of a group.
    #[pyo3(signature = (name, source, keep = Vec::new(), redefine = Vec::new(), rename = std::collections::BTreeMap::new()))]
    fn copy_block(
        &self,
        name: &str,
        source: &CadDocument,
        keep: Vec<String>,
        redefine: Vec<String>,
        rename: std::collections::BTreeMap<String, String>,
    ) -> PyResult<(String, CadChangeSet)> {
        let mut choices = std::collections::BTreeMap::new();
        choices.extend(keep.into_iter().map(|n| (n, ClashChoice::UseDrawing)));
        choices.extend(redefine.into_iter().map(|n| (n, ClashChoice::Redefine)));
        choices.extend(
            rename
                .into_iter()
                .map(|(n, new)| (n, ClashChoice::Rename(new))),
        );
        self.store
            .copy_block(source.id, self.id, name, &choices)
            .py()
            .map(|(name, changes)| (name, CadChangeSet(changes)))
    }

    /// Writes a multiline text on the current layer with the current text
    /// style (MTEXT, ADR 0022 D6): `content` is plain text whose line breaks
    /// are paragraphs, wrapped to `width` (0: no wrapping), hanging from
    /// `anchor` as `justification` says; `rotation` in radians.
    #[pyo3(signature = (content, anchor, height, rotation, width, justification = "TopLeft"))]
    fn add_mtext(
        &self,
        content: &str,
        anchor: PyPoint,
        height: f64,
        rotation: f64,
        width: f64,
        justification: &str,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_mtext(content, anchor.0, height, rotation, width, justification))
    }

    /// Sets what is given of texts' content, height and rotation (radians),
    /// all or none (ADR 0022).
    #[pyo3(signature = (entity_ids, content = None, height = None, rotation = None))]
    fn set_text(
        &self,
        entity_ids: Vec<EntityId>,
        content: Option<String>,
        height: Option<f64>,
        rotation: Option<f64>,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_text(&entity_ids, content.as_deref(), height, rotation))
    }

    /// Makes a linear dimension (its line at `rotation`, radians) or, when
    /// `aligned`, an aligned one, between `first` and `second`, its line
    /// through `location` (DIMLINEAR, DIMALIGNED; ADR 0059), with the
    /// current dimension style on the current layer. `text` replaces the
    /// measurement (`<>` stands for it); `text_angle` turns the text
    /// (radians). Returns what it added: one dimension, or its parts with
    /// DIMASSOC 0. `snaps` are the object snaps the two points were picked
    /// with (`"END"`, `"MID"`, `"CEN"`, `"INT"`, `"APP"`, or None), and
    /// `picked` the object picked whole (`<select object>`): with DIMASSOC
    /// 2 the dimension is associative to the objects they name (ADR 0059
    /// D4).
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (first, second, location, aligned = false, rotation = 0.0, text = None, text_angle = None, snaps = (None, None), picked = None))]
    fn add_dimension(
        &self,
        first: PyPoint,
        second: PyPoint,
        location: PyPoint,
        aligned: bool,
        rotation: f64,
        text: Option<String>,
        text_angle: Option<f64>,
        snaps: (Option<String>, Option<String>),
        picked: Option<EntityId>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let spec = dimension_spec(first, second, location, aligned, rotation, text, text_angle);
        let anchor = |key: Option<String>| -> PyResult<Option<arq_core::DimensionAnchor>> {
            let Some(key) = key else { return Ok(None) };
            let [snap] = snap_kinds(&[key])?[..] else {
                return Ok(None);
            };
            Ok(Some(arq_core::DimensionAnchor {
                snap,
                entity: picked,
            }))
        };
        let anchors = [anchor(snaps.0)?, anchor(snaps.1)?];
        self.edit(|cad| cad.add_dimension_anchored(&spec, anchors))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// The text the dimension of [`add_dimension`]'s arguments would show,
    /// the measurement as the current style writes it; None when hidden.
    /// Changes nothing.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (first, second, location, aligned = false, rotation = 0.0, text = None, text_angle = None))]
    fn dimension_text(
        &self,
        first: PyPoint,
        second: PyPoint,
        location: PyPoint,
        aligned: bool,
        rotation: f64,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Option<String>> {
        let spec = dimension_spec(first, second, location, aligned, rotation, text, text_angle);
        self.read(|cad| cad.dimension_preview(&spec).map(|(_, text)| text))?
            .py()
    }

    /// Makes a radius or, when `diameter`, a diameter dimension of the arc
    /// or circle at `center` of `radius`, its text at `location`, its arrow
    /// where the line from the center toward it meets the circle
    /// (DIMRADIUS, DIMDIAMETER; ADR 0059 delivery 5b), with the current
    /// dimension style on the current layer. `text` and `text_angle` as
    /// [`add_dimension`]'s. With DIMASSOC 2 it is associative to `of`,
    /// the arc or circle measured. Returns what it added: one dimension,
    /// or its parts with DIMASSOC 0.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (center, radius, location, diameter = false, text = None, text_angle = None, of = None))]
    fn add_radial_dimension(
        &self,
        center: PyPoint,
        radius: f64,
        location: PyPoint,
        diameter: bool,
        text: Option<String>,
        text_angle: Option<f64>,
        of: Option<EntityId>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let spec = radial_spec(center, radius, location, diameter, text, text_angle);
        self.edit(|cad| cad.add_radial_dimension(&spec, of))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// The text the dimension of [`add_radial_dimension`]'s arguments
    /// would show; None when hidden. Changes nothing.
    #[pyo3(signature = (center, radius, location, diameter = false, text = None, text_angle = None))]
    fn radial_dimension_text(
        &self,
        center: PyPoint,
        radius: f64,
        location: PyPoint,
        diameter: bool,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Option<String>> {
        let spec = radial_spec(center, radius, location, diameter, text, text_angle);
        self.read(|cad| cad.radial_dimension_preview(&spec).map(|(_, text)| text))?
            .py()
    }

    /// Makes an angular dimension (DIMANGULAR; ADR 0059 delivery 6b) with
    /// the current dimension style on the current layer: when `lines`, the
    /// angle between the line through `points[0]` and `points[1]` and the
    /// one through `points[2]` and `points[3]`; otherwise the angle at
    /// `points[0]` from `points[1]` to `points[2]`. Its arc goes through
    /// `location` over the sector that holds it; with `quadrant`, over the
    /// sector that holds that point, its text at `location` when outside.
    /// `text` and `text_angle` as [`add_dimension`]'s. With DIMASSOC 2 it
    /// is associative by `anchors`, one for each point, in its order: the
    /// snap key it was picked with and the object picked, or None. Returns
    /// what it added: one dimension, or its parts with DIMASSOC 0.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (points, location, lines = false, quadrant = None, text = None, text_angle = None, anchors = None))]
    fn add_angular_dimension(
        &self,
        points: Vec<PyPoint>,
        location: PyPoint,
        lines: bool,
        quadrant: Option<PyPoint>,
        text: Option<String>,
        text_angle: Option<f64>,
        anchors: Option<Vec<Option<PickedAnchor>>>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let spec = angular_spec(&points, location, lines, quadrant, text, text_angle)?;
        let given = anchors.unwrap_or_default();
        if given.len() > points.len() {
            return Err(PyValueError::new_err("one anchor at most for each point"));
        }
        let mut by_point: [Option<arq_core::DimensionAnchor>; 4] = [None; 4];
        for (slot, anchor) in by_point.iter_mut().zip(given) {
            let Some((key, entity)) = anchor else {
                continue;
            };
            if let [snap] = snap_kinds(&[key])?[..] {
                *slot = Some(arq_core::DimensionAnchor { snap, entity });
            }
        }
        // AutoCAD's slots: by three points, the first and second, then the
        // vertex.
        let slots = if lines {
            by_point
        } else {
            [by_point[1], by_point[2], by_point[0], None]
        };
        self.edit(|cad| cad.add_angular_dimension(&spec, slots))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// The text the dimension of [`add_angular_dimension`]'s arguments
    /// would show; None when hidden. Changes nothing.
    #[pyo3(signature = (points, location, lines = false, quadrant = None, text = None, text_angle = None))]
    fn angular_dimension_text(
        &self,
        points: Vec<PyPoint>,
        location: PyPoint,
        lines: bool,
        quadrant: Option<PyPoint>,
        text: Option<String>,
        text_angle: Option<f64>,
    ) -> PyResult<Option<String>> {
        let spec = angular_spec(&points, location, lines, quadrant, text, text_angle)?;
        self.read(|cad| cad.angular_dimension_preview(&spec).map(|(_, text)| text))?
            .py()
    }

    /// Makes a baseline or, when `continued`, a continued dimension
    /// (DIMBASELINE, DIMCONTINUE; ADR 0059 delivery 7) from linear,
    /// aligned or angular dimension `base`: from its first point
    /// (`from_point` 0) or its second (1) to `point`, on the base's line
    /// or arc when continued, DIMDLI further out for a baseline, with the
    /// current dimension style on the current layer; from an angular one,
    /// an angle by three points at its vertex. With DIMASSOC 2 the shared
    /// point follows what the base's follows there, an angle's vertex the
    /// base's, and `point` the object snap `snap` (its key) finds on
    /// `picked` or through it. Returns what it added.
    #[pyo3(signature = (base, point, continued = false, from_point = 0, snap = None, picked = None))]
    fn add_chained_dimension(
        &self,
        base: EntityId,
        point: PyPoint,
        continued: bool,
        from_point: usize,
        snap: Option<String>,
        picked: Option<EntityId>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        let spec = chained_spec(base, point, continued, from_point);
        let anchor = match snap {
            Some(key) => match snap_kinds(&[key])?[..] {
                [snap] => Some(arq_core::DimensionAnchor {
                    snap,
                    entity: picked,
                }),
                _ => None,
            },
            None => None,
        };
        self.edit(|cad| cad.add_chained_dimension(&spec, anchor))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// The text the dimension of [`add_chained_dimension`]'s arguments
    /// would show; None when hidden. Changes nothing.
    #[pyo3(signature = (base, point, continued = false, from_point = 0))]
    fn chained_dimension_text(
        &self,
        base: EntityId,
        point: PyPoint,
        continued: bool,
        from_point: usize,
    ) -> PyResult<Option<String>> {
        let spec = chained_spec(base, point, continued, from_point);
        self.read(|cad| cad.chained_dimension_preview(&spec).map(|(_, text)| text))?
            .py()
    }

    /// Which of dimension `base`'s points DIMBASELINE or DIMCONTINUE goes
    /// on from when the user picks it at `point`: 0 its first, 1 its
    /// second, the one whose extension line (an angle's side) passes
    /// nearer. Changes nothing.
    fn chained_dimension_from(&self, base: EntityId, point: PyPoint) -> PyResult<usize> {
        self.read(|cad| cad.document().chained_dimension_from(base, point.0))?
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// Marks the center of arc or circle `entity_id` (DIMCENTER) with the
    /// current dimension style's DIMCEN: the lines it drew, none for 0.
    fn add_center_mark(&self, entity_id: EntityId) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.add_center_mark(entity_id))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Draws a circle on the current layer.
    fn add_circle(&self, center: PyPoint, radius: f64) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_circle(center.0, radius))
    }

    /// Draws `ellipse` on the current layer (ELLIPSE, ADR 0040).
    fn add_ellipse(&self, ellipse: CadEllipse) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_ellipse(ellipse.0))
    }

    /// Draws `spline` on the current layer (SPLINE, ADR 0042): through its
    /// fit points, keeping them, or by its control vertices.
    fn add_spline(&self, spline: CadSpline) -> PyResult<(EntityId, CadChangeSet)> {
        match &spline.fit {
            Some(fit) => self.create(|cad| cad.add_fit_spline(fit)),
            None => self.create(|cad| cad.add_spline(&spline.spline)),
        }
    }

    /// Draws an arc on the current layer, counterclockwise from
    /// `start_angle` to `end_angle` (radians).
    fn add_arc(
        &self,
        center: PyPoint,
        radius: f64,
        start_angle: f64,
        end_angle: f64,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.add_arc(center.0, radius, start_angle, end_angle))
    }

    /// Draws a `CadLine`, `CadCircle` or `CadArc` on the current layer.
    fn add_geometry(&self, geometry: &Bound<'_, PyAny>) -> PyResult<(EntityId, CadChangeSet)> {
        let g = geometry_arg(geometry)?;
        self.create(|cad| cad.add_geometry(g))
    }

    /// Gives a line, circle or arc new geometry of the same kind, keeping
    /// its id, layer, color and elevation (a grip stretch, a property edit).
    fn set_entity_geometry(
        &self,
        entity_id: EntityId,
        geometry: &Bound<'_, PyAny>,
    ) -> PyResult<CadChangeSet> {
        let g = geometry_arg(geometry)?;
        self.change(|cad| cad.set_entity_geometry(entity_id, g))
    }

    /// Stretches line endpoints and polyline vertices in crossing windows;
    /// entities without a crossing window move whole. One undo step.
    #[pyo3(signature = (entity_ids, offset, crossing, polygons = Vec::new()))]
    fn stretch_entities(
        &self,
        entity_ids: Vec<EntityId>,
        offset: PyVector,
        crossing: Vec<(EntityId, CadBounds2)>,
        polygons: Vec<(EntityId, Vec<PyPoint>)>,
    ) -> PyResult<CadChangeSet> {
        let areas: Vec<_> = crossing
            .into_iter()
            .map(|(id, area)| (id, area.0))
            .collect();
        // One validation per distinct polygon, shared by its entities.
        let polygons = selection_polygons(
            polygons
                .into_iter()
                .map(|(id, points)| (id, points.into_iter().map(|p| p.0).collect())),
            Tolerance::DEFAULT,
        )
        .map_err(CadError::from)
        .py()?;
        self.change(|cad| {
            cad.stretch_entities_with_polygons(&entity_ids, offset.0, &areas, &polygons)
        })
    }

    /// Moves one lightweight-polyline vertex to a plan point.
    /// Puts point `index` of spline `entity_id` at `point`: a fit point,
    /// the spline fitted again, or a vertex of its own (ADR 0043 D4).
    fn set_spline_point(
        &self,
        entity_id: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_spline_point(entity_id, index, point.0))
    }

    /// Drags grip `index` of dimension `entity_id` to `point`: an
    /// extension line's origin (0, 1), the dimension line through one of
    /// its ends (2, 3), or its text (4), as DIMTMOVE says; its block made
    /// again (ADR 0059 D5). A shape that measures nothing is an
    /// `InvalidGeometryError`.
    fn set_dimension_grip(
        &self,
        entity_id: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_dimension_grip(entity_id, index, point.0))
    }

    /// Refuses, as `set_dimension_grip` would, grip `index` of dimension
    /// `entity_id` at `point`, changing nothing: checked before an edit
    /// within a group, which a refusal would undo.
    fn check_dimension_grip(
        &self,
        entity_id: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<()> {
        self.read(|cad| cad.dimension_grip_preview(entity_id, index, point.0))?
            .py()?;
        Ok(())
    }

    /// Spline `entity_id` with its point `index` at `point`, as its grip
    /// leaves it, changing nothing; refused where no spline would be.
    fn spline_with_point(
        &self,
        entity_id: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<CadSpline> {
        let (spline, fit, _) = self
            .read(|cad| cad.document().spline_with_point(entity_id, index, point.0))?
            .map_err(arq_core::CadError::from)
            .py()?;
        Ok(CadSpline { spline, fit })
    }

    /// Dimension `entity_id`'s properties (ADR 0059 D5); None for anything
    /// but a dimension.
    fn dimension(&self, entity_id: EntityId) -> PyResult<Option<CadDimension>> {
        self.read(|cad| {
            cad.document()
                .dimension_properties(entity_id)
                .map(CadDimension)
        })
    }

    /// The names of the drawing's dimension styles, by name, ignoring
    /// case; their sub-styles (`Parent$n`) are not listed.
    fn dimension_styles(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().dimension_styles())
    }

    /// The patterns of the drawing's hatches (ADR 0070 D1), at scale 1 and
    /// angle 0, each with how many hatches have it.
    fn hatch_patterns(&self) -> PyResult<Vec<(PyPattern, usize)>> {
        self.read(|cad| {
            cad.document()
                .hatch_patterns()
                .into_iter()
                .map(|p| (pattern_to_py(p.definition), p.uses))
                .collect()
        })
    }

    /// The objects a pattern can be made of (ADR 0070 D2) as chords, a whole
    /// circle in `pieces`; a point has both ends on itself. With each,
    /// whether it is a piece of a curve. Those of another kind are left out.
    #[allow(clippy::needless_pass_by_value)]
    fn chords(
        &self,
        entity_ids: Vec<EntityId>,
        pieces: usize,
    ) -> PyResult<Vec<(EntityId, Vec<PyChord>)>> {
        self.read(|cad| {
            entity_ids
                .iter()
                .filter_map(|&id| {
                    let chords = cad.document().chords(id, pieces).ok()?;
                    let segments = chords
                        .iter()
                        .map(|c| ((c.start.x(), c.start.y()), (c.end.x(), c.end.y()), c.curved))
                        .collect();
                    Some((id, segments))
                })
                .collect()
        })
    }

    /// How many millimetres a unit of the drawing is (`model_unit`); when
    /// nobody says it, 1 in a metric drawing and 25.4 in another.
    fn millimetres_per_unit(&self) -> PyResult<f64> {
        self.read(|cad| cad.document().millimetres_per_unit())
    }

    /// Whether the drawing takes metric patterns and linetypes (MEASUREMENT).
    fn is_metric(&self) -> PyResult<bool> {
        self.read(|cad| cad.document().is_metric())
    }

    /// Each dimension style as the Dimension Style Manager lists it (ADR
    /// 0059 delivery 8): its name, how many dimensions, leaders and
    /// tolerances name it, and whether it comes from an external reference.
    fn dimension_style_summaries(&self) -> PyResult<Vec<(String, usize, bool)>> {
        self.read(|cad| {
            cad.document()
                .dimension_style_summaries()
                .into_iter()
                .map(|s| (s.name, s.uses, s.external))
                .collect()
        })
    }

    /// The current dimension style (DIMSTYLE): new dimensions take it.
    fn current_dimension_style(&self) -> PyResult<String> {
        self.read(|cad| cad.document().current_dimension_style())
    }

    /// Makes dimension style `name`, a copy of `like`'s variables or of
    /// Standard's, with `settings`' values when given (the New dialog's OK
    /// after its tabs); one undo step named DIMSTYLE, as are the three
    /// below.
    #[pyo3(signature = (name, like = None, settings = None))]
    fn create_dimension_style(
        &self,
        name: &str,
        like: Option<&str>,
        settings: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<CadChangeSet> {
        let Some(changes) = settings else {
            return self.change(|cad| cad.create_dimension_style(name, like));
        };
        let settings = self.settings_with(like.unwrap_or("Standard"), changes)?;
        self.change(|cad| cad.create_dimension_style_with(name, like, &settings))
    }

    /// Renames a dimension style, and the dimensions, leaders and
    /// tolerances that name it with it.
    fn rename_dimension_style(&self, old: &str, new: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_dimension_style(old, new))
    }

    /// Deletes a dimension style: not Standard, the current one or one in
    /// use.
    fn delete_dimension_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_dimension_style(name))
    }

    /// Makes a dimension style current, its variables copied into the
    /// drawing's header as AutoCAD keeps them.
    fn set_current_dimension_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_dimension_style(name))
    }

    /// Dimension style `name`'s settings, as the Modify dialog edits them
    /// (ADR 0059 delivery 8b): a dict by AutoCAD's variable names, colors
    /// as `CadColor`, linetypes, arrows and the text style by name,
    /// DIMDSEP as a one-character string.
    fn dimension_style_settings<'py>(
        &self,
        py: Python<'py>,
        name: &str,
    ) -> PyResult<Bound<'py, PyDict>> {
        let settings = self
            .read(|cad| cad.document().dimension_style_settings(name))?
            .py()?;
        crate::dimension_styles::to_dict(py, &settings)
    }

    /// Sets dimension style `name`'s variables given in `settings` (any of
    /// `dimension_style_settings`' keys; the others kept), the Modify
    /// dialog's OK: the header too when it is current, and every dimension
    /// that names it made again; one undo step named DIMSTYLE.
    fn set_dimension_style(
        &self,
        name: &str,
        settings: &Bound<'_, PyDict>,
    ) -> PyResult<CadChangeSet> {
        let settings = self.settings_with(name, settings)?;
        self.change(|cad| cad.set_dimension_style(name, &settings))
    }

    /// What dimension style `name` draws on the manager's sample, in a
    /// `width` × `height` pixel picture, y downwards: drawn by the
    /// generator, as the drawing's dimensions are, with `settings`' values
    /// when given (the Modify dialog's, not set yet). Its lines, each
    /// "object", "line", "arrow", "extension" or "text" (whose color and
    /// lineweight it takes), its linetype's name, whether it is a filled area, and
    /// its points; and its texts, for who draws them in their own font:
    /// what each says, its middle, its capitals' height and its angle in
    /// radians, counterclockwise. The picture is fitted to the style as
    /// set, so a value changed shows at its size. Changes nothing.
    #[pyo3(signature = (name, width, height, settings = None))]
    fn dimension_style_preview(
        &self,
        name: &str,
        width: u32,
        height: u32,
        settings: Option<&Bound<'_, PyDict>>,
    ) -> PyResult<(Vec<SampleLine>, Vec<SampleText>)> {
        let changed = match settings {
            Some(changes) => Some(self.settings_with(name, changes)?),
            None => None,
        };
        let (set, sample) = self
            .read(|cad| {
                let document = cad.document();
                let set = document.dimension_style_sample(name, None)?;
                let sample = match &changed {
                    Some(settings) => document.dimension_style_sample(name, Some(settings))?,
                    None => set.clone(),
                };
                arq_core::CadResult::Ok((set, sample))
            })?
            .py()?;
        let mut camera = arq_render::Camera::new(width, height);
        let boxes = [set.bounds(), sample.bounds()];
        if let Some(bounds) = boxes.into_iter().flatten().reduce(|a, b| a.union(b)) {
            camera.fit(bounds);
        }
        let mut lines = Vec::new();
        for piece in &sample.pieces {
            let part = match piece.part {
                arq_core::SamplePart::Object => "object",
                arq_core::SamplePart::Line => "line",
                arq_core::SamplePart::Arrow => "arrow",
                arq_core::SamplePart::Extension => "extension",
                arq_core::SamplePart::Text => "text",
            };
            let mut add = |filled, points| {
                lines.push((part, piece.linetype.clone(), filled, points));
            };
            if let arq_core::Shape::Triangle(corners) = &piece.shape {
                let corners = corners.map(|p| camera.to_screen(p.x(), p.y()));
                add(true, corners.to_vec());
            } else {
                for points in
                    arq_render::shapes_outline(std::slice::from_ref(&piece.shape), &camera)
                {
                    add(false, points);
                }
            }
        }
        let texts = sample.texts.into_iter().map(|t| {
            let middle = camera.to_screen(t.middle.0, t.middle.1);
            (t.text, middle, t.height * camera.scale(), t.angle)
        });
        Ok((lines, texts.collect()))
    }

    /// Changes property `name` of the dimensions `entity_ids` to `value`,
    /// one PROPERTIES step, their blocks made again (ADR 0059 D5): "style"
    /// (a style's name), "text" (a string, or None for the measurement),
    /// "scale", "text_height", "arrow_size" (numbers), "decimals",
    /// "text_above", "text_movement" (integers), "arrow1", "arrow2" (""
    /// closed filled, "_CLOSED", "_OPEN", "_ARCHTICK", "_OBLIQUE", "_DOT",
    /// "_NONE") and "extension_line1", "extension_line2" (shown or not).
    fn set_dimension_property(
        &self,
        entity_ids: Vec<EntityId>,
        name: &str,
        value: &Bound<'_, PyAny>,
    ) -> PyResult<CadChangeSet> {
        use arq_core::DimensionProperty as P;
        let property = match name {
            "style" => P::Style(value.extract()?),
            "text" => P::Text(value.extract()?),
            "scale" => P::Scale(value.extract()?),
            "text_height" => P::TextHeight(value.extract()?),
            "arrow_size" => P::ArrowSize(value.extract()?),
            "decimals" => P::Decimals(value.extract()?),
            "text_above" => P::TextAbove(value.extract()?),
            "text_movement" => P::TextMovement(value.extract()?),
            "arrow1" => P::Arrow(0, value.extract()?),
            "arrow2" => P::Arrow(1, value.extract()?),
            "extension_line1" => P::ExtensionLine(0, value.extract()?),
            "extension_line2" => P::ExtensionLine(1, value.extract()?),
            "center_mark" => P::CenterMark(value.extract()?),
            "line_inside" => P::LineInside(value.extract()?),
            "angle_format" => P::AngleFormat(value.extract()?),
            "angle_decimals" => P::AngleDecimals(value.extract()?),
            other => {
                return Err(PyValueError::new_err(format!(
                    "unknown dimension property: {other}"
                )));
            }
        };
        self.change(|cad| cad.set_dimension_property(&entity_ids, &property))
    }

    /// Spline `entity_id` lying in the plan, with the fit it keeps when made
    /// through fit points; None for anything else.
    fn spline(&self, entity_id: EntityId) -> PyResult<Option<CadSpline>> {
        self.read(|cad| {
            let doc = cad.document();
            let plan = doc.entity(entity_id)?.plan()?;
            let Geometry2::Spline(s) = plan.geometry() else {
                return None;
            };
            Some(CadSpline {
                spline: std::sync::Arc::unwrap_or_clone(s),
                fit: doc.spline_fit(entity_id),
            })
        })
    }

    fn set_polyline_vertex(
        &self,
        entity_id: EntityId,
        vertex_index: usize,
        point: PyPoint,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_polyline_vertex(entity_id, vertex_index, point.0))
    }

    /// Explodes block references into transformed block contents.
    fn explode_entities(
        &self,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.explode_entities(&entity_ids))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Erases entities of any type (ERASE).
    fn delete_entities(&self, entity_ids: Vec<EntityId>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_entities(&entity_ids))
    }

    /// FILLET: two lines, or a line and an arc, met by an arc of `radius`
    /// tangent to both, each kept on the side it was picked (`first_at`,
    /// `second_at`) and, when `trim`, trimmed or extended to it; radius 0
    /// makes a sharp corner. Returns the arc's id (None for a sharp corner)
    /// and what changed.
    #[pyo3(signature = (first, first_at, second, second_at, radius, trim = true))]
    fn fillet_entities(
        &self,
        first: EntityId,
        first_at: PyPoint,
        second: EntityId,
        second_at: PyPoint,
        radius: f64,
        trim: bool,
    ) -> PyResult<(Option<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.fillet_entities(first, first_at.0, second, second_at.0, radius, trim))
            .map(|(id, changes)| (id, CadChangeSet(changes)))
    }

    /// FILLET's Polyline option: every corner of lightweight polyline
    /// `entity_id` between two straight segments rounded by `radius`, or,
    /// with `picks` (two points on two segments next to each other), the
    /// corner they share. Returns the corners filleted, those too short, and
    /// what changed.
    #[pyo3(signature = (entity_id, radius, picks = None))]
    fn fillet_polyline(
        &self,
        entity_id: EntityId,
        radius: f64,
        picks: Option<(PyPoint, PyPoint)>,
    ) -> PyResult<(usize, usize, CadChangeSet)> {
        let at = picks.map(|(a, b)| (a.0, b.0));
        self.edit(|cad| {
            cad.cut_polyline_corners(entity_id, arq_geometry::CornerCut::Fillet(radius), at)
        })
        .map(|((done, short), changes)| (done, short, CadChangeSet(changes)))
    }

    /// CHAMFER's Polyline option: the corners cut `first` back along the
    /// segment coming in and `second` along the one going out, or, with
    /// `by_angle`, `first` back and leaving at `second` radians; `picks` as
    /// in `fillet_polyline`.
    #[pyo3(signature = (entity_id, first, second, picks = None, by_angle = false))]
    fn chamfer_polyline(
        &self,
        entity_id: EntityId,
        first: f64,
        second: f64,
        picks: Option<(PyPoint, PyPoint)>,
        by_angle: bool,
    ) -> PyResult<(usize, usize, CadChangeSet)> {
        let at = picks.map(|(a, b)| (a.0, b.0));
        let cut = if by_angle {
            arq_geometry::CornerCut::ChamferAngle(first, second)
        } else {
            arq_geometry::CornerCut::Chamfer(first, second)
        };
        self.edit(|cad| cad.cut_polyline_corners(entity_id, cut, at))
            .map(|((done, short), changes)| (done, short, CadChangeSet(changes)))
    }

    /// CHAMFER: two lines cut across `first_distance` along the first and
    /// `second_distance` along the second from where they meet, kept and
    /// trimmed as in `fillet_entities`; distances 0 make a sharp corner.
    #[pyo3(signature = (
        first, first_at, second, second_at, first_distance, second_distance, trim = true
    ))]
    #[allow(clippy::too_many_arguments)]
    fn chamfer_entities(
        &self,
        first: EntityId,
        first_at: PyPoint,
        second: EntityId,
        second_at: PyPoint,
        first_distance: f64,
        second_distance: f64,
        trim: bool,
    ) -> PyResult<(Option<EntityId>, CadChangeSet)> {
        self.edit(|cad| {
            cad.chamfer_entities(
                first,
                first_at.0,
                second,
                second_at.0,
                first_distance,
                second_distance,
                trim,
            )
        })
        .map(|(id, changes)| (id, CadChangeSet(changes)))
    }

    /// Trims line, arc or circle `entity_id` at the edges nearest `at`
    /// (TRIM): `edges` the cutting edges (Standard), or None for every other
    /// entity drawn (Quick). With no edge round that part, `erase_uncut`
    /// erases the whole object (Quick), else it is an `InvalidGeometryError`.
    /// Returns the entities left of it (none when erased; two when cut in
    /// the middle; a circle's arc) and what changed.
    #[pyo3(signature = (entity_id, at, edges = None, erase_uncut = false))]
    fn trim_entity(
        &self,
        entity_id: EntityId,
        at: PyPoint,
        edges: Option<Vec<EntityId>>,
        erase_uncut: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.trim_entity(entity_id, at.0, edges.as_deref(), erase_uncut))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// BREAK: projected gap on a line, arc, circle or open lightweight polyline.
    fn break_entity(
        &self,
        entity_id: EntityId,
        first: PyPoint,
        second: PyPoint,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.break_entity(entity_id, first.0, second.0))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// JOIN: with `source`, a line or an arc, joins to it the lines of
    /// `entity_ids` collinear with it, or the arcs on its circle, gaps
    /// filled, arcs counterclockwise from it (a full turn, its circle);
    /// without, groups `entity_ids` and joins each group from its first.
    /// Returns the curves joined into, how many were joined to them and
    /// erased, how many could not join and were left, and what changed.
    /// Nothing joined changes nothing. A source that cannot join raises.
    #[pyo3(signature = (source, entity_ids))]
    fn join_entities(
        &self,
        source: Option<EntityId>,
        entity_ids: Vec<EntityId>,
    ) -> PyResult<(Vec<EntityId>, usize, usize, CadChangeSet)> {
        self.edit(|cad| cad.join_entities(source, &entity_ids))
            .map(|(joined, changes)| {
                (
                    joined.results,
                    joined.joined,
                    joined.discarded,
                    CadChangeSet(changes),
                )
            })
    }

    /// MATCHPROP: gives `targets` the properties of `source` named in
    /// `settings` (any of "color", "layer", "linetype", "ltscale",
    /// "lineweight", "transparency", "thickness", "text", "polyline"), in one undo
    /// step. Returns how many targets changed, how many were on a locked
    /// layer and left, and what changed. An unknown name raises.
    fn match_properties(
        &self,
        source: EntityId,
        targets: Vec<EntityId>,
        settings: Vec<String>,
    ) -> PyResult<(usize, usize, CadChangeSet)> {
        let mut chosen = MatchSettings::NONE;
        for name in &settings {
            let flag = match name.as_str() {
                "color" => &mut chosen.color,
                "layer" => &mut chosen.layer,
                "linetype" => &mut chosen.linetype,
                "ltscale" => &mut chosen.linetype_scale,
                "lineweight" => &mut chosen.lineweight,
                "transparency" => &mut chosen.transparency,
                "thickness" => &mut chosen.thickness,
                "polyline" => &mut chosen.polyline,
                "text" => &mut chosen.text,
                "plotstyle" => &mut chosen.plot_style,
                "material" => &mut chosen.material,
                "shadow" => &mut chosen.shadow,
                "hatch" => &mut chosen.hatch,
                "table" => &mut chosen.table,
                "multileader" => &mut chosen.multileader,
                "dimension" => &mut chosen.dimension,
                other => {
                    return Err(PyValueError::new_err(format!(
                        "unknown MATCHPROP setting: {other}"
                    )));
                }
            };
            *flag = true;
        }
        self.edit(|cad| cad.match_properties(source, &targets, chosen))
            .map(|(m, changes)| (m.changed, m.locked, CadChangeSet(changes)))
    }

    /// JOIN's Close: arc `entity_id` becomes its full circle, every
    /// property kept. Returns the circle's id and what changed.
    fn close_arc(&self, entity_id: EntityId) -> PyResult<(EntityId, CadChangeSet)> {
        self.edit(|cad| cad.close_arc(entity_id))
            .map(|(id, changes)| (id, CadChangeSet(changes)))
    }

    /// Extends line or arc `entity_id` at the end nearer `at` to the nearest
    /// of `edges` (Standard), or of every other entity drawn (None, Quick),
    /// it reaches (EXTEND); an `InvalidGeometryError` when none.
    #[pyo3(signature = (entity_id, at, edges = None))]
    fn extend_entity(
        &self,
        entity_id: EntityId,
        at: PyPoint,
        edges: Option<Vec<EntityId>>,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.extend_entity(entity_id, at.0, edges.as_deref()))
    }

    /// Adds a copy of lightweight polyline `entity_id` offset `distance`
    /// toward `toward`, or through `toward` when `distance` is None
    /// (OFFSET): its corners joined as AutoCAD's, every property kept.
    /// Returns the copy's id and what changed.
    fn offset_polyline(
        &self,
        entity_id: EntityId,
        distance: Option<f64>,
        toward: PyPoint,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.offset_polyline(entity_id, distance, toward.0))
    }

    /// Adds the offset of ellipse or spline `entity_id`, `distance` toward
    /// `toward`, or through `toward` when `distance` is None (OFFSET): a
    /// spline by its vertices within a millionth of the curve's size of the
    /// exact offset, every common property kept. Returns its id and what
    /// changed.
    fn offset_curve(
        &self,
        entity_id: EntityId,
        distance: Option<f64>,
        toward: PyPoint,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        self.create(|cad| cad.offset_curve(entity_id, distance, toward.0))
    }

    /// Copies entities, the copies moved by `offset` (COPY); returns the
    /// copies' ids, in order without repeats, and what changed. Lines,
    /// circles, arcs, blocks and polylines can be copied.
    fn copy_entities(
        &self,
        entity_ids: Vec<EntityId>,
        offset: PyVector,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.copy_entities(&entity_ids, offset.0))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Independent rectangular copies; angle is in radians. One undo step.
    #[allow(clippy::too_many_arguments)]
    fn rectangular_array(
        &self,
        entity_ids: Vec<EntityId>,
        rows: usize,
        columns: usize,
        row_spacing: f64,
        column_spacing: f64,
        angle: f64,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| {
            cad.rectangular_array(
                &entity_ids,
                rows,
                columns,
                row_spacing,
                column_spacing,
                angle,
            )
        })
        .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Independent polar copies; fill_angle is signed radians. One undo step.
    #[pyo3(signature = (entity_ids, center, count, fill_angle, rotate_items = true, base_point = None))]
    #[allow(clippy::too_many_arguments)]
    fn polar_array(
        &self,
        entity_ids: Vec<EntityId>,
        center: PyPoint,
        count: usize,
        fill_angle: f64,
        rotate_items: bool,
        base_point: Option<PyPoint>,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| {
            cad.polar_array(
                &entity_ids,
                center.0,
                count,
                fill_angle,
                rotate_items,
                base_point.map(|p| p.0),
            )
        })
        .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// N independent copies along an open 2D guide; sources stay unchanged.
    #[pyo3(signature = (entity_ids, guide, base_point, count, align_items = true))]
    fn path_array(
        &self,
        entity_ids: Vec<EntityId>,
        guide: EntityId,
        base_point: PyPoint,
        count: usize,
        align_items: bool,
    ) -> PyResult<(Vec<EntityId>, CadChangeSet)> {
        self.edit(|cad| cad.path_array(&entity_ids, guide, base_point.0, count, align_items))
            .map(|(ids, changes)| (ids, CadChangeSet(changes)))
    }

    /// Moves entities by `offset` (MOVE).
    fn move_entities(&self, entity_ids: Vec<EntityId>, offset: PyVector) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.move_entities(&entity_ids, offset.0))
    }

    /// Rotates entities by `angle` radians counterclockwise around `center`
    /// (ROTATE).
    fn rotate_entities(
        &self,
        entity_ids: Vec<EntityId>,
        center: PyPoint,
        angle: f64,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rotate_entities(&entity_ids, center.0, angle))
    }

    /// Scales entities by `factor` around `center` (SCALE).
    fn scale_entities(
        &self,
        entity_ids: Vec<EntityId>,
        center: PyPoint,
        factor: f64,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.scale_entities(&entity_ids, center.0, factor))
    }

    /// Mirrors entities across the line through `first` and `second`
    /// (MIRROR).
    fn mirror_entities(
        &self,
        entity_ids: Vec<EntityId>,
        first: PyPoint,
        second: PyPoint,
    ) -> PyResult<CadChangeSet> {
        let axis = Line::new(first.0, second.0).py()?;
        self.change(|cad| cad.mirror_entities(&entity_ids, axis))
    }

    /// Moves entities to another layer (CHPROP).
    fn set_entity_layer(
        &self,
        entity_ids: Vec<EntityId>,
        layer_id: LayerId,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_entity_layer(&entity_ids, layer_id))
    }

    /// Sets the color of entities (CHPROP).
    fn set_entity_color(
        &self,
        entity_ids: Vec<EntityId>,
        color: CadColor,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_entity_color(&entity_ids, color.0))
    }

    /// Sets the linetype of entities (CHPROP): `ByLayer`, `ByBlock` or one
    /// loaded in the drawing, in any case. A name not loaded, or an entity
    /// on a locked layer, changes nothing.
    fn set_entity_linetype(&self, entity_ids: Vec<EntityId>, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_entity_linetype(&entity_ids, name))
    }

    /// Sets the entities' own linetype scale (CHPROP), a finite number
    /// above zero; anything else changes nothing.
    fn set_entity_linetype_scale(
        &self,
        entity_ids: Vec<EntityId>,
        scale: f64,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_entity_linetype_scale(&entity_ids, scale))
    }

    /// Sets the entities' own lineweight (CHPROP): `ByLayer`, `ByBlock`,
    /// `Default` or an AutoCAD standard value (`"0.25 mm"`). Anything else,
    /// or an entity on a locked layer, changes nothing.
    fn set_entity_lineweight(
        &self,
        entity_ids: Vec<EntityId>,
        value: &str,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_entity_lineweight(&entity_ids, value))
    }

    /// The names of the drawing's named views of model space (ADR 0051),
    /// by name, ignoring case.
    fn named_views(&self) -> PyResult<Vec<String>> {
        self.read_core(|cad| {
            cad.document()
                .named_views()
                .into_iter()
                .map(|v| v.name)
                .collect()
        })
        .py()
    }

    /// Saves a named view of model space (ADR 0051): seen from
    /// `direction`, its middle at `center` on the view's plane (across
    /// and up), `height` model units high and `width` wide; one of that
    /// name is redefined. One undo step, as AutoCAD's.
    fn save_named_view(
        &self,
        name: &str,
        direction: (f64, f64, f64),
        center: (f64, f64),
        height: f64,
        width: f64,
    ) -> PyResult<CadChangeSet> {
        let (x, y, z) = direction;
        self.change(|cad| cad.save_named_view(name, [x, y, z], center, height, width))
    }

    /// Renames a named view; only its case may change, too.
    fn rename_named_view(&self, old: &str, new: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_named_view(old, new))
    }

    /// Deletes a named view.
    fn delete_named_view(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_named_view(name))
    }

    /// The names of the drawing's text styles (ADR 0061 D4), by name,
    /// ignoring case; the shape files of complex linetypes are not styles.
    fn text_styles(&self) -> PyResult<Vec<String>> {
        self.read(|cad| {
            cad.document()
                .text_styles()
                .into_iter()
                .map(|s| s.name)
                .collect()
        })
    }

    /// Text style `name`, ignoring case; None when the drawing has none.
    fn text_style(&self, name: &str) -> PyResult<Option<CadTextStyle>> {
        Ok(self
            .read(|cad| cad.document().text_style(name))?
            .map(CadTextStyle))
    }

    /// The current text style (TEXTSTYLE): new texts take it.
    fn current_text_style(&self) -> PyResult<String> {
        self.read(|cad| cad.document().current_text_style())
    }

    /// Whether a text, attribute or dimension style uses text style `name`.
    fn text_style_in_use(&self, name: &str) -> PyResult<bool> {
        self.read(|cad| cad.document().text_style_in_use(name))
    }

    /// Makes text style `name`, a copy of `like`'s settings or AutoCAD's
    /// defaults; one undo step named STYLE, as are the four below.
    #[pyo3(signature = (name, like = None))]
    fn create_text_style(&self, name: &str, like: Option<&str>) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.create_text_style(name, like))
    }

    /// Sets text style `name`'s font, height, width factor, oblique angle
    /// and Annotative from `style`; texts made before keep their own width
    /// and slant, as AutoCAD's.
    fn set_text_style(&self, name: &str, style: &CadTextStyle) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_text_style(name, &style.0))
    }

    /// Renames a text style, and the texts that name it with it.
    fn rename_text_style(&self, old: &str, new: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_text_style(old, new))
    }

    /// Deletes a text style: not Standard, the current one or one in use.
    fn delete_text_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_text_style(name))
    }

    /// Makes a text style current (TEXTSTYLE).
    fn set_current_text_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_text_style(name))
    }

    /// The names of the drawing's table styles, in order.
    fn table_styles(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.document().table_styles())
    }

    /// The current table style (CTABLESTYLE): new tables take it.
    fn current_table_style(&self) -> PyResult<String> {
        self.read(|cad| cad.document().current_table_style())
    }

    /// Makes a table style current (CTABLESTYLE).
    fn set_current_table_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_table_style(name))
    }

    /// Each table style as the Table Style manager lists it (ADR 0069 D6):
    /// its name and how many tables are in it.
    fn table_style_summaries(&self) -> PyResult<Vec<(String, usize)>> {
        self.read(|cad| {
            let found = cad.document().table_style_summaries().into_iter();
            found.map(|s| (s.name, s.uses)).collect()
        })
    }

    /// What a table style says, for its Modify dialog: `up`, whether its rows
    /// go up from the insertion point, and `cells`, its cell styles: the
    /// title's, the header's, the data's (`id` 1, 2 and 3) and its own.
    fn table_style_settings(&self, name: &str) -> PyResult<table_styles::Settings> {
        let settings = self.read(|cad| cad.document().table_style_settings(name))?;
        Ok(settings.map_err(CadError::from).py()?.into())
    }

    /// Makes table style `name`, a copy of `like` or of the current one, as
    /// `settings` says when given; one undo step named TABLESTYLE, as are the
    /// three below. A cell style with `id` 0 is a new one.
    #[pyo3(signature = (name, like = None, settings = None))]
    fn create_table_style(
        &self,
        name: &str,
        like: Option<&str>,
        settings: Option<table_styles::Settings>,
    ) -> PyResult<CadChangeSet> {
        let settings = settings.map(Into::into);
        self.change(|cad| cad.create_table_style(name, like, settings.as_ref()))
    }

    /// Sets what a table style says, whole, and makes again the tables in it.
    fn change_table_style(
        &self,
        name: &str,
        settings: table_styles::Settings,
    ) -> PyResult<CadChangeSet> {
        let settings = settings.into();
        self.change(|cad| cad.change_table_style(name, &settings))
    }

    /// Renames a table style; its tables follow. Standard is refused.
    fn rename_table_style(&self, old: &str, new: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_table_style(old, new))
    }

    /// Deletes a table style: not Standard, the current one or one some table
    /// is in.
    fn delete_table_style(&self, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_table_style(name))
    }

    /// What a table style draws, as [`block_table_sample`]'s, with
    /// `settings` when given (the Modify dialog's, not set yet): a table whose
    /// `columns` are so many heights of the data's text wide, and each of
    /// whose `rows` is in the cell style at that place of its settings and
    /// says those texts. Then how far each text is turned, in radians, and
    /// each border's linetype. Changes nothing.
    #[pyo3(signature = (name, columns, rows, settings = None))]
    fn table_style_sample(
        &self,
        name: &str,
        columns: Vec<f64>,
        rows: Vec<(usize, Vec<String>)>,
        settings: Option<table_styles::Settings>,
    ) -> PyResult<(SampledBlockTable, Vec<f64>, Vec<String>)> {
        let settings = settings.map(Into::into);
        let sample = self
            .read(|cad| {
                let document = cad.document();
                document.table_style_sample(name, settings.as_ref(), &columns, &rows)
            })?
            .map_err(CadError::from)
            .py()?;
        let turns = sample.texts.iter().map(|t| t.turn).collect();
        let linetypes = sample.linetypes.clone();
        Ok((sampled(sample), turns, linetypes))
    }

    /// Makes a table on the current layer (TABLE, ADR 0069 D3), its first
    /// corner at `insertion`: `columns` columns `column_width` wide, and
    /// `data_rows` rows `row_lines` lines of text high under the title and
    /// the header its style gives it. `style` is a table style, or None for
    /// the current one; `texts` what the cells say, by row from the first;
    /// `row_kinds` the cell styles of the first row, the second and the rest,
    /// each "title", "header" or "data" (two rows over the data ones then),
    /// or None for those the table style gives; `extras` which parts of its
    /// design it shows, what the heading of a first column that numbers its
    /// rows says, and what a row of totals at its end says, or None for each.
    /// Returns its id.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (insertion, columns, column_width, data_rows, row_lines = 1, style = None, texts = Vec::new(), row_kinds = None, extras = None))]
    fn add_table(
        &self,
        insertion: PyPoint,
        columns: usize,
        column_width: f64,
        data_rows: usize,
        row_lines: usize,
        style: Option<String>,
        texts: Vec<Vec<String>>,
        row_kinds: Option<[String; 3]>,
        extras: Option<table_styles::Extras>,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let spec = TableSpec {
            insertion: insertion.0,
            columns,
            column_width,
            data_rows,
            row_lines,
            style,
            texts,
            row_kinds: row_kinds.map(row_kinds_of).transpose()?,
            extras: extras.map(Into::into).unwrap_or_default(),
        };
        self.create(|cad| cad.add_table(&spec))
    }

    /// How wide TABLE's columns start: 63.5 in a metric drawing, else 2.5.
    fn table_column_width(&self) -> PyResult<f64> {
        self.read(|cad| cad.document().table_column_width())
    }

    /// How wide on average the columns of a table made with `sheet` are, for
    /// as many characters to fit as in the sheet's.
    #[pyo3(signature = (sheet, style = None))]
    fn table_sheet_width(&self, sheet: CadTableSheet, style: Option<String>) -> PyResult<f64> {
        let spec = TableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).py()?,
            columns: 1,
            column_width: 1.0,
            data_rows: 1,
            row_lines: 1,
            style,
            texts: Vec::new(),
            row_kinds: None,
            extras: TableExtras {
                sheet: Some(sheet.0),
                ..TableExtras::default()
            },
        };
        self.read(|cad| cad.document().table_sheet_width(&spec))?
            .map_err(CadError::from)
            .py()
    }

    /// The table that fills the window between two corners (TABLE's Specify
    /// window): `columns` sharing its width, or, with None, as many of
    /// `column_width` as fit; `data_rows` sharing its height, in whole lines
    /// of text, or as many of `row_lines` as fit; `row_kinds` and `extras` as
    /// [`add_table`]'s. Returns its insertion, columns, column width, data
    /// rows and row lines.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (first, second, columns, column_width, data_rows, row_lines = 1, style = None, row_kinds = None, extras = None))]
    fn table_in_window(
        &self,
        first: PyPoint,
        second: PyPoint,
        columns: Option<usize>,
        column_width: f64,
        data_rows: Option<usize>,
        row_lines: usize,
        style: Option<String>,
        row_kinds: Option<[String; 3]>,
        extras: Option<table_styles::Extras>,
    ) -> PyResult<FittedTable> {
        let window = TableWindow {
            first: first.0,
            second: second.0,
            columns,
            column_width,
            data_rows,
            row_lines,
            style,
            row_kinds: row_kinds.map(row_kinds_of).transpose()?,
            extras: extras.map(Into::into).unwrap_or_default(),
        };
        let spec = self
            .read(|cad| cad.document().table_in_window(&window))?
            .map_err(CadError::from)
            .py()?;
        let at = (spec.insertion.x(), spec.insertion.y());
        Ok((
            at,
            spec.columns,
            spec.column_width,
            spec.data_rows,
            spec.row_lines,
        ))
    }

    /// The cell styles a table style, or the current one, gives a table's
    /// first row, its second and the rest: "title", "header" or "data".
    #[pyo3(signature = (style = None))]
    fn table_row_kinds(
        &self,
        style: Option<&str>,
    ) -> PyResult<(&'static str, &'static str, &'static str)> {
        let kinds = self
            .read(|cad| cad.document().table_row_kinds(style))?
            .map_err(CadError::from)
            .py()?;
        Ok(kinds.map(row_kind_name).into())
    }

    /// What the table [`add_table`] would make looks like, its cells empty,
    /// in drawing units from its upper left corner, x to the right and y
    /// down (the Insert Table dialog's preview): its width and height; the
    /// filled cells, each its box and color; the borders, each its two ends,
    /// color and lineweight in hundredths of a millimetre (negative for none
    /// of its own); and where each cell's text goes: its row's cell style,
    /// the anchor, which point of the text is there (1 to 9, as MTEXT's), how
    /// wide it may be, its height, its color, and what it says if it is one of
    /// the extras'. With `design`, in the one made from `style`. A table of
    /// very many cells gives only its outline. Changes nothing.
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (columns, column_width, data_rows, row_lines = 1, style = None, row_kinds = None, extras = None, design = None))]
    fn table_sample(
        &self,
        columns: usize,
        column_width: f64,
        data_rows: usize,
        row_lines: usize,
        style: Option<String>,
        row_kinds: Option<[String; 3]>,
        extras: Option<table_styles::Extras>,
        design: Option<(String, (u8, u8, u8))>,
    ) -> PyResult<SampledTable> {
        let spec = TableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).py()?,
            columns,
            column_width,
            data_rows,
            row_lines,
            style,
            texts: Vec::new(),
            row_kinds: row_kinds.map(row_kinds_of).transpose()?,
            extras: extras.map(Into::into).unwrap_or_default(),
        };
        let design = table_styles::some_design(design)?;
        let sample = self
            .read(|cad| match design {
                Some(design) => {
                    let (trial, style) =
                        cad.document().with_design(spec.style.as_deref(), design)?;
                    trial.table_sample(&TableSpec {
                        style: Some(style),
                        ..spec
                    })
                }
                None => cad.document().table_sample(&spec),
            })?
            .map_err(CadError::from)
            .py()?;
        let lines = sample.lines.into_iter();
        let texts = sample.texts.into_iter().map(|t| {
            let kind = row_kind_name(t.kind);
            let color = CadColor(t.color);
            (kind, t.at, t.attachment, t.width, t.height, color, t.says)
        });
        Ok((
            (sample.width, sample.height),
            colored(sample.fills),
            lines
                .map(|(at, color, weight)| (at.into(), CadColor(color), weight))
                .collect(),
            texts.collect(),
        ))
    }

    /// Makes a table from the drawing's blocks on the current layer (ADR
    /// 0069 D9), its first corner at `insertion`, in table style `style` or
    /// the current one, showing the parts `look` says of its design. From then
    /// on it is laid again in every change to what it shows. Returns its id.
    #[pyo3(signature = (insertion, config, style = None, look = None))]
    fn add_block_table(
        &self,
        insertion: PyPoint,
        config: CadBlockTable,
        style: Option<String>,
        look: Option<table_styles::LookOptions>,
    ) -> PyResult<(EntityId, CadChangeSet)> {
        let spec = BlockTableSpec {
            insertion: insertion.0,
            style,
            config: config.0,
            look: look.map(Into::into).unwrap_or_default(),
        };
        self.create(|cad| cad.add_block_table(&spec))
    }

    /// How a table made from the drawing's blocks is made, its title,
    /// headings and widths as they are now; None for any other.
    fn block_table(&self, entity_id: EntityId) -> PyResult<Option<CadBlockTable>> {
        let config = self.read(|cad| cad.document().block_table(entity_id))?;
        Ok(config.map(CadBlockTable))
    }

    /// Configures a table made from the drawing's blocks; its columns keep
    /// what was written in those that stay.
    fn set_block_table(
        &self,
        entity_id: EntityId,
        config: CadBlockTable,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_block_table(entity_id, &config.0))
    }

    /// What a cell of a table made from the drawing's blocks comes from: the
    /// block, None in a heading or a sum, and which of its data, as
    /// `CadBlockTable.columns` names it. None for a cell that is written in.
    fn tied_cell(
        &self,
        entity_id: EntityId,
        row: usize,
        column: usize,
    ) -> PyResult<Option<(Option<String>, String)>> {
        let tied = self.read(|cad| cad.document().tied_cell(entity_id, row, column))?;
        Ok(tied.map(|cell| (cell.block, cell.field.name())))
    }

    /// What the table [`add_block_table`] would make looks like, as
    /// [`table_sample`]'s: each text with what it says, a line for each
    /// paragraph, and then the lines of the blocks in its cells, each its two
    /// ends and color; the left and right edges of each column; and each row,
    /// its top and bottom edges, what it is (`title`, `header`, `heading`,
    /// `block`, `sum` or, one the user added, `own`), which one (a block's
    /// name, or a group as `CadBlockTable.groups` names it) and the group it
    /// is in, `?` that of the blocks without a cost. With `table`, how that
    /// one would look, in its own style and with its own formats. `look` and
    /// `design` are as [`table_sample`]'s. Changes nothing.
    #[pyo3(signature = (config, style = None, table = None, look = None, design = None))]
    fn block_table_sample(
        &self,
        config: CadBlockTable,
        style: Option<String>,
        table: Option<EntityId>,
        look: Option<table_styles::LookOptions>,
        design: Option<(String, (u8, u8, u8))>,
    ) -> PyResult<SampledBlockTable> {
        let spec = BlockTableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).py()?,
            style,
            config: config.0,
            look: look.map(Into::into).unwrap_or_default(),
        };
        let design = table_styles::some_design(design)?;
        let sample = self
            .read(|cad| match (table, design) {
                (Some(id), _) => cad.document().block_table_resampled(id, &spec.config),
                (None, Some(design)) => {
                    let (trial, style) =
                        cad.document().with_design(spec.style.as_deref(), design)?;
                    trial.block_table_sample(&BlockTableSpec {
                        style: Some(style),
                        ..spec
                    })
                }
                (None, None) => cad.document().block_table_sample(&spec),
            })?
            .map_err(CadError::from)
            .py()?;
        Ok(sampled(sample))
    }

    /// Where a table's rows and columns are (ADR 0069 D4).
    fn table_grid(&self, entity_id: EntityId) -> PyResult<CadTableGrid> {
        self.read(|cad| cad.document().table_grid(entity_id))?
            .map(CadTableGrid)
            .map_err(CadError::from)
            .py()
    }

    /// What a table's cell says, and how its text is; a merged range's
    /// first cell speaks for all of it.
    fn table_cell(&self, entity_id: EntityId, row: usize, column: usize) -> PyResult<CadTableCell> {
        self.read(|cad| cad.document().table_cell(entity_id, row, column))?
            .map(CadTableCell)
            .map_err(CadError::from)
            .py()
    }

    /// What every cell of a table says and how its text is, row by row; those
    /// merged with others speak for themselves.
    fn table_texts(&self, entity_id: EntityId) -> PyResult<Vec<Vec<CadTableCell>>> {
        let rows = self
            .read(|cad| cad.document().table_texts(entity_id))?
            .map_err(CadError::from)
            .py()?;
        let rows = rows.into_iter();
        Ok(rows
            .map(|row| row.into_iter().map(CadTableCell).collect())
            .collect())
    }

    /// How many figures fit across each column of a table.
    fn table_figures(&self, entity_id: EntityId) -> PyResult<Vec<f64>> {
        self.read(|cad| cad.document().table_figures(entity_id))?
            .map_err(CadError::from)
            .py()
    }

    /// The table drawn over any other at a point, and its row and column
    /// there, a merged range's first; None where there is none, or one that
    /// is hidden or whose cells are not written in (`CadTableGrid.hold`).
    fn table_cell_at(&self, at: PyPoint) -> PyResult<Option<(EntityId, usize, usize)>> {
        self.read(|cad| cad.table_cell_at(at.0))
    }

    /// Writes texts, each with its row and column, in a table's cells, plain,
    /// a paragraph for each line, after adding a row at its end with
    /// `add_row` (TABLEDIT). Its rows are made as high as they then need. One
    /// undo step; none when the cells say that already.
    #[pyo3(signature = (entity_id, texts, add_row = false))]
    fn set_table_cells(
        &self,
        entity_id: EntityId,
        texts: Vec<(usize, usize, String)>,
        add_row: bool,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_table_cells(entity_id, &texts, add_row))
    }

    /// Puts rows beside a table's row, empty and like it, below it or above;
    /// never over its title or its header (ADR 0069 D5). One undo step, as
    /// each change to a table.
    #[pyo3(signature = (entity_id, row, count = 1, below = true))]
    fn insert_table_rows(
        &self,
        entity_id: EntityId,
        row: usize,
        count: usize,
        below: bool,
    ) -> PyResult<CadChangeSet> {
        let after = below;
        self.edit_table(entity_id, &TableEdit::InsertRows { row, count, after })
    }

    /// Puts columns beside a table's column, empty and like it, at its right
    /// or its left.
    #[pyo3(signature = (entity_id, column, count = 1, right = true))]
    fn insert_table_columns(
        &self,
        entity_id: EntityId,
        column: usize,
        count: usize,
        right: bool,
    ) -> PyResult<CadChangeSet> {
        let edit = TableEdit::InsertColumns {
            column,
            count,
            after: right,
        };
        self.edit_table(entity_id, &edit)
    }

    /// Takes out a table's rows, from the first to the last; one at least
    /// stays. In a table made from the drawing's blocks their rows are hidden.
    fn delete_table_rows(
        &self,
        entity_id: EntityId,
        first: usize,
        last: usize,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::RemoveRows(first, last))
    }

    /// Takes out a table's columns, from the first to the last; one at least
    /// stays.
    fn delete_table_columns(
        &self,
        entity_id: EntityId,
        first: usize,
        last: usize,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::RemoveColumns(first, last))
    }

    /// Gives a table's columns a width and its rows a height, each with its
    /// number; no row is lower than its texts need.
    #[pyo3(signature = (entity_id, columns = Vec::new(), rows = Vec::new()))]
    fn set_table_sizes(
        &self,
        entity_id: EntityId,
        columns: Vec<(usize, f64)>,
        rows: Vec<(usize, f64)>,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Sizes { columns, rows })
    }

    /// Makes a table so wide and so high, in drawing units, its columns and
    /// its rows in the proportion they have; None leaves it as it is.
    #[pyo3(signature = (entity_id, width = None, height = None))]
    fn set_table_size(
        &self,
        entity_id: EntityId,
        width: Option<f64>,
        height: Option<f64>,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Whole { width, height })
    }

    /// The name of a table's table style; None when the drawing lacks it.
    fn table_style_of(&self, entity_id: EntityId) -> PyResult<Option<String>> {
        self.read(|cad| cad.document().table_style_of(entity_id))?
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// Gives a table another table style, by its name; what its cells have of
    /// their own stays.
    fn set_table_style(&self, entity_id: EntityId, name: String) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Style(name))
    }

    /// The design of a table: its family and its color, the table style it had
    /// before, and which of its parts the table shows, None when its table
    /// style has no such parts.
    fn table_look(&self, entity_id: EntityId) -> PyResult<table_styles::Look> {
        self.read(|cad| cad.document().table_look(entity_id))?
            .map(table_styles::Look::from)
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// Gives a table a predefined design, a family and a color, made from its
    /// table style: `name` is what the new one is called, if the drawing has
    /// none like it yet. With None, the table style it had before. A design no
    /// table has any more goes.
    #[pyo3(signature = (entity_id, design, name = ""))]
    fn set_table_design(
        &self,
        entity_id: EntityId,
        design: Option<(String, (u8, u8, u8))>,
        name: &str,
    ) -> PyResult<CadChangeSet> {
        let edit = TableEdit::Design {
            design: table_styles::some_design(design)?,
            name: name.to_owned(),
        };
        self.edit_table(entity_id, &edit)
    }

    /// Which design a table style is, or the current one, as `table_look` says
    /// it of a table, with what a new table in it shows.
    #[pyo3(signature = (style = None))]
    fn table_style_look(&self, style: Option<&str>) -> PyResult<table_styles::Look> {
        self.read(|cad| cad.document().table_style_look(style))?
            .map(Into::into)
            .map_err(CadError::from)
            .py()
    }

    /// Makes current the table style that is a design made from `style`, or
    /// from the one it was made from: `name` is what it is called if the
    /// drawing has none like it.
    fn use_table_design(
        &self,
        style: &str,
        design: (String, (u8, u8, u8)),
        name: &str,
    ) -> PyResult<CadChangeSet> {
        let design = table_styles::design_named(&design.0, design.1)?;
        self.change(|cad| cad.use_table_design(style, design, name))
    }

    /// Shows these parts of a table's design.
    fn set_table_look(
        &self,
        entity_id: EntityId,
        options: table_styles::LookOptions,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Look(options.into()))
    }

    /// A design drawn small, a header and four rows: the fill of each, None
    /// for none, the color of its text and that of the line over it; and the
    /// color of the lines between its columns.
    #[staticmethod]
    fn table_design_thumb(family: &str, color: (u8, u8, u8)) -> PyResult<table_styles::Thumb> {
        Ok(table_styles::thumb(table_styles::design_named(
            family, color,
        )?))
    }

    /// Moves a table's grip of that index (`grips`, kind "TBL") to `point`:
    /// the columns' first, which change their width, then the rows', their
    /// height, and last the corner's, the whole table's size. Refused where a
    /// column or a row would have no size.
    fn set_table_grip(
        &self,
        entity_id: EntityId,
        index: usize,
        point: PyPoint,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_table_grip(entity_id, index, point.0))
    }

    /// Refuses, as `set_table_grip` would, a grip at `point`, changing
    /// nothing: checked before an edit within a group.
    fn check_table_grip(&self, entity_id: EntityId, index: usize, point: PyPoint) -> PyResult<()> {
        self.read(|cad| cad.table_grip_preview(entity_id, index, point.0))?
            .py()?;
        Ok(())
    }

    /// The cell styles the cells of a table can have: each one's number and
    /// name ("_TITLE", "_HEADER", "_DATA"…).
    fn table_cell_kinds(&self, entity_id: EntityId) -> PyResult<Vec<(i32, String)>> {
        self.read(|cad| cad.document().table_cell_kinds(entity_id))?
            .map_err(arq_core::CadError::from)
            .py()
    }

    /// How cells of a table are, all together.
    fn table_cells_look(&self, entity_id: EntityId, cells: [usize; 4]) -> PyResult<CadCellsLook> {
        self.read(|cad| cad.document().table_cells_look(entity_id, cells))?
            .map_err(arq_core::CadError::from)
            .py()
            .map(CadCellsLook)
    }

    /// Gives the texts of a table's cells a text style, by its name; None,
    /// its table style's.
    fn set_table_text_style(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        name: Option<String>,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::TextStyle(name))
    }

    /// Turns the texts of a table's cells so many quarters, 0 to 3.
    fn turn_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        quarters: u8,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Turn(quarters))
    }

    /// How the texts of a table's cells longer than them are set: in as many
    /// lines as they need ("wrap"), in one, over the empty cells beside them
    /// ("line"), or in one and smaller, until they fit ("shrink").
    fn fit_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        how: &str,
    ) -> PyResult<CadChangeSet> {
        let found = Fitting::ALL.into_iter().find(|f| f.name() == how);
        let fitting =
            found.ok_or_else(|| PyValueError::new_err(format!("there is no fitting {how:?}")))?;
        self.format_table(entity_id, cells, CellFormat::Fitting(fitting))
    }

    /// Sets the letters of the texts of a table's cells one under another, or
    /// in lines.
    #[pyo3(signature = (entity_id, cells, stacked = true))]
    fn stack_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        stacked: bool,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Stack(stacked))
    }

    /// Makes the lines of the texts of a table's cells go from side to side,
    /// or not.
    #[pyo3(signature = (entity_id, cells, justified = true))]
    fn justify_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        justified: bool,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Justify(justified))
    }

    /// Centers each text of a box of a table's cells over the empty ones
    /// after it, in its "row" or its "column", none merged; None, in its own.
    fn center_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        over: Option<&str>,
    ) -> PyResult<CadChangeSet> {
        let find = |name: &str| {
            let found = Over::ALL.into_iter().find(|o| o.name() == name);
            found.ok_or_else(|| PyValueError::new_err(format!("there is no way {name:?}")))
        };
        let over = over.map(find).transpose()?;
        self.format_table(entity_id, cells, CellFormat::Over(over))
    }

    /// Makes the paragraphs of the texts of a table's cells items of a list:
    /// `mark` is a bullet ("•", "◦", "▪", "–", "✓") or a first number ("1.",
    /// "1)", "A.", "a)", "I.", "i."), which go on from cell to cell down
    /// each column; None takes their marks off.
    #[pyo3(signature = (entity_id, cells, mark))]
    fn list_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        mark: Option<&str>,
    ) -> PyResult<CadChangeSet> {
        let change = mark.map_or(CellList::Clear, |mark| CellList::Mark(mark.to_owned()));
        self.edit_table(entity_id, &TableEdit::List(cells, change))
    }

    /// Numbers the lists of a table's cells from 1, each cell's by itself,
    /// or with `go_on` after those of the cells above, new ones too.
    #[pyo3(signature = (entity_id, cells, go_on = false))]
    fn number_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        go_on: bool,
    ) -> PyResult<CadChangeSet> {
        let change = if go_on {
            CellList::GoOn
        } else {
            CellList::FromOne
        };
        self.edit_table(entity_id, &TableEdit::List(cells, change))
    }

    /// Takes the texts of a table's cells a step farther from their side, or
    /// nearer.
    #[pyo3(signature = (entity_id, cells, deeper = true))]
    fn indent_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        deeper: bool,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Indent(deeper))
    }

    /// Gives a table's cells margins, at their sides (`across`) and over and
    /// under their texts (`up`), in drawing units; None leaves them.
    #[pyo3(signature = (entity_id, cells, across = None, up = None))]
    fn set_table_margins(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        across: Option<f64>,
        up: Option<f64>,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Margins { across, up })
    }

    /// Gives a table's cells a cell style, by its number (`table_cell_kinds`);
    /// 0, that of their row or column.
    fn set_table_cell_kind(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        kind: i32,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Kind(kind))
    }

    /// Locks what a table's cells hold, how they look, both, or neither.
    fn lock_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        content: bool,
        format: bool,
    ) -> PyResult<CadChangeSet> {
        let locks = CellLocks { content, format };
        self.format_table(entity_id, cells, CellFormat::Locks(locks))
    }

    /// Makes a table's columns alike, sharing their width, or its rows, as
    /// high as the highest: those of `cells` (first row and column, last row
    /// and column), or all of them when they are in one.
    #[pyo3(signature = (entity_id, cells, rows = false))]
    fn even_table(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        rows: bool,
    ) -> PyResult<CadChangeSet> {
        let edit = if rows {
            TableEdit::EvenRows(cells)
        } else {
            TableEdit::EvenColumns(cells)
        };
        self.edit_table(entity_id, &edit)
    }

    /// Makes the columns and the rows of `cells` as large as their texts.
    #[pyo3(signature = (entity_id, cells, columns = true, rows = true))]
    fn fit_table(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        columns: bool,
        rows: bool,
    ) -> PyResult<CadChangeSet> {
        let edit = TableEdit::Fit {
            cells,
            columns,
            rows,
        };
        self.edit_table(entity_id, &edit)
    }

    /// Merges a table's cells: "all" in one, those of each row ("rows") or of
    /// each column ("columns"). They keep the first of their contents.
    #[pyo3(signature = (entity_id, cells, how = "all"))]
    fn merge_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        how: &str,
    ) -> PyResult<CadChangeSet> {
        let how = match how {
            "all" => MergeHow::All,
            "rows" => MergeHow::Rows,
            "columns" => MergeHow::Columns,
            _ => {
                return Err(PyValueError::new_err(format!(
                    "cells are merged \"all\", \"rows\" or \"columns\", not {how:?}"
                )));
            }
        };
        self.edit_table(entity_id, &TableEdit::Merge(cells, how))
    }

    /// Sets apart a table's merged cells that `cells` touches.
    fn unmerge_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Unmerge(cells))
    }

    /// Moves what a table's cells hold across them ("left", "center",
    /// "right"), up them ("top", "middle", "bottom") or both.
    #[pyo3(signature = (entity_id, cells, across = None, up = None))]
    fn align_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        across: Option<&str>,
        up: Option<&str>,
    ) -> PyResult<CadChangeSet> {
        let side = |name: &str, names: [&str; 3]| {
            let sides = [CellSide::Start, CellSide::Middle, CellSide::End];
            let found = names.into_iter().zip(sides).find(|(n, _)| *n == name);
            found
                .map(|(_, side)| side)
                .ok_or_else(|| PyValueError::new_err(format!("{name:?} is none of {names:?}")))
        };
        let across = across
            .map(|name| side(name, ["left", "center", "right"]))
            .transpose()?;
        let up = up
            .map(|name| side(name, ["top", "middle", "bottom"]))
            .transpose()?;
        self.edit_table(entity_id, &TableEdit::Align { cells, across, up })
    }

    /// Makes the texts of a table's cells so high, in drawing units (ADR 0069
    /// D5, as the changes below to how cells look).
    fn set_table_text_height(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        height: f64,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Height(height))
    }

    /// Makes the texts of a table's cells a step higher, about a tenth, or
    /// lower.
    #[pyo3(signature = (entity_id, cells, up = true))]
    fn grow_table_text(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        up: bool,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Grow(up))
    }

    /// Gives the texts of a table's cells a color; None, its table style's.
    fn set_table_text_color(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        color: Option<CadColor>,
    ) -> PyResult<CadChangeSet> {
        let color = color.map(|color| color.0);
        self.format_table(entity_id, cells, CellFormat::Color(color))
    }

    /// Fills a table's cells with a color, `CadColor.none()` for no fill;
    /// None, as its table style has them.
    fn set_table_fill(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        color: Option<CadColor>,
    ) -> PyResult<CadChangeSet> {
        let color = color.map(|color| color.0);
        self.format_table(entity_id, cells, CellFormat::Fill(color))
    }

    /// Writes the texts of a table's cells bold, italic or underlined, or
    /// not; what is None stays as each has it.
    #[pyo3(signature = (entity_id, cells, bold = None, italic = None, underline = None))]
    fn set_table_emphasis(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        bold: Option<bool>,
        italic: Option<bool>,
        underline: Option<bool>,
    ) -> PyResult<CadChangeSet> {
        let emphasis = CellFormat::Emphasis {
            bold,
            italic,
            underline,
        };
        self.format_table(entity_id, cells, emphasis)
    }

    /// Shows the borders of a box of a table's cells: "all", those round it
    /// ("outer") or between its cells ("inner"), the one over it ("top") or
    /// under it ("bottom"); or hides them ("none"), or leaves them as its
    /// table style has them ("style").
    fn set_table_borders(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        which: &str,
    ) -> PyResult<CadChangeSet> {
        let found = CellBorders::ALL.into_iter().find(|b| b.name() == which);
        let borders = found
            .ok_or_else(|| PyValueError::new_err(format!("there are no borders {which:?}")))?;
        self.format_table(entity_id, cells, CellFormat::Borders(borders))
    }

    /// Shows the numbers of a table's cells in a format; None, as they were
    /// typed.
    fn set_table_number_format(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        format: Option<CadNumberFormat>,
    ) -> PyResult<CadChangeSet> {
        let format = format.map(|format| format.0);
        self.format_table(entity_id, cells, CellFormat::Number(format))
    }

    /// Shows the numbers of a table's cells with so many decimals more, or
    /// fewer.
    fn change_table_decimals(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        more: i8,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Decimals(more))
    }

    /// Puts a comma every three figures of the numbers of a table's cells, or
    /// none; one with no format takes two decimals too.
    fn set_table_thousands(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        shown: bool,
    ) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Thousands(shown))
    }

    /// Leaves a table's cells as its table style has them; what they say
    /// stays.
    fn clear_table_format(&self, entity_id: EntityId, cells: [usize; 4]) -> PyResult<CadChangeSet> {
        self.format_table(entity_id, cells, CellFormat::Clear)
    }

    /// Copies a table's cells: what they say and how they look (ADR 0069 D5).
    fn copy_table_cells(&self, entity_id: EntityId, cells: [usize; 4]) -> PyResult<CadCellClip> {
        self.read(|cad| cad.document().copy_table_cells(entity_id, cells))?
            .map(CadCellClip)
            .map_err(CadError::from)
            .py()
    }

    /// What a table's cells add up to.
    fn table_sums(&self, entity_id: EntityId, cells: [usize; 4]) -> PyResult<CadCellSums> {
        self.read(|cad| cad.document().table_sums(entity_id, cells))?
            .map(CadCellSums)
            .map_err(CadError::from)
            .py()
    }

    /// The cells whose numbers AutoSum proposes for one of a table: those
    /// just over it, or else at its left; None without any (ADR 0069 D7).
    fn table_numbers_beside(
        &self,
        entity_id: EntityId,
        row: usize,
        column: usize,
    ) -> PyResult<Option<[usize; 4]>> {
        self.read(|cad| cad.document().table_numbers_beside(entity_id, row, column))?
            .map_err(CadError::from)
            .py()
    }

    /// Adds up the numbers of a table's cells, or gives their `average`, their
    /// `count`, the `max` or the `min`, column by column: with several rows, in the empty one
    /// under them or a new one; with one, in its cells, those over them or at
    /// their left. Cells with such formulas alone are given the function.
    fn total_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        function: &str,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(
            entity_id,
            &TableEdit::Total(cells, cell_function(function)?),
        )
    }

    /// Numbers the data rows of a table's cells one after another, in their
    /// first column; with one cell, those from its own to the last, where the
    /// column says nothing yet. `heading` goes in the column's heading, if it
    /// says nothing (ADR 0069 D7).
    fn number_table_rows(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        heading: String,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Number { cells, heading })
    }

    /// The formulas of a table, each with its row and its column, as they
    /// were written.
    fn table_formulas(&self, entity_id: EntityId) -> PyResult<Vec<(usize, usize, String)>> {
        self.read(|cad| cad.document().table_formulas(entity_id))?
            .map_err(CadError::from)
            .py()
    }

    /// The cells of a table for a spreadsheet, row by row: what each shows,
    /// its number (a date's days since 1899-12-30) or whether it is true,
    /// how Excel shows it, and its formula as Excel writes it, with no `=`.
    fn table_out(&self, entity_id: EntityId) -> PyResult<Vec<Vec<PyCellOut>>> {
        let rows = self
            .read(|cad| cad.document().table_out(entity_id))?
            .map_err(CadError::from)
            .py()?;
        let cell = |cell: CellOut| {
            let held = match cell.held {
                Held::Text => None,
                Held::Number(number) => Some(PyHeld::Number(number)),
                Held::Truth(truth) => Some(PyHeld::Truth(truth)),
            };
            (cell.text, held, cell.format, cell.formula)
        };
        let rows = rows.into_iter();
        Ok(rows
            .map(|row| row.into_iter().map(cell).collect())
            .collect())
    }

    /// What a formula gives in a table whose cells say `cells`, row by row,
    /// as one of its cells would show it, in a drawing with `blocks`, each
    /// with its name, its type and how many there are: an example, that no
    /// drawing has.
    #[pyo3(signature = (formula, cells, blocks=Vec::new()))]
    fn work_out(
        &self,
        formula: &str,
        cells: Vec<Vec<String>>,
        blocks: Vec<(String, String, u64)>,
    ) -> PyResult<String> {
        let blocks: Vec<KnownBlock> = blocks
            .into_iter()
            .map(|(name, kind, count)| KnownBlock {
                name,
                data: BlockData {
                    kind,
                    ..BlockData::default()
                },
                count,
            })
            .collect();
        self.read(|cad| cad.document().work_out(formula, &cells, &blocks))
    }

    /// The rules that give the cells of a table a format, the first one first,
    /// each as pairs of a name and a value: `rule` with its kind, `cells` as
    /// `C3:C8;E3`, and what it asks and gives (ADR 0069 D13).
    fn table_rules(&self, entity_id: EntityId) -> PyResult<Vec<Vec<(String, String)>>> {
        let rules = self
            .read(|cad| cad.document().table_rules(entity_id))?
            .map_err(CadError::from)
            .py()?;
        Ok(rules.iter().map(CellRule::pairs).collect())
    }

    /// Gives a table these rules, in this order, and no others.
    fn set_table_rules(
        &self,
        entity_id: EntityId,
        rules: Vec<Vec<(String, String)>>,
    ) -> PyResult<CadChangeSet> {
        let rules = rules.iter().map(|rule| read_rule(rule));
        let rules = rules.collect::<PyResult<Vec<_>>>()?;
        self.edit_table(entity_id, &TableEdit::Rules(RuleChange::Set(rules)))
    }

    /// Gives a table one more rule, before the others; with `instead`, in the
    /// place of those of its kind on the same cells.
    #[pyo3(signature = (entity_id, rule, instead=false))]
    fn add_table_rule(
        &self,
        entity_id: EntityId,
        rule: Vec<(String, String)>,
        instead: bool,
    ) -> PyResult<CadChangeSet> {
        let change = RuleChange::Add(read_rule(&rule)?, instead);
        self.edit_table(entity_id, &TableEdit::Rules(change))
    }

    /// Takes the rules from some cells of a table, first row and column and
    /// last ones, or from all.
    #[pyo3(signature = (entity_id, cells=None))]
    fn clear_table_rules(
        &self,
        entity_id: EntityId,
        cells: Option<[usize; 4]>,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Rules(RuleChange::Clear(cells)))
    }

    /// Why a table cannot have a rule: `cells`, `value`, `no formula`,
    /// `formula`, `count`, `percent`, `limit` or `format`; None when it can.
    fn table_rule_problem(
        &self,
        entity_id: EntityId,
        rule: Vec<(String, String)>,
    ) -> PyResult<Option<&'static str>> {
        let rule = read_rule(&rule)?;
        let problem = self
            .read(|cad| cad.document().table_rule_problem(entity_id, &rule))?
            .map_err(CadError::from)
            .py()?;
        Ok(problem.map(RuleProblem::name))
    }

    /// The rows of totals a table has: those of its subtotals, and the one of
    /// the total at its end or None (ADR 0069 D7).
    fn table_totals(&self, entity_id: EntityId) -> PyResult<(Vec<usize>, Option<usize>)> {
        self.read(|cad| cad.document().table_totals(entity_id))?
            .map(|rows| (rows.subtotals, rows.total))
            .map_err(CadError::from)
            .py()
    }

    /// Each column of a table: what its header says, empty with none, and
    /// whether its data rows have numbers.
    fn table_columns(&self, entity_id: EntityId) -> PyResult<Vec<(String, bool)>> {
        self.read(|cad| cad.document().table_columns(entity_id))?
            .map_err(CadError::from)
            .py()
    }

    /// Puts at the end of a table a row with the total of each column of
    /// numbers, named `label` in the first column, in place of the one there
    /// is; with None, takes that one out.
    #[pyo3(signature = (entity_id, label))]
    fn set_table_total(
        &self,
        entity_id: EntityId,
        label: Option<String>,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::TotalRow(label))
    }

    /// Puts under each run of rows of a table that say the same in column
    /// `by` their `function` for each of `columns`, in place of all its rows
    /// of totals; the rows are sorted by that column before if `sort`.
    /// `label` names each, `{name}` being what its rows say, and `total` the
    /// one of them all, if there is to be one.
    #[pyo3(signature = (entity_id, by, function, columns, label, *, sort=true, total=None))]
    #[allow(clippy::too_many_arguments)]
    fn set_table_subtotals(
        &self,
        entity_id: EntityId,
        by: usize,
        function: &str,
        columns: Vec<usize>,
        label: String,
        sort: bool,
        total: Option<String>,
    ) -> PyResult<CadChangeSet> {
        let new = Subtotals {
            by,
            function: cell_function(function)?,
            columns,
            sort,
            label,
            total,
        };
        self.edit_table(entity_id, &TableEdit::Subtotals(Some(new)))
    }

    /// Takes the rows of totals out of a table.
    fn remove_table_subtotals(&self, entity_id: EntityId) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Subtotals(None))
    }

    /// Pastes copied cells on a table's, `clip.over(cells)` of them; past the
    /// last row, on new ones. Refused past the last column.
    fn paste_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        clip: &CadCellClip,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(
            entity_id,
            &TableEdit::Paste(cells, Box::new(clip.0.clone())),
        )
    }

    /// Copies the cells `source` of a table, again and again, over `target`.
    fn fill_table_cells(
        &self,
        entity_id: EntityId,
        source: [usize; 4],
        target: [usize; 4],
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Fill(source, target))
    }

    /// Makes a table's cells look as the first one copied; what they say
    /// stays.
    fn paint_table_cells(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        clip: &CadCellClip,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(
            entity_id,
            &TableEdit::Paint(cells, Box::new(clip.0.clone())),
        )
    }

    /// Sorts a table's rows by the first column of `cells`: those of `cells`,
    /// or all the data rows when it is in one. Numbers go before texts, and
    /// empty cells last.
    #[pyo3(signature = (entity_id, cells, descending = false))]
    fn sort_table_rows(
        &self,
        entity_id: EntityId,
        cells: [usize; 4],
        descending: bool,
    ) -> PyResult<CadChangeSet> {
        self.edit_table(entity_id, &TableEdit::Sort { cells, descending })
    }

    /// Creates a layer with AutoCAD's defaults; returns its id.
    fn create_layer(&self, name: &str) -> PyResult<(LayerId, CadChangeSet)> {
        self.create(|cad| cad.create_layer(name))
    }

    /// Renames a layer; its entities follow.
    fn rename_layer(&self, layer_id: LayerId, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.rename_layer(layer_id, name))
    }

    /// Sets a layer's color: an index or RGB color.
    fn set_layer_color(&self, layer_id: LayerId, color: CadColor) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_color(layer_id, color.0))
    }

    /// Sets a layer to a linetype already loaded in the drawing.
    fn set_layer_linetype(&self, layer_id: LayerId, name: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_linetype(layer_id, name))
    }

    /// Sets a layer lineweight to `Default` or a standard millimeter value.
    fn set_layer_lineweight(&self, layer_id: LayerId, value: &str) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_lineweight(layer_id, value))
    }

    /// Sets a layer transparency to an AutoCAD percentage from 0 through 90.
    fn set_layer_transparency(&self, layer_id: LayerId, percent: u8) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_transparency(layer_id, percent))
    }

    /// Sets a layer note of at most 256 Unicode characters.
    fn set_layer_description(
        &self,
        layer_id: LayerId,
        description: &str,
    ) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_description(layer_id, description))
    }

    /// Turns a layer on or off.
    fn set_layer_visible(&self, layer_id: LayerId, visible: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_visible(layer_id, visible))
    }

    /// Freezes or thaws a layer; the current layer cannot be frozen.
    fn set_layer_frozen(&self, layer_id: LayerId, frozen: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_frozen(layer_id, frozen))
    }

    /// Locks or unlocks a layer.
    fn set_layer_locked(&self, layer_id: LayerId, locked: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_locked(layer_id, locked))
    }

    /// Whether a layer is plotted.
    fn set_layer_plottable(&self, layer_id: LayerId, plottable: bool) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_layer_plottable(layer_id, plottable))
    }

    /// Deletes an empty layer that is not "0", "Defpoints" or current.
    fn delete_layer(&self, layer_id: LayerId) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.delete_layer(layer_id))
    }

    /// Makes a layer current; a frozen layer cannot be current.
    fn set_current_layer(&self, layer_id: LayerId) -> PyResult<CadChangeSet> {
        self.change(|cad| cad.set_current_layer(layer_id))
    }

    // History.

    /// Undoes the last step; returns what that did.
    fn undo(&self) -> PyResult<CadChangeSet> {
        self.change(CoreDocument::undo)
    }

    /// Redoes the last undone step; returns what that did.
    fn redo(&self) -> PyResult<CadChangeSet> {
        self.change(CoreDocument::redo)
    }

    /// Whether there is a step to undo.
    #[getter]
    fn can_undo(&self) -> PyResult<bool> {
        self.read(CoreDocument::can_undo)
    }

    /// Whether there is a step to redo.
    #[getter]
    fn can_redo(&self) -> PyResult<bool> {
        self.read(CoreDocument::can_redo)
    }

    /// Name of the step `undo` would revert (`"MOVE"`…), if any.
    #[getter]
    fn undo_name(&self) -> PyResult<Option<String>> {
        self.read(|cad| cad.undo_name().map(str::to_owned))
    }

    /// Name of the step `redo` would apply, if any.
    #[getter]
    fn redo_name(&self) -> PyResult<Option<String>> {
        self.read(|cad| cad.redo_name().map(str::to_owned))
    }

    /// Every step that can be undone, oldest first (the last is `undo_name`).
    #[getter]
    fn undo_history(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.undo_names().into_iter().map(str::to_owned).collect())
    }

    /// Every step that can be redone, next first (the first is `redo_name`).
    #[getter]
    fn redo_history(&self) -> PyResult<Vec<String>> {
        self.read(|cad| cad.redo_names().into_iter().map(str::to_owned).collect())
    }

    /// A context manager making the operations inside one undo step:
    /// `with doc.group("COPY") as group: ...`.
    fn group(slf: Py<Self>, name: String) -> CadGroup {
        CadGroup::new(slf, name)
    }

    /// Starts a group by hand (for a command spread over several calls);
    /// prefer `group()`.
    fn begin_group(&self, name: &str) -> PyResult<()> {
        self.begin(name)
    }

    /// Ends the innermost group; the outermost returns what it did.
    fn end_group(&self) -> PyResult<CadChangeSet> {
        self.end().map(CadChangeSet)
    }

    /// Cancels the open group at every level, undoing it.
    fn cancel_group(&self) -> PyResult<CadChangeSet> {
        self.cancel().map(CadChangeSet)
    }

    /// Whether a group is open.
    #[getter]
    fn in_group(&self) -> PyResult<bool> {
        self.group_open()
    }

    /// Saves as DWG or DXF, by the file extension, with its preview as
    /// `preview` says (see `CadApplication.save_document`).
    #[pyo3(signature = (path, preview=None))]
    fn save(&self, py: Python<'_>, path: PathBuf, preview: Option<PreviewLook>) -> PyResult<()> {
        save(py, &self.store, self.id, path, preview)
    }

    /// Closes it, discarding unsaved changes.
    fn close(&self) -> PyResult<()> {
        self.store.close_document(self.id).py()
    }

    fn __eq__(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.store, &other.store) && self.id == other.id
    }

    fn __hash__(&self) -> u64 {
        self.id
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        Ok(match self.store.document_name(self.id) {
            Ok(name) => {
                let name = pyo3::types::PyString::new(py, &name).repr()?;
                format!("CadDocument(id={}, name={name})", self.id)
            }
            Err(_) => format!("CadDocument(id={}, closed)", self.id),
        })
    }
}

/// A `CadLine`, `CadCircle` or `CadArc` passed from Python.
fn geometry_arg(geometry: &Bound<'_, PyAny>) -> PyResult<Geometry2> {
    if let Ok(l) = geometry.cast::<CadLine>() {
        Ok(l.get().0.into())
    } else if let Ok(c) = geometry.cast::<CadCircle>() {
        Ok(c.get().0.into())
    } else if let Ok(a) = geometry.cast::<CadArc>() {
        Ok(a.get().0.into())
    } else if let Ok(e) = geometry.cast::<CadEllipse>() {
        Ok(e.get().0.into())
    } else {
        Err(PyTypeError::new_err(
            "geometry must be a CadLine, CadCircle, CadArc or CadEllipse",
        ))
    }
}

/// Adds the classes to the module.
pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadApplication>()?;
    m.add_class::<CadDocument>()?;
    Ok(())
}

/// What UNION, SUBTRACT and INTERSECT return to Python: the outcome
/// (`"made"`, `"too_few"`, `"empty"`, `"curved"`, `"unreadable"`), the solid
/// holding the result when made, the solids that stopped it when curved or
/// unreadable, the entities left out as not 3D solids, and what changed.
type Combination = (
    &'static str,
    Option<EntityId>,
    Vec<EntityId>,
    Vec<EntityId>,
    CadChangeSet,
);

fn combination(out: arq_core::Combined, changes: arq_core::CadChangeSet) -> Combination {
    let (code, solid, stopping) = match out.outcome {
        arq_core::Combination::Made(id) => ("made", Some(id), Vec::new()),
        arq_core::Combination::TooFew => ("too_few", None, Vec::new()),
        arq_core::Combination::Empty => ("empty", None, Vec::new()),
        arq_core::Combination::Curved(ids) => ("curved", None, ids),
        arq_core::Combination::Unreadable(ids) => ("unreadable", None, ids),
    };
    (code, solid, stopping, out.not_solids, CadChangeSet(changes))
}

/// [`TrackCurve`] as Python sees it: a tuple led by its kind.
#[derive(IntoPyObject)]
enum PyTrackCurve {
    Line((&'static str, (f64, f64), (f64, f64))),
    Arc((&'static str, (f64, f64), f64, f64, f64)),
}

/// The dimension DIMLINEAR and DIMALIGNED describe, from Python's
/// arguments.
#[allow(clippy::too_many_arguments)]
pub(crate) fn dimension_spec(
    first: PyPoint,
    second: PyPoint,
    location: PyPoint,
    aligned: bool,
    rotation: f64,
    text: Option<String>,
    text_angle: Option<f64>,
) -> arq_core::DimensionSpec {
    arq_core::DimensionSpec {
        aligned,
        first: first.0,
        second: second.0,
        location: location.0,
        rotation,
        text,
        text_angle,
    }
}

/// The baseline or continued dimension of `add_chained_dimension`'s
/// arguments.
pub(crate) fn chained_spec(
    base: EntityId,
    point: PyPoint,
    continued: bool,
    from_point: usize,
) -> arq_core::ChainedDimensionSpec {
    arq_core::ChainedDimensionSpec {
        base,
        from: from_point,
        point: point.0,
        continued,
    }
}

/// How a point was picked, from Python: its snap key and the object
/// picked, if one was.
type PickedAnchor = (String, Option<EntityId>);

/// The angular dimension of `add_angular_dimension`'s arguments: four
/// points by two lines, three by a vertex and two points.
pub(crate) fn angular_spec(
    points: &[PyPoint],
    location: PyPoint,
    lines: bool,
    quadrant: Option<PyPoint>,
    text: Option<String>,
    text_angle: Option<f64>,
) -> PyResult<arq_core::AngularDimensionSpec> {
    let measured = match (lines, points) {
        (true, [a1, a2, b1, b2]) => arq_core::AngularMeasured::Lines {
            first: [a1.0, a2.0],
            second: [b1.0, b2.0],
        },
        (false, [vertex, first, second]) => arq_core::AngularMeasured::Points {
            vertex: vertex.0,
            first: first.0,
            second: second.0,
        },
        _ => {
            return Err(PyValueError::new_err(
                "an angle takes four points by two lines, three by a vertex",
            ));
        }
    };
    Ok(arq_core::AngularDimensionSpec {
        measured,
        location: location.0,
        quadrant: quadrant.map(|q| q.0),
        text,
        text_angle,
    })
}

/// The radius or diameter DIMRADIUS and DIMDIAMETER describe, from
/// Python's arguments.
pub(crate) fn radial_spec(
    center: PyPoint,
    radius: f64,
    location: PyPoint,
    diameter: bool,
    text: Option<String>,
    text_angle: Option<f64>,
) -> arq_core::RadialDimensionSpec {
    arq_core::RadialDimensionSpec {
        diameter,
        center: center.0,
        radius,
        location: location.0,
        text,
        text_angle,
    }
}

/// DIVIDE's and MEASURE's marks: points, or references to `block`.
fn mark_with(block: Option<String>, align: bool) -> arq_core::MarkWith {
    match block {
        Some(name) => arq_core::MarkWith::Block { name, align },
        None => arq_core::MarkWith::Point,
    }
}
