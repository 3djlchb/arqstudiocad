//! A table's rows, columns and cells edited (ADR 0069 D5): rows and columns
//! put in and taken out, their sizes, cells merged and set apart, and where
//! their contents go. A table made from the drawing's blocks (D9) takes the
//! same changes through its configuration, so it goes on following them.

use acadrust::CadDocument;
use acadrust::entities::table::{
    CellRange, CellStateFlags, CellStylePropertyFlags as P, CellStyleType,
};
use acadrust::entities::{CellStyle, Table, TableCell, TableRow};

use crate::block_table::{BlockColumn, BlockField, Laid};
use crate::block_table_live::tied_in;
use crate::cell_text::emphasize;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::formula::CellFunction;
use crate::table_block::{SPARE, Sheet, looks, shows_block};
use crate::table_cells::{cell_hold, write_cell};
use crate::table_clip::refuse_held;
use crate::table_clip::{CellClip, paint, place, sort};
use crate::table_designs::{DesignOptions, TableDesign, undress};
use crate::table_dress::{Formats, dress};
use crate::table_flow::{Flow, Over, Room};
use crate::table_format::{CellFormat, format_cells};
use crate::table_formulas::{Way, calculate, follow, follow_cell, lifted, total};
use crate::table_lists::{CellList, list_cells};
use crate::table_made::{MOST_CELLS, MOST_COLUMNS};
use crate::table_props::shared;
use crate::table_rules::{RuleChange, Rules};
use crate::table_scale::{merges, row_style_id, style_of};
use crate::table_serials::{number, number_as, numbered};
use crate::table_totals::{
    Along, Subtotals, TotalRows, data_over, data_to_sort, forget, join as join_totals, subtotal,
    total_row, write_total,
};
use crate::text_list::{check_mark, hang};
use crate::translate::handle;

/// Cells of a table: first row and column, last row and column.
pub type CellBox = [usize; 4];

/// How the cells of a box are merged.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MergeHow {
    /// All in one.
    All,
    /// Those of each row.
    Rows,
    /// Those of each column.
    Columns,
}

/// Where a cell has what it holds, across it or up it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CellSide {
    /// At the left, or the top.
    Start,
    /// In the middle.
    Middle,
    /// At the right, or the bottom.
    End,
}

/// A change to a table.
#[derive(Clone, Debug, PartialEq)]
pub enum TableEdit {
    /// Puts `count` rows beside row `row` and like it, after it or before
    /// it; never over the title or the header, whose neighbors are data rows.
    InsertRows {
        /// The row beside them.
        row: usize,
        /// How many.
        count: usize,
        /// Whether they go after it.
        after: bool,
    },
    /// Puts `count` columns beside column `column` and like it.
    InsertColumns {
        /// The column beside them.
        column: usize,
        /// How many.
        count: usize,
        /// Whether they go after it.
        after: bool,
    },
    /// Takes out rows, from the first to the last.
    RemoveRows(usize, usize),
    /// Takes out columns, from the first to the last.
    RemoveColumns(usize, usize),
    /// Gives columns a width and rows a height; no row is lower than its
    /// texts need.
    Sizes {
        /// The columns and their widths.
        columns: Vec<(usize, f64)>,
        /// The rows and their heights.
        rows: Vec<(usize, f64)>,
    },
    /// Makes the table so wide and so high, its columns and its rows in the
    /// proportion they have; no row is lower than its texts need.
    Whole {
        /// How wide, if it changes.
        width: Option<f64>,
        /// How high, if it changes.
        height: Option<f64>,
    },
    /// Gives the table another table style, by its name; what its cells have
    /// of their own stays.
    Style(String),
    /// Gives the table a predefined design, made from its table style; with
    /// None, the table style it had before.
    Design {
        /// The design.
        design: Option<TableDesign>,
        /// What its table style is called, if the drawing has none like it.
        name: String,
    },
    /// Shows these parts of the table's design.
    Look(DesignOptions),
    /// Changes the rules that give the table's cells a format (D13).
    Rules(RuleChange),
    /// Makes the columns of the box alike, sharing the width they have; all
    /// the table's, when the box is in one.
    EvenColumns(CellBox),
    /// Makes the rows of the box as high as the highest; all the data rows,
    /// when the box is in one.
    EvenRows(CellBox),
    /// Makes the columns and the rows of the box as large as what they hold.
    Fit {
        /// The cells.
        cells: CellBox,
        /// Whether its columns are fitted.
        columns: bool,
        /// Whether its rows are.
        rows: bool,
    },
    /// Merges the cells of the box, which keep the first of their contents.
    Merge(CellBox, MergeHow),
    /// Sets apart the merged cells the box touches.
    Unmerge(CellBox),
    /// Moves what the cells of the box hold, across them, up them, or both.
    Align {
        /// The cells.
        cells: CellBox,
        /// Across them.
        across: Option<CellSide>,
        /// Up them.
        up: Option<CellSide>,
    },
    /// Changes how the cells of the box look.
    Format(CellBox, CellFormat),
    /// Changes the lists of the texts of the box.
    List(CellBox, CellList),
    /// Puts copied cells on the box, as many times as they fit in it exactly
    /// or else once from its first cell; past the last row, on new ones.
    Paste(CellBox, Box<CellClip>),
    /// Copies the cells of the first box, again and again, over the second.
    Fill(CellBox, CellBox),
    /// Makes the cells of the box look as the first one copied.
    Paint(CellBox, Box<CellClip>),
    /// Adds up the numbers of the box, or their mean or how many there are,
    /// column by column: with several rows, in the empty one under them or a
    /// new one; with one row, in its cells, those over them or at their left.
    /// Cells with such formulas alone are given the other function.
    Total(CellBox, CellFunction),
    /// Numbers the data rows of the box one after another, in its first
    /// column; with one cell, those from its own to the last, where that
    /// column says nothing yet.
    Number {
        /// The cells.
        cells: CellBox,
        /// What the column's heading says, if it says nothing.
        heading: String,
    },
    /// Puts at the end a row with the total of each column of numbers, named
    /// so in the first column, in place of the one there is; None takes that
    /// one out.
    TotalRow(Option<String>),
    /// Puts a subtotal under each group of rows, in place of all the totals
    /// there are; None takes those out.
    Subtotals(Option<Subtotals>),
    /// Sorts the rows of the box, or all the data rows when it is in one,
    /// by its first column.
    Sort {
        /// The cells.
        cells: CellBox,
        /// Whether the greatest goes first.
        descending: bool,
    },
}

pub(crate) fn refused(message: impl Into<String>) -> DocumentError {
    DocumentError::UnsupportedOperation(message.into())
}

pub(crate) fn follows_blocks() -> DocumentError {
    refused("these cells come from the blocks of the drawing")
}

/// A cell with nothing in it and the format of `cell`.
fn blank_like(cell: &TableCell) -> TableCell {
    let mut new = TableCell::new();
    new.style.clone_from(&cell.style);
    new.style_id = cell.style_id;
    if !shows_block(cell) {
        Flow::of(cell).put(&mut new);
        new.contents.clone_from(&cell.contents);
        for content in &mut new.contents {
            content.field_handle = None;
        }
        write_cell(&mut new, "");
    }
    new
}

/// Whether row `row` of `table` is a title or a header.
pub(crate) fn is_label(cad: &CadDocument, table: &Table, row: usize) -> bool {
    matches!(row_style_id(style_of(cad, table), table, row), 1 | 2)
}

/// How many rows `table` has over its data ones: its title and its header.
pub(crate) fn labels(cad: &CadDocument, table: &Table) -> usize {
    (0..table.rows.len())
        .take_while(|row| is_label(cad, table, *row))
        .count()
}

/// The row one put beside row `row` of `table` is like: that one, or the
/// first data row for a title or a header; None when there is none.
fn model(cad: &CadDocument, table: &Table, row: usize) -> Option<usize> {
    [row]
        .into_iter()
        .chain(0..table.rows.len())
        .find(|row| !is_label(cad, table, *row))
}

/// Puts `count` rows in `table` before its row `at`, empty and like row
/// `like`, or plain data rows. A merged range they fall in goes on through
/// them.
pub(crate) fn put_rows(table: &mut Table, at: usize, count: usize, like: Option<usize>) {
    let row = if let Some(old) = like.map(|row| &table.rows[row]) {
        TableRow {
            cells: old.cells.iter().map(blank_like).collect(),
            ..old.clone()
        }
    } else {
        let mut row = TableRow::new(table.columns.len());
        // Raised to what its texts need.
        (row.style_id, row.height) = (3, 0.0);
        row
    };
    let ranges = table
        .canonical_merged_ranges()
        .into_iter()
        .map(|mut range| {
            (range.top_row, range.bottom_row) =
                moved_apart((range.top_row, range.bottom_row), at, count);
            range
        })
        .collect();
    table.rows.splice(at..at, vec![row; count]);
    remerge(table, ranges);
    follow(table, Way::Rows, |row| {
        Some(moved_apart((row, row), at, count).0)
    });
    join(table, Over::Column, at, count);
}

/// Merges each of the `count` rows just put in `table` at `at` whose cell style
/// says so.
fn merge_new(cad: &CadDocument, table: &mut Table, at: usize, count: usize) {
    let style = style_of(cad, table);
    let last = table.columns.len() - 1;
    if last == 0 || !merges(style, row_style_id(style, table, at)) {
        return;
    }
    let mut ranges = table.canonical_merged_ranges();
    let new = at..at + count;
    ranges.retain(|range| range.bottom_row < new.start || range.top_row >= new.end);
    ranges.extend(new.map(|row| CellRange::new(row, 0, row, last)));
    remerge(table, ranges);
}

/// Makes the cells just put in a table, `count` rows or columns from `at`,
/// part of those a text is centered over where they went in between two of
/// them, and only there.
fn join(table: &mut Table, over: Over, at: usize, count: usize) {
    let (rows, columns) = (table.rows.len(), table.columns.len());
    let (slots, others) = match over {
        Over::Column => (rows, columns),
        Over::Row => (columns, rows),
    };
    let place = |slot: usize, other: usize| match over {
        Over::Column => (slot, other),
        Over::Row => (other, slot),
    };
    for other in 0..others {
        let has = |slot: usize| {
            let (row, column) = place(slot, other);
            Flow::of(&table.rows[row].cells[column]).over == Some(over)
        };
        let between = at > 0 && at + count < slots && has(at - 1) && has(at + count);
        for slot in at..at + count {
            let (row, column) = place(slot, other);
            Flow::change(&mut table.rows[row].cells[column], |flow| {
                if between {
                    flow.over = Some(over);
                } else if flow.over == Some(over) {
                    flow.over = None;
                }
            });
        }
    }
}

/// The first and last slots of a range after `count` were put before `at`.
fn moved_apart((first, last): (usize, usize), at: usize, count: usize) -> (usize, usize) {
    let after = |slot: usize| if at <= slot { slot + count } else { slot };
    (after(first), after(last))
}

/// The first and last slots of a range after those from `from` to `to` were
/// taken out; None when none of its own is left.
fn moved_together((first, last): (usize, usize), from: usize, to: usize) -> Option<(usize, usize)> {
    if from <= first && last <= to {
        return None;
    }
    let gone = to - from + 1;
    let new_first = if first > to {
        first - gone
    } else {
        first.min(from)
    };
    let new_last = if last > to {
        last - gone
    } else if last >= from {
        from - 1
    } else {
        last
    };
    Some((new_first, new_last))
}

/// Makes `ranges` the merged cells of `table`, and no others.
pub(crate) fn remerge(table: &mut Table, ranges: Vec<CellRange>) {
    for cell in table.rows.iter_mut().flat_map(|row| &mut row.cells) {
        (cell.merge_width, cell.merge_height, cell.merged) = (1, 1, 0);
    }
    table.merged_ranges = ranges;
    table.merged_ranges.retain(|range| range.cell_count() > 1);
    // Merging the last one marks the cells of all, once.
    if let Some(last) = table.merged_ranges.pop() {
        table.merge_cells(last);
    }
    for range in &mut table.break_ranges {
        range.end_row = i32::try_from(table.rows.len() - 1).unwrap_or(i32::MAX);
    }
}

fn put_columns(cad: &CadDocument, table: &mut Table, column: usize, at: usize, count: usize) {
    let old = table.columns.len();
    let mut ranges = table.canonical_merged_ranges();
    if old == 1 {
        // A title goes over the new ones too.
        let titles = (0..table.rows.len())
            .filter(|row| row_style_id(style_of(cad, table), table, *row) == 1);
        ranges.extend(titles.map(|row| CellRange::new(row, 0, row, 0)));
    }
    for range in &mut ranges {
        // One over every column goes on being.
        if range.left_col == 0 && range.right_col == old - 1 {
            if at == 0 {
                // What it says goes with its first cell.
                let cells = &mut table.rows[range.top_row].cells;
                let blank = blank_like(&cells[0]);
                let said = std::mem::replace(&mut cells[0], blank.clone());
                let others = std::iter::repeat_n(blank, count - 1);
                cells.splice(0..0, std::iter::once(said).chain(others));
            }
            range.right_col = old - 1 + count;
        } else {
            (range.left_col, range.right_col) =
                moved_apart((range.left_col, range.right_col), at, count);
        }
    }
    let own = table.columns[column].clone();
    table.columns.splice(at..at, vec![own; count]);
    let wide = table.columns.len();
    for row in table.rows.iter_mut().filter(|row| row.cells.len() < wide) {
        let blank = blank_like(&row.cells[column]);
        row.cells.splice(at..at, vec![blank; count]);
    }
    remerge(table, ranges);
    follow(table, Way::Columns, |column| {
        Some(moved_apart((column, column), at, count).0)
    });
    join(table, Over::Row, at, count);
}

/// Makes the cell at `to` of `table` say what the one at `from`, about to be
/// taken out, says for the merged range both are in.
fn pass_on(table: &mut Table, from: (usize, usize), to: (usize, usize)) {
    let said = std::mem::replace(&mut table.rows[from.0].cells[from.1], TableCell::new());
    table.rows[to.0].cells[to.1] = said;
    follow_cell(table, from, to);
}

/// Takes out of `table` the rows from `first` to `last`; merged cells that
/// only lose some of their rows keep what they say.
pub(crate) fn take_rows(cad: &CadDocument, table: &mut Table, first: usize, last: usize) {
    let mut ids: Vec<i32> = (0..table.rows.len())
        .map(|row| row_style_id(style_of(cad, table), table, row))
        .collect();
    let mut ranges = Vec::new();
    for mut range in table.canonical_merged_ranges() {
        let rows = (range.top_row, range.bottom_row);
        let Some((top, bottom)) = moved_together(rows, first, last) else {
            continue;
        };
        if (first..=last).contains(&range.top_row) {
            pass_on(
                table,
                (range.top_row, range.left_col),
                (last + 1, range.left_col),
            );
        }
        (range.top_row, range.bottom_row) = (top, bottom);
        ranges.push(range);
    }
    table.rows.drain(first..=last);
    ids.drain(first..=last);
    keep_kinds(cad, table, &ids);
    remerge(table, ranges);
    follow(table, Way::Rows, |row| {
        Some(moved_together((row, row), first, last)?.0)
    });
}

fn take_columns(table: &mut Table, first: usize, last: usize) {
    let mut ranges = Vec::new();
    for mut range in table.canonical_merged_ranges() {
        let columns = (range.left_col, range.right_col);
        let Some((left, right)) = moved_together(columns, first, last) else {
            continue;
        };
        if (first..=last).contains(&range.left_col) {
            pass_on(
                table,
                (range.top_row, range.left_col),
                (range.top_row, last + 1),
            );
        }
        (range.left_col, range.right_col) = (left, right);
        ranges.push(range);
    }
    table.columns.drain(first..=last);
    for row in &mut table.rows {
        row.cells.drain(first..=last);
    }
    remerge(table, ranges);
    follow(table, Way::Columns, |column| {
        Some(moved_together((column, column), first, last)?.0)
    });
}

/// Gives each row of `table` the cell style it had, `ids`, when others were
/// taken out over it: a row that names none has that of its place.
fn keep_kinds(cad: &CadDocument, table: &mut Table, ids: &[i32]) {
    let title = ids.first() == Some(&1);
    let header = ids.get(usize::from(title)) == Some(&2);
    let own = table.legacy_style_override.as_ref();
    let style = style_of(cad, table);
    let has_title = !own
        .and_then(|o| o.title_suppressed)
        .unwrap_or(style.is_some_and(|s| s.title_suppressed));
    let has_header = !own
        .and_then(|o| o.header_suppressed)
        .unwrap_or(style.is_some_and(|s| s.header_suppressed));
    // Below R2010 a table has no more than whether it has them.
    if title != has_title || header != has_header {
        let own = table.legacy_style_override.get_or_insert_default();
        if title != has_title {
            own.flags |= 1;
            own.title_suppressed = Some(!title);
        }
        if header != has_header {
            own.flags |= 2;
            own.header_suppressed = Some(!header);
        }
        table.override_flag = true;
    }
    for (row, id) in ids.iter().enumerate() {
        if row_style_id(style_of(cad, table), table, row) != *id {
            table.rows[row].style_id = *id;
        }
    }
}

/// Whether how `cell` looks is locked.
pub(crate) fn format_locked(cell: &TableCell) -> bool {
    let kept = CellStateFlags::FORMAT_LOCKED | CellStateFlags::FORMAT_READ_ONLY;
    cell.state.intersects(kept)
}

/// Refuses to change how the cells `cells` of `table` look when that of one
/// is locked.
fn unlocked(table: &Table, [top, left, bottom, right]: CellBox) -> DocumentResult<()> {
    let mut cells = table.rows[top..=bottom]
        .iter()
        .flat_map(|row| &row.cells[left..=right]);
    (!cells.any(format_locked))
        .then_some(())
        .ok_or_else(|| refused("the format of a cell is locked"))
}

/// Puts what `cell` holds where `alignment` says.
pub(crate) fn align(cell: &mut TableCell, alignment: i32) {
    let bit = P::ALIGNMENT.bits() as i32;
    // What the content says itself would hide what the cell does.
    for content in &mut cell.contents {
        content.format_property_flags &= !bit;
        content.format_override_flags &= !bit;
    }
    let style = cell.style.get_or_insert_with(|| CellStyle {
        style_type: CellStyleType::Cell,
        ..CellStyle::new()
    });
    style.alignment = alignment;
    if style.legacy_override_bits {
        style.property_flags |= P::ALIGNMENT;
    } else {
        style.override_flags |= bit;
    }
}

/// `now`, 1 to 9 along each row, moved only across, or only up.
pub(crate) fn aligned(now: i32, across: Option<CellSide>, up: Option<CellSide>) -> i32 {
    let now = if (1..=9).contains(&now) { now } else { 5 } - 1;
    let at = |side: Option<CellSide>, old: i32| match side {
        None => old,
        Some(CellSide::Start) => 0,
        Some(CellSide::Middle) => 1,
        Some(CellSide::End) => 2,
    };
    3 * at(up, now / 3) + at(across, now % 3) + 1
}

/// `cells`, if `table` has them.
pub(crate) fn within(table: &Table, cells: CellBox) -> DocumentResult<CellBox> {
    let [top, left, bottom, right] = cells;
    let inside = bottom < table.rows.len() && right < table.columns.len();
    (inside && top <= bottom && left <= right)
        .then_some(cells)
        .ok_or_else(|| refused("the table has no such cells"))
}

pub(crate) fn touches(range: &CellRange, [top, left, bottom, right]: CellBox) -> bool {
    range.top_row <= bottom
        && range.bottom_row >= top
        && range.left_col <= right
        && range.right_col >= left
}

/// The merged cells of `table` that `cells` has a part of only, as whole
/// columns have of a title over them all.
pub(crate) fn cut(table: &Table, cells: CellBox) -> Vec<CellRange> {
    let [top, left, bottom, right] = cells;
    let mut ranges = table.canonical_merged_ranges();
    ranges.retain(|range| {
        let inside = range.top_row >= top
            && range.bottom_row <= bottom
            && range.left_col >= left
            && range.right_col <= right;
        touches(range, cells) && !inside
    });
    ranges
}

/// The boxes `cells` is merged into, but those of one cell.
fn parts([top, left, bottom, right]: CellBox, how: MergeHow) -> Vec<CellBox> {
    let parts: Vec<CellBox> = match how {
        MergeHow::All => vec![[top, left, bottom, right]],
        MergeHow::Rows => (top..=bottom).map(|r| [r, left, r, right]).collect(),
        MergeHow::Columns => (left..=right).map(|c| [top, c, bottom, c]).collect(),
    };
    let several = |[t, l, b, r]: &CellBox| (t, l) != (b, r);
    parts.into_iter().filter(several).collect()
}

/// Gathers what the cells of a box of `table` hold, about to be merged: the
/// first there is, with its format, in the first one.
fn gather(table: &mut Table, [top, left, bottom, right]: CellBox) -> DocumentResult<()> {
    let slots = || (top..=bottom).flat_map(|r| (left..=right).map(move |c| (r, c)));
    let filled = |cell: &TableCell| shows_block(cell) || !cell.text_value().is_empty();
    let first = slots().find(|(r, c)| filled(&table.rows[*r].cells[*c]));
    if let Some((row, column)) = first.filter(|at| *at != (top, left)) {
        let blank = blank_like(&table.rows[row].cells[column]);
        let said = std::mem::replace(&mut table.rows[row].cells[column], blank);
        table.rows[top].cells[left] = said;
        follow_cell(table, (row, column), (top, left));
    }
    let kept =
        CellStateFlags::CONTENT_LOCKED | CellStateFlags::CONTENT_READ_ONLY | CellStateFlags::LINKED;
    for (row, column) in slots().skip(1) {
        let cell = &mut table.rows[row].cells[column];
        if filled(cell) {
            if cell.state.intersects(kept) {
                return Err(refused("a locked cell would lose what it says"));
            }
            *cell = blank_like(cell);
        }
    }
    Ok(())
}

impl Document {
    /// Changes table `id` as `edit` says, its rows as high as they then need
    /// and its block made again. Returns whether anything changed.
    pub fn edit_table(&mut self, id: EntityId, edit: &TableEdit) -> DocumentResult<bool> {
        if let Some(hold) = self.table_grid(id)?.hold {
            return Err(refused(format!(
                "the table's cells cannot be changed: {}",
                hold.why()
            )));
        }
        Self::check_edit(self.table_of_cells(id)?, edit)?;
        match edit {
            TableEdit::Design { design, name } => return self.design_table(id, *design, name),
            TableEdit::Look(options) => return self.show_design(id, *options),
            TableEdit::Rules(change) => return self.change_rules(id, change),
            _ => {}
        }
        let mut laid = self.laid_now(id);
        if let Some(laid) = &laid
            && let Some(done) = self.edit_block_table(id, laid, edit)?
        {
            return Ok(done);
        }
        let old = &*lifted(self.cad(), self.table_of_cells(id)?);
        let mut table = old.clone();
        // Rows nobody gave a height follow what they hold.
        let mut along = Along {
            free: self.free_rows(old, laid.as_ref()),
            rules: Rules::of(self.cad(), handle(id)),
        };
        let cad = self.cad();
        match edit {
            TableEdit::InsertRows { row, count, after } => {
                let at = (row + usize::from(*after)).max(labels(cad, old));
                let totals = TotalRows::of(self, old);
                let like = Some(*row)
                    .filter(|row| totals.has(*row))
                    .and_then(|row| data_over(cad, old, &totals, row))
                    .or_else(|| model(cad, old, *row));
                put_rows(&mut table, at, *count, like);
                number_as(&mut table, at, *count, &numbered(old, like));
                join_totals(&mut table, &totals, *row, *after, (at, *count));
                if laid.is_none() {
                    merge_new(cad, &mut table, at, *count);
                }
                let snug = like.is_none_or(|row| along.free[row]);
                along.put(at, *count, snug, at == old.rows.len() || totals.has(at));
                if let Some(laid) = &mut laid {
                    laid.rows.splice(at..at, vec![String::new(); *count]);
                }
            }
            TableEdit::InsertColumns {
                column,
                count,
                after,
            } => {
                let at = column + usize::from(*after);
                put_columns(cad, &mut table, *column, at, *count);
                along.rules.put(Way::Columns, at, *count, false);
            }
            TableEdit::RemoveRows(first, last) => {
                take_rows(cad, &mut table, *first, *last);
                along.take(*first, *last);
                forget(self, &mut table, &mut along);
            }
            TableEdit::RemoveColumns(first, last) => {
                take_columns(&mut table, *first, *last);
                along.rules.take(Way::Columns, *first, *last);
            }
            TableEdit::Sizes { columns, rows } => {
                for (column, width) in columns {
                    table.columns[*column].width = *width;
                }
                for (row, height) in rows {
                    table.rows[*row].height = *height;
                    along.free[*row] = false;
                }
            }
            TableEdit::Whole { width, height } => {
                if let Some(width) = width {
                    let now: Vec<f64> = table.columns.iter().map(|c| c.width).collect();
                    for (column, width) in shared(now.into_iter(), *width) {
                        table.columns[column].width = width;
                    }
                }
                if let Some(height) = height {
                    let now: Vec<f64> = table.rows.iter().map(|r| r.height).collect();
                    for (row, height) in shared(now.into_iter(), *height) {
                        table.rows[row].height = height;
                    }
                    along.free.fill(false);
                }
            }
            TableEdit::Style(name) => {
                let new = Some(self.table_style_handle(name)?);
                if new != table.table_style_handle {
                    undress(&mut table, style_of(cad, old));
                    table.table_style_handle = new;
                }
            }
            TableEdit::EvenColumns([_, left, _, right]) => {
                let (first, last) = if left == right {
                    (0, table.columns.len() - 1)
                } else {
                    (*left, *right)
                };
                let columns = &mut table.columns[first..=last];
                let width = columns.iter().map(|c| c.width).sum::<f64>() / columns.len() as f64;
                columns.iter_mut().for_each(|c| c.width = width);
            }
            TableEdit::EvenRows([top, _, bottom, _]) => {
                let last = table.rows.len() - 1;
                let (first, last) = if top == bottom {
                    (labels(cad, old).min(last), last)
                } else {
                    (*top, *bottom)
                };
                let rows = &mut table.rows[first..=last];
                let height = rows.iter().map(|r| r.height).fold(0.0, f64::max);
                rows.iter_mut().for_each(|r| r.height = height);
                along.free[first..=last].fill(false);
            }
            TableEdit::Fit {
                cells: [top, left, bottom, right],
                columns,
                rows,
            } => {
                if *columns {
                    for (column, width) in widest(cad, old, *left, *right) {
                        table.columns[column].width = width;
                    }
                }
                if *rows {
                    along.free[*top..=*bottom].fill(true);
                }
            }
            TableEdit::Merge(cells, how) => {
                let parts = parts(*cells, *how);
                let mut ranges = table.canonical_merged_ranges();
                ranges.retain(|range| !touches(range, *cells));
                for part in parts {
                    gather(&mut table, part)?;
                    let [top, left, bottom, right] = part;
                    ranges.push(CellRange::new(top, left, bottom, right));
                }
                remerge(&mut table, ranges);
            }
            TableEdit::Unmerge(cells) => {
                let mut ranges = table.canonical_merged_ranges();
                let all = ranges.len();
                ranges.retain(|range| !touches(range, *cells));
                if ranges.len() == all {
                    return Ok(false);
                }
                remerge(&mut table, ranges);
            }
            TableEdit::Align { cells, across, up } => {
                let [top, left, bottom, right] = *cells;
                let looks = looks(cad, old);
                // A title is not moved by a column under it.
                let cut = cut(old, *cells);
                for row in top..=bottom {
                    for column in left..=right {
                        if cut.iter().any(|c| touches(c, [row, column, row, column])) {
                            continue;
                        }
                        let look = looks(row, column);
                        let now = look.alignment;
                        let new = aligned(now, *across, *up);
                        let cell = &mut table.rows[row].cells[column];
                        if new != now {
                            align(cell, new);
                        }
                        // What it replaces, one way each.
                        if across.is_some() {
                            let face = look.face(cad);
                            emphasize(cell, &face, |each| each.justified = false);
                        }
                        Flow::change(cell, |flow| {
                            let replaced = match flow.over {
                                Some(Over::Row) => across.is_some(),
                                Some(Over::Column) => up.is_some(),
                                None => false,
                            };
                            if replaced {
                                flow.over = None;
                            }
                            // In the middle it is far from both sides.
                            if *across == Some(CellSide::Middle) {
                                flow.indent = 0;
                            }
                        });
                    }
                }
            }
            TableEdit::Paste(cells, clip) => {
                let all = old.rows.len();
                let [.., bottom, _] = clip.within(*cells, all, old.columns.len())?;
                let more = (bottom + 1).saturating_sub(all);
                if (all + more).saturating_mul(old.columns.len()) > MOST_CELLS {
                    return Err(refused(format!("a table has at most {MOST_CELLS} cells")));
                }
                if more > 0 {
                    let like = (!is_label(cad, old, all - 1)).then_some(all - 1);
                    put_rows(&mut table, all, more, like);
                    number_as(&mut table, all, more, &numbered(old, like));
                    let snug = like.is_none_or(|row| along.free[row]);
                    along.put(all, more, snug, true);
                    if let Some(laid) = &mut laid {
                        laid.rows.resize(all + more, String::new());
                    }
                }
            }
            TableEdit::Total(cells, function) => {
                let total = total(self, old, *cells, *function)?;
                if let Some(at) = total.new_row {
                    let like = model(cad, old, at - 1);
                    put_rows(&mut table, at, 1, like);
                    let snug = like.is_none_or(|row| along.free[row]);
                    along.put(at, 1, snug, false);
                    if let Some(laid) = &mut laid {
                        laid.rows.insert(at, String::new());
                    }
                }
                for ((row, column), text) in total.texts {
                    let tied = laid
                        .as_ref()
                        .is_some_and(|laid| tied_in(laid, row, column).is_some());
                    if tied {
                        return Err(follows_blocks());
                    }
                    let cell = &mut table.rows[row].cells[column];
                    refuse_held(cell_hold(cell))?;
                    write_total(cell, &text, *function);
                }
            }
            TableEdit::Number { cells, heading } => {
                number(self, &mut table, laid.as_ref(), *cells, heading)?;
            }
            TableEdit::Subtotals(_) | TableEdit::Sort { .. } if laid.is_some() => {
                return Err(follows_blocks());
            }
            TableEdit::TotalRow(label) => {
                total_row(self, &mut table, &mut along, label.as_deref())?;
            }
            TableEdit::Subtotals(new) => subtotal(self, &mut table, &mut along, new.as_ref())?,
            TableEdit::Sort { cells, descending } => {
                if let Some(cells) = data_to_sort(self, old, *cells)? {
                    let order = sort(cad, &mut table, cells, *descending)?;
                    along.free = order.iter().map(|row| along.free[*row]).collect();
                }
            }
            // Done before.
            TableEdit::Design { .. } | TableEdit::Look(_) | TableEdit::Rules(_) => {}
            // Below, with what is known of its blocks.
            TableEdit::Format(..)
            | TableEdit::List(..)
            | TableEdit::Fill(..)
            | TableEdit::Paint(..) => {}
        }
        let tied = |row: usize, column: usize| {
            laid.as_ref()
                .is_some_and(|laid| tied_in(laid, row, column).is_some())
        };
        match edit {
            TableEdit::Format(cells, format) => {
                let [top, left, bottom, right] = *cells;
                if format.is_of_numbers()
                    && (top..=bottom).any(|r| (left..=right).any(|c| tied(r, c)))
                {
                    return Err(follows_blocks());
                }
                format_cells(cad, &mut table, *cells, format, &tied)?;
            }
            TableEdit::List(cells, change) => {
                list_cells(cad, &mut table, *cells, change, &tied)?;
            }
            TableEdit::Paste(cells, clip) => {
                let to = clip.within(*cells, old.rows.len(), old.columns.len())?;
                place(&mut table, &clip.there(cad), (to[0], to[1]), to, &tied)?;
            }
            TableEdit::Fill(from, to) => {
                let clip = CellClip::of(cad, old, *from);
                place(&mut table, &clip, (from[0], from[1]), *to, &tied)?;
            }
            TableEdit::Paint(cells, clip) => {
                paint(cad, &mut table, &clip.there(cad), *cells, &tied);
                along.rules.paint(clip.rules(), *cells);
            }
            _ => {}
        }
        if table != *old {
            if laid.is_none() {
                let (was, now) = (style_of(cad, old), style_of(cad, &table));
                dress(&mut table, &Formats::of(was), &Formats::of(now));
            }
            calculate(self, &mut table)?;
        }
        self.dress_design(&mut table, laid.as_ref(), self.design_options(handle(id)));
        hang(cad, Some(old), &mut table);
        self.settle_rows(&mut table, laid.as_ref(), &along.free);
        if table == *old && along.rules == Rules::of(cad, handle(id)) {
            return Ok(false);
        }
        let rows = table.rows.len() != old.rows.len();
        self.put_rules(handle(id), &along.rules);
        self.put_table(id, table, laid.as_ref().filter(|_| rows))?;
        Ok(true)
    }

    /// Whether `edit` can be made on `table`.
    fn check_edit(table: &Table, edit: &TableEdit) -> DocumentResult<()> {
        let (rows, columns) = (table.rows.len(), table.columns.len());
        let few = |rows: usize, columns: usize| {
            (rows.saturating_mul(columns) <= MOST_CELLS)
                .then_some(())
                .ok_or_else(|| refused(format!("a table has at most {MOST_CELLS} cells")))
        };
        let some = |count: usize| {
            (count > 0)
                .then_some(())
                .ok_or_else(|| refused("at least one is put in"))
        };
        match edit {
            TableEdit::InsertRows { row, count, .. } => {
                within(table, [*row, 0, *row, 0])?;
                some(*count)?;
                few(rows.saturating_add(*count), columns)
            }
            TableEdit::InsertColumns { column, count, .. } => {
                within(table, [0, *column, 0, *column])?;
                some(*count)?;
                let columns = columns.saturating_add(*count);
                if columns > MOST_COLUMNS {
                    return Err(refused(format!(
                        "a table has at most {MOST_COLUMNS} columns"
                    )));
                }
                few(rows, columns)
            }
            TableEdit::RemoveRows(first, last) => {
                within(table, [*first, 0, *last, 0])?;
                (last - first + 1 < rows)
                    .then_some(())
                    .ok_or_else(|| refused("a table has at least one row"))
            }
            TableEdit::RemoveColumns(first, last) => {
                within(table, [0, *first, 0, *last])?;
                (last - first + 1 < columns)
                    .then_some(())
                    .ok_or_else(|| refused("a table has at least one column"))
            }
            TableEdit::Sizes {
                columns: widths,
                rows: heights,
            } => {
                let sizes = widths.iter().chain(heights);
                if !sizes.clone().all(|(_, s)| s.is_finite() && *s > 0.0) {
                    return Err(refused("a table's rows and columns have a size"));
                }
                if widths.iter().any(|(at, _)| *at >= columns)
                    || heights.iter().any(|(at, _)| *at >= rows)
                {
                    return Err(refused("the table has no such cells"));
                }
                Ok(())
            }
            TableEdit::Whole { width, height } => {
                let mut sizes = width.iter().chain(height);
                sizes
                    .all(|size| size.is_finite() && *size > 0.0)
                    .then_some(())
                    .ok_or_else(|| refused("a table's rows and columns have a size"))
            }
            TableEdit::Style(_)
            | TableEdit::Design { .. }
            | TableEdit::Look(_)
            | TableEdit::Rules(_) => Ok(()),
            TableEdit::TotalRow(None) | TableEdit::Subtotals(None) => Ok(()),
            TableEdit::TotalRow(Some(_)) => few(rows.saturating_add(1), columns),
            TableEdit::Subtotals(Some(new)) => {
                for column in new.columns.iter().chain([&new.by]) {
                    within(table, [0, *column, 0, *column])?;
                }
                Ok(())
            }
            TableEdit::Merge(cells, how) => {
                let parts = parts(within(table, *cells)?, *how);
                if parts.is_empty() {
                    return Err(refused("one cell alone is not merged"));
                }
                cut(table, *cells)
                    .is_empty()
                    .then_some(())
                    .ok_or_else(|| refused("the box cuts through merged cells"))
            }
            TableEdit::Format(cells, format) => {
                within(table, *cells)?;
                if !matches!(format, CellFormat::Locks(_)) {
                    unlocked(table, *cells)?;
                }
                format.check()
            }
            TableEdit::Paint(cells, _) | TableEdit::Align { cells, .. } => {
                within(table, *cells)?;
                unlocked(table, *cells)
            }
            TableEdit::Fill(from, to) => {
                within(table, *from)?;
                within(table, *to).map(|_| ())
            }
            TableEdit::List(cells, change) => {
                within(table, *cells)?;
                match change {
                    CellList::Mark(mark) => check_mark(mark),
                    _ => Ok(()),
                }
            }
            TableEdit::EvenColumns(cells)
            | TableEdit::Paste(cells, _)
            | TableEdit::Total(cells, _)
            | TableEdit::Number { cells, .. }
            | TableEdit::Sort { cells, .. }
            | TableEdit::EvenRows(cells)
            | TableEdit::Unmerge(cells)
            | TableEdit::Fit { cells, .. } => within(table, *cells).map(|_| ()),
        }
    }

    /// Makes `edit` on table `id`, one made from the blocks as `laid` says,
    /// when its configuration is what changes; None when it is changed as any
    /// other table.
    fn edit_block_table(
        &mut self,
        id: EntityId,
        laid: &Laid,
        edit: &TableEdit,
    ) -> DocumentResult<Option<bool>> {
        let own = |row: usize| laid.rows[row].is_empty();
        let mut config = laid.config.clone();
        let mut laid = laid.clone();
        match edit {
            TableEdit::InsertColumns {
                column,
                count,
                after,
            } => {
                let numbers = config.columns.iter().filter_map(|c| match c.field {
                    BlockField::Text(number) => Some(number),
                    _ => None,
                });
                let next = numbers.max().map_or(1, |last| last.saturating_add(1));
                let width = config.columns[*column].width;
                let at = column + usize::from(*after);
                let count = u32::try_from(*count).unwrap_or(u32::MAX);
                let new = (next..next.saturating_add(count))
                    .map(|number| BlockColumn::new(BlockField::Text(number), "", width));
                config.columns.splice(at..at, new);
            }
            TableEdit::RemoveColumns(first, last) => {
                config.columns.drain(*first..=*last);
            }
            TableEdit::RemoveRows(first, last) => {
                let blocks: Vec<String> = laid.rows[*first..=*last]
                    .iter()
                    .filter_map(|key| key.strip_prefix("block:").map(str::to_owned))
                    .collect();
                let mine: Vec<usize> = (*first..=*last).filter(|row| own(*row)).collect();
                if blocks.is_empty() && mine.is_empty() {
                    return Err(follows_blocks());
                }
                config.added.retain(|name| !blocks.contains(name));
                config.hidden.extend(blocks);
                // Its own rows go now; the blocks', as it is laid again.
                let mut table = lifted(self.cad(), self.table_of_cells(id)?).into_owned();
                let mut rules = Rules::of(self.cad(), handle(id));
                for row in mine.into_iter().rev() {
                    table.remove_row(row);
                    follow(&mut table, Way::Rows, |at| {
                        Some(moved_together((at, at), row, row)?.0)
                    });
                    laid.rows.remove(row);
                    rules.take(Way::Rows, row, row);
                }
                self.put_rules(handle(id), &rules);
                self.put_table(id, table, Some(&laid))?;
            }
            // Headings and totals are merged as it is laid, and a block's row
            // has a datum in each cell: only the user's rows are left.
            TableEdit::Merge([top, _, bottom, _], how) => {
                let mine = (*top..=*bottom).all(own);
                let across = top == bottom || *how == MergeHow::Rows;
                return if mine && across {
                    Ok(None)
                } else {
                    Err(follows_blocks())
                };
            }
            TableEdit::Unmerge([top, _, bottom, _]) => {
                return if (*top..=*bottom).all(own) {
                    Ok(None)
                } else {
                    Err(follows_blocks())
                };
            }
            // Its words are those of its configuration.
            TableEdit::TotalRow(label) => {
                if config.columns.iter().all(|c| c.field != BlockField::Amount) {
                    return Err(refused("there are no numbers to add up"));
                }
                if config.total == label.is_some() {
                    return Ok(Some(false));
                }
                config.total = label.is_some();
            }
            _ => return Ok(None),
        }
        self.lay_block_table(handle(id), &laid, config)?;
        Ok(Some(true))
    }
}

/// How wide each column of `table` from `left` to `right` is for the
/// paragraphs of its texts to be on one line each; not one with none, but in
/// cells merged across.
fn widest(cad: &CadDocument, table: &Table, left: usize, right: usize) -> Vec<(usize, f64)> {
    let mut across = vec![false; table.rows.len() * table.columns.len()];
    let at = |row: usize, column: usize| row * table.columns.len() + column;
    for range in table.canonical_merged_ranges() {
        if range.right_col > range.left_col {
            for row in range.top_row..=range.bottom_row {
                across[at(row, range.left_col)..=at(row, range.right_col)].fill(true);
            }
        }
    }
    let looks = looks(cad, table);
    let sheet = Sheet::of(cad, table);
    let room = Room::of(&sheet);
    let width = |row: usize, column: usize| {
        let cell = &table.rows[row].cells[column];
        let text = cell.text_value();
        let over = room.end(&sheet, row, column).1 > column;
        if across[at(row, column)] || over || shows_block(cell) || text.is_empty() {
            return None;
        }
        let look = looks(row, column).inset(cell);
        let wide = crate::table_flow::width(cell, &look, look.width_factor(cad));
        Some(wide + look.left + look.right + SPARE * look.height)
    };
    (left..=right)
        .filter_map(|column| {
            let widths = (0..table.rows.len()).filter_map(|row| width(row, column));
            Some((column, widths.reduce(f64::max)?))
        })
        .collect()
}

#[cfg(test)]
#[path = "table_edit_tests.rs"]
pub(crate) mod tests;
