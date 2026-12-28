//! `CadEntityInfo`, `CadLayerInfo` and `CadBlockInfo`: immutable
//! descriptions of an entity, a layer and a block (contract §4, ADR 0012 D4.2). They are copies taken when the
//! query ran; later edits never change them. `CadBlockData` and
//! `CadCurrency` are values too, made in Python to be written (ADR 0027).

use std::sync::Arc;

use arq_core::{
    BlockData, BlockInfo, CadError, CellClip, CellSums, CellText, CellsLook, Currency, Entity,
    EntityId, Layer, ListValue, MassProperties, MeasureError, NumberFormat, NumberKind, SheetCell,
    SolidMeasures, TableGrid, TableSheet, TextData, TextList, Unmeasured, ValueList,
};
use arq_geometry::{Geometry2, Point3};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyString;

use crate::documents::row_kinds_of;
use crate::errors::IntoPy;
use crate::values::{CadArc, CadBounds2, CadCircle, CadColor, CadEllipse, CadLine, CadSpline};

/// One entity as it was when read.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadEntityInfo(pub Entity);

#[pymethods]
impl CadEntityInfo {
    /// Its id: the DWG handle, stable across save and open.
    #[getter]
    fn id(&self) -> u64 {
        self.0.id()
    }

    /// DXF type name: `"LINE"`, `"CIRCLE"`, `"ARC"`, `"TEXT"`, `"INSERT"`…
    #[getter]
    fn kind(&self) -> &'static str {
        self.0.kind()
    }

    /// Name of its layer.
    #[getter]
    fn layer(&self) -> &str {
        self.0.layer()
    }

    /// Its own color (often by layer).
    #[getter]
    fn color(&self) -> CadColor {
        CadColor(self.0.color())
    }

    /// Its entity linetype (`ByLayer` when inherited).
    #[getter]
    fn linetype(&self) -> &str {
        self.0.linetype()
    }

    /// Its own linetype scale (CELTSCALE when it was drawn), which the
    /// drawing's LTSCALE multiplies.
    #[getter]
    fn linetype_scale(&self) -> f64 {
        self.0.linetype_scale()
    }

    /// Its lineweight in millimeters or a special value such as `ByLayer`.
    #[getter]
    fn lineweight(&self) -> &str {
        self.0.lineweight()
    }

    /// Read-only, type-specific details for blocks and polylines.
    #[getter]
    fn details(&self) -> Vec<(String, String)> {
        self.0.details().to_vec()
    }

    /// Plan-view bounding box, when the entity has a known extent.
    #[getter]
    fn bounds(&self) -> Option<CadBounds2> {
        self.0.bounds().map(CadBounds2)
    }

    /// Its curve, for the kinds editable in this version (LINE, CIRCLE, ARC
    /// drawn in plan); `None` for every other entity, which is kept as read.
    #[getter]
    fn geometry<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyAny>>> {
        self.0
            .plan()
            .map(|plan| geometry_to_py(py, plan.geometry()))
            .transpose()
    }

    /// Its text, for a TEXT or MTEXT drawn in plan (ADR 0022); `None` for
    /// every other entity.
    #[getter]
    fn text(&self) -> Option<CadText> {
        self.0.text().cloned().map(CadText)
    }

    /// Height (Z) of its plan geometry; `None` when it has none.
    #[getter]
    fn elevation(&self) -> Option<f64> {
        self.0.plan().map(|plan| plan.elevation())
    }

    /// Whether its geometry can be edited in this version.
    #[getter]
    fn is_editable(&self) -> bool {
        self.0.is_editable()
    }

    /// Whether it can be moved, rotated, scaled, mirrored and copied as a
    /// whole: lines, circles, arcs, blocks and polylines drawn in plan.
    #[getter]
    fn is_transformable(&self) -> bool {
        self.0.is_transformable()
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let layer = PyString::new(py, self.0.layer()).repr()?;
        Ok(format!(
            "CadEntityInfo(id={}, kind='{}', layer={layer})",
            self.0.id(),
            self.0.kind()
        ))
    }
}

/// The Python object for a curve: `CadLine`, `CadCircle`, `CadArc`,
/// `CadEllipse` or `CadSpline`.
fn geometry_to_py(py: Python<'_>, g: Geometry2) -> PyResult<Bound<'_, PyAny>> {
    Ok(match g {
        Geometry2::Line(l) => Bound::new(py, CadLine(l))?.into_any(),
        Geometry2::Circle(c) => Bound::new(py, CadCircle(c))?.into_any(),
        Geometry2::Arc(a) => Bound::new(py, CadArc(a))?.into_any(),
        Geometry2::Ellipse(e) => Bound::new(py, CadEllipse(e))?.into_any(),
        Geometry2::Spline(s) => Bound::new(
            py,
            CadSpline {
                spline: std::sync::Arc::unwrap_or_clone(s),
                fit: None,
            },
        )?
        .into_any(),
    })
}

/// A linear or aligned dimension's properties as they were when read
/// (ADR 0059 D5): its style, text and measurement, and its style's main
/// variables with its own overrides.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadDimension(pub arq_core::DimensionProperties);

#[pymethods]
impl CadDimension {
    /// The dimension style's name.
    #[getter]
    fn style(&self) -> &str {
        &self.0.style
    }

    /// The text instead of the measurement (`<>` standing for it), or None.
    #[getter]
    fn text(&self) -> Option<&str> {
        self.0.text.as_deref()
    }

    /// Where its text's middle is.
    #[getter]
    fn text_position(&self) -> (f64, f64) {
        (self.0.text_position.x(), self.0.text_position.y())
    }

    /// What it measures, in drawing units.
    #[getter]
    fn measurement(&self) -> f64 {
        self.0.measurement
    }

    /// Whether the program makes it again, so that it can be changed.
    #[getter]
    fn editable(&self) -> bool {
        self.0.editable
    }

    /// DIMSCALE.
    #[getter]
    fn scale(&self) -> f64 {
        self.0.scale
    }

    /// DIMTXT.
    #[getter]
    fn text_height(&self) -> f64 {
        self.0.text_height
    }

    /// DIMASZ.
    #[getter]
    fn arrow_size(&self) -> f64 {
        self.0.arrow_size
    }

    /// DIMDEC.
    #[getter]
    fn decimals(&self) -> i16 {
        self.0.decimals
    }

    /// DIMTAD: 0 centred on its line, otherwise above it.
    #[getter]
    fn text_above(&self) -> i16 {
        self.0.text_above
    }

    /// DIMTMOVE: 0 the line moves with the text, 1 a leader, 2 neither.
    #[getter]
    fn text_movement(&self) -> i16 {
        self.0.text_movement
    }

    /// The first and second arrows: `""` closed filled, `"_ARCHTICK"`…,
    /// or another block's name.
    #[getter]
    fn arrows(&self) -> (String, String) {
        let [a, b] = &self.0.arrows;
        (a.clone(), b.clone())
    }

    /// Whether the first and second extension lines are drawn.
    #[getter]
    fn extension_lines(&self) -> (bool, bool) {
        let [a, b] = self.0.extension_lines;
        (a, b)
    }

    /// Whether it follows the objects it measures (ADR 0059 D4).
    #[getter]
    fn associative(&self) -> bool {
        self.0.associative
    }

    /// A radius or diameter: its center mark and line inside apply, not
    /// its extension lines and second arrow.
    #[getter]
    fn radial(&self) -> bool {
        self.0.radial
    }

    /// DIMCEN: the center mark's size, negative with center lines, zero
    /// for none.
    #[getter]
    fn center_mark(&self) -> f64 {
        self.0.center_mark
    }

    /// DIMTOFL: a line inside when the text is outside.
    #[getter]
    fn line_inside(&self) -> bool {
        self.0.line_inside
    }

    /// An angular dimension: its measurement is an angle, in radians.
    #[getter]
    fn angular(&self) -> bool {
        self.0.angular
    }

    /// DIMAUNIT: 0 decimal degrees, 1 degrees, minutes and seconds, 2
    /// grads, 3 radians.
    #[getter]
    fn angle_format(&self) -> i16 {
        self.0.angle_format
    }

    /// DIMADEC as an angle is written (DIMDEC's when the style says −1).
    #[getter]
    fn angle_decimals(&self) -> i16 {
        self.0.angle_decimals
    }
}

/// A TEXT or MTEXT as it was when read (ADR 0022).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadText(pub TextData);

#[pymethods]
impl CadText {
    /// What it says, as stored (MTEXT keeps its formatting codes).
    #[getter]
    fn content(&self) -> &str {
        self.0.content()
    }

    /// The point it hangs from: the insertion point of a left, baseline
    /// text, else its alignment point; an MTEXT's insertion point.
    #[getter]
    fn anchor(&self) -> (f64, f64) {
        (self.0.anchor().x(), self.0.anchor().y())
    }

    /// Character height.
    #[getter]
    fn height(&self) -> f64 {
        self.0.height()
    }

    /// Reading direction, radians counterclockwise from East.
    #[getter]
    fn rotation(&self) -> f64 {
        self.0.rotation()
    }

    /// Text style name.
    #[getter]
    fn style(&self) -> &str {
        self.0.style()
    }

    /// Justification as AutoCAD names it (`"Left"`, `"MiddleCenter"`…).
    #[getter]
    fn justification(&self) -> &'static str {
        self.0.justification()
    }

    /// Width factor.
    #[getter]
    fn width_factor(&self) -> f64 {
        self.0.width_factor()
    }

    /// Oblique angle, radians.
    #[getter]
    fn oblique(&self) -> f64 {
        self.0.oblique()
    }

    /// An MTEXT's wrapping width (0: no wrapping); 0 for a TEXT.
    #[getter]
    fn width(&self) -> f64 {
        self.0.width()
    }

    /// Whether it is an MTEXT.
    #[getter]
    fn is_multiline(&self) -> bool {
        self.0.is_multiline()
    }

    /// Whether its height and rotation can be set (not for Aligned or Fit).
    #[getter]
    fn sizes_editable(&self) -> bool {
        self.0.sizes_editable()
    }

    /// Whether its content can be set (not for an MTEXT with formatting).
    #[getter]
    fn content_editable(&self) -> bool {
        self.0.content_editable()
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let content = PyString::new(py, self.0.content()).repr()?;
        Ok(format!(
            "CadText(content={content}, justification='{}')",
            self.0.justification()
        ))
    }
}

/// One layer as it was when read.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadLayerInfo(pub Layer);

#[pymethods]
impl CadLayerInfo {
    /// Its id: the handle of its LAYER table record.
    #[getter]
    fn id(&self) -> u64 {
        self.0.id()
    }

    /// Its name; names are compared ignoring case.
    #[getter]
    fn name(&self) -> &str {
        self.0.name()
    }

    /// Its color: an index or RGB color.
    #[getter]
    fn color(&self) -> CadColor {
        CadColor(self.0.color())
    }

    /// Name of its linetype.
    #[getter]
    fn linetype(&self) -> &str {
        self.0.linetype()
    }

    /// Its lineweight in millimeters, or a special value such as `Default`.
    #[getter]
    fn lineweight(&self) -> &str {
        self.0.lineweight()
    }

    /// Its explicit transparency percentage (0 is opaque).
    #[getter]
    fn transparency(&self) -> &str {
        self.0.transparency()
    }

    /// Its user-authored note, empty when none was entered.
    #[getter]
    fn description(&self) -> &str {
        self.0.description()
    }

    /// Number of drawing entities assigned to this layer.
    #[getter]
    fn object_count(&self) -> usize {
        self.0.object_count()
    }

    /// On (shown) or off.
    #[getter]
    fn is_visible(&self) -> bool {
        self.0.is_visible()
    }

    /// Frozen: hidden and not regenerated.
    #[getter]
    fn is_frozen(&self) -> bool {
        self.0.is_frozen()
    }

    /// Frozen in the viewports of a layout made from now on.
    #[getter]
    fn is_frozen_in_new_viewports(&self) -> bool {
        self.0.is_frozen_in_new_viewports()
    }

    /// Locked: its entities cannot be edited or erased.
    #[getter]
    fn is_locked(&self) -> bool {
        self.0.is_locked()
    }

    /// Whether it is plotted.
    #[getter]
    fn is_plottable(&self) -> bool {
        self.0.is_plottable()
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let name = PyString::new(py, self.0.name()).repr()?;
        Ok(format!("CadLayerInfo(id={}, name={name})", self.0.id()))
    }
}

/// Adds the classes to the module.
/// A block as the Blocks palette shows it (ADR 0025 D1).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadBlockInfo(pub BlockInfo);

#[pymethods]
impl CadBlockInfo {
    /// Its name, spelled as the block table spells it.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// Its description; empty when it has none.
    #[getter]
    fn description(&self) -> &str {
        &self.0.description
    }

    /// Its insertion units, as DWG's INSUNITS code (0 unitless, 4
    /// millimeters, 5 centimeters, 6 meters…).
    #[getter]
    fn units(&self) -> i16 {
        self.0.units
    }

    /// The attribute definitions it holds, constant ones included.
    #[getter]
    fn attributes(&self) -> usize {
        self.0.attributes
    }

    /// Whether it is a dynamic block.
    #[getter]
    fn is_dynamic(&self) -> bool {
        self.0.dynamic
    }

    /// A dynamic block's parameters the user sees, by name; empty for a
    /// static block or when they cannot be read.
    #[getter]
    fn parameters(&self) -> Vec<String> {
        self.0.parameters.clone()
    }

    /// Whether its references may be exploded (ADR 0023 D2a).
    #[getter]
    fn is_explodable(&self) -> bool {
        self.0.explodable
    }

    /// Whether its references must be scaled the same in X and Y.
    #[getter]
    fn scales_uniformly(&self) -> bool {
        self.0.scale_uniformly
    }

    fn __repr__(&self) -> String {
        format!("CadBlockInfo(name={:?})", self.0.name)
    }
}

/// Where a table's rows and columns are (ADR 0069 D4): from `origin`, its
/// first corner, `columns` along `across` and `rows` along `up`, against
/// which they go when they are negative.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadTableGrid(pub TableGrid);

#[pymethods]
impl CadTableGrid {
    /// Its first corner, in plan.
    #[getter]
    fn origin(&self) -> (f64, f64) {
        (self.0.origin.x(), self.0.origin.y())
    }

    /// How high over the plan it is.
    #[getter]
    fn elevation(&self) -> f64 {
        self.0.elevation
    }

    /// Along its rows, of length 1.
    #[getter]
    fn across(&self) -> (f64, f64) {
        self.0.across
    }

    /// Up its columns, of length 1.
    #[getter]
    fn up(&self) -> (f64, f64) {
        self.0.up
    }

    /// The columns' edges, one more than there are columns.
    #[getter]
    fn columns(&self) -> Vec<f64> {
        self.0.columns.clone()
    }

    /// The rows' edges, one more than there are rows.
    #[getter]
    fn rows(&self) -> Vec<f64> {
        self.0.rows.clone()
    }

    /// The merged cells: first row and column, last row and column.
    #[getter]
    fn merged(&self) -> Vec<(usize, usize, usize, usize)> {
        self.0.merged.iter().map(|range| (*range).into()).collect()
    }

    /// Why its cells are not written in, by a stable name ("broken",
    /// "linked", "block"…); None when they are.
    #[getter]
    fn hold(&self) -> Option<&'static str> {
        self.0.hold.map(arq_core::TableHold::name)
    }

    fn __repr__(&self) -> String {
        format!(
            "CadTableGrid(rows={}, columns={})",
            self.0.rows.len() - 1,
            self.0.columns.len() - 1
        )
    }
}

/// What a table's cell says, and how its text is (ADR 0069 D4).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadTableCell(pub CellText);

#[pymethods]
impl CadTableCell {
    /// Its text, a line for each paragraph; as stored, codes and all, when
    /// `hold` is "formatted".
    #[getter]
    fn text(&self) -> &str {
        &self.0.text
    }

    /// The name of the block it draws; None when it draws none.
    #[getter]
    fn block(&self) -> Option<&str> {
        self.0.block.as_deref()
    }

    /// Why it is not written in: "formatted", "field", "locked" or "tied" (it
    /// comes from the drawing's blocks); None when it is.
    #[getter]
    fn hold(&self) -> Option<&'static str> {
        self.0.hold.map(arq_core::CellHold::name)
    }

    /// The text's height, in drawing units.
    #[getter]
    fn height(&self) -> f64 {
        self.0.height
    }

    /// The text's color.
    #[getter]
    fn color(&self) -> CadColor {
        CadColor(self.0.color)
    }

    /// Where the text goes in the cell: 1 to 9, from the top left to the
    /// bottom right, along each row.
    #[getter]
    fn alignment(&self) -> u8 {
        self.0.alignment
    }

    /// What it shows: `text`, but a number as its format says.
    #[getter]
    fn shown(&self) -> &str {
        &self.0.shown
    }

    /// The color behind its text; None in most.
    #[getter]
    fn fill(&self) -> Option<CadColor> {
        self.0.fill.map(CadColor)
    }

    /// Whether all of its text is bold.
    #[getter]
    fn bold(&self) -> bool {
        self.0.emphasis.bold
    }

    /// Whether all of its text is italic.
    #[getter]
    fn italic(&self) -> bool {
        self.0.emphasis.italic
    }

    /// Whether all of its text is underlined.
    #[getter]
    fn underline(&self) -> bool {
        self.0.emphasis.underline
    }

    /// How it shows numbers; None, as they are typed.
    #[getter]
    fn number(&self) -> Option<CadNumberFormat> {
        self.0.number.clone().map(CadNumberFormat)
    }

    /// Whether the lines of its text go from side to side.
    #[getter]
    fn justified(&self) -> bool {
        self.0.emphasis.justified
    }

    /// How its text is set when it is longer than the cell: "wrap", "line"
    /// or "shrink" (`CadDocument.fit_table_text`).
    #[getter]
    fn fitting(&self) -> &'static str {
        self.0.flow.fitting.name()
    }

    /// Whether its letters go one under another.
    #[getter]
    fn stacked(&self) -> bool {
        self.0.flow.stacked
    }

    /// Whether its text is centered over the empty cells after it, in its
    /// "row" or its "column"; None, in its own.
    #[getter]
    fn over(&self) -> Option<&'static str> {
        self.0.flow.over.map(arq_core::Over::name)
    }

    /// How many steps from the side of the cell its text goes, 0 to 8.
    #[getter]
    fn indent(&self) -> u8 {
        self.0.flow.indent
    }

    /// How many quarters of a turn its text has, 0 to 3.
    #[getter]
    fn quarters(&self) -> u8 {
        self.0.turn
    }

    fn __repr__(&self) -> String {
        format!("CadTableCell({:?})", self.0.text)
    }
}

/// How cells of a table are, all together: each value, where all are alike,
/// or None where they are not (ADR 0069 D5).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadCellsLook(pub CellsLook);

#[pymethods]
impl CadCellsLook {
    /// The number of their cell style (`CadDocument.table_cell_kinds`); 0,
    /// that of their row or column.
    #[getter]
    fn kind(&self) -> Option<i32> {
        self.0.kind
    }

    /// Where what they hold goes: 1 to 9, along each row.
    #[getter]
    fn alignment(&self) -> Option<u8> {
        self.0.alignment
    }

    /// Their fill; `CadColor.none()` when none has one.
    #[getter]
    fn fill(&self) -> Option<CadColor> {
        let fill = self.0.fill?;
        Some(CadColor(fill.unwrap_or(arq_core::Color::None)))
    }

    /// The margins at their sides, and over and under their texts.
    #[getter]
    fn margins(&self) -> (Option<f64>, Option<f64>) {
        (self.0.across, self.0.up)
    }

    /// Whether what they hold is locked, and how they look.
    #[getter]
    fn locks(&self) -> Option<(bool, bool)> {
        self.0.locks.map(|locks| (locks.content, locks.format))
    }

    /// Their text style's name.
    #[getter]
    fn text_style(&self) -> Option<&str> {
        self.0.text_style.as_deref()
    }

    /// The height of their texts, in drawing units.
    #[getter]
    fn height(&self) -> Option<f64> {
        self.0.height
    }

    /// The color of their texts.
    #[getter]
    fn color(&self) -> Option<CadColor> {
        self.0.color.map(CadColor)
    }

    /// How many quarters of a turn their texts have, 0 to 3; None too when
    /// none has a text.
    #[getter]
    fn quarters(&self) -> Option<u8> {
        self.0.turn
    }

    /// Whether one of them comes from the drawing's blocks.
    #[getter]
    fn tied(&self) -> bool {
        self.0.tied
    }

    fn __repr__(&self) -> String {
        format!("CadCellsLook({:?})", self.0)
    }
}

/// Cells copied from a table, or read from a text, to be pasted in any
/// drawing (ADR 0069 D5).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadCellClip(pub CellClip);

#[pymethods]
impl CadCellClip {
    /// The cells of a text as spreadsheets copy it, with tabs between them
    /// and a line for each row; None when it has none. They say nothing of
    /// how they look.
    #[staticmethod]
    fn from_text(text: &str) -> Option<Self> {
        CellClip::from_text(text).map(Self)
    }

    /// It as cells cut are pasted: their formulas name the same cells.
    fn cut(&self) -> Self {
        Self(self.0.cut())
    }

    /// The cells as such a text; a number, as it was typed.
    #[getter]
    fn text(&self) -> String {
        self.0.text()
    }

    /// How many rows and columns it has.
    #[getter]
    fn size(&self) -> (usize, usize) {
        self.0.size()
    }

    /// The cells it takes pasted on `cells`: as many times as it fits there
    /// exactly, down and across, or once from the first one.
    fn over(&self, cells: [usize; 4]) -> (usize, usize, usize, usize) {
        self.0.over(cells).into()
    }

    fn __repr__(&self) -> String {
        let (rows, columns) = self.0.size();
        format!("CadCellClip(rows={rows}, columns={columns})")
    }
}

/// A typed text by its paragraphs, those of its lists with their level and
/// their mark (ADR 0069 D5): a tab for each level, the mark and a tab.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadTextList(TextList);

#[pymethods]
impl CadTextList {
    #[new]
    fn new(text: &str) -> Self {
        Self(TextList::read(text))
    }

    /// The text again.
    #[getter]
    fn text(&self) -> String {
        self.0.text()
    }

    /// Each paragraph's level, from 0, its mark, empty with none, and what
    /// it says.
    #[getter]
    fn items(&self) -> Vec<(usize, String, String)> {
        let items = self.0.items().iter().cloned();
        items.map(|i| (i.level, i.mark, i.body)).collect()
    }

    /// The first number of its first level; None with none.
    #[getter]
    fn start(&self) -> Option<u32> {
        self.0.start()
    }

    /// The mark of its last item of the first level with a number.
    #[getter]
    fn last_number(&self) -> Option<&str> {
        self.0.last_number()
    }

    /// With the paragraphs `at` marked: "•" and other bullets, or a first
    /// number such as "1." or "a)"; None takes their marks off.
    #[pyo3(signature = (at, mark))]
    fn marked(&self, at: Vec<usize>, mark: Option<&str>) -> PyResult<Self> {
        if let Some(mark) = mark.filter(|mark| !TextList::is_mark(mark)) {
            return Err(PyValueError::new_err(format!(
                "{mark:?} is not a list's mark"
            )));
        }
        let mut list = self.0.clone();
        list.set(&at, mark);
        Ok(Self(list))
    }

    /// With the paragraphs `at` a level deeper, or back.
    fn moved(&self, at: Vec<usize>, deeper: bool) -> Self {
        let mut list = self.0.clone();
        list.relevel(&at, deeper);
        Self(list)
    }

    /// With its numbers one after another, the first one `start` if given.
    #[pyo3(signature = (start = None))]
    fn numbered(&self, start: Option<u32>) -> Self {
        let mut list = self.0.clone();
        list.renumber(start);
        Self(list)
    }

    /// The number's mark after `mark`; None for one that does not count.
    #[staticmethod]
    fn next_mark(mark: &str) -> Option<String> {
        TextList::after(mark)
    }

    fn __repr__(&self) -> String {
        format!("CadTextList({:?})", self.0.text())
    }
}

/// What a table's cells add up to (ADR 0069 D5).
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadCellSums(pub CellSums);

#[pymethods]
impl CadCellSums {
    /// How many cells hold something.
    #[getter]
    fn count(&self) -> usize {
        self.0.count
    }

    /// How many hold a number.
    #[getter]
    fn numbers(&self) -> usize {
        self.0.numbers
    }

    /// The numbers added up, shown as the first one is; empty with none.
    #[getter]
    fn sum(&self) -> &str {
        &self.0.sum
    }

    /// Their average, shown so too.
    #[getter]
    fn average(&self) -> &str {
        &self.0.average
    }

    fn __repr__(&self) -> String {
        format!(
            "CadCellSums(count={}, numbers={}, sum={:?}, average={:?})",
            self.0.count, self.0.numbers, self.0.sum, self.0.average
        )
    }
}

/// How a table's cell shows a number (ADR 0069 D5).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadNumberFormat(pub NumberFormat);

#[pymethods]
impl CadNumberFormat {
    /// `kind` is what it counts: "number", "currency", "percent" (0.5 is
    /// 50 %), "distance", "area" or "volume"; `thousands` puts a comma every
    /// three figures; `before` and `after` go round it, as "$ " and " m²".
    #[new]
    #[pyo3(signature = (kind = "number", decimals = 2, thousands = false, before = "", after = ""))]
    fn new(kind: &str, decimals: u8, thousands: bool, before: &str, after: &str) -> PyResult<Self> {
        let found = NumberKind::ALL.into_iter().find(|k| k.name() == kind);
        Ok(Self(NumberFormat {
            kind: found.ok_or_else(|| {
                PyValueError::new_err(format!("there is no number format {kind:?}"))
            })?,
            decimals,
            thousands,
            before: before.to_owned(),
            after: after.to_owned(),
        }))
    }

    #[getter]
    fn kind(&self) -> &'static str {
        self.0.kind.name()
    }

    #[getter]
    fn decimals(&self) -> u8 {
        self.0.decimals
    }

    #[getter]
    fn thousands(&self) -> bool {
        self.0.thousands
    }

    #[getter]
    fn before(&self) -> &str {
        &self.0.before
    }

    #[getter]
    fn after(&self) -> &str {
        &self.0.after
    }

    fn __repr__(&self) -> String {
        let NumberFormat {
            kind,
            decimals,
            thousands,
            before,
            after,
        } = &self.0;
        format!(
            "CadNumberFormat({:?}, {decimals}, {}, {before:?}, {after:?})",
            kind.name(),
            if *thousands { "True" } else { "False" }
        )
    }
}

/// The cells of a sheet of a file, for a table to be made with them (ADR 0069
/// D8).
#[pyclass(frozen, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone)]
pub struct CadTableSheet(pub Arc<TableSheet>);

#[pymethods]
impl CadTableSheet {
    /// `rows` are lists of cells: what each says, whether it is a number, with
    /// a point for its decimals, and its format, if it has one.
    /// `merged` are the cells merged, by their first row and column and their
    /// last ones, and `widths` how many characters fit across each column.
    #[new]
    fn new(
        rows: Vec<Vec<(String, bool, Option<CadNumberFormat>)>>,
        merged: Vec<[usize; 4]>,
        widths: Vec<f64>,
    ) -> PyResult<Self> {
        let cell = |(text, number, format): (String, bool, Option<CadNumberFormat>)| SheetCell {
            text,
            number,
            format: format.map(|format| format.0),
        };
        let rows = rows
            .into_iter()
            .map(|row| row.into_iter().map(cell).collect());
        let sheet = TableSheet::new(rows.collect(), merged, widths);
        Ok(Self(Arc::new(sheet.map_err(CadError::from).py()?)))
    }

    /// How many rows and columns it has.
    #[getter]
    fn size(&self) -> (usize, usize) {
        self.0.size()
    }

    /// How many of its rows go over the data ones of a table whose first row,
    /// its second and the rest are `row_kinds`.
    fn labels(&self, row_kinds: [String; 3]) -> PyResult<usize> {
        Ok(self.0.labels(row_kinds_of(row_kinds)?))
    }
}

/// A block's data for budgets (ADR 0027 D1): free texts, empty when not
/// given, and a cost, an exact amount as decimal text (`"120.50"`) in a
/// currency of the drawing's register, or neither.
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq, Default)]
pub struct CadBlockData {
    pub code: String,
    pub category: String,
    pub subcategory: String,
    pub kind: String,
    pub model: String,
    pub material: String,
    pub supplier: String,
    /// The amount and the currency's code.
    pub cost: Option<(String, String)>,
}

#[pymethods]
impl CadBlockData {
    #[new]
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (*, code="", category="", subcategory="", r#type="", model="", material="", supplier="", cost=None, currency=None))]
    fn new(
        code: &str,
        category: &str,
        subcategory: &str,
        r#type: &str,
        model: &str,
        material: &str,
        supplier: &str,
        cost: Option<String>,
        currency: Option<String>,
    ) -> PyResult<Self> {
        let cost = match (cost, currency) {
            (Some(amount), Some(code)) => Some((amount, code)),
            (None, None) => None,
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "a cost and its currency go together",
                ));
            }
        };
        Ok(Self {
            code: code.to_owned(),
            category: category.to_owned(),
            subcategory: subcategory.to_owned(),
            kind: r#type.to_owned(),
            model: model.to_owned(),
            material: material.to_owned(),
            supplier: supplier.to_owned(),
            cost,
        })
    }

    /// The same data with `code` as its code.
    fn with_code(&self, code: &str) -> Self {
        Self {
            code: code.to_owned(),
            ..self.clone()
        }
    }

    /// The block's code, its mark in the drawing (`P1`): no other block
    /// has it (ADR 0027 D9).
    #[getter]
    fn code(&self) -> &str {
        &self.code
    }

    /// Its category.
    #[getter]
    fn category(&self) -> &str {
        &self.category
    }

    /// Its subcategory, within its category.
    #[getter]
    fn subcategory(&self) -> &str {
        &self.subcategory
    }

    /// Its type.
    #[getter(r#type)]
    fn kind(&self) -> &str {
        &self.kind
    }

    /// Its model.
    #[getter]
    fn model(&self) -> &str {
        &self.model
    }

    /// Its material.
    #[getter]
    fn material(&self) -> &str {
        &self.material
    }

    /// Its supplier.
    #[getter]
    fn supplier(&self) -> &str {
        &self.supplier
    }

    /// What one of it costs, as decimal text with its currency's
    /// decimals (`"120.50"`); None without a cost.
    #[getter]
    fn cost(&self) -> Option<&str> {
        self.cost.as_ref().map(|(amount, _)| amount.as_str())
    }

    /// The cost's currency code (`"USD"`); None without a cost.
    #[getter]
    fn currency(&self) -> Option<&str> {
        self.cost.as_ref().map(|(_, code)| code.as_str())
    }

    fn __repr__(&self) -> String {
        format!(
            "CadBlockData(code={:?}, category={:?}, subcategory={:?}, type={:?}, model={:?}, material={:?}, supplier={:?}, cost={:?}, currency={:?})",
            self.code,
            self.category,
            self.subcategory,
            self.kind,
            self.model,
            self.material,
            self.supplier,
            self.cost(),
            self.currency()
        )
    }
}

impl CadBlockData {
    /// From the core's data.
    pub fn from_core(data: BlockData) -> Self {
        Self {
            code: data.code,
            category: data.category,
            subcategory: data.subcategory,
            kind: data.kind,
            model: data.model,
            material: data.material,
            supplier: data.supplier,
            cost: data.cost.map(|m| (m.amount(), m.currency)),
        }
    }
}

/// A currency of the drawing's register (ADR 0027 D3).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadCurrency(pub Currency);

#[pymethods]
impl CadCurrency {
    #[new]
    #[pyo3(signature = (code, name, symbol="", decimals=2, active=true, thousands=None, decimal=None))]
    fn new(
        code: &str,
        name: &str,
        symbol: &str,
        decimals: u8,
        active: bool,
        thousands: Option<char>,
        decimal: Option<char>,
    ) -> PyResult<Self> {
        let format = match (thousands, decimal) {
            (Some(t), Some(d)) => Some((t, d)),
            (None, None) => None,
            _ => {
                return Err(pyo3::exceptions::PyValueError::new_err(
                    "a currency's thousands and decimal separators go together",
                ));
            }
        };
        Ok(Self(Currency {
            code: code.to_owned(),
            name: name.to_owned(),
            symbol: symbol.to_owned(),
            decimals,
            active,
            format,
        }))
    }

    /// Its own thousands separator; None when it follows the drawing's
    /// number format.
    #[getter]
    fn thousands(&self) -> Option<char> {
        self.0.format.map(|f| f.0)
    }

    /// Its own decimal separator; None when it follows the drawing's.
    #[getter]
    fn decimal(&self) -> Option<char> {
        self.0.format.map(|f| f.1)
    }

    /// Its code: ISO 4217 (`"USD"`) or the user's own.
    #[getter]
    fn code(&self) -> &str {
        &self.0.code
    }

    /// Its name.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// Its symbol; may be empty.
    #[getter]
    fn symbol(&self) -> &str {
        &self.0.symbol
    }

    /// Its decimals, 0 to 4.
    #[getter]
    fn decimals(&self) -> u8 {
        self.0.decimals
    }

    /// Whether a block's cost may use it.
    #[getter]
    fn is_active(&self) -> bool {
        self.0.active
    }

    fn __repr__(&self) -> String {
        format!(
            "CadCurrency(code={:?}, active={})",
            self.0.code, self.0.active
        )
    }
}

/// A value of a list the user makes (ADR 0060 D6).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadListValue(pub ListValue);

#[pymethods]
impl CadListValue {
    #[new]
    #[pyo3(signature = (text, code="", description="", parent=""))]
    fn new(text: &str, code: &str, description: &str, parent: &str) -> Self {
        Self(ListValue {
            text: text.to_owned(),
            code: code.to_owned(),
            description: description.to_owned(),
            parent: parent.to_owned(),
        })
    }

    /// The value, as the fields hold it.
    #[getter]
    fn text(&self) -> &str {
        &self.0.text
    }

    /// Its code; may be empty.
    #[getter]
    fn code(&self) -> &str {
        &self.0.code
    }

    /// What it is; may be empty.
    #[getter]
    fn description(&self) -> &str {
        &self.0.description
    }

    /// The value it belongs to, of the list its own depends on; empty for
    /// one that goes with any.
    #[getter]
    fn parent(&self) -> &str {
        &self.0.parent
    }

    fn __repr__(&self) -> String {
        format!("CadListValue({:?})", self.0.text)
    }
}

/// A list of values the user makes, which the block data's fields take
/// theirs from (ADR 0060 D6).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadValueList(pub ValueList);

#[pymethods]
impl CadValueList {
    #[new]
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (name, values, fields=vec![], others=false, alphabetical=false, required=false, id="", parent="", library=""))]
    fn new(
        name: &str,
        values: Vec<CadListValue>,
        fields: Vec<String>,
        others: bool,
        alphabetical: bool,
        required: bool,
        id: &str,
        parent: &str,
        library: &str,
    ) -> Self {
        Self(ValueList {
            id: id.to_owned(),
            name: name.to_owned(),
            fields,
            others,
            alphabetical,
            required,
            parent: parent.to_owned(),
            library: library.to_owned(),
            values: values.into_iter().map(|v| v.0).collect(),
        })
    }

    /// What tells it apart in its drawing, whatever its name; empty for one
    /// not in a drawing yet.
    #[getter]
    fn id(&self) -> &str {
        &self.0.id
    }

    /// Its name.
    #[getter]
    fn name(&self) -> &str {
        &self.0.name
    }

    /// The block data's fields that use it: `"category"`, `"subcategory"`,
    /// `"type"`, `"model"`, `"material"`, `"supplier"`.
    #[getter]
    fn fields(&self) -> Vec<String> {
        self.0.fields.clone()
    }

    /// Whether a field may hold a value that is not in it.
    #[getter]
    fn others(&self) -> bool {
        self.0.others
    }

    /// Whether the dropdowns show it sorted, and not in its order.
    #[getter]
    fn alphabetical(&self) -> bool {
        self.0.alphabetical
    }

    /// Whether a field that uses it is not left empty.
    #[getter]
    fn required(&self) -> bool {
        self.0.required
    }

    /// The name of the list it depends on; empty when on none.
    #[getter]
    fn parent(&self) -> &str {
        &self.0.parent
    }

    /// What tells the list of the user's library it is a copy of; empty
    /// for one that is not.
    #[getter]
    fn library(&self) -> &str {
        &self.0.library
    }

    /// Its values, in order.
    #[getter]
    fn values(&self) -> Vec<CadListValue> {
        self.0.values.iter().cloned().map(CadListValue).collect()
    }

    fn __repr__(&self) -> String {
        format!(
            "CadValueList({:?}, {} values)",
            self.0.name,
            self.0.values.len()
        )
    }
}

/// A solid's mass properties, or a selection's together (ADR 0024 step 3):
/// volume, surface area, centroid and bounds, in model units, and the
/// inertia MASSPROP reports, with a density of 1.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadMassProperties(pub MassProperties);

impl CadMassProperties {
    /// The second moments about the drawing's origin, `None` without
    /// them (a solid whose inertia did not settle).
    fn about_origin(&self) -> Option<arq_core::SecondMoments> {
        let c = self.0.centroid;
        Some(self.0.central?.moved(self.0.volume, [c.x(), c.y(), c.z()]))
    }
}

#[pymethods]
impl CadMassProperties {
    /// The volume enclosed.
    #[getter]
    fn volume(&self) -> f64 {
        self.0.volume
    }

    /// The area of the faces.
    #[getter]
    fn area(&self) -> f64 {
        self.0.area
    }

    /// The center of the volume, `(x, y, z)`.
    #[getter]
    fn centroid(&self) -> (f64, f64, f64) {
        xyz(self.0.centroid)
    }

    /// The smallest box around it, along the axes: its lowest and highest
    /// corners.
    #[getter]
    fn bounds(&self) -> ((f64, f64, f64), (f64, f64, f64)) {
        (xyz(self.0.bounds.min()), xyz(self.0.bounds.max()))
    }

    /// The moments of inertia about the X, Y and Z axes through the
    /// drawing's origin, as AutoCAD reports them (a density of 1); `None`
    /// when the inertia of a solid measured did not settle.
    #[getter]
    fn moments_of_inertia(&self) -> Option<(f64, f64, f64)> {
        let [x, y, z] = self.about_origin()?.moments_of_inertia();
        Some((x, y, z))
    }

    /// The products of inertia XY, YZ and ZX about the drawing's origin.
    #[getter]
    fn products_of_inertia(&self) -> Option<(f64, f64, f64)> {
        let [xy, yz, zx] = self.about_origin()?.products_of_inertia();
        Some((xy, yz, zx))
    }

    /// The radii of gyration about the X, Y and Z axes through the
    /// drawing's origin: `√(I / mass)`.
    #[getter]
    fn radii_of_gyration(&self) -> Option<(f64, f64, f64)> {
        let mass = self.0.volume;
        let [x, y, z] = self
            .about_origin()?
            .moments_of_inertia()
            .map(|i| (i / mass).sqrt());
        Some((x, y, z))
    }

    /// The principal moments of inertia about the centroid, each with its
    /// direction `(x, y, z)`, given to X, Y and Z by nearness.
    #[getter]
    fn principal_moments(&self) -> Option<Vec<Principal>> {
        let principal = self.0.central?.principal();
        Some(
            principal
                .into_iter()
                .map(|(value, [x, y, z])| (value, (x, y, z)))
                .collect(),
        )
    }

    fn __repr__(&self) -> String {
        format!(
            "CadMassProperties(volume={:?}, area={:?})",
            self.0.volume, self.0.area
        )
    }
}

/// A principal moment of inertia and its direction `(x, y, z)`.
type Principal = (f64, (f64, f64, f64));

fn xyz(p: Point3) -> (f64, f64, f64) {
    (p.x(), p.y(), p.z())
}

/// What MASSPROP reports of a selection: the solids measured together, how
/// many, and the entities refused, with why.
#[pyclass(frozen, eq, skip_from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadSolidMeasures(pub SolidMeasures);

#[pymethods]
impl CadSolidMeasures {
    /// The solids measured together; None when none was.
    #[getter]
    fn total(&self) -> Option<CadMassProperties> {
        self.0.total.map(CadMassProperties)
    }

    /// How many solids were measured, a block reference's counted once per
    /// copy it places.
    #[getter]
    fn solids(&self) -> usize {
        self.0.solids
    }

    /// The entities refused, each as `(id, why, detail)`: `why` is one of
    /// `"not_a_solid"`, `"untranslated"`, `"not_closed"`, `"unsupported"`,
    /// `"not_converged"`, `"uneven_scale"`, `"empty"`; `detail` says more,
    /// in English.
    #[getter]
    fn refused(&self) -> Vec<(EntityId, &'static str, String)> {
        self.0
            .refused
            .iter()
            .map(|(id, why)| (*id, refusal(why), why.to_string()))
            .collect()
    }

    fn __repr__(&self) -> String {
        format!(
            "CadSolidMeasures(solids={}, refused={})",
            self.0.solids,
            self.0.refused.len()
        )
    }
}

/// The stable name of why a solid was not measured.
fn refusal(why: &Unmeasured) -> &'static str {
    match why {
        Unmeasured::NotASolid => "not_a_solid",
        Unmeasured::Untranslated(_) => "untranslated",
        Unmeasured::UnevenScale => "uneven_scale",
        Unmeasured::Measure(e) => match e {
            MeasureError::Empty => "empty",
            MeasureError::NotClosed { .. } => "not_closed",
            MeasureError::Unsupported { .. } => "unsupported",
            MeasureError::NotConverged { .. } => "not_converged",
        },
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadMassProperties>()?;
    m.add_class::<CadSolidMeasures>()?;
    m.add_class::<CadBlockData>()?;
    m.add_class::<CadCurrency>()?;
    m.add_class::<CadListValue>()?;
    m.add_class::<CadValueList>()?;
    m.add_class::<CadEntityInfo>()?;
    m.add_class::<CadBlockInfo>()?;
    m.add_class::<CadLayerInfo>()?;
    m.add_class::<CadTableCell>()?;
    m.add_class::<CadCellClip>()?;
    m.add_class::<CadTextList>()?;
    m.add_class::<CadCellSums>()?;
    m.add_class::<CadCellsLook>()?;
    m.add_class::<CadNumberFormat>()?;
    m.add_class::<CadTableSheet>()?;
    m.add_class::<CadTableGrid>()?;
    m.add_class::<CadText>()?;
    m.add_class::<CadDimension>()?;
    Ok(())
}
