//! Errors of the document layer. Codec errors are converted here and never
//! leave this crate (ADR 0008).

use std::fmt;
use std::path::PathBuf;

/// Why a document operation failed.
#[derive(Clone, Debug, PartialEq)]
#[non_exhaustive]
pub enum DocumentError {
    /// Reading or writing a file failed at the operating-system level.
    Io {
        /// The file involved.
        path: PathBuf,
        /// What the operating system reported.
        message: String,
    },
    /// The file extension is not one we read or write (`.dwg`, `.dwt`, `.dxf`).
    UnsupportedFormat {
        /// The file involved.
        path: PathBuf,
    },
    /// The DWG/DXF engine could not read or write the drawing.
    Codec(String),
    /// Not saved: the file written did not read back as the drawing
    /// (ADR 0017 D5.2). The target is untouched; what was written is kept
    /// beside it, if that was possible.
    NotVerified {
        /// The file that was to be saved.
        path: PathBuf,
        /// Where what was written is kept (`<name>.unverified.<ext>`).
        kept: Option<PathBuf>,
        /// How it differed, at least one line.
        differences: Vec<String>,
    },
    /// Not saved: the file would hold less than the drawing, data its format
    /// or version cannot keep (ADR 0017 D5.3). The target is untouched.
    Lossy {
        /// The file that was to be saved.
        path: PathBuf,
        /// What would be lost, at least one.
        losses: Vec<crate::inventory::Loss>,
    },
    /// The file is damaged and no drawing data could be recovered from it
    /// (ADR 0017 D5.1).
    Damaged {
        /// The file involved.
        path: PathBuf,
        /// What the reader found wrong, at least one line.
        problems: Vec<String>,
    },
    /// No entity has this id.
    EntityNotFound(u64),
    /// The entity exists but its geometry cannot be edited yet: an
    /// unsupported type, or drawn out of plan (ADR 0011, D3.3–D3.4).
    NotEditable {
        /// The entity.
        id: u64,
        /// Its DXF type name, e.g. `"TEXT"`.
        kind: &'static str,
    },
    /// New geometry of a different kind than the entity (a LINE cannot
    /// become a CIRCLE: that is a delete plus a create).
    KindMismatch {
        /// The entity.
        id: u64,
        /// Its DXF type name.
        kind: &'static str,
    },
    /// A vertex index is outside a lightweight polyline's vertices.
    InvalidVertexIndex {
        /// The polyline entity.
        id: u64,
        /// The requested zero-based vertex.
        index: usize,
    },
    /// An operation cannot be completed without losing unsupported data.
    UnsupportedOperation(String),
    /// A block name, scale or rotation BLOCK or INSERT cannot use, or a
    /// block that does not exist (ADR 0023).
    InvalidBlockName(String),
    /// Block data or a currency register that cannot be written, or that
    /// a drawing holds and does not read (ADR 0027).
    InvalidBlockData(String),
    /// A text value that cannot be written (ADR 0022): an empty or
    /// multiline single-line text, or a height that is not positive.
    InvalidText(&'static str),
    /// No layer has this name.
    LayerNotFound(String),
    /// No layer has this id.
    LayerIdNotFound(u64),
    /// A layer with this name already exists (names ignore case).
    LayerExists(String),
    /// Not a valid layer name (empty, too long, surrounding spaces, or one
    /// of `< > / \ " : ; ? * | , = `` and control characters).
    InvalidName(String),
    /// A plot style table's name that no file can have (ADR 0074).
    InvalidTableName(String),
    /// Layers "0" and "Defpoints" and external-reference layers cannot be
    /// renamed or deleted; the current layer cannot be deleted.
    ProtectedLayer(String),
    /// No tiled viewport of the drawing has this identity (ADR 0052).
    ViewportNotFound(u64),
    /// No layout of the drawing has this identity (ADR 0072).
    LayoutNotFound(u64),
    /// No named view of model space has this name (ADR 0051).
    ViewNotFound(String),
    /// A named view with this name already exists (names ignore case).
    ViewExists(String),
    /// Not a valid view name: the rules of a layer's name.
    InvalidViewName(String),
    /// The layer still has entities, so it cannot be deleted.
    LayerInUse(String),
    /// No text style has this name (names ignore case).
    TextStyleNotFound(String),
    /// A text style with this name already exists (names ignore case).
    TextStyleExists(String),
    /// "Standard" and external styles cannot be renamed or deleted, nor
    /// changed when external; the current style cannot be deleted.
    ProtectedTextStyle(String),
    /// No table style has this name (names ignore case).
    TableStyleNotFound(String),
    /// A table style with this name already exists (names ignore case).
    TableStyleExists(String),
    /// Standard cannot be renamed or deleted; the current table style cannot
    /// be deleted.
    ProtectedTableStyle(String),
    /// A table is in the table style, so it cannot be deleted.
    TableStyleInUse(String),
    /// A text, attribute or dimension style uses the text style, so it
    /// cannot be deleted.
    TextStyleInUse(String),
    /// No dimension style has this name (names ignore case).
    DimensionStyleNotFound(String),
    /// A dimension style with this name already exists (names ignore case).
    DimensionStyleExists(String),
    /// "Standard" and external styles cannot be renamed or deleted; the
    /// current style cannot be deleted.
    ProtectedDimensionStyle(String),
    /// A dimension, leader or tolerance uses the dimension style, so it
    /// cannot be deleted.
    DimensionStyleInUse(String),
    /// A layer's own color must be an ACI index or RGB, not ByLayer/ByBlock.
    InvalidLayerColor,
    /// A layer linetype is not loaded in the drawing or is an entity-only mode.
    InvalidLayerLinetype(String),
    /// A layer lineweight is not `Default` or an AutoCAD standard value in mm.
    InvalidLayerLineWeight(String),
    /// A layer transparency is outside AutoCAD's 0-to-90 percent range.
    InvalidLayerTransparency(u8),
    /// A layer description exceeds 256 Unicode characters.
    InvalidLayerDescription,
    /// An entity's linetype must be ByLayer, ByBlock or one loaded in the drawing.
    InvalidLinetype(String),
    /// A linetype scale must be a finite number greater than zero.
    InvalidLinetypeScale(f64),
    /// PDMODE is 0 to 4, plus 32, 64 or 96 (ADR 0066 D1).
    InvalidPointMode(i16),
    /// PDSIZE must be a finite number.
    InvalidPointSize(f64),
    /// DIVIDE's number of segments is 2 to 32767, as AutoCAD's.
    InvalidSegmentCount(usize),
    /// MEASURE's length is a finite number greater than zero, making at
    /// most 32767 marks.
    InvalidSegmentLength(f64),
    /// BOUNDARY found no closed loop around a point picked.
    NoBoundary,
    /// The current color (CECOLOR) is ByLayer, ByBlock, an ACI index or
    /// RGB, never no color.
    InvalidCurrentColor,
    /// An entity's lineweight, or the current one (CELWEIGHT), is not
    /// `ByLayer`, `ByBlock`, `Default` or an AutoCAD standard value in mm.
    InvalidLineWeight(String),
    /// An ACI color index must be 1 to 255 (0 means ByBlock).
    InvalidColorIndex(u8),
    /// A frozen layer cannot be the current layer.
    FrozenLayer(String),
    /// A change is already being recorded (or undo/redo was asked during one).
    ChangeInProgress,
    /// Commit or rollback without a change being recorded.
    NoChangeInProgress,
    /// A geometric value is invalid.
    Geometry(arq_geometry::GeometryError),
    /// An associative dependent could not be regenerated (ADR 0056 D2):
    /// the operation that changed what it depends on fails whole.
    Regeneration {
        /// The dependent.
        id: u64,
        /// What its evaluator said.
        reason: String,
    },
}

impl From<arq_geometry::GeometryError> for DocumentError {
    fn from(e: arq_geometry::GeometryError) -> Self {
        Self::Geometry(e)
    }
}

impl fmt::Display for DocumentError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io { path, message } => write!(f, "{}: {message}", path.display()),
            Self::UnsupportedFormat { path } => {
                write!(
                    f,
                    "{}: only .dwg, .dwt and .dxf files are supported",
                    path.display()
                )
            }
            Self::Codec(message) => write!(f, "drawing could not be processed: {message}"),
            Self::NotVerified {
                path,
                kept,
                differences,
            } => {
                write!(
                    f,
                    "{}: not saved, the written file does not read back as the drawing ({});                      the original is unchanged",
                    path.display(),
                    differences.join("; ")
                )?;
                match kept {
                    Some(kept) => write!(f, "; what was written is kept as {}", kept.display()),
                    None => Ok(()),
                }
            }
            Self::Lossy { path, losses } => write!(
                f,
                "{}: not saved, the file would lose data ({}); the original is unchanged",
                path.display(),
                crate::inventory::describe(losses)
            ),
            Self::Damaged { path, problems } => write!(
                f,
                "{}: the file is damaged and no drawing could be recovered from it: {}",
                path.display(),
                problems.join("; ")
            ),
            Self::EntityNotFound(id) => write!(f, "no entity with id {id}"),
            Self::NotEditable { id, kind } => {
                write!(f, "entity {id} ({kind}) cannot be edited yet")
            }
            Self::KindMismatch { id, kind } => {
                write!(
                    f,
                    "entity {id} is a {kind}; its geometry cannot change kind"
                )
            }
            Self::InvalidVertexIndex { id, index } => {
                write!(f, "polyline {id} has no vertex {index}")
            }
            Self::UnsupportedOperation(message) => write!(f, "{message}"),
            Self::Regeneration { id, reason } => {
                write!(f, "entity {id} could not be regenerated: {reason}")
            }
            Self::InvalidText(why) => write!(f, "{why}"),
            Self::InvalidBlockName(why) => write!(f, "{why}"),
            Self::InvalidBlockData(why) => write!(f, "{why}"),
            Self::LayerNotFound(name) => write!(f, "no layer named {name:?}"),
            Self::LayerIdNotFound(id) => write!(f, "no layer with id {id}"),
            Self::LayerExists(name) => write!(f, "a layer named {name:?} already exists"),
            Self::InvalidName(name) => write!(f, "{name:?} is not a valid layer name"),
            Self::InvalidTableName(name) => {
                write!(f, "{name:?} is not the name of a plot style table")
            }
            Self::ProtectedLayer(name) => write!(f, "layer {name:?} cannot be changed that way"),
            Self::ViewportNotFound(id) => write!(f, "no viewport {id}"),
            Self::LayoutNotFound(id) => write!(f, "no layout {id}"),
            Self::ViewNotFound(name) => write!(f, "no view named {name:?}"),
            Self::ViewExists(name) => write!(f, "a view named {name:?} already exists"),
            Self::InvalidViewName(name) => write!(f, "{name:?} is not a valid view name"),
            Self::TextStyleNotFound(name) => write!(f, "no text style named {name:?}"),
            Self::TableStyleNotFound(name) => write!(f, "no table style named {name:?}"),
            Self::TableStyleExists(name) => {
                write!(f, "a table style named {name:?} already exists")
            }
            Self::ProtectedTableStyle(name) => {
                write!(f, "table style {name:?} cannot be changed that way")
            }
            Self::TableStyleInUse(name) => {
                write!(f, "table style {name:?} is in use and cannot be deleted")
            }
            Self::TextStyleExists(name) => {
                write!(f, "a text style named {name:?} already exists")
            }
            Self::ProtectedTextStyle(name) => {
                write!(f, "text style {name:?} cannot be changed that way")
            }
            Self::TextStyleInUse(name) => {
                write!(f, "text style {name:?} is in use and cannot be deleted")
            }
            Self::DimensionStyleNotFound(name) => {
                write!(f, "no dimension style named {name:?}")
            }
            Self::DimensionStyleExists(name) => {
                write!(f, "a dimension style named {name:?} already exists")
            }
            Self::ProtectedDimensionStyle(name) => {
                write!(f, "dimension style {name:?} cannot be changed that way")
            }
            Self::DimensionStyleInUse(name) => {
                write!(
                    f,
                    "dimension style {name:?} is in use and cannot be deleted"
                )
            }
            Self::LayerInUse(name) => write!(f, "layer {name:?} still has entities"),
            Self::InvalidLayerColor => {
                write!(f, "a layer color must be a color index or RGB")
            }
            Self::InvalidLayerLinetype(name) => {
                write!(f, "linetype {name:?} is not loaded in this drawing")
            }
            Self::InvalidLayerLineWeight(value) => {
                write!(f, "invalid layer lineweight {value:?}")
            }
            Self::InvalidLayerTransparency(value) => {
                write!(f, "invalid layer transparency {value}%")
            }
            Self::InvalidLayerDescription => {
                write!(f, "layer description must not exceed 256 characters")
            }
            Self::InvalidLinetype(name) => {
                write!(f, "linetype {name:?} is not loaded in the drawing")
            }
            Self::InvalidLinetypeScale(value) => {
                write!(f, "linetype scale {value} is not a number greater than 0")
            }
            Self::InvalidPointMode(mode) => {
                write!(f, "point mode {mode} is not 0 to 4, plus 32, 64 or 96")
            }
            Self::InvalidPointSize(size) => write!(f, "point size {size} is not a number"),
            Self::InvalidSegmentCount(count) => {
                write!(f, "the number of segments {count} is not 2 to 32767")
            }
            Self::InvalidSegmentLength(length) => write!(
                f,
                "the segment length {length} is not greater than zero or makes over 32767 marks"
            ),
            Self::NoBoundary => write!(f, "no closed boundary goes round the point"),
            Self::InvalidCurrentColor => {
                write!(
                    f,
                    "the current color must be ByLayer, ByBlock, an index or RGB"
                )
            }
            Self::InvalidLineWeight(value) => write!(f, "invalid lineweight {value:?}"),
            Self::InvalidColorIndex(i) => {
                write!(f, "color index {i} is not 1 to 255 (0 means ByBlock)")
            }
            Self::FrozenLayer(name) => write!(f, "layer {name:?} is frozen"),
            Self::ChangeInProgress => write!(f, "a change is already in progress"),
            Self::NoChangeInProgress => write!(f, "no change is in progress"),
            Self::Geometry(e) => write!(f, "{e}"),
        }
    }
}

impl std::error::Error for DocumentError {}

impl From<acadrust::DxfError> for DocumentError {
    fn from(e: acadrust::DxfError) -> Self {
        Self::Codec(e.to_string())
    }
}

/// Shorthand for document results.
pub type DocumentResult<T> = Result<T, DocumentError>;
