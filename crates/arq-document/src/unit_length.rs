//! How long a unit of the drawing is: one answer for all that measures the
//! paper or a real thing, so that scales, new sheets, hatches and patterns
//! never disagree (ADR 0073 D10).

use crate::document::Document;

/// US survey units are defined by so many to a number of metres.
const SURVEY: f64 = 1.0 / 3937.0;

impl Document {
    /// How many millimetres a unit of the drawing is, when it is known: what
    /// the user said when asked (`set_scale_unit`), or else what INSUNITS
    /// says; `None` when neither does.
    pub fn model_unit(&self) -> Option<f64> {
        unit_millimetres(self.model_unit_code())
    }

    /// The same for what cannot wait to be told: when nobody says it, 1 in a
    /// metric drawing (MEASUREMENT) and 25.4 in another.
    pub fn millimetres_per_unit(&self) -> f64 {
        let usual = if self.is_metric() { 1.0 } else { 25.4 };
        self.model_unit().unwrap_or(usual)
    }

    /// Whether its scales are said, and its new sheets measured, in inches.
    pub(crate) fn imperial(&self) -> bool {
        match self.model_unit_code() {
            0 => !self.is_metric(),
            code => is_imperial(code),
        }
    }

    /// What a unit is, as INSUNITS numbers it: what the user said, or else
    /// INSUNITS; 0 when nobody says it.
    pub fn model_unit_code(&self) -> i16 {
        self.scale_unit().unwrap_or(self.units().insertion_units)
    }
}

/// Whether INSUNITS' `code` is a unit of feet and inches: inches, feet,
/// miles, microinches, mils, yards and the US survey ones.
pub(crate) fn is_imperial(code: i16) -> bool {
    matches!(code, 1 | 2 | 3 | 8 | 9 | 10 | 21..=24)
}

/// How many millimetres the unit INSUNITS numbers `code` is; `None` for 0,
/// no unit, and for a number it does not have.
pub fn unit_millimetres(code: i16) -> Option<f64> {
    metres_of(code).map(|metres| metres * 1000.0)
}

/// A usual scale as a drawing in the unit `code` has it (ADR 0073 D2): how
/// it is said, and how many units of the paper, in millimetres or inches,
/// are how many of the drawing. `None` as [`unit_millimetres`].
pub fn sample_scale(code: i16) -> Option<(&'static str, f64, f64)> {
    let unit = unit_millimetres(code)?;
    Some(if is_imperial(code) {
        ("1/4\" = 1'-0\"", 0.25, 304.8 / unit)
    } else {
        ("1:100", unit, 100.0)
    })
}

/// How many units of the paper, millimetres or inches, a unit of so many
/// millimetres is.
pub(crate) fn paper_of(millimetres: f64, imperial: bool) -> f64 {
    millimetres / if imperial { 25.4 } else { 1.0 }
}

/// How many metres the unit INSUNITS numbers `code` is; `None` for 0, no
/// unit, and for a number it does not have.
fn metres_of(code: i16) -> Option<f64> {
    Some(match code {
        1 => 0.0254,
        2 => 0.3048,
        3 => 1609.344,
        4 => 0.001,
        5 => 0.01,
        6 => 1.0,
        7 => 1000.0,
        8 => 2.54e-8,
        9 => 2.54e-5,
        10 => 0.9144,
        11 => 1e-10,
        12 => 1e-9,
        13 => 1e-6,
        14 => 0.1,
        15 => 10.0,
        16 => 100.0,
        17 => 1e9,
        18 => 1.495_978_707e11,
        19 => 9.460_730_472_580_8e15,
        20 => 3.085_677_581_491_367e16,
        21 => 1200.0 * SURVEY,
        22 => 100.0 * SURVEY,
        23 => 3600.0 * SURVEY,
        24 => 5280.0 * 1200.0 * SURVEY,
        _ => return None,
    })
}

#[cfg(test)]
#[path = "unit_length_tests.rs"]
mod tests;
