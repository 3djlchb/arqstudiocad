//! Tests of giving scales to objects and taking them away, as undo steps (a
//! submodule of `object_scales`).

use arq_document::Document;

use super::*;

/// Two texts at 1:50 and 1:100, and 1:10 in the list.
fn notes() -> (CadDocument, [EntityId; 2]) {
    let mut doc = Document::new();
    doc.sample_scales(&[10.0, 50.0, 100.0]);
    let places = [(50.0, (0.0, 0.0)), (100.0, (0.0, 5000.0))];
    let ids = ["a", "b"].map(|text| doc.sample_note(text, 2.5, &places));
    doc.set_current_annotation_scale("1:50").unwrap();
    (CadDocument::from_document(doc), ids)
}

fn held(cad: &CadDocument, ids: &[EntityId]) -> Vec<(f64, usize)> {
    let scales = cad.document().object_scales(ids).scales;
    let held = scales.iter().filter(|s| s.objects > 0);
    held.map(|s| (s.scale.reduction, s.objects)).collect()
}

#[test]
fn many_objects_are_given_scales_in_one_step() {
    let (mut cad, ids) = notes();
    let twice = [ids[0], ids[1], ids[0]];
    let (changed, locked, changes) = cad.change_object_scales(&twice, &[10.0], &[100.0]).unwrap();
    assert_eq!((changed.added, changed.removed, locked), (2, 2, 0));
    assert_eq!(changes.modified(), ids);
    assert_eq!(held(&cad, &ids), [(10.0, 2), (50.0, 2)]);
    assert_eq!(cad.undo_name(), Some("OBJECTSCALE"));
    cad.undo().unwrap();
    assert!(!cad.can_undo());
    assert_eq!(held(&cad, &ids), [(50.0, 2), (100.0, 2)]);
    cad.redo().unwrap();
    assert_eq!(held(&cad, &ids), [(10.0, 2), (50.0, 2)]);
}

#[test]
fn what_changes_nothing_is_no_step() {
    let (mut cad, ids) = notes();
    let (changed, _, changes) = cad.change_object_scales(&ids, &[50.0], &[10.0]).unwrap();
    assert_eq!(changed, ScalesChanged::default());
    assert!(changes.is_empty() && !cad.can_undo());
    cad.set_annotative(&ids, true).unwrap();
    assert!(!cad.can_undo());
    assert!(cad.change_object_scales(&ids, &[-1.0], &[]).is_err());
    assert!(cad.change_object_scales(&[9999], &[10.0], &[]).is_err());
}

#[test]
fn those_on_a_locked_layer_are_left_and_counted() {
    let (mut cad, ids) = notes();
    let (layer, _) = cad.create_layer("LOCKED").unwrap();
    cad.set_entity_layer(&ids[..1], layer).unwrap();
    cad.set_layer_locked(layer, true).unwrap();
    let twice = [ids[0], ids[0], ids[1]];
    let (changed, locked, _) = cad.change_object_scales(&twice, &[10.0], &[]).unwrap();
    assert_eq!((changed.added, locked), (1, 1));
    assert_eq!(held(&cad, &ids[..1]), [(50.0, 1), (100.0, 1)]);
    assert!(cad.set_annotative(&ids[..1], false).is_err());
    assert!(cad.set_annotative_height(&ids[..1], 5.0, true).is_err());
}

#[test]
fn texts_change_together_or_none_does() {
    let (mut cad, ids) = notes();
    cad.set_annotative_height(&ids, 5.0, true).unwrap();
    let heights = |cad: &CadDocument| cad.document().object_scales(&ids).paper_heights;
    assert_eq!(heights(&cad), [5.0]);
    let p = |x| arq_geometry::Point2::new(x, 0.0).unwrap();
    let (line, _) = cad.add_line(p(0.0), p(1.0)).unwrap();
    let mixed = [ids[0], line];
    assert!(cad.set_annotative_height(&mixed, 9.0, true).is_err());
    assert_eq!(heights(&cad), [5.0]);
    cad.set_annotative(&ids, false).unwrap();
    assert!(cad.document().object_scales(&ids).annotative.is_empty());
    cad.undo().unwrap();
    assert_eq!(cad.document().object_scales(&ids).annotative, ids);
}
