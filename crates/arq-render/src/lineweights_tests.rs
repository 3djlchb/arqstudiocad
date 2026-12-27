//! Widths in pixels (ADR 0047 D3).

use arq_core::Lineweight;

use super::*;

fn px(hundredths: u16) -> u32 {
    LineweightDisplay::default().pixels(Lineweight::Hundredths(hundredths))
}

#[test]
fn autocads_lineweights_at_100_percent_as_the_records_table() {
    let rows: [(&[u16], u32); 7] = [
        (&[0, 5, 9, 13, 15, 18, 20, 25, 30, 35], 1),
        (&[40, 50, 53, 60], 2),
        (&[70, 80, 90], 3),
        (&[100, 106], 4),
        (&[120, 140], 5),
        (&[158], 6),
        (&[200, 211], 8),
    ];
    for (values, pixels) in rows {
        for &value in values {
            assert_eq!(px(value), pixels, "{value} hundredths of a millimetre");
        }
    }
}

#[test]
fn the_default_the_display_scale_and_the_pixel_ratio() {
    let at = |default_mm, scale, pixel_ratio| LineweightDisplay {
        default_mm,
        scale,
        pixel_ratio,
        paper: false,
    };
    assert_eq!(at(0.25, 1.0, 1.0).pixels(Lineweight::Default), 1);
    assert_eq!(at(0.50, 1.0, 1.0).pixels(Lineweight::Default), 2);
    let half = Lineweight::Hundredths(50);
    assert_eq!(at(0.25, 2.0, 1.0).pixels(half), 4, "200 %");
    assert_eq!(at(0.25, 0.25, 1.0).pixels(half), 1, "25 %: never below one");
    assert_eq!(at(0.25, 1.0, 2.0).pixels(half), 4, "a screen of ratio 2");
    // Not shown: one pixel, whatever the lineweight.
    assert_eq!(stroke_pixels(None, Lineweight::Hundredths(211)), 1);
    assert_eq!(
        stroke_pixels(Some(at(0.25, 1.0, 1.0)), Lineweight::Hundredths(211)),
        8
    );
    // A broken setting never draws something huge or nothing.
    assert_eq!(at(f64::NAN, 1.0, 1.0).pixels(Lineweight::Default), 1);
    assert_eq!(at(0.25, 1e9, 1.0).pixels(half), 255);
}
