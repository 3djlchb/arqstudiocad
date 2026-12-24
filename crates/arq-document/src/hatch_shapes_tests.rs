//! Tests of what a hatch fills: its loops, and hatches of whole drawings as
//! they are drawn, picked and snapped to. Expected values are worked out by
//! hand in the comments.

use std::f64::consts::PI;

use arq_geometry::snap::SnapKind;
use arq_geometry::{
    Arc, Bounds2, Circle, HatchArea, HatchPattern, Line, PatternStroke, SelectionPolygon, Tolerance,
};

use super::*;
use crate::document::Document;
use crate::drawing::{DrawItem, Shape, SpacePath};
use crate::entity::{Color, EntityId};
use crate::test_dxf::{LAYERS, dxf};

const TOL: Tolerance = Tolerance::DEFAULT;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(a: (f64, f64), b: (f64, f64)) -> Geometry2 {
    Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into()
}

/// What the loops of `curves` hold, by the size of their triangles.
fn size(curves: &[Geometry2]) -> f64 {
    let area = HatchArea::new(loops_of(curves), Islands::Normal).expect("an area");
    size_of(&area)
}

fn size_of(area: &HatchArea) -> f64 {
    area.filled(0.0)
        .triangles
        .iter()
        .map(|[a, b, c]| (*b - *a).cross(*c - *a) / 2.0)
        .sum()
}

#[test]
fn edges_are_joined_whichever_way_they_run() {
    // A square of 4 by its sides, each the other way than the one before.
    let sides = [
        line((4.0, 0.0), (0.0, 0.0)),
        line((4.0, 0.0), (4.0, 4.0)),
        line((0.0, 4.0), (4.0, 4.0)),
        line((0.0, 4.0), (0.0, 0.0)),
    ];
    let loops = loops_of(&sides);
    assert_eq!(loops.len(), 1);
    assert_eq!(loops[0].len(), 4);
    assert!((size(&sides) - 16.0).abs() < 1e-9);
    // And out of order.
    let [a, b, c, d] = sides;
    assert!((size(&[a, c, d, b]) - 16.0).abs() < 1e-9);
}

#[test]
fn arcs_keep_the_side_they_bend_to() {
    // The top of the square is half a circle of radius 2, up and then down.
    let center = p(2.0, 4.0);
    let up = Arc::new(center, 2.0, 0.0, PI).unwrap();
    let down = Arc::new(center, 2.0, PI, 2.0 * PI).unwrap();
    for (arc, sign) in [(up, 1.0), (down, -1.0)] {
        for turned in [false, true] {
            let mut sides = vec![
                line((0.0, 0.0), (4.0, 0.0)),
                line((4.0, 0.0), (4.0, 4.0)),
                arc.into(),
                line((0.0, 4.0), (0.0, 0.0)),
            ];
            if turned {
                sides.reverse();
            }
            let wanted = 16.0 + sign * 2.0 * PI;
            assert!((size(&sides) - wanted).abs() < 0.01, "{sign} {turned}");
        }
    }
    // Nearly a whole turn, cut straight: the disc less a sliver.
    let most = Arc::new(p(0.0, 0.0), 1.0, 0.1, 2.0 * PI - 0.1).unwrap();
    let chord = Line::new(most.end_point(), most.start_point()).unwrap();
    let sliver = 0.1 - 0.1_f64.sin() * 0.1_f64.cos();
    assert!((size(&[most.into(), chord.into()]) - (PI - sliver)).abs() < 2e-3);
}

#[test]
fn a_path_may_hold_several_loops() {
    let disc: Geometry2 = Circle::new(p(2.0, 2.0), 1.0).unwrap().into();
    let mut curves: Vec<Geometry2> = [
        ((0.0, 0.0), (4.0, 0.0)),
        ((4.0, 0.0), (4.0, 4.0)),
        ((4.0, 4.0), (0.0, 4.0)),
        ((0.0, 4.0), (0.0, 0.0)),
    ]
    .map(|(a, b)| line(a, b))
    .into();
    curves.push(disc);
    assert_eq!(loops_of(&curves).len(), 2);
    assert!((size(&curves) - (16.0 - PI)).abs() < 2e-3);
    assert!(loops_of(&[]).is_empty());
}

#[test]
fn a_gap_is_closed_straight() {
    // The square without its right side, and the others a tenth short.
    let sides = [
        line((0.0, 0.0), (4.0, 0.0)),
        line((3.9, 4.0), (0.0, 4.0)),
        line((0.0, 4.0), (0.0, 0.0)),
    ];
    assert_eq!(loops_of(&sides).len(), 1);
    assert!((size(&sides) - (16.0 - 0.2)).abs() < 1e-9);
    // Open where the first one starts, which runs the other way.
    let open = [
        line((4.0, 0.0), (0.0, 0.0)),
        line((4.0, 0.0), (4.0, 4.0)),
        line((4.0, 4.0), (0.0, 4.0)),
    ];
    assert!((size(&open) - 16.0).abs() < 1e-9);
    // Ends a hair apart are one point: no vertex more.
    let hair = [
        line((0.0, 0.0), (4.0, 0.0)),
        line((4.0, 1e-9), (4.0, 4.0)),
        line((4.0, 4.0), (0.0, 1e-9)),
    ];
    assert!(loops_of(&hair)[0].iter().all(|v| v.1 == 0.0));
    assert!((size(&hair) - 8.0).abs() < 1e-6);
}

/// The path of a square of side `side` with its lowest corner at (x, x).
fn square(x: &'static str, far: &'static str) -> Vec<&'static str> {
    vec![
        "92", "2", "72", "0", "73", "1", "93", "4", "10", x, "20", x, "10", far, "20", x, "10",
        far, "20", far, "10", x, "20", far, "97", "0",
    ]
}

/// Lines 1 apart along X, the first through the origin, and dashes of 1
/// every 2 up the vertical ones, 5 apart.
const PATTERN: [&str; 36] = [
    "52", "0", "41", "1", "77", "0", "78", "2", //
    "53", "0", "43", "0", "44", "0", "45", "0", "46", "1", "79", "0", //
    "53", "90", "43", "0", "44", "0", "45", "-5", "46", "0", "79", "2", "49", "1", "49", "-1",
];

/// A hatch on MUROS of a square of 10 with an island of 2 in its middle.
fn hatch(normal_z: &'static str, style: &'static str, fill: &[&'static str]) -> Vec<&'static str> {
    let solid = if fill.is_empty() { "1" } else { "0" };
    let mut codes = vec![
        "0", "HATCH", "8", "MUROS", "10", "0", "20", "0", "30", "0", "210", "0", "220", "0", "230",
        normal_z, "2", "P", "70", solid, "71", "0", "91", "2",
    ];
    codes.extend(square("0", "10"));
    codes.extend(square("4", "6"));
    codes.extend(["75", style, "76", "1"]);
    codes.extend_from_slice(fill);
    codes.extend(["98", "0"]);
    codes
}

fn drawn(doc: &Document) -> Vec<DrawItem> {
    doc.drawing_all().into_iter().flat_map(|(_, i)| i).collect()
}

/// The one pattern `doc` draws.
fn pattern_of(doc: &Document) -> std::sync::Arc<HatchPattern> {
    let found: Vec<_> = drawn(doc)
        .into_iter()
        .filter_map(|i| match i.shape {
            Shape::Pattern(pattern) => Some(pattern),
            _ => None,
        })
        .collect();
    assert_eq!(found.len(), 1);
    found.into_iter().next().unwrap()
}

/// The strokes of `pattern`, rounded: from, to.
fn strokes_of(pattern: &HatchPattern) -> Vec<[f64; 4]> {
    let round = |v: f64| (v * 1e6).round() / 1e6 + 0.0;
    pattern
        .area
        .strokes(&pattern.lines, None, 10_000)
        .unwrap()
        .into_iter()
        .map(|s| match s {
            PatternStroke::Dash(a, b) => [a.x(), a.y(), b.x(), b.y()].map(round),
            PatternStroke::Dot(a) => panic!("a dot at {a:?}"),
        })
        .collect()
}

#[test]
fn a_solid_hatch_fills_its_area_and_draws_no_boundary() {
    for (style, islands, size) in [
        ("0", Islands::Normal, 96.0),
        ("1", Islands::Outer, 96.0),
        ("2", Islands::Ignore, 100.0),
    ] {
        let doc = dxf(LAYERS, &[], &[&hatch("1", style, &[])]);
        let items = drawn(&doc);
        assert!(items.iter().all(|i| i.color == Color::Index(1)));
        let (edges, areas): (Vec<_>, Vec<_>) = items
            .iter()
            .partition(|i| matches!(i.shape, Shape::Edge(Geometry2::Line(_))));
        assert_eq!((edges.len(), areas.len()), (8, 1));
        let Shape::Fill(area) = &areas[0].shape else {
            panic!("{areas:?}")
        };
        assert!((size_of(area) - size).abs() < 1e-9, "{islands:?}");
    }
}

#[test]
fn a_pattern_is_drawn_where_the_file_says() {
    let doc = dxf(LAYERS, &[], &[&hatch("1", "0", &PATTERN)]);
    let pattern = pattern_of(&doc);
    assert_eq!(pattern.lines.len(), 2);
    let strokes = strokes_of(&pattern);
    // The lines at 1 to 3 and 7 to 9, and 4 at its sides, cut by the island.
    assert!(strokes.contains(&[0.0, 3.0, 10.0, 3.0]));
    assert!(strokes.contains(&[0.0, 5.0, 4.0, 5.0]));
    assert!(strokes.contains(&[6.0, 5.0, 10.0, 5.0]));
    // The dashes up x = 5, from 0 to 1, 2 to 3; not over the island.
    assert!(strokes.contains(&[5.0, 2.0, 5.0, 3.0]));
    assert!(strokes.contains(&[5.0, 6.0, 5.0, 7.0]));
    assert!(!strokes.contains(&[5.0, 4.0, 5.0, 5.0]));
}

#[test]
fn a_hatch_seen_from_below_is_the_mirror_image() {
    let doc = dxf(LAYERS, &[], &[&hatch("-1", "0", &PATTERN)]);
    let pattern = pattern_of(&doc);
    let b = pattern.area.bounds();
    assert!(b.min().distance_to(p(-10.0, 0.0)) < 1e-9 && b.max().distance_to(p(0.0, 10.0)) < 1e-9);
    let strokes = strokes_of(&pattern);
    assert!(strokes.contains(&[-5.0, 2.0, -5.0, 3.0]), "{strokes:?}");
    assert!(!strokes.contains(&[-5.0, 1.0, -5.0, 2.0]));
    // A line up to the right from the origin goes up to the left.
    let slanted = [
        "52", "0", "41", "1", "77", "0", "78", "1", "53", "45", "43", "0", "44", "0", "45", "-9",
        "46", "9", "79", "0",
    ];
    let doc = dxf(LAYERS, &[], &[&hatch("-1", "2", &slanted)]);
    let strokes = strokes_of(&pattern_of(&doc));
    assert!(strokes.contains(&[0.0, 0.0, -10.0, 10.0]), "{strokes:?}");
}

#[test]
fn what_cannot_be_filled_yet_is_drawn_by_its_boundary() {
    let outlined = |codes: &[&'static str]| {
        let doc = dxf(LAYERS, &[], &[codes]);
        let items = drawn(&doc);
        items.len() == 8 && items.iter().all(|i| matches!(i.shape, Shape::Line(_)))
    };
    // A pattern without lines, and a gradient.
    let bare = ["52", "0", "41", "1", "77", "0", "78", "0"];
    assert!(outlined(&hatch("1", "0", &bare)));
    let mut gradient = hatch("1", "0", &[]);
    gradient.extend([
        "450", "1", "451", "0", "460", "0", "461", "0", "452", "0", "462", "0", "453", "2", "463",
        "0", "63", "5", "421", "255", "463", "1", "63", "2", "421", "16776960", "470", "LINEAR",
    ]);
    assert!(outlined(&gradient));
}

#[test]
fn in_space_a_hatch_is_its_boundary() {
    let doc = dxf(LAYERS, &[], &[&hatch("1", "0", &PATTERN)]);
    let id = doc.entities()[0].id();
    let items = doc.space_drawing(id).unwrap();
    assert_eq!(items.len(), 8);
    assert!(
        items
            .iter()
            .all(|i| matches!(&i.path, SpacePath::Points(points) if points.len() == 2))
    );
}

/// The block H, the hatch in it, and a reference to it.
fn placed(insert: &[&'static str]) -> Document {
    let mut block = vec![
        "0", "BLOCK", "8", "0", "2", "H", "70", "0", "10", "0", "20", "0",
    ];
    block.extend(hatch("1", "0", &PATTERN));
    block.extend(["0", "ENDBLK", "8", "0"]);
    let mut reference = vec!["0", "INSERT", "8", "0", "2", "H"];
    reference.extend_from_slice(insert);
    dxf(LAYERS, &[&block], &[&reference])
}

#[test]
fn a_hatch_in_a_block_goes_where_the_block_does() {
    // Moved to (100, 0), twice as wide and as high as it was.
    let doc = placed(&["10", "100", "20", "0", "41", "2", "42", "1"]);
    let strokes = strokes_of(&pattern_of(&doc));
    assert!(strokes.contains(&[100.0, 3.0, 120.0, 3.0]), "{strokes:?}");
    // The dashes go up, where nothing is stretched: still 1 long.
    assert!(strokes.contains(&[110.0, 2.0, 110.0, 3.0]), "{strokes:?}");
    // Turned a quarter, twice as large.
    let doc = placed(&["10", "0", "20", "0", "41", "2", "42", "2", "50", "90"]);
    let strokes = strokes_of(&pattern_of(&doc));
    assert!(strokes.contains(&[-6.0, 0.0, -6.0, 20.0]), "{strokes:?}");
    assert!(strokes.contains(&[-4.0, 10.0, -6.0, 10.0]), "{strokes:?}");
}

const RULE: [&str; 12] = [
    "0", "LINE", "8", "MUROS", "10", "-5", "20", "2.5", "11", "15", "21", "2.5",
];

/// A document with the hatch, after a line that crosses it at y = 2.5.
fn crossed(fill: &[&'static str]) -> (Document, EntityId, EntityId) {
    let doc = dxf(LAYERS, &[], &[&RULE, &hatch("1", "0", fill)]);
    let ids: Vec<_> = doc.entities().iter().map(|e| e.id()).collect();
    (doc, ids[0], ids[1])
}

#[test]
fn a_solid_is_picked_anywhere_but_where_something_else_is() {
    let (doc, rule, solid) = crossed(&[]);
    assert_eq!(doc.pick(p(1.0, 8.3), 0.2), Some(solid));
    assert_eq!(doc.pick(p(5.0, 5.0), 0.2), None, "its island");
    assert_eq!(doc.pick(p(5.0, 5.9), 0.2), Some(solid), "the island's side");
    assert_eq!(doc.pick(p(-0.3, 8.0), 0.2), None);
    // The line, drawn before it, is the one picked on it.
    assert_eq!(doc.pick(p(1.0, 2.6), 0.2), Some(rule));
    // And one drawn after it, which is looked at first.
    let doc = dxf(LAYERS, &[], &[&hatch("1", "0", &[]), &RULE]);
    let ids: Vec<_> = doc.entities().iter().map(|e| e.id()).collect();
    assert_eq!(doc.pick(p(1.0, 2.6), 0.2), Some(ids[1]));
    assert_eq!(doc.pick(p(1.0, 8.3), 0.2), Some(ids[0]));
}

#[test]
fn a_pattern_is_picked_by_its_strokes_and_its_boundary() {
    let (doc, rule, hatch) = crossed(&PATTERN);
    assert_eq!(doc.pick(p(1.0, 8.1), 0.2), Some(hatch), "a line of it");
    assert_eq!(doc.pick(p(1.0, 8.5), 0.2), None, "between two");
    assert_eq!(doc.pick(p(4.9, 8.5), 0.2), Some(hatch), "a dash");
    assert_eq!(doc.pick(p(4.9, 9.5), 0.2), None, "its gap");
    assert_eq!(doc.pick(p(0.1, 8.5), 0.2), Some(hatch), "its side");
    assert_eq!(doc.pick(p(1.0, 2.9), 0.45), Some(rule), "the line first");
    // From so far that its strokes are one another's: anywhere on it.
    let fine = [
        "52", "0", "41", "1", "77", "0", "78", "1", "53", "0", "43", "0", "44", "0", "45", "0",
        "46", "0.0001", "79", "0",
    ];
    let (doc, _, hatch) = crossed(&fine);
    assert_eq!(doc.pick(p(2.5, 7.9), 1.9), Some(hatch));
    assert_eq!(doc.pick(p(5.0, 5.0), 0.9), None);
}

#[test]
fn windows_and_fences_take_a_hatch_from_inside_it() {
    let window = |x: f64, y: f64, side: f64| Bounds2::new(p(x, y), p(x + side, y + side));
    let polygon = |x: f64, y: f64| {
        SelectionPolygon::new(vec![p(x, y), p(x + 0.4, y), p(x, y + 0.4)], TOL).unwrap()
    };
    let (solid, _, a) = crossed(&[]);
    let (lines, _, b) = crossed(&PATTERN);
    for (doc, id) in [(&solid, a), (&lines, b)] {
        // Within the area: a solid is there, a pattern only on a stroke.
        let filled = std::ptr::eq(doc, &raw const solid);
        let taken = |ids: Vec<EntityId>| ids.contains(&id);
        assert!(taken(doc.select_window(window(1.0, 7.8, 0.4), true)));
        assert_eq!(
            taken(doc.select_window(window(1.0, 8.3, 0.4), true)),
            filled
        );
        assert!(!taken(doc.select_window(window(4.8, 4.8, 0.4), true)));
        assert!(!taken(doc.select_window(window(1.0, 7.8, 0.4), false)));
        assert!(taken(doc.select_window(window(-1.0, -1.0, 12.0), false)));
        let all = [id];
        assert!(taken(
            doc.select_polygon_candidates(&polygon(1.0, 7.8), &all)
        ));
        assert_eq!(
            taken(doc.select_polygon_candidates(&polygon(1.0, 8.3), &all)),
            filled
        );
        let fence =
            |y0: f64, y1: f64| taken(doc.select_fence_candidates(&[p(1.0, y0), p(1.2, y1)], &all));
        assert!(fence(7.8, 8.2));
        assert_eq!(fence(8.3, 8.6), filled);
        let corners = vec![p(-9.0, -1.0), p(30.0, -1.0), p(5.0, 40.0)];
        let around = SelectionPolygon::new(corners, TOL).unwrap();
        assert!(taken(doc.select_window_polygon_candidates(&around, &all)));
        assert!(!taken(
            doc.select_window_polygon_candidates(&polygon(1.0, 7.8), &all)
        ));
    }
}

#[test]
fn snaps_take_the_boundary_and_never_the_strokes() {
    let kinds = [
        SnapKind::Endpoint,
        SnapKind::Midpoint,
        SnapKind::Intersection,
        SnapKind::Nearest,
    ];
    let doc = dxf(LAYERS, &[], &[&hatch("1", "0", &PATTERN)]);
    let snap = |x: f64, y: f64| doc.snap(p(x, y), 0.3, &kinds, None);
    // Where a line of the pattern meets a dash of it: nothing.
    assert_eq!(snap(5.0, 3.0), None);
    assert_eq!(snap(1.0, 8.0), None);
    let corner = snap(0.1, 0.1).unwrap();
    assert_eq!(
        (corner.kind, corner.point),
        (SnapKind::Endpoint, p(0.0, 0.0))
    );
    // And Extension follows its sides.
    assert!(doc.track_curve(p(0.1, 7.0), 0.3).is_some());
    assert!(doc.track_curve(p(5.0, 3.0), 0.3).is_none());
}
