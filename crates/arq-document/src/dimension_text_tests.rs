use super::{angle_measurement_text, angle_text, dimension_text, measurement_text};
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

#[test]
fn an_angle_is_written_in_degrees_as_autocad_writes_it() {
    // AutoCAD 2018's ISO-25 angles (ADR 0059 D8): whole degrees, and
    // 141.5000000000001° from its points shows 142°.
    let s = style(|_| {});
    assert_eq!(
        angle_measurement_text(2.469_640_891_571_978, &s),
        "142\u{b0}"
    );
    assert_eq!(
        angle_measurement_text(141.5f64.to_radians(), &s),
        "142\u{b0}"
    );
    assert_eq!(
        angle_measurement_text(0.617_476_616_860_637_2, &s),
        "35\u{b0}"
    );
    // An angle worked out from points carries their rounding: twelve
    // digits first, so it rounds as the angle it is.
    let s1 = style(|d| d.dimadec = 0);
    assert_eq!(
        angle_measurement_text((62.5 - 1e-13f64).to_radians(), &s1),
        "63\u{b0}"
    );
    // DIMADEC 3 with DIMAZIN 2, a drawing's 62,5°.
    let s = style(|d| {
        d.dimadec = 3;
        d.dimazin = 2;
    });
    assert_eq!(
        angle_measurement_text(62.5f64.to_radians(), &s),
        "62,5\u{b0}"
    );
    assert_eq!(angle_measurement_text(60f64.to_radians(), &s), "60\u{b0}");
}

#[test]
fn dimadec_and_dimazin_say_the_decimals_and_zeros_of_an_angle() {
    let s = style(|d| d.dimadec = 2);
    assert_eq!(
        angle_measurement_text(60f64.to_radians(), &s),
        "60,00\u{b0}"
    );
    // −1 takes DIMDEC's.
    let s = style(|d| {
        d.dimadec = -1;
        d.dimdec = 1;
    });
    assert_eq!(
        angle_measurement_text(35.378_8f64.to_radians(), &s),
        "35,4\u{b0}"
    );
    let s = style(|d| {
        d.dimadec = 2;
        d.dimazin = 1;
    });
    assert_eq!(angle_measurement_text(0.5f64.to_radians(), &s), ",50\u{b0}");
}

#[test]
fn dimaunit_writes_an_angle_in_its_units() {
    let s = style(|d| {
        d.dimaunit = 1;
        d.dimadec = 2;
    });
    assert_eq!(
        angle_measurement_text(45.5f64.to_radians(), &s),
        "45\u{b0}30'"
    );
    let s = style(|d| {
        d.dimaunit = 2;
        d.dimadec = 2;
    });
    assert_eq!(angle_measurement_text(60f64.to_radians(), &s), "66,67g");
    let s = style(|d| {
        d.dimaunit = 3;
        d.dimadec = 2;
    });
    assert_eq!(angle_measurement_text(60f64.to_radians(), &s), "1,05r");
}

#[test]
fn a_user_text_replaces_or_wraps_the_angle() {
    let s = style(|_| {});
    let angle = 90f64.to_radians();
    assert_eq!(angle_text(None, angle, &s).as_deref(), Some("90\u{b0}"));
    assert_eq!(
        angle_text(Some("<> typ."), angle, &s).as_deref(),
        Some("90\u{b0} typ.")
    );
    assert_eq!(
        angle_text(Some("RIGHT"), angle, &s).as_deref(),
        Some("RIGHT")
    );
    assert_eq!(angle_text(Some(" "), angle, &s), None);
}
