//! The generator's angular dimensions (ADR 0059 delivery 6a), checked
//! against the blocks AutoCAD stored for the same points in public AutoCAD
//! DXF drawings (listed in ADR 0059 D8). Where something ends at a text,
//! it ends a little apart from AutoCAD's: our letters are not as wide as
//! AutoCAD's font's, so those ends are checked to a fraction of the
//! text's height. AutoCAD 2018 writes an arrow's two back corners in one
//! order, earlier releases in the other: the same triangle, checked as a
//! set.

use acadrust::entities::{Arc, Dimension, DimensionAngular2Ln, DimensionAngular3Pt, Solid};
use acadrust::types::Vector3;
use acadrust::{CadDocument, EntityType};

use super::generate;
use crate::Document;

fn v(x: f64, y: f64) -> Vector3 {
    Vector3::new(x, y, 0.0)
}

fn near(a: Vector3, b: (f64, f64), tolerance: f64) -> bool {
    (a.x - b.0).abs() < tolerance && (a.y - b.1).abs() < tolerance
}

/// A three-point angle: vertex, first and second points, a point on the
/// arc.
fn three(vertex: Vector3, p1: Vector3, p2: Vector3, arc: Vector3, style: &str) -> Dimension {
    let mut d = DimensionAngular3Pt {
        angle_vertex: vertex,
        first_point: p1,
        second_point: p2,
        definition_point: arc,
        ..DimensionAngular3Pt::default()
    };
    d.base.definition_point = arc;
    d.base.style_name = style.into();
    Dimension::Angular3Pt(d)
}

/// A two-line angle: the first line, the second line, a point on the arc.
fn two(a: [Vector3; 2], b: [Vector3; 2], arc: Vector3, style: &str) -> Dimension {
    let mut d = DimensionAngular2Ln {
        first_point: a[0],
        second_point: a[1],
        angle_vertex: b[0],
        definition_point: b[1],
        dimension_arc: arc,
        ..DimensionAngular2Ln::default()
    };
    d.base.definition_point = b[1];
    d.base.style_name = style.into();
    Dimension::Angular2Ln(d)
}

fn placed(mut dim: Dimension, text: Vector3) -> Dimension {
    let base = dim.base_mut();
    base.text_middle_point = text;
    base.text_user_positioned = true;
    dim
}

fn lines(parts: &[EntityType]) -> Vec<(Vector3, Vector3)> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Line(l) => Some((l.start, l.end)),
            _ => None,
        })
        .collect()
}

fn arcs(parts: &[EntityType]) -> Vec<&Arc> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Arc(a) => Some(a),
            _ => None,
        })
        .collect()
}

fn solids(parts: &[EntityType]) -> Vec<&Solid> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Solid(s) => Some(s),
            _ => None,
        })
        .collect()
}

fn text(parts: &[EntityType]) -> &acadrust::MText {
    let texts: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::MText(m) => Some(m.as_ref()),
            _ => None,
        })
        .collect();
    assert_eq!(texts.len(), 1);
    texts[0]
}

fn points(parts: &[EntityType]) -> Vec<Vector3> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Point(p) => {
                assert_eq!(p.common.layer, "Defpoints");
                Some(p.location)
            }
            _ => None,
        })
        .collect()
}

/// The line from `a` to `b`, either way, to `tolerance`.
fn line(parts: &[EntityType], a: (f64, f64), b: (f64, f64), tolerance: f64) -> bool {
    lines(parts).iter().any(|&(s, e)| {
        (near(s, a, tolerance) && near(e, b, tolerance))
            || (near(s, b, tolerance) && near(e, a, tolerance))
    })
}

/// An arc centred at `c` of radius `r`, from `from`° to `to`°.
fn arc(parts: &[EntityType], c: (f64, f64), r: f64, from: f64, to: f64, tolerance: f64) -> bool {
    let same = |a: f64, b: f64| {
        let d = (a - b).rem_euclid(360.0);
        d.min(360.0 - d) < tolerance
    };
    arcs(parts).iter().any(|a| {
        near(a.center, c, 2e-4)
            && (a.radius - r).abs() < 1e-4
            && same(a.start_angle.to_degrees(), from)
            && same(a.end_angle.to_degrees(), to)
    })
}

/// A SOLID arrow with these corners, its back two either way.
fn arrow(parts: &[EntityType], back: [(f64, f64); 2], tip: (f64, f64)) -> bool {
    let t = 2e-4;
    solids(parts).iter().any(|s| {
        let (a, b) = (s.first_corner, s.second_corner);
        near(s.third_corner, tip, t)
            && near(s.fourth_corner, tip, t)
            && ((near(a, back[0], t) && near(b, back[1], t))
                || (near(a, back[1], t) && near(b, back[0], t)))
    })
}

fn same_points(parts: &[EntityType], expected: &[(f64, f64)]) {
    let found = points(parts);
    assert_eq!(found.len(), expected.len());
    for (p, e) in found.iter().zip(expected) {
        assert!(near(*p, *e, 2e-4), "{p:?} is not {e:?}");
    }
}

/// The angle `m` is turned to, in degrees from 0 to 360.
fn turned(m: &acadrust::MText) -> f64 {
    m.rotation.to_degrees().rem_euclid(360.0)
}

#[test]
fn an_iso25_three_point_angle_is_autocads_block() {
    // AutoCAD 2018's ISO-25 *D9: extension lines from both points, the
    // arc between the arrows' tails, the aligned text above its middle.
    let doc = Document::new();
    let dim = three(
        v(152.4, 68.9),
        v(163.65, 68.9),
        v(143.595_658_235_410_3, 75.903_289_662_173_22),
        v(163.609_579_069_691_9, 80.991_126_377_650_86),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(lines(&parts).len(), 2);
    assert!(line(&parts, (164.2750, 68.9), (170.1379, 68.9), 2e-4));
    assert!(line(&parts, (143.1065, 76.2924), (138.5182, 79.9421), 2e-4));
    assert_eq!(arcs(&parts).len(), 1);
    assert!(arc(&parts, (152.4, 68.9), 16.4879, 8.6959, 132.8041, 1e-3));
    assert_eq!(solids(&parts).len(), 2);
    assert!(arrow(
        &parts,
        [(169.1138, 71.4244), (168.2829, 71.3612)],
        (168.8879, 68.9)
    ));
    assert!(arrow(
        &parts,
        [(141.5021, 80.7135), (140.8911, 81.2802)],
        (139.4965, 79.1639)
    ));
    let t = text(&parts);
    assert_eq!(t.value, "142\u{b0}");
    assert!(near(t.insertion_point, (158.4541, 86.2362), 2e-4));
    assert!((turned(t) - 340.750).abs() < 1e-3);
    same_points(
        &parts,
        &[
            (152.4, 68.9),
            (163.65, 68.9),
            (143.5957, 75.9033),
            (163.6096, 80.9911),
        ],
    );
}

#[test]
fn a_three_point_angle_runs_counterclockwise_through_its_arc_point() {
    // *D10: the second point is where the arc starts, so it is the first
    // definition point after the vertex.
    let doc = Document::new();
    let dim = three(
        v(226.8, 24.7),
        v(217.544_036_655_022, 28.068_923_055_877_49),
        v(229.555_595_027_872_3, 34.156_701_118_379_8),
        v(222.797_247_994_949, 42.750_982_698_625_01),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(arc(&parts, (226.8, 24.7), 18.4895, 81.5074, 152.2468, 1e-3));
    assert!(line(&parts, (229.7304, 34.7567), (232.3222, 43.6513), 2e-4));
    assert!(line(&parts, (216.9567, 28.2827), (208.2510, 31.4513), 2e-4));
    let t = text(&parts);
    assert_eq!(t.value, "86\u{b0}");
    assert!(near(t.insertion_point, (217.5937, 42.8647), 2e-4));
    same_points(
        &parts,
        &[
            (226.8, 24.7),
            (229.5556, 34.1567),
            (217.5440, 28.0689),
            (222.7972, 42.7510),
        ],
    );
    // *D13: across 0°, its text read upwards.
    let dim = three(
        v(196.4, 108.7),
        v(233.9, 121.4),
        v(229.6, 101.3),
        v(221.634_114_833_485_4, 107.756_894_189_146_3),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(arc(
        &parts,
        (196.4, 108.7),
        25.2517,
        353.1094,
        13.0347,
        1e-3
    ));
    assert!(arrow(
        &parts,
        [(221.8800, 105.6001), (221.0587, 105.7409)],
        (221.0469, 103.2064)
    ));
    let t = text(&parts);
    assert_eq!(t.value, "31\u{b0}");
    assert!(near(t.insertion_point, (223.4877, 110.1538), 2e-4));
    assert!((turned(t) - 273.072).abs() < 1e-3);
}

#[test]
fn an_iso25_two_line_angle_is_autocads_block() {
    // AutoCAD 2018's ISO-25 *D4: the arc meets both lines, so no
    // extension lines.
    let doc = Document::new();
    let dim = two(
        [v(108.5, 9.6), v(149.3, 9.6)],
        [v(104.2, 9.6), v(141.8, 36.3)],
        v(131.710_887_864_523_3, 15.343_783_500_936_09),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(lines(&parts).is_empty());
    assert_eq!(arcs(&parts).len(), 1);
    assert!(arc(&parts, (104.2, 9.6), 28.1041, 5.0984, 30.2804, 1e-3));
    assert!(arrow(
        &parts,
        [(132.6092, 12.1161), (131.7766, 12.0790)],
        (132.3041, 9.6)
    ));
    assert!(arrow(
        &parts,
        [(128.1197, 23.5451), (128.8199, 23.9969)],
        (127.1144, 25.8717)
    ));
    let t = text(&parts);
    assert_eq!(t.value, "35\u{b0}");
    assert!(near(t.insertion_point, (132.7616, 18.7094), 2e-4));
    same_points(
        &parts,
        &[
            (131.7109, 15.3438),
            (104.2, 9.6),
            (108.5, 9.6),
            (149.3, 9.6),
            (141.8, 36.3),
        ],
    );
}

#[test]
fn a_two_line_angle_extends_lines_the_arc_does_not_meet() {
    // A drawing's ISO-25 *D5 (AutoCAD 2018): both lines end short of the
    // arc, the vertex where they meet.
    let doc = Document::new();
    let dim = two(
        [v(495.580_4, 14.340_6), v(501.280_1, 37.139_4)],
        [v(495.580_4, 14.340_6), v(512.679_5, 8.640_9)],
        v(528.647_5, 21.993_7),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(line(&parts, (513.2724, 8.4432), (528.9657, 3.2122), 2e-4));
    assert!(line(&parts, (501.4317, 37.7457), (504.1155, 48.4810), 2e-4));
    assert!(arc(
        &parts,
        (495.5804, 14.3406),
        33.9412,
        345.7862,
        71.7426,
        1e-3
    ));
    assert_eq!(text(&parts).value, "94\u{b0}");
}

/// A drawing whose Standard style is AutoCAD's imperial one (a DXF
/// style's values when it leaves them out), changed by `f`.
fn standard(f: impl FnOnce(&mut acadrust::tables::DimStyle)) -> CadDocument {
    let mut cad = Document::new().cad().clone();
    let s = cad.dim_styles.get_mut("Standard").unwrap();
    s.dimasz = 0.18;
    s.dimtxt = 0.18;
    s.dimexo = 0.0625;
    s.dimexe = 0.18;
    s.dimgap = 0.09;
    s.dimtad = 0;
    s.dimtih = true;
    s.dimtoh = true;
    s.dimtofl = false;
    s.dimdec = 4;
    s.dimadec = 0;
    s.dimdsep = i16::from(b'.');
    f(s);
    cad
}

#[test]
fn a_line_behind_the_vertex_is_extended_from_the_vertex() {
    // *D7 (AutoCAD 2010): the second line lies on the far side of the
    // vertex, so its extension line starts there; the arc is broken
    // round the text centred on it.
    // Its drawing's Standard: small text centred on the arc, kept
    // horizontal.
    let cad = standard(|s| {
        s.dimasz = 1.0;
        s.dimtxt = 0.5;
    });
    let dim = two(
        [
            v(350.915_217_868_769, 165.345_645_961_066_3),
            v(347.107_018_246_146_7, 166.731_717_269_844_6),
        ],
        [
            v(362.275_481_277_882_8, 165.078_031_965_803_7),
            v(352.432_932_254_776_6, 165.078_031_965_803_7),
        ],
        v(342.504_235_061_608_5, 167.245_732_139_726_8),
        "Standard",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    assert!(line(
        &parts,
        (347.0483, 166.7531),
        (342.6486, 168.3545),
        2e-4
    ));
    assert!(line(
        &parts,
        (351.5880, 165.0780),
        (342.0709, 165.0780),
        2e-4
    ));
    let t = text(&parts);
    assert_eq!(t.value, "20\u{b0}");
    assert!(near(t.insertion_point, (342.3937, 166.7103), 2e-4));
    assert!(turned(t).abs() < 1e-9);
    // Two pieces from the arrows' tails, apart round the text's middle.
    let pieces = arcs(&parts);
    assert_eq!(pieces.len(), 2);
    assert!((pieces[0].start_angle.to_degrees() - 166.0984).abs() < 1e-3);
    assert!((pieces[1].end_angle.to_degrees() - 173.9016).abs() < 1e-3);
    let middle = (pieces[0].end_angle + pieces[1].start_angle).to_degrees() / 2.0;
    assert!((middle - 170.0).abs() < 1e-6);
    // AutoCAD's gap is 4.3°, ours as wide as our letters.
    let gap = (pieces[1].start_angle - pieces[0].end_angle).to_degrees();
    assert!((gap - 4.3153).abs() < 1.5, "{gap}");
    assert!(arrow(
        &parts,
        [(342.6856, 167.2877), (342.3668, 167.3849)],
        (342.8177, 168.2929)
    ));
}

#[test]
fn a_text_that_does_not_fit_goes_past_the_second_point_on_a_landing() {
    // A drawing's STANDARD *D5 (AutoCAD 2013): the arrows fit, the text
    // beside them does not, so it goes past the second point's end, the
    // arc running on an arrow's chord, then a landing an arrow long to
    // the horizontal text (DIMTOH).
    let cad = standard(|s| {
        s.dimasz = 2.5;
        s.dimtxt = 2.5;
        s.dimgap = 1.0;
        s.dimexo = 0.5;
        s.dimexe = 0.0;
        s.dimtih = false;
        s.dimdec = 1;
    });
    let dim = three(
        v(322.103_598, 201.370_707),
        v(329.9893, 209.256_408),
        v(332.234_274, 201.370_707),
        v(332.145_326, 207.168_301),
        "Standard",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    assert!(line(
        &parts,
        (333.4293, 198.8853),
        (335.9293, 198.8853),
        2e-4
    ));
    assert!(line(
        &parts,
        (332.7343, 201.3707),
        (333.6988, 201.3707),
        2e-4
    ));
    // Its offset passes the arc, and AutoCAD draws it back.
    assert!(line(
        &parts,
        (330.3429, 209.6100),
        (330.3026, 209.5697),
        2e-4
    ));
    assert_eq!(arcs(&parts).len(), 2);
    assert!(arc(
        &parts,
        (322.1036, 201.3707),
        11.5952,
        347.6226,
        0.0,
        1e-3
    ));
    assert!(arc(
        &parts,
        (322.1036, 201.3707),
        11.5952,
        12.3774,
        32.6226,
        1e-3
    ));
    assert!(arrow(
        &parts,
        [(333.0150, 203.8112), (333.8435, 203.9011)],
        (333.6988, 201.3707)
    ));
    let t = text(&parts);
    assert_eq!(t.value, "45\u{b0}");
    assert!(turned(t).abs() < 1e-9);
    assert!((t.insertion_point.y - 198.8853).abs() < 2e-4);
    // A gap past the landing: AutoCAD's letters are wider.
    assert!((t.insertion_point.x - 339.8459).abs() < 0.2 * 2.5);
}

#[test]
fn arrows_that_do_not_fit_go_outside_pointing_in() {
    // A drawing's ISO-25 *D47 (AutoCAD 2010), DIMSCALE 0.98: the arrows'
    // chords take more than the angle, so they go outside, the arc
    // running on an arrow's chord past them and inside too (DIMTOFL).
    let mut cad = Document::new().cad().clone();
    let s = cad.dim_styles.get_mut("ISO-25").unwrap();
    s.dimscale = 0.983_434_343_434_343_5;
    s.dimadec = 3;
    s.dimazin = 2;
    let dim = placed(
        three(
            v(-17.307_272_407_794, 35.657_618_616_026_77),
            v(-20.645_281_735_412_38, 36.710_088_914_291_58),
            v(-19.782_146_141_946_54, 33.182_744_881_874_1),
            v(-21.849_574_527_927_7, 35.393_059_644_484_09),
            "ISO-25",
        ),
        v(-21.726_878_825_443_77, 34.576_147_805_942_76),
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    let c = (-17.3073, 35.6576);
    assert_eq!(arcs(&parts).len(), 3);
    assert!(arc(&parts, c, 4.55, 99.8015, 131.1507, 1e-3));
    assert!(arc(&parts, c, 4.55, 256.3493, 287.6985, 1e-3));
    assert!(arc(&parts, c, 4.55, 162.5, 225.0, 1e-3));
    assert!(arrow(
        &parts,
        [(-20.6443, 39.3079), (-19.9584, 38.8595)],
        (-21.6467, 37.0258)
    ));
    assert!(arrow(
        &parts,
        [(-18.1804, 31.5934), (-18.5818, 30.8789)],
        (-20.5246, 32.4403)
    ));
    assert!(line(&parts, (-21.2315, 36.8949), (-22.8191, 37.3955), 2e-4));
    assert!(line(&parts, (-20.2168, 32.7481), (-21.3938, 31.5710), 2e-4));
    assert_eq!(text(&parts).value, "62,5\u{b0}");
}

#[test]
fn a_text_put_inside_sends_out_arrows_that_do_not_fit_beside_it() {
    // A drawing's Standard *D50 (AutoCAD 2018), its text horizontal
    // (DIMTIH) where the user put it: it crosses the arc, so the arrows
    // no longer fit beside it and go outside.
    let cad = standard(|s| {
        s.dimasz = 5.0;
        s.dimtxt = 5.0;
        s.dimgap = 2.5;
        s.dimexo = 1.4;
        s.dimexe = 1.4;
        s.dimtad = 2;
        s.dimtoh = false;
        s.dimadec = 2;
    });
    let dim = placed(
        three(
            v(323.754_094, -698.195_698),
            v(323.754_094, -734.000_488),
            v(354.761_933, -716.098_082),
            v(333.892_098_374_358_8, -726.049_635_961_579_3),
            "Standard",
        ),
        v(338.574_865, -723.866_026),
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    let c = (323.7541, -698.1957);
    assert_eq!(arcs(&parts).len(), 2);
    assert!(arc(&parts, c, 29.6415, 250.6475, 260.3237, 1e-3));
    assert!(arc(&parts, c, 29.6415, 339.6763, 349.3525, 1e-3));
    assert!(line(
        &parts,
        (323.7541, -732.6005),
        (323.7541, -726.4372),
        2e-4
    ));
    assert!(line(
        &parts,
        (353.5495, -715.3981),
        (348.2120, -712.3165),
        2e-4
    ));
    assert_eq!(text(&parts).value, "60.00\u{b0}");
}

#[test]
fn a_dimensions_own_overrides_set_its_angle_units() {
    use acadrust::xdata::{ExtendedDataRecord, XDataValue};
    let doc = Document::new();
    let turn = |degrees: f64| {
        let (sin, cos) = degrees.to_radians().sin_cos();
        v(10.0 * cos, 10.0 * sin)
    };
    let mut dim = three(v(0.0, 0.0), turn(0.0), turn(45.5), turn(20.0), "ISO-25");
    // As AutoCAD stores DIMAUNIT, DIMADEC and DIMAZIN in DSTYLE.
    let mut record = ExtendedDataRecord::new("ACAD");
    for value in [
        XDataValue::String("DSTYLE".into()),
        XDataValue::ControlString("{".into()),
        XDataValue::Integer16(275),
        XDataValue::Integer16(1),
        XDataValue::Integer16(179),
        XDataValue::Integer16(2),
        XDataValue::Integer16(79),
        XDataValue::Integer16(0),
        XDataValue::ControlString("}".into()),
    ] {
        record.add_value(value);
    }
    dim.base_mut().common.extended_data.add_record(record);
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "45\u{b0}30'");
}

#[test]
fn lines_that_make_no_angle_draw_nothing() {
    let doc = Document::new();
    // Parallel lines meet nowhere.
    let dim = two(
        [v(0.0, 0.0), v(10.0, 0.0)],
        [v(0.0, 5.0), v(10.0, 5.0)],
        v(5.0, 2.0),
        "ISO-25",
    );
    assert!(generate(doc.cad(), &dim, "0").is_none());
    // A point on the vertex points nowhere.
    let dim = three(
        v(0.0, 0.0),
        v(0.0, 0.0),
        v(0.0, 10.0),
        v(5.0, 5.0),
        "ISO-25",
    );
    assert!(generate(doc.cad(), &dim, "0").is_none());
    // The arc through the vertex has no radius.
    let dim = three(
        v(0.0, 0.0),
        v(10.0, 0.0),
        v(0.0, 10.0),
        v(0.0, 0.0),
        "ISO-25",
    );
    assert!(generate(doc.cad(), &dim, "0").is_none());
}

#[test]
fn an_angle_past_a_half_turn_is_measured_through_its_arc_point() {
    let doc = Document::new();
    // The arc's point below: the 270° side.
    let dim = three(
        v(0.0, 0.0),
        v(10.0, 0.0),
        v(0.0, 10.0),
        v(-10.0, -10.0),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "270\u{b0}");
    let r = 200f64.sqrt();
    let pieces = arcs(&parts);
    assert_eq!(pieces.len(), 1);
    // From the second point round to the first.
    assert!((pieces[0].start_angle.to_degrees() - 90.0).abs() < 15.0);
    assert!((pieces[0].end_angle.to_degrees() - 360.0).abs() < 15.0);
    assert!((pieces[0].radius - r).abs() < 1e-12);
}

#[test]
fn an_angle_drawn_is_stored_in_radians_its_text_where_it_is_drawn() {
    let mut doc = Document::new();
    let dim = three(
        v(0.0, 0.0),
        v(10.0, 0.0),
        v(0.0, 10.0),
        v(6.0, 6.0),
        "ISO-25",
    );
    let h = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(h.value());
    assert!(doc.write_dimension_block(h).unwrap());
    let EntityType::Dimension(kept) = doc.cad().get_entity(h).unwrap() else {
        panic!("a dimension");
    };
    let base = kept.base();
    assert!((base.actual_measurement - std::f64::consts::FRAC_PI_2).abs() < 1e-12);
    let parts: Vec<_> = doc.cad().entities_in_block(&base.block_name).collect();
    let EntityType::MText(m) = parts
        .iter()
        .find(|e| matches!(e, EntityType::MText(_)))
        .unwrap()
    else {
        unreachable!()
    };
    assert!(near(
        base.text_middle_point,
        (m.insertion_point.x, m.insertion_point.y),
        1e-12
    ));
    // One the user put keeps its place.
    let dim = placed(
        three(
            v(0.0, 0.0),
            v(10.0, 0.0),
            v(0.0, 10.0),
            v(6.0, 6.0),
            "ISO-25",
        ),
        v(9.0, 9.0),
    );
    let h = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(h.value());
    assert!(doc.write_dimension_block(h).unwrap());
    let EntityType::Dimension(kept) = doc.cad().get_entity(h).unwrap() else {
        panic!("a dimension");
    };
    assert!(near(kept.base().text_middle_point, (9.0, 9.0), 1e-12));
}

#[test]
fn an_angle_moved_and_mirrored_is_made_again_where_it_goes() {
    use arq_geometry::{Line as Axis, Point2, Transform2, Vector2};
    let p = |x: f64, y: f64| Point2::new(x, y).unwrap();
    let mut doc = Document::new();
    let dim = two(
        [v(0.0, 0.0), v(10.0, 0.0)],
        [v(0.0, 0.0), v(0.0, 10.0)],
        v(6.0, 6.0),
        "ISO-25",
    );
    let h = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(h.value());
    doc.write_dimension_block(h).unwrap();
    doc.transform_entity(
        h.value(),
        Transform2::translation(Vector2::new(5.0, 1.0).unwrap()),
    )
    .unwrap();
    let block = |doc: &Document| {
        let EntityType::Dimension(d) = doc.cad().get_entity(h).unwrap() else {
            panic!("a dimension");
        };
        let name = d.base().block_name.clone();
        doc.cad()
            .entities_in_block(&name)
            .cloned()
            .collect::<Vec<_>>()
    };
    let parts = block(&doc);
    let r = 72f64.sqrt();
    let d = 2.0 * (2.5 / (2.0 * r)).asin().to_degrees();
    assert!(arc(&parts, (5.0, 1.0), r, d, 90.0 - d, 1e-9));
    assert_eq!(text(&parts).value, "90\u{b0}");
    // Mirrored in x = 5: the same quarter, now to the left.
    let axis = Axis::new(p(5.0, 0.0), p(5.0, 10.0)).unwrap();
    doc.transform_entity(h.value(), Transform2::mirror(axis))
        .unwrap();
    let parts = block(&doc);
    assert!(arc(&parts, (5.0, 1.0), r, 90.0 + d, 180.0 - d, 1e-9));
    assert_eq!(text(&parts).value, "90\u{b0}");
}
