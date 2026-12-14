use super::{dimension_text, measurement_text};
use crate::dimension_style::{DimensionStyle, iso25};

fn style(f: impl FnOnce(&mut acadrust::tables::DimStyle)) -> DimensionStyle {
    let mut cad = acadrust::CadDocument::new();
    let mut s = iso25();
    f(&mut s);
    cad.dim_styles.add_or_replace(s);
    DimensionStyle::resolve(&cad, "ISO-25", &[])
}

#[test]
fn iso25_writes_two_decimals_with_a_comma_and_no_trailing_zeros() {
    let s = style(|_| {});
    assert_eq!(measurement_text(277.8675, &s), "277,87");
    assert_eq!(measurement_text(449.5991, &s), "449,6");
    assert_eq!(measurement_text(100.0, &s), "100");
    assert_eq!(measurement_text(0.5, &s), "0,5");
}

#[test]
fn dimzin_leaves_out_leading_and_keeps_trailing_zeros_as_asked() {
    let s = style(|s| {
        s.dimzin = 4;
        s.dimdsep = i16::from(b'.');
    });
    assert_eq!(measurement_text(0.5, &s), ".50");
    assert_eq!(measurement_text(-0.25, &s), "-.25");
    let s = style(|s| s.dimzin = 0);
    assert_eq!(measurement_text(100.0, &s), "100,00");
}

#[test]
fn rounding_comes_before_the_decimals() {
    let s = style(|s| s.dimrnd = 0.5);
    assert_eq!(measurement_text(12.74, &s), "12,5");
    assert_eq!(measurement_text(12.76, &s), "13");
}

#[test]
fn feet_and_inches_leave_out_their_zeros_as_dimzin_says() {
    let arch = |zin: i16| {
        style(move |s| {
            s.dimlunit = 4;
            s.dimdec = 4;
            s.dimzin = zin;
        })
    };
    // 0: no zero feet, no zero inches.
    assert_eq!(measurement_text(3.5, &arch(0)), "3 1/2\"");
    assert_eq!(measurement_text(12.0, &arch(0)), "1'");
    // 1: both kept.
    assert_eq!(measurement_text(3.5, &arch(1)), "0'-3 1/2\"");
    assert_eq!(measurement_text(12.0, &arch(1)), "1'-0\"");
    // 2: zero feet kept, zero inches not; 3: the other way round.
    assert_eq!(measurement_text(12.0, &arch(2)), "1'");
    assert_eq!(measurement_text(3.5, &arch(2)), "0'-3 1/2\"");
    assert_eq!(measurement_text(12.0, &arch(3)), "1'-0\"");
    assert_eq!(measurement_text(3.5, &arch(3)), "3 1/2\"");
}

#[test]
fn dimpost_surrounds_or_follows_the_measurement() {
    let s = style(|s| s.dimpost = "L=<> mm".into());
    assert_eq!(measurement_text(10.0, &s), "L=10 mm");
    let s = style(|s| s.dimpost = "m".into());
    assert_eq!(measurement_text(10.0, &s), "10m");
}

#[test]
fn a_user_text_replaces_or_wraps_the_measurement() {
    let s = style(|_| {});
    assert_eq!(dimension_text(None, 10.0, &s).as_deref(), Some("10"));
    assert_eq!(dimension_text(Some(""), 10.0, &s).as_deref(), Some("10"));
    assert_eq!(
        dimension_text(Some("<> typ."), 10.0, &s).as_deref(),
        Some("10 typ.")
    );
    assert_eq!(dimension_text(Some("EQ"), 10.0, &s).as_deref(), Some("EQ"));
    assert_eq!(dimension_text(Some(" "), 10.0, &s), None);
}
