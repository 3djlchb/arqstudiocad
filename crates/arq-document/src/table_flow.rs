//! How a cell's text is set where it does not fit in one line (ADR 0069 D5):
//! in as many lines as it needs, in one, smaller, or its letters one under
//! another; and texts centered over the empty cells after theirs. AutoCAD has
//! none of it but the first: a cell keeps ours as custom data, which AutoCAD
//! keeps with it, and the table a copy ([`crate::table_beside`]), and the
//! table's block shows the text set so.

use std::borrow::Cow;

use acadrust::entities::table::TableCustomData;
use acadrust::entities::{CellValue, TableCell};

use crate::cell_text::{Spoken, spoken};
use crate::table_block::{Look, SPARE, Sheet, shows_block, text_rise};
use crate::table_clip::value as number;
use crate::text_layout::{cut_line, mtext_lines, mtext_width};
use crate::translate::{mtext_content, plain_paragraphs};

/// The name of the custom data that says it.
const NAME: &str = "ARQSTUDIOCAD_TEXTFLOW";

/// How many steps a text goes from the side of its cell at most.
pub(crate) const MOST_INDENT: u8 = 8;
/// How long each is, in text heights: a list's level.
const INDENT: f64 = crate::text_list::LEVEL;

/// How a text longer than its cell is set.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Fitting {
    /// In as many lines as it needs.
    #[default]
    Wrap,
    /// In one line, over the empty cells beside it, cut where they end.
    Line,
    /// In one line, its letters smaller until it fits.
    Shrink,
}

impl Fitting {
    /// All of them.
    pub const ALL: [Self; 3] = [Self::Wrap, Self::Line, Self::Shrink];

    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Wrap => "wrap",
            Self::Line => "line",
            Self::Shrink => "shrink",
        }
    }
}

/// Over which empty cells a text is centered; they stay apart.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Over {
    /// Those after its own in its row.
    Row,
    /// Those under its own in its column.
    Column,
}

impl Over {
    /// Both.
    pub const ALL: [Self; 2] = [Self::Row, Self::Column];

    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Row => "row",
            Self::Column => "column",
        }
    }
}

/// How a cell's text is set.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Flow {
    /// When it is longer than its cell.
    pub fitting: Fitting,
    /// Its letters one under another.
    pub stacked: bool,
    /// Centered over empty cells.
    pub over: Option<Over>,
    /// How many steps from the side of its cell it goes.
    pub indent: u8,
}

impl Flow {
    /// How the text of `cell` is set.
    pub(crate) fn of(cell: &TableCell) -> Self {
        let mut flow = Self::default();
        let said = cell.custom_data_items.iter().find(|item| item.name == NAME);
        for word in said.map_or("", |item| item.value.text.as_str()).split(' ') {
            if let Some(fitting) = Fitting::ALL.into_iter().find(|f| f.name() == word) {
                flow.fitting = fitting;
            } else if let Some(over) = Over::ALL.into_iter().find(|o| o.name() == word) {
                flow.over = Some(over);
            } else if word == "stacked" {
                flow.stacked = true;
            } else if let Some(steps) = word.strip_prefix("indent") {
                flow.indent = steps.parse().unwrap_or(0).min(MOST_INDENT);
            }
        }
        flow
    }

    /// Sets the text of `cell` so.
    pub(crate) fn put(self, cell: &mut TableCell) {
        if self == Self::of(cell) {
            return;
        }
        cell.custom_data_items.retain(|item| item.name != NAME);
        if self == Self::default() {
            return;
        }
        let mut words = vec![self.fitting.name()];
        if self.stacked {
            words.push("stacked");
        }
        words.extend(self.over.map(Over::name));
        let indent = format!("indent{}", self.indent);
        if self.indent > 0 {
            words.push(&indent);
        }
        cell.custom_data_items.push(TableCustomData {
            name: NAME.to_owned(),
            value: CellValue::text(&words.join(" ")),
        });
    }

    /// Changes how the text of `cell` is set.
    pub(crate) fn change(cell: &mut TableCell, change: impl FnOnce(&mut Self)) {
        let mut flow = Self::of(cell);
        change(&mut flow);
        flow.put(cell);
    }
}

impl Look {
    /// With the text of `cell` as far from its side as its indent says.
    pub(crate) fn inset(mut self, cell: &TableCell) -> Self {
        let flow = Flow::of(cell);
        if flow.indent > 0 && !shows_block(cell) && flow.over != Some(Over::Row) {
            let far = f64::from(flow.indent) * INDENT * self.height;
            if self.alignment % 3 == 0 {
                self.right += far;
            } else {
                self.left += far;
            }
        }
        self
    }
}

/// Whether `cell` holds nothing that is seen.
fn is_empty(cell: &TableCell) -> bool {
    !shows_block(cell) && cell.text_value().is_empty()
}

/// Where the texts of a table are: over which cells, and across which lines,
/// which are not drawn there.
pub(crate) struct Room {
    columns: usize,
    /// The last row and column of the cells centered texts lie over, by those
    /// of their own; few tables have any.
    over: std::collections::HashMap<(usize, usize), (usize, usize)>,
    /// The empty cells a text lies over.
    taken: Vec<bool>,
    /// The cells whose line at the left, or over them, a text crosses.
    crossed: [Vec<bool>; 2],
}

impl Room {
    pub(crate) fn of(sheet: &Sheet<'_>) -> Self {
        let table = sheet.table;
        let (rows, columns) = (table.rows.len(), sheet.columns);
        let mut room = Self {
            columns,
            over: std::collections::HashMap::new(),
            taken: Vec::new(),
            crossed: [Vec::new(), Vec::new()],
        };
        let way = |row: usize, column: usize| {
            let cell = &table.rows[row].cells[column];
            if cell.custom_data_items.is_empty() {
                return None;
            }
            let alone = sheet.range(row, column).is_none() && !sheet.is_title(row);
            Flow::of(cell).over.filter(|_| alone)
        };
        for row in 0..rows {
            for column in 0..columns {
                let cell = &table.rows[row].cells[column];
                let Some(over) = way(row, column) else {
                    continue;
                };
                if is_empty(cell) || shows_block(cell) {
                    continue;
                }
                let next = |n: usize| match over {
                    Over::Row => (row, column + n),
                    Over::Column => (row + n, column),
                };
                let joins = |(r, c): (usize, usize)| {
                    r < rows
                        && c < columns
                        && way(r, c) == Some(over)
                        && is_empty(&table.rows[r].cells[c])
                };
                let mut last = (row, column);
                for n in 1.. {
                    if !joins(next(n)) {
                        break;
                    }
                    last = next(n);
                    room.cross(over, last);
                    room.take(last);
                }
                room.over.insert((row, column), last);
            }
        }
        room
    }

    /// The cells whose text is centered over some under it: their row and
    /// column, and the last row.
    pub(crate) fn columns_under(&self) -> Vec<(usize, usize, usize)> {
        let spans = self.over.iter().filter(|((row, _), (last, _))| last > row);
        spans
            .map(|((row, column), (last, _))| (*row, *column, *last))
            .collect()
    }

    fn slot(&self, (row, column): (usize, usize)) -> usize {
        row * self.columns + column
    }

    fn mark(list: &mut Vec<bool>, slot: usize) {
        if list.len() <= slot {
            list.resize(slot + 1, false);
        }
        list[slot] = true;
    }

    fn cross(&mut self, along: Over, at: (usize, usize)) {
        let slot = self.slot(at);
        Self::mark(&mut self.crossed[usize::from(along == Over::Column)], slot);
    }

    fn take(&mut self, at: (usize, usize)) {
        let slot = self.slot(at);
        Self::mark(&mut self.taken, slot);
    }

    fn is_taken(&self, at: (usize, usize)) -> bool {
        self.taken.get(self.slot(at)).copied().unwrap_or(false)
    }

    /// The last row and column of what the text of the cell at `row` and
    /// `column` lies over: of its merged range, or of the empty cells it is
    /// centered over.
    pub(crate) fn end(&self, sheet: &Sheet<'_>, row: usize, column: usize) -> (usize, usize) {
        if let Some(range) = sheet.range(row, column) {
            let range = &sheet.merged[range];
            return (range.bottom_row, range.right_col);
        }
        let end = self.over.get(&(row, column));
        end.copied().unwrap_or((row, column))
    }

    /// Whether a text crosses the line at the left of the cell at `row` and
    /// `column`, or with `level`, the one over it.
    pub(crate) fn crosses(&self, level: bool, row: usize, column: usize) -> bool {
        let list = &self.crossed[usize::from(level)];
        list.get(self.slot((row, column))).copied().unwrap_or(false)
    }
}

/// `text` in one line, its lists too.
fn in_line(text: &str) -> String {
    let lines: Vec<&str> = text
        .split('\n')
        .map(|line| line.trim_start_matches('\t'))
        .collect();
    lines.join(" ").replace('\t', " ")
}

/// `said` in one line, with no codes.
fn one_line(said: &Spoken<'_>) -> String {
    in_line(&plain_paragraphs(&said.text))
}

/// How high the text of `cell` needs its rows to be, without its margins,
/// where they leave it `wide`.
pub(crate) fn rise(cell: &TableCell, look: &Look, factor: f64, wide: f64) -> f64 {
    let value = cell.text_value();
    if shows_block(cell) || value.is_empty() {
        return text_rise(look.height, 1);
    }
    let flow = Flow::of(cell);
    let shrinks = flow.fitting == Fitting::Shrink;
    if flow.stacked
        && let Some(said) = spoken(value)
    {
        let letters = one_line(&said).chars().count();
        return if shrinks {
            0.0
        } else {
            text_rise(look.height, letters)
        };
    }
    if look.quarters().is_some_and(|turn| turn % 2 == 1) {
        // Along the row's height, each paragraph on one line.
        let long = mtext_width(value, look.height, factor);
        return if shrinks || long <= 0.0 {
            0.0
        } else {
            long + SPARE * look.height
        };
    }
    let lines = match flow.fitting {
        Fitting::Wrap => mtext_lines(value, look.height, factor, wide),
        Fitting::Line | Fitting::Shrink => 1,
    };
    text_rise(look.height, lines)
}

/// How wide the text of `cell` is, without its margins, for its paragraphs
/// to be on one line each.
pub(crate) fn width(cell: &TableCell, look: &Look, factor: f64) -> f64 {
    let value = cell.text_value();
    let flow = Flow::of(cell);
    let said = spoken(value);
    let lines = plain_paragraphs(said.as_ref().map_or(value, |said| &said.text));
    if flow.stacked && said.is_some() {
        return mtext_width(&stacked(&in_line(&lines)), look.height, factor);
    }
    let one = flow.fitting != Fitting::Wrap;
    if look.quarters().is_some_and(|turn| turn % 2 == 1) {
        let count = if one { 1 } else { lines.lines().count() };
        return text_rise(look.height, count);
    }
    if one {
        return mtext_width(&mtext_content(&in_line(&lines)), look.height, factor);
    }
    mtext_width(value, look.height, factor)
}

/// The letters of `text`, one under another, as MTEXT content.
fn stacked(text: &str) -> String {
    let letters: Vec<String> = text.chars().map(String::from).collect();
    mtext_content(&letters.join("\n"))
}

/// A cell's text as it is drawn.
pub(crate) struct Setting<'a> {
    /// Its MTEXT content.
    pub(crate) value: Cow<'a, str>,
    pub(crate) height: f64,
    /// Where it goes: 1 to 9, along each row.
    pub(crate) alignment: usize,
    /// Whether its lines are as long as the cell.
    pub(crate) wraps: bool,
    /// Where it begins, along the row, when it does not go by its alignment.
    pub(crate) begins: Option<f64>,
}

/// How the text of the cell at `row` and `column` is drawn, `xs` being the
/// columns' edges and `tall` the height its margins leave it. One in a line
/// longer than its cell goes over the empty ones beside it, as `room` then
/// keeps.
pub(crate) fn setting<'a>(
    sheet: &Sheet<'_>,
    room: &mut Room,
    (row, column): (usize, usize),
    cell: &'a TableCell,
    look: &Look,
    (xs, tall): (&[f64], f64),
) -> Setting<'a> {
    let value = cell.text_value();
    let flow = Flow::of(cell);
    let last = room.end(sheet, row, column).1;
    let over = room.over.contains_key(&(row, column));
    let place = usize::try_from(look.alignment)
        .ok()
        .filter(|a| (1..=9).contains(a))
        .unwrap_or(5)
        - 1;
    let (across, up) = match flow.over.filter(|_| over) {
        Some(Over::Row) => (1, place / 3),
        Some(Over::Column) => (place % 3, 1),
        None => (place % 3, place / 3),
    };
    let turn = look.quarters().unwrap_or_default();
    let mut set = Setting {
        value: Cow::Borrowed(value),
        height: look.height,
        alignment: 3 * up + across + 1,
        // Along the row's height it is on one line.
        wraps: turn.is_multiple_of(2) && flow.fitting == Fitting::Wrap,
        begins: None,
    };
    let Some(said) = spoken(value) else {
        return set; // with codes of its own, as they say
    };
    let shrinks = flow.fitting == Fitting::Shrink;
    let shrunk = |long: f64, room: f64| {
        if shrinks && room > 0.0 && long > room {
            look.height * room / long
        } else {
            look.height
        }
    };
    if flow.stacked {
        let text = one_line(&said);
        set.wraps = false;
        set.value = Cow::Owned(said.around(&stacked(&text)));
        set.height = shrunk(text_rise(look.height, text.chars().count()), tall);
        return set;
    }
    if flow.fitting == Fitting::Wrap {
        return set;
    }
    let text = one_line(&said);
    let factor = look.width_factor(sheet.cad);
    let content = mtext_content(&text);
    let long = mtext_width(&content, look.height, factor);
    set.value = Cow::Owned(said.around(&content));
    let (from, to) = (xs[column] + look.left, xs[last + 1] - look.right);
    if shrinks {
        let along = if turn % 2 == 1 { tall } else { to - from };
        set.height = shrunk(long + SPARE * look.height, along);
        return set;
    }
    if turn != 0 || long <= (to - from) * (1.0 + 1e-9) {
        return set;
    }
    if number(cell).is_some() {
        // Not read short: as a spreadsheet's.
        let mark = mtext_width("##", look.height, factor) - mtext_width("#", look.height, factor);
        let marks = ((to - from) / mark).floor().max(1.0) as usize;
        set.value = Cow::Owned(said.around(&"#".repeat(marks)));
        return set;
    }
    let start = from + (to - from - long) * across as f64 / 2.0;
    let alone = !over && sheet.range(row, column).is_none() && !sheet.is_title(row);
    let free = |room: &Room, c: usize| {
        alone
            && sheet.range(row, c).is_none()
            && is_empty(&sheet.table.rows[row].cells[c])
            && !room.is_taken((row, c))
    };
    let (mut first, mut last) = (column, last);
    while first > 0 && xs[first] + look.left > start && free(room, first - 1) {
        first -= 1;
    }
    while last + 1 < room.columns
        && xs[last + 1] - look.right < start + long
        && free(room, last + 1)
    {
        last += 1;
    }
    let seen = [
        xs[first] + look.left - start,
        xs[last + 1] - look.right - start,
    ];
    let (cut, begins) = cut_line(&text, look.height, factor, seen);
    for c in first..=last {
        room.take((row, c));
        if c > first {
            room.cross(Over::Row, (row, c));
        }
    }
    set.value = Cow::Owned(said.around(&mtext_content(&cut)));
    set.begins = Some(start + begins);
    set
}

#[cfg(test)]
#[path = "table_flow_tests.rs"]
mod tests;
