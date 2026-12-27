//! What the cells of a table keep of ours, a formula AutoCAD cannot read
//! (ADR 0069 D7) and how a text is set (D5), kept beside them too, in the
//! table's extension dictionary. A cell's custom data goes with it when
//! AutoCAD moves its row, but ProgeCAD drops it as it saves, and files below
//! DWG 2010 and DXF 2007 have no place for it; a record stays in all of them.

use acadrust::entities::table::TableCustomData;
use acadrust::entities::{CellValue, Table, TableCell};
use acadrust::objects::ObjectType;
use acadrust::{CadDocument, EntityType, Handle};

use crate::block_data::{read_pairs, write_pairs};
use crate::document::Document;
use crate::table_rules::forget_record;

/// The record's name in the dictionary.
const KEY: &str = "ARQSTUDIOCAD_TABLECELLS";
/// What the names of our custom data begin with.
const OURS: &str = "ARQSTUDIOCAD_";
/// How many rows and columns the table had: the first pair.
const SIZE: &str = "size";
/// The row and the column of the cell the pairs after it are of.
const CELL: &str = "cell";

fn ours(cell: &TableCell) -> impl Iterator<Item = &TableCustomData> {
    let items = cell.custom_data_items.iter();
    items.filter(|item| item.name.starts_with(OURS))
}

fn two((a, b): (usize, usize)) -> String {
    format!("{a} {b}")
}

fn size(table: &Table) -> String {
    two((table.rows.len(), table.columns.len()))
}

/// What the cells of `table` keep, as its record says it; nothing for none.
fn pairs(table: &Table) -> Vec<(String, String)> {
    let mut pairs = Vec::new();
    for (row, cells) in table.rows.iter().enumerate() {
        for (column, cell) in cells.cells.iter().enumerate() {
            let mut items = ours(cell).peekable();
            if items.peek().is_none() {
                continue;
            }
            if pairs.is_empty() {
                pairs.push((SIZE.to_owned(), size(table)));
            }
            pairs.push((CELL.to_owned(), two((row, column))));
            pairs.extend(items.map(|item| (item.name.clone(), item.value.text.clone())));
        }
    }
    pairs
}

fn kept(cad: &CadDocument, h: Handle) -> Vec<(String, String)> {
    let pairs = cad.xrecord(h, KEY).and_then(read_pairs);
    pairs.map_or_else(Vec::new, |(_, pairs)| pairs)
}

/// The custom data `pairs` say, each with the row and the column of its cell;
/// none when they were of a table of another size than `table`, which another
/// program has changed since.
fn said(table: &Table, pairs: Vec<(String, String)>) -> Vec<((usize, usize), TableCustomData)> {
    let mut pairs = pairs.into_iter();
    if pairs.next() != Some((SIZE.to_owned(), size(table))) {
        return Vec::new();
    }
    let mut at = None;
    let mut found = Vec::new();
    for (name, value) in pairs {
        if name == CELL {
            at = value
                .split_once(' ')
                .and_then(|(row, column)| Some((row.parse().ok()?, column.parse().ok()?)));
        } else if let Some(at) = at.filter(|_| name.starts_with(OURS)) {
            let value = CellValue::text(&value);
            found.push((at, TableCustomData { name, value }));
        }
    }
    found
}

/// Gives the cells of the tables of `cad`, just read, what another program,
/// or an old version of the file, took from them. A table with any left in
/// its cells is as they say: they went where the cells did.
pub(crate) fn take_back(cad: &mut CadDocument) {
    let found: Vec<(Handle, Vec<_>)> = cad
        .entities()
        .filter_map(|entity| {
            let EntityType::Table(table) = entity else {
                return None;
            };
            let h = table.common.handle;
            let pairs = kept(cad, h);
            let mut cells = table.rows.iter().flat_map(|row| &row.cells);
            if pairs.is_empty() || cells.any(|cell| ours(cell).next().is_some()) {
                return None;
            }
            Some((h, said(table, pairs)))
        })
        .collect();
    for (h, items) in found {
        let Some(EntityType::Table(table)) = cad.get_entity_mut(h) else {
            continue;
        };
        for ((row, column), item) in items {
            let cells = table.rows.get_mut(row).map(|row| &mut row.cells);
            if let Some(cell) = cells.and_then(|cells| cells.get_mut(column)) {
                cell.custom_data_items.push(item);
            }
        }
    }
}

impl Document {
    /// Makes the record of table `h` say what its cells keep now.
    pub(crate) fn keep_beside(&mut self, h: Handle) {
        let Some(EntityType::Table(table)) = self.cad().get_entity(h) else {
            return;
        };
        let pairs = pairs(table);
        if pairs == kept(self.cad(), h) {
            return;
        }
        self.touch_structure();
        let cad = self.cad_mut();
        if pairs.is_empty() {
            forget_record(cad, h, KEY);
            return;
        }
        let record = cad.ensure_xrecord(h, KEY);
        if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&record) {
            write_pairs(xrecord, pairs);
        }
    }
}

#[cfg(test)]
#[path = "table_beside_tests.rs"]
mod tests;
