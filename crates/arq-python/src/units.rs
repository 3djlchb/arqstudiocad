//! `CadUnits`: the drawing's units (milestone 04.2, ADR 0053), a value
//! made in Python to be set with `CadDocument.set_units`, and lengths and
//! angles written and read in them by the core (D3, D5).

use arq_core::{AngleKind, AngleType, LengthType, LightingUnits, Precision, Units};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The length types by their Python names, in LUNITS' order.
const LENGTHS: [(&str, LengthType); 5] = [
    ("scientific", LengthType::Scientific),
    ("decimal", LengthType::Decimal),
    ("engineering", LengthType::Engineering),
    ("architectural", LengthType::Architectural),
    ("fractional", LengthType::Fractional),
];

/// The angle types by their Python names, in AUNITS' order.
const ANGLES: [(&str, AngleType); 5] = [
    ("decimal_degrees", AngleType::DecimalDegrees),
    ("deg_min_sec", AngleType::DegMinSec),
    ("grads", AngleType::Grads),
    ("radians", AngleType::Radians),
    ("surveyor", AngleType::Surveyor),
];

/// The lighting units by their Python names.
const LIGHTING: [(&str, LightingUnits); 2] = [
    ("american", LightingUnits::American),
    ("international", LightingUnits::International),
];

fn named<T: Copy>(table: &[(&str, T)], what: &str, name: &str) -> PyResult<T> {
    table
        .iter()
        .find(|(n, _)| *n == name)
        .map(|&(_, value)| value)
        .ok_or_else(|| {
            let names: Vec<String> = table.iter().map(|(n, _)| format!("'{n}'")).collect();
            PyValueError::new_err(format!(
                "{what} must be one of {}, not {name:?}",
                names.join(", ")
            ))
        })
}

fn name_of<T: Copy + PartialEq>(table: &[(&'static str, T)], value: T) -> &'static str {
    table
        .iter()
        .find(|&&(_, v)| v == value)
        .map_or("", |&(n, _)| n)
}

/// The drawing's units (LUNITS, LUPREC, AUNITS, AUPREC, ANGBASE, ANGDIR,
/// INSUNITS, LIGHTINGUNITS, UNITMODE). Made with a new drawing's for
/// whatever is not given, AutoCAD's metric template's without units; the
/// drawing refuses, when set, what it cannot keep. The angle base is in
/// radians (ADR 0010).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadUnits(pub Units);

#[pymethods]
impl CadUnits {
    #[new]
    #[pyo3(signature = (
        *,
        length_type = "decimal",
        length_precision = 4,
        angle_type = "decimal_degrees",
        angle_precision = 0,
        angle_base = 0.0,
        clockwise = false,
        insertion_units = 0,
        lighting = "international",
        unit_mode = 0,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        length_type: &str,
        length_precision: u8,
        angle_type: &str,
        angle_precision: u8,
        angle_base: f64,
        clockwise: bool,
        insertion_units: i16,
        lighting: &str,
        unit_mode: u8,
    ) -> PyResult<Self> {
        Ok(Self(Units {
            length: named(&LENGTHS, "length_type", length_type)?,
            length_precision,
            angle: named(&ANGLES, "angle_type", angle_type)?,
            angle_precision,
            angle_base,
            clockwise,
            insertion_units,
            lighting: named(&LIGHTING, "lighting", lighting)?,
            unit_mode,
        }))
    }

    /// A copy with the values given changed.
    #[pyo3(signature = (
        *,
        length_type = None,
        length_precision = None,
        angle_type = None,
        angle_precision = None,
        angle_base = None,
        clockwise = None,
        insertion_units = None,
        lighting = None,
        unit_mode = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn replace(
        &self,
        length_type: Option<&str>,
        length_precision: Option<u8>,
        angle_type: Option<&str>,
        angle_precision: Option<u8>,
        angle_base: Option<f64>,
        clockwise: Option<bool>,
        insertion_units: Option<i16>,
        lighting: Option<&str>,
        unit_mode: Option<u8>,
    ) -> PyResult<Self> {
        let u = self.0;
        Ok(Self(Units {
            length: length_type.map_or(Ok(u.length), |n| named(&LENGTHS, "length_type", n))?,
            length_precision: length_precision.unwrap_or(u.length_precision),
            angle: angle_type.map_or(Ok(u.angle), |n| named(&ANGLES, "angle_type", n))?,
            angle_precision: angle_precision.unwrap_or(u.angle_precision),
            angle_base: angle_base.unwrap_or(u.angle_base),
            clockwise: clockwise.unwrap_or(u.clockwise),
            insertion_units: insertion_units.unwrap_or(u.insertion_units),
            lighting: lighting.map_or(Ok(u.lighting), |n| named(&LIGHTING, "lighting", n))?,
            unit_mode: unit_mode.unwrap_or(u.unit_mode),
        }))
    }

    /// How lengths are written (LUNITS): ``"scientific"``, ``"decimal"``,
    /// ``"engineering"``, ``"architectural"`` or ``"fractional"``.
    #[getter]
    fn length_type(&self) -> &'static str {
        name_of(&LENGTHS, self.0.length)
    }

    /// Decimals, or the finest fraction as 1/2ⁿ, of lengths (LUPREC), 0 to
    /// 8.
    #[getter]
    fn length_precision(&self) -> u8 {
        self.0.length_precision
    }

    /// How angles are written (AUNITS): ``"decimal_degrees"``,
    /// ``"deg_min_sec"``, ``"grads"``, ``"radians"`` or ``"surveyor"``.
    #[getter]
    fn angle_type(&self) -> &'static str {
        name_of(&ANGLES, self.0.angle)
    }

    /// Decimals of angles (AUPREC), 0 to 8.
    #[getter]
    fn angle_precision(&self) -> u8 {
        self.0.angle_precision
    }

    /// The direction of angle 0, in radians from East, counterclockwise
    /// (ANGBASE).
    #[getter]
    fn angle_base(&self) -> f64 {
        self.0.angle_base
    }

    /// Angles grow clockwise (ANGDIR 1).
    #[getter]
    fn clockwise(&self) -> bool {
        self.0.clockwise
    }

    /// The units content is inserted in, as INSUNITS' code: 0 unitless, 4
    /// millimeters, 6 meters…
    #[getter]
    fn insertion_units(&self) -> i16 {
        self.0.insertion_units
    }

    /// The units of photometric lights' intensity (LIGHTINGUNITS):
    /// ``"american"`` or ``"international"``.
    #[getter]
    fn lighting(&self) -> &'static str {
        name_of(&LIGHTING, self.0.lighting)
    }

    /// How fractions, feet and inches and bearings are written (UNITMODE):
    /// 0 report format, 1 input format.
    #[getter]
    fn unit_mode(&self) -> u8 {
        self.0.unit_mode
    }

    /// `value`, a length in model units, written in these units: with
    /// LUPREC, or with `full` the most each type holds (ten significant
    /// digits; feet and inches to 1/256"), as inquiries write it.
    #[pyo3(signature = (value, *, full = false))]
    fn length_text(&self, value: f64, full: bool) -> String {
        self.0.length_text(value, precision(full))
    }

    /// `radians` written in these units: a `direction` from ANGBASE in the
    /// sense of ANGDIR (a bearing as it points), or else a size as it is;
    /// with AUPREC, or with `full` the most each type holds.
    #[pyo3(signature = (radians, *, direction = true, full = false))]
    fn angle_text(&self, radians: f64, direction: bool, full: bool) -> String {
        self.0.angle_text(radians, kind(direction), precision(full))
    }

    /// The length `text` says, in model units, read as AutoCAD reads it in
    /// these units; None when it is not one.
    fn parse_length(&self, text: &str) -> Option<f64> {
        self.0.parse_length(text)
    }

    /// The angle `text` says, in radians from East, counterclockwise: a
    /// `direction` read from ANGBASE in the sense of ANGDIR (a bearing as
    /// it points), or else a size as it is; None when it is not one.
    #[pyo3(signature = (text, *, direction = true))]
    fn parse_angle(&self, text: &str, direction: bool) -> Option<f64> {
        self.0.parse_angle(text, kind(direction))
    }

    fn __repr__(&self) -> String {
        let u = self.0;
        format!(
            "CadUnits(length_type={:?}, length_precision={}, angle_type={:?}, angle_precision={}, angle_base={:?}, clockwise={}, insertion_units={}, lighting={:?}, unit_mode={})",
            name_of(&LENGTHS, u.length),
            u.length_precision,
            name_of(&ANGLES, u.angle),
            u.angle_precision,
            u.angle_base,
            if u.clockwise { "True" } else { "False" },
            u.insertion_units,
            name_of(&LIGHTING, u.lighting),
            u.unit_mode,
        )
    }
}

fn precision(full: bool) -> Precision {
    if full {
        Precision::Full
    } else {
        Precision::Drawing
    }
}

fn kind(direction: bool) -> AngleKind {
    if direction {
        AngleKind::Direction
    } else {
        AngleKind::Size
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadUnits>()
}
