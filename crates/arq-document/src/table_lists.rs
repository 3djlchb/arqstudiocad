//! Lists and indents in a table's cells (ADR 0069 D5): bullets and numbers
//! on all the paragraphs of their texts, a count that goes on from cell to
//! cell down the column, and texts farther from the side of their cell.

use acadrust::CadDocument;
use acadrust::entities::{Table, TableCell};

use crate::cell_text::held_text;
use crate::error::DocumentResult;
use crate::table_block::{looks, shows_block};
use crate::table_cells::{cell_hold, write_cell};
use crate::table_clip::{refuse_held, value};
use crate::table_edit::{CellBox, CellSide, align, aligned, cut, format_locked, refused, touches};
use crate::table_flow::{Fitting, Flow, MOST_INDENT, Over};
use crate::table_formulas::formula_of;
use crate::text_list::TextList;

/// A change to the lists of cells.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum CellList {
    /// Each paragraph an item marked so: a bullet, or the first number. The
    /// numbers go on from cell to cell down the column.
    Mark(String),
    /// No more items.
    Clear,
    /// The numbers of each cell from 1.
    FromOne,
    /// Their numbers, or new ones, after those of the cells above.
    GoOn,
}

/// Sets `cell`, whose text goes to `alignment`, as one with a list: in
/// lines, and not centered.
pub(crate) fn take_list(cell: &mut TableCell, alignment: i32) {
    if format_locked(cell) {
        return;
    }
    let left = aligned(alignment, Some(CellSide::Start), None);
    if alignment % 3 == 2 {
        align(cell, left);
    }
    Flow::change(cell, |flow| {
        flow.fitting = Fitting::Wrap;
        flow.stacked = false;
    });
}

/// Whether what `text` says is a list, or part of it is.
pub(crate) fn is_list(text: &str) -> bool {
    text.contains('\t')
        && TextList::read(text)
            .items()
            .iter()
            .any(|item| !item.mark.is_empty())
}

/// The list in `cell`, if it takes one: numbers do not, nor the texts
/// centered over other cells.
fn list_of(cell: &TableCell) -> Option<TextList> {
    let text = held_text(cell).filter(|text| !text.is_empty())?;
    let takes = value(cell).is_none()
        && formula_of(cell).is_none()
        && Flow::of(cell).over != Some(Over::Row);
    takes.then(|| TextList::read(&text))
}

/// The last number of the first cell with one over the one at `row` and
/// `column` of `table`.
fn above(table: &Table, row: usize, column: usize) -> Option<String> {
    (0..row).rev().find_map(|row| {
        let list = list_of(&table.rows[row].cells[column])?;
        list.last_number().map(str::to_owned)
    })
}

/// Makes `change` to the lists of `cells`; those that follow the drawing's
/// blocks, as `tied` tells, stay as they are, as do numbers.
pub(crate) fn list_cells(
    cad: &CadDocument,
    table: &mut Table,
    cells: CellBox,
    change: &CellList,
    tied: &dyn Fn(usize, usize) -> bool,
) -> DocumentResult<()> {
    let old = table.clone();
    let looks = looks(cad, &old);
    let cut = cut(&old, cells);
    let [top, left, bottom, right] = cells;
    let goes_on = above(&old, top, left);
    if *change == CellList::GoOn && goes_on.is_none() {
        return Err(refused("there are no numbers in the cells above"));
    }
    let mut found = false;
    for column in left..=right {
        // What the next number down the column is.
        let mut next = match change {
            CellList::GoOn => {
                let last = above(&old, top, column);
                let last = last.and_then(|mark| TextList::read(&format!("{mark}\t")).start());
                Some(last.map_or(1, |last| last.saturating_add(1)))
            }
            _ => None,
        };
        for row in top..=bottom {
            if cut.iter().any(|c| touches(c, [row, column, row, column])) || tied(row, column) {
                continue;
            }
            let cell = &mut table.rows[row].cells[column];
            let hold = cell_hold(cell);
            if hold.is_some() {
                return refuse_held(hold);
            }
            let Some(mut list) = list_of(cell) else {
                continue;
            };
            let was = list.text();
            let numbered = list.start().is_some();
            let marked = is_list(&was);
            match change {
                CellList::Mark(mark) => {
                    list.set(&list.filled(), Some(mark));
                    if list.start().is_some() {
                        list.renumber(next.or_else(|| list.start()));
                    }
                }
                CellList::Clear if marked => {
                    let all: Vec<usize> = (0..list.items().len()).collect();
                    list.set(&all, None);
                }
                CellList::FromOne if numbered => list.renumber(Some(1)),
                CellList::GoOn => {
                    if !numbered {
                        list.set(&list.filled(), goes_on.as_deref());
                    }
                    list.renumber(next);
                }
                CellList::Clear | CellList::FromOne => continue,
            }
            found = true;
            let last = list.last_number().map(str::to_owned);
            if let Some(last) = last.and_then(|mark| TextList::read(&format!("{mark}\t")).start()) {
                next = Some(last.saturating_add(1));
            }
            let text = list.text();
            if text != was {
                write_cell(cell, &text);
            }
            if matches!(change, CellList::Mark(_) | CellList::GoOn) {
                take_list(cell, looks(row, column).alignment);
            }
        }
    }
    found.then_some(()).ok_or_else(|| {
        refused(match change {
            CellList::Clear => "there are no bullets nor numbers in the cells",
            CellList::FromOne => "there are no numbers in the cells",
            _ => "only texts take a list",
        })
    })
}

/// Takes the texts of `cells` a step farther from the side of their cell, or
/// nearer.
pub(crate) fn indent_cells(
    cad: &CadDocument,
    table: &mut Table,
    cells: CellBox,
    deeper: bool,
    tied: &dyn Fn(usize, usize) -> bool,
) -> DocumentResult<()> {
    let old = table.clone();
    let looks = looks(cad, &old);
    let cut = cut(&old, cells);
    let [top, left, bottom, right] = cells;
    let (mut found, mut centered) = (false, false);
    for row in top..=bottom {
        for column in left..=right {
            let cell = &mut table.rows[row].cells[column];
            if cut.iter().any(|c| touches(c, [row, column, row, column])) || shows_block(cell) {
                continue;
            }
            let flow = Flow::of(cell);
            if flow.over == Some(Over::Row) {
                centered = true;
                continue;
            }
            let indent = if deeper {
                (flow.indent + 1).min(MOST_INDENT)
            } else {
                flow.indent.saturating_sub(1)
            };
            if indent != flow.indent {
                found = true;
                Flow { indent, ..flow }.put(cell);
                let alignment = looks(row, column).alignment;
                if deeper && alignment % 3 == 2 {
                    align(cell, aligned(alignment, Some(CellSide::Start), None));
                }
                continue;
            }
            // A text all of it deeper comes back by its levels.
            let Some(mut list) = list_of(cell).filter(|_| !deeper && !tied(row, column)) else {
                continue;
            };
            if cell_hold(cell).is_none() && list.items().iter().all(|item| item.level > 0) {
                found = true;
                let all: Vec<usize> = (0..list.items().len()).collect();
                list.relevel(&all, false);
                write_cell(cell, &list.text());
            }
        }
    }
    found.then_some(()).ok_or_else(|| {
        refused(match (centered, deeper) {
            (true, _) => "a text centered over other cells has no indent",
            (_, true) => "the indent is the largest one",
            (_, false) => "the text is at the side of its cell",
        })
    })
}

#[cfg(test)]
#[path = "table_lists_tests.rs"]
mod tests;
