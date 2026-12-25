//! The formulas of a table's cells (ADR 0069 D7): read, kept as they were
//! written, moved with the cells they name, and worked out. Nothing here
//! knows of tables: who asks says what each cell holds.

use std::fmt;

/// The most letters a formula has.
pub(crate) const MOST_LETTERS: usize = 8192;
/// The most parentheses one inside another.
const DEEPEST: usize = 64;
/// The most letters and figures of a cell's name: `ZZZ9999999`.
const MOST_IN_NAME: (usize, usize) = (3, 7);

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
    fn read(word: &str) -> Option<Self> {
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
}

impl CellFunction {
    const ALL: [Self; 3] = [Self::Sum, Self::Average, Self::Count];

    /// Its name, as AutoCAD writes it.
    pub fn name(self) -> &'static str {
        match self {
            Self::Sum => "Sum",
            Self::Average => "Average",
            Self::Count => "Count",
        }
    }

    /// The one so named, whatever its capitals.
    pub fn read(name: &str) -> Option<Self> {
        Self::ALL
            .into_iter()
            .find(|f| f.name().eq_ignore_ascii_case(name))
    }

    /// What it makes of `count` numbers that add up to `sum`.
    fn of(self, count: usize, sum: f64) -> Value {
        match self {
            Self::Sum => Value::Number(sum),
            Self::Average if count == 0 => Value::Error,
            Self::Average => Value::Number(sum / count as f64),
            Self::Count => Value::Number(count as f64),
        }
    }
}

/// What a cell holds for a formula, or a formula gives.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum Value {
    /// Nothing a formula counts: it is empty, or a text.
    Nothing,
    Number(f64),
    /// It could not be worked out.
    Error,
}

/// A part of a formula as it is written.
#[derive(Clone, Debug, PartialEq)]
enum Word {
    /// A number, as it was typed.
    Number(String),
    Cell(Place),
    Range(Place, Place),
    /// Cells that are gone.
    Lost,
    Call(CellFunction),
    /// `+ - * / ^ ( ) ,`
    Sign(char),
}

/// A step of working it out, on the values the ones before left.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Step {
    Number(f64),
    Cell(Place),
    Range(Place, Place),
    Lost,
    Minus,
    Sign(char),
    /// With as many values as it says.
    Call(CellFunction, usize),
}

/// A formula that can be worked out.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Formula {
    words: Vec<Word>,
    steps: Vec<Step>,
}

/// The formula in `text`, what comes after its `=`; None when it is no
/// formula, for whoever typed it to see.
pub(crate) fn after_equals(text: &str) -> Option<&str> {
    let said = text.trim().strip_prefix('=')?.trim();
    (!said.is_empty()).then_some(said)
}

impl Formula {
    /// Reads `text`, with no `=` before it.
    pub(crate) fn read(text: &str) -> Option<Self> {
        let words = words(text)?;
        let steps = Reader::steps(&words)?;
        Some(Self { words, steps })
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
        let steps = Reader::steps(&words).unwrap_or_else(|| vec![Step::Lost]);
        Self { words, steps }
    }

    /// It with `function` in place of its own; None when it is more than one
    /// function of something.
    pub(crate) fn with_function(&self, function: CellFunction) -> Option<Self> {
        let mut words = self.words.clone();
        let first = words.first_mut()?;
        let alone = matches!(self.steps.last(), Some(Step::Call(..)));
        if !matches!(first, Word::Call(_)) || !alone {
            return None;
        }
        *first = Word::Call(function);
        let steps = Reader::steps(&words)?;
        Some(Self { words, steps })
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
        let steps = Reader::steps(&words)?;
        Some(Self { words, steps })
    }

    /// The cells it needs, each with its row and column: a cell, or the first
    /// and the last of a range.
    pub(crate) fn needs(&self) -> impl Iterator<Item = [usize; 4]> + '_ {
        self.steps.iter().filter_map(|step| match step {
            Step::Cell(at) => Some([at.row, at.column, at.row, at.column]),
            Step::Range(from, to) => Some(corners(*from, *to)),
            _ => None,
        })
    }

    /// It as it is kept and shown, with no `=`.
    pub(crate) fn text(&self) -> String {
        self.written(|function| function.name().to_uppercase())
    }

    /// It as AutoCAD writes it.
    pub(crate) fn autocad(&self) -> String {
        self.written(|function| function.name().to_owned())
    }

    fn written(&self, call: impl Fn(CellFunction) -> String) -> String {
        self.words
            .iter()
            .map(|word| match word {
                Word::Number(text) => text.clone(),
                Word::Cell(place) => place.to_string(),
                Word::Range(from, to) => format!("{from}:{to}"),
                Word::Lost => LOST.to_owned(),
                Word::Call(function) => call(*function),
                Word::Sign(sign) => sign.to_string(),
            })
            .collect()
    }

    /// What it gives, each cell holding what `holds` says of its row and
    /// column. An error in any cell it names is its own.
    pub(crate) fn value(&self, holds: impl Fn(usize, usize) -> Value) -> Value {
        /// A value a step left: alone, or how many numbers there are in some
        /// cells and what they add up to.
        #[derive(Clone, Copy)]
        enum Left {
            One(f64),
            /// A cell alone: its number, if it has one.
            Cell(Option<f64>),
            Many(usize, f64),
        }
        let mut left: Vec<Left> = Vec::new();
        for step in &self.steps {
            let new = match *step {
                Step::Number(number) => Left::One(number),
                Step::Cell(at) => match holds(at.row, at.column) {
                    Value::Number(number) => Left::Cell(Some(number)),
                    Value::Nothing => Left::Cell(None),
                    Value::Error => return Value::Error,
                },
                Step::Range(from, to) => {
                    let [top, first, bottom, last] = corners(from, to);
                    let (mut count, mut sum) = (0, 0.0);
                    for row in top..=bottom {
                        for column in first..=last {
                            match holds(row, column) {
                                Value::Number(number) => (count, sum) = (count + 1, sum + number),
                                Value::Nothing => {}
                                Value::Error => return Value::Error,
                            }
                        }
                    }
                    Left::Many(count, sum)
                }
                Step::Lost => return Value::Error,
                Step::Call(function, values) => {
                    let (mut count, mut sum) = (0, 0.0);
                    for value in left.split_off(left.len() - values) {
                        let (more, add) = match value {
                            Left::One(number) | Left::Cell(Some(number)) => (1, number),
                            Left::Cell(None) => (0, 0.0),
                            Left::Many(count, sum) => (count, sum),
                        };
                        (count, sum) = (count + more, sum + add);
                    }
                    match function.of(count, sum) {
                        Value::Number(number) => Left::One(number),
                        _ => return Value::Error,
                    }
                }
                Step::Minus | Step::Sign(_) => {
                    let mut number = || match left.pop() {
                        Some(Left::One(number) | Left::Cell(Some(number))) => Some(number),
                        _ => None,
                    };
                    let Some(b) = number() else {
                        return Value::Error;
                    };
                    let Step::Sign(sign) = step else {
                        left.push(Left::One(-b));
                        continue;
                    };
                    let Some(a) = number() else {
                        return Value::Error;
                    };
                    Left::One(match sign {
                        '+' => a + b,
                        '-' => a - b,
                        '*' => a * b,
                        '/' => a / b,
                        _ => a.powf(b),
                    })
                }
            };
            left.push(new);
        }
        match left.as_slice() {
            [Left::One(number) | Left::Cell(Some(number))] if number.is_finite() => {
                Value::Number(*number)
            }
            _ => Value::Error,
        }
    }
}

/// The first row and column and the last ones of a range.
fn corners(a: Place, b: Place) -> [usize; 4] {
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
        } else if first.is_ascii_alphabetic() || first == '$' {
            let of_word = |c: char| c.is_ascii_alphanumeric() || c == '$';
            let end = rest.find(|c| !of_word(c)).unwrap_or(rest.len());
            let (word, after) = rest.split_at(end);
            if after.trim_start().starts_with('(') {
                words.push(Word::Call(CellFunction::read(word)?));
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
        } else {
            words.push(Word::Sign(match first {
                '+' | '-' | '*' | '/' | '^' | '(' | ')' | ',' => first,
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

/// Puts the words of a formula in the order they are worked out, as AutoCAD
/// and spreadsheets do: `^` first, then `*` and `/`, then `+` and `-`, each
/// from the left, and a minus sign before any of them.
struct Reader<'a> {
    words: &'a [Word],
    at: usize,
    depth: usize,
    steps: Vec<Step>,
}

impl<'a> Reader<'a> {
    fn steps(words: &'a [Word]) -> Option<Vec<Step>> {
        let mut reader = Self {
            words,
            at: 0,
            depth: 0,
            steps: Vec::new(),
        };
        reader.signs(0)?;
        (reader.at == words.len()).then_some(reader.steps)
    }

    fn takes(&mut self, sign: char) -> bool {
        let there = self.words.get(self.at) == Some(&Word::Sign(sign));
        self.at += usize::from(there);
        there
    }

    fn signs(&mut self, level: usize) -> Option<()> {
        const LEVELS: [&[char]; 3] = [&['+', '-'], &['*', '/'], &['^']];
        let Some(signs) = LEVELS.get(level) else {
            return self.one();
        };
        self.signs(level + 1)?;
        while let Some(Word::Sign(sign)) = self.words.get(self.at) {
            if !signs.contains(sign) {
                break;
            }
            self.at += 1;
            self.signs(level + 1)?;
            self.steps.push(Step::Sign(*sign));
        }
        Some(())
    }

    fn one(&mut self) -> Option<()> {
        let mut minus = false;
        loop {
            if self.takes('-') {
                minus = !minus;
            } else if !self.takes('+') {
                break;
            }
        }
        let word = self.words.get(self.at)?;
        self.at += 1;
        match word {
            Word::Number(text) => self.steps.push(Step::Number(text.parse().ok()?)),
            Word::Cell(place) => self.steps.push(Step::Cell(*place)),
            Word::Range(from, to) => self.steps.push(Step::Range(*from, *to)),
            Word::Lost => self.steps.push(Step::Lost),
            Word::Sign('(') => {
                self.inside()?;
                self.takes(')').then_some(())?;
            }
            Word::Call(function) => {
                self.takes('(').then_some(())?;
                let mut values = 0;
                loop {
                    self.inside()?;
                    values += 1;
                    if !self.takes(',') {
                        break;
                    }
                }
                self.takes(')').then_some(())?;
                self.steps.push(Step::Call(*function, values));
            }
            Word::Sign(_) => return None,
        }
        if minus {
            self.steps.push(Step::Minus);
        }
        Some(())
    }

    /// What is inside parentheses, not too many deep.
    fn inside(&mut self) -> Option<()> {
        self.depth += 1;
        (self.depth <= DEEPEST).then_some(())?;
        self.signs(0)?;
        self.depth -= 1;
        Some(())
    }
}

#[cfg(test)]
#[path = "formula_tests.rs"]
mod tests;
