//! Tests of how a viewport sees the layers (a submodule of `seen`).

use super::*;
use crate::sample_sheets::SampleWindow;
use crate::{Document, LayoutId};

/// A drawing with a line on each of two layers, a sheet with a viewport
/// that freezes the second layer and gives the first looks of its own, and
/// another that sees all as it is.
fn drawing() -> (Document, LayoutId, [LayerId; 2], [EntityId; 2]) {
    let mut doc = Document::new();
    let layers = ["Muros", "Muebles"].map(|name| {
        let id = doc.create_layer(name).unwrap();
        doc.set_current_layer(id).unwrap();
        let p = |x, y| arq_geometry::Point2::new(x, y).unwrap();
        doc.add_polyline(&[(p(0.0, 0.0), 0.0), (p(10.0, 0.0), 0.0)], false)
            .unwrap();
        id
    });
    let layout = doc.sample_sheet("A-01", (420.0, 297.0));
    let own = doc.sample_window(
        layout,
        SampleWindow {
            frozen: vec![layers[1]],
            ..SampleWindow::default()
        },
    );
    let plain = doc.sample_window(layout, SampleWindow::default());
    let walls = handle(layers[0]);
    let continuous = doc
        .cad()
        .line_types
        .iter()
        .find(|l| l.name.eq_ignore_ascii_case("Continuous"))
        .map(|l| l.handle)
        .unwrap();
    let packed = |bytes| i32::from_le_bytes(bytes);
    for (kind, value) in [
        (
            KnownXRecordKind::LayerViewportColorOverride,
            XRecordValue::Int32(packed([30, 20, 10, 0xC2])),
        ),
        (
            KnownXRecordKind::LayerViewportLineweightOverride,
            XRecordValue::Int32(70),
        ),
        (
            KnownXRecordKind::LayerViewportAlphaOverride,
            XRecordValue::Int32(0x0200_007F),
        ),
        (
            KnownXRecordKind::LayerViewportLinetypeOverride,
            XRecordValue::Handle(continuous),
        ),
    ] {
        assert!(
            doc.cad_mut()
                .set_layer_viewport_override(walls, kind, Handle::new(own), value)
        );
    }
    (doc, layout, layers, [own, plain])
}

#[test]
fn a_viewport_sees_layers_its_own_way() {
    let (doc, _, [walls, furniture], [own, plain]) = drawing();
    let looks = doc.layer_looks(own);
    let look = looks.of(walls).expect("looks of its own");
    assert_eq!(
        look.color,
        Some(Color::Rgb {
            r: 10,
            g: 20,
            b: 30
        })
    );
    assert_eq!(look.lineweight.unwrap().millimetres(0.25), 0.7);
    assert_eq!(look.linetype.as_deref(), Some("Continuous"));
    assert_eq!(look.transparency.unwrap().percent(), 50);
    assert!(!look.frozen);
    assert_eq!(
        looks.of(furniture),
        Some(&LayerLook {
            frozen: true,
            ..LayerLook::default()
        })
    );
    assert!(doc.layer_looks(plain).is_empty(), "as the layer table says");
    assert!(doc.layer_looks(999_999).is_empty(), "no viewport");
}

#[test]
fn what_is_drawn_through_it_looks_so() {
    let (doc, _, [_, furniture], [own, plain]) = drawing();
    let through = |id| {
        let sight = Sight {
            layers: doc.layer_looks(id),
            ..Sight::default()
        };
        doc.drawing_all_with_styles(&sight)
            .into_iter()
            .map(|(_, items)| items.first().map(|i| i.color))
            .collect::<Vec<_>>()
    };
    let seen = through(own);
    assert_eq!(
        seen.iter().flatten().collect::<Vec<_>>(),
        [&Color::Rgb {
            r: 10,
            g: 20,
            b: 30
        }],
        "the walls in its color, no furniture"
    );
    assert_eq!(through(plain).iter().flatten().count(), 2);
    let layers = doc.layers_seen(&doc.layer_looks(own));
    let frozen: Vec<_> = layers.iter().filter(|l| l.is_frozen()).collect();
    assert_eq!(frozen.len(), 1);
    assert_eq!(frozen[0].id(), furniture);
    assert!(
        doc.layers_uncounted().iter().all(|l| !l.is_frozen()),
        "elsewhere it is not"
    );
}

#[test]
fn a_color_by_index_and_what_is_no_color() {
    let of = |bytes| color_of(XRecordValue::Int32(i32::from_le_bytes(bytes)));
    assert_eq!(of([1, 0, 0, 0xC3]), Some(Color::Index(1)));
    assert_eq!(of([1, 0, 0, 0xC0]), None, "by layer says nothing");
    assert_eq!(color_of(XRecordValue::Double(1.0)), None);
}

#[test]
fn what_a_viewport_gives_the_layers_is_dropped() {
    let (mut doc, _, [walls, furniture], [own, plain]) = drawing();
    let kind = KnownXRecordKind::LayerViewportColorOverride;
    let red = i32::from_le_bytes([1, 0, 0, 0xC3]);
    assert!(doc.cad_mut().set_layer_viewport_override(
        handle(walls),
        kind,
        handle(plain),
        XRecordValue::Int32(red)
    ));
    doc.begin_change().unwrap();
    doc.drop_layer_looks(&[own]).unwrap();
    let mut change = doc.commit_change().unwrap();
    assert_eq!(change.summary().layers_modified(), [walls]);
    let dir = tempfile::tempdir().unwrap();
    let check = |doc: &Document| {
        let looks = doc.layer_looks(own);
        assert_eq!(looks.of(walls), None);
        assert!(looks.of(furniture).unwrap().frozen, "frozen it stays");
        let other = doc.layer_looks(plain);
        assert_eq!(other.of(walls).unwrap().color, Some(Color::Index(1)));
    };
    check(&doc);
    for name in ["capas.dwg", "capas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        check(&Document::open(&path).unwrap());
    }
    // Nothing of it is left behind in the record.
    let record = doc
        .cad()
        .xrecord(handle(walls), "ADSK_XREC_LAYER_LINEWT_OVR");
    assert!(record.unwrap().entries.is_empty());
    let record = doc
        .cad()
        .xrecord(handle(walls), "ADSK_XREC_LAYER_COLOR_OVR");
    assert_eq!(record.unwrap().entries.len(), 4);
    doc.undo_change(&mut change).unwrap();
    assert!(doc.layer_looks(own).of(walls).unwrap().color.is_some());
    // One that is no viewport drops nothing.
    assert!(doc.drop_layer_looks(&[own, 999_999]).is_err());
}
