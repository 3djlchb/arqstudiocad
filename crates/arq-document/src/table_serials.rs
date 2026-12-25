//! The running numbers of a table's rows (ADR 0069 D7): a cell that says
//! `=SERIAL()` counts those of its column down to its own, so they are right
//! whatever is done to the rows. Here they are written.

use acadrust::entities::{Table, TableCell};

use crate::block_table::Laid;
use crate::block_table_live::tied_in;
use crate::cell_text::set_number_format;
use crate::document::Document;
use crate::error::DocumentResult;
use crate::table_block::{looks, shows_block};
use crate::table_cells::{cell_hold, write_cell};
use crate::table_clip::{refuse_held, whole};
use crate::table_edit::{
    CellBox, CellSide, align, aligned, format_locked, is_label, labels, refused,
};
use crate::table_formulas::{SERIAL, formula_of};
use crate::table_scale::{row_style_id, style_of};
use crate::table_totals::{HEADER, TotalRows};

/// The columns in which row `row` of `table`, a [`lifted`](crate::table_formulas::lifted) one, is numbered.
pub(crate) fn numbered(table: &Table, row: Option<usize>) -> Vec<usize> {
    let cells = row.map_or(&[][..], |row| &table.rows[row].cells);
    let has =
        |(column, cell): (usize, &TableCell)| (formula_of(cell) == Some(SERIAL)).then_some(column);
    cells.iter().enumerate().filter_map(has).collect()
}

/// Numbers in `columns` the `count` rows just put in `table` at `at`.
pub(crate) fn number_as(table: &mut Table, at: usize, count: usize, columns: &[usize]) {
    for row in &mut table.rows[at..at + count] {
        for column in columns {
            write_cell(&mut row.cells[*column], SERIAL);
        }
    }
}

/// Numbers rows of `table`, a [`lifted`](crate::table_formulas::lifted) one, laid as `laid` says when it is
/// made from the blocks, as
/// [`TableEdit::Number`](crate::table_edit::TableEdit::Number) says.
pub(crate) fn number(
    doc: &Document,
    table: &mut Table,
    laid: Option<&Laid>,
    cells: CellBox,
    heading: &str,
) -> DocumentResult<()> {
    let [top, column, bottom, right] = cells;
    let one = (top, column) == (bottom, right);
    if one && laid.is_some() {
        return Err(refused("a table of blocks numbers its rows itself"));
    }
    let bottom = if one { table.rows.len() - 1 } else { bottom };
    let cad = doc.cad();
    let totals = TotalRows::of(doc, table);
    let ranges = table.canonical_merged_ranges();
    let speaks = |row: usize| whole(&ranges, (row, column))[..2] == [row, column];
    let tied = |row: usize| laid.is_some_and(|laid| tied_in(laid, row, column).is_some());
    let rows: Vec<usize> = (top..=bottom)
        .filter(|row| !is_label(cad, table, *row) && !totals.has(*row))
        .filter(|row| speaks(*row) && !tied(*row))
        .collect();
    if rows.is_empty() {
        return Err(refused("there are no data rows to number"));
    }
    let says = |cell: &TableCell| shows_block(cell) || !cell.text_value().is_empty();
    let other = |row: &usize| {
        let cell = &table.rows[*row].cells[column];
        says(cell) && formula_of(cell) != Some(SERIAL)
    };
    if one && rows.iter().any(other) {
        return Err(refused("the column to number says something already"));
    }
    let title = labels(cad, table).checked_sub(1);
    let title = title.filter(|row| {
        let is_header = row_style_id(style_of(cad, table), table, *row) == HEADER;
        let cell = &table.rows[*row].cells[column];
        is_header && speaks(*row) && !tied(*row) && !says(cell) && cell_hold(cell).is_none()
    });
    let alignments: Vec<i32> = {
        let looks = looks(cad, table);
        rows.iter()
            .map(|row| looks(*row, column).alignment)
            .collect()
    };
    for (row, alignment) in rows.into_iter().zip(alignments) {
        let cell = &mut table.rows[row].cells[column];
        refuse_held(cell_hold(cell))?;
        write_cell(cell, SERIAL);
        if !format_locked(cell) {
            // An amount's format is not a number's.
            set_number_format(cell, None);
            align(cell, aligned(alignment, Some(CellSide::Middle), None));
        }
    }
    if let Some(row) = title {
        write_cell(&mut table.rows[row].cells[column], heading);
    }
    Ok(())
}

#[cfg(test)]
#[path = "table_serials_tests.rs"]
mod tests;
