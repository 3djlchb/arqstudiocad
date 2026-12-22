use super::*;
use crate::{Circle, Spline, Vector2};
use std::f64::consts::PI;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn near(a: Point2, b: Point2) -> bool {
    (a - b).length() < 1e-9
}

fn line(a: Point2, b: Point2) -> Course {
    Course::of_curve(&Geometry2::Line(Line::new(a, b).unwrap())).unwrap()
}

#[test]
fn divide_marks_an_open_curve_inside_and_a_closed_one_from_its_start() {
    let open = line(p(0.0, 0.0), p(10.0, 0.0));
    let marks = open.divide(4).unwrap();
    let at: Vec<f64> = marks.iter().map(|s| s.at.x()).collect();
    assert_eq!(at, [2.5, 5.0, 7.5], "N - 1 marks, never the ends");
    assert!(marks.iter().all(|s| s.angle == 0.0));
    let circle = Circle::new(p(0.0, 0.0), 2.0).unwrap();
    let closed = Course::of_curve(&Geometry2::Circle(circle)).unwrap();
    let marks = closed.divide(4).unwrap();
    assert_eq!(marks.len(), 4, "N marks round a closed curve");
    assert!(near(marks[0].at, p(2.0, 0.0)), "a circle starts at East");
    assert!(near(marks[1].at, p(0.0, 2.0)), "counterclockwise");
    assert!(
        (marks[0].angle - PI / 2.0).abs() < 1e-12,
        "running North there"
    );
    assert!(open.divide(1).is_err() && open.divide(MOST_STATIONS + 1).is_err());
}

#[test]
fn a_polyline_is_marked_by_true_length_across_its_arcs() {
    // A quarter circle of radius 1 (length π/2), clockwise, then a line of
    // length π/2: the middle is the corner.
    let bulge = -(PI / 8.0).tan();
    let corner = p(1.0, 0.0);
    let vertices = [
        (p(0.0, 1.0), bulge),
        (corner, 0.0),
        (p(1.0, -PI / 2.0), 0.0),
    ];
    let course = Course::of_polyline(&vertices, false).unwrap();
    assert!((course.length() - PI).abs() < 1e-12);
    let marks = course.divide(2).unwrap();
    assert!(
        near(marks[0].at, corner),
        "half the true length, not the chords'"
    );
    assert!(
        (marks[0].angle - 1.5 * PI).abs() < 1e-9,
        "the outgoing line, South"
    );
    let quarter = course.divide(4).unwrap()[0];
    let diagonal = std::f64::consts::FRAC_1_SQRT_2;
    assert!(
        near(quarter.at, p(diagonal, diagonal)),
        "half way round the arc"
    );
    assert!(
        (quarter.angle - 1.75 * PI).abs() < 1e-9,
        "a clockwise arc runs its own way"
    );
    let eighth = course.divide(8).unwrap()[0];
    let (sin, cos) = (3.0 * PI / 8.0).sin_cos();
    assert!(
        near(eighth.at, p(cos, sin)),
        "from its first vertex, clockwise"
    );
}

#[test]
fn a_closed_polyline_starts_at_its_first_vertex_and_closes_back() {
    let square = [
        (p(0.0, 0.0), 0.0),
        (p(4.0, 0.0), 0.0),
        (p(4.0, 4.0), 0.0),
        (p(0.0, 4.0), 0.0),
    ];
    let course = Course::of_polyline(&square, true).unwrap();
    assert_eq!(course.length(), 16.0);
    let marks = course.divide(8).unwrap();
    let points: Vec<Point2> = marks.iter().map(|s| s.at).collect();
    assert!(near(points[0], p(0.0, 0.0)) && near(points[7], p(0.0, 2.0)));
    assert!(
        (marks[7].angle - 1.5 * PI).abs() < 1e-12,
        "the closing side, South"
    );
}

#[test]
fn measure_leaves_the_remainder_at_the_far_end() {
    let course = line(p(0.0, 0.0), p(10.0, 0.0));
    let x = |marks: Vec<Station>| marks.iter().map(|s| s.at.x()).collect::<Vec<_>>();
    assert_eq!(x(course.measure(3.0, false).unwrap()), [3.0, 6.0, 9.0]);
    assert_eq!(
        x(course.measure(3.0, true).unwrap()),
        [7.0, 4.0, 1.0],
        "from the end"
    );
    assert_eq!(
        x(course.measure(2.5, false).unwrap()),
        [2.5, 5.0, 7.5],
        "not the end"
    );
    assert!(course.measure(11.0, false).unwrap().is_empty());
    assert!(course.measure(0.0, false).is_err());
    assert!(course.measure(1e-6, false).is_err(), "too many marks");
    let closed = Course::of_polyline(
        &[(p(0.0, 0.0), 0.0), (p(4.0, 0.0), 0.0), (p(4.0, 4.0), 0.0)],
        true,
    )
    .unwrap();
    let marks = closed.measure(5.0, true).unwrap();
    assert!(
        near(marks[0].at, p(4.0, 1.0)),
        "a closed one from its start always"
    );
}

#[test]
fn an_ellipse_and_a_spline_are_marked_by_their_length() {
    let whole = Ellipse::new(p(0.0, 0.0), Vector2::new(0.0, 3.0).unwrap(), 0.5, 1.0, 1.0).unwrap();
    let course = Course::of_curve(&Geometry2::Ellipse(whole)).unwrap();
    assert!(course.is_closed());
    let marks = course.divide(2).unwrap();
    assert!(near(marks[0].at, p(0.0, 3.0)), "the end of its major axis");
    assert!(
        near(marks[1].at, p(0.0, -3.0)),
        "half its length, by symmetry"
    );
    let spline = Spline::new(
        3,
        vec![p(0.0, 0.0), p(1.0, 2.0), p(3.0, 2.0), p(4.0, 0.0)],
        vec![],
        vec![0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0],
        false,
    )
    .unwrap();
    let curve = Geometry2::Spline(spline.into());
    let course = Course::of_curve(&curve).unwrap();
    let middle = course.divide(2).unwrap()[0];
    assert!(
        near(middle.at, p(2.0, 1.5)),
        "symmetric: the middle by length"
    );
    assert!(middle.angle.abs() < 1e-9, "level at the top");
}
