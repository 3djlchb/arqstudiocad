//! What a table style says (ADR 0069 D6) as Python sees it: a dict, read with
//! `CadDocument.table_style_settings` and set, whole, with
//! `change_table_style`. Its keys are the fields' names below.

use arq_core::{CellStyleSettings, StyleBorder, TableStyleSettings};
use pyo3::prelude::*;

use crate::info::CadNumberFormat;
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
