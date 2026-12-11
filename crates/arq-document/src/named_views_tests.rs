//! Tests of named views (a submodule of `named_views`).

use super::*;

fn office(doc: &mut Document) {
    doc.save_named_view("Oficina", [-1.0, -1.0, 1.0], (12.5, -3.0), 40.0, 64.0)
        .unwrap();
}

#[test]
fn a_new_drawing_has_no_named_views() {
    assert!(Document::new().named_views().is_empty());
}

#[test]
fn a_named_view_is_saved_and_read_back() {
    let mut doc = Document::new();
    office(&mut doc);
    doc.save_named_view("planta", [0.0, 0.0, 1.0], (1.0, 2.0), 10.0, 20.0)
        .unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["vistas.dwg", "vistas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap().named_views();
        let names: Vec<&str> = read.iter().map(|v| v.name.as_str()).collect();
        assert_eq!(
            names,
            ["Oficina", "planta"],
            "{name}: by name, ignoring case"
        );
        let view = &read[0];
        assert_eq!(view.view.direction, [-1.0, -1.0, 1.0], "{name}");
        assert_eq!(view.view.target, [0.0; 3], "{name}");
        assert_eq!(view.view.twist, 0.0, "{name}");
        assert_eq!(
            (view.view.center, view.view.height, view.width),
            ((12.5, -3.0), 40.0, 64.0),
            "{name}"
        );
    }
}

#[test]
fn saving_under_a_taken_name_redefines_that_view() {
    let mut doc = Document::new();
    office(&mut doc);
    let handle = doc.cad().views.get("Oficina").unwrap().handle;
    doc.save_named_view("OFICINA", [1.0, 0.0, 0.0], (0.0, 0.0), 5.0, 8.0)
        .unwrap();
    let views = doc.named_views();
    assert_eq!(views.len(), 1);
    assert_eq!(views[0].view.direction, [1.0, 0.0, 0.0]);
    assert_eq!(doc.cad().views.get("Oficina").unwrap().handle, handle);
}

#[test]
fn renaming_and_deleting_a_named_view() {
    let mut doc = Document::new();
    office(&mut doc);
    doc.rename_named_view("oficina", "Despacho").unwrap();
    assert!(doc.named_view("Oficina").is_none());
    assert_eq!(doc.named_view("despacho").unwrap().name, "Despacho");
    doc.rename_named_view("Despacho", "DESPACHO").unwrap();
    assert_eq!(
        doc.named_views()[0].name,
        "DESPACHO",
        "the case alone changes"
    );
    doc.delete_named_view("despacho").unwrap();
    assert!(doc.named_views().is_empty());
}

#[test]
fn what_cannot_be_done_is_refused_and_nothing_changes() {
    let mut doc = Document::new();
    office(&mut doc);
    doc.save_named_view("Sala", [0.0, 0.0, 1.0], (0.0, 0.0), 1.0, 1.0)
        .unwrap();
    let before = doc.named_views();
    let bad = |r: DocumentResult<()>| r.unwrap_err();
    for name in ["", " Sala", "a/b", "a*b"] {
        assert!(matches!(
            bad(doc.save_named_view(name, [0.0, 0.0, 1.0], (0.0, 0.0), 1.0, 1.0)),
            DocumentError::InvalidViewName(_)
        ));
    }
    for (direction, center, height, width) in [
        ([0.0, 0.0, 0.0], (0.0, 0.0), 1.0, 1.0),
        ([f64::NAN, 0.0, 1.0], (0.0, 0.0), 1.0, 1.0),
        ([0.0, 0.0, 1.0], (f64::INFINITY, 0.0), 1.0, 1.0),
        ([0.0, 0.0, 1.0], (0.0, 0.0), 0.0, 1.0),
        ([0.0, 0.0, 1.0], (0.0, 0.0), 1.0, -1.0),
    ] {
        assert!(matches!(
            bad(doc.save_named_view("Nueva", direction, center, height, width)),
            DocumentError::Geometry(_)
        ));
    }
    assert!(matches!(
        bad(doc.rename_named_view("Oficina", "sala")),
        DocumentError::ViewExists(_)
    ));
    assert!(matches!(
        bad(doc.rename_named_view("Nada", "Otra")),
        DocumentError::ViewNotFound(_)
    ));
    assert!(matches!(
        bad(doc.rename_named_view("Oficina", "a|b")),
        DocumentError::InvalidViewName(_)
    ));
    assert!(matches!(
        bad(doc.delete_named_view("Nada")),
        DocumentError::ViewNotFound(_)
    ));
    assert_eq!(doc.named_views(), before);
}

#[test]
fn paper_space_views_are_neither_listed_nor_replaced() {
    let mut doc = Document::new();
    let mut sheet = CodecView::new("Lamina");
    sheet.paper_space = true;
    sheet.handle = doc.cad_mut().allocate_handle();
    doc.cad_mut().views.add(sheet).unwrap();
    assert!(doc.named_views().is_empty());
    assert!(doc.named_view("Lamina").is_none());
    assert!(matches!(
        doc.save_named_view("lamina", [0.0, 0.0, 1.0], (0.0, 0.0), 1.0, 1.0),
        Err(DocumentError::ViewExists(_))
    ));
    assert!(matches!(
        doc.delete_named_view("Lamina"),
        Err(DocumentError::ViewNotFound(_))
    ));
    assert!(doc.cad().views.get("Lamina").unwrap().paper_space);
}

#[test]
fn each_change_is_an_edit_undone_whole() {
    let mut doc = Document::new();
    let step = |doc: &mut Document, edit: &dyn Fn(&mut Document)| {
        doc.begin_change().unwrap();
        edit(doc);
        let change = doc.commit_change().unwrap();
        assert!(change.summary().document_changed(), "an edit, as AutoCAD's");
        change
    };
    let mut saved = step(&mut doc, &|d| office(d));
    let mut renamed = step(&mut doc, &|d| {
        d.rename_named_view("Oficina", "Sala").unwrap()
    });
    let mut deleted = step(&mut doc, &|d| d.delete_named_view("Sala").unwrap());
    assert!(doc.named_views().is_empty());
    doc.undo_change(&mut deleted).unwrap();
    assert_eq!(doc.named_views()[0].name, "Sala");
    doc.undo_change(&mut renamed).unwrap();
    assert_eq!(doc.named_views()[0].name, "Oficina");
    doc.undo_change(&mut saved).unwrap();
    assert!(doc.named_views().is_empty());
    doc.redo_change(&mut saved).unwrap();
    assert_eq!(doc.named_views()[0].width, 64.0);
}
