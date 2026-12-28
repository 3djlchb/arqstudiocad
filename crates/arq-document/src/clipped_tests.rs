//! Tests of the viewports clipped to an object (a submodule of `clipped`).

use arq_geometry::{Circle, Ellipse, Geometry2, Line, Point2, Transform2, Vector2};

use super::*;
use crate::entity::PlanGeometry;
use crate::viewports::{NewViewport, ViewportChange, ViewportEdge};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A drawing with a line in the model and the paper of its first layout in
/// front.
fn drawing() -> (Document, LayoutId) {
    let mut doc = Document::new();
    draw(&mut doc, Line::new(p(0.0, 0.0), p(20.0, 10.0)).unwrap());
    let layout = doc.layouts()[0].id;
    doc.bring_to_front(Space::Layout(layout)).unwrap();
    (doc, layout)
}

fn draw(doc: &mut Document, geometry: impl Into<Geometry2>) -> EntityId {
    let layer = doc.current_layer().id();
    doc.add_entity(PlanGeometry::new(geometry.into()), layer)
        .unwrap()
}

fn circle(doc: &mut Document) -> EntityId {
    draw(doc, Circle::new(p(100.0, 80.0), 50.0).unwrap())
}

fn triangle(doc: &mut Document, closed: bool) -> EntityId {
    let corners = [(0.0, 0.0), (90.0, 0.0), (0.0, 60.0)];
    doc.add_polyline(&corners.map(|(x, y)| (p(x, y), 0.0)), closed)
        .unwrap()
}

fn clipped_to(edge: EntityId) -> NewViewport {
    NewViewport {
        edge: ViewportEdge::Object(edge),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: true,
    }
}

fn frame(doc: &Document, id: EntityId) -> Bounds2 {
    frame_of(doc.window_of(id).unwrap()).unwrap()
}

#[test]
fn a_viewport_takes_the_box_of_its_edge_and_its_shape() {
    let (mut doc, layout) = drawing();
    let edge = circle(&mut doc);
    assert!(doc.can_be_edge(edge));
    let id = doc.add_viewport(&clipped_to(edge)).unwrap();
    let dir = tempfile::tempdir().unwrap();
    let check = |doc: &Document| {
        let all = doc.layout_viewports(layout).unwrap();
        let v = all.iter().find(|v| v.id == id).expect("the viewport");
        assert_eq!((v.center, v.width, v.height), ((100.0, 80.0), 100.0, 100.0));
        assert_eq!(v.boundary, Some(edge));
        let shape = doc.viewport_shape(id).unwrap();
        assert!(shape.contains(p(100.0, 80.0)) && !shape.contains(p(52.0, 32.0)));
        let kept = doc.window_of(id).unwrap();
        assert!(kept.status.non_rectangular_clipping);
        let reactors = &doc
            .cad()
            .get_entity(handle(edge))
            .unwrap()
            .common()
            .reactors;
        assert!(reactors.contains(&handle(id)), "its edge names it");
        // The model is in it, seen from above, as in any other.
        assert_eq!(v.view.center, (10.0, 5.0));
        assert_eq!(doc.links().len(), 1, "it follows its edge");
        assert_eq!(doc.links()[0].kind, LinkKind::Viewport);
    };
    doc.find_followers();
    check(&doc);
    for name in ["recortada.dwg", "recortada.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        check(&Document::open(&path).unwrap());
    }
}

#[test]
fn only_a_closed_object_of_the_sheet_is_an_edge() {
    let (mut doc, _) = drawing();
    let closed = [
        triangle(&mut doc, true),
        draw(
            &mut doc,
            Ellipse::from_axis(p(0.0, 0.0), p(30.0, 0.0), 15.0).unwrap(),
        ),
    ];
    let open = [
        triangle(&mut doc, false),
        draw(&mut doc, Line::new(p(0.0, 0.0), p(9.0, 9.0)).unwrap()),
        // One that closes, too small for a viewport.
        draw(&mut doc, Circle::new(p(0.0, 0.0), 1e-7).unwrap()),
    ];
    for id in closed {
        assert!(doc.can_be_edge(id), "{id}");
    }
    for id in open {
        assert!(!doc.can_be_edge(id), "{id}");
        assert!(doc.add_viewport(&clipped_to(id)).is_err());
    }
    // One of the model, one that is not there, and one already an edge.
    doc.bring_to_front(Space::Model).unwrap();
    let model = circle(&mut doc);
    assert!(!doc.can_be_edge(model), "no viewports in the model");
    let sheet = doc.layouts()[0].id;
    doc.bring_to_front(Space::Layout(sheet)).unwrap();
    assert!(!doc.can_be_edge(model));
    assert!(!doc.can_be_edge(999_999));
    doc.add_viewport(&clipped_to(closed[0])).unwrap();
    assert!(!doc.can_be_edge(closed[0]));
    // A region is one, and closes by itself.
    let made = doc.make_regions(&[closed[1]]).unwrap();
    assert!(made.regions.is_empty(), "an ellipse makes none here");
    let square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)];
    let square = doc
        .add_polyline(&square.map(|(x, y)| (p(x, y), 0.0)), true)
        .unwrap();
    let region = doc.make_regions(&[square]).unwrap().regions[0];
    assert!(doc.can_be_edge(region));
}

#[test]
fn a_viewport_and_its_edge_go_together() {
    let (mut doc, _) = drawing();
    let edge = circle(&mut doc);
    let other = triangle(&mut doc, true);
    let id = doc.add_viewport(&clipped_to(edge)).unwrap();
    assert_eq!(doc.clipped_pairs(), [(id, edge)]);
    assert_eq!(doc.with_edges(&[id]), [id, edge]);
    assert_eq!(doc.with_edges(&[other, edge, other]), [other, edge, id]);
    assert_eq!(doc.with_edges(&[other]), [other]);
    assert_eq!(doc.with_edges(&[edge, id]), [edge, id], "each once");
    // A copy is clipped to the copy of its edge; without it, to nothing.
    let copies = [id, edge].map(|each| (each, doc.copy_entity(each).unwrap()));
    let copy = copies[0].1;
    assert!(doc.viewport_shape(copy).is_none(), "nor to the first one");
    let kept = doc.window_of(copy).unwrap();
    assert!(!kept.status.non_rectangular_clipping);
    doc.associate_copies(&copies);
    assert_eq!(doc.clipped_pairs(), [(id, edge), (copy, copies[1].1)]);
    let reactors = |id| {
        let entity = doc.cad().get_entity(handle(id)).unwrap();
        entity.common().reactors.clone()
    };
    assert_eq!(reactors(copies[1].1), [handle(copy)]);
    // In the model nothing goes with anything.
    doc.bring_to_front(Space::Model).unwrap();
    assert_eq!(doc.with_edges(&[id, id]), [id]);
}

#[test]
fn it_is_not_given_another_frame_and_its_grip_is_its_middle() {
    let (mut doc, _) = drawing();
    let edge = circle(&mut doc);
    let id = doc.add_viewport(&clipped_to(edge)).unwrap();
    let framed = ViewportChange {
        frame: Some(Bounds2::new(p(0.0, 0.0), p(10.0, 10.0))),
        ..Default::default()
    };
    assert!(doc.change_viewport(id, &framed).is_err());
    assert_eq!(frame(&doc, id).max(), p(150.0, 130.0));
    let grips = doc.grips(&[id]);
    assert!(grips.iter().all(|g| g.vertex_index.is_none()));
    assert!(grips.iter().any(|g| g.kind.name() == "VP"));
    let turned = Transform2::rotation(p(0.0, 0.0), 0.5).unwrap();
    assert!(doc.transform_entity(id, turned).is_err());
    // STRETCH is of its edge.
    let by = Vector2::new(5.0, 0.0).unwrap();
    doc.stretch_entity(id, &[], by).unwrap();
    assert_eq!(frame(&doc, id).max(), p(150.0, 130.0));
}
