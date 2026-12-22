//! Tests of REGION in the document (a submodule of `regions`): loops made
//! regions written in ACIS, their objects erased as DELOBJ says, the rest
//! left or rejected.

use acadrust::EntityType;
use acadrust::entities::{Circle, Line as CodecLine, LwPolyline, Text};
use acadrust::types::{Vector2, Vector3};

use super::*;

fn drawing(entities: Vec<EntityType>) -> (Document, Vec<EntityId>) {
    let mut cad = acadrust::CadDocument::new();
    let ids = entities
        .into_iter()
        .map(|e| cad.add_entity(e).unwrap().value())
        .collect();
    (Document::from_engine(cad), ids)
}

fn polyline(points: &[(f64, f64, f64)], closed: bool) -> EntityType {
    let mut p = LwPolyline::new();
    for &(x, y, bulge) in points {
        p.add_point_with_bulge(Vector2::new(x, y), bulge);
    }
    p.is_closed = closed;
    EntityType::LwPolyline(p)
}

fn line(a: (f64, f64, f64), b: (f64, f64, f64)) -> EntityType {
    EntityType::Line(CodecLine::from_points(
        Vector3::new(a.0, a.1, a.2),
        Vector3::new(b.0, b.1, b.2),
    ))
}

fn circle(x: f64, y: f64, z: f64, r: f64) -> EntityType {
    let mut c = Circle::new();
    c.center = Vector3::new(x, y, z);
    c.radius = r;
    EntityType::Circle(c)
}

/// A region's extent in plan and its height: min x, min y, max x, max y, z;
/// an arc reaches out to its quarter points between its ends.
fn extent(doc: &Document, id: EntityId) -> [f64; 5] {
    use std::f64::consts::{FRAC_PI_2, TAU};
    let body = doc.solid(id).unwrap().unwrap();
    let mut points: Vec<(f64, f64)> = body
        .vertices()
        .iter()
        .map(|v| (v.point.x(), v.point.y()))
        .collect();
    for e in body.edges() {
        let Some(arq_kernel::Curve::Ellipse(c)) = &e.curve else {
            continue;
        };
        let (cx, cy, r) = (c.center().x(), c.center().y(), c.major().length());
        let angle = |v| {
            let p = body.vertex(v).point;
            (p.y() - cy).atan2(p.x() - cx)
        };
        // Counterclockwise from one end to the other.
        let (from, to) = if e.reversed {
            (angle(e.end), angle(e.start))
        } else {
            (angle(e.start), angle(e.end))
        };
        let to = if to <= from { to + TAU } else { to };
        for k in -4..12 {
            let t = f64::from(k) * FRAC_PI_2;
            if t > from && t < to {
                points.push((cx + r * t.cos(), cy + r * t.sin()));
            }
        }
    }
    let round = |v: f64| (v * 1e9).round() / 1e9;
    let min = |f: fn(&(f64, f64)) -> f64| round(points.iter().map(f).fold(f64::INFINITY, f64::min));
    let max =
        |f: fn(&(f64, f64)) -> f64| round(points.iter().map(f).fold(f64::NEG_INFINITY, f64::max));
    [
        min(|p| p.0),
        min(|p| p.1),
        max(|p| p.0),
        max(|p| p.1),
        round(body.vertices()[0].point.z()),
    ]
}

fn kind(doc: &Document, id: EntityId) -> Option<&'static str> {
    doc.entity(id).map(|e| e.kind())
}

#[test]
fn a_closed_polyline_becomes_a_region_on_its_layer_and_is_erased() {
    // A 4 by 2 rectangle whose right side bulges out a half circle.
    let mut outline = polyline(
        &[
            (0.0, 0.0, 0.0),
            (4.0, 0.0, 1.0),
            (4.0, 2.0, 0.0),
            (0.0, 2.0, 0.0),
        ],
        true,
    );
    outline.as_entity_mut().set_layer("MUROS".to_owned());
    let (mut doc, ids) = drawing(vec![outline]);
    assert!(doc.delete_objects(), "DELOBJ is 1 by default");
    let made = doc.make_regions(&ids).unwrap();
    assert_eq!(made.regions.len(), 1);
    assert!(made.rejected.is_empty());
    let region = made.regions[0];
    let entity = doc.entity(region).unwrap();
    assert_eq!((entity.kind(), entity.layer()), ("REGION", "MUROS"));
    let body = doc.solid(region).unwrap().unwrap();
    assert_eq!((body.faces().len(), body.edges().len()), (1, 4));
    assert_eq!(extent(&doc, region), [0.0, 0.0, 5.0, 2.0, 0.0]);
    assert_eq!(kind(&doc, ids[0]), None, "the polyline is erased");
    // Written as AutoCAD writes a region: its face seen from both sides.
    let Some(EntityType::Region(r)) = doc.cad().get_entity(handle(region)) else {
        panic!("not a region");
    };
    assert!(r.acis_data.sat_data.contains("forward double out"));
}

#[test]
fn lines_and_arcs_meeting_at_their_ends_make_one_region_each_loop() {
    let mut arc = acadrust::entities::Arc::new();
    arc.center = Vector3::new(10.0, 0.0, 3.0);
    arc.radius = 1.0;
    arc.start_angle = 0.0;
    arc.end_angle = std::f64::consts::PI;
    let (mut doc, ids) = drawing(vec![
        // A triangle of lines at height 0, out of order.
        line((0.0, 0.0, 0.0), (3.0, 0.0, 0.0)),
        line((0.0, 3.0, 0.0), (0.0, 0.0, 0.0)),
        line((3.0, 0.0, 0.0), (0.0, 3.0, 0.0)),
        // A half disc at height 3: an arc and its chord.
        EntityType::Arc(arc),
        line((9.0, 0.0, 3.0), (11.0, 0.0, 3.0)),
        // A circle.
        circle(20.0, 0.0, 0.0, 2.0),
    ]);
    let made = doc.make_regions(&ids).unwrap();
    assert_eq!(made.regions.len(), 3);
    assert!(made.rejected.is_empty());
    let mut extents: Vec<[f64; 5]> = made.regions.iter().map(|&r| extent(&doc, r)).collect();
    extents.sort_by(|a, b| a[0].total_cmp(&b[0]));
    assert_eq!(
        extents,
        [
            [0.0, 0.0, 3.0, 3.0, 0.0],
            [9.0, 0.0, 11.0, 1.0, 3.0],
            [18.0, -2.0, 22.0, 2.0, 0.0],
        ]
    );
    assert!(ids.iter().all(|&id| kind(&doc, id).is_none()));
}

#[test]
fn delobj_0_keeps_the_objects_and_extrude_follows_it() {
    let square = || {
        polyline(
            &[
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (1.0, 1.0, 0.0),
                (0.0, 1.0, 0.0),
            ],
            true,
        )
    };
    let (mut doc, ids) = drawing(vec![square(), square()]);
    doc.set_delete_objects(false);
    assert!(!doc.delete_objects());
    let made = doc.make_regions(&ids[..1]).unwrap();
    assert_eq!(made.regions.len(), 1);
    assert_eq!(kind(&doc, ids[0]), Some("LWPOLYLINE"), "kept");
    let extruded = doc.extrude_entities(&ids[1..], 2.0).unwrap();
    assert_eq!(extruded.solids.len(), 1);
    assert_eq!(kind(&doc, ids[1]), Some("LWPOLYLINE"), "kept");
    doc.set_delete_objects(true);
    doc.extrude_entities(&ids[1..], 2.0).unwrap();
    assert_eq!(kind(&doc, ids[1]), None, "erased again");
}

#[test]
fn crossing_or_open_objects_make_no_region_and_stay() {
    let mut text = Text::new();
    text.value = "A".into();
    let (mut doc, ids) = drawing(vec![
        // A bow tie: a closed polyline crossing itself, rejected.
        polyline(
            &[
                (0.0, 0.0, 0.0),
                (2.0, 2.0, 0.0),
                (2.0, 0.0, 0.0),
                (0.0, 2.0, 0.0),
            ],
            true,
        ),
        // A # of lines crossing past their ends: no loop, left alone.
        line((9.0, 0.0, 0.0), (13.0, 0.0, 0.0)),
        line((9.0, 2.0, 0.0), (13.0, 2.0, 0.0)),
        line((10.0, -1.0, 0.0), (10.0, 3.0, 0.0)),
        line((12.0, -1.0, 0.0), (12.0, 3.0, 0.0)),
        // A square of lines whose last side is at another height.
        line((20.0, 0.0, 0.0), (21.0, 0.0, 0.0)),
        line((21.0, 0.0, 0.0), (21.0, 1.0, 0.0)),
        line((21.0, 1.0, 0.0), (20.0, 1.0, 0.0)),
        line((20.0, 1.0, 5.0), (20.0, 0.0, 5.0)),
        // Not a curve at all.
        EntityType::Text(text),
    ]);
    let before = doc.entities().len();
    let made = doc.make_regions(&ids).unwrap();
    assert!(made.regions.is_empty());
    assert_eq!(made.rejected, [ids[0]]);
    assert_eq!(doc.entities().len(), before, "nothing made or erased");
}

#[test]
fn lines_making_a_loop_that_crosses_itself_are_rejected() {
    // Four lines meeting at their ends as a bow tie.
    let (mut doc, ids) = drawing(vec![
        line((0.0, 0.0, 0.0), (2.0, 2.0, 0.0)),
        line((2.0, 2.0, 0.0), (2.0, 0.0, 0.0)),
        line((2.0, 0.0, 0.0), (0.0, 2.0, 0.0)),
        line((0.0, 2.0, 0.0), (0.0, 0.0, 0.0)),
    ]);
    let made = doc.make_regions(&ids).unwrap();
    assert!(made.regions.is_empty());
    let mut rejected = made.rejected.clone();
    rejected.sort_unstable();
    let mut all = ids.clone();
    all.sort_unstable();
    assert_eq!(rejected, all);
    assert!(ids.iter().all(|&id| kind(&doc, id) == Some("LINE")));
}

#[test]
fn a_region_is_saved_and_reads_back_as_a_region() {
    let dir = tempfile::tempdir().unwrap();
    let (mut doc, ids) = drawing(vec![circle(5.0, 5.0, 1.5, 2.0)]);
    doc.make_regions(&ids).unwrap();
    for ext in ["dwg", "dxf"] {
        let path = dir.path().join(format!("region.{ext}"));
        doc.save(&path).unwrap_or_else(|e| panic!("{ext}: {e}"));
        let back = Document::open(&path).unwrap();
        let regions: Vec<_> = back
            .entities()
            .into_iter()
            .filter(|e| e.kind() == "REGION")
            .collect();
        assert_eq!(regions.len(), 1, "{ext}");
        assert_eq!(
            extent(&back, regions[0].id()),
            [3.0, 3.0, 7.0, 7.0, 1.5],
            "{ext}"
        );
    }
}

#[test]
fn an_id_the_drawing_does_not_hold_changes_nothing() {
    let (mut doc, ids) = drawing(vec![circle(0.0, 0.0, 0.0, 1.0)]);
    assert!(matches!(
        doc.make_regions(&[ids[0], 999_999]),
        Err(DocumentError::EntityNotFound(999_999))
    ));
    assert_eq!(kind(&doc, ids[0]), Some("CIRCLE"));
    assert_eq!(doc.entities().len(), 1);
}
