//! A table's cells copied, pasted, filled and sorted (ADR 0069 D5), as a
//! spreadsheet does, and with one: outside, cells are text with tabs between
//! them and a line for each row. Inside they keep how they look too.

use std::collections::HashMap;

use acadrust::entities::table::{
    BorderPropertyFlags as B, CellEdgeFlags as E, CellRange, CellStateFlags, CellStyle,
};
use acadrust::entities::{Table, TableCell, TableRow};
use acadrust::{CadDocument, Handle};

use crate::block_table::natural;
use crate::cell_text::{
    NumberFormat, emphasis_of, emphasize, held_text, number_format, number_in, ten_figures, typed,
};
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::formula_value::dated;
use crate::table_block::{look, own_turn, quarters_in, shows_block};
use crate::table_cells::{CellHold, cell_hold, write_cell};
use crate::table_edit::{
    CellBox, cut, follows_blocks, format_locked, is_label, labels, refused, remerge, touches,
    within,
};
use crate::table_flow::Flow;
use crate::table_format::{
    EDGES, border_of, facing, own_style, set_border, set_turn, show_numbers,
};
use crate::table_formulas::{
    as_kept, copy_formula, follow_order, lifted, lifted_cell, number_of, shift,
};
use crate::table_rules::{CellRule, Rules};
use crate::translate::{handle, plain_paragraphs};

/// The bits of a content's flags that say how it shows numbers.
const OF_VALUE: i32 = 3;

/// A cell copied: what was typed in it, and all of it.
#[derive(Clone, Debug, PartialEq)]
struct Copied {
    text: String,
    cell: TableCell,
}

/// What a cell copied names in its drawing, for finding it in another.
#[derive(Clone, Debug, PartialEq, Eq)]
enum Named {
    TextStyle(String),
    Linetype(String),
    Block(String),
}

/// Cells copied from a table, or read from a text. They may be pasted in
/// another drawing.
#[derive(Clone, Debug, PartialEq)]
pub struct CellClip {
    /// The cells, a list for each row, all as long. None: one of a merged
    /// range that goes out of what was copied, as a title over a column;
    /// what is under it when pasted stays.
    rows: Vec<Vec<Option<Copied>>>,
    /// The merged ones, from the first row and column copied.
    merged: Vec<CellBox>,
    /// Whether they say how they look; those of a text do not.
    looks: bool,
    names: HashMap<Handle, Named>,
    /// The row and the column of the first one, where it was copied: the
    /// cells its formulas name are as far from where it is pasted.
    first: (usize, usize),
    /// Whether they were cut: their formulas go on naming the same cells.
    cut: bool,
    /// The rules of the first one, for the cells it is made to look like.
    rules: Vec<CellRule>,
}

/// What the cells selected add up to, as a spreadsheet's status bar says.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct CellSums {
    /// How many hold something.
    pub count: usize,
    /// How many hold a number.
    pub numbers: usize,
    /// The numbers added up, shown as the first one is; empty with none.
    pub sum: String,
    /// Their average, shown so too.
    pub average: String,
}

/// The fields of `text`, whose cells have tabs between them and whose rows
/// end in a line's end. One between quotes may have both in it, and quotes
/// written twice.
fn fields(text: &str) -> Vec<Vec<String>> {
    let text = text.replace("\r\n", "\n").replace('\r', "\n");
    let mut rest = text.strip_suffix('\n').unwrap_or(&text);
    let mut rows = vec![Vec::new()];
    loop {
        let (field, after) = quoted(rest).unwrap_or_else(|| {
            let end = rest.find(['\t', '\n']).unwrap_or(rest.len());
            (rest[..end].to_owned(), &rest[end..])
        });
        rows.last_mut().expect("there is a row").push(field);
        let Some(end) = after.chars().next() else {
            return rows;
        };
        if end == '\n' {
            rows.push(Vec::new());
        }
        rest = &after[1..];
    }
}

/// The field between quotes `text` begins with, and what goes after it; None
/// when it has none. A text that has quotes round it but nothing that needs
/// them has them as its own: spreadsheets add none to it.
fn quoted(text: &str) -> Option<(String, &str)> {
    let mut rest = text.strip_prefix('"')?;
    let mut field = String::new();
    let mut needed = false;
    loop {
        let (part, after) = rest.split_once('"')?;
        field.push_str(part);
        needed |= part.contains(['\t', '\n']);
        match after.strip_prefix('"') {
            Some(more) => {
                field.push('"');
                needed = true;
                rest = more;
            }
            None => {
                let ends = after.is_empty() || after.starts_with(['\t', '\n']);
                return (needed && ends).then_some((field, after));
            }
        }
    }
}

impl CellClip {
    /// The cells of `text`, as spreadsheets copy them; None when it has none.
    pub fn from_text(text: &str) -> Option<Self> {
        if text.is_empty() {
            return None;
        }
        let rows = fields(text);
        let wide = rows.iter().map(Vec::len).max()?;
        let copied = |text: String| {
            Some(Copied {
                text,
                cell: TableCell::new(),
            })
        };
        let filled = |mut row: Vec<String>| {
            row.resize(wide, String::new());
            row.into_iter().map(copied).collect()
        };
        Some(Self {
            rows: rows.into_iter().map(filled).collect(),
            merged: Vec::new(),
            looks: false,
            names: HashMap::new(),
            first: (0, 0),
            cut: false,
            rules: Vec::new(),
        })
    }

    /// The cells `cells` of `table`.
    pub(crate) fn of(cad: &CadDocument, table: &Table, cells: CellBox) -> Self {
        let [top, left, bottom, right] = cells;
        let cut = cut(table, cells);
        let ranges = table.canonical_merged_ranges();
        let mut names = HashMap::new();
        let mut copied = |row: usize, column: usize| {
            if cut.iter().any(|c| touches(c, [row, column, row, column])) {
                return None;
            }
            let cell = &table.rows[row].cells[column];
            let mut new = portable(cell);
            for (edge, _) in EDGES {
                keep_border(table, &ranges, (row, column), edge, &mut new);
            }
            for handle in handles(&mut new).into_iter().filter_map(|h| *h) {
                if let Some(name) = named(cad, handle) {
                    names.insert(handle, name);
                }
            }
            Some(Copied {
                text: said(cell),
                cell: new,
            })
        };
        let rows = (top..=bottom)
            .map(|row| (left..=right).map(|column| copied(row, column)).collect())
            .collect();
        let merged = ranges
            .iter()
            .filter(|range| touches(range, cells) && !cut.contains(range))
            .map(|r| {
                [
                    r.top_row - top,
                    r.left_col - left,
                    r.bottom_row - top,
                    r.right_col - left,
                ]
            })
            .collect();
        Self {
            rows,
            merged,
            looks: true,
            names,
            first: (top, left),
            cut: false,
            rules: Vec::new(),
        }
    }

    /// It as cells cut are pasted: their formulas name the same cells.
    pub fn cut(&self) -> Self {
        Self {
            cut: true,
            ..self.clone()
        }
    }

    /// The rules of its first cell.
    pub(crate) fn rules(&self) -> &[CellRule] {
        &self.rules
    }

    /// How many rows and columns it has.
    pub fn size(&self) -> (usize, usize) {
        (self.rows.len(), self.rows[0].len())
    }

    /// The cells as text: a tab between them and a line for each row, for
    /// other programs. A number is given as it was typed, so they can add it.
    pub fn text(&self) -> String {
        let field = |cell: &Option<Copied>| {
            let text = cell.as_ref().map_or("", |c| c.text.as_str());
            if text.contains(['\t', '\n']) || text.starts_with('"') {
                format!("\"{}\"", text.replace('"', "\"\""))
            } else {
                text.to_owned()
            }
        };
        let row = |row: &Vec<Option<Copied>>| row.iter().map(field).collect::<Vec<_>>().join("\t");
        self.rows.iter().map(row).collect::<Vec<_>>().join("\n")
    }

    /// The cells it takes pasted on `cells`: as many times as it fits there
    /// exactly, down and across, or once from the first one.
    pub fn over(&self, [top, left, bottom, right]: CellBox) -> CellBox {
        let last = |first: usize, last: usize, size: usize| {
            if (last - first + 1).is_multiple_of(size) {
                last
            } else {
                first + size - 1
            }
        };
        let (rows, columns) = self.size();
        [
            top,
            left,
            last(top, bottom, rows),
            last(left, right, columns),
        ]
    }

    /// The cells pasted on `cells` of a table of `rows` and `columns` takes;
    /// what is empty beyond them is left out. The rows may be more.
    pub(crate) fn within(
        &self,
        cells: CellBox,
        rows: usize,
        columns: usize,
    ) -> DocumentResult<CellBox> {
        let [top, left, mut bottom, right] = self.over(cells);
        let says = |cell: &Option<Copied>| {
            cell.as_ref()
                .is_some_and(|c| !c.text.is_empty() || shows_block(&c.cell))
        };
        if right >= columns {
            // It is there once: it does not fit in more.
            let fits = columns - left;
            if self.rows.iter().any(|row| row[fits..].iter().any(says)) {
                return Err(refused("the copied cells are wider than the table"));
            }
        }
        while bottom >= rows && !self.rows[(bottom - top) % self.rows.len()].iter().any(says) {
            bottom -= 1;
        }
        Ok([top, left, bottom, right.min(columns - 1)])
    }

    /// Its cells for the drawing `cad`: what they name, as it is there.
    pub(crate) fn there(&self, cad: &CadDocument) -> Self {
        let found: HashMap<Handle, Option<Handle>> = self
            .names
            .iter()
            .map(|(old, name)| (*old, found(cad, name)))
            .collect();
        let mut new = self.clone();
        for copied in new.rows.iter_mut().flatten().flatten() {
            let block = shows_block(&copied.cell);
            for handle in handles(&mut copied.cell) {
                *handle = handle.and_then(|old| found.get(&old).copied().flatten());
            }
            let gone = copied
                .cell
                .contents
                .iter()
                .any(|c| c.block_handle.is_none());
            if block && gone {
                copied.cell.contents.clear();
                copied.cell.cell_type = TableCell::new().cell_type;
            }
        }
        new
    }

    /// The range its cell `at` is merged in, or that cell alone.
    fn whole(&self, (row, column): (usize, usize)) -> CellBox {
        let has = |[top, left, bottom, right]: &CellBox| {
            (*top..=*bottom).contains(&row) && (*left..=*right).contains(&column)
        };
        self.merged
            .iter()
            .copied()
            .find(has)
            .unwrap_or([row, column, row, column])
    }
}

/// What was typed in `cell`; one with codes, what it shows, and one with a
/// formula, what it gives.
pub(crate) fn said(cell: &TableCell) -> String {
    if shows_block(cell) {
        return String::new();
    }
    held_text(cell).unwrap_or_else(|| plain_paragraphs(cell.text_value()))
}

/// `cell` as it can go anywhere: with no field, lock, link nor data of
/// other programs; a formula stays.
fn portable(cell: &TableCell) -> TableCell {
    let mut new = cell.clone();
    if new.style.is_some() {
        own_style(&mut new);
    }
    let plain = TableCell::new();
    new.state = CellStateFlags::empty();
    new.virtual_edge = plain.virtual_edge;
    new.value_handle = None;
    new.has_linked_data = plain.has_linked_data;
    new.data_link_handle = None;
    new.data_link_rows = plain.data_link_rows;
    new.data_link_columns = plain.data_link_columns;
    new.data_link_unknown = plain.data_link_unknown;
    new.custom_data = plain.custom_data;
    new.custom_data_items = Vec::new();
    Flow::of(cell).put(&mut new);
    copy_formula(cell, &mut new);
    new.geometry_data_flag = 0;
    new.geometry_width_with_gap = 0.0;
    new.geometry_height_with_gap = 0.0;
    new.geometry_handle = None;
    new.geometry = None;
    new.geometries = Vec::new();
    for content in &mut new.contents {
        content.field_handle = None;
        content.value.handle_value = None;
        content.geometry = None;
    }
    new
}

/// What `cell` names in its drawing.
fn handles(cell: &mut TableCell) -> Vec<&mut Option<Handle>> {
    let mut all = Vec::new();
    if let Some(style) = &mut cell.style {
        let CellStyle {
            text_style_handle,
            top_border,
            right_border,
            bottom_border,
            left_border,
            additional_borders,
            ..
        } = style;
        all.push(text_style_handle);
        let more = additional_borders.iter_mut().map(|(_, border)| border);
        for border in [top_border, right_border, bottom_border, left_border]
            .into_iter()
            .chain(more)
        {
            all.push(&mut border.line_type_handle);
        }
    }
    for content in &mut cell.contents {
        all.push(&mut content.text_style_handle);
        all.push(&mut content.block_handle);
    }
    all
}

fn named(cad: &CadDocument, handle: Handle) -> Option<Named> {
    if let Some(style) = cad.text_styles.iter().find(|s| s.handle == handle) {
        return Some(Named::TextStyle(style.name.clone()));
    }
    if let Some(linetype) = cad.line_types.iter().find(|l| l.handle == handle) {
        return Some(Named::Linetype(linetype.name.clone()));
    }
    let block = cad.block_records.iter().find(|b| b.handle == handle)?;
    Some(Named::Block(block.name.clone()))
}

fn found(cad: &CadDocument, name: &Named) -> Option<Handle> {
    match name {
        Named::TextStyle(name) => cad.text_styles.get(name).map(|s| s.handle),
        Named::Linetype(name) => cad.line_types.get(name).map(|l| l.handle),
        Named::Block(name) => cad.block_records.get(name).map(|b| b.handle),
    }
}

/// Whether the line of `cell` at `edge` is seen, when it says so itself.
fn stated(cell: &TableCell, edge: E) -> Option<bool> {
    if cell.virtual_edge as u32 & edge.bits() != 0 {
        return None;
    }
    let border = border_of(cell, edge)?;
    border
        .override_flags
        .contains(B::INVISIBILITY)
        .then_some(!border.invisible)
}

/// Gives `new`, a copy of the cell of `table` at `at`, the line at `edge`
/// that only the cell beside it tells of.
fn keep_border(
    table: &Table,
    ranges: &[CellRange],
    at: (usize, usize),
    edge: E,
    new: &mut TableCell,
) {
    if stated(&table.rows[at.0].cells[at.1], edge).is_some() {
        return;
    }
    let own = whole(ranges, at);
    if (own[0], own[1]) != at {
        return;
    }
    let size = (table.rows.len(), table.columns.len());
    let (other, beside) = facing(ranges, size, own, edge);
    let mut said = beside
        .into_iter()
        .map(|(row, column)| stated(&table.rows[row].cells[column], other));
    if let Some(Some(seen)) = said.next()
        && said.all(|each| each == Some(seen))
    {
        set_border(new, edge, Some(seen));
    }
}

/// The merged range of `ranges` the cell `at` is in, or that cell alone.
pub(crate) fn whole(ranges: &[CellRange], (row, column): (usize, usize)) -> CellBox {
    ranges
        .iter()
        .find(|r| r.contains(row, column))
        .map_or([row, column, row, column], |r| {
            [r.top_row, r.left_col, r.bottom_row, r.right_col]
        })
}

/// Makes the cells beside `cells` of `table`, whose lines were just given,
/// say the same of the lines they share. Where two of them do not agree, the
/// line is seen.
fn agree(table: &mut Table, cells: &[(usize, usize)]) {
    let ranges = table.canonical_merged_ranges();
    let size = (table.rows.len(), table.columns.len());
    let mut lines = Vec::new();
    for &at in cells {
        let own = whole(&ranges, at);
        if (own[0], own[1]) != at {
            continue;
        }
        for (edge, _) in EDGES {
            let seen = stated(&table.rows[at.0].cells[at.1], edge);
            lines.push((seen, at, edge, facing(&ranges, size, own, edge)));
        }
    }
    let given: std::collections::HashSet<_> = cells.iter().copied().collect();
    // What nobody says first, then what is hidden, and last what is seen.
    lines.sort_by_key(|(seen, ..)| *seen);
    for (seen, at, edge, (other, beside)) in lines {
        if seen.is_some() {
            set_border(&mut table.rows[at.0].cells[at.1], edge, seen);
        }
        for (row, column) in beside {
            if seen.is_some() || !given.contains(&(row, column)) {
                set_border(&mut table.rows[row].cells[column], other, seen);
            }
        }
    }
}

fn unfit() -> crate::error::DocumentError {
    refused("the copied cells do not fit the merged ones")
}

/// Puts the cells of `clip` on those of `to`, one after another as many
/// times as they take, so that its first one falls on `from`. `tied` tells
/// the cells that follow the drawing's blocks, which nothing is put on.
pub(crate) fn place(
    table: &mut Table,
    clip: &CellClip,
    from: (usize, usize),
    to: CellBox,
    tied: &dyn Fn(usize, usize) -> bool,
) -> DocumentResult<()> {
    let [top, left, bottom, right] = to;
    let (tall, wide) = clip.size();
    let slot = |at: usize, first: usize, size: usize| (at + size - first % size) % size;
    let source = |row: usize, column: usize| (slot(row, from.0, tall), slot(column, from.1, wide));
    let slots = || (top..=bottom).flat_map(|row| (left..=right).map(move |column| (row, column)));
    let one = (tall, wide) == (1, 1);
    let mut ranges = table.canonical_merged_ranges();
    let inside = |b: CellBox| b[0] >= top && b[1] >= left && b[2] <= bottom && b[3] <= right;
    if clip.looks && !one {
        // The merged cells there give way to those of the copy.
        let mut kept = Vec::new();
        for range in ranges {
            let own = [
                range.top_row,
                range.left_col,
                range.bottom_row,
                range.right_col,
            ];
            if !touches(&range, to) {
                kept.push(range);
            } else if !inside(own) {
                let given = slots()
                    .filter(|(row, column)| range.contains(*row, *column))
                    .any(|(row, column)| {
                        let (i, j) = source(row, column);
                        clip.rows[i][j].is_some()
                    });
                if given {
                    return Err(unfit());
                }
                kept.push(range);
            }
        }
        for (row, column) in slots() {
            let (i, j) = source(row, column);
            let own = clip.whole((i, j));
            // Copied again and again, one may not be there whole.
            let start = (row + own[0])
                .checked_sub(i)
                .zip((column + own[1]).checked_sub(j));
            let (first, across) = start.ok_or_else(unfit)?;
            let new = [
                first,
                across,
                first + own[2] - own[0],
                across + own[3] - own[1],
            ];
            if !inside(new) {
                return Err(unfit());
            }
            if (first, across) == (row, column) && (own[0], own[1]) != (own[2], own[3]) {
                kept.push(CellRange::new(new[0], new[1], new[2], new[3]));
            }
        }
        remerge(table, kept);
        ranges = table.canonical_merged_ranges();
    }
    let mut given = Vec::new();
    for (row, column) in slots() {
        let (i, j) = source(row, column);
        let Some(copied) = &clip.rows[i][j] else {
            continue;
        };
        let own = whole(&ranges, (row, column));
        if (!clip.looks || one) && own != [row, column, row, column] {
            // On merged cells already there: the first one speaks for all,
            // and one cell put on many leaves those that go out of them.
            if (own[0], own[1]) != (row, column) {
                if one || copied.text.is_empty() {
                    continue;
                }
                return Err(unfit());
            }
            if one && !inside(own) {
                continue;
            }
        }
        let cell = &mut table.rows[row].cells[column];
        if !clip.looks && typed(cell).is_some_and(|now| now == as_kept(&copied.text)) {
            continue;
        }
        if tied(row, column) {
            return Err(follows_blocks());
        }
        let hold = cell_hold(cell).filter(|hold| !(clip.looks && *hold == CellHold::Formatted));
        refuse_held(hold)?;
        if clip.looks && format_locked(cell) {
            return Err(refused("the format of a cell is locked"));
        }
        if clip.looks {
            let mut new = copied.cell.clone();
            let far = |to: usize, from: usize| to.cast_signed().wrapping_sub_unsigned(from);
            let (from_row, from_column) = (clip.first.0 + i, clip.first.1 + j);
            if !clip.cut {
                shift(&mut new, far(row, from_row), far(column, from_column));
            }
            new.style_id = cell.style_id;
            // Where it is merged is the table's to say.
            (new.merge_width, new.merge_height) = (cell.merge_width, cell.merge_height);
            new.merged = cell.merged;
            *cell = new;
            given.push((row, column));
        } else {
            write_cell(cell, &copied.text);
        }
    }
    agree(table, &given);
    Ok(())
}

pub(crate) fn refuse_held(hold: Option<CellHold>) -> DocumentResult<()> {
    hold.map_or(Ok(()), |hold| {
        Err(refused(format!(
            "the cell cannot be written in: {}",
            hold.why()
        )))
    })
}

/// Makes the cells `to` of `table` look as the first one of `clip` does;
/// what they hold stays. Those that follow the drawing's blocks, as `tied`
/// tells, keep where it goes and how it shows numbers.
pub(crate) fn paint(
    cad: &CadDocument,
    table: &mut Table,
    clip: &CellClip,
    to: CellBox,
    tied: &dyn Fn(usize, usize) -> bool,
) {
    let Some(like) = clip.rows.iter().flatten().flatten().next() else {
        return;
    };
    let emphasis = emphasis_of(like.cell.text_value());
    let number = number_format(&like.cell);
    let turned = own_turn(&like.cell).map(|turn| quarters_in(turn).unwrap_or_default());
    let flow = Flow::of(&like.cell);
    let looks = like
        .cell
        .contents
        .first()
        .filter(|c| (c.format_override_flags | c.format_property_flags) & !OF_VALUE != 0);
    let cut = cut(table, to);
    let [top, left, bottom, right] = to;
    let mut given = Vec::new();
    for row in top..=bottom {
        for column in left..=right {
            if cut.iter().any(|c| touches(c, [row, column, row, column])) {
                continue;
            }
            let tied = tied(row, column);
            let side = look(cad, table, row, column).alignment;
            let cell = &mut table.rows[row].cells[column];
            if !tied {
                show_numbers(cell, number.as_ref());
            }
            cell.style.clone_from(&like.cell.style);
            cell.virtual_edge = 0;
            if looks.is_some() && cell.contents.is_empty() {
                cell.set_text("");
            }
            for content in &mut cell.contents {
                content.format_override_flags &= OF_VALUE;
                content.format_property_flags &= OF_VALUE;
                if let Some(like) = looks {
                    content.format_override_flags |= like.format_override_flags & !OF_VALUE;
                    content.format_property_flags |= like.format_property_flags & !OF_VALUE;
                    content.color = like.color;
                    content.text_height = like.text_height;
                    content.text_style_handle = like.text_style_handle;
                    content.text_style_name.clone_from(&like.text_style_name);
                    content.alignment = like.alignment;
                }
                content.geometry = None;
            }
            if !tied && !shows_block(cell) {
                set_turn(cell, turned);
                flow.put(cell);
            }
            if tied {
                crate::table_edit::align(cell, side);
            }
            let face = look(cad, table, row, column).face(cad);
            let cell = &mut table.rows[row].cells[column];
            emphasize(cell, &face, |each| *each = emphasis);
            given.push((row, column));
        }
    }
    agree(table, &given);
}

/// What a cell is sorted by: numbers, dates among them, go before texts.
#[derive(PartialEq, PartialOrd)]
enum Key {
    Number(f64),
    Text(Vec<crate::block_table::Part>, String),
}

/// The number `cell` holds, its formula gives or its text writes.
pub(crate) fn value(cell: &TableCell) -> Option<f64> {
    number_in(cell).or_else(|| NumberFormat::default().number(&held_text(cell)?))
}

fn key(cell: &TableCell) -> Option<Key> {
    let text = said(cell);
    if text.trim().is_empty() {
        return None;
    }
    let number = value(cell).or_else(|| dated(text.trim()).map(|(number, _)| number));
    Some(number.map_or_else(|| Key::Text(natural(&text), text), Key::Number))
}

/// The rows of `table` that sorting from `first` to `last` moves: those, or
/// all the data rows when it is one alone; never the title nor the header.
fn sorted_rows(cad: &CadDocument, table: &Table, first: usize, last: usize) -> (usize, usize) {
    let top = labels(cad, table);
    let data = (top, table.rows.len() - 1);
    if first == last {
        return data;
    }
    let first = (first..=last)
        .find(|row| !is_label(cad, table, *row))
        .unwrap_or(last);
    // Only the titles over the data: all of it.
    if first >= last { data } else { (first, last) }
}

/// Sorts rows of `table` by what they say in the first column of `cells`;
/// empty ones go last. Returns from which row each one comes, for all of
/// them. The lines between the cells stay where they are.
pub(crate) fn sort(
    cad: &CadDocument,
    table: &mut Table,
    cells: CellBox,
    descending: bool,
) -> DocumentResult<Vec<usize>> {
    let (first, last) = sorted_rows(cad, table, cells[0], cells[2]);
    let mut order: Vec<usize> = (0..table.rows.len()).collect();
    if first >= last {
        return Ok(order);
    }
    let mut ranges = table.canonical_merged_ranges();
    let here = |range: &CellRange| range.top_row <= last && range.bottom_row >= first;
    if ranges.iter().any(|r| here(r) && r.top_row != r.bottom_row) {
        return Err(refused("rows with cells merged down cannot be sorted"));
    }
    let moved = &table.rows[first..=last];
    if moved
        .iter()
        .flat_map(|row| &row.cells)
        .any(|cell| cell_hold(cell) == Some(CellHold::Field))
    {
        // One of another kind may name the cells it was beside.
        return Err(refused("rows with fields cannot be sorted"));
    }
    let keys: Vec<Option<Key>> = (0..table.rows.len())
        .map(|row| {
            let own = whole(&ranges, (row, cells[1]));
            key(&table.rows[own[0]].cells[own[1]])
        })
        .collect();
    order[first..=last].sort_by(|a, b| {
        let (a, b) = (&keys[*a], &keys[*b]);
        b.is_some().cmp(&a.is_some()).then_with(|| {
            let way = a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal);
            if descending { way.reverse() } else { way }
        })
    });
    if order.iter().enumerate().all(|(to, from)| to == *from) {
        return Ok(order);
    }
    let old: Vec<TableRow> = table.rows.clone();
    for (to, from) in order.iter().enumerate().take(last + 1).skip(first) {
        let mut row = old[*from].clone();
        for (cell, there) in row.cells.iter_mut().zip(&old[to].cells) {
            keep_lines(cell, there);
        }
        table.rows[to] = row;
    }
    let mut back = vec![0; order.len()];
    for (to, from) in order.iter().enumerate() {
        back[*from] = to;
    }
    for range in ranges.iter_mut().filter(|range| here(range)) {
        range.top_row = back[range.top_row];
        range.bottom_row = range.top_row;
    }
    remerge(table, ranges);
    follow_order(table, |row| back[row]);
    Ok(order)
}

/// Gives `cell` the lines round it that `there`, the one in its new place,
/// had.
fn keep_lines(cell: &mut TableCell, there: &TableCell) {
    let same = EDGES
        .iter()
        .all(|(edge, _)| border_of(cell, *edge) == border_of(there, *edge));
    if same && cell.virtual_edge == there.virtual_edge {
        return;
    }
    let mut lines = there.clone();
    let lines = own_style(&mut lines);
    let style = own_style(cell);
    style.top_border.clone_from(&lines.top_border);
    style.right_border.clone_from(&lines.right_border);
    style.bottom_border.clone_from(&lines.bottom_border);
    style.left_border.clone_from(&lines.left_border);
    style.applied_border_edges = lines.applied_border_edges;
    style
        .additional_borders
        .clone_from(&lines.additional_borders);
    cell.virtual_edge = there.virtual_edge;
}

impl Document {
    /// Copies the cells `cells` of table `id`: what they say and how they
    /// look.
    pub fn copy_table_cells(&self, id: EntityId, cells: CellBox) -> DocumentResult<CellClip> {
        let table = self.table_of_cells(id)?;
        let cells = within(table, cells)?;
        let mut clip = CellClip::of(self.cad(), &lifted(self.cad(), table), cells);
        clip.rules = Rules::of(self.cad(), handle(id)).at((cells[0], cells[1]));
        Ok(clip)
    }

    /// What the cells `cells` of table `id` add up to.
    pub fn table_sums(&self, id: EntityId, cells: CellBox) -> DocumentResult<CellSums> {
        let table = self.table_of_cells(id)?;
        let [top, left, bottom, right] = within(table, cells)?;
        let cut = cut(table, cells);
        let size = (table.rows.len(), table.columns.len());
        let currencies = self.currencies().unwrap_or_default();
        let (mut sums, mut sum) = (CellSums::default(), 0.0);
        let mut format = None;
        for row in top..=bottom {
            for column in left..=right {
                let cell = &table.rows[row].cells[column];
                let own = lifted_cell(self.cad(), cell, size);
                let cell = own.as_ref().unwrap_or(cell);
                if said(cell).is_empty()
                    || cut.iter().any(|c| touches(c, [row, column, row, column]))
                {
                    continue;
                }
                sums.count += 1;
                let number = number_of(cell, &currencies);
                if let Some(number) = number {
                    sums.numbers += 1;
                    sum += number;
                    let own = number_format(cell);
                    format.get_or_insert(own);
                }
            }
        }
        if let Some(format) = format {
            let shown = |number: f64| match &format {
                Some(format) => format.shows(number),
                None => ten_figures(number),
            };
            sums.sum = shown(sum);
            sums.average = shown(sum / sums.numbers as f64);
        }
        Ok(sums)
    }
}

#[cfg(test)]
#[path = "table_clip_tests.rs"]
mod tests;
