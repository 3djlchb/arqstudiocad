//! What a table style says (ADR 0069 D6) as Python sees it: a dict, read with
//! `CadDocument.table_style_settings` and set, whole, with
//! `change_table_style`. Its keys are the fields' names below. And the design
//! of a table, read with `CadDocument.table_look`.

use arq_core::{
    CellStyleSettings, DesignFamily, DesignOptions, StyleBorder, TableDesign, TableExtras,
    TableLook, TableStyleSettings,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::info::{CadNumberFormat, CadTableSheet};
use crate::values::CadColor;

/// A border of a cell style.
#[derive(FromPyObject, IntoPyObject)]
#[pyo3(from_item_all)]
struct Border {
    shown: bool,
    weight: i16,
    linetype: String,
    color: CadColor,
    double: Option<f64>,
}

/// A cell style; `borders` are the top one, the inside horizontal ones, the
/// bottom one, the left one, the inside vertical ones and the right one.
#[derive(FromPyObject, IntoPyObject)]
#[pyo3(from_item_all)]
struct CellStyle {
    id: i32,
    name: String,
    data: bool,
    fill: Option<CadColor>,
    alignment: u8,
    format: Option<CadNumberFormat>,
    foreign_format: bool,
    across: f64,
    up: f64,
    merge: bool,
    text_style: String,
    height: f64,
    color: CadColor,
    turn: f64,
    borders: [Border; 6],
}

/// A table style.
#[derive(FromPyObject, IntoPyObject)]
#[pyo3(from_item_all)]
pub struct Settings {
    up: bool,
    cells: Vec<CellStyle>,
}

impl From<TableStyleSettings> for Settings {
    fn from(settings: TableStyleSettings) -> Self {
        let border = |b: StyleBorder| Border {
            shown: b.shown,
            weight: b.weight,
            linetype: b.linetype,
            color: CadColor(b.color),
            double: b.double,
        };
        let cell = |c: CellStyleSettings| CellStyle {
            id: c.id,
            name: c.name,
            data: c.data,
            fill: c.fill.map(CadColor),
            alignment: c.alignment,
            format: c.format.map(CadNumberFormat),
            foreign_format: c.foreign_format,
            across: c.across,
            up: c.up,
            merge: c.merge,
            text_style: c.text_style,
            height: c.height,
            color: CadColor(c.color),
            turn: c.turn,
            borders: c.borders.map(border),
        };
        Self {
            up: settings.up,
            cells: settings.cells.into_iter().map(cell).collect(),
        }
    }
}

impl From<Settings> for TableStyleSettings {
    fn from(settings: Settings) -> Self {
        let border = |b: Border| StyleBorder {
            shown: b.shown,
            weight: b.weight,
            linetype: b.linetype,
            color: b.color.0,
            double: b.double,
        };
        let cell = |c: CellStyle| CellStyleSettings {
            id: c.id,
            name: c.name,
            data: c.data,
            fill: c.fill.map(|color| color.0),
            alignment: c.alignment,
            format: c.format.map(|format| format.0),
            foreign_format: c.foreign_format,
            across: c.across,
            up: c.up,
            merge: c.merge,
            text_style: c.text_style,
            height: c.height,
            color: c.color.0,
            turn: c.turn,
            borders: c.borders.map(border),
        };
        Self {
            up: settings.up,
            cells: settings.cells.into_iter().map(cell).collect(),
        }
    }
}

/// Which parts of its design a table shows.
#[derive(FromPyObject, IntoPyObject)]
#[pyo3(from_item_all)]
pub struct LookOptions {
    header: bool,
    bands: bool,
    columns: bool,
    first: bool,
    last: bool,
}

impl From<DesignOptions> for LookOptions {
    fn from(options: DesignOptions) -> Self {
        Self {
            header: options.header,
            bands: options.bands,
            columns: options.columns,
            first: options.first,
            last: options.last,
        }
    }
}

impl From<LookOptions> for DesignOptions {
    fn from(options: LookOptions) -> Self {
        Self {
            header: options.header,
            bands: options.bands,
            columns: options.columns,
            first: options.first,
            last: options.last,
        }
    }
}

/// The design of a table: its family and its color, the table style it had
/// before, and what it shows of it.
#[derive(IntoPyObject)]
pub struct Look {
    design: Option<(&'static str, (u8, u8, u8))>,
    base: Option<String>,
    options: Option<LookOptions>,
}

impl From<TableLook> for Look {
    fn from(look: TableLook) -> Self {
        Self {
            design: look.design.map(|d| (d.family.name(), d.color.into())),
            base: look.base,
            options: look.options.map(LookOptions::from),
        }
    }
}

/// What a new table has besides its empty rows.
#[derive(FromPyObject)]
#[pyo3(from_item_all)]
pub struct Extras {
    look: LookOptions,
    number: Option<String>,
    total: Option<String>,
    sheet: Option<CadTableSheet>,
}

impl From<Extras> for TableExtras {
    fn from(extras: Extras) -> Self {
        Self {
            look: extras.look.into(),
            number: extras.number,
            total: extras.total,
            sheet: extras.sheet.map(|sheet| sheet.0),
        }
    }
}

/// [`design_named`] one, if there is one.
pub fn some_design(design: Option<(String, (u8, u8, u8))>) -> PyResult<Option<TableDesign>> {
    design
        .map(|(family, color)| design_named(&family, color))
        .transpose()
}

/// The design of `family`, by its name, in `color`.
pub fn design_named(family: &str, color: (u8, u8, u8)) -> PyResult<TableDesign> {
    let family = DesignFamily::named(family)
        .ok_or_else(|| PyValueError::new_err(format!("no family of designs is {family:?}")))?;
    Ok(TableDesign {
        family,
        color: color.into(),
    })
}

/// A row of a design drawn small: its fill, the color of its text and the line
/// over it.
type ThumbRow = (Option<CadColor>, CadColor, Option<CadColor>);
/// A design drawn small: its rows, and the line between its columns.
pub type Thumb = (Vec<ThumbRow>, Option<CadColor>);

pub fn thumb(design: TableDesign) -> Thumb {
    let thumb = design.thumb();
    let rows = thumb.rows.into_iter().map(|row| {
        let (fill, line) = (row.fill.map(CadColor), row.line.map(CadColor));
        (fill, CadColor(row.ink), line)
    });
    (rows.collect(), thumb.grid.map(CadColor))
}
