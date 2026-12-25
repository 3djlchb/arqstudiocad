//! A table's rows of totals (ADR 0069 D7): the subtotal under each group of
//! rows and the total at the end. They are ordinary formulas, so nothing but
//! what they say tells them from the other rows, in our tables and in any
//! other program's.

use acadrust::CadDocument;
use acadrust::entities::{Table, TableCell};

use crate::block_data::Currencies;
use crate::cell_text::set_number_format;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::formula::{CellFunction, Formula, MOST_LETTERS, Place, after_equals};
use crate::table_block::shows_block;
use crate::table_cells::write_cell;
use crate::table_clip::{said, sort, whole};
use crate::table_edit::{CellBox, is_label, labels, put_rows, refused, take_rows};
use crate::table_formulas::{Way, change, formula_of, has_formula, lifted, lifted_cell, number_of};
use crate::table_made::MOST_CELLS;
use crate::table_rules::Rules;
use crate::table_scale::{row_style_id, style_of};

/// The kind of a header's row.
pub(crate) const HEADER: i32 = 2;

/// The subtotals to give a table: one under each run of rows that say the
/// same in a column.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Subtotals {
    /// The column whose changes part the groups.
    pub by: usize,
    /// What is worked out.
    pub function: CellFunction,
    /// The columns it is worked out for.
    pub columns: Vec<usize>,
    /// Whether the rows are sorted by that column before.
    pub sort: bool,
    /// What each says in that column, `{name}` being what its rows say.
    pub label: String,
    /// What the total at the end says, if there is to be one.
    pub total: Option<String>,
}

/// The rows of totals a table has.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct TotalRows {
    /// Those under some of its rows, from first to last.
    pub subtotals: Vec<usize>,
    /// The one of all of them, its last row.
    pub total: Option<usize>,
}

impl TotalRows {
    pub(crate) fn has(&self, row: usize) -> bool {
        self.total == Some(row) || self.subtotals.contains(&row)
    }

    fn all(&self) -> impl DoubleEndedIterator<Item = usize> + '_ {
        self.subtotals.iter().copied().chain(self.total)
    }

    /// Those of `table`, a [`lifted`](crate::table_formulas::lifted) one.
    pub(crate) fn of(doc: &Document, table: &Table) -> Self {
        Self::found(
            doc,
            table,
            |_, cell| formula_of(cell).is_some(),
            |cell| cell.clone(),
        )
    }

    /// Those of `table`: `begins` says whether a cell has a formula, and
    /// `lift` gives it with that formula.
    fn found(
        doc: &Document,
        table: &Table,
        begins: impl Fn(&CadDocument, &TableCell) -> bool,
        lift: impl Fn(&TableCell) -> TableCell,
    ) -> Self {
        let cad = doc.cad();
        let currencies = doc.currencies().unwrap_or_default();
        // Each with the first row it adds up; None when they are gone.
        let mut found: Vec<(usize, Option<usize>)> = Vec::new();
        for (at, row) in table.rows.iter().enumerate() {
            if !row.cells.iter().any(|cell| begins(cad, cell)) || is_label(cad, table, at) {
                continue;
            }
            let cells: Vec<TableCell> = row.cells.iter().map(&lift).collect();
            if let Some(first) = totals_from(&cells, at, &currencies) {
                found.push((at, first));
            }
        }
        let last = found.pop_if(|(at, _)| *at + 1 == table.rows.len());
        let mut rows = Self {
            subtotals: found.iter().map(|(at, _)| *at).collect(),
            total: None,
        };
        if let Some((at, first)) = last {
            let over_all = found.last().is_none_or(|(before, _)| first < Some(*before));
            if over_all {
                rows.total = Some(at);
            } else {
                rows.subtotals.push(at);
            }
        }
        rows
    }
}

/// Whether `cells`, those of row `row`, are totals and nothing else but
/// texts: `Some` with the first row they add up, if any is left.
fn totals_from(cells: &[TableCell], row: usize, currencies: &Currencies) -> Option<Option<usize>> {
    let mut first: Option<Option<usize>> = None;
    for (column, cell) in cells.iter().enumerate() {
        if let Some(text) = formula_of(cell) {
            let formula = after_equals(text).and_then(Formula::read)?;
            let from = formula.adds_up(row, column)?;
            let least = match (first.flatten(), from) {
                (Some(a), Some(b)) => Some(a.min(b)),
                (a, b) => a.or(b),
            };
            first = Some(least);
        } else if shows_block(cell) || number_of(cell, currencies).is_some() {
            return None;
        }
    }
    first
}

/// The data rows of `table`, in runs of those one after another: its rows but
/// the title, the header and the totals.
fn runs(cad: &CadDocument, table: &Table, totals: &TotalRows) -> Vec<(usize, usize)> {
    let mut runs: Vec<(usize, usize)> = Vec::new();
    for row in 0..table.rows.len() {
        if is_label(cad, table, row) || totals.has(row) {
            continue;
        }
        match runs.last_mut() {
            Some((_, last)) if *last + 1 == row => *last = row,
            _ => runs.push((row, row)),
        }
    }
    runs
}

/// The columns of `table` with a number in some of its data rows.
fn number_columns(doc: &Document, table: &Table) -> Vec<usize> {
    let currencies = doc.currencies().unwrap_or_default();
    let runs = runs(doc.cad(), table, &TotalRows::of(doc, table));
    let is_number = |row: usize, column: usize| {
        table.rows[row]
            .cells
            .get(column)
            .is_some_and(|cell| number_of(cell, &currencies).is_some())
    };
    (0..table.columns.len())
        .filter(|column| {
            let mut rows = runs.iter().flat_map(|(first, last)| *first..=*last);
            rows.any(|row| is_number(row, *column))
        })
        .collect()
}

/// What goes with the rows of a table while they come and go.
pub(crate) struct Along {
    /// Which ones are as high as what they hold needs.
    pub(crate) free: Vec<bool>,
    pub(crate) rules: Rules,
}

impl Along {
    /// Follows `count` rows, `free` or not, put at `at`; with `grows`, those
    /// put just after the cells of a rule are its own too.
    pub(crate) fn put(&mut self, at: usize, count: usize, free: bool, grows: bool) {
        self.free.splice(at..at, vec![free; count]);
        self.rules.put(Way::Rows, at, count, grows);
    }

    /// Follows the rows taken out, from `first` to `last`.
    pub(crate) fn take(&mut self, first: usize, last: usize) {
        self.free.drain(first..=last);
        self.rules.take(Way::Rows, first, last);
    }
}

/// Takes the rows `gone`, from first to last, out of `table`.
fn take(
    cad: &CadDocument,
    table: &mut Table,
    along: &mut Along,
    gone: impl DoubleEndedIterator<Item = usize>,
) {
    for row in gone.rev() {
        take_rows(cad, table, row, row);
        along.take(row, row);
    }
}

/// Puts a row of totals in `table` before its row `at`: `label` in the column
/// `named`, and `function` of the rows `runs` in each of `columns`.
fn put(
    table: &mut Table,
    along: &mut Along,
    at: usize,
    (named, label): (usize, &str),
    function: CellFunction,
    columns: &[usize],
    runs: &[(usize, usize)],
) -> DocumentResult<()> {
    put_rows(table, at, 1, Some(at - 1));
    along.put(at, 1, true, false);
    write_totals(table, at, Some((named, label)), function, columns, runs)
}

/// Writes a row of totals in row `at` of `table`, as [`put`] puts one.
fn write_totals(
    table: &mut Table,
    at: usize,
    named: Option<(usize, &str)>,
    function: CellFunction,
    columns: &[usize],
    runs: &[(usize, usize)],
) -> DocumentResult<()> {
    for (column, cell) in table.rows[at].cells.iter_mut().enumerate() {
        if let Some((_, label)) = named.filter(|(own, _)| *own == column) {
            write_cell(cell, label);
        } else if columns.contains(&column) {
            let ranges: Vec<String> = runs
                .iter()
                .map(|(first, last)| {
                    format!(
                        "{}:{}",
                        Place::new(*first, column),
                        Place::new(*last, column)
                    )
                })
                .collect();
            let name = function.name().to_uppercase();
            let text = format!("={name}({})", ranges.join(","));
            if text.len() > MOST_LETTERS {
                return Err(refused("there are too many groups to add them all up"));
            }
            write_total(cell, &text, function);
        }
    }
    Ok(())
}

/// Writes in `cell` the total `text`, of `function`: how many there are is no
/// amount, and does not take the format of those it counts.
pub(crate) fn write_total(cell: &mut TableCell, text: &str, function: CellFunction) {
    write_cell(cell, text);
    if function == CellFunction::Count {
        set_number_format(cell, None);
    }
}

/// Puts at the end of `table`, a lifted one, the total of its columns of
/// numbers, named `label` in the first column, in place of the one there is;
/// with None, takes that one out.
pub(crate) fn total_row(
    doc: &Document,
    table: &mut Table,
    along: &mut Along,
    label: Option<&str>,
) -> DocumentResult<()> {
    let cad = doc.cad();
    take(
        cad,
        table,
        along,
        TotalRows::of(doc, table).total.into_iter(),
    );
    let Some(label) = label else {
        return Ok(());
    };
    // The first one names it, and often has the rows' numbers.
    let mut columns = number_columns(doc, table);
    columns.retain(|column| *column != 0);
    if columns.is_empty() {
        return Err(refused("there are no numbers to add up"));
    }
    let runs = runs(cad, table, &TotalRows::of(doc, table));
    let at = table.rows.len();
    put(
        table,
        along,
        at,
        (0, label),
        CellFunction::Sum,
        &columns,
        &runs,
    )
}

/// Writes in the last row of `table`, just made with no totals,
/// from row `first`, `label` and the totals of those of its `columns` that are
/// not the first. With only one column, its total.
pub(crate) fn total_at_end(
    table: &mut Table,
    label: &str,
    first: usize,
    columns: &[usize],
) -> DocumentResult<()> {
    let at = table.rows.len() - 1;
    let runs = [(first, at - 1)];
    let (named, columns) = match table.columns.len() {
        1 => (None, columns.to_vec()),
        _ => (
            Some((0, label)),
            columns.iter().copied().filter(|c| *c > 0).collect(),
        ),
    };
    write_totals(table, at, named, CellFunction::Sum, &columns, &runs)
}

/// Gives `table`, a lifted one, the subtotals `new` in place of all the
/// totals it has; with None, takes those out.
pub(crate) fn subtotal(
    doc: &Document,
    table: &mut Table,
    along: &mut Along,
    new: Option<&Subtotals>,
) -> DocumentResult<()> {
    let cad = doc.cad();
    let old = TotalRows::of(doc, table);
    take(cad, table, along, old.all());
    let Some(new) = new else {
        return Ok(());
    };
    let columns: Vec<usize> = new
        .columns
        .iter()
        .copied()
        .filter(|column| *column != new.by)
        .collect();
    if columns.is_empty() {
        return Err(refused("no column was chosen to add up"));
    }
    let first = labels(cad, table);
    if first >= table.rows.len() {
        return Err(refused("there are no numbers to add up"));
    }
    let ranges = table.canonical_merged_ranges();
    if ranges
        .iter()
        .any(|range| range.bottom_row >= first && range.top_row != range.bottom_row)
    {
        return Err(refused("rows with cells merged down cannot be grouped"));
    }
    if new.sort {
        let order = sort(cad, table, [first, new.by, first, new.by], false)?;
        along.free = order.iter().map(|row| along.free[*row]).collect();
    }
    let ranges = table.canonical_merged_ranges();
    // Each group with its name; the rows that say none are of the one over
    // them, unless they were sorted: then they are at the end, of no group.
    let mut groups: Vec<(String, usize, usize)> = Vec::new();
    for row in first..table.rows.len() {
        let own = whole(&ranges, (row, new.by));
        let name = said(&table.rows[own[0]].cells[own[1]]);
        let name = name.split_whitespace().collect::<Vec<_>>().join(" ");
        match groups.last_mut() {
            Some((of, _, last))
                if of.to_lowercase() == name.to_lowercase() || (name.is_empty() && !new.sort) =>
            {
                *last = row;
            }
            _ => groups.push((name, row, row)),
        }
    }
    groups.retain(|(name, ..)| !name.is_empty());
    let all = table.rows.len() + groups.len() + usize::from(new.total.is_some());
    if all.saturating_mul(table.columns.len()) > MOST_CELLS {
        return Err(refused(format!("a table has at most {MOST_CELLS} cells")));
    }
    for (name, first, last) in groups.iter().rev() {
        let label = new.label.replace("{name}", name);
        put(
            table,
            along,
            last + 1,
            (new.by, &label),
            new.function,
            &columns,
            &[(*first, *last)],
        )?;
    }
    if let Some(label) = &new.total {
        // Of the data, and not of the subtotals.
        let runs = runs(cad, table, &TotalRows::of(doc, table));
        let at = table.rows.len();
        put(
            table,
            along,
            at,
            (new.by, label),
            new.function,
            &columns,
            &runs,
        )?;
    }
    Ok(())
}

/// The cells sorting `cells` of `table` sorts, its total left where it is;
/// None when there is one row at most. Rows with subtotals are not sorted.
pub(crate) fn data_to_sort(
    doc: &Document,
    table: &Table,
    cells: CellBox,
) -> DocumentResult<Option<CellBox>> {
    let [mut top, left, mut bottom, right] = cells;
    if top == bottom {
        // One alone stands for all.
        (top, bottom) = (labels(doc.cad(), table), table.rows.len() - 1);
    }
    let totals = TotalRows::of(doc, table);
    if totals
        .subtotals
        .iter()
        .any(|row| (top..=bottom).contains(row))
    {
        return Err(refused("rows with subtotals cannot be sorted"));
    }
    if totals.total == Some(bottom) {
        bottom = bottom.saturating_sub(1);
    }
    Ok((top < bottom).then_some([top, left, bottom, right]))
}

/// The row of `table` new ones beside its row `row` are like, that one being
/// a total: the data row over it, if there is one.
pub(crate) fn data_over(
    cad: &CadDocument,
    table: &Table,
    totals: &TotalRows,
    row: usize,
) -> Option<usize> {
    (0..row)
        .rev()
        .find(|row| !totals.has(*row) && !is_label(cad, table, *row))
}

/// Makes `count` rows just put in `table` at `at`, beside its row `beside` or
/// under it (`after`), of the totals `totals` it had: those of the data row
/// they were put beside, or, put over a total, that one's.
pub(crate) fn join(
    table: &mut Table,
    totals: &TotalRows,
    beside: usize,
    after: bool,
    (at, count): (usize, usize),
) {
    let (down, up) = if totals.has(beside) {
        // Put over it; under it, they follow no rows of any total.
        (true, false)
    } else {
        (after, !after)
    };
    for row in totals.all() {
        let row = if row >= at { row + count } else { row };
        for cell in &mut table.rows[row].cells {
            change(cell, |formula| {
                formula.moved(Some, |a, b| {
                    let (first, last) = (a.row.min(b.row), a.row.max(b.row));
                    let first = if up && first == at + count { at } else { first };
                    let last = if down && last + 1 == at {
                        at + count - 1
                    } else {
                        last
                    };
                    Some(if a.row <= b.row {
                        (a.at(first, a.column), b.at(last, b.column))
                    } else {
                        (a.at(last, a.column), b.at(first, b.column))
                    })
                })
            });
        }
    }
}

/// After rows were taken out of `table`: its totals no longer name those that
/// are gone, and one with none left goes too.
pub(crate) fn forget(doc: &Document, table: &mut Table, along: &mut Along) {
    let mut empty = Vec::new();
    for row in TotalRows::of(doc, table).all() {
        let mut left = false;
        for cell in &mut table.rows[row].cells {
            change(cell, |formula| {
                let kept = formula.without_lost();
                left |= kept.is_some();
                kept.unwrap_or_else(|| formula.clone())
            });
        }
        if !left {
            empty.push(row);
        }
    }
    // Something stays in a table.
    if empty.len() < table.rows.len() {
        take(doc.cad(), table, along, empty.into_iter());
    }
}

impl Document {
    /// The rows of totals table `id` has; of one made from the blocks, those
    /// it was laid with.
    pub fn table_totals(&self, id: EntityId) -> DocumentResult<TotalRows> {
        let table = self.table_of_cells(id)?;
        if let Some(laid) = self.laid_now(id) {
            let of = |kind: &str| -> Vec<usize> {
                let rows = laid.rows.iter().enumerate();
                rows.filter(|(_, key)| key.starts_with(kind))
                    .map(|(row, _)| row)
                    .collect()
            };
            return Ok(TotalRows {
                subtotals: of("subtotal:"),
                total: of("total:").last().copied(),
            });
        }
        let size = (table.rows.len(), table.columns.len());
        Ok(TotalRows::found(
            self,
            table,
            |cad, cell| formula_of(cell).is_some() || has_formula(cad, cell),
            |cell| lifted_cell(self.cad(), cell, size).unwrap_or_else(|| cell.clone()),
        ))
    }

    /// Each column of table `id`: what its header says, empty with none, and
    /// whether its data rows have numbers, for a total to add up.
    pub fn table_columns(&self, id: EntityId) -> DocumentResult<Vec<(String, bool)>> {
        let cad = self.cad();
        let table = &*lifted(cad, self.table_of_cells(id)?);
        let header = (0..labels(cad, table))
            .rev()
            .find(|row| row_style_id(style_of(cad, table), table, *row) == HEADER);
        let ranges = table.canonical_merged_ranges();
        let numbers = number_columns(self, table);
        let columns = (0..table.columns.len()).map(|column| {
            let heading = header.map_or_else(String::new, |row| {
                let own = whole(&ranges, (row, column));
                said(&table.rows[own[0]].cells[own[1]])
            });
            (heading, numbers.contains(&column))
        });
        Ok(columns.collect())
    }
}

#[cfg(test)]
#[path = "table_totals_tests.rs"]
mod tests;
