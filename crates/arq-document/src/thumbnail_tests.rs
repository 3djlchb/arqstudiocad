//! The preview a drawing's DWG keeps, written on save (ADR 0063 D5).

use acadrust::types::DxfVersion;
use arq_geometry::{Line, Point2};

use crate::document::Document;
use crate::entity::PlanGeometry;
use crate::thumbnail::{Thumbnail, ThumbnailFormat};

fn drawing() -> Document {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    let line = Line::new(
        Point2::new(0.0, 0.0).unwrap(),
        Point2::new(10.0, 5.0).unwrap(),
    )
    .unwrap();
    doc.add_entity(PlanGeometry::at_elevation(line.into(), 0.0).unwrap(), layer)
        .unwrap();
    doc
}

fn png(tag: u8) -> Thumbnail {
    Thumbnail {
        format: ThumbnailFormat::Png,
        data: vec![0x89, b'P', b'N', b'G', tag],
    }
}

#[test]
fn the_form_autocad_writes_for_the_version_saved() {
    let mut doc = Document::new();
    assert_eq!(
        doc.thumbnail_format(),
        ThumbnailFormat::Png,
        "a new drawing"
    );
    for (version, format) in [
        (DxfVersion::AC1012, ThumbnailFormat::Bmp),
        (DxfVersion::AC1014, ThumbnailFormat::Bmp),
        (DxfVersion::AC1015, ThumbnailFormat::Bmp),
        (DxfVersion::AC1018, ThumbnailFormat::Bmp),
        (DxfVersion::AC1021, ThumbnailFormat::Bmp),
        (DxfVersion::AC1024, ThumbnailFormat::Bmp),
        (DxfVersion::AC1027, ThumbnailFormat::Png),
        (DxfVersion::AC1032, ThumbnailFormat::Png),
        (DxfVersion::AC1009, ThumbnailFormat::Png),
        (DxfVersion::Unknown, ThumbnailFormat::Png),
    ] {
        doc.cad_mut().version = version;
        assert_eq!(doc.thumbnail_format(), format, "{version:?}");
    }
}

#[test]
fn a_saved_dwg_keeps_the_thumbnail_given() {
    let dir = tempfile::tempdir().unwrap();
    let doc = drawing();
    assert_eq!(doc.thumbnail(), None, "a new drawing has none");
    let path = dir.path().join("plano.dwg");
    doc.save_with_thumbnail(&path, |_| false, Some(&png(1)))
        .unwrap();
    let back = Document::open(&path).unwrap();
    assert_eq!(back.thumbnail(), Some(png(1)));
    assert_eq!(doc.thumbnail(), None, "the drawing itself is not changed");

    let bmp = Thumbnail {
        format: ThumbnailFormat::Bmp,
        data: vec![40, 0, 0, 0, 1, 2, 3],
    };
    let mut old = drawing();
    old.cad_mut().version = DxfVersion::AC1015;
    let path = dir.path().join("2000.dwg");
    old.save_with_thumbnail(&path, |_| false, Some(&bmp))
        .unwrap();
    let back = Document::open(&path).unwrap();
    assert_eq!(back.version_code(), "AC1015");
    assert_eq!(back.thumbnail(), Some(bmp));
}

#[test]
fn without_one_the_thumbnail_read_is_kept() {
    let dir = tempfile::tempdir().unwrap();
    let first = dir.path().join("a.dwg");
    drawing()
        .save_with_thumbnail(&first, |_| false, Some(&png(7)))
        .unwrap();
    let read = Document::open(&first).unwrap();
    let again = dir.path().join("b.dwg");
    read.save(&again).unwrap();
    assert_eq!(Document::open(&again).unwrap().thumbnail(), Some(png(7)));
    // A newer one replaces it.
    read.save_with_thumbnail(&again, |_| false, Some(&png(8)))
        .unwrap();
    assert_eq!(Document::open(&again).unwrap().thumbnail(), Some(png(8)));
}

#[test]
fn a_dxf_keeps_no_thumbnail_given() {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("plano.dxf");
    drawing()
        .save_with_thumbnail(&path, |_| false, Some(&png(1)))
        .unwrap();
    assert_eq!(Document::open(&path).unwrap().thumbnail(), None);
}
