//! Lengths and angles written and read in the drawing's units (milestone
//! 04.2, ADR 0053 D3 and D5), as AutoCAD writes and reads them.
//!
//! A length is written in its LUNITS type with LUPREC (or with the most
//! each type holds, for inquiries); an angle in its AUNITS type with
//! AUPREC. A direction is measured from ANGBASE in the sense of ANGDIR; a
//! bearing is absolute; an angle's size (a sweep, a rotation) is written
//! as it is. Engineering and architectural lengths take a unit as an inch.
//! Zero feet and zero inches are written (`0'-3 1/2"`, `1'-0"`): leaving
//! them out is a dimension's choice (DIMZIN, milestone 04.3).
//!
//! Text is read back as AutoCAD reads it: decimal and scientific always;
//! feet and inches and fractions with architectural or engineering units,
//! fractions with fractional ones too; every angle type whatever AUNITS
//! is, a bare number in AUNITS' own unit. Spaces around a value are left
//! out, inside it they make it no value; a decimal point (ADR 0039).

use std::f64::consts::{PI, TAU};

use crate::units::{AngleType, LengthType, MOST_PRECISION, Units};

/// Significant digits of what an inquiry writes (the maintainer's rule of
/// 2026-12-04, ADR 0053 D4).
pub const FULL_DIGITS: usize = 10;

/// What an angle is: a direction, measured from ANGBASE in the sense of
/// ANGDIR, or a size (a sweep, a rotation), written as it is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AngleKind {
    /// A direction: where a line points.
    Direction,
    /// A size: how far something turns.
    Size,
}

/// How much is written: the drawing's precision, or the most each type
/// holds (inquiries, ADR 0053 D4).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Precision {
    /// LUPREC or AUPREC.
    Drawing,
    /// Ten significant digits; feet and inches to 1/256".
    Full,
}

impl Units {
    /// `value`, a length in model units, written as the drawing writes
    /// lengths.
    pub fn length_text(&self, value: f64, precision: Precision) -> String {
        if !value.is_finite() {
            return value.to_string();
        }
        let full = precision == Precision::Full;
        let digits = usize::from(self.length_precision);
        let input = self.unit_mode == 1;
        match self.length {
            LengthType::Scientific if full => scientific_significant(value, FULL_DIGITS),
            LengthType::Scientific => scientific(value, digits),
            LengthType::Decimal if full => significant(value, FULL_DIGITS),
            LengthType::Decimal => fixed(value, digits),
            LengthType::Engineering => engineering(value, (!full).then_some(digits), input),
            LengthType::Architectural => architectural(
                value,
                if full {
                    MOST_PRECISION
                } else {
                    self.length_precision
                },
                input,
            ),
            LengthType::Fractional => fractional(
                value,
                if full {
                    MOST_PRECISION
                } else {
                    self.length_precision
                },
                input,
            ),
        }
    }

    /// `radians` written as the drawing writes angles: a direction from
    /// ANGBASE in the sense of ANGDIR, a bearing as it points, a size as
    /// it is.
    pub fn angle_text(&self, radians: f64, kind: AngleKind, precision: Precision) -> String {
        if !radians.is_finite() {
            return radians.to_string();
        }
        let full = precision == Precision::Full;
        let digits = if full {
            MOST_PRECISION
        } else {
            self.angle_precision
        };
        let input = self.unit_mode == 1;
        if self.angle == AngleType::Surveyor && kind == AngleKind::Direction {
            return bearing(radians, digits, input);
        }
        let shown = match kind {
            AngleKind::Direction => {
                let from_base = radians - self.angle_base;
                let turned = if self.clockwise {
                    -from_base
                } else {
                    from_base
                };
                turned.rem_euclid(TAU)
            }
            AngleKind::Size => radians,
        };
        let turn = kind == AngleKind::Direction;
        match self.angle {
            AngleType::DecimalDegrees => in_unit(shown.to_degrees(), 360.0, turn, full, digits, ""),
            AngleType::Grads => in_unit(shown * 200.0 / PI, 400.0, turn, full, digits, "g"),
            AngleType::Radians => in_unit(shown, TAU, turn, full, digits, "r"),
            AngleType::DegMinSec | AngleType::Surveyor => {
                deg_min_sec(shown.to_degrees(), digits, turn)
            }
        }
    }

    /// The length `text` says, in model units; `None` when it is not one
    /// this drawing's units read.
    pub fn parse_length(&self, text: &str) -> Option<f64> {
        let text = text.trim();
        if let Some(value) = number(text) {
            return Some(value);
        }
        let feet_inches = matches!(
            self.length,
            LengthType::Architectural | LengthType::Engineering
        );
        let fractions = feet_inches || self.length == LengthType::Fractional;
        if feet_inches && let Some(value) = parse_feet_inches(text) {
            return Some(value);
        }
        if fractions {
            return signed(text, mixed_fraction);
        }
        None
    }

    /// The angle `text` says, in radians as the core keeps them (from
    /// East, counterclockwise); `None` when it is not one. A direction is
    /// read from ANGBASE in the sense of ANGDIR, a bearing as it points; a
    /// size as it is.
    pub fn parse_angle(&self, text: &str, kind: AngleKind) -> Option<f64> {
        let text = text.trim();
        // A bearing names a direction as it points, whatever ANGBASE is.
        if let Some(direction) = parse_bearing(text) {
            return Some(direction);
        }
        let lower = text.to_ascii_lowercase();
        let radians = if let Some(grads) = lower.strip_suffix('g') {
            number(grads)? * PI / 200.0
        } else if let Some(value) = lower.strip_suffix('r') {
            number(value)?
        } else if lower.contains('d') || lower.contains('\'') || lower.contains('"') {
            signed(&lower, dms)?.to_radians()
        } else {
            let value = number(&lower)?;
            match self.angle {
                AngleType::Grads => value * PI / 200.0,
                AngleType::Radians => value,
                _ => value.to_radians(),
            }
        };
        Some(match kind {
            AngleKind::Direction => {
                let turned = if self.clockwise { -radians } else { radians };
                self.angle_base + turned
            }
            AngleKind::Size => radians,
        })
    }
}

// Writing.

/// `value` with `digits` decimals, without a minus sign on a zero. A tie
/// rounds away from zero, as AutoCAD writes it (18.25 to one decimal is
/// 18.3), where Rust's formatting would round it to even.
fn fixed(value: f64, digits: usize) -> String {
    let scale = 10f64.powi(i32::try_from(digits).unwrap_or(i32::MAX));
    let scaled = value * scale;
    let text = if scaled.is_finite() && scaled.abs() < 1e15 {
        let rounded = scaled.round() / scale;
        format!("{rounded:.digits$}")
    } else {
        format!("{value:.digits$}")
    };
    unsigned_zero(text)
}

/// A text that only says zero, without its minus sign.
fn unsigned_zero(text: String) -> String {
    match text.strip_prefix('-') {
        Some(rest) if rest.chars().all(|c| matches!(c, '0' | '.')) => rest.to_owned(),
        _ => text,
    }
}

/// `value` as AutoCAD's scientific units write it: `1.5500E+01`.
fn scientific(value: f64, digits: usize) -> String {
    let text = format!("{value:.digits$e}");
    exponent(&text)
}

/// Rust's `1.55e1` as AutoCAD's `1.55E+01`.
fn exponent(text: &str) -> String {
    let (mantissa, power) = text.split_once('e').unwrap_or((text, "0"));
    let power: i32 = power.parse().unwrap_or(0);
    let sign = if power < 0 { '-' } else { '+' };
    unsigned_zero(format!("{mantissa}E{sign}{:02}", power.abs()))
}

/// `value` with `digits` significant digits, trailing zeros left out:
/// `33.5`, `2.828427125`; written scientific when very large or small, as
/// the interface has written numbers so far.
fn significant(value: f64, digits: usize) -> String {
    if value == 0.0 {
        return "0".to_owned();
    }
    let rounded = format!("{value:.*e}", digits - 1);
    let (_, power) = rounded.split_once('e').unwrap_or(("", "0"));
    let power: i32 = power.parse().unwrap_or(0);
    let most = i32::try_from(digits).unwrap_or(10);
    if !(-5..most).contains(&power) {
        return scientific_significant(value, digits);
    }
    let decimals = usize::try_from(most - 1 - power).unwrap_or(0);
    trimmed(&format!("{value:.decimals$}"))
}

/// Scientific with `digits` significant digits, trailing zeros left out.
fn scientific_significant(value: f64, digits: usize) -> String {
    let text = format!("{value:.*e}", digits - 1);
    let (mantissa, power) = text.split_once('e').unwrap_or((&text, "0"));
    exponent(&format!("{}e{power}", trimmed(mantissa)))
}

/// A decimal text without trailing zeros, nor a point left alone.
fn trimmed(text: &str) -> String {
    if !text.contains('.') {
        return unsigned_zero(text.to_owned());
    }
    let text = text.trim_end_matches('0').trim_end_matches('.');
    unsigned_zero(text.to_owned())
}

/// Feet and decimal inches, `1'-3.5000"`; with `None`, inches to ten
/// significant digits.
fn engineering(value: f64, digits: Option<usize>, input: bool) -> String {
    let sign = if value < 0.0 { "-" } else { "" };
    let inches = value.abs();
    let (feet, rest) = match digits {
        Some(digits) => {
            let scale = 10f64.powi(i32::try_from(digits).unwrap_or(0));
            let steps = (inches * scale).round();
            let per_foot = 12.0 * scale;
            let feet = (steps / per_foot).floor();
            let rest = (steps - feet * per_foot) / scale;
            (feet, format!("{rest:.digits$}"))
        }
        None => {
            let feet = (inches / 12.0).floor();
            let rest = inches - feet * 12.0;
            let text = significant(rest, FULL_DIGITS);
            // Ten digits may round the inches up to a whole foot.
            if text.parse::<f64>().is_ok_and(|r| r >= 12.0) {
                (feet + 1.0, "0".to_owned())
            } else {
                (feet, text)
            }
        }
    };
    let sign = if feet == 0.0 && rest.chars().all(|c| matches!(c, '0' | '.')) {
        ""
    } else {
        sign
    };
    let dash = if input { "" } else { "-" };
    format!("{sign}{feet:.0}'{dash}{rest}\"")
}

/// `value` rounded to 1/2ⁿ: whole and the fraction's numerator and
/// denominator, reduced.
fn to_fraction(value: f64, power: u8) -> (f64, u32, u32) {
    let denominator = 1u32 << power;
    let steps = (value * f64::from(denominator)).round();
    let whole = (steps / f64::from(denominator)).floor();
    // Below 2⁸: the remainder fits.
    let mut numerator = (steps - whole * f64::from(denominator)) as u32;
    let mut denominator = denominator;
    while numerator != 0 && numerator.is_multiple_of(2) {
        numerator /= 2;
        denominator /= 2;
    }
    (whole, numerator, denominator)
}

/// A whole and a fraction: `15 1/2` (report) or `15-1/2` (input); a
/// fraction alone without its zero, `1/2`, unless `keep_zero`.
fn whole_and_fraction(
    whole: f64,
    numerator: u32,
    denominator: u32,
    input: bool,
    keep_zero: bool,
) -> String {
    if numerator == 0 {
        return format!("{whole:.0}");
    }
    let joint = if input { '-' } else { ' ' };
    if whole == 0.0 && !keep_zero {
        format!("{numerator}/{denominator}")
    } else {
        format!("{whole:.0}{joint}{numerator}/{denominator}")
    }
}

/// Feet and fractional inches, `1'-3 1/2"` (report) or `1'3-1/2"` (input).
fn architectural(value: f64, power: u8, input: bool) -> String {
    let (inches, numerator, denominator) = to_fraction(value.abs(), power);
    let feet = (inches / 12.0).floor();
    let inches = inches - feet * 12.0;
    let sign = if value < 0.0 && (feet, inches, numerator) != (0.0, 0.0, 0) {
        "-"
    } else {
        ""
    };
    let dash = if input { "" } else { "-" };
    let rest = whole_and_fraction(inches, numerator, denominator, input, true);
    format!("{sign}{feet:.0}'{dash}{rest}\"")
}

/// A fraction, `15 1/2` (report) or `15-1/2` (input).
fn fractional(value: f64, power: u8, input: bool) -> String {
    let (whole, numerator, denominator) = to_fraction(value.abs(), power);
    let sign = if value < 0.0 && (whole, numerator) != (0.0, 0) {
        "-"
    } else {
        ""
    };
    let text = whole_and_fraction(whole, numerator, denominator, input, false);
    format!("{sign}{text}")
}

/// An angle in a unit with `digits` decimals and a suffix; a direction
/// (`turn`) that rounds to a whole turn is written as zero.
fn in_unit(
    value: f64,
    whole_turn: f64,
    turn: bool,
    full: bool,
    digits: u8,
    suffix: &str,
) -> String {
    let text = if full {
        significant(value, FULL_DIGITS)
    } else {
        fixed(value, usize::from(digits))
    };
    let text = if turn && text.parse::<f64>().is_ok_and(|v| v >= whole_turn) {
        if full {
            "0".to_owned()
        } else {
            fixed(0.0, usize::from(digits))
        }
    } else {
        text
    };
    format!("{text}{suffix}")
}

/// The steps a DMS precision rounds to, in degrees' parts: 1 (degrees),
/// 60 (minutes) or 3600 × 10ᵏ (seconds with k decimals), and those
/// decimals.
fn dms_steps(digits: u8) -> (f64, usize) {
    match digits {
        0 => (1.0, 0),
        1 | 2 => (60.0, 0),
        3 | 4 => (3600.0, 0),
        _ => {
            let decimals = usize::from(digits - 4);
            (3600.0 * 10f64.powi(i32::from(digits - 4)), decimals)
        }
    }
}

/// Degrees, minutes and seconds as AUPREC asks: `45d`, `45d30'`,
/// `45d30'15"`, `45d30'15.25"`.
fn deg_min_sec(degrees: f64, digits: u8, turn: bool) -> String {
    let (per_degree, decimals) = dms_steps(digits);
    let mut steps = (degrees.abs() * per_degree).round();
    if turn && steps >= 360.0 * per_degree {
        steps -= 360.0 * per_degree;
    }
    let sign = if degrees < 0.0 && steps != 0.0 {
        "-"
    } else {
        ""
    };
    format!(
        "{sign}{}",
        dms_of_steps(steps, per_degree, digits, decimals)
    )
}

fn dms_of_steps(steps: f64, per_degree: f64, digits: u8, decimals: usize) -> String {
    let whole = (steps / per_degree).floor();
    let rest = steps - whole * per_degree;
    match digits {
        0 => format!("{whole:.0}d"),
        1 | 2 => format!("{whole:.0}d{rest:.0}'"),
        _ => {
            let per_minute = per_degree / 60.0;
            let minutes = (rest / per_minute).floor();
            let seconds = (rest - minutes * per_minute) / (per_minute / 60.0);
            format!("{whole:.0}d{minutes:.0}'{seconds:.decimals$}\"")
        }
    }
}

/// A direction as a surveyor's bearing: `N 45d0'0" E`, `N45d0'0"E` in
/// input format; due north, south, east or west the letter alone.
fn bearing(radians: f64, digits: u8, input: bool) -> String {
    let (per_degree, decimals) = dms_steps(digits);
    let quarter = 90.0 * per_degree;
    // Clockwise from North, in steps, rounded first so a bearing never
    // rounds to 90°.
    let azimuth = (90.0 - radians.to_degrees()).rem_euclid(360.0);
    let steps = (azimuth * per_degree).round() % (4.0 * quarter);
    let exact = [(0.0, "N"), (1.0, "E"), (2.0, "S"), (3.0, "W")];
    for (q, letter) in exact {
        if steps == q * quarter {
            return letter.to_owned();
        }
    }
    let (from, off, to) = if steps < quarter {
        ("N", steps, "E")
    } else if steps < 2.0 * quarter {
        ("S", 2.0 * quarter - steps, "E")
    } else if steps < 3.0 * quarter {
        ("S", steps - 2.0 * quarter, "W")
    } else {
        ("N", 4.0 * quarter - steps, "W")
    };
    let angle = dms_of_steps(off, per_degree, digits, decimals);
    if input {
        format!("{from}{angle}{to}")
    } else {
        format!("{from} {angle} {to}")
    }
}

// Reading.

/// A decimal or scientific number, finite: `15.5`, `-2`, `.5`, `1.5E+01`.
fn number(text: &str) -> Option<f64> {
    // Finite leaves out `inf`, `nan` and what overflows.
    text.parse::<f64>().ok().filter(|v| v.is_finite())
}

/// `read` applied to `text` without its sign, the sign then given back.
fn signed(text: &str, read: impl Fn(&str) -> Option<f64>) -> Option<f64> {
    match text.strip_prefix('-') {
        Some(rest) => read(rest).map(|v| -v),
        None => read(text.strip_prefix('+').unwrap_or(text)),
    }
}

/// `N/D` with N and D whole, D not zero.
fn fraction(text: &str) -> Option<f64> {
    let (numerator, denominator) = text.split_once('/')?;
    let whole = |t: &str| {
        (!t.is_empty() && t.chars().all(|c| c.is_ascii_digit()))
            .then(|| t.parse::<f64>().ok())
            .flatten()
    };
    let (numerator, denominator) = (whole(numerator)?, whole(denominator)?);
    (denominator != 0.0).then(|| numerator / denominator)
}

/// An unsigned number, `W-N/D` or `N/D`.
fn mixed_fraction(text: &str) -> Option<f64> {
    if let Some((whole, rest)) = text.split_once('-') {
        if rest.contains('/') {
            let whole = number(whole)?;
            return Some(whole + fraction(rest)?);
        }
        return None;
    }
    if text.contains('/') {
        return fraction(text);
    }
    number(text).filter(|v| *v >= 0.0)
}

/// Feet and inches as AutoCAD reads them, in inches: `3'`, `3'4"`,
/// `3'-4"`, `3'4-1/2"`, `3'4.5"`, `40"`, `4-1/2"`, `1/2"`.
pub(crate) fn parse_feet_inches(text: &str) -> Option<f64> {
    signed(text, |text| {
        if let Some((feet, inches)) = text.split_once('\'') {
            let feet = number(feet).filter(|v| *v >= 0.0)?;
            let inches = inches.strip_prefix('-').unwrap_or(inches);
            let inches = inches.strip_suffix('"').unwrap_or(inches);
            let inches = if inches.is_empty() {
                0.0
            } else {
                mixed_fraction(inches)?
            };
            Some(feet * 12.0 + inches)
        } else {
            mixed_fraction(text.strip_suffix('"').unwrap_or(text))
        }
    })
}

/// Degrees, minutes and seconds, unsigned, in degrees: `45d30'15"`,
/// `45d`, `45.5d`, `30'`, `45d30'15.5"`.
fn dms(text: &str) -> Option<f64> {
    let (degrees, rest) = match text.split_once('d') {
        Some((d, rest)) => (if d.is_empty() { 0.0 } else { number(d)? }, rest),
        None => (0.0, text),
    };
    let (minutes, rest) = match rest.split_once('\'') {
        Some((m, rest)) => (number(m)?, rest),
        None => (0.0, rest),
    };
    let seconds = match rest.strip_suffix('"') {
        Some(s) => number(s)?,
        None if rest.is_empty() => 0.0,
        None => return None,
    };
    if [degrees, minutes, seconds].iter().any(|v| *v < 0.0) {
        return None;
    }
    Some(degrees + minutes / 60.0 + seconds / 3600.0)
}

/// A surveyor's bearing, as the core keeps a direction: `N45d30'E`,
/// `S12dW`, `N45E`, or `N`, `S`, `E`, `W` alone.
fn parse_bearing(text: &str) -> Option<f64> {
    if !text.is_ascii() {
        return None;
    }
    let upper = text.to_ascii_uppercase();
    let alone = match upper.as_str() {
        "N" => Some(90.0),
        "E" => Some(0.0),
        "S" => Some(270.0),
        "W" => Some(180.0),
        _ => None,
    };
    if let Some(degrees) = alone {
        return Some(f64::to_radians(degrees));
    }
    let from = upper.chars().next()?;
    let to = upper.chars().last()?;
    if !matches!(from, 'N' | 'S') || !matches!(to, 'E' | 'W') || upper.len() < 3 {
        return None;
    }
    let inner = &text[1..text.len() - 1].to_ascii_lowercase();
    let off = if inner.contains(['d', '\'', '"']) {
        dms(inner)?
    } else {
        number(inner)?
    };
    if !(0.0..=90.0).contains(&off) {
        return None;
    }
    // Clockwise from North, then counterclockwise from East.
    let azimuth = match (from, to) {
        ('N', 'E') => off,
        ('S', 'E') => 180.0 - off,
        ('S', 'W') => 180.0 + off,
        _ => 360.0 - off,
    };
    Some((90.0 - azimuth).rem_euclid(360.0).to_radians())
}

#[cfg(test)]
#[path = "units_text_tests.rs"]
mod tests;
