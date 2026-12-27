//! What the cells of a table hold for its formulas, and what these give
//! (ADR 0069 D7): numbers and how they are shown, texts, dates and whether
//! something is true. Dates are the days since 1899-12-30, as Excel's from
//! March 1900 on.

use std::borrow::Cow;
use std::cmp::Ordering;
use std::sync::Arc;
use std::time::{SystemTime, UNIX_EPOCH};

use crate::block_table::unaccented;
use crate::cell_text::{NumberFormat, NumberKind, ten_figures};

/// The most letters a text a formula gives has, as Excel's.
pub(crate) const MOST_TEXT: usize = 32_767;
/// The day 1970-01-01 is.
const UNIX_DAY: f64 = 25_569.0;
/// The day after the last one there is, 9999-12-31.
const END_OF_DAYS: f64 = 2_958_466.0;

/// How a number is shown in a cell with no format.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) enum Look {
    /// With ten figures at most.
    #[default]
    Plain,
    /// An amount of money, with two decimals.
    Cents,
    /// In hundredths, with those it has.
    Percent,
    /// An interest, in hundredths with two decimals.
    Interest,
    /// A day.
    Date,
    /// A day and its time.
    Moment,
}

impl Look {
    fn is_day(self) -> bool {
        matches!(self, Self::Date | Self::Moment)
    }

    fn is_percent(self) -> bool {
        matches!(self, Self::Percent | Self::Interest)
    }

    /// That of the sum of one so shown and `other`, or of what is left.
    pub(crate) fn added(self, other: Self, taken: bool) -> Self {
        match (self, other) {
            (a, b) if a.is_day() && b.is_day() => Self::Plain,
            (a, _) if a.is_day() => a,
            (_, b) if b.is_day() && !taken => b,
            (a, b) if a.is_percent() && b.is_percent() => {
                if a == b {
                    a
                } else {
                    Self::Percent
                }
            }
            (Self::Cents, _) | (_, Self::Cents) => Self::Cents,
            _ => Self::Plain,
        }
    }

    /// That of the product of one so shown and `other`, or of its share.
    pub(crate) fn times(self, other: Self, divided: bool) -> Self {
        match (self, other) {
            (Self::Cents, Self::Cents) => Self::Plain,
            (Self::Cents, _) => Self::Cents,
            (_, Self::Cents) if !divided => Self::Cents,
            _ => Self::Plain,
        }
    }

    /// `number` as it is shown.
    pub(crate) fn shows(self, number: f64) -> String {
        let format = |kind, decimals, after: &str| NumberFormat {
            kind,
            decimals,
            after: after.to_owned(),
            ..NumberFormat::default()
        };
        match self {
            Self::Plain => ten_figures(number),
            Self::Cents => format(NumberKind::Plain, 2, "").shows(number),
            Self::Percent => format!("{}%", ten_figures(number * 100.0)),
            Self::Interest => format(NumberKind::Percent, 2, "%").shows(number),
            Self::Date | Self::Moment => {
                let Some(day) = Day::of(number) else {
                    return ten_figures(number);
                };
                let date = format!("{:02}/{:02}/{:04}", day.day, day.month, day.year);
                if self == Self::Date {
                    return date;
                }
                format!("{date} {:02}:{:02}", day.hour, day.minute)
            }
        }
    }
}

/// What a cell holds for a formula, or a formula gives.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum Value {
    /// It is empty.
    Nothing,
    Number(f64, Look),
    Text(Arc<str>),
    Truth(bool),
    /// A block of the drawing, by its name.
    Block(Arc<str>),
    /// It could not be worked out.
    Error,
}

/// What cannot be worked out.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Wrong;

/// What a part of a formula gives.
pub(crate) type Given = Result<Value, Wrong>;

impl From<f64> for Value {
    fn from(number: f64) -> Self {
        Self::Number(number, Look::Plain)
    }
}

impl From<bool> for Value {
    fn from(truth: bool) -> Self {
        Self::Truth(truth)
    }
}

/// `text` as a formula gives it, not too long.
pub(crate) fn text(text: impl AsRef<str>) -> Given {
    let text = text.as_ref();
    // As many bytes are no more letters.
    if text.len() > MOST_TEXT && text.chars().count() > MOST_TEXT {
        return Err(Wrong);
    }
    Ok(Value::Text(text.into()))
}

/// How the user's language says what is true or not, and their time.
#[derive(Clone, Debug, PartialEq)]
pub struct Calculation {
    /// What a cell shows for what is true.
    pub yes: String,
    /// And for what is not.
    pub no: String,
    /// How many minutes their time is ahead of the world's.
    pub ahead: i32,
    /// What the user calls what is known of a block, each with the name
    /// [`BlockField`](crate::BlockField) gives it.
    pub data: Vec<(String, String)>,
}

impl Default for Calculation {
    fn default() -> Self {
        Self {
            yes: "TRUE".to_owned(),
            no: "FALSE".to_owned(),
            ahead: 0,
            data: Vec::new(),
        }
    }
}

impl Calculation {
    /// The moment it is now.
    pub(crate) fn now(&self) -> f64 {
        let since = SystemTime::now().duration_since(UNIX_EPOCH);
        let seconds = since.map_or(0.0, |since| since.as_secs() as f64);
        UNIX_DAY + (seconds + f64::from(self.ahead) * 60.0) / 86_400.0
    }

    /// Whether `text` says that something is true, or that it is not.
    pub(crate) fn truth(&self, text: &str) -> Option<bool> {
        let is = |word: &str| {
            // As many letters, before their capitals are looked at.
            text.len() <= word.len() * 2 && text.to_lowercase() == word.to_lowercase()
        };
        if is(&self.yes) || is("TRUE") {
            Some(true)
        } else {
            (is(&self.no) || is("FALSE")).then_some(false)
        }
    }

    /// What `text`, typed in a cell, holds for a formula: a percentage, a
    /// date or whether something is true, or the text it is. A number is for
    /// who asks to know, as a time is: `1:50` is a scale too.
    pub(crate) fn typed(&self, text: &str) -> Value {
        let said = text.trim();
        if said.is_empty() {
            return Value::Nothing;
        }
        if let Some((number, look)) = dated(said) {
            return Value::Number(number, look);
        }
        self.truth(said)
            .map_or_else(|| Value::Text(text.into()), Value::Truth)
    }

    /// `value` as it is shown, and joined to a text.
    pub(crate) fn written(&self, value: &Value) -> Result<String, Wrong> {
        Ok(match value {
            Value::Nothing => String::new(),
            Value::Number(number, look) => look.shows(*number),
            Value::Text(text) | Value::Block(text) => text.to_string(),
            Value::Truth(true) => self.yes.clone(),
            Value::Truth(false) => self.no.clone(),
            Value::Error => return Err(Wrong),
        })
    }
}

/// The percentage or the moment `text` writes.
pub(crate) fn dated(text: &str) -> Option<(f64, Look)> {
    percent(text).or_else(|| moment(text))
}

fn percent(text: &str) -> Option<(f64, Look)> {
    let number = NumberFormat::default().number(text.strip_suffix('%')?)?;
    Some((number / 100.0, Look::Percent))
}

/// The day `text` writes, as 31/12/2027 or 2027-12-31, with a time after it
/// or without.
fn moment(text: &str) -> Option<(f64, Look)> {
    let (date, time) = match text.split_once(' ') {
        Some((date, time)) => (date, Some(time.trim_start())),
        None => (text, None),
    };
    let part = |text: &str, most: usize| {
        let sound = (1..=most).contains(&text.len()) && text.bytes().all(|b| b.is_ascii_digit());
        sound.then(|| text.parse::<i64>().ok()).flatten()
    };
    let three = |sign: char| {
        let mut parts = date.split(sign);
        let found = [parts.next()?, parts.next()?, parts.next()?];
        parts.next().is_none().then_some(found)
    };
    let (year, month, day) = if let Some([day, month, year]) = three('/') {
        (year, month, day)
    } else {
        let [year, month, day] = three('-')?;
        (year, month, day)
    };
    if year.len() != 4 {
        return None;
    }
    let (year, month, day) = (part(year, 4)?, part(month, 2)?, part(day, 2)?);
    let number = date_of(year, month, day)?;
    // The 31st of a month without one is no date.
    let same = Day::of(number)?;
    if (same.month, same.day) != (month, day) {
        return None;
    }
    match time {
        Some(time) => Some((number + time_of(time)?, Look::Moment)),
        None => Some((number, Look::Date)),
    }
}

/// The part of a day `text` writes, as 14:30 or 14:30:15.
fn time_of(text: &str) -> Option<f64> {
    let mut parts = text.split(':');
    let mut next = |most: u32| -> Option<Option<f64>> {
        let Some(part) = parts.next() else {
            return Some(None);
        };
        let sound = (1..=2).contains(&part.len()) && part.bytes().all(|b| b.is_ascii_digit());
        let number: u32 = sound.then(|| part.parse().ok()).flatten()?;
        (number <= most).then_some(Some(f64::from(number)))
    };
    let (hour, minute, second) = (next(23)??, next(59)??, next(59)?.unwrap_or(0.0));
    parts.next().is_none().then_some(())?;
    Some((hour * 3600.0 + minute * 60.0 + second) / 86_400.0)
}

impl Value {
    /// The number it is, or a text that writes one.
    pub(crate) fn number(&self) -> Result<f64, Wrong> {
        self.with_look().map(|(number, _)| number)
    }

    /// It, a block as the text its name is.
    pub(crate) fn called(&self) -> Cow<'_, Self> {
        match self {
            Self::Block(name) => Cow::Owned(Self::Text(Arc::clone(name))),
            value => Cow::Borrowed(value),
        }
    }

    pub(crate) fn with_look(&self) -> Result<(f64, Look), Wrong> {
        match self {
            Self::Nothing => Ok((0.0, Look::Plain)),
            Self::Number(number, look) => Ok((*number, *look)),
            Self::Truth(truth) => Ok((f64::from(u8::from(*truth)), Look::Plain)),
            Self::Text(text) => {
                let said = text.trim();
                NumberFormat::default()
                    .number(said)
                    .or_else(|| time_of(said))
                    .map(|number| (number, Look::Plain))
                    .or_else(|| dated(said))
                    .ok_or(Wrong)
            }
            Self::Block(_) | Self::Error => Err(Wrong),
        }
    }

    pub(crate) fn truth(&self) -> Result<bool, Wrong> {
        match self {
            Self::Nothing => Ok(false),
            Self::Number(number, _) => Ok(*number != 0.0),
            Self::Truth(truth) => Ok(*truth),
            Self::Text(_) | Self::Block(_) | Self::Error => Err(Wrong),
        }
    }

    pub(crate) fn is_blank(&self) -> bool {
        match self {
            Self::Nothing => true,
            Self::Text(text) => text.is_empty(),
            _ => false,
        }
    }

    /// It against `other`, as Excel sorts them: numbers, texts whatever their
    /// capitals, and then what is true or not.
    pub(crate) fn against(&self, other: &Self) -> Result<Ordering, Wrong> {
        let kind = |value: &Self| match value {
            Self::Number(..) => Ok(0),
            Self::Text(_) | Self::Block(_) => Ok(1),
            Self::Truth(_) => Ok(2),
            Self::Nothing | Self::Error => Err(Wrong),
        };
        // What is empty is as nothing of the other's kind.
        let empty = |of: &Self| match of {
            Self::Text(_) => Self::Text("".into()),
            Self::Truth(_) => Self::Truth(false),
            _ => Self::from(0.0),
        };
        match (self, other) {
            (Self::Block(_), _) | (_, Self::Block(_)) => self.called().against(&other.called()),
            (Self::Nothing, Self::Nothing) => Ok(Ordering::Equal),
            (Self::Nothing, _) => empty(other).against(other),
            (_, Self::Nothing) => self.against(&empty(self)),
            (Self::Number(a, _), Self::Number(b, _)) => Ok(compared(*a, *b)),
            (Self::Text(a), Self::Text(b)) => {
                let (a, b) = (a.to_lowercase(), b.to_lowercase());
                let plain = |text: &str| text.chars().map(unaccented).collect::<String>();
                Ok(plain(&a).cmp(&plain(&b)).then_with(|| a.cmp(&b)))
            }
            (Self::Truth(a), Self::Truth(b)) => Ok(a.cmp(b)),
            _ => Ok(kind(self)?.cmp(&kind(other)?)),
        }
    }
}

/// `a` against `b`, without the noise of the last figures.
fn compared(a: f64, b: f64) -> Ordering {
    if near(a, b) {
        Ordering::Equal
    } else {
        a.total_cmp(&b)
    }
}

fn near(a: f64, b: f64) -> bool {
    a == b || (a - b).abs() <= 4.0 * f64::EPSILON * a.abs().max(b.abs())
}

/// `a` and `b` added up; nothing when only noise is left.
pub(crate) fn added(a: f64, b: f64) -> f64 {
    if near(a, -b) { 0.0 } else { a + b }
}

/// A moment, as a calendar and a clock say it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Day {
    pub(crate) year: i64,
    pub(crate) month: i64,
    pub(crate) day: i64,
    pub(crate) hour: i64,
    pub(crate) minute: i64,
    pub(crate) second: i64,
}

impl Day {
    /// The moment `number` is; None before the first or after the last.
    pub(crate) fn of(number: f64) -> Option<Self> {
        if !(0.0..END_OF_DAYS).contains(&number) {
            return None;
        }
        // As a clock, which does not say a second before it comes; the noise
        // of the number is far less than a hundredth of one.
        let seconds = (number * 86_400.0 + 0.01).floor() as i64;
        let (days, second) = (seconds.div_euclid(86_400), seconds.rem_euclid(86_400));
        // The days of a calendar whose years begin in March and whose cycles
        // of 400 years are alike.
        let since = days - 25_569 + 719_468;
        let (cycle, of_cycle) = (since.div_euclid(146_097), since.rem_euclid(146_097));
        let year =
            (of_cycle - of_cycle / 1_460 + of_cycle / 36_524 - of_cycle / 146_096).div_euclid(365);
        let of_year = of_cycle - (365 * year + year / 4 - year / 100);
        let month = (5 * of_year + 2) / 153;
        let day = of_year - (153 * month + 2) / 5 + 1;
        let month = if month < 10 { month + 3 } else { month - 9 };
        Some(Self {
            year: year + cycle * 400 + i64::from(month <= 2),
            month,
            day,
            hour: second / 3_600,
            minute: second / 60 % 60,
            second: second % 60,
        })
    }
}

/// The number of a day; a month past the last is of the next years, and a day
/// past its month's of the next ones. None out of the days there are.
pub(crate) fn date_of(year: i64, month: i64, day: i64) -> Option<f64> {
    let year = if (0..1_900).contains(&year) {
        year + 1_900
    } else {
        year
    };
    const FAR: std::ops::RangeInclusive<i64> = -10_000_000..=10_000_000;
    if !(1_900..=9_999).contains(&year) || !FAR.contains(&month) || !FAR.contains(&day) {
        return None;
    }
    let months = year * 12 + month - 1;
    let (year, month) = (months.div_euclid(12), months.rem_euclid(12) + 1);
    let year = year - i64::from(month <= 2);
    let (cycle, of_cycle) = (year.div_euclid(400), year.rem_euclid(400));
    let month = if month > 2 { month - 3 } else { month + 9 };
    let of_year = (153 * month + 2) / 5;
    let of_cycle = of_cycle * 365 + of_cycle / 4 - of_cycle / 100 + of_year;
    let number = (cycle * 146_097 + of_cycle - 719_468 + 25_569 + day - 1) as f64;
    (0.0..END_OF_DAYS).contains(&number).then_some(number)
}

#[cfg(test)]
#[path = "formula_value_tests.rs"]
mod tests;
