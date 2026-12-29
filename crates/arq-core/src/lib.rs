//! Core facade of ArqStudioCAD: operations, transactions, undo/redo and queries.
//!
//! Must build and pass its tests without Python, Qt or a graphics system.
//! Decisions are in [ADR 0011].
//!
//! # Rules
//!
//! - Every operation is **one transaction**: one undo step, or, when it
//!   fails, no change at all. A group makes one step of a command's
//!   operations and is rolled back as a whole on failure.
//! - Every change returns a [`CadChangeSet`]: entities and layers created,
//!   modified and deleted, and whether a document setting changed.
//! - Ids are DWG handles: stable across save and open, never reused.
//! - LINE, CIRCLE and ARC drawn in plan are geometry-editable; lightweight
//!   polylines support transactional per-vertex edits; other entity kinds are
//!   kept as read and can be erased.
//! - Entities on a locked layer cannot be modified or erased.
//!
//! # Map
//!
//! | Need | Use |
//! |---|---|
//! | Open documents, one lock each | [`CadApplication`] |
//! | One drawing with its history | [`CadDocument`] |
//! | Draw, erase, move, rotate, scale, mirror, change properties | [`CadDocument`] operations |
//! | Layers | [`CadDocument::create_layer`] and the `set_layer_*` operations |
//! | Undo, redo, groups | [`CadDocument::undo`], [`CadDocument::begin_group`] |
//! | Extents and window queries | [`CadDocument::bounds`], [`CadDocument::query_entities`] |
//! | Reading the drawing | [`CadDocument::document`] → [`Document`], [`Entity`], [`Layer`] |
//! | Saving away from the lock | [`CadDocument::snapshot`] → [`Snapshot`] |
//! | Errors | [`CadError`] |
//!
//! # Example
//!
//! ```
//! use arq_core::{CadApplication, Color};
//! use arq_geometry::{Point2, Vector2};
//!
//! let p = |x, y| Point2::new(x, y);
//! let app = CadApplication::new();
//! let id = app.create_document("Plano1");
//!
//! app.edit(id, |cad| {
//!     let (walls, _) = cad.create_layer("A-MUROS")?;
//!     cad.set_current_layer(walls)?;
//!
//!     // A command: two walls, undone as one step.
//!     cad.begin_group("WALLS");
//!     let (a, _) = cad.add_line(p(0.0, 0.0)?, p(10.0, 0.0)?)?;
//!     let (b, _) = cad.add_line(p(10.0, 0.0)?, p(10.0, 8.0)?)?;
//!     let changes = cad.end_group()?;
//!     assert_eq!(changes.created(), [a, b]);
//!
//!     cad.move_entities(&[a, b], Vector2::new(5.0, 0.0)?)?;
//!     cad.set_entity_color(&[a], Color::Index(1))?;
//!     assert_eq!(cad.query_entities(arq_geometry::Bounds2::new(p(14.0, 7.0)?, p(16.0, 9.0)?)), [b]);
//!
//!     cad.undo()?; // the color
//!     cad.undo()?; // the move
//!     cad.undo()?; // both walls at once
//!     assert!(cad.document().entities().is_empty());
//!     Ok(())
//! })?;
//! # Ok::<(), Box<dyn std::error::Error>>(())
//! ```
//!
//! [ADR 0011]: https://github.com/3djlchb/arqstudiocad/blob/main/docs/architecture/adr/0011-document-model-and-transactions.md

mod annotation;
mod app;
mod error;
mod history;
mod object_scales;
mod operations;
mod queries;
mod scale_places;
mod spatial_index;

pub use app::{CadApplication, DocumentId};
pub use arq_document::ChangeSet as CadChangeSet;
pub use arq_document::SheetKind;
pub use arq_document::TextStyle;
pub use arq_document::{
    AngleKind, AngleType, BoundaryKind, Combination, Combined, Extruded, FULL_DIGITS, GridSnap,
    IsoPlane, KeptView, LAST_INSERTION_UNITS, LengthType, LightingUnits, MOST_GRID_MAJOR,
    MOST_PRECISION, NamedView, Precision, Producer, ProfileError, Regions, Revolved, TiledViewport,
    TrackCurve, Unextruded, Units, Unrevolved, Unwritable, ViewportLayout, pick_among,
    select_among, set_writer, text_strokes,
};
pub use arq_document::{
    AngularDimensionSpec, AngularMeasured, ChainedDimensionSpec, DIMENSION_ARROWS, DimensionAnchor,
    DimensionProperties, DimensionProperty, DimensionSpec, RadialDimensionSpec,
};
pub use arq_document::{
    AnnotationSight, CurrentScale, HeldScale, ObjectScales, PlacesReset, ScalesChanged,
    ScalesThrough, ViewportAnnotations, view_axes,
};
pub use arq_document::{
    AreaFinder, AreaLoop, AreaSearch, FoundArea, HatchFill, HatchLook, HatchParts, LoopKind,
    distinct_areas,
};
pub use arq_document::{
    BlockColumn, BlockField, BlockGrouping, BlockOrder, BlockTable, BlockTableSpec, Costless,
    TiedCell,
};
pub use arq_document::{
    BlockData, BlockDefinition, BlockInfo, BlockObjects, ClashChoice, Color, Currencies, Currency,
    Document, DrawItem, Entity, EntityId, EntityStyle, FaceItem, Faces, FileFormat, GradientFill,
    Grip, GripKind, Layer, LayerId, LineStyle, LinetypeComplexContent, LinetypeComplexDefinition,
    LinetypeDefinition, LinetypeRotationMode, Lineweight, LineweightSetting,
    MAX_TRANSPARENCY_PERCENT, MassProperties, MatchSettings, MeasureError, Money, PlanGeometry,
    PolylineStyle, RunPart, SecondMoments, Shaded, Shape, SolidMeasures, SpaceConic, SpaceItem,
    SpacePath, TextData, Transparency, TransparencySetting, Unmeasured, join_run,
};
pub use arq_document::{
    Brought, GivenSetup, LayerLook, LayerLooks, Layout, LayoutId, LayoutViewport, NewViewport,
    PAPERS, Page, PageSetup, Paper, Sight, Space, UsualScale, ViewportChange, ViewportEdge,
    paper_of,
};
pub use arq_document::{Calculation, KnownBlock, table_functions};
pub use arq_document::{
    CellBorders, CellBox, CellClip, CellFormat, CellFunction, CellHold, CellList, CellLocks,
    CellSide, CellSums, CellText, CellsLook, Emphasis, Fitting, Flow, MergeHow, NumberFormat,
    NumberKind, Over, Subtotals, TableEdit, TableGrid, TableHold, TextList, TotalRows,
};
pub use arq_document::{
    CellOut, CellStyleSettings, Held, RowKind, SampleCell, SampleRow, SampleRowKind, SheetCell,
    StyleBorder, TableExtras, TableSample, TableSheet, TableSpec, TableStyleSettings, TableWindow,
};
pub use arq_document::{CellRule, RuleChange, RuleProblem};
pub use arq_document::{
    DEFAULT_VIEW_FRACTION, Figure, MOST_MARKS, MarkWith, Marker, MarkerSize, figure,
};
pub use arq_document::{DependencyGraph, DependencyGraphError, DependencyNode};
pub use arq_document::{
    DesignFamily, DesignOptions, DesignRow, DesignThumb, TableDesign, TableLook,
};
pub use arq_document::{DimensionStyleSettings, SamplePart};
pub use arq_document::{
    DrawingPattern, PatternDefinition, PatternFile, PatternProblem, PatternProblemKind,
    parse_pattern_file, pattern_file_text,
};
pub use arq_document::{ListValue, ValueChange, ValueList};
pub use arq_document::{ListedScale, ScaleList, ScaleRow};
pub use arq_document::{PlotArea, PlotOffset, PlotPlacing, PlotScale};
pub use arq_document::{PlotEnd, PlotJoin, PlotLine, PlotStyleValue};
pub use arq_document::{PlotOptions, PlotPen, PlotStyleProblem, PlotStyleTable};
pub use arq_document::{Thumbnail, ThumbnailFormat};
pub use arq_document::{sample_scale, unit_millimetres, usual_scales_in};
pub use arq_geometry::snap::{SnapKind, SnapPoint};
pub use error::{CadError, CadResult};
pub use history::{CadDocument, Snapshot};
pub use operations::{Joined, Matched};
pub use scale_places::ResetCount;

/// Version of the CAD core, taken from the workspace version.
pub fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn version_matches_workspace() {
        assert_eq!(version(), "0.1.0");
    }
}
