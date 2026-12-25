//! Tests of a hatch made in another way (a submodule of `hatch_changed`).

use std::f64::consts::{FRAC_PI_2, FRAC_PI_4};

use acadrust::types::Vector3;
use arq_geometry::{GradientFigure, Islands, PatternLine};

use super::*;
use crate::entity::Color;
use crate::hatch_areas::tests::{circle, drawing, p, search, square};
use crate::pattern_file::PatternDefinition;

const ALL: HatchParts = HatchParts {
    fill: true,
    islands: true,
    origin: true,
    background: true,
    color: true,
    layer: true,
    transparency: true,
    associative: true,
};

fn only(set: impl FnOnce(&mut HatchParts)) -> HatchParts {
    let mut parts = HatchParts::default();
    set(&mut parts);
    parts
}

fn pattern(name: &str, angle: f64, scale: f64) -> HatchFill {
    HatchFill::Pattern {
        definition: PatternDefinition {
            name: name.to_owned(),
            description: String::new(),
            comments: Vec::new(),
            lines: vec![PatternLine::new(0.0, Point2::ORIGIN, 0.5, 2.0, vec![1.0, -1.0]).unwrap()],
        },
        angle,
        scale,
    }
}

/// A square of 20 with a disc in it, filled as `look` says.
fn hatched(look: &HatchLook) -> (Document, EntityId) {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 1.0)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let areas = [finder.at(p(9.0, 0.0)).unwrap()];
    let id = doc.add_hatches(&areas, look, false).unwrap()[0];
    (doc, id)
}

fn hatch(doc: &Document, id: EntityId) -> Hatch {
    match doc.cad().get_entity(handle(id)) {
        Some(EntityType::Hatch(hatch)) => (**hatch).clone(),
        other => panic!("not a hatch: {other:?}"),
    }
}

/// `doc` saved in each format and opened again.
fn reopened(doc: &Document) -> Vec<Document> {
    let dir = tempfile::tempdir().unwrap();
    let names = ["a.dwg", "a.dxf"];
    let open = |name: &str| {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        Document::open(&path).unwrap()
    };
    names.into_iter().map(open).collect()
}

#[test]
fn everything_it_has_changes_and_is_saved() {
    let mut first = HatchLook::new(pattern("UNO", FRAC_PI_4, 2.0));
    first.origin = p(3.0, 4.0);
    first.background = Some((Color::Index(2), Some(50)));
    let (mut doc, id) = hatched(&first);
    doc.create_layer("SOMBREADO").unwrap();
    let boundary = hatch(&doc, id).paths;
    let whole = |fill, background| HatchLook {
        fill,
        islands: Islands::Ignore,
        origin: p(1.0, -2.0),
        background,
        color: Some(Color::Rgb { r: 1, g: 2, b: 3 }),
        layer: Some("SOMBREADO".to_owned()),
        transparency: Some(40),
        associative: true,
    };
    let lines = HatchFill::Lines {
        angle: 0.25,
        spacing: 1.5,
        double: true,
    };
    let gradient = HatchFill::Gradient {
        figure: GradientFigure::Curved,
        inverted: true,
        colors: [Color::Index(1), Color::Index(5)],
        angle: 0.5,
        centered: false,
    };
    for (fill, behind) in [
        (pattern("DOS", 0.5, 3.0), Some((Color::Index(4), None))),
        (lines, None),
        (gradient, None),
        (HatchFill::Solid, None),
        (pattern("UNO", 0.0, 1.0), Some((Color::ByLayer, Some(10)))),
    ] {
        let lined = !matches!(fill, HatchFill::Solid | HatchFill::Gradient { .. });
        let look = whole(fill, behind);
        assert!(doc.change_hatch(id, &look, ALL).unwrap());
        assert!(!doc.change_hatch(id, &look, ALL).unwrap(), "so already");
        assert_eq!(hatch(&doc, id).paths, boundary);
        for doc in reopened(&doc).iter().chain([&doc]) {
            let ids: Vec<_> = doc.entities().iter().map(crate::Entity::id).collect();
            let found = ids.iter().find_map(|&id| doc.hatch_look(id)).unwrap();
            assert_eq!(found.islands, look.islands);
            assert_eq!(found.background, look.background);
            assert_eq!((found.color, &found.layer), (look.color, &look.layer));
            assert_eq!(found.transparency, look.transparency);
            if lined {
                assert_eq!(found.origin, look.origin);
            }
            match (&found.fill, &look.fill) {
                // Undone from the lines as the file has them.
                (
                    HatchFill::Pattern {
                        definition,
                        angle,
                        scale,
                    },
                    HatchFill::Pattern {
                        definition: wanted,
                        angle: turned,
                        scale: size,
                    },
                ) => {
                    assert_eq!(
                        (&definition.name, angle, scale),
                        (&wanted.name, turned, size)
                    );
                    let base = definition.lines[0].base();
                    assert!(base.distance_to(Point2::ORIGIN) < 1e-9, "{base:?}");
                    assert!((definition.lines[0].across().abs() - 2.0).abs() < 1e-9);
                }
                (found, wanted) => assert_eq!(found, wanted),
            }
        }
    }
}

#[test]
fn only_what_is_named_changes() {
    let mut first = HatchLook::new(pattern("UNO", FRAC_PI_4, 2.0));
    first.origin = p(3.0, 4.0);
    first.background = Some((Color::Index(2), Some(50)));
    first.color = Some(Color::Index(6));
    let (mut doc, id) = hatched(&first);
    let before = hatch(&doc, id);
    let other = HatchLook {
        origin: p(5.0, 0.0),
        islands: Islands::Outer,
        transparency: Some(20),
        ..HatchLook::new(HatchFill::Solid)
    };

    assert!(!doc.change_hatch(id, &other, HatchParts::default()).unwrap());
    // Another fill starts where the one before did.
    let fill = HatchLook::new(pattern("DOS", 0.0, 1.0));
    doc.change_hatch(id, &fill, only(|parts| parts.fill = true))
        .unwrap();
    let now = doc.hatch_look(id).unwrap();
    assert_eq!(
        (now.origin, now.background),
        (p(3.0, 4.0), first.background)
    );
    assert_eq!(
        hatch(&doc, id).pattern.lines[0].base_point,
        vector(p(3.0, 4.0))
    );
    // It starts elsewhere, as it was turned and scaled.
    doc.change_hatch(id, &first, only(|parts| parts.fill = true))
        .unwrap();
    doc.change_hatch(id, &other, only(|parts| parts.origin = true))
        .unwrap();
    let moved = hatch(&doc, id);
    let (line, was) = (&moved.pattern.lines[0], &before.pattern.lines[0]);
    assert_eq!(line.base_point, vector(p(5.0, 0.0)));
    assert!((line.offset - was.offset).length() < 1e-9 && (line.angle - was.angle).abs() < 1e-9);
    assert_eq!((moved.pattern_scale, moved.style), (2.0, before.style));
    doc.change_hatch(id, &first, only(|parts| parts.origin = true))
        .unwrap();

    for (parts, same) in [
        (only(|parts| parts.islands = true), before.common.clone()),
        (
            only(|parts| parts.transparency = true),
            acadrust::entities::EntityCommon {
                transparency: codec_transparency(20).unwrap(),
                ..before.common.clone()
            },
        ),
    ] {
        doc.change_hatch(id, &other, parts).unwrap();
        assert_eq!(hatch(&doc, id).common, same);
        assert_eq!(hatch(&doc, id).pattern_scale, 2.0);
    }
    assert_eq!(doc.hatch_look(id).unwrap().islands, Islands::Outer);
    // None: the current color and layer, and the layer's transparency.
    let layer = doc.create_layer("OTRA").unwrap();
    doc.set_current_layer(layer).unwrap();
    let plain = HatchLook::new(HatchFill::Solid);
    doc.change_hatch(
        id,
        &plain,
        HatchParts {
            fill: false,
            origin: false,
            ..ALL
        },
    )
    .unwrap();
    let now = doc.hatch_look(id).unwrap();
    assert_eq!((now.color, now.background), (Some(Color::ByLayer), None));
    assert_eq!(
        (now.layer.as_deref(), now.transparency),
        (Some("OTRA"), None)
    );
    assert!(matches!(now.fill, HatchFill::Pattern { .. }));
}

#[test]
fn a_mirrored_one_starts_where_it_is_told_in_the_drawing() {
    let (mut doc, id) = hatched(&HatchLook::new(pattern("UNO", 0.0, 1.0)));
    let turned = |doc: &mut Document, normal| {
        let entity = doc.cad_mut().get_entity_mut(handle(id));
        let Some(EntityType::Hatch(hatch)) = entity else {
            panic!("not a hatch")
        };
        hatch.normal = normal;
    };
    turned(&mut doc, Vector3::new(0.0, 0.0, -1.0));
    let look = HatchLook {
        origin: p(3.0, 4.0),
        ..HatchLook::new(HatchFill::Solid)
    };
    let origin = only(|parts| parts.origin = true);
    doc.change_hatch(id, &look, origin).unwrap();
    assert_eq!(hatch(&doc, id).pattern_origin(), vector(p(-3.0, 4.0)));
    turned(&mut doc, Vector3::new(0.0, 1.0, 1.0));
    assert!(doc.change_hatch(id, &look, origin).is_err());
}

#[test]
fn what_cannot_be_leaves_it_as_it_was() {
    let (mut doc, id) = hatched(&HatchLook::new(pattern("UNO", FRAC_PI_2, 1.0)));
    let before = hatch(&doc, id);
    let good = HatchLook::new(HatchFill::Solid);
    let bad = [
        HatchLook::new(pattern("UNO", f64::NAN, 1.0)),
        HatchLook::new(pattern("UNO", 0.0, 0.0)),
        HatchLook::new(pattern(" ", 0.0, 1.0)),
        HatchLook {
            color: Some(Color::Index(0)),
            ..good.clone()
        },
        HatchLook {
            background: Some((Color::Index(1), Some(91))),
            ..good.clone()
        },
        HatchLook {
            layer: Some("NO HAY".to_owned()),
            ..good.clone()
        },
        HatchLook {
            transparency: Some(91),
            ..good.clone()
        },
    ];
    for look in bad {
        assert!(doc.change_hatch(id, &look, ALL).is_err(), "{look:?}");
        assert_eq!(hatch(&doc, id), before);
    }
    assert!(doc.change_hatch(99_999, &good, ALL).is_err());
    let circle = doc.entities()[1].id();
    assert_eq!(doc.hatches_among(&[circle, id, 99_999]), [id]);
    assert!(doc.change_hatch(circle, &good, ALL).is_err());
}

#[test]
fn one_read_from_a_file_is_written_as_it_is_now() {
    // Plain: the first background it has brings its application's name too.
    let (doc, _) = hatched(&HatchLook::new(HatchFill::Solid));
    for mut doc in reopened(&doc) {
        let id = doc
            .entities()
            .iter()
            .map(crate::Entity::id)
            .find(|&id| doc.hatch_look(id).is_some())
            .unwrap();
        doc.create_layer("SOMBREADO").unwrap();
        let entity = doc.cad_mut().get_entity_mut(handle(id));
        let Some(EntityType::Hatch(raw)) = entity else {
            panic!("not a hatch")
        };
        raw.common.color_name = Some("RAL$9016".to_owned());
        let look = HatchLook {
            background: Some((Color::Index(4), Some(30))),
            color: Some(Color::Index(1)),
            layer: Some("SOMBREADO".to_owned()),
            ..HatchLook::new(pattern("DOS", 0.5, 3.0))
        };
        assert!(doc.change_hatch(id, &look, ALL).unwrap());
        let entity = doc.entity(id).unwrap();
        assert_eq!(
            (entity.color(), entity.layer()),
            (Color::Index(1), "SOMBREADO")
        );
        for doc in reopened(&doc).iter().chain([&doc]) {
            let ids: Vec<_> = doc.entities().iter().map(crate::Entity::id).collect();
            let (id, found) = ids
                .iter()
                .find_map(|&id| Some((id, doc.hatch_look(id)?)))
                .unwrap();
            assert!(matches!(found.fill, HatchFill::Pattern { .. }));
            assert_eq!(
                (found.color, found.background),
                (look.color, look.background)
            );
            assert_eq!(found.layer, look.layer);
            assert_eq!(hatch(doc, id).common.color_name, None);
        }
    }
}

#[test]
fn a_color_starts_nowhere() {
    let (mut doc, id) = hatched(&HatchLook::new(HatchFill::Solid));
    let look = HatchLook {
        origin: p(3.0, 4.0),
        ..HatchLook::new(HatchFill::Solid)
    };
    assert!(!doc.change_hatch(id, &look, ALL).unwrap());
    assert!(
        !doc.change_hatch(id, &look, only(|parts| parts.origin = true))
            .unwrap()
    );
}

#[test]
fn a_polygon_with_a_fill_is_not_one() {
    let (mut doc, id) = hatched(&HatchLook::new(HatchFill::Solid));
    let entity = doc.cad_mut().get_entity_mut(handle(id));
    let Some(EntityType::Hatch(hatch)) = entity else {
        panic!("not a hatch")
    };
    hatch.is_mpolygon = true;
    let look = HatchLook::new(pattern("DOS", 0.5, 3.0));
    assert!(doc.change_hatch(id, &look, ALL).is_err());
    assert_eq!(doc.hatches_among(&[id]), Vec::<EntityId>::new());
}
