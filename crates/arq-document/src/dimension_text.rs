//! A dimension's measurement written as its style says (ADR 0059 D3):
//! in DIMLUNIT's units with DIMDEC's precision, rounded to DIMRND, its
//! zeros left out as DIMZIN says, DIMDSEP as the decimal separator and
//! DIMPOST round it. The units are written by the drawing's own
//! formatter (ADR 0053), so a dimension and an inquiry write a length
//! alike.

use crate::dimension_style::DimensionStyle;
use crate::units::{AngleType, LengthType, Units};
use crate::units_text::{AngleKind, Precision};

/// What a dimension shows: its user text, with `<>` standing for the
/// measurement, or the measurement alone; `None` when the user text is a
/// single space, AutoCAD's way of showing no text.
pub(crate) fn dimension_text(
    user: Option<&str>,
    measurement: f64,
    s: &DimensionStyle,
) -> Option<String> {
    let measured = || measurement_text(measurement, s);
    match user {
        None | Some("") => Some(measured()),
        Some(" ") => None,
        Some(text) if text.contains("<>") => Some(text.replace("<>", &measured())),
        Some(text) => Some(text.to_owned()),
    }
}

/// What an angular dimension shows (`dimension_text` for an angle):
/// `radians` written in DIMAUNIT's units with DIMADEC's decimals (DIMDEC's
/// for −1), DIMAZIN's zeros left out, AutoCAD's degree sign and DIMDSEP.
pub(crate) fn angle_text(user: Option<&str>, radians: f64, s: &DimensionStyle) -> Option<String> {
    let measured = || angle_measurement_text(radians, s);
    match user {
        None | Some("") => Some(measured()),
        Some(" ") => None,
        Some(text) if text.contains("<>") => Some(text.replace("<>", &measured())),
        Some(text) => Some(text.to_owned()),
    }
}

/// `radians`, an angle measured, written as the style says.
pub(crate) fn angle_measurement_text(radians: f64, s: &DimensionStyle) -> String {
    let angle = match s.angle_format {
        1 => AngleType::DegMinSec,
        2 => AngleType::Grads,
        3 => AngleType::Radians,
        _ => AngleType::DecimalDegrees,
    };
    let decimals = if s.angle_decimals < 0 {
        s.decimals
    } else {
        s.angle_decimals
    };
    let digits = u8::try_from(decimals.clamp(0, 8)).unwrap_or(0);
    // Twelve significant digits of the angle in its unit first, as for a
    // length: AutoCAD's 141.5000000000001° from its points is 141.4999…
    // from ours, and shows 142°.
    let (value, suffix) = match angle {
        AngleType::Grads => (radians * 200.0 / std::f64::consts::PI, "g"),
        AngleType::Radians => (radians, "r"),
        _ => (radians.to_degrees(), "\u{b0}"),
    };
    let value = significant(value, 12);
    if angle == AngleType::DegMinSec {
        let units = Units {
            angle,
            angle_precision: digits,
            ..Units::default()
        };
        let text = units.angle_text(value.to_radians(), AngleKind::Size, Precision::Drawing);
        return text.replace('d', "\u{b0}");
    }
    let units = Units {
        length: LengthType::Decimal,
        length_precision: digits,
        unit_mode: 0,
        ..Units::default()
    };
    let number = units.length_text(value, Precision::Drawing);
    // DIMAZIN 1 and 2 are DIMZIN's 4 and 8.
    let zeros = (s.angle_zeros & 1) * 4 + (s.angle_zeros & 2) * 4;
    let number = decimal_zeros(&number, zeros).replace('.', &s.separator.to_string());
    format!("{number}{suffix}")
}

/// `value`, a measured length already multiplied by DIMLFAC, written as
/// the style says.
pub(crate) fn measurement_text(value: f64, s: &DimensionStyle) -> String {
    // Twelve significant digits first: a measurement worked out from its
    // points carries their rounding (18.249999999999972 for AutoCAD's
    // 18.25), and a tie rounds up as AutoCAD shows it (R18.3).
    let mut value = significant(value, 12);
    if s.rounding.is_finite() && s.rounding > 0.0 {
        value = (value / s.rounding).round() * s.rounding;
    }
    let length = match s.unit_format {
        // 6 is Windows Desktop, decimal as the system writes it.
        2 | 6 => LengthType::Decimal,
        code => LengthType::of_code(code),
    };
    let units = Units {
        length,
        length_precision: u8::try_from(s.decimals.clamp(0, 8)).unwrap_or(4),
        unit_mode: 0,
        ..Units::default()
    };
    let text = units.length_text(value, Precision::Drawing);
    let text = match length {
        LengthType::Architectural | LengthType::Engineering => feet_inch_zeros(&text, s.zeros),
        LengthType::Decimal | LengthType::Scientific => {
            decimal_zeros(&text, s.zeros).replace('.', &s.separator.to_string())
        }
        LengthType::Fractional => text,
    };
    with_postfix(&text, &s.postfix)
}

/// DIMZIN's bits 4 and 8 on a decimal number: no leading zero before the
/// point, no trailing zeros after it.
fn decimal_zeros(text: &str, zeros: i16) -> String {
    let mut text = text.to_owned();
    // The exponent of a scientific number keeps its zeros.
    let (number, exponent) = match text.find('E') {
        Some(i) => (text[..i].to_owned(), text[i..].to_owned()),
        None => (text.clone(), String::new()),
    };
    let mut number = number;
    if zeros & 8 != 0 && number.contains('.') {
        number = number
            .trim_end_matches('0')
            .trim_end_matches('.')
            .to_owned();
    }
    if zeros & 4 != 0 {
        if let Some(rest) = number.strip_prefix("0.") {
            number = format!(".{rest}");
        } else if let Some(rest) = number.strip_prefix("-0.") {
            number = format!("-.{rest}");
        }
    }
    if number.is_empty() || number == "-" {
        number = "0".to_owned();
    }
    text = number + &exponent;
    text
}

/// DIMZIN's first two bits on feet and inches: 0 leaves out zero feet and
/// zero inches, 1 keeps both, 2 keeps zero feet, 3 keeps zero inches.
fn feet_inch_zeros(text: &str, zeros: i16) -> String {
    let mode = zeros & 3;
    let mut text = text.to_owned();
    let drop_feet = mode == 0 || mode == 3;
    let drop_inches = mode == 0 || mode == 2;
    if drop_inches && let Some(feet) = text.strip_suffix("-0\"") {
        text = feet.to_owned();
    }
    if drop_feet {
        for prefix in ["0'-", "-0'-"] {
            if let Some(rest) = text.strip_prefix(prefix) {
                let sign = if prefix.starts_with('-') { "-" } else { "" };
                text = format!("{sign}{rest}");
            }
        }
    }
    text
}

/// `value` kept to `digits` significant digits.
fn significant(value: f64, digits: i32) -> f64 {
    if value == 0.0 || !value.is_finite() {
        return value;
    }
    let scale = 10f64.powi(digits - 1 - value.abs().log10().floor() as i32);
    let snapped = (value * scale).round() / scale;
    if snapped.is_finite() { snapped } else { value }
}

/// DIMPOST: `<>` stands for the measurement; without it, a suffix.
fn with_postfix(text: &str, postfix: &str) -> String {
    if postfix.is_empty() {
        text.to_owned()
    } else if postfix.contains("<>") {
        postfix.replace("<>", text)
    } else {
        format!("{text}{postfix}")
    }
}

#[cfg(test)]
#[path = "dimension_text_tests.rs"]
mod tests;
