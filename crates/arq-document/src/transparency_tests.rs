//! Which transparency an entity is drawn with (ADR 0048 D2).

use super::*;

const LAYER: Transparency = Transparency {
    percent: 40,
    dimmed: false,
};
const BLOCK: Transparency = Transparency {
    percent: 60,
    dimmed: false,
};

#[test]
fn a_setting_resolves_by_layer_by_block_and_its_own() {
    use TransparencySetting as S;
    assert_eq!(S::ByLayer.resolve(LAYER, Some(BLOCK)), LAYER);
    assert_eq!(S::ByBlock.resolve(LAYER, Some(BLOCK)), BLOCK);
    // ByBlock at the top level, out of any block: opaque.
    assert_eq!(S::ByBlock.resolve(LAYER, None), Transparency::OPAQUE);
    let own = Transparency::from_percent(25);
    assert_eq!(S::Own(own).resolve(LAYER, Some(BLOCK)), own);
}

#[test]
fn percentages_stop_at_ninety_and_give_the_opacity() {
    assert_eq!(Transparency::from_percent(90).percent(), 90);
    assert_eq!(Transparency::from_percent(95).percent(), 90);
    assert_eq!(Transparency::from_percent(255).percent(), 90);
    assert!(Transparency::OPAQUE.is_opaque());
    assert!(!Transparency::from_percent(1).is_opaque());
    assert_eq!(Transparency::OPAQUE.opacity(), 1.0);
    assert_eq!(Transparency::from_percent(50).opacity(), 0.5);
    assert!((Transparency::from_percent(90).opacity() - 0.1).abs() < 1e-12);
}

#[test]
fn the_codecs_values_as_the_layer_manager_rounds_them() {
    use TransparencySetting as S;
    use acadrust::types::Transparency as C;
    assert_eq!(S::from_codec(C::ByLayer), S::ByLayer);
    assert_eq!(S::from_codec(C::ByBlock), S::ByBlock);
    assert_eq!(S::from_codec(C::OPAQUE), S::Own(Transparency::OPAQUE));
    // Every percentage the layer manager writes reads back the same.
    for percent in 0..=90 {
        let written = C::from_percent(f64::from(percent) / 100.0);
        assert_eq!(
            S::from_codec(written),
            S::Own(Transparency::from_percent(percent)),
            "{percent} %"
        );
        assert_eq!(Transparency::of_layer(written).percent(), percent);
    }
    // Over 90 % in a file: drawn at 90 %.
    assert_eq!(
        S::from_codec(C::TRANSPARENT),
        S::Own(Transparency::from_percent(90))
    );
    // A layer's own is always explicit; one that is not counts as opaque.
    assert_eq!(Transparency::of_layer(C::ByBlock), Transparency::OPAQUE);
    assert_eq!(Transparency::of_layer(C::ByLayer), Transparency::OPAQUE);
}
