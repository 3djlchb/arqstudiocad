//! What the rules of a table give its cells (ADR 0069 D13), worked out from
//! what the cells hold. The rules are read in order: the first to set
//! something wins, and one that stops ends them for the cells it holds for.

use std::cmp::Ordering;
use std::collections::{HashMap, HashSet};

use acadrust::entities::Table;

use crate::block_data::Currencies;
use crate::block_table::{Laid, unaccented};
use crate::cell_text::NumberFormat;
use crate::document::Document;
use crate::error::DocumentResult;
use crate::formula::{Formula, after_equals};
use crate::formula_blocks::Blocks;
use crate::formula_functions::Context;
use crate::formula_value::{Calculation, Day, Look, Value, Wrong};
use crate::table_designs::{DesignOptions, Line, mix};
use crate::table_formulas::values;
use crate::table_rules::{
    AverageTest, CellRule, Comparison, IconSet, LimitKind, Period, RuleLimit, RuleTest, TextTest,
};

/// The color of a bar of a negative number.
const NEGATIVE: [u8; 3] = [0xE0, 0x52, 0x5A];
/// How near two numbers that are the same are.
const NOISE: f64 = 1e-9;
/// The most cells the formulas of the rules of a table read.
const MOST_READ: usize = 50_000_000;

/// The bar of a cell, along it from 0 to 1.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Bar {
    pub(crate) from: f64,
    pub(crate) to: f64,
    pub(crate) color: [u8; 3],
    pub(crate) solid: bool,
    /// Whether its number is less than 0: it fades the other way.
    pub(crate) negative: bool,
    /// Where 0 is, when some bar can go the other way from it.
    pub(crate) axis: Option<f64>,
}

/// What the rules give a cell.
#[derive(Clone, Debug, Default, PartialEq)]
pub(crate) struct Given {
    pub(crate) text: Option<[u8; 3]>,
    pub(crate) fill: Option<[u8; 3]>,
    pub(crate) outline: Option<[u8; 3]>,
    pub(crate) bold: bool,
    pub(crate) italic: bool,
    pub(crate) underline: bool,
    pub(crate) strike: bool,
    pub(crate) number: Option<NumberFormat>,
    pub(crate) bar: Option<Bar>,
    /// The icon of the set at that place, the first one of the greatest.
    pub(crate) icon: Option<(IconSet, usize)>,
    /// Whether what the cell says is not shown.
    pub(crate) only: Option<bool>,
}

impl Given {
    fn of(rule: &CellRule) -> Self {
        let format = &rule.format;
        Self {
            text: format.text,
            fill: format.fill,
            outline: format.outline,
            bold: format.bold,
            italic: format.italic,
            underline: format.underline,
            strike: format.strike,
            number: format.number.clone(),
            ..Self::default()
        }
    }

    /// With what `later` sets and this one does not.
    fn and(self, later: Self) -> Self {
        Self {
            text: self.text.or(later.text),
            fill: self.fill.or(later.fill),
            outline: self.outline.or(later.outline),
            bold: self.bold || later.bold,
            italic: self.italic || later.italic,
            underline: self.underline || later.underline,
            strike: self.strike || later.strike,
            number: self.number.or(later.number),
            bar: self.bar.or(later.bar),
            icon: self.icon.or(later.icon),
            only: self.only.or(later.only),
        }
    }
}

/// What the rules give each cell of a table they give something, by its row
/// and its column.
pub(crate) type AllGiven = HashMap<(usize, usize), Given>;

/// A cell a rule looks at, by its row and its column.
type Place = (usize, usize);

/// A table as its rules see it.
struct Seen<'a> {
    doc: &'a Document,
    values: Vec<Value>,
    tall: usize,
    wide: usize,
    /// The cells merged into another.
    hidden: HashSet<Place>,
    /// What each row is.
    lines: Vec<Line>,
    currencies: Currencies,
    blocks: Blocks<'a>,
    now: f64,
}

/// What `rules` give the cells of `table`, a
/// [`lifted`](crate::table_formulas::lifted) one laid as `laid` says when it
/// is made from the blocks; with what the cells hold, row by row.
pub(crate) fn given(
    doc: &Document,
    table: &Table,
    laid: Option<&Laid>,
    rules: &[CellRule],
) -> DocumentResult<(AllGiven, Vec<Value>)> {
    let mut hidden = HashSet::new();
    let (tall, wide) = (table.rows.len(), table.columns.len());
    for range in table.canonical_merged_ranges() {
        for row in range.top_row..=range.bottom_row {
            hidden.extend((range.left_col..=range.right_col).map(|column| (row, column)));
        }
        hidden.remove(&(range.top_row, range.left_col));
    }
    let seen = Seen {
        doc,
        values: values(doc, table)?,
        tall,
        wide,
        hidden,
        lines: doc.design_lines(table, laid, DesignOptions::default()),
        currencies: doc.currencies().unwrap_or_default(),
        blocks: Blocks::of(doc),
        now: doc.calculation().now(),
    };
    let mut all = AllGiven::new();
    let mut stopped = HashSet::new();
    let mut left = MOST_READ;
    for rule in rules {
        for (at, given) in seen.gives(rule, &mut left) {
            if stopped.contains(&at) {
                continue;
            }
            let own = all.remove(&at).unwrap_or_default();
            all.insert(at, own.and(given));
            if rule.stop {
                stopped.insert(at);
            }
        }
    }
    Ok((all, seen.values))
}

/// How `a` is against `b`; None when they are not of a kind.
fn order(a: &Value, b: &Value) -> Option<Ordering> {
    match (a, b) {
        (Value::Number(a, _), Value::Number(b, _)) => Some(against(*a, *b)),
        (Value::Text(_) | Value::Block(_), Value::Text(_) | Value::Block(_))
        | (Value::Truth(_), Value::Truth(_)) => a.against(b).ok(),
        _ => None,
    }
}

fn against(a: f64, b: f64) -> Ordering {
    if (a - b).abs() <= NOISE.max(1e-12 * a.abs().max(b.abs())) {
        Ordering::Equal
    } else {
        a.total_cmp(&b)
    }
}

/// `text` as it is looked for in another, or other cells say it.
fn plain(text: &str) -> String {
    text.to_lowercase().chars().map(unaccented).collect()
}

/// Whether day `day` is in `period`, today being `today`.
fn falls(day: f64, period: Period, today: f64) -> bool {
    let (day, today) = (day.floor(), today.floor());
    // Day 2 is a Monday, as 2027-01-04.
    let week = |day: f64| ((day - 2.0) / 7.0).floor();
    let month = |day: f64| Day::of(day).map(|day| day.year * 12 + day.month);
    let months = |by: i64| month(day).is_some() && month(day) == month(today).map(|m| m + by);
    match period {
        Period::Yesterday => day == today - 1.0,
        Period::Today => day == today,
        Period::Tomorrow => day == today + 1.0,
        Period::LastDays => day <= today && day > today - 7.0,
        Period::LastWeek => week(day) == week(today) - 1.0,
        Period::ThisWeek => week(day) == week(today),
        Period::NextWeek => week(day) == week(today) + 1.0,
        Period::LastMonth => months(-1),
        Period::ThisMonth => months(0),
        Period::NextMonth => months(1),
    }
}

/// What a rule's text says: a formula, or a value typed.
enum Said {
    Formula(Formula),
    Typed(Value),
}

impl Seen<'_> {
    fn says(&self) -> &Calculation {
        self.doc.calculation()
    }

    fn at(&self, (row, column): Place) -> &Value {
        &self.values[row * self.wide + column]
    }

    /// The cells `rule` looks at: the first one of those merged, and none of a
    /// row of totals if some is of the data.
    fn cells(&self, rule: &CellRule) -> Vec<Place> {
        let row_kinds = |top: usize, bottom: usize| &self.lines[top..=bottom.min(self.tall - 1)];
        let boxes = rule
            .cells
            .iter()
            .filter(|[top, left, ..]| *top < self.tall && *left < self.wide);
        let of_data = boxes.clone().any(|[top, _, bottom, _]| {
            let mut kinds = row_kinds(*top, *bottom).iter();
            kinds.any(|line| matches!(line, Line::Data(_) | Line::Header(_)))
        });
        let total = |row: usize| matches!(self.lines[row], Line::Total | Line::Subtotal);
        let mut met = HashSet::new();
        let mut cells = Vec::new();
        for [top, left, bottom, right] in boxes {
            for row in *top..=(*bottom).min(self.tall - 1) {
                if of_data && total(row) {
                    continue;
                }
                for column in *left..=(*right).min(self.wide - 1) {
                    let at = (row, column);
                    if !self.hidden.contains(&at) && met.insert(at) {
                        cells.push(at);
                    }
                }
            }
        }
        cells
    }

    /// `text` of a rule for `cells` of them, which may read as many as `left`
    /// says; None once they are too many.
    fn said(&self, text: &str, cells: usize, left: &mut usize) -> Option<Said> {
        let Some(formula) = after_equals(text) else {
            let number = NumberFormat::default()
                .number(text)
                .or_else(|| self.currencies.amount(text));
            let typed = number.map_or_else(|| self.says().typed(text.trim()), Value::from);
            return Some(Said::Typed(typed));
        };
        let formula = Formula::read(formula)?;
        let sizes = formula
            .needs()
            .into_iter()
            .map(|[top, left, bottom, right]| {
                let (bottom, right) = (bottom.min(self.tall), right.min(self.wide));
                (bottom.saturating_sub(top) + 1).saturating_mul(right.saturating_sub(left) + 1)
            });
        let read = sizes.fold(1_usize, usize::saturating_add);
        *left = left.checked_sub(read.checked_mul(cells)?)?;
        Some(Said::Formula(formula))
    }

    /// What `said` gives for the cell `at`, one of a rule whose first cell is
    /// `first`.
    fn give(&self, said: &Said, at: Place, first: Place) -> Value {
        let formula = match said {
            Said::Typed(value) => return value.clone(),
            Said::Formula(formula) => formula,
        };
        let by = |to: usize, from: usize| to as isize - from as isize;
        let (rows, columns) = (by(at.0, first.0), by(at.1, first.1));
        let moved;
        let formula = if (rows, columns) == (0, 0) {
            formula
        } else {
            let to = |place: crate::formula::Place| place.shifted(rows, columns);
            moved = formula.moved(to, |a, b| Some((to(a)?, to(b)?)));
            &moved
        };
        let context = Context {
            cell: &|row, column| {
                if row < self.tall && column < self.wide {
                    self.at((row, column)).clone()
                } else {
                    Value::Error
                }
            },
            here: at,
            serial: &|| 0,
            blocks: &self.blocks,
            now: self.now,
            says: self.says(),
        };
        formula.outcome(&context).value
    }

    /// What `value` says, to look for a text in it; None for an error.
    fn word(&self, value: &Value) -> Option<String> {
        self.says().written(value).ok().map(|text| plain(&text))
    }

    /// What `rule` alone gives each cell it holds for.
    fn gives(&self, rule: &CellRule, left: &mut usize) -> Vec<(Place, Given)> {
        let cells = self.cells(rule);
        let number = |at: &Place| match self.at(*at) {
            Value::Number(number, _) => Some(*number),
            _ => None,
        };
        let numbers: Vec<(Place, f64)> = cells
            .iter()
            .filter_map(|at| Some((*at, number(at)?)))
            .collect();
        let shown = match &rule.test {
            RuleTest::Bar {
                color,
                solid,
                only,
                limits,
            } => {
                let levels = self.levels(limits.iter(), &numbers, left);
                levels.map(|at| bars(&numbers, [at[0], at[1]], (*color, *solid, *only)))
            }
            RuleTest::Scale(points) => {
                let levels = self.levels(points.iter().map(|(limit, _)| limit), &numbers, left);
                let colors: Vec<[u8; 3]> = points.iter().map(|(_, color)| *color).collect();
                levels.map(|at| scale(&numbers, &at, &colors))
            }
            RuleTest::Icons {
                set,
                reversed,
                only,
                limits,
            } => {
                let levels = self.levels(limits.iter(), &numbers, left);
                levels.map(|at| icons(&numbers, &at, (*set, *reversed, *only)))
            }
            _ => {
                let holds = self.holds(rule, &cells, &numbers, left);
                return cells
                    .into_iter()
                    .filter(holds)
                    .map(|at| (at, Given::of(rule)))
                    .collect();
            }
        };
        // With a limit that cannot be worked out, it shows nothing.
        shown.unwrap_or_default()
    }

    /// Whether `rule`, one that asks something of `cells`, those with a
    /// number being `numbers`, holds for one of them.
    fn holds<'b>(
        &'b self,
        rule: &'b CellRule,
        cells: &[Place],
        numbers: &[(Place, f64)],
        left: &mut usize,
    ) -> Box<dyn Fn(&Place) -> bool + 'b> {
        let first = rule.first();
        let mut said = |text: &str| self.said(text, cells.len(), left);
        let number = |at: &Place| match self.at(*at) {
            Value::Number(number, _) => Some(*number),
            _ => None,
        };
        let never = || Box::new(|_: &Place| false);
        match &rule.test {
            RuleTest::Value(how, a, b) => {
                let two = matches!(how, Comparison::Between | Comparison::Outside);
                let (Some(a), Some(b)) = (said(a), said(if two { b } else { "" })) else {
                    return never();
                };
                Box::new(move |at| {
                    let value = self.at(*at);
                    if value.is_blank() || *value == Value::Error {
                        return false;
                    }
                    let to = |said: &Said| match self.give(said, *at, first) {
                        Value::Error => Err(Wrong),
                        other => Ok(order(value, &other)),
                    };
                    let Ok(one) = to(&a) else {
                        return false;
                    };
                    if *how == Comparison::Other {
                        return one != Some(Ordering::Equal);
                    }
                    let Some(one) = one else {
                        return false;
                    };
                    match how {
                        Comparison::Above => one.is_gt(),
                        Comparison::Below => one.is_lt(),
                        Comparison::Equal => one.is_eq(),
                        Comparison::Other => one.is_ne(),
                        Comparison::Least => one.is_ge(),
                        Comparison::Most => one.is_le(),
                        Comparison::Between | Comparison::Outside => {
                            let Ok(other) = to(&b) else {
                                return false;
                            };
                            // Whichever of them is the least.
                            let within = other.is_some_and(|other| {
                                one.is_ge() && other.is_le() || one.is_le() && other.is_ge()
                            });
                            within == (*how == Comparison::Between)
                        }
                    }
                })
            }
            RuleTest::Text(how, text) => {
                let Some(said) = said(text) else {
                    return never();
                };
                Box::new(move |at| {
                    let looked = self.word(&self.give(&said, *at, first));
                    let Some((own, looked)) = self.word(self.at(*at)).zip(looked) else {
                        return false;
                    };
                    match how {
                        TextTest::Has => own.contains(&looked),
                        TextTest::Not => !own.contains(&looked),
                        TextTest::Begins => own.starts_with(&looked),
                        TextTest::Ends => own.ends_with(&looked),
                    }
                })
            }
            RuleTest::Date(period) => Box::new(move |at| match self.at(*at) {
                Value::Number(day, Look::Date | Look::Moment) => falls(*day, *period, self.now),
                _ => false,
            }),
            RuleTest::Blank => Box::new(|at| self.at(*at).is_blank()),
            RuleTest::Filled => Box::new(|at| !self.at(*at).is_blank()),
            RuleTest::Error => Box::new(|at| *self.at(*at) == Value::Error),
            RuleTest::Sound => Box::new(|at| *self.at(*at) != Value::Error),
            RuleTest::Top {
                low,
                count,
                percent,
            } => {
                let mut sorted: Vec<f64> = numbers.iter().map(|(_, number)| *number).collect();
                sorted.sort_by(|a, b| if *low { a.total_cmp(b) } else { b.total_cmp(a) });
                let count = *count as usize;
                let count = if *percent {
                    sorted.len() * count / 100
                } else {
                    count
                };
                let Some(edge) = sorted.get(count.clamp(1, sorted.len().max(1)) - 1).copied()
                else {
                    return never();
                };
                Box::new(move |at| {
                    number(at).is_some_and(|number| {
                        let way = against(number, edge);
                        if *low { way.is_le() } else { way.is_ge() }
                    })
                })
            }
            RuleTest::Average(how) => {
                if numbers.is_empty() {
                    return never();
                }
                let count = numbers.len() as f64;
                let mean = numbers.iter().map(|(_, number)| number).sum::<f64>() / count;
                let squares = numbers.iter().map(|(_, number)| (number - mean).powi(2));
                let far = (squares.sum::<f64>() / count).sqrt();
                Box::new(move |at| {
                    let Some(number) = number(at) else {
                        return false;
                    };
                    let by = |times: f64| against(number, mean + times * far);
                    match how {
                        AverageTest::Above => by(0.0).is_gt(),
                        AverageTest::Below => by(0.0).is_lt(),
                        AverageTest::Least => by(0.0).is_ge(),
                        AverageTest::Most => by(0.0).is_le(),
                        AverageTest::OneAbove => by(1.0).is_gt(),
                        AverageTest::OneBelow => by(-1.0).is_lt(),
                        AverageTest::TwoAbove => by(2.0).is_gt(),
                        AverageTest::TwoBelow => by(-2.0).is_lt(),
                    }
                })
            }
            RuleTest::Repeated(unique) => {
                let word = |at: &Place| {
                    let value = self.at(*at);
                    (!value.is_blank()).then(|| self.word(value)).flatten()
                };
                let mut times: HashMap<String, usize> = HashMap::new();
                for word in cells.iter().filter_map(word) {
                    *times.entry(word).or_default() += 1;
                }
                Box::new(move |at| {
                    word(at).is_some_and(|word| (times.get(&word) == Some(&1)) == *unique)
                })
            }
            RuleTest::Formula(formula) => {
                let Some(said) = said(formula) else {
                    return never();
                };
                Box::new(move |at| self.give(&said, *at, first).truth() == Ok(true))
            }
            RuleTest::Bar { .. } | RuleTest::Scale(_) | RuleTest::Icons { .. } => never(),
        }
    }

    /// The number each of `limits` is among `numbers`; None when some is
    /// none, or there are no numbers.
    fn levels<'b>(
        &self,
        limits: impl Iterator<Item = &'b RuleLimit>,
        numbers: &[(Place, f64)],
        left: &mut usize,
    ) -> Option<Vec<f64>> {
        let mut sorted: Vec<f64> = numbers.iter().map(|(_, number)| *number).collect();
        sorted.sort_by(f64::total_cmp);
        let (low, high) = (*sorted.first()?, *sorted.last()?);
        limits
            .enumerate()
            .map(|(at, limit)| {
                let mut number = || {
                    let said = self.said(&limit.value, 1, left)?;
                    match self.give(&said, (0, 0), (0, 0)) {
                        Value::Number(number, _) => Some(number),
                        _ => None,
                    }
                };
                Some(match limit.kind {
                    LimitKind::Automatic if at == 0 => low.min(0.0),
                    LimitKind::Automatic => high.max(0.0),
                    LimitKind::Least => low,
                    LimitKind::Greatest => high,
                    LimitKind::Number => number()?,
                    LimitKind::Percent => low + (high - low) * number()? / 100.0,
                    LimitKind::Percentile => {
                        let far = (number()? / 100.0).clamp(0.0, 1.0) * (sorted.len() - 1) as f64;
                        let under = sorted[far.floor() as usize];
                        under + (sorted[far.ceil() as usize] - under) * far.fract()
                    }
                })
            })
            .collect()
    }
}

/// The bars of `numbers` between the limits `at`: of a color, solid or not,
/// and alone or with their numbers.
fn bars(
    numbers: &[(Place, f64)],
    at: [f64; 2],
    (color, solid, only): ([u8; 3], bool, bool),
) -> Vec<(Place, Given)> {
    let (low, high) = (at[0].min(at[1]), at[0].max(at[1]));
    let long = if high > low { high - low } else { 1.0 };
    let along = |number: f64| ((number - low) / long).clamp(0.0, 1.0);
    let zero = along(0.0);
    let each = numbers.iter().map(|(place, number)| {
        let (end, negative) = (along(*number), *number < 0.0);
        let bar = Bar {
            from: end.min(zero),
            to: end.max(zero),
            color: if negative { NEGATIVE } else { color },
            solid,
            negative,
            axis: (zero > 0.0).then_some(zero),
        };
        let given = Given {
            bar: Some(bar),
            only: Some(only),
            ..Given::default()
        };
        (*place, given)
    });
    each.collect()
}

/// The fill of each of `numbers`, between those of `colors` at the limits
/// `at`.
fn scale(numbers: &[(Place, f64)], at: &[f64], colors: &[[u8; 3]]) -> Vec<(Place, Given)> {
    let each = numbers.iter().map(|(place, number)| {
        let mut part = 0;
        while part + 2 < at.len() && *number > at[part + 1] {
            part += 1;
        }
        let long = at[part + 1] - at[part];
        let far = if long == 0.0 {
            0.0
        } else {
            ((number - at[part]) / long).clamp(0.0, 1.0)
        };
        let given = Given {
            fill: Some(mix(colors[part], colors[part + 1], far)),
            ..Given::default()
        };
        (*place, given)
    });
    each.collect()
}

/// The icon of each of `numbers`, the first of the set from the limit `at`
/// first up.
fn icons(
    numbers: &[(Place, f64)],
    at: &[f64],
    (set, reversed, only): (IconSet, bool, bool),
) -> Vec<(Place, Given)> {
    let last = set.count() - 1;
    let each = numbers.iter().map(|(place, number)| {
        let from_up = at.iter().position(|level| against(*number, *level).is_ge());
        let icon = from_up.unwrap_or(last);
        let given = Given {
            icon: Some((set, if reversed { last - icon } else { icon })),
            only: Some(only),
            ..Given::default()
        };
        (*place, given)
    });
    each.collect()
}

#[cfg(test)]
#[path = "table_rules_given_tests.rs"]
mod tests;
