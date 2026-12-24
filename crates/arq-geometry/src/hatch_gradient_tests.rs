use std::f64::consts::{FRAC_PI_2, PI};

use super::*;
use crate::hatch::Islands;

const FIGURES: [GradientFigure; 5] = [
    GradientFigure::Linear,
    GradientFigure::Cylinder,
    GradientFigure::Spherical,
    GradientFigure::Hemispherical,
    GradientFigure::Curved,
];

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// 60 wide and 80 high around (100, 200), with a hole of 10 by 10.
fn frame() -> Arc<HatchArea> {
    let ring = |w: f64, h: f64| {
        [(-w, -h), (w, -h), (w, h), (-w, h)]
            .map(|(x, y)| (p(100.0 + x, 200.0 + y), 0.0))
            .to_vec()
    };
    Arc::new(HatchArea::new(vec![ring(30.0, 40.0), ring(5.0, 5.0)], Islands::Normal).unwrap())
}

fn plain(figure: GradientFigure) -> Gradient {
    Gradient {
        figure,
        inverted: false,
        angle: 0.0,
        mirrored: false,
        shift: 0.0,
    }
}

/// The shade at (`x`, `y`) of the frame, from -1 to 1 each way.
fn at(gradient: Gradient, x: f64, y: f64) -> f64 {
    let made = HatchGradient::new(frame(), gradient).unwrap();
    made.shade(p(100.0 + 30.0 * x, 200.0 + 40.0 * y))
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

#[test]
fn each_figure_has_its_colors_where_it_should() {
    // The second color (1) and the first (0), and half way.
    let g = |figure, x, y| at(plain(figure), x, y);
    use GradientFigure::*;
    for y in [-1.0, 0.3, 1.0] {
        assert!(near(g(Linear, -1.0, y), 0.0) && near(g(Linear, 1.0, y), 1.0));
        assert!(near(g(Linear, 0.5, y), 0.75));
        for x in [-1.0, 1.0] {
            assert!(near(g(Cylinder, x, y), 0.0));
            assert!(near(g(Cylinder, 0.6 * x, y), 0.5));
            assert!(near(g(Cylinder, 0.2 * x, y), 1.0));
        }
        assert!(near(g(Cylinder, 0.0, y), 1.0));
    }
    assert!(near(g(Spherical, 0.0, 0.0), 1.0));
    for corner in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)] {
        assert!(near(g(Spherical, corner.0, corner.1), 0.0));
    }
    // Round: as far to the right as up, the same.
    assert!(near(g(Spherical, 0.8, 0.0), g(Spherical, 0.0, 0.6)));
    assert!(near(g(Hemispherical, 0.0, -1.0), 1.0));
    assert!(near(g(Hemispherical, 1.0, 1.0), 0.0) && g(Hemispherical, 0.0, 1.0) > 0.005);
    assert!(near(
        g(Hemispherical, 1.0, -1.0),
        g(Hemispherical, 0.0, -0.25)
    ));
    assert!(near(g(Curved, 0.0, -1.0), 1.0) && near(g(Curved, 1.0, -1.0), 1.0));
    assert!(near(g(Curved, 1.0, 1.0), 0.0) && g(Curved, 0.0, 1.0) < 0.05);
    assert!(g(Curved, 0.0, 0.0) > g(Curved, 1.0, 0.0) + 0.05);
}

#[test]
fn an_inverted_one_changes_its_colors_over() {
    for figure in FIGURES {
        let inverted = Gradient {
            inverted: true,
            ..plain(figure)
        };
        for (x, y) in [(-0.7, -0.9), (0.0, 0.2), (0.4, 0.8)] {
            assert!(near(at(inverted, x, y), 1.0 - at(plain(figure), x, y)));
        }
    }
}

#[test]
fn it_is_turned_within_the_box_turned_as_it_is() {
    let turned = |figure, angle, mirrored| Gradient {
        angle,
        mirrored,
        ..plain(figure)
    };
    use GradientFigure::*;
    // From the bottom to the top.
    let up = turned(Linear, FRAC_PI_2, false);
    assert!(near(at(up, 0.9, -1.0), 0.0) && near(at(up, 0.9, 1.0), 1.0));
    // At 45° it goes from one corner to the other: 1 only there.
    let slanted = turned(Linear, PI / 4.0, false);
    assert!(near(at(slanted, -1.0, -1.0), 0.0) && near(at(slanted, 1.0, 1.0), 1.0));
    assert!(near(at(slanted, 0.0, 0.0), 0.5));
    // Its bottom is a quarter turn behind its angle: at the right.
    let sideways = turned(Hemispherical, FRAC_PI_2, false);
    assert!(near(at(sideways, 1.0, 0.0), 1.0));
    // And at the left for its mirror image; upside down for a plain one's.
    assert!(near(
        at(turned(Hemispherical, FRAC_PI_2, true), -1.0, 0.0),
        1.0
    ));
    assert!(near(at(turned(Hemispherical, 0.0, true), 0.0, 1.0), 1.0));
}

#[test]
fn a_turned_one_reaches_both_ends_of_a_lopsided_area() {
    // A right angle at the origin: along 45° it goes from there to the
    // middle of its long side, not to the far corner of its box.
    let corners = [(0.0, 0.0), (10.0, 0.0), (0.0, 10.0)].map(|(x, y)| (p(x, y), 0.0));
    let area = Arc::new(HatchArea::new(vec![corners.to_vec()], Islands::Normal).unwrap());
    let turned = Gradient {
        angle: PI / 4.0,
        ..plain(GradientFigure::Linear)
    };
    let made = HatchGradient::new(area, turned).unwrap();
    assert!(near(made.shade(p(0.0, 0.0)), 0.0) && near(made.shade(p(5.0, 5.0)), 1.0));
}

#[test]
fn a_shifted_one_moves_up_and_to_the_left() {
    let shifted = |figure, shift| Gradient {
        shift,
        ..plain(figure)
    };
    use GradientFigure::*;
    assert!(near(at(shifted(Spherical, 1.0), -0.5, 0.5), 1.0));
    assert!(near(at(shifted(Spherical, 1.0), 1.0, -1.0), 0.0));
    assert!(near(at(shifted(Spherical, 0.5), -0.25, 0.25), 1.0));
    assert!(near(at(shifted(Cylinder, 1.0), -0.5, 0.0), 1.0));
    assert!(near(at(shifted(Cylinder, 1.0), 0.7, 0.0), 0.0));
    // It starts part of the way along, and ends sooner.
    assert!(near(at(shifted(Linear, 1.0), -1.0, 0.0), 0.25));
    assert!(near(at(shifted(Linear, 1.0), 0.5, 0.0), 1.0));
    // No more than all of it, and nothing that is no number.
    let most = at(shifted(Spherical, 9.0), 0.2, 0.1);
    assert!(near(most, at(shifted(Spherical, 1.0), 0.2, 0.1)));
    assert!(HatchGradient::new(frame(), shifted(Linear, f64::NAN)).is_none());
    let nowhere = Gradient {
        angle: f64::INFINITY,
        ..plain(Linear)
    };
    assert!(HatchGradient::new(frame(), nowhere).is_none());
}

/// Twice the area of a triangle, positive when counterclockwise.
fn twice([a, b, c]: [Point2; 3]) -> f64 {
    (b - a).cross(c - a)
}

#[test]
fn its_triangles_fill_the_area_and_no_more() {
    for figure in FIGURES {
        for shift in [0.0, 1.0] {
            let gradient = Gradient {
                angle: 0.4,
                shift,
                ..plain(figure)
            };
            let made = HatchGradient::new(frame(), gradient).unwrap();
            for error in [0.0, 100.0] {
                let triangles = &made.shaded(error).triangles;
                assert!(triangles.iter().all(|t| twice(t.corners) > 0.0));
                let sum: f64 = triangles.iter().map(|t| twice(t.corners) / 2.0).sum();
                assert!((sum - 4700.0).abs() < 1e-6, "{figure:?}: {sum}");
            }
        }
    }
}

#[test]
fn between_its_corners_a_triangle_keeps_to_the_shade() {
    for figure in FIGURES {
        for shift in [0.0, 1.0] {
            let gradient = Gradient {
                angle: 0.4,
                shift,
                ..plain(figure)
            };
            let made = HatchGradient::new(frame(), gradient).unwrap();
            let worst = |error| {
                let strays = made.shaded(error).triangles.iter().map(|t| {
                    let [a, b, c] = t.corners;
                    let middle = a.lerp(b, 0.5).lerp(c, 1.0 / 3.0);
                    let even: f64 = t.shades.iter().sum::<f64>() / 3.0;
                    (even - made.shade(middle)).abs()
                });
                strays.fold(0.0, f64::max)
            };
            // 4 of the 255 steps of a color; 12 when it is seen small.
            assert!(worst(0.0) < 0.016, "{figure:?}: {}", worst(0.0));
            assert!(worst(100.0) < 0.048, "{figure:?}: {}", worst(100.0));
            let (fine, rough) = (
                made.shaded(0.0).triangles.len(),
                made.shaded(100.0).triangles.len(),
            );
            assert!(rough <= fine && fine < 6000, "{figure:?}: {rough}, {fine}");
        }
    }
}

#[test]
fn a_plain_one_needs_no_more_triangles_than_a_solid() {
    let made = HatchGradient::new(frame(), plain(GradientFigure::Linear)).unwrap();
    assert_eq!(
        made.shaded(0.0).triangles.len(),
        frame().filled(0.0).triangles.len()
    );
}

#[test]
fn an_outline_is_cut_where_its_shade_bends() {
    let lower = |figure| {
        let made = HatchGradient::new(frame(), plain(figure)).unwrap();
        let shaded = made.shaded(0.0);
        assert_eq!(shaded.outlines.len(), 2);
        // Closed, without its first point again, each with its shade.
        let outer = &shaded.outlines[0];
        assert_ne!(outer[0].0, outer.last().unwrap().0);
        assert!(outer.iter().all(|&(q, shade)| near(shade, made.shade(q))));
        // Its lower side, from (70, 160) to (130, 160), in order.
        let end = outer.iter().position(|&(q, _)| q == p(130.0, 160.0));
        outer[..=end.unwrap()].to_vec()
    };
    let ends: Vec<_> = lower(GradientFigure::Linear).iter().map(|v| v.0).collect();
    assert_eq!(ends, [p(70.0, 160.0), p(130.0, 160.0)]);
    // Some where it bends: 6 to either side of the middle.
    let points = lower(GradientFigure::Cylinder);
    assert_eq!(points[0].0, p(70.0, 160.0));
    assert!(points.windows(2).all(|w| w[0].0.x() < w[1].0.x()));
    for bend in [94.0, 106.0] {
        assert!(points.iter().any(|(q, _)| (q.x() - bend).abs() < 1.0));
    }
    assert!(points.len() < 40, "{}", points.len());
}

#[test]
fn a_flat_area_does_not_divide_by_nothing() {
    let flat = vec![vec![(p(0.0, 0.0), 0.0), (p(10.0, 0.0), 0.0)]];
    let area = Arc::new(HatchArea::new(flat, Islands::Normal).unwrap());
    for figure in FIGURES {
        let made = HatchGradient::new(area.clone(), plain(figure)).unwrap();
        assert!(made.shaded(0.0).triangles.is_empty());
        assert!((0.0..=1.0).contains(&made.shade(p(5.0, 0.0))));
    }
}
