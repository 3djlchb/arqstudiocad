//! Tests of the polylines the own model owns (a submodule of
//! `owned_polyline`).

use acadrust::EntityType;
use acadrust::entities::LwPolyline;
use acadrust::types::{Vector2 as CodecPoint, Vector3};
use arq_geometry::{
    Bounds2, CornerCut, Geometry2, Line, Point2, Tolerance, Transform2, Vector2, chain_paths,
};

use super::OwnedPolyline;
use crate::document::Document;
use crate::entity::{EntityId, PlanGeometry, PolylineStyle};
use crate::error::DocumentError;
use crate::matching::MatchSettings;
use crate::ocs::PlanNormal;
use crate::translate::handle;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// An open path of two segments, the first an arc of half a circle.
const PATH: [(f64, f64, f64); 3] = [(0.0, 0.0, 1.0), (10.0, 0.0, 0.0), (10.0, 8.0, 0.0)];

fn path() -> Vec<(Point2, f64)> {
    PATH.iter().map(|&(x, y, b)| (p(x, y), b)).collect()
}

/// A drawing with [`PATH`], open.
fn sample() -> (Document, EntityId) {
    let mut doc = Document::new();
    let id = doc.add_polyline(&path(), false).unwrap();
    (doc, id)
}

/// A square of side 10, closed.
fn square(doc: &mut Document) -> EntityId {
    let corners = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
    let corners: Vec<_> = corners.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    doc.add_polyline(&corners, true).unwrap()
}

/// `polyline` put in `doc` as a reader leaves it.
fn put(doc: &mut Document, polyline: LwPolyline) -> EntityId {
    let entity = EntityType::LwPolyline(polyline);
    let id = doc.cad_mut().add_entity(entity).unwrap().value();
    doc.sync_entity(id);
    id
}

/// The engine's record of polyline `id`.
fn raw(doc: &mut Document, id: EntityId) -> &mut LwPolyline {
    match doc.cad_mut().get_entity_mut(handle(id)) {
        Some(EntityType::LwPolyline(polyline)) => polyline,
        _ => panic!("not a polyline"),
    }
}

/// [`PATH`] on a plane facing `up` or down, 3 along its normal.
fn on_plane(up: bool) -> LwPolyline {
    let mut polyline = LwPolyline::new();
    for (x, y, bulge) in PATH {
        polyline.add_point_with_bulge(CodecPoint::new(x, y), bulge);
    }
    polyline.elevation = 3.0;
    polyline.normal = Vector3::new(0.0, 0.0, if up { 1.0 } else { -1.0 });
    polyline
}

fn in_step(doc: &Document, after: &str) {
    let problems = doc.check_model();
    assert!(problems.is_empty(), "after {after}: {problems:?}");
}

fn detail(doc: &Document, id: EntityId, name: &str) -> String {
    let entity = doc.entity(id).unwrap();
    let found = entity.details().iter().find(|(n, _)| n == name);
    found.expect("the detail").1.clone()
}

/// Alike to a millionth.
fn close(a: Bounds2, b: Bounds2) -> bool {
    let near = |a: Point2, b: Point2| a.distance_to(b) <= 1e-6 * (1.0 + a.x().abs() + a.y().abs());
    near(a.min(), b.min()) && near(a.max(), b.max())
}

#[test]
fn the_model_owns_a_polyline_whole() {
    let mut doc = Document::new();
    let style = PolylineStyle {
        elevation: 2.0,
        thickness: 3.0,
        width: 0.5,
    };
    let id = doc.add_polyline_with(&path(), true, style).unwrap();
    let owned = doc.owned_polyline(id).expect("owned by the model");
    let seen: Vec<_> = owned
        .vertices()
        .iter()
        .map(|v| (v.point, v.bulge))
        .collect();
    assert_eq!(seen, path());
    assert!(owned.is_closed());
    assert_eq!(
        (owned.elevation(), owned.thickness(), owned.constant_width()),
        (2.0, 3.0, 0.5)
    );
    in_step(&doc, "adding it");
}

#[test]
fn a_polyline_facing_down_is_owned_in_the_world() {
    let mut doc = Document::new();
    let id = put(&mut doc, on_plane(false));
    let owned = doc.owned_polyline(id).unwrap();
    let seen: Vec<_> = owned
        .vertices()
        .iter()
        .map(|v| (v.point, v.bulge))
        .collect();
    // X turned round, and with it the way its arc goes.
    assert_eq!(
        seen,
        [
            (p(0.0, 0.0), -1.0),
            (p(-10.0, 0.0), 0.0),
            (p(-10.0, 8.0), 0.0)
        ]
    );
    assert_eq!((owned.normal, owned.elevation()), (PlanNormal::Down, 3.0));
}

#[test]
fn reads_come_from_the_model() {
    let (mut doc, id) = sample();
    let bounds = doc.entity(id).unwrap().bounds();
    // Change the engine's record behind the model's back.
    let engine = raw(&mut doc, id);
    engine.vertices[2].location.y = 99.0;
    engine.is_closed = true;
    engine.thickness = 7.0;

    assert_eq!(doc.entity(id).unwrap().bounds(), bounds);
    assert_eq!(doc.entity_reach(id), bounds);
    assert_eq!(detail(&doc, id, "Closed"), "false");
    assert_eq!(detail(&doc, id, "Thickness"), "0.000000");
    assert_eq!(doc.grips(&[id])[2].point, p(10.0, 8.0));
    assert_eq!(doc.polyline_in_world(id).unwrap().vertices, path());
    assert!(!doc.polyline_in_world(id).unwrap().closed);
    let (joined, _) = doc.join_path(id).unwrap();
    assert_eq!(joined.vertices, path());
    assert_eq!(
        doc.check_model(),
        [format!("entity {id}: not as the engine has it")]
    );
}

#[test]
fn every_edit_reaches_the_model() {
    let (mut doc, id) = sample();
    let moved = |doc: &Document, id| doc.owned_polyline(id).unwrap().vertices()[2].point;

    doc.set_polyline_vertex(id, 2, p(10.0, 6.0)).unwrap();
    in_step(&doc, "moving a vertex");
    assert_eq!(moved(&doc, id), p(10.0, 6.0));

    let shift = Transform2::translation(Vector2::new(1.0, 2.0).unwrap());
    doc.transform_entity(id, shift).unwrap();
    in_step(&doc, "moving it");
    assert_eq!(moved(&doc, id), p(11.0, 8.0));

    let around = Bounds2::new(p(10.5, 7.5), p(11.5, 8.5));
    doc.stretch_entity(id, &[around], Vector2::new(0.0, 1.0).unwrap())
        .unwrap();
    in_step(&doc, "stretching it");
    assert_eq!(moved(&doc, id), p(11.0, 9.0));

    let copy = doc.copy_entity(id).unwrap();
    in_step(&doc, "copying it");
    assert_eq!(doc.owned_polyline(copy), doc.owned_polyline(id));

    let edge: Geometry2 = Line::new(p(0.0, 20.0), p(20.0, 20.0)).unwrap().into();
    doc.extend_polyline(id, p(11.0, 9.0), &[edge]).unwrap();
    in_step(&doc, "extending it");
    assert_eq!(moved(&doc, id), p(11.0, 20.0));

    let edge: Geometry2 = Line::new(p(0.0, 12.0), p(20.0, 12.0)).unwrap().into();
    doc.trim_polyline(id, p(11.0, 15.0), &[edge], false)
        .unwrap();
    in_step(&doc, "trimming it");
    assert_eq!(moved(&doc, id), p(11.0, 12.0));

    let offset = doc.offset_polyline(id, Some(1.0), p(20.0, 10.0)).unwrap();
    in_step(&doc, "offsetting it");
    assert_eq!(moved(&doc, offset), p(12.0, 12.0));

    let pieces = doc.break_polyline(id, p(11.0, 5.0), p(11.0, 6.0)).unwrap();
    in_step(&doc, "breaking it");
    assert_eq!(pieces.len(), 2);

    let corners = square(&mut doc);
    doc.cut_polyline_corners(corners, CornerCut::Chamfer(1.0, 1.0), None)
        .unwrap();
    in_step(&doc, "cutting its corners");
    assert_eq!(doc.owned_polyline(corners).unwrap().vertices().len(), 8);

    doc.delete_entity(corners).unwrap();
    in_step(&doc, "erasing it");
    assert!(doc.owned_polyline(corners).is_none());
}

#[test]
fn matching_gives_the_model_the_width_and_the_thickness() {
    let (mut doc, id) = sample();
    let style = PolylineStyle {
        thickness: 4.0,
        width: 0.5,
        ..PolylineStyle::default()
    };
    let source = doc.add_polyline_with(&path(), false, style).unwrap();
    assert!(
        doc.match_properties(source, id, MatchSettings::ALL)
            .unwrap()
    );
    let owned = doc.owned_polyline(id).unwrap();
    assert_eq!((owned.constant_width(), owned.thickness()), (0.5, 4.0));
    in_step(&doc, "matching it");
}

#[test]
fn broken_and_joined_again_it_keeps_its_widths() {
    let mut doc = Document::new();
    let mut polyline = LwPolyline::new();
    for (x, start, end) in [(0.0, 0.0, 2.0), (10.0, 1.0, 1.0), (20.0, 0.0, 0.0)] {
        polyline.add_point(CodecPoint::new(x, 0.0));
        let vertex = polyline.vertices.last_mut().unwrap();
        (vertex.start_width, vertex.end_width) = (start, end);
    }
    polyline.common.layer = "0".to_owned();
    let id = put(&mut doc, polyline);
    let widths = |doc: &Document, id| doc.owned_polyline(id).unwrap().widths();

    // Broken at the middle of the first segment, where it is 1 wide.
    let at = p(5.0, 0.0);
    let pieces = doc.break_polyline(id, at, at).unwrap();
    in_step(&doc, "breaking it");
    assert_eq!(pieces.len(), 2);
    assert_eq!(widths(&doc, pieces[0])[0], (0.0, 1.0));
    assert_eq!(widths(&doc, pieces[1])[..2], [(1.0, 2.0), (1.0, 1.0)]);

    let (first, height) = doc.join_path(pieces[0]).unwrap();
    let (second, _) = doc.join_path(pieces[1]).unwrap();
    let chain = chain_paths(&first, &[second], Tolerance::DEFAULT);
    let joined = doc
        .write_joined_polyline(pieces[0], &chain, height)
        .unwrap();
    in_step(&doc, "joining them");
    assert_eq!(
        widths(&doc, joined)[..3],
        [(0.0, 1.0), (1.0, 2.0), (1.0, 1.0)]
    );
}

#[test]
fn undo_and_redo_keep_the_polyline_in_step() {
    let (mut doc, id) = sample();
    let before = doc.owned_polyline(id).cloned();
    doc.begin_change().unwrap();
    doc.set_polyline_vertex(id, 0, p(-5.0, 0.0)).unwrap();
    let made = square(&mut doc);
    let mut change = doc.commit_change().unwrap();
    let after = doc.owned_polyline(id).cloned();
    assert_ne!(before, after);

    doc.undo_change(&mut change).unwrap();
    in_step(&doc, "undoing");
    assert_eq!(doc.owned_polyline(id).cloned(), before);
    assert!(doc.owned_polyline(made).is_none());

    doc.redo_change(&mut change).unwrap();
    in_step(&doc, "redoing");
    assert_eq!(doc.owned_polyline(id).cloned(), after);
    assert!(doc.owned_polyline(made).is_some());
}

#[test]
fn a_snapshot_keeps_the_polylines_as_they_were() {
    let (mut doc, id) = sample();
    let before = doc.owned_polyline(id).cloned();
    let mut snapshot = doc.snapshot();
    doc.set_polyline_vertex(id, 0, p(-5.0, 0.0)).unwrap();
    assert_ne!(doc.owned_polyline(id).cloned(), before);
    assert_eq!(snapshot.owned_polyline(id).cloned(), before);
    snapshot.delete_entity(id).unwrap();
    assert!(doc.owned_polyline(id).is_some());
    in_step(&doc, "a snapshot");
    in_step(&snapshot, "its own edit");
}

#[test]
fn its_box_is_that_of_what_is_drawn() {
    let mut doc = Document::new();
    let mut shapes = Vec::new();
    for up in [true, false] {
        for closed in [true, false] {
            for bulge in [0.0, 1e-9, 0.2, -0.7, 1.0, -3.0] {
                for (constant, start, end) in [(0.0, 0.0, 0.0), (0.8, 0.0, 0.0), (0.0, 0.2, 1.5)] {
                    let mut polyline = on_plane(up);
                    polyline.is_closed = closed;
                    polyline.constant_width = constant;
                    for v in &mut polyline.vertices {
                        v.bulge = bulge;
                        (v.start_width, v.end_width) = (start, end);
                    }
                    shapes.push(polyline);
                }
            }
        }
    }
    // Two vertices on one point, and one alone.
    let mut repeated = on_plane(true);
    repeated.vertices.insert(1, repeated.vertices[0]);
    shapes.push(repeated);
    for polyline in shapes {
        let drawn = doc.drawn_extent(&EntityType::LwPolyline(polyline.clone()));
        let said = format!("{polyline:?}");
        let id = put(&mut doc, polyline);
        let own = doc.entity(id).unwrap().bounds().unwrap();
        assert!(close(own, drawn.unwrap()), "{own:?} {drawn:?} {said}");
    }
}

#[test]
fn a_mirrored_polyline_is_offset_in_the_world_and_keeps_its_plane() {
    let mut doc = Document::new();
    let mut polyline = on_plane(false);
    for (k, v) in polyline.vertices.iter_mut().enumerate() {
        v.bulge = 0.0;
        v.start_width = k as f64;
    }
    let id = put(&mut doc, polyline);
    let made = doc.offset_polyline(id, Some(1.0), p(-5.0, 5.0)).unwrap();
    in_step(&doc, "offsetting it");
    let engine = raw(&mut doc, made).clone();
    let at: Vec<_> = engine.vertices.iter().map(|v| v.location).collect();
    // World (0, 1), (-9, 1), (-9, 8), in its own coordinates.
    for (at, (x, y)) in at.iter().zip([(0.0, 1.0), (9.0, 1.0), (9.0, 8.0)]) {
        assert!((at.x - x).abs() < 1e-9 && (at.y - y).abs() < 1e-9, "{at:?}");
    }
    assert_eq!((engine.normal.z, engine.elevation), (-1.0, 3.0));
    let widths: Vec<_> = engine.vertices.iter().map(|v| v.start_width).collect();
    assert_eq!(widths, [0.0, 1.0, 2.0]);
}

#[test]
fn what_the_model_cannot_hold_stays_in_the_engine() {
    let mut doc = Document::new();
    let mut tilted = on_plane(true);
    tilted.normal = Vector3::new(1.0, 0.0, 0.0);
    let tilted = put(&mut doc, tilted);
    let mut endless = on_plane(true);
    endless.vertices[0].bulge = f64::NAN;
    let endless = put(&mut doc, endless);
    for id in [tilted, endless] {
        assert!(doc.owned_polyline(id).is_none());
        assert_eq!(doc.entity(id).unwrap().kind(), "LWPOLYLINE");
        assert_eq!(detail(&doc, id, "Vertices"), "3");
    }
    assert!(matches!(
        doc.polyline(tilted),
        Err(DocumentError::NotEditable { .. })
    ));
    assert!(matches!(
        doc.polyline(endless),
        Err(DocumentError::Geometry(_))
    ));
    in_step(&doc, "reading them");
}

#[test]
fn one_on_a_layer_the_table_lacks_is_read_from_the_engine() {
    let mut doc = Document::new();
    let mut polyline = on_plane(true);
    polyline.common.layer = "LOST".to_owned();
    let read = OwnedPolyline::read(&polyline).unwrap();
    let id = put(&mut doc, polyline);
    assert!(doc.owned_polyline(id).is_none());
    assert_eq!(doc.polyline(id).unwrap(), read);
}

#[test]
fn anything_else_is_no_polyline() {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    let line = Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let id = doc
        .add_entity(PlanGeometry::new(line.into()), layer)
        .unwrap();
    assert!(matches!(
        doc.polyline(id),
        Err(DocumentError::NotEditable { kind: "LINE", .. })
    ));
    assert!(matches!(
        doc.polyline(9_999),
        Err(DocumentError::EntityNotFound(9_999))
    ));
}

#[test]
fn what_the_model_does_not_own_survives_an_edit() {
    let (mut doc, id) = sample();
    let engine = raw(&mut doc, id);
    engine.plinegen = true;
    engine.common.linetype = "DASHED".to_owned();
    engine.vertices[1].vertex_id = 42;
    doc.set_polyline_vertex(id, 1, p(11.0, 0.0)).unwrap();
    let engine = raw(&mut doc, id);
    assert!(engine.plinegen);
    assert_eq!(engine.common.linetype, "DASHED");
    assert_eq!(engine.vertices[1].vertex_id, 42);
    in_step(&doc, "editing it");
}

#[test]
fn saved_and_opened_the_model_owns_the_same_polylines() {
    let mut doc = Document::new();
    let mut widths = on_plane(false);
    widths.is_closed = true;
    widths.thickness = 1.5;
    (widths.vertices[0].start_width, widths.vertices[0].end_width) = (0.25, 0.75);
    widths.common.layer = "0".to_owned();
    let ids = [put(&mut doc, widths), square(&mut doc)];
    let dir = tempfile::tempdir().unwrap();
    for name in ["casa.dwg", "casa.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        in_step(&back, name);
        for id in ids {
            let owned = back.owned_polyline(id);
            assert!(owned.is_some(), "{name}");
            assert_eq!(owned, doc.owned_polyline(id), "{name}");
        }
    }
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn the_samples_polylines_are_boxed_as_they_are_drawn() {
    let samples = concat!(env!("CARGO_MANIFEST_DIR"), "/../../target/corpus/libredwg");
    let mut folders = vec![std::path::PathBuf::from(samples)];
    let mut files = Vec::new();
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(folder).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                folders.push(path);
            } else {
                files.push(path);
            }
        }
    }
    let mut seen = 0;
    for file in files {
        let Ok(doc) = Document::open(&file) else {
            continue; // refused on purpose, or no drawing
        };
        for e in doc.cad().entities() {
            let id = e.common().handle.value();
            let (Some(owned), Some(drawn)) = (doc.owned_polyline(id), doc.drawn_extent(e)) else {
                continue;
            };
            let own = owned.bounds().unwrap();
            assert!(
                close(own, drawn),
                "{} {id:X}: {own:?} {drawn:?}",
                file.display()
            );
            seen += 1;
        }
    }
    println!("{seen} polylines");
    assert!(seen > 0, "no polyline in the samples");
}
