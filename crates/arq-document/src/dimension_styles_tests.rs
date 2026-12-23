//! Tests of dimension styles (a submodule of `dimension_styles`).

use super::*;
use acadrust::entities::{Leader, Tolerance};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn dimension(doc: &mut Document) -> u64 {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(100.0, 0.0),
        location: p(50.0, 20.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

fn style_of_dimension(doc: &Document, id: u64) -> String {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d.base().style_name.clone(),
        _ => panic!("a dimension"),
    }
}

/// Adds a sub-style of `parent` and a leader and tolerance that name it.
fn family(doc: &mut Document, parent: &str) -> (Handle, Handle) {
    let mut child = doc.cad().dim_styles.get(parent).unwrap().clone();
    child.name = format!("{parent}$2");
    child.handle = doc.cad_mut().allocate_handle();
    doc.cad_mut().dim_styles.add(child).unwrap();
    let mut leader = Leader::new();
    leader.dimension_style = parent.to_owned();
    let mut tolerance = Tolerance::new();
    tolerance.dimension_style_name = parent.to_owned();
    let leader = doc
        .cad_mut()
        .add_entity(EntityType::Leader(leader))
        .unwrap();
    let tolerance = doc
        .cad_mut()
        .add_entity(EntityType::Tolerance(tolerance))
        .unwrap();
    (leader, tolerance)
}

#[test]
fn a_new_drawing_lists_iso25_and_standard_and_its_header_has_no_overrides() {
    let doc = Document::new();
    assert_eq!(doc.dimension_styles(), ["ISO-25", "Standard"]);
    assert_eq!(doc.current_dimension_style(), "ISO-25");
    let style = doc.cad().dim_styles.get("ISO-25").unwrap();
    assert_eq!(header_with(doc.cad(), style), doc.cad().header);
    assert_eq!(doc.cad().header.dim_text_style_name, STANDARD);
    // ISO-25's, not the codec's defaults.
    assert!((doc.cad().header.dim_text_height - 2.5).abs() < 1e-12);
    assert_eq!(doc.cad().header.dim_decimal_separator, ',');
}

#[test]
fn new_copies_the_style_it_starts_with_or_standard() {
    let mut doc = Document::new();
    doc.create_dimension_style("Planos", Some("iso-25"))
        .unwrap();
    doc.create_dimension_style("Detalle", None).unwrap();
    let iso = doc.cad().dim_styles.get("ISO-25").unwrap().clone();
    let planos = doc.cad().dim_styles.get("Planos").unwrap().clone();
    assert_eq!(planos.name, "Planos");
    assert_ne!(planos.handle, iso.handle);
    assert_eq!(
        DimStyle {
            name: iso.name.clone(),
            handle: iso.handle,
            ..planos
        },
        iso
    );
    let detalle = doc.cad().dim_styles.get("Detalle").unwrap();
    assert!((detalle.dimtxt - 0.18).abs() < 1e-12);
    assert_eq!(
        doc.dimension_styles(),
        ["Detalle", "ISO-25", "Planos", "Standard"]
    );
    for (name, like) in [("planos", None), ("Otro", Some("Nada")), ("A$1", None)] {
        assert!(doc.create_dimension_style(name, like).is_err(), "{name}");
    }
    assert_eq!(doc.dimension_styles().len(), 4);
}

#[test]
fn set_current_copies_the_style_s_variables_into_the_header() {
    let mut doc = Document::new();
    doc.create_dimension_style("Detalle", None).unwrap();
    // Unlike any default, so only a copy puts it in the header.
    doc.cad_mut().dim_styles.get_mut("Detalle").unwrap().dimtxt = 0.35;
    doc.set_current_dimension_style("detalle").unwrap();
    let style = doc.cad().dim_styles.get("Detalle").unwrap().clone();
    let h = &doc.cad().header;
    assert_eq!(h.current_dimstyle_name, "Detalle");
    assert_eq!(h.current_dimstyle_handle, style.handle);
    assert!((h.dim_text_height - 0.35).abs() < 1e-12);
    assert!((h.dim_arrow_size - 0.18).abs() < 1e-12);
    assert_eq!(h.dim_decimal_separator, '.');
    assert_eq!(header_with(doc.cad(), &style), doc.cad().header);
    assert_eq!(doc.current_dimension_style(), "Detalle");
    let id = dimension(&mut doc);
    assert_eq!(style_of_dimension(&doc, id), "Detalle");
    assert!(doc.set_current_dimension_style("Nada").is_err());
    assert!(doc.set_current_dimension_style("Detalle$0").is_err());
    assert_eq!(doc.current_dimension_style(), "Detalle");
}

#[test]
fn renaming_carries_the_dimensions_leaders_tolerances_sub_styles_and_current_along() {
    let mut doc = Document::new();
    let id = dimension(&mut doc);
    let (leader, tolerance) = family(&mut doc, "ISO-25");
    doc.rename_dimension_style("iso-25", "Planos").unwrap();
    assert_eq!(doc.dimension_styles(), ["Planos", "Standard"]);
    assert!(doc.cad().dim_styles.get("Planos$2").is_some());
    assert!(doc.cad().dim_styles.get("ISO-25$2").is_none());
    assert_eq!(style_of_dimension(&doc, id), "Planos");
    match doc.cad().get_entity(leader) {
        Some(EntityType::Leader(l)) => assert_eq!(l.dimension_style, "Planos"),
        _ => panic!("a leader"),
    }
    match doc.cad().get_entity(tolerance) {
        Some(EntityType::Tolerance(t)) => assert_eq!(t.dimension_style_name, "Planos"),
        _ => panic!("a tolerance"),
    }
    assert_eq!(doc.cad().header.current_dimstyle_name, "Planos");
    assert_eq!(doc.current_dimension_style(), "Planos");
    assert_eq!(doc.dimension_style_uses("planos"), 3);
    doc.rename_dimension_style("Planos", "PLANOS").unwrap();
    assert_eq!(doc.current_dimension_style(), "PLANOS");
    doc.create_dimension_style("Otro", None).unwrap();
    for (old, new) in [
        ("Standard", "Base"),
        ("PLANOS", "otro"),
        ("PLANOS", "A$1"),
        ("Nada", "B"),
    ] {
        assert!(doc.rename_dimension_style(old, new).is_err(), "{old}→{new}");
    }
    assert_eq!(doc.dimension_styles(), ["Otro", "PLANOS", "Standard"]);
}

#[test]
fn deleting_refuses_standard_the_current_and_those_in_use_and_takes_sub_styles() {
    let mut doc = Document::new();
    doc.create_dimension_style("Usado", None).unwrap();
    doc.create_dimension_style("Libre", None).unwrap();
    family(&mut doc, "Usado");
    family(&mut doc, "Libre");
    let refused = |doc: &mut Document, name: &str| doc.delete_dimension_style(name).unwrap_err();
    assert!(matches!(
        refused(&mut doc, "Standard"),
        DocumentError::ProtectedDimensionStyle(_)
    ));
    assert!(matches!(
        refused(&mut doc, "ISO-25"),
        DocumentError::ProtectedDimensionStyle(_)
    ));
    assert!(matches!(
        refused(&mut doc, "usado"),
        DocumentError::DimensionStyleInUse(_)
    ));
    // Libre's leader and tolerance go; then it is free.
    let named: Vec<Handle> = doc
        .cad()
        .entities()
        .filter(|e| style_of(e) == Some("Libre"))
        .map(|e| e.common().handle)
        .collect();
    for h in named {
        doc.cad_mut().remove_entity(h);
    }
    doc.delete_dimension_style("libre").unwrap();
    assert!(doc.cad().dim_styles.get("Libre").is_none());
    assert!(doc.cad().dim_styles.get("Libre$2").is_none());
    assert!(doc.cad().dim_styles.get("Usado$2").is_some());
    assert_eq!(doc.dimension_styles(), ["ISO-25", "Standard", "Usado"]);
}

#[test]
fn summaries_count_uses_and_mark_external_styles() {
    let mut doc = Document::new();
    dimension(&mut doc);
    dimension(&mut doc);
    let mut external = doc.cad().dim_styles.get("Standard").unwrap().clone();
    external.name = "Plano|Cotas".to_owned();
    external.handle = doc.cad_mut().allocate_handle();
    doc.cad_mut().dim_styles.add(external).unwrap();
    let summaries = doc.dimension_style_summaries();
    let of = |name: &str| summaries.iter().find(|s| s.name == name).unwrap().clone();
    assert_eq!(of("ISO-25").uses, 2);
    assert!(!of("ISO-25").external);
    assert_eq!(of("Standard").uses, 0);
    assert!(of("Plano|Cotas").external);
    assert!(matches!(
        doc.rename_dimension_style("Plano|Cotas", "B"),
        Err(DocumentError::ProtectedDimensionStyle(_))
    ));
    assert!(matches!(
        doc.delete_dimension_style("Plano|Cotas"),
        Err(DocumentError::ProtectedDimensionStyle(_))
    ));
}

#[test]
fn the_preview_is_drawn_with_the_style_named_sized_to_its_text() {
    let mut doc = Document::new();
    doc.create_dimension_style("Igual", Some("ISO-25")).unwrap();
    doc.create_dimension_style("Flechas", Some("ISO-25"))
        .unwrap();
    doc.cad_mut().dim_styles.get_mut("Flechas").unwrap().dimasz = 5.0;
    let shapes = |name: &str| doc.dimension_style_sample(name, None).unwrap().pieces;
    assert_eq!(shapes("Igual"), shapes("ISO-25"));
    assert_ne!(shapes("Flechas"), shapes("ISO-25"));
    // The shape's bottom side is 5 times 2.4 texts long: 30 for ISO-25's
    // 2.5, 2.16 for Standard's 0.18.
    for (name, long) in [("ISO-25", 30.0), ("Standard", 2.16)] {
        let Shape::Line(bottom) = &shapes(name)[3].shape else {
            panic!("a line");
        };
        assert!((bottom.length() - long).abs() < 1e-9, "{name}");
    }
    // Its dimensions are drawn: more than the shape's own five lines.
    assert!(shapes("ISO-25").len() > 30);
    assert!(doc.dimension_style_sample("Nada", None).is_err());
}

#[test]
fn styles_made_renamed_and_current_are_kept_through_dwg_and_dxf() {
    let mut doc = Document::new();
    doc.create_dimension_style("Planos", None).unwrap();
    doc.set_current_dimension_style("Planos").unwrap();
    doc.rename_dimension_style("ISO-25", "Metrico").unwrap();
    let dir = tempfile::tempdir().unwrap();
    for file in ["cotas.dwg", "cotas.dxf"] {
        let path = dir.path().join(file);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        assert_eq!(
            read.dimension_styles(),
            ["Metrico", "Planos", "Standard"],
            "{file}"
        );
        assert_eq!(read.current_dimension_style(), "Planos", "{file}");
        assert!(
            (read.cad().header.dim_text_height - 0.18).abs() < 1e-9,
            "{file}"
        );
    }
}
