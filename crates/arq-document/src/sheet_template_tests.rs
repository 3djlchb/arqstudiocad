//! Tests of the template of a sheet (a submodule of `sheet_template`).

use super::*;

fn doc() -> (Document, LayoutId) {
    let mut doc = Document::new();
    let id = doc.add_layout("A-01", None).unwrap();
    (doc, id)
}

#[test]
fn it_is_kept_through_dwg_and_dxf() {
    let (mut doc, id) = doc();
    assert_eq!(doc.sheet_template(id), None);
    doc.set_scale_unit(Some(6)).unwrap();
    doc.set_sheet_template(id, Some(" Lámina A3 ")).unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["hojas.dwg", "hojas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        let found = read.layouts().into_iter().find(|l| l.name == "A-01");
        let template = read.sheet_template(found.unwrap().id);
        assert_eq!(template.as_deref(), Some("Lámina A3"), "{name}");
        assert_eq!(read.scale_unit(), Some(6), "beside what else is kept");
    }
    doc.set_sheet_template(id, None).unwrap();
    assert_eq!(doc.sheet_template(id), None);
    assert!(doc.set_sheet_template(99_999, Some("x")).is_err());
}

#[test]
fn a_copy_has_its_template_and_so_does_one_brought() {
    let (mut doc, id) = doc();
    doc.set_sheet_template(id, Some("A3")).unwrap();
    let copy = doc.copy_layout(id, "A-02").unwrap().id;
    assert_eq!(doc.sheet_template(copy).as_deref(), Some("A3"));
    let mut other = Document::new();
    let made = other.bring_layout(&doc, id, "A-07").unwrap().id;
    assert_eq!(other.sheet_template(made).as_deref(), Some("A3"));
    let plain = doc.add_layout("A-03", None).unwrap();
    let made = other.bring_layout(&doc, plain, "A-08").unwrap().id;
    assert_eq!(other.sheet_template(made), None);
}
