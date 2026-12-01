//! Which lineweight an entity is drawn with, and LWDISPLAY (ADR 0047).

use super::*;

const LAYER: Lineweight = Lineweight::Hundredths(50);
const BLOCK: Lineweight = Lineweight::Hundredths(70);

#[test]
fn a_setting_resolves_by_layer_by_block_and_by_default() {
    use LineweightSetting as S;
    assert_eq!(S::ByLayer.resolve(LAYER, Some(BLOCK)), LAYER);
    assert_eq!(S::ByBlock.resolve(LAYER, Some(BLOCK)), BLOCK);
    // ByBlock at the top level, out of any block: the default.
    assert_eq!(S::ByBlock.resolve(LAYER, None), Lineweight::Default);
    assert_eq!(S::Default.resolve(LAYER, Some(BLOCK)), Lineweight::Default);
    assert_eq!(
        S::Hundredths(35).resolve(LAYER, Some(BLOCK)),
        Lineweight::Hundredths(35)
    );
}

#[test]
fn widths_in_millimetres_the_default_the_users() {
    assert_eq!(Lineweight::Hundredths(211).millimetres(0.25), 2.11);
    assert_eq!(Lineweight::Hundredths(0).millimetres(0.25), 0.0);
    assert_eq!(Lineweight::Default.millimetres(0.25), 0.25);
    assert_eq!(Lineweight::Default.millimetres(0.3), 0.3);
}

#[test]
fn the_codecs_values_and_a_broken_one() {
    use LineweightSetting as S;
    use acadrust::types::LineWeight as C;
    assert_eq!(S::from_codec(C::ByLayer), S::ByLayer);
    assert_eq!(S::from_codec(C::ByBlock), S::ByBlock);
    assert_eq!(S::from_codec(C::Default), S::Default);
    assert_eq!(S::from_codec(C::Value(50)), S::Hundredths(50));
    assert_eq!(S::from_codec(C::Value(211)), S::Hundredths(211));
    // Out of AutoCAD's range: not drawable, so the default.
    assert_eq!(S::from_codec(C::Value(212)), S::Default);
    assert_eq!(S::from_codec(C::Value(-7)), S::Default);
    // A layer's own is never ByLayer or ByBlock.
    assert_eq!(S::ByLayer.of_layer(), Lineweight::Default);
    assert_eq!(S::Hundredths(9).of_layer(), Lineweight::Hundredths(9));
}

#[test]
fn lwdisplay_is_off_in_a_new_drawing_and_kept_through_dxf_and_dwg() {
    let mut doc = Document::new();
    assert!(!doc.lineweight_display());
    doc.set_lineweight_display(true);
    assert!(doc.lineweight_display());
    let folder = tempfile::tempdir().unwrap();
    for name in ["shown.dxf", "shown.dwg"] {
        let path = folder.path().join(name);
        doc.save(&path).unwrap();
        assert!(
            Document::open(&path).unwrap().lineweight_display(),
            "{name}"
        );
    }
    doc.set_lineweight_display(false);
    let path = folder.path().join("hidden.dwg");
    doc.save(&path).unwrap();
    assert!(!Document::open(&path).unwrap().lineweight_display());
}
