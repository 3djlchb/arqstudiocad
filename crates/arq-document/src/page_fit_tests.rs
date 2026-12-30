//! Tests of a sheet's viewports put on another paper (a submodule of
//! `page_fit`).

use arq_geometry::{Circle, Geometry2, Line};

use super::*;
use crate::entity::PlanGeometry;
use crate::sheets::PageSetup;
use crate::viewports::{NewViewport, ViewportEdge};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn draw(doc: &mut Document, geometry: impl Into<Geometry2>) -> EntityId {
    let layer = doc.current_layer().id();
    doc.add_entity(PlanGeometry::new(geometry.into()), layer)
        .unwrap()
}

fn view(edge: ViewportEdge) -> NewViewport {
    NewViewport {
        edge,
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: true,
    }
}

const A2: PageSetup = PageSetup {
    size: (594.0, 420.0),
    margins: [10.0, 10.0, 10.0, 10.0],
};
const A4: PageSetup = PageSetup {
    size: (297.0, 210.0),
    margins: [5.0, 5.0, 5.0, 5.0],
};

#[test]
fn viewports_go_to_a_smaller_paper_at_their_scale() {
    let mut doc = Document::new();
    draw(&mut doc, Line::new(p(0.0, 0.0), p(20.0, 10.0)).unwrap());
    let id = doc.add_layout("A", Some(A2)).unwrap();
    doc.bring_to_front(Space::Layout(id)).unwrap();
    let frame = Bounds2::new(p(287.0, 200.0), p(574.0, 400.0));
    let plain = doc.add_viewport(&view(ViewportEdge::Frame(frame))).unwrap();
    let edge = draw(&mut doc, Circle::new(p(287.0, 200.0), 40.0).unwrap());
    let round = doc.add_viewport(&view(ViewportEdge::Object(edge))).unwrap();
    assert_eq!(doc.viewports_cut(id).unwrap(), [] as [EntityId; 0]);
    let before = doc.layout(id).unwrap().page.printable().unwrap();
    assert_eq!((before.width(), before.height()), (574.0, 400.0));
    let was = doc.layout_viewports(id).unwrap();

    doc.set_page(id, A4).unwrap();
    assert_eq!(doc.viewports_cut(id).unwrap(), [plain, round]);
    doc.fit_viewports(id, before, None).unwrap();
    assert_eq!(doc.viewports_cut(id).unwrap(), [] as [EntityId; 0]);
    let now = doc.layout_viewports(id).unwrap();
    let find = |all: &[crate::LayoutViewport], id| all.iter().find(|v| v.id == id).unwrap().clone();
    let (a, b) = (find(&was, plain), find(&now, plain));
    // A half of what was printed, the upper right quarter: 287 by 200.
    let room = doc.layout(id).unwrap().page.printable().unwrap();
    let near = |a: f64, b: f64| assert!((a - b).abs() < 1e-9, "{a} {b}");
    near(b.center.0 + b.width / 2.0, room.max().x());
    near(b.center.1 + b.height / 2.0, room.max().y());
    near(b.width, room.width() / 2.0);
    near(b.height, room.height() / 2.0);
    near(b.factor().unwrap(), a.factor().unwrap());
    near(b.view.center.0, a.view.center.0);
    near(b.view.center.1, a.view.center.1);
    // The round one goes to the middle, as large, with its edge.
    let round = find(&now, round);
    assert_eq!((round.width, round.height), (80.0, 80.0));
    near(round.center.0, room.center().x());
    near(round.center.1, room.center().y());
    let shape = doc.viewport_shape(round.id).unwrap().bounds();
    near(shape.center().x(), room.center().x());
}

#[test]
fn they_may_fill_a_part_of_the_paper() {
    let mut doc = Document::new();
    let id = doc.add_layout("A", Some(A4)).unwrap();
    doc.bring_to_front(Space::Layout(id)).unwrap();
    let before = doc.layout(id).unwrap().page.printable().unwrap();
    doc.add_viewport(&view(ViewportEdge::Frame(before)))
        .unwrap();
    let room = Bounds2::new(p(25.0, 57.0), p(272.0, 185.0));
    doc.fit_viewports(id, before, Some(room)).unwrap();
    let now = &doc.layout_viewports(id).unwrap()[0];
    let near = |a: f64, b: f64| assert!((a - b).abs() < 1e-9, "{a} {b}");
    near(now.width, room.width());
    near(now.height, room.height());
    near(now.center.0, room.center().x());
    near(now.center.1, room.center().y());
}

#[test]
fn what_cannot_be_fitted_is_refused_or_left() {
    let mut doc = Document::new();
    let none = Bounds2::new(p(1.0, 1.0), p(1.0, 5.0));
    let id = doc.add_layout("A", Some(A4)).unwrap();
    assert!(doc.fit_viewports(id, none, None).is_err());
    assert!(doc.viewports_cut(99_999).is_err());
    assert!(doc.fit_viewports(99_999, none, None).is_err());
    let blank = doc.add_layout("B", None).unwrap();
    assert_eq!(doc.layout(blank).unwrap().page.printable(), None);
    assert!(doc.viewports_cut(blank).unwrap().is_empty());
}
