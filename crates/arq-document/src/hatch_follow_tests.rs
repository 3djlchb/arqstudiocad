//! Tests of the hatches that follow their boundary (a submodule of
//! `hatch_follow`). Sizes and places are worked out by hand.

use std::f64::consts::{FRAC_PI_2, PI};

use acadrust::entities::{Arc as CodecArc, Ellipse as CodecEllipse, LwPolyline};
use acadrust::types::{Vector2, Vector3};
use arq_geometry::{Line, Point2, Transform2, Vector2 as Offset};

use super::*;
use crate::boundary::BoundaryKind;
use crate::change::Change;
use crate::entity::Color;
use crate::hatch_areas::tests::{circle, drawing, line, p, search, square, text};
use crate::hatch_areas::{AreaSearch, FoundArea};
use crate::hatch_changed::HatchParts;
use crate::hatch_made::{HatchFill, HatchLook};

/// `entities` and the hatch of the area around `at`, found among them all.
fn hatched_by(
    entities: Vec<EntityType>,
    at: (f64, f64),
    search: AreaSearch,
) -> (Document, Vec<EntityId>, EntityId) {
    let (mut doc, ids) = drawing(entities);
    let finder = doc.area_finder(&ids, search).unwrap();
    let area = finder.at(p(at.0, at.1)).unwrap();
    let look = HatchLook::new(HatchFill::Solid);
    let mut made = Vec::new();
    operation(&mut doc, |d| {
        made = d.add_hatches(&[area], &look, false)?;
        Ok(())
    });
    (doc, ids, made[0])
}

fn hatched(entities: Vec<EntityType>, at: (f64, f64)) -> (Document, Vec<EntityId>, EntityId) {
    hatched_by(entities, at, search(Islands::Normal))
}

/// `f` and what follows from it, as one change.
fn operation(doc: &mut Document, f: impl FnOnce(&mut Document) -> DocumentResult<()>) -> Change {
    doc.begin_change().unwrap();
    f(doc).unwrap();
    doc.regenerate_dependents().unwrap();
    doc.commit_change().unwrap()
}

fn moved(doc: &mut Document, ids: &[EntityId], dx: f64, dy: f64) -> Change {
    transformed(
        doc,
        ids,
        Transform2::translation(Offset::new(dx, dy).unwrap()),
    )
}

fn transformed(doc: &mut Document, ids: &[EntityId], t: Transform2) -> Change {
    operation(doc, |d| {
        ids.iter().try_for_each(|&id| d.transform_entity(id, t))
    })
}

/// What `id` follows.
fn link(doc: &Document, id: EntityId) -> Link {
    let mut links = doc.links().into_iter();
    links.find(|link| link.dependent == handle(id)).unwrap()
}

fn read(doc: &Document, id: EntityId) -> Hatch {
    match doc.cad().get_entity(handle(id)) {
        Some(EntityType::Hatch(hatch)) => (**hatch).clone(),
        other => panic!("not a hatch: {other:?}"),
    }
}

/// The box and the size of what `id` fills.
fn fills(doc: &Document, id: EntityId) -> [f64; 5] {
    let areas = doc.areas_of_hatch(id);
    let size = areas.iter().map(FoundArea::size).sum();
    let boxes = areas.iter().map(FoundArea::bounds);
    let all = boxes.reduce(|a, b| a.union(b)).unwrap();
    let (low, high) = (all.min(), all.max());
    [low.x(), low.y(), high.x(), high.y(), size]
}

#[track_caller]
fn assert_fills(doc: &Document, id: EntityId, expected: [f64; 5]) {
    let found = fills(doc, id);
    let near = found
        .iter()
        .zip(expected)
        .all(|(a, b)| (a - b).abs() < 1e-6);
    assert!(near, "{found:?} is not {expected:?}");
}

/// The square's corner number `n` taken to (x, y).
fn corner(doc: &mut Document, id: EntityId, n: usize, x: f64, y: f64) -> Change {
    operation(doc, |d| d.set_polyline_vertex(id, n, p(x, y)))
}

/// Four lines around a square of 10, each `past` longer at both ends.
fn walls(past: f64) -> Vec<EntityType> {
    let (a, b) = (-past, 10.0 + past);
    vec![
        line((a, 0.0), (b, 0.0)),
        line((10.0, a), (10.0, b)),
        line((b, 10.0), (a, 10.0)),
        line((0.0, b), (0.0, a)),
    ]
}

#[test]
fn a_hatch_names_the_objects_of_each_loop() {
    let entities = vec![
        square(0.0, 0.0, 10.0),
        circle(5.0, 0.0, 1.0),
        text(-5.0, 0.0, 1.0, 0.0),
        circle(40.0, 0.0, 1.0),
    ];
    let (doc, ids, id) = hatched(entities, (9.0, 9.0));
    let hatch = read(&doc, id);
    let named: Vec<Vec<u64>> = hatch
        .paths
        .iter()
        .map(|path| path.boundary_handles.iter().map(|h| h.value()).collect())
        .collect();
    assert_eq!(named, [[ids[0]], [ids[1]], [ids[2]]]);
    assert!(hatch.is_associative && doc.is_hatch_associative(id));
    assert!(doc.hatch_look(id).unwrap().associative);
    // One found again names them too.
    let areas = doc.areas_of_hatch(id);
    let objects: Vec<_> = areas[0].loops.iter().map(|l| l.objects.clone()).collect();
    assert_eq!(objects, [[ids[0]], [ids[1]], [ids[2]]]);
}

#[test]
fn one_made_not_to_follow_names_nothing() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let area = finder.at(p(0.0, 0.0)).unwrap();
    let mut look = HatchLook::new(HatchFill::Solid);
    look.associative = false;
    let id = doc.add_hatches(&[area], &look, false).unwrap()[0];
    let hatch = read(&doc, id);
    assert!(!hatch.is_associative && hatch.paths[0].boundary_handles.is_empty());
    assert!(!doc.hatch_look(id).unwrap().associative);
    moved(&mut doc, &ids, 5.0, 0.0);
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, 400.0]);
}

#[test]
fn it_follows_its_boundary_in_the_same_step() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let first = read(&doc, id);
    let mut change = moved(&mut doc, &ids, 100.0, 50.0);
    assert!(change.summary().dissociated().is_empty());
    assert!(change.summary().modified().contains(&id));
    assert_fills(&doc, id, [90.0, 40.0, 110.0, 60.0, 400.0]);
    let seeds = read(&doc, id).seed_points;
    assert!(seeds.len() == 1 && (90.0..110.0).contains(&seeds[0].x));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(read(&doc, id), first);
    assert!(doc.is_hatch_associative(id));
    doc.redo_change(&mut change).unwrap();
    assert_fills(&doc, id, [90.0, 40.0, 110.0, 60.0, 400.0]);
    corner(&mut doc, ids[0], 2, 130.0, 60.0);
    assert_fills(&doc, id, [90.0, 40.0, 130.0, 60.0, 600.0]);
    transformed(
        &mut doc,
        &ids,
        Transform2::rotation(Point2::ORIGIN, FRAC_PI_2).unwrap(),
    );
    assert_fills(&doc, id, [-60.0, 90.0, -40.0, 130.0, 600.0]);
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn each_loop_follows_its_own_objects() {
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let hole = PI * 4.0;
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, 400.0 - hole]);
    let outer = read(&doc, id).paths[0].clone();
    moved(&mut doc, &ids[1..], 6.0, 0.0);
    let hatch = read(&doc, id);
    assert_eq!(hatch.paths[0], outer, "as it was");
    let island = &doc.areas_of_hatch(id)[0].loops[1];
    assert_eq!(island.kind, LoopKind::Island);
    assert!(holds(&island.vertices, p(6.0, 1.0)) && !holds(&island.vertices, p(0.0, 1.0)));
    corner(&mut doc, ids[0], 0, -30.0, -10.0);
    assert_fills(&doc, id, [-30.0, -10.0, 10.0, 10.0, 600.0 - hole]);
}

#[test]
fn lines_that_still_close_it_are_followed_and_those_that_do_not_are_left() {
    let (mut doc, ids, id) = hatched(walls(5.0), (5.0, 5.0));
    moved(&mut doc, &ids[1..2], 4.0, 0.0);
    assert_fills(&doc, id, [0.0, 0.0, 14.0, 10.0, 140.0]);
    let change = moved(&mut doc, &ids[1..2], 100.0, 0.0);
    assert_eq!(change.summary().dissociated(), [id]);
    assert_fills(&doc, id, [0.0, 0.0, 14.0, 10.0, 140.0]);
    let hatch = read(&doc, id);
    assert!(!hatch.is_associative && hatch.paths[0].boundary_handles.is_empty());
    assert!(!doc.is_hatch_associative(id));
    moved(&mut doc, &ids[1..2], -100.0, 0.0);
    assert!(!doc.is_hatch_associative(id), "not again by itself");
}

#[test]
fn undone_it_follows_them_again() {
    let (mut doc, ids, id) = hatched(walls(5.0), (5.0, 5.0));
    let mut change = moved(&mut doc, &ids[1..2], 100.0, 0.0);
    assert!(!doc.is_hatch_associative(id));
    doc.undo_change(&mut change).unwrap();
    assert!(doc.is_hatch_associative(id));
    doc.redo_change(&mut change).unwrap();
    assert!(!doc.is_hatch_associative(id));
    doc.undo_change(&mut change).unwrap();
    moved(&mut doc, &ids[2..3], 0.0, 2.0);
    assert_fills(&doc, id, [0.0, 0.0, 10.0, 12.0, 120.0]);
}

#[test]
fn an_object_erased_leaves_it_as_it_was() {
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let before = fills(&doc, id);
    let change = operation(&mut doc, |d| d.delete_entity(ids[1]));
    assert_eq!(change.summary().dissociated(), [id]);
    assert_fills(&doc, id, before);
    moved(&mut doc, &ids[..1], 5.0, 0.0);
    assert_fills(&doc, id, before);
}

#[test]
fn the_side_it_was_on_is_kept_when_what_divides_it_moves() {
    // A square cut in two by a line longer than it: the right half.
    let entities = vec![square(0.0, 0.0, 10.0), line((0.0, -20.0), (0.0, 20.0))];
    let (mut doc, ids, id) = hatched(entities, (3.0, 0.0));
    assert_fills(&doc, id, [0.0, -10.0, 10.0, 10.0, 200.0]);
    moved(&mut doc, &ids[1..], 7.0, 0.0);
    assert_fills(&doc, id, [7.0, -10.0, 10.0, 10.0, 60.0]);
    moved(&mut doc, &ids[1..], -16.0, 0.0);
    assert_fills(&doc, id, [-9.0, -10.0, 10.0, 10.0, 380.0]);
    // Far away, all of it: the left half is still the other one.
    moved(&mut doc, &ids, 1000.0, 0.0);
    assert_fills(&doc, id, [991.0, -10.0, 1010.0, 10.0, 380.0]);
    // In a mirror, that side is the left one.
    let mirror = Transform2::mirror(Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap());
    transformed(&mut doc, &ids, mirror);
    assert_fills(&doc, id, [-1010.0, -10.0, -991.0, 10.0, 380.0]);
}

#[test]
fn a_new_shape_of_its_objects_is_taken_where_it_was() {
    // Two squares that overlap: what is in both.
    let entities = vec![square(0.0, 0.0, 10.0), square(8.0, 8.0, 10.0)];
    let (mut doc, ids, id) = hatched(entities, (4.0, 4.0));
    assert_fills(&doc, id, [-2.0, -2.0, 10.0, 10.0, 144.0]);
    // It is a band now, at the bottom, with two pieces of each.
    let corners = [(-12.0, -8.0), (18.0, -8.0), (18.0, -6.0), (-12.0, -6.0)];
    operation(&mut doc, |d| {
        let mut to = (0..).zip(corners);
        to.try_for_each(|(n, (x, y))| d.set_polyline_vertex(ids[1], n, p(x, y)))
    });
    assert_fills(&doc, id, [-10.0, -8.0, 10.0, -6.0, 40.0]);
    // Inside the other, all of it: what was around the place is taken.
    corner(&mut doc, ids[1], 0, -9.0, -8.0);
    corner(&mut doc, ids[1], 3, -9.0, -6.0);
    corner(&mut doc, ids[1], 1, 9.0, -8.0);
    corner(&mut doc, ids[1], 2, 9.0, -6.0);
    assert_fills(&doc, id, [-9.0, -8.0, 9.0, -6.0, 36.0]);
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn moved_without_its_boundary_it_no_longer_follows_it() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let change = moved(&mut doc, &[id], 30.0, 0.0);
    assert_eq!(change.summary().dissociated(), [id]);
    assert_fills(&doc, id, [20.0, -10.0, 40.0, 10.0, 400.0]);
    moved(&mut doc, &ids, 1.0, 0.0);
    assert_fills(&doc, id, [20.0, -10.0, 40.0, 10.0, 400.0]);
}

#[test]
fn moved_with_its_boundary_it_still_follows_it() {
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let size = 400.0 - PI * 4.0;
    for all in [[ids[0], ids[1], id], [id, ids[1], ids[0]]] {
        let from = fills(&doc, id)[0];
        moved(&mut doc, &all, 30.0, 0.0);
        assert_fills(&doc, id, [from + 30.0, -10.0, from + 50.0, 10.0, size]);
        assert!(doc.is_hatch_associative(id));
    }
    // With part of it, it goes where its boundary is.
    moved(&mut doc, &[ids[0], id], 1.0, 0.0);
    assert_fills(&doc, id, [51.0, -10.0, 71.0, 10.0, size]);
    let island = &doc.areas_of_hatch(id)[0].loops[1];
    assert!(holds(&island.vertices, p(58.1, 0.0)), "where the disc is");
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn what_is_not_its_shape_does_not_touch_it() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let change = operation(&mut doc, |d| d.set_entity_color(ids[0], Color::Index(1)));
    assert_eq!(change.summary().modified(), [ids[0]]);
    let change = operation(&mut doc, |d| d.set_entity_color(id, Color::Index(1)));
    assert_eq!(change.summary().modified(), [id]);
    assert!(change.summary().dissociated().is_empty());
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn texts_are_followed_as_the_box_around_them() {
    let entities = vec![
        square(0.0, 0.0, 20.0),
        text(0.0, 0.0, 2.0, 0.0),
        text(1.0, 0.0, 2.0, 0.0),
    ];
    let (mut doc, ids, id) = hatched(entities, (-15.0, 0.0));
    let (whole, hatch) = (fills(&doc, id), read(&doc, id));
    assert_eq!(hatch.paths.len(), 2, "both in one box");
    assert_eq!(hatch.paths[1].boundary_handles.len(), 2);
    // Not marked as found: ProgeCAD would no longer follow the texts.
    let flags = |doc: &Document| read(doc, id).paths.iter().map(|p| p.flags.bits()).collect();
    let marked: Vec<u32> = flags(&doc);
    assert_eq!(marked, [7, 10]);
    moved(&mut doc, &ids[1..], 5.0, 5.0);
    assert_fills(&doc, id, whole);
    let followed: Vec<u32> = flags(&doc);
    assert_eq!(followed, marked, "nor once followed");
    let clear = doc.areas_of_hatch(id)[0].loops[1].vertices.clone();
    let seen = box_of(&clear).unwrap();
    assert!(seen.min().distance_to(p(5.0, 5.0)) < 1.5, "{seen:?}");
    // Two boxes are not that one.
    let change = moved(&mut doc, &ids[1..2], -15.0, -15.0);
    assert_eq!(change.summary().dissociated(), [id]);
}

#[test]
fn a_gap_that_was_closed_is_closed_again() {
    // A square of 10 whose last side ends 0.5 before the first begins.
    let mut entities = walls(0.0);
    entities[3] = line((0.0, 10.0), (0.0, 0.5));
    let gap = AreaSearch {
        gap: 0.6,
        ..search(Islands::Normal)
    };
    let (mut doc, ids, id) = hatched_by(entities, (5.0, 5.0), gap);
    assert_fills(&doc, id, [0.0, 0.0, 10.0, 10.0, 100.0]);
    moved(&mut doc, &ids, 50.0, 0.0);
    assert_fills(&doc, id, [50.0, 0.0, 60.0, 10.0, 100.0]);
    // With another shape, it is still there.
    moved(&mut doc, &ids[2..3], 0.0, -2.0);
    assert_fills(&doc, id, [50.0, 0.0, 60.0, 8.0, 80.0]);
    // A wider one is not.
    let change = moved(&mut doc, &ids[3..], 0.0, 3.0);
    assert_eq!(change.summary().dissociated(), [id]);
}

#[test]
fn curves_are_followed() {
    let mut oval = CodecEllipse::new();
    oval.center = Vector3::new(0.0, 0.0, 0.0);
    oval.major_axis = Vector3::new(4.0, 0.0, 0.0);
    oval.minor_axis_ratio = 0.5;
    let (mut doc, ids, id) = hatched(
        vec![circle(20.0, 0.0, 3.0), EntityType::Ellipse(oval)],
        (0.0, 0.0),
    );
    moved(&mut doc, &ids, 0.0, 7.0);
    let fill = fills(&doc, id);
    assert!((fill[0] + 4.0).abs() < 1e-6 && (fill[3] - 9.0).abs() < 1e-3);
    assert!((fill[4] - PI * 8.0).abs() < 0.05, "{fill:?}");
    use acadrust::entities::BoundaryEdge;
    let edges = &read(&doc, id).paths[0].edges;
    assert!(matches!(edges.as_slice(), [BoundaryEdge::EllipticArc(_)]));
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn it_goes_to_the_height_of_its_boundary() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let raise = |d: &mut Document, id: EntityId, to: f64| {
        let Some(EntityType::LwPolyline(own)) = d.cad_mut().get_entity_mut(handle(id)) else {
            panic!("no polyline");
        };
        own.elevation = to;
        d.sync_entity(id);
        Ok(())
    };
    let change = operation(&mut doc, |d| raise(d, ids[0], 7.0));
    assert!(change.summary().dissociated().is_empty());
    assert!((read(&doc, id).elevation - 7.0).abs() < 1e-9);
    assert!((doc.areas_of_hatch(id)[0].height - 7.0).abs() < 1e-9);
    // Two at different heights cannot be the boundary of one.
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let change = operation(&mut doc, |d| raise(d, ids[0], 7.0));
    assert_eq!(change.summary().dissociated(), [id]);
    assert_eq!(read(&doc, id).elevation, 0.0);
}

#[test]
fn a_hatch_seen_from_below_follows_in_its_plane() {
    let (mut doc, ids, id) = hatched(vec![square(5.0, 0.0, 10.0)], (0.0, 0.0));
    // The same area, as a mirror in space leaves it.
    let turned = |d: &mut Document| {
        let mut hatch = read(d, id);
        hatch.normal = Vector3::new(0.0, 0.0, -1.0);
        let corners = [(-15.0, -10.0), (5.0, -10.0), (5.0, 10.0), (-15.0, 10.0)];
        let mut outline = acadrust::entities::PolylineEdge::new(Vec::new(), true);
        for (x, y) in corners {
            outline.add_vertex(Vector2::new(x, y), 0.0);
        }
        hatch.paths[0].edges = vec![acadrust::entities::BoundaryEdge::Polyline(outline)];
        *d.cad_mut().get_entity_mut(handle(id)).unwrap() = EntityType::Hatch(Box::new(hatch));
        d.sync_entity(id);
        Ok(())
    };
    let change = operation(&mut doc, turned);
    assert!(change.summary().dissociated().is_empty(), "where it was");
    assert_fills(&doc, id, [-5.0, -10.0, 15.0, 10.0, 400.0]);
    moved(&mut doc, &ids, 10.0, 0.0);
    assert_fills(&doc, id, [5.0, -10.0, 25.0, 10.0, 400.0]);
    assert_eq!(read(&doc, id).normal.z, -1.0);
}

#[test]
fn copies_follow_the_copies_of_their_objects() {
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let mut copies = Vec::new();
    operation(&mut doc, |d| {
        for from in [id, ids[0], ids[1]] {
            copies.push((from, d.copy_entity(from)?));
        }
        d.associate_copies(&copies);
        Ok(())
    });
    let (hatch, outer) = (copies[0].1, copies[1].1);
    assert!(doc.is_hatch_associative(hatch));
    corner(&mut doc, outer, 0, -30.0, -10.0);
    let size = 400.0 - PI * 4.0;
    assert_fills(&doc, hatch, [-30.0, -10.0, 10.0, 10.0, size + 200.0]);
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, size]);
    // One copied without all of them follows nothing.
    let mut alone = 0;
    operation(&mut doc, |d| {
        alone = d.copy_entity(id)?;
        let square = d.copy_entity(ids[0])?;
        d.associate_copies(&[(id, alone), (ids[0], square)]);
        Ok(())
    });
    let left = read(&doc, alone);
    assert!(!left.is_associative && left.paths[0].boundary_handles.is_empty());
    corner(&mut doc, ids[0], 0, -20.0, -10.0);
    assert_fills(&doc, alone, [-10.0, -10.0, 10.0, 10.0, size]);
    assert_fills(&doc, id, [-20.0, -10.0, 10.0, 10.0, size + 100.0]);
}

#[test]
fn it_follows_its_objects_in_a_block_and_out_of_it() {
    let (mut doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let mut reference = 0;
    operation(&mut doc, |d| {
        let all = [ids[0], id, ids[1]];
        reference = d.create_block("SALA", p(0.0, 0.0), &all)?;
        Ok(())
    });
    let mut parts = Vec::new();
    operation(&mut doc, |d| {
        parts = d.explode_insert(reference)?;
        Ok(())
    });
    let kind = |id: &EntityId| doc.entity(*id).unwrap().kind();
    let of_kind = |k: &str| *parts.iter().find(|id| kind(id) == k).unwrap();
    let (hatch, outer) = (of_kind("HATCH"), of_kind("LWPOLYLINE"));
    assert!(doc.is_hatch_associative(hatch));
    corner(&mut doc, outer, 0, -30.0, -10.0);
    assert_fills(&doc, hatch, [-30.0, -10.0, 10.0, 10.0, 600.0 - PI * 4.0]);
}

#[test]
fn a_boundary_made_again_is_followed_if_it_is_asked() {
    for associate in [true, false] {
        let (mut doc, ids, id) = hatched(
            vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
            (9.0, 9.0),
        );
        let mut made = Vec::new();
        operation(&mut doc, |d| {
            made = d.make_hatch_boundary(id, BoundaryKind::Polyline, associate)?;
            Ok(())
        });
        let (follows, left) = if associate {
            (made[0], ids[0])
        } else {
            (ids[0], made[0])
        };
        let before = fills(&doc, id);
        corner(&mut doc, left, 0, -20.0, -10.0);
        assert_fills(&doc, id, before);
        corner(&mut doc, follows, 0, -30.0, -10.0);
        assert_fills(&doc, id, [-30.0, -10.0, 10.0, 10.0, 600.0 - PI * 4.0]);
    }
}

#[test]
fn it_follows_the_objects_of_the_areas_it_is_given() {
    let entities = vec![square(0.0, 0.0, 10.0), square(50.0, 0.0, 10.0)];
    let (mut doc, ids, id) = hatched(entities, (0.0, 0.0));
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let mut areas = doc.areas_of_hatch(id);
    areas.push(finder.at(p(50.0, 0.0)).unwrap());
    operation(&mut doc, |d| d.change_hatch_area(id, &areas).map(drop));
    moved(&mut doc, &ids[1..], 10.0, 0.0);
    assert_fills(&doc, id, [-10.0, -10.0, 70.0, 10.0, 800.0]);
    // Separated, each its own.
    let mut made = Vec::new();
    operation(&mut doc, |d| {
        made = d.separate_hatch(id)?;
        Ok(())
    });
    moved(&mut doc, &ids[1..], 10.0, 0.0);
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, 400.0]);
    assert_fills(&doc, made[0], [60.0, -10.0, 80.0, 10.0, 400.0]);
}

#[test]
fn it_can_be_left_without_its_objects_but_not_given_them() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let parts = HatchParts {
        associative: true,
        ..HatchParts::default()
    };
    let mut look = doc.hatch_look(id).unwrap();
    operation(&mut doc, |d| {
        d.change_hatch(id, &look, HatchParts::default()).map(drop)
    });
    assert!(doc.is_hatch_associative(id));
    look.associative = false;
    operation(&mut doc, |d| {
        d.change_hatch(id, &look, HatchParts::default()).map(drop)
    });
    assert!(doc.is_hatch_associative(id), "it was not asked");
    let change = operation(&mut doc, |d| d.change_hatch(id, &look, parts).map(drop));
    assert!(change.summary().dissociated().is_empty(), "it was asked");
    assert!(!doc.is_hatch_associative(id));
    look.associative = true;
    operation(&mut doc, |d| d.change_hatch(id, &look, parts).map(drop));
    assert!(!doc.is_hatch_associative(id));
    moved(&mut doc, &ids, 5.0, 0.0);
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, 400.0]);
}

#[test]
fn files_keep_what_it_follows() {
    let (doc, ids, id) = hatched(
        vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)],
        (9.0, 9.0),
    );
    let dir = tempfile::tempdir().unwrap();
    for name in ["a.dwg", "a.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(back.is_hatch_associative(id), "{name}");
        for &object in &ids {
            let common = back.cad().get_entity(handle(object)).unwrap().common();
            assert!(common.reactors.contains(&handle(id)), "{name}");
        }
        corner(&mut back, ids[0], 0, -30.0, -10.0);
        back.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert_fills(&back, id, [-30.0, -10.0, 10.0, 10.0, 600.0 - PI * 4.0]);
        // Once it follows nothing, nothing names it.
        operation(&mut back, |d| d.delete_entity(ids[1]));
        back.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert!(!read(&back, id).is_associative, "{name}");
        let common = back.cad().get_entity(handle(ids[0])).unwrap().common();
        assert!(!common.reactors.contains(&handle(id)), "{name}");
    }
}

#[test]
fn what_cannot_be_followed_is_kept_as_it_was_read() {
    let with = |change: &dyn Fn(&mut Hatch, &[EntityId])| {
        let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
        let mut hatch = read(&doc, id);
        change(&mut hatch, &ids);
        *doc.cad_mut().get_entity_mut(handle(id)).unwrap() = EntityType::Hatch(Box::new(hatch));
        doc.sync_entity(id);
        doc.derive_followers(vec![handle(id)]);
        (doc, ids, id)
    };
    let kept = |change: &dyn Fn(&mut Hatch, &[EntityId])| {
        let (mut doc, ids, id) = with(change);
        assert!(!doc.is_hatch_associative(id));
        let before = read(&doc, id);
        let change = moved(&mut doc, &ids, 5.0, 0.0);
        assert!(change.summary().dissociated().is_empty());
        assert_eq!(read(&doc, id), before);
    };
    kept(&|hatch, _| hatch.is_mpolygon = true);
    kept(&|hatch, _| hatch.normal = Vector3::new(0.0, 1.0, 1.0));
    kept(&|hatch, _| hatch.paths[0].boundary_handles.push(Handle::new(0xFFFF)));
    kept(&|hatch, _| {
        let own = hatch.common.handle;
        hatch.paths[0].boundary_handles.push(own);
    });
    kept(&|hatch, _| hatch.paths[0].boundary_handles.clear());
    let (doc, _, id) = with(&|hatch, ids| hatch.paths[0].boundary_handles.push(handle(ids[0])));
    assert_eq!(link(&doc, id).references.len(), 1);
}

/// Every associative hatch of the samples, as other programs made it,
/// follows its objects when they are moved.
#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn those_of_the_samples_follow_their_boundary() {
    let samples = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus");
    let mut folders = vec![samples];
    let mut followed = 0;
    while let Some(folder) = folders.pop() {
        for file in std::fs::read_dir(folder).unwrap() {
            let path = file.unwrap().path();
            if path.is_dir() {
                folders.push(path);
                continue;
            }
            let Ok(mut doc) = Document::open(&path) else {
                continue;
            };
            let is_one = |e: &&EntityType| matches!(e, EntityType::Hatch(h) if h.is_associative);
            let hatches = doc.cad().entities().filter(is_one);
            let hatches: Vec<EntityId> = hatches.map(|e| e.common().handle.value()).collect();
            for id in hatches {
                let link = link(&doc, id);
                let objects: Vec<EntityId> = link.references.iter().map(|h| h.value()).collect();
                let [left, low, right, high, size] = fills(&doc, id);
                let change = moved(&mut doc, &objects, 3.0, 2.0);
                assert!(change.summary().dissociated().is_empty(), "{path:?}");
                let there = [left + 3.0, low + 2.0, right + 3.0, high + 2.0, size];
                assert_fills(&doc, id, there);
                followed += 1;
            }
        }
    }
    assert!(followed >= 4, "only {followed}");
}

/// A disc of 5 at the origin and a chord above its center, and the hatch of
/// the smaller side.
fn segment_of_disc() -> (Document, Vec<EntityId>, EntityId) {
    let entities = vec![circle(0.0, 0.0, 5.0), line((-9.0, 3.0), (9.0, 3.0))];
    hatched(entities, (0.0, 4.0))
}

#[test]
fn the_side_of_a_chord_it_is_on_is_kept() {
    // The way round one side is the other's in a mirror: only how both
    // moved tells them apart.
    let size = 25.0 * 0.6_f64.acos() - 12.0;
    let small = |doc: &Document, id: EntityId, x: f64, low: f64| {
        assert_fills(doc, id, [x - 4.0, low, x + 4.0, low + 2.0, size]);
    };
    let (mut doc, ids, id) = segment_of_disc();
    // Over where the other side was, which is nearer to where this was.
    moved(&mut doc, &ids, 0.0, 8.0);
    small(&doc, id, 0.0, 11.0);
    let across = |y: f64| Transform2::mirror(Line::new(p(0.0, y), p(1.0, y)).unwrap());
    transformed(&mut doc, &ids, across(9.0));
    small(&doc, id, 0.0, 5.0);
    let along = Transform2::mirror(Line::new(p(20.0, 0.0), p(20.0, 1.0)).unwrap());
    transformed(&mut doc, &ids, along);
    small(&doc, id, 40.0, 5.0);
    let half = Transform2::rotation(p(40.0, 0.0), PI).unwrap();
    transformed(&mut doc, &ids, half);
    small(&doc, id, 40.0, -7.0);
    // Only the chord: by the way it goes round, on the same side of it.
    moved(&mut doc, &ids[1..], 0.0, -5.0);
    let below = 25.0 * 0.4_f64.acos() - 2.0 * 21.0_f64.sqrt();
    assert_fills(&doc, id, [35.0, -12.0, 45.0, -5.0, 25.0 * PI - below]);
}

#[test]
fn turned_with_its_boundary_it_is_there_already() {
    // Half a disc: in a mirror along its chord nothing but the hatch says
    // that it is on the other side.
    let entities = vec![circle(0.0, 0.0, 5.0), line((-9.0, 0.0), (9.0, 0.0))];
    let (mut doc, ids, id) = hatched(entities, (0.0, 4.0));
    let across = Transform2::mirror(Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap());
    transformed(&mut doc, &[ids[0], ids[1], id], across);
    assert_fills(&doc, id, [-5.0, -5.0, 5.0, 0.0, 12.5 * PI]);
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn a_circle_takes_its_loop_where_it_goes_and_to_its_size() {
    let entities = vec![square(0.0, 0.0, 10.0), circle(1.0, 2.0, 2.0)];
    let (mut doc, ids, id) = hatched(entities, (9.0, 9.0));
    let around = |radius: f64| 400.0 - PI * radius * radius;
    let square = [-10.0, -10.0, 10.0, 10.0];
    let filled = |radius| [square[0], square[1], square[2], square[3], around(radius)];
    let holds_at = |doc: &Document, at: Point2, radius: f64| {
        let hole = &doc.areas_of_hatch(id)[0].loops[1].vertices;
        let on = |far: f64| Point2::new(at.x() + far * radius, at.y()).unwrap();
        holds(hole, on(0.99)) && holds(hole, on(-0.99)) && !holds(hole, on(1.01))
    };
    assert!(holds_at(&doc, p(1.0, 2.0), 2.0));
    moved(&mut doc, &ids[1..], -4.0, 3.0);
    assert!(holds_at(&doc, p(-3.0, 5.0), 2.0));
    assert_fills(&doc, id, filled(2.0));
    // Twice its size.
    let larger = Transform2::scaling(p(-3.0, 5.0), 2.0).unwrap();
    transformed(&mut doc, &ids[1..], larger);
    assert!(holds_at(&doc, p(-3.0, 5.0), 4.0));
    assert_fills(&doc, id, filled(4.0));
    // Turned around another point, and in a mirror.
    let turned = Transform2::rotation(p(0.0, 0.0), -PI / 2.0).unwrap();
    transformed(&mut doc, &ids[1..], turned);
    assert!(holds_at(&doc, p(5.0, 3.0), 4.0));
    let across = Transform2::mirror(Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap());
    transformed(&mut doc, &ids[1..], across);
    assert!(holds_at(&doc, p(-5.0, 3.0), 4.0));
    assert_fills(&doc, id, filled(4.0));
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn a_gap_grows_with_its_boundary() {
    let mut entities = walls(0.0);
    entities[3] = line((0.0, 10.0), (0.0, 0.5));
    let gap = AreaSearch {
        gap: 0.6,
        ..search(Islands::Normal)
    };
    let (mut doc, ids, id) = hatched_by(entities, (5.0, 5.0), gap);
    let larger = Transform2::scaling(p(0.0, 0.0), 10.0).unwrap();
    transformed(&mut doc, &ids, larger);
    assert_fills(&doc, id, [0.0, 0.0, 100.0, 100.0, 10000.0]);
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn walls_at_two_heights_do_not_bound_it() {
    let (mut doc, ids, id) = hatched(walls(5.0), (5.0, 5.0));
    let change = operation(&mut doc, |d| {
        let Some(EntityType::Line(wall)) = d.cad_mut().get_entity_mut(handle(ids[0])) else {
            panic!("no line");
        };
        (wall.start.z, wall.end.z) = (3.0, 3.0);
        d.sync_entity(ids[0]);
        Ok(())
    });
    assert_eq!(change.summary().dissociated(), [id]);
    assert_fills(&doc, id, [0.0, 0.0, 10.0, 10.0, 100.0]);
}

#[test]
fn it_stays_where_its_objects_leave_it() {
    // The chord the other way round: its two sides are where they were, but
    // each is on the other side of it.
    let entities = vec![circle(0.0, 0.0, 5.0), line((-9.0, 3.0), (19.0, 3.0))];
    let (mut doc, ids, id) = hatched(entities, (0.0, 4.0));
    let before = read(&doc, id);
    let turned = Transform2::rotation(p(2.0, 3.0), PI).unwrap();
    transformed(&mut doc, &ids[1..], turned);
    assert_eq!(read(&doc, id), before);
}

#[test]
fn moved_a_little_without_its_boundary_it_is_left_there() {
    let (mut doc, _, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let change = moved(&mut doc, &[id], 3.0, 0.0);
    assert_eq!(change.summary().dissociated(), [id]);
    assert_fills(&doc, id, [-7.0, -10.0, 13.0, 10.0, 400.0]);
}

#[test]
fn moved_otherwise_than_its_boundary_it_goes_to_it() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    let by = |dx: f64| Transform2::translation(Offset::new(dx, 0.0).unwrap());
    operation(&mut doc, |d| {
        d.transform_entity(ids[0], by(1.0))?;
        d.transform_entity(id, by(50.0))
    });
    assert_fills(&doc, id, [-9.0, -10.0, 11.0, 10.0, 400.0]);
    assert!(doc.is_hatch_associative(id));
}

#[test]
fn followed_twice_in_a_change_it_starts_from_where_it_was() {
    let (mut doc, ids, id) = segment_of_disc();
    let up = Transform2::translation(Offset::new(0.0, 8.0).unwrap());
    operation(&mut doc, |d| {
        ids.iter().try_for_each(|&id| d.transform_entity(id, up))?;
        d.regenerate_dependents()?;
        ids.iter().try_for_each(|&id| d.transform_entity(id, up))
    });
    let size = 25.0 * 0.6_f64.acos() - 12.0;
    assert_fills(&doc, id, [-4.0, 19.0, 4.0, 21.0, size]);
}

/// A U of 30 x 30, with an arm of 25 and another of 3 around a slot of 2
/// down to 2, and a band across it from `low` to `high`: the U out of the
/// band, around `at`.
fn arms_and_band(at: (f64, f64), low: f64, high: f64) -> (Document, Vec<EntityId>, EntityId) {
    let mut arms = LwPolyline::new();
    let way = [
        (0.0, 0.0),
        (30.0, 0.0),
        (30.0, 30.0),
        (27.0, 30.0),
        (27.0, 2.0),
        (25.0, 2.0),
        (25.0, 30.0),
        (0.0, 30.0),
    ];
    way.iter()
        .for_each(|&(x, y)| arms.add_point(Vector2::new(x, y)));
    arms.is_closed = true;
    let mut band = LwPolyline::new();
    for (x, y) in [(-5.0, low), (35.0, low), (35.0, high), (-5.0, high)] {
        band.add_point(Vector2::new(x, y));
    }
    band.is_closed = true;
    hatched(
        vec![EntityType::LwPolyline(arms), EntityType::LwPolyline(band)],
        at,
    )
}

#[test]
fn of_the_pieces_on_the_same_side_the_one_that_goes_the_same_way_is_taken() {
    // The bottom, that joins both arms: the end of the wide arm is nearer to
    // where it was, but it does not touch them twice.
    let (mut doc, ids, id) = arms_and_band((5.0, 1.0), 25.0, 28.0);
    assert_fills(&doc, id, [0.0, 0.0, 30.0, 25.0, 30.0 * 25.0 - 2.0 * 23.0]);
    moved(&mut doc, &ids[1..], 0.0, -20.0);
    assert_fills(&doc, id, [0.0, 0.0, 30.0, 5.0, 144.0]);
}

#[test]
fn of_the_pieces_that_go_the_same_way_the_nearest_is_taken() {
    // The ends of the arms are alike.
    for (x, left, right) in [(5.0, 0.0, 25.0), (28.0, 27.0, 30.0)] {
        let (mut doc, ids, id) = arms_and_band((x, 29.0), 20.0, 25.0);
        moved(&mut doc, &ids[1..], 0.0, -5.0);
        let size = (right - left) * 10.0;
        assert_fills(&doc, id, [left, 20.0, right, 30.0, size]);
    }
}

#[test]
fn an_arc_in_a_mirror_takes_it_along() {
    // Half a disc and what divides it: in a mirror its way round is another.
    let mut arc = CodecArc::new();
    (arc.radius, arc.start_angle, arc.end_angle) = (5.0, 0.0, PI);
    let entities = vec![
        EntityType::Arc(arc),
        line((-9.0, 0.0), (9.0, 0.0)),
        line((3.0, -1.0), (3.0, 9.0)),
    ];
    let (mut doc, ids, id) = hatched(entities, (0.0, 1.0));
    let [.., size] = fills(&doc, id);
    let mirror = Transform2::mirror(Line::new(p(20.0, 0.0), p(20.0, 1.0)).unwrap());
    transformed(&mut doc, &ids, mirror);
    assert_fills(&doc, id, [37.0, 0.0, 45.0, 5.0, size]);
}

#[test]
fn a_loop_found_again_is_of_the_kind_it_was() {
    let entities = vec![square(0.0, 0.0, 10.0), square(0.0, 0.0, 2.0)];
    let (mut doc, ids, id) = hatched(entities, (9.0, 9.0));
    let flags = read(&doc, id).paths[1].flags;
    corner(&mut doc, ids[1], 0, -4.0, -2.0);
    assert_fills(&doc, id, [-10.0, -10.0, 10.0, 10.0, 380.0]);
    assert_eq!(read(&doc, id).paths[1].flags, flags);
}

#[test]
fn it_is_still_followed_when_the_links_are_read_again() {
    let (mut doc, ids, id) = hatched(vec![square(0.0, 0.0, 10.0)], (0.0, 0.0));
    doc.derive_links();
    moved(&mut doc, &ids, 5.0, 0.0);
    assert_fills(&doc, id, [-5.0, -10.0, 15.0, 10.0, 400.0]);
}

/// Changes the hatch `id` by hand, as a file could have it.
fn poke(doc: &mut Document, id: Handle, change: impl FnOnce(&mut Hatch)) {
    let Some(EntityType::Hatch(hatch)) = doc.cad_mut().get_entity_mut(id) else {
        panic!("not a hatch");
    };
    change(hatch);
}

#[test]
fn a_loop_without_objects_leaves_it_without_those_of_the_others() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 2.0)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let mut area = finder.at(p(9.0, 9.0)).unwrap();
    area.loops[1].objects.clear();
    let look = HatchLook::new(HatchFill::Solid);
    let id = doc.add_hatches(&[area], &look, false).unwrap()[0];
    let hatch = read(&doc, id);
    assert!(!hatch.is_associative && hatch.paths[0].boundary_handles.is_empty());
}

#[test]
fn one_that_follows_nothing_is_split_into_others_that_do_not() {
    // Some programs leave the names of the objects in one that is not
    // associative.
    let entities = vec![square(0.0, 0.0, 10.0), square(50.0, 0.0, 10.0)];
    let (mut doc, ids) = drawing(entities);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let areas = [0.0, 50.0].map(|x| finder.at(p(x, 0.0)).unwrap());
    let look = HatchLook::new(HatchFill::Solid);
    let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
    poke(&mut doc, handle(id), |hatch| hatch.is_associative = false);
    let found = doc.areas_of_hatch(id);
    let mut loops = found.iter().flat_map(|area| &area.loops);
    assert!(loops.all(|one| one.objects.is_empty()));
    let mut made = Vec::new();
    operation(&mut doc, |d| {
        made = d.separate_hatch(id)?;
        Ok(())
    });
    assert_eq!(made.len(), 1);
    assert!(!doc.is_hatch_associative(id) && !doc.is_hatch_associative(made[0]));
}

#[test]
fn out_of_a_block_that_has_not_all_its_objects_it_follows_nothing() {
    let entities = vec![square(0.0, 0.0, 10.0), circle(90.0, 0.0, 2.0)];
    let (mut doc, ids, id) = hatched(entities, (0.0, 0.0));
    let mut reference = 0;
    operation(&mut doc, |d| {
        reference = d.create_block("SALA", p(0.0, 0.0), &[ids[0], id])?;
        Ok(())
    });
    let is_one = |e: &&EntityType| matches!(e, EntityType::Hatch(h) if h.is_associative);
    let within = doc.cad().entities().find(is_one).unwrap().common().handle;
    let outside = handle(ids[1]);
    poke(&mut doc, within, |hatch| {
        hatch.paths[0].boundary_handles.push(outside);
    });
    let mut parts = Vec::new();
    operation(&mut doc, |d| {
        parts = d.explode_insert(reference)?;
        Ok(())
    });
    let hatch = parts
        .iter()
        .find(|&&id| doc.entity(id).unwrap().kind() == "HATCH");
    let hatch = read(&doc, *hatch.unwrap());
    assert!(!hatch.is_associative && hatch.paths[0].boundary_handles.is_empty());
}

#[test]
fn given_an_area_of_objects_moved_in_the_same_change_it_stays_in_it() {
    let entities = vec![square(0.0, 0.0, 10.0), square(50.0, 0.0, 10.0)];
    let (mut doc, ids, id) = hatched(entities, (0.0, 0.0));
    let by = Transform2::translation(Offset::new(5.0, 0.0).unwrap());
    operation(&mut doc, |d| {
        d.transform_entity(ids[1], by)?;
        let finder = d.area_finder(&ids, search(Islands::Normal))?;
        let area = finder.at(p(55.0, 0.0)).unwrap();
        d.change_hatch_area(id, &[area]).map(drop)
    });
    assert_fills(&doc, id, [45.0, -10.0, 65.0, 10.0, 400.0]);
    assert!(doc.is_hatch_associative(id));
}
