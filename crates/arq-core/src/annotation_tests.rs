//! Tests of the annotation scales' operations (a submodule of `annotation`).

use arq_document::{Document, EntityId};
use arq_geometry::{Bounds2, Point2, Vector2};

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A drawing seen at 1:50, with a text at 1:50 in one place and at 1:100 in
/// another, and one at 1:100 only.
fn notes() -> (CadDocument, [EntityId; 2]) {
    let mut doc = Document::new();
    doc.sample_scales(&[50.0, 100.0]);
    let both = doc.sample_note("both", 2.5, &[(50.0, (0.0, 0.0)), (100.0, (0.0, 5000.0))]);
    let one = doc.sample_note("one", 2.5, &[(100.0, (3000.0, 0.0))]);
    doc.set_current_annotation_scale("1:50").unwrap();
    (CadDocument::from_document(doc), [both, one])
}

/// What is inside a box drawn from left to right.
fn inside(cad: &CadDocument, a: Point2, b: Point2) -> Vec<EntityId> {
    let mut found = cad.select_window(Bounds2::new(a, b), false);
    found.sort_unstable();
    found
}

#[test]
fn how_annotations_are_seen_is_kept_without_an_undo_step() {
    let (mut cad, _) = notes();
    assert!(!cad.is_modified());
    cad.set_current_annotation_scale("1:50").unwrap();
    cad.set_all_annotations_visible(true).unwrap();
    cad.set_linetypes_follow_scale(true).unwrap();
    assert!(!cad.is_modified(), "it was so");
    assert!(cad.set_current_annotation_scale("nothing").is_err());
    assert!(!cad.is_modified(), "refused");
    let changes: [fn(&mut CadDocument) -> CadResult<()>; 3] = [
        |cad| cad.set_current_annotation_scale("1:100"),
        |cad| cad.set_all_annotations_visible(false),
        |cad| cad.set_linetypes_follow_scale(false),
    ];
    for change in changes {
        let (mut cad, _) = notes();
        change(&mut cad).unwrap();
        assert!(cad.is_modified() && !cad.can_undo());
    }
}

#[test]
fn undoing_an_edit_leaves_the_scale_chosen_since() {
    let (mut cad, _) = notes();
    cad.add_line(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    cad.set_current_annotation_scale("1:100").unwrap();
    cad.set_all_annotations_visible(false).unwrap();
    let kept = |cad: &CadDocument| {
        let doc = cad.document();
        let scale = doc.current_annotation_scale().name;
        (scale, doc.all_annotations_visible())
    };
    cad.undo().unwrap();
    assert_eq!(kept(&cad), ("1:100".to_owned(), false));
    cad.redo().unwrap();
    assert_eq!(kept(&cad), ("1:100".to_owned(), false));
}

#[test]
fn an_annotation_is_picked_where_it_is_seen() {
    let (mut cad, [both, one]) = notes();
    let near = (p(-50.0, -50.0), p(2000.0, 500.0));
    let far = (p(-50.0, 4900.0), p(2000.0, 5500.0));
    let other = (p(2900.0, -50.0), p(6000.0, 500.0));
    assert_eq!(inside(&cad, near.0, near.1), [both], "at 1:50");
    assert_eq!(inside(&cad, far.0, far.1), []);
    assert_eq!(inside(&cad, other.0, other.1), [one], "dimmed, but there");
    cad.set_all_annotations_visible(false).unwrap();
    assert_eq!(inside(&cad, other.0, other.1), [], "not seen");
    cad.set_current_annotation_scale("1:100").unwrap();
    assert_eq!(inside(&cad, near.0, near.1), []);
    assert_eq!(inside(&cad, far.0, far.1), [both], "at 1:100");
    assert_eq!(inside(&cad, other.0, other.1), [one]);
    // Moved, at 1:100 it is as much farther.
    cad.move_entities(&[both], Vector2::new(0.0, 5000.0).unwrap())
        .unwrap();
    assert_eq!(inside(&cad, far.0, far.1), []);
    assert_eq!(inside(&cad, p(-50.0, 9900.0), p(2000.0, 10500.0)), [both]);
}
