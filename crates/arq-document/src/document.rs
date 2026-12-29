//! `Document`: one drawing, stored in the DWG/DXF engine's database (AcadRust).

use std::fs;
use std::io::Cursor;
use std::path::{Path, PathBuf};

use acadrust::types::DxfVersion;
use acadrust::{CadDocument, DwgWriter, DxfReader, DxfWriter};

use crate::error::{DocumentError, DocumentResult};
use crate::format::FileFormat;
use crate::inventory::Loss;
use crate::reading::Recovery;
use crate::thumbnail::Thumbnail;

/// One drawing.
///
/// Our own model owns layers and the editable entities (ADR 0018 D2); the
/// engine's `CadDocument` holds them too, written together with the model,
/// and everything the model does not own yet (see `model.rs`). The engine's
/// document lives in a `Box` and never moves: its change recorder
/// identifies a document by its memory address during a transaction
/// (ADR 0011 D3.5).
pub struct Document {
    cad: Box<CadDocument>,
    /// The own internal model (`model.rs`).
    pub(crate) model: crate::model::OwnModel,
    /// The change being recorded, if any (see `change.rs`).
    pub(crate) recording: Option<crate::change::Recording>,
    /// Set when the drawing was recovered from a damaged file.
    recovery: Option<Recovery>,
    /// Objects read but kept undecoded (see `undecoded_objects`).
    undecoded: Vec<String>,
    /// ACIS bodies' wireframes, by their data (see `solid.rs`).
    pub(crate) wireframes: crate::solid::WireframeCache,
    /// ACIS bodies' faces as triangles, by their data (ADR 0057 D3).
    pub(crate) meshes: crate::solid::MeshCache,
    /// The program the drawing was read from (ADR 0045 D1); ours for one
    /// made here.
    producer: crate::Producer,
    /// The links between dependents and what they depend on, and their
    /// evaluators (ADR 0056).
    pub(crate) associativity: crate::associativity::Associativity,
    /// The tables that may follow the drawing's blocks (ADR 0069 D9): each one
    /// found on opening or made since, whether it is still there or not.
    pub(crate) block_tables: std::collections::BTreeSet<acadrust::Handle>,
    /// The tables with formulas that follow its blocks, or that had them.
    pub(crate) block_formulas: std::collections::BTreeSet<acadrust::Handle>,
    /// The name the file's AppInfo gave that program, when it gave one.
    producer_name: Option<String>,
    /// How its tables' formulas say what is true, and what time it is.
    calculation: crate::Calculation,
    /// The space whose tab is in front, once one was chosen (ADR 0072 D1):
    /// no edit, so kept apart from the engine's data, which undo brings
    /// back, and written into the file when it is saved.
    pub(crate) front: Option<crate::Space>,
    /// The viewport of the sheet in front that was entered, to work on the
    /// model through it (ADR 0072 D4). No file keeps it.
    pub(crate) entered: Option<crate::EntityId>,
}

impl Document {
    /// An empty drawing.
    pub fn new() -> Self {
        let mut doc = Self::from_cad(CadDocument::new());
        doc.producer = crate::Producer::Ours;
        // The grid and the snap of AutoCAD's template (02.18).
        doc.set_grid_snap(crate::GridSnap::default())
            .expect("the template's grid and snap are valid");
        // Its units, as acadiso.dwt's without units (ADR 0053 D2).
        doc.start_units();
        // Its dimension styles, as acadiso.dwt's (ADR 0059 D3).
        doc.start_dimension_styles();
        // Its table style, as acadiso.dwt's (ADR 0069 D3).
        doc.start_table_styles();
        doc
    }

    /// A document around an engine database just read (this crate only).
    pub(crate) fn from_engine(cad: CadDocument) -> Self {
        Self::from_cad(cad)
    }

    fn from_cad(mut cad: CadDocument) -> Self {
        // Every table record needs a handle from the start, or its LayerId
        // would change on the first save. At rev 8189f83 the codec already
        // gives one to the records it creates and reads (layer "0" of a new
        // drawing, an R12 DXF without handles); this call keeps that true for
        // any record still without one. Pinned by
        // `layers_without_handles_get_stable_ids`.
        cad.assign_table_entry_handles();
        crate::tables::mend_label_rows(&mut cad);
        crate::table_style_map::take_maps(&mut cad);
        crate::table_styles::take_current(&mut cad);
        crate::table_beside::take_back(&mut cad);
        crate::gradient_beside::take_back(&mut cad);
        crate::annotation::take_current(&mut cad);
        let mut doc = Self {
            cad: Box::new(cad),
            model: crate::model::OwnModel::default(),
            recording: None,
            recovery: None,
            undecoded: Vec::new(),
            wireframes: crate::solid::WireframeCache::default(),
            meshes: crate::solid::MeshCache::default(),
            producer: crate::Producer::Unknown,
            producer_name: None,
            associativity: crate::associativity::Associativity::default(),
            block_tables: std::collections::BTreeSet::new(),
            block_formulas: std::collections::BTreeSet::new(),
            calculation: crate::Calculation::default(),
            front: None,
            entered: None,
        };
        doc.producer = crate::Producer::of(doc.cad.app_info.as_ref());
        doc.producer_name = doc
            .cad
            .app_info
            .as_ref()
            .and_then(|info| info.product_attribute("name"));
        // From now on it is ours that saves it: named so at once, so a save
        // writes it as it is (ADR 0045).
        if let Some(writer) = crate::producer::writer() {
            doc.cad.app_info = Some(writer);
        }
        doc.rebuild_model();
        doc.find_block_tables();
        doc.find_block_formulas();
        doc.dress_read_tables();
        // Associative dimensions follow their objects (ADR 0059 D4); the
        // links are derived as it is set.
        doc.set_evaluator(
            crate::associativity::LinkKind::Dimension,
            std::sync::Arc::new(crate::dimension_assoc::DimensionFollows),
        );
        doc.find_followers();
        doc
    }

    /// How the formulas of its tables say what is true, in the user's
    /// language, and what time it is there. It is not the drawing's: no file
    /// keeps it.
    pub fn calculation(&self) -> &crate::Calculation {
        &self.calculation
    }

    /// Changes it for the formulas worked out from now on.
    pub fn set_calculation(&mut self, calculation: crate::Calculation) {
        self.calculation = calculation;
    }

    /// The program this drawing was read from, as its file says (ADR 0045
    /// D1): a DWG's AppInfo section names it; a DXF, or a DWG before 2004,
    /// says nothing, and is unknown. A drawing made here is ours.
    pub fn producer(&self) -> &crate::Producer {
        &self.producer
    }

    /// The name the file's AppInfo gives the program that wrote it, when it
    /// has one.
    pub fn app_info_name(&self) -> Option<String> {
        self.producer_name.clone()
    }

    /// Opens a `.dwg`, `.dwt` or `.dxf` file; the extension decides the format.
    ///
    /// A damaged file opens only if drawing data can be recovered from it,
    /// and then [`recovery`](Self::recovery) says what was wrong; otherwise
    /// the error is [`DocumentError::Damaged`] (ADR 0017 D5.1).
    pub fn open(path: impl AsRef<Path>) -> DocumentResult<Self> {
        let path = path.as_ref();
        let format = format_of(path)?;
        if !path.is_file() {
            return Err(DocumentError::Io {
                path: path.to_path_buf(),
                message: "file not found".into(),
            });
        }
        let bytes = fs::read(path).map_err(|e| DocumentError::Io {
            path: path.to_path_buf(),
            message: e.to_string(),
        })?;
        Self::read(bytes, format, path)
    }

    /// Reads a drawing from a file's bytes exactly as [`open`](Self::open)
    /// reads the file: a damaged one is recovered or refused alike. `name`
    /// only names the file in messages. The fuzzers call it (ADR 0037 D2).
    pub fn read(bytes: Vec<u8>, format: FileFormat, name: &Path) -> DocumentResult<Self> {
        let read = crate::reading::read(bytes, format, name)?;
        let mut doc = Self::from_cad(read.cad);
        doc.recovery = read.recovery;
        doc.undecoded = read.undecoded;
        Ok(doc)
    }

    /// Objects of the file this drawing was read from that the engine could
    /// not decode (a layout it does not know yet) and keeps verbatim, as
    /// `"ACDBASSOC2DCONSTRAINTGROUP (3E3)"`. A save in the drawing's own
    /// version writes them back unchanged; another format or version may
    /// not, and then the save asks first (ADR 0017 D5.3).
    pub fn undecoded_objects(&self) -> &[String] {
        &self.undecoded
    }

    /// What was wrong with the file this drawing was recovered from; `None`
    /// for a drawing read intact (or created, not read).
    pub fn recovery(&self) -> Option<&Recovery> {
        self.recovery.as_ref()
    }

    /// Reads a DXF drawing from memory.
    pub fn from_dxf_bytes(bytes: Vec<u8>) -> DocumentResult<Self> {
        Ok(Self::from_cad(
            DxfReader::from_reader(Cursor::new(bytes))?.read()?,
        ))
    }

    /// The drawing as DXF bytes. AutoCAD Architecture (AEC) records with no
    /// DXF form are left out by the engine (0.6.7); the safe save finds
    /// them missing and asks before losing them (ADR 0017 D5.3).
    pub fn to_dxf_bytes(&self) -> DocumentResult<Vec<u8>> {
        if let Some(saved) = self.with_current_scale() {
            return saved.to_dxf_bytes();
        }
        match self.with_front() {
            Some(cad) => Ok(DxfWriter::new(&cad).write_to_vec()?),
            None => Ok(DxfWriter::new(&self.cad).write_to_vec()?),
        }
    }

    /// The drawing as DWG bytes, in its own version.
    ///
    /// R12 (AC1009) exists only as DXF, so such a drawing is written as
    /// AutoCAD 2018 DWG (AC1032), as AutoCAD does; so is one of unknown
    /// version. The drawing itself keeps its version. (As DXF the codec writes
    /// an R12 drawing as R13, the oldest version whose structure matches what
    /// it emits.)
    ///
    /// Before 2004, a gradient is written as a solid, with what it was
    /// beside it ([`gradients_saved_solid`](Self::gradients_saved_solid)).
    ///
    /// Its AppInfo section names this program, once the application has
    /// named it ([`set_writer`](crate::set_writer)), whoever made the
    /// drawing: the file is saved by us (ADR 0045).
    pub fn to_dwg_bytes(&self) -> DocumentResult<Vec<u8>> {
        self.dwg_bytes(None)
    }

    /// [`to_dwg_bytes`](Self::to_dwg_bytes), keeping `thumbnail` as the
    /// file's preview in place of the one the drawing holds.
    fn dwg_bytes(&self, thumbnail: Option<&Thumbnail>) -> DocumentResult<Vec<u8>> {
        if let Some(saved) = self.with_current_scale() {
            return saved.dwg_bytes(thumbnail);
        }
        let old = matches!(self.cad.version, DxfVersion::AC1009 | DxfVersion::Unknown);
        let writer = crate::producer::writer();
        // Named ours when made or read: written as it is, no copy.
        let named = writer.is_none() || self.cad.app_info == writer;
        let front = self.with_front();
        let gradients = self.gradients_saved_solid() > 0;
        if !old && named && thumbnail.is_none() && front.is_none() && !gradients {
            return Ok(DwgWriter::write_to_vec(&self.cad)?);
        }
        // A cheap copy: entities are shared `Arc`s (see `snapshot`).
        let mut saved = front.unwrap_or_else(|| CadDocument::clone(&self.cad));
        if old {
            saved.version = DxfVersion::AC1032;
        }
        if gradients {
            crate::gradient_beside::put_beside(&mut saved);
        }
        if writer.is_some() {
            saved.app_info = writer;
        }
        if let Some(thumbnail) = thumbnail {
            saved.preview = Some(thumbnail.to_codec());
        }
        Ok(DwgWriter::write_to_vec(&saved)?)
    }

    /// Saves to `path` in the format its extension names.
    ///
    /// Safe save (ADR 0017 D5.2): the whole file is produced in memory and
    /// written next to the target under a temporary name; that file is read
    /// back and compared with this drawing
    /// ([`validate_roundtrip`](Self::validate_roundtrip)); only then is it
    /// renamed over `path`. If anything fails, an existing file at `path` is
    /// left untouched. A file that does not read back as the drawing is
    /// [`DocumentError::NotVerified`], and what was written is kept beside
    /// the target as `<name>.unverified.<ext>`, so no work is lost.
    ///
    /// No silent loss (ADR 0017 D5.3): if the file holds less of anything
    /// than the drawing ([`losses_in`](Self::losses_in), less the engine's
    /// own defaults an old version cannot hold), nothing is replaced
    /// and the error is [`DocumentError::Lossy`];
    /// [`save_accepting`](Self::save_accepting) saves anyway.
    pub fn save(&self, path: impl AsRef<Path>) -> DocumentResult<()> {
        self.save_accepting(path, |_| false)
    }

    /// Like [`save`](Self::save), but the losses `accepted` says yes to do
    /// not stop it: the user agreed to lose them.
    pub fn save_accepting(
        &self,
        path: impl AsRef<Path>,
        accepted: impl Fn(&Loss) -> bool,
    ) -> DocumentResult<()> {
        self.save_with_thumbnail(path, accepted, None)
    }

    /// Like [`save_accepting`](Self::save_accepting), a DWG keeping
    /// `thumbnail` as its preview (ADR 0063 D5), drawn by the application
    /// in [`thumbnail_format`](Self::thumbnail_format); a DXF keeps none.
    /// Without one, the preview the drawing holds is kept.
    pub fn save_with_thumbnail(
        &self,
        path: impl AsRef<Path>,
        accepted: impl Fn(&Loss) -> bool,
        thumbnail: Option<&Thumbnail>,
    ) -> DocumentResult<()> {
        let path = path.as_ref();
        let format = format_of(path)?;
        #[allow(unused_mut)] // changed only by the tests' fault injection
        let mut bytes = match format {
            FileFormat::Dwg => self.dwg_bytes(thumbnail)?,
            FileFormat::Dxf => self.to_dxf_bytes()?,
        };
        #[cfg(any(test, feature = "test-support"))]
        crate::verify::fault::apply(&mut bytes);
        let temp = temp_path(path);
        let io_error = |e: std::io::Error| DocumentError::Io {
            path: path.to_path_buf(),
            message: e.to_string(),
        };
        fs::write(&temp, bytes).map_err(io_error)?;
        let differences = match self.read_written(&temp, format) {
            Ok(written) => {
                let differences = self.validate_roundtrip(&written);
                let losses: Vec<Loss> = self
                    .save_losses(&written, format)
                    .into_iter()
                    .filter(|loss| !accepted(loss))
                    .collect();
                if differences.is_empty() && !losses.is_empty() {
                    let _ = fs::remove_file(&temp);
                    return Err(DocumentError::Lossy {
                        path: path.to_path_buf(),
                        losses,
                    });
                }
                differences
            }
            Err(problem) => vec![problem],
        };
        if !differences.is_empty() {
            let unverified = unverified_path(path);
            let kept = match fs::rename(&temp, &unverified) {
                Ok(()) => Some(unverified),
                Err(_) => {
                    let _ = fs::remove_file(&temp);
                    None
                }
            };
            return Err(DocumentError::NotVerified {
                path: path.to_path_buf(),
                kept,
                differences,
            });
        }
        fs::rename(&temp, path).map_err(|e| {
            let _ = fs::remove_file(&temp);
            io_error(e)
        })
    }

    /// Reads back a file just written; it must read clean.
    fn read_written(&self, file: &Path, format: FileFormat) -> Result<Self, String> {
        let bytes = fs::read(file).map_err(|e| format!("the written file cannot be read: {e}"))?;
        match crate::reading::read(bytes, format, file) {
            Err(e) => Err(format!("the written file cannot be read: {e}")),
            Ok(read) => match read.recovery {
                Some(recovery) => Err(format!(
                    "the written file reads as damaged: {}",
                    recovery.problems().join("; ")
                )),
                None => Ok(Self::from_cad(read.cad)),
            },
        }
    }

    /// An independent copy of the drawing as it is now, for long reads
    /// (saving, autosave) away from the live document (ADR 0011, D3.10).
    ///
    /// Cheap: entities are shared `Arc`s, so the copy costs one counter bump
    /// per entity plus the tables, and later edits of either side copy only
    /// what they touch. Taken mid-change it holds the edits made so far,
    /// without the recording.
    pub fn snapshot(&self) -> Self {
        Self {
            cad: Box::new(CadDocument::clone(&self.cad)),
            model: self.model.clone(),
            recording: None,
            recovery: self.recovery.clone(),
            undecoded: self.undecoded.clone(),
            wireframes: crate::solid::WireframeCache::default(),
            meshes: crate::solid::MeshCache::default(),
            producer: self.producer.clone(),
            producer_name: self.producer_name.clone(),
            calculation: self.calculation.clone(),
            associativity: self.associativity.clone(),
            block_tables: self.block_tables.clone(),
            block_formulas: self.block_formulas.clone(),
            front: self.front,
            entered: self.entered,
        }
    }

    /// The drawing's insertion units, as DWG's INSUNITS code (0
    /// unitless, 4 millimeters, 6 meters…): a new block's units by default
    /// (ADR 0023 D2a).
    pub fn insertion_units(&self) -> i16 {
        self.cad.header.insertion_units
    }

    /// How many decimals the drawing shows of a length (LUPREC, 0 to 8 as
    /// AutoCAD keeps it): the precision of what is written for other CAD
    /// applications, such as MASSPROP's report file.
    pub fn linear_precision(&self) -> u8 {
        u8::try_from(self.cad.header.linear_unit_precision.clamp(0, 8)).unwrap_or(4)
    }

    /// Whether the drawing is plainly imperial: MEASUREMENT 0 and its
    /// INSUNITS an imperial unit (inches, feet, miles, microinches, mils,
    /// yards, US survey ones). Linetypes in millimetres are then loaded in
    /// inches, as AutoCAD loads acad.lin rather than acadiso.lin. A drawing
    /// without units, as a new one here, is not (maintainer, 2026-11-29).
    pub fn is_imperial(&self) -> bool {
        let header = &self.cad.header;
        header.measurement == 0 && crate::unit_length::is_imperial(header.insertion_units)
    }

    /// The drawing's global linetype scale (LTSCALE), by which every
    /// linetype pattern is multiplied, with each entity's own scale
    /// (CELTSCALE when it was drawn); 1 when the file holds no usable one.
    pub fn global_linetype_scale(&self) -> f64 {
        let scale = self.cad.header.linetype_scale;
        if scale.is_finite() && scale > 0.0 {
            scale
        } else {
            1.0
        }
    }

    /// Sets the drawing's global linetype scale (LTSCALE): a finite number
    /// greater than zero, else nothing changes.
    pub fn set_global_linetype_scale(&mut self, scale: f64) -> DocumentResult<()> {
        if !(scale.is_finite() && scale > 0.0) {
            return Err(DocumentError::InvalidLinetypeScale(scale));
        }
        if self.cad.header.linetype_scale != scale {
            // The header is structure: undo brings it back from a snapshot.
            self.touch_structure();
            self.cad.header.linetype_scale = scale;
            self.note_document();
        }
        Ok(())
    }

    /// File-format version code of the drawing, e.g. `"AC1032"` (R2018).
    pub fn version_code(&self) -> String {
        format!("{:?}", self.cad.version)
    }

    /// Number of entities in the drawing (all spaces, all types).
    pub fn entity_count(&self) -> usize {
        self.cad.entity_count()
    }

    /// Number of entities in model space, counted without reading them.
    pub fn model_entity_count(&self) -> usize {
        self.cad.model_space_entities().count()
    }

    /// The codec document, for the other modules of this crate only.
    pub(crate) fn cad(&self) -> &CadDocument {
        &self.cad
    }

    /// Mutable codec document, for the other modules of this crate only.
    pub(crate) fn cad_mut(&mut self) -> &mut CadDocument {
        &mut self.cad
    }
}

impl Default for Document {
    fn default() -> Self {
        Self::new()
    }
}

fn format_of(path: &Path) -> DocumentResult<FileFormat> {
    FileFormat::from_path(path).ok_or_else(|| DocumentError::UnsupportedFormat {
        path: path.to_path_buf(),
    })
}

/// `plano.dwg` → `plano.dwg.arqstudiocad-tmp`, in the same folder so the final
/// rename stays on one file system.
fn temp_path(path: &Path) -> PathBuf {
    let mut name = path.file_name().unwrap_or_default().to_os_string();
    name.push(".arqstudiocad-tmp");
    path.with_file_name(name)
}

/// `plano.dwg` → `plano.unverified.dwg`: where a written file that failed
/// its check is kept, still openable by its extension.
pub(crate) fn unverified_path(path: &Path) -> PathBuf {
    let mut name = path.file_stem().unwrap_or_default().to_os_string();
    name.push(".unverified");
    if let Some(ext) = path.extension() {
        name.push(".");
        name.push(ext);
    }
    path.with_file_name(name)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Layer;
    use acadrust::{EntityType, Line};

    /// A drawing with two lines, built through the codec until the entity
    /// API exists (step 3.2).
    fn sample() -> Document {
        let mut doc = Document::new();
        for (x0, y0, x1, y1) in [
            (0.0, 0.0, 10.0, 0.0),
            (500_000.0, 9_977_000.0, 500_010.0, 9_977_005.0),
        ] {
            doc.cad_mut()
                .add_entity(EntityType::Line(Line::from_coords(
                    x0, y0, 0.0, x1, y1, 0.0,
                )))
                .unwrap();
        }
        doc
    }

    /// An R12 DXF as old programs write it: layers without handles.
    const R12_WITHOUT_HANDLES: &str = "0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n0\nENDSEC\n\
        0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLAYER\n70\n2\n\
        0\nLAYER\n2\n0\n70\n0\n62\n7\n6\nCONTINUOUS\n\
        0\nLAYER\n2\nMUROS\n70\n0\n62\n1\n6\nCONTINUOUS\n\
        0\nENDTAB\n0\nENDSEC\n\
        0\nSECTION\n2\nENTITIES\n0\nLINE\n8\nMUROS\n10\n0.0\n20\n0.0\n30\n0.0\n11\n5.0\n21\n0.0\n31\n0.0\n\
        0\nENDSEC\n0\nEOF\n";

    #[test]
    fn layers_without_handles_get_stable_ids() {
        let dir = tempfile::tempdir().unwrap();
        let doc = Document::from_dxf_bytes(R12_WITHOUT_HANDLES.as_bytes().to_vec()).unwrap();
        let ids: Vec<u64> = doc.layers().iter().map(Layer::id).collect();
        assert_eq!(ids.len(), 2);
        assert!(ids.iter().all(|&id| id != 0), "{ids:?}");
        assert_ne!(ids[0], ids[1]);
        let walls = doc.layer_by_name("MUROS").unwrap().id();
        assert_eq!(doc.layer(walls).unwrap().name(), "MUROS");
        for name in ["back.dxf", "back.dwg"] {
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let back = Document::open(&path).unwrap();
            assert_eq!(back.layer_by_name("MUROS").unwrap().id(), walls, "{name}");
        }
        let new = Document::new();
        assert_ne!(new.layer_by_name("0").unwrap().id(), 0, "a new drawing");
    }

    #[test]
    fn an_r12_drawing_is_saved_as_dwg_2018() {
        let dir = tempfile::tempdir().unwrap();
        let doc = Document::from_dxf_bytes(R12_WITHOUT_HANDLES.as_bytes().to_vec()).unwrap();
        assert_eq!(doc.version_code(), "AC1009");
        let dwg = dir.path().join("casa.dwg");
        doc.save(&dwg).unwrap();
        let back = Document::open(&dwg).unwrap();
        assert_eq!(back.version_code(), "AC1032");
        assert_eq!(back.entities().len(), 1);
        assert_eq!(back.entities()[0].layer(), "MUROS");
        assert_eq!(
            back.layer_by_name("MUROS").unwrap().color(),
            crate::Color::Index(1)
        );
        // The drawing keeps its own version; as DXF the codec writes R13, the
        // oldest version matching the structure it emits (its issue #68).
        assert_eq!(doc.version_code(), "AC1009");
        let dxf = dir.path().join("casa.dxf");
        doc.save(&dxf).unwrap();
        assert_eq!(Document::open(&dxf).unwrap().version_code(), "AC1012");
    }

    #[test]
    fn model_entity_count_counts_model_space_only() {
        let doc = sample();
        assert_eq!(doc.model_entity_count(), 2);
        assert_eq!(doc.model_entity_count(), doc.entities().len());
        // A block's own entities are not in model space.
        let with_block = Document::from_dxf_bytes(
            "0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n8\n0\n2\nB\n70\n0\n10\n0\n20\n0\n30\n0\n3\nB\n\
             0\nLINE\n8\n0\n10\n0\n20\n0\n30\n0\n11\n1\n21\n0\n31\n0\n0\nENDBLK\n8\n0\n0\nENDSEC\n\
             0\nSECTION\n2\nENTITIES\n0\nINSERT\n8\n0\n2\nB\n10\n0\n20\n0\n30\n0\n0\nENDSEC\n0\nEOF\n"
                .as_bytes()
                .to_vec(),
        )
        .unwrap();
        assert_eq!(
            with_block.model_entity_count(),
            1,
            "the INSERT, not the LINE inside"
        );
    }

    #[test]
    fn new_document_is_empty() {
        let doc = Document::new();
        assert_eq!(doc.entity_count(), 0);
        assert!(doc.version_code().starts_with("AC"));
    }

    #[test]
    fn dxf_round_trip_in_memory() {
        let bytes = sample().to_dxf_bytes().unwrap();
        let back = Document::from_dxf_bytes(bytes).unwrap();
        assert_eq!(back.entity_count(), 2);
    }

    #[test]
    fn save_and_open_both_formats() {
        let dir = tempfile::tempdir().unwrap();
        let doc = sample();
        for name in ["plano.dwg", "plano.dxf", "PLANO2.DWG"] {
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let back = Document::open(&path).unwrap();
            assert_eq!(back.entity_count(), 2, "{name}");
            assert_eq!(back.version_code(), doc.version_code(), "{name}");
        }
        // Safe save leaves no temporary file behind.
        let leftovers: Vec<_> = fs::read_dir(dir.path())
            .unwrap()
            .filter_map(Result::ok)
            .filter(|e| e.file_name().to_string_lossy().ends_with("-tmp"))
            .collect();
        assert!(leftovers.is_empty());
    }

    #[test]
    fn save_overwrites_an_existing_file() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("plano.dxf");
        Document::new().save(&path).unwrap();
        sample().save(&path).unwrap();
        assert_eq!(Document::open(&path).unwrap().entity_count(), 2);
    }

    #[test]
    fn unsupported_missing_and_corrupt_files_are_errors() {
        let dir = tempfile::tempdir().unwrap();
        let pdf = dir.path().join("plano.pdf");
        assert!(matches!(
            Document::open(&pdf),
            Err(DocumentError::UnsupportedFormat { .. })
        ));
        assert!(matches!(
            Document::new().save(&pdf),
            Err(DocumentError::UnsupportedFormat { .. })
        ));
        let missing = dir.path().join("no-existe.dwg");
        assert!(matches!(
            Document::open(&missing),
            Err(DocumentError::Io { .. })
        ));
        for name in ["roto.dwg", "roto.dxf"] {
            let path = dir.path().join(name);
            fs::write(&path, b"this is not a drawing").unwrap();
            assert!(
                Document::open(&path).is_err(),
                "{name} must be rejected, not panic"
            );
        }
    }

    #[test]
    fn a_snapshot_is_independent_of_the_live_document() {
        use arq_geometry::{Line as Line2, Point2};

        let mut doc = sample();
        let first = doc.entities()[0].id();
        let snap = doc.snapshot();
        let plan = |x: f64| {
            let p = |x, y| Point2::new(x, y).unwrap();
            crate::PlanGeometry::new(Line2::new(p(x, 0.0), p(x, 1.0)).unwrap().into())
        };
        let zero = doc.layer_by_name("0").unwrap().id();

        doc.set_plan_geometry(first, plan(7.0)).unwrap();
        doc.add_entity(plan(9.0), zero).unwrap();
        doc.create_layer("NUEVA").unwrap();
        assert_eq!(snap.entities(), sample().entities(), "edits stay out");
        assert!(snap.layer_by_name("NUEVA").is_none());

        // The other way round: editing the snapshot leaves the live one alone.
        let mut snap = snap;
        let live = doc.entities();
        snap.delete_entity(first).unwrap();
        assert_eq!(doc.entities(), live);
    }

    #[test]
    fn a_snapshot_taken_mid_change_has_its_own_history() {
        let mut doc = sample();
        doc.begin_change().unwrap();
        doc.create_layer("A").unwrap();
        let mut snap = doc.snapshot();
        assert!(!snap.is_recording());
        assert!(snap.layer_by_name("A").is_some(), "edits so far");
        doc.rollback_change().unwrap();
        assert!(doc.layer_by_name("A").is_none());
        assert!(snap.layer_by_name("A").is_some());
        snap.begin_change().unwrap();
        snap.commit_change().unwrap();
    }
}
