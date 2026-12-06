//! Tests of the current linetype and scale (a submodule of `current_style`).

use crate::document::Document;
use crate::linetypes::parse_linetype_file;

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
