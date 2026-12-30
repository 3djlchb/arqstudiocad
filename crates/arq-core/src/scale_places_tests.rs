//! Tests of moving objects at one of their scales, as undo steps (a submodule
//! of `scale_places`).

use arq_document::Document;
use arq_geometry::Point2;

use super::*;

/// Two texts at 1:50 and 1:100, seen at 1:50, each elsewhere at the other.
fn notes() -> (CadDocument, [EntityId; 2]) {
    let mut doc = Document::new();
    doc.sample_scales(&[50.0, 100.0]);
    let places = [(50.0, (0.0, 0.0)), (100.0, (300.0, 5000.0))];
    let ids = ["a", "b"].map(|text| doc.sample_note(text, 2.5, &places));
    doc.set_current_annotation_scale("1:50").unwrap();
    (CadDocument::from_document(doc), ids)
}

/// Where each of `ids` is at `scale`.
fn at(cad: &mut CadDocument, ids: &[EntityId], scale: &str) -> Vec<(f64, f64)> {
    cad.set_current_annotation_scale(scale).unwrap();
    let grips = cad.grips(ids);
    cad.set_current_annotation_scale("1:50").unwrap();
    grips.iter().map(|g| (g.point.x(), g.point.y())).collect()
}

fn by(x: f64, y: f64) -> Vector2 {
    Vector2::new(x, y).unwrap()
}

#[test]
fn several_move_at_the_scale_that_is_seen_in_one_step() {
    let (mut cad, ids) = notes();
    let [start, end] = [0.0, 9.0].map(|x| Point2::new(x, 0.0).unwrap());
    let (line, _) = cad.add_line(start, end).unwrap();
    let changes = cad
        .move_where_seen(&[ids[0], ids[1], line, ids[0]], by(10.0, 1.0))
        .unwrap();
    assert_eq!(changes.modified().len(), 3);
    assert_eq!(at(&mut cad, &ids, "1:50"), [(10.0, 1.0); 2]);
    assert_eq!(at(&mut cad, &ids, "1:100"), [(300.0, 5000.0); 2]);
    assert_eq!(at(&mut cad, &[line], "1:50")[0], (10.0, 1.0));
    assert_eq!(cad.undo_name(), Some("MOVE"));
    cad.undo().unwrap();
    assert_eq!(at(&mut cad, &ids, "1:50"), [(0.0, 0.0); 2]);
    cad.redo().unwrap();
    assert_eq!(at(&mut cad, &ids, "1:50"), [(10.0, 1.0); 2]);
    // One that is not there: none moves.
    assert!(cad.move_where_seen(&[ids[0], 9999], by(1.0, 0.0)).is_err());
    assert_eq!(at(&mut cad, &ids, "1:50"), [(10.0, 1.0); 2]);
}

#[test]
fn what_cannot_be_moved_is_refused_as_by_move() {
    let mut doc = Document::new();
    let out = doc.insert_read_only_for_tests(5.0, 5.0); // a point out of the plan
    let mut cad = CadDocument::from_document(doc);
    let refused = cad.move_where_seen(&[out], by(1.0, 0.0)).unwrap_err();
    let moved = cad.move_entities(&[out], by(1.0, 0.0)).unwrap_err();
    assert_eq!(refused.to_string(), moved.to_string());
}

#[test]
fn several_are_put_together_in_one_step() {
    let (mut cad, ids) = notes();
    assert!(!cad.other_places(&ids).is_empty());
    let twice = [ids[0], ids[1], ids[0]];
    let (count, changes) = cad.reset_places(&twice).unwrap();
    let moved = ResetCount {
        moved: 2,
        ..ResetCount::default()
    };
    assert_eq!(count, moved);
    assert_eq!(changes.modified(), ids);
    assert_eq!(at(&mut cad, &ids, "1:100"), [(0.0, 0.0); 2]);
    assert_eq!(cad.undo_name(), Some("ANNORESET"));
    // Together already: nothing to undo.
    let (count, changes) = cad.reset_places(&ids).unwrap();
    assert_eq!((count.moved, count.together), (0, 2));
    assert!(changes.is_empty());
    cad.undo().unwrap();
    assert!(!cad.can_undo());
    assert_eq!(at(&mut cad, &ids, "1:100"), [(300.0, 5000.0); 2]);
    assert!(cad.reset_places(&[ids[0], 9999]).is_err());
    assert!(!cad.can_undo());
}

#[test]
fn those_on_a_locked_layer_stay_where_they_are() {
    let (mut cad, ids) = notes();
    let (layer, _) = cad.create_layer("LOCKED").unwrap();
    cad.set_entity_layer(&ids[..1], layer).unwrap();
    cad.set_layer_locked(layer, true).unwrap();
    let (count, _) = cad.reset_places(&ids).unwrap();
    assert_eq!((count.moved, count.locked), (1, 1));
    let there = [(300.0, 5000.0), (0.0, 0.0)];
    assert_eq!(at(&mut cad, &ids, "1:100"), there);
    assert!(cad.move_where_seen(&ids, by(1.0, 0.0)).is_err());
    assert_eq!(at(&mut cad, &ids, "1:50"), [(0.0, 0.0); 2]);
}
