//! Tests of the annotations a viewport leaves out (a submodule of
//! `missing_scales`).

use acadrust::entities::Leader;
use acadrust::objects::{LeaderContext, ObjectContextKind};

use super::*;
use crate::KeptView;
use crate::annotation::tests::{annotate, drawing, p, put, v};
use crate::object_scales::tests::dimension;
use crate::viewports::{NewViewport, ViewportChange, ViewportEdge};

/// A sheet in front of a drawing in millimetres with the scales 1:10, 1:50
/// and 1:100, and a viewport of it, 200 × 100, at 1:100: it shows the model
/// from (0, 0) to (20000, 10000).
fn sheet() -> (Document, EntityId) {
    let (mut doc, _) = drawing(4, 1.0);
    let id = through(&mut doc, None);
    (doc, id)
}

fn through(doc: &mut Document, edge: Option<EntityId>) -> EntityId {
    let layout = doc.layouts()[0].id;
    doc.bring_to_front(Space::Layout(layout)).unwrap();
    let frame = Bounds2::new(p(0.0, 0.0), p(200.0, 100.0));
    let made = NewViewport {
        edge: edge.map_or(ViewportEdge::Frame(frame), ViewportEdge::Object),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    };
    let id = doc.add_viewport(&made).unwrap();
    look(doc, id, |_| ());
    id
}

/// Has `id` see the model at 1:100 as said, `change` altering it.
fn look(doc: &mut Document, id: EntityId, change: impl Fn(&mut KeptView)) {
    let mut view = KeptView {
        direction: [0.0, 0.0, 1.0],
        target: [0.0; 3],
        twist: 0.0,
        center: (10_000.0, 5000.0),
        height: 10_000.0,
    };
    change(&mut view);
    let change = ViewportChange {
        view: Some(view),
        reduction: Some(100.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &change).unwrap();
}

fn at_scale(doc: &mut Document, id: EntityId, reduction: f64) {
    let change = ViewportChange {
        reduction: Some(reduction),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &change).unwrap();
}

/// A text, 2.5 high on the paper, that has the scale 1:`scale` alone.
fn text(doc: &mut Document, scale: f64, x: f64, y: f64) -> EntityId {
    note(doc, 2.5, &[(scale, (x, y))])
}

/// One so high on the paper, where it is at each of its scales.
fn note(doc: &mut Document, height: f64, places: &[(f64, (f64, f64))]) -> EntityId {
    in_model(doc, |doc| doc.sample_note("NOTE", height, places))
}

/// What is made in the model with the sheet in front all the same.
fn in_model(doc: &mut Document, make: impl Fn(&mut Document) -> EntityId) -> EntityId {
    let front = doc.space_in_front();
    doc.bring_to_front(Space::Model).unwrap();
    let id = make(doc);
    doc.bring_to_front(front).unwrap();
    id
}

fn lacking(doc: &Document, id: EntityId) -> Vec<EntityId> {
    let seen = doc.scales_through(id).unwrap();
    assert!(seen.unable.is_empty());
    seen.lacking
}

fn everywhere(doc: &Document, id: EntityId) -> Vec<EntityId> {
    doc.annotations_without(Some(id)).unwrap().1
}

#[test]
fn those_seen_through_it_that_lack_its_scale_are_said() {
    let (mut doc, id) = sheet();
    let inside = text(&mut doc, 50.0, 5000.0, 5000.0);
    let far = text(&mut doc, 50.0, 50_000.0, 5000.0);
    let (here, there) = ((3000.0, 3000.0), (90_000.0, 0.0));
    let has = note(&mut doc, 2.5, &[(50.0, there), (100.0, here)]);
    let gone = note(&mut doc, 2.5, &[(50.0, here), (100.0, there)]);
    let other = note(&mut doc, 2.5, &[(50.0, there), (100.0, here)]);
    let plain = in_model(&mut doc, |doc| {
        let text = acadrust::entities::Text::with_value("X", v(1000.0, 1000.0));
        put(doc, EntityType::Text(text))
    });
    let seen = doc.scales_through(id).unwrap();
    assert_eq!(seen.scale.name, "1:100");
    assert_eq!(seen.scale.reduction, 100.0);
    assert!(seen.listed);
    // `has` and `other` are there at 1:100, and `gone` is not.
    assert_eq!((seen.with, &seen.lacking), (2, &vec![inside]));
    assert!(seen.unable.is_empty());
    // At 1:50 it shows half as much about its middle, and the others lack
    // nothing.
    at_scale(&mut doc, id, 50.0);
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.with, seen.lacking.len()), (1, 0));
    // At 1:10 nothing is there; all of them lack it wherever they are.
    at_scale(&mut doc, id, 10.0);
    assert!(lacking(&doc, id).is_empty());
    assert_eq!(everywhere(&doc, id), [inside, far, has, gone, other]);
    at_scale(&mut doc, id, 100.0);
    assert_eq!(everywhere(&doc, id), [inside, far]);
    assert!(!doc.annotations_without(None).unwrap().1.contains(&plain));
    assert!(doc.scales_through(inside).is_err());
}

/// The text begins outside it and is long enough to come in only at the
/// larger of both scales.
#[test]
fn what_is_seen_is_what_would_be_with_the_scale() {
    let (mut doc, id) = sheet();
    let small = text(&mut doc, 10.0, -300.0, 5000.0);
    let there = doc.places_given(id, &[small]).unwrap();
    let Shape::Text(at) = there[0][0] else {
        panic!("a box");
    };
    assert!(at.max().x() > 100.0, "{at:?}");
    assert_eq!(lacking(&doc, id), [small]);
    let (mut doc, id) = sheet();
    let large = text(&mut doc, 100.0, 9000.0 - 300.0, 5000.0);
    // Now from 9000 to 11,000.
    at_scale(&mut doc, id, 10.0);
    let there = doc.places_given(id, &[large]).unwrap();
    let Shape::Text(at) = there[0][0] else {
        panic!("a box");
    };
    assert!(at.max().x() < 8900.0, "{at:?}");
    assert!(lacking(&doc, id).is_empty());
}

/// It would come from the scale of its own nearest to it.
#[test]
fn what_lacks_it_is_as_at_its_nearest_scale() {
    let (mut doc, id) = sheet();
    let (here, there) = ((3000.0, 3000.0), (90_000.0, 0.0));
    let near = note(&mut doc, 2.5, &[(10.0, there), (50.0, here)]);
    note(&mut doc, 2.5, &[(10.0, here), (50.0, there)]);
    assert_eq!(lacking(&doc, id), [near]);
}

/// Where a block is placed is out of it, and what it draws is within.
#[test]
fn a_block_is_seen_by_what_it_draws() {
    let (mut doc, id) = sheet();
    let scales = doc.kept_scales().into_iter().map(|s| s.handle);
    let scales: Vec<_> = scales.collect();
    let place = |id: usize, x: f64| {
        let kind = ObjectContextKind::BlkRef {
            rotation: 0.0,
            insertion: v(x, 5000.0),
            scale_factor: v(1.0, 1.0),
        };
        vec![(scales[id], kind)]
    };
    let made = [-3000.0, -5000.0].map(|x| {
        in_model(&mut doc, |doc| {
            let (a, b) = (v(x + 2000.0, 5000.0), v(x + 2100.0, 5000.0));
            let line = put(doc, EntityType::Line(acadrust::Line::from_points(a, b)));
            let name = format!("FAR {x}");
            let block = doc.create_block(&name, p(x, 5000.0), &[line]).unwrap();
            annotate(doc, block, place(1, x));
            block
        })
    });
    // At 1:100 as large again: from 1000, and from -1000.
    assert_eq!(lacking(&doc, id), made[..1]);
}

/// Only so many can be read.
#[test]
fn many_are_pointed_at_by_their_boxes_alone() {
    let (mut doc, id) = sheet();
    let ids: Vec<_> = (0..=READ)
        .map(|n| text(&mut doc, 50.0, n as f64, 0.0))
        .collect();
    let drawn = |ids: &[EntityId]| {
        let places = doc.places_given(id, ids).unwrap();
        places.iter().map(Vec::len).max().unwrap()
    };
    assert!(drawn(&ids[..READ]) > 1);
    assert_eq!(drawn(&ids), 1);
}

#[test]
fn what_its_layer_hides_there_is_not_said() {
    let (mut doc, id) = sheet();
    let note = text(&mut doc, 50.0, 5000.0, 5000.0);
    let layer = doc.create_layer("Notes").unwrap();
    doc.set_entity_layer(note, layer).unwrap();
    assert_eq!(lacking(&doc, id), [note]);
    doc.set_layer_visible(layer, false).unwrap();
    assert!(lacking(&doc, id).is_empty());
    assert!(everywhere(&doc, id).is_empty());
    doc.set_layer_visible(layer, true).unwrap();
    doc.set_layer_frozen(layer, true).unwrap();
    assert!(lacking(&doc, id).is_empty());
    assert!(everywhere(&doc, id).is_empty());
    doc.set_layer_frozen(layer, false).unwrap();
    doc.freeze_layers_in(&[id], &[layer], Some(true)).unwrap();
    assert!(lacking(&doc, id).is_empty());
    assert_eq!(everywhere(&doc, id), [note]);
    doc.freeze_layers_in(&[id], &[layer], Some(false)).unwrap();
    assert_eq!(lacking(&doc, id), [note]);
    let e = doc.cad_mut().get_entity_mut(crate::translate::handle(note));
    e.unwrap().common_mut().invisible = true;
    assert!(lacking(&doc, id).is_empty());
}

#[test]
fn one_that_shows_nothing_leaves_nothing_out() {
    let (mut doc, id) = sheet();
    let note = text(&mut doc, 50.0, 5000.0, 5000.0);
    let off = ViewportChange {
        on: Some(false),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &off).unwrap();
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.with, seen.lacking.len()), (0, 0));
    let on = ViewportChange {
        on: Some(true),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &on).unwrap();
    assert_eq!(lacking(&doc, id), [note]);
    let mut kept = doc.window_of(id).unwrap().clone();
    kept.status.perspective = true;
    doc.put_viewport(id, kept);
    assert!(lacking(&doc, id).is_empty());
}

/// Its annotations stay at the last scale chosen (D3).
#[test]
fn a_zoom_changes_what_is_seen_and_not_the_scale() {
    let (mut doc, id) = sheet();
    let inside = text(&mut doc, 50.0, 5000.0, 5000.0);
    let far = text(&mut doc, 50.0, 50_000.0, 5000.0);
    let zoomed = ViewportChange {
        factor: Some(1.0 / 970.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &zoomed).unwrap();
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.scale.name.as_str(), seen.listed), ("1:100", true));
    assert_eq!(seen.lacking, [inside, far]);
    // One nobody gave a scale to shows them at the one of its zoom.
    let (mut doc, _) = drawing(4, 1.0);
    let layout = doc.layouts()[0].id;
    doc.bring_to_front(Space::Layout(layout)).unwrap();
    let made = NewViewport {
        edge: ViewportEdge::Frame(Bounds2::new(p(0.0, 0.0), p(200.0, 100.0))),
        view: Some(KeptView {
            direction: [0.0, 0.0, 1.0],
            target: [0.0; 3],
            twist: 0.0,
            center: (0.0, 0.0),
            height: 9700.0,
        }),
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    };
    let id = doc.add_viewport(&made).unwrap();
    text(&mut doc, 100.0, 0.0, 0.0);
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.scale.name.as_str(), seen.listed), ("1:97", false));
    assert_eq!(seen.lacking.len(), 1);
}

#[test]
fn a_view_turned_or_from_a_side_shows_what_it_shows() {
    let (mut doc, id) = sheet();
    // Turned, it shows what is 10,000 across and 20,000 up.
    let tall = text(&mut doc, 50.0, 10_000.0, 14_000.0);
    let wide = text(&mut doc, 50.0, 18_000.0, 5000.0);
    assert_eq!(lacking(&doc, id), [wide]);
    look(&mut doc, id, |view| {
        // The middle is kept as the view has it turned.
        view.twist = std::f64::consts::FRAC_PI_2;
        view.center = (-5000.0, 10_000.0);
    });
    assert_eq!(lacking(&doc, id), [tall]);
    // From the front, by how high they lie; from a target that is not the
    // origin.
    let lift = |doc: &mut Document, id: EntityId, z: f64| {
        let e = doc.cad_mut().get_entity_mut(crate::translate::handle(id));
        if let Some(EntityType::Text(text)) = e {
            text.insertion_point.z = z;
        }
    };
    lift(&mut doc, wide, 30_000.0);
    look(&mut doc, id, |view| {
        view.direction = [0.0, -1.0, 0.0];
        view.target = [10_000.0, 0.0, 30_000.0];
        view.center = (0.0, 0.0);
    });
    assert_eq!(lacking(&doc, id), [wide]);
    look(&mut doc, id, |view| {
        view.direction = [0.0, -1.0, 0.0];
        view.center = (10_000.0, 0.0);
    });
    assert_eq!(lacking(&doc, id), [tall]);
}

#[test]
fn one_clipped_to_an_object_shows_what_is_within_it() {
    let (mut doc, _) = drawing(4, 1.0);
    let layout = doc.layouts()[0].id;
    doc.bring_to_front(Space::Layout(layout)).unwrap();
    // A triangle whose corner missing is the one above, to the right.
    let corners = [(0.0, 0.0), (200.0, 0.0), (0.0, 100.0)];
    let edge = doc
        .add_polyline(&corners.map(|(x, y)| (p(x, y), 0.0)), true)
        .unwrap();
    let id = through(&mut doc, Some(edge));
    let inside = text(&mut doc, 50.0, 2000.0, 2000.0);
    text(&mut doc, 50.0, 17_000.0, 8000.0);
    assert_eq!(lacking(&doc, id), [inside]);
    // It begins outside, in the corner missing, and none of its own corners
    // comes within: only a corner of the triangle is in it, or its side
    // crosses it.
    let across = text(&mut doc, 50.0, 9900.0, 4900.0);
    assert_eq!(lacking(&doc, id), [inside, across]);
    let around = note(&mut doc, 500.0, &[(50.0, (19_000.0, -40_000.0))]);
    assert_eq!(lacking(&doc, id), [inside, across, around]);
    // One that goes through it from side to side, no corner of either within
    // the other.
    let through = in_model(&mut doc, |doc| {
        doc.sample_note(&"N".repeat(400), 2.5, &[(50.0, (-5000.0, 4000.0))])
    });
    assert_eq!(lacking(&doc, id), [inside, across, around, through]);
}

/// A text so large that all the viewport is within its box.
#[test]
fn what_covers_all_of_it_is_seen() {
    let (mut doc, id) = sheet();
    let huge = note(&mut doc, 1000.0, &[(50.0, (-1000.0, -1000.0))]);
    assert_eq!(lacking(&doc, id), [huge]);
}

#[test]
fn dimensions_can_be_given_it_and_leaders_not_yet() {
    let (mut doc, id) = sheet();
    let scales = doc.kept_scales().into_iter().map(|s| s.handle);
    let scales: Vec<_> = scales.collect();
    let scales = [scales[0], scales[1], scales[2]];
    let line = in_model(&mut doc, |doc| dimension(doc, &scales));
    let leader = in_model(&mut doc, |doc| {
        let leader = Leader::from_vertices(vec![v(0.0, 0.0), v(10.0, 0.0)]);
        put(doc, EntityType::Leader(leader))
    });
    let place = ObjectContextKind::Leader(LeaderContext {
        points: vec![v(0.0, 0.0), v(10.0, 0.0)],
        x_direction: v(1.0, 0.0),
        annotation_enabled: false,
        insertion_offset: v(0.0, 0.0),
        endpoint_projection: v(0.0, 0.0),
    });
    annotate(&mut doc, leader, vec![(scales[1], place)]);
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.with, &seen.lacking), (0, &vec![line]));
    assert_eq!(seen.unable, [leader]);
    // Its text there is as large again; the drawing stays as it is.
    let places = doc.places_given(id, &[line, leader]).unwrap();
    let height = |shapes: &[Shape]| {
        let mut boxes = shapes.iter().filter_map(|shape| match shape {
            Shape::Text(b) => Some(b.height()),
            _ => None,
        });
        boxes.next().expect("a text")
    };
    let now = height(&doc.outline_at(line, 50.0, true));
    assert!((height(&places[0]) / now - 2.0).abs() < 0.01);
    assert!(
        places[0]
            .iter()
            .any(|shape| matches!(shape, Shape::Line(_)))
    );
    assert!(places[1].is_empty());
    assert_eq!(doc.scales_through(id).unwrap(), seen);
    // Given it, it is seen, and nothing else is lacking.
    doc.change_object_scales(&seen.lacking, &[seen.scale.reduction], &[])
        .unwrap();
    let seen = doc.scales_through(id).unwrap();
    assert_eq!((seen.with, seen.lacking.len()), (1, 0));
    let drawn = doc.outline_at(line, 100.0, true);
    assert_eq!(drawn.len(), places[0].len());
}

/// In metres, where the paper is measured in millimetres.
#[test]
fn the_scale_is_the_one_to_give_them() {
    let (mut doc, _) = drawing(6, 1000.0);
    let text = text(&mut doc, 50.0, 5.0, 5.0);
    let id = through(&mut doc, None);
    look(&mut doc, id, |view| view.center = (5.0, 5.0));
    let seen = doc.scales_through(id).unwrap();
    assert_eq!(
        (seen.scale.name.as_str(), &seen.lacking),
        ("1:100", &vec![text])
    );
    let (reduction, lacking) = doc.annotations_without(Some(id)).unwrap();
    assert_eq!((reduction, &lacking), (seen.scale.reduction, &vec![text]));
    doc.change_object_scales(&[text], &[reduction], &[])
        .unwrap();
    assert!(doc.annotations_without(Some(id)).unwrap().1.is_empty());
    assert_eq!(doc.scales_through(id).unwrap().with, 1);
    // Those of the model go by its current scale.
    doc.set_current_annotation_scale("1:10").unwrap();
    let (reduction, lacking) = doc.annotations_without(None).unwrap();
    assert_eq!((reduction, &lacking), (10.0, &vec![text]));
    doc.change_object_scales(&lacking, &[reduction], &[])
        .unwrap();
    assert!(doc.annotations_without(None).unwrap().1.is_empty());
    assert!(doc.annotations_without(Some(text)).is_err());
}
