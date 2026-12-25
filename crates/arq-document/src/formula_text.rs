//! The functions of a table's formulas that work with texts, dates and times
//! (ADR 0069 D7).

use crate::cell_text::NumberFormat;
use crate::formula_functions::{Args, Pattern};
use crate::formula_math::{Round, round};
use crate::formula_value::{Day, Given, Look, MOST_TEXT, Value, Wrong, date_of, text};

/// How many letters the value at `at` says, or one.
fn letters(args: &Args<'_>, at: usize) -> Result<usize, Wrong> {
    usize::try_from(args.whole_or(at, 1)?).map_err(|_| Wrong)
}

pub(crate) fn left(args: &Args<'_>) -> Given {
    let many = letters(args, 1)?;
    text(args.text(0)?.chars().take(many).collect::<String>())
}

pub(crate) fn right(args: &Args<'_>) -> Given {
    let (said, many) = (args.text(0)?, letters(args, 1)?);
    let skipped = said.chars().count().saturating_sub(many);
    text(said.chars().skip(skipped).collect::<String>())
}

pub(crate) fn mid(args: &Args<'_>) -> Given {
    let (from, many) = (start(args, 1)?, letters(args, 2)?);
    let said = args.text(0)?;
    text(said.chars().skip(from).take(many).collect::<String>())
}

/// The letter the value at `at` says, the first being 1; or the first.
fn start(args: &Args<'_>, at: usize) -> Result<usize, Wrong> {
    letters(args, at)?.checked_sub(1).ok_or(Wrong)
}

pub(crate) fn changed(args: &Args<'_>, to: impl Fn(&str) -> String) -> Given {
    text(to(&args.text(0)?))
}

/// `said` with each word beginning in a capital and nothing else.
pub(crate) fn proper(said: &str) -> String {
    let mut new = String::with_capacity(said.len());
    let mut within = false;
    for letter in said.chars() {
        if within {
            new.extend(letter.to_lowercase());
        } else {
            new.extend(letter.to_uppercase());
        }
        within = letter.is_alphabetic();
    }
    new
}

/// `said` with one space between its words and none around them.
pub(crate) fn trimmed(said: &str) -> String {
    let words: Vec<&str> = said.split(' ').filter(|word| !word.is_empty()).collect();
    words.join(" ")
}

/// `more` after `all`, not too long.
fn push(all: &mut String, more: &str) -> Result<(), Wrong> {
    all.push_str(more);
    // Never more than four bytes for each letter.
    (all.len() <= MOST_TEXT * 4).then_some(()).ok_or(Wrong)
}

pub(crate) fn concat(args: &Args<'_>) -> Given {
    let mut all = String::new();
    for at in 0..args.len() {
        for value in args.grid(at)?.values() {
            push(&mut all, &args.context.says.written(&value)?)?;
        }
    }
    text(all)
}

pub(crate) fn joined(args: &Args<'_>) -> Given {
    let (between, no_empty) = (args.text(0)?, args.truth(1)?);
    let mut all = String::new();
    let mut first = true;
    for at in 2..args.len() {
        for value in args.grid(at)?.values() {
            let said = args.context.says.written(&value)?;
            if said.is_empty() && no_empty {
                continue;
            }
            if !std::mem::take(&mut first) {
                push(&mut all, &between)?;
            }
            push(&mut all, &said)?;
        }
    }
    text(all)
}

pub(crate) fn repeated(args: &Args<'_>) -> Given {
    let said = args.text(0)?;
    let times = usize::try_from(args.whole(1)?).map_err(|_| Wrong)?;
    if said.len().saturating_mul(times) > MOST_TEXT * 4 {
        return Err(Wrong);
    }
    text(said.repeat(times))
}

pub(crate) fn substitute(args: &Args<'_>) -> Given {
    let (said, old, new) = (args.text(0)?, args.text(1)?, args.text(2)?);
    let which = args.has(3).then(|| args.whole(3)).transpose()?;
    if which.is_some_and(|which| which < 1) {
        return Err(Wrong);
    }
    if old.is_empty() {
        return text(said);
    }
    let mut all = String::new();
    let mut end = 0;
    for ((at, _), time) in said.match_indices(&old).zip(1..) {
        if which.is_none_or(|which| which == time) {
            push(&mut all, &said[end..at])?;
            push(&mut all, &new)?;
            end = at + old.len();
        }
    }
    push(&mut all, &said[end..])?;
    text(all)
}

pub(crate) fn find(args: &Args<'_>) -> Given {
    let (sought, said, from) = (args.text(0)?, args.text(1)?, start(args, 2)?);
    let after = said.char_indices().map(|(at, _)| at).chain([said.len()]);
    let begin = after.clone().nth(from).ok_or(Wrong)?;
    let at = begin + said[begin..].find(&sought).ok_or(Wrong)?;
    Ok(Value::from((said[..at].chars().count() + 1) as f64))
}

pub(crate) fn search(args: &Args<'_>) -> Given {
    let (sought, said, from) = (args.text(0)?, args.text(1)?, start(args, 2)?);
    let at = Pattern::new(&sought).find(&said, from).ok_or(Wrong)?;
    Ok(Value::from((at + 1) as f64))
}

/// `number` with a comma every three figures when `thousands`.
fn figures(number: f64, decimals: u8, thousands: bool) -> String {
    NumberFormat {
        decimals,
        thousands,
        ..NumberFormat::default()
    }
    .shows(number)
}

/// The most decimals a number is written with.
const MOST_DECIMALS: i64 = 30;

pub(crate) fn fixed(args: &Args<'_>) -> Given {
    let decimals = args.whole_or(1, 2)?;
    if decimals > MOST_DECIMALS {
        return Err(Wrong);
    }
    let number = round(args.number(0)?, decimals, Round::Near);
    let shown = u8::try_from(decimals.max(0)).map_err(|_| Wrong)?;
    text(figures(number, shown, true))
}

/// A part of a format: letters as they are, or what stands for something.
#[derive(Clone, Debug, PartialEq)]
enum Piece {
    /// What goes as it is.
    Own(String),
    /// Any other letter, as many times as it says.
    Sign(char, usize),
}

/// The parts of `format`, what is between quotes or after `\` as it is.
fn pieces(format: &str) -> Result<Vec<Piece>, Wrong> {
    let mut pieces: Vec<Piece> = Vec::new();
    let mut rest = format.chars();
    while let Some(letter) = rest.next() {
        match letter {
            '"' => {
                let mut own = String::new();
                loop {
                    match rest.next().ok_or(Wrong)? {
                        '"' => break,
                        letter => own.push(letter),
                    }
                }
                pieces.push(Piece::Own(own));
            }
            '\\' => pieces.push(Piece::Own(rest.next().ok_or(Wrong)?.into())),
            _ => match pieces.last_mut() {
                Some(Piece::Sign(last, times)) if last.eq_ignore_ascii_case(&letter) => *times += 1,
                _ => pieces.push(Piece::Sign(letter, 1)),
            },
        }
    }
    Ok(pieces)
}

/// Whether `piece` stands for figures of a number.
fn is_figure(piece: &Piece) -> bool {
    matches!(piece, Piece::Sign('0' | '#' | '?', _))
}

pub(crate) fn formatted(args: &Args<'_>) -> Given {
    let (value, format) = (args.value(0)?, args.text(1)?);
    let Ok(number) = value.number() else {
        return text(args.context.says.written(&value)?);
    };
    let pieces = pieces(&format)?;
    let of_day = |piece: &Piece| match piece {
        Piece::Sign(sign, _) => {
            matches!(sign.to_ascii_lowercase(), 'd' | 'm' | 'y' | 'a' | 'h' | 's')
        }
        Piece::Own(_) => false,
    };
    let figures = pieces.iter().any(is_figure);
    if !figures && pieces.iter().any(of_day) {
        return text(as_day(&pieces, number)?);
    }
    text(as_number(&pieces, number)?)
}

/// `number`, a moment, as `pieces` say. The names of days and months are not
/// written: a drawing has no language.
fn as_day(pieces: &[Piece], number: f64) -> Result<String, Wrong> {
    let day = Day::of(number).ok_or(Wrong)?;
    let mut all = String::new();
    // Whether the last part of a day was an hour, whose minutes come next.
    let mut hour = false;
    for (at, piece) in pieces.iter().enumerate() {
        let (sign, times) = match piece {
            Piece::Own(own) => {
                all.push_str(own);
                continue;
            }
            Piece::Sign(sign, times) => (sign.to_ascii_lowercase(), *times),
        };
        let seconds = pieces[at + 1..].iter().find_map(|piece| match piece {
            Piece::Sign(sign, _) if sign.is_alphabetic() => Some(sign.eq_ignore_ascii_case(&'s')),
            _ => None,
        });
        let part = match sign {
            'y' | 'a' if times <= 2 => day.year % 100,
            'y' | 'a' if times <= 4 => day.year,
            'm' if times <= 2 && (hour || seconds == Some(true)) => day.minute,
            'm' => day.month,
            'd' => day.day,
            'h' => day.hour,
            's' => day.second,
            sign if sign.is_alphabetic() => return Err(Wrong),
            sign => {
                all.extend(std::iter::repeat_n(sign, times));
                continue;
            }
        };
        hour = sign == 'h';
        let year = matches!(sign, 'y' | 'a');
        if times > 2 && !year {
            return Err(Wrong);
        }
        let wide = if year { 2 } else { times };
        all.push_str(&format!("{part:0wide$}"));
    }
    Ok(all)
}

/// `number` as `pieces` say, which may be three formats with `;` between:
/// what is more than nothing, less than it, and nothing.
fn as_number(pieces: &[Piece], number: f64) -> Result<String, Wrong> {
    let formats: Vec<&[Piece]> = pieces
        .split(|piece| matches!(piece, Piece::Sign(';', 1)))
        .collect();
    let (format, number) = match formats.as_slice() {
        [_, below, ..] if number < 0.0 => (*below, -number),
        [_, _, none, ..] if number == 0.0 => (*none, number),
        [first, ..] => (*first, number),
        [] => return Ok(String::new()),
    };
    let percent = |piece: &Piece| match piece {
        Piece::Sign('%', times) => *times as i32,
        _ => 0,
    };
    let number = number * 100_f64.powi(format.iter().map(percent).sum());
    let Some(first) = format.iter().position(is_figure) else {
        // Nothing but what goes as it is.
        return Ok(format.iter().map(as_it_is).collect());
    };
    let of_number = |piece: &Piece| is_figure(piece) || matches!(piece, Piece::Sign('.' | ',', _));
    // A point alone after the figures ends a sentence, not them.
    let last = format.iter().rposition(is_figure).unwrap_or(first);
    let first = match first.checked_sub(1) {
        Some(before) if matches!(format[before], Piece::Sign('.', 1)) => before,
        _ => first,
    };
    if !format[first..=last].iter().all(of_number) {
        return Err(Wrong);
    }
    let (mut whole, mut least, mut most, mut thousands, mut point) = (0, 0, 0, false, false);
    for piece in &format[first..=last] {
        let Piece::Sign(sign, times) = piece else {
            continue;
        };
        match (sign, point) {
            ('.', false) if *times == 1 => point = true,
            (',', false) => thousands = true,
            ('0', false) => whole += times,
            ('0', true) => {
                most += times;
                least = most;
            }
            ('#' | '?', true) => most += times,
            ('#' | '?', false) => {}
            _ => return Err(Wrong),
        }
    }
    let decimals = u8::try_from(most).map_err(|_| Wrong)?;
    if i64::from(decimals) > MOST_DECIMALS || whole > MOST_TEXT {
        return Err(Wrong);
    }
    let rounded = round(number, i64::from(decimals), Round::Near).abs();
    let shown = figures(rounded, decimals, thousands);
    let (units, part) = shown.split_once('.').unwrap_or((&shown, ""));
    let units = if whole == 0 && units == "0" {
        ""
    } else {
        units
    };
    let missing = whole.saturating_sub(units.chars().filter(char::is_ascii_digit).count());
    let mut said = String::new();
    if number < 0.0 && rounded != 0.0 {
        said.push('-');
    }
    said.extend(format[..first].iter().map(as_it_is));
    said.extend(std::iter::repeat_n('0', missing));
    said.push_str(units);
    let kept = part.trim_end_matches('0').len().max(least);
    if point {
        said.push('.');
        said.push_str(&part[..kept]);
    }
    said.extend(format[last + 1..].iter().map(as_it_is));
    Ok(said)
}

fn as_it_is(piece: &Piece) -> String {
    match piece {
        Piece::Own(own) => own.clone(),
        Piece::Sign(sign, times) => sign.to_string().repeat(*times),
    }
}

fn as_date(number: f64) -> Given {
    // One out of the calendar is no date.
    Day::of(number).ok_or(Wrong)?;
    Ok(Value::Number(number, Look::Date))
}

pub(crate) fn date(args: &Args<'_>) -> Given {
    let day = date_of(args.whole(0)?, args.whole(1)?, args.whole(2)?);
    as_date(day.ok_or(Wrong)?)
}

pub(crate) fn of_day(args: &Args<'_>, part: impl Fn(&Day) -> i64) -> Given {
    let day = Day::of(args.number(0)?).ok_or(Wrong)?;
    Ok(Value::from(part(&day) as f64))
}

/// The same day some months later, or the last one of that month.
pub(crate) fn moved(args: &Args<'_>, to_end: bool) -> Given {
    let day = Day::of(args.number(0)?.floor()).ok_or(Wrong)?;
    let months = args.whole(1)?;
    if months.abs() > 200_000 {
        return Err(Wrong);
    }
    let months = day.year * 12 + day.month - 1 + months;
    let (year, month) = (months.div_euclid(12), months.rem_euclid(12) + 1);
    if year < 1_900 {
        return Err(Wrong);
    }
    let first = date_of(year, month, 1).ok_or(Wrong)?;
    // The first day of the next month may be past the last day there is.
    let next = date_of(year, month, 32).and_then(Day::of);
    let days = next.map_or(31, |next| 32 - next.day);
    let own = if to_end { days } else { day.day.min(days) };
    as_date(first + (own - 1) as f64)
}

/// The day of the week `day` is, from Monday, 0, to Sunday, 6.
fn from_monday(day: i64) -> i64 {
    (day + 5).rem_euclid(7)
}

pub(crate) fn weekday(args: &Args<'_>) -> Given {
    let day = from_monday(day_at(args, 0)?);
    let kind = args.whole_or(1, 1)?;
    Ok(Value::from(match kind {
        1 => (day + 1) % 7 + 1,
        2 => day + 1,
        3 => day,
        // From Monday, 11, to Sunday, 17.
        11..=17 => (day - (kind - 11)).rem_euclid(7) + 1,
        _ => return Err(Wrong),
    } as f64))
}

fn day_at(args: &Args<'_>, at: usize) -> Result<i64, Wrong> {
    let number = args.number(at)?;
    Day::of(number).ok_or(Wrong)?;
    Ok(number.floor() as i64)
}

fn is_work(day: i64) -> bool {
    from_monday(day) < 5
}

/// The days of work, Monday to Friday, given at `at` as holidays.
fn holidays(args: &Args<'_>, at: usize) -> Result<Vec<i64>, Wrong> {
    if !args.has(at) {
        return Ok(Vec::new());
    }
    let mut days = Vec::new();
    for value in args.grid(at)?.values() {
        if value != Value::Nothing {
            days.push(value.number()?.floor() as i64);
        }
    }
    days.retain(|day| is_work(*day));
    days.sort_unstable();
    days.dedup();
    Ok(days)
}

pub(crate) fn working_days(args: &Args<'_>) -> Given {
    let (from, to) = (day_at(args, 0)?, day_at(args, 1)?);
    let (first, last) = (from.min(to), from.max(to));
    // Those of whole weeks, and of what is left of the last one.
    let until = |day: i64| {
        let days = day + 5;
        days.div_euclid(7) * 5 + days.rem_euclid(7).min(5)
    };
    let off = holidays(args, 2)?;
    let off = off.iter().filter(|day| (first..=last).contains(*day));
    let days = until(last + 1) - until(first) - off.count() as i64;
    Ok(Value::from(if from > to { -days } else { days } as f64))
}

pub(crate) fn working_day(args: &Args<'_>) -> Given {
    let (mut day, days) = (day_at(args, 0)?, args.whole(1)?);
    let off = holidays(args, 2)?;
    let mut left = days.abs();
    while left > 0 {
        day += days.signum();
        // Never far: the calendar ends.
        Day::of(day as f64).ok_or(Wrong)?;
        if is_work(day) && off.binary_search(&day).is_err() {
            left -= 1;
        }
    }
    as_date(day as f64)
}
