//! Tests of text styles (a submodule of `text_styles`).

use super::*;
use arq_geometry::Point2;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn text(doc: &Document, id: u64) -> (String, f64, f64) {
    match doc.cad().get_entity(acadrust::Handle::new(id)) {
        Some(EntityType::Text(t)) => (t.style.clone(), t.width_factor, t.oblique_angle),
        _ => panic!("a text"),
    }
}

fn names(doc: &Document) -> Vec<String> {
    doc.text_styles().into_iter().map(|s| s.name).collect()
}

fn planos(doc: &mut Document) {
    doc.create_text_style("Planos", None).unwrap();
    let mut s = doc.text_style("Planos").unwrap();
    s.font_file = "arial.ttf".to_owned();
    s.font_family = "Arial".to_owned();
    s.width_factor = 0.8;
    s.oblique = 15f64.to_radians();
    s.height = 3.5;
    s.annotative = true;
    doc.set_text_style("Planos", &s).unwrap();
}

#[test]
fn a_new_drawing_has_standard_and_it_is_current() {
    let doc = Document::new();
    assert!(names(&doc).iter().any(|n| n == STANDARD));
    assert_eq!(doc.current_text_style(), STANDARD);
}

#[test]
fn a_style_is_made_changed_and_kept_through_dwg_and_dxf() {
    let mut doc = Document::new();
    planos(&mut doc);
    let dir = tempfile::tempdir().unwrap();
    for file in ["estilos.dwg", "estilos.dxf"] {
        let path = dir.path().join(file);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        let s = read.text_style("planos").expect(file);
        assert_eq!(s.name, "Planos", "{file}");
        assert_eq!(
            (s.font_file.as_str(), s.font_family.as_str()),
            ("arial.ttf", "Arial"),
            "{file}"
        );
        assert!((s.width_factor - 0.8).abs() < 1e-9, "{file}");
        assert!((s.oblique - 15f64.to_radians()).abs() < 1e-9, "{file}");
        assert!((s.height - 3.5).abs() < 1e-9, "{file}");
        assert!(s.annotative, "{file}");
    }
}

#[test]
fn new_copies_the_style_it_is_like() {
    let mut doc = Document::new();
    planos(&mut doc);
    doc.create_text_style("Rotulos", Some("PLANOS")).unwrap();
    let s = doc.text_style("Rotulos").unwrap();
    assert_eq!(s.font_family, "Arial");
    assert!((s.width_factor - 0.8).abs() < 1e-9);
    assert_ne!(
        doc.cad().text_styles.get("Rotulos").unwrap().handle,
        doc.cad().text_styles.get("Planos").unwrap().handle,
        "an entry of its own"
    );
    assert!(matches!(
        doc.create_text_style("rotulos", None),
        Err(DocumentError::TextStyleExists(_))
    ));
    assert!(matches!(
        doc.create_text_style("a<b", None),
        Err(DocumentError::InvalidName(_))
    ));
    assert!(matches!(
        doc.create_text_style("x", Some("nada")),
        Err(DocumentError::TextStyleNotFound(_))
    ));
}

#[test]
fn values_outside_autocad_s_limits_are_refused_and_change_nothing() {
    let mut doc = Document::new();
    planos(&mut doc);
    let before = doc.text_style("Planos").unwrap();
    for (what, change) in [
        (
            "width",
            (|s: &mut TextStyle| s.width_factor = 0.0) as fn(&mut TextStyle),
        ),
        ("width", |s| s.width_factor = 101.0),
        ("oblique", |s| s.oblique = 86f64.to_radians()),
        ("height", |s| s.height = -1.0),
        ("height", |s| s.height = f64::NAN),
        ("font", |s| s.font_file = "  ".to_owned()),
    ] {
        let mut s = before.clone();
        change(&mut s);
        assert!(doc.set_text_style("Planos", &s).is_err(), "{what}");
        assert_eq!(doc.text_style("Planos").unwrap(), before, "{what}");
    }
    let mut edge = before.clone();
    edge.oblique = -MAX_OBLIQUE;
    edge.width_factor = WIDTH_FACTOR_RANGE.1;
    doc.set_text_style("Planos", &edge).unwrap();
}

#[test]
fn a_new_text_takes_its_style_s_width_and_oblique_but_old_texts_keep_theirs() {
    let mut doc = Document::new();
    let old = doc.add_text("antes", p(0.0, 0.0), 2.5, 0.0).unwrap();
    planos(&mut doc);
    doc.set_current_text_style("planos").unwrap();
    assert_eq!(doc.current_text_style(), "Planos");
    let new = doc.add_text("despues", p(0.0, 10.0), 2.5, 0.0).unwrap();
    let (style, width, oblique) = text(&doc, new);
    assert_eq!(style, "Planos");
    assert!((width - 0.8).abs() < 1e-9 && (oblique - 15f64.to_radians()).abs() < 1e-9);
    // As AutoCAD: changing the style later leaves a made text's own.
    let mut s = doc.text_style("Planos").unwrap();
    s.width_factor = 1.5;
    doc.set_text_style("Planos", &s).unwrap();
    assert!((text(&doc, new).1 - 0.8).abs() < 1e-9);
    assert_eq!(text(&doc, old), ("Standard".to_owned(), 1.0, 0.0));
}

#[test]
fn renaming_carries_the_texts_and_the_current_style_along() {
    let mut doc = Document::new();
    planos(&mut doc);
    doc.set_current_text_style("Planos").unwrap();
    let id = doc.add_text("uno", p(0.0, 0.0), 2.5, 0.0).unwrap();
    doc.rename_text_style("planos", "Cotas").unwrap();
    assert_eq!(doc.current_text_style(), "Cotas");
    assert!(doc.text_style("Planos").is_none());
    match doc.cad().get_entity(acadrust::Handle::new(id)) {
        Some(EntityType::Text(t)) => assert_eq!(t.style, "Cotas"),
        _ => panic!("a text"),
    }
    doc.rename_text_style("Cotas", "COTAS").unwrap();
    assert_eq!(doc.current_text_style(), "COTAS", "only its case");
    for refused in [
        doc.rename_text_style("Standard", "Otro"),
        doc.rename_text_style("COTAS", "standard"),
        doc.rename_text_style("nada", "x"),
    ] {
        assert!(refused.is_err());
    }
}

#[test]
fn deleting_refuses_standard_the_current_and_those_in_use() {
    let mut doc = Document::new();
    planos(&mut doc);
    doc.create_text_style("Libre", None).unwrap();
    doc.set_current_text_style("Planos").unwrap();
    doc.add_text("uno", p(0.0, 0.0), 2.5, 0.0).unwrap();
    assert!(matches!(
        doc.delete_text_style("Standard"),
        Err(DocumentError::ProtectedTextStyle(_))
    ));
    assert!(matches!(
        doc.delete_text_style("planos"),
        Err(DocumentError::ProtectedTextStyle(_))
    ));
    doc.set_current_text_style("Libre").unwrap();
    assert!(doc.text_style_in_use("Planos"));
    assert!(matches!(
        doc.delete_text_style("Planos"),
        Err(DocumentError::TextStyleInUse(_))
    ));
    doc.set_current_text_style("Standard").unwrap();
    assert!(!doc.text_style_in_use("Libre"));
    doc.delete_text_style("libre").unwrap();
    assert!(doc.text_style("Libre").is_none());
}

#[test]
fn a_dimension_style_s_text_style_is_in_use() {
    let mut doc = Document::new();
    planos(&mut doc);
    let handle = doc.cad().text_styles.get("Planos").unwrap().handle;
    let mut dim = acadrust::tables::DimStyle::new("Arq");
    dim.dimtxsty_handle = handle;
    doc.cad_mut().dim_styles.add(dim).unwrap();
    assert!(doc.text_style_in_use("Planos"));
}

#[test]
fn a_shape_file_entry_is_not_a_style() {
    let mut doc = Document::new();
    let mut shape = acadrust::tables::TextStyle::new("");
    shape.font_file = "ltypeshp.shx".to_owned();
    shape.is_shape_file = true;
    shape.handle = doc.cad_mut().allocate_handle();
    doc.cad_mut().text_styles.add(shape).unwrap();
    assert!(names(&doc).iter().all(|n| !n.is_empty()));
}
