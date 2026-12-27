//! The formulas of a table's cells (ADR 0069 D7): read, kept as they were
//! written, moved with the cells they name, and worked out. Nothing here
//! knows of tables: who asks says what each cell holds.

use std::cell::Cell;
use std::fmt;

use crate::formula_blocks::PREFIX;
use crate::formula_functions::{Args, Context, Function};
use crate::formula_value::{Given, Look, Value, Wrong, added, text};

/// The most letters a formula has.
pub(crate) const MOST_LETTERS: usize = 8192;
/// The most parentheses one inside another.
const DEEPEST: usize = 64;
/// The most letters and figures of a cell's name: `ZZZ9999999`.
const MOST_IN_NAME: (usize, usize) = (3, 7);

/// The function that numbers a cell among those of its column.
const SERIAL: &str = "SERIAL";
/// Those a file of Excel marks as made after its form was.
const LATER_IN_EXCEL: [&str; 11] = [
    "CONCAT",
    "DAYS",
    "IFS",
    "MODE.SNGL",
    "RANK.EQ",
    "STDEV.S",
    "SWITCH",
    "TEXTJOIN",
    "VAR.S",
    "XLOOKUP",
    "XOR",
];

/// What a formula says where a cell it named is gone.
const LOST: &str = "#REF!";

/// A cell a formula names, `$` before what stays when it is copied.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Place {
    pub(crate) row: usize,
    pub(crate) column: usize,
    row_stays: bool,
    column_stays: bool,
}

impl Place {
    /// The cell at `row` and `column`, as `B3`.
    pub(crate) fn new(row: usize, column: usize) -> Self {
        Self {
            row,
            column,
            row_stays: false,
            column_stays: false,
        }
    }

    /// The cell `word` names, as `B3` or `$B$3`.
    pub(crate) fn read(word: &str) -> Option<Self> {
        let (column_stays, rest) = match word.strip_prefix('$') {
            Some(rest) => (true, rest),
            None => (false, word),
        };
        let letters = rest.find(|c: char| !c.is_ascii_alphabetic())?;
        let (name, rest) = rest.split_at(letters);
        let (row_stays, figures) = match rest.strip_prefix('$') {
            Some(rest) => (true, rest),
            None => (false, rest),
        };
        let sized = (1..=MOST_IN_NAME.0).contains(&name.len())
            && (1..=MOST_IN_NAME.1).contains(&figures.len())
            && figures.chars().all(|c| c.is_ascii_digit());
        if !sized {
            return None;
        }
        let column = name.bytes().fold(0, |all, letter| {
            all * 26 + usize::from(letter.to_ascii_uppercase() - b'A') + 1
        });
        Some(Self {
            row: figures.parse::<usize>().ok()?.checked_sub(1)?,
            column: column - 1,
            row_stays,
            column_stays,
        })
    }

    /// This cell with what does not stay `rows` and `columns` further; None
    /// before the first ones.
    pub(crate) fn shifted(self, rows: isize, columns: isize) -> Option<Self> {
        let moved = |at: usize, stays: bool, by: isize| {
            if stays {
                Some(at)
            } else {
                at.checked_add_signed(by)
            }
        };
        Some(Self {
            row: moved(self.row, self.row_stays, rows)?,
            column: moved(self.column, self.column_stays, columns)?,
            ..self
        })
    }

    /// Whether a sheet of Excel has it.
    fn is_in_excel(self) -> bool {
        self.row < 1_048_576 && self.column < 16_384
    }

    /// This cell at `row` and `column`, wherever it was.
    pub(crate) fn at(self, row: usize, column: usize) -> Self {
        Self {
            row,
            column,
            ..self
        }
    }
}

impl fmt::Display for Place {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let mut letters = Vec::new();
        let mut left = self.column + 1;
        while left > 0 {
            letters.push(char::from(b'A' + ((left - 1) % 26) as u8));
            left = (left - 1) / 26;
        }
        let name: String = letters.into_iter().rev().collect();
        let stays = |stays: bool| if stays { "$" } else { "" };
        let (column, row) = (stays(self.column_stays), stays(self.row_stays));
        write!(f, "{column}{name}{row}{}", self.row + 1)
    }
}

/// What a formula works out with several values.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CellFunction {
    /// What the numbers add up to.
    Sum,
    /// Their mean.
    Average,
    /// How many there are.
    Count,
    /// The greatest.
    Max,
    /// The least.
    Min,
}

impl CellFunction {
    const ALL: [Self; 5] = [Self::Sum, Self::Average, Self::Count, Self::Max, Self::Min];

    /// Its name, as AutoCAD writes those it has.
    pub fn name(self) -> &'static str {
        match self {
            Self::Sum => "Sum",
            Self::Average => "Average",
            Self::Count => "Count",
            Self::Max => "Max",
            Self::Min => "Min",
        }
    }

    /// Whether AutoCAD has it too.
    pub(crate) fn is_autocad(self) -> bool {
        matches!(self, Self::Sum | Self::Average | Self::Count)
    }

    /// The one so named, whatever its capitals.
    pub fn read(name: &str) -> Option<Self> {
        Self::ALL
            .into_iter()
            .find(|f| f.name().eq_ignore_ascii_case(name))
    }
}

/// A part of a formula as it is written.
#[derive(Clone, Debug, PartialEq)]
enum Word {
    /// A number, as it was typed.
    Number(String),
    /// What is between quotes.
    Text(String),
    Truth(bool),
    Cell(Place),
    Range(Place, Place),
    /// Cells that are gone.
    Lost,
    Call(&'static Function),
    /// `+ - * / ^ ( ) , & = < > % { }`, and one letter for `<=`, `>=`, `<>`.
    Sign(char),
}

impl Word {
    fn is_of_blocks(&self) -> bool {
        matches!(self, Self::Call(function) if function.name.starts_with(PREFIX))
    }
}

/// The signs of two letters, each as one.
const SIGNS: [(&str, char); 3] = [("<=", '\u{2264}'), (">=", '\u{2265}'), ("<>", '\u{2260}')];

/// What a formula works out: a value, or what is made of others.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum Node {
    Value(Value),
    Cell(Place),
    Range(Place, Place),
    Lost,
    /// A value of a function that is left out.
    Missing,
    /// Constant values, one after another.
    Array(Vec<Value>),
    Negate(Box<Node>),
    /// In hundredths, as many times as it says.
    Percent(Box<Node>, i32),
    /// The first with each of the others, one after another.
    Chain(Box<Node>, Vec<(char, Node)>),
    Call(&'static Function, Vec<Node>),
}

/// A formula that can be worked out.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Formula {
    words: Vec<Word>,
    root: Node,
}

/// What a formula gives.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Outcome {
    pub(crate) value: Value,
    /// Whether AutoCAD does not work it out, or not to the same.
    pub(crate) ours: bool,
}

/// The formula in `text`, what comes after its `=`; None when it is no
/// formula, for whoever typed it to see.
pub(crate) fn after_equals(text: &str) -> Option<&str> {
    let said = text.trim().strip_prefix('=')?.trim();
    (!said.is_empty()).then_some(said)
}

impl Formula {
    fn of(words: Vec<Word>) -> Option<Self> {
        let root = Reader::root(&words)?;
        Some(Self { words, root })
    }

    /// Reads `text`, with no `=` before it.
    pub(crate) fn read(text: &str) -> Option<Self> {
        Self::of(words(text)?)
    }

    /// It with each cell and range where `cell` and `range` say; None is one
    /// that is gone.
    pub(crate) fn moved(
        &self,
        cell: impl Fn(Place) -> Option<Place>,
        range: impl Fn(Place, Place) -> Option<(Place, Place)>,
    ) -> Self {
        let words: Vec<Word> = self
            .words
            .iter()
            .map(|word| match word {
                Word::Cell(place) => cell(*place).map_or(Word::Lost, Word::Cell),
                Word::Range(from, to) => {
                    range(*from, *to).map_or(Word::Lost, |(from, to)| Word::Range(from, to))
                }
                other => other.clone(),
            })
            .collect();
        // The words are as many and of the same kinds: they read alike.
        let root = Reader::root(&words).unwrap_or(Node::Lost);
        Self { words, root }
    }

    /// It with `function` in place of its own; None when it is more than one
    /// function of something.
    pub(crate) fn with_function(&self, function: CellFunction) -> Option<Self> {
        let mut words = self.words.clone();
        let Some(Word::Call(own)) = words.first() else {
            return None;
        };
        if !matches!(self.root, Node::Call(..)) {
            return None;
        }
        CellFunction::read(own.name)?;
        words[0] = Word::Call(Function::read(function.name())?);
        Self::of(words)
    }

    /// Whether it is one function of cells of its own `column` over its `row`
    /// and of nothing else: `Some` with the first of their rows, if any is
    /// left.
    pub(crate) fn adds_up(&self, row: usize, column: usize) -> Option<Option<usize>> {
        self.with_function(CellFunction::Sum)?;
        let mut first: Option<usize> = None;
        for word in &self.words[1..] {
            let [top, left, bottom, right] = match word {
                Word::Cell(at) => [at.row, at.column, at.row, at.column],
                Word::Range(from, to) => corners(*from, *to),
                Word::Lost | Word::Sign('(' | ')' | ',') => continue,
                _ => return None,
            };
            if (left, right) != (column, column) || bottom >= row {
                return None;
            }
            first = Some(first.map_or(top, |first| first.min(top)));
        }
        Some(first)
    }

    /// It, one that [`adds_up`](Self::adds_up), without the cells that are
    /// gone; None when it has no others.
    pub(crate) fn without_lost(&self) -> Option<Self> {
        let named = self
            .words
            .iter()
            .filter(|word| matches!(word, Word::Cell(_) | Word::Range(..)));
        let mut words = vec![self.words.first()?.clone(), Word::Sign('(')];
        for (at, word) in named.enumerate() {
            if at > 0 {
                words.push(Word::Sign(','));
            }
            words.push(word.clone());
        }
        words.push(Word::Sign(')'));
        // A function of nothing is none.
        Self::of(words)
    }

    /// The cells it needs, each with its row and column: a cell, or the first
    /// and the last of a range.
    pub(crate) fn needs(&self) -> Vec<[usize; 4]> {
        fn add(node: &Node, needs: &mut Vec<[usize; 4]>) {
            match node {
                Node::Cell(at) => needs.push([at.row, at.column, at.row, at.column]),
                Node::Range(from, to) => needs.push(corners(*from, *to)),
                Node::Negate(node) | Node::Percent(node, _) => add(node, needs),
                Node::Chain(first, others) => {
                    add(first, needs);
                    others.iter().for_each(|(_, node)| add(node, needs));
                }
                Node::Call(function, nodes) if !function.asks_where() => {
                    nodes.iter().for_each(|node| add(node, needs));
                }
                _ => {}
            }
        }
        let mut needs = Vec::new();
        add(&self.root, &mut needs);
        needs
    }

    /// Whether it numbers its cell among those of its column.
    pub(crate) fn is_numbered(&self) -> bool {
        let serial = |word: &Word| matches!(word, Word::Call(function) if function.name == SERIAL);
        self.words.iter().any(serial)
    }

    /// Whether it asks for the drawing's blocks.
    pub(crate) fn is_of_blocks(&self) -> bool {
        self.words.iter().any(Word::is_of_blocks)
    }

    /// It with block `old` called `new` where a function of blocks names it.
    pub(crate) fn with_block(&self, old: &str, new: &str) -> Self {
        let mut words = self.words.clone();
        for at in 2..words.len() {
            // Its parenthesis is between them.
            let given = words[at - 2].is_of_blocks();
            if let Word::Text(name) = &mut words[at]
                && given
                && name.trim().eq_ignore_ascii_case(old)
            {
                new.clone_into(name);
            }
        }
        Self::of(words).unwrap_or_else(|| self.clone())
    }

    /// Whether AutoCAD can read it.
    fn is_autocad(&self) -> bool {
        self.words.iter().all(|word| match word {
            Word::Text(_) | Word::Truth(_) => false,
            Word::Call(function) => function.is_autocad(),
            Word::Sign(sign) => matches!(sign, '+' | '-' | '*' | '/' | '^' | '(' | ')' | ','),
            Word::Number(_) | Word::Cell(_) | Word::Range(..) | Word::Lost => true,
        })
    }

    /// It as it is kept and shown, with no `=`.
    pub(crate) fn text(&self) -> String {
        written(&self.words, |function, text| text.push_str(function.name))
    }

    /// It as AutoCAD writes it; None for one it cannot read.
    pub(crate) fn autocad(&self) -> Option<String> {
        self.is_autocad().then(|| {
            written(&self.words, |function, text| {
                let name = CellFunction::read(function.name).map_or("", CellFunction::name);
                text.push_str(name);
            })
        })
    }

    /// It as a file of Excel has it: `NE` as its sign, and the functions Excel
    /// got after its file was made with their mark. None for one Excel does
    /// not have, of running numbers or of blocks, or past its last cells.
    pub(crate) fn excel(&self) -> Option<String> {
        let known = |word: &Word| match word {
            Word::Call(function) => function.name != SERIAL && !word.is_of_blocks(),
            Word::Cell(at) => at.is_in_excel(),
            Word::Range(from, to) => from.is_in_excel() && to.is_in_excel(),
            _ => true,
        };
        if !self.words.iter().all(known) {
            return None;
        }
        let text = written(&with_signs(&self.words, true)?, |function, text| {
            if LATER_IN_EXCEL.contains(&function.name) {
                text.push_str("_xlfn.");
            }
            text.push_str(function.name);
        });
        (text.len() <= MOST_LETTERS).then_some(text)
    }

    /// What it gives. An error in any cell it names is its own, but for the
    /// functions that ask for it. One AutoCAD can read is worked out as it
    /// does, or as Excel when it names dates, percentages or texts, which
    /// AutoCAD does not know.
    pub(crate) fn outcome(&self, context: &Context<'_>) -> Outcome {
        let ours = |ours: bool, value: Result<Value, Wrong>| Outcome {
            value: match value {
                Ok(Value::Nothing) => Value::from(0.0),
                Ok(value) => value,
                Err(Wrong) => Value::Error,
            },
            ours,
        };
        if !self.is_autocad() {
            return ours(true, self.root.give(context));
        }
        let odd = Cell::new(false);
        let left = self.root.plain(context, &odd);
        let number = left.and_then(|left| left.one(&odd));
        let number = number.and_then(sound).map(Value::from);
        if odd.get()
            && let Ok(value) = self.root.give(context)
            && number != Ok(value.clone())
        {
            return ours(true, Ok(value));
        }
        ours(false, number)
    }
}

/// `number`, if it is one; never a zero with a sign.
fn sound(number: f64) -> Result<f64, Wrong> {
    number.is_finite().then_some(number + 0.0).ok_or(Wrong)
}

fn powered(a: f64, b: f64) -> Result<f64, Wrong> {
    // As Excel's.
    if a == 0.0 && b == 0.0 {
        return Err(Wrong);
    }
    Ok(a.powf(b))
}

/// What a part of a formula gives AutoCAD.
#[derive(Clone, Copy)]
enum Left {
    One(f64),
    /// A cell alone: its number, if it has one.
    Cell(Option<f64>),
    /// A cell with a text.
    Text,
    /// How many numbers there are in some cells and what they add up to.
    Many(usize, f64),
}

impl Left {
    /// It where one number goes.
    fn one(self, odd: &Cell<bool>) -> Result<f64, Wrong> {
        match self {
            Self::One(number) | Self::Cell(Some(number)) => Ok(number),
            Self::Text => {
                odd.set(true);
                Err(Wrong)
            }
            Self::Cell(None) | Self::Many(..) => Err(Wrong),
        }
    }
}

impl Node {
    /// What it gives, as Excel works it out.
    pub(crate) fn give(&self, context: &Context<'_>) -> Given {
        let value = match self {
            Self::Value(value) => value.clone(),
            Self::Cell(at) => context.cell(at.row, at.column),
            Self::Range(..) | Self::Lost | Self::Array(_) => return Err(Wrong),
            Self::Missing => Value::Nothing,
            Self::Negate(node) => {
                let (number, look) = node.give(context)?.with_look()?;
                Value::Number(-number, look)
            }
            Self::Percent(node, times) => {
                let number = node.give(context)?.number()?;
                Value::Number(number / 100_f64.powi(*times), Look::Percent)
            }
            Self::Chain(first, others) => {
                let mut value = first.give(context)?;
                for (sign, node) in others {
                    value = joined(value, *sign, node.give(context)?, context)?;
                }
                value
            }
            Self::Call(function, nodes) => (function.run)(&Args { nodes, context })?,
        };
        match value {
            Value::Error => Err(Wrong),
            Value::Number(number, look) => Ok(Value::Number(sound(number)?, look)),
            value => Ok(value),
        }
    }

    /// What it gives, as AutoCAD works it out; `odd` once it finds what
    /// AutoCAD does not know.
    fn plain(&self, context: &Context<'_>, odd: &Cell<bool>) -> Result<Left, Wrong> {
        let known = |look: Look| {
            if look != Look::Plain {
                odd.set(true);
            }
        };
        Ok(match self {
            Self::Value(value) => Left::One(value.number()?),
            Self::Cell(at) => match context.cell(at.row, at.column) {
                Value::Number(number, look) => {
                    known(look);
                    Left::Cell(Some(number))
                }
                Value::Nothing => Left::Cell(None),
                Value::Text(_) | Value::Truth(_) | Value::Block(_) => Left::Text,
                Value::Error => return Err(Wrong),
            },
            Self::Range(from, to) => {
                let [top, first, bottom, last] = corners(*from, *to);
                let (mut count, mut sum) = (0, 0.0);
                for row in top..=bottom {
                    for column in first..=last {
                        match context.cell(row, column) {
                            Value::Number(number, look) => {
                                known(look);
                                (count, sum) = (count + 1, sum + number);
                            }
                            Value::Error => return Err(Wrong),
                            _ => {}
                        }
                    }
                }
                Left::Many(count, sum)
            }
            Self::Negate(node) => Left::One(-node.plain(context, odd)?.one(odd)?),
            Self::Chain(first, others) => {
                // All of them, for `odd` to know.
                let one = |node: &Self| node.plain(context, odd)?.one(odd);
                let first = one(first);
                let others: Vec<_> = others
                    .iter()
                    .map(|(sign, node)| (sign, one(node)))
                    .collect();
                let mut number = first?;
                for (sign, other) in others {
                    let other = other?;
                    number = match sign {
                        '+' => added(number, other),
                        '-' => added(number, -other),
                        '*' => number * other,
                        '/' => number / other,
                        _ => number.powf(other),
                    };
                }
                Left::One(number)
            }
            Self::Call(function, nodes) => {
                let (mut count, mut sum) = (0, 0.0);
                for node in nodes {
                    let (more, add) = match node.plain(context, odd)? {
                        Left::One(number) | Left::Cell(Some(number)) => (1, number),
                        Left::Cell(None) | Left::Text => (0, 0.0),
                        Left::Many(count, sum) => (count, sum),
                    };
                    (count, sum) = (count + more, sum + add);
                }
                Left::One(match CellFunction::read(function.name).ok_or(Wrong)? {
                    CellFunction::Sum => sum,
                    CellFunction::Average => sum / count as f64,
                    CellFunction::Count => count as f64,
                    // They are worked out as Excel does.
                    CellFunction::Max | CellFunction::Min => return Err(Wrong),
                })
            }
            _ => return Err(Wrong),
        })
    }
}

/// What `sign` makes of `a` and `b`.
fn joined(a: Value, sign: char, b: Value, context: &Context<'_>) -> Given {
    if sign == '&' {
        let says = context.says;
        return text(says.written(&a)? + &says.written(&b)?);
    }
    if !matches!(sign, '+' | '-' | '*' | '/' | '^') {
        let order = a.against(&b)?;
        return Ok(Value::Truth(match sign {
            '=' => order.is_eq(),
            '<' => order.is_lt(),
            '>' => order.is_gt(),
            '\u{2264}' => order.is_le(),
            '\u{2265}' => order.is_ge(),
            _ => order.is_ne(),
        }));
    }
    let ((a, a_look), (b, b_look)) = (a.with_look()?, b.with_look()?);
    let (number, look) = match sign {
        '+' => (added(a, b), a_look.added(b_look, false)),
        '-' => (added(a, -b), a_look.added(b_look, true)),
        '*' => (a * b, a_look.times(b_look, false)),
        '/' => (a / b, a_look.times(b_look, true)),
        _ => (powered(a, b)?, Look::Plain),
    };
    Ok(Value::Number(sound(number)?, look))
}

/// `words` as they are written, `call` writing each function's name.
fn written(words: &[Word], call: impl Fn(&'static Function, &mut String)) -> String {
    let mut written = String::new();
    for word in words {
        match word {
            Word::Number(text) => written.push_str(text),
            Word::Text(text) => {
                written.push_str(&format!("\"{}\"", text.replace('"', "\"\"")));
            }
            Word::Truth(truth) => written.push_str(if *truth { "TRUE" } else { "FALSE" }),
            Word::Cell(place) => written.push_str(&place.to_string()),
            Word::Range(from, to) => written.push_str(&format!("{from}:{to}")),
            Word::Lost => written.push_str(LOST),
            Word::Call(function) => call(function, &mut written),
            Word::Sign(sign) => match SIGNS.iter().find(|(_, one)| one == sign) {
                Some((two, _)) => written.push_str(two),
                None => written.push(*sign),
            },
        }
    }
    written
}

/// `words` with `<>` for each `NE`, which Excel does not have, in parentheses
/// unless it is all there is of a `whole` formula. None when it leaves one of
/// its values out.
fn with_signs(words: &[Word], whole: bool) -> Option<Vec<Word>> {
    let mut new = Vec::with_capacity(words.len());
    let mut at = 0;
    while let Some(word) = words.get(at) {
        at += 1;
        if !matches!(word, Word::Call(function) if function.name == "NE") {
            new.push(word.clone());
            continue;
        }
        // What is between its parentheses, and the comma that is its own.
        let (mut depth, mut comma, mut compares) = (0_usize, None, [false; 2]);
        let first = at + 1;
        let end = loop {
            match words.get(at)? {
                Word::Sign('(' | '{') => depth += 1,
                Word::Sign(')' | '}') if depth == 1 => break at,
                Word::Sign(')' | '}') => depth -= 1,
                Word::Sign(',') if depth == 1 => comma = Some(at),
                Word::Sign('=' | '<' | '>' | '\u{2264}' | '\u{2265}' | '\u{2260}')
                    if depth == 1 =>
                {
                    compares[usize::from(comma.is_some())] = true;
                }
                _ => {}
            }
            at += 1;
        };
        let comma = comma?;
        at = end + 1;
        let alone = whole && new.is_empty() && at == words.len();
        let sides = [(first..comma, compares[0]), (comma + 1..end, compares[1])];
        let mut parts = Vec::new();
        for (range, compares) in sides {
            let side = with_signs(&words[range], false).filter(|side| !side.is_empty())?;
            parts.push(if compares { enclosed(side) } else { side });
        }
        let all = parts.join(&[Word::Sign('\u{2260}')][..]);
        new.extend(if alone { all } else { enclosed(all) });
    }
    Some(new)
}

/// `words` in parentheses.
fn enclosed(words: Vec<Word>) -> Vec<Word> {
    let mut all = vec![Word::Sign('(')];
    all.extend(words);
    all.push(Word::Sign(')'));
    all
}

/// The first row and column and the last ones of a range.
pub(crate) fn corners(a: Place, b: Place) -> [usize; 4] {
    [
        a.row.min(b.row),
        a.column.min(b.column),
        a.row.max(b.row),
        a.column.max(b.column),
    ]
}

/// The words of `text`; None when some are no formula's.
fn words(text: &str) -> Option<Vec<Word>> {
    if text.len() > MOST_LETTERS {
        return None;
    }
    let mut words = Vec::new();
    let mut rest = text.trim_start();
    while let Some(first) = rest.chars().next() {
        let taken = if first.is_ascii_digit() || first == '.' {
            let end = number_end(rest);
            let number = &rest[..end];
            number.parse::<f64>().ok().filter(|n| n.is_finite())?;
            words.push(Word::Number(number.to_owned()));
            end
        } else if first == '"' {
            let (text, end) = quoted(rest)?;
            words.push(Word::Text(text));
            end
        } else if first.is_ascii_alphabetic() || first == '$' {
            let of_name = |c: char| c.is_ascii_alphanumeric() || c == '.';
            let of_word = |c: char| c.is_ascii_alphanumeric() || c == '$';
            let end_of = |of: &dyn Fn(char) -> bool| rest.find(|c| !of(c)).unwrap_or(rest.len());
            let (name, end) = (end_of(&of_name), end_of(&of_word));
            let (word, after) = rest.split_at(end);
            if rest[name..].trim_start().starts_with('(') {
                words.push(Word::Call(Function::read(&rest[..name])?));
                name
            } else if word.eq_ignore_ascii_case("TRUE") || word.eq_ignore_ascii_case("FALSE") {
                words.push(Word::Truth(word.eq_ignore_ascii_case("TRUE")));
                end
            } else {
                let from = Place::read(word)?;
                if let Some(after) = after.trim_start().strip_prefix(':') {
                    let after = after.trim_start();
                    let last = after.find(|c| !of_word(c)).unwrap_or(after.len());
                    words.push(Word::Range(from, Place::read(&after[..last])?));
                    rest.len() - after.len() + last
                } else {
                    words.push(Word::Cell(from));
                    end
                }
            }
        } else if rest.starts_with(LOST) {
            words.push(Word::Lost);
            LOST.len()
        } else if let Some((two, sign)) = SIGNS.iter().find(|(two, _)| rest.starts_with(two)) {
            words.push(Word::Sign(*sign));
            two.len()
        } else {
            words.push(Word::Sign(match first {
                '+' | '-' | '*' | '/' | '^' | '(' | ')' | ',' => first,
                '&' | '=' | '<' | '>' | '%' | '{' | '}' => first,
                // As where the comma is the decimals'.
                ';' => ',',
                '\u{2212}' => '-',
                _ => return None,
            }));
            first.len_utf8()
        };
        rest = rest[taken..].trim_start();
    }
    Some(words)
}

/// The text between quotes at the start of `text`, two of them being one of
/// its own, and where it ends. It goes on one line, as a file keeps it.
fn quoted(text: &str) -> Option<(String, usize)> {
    let mut said = String::new();
    let mut at = 1;
    loop {
        let end = at + text[at..].find('"')?;
        said.push_str(&text[at..end]);
        at = end + 1;
        if !text[at..].starts_with('"') {
            break;
        }
        said.push('"');
        at += 1;
    }
    (!said.contains(char::is_control)).then_some((said, at))
}

/// Where the number at the start of `text` ends.
fn number_end(text: &str) -> usize {
    let figures = |from: usize| {
        let rest = &text[from..];
        from + rest
            .find(|c: char| !c.is_ascii_digit())
            .unwrap_or(rest.len())
    };
    let mut end = figures(0);
    if text[end..].starts_with('.') {
        end = figures(end + 1);
    }
    if text[end..].starts_with(['e', 'E']) {
        let sign = usize::from(text[end + 1..].starts_with(['+', '-']));
        let power = figures(end + 1 + sign);
        if power > end + 1 + sign {
            end = power;
        }
    }
    end
}

/// Reads the words of a formula as spreadsheets do: `^` first, then `*` and
/// `/`, `+` and `-`, `&` and the comparisons, each from the left; a minus sign
/// goes before any of them, and `%` before it.
struct Reader<'a> {
    words: &'a [Word],
    at: usize,
    depth: usize,
}

impl<'a> Reader<'a> {
    fn root(words: &'a [Word]) -> Option<Node> {
        let mut reader = Self {
            words,
            at: 0,
            depth: 0,
        };
        let root = reader.signs(0)?;
        (reader.at == words.len()).then_some(root)
    }

    fn is(&self, sign: char) -> bool {
        self.words.get(self.at) == Some(&Word::Sign(sign))
    }

    fn takes(&mut self, sign: char) -> bool {
        let there = self.is(sign);
        self.at += usize::from(there);
        there
    }

    fn signs(&mut self, level: usize) -> Option<Node> {
        const LEVELS: [&[char]; 5] = [
            &['=', '<', '>', '\u{2264}', '\u{2265}', '\u{2260}'],
            &['&'],
            &['+', '-'],
            &['*', '/'],
            &['^'],
        ];
        let Some(signs) = LEVELS.get(level) else {
            return self.one();
        };
        let first = self.signs(level + 1)?;
        let mut others = Vec::new();
        while let Some(Word::Sign(sign)) = self.words.get(self.at) {
            if !signs.contains(sign) {
                break;
            }
            self.at += 1;
            others.push((*sign, self.signs(level + 1)?));
        }
        Some(if others.is_empty() {
            first
        } else {
            Node::Chain(Box::new(first), others)
        })
    }

    /// Whether there is an odd number of minus signs here.
    fn minus(&mut self) -> bool {
        let mut minus = false;
        loop {
            if self.takes('-') {
                minus = !minus;
            } else if !self.takes('+') {
                return minus;
            }
        }
    }

    fn one(&mut self) -> Option<Node> {
        let minus = self.minus();
        let word = self.words.get(self.at)?;
        self.at += 1;
        let mut node = match word {
            Word::Cell(place) => Node::Cell(*place),
            Word::Range(from, to) => Node::Range(*from, *to),
            Word::Lost => Node::Lost,
            Word::Sign('(') => {
                let node = self.inside()?;
                self.takes(')').then_some(node)?
            }
            Word::Sign('{') => self.array()?,
            Word::Sign(_) => return None,
            Word::Call(function) => self.call(function)?,
            constant => Node::Value(value(constant)?),
        };
        let mut hundredths = 0;
        while self.takes('%') {
            hundredths += 1;
        }
        if hundredths > 0 {
            node = Node::Percent(Box::new(node), hundredths);
        }
        Some(if minus {
            Node::Negate(Box::new(node))
        } else {
            node
        })
    }

    /// The values of `function`, those left out included.
    fn call(&mut self, function: &'static Function) -> Option<Node> {
        self.takes('(').then_some(())?;
        let mut nodes = Vec::new();
        if !self.is(')') {
            loop {
                let left_out = self.is(',') || self.is(')');
                nodes.push(if left_out && !function.is_autocad() {
                    Node::Missing
                } else {
                    self.inside()?
                });
                if !self.takes(',') {
                    break;
                }
            }
        }
        let whole = self.takes(')') && function.takes(nodes.len());
        whole.then_some(Node::Call(function, nodes))
    }

    /// The constants between braces, its first one taken.
    fn array(&mut self) -> Option<Node> {
        let mut values = Vec::new();
        loop {
            let minus = self.minus();
            let mut constant = value(self.words.get(self.at)?)?;
            self.at += 1;
            if minus {
                constant = Value::from(-constant.number().ok()?);
            }
            values.push(constant);
            if !self.takes(',') {
                break;
            }
        }
        self.takes('}').then_some(Node::Array(values))
    }

    /// What is inside parentheses, not too many deep.
    fn inside(&mut self) -> Option<Node> {
        self.depth += 1;
        (self.depth <= DEEPEST).then_some(())?;
        let node = self.signs(0)?;
        self.depth -= 1;
        Some(node)
    }
}

/// The constant `word` is, if it is one.
fn value(word: &Word) -> Option<Value> {
    match word {
        Word::Number(text) => Some(Value::from(text.parse::<f64>().ok()?)),
        Word::Text(text) => Some(Value::Text(text.as_str().into())),
        Word::Truth(truth) => Some(Value::Truth(*truth)),
        _ => None,
    }
}

#[cfg(test)]
#[path = "formula_tests.rs"]
mod tests;
