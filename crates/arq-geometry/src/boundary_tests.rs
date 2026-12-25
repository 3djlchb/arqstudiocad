use std::f64::consts::PI;

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn tol() -> Tolerance {
    Tolerance::DEFAULT
}

fn line(a: (f64, f64), b: (f64, f64)) -> Vec<Run> {
    vec![Run {
        curve: Geometry2::Line(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap()),
        backward: false,
    }]
}

/// A closed outline of lines through `corners`, as one object.
fn polygon(corners: &[(f64, f64)]) -> Vec<Run> {
    let n = corners.len();
    (0..n)
        .flat_map(|k| line(corners[k], corners[(k + 1) % n]))
        .collect()
}

fn circle(c: (f64, f64), r: f64) -> Vec<Run> {
    [(0.0, PI), (PI, 2.0 * PI)]
        .into_iter()
        .map(|(a, b)| Run {
            curve: Geometry2::Arc(Arc::new(p(c.0, c.1), r, a, b).unwrap()),
            backward: false,
        })
        .collect()
}

/// A loop's signed area, counterclockwise positive.
fn area(runs: &[Run]) -> f64 {
    runs.iter().map(swept).sum::<f64>() / 2.0
}

fn closes(runs: &[Run]) -> bool {
    let n = runs.len();
    (0..n).all(|k| runs[k].end().approx_eq(runs[(k + 1) % n].start(), tol()))
}

#[test]
fn lines_crossing_past_their_ends_bound_the_square_between_them() {
    // A # sign: REGION finds no loop in it; BOUNDARY finds the middle.
    let objects = vec![
        line((-1.0, 0.0), (3.0, 0.0)),
        line((-1.0, 2.0), (3.0, 2.0)),
        line((0.0, -1.0), (0.0, 3.0)),
        line((2.0, -1.0), (2.0, 3.0)),
    ];
    let found = boundary_around(&objects, p(1.0, 1.0), true, tol()).unwrap();
    assert_eq!(found.outer.len(), 4, "four sides, the tails dropped");
    assert!(closes(&found.outer));
    assert!((area(&found.outer) - 4.0).abs() < 1e-9, "counterclockwise");
    assert!(found.islands.is_empty());
    assert!(boundary_around(&objects, p(5.0, 5.0), true, tol()).is_none());
    assert!(boundary_around(&objects, p(1.0, 2.5), true, tol()).is_none());
}

#[test]
fn the_smallest_loop_around_the_point_is_taken() {
    // A square cut by a line across it: each half is its own loop.
    let objects = vec![
        polygon(&[(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)]),
        line((0.0, 1.0), (4.0, 1.0)),
    ];
    let low = boundary_around(&objects, p(2.0, 0.5), false, tol()).unwrap();
    assert!((area(&low.outer) - 4.0).abs() < 1e-9);
    let high = boundary_around(&objects, p(2.0, 3.0), false, tol()).unwrap();
    assert!((area(&high.outer) - 12.0).abs() < 1e-9);
    assert_eq!(high.outer.len(), 4, "the cut sides joined again");
}

#[test]
fn a_circle_cut_by_a_chord_gives_its_arc_and_the_chord() {
    let objects = vec![circle((0.0, 0.0), 2.0), line((-3.0, 0.0), (3.0, 0.0))];
    let top = boundary_around(&objects, p(0.0, 1.0), false, tol()).unwrap();
    assert_eq!(top.outer.len(), 2, "one arc, one segment");
    assert!((area(&top.outer) - 2.0 * PI).abs() < 1e-9);
    assert!(closes(&top.outer));
    let whole = boundary_around(&[circle((0.0, 0.0), 1.0)], p(0.2, 0.1), false, tol()).unwrap();
    assert!((area(&whole.outer) - PI).abs() < 1e-9);
}

#[test]
fn islands_are_the_outlines_directly_inside() {
    // A 10 square, a circle inside it with a square inside the circle, and
    // a triangle touching the outer square (part of its edge, no island).
    let objects = vec![
        polygon(&[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]),
        circle((5.0, 5.0), 3.0),
        polygon(&[(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0)]),
        polygon(&[(0.0, 9.0), (1.0, 10.0), (0.0, 10.0)]),
    ];
    let found = boundary_around(&objects, p(1.0, 1.0), true, tol()).unwrap();
    assert!(
        (area(&found.outer) - (100.0 - 0.5)).abs() < 1e-9,
        "around the triangle"
    );
    assert_eq!(
        found.islands.len(),
        1,
        "the circle; the square inside it is not"
    );
    assert!((area(&found.islands[0]).abs() - 9.0 * PI).abs() < 1e-9);
    let plain = boundary_around(&objects, p(1.0, 1.0), false, tol()).unwrap();
    assert!(plain.islands.is_empty());
    // Inside the circle, around the square: the square is its island.
    let ring = boundary_around(&objects, p(5.0, 7.5), true, tol()).unwrap();
    assert!((area(&ring.outer) - 9.0 * PI).abs() < 1e-9);
    assert_eq!(ring.islands.len(), 1);
    assert!((area(&ring.islands[0]).abs() - 4.0).abs() < 1e-9);
    let middle = boundary_around(&objects, p(5.0, 5.0), true, tol()).unwrap();
    assert!((area(&middle.outer) - 4.0).abs() < 1e-9);
}

#[test]
fn overlapping_lines_are_one_side() {
    // The bottom drawn twice, once longer: one side, no sliver.
    let objects = vec![
        polygon(&[(0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0)]),
        line((-1.0, 0.0), (3.0, 0.0)),
    ];
    let found = boundary_around(&objects, p(1.0, 1.0), false, tol()).unwrap();
    assert!((area(&found.outer) - 4.0).abs() < 1e-9);
    assert_eq!(found.outer.len(), 4);
}

#[test]
fn a_line_leading_nowhere_is_dropped_and_the_side_it_cut_joined_again() {
    // A line from the middle of the bottom into the square, ending there;
    // and a square island with a tail out of its side.
    let objects = vec![
        polygon(&[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]),
        line((5.0, 0.0), (5.0, 2.0)),
        polygon(&[(4.0, 5.0), (6.0, 5.0), (6.0, 7.0), (4.0, 7.0)]),
        line((5.0, 7.0), (5.0, 8.0)),
    ];
    let found = boundary_around(&objects, p(1.0, 1.0), true, tol()).unwrap();
    assert!(closes(&found.outer));
    assert!((area(&found.outer) - 100.0).abs() < 1e-9);
    assert_eq!(found.outer.len(), 4, "the bottom one side again");
    assert_eq!(found.islands.len(), 1);
    assert!((area(&found.islands[0]) + 4.0).abs() < 1e-9, "clockwise");
    assert_eq!(found.islands[0].len(), 4, "the island's top one side again");
}

#[test]
fn an_arc_is_cut_where_a_line_crosses_it_away_from_its_start() {
    // The circle's lower half starts at 180 degrees; the line crosses it
    // at 270.
    let objects = vec![circle((0.0, 0.0), 2.0), line((0.0, -3.0), (0.0, 3.0))];
    let right = boundary_around(&objects, p(1.0, 0.0), false, tol()).unwrap();
    assert!((area(&right.outer) - 2.0 * PI).abs() < 1e-9);
    assert_eq!(right.outer.len(), 2, "one arc, joined again, and the chord");
}

#[test]
fn lines_overlapping_in_part_are_cut_where_the_overlap_ends() {
    // The bottom drawn as two lines overlapping between 2 and 4, neither
    // ending where the other does.
    let objects = vec![
        line((0.0, 0.0), (4.0, 0.0)),
        line((2.0, 0.0), (6.0, 0.0)),
        line((6.0, 0.0), (6.0, 4.0)),
        line((6.0, 4.0), (0.0, 4.0)),
        line((0.0, 4.0), (0.0, 0.0)),
    ];
    let found = boundary_around(&objects, p(3.0, 2.0), false, tol()).unwrap();
    assert!((area(&found.outer) - 24.0).abs() < 1e-9);
    assert_eq!(found.outer.len(), 4);
}

#[test]
fn ends_apart_by_less_than_the_tolerance_meet_across_the_grids_cells() {
    // Joints are found by cells twice the tolerance wide: each corner is
    // drawn twice, a little apart, on either side of a cell's edge.
    let edge = 2.0 * tol().linear() * 1000.0; // a cell's edge
    let off = 0.3 * tol().linear(); // corners 0.85 of the tolerance apart
    let (a, b) = (edge - off, edge + off);
    let objects = vec![
        line((a, a), (4.0, a)),
        line((4.0, b), (4.0, 4.0)),
        line((4.0, 4.0), (b, 4.0)),
        line((a, 4.0), (b, b)),
    ];
    let found = boundary_around(&objects, p(2.0, 2.0), false, tol()).unwrap();
    assert_eq!(found.outer.len(), 4);
    assert!(closes(&found.outer));
}

#[test]
fn islands_are_found_among_many_rooms() {
    // A plan of rooms, each with its own walls (shared walls overlap) and
    // a column inside: the room picked has its column, and only it.
    let mut objects = Vec::new();
    for i in 0..12 {
        for j in 0..12 {
            let (x, y) = (f64::from(i) * 4.0, f64::from(j) * 4.0);
            objects.push(polygon(&[
                (x, y),
                (x + 4.0, y),
                (x + 4.0, y + 4.0),
                (x, y + 4.0),
            ]));
            objects.push(circle((x + 2.0, y + 2.0), 0.8));
        }
    }
    let found = boundary_around(&objects, p(16.5, 20.5), true, tol()).unwrap();
    assert!((area(&found.outer) - 16.0).abs() < 1e-9, "the room");
    assert_eq!(found.islands.len(), 1, "its column");
    assert!(
        (area(&found.islands[0]) + PI * 0.64).abs() < 1e-2,
        "clockwise"
    );
}

fn square(c: (f64, f64), half: f64) -> Vec<Run> {
    let (x, y) = c;
    polygon(&[
        (x - half, y - half),
        (x + half, y - half),
        (x + half, y + half),
        (x - half, y + half),
    ])
}

#[test]
fn islands_are_found_however_deep_when_asked_for() {
    // Four squares one inside another, and a fifth beside the third.
    let mut objects: Vec<_> = [10.0, 8.0, 6.0, 1.0]
        .map(|half| square((0.0, 0.0), half))
        .into();
    objects.push(circle((4.0, 0.0), 1.0));
    let finder = BoundaryFinder::new(&objects, 0.0, tol());
    let areas = |nested| {
        let found = finder.around(p(9.0, 0.0), nested).unwrap();
        assert!((found.area - 400.0).abs() < 1e-9);
        let mut areas: Vec<f64> = found.islands.iter().map(|i| area(i).abs()).collect();
        areas.sort_by(f64::total_cmp);
        areas
    };
    assert_eq!(areas(Nested::None), [] as [f64; 0]);
    let direct = areas(Nested::Direct);
    assert!(direct.len() == 1 && (direct[0] - 256.0).abs() < 1e-9);
    let all = areas(Nested::All);
    for (found, wanted) in all.iter().zip([PI, 4.0, 144.0, 256.0]) {
        assert!((found - wanted).abs() < 1e-9, "{all:?}");
    }
    assert_eq!(all.len(), 4);
    // The same finder answers for any other point.
    let inner = finder.around(p(0.0, 0.0), Nested::All).unwrap();
    assert!((inner.area - 4.0).abs() < 1e-9 && inner.islands.is_empty());
}

#[test]
fn gaps_are_closed_up_to_the_one_allowed() {
    // A square whose sides miss one another by 0.3 at a corner, and whose
    // right side stops 0.2 short of the top, in the middle of it.
    let objects = vec![
        line((0.0, 0.0), (4.0, 0.0)),
        line((4.0, 0.0), (4.0, 3.8)),
        line((6.0, 4.0), (0.3, 4.0)),
        line((0.0, 4.0), (0.0, 0.0)),
    ];
    let find = |gap| BoundaryFinder::new(&objects, gap, tol()).around(p(2.0, 2.0), Nested::All);
    assert!(find(0.0).is_none() && find(0.25).is_none());
    let found = find(0.3).unwrap();
    assert!(closes(&found.outer));
    assert!((area(&found.outer) - 16.0).abs() < 1e-9);
}

#[test]
fn a_gap_is_closed_to_the_nearest_end_and_not_past_it() {
    // An arc of nearly a whole turn, closed on itself; and a segment that
    // crosses the area with both ends loose, which divides nothing.
    let open = Arc::new(p(0.0, 0.0), 5.0, 0.01, 2.0 * PI - 0.01).unwrap();
    let objects = vec![
        vec![Run {
            curve: Geometry2::Arc(open),
            backward: false,
        }],
        line((-1.0, 0.0), (1.0, 0.0)),
    ];
    let finder = BoundaryFinder::new(&objects, 0.2, tol());
    let found = finder.around(p(0.0, 2.0), Nested::All).unwrap();
    assert!((area(&found.outer) - 25.0 * PI).abs() < 1e-3);
    assert!(found.islands.is_empty());
    // Without a gap to allow, what touches already is left as it is.
    let closed = vec![square((0.0, 0.0), 2.0), line((2.1, 0.0), (5.0, 0.0))];
    let finder = BoundaryFinder::new(&closed, 0.5, tol());
    assert!((finder.around(p(0.0, 0.0), Nested::All).unwrap().area - 16.0).abs() < 1e-9);
}

#[test]
fn a_loop_says_the_objects_it_runs_along() {
    let objects = vec![
        polygon(&[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]),
        line((5.0, -5.0), (5.0, 15.0)),
        circle((8.0, 5.0), 1.0),
        circle((2.0, 5.0), 1.0),
        line((5.0, 2.0), (5.0, 3.0)), // on the other line
    ];
    let around = |x: f64| boundary_around(&objects, p(x, 1.0), true, tol()).unwrap();
    assert_eq!(around(7.0).objects, [0, 1]);
    assert_eq!(around(7.0).island_objects, [[2]]);
    assert_eq!(around(3.0).objects, [0, 1]);
    assert_eq!(around(3.0).island_objects, [[3]]);
    // Of those that lie on one another, only one.
    let twice = vec![circle((0.0, 0.0), 1.0), circle((0.0, 0.0), 1.0)];
    let found = boundary_around(&twice, p(0.0, 0.0), true, tol()).unwrap();
    assert_eq!(found.objects, [0]);
    // A gap that is closed is of none.
    let open = vec![
        line((0.0, 0.0), (10.0, 0.0)),
        line((10.0, 0.0), (0.0, 10.0)),
        line((0.0, 10.0), (0.0, 0.5)),
    ];
    let finder = BoundaryFinder::new(&open, 1.0, tol());
    let found = finder.around(p(1.0, 1.0), Nested::All).unwrap();
    assert_eq!(found.objects, [0, 1, 2]);
}

/// A square of 10 cut by a line at `x`, turned by `turn` and moved: the
/// outlines it makes.
fn halves(x: f64, turn: impl Fn(f64, f64) -> (f64, f64)) -> Vec<Outline> {
    let to = |points: &[(f64, f64)]| -> Vec<_> { points.iter().map(|q| turn(q.0, q.1)).collect() };
    let square = to(&[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]);
    let cut = to(&[(x, -5.0), (x, 15.0)]);
    BoundaryFinder::new(&[polygon(&square), line(cut[0], cut[1])], 0.0, tol()).outlines()
}

fn of_size(outlines: &[Outline], size: f64) -> &Outline {
    let found: Vec<&Outline> = outlines
        .iter()
        .filter(|one| !one.trail.around && (area(&one.runs) - size).abs() < 1e-6)
        .collect();
    assert_eq!(found.len(), 1, "one of {size}");
    found[0]
}

#[test]
fn an_outline_is_told_by_the_way_it_goes_round_its_objects() {
    let first = halves(3.0, |x, y| (x, y));
    assert_eq!(first.len(), 3, "both halves, and around them");
    let whole: Vec<&Outline> = first.iter().filter(|one| one.trail.around).collect();
    assert!(whole.len() == 1 && (area(&whole[0].runs) - 100.0).abs() < 1e-9);
    assert!(first.iter().all(|one| closes(&one.runs)));
    let left = &of_size(&first, 30.0).trail;
    let right = &of_size(&first, 70.0).trail;
    assert!(!left.is_same(right) && !left.is_same(&whole[0].trail));
    assert_eq!(left.objects(), [0, 1]);
    // Of other sizes, moved or turned, it is the same one.
    for now in [
        halves(8.0, |x, y| (x + 100.0, y)),
        halves(8.0, |x, y| (-y, x)),
    ] {
        let (first, second) = (&of_size(&now, 80.0).trail, &of_size(&now, 20.0).trail);
        assert!(left.is_same(first) && right.is_same(second));
        assert!(!left.is_same(second) && !left.is_mirrored(second));
    }
    // In a mirror, it is that one the other way round.
    let now = halves(8.0, |x, y| (-x, y));
    let (first, second) = (&of_size(&now, 80.0).trail, &of_size(&now, 20.0).trail);
    assert!(left.is_mirrored(first) && right.is_mirrored(second));
    assert!(!left.is_mirrored(second));
}

#[test]
fn the_two_sides_of_a_chord_are_told_apart_but_for_a_mirror() {
    // A disc cut in two by a chord above its center.
    let cut = |turn: f64| {
        let objects = [
            circle((0.0, 0.0), 5.0),
            line((-9.0 * turn, 3.0), (9.0 * turn, 3.0)),
        ];
        BoundaryFinder::new(&objects, 0.0, tol()).outlines()
    };
    let small = |all: &[Outline]| -> Trail {
        let faces = all.iter().filter(|one| !one.trail.around);
        let least = faces.min_by(|a, b| area(&a.runs).total_cmp(&area(&b.runs)));
        least.unwrap().trail.clone()
    };
    let large = |all: &[Outline]| -> Trail {
        let faces = all.iter().filter(|one| !one.trail.around);
        let most = faces.max_by(|a, b| area(&a.runs).total_cmp(&area(&b.runs)));
        most.unwrap().trail.clone()
    };
    let (one, mirrored) = (cut(1.0), cut(-1.0));
    assert!(small(&one).is_same(&small(&one)) && !small(&one).is_same(&large(&one)));
    assert!(small(&one).is_mirrored(&small(&mirrored)));
    assert!(large(&one).is_mirrored(&large(&mirrored)));
    assert!(
        small(&one).is_mirrored(&large(&one)),
        "the same, in a mirror"
    );
}
