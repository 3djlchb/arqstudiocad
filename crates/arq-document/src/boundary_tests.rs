//! Tests of BOUNDARY in the document (a submodule of `boundary`).

use acadrust::EntityType;
use acadrust::entities::{Circle, Line as CodecLine, LwPolyline};
use acadrust::types::{Vector2, Vector3};

use super::*;
use crate::translate::handle;

fn drawing(entities: Vec<EntityType>) -> (Document, Vec<EntityId>) {
    let mut cad = acadrust::CadDocument::new();
    let ids = entities
        .into_iter()
        .map(|e| cad.add_entity(e).unwrap().value())
        .collect();
    (Document::from_engine(cad), ids)
}

fn line(a: (f64, f64, f64), b: (f64, f64, f64)) -> EntityType {
    EntityType::Line(CodecLine::from_points(
        Vector3::new(a.0, a.1, a.2),
        Vector3::new(b.0, b.1, b.2),
    ))
}

fn circle(x: f64, y: f64, r: f64) -> EntityType {
    let mut c = Circle::new();
    c.center = Vector3::new(x, y, 0.0);
    c.radius = r;
    EntityType::Circle(c)
}

fn square(x: f64, y: f64, side: f64) -> EntityType {
    let mut p = LwPolyline::new();
    for (dx, dy) in [(0.0, 0.0), (side, 0.0), (side, side), (0.0, side)] {
        p.add_point_with_bulge(Vector2::new(x + dx, y + dy), 0.0);
    }
    p.is_closed = true;
    EntityType::LwPolyline(p)
}

fn hash(z: f64) -> Vec<EntityType> {
    vec![
        line((-1.0, 0.0, z), (3.0, 0.0, z)),
        line((-1.0, 2.0, z), (3.0, 2.0, z)),
        line((0.0, -1.0, z), (0.0, 3.0, z)),
        line((2.0, -1.0, z), (2.0, 3.0, z)),
    ]
}

fn q(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A polyline's vertices (rounded), bulges, closedness and elevation.
fn polyline(doc: &Document, id: EntityId) -> (Vec<(f64, f64, f64)>, bool, f64) {
    let Some(EntityType::LwPolyline(p)) = doc.cad().get_entity(handle(id)) else {
        panic!("not a polyline");
    };
    let r = |v: f64| (v * 1e9).round() / 1e9;
    let mut vertices: Vec<(f64, f64, f64)> = p
        .vertices
        .iter()
        .map(|v| (r(v.location.x), r(v.location.y), r(v.bulge)))
        .collect();
    vertices.sort_by(|a, b| a.partial_cmp(b).unwrap());
    (vertices, p.is_closed, p.elevation)
}

#[test]
fn a_point_between_crossing_lines_gets_a_closed_polyline_on_the_current_layer() {
    let (mut doc, ids) = drawing(hash(2.5));
    let layer = doc.create_layer("CONTORNOS").unwrap();
    doc.set_current_layer(layer).unwrap();
    assert_eq!(doc.boundary_loops(q(1.0, 1.0), &ids, true).unwrap(), 1);
    let made = doc
        .make_boundaries(&[q(1.0, 1.0)], &ids, true, BoundaryKind::Polyline)
        .unwrap();
    assert_eq!(made.len(), 1);
    let entity = doc.entity(made[0]).unwrap();
    assert_eq!((entity.kind(), entity.layer()), ("LWPOLYLINE", "CONTORNOS"));
    assert_eq!(
        polyline(&doc, made[0]),
        (
            vec![
                (0.0, 0.0, 0.0),
                (0.0, 2.0, 0.0),
                (2.0, 0.0, 0.0),
                (2.0, 2.0, 0.0)
            ],
            true,
            2.5
        )
    );
    assert!(
        ids.iter().all(|&id| doc.entity(id).is_some()),
        "the objects stay"
    );
}

#[test]
fn arcs_become_bulges() {
    // A circle cut by a line through its centre: the upper half is a half
    // circle, bulge 1, and the diameter.
    let (mut doc, ids) = drawing(vec![
        circle(0.0, 0.0, 2.0),
        line((-3.0, 0.0, 0.0), (3.0, 0.0, 0.0)),
    ]);
    let made = doc
        .make_boundaries(&[q(0.0, 1.0)], &ids, false, BoundaryKind::Polyline)
        .unwrap();
    assert_eq!(
        polyline(&doc, made[0]).0,
        [(-2.0, 0.0, 0.0), (2.0, 0.0, 1.0)],
        "counterclockwise from (2, 0) round to (-2, 0), then straight back"
    );
}

#[test]
fn islands_are_made_too_and_each_loop_once() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0), circle(5.0, 5.0, 2.0)]);
    assert_eq!(doc.boundary_loops(q(1.0, 1.0), &ids, true).unwrap(), 2);
    assert_eq!(doc.boundary_loops(q(1.0, 1.0), &ids, false).unwrap(), 1);
    let before = doc.entities().len();
    // Two points in the same loop: its outline and island once.
    let made = doc
        .make_boundaries(
            &[q(1.0, 1.0), q(9.0, 9.0)],
            &ids,
            true,
            BoundaryKind::Polyline,
        )
        .unwrap();
    assert_eq!(made.len(), 2);
    assert_eq!(doc.entities().len(), before + 2);
}

#[test]
fn regions_are_made_when_asked() {
    let (mut doc, ids) = drawing(hash(0.0));
    let made = doc
        .make_boundaries(&[q(1.0, 1.0)], &ids, true, BoundaryKind::Region)
        .unwrap();
    assert_eq!(doc.entity(made[0]).unwrap().kind(), "REGION");
    let body = doc.solid(made[0]).unwrap().unwrap();
    assert_eq!(body.edges().len(), 4);
}

#[test]
fn a_point_in_no_loop_makes_nothing() {
    let (mut doc, ids) = drawing(hash(0.0));
    assert_eq!(doc.boundary_loops(q(9.0, 9.0), &ids, true).unwrap(), 0);
    let before = doc.entities().len();
    assert!(matches!(
        doc.make_boundaries(
            &[q(1.0, 1.0), q(9.0, 9.0)],
            &ids,
            true,
            BoundaryKind::Polyline
        ),
        Err(DocumentError::NoBoundary)
    ));
    assert_eq!(doc.entities().len(), before, "not even the first");
}

#[test]
fn objects_at_another_height_bound_nothing_together() {
    // Two sides at height 0, two at height 1: no loop.
    let mut lines = hash(0.0);
    lines.truncate(2);
    lines.extend(hash(1.0).into_iter().skip(2));
    let (doc, ids) = drawing(lines);
    assert_eq!(doc.boundary_loops(q(1.0, 1.0), &ids, true).unwrap(), 0);
}

#[test]
fn an_arc_run_clockwise_is_a_negative_bulge() {
    // Above the circle's upper half, inside a square: the loop runs the
    // arc clockwise, from (-2, 0) over the top to (2, 0).
    let (mut doc, ids) = drawing(vec![square(-2.0, 0.0, 4.0), circle(0.0, 0.0, 2.0)]);
    let made = doc
        .make_boundaries(&[q(0.0, 3.0)], &ids, false, BoundaryKind::Polyline)
        .unwrap();
    assert_eq!(
        polyline(&doc, made[0]).0,
        [
            (-2.0, 0.0, -1.0),
            (-2.0, 4.0, 0.0),
            (2.0, 0.0, 0.0),
            (2.0, 4.0, 0.0)
        ]
    );
}

#[test]
fn an_island_picked_inside_too_is_made_once() {
    // The triangle is the island of the first point and the loop of the
    // second, run the other way round.
    let (mut doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        line((4.0, 4.0, 0.0), (7.0, 4.0, 0.0)),
        line((7.0, 4.0, 0.0), (4.0, 7.0, 0.0)),
        line((4.0, 7.0, 0.0), (4.0, 4.0, 0.0)),
    ]);
    let made = doc
        .make_boundaries(
            &[q(1.0, 1.0), q(5.0, 5.0)],
            &ids,
            true,
            BoundaryKind::Polyline,
        )
        .unwrap();
    assert_eq!(made.len(), 2);
}

fn polyline_through(points: &[(f64, f64, f64)], closed: bool, elevation: f64) -> EntityType {
    let mut p = LwPolyline::new();
    for &(x, y, bulge) in points {
        p.add_point_with_bulge(Vector2::new(x, y), bulge);
    }
    p.is_closed = closed;
    p.elevation = elevation;
    EntityType::LwPolyline(p)
}

#[test]
fn closed_objects_selected_each_give_their_boundary() {
    let (mut doc, ids) = drawing(vec![
        circle(0.0, 0.0, 1.0),
        // Open, its ends apart: rejected.
        polyline_through(&[(5.0, 0.0, 0.0), (7.0, 0.0, 0.0)], false, 0.0),
        // Closed, with an arc: a D shape at height 3.
        polyline_through(&[(10.0, 0.0, 0.0), (12.0, 0.0, 1.0)], true, 3.0),
        // Open, but its ends meet.
        polyline_through(
            &[
                (20.0, 0.0, 0.0),
                (22.0, 0.0, 0.0),
                (22.0, 2.0, 0.0),
                (20.0, 0.0, 0.0),
            ],
            false,
            0.0,
        ),
        // Open, a line: rejected.
        line((30.0, 0.0, 0.0), (31.0, 0.0, 0.0)),
        // Closed but crossing itself: rejected.
        polyline_through(
            &[
                (40.0, 0.0, 0.0),
                (42.0, 2.0, 0.0),
                (42.0, 0.0, 0.0),
                (40.0, 2.0, 0.0),
            ],
            true,
            0.0,
        ),
    ]);
    let layer = doc.create_layer("CONTORNOS").unwrap();
    doc.set_current_layer(layer).unwrap();
    let (made, rejected) = doc
        .make_object_boundaries(&ids, BoundaryKind::Polyline)
        .unwrap();
    assert_eq!(made.len(), 3, "the circle, the D and the triangle");
    assert_eq!(
        rejected,
        vec![ids[1], ids[4], ids[5]],
        "open, a line, crossing itself"
    );
    assert!(
        made.iter()
            .all(|&id| doc.entity(id).unwrap().layer() == "CONTORNOS")
    );
    let d = polyline(&doc, made[1]);
    assert_eq!(d, (vec![(10.0, 0.0, 0.0), (12.0, 0.0, 1.0)], true, 3.0));
    assert!(
        ids.iter().all(|&id| doc.entity(id).is_some()),
        "the objects stay"
    );
    let (regions, _) = doc
        .make_object_boundaries(&[ids[0]], BoundaryKind::Region)
        .unwrap();
    assert_eq!(doc.entity(regions[0]).unwrap().kind(), "REGION");
}
