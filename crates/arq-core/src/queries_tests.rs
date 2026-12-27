//! Tests of the spatial queries (a submodule of `queries`).
//!
//! Expected boxes are worked out by hand from the drawn shapes.

use std::f64::consts::{FRAC_PI_2, PI};

use arq_document::Document;
use arq_geometry::{Point2, Tolerance};

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn area(x0: f64, y0: f64, x1: f64, y1: f64) -> Bounds2 {
    Bounds2::new(p(x0, y0), p(x1, y1))
}

#[test]
fn an_empty_drawing_has_no_bounds_and_finds_nothing() {
    let cad = CadDocument::new();
    assert_eq!(cad.bounds(), None);
    assert!(cad.query_entities(area(-1e9, -1e9, 1e9, 1e9)).is_empty());
}

#[test]
fn bounds_cover_every_entity() {
    let mut cad = CadDocument::new();
    cad.add_line(p(-2.0, 1.0), p(3.0, 4.0)).unwrap();
    cad.add_circle(p(10.0, 0.0), 1.0).unwrap();
    // Upper half circle around (0, -5), radius 2: x in [-2, 2], y in [-5, -3].
    cad.add_arc(p(0.0, -5.0), 2.0, 0.0, PI).unwrap();
    let b = cad.bounds().unwrap();
    assert!(
        b.approx_eq(area(-2.0, -5.0, 11.0, 4.0), Tolerance::default()),
        "{b:?}"
    );
}

#[test]
fn query_finds_the_entities_whose_box_touches_the_area() {
    let mut cad = CadDocument::new();
    let (left, _) = cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let (right, _) = cad.add_circle(p(10.0, 0.0), 1.0).unwrap();
    // Quarter arc from (21, 0) to (20, 1): its box is [20, 21] × [0, 1].
    let (arc, _) = cad.add_arc(p(20.0, 0.0), 1.0, 0.0, FRAC_PI_2).unwrap();

    assert_eq!(cad.query_entities(area(-1.0, -1.0, 0.5, 1.0)), [left]);
    assert_eq!(cad.query_entities(area(8.0, -5.0, 9.5, 5.0)), [right]);
    assert_eq!(
        cad.query_entities(area(-5.0, -5.0, 30.0, 5.0)),
        [left, right, arc]
    );
    // Touching an edge counts; just beyond it does not.
    assert_eq!(cad.query_entities(area(11.0, 0.0, 12.0, 1.0)), [right]);
    assert!(cad.query_entities(area(11.001, 0.0, 12.0, 1.0)).is_empty());
    // Below the quarter arc: a whole circle there would reach y = -1.
    assert_eq!(cad.query_entities(area(19.0, -2.0, 25.0, -0.5)), []);
}

#[test]
fn query_follows_edits_and_undo() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    let there = area(99.0, 99.0, 101.0, 101.0);
    let failed = cad.delete_entities(&[id, u64::MAX]);
    assert!(failed.is_err());
    assert_eq!(cad.query_entities(area(-2.0, -2.0, 2.0, 2.0)), [id]);

    cad.move_entities(&[id], arq_geometry::Vector2::new(100.0, 100.0).unwrap())
        .unwrap();
    assert_eq!(cad.query_entities(there), [id]);
    cad.undo().unwrap();
    assert!(cad.query_entities(there).is_empty());
    cad.redo().unwrap();
    assert_eq!(cad.query_entities(there), [id]);
    cad.undo().unwrap();
    cad.delete_entities(&[id]).unwrap();
    assert!(cad.query_entities(area(-2.0, -2.0, 2.0, 2.0)).is_empty());
}

#[test]
fn queries_ignore_layer_state() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_line(p(0.0, 0.0), p(1.0, 1.0)).unwrap();
    let (hidden, _) = cad.create_layer("OCULTA").unwrap();
    cad.set_entity_layer(&[id], hidden).unwrap();
    cad.set_layer_visible(hidden, false).unwrap();
    cad.set_layer_frozen(hidden, true).unwrap();
    assert_eq!(cad.query_entities(area(0.0, 0.0, 1.0, 1.0)), [id]);
    assert_eq!(cad.pick(p(0.5, 0.5), 0.5).unwrap(), None);
    assert!(
        cad.select_window(area(-1.0, -1.0, 2.0, 2.0), true)
            .is_empty()
    );
    assert!(
        cad.snap(
            p(0.0, 0.0),
            0.5,
            &[arq_geometry::snap::SnapKind::Endpoint],
            None
        )
        .unwrap()
        .is_none()
    );
    assert!(cad.track_curve(p(0.0, 0.0), 0.5).unwrap().is_none());
    assert!(
        cad.track_curve(p(0.0, 0.0), f64::NAN).is_err(),
        "a bad aperture"
    );
    assert!(cad.bounds().is_some());
}

#[test]
fn read_only_entities_are_found_by_their_codec_box() {
    let mut doc = Document::new();
    let text = doc.insert_text_for_tests("NOTA", 50.0, 50.0);
    let cad = CadDocument::from_document(doc);
    assert_eq!(cad.query_entities(area(49.0, 49.0, 60.0, 60.0)), [text]);
    assert!(cad.query_entities(area(0.0, 0.0, 10.0, 10.0)).is_empty());
}

#[test]
fn pick_window_and_snap_answer_on_drawn_geometry() {
    use arq_geometry::snap::SnapKind;
    let mut cad = CadDocument::new();
    let (line, _) = cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    let (circle, _) = cad.add_circle(p(20.0, 0.0), 2.0).unwrap();
    assert_eq!(cad.pick(p(5.0, 0.2), 0.5).unwrap(), Some(line));
    assert_eq!(cad.pick(p(5.0, 1.0), 0.5).unwrap(), None);
    assert_eq!(
        cad.select_window(area(-1.0, -1.0, 11.0, 1.0), false),
        [line]
    );
    assert_eq!(
        cad.select_window(area(21.5, -1.0, 23.0, 1.0), true),
        [circle]
    );
    let snap = cad
        .snap(p(9.8, 0.1), 0.5, &[SnapKind::Endpoint], None)
        .unwrap();
    assert_eq!(
        snap.map(|s| (s.kind, s.point)),
        Some((SnapKind::Endpoint, p(10.0, 0.0)))
    );
}

#[test]
fn indexed_interactions_match_the_exact_full_drawing_queries() {
    use arq_geometry::snap::SnapKind;

    let mut cad = CadDocument::new();
    for i in 0..400 {
        let x = 1000.0 + i as f64 * 10.0;
        cad.add_line(p(x, x), p(x + 4.0, x + 2.0)).unwrap();
    }
    cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    cad.add_line(p(5.0, -5.0), p(5.0, 5.0)).unwrap();
    cad.add_circle(p(20.0, 0.0), 2.0).unwrap();
    cad.add_arc(p(30.0, 0.0), 3.0, 0.0, PI).unwrap();

    let cursors = [p(5.0, 0.2), p(18.2, 0.0), p(30.0, 2.9), p(1001.0, 1001.0)];
    let modes = [
        &[
            SnapKind::Endpoint,
            SnapKind::Midpoint,
            SnapKind::Intersection,
        ][..],
        &[SnapKind::Center, SnapKind::Perpendicular, SnapKind::Tangent][..],
        &[SnapKind::Nearest][..],
    ];
    for cursor in cursors {
        for aperture in [0.0, 0.25, 1.0] {
            assert_eq!(
                cad.pick(cursor, aperture).unwrap(),
                cad.document().pick(cursor, aperture),
                "pick at {cursor:?} with aperture {aperture}"
            );
            assert_eq!(
                cad.track_curve(cursor, aperture).unwrap(),
                cad.document().track_curve(cursor, aperture),
                "tracking curve at {cursor:?} with aperture {aperture}"
            );
            for active_modes in modes {
                assert_eq!(
                    cad.snap(cursor, aperture, active_modes, Some(p(40.0, 1.0)))
                        .unwrap(),
                    cad.document()
                        .snap(cursor, aperture, active_modes, Some(p(40.0, 1.0))),
                    "snap at {cursor:?} with aperture {aperture} and {active_modes:?}"
                );
                for every in [false, true] {
                    assert_eq!(
                        cad.snaps(cursor, aperture, active_modes, Some(p(40.0, 1.0)), every)
                            .unwrap(),
                        cad.document().snaps(
                            cursor,
                            aperture,
                            active_modes,
                            Some(p(40.0, 1.0)),
                            every
                        ),
                        "snaps at {cursor:?} with aperture {aperture} and {active_modes:?}"
                    );
                }
            }
        }
    }

    for area in [
        area(-1.0, -1.0, 11.0, 1.0),
        area(4.0, -1.0, 6.0, 1.0),
        area(18.0, -1.0, 23.0, 1.0),
        area(29.0, -1.0, 31.0, 4.0),
    ] {
        for crossing in [false, true] {
            assert_eq!(
                cad.select_window(area, crossing),
                cad.document().select_window(area, crossing),
                "selection in {area:?}, crossing={crossing}"
            );
        }
    }

    let far_cursor = p(f64::MAX, 0.0);
    assert_eq!(
        cad.pick(far_cursor, f64::MAX).unwrap(),
        cad.document().pick(far_cursor, f64::MAX)
    );
    assert_eq!(
        cad.snap(far_cursor, f64::MAX, &[SnapKind::Nearest], None)
            .unwrap(),
        cad.document()
            .snap(far_cursor, f64::MAX, &[SnapKind::Nearest], None)
    );
}

#[test]
fn an_aperture_must_be_a_finite_distance() {
    let cad = CadDocument::new();
    for bad in [f64::NAN, f64::INFINITY, -0.5] {
        assert!(
            matches!(
                cad.pick(p(0.0, 0.0), bad),
                Err(CadError::InvalidGeometry(_))
            ),
            "{bad}"
        );
        assert!(matches!(
            cad.snap(
                p(0.0, 0.0),
                bad,
                &[arq_geometry::snap::SnapKind::Nearest],
                None
            ),
            Err(CadError::InvalidGeometry(_))
        ));
    }
    assert_eq!(cad.pick(p(0.0, 0.0), 0.0).unwrap(), None, "zero is allowed");
}

/// Locked layers are picked (ADR 0016 D2); every operation still refuses
/// their entities.
#[test]
fn entities_on_locked_layers_are_picked_but_not_edited() {
    let mut cad = CadDocument::new();
    let (line, _) = cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    let layer0 = cad.document().layer_by_name("0").unwrap().id();
    let (other, _) = cad.create_layer("OTRA").unwrap();
    cad.set_current_layer(other).unwrap();
    cad.set_layer_locked(layer0, true).unwrap();
    assert_eq!(cad.pick(p(5.0, 0.1), 0.5).unwrap(), Some(line));
    assert!(
        cad.move_entities(&[line], arq_geometry::Vector2::new(1.0, 0.0).unwrap())
            .is_err()
    );
}

#[test]
fn a_block_is_found_on_what_it_draws_not_only_at_its_insertion_point() {
    // The engine boxes a block reference at its insertion point; the index
    // must box it by its contents, or picks and crossings miss it.
    let mut cad = CadDocument::new();
    let (a, _) = cad.add_line(p(10.0, 10.0), p(20.0, 10.0)).unwrap();
    let (b, _) = cad.add_line(p(10.0, 10.0), p(10.0, 18.0)).unwrap();
    let (reference, _) = cad.create_block("ESQUINA", p(10.0, 10.0), &[a, b]).unwrap();
    let bounds = cad.document().entity(reference).unwrap().bounds().unwrap();
    assert!(bounds.approx_eq(area(10.0, 10.0, 20.0, 18.0), Tolerance::default()));
    assert_eq!(cad.pick(p(19.0, 10.0), 0.1).unwrap(), Some(reference));
    assert_eq!(
        cad.select_window(area(18.0, 9.0, 19.0, 11.0), true),
        [reference]
    );
    assert_eq!(cad.query_entities(area(15.0, 9.0, 16.0, 11.0)), [reference]);
    // Its box stays when its layer is turned off, so the index stays right.
    let zero = cad.document().current_layer().id();
    cad.set_layer_visible(zero, false).unwrap();
    let hidden = cad.document().entity(reference).unwrap().bounds().unwrap();
    assert!(hidden.approx_eq(bounds, Tolerance::default()));
}

#[test]
fn a_polyline_is_found_on_its_arcs() {
    // The engine boxes a polyline by its vertices; an arc bulging out of
    // them must be found too. (0,0) to (2,0), bulge 1: a half circle
    // through (1,-1).
    let mut cad = CadDocument::new();
    let (id, _) = cad
        .add_polyline(&[(p(0.0, 0.0), 1.0), (p(2.0, 0.0), 0.0)], false)
        .unwrap();
    assert_eq!(cad.pick(p(1.0, -1.0), 0.05).unwrap(), Some(id));
    assert_eq!(cad.select_window(area(0.8, -1.1, 1.2, -0.8), true), [id]);
}

#[test]
fn a_large_opened_drawing_takes_new_entities() {
    // rstar 0.13.0 bulk-loaded some trees with leaves on different levels;
    // inserting into such a tree panicked (rstar issue #256). Opening
    // 100,000 entities and adding lines over them was one such case.
    let mut doc = Document::new();
    for i in 0..100_000 {
        doc.insert_point_for_tests(f64::from(i % 1_000), f64::from(i / 1_000));
    }
    let mut cad = CadDocument::from_document(doc);
    for i in 0..1_000 {
        let x = f64::from(i % 1_000) + 10.0;
        cad.add_line(p(x, 0.25), p(x + 0.5, 0.25)).unwrap();
    }
    assert_eq!(
        cad.query_entities(area(-1e9, -1e9, 1e9, 1e9)).len(),
        101_000
    );
    // Points (10..=999, 0) and the lines over x 10..1010.5 at y 0.25.
    assert_eq!(
        cad.query_entities(area(9.9, 0.1, 1_011.0, 0.3)).len(),
        1_000
    );
}

#[test]
fn fence_picks_are_exact_ordered_unique_and_follow_undo() {
    let mut cad = CadDocument::new();
    let (a, _) = cad.add_line(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    let (b, _) = cad.add_line(p(0.0, 5.0), p(10.0, 5.0)).unwrap();
    let hits = cad
        .fence_picks(&[p(8.0, -1.0), p(8.0, 6.0), p(8.0, -1.0)], false)
        .unwrap();
    assert_eq!(
        hits.iter().map(|(id, _)| *id).collect::<Vec<_>>(),
        vec![a, b]
    );
    assert!(
        hits[0]
            .1
            .approx_eq(p(8.0, 0.0), arq_geometry::Tolerance::default())
    );
    assert!(
        hits[1]
            .1
            .approx_eq(p(8.0, 5.0), arq_geometry::Tolerance::default())
    );
    cad.move_entities(&[a], arq_geometry::Vector2::new(30.0, 0.0).unwrap())
        .unwrap();
    let moved = cad
        .fence_picks(&[p(8.0, -1.0), p(8.0, 6.0)], false)
        .unwrap();
    assert_eq!(moved.len(), 1);
    assert_eq!(moved[0].0, b);
    assert!(
        moved[0]
            .1
            .approx_eq(p(8.0, 5.0), arq_geometry::Tolerance::default())
    );
    cad.undo().unwrap();
    assert_eq!(
        cad.fence_picks(&[p(8.0, -1.0), p(8.0, 6.0)], false)
            .unwrap()
            .len(),
        2
    );
    assert!(cad.fence_picks(&[p(0.0, 0.0)], false).is_err());
}

#[test]
fn crossing_picks_include_contained_curves_without_picking_the_box_center() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_circle(p(0.0, 0.0), 1.0).unwrap();
    let hits = cad
        .fence_picks(&[p(-2.0, -2.0), p(2.0, 2.0)], true)
        .unwrap();
    assert_eq!(hits.len(), 1);
    assert_eq!(hits[0].0, id);
    assert!((hits[0].1.distance_to(p(0.0, 0.0)) - 1.0).abs() < 1e-9);
    assert!(
        cad.fence_picks(&[p(-2.0, -2.0), p(2.0, 2.0), p(3.0, 3.0)], true)
            .is_err()
    );
}

fn polygon(corners: &[(f64, f64)]) -> SelectionPolygon {
    SelectionPolygon::new(
        corners.iter().map(|&(x, y)| p(x, y)).collect(),
        Tolerance::DEFAULT,
    )
    .unwrap()
}

#[test]
fn a_window_polygon_takes_only_what_lies_wholly_inside() {
    // A concave L: the square (0,0)-(10,10) without its upper right quarter.
    let mut cad = CadDocument::new();
    let (inside, _) = cad.add_line(p(1.0, 1.0), p(4.0, 2.0)).unwrap();
    let (circle, _) = cad.add_circle(p(2.0, 7.0), 1.0).unwrap();
    // In the square's box but in the cut-out quarter: not inside the L.
    let (notch, _) = cad.add_line(p(7.0, 7.0), p(8.0, 8.0)).unwrap();
    // Crossing the L's edge: touched, not inside.
    let (crossing, _) = cad.add_line(p(2.0, 2.0), p(12.0, 2.0)).unwrap();
    let (outside, _) = cad.add_circle(p(20.0, 20.0), 1.0).unwrap();
    // Starting inside, leaving through the cut-out quarter, within the box.
    let (leaving, _) = cad.add_line(p(1.0, 9.0), p(8.0, 9.0)).unwrap();
    // A polyline whose first segment is inside and second is not.
    let (bent, _) = cad
        .add_polyline(
            &[(p(1.0, 3.0), 0.0), (p(4.0, 3.0), 0.0), (p(4.0, 12.0), 0.0)],
            false,
        )
        .unwrap();
    let l = polygon(&[
        (0.0, 0.0),
        (10.0, 0.0),
        (10.0, 5.0),
        (5.0, 5.0),
        (5.0, 10.0),
        (0.0, 10.0),
    ]);
    assert_eq!(cad.select_window_polygon(&l), [inside, circle]);
    let mut touched = cad.select_crossing_polygon(&l);
    touched.sort_unstable();
    let mut expected = vec![inside, circle, crossing, leaving, bent];
    expected.sort_unstable();
    assert_eq!(
        touched, expected,
        "the crossing polygon takes the crossing line too"
    );
    assert!(!touched.contains(&notch) && !touched.contains(&outside));
}

#[test]
fn a_fence_takes_what_its_segments_meet() {
    let mut cad = CadDocument::new();
    let ids: Vec<_> = [0.0, 5.0, 10.0]
        .iter()
        .map(|&y| cad.add_line(p(0.0, y), p(10.0, y)).unwrap().0)
        .collect();
    let (circle, _) = cad.add_circle(p(20.0, 5.0), 2.0).unwrap();
    let (beside, _) = cad.add_line(p(30.0, 0.0), p(30.0, 10.0)).unwrap();
    // Past the fence's end, its box overlapping the fence's: in reach, not met.
    let (short_of, _) = cad.add_circle(p(21.5, 4.5), 1.6).unwrap();
    // Down through the two upper lines, then across to the circle.
    let path = [p(5.0, 12.0), p(5.0, 3.0), p(20.0, 3.0)];
    assert_eq!(cad.select_fence(&path), [ids[1], ids[2], circle]);
    assert!(!cad.select_fence(&path).contains(&beside));
    assert!(!cad.select_fence(&path).contains(&short_of));
    assert!(
        cad.select_fence(&[p(5.0, 12.0)]).is_empty(),
        "one point is no fence"
    );
    // A segment ending on a line still meets it.
    assert_eq!(cad.select_fence(&[p(5.0, -3.0), p(5.0, 0.0)]), [ids[0]]);
}

/// Every entity whose box touches `area`, in drawing order, by looking at
/// each: what the index must answer.
fn every_touching(cad: &CadDocument, area: Bounds2) -> Vec<arq_document::EntityId> {
    let tol = Tolerance::default();
    cad.document()
        .entity_bounds(crate::Space::Model)
        .filter(|(_, b)| b.intersects(area, tol))
        .map(|(id, _)| id)
        .collect()
}

#[test]
fn the_index_answers_as_every_entity_looked_at_through_edits() {
    // Lines, circles and arcs on a grid, with boxes touching at their edges
    // and points of zero size; then moved, deleted and undone.
    let mut cad = CadDocument::new();
    let mut ids = Vec::new();
    for i in 0..400 {
        let (x, y) = (f64::from(i % 20) * 2.0, f64::from(i / 20) * 2.0);
        let (id, _) = match i % 4 {
            0 => cad.add_line(p(x, y), p(x + 2.0, y)).unwrap(),
            1 => cad.add_circle(p(x, y), 0.75).unwrap(),
            2 => cad.add_arc(p(x, y), 1.0, 0.3, 2.0).unwrap(),
            _ => cad.add_line(p(x, y), p(x, y + 1e-3)).unwrap(),
        };
        ids.push(id);
    }
    let areas = [
        area(-1.0, -1.0, 41.0, 41.0),
        area(4.0, 4.0, 6.0, 6.0),
        area(2.0, 0.0, 2.0, 0.0),
        area(10.25, 7.5, 13.0, 9.0),
        area(-5.0, -5.0, -1.5, -1.5),
    ];
    let check = |cad: &CadDocument, stage: &str| {
        for a in areas {
            assert_eq!(
                cad.query_entities(a),
                every_touching(cad, a),
                "{stage} {a:?}"
            );
        }
    };
    check(&cad, "built by adding");
    // Opened from a file, the index is built at once, not entity by entity.
    let file = std::env::temp_dir().join(format!("arq-index-{}.dxf", std::process::id()));
    cad.save(&file).unwrap();
    let reopened = CadDocument::open(&file).unwrap();
    std::fs::remove_file(&file).unwrap();
    assert_eq!(
        reopened
            .document()
            .entity_bounds(crate::Space::Model)
            .count(),
        400
    );
    check(&reopened, "built at once");
    cad.move_entities(&ids[..50], arq_geometry::Vector2::new(0.5, 0.25).unwrap())
        .unwrap();
    check(&cad, "moved");
    cad.delete_entities(&ids[100..150]).unwrap();
    check(&cad, "deleted");
    cad.undo().unwrap();
    cad.undo().unwrap();
    check(&cad, "undone");
}
