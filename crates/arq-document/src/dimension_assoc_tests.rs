//! Associative dimensions following their objects (ADR 0059 D4, delivery
//! 4a), with associations written as AutoCAD's samples write them.

use std::f64::consts::{FRAC_PI_2, PI};

use acadrust::entities::{Dimension, LwPolyline};
use acadrust::objects::ObjectType;
use acadrust::objects::{AssocDimensionAssociation, AssocDimensionReference, AssociativeData};
use acadrust::types::{Vector2 as CadVector2, Vector3};
use acadrust::{EntityType, Handle};
use arq_geometry::{Arc, Circle, Line, Point2, Transform2, Vector2};

use super::*;
use crate::associativity_support::associate_with;
use crate::change::Change;
use crate::dimension_edit::{
    DIMENSION_FIRST, DIMENSION_LINE_FIRST, DIMENSION_SECOND, DIMENSION_TEXT,
};
use crate::dimensions::DimensionSpec;
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentResult};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(a: (f64, f64), b: (f64, f64)) -> PlanGeometry {
    PlanGeometry::new(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into())
}

fn shift(x: f64, y: f64) -> Transform2 {
    Transform2::translation(Vector2::new(x, y).unwrap())
}

/// A horizontal linear dimension, made as DIMLINEAR makes it.
fn linear(doc: &mut Document, a: (f64, f64), b: (f64, f64), at: (f64, f64)) -> EntityId {
    rotated(doc, a, b, at, 0.0)
}

/// A linear dimension at `rotation`.
fn rotated(
    doc: &mut Document,
    a: (f64, f64),
    b: (f64, f64),
    at: (f64, f64),
    rotation: f64,
) -> EntityId {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(a.0, a.1),
        second: p(b.0, b.1),
        location: p(at.0, at.1),
        rotation,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

fn add(doc: &mut Document, plan: PlanGeometry) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    doc.add_entity(plan, zero).unwrap()
}

/// One reference: `snap` on `object` (segment `marker` of a polyline) at
/// `along`, as AutoCAD writes it.
#[derive(Clone, Copy)]
struct Ref {
    snap: u8,
    object: EntityId,
    marker: i32,
    along: f64,
    crossing: Option<EntityId>,
}

fn at(snap: u8, object: EntityId, along: f64) -> Ref {
    Ref {
        snap,
        object,
        marker: 0,
        along,
        crossing: None,
    }
}

/// `dim` made associative by `slots` (first point, second point).
fn associate(doc: &mut Document, dim: EntityId, slots: [Option<Ref>; 2]) -> Handle {
    let mut objects: Vec<Handle> = Vec::new();
    for r in slots.iter().flatten() {
        for h in std::iter::once(r.object).chain(r.crossing).map(Handle::new) {
            if !objects.contains(&h) {
                objects.push(h);
            }
        }
    }
    let handle = associate_with(doc, Handle::new(dim), &objects, |a| {
        a.references = Default::default();
        a.associativity = 0;
        for (slot, r) in slots.iter().enumerate() {
            let Some(r) = r else { continue };
            a.associativity |= 1 << slot;
            a.references[slot].push(AssocDimensionReference {
                class_name: "AcDbOsnapPointRef".into(),
                osnap_type: r.snap,
                xrefs: vec![Handle::new(r.object)],
                main_subent_type: 2,
                main_gs_marker: r.marker,
                osnap_distance: r.along,
                osnap_point: Vector3::new(0.0, 0.0, 2e50),
                intersection_objects: r.crossing.map(Handle::new).into_iter().collect(),
                intersection_subent_type: if r.crossing.is_some() { 2 } else { 0 },
                ..Default::default()
            });
        }
    });
    doc.derive_links();
    handle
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

/// The measured points and the point of its line, rounded.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 3] {
    let r = |v: Vector3| ((v.x * 1e6).round() / 1e6, (v.y * 1e6).round() / 1e6);
    match dim(doc, id) {
        Dimension::Linear(l) => [r(l.first_point), r(l.second_point), r(l.definition_point)],
        Dimension::Aligned(a) => [r(a.first_point), r(a.second_point), r(a.definition_point)],
        _ => panic!("not linear"),
    }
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

fn association(doc: &Document, handle: Handle) -> &AssocDimensionAssociation {
    match doc.cad().objects.get(&handle) {
        Some(ObjectType::Associative(o)) => match &o.data {
            AssociativeData::DimensionAssociation(a) => a,
            _ => panic!("not a dimension association"),
        },
        _ => panic!("no association"),
    }
}

/// A line from (0,0) to (100,0), measured end to end, the line at y = 20.
fn measured_line(doc: &mut Document) -> (EntityId, EntityId, Handle) {
    let measured = add(doc, line((0.0, 0.0), (100.0, 0.0)));
    let d = linear(doc, (0.0, 0.0), (100.0, 0.0), (50.0, 20.0));
    let a = associate(
        doc,
        d,
        [
            Some(at(START, measured, 0.0)),
            Some(at(ENDPOINT, measured, 1.0)),
        ],
    );
    (measured, d, a)
}

#[test]
fn a_dimension_follows_the_line_it_measures_and_undo_puts_it_back() {
    let mut doc = Document::new();
    let (measured, d, _) = measured_line(&mut doc);
    assert!(doc.is_associative(d), "the real evaluator follows it");
    assert_eq!(text(&doc, d), "100");
    let mut change = operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 0.0), (120.0, 0.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d), [(0.0, 0.0), (120.0, 0.0), (120.0, 20.0)]);
    assert_eq!(text(&doc, d), "120", "its block made again");
    assert!(doc.is_associative(d));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(points(&doc, d), [(0.0, 0.0), (100.0, 0.0), (100.0, 20.0)]);
    assert_eq!(text(&doc, d), "100");
}

#[test]
fn moving_the_object_moves_the_whole_dimension() {
    let mut doc = Document::new();
    let (measured, d, a) = measured_line(&mut doc);
    let kept = association(&doc, a).clone();
    operation(&mut doc, |doc| {
        doc.transform_entity(measured, shift(10.0, 30.0))
    })
    .unwrap();
    assert_eq!(
        points(&doc, d),
        [(10.0, 30.0), (110.0, 30.0), (110.0, 50.0)]
    );
    assert_eq!(association(&doc, a), &kept, "nothing to write again");
}

#[test]
fn the_shorter_extension_line_keeps_its_length() {
    let mut doc = Document::new();
    let measured = add(&mut doc, line((0.0, 0.0), (100.0, -40.0)));
    let d = linear(&mut doc, (0.0, 0.0), (100.0, -40.0), (50.0, 20.0));
    associate(
        &mut doc,
        d,
        [
            Some(at(START, measured, 0.0)),
            Some(at(ENDPOINT, measured, 1.0)),
        ],
    );
    // The far end moves: the line stays.
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 0.0), (100.0, -60.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[2], (100.0, 20.0));
    // The near end moves up: the line with it.
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 5.0), (100.0, -60.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[2], (100.0, 25.0));
}

#[test]
fn moving_the_dimension_alone_dissociates_it() {
    let mut doc = Document::new();
    let (measured, d, a) = measured_line(&mut doc);
    let change = operation(&mut doc, |doc| doc.transform_entity(d, shift(0.0, 50.0))).unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    assert!(!doc.is_associative(d));
    assert!(!doc.cad().objects.contains_key(&a));
    let line_entity = doc.cad().get_entity(Handle::new(measured)).unwrap();
    assert!(
        !line_entity.common().reactors.contains(&a),
        "its reactor gone"
    );
    assert_eq!(points(&doc, d)[0], (0.0, 50.0), "where it was moved");
    // Moved with its object, it stays associative.
    let mut doc = Document::new();
    let (measured, d, _) = measured_line(&mut doc);
    let change = operation(&mut doc, |doc| {
        doc.transform_entity(measured, shift(0.0, 50.0))?;
        doc.transform_entity(d, shift(0.0, 50.0))
    })
    .unwrap();
    assert!(change.summary().dissociated().is_empty());
    assert!(doc.is_associative(d));
    assert_eq!(points(&doc, d), [(0.0, 50.0), (100.0, 50.0), (100.0, 70.0)]);
}

#[test]
fn a_grip_on_one_origin_frees_that_point_only() {
    let mut doc = Document::new();
    let (measured, d, a) = measured_line(&mut doc);
    operation(&mut doc, |doc| {
        doc.set_dimension_grip(d, DIMENSION_FIRST, p(-10.0, 0.0))
    })
    .unwrap();
    assert!(doc.is_associative(d), "still by its second point");
    let kept = association(&doc, a);
    assert!(kept.references[0].is_empty() && kept.references[1].len() == 1);
    let line_entity = doc.cad().get_entity(Handle::new(measured)).unwrap();
    assert!(line_entity.common().reactors.contains(&a), "still named");
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((5.0, 0.0), (150.0, 0.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(-10.0, 0.0), (150.0, 0.0)]);
    // The other one too: no longer associative.
    let change = operation(&mut doc, |doc| {
        doc.set_dimension_grip(d, DIMENSION_SECOND, p(160.0, 0.0))
    })
    .unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    // The dimension line or text moved: its points still hold.
    let mut doc = Document::new();
    let (_, d, a) = measured_line(&mut doc);
    let kept = association(&doc, a).clone();
    operation(&mut doc, |doc| {
        doc.set_dimension_grip(d, DIMENSION_LINE_FIRST, p(0.0, 40.0))?;
        doc.set_dimension_grip(d, DIMENSION_TEXT, p(30.0, 45.0))
    })
    .unwrap();
    assert!(doc.is_associative(d));
    assert_eq!(association(&doc, a), &kept);
}

/// A closed square polyline 0..100, its vertices counterclockwise.
fn square(doc: &mut Document) -> EntityId {
    let mut poly = LwPolyline::from_points(
        [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
            .map(|(x, y)| CadVector2::new(x, y))
            .to_vec(),
    );
    poly.close();
    let h = doc
        .cad_mut()
        .add_entity(EntityType::LwPolyline(poly))
        .unwrap();
    doc.sync_entity(h.value());
    h.value()
}

fn set_vertex(doc: &mut Document, id: EntityId, index: usize, to: (f64, f64)) {
    if let Some(EntityType::LwPolyline(poly)) = doc.cad_mut().get_entity_mut(Handle::new(id)) {
        poly.vertices[index].location = CadVector2::new(to.0, to.1);
    }
    doc.sync_entity(id);
}

#[test]
fn a_polyline_segment_is_named_by_its_marker_as_autocad_writes_it() {
    let mut doc = Document::new();
    let poly = square(&mut doc);
    // Segment 2 runs from vertex 1 to vertex 2: (100,0) to (100,100).
    let d = rotated(
        &mut doc,
        (100.0, 0.0),
        (100.0, 100.0),
        (120.0, 50.0),
        FRAC_PI_2,
    );
    let segment = |snap, along| Ref {
        marker: 2,
        ..at(snap, poly, along)
    };
    associate(
        &mut doc,
        d,
        [Some(segment(START, 0.0)), Some(segment(ENDPOINT, 1.0))],
    );
    assert!(doc.is_associative(d));
    operation(&mut doc, |doc| {
        set_vertex(doc, poly, 2, (130.0, 100.0));
        Ok(())
    })
    .unwrap();
    assert_eq!(points(&doc, d)[1], (130.0, 100.0));
    // The segment closing it, 4, from vertex 3 back to vertex 0.
    let d = rotated(&mut doc, (0.0, 100.0), (0.0, 0.0), (-20.0, 50.0), FRAC_PI_2);
    let closing = |snap, along| Ref {
        marker: 4,
        ..at(snap, poly, along)
    };
    associate(
        &mut doc,
        d,
        [Some(closing(START, 0.0)), Some(closing(ENDPOINT, 1.0))],
    );
    operation(&mut doc, |doc| {
        set_vertex(doc, poly, 0, (0.0, -30.0));
        Ok(())
    })
    .unwrap();
    assert_eq!(points(&doc, d)[1], (0.0, -30.0));
}

#[test]
fn an_arcs_ends_are_kept_by_their_angle() {
    let mut doc = Document::new();
    let quarter = Arc::new(p(0.0, 0.0), 10.0, 0.0, FRAC_PI_2).unwrap();
    let arc = add(&mut doc, PlanGeometry::new(quarter.into()));
    let d = linear(&mut doc, (10.0, 0.0), (0.0, 10.0), (5.0, 20.0));
    let a = associate(
        &mut doc,
        d,
        [
            Some(at(START, arc, 0.0)),
            Some(at(ENDPOINT, arc, FRAC_PI_2)),
        ],
    );
    let half = Arc::new(p(0.0, 0.0), 10.0, 0.0, PI).unwrap();
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(arc, PlanGeometry::new(half.into()))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(10.0, 0.0), (-10.0, 0.0)]);
    let along = association(&doc, a).references[1][0].osnap_distance;
    assert!(
        (along - PI).abs() < 1e-12,
        "its angle written again: {along}"
    );
}

#[test]
fn an_arcs_end_is_an_endpoint_and_its_start_a_start_point() {
    // As ProgeCAD, which goes by the snap whatever the angle, writes them.
    let mut doc = Document::new();
    let half = Arc::new(p(700.0, 0.0), 30.0, 0.0, PI).unwrap();
    add(&mut doc, PlanGeometry::new(half.into()));
    let ends = [snapped(SnapKind::Endpoint), snapped(SnapKind::Endpoint)];
    let d = anchored(&mut doc, (670.0, 0.0), (730.0, 0.0), (700.0, 45.0), ends);
    let (_, a) = written(&doc, d);
    let kinds = [&a.references[0][0], &a.references[1][0]];
    assert_eq!(kinds.map(|r| r.osnap_type), [ENDPOINT, START]);
    assert_eq!(kinds.map(|r| r.osnap_distance), [PI, 0.0]);
}

#[test]
fn an_end_written_as_a_start_point_is_put_right_when_it_follows() {
    // Ours until 2026-12-27.
    let mut doc = Document::new();
    let quarter = Arc::new(p(0.0, 0.0), 10.0, 0.0, FRAC_PI_2).unwrap();
    let arc = add(&mut doc, PlanGeometry::new(quarter.into()));
    let d = linear(&mut doc, (10.0, 0.0), (0.0, 10.0), (5.0, 20.0));
    let a = associate(
        &mut doc,
        d,
        [Some(at(START, arc, 0.0)), Some(at(START, arc, FRAC_PI_2))],
    );
    operation(&mut doc, |doc| doc.transform_entity(arc, shift(5.0, 0.0))).unwrap();
    assert_eq!(points(&doc, d)[..2], [(15.0, 0.0), (5.0, 10.0)]);
    let kind = |slot: usize| association(&doc, a).references[slot][0].osnap_type;
    assert_eq!([kind(0), kind(1)], [START, ENDPOINT]);
}

#[test]
fn an_arcs_end_is_followed_far_from_where_it_was() {
    // Nearer to the start now than to where it was: its snap says which.
    let mut doc = Document::new();
    let quarter = Arc::new(p(0.0, 0.0), 10.0, 0.0, FRAC_PI_2).unwrap();
    let arc = add(&mut doc, PlanGeometry::new(quarter.into()));
    let d = linear(&mut doc, (10.0, 0.0), (0.0, 10.0), (5.0, 20.0));
    associate(
        &mut doc,
        d,
        [
            Some(at(START, arc, 0.0)),
            Some(at(ENDPOINT, arc, FRAC_PI_2)),
        ],
    );
    let most = Arc::new(p(0.0, 0.0), 10.0, 0.0, 1.5 * PI).unwrap();
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(arc, PlanGeometry::new(most.into()))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(10.0, 0.0), (0.0, -10.0)]);
}

#[test]
fn a_center_and_a_midpoint_follow() {
    let mut doc = Document::new();
    let circle = add(
        &mut doc,
        PlanGeometry::new(Circle::new(p(0.0, 0.0), 5.0).unwrap().into()),
    );
    let measured = add(&mut doc, line((40.0, 0.0), (60.0, 0.0)));
    let d = linear(&mut doc, (0.0, 0.0), (50.0, 0.0), (25.0, 20.0));
    associate(
        &mut doc,
        d,
        [
            Some(at(CENTER, circle, 0.0)),
            Some(at(MIDPOINT, measured, 0.5)),
        ],
    );
    operation(&mut doc, |doc| {
        doc.transform_entity(circle, shift(-10.0, 0.0))?;
        doc.set_plan_geometry(measured, line((40.0, 0.0), (80.0, 0.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(-10.0, 0.0), (60.0, 0.0)]);
}

#[test]
fn an_intersection_follows_its_crossing_and_frees_it_when_gone() {
    let mut doc = Document::new();
    let across = add(&mut doc, line((-10.0, 0.0), (10.0, 0.0)));
    let up = add(&mut doc, line((0.0, -10.0), (0.0, 10.0)));
    let far = add(&mut doc, line((50.0, -10.0), (50.0, 10.0)));
    let d = linear(&mut doc, (0.0, 0.0), (50.0, 10.0), (25.0, 30.0));
    let crossing = Ref {
        crossing: Some(up),
        ..at(INTERSECTION, across, 0.5)
    };
    associate(&mut doc, d, [Some(crossing), Some(at(ENDPOINT, far, 1.0))]);
    operation(&mut doc, |doc| doc.transform_entity(up, shift(4.0, 0.0))).unwrap();
    assert_eq!(points(&doc, d)[0], (4.0, 0.0));
    // They no longer cross: that point is free, the other still holds.
    operation(&mut doc, |doc| doc.transform_entity(up, shift(40.0, 0.0))).unwrap();
    assert_eq!(points(&doc, d)[0], (4.0, 0.0), "left where it was");
    assert!(doc.is_associative(d));
}

#[test]
fn what_the_evaluator_does_not_follow_is_kept_as_read() {
    let mut doc = Document::new();
    let measured = add(&mut doc, line((0.0, 0.0), (100.0, 0.0)));
    // A quadrant snap; a reference through a block's path of objects.
    let quadrant = linear(&mut doc, (0.0, 0.0), (100.0, 0.0), (50.0, 20.0));
    associate(&mut doc, quadrant, [Some(at(4, measured, 0.0)), None]);
    let nested = linear(&mut doc, (0.0, 0.0), (100.0, 0.0), (50.0, 30.0));
    let a = associate(&mut doc, nested, [Some(at(ENDPOINT, measured, 1.0)), None]);
    if let Some(ObjectType::Associative(o)) = doc.cad_mut().objects.get_mut(&a)
        && let AssociativeData::DimensionAssociation(x) = &mut o.data
    {
        x.references[0][0].xrefs.push(Handle::new(measured));
    }
    // One the generator does not make: an annotative one (04.14).
    let annotative = linear(&mut doc, (0.0, 0.0), (100.0, 0.0), (50.0, 40.0));
    associate(
        &mut doc,
        annotative,
        [
            Some(at(START, measured, 0.0)),
            Some(at(ENDPOINT, measured, 1.0)),
        ],
    );
    assert!(doc.is_associative(annotative), "until it is annotative");
    if let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(Handle::new(annotative)) {
        let mut record = acadrust::xdata::ExtendedDataRecord::new("AcadAnnotative");
        record
            .values
            .push(acadrust::xdata::XDataValue::Integer16(1));
        d.base_mut().common.extended_data.add_record(record);
    }
    doc.derive_links();
    assert!(!doc.is_associative(annotative));
    assert!(!doc.is_associative(quadrant));
    assert!(!doc.is_associative(nested));
    let change = operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 0.0), (150.0, 0.0)))
    })
    .unwrap();
    assert!(change.summary().dissociated().is_empty());
    assert_eq!(points(&doc, quadrant)[1], (100.0, 0.0), "as stored");
    assert!(doc.cad().objects.contains_key(&a), "kept as read");
}

#[test]
fn erasing_the_object_dissociates_and_a_followed_one_is_saved() {
    let mut doc = Document::new();
    let (measured, d, a) = measured_line(&mut doc);
    let change = operation(&mut doc, |doc| doc.delete_entity(measured)).unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    assert!(!doc.cad().objects.contains_key(&a));
    // A followed one is saved and read back still following.
    let dir = std::env::temp_dir().join(format!("arq-dimassoc-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut doc = Document::new();
    let (measured, d, _) = measured_line(&mut doc);
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 0.0), (80.0, 0.0)))
    })
    .unwrap();
    for name in ["followed.dwg", "followed.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(back.is_associative(d), "{name}");
        assert_eq!(points(&back, d)[1], (80.0, 0.0), "{name}");
        operation(&mut back, |doc| {
            doc.set_plan_geometry(measured, line((0.0, 0.0), (90.0, 0.0)))
        })
        .unwrap();
        assert_eq!(points(&back, d)[1], (90.0, 0.0), "{name}");
        assert_eq!(text(&back, d), "90", "{name}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

// Made associative by DIMLINEAR and DIMALIGNED (delivery 4b).

use arq_geometry::snap::SnapKind;

use crate::DimensionAnchor;

fn snapped(snap: SnapKind) -> Option<DimensionAnchor> {
    Some(DimensionAnchor { snap, entity: None })
}

/// A dimension made as DIMLINEAR makes it, its points picked by `anchors`.
fn anchored(
    doc: &mut Document,
    a: (f64, f64),
    b: (f64, f64),
    at: (f64, f64),
    anchors: [Option<DimensionAnchor>; 2],
) -> EntityId {
    doc.add_dimension_anchored(
        &DimensionSpec {
            aligned: false,
            first: p(a.0, a.1),
            second: p(b.0, b.1),
            location: p(at.0, at.1),
            rotation: 0.0,
            text: None,
            text_angle: None,
        },
        anchors,
    )
    .unwrap()[0]
}

/// The association written for `dim`, from its extension dictionary.
fn written(doc: &Document, dim: EntityId) -> (Handle, AssocDimensionAssociation) {
    let link = doc
        .links()
        .into_iter()
        .find(|l| l.dependent == Handle::new(dim))
        .expect("a link");
    (link.association, association(doc, link.association).clone())
}

#[test]
fn a_dimension_picked_by_endpoints_is_written_as_autocad_writes_it() {
    let mut doc = Document::new();
    let measured = add(&mut doc, line((0.0, 0.0), (100.0, 0.0)));
    let d = anchored(
        &mut doc,
        (0.0, 0.0),
        (100.0, 0.0),
        (50.0, 20.0),
        [snapped(SnapKind::Endpoint), snapped(SnapKind::Endpoint)],
    );
    assert!(doc.is_associative(d));
    let (handle, a) = written(&doc, d);
    assert_eq!(a.associativity, 3, "both slots");
    let [first, second] = [&a.references[0][0], &a.references[1][0]];
    assert_eq!(
        (
            first.osnap_type,
            first.osnap_distance,
            second.osnap_type,
            second.osnap_distance
        ),
        (START, 0.0, ENDPOINT, 1.0)
    );
    assert_eq!(first.xrefs, [Handle::new(measured)]);
    assert_eq!(first.osnap_point.z, 2e50, "the last point unset");
    // Tied as AutoCAD ties them: the dictionary's entry, the reactors.
    let entity = doc.cad().get_entity(Handle::new(d)).unwrap();
    let dictionary = entity.common().xdictionary_handle.expect("its dictionary");
    let Some(ObjectType::Dictionary(dict)) = doc.cad().objects.get(&dictionary) else {
        panic!("no dictionary");
    };
    assert!(dict.entries.contains(&("ACAD_DIMASSOC".to_owned(), handle)));
    assert!(entity.common().reactors.contains(&handle));
    let line_entity = doc.cad().get_entity(Handle::new(measured)).unwrap();
    assert!(line_entity.common().reactors.contains(&handle));
    // And it follows.
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, line((0.0, 0.0), (130.0, 0.0)))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[1], (130.0, 0.0));
}

#[test]
fn every_snap_of_d4_finds_its_object() {
    let mut doc = Document::new();
    let poly = square(&mut doc);
    let circle = add(
        &mut doc,
        PlanGeometry::new(Circle::new(p(200.0, 50.0), 10.0).unwrap().into()),
    );
    let across = add(&mut doc, line((290.0, 0.0), (310.0, 0.0)));
    let up = add(&mut doc, line((300.0, -10.0), (300.0, 10.0)));
    // A polyline's vertex and the middle of its top segment.
    let d = anchored(
        &mut doc,
        (100.0, 0.0),
        (50.0, 100.0),
        (75.0, 130.0),
        [snapped(SnapKind::Endpoint), snapped(SnapKind::Midpoint)],
    );
    let (_, a) = written(&doc, d);
    let [first, second] = [&a.references[0][0], &a.references[1][0]];
    assert_eq!(first.xrefs, [Handle::new(poly)]);
    assert_eq!(
        (first.main_gs_marker, first.osnap_distance),
        (1, 1.0),
        "segment 1's end"
    );
    assert_eq!(
        (
            second.osnap_type,
            second.main_gs_marker,
            second.osnap_distance
        ),
        (MIDPOINT, 3, 0.5),
        "the middle, at half its parameter as AutoCAD writes it"
    );
    // A circle's center and an intersection.
    let d = anchored(
        &mut doc,
        (200.0, 50.0),
        (300.0, 0.0),
        (250.0, 80.0),
        [snapped(SnapKind::Center), snapped(SnapKind::Intersection)],
    );
    let (_, a) = written(&doc, d);
    assert_eq!(a.references[0][0].xrefs, [Handle::new(circle)]);
    let crossing = &a.references[1][0];
    assert_eq!(crossing.osnap_type, INTERSECTION);
    let mut both = vec![crossing.xrefs[0], crossing.intersection_objects[0]];
    both.sort();
    assert_eq!(both, [Handle::new(across), Handle::new(up)]);
    operation(&mut doc, |doc| {
        doc.transform_entity(up, shift(5.0, 0.0))?;
        doc.transform_entity(circle, shift(0.0, -10.0))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(200.0, 40.0), (305.0, 0.0)]);
}

#[test]
fn a_point_no_object_gives_is_left_free() {
    let mut doc = Document::new();
    let measured = add(&mut doc, line((0.0, 0.0), (100.0, 0.0)));
    // The second point picked with no snap; a Quadrant is not followed.
    let d = anchored(
        &mut doc,
        (0.0, 0.0),
        (100.0, 40.0),
        (50.0, 60.0),
        [snapped(SnapKind::Endpoint), None],
    );
    let (_, a) = written(&doc, d);
    assert_eq!(a.associativity, 1);
    assert!(a.references[1].is_empty());
    let objects = doc.cad().objects.len();
    let free = anchored(
        &mut doc,
        (0.0, 50.0),
        (100.0, 50.0),
        (50.0, 70.0),
        [snapped(SnapKind::Endpoint), snapped(SnapKind::Quadrant)],
    );
    assert!(!doc.is_associative(free), "no object at (0,50); a quadrant");
    assert_eq!(doc.cad().objects.len(), objects, "nothing written");
    let _ = measured;
}

#[test]
fn the_object_picked_comes_first_among_those_through_the_point() {
    let mut doc = Document::new();
    let first = add(&mut doc, line((0.0, 0.0), (100.0, 0.0)));
    let _other = add(&mut doc, line((0.0, 0.0), (0.0, 100.0)));
    let d = anchored(
        &mut doc,
        (0.0, 0.0),
        (100.0, 0.0),
        (50.0, 20.0),
        [
            Some(DimensionAnchor {
                snap: SnapKind::Endpoint,
                entity: Some(first),
            }),
            Some(DimensionAnchor {
                snap: SnapKind::Endpoint,
                entity: Some(first),
            }),
        ],
    );
    let (_, a) = written(&doc, d);
    assert_eq!(a.references[0][0].xrefs, [Handle::new(first)]);
}

#[test]
fn dimassoc_one_or_zero_makes_none_and_undo_takes_it_away() {
    let mut doc = Document::new();
    add(&mut doc, line((0.0, 0.0), (100.0, 0.0)));
    let both = [snapped(SnapKind::Endpoint), snapped(SnapKind::Endpoint)];
    doc.set_dimension_associativity(1).unwrap();
    let d = anchored(&mut doc, (0.0, 0.0), (100.0, 0.0), (50.0, 20.0), both);
    assert!(!doc.is_associative(d));
    doc.set_dimension_associativity(2).unwrap();
    let objects = doc.cad().objects.len();
    doc.begin_change().unwrap();
    let d = anchored(&mut doc, (0.0, 0.0), (100.0, 0.0), (50.0, 30.0), both);
    let mut change = doc.commit_change().unwrap();
    assert!(doc.is_associative(d));
    doc.undo_change(&mut change).unwrap();
    assert!(doc.links().is_empty());
    assert_eq!(doc.cad().objects.len(), objects, "its association gone too");
}

#[test]
fn a_dimension_made_associative_is_saved_and_followed_again() {
    let dir = std::env::temp_dir().join(format!("arq-dimassoc-made-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut doc = Document::new();
    let poly = square(&mut doc);
    let d = anchored(
        &mut doc,
        (0.0, 0.0),
        (100.0, 0.0),
        (50.0, -20.0),
        [snapped(SnapKind::Endpoint), snapped(SnapKind::Endpoint)],
    );
    for name in ["made.dwg", "made.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(back.is_associative(d), "{name}");
        operation(&mut back, |doc| {
            set_vertex(doc, poly, 1, (120.0, 0.0));
            Ok(())
        })
        .unwrap();
        assert_eq!(points(&back, d)[1], (120.0, 0.0), "{name}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn a_nearest_point_follows_a_circle_and_is_kept_as_read_elsewhere() {
    let mut doc = Document::new();
    let circle = add(
        &mut doc,
        PlanGeometry::new(Circle::new(p(0.0, 0.0), 5.0).unwrap().into()),
    );
    let measured = add(&mut doc, line((40.0, 0.0), (60.0, 0.0)));
    let d = linear(&mut doc, (5.0, 0.0), (50.0, 0.0), (25.0, 20.0));
    associate(&mut doc, d, [Some(at(NEAREST, circle, 0.0)), None]);
    operation(&mut doc, |doc| {
        doc.transform_entity(circle, shift(-10.0, 3.0))
    })
    .unwrap();
    assert_eq!(points(&doc, d)[..2], [(-5.0, 3.0), (50.0, 0.0)]);
    // On a line its place is not known from a sample: not followed, and
    // nothing of it lost.
    let other = linear(&mut doc, (0.0, 50.0), (50.0, 0.0), (25.0, 20.0));
    let handle = associate(&mut doc, other, [None, Some(at(NEAREST, measured, 0.5))]);
    assert!(!doc.is_associative(other));
    operation(&mut doc, |doc| {
        doc.transform_entity(measured, shift(0.0, 5.0))
    })
    .unwrap();
    assert_eq!(points(&doc, other)[1], (50.0, 0.0));
    assert!(doc.cad().objects.contains_key(&handle));
}
