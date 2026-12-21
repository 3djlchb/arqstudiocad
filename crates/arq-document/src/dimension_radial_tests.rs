//! The generator's radius and diameter dimensions (ADR 0059 delivery 5a),
//! checked against the blocks AutoCAD stored for the same points in public
//! AutoCAD DXF drawings (listed in ADR 0059 D8). Where a line ends at a
//! text, it ends a little apart from AutoCAD's: our letters are not as
//! wide as AutoCAD's font's, so those ends are checked to a fraction of the
//! text's height.

use acadrust::entities::{Dimension, DimensionDiameter, DimensionRadius, Solid};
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

fn radius(center: Vector3, tip: Vector3, text: Vector3, style: &str) -> Dimension {
    let mut d = DimensionRadius::new(center, tip);
    d.base.definition_point = tip;
    d.base.text_middle_point = text;
    d.base.style_name = style.into();
    Dimension::Radius(d)
}

fn diameter(tip: Vector3, far: Vector3, text: Vector3, style: &str) -> Dimension {
    let mut d = DimensionDiameter::new(tip, far);
    d.base.text_middle_point = text;
    d.base.style_name = style.into();
    Dimension::Diameter(d)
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

/// A line starting exactly at `a` and ending within `tolerance` of `b`.
fn line_from(parts: &[EntityType], a: (f64, f64), b: (f64, f64), tolerance: f64) -> bool {
    lines(parts).iter().any(|&(s, e)| {
        (near(s, a, 2e-4) && near(e, b, tolerance)) || (near(e, a, 2e-4) && near(s, b, tolerance))
    })
}

/// A Standard style as the drawing that holds these dimensions has it.
fn standard(asz: f64, txt: f64, decimals: i16) -> CadDocument {
    let mut cad = Document::new().cad().clone();
    let s = cad.dim_styles.get_mut("Standard").unwrap();
    s.dimasz = asz;
    s.dimtxt = txt;
    s.dimgap = 0.09;
    s.dimcen = 0.09;
    s.dimtad = 0;
    s.dimtih = true;
    s.dimtoh = true;
    s.dimtofl = false;
    s.dimdec = decimals;
    s.dimzin = 0;
    cad
}

#[test]
fn an_iso25_radius_outside_runs_along_from_the_center() {
    // AutoCAD 2018's ISO-25 *D10: the line from the center inside
    // (DIMTOFL), the arrow outside pointing in, the line on under the
    // aligned text above it, and no center mark.
    let doc = Document::new();
    let dim = radius(
        v(569.6765, 25.7400),
        v(577.7371, 33.8006),
        v(583.3485, 42.4206),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(line(&parts, (569.6765, 25.7400), (577.7371, 33.8006), 2e-4));
    assert!(line_from(
        &parts,
        (579.5049, 35.5683),
        (588.4329, 44.4964),
        1.0
    ));
    assert_eq!(lines(&parts).len(), 2, "no center mark");
    let arrows = solids(&parts);
    assert_eq!(arrows.len(), 1);
    assert!(near(arrows[0].third_corner, (577.7371, 33.8006), 2e-4));
    let mut corners = [arrows[0].first_corner, arrows[0].second_corner];
    corners.sort_by(|a, b| a.x.total_cmp(&b.x));
    assert!(near(corners[0], (579.2102, 35.8630), 2e-4));
    assert!(near(corners[1], (579.7995, 35.2737), 2e-4));
    let t = text(&parts);
    assert_eq!(t.value, "R11,4");
    assert!((t.rotation - std::f64::consts::FRAC_PI_4).abs() < 1e-9);
    assert!(near(t.insertion_point, (583.3485, 42.4206), 0.1));
    assert_eq!(points(&parts), [v(577.7371, 33.8006), v(569.6765, 25.7400)]);
}

#[test]
fn an_iso25_diameter_inside_runs_from_its_text_to_one_arrow() {
    // AutoCAD 2018's ISO-25 *D11: the text inside, above the line, which
    // runs under it to the arrow at the first point.
    let doc = Document::new();
    let dim = diameter(
        v(649.4723, 25.7400),
        v(603.8747, 25.7400),
        v(626.6735, 25.7400),
        "ISO-25",
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(lines(&parts).len(), 1);
    assert!(line_from(
        &parts,
        (646.9723, 25.7400),
        (621.4424, 25.7400),
        0.5
    ));
    let arrows = solids(&parts);
    assert_eq!(arrows.len(), 1);
    assert!(near(arrows[0].third_corner, (649.4723, 25.7400), 2e-4));
    assert!(near(arrows[0].first_corner, (646.9723, 26.1566), 2e-4));
    let t = text(&parts);
    assert_eq!(t.value, "\u{2205}45,6");
    assert!(t.rotation.abs() < 1e-9);
    assert!(near(t.insertion_point, (626.6735, 27.9083), 0.1));
    assert_eq!(points(&parts), [v(649.4723, 25.7400), v(603.8747, 25.7400)]);
}

#[test]
fn a_horizontal_text_outside_has_a_landing_a_leader_and_a_center_mark() {
    // A Standard style's *D12 (AutoCAD, DIMTOH on, DIMTAD 0): the
    // landing one arrow size beside the text, toward the arrow; the leader
    // to the arrow outside pointing in; DIMCEN's cross at the center.
    let cad = standard(1.0, 0.5, 0);
    let dim = radius(
        v(350.0396, 180.5915),
        v(347.6212, 182.3910),
        v(344.5240, 183.5849),
        "Standard",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    let t = text(&parts);
    assert_eq!(t.value, "R3");
    assert!(near(t.insertion_point, (344.5240, 183.5849), 2e-4));
    assert!(t.rotation.abs() < 1e-9);
    let all = lines(&parts);
    let landing = all
        .iter()
        .find(|(a, b)| (a.y - 183.5849).abs() < 2e-4 && (b.y - 183.5849).abs() < 2e-4)
        .expect("a landing");
    assert!(((landing.1.x - landing.0.x).abs() - 1.0).abs() < 1e-9);
    assert!(
        landing.0.x.min(landing.1.x) > 344.5240,
        "on the arrow's side"
    );
    // The leader, from the landing to the arrow's tail.
    assert!(line_from(
        &parts,
        (346.8190, 182.9879),
        (346.0167, 183.5849),
        0.1
    ));
    let arrows = solids(&parts);
    assert_eq!(arrows.len(), 1);
    assert!(near(arrows[0].third_corner, (347.6212, 182.3910), 2e-4));
    let mut corners = [arrows[0].first_corner, arrows[0].second_corner];
    corners.sort_by(|a, b| a.x.total_cmp(&b.x));
    assert!(near(corners[0], (346.7195, 182.8542), 2e-4));
    assert!(near(corners[1], (346.9185, 183.1217), 2e-4));
    // The center mark.
    assert!(line(
        &parts,
        (349.9496, 180.5915),
        (350.1296, 180.5915),
        2e-4
    ));
    assert!(line(
        &parts,
        (350.0396, 180.5015),
        (350.0396, 180.6815),
        2e-4
    ));
    assert_eq!(all.len(), 4);
}

#[test]
fn a_text_inside_has_no_center_mark_and_its_arrow_points_out() {
    // A Standard style's *D13 (AutoCAD): the text inside the circle.
    let cad = standard(0.18, 0.18, 4);
    let dim = radius(
        v(46.5700, 54.1600),
        v(43.8953, 52.6140),
        v(45.6198, 53.1892),
        "Standard",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "R3.0894");
    assert_eq!(lines(&parts).len(), 2, "a landing and a leader");
    assert!(line_from(
        &parts,
        (44.0511, 52.7041),
        (44.8904, 53.1892),
        0.05
    ));
    let arrows = solids(&parts);
    let mut corners = [arrows[0].first_corner, arrows[0].second_corner];
    corners.sort_by(|a, b| a.x.total_cmp(&b.x));
    assert!(near(corners[0], (44.0361, 52.7301), 2e-4));
    assert!(near(corners[1], (44.0661, 52.6781), 2e-4));
}

#[test]
fn a_text_past_the_center_has_its_arrow_inside() {
    // A JIS drawing's *D8 (AutoCAD): the text outside, across the circle
    // from the arrow; the line through the circle from the arrow inside.
    let mut cad = Document::new().cad().clone();
    let s = cad.dim_styles.get_mut("ISO-25").unwrap();
    s.dimtofl = false;
    s.dimcen = 0.0;
    let dim = radius(
        v(114.8794, 100.5295),
        v(116.5945, 101.5582),
        v(93.9170, 87.9562),
        "ISO-25",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    let arrows = solids(&parts);
    assert_eq!(arrows.len(), 1);
    let mut corners = [arrows[0].first_corner, arrows[0].second_corner];
    corners.sort_by(|a, b| a.x.total_cmp(&b.x));
    assert!(near(corners[0], (114.2363, 100.6296), 2e-4));
    assert!(near(corners[1], (114.6649, 99.9150), 2e-4));
    // One line, from the arrow's tail past the center to under the text.
    let all = lines(&parts);
    assert_eq!(all.len(), 1);
    assert!(line_from(
        &parts,
        (114.4506, 100.2723),
        (90.4475, 85.8751),
        4.0
    ));
}

#[test]
fn a_diameters_line_through_has_both_arrows_inside_and_a_landing() {
    // A JIS drawing's *D5 (AutoCAD): DIMTOFL, DIMTOH and DIMTAD 1; the
    // line between the arrows inside, then on to a landing under the text.
    let mut cad = Document::new().cad().clone();
    let s = cad.dim_styles.get_mut("ISO-25").unwrap();
    s.dimtoh = true;
    s.dimtxt = 4.5;
    s.dimgap = 0.8;
    s.dimdec = 0;
    let dim = diameter(
        v(172.4364, 151.0824),
        v(105.0353, 91.4411),
        v(188.5468, 160.3598),
        "ISO-25",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    assert!(line(
        &parts,
        (106.9075, 93.0978),
        (170.5642, 149.4257),
        2e-4
    ));
    assert!(line(
        &parts,
        (172.4364, 151.0824),
        (182.9210, 160.3598),
        1.0
    ));
    // The landing, under the text, a gap past it toward the leader.
    let landing = lines(&parts)
        .into_iter()
        .find(|(a, b)| (a.y - 160.3598).abs() < 2e-4 && (b.y - 160.3598).abs() < 2e-4)
        .expect("a landing");
    assert!(
        near(landing.0, (182.9210, 160.3598), 1.0) || near(landing.1, (182.9210, 160.3598), 1.0)
    );
    assert!(
        near(landing.0, (193.3726, 160.3598), 1.5) || near(landing.1, (193.3726, 160.3598), 1.5)
    );
    // As long as the text and one gap, the gap on the leader's side.
    let t = text(&parts);
    let width = crate::text_layout::mtext_width(&t.value, 4.5, 1.0);
    let (left, right) = (landing.0.x.min(landing.1.x), landing.0.x.max(landing.1.x));
    assert!((right - left - width - 0.8).abs() < 1e-9);
    assert!((right - (188.5468 + width / 2.0)).abs() < 1e-9);
    assert_eq!(solids(&parts).len(), 2);
    assert_eq!(t.value, "\u{2205}90");
    assert!(t.insertion_point.y > 160.3598 + 0.8, "above its landing");
    assert_eq!(lines(&parts).len(), 3, "no center mark");
}

#[test]
fn negative_dimcen_draws_center_lines_even_backwards() {
    // A Standard drawing's *D19 (AutoCAD): DIMCEN −5 on a circle of
    // radius 2: the cross, and center lines from 10 to 7 off the center.
    let mut cad = standard(2.5, 2.5, 0);
    cad.dim_styles.get_mut("Standard").unwrap().dimcen = -5.0;
    let dim = diameter(
        v(11.1761, -176.0444),
        v(8.6139, -172.9727),
        v(55.5738, -191.5568),
        "Standard",
    );
    let parts = generate(&cad, &dim, "0").unwrap();
    let c = (9.8950, -174.5086);
    for (a, b) in [
        ((c.0 - 5.0, c.1), (c.0 + 5.0, c.1)),
        ((c.0, c.1 - 5.0), (c.0, c.1 + 5.0)),
        ((c.0 - 10.0, c.1), (c.0 - 7.0, c.1)),
        ((c.0 + 10.0, c.1), (c.0 + 7.0, c.1)),
        ((c.0, c.1 - 10.0), (c.0, c.1 - 7.0)),
        ((c.0, c.1 + 10.0), (c.0, c.1 + 7.0)),
    ] {
        assert!(line(&parts, a, b, 2e-4), "{a:?} {b:?}");
    }
}

#[test]
fn a_user_text_takes_the_prefix_where_it_says() {
    let doc = Document::new();
    let mut dim = radius(v(0.0, 0.0), v(10.0, 0.0), v(20.0, 0.0), "ISO-25");
    dim.base_mut().user_text = Some("<> TYP.".into());
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "R10 TYP.");
    dim.base_mut().user_text = Some("4 HOLES".into());
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "4 HOLES");
    dim.base_mut().user_text = Some(" ".into());
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(!parts.iter().any(|e| matches!(e, EntityType::MText(_))));
}

#[test]
fn a_tie_rounds_up_as_autocad_writes_it() {
    // AutoCAD's "R18.3" for a radius its points make 18.249999999999972.
    let mut cad = Document::new().cad().clone();
    cad.dim_styles.get_mut("ISO-25").unwrap().dimdec = 1;
    cad.dim_styles.get_mut("ISO-25").unwrap().dimdsep = i16::from(b'.');
    let center = v(101.9946, 115.8988);
    let tip = center + Vector3::new(18.249_999_999_999_97, 0.0, 0.0);
    let dim = radius(center, tip, tip + Vector3::new(10.0, 0.0, 0.0), "ISO-25");
    let parts = generate(&cad, &dim, "0").unwrap();
    assert_eq!(text(&parts).value, "R18.3");
}

#[test]
fn a_radial_dimension_drawn_with_no_block_and_moved_keeps_its_text() {
    let mut doc = Document::new();
    let dim = radius(v(0.0, 0.0), v(10.0, 0.0), v(20.0, 3.0), "ISO-25");
    let handle = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(handle.value());
    assert!(doc.write_dimension_block(handle).unwrap());
    let EntityType::Dimension(kept) = doc.cad().get_entity(handle).unwrap() else {
        panic!("a dimension");
    };
    // Where it was put, not where the text's middle is drawn.
    assert!(near(kept.base().text_middle_point, (20.0, 3.0), 1e-12));
    assert!(!kept.base().block_name.is_empty());
    assert!((kept.base().actual_measurement - 10.0).abs() < 1e-12);
}

/// The center, the arrow's point and the text's place of radius `h`.
fn radial_points(doc: &Document, h: acadrust::Handle) -> (Vector3, Vector3, Vector3, f64) {
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(h) else {
        panic!("a dimension");
    };
    let Dimension::Radius(r) = d.as_ref() else {
        panic!("a radius");
    };
    (
        r.angle_vertex,
        r.definition_point,
        r.base.text_middle_point,
        r.base.actual_measurement,
    )
}

#[test]
fn a_radius_moved_turned_scaled_and_mirrored_is_made_again_where_it_goes() {
    use arq_geometry::{Line as Axis, Point2, Transform2, Vector2};
    let p = |x: f64, y: f64| Point2::new(x, y).unwrap();
    let mut doc = Document::new();
    let dim = radius(v(0.0, 0.0), v(10.0, 0.0), v(20.0, 3.0), "ISO-25");
    let h = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(h.value());
    doc.write_dimension_block(h).unwrap();
    let close = |a: Vector3, b: (f64, f64)| near(a, b, 1e-9);
    doc.transform_entity(
        h.value(),
        Transform2::translation(Vector2::new(5.0, 1.0).unwrap()),
    )
    .unwrap();
    let (c, tip, t, _) = radial_points(&doc, h);
    assert!(close(c, (5.0, 1.0)) && close(tip, (15.0, 1.0)) && close(t, (25.0, 4.0)));
    let turn = Transform2::rotation(p(5.0, 1.0), std::f64::consts::FRAC_PI_2).unwrap();
    doc.transform_entity(h.value(), turn).unwrap();
    let (c, tip, t, _) = radial_points(&doc, h);
    assert!(close(c, (5.0, 1.0)) && close(tip, (5.0, 11.0)) && close(t, (2.0, 21.0)));
    doc.transform_entity(h.value(), Transform2::scaling(p(5.0, 1.0), 2.0).unwrap())
        .unwrap();
    let (_, tip, _, measured) = radial_points(&doc, h);
    assert!(close(tip, (5.0, 21.0)));
    assert!((measured - 20.0).abs() < 1e-9);
    let parts = generate(doc.cad(), doc_dimension(&doc, h), "0").unwrap();
    assert_eq!(text(&parts).value, "R20");
    let axis = Axis::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    doc.transform_entity(h.value(), Transform2::mirror(axis))
        .unwrap();
    let (c, tip, _, _) = radial_points(&doc, h);
    assert!(close(c, (5.0, -1.0)) && close(tip, (5.0, -21.0)));
}

fn doc_dimension(doc: &Document, h: acadrust::Handle) -> &Dimension {
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(h) else {
        panic!("a dimension");
    };
    d
}
