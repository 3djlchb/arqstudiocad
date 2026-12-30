//! How a page's operators are written (a submodule of `content`).

use std::io::Read as _;

use super::*;

fn unpacked(packed: &[u8]) -> String {
    let mut text = String::new();
    flate2::read::ZlibDecoder::new(packed)
        .read_to_string(&mut text)
        .expect("zlib");
    text
}

#[test]
fn numbers_are_short_and_exact_to_a_thousandth() {
    let mut content = Content::new();
    for value in [
        0.0, 1.0, -1.0, 0.5, 72.125, -0.05, 0.0004, -0.0004, 12.3456, 1000.1, -0.9996,
    ] {
        content.number(value);
    }
    content.op("m");
    content.part(0.333_333);
    content.op("g");
    assert_eq!(
        unpacked(&content.finish()),
        "0 1 -1 0.5 72.125 -0.05 0 0 12.346 1000.1 -1 m\n0.33333 g\n"
    );
}

#[test]
fn what_is_no_number_is_never_written() {
    let mut content = Content::new();
    for value in [f64::NAN, f64::INFINITY, -1e300] {
        content.number(value);
    }
    content.op("l");
    assert_eq!(unpacked(&content.finish()), "0 0 -1000000000 l\n");
}

#[test]
fn a_long_page_is_whole() {
    let mut content = Content::new();
    for i in 0..50_000 {
        content.point([f64::from(i), 0.25]);
        content.op("l");
    }
    let text = unpacked(&content.finish());
    assert_eq!(text.lines().count(), 50_000);
    assert_eq!(text.lines().last(), Some("49999 0.25 l"));
}
