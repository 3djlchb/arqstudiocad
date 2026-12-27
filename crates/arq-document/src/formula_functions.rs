//! The functions of a table's formulas (ADR 0069 D7), a closed list with
//! Excel's names and results: which there are, how they take their values,
//! and those that choose, look up and count. The others are in
//! `formula_math.rs` and `formula_text.rs`.

use std::cmp::Ordering;
use std::fmt;

use crate::formula::{CellFunction, Node, corners};
use crate::formula_blocks::{self as blocks, Blocks};
use crate::formula_math as math;
use crate::formula_text as texts;
use crate::formula_value::{Calculation, Given, Look, Value, Wrong};

/// One of the functions.
pub(crate) struct Function {
    /// Excel's name, in English.
    pub(crate) name: &'static str,
    /// The fewest values it takes, and the most.
    least: usize,
    most: usize,
    pub(crate) run: fn(&Args<'_>) -> Given,
}

impl fmt::Debug for Function {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.name)
    }
}

impl PartialEq for Function {
    fn eq(&self, other: &Self) -> bool {
        self.name == other.name
    }
}

impl Function {
    /// The one so named in English, whatever its capitals.
    pub(crate) fn read(name: &str) -> Option<&'static Self> {
        let name = name.to_ascii_uppercase();
        let at = FUNCTIONS.binary_search_by(|function| function.name.cmp(&name));
        at.ok().map(|at| &FUNCTIONS[at])
    }

    pub(crate) fn takes(&self, values: usize) -> bool {
        (self.least..=self.most).contains(&values)
    }

    /// Whether AutoCAD has it too.
    pub(crate) fn is_autocad(&self) -> bool {
        CellFunction::read(self.name).is_some_and(CellFunction::is_autocad)
    }

    /// Whether it asks where some cells are, and not what they hold.
    pub(crate) fn asks_where(&self) -> bool {
        matches!(self.name, "ROW" | "COLUMN" | "ROWS" | "COLUMNS")
    }
}

/// The names of all the functions, with the fewest values each takes and the
/// most; None when there is no most.
pub fn table_functions() -> impl Iterator<Item = (&'static str, usize, Option<usize>)> {
    FUNCTIONS.iter().map(|function| {
        let most = (function.most != MANY).then_some(function.most);
        (function.name, function.least, most)
    })
}

/// Where a formula is worked out.
pub(crate) struct Context<'a> {
    /// What the cell at a row and a column holds; an error out of the table.
    pub(crate) cell: &'a dyn Fn(usize, usize) -> Value,
    /// Its own row and column.
    pub(crate) here: (usize, usize),
    /// How many cells of its column are numbered, down to its own.
    pub(crate) serial: &'a dyn Fn() -> usize,
    /// The blocks it can name.
    pub(crate) blocks: &'a Blocks<'a>,
    /// The moment it is.
    pub(crate) now: f64,
    pub(crate) says: &'a Calculation,
}

impl Context<'_> {
    pub(crate) fn cell(&self, row: usize, column: usize) -> Value {
        (self.cell)(row, column)
    }
}

/// The values a function is given, each worked out when it is asked for.
pub(crate) struct Args<'a> {
    pub(crate) nodes: &'a [Node],
    pub(crate) context: &'a Context<'a>,
}

impl<'a> Args<'a> {
    pub(crate) fn len(&self) -> usize {
        self.nodes.len()
    }

    /// Whether the one at `at` was given.
    pub(crate) fn has(&self, at: usize) -> bool {
        !matches!(self.nodes.get(at), None | Some(Node::Missing))
    }

    pub(crate) fn value(&self, at: usize) -> Given {
        self.nodes.get(at).ok_or(Wrong)?.give(self.context)
    }

    pub(crate) fn number(&self, at: usize) -> Result<f64, Wrong> {
        self.value(at)?.number()
    }

    /// The number at `at`, or `other` when it is left out.
    pub(crate) fn number_or(&self, at: usize, other: f64) -> Result<f64, Wrong> {
        if self.has(at) {
            self.number(at)
        } else {
            Ok(other)
        }
    }

    /// The number at `at` without its decimals.
    pub(crate) fn whole(&self, at: usize) -> Result<i64, Wrong> {
        whole(self.number(at)?)
    }

    pub(crate) fn whole_or(&self, at: usize, other: i64) -> Result<i64, Wrong> {
        if self.has(at) {
            self.whole(at)
        } else {
            Ok(other)
        }
    }

    pub(crate) fn text(&self, at: usize) -> Result<String, Wrong> {
        self.context.says.written(&self.value(at)?)
    }

    pub(crate) fn truth(&self, at: usize) -> Result<bool, Wrong> {
        self.truth_of(&self.value(at)?)
    }

    fn truth_of(&self, value: &Value) -> Result<bool, Wrong> {
        match value {
            Value::Text(text) => self.context.says.truth(text.trim()).ok_or(Wrong),
            value => value.truth(),
        }
    }

    /// The values at `at`: those of some cells or of a list, or one alone.
    pub(crate) fn grid(&self, at: usize) -> Result<Grid<'a>, Wrong> {
        Ok(match self.nodes.get(at).ok_or(Wrong)? {
            Node::Cell(place) => Grid::Cells(
                [place.row, place.column, place.row, place.column],
                self.context,
            ),
            Node::Range(from, to) => Grid::Cells(corners(*from, *to), self.context),
            Node::Array(values) => Grid::List(values),
            node => Grid::One(node.give(self.context)?),
        })
    }

    /// The numbers from the one at `from` on, as a sum takes them: those some
    /// cells or a list have, and each one alone, which has to be one.
    pub(crate) fn numbers(&self, from: usize) -> Result<Vec<(f64, Look)>, Wrong> {
        let mut numbers = Vec::new();
        for at in from..self.len() {
            match self.grid(at)? {
                Grid::One(value) => numbers.push(value.with_look()?),
                grid => {
                    for value in grid.values() {
                        match value {
                            Value::Number(number, look) => numbers.push((number, look)),
                            Value::Error => return Err(Wrong),
                            _ => {}
                        }
                    }
                }
            }
        }
        Ok(numbers)
    }

    /// Whether each of the values is true, but for texts and empty cells.
    fn truths(&self) -> Result<Vec<bool>, Wrong> {
        let mut truths = Vec::new();
        for at in 0..self.len() {
            match self.grid(at)? {
                Grid::One(value) => truths.push(self.truth_of(&value)?),
                grid => {
                    for value in grid.values() {
                        match value {
                            Value::Text(_) | Value::Block(_) | Value::Nothing => {}
                            value => truths.push(value.truth()?),
                        }
                    }
                }
            }
        }
        if truths.is_empty() {
            return Err(Wrong);
        }
        Ok(truths)
    }
}

/// `number` without its decimals.
pub(crate) fn whole(number: f64) -> Result<i64, Wrong> {
    const MOST: f64 = 9_007_199_254_740_992.0;
    let whole = math::steady(number).trunc();
    (whole.abs() <= MOST).then_some(whole as i64).ok_or(Wrong)
}

/// Values in rows and columns.
pub(crate) enum Grid<'a> {
    /// Those of some cells.
    Cells([usize; 4], &'a Context<'a>),
    /// A list of constants, in a row.
    List(&'a [Value]),
    One(Value),
}

impl Grid<'_> {
    fn size(&self) -> (usize, usize) {
        match self {
            Self::Cells([top, left, bottom, right], _) => (bottom - top + 1, right - left + 1),
            Self::List(values) => (1, values.len()),
            Self::One(_) => (1, 1),
        }
    }

    fn at(&self, row: usize, column: usize) -> Value {
        match self {
            Self::Cells([top, left, ..], context) => context.cell(top + row, left + column),
            Self::List(values) => values[column].clone(),
            Self::One(value) => value.clone(),
        }
    }

    /// The one at `at`, row by row.
    fn nth(&self, at: usize) -> Value {
        let (_, wide) = self.size();
        self.at(at / wide, at % wide)
    }

    pub(crate) fn values(&self) -> impl Iterator<Item = Value> + '_ {
        let (tall, wide) = self.size();
        (0..tall).flat_map(move |row| (0..wide).map(move |column| self.at(row, column)))
    }

    /// The numbers in it.
    pub(crate) fn numbers(&self) -> Result<Vec<(f64, Look)>, Wrong> {
        let mut numbers = Vec::new();
        for value in self.values() {
            match value {
                Value::Number(number, look) => numbers.push((number, look)),
                Value::Error => return Err(Wrong),
                _ => {}
            }
        }
        Ok(numbers)
    }

    /// As many cells as `size`, from its first one.
    fn sized(self, size: (usize, usize)) -> Result<Self, Wrong> {
        match self {
            Self::Cells([top, left, ..], context) => Ok(Self::Cells(
                [top, left, top + size.0 - 1, left + size.1 - 1],
                context,
            )),
            other if other.size() == size => Ok(other),
            _ => Err(Wrong),
        }
    }
}

/// What a value has to be for a function such as COUNTIF.
struct Test {
    /// How it compares, as a formula's signs.
    sign: char,
    want: Want,
}

enum Want {
    Number(f64),
    Truth(bool),
    /// Nothing at all.
    Empty,
    /// A text, with `*` and `?` for any letters.
    Text(Pattern, Value),
}

impl Test {
    fn new(value: Value, says: &Calculation) -> Result<Self, Wrong> {
        let equal = |want| Self { sign: '=', want };
        let text = match value {
            Value::Error => return Err(Wrong),
            Value::Truth(truth) => return Ok(equal(Want::Truth(truth))),
            Value::Text(text) | Value::Block(text) => text,
            value => return Ok(equal(Want::Number(value.number()?))),
        };
        let signs = [
            ("<=", '\u{2264}'),
            (">=", '\u{2265}'),
            ("<>", '\u{2260}'),
            ("<", '<'),
            (">", '>'),
            ("=", '='),
        ];
        let (sign, rest) = signs
            .iter()
            .find_map(|(sign, one)| Some((*one, text.strip_prefix(sign)?)))
            .unwrap_or(('=', &text));
        let value = Value::Text(rest.into());
        let want = if rest.is_empty() {
            Want::Empty
        } else if let Ok(number) = value.number() {
            Want::Number(number)
        } else if let Some(truth) = says.truth(rest) {
            Want::Truth(truth)
        } else {
            Want::Text(Pattern::new(rest), value)
        };
        Ok(Self { sign, want })
    }

    fn passes(&self, value: &Value) -> bool {
        let called = value.called();
        let value = &*called;
        let equality = matches!(self.sign, '=' | '\u{2260}');
        let order = match (&self.want, value) {
            (_, Value::Error) => None,
            (Want::Empty, value) => (equality && value.is_blank()).then_some(Ordering::Equal),
            (Want::Number(want), Value::Number(..)) => value.against(&Value::from(*want)).ok(),
            (Want::Number(want), Value::Text(_)) if equality => value
                .number()
                .and_then(|number| Value::from(number).against(&Value::from(*want)))
                .ok(),
            (Want::Truth(want), Value::Truth(truth)) => Some(truth.cmp(want)),
            (Want::Text(pattern, _), Value::Text(text)) if equality => {
                pattern.is(text).then_some(Ordering::Equal)
            }
            (Want::Text(_, want), Value::Text(_)) => value.against(want).ok(),
            _ => None,
        };
        match (self.sign, order) {
            ('=', order) => order == Some(Ordering::Equal),
            ('\u{2260}', order) => order != Some(Ordering::Equal),
            (_, None) => false,
            ('<', Some(order)) => order.is_lt(),
            ('>', Some(order)) => order.is_gt(),
            ('\u{2264}', Some(order)) => order.is_le(),
            (_, Some(order)) => order.is_ge(),
        }
    }
}

/// A text to be found whatever its capitals, `*` being any letters, `?` one
/// of them and `~` before either the sign itself.
pub(crate) struct Pattern(Vec<Letter>);

#[derive(Clone, Copy, PartialEq)]
enum Letter {
    This(char),
    One,
    Any,
}

fn lower(text: &str) -> Vec<char> {
    // Each letter as one, for a place in one text to be that in the other.
    let one = |c: char| c.to_lowercase().next().unwrap_or(c);
    text.chars().map(one).collect()
}

impl Pattern {
    pub(crate) fn new(text: &str) -> Self {
        let mut letters = Vec::new();
        let mut rest = lower(text).into_iter().peekable();
        while let Some(letter) = rest.next() {
            letters.push(match letter {
                '~' => Letter::This(
                    rest.next_if(|c| matches!(c, '*' | '?' | '~'))
                        .unwrap_or('~'),
                ),
                '?' => Letter::One,
                '*' => Letter::Any,
                letter => Letter::This(letter),
            });
        }
        Self(letters)
    }

    /// Whether `text` is one of those it says.
    fn is(&self, text: &str) -> bool {
        agrees(&self.0, &lower(text))
    }

    /// Where the first of those it says begins in `text`, from its letter
    /// `from` on.
    pub(crate) fn find(&self, text: &str, from: usize) -> Option<usize> {
        let text = lower(text);
        let star = self.0.iter().position(|letter| *letter == Letter::Any);
        let (head, tail) = self.0.split_at(star.unwrap_or(self.0.len()));
        let same = |at: &usize| {
            let there = text.get(*at..at + head.len());
            there.is_some_and(|there| agrees(head, there))
        };
        let at = (from..=text.len()).find(same)?;
        // What comes after `*` may be anywhere: if not after the first one,
        // after no other.
        let mut tail = tail.to_vec();
        tail.push(Letter::Any);
        agrees(&tail, &text[at + head.len()..]).then_some(at)
    }
}

/// Whether `text` is what `pattern` says, going back once at each letter.
fn agrees(pattern: &[Letter], text: &[char]) -> bool {
    let (mut p, mut t) = (0, 0);
    // The last `*`, and where what it takes ends.
    let mut star: Option<(usize, usize)> = None;
    while t < text.len() {
        match pattern.get(p) {
            Some(Letter::Any) => {
                star = Some((p, t));
                p += 1;
            }
            Some(Letter::One) => (p, t) = (p + 1, t + 1),
            Some(Letter::This(letter)) if *letter == text[t] => (p, t) = (p + 1, t + 1),
            _ => match &mut star {
                Some((at, end)) => {
                    *end += 1;
                    (p, t) = (*at + 1, *end);
                }
                None => return false,
            },
        }
    }
    pattern[p..].iter().all(|letter| *letter == Letter::Any)
}

/// How several numbers added up are shown.
pub(crate) fn look_of(numbers: &[(f64, Look)]) -> Look {
    let mut looks = numbers.iter().map(|(_, look)| *look);
    let first = looks.next().unwrap_or_default();
    looks.fold(first, |all, look| all.added(look, false))
}

/// How one of several numbers, or one between them, is shown.
pub(crate) fn common_look(numbers: &[(f64, Look)]) -> Look {
    match numbers {
        [(_, first), rest @ ..] if rest.iter().all(|(_, look)| look == first) => *first,
        _ => look_of(numbers),
    }
}

fn mean(numbers: &[(f64, Look)]) -> Given {
    if numbers.is_empty() {
        return Err(Wrong);
    }
    let sum: f64 = numbers.iter().map(|(number, _)| number).sum();
    Ok(Value::Number(
        sum / numbers.len() as f64,
        common_look(numbers),
    ))
}

/// What the values of `args` pass from the one at `from` on, a range and what
/// it has to be, and again: the places that pass all of them, and the size of
/// those ranges.
fn passing(args: &Args<'_>, from: usize) -> Result<(Vec<usize>, (usize, usize)), Wrong> {
    if args.len() < from + 2 || !(args.len() - from).is_multiple_of(2) {
        return Err(Wrong);
    }
    let size = args.grid(from)?.size();
    let mut places: Vec<usize> = (0..size.0.saturating_mul(size.1)).collect();
    for at in (from..args.len()).step_by(2) {
        let grid = args.grid(at)?;
        if grid.size() != size {
            return Err(Wrong);
        }
        let test = Test::new(args.value(at + 1)?, args.context.says)?;
        places.retain(|place| test.passes(&grid.nth(*place)));
    }
    Ok((places, size))
}

/// The numbers of `grid` at `places`.
fn chosen(grid: &Grid<'_>, places: &[usize]) -> Result<Vec<(f64, Look)>, Wrong> {
    let mut numbers = Vec::new();
    for place in places {
        match grid.nth(*place) {
            Value::Number(number, look) => numbers.push((number, look)),
            Value::Error => return Err(Wrong),
            _ => {}
        }
    }
    Ok(numbers)
}

/// The numbers a function such as SUMIF takes: a range, what it has to be and
/// the range with the numbers, or the same one.
fn chosen_if(args: &Args<'_>) -> Result<Vec<(f64, Look)>, Wrong> {
    let grid = args.grid(0)?;
    let test = Test::new(args.value(1)?, args.context.says)?;
    let (tall, wide) = grid.size();
    let places: Vec<usize> = (0..tall * wide)
        .filter(|place| test.passes(&grid.nth(*place)))
        .collect();
    let of = if args.has(2) {
        args.grid(2)?.sized((tall, wide))?
    } else {
        grid
    };
    chosen(&of, &places)
}

/// Where `value` is among `values`: `0` for the first one alike; `1` for the
/// last of the largest that are no larger; `-1` for the smallest no smaller.
fn sought(values: impl Iterator<Item = Value>, value: &Value, how: i64) -> Option<usize> {
    let value = match value {
        Value::Nothing => Value::from(0.0),
        value => value.clone(),
    };
    let alike = |other: &Value| std::mem::discriminant(other) == std::mem::discriminant(&value);
    if how == 0 {
        let pattern = match &value {
            Value::Text(text) => Some(Pattern::new(text)),
            _ => None,
        };
        let mut values = values;
        return values.position(|other| match (&other, &pattern) {
            (Value::Text(text), Some(pattern)) => pattern.is(text),
            _ => alike(&other) && other.against(&value) == Ok(Ordering::Equal),
        });
    }
    let (past, better) = if how > 0 {
        (Ordering::Greater, Ordering::Less)
    } else {
        (Ordering::Less, Ordering::Greater)
    };
    let mut best: Option<(usize, Value)> = None;
    for (at, other) in values.enumerate() {
        if !alike(&other) || other.against(&value) == Ok(past) {
            continue;
        }
        let worse = best
            .as_ref()
            .is_some_and(|(_, best)| other.against(best) == Ok(better));
        let again = how < 0
            && best
                .as_ref()
                .is_some_and(|(_, best)| other.against(best) == Ok(Ordering::Equal));
        if !worse && !again {
            best = Some((at, other));
        }
    }
    best.map(|(at, _)| at)
}

/// A place that is said from 1 on, from 0 on; an error out of `most`.
fn slot(at: i64, most: usize) -> Result<usize, Wrong> {
    let at = usize::try_from(at - 1).map_err(|_| Wrong)?;
    (at < most).then_some(at).ok_or(Wrong)
}

/// VLOOKUP, or HLOOKUP when `across`.
fn looked_up(args: &Args<'_>, across: bool) -> Given {
    let grid = args.grid(1)?;
    let (tall, wide) = grid.size();
    let how = i64::from(!args.has(3) || args.truth(3)?);
    let (value, by) = (args.value(0)?, args.whole(2)?);
    if across {
        let by = slot(by, tall)?;
        let row = (0..wide).map(|column| grid.at(0, column));
        let found = sought(row, &value, how).ok_or(Wrong)?;
        Ok(grid.at(by, found))
    } else {
        let by = slot(by, wide)?;
        let column = (0..tall).map(|row| grid.at(row, 0));
        let found = sought(column, &value, how).ok_or(Wrong)?;
        Ok(grid.at(found, by))
    }
}

fn xlookup(args: &Args<'_>) -> Given {
    let (by, of) = (args.grid(1)?, args.grid(2)?);
    let lined = |size: (usize, usize)| size.0 == 1 || size.1 == 1;
    if !lined(by.size()) || by.size() != of.size() {
        return Err(Wrong);
    }
    let value = args.value(0)?;
    let same = |other: Value| {
        std::mem::discriminant(&other) == std::mem::discriminant(&value)
            && other.against(&value) == Ok(Ordering::Equal)
    };
    match by.values().position(same) {
        Some(at) => Ok(of.nth(at)),
        None if args.has(3) => args.value(3),
        None => Err(Wrong),
    }
}

fn index(args: &Args<'_>) -> Given {
    let grid = args.grid(0)?;
    let (tall, wide) = grid.size();
    // Of a row alone, one number says the column.
    let (row, column) = if tall == 1 && args.len() == 2 {
        (1, args.whole(1)?)
    } else {
        (args.whole(1)?, args.whole_or(2, 1)?)
    };
    Ok(grid.at(slot(row, tall)?, slot(column, wide)?))
}

fn matched(args: &Args<'_>) -> Given {
    let grid = args.grid(1)?;
    let (tall, wide) = grid.size();
    if tall > 1 && wide > 1 {
        return Err(Wrong);
    }
    let how = args.whole_or(2, 1)?;
    let at = sought(grid.values(), &args.value(0)?, how).ok_or(Wrong)?;
    Ok(Value::from((at + 1) as f64))
}

fn choose(args: &Args<'_>) -> Given {
    let at = slot(args.whole(0)?, args.len() - 1)?;
    args.value(at + 1)
}

/// Where the cells at `at` are, or its own cell when nothing is there.
fn place(args: &Args<'_>) -> Result<[usize; 4], Wrong> {
    let (row, column) = args.context.here;
    match args.nodes.first() {
        None => Ok([row, column, row, column]),
        Some(Node::Cell(at)) => Ok([at.row, at.column, at.row, at.column]),
        Some(Node::Range(from, to)) => Ok(corners(*from, *to)),
        _ => Err(Wrong),
    }
}

fn counted(count: usize) -> Given {
    Ok(Value::from(count as f64))
}

fn ifs(args: &Args<'_>) -> Given {
    if !args.len().is_multiple_of(2) {
        return Err(Wrong);
    }
    for at in (0..args.len()).step_by(2) {
        if args.truth(at)? {
            return args.value(at + 1);
        }
    }
    Err(Wrong)
}

fn switch(args: &Args<'_>) -> Given {
    let value = args.value(0)?;
    let mut at = 1;
    while at + 1 < args.len() {
        if value.against(&args.value(at)?)? == Ordering::Equal {
            return args.value(at + 1);
        }
        at += 2;
    }
    args.value(at)
}

fn count(args: &Args<'_>) -> Given {
    let mut count = 0;
    for at in 0..args.len() {
        count += match args.grid(at)? {
            Grid::One(value) => usize::from(value.number().is_ok()),
            grid => grid.numbers()?.len(),
        };
    }
    counted(count)
}

fn count_filled(args: &Args<'_>) -> Given {
    let mut count = 0;
    for at in 0..args.len() {
        let grid = args.grid(at)?;
        count += grid
            .values()
            .filter(|value| *value != Value::Nothing)
            .count();
    }
    counted(count)
}

/// The largest of some numbers, or the smallest: 0 when there are none.
fn extreme(args: &Args<'_>, better: fn(&f64, &f64) -> bool) -> Given {
    let numbers = args.numbers(0)?;
    let best = numbers
        .into_iter()
        .reduce(|best, new| if better(&new.0, &best.0) { new } else { best });
    let (number, look) = best.unwrap_or_default();
    Ok(Value::Number(number, look))
}

fn sorted(mut numbers: Vec<(f64, Look)>) -> Vec<(f64, Look)> {
    numbers.sort_by(|a, b| a.0.total_cmp(&b.0));
    numbers
}

fn median(args: &Args<'_>) -> Given {
    let numbers = sorted(args.numbers(0)?);
    let half = numbers.len() / 2;
    if numbers.len() % 2 == 1 {
        let (number, look) = numbers[half];
        return Ok(Value::Number(number, look));
    }
    // Of none there is no middle.
    mean(numbers.get(half.wrapping_sub(1)..=half).unwrap_or(&[]))
}

/// The number most often there; the first of them when there are several.
fn mode(args: &Args<'_>) -> Given {
    let numbers = args.numbers(0)?;
    let ordered = sorted(numbers.clone());
    let times = |number: f64| {
        let from = ordered.partition_point(|(other, _)| other.total_cmp(&number).is_lt());
        let to = ordered.partition_point(|(other, _)| other.total_cmp(&number).is_le());
        to - from
    };
    let most = numbers.iter().map(|(n, _)| times(*n)).max().unwrap_or(0);
    let found = numbers.iter().find(|(n, _)| times(*n) == most);
    match found {
        Some((number, look)) if most > 1 => Ok(Value::Number(*number, *look)),
        _ => Err(Wrong),
    }
}

fn variance(args: &Args<'_>) -> Result<f64, Wrong> {
    let numbers = args.numbers(0)?;
    if numbers.len() < 2 {
        return Err(Wrong);
    }
    let mean = mean(&numbers)?.number()?;
    let squares: f64 = numbers.iter().map(|(n, _)| (n - mean).powi(2)).sum();
    Ok(squares / (numbers.len() - 1) as f64)
}

/// The number in one place from the largest, or from the smallest.
fn placed(args: &Args<'_>, largest: bool) -> Given {
    let mut numbers = sorted(args.grid(0)?.numbers()?);
    if largest {
        numbers.reverse();
    }
    let (number, look) = numbers[slot(args.whole(1)?, numbers.len())?];
    Ok(Value::Number(number, look))
}

fn rank(args: &Args<'_>) -> Given {
    let (own, numbers) = (args.number(0)?, args.grid(1)?.numbers()?);
    let up = args.number_or(2, 0.0)? != 0.0;
    if !numbers.iter().any(|(number, _)| *number == own) {
        return Err(Wrong);
    }
    let before = |number: f64| if up { number < own } else { number > own };
    counted(numbers.iter().filter(|(n, _)| before(*n)).count() + 1)
}

/// Whether the value is one `is` says, never an error.
fn is(args: &Args<'_>, is: impl Fn(&Value) -> bool) -> Given {
    Ok(Value::Truth(args.value(0).is_ok_and(|value| is(&value))))
}

const MANY: usize = usize::MAX;

const fn of(
    name: &'static str,
    least: usize,
    most: usize,
    run: fn(&Args<'_>) -> Given,
) -> Function {
    Function {
        name,
        least,
        most,
        run,
    }
}

/// All of them, by their names.
static FUNCTIONS: &[Function] = &[
    of("ABS", 1, 1, math::abs),
    of("ACOS", 1, 1, |a| math::of_angle(a, f64::acos)),
    of("AND", 1, MANY, |a| {
        Ok(a.truths()?.into_iter().all(|truth| truth).into())
    }),
    of("ASIN", 1, 1, |a| math::of_angle(a, f64::asin)),
    of("ATAN", 1, 1, |a| math::of_angle(a, f64::atan)),
    of("AVERAGE", 1, MANY, |a| mean(&a.numbers(0)?)),
    of("AVERAGEIF", 2, 3, |a| mean(&chosen_if(a)?)),
    of("BIN2DEC", 1, 1, |a| math::from_digits(a, 2)),
    of("BLOCK", 1, 1, blocks::block),
    of("BLOCK.COUNT", 1, 1, blocks::count),
    of("BLOCK.DATA", 2, 2, blocks::datum),
    of("CHOOSE", 2, MANY, choose),
    of("COLUMN", 0, 1, |a| counted(place(a)?[1] + 1)),
    of("COLUMNS", 1, 1, |a| {
        let [_, left, _, right] = place(a)?;
        counted(right - left + 1)
    }),
    of("CONCAT", 1, MANY, texts::concat),
    of("CONVERT", 3, 3, math::convert),
    of("COS", 1, 1, |a| math::of_angle(a, f64::cos)),
    of("COUNT", 1, MANY, count),
    of("COUNTA", 1, MANY, count_filled),
    of("COUNTBLANK", 1, 1, |a| {
        counted(a.grid(0)?.values().filter(Value::is_blank).count())
    }),
    of("COUNTIF", 2, 2, |a| counted(passing(a, 0)?.0.len())),
    of("COUNTIFS", 2, MANY, |a| counted(passing(a, 0)?.0.len())),
    of("DATE", 3, 3, texts::date),
    of("DAY", 1, 1, |a| texts::of_day(a, |day| day.day)),
    of("DAYS", 2, 2, |a| {
        Ok((a.number(0)?.floor() - a.number(1)?.floor()).into())
    }),
    of("DEC2BIN", 1, 1, |a| math::to_digits(a, 2)),
    of("DEC2HEX", 1, 1, |a| math::to_digits(a, 16)),
    of("DEGREES", 1, 1, |a| Ok(a.number(0)?.to_degrees().into())),
    of("EDATE", 2, 2, |a| texts::moved(a, false)),
    of("EFFECT", 2, 2, math::effect),
    of("EOMONTH", 2, 2, |a| texts::moved(a, true)),
    of("EXACT", 2, 2, |a| Ok((a.text(0)? == a.text(1)?).into())),
    of("EXP", 1, 1, |a| Ok(a.number(0)?.exp().into())),
    of("FALSE", 0, 0, |_| Ok(false.into())),
    of("FIND", 2, 3, texts::find),
    of("FIXED", 1, 2, texts::fixed),
    of("FV", 3, 5, math::fv),
    of("HEX2DEC", 1, 1, |a| math::from_digits(a, 16)),
    of("HLOOKUP", 3, 4, |a| looked_up(a, true)),
    of("HOUR", 1, 1, |a| texts::of_day(a, |day| day.hour)),
    of("IF", 2, 3, |a| match (a.truth(0)?, a.len()) {
        (true, _) => a.value(1),
        (false, 2) => Ok(false.into()),
        (false, _) => a.value(2),
    }),
    of("IFERROR", 2, 2, |a| a.value(0).or_else(|_| a.value(1))),
    of("IFS", 2, MANY, ifs),
    of("INDEX", 2, 3, index),
    of("INT", 1, 1, |a| {
        Ok(math::steady(a.number(0)?).floor().into())
    }),
    of("IPMT", 4, 6, math::ipmt),
    of("IRR", 1, 1, math::irr),
    of("ISBLANK", 1, 1, |a| is(a, |v| *v == Value::Nothing)),
    of("ISERROR", 1, 1, |a| Ok(a.value(0).is_err().into())),
    of("ISEVEN", 1, 1, |a| Ok((a.whole(0)? % 2 == 0).into())),
    of("ISNUMBER", 1, 1, |a| {
        is(a, |v| matches!(v, Value::Number(..)))
    }),
    of("ISODD", 1, 1, |a| Ok((a.whole(0)? % 2 != 0).into())),
    of("ISTEXT", 1, 1, |a| is(a, |v| matches!(v, Value::Text(_)))),
    of("LARGE", 2, 2, |a| placed(a, true)),
    of("LEFT", 1, 2, texts::left),
    of("LEN", 1, 1, |a| counted(a.text(0)?.chars().count())),
    of("LN", 1, 1, |a| Ok(a.number(0)?.ln().into())),
    of("LOG", 1, 2, math::log),
    of("LOG10", 1, 1, |a| Ok(a.number(0)?.log10().into())),
    of("LOWER", 1, 1, |a| texts::changed(a, str::to_lowercase)),
    of("MATCH", 2, 3, matched),
    of("MAX", 1, MANY, |a| extreme(a, |a, b| a > b)),
    of("MEDIAN", 1, MANY, median),
    of("MID", 3, 3, texts::mid),
    of("MIN", 1, MANY, |a| extreme(a, |a, b| a < b)),
    of("MINUTE", 1, 1, |a| texts::of_day(a, |day| day.minute)),
    of("MOD", 2, 2, math::modulo),
    of("MODE.SNGL", 1, MANY, mode),
    of("MONTH", 1, 1, |a| texts::of_day(a, |day| day.month)),
    of("MROUND", 2, 2, math::mround),
    of("NE", 2, 2, |a| {
        Ok(a.value(0)?.against(&a.value(1)?)?.is_ne().into())
    }),
    of("NETWORKDAYS", 2, 3, texts::working_days),
    of("NOMINAL", 2, 2, math::nominal),
    of("NOT", 1, 1, |a| Ok((!a.truth(0)?).into())),
    of("NOW", 0, 0, |a| {
        Ok(Value::Number(a.context.now, Look::Moment))
    }),
    of("NPER", 3, 5, math::nper),
    of("NPV", 2, MANY, math::npv),
    of("OR", 1, MANY, |a| {
        Ok(a.truths()?.into_iter().any(|truth| truth).into())
    }),
    of("PI", 0, 0, |_| Ok(std::f64::consts::PI.into())),
    of("PMT", 3, 5, math::pmt),
    of("POWER", 2, 2, math::power),
    of("PPMT", 4, 6, math::ppmt),
    of("PRODUCT", 1, MANY, math::product),
    of("PROPER", 1, 1, |a| texts::changed(a, texts::proper)),
    of("PV", 3, 5, math::pv),
    of("QUOTIENT", 2, 2, math::quotient),
    of("RADIANS", 1, 1, |a| Ok(a.number(0)?.to_radians().into())),
    of("RANK.EQ", 2, 3, rank),
    of("RATE", 3, 5, math::rate),
    of("REPT", 2, 2, texts::repeated),
    of("RIGHT", 1, 2, texts::right),
    of("ROUND", 2, 2, |a| {
        math::rounded(a.number(0)?, a.whole(1)?, math::Round::Near)
    }),
    of("ROUNDDOWN", 2, 2, |a| {
        math::rounded(a.number(0)?, a.whole(1)?, math::Round::Down)
    }),
    of("ROUNDUP", 2, 2, |a| {
        math::rounded(a.number(0)?, a.whole(1)?, math::Round::Up)
    }),
    of("ROW", 0, 1, |a| counted(place(a)?[0] + 1)),
    of("ROWS", 1, 1, |a| {
        let [top, _, bottom, _] = place(a)?;
        counted(bottom - top + 1)
    }),
    of("SEARCH", 2, 3, texts::search),
    of("SERIAL", 0, 0, |a| counted((a.context.serial)())),
    of("SIN", 1, 1, |a| math::of_angle(a, f64::sin)),
    of("SLN", 3, 3, math::sln),
    of("SMALL", 2, 2, |a| placed(a, false)),
    of("SQRT", 1, 1, |a| Ok(a.number(0)?.sqrt().into())),
    of("STDEV.S", 1, MANY, |a| Ok(variance(a)?.sqrt().into())),
    of("SUBSTITUTE", 3, 4, texts::substitute),
    of("SUM", 1, MANY, |a| math::sum(&a.numbers(0)?)),
    of("SUMIF", 2, 3, |a| math::sum(&chosen_if(a)?)),
    of("SUMIFS", 3, MANY, |a| {
        let (places, size) = passing(a, 1)?;
        let grid = a.grid(0)?;
        if grid.size() != size {
            return Err(Wrong);
        }
        math::sum(&chosen(&grid, &places)?)
    }),
    of("SUMPRODUCT", 1, MANY, sum_of_products),
    of("SWITCH", 3, MANY, switch),
    of("TAN", 1, 1, |a| math::of_angle(a, f64::tan)),
    of("TEXT", 2, 2, texts::formatted),
    of("TEXTJOIN", 3, MANY, texts::joined),
    of("TODAY", 0, 0, |a| {
        Ok(Value::Number(a.context.now.floor(), Look::Date))
    }),
    of("TRIM", 1, 1, |a| texts::changed(a, texts::trimmed)),
    of("TRUE", 0, 0, |_| Ok(true.into())),
    of("TRUNC", 1, 2, |a| {
        math::rounded(a.number(0)?, a.whole_or(1, 0)?, math::Round::Down)
    }),
    of("UPPER", 1, 1, |a| texts::changed(a, str::to_uppercase)),
    of("VALUE", 1, 1, |a| {
        let (number, look) = a.value(0)?.with_look()?;
        Ok(Value::Number(number, look))
    }),
    of("VAR.S", 1, MANY, |a| Ok(variance(a)?.into())),
    of("VLOOKUP", 3, 4, |a| looked_up(a, false)),
    of("WEEKDAY", 1, 2, texts::weekday),
    of("WORKDAY", 2, 3, texts::working_day),
    of("XLOOKUP", 3, 4, xlookup),
    of("XOR", 1, MANY, |a| {
        let odd = a.truths()?.into_iter().filter(|truth| *truth).count() % 2 == 1;
        Ok(odd.into())
    }),
    of("YEAR", 1, 1, |a| texts::of_day(a, |day| day.year)),
];

fn sum_of_products(args: &Args<'_>) -> Given {
    let mut grids = Vec::with_capacity(args.len());
    for at in 0..args.len() {
        grids.push(args.grid(at)?);
    }
    let size = grids[0].size();
    if grids.iter().any(|grid| grid.size() != size) {
        return Err(Wrong);
    }
    let mut sum = Vec::new();
    for at in 0..size.0 * size.1 {
        let (mut product, mut look) = (1.0, Look::Plain);
        for grid in &grids {
            let (number, own) = match grid.nth(at) {
                Value::Number(number, look) => (number, look),
                Value::Error => return Err(Wrong),
                _ => (0.0, look),
            };
            (product, look) = (product * number, look.times(own, false));
        }
        sum.push((product, look));
    }
    math::sum(&sum)
}

#[cfg(test)]
#[path = "formula_functions_tests.rs"]
mod tests;
