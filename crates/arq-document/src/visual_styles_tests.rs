//! Tests of each viewport's visual style (a submodule of `visual_styles`).

use super::*;
use crate::tiled_viewports::ViewportLayout;

#[test]
fn a_new_viewport_is_2d_wireframe() {
    let doc = Document::new();
    let current = doc.current_viewport().unwrap();
    assert_eq!(doc.visual_style_of(current), Some("2dwireframe"));
    assert_eq!(doc.visual_style_of(current + 1_000_000), None);
}

#[test]
fn every_style_is_kept_by_name_and_render_mode() {
    let mut doc = Document::new();
    let current = doc.current_viewport().unwrap();
    for (name, _, mode) in STYLES {
        doc.set_visual_style_of(current, name).unwrap();
        // X-Ray has no render mode of its own: without its object, the
        // drawing reads it back as Shaded.
        let read = if name == "xray" { "shaded" } else { name };
        assert_eq!(doc.visual_style_of(current), Some(read));
        assert_eq!(doc.tiled_entry(current).unwrap().render_mode, mode);
    }
    assert!(doc.set_visual_style_of(current, "sketchy").is_err());
    assert!(
        doc.set_visual_style_of(current + 1_000_000, "wireframe")
            .is_err()
    );
}

#[test]
fn a_named_visual_style_object_is_pointed_to_and_read_first() {
    let mut doc = Document::new();
    let current = doc.current_viewport().unwrap();
    let handle = doc.cad_mut().allocate_handle();
    let style = acadrust::objects::VisualStyle {
        handle,
        description: "Hidden".to_owned(),
        ..Default::default()
    };
    doc.cad_mut()
        .objects
        .insert(handle, ObjectType::VisualStyle(style));
    assert!(doc.set_visual_style_of(current, "hidden").unwrap());
    assert_eq!(
        doc.tiled_entry(current).unwrap().visual_style_handle,
        handle
    );
    assert!(
        !doc.set_visual_style_of(current, "hidden").unwrap(),
        "no change"
    );
    // The object wins over a render mode that says otherwise.
    doc.tiled_entry_mut(current).unwrap().render_mode = ViewportRenderMode::Wireframe3D;
    assert_eq!(doc.visual_style_of(current), Some("hidden"));
    // A style the drawing has no object of points to none.
    doc.set_visual_style_of(current, "wireframe").unwrap();
    assert!(
        doc.tiled_entry(current)
            .unwrap()
            .visual_style_handle
            .is_null()
    );
}

#[test]
fn each_viewport_keeps_its_style_in_dwg_and_dxf() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    let (left, right) = (shown[0].id, shown[1].id);
    doc.set_visual_style_of(right, "wireframe").unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["estilos.dwg", "estilos.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        assert_eq!(read.visual_style_of(right), Some("wireframe"), "{name}");
        assert_eq!(read.visual_style_of(left), Some("2dwireframe"), "{name}");
    }
}
