//! Tests of the viewports clipped to an object, and of the layers of each
//! viewport, as they are edited (a submodule of `history`).

use arq_document::{EntityId, LayoutId, LayoutViewport, NewViewport, Space, ViewportEdge};
use arq_geometry::{Bounds2, Circle, Line, Point2, Vector2};

use super::CadDocument;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn new(edge: Option<EntityId>, locked: bool) -> NewViewport {
    NewViewport {
        edge: edge.map_or(
            ViewportEdge::Frame(Bounds2::new(p(200.0, 0.0), p(300.0, 100.0))),
            ViewportEdge::Object,
        ),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked,
    }
}

/// A sheet in front with a viewport clipped to a triangle, 100 by 100 from
/// the origin.
struct Sheet {
    cad: CadDocument,
    layout: LayoutId,
    viewport: EntityId,
    edge: EntityId,
}

impl Sheet {
    fn new(locked: bool) -> Self {
        let mut cad = CadDocument::new();
        cad.add_line(p(0.0, 0.0), p(20.0, 10.0)).unwrap();
        let layout = cad.document().layouts()[0].id;
        cad.bring_to_front(Space::Layout(layout)).unwrap();
        let corners = [(0.0, 0.0), (100.0, 0.0), (0.0, 100.0)];
        let corners = corners.map(|(x, y)| (p(x, y), 0.0));
        let (edge, _) = cad.add_polyline(&corners, true).unwrap();
        let (made, _) = cad.add_viewports(&[new(Some(edge), locked)]).unwrap();
        Self {
            cad,
            layout,
            viewport: made[0],
            edge,
        }
    }

    fn all(&self) -> Vec<LayoutViewport> {
        self.cad.document().layout_viewports(self.layout).unwrap()
    }

    fn of(&self, id: EntityId) -> LayoutViewport {
        self.all().into_iter().find(|v| v.id == id).unwrap()
    }

    fn seen(&self) -> LayoutViewport {
        self.of(self.viewport)
    }

    fn has(&self, id: EntityId) -> bool {
        self.cad.document().entity(id).is_some()
    }
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

/// Where the paper shows the model's origin.
fn origin(v: &LayoutViewport) -> (f64, f64) {
    let factor = v.factor().unwrap();
    (
        v.center.0 - v.view.center.0 * factor,
        v.center.1 - v.view.center.1 * factor,
    )
}

#[test]
fn moving_either_moves_both_with_what_is_shown() {
    for of_the_edge in [false, true] {
        let mut sheet = Sheet::new(true);
        let before = sheet.seen();
        let id = if of_the_edge {
            sheet.edge
        } else {
            sheet.viewport
        };
        let changes = sheet
            .cad
            .move_entities(&[id], Vector2::new(30.0, -10.0).unwrap())
            .unwrap();
        assert_eq!(changes.modified().len(), 2);
        let after = sheet.seen();
        assert_eq!(after.center, (80.0, 40.0));
        assert_eq!(after.view, before.view);
        assert_eq!(after.boundary, Some(sheet.edge));
        sheet.cad.undo().unwrap();
        assert_eq!(sheet.seen(), before);
        sheet.cad.redo().unwrap();
        assert_eq!(sheet.seen(), after);
        // So do its grips, which move annotations where they are seen.
        sheet.cad.undo().unwrap();
        let by = Vector2::new(30.0, -10.0).unwrap();
        sheet.cad.move_where_seen(&[id], by).unwrap();
        assert_eq!(sheet.seen(), after);
    }
}

#[test]
fn scaling_and_mirroring_take_both() {
    let mut sheet = Sheet::new(false);
    let before = sheet.seen();
    sheet
        .cad
        .scale_entities(&[sheet.edge], p(0.0, 0.0), 2.0)
        .unwrap();
    let after = sheet.seen();
    assert_eq!((after.center, after.width), ((100.0, 100.0), 200.0));
    assert_eq!(after.view, before.view, "the same, larger");
    let axis = Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap();
    sheet.cad.mirror_entities(&[sheet.viewport], axis).unwrap();
    assert_eq!(sheet.seen().center, (-100.0, 100.0));
    // Turned, neither: the viewport cannot be.
    let bounds = |s: &Sheet| s.cad.document().entity(s.edge).unwrap().bounds();
    let there = bounds(&sheet);
    assert!(
        sheet
            .cad
            .rotate_entities(&[sheet.edge], p(0.0, 0.0), 0.3)
            .is_err()
    );
    assert_eq!(bounds(&sheet), there);
}

#[test]
fn erasing_either_erases_both() {
    for of_the_edge in [false, true] {
        let mut sheet = Sheet::new(true);
        let id = if of_the_edge {
            sheet.edge
        } else {
            sheet.viewport
        };
        sheet.cad.delete_entities(&[id]).unwrap();
        assert!(!sheet.has(sheet.edge) && !sheet.has(sheet.viewport));
        sheet.cad.undo().unwrap();
        assert_eq!(sheet.seen().boundary, Some(sheet.edge));
        assert_eq!(sheet.cad.document().links().len(), 1);
    }
}

#[test]
fn a_copy_has_an_edge_of_its_own() {
    let mut sheet = Sheet::new(true);
    let by = Vector2::new(150.0, 0.0).unwrap();
    let (copies, _) = sheet.cad.copy_entities(&[sheet.viewport], by).unwrap();
    let [copy, edge] = copies[..] else {
        panic!("both are copied")
    };
    assert_eq!(sheet.of(copy).boundary, Some(edge));
    assert_eq!(sheet.of(copy).center, (200.0, 50.0));
    assert_eq!(sheet.seen().boundary, Some(sheet.edge));
    // It follows its own.
    sheet
        .cad
        .set_polyline_vertex(edge, 1, p(350.0, 0.0))
        .unwrap();
    assert_eq!(sheet.of(copy).width, 200.0);
    assert_eq!(sheet.seen().width, 100.0);
    // An array does as many.
    let (copies, _) = sheet
        .cad
        .rectangular_array(&[sheet.edge], 2, 1, 200.0, 0.0, 0.0)
        .unwrap();
    assert_eq!(copies.len(), 2);
    let last = sheet.all().pop().unwrap();
    assert!(copies.contains(&last.id) && copies.contains(&last.boundary.unwrap()));
}

#[test]
fn the_frame_follows_the_edge_and_the_model_stays() {
    let mut sheet = Sheet::new(true);
    let before = sheet.seen();
    sheet
        .cad
        .set_polyline_vertex(sheet.edge, 1, p(160.0, 0.0))
        .unwrap();
    let after = sheet.seen();
    assert_eq!((after.center, after.width), ((80.0, 50.0), 160.0));
    assert!(near(after.factor().unwrap(), before.factor().unwrap()));
    let (was, is) = (origin(&before), origin(&after));
    assert!(near(was.0, is.0) && near(was.1, is.1), "{was:?} {is:?}");
    // The two in one step.
    sheet.cad.undo().unwrap();
    assert_eq!(sheet.seen(), before);
    assert_eq!(sheet.cad.document().links().len(), 1);
}

#[test]
fn stretching_a_side_of_the_viewport_stretches_its_edge() {
    let mut sheet = Sheet::new(true);
    let right = Bounds2::new(p(90.0, -5.0), p(110.0, 5.0));
    let by = Vector2::new(20.0, 0.0).unwrap();
    let crossing = [(sheet.viewport, right)];
    let shapes = sheet
        .cad
        .stretch_preview(&[sheet.viewport], by, &crossing, &[])
        .unwrap();
    assert_eq!(shapes.len(), 3, "its edge, as it will be");
    sheet
        .cad
        .stretch_entities(&[sheet.viewport], by, &crossing)
        .unwrap();
    assert_eq!(sheet.seen().width, 120.0);
    // Crossed nowhere, all of it moves.
    sheet.cad.stretch_entities(&[sheet.edge], by, &[]).unwrap();
    assert_eq!((sheet.seen().center.0, sheet.seen().width), (80.0, 120.0));
}

#[test]
fn without_an_edge_that_closes_it_is_a_rectangle() {
    // Its edge made a region, which is another object.
    let mut sheet = Sheet::new(true);
    let before = sheet.seen();
    let (_, changes) = sheet.cad.make_regions(&[sheet.edge]).unwrap();
    assert!(changes.dissociated().is_empty(), "it is seen, not told");
    let after = sheet.seen();
    assert_eq!((after.boundary, after.center), (None, before.center));
    assert_eq!(after.view, before.view);
    sheet.cad.undo().unwrap();
    assert_eq!(sheet.seen(), before);
    // Its edge open.
    let broken = sheet
        .cad
        .break_entity(sheet.edge, p(20.0, 0.0), p(40.0, 0.0));
    assert!(broken.is_ok(), "{broken:?}");
    assert_eq!(sheet.seen().boundary, None);
    assert!(sheet.has(sheet.edge));
}

#[test]
fn a_circle_moved_by_its_center_takes_the_view_along() {
    let mut sheet = Sheet::new(true);
    let moved = Circle::new(p(170.0, 200.0), 40.0).unwrap();
    let (edge, _) = sheet.cad.add_circle(p(100.0, 200.0), 40.0).unwrap();
    let (made, _) = sheet.cad.add_viewports(&[new(Some(edge), true)]).unwrap();
    let before = sheet.of(made[0]);
    sheet.cad.set_entity_geometry(edge, moved.into()).unwrap();
    let after = sheet.of(made[0]);
    assert_eq!(after.center, (170.0, 200.0));
    assert_eq!(after.view, before.view);
}

#[test]
fn layers_are_frozen_in_some_viewports_and_undone() {
    let mut sheet = Sheet::new(true);
    let (other, _) = sheet.cad.add_viewports(&[new(None, true)]).unwrap();
    let ids = ["Muros", "Muebles", "Ejes"].map(|n| sheet.cad.create_layer(n).unwrap().0);
    let own = sheet.viewport;
    let changes = sheet
        .cad
        .freeze_layers_in(&[own], &ids[..2], Some(true))
        .unwrap();
    assert_eq!(changes.modified(), [own]);
    assert_eq!(sheet.seen().frozen_layers, ids[..2]);
    assert!(sheet.of(other[0]).frozen_layers.is_empty());
    let layers = sheet.cad.document().layers();
    assert!(layers.iter().all(|l| !l.is_frozen()), "only there");
    // Again it is no step, and thawing one leaves the other.
    let again = sheet.cad.freeze_layers_in(&[own], &ids[..1], Some(true));
    assert!(again.unwrap().is_empty());
    sheet
        .cad
        .freeze_layers_in(&[own], &ids[..1], Some(false))
        .unwrap();
    assert_eq!(sheet.seen().frozen_layers, ids[1..2]);
    sheet.cad.undo().unwrap();
    assert_eq!(sheet.seen().frozen_layers, ids[..2]);
    // All or nothing: a layer that is not there, a viewport that is not.
    assert!(
        sheet
            .cad
            .freeze_layers_in(&[own], &[ids[2], 999_999], Some(true))
            .is_err()
    );
    assert!(
        sheet
            .cad
            .freeze_layers_in(&[own, sheet.edge], &ids[2..], Some(true))
            .is_err()
    );
    assert_eq!(sheet.seen().frozen_layers, ids[..2]);
}

#[test]
fn a_layer_is_frozen_in_the_viewports_to_come() {
    let mut sheet = Sheet::new(true);
    let (axes, _) = sheet.cad.create_layer("Ejes").unwrap();
    sheet
        .cad
        .freeze_layers_in_new_viewports(&[axes], true)
        .unwrap();
    let layer = sheet.cad.document().layer(axes).unwrap();
    assert!(layer.is_frozen_in_new_viewports() && !layer.is_frozen());
    let (made, _) = sheet.cad.add_viewports(&[new(None, true)]).unwrap();
    assert_eq!(sheet.of(made[0]).frozen_layers, [axes]);
    assert!(sheet.seen().frozen_layers.is_empty());
    // Reset: each as in a new one.
    let (walls, _) = sheet.cad.create_layer("Muros").unwrap();
    let own = sheet.viewport;
    sheet
        .cad
        .freeze_layers_in(&[own], &[walls], Some(true))
        .unwrap();
    sheet
        .cad
        .freeze_layers_in(&[own], &[walls, axes], None)
        .unwrap();
    assert_eq!(sheet.seen().frozen_layers, [axes]);
    // Newfrz: in all there are, of every layout, and in those to come.
    let (ids, _) = sheet
        .cad
        .create_frozen_layers(&["Notas".to_owned(), "Obra".to_owned()])
        .unwrap();
    for viewport in sheet.all() {
        assert_eq!(viewport.frozen_layers, [&[axes][..], &ids].concat());
    }
    let notes = sheet.cad.document().layer(ids[0]).unwrap();
    assert!(notes.is_frozen_in_new_viewports());
    sheet.cad.undo().unwrap();
    assert!(sheet.cad.document().layer(ids[0]).is_none());
    let taken = sheet
        .cad
        .create_frozen_layers(&["Nueva".to_owned(), "Muros".to_owned()]);
    assert!(taken.is_err(), "one that is there");
    assert!(sheet.cad.document().layer_by_name("Nueva").is_none());
}
