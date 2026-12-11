//! Tests of the drawing's units (a submodule of `units`).

use std::f64::consts::{FRAC_PI_2, PI};

use super::*;

/// Every unit changed from a new drawing's, each to its own value.
fn changed() -> Units {
    Units {
        length: LengthType::Architectural,
        length_precision: 5,
        angle: AngleType::Surveyor,
        angle_precision: 3,
        angle_base: FRAC_PI_2,
        clockwise: true,
        insertion_units: 6,
        lighting: LightingUnits::American,
        unit_mode: 1,
    }
}

fn saved_and_read(doc: &Document, name: &str) -> Units {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join(name);
    doc.save(&path).unwrap();
    Document::open(&path).unwrap().units()
}

#[test]
fn a_new_drawing_has_acadiso_s_units_without_units() {
    let doc = Document::new();
    assert_eq!(doc.units(), Units::default());
    let header = &doc.cad().header;
    assert_eq!(
        (header.linear_unit_format, header.linear_unit_precision),
        (2, 4)
    );
    assert_eq!(
        (header.angular_unit_format, header.angular_unit_precision),
        (0, 0)
    );
    assert_eq!((header.angle_base, header.angle_direction), (0.0, 0));
    assert_eq!(header.insertion_units, 0, "unitless (2026-11-29)");
    assert_eq!(header.measurement, 1, "metric, as acadiso.dwt");
    assert_eq!(doc.cad().drawing_variable("LIGHTINGUNITS"), Some("2"));
    assert!(!doc.is_imperial());
}

#[test]
fn the_units_are_saved_and_read_back() {
    let mut doc = Document::new();
    doc.set_units(changed()).unwrap();
    assert_eq!(doc.units(), changed());
    for name in ["unidades.dwg", "unidades.dxf"] {
        assert_eq!(saved_and_read(&doc, name), changed(), "{name}");
    }
}

#[test]
fn every_type_and_precision_is_kept() {
    let lengths = [
        LengthType::Scientific,
        LengthType::Decimal,
        LengthType::Engineering,
        LengthType::Architectural,
        LengthType::Fractional,
    ];
    let angles = [
        AngleType::DecimalDegrees,
        AngleType::DegMinSec,
        AngleType::Grads,
        AngleType::Radians,
        AngleType::Surveyor,
    ];
    for (i, (&length, &angle)) in lengths.iter().zip(&angles).enumerate() {
        let precision = u8::try_from(i * 2).unwrap();
        let units = Units {
            length,
            length_precision: precision,
            angle,
            angle_precision: MOST_PRECISION - precision,
            insertion_units: i16::try_from(i * 5).unwrap(),
            ..Units::default()
        };
        let mut doc = Document::new();
        doc.set_units(units).unwrap();
        for name in ["tipos.dwg", "tipos.dxf"] {
            assert_eq!(saved_and_read(&doc, name), units, "{name}, {length:?}");
        }
    }
}

#[test]
fn every_insertion_unit_is_kept() {
    let mut doc = Document::new();
    for code in 0..=LAST_INSERTION_UNITS {
        let units = Units {
            insertion_units: code,
            ..Units::default()
        };
        doc.set_units(units).unwrap();
        assert_eq!(doc.units().insertion_units, code);
        assert_eq!(doc.cad().header.insertion_units, code);
    }
    assert_eq!(saved_and_read(&doc, "pulgadas.dwg").insertion_units, 24);
}

#[test]
fn the_codes_are_autocad_s() {
    let codes: Vec<i16> = [
        LengthType::Scientific,
        LengthType::Decimal,
        LengthType::Engineering,
        LengthType::Architectural,
        LengthType::Fractional,
    ]
    .iter()
    .map(|t| t.code())
    .collect();
    assert_eq!(codes, [1, 2, 3, 4, 5], "LUNITS");
    let codes: Vec<i16> = [
        AngleType::DecimalDegrees,
        AngleType::DegMinSec,
        AngleType::Grads,
        AngleType::Radians,
        AngleType::Surveyor,
    ]
    .iter()
    .map(|t| t.code())
    .collect();
    assert_eq!(codes, [0, 1, 2, 3, 4], "AUNITS");
    assert_eq!(
        (
            LightingUnits::American.code(),
            LightingUnits::International.code()
        ),
        (1, 2)
    );
    for code in 1..=5 {
        assert_eq!(LengthType::of_code(code).code(), code);
    }
    for code in 0..=4 {
        assert_eq!(AngleType::of_code(code).code(), code);
    }
}

#[test]
fn values_autocad_does_not_offer_are_read_as_the_nearest_and_kept() {
    let mut doc = Document::new();
    {
        let header = &mut doc.cad_mut().header;
        header.linear_unit_format = 9;
        header.linear_unit_precision = 12;
        header.angular_unit_format = -1;
        header.angular_unit_precision = -3;
        header.angle_base = -FRAC_PI_2;
        header.insertion_units = 99;
        header.unit_mode = 3;
    }
    doc.cad_mut().set_drawing_variable("LIGHTINGUNITS", "0");
    let read = doc.units();
    assert_eq!(read.length, LengthType::Fractional);
    assert_eq!(read.length_precision, 8);
    assert_eq!(read.angle, AngleType::DecimalDegrees);
    assert_eq!(read.angle_precision, 0);
    assert!((read.angle_base - 1.5 * PI).abs() < 1e-12, "in [0, 2π)");
    assert_eq!(read.insertion_units, 0);
    assert_eq!(read.lighting, LightingUnits::International, "generic, 0");
    assert_eq!(read.unit_mode, 1);
    // UNITS changing only the angle's precision leaves the rest as the
    // file held it.
    doc.set_units(Units {
        angle_precision: 2,
        ..read
    })
    .unwrap();
    let header = &doc.cad().header;
    assert_eq!(header.angular_unit_precision, 2);
    assert_eq!(
        (header.linear_unit_format, header.linear_unit_precision),
        (9, 12)
    );
    assert_eq!(
        (header.angular_unit_format, header.insertion_units),
        (-1, 99)
    );
    assert_eq!((header.angle_base, header.unit_mode), (-FRAC_PI_2, 3));
    assert_eq!(doc.cad().drawing_variable("LIGHTINGUNITS"), Some("0"));
}

#[test]
fn the_angle_base_is_kept_in_one_turn() {
    let mut doc = Document::new();
    doc.set_units(Units {
        angle_base: -FRAC_PI_2,
        ..Units::default()
    })
    .unwrap();
    assert!((doc.units().angle_base - 1.5 * PI).abs() < 1e-12);
    doc.set_units(Units {
        angle_base: 2.0 * PI,
        ..Units::default()
    })
    .unwrap();
    assert_eq!(doc.units().angle_base, 0.0, "a whole turn is East");
    assert_eq!(normalized(-1e-300), 0.0, "never 2π itself");
}

#[test]
fn values_the_drawing_cannot_keep_are_refused_and_nothing_changes() {
    let bad = [
        Units {
            length_precision: 9,
            ..changed()
        },
        Units {
            angle_precision: 9,
            ..changed()
        },
        Units {
            angle_base: f64::NAN,
            ..changed()
        },
        Units {
            angle_base: f64::INFINITY,
            ..changed()
        },
        Units {
            insertion_units: -1,
            ..changed()
        },
        Units {
            insertion_units: 25,
            ..changed()
        },
        Units {
            unit_mode: 2,
            ..changed()
        },
    ];
    for units in bad {
        let mut doc = Document::new();
        assert!(doc.set_units(units).is_err(), "{units:?}");
        assert_eq!(doc.units(), Units::default(), "{units:?}");
        assert_eq!(doc.cad().drawing_variable("LIGHTINGUNITS"), Some("2"));
    }
}
