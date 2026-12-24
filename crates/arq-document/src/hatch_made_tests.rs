//! Tests of the hatches HATCH makes (a submodule of `hatch_made`): what
//! they are drawn as, here and after being saved and opened again.

use std::f64::consts::{FRAC_PI_4, PI};

use arq_geometry::Tolerance;

use super::*;
use crate::drawing::{DrawItem, Shape};
use crate::hatch_areas::tests::{circle, drawing, p, search, square};
use crate::matching::MatchSettings;

/// A square of 20 with one of 12 in it and a disc of radius 1 in this one.
fn nested() -> (Document, Vec<EntityId>) {
    drawing(vec![
        square(0.0, 0.0, 10.0),
        square(0.0, 0.0, 6.0),
        circle(0.0, 0.0, 1.0),
    ])
}

fn at(doc: &Document, ids: &[EntityId], points: &[(f64, f64)], islands: Islands) -> Vec<FoundArea> {
    let finder = doc.area_finder(ids, search(islands)).unwrap();
    let found = points.iter().map(|&(x, y)| finder.at(p(x, y)).unwrap());
    found.collect()
}

/// Lines 2 apart, dashes of 1 and gaps of 1 along them.
fn bricks() -> PatternDefinition {
    PatternDefinition {
        name: "LADRILLO".to_owned(),
        description: "Prueba".to_owned(),
        comments: Vec::new(),
        lines: vec![PatternLine::new(0.0, Point2::ORIGIN, 0.5, 2.0, vec![1.0, -1.0]).unwrap()],
    }
}

fn pattern(angle: f64, scale: f64) -> HatchFill {
    HatchFill::Pattern {
        definition: bricks(),
        angle,
        scale,
    }
}

fn hatch(doc: &Document, id: EntityId) -> &Hatch {
    match doc.cad().get_entity(crate::translate::handle(id)) {
        Some(EntityType::Hatch(hatch)) => hatch,
        other => panic!("not a hatch: {other:?}"),
    }
}

/// What hatch `id` draws, without its boundary.
fn drawn(doc: &Document, id: EntityId) -> Vec<DrawItem> {
    let items = doc.drawing(id).unwrap();
    let seen = items.into_iter();
    seen.filter(|i| !matches!(i.shape, Shape::Edge(_)))
        .collect()
}

fn fills(item: &DrawItem, x: f64, y: f64) -> bool {
    match &item.shape {
        Shape::Fill(area) => area.contains(p(x, y)),
        Shape::Pattern(pattern) => pattern.area.contains(p(x, y)),
        Shape::Gradient(fill) => fill.gradient.area().contains(p(x, y)),
        other => panic!("not a fill: {other:?}"),
    }
}

/// `doc` saved in each format and opened again.
fn reopened(doc: &Document) -> Vec<Document> {
    let dir = tempfile::tempdir().unwrap();
    ["a.dwg", "a.dxf"]
        .into_iter()
        .map(|name| {
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let back = Document::open(&path).unwrap();
            assert_eq!(doc.validate_roundtrip(&back), Vec::<String>::new());
            back
        })
        .collect()
}

#[test]
fn a_solid_hatch_fills_all_but_its_islands_and_is_saved() {
    let (mut doc, ids) = nested();
    let layer = doc.create_layer("SOMBREADO").unwrap();
    doc.set_current_layer(layer).unwrap();
    let areas = at(&doc, &ids, &[(9.0, 0.0)], Islands::Normal);
    let look = HatchLook::new(HatchFill::Solid);
    let made = doc.add_hatches(&areas, &look, false).unwrap();
    assert_eq!(made.len(), 1);
    for doc in std::iter::once(doc.snapshot()).chain(reopened(&doc)) {
        let own = hatch(&doc, made[0]);
        assert!(own.is_solid && !own.is_associative && own.pattern.name == "SOLID");
        assert_eq!(own.common.layer, "SOMBREADO");
        assert_eq!(own.seed_points, [Vector2::new(9.0, 0.0)]);
        let flags: Vec<u32> = own.paths.iter().map(|path| path.flags.bits()).collect();
        assert_eq!(flags, [7, 22, 6], "as AutoCAD marks them");
        let items = drawn(&doc, made[0]);
        assert_eq!(items.len(), 1);
        assert!(fills(&items[0], 9.0, 0.0) && fills(&items[0], 0.0, 0.0));
        assert!(!fills(&items[0], 3.0, 0.0) && !fills(&items[0], 11.0, 0.0));
    }
}

#[test]
fn several_areas_are_one_hatch_or_one_each() {
    let (mut doc, ids) = nested();
    let look = HatchLook::new(HatchFill::Solid);
    let areas = at(
        &doc,
        &ids,
        &[(9.0, 0.0), (3.0, 0.0), (0.0, 0.0)],
        Islands::Normal,
    );
    // The ring and what is inside it: together, the whole square.
    let one = doc.add_hatches(&areas, &look, false).unwrap();
    assert_eq!((one.len(), hatch(&doc, one[0]).paths.len()), (1, 1));
    let whole = drawn(&doc, one[0]);
    assert!([9.0, 3.0, 0.0].iter().all(|&x| fills(&whole[0], x, 0.0)));
    let each = doc.add_hatches(&areas, &look, true).unwrap();
    assert_eq!(each.len(), 2);
    // The outermost only, and the disc apart: both are filled.
    let areas = at(&doc, &ids, &[(9.0, 0.0), (0.0, 0.0)], Islands::Outer);
    let look = HatchLook {
        islands: Islands::Outer,
        ..look
    };
    let both = doc.add_hatches(&areas, &look, false).unwrap();
    assert_eq!(both.len(), 1);
    let both = drawn(&doc, both[0]);
    assert!(fills(&both[0], 9.0, 0.0) && fills(&both[0], 0.0, 0.0));
    assert!(!fills(&both[0], 3.0, 0.0));
    let alone = doc.add_hatches(&areas[..1], &look, false).unwrap();
    assert_eq!(hatch(&doc, alone[0]).style, HatchStyleType::Outer);
}

#[test]
fn a_pattern_is_drawn_from_its_origin_at_its_scale_and_angle() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0)], Islands::Normal);
    let look = HatchLook {
        origin: p(1.0, 1.0),
        ..HatchLook::new(pattern(FRAC_PI_4, 3.0))
    };
    let made = doc.add_hatches(&areas, &look, false).unwrap()[0];
    for doc in std::iter::once(doc.snapshot()).chain(reopened(&doc)) {
        let own = hatch(&doc, made);
        assert_eq!(own.pattern.name, "LADRILLO");
        assert_eq!(own.pattern_type, HatchPatternType::Predefined);
        assert!((own.pattern_scale - 3.0).abs() < 1e-9);
        assert!((own.pattern_angle - FRAC_PI_4).abs() < 1e-9);
        let items = drawn(&doc, made);
        let Shape::Pattern(pattern) = &items[0].shape else {
            panic!("no pattern");
        };
        let line = &pattern.lines[0];
        assert!((line.angle() - FRAC_PI_4).abs() < 1e-9);
        assert!(line.base().approx_eq(p(1.0, 1.0), Tolerance::DEFAULT));
        assert!((line.along() - 1.5).abs() < 1e-9 && (line.across() - 6.0).abs() < 1e-9);
        assert_eq!(line.dashes(), [3.0, -3.0]);
        // The one there is the one it was made with.
        assert_eq!(doc.hatch_patterns()[0].definition.name, "LADRILLO");
    }
}

#[test]
fn typed_lines_cross_when_double() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0)], Islands::Normal);
    for (double, count) in [(false, 1), (true, 2)] {
        let look = HatchLook::new(HatchFill::Lines {
            angle: 0.5,
            spacing: 0.25,
            double,
        });
        let made = doc.add_hatches(&areas, &look, false).unwrap()[0];
        for doc in reopened(&doc) {
            let own = hatch(&doc, made);
            assert_eq!(own.pattern_type, HatchPatternType::UserDefined);
            assert_eq!(own.is_double, double);
            let items = drawn(&doc, made);
            let Shape::Pattern(pattern) = &items[0].shape else {
                panic!("no pattern");
            };
            let angles: Vec<f64> = pattern.lines.iter().map(PatternLine::angle).collect();
            assert_eq!(angles.len(), count);
            for (angle, wanted) in angles.iter().zip([0.5, 0.5 + PI / 2.0]) {
                assert!((angle - wanted).abs() < 1e-9);
            }
            assert!(
                pattern
                    .lines
                    .iter()
                    .all(|l| (l.across() - 0.25).abs() < 1e-9)
            );
        }
    }
}

#[test]
fn a_gradient_keeps_its_figure_and_colors() {
    let (mut doc, ids) = drawing(vec![circle(0.0, 0.0, 5.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0)], Islands::Normal);
    let colors = [
        Color::Index(5),
        Color::Rgb {
            r: 10,
            g: 20,
            b: 30,
        },
    ];
    for (figure, inverted, name, shift) in [
        (GradientFigure::Linear, false, "LINEAR", 0.0),
        (GradientFigure::Curved, true, "INVCURVED", 1.0),
    ] {
        let fill = HatchFill::gradient(name, colors, 0.3, shift == 0.0).unwrap();
        assert!(
            matches!(fill, HatchFill::Gradient { figure: f, inverted: i, .. }
            if f == figure && i == inverted)
        );
        let look = HatchLook::new(fill);
        let made = doc.add_hatches(&areas, &look, false).unwrap()[0];
        for doc in std::iter::once(doc.snapshot()).chain(reopened(&doc)) {
            let own = &hatch(&doc, made).gradient_color;
            assert_eq!(own.name, name);
            assert!((own.shift - shift).abs() < 1e-9, "0 when centered");
            let items = drawn(&doc, made);
            let Shape::Gradient(fill) = &items[0].shape else {
                panic!("no gradient");
            };
            assert_eq!(fill.colors, colors);
        }
    }
}

#[test]
fn only_the_gradients_there_are_can_be_asked_for() {
    let colors = [Color::Index(1), Color::Index(2)];
    assert!(HatchFill::gradient("invspherical", colors, 0.0, true).is_some());
    for name in ["", "INV", "INVLINEAR", "CONICAL"] {
        assert!(
            HatchFill::gradient(name, colors, 0.0, true).is_none(),
            "{name}"
        );
    }
}

#[test]
fn a_background_has_a_transparency_of_its_own() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0)], Islands::Normal);
    let look = |own| HatchLook {
        background: Some((Color::Index(30), own)),
        color: Some(Color::Index(1)),
        transparency: Some(20),
        ..HatchLook::new(pattern(0.0, 1.0))
    };
    let apart = doc.add_hatches(&areas, &look(Some(70)), false).unwrap()[0];
    let same = doc.add_hatches(&areas, &look(None), false).unwrap()[0];
    let own = |doc: &Document, id| {
        let items = drawn(doc, id);
        assert_eq!(items.len(), 2, "the background, and the lines over it");
        assert_eq!(items[0].color, Color::Index(30));
        assert_eq!(items[1].color, Color::Index(1));
        assert!(items[1].linetype.is_none());
        items[0].linetype.as_ref().map(|l| l.transparency.percent())
    };
    for doc in std::iter::once(doc.snapshot()).chain(reopened(&doc)) {
        assert_eq!(own(&doc, apart), Some(70));
        assert_eq!(own(&doc, same), None);
        let entity = doc.entity(apart).unwrap();
        let style = doc.entity_style(entity.id()).unwrap();
        assert!(format!("{style:?}").contains("20"), "{style:?}");
    }
    // MATCHPROP gives it, and takes it away.
    let settings = MatchSettings::ALL;
    assert!(doc.match_properties(apart, same, settings).unwrap());
    assert_eq!(own(&doc, same), Some(70));
    let plain = doc.add_hatches(&areas, &look(None), false).unwrap()[0];
    assert!(doc.match_properties(plain, same, settings).unwrap());
    assert_eq!(own(&doc, same), None);
}

#[test]
fn an_ellipse_stays_one() {
    let mut e = acadrust::entities::Ellipse::new();
    e.center = acadrust::types::Vector3::new(1.0, 2.0, 0.0);
    e.major_axis = acadrust::types::Vector3::new(3.0, 3.0, 0.0);
    e.minor_axis_ratio = 0.5;
    let (mut doc, ids) = drawing(vec![EntityType::Ellipse(e)]);
    let areas = at(&doc, &ids, &[(1.0, 2.0)], Islands::Normal);
    let look = HatchLook::new(HatchFill::Solid);
    let made = doc.add_hatches(&areas, &look, false).unwrap()[0];
    for doc in reopened(&doc) {
        let edges = &hatch(&doc, made).paths[0].edges;
        assert!(matches!(edges[..], [BoundaryEdge::EllipticArc(_)]));
        let items = drawn(&doc, made);
        // Along its long axis and across it, just inside and just outside.
        assert!(fills(&items[0], 3.9, 4.9) && !fills(&items[0], 4.1, 5.1));
        assert!(fills(&items[0], -0.4, 3.4) && !fills(&items[0], -0.6, 3.6));
    }
}

#[test]
fn what_cannot_be_made_changes_nothing() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0)], Islands::Normal);
    let solid = HatchLook::new(HatchFill::Solid);
    let bad = [
        HatchLook::new(pattern(0.0, 0.0)),
        HatchLook::new(pattern(f64::NAN, 1.0)),
        HatchLook::new(HatchFill::Lines {
            angle: 0.0,
            spacing: 0.0,
            double: false,
        }),
        HatchLook {
            layer: Some("NO ESTA".to_owned()),
            ..solid.clone()
        },
        HatchLook {
            transparency: Some(91),
            ..solid.clone()
        },
        HatchLook {
            color: Some(Color::None),
            ..solid.clone()
        },
        HatchLook {
            background: Some((Color::Index(1), Some(91))),
            ..solid.clone()
        },
    ];
    let before = doc.entities().len();
    for look in bad {
        assert!(doc.add_hatches(&areas, &look, false).is_err(), "{look:?}");
    }
    assert_eq!(doc.entities().len(), before);
    assert_eq!(doc.add_hatches(&[], &solid, false).unwrap(), []);
}

#[test]
fn a_hatch_says_how_it_is_made() {
    let (mut doc, ids) = nested();
    let areas = at(&doc, &ids, &[(8.0, 0.0)], Islands::Outer);
    let red = Color::Index(1);
    let blue = Color::Rgb { r: 0, g: 0, b: 255 };
    let gradient = HatchFill::gradient("INVCURVED", [red, blue], 0.5, false).unwrap();
    let lines = HatchFill::Lines {
        angle: 0.5,
        spacing: 3.0,
        double: true,
    };
    for fill in [HatchFill::Solid, pattern(0.5, 2.0), lines, gradient] {
        let look = HatchLook {
            islands: Islands::Outer,
            color: Some(blue),
            layer: Some("0".to_owned()),
            transparency: Some(40),
            ..HatchLook::new(fill)
        };
        let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
        assert_eq!(doc.hatch_look(id), Some(look));
    }
    let look = HatchLook {
        background: Some((red, Some(70))),
        origin: p(1.0, 0.5),
        color: Some(Color::ByLayer),
        layer: Some("0".to_owned()),
        ..HatchLook::new(pattern(0.0, 1.0))
    };
    let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
    assert_eq!(doc.hatch_look(id), Some(look));
    assert_eq!(doc.hatch_look(ids[0]), None, "a polyline");
}

#[test]
fn the_preview_is_what_would_be_made() {
    let (mut doc, ids) = nested();
    let areas = at(&doc, &ids, &[(8.0, 0.0), (0.0, 0.0)], Islands::Normal);
    let look = HatchLook {
        transparency: Some(60),
        background: Some((Color::Index(3), Some(20))),
        ..HatchLook::new(pattern(0.5, 1.0))
    };
    let before = doc.entities().len();
    let preview = doc.hatches_preview(&areas, &look).unwrap();
    assert_eq!(doc.entities().len(), before);
    let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
    let made = doc.drawing(id).unwrap();
    assert_eq!(preview.len(), made.len());
    let told = |item: &DrawItem| item.linetype.as_ref().unwrap().transparency.percent();
    for (seen, made) in preview.iter().zip(&made) {
        assert_eq!((&seen.shape, seen.color), (&made.shape, made.color));
        // The background's own, and the hatch's, which its entity has.
        let own = if matches!(seen.shape, Shape::Fill(_)) {
            20
        } else {
            60
        };
        assert_eq!(told(seen), own);
    }
}

#[test]
fn a_hatch_is_found_between_its_strokes_and_not_in_its_islands() {
    let (mut doc, ids) = nested();
    let areas = at(&doc, &ids, &[(8.0, 0.0)], Islands::Outer);
    let one = HatchLook::new(pattern(0.0, 50.0));
    let under = doc.add_hatches(&areas, &one, false).unwrap()[0];
    let over = doc
        .add_hatches(&areas, &HatchLook::new(HatchFill::Solid), false)
        .unwrap()[0];
    assert_eq!(doc.hatch_at(p(8.0, 0.3), &[ids[0], under]), Some(under));
    assert_eq!(doc.hatch_at(p(8.0, 0.3), &[under, over]), Some(over));
    assert_eq!(doc.hatch_at(p(0.0, 0.0), &[under, over]), None);
    assert_eq!(doc.hatch_at(p(8.0, 0.3), &ids), None);
}
