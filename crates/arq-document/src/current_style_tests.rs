//! Tests of the current linetype and scale (a submodule of `current_style`).

use crate::document::Document;
use crate::entity::{Color, PlanGeometry};
use crate::linetypes::parse_linetype_file;
use arq_geometry::{Geometry2, Line, Point2};

#[test]
fn the_current_linetype_and_scale_survive_dxf_and_dwg() {
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    doc.load_linetypes(&parse_linetype_file("*DASHED,Dashed\nA,1,-1\n").unwrap())
        .unwrap();
    doc.set_current_linetype("dashed").unwrap();
    doc.set_current_linetype_scale(2.5).unwrap();
    doc.commit_change().unwrap();
    let kept = |doc: &Document| (doc.current_linetype(), doc.current_linetype_scale());
    assert_eq!(kept(&doc), ("DASHED".to_owned(), 2.5));
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    assert_eq!(kept(&dxf), ("DASHED".to_owned(), 2.5), "through DXF");
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("current.dwg");
    std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
    let dwg = Document::open(&path).unwrap();
    assert_eq!(kept(&dwg), ("DASHED".to_owned(), 2.5), "through DWG");
}

#[test]
fn a_current_linetype_no_longer_loaded_reads_as_bylayer() {
    let mut doc = Document::new();
    doc.cad_mut().header.current_linetype_name = "GONE".to_owned();
    doc.cad_mut().header.current_entity_linetype_scale = f64::NAN;
    assert_eq!(doc.current_linetype(), "ByLayer");
    assert_eq!(doc.current_linetype_scale(), 1.0);
}

#[test]
fn the_current_color_and_lineweight_survive_dxf_and_dwg() {
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    doc.set_current_color(Color::Index(5)).unwrap();
    doc.set_current_lineweight("0.35 mm").unwrap();
    doc.commit_change().unwrap();
    let kept = |doc: &Document| (doc.current_color(), doc.current_lineweight());
    let blue = (Color::Index(5), "0.35 mm".to_owned());
    assert_eq!(kept(&doc), blue);
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    assert_eq!(kept(&dxf), blue, "through DXF");
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("current.dwg");
    std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
    let dwg = Document::open(&path).unwrap();
    assert_eq!(kept(&dwg), blue, "through DWG");
}

#[test]
fn bylayer_byblock_and_default_survive_dxf_and_dwg() {
    for (color, weight) in [
        (Color::ByBlock, "ByBlock"),
        (Color::ByLayer, "Default"),
        (Color::Index(255), "ByLayer"),
    ] {
        let mut doc = Document::new();
        doc.begin_change().unwrap();
        doc.set_current_color(color).unwrap();
        doc.set_current_lineweight(weight).unwrap();
        doc.commit_change().unwrap();
        let kept = |doc: &Document| (doc.current_color(), doc.current_lineweight());
        let expected = (color, weight.to_owned());
        let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
        assert_eq!(kept(&dxf), expected, "through DXF");
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("current.dwg");
        std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
        assert_eq!(
            kept(&Document::open(&path).unwrap()),
            expected,
            "through DWG"
        );
    }
}

#[test]
fn an_entitys_own_lineweight_survives_dxf_and_dwg() {
    let values = ["ByBlock", "Default", "0.00 mm", "0.53 mm", "2.11 mm"];
    let mut doc = Document::new();
    let zero = doc.current_layer().id();
    doc.begin_change().unwrap();
    let ids = values.map(|value| {
        let line = Line::new(
            Point2::new(0.0, 0.0).unwrap(),
            Point2::new(1.0, 0.0).unwrap(),
        )
        .unwrap();
        let id = doc
            .add_entity(PlanGeometry::new(Geometry2::Line(line)), zero)
            .unwrap();
        doc.set_entity_lineweight(id, value).unwrap();
        id
    });
    doc.commit_change().unwrap();
    let kept = |doc: &Document| ids.map(|id| doc.entity(id).unwrap().lineweight().to_owned());
    assert_eq!(kept(&doc), values);
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    assert_eq!(kept(&dxf), values, "through DXF");
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("own.dwg");
    std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
    assert_eq!(kept(&Document::open(&path).unwrap()), values, "through DWG");
}

#[test]
fn a_true_current_color_survives_dwg_and_reads_as_its_nearest_index_from_dxf() {
    // DXF's header keeps CECOLOR as an index only (group 62), as AutoCAD
    // writes it; DWG keeps the true color.
    let rgb = Color::Rgb { r: 255, g: 0, b: 0 };
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    doc.set_current_color(rgb).unwrap();
    doc.commit_change().unwrap();
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("current.dwg");
    std::fs::write(&path, doc.to_dwg_bytes().unwrap()).unwrap();
    assert_eq!(
        Document::open(&path).unwrap().current_color(),
        rgb,
        "through DWG"
    );
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    assert_eq!(
        dxf.current_color(),
        Color::Index(1),
        "red's index, through DXF"
    );
}

#[test]
fn a_current_color_or_lineweight_no_entity_may_take_reads_as_bylayer() {
    let mut doc = Document::new();
    doc.cad_mut().header.current_entity_color = acadrust::Color::None;
    // A raw DWG table index (29), as some writers leave it.
    doc.cad_mut().header.current_line_weight = 29;
    assert_eq!(doc.current_color(), Color::ByLayer);
    assert_eq!(doc.current_lineweight(), "ByLayer");
    doc.cad_mut().header.current_entity_color = acadrust::Color::Index(0);
    assert_eq!(doc.current_color(), Color::ByLayer);
}
