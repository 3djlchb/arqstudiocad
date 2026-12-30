//! Tests of the kind of plan of a sheet (a submodule of `sheet_kind`).

use super::*;

fn kind(name: &str, prefix: &str, digits: u8) -> SheetKind {
    SheetKind {
        name: name.to_owned(),
        prefix: prefix.to_owned(),
        digits,
    }
}

fn names(doc: &Document) -> Vec<String> {
    doc.layouts().into_iter().map(|l| l.name).collect()
}

#[test]
fn it_is_kept_through_dwg_and_dxf() {
    let mut doc = Document::new();
    let id = doc.add_layout("A-01", None).unwrap();
    assert_eq!(doc.sheet_kind(id), None);
    let other = doc.layouts()[0].id;
    let said = kind("Eléctricas; fuerza", "IE-", 3);
    doc.set_sheet_kind(id, Some(&said)).unwrap();
    doc.set_sheet_template(id, Some("A3")).unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["hojas.dwg", "hojas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        let found = read.layouts().into_iter().find(|l| l.name == "A-01");
        let id = found.unwrap().id;
        assert_eq!(read.sheet_kind(id).as_ref(), Some(&said), "{name}");
        assert_eq!(read.sheet_template(id).as_deref(), Some("A3"));
    }
    assert_eq!(doc.sheet_kind(other), None, "each says its own");
    doc.set_sheet_kind(id, None).unwrap();
    assert_eq!(doc.sheet_kind(id), None);
    assert_eq!(doc.sheet_template(id).as_deref(), Some("A3"));
}

#[test]
fn saying_it_is_a_change_that_is_undone() {
    let mut doc = Document::new();
    let id = doc.layouts()[0].id;
    let said = kind("Structures", "S-", 2);
    doc.begin_change().unwrap();
    doc.set_sheet_kind(id, Some(&said)).unwrap();
    let mut change = doc.commit_change().unwrap();
    assert!(change.summary().document_changed());
    doc.undo_change(&mut change).unwrap();
    assert_eq!(doc.sheet_kind(id), None);
    doc.redo_change(&mut change).unwrap();
    assert_eq!(doc.sheet_kind(id), Some(said));
}

#[test]
fn what_is_not_a_kind_is_refused_and_not_read() {
    let mut doc = Document::new();
    let id = doc.layouts()[0].id;
    for wrong in [
        kind(" ", "A-", 2),
        kind("A\n", "A-", 2),
        kind("A", "A;", 2),
        kind("A", "A\t", 2),
        kind("A", "A-", 0),
        kind("A", "A-", 7),
    ] {
        assert!(doc.set_sheet_kind(id, Some(&wrong)).is_err(), "{wrong:?}");
    }
    assert!(doc.set_sheet_kind(99_999, None).is_err());
    for said in ["", "2", "2;A-", "x;A-;A", "9;A-;A", "2;A-; "] {
        doc.keep_said(&[(&key(id), Some(said.to_owned()))]);
        assert_eq!(doc.sheet_kind(id), None, "{said:?}");
    }
}

#[test]
fn a_copy_has_it_and_so_does_one_brought() {
    let mut doc = Document::new();
    let id = doc.layouts()[0].id;
    let said = kind("Structures", "S-", 2);
    doc.set_sheet_kind(id, Some(&said)).unwrap();
    let copy = doc.copy_layout(id, "S-02").unwrap().id;
    assert_eq!(doc.sheet_kind(copy).as_ref(), Some(&said));
    let mut other = Document::new();
    let made = other.bring_layout(&doc, id, "S-07").unwrap().id;
    assert_eq!(other.sheet_kind(made).as_ref(), Some(&said));
}

#[test]
fn several_are_renamed_at_once() {
    let mut doc = Document::new();
    let first = doc.layouts()[0].id;
    doc.rename_layout(first, "A-02").unwrap();
    let second = doc.add_layout("A-01", None).unwrap();
    let third = doc.add_layout(&format!("~{first:X}"), None).unwrap();
    let to = |id: LayoutId, name: &str| (id, name.to_owned());
    // Each takes the other's.
    doc.rename_layouts(&[to(first, "A-01"), to(second, "a-02")])
        .unwrap();
    assert_eq!(names(&doc), ["A-01", "a-02", &format!("~{first:X}")]);
    // Refused whole: taken by one that stays, twice, or not a name.
    for wrong in [
        vec![to(first, "X"), to(second, &format!("~{first:x}"))],
        vec![to(first, "X"), to(third, "x")],
        vec![to(first, "A-02")],
        vec![to(first, "X"), to(second, "a/b")],
        vec![to(first, "X"), to(99_999, "Y")],
    ] {
        assert!(doc.rename_layouts(&wrong).is_err(), "{wrong:?}");
        assert_eq!(names(&doc)[..2], ["A-01", "a-02"]);
    }
}
