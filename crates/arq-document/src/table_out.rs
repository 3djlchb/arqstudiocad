//! What a table gives a spreadsheet (ADR 0069 D8): each cell's value, how
//! the spreadsheet is to show it, and its formula as Excel writes it.

use std::borrow::Cow;

use acadrust::entities::TableCell;

use crate::block_data::Currencies;
use crate::cell_text::{NumberKind, number_format, ten_figures};
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::formula::{Formula, after_equals};
use crate::formula_value::{Calculation, Look, dated};
use crate::table_block::{looks, shows_block};
use crate::table_clip::value;
use crate::table_formulas::{calculate, formula_of, lifted, result_of, shown};
use crate::table_sheet::FIGURE;

/// The most figures of a number a spreadsheet keeps: one with more, as that
/// of a card, is a text.
const MOST_FIGURES: usize = 15;
/// The first day Excel counts as we do: 1900-03-01.
const FIRST_DAY: f64 = 61.0;

/// What a cell holds for a spreadsheet.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Held {
    /// The text it shows, if any.
    #[default]
    Text,
    /// A number, or the days from 1899-12-30 to a date.
    Number(f64),
    /// Whether something is true.
    Truth(bool),
}

/// A cell for a spreadsheet.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct CellOut {
    /// What it shows, a line for each paragraph.
    pub text: String,
    /// What it holds.
    pub held: Held,
    /// How the spreadsheet shows its number, as one of Excel's formats; empty
    /// for as it is.
    pub format: String,
    /// Its formula as Excel writes it in a file, with no `=`; None when it has
    /// none, or one Excel does not have.
    pub formula: Option<String>,
}

/// Excel's format of numbers with `decimals`, with `before` and `after` them,
/// where a `%` is that of a percentage.
fn code(before: &str, decimals: usize, thousands: bool, after: &str, percent: bool) -> String {
    let quoted = |text: &str| {
        let parts: Vec<String> = text
            .split('"')
            .map(|part| match part {
                "" => String::new(),
                part => format!("\"{part}\""),
            })
            .collect();
        parts.join("\\\"")
    };
    let mut code = quoted(before) + if thousands { "#,##0" } else { "0" };
    if decimals > 0 {
        code.push('.');
        code.extend(std::iter::repeat_n('0', decimals));
    }
    let rest = if percent {
        let (space, rest) = after.split_once('%').unwrap_or(("", after));
        code = code + &quoted(space) + "%";
        rest
    } else {
        after
    };
    code + &quoted(rest)
}

/// Excel's format that shows `number` as `text`, empty when it is as it is
/// with none; None when `text` does not write it with figures.
fn code_like(text: &str, number: f64) -> Option<String> {
    let text = text.trim();
    let is_figure = |c: char| c.is_ascii_digit();
    let (Some(first), Some(last)) = (text.find(is_figure), text.rfind(is_figure)) else {
        return None;
    };
    if text == ten_figures(number) {
        return Some(String::new());
    }
    let (before, figures, after) = (&text[..first], &text[first..=last], &text[last + 1..]);
    let percent = after.trim_start().starts_with('%');
    let size = number.abs() * if percent { 100.0 } else { 1.0 };
    for point in ['.', ','] {
        let (whole, part) = figures.rsplit_once(point).unwrap_or((figures, ""));
        let bare: String = whole.chars().filter(|c| is_figure(*c)).collect();
        let Ok(said) = format!("{bare}.{part}0").parse::<f64>() else {
            continue;
        };
        let step = 0.1_f64.powi(i32::try_from(part.len()).unwrap_or(i32::MAX));
        if (said - size).abs() <= step * 0.500_001 {
            let thousands = bare.len() < whole.len();
            let before = before.replace('-', "");
            return Some(code(&before, part.len(), thousands, after, percent));
        }
    }
    None
}

/// Whether `text` writes a code with figures and not an amount: it begins
/// with a 0 more, or, unless a formula `gave` it, has more figures than a
/// number keeps.
fn is_code(text: &str, gave: bool) -> bool {
    let mut figures = text.chars().filter(char::is_ascii_digit);
    let mut whole = text.trim().chars();
    whole.next() == Some('0') && whole.next().is_some_and(|c| c.is_ascii_digit())
        || !gave && figures.nth(MOST_FIGURES).is_some()
}

/// What `cell`, of a table with its formulas [`lifted`], gives a spreadsheet:
/// `gave` is what its formula gives now, with all its figures.
fn cell_out(
    cell: &TableCell,
    gave: Option<f64>,
    currencies: &Currencies,
    says: &Calculation,
) -> CellOut {
    if shows_block(cell) {
        return CellOut::default();
    }
    let text = shown(cell);
    let formula = formula_of(cell);
    let mut out = CellOut {
        text,
        held: Held::Text,
        format: String::new(),
        formula: formula
            .and_then(after_equals)
            .and_then(Formula::read)
            .and_then(|formula| formula.excel()),
    };
    let own = number_format(cell);
    let number = value(cell)
        .filter(|_| own.is_some() || !is_code(&out.text, formula.is_some()))
        .or_else(|| currencies.amount(&out.text));
    let day = dated(out.text.trim());
    if let Some((written, look @ (Look::Date | Look::Moment))) = day {
        // What the formula gives has the seconds too.
        let days = gave.filter(|gave| look.shows(*gave) == out.text.trim());
        let days = days.unwrap_or(written);
        if days >= FIRST_DAY {
            out.held = Held::Number(days);
            let time = if look == Look::Moment { " hh:mm" } else { "" };
            out.format = format!("dd/mm/yyyy{time}");
        }
    } else if let Some(number) = number.or_else(|| day.map(|(number, _)| number)) {
        let (number, format) = if let Some(own) = own {
            let percent = own.kind == NumberKind::Percent;
            let decimals = usize::from(own.decimals);
            let format = code(&own.before, decimals, own.thousands, &own.after, percent);
            (number, format)
        } else {
            // What the formula gives has more figures, if it is what it shows.
            let like = |number: f64| Some((number, code_like(&out.text, number)?));
            gave.and_then(like)
                .or_else(|| like(number))
                .unwrap_or((number, String::new()))
        };
        (out.held, out.format) = (Held::Number(number), format);
    } else if let Some(truth) = says.truth(out.text.trim()) {
        out.held = Held::Truth(truth);
    }
    out
}

impl Document {
    /// The cells of table `id`, row by row, for a spreadsheet: those merged
    /// with others say nothing but for the first.
    pub fn table_out(&self, id: EntityId) -> DocumentResult<Vec<Vec<CellOut>>> {
        let table = lifted(self.cad(), self.table_of_cells(id)?);
        // A cell keeps what a formula gave as it shows it.
        let mut worked = table.clone();
        if let Cow::Owned(table) = &mut worked {
            calculate(self, table)?;
        }
        let currencies = self.currencies().unwrap_or_default();
        let says = self.calculation();
        let mut cells: Vec<Vec<CellOut>> = table
            .rows
            .iter()
            .zip(&worked.rows)
            .map(|(row, worked)| {
                let cells = row.cells.iter().zip(&worked.cells);
                cells
                    .map(|(cell, worked)| cell_out(cell, result_of(worked), &currencies, says))
                    .collect()
            })
            .collect();
        for range in table.canonical_merged_ranges() {
            let first = (range.top_row, range.left_col);
            let rows = cells.iter_mut().enumerate();
            for (row, cells) in rows.take(range.bottom_row + 1).skip(range.top_row) {
                let cells = cells.iter_mut().enumerate();
                for (column, cell) in cells.take(range.right_col + 1).skip(range.left_col) {
                    if (row, column) != first {
                        *cell = CellOut::default();
                    }
                }
            }
        }
        Ok(cells)
    }

    /// How many figures fit across each column of table `id`, in the letters
    /// of the last of its cells that is not merged with others: as
    /// [`table_sheet_width`](Self::table_sheet_width) counts them.
    pub fn table_figures(&self, id: EntityId) -> DocumentResult<Vec<f64>> {
        let table = self.table_of_cells(id)?;
        let merged = table.canonical_merged_ranges();
        let look = looks(self.cad(), table);
        let columns = table.columns.iter().enumerate();
        Ok(columns
            .map(|(at, column)| {
                let alone = |row: &usize| !merged.iter().any(|range| range.contains(*row, at));
                let last = table.rows.len().saturating_sub(1);
                let row = (0..table.rows.len()).rev().find(alone).unwrap_or(last);
                let look = look(row, at);
                (column.width - look.left - look.right).max(0.0) / (FIGURE * look.height)
            })
            .collect())
    }
}

#[cfg(test)]
#[path = "table_out_tests.rs"]
mod tests;
