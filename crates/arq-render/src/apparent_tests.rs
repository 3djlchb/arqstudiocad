use std::f64::consts::{PI, TAU};

use super::*;

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

/// An arc drawn as the views draw one: 128 chords a turn, at least four.
fn arc(center: [f64; 3], e1: [f64; 3], e2: [f64; 3], r: f64, start: f64, end: f64) -> Vec<Point3> {
    let steps = (((end - start) / TAU * 128.0).ceil() as usize).max(4);
    (0..=steps)
        .map(|i| {
            let t = start + (end - start) * i as f64 / steps as f64;
            let (s, c) = t.sin_cos();
            p(
                center[0] + r * (c * e1[0] + s * e2[0]),
                center[1] + r * (c * e1[1] + s * e2[1]),
                center[2] + r * (c * e1[2] + s * e2[2]),
            )
        })
        .collect()
}

fn close(a: Point3, b: [f64; 3], tol: f64) -> bool {
    (a.x() - b[0]).abs() <= tol && (a.y() - b[1]).abs() <= tol && (a.z() - b[2]).abs() <= tol
}

#[test]
fn lines_at_two_heights_meet_on_the_nearer_one() {
    let paths = vec![
        vec![p(-5.0, 0.0, 0.0), p(5.0, 0.0, 0.0)],
        vec![p(0.0, -5.0, 3.0), p(0.0, 5.0, 3.0)],
    ];
    let found = apparent_intersections(&paths, View::Top, (0.2, 0.1), 1.0);
    assert_eq!(found.len(), 1);
    assert!(close(found[0].point, [0.0, 0.0, 3.0], 1e-12), "{found:?}");
    assert!((found[0].distance - 0.2f64.hypot(0.1)).abs() < 1e-12);
    // In front, the one nearer the viewer is the line at y = 0.
    let paths = vec![
        vec![p(-5.0, 0.0, 0.0), p(5.0, 0.0, 0.0)],
        vec![p(0.0, 10.0, -5.0), p(0.0, 10.0, 5.0)],
    ];
    let found = apparent_intersections(&paths, View::Front, (0.0, 0.0), 1.0);
    assert_eq!(found.len(), 1);
    assert!(close(found[0].point, [0.0, 0.0, 0.0], 1e-12), "{found:?}");
}

#[test]
fn nothing_beyond_the_aperture_parallel_or_within_one_polyline() {
    let crossing = vec![
        vec![p(-5.0, 0.0, 0.0), p(5.0, 0.0, 0.0)],
        vec![p(0.0, -5.0, 3.0), p(0.0, 5.0, 3.0)],
    ];
    assert!(apparent_intersections(&crossing, View::Top, (2.0, 2.0), 1.0).is_empty());
    let parallel = vec![
        vec![p(-5.0, 0.0, 0.0), p(5.0, 0.0, 0.0)],
        vec![p(-5.0, 0.0, 3.0), p(5.0, 0.0, 3.0)],
    ];
    assert!(apparent_intersections(&parallel, View::Top, (0.0, 0.0), 1.0).is_empty());
    // A bow drawn in one polyline does not cross itself; in two it does.
    let bow = [
        p(0.0, 0.0, 0.0),
        p(10.0, 10.0, 1.0),
        p(10.0, 0.0, 1.0),
        p(0.0, 10.0, 2.0),
    ];
    assert!(apparent_intersections(&[bow.to_vec()], View::Top, (5.0, 5.0), 1.0).is_empty());
    let split = vec![bow[..2].to_vec(), bow[2..].to_vec()];
    let found = apparent_intersections(&split, View::Top, (5.0, 5.0), 1.0);
    assert_eq!(found.len(), 1);
    assert!(close(found[0].point, [5.0, 5.0, 1.5], 1e-12), "{found:?}");
}

#[test]
fn a_line_crosses_a_circle_exactly_not_its_chords() {
    // A circle on the floor and a post standing beside it, seen from the
    // south-west: the post's picture crosses the circle's twice.
    let circle = arc([0.0; 3], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], 5.0, 0.0, TAU);
    let post = vec![p(4.0, 1.0, -6.0), p(4.0, 1.0, 6.0)];
    let view = View::SwIso;
    let (right, up) = view.axes();
    let seen = |q: Point3| {
        (
            q.x() * right[0] + q.y() * right[1] + q.z() * right[2],
            q.x() * up[0] + q.y() * up[1] + q.z() * up[2],
        )
    };
    let all = apparent_intersections(&[circle.clone(), post.clone()], view, seen(post[0]), 100.0);
    assert_eq!(all.len(), 2, "{all:?}");
    let sight = view.direction();
    let on_post = |q: Point3| (q.x() - 4.0).abs() < 1e-12 && (q.y() - 1.0).abs() < 1e-12;
    // The circle's front crossing is nearer the viewer than the post, its
    // back one farther: one point on each.
    assert_eq!(
        all.iter().filter(|f| on_post(f.point)).count(),
        1,
        "{all:?}"
    );
    for found in &all {
        let q = found.point;
        if on_post(q) {
            // Along the line of sight it meets the circle itself, to
            // rounding: the circle's chords miss it by up to 1.5e-3.
            let k = -q.z() / sight[2];
            let (x, y) = (q.x() + k * sight[0], q.y() + k * sight[1]);
            assert!((x.hypot(y) - 5.0).abs() < 1e-12, "{x} {y}");
        } else {
            // On the circle itself, seen on the post's picture.
            assert!(
                (q.x().hypot(q.y()) - 5.0).abs() < 1e-12 && q.z().abs() < 1e-12,
                "{q:?}"
            );
            let (a, b, s) = (seen(post[0]), seen(post[1]), seen(q));
            let cross = (b.0 - a.0) * (s.1 - a.1) - (b.1 - a.1) * (s.0 - a.0);
            assert!(cross.abs() < 1e-9, "{cross}");
        }
    }
}

#[test]
fn an_open_arc_is_crossed_only_where_it_runs() {
    // The upper half of a circle, and a line under the centre.
    let half = arc([0.0; 3], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], 5.0, 0.0, PI);
    let low = vec![p(-10.0, -3.0, 1.0), p(10.0, -3.0, 1.0)];
    assert!(apparent_intersections(&[half.clone(), low], View::Top, (4.0, -3.0), 1.0).is_empty());
    let high = vec![p(-10.0, 3.0, 1.0), p(10.0, 3.0, 1.0)];
    let found = apparent_intersections(&[half, high], View::Top, (4.0, 3.0), 1.0);
    assert_eq!(found.len(), 1);
    assert!(close(found[0].point, [4.0, 3.0, 1.0], 1e-12), "{found:?}");
}

#[test]
fn two_circles_are_refined_to_where_they_meet() {
    // Two circles of radius 5, six apart and two apart in height: in plan
    // they cross at (3, ±4), the upper one nearer the viewer.
    let floor = arc([0.0; 3], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], 5.0, 0.0, TAU);
    let raised = arc(
        [6.0, 0.0, 2.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        5.0,
        0.0,
        TAU,
    );
    let found =
        apparent_intersections(&[floor.clone(), raised.clone()], View::Top, (3.1, 3.9), 0.5);
    assert_eq!(found.len(), 1, "{found:?}");
    assert!(close(found[0].point, [3.0, 4.0, 2.0], 1e-12), "{found:?}");
    // A circle standing up (in the XZ plane) seen from the front is a
    // circle: it crosses the floor's circle, seen edge on as a line.
    let standing = arc(
        [0.0, 5.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0],
        3.0,
        0.0,
        TAU,
    );
    let found = apparent_intersections(&[floor, standing], View::Front, (3.0, 0.0), 0.5);
    assert_eq!(found.len(), 1, "{found:?}");
    // The floor's circle is nearer (y = 0 at the front, -5..5): the point
    // is on it, at x = 3, in front.
    assert!(close(found[0].point, [3.0, -4.0, 0.0], 1e-12), "{found:?}");
}
