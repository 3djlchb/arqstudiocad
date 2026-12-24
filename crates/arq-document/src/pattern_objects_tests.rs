//! Tests of a drawing's objects as chords (a submodule of
//! `pattern_objects`).

use super::*;
use crate::PlanGeometry;
use arq_geometry::{Circle, Ellipse, Line, Spline, Tolerance};
use std::f64::consts::{FRAC_PI_2, PI};
use std::sync::Arc as Shared;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn add(doc: &mut Document, curve: Geometry2) -> EntityId {
    let layer = doc.current_layer().id();
    doc.add_entity(PlanGeometry::new(curve), layer).unwrap()
}

/// That each chord starts where the one before ends.
fn joined(chords: &[Chord]) -> bool {
    chords.windows(2).all(|w| w[0].end == w[1].start)
}

#[test]
fn a_line_is_itself_and_curves_are_shared_out() {
    let mut doc = Document::new();
    let line = add(
        &mut doc,
        Geometry2::Line(Line::new(p(1.0, 2.0), p(3.0, 5.0)).unwrap()),
    );
    assert_eq!(
        doc.chords(line, 16).unwrap(),
        [Chord::straight(p(1.0, 2.0), p(3.0, 5.0))]
    );

    let circle = Circle::new(p(5.0, 5.0), 2.0).unwrap();
    let whole = add(&mut doc, Geometry2::Circle(circle));
    let chords = doc.chords(whole, 16).unwrap();
    assert_eq!(chords.len(), 16);
    assert!(
        joined(&chords) && chords[15].end == chords[0].start,
        "closed exactly"
    );
    assert!(
        chords
            .iter()
            .all(|c| circle.contains_point(c.start, Tolerance::default()))
    );
    assert_eq!(doc.chords(whole, 1).unwrap().len(), 3, "never less");

    let quarter = Arc::new(p(0.0, 0.0), 2.0, 0.0, FRAC_PI_2).unwrap();
    let arc = add(&mut doc, Geometry2::Arc(quarter));
    let chords = doc.chords(arc, 16).unwrap();
    assert_eq!(chords.len(), 4, "a quarter of the sixteen");
    assert!(joined(&chords));
    assert_eq!(
        (chords[0].start, chords[3].end),
        (quarter.start_point(), quarter.end_point())
    );

    let half = Ellipse::new(
        p(0.0, 0.0),
        arq_geometry::Vector2::new(4.0, 0.0).unwrap(),
        0.5,
        0.0,
        PI,
    )
    .unwrap();
    let ellipse = add(&mut doc, Geometry2::Ellipse(half));
    assert_eq!(doc.chords(ellipse, 16).unwrap().len(), 8);

    let points = vec![p(0.0, 0.0), p(1.0, 3.0), p(4.0, 3.0), p(5.0, 0.0)];
    let spline = Spline::new(3, points, vec![], Spline::clamped_knots(3, 4), false).unwrap();
    let spline = add(&mut doc, Geometry2::Spline(Shared::new(spline)));
    let chords = doc.chords(spline, 16).unwrap();
    assert_eq!(chords.len(), 12);
    assert!(joined(&chords));
    assert_eq!(
        (chords[0].start, chords[11].end),
        (p(0.0, 0.0), p(5.0, 0.0))
    );
}

#[test]
fn a_polyline_keeps_its_vertices_and_its_arcs_go_their_way() {
    let mut doc = Document::new();
    // Up by a half circle to the right, then closed by a straight side.
    let vertices = [(p(0.0, 0.0), 1.0), (p(0.0, 4.0), 0.0)];
    let id = doc.add_polyline(&vertices, true).unwrap();
    let chords = doc.chords(id, 16).unwrap();
    assert_eq!(chords.len(), 9);
    assert!(joined(&chords));
    assert_eq!(chords[0].start, p(0.0, 0.0));
    assert_eq!(chords[8], Chord::straight(p(0.0, 4.0), p(0.0, 0.0)));
    assert!(chords[..8].iter().all(|c| c.curved));
    let middle = chords[3].end;
    assert!((middle.x() - 2.0).abs() < 1e-9 && (middle.y() - 2.0).abs() < 1e-9);
}

#[test]
fn a_point_is_a_dot_and_other_things_are_refused() {
    let mut doc = Document::new();
    let line = add(
        &mut doc,
        Geometry2::Line(Line::new(p(0.0, 0.0), p(8.0, 0.0)).unwrap()),
    );
    let mark = doc.divide_entity(line, 2, &crate::MarkWith::Point).unwrap()[0];
    assert_eq!(
        doc.chords(mark, 16).unwrap(),
        [Chord::straight(p(4.0, 0.0), p(4.0, 0.0))]
    );
    let text = doc
        .cad_mut()
        .add_entity(EntityType::Text(acadrust::entities::Text::new()))
        .unwrap();
    let text = text.value();
    assert!(doc.chords(text, 16).is_err());
}

#[test]
fn a_unit_is_so_many_millimetres() {
    let mut doc = Document::new();
    for (insunits, measurement, wanted) in [(6, 1, 1000.0), (5, 0, 10.0), (0, 1, 1.0), (0, 0, 25.4)]
    {
        doc.cad_mut().header.insertion_units = insunits;
        doc.cad_mut().header.measurement = measurement;
        assert!(
            (doc.millimetres_per_unit() - wanted).abs() < 1e-9,
            "{insunits}"
        );
    }
}
