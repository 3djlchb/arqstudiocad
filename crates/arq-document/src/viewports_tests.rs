//! Tests of making and changing a layout's viewports (a submodule of
//! `viewports`).

use arq_geometry::{Geometry2, Line};

use super::*;
use crate::entity::PlanGeometry;
use crate::layouts::{LayoutId, LayoutViewport};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn frame(x0: f64, y0: f64, x1: f64, y1: f64) -> Bounds2 {
    Bounds2::new(p(x0, y0), p(x1, y1))
}

/// A drawing in metres, 20 by 10 of them drawn from (100, 50), its second
/// sheet in front: 420 by 297 millimetres.
fn drawing() -> (Document, LayoutId) {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    let line = Line::new(p(100.0, 50.0), p(120.0, 60.0)).unwrap();
    doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap();
    let cad = doc.cad_mut();
    cad.header.insertion_units = 6;
    let id = cad.add_layout("A-01").unwrap();
    if let Some(ObjectType::Layout(layout)) = cad.objects.get_mut(&id) {
        (layout.paper_width, layout.paper_height) = (420.0, 297.0);
        layout.plot_paper_units = 1;
    }
    let id = id.value();
    doc.bring_to_front(Space::Layout(id)).unwrap();
    (doc, id)
}

fn new(frame: Bounds2) -> NewViewport {
    NewViewport {
        edge: ViewportEdge::Frame(frame),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    }
}

fn of(doc: &Document, layout: LayoutId, id: EntityId) -> LayoutViewport {
    let mut all = doc.layout_viewports(layout).unwrap().into_iter();
    all.find(|v| v.id == id).expect("the viewport")
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

/// Where the paper shows a point of the model seen from above.
fn on_paper(v: &LayoutViewport, x: f64, y: f64) -> (f64, f64) {
    let factor = v.factor().unwrap();
    (
        v.center.0 + (x - v.view.center.0) * factor,
        v.center.1 + (y - v.view.center.1) * factor,
    )
}

fn change(doc: &mut Document, id: EntityId, change: ViewportChange) {
    doc.change_viewport(id, &change).unwrap();
}

#[test]
fn a_viewport_is_made_to_show_the_whole_model_as_a_new_one_does() {
    // The paper in millimetres, and in inches.
    for (units, high) in [(1, 220.0), (0, 8.0)] {
        let (mut doc, sheet) = drawing();
        if let Some(ObjectType::Layout(layout)) = doc.cad_mut().objects.get_mut(&Handle::new(sheet))
        {
            layout.plot_paper_units = units;
        }
        let id = doc
            .add_viewport(&new(frame(0.0, 0.0, 1.5 * high, high)))
            .unwrap();
        let made = doc.window_of(id).unwrap().clone();
        let away = ViewportChange {
            view: Some(KeptView {
                direction: [1.0, 0.0, 0.0],
                target: [3.0, 0.0, 0.0],
                twist: 0.5,
                center: (900.0, 900.0),
                height: 7.0,
            }),
            ..Default::default()
        };
        change(&mut doc, id, away);
        assert_ne!(*doc.window_of(id).unwrap(), made);
        let whole = ViewportChange {
            whole: true,
            ..Default::default()
        };
        change(&mut doc, id, whole);
        assert_eq!(*doc.window_of(id).unwrap(), made, "{units}");
    }
}

#[test]
fn a_viewport_shows_the_whole_model_at_a_usual_scale() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(20.0, 20.0, 400.0, 220.0)))
        .unwrap();
    let dir = tempfile::tempdir().unwrap();
    let check = |doc: &Document| {
        let v = of(doc, layout, id);
        assert_eq!(
            (v.center, v.width, v.height),
            ((210.0, 120.0), 380.0, 200.0)
        );
        // 20 by 10 m in 380 by 200 mm: 1:50 is 400 mm wide, 1:75 fits.
        assert!(near(v.reduction.unwrap(), 75.0));
        assert_eq!(v.view.center, (110.0, 55.0));
        assert!(v.on && !v.locked);
    };
    check(&doc);
    for name in ["una.dwg", "una.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        check(&back);
        assert!(doc.validate_roundtrip(&back).is_empty());
    }
}

#[test]
fn a_viewport_without_units_is_filled_by_the_model() {
    let (mut doc, layout) = drawing();
    doc.cad_mut().header.insertion_units = 0;
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 400.0, 100.0)))
        .unwrap();
    let v = of(&doc, layout, id);
    assert_eq!(v.reduction, None);
    assert!(near(v.factor().unwrap(), 9.5), "{:?}", v.factor());
}

#[test]
fn an_empty_model_shows_its_limits() {
    let mut doc = Document::new();
    let layout = doc.layouts()[0].id;
    doc.cad_mut().header.model_space_limits_max.x = 1000.0;
    doc.cad_mut().header.model_space_limits_max.y = 400.0;
    doc.bring_to_front(Space::Layout(layout)).unwrap();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let v = of(&doc, layout, id);
    assert_eq!(v.view.center, (500.0, 200.0));
    assert!(v.view.height >= 400.0);
}

#[test]
fn a_viewport_is_made_on_paper_alone_with_a_size() {
    let (mut doc, layout) = drawing();
    for bad in [frame(0.0, 0.0, 0.0, 10.0), frame(0.0, 0.0, 10.0, 0.0)] {
        assert!(doc.add_viewport(&new(bad)).is_err());
    }
    let id = doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).unwrap();
    doc.enter_viewport(Some(id)).unwrap();
    assert!(doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).is_err());
    doc.bring_to_front(Space::Model).unwrap();
    assert!(doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).is_err());
    assert_eq!(doc.layout_viewports(layout).unwrap().len(), 1);
}

#[test]
fn each_viewport_has_its_number_and_its_place_in_the_layout() {
    let (mut doc, layout) = drawing();
    let a = doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).unwrap();
    let b = doc
        .add_viewport(&new(frame(60.0, 0.0, 90.0, 50.0)))
        .unwrap();
    let c = doc.copy_entity(a).unwrap();
    let up = Transform2::translation(Vector2::new(0.0, 100.0).unwrap());
    doc.transform_entity(c, up).unwrap();
    let numbers = |doc: &Document| {
        let one = |id| match doc.cad().get_entity(Handle::new(id)) {
            Some(EntityType::Viewport(v)) => v.id,
            _ => 0,
        };
        [a, b, c].map(one)
    };
    let listed = |doc: &Document| match doc.cad().objects.get(&Handle::new(layout)) {
        Some(ObjectType::Layout(l)) => l.viewports.iter().map(|h| h.value()).collect::<Vec<_>>(),
        _ => Vec::new(),
    };
    assert_eq!(numbers(&doc), [2, 3, 4]);
    assert_eq!(listed(&doc)[1..], [a, b, c]);
    doc.delete_entity(b).unwrap();
    assert_eq!(listed(&doc)[1..], [a, c]);
    let d = doc
        .add_viewport(&new(frame(60.0, 0.0, 90.0, 50.0)))
        .unwrap();
    assert_eq!(listed(&doc)[1..], [a, c, d]);
    assert_eq!(of(&doc, layout, c).center, (25.0, 125.0));
}

#[test]
fn a_sheet_without_its_own_viewport_is_given_one() {
    let (mut doc, layout) = drawing();
    let own = doc.space_block(Space::Layout(layout)).unwrap();
    let own = doc.sheets_own(own).unwrap().common.handle;
    doc.cad_mut().remove_entity(own);
    if let Some(ObjectType::Layout(l)) = doc.cad_mut().objects.get_mut(&Handle::new(layout)) {
        l.viewports.clear();
        l.viewport = Handle::NULL;
    }
    let id = doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).unwrap();
    assert_eq!(of(&doc, layout, id).width, 50.0);
    let own = doc.space_block(Space::Layout(layout)).unwrap();
    let own = doc.sheets_own(own).unwrap();
    assert_eq!((own.id, own.width, own.height), (1, 420.0, 297.0));
    let handle = own.common.handle;
    let Some(ObjectType::Layout(l)) = doc.cad().objects.get(&Handle::new(layout)) else {
        panic!("no layout")
    };
    assert_eq!(l.viewport, handle);
    assert_eq!(l.viewports, [handle, Handle::new(id)]);
}

#[test]
fn layers_frozen_in_new_viewports_are_frozen_in_it() {
    let (mut doc, layout) = drawing();
    let layer = doc.create_layer("Muebles").unwrap();
    for l in doc.cad_mut().layers.iter_mut() {
        l.flags.frozen_in_new_viewport = l.name == "Muebles";
    }
    let id = doc.add_viewport(&new(frame(0.0, 0.0, 50.0, 50.0))).unwrap();
    assert_eq!(of(&doc, layout, id).frozen_layers, [layer]);
}

#[test]
fn a_scale_keeps_the_middle_and_a_frame_keeps_the_scale() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(20.0, 20.0, 220.0, 120.0)))
        .unwrap();
    let scaled = ViewportChange {
        reduction: Some(50.0),
        locked: Some(true),
        ..Default::default()
    };
    change(&mut doc, id, scaled);
    let before = of(&doc, layout, id);
    assert!(near(before.reduction.unwrap(), 50.0));
    assert!(near(before.view.height, 5.0));
    assert_eq!(before.view.center, (110.0, 55.0));
    assert!(before.locked);
    let larger = ViewportChange {
        frame: Some(frame(20.0, 20.0, 300.0, 150.0)),
        ..Default::default()
    };
    change(&mut doc, id, larger);
    let after = of(&doc, layout, id);
    assert!(near(after.reduction.unwrap(), 50.0));
    assert_eq!((after.width, after.height), (280.0, 130.0));
    let (a, b) = (
        on_paper(&before, 108.0, 54.0),
        on_paper(&after, 108.0, 54.0),
    );
    assert!(near(a.0, b.0) && near(a.1, b.1), "{a:?} {b:?}");
}

#[test]
fn a_viewport_changes_its_view_its_style_and_goes_off() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let view = KeptView {
        direction: [1.0, -1.0, 1.0],
        target: [0.0; 3],
        twist: 0.0,
        center: (3.0, 4.0),
        height: 25.0,
    };
    let seen = ViewportChange {
        view: Some(view),
        visual_style: Some("shaded".to_owned()),
        on: Some(false),
        ..Default::default()
    };
    change(&mut doc, id, seen);
    let v = of(&doc, layout, id);
    assert_eq!((v.view, v.visual_style, v.on), (view, "shaded", false));
    let on = ViewportChange {
        on: Some(true),
        ..Default::default()
    };
    change(&mut doc, id, on.clone());
    assert!(of(&doc, layout, id).on);
    // One a DXF file says to be off (group code 68), whatever its flags say.
    if let Some(EntityType::Viewport(v)) = doc.cad_mut().get_entity_mut(Handle::new(id)) {
        v.dxf_status = Some(0);
    }
    assert!(!of(&doc, layout, id).on);
    change(&mut doc, id, on);
    assert!(of(&doc, layout, id).on);
}

#[test]
fn seen_from_elsewhere_its_middle_stays() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let before = of(&doc, layout, id);
    let from = |direction| ViewportChange {
        direction: Some(direction),
        ..Default::default()
    };
    change(&mut doc, id, from([1.0, -1.0, 1.0]));
    let v = of(&doc, layout, id);
    // The middle of the model drawn, from (100, 50) to (120, 60).
    assert_eq!(v.view.direction, [1.0, -1.0, 1.0]);
    let middle = |v: &LayoutViewport| {
        let (right, up) = plane_of(v.view.direction, v.view.twist);
        [0, 1, 2].map(|i| v.view.target[i] + v.view.center.0 * right[i] + v.view.center.1 * up[i])
    };
    let at = middle(&v);
    assert!(
        near(at[0], 110.0) && near(at[1], 55.0) && near(at[2], 0.0),
        "{at:?}"
    );
    assert_eq!(v.factor(), before.factor(), "at its scale");
    // From an isometric view to another, and back to the plan.
    change(&mut doc, id, from([-1.0, -1.0, 1.0]));
    change(&mut doc, id, from([0.0, 0.0, 1.0]));
    let back = of(&doc, layout, id);
    let at = middle(&back);
    assert!(near(at[0], 110.0) && near(at[1], 55.0), "{at:?}");
    assert!(doc.change_viewport(id, &from([0.0; 3])).is_err());
    assert_eq!(of(&doc, layout, id), back);
}

#[test]
fn a_view_turned_is_seen_from_elsewhere_about_the_same_middle() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    // Turned a quarter: across is what was down.
    let turned = KeptView {
        direction: [0.0, 0.0, 1.0],
        target: [10.0, 20.0, 0.0],
        twist: std::f64::consts::FRAC_PI_2,
        center: (3.0, 1.0),
        height: 25.0,
    };
    let seen = ViewportChange {
        view: Some(turned),
        direction: Some([0.0, 0.0, 1.0]),
        ..Default::default()
    };
    change(&mut doc, id, seen);
    let v = of(&doc, layout, id).view;
    assert!(near(v.target[0], 11.0) && near(v.target[1], 17.0), "{v:?}");
    assert_eq!((v.twist, v.center), (0.0, (0.0, 0.0)));
}

#[test]
fn what_cannot_be_is_refused_and_changes_nothing() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let before = of(&doc, layout, id);
    let bad = [
        ViewportChange {
            factor: Some(0.0),
            ..Default::default()
        },
        ViewportChange {
            reduction: Some(f64::NAN),
            ..Default::default()
        },
        ViewportChange {
            reduction: Some(-50.0),
            ..Default::default()
        },
        ViewportChange {
            frame: Some(frame(0.0, 0.0, 0.0, 5.0)),
            ..Default::default()
        },
        ViewportChange {
            locked: Some(true),
            visual_style: Some("painted".to_owned()),
            ..Default::default()
        },
    ];
    for change in bad {
        assert!(doc.change_viewport(id, &change).is_err(), "{change:?}");
    }
    assert_eq!(of(&doc, layout, id), before);
    doc.cad_mut().header.insertion_units = 0;
    let scaled = ViewportChange {
        reduction: Some(50.0),
        ..Default::default()
    };
    assert!(doc.change_viewport(id, &scaled).is_err());
    let own = doc.space_block(Space::Layout(layout)).unwrap();
    let own = doc.sheets_own(own).unwrap().common.handle.value();
    assert!(
        doc.change_viewport(own, &ViewportChange::default())
            .is_err()
    );
}

#[test]
fn a_viewport_is_moved_scaled_and_mirrored_but_not_turned() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let start = of(&doc, layout, id);
    let by = Transform2::translation(Vector2::new(30.0, -10.0).unwrap());
    doc.transform_entity(id, by).unwrap();
    let moved = of(&doc, layout, id);
    assert_eq!(moved.center, (130.0, 40.0));
    assert_eq!((moved.view, moved.reduction), (start.view, start.reduction));

    let twice = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    doc.transform_entity(id, twice).unwrap();
    let scaled = of(&doc, layout, id);
    assert_eq!((scaled.center, scaled.width), ((260.0, 80.0), 400.0));
    // The same is seen, larger.
    assert_eq!(scaled.view, start.view);
    let locked = ViewportChange {
        locked: Some(true),
        ..Default::default()
    };
    change(&mut doc, id, locked);
    doc.transform_entity(id, twice).unwrap();
    let kept = of(&doc, layout, id);
    assert_eq!(kept.width, 800.0);
    assert!(near(kept.factor().unwrap(), scaled.factor().unwrap()));

    let mirrored = Transform2::mirror(Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap());
    doc.transform_entity(id, mirrored).unwrap();
    assert_eq!(of(&doc, layout, id).center, (-kept.center.0, kept.center.1));
    for turn in [0.3, std::f64::consts::FRAC_PI_2, std::f64::consts::PI] {
        let turn = Transform2::rotation(p(0.0, 0.0), turn).unwrap();
        assert!(doc.transform_entity(id, turn).is_err());
    }
}

#[test]
fn stretching_moves_the_sides_taken() {
    let (mut doc, layout) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let start = of(&doc, layout, id);
    let by = Vector2::new(20.0, 10.0).unwrap();
    let mut stretch = |area: Bounds2, expected: ((f64, f64), f64, f64)| {
        doc.stretch_entity(id, &[area], by).unwrap();
        let v = of(&doc, layout, id);
        assert_eq!((v.center, v.width, v.height), expected);
        assert!(near(v.factor().unwrap(), start.factor().unwrap()));
    };
    // The right side: only along the sheet's X.
    stretch(
        frame(190.0, -5.0, 210.0, 105.0),
        ((110.0, 50.0), 220.0, 100.0),
    );
    // The upper right corner.
    stretch(
        frame(210.0, 95.0, 230.0, 105.0),
        ((120.0, 55.0), 240.0, 110.0),
    );
    // None of it.
    stretch(
        frame(300.0, 300.0, 310.0, 310.0),
        ((120.0, 55.0), 240.0, 110.0),
    );
    // All of it moves, with what it shows.
    stretch(
        frame(-5.0, -5.0, 300.0, 300.0),
        ((140.0, 65.0), 240.0, 110.0),
    );
    let before = of(&doc, layout, id).view;
    let all = frame(-5.0, -5.0, 300.0, 300.0);
    doc.stretch_entity(id, &[all], by).unwrap();
    assert_eq!(of(&doc, layout, id).view, before);
}

#[test]
fn its_grips_are_its_corners_and_its_middle() {
    let (mut doc, _) = drawing();
    let id = doc
        .add_viewport(&new(frame(0.0, 0.0, 200.0, 100.0)))
        .unwrap();
    let grips = doc.grips(&[id]);
    let named: Vec<_> = grips
        .iter()
        .map(|g| (g.kind.name(), g.vertex_index))
        .collect();
    let corner = |i| ("VP", Some(i));
    assert_eq!(
        named,
        [
            corner(0),
            corner(1),
            corner(2),
            corner(3),
            ("CEN", None),
            ("VP", None)
        ]
    );
    assert_eq!(grips[1].point, p(200.0, 0.0));
    assert_eq!(grips[4].point, p(100.0, 50.0));
    let dragged = |index, to| doc.viewport_with_corner(id, index, to);
    assert_eq!(
        dragged(2, p(250.0, 80.0)).unwrap(),
        frame(0.0, 0.0, 250.0, 80.0)
    );
    assert_eq!(
        dragged(1, p(150.0, -20.0)).unwrap(),
        frame(0.0, -20.0, 150.0, 100.0)
    );
    assert!(dragged(0, p(200.0, 0.0)).is_err());
    assert!(dragged(4, p(20.0, 10.0)).is_err());
}

#[test]
fn several_share_a_rectangle_with_a_gap() {
    let (doc, _) = drawing();
    let whole = frame(0.0, 0.0, 306.0, 206.0);
    let tiles = |name| {
        let arrangement = ViewportLayout::from_name(name).unwrap();
        doc.viewport_frames(whole, arrangement).unwrap()
    };
    assert_eq!(tiles("single"), [whole]);
    let two = tiles("two-vertical");
    assert_eq!(
        two,
        [
            frame(0.0, 0.0, 150.0, 206.0),
            frame(156.0, 0.0, 306.0, 206.0)
        ]
    );
    assert_eq!(tiles("four-equal").len(), 4);
}
