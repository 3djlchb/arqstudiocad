//! Angular dimensions made as DIMANGULAR makes them, by two lines or by
//! three points, the sector the user points at, the Quadrant option, and
//! associative in the slots of ObjectARX's `dbdimassoc.h` (ADR 0059
//! delivery 6b).

use acadrust::entities::Dimension;
use acadrust::objects::{AssocDimensionAssociation, AssociativeData, ObjectType};
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::snap::SnapKind;
use arq_geometry::{Arc, Circle, Line, Point2, Transform2, Vector2};

use crate::change::Change;
use crate::dimension_assoc::DimensionAnchor;
use crate::dimensions::{AngularDimensionSpec, AngularMeasured};
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentResult};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(a: (f64, f64), b: (f64, f64)) -> PlanGeometry {
    PlanGeometry::new(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into())
}

fn add(doc: &mut Document, plan: PlanGeometry) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    doc.add_entity(plan, zero).unwrap()
}

fn lines(a: [(f64, f64); 2], b: [(f64, f64); 2], at: (f64, f64)) -> AngularDimensionSpec {
    AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(a[0].0, a[0].1), p(a[1].0, a[1].1)],
            second: [p(b[0].0, b[0].1), p(b[1].0, b[1].1)],
        },
        location: p(at.0, at.1),
        quadrant: None,
        text: None,
        text_angle: None,
    }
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

fn on(snap: SnapKind, entity: EntityId) -> Option<DimensionAnchor> {
    Some(DimensionAnchor {
        snap,
        entity: Some(entity),
    })
}

fn operation(
    doc: &mut Document,
    f: impl FnOnce(&mut Document) -> DocumentResult<()>,
) -> DocumentResult<Change> {
    doc.begin_change()?;
    let done = f(doc).and_then(|()| doc.regenerate_dependents());
    match done {
        Ok(()) => doc.commit_change(),
        Err(e) => {
            doc.rollback_change()?;
            Err(e)
        }
    }
}

fn dim(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn r(v: Vector3) -> (f64, f64) {
    ((v.x * 1e6).round() / 1e6, (v.y * 1e6).round() / 1e6)
}

/// The text its block writes.
fn text(doc: &Document, id: EntityId) -> String {
    let name = dim(doc, id).base().block_name.clone();
    doc.cad()
        .entities_in_block(&name)
        .find_map(|e| match e {
            EntityType::MText(m) => Some(m.value.clone()),
            _ => None,
        })
        .expect("a text")
}

fn written(doc: &Document, id: EntityId) -> AssocDimensionAssociation {
    let link = doc
        .links()
        .into_iter()
        .find(|l| l.dependent == Handle::new(id))
        .expect("a link");
    match doc.cad().objects.get(&link.association) {
        Some(ObjectType::Associative(o)) => match &o.data {
            AssociativeData::DimensionAssociation(a) => a.clone(),
            _ => panic!("not a dimension association"),
        },
        _ => panic!("no association"),
    }
}

#[test]
fn by_three_points_the_sector_pointed_at_is_measured() {
    let mut doc = Document::new();
    let d = doc
        .add_angular_dimension(
            &three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (5.0, 5.0)),
            [None; 4],
        )
        .unwrap();
    assert_eq!(d.len(), 1);
    let Dimension::Angular3Pt(a) = dim(&doc, d[0]) else {
        panic!("a three-point angular dimension");
    };
    assert_eq!(r(a.angle_vertex), (0.0, 0.0));
    assert_eq!(r(a.first_point), (10.0, 0.0));
    assert_eq!(r(a.second_point), (0.0, 10.0));
    // The arc's point at the location's distance, toward it.
    assert_eq!(r(a.definition_point), (5.0, 5.0));
    assert_eq!(text(&doc, d[0]), "90°");
    assert!(!doc.is_associative(d[0]), "no object named");
    // Pointed outside, the rest of the turn.
    let s = three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (-5.0, -5.0));
    assert_eq!(
        doc.angular_dimension_text(&s).unwrap(),
        Some("270°".to_owned())
    );
    assert!(!doc.angular_dimension_shapes(&s).unwrap().is_empty());
}

#[test]
fn by_two_lines_the_sector_pointed_at_is_measured() {
    let doc = Document::new();
    let a = [(-10.0, 0.0), (10.0, 0.0)];
    let b = [(-10.0, -10.0), (10.0, 10.0)];
    let shown = |at| {
        doc.angular_dimension_text(&lines(a, b, at))
            .unwrap()
            .unwrap()
    };
    assert_eq!(shown((8.0, 3.0)), "45°");
    assert_eq!(shown((-8.0, -3.0)), "45°", "the angle across the vertex");
    assert_eq!(shown((-8.0, 3.0)), "135°", "the angle beside it");
    // The lines need not reach their meeting.
    let apart = lines(
        [(2.0, 0.0), (10.0, 0.0)],
        [(0.0, 2.0), (0.0, 10.0)],
        (5.0, 5.0),
    );
    let mut doc = Document::new();
    let id = doc.add_angular_dimension(&apart, [None; 4]).unwrap()[0];
    let Dimension::Angular2Ln(l) = dim(&doc, id) else {
        panic!("a two-line angular dimension");
    };
    assert_eq!(
        [
            r(l.first_point),
            r(l.second_point),
            r(l.angle_vertex),
            r(l.definition_point)
        ],
        [(2.0, 0.0), (10.0, 0.0), (0.0, 2.0), (0.0, 10.0)]
    );
    assert_eq!(r(l.dimension_arc), (5.0, 5.0));
    assert_eq!(text(&doc, id), "90°");
}

#[test]
fn the_quadrant_keeps_its_sector_and_the_text_goes_where_put() {
    let mut doc = Document::new();
    let mut s = three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (-8.0, 0.0));
    s.quadrant = Some(p(1.0, 1.0));
    let id = doc.add_angular_dimension(&s, [None; 4]).unwrap()[0];
    let Dimension::Angular3Pt(a) = dim(&doc, id) else {
        panic!("a three-point angular dimension");
    };
    // The quarter pointed at first, at the location's distance; the text
    // outside, where the location is.
    let q = 8.0 / std::f64::consts::SQRT_2;
    assert_eq!(r(a.definition_point), r(Vector3::new(q, q, 0.0)));
    assert!(a.base.text_user_positioned);
    assert_eq!(r(a.base.text_middle_point), (-8.0, 0.0));
    assert_eq!(text(&doc, id), "90°");
    // A location inside the quadrant leaves the text to the style.
    s.location = p(3.0, 4.0);
    let id = doc.add_angular_dimension(&s, [None; 4]).unwrap()[0];
    assert!(!dim(&doc, id).base().text_user_positioned);
}

#[test]
fn what_makes_no_angle_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let count = doc.cad().entities().count();
    let mut turned = three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (5.0, 5.0));
    turned.text_angle = Some(f64::NAN);
    for bad in [
        lines(
            [(0.0, 0.0), (10.0, 0.0)],
            [(0.0, 5.0), (10.0, 5.0)],
            (5.0, 2.0),
        ),
        three((0.0, 0.0), (10.0, 0.0), (20.0, 0.0), (5.0, 5.0)),
        three((0.0, 0.0), (0.0, 0.0), (0.0, 10.0), (5.0, 5.0)),
        three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (0.0, 0.0)),
        turned,
    ] {
        assert!(
            doc.add_angular_dimension(&bad, [None; 4]).is_err(),
            "{bad:?}"
        );
        assert!(doc.angular_dimension_shapes(&bad).is_err(), "{bad:?}");
    }
    assert_eq!(doc.cad().entities().count(), count);
}

/// Two lines from (0, 0), one along x and one at 45 degrees, dimensioned
/// associative to them.
fn two_lines(doc: &mut Document) -> (EntityId, EntityId, EntityId) {
    let a = add(doc, line((0.0, 0.0), (10.0, 0.0)));
    let b = add(doc, line((0.0, 0.0), (10.0, 10.0)));
    let s = lines(
        [(0.0, 0.0), (10.0, 0.0)],
        [(0.0, 0.0), (10.0, 10.0)],
        (8.0, 3.0),
    );
    let end = SnapKind::Endpoint;
    let d = doc
        .add_angular_dimension(&s, [on(end, a), on(end, a), on(end, b), on(end, b)])
        .unwrap()[0];
    (a, b, d)
}

#[test]
fn by_two_lines_it_is_written_in_the_sdks_four_slots() {
    let mut doc = Document::new();
    let (a, b, d) = two_lines(&mut doc);
    assert!(doc.is_associative(d));
    let w = written(&doc, d);
    assert_eq!(w.associativity, 0b1111);
    // kXline1Start, kXline1End on the first line; kXline2Start,
    // kXline2End on the second: start (13) and endpoint (1) snaps.
    let slots: Vec<(u8, Handle, f64)> = w
        .references
        .iter()
        .map(|slot| {
            let [r] = &slot[..] else {
                panic!("one reference a slot")
            };
            (r.osnap_type, r.xrefs[0], r.osnap_distance)
        })
        .collect();
    let (a, b) = (Handle::new(a), Handle::new(b));
    assert_eq!(
        slots,
        [(13, a, 0.0), (1, a, 1.0), (13, b, 0.0), (1, b, 1.0)]
    );
}

#[test]
fn it_follows_its_lines_and_undo_puts_it_back() {
    let mut doc = Document::new();
    let (_, b, d) = two_lines(&mut doc);
    assert_eq!(text(&doc, d), "45°");
    let mut change = operation(&mut doc, |doc| {
        doc.set_plan_geometry(b, line((0.0, 0.0), (0.0, 10.0)))
    })
    .unwrap();
    assert_eq!(text(&doc, d), "90°", "its block made again");
    assert!(doc.is_associative(d));
    let Dimension::Angular2Ln(l) = dim(&doc, d) else {
        panic!("two-line");
    };
    assert_eq!(r(l.definition_point), (0.0, 10.0));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(text(&doc, d), "45°");
    // Both moved: the whole dimension with them.
    let shift = Transform2::translation(Vector2::new(5.0, 5.0).unwrap());
    let (a, b) = {
        let mut ids = doc.cad().entities().filter_map(|e| match e {
            EntityType::Line(l) => Some(l.common.handle.value()),
            _ => None,
        });
        (ids.next().unwrap(), ids.next().unwrap())
    };
    operation(&mut doc, |doc| {
        doc.transform_entity(a, shift)?;
        doc.transform_entity(b, shift)
    })
    .unwrap();
    let Dimension::Angular2Ln(l) = dim(&doc, d) else {
        panic!("two-line");
    };
    assert_eq!(r(l.dimension_arc), (13.0, 8.0));
    assert_eq!(text(&doc, d), "45°");
}

#[test]
fn moved_alone_it_no_longer_follows() {
    let mut doc = Document::new();
    let (_, _, d) = two_lines(&mut doc);
    let shift = Transform2::translation(Vector2::new(0.0, 50.0).unwrap());
    let change = operation(&mut doc, |doc| doc.transform_entity(d, shift)).unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    assert!(!doc.is_associative(d));
}

#[test]
fn lines_made_parallel_leave_it_as_it_was() {
    let mut doc = Document::new();
    let (_, b, d) = two_lines(&mut doc);
    let change = operation(&mut doc, |doc| {
        doc.set_plan_geometry(b, line((0.0, 5.0), (10.0, 5.0)))
    })
    .unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    assert_eq!(text(&doc, d), "45°");
}

#[test]
fn by_an_arc_its_ends_and_center_follow() {
    let mut doc = Document::new();
    let arc = Arc::new(p(0.0, 0.0), 10.0, 0.0, std::f64::consts::FRAC_PI_2).unwrap();
    let measured = add(&mut doc, PlanGeometry::new(arc.into()));
    let s = three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (6.0, 6.0));
    let end = SnapKind::Endpoint;
    let d = doc
        .add_angular_dimension(
            &s,
            [
                on(end, measured),
                on(end, measured),
                on(SnapKind::Center, measured),
                None,
            ],
        )
        .unwrap()[0];
    let w = written(&doc, d);
    assert_eq!(w.associativity, 0b111);
    assert_eq!(w.references[2][0].osnap_type, 3);
    assert_eq!(w.references[2][0].osnap_point, Vector3::new(0.0, 0.0, 0.0));
    assert_eq!(w.references[0][0].osnap_type, 13, "its start");
    assert_eq!(w.references[1][0].osnap_type, 1, "its end");
    assert!(w.references[3].is_empty());
    let wider = Arc::new(p(0.0, 0.0), 10.0, 0.0, std::f64::consts::PI).unwrap();
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, PlanGeometry::new(wider.into()))
    })
    .unwrap();
    assert_eq!(text(&doc, d), "180°");
    let Dimension::Angular3Pt(a) = dim(&doc, d) else {
        panic!("three-point");
    };
    assert_eq!(r(a.second_point), (-10.0, 0.0));
}

#[test]
fn dimassoc_decides_what_is_made() {
    let mut doc = Document::new();
    let a = add(&mut doc, line((0.0, 0.0), (10.0, 0.0)));
    let s = three((0.0, 0.0), (10.0, 0.0), (0.0, 10.0), (5.0, 5.0));
    let anchors = [on(SnapKind::Endpoint, a), None, None, None];
    doc.set_dimension_associativity(1).unwrap();
    let one = doc.add_angular_dimension(&s, anchors).unwrap();
    assert_eq!(one.len(), 1);
    assert!(!doc.is_associative(one[0]));
    doc.set_dimension_associativity(2).unwrap();
    let two = doc.add_angular_dimension(&s, anchors).unwrap();
    assert!(doc.is_associative(two[0]), "one point is enough");
    doc.set_dimension_associativity(0).unwrap();
    let parts = doc.add_angular_dimension(&s, anchors).unwrap();
    assert!(parts.len() > 1, "exploded");
}

#[test]
fn an_associative_angle_is_saved_and_followed_again() {
    let dir = std::env::temp_dir().join(format!("arq-dimangular-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut doc = Document::new();
    let (_, b, d) = two_lines(&mut doc);
    for name in ["angular.dwg", "angular.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(back.is_associative(d), "{name}");
        operation(&mut back, |doc| {
            doc.set_plan_geometry(b, line((0.0, 0.0), (0.0, 10.0)))
        })
        .unwrap();
        assert_eq!(text(&back, d), "90°", "{name}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

/// A circle of radius 40 and an angle by it, from its right to `second`.
fn by_circle(doc: &mut Document, second: (f64, f64)) -> (EntityId, EntityId) {
    let round = Circle::new(p(0.0, 0.0), 40.0).unwrap();
    let circle = add(doc, PlanGeometry::new(round.into()));
    let s = three((0.0, 0.0), (40.0, 0.0), second, (40.0, 40.0));
    let on_it = on(SnapKind::Nearest, circle);
    let center = on(SnapKind::Center, circle);
    let made = doc.add_angular_dimension(&s, [on_it, on_it, center, None]);
    (circle, made.unwrap()[0])
}

/// The first and second points and the vertex of a three-point angle.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 3] {
    let Dimension::Angular3Pt(a) = dim(doc, id) else {
        panic!("three-point");
    };
    [r(a.first_point), r(a.second_point), r(a.angle_vertex)]
}

#[test]
fn by_a_circle_the_points_on_it_follow_by_their_angles() {
    let mut doc = Document::new();
    let (circle, d) = by_circle(&mut doc, (0.0, 40.0));
    let w = written(&doc, d);
    assert_eq!(w.associativity, 0b111);
    let kept: Vec<(u8, f64)> = (0..3)
        .map(|slot| &w.references[slot][0])
        .map(|r| (r.osnap_type, r.osnap_distance))
        .collect();
    let quarter = std::f64::consts::FRAC_PI_2;
    assert_eq!(kept, [(10, 0.0), (10, quarter), (3, 0.0)], "as ProgeCAD's");
    let shift = Transform2::translation(Vector2::new(10.0, 5.0).unwrap());
    let mut change = operation(&mut doc, |doc| doc.transform_entity(circle, shift)).unwrap();
    assert_eq!(points(&doc, d), [(50.0, 5.0), (10.0, 45.0), (10.0, 5.0)]);
    assert_eq!(text(&doc, d), "90°");
    doc.undo_change(&mut change).unwrap();
    assert_eq!(points(&doc, d), [(40.0, 0.0), (0.0, 40.0), (0.0, 0.0)]);
    operation(&mut doc, |doc| doc.transform_entity(circle, shift)).unwrap();
    // A larger circle: they slide out to it, the angle the same.
    let larger = Circle::new(p(10.0, 5.0), 50.0).unwrap();
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(circle, PlanGeometry::new(larger.into()))
    })
    .unwrap();
    assert_eq!(points(&doc, d), [(60.0, 5.0), (10.0, 55.0), (10.0, 5.0)]);
    assert_eq!(text(&doc, d), "90°");
    assert!(doc.is_associative(d));
}

#[test]
fn by_a_circle_a_second_point_off_it_is_free() {
    let mut doc = Document::new();
    let (circle, d) = by_circle(&mut doc, (0.0, 70.0));
    let w = written(&doc, d);
    assert_eq!(w.associativity, 0b101);
    assert!(w.references[1].is_empty());
    let shift = Transform2::translation(Vector2::new(10.0, 5.0).unwrap());
    operation(&mut doc, |doc| doc.transform_entity(circle, shift)).unwrap();
    assert_eq!(points(&doc, d), [(50.0, 5.0), (0.0, 70.0), (10.0, 5.0)]);
}

#[test]
fn turned_or_mirrored_with_its_circle_it_still_follows() {
    let turn = Transform2::rotation(p(0.0, 0.0), std::f64::consts::FRAC_PI_2).unwrap();
    let mirror = Transform2::mirror(Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap());
    for (how, first, second) in [
        (turn, (0.0, 40.0), (-40.0, 0.0)),
        (mirror, (-40.0, 0.0), (0.0, 40.0)),
    ] {
        let mut doc = Document::new();
        let (circle, d) = by_circle(&mut doc, (0.0, 40.0));
        operation(&mut doc, |doc| {
            doc.transform_entity(circle, how)?;
            doc.transform_entity(d, how)
        })
        .unwrap();
        assert_eq!(points(&doc, d), [first, second, (0.0, 0.0)]);
        assert_eq!(written(&doc, d).associativity, 0b111);
        let shift = Transform2::translation(Vector2::new(5.0, 0.0).unwrap());
        operation(&mut doc, |doc| doc.transform_entity(circle, shift)).unwrap();
        let along = |(x, y): (f64, f64)| (x + 5.0, y);
        assert_eq!(points(&doc, d), [along(first), along(second), (5.0, 0.0)]);
    }
    // Turned alone, round the center: it is on the circle, but no longer
    // where it was tied, as with any other object.
    let mut doc = Document::new();
    let (_, d) = by_circle(&mut doc, (0.0, 40.0));
    operation(&mut doc, |doc| doc.transform_entity(d, turn)).unwrap();
    assert!(written(&doc, d).references[0].is_empty());
}

#[test]
fn an_angle_by_a_circle_is_saved_followed_again_and_continued() {
    let dir = std::env::temp_dir().join(format!("arq-dimcircle-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut doc = Document::new();
    let (circle, d) = by_circle(&mut doc, (0.0, 40.0));
    let next = doc
        .add_chained_dimension(
            &crate::dimension_chain::ChainedDimensionSpec {
                base: d,
                from: 1,
                point: p(-60.0, 0.0),
                continued: true,
            },
            None,
        )
        .unwrap()[0];
    for name in ["circle.dwg", "circle.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(
            back.is_associative(d) && back.is_associative(next),
            "{name}"
        );
        let shift = Transform2::translation(Vector2::new(10.0, 5.0).unwrap());
        operation(&mut back, |doc| doc.transform_entity(circle, shift)).unwrap();
        let moved = [(50.0, 5.0), (10.0, 45.0), (10.0, 5.0)];
        assert_eq!(points(&back, d), moved, "{name}");
        let [first, _, vertex] = points(&back, next);
        assert_eq!([first, vertex], [moved[1], moved[2]], "{name}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}
