//! Document model for ArqStudioCAD: entities, layers and blocks.
//!
//! The drawing has an own internal model (ADR 0018 D2: layers, the
//! current layer, LINE, CIRCLE, ARC, LWPOLYLINE, INSERT…) written through to
//! AcadRust's DWG database (ADR 0011, ADR 0017), which keeps everything the
//! model does not own; codec types never leave this crate. Both mirror DWG concepts
//! (handles, symbol tables, model/paper space) so DWG/DXF load and save
//! without lossy translation.
//!
//! Applications use it through `arq-core`, which adds transactions, undo and
//! the rules for editing; this crate is the drawing and its change
//! recording.
//!
//! | Need | Use |
//! |---|---|
//! | Open, save, snapshot a drawing | [`Document`], [`FileFormat`] |
//! | What survives a save (checked by every save) | [`Document::validate_roundtrip`] |
//! | Data a save would lose (stops it unless accepted) | [`Document::losses_in`] → [`Loss`], [`Document::save_accepting`] |
//! | Damaged files: recovered or refused | [`Document::recovery`] → [`Recovery`], [`DocumentError::Damaged`] |
//! | Hatch patterns: `.pat` files, and those a drawing's hatches have | [`parse_pattern_file`], [`Document::hatch_patterns`] → [`DrawingPattern`] |
//! | Plot style tables (`.ctb`): how each index color is plotted (ADR 0074) | [`PlotStyleTable`] → [`PlotPen`] |
//! | HATCH: the area around a point, or those some objects close, and what fills them | [`Document::area_finder`] → [`AreaFinder`], [`Document::areas_of`], [`Document::add_hatches`] → [`HatchLook`] |
//! | HATCHEDIT: a hatch filled in another way | [`Document::hatches_among`], [`Document::change_hatch`] ([`HatchParts`]) |
//! | HATCHEDIT: the boundary of a hatch, changed, split or made again; EXPLODE | [`Document::areas_of_hatch`], [`Document::change_hatch_area`], [`Document::separate_hatch`], [`Document::make_hatch_boundary`], [`Document::explode_hatch`] |
//! | Read entities | [`Document::entity`], [`Document::entities`] → [`Entity`] |
//! | Pick, window/crossing selection, object snaps | [`Document::pick`], [`Document::select_window`], [`Document::snap`] |
//! | Plan geometry of LINE, CIRCLE, ARC | [`PlanGeometry`] |
//! | The colors a drawing uses, counted | [`Document::used_colors`] → [`UsedColor`] |
//! | Layers | [`Document::layers`] → [`Layer`], [`Document::create_layer`]… |
//! | Layouts: their page, their viewports, the tab in front (ADR 0072) | [`Document::layouts`] → [`Layout`], [`Document::layout_viewports`] → [`LayoutViewport`], [`Document::space_in_front`] → [`Space`] |
//! | Annotation scales: the current one, a viewport's, how objects are seen at them (ADR 0073) | [`Document::current_annotation_scale`] → [`CurrentScale`], [`Document::viewport_annotations`] → [`ViewportAnnotations`], [`Document::model_sight`] → [`Sight`] |
//! | Block data and currencies for budgets | [`Document::block_data`] → [`BlockData`], [`Document::currencies`] → [`Currencies`] |
//! | The user's lists of values, for the block data's fields | [`Document::value_lists`] → [`ValueList`] |
//! | Record, undo and redo a change | [`Document::begin_change`] → [`Change`], [`ChangeSet`] |
//! | Associative dependents regenerated in each change (ADR 0056) | [`Document::set_evaluator`] → [`Evaluator`], [`Document::links`], [`Document::regenerate_dependents`] |
//! | Hatches that follow their boundary (ADR 0070 D6), and their copies | [`Document::is_hatch_associative`], [`Document::associate_copies`] |
//! | Check the own model against the engine | [`Document::check_model`] |
//! | Errors | [`DocumentError`] |

mod acis;
mod acis_write;
mod annotation;
mod annotation_edit;
mod anonymous_block;
mod associativity;
#[cfg(any(test, feature = "test-support"))]
mod associativity_support;
mod block_copy;
mod block_data;
mod block_editor;
mod block_table;
mod block_table_live;
mod blocks;
mod boundary;
mod cell_text;
mod change;
mod clipped;
mod combining;
mod current_style;
mod dependency_graph;
mod dimension_arrows;
mod dimension_assoc;
mod dimension_block;
mod dimension_chain;
mod dimension_edit;
mod dimension_properties;
mod dimension_style;
mod dimension_style_settings;
mod dimension_styles;
mod dimension_text;
mod dimensions;
mod divide;
mod document;
mod drawing;
mod drawing_patterns;
mod entities;
mod entity;
mod error;
mod extruding;
mod faces;
mod format;
mod formula;
mod formula_blocks;
mod formula_functions;
mod formula_math;
mod formula_text;
mod formula_value;
mod gradient_beside;
mod grid_snap;
mod grips;
mod hatch_areas;
mod hatch_boundary;
mod hatch_changed;
mod hatch_follow;
mod hatch_made;
mod hatch_shapes;
mod inventory;
mod kept_view;
mod layers;
mod layouts;
mod light_glyph;
mod linetypes;
mod lineweights;
mod matching;
mod measuring;
mod missing_scales;
mod model;
mod model_page;
mod named_views;
mod object_scales;
mod ocs;
mod owned_block;
mod owned_insert;
mod owned_polyline;
mod page_fit;
mod page_setups;
mod pattern_file;
mod pattern_objects;
mod pick;
mod plot_options;
mod plot_placing;
mod plot_style_lines;
mod plot_style_names;
mod plot_styles;
mod point_style;
mod producer;
mod purge;
mod quantities;
mod reading;
mod references;
mod regions;
mod revolving;
#[cfg(any(test, feature = "test-support"))]
mod sample_annotations;
#[cfg(any(test, feature = "test-support"))]
pub mod sample_sheets;
mod scale_list;
mod scale_places;
mod scales;
mod seen;
mod sheet_kind;
mod sheet_template;
mod sheet_title;
mod sheets;
mod solid;
mod table_beside;
mod table_block;
mod table_cells;
mod table_clip;
mod table_designs;
mod table_dress;
mod table_edit;
mod table_flow;
mod table_format;
mod table_formulas;
mod table_lists;
mod table_made;
mod table_out;
mod table_props;
mod table_rules;
mod table_rules_draw;
mod table_rules_given;
mod table_scale;
mod table_serials;
mod table_sheet;
mod table_style_map;
mod table_style_settings;
mod table_style_verify;
mod table_styles;
mod table_totals;
mod tables;
#[cfg(test)]
mod test_dxf;
mod text_layout;
mod text_list;
mod text_styles;
mod thumbnail;
mod tiled_viewports;
mod translate;
mod transparency;
mod unit_length;
mod units;
mod units_text;
mod used_colors;
mod value_lists;
mod verify;
mod viewports;
mod visual_styles;

pub use acis_write::Unwritable;
pub use annotation::{AnnotationSight, CurrentScale, ViewportAnnotations};
pub use arq_kernel::ProfileError;
pub use arq_kernel::{MassProperties, MeasureError, SecondMoments};
pub use associativity::{EvaluateError, Evaluator, Link, LinkKind, Regenerated};
pub use block_copy::ClashChoice;
pub use block_data::{BlockData, Currencies, Currency, Money};
pub use block_table::{
    BlockColumn, BlockField, BlockGrouping, BlockOrder, BlockTable, Costless, LABELS, SampleRowKind,
};
pub use block_table_live::{BlockTableSpec, TiedCell};
pub use blocks::{BlockDefinition, BlockInfo, BlockObjects, BlockReferences};
pub use boundary::BoundaryKind;
pub use cell_text::{Emphasis, MOST_DECIMALS, NumberFormat, NumberKind};
pub use change::{Change, ChangeSet};
pub use combining::{Combination, Combined};
pub use dependency_graph::{DependencyGraph, DependencyGraphError, DependencyNode};
pub use dimension_assoc::DimensionAnchor;
pub use dimension_chain::ChainedDimensionSpec;
pub use dimension_properties::{DIMENSION_ARROWS, DimensionProperties, DimensionProperty};
pub use dimension_style_settings::{
    DimensionStyleSample, DimensionStyleSettings, SamplePart, SamplePiece, SampleText,
};
pub use dimension_styles::DimensionStyleSummary;
pub use dimensions::{AngularDimensionSpec, AngularMeasured, DimensionSpec, RadialDimensionSpec};
pub use divide::{MOST_MARKS, MarkWith};
pub use document::Document;
pub use drawing::{
    CIRCLE_SEGMENTS, DrawItem, GradientFill, LineStyle, RunPart, Shape, SpaceConic, SpaceItem,
    SpacePath, join_run,
};
pub use drawing_patterns::DrawingPattern;
pub use entities::EntityStyle;
pub use entity::{Color, Entity, EntityId, PlanGeometry, PolylineStyle, TextData};
pub use error::{DocumentError, DocumentResult};
pub use extruding::{Extruded, Unextruded};
pub use faces::{FaceItem, Faces, Shaded};
pub use format::FileFormat;
pub use formula::CellFunction;
pub use formula_blocks::KnownBlock;
pub use formula_functions::table_functions;
pub use formula_value::Calculation;
pub use grid_snap::{GridSnap, IsoPlane, MOST_GRID_MAJOR};
pub use grips::{Grip, GripKind};
pub use hatch_areas::{AreaFinder, AreaLoop, AreaSearch, FoundArea, LoopKind, distinct_areas};
pub use hatch_changed::HatchParts;
pub use hatch_made::{HatchFill, HatchLook};
pub use inventory::Loss;
pub use kept_view::{KeptView, view_axes};
pub use layers::{Layer, LayerId};
pub use layouts::{Layout, LayoutId, LayoutViewport, Page, Space};
pub use linetypes::{
    LinetypeComplexContent, LinetypeComplexDefinition, LinetypeDefinition, LinetypeRotationMode,
    parse_linetype_file,
};
pub use lineweights::{Lineweight, LineweightSetting};
pub use matching::MatchSettings;
pub use measuring::{SolidMeasures, Unmeasured};
pub use missing_scales::ScalesThrough;
pub use named_views::NamedView;
pub use object_scales::{HeldScale, ObjectScales, ScalesChanged};
pub use page_setups::GivenSetup;
pub use pattern_file::{
    PatternDefinition, PatternFile, PatternProblem, PatternProblemKind, parse_pattern_file,
    pattern_file_text,
};
pub use pick::{TrackCurve, pick_among, select_among};
pub use plot_options::PlotOptions;
pub use plot_placing::{PlotArea, PlotOffset, PlotPlacing, PlotScale};
pub use plot_style_lines::{PlotEnd, PlotJoin, PlotLine, PlotStyleValue};
pub use plot_styles::{PlotPen, PlotStyleProblem, PlotStyleTable};
pub use point_style::{DEFAULT_VIEW_FRACTION, Figure, Marker, MarkerSize, figure};
pub use producer::{Producer, set_writer};
pub use reading::Recovery;
pub use regions::Regions;
pub use revolving::{Revolved, Unrevolved};
pub use scale_list::{ListedScale, ScaleList, ScaleRow, usual_scales_in};
pub use scale_places::PlacesReset;
pub use scales::UsualScale;
pub use seen::{LayerLook, LayerLooks, Sight};
pub use sheet_kind::SheetKind;
pub use sheets::{Brought, PAPERS, PageSetup, Paper, paper_of};
pub use solid::Untranslated;
pub use table_block::TableHold;
pub use table_cells::{CellHold, CellText, TableGrid};
pub use table_clip::{CellClip, CellSums};
pub use table_designs::{
    DesignFamily, DesignOptions, DesignRow, DesignThumb, TableDesign, TableLook,
};
pub use table_edit::{CellBox, CellSide, MergeHow, TableEdit};
pub use table_flow::{Fitting, Flow, Over};
pub use table_format::{CellBorders, CellFormat};
pub use table_lists::CellList;
pub use table_made::{
    RowKind, SampleCell, SampleRow, TableExtras, TableSample, TableSpec, TableWindow,
};
pub use table_out::{CellOut, Held};
pub use table_props::{CellLocks, CellsLook};
pub use table_rules::{
    AverageTest, CellRule, Comparison, IconSet, LimitKind, Period, RuleChange, RuleFormat,
    RuleLimit, RuleProblem, RuleTest, TextTest,
};
pub use table_sheet::{SheetCell, TableSheet};
pub use table_style_settings::{CellStyleSettings, StyleBorder, TableStyleSettings};
pub use table_styles::TableStyleSummary;
pub use table_totals::{Subtotals, TotalRows};
pub use text_layout::text_strokes;
pub use text_list::{ListItem, TextList};
pub use text_styles::{MAX_OBLIQUE, STANDARD, TextStyle, WIDTH_FACTOR_RANGE};
pub use thumbnail::{Thumbnail, ThumbnailFormat};
pub use tiled_viewports::{TiledViewport, ViewportLayout};
pub use transparency::{MAX_TRANSPARENCY_PERCENT, Transparency, TransparencySetting};
pub use unit_length::{sample_scale, unit_millimetres};
pub use units::{
    AngleType, LAST_INSERTION_UNITS, LengthType, LightingUnits, MOST_PRECISION, Units,
};
pub use units_text::{AngleKind, FULL_DIGITS, Precision};
pub use used_colors::UsedColor;
pub use value_lists::{ListValue, ValueChange, ValueList};
pub use viewports::{NewViewport, ViewportChange, ViewportEdge};
