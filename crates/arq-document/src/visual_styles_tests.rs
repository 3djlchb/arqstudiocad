//! Tests of each viewport's visual style (a submodule of `visual_styles`).

use super::*;
use acadrust::types::DxfVersion;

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
        // X-Ray too, though it has no render mode of its own: its object.
        assert_eq!(doc.visual_style_of(current), Some(name));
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
    // 2D Wireframe, which a drawing need not have, points to none.
    doc.set_visual_style_of(current, "2dwireframe").unwrap();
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

fn xray_objects(doc: &Document) -> Vec<(Handle, &VisualStyle)> {
    objects_of(doc, XRAY)
}

fn objects_of<'a>(doc: &'a Document, name: &str) -> Vec<(Handle, &'a VisualStyle)> {
    doc.cad()
        .objects
        .iter()
        .filter_map(|(handle, object)| match object {
            ObjectType::VisualStyle(style) if style.description == name => Some((*handle, style)),
            _ => None,
        })
        .collect()
}

fn autocad_sample() -> Document {
    // AutoCAD 2018's drawing, a public sample (fetched by
    // tools/fetch_codec_samples.py).
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../target/corpus/acadrust/anonymous-names.dwg");
    Document::open(&path).unwrap()
}

#[test]
fn xray_gives_a_drawing_without_it_autocads_object_once() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    let (left, right) = (shown[0].id, shown[1].id);
    assert!(xray_objects(&doc).is_empty(), "a new drawing has none");
    // 2D Wireframe, and an unknown viewport, add nothing.
    doc.set_visual_style_of(left, "2dwireframe").unwrap();
    assert!(doc.set_visual_style_of(left + 1_000_000, "xray").is_err());
    assert!(xray_objects(&doc).is_empty());

    assert!(doc.set_visual_style_of(left, "xray").unwrap());
    let [(handle, style)] = xray_objects(&doc)[..] else {
        panic!("one X-Ray object")
    };
    assert_eq!(doc.tiled_entry(left).unwrap().visual_style_handle, handle);
    let dictionary = doc.cad().header.acad_visualstyle_dict_handle;
    assert_eq!(style.owner, dictionary);
    assert_eq!(style.reactors, vec![dictionary]);
    let Some(ObjectType::Dictionary(entries)) = doc.cad().objects.get(&dictionary) else {
        panic!("the ACAD_VISUALSTYLE dictionary")
    };
    assert_eq!(entries.entries, vec![(XRAY.to_owned(), handle)]);

    // The second viewport, and the first again, use the same one.
    assert!(doc.set_visual_style_of(right, "xray").unwrap());
    assert!(!doc.set_visual_style_of(left, "xray").unwrap(), "no change");
    assert_eq!(xray_objects(&doc).len(), 1);
    assert_eq!(doc.tiled_entry(right).unwrap().visual_style_handle, handle);
    assert_eq!(doc.visual_style_of(right), Some("xray"));
}

#[test]
fn a_drawing_without_the_dictionary_is_given_no_object() {
    let mut doc = Document::new();
    let current = doc.current_viewport().unwrap();
    let dictionary = doc.cad().header.acad_visualstyle_dict_handle;
    doc.cad_mut().objects.remove(&dictionary);
    assert!(doc.set_visual_style_of(current, "xray").unwrap());
    assert!(xray_objects(&doc).is_empty());
    assert!(
        doc.tiled_entry(current)
            .unwrap()
            .visual_style_handle
            .is_null()
    );
    assert_eq!(
        doc.visual_style_of(current),
        Some("shaded"),
        "its render mode"
    );
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn the_objects_given_to_a_drawing_are_autocads() {
    let sample = autocad_sample();
    for (_, name, _) in &STYLES[1..] {
        let [(_, autocad)] = objects_of(&sample, name)[..] else {
            panic!("the sample's {name}")
        };
        let ours = autocads_style(name, autocad.handle, autocad.owner);
        assert_eq!(ours.as_ref(), Some(autocad), "{name}");
    }
    assert!(autocads_style("2dWireframe", Handle::NULL, Handle::NULL).is_none());
}

/// ProgeCAD reads a viewport's style by its object alone (ADR 0057, the
/// amendment from ADR 0072's delivery 7).
#[test]
fn every_style_but_2d_wireframe_is_kept_by_an_object_the_file_has() {
    let dir = tempfile::tempdir().unwrap();
    for (style, name, _) in &STYLES[1..] {
        let mut doc = Document::new();
        let current = doc.current_viewport().unwrap();
        doc.set_visual_style_of(current, style).unwrap();
        for ext in ["dwg", "dxf"] {
            let path = dir.path().join(format!("{style}.{ext}"));
            doc.save(&path).unwrap();
            let read = Document::open(&path).unwrap();
            let [(handle, _)] = objects_of(&read, name)[..] else {
                panic!("one object of {style} in {ext}")
            };
            let entry = read.tiled_entry(current).unwrap();
            assert_eq!(entry.visual_style_handle, handle, "{style} {ext}");
            let styles = read.cad().header.acad_visualstyle_dict_handle;
            let Some(ObjectType::Dictionary(entries)) = read.cad().objects.get(&styles) else {
                panic!("the ACAD_VISUALSTYLE dictionary of {ext}")
            };
            assert_eq!(entries.entries, vec![((*name).to_owned(), handle)]);
        }
    }
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn a_drawing_with_autocads_xray_keeps_using_it() {
    let mut doc = autocad_sample();
    let [(handle, _)] = xray_objects(&doc)[..] else {
        panic!("the sample's X-Ray")
    };
    let current = doc.current_viewport().unwrap();
    doc.set_visual_style_of(current, "xray").unwrap();
    assert_eq!(xray_objects(&doc).len(), 1);
    assert_eq!(
        doc.tiled_entry(current).unwrap().visual_style_handle,
        handle
    );
}

#[test]
fn xray_is_kept_in_a_new_drawing_saved_in_each_version() {
    let dir = tempfile::tempdir().unwrap();
    let versions = [
        DxfVersion::AC1015,
        DxfVersion::AC1018,
        DxfVersion::AC1021,
        DxfVersion::AC1024,
        DxfVersion::AC1027,
        DxfVersion::AC1032,
    ];
    for version in versions {
        let mut doc = Document::new();
        doc.cad_mut().version = version;
        let current = doc.current_viewport().unwrap();
        doc.set_visual_style_of(current, "xray").unwrap();
        // A viewport names its visual style from 2007 on; before, it keeps
        // the render mode alone, as AutoCAD's does.
        let kept = if version >= DxfVersion::AC1021 {
            "xray"
        } else {
            "shaded"
        };
        for ext in ["dwg", "dxf"] {
            let path = dir.path().join(format!("rayos-{version:?}.{ext}"));
            doc.save(&path)
                .unwrap_or_else(|e| panic!("{version:?} {ext}: {e}"));
            let read = Document::open(&path).unwrap();
            assert_eq!(
                read.visual_style_of(current),
                Some(kept),
                "{version:?} {ext}"
            );
            if kept == "xray" {
                // Saved again, it gains no second one.
                assert_eq!(xray_objects(&read).len(), 1, "{version:?} {ext}");
                read.save(&path).unwrap();
                let again = Document::open(&path).unwrap();
                assert_eq!(xray_objects(&again).len(), 1, "{version:?} {ext}");
                assert_eq!(again.visual_style_of(current), Some("xray"));
            }
        }
    }
}

#[test]
fn undoing_an_earlier_edit_leaves_the_xray_object_its_viewport_uses() {
    let mut doc = Document::new();
    let current = doc.current_viewport().unwrap();
    // An edit that puts the drawing's objects back when undone.
    doc.begin_change().unwrap();
    doc.create_layer("Muros").unwrap();
    let mut change = doc.commit_change().unwrap();
    doc.set_visual_style_of(current, "xray").unwrap();
    let [(handle, _)] = xray_objects(&doc)[..] else {
        panic!("one X-Ray object")
    };
    let dictionary = doc.cad().header.acad_visualstyle_dict_handle;
    let entries = |doc: &Document| match doc.cad().objects.get(&dictionary) {
        Some(ObjectType::Dictionary(d)) => d.entries.clone(),
        _ => panic!("the dictionary"),
    };
    for step in ["undo", "redo", "undo"] {
        if step == "undo" {
            doc.undo_change(&mut change).unwrap();
        } else {
            doc.redo_change(&mut change).unwrap();
        }
        assert_eq!(xray_objects(&doc).len(), 1, "{step}");
        assert_eq!(
            doc.tiled_entry(current).unwrap().visual_style_handle,
            handle,
            "{step}"
        );
        assert_eq!(entries(&doc), vec![(XRAY.to_owned(), handle)], "{step}");
        assert_eq!(doc.visual_style_of(current), Some("xray"), "{step}");
    }
    // Saved, the viewport names an object the file has.
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("deshacer.dwg");
    doc.save(&path).unwrap();
    assert_eq!(
        Document::open(&path).unwrap().visual_style_of(current),
        Some("xray")
    );
}

#[test]
fn a_viewport_s_style_found_nowhere_is_pointed_to_no_more() {
    let mut doc = Document::new();
    let current = doc.current_viewport().unwrap();
    doc.set_visual_style_of(current, "xray").unwrap();
    let [(handle, _)] = xray_objects(&doc)[..] else {
        panic!("one X-Ray object")
    };
    doc.cad_mut().objects.remove(&handle);
    doc.keep_viewports_visual_styles(&acadrust::CadDocument::new());
    assert!(
        doc.tiled_entry(current)
            .unwrap()
            .visual_style_handle
            .is_null()
    );
}
