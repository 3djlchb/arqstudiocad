//! What Properties says of a table and of its cells, and the table's grips
//! (ADR 0069 D5).

use acadrust::entities::Table;
use acadrust::entities::table::CellStateFlags;
use acadrust::{CadDocument, Handle};
use arq_geometry::Point2;

use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::{looks, shows_block};
use crate::table_cells::TableGrid;
use crate::table_designs::Roles;
use crate::table_edit::{CellBox, TableEdit, cut, refused, touches, within};
use crate::table_scale::style_of;
use crate::translate::color_from_codec;

/// Which of a cell is locked, as the user can lock it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct CellLocks {
    /// What it holds.
    pub content: bool,
    /// How it looks.
    pub format: bool,
}

/// How the cells of a box are, where all are alike; None, where they are
/// not.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct CellsLook {
    /// The number of their cell style, 0 for that of their row or column.
    pub kind: Option<i32>,
    /// Where what they hold goes: 1 to 9, along each row.
    pub alignment: Option<u8>,
    /// Their fill, if they have one.
    pub fill: Option<Option<Color>>,
    /// The margin at their left.
    pub across: Option<f64>,
    /// The margin over their text.
    pub up: Option<f64>,
    /// What of them is locked.
    pub locks: Option<CellLocks>,
    /// Their text style's name.
    pub text_style: Option<String>,
    /// The height of their texts.
    pub height: Option<f64>,
    /// The color of their texts.
    pub color: Option<Color>,
    /// How many quarters of a turn their texts have.
    pub turn: Option<u8>,
    /// Whether one of them comes from the drawing's blocks.
    pub tied: bool,
}

/// What the values seen so far agree on.
struct Common<T>(Option<Option<T>>);

impl<T: PartialEq> Common<T> {
    fn see(&mut self, value: T) {
        match &self.0 {
            None => self.0 = Some(Some(value)),
            Some(Some(seen)) if *seen != value => self.0 = Some(None),
            Some(_) => {}
        }
    }

    fn all(self) -> Option<T> {
        self.0.flatten()
    }
}

/// What a grip of a table changes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Part {
    /// The width of a column.
    Column(usize),
    /// The height of a row.
    Row(usize),
    /// All of it.
    Whole,
}

impl TableGrid {
    fn size(&self) -> (usize, usize) {
        (self.rows.len() - 1, self.columns.len() - 1)
    }

    /// The point `x` along the rows and `y` up the columns.
    fn point(&self, x: f64, y: f64) -> DocumentResult<Point2> {
        Ok(Point2::new(
            self.origin.x() + x * self.across.0 + y * self.up.0,
            self.origin.y() + x * self.across.1 + y * self.up.1,
        )?)
    }

    /// How far along the rows and up the columns `at` is.
    fn within(&self, at: Point2) -> (f64, f64) {
        let (dx, dy) = (at.x() - self.origin.x(), at.y() - self.origin.y());
        (
            dx * self.across.0 + dy * self.across.1,
            dx * self.up.0 + dy * self.up.1,
        )
    }

    /// Which grip `index` is: the columns' first, then the rows', then the
    /// corner's.
    fn part(&self, index: usize) -> Option<Part> {
        let (rows, columns) = self.size();
        match index {
            _ if index < columns => Some(Part::Column(index)),
            _ if index < columns + rows => Some(Part::Row(index - columns)),
            _ => (index == columns + rows).then_some(Part::Whole),
        }
    }

    /// Where the grips are: on the first row's line, at the end of each
    /// column; on the first column's, at the end of each row; and at the
    /// corner beyond them all.
    pub(crate) fn grips(&self) -> DocumentResult<Vec<Point2>> {
        let (rows, columns) = self.size();
        let ends = |edges: &[f64]| edges[1..].to_vec();
        let mut points = Vec::with_capacity(rows + columns + 1);
        for x in ends(&self.columns) {
            points.push(self.point(x, 0.0)?);
        }
        for y in ends(&self.rows) {
            points.push(self.point(0.0, y)?);
        }
        points.push(self.point(self.columns[columns], self.rows[rows])?);
        Ok(points)
    }

    /// The change grip `index` makes when it goes to `at`.
    fn pulled(&self, index: usize, at: Point2) -> DocumentResult<TableEdit> {
        let part = self
            .part(index)
            .ok_or_else(|| refused("the table has no such grip"))?;
        let (x, y) = self.within(at);
        // Rows that go down have negative edges.
        let down = if self.rows.last().is_some_and(|last| *last < 0.0) {
            -1.0
        } else {
            1.0
        };
        let size = |edges: &[f64], slot: usize, to: f64, sign: f64| {
            let size = sign * (to - edges[slot]);
            (size.is_finite() && size > 1e-9 * (1.0 + edges[slot].abs()))
                .then_some(size)
                .ok_or_else(|| refused("a table's rows and columns have a size"))
        };
        Ok(match part {
            Part::Column(column) => TableEdit::Sizes {
                columns: vec![(column, size(&self.columns, column, x, 1.0)?)],
                rows: Vec::new(),
            },
            Part::Row(row) => TableEdit::Sizes {
                columns: Vec::new(),
                rows: vec![(row, size(&self.rows, row, y, down)?)],
            },
            Part::Whole => TableEdit::Whole {
                width: Some(size(&self.columns, 0, x, 1.0)?),
                height: Some(size(&self.rows, 0, y, down)?),
            },
        })
    }

    /// Its lines, one for each edge, as `edit` leaves its sizes.
    fn lines(&self, edit: &TableEdit) -> DocumentResult<Vec<[Point2; 2]>> {
        let resized = |edges: &[f64], sizes: &[(usize, f64)], whole: Option<f64>| {
            let end = edges[edges.len() - 1];
            let factor = whole.map_or(1.0, |whole| whole / end.abs());
            let mut to = 0.0;
            let mut new = vec![to];
            for (slot, pair) in edges.windows(2).enumerate() {
                let own = pair[1] - pair[0];
                let given = sizes.iter().find(|(at, _)| *at == slot);
                to += given.map_or(own * factor, |(_, size)| size.copysign(own));
                new.push(to);
            }
            new
        };
        let (columns, rows) = match edit {
            TableEdit::Sizes { columns, rows } => (
                resized(&self.columns, columns, None),
                resized(&self.rows, rows, None),
            ),
            TableEdit::Whole { width, height } => (
                resized(&self.columns, &[], *width),
                resized(&self.rows, &[], *height),
            ),
            _ => (self.columns.clone(), self.rows.clone()),
        };
        let (right, foot) = (columns[columns.len() - 1], rows[rows.len() - 1]);
        let mut lines = Vec::with_capacity(columns.len() + rows.len());
        for x in &columns {
            lines.push([self.point(*x, 0.0)?, self.point(*x, foot)?]);
        }
        for y in &rows {
            lines.push([self.point(0.0, *y)?, self.point(right, *y)?]);
        }
        Ok(lines)
    }
}

/// The sizes of `now`, whose sum is to be `whole`, each with its place.
pub(crate) fn shared(now: impl Iterator<Item = f64> + Clone, whole: f64) -> Vec<(usize, f64)> {
    let factor = whole / now.clone().sum::<f64>();
    now.map(|size| size * factor).enumerate().collect()
}

/// The cell styles the cells of `table` can have, by their number: those of
/// its table style but the ones its design gives by their place, or the three
/// every one has.
pub(crate) fn kinds(cad: &CadDocument, table: &Table) -> Vec<(i32, String)> {
    let roles = Roles::of(style_of(cad, table));
    let mut kinds: Vec<(i32, String)> = style_of(cad, table)
        .into_iter()
        .flat_map(|style| style.modern_overrides.iter().map(|(_, named)| named))
        .filter(|named| named.id > 0 && !roles.is_some_and(|roles| roles.has(named.id)))
        .map(|named| (named.id, named.name.clone()))
        .collect();
    for (id, name) in [(1, "_TITLE"), (2, "_HEADER"), (3, "_DATA")] {
        if kinds.iter().all(|(own, _)| *own != id) {
            kinds.push((id, name.to_owned()));
        }
    }
    kinds.sort_by_key(|(id, _)| *id);
    kinds.dedup_by_key(|(id, _)| *id);
    kinds
}

impl Document {
    /// The name of table `id`'s table style; none when the drawing lacks it.
    pub fn table_style_of(&self, id: EntityId) -> DocumentResult<Option<String>> {
        let table = self.table_of_cells(id)?;
        Ok(style_of(self.cad(), table).map(|style| style.name.clone()))
    }

    /// The handle of the table style called `name`, which the drawing has.
    pub(crate) fn table_style_handle(&self, name: &str) -> DocumentResult<Handle> {
        self.table_style(name)
            .map(|style| style.handle)
            .ok_or_else(|| DocumentError::TableStyleNotFound(name.to_owned()))
    }

    /// The cell styles the cells of table `id` can have: each one's number
    /// and name, as its table style has it.
    pub fn table_cell_kinds(&self, id: EntityId) -> DocumentResult<Vec<(i32, String)>> {
        Ok(kinds(self.cad(), self.table_of_cells(id)?))
    }

    /// How the cells `cells` of table `id` are: a merged range's first speaks
    /// for all of it, and one that goes out of them is left out.
    pub fn table_cells_look(&self, id: EntityId, cells: CellBox) -> DocumentResult<CellsLook> {
        let table = self.table_of_cells(id)?;
        let [top, left, bottom, right] = within(table, cells)?;
        let cad = self.cad();
        let looks = looks(cad, table);
        let cut = cut(table, cells);
        let ranges = table.canonical_merged_ranges();
        // By cell, whether another one speaks for it.
        let mut silent = vec![false; table.rows.len() * table.columns.len()];
        for range in &ranges {
            for row in range.top_row..=range.bottom_row {
                for column in range.left_col..=range.right_col {
                    silent[row * table.columns.len() + column] =
                        (row, column) != (range.top_row, range.left_col);
                }
            }
        }
        let names: std::collections::HashMap<Handle, &str> = cad
            .text_styles
            .iter()
            .map(|style| (style.handle, style.name.as_str()))
            .collect();
        let laid = self.laid_now(id);
        let roles = Roles::of(style_of(cad, table));
        let mut tied = false;
        let mut kind = Common(None);
        let mut alignment = Common(None);
        let mut fill = Common(None);
        let mut across = Common(None);
        let mut up = Common(None);
        let mut locks = Common(None);
        let mut text_style = Common(None);
        let mut height = Common(None);
        let mut color = Common(None);
        let mut turn = Common(None);
        for row in top..=bottom {
            for column in left..=right {
                let here = [row, column, row, column];
                if silent[row * table.columns.len() + column]
                    || cut.iter().any(|range| touches(range, here))
                {
                    continue;
                }
                let cell = &table.rows[row].cells[column];
                let look = looks(row, column);
                tied |= laid.as_ref().is_some_and(|laid| {
                    crate::block_table_live::tied_in(laid, row, column).is_some()
                });
                let given = roles.is_some_and(|roles| roles.has(cell.style_id));
                kind.see(if given { 0 } else { cell.style_id });
                alignment.see(
                    u8::try_from(look.alignment)
                        .ok()
                        .filter(|a| (1..=9).contains(a))
                        .unwrap_or(5),
                );
                fill.see(look.fill.map(color_from_codec));
                across.see(look.left);
                up.see(look.top);
                locks.see(CellLocks {
                    content: cell.state.contains(CellStateFlags::CONTENT_LOCKED),
                    format: cell.state.contains(CellStateFlags::FORMAT_LOCKED),
                });
                let style = look.text_style.and_then(|h| names.get(&h));
                text_style.see((*style.unwrap_or(&crate::STANDARD)).to_owned());
                height.see(look.height);
                color.see(color_from_codec(look.color));
                if !shows_block(cell) {
                    turn.see(look.quarters().unwrap_or_default());
                }
            }
        }
        Ok(CellsLook {
            kind: kind.all(),
            alignment: alignment.all(),
            fill: fill.all(),
            across: across.all(),
            up: up.all(),
            locks: locks.all(),
            text_style: text_style.all(),
            height: height.all(),
            color: color.all(),
            turn: turn.all(),
            tied,
        })
    }

    /// Table `id`'s grips but its insertion point, in the order
    /// [`Self::set_table_grip`] numbers them; none when its sizes cannot be
    /// changed.
    pub(crate) fn table_grip_points(&self, id: EntityId) -> Vec<Point2> {
        self.table_grid(id)
            .ok()
            .filter(|grid| grid.hold.is_none())
            .and_then(|grid| grid.grips().ok())
            .unwrap_or_default()
    }

    fn pulled(&self, id: EntityId, index: usize, at: Point2) -> DocumentResult<TableEdit> {
        self.table_grid(id)?.pulled(index, at)
    }

    /// Moves grip `index` of table `id` to `at`: a column's, which changes
    /// its width, a row's, its height, or the corner's, the whole table's
    /// size. Returns whether anything changed.
    pub fn set_table_grip(
        &mut self,
        id: EntityId,
        index: usize,
        at: Point2,
    ) -> DocumentResult<bool> {
        let edit = self.pulled(id, index, at)?;
        self.edit_table(id, &edit)
    }

    /// The lines of table `id`'s rows and columns with grip `index` at `at`,
    /// as its preview shows them; where texts need more, they end higher.
    /// Changes nothing.
    pub fn table_grip_lines(
        &self,
        id: EntityId,
        index: usize,
        at: Point2,
    ) -> DocumentResult<Vec<[Point2; 2]>> {
        let grid = self.table_grid(id)?;
        grid.lines(&grid.pulled(index, at)?)
    }
}

/// The text style of `cad` called `name`: its handle and its name.
pub(crate) fn text_style(cad: &CadDocument, name: &str) -> DocumentResult<(Handle, String)> {
    cad.text_styles
        .iter()
        .find(|style| style.name.eq_ignore_ascii_case(name))
        .map(|style| (style.handle, style.name.clone()))
        .ok_or_else(|| refused(format!("the drawing has no text style {name:?}")))
}

#[cfg(test)]
#[path = "table_props_tests.rs"]
mod tests;
