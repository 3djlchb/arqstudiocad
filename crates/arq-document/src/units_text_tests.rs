//! Tests of lengths and angles written and read in the drawing's units (a
//! submodule of `units_text`).

use std::f64::consts::{FRAC_PI_2, PI};

use super::*;

fn units(length: LengthType, length_precision: u8) -> Units {
    Units {
        length,
        length_precision,
        ..Units::default()
    }
}

fn angles(angle: AngleType, angle_precision: u8) -> Units {
    Units {
        angle,
        angle_precision,
        ..Units::default()
    }
}

fn input(mut u: Units) -> Units {
    u.unit_mode = 1;
    u
}

fn length(u: Units, value: f64) -> String {
    u.length_text(value, Precision::Drawing)
}

fn direction(u: Units, degrees: f64) -> String {
    u.angle_text(
        degrees.to_radians(),
        AngleKind::Direction,
        Precision::Drawing,
    )
}

fn close(a: Option<f64>, b: f64) -> bool {
    a.is_some_and(|a| (a - b).abs() < 1e-9)
}

// Lengths, written.

#[test]
fn decimal_lengths_keep_luprec_s_decimals() {
    let u = units(LengthType::Decimal, 4);
    assert_eq!(length(u, 15.5), "15.5000");
    assert_eq!(length(u, -15.5), "-15.5000");
    assert_eq!(length(u, 0.0), "0.0000");
    assert_eq!(length(u, -0.000_01), "0.0000", "no minus on a zero");
    assert_eq!(length(units(LengthType::Decimal, 0), 15.4), "15");
    assert_eq!(
        length(units(LengthType::Decimal, 8), 1.0 / 3.0),
        "0.33333333"
    );
}

#[test]
fn a_tie_rounds_away_from_zero_as_autocad_writes_it() {
    // Rust's formatting rounds an exact tie to even: 18.25 to "18.2".
    assert_eq!(length(units(LengthType::Decimal, 1), 18.25), "18.3");
    assert_eq!(length(units(LengthType::Decimal, 1), -18.25), "-18.3");
    assert_eq!(length(units(LengthType::Decimal, 0), 2.5), "3");
    assert_eq!(length(units(LengthType::Decimal, 2), 0.125), "0.13");
    assert_eq!(length(units(LengthType::Decimal, 1), 18.24), "18.2");
}

#[test]
fn scientific_lengths_as_autocad_s() {
    let u = units(LengthType::Scientific, 4);
    assert_eq!(length(u, 15.5), "1.5500E+01");
    assert_eq!(length(u, 0.00155), "1.5500E-03");
    assert_eq!(length(u, -15.5), "-1.5500E+01");
    assert_eq!(length(u, 0.0), "0.0000E+00");
    assert_eq!(length(u, 1.5e123), "1.5000E+123");
}

#[test]
fn engineering_lengths_are_feet_and_decimal_inches() {
    let u = units(LengthType::Engineering, 4);
    assert_eq!(length(u, 15.5), "1'-3.5000\"");
    assert_eq!(length(u, 3.5), "0'-3.5000\"", "zero feet written");
    assert_eq!(length(u, 12.0), "1'-0.0000\"", "zero inches written");
    assert_eq!(length(u, 11.999_99), "1'-0.0000\"", "carried to a foot");
    assert_eq!(length(u, -15.5), "-1'-3.5000\"");
    assert_eq!(length(u, -0.000_01), "0'-0.0000\"");
    assert_eq!(length(input(u), 15.5), "1'3.5000\"", "UNITMODE 1");
}

#[test]
fn architectural_lengths_are_feet_and_fractional_inches() {
    let u = units(LengthType::Architectural, 4);
    assert_eq!(length(u, 15.5), "1'-3 1/2\"");
    assert_eq!(length(u, 0.5), "0'-0 1/2\"");
    assert_eq!(length(u, 12.0), "1'-0\"");
    assert_eq!(length(u, 3.0625), "0'-3 1/16\"", "LUPREC 4, sixteenths");
    assert_eq!(length(u, 11.99), "1'-0\"", "carried to a foot");
    assert_eq!(length(u, 40.75), "3'-4 3/4\"", "reduced");
    assert_eq!(length(u, -15.5), "-1'-3 1/2\"");
    assert_eq!(length(units(LengthType::Architectural, 0), 15.4), "1'-3\"");
    assert_eq!(
        length(units(LengthType::Architectural, 8), 1.0 / 256.0),
        "0'-0 1/256\""
    );
    assert_eq!(length(input(u), 15.5), "1'3-1/2\"", "UNITMODE 1");
}

#[test]
fn fractional_lengths_are_whole_and_fraction() {
    let u = units(LengthType::Fractional, 4);
    assert_eq!(length(u, 15.5), "15 1/2");
    assert_eq!(length(u, 0.5), "1/2");
    assert_eq!(length(u, 0.0), "0");
    assert_eq!(length(u, -0.5), "-1/2");
    assert_eq!(length(u, -0.01), "0");
    assert_eq!(length(input(u), 15.5), "15-1/2", "UNITMODE 1");
}

#[test]
fn inquiries_keep_every_digit_that_holds() {
    let full = |u: Units, v: f64| u.length_text(v, Precision::Full);
    let decimal = units(LengthType::Decimal, 2);
    assert_eq!(full(decimal, 8f64.sqrt()), "2.828427125");
    assert_eq!(full(decimal, 33.5), "33.5");
    assert_eq!(full(decimal, 0.0), "0");
    assert_eq!(full(decimal, 1e-7), "1E-07");
    assert_eq!(full(decimal, 1_234_567_890_123.0), "1.23456789E+12");
    assert_eq!(full(units(LengthType::Scientific, 1), 15.5), "1.55E+01");
    assert_eq!(full(units(LengthType::Engineering, 0), 15.5), "1'-3.5\"");
    assert_eq!(
        full(units(LengthType::Architectural, 0), 1.0 / 3.0),
        "0'-0 85/256\"",
        "to 1/256\""
    );
    assert_eq!(full(units(LengthType::Fractional, 0), 0.25), "1/4");
}

// Angles, written.

#[test]
fn decimal_degrees_keep_auprec_s_decimals() {
    let u = Units::default();
    assert_eq!(direction(u, 45.0), "45");
    assert_eq!(
        direction(angles(AngleType::DecimalDegrees, 4), 45.0),
        "45.0000"
    );
    assert_eq!(direction(u, -90.0), "270", "a direction is in one turn");
    assert_eq!(direction(u, 359.9999), "0", "rounded to a whole turn");
    assert_eq!(
        u.angle_text(-30f64.to_radians(), AngleKind::Size, Precision::Drawing),
        "-30",
        "a size as it is"
    );
}

#[test]
fn directions_follow_angbase_and_angdir() {
    let north = Units {
        angle_base: FRAC_PI_2,
        ..Units::default()
    };
    assert_eq!(direction(north, 180.0), "90", "West is 90 from North");
    let clockwise = Units {
        clockwise: true,
        ..north
    };
    assert_eq!(direction(clockwise, 0.0), "90", "East is 90 clockwise");
    assert_eq!(direction(clockwise, 180.0), "270");
    assert_eq!(
        clockwise.angle_text(FRAC_PI_2 / 2.0, AngleKind::Size, Precision::Drawing),
        "45",
        "a size ignores both"
    );
}

#[test]
fn grads_and_radians() {
    assert_eq!(direction(angles(AngleType::Grads, 4), 45.0), "50.0000g");
    assert_eq!(direction(angles(AngleType::Radians, 4), 45.0), "0.7854r");
    assert_eq!(direction(angles(AngleType::Grads, 0), 359.9), "0g");
}

#[test]
fn degrees_minutes_and_seconds_as_auprec_asks() {
    let dms = |p| angles(AngleType::DegMinSec, p);
    assert_eq!(direction(dms(0), 45.4), "45d");
    assert_eq!(direction(dms(2), 45.5), "45d30'");
    assert_eq!(direction(dms(4), 45.5), "45d30'0\"");
    let fifteen = 45.0 + 30.0 / 60.0 + 15.0 / 3600.0;
    assert_eq!(direction(dms(4), fifteen), "45d30'15\"");
    assert_eq!(direction(dms(6), fifteen), "45d30'15.00\"");
    assert_eq!(direction(dms(4), 45.999_99), "46d0'0\"", "carried");
    assert_eq!(direction(dms(4), 359.999_99), "0d0'0\"", "a whole turn");
}

#[test]
fn surveyor_s_bearings() {
    let u = angles(AngleType::Surveyor, 4);
    assert_eq!(direction(u, 45.0), "N 45d0'0\" E");
    assert_eq!(direction(u, 135.0), "N 45d0'0\" W");
    assert_eq!(direction(u, 225.0), "S 45d0'0\" W");
    assert_eq!(direction(u, -30.0), "S 60d0'0\" E");
    assert_eq!(direction(u, 90.0), "N");
    assert_eq!(direction(u, 0.0), "E");
    assert_eq!(direction(u, 180.0), "W");
    assert_eq!(direction(u, 270.0), "S");
    assert_eq!(direction(u, 89.999_99), "N", "never N 0d E");
    assert_eq!(direction(u, 90.000_01), "N", "never N 0d W");
    assert_eq!(direction(input(u), 45.0), "N45d0'0\"E", "UNITMODE 1");
    let north = Units {
        angle_base: FRAC_PI_2,
        clockwise: true,
        ..u
    };
    assert_eq!(direction(north, 45.0), "N 45d0'0\" E", "absolute");
    assert_eq!(
        u.angle_text(PI / 4.0, AngleKind::Size, Precision::Drawing),
        "45d0'0\"",
        "a size in degrees, minutes and seconds"
    );
}

#[test]
fn inquiries_keep_every_digit_of_an_angle() {
    let full =
        |u: Units, d: f64| u.angle_text(d.to_radians(), AngleKind::Direction, Precision::Full);
    assert_eq!(full(Units::default(), 30.123_456_789_123), "30.12345679");
    assert_eq!(full(Units::default(), 45.0), "45");
    assert_eq!(
        full(angles(AngleType::DegMinSec, 0), 45.5),
        "45d30'0.0000\""
    );
}

// Lengths, read.

#[test]
fn decimal_and_scientific_are_always_read() {
    let u = Units::default();
    for (text, value) in [
        ("15.5", 15.5),
        ("-2", -2.0),
        (".5", 0.5),
        ("+3", 3.0),
        ("1.5E+01", 15.0),
        ("1e3", 1000.0),
        (" 7 ", 7.0),
    ] {
        assert!(close(u.parse_length(text), value), "{text}");
    }
    for text in [
        "3'", "1/2", "15-1/2", "inf", "nan", "1 2", "1,5", "", "abc", "-", "1e999",
    ] {
        assert_eq!(u.parse_length(text), None, "{text:?}");
    }
}

#[test]
fn feet_and_inches_are_read_with_architectural_and_engineering_units() {
    for kind in [LengthType::Architectural, LengthType::Engineering] {
        let u = units(kind, 4);
        for (text, inches) in [
            ("3'", 36.0),
            ("3'4\"", 40.0),
            ("3'-4\"", 40.0),
            ("3'4-1/2\"", 40.5),
            ("3'-4-1/2\"", 40.5),
            ("3'4.5\"", 40.5),
            ("3'4", 40.0),
            ("40\"", 40.0),
            ("4-1/2\"", 4.5),
            ("1/2\"", 0.5),
            ("15-1/2", 15.5),
            ("1/2", 0.5),
            ("-3'6\"", -42.0),
            ("15.5", 15.5),
        ] {
            assert!(close(u.parse_length(text), inches), "{kind:?} {text}");
        }
        for text in ["3'4/0\"", "3'x", "'4", "3''", "4-\"", "1/2/3", "3' 4\""] {
            assert_eq!(u.parse_length(text), None, "{kind:?} {text:?}");
        }
    }
}

#[test]
fn fractional_units_read_fractions_not_feet() {
    let u = units(LengthType::Fractional, 4);
    assert!(close(u.parse_length("15-1/2"), 15.5));
    assert!(close(u.parse_length("-1/4"), -0.25));
    assert_eq!(u.parse_length("3'"), None);
    assert_eq!(u.parse_length("4\""), None);
}

#[test]
fn every_length_written_is_read_back() {
    let values = [0.0, 0.5, 3.0625, 15.5, 40.75, 123.456, -27.25, 1e-3];
    let kinds = [
        LengthType::Scientific,
        LengthType::Decimal,
        LengthType::Engineering,
        LengthType::Architectural,
        LengthType::Fractional,
    ];
    for kind in kinds {
        for mode in [0, 1] {
            let u = Units {
                unit_mode: mode,
                ..units(kind, 8)
            };
            for value in values {
                let text = length(u, value);
                // Written with spaces in report format; typed without, as
                // AutoCAD's input asks.
                let typed = text.replace(' ', "-");
                let read = u.parse_length(&typed);
                assert!(
                    read.is_some_and(|r| (r - value).abs() <= 1.0 / 256.0),
                    "{kind:?} {mode} {value}: {text} read as {read:?}"
                );
            }
        }
    }
}

// Angles, read.

#[test]
fn every_angle_type_is_read_whatever_aunits_is() {
    let u = Units::default();
    let read = |t: &str| u.parse_angle(t, AngleKind::Direction).map(f64::to_degrees);
    for (text, degrees) in [
        ("45", 45.0),
        ("-45", -45.0),
        ("45d30'", 45.5),
        ("45d30'15\"", 45.0 + 30.0 / 60.0 + 15.0 / 3600.0),
        ("45.5d", 45.5),
        ("30'", 0.5),
        ("-45d30'", -45.5),
        ("50g", 45.0),
        ("50G", 45.0),
        ("1r", 1f64.to_degrees()),
        ("N45d30'E", 44.5),
        ("n45e", 45.0),
        ("S30W", 240.0),
        ("S30E", 300.0),
        ("N10W", 100.0),
        ("N", 90.0),
        ("E", 0.0),
        ("W", 180.0),
        ("S", 270.0),
    ] {
        assert!(close(read(text), degrees), "{text}: {:?}", read(text));
    }
    for text in [
        "45x",
        "abc",
        "",
        "N95E",
        "NE",
        "45d30'15",
        "4 5",
        "inf",
        "d'",
        "\u{d1}45E",
    ] {
        assert_eq!(read(text), None, "{text:?}");
    }
}

#[test]
fn a_bare_number_is_in_aunits_own_unit() {
    let read = |u: Units, t: &str| u.parse_angle(t, AngleKind::Size);
    assert!(close(read(angles(AngleType::Grads, 4), "50"), PI / 4.0));
    assert!(close(read(angles(AngleType::Radians, 4), "1"), 1.0));
    assert!(close(read(angles(AngleType::DegMinSec, 4), "45"), PI / 4.0));
    assert!(close(read(angles(AngleType::Surveyor, 4), "45"), PI / 4.0));
}

#[test]
fn a_direction_is_read_from_angbase_in_angdir_s_sense() {
    let north_clockwise = Units {
        angle_base: FRAC_PI_2,
        clockwise: true,
        ..Units::default()
    };
    let read = |t: &str, k| north_clockwise.parse_angle(t, k);
    assert!(close(read("90", AngleKind::Direction), 0.0), "90 is East");
    assert!(
        close(read("180", AngleKind::Direction), -FRAC_PI_2),
        "South"
    );
    assert!(
        close(read("90", AngleKind::Size), FRAC_PI_2),
        "a size as it is"
    );
    assert!(
        close(read("N", AngleKind::Direction), FRAC_PI_2),
        "absolute"
    );
    assert!(close(read("N45E", AngleKind::Direction), PI / 4.0));
}

#[test]
fn every_direction_written_is_read_back() {
    let kinds = [
        AngleType::DecimalDegrees,
        AngleType::DegMinSec,
        AngleType::Grads,
        AngleType::Radians,
        AngleType::Surveyor,
    ];
    for kind in kinds {
        for (base, clockwise) in [(0.0, false), (FRAC_PI_2, true), (1.0, false)] {
            let u = Units {
                angle: kind,
                angle_precision: 8,
                angle_base: base,
                clockwise,
                unit_mode: 1,
                ..Units::default()
            };
            for degrees in [0.0, 12.5, 45.0, 90.0, 133.25, 200.0, 315.75] {
                let radians = f64::to_radians(degrees);
                let text = u.angle_text(radians, AngleKind::Direction, Precision::Drawing);
                let read = u.parse_angle(&text, AngleKind::Direction).unwrap();
                let off = (read - radians).rem_euclid(TAU);
                assert!(
                    off.min(TAU - off) < 1e-6,
                    "{kind:?} {degrees}: {text} read as {}",
                    read.to_degrees()
                );
            }
        }
    }
}
