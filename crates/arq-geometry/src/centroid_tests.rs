use super::*;
use std::f64::consts::{FRAC_1_SQRT_2, PI};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn close(a: Point2, b: Point2, tol: f64) {
    assert!(a.distance_to(b) <= tol, "{a:?} is not {b:?}");
}

#[test]
fn a_rectangle_s_center_is_its_middle_either_way_round() {
    let corners = [p(0.0, 0.0), p(4.0, 0.0), p(4.0, 2.0), p(0.0, 2.0)];
    let ccw: Vec<_> = corners.iter().map(|&c| (c, 0.0)).collect();
    let cw: Vec<_> = corners.iter().rev().map(|&c| (c, 0.0)).collect();
    close(polyline_centroid(&ccw).unwrap(), p(2.0, 1.0), 1e-12);
    close(polyline_centroid(&cw).unwrap(), p(2.0, 1.0), 1e-12);
}

#[test]
fn far_from_the_origin_it_keeps_its_precision() {
    let (x, y) = (5.0e6, -3.0e6);
    let corners = [p(x, y), p(x + 3.0, y), p(x + 3.0, y + 1.0), p(x, y + 1.0)];
    let path: Vec<_> = corners.iter().map(|&c| (c, 0.0)).collect();
    close(polyline_centroid(&path).unwrap(), p(x + 1.5, y + 0.5), 1e-9);
}

#[test]
fn an_l_shape_s_center_weighs_its_parts() {
    // Two rectangles, 4×1 and 1×3: areas 4 and 3.
    let path: Vec<_> = [
        p(0.0, 0.0),
        p(4.0, 0.0),
        p(4.0, 1.0),
        p(1.0, 1.0),
        p(1.0, 4.0),
        p(0.0, 4.0),
    ]
    .into_iter()
    .map(|c| (c, 0.0))
    .collect();
    let x = (4.0 * 2.0 + 3.0 * 0.5) / 7.0;
    let y = (4.0 * 0.5 + 3.0 * 2.5) / 7.0;
    close(polyline_centroid(&path).unwrap(), p(x, y), 1e-12);
}

#[test]
fn a_circle_of_two_half_arcs_is_centered() {
    for bulge in [1.0, -1.0] {
        let path = [(p(10.0, 5.0), bulge), (p(14.0, 5.0), bulge)];
        close(polyline_centroid(&path).unwrap(), p(12.0, 5.0), 1e-12);
    }
}

#[test]
fn a_half_disc_s_center_is_four_r_over_three_pi_from_its_diameter() {
    // From (-r, 0) to (r, 0) straight, then back over the top: the arc from
    // (r, 0) to (-r, 0) counterclockwise, bulge 1.
    let r = 3.0;
    let path = [(p(-r, 0.0), 0.0), (p(r, 0.0), 1.0)];
    close(
        polyline_centroid(&path).unwrap(),
        p(0.0, 4.0 * r / (3.0 * PI)),
        1e-12,
    );
}

#[test]
fn an_arc_bitten_in_takes_its_area_away() {
    // A 4×4 square whose top edge bows in, a half disc of radius 2 taken
    // out: the bulge from (4, 4) to (0, 4) negative.
    let path = [
        (p(0.0, 0.0), 0.0),
        (p(4.0, 0.0), 0.0),
        (p(4.0, 4.0), -1.0),
        (p(0.0, 4.0), 0.0),
    ];
    let (square, half) = (16.0, PI * 2.0);
    let y = (square * 2.0 - half * (4.0 - 8.0 / (3.0 * PI))) / (square - half);
    close(polyline_centroid(&path).unwrap(), p(2.0, y), 1e-12);
}

#[test]
fn a_shallow_arc_counts_without_cancelling() {
    // A bulge of 1e-4: its segment barely adds, its sum stays finite.
    let path = [
        (p(0.0, 0.0), 1e-4),
        (p(2.0, 0.0), 0.0),
        (p(2.0, 2.0), 0.0),
        (p(0.0, 2.0), 0.0),
    ];
    let c = polyline_centroid(&path).unwrap();
    assert!((c.x() - 1.0).abs() < 1e-12, "{c:?}");
    assert!(
        c.y() < 1.0 && c.y() > 0.999,
        "the bump below pulls it down: {c:?}"
    );
}

#[test]
fn what_encloses_nothing_has_no_center() {
    assert_eq!(polyline_centroid(&[]), None);
    let line = [(p(0.0, 0.0), 0.0), (p(1.0, 1.0), 0.0), (p(2.0, 2.0), 0.0)];
    assert_eq!(polyline_centroid(&line), None);
    // A figure of eight cancels itself.
    let eight = [
        (p(0.0, 0.0), 0.0),
        (p(1.0, 1.0), 0.0),
        (p(1.0, 0.0), 0.0),
        (p(0.0, 1.0), 0.0),
    ];
    assert_eq!(polyline_centroid(&eight), None);
}

#[test]
fn a_spline_of_degree_one_is_its_polygon() {
    let corners = vec![
        p(1.0, 1.0),
        p(5.0, 1.0),
        p(5.0, 3.0),
        p(1.0, 3.0),
        p(1.0, 1.0),
    ];
    let knots = vec![0.0, 0.0, 1.0, 2.0, 3.0, 4.0, 4.0];
    let s = Spline::new(1, corners, Vec::new(), knots, true).unwrap();
    close(s.centroid().unwrap(), p(3.0, 2.0), 1e-12);
}

#[test]
fn a_rational_circle_is_centered() {
    // The nine-point NURBS circle of radius 2 about (7, -3).
    let (cx, cy, r) = (7.0, -3.0, 2.0);
    let offsets = [
        (1.0, 0.0),
        (1.0, 1.0),
        (0.0, 1.0),
        (-1.0, 1.0),
        (-1.0, 0.0),
        (-1.0, -1.0),
        (0.0, -1.0),
        (1.0, -1.0),
        (1.0, 0.0),
    ];
    let points = offsets
        .iter()
        .map(|&(x, y)| p(cx + r * x, cy + r * y))
        .collect();
    let weights = (0..9)
        .map(|i| if i % 2 == 0 { 1.0 } else { FRAC_1_SQRT_2 })
        .collect();
    let knots = vec![0.0, 0.0, 0.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0, 4.0, 4.0, 4.0];
    let s = Spline::new(2, points, weights, knots, true).unwrap();
    close(s.centroid().unwrap(), p(cx, cy), 1e-12);
}

#[test]
fn a_cubic_spline_s_center_is_its_outline_s() {
    // A closed clamped cubic, lopsided; its drawn outline's centroid, with
    // many points, is close to the exact one.
    let points = vec![
        p(0.0, 0.0),
        p(6.0, -1.0),
        p(7.0, 4.0),
        p(2.0, 5.0),
        p(-2.0, 2.0),
        p(0.0, 0.0),
    ];
    let knots = vec![0.0, 0.0, 0.0, 0.0, 1.0, 2.0, 3.0, 3.0, 3.0, 3.0];
    let s = Spline::new(3, points, Vec::new(), knots, true).unwrap();
    let (a, b) = s.domain();
    let n = 20_000;
    let outline: Vec<_> = (0..n)
        .map(|i| (s.point_at(a + (b - a) * f64::from(i) / f64::from(n)), 0.0))
        .collect();
    close(
        s.centroid().unwrap(),
        polyline_centroid(&outline).unwrap(),
        1e-6,
    );
}
