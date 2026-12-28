//! Tests of the scales (a submodule of `scales`).

use super::*;

fn drawing(units: i16) -> Document {
    let mut doc = Document::new();
    doc.cad_mut().header.insertion_units = units;
    doc
}

#[test]
fn scales_are_said_as_architects_do() {
    let doc = drawing(6);
    for (reduction, name) in [
        (50.0, "1:50"),
        (1.0, "1:1"),
        (0.5, "2:1"),
        (0.2, "5:1"),
        (12.5, "1:12.5"),
        (60.0, "1:60"),
        (98.345_67, "≈1:98.3"),
        (1_234.567_8, "≈1:1235"),
        (0.0127, "≈78.7:1"),
    ] {
        assert_eq!(doc.scale_name(reduction), name);
    }
    assert_eq!(doc.scale_name(50.000_000_01), "1:50");
    let feet = drawing(1);
    assert_eq!(feet.scale_name(48.0), "1/4\" = 1'-0\"");
    assert_eq!(feet.scale_name(50.0), "1:50");
}

#[test]
fn a_scale_is_read_as_it_is_typed() {
    let doc = drawing(6);
    for (text, reduction) in [
        ("1:75", 75.0),
        (" 1 : 75 ", 75.0),
        ("1/75", 75.0),
        ("1=75", 75.0),
        ("75", 75.0),
        ("0.02", 50.0),
        ("5:1", 0.2),
        ("1:12,5", 12.5),
        ("≈1:98.3", 98.3),
    ] {
        let read = doc.parse_scale(text).unwrap_or_default();
        assert!((read - reduction).abs() < 1e-9, "{text}: {read}");
    }
    for text in [
        "", "a", "1:", ":5", "1:0", "0:1", "-5", "1:-5", "0", "1:inf", "nan",
    ] {
        assert_eq!(doc.parse_scale(text), None, "{text}");
    }
    let feet = drawing(1);
    for (text, reduction) in [
        ("1/4\" = 1'-0\"", 48.0),
        ("1/4\"=1'", 48.0),
        ("1\"=30'", 360.0),
    ] {
        assert_eq!(feet.parse_scale(text), Some(reduction), "{text}");
    }
}

#[test]
fn the_unit_said_for_the_scales_wins_and_is_saved() {
    let mut doc = drawing(0);
    assert_eq!((doc.model_unit(), doc.scale_unit()), (None, None));
    assert!(doc.set_scale_unit(Some(3)).is_err());
    doc.set_scale_unit(Some(5)).unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["unidad.dwg", "unidad.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert_eq!(
            (back.scale_unit(), back.model_unit()),
            (Some(5), Some(10.0))
        );
        // The drawing itself says no units still.
        assert_eq!(back.units().insertion_units, 0);
    }
    doc.set_scale_unit(None).unwrap();
    assert_eq!((doc.scale_unit(), doc.model_unit()), (None, None));
}

#[test]
fn what_another_version_keeps_in_the_record_stays() {
    let mut doc = drawing(0);
    doc.set_scale_unit(Some(5)).unwrap();
    let handle = doc.layouts_record().unwrap().0;
    if let Some(ObjectType::XRecord(x)) = doc.cad_mut().objects.get_mut(&handle) {
        write_pairs(x, [("later".to_owned(), "x".to_owned())]);
    }
    doc.set_scale_unit(Some(6)).unwrap();
    let (_, pairs) = read_pairs(doc.layouts_record().unwrap().1).unwrap();
    assert_eq!(pairs.len(), 2);
    assert_eq!(doc.scale_unit(), Some(6));
}

#[test]
fn the_largest_scale_that_fits_is_found() {
    let doc = drawing(6);
    let at = |size, room, unit| doc.usual_scale_for(size, room, unit).map(|s| s.name);
    assert_eq!(at((20.0, 10.0), (400.0, 200.0), 1.0).unwrap(), "1:50");
    assert_eq!(at((20.1, 10.0), (400.0, 200.0), 1.0).unwrap(), "1:75");
    assert_eq!(at((20.0, 10.1), (400.0, 200.0), 1.0).unwrap(), "1:75");
    // A sheet in inches.
    assert_eq!(at((20.0, 10.0), (16.0, 8.0), 25.4).unwrap(), "1:50");
    assert_eq!(at((1e9, 1.0), (400.0, 200.0), 1.0).unwrap(), "1:5000");
    assert_eq!(
        drawing(0).usual_scale_for((1.0, 1.0), (1.0, 1.0), 1.0),
        None
    );
}
