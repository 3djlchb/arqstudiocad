//! Tests of the plan turned (a submodule of `turned`).

use std::f64::consts::FRAC_PI_2;

use arq_core::{Color, KeptView, Marker, MarkerSize};
use arq_geometry::{Circle, HatchArea, HatchPattern, Islands, Line, PatternLine};

use super::*;
use crate::{Scene, View, VisualStyle};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn item(shape: Shape) -> DrawItem {
    DrawItem {
        shape,
        color: Color::Index(1),
        linetype: None,
        run: None,
    }
}

fn near(a: Point2, b: Point2) -> bool {
    a.distance_to(b) < 1e-9
}

/// `shape` a quarter turn counterclockwise.
fn quarter(shape: Shape) -> Shape {
    let mut all = turn(vec![item(shape)], FRAC_PI_2);
    assert_eq!(all.len(), 1);
    all.remove(0).shape
}

#[test]
fn every_shape_is_turned() {
    let Shape::Line(line) = quarter(Shape::Line(Line::new(p(1.0, 0.0), p(3.0, 1.0)).unwrap()))
    else {
        panic!("a line")
    };
    assert!(near(line.start(), p(0.0, 1.0)) && near(line.end(), p(-1.0, 3.0)));
    let Shape::Circle(c) = quarter(Shape::Circle(Circle::new(p(2.0, 0.0), 5.0).unwrap())) else {
        panic!("a circle, not its chords")
    };
    assert!(near(c.center(), p(0.0, 2.0)) && c.radius() == 5.0);
    let Shape::Point(at) = quarter(Shape::Point(p(1.0, 0.0))) else {
        panic!("a point")
    };
    assert!(near(at, p(0.0, 1.0)));
    let marker = Marker {
        at: p(1.0, 0.0),
        mode: 34,
        size: MarkerSize::Units(2.0),
    };
    let Shape::Marker(m) = quarter(Shape::Marker(marker)) else {
        panic!("a marker")
    };
    assert!(
        near(m.at, p(0.0, 1.0)) && m.mode == 34,
        "its figure upright"
    );
    let Shape::Text(b) = quarter(Shape::Text(Bounds2::new(p(0.0, 0.0), p(4.0, 1.0)))) else {
        panic!("a text's box")
    };
    assert!(near(b.min(), p(-1.0, 0.0)) && near(b.max(), p(0.0, 4.0)));
    let Shape::Triangle(t) = quarter(Shape::Triangle([p(0.0, 0.0), p(1.0, 0.0), p(0.0, 1.0)]))
    else {
        panic!("a triangle")
    };
    assert!(near(t[1], p(0.0, 1.0)) && near(t[2], p(-1.0, 0.0)));
}

#[test]
fn a_hatch_is_turned_with_its_lines() {
    let square = vec![
        (p(0.0, 0.0), 0.0),
        (p(4.0, 0.0), 0.5),
        (p(4.0, 2.0), 0.0),
        (p(0.0, 2.0), 0.0),
    ];
    let area = Arc::new(HatchArea::new(vec![square], Islands::Normal).unwrap());
    let lines = vec![PatternLine::new(0.0, p(1.0, 0.5), 0.25, 0.5, vec![0.5, -0.25]).unwrap()];
    let pattern = HatchPattern {
        area: area.clone(),
        lines,
    };
    let Shape::Pattern(turned) = quarter(Shape::Pattern(Arc::new(pattern.clone()))) else {
        panic!("a pattern")
    };
    assert!((turned.lines[0].angle() - FRAC_PI_2).abs() < 1e-12);
    assert!(near(turned.lines[0].base(), p(-0.5, 1.0)));
    // The very strokes, turned.
    let strokes = |h: &HatchPattern| h.area.strokes(&h.lines, None, 1000).unwrap();
    let t = Transform2::rotation(Point2::ORIGIN, FRAC_PI_2).unwrap();
    let (before, after) = (strokes(&pattern), strokes(&turned));
    assert!(!before.is_empty() && before.len() == after.len());
    let length =
        |s: &[arq_geometry::PatternStroke]| s.iter().map(|s| format!("{s:?}").len()).count();
    assert_eq!(length(&before), length(&after));
    let Shape::Fill(fill) = quarter(Shape::Fill(area)) else {
        panic!("a fill")
    };
    // Its arc, which reaches past x = 4, now reaches past y = 4.
    assert!(fill.contains(t.apply_point(p(4.3, 1.0))));
    assert!(!fill.contains(p(4.3, 1.0)));
}

#[test]
fn a_view_turned_shows_the_plan_turned() {
    let kept = |twist| KeptView {
        direction: [0.0, 0.0, 1.0],
        target: [3.0, 0.0, 0.0],
        twist,
        center: (1.0, 0.0),
        height: 10.0,
    };
    assert_eq!(View::through(kept(0.0)), Some(View::Top));
    assert_eq!(
        View::through(kept(std::f64::consts::TAU)),
        Some(View::Top),
        "a whole turn is none"
    );
    let view = View::through(kept(FRAC_PI_2)).unwrap();
    assert!((view.plan_turn().unwrap() - FRAC_PI_2).abs() < 1e-12);
    let at = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    // What was at the right is seen above.
    let (u, v) = view.project(at(1.0, 0.0, 0.0));
    assert!(u.abs() < 1e-12 && (v - 1.0).abs() < 1e-12);
    let (u, v) = view.middle_of(kept(FRAC_PI_2));
    assert!((u - 1.0).abs() < 1e-12 && (v - 3.0).abs() < 1e-12);
    // Any other direction turns too, its own up no longer up.
    let side = View::through(KeptView {
        direction: [0.0, -1.0, 0.0],
        ..kept(FRAC_PI_2)
    })
    .unwrap();
    assert_eq!(side.plan_turn(), None);
    let (u, v) = side.project(at(0.0, 0.0, 1.0));
    assert!((u + 1.0).abs() < 1e-12 && v.abs() < 1e-12);
    assert_eq!(
        View::through(KeptView {
            direction: [0.0; 3],
            ..kept(0.0)
        }),
        None
    );

    let mut cad = arq_core::CadDocument::new();
    cad.add_circle(p(10.0, 0.0), 2.0).unwrap();
    let scene = Scene::build_in_style(cad.document(), view, VisualStyle::Wireframe);
    let bounds = scene.bounds().unwrap();
    assert!(near(bounds.center(), p(0.0, 10.0)));
    assert!((bounds.width() - 4.0).abs() < 1e-9, "still a circle");
}
