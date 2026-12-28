//! Tests of the drawing primitives (a submodule of `drawing`).
//!
//! Each drawing is a DXF written here; every expected position is worked out
//! by hand in the comments, not with the code under test.

use std::f64::consts::PI;

use arq_geometry::{Point2, Point3, Tolerance};

use super::*;
use crate::test_dxf::{LAYERS, door_block, dxf};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn near(a: Point2, b: Point2) -> bool {
    a.approx_eq(b, Tolerance::default())
}

/// Every shape of the whole drawing, in order.
fn shapes(doc: &Document) -> Vec<DrawItem> {
    doc.drawing_all()
        .into_iter()
        .flat_map(|(_, items)| items)
        .collect()
}

/// `items` with the edges of the hatches, which are not drawn, as the
/// curves they are, and without the areas they bound.
fn boundary(items: Vec<DrawItem>) -> Vec<DrawItem> {
    items
        .into_iter()
        .filter(|i| !matches!(i.shape, Shape::Fill(_) | Shape::Pattern(_)))
        .map(|i| DrawItem {
            shape: i.shape.curve().expect("a curve").into(),
            ..i
        })
        .collect()
}

/// The ends of every line, rounded for comparison.
fn lines(items: &[DrawItem]) -> Vec<((f64, f64), (f64, f64))> {
    let r = |v: f64| (v * 1e6).round() / 1e6 + 0.0;
    items
        .iter()
        .filter_map(|i| match i.shape {
            Shape::Line(l) => Some((
                (r(l.start().x()), r(l.start().y())),
                (r(l.end().x()), r(l.end().y())),
            )),
            _ => None,
        })
        .collect()
}

#[test]
fn polylines_become_lines_and_arcs() {
    let doc = dxf(
        LAYERS,
        &[],
        &[
            // A closed square.
            &[
                "0",
                "LWPOLYLINE",
                "8",
                "0",
                "90",
                "4",
                "70",
                "1", //
                "10",
                "0",
                "20",
                "0",
                "10",
                "2",
                "20",
                "0",
                "10",
                "2",
                "20",
                "2",
                "10",
                "0",
                "20",
                "2",
            ],
            // (0,0) to (2,0) with bulge 1: a half circle around (1,0), run
            // counterclockwise from (0,0), so through (1,-1).
            &[
                "0",
                "LWPOLYLINE",
                "8",
                "0",
                "90",
                "2",
                "70",
                "0",
                "10",
                "0",
                "20",
                "0",
                "42",
                "1",
                "10",
                "2",
                "20",
                "0",
            ],
        ],
    );
    let items = shapes(&doc);
    assert_eq!(
        lines(&items),
        [
            ((0.0, 0.0), (2.0, 0.0)),
            ((2.0, 0.0), (2.0, 2.0)),
            ((2.0, 2.0), (0.0, 2.0)),
            ((0.0, 2.0), (0.0, 0.0)),
        ]
    );
    let arcs: Vec<Arc> = items
        .iter()
        .filter_map(|i| match i.shape {
            Shape::Arc(a) => Some(a),
            _ => None,
        })
        .collect();
    assert_eq!(arcs.len(), 1);
    let arc = arcs[0];
    assert!(near(arc.center(), p(1.0, 0.0)) && (arc.radius() - 1.0).abs() < 1e-9);
    assert!(near(arc.midpoint(), p(1.0, -1.0)), "{:?}", arc.midpoint());
}

#[test]
fn a_mirrored_polyline_is_drawn_where_it_is() {
    // Normal (0,0,-1): OCS x is world -x, so OCS (1,0)-(3,0) is world
    // (-1,0)-(-3,0), for a light polyline and for an old-style one, then
    // OCS (5,0)-(7,0) is world (-5,0)-(-7,0).
    let doc = dxf(
        LAYERS,
        &[],
        &[
            &[
                "0", "POLYLINE", "8", "0", "66", "1", "70", "0", "210", "0", "220", "0", "230",
                "-1", "0", "VERTEX", "8", "0", "10", "5", "20", "0", "0", "VERTEX", "8", "0", "10",
                "7", "20", "0", "0", "SEQEND", "8", "0",
            ],
            &[
                "0",
                "LWPOLYLINE",
                "8",
                "0",
                "90",
                "2",
                "70",
                "0",
                "210",
                "0",
                "220",
                "0",
                "230",
                "-1", //
                "10",
                "1",
                "20",
                "0",
                "10",
                "3",
                "20",
                "0",
            ],
        ],
    );
    assert_eq!(
        lines(&shapes(&doc)),
        [((-5.0, 0.0), (-7.0, 0.0)), ((-1.0, 0.0), (-3.0, 0.0))]
    );
}

#[test]
fn a_solid_is_drawn_by_its_outline_and_filled() {
    // Corners 1 (0,0), 2 (2,0), 3 (0,1), 4 (2,1) in a mirrored OCS: world
    // x is -x. The outline runs 1-2-4-3: (0,0) (-2,0) (-2,1) (0,1).
    let doc = dxf(
        LAYERS,
        &[],
        &[&[
            "0", "SOLID", "8", "0", "10", "0", "20", "0", "11", "2", "21", "0", "12", "0", "22",
            "1", "13", "2", "23", "1", "210", "0", "220", "0", "230", "-1",
        ]],
    );
    assert_eq!(
        lines(&shapes(&doc)),
        [
            ((0.0, 0.0), (-2.0, 0.0)),
            ((-2.0, 0.0), (-2.0, 1.0)),
            ((-2.0, 1.0), (0.0, 1.0)),
            ((0.0, 1.0), (0.0, 0.0)),
        ]
    );
    let filled = |corners: [&str; 8]| -> Vec<[(f64, f64); 3]> {
        let mut codes = vec!["0", "SOLID", "8", "0"];
        for (code, value) in ["10", "20", "11", "21", "12", "22", "13", "23"]
            .iter()
            .zip(corners)
        {
            codes.extend([code, value]);
        }
        shapes(&dxf(LAYERS, &[], &[&codes]))
            .into_iter()
            .filter_map(|shape| match shape.shape {
                Shape::Triangle(t) => Some(t.map(|p| (p.x(), p.y()))),
                _ => None,
            })
            .collect()
    };
    let (a, b, c, d) = ((0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (0.0, 1.0));
    assert_eq!(
        filled(["0", "0", "2", "0", "0", "1", "2", "1"]),
        [[a, b, c], [a, c, d]]
    );
    // A corner given twice: a triangle, as an arrowhead.
    assert_eq!(
        filled(["0", "0", "2", "0", "2", "1", "2", "1"]),
        [[a, b, c]]
    );
    // Its corners given round it, a bow tie.
    let x = (1.0, 0.5);
    assert_eq!(
        filled(["0", "0", "2", "0", "2", "1", "0", "1"]),
        [[a, b, x], [d, c, x]]
    );
    // One corner pushed in past the others: cut through it.
    let inside = (0.5, 0.25);
    assert_eq!(
        filled(["2", "0", "0.5", "0.25", "0", "0", "0", "1"]),
        [[inside, d, a], [inside, a, b]]
    );
}

/// A solid-filled hatch on layer MUROS with `paths` (group codes from 91 on).
fn hatch(normal_z: &'static str, paths: &[&'static str]) -> Document {
    let mut codes = vec![
        "0", "HATCH", "8", "MUROS", "10", "0", "20", "0", "30", "0", "210", "0", "220", "0", "230",
        normal_z, "2", "SOLID", "70", "1", "71", "0",
    ];
    codes.extend_from_slice(paths);
    codes.extend_from_slice(&["75", "0", "76", "1", "98", "0"]);
    dxf(LAYERS, &[], &[&codes])
}

#[test]
fn a_hatch_is_drawn_by_its_boundary() {
    // Two loops: a polyline square (0,0)-(2,2), its last side bulging out
    // (bulge 1 from (0,2) back to (0,0): a half circle around (0,1), run
    // counterclockwise, so through (-1,1)); and edges: a LINE (5,0)-(7,0), an
    // ARC around (6,0), radius 1, from 0° to 180° counterclockwise, and one
    // around (10,0) from 90° to 0° clockwise, stored mirrored as 270° to
    // 360°: the quarter through 45°, (10.7071,0.7071).
    let doc = hatch(
        "1",
        &[
            "91", "2", //
            "92", "2", "72", "1", "73", "1", "93", "4", "10", "0", "20", "0", "42", "0", "10", "2",
            "20", "0", "42", "0", "10", "2", "20", "2", "42", "0", "10", "0", "20", "2", "42", "1",
            "97", "0", //
            "92", "1", "93", "3", "72", "1", "10", "5", "20", "0", "11", "7", "21", "0", "72", "2",
            "10", "6", "20", "0", "40", "1", "50", "0", "51", "180", "73", "1", "72", "2", "10",
            "10", "20", "0", "40", "1", "50", "270", "51", "360", "73", "0", "97", "0",
        ],
    );
    let items = boundary(shapes(&doc));
    assert_eq!(
        lines(&items),
        [
            ((0.0, 0.0), (2.0, 0.0)),
            ((2.0, 0.0), (2.0, 2.0)),
            ((2.0, 2.0), (0.0, 2.0)),
            ((5.0, 0.0), (7.0, 0.0)),
        ]
    );
    let middles: Vec<Point2> = items
        .iter()
        .filter_map(|i| match i.shape {
            Shape::Arc(a) => Some(a.midpoint()),
            _ => None,
        })
        .collect();
    let h = std::f64::consts::FRAC_1_SQRT_2;
    let expected = [p(-1.0, 1.0), p(6.0, 1.0), p(10.0 + h, h)];
    assert_eq!(middles.len(), 3, "{items:?}");
    for (found, wanted) in middles.iter().zip(expected) {
        assert!(near(*found, wanted), "{found:?} is not {wanted:?}");
    }
    // Drawn as the hatch is: on MUROS, colored by layer (1).
    assert!(items.iter().all(|i| i.color == Color::Index(1)));
}

#[test]
fn a_hatch_bounded_by_whole_circles_draws_them() {
    // AutoCAD stores a circular boundary as one ARC edge from 0° to 360°:
    // here around (3,4), radius 2, counterclockwise, and around (10,0),
    // radius 1, clockwise. Each is a circle, never the hatch's box (trees
    // in real drawings, blocks of circles and a solid fill).
    // Mirrored (normal -Z), world x is -x.
    for (normal_z, sign) in [("1", 1.0), ("-1", -1.0)] {
        let doc = hatch(
            normal_z,
            &[
                "91", "2", //
                "92", "1", "93", "1", "72", "2", "10", "3", "20", "4", "40", "2", "50", "0", "51",
                "360", "73", "1", "97", "0", //
                "92", "1", "93", "1", "72", "2", "10", "10", "20", "0", "40", "1", "50", "0", "51",
                "360", "73", "0", "97", "0",
            ],
        );
        let items = boundary(shapes(&doc));
        let circles: Vec<(Point2, f64)> = items
            .iter()
            .filter_map(|i| match i.shape {
                Shape::Circle(c) => Some((c.center(), c.radius())),
                _ => None,
            })
            .collect();
        assert_eq!((circles.len(), items.len()), (2, 2), "{items:?}");
        let wanted = [(p(3.0 * sign, 4.0), 2.0), (p(10.0 * sign, 0.0), 1.0)];
        for ((center, radius), (at, r)) in circles.iter().zip(wanted) {
            assert!(
                near(*center, at) && (radius - r).abs() < 1e-12,
                "{center:?} {radius}"
            );
        }
    }
}

/// The box of everything drawn.
fn extent(items: &[DrawItem]) -> Bounds2 {
    items
        .iter()
        .map(|i| i.shape.bounds())
        .reduce(|a, b| a.union(b))
        .unwrap()
}

#[test]
fn a_hatch_with_ellipse_and_spline_edges() {
    // A whole ellipse around (0,0), semi-axes 2 (along x) and 1: the box
    // (-2,-1)-(2,1). A quadratic spline from (0,0) to (4,0) pulled up by
    // (2,2) (knots 0 0 0 1 1 1): it peaks at (2,1). Its box is (0,0)-(4,1).
    let ellipse = hatch(
        "1",
        &[
            "91", "1", "92", "1", "93", "1", "72", "3", "10", "0", "20", "0", "11", "2", "21", "0",
            "40", "0.5", "50", "0", "51", "360", "73", "1", "97", "0",
        ],
    );
    // Drawn as segments between points on it: within 0.005 of its box.
    let b = extent(&shapes(&ellipse));
    assert!(within(b, (-2.0, -1.0), (2.0, 1.0), 0.005), "{b:?}");
    let spline = hatch(
        "1",
        &[
            "91", "1", "92", "1", "93", "2", "72", "4", "94", "2", "73", "0", "74", "0", "95", "6",
            "96", "3", "40", "0", "40", "0", "40", "0", "40", "1", "40", "1", "40", "1", "10", "0",
            "20", "0", "10", "2", "20", "2", "10", "4", "20", "0", "72", "1", "10", "4", "20", "0",
            "11", "0", "21", "0", "97", "0",
        ],
    );
    let b = extent(&shapes(&spline));
    assert!(within(b, (0.0, 0.0), (4.0, 1.0), 0.01), "{b:?}");
}

/// Whether box `b` runs from `lo` to `hi`, give or take `tolerance`.
fn within(b: Bounds2, lo: (f64, f64), hi: (f64, f64), tolerance: f64) -> bool {
    let close = |a: Point2, (x, y): (f64, f64)| {
        (a.x() - x).abs() < tolerance && (a.y() - y).abs() < tolerance
    };
    close(b.min(), lo) && close(b.max(), hi)
}

#[test]
fn ellipses_and_3d_faces_are_drawn() {
    // Half an ellipse around (0,0), semi-axes 2 and 1, parameters 0 to π:
    // the upper half, box (-2,0)-(2,1); with normal (0,0,-1) the minor axis
    // turns down, so the lower half, box (-2,-1)-(2,0). From 3π/2 on past
    // 2π to π/2: the right half, box (0,-1)-(2,1). A 3DFACE
    // (5,0)-(7,0)-(7,1)-(5,1): its four sides.
    let ellipse = |normal_z: &'static str, start: &'static str, end: &'static str| {
        dxf(
            LAYERS,
            &[],
            &[&[
                "0", "ELLIPSE", "8", "0", "10", "0", "20", "0", "30", "0", "11", "2", "21", "0",
                "31", "0", "210", "0", "220", "0", "230", normal_z, "40", "0.5", "41", start, "42",
                end,
            ]],
        )
    };
    let (pi, half_pi) = ("3.141592653589793", "1.5707963267948966");
    let b = extent(&shapes(&ellipse("1", "0", pi)));
    assert!(within(b, (-2.0, 0.0), (2.0, 1.0), 0.005), "{b:?}");
    let b = extent(&shapes(&ellipse("-1", "0", pi)));
    assert!(within(b, (-2.0, -1.0), (2.0, 0.0), 0.005), "{b:?}");
    let b = extent(&shapes(&ellipse("1", "4.71238898038469", half_pi)));
    assert!(within(b, (0.0, -1.0), (2.0, 1.0), 0.005), "{b:?}");
    let face = dxf(
        LAYERS,
        &[],
        &[&[
            "0", "3DFACE", "8", "0", "10", "5", "20", "0", "30", "0", "11", "7", "21", "0", "31",
            "0", "12", "7", "22", "1", "32", "0", "13", "5", "23", "1", "33", "0",
        ]],
    );
    assert_eq!(
        lines(&shapes(&face)),
        [
            ((5.0, 0.0), (7.0, 0.0)),
            ((7.0, 0.0), (7.0, 1.0)),
            ((7.0, 1.0), (5.0, 1.0)),
            ((5.0, 1.0), (5.0, 0.0)),
        ]
    );
}

#[test]
fn a_hatch_with_rational_and_mirrored_curved_edges() {
    // A rational spline edge, control points (1,0) (1,1) (0,1) weighted
    // 1, √2/2, 1: exactly a quarter of the unit circle around (0,0), every
    // point drawn at distance 1 (unweighted, it would bulge to 1.06).
    let spline = hatch(
        "1",
        &[
            "91",
            "1",
            "92",
            "1",
            "93",
            "2",
            "72",
            "4",
            "94",
            "2",
            "73",
            "1",
            "74",
            "0",
            "95",
            "6",
            "96",
            "3",
            "40",
            "0",
            "40",
            "0",
            "40",
            "0",
            "40",
            "1",
            "40",
            "1",
            "40",
            "1",
            "10",
            "1",
            "20",
            "0",
            "42",
            "1",
            "10",
            "1",
            "20",
            "1",
            "42",
            "0.7071067811865476",
            "10",
            "0",
            "20",
            "1",
            "42",
            "1",
            "72",
            "1",
            "10",
            "0",
            "20",
            "1",
            "11",
            "1",
            "21",
            "0",
            "97",
            "0",
        ],
    );
    // The edge is a spline shape now (ADR 0042), drawn by these points.
    let curve: Vec<Point2> = boundary(shapes(&spline))
        .into_iter()
        .filter_map(|item| match item.shape {
            Shape::Spline(s) => Some(s.flatten().to_vec()),
            _ => None,
        })
        .flatten()
        .collect();
    assert!(curve.len() > 4, "{curve:?}");
    for q in &curve {
        let r = (q.x() * q.x() + q.y() * q.y()).sqrt();
        assert!((r - 1.0).abs() < 1e-3, "{q:?} at {r}");
    }
    // A mirrored hatch's elliptic edge: around OCS (3,0), semi-axes 2 and
    // 1, 0° to 180° (the upper half), so in the world around (-3,0), box
    // (-5,0)-(-1,1).
    let mirrored = hatch(
        "-1",
        &[
            "91", "1", "92", "1", "93", "2", "72", "3", "10", "3", "20", "0", "11", "2", "21", "0",
            "40", "0.5", "50", "0", "51", "180", "73", "1", "72", "1", "10", "1", "20", "0", "11",
            "5", "21", "0", "97", "0",
        ],
    );
    let b = extent(&shapes(&mirrored));
    assert!(within(b, (-5.0, 0.0), (-1.0, 1.0), 0.005), "{b:?}");
}

#[test]
fn a_mirrored_hatch_is_drawn_where_it_is() {
    // OCS LINE (1,0)-(3,0) and ARC around (6,0) from 0° to 90°, through
    // OCS (6.7071,0.7071), and a polyline loop (1,2)-(3,2); mirrored: world
    // (-1,0)-(-3,0), an arc around (-6,0) through (-6.7071,0.7071) and
    // (-1,2)-(-3,2).
    let doc = hatch(
        "-1",
        &[
            "91", "2", "92", "1", "93", "2", "72", "1", "10", "1", "20", "0", "11", "3", "21", "0",
            "72", "2", "10", "6", "20", "0", "40", "1", "50", "0", "51", "90", "73", "1", "97",
            "0", //
            "92", "2", "72", "0", "73", "0", "93", "2", "10", "1", "20", "2", "10", "3", "20", "2",
            "97", "0",
        ],
    );
    let items = boundary(shapes(&doc));
    assert_eq!(
        lines(&items),
        [((-1.0, 0.0), (-3.0, 0.0)), ((-1.0, 2.0), (-3.0, 2.0))]
    );
    let Some(Shape::Arc(arc)) = items
        .iter()
        .map(|i| i.shape.clone())
        .find(|s| matches!(s, Shape::Arc(_)))
    else {
        panic!("{items:?}")
    };
    let h = std::f64::consts::FRAC_1_SQRT_2;
    assert!(near(arc.midpoint(), p(-6.0 - h, h)), "{:?}", arc.midpoint());
}

#[test]
fn an_insert_is_its_block_moved_rotated_and_scaled() {
    // INSERT at (10,5), scale 2, rotation 90°, on A-PUERTAS, color 1 (red).
    // Point q of the block goes to (10,5) + rot90(2 (q - (1,1))), where
    // rot90(x,y) = (-y,x):
    //   (1,1)->(10,5)   (2,1)->(10,7)   (1,2)->(8,5)
    let block = door_block();
    let doc = dxf(
        LAYERS,
        &[&block],
        &[&[
            "0",
            "INSERT",
            "8",
            "A-PUERTAS",
            "62",
            "1",
            "2",
            "PUERTA", //
            "10",
            "10",
            "20",
            "5",
            "30",
            "0",
            "41",
            "2",
            "42",
            "2",
            "43",
            "2",
            "50",
            "90",
        ]],
    );
    let items = shapes(&doc);
    assert_eq!(
        lines(&items),
        [((10.0, 5.0), (10.0, 7.0)), ((10.0, 5.0), (8.0, 5.0))]
    );
    // Layer 0 + ByBlock takes the insert's color; MUROS keeps its own.
    assert_eq!(items[0].color, Color::Index(1));
    assert_eq!(items[1].color, Color::Index(1), "MUROS is color 1 too");
}

#[test]
fn layer_zero_and_by_layer_follow_the_insert() {
    // Same block, inserted at the origin on A-PUERTAS (color 5) with its own
    // color ByLayer: the layer-0 line becomes A-PUERTAS, so color 5.
    let block = door_block();
    let doc = dxf(
        LAYERS,
        &[&block],
        &[&[
            "0",
            "INSERT",
            "8",
            "A-PUERTAS",
            "62",
            "256",
            "2",
            "PUERTA",
            "10",
            "0",
            "20",
            "0",
            "30",
            "0",
        ]],
    );
    let items = shapes(&doc);
    assert_eq!(
        lines(&items),
        [((0.0, 0.0), (1.0, 0.0)), ((0.0, 0.0), (0.0, 1.0))]
    );
    assert_eq!(
        items[0].color,
        Color::Index(5),
        "ByBlock -> insert ByLayer -> A-PUERTAS"
    );
    assert_eq!(items[1].color, Color::Index(1), "MUROS");
}

#[test]
fn nested_and_arrayed_inserts() {
    // OUTER (base 0,0) holds PUERTA inserted at (100,0). OUTER is inserted
    // at (0,100) as a 2-column array, spacing 50: copies at x = 0 and 50.
    // PUERTA's first line (1,1)-(2,1) -> (0,0)-(1,0) -> +(100,0) -> +(0,100)
    // -> (100,100)-(101,100), and +(50,0) for the second column.
    let block = door_block();
    let outer: &[&str] = &[
        "0", "BLOCK", "8", "0", "2", "OUTER", "70", "0", "10", "0", "20", "0", "30", "0", "3",
        "OUTER", //
        "0", "INSERT", "8", "0", "2", "PUERTA", "10", "100", "20", "0", "30", "0", //
        "0", "ENDBLK", "8", "0",
    ];
    let doc = dxf(
        LAYERS,
        &[&block, outer],
        &[&[
            "0", "INSERT", "8", "0", "2", "OUTER", "10", "0", "20", "100", "30", "0", //
            "70", "2", "71", "1", "44", "50", "45", "0",
        ]],
    );
    let found = lines(&shapes(&doc));
    assert_eq!(found.len(), 4, "{found:?}");
    assert!(
        found.contains(&((100.0, 100.0), (101.0, 100.0))),
        "{found:?}"
    );
    assert!(
        found.contains(&((150.0, 100.0), (151.0, 100.0))),
        "{found:?}"
    );
}

#[test]
fn a_block_inside_itself_stops() {
    let selfish: &[&str] = &[
        "0", "BLOCK", "8", "0", "2", "BUCLE", "70", "0", "10", "0", "20", "0", "30", "0", "3",
        "BUCLE", //
        "0", "LINE", "8", "0", "10", "0", "20", "0", "30", "0", "11", "1", "21", "0", "31",
        "0", //
        "0", "INSERT", "8", "0", "2", "BUCLE", "10", "5", "20", "0", "30", "0", //
        "0", "ENDBLK", "8", "0",
    ];
    let doc = dxf(
        LAYERS,
        &[selfish],
        &[&[
            "0", "INSERT", "8", "0", "2", "BUCLE", "10", "0", "20", "0", "30", "0",
        ]],
    );
    assert_eq!(
        lines(&shapes(&doc)),
        [((0.0, 0.0), (1.0, 0.0))],
        "drawn once, no endless loop"
    );
}

/// A block of `count` lines, each a unit above the one before, on two
/// layers in turn and with a door in the middle, placed moved and turned.
fn long_block(count: usize) -> Document {
    let door = door_block();
    let heights: Vec<String> = (0..count).map(|i| i.to_string()).collect();
    let mut block = vec![
        "0", "BLOCK", "8", "0", "2", "LARGO", "70", "0", "10", "0", "20", "0", "30", "0", "3",
        "LARGO",
    ];
    for (i, y) in heights.iter().enumerate() {
        if i == count / 2 {
            block.extend(["0", "INSERT", "8", "MUROS", "2", "PUERTA"]);
            block.extend(["10", "7", "20", "3", "30", "0"]);
        }
        let layer = if i % 2 == 0 { "0" } else { "MUROS" };
        block.extend(["0", "LINE", "8", layer, "10", "0", "20", y, "30", "0"]);
        block.extend(["11", "1", "21", y, "31", "0"]);
    }
    block.extend(["0", "ENDBLK", "8", "0"]);
    let insert = [
        "0",
        "INSERT",
        "8",
        "A-PUERTAS",
        "2",
        "LARGO",
        "10",
        "5",
        "20",
        "5",
        "30",
        "0",
        "50",
        "90",
    ];
    dxf(LAYERS, &[&door, &block], &[&insert])
}

#[test]
fn a_long_block_drawn_in_parts_is_the_same_as_drawn_whole() {
    // Around the least a part has, and far more than the threads share out.
    for count in [999, 1_000, 1_999, 2_000, 3_001, 9_000] {
        let doc = long_block(count);
        let drawn = |part| {
            let painter = Painter {
                part,
                ..Painter::new(&doc)
            };
            let mut out = Vec::new();
            for entity in doc.entities_in(doc.current_space()) {
                painter.emit(entity, &Context::top(), &mut out);
            }
            out
        };
        let whole = drawn(true); // a part splits nothing
        assert_eq!(whole.len(), count + 2, "every line, and the door's two");
        assert!(drawn(false) == whole, "{count} lines: not the same");
        // Line i goes from (0, i) to (1, i): turned 90° and moved to (5, 5),
        // it starts at (5 - i, 5).
        let last = lines(&whole).last().copied().unwrap();
        let x = 5.0 - (count - 1) as f64;
        assert_eq!(last, ((x, 5.0), (x, 6.0)));
        // Its box is the one around all it draws.
        for entity in doc.entities_in(doc.current_space()) {
            let around = whole.iter().map(|item| item.shape.bounds());
            assert_eq!(doc.drawn_extent(entity), around.reduce(Bounds2::union));
        }
    }
}

#[test]
fn an_insert_with_a_mirrored_normal() {
    // Normal (0,0,-1): the insertion point (10,0) is OCS, world (-10,0);
    // the block's (1,1)-(2,1) -> (0,0)-(1,0) -> OCS (10,0)-(11,0) ->
    // world (-10,0)-(-11,0).
    let block = door_block();
    let doc = dxf(
        LAYERS,
        &[&block],
        &[&[
            "0", "INSERT", "8", "0", "2", "PUERTA", "10", "10", "20", "0", "30", "0", "210", "0",
            "220", "0", "230", "-1",
        ]],
    );
    let found = lines(&shapes(&doc));
    assert!(found.contains(&((-10.0, 0.0), (-11.0, 0.0))), "{found:?}");
}

#[test]
fn hidden_layers_are_not_drawn() {
    let block = door_block();
    let line = |layer: &'static str| -> Vec<&'static str> {
        vec![
            "0", "LINE", "8", layer, "10", "0", "20", "0", "30", "0", "11", "1", "21", "1", "31",
            "0",
        ]
    };
    let (off, frozen) = (line("APAGADA"), line("CONGELADA"));
    let doc = dxf(
        LAYERS,
        &[&block],
        &[
            &off,
            &frozen,
            // Insert on a frozen layer: nothing of it.
            &[
                "0",
                "INSERT",
                "8",
                "CONGELADA",
                "2",
                "PUERTA",
                "10",
                "0",
                "20",
                "0",
                "30",
                "0",
            ],
            // Insert on an off layer: its layer-0 line is hidden, its MUROS
            // line still shows.
            &[
                "0", "INSERT", "8", "APAGADA", "2", "PUERTA", "10", "50", "20", "0", "30", "0",
            ],
        ],
    );
    assert_eq!(lines(&shapes(&doc)), [((50.0, 0.0), (50.0, 1.0))]);
}

#[test]
fn texts_points_and_unknown_ids() {
    let doc = dxf(
        LAYERS,
        &[],
        &[
            &[
                "0", "TEXT", "8", "0", "10", "20", "20", "5", "30", "0", "40", "2.5", "1", "NOTA",
            ],
            &["0", "POINT", "8", "MUROS", "10", "3", "20", "4", "30", "0"],
            &[
                "0", "CIRCLE", "8", "0", "10", "0", "20", "0", "30", "0", "40", "2",
            ],
            &[
                "0", "ARC", "8", "0", "10", "0", "20", "0", "30", "0", "40", "1", "50", "0", "51",
                "90",
            ],
        ],
    );
    let all = shapes(&doc);
    match all[0].shape.clone() {
        // Its box picks it; "NOTA" at height 2.5 has no descenders.
        Shape::Text(b) => assert!(near(b.min(), p(20.0, 5.0)) && b.height() > 1.0, "{b:?}"),
        other => panic!("not a text box: {other:?}"),
    }
    // Then its letters, in the built-in font (text_layout.rs).
    let strokes = all[1..]
        .iter()
        .take_while(|i| matches!(i.shape, Shape::Line(_)))
        .count();
    assert!(strokes > 10, "{strokes} strokes");
    let items = &all[strokes..];
    assert_eq!(
        items[1].shape,
        Shape::Marker(crate::point_style::Marker {
            at: p(3.0, 4.0),
            mode: 0,
            size: crate::point_style::MarkerSize::View(0.05),
        }),
        "a POINT, with the drawing's point style (ADR 0066 D1)"
    );
    assert_eq!(items[1].color, Color::Index(1), "MUROS");
    assert!(matches!(items[2].shape, Shape::Circle(c) if (c.radius() - 2.0).abs() < 1e-12));
    match items[3].shape.clone() {
        Shape::Arc(a) => assert!((a.end_angle() - PI / 2.0).abs() < 1e-12),
        other => panic!("not an arc: {other:?}"),
    }
    assert_eq!(all[0].color, Color::Index(7));
    let id = doc.entities()[0].id();
    assert_eq!(doc.drawing(id).unwrap(), all[..=strokes].to_vec());
    assert!(doc.drawing(999_999).is_none());
}

#[test]
fn external_references_draw_filename_strokes_without_loading_or_mutating() {
    let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/fixtures/xrefs");
    for file in ["attachment.dxf", "overlay.dxf", "missing.dxf", "nested.dxf"] {
        let doc = Document::open(root.join(file)).unwrap();
        let before = doc.snapshot();
        let drawing = shapes(&doc);
        assert!(
            drawing.iter().any(|i| matches!(i.shape, Shape::Text(_))),
            "{file}"
        );
        assert!(!lines(&drawing).is_empty(), "{file}");
        assert!(
            !drawing
                .iter()
                .any(|i| matches!(i.shape, Shape::Placeholder(_)))
        );
        assert!(doc.validate_roundtrip(&before).is_empty());
        assert_eq!(doc.cad().entities().count(), 1);
    }
}

#[test]
fn xref_filename_uses_both_path_separators_and_respects_layer_visibility() {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/fixtures/xrefs/attachment.dxf");
    let mut doc = Document::open(path).unwrap();
    let expected = shapes(&doc);
    for path in ["C:\\site\\child.dxf", "/site/child.dxf"] {
        doc.cad_mut()
            .block_records
            .get_mut("SITE")
            .unwrap()
            .xref_path = path.into();
        assert_eq!(shapes(&doc), expected);
    }
    let layer = doc.layer_by_name("0").unwrap().id();
    doc.set_layer_visible(layer, false).unwrap();
    assert!(shapes(&doc).is_empty());
}

#[test]
fn xref_marker_transforms_strokes_instead_of_replacing_them_with_a_box() {
    let mut local = Vec::new();
    xref_marker(
        "child.dwg",
        Vector3::new(0.0, 0.0, 0.0),
        &Transform::identity(),
        Color::Index(3),
        &mut local,
    );
    let t = Transform::from_scaling(Vector3::new(-2.0, 3.0, 1.0))
        .then(&Transform::from_rotation(
            Vector3::new(0.0, 0.0, 1.0),
            PI / 2.0,
        ))
        .then(&Transform::from_translation(Vector3::new(10.0, 20.0, 0.0)));
    let mut moved = Vec::new();
    xref_marker(
        "child.dwg",
        Vector3::new(0.0, 0.0, 0.0),
        &t,
        Color::Index(3),
        &mut moved,
    );
    let (a, b) = (lines(&local), lines(&moved));
    assert!(!a.is_empty());
    assert_eq!(a.len(), b.len());
    for ((a1, a2), (b1, b2)) in a.into_iter().zip(b) {
        for ((x, y), (xx, yy)) in [(a1, b1), (a2, b2)] {
            assert!((xx - (10.0 - 3.0 * y)).abs() < 1e-5);
            assert!((yy - (20.0 - 2.0 * x)).abs() < 1e-5);
        }
    }
    assert!(moved.iter().all(|i| i.color == Color::Index(3)));
}

#[test]
fn unloaded_and_pathless_xrefs_still_have_a_marker() {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/fixtures/xrefs/attachment.dxf");
    let mut doc = Document::open(path).unwrap();
    let expected = shapes(&doc);
    doc.cad_mut()
        .block_records
        .get_mut("SITE")
        .unwrap()
        .flags
        .is_xref_unloaded = true;
    assert_eq!(shapes(&doc), expected);
    doc.cad_mut()
        .block_records
        .get_mut("SITE")
        .unwrap()
        .xref_path
        .clear();
    assert!(
        !lines(&shapes(&doc)).is_empty(),
        "the block name is the fallback label"
    );
}

#[test]
fn xref_arrays_place_one_filename_at_each_instance() {
    let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/fixtures/xrefs/attachment.dxf");
    let mut doc = Document::open(path).unwrap();
    let id = doc.cad().entities().next().unwrap().common().handle;
    let EntityType::Insert(i) = doc.cad_mut().get_entity_mut(id).unwrap() else {
        panic!("expected INSERT")
    };
    i.row_count = 2;
    i.column_count = 3;
    i.row_spacing = 100.0;
    i.column_spacing = 100.0;
    let drawing = shapes(&doc);
    let bounds: Vec<_> = drawing
        .iter()
        .filter_map(|item| match item.shape {
            Shape::Text(b) => Some(b),
            _ => None,
        })
        .collect();
    assert_eq!(bounds.len(), 6);
    // The source's 30-degree rotation applies to array offsets, after scaling.
    assert!((bounds[1].min().x() - bounds[0].min().x() - 100.0 * (PI / 6.0).cos()).abs() < 1e-9);
    assert!((bounds[1].min().y() - bounds[0].min().y() - 50.0).abs() < 1e-9);
    assert!((bounds[3].min().x() - bounds[0].min().x() + 50.0).abs() < 1e-9);
}

// Seen in space (ADR 0030): what views from other directions project.

fn engine(entities: Vec<EntityType>) -> Document {
    let mut cad = acadrust::CadDocument::new();
    for e in entities {
        cad.add_entity(e).unwrap();
    }
    Document::from_engine(cad)
}

/// Every polyline in space of the whole drawing, in order.
fn in_space(doc: &Document) -> Vec<SpaceItem> {
    doc.space_drawing_all(&crate::Sight::default())
        .into_iter()
        .flat_map(|(_, items)| items)
        .collect()
}

/// A point's coordinates, rounded for comparison.
fn xyz(p: Point3) -> (f64, f64, f64) {
    let r = |v: f64| (v * 1e6).round() / 1e6 + 0.0;
    (r(p.x()), r(p.y()), r(p.z()))
}

fn v3(x: f64, y: f64, z: f64) -> Vector3 {
    Vector3::new(x, y, z)
}

#[test]
fn a_sloped_line_keeps_its_ends_in_space() {
    let doc = engine(vec![EntityType::Line(
        acadrust::entities::Line::from_points(v3(1.0, 2.0, 3.0), v3(4.0, 5.0, 6.0)),
    )]);
    let items = in_space(&doc);
    assert_eq!(items.len(), 1);
    let ends: Vec<_> = items[0].points().iter().map(|&p| xyz(p)).collect();
    assert_eq!(ends, [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]);
    assert_eq!(items[0].color, Color::Index(7));
    // In plan, as before.
    assert_eq!(lines(&shapes(&doc)), [((1.0, 2.0), (4.0, 5.0))]);
}

fn square(elevation: f64, normal_z: f64) -> EntityType {
    let mut square = LwPolyline::new();
    for (x, y) in [(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)] {
        square.add_point(Vector2::new(x, y));
    }
    square.is_closed = true;
    square.elevation = elevation;
    square.normal = v3(0.0, 0.0, normal_z);
    EntityType::LwPolyline(square)
}

#[test]
fn a_polyline_is_raised_to_its_elevation() {
    let up = in_space(&engine(vec![square(5.0, 1.0)]));
    assert_eq!(up.len(), 4, "its four sides");
    assert!(
        up.iter()
            .flat_map(|i| i.points().into_owned())
            .all(|p| xyz(p).2 == 5.0)
    );
    // Seen from below its OCS, the elevation runs down and X turns over
    // (ADR 0011 D3.3): drawn where it is, as in plan.
    let down = in_space(&engine(vec![square(5.0, -1.0)]));
    let points: Vec<_> = down
        .iter()
        .flat_map(|i| i.points().into_owned())
        .map(xyz)
        .collect();
    assert!(
        points.iter().all(|p| p.2 == -5.0 && p.0 <= 0.0),
        "{points:?}"
    );
    assert!(points.contains(&(-2.0, 2.0, -5.0)));
}

#[test]
fn a_circle_on_a_tilted_plane_is_drawn_where_it_lies() {
    // Normal +X: the OCS's X is world Y and its Y world Z, so its center
    // (0, 0, 7) is world (7, 0, 0).
    let mut circle = acadrust::entities::Circle::new();
    circle.center = v3(0.0, 0.0, 7.0);
    circle.radius = 2.0;
    circle.normal = v3(1.0, 0.0, 0.0);
    let doc = engine(vec![EntityType::Circle(circle)]);
    let items = in_space(&doc);
    assert_eq!(items.len(), 1);
    for p in items[0].points().iter() {
        let (x, y, z) = xyz(*p);
        assert!(
            x == 7.0 && ((y * y + z * z).sqrt() - 2.0).abs() < 1e-6,
            "{p:?}"
        );
    }
    // All the way round, not its box.
    let zs: Vec<f64> = items[0].points().iter().map(|&p| xyz(p).2).collect();
    assert!(
        zs.contains(&2.0) && zs.contains(&-2.0) && zs.len() > 64,
        "{zs:?}"
    );
    let first = items[0].points().first().map(|&p| xyz(p));
    assert_eq!(first, items[0].points().last().map(|&p| xyz(p)), "closed");
    // In plan, edge-on: a line on x = 7 from y -2 to 2, no longer its box
    // (2026-12-03).
    let plan = shapes(&doc);
    assert!(
        !plan
            .iter()
            .any(|i| matches!(i.shape, Shape::Placeholder(_)))
    );
    let ends: Vec<_> = lines(&plan).into_iter().flat_map(|(a, b)| [a, b]).collect();
    assert!(
        ends.iter().all(|&(x, y)| x == 7.0 && y.abs() <= 2.0),
        "{ends:?}"
    );
    assert!(ends.contains(&(7.0, 2.0)) && ends.contains(&(7.0, -2.0)));
}

#[test]
fn a_text_is_raised_with_its_letters_and_its_box() {
    let mut text = acadrust::entities::Text::new();
    text.value = "AB".into();
    text.height = 1.0;
    text.insertion_point = v3(0.0, 0.0, 4.0);
    let doc = engine(vec![EntityType::Text(text)]);
    let plan = shapes(&doc);
    let items = in_space(&doc);
    let strokes = plan
        .iter()
        .filter(|i| matches!(i.shape, Shape::Line(_)))
        .count();
    // First its box, which only picks it (as in plan), then its letters.
    assert!(items[0].text_box && items[0].points().len() == 5);
    assert!(
        strokes > 0 && items[1..].iter().all(|i| !i.text_box) && items.len() == strokes + 1,
        "{} {strokes}",
        items.len()
    );
    assert!(
        items
            .iter()
            .flat_map(|i| i.points().into_owned())
            .all(|p| xyz(p).2 == 4.0)
    );
}

#[test]
fn a_block_reference_places_its_contents_in_space() {
    // PUERTA's first line, (1,1)-(2,1) from base (1,1), inserted at
    // (10, 20, 30): (10, 20, 30)-(11, 20, 30).
    let doc = dxf(
        LAYERS,
        &[&door_block()],
        &[&[
            "0", "INSERT", "8", "0", "2", "PUERTA", "10", "10", "20", "20", "30", "30",
        ]],
    );
    let items = in_space(&doc);
    let ends: Vec<_> = items[0].points().iter().map(|&p| xyz(p)).collect();
    assert_eq!(ends, [(10.0, 20.0, 30.0), (11.0, 20.0, 30.0)]);
    assert_eq!(items.len(), 2);
}

#[test]
fn a_solid_is_drawn_in_space_by_its_edges() {
    // A box 2 × 4 × 10 around (0, 0, 5): from z 0 to 10.
    let sat = acadrust::entities::acis::primitives::build_box([0.0, 0.0, 5.0], 2.0, 4.0, 10.0);
    let doc = engine(vec![EntityType::Solid3D(
        acadrust::entities::Solid3D::from_sat(&sat.to_sat_string()),
    )]);
    let points: Vec<_> = in_space(&doc)
        .iter()
        .flat_map(|i| i.points().into_owned())
        .map(xyz)
        .collect();
    let extent = |axis: fn(&(f64, f64, f64)) -> f64| {
        let values: Vec<f64> = points.iter().map(axis).collect();
        let low = values.iter().copied().fold(f64::INFINITY, f64::min);
        let high = values.iter().copied().fold(f64::NEG_INFINITY, f64::max);
        (low, high)
    };
    assert_eq!(extent(|p| p.0), (-1.0, 1.0));
    assert_eq!(extent(|p| p.1), (-2.0, 2.0));
    assert_eq!(extent(|p| p.2), (0.0, 10.0));
}

#[test]
fn hidden_layers_draw_nothing_in_space_either() {
    let doc = dxf(
        LAYERS,
        &[],
        &[&[
            "0", "LINE", "8", "APAGADA", "10", "0", "20", "0", "30", "0", "11", "1", "21", "0",
            "31", "0",
        ]],
    );
    assert!(in_space(&doc).is_empty());
    let id = doc.drawing_all()[0].0;
    assert_eq!(doc.space_drawing(id), Some(vec![]));
    assert_eq!(doc.space_drawing(999_999), None);
}

#[test]
fn a_text_seen_from_below_lies_below() {
    // Normal down: its OCS elevation 4 is world z -4 (ADR 0011 D3.3).
    let mut text = acadrust::entities::Text::new();
    text.value = "A".into();
    text.height = 1.0;
    text.insertion_point = v3(0.0, 0.0, 4.0);
    text.normal = v3(0.0, 0.0, -1.0);
    let items = in_space(&engine(vec![EntityType::Text(text)]));
    assert!(!items.is_empty());
    assert!(
        items
            .iter()
            .flat_map(|i| i.points().into_owned())
            .all(|p| xyz(p).2 == -4.0)
    );
}

#[test]
fn an_arc_across_zero_degrees_keeps_its_side() {
    // From 270° to 90° counterclockwise: the right half, at z 3.
    let mut arc = acadrust::entities::Arc::new();
    arc.center = v3(0.0, 0.0, 3.0);
    arc.radius = 1.0;
    arc.start_angle = 1.5 * PI;
    arc.end_angle = 0.5 * PI;
    let items = in_space(&engine(vec![EntityType::Arc(arc)]));
    let points: Vec<_> = items[0].points().iter().map(|&p| xyz(p)).collect();
    assert_eq!(
        (points[0], *points.last().unwrap()),
        ((0.0, -1.0, 3.0), (0.0, 1.0, 3.0))
    );
    assert!(
        points.iter().all(|p| p.0 >= 0.0 && p.2 == 3.0),
        "{points:?}"
    );
}

#[test]
fn an_ellipse_is_drawn_at_its_height() {
    let mut ellipse = Ellipse::new();
    ellipse.center = v3(0.0, 0.0, 5.0);
    ellipse.major_axis = v3(2.0, 0.0, 0.0);
    ellipse.minor_axis_ratio = 0.5;
    let items = in_space(&engine(vec![EntityType::Ellipse(ellipse)]));
    assert_eq!(items.len(), 1);
    assert!(items[0].points().iter().all(|p| xyz(*p).2 == 5.0));
    assert!(items[0].points().iter().any(|p| xyz(*p).0 == 2.0));
}

#[test]
fn a_solid_in_a_block_is_placed_where_its_reference_puts_it() {
    // A box from z 0 to 10 around the origin, in a block placed at (100, 0).
    let sat = acadrust::entities::acis::primitives::build_box([0.0, 0.0, 5.0], 2.0, 4.0, 10.0);
    let mut cad = acadrust::CadDocument::new();
    let solid = cad
        .add_entity(EntityType::Solid3D(acadrust::entities::Solid3D::from_sat(
            &sat.to_sat_string(),
        )))
        .unwrap()
        .value();
    let mut doc = Document::from_engine(cad);
    doc.create_block("CAJA", p(0.0, 0.0), &[solid]).unwrap();
    let placed = doc.insert_block("CAJA", p(100.0, 0.0), 1.0, 0.0).unwrap();
    let points = doc.space_drawing(placed).unwrap();
    let xs: Vec<f64> = points
        .iter()
        .flat_map(|i| i.points().into_owned())
        .map(|q| xyz(q).0)
        .collect();
    assert!(xs.iter().all(|&x| (99.0..=101.0).contains(&x)), "{xs:?}");
}

// Wide and thick polylines (ADR 0038, ADR 0030 D1).

/// A lightweight polyline through `points`, straight, with `width`,
/// `thickness` and `elevation`, its normal `normal`.
fn wide_polyline(
    points: &[(f64, f64)],
    closed: bool,
    width: f64,
    thickness: f64,
    elevation: f64,
    normal: Vector3,
) -> EntityType {
    let mut pl = LwPolyline::new();
    for &(x, y) in points {
        pl.add_point_with_bulge(Vector2::new(x, y), 0.0);
    }
    pl.is_closed = closed;
    pl.constant_width = width;
    pl.thickness = thickness;
    pl.elevation = elevation;
    pl.normal = normal;
    EntityType::LwPolyline(pl)
}

fn triangles(items: &[DrawItem]) -> Vec<[Point2; 3]> {
    items
        .iter()
        .filter_map(|i| match i.shape {
            Shape::Triangle(t) => Some(t),
            _ => None,
        })
        .collect()
}

fn covered(triangles: &[[Point2; 3]], q: Point2) -> bool {
    triangles.iter().any(|&[a, b, c]| {
        let s = |u: Point2, w: Point2| (w - u).cross(q - u);
        let (d1, d2, d3) = (s(a, b), s(b, c), s(c, a));
        (d1 >= 0.0 && d2 >= 0.0 && d3 >= 0.0) || (d1 <= 0.0 && d2 <= 0.0 && d3 <= 0.0)
    })
}

#[test]
fn a_wide_polyline_draws_its_curves_and_the_band_they_cover() {
    let square = [(0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (0.0, 2.0)];
    let doc = engine(vec![wide_polyline(
        &square,
        true,
        0.5,
        0.0,
        0.0,
        v3(0.0, 0.0, 1.0),
    )]);
    let items = shapes(&doc);
    assert_eq!(
        lines(&items).len(),
        4,
        "its centerline, for snaps and highlight"
    );
    let t = triangles(&items);
    assert!(!t.is_empty());
    assert!(
        covered(&t, p(2.0, 0.2)) && covered(&t, p(-0.2, -0.2)),
        "the band, mitered"
    );
    assert!(!covered(&t, p(2.0, 1.0)) && !covered(&t, p(2.0, 0.3)));
    // Without width, the curves alone.
    let doc = engine(vec![wide_polyline(
        &square,
        true,
        0.0,
        0.0,
        0.0,
        v3(0.0, 0.0, 1.0),
    )]);
    assert!(triangles(&shapes(&doc)).is_empty());
}

#[test]
fn a_band_on_a_mirrored_plane_lies_where_its_curves_do() {
    // Seen from below, OCS x runs west: (4, 0) is world (-4, 0).
    let doc = engine(vec![wide_polyline(
        &[(0.0, 0.0), (4.0, 0.0)],
        false,
        1.0,
        0.0,
        0.0,
        v3(0.0, 0.0, -1.0),
    )]);
    let items = shapes(&doc);
    let t = triangles(&items);
    assert!(
        covered(&t, p(-2.0, 0.4)) && !covered(&t, p(2.0, 0.0)),
        "{t:?}"
    );
    let ends = lines(&items);
    assert_eq!(ends.len(), 1);
    assert!(
        ends[0].0.0.min(ends[0].1.0) < -3.9,
        "the curve is there too: {ends:?}"
    );
}

#[test]
fn a_thick_polyline_rises_in_space_and_its_band_stays_in_plan() {
    let square = [(0.0, 0.0), (4.0, 0.0), (4.0, 2.0), (0.0, 2.0)];
    let doc = engine(vec![wide_polyline(
        &square,
        true,
        0.5,
        3.0,
        1.0,
        v3(0.0, 0.0, 1.0),
    )]);
    let space = in_space(&doc);
    let at = |z: f64| {
        space
            .iter()
            .filter(|s| {
                s.points().len() == 2 && s.points().iter().all(|q| (q.z() - z).abs() < 1e-9)
            })
            .count()
    };
    assert_eq!(at(1.0), 4, "its sides at its elevation");
    assert_eq!(at(4.0), 4, "again, its thickness higher");
    let walls: Vec<_> = space
        .iter()
        .filter(|s| s.points().len() == 2 && (s.points()[0].z() - s.points()[1].z()).abs() > 1e-9)
        .map(|s| (xyz(s.points()[0]), xyz(s.points()[1])))
        .collect();
    assert_eq!(walls.len(), 4, "an edge up from each vertex");
    assert!(walls.contains(&((4.0, 2.0, 1.0), (4.0, 2.0, 4.0))));
    assert_eq!(space.len(), 12, "no fill in space: {}", space.len());
    // A negative thickness goes down; a mirrored plane's goes down too.
    for (thickness, normal) in [(-3.0, v3(0.0, 0.0, 1.0)), (3.0, v3(0.0, 0.0, -1.0))] {
        let doc = engine(vec![wide_polyline(
            &square, true, 0.0, thickness, 0.0, normal,
        )]);
        let lowest = in_space(&doc)
            .iter()
            .flat_map(|s| s.points().into_owned())
            .map(|q| q.z())
            .fold(f64::INFINITY, f64::min);
        assert!(
            (lowest + 3.0).abs() < 1e-9,
            "{thickness} {normal:?}: {lowest}"
        );
    }
    // No thickness, no walls.
    let doc = engine(vec![wide_polyline(
        &square,
        true,
        0.5,
        0.0,
        0.0,
        v3(0.0, 0.0, 1.0),
    )]);
    assert_eq!(in_space(&doc).len(), 4);
}

#[test]
fn an_ellipse_in_the_plan_draws_the_chords_it_always_drew() {
    // Upward and downward normals, a whole ellipse, a half, and an arc
    // past 2π: the exact shape's chords are those of the old segments,
    // which tilted ellipses still draw (ADR 0040).
    let ellipse = |normal_z: &'static str, start: &'static str, end: &'static str| {
        dxf(
            LAYERS,
            &[],
            &[&[
                "0", "ELLIPSE", "8", "0", "10", "3", "20", "-1", "30", "0", "11", "2", "21", "1",
                "31", "0", "210", "0", "220", "0", "230", normal_z, "40", "0.4", "41", start, "42",
                end,
            ]],
        )
    };
    let chords = |points: Vec<Point2>| {
        let mut c: Vec<[(f64, f64); 2]> = points
            .windows(2)
            .map(|w| {
                let r = |p: Point2| ((p.x() * 1e9).round() / 1e9, (p.y() * 1e9).round() / 1e9);
                let mut pair = [r(w[0]), r(w[1])];
                pair.sort_by(|a, b| a.partial_cmp(b).unwrap());
                pair
            })
            .collect();
        c.sort_by(|a, b| a.partial_cmp(b).unwrap());
        c
    };
    for normal in ["1", "-1"] {
        for (start, end) in [
            ("0", "6.283185307179586"),
            ("0", "3.141592653589793"),
            ("4.5", "1.2"),
        ] {
            let doc = ellipse(normal, start, end);
            let items = shapes(&doc);
            let [
                DrawItem {
                    shape: Shape::Ellipse(e),
                    ..
                },
            ] = items[..]
            else {
                panic!("one exact ellipse: {items:?}")
            };
            let raw = doc
                .cad()
                .entities()
                .find_map(|e| match e {
                    EntityType::Ellipse(el) => Some(el.clone()),
                    _ => None,
                })
                .unwrap();
            let old: Vec<Point2> = ellipse_points(&raw)
                .into_iter()
                .map(|v| Point2::new(v.x, v.y).unwrap())
                .collect();
            assert_eq!(
                chords(e.flatten()),
                chords(old),
                "normal {normal}, {start}..{end}"
            );
        }
    }
}

#[test]
fn an_ellipse_seen_from_below_turns_and_mirrors_where_it_is_drawn() {
    // Normal (0,0,-1), parameters 0.5 to 2: drawn clockwise from above.
    let doc_of = || {
        dxf(
            LAYERS,
            &[],
            &[&[
                "0", "ELLIPSE", "8", "0", "10", "3", "20", "-1", "30", "0", "11", "2", "21", "1",
                "31", "0", "210", "0", "220", "0", "230", "-1", "40", "0.4", "41", "0.5", "42",
                "2",
            ]],
        )
    };
    let only = |doc: &Document| -> (EntityId, arq_geometry::Ellipse) {
        let (id, items) = doc.drawing_all().into_iter().next().unwrap();
        let Shape::Ellipse(e) = items[0].shape else {
            panic!("{items:?}")
        };
        (id, e)
    };
    let axis = Line::new(p(0.0, 0.0), p(1.0, 2.0)).unwrap();
    for t in [
        arq_geometry::Transform2::rotation(p(1.0, 1.0), 0.9).unwrap(),
        arq_geometry::Transform2::mirror(axis),
    ] {
        let mut doc = doc_of();
        let (id, before) = only(&doc);
        let raw = doc.cad_mut().get_entity_mut(handle(id)).unwrap();
        crate::translate::transform_whole(raw, t);
        let (_, after) = only(&doc);
        for i in 0..=6 {
            let q =
                before.point_at_param(before.start_param() + before.sweep() * f64::from(i) / 6.0);
            assert!(after.distance_to(t.apply_point(q)) < 1e-9, "{t:?}");
        }
        assert!((after.sweep() - before.sweep()).abs() < 1e-12);
    }
}

/// A SPLINE entity's DXF codes: normal z `nz`, flags `flags`, degree,
/// knots, control points (x, y at height `z`) and weights (none, or one a
/// point).
fn spline_codes(
    nz: &str,
    flags: i32,
    degree: usize,
    knots: &[f64],
    points: &[(f64, f64)],
    z: f64,
    weights: &[f64],
) -> Vec<String> {
    let mut c: Vec<String> = ["0", "SPLINE", "8", "0", "210", "0", "220", "0", "230", nz]
        .into_iter()
        .map(String::from)
        .collect();
    let mut push = |code: &str, value: String| {
        c.push(code.to_owned());
        c.push(value);
    };
    push("70", flags.to_string());
    push("71", degree.to_string());
    push("72", knots.len().to_string());
    push("73", points.len().to_string());
    push("74", "0".to_owned());
    for k in knots {
        push("40", format!("{k:?}"));
    }
    for w in weights {
        push("41", format!("{w:?}"));
    }
    for (x, y) in points {
        push("10", format!("{x:?}"));
        push("20", format!("{y:?}"));
        push("30", format!("{z:?}"));
    }
    c
}

fn spline_doc(codes: &[String]) -> Document {
    let refs: Vec<&str> = codes.iter().map(String::as_str).collect();
    dxf(LAYERS, &[], &[&refs])
}

#[test]
fn a_spline_in_the_plan_draws_the_codecs_own_chords() {
    // Non-uniform cubic, closed, rational and seen from below: the exact
    // shape's chords are the codec's own segments, point for point (ADR
    // 0042), which splines out of the plan still draw.
    let points = [
        (0.0, 0.0),
        (1.0, 3.0),
        (3.5, 3.2),
        (4.0, 0.5),
        (6.0, -1.0),
        (7.3, 2.0),
    ];
    let cubic = [0.0, 0.0, 0.0, 0.0, 0.3, 0.45, 1.0, 1.0, 1.0, 1.0];
    let quadratic = [0.0, 0.0, 0.0, 0.25, 0.5, 0.75, 1.0, 1.0, 1.0];
    let cases = [
        spline_codes("1", 8, 3, &cubic, &points, 0.0, &[]),
        spline_codes("1", 9, 3, &cubic, &points, 2.5, &[]),
        spline_codes(
            "1",
            12,
            2,
            &quadratic,
            &points,
            0.0,
            &[1.0, 0.5, 2.0, 1.0, 0.7, 1.0],
        ),
        spline_codes("-1", 8, 3, &cubic, &points, -4.0, &[]),
    ];
    for codes in &cases {
        let doc = spline_doc(codes);
        let id = doc.entities()[0].id();
        let items = doc.drawing(id).unwrap();
        let [item] = &items[..] else {
            panic!("{items:?}")
        };
        let Shape::Spline(spline) = &item.shape else {
            panic!("{item:?}")
        };
        let ours: Vec<((f64, f64), (f64, f64))> = spline
            .flatten()
            .windows(2)
            .filter(|w| w[0] != w[1])
            .map(|w| ((w[0].x(), w[0].y()), (w[1].x(), w[1].y())))
            .collect();
        let e = doc.cad().get_entity(crate::translate::handle(id)).unwrap();
        let codecs: Vec<((f64, f64), (f64, f64))> = e
            .flatten()
            .into_iter()
            .filter_map(|part| match part {
                EntityType::Line(l) => Some(((l.start.x, l.start.y), (l.end.x, l.end.y))),
                _ => None,
            })
            .collect();
        assert!(!ours.is_empty());
        assert_eq!(ours, codecs, "bit for bit");
    }
}

#[test]
fn a_tilted_spline_is_drawn_as_the_codec_draws_it() {
    // Its control points at two heights: out of the plan, its old segments.
    let mut codes = spline_codes(
        "1",
        8,
        2,
        &[0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        &[(0.0, 0.0), (1.0, 2.0), (2.0, 0.0)],
        0.0,
        &[],
    );
    let last_z = codes.len() - 1;
    codes[last_z] = "3.0".to_owned();
    let doc = spline_doc(&codes);
    let items = doc.drawing(doc.entities()[0].id()).unwrap();
    assert!(items.len() > 1 && items.iter().all(|i| matches!(i.shape, Shape::Line(_))));
}

#[test]
fn a_spline_moved_whole_carries_its_fit_points_and_tangents() {
    let mut codes = spline_codes(
        "1",
        8,
        2,
        &[0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        &[(0.0, 0.0), (1.0, 2.0), (2.0, 0.0)],
        1.5,
        &[],
    );
    let fit_count = codes.iter().position(|c| c == "74").unwrap() + 1;
    codes[fit_count] = "2".to_owned();
    for (code, value) in [
        ("11", "0.0"),
        ("21", "0.0"),
        ("31", "1.5"),
        ("11", "2.0"),
        ("21", "0.0"),
        ("31", "1.5"),
        ("12", "1.0"),
        ("22", "1.0"),
        ("32", "0.0"),
        ("13", "1.0"),
        ("23", "-1.0"),
        ("33", "0.0"),
    ] {
        codes.push(code.to_owned());
        codes.push(value.to_owned());
    }
    let mut doc = spline_doc(&codes);
    let id = doc.entities()[0].id();
    let t = arq_geometry::Transform2::rotation(Point2::ORIGIN, std::f64::consts::FRAC_PI_2)
        .unwrap()
        .then(arq_geometry::Transform2::translation(
            arq_geometry::Vector2::new(10.0, 0.0).unwrap(),
        ));
    doc.transform_entity(id, t).unwrap();
    let EntityType::Spline(sp) = doc.cad().get_entity(crate::translate::handle(id)).unwrap() else {
        panic!()
    };
    let xy = |v: Vector3| {
        (
            (v.x * 1e9).round() / 1e9 + 0.0,
            (v.y * 1e9).round() / 1e9 + 0.0,
        )
    };
    assert_eq!(
        sp.fit_points.iter().map(|&v| xy(v)).collect::<Vec<_>>(),
        [(10.0, 0.0), (10.0, 2.0)]
    );
    assert!(sp.fit_points.iter().all(|v| v.z == 1.5), "at its height");
    assert_eq!(
        (xy(sp.begin_tangent), xy(sp.end_tangent)),
        ((-1.0, 1.0), (1.0, 1.0))
    );
}

#[test]
fn a_spline_our_geometry_refuses_is_drawn_by_the_codec_and_not_moved() {
    // In the plan, but its knots all one value: no span to draw.
    let codes = spline_codes(
        "1",
        8,
        2,
        &[0.0; 6],
        &[(0.0, 0.0), (1.0, 2.0), (2.0, 0.0)],
        0.0,
        &[],
    );
    let doc = spline_doc(&codes);
    let id = doc.entities()[0].id();
    let items = doc.drawing(id).unwrap();
    assert!(
        items.iter().all(|i| !matches!(i.shape, Shape::Spline(_))),
        "{items:?}"
    );
    assert!(!doc.entity(id).unwrap().is_transformable());
}

#[test]
fn layers_are_matched_in_any_case_from_one_entity_to_the_next() {
    // A line on each layer named, one unit apart, colored by layer. The
    // layers change from each line to the next and come back, so a style
    // kept from the line before is never taken for another layer's.
    let named = [
        "muros", "apagada", "Muros", "0", "MUROS", "área", "Nueva", "muros",
    ];
    let x = ["0", "1", "2", "3", "4", "5", "6", "7"];
    let entities: Vec<Vec<&str>> = named
        .iter()
        .zip(x)
        .map(|(&layer, x)| {
            vec![
                "0", "LINE", "8", layer, "10", x, "20", "0", "30", "0", "11", x, "21", "1", "31",
                "0",
            ]
        })
        .collect();
    let refs: Vec<&[&str]> = entities.iter().map(Vec::as_slice).collect();
    let mut layers = LAYERS.to_vec();
    layers.push(("ÁREA", 0, 3)); // matched by its Unicode upper case
    let doc = dxf(&layers, &[], &refs);
    let drawn: Vec<(f64, Color)> = shapes(&doc)
        .iter()
        .filter_map(|i| match i.shape {
            Shape::Line(l) => Some((l.start().x(), i.color)),
            _ => None,
        })
        .collect();
    let index = Color::Index;
    assert_eq!(
        drawn,
        [
            (0.0, index(1)), // muros: MUROS's red
            (2.0, index(1)), // Muros; apagada (x = 1) is off
            (3.0, index(7)),
            (4.0, index(1)),
            (5.0, index(3)), // área: ÁREA
            (6.0, index(7)), // not in the table: shown, color 7
            (7.0, index(1)),
        ]
    );
}

#[test]
fn a_blocks_contents_are_drawn_each_by_its_own_transparency() {
    // Block VIDRIO: five lines one unit apart, transparency (440) ByBlock,
    // ByLayer on MUROS, 30 %, 95 % and ByLayer on layer 0; inserted at 60 %
    // on layer 0. The codes keep the opacity in the low byte.
    let line = |y: &'static str, layer: &'static str, code: Option<&'static str>| {
        let mut entity = vec!["0", "LINE", "8", layer];
        if let Some(code) = code {
            entity.extend(["440", code]);
        }
        entity.extend(["10", "0", "20", y, "30", "0", "11", "5", "21", y, "31", "0"]);
        entity
    };
    let mut block = vec![
        "0", "BLOCK", "8", "0", "2", "VIDRIO", "70", "0", "10", "0", "20", "0", "30", "0", "3",
        "VIDRIO",
    ];
    block.extend(line("0", "0", Some("16777216"))); // ByBlock
    block.extend(line("1", "MUROS", None)); // ByLayer
    block.extend(line("2", "0", Some("33554610"))); // opacity 178: 30 %
    block.extend(line("3", "0", Some("33554444"))); // opacity 12: 95 %
    block.extend(line("4", "0", None));
    block.extend(["0", "ENDBLK", "8", "0"]);
    let insert = [
        "0", "INSERT", "8", "0", "440", "33554534", "2", "VIDRIO", "10", "0", "20", "0", "30", "0",
    ];
    let mut doc = dxf(LAYERS, &[&block], &[&insert]);
    let muros = doc
        .layers()
        .into_iter()
        .find(|l| l.name() == "MUROS")
        .unwrap();
    doc.set_layer_transparency(muros.id(), 40).unwrap();
    let muros = doc.layer(muros.id()).unwrap();
    assert_eq!(muros.drawn_transparency(), Transparency::from_percent(40));

    let by_row: Vec<_> = shapes(&doc)
        .iter()
        .filter_map(|item| match item.shape {
            Shape::Line(l) => Some((
                l.start().y().round() as i32,
                item.linetype
                    .as_ref()
                    .map(|style| style.transparency.percent()),
            )),
            _ => None,
        })
        .collect();
    assert_eq!(
        by_row,
        [
            (0, Some(60)), // ByBlock: the insert's
            (1, Some(40)), // ByLayer: MUROS's
            (2, Some(30)),
            (3, Some(90)), // over 90 %: drawn at 90 %
            (4, Some(0)),  // ByLayer on 0: the insert's layer 0, opaque
        ]
    );
    // The insert itself, at the top level, as the document gives it.
    let own: Vec<_> = doc
        .styles_in(crate::Space::Model)
        .map(|s| s.transparency)
        .collect();
    assert_eq!(
        own,
        [TransparencySetting::Own(Transparency::from_percent(60))]
    );
}

#[test]
fn a_blocks_contents_are_drawn_each_by_its_own_lineweight() {
    // Block GROSOR: four lines one unit apart, lineweight (370) ByBlock,
    // ByLayer on MUROS, 0.35 mm and Default; inserted at 0.70 mm.
    let line = |y: &'static str, layer: &'static str, weight: &'static str| -> Vec<&'static str> {
        vec![
            "0", "LINE", "8", layer, "370", weight, "10", "0", "20", y, "30", "0", "11", "5", "21",
            y, "31", "0",
        ]
    };
    let mut block = vec![
        "0", "BLOCK", "8", "0", "2", "GROSOR", "70", "0", "10", "0", "20", "0", "30", "0", "3",
        "GROSOR",
    ];
    block.extend(line("0", "0", "-2"));
    block.extend(line("1", "MUROS", "-1"));
    block.extend(line("2", "0", "35"));
    block.extend(line("3", "0", "-3"));
    block.extend(["0", "ENDBLK", "8", "0"]);
    let insert = [
        "0", "INSERT", "8", "0", "370", "70", "2", "GROSOR", "10", "0", "20", "0", "30", "0",
    ];
    let mut doc = dxf(LAYERS, &[&block], &[&insert]);
    let muros = doc
        .layers()
        .into_iter()
        .find(|l| l.name() == "MUROS")
        .unwrap();
    doc.set_layer_lineweight(muros.id(), "0.50 mm").unwrap();

    let by_row: Vec<_> = shapes(&doc)
        .iter()
        .filter_map(|item| match item.shape {
            Shape::Line(l) => Some((
                l.start().y().round() as i32,
                item.linetype.as_ref().map(|style| style.lineweight),
            )),
            _ => None,
        })
        .collect();
    assert_eq!(
        by_row,
        [
            (0, Some(Lineweight::Hundredths(70))), // ByBlock: the insert's
            (1, Some(Lineweight::Hundredths(50))), // ByLayer: MUROS's
            (2, Some(Lineweight::Hundredths(35))),
            (3, Some(Lineweight::Default)),
        ]
    );
    // The insert itself, at the top level, as the document gives it.
    let own: Vec<_> = doc
        .styles_in(crate::Space::Model)
        .map(|s| s.lineweight)
        .collect();
    assert_eq!(own, [LineweightSetting::Hundredths(70)]);
}

#[test]
fn a_plain_block_keeping_the_file_it_came_from_is_drawn_as_its_block() {
    // Autodesk's DesignCenter blocks keep the file they were made from in
    // the reference path, their flags plain: "Bathtub" in
    // blocks_and_tables_-_metric.dwg holds "BATH_TUB_36X60". It was drawn
    // as a reference to that file, its name in big letters and no tub
    // (found 2026-11-29); AutoCAD tells a reference by its flags only.
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    let plan = crate::entity::PlanGeometry::new(
        arq_geometry::Line::new(p(0.0, 0.0), p(4.0, 0.0))
            .unwrap()
            .into(),
    );
    let edge = doc.add_entity(plan, layer).unwrap();
    doc.create_block("TUB", p(0.0, 0.0), &[edge]).unwrap();
    doc.insert_block("TUB", p(10.0, 0.0), 1.0, PI).unwrap();
    doc.cad_mut()
        .block_records
        .get_mut("TUB")
        .unwrap()
        .xref_path = "BATH_TUB_36X60".into();
    let drawing = shapes(&doc);
    assert!(
        !drawing.iter().any(|i| matches!(i.shape, Shape::Text(_))),
        "no filename marker"
    );
    assert_eq!(
        lines(&drawing),
        [((0.0, 0.0), (4.0, 0.0)), ((10.0, 0.0), (6.0, 0.0))],
        "the edge left in the model, and the tub, turned round"
    );
    assert!(
        doc.block_names().contains(&"TUB".to_owned()),
        "INSERT offers it"
    );
}

/// What the plan draws for `e` alone.
fn plan_of_one(e: EntityType) -> Vec<DrawItem> {
    let mut cad = acadrust::CadDocument::new();
    cad.add_entity(e).unwrap();
    shapes(&Document::from_engine(cad))
}

#[test]
fn a_polyline_on_a_vertical_plane_is_seen_edge_on() {
    // In the condominium sample a closed polyline with an arc stands on the
    // plane x = 289.5; its arc was drawn as a box (found 2026-11-28). Seen
    // from above, as AutoCAD shows it, it is a line along y.
    let mut poly = LwPolyline::new();
    for (x, y, bulge) in [
        (-3825.0, 55.0, 0.0),
        (-3897.0, 55.0, 0.0),
        (-3897.0, 190.0, -0.176),
        (-3825.0, 190.0, 0.0),
    ] {
        poly.add_point_with_bulge(Vector2::new(x, y), bulge);
    }
    poly.is_closed = true;
    poly.normal = Vector3::new(-1.0, 0.0, 0.0);
    poly.elevation = -289.5;
    let drawing = plan_of_one(EntityType::LwPolyline(poly));
    assert!(
        !drawing
            .iter()
            .any(|i| matches!(i.shape, Shape::Placeholder(_))),
        "no box"
    );
    let ends: Vec<_> = lines(&drawing)
        .into_iter()
        .flat_map(|(a, b)| [a, b])
        .collect();
    assert!(!ends.is_empty(), "the arc is drawn");
    assert!(
        ends.iter().all(|&(x, _)| (x - 289.5).abs() < 1e-6),
        "all on the plane, edge-on: {ends:?}"
    );
    // The plane's x axis runs along -y, its y axis up: the arc bulges up,
    // unseen from above, and the polyline spans y 3825 to 3897.
    let ys = ends.iter().map(|&(_, y)| y);
    let (low, high) = ys.fold((f64::MAX, f64::MIN), |(l, h), y| (l.min(y), h.max(y)));
    assert!(
        (low - 3825.0).abs() < 1e-6 && (high - 3897.0).abs() < 1e-6,
        "{low} {high}"
    );
}

#[test]
fn a_circle_on_a_tilted_plane_is_seen_from_above_as_its_projection() {
    let mut circle = acadrust::entities::Circle::new();
    let s = std::f64::consts::FRAC_1_SQRT_2;
    circle.normal = Vector3::new(s, 0.0, s);
    circle.radius = 2.0;
    let drawing = plan_of_one(EntityType::Circle(circle));
    assert!(
        !drawing
            .iter()
            .any(|i| matches!(i.shape, Shape::Placeholder(_)))
    );
    let ends: Vec<_> = lines(&drawing)
        .into_iter()
        .flat_map(|(a, b)| [a, b])
        .collect();
    // Tilted 45° about y: x shrinks by cos 45°, y keeps the radius.
    let max = |f: fn(&(f64, f64)) -> f64| ends.iter().map(f).fold(0.0, f64::max);
    assert!((max(|p| p.0.abs()) - 2.0 * s).abs() < 1e-3, "{ends:?}");
    assert!((max(|p| p.1.abs()) - 2.0).abs() < 1e-3);
}

// Thickness in the 3D views (ADR 0030 D1): lines, arcs, circles and
// points drawn again that far along their normal, an edge up from their
// ends; the plan unchanged.

/// Each path in space as rounded points.
fn paths(doc: &Document) -> Vec<Vec<(f64, f64, f64)>> {
    in_space(doc)
        .iter()
        .map(|item| item.points().iter().map(|&p| xyz(p)).collect())
        .collect()
}

#[test]
fn a_line_with_thickness_is_a_wall_in_space() {
    let mut line = acadrust::entities::Line::from_points(v3(0.0, 0.0, 1.0), v3(4.0, 0.0, 1.0));
    line.thickness = 3.0;
    let flat = engine(vec![EntityType::Line(
        acadrust::entities::Line::from_points(v3(0.0, 0.0, 1.0), v3(4.0, 0.0, 1.0)),
    )]);
    let doc = engine(vec![EntityType::Line(line)]);
    assert_eq!(
        paths(&doc),
        [
            vec![(0.0, 0.0, 1.0), (4.0, 0.0, 1.0)],
            vec![(0.0, 0.0, 4.0), (4.0, 0.0, 4.0)],
            vec![(0.0, 0.0, 1.0), (0.0, 0.0, 4.0)],
            vec![(4.0, 0.0, 1.0), (4.0, 0.0, 4.0)],
        ]
    );
    assert_eq!(shapes(&doc), shapes(&flat), "the plan is unchanged");
}

#[test]
fn a_negative_thickness_or_a_normal_down_goes_down() {
    for (normal, thickness) in [(v3(0.0, 0.0, 1.0), -2.0), (v3(0.0, 0.0, -1.0), 2.0)] {
        let mut line = acadrust::entities::Line::from_points(v3(0.0, 0.0, 0.0), v3(1.0, 0.0, 0.0));
        line.thickness = thickness;
        line.normal = normal;
        let top = paths(&engine(vec![EntityType::Line(line)]))[1].clone();
        assert_eq!(top, [(0.0, 0.0, -2.0), (1.0, 0.0, -2.0)], "{normal:?}");
    }
}

#[test]
fn an_arc_with_thickness_has_edges_up_from_its_ends() {
    let mut arc = acadrust::entities::Arc::new();
    arc.radius = 2.0;
    arc.start_angle = 0.0;
    arc.end_angle = PI / 2.0;
    arc.thickness = 5.0;
    let all = paths(&engine(vec![EntityType::Arc(arc)]));
    assert_eq!(all.len(), 4, "the arc, its copy above and two edges");
    assert!(all[1].iter().all(|p| p.2 == 5.0));
    assert_eq!(all[2], [(2.0, 0.0, 0.0), (2.0, 0.0, 5.0)]);
    assert_eq!(all[3], [(0.0, 2.0, 0.0), (0.0, 2.0, 5.0)]);
}

#[test]
fn a_circle_with_thickness_is_a_cylinder_with_isolines_edges() {
    let mut circle = acadrust::entities::Circle::new();
    circle.radius = 1.0;
    circle.thickness = 2.0;
    let all = paths(&engine(vec![EntityType::Circle(circle)]));
    // ISOLINES 4 in a new drawing: the circle, its copy and four edges.
    assert_eq!(all.len(), 6);
    assert!(all[1].iter().all(|p| p.2 == 2.0));
    let edges: Vec<_> = all[2..].iter().map(|e| (e[0], e[1])).collect();
    assert_eq!(
        edges,
        [
            ((1.0, 0.0, 0.0), (1.0, 0.0, 2.0)),
            ((0.0, 1.0, 0.0), (0.0, 1.0, 2.0)),
            ((-1.0, 0.0, 0.0), (-1.0, 0.0, 2.0)),
            ((0.0, -1.0, 0.0), (0.0, -1.0, 2.0)),
        ]
    );
}

#[test]
fn a_point_with_thickness_is_a_line_up_from_it() {
    let mut point = acadrust::entities::Point::new();
    point.location = v3(3.0, 4.0, 1.0);
    point.thickness = 2.5;
    assert_eq!(
        paths(&engine(vec![EntityType::Point(point)])),
        [vec![(3.0, 4.0, 1.0), (3.0, 4.0, 3.5)]]
    );
}

#[test]
fn a_text_with_thickness_rises_letter_by_letter() {
    // "L" at height 4, 2 thick: its strokes at 4 and again at 6, an edge
    // up from each end of a stroke, a corner shared by two strokes once;
    // its box stays at 4. Down for a text seen from below.
    let text = |thickness: f64, normal: Vector3| {
        let mut t = acadrust::entities::Text::new();
        t.value = "L".into();
        t.height = 1.0;
        t.insertion_point = v3(0.0, 0.0, 4.0);
        t.thickness = thickness;
        t.normal = normal;
        EntityType::Text(t)
    };
    let flat = in_space(&engine(vec![text(0.0, v3(0.0, 0.0, 1.0))]));
    let items = in_space(&engine(vec![text(2.0, v3(0.0, 0.0, 1.0))]));
    let strokes = &flat[1..];
    let ends: std::collections::HashSet<_> = strokes
        .iter()
        .flat_map(|s| [s.points()[0], *s.points().last().unwrap()])
        .map(|p| (p.x().to_bits(), p.y().to_bits(), p.z().to_bits()))
        .collect();
    assert!(!strokes.is_empty());
    assert_eq!(items.len(), flat.len() + strokes.len() + ends.len());
    assert!(items[0].text_box && items[0].points().iter().all(|p| xyz(*p).2 == 4.0));
    let tops = &items[flat.len()..flat.len() + strokes.len()];
    for (top, low) in tops.iter().zip(strokes) {
        let lifted: Vec<_> = low
            .points()
            .iter()
            .map(|&p| (xyz(p).0, xyz(p).1, 6.0))
            .collect();
        assert_eq!(
            top.points().iter().map(|&p| xyz(p)).collect::<Vec<_>>(),
            lifted
        );
    }
    let edges = &items[flat.len() + strokes.len()..];
    assert!(
        edges
            .iter()
            .all(|e| xyz(e.points()[0]).2 == 4.0 && xyz(e.points()[1]).2 == 6.0)
    );
    // Seen from below, a thickness goes down.
    let below = in_space(&engine(vec![text(2.0, v3(0.0, 0.0, -1.0))]));
    let lowest = below
        .iter()
        .flat_map(|i| i.points().into_owned())
        .map(|p| xyz(p).2)
        .fold(f64::INFINITY, f64::min);
    assert!(lowest < xyz(below[1].points()[0]).2, "{lowest}");
}

#[test]
fn circles_arcs_and_ellipses_stay_exact_in_space() {
    // Each kept as the curve it is, never as segments, wherever it lies:
    // a tilted circle with its top, an arc, an ellipse, a polyline's arc.
    let conic = |item: &SpaceItem| match &item.path {
        SpacePath::Conic(c) => **c,
        other => panic!("not exact: {other:?}"),
    };
    let mut circle = acadrust::entities::Circle::new();
    circle.center = v3(0.0, 0.0, 7.0);
    circle.radius = 2.0;
    circle.normal = v3(1.0, 0.0, 0.0);
    circle.thickness = 3.0;
    let items = in_space(&engine(vec![EntityType::Circle(circle)]));
    assert_eq!(items.len(), 2 + 4, "the circle, its top and four edges");
    let (low, high) = (conic(&items[0]), conic(&items[1]));
    assert_eq!(xyz(low.center), (7.0, 0.0, 0.0));
    assert_eq!(xyz(high.center), (10.0, 0.0, 0.0));
    for k in 0..16 {
        let q = low.point_at(k as f64);
        let (x, y, z) = (q.x(), q.y(), q.z());
        assert!((x - 7.0).abs() < 1e-12 && ((y * y + z * z).sqrt() - 2.0).abs() < 1e-9);
    }
    assert!(
        items[2..]
            .iter()
            .all(|i| matches!(&i.path, SpacePath::Points(p) if p.len() == 2))
    );

    let mut arc = acadrust::entities::Arc::new();
    arc.radius = 2.0;
    arc.start_angle = 0.0;
    arc.end_angle = PI / 2.0;
    let items = in_space(&engine(vec![EntityType::Arc(arc)]));
    let a = conic(&items[0]);
    assert_eq!(xyz(a.point_at(a.start)), (2.0, 0.0, 0.0));
    assert_eq!(xyz(a.point_at(a.start + a.sweep)), (0.0, 2.0, 0.0));

    let mut ellipse = Ellipse::new();
    ellipse.center = v3(1.0, 1.0, 4.0);
    ellipse.major_axis = v3(3.0, 0.0, 0.0);
    ellipse.minor_axis_ratio = 0.5;
    let items = in_space(&engine(vec![EntityType::Ellipse(ellipse)]));
    let e = conic(&items[0]);
    assert_eq!(xyz(e.point_at(0.0)), (4.0, 1.0, 4.0));
    assert_eq!(xyz(e.point_at(PI / 2.0)), (1.0, 2.5, 4.0));
    assert!((e.sweep - TAU).abs() < 1e-12);

    // A polyline's arc segment, raised with the polyline and its wall.
    let mut pl = LwPolyline::new();
    pl.add_point_with_bulge(Vector2::new(0.0, 0.0), 1.0);
    pl.add_point_with_bulge(Vector2::new(2.0, 0.0), 0.0);
    pl.elevation = 1.0;
    pl.thickness = 2.0;
    let items = in_space(&engine(vec![EntityType::LwPolyline(pl)]));
    let raised: Vec<_> = items
        .iter()
        .filter(|i| matches!(i.path, SpacePath::Conic(_)))
        .map(conic)
        .collect();

    assert_eq!(raised.len(), 2, "the arc and its copy above");
    assert_eq!(xyz(raised[0].center), (1.0, 0.0, 1.0));
    assert_eq!(xyz(raised[1].center), (1.0, 0.0, 3.0));
    // Where points are wanted, as many as it was drawn with before.
    assert_eq!(items[0].points().len(), 65);
}

#[test]
fn plan_curves_raised_into_space_stay_exact() {
    // What reaches space by its plan shapes (a hatch's edges, a
    // dimension's arcs): raised to its height as the curve it is.
    let raise = |shape: Shape| {
        let item = DrawItem {
            shape,
            color: Color::Index(1),
            linetype: None,
            run: None,
        };
        match raised(item, 4.0).map(|i| i.path) {
            Some(SpacePath::Conic(c)) => *c,
            other => panic!("not exact: {other:?}"),
        }
    };
    let ends = |c: &SpaceConic| (xyz(c.point_at(c.start)), xyz(c.point_at(c.start + c.sweep)));
    let arc = arq_geometry::Arc::new(p(1.0, 1.0), 2.0, 0.0, PI / 2.0).unwrap();
    let a = raise(Shape::Arc(arc));
    assert_eq!(ends(&a), ((3.0, 1.0, 4.0), (1.0, 3.0, 4.0)));
    let circle = Circle::new(p(1.0, 1.0), 2.0).unwrap();
    let c = raise(Shape::Circle(circle));
    assert_eq!(xyz(c.center), (1.0, 1.0, 4.0));
    assert!((c.sweep - TAU).abs() < 1e-12);
    let ellipse = arq_geometry::Ellipse::new(
        p(0.0, 0.0),
        arq_geometry::Vector2::new(0.0, 3.0).unwrap(),
        0.5,
        0.0,
        PI,
    )
    .unwrap();
    let e = raise(Shape::Ellipse(ellipse));
    assert_eq!(ends(&e), ((0.0, 3.0, 4.0), (0.0, -3.0, 4.0)));
    assert_eq!(xyz(e.point_at(e.start + e.sweep / 2.0)), (-1.5, 0.0, 4.0));
}

#[test]
fn a_polyline_with_plinegen_is_one_run_for_its_linetype() {
    // An L of 3 and 4 with an arc of a quarter turn, radius 1, at its end.
    let polyline = |plinegen: bool| {
        let mut pl = LwPolyline::new();
        pl.add_point_with_bulge(Vector2::new(0.0, 0.0), 0.0);
        pl.add_point_with_bulge(Vector2::new(3.0, 0.0), 0.0);
        pl.add_point_with_bulge(Vector2::new(3.0, 4.0), (std::f64::consts::PI / 8.0).tan());
        pl.add_point_with_bulge(Vector2::new(2.0, 5.0), 0.0);
        pl.plinegen = plinegen;
        plan_of_one(EntityType::LwPolyline(pl))
    };
    // Without PLINEGEN, AutoCAD's default, each segment its own.
    assert!(polyline(false).iter().all(|i| i.run.is_none()));
    let whole = polyline(true);
    let length = 7.0 + std::f64::consts::FRAC_PI_2;
    let runs: Vec<_> = whole
        .iter()
        .filter(|i| !matches!(i.shape, Shape::Triangle(_)))
        .map(|i| {
            i.run
                .as_deref()
                .map(|r| ((r.from * 1e9).round() / 1e9, r.length))
        })
        .collect();
    assert_eq!(
        runs,
        [
            Some((0.0, length)),
            Some((3.0, length)),
            Some((7.0, length))
        ]
    );
}
