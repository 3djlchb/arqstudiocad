use std::f64::consts::PI;

use super::*;
use crate::{Arc, Line};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(a: (f64, f64), b: (f64, f64)) -> Vec<Run> {
    vec![Run {
        curve: Geometry2::Line(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap()),
        backward: false,
    }]
}

fn tol() -> Tolerance {
    Tolerance::DEFAULT
}

/// Every loop closes: each run starts where the one before ends.
fn closes(found: &ClosedLoop) -> bool {
    let n = found.runs.len();
    (0..n).all(|k| {
        found.runs[k]
            .end()
            .approx_eq(found.runs[(k + 1) % n].start(), tol())
    })
}

#[test]
fn lines_meeting_at_their_ends_in_any_order_and_way_make_one_loop() {
    // A square of four lines, given out of order, two of them backward.
    let objects = vec![
        line((0.0, 0.0), (2.0, 0.0)),
        line((2.0, 2.0), (0.0, 2.0)),
        line((2.0, 2.0), (2.0, 0.0)),
        line((0.0, 0.0), (0.0, 2.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 1);
    let mut objects = found[0].objects.clone();
    objects.sort_unstable();
    assert_eq!(objects, [0, 1, 2, 3]);
    assert!(closes(&found[0]));
}

#[test]
fn an_object_closed_on_itself_is_a_loop_and_an_open_chain_is_none() {
    let mut square = line((0.0, 0.0), (1.0, 0.0));
    square.extend(line((1.0, 0.0), (1.0, 1.0)));
    square.extend(line((1.0, 1.0), (0.0, 0.0)));
    let objects = vec![
        line((5.0, 0.0), (6.0, 0.0)),
        square,
        line((6.0, 0.0), (6.0, 1.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].objects, [1]);
    assert_eq!(found[0].runs.len(), 3);
}

#[test]
fn lines_that_cross_without_meeting_at_their_ends_make_no_loop() {
    // A # sign: four lines crossing past each other's ends, AutoCAD's way.
    let objects = vec![
        line((-1.0, 0.0), (3.0, 0.0)),
        line((-1.0, 2.0), (3.0, 2.0)),
        line((0.0, -1.0), (0.0, 3.0)),
        line((2.0, -1.0), (2.0, 3.0)),
    ];
    assert!(closed_loops(&objects, tol()).is_empty());
}

#[test]
fn an_arc_and_its_chord_make_a_loop() {
    let arc = Arc::new(p(0.0, 0.0), 1.0, 0.0, PI).unwrap();
    let objects = vec![
        vec![Run {
            curve: Geometry2::Arc(arc),
            backward: false,
        }],
        line((-1.0, 0.0), (1.0, 0.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].objects.len(), 2);
    assert!(closes(&found[0]));
}

#[test]
fn two_squares_sharing_a_corner_stay_apart() {
    // A bow tie of lines meeting at (1, 1): the leftmost turn there keeps
    // each square to itself instead of running a figure eight.
    let objects = vec![
        line((0.0, 0.0), (1.0, 0.0)),
        line((1.0, 0.0), (1.0, 1.0)),
        line((1.0, 1.0), (2.0, 1.0)),
        line((2.0, 1.0), (2.0, 2.0)),
        line((2.0, 2.0), (1.0, 2.0)),
        line((1.0, 2.0), (1.0, 1.0)),
        line((1.0, 1.0), (0.0, 1.0)),
        line((0.0, 1.0), (0.0, 0.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 2);
    let mut groups: Vec<Vec<usize>> = found
        .iter()
        .map(|f| {
            let mut o = f.objects.clone();
            o.sort_unstable();
            o
        })
        .collect();
    groups.sort();
    assert_eq!(groups, [vec![0, 1, 6, 7], vec![2, 3, 4, 5]]);
    assert!(found.iter().all(closes));
}

#[test]
fn a_tail_hanging_off_a_loop_is_left_out() {
    let objects = vec![
        line((3.0, 1.0), (1.0, 1.0)), // the tail, tried first
        line((0.0, 0.0), (1.0, 0.0)),
        line((1.0, 0.0), (1.0, 1.0)),
        line((1.0, 1.0), (0.0, 1.0)),
        line((0.0, 1.0), (0.0, 0.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 1);
    let mut objects = found[0].objects.clone();
    objects.sort_unstable();
    assert_eq!(objects, [1, 2, 3, 4]);
}

#[test]
fn where_an_arc_leaves_along_a_line_the_bend_decides() {
    // At (1, 0) two ways leave along +x, both straight on from the bottom
    // line: a line going on and an arc bending left (up). The arc bends
    // further left, so the walk takes it and closes the loop.
    let arc = Arc::new(p(1.0, 1.0), 1.0, -PI / 2.0, PI / 2.0).unwrap();
    let objects = vec![
        line((1.0, 2.0), (0.0, 2.0)),
        line((0.0, 2.0), (0.0, 0.0)),
        line((0.0, 0.0), (1.0, 0.0)), // bottom, to the arc's start
        vec![Run {
            curve: Geometry2::Arc(arc),
            backward: false,
        }],
        line((1.0, 0.0), (5.0, 0.0)), // a line going on past the arc
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(found.len(), 1);
    let mut objects = found[0].objects.clone();
    objects.sort_unstable();
    assert_eq!(objects, [0, 1, 2, 3]);
}

fn sorted_groups(found: &[ClosedLoop]) -> Vec<Vec<usize>> {
    let mut groups: Vec<Vec<usize>> = found
        .iter()
        .map(|f| {
            let mut o = f.objects.clone();
            o.sort_unstable();
            o
        })
        .collect();
    groups.sort();
    groups
}

#[test]
fn at_a_junction_the_walk_turns_as_far_left_as_it_can() {
    // A square and one diagonal: from the bottom side and up the right
    // one, the diagonal is the sharper left at (2, 2), so the loop is the
    // triangle under it; the square's other two sides make no loop then.
    let objects = vec![
        line((0.0, 0.0), (2.0, 0.0)),
        line((2.0, 0.0), (2.0, 2.0)),
        line((2.0, 2.0), (0.0, 2.0)),
        line((0.0, 2.0), (0.0, 0.0)),
        line((0.0, 0.0), (2.0, 2.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(sorted_groups(&found), [vec![0, 1, 4]]);
    assert!(closes(&found[0]));
}

#[test]
fn a_walk_that_comes_back_to_a_joint_it_passed_is_given_up() {
    // Two triangles touching at (2, 0). The first object, run forward,
    // reaches (2, 0) and turns left into the other triangle, back to
    // (2, 0): that walk would be a figure eight, so it is given up and the
    // triangles are found apart.
    let objects = vec![
        line((1.0, 1.0), (2.0, 0.0)),
        line((0.0, 0.0), (2.0, 0.0)),
        line((1.0, 1.0), (0.0, 0.0)),
        line((2.0, 0.0), (4.0, 0.0)),
        line((4.0, 0.0), (3.0, 1.0)),
        line((3.0, 1.0), (2.0, 0.0)),
    ];
    let found = closed_loops(&objects, tol());
    assert_eq!(sorted_groups(&found), [vec![0, 1, 2], vec![3, 4, 5]]);
    assert!(found.iter().all(closes));
}

#[test]
fn of_two_ways_straight_on_the_one_bending_left_is_further_left() {
    // Both leave (1, 0) along +x, straight on from a line along +x: the
    // arc bending up is further left than the line, and an arc bending
    // down is further right.
    let along = Run {
        curve: Geometry2::Line(Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap()),
        backward: false,
    };
    let on = Run {
        curve: Geometry2::Line(Line::new(p(1.0, 0.0), p(5.0, 0.0)).unwrap()),
        backward: false,
    };
    let up = Run {
        curve: Geometry2::Arc(Arc::new(p(1.0, 1.0), 1.0, -PI / 2.0, 0.0).unwrap()),
        backward: false,
    };
    let down = Run {
        curve: Geometry2::Arc(Arc::new(p(1.0, -1.0), 1.0, 0.0, PI / 2.0).unwrap()),
        backward: true,
    };
    let (straight, left, right) = (turn(&along, &on), turn(&along, &up), turn(&along, &down));
    assert!(straight.0.abs() < 1e-12 && left.0.abs() < 1e-12 && right.0.abs() < 1e-12);
    assert!(left_of(left, straight) && left_of(straight, right));
    assert!(!left_of(straight, left));
}
