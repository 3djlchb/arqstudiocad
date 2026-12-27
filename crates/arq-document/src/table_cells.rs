//! The cells of a table in the drawing (ADR 0069 D4): where each one is,
//! which one is at a point, what it says, and writing in it, its rows made
//! as high as they then need and its block made again.

use acadrust::entities::table::CellStateFlags;
use acadrust::entities::{Table, TableCell};
use acadrust::{CadDocument, EntityType};
use arq_geometry::Point2;

use crate::block_table::Laid;
use crate::block_table_live::own_heights;
use crate::cell_text::{Emphasis, NumberFormat, number_format, put_text, spoken, typed};
use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::{
    Look, TableHold, fit_rows, flows_up, look, looks, row_needs, shows_block, undrawable,
};
use crate::table_dress::{Formats, dress_cell};
use crate::table_edit::put_rows;
use crate::table_flow::{Flow, Over};
use crate::table_formulas::{
    WRONG, as_kept, calculate, formula_of, lifted, lifted_cell, set_formula, shown_block,
    take_block,
};
use crate::table_lists::{is_list, take_list};
use crate::table_made::MOST_CELLS;
use crate::table_rules::Rules;
use crate::table_scale::{row_style_id, style_of};
use crate::table_serials::{number_as, numbered};
use crate::table_totals::Along;
use crate::tables::Frame;
use crate::text_list::{clean, hang};
use crate::translate::{color_from_codec, handle, plain_paragraphs};

/// Why a cell is not written in yet; it keeps what it holds.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CellHold {
    /// Its text has formatting codes.
    Formatted,
    /// It holds a field: another value worked out than our formulas.
    Field,
    /// It is locked or read-only.
    Locked,
    /// It comes from a block of the drawing (ADR 0069 D9), and is changed
    /// there.
    Tied,
}

impl CellHold {
    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Formatted => "formatted",
            Self::Field => "field",
            Self::Locked => "locked",
            Self::Tied => "tied",
        }
    }

    pub(crate) fn why(self) -> &'static str {
        match self {
            Self::Formatted => "its text has formatting codes",
            Self::Field => "it holds a field",
            Self::Locked => "it is locked",
            Self::Tied => "it comes from the blocks of the drawing",
        }
    }
}

/// Where a table's rows and columns are: from its first corner, `columns`
/// along `across` and `rows` along `up`, against which they go when they are
/// negative. Each list has one edge more than there are rows or columns.
#[derive(Clone, Debug, PartialEq)]
pub struct TableGrid {
    /// Its first corner, in plan.
    pub origin: Point2,
    /// How high over the plan it is.
    pub elevation: f64,
    /// Along its rows, of length 1.
    pub across: (f64, f64),
    /// Up its columns, of length 1.
    pub up: (f64, f64),
    /// The columns' edges.
    pub columns: Vec<f64>,
    /// The rows' edges.
    pub rows: Vec<f64>,
    /// The merged cells: first row and column, last row and column.
    pub merged: Vec<[usize; 4]>,
    /// Why its cells are not written in, if they are not.
    pub hold: Option<TableHold>,
}

impl TableGrid {
    /// The row and column at `at`, a merged range's first; None outside.
    fn cell_at(&self, at: Point2) -> Option<(usize, usize)> {
        let (dx, dy) = (at.x() - self.origin.x(), at.y() - self.origin.y());
        let x = dx * self.across.0 + dy * self.across.1;
        let y = dx * self.up.0 + dy * self.up.1;
        // Rows that go down have negative edges.
        let down = self.rows.last().is_some_and(|last| *last < 0.0);
        let y = if down { -y } else { y };
        let slot = |edges: &[f64], sign: f64, v: f64| {
            let after = edges.partition_point(|edge| edge * sign <= v);
            (1..edges.len()).contains(&after).then(|| after - 1)
        };
        let column = slot(&self.columns, 1.0, x)?;
        let row = slot(&self.rows, if down { -1.0 } else { 1.0 }, y)?;
        let range = self.merged.iter().find(|[top, left, bottom, right]| {
            (*top..=*bottom).contains(&row) && (*left..=*right).contains(&column)
        });
        Some(range.map_or((row, column), |[top, left, ..]| (*top, *left)))
    }
}

/// What a cell says, and how its text is.
#[derive(Clone, Debug, PartialEq)]
pub struct CellText {
    /// What was typed in it, a line for each paragraph, or its formula after
    /// a `=`; as stored, codes and all, when it is [`CellHold::Formatted`].
    pub text: String,
    /// What it shows: the same, but a number as its format says, and what a
    /// formula gives.
    pub shown: String,
    /// The block it draws, if it draws one.
    pub block: Option<String>,
    /// Why it is not written in, if it is not.
    pub hold: Option<CellHold>,
    /// The text's height.
    pub height: f64,
    /// Its color.
    pub color: Color,
    /// The color behind it; none in most.
    pub fill: Option<Color>,
    /// How all of its text is written.
    pub emphasis: Emphasis,
    /// How it shows numbers, if it has a format for them.
    pub number: Option<NumberFormat>,
    /// Where it goes in the cell: 1 to 9, from the top left to the bottom
    /// right, along each row.
    pub alignment: u8,
    /// How its text is set.
    pub flow: Flow,
    /// How many quarters of a turn it has, 0 to 3.
    pub turn: u8,
}

fn refused(message: String) -> DocumentError {
    DocumentError::UnsupportedOperation(message)
}

/// Why `cell` is not written in.
pub(crate) fn cell_hold(cell: &TableCell) -> Option<CellHold> {
    let kept =
        CellStateFlags::CONTENT_LOCKED | CellStateFlags::CONTENT_READ_ONLY | CellStateFlags::LINKED;
    if cell.state.intersects(kept) {
        return Some(CellHold::Locked);
    }
    let field = cell.contents.iter().any(|c| c.field_handle.is_some());
    if field || cell.value_handle.is_some_and(|h| !h.is_null()) {
        return Some(CellHold::Field);
    }
    spoken(cell.text_value())
        .is_none()
        .then_some(CellHold::Formatted)
}

/// Makes `cell` say `text`, its own format kept: a number, where it has a
/// format for them, or the formula it is, not worked out yet.
pub(crate) fn write_cell(cell: &mut TableCell, text: &str) {
    if shows_block(cell) {
        take_block(cell);
    }
    let formula = as_kept(text);
    set_formula(cell, Some(&formula));
    let text = if formula_of(cell).is_some() {
        WRONG.to_owned()
    } else {
        text.to_owned()
    };
    say(cell, &text);
}

/// Makes `cell`, with no formula, say `text`, which is none either: whatever
/// it begins with, it is not read.
pub(crate) fn say(cell: &mut TableCell, text: &str) {
    let text = clean(text);
    if text.is_empty()
        && cell
            .contents
            .iter()
            .all(|c| c.format_property_flags | c.format_override_flags & !1 == 0)
    {
        cell.contents.clear();
    } else {
        put_text(cell, &text);
        if let Some(content) = cell.contents.first_mut() {
            content.geometry = None;
        }
    }
    // How large its last text was: worked out again by who opens it.
    cell.geometry_data_flag = 0;
    cell.geometry_width_with_gap = 0.0;
    cell.geometry_height_with_gap = 0.0;
    cell.geometry = None;
    cell.geometries.clear();
}

/// The most the cells of one row alone need, for each row; 0 for one with
/// none.
pub(crate) fn needs_alone(rows: usize, needs: &[(usize, usize, f64)]) -> Vec<f64> {
    let mut alone = vec![0.0_f64; rows];
    for &(top, bottom, need) in needs {
        if top == bottom {
            alone[top] = alone[top].max(need);
        }
    }
    alone
}

/// The height each row of `table` has when nobody gave it one, laid as
/// `laid` says if it is made from the blocks; 0 for one with none.
fn heights(cad: &CadDocument, table: &Table, laid: Option<&Laid>) -> Vec<f64> {
    laid.map_or_else(
        || needs_alone(table.rows.len(), &row_needs(cad, table)),
        |laid| own_heights(cad, table, laid),
    )
}

impl Document {
    /// Which rows of `table` are as high as what they hold needs, and so
    /// follow it.
    pub(crate) fn free_rows(&self, table: &Table, laid: Option<&Laid>) -> Vec<bool> {
        let same = |have: f64, need: f64| (have - need).abs() <= 1e-6 * need;
        table
            .rows
            .iter()
            .zip(heights(self.cad(), table, laid))
            .map(|(row, need)| need > 0.0 && same(row.height, need))
            .collect()
    }

    /// Makes the `free` rows of `table` as high as what they hold needs, and
    /// raises the others where they are lower.
    pub(crate) fn settle_rows(&self, table: &mut Table, laid: Option<&Laid>, free: &[bool]) {
        let heights = heights(self.cad(), table, laid);
        for ((row, free), need) in table.rows.iter_mut().zip(free).zip(heights) {
            if *free && need > 0.0 {
                row.height = need;
            }
        }
        fit_rows(self.cad(), table);
    }

    pub(crate) fn table_of_cells(&self, id: EntityId) -> DocumentResult<&Table> {
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::Table(table)) => Ok(table),
            Some(e) => Err(DocumentError::NotEditable {
                id,
                kind: e.as_entity().entity_type(),
            }),
            None => Err(DocumentError::EntityNotFound(id)),
        }
    }

    /// Where table `id`'s rows and columns are.
    pub fn table_grid(&self, id: EntityId) -> DocumentResult<TableGrid> {
        self.grid_of(self.table_of_cells(id)?)
    }

    fn grid_of(&self, table: &Table) -> DocumentResult<TableGrid> {
        let frame = Frame::of(table);
        let edges = |sizes: &mut dyn Iterator<Item = f64>| {
            let mut at = 0.0;
            let mut edges = vec![at];
            edges.extend(sizes.map(|size| {
                at += size;
                at
            }));
            edges
        };
        let sign = if flows_up(self.cad(), table) {
            1.0
        } else {
            -1.0
        };
        let level = frame.across.z.abs() < 1e-9 && frame.up.z.abs() < 1e-9;
        let merged = table.canonical_merged_ranges();
        let grid = TableGrid {
            origin: Point2::new(frame.origin.x, frame.origin.y)?,
            elevation: frame.origin.z,
            across: (frame.across.x, frame.across.y),
            up: (frame.up.x, frame.up.y),
            columns: edges(&mut table.columns.iter().map(|c| c.width)),
            rows: edges(&mut table.rows.iter().map(|r| sign * r.height)),
            merged: merged
                .iter()
                .map(|r| [r.top_row, r.left_col, r.bottom_row, r.right_col])
                .collect(),
            hold: undrawable(self.cad(), table).or_else(|| (!level).then_some(TableHold::Tilted)),
        };
        let edges = || grid.columns.iter().chain(&grid.rows);
        if !edges().all(|edge| edge.is_finite()) {
            return Err(refused("the table's sizes are not numbers".to_owned()));
        }
        Ok(grid)
    }

    /// The table drawn over the others at `at`, of `candidates` in drawing
    /// order, and its row and column there, a merged range's first; None
    /// where there is none, or one hidden or whose cells are not written in.
    pub fn table_cell_at(
        &self,
        at: Point2,
        candidates: &[EntityId],
    ) -> Option<(EntityId, usize, usize)> {
        candidates.iter().rev().find_map(|&id| {
            let table = self.table_of_cells(id).ok()?;
            let grid = self.grid_of(table).ok().filter(|g| g.hold.is_none())?;
            let (row, column) = grid.cell_at(at)?;
            let hidden = table.common.invisible
                || self
                    .layer_by_name_uncounted(&table.common.layer)
                    .is_some_and(|l| !l.is_visible() || l.is_frozen());
            (!hidden).then_some((id, row, column))
        })
    }

    /// What the cell of table `id` at `row` and `column` says: a merged
    /// range's first cell speaks for all of it.
    pub fn table_cell(&self, id: EntityId, row: usize, column: usize) -> DocumentResult<CellText> {
        let table = self.table_of_cells(id)?;
        let (row, column) = first_of(table, row, column)?;
        let look = look(self.cad(), table, row, column);
        let tied = self.tied_cell(id, row, column).is_some();
        Ok(self.cell_text(table, (row, column), &look, tied))
    }

    /// What every cell of table `id` says, row by row, as
    /// [`table_cell`](Self::table_cell) but for those merged with others,
    /// which speak for themselves.
    pub fn table_texts(&self, id: EntityId) -> DocumentResult<Vec<Vec<CellText>>> {
        let table = self.table_of_cells(id)?;
        let look = looks(self.cad(), table);
        let text = |row: usize, column: usize| {
            let tied = self.tied_cell(id, row, column).is_some();
            self.cell_text(table, (row, column), &look(row, column), tied)
        };
        let columns = table.columns.len();
        let rows = 0..table.rows.len();
        Ok(rows
            .map(|row| (0..columns).map(|column| text(row, column)).collect())
            .collect())
    }

    /// What the cell of `table` at a row and a column says, with its `look`;
    /// `tied`, whether it comes from the blocks.
    fn cell_text(
        &self,
        table: &Table,
        (row, column): (usize, usize),
        look: &Look,
        tied: bool,
    ) -> CellText {
        let cell = &table.rows[row].cells[column];
        let size = (table.rows.len(), table.columns.len());
        let own = lifted_cell(self.cad(), cell, size);
        let cell = own.as_ref().unwrap_or(cell);
        let hold = if tied {
            Some(CellHold::Tied)
        } else {
            cell_hold(cell)
        };
        let value = cell.text_value();
        let said = spoken(value);
        CellText {
            text: typed(cell).unwrap_or_else(|| value.to_owned()),
            shown: said
                .as_ref()
                .map_or_else(|| value.to_owned(), |said| plain_paragraphs(&said.text)),
            block: shown_block(self.cad(), cell).map(str::to_owned),
            hold,
            height: look.height,
            color: color_from_codec(look.color),
            fill: look.fill.map(color_from_codec),
            emphasis: said.map_or_else(Default::default, |said| said.emphasis_in(look.bold)),
            number: number_format(cell),
            alignment: u8::try_from(look.alignment)
                .ok()
                .filter(|a| (1..=9).contains(a))
                .unwrap_or(5),
            flow: Flow::of(cell),
            turn: look.quarters().unwrap_or_default(),
        }
    }

    /// Writes `texts`, each with its row and column, in the cells of table
    /// `id`, plain, a paragraph for each line; with `add_row`, adds a row at
    /// its end first. A row as high as its texts needed stays so; one made
    /// higher grows only when it is not enough. Its block is made again.
    /// Returns whether anything changed.
    pub fn set_table_cells(
        &mut self,
        id: EntityId,
        texts: &[(usize, usize, String)],
        add_row: bool,
    ) -> DocumentResult<bool> {
        let grid = self.table_grid(id)?;
        if let Some(hold) = grid.hold {
            return Err(refused(format!(
                "the table's cells cannot be written in: {}",
                hold.why()
            )));
        }
        let mut table = lifted(self.cad(), self.table_of_cells(id)?).into_owned();
        let mut laid = self.laid_now(id);
        let mut along = Along {
            free: self.free_rows(&table, laid.as_ref()),
            rules: Rules::of(self.cad(), handle(id)),
        };
        if add_row {
            if (table.rows.len() + 1).saturating_mul(table.columns.len()) > MOST_CELLS {
                return Err(refused(format!("a table has at most {MOST_CELLS} cells")));
            }
            let last = table.rows.len() - 1;
            let kind = row_style_id(style_of(self.cad(), &table), &table, last);
            let like = (!matches!(kind, 1 | 2)).then_some(last);
            let numbers = numbered(&table, like);
            put_rows(&mut table, last + 1, 1, like);
            number_as(&mut table, last + 1, 1, &numbers);
            let snug = like.is_none_or(|row| along.free[row]);
            along.put(last + 1, 1, snug, true);
            if let Some(laid) = &mut laid {
                laid.rows.push(String::new());
            }
        }
        let mut changed = add_row;
        let formats = Formats::of(style_of(self.cad(), &table));
        for (row, column, text) in texts {
            let (row, column) = first_of(&table, *row, *column)?;
            let cell = &mut table.rows[row].cells[column];
            let text = as_kept(&text.replace("\r\n", "\n").replace('\r', "\n"));
            // A block with no formula says nothing, and can be emptied.
            let drawn = shows_block(cell) && formula_of(cell).is_none();
            if !drawn && typed(cell).is_some_and(|now| now == text) {
                continue;
            }
            let tied = self.tied_cell(id, row, column).map(|_| CellHold::Tied);
            if let Some(hold) = tied.or_else(|| cell_hold(cell)) {
                return Err(refused(format!(
                    "the cell cannot be written in: {}",
                    hold.why()
                )));
            }
            let listed = typed(cell).is_some_and(|now| is_list(&now));
            if laid.is_none() {
                dress_cell(&formats, &mut table, row, column);
            }
            let cell = &mut table.rows[row].cells[column];
            write_cell(cell, &text);
            if !listed && is_list(&text) && Flow::of(cell).over != Some(Over::Row) {
                let alignment = look(self.cad(), &table, row, column).alignment;
                take_list(&mut table.rows[row].cells[column], alignment);
            }
            changed = true;
        }
        if !changed {
            return Ok(false);
        }
        calculate(self, &mut table)?;
        hang(self.cad(), self.table_of_cells(id).ok(), &mut table);
        self.settle_rows(&mut table, laid.as_ref(), &along.free);
        self.put_rules(handle(id), &along.rules);
        self.put_table(id, table, laid.as_ref().filter(|_| add_row))?;
        Ok(true)
    }
}

/// The cell that speaks for the one at `row` and `column` of `table`.
fn first_of(table: &Table, row: usize, column: usize) -> DocumentResult<(usize, usize)> {
    if row >= table.rows.len() || column >= table.columns.len() {
        return Err(refused(format!(
            "the table has no cell at row {} and column {}",
            row + 1,
            column + 1
        )));
    }
    let ranges = table.canonical_merged_ranges();
    Ok(ranges
        .iter()
        .find(|range| range.contains(row, column))
        .map_or((row, column), |range| (range.top_row, range.left_col)))
}

#[cfg(test)]
#[path = "table_cells_tests.rs"]
mod tests;
