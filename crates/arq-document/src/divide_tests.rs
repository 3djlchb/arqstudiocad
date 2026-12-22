//! Tests of DIVIDE and MEASURE's marks (a submodule of `divide`).

use super::*;
use crate::translate::handle;
use crate::{PlanGeometry, PolylineStyle};
use acadrust::EntityType;
use arq_geometry::{Circle, Geometry2, Line};
use std::f64::consts::FRAC_PI_2;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn add(doc: &mut Document, curve: Geometry2) -> EntityId {
    let layer = doc.current_layer().id();
    doc.add_entity(PlanGeometry::new(curve), layer).unwrap()
}

fn line(doc: &mut Document, a: Point2, b: Point2) -> EntityId {
    add(doc, Geometry2::Line(Line::new(a, b).unwrap()))
}

/// Where point `id` is, in the world.
fn location(doc: &Document, id: EntityId) -> (f64, f64, f64) {
    match doc.cad().get_entity(handle(id)) {
        Some(EntityType::Point(point)) => (point.location.x, point.location.y, point.location.z),
        other => panic!("not a point: {other:?}"),
    }
}

fn round(v: f64) -> f64 {
    (v * 1e9).round() / 1e9
}

fn plan_locations(doc: &Document, ids: &[EntityId]) -> Vec<(f64, f64)> {
    ids.iter()
        .map(|&id| {
            let (x, y, _) = location(doc, id);
            (round(x), round(y))
        })
        .collect()
}

#[test]
fn divide_marks_points_on_the_current_layer_and_leaves_the_object() {
    let mut doc = Document::new();
    let id = line(&mut doc, p(0.0, 0.0), p(8.0, 0.0));
    let before = doc.entity(id).unwrap().bounds();
    let marks = doc.divide_entity(id, 4, &MarkWith::Point).unwrap();
    assert_eq!(
        plan_locations(&doc, &marks),
        [(2.0, 0.0), (4.0, 0.0), (6.0, 0.0)]
    );
    let layer = doc.current_layer().name().to_owned();
    assert!(marks.iter().all(|&m| {
        let e = doc.entity(m).unwrap();
        e.kind() == "POINT" && e.layer() == layer
    }));
    assert_eq!(doc.entity(id).unwrap().bounds(), before, "the object stays");
}

#[test]
fn a_closed_polyline_is_marked_from_its_first_vertex_at_its_height() {
    let mut doc = Document::new();
    let square = [
        (p(0.0, 0.0), 0.0),
        (p(4.0, 0.0), 0.0),
        (p(4.0, 4.0), 0.0),
        (p(0.0, 4.0), 0.0),
    ];
    let style = PolylineStyle {
        elevation: 2.5,
        ..PolylineStyle::default()
    };
    let id = doc.add_polyline_with(&square, true, style).unwrap();
    let marks = doc.divide_entity(id, 4, &MarkWith::Point).unwrap();
    assert_eq!(
        plan_locations(&doc, &marks),
        [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)],
        "N marks on a closed object"
    );
    assert!(marks.iter().all(|&m| location(&doc, m).2 == 2.5));
}

#[test]
fn measure_starts_at_the_end_nearer_the_pick() {
    let mut doc = Document::new();
    let id = line(&mut doc, p(0.0, 0.0), p(10.0, 0.0));
    let near_start = doc
        .measure_entity(id, 4.0, p(1.0, 0.5), &MarkWith::Point)
        .unwrap();
    assert_eq!(plan_locations(&doc, &near_start), [(4.0, 0.0), (8.0, 0.0)]);
    let near_end = doc
        .measure_entity(id, 4.0, p(9.0, -0.5), &MarkWith::Point)
        .unwrap();
    assert_eq!(plan_locations(&doc, &near_end), [(6.0, 0.0), (2.0, 0.0)]);
    let circle = add(
        &mut doc,
        Geometry2::Circle(Circle::new(p(0.0, 0.0), 1.0).unwrap()),
    );
    let round_it = doc
        .measure_entity(circle, FRAC_PI_2, p(-1.0, 0.0), &MarkWith::Point)
        .unwrap();
    assert_eq!(
        plan_locations(&doc, &round_it),
        [(0.0, 1.0), (-1.0, 0.0), (0.0, -1.0)],
        "from East, counterclockwise, the start not marked again"
    );
}

#[test]
fn a_block_is_inserted_at_each_mark_turned_when_aligned() {
    let mut doc = Document::new();
    let part = line(&mut doc, p(0.0, 0.0), p(1.0, 0.0));
    doc.create_block("TICK", p(0.0, 0.0), &[part]).unwrap();
    let id = line(&mut doc, p(5.0, 0.0), p(5.0, 9.0));
    let rotation = |doc: &Document, id: EntityId| match doc.cad().get_entity(handle(id)) {
        Some(EntityType::Insert(insert)) => (
            insert.insert_point.x,
            insert.insert_point.y,
            insert.rotation,
        ),
        other => panic!("not a reference: {other:?}"),
    };
    let aligned = MarkWith::Block {
        name: "tick".to_owned(),
        align: true,
    };
    let marks = doc.divide_entity(id, 3, &aligned).unwrap();
    assert_eq!(marks.len(), 2);
    let (x, y, turned) = rotation(&doc, marks[0]);
    assert_eq!((round(x), round(y)), (5.0, 3.0));
    assert!((turned - FRAC_PI_2).abs() < 1e-12, "along the line, North");
    let level = MarkWith::Block {
        name: "TICK".to_owned(),
        align: false,
    };
    let marks = doc.divide_entity(id, 3, &level).unwrap();
    assert_eq!(rotation(&doc, marks[1]).2, 0.0);
}

#[test]
fn what_cannot_be_marked_is_refused_and_nothing_is_added() {
    let mut doc = Document::new();
    let id = line(&mut doc, p(0.0, 0.0), p(1.0, 0.0));
    let text = doc.add_text("A", p(0.0, 0.0), 1.0, 0.0).unwrap();
    let count = doc.entities().len();
    assert!(matches!(
        doc.divide_entity(id, 1, &MarkWith::Point),
        Err(DocumentError::InvalidSegmentCount(1))
    ));
    assert!(
        doc.divide_entity(id, MOST_MARKS + 1, &MarkWith::Point)
            .is_err()
    );
    assert!(doc.divide_entity(id, MOST_MARKS, &MarkWith::Point).is_ok());
    let count = count + MOST_MARKS - 1;
    for length in [0.0, -1.0, f64::NAN, 1.0 / 40_000.0] {
        assert!(matches!(
            doc.measure_entity(id, length, p(0.0, 0.0), &MarkWith::Point),
            Err(DocumentError::InvalidSegmentLength(_))
        ));
    }
    assert!(doc.divide_entity(text, 2, &MarkWith::Point).is_err());
    let missing = MarkWith::Block {
        name: "NONE".to_owned(),
        align: false,
    };
    assert!(doc.divide_entity(id, 2, &missing).is_err());
    assert_eq!(doc.entities().len(), count);
}
