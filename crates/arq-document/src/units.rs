//! The drawing's units (milestone 04.2, ADR 0053 D1, D2), as AutoCAD
//! keeps them: LUNITS, LUPREC, AUNITS, AUPREC, ANGBASE, ANGDIR, INSUNITS
//! and UNITMODE in the header, LIGHTINGUNITS in the drawing's variable
//! dictionary, so they open here as AutoCAD or ProgeCAD left them and the
//! other way round.
//!
//! Setting them is an edit, as AutoCAD's UNITS: one undo step, and the
//! drawing modified. A value AutoCAD does not offer, as a file may hold,
//! is read as the nearest one it does, and kept as it is until UNITS sets
//! that very variable.

use std::f64::consts::TAU;

use arq_geometry::GeometryError;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The most decimals, or the finest fraction (1/2⁸), a precision takes.
pub const MOST_PRECISION: u8 = 8;
/// The last INSUNITS code AutoCAD knows: 24, US survey miles.
pub const LAST_INSERTION_UNITS: i16 = 24;
/// The drawing variable holding the lighting units.
const LIGHTING: &str = "LIGHTINGUNITS";

/// How lengths are written (LUNITS).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum LengthType {
    /// `1.5500E+01`.
    Scientific,
    /// `15.5000`.
    #[default]
    Decimal,
    /// Feet and decimal inches, `1'-3.5000"`; a unit is an inch.
    Engineering,
    /// Feet and fractional inches, `1'-3 1/2"`; a unit is an inch.
    Architectural,
    /// `15 1/2`.
    Fractional,
}

impl LengthType {
    /// AutoCAD's LUNITS code, 1 to 5.
    pub fn code(self) -> i16 {
        match self {
            Self::Scientific => 1,
            Self::Decimal => 2,
            Self::Engineering => 3,
            Self::Architectural => 4,
            Self::Fractional => 5,
        }
    }

    /// The type of a LUNITS code; a code out of 1 to 5 is the nearest.
    pub fn of_code(code: i16) -> Self {
        match code {
            i16::MIN..=1 => Self::Scientific,
            2 => Self::Decimal,
            3 => Self::Engineering,
            4 => Self::Architectural,
            _ => Self::Fractional,
        }
    }
}

/// How angles are written (AUNITS).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum AngleType {
    /// `45.0000`.
    #[default]
    DecimalDegrees,
    /// `45d0'0"`.
    DegMinSec,
    /// `50.0000g`.
    Grads,
    /// `0.7854r`.
    Radians,
    /// Surveyor's bearings, `N 45d0'0" E`.
    Surveyor,
}

impl AngleType {
    /// AutoCAD's AUNITS code, 0 to 4.
    pub fn code(self) -> i16 {
        match self {
            Self::DecimalDegrees => 0,
            Self::DegMinSec => 1,
            Self::Grads => 2,
            Self::Radians => 3,
            Self::Surveyor => 4,
        }
    }

    /// The type of an AUNITS code; a code out of 0 to 4 is the nearest.
    pub fn of_code(code: i16) -> Self {
        match code {
            i16::MIN..=0 => Self::DecimalDegrees,
            1 => Self::DegMinSec,
            2 => Self::Grads,
            3 => Self::Radians,
            _ => Self::Surveyor,
        }
    }
}

/// The units photometric lights' intensity is given in (LIGHTINGUNITS).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum LightingUnits {
    /// Foot-candles (1).
    American,
    /// Lux (2), AutoCAD's default.
    #[default]
    International,
}

impl LightingUnits {
    /// AutoCAD's LIGHTINGUNITS code: 1 American, 2 International.
    pub fn code(self) -> i16 {
        match self {
            Self::American => 1,
            Self::International => 2,
        }
    }

    /// The units of a LIGHTINGUNITS code: 1 American; any other, the
    /// generic lighting AutoCAD dropped in 2017 (0) included,
    /// International, AutoCAD's default.
    pub fn of_code(code: i16) -> Self {
        if code == 1 {
            Self::American
        } else {
            Self::International
        }
    }
}

/// The drawing's units, as UNITS shows and sets them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Units {
    /// How lengths are written (LUNITS).
    pub length: LengthType,
    /// Decimals, or the finest fraction as 1/2ⁿ, of lengths (LUPREC), 0
    /// to 8.
    pub length_precision: u8,
    /// How angles are written (AUNITS).
    pub angle: AngleType,
    /// Decimals of angles (AUPREC), 0 to 8.
    pub angle_precision: u8,
    /// The direction of angle 0, in radians from East, counterclockwise
    /// (ANGBASE), in [0, 2π).
    pub angle_base: f64,
    /// Angles grow clockwise (ANGDIR 1).
    pub clockwise: bool,
    /// The units content is inserted in, as INSUNITS' code: 0 unitless,
    /// 4 millimeters, 6 meters… to 24.
    pub insertion_units: i16,
    /// The units of photometric lights' intensity (LIGHTINGUNITS).
    pub lighting: LightingUnits,
    /// How fractions, feet and inches and bearings are written
    /// (UNITMODE): 0 report format, with spaces; 1 input format.
    pub unit_mode: u8,
}

impl Default for Units {
    /// AutoCAD's metric template's, `acadiso.dwt`, without units (ADR
    /// 0053 D2): decimal with 4 decimals, decimal degrees with none,
    /// angle 0 East, counterclockwise; unitless (maintainer, 2026-11-29);
    /// International lighting; report format.
    fn default() -> Self {
        Self {
            length: LengthType::Decimal,
            length_precision: 4,
            angle: AngleType::DecimalDegrees,
            angle_precision: 0,
            angle_base: 0.0,
            clockwise: false,
            insertion_units: 0,
            lighting: LightingUnits::International,
            unit_mode: 0,
        }
    }
}

impl Units {
    /// Whether every value is one the drawing can keep: precisions 0 to
    /// 8, an angle base finite, INSUNITS 0 to 24, UNITMODE 0 or 1.
    pub fn check(&self) -> DocumentResult<()> {
        if !self.angle_base.is_finite() {
            return Err(GeometryError::NonFinite { what: "angle base" }.into());
        }
        for (precision, what) in [
            (self.length_precision, "length"),
            (self.angle_precision, "angle"),
        ] {
            if precision > MOST_PRECISION {
                return Err(DocumentError::UnsupportedOperation(format!(
                    "a {what} precision of {precision}: it must be 0 to {MOST_PRECISION}"
                )));
            }
        }
        if !(0..=LAST_INSERTION_UNITS).contains(&self.insertion_units) {
            return Err(DocumentError::UnsupportedOperation(format!(
                "insertion units {}: the code must be 0 to {LAST_INSERTION_UNITS}",
                self.insertion_units
            )));
        }
        if self.unit_mode > 1 {
            return Err(DocumentError::UnsupportedOperation(format!(
                "a unit mode of {}: it must be 0 or 1",
                self.unit_mode
            )));
        }
        Ok(())
    }
}

/// An angle base in [0, 2π).
fn normalized(angle: f64) -> f64 {
    let turned = angle.rem_euclid(TAU);
    // rem_euclid of a tiny negative angle gives 2π itself.
    if turned >= TAU { 0.0 } else { turned }
}

fn precision(code: i16) -> u8 {
    u8::try_from(code.clamp(0, i16::from(MOST_PRECISION))).unwrap_or(0)
}

impl Document {
    /// The drawing's units; a value AutoCAD does not offer is read as the
    /// nearest one it does.
    pub fn units(&self) -> Units {
        let header = &self.cad().header;
        let insertion = header.insertion_units;
        Units {
            length: LengthType::of_code(header.linear_unit_format),
            length_precision: precision(header.linear_unit_precision),
            angle: AngleType::of_code(header.angular_unit_format),
            angle_precision: precision(header.angular_unit_precision),
            angle_base: if header.angle_base.is_finite() {
                normalized(header.angle_base)
            } else {
                0.0
            },
            clockwise: header.angle_direction == 1,
            insertion_units: if (0..=LAST_INSERTION_UNITS).contains(&insertion) {
                insertion
            } else {
                0
            },
            lighting: self
                .cad()
                .drawing_variable(LIGHTING)
                .and_then(|value| value.trim().parse::<i16>().ok())
                .map_or_else(LightingUnits::default, LightingUnits::of_code),
            unit_mode: u8::from(header.unit_mode != 0),
        }
    }

    /// Sets the drawing's units, as UNITS does. An edit; refused, and
    /// nothing changed, when a value is not one the drawing can keep
    /// ([`Units::check`]). Only what differs from [`Document::units`] is
    /// written, so a variable left alone keeps what the file held; units
    /// equal to the drawing's change nothing.
    pub fn set_units(&mut self, units: Units) -> DocumentResult<()> {
        units.check()?;
        let units = Units {
            angle_base: normalized(units.angle_base),
            ..units
        };
        let now = self.units();
        if units == now {
            return Ok(());
        }
        self.touch_structure();
        let cad = self.cad_mut();
        // First, as the one write that may be refused: a variable
        // dictionary of another kind is left as it is.
        if units.lighting != now.lighting
            && !cad.set_drawing_variable(LIGHTING, &units.lighting.code().to_string())
        {
            return Err(DocumentError::UnsupportedOperation(
                "the drawing's variable dictionary cannot keep LIGHTINGUNITS".to_owned(),
            ));
        }
        let header = &mut cad.header;
        if units.length != now.length {
            header.linear_unit_format = units.length.code();
        }
        if units.length_precision != now.length_precision {
            header.linear_unit_precision = i16::from(units.length_precision);
        }
        if units.angle != now.angle {
            header.angular_unit_format = units.angle.code();
        }
        if units.angle_precision != now.angle_precision {
            header.angular_unit_precision = i16::from(units.angle_precision);
        }
        if units.angle_base.to_bits() != now.angle_base.to_bits() {
            header.angle_base = units.angle_base;
        }
        if units.clockwise != now.clockwise {
            header.angle_direction = i16::from(units.clockwise);
        }
        if units.insertion_units != now.insertion_units {
            header.insertion_units = units.insertion_units;
        }
        if units.unit_mode != now.unit_mode {
            header.unit_mode = i16::from(units.unit_mode);
        }
        // The unit chosen here is the drawing's, whatever was said for its
        // scales before (ADR 0073 D10).
        if units.insertion_units != now.insertion_units {
            self.set_scale_unit(None)?;
            self.measure_scales_again();
        }
        self.note_document();
        Ok(())
    }

    /// Gives a new drawing AutoCAD's metric template's units, without
    /// units (ADR 0053 D2), and MEASUREMENT metric, as `acadiso.dwt`.
    pub(crate) fn start_units(&mut self) {
        let defaults = Units::default();
        let cad = self.cad_mut();
        let header = &mut cad.header;
        header.linear_unit_format = defaults.length.code();
        header.linear_unit_precision = i16::from(defaults.length_precision);
        header.angular_unit_format = defaults.angle.code();
        header.angular_unit_precision = i16::from(defaults.angle_precision);
        header.angle_base = defaults.angle_base;
        header.angle_direction = i16::from(defaults.clockwise);
        header.insertion_units = defaults.insertion_units;
        header.unit_mode = i16::from(defaults.unit_mode);
        header.measurement = 1;
        cad.set_drawing_variable(LIGHTING, &defaults.lighting.code().to_string());
    }
}

#[cfg(test)]
#[path = "units_tests.rs"]
mod tests;
