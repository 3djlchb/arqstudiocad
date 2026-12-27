//! What a table is made with from a file (ADR 0069 D8): the cells of a sheet,
//! read outside the core, with those merged and how wide its columns are.

use acadrust::CadDocument;
use acadrust::entities::Table;
use acadrust::entities::table::CellRange;
use acadrust::objects::TableStyle;

use crate::cell_text::{NumberFormat, keep_plain};
use crate::document::Document;
use crate::error::DocumentResult;
use crate::table_block::look;
use crate::table_cells::say;
use crate::table_dress::{Formats, dress_cell};
use crate::table_edit::{CellBox, refused, remerge};
use crate::table_format::show_numbers;
use crate::table_made::{RowKind, TableSpec};
use crate::table_scale::merges;

/// How wide a figure is, in heights of the text.
pub(crate) const FIGURE: f64 = 0.8;

/// A cell of a sheet.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct SheetCell {
    /// What it says: a number with a point for its decimals.
    /// A `=` it begins with makes no formula of it.
    pub text: String,
    /// Whether it is a number: a text of figures, as a code, is not.
    pub number: bool,
    /// How it shows its number; None: as the table does.
    pub format: Option<NumberFormat>,
}

/// The cells of a sheet, with at least one row and one column.
#[derive(Clone, Debug, PartialEq)]
pub struct TableSheet {
    rows: Vec<Vec<SheetCell>>,
    merged: Vec<CellBox>,
    widths: Vec<f64>,
}

impl TableSheet {
    /// The sheet with these `rows`, those of its cells `merged`, by their
    /// first row and column and their last ones, and how many characters fit
    /// across each column. A row may have fewer cells than there are columns.
    pub fn new(
        mut rows: Vec<Vec<SheetCell>>,
        merged: Vec<CellBox>,
        widths: Vec<f64>,
    ) -> DocumentResult<Self> {
        let columns = widths.len();
        if rows.is_empty() || columns == 0 || rows.iter().any(|row| row.len() > columns) {
            return Err(refused("a sheet has rows, and columns for their cells"));
        }
        if !widths.iter().all(|width| width.is_finite() && *width > 0.0) {
            return Err(refused("a sheet's columns have a width"));
        }
        let inside = |[top, left, bottom, right]: &CellBox| {
            top <= bottom && left <= right && *bottom < rows.len() && *right < columns
        };
        if !merged.iter().all(inside) {
            return Err(refused("a sheet's merged cells are in it"));
        }
        for row in &mut rows {
            row.resize_with(columns, SheetCell::default);
        }
        Ok(Self {
            rows,
            merged,
            widths,
        })
    }

    /// How many rows and columns it has.
    pub fn size(&self) -> (usize, usize) {
        (self.rows.len(), self.widths.len())
    }

    /// How many rows are over its data ones, in a table whose first row, its
    /// second and the rest are `kinds`: its last one never is.
    pub fn labels(&self, kinds: [RowKind; 3]) -> usize {
        let labels = kinds[..2].iter().take_while(|k| **k != RowKind::Data);
        labels.count().min(self.rows.len() - 1)
    }

    /// How wide its column `at` is, its columns `mean` wide on average.
    pub(crate) fn width(&self, at: usize, mean: f64) -> f64 {
        let all: f64 = self.widths.iter().sum();
        mean * self.widths[at] * self.widths.len() as f64 / all
    }

    /// Writes its cells in `table`, just made in `style` for them, from
    /// column `first`: a row whose cell style merges it says all it said in
    /// its first cell.
    pub(crate) fn write(&self, table: &mut Table, style: &TableStyle, first: usize) {
        let whole_rows: Vec<bool> = table
            .rows
            .iter()
            .map(|row| table.columns.len() > 1 && merges(Some(style), row.style_id))
            .collect();
        let formats = Formats::of(Some(style));
        for (row, cells) in self.rows.iter().enumerate() {
            if whole_rows[row] {
                let said: Vec<&str> = cells.iter().map(|cell| cell.text.as_str()).collect();
                let said = said.into_iter().filter(|text| !text.is_empty());
                say(
                    &mut table.rows[row].cells[0],
                    &said.collect::<Vec<_>>().join(" "),
                );
                continue;
            }
            for (column, own) in cells.iter().enumerate() {
                if own.text.is_empty() {
                    continue;
                }
                let column = first + column;
                if own.number {
                    dress_cell(&formats, table, row, column);
                }
                let cell = &mut table.rows[row].cells[column];
                if own.format.is_some() {
                    show_numbers(cell, own.format.as_ref());
                } else if !own.number && NumberFormat::default().number(&own.text).is_some() {
                    keep_plain(cell); // figures that no table style makes a number
                }
                say(cell, &own.text);
            }
        }
        let mut ranges = table.canonical_merged_ranges();
        for [top, left, bottom, right] in &self.merged {
            if (*top..=*bottom).any(|row| whole_rows[row]) {
                continue; // the title goes across it
            }
            ranges.push(CellRange::new(*top, first + left, *bottom, first + right));
        }
        remerge(table, ranges);
    }

    /// Gives the last row of `table` in each column the format of the first
    /// number from row `first` on: its columns are from `column` on.
    pub(crate) fn format_total(&self, table: &mut Table, first: usize, column: usize) {
        let last = table.rows.len() - 1;
        for at in self.numbers(first) {
            let mut rows = self.rows[first..].iter();
            let format = rows.find_map(|row| row[at].number.then_some(&row[at].format));
            show_numbers(
                &mut table.rows[last].cells[column + at],
                format.and_then(Option::as_ref),
            );
        }
    }

    /// The columns with a number in a row from `first` on.
    pub(crate) fn numbers(&self, first: usize) -> impl Iterator<Item = usize> {
        (0..self.widths.len()).filter(move |column| {
            let mut rows = self.rows[first..].iter();
            rows.any(|row| row[*column].number)
        })
    }
}

impl Document {
    /// How wide on average the columns of the table `spec` makes from a sheet
    /// are for as many characters to fit as in the sheet's; those of TABLE's
    /// for one of nothing else. Changes nothing.
    pub fn table_sheet_width(&self, spec: &TableSpec) -> DocumentResult<f64> {
        let Some(sheet) = &spec.extras.sheet else {
            return Ok(self.table_column_width());
        };
        let mean = sheet.widths.iter().sum::<f64>() / sheet.widths.len() as f64;
        let bare = TableSpec {
            columns: 1,
            data_rows: 1,
            texts: Vec::new(),
            extras: Default::default(),
            ..spec.clone()
        };
        self.laid_out(&bare, |cad: &CadDocument, table: &Table| {
            let data = look(cad, table, table.rows.len() - 1, 0);
            mean * FIGURE * data.height + data.left + data.right
        })
    }
}

#[cfg(test)]
#[path = "table_sheet_tests.rs"]
mod tests;
