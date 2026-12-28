//! Tests of how long a unit is (a submodule of `unit_length`).

use super::*;

/// A drawing of INSUNITS `code` and MEASUREMENT `measurement`.
fn drawing(code: i16, measurement: i16) -> Document {
    let mut doc = Document::new();
    let header = &mut doc.cad_mut().header;
    header.insertion_units = code;
    header.measurement = measurement;
    doc
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() <= 1e-12 * b.abs()
}

#[test]
fn every_unit_insunits_has_is_known() {
    for code in 1..=crate::units::LAST_INSERTION_UNITS {
        let doc = drawing(code, 1);
        let unit = doc.model_unit();
        assert!(unit.is_some_and(|unit| unit > 0.0), "INSUNITS {code}");
        assert_eq!(Some(doc.millimetres_per_unit()), unit, "INSUNITS {code}");
    }
    for (code, millimetres) in [
        (1, 25.4),
        (2, 304.8),
        (4, 1.0),
        (5, 10.0),
        (6, 1000.0),
        (13, 0.001),
        (15, 10_000.0),
        // A US survey yard is three of its feet and 36 of its inches, and
        // a mile 5,280 feet.
        (21, 1_200_000.0 / 3937.0),
        (22, 100_000.0 / 3937.0),
        (23, 3_600_000.0 / 3937.0),
        (24, 6_336_000_000.0 / 3937.0),
    ] {
        let unit = drawing(code, 0).model_unit().unwrap();
        assert!(close(unit, millimetres), "INSUNITS {code}: {unit}");
    }
}

#[test]
fn a_scale_is_so_many_units_of_paper_to_so_many_drawn() {
    for (code, wanted) in [
        (4, ("1:100", 1.0, 100.0)),
        (5, ("1:100", 10.0, 100.0)),
        (6, ("1:100", 1000.0, 100.0)),
        (1, ("1/4\" = 1'-0\"", 0.25, 12.0)),
        (2, ("1/4\" = 1'-0\"", 0.25, 1.0)),
    ] {
        let (name, paper, drawn) = sample_scale(code).unwrap();
        assert_eq!(name, wanted.0, "INSUNITS {code}");
        assert!(
            close(paper, wanted.1) && close(drawn, wanted.2),
            "INSUNITS {code}"
        );
        // It is the scale of that name.
        let doc = drawing(code, 1);
        let paper = paper * if doc.imperial() { 25.4 } else { 1.0 };
        let reduction = drawn * unit_millimetres(code).unwrap() / paper;
        assert_eq!(doc.scale_name(reduction), name);
    }
    assert_eq!(sample_scale(0), None);
}

#[test]
fn without_units_only_what_cannot_wait_takes_the_usual_one() {
    for (code, measurement, usual) in [(0, 1, 1.0), (0, 0, 25.4), (25, 1, 1.0), (-1, 0, 25.4)] {
        let doc = drawing(code, measurement);
        assert_eq!(doc.model_unit(), None, "INSUNITS {code}");
        assert!(close(doc.millimetres_per_unit(), usual), "INSUNITS {code}");
    }
}

#[test]
fn what_was_said_for_the_scales_is_said_for_all() {
    // Drawn in metres, and it declares millimetres.
    let mut doc = drawing(4, 1);
    doc.set_scale_unit(Some(6)).unwrap();
    assert_eq!((doc.model_unit(), doc.model_unit_code()), (Some(1000.0), 6));
    assert!(close(doc.millimetres_per_unit(), 1000.0));
    // A block is still inserted as INSUNITS says.
    assert_eq!(doc.insertion_units(), 4);
    // In a drawing that declares inches, a new sheet is in millimetres.
    let mut doc = drawing(1, 0);
    assert!(doc.imperial());
    doc.set_scale_unit(Some(6)).unwrap();
    assert!(!doc.imperial());
}

#[test]
fn choosing_the_units_replaces_what_was_said() {
    let mut doc = drawing(4, 1);
    doc.set_scale_unit(Some(6)).unwrap();
    // Another variable is not the unit.
    let units = crate::Units {
        length_precision: 1,
        ..doc.units()
    };
    doc.set_units(units).unwrap();
    assert_eq!(doc.scale_unit(), Some(6));
    let units = crate::Units {
        insertion_units: 5,
        ..units
    };
    doc.set_units(units).unwrap();
    assert_eq!((doc.scale_unit(), doc.model_unit()), (None, Some(10.0)));
}

#[test]
fn feet_and_inches_are_said_in_every_imperial_unit() {
    for code in 1..=crate::units::LAST_INSERTION_UNITS {
        let wanted = matches!(code, 1..=3 | 8..=10 | 21..=24);
        assert_eq!(drawing(code, 1).imperial(), wanted, "INSUNITS {code}");
        let first = drawing(code, 1).usual_scales().swap_remove(1).name;
        assert_eq!(first.contains('"'), wanted, "INSUNITS {code}: {first}");
    }
    assert!(drawing(0, 0).imperial() && !drawing(0, 1).imperial());
}
