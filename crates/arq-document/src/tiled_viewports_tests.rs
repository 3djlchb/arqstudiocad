//! Tests of tiled viewports (a submodule of `tiled_viewports`).

use super::*;
use crate::grid_snap::GridSnap;

fn corners(v: &TiledViewport) -> [f64; 4] {
    [
        v.lower_left.0,
        v.lower_left.1,
        v.upper_right.0,
        v.upper_right.1,
    ]
}

fn near(a: [f64; 4], b: [f64; 4]) -> bool {
    a.iter().zip(b).all(|(x, y)| (x - y).abs() < 1e-9)
}

#[test]
fn a_new_drawing_has_one_viewport_filling_model_space() {
    let doc = Document::new();
    let shown = doc.tiled_viewports();
    assert_eq!(shown.len(), 1);
    assert!(near(corners(&shown[0]), [0.0, 0.0, 1.0, 1.0]));
    assert_eq!(doc.current_viewport(), Some(shown[0].id));
}

#[test]
fn every_layout_tiles_the_square() {
    assert_eq!(ViewportLayout::ALL.len(), 12, "AutoCAD's twelve");
    let counts: Vec<usize> = ViewportLayout::ALL
        .iter()
        .map(|l| l.tiles().len())
        .collect();
    assert_eq!(counts, [1, 2, 2, 3, 3, 3, 3, 3, 3, 4, 4, 4]);
    for layout in ViewportLayout::ALL {
        let tiles: Vec<TiledViewport> = layout
            .tiles()
            .iter()
            .map(|t| TiledViewport {
                id: 0,
                lower_left: (t[0], t[1]),
                upper_right: (t[2], t[3]),
            })
            .collect();
        assert!(tiles_the_square(&tiles), "{layout:?}");
        assert_eq!(ViewportLayout::from_name(layout.name()), Some(layout));
    }
}

#[test]
fn a_layout_copies_the_current_view_and_the_largest_is_current() {
    let mut doc = Document::new();
    let first = doc.current_viewport().unwrap();
    doc.keep_view([-1.0, -1.0, 1.0], (3.0, 4.0), 25.0).unwrap();
    let grid = GridSnap {
        isometric: true,
        ..doc.grid_snap()
    };
    doc.set_grid_snap(grid).unwrap();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::ThreeRight, None)
        .unwrap();
    assert_eq!(shown.len(), 3);
    assert_eq!(
        shown[0].id, first,
        "the largest keeps the current one's identity"
    );
    assert!(
        near(corners(&shown[0]), [0.5, 0.0, 1.0, 1.0]),
        "the large one, right"
    );
    for v in &shown {
        let kept = doc.kept_view_of(v.id).unwrap();
        assert_eq!(
            (kept.direction, kept.center, kept.height),
            ([-1.0, -1.0, 1.0], (3.0, 4.0), 25.0)
        );
        assert!(
            doc.grid_snap_of(v.id).unwrap().isometric,
            "its grid and snap too"
        );
    }
    let ids: std::collections::HashSet<u64> = shown.iter().map(|v| v.id).collect();
    assert_eq!(ids.len(), 3, "each its own identity");
}

#[test]
fn each_viewport_keeps_its_own_view_and_grid_and_they_are_saved() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    let (left, right) = (shown[0].id, shown[1].id);
    assert!(
        near(corners(&shown[0]), [0.0, 0.0, 0.5, 1.0]),
        "the first among equals"
    );
    doc.keep_view_in(right, [1.0, 0.0, 0.0], (7.0, 8.0), 50.0)
        .unwrap();
    let grid = GridSnap {
        snap: true,
        ..doc.grid_snap()
    };
    doc.set_grid_snap_of(right, grid).unwrap();
    doc.set_current_viewport(right).unwrap();
    assert_eq!(
        doc.kept_view().unwrap().direction,
        [1.0, 0.0, 0.0],
        "the current one's"
    );
    assert!(doc.grid_snap().snap);
    let dir = tempfile::tempdir().unwrap();
    for name in ["ventanas.dwg", "ventanas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        let again = read.tiled_viewports();
        assert_eq!(again.len(), 2, "{name}");
        assert_eq!(
            (again[0].id, again[1].id),
            (right, left),
            "{name}: the current first"
        );
        assert!(near(corners(&again[0]), [0.5, 0.0, 1.0, 1.0]), "{name}");
        assert_eq!(
            read.kept_view_of(right).unwrap().center,
            (7.0, 8.0),
            "{name}"
        );
        assert_eq!(
            read.kept_view_of(left).unwrap().direction,
            [0.0, 0.0, 1.0],
            "{name}"
        );
        assert!(read.grid_snap_of(right).unwrap().snap, "{name}");
        assert!(!read.grid_snap_of(left).unwrap().snap, "{name}");
    }
}

#[test]
fn a_layout_within_a_viewport_divides_it_alone() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    let right = shown[1].id;
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoHorizontal, Some(right))
        .unwrap();
    assert_eq!(shown.len(), 3);
    assert_eq!(
        shown[0].id, right,
        "the upper half keeps its identity, current"
    );
    assert!(near(corners(&shown[0]), [0.5, 0.5, 1.0, 1.0]));
    assert!(near(corners(&shown[1]), [0.5, 0.0, 1.0, 0.5]));
    assert!(
        near(corners(&shown[2]), [0.0, 0.0, 0.5, 1.0]),
        "the left one kept"
    );
    // The upper right, off both axes, divided again.
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, Some(right))
        .unwrap();
    assert_eq!(shown.len(), 4);
    assert!(near(corners(&shown[0]), [0.5, 0.5, 0.75, 1.0]));
    assert!(near(corners(&shown[1]), [0.75, 0.5, 1.0, 1.0]));
}

#[test]
fn single_keeps_the_current_one_alone_and_join_merges_two() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::FourEqual, None)
        .unwrap();
    let [a, b, c, d] = [shown[0].id, shown[1].id, shown[2].id, shown[3].id];
    // Diagonal ones share no side.
    assert!(doc.join_viewports(a, d).is_err());
    assert_eq!(doc.tiled_viewports().len(), 4, "nothing changed");
    doc.keep_view_in(b, [0.0, -1.0, 0.0], (1.0, 1.0), 9.0)
        .unwrap();
    // The current one (a, top left) joined into b: b is current and wide.
    doc.join_viewports(b, a).unwrap();
    let shown = doc.tiled_viewports();
    assert_eq!(shown.len(), 3);
    assert_eq!(shown[0].id, b);
    assert!(near(corners(&shown[0]), [0.0, 0.5, 1.0, 1.0]));
    assert_eq!(
        doc.kept_view().unwrap().direction,
        [0.0, -1.0, 0.0],
        "the dominant's view"
    );
    doc.join_viewports(c, d).unwrap();
    assert_eq!(doc.tiled_viewports().len(), 2);
    assert_eq!(doc.current_viewport(), Some(b), "the current one stays");
    doc.apply_viewport_layout(ViewportLayout::Single, None)
        .unwrap();
    let shown = doc.tiled_viewports();
    assert_eq!(shown.len(), 1);
    assert_eq!(shown[0].id, b);
    assert!(near(corners(&shown[0]), [0.0, 0.0, 1.0, 1.0]));
}

#[test]
fn unknown_viewports_are_refused() {
    let mut doc = Document::new();
    assert!(matches!(
        doc.set_current_viewport(12345),
        Err(DocumentError::ViewportNotFound(12345))
    ));
    assert!(doc.kept_view_of(12345).is_none());
    assert!(
        doc.keep_view_in(12345, [0.0, 0.0, 1.0], (0.0, 0.0), 1.0)
            .is_err()
    );
    assert!(doc.set_grid_snap_of(12345, doc.grid_snap()).is_err());
    assert!(
        doc.apply_viewport_layout(ViewportLayout::TwoVertical, Some(12345))
            .is_err()
    );
    assert_eq!(doc.tiled_viewports().len(), 1);
}

#[test]
fn viewports_that_do_not_tile_show_the_current_one_alone() {
    let mut doc = Document::new();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::TwoVertical, None)
        .unwrap();
    // A gap: the second shrunk by hand, as a damaged file might hold it.
    let second = shown[1].id;
    for v in doc.cad_mut().vports.iter_mut() {
        if v.handle.value() == second {
            v.upper_right = Vector2::new(0.9, 1.0);
        }
    }
    let shown = doc.tiled_viewports();
    assert_eq!(shown.len(), 1);
    assert!(near(corners(&shown[0]), [0.0, 0.0, 1.0, 1.0]));
    assert!(doc.kept_view_of(second).is_none(), "not shown, not reached");
}

#[test]
fn undoing_an_edit_leaves_the_viewports_as_they_are() {
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    doc.create_layer("MUROS").unwrap();
    let mut change = doc.commit_change().unwrap();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::FourEqual, None)
        .unwrap();
    doc.keep_view_in(shown[2].id, [1.0, 1.0, 1.0], (0.0, 0.0), 3.0)
        .unwrap();
    let seed = doc.cad().header.handle_seed;
    doc.undo_change(&mut change).unwrap();
    assert!(doc.layer_by_name("MUROS").is_none(), "the edit undone");
    assert_eq!(doc.tiled_viewports(), shown, "the viewports not");
    assert_eq!(doc.kept_view_of(shown[2].id).unwrap().height, 3.0);
    assert!(
        doc.cad().header.handle_seed >= seed,
        "no handle given out twice"
    );
    doc.redo_change(&mut change).unwrap();
    assert_eq!(doc.tiled_viewports(), shown);
}

#[test]
fn changing_viewports_records_no_change() {
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    let shown = doc
        .apply_viewport_layout(ViewportLayout::ThreeAbove, None)
        .unwrap();
    doc.set_current_viewport(shown[2].id).unwrap();
    doc.join_viewports(shown[1].id, shown[2].id).unwrap();
    assert!(doc.commit_change().unwrap().summary().is_empty());
}
