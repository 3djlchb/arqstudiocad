//! The formulas of a table in the drawing (ADR 0069 D7). A drawing keeps one
//! as AutoCAD does, a field of the cell. While a table is changed each cell
//! has its own, as custom data that goes where the cell goes: [`lifted`]
//! takes them out of the fields, [`calculate`] works them out, and
//! [`Document::keep_formulas`] makes them fields again. One AutoCAD could not
//! work out stays in the cell's custom data, beside what it gave, and in the
//! table's record too ([`crate::table_beside`]).

use std::borrow::Cow;
use std::collections::{BTreeSet, HashMap, HashSet};

use acadrust::entities::table::{CellValueType, TableCellContentType, TableCustomData};
use acadrust::entities::{CellValue, Table, TableCell};
use acadrust::objects::{Field, ObjectType};
use acadrust::{CadDocument, EntityType, Handle};

use crate::block_data::Currencies;
use crate::block_table_live::show;
use crate::cell_text::{
    NumberFormat, has_own_format, inherit_format, number_format, picture_of, put_result, spoken,
};
use crate::change::BlocksTouched;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::formula::{CellFunction, Formula, MOST_LETTERS, Outcome, Place, after_equals};
use crate::formula_blocks::{Blocks, KnownBlock, PREFIX};
use crate::formula_functions::Context;
use crate::formula_value::{Look, Value};
use crate::table_block::{quarters, shows_block, undrawable};
use crate::table_clip::{said, value};
use crate::table_dress::Formats;
use crate::table_edit::{CellBox, refused, within};
use crate::table_scale::style_of;
use crate::translate::{handle, plain_paragraphs};

/// The name of the custom data that has a cell's formula.
const NAME: &str = "ARQSTUDIOCAD_FORMULA";
/// That of what it gave, and in a table of how many rows and columns, when
/// a file keeps it so.
const GAVE: &str = "ARQSTUDIOCAD_FORMULA_GAVE";
/// What a cell shows when its formula cannot be worked out, as AutoCAD.
pub(crate) const WRONG: &str = "####";
/// Where the code of a cell's field has its formula.
const MARK: &str = "%<\\_FldIdx 0>%";
/// That of a cell with nothing but its number among those of its column.
pub(crate) const SERIAL: &str = "=SERIAL()";
/// The mark of a formula, while its table is changed, AutoCAD does not work
/// out, or not to the same.
const OURS: i32 = 1 << 30;
/// The most cells read to work out a table, each formula counting its own.
const MOST_READ: usize = 100_000_000;

fn item(cell: &TableCell) -> Option<&CellValue> {
    let mut items = cell.custom_data_items.iter();
    items.find(|item| item.name == NAME).map(|item| &item.value)
}

/// The formula of `cell`, one of a [`lifted`] table, with its `=`.
pub(crate) fn formula_of(cell: &TableCell) -> Option<&str> {
    item(cell).map(|value| value.text.as_str())
}

/// The number the formula of `cell` gave, if it has one and it gave any.
pub(crate) fn result_of(cell: &TableCell) -> Option<f64> {
    let value = item(cell)?;
    (shown(cell) != WRONG).then_some(value.numeric_value)
}

/// The name of the block `cell` shows; None when it shows none.
pub(crate) fn shown_block<'a>(cad: &'a CadDocument, cell: &TableCell) -> Option<&'a str> {
    let handle = cell.contents.iter().find_map(|c| c.block_handle)?;
    let mut records = cad.block_records.iter();
    let record = records.find(|record| record.handle == handle)?;
    shows_block(cell).then_some(record.name.as_str())
}

/// What a file says `cell`, of a table of so many `rows` and `columns`,
/// showed when its formula was worked out.
fn gave(cad: &CadDocument, cell: &TableCell, (rows, columns): (usize, usize)) -> String {
    match shown_block(cad, cell) {
        Some(name) => gave_block((rows, columns), name),
        None => format!("{rows} {columns} {}", cell.text_value()),
    }
}

fn gave_block((rows, columns): (usize, usize), name: &str) -> String {
    format!("{rows} {columns} block {name}")
}

/// Whether `cell`, one of the drawing, has a formula that follows its
/// blocks: it names them, or shows one.
fn follows(cell: &TableCell) -> bool {
    formula_of(cell).is_some_and(|formula| shows_block(cell) || formula.contains(PREFIX))
}

/// What `cell` shows, with no codes.
pub(crate) fn shown(cell: &TableCell) -> String {
    let text = cell.text_value();
    spoken(text).map_or_else(
        || plain_paragraphs(text),
        |said| plain_paragraphs(&said.text),
    )
}

/// `text` as a cell keeps it: a formula with its names as they are written.
pub(crate) fn as_kept(text: &str) -> String {
    match after_equals(text).filter(|formula| formula.len() <= MOST_LETTERS) {
        Some(formula) => {
            // One that is none goes on one line, as a file keeps it.
            let read = Formula::read(formula).map_or_else(
                || formula.replace(char::is_control, " "),
                |formula| formula.text(),
            );
            format!("={read}")
        }
        None => text.to_owned(),
    }
}

/// Makes `text`, as [`as_kept`] gives it, the formula of `cell`; None, or
/// what is none, takes away the one it has.
pub(crate) fn set_formula(cell: &mut TableCell, text: Option<&str>) {
    let own = |item: &TableCustomData| item.name == NAME || item.name == GAVE;
    cell.custom_data_items.retain(|item| !own(item));
    let formula =
        text.filter(|text| after_equals(text).is_some_and(|formula| formula.len() <= MOST_LETTERS));
    if let Some(formula) = formula {
        cell.custom_data_items.push(TableCustomData {
            name: NAME.to_owned(),
            value: CellValue::text(formula),
        });
    }
}

/// Changes the formula of `cell`, if it has one, keeping its field.
pub(crate) fn change(cell: &mut TableCell, to: impl FnOnce(&Formula) -> Formula) {
    let mut items = cell.custom_data_items.iter_mut();
    if let Some(item) = items.find(|item| item.name == NAME)
        && let Some(formula) = after_equals(&item.value.text).and_then(Formula::read)
    {
        let text = format!("={}", to(&formula).text());
        if text != item.value.text {
            item.value.formatted_value.clone_from(&text);
            item.value.text = text;
        }
    }
}

/// Puts the formula of `from` in `to`, a copy of it, with no field and to be
/// worked out.
pub(crate) fn copy_formula(from: &TableCell, to: &mut TableCell) {
    set_formula(to, formula_of(from));
}

/// Keeps what the formula of `cell` gave, `ours` when AutoCAD does not work
/// it out to the same.
fn give(cell: &mut TableCell, number: f64, ours: bool) {
    let mut items = cell.custom_data_items.iter_mut();
    if let Some(item) = items.find(|item| item.name == NAME) {
        item.value.numeric_value = number;
        item.value.flags = if ours { OURS } else { 0 };
    }
}

/// Makes the formula of `cell` name the cells `rows` and `columns` further,
/// as one copied so far.
pub(crate) fn shift(cell: &mut TableCell, rows: isize, columns: isize) {
    let to = |place: Place| place.shifted(rows, columns);
    change(cell, |formula| {
        formula.moved(to, |a, b| Some((to(a)?, to(b)?)))
    });
}

/// The rows or the columns a change moves.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Way {
    Rows,
    Columns,
}

impl Way {
    fn of(self, place: Place) -> usize {
        match self {
            Self::Rows => place.row,
            Self::Columns => place.column,
        }
    }

    fn at(self, place: Place, slot: usize) -> Place {
        match self {
            Self::Rows => place.at(slot, place.column),
            Self::Columns => place.at(place.row, slot),
        }
    }
}

fn every(table: &mut Table) -> impl Iterator<Item = &mut TableCell> {
    let cells = table.rows.iter_mut().flat_map(|row| &mut row.cells);
    cells.filter(|cell| item(cell).is_some())
}

/// Makes the formulas of `table` name the cells they did, its rows or its
/// columns now where `slot` says, as [`followed`].
pub(crate) fn follow(table: &mut Table, way: Way, slot: impl Fn(usize) -> Option<usize>) {
    for own in every(table) {
        change(own, |formula| followed(formula, way, &slot));
    }
}

/// `formula` naming the cells it did, the rows or the columns of its table now
/// where `slot` says, None for one that is gone; a range is the one from the
/// first of its own that are left to the last.
pub(crate) fn followed(
    formula: &Formula,
    way: Way,
    slot: &dyn Fn(usize) -> Option<usize>,
) -> Formula {
    let cell = |place: Place| Some(way.at(place, slot(way.of(place))?));
    let range = |a: Place, b: Place| {
        let (first, last) = (way.of(a).min(way.of(b)), way.of(a).max(way.of(b)));
        let new_first = (first..=last).find_map(slot)?;
        let new_last = (first..=last).rev().find_map(slot)?;
        Some(if way.of(a) == first {
            (way.at(a, new_first), way.at(b, new_last))
        } else {
            (way.at(a, new_last), way.at(b, new_first))
        })
    };
    formula.moved(cell, range)
}

/// [`follow`], after the rows from `first` to `last` were put in another
/// order and each went where `slot` says: a range keeps its rows, but one of
/// a row alone goes with it.
pub(crate) fn follow_order(table: &mut Table, slot: impl Fn(usize) -> usize) {
    let to = |place: Place| Some(place.at(slot(place.row), place.column));
    let range = |a: Place, b: Place| {
        if a.row == b.row {
            to(a).zip(to(b))
        } else {
            Some((a, b))
        }
    };
    for own in every(table) {
        change(own, |formula| formula.moved(to, range));
    }
}

/// Makes the formulas of `table` that name the cell at `from` name the one at
/// `to`, where what it holds went.
pub(crate) fn follow_cell(table: &mut Table, from: (usize, usize), to: (usize, usize)) {
    let moved = |place: Place| {
        Some(if (place.row, place.column) == from {
            place.at(to.0, to.1)
        } else {
            place
        })
    };
    for own in every(table) {
        change(own, |formula| formula.moved(moved, |a, b| Some((a, b))));
    }
}

/// A formula a field of the drawing has.
struct Held {
    /// With its `=`.
    formula: String,
    /// What it gave.
    number: Option<f64>,
    /// How it shows it, as AutoCAD's formats; empty when it says nothing.
    picture: String,
    /// The code of the cell's field, with what goes round it.
    code: String,
    /// What the cell shows, with what goes round it.
    text: String,
    /// Its own field, inside the cell's.
    inner: Handle,
}

/// `picture` with the decimals it leaves to the drawing.
fn with_decimals(cad: &CadDocument, picture: &str) -> String {
    match picture.strip_prefix("%lu2") {
        Some(rest) if !rest.contains("%pr") => {
            let decimals = cad.header.linear_unit_precision.clamp(0, 8);
            format!("%lu2%pr{decimals}{rest}")
        }
        _ => picture.to_owned(),
    }
}

/// The formula of the field `h` of a cell; None for another field, or for a
/// formula ours does not work out as it is.
fn held(cad: &CadDocument, h: Handle) -> Option<Held> {
    let field = |h: &Handle| match cad.objects.get(h)? {
        ObjectType::Field(field) => Some(&**field),
        _ => None,
    };
    let whole = field(&h)?;
    let [child] = whole.child_fields.as_slice() else {
        return None;
    };
    let inner = field(child)?;
    if whole.evaluator_id != "_text" || inner.evaluator_id != "AcExpr" {
        return None;
    }
    let code = whole.code.trim();
    let mut around = code.split(MARK);
    let (before, after) = (around.next()?, around.next()?);
    if around.next().is_some() {
        return None;
    }
    let body = inner.code.trim().strip_prefix("\\AcExpr")?;
    let (body, picture) = match body.split_once("\\f ") {
        Some((body, format)) => (body, format.trim().trim_matches('"')),
        None => (body, ""),
    };
    // AutoCAD writes it in parentheses, which are not of the formula.
    let own = body.trim();
    let bare = own.strip_prefix('(').and_then(|own| own.strip_suffix(')'));
    let read = |text| Formula::read(text).filter(|formula| formula.autocad().is_some());
    let formula = bare.and_then(read).or_else(|| read(own))?;
    let shown = Some(inner.value.display())
        .filter(|text| !text.is_empty())
        .unwrap_or(&inner.value_string);
    let text = format!("{before}{shown}{after}");
    spoken(&text)?;
    let numeric = matches!(
        inner.value.value_type,
        CellValueType::Double | CellValueType::Long
    );
    Some(Held {
        formula: format!("={}", formula.text()),
        number: numeric.then_some(inner.value.numeric_value),
        picture: with_decimals(cad, picture),
        code: code.to_owned(),
        text,
        inner: inner.handle,
    })
}

/// The field a cell shows; below version 2010 the cell itself names it.
fn field_of(cad: &CadDocument, cell: &TableCell) -> Option<Handle> {
    let of_content = cell.contents.iter().find_map(|c| c.field_handle);
    let of_cell = || {
        cell.value_handle
            .filter(|h| matches!(cad.objects.get(h), Some(ObjectType::Field(_))))
    };
    of_content.or_else(of_cell).filter(|h| !h.is_null())
}

/// Whether `cell`, of the drawing, has a formula ours works out.
pub(crate) fn has_formula(cad: &CadDocument, cell: &TableCell) -> bool {
    !shows_block(cell) && field_of(cad, cell).is_some_and(|h| held(cad, h).is_some())
}

/// `cell`, of a table of the drawing of so many `rows` and `columns`, with
/// its formula out of its field; None when it has none.
pub(crate) fn lifted_cell(
    cad: &CadDocument,
    cell: &TableCell,
    size: (usize, usize),
) -> Option<TableCell> {
    if let Some(kept) = item(cell) {
        // Kept in the cell: of no use once another program changed it.
        let known = cell.custom_data_items.iter().find(|i| i.name == GAVE);
        let same = known.is_none_or(|item| item.value.text == gave(cad, cell, size));
        let mut new = cell.clone();
        set_formula(&mut new, same.then_some(kept.text.as_str()));
        let number = value(&new).unwrap_or(0.0);
        give(&mut new, number, true);
        return Some(new);
    }
    if shows_block(cell) {
        return None;
    }
    let field = field_of(cad, cell)?;
    let held = held(cad, field)?;
    let mut new = cell.clone();
    new.value_handle = None;
    if new.contents.is_empty() {
        new.set_text(&held.text);
    }
    let content = new.contents.first_mut()?;
    content.field_handle = None;
    content.content_type = TableCellContentType::Value;
    // The field's says how it is shown, not the cell's.
    // Nor, when it is its cell style's, the cell's.
    let shown = [&content.value_format, &content.value.format];
    if !held.picture.is_empty() && !shown.contains(&&held.picture) {
        const FORMAT: i32 = 2;
        content.value_format.clone_from(&held.picture);
        content.format_value_unit_type = inner_unit(&held.picture);
        content.format_override_flags |= FORMAT;
        content.value.format.clear();
    }
    if content.value.display() != held.text {
        content.value = match held.number {
            Some(number) => CellValue::number(number),
            None => CellValue::text(&held.text),
        };
        content.value.flags = 6;
        content.value.formatted_value.clone_from(&held.text);
        content.value.format.clone_from(&content.value_format);
    }
    set_formula(&mut new, Some(&held.formula));
    give(&mut new, held.number.unwrap_or(0.0), false);
    let mut items = new.custom_data_items.iter_mut();
    if let Some(item) = items.find(|item| item.name == NAME) {
        item.value.handle_value = Some(field);
    }
    Some(new)
}

/// What the numbers a `picture` shows count, as the codec numbers it: a
/// percentage, or nothing it says.
fn inner_unit(picture: &str) -> i32 {
    use acadrust::entities::table::ValueUnitType as U;
    (if picture.contains("%ct8[100]") {
        U::Percentage
    } else {
        U::NoUnits
    }) as i32
}

/// `table`, of the drawing, with what its formulas gave where only their
/// fields say it, as version 2007 keeps them.
pub(crate) fn said_by_fields<'a>(cad: &CadDocument, table: &'a Table) -> Cow<'a, Table> {
    let size = (table.rows.len(), table.columns.len());
    let mut new = Cow::Borrowed(table);
    for (row, cells) in table.rows.iter().enumerate() {
        for (column, cell) in cells.cells.iter().enumerate() {
            if cell.text_value().is_empty()
                && let Some(cell) = lifted_cell(cad, cell, size)
            {
                new.to_mut().rows[row].cells[column] = cell;
            }
        }
    }
    new
}

/// `table`, of the drawing, with its formulas out of their fields.
pub(crate) fn lifted<'a>(cad: &CadDocument, table: &'a Table) -> Cow<'a, Table> {
    let size = (table.rows.len(), table.columns.len());
    let mut new = Cow::Borrowed(table);
    let formats = Formats::of(style_of(cad, table));
    for (row, cells) in table.rows.iter().enumerate() {
        for (column, was) in cells.cells.iter().enumerate() {
            if let Some(mut cell) = lifted_cell(cad, was, size) {
                // Version 2007 says it in the field alone, though it is the
                // cell style's.
                if picture_of(was).is_none()
                    && !has_own_format(was)
                    && let Some(format) = formats.at(table, row, column)
                    && picture_of(&cell).is_some_and(|own| own == format.picture())
                {
                    inherit_format(&mut cell, Some(format));
                }
                new.to_mut().rows[row].cells[column] = cell;
            }
        }
    }
    new
}

/// The formulas of a table, each with its row and its column.
type Formulas = Vec<((usize, usize), Option<Formula>)>;

/// What each cell of `table`, a [`lifted`] one, holds, row by row: what its
/// formula gives, if it has one.
pub(crate) fn values(doc: &Document, table: &Table) -> DocumentResult<Vec<Value>> {
    let (own, formulas) = formulas_in(table);
    Ok(worked(doc, table, &own, &formulas)?.0)
}

/// That a cell has no formula.
const NONE: usize = usize::MAX;

/// Which of the formulas of `table`, a [`lifted`] one, each cell has, and
/// those.
fn formulas_in(table: &Table) -> (Vec<usize>, Formulas) {
    let (tall, wide) = (table.rows.len(), table.columns.len());
    // Which formula each cell has.
    let mut own = vec![NONE; tall * wide];
    let mut formulas = Vec::new();
    for (row, cells) in table.rows.iter().enumerate() {
        for (column, cell) in cells.cells.iter().enumerate().take(wide) {
            if let Some(text) = formula_of(cell) {
                own[row * wide + column] = formulas.len();
                let formula = after_equals(text).and_then(Formula::read);
                formulas.push(((row, column), formula));
            }
        }
    }
    (own, formulas)
}

/// Works out `formulas`, those of `table`, each after those it needs: what
/// each cell holds then, and whether AutoCAD does not work out each formula, or
/// not to the same. One that needs itself is an error.
fn worked(
    doc: &Document,
    table: &Table,
    own: &[usize],
    formulas: &Formulas,
) -> DocumentResult<(Vec<Value>, Vec<bool>)> {
    let (tall, wide) = (table.rows.len(), table.columns.len());
    let mut read = 0_usize;
    let needs: Vec<Vec<usize>> = formulas
        .iter()
        .map(|(_, formula)| {
            let mut needs = Vec::new();
            let named = formula.as_ref().map(Formula::needs).unwrap_or_default();
            for [top, left, bottom, right] in named {
                // What is out of the table is an error, not read.
                let (bottom, right) = (bottom.min(tall - 1), right.min(wide - 1));
                if top > bottom || left > right {
                    continue;
                }
                let size = (bottom - top + 1).saturating_mul(right - left + 1);
                read = read.saturating_add(size);
                if read > MOST_READ {
                    break;
                }
                for row in top..=bottom {
                    let cells = &own[row * wide + left..=row * wide + right];
                    needs.extend(cells.iter().copied().filter(|at| *at != NONE));
                }
            }
            needs
        })
        .collect();
    if read > MOST_READ {
        return Err(refused("the table's formulas name too many cells"));
    }
    let currencies = doc.currencies().unwrap_or_default();
    // What the cells hold, those with a formula from when it is worked out.
    let says = doc.calculation();
    let now = says.now();
    let mut values: Vec<Value> = table
        .rows
        .iter()
        .flat_map(|row| row.cells.iter().take(wide))
        .map(|cell| match formula_of(cell) {
            // Until then it is one that needs itself.
            Some(_) => Value::Error,
            None => {
                if let Some(name) = shown_block(doc.cad(), cell) {
                    return Value::Block(name.into());
                }
                number_of(cell, &currencies).map_or_else(|| says.typed(&said(cell)), Value::from)
            }
        })
        .collect();
    let blocks = Blocks::of(doc);
    let serials = serials(formulas, tall * wide, wide);
    let mut given = vec![false; formulas.len()];
    let mut begun = vec![false; formulas.len()];
    for first in 0..formulas.len() {
        if std::mem::replace(&mut begun[first], true) {
            continue;
        }
        let mut path = vec![(first, 0)];
        while let Some((at, next)) = path.last_mut() {
            if let Some(need) = needs[*at].get(*next).copied() {
                *next += 1;
                if !std::mem::replace(&mut begun[need], true) {
                    path.push((need, 0));
                }
                continue;
            }
            let ((row, column), formula) = &formulas[*at];
            let outcome = formula.as_ref().map(|formula| {
                formula.outcome(&Context {
                    cell: &|row, column| {
                        if row < tall && column < wide {
                            values[row * wide + column].clone()
                        } else {
                            Value::Error
                        }
                    },
                    here: (*row, *column),
                    serial: &|| serials.get(row * wide + column).copied().unwrap_or(0),
                    blocks: &blocks,
                    now,
                    says,
                })
            });
            // What is no formula is of nobody else either.
            let Outcome { value, ours } = outcome.unwrap_or(Outcome {
                value: Value::Error,
                ours: true,
            });
            values[row * wide + column] = value;
            given[*at] = ours;
            path.pop();
        }
    }
    Ok((values, given))
}

/// Works out the formulas of `table`, a [`lifted`] one, and writes what they
/// give.
pub(crate) fn calculate(doc: &Document, table: &mut Table) -> DocumentResult<()> {
    let (own, formulas) = formulas_in(table);
    if formulas.is_empty() {
        return Ok(());
    }
    let wide = table.columns.len();
    let (values, given) = worked(doc, table, &own, &formulas)?;
    let says = doc.calculation();
    for (((row, column), _), ours) in formulas.iter().zip(given) {
        let cell = &mut table.rows[*row].cells[*column];
        let value = &values[row * wide + column];
        if let Value::Block(name) = value
            && let Some(record) = doc.cad().block_records.get(name)
        {
            put_block(cell, record.handle);
            give(cell, 0.0, ours);
            continue;
        }
        if shows_block(cell) {
            take_block(cell);
        }
        let (number, shown) = match value {
            Value::Number(number, look) => {
                let shown = match picture_of(cell) {
                    // One of AutoCAD's formats ours does not have.
                    Some(picture) if number_format(cell).is_none() => {
                        Some(doc.cad().format_with_picture(*number, picture))
                    }
                    None if *look != Look::Plain => Some(look.shows(*number)),
                    _ => None,
                };
                (Some(*number), shown)
            }
            value => (None, says.written(value).ok()),
        };
        give(cell, number.unwrap_or(0.0), ours);
        put_result(cell, number, shown.as_deref());
    }
    Ok(())
}

/// Makes `cell` show the block of record `record`, as large and turned as the
/// one it showed, or fitted.
fn put_block(cell: &mut TableCell, record: Handle) {
    if !shows_block(cell) {
        let turn = quarters(cell).unwrap_or_default();
        show(cell, record, turn);
    } else if let Some(content) = cell.contents.first_mut()
        && content.block_handle != Some(record)
    {
        content.block_handle = Some(record);
        content.geometry = None;
    }
}

/// Makes `cell`, one that shows a block, say nothing.
pub(crate) fn take_block(cell: &mut TableCell) {
    let plain = TableCell::new();
    cell.contents.clear();
    cell.cell_type = plain.cell_type;
    (cell.auto_fit, cell.block_scale) = (plain.auto_fit, plain.block_scale);
}

/// How many of `formulas` number their cells in each column down to each of
/// the `cells` of a table so `wide`; nothing when none does.
fn serials(
    formulas: &[((usize, usize), Option<Formula>)],
    cells: usize,
    wide: usize,
) -> Vec<usize> {
    let mut serials = Vec::new();
    for ((row, column), formula) in formulas {
        if formula.as_ref().is_some_and(Formula::is_numbered) {
            serials.resize(cells, 0);
            serials[row * wide + column] = 1;
        }
    }
    for at in wide..serials.len() {
        serials[at] += serials[at - wide];
    }
    serials
}

/// The cells just over the one at `at` of `table` with a number, one after
/// another, or else those at its left; None without any.
fn beside(is_number: impl Fn(usize, usize) -> bool, at: (usize, usize)) -> Option<CellBox> {
    let (row, column) = at;
    let above = (0..row).rev().take_while(|row| is_number(*row, column));
    let left = (0..column)
        .rev()
        .take_while(|column| is_number(row, *column));
    if let Some(top) = above.last() {
        return Some([top, column, row - 1, column]);
    }
    left.last().map(|left| [row, left, row, column - 1])
}

/// The totals of some cells.
pub(crate) struct Totals {
    /// The row to put in for them, if they need one.
    pub(crate) new_row: Option<usize>,
    /// What to write, with its row and column.
    pub(crate) texts: Vec<((usize, usize), String)>,
}

/// The totals `function` makes of `cells` of `table`, a [`lifted`] one, as
/// [`TableEdit::Total`](crate::table_edit::TableEdit::Total) says.
pub(crate) fn total(
    doc: &Document,
    table: &Table,
    cells: CellBox,
    function: CellFunction,
) -> DocumentResult<Totals> {
    let [top, left, bottom, right] = cells;
    let cell = |row: usize, column: usize| &table.rows[row].cells[column];
    let slots = || (top..=bottom).flat_map(|row| (left..=right).map(move |column| (row, column)));
    let filled = |row: usize, column: usize| {
        let cell = cell(row, column);
        shows_block(cell) || !cell.text_value().is_empty()
    };
    // Those there are take the other function.
    let totals: Option<Vec<_>> = slots()
        .filter(|(row, column)| filled(*row, *column))
        .map(|(row, column)| {
            let formula = Formula::read(after_equals(formula_of(cell(row, column))?)?)?;
            let new = formula.with_function(function)?;
            Some(((row, column), format!("={}", new.text())))
        })
        .collect();
    if let Some(texts) = totals.filter(|totals| !totals.is_empty()) {
        return Ok(Totals {
            new_row: None,
            texts,
        });
    }
    let currencies = doc.currencies().unwrap_or_default();
    let is_number = |row: usize, column: usize| number_of(cell(row, column), &currencies).is_some();
    let of = |[top, left, bottom, right]: CellBox| {
        let (first, last) = (Place::new(top, left), Place::new(bottom, right));
        let name = function.name().to_uppercase();
        format!("={name}({first}:{last})")
    };
    let empty = |row: usize| (left..=right).all(|column| !filled(row, column));
    let mut new_row = None;
    let texts: Vec<_> = if top == bottom {
        (left..=right)
            .filter(|column| !filled(top, *column))
            .filter_map(|column| {
                let range = beside(is_number, (top, column))?;
                Some(((top, column), of(range)))
            })
            .collect()
    } else {
        let (last, at) = if empty(bottom) {
            (bottom - 1, bottom)
        } else {
            (bottom, bottom + 1)
        };
        if at == table.rows.len() || !empty(at) {
            new_row = Some(at);
        }
        (left..=right)
            .filter(|column| (top..=last).any(|row| is_number(row, *column)))
            .map(|column| ((at, column), of([top, column, last, column])))
            .collect()
    };
    if texts.is_empty() {
        return Err(refused("there are no numbers to add up"));
    }
    Ok(Totals { new_row, texts })
}

/// The number `cell` holds, one of an amount of the blocks' included. The one
/// that only numbers its row is no amount.
pub(crate) fn number_of(cell: &TableCell, currencies: &Currencies) -> Option<f64> {
    if formula_of(cell) == Some(SERIAL) {
        return None;
    }
    value(cell).or_else(|| currencies.amount(&said(cell)))
}

/// A formula of a table, to be made a field.
struct Kept {
    at: (usize, usize),
    /// As AutoCAD writes it; None for one it does not work out to the same.
    formula: Option<String>,
    /// As a cell keeps it.
    text: String,
    picture: String,
    /// The cell's field's code.
    code: String,
    shown: String,
    number: Option<f64>,
    field: Option<Handle>,
    /// What the file is to say the cell shows.
    gave: String,
}

impl Kept {
    fn of(
        cad: &CadDocument,
        size: (usize, usize),
        at: (usize, usize),
        cell: &TableCell,
    ) -> Option<Self> {
        let value = item(cell)?;
        let text = value.text.clone();
        let ours = value.flags & OURS != 0;
        let read = after_equals(&text)
            .filter(|_| !ours)
            .and_then(Formula::read);
        Some(Self {
            at,
            formula: read.and_then(|formula| formula.autocad()),
            picture: picture_of(cell).unwrap_or_default().to_owned(),
            code: spoken(cell.text_value())
                .map_or_else(|| MARK.to_owned(), |said| said.around(MARK)),
            shown: shown(cell),
            number: result_of(cell),
            field: value.handle_value,
            text,
            gave: gave(cad, cell, size),
        })
    }

    /// The value of its field.
    fn value(&self) -> CellValue {
        let mut value = match self.number {
            Some(number) => CellValue::number(number),
            None => CellValue::text(&self.shown),
        };
        value.flags = 4;
        value.format.clone_from(&self.picture);
        value.formatted_value.clone_from(&self.shown);
        value
    }

    /// Makes `field` say what it gave.
    fn give(&self, field: &mut Field) {
        field.value = self.value();
        field.value_string.clone_from(&self.shown);
        field.value_string_length =
            i32::try_from(self.shown.encode_utf16().count()).unwrap_or(i32::MAX);
    }
}

/// The fields of cells of `table` that are formulas or were.
pub(crate) fn fields_of(cad: &CadDocument, table: &Table) -> Vec<Handle> {
    let cells = table.rows.iter().flat_map(|row| &row.cells);
    cells.filter_map(|cell| field_of(cad, cell)).collect()
}

impl Document {
    /// The formulas of table `id`, each with its row and its column, as they
    /// were written.
    pub fn table_formulas(&self, id: EntityId) -> DocumentResult<Vec<(usize, usize, String)>> {
        let table = self.table_of_cells(id)?;
        let size = (table.rows.len(), table.columns.len());
        let mut found = Vec::new();
        for (row, cells) in table.rows.iter().enumerate() {
            for (column, cell) in cells.cells.iter().enumerate() {
                let own = lifted_cell(self.cad(), cell, size);
                if let Some(text) = own.as_ref().and_then(formula_of) {
                    found.push((row, column, text.to_owned()));
                }
            }
        }
        Ok(found)
    }

    /// What `formula` gives in a table whose cells say `cells`, row by row,
    /// as one of its cells would show it, in a drawing with `blocks`: an
    /// example, that no drawing has.
    pub fn work_out(&self, formula: &str, cells: &[Vec<String>], blocks: &[KnownBlock]) -> String {
        let blocks = Blocks::only(self, blocks);
        let says = self.calculation();
        let numbers = NumberFormat::default();
        let cell = |row: usize, column: usize| {
            let Some(text) = cells.get(row).and_then(|row| row.get(column)) else {
                return Value::Error;
            };
            numbers
                .number(text)
                .map_or_else(|| says.typed(text), Value::from)
        };
        let formula = after_equals(formula).and_then(Formula::read);
        let value = formula.map(|formula| {
            formula.outcome(&Context {
                cell: &cell,
                here: (0, 0),
                serial: &|| 1,
                blocks: &blocks,
                now: says.now(),
                says,
            })
        });
        value
            .and_then(|outcome| says.written(&outcome.value).ok())
            .unwrap_or_else(|| WRONG.to_owned())
    }

    /// The cells whose numbers AutoSum proposes to add up in the one of table
    /// `id` at `row` and `column`: those just over it, or else at its left.
    pub fn table_numbers_beside(
        &self,
        id: EntityId,
        row: usize,
        column: usize,
    ) -> DocumentResult<Option<CellBox>> {
        let table = self.table_of_cells(id)?;
        within(table, [row, column, row, column])?;
        let currencies = self.currencies().unwrap_or_default();
        let size = (table.rows.len(), table.columns.len());
        let is_number = |row: usize, column: usize| {
            let cell = &table.rows[row].cells[column];
            let own = lifted_cell(self.cad(), cell, size);
            number_of(own.as_ref().unwrap_or(cell), &currencies).is_some()
        };
        Ok(beside(is_number, (row, column)))
    }

    /// Makes the formulas of table `h`, just changed, fields of the drawing,
    /// those AutoCAD can work out, and takes away what is left of `before`,
    /// the fields it had. Those of formulas that stay alike stay.
    pub(crate) fn keep_formulas(&mut self, h: Handle, before: &[Handle]) {
        let cad = self.cad();
        let Some(EntityType::Table(table)) = cad.get_entity(h) else {
            return;
        };
        let size = (table.rows.len(), table.columns.len());
        let kept: Vec<Kept> = table
            .rows
            .iter()
            .enumerate()
            .flat_map(|(row, cells)| {
                let cells = cells.cells.iter().enumerate();
                cells.filter_map(move |(column, cell)| Kept::of(cad, size, (row, column), cell))
            })
            .collect();
        let after: HashSet<Handle> = fields_of(cad, table).into_iter().collect();
        if table.rows.iter().flat_map(|row| &row.cells).any(follows) {
            self.block_formulas.insert(h);
        }
        if kept.is_empty() && before.iter().all(|field| after.contains(field)) {
            return;
        }
        self.touch_structure();
        let cad = self.cad_mut();
        let mut used = HashSet::new();
        let mut new = Vec::new();
        let mut fields: HashMap<(usize, usize), Handle> = HashMap::new();
        for each in &kept {
            let Some(formula) = &each.formula else {
                continue;
            };
            let old = each.field.filter(|field| !used.contains(field));
            let old = old.and_then(|field| Some((field, held(cad, field)?)));
            let same = old.filter(|(_, held)| {
                held.formula == each.text && held.picture == each.picture && held.code == each.code
            });
            if let Some((field, held)) = same {
                used.insert(field);
                fields.insert(each.at, field);
                if let Some(ObjectType::Field(inner)) = cad.objects.get_mut(&held.inner)
                    && (held.number != each.number || inner.value.display() != each.shown)
                {
                    each.give(inner);
                }
                continue;
            }
            let (outer, inner) = (cad.allocate_handle(), cad.allocate_handle());
            let mut code = format!("\\AcExpr ({formula})");
            if !each.picture.is_empty() {
                code.push_str(&format!(" \\f \"{}\"", each.picture));
            }
            let mut empty = CellValue::new();
            empty.flags = 3;
            new.push(Field {
                handle: outer,
                owner: h,
                evaluator_id: "_text".to_owned(),
                code: each.code.clone(),
                child_fields: vec![inner],
                evaluation_option: 63,
                state: 9,
                evaluation_status: 2,
                value: empty,
                ..Field::default()
            });
            let mut own = Field {
                handle: inner,
                owner: outer,
                evaluator_id: "AcExpr".to_owned(),
                code,
                format: each.picture.clone(),
                evaluation_option: 63,
                state: 59,
                evaluation_status: 2,
                ..Field::default()
            };
            each.give(&mut own);
            new.push(own);
            used.insert(outer);
            fields.insert(each.at, outer);
        }
        if !new.is_empty() {
            for (dxf, cpp) in [("FIELD", "AcDbField"), ("FIELDLIST", "AcDbFieldList")] {
                if !cad.classes.contains(dxf) {
                    let mut class = acadrust::classes::DxfClass::new(dxf, cpp);
                    class.proxy_flags = acadrust::classes::ProxyFlags(1152);
                    cad.classes.add_or_update(class);
                }
            }
            cad.register_fields(new);
        }
        if let Some(EntityType::Table(table)) = cad.get_entity_mut(h) {
            for each in &kept {
                let (row, column) = each.at;
                let cell = &mut table.rows[row].cells[column];
                match fields.get(&each.at) {
                    Some(field) => {
                        set_formula(cell, None);
                        // Below version 2010 the cell itself names it.
                        cell.value_handle = Some(*field);
                        if let Some(content) = cell.contents.first_mut() {
                            content.field_handle = Some(*field);
                            content.content_type = TableCellContentType::Field;
                        }
                    }
                    None => {
                        set_formula(cell, Some(&each.text));
                        cell.custom_data_items.push(TableCustomData {
                            name: GAVE.to_owned(),
                            value: CellValue::text(&each.gave),
                        });
                    }
                }
            }
            // Those its cells show, and any it lists for something else.
            let now: Vec<Handle> = kept
                .iter()
                .filter_map(|each| fields.get(&each.at).copied())
                .collect();
            let mut gone: HashSet<Handle> = before.iter().chain(&now).copied().collect();
            gone.retain(|field| !after.contains(field));
            table.field_handles.retain(|field| !gone.contains(field));
            table.field_handles.extend(now);
        }
        self.drop_fields(before);
    }

    /// The tables of the drawing with formulas that follow its blocks. Read
    /// once, when it is opened.
    pub(crate) fn find_block_formulas(&mut self) {
        let has = |entity: &EntityType| {
            let EntityType::Table(table) = entity else {
                return None;
            };
            let mut cells = table.rows.iter().flat_map(|row| &row.cells);
            cells.any(follows).then_some(table.common.handle)
        };
        self.block_formulas = self.cad().entities().filter_map(has).collect();
    }

    /// Works out again the formulas that follow the drawing's blocks, those
    /// of the tables that are `inside` none, when the change being recorded
    /// `touched` them. A table that cannot follow stays as it is.
    pub(crate) fn follow_blocks(
        &mut self,
        touched: BlocksTouched,
        inside: &BTreeSet<Handle>,
    ) -> DocumentResult<()> {
        for h in self.placed_tables(&self.block_formulas, inside) {
            let Some(EntityType::Table(table)) = self.cad().get_entity(h) else {
                continue;
            };
            let mut new = lifted(self.cad(), table).into_owned();
            let mut own = new.rows.iter().flat_map(|row| &row.cells);
            // Undone, or no longer of ours, it follows nothing.
            if undrawable(self.cad(), table).is_some() || !own.any(follows) {
                continue;
            }
            let laid = self.laid_now(h.value());
            let free = self.free_rows(&new, laid.as_ref());
            if calculate(self, &mut new).is_err() {
                continue;
            }
            // A block drawn anew is fitted anew.
            let mut cells = new.rows.iter().flat_map(|row| &row.cells);
            let redrawn = touched.contents && cells.any(shows_block);
            if !redrawn && new == *lifted(self.cad(), table) {
                continue;
            }
            self.settle_rows(&mut new, laid.as_ref(), &free);
            match self.put_table(h.value(), new, None) {
                Ok(()) | Err(DocumentError::UnsupportedOperation(_)) => {}
                Err(error) => return Err(error),
            }
        }
        Ok(())
    }

    /// Follows block `old`, now called `new`, in the formulas that name it.
    /// The caller has touched the structure.
    pub(crate) fn rename_in_formulas(&mut self, old: &str, new: &str) {
        for h in self.block_formulas.clone() {
            let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(h) else {
                continue;
            };
            let size = (table.rows.len(), table.columns.len());
            for cell in table.rows.iter_mut().flat_map(|row| &mut row.cells) {
                change(cell, |formula| formula.with_block(old, new));
                let mut items = cell.custom_data_items.iter_mut();
                if let Some(item) = items.find(|item| item.name == GAVE)
                    && item.value.text == gave_block(size, old)
                {
                    item.value = CellValue::text(&gave_block(size, new));
                }
            }
            self.keep_beside(h);
        }
    }

    /// Gives the formulas of table `id`, a copy of one of `source` or of this
    /// drawing, fields of their own. What another field of another drawing
    /// said stays as text.
    pub(crate) fn own_formulas(&mut self, id: EntityId, source: Option<&Document>) {
        let h = handle(id);
        let Some(EntityType::Table(table)) = self.cad().get_entity(h) else {
            return;
        };
        let cad = source.map_or(self.cad(), Document::cad);
        let mut own = match lifted(cad, table) {
            Cow::Owned(table) => table,
            Cow::Borrowed(table) if source.is_some() => table.clone(),
            Cow::Borrowed(_) => return,
        };
        for cell in own.rows.iter_mut().flat_map(|row| &mut row.cells) {
            let mut items = cell.custom_data_items.iter_mut();
            if let Some(item) = items.find(|item| item.name == NAME) {
                item.value.handle_value = None;
            }
            if source.is_some() && !shows_block(cell) {
                cell.value_handle = None;
                for content in &mut cell.contents {
                    if content.field_handle.take().is_some() {
                        content.content_type = TableCellContentType::Value;
                    }
                }
            }
        }
        own.field_handles.clear();
        if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(h) {
            **table = own;
        }
        self.keep_formulas(h, &[]);
        self.keep_beside(h);
    }

    /// Takes away those of `fields` no table has now, with those inside.
    pub(crate) fn drop_fields(&mut self, fields: &[Handle]) {
        if fields.is_empty() {
            return;
        }
        let cad = self.cad();
        let mut gone: HashSet<Handle> = fields.iter().copied().collect();
        for entity in cad.entities() {
            if let EntityType::Table(table) = entity {
                for field in fields_of(cad, table) {
                    gone.remove(&field);
                }
            }
        }
        if gone.is_empty() {
            return;
        }
        let mut all: Vec<Handle> = gone.into_iter().collect();
        let mut at = 0;
        while let Some(field) = all.get(at) {
            if let Some(ObjectType::Field(field)) = cad.objects.get(field) {
                all.extend(field.child_fields.iter().copied());
            }
            at += 1;
        }
        self.touch_structure();
        // As the codec's `remove_fields`, which looks each one up in a list:
        // a large table has very many.
        let all: HashSet<Handle> = all.into_iter().collect();
        let cad = self.cad_mut();
        for field in &all {
            cad.objects.remove(field);
            cad.fields.remove(field);
        }
        for object in cad.objects.values_mut() {
            if let ObjectType::FieldList(list) = object {
                list.fields.retain(|field| !all.contains(field));
            }
        }
    }
}

#[cfg(test)]
#[path = "table_formulas_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "table_functions_tests.rs"]
mod function_tests;
