//! Tests of the scene seen from a view (a submodule of `scene`): entities
//! projected onto the view's plane, and kept so after changes.

use arq_core::CadDocument;
use arq_geometry::{Point2, Vector2};

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// The ends of every segment, in order.
fn segments(scene: &Scene) -> Vec<((f64, f64), (f64, f64))> {
    scene
        .entries()
        .iter()
        .flat_map(|e| &e.items)
        .filter_map(|i| match i.shape {
            Shape::Line(l) => Some(((l.start().x(), l.start().y()), (l.end().x(), l.end().y()))),
            _ => None,
        })
        .collect()
}

#[test]
fn from_the_front_a_line_in_plan_lies_on_the_ground() {
    let mut cad = CadDocument::new();
    cad.add_line(p(1.0, 2.0), p(5.0, 2.0)).unwrap();
    let plan = Scene::build(cad.document());
    assert_eq!(
        (plan.view(), segments(&plan)),
        (View::Top, vec![((1.0, 2.0), (5.0, 2.0))])
    );
    // Across is X and up is Z: Y runs away from the viewer.
    let front = Scene::build_in(cad.document(), View::Front);
    assert_eq!(segments(&front), [((1.0, 0.0), (5.0, 0.0))]);
    // From the right, across is Y: the line is seen end on, a point.
    let right = Scene::build_in(cad.document(), View::Right);
    let shapes: Vec<_> = right.entries()[0]
        .items
        .iter()
        .map(|i| i.shape.clone())
        .collect();
    assert_eq!(shapes, [Shape::Point(p(2.0, 0.0))]);
}

#[test]
fn a_scene_keeps_its_view_through_changes() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_line(p(1.0, 2.0), p(5.0, 2.0)).unwrap();
    let mut front = Scene::build_in(cad.document(), View::Front);
    // Moved away from the viewer: nothing changes on screen.
    let changes = cad
        .move_entities(&[id], Vector2::new(0.0, 3.0).unwrap())
        .unwrap();
    assert!(front.update(cad.document(), &changes));
    assert_eq!(segments(&front), [((1.0, 0.0), (5.0, 0.0))]);
    let changes = cad
        .move_entities(&[id], Vector2::new(2.0, 0.0).unwrap())
        .unwrap();
    front.update(cad.document(), &changes);
    assert_eq!(segments(&front), [((3.0, 0.0), (7.0, 0.0))]);
    let (second, changes) = cad.add_line(p(0.0, 0.0), p(0.0, 1.0)).unwrap();
    front.update(cad.document(), &changes);
    assert_eq!(front.items(second).map(<[DrawItem]>::len), Some(1));
    // A layer change builds it again, still from the front.
    let layer = cad.document().layers()[0].id();
    let changes = cad.set_layer_visible(layer, false).unwrap();
    front.update(cad.document(), &changes);
    assert_eq!((front.view(), front.shape_count()), (View::Front, 0));
}

#[test]
fn a_text_box_picks_but_is_not_drawn() {
    // A text's box seen from the front: the box around it, as in plan.
    let corner = |x: f64, z: f64| arq_geometry::Point3::new(x, 0.0, z).unwrap();
    let item = SpaceItem {
        path: SpacePath::Points(vec![
            corner(0.0, 0.0),
            corner(4.0, 0.0),
            corner(4.0, 1.0),
            corner(0.0, 0.0),
        ]),
        color: arq_core::Color::Index(7),
        text_box: true,
    };
    let shapes: Vec<_> = projected(&[item], &View::Front.projection())
        .into_iter()
        .map(|i| i.shape)
        .collect();
    let around = Bounds2::new(p(0.0, 0.0), p(4.0, 1.0));
    assert_eq!(shapes, [Shape::Text(around)]);
}

#[test]
fn layer_linetype_is_resolved_for_bylayer_entities_in_model_space() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![2.0, -2.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    let (id, _) = cad.add_line(p(0.0, 0.0), p(8.0, 0.0)).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();

    let mut scene = Scene::build(cad.document());
    assert!(
        scene
            .entries()
            .iter()
            .find(|entry| entry.id == id)
            .unwrap()
            .style
            .pattern
            .is_empty()
    );
    let changes = cad.set_layer_linetype(layer, "DASHED").unwrap();
    assert!(scene.update(cad.document(), &changes));
    let entry = scene.entries().iter().find(|entry| entry.id == id).unwrap();
    assert_eq!(*entry.style.pattern, [2.0, -2.0]);
    assert_eq!(entry.style.scale, 1.0);

    let top = Scene::build_in(cad.document(), View::SwIso);
    assert_eq!(
        top.entries()
            .iter()
            .find(|entry| entry.id == id)
            .unwrap()
            .style
            .pattern[..],
        [2.0, -2.0]
    );
}

#[test]
fn resolved_complex_glyphs_follow_the_effective_layer_linetype() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "GAS".to_owned(),
        description: "Gas".to_owned(),
        pattern: vec![2.0, -2.0],
        complex: vec![arq_core::LinetypeComplexDefinition {
            segment_index: 0,
            content: arq_core::LinetypeComplexContent::Shape {
                name: "MARK".to_owned(),
                shape_file: "symbols.shx".to_owned(),
            },
            scale: 1.0,
            rotation: 0.0,
            rotation_mode: arq_core::LinetypeRotationMode::Relative,
            offset: [0.0, 0.0],
        }],
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Gas layer").unwrap();
    cad.set_layer_linetype(layer, "GAS").unwrap();
    let (id, _) = cad.add_line(p(0.0, 0.0), p(8.0, 0.0)).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();
    let mut scene = Scene::build(cad.document());

    let glyph = crate::ComplexGlyph {
        linetype: "GAS".to_owned(),
        segment_index: 0,
        scale: 1.0,
        rotation: 0.0,
        rotation_mode: crate::GlyphRotationMode::Relative,
        offset: [0.0, 0.0],
        paths: vec![vec![(0.0, 0.0), (1.0, 0.0)]],
    };
    assert!(scene.set_complex_glyphs(vec![glyph.clone()]));
    assert_eq!(
        scene.entries()[0].style.complex_glyphs,
        [std::sync::Arc::new(glyph)]
    );

    let changes = cad.set_layer_linetype(layer, "CONTINUOUS").unwrap();
    scene.update(cad.document(), &changes);
    assert!(scene.entries()[0].style.complex_glyphs.is_empty());
}

#[test]
fn picking_and_windows_work_in_a_view() {
    let mut cad = CadDocument::new();
    let (ground, _) = cad.add_line(p(1.0, 2.0), p(5.0, 2.0)).unwrap();
    let (other, _) = cad.add_line(p(10.0, 0.0), p(12.0, 0.0)).unwrap();
    // From the front both lie on the ground line, at x 1 to 5 and 10 to 12.
    let front = Scene::build_in(cad.document(), View::Front);
    assert_eq!(front.pick(p(3.0, 0.1), 0.2), Some(ground));
    assert_eq!(front.pick(p(3.0, 0.5), 0.2), None);
    assert_eq!(front.pick(p(3.0, 0.0), f64::NAN), None);
    assert_eq!(
        front.pick(p(300.0, 0.0), f64::INFINITY),
        None,
        "not anything"
    );
    let around = |a: (f64, f64), b: (f64, f64)| Bounds2::new(p(a.0, a.1), p(b.0, b.1));
    assert_eq!(
        front.select_window(around((0.0, -1.0), (6.0, 1.0)), false),
        [ground]
    );
    assert_eq!(
        front.select_window(around((4.0, -1.0), (11.0, 1.0)), false),
        Vec::<u64>::new()
    );
    assert_eq!(
        front.select_window(around((4.0, -1.0), (11.0, 1.0)), true),
        [ground, other]
    );
}

#[test]
fn the_drawings_ltscale_multiplies_every_pattern() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![2.0, -2.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    let (id, _) = cad.add_line(p(0.0, 0.0), p(8.0, 0.0)).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();
    let scale_of = |scene: &Scene| {
        scene
            .entries()
            .iter()
            .find(|entry| entry.id == id)
            .unwrap()
            .style
            .scale
    };
    let mut scene = Scene::build(cad.document());
    assert_eq!(scale_of(&scene), 1.0);
    // LTSCALE 3: every pattern three times as long, the view told.
    let changes = cad.set_global_linetype_scale(3.0).unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert_eq!(scale_of(&scene), 3.0);
    // Not a scale: refused, nothing changed.
    for wrong in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        assert!(cad.set_global_linetype_scale(wrong).is_err());
    }
    assert_eq!(cad.document().global_linetype_scale(), 3.0);
    // One undo step back.
    let changes = cad.undo().unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert_eq!(scale_of(&scene), 1.0);
}

#[test]
fn entities_drawn_alike_share_one_style() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![2.0, -2.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    let (a, _) = cad.add_line(p(0.0, 0.0), p(8.0, 0.0)).unwrap();
    let (plain, _) = cad.add_line(p(0.0, 1.0), p(8.0, 1.0)).unwrap();
    let (b, _) = cad.add_line(p(0.0, 2.0), p(8.0, 2.0)).unwrap();
    cad.set_entity_layer(&[a, b], layer).unwrap();
    let scene = Scene::build(cad.document());
    let style = |id| {
        let entry = scene.entries().iter().find(|e| e.id == id).unwrap();
        std::sync::Arc::clone(&entry.style)
    };
    assert!(
        std::sync::Arc::ptr_eq(&style(a), &style(b)),
        "one style, not two"
    );
    assert!(!std::sync::Arc::ptr_eq(&style(a), &style(plain)));
    assert_eq!(*style(a).pattern, [2.0, -2.0]);
    assert!(style(plain).pattern.is_empty());
}

#[test]
fn an_entry_is_drawn_with_its_lineweight_resolved() {
    use arq_core::Lineweight;
    let mut cad = CadDocument::new();
    let (layer, _) = cad.create_layer("Half").unwrap();
    cad.set_layer_lineweight(layer, "0.50 mm").unwrap();
    let (by_layer, _) = cad.add_line(p(0.0, 0.0), p(8.0, 0.0)).unwrap();
    let (on_zero, _) = cad.add_line(p(0.0, 1.0), p(8.0, 1.0)).unwrap();
    cad.set_entity_layer(&[by_layer], layer).unwrap();
    let scene = Scene::build(cad.document());
    let weight = |id| {
        scene
            .entries()
            .iter()
            .find(|e| e.id == id)
            .unwrap()
            .style
            .lineweight
    };
    assert_eq!(weight(by_layer), Lineweight::Hundredths(50), "its layer's");
    assert_eq!(weight(on_zero), Lineweight::Default, "layer 0's, Default");
    // A layer's lineweight changed: the scene follows.
    let mut scene = scene;
    let changes = cad.set_layer_lineweight(layer, "1.00 mm").unwrap();
    assert!(scene.update(cad.document(), &changes));
    let entry = scene.entries().iter().find(|e| e.id == by_layer).unwrap();
    assert_eq!(entry.style.lineweight, Lineweight::Hundredths(100));
    // Its own takes its place, and the scene follows (ADR 0060 D2).
    let changes = cad.set_entity_lineweight(&[by_layer], "0.25 mm").unwrap();
    assert!(scene.update(cad.document(), &changes));
    let entry = scene.entries().iter().find(|e| e.id == by_layer).unwrap();
    assert_eq!(entry.style.lineweight, Lineweight::Hundredths(25));
}

#[test]
fn picking_passes_over_far_entities_and_picks_what_measuring_every_one_picks() {
    // Lines, circles, arcs, a polyline with a bulge, a text and a wide
    // polyline's band, crowded and overlapping, seen from the plan and two
    // views: picking by boxes first must pick what measuring every shape
    // picks, wherever the cursor is and however wide the aperture.
    let mut cad = CadDocument::new();
    for i in 0..6 {
        let f = f64::from(i);
        cad.add_line(p(f * 3.0, 0.0), p(f * 3.0 + 7.0, 5.0 - f))
            .unwrap();
        cad.add_circle(p(f * 4.0, 6.0), 1.0 + f * 0.5).unwrap();
        cad.add_arc(p(f * 4.0 - 2.0, -4.0), 2.0, 0.3 * f, 0.3 * f + 2.5)
            .unwrap();
    }
    cad.add_polyline(
        &[
            (p(-5.0, -5.0), 0.0),
            (p(5.0, -8.0), 0.7),
            (p(12.0, -2.0), 0.0),
        ],
        false,
    )
    .unwrap();
    cad.add_text("Pick", p(2.0, 10.0), 1.5, 0.4).unwrap();
    let style = arq_core::PolylineStyle {
        width: 1.2,
        ..Default::default()
    };
    cad.add_polyline_with(&[(p(0.0, 14.0), 0.0), (p(9.0, 16.0), 0.0)], false, style)
        .unwrap();
    for view in [View::Top, View::SwIso, View::Front] {
        let scene = Scene::build_in(cad.document(), view);
        let bounds = scene.bounds().unwrap();
        let (min, max) = (bounds.min(), bounds.max());
        let mut picked = 0;
        for i in 0..=60 {
            for j in 0..=60 {
                let x = min.x() - 3.0 + (max.x() - min.x() + 6.0) * f64::from(i) / 60.0;
                let y = min.y() - 3.0 + (max.y() - min.y() + 6.0) * f64::from(j) / 60.0;
                for aperture in [0.0, 0.05, 0.4, 2.5] {
                    let at = p(x, y);
                    let every = arq_core::pick_among(scene.drawings(), at, aperture);
                    assert_eq!(
                        scene.pick(at, aperture),
                        every,
                        "{view:?} at ({x}, {y}), {aperture}"
                    );
                    picked += usize::from(every.is_some());
                }
            }
        }
        assert!(
            picked > 1000,
            "{view:?}: only {picked} picks, the case tests little"
        );
    }
}

/// Every shape of `scene`, by entity, in order.
fn shapes(scene: &Scene) -> Vec<(EntityId, Vec<Shape>)> {
    scene
        .entries()
        .iter()
        .map(|e| (e.id, e.items.iter().map(|i| i.shape.clone()).collect()))
        .collect()
}

#[test]
fn a_turned_scene_draws_what_one_built_there_draws() {
    let mut cad = CadDocument::new();
    cad.add_line(p(1.0, 2.0), p(5.0, 2.0)).unwrap();
    cad.add_circle(p(3.0, 3.0), 2.0).unwrap();
    cad.add_arc(p(-3.0, 1.0), 1.5, 0.2, 2.0).unwrap();
    let doc = cad.document();
    let plan = Scene::build(doc);
    assert!(!plan.keeps_space(), "the plan needs no polylines in space");
    let sw = plan.turned(doc, View::SwIso);
    assert!(sw.keeps_space());
    let free = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [free, View::Front, View::NeIso] {
        let turned = sw.turned(doc, view);
        assert_eq!(turned.view(), view);
        assert_eq!(
            shapes(&turned),
            shapes(&Scene::build_in(doc, view)),
            "{view:?}"
        );
        assert_eq!(turned.bounds(), Scene::build_in(doc, view).bounds());
        assert!(turned.revision() != sw.revision(), "drawn anew");
    }
    // Back to the plan, and turned again: from what it kept.
    let back = sw.turned(doc, View::Top);
    assert_eq!(shapes(&back), shapes(&plan));
    assert!(back.keeps_space(), "kept for the next turn");
}

#[test]
fn what_a_scene_keeps_in_space_follows_the_entities() {
    let mut cad = CadDocument::new();
    let (line, _) = cad.add_line(p(1.0, 2.0), p(5.0, 2.0)).unwrap();
    let (gone, _) = cad.add_circle(p(3.0, 3.0), 2.0).unwrap();
    let mut scene = Scene::build_in(cad.document(), View::Front).turned(cad.document(), View::Top);
    let changes = cad
        .move_entities(&[line], Vector2::new(2.0, 0.0).unwrap())
        .unwrap();
    scene.update(cad.document(), &changes);
    let changes = cad.delete_entities(&[gone]).unwrap();
    scene.update(cad.document(), &changes);
    let kept = |scene: &Scene| scene.space.as_ref().map_or(0, |space| space.len());
    assert_eq!(kept(&scene), 1, "the deleted one no longer kept");
    let (added, changes) = cad.add_line(p(0.0, 0.0), p(0.0, 1.0)).unwrap();
    scene.update(cad.document(), &changes);
    // Turned without the document's help: moved, deleted and added alike.
    let front = scene.turned(&arq_core::Document::new(), View::Front);
    assert_eq!(segments(&front), [((3.0, 0.0), (7.0, 0.0))]);
    assert!(front.items(gone).is_none());
    assert_eq!(
        front.items(added).map(<[DrawItem]>::len),
        Some(1),
        "end on: a point"
    );
}

#[test]
fn a_circle_in_space_projects_to_one_exact_ellipse() {
    // A circle about (1, 2, 3) in plan, seen from the southwest above: one
    // ellipse through every point of it, not segments; seen from the front,
    // edge on, a line across.
    let point = |x: f64, y: f64, z: f64| arq_geometry::Point3::new(x, y, z).unwrap();
    let vector = |x: f64, y: f64, z: f64| arq_geometry::Vector3::new(x, y, z).unwrap();
    let conic = arq_core::SpaceConic {
        center: point(1.0, 2.0, 3.0),
        u: vector(2.0, 0.0, 0.0),
        v: vector(0.0, 2.0, 0.0),
        start: 0.5,
        sweep: 2.0,
    };
    let item = SpaceItem {
        path: SpacePath::Conic(Box::new(conic)),
        color: arq_core::Color::Index(7),
        text_box: false,
    };
    let shapes: Vec<_> = projected(std::slice::from_ref(&item), &View::SwIso.projection())
        .into_iter()
        .map(|i| i.shape)
        .collect();
    let [Shape::Ellipse(e)] = shapes[..] else {
        panic!("{shapes:?}");
    };
    let flat = |q| {
        let (x, y) = View::SwIso.project(q);
        p(x, y)
    };
    for k in 0..=10 {
        let on = flat(conic.point_at(conic.start + conic.sweep * k as f64 / 10.0));
        assert!(e.distance_to(on) < 1e-9, "{on:?}");
    }
    let (first, last) = e.ends().unwrap();
    assert!(first.distance_to(flat(conic.point_at(0.5))) < 1e-9);
    assert!(last.distance_to(flat(conic.point_at(2.5))) < 1e-9);
    let edge_on = projected(&[item], &View::Front.projection());
    assert!(!edge_on.is_empty());
    assert!(edge_on.iter().all(|i| matches!(i.shape, Shape::Line(_))));
}

#[test]
fn a_polyline_in_space_is_its_segments_on_the_plane() {
    // A repeated point gives no segment; a polyline seen end on, a point.
    let at = |x: f64, y: f64, z: f64| arq_geometry::Point3::new(x, y, z).unwrap();
    let item = |points| SpaceItem {
        path: SpacePath::Points(points),
        color: arq_core::Color::Index(7),
        text_box: false,
    };
    let shapes = |items: &[SpaceItem]| -> Vec<Shape> {
        projected(items, &View::Front.projection())
            .into_iter()
            .map(|i| i.shape)
            .collect()
    };
    let line = |a, b| Shape::Line(Line::new(a, b).unwrap());
    assert_eq!(
        shapes(&[item(vec![
            at(0.0, 0.0, 0.0),
            at(2.0, 5.0, 0.0),
            at(2.0, 9.0, 0.0),
            at(2.0, 0.0, 3.0),
        ])]),
        [
            line(p(0.0, 0.0), p(2.0, 0.0)),
            line(p(2.0, 0.0), p(2.0, 3.0))
        ],
        "the repeated point is skipped, the next segment drawn"
    );
    assert_eq!(
        shapes(&[item(vec![at(1.0, 0.0, 2.0), at(1.0, 8.0, 2.0)])]),
        [Shape::Point(p(1.0, 2.0))],
        "seen end on"
    );
    assert_eq!(shapes(&[item(vec![])]), []);
}

#[test]
fn an_entry_stays_eighty_bytes() {
    // The renderers walk every entry each frame; seen close, that walk is
    // the frame. Its flags sit where an optional box's tag would.
    assert!(
        std::mem::size_of::<Entry>() <= 80,
        "{}",
        std::mem::size_of::<Entry>()
    );
}

#[test]
fn a_polyline_in_space_is_one_run_for_its_linetype() {
    // Seen from the front, a polyline of 3 then 4 projects to two lines,
    // its linetype fitted to both as one curve; a line, to one of its own.
    let at = |x: f64, z: f64| arq_geometry::Point3::new(x, 0.0, z).unwrap();
    let item = |points| SpaceItem {
        path: SpacePath::Points(points),
        color: arq_core::Color::Index(7),
        text_box: false,
    };
    let items = [
        item(vec![at(0.0, 0.0), at(3.0, 0.0), at(3.0, 4.0)]),
        item(vec![at(5.0, 0.0), at(9.0, 0.0)]),
    ];
    let runs: Vec<_> = projected(&items, &View::Front.projection())
        .into_iter()
        .map(|i| i.run.as_deref().map(|r| (r.from, r.length)))
        .collect();
    assert_eq!(runs, [Some((0.0, 7.0)), Some((3.0, 7.0)), None]);
}
