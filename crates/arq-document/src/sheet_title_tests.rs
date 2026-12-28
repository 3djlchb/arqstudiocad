//! Tests of the title block of a sheet (a submodule of `sheet_title`).

use super::*;

fn doc() -> (Document, LayoutId) {
    let mut doc = Document::new();
    let id = doc.add_layout("A-01", None).unwrap();
    (doc, id)
}

#[test]
fn it_is_kept_through_dwg_and_dxf() {
    let (mut doc, id) = doc();
    assert_eq!(doc.sheet_title(id), None);
    doc.set_scale_unit(Some(6)).unwrap();
    doc.set_sheet_title(id, Some("[\"Cajetín\", 180.0]"))
        .unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["hojas.dwg", "hojas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        let found = read.layouts().into_iter().find(|l| l.name == "A-01");
        let said = read.sheet_title(found.unwrap().id);
        assert_eq!(said.as_deref(), Some("[\"Cajetín\", 180.0]"), "{name}");
        assert_eq!(read.scale_unit(), Some(6), "beside what else is kept");
    }
    doc.set_sheet_title(id, None).unwrap();
    assert_eq!(doc.sheet_title(id), None);
    assert!(doc.set_sheet_title(99_999, Some("x")).is_err());
}

#[test]
fn a_copy_has_its_title_block_and_so_does_one_brought() {
    let (mut doc, id) = doc();
    doc.set_sheet_title(id, Some("A3")).unwrap();
    let copy = doc.copy_layout(id, "A-02").unwrap().id;
    assert_eq!(doc.sheet_title(copy).as_deref(), Some("A3"));
    let mut other = Document::new();
    let made = other.bring_layout(&doc, id, "A-07").unwrap().id;
    assert_eq!(other.sheet_title(made).as_deref(), Some("A3"));
    let plain = doc.add_layout("A-03", None).unwrap();
    let made = other.bring_layout(&doc, plain, "A-08").unwrap().id;
    assert_eq!(other.sheet_title(made), None);
}

#[test]
fn saying_it_is_a_change_that_is_undone() {
    let (mut doc, id) = doc();
    doc.begin_change().unwrap();
    doc.set_sheet_title(id, Some("x")).unwrap();
    let mut change = doc.commit_change().unwrap();
    assert!(change.summary().document_changed());
    doc.undo_change(&mut change).unwrap();
    assert_eq!(doc.sheet_title(id), None);
    doc.redo_change(&mut change).unwrap();
    assert_eq!(doc.sheet_title(id).as_deref(), Some("x"));
    // Said again as it was, nothing changes.
    doc.begin_change().unwrap();
    doc.set_sheet_title(id, Some("x")).unwrap();
    let change = doc.commit_change().unwrap();
    assert!(!change.summary().document_changed());
}
