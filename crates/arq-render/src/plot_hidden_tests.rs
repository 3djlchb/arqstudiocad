//! Hidden viewports on paper (a submodule of `plot_hidden`).

use arq_core::{Document, PlanGeometry};
use arq_geometry::{Geometry2, Point2, Point3};

use super::*;
use crate::plot::PlotStep;
use crate::plot::tests::{LOOK, Mark, Written};
use crate::{View, VisualStyle};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn p3(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

/// The straight pieces drawn of `doc` from above, in its own units.
fn pieces(doc: &Document) -> Vec<([f64; 2], [f64; 2])> {
    let onto = Onto {
        middle: (0.0, 0.0),
        at: (150.0, 150.0),
        scale: 2.0,
        seen: [0.0, 0.0, 300.0, 300.0],
        tall: 300.0,
    };
    let scene = Scene::build_in_style(doc, View::Top, VisualStyle::Hidden);
    let mut sink = Written::default();
    plot_hidden(&scene, &onto, &LOOK, &mut sink);
    let back = |p: [f64; 2]| p.map(|v| (v - 150.0) / 2.0);
    let mut out = Vec::new();
    for mark in &sink.marks {
        let Mark::Stroke(_, _, _, path) = mark else {
            panic!("only lines: {mark:?}")
        };
        let (mut began, mut at) = ([0.0; 2], [0.0; 2]);
        for step in path {
            match *step {
                PlotStep::Move(p) => (began, at) = (p, p),
                PlotStep::Line(p) => {
                    out.push((back(at), back(p)));
                    at = p;
                }
                PlotStep::Close => out.push((back(at), back(began))),
                PlotStep::Curve(..) => panic!("chords"),
            }
        }
    }
    out
}

/// How much of the row at `y` is drawn, from and to.
fn row(pieces: &[([f64; 2], [f64; 2])], y: f64) -> Vec<(f64, f64)> {
    let on = |p: [f64; 2]| (p[1] - y).abs() < 1e-6;
    let mut found: Vec<_> = pieces
        .iter()
        .filter(|(a, b)| on(*a) && on(*b) && (a[0] - b[0]).abs() > 0.01)
        .map(|(a, b)| (a[0].min(b[0]), a[0].max(b[0])))
        .collect();
    found.sort_by(|a, b| a.0.total_cmp(&b.0));
    found
}

#[test]
fn a_line_under_a_box_is_cut_where_the_box_begins() {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    doc.add_box(p3(-10.0, -10.0, 0.0), p3(10.0, 10.0, 10.0))
        .unwrap();
    let line = arq_geometry::Line::new(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap();
    let pieces = pieces(&doc);
    let line = row(&pieces, 0.5);
    let [left, right] = line[..] else {
        panic!("two parts: {line:?}")
    };
    // A dot is 0.12 units here.
    assert_eq!((left.0, right.1), (-40.0, 40.0));
    assert!((left.1 + 10.0).abs() < 0.3, "{left:?}");
    assert!((right.0 - 10.0).abs() < 0.3, "{right:?}");
    // The box's own edges are whole.
    for y in [-10.0, 10.0] {
        let edge = row(&pieces, y);
        assert!(
            !edge.is_empty() && edge.iter().all(|e| *e == (-10.0, 10.0)),
            "{edge:?}"
        );
    }
}

#[test]
fn what_nothing_covers_is_whole() {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    for i in 0..20 {
        let y = f64::from(i) * 2.03 - 20.0;
        let line = arq_geometry::Line::new(p(-50.0, y), p(50.0, y)).unwrap();
        doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
            .unwrap();
    }
    let pieces = pieces(&doc);
    assert_eq!(pieces.len(), 20);
    assert!(pieces.iter().all(|(a, b)| a[0] == -50.0 && b[0] == 50.0));
}

#[test]
fn a_silhouette_is_drawn_where_it_is() {
    let mut doc = Document::new();
    doc.add_sphere(p3(0.0, 0.0, 0.0), 20.0).unwrap();
    let pieces = pieces(&doc);
    let off = |p: &[f64; 2]| (p[0].hypot(p[1]) - 20.0).abs();
    let round: Vec<_> = pieces
        .iter()
        .filter(|(a, b)| off(a) < 0.05 && off(b) < 0.05)
        .collect();
    let long: f64 = round
        .iter()
        .map(|(a, b)| (a[0] - b[0]).hypot(a[1] - b[1]))
        .sum();
    let around = 2.0 * std::f64::consts::PI * 20.0;
    assert!(long > around * 0.98, "{long} of {around}");
}

#[test]
fn stretches_join_and_slivers_go() {
    let tidied = |mut seen: Vec<(f64, f64)>| {
        tidy(&mut seen, 100.0);
        seen
    };
    assert_eq!(
        tidied(vec![(0.5, 0.7), (0.0, 0.3)]),
        [(0.0, 0.3), (0.5, 0.7)]
    );
    assert_eq!(tidied(vec![(0.01, 0.3), (0.31, 0.99)]), [(0.0, 1.0)]);
    assert_eq!(tidied(vec![(0.4, 0.41)]), []);
}
