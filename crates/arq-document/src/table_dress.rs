//! The number formats a table style gives its cells (ADR 0069 D6). A cell with
//! none of its own shows its numbers in that of its cell style: it is kept
//! with the number alone, where AutoCAD keeps it, and not as the cell's, so it
//! changes with the style.

use acadrust::entities::Table;
use acadrust::entities::table::{TableCell, ValueUnitType};
use acadrust::objects::TableStyle;

use crate::cell_text::{NumberFormat, has_own_format, inherit_format, number_format, picture_of};
use crate::table_block::shows_block;
use crate::table_scale::cell_style_id;

/// The formats the cell styles of a table style have, by their number.
pub(crate) struct Formats<'a> {
    style: Option<&'a TableStyle>,
    given: Vec<(i32, NumberFormat)>,
}

impl<'a> Formats<'a> {
    pub(crate) fn of(style: Option<&'a TableStyle>) -> Self {
        let read = |picture: &str, unit: i32| {
            let unit = ValueUnitType::from(u32::try_from(unit).ok()?);
            NumberFormat::read(picture, unit)
        };
        let given = style.map_or_else(Vec::new, |style| {
            if style.modern_overrides.is_empty() {
                let rows = [
                    (1, &style.title_row_style),
                    (2, &style.header_row_style),
                    (3, &style.data_row_style),
                ];
                rows.into_iter()
                    .filter_map(|(id, row)| Some((id, read(&row.format_string, row.unit_type)?)))
                    .collect()
            } else {
                let cells = style.cell_styles();
                cells
                    .filter_map(|named| {
                        let format = &named.cell_style.content_format;
                        let read = read(&format.value_format_string, format.value_unit_type);
                        Some((named.id, read?))
                    })
                    .collect()
            }
        });
        Self { style, given }
    }

    pub(crate) fn is_empty(&self) -> bool {
        self.given.is_empty()
    }

    /// The format the cell style of the cell of `table` at `row` and `column`
    /// has.
    pub(crate) fn at(&self, table: &Table, row: usize, column: usize) -> Option<&NumberFormat> {
        if self.given.is_empty() {
            return None;
        }
        let id = cell_style_id(self.style, table, row, column);
        let mut given = self.given.iter();
        given.find(|(own, _)| *own == id).map(|(_, format)| format)
    }

    /// Whether `picture` is that of one of them.
    fn has(&self, picture: &str) -> bool {
        self.given
            .iter()
            .any(|(_, format)| format.picture() == picture)
    }
}

/// Makes the cell of `table` at `row` and `column`, about to be written in,
/// take what is written in the format `formats` gives it.
pub(crate) fn dress_cell(formats: &Formats<'_>, table: &mut Table, row: usize, column: usize) {
    let format = formats.at(table, row, column).cloned();
    let cell = &mut table.rows[row].cells[column];
    if format.is_none() || shows_block(cell) || has_own_format(cell) {
        return;
    }
    if cell.contents.is_empty() {
        cell.set_text("");
    }
    if picture_of(cell).is_none() {
        inherit_format(cell, format.as_ref());
    }
}

/// Shows the numbers of `table` as `now` gives, where they were as `was` gave
/// or in no format; the cells with one of their own keep it.
pub(crate) fn dress(table: &mut Table, was: &Formats<'_>, now: &Formats<'_>) {
    if was.is_empty() && now.is_empty() {
        return;
    }
    for row in 0..table.rows.len() {
        for column in 0..table.rows[row].cells.len() {
            let cell = &table.rows[row].cells[column];
            if cell.contents.is_empty() || shows_block(cell) || has_own_format(cell) {
                continue;
            }
            // Version 2007 keeps the cell's own there too.
            let kept = |picture| !(was.has(picture) || now.has(picture));
            if picture_of(cell).is_some_and(kept) {
                continue;
            }
            let format = now.at(table, row, column).cloned();
            let cell: &mut TableCell = &mut table.rows[row].cells[column];
            if number_format(cell) != format {
                inherit_format(cell, format.as_ref());
            }
        }
    }
}

#[cfg(test)]
#[path = "table_dress_tests.rs"]
mod tests;
