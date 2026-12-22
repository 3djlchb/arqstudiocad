//! DIMBASELINE's and DIMCONTINUE's dimensions from an angular base (ADR
//! 0059 delivery 7b): an angle by three points at the base's vertex,
//! associative as AutoCAD's.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::Line;
use arq_geometry::snap::SnapKind;

use super::super::ChainedDimensionSpec;
use super::{line, operation, p};
use crate::Document;
use crate::dimension_assoc::DimensionAnchor;
use crate::dimensions::{AngularDimensionSpec, AngularMeasured};
use crate::entity::{EntityId, PlanGeometry};

fn r(v: Vector3) -> (f64, f64) {
    (
        (v.x * 1e6).round() / 1e6 + 0.0,
        (v.y * 1e6).round() / 1e6 + 0.0,
    )
}

fn round(v: f64) -> f64 {
    (v * 1e6).round() / 1e6
}

fn three(v: (f64, f64), a: (f64, f64), b: (f64, f64), at: (f64, f64)) -> AngularDimensionSpec {
    AngularDimensionSpec {
        measured: AngularMeasured::Points {
            vertex: p(v.0, v.1),
            first: p(a.0, a.1),
            second: p(b.0, b.1),
        },
        location: p(at.0, at.1),
        quadrant: None,
        text: None,
        text_angle: None,
    }
}

/// A right angle at the origin, from (10, 0) to (0, 10), its arc at a
/// radius of 5.
fn right_angle(doc: &mut Document) -> EntityId {
    let at = 5.0 / 2f64.sqrt();
    doc.add_angular_dimension(
        &three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (at, at)),
        [None; 4],
    )
    .unwrap()[0]
}

fn chain(base: EntityId, from: usize, to: (f64, f64), continued: bool) -> ChainedDimensionSpec {
    ChainedDimensionSpec {
        base,
        from,
        point: p(to.0, to.1),
        continued,
    }
}

/// An angle by three points: its vertex, first and second points, the
/// angle it measures (degrees) and its arc's radius and middle (degrees).
type Xy = (f64, f64);

fn angle(doc: &Document, id: EntityId) -> (Xy, Xy, Xy, f64, f64, f64) {
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(Handle::new(id)) else {
        panic!("not a dimension");
    };
    let Dimension::Angular3Pt(a) = d.as_ref() else {
        panic!("not by three points: {d:?}");
    };
    let sides = crate::dimension_block::angular_sides(d).unwrap();
    let middle = (sides.start + sides.sweep / 2.0)
        .to_degrees()
        .rem_euclid(360.0);
    (
        r(a.angle_vertex),
        r(a.first_point),
        r(a.second_point),
        round(sides.sweep.to_degrees()),
        round(sides.radius),
        round(middle),
    )
}

#[test]
fn continued_goes_on_from_the_shared_side_away_from_the_base() {
    let mut doc = Document::new();
    let b = right_angle(&mut doc);
    // From its second side, on round counterclockwise, at its radius.
    let next = doc
        .add_chained_dimension(&chain(b, 1, (-10.0, 0.0), true), None)
        .unwrap()[0];
    assert_eq!(
        angle(&doc, next),
        ((0.0, 0.0), (0.0, 10.0), (-10.0, 0.0), 90.0, 5.0, 135.0)
    );
    assert_eq!(
        doc.chained_dimension_text(&chain(b, 1, (-10.0, 0.0), true))
            .unwrap()
            .as_deref(),
        Some("90°")
    );
    // From the one made: its second point.
    let last = doc
        .add_chained_dimension(&chain(next, 1, (0.0, -3.0), true), None)
        .unwrap()[0];
    assert_eq!(angle(&doc, last).3, 90.0);
    assert_eq!(angle(&doc, last).5, 225.0);
    // From its first side, the other way round.
    let back = doc
        .add_chained_dimension(&chain(b, 0, (10.0, -10.0), true), None)
        .unwrap()[0];
    assert_eq!(
        angle(&doc, back),
        ((0.0, 0.0), (10.0, 0.0), (10.0, -10.0), 45.0, 5.0, 337.5)
    );
}

#[test]
fn baseline_goes_across_the_base_dimdli_further_out() {
    let mut doc = Document::new();
    let dli = doc.line_increment();
    assert!(dli > 0.0);
    let b = right_angle(&mut doc);
    let next = doc
        .add_chained_dimension(&chain(b, 0, (-10.0, 10.0), false), None)
        .unwrap()[0];
    assert_eq!(
        angle(&doc, next),
        (
            (0.0, 0.0),
            (10.0, 0.0),
            (-10.0, 10.0),
            135.0,
            round(5.0 + dli),
            67.5
        )
    );
    let last = doc
        .add_chained_dimension(&chain(next, 0, (-10.0, 0.0), false), None)
        .unwrap()[0];
    assert_eq!(angle(&doc, last).4, round(5.0 + 2.0 * dli));
    // From its second side: clockwise, across it.
    let other = doc
        .add_chained_dimension(&chain(b, 1, (10.0, -10.0), false), None)
        .unwrap()[0];
    assert_eq!(angle(&doc, other).3, 135.0);
    assert_eq!(angle(&doc, other).5, 22.5);
}

#[test]
fn by_two_lines_a_side_is_its_lines_half_the_arc_holds() {
    let mut doc = Document::new();
    // The lines cross at the origin; the angle measured is the one
    // between their halves toward the arc, (−10, 0) and (8, 8)'s ends.
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(10.0, 0.0), p(-10.0, 0.0)],
            second: [p(-4.0, -4.0), p(8.0, 8.0)],
        },
        location: p(0.0, 6.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let b = doc.add_angular_dimension(&spec, [None; 4]).unwrap()[0];
    assert_eq!(
        round(
            crate::dimension_block::angular_sweep(&dim(&doc, b))
                .unwrap()
                .to_degrees()
        ),
        135.0
    );
    // Its first line's half at 180°, its second's at 45°.
    let next = doc
        .add_chained_dimension(&chain(b, 1, (8.0, -8.0), true), None)
        .unwrap()[0];
    let (vertex, first, _, sweep, radius, _) = angle(&doc, next);
    assert_eq!(
        (vertex, first, sweep, radius),
        ((0.0, 0.0), (8.0, 8.0), 90.0, 6.0)
    );
    let next = doc
        .add_chained_dimension(&chain(b, 0, (0.0, -8.0), true), None)
        .unwrap()[0];
    assert_eq!(angle(&doc, next).1, (-10.0, 0.0));
    assert_eq!(doc.chained_dimension_from(b, p(-9.0, 1.0)).unwrap(), 0);
    assert_eq!(doc.chained_dimension_from(b, p(5.0, 6.0)).unwrap(), 1);
}

fn dim(doc: &Document, id: EntityId) -> Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d.as_ref().clone(),
        other => panic!("not a dimension: {other:?}"),
    }
}

#[test]
fn a_side_behind_the_vertex_gives_a_point_on_the_arc() {
    let mut doc = Document::new();
    // The second line lies behind the vertex: its half the arc holds has
    // no end of it.
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(0.0, 0.0), p(10.0, 0.0)],
            second: [p(-2.0, -2.0), p(-8.0, -8.0)],
        },
        location: p(3.0, 4.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let b = doc.add_angular_dimension(&spec, [None; 4]).unwrap()[0];
    let next = doc
        .add_chained_dimension(&chain(b, 1, (-5.0, 0.0), true), None)
        .unwrap()[0];
    let half = 5.0 / 2f64.sqrt();
    assert_eq!(angle(&doc, next).1, (round(half), round(half)));
}

#[test]
fn the_vertex_or_the_shared_side_is_refused() {
    let mut doc = Document::new();
    let b = right_angle(&mut doc);
    let count = doc.cad().entities().count();
    for bad in [
        chain(b, 1, (0.0, 0.0), true),
        chain(b, 1, (0.0, 4.0), true), // on the side shared
        chain(b, 0, (7.0, 0.0), false),
        chain(b, 3, (-5.0, 0.0), true),
    ] {
        assert!(doc.add_chained_dimension(&bad, None).is_err(), "{bad:?}");
        assert!(doc.chained_dimension_shapes(&bad).is_err(), "{bad:?}");
    }
    assert_eq!(doc.cad().entities().count(), count);
    // On the side shared, a turn short by rounding: refused too.
    let second = (-17.0 / 7.0, 10.0);
    let skew = doc
        .add_angular_dimension(
            &three((0.0, 0.0), (10.0, -2.0), second, (5.0, 1.0)),
            [None; 4],
        )
        .unwrap()[0];
    let on_side = chain(skew, 1, (second.0 / 2.0, second.1 / 2.0), true);
    assert!(doc.add_chained_dimension(&on_side, None).is_err());
    let preview = doc
        .chained_dimension_shapes(&chain(b, 1, (-10.0, 0.0), true))
        .unwrap();
    assert!(preview.len() > 3, "its arc, extension lines, arrows, text");
}

fn on(snap: SnapKind, entity: EntityId) -> Option<DimensionAnchor> {
    Some(DimensionAnchor {
        snap,
        entity: Some(entity),
    })
}

fn set_line(doc: &mut Document, id: EntityId, a: (f64, f64), b: (f64, f64)) {
    operation(doc, |doc| {
        let moved = Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap();
        doc.set_plan_geometry(id, PlanGeometry::new(moved.into()))
    })
    .unwrap();
}

#[test]
fn by_three_points_the_shared_point_and_the_vertex_follow_the_bases() {
    let mut doc = Document::new();
    let wall = line(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let post = line(&mut doc, (0.0, 0.0), (0.0, 10.0));
    let other = line(&mut doc, (0.0, 0.0), (-10.0, 0.0));
    let at = 5.0 / 2f64.sqrt();
    let b = doc
        .add_angular_dimension(
            &three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (at, at)),
            [
                on(SnapKind::Endpoint, wall),
                on(SnapKind::Endpoint, post),
                on(SnapKind::Endpoint, wall),
                None,
            ],
        )
        .unwrap()[0];
    let next = doc
        .add_chained_dimension(
            &chain(b, 1, (-10.0, 0.0), true),
            on(SnapKind::Endpoint, other),
        )
        .unwrap()[0];
    assert!(doc.is_associative(next));
    assert_eq!(
        doc.dimension_reference(next, 0),
        doc.dimension_reference(b, 1)
    );
    assert_eq!(
        doc.dimension_reference(next, 2),
        doc.dimension_reference(b, 2)
    );
    assert_eq!(
        doc.dimension_reference(next, 1).unwrap().xrefs,
        [Handle::new(other)]
    );
    set_line(&mut doc, post, (0.0, 0.0), (0.0, 12.0));
    assert_eq!(angle(&doc, next).1, (0.0, 12.0), "the base's point, shared");
    set_line(&mut doc, wall, (1.0, 0.0), (10.0, 0.0));
    assert_eq!(angle(&doc, next).0, (1.0, 0.0), "the base's vertex");
}

#[test]
fn by_two_lines_the_vertex_follows_where_they_meet() {
    let mut doc = Document::new();
    let wall = line(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let slope = line(&mut doc, (0.0, 0.0), (8.0, 8.0));
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(0.0, 0.0), p(10.0, 0.0)],
            second: [p(0.0, 0.0), p(8.0, 8.0)],
        },
        location: p(6.0, 2.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let end = |e| on(SnapKind::Endpoint, e);
    let b = doc
        .add_angular_dimension(&spec, [end(wall), end(wall), end(slope), end(slope)])
        .unwrap()[0];
    let next = doc
        .add_chained_dimension(&chain(b, 1, (-6.0, 6.0), true), None)
        .unwrap()[0];
    assert_eq!(angle(&doc, next).1, (8.0, 8.0));
    assert_eq!(
        doc.dimension_reference(next, 0),
        doc.dimension_reference(b, 3)
    );
    let vertex = doc
        .dimension_reference(next, 2)
        .expect("where the lines meet");
    assert_eq!(vertex.osnap_type, 6, "an intersection");
    assert_eq!(vertex.xrefs, [Handle::new(wall)]);
    assert_eq!(vertex.intersection_objects, [Handle::new(slope)]);
    // The wall raised: the lines now meet at (2, 2).
    set_line(&mut doc, wall, (0.0, 2.0), (10.0, 2.0));
    assert_eq!(angle(&doc, next).0, (2.0, 2.0));
    assert_eq!(angle(&doc, next).1, (8.0, 8.0));
    // A free base: nothing to copy, the vertex free.
    let free = doc.add_angular_dimension(&spec, [None; 4]).unwrap()[0];
    let loose = doc
        .add_chained_dimension(&chain(free, 1, (-6.0, 6.0), true), None)
        .unwrap()[0];
    assert!(!doc.is_associative(loose));
    // Lines that stop short of their meeting: no intersection to follow,
    // the vertex free.
    let ground = line(&mut doc, (2.0, 20.0), (10.0, 20.0));
    let rise = line(&mut doc, (2.0, 22.0), (8.0, 28.0));
    let apart = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(2.0, 20.0), p(10.0, 20.0)],
            second: [p(2.0, 22.0), p(8.0, 28.0)],
        },
        location: p(6.0, 22.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let b = doc
        .add_angular_dimension(&apart, [end(ground), end(ground), end(rise), end(rise)])
        .unwrap()[0];
    let next = doc
        .add_chained_dimension(&chain(b, 1, (-6.0, 26.0), true), None)
        .unwrap()[0];
    assert!(doc.dimension_reference(next, 0).is_some());
    assert!(doc.dimension_reference(next, 2).is_none());
}

#[test]
fn by_two_segments_of_a_polyline_the_vertex_follows_its_corner() {
    use acadrust::entities::LwPolyline;
    use acadrust::types::Vector2 as CadVector2;
    let mut doc = Document::new();
    let corner = LwPolyline::from_points(
        [(10.0, 0.0), (0.0, 0.0), (0.0, 10.0)]
            .map(|(x, y)| CadVector2::new(x, y))
            .to_vec(),
    );
    let poly = doc
        .cad_mut()
        .add_entity(EntityType::LwPolyline(corner))
        .unwrap()
        .value();
    doc.sync_entity(poly);
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(10.0, 0.0), p(0.0, 0.0)],
            second: [p(0.0, 0.0), p(0.0, 10.0)],
        },
        location: p(3.0, 3.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let end = on(SnapKind::Endpoint, poly);
    let b = doc
        .add_angular_dimension(&spec, [end, end, end, end])
        .unwrap()[0];
    let next = doc
        .add_chained_dimension(&chain(b, 1, (-10.0, 0.0), true), None)
        .unwrap()[0];
    let vertex = doc.dimension_reference(next, 2).expect("its corner");
    assert_eq!(
        (vertex.xrefs[0], vertex.intersection_objects[0]),
        (Handle::new(poly), Handle::new(poly))
    );
    assert_ne!(vertex.main_gs_marker, vertex.intersection_gs_marker);
    operation(&mut doc, |doc| {
        if let Some(EntityType::LwPolyline(l)) = doc.cad_mut().get_entity_mut(Handle::new(poly)) {
            l.vertices[1].location = CadVector2::new(1.0, 1.0);
        }
        doc.sync_entity(poly);
        Ok(())
    })
    .unwrap();
    assert_eq!(angle(&doc, next).0, (1.0, 1.0));
}
