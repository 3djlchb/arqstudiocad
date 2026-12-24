use super::*;
use std::f64::consts::{FRAC_PI_2, FRAC_PI_4, PI};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn outline(points: &[(f64, f64)]) -> Vec<(Point2, f64)> {
    points.iter().map(|&(x, y)| (p(x, y), 0.0)).collect()
}

/// A square of side `side` with its lowest corner at (`x`, `y`).
fn square(x: f64, y: f64, side: f64) -> Vec<(Point2, f64)> {
    outline(&[(x, y), (x + side, y), (x + side, y + side), (x, y + side)])
}

fn circle(x: f64, y: f64, r: f64) -> Vec<(Point2, f64)> {
    vec![(p(x - r, y), 1.0), (p(x + r, y), 1.0)]
}

/// Lines at `angle`, `across` apart, the first through (`x`, `y`).
fn family(angle: f64, x: f64, y: f64, across: f64, dashes: &[f64]) -> PatternLine {
    PatternLine::new(angle, p(x, y), 0.0, across, dashes.to_vec()).unwrap()
}

fn strokes(
    loops: &[Vec<(Point2, f64)>],
    islands: Islands,
    line: PatternLine,
) -> Vec<PatternStroke> {
    pattern_strokes(loops, islands, &[line], None, 1_000_000).unwrap()
}

/// The strokes as `(x, y, x, y)`, rounded; a dot has its point twice.
fn drawn(strokes: &[PatternStroke]) -> Vec<[f64; 4]> {
    let round = |v: f64| (v * 1e6).round() / 1e6 + 0.0;
    strokes
        .iter()
        .map(|s| match *s {
            PatternStroke::Dash(a, b) => [a.x(), a.y(), b.x(), b.y()].map(round),
            PatternStroke::Dot(a) => [a.x(), a.y(), a.x(), a.y()].map(round),
        })
        .collect()
}

fn length(strokes: &[PatternStroke]) -> f64 {
    strokes
        .iter()
        .map(|s| match *s {
            PatternStroke::Dash(a, b) => a.distance_to(b),
            PatternStroke::Dot(_) => 0.0,
        })
        .sum()
}

#[test]
fn whole_lines_go_from_side_to_side() {
    let found = strokes(
        &[square(0.0, 0.0, 10.0)],
        Islands::Normal,
        family(0.0, 0.0, 1.0, 4.0, &[]),
    );
    assert_eq!(
        drawn(&found),
        [
            [0.0, 1.0, 10.0, 1.0],
            [0.0, 5.0, 10.0, 5.0],
            [0.0, 9.0, 10.0, 9.0]
        ]
    );
}

#[test]
fn dashes_start_at_the_base_and_are_cut_at_the_boundary() {
    // A dash of 3, a gap of 1, a dot, a gap of 1, from x = -4: periods at
    // -4, 1 and 6 of the square from 0 to 8.
    let line = family(0.0, -4.0, 2.0, 100.0, &[3.0, -1.0, 0.0, -1.0]);
    let found = strokes(&[square(0.0, 0.0, 8.0)], Islands::Normal, line);
    assert_eq!(
        drawn(&found),
        [
            [0.0, 2.0, 0.0, 2.0],
            [1.0, 2.0, 4.0, 2.0],
            [5.0, 2.0, 5.0, 2.0],
            [6.0, 2.0, 8.0, 2.0]
        ]
    );
}

#[test]
fn each_next_line_is_moved_along() {
    let line = PatternLine::new(0.0, p(0.0, 1.0), 2.0, 2.0, vec![2.0, -2.0]).unwrap();
    let found = strokes(&[square(0.0, 0.0, 4.0)], Islands::Normal, line);
    assert_eq!(drawn(&found), [[0.0, 1.0, 2.0, 1.0], [2.0, 3.0, 4.0, 3.0]]);
}

#[test]
fn islands_are_filled_as_the_hatch_says() {
    let loops = [
        square(0.0, 0.0, 10.0),
        square(2.0, 2.0, 6.0),
        square(4.0, 4.0, 2.0),
    ];
    let through = || family(0.0, 0.0, 5.0, 100.0, &[]);
    assert_eq!(
        drawn(&strokes(&loops, Islands::Normal, through())),
        [
            [0.0, 5.0, 2.0, 5.0],
            [4.0, 5.0, 6.0, 5.0],
            [8.0, 5.0, 10.0, 5.0]
        ]
    );
    assert_eq!(
        drawn(&strokes(&loops, Islands::Outer, through())),
        [[0.0, 5.0, 2.0, 5.0], [8.0, 5.0, 10.0, 5.0]]
    );
    assert_eq!(
        drawn(&strokes(&loops, Islands::Ignore, through())),
        [[0.0, 5.0, 10.0, 5.0]]
    );
}

#[test]
fn an_arc_is_met_exactly() {
    // Chords of a circle of radius 5: 6, 8, 10, 8, 6 long at 4, 3, 0…
    for (height, half) in [(4.0, 3.0), (3.0, 4.0), (0.0, 5.0), (-3.0, 4.0), (-4.0, 3.0)] {
        let line = family(0.0, 0.0, height, 100.0, &[]);
        let found = strokes(&[circle(0.0, 0.0, 5.0)], Islands::Normal, line);
        let [PatternStroke::Dash(a, b)] = found[..] else {
            panic!("{found:?} at {height}")
        };
        assert!((a.x() + half).abs() < 1e-12 && (b.x() - half).abs() < 1e-12);
    }
}

#[test]
fn an_arc_that_bends_inwards_is_left_out() {
    // A square of 10 whose lower side bends up into it, a half circle of 5.
    let mut bitten = square(0.0, 0.0, 10.0);
    bitten[0].1 = -1.0;
    let line = family(0.0, 0.0, 3.0, 100.0, &[]);
    let found = strokes(&[bitten], Islands::Normal, line);
    assert_eq!(drawn(&found), [[0.0, 3.0, 1.0, 3.0], [9.0, 3.0, 10.0, 3.0]]);
}

#[test]
fn a_nearly_straight_arc_is_its_chord() {
    for bulge in [1e-9, 1e-12, -1e-14, 3e-16] {
        let mut nearly = square(0.0, 0.0, 10.0);
        nearly[1].1 = bulge;
        let line = family(0.3, 0.0, 0.7, 100.0, &[]);
        let found = strokes(&[nearly], Islands::Normal, line);
        let [PatternStroke::Dash(_, b)] = found[..] else {
            panic!("{found:?} with {bulge}")
        };
        assert!((b.x() - 10.0).abs() < 1e-7, "{b:?} with {bulge}");
    }
}

#[test]
fn lines_through_corners_do_not_leak() {
    // Every third line runs through corners of the shapes.
    let diamond = outline(&[(0.0, 0.0), (3.0, 3.0), (0.0, 6.0), (-3.0, 3.0)]);
    let found = strokes(&[diamond], Islands::Normal, family(0.0, 0.0, 0.0, 1.0, &[]));
    assert_eq!(
        drawn(&found),
        [
            [-1.0, 1.0, 1.0, 1.0],
            [-2.0, 2.0, 2.0, 2.0],
            [-3.0, 3.0, 3.0, 3.0],
            [-2.0, 4.0, 2.0, 4.0],
            [-1.0, 5.0, 1.0, 5.0]
        ]
    );
    // Turned, the corners lie on the lines only up to rounding.
    let found = strokes(
        &[square(0.0, 0.0, 3.0)],
        Islands::Normal,
        family(FRAC_PI_4, 0.0, 0.0, 1.5 * 2f64.sqrt(), &[]),
    );
    assert!((length(&found) - 3.0 * 2f64.sqrt()).abs() < 1e-9);
}

#[test]
fn a_hatch_far_from_the_origin_is_the_same() {
    let (east, north) = (4_500_000.25, 9_100_000.5);
    let line =
        |x, y| PatternLine::new(0.7, p(x, y), 0.3, 0.45, vec![0.5, -0.2, 0.0, -0.2]).unwrap();
    let near = strokes(&[circle(3.0, 2.0, 4.0)], Islands::Normal, line(0.0, 0.0));
    let far = strokes(
        &[circle(east + 3.0, north + 2.0, 4.0)],
        Islands::Normal,
        line(east, north),
    );
    assert_eq!(near.len(), far.len());
    assert!(near.len() > 100);
    let ends = |s: &PatternStroke| match *s {
        PatternStroke::Dash(a, b) => (a, b),
        PatternStroke::Dot(a) => (a, a),
    };
    for (n, f) in near.iter().zip(&far) {
        for (n, f) in [(ends(n).0, ends(f).0), (ends(n).1, ends(f).1)] {
            assert!((f.x() - east - n.x()).abs() < 5e-9);
            assert!((f.y() - north - n.y()).abs() < 5e-9);
        }
    }
}

#[test]
fn a_region_shows_its_part_of_the_same_strokes() {
    let loops = [circle(0.0, 0.0, 10.0), square(-2.0, -2.0, 4.0)];
    let region = Bounds2::new(p(1.0, -3.0), p(7.0, 4.0));
    for angle in [0.0, 0.4, FRAC_PI_4, FRAC_PI_2, 2.5] {
        let line =
            PatternLine::new(angle, p(0.3, 0.2), 0.7, 0.9, vec![1.0, -0.5, 0.0, -0.4]).unwrap();
        let whole = strokes(&loops, Islands::Normal, line.clone());
        let part = pattern_strokes(&loops, Islands::Normal, &[line], Some(region), 1000).unwrap();
        // The whole hatch's strokes, each cut at the region's sides.
        let mut expected = 0.0;
        let mut dots = 0;
        for s in &whole {
            match *s {
                PatternStroke::Dot(a) => {
                    dots += usize::from(region.contains_point(a, crate::Tolerance::DEFAULT));
                }
                PatternStroke::Dash(a, b) => {
                    let (mut from, mut to) = (0.0_f64, 1.0_f64);
                    for (at, way, min, max) in [
                        (a.x(), b.x() - a.x(), 1.0, 7.0),
                        (a.y(), b.y() - a.y(), -3.0, 4.0),
                    ] {
                        if way.abs() < 1e-12 {
                            if at < min || at > max {
                                to = -1.0;
                            }
                            continue;
                        }
                        let (m, n) = ((min - at) / way, (max - at) / way);
                        from = from.max(m.min(n));
                        to = to.min(m.max(n));
                    }
                    expected += (to - from).max(0.0) * a.distance_to(b);
                }
            }
        }
        assert!(expected > 5.0 && dots > 3, "{angle}");
        assert!((length(&part) - expected).abs() < 1e-9, "{angle}");
        let found = part
            .iter()
            .filter(|s| matches!(s, PatternStroke::Dot(_)))
            .count();
        assert_eq!(found, dots, "{angle}");
        assert!(part.len() < whole.len());
    }
}

#[test]
fn a_far_region_is_empty_and_costs_nothing() {
    let region = Bounds2::new(p(50.0, 50.0), p(60.0, 60.0));
    let line = family(0.3, 0.0, 0.0, 1e-9, &[]);
    let loops = [square(0.0, 0.0, 10.0)];
    let found = pattern_strokes(&loops, Islands::Normal, &[line], Some(region), 10);
    assert_eq!(found, Some(Vec::new()));
}

#[test]
fn too_many_strokes_are_refused_without_making_them() {
    let loops = [square(0.0, 0.0, 10.0)];
    let count = |line: PatternLine, limit| {
        pattern_strokes(&loops, Islands::Normal, &[line], None, limit).map(|s| s.len())
    };
    // 0.5, 1.5 … 9.5: ten lines.
    assert_eq!(count(family(0.0, 0.0, 0.5, 1.0, &[]), 10), Some(10));
    assert_eq!(count(family(0.0, 0.0, 0.5, 1.0, &[]), 9), None);
    assert_eq!(
        count(family(0.0, 0.0, 0.5, 5.0, &[1.0, -1.0]), 10),
        Some(10)
    );
    assert_eq!(count(family(0.0, 0.0, 0.5, 5.0, &[1.0, -1.0]), 9), None);
    // These would take hours.
    assert_eq!(count(family(0.0, 0.0, 0.0, 1e-12, &[]), 1000), None);
    assert_eq!(
        count(family(0.0, 0.0, 0.0, 5.0, &[1e-13, -1e-13]), 1000),
        None
    );
    // Dashes too short to be strokes are not looked for one by one.
    assert_eq!(
        count(family(0.0, 0.0, 0.5, 100.0, &[1e-24, -1e-13]), 1000),
        None
    );
    // The limit is for all the families together.
    let two = [
        family(0.0, 0.0, 0.5, 1.0, &[]),
        family(FRAC_PI_2, 0.5, 0.0, 1.0, &[]),
    ];
    assert!(pattern_strokes(&loops, Islands::Normal, &two, None, 19).is_none());
    assert_eq!(
        pattern_strokes(&loops, Islands::Normal, &two, None, 20).map(|s| s.len()),
        Some(20)
    );
}

#[test]
fn the_way_to_the_next_line_may_be_either_way() {
    let loops = [circle(1.0, 1.0, 5.0)];
    let line =
        |along, across| PatternLine::new(0.6, p(0.2, 0.1), along, across, vec![1.0, -0.3]).unwrap();
    let up = strokes(&loops, Islands::Normal, line(0.4, 0.8));
    let down = strokes(&loops, Islands::Normal, line(-0.4, -0.8));
    assert!(up.len() > 20);
    assert_eq!(drawn(&up), drawn(&down));
}

#[test]
fn with_no_spacing_there_is_one_line() {
    let found = strokes(
        &[square(0.0, 0.0, 10.0)],
        Islands::Normal,
        family(0.0, 0.0, 4.0, 0.0, &[]),
    );
    assert_eq!(drawn(&found), [[0.0, 4.0, 10.0, 4.0]]);
}

#[test]
fn a_family_of_gaps_and_a_hatch_with_no_boundary_draw_nothing() {
    let gaps = family(0.0, 0.0, 0.5, 1.0, &[-1e-12]);
    assert!(strokes(&[square(0.0, 0.0, 10.0)], Islands::Normal, gaps).is_empty());
    let line = family(0.0, 0.0, 0.5, 1.0, &[]);
    assert!(strokes(&[], Islands::Normal, line.clone()).is_empty());
    assert!(strokes(&[Vec::new(), outline(&[(1.0, 1.0)])], Islands::Normal, line).is_empty());
}

#[test]
fn the_offset_of_a_dwg_is_the_same_family() {
    // ANSI31 as AutoCAD keeps it: 45°, the next line up and to the left.
    let step = 3.175 / 2f64.sqrt();
    let offset = Vector2::new(-step, step).unwrap();
    let line = PatternLine::with_offset(FRAC_PI_4, p(1.0, 2.0), offset, Vec::new()).unwrap();
    assert!(line.along().abs() < 1e-12 && (line.across() - 3.175).abs() < 1e-12);
    let back = line.offset().unwrap();
    assert!((back.x() + step).abs() < 1e-12 && (back.y() - step).abs() < 1e-12);
}

#[test]
fn a_pattern_is_placed_at_its_scale_angle_and_origin() {
    let line = PatternLine::new(0.1, p(2.0, 3.0), 0.5, 1.5, vec![1.0, -2.0, 0.0]).unwrap();
    let placed = line.placed(2.0, FRAC_PI_2, p(10.0, 20.0)).unwrap();
    assert!((placed.angle() - 0.1 - FRAC_PI_2).abs() < 1e-12);
    assert!((placed.base().x() - 4.0).abs() < 1e-12);
    assert!((placed.base().y() - 24.0).abs() < 1e-12);
    assert_eq!((placed.along(), placed.across()), (1.0, 3.0));
    assert_eq!(placed.dashes(), [2.0, -4.0, 0.0]);
    for scale in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        assert_eq!(
            line.placed(scale, 0.0, p(0.0, 0.0)),
            Err(GeometryError::InvalidScale)
        );
    }
}

#[test]
fn values_that_are_not_finite_are_refused() {
    let new = |angle, along, across, dash| {
        PatternLine::new(angle, p(0.0, 0.0), along, across, vec![1.0, dash]).is_ok()
    };
    assert!(new(0.0, 0.0, 1.0, -1.0));
    assert!(!new(f64::NAN, 0.0, 1.0, -1.0));
    assert!(!new(0.0, f64::INFINITY, 1.0, -1.0));
    assert!(!new(0.0, 0.0, f64::NAN, -1.0));
    assert!(!new(0.0, 0.0, 1.0, f64::NEG_INFINITY));
}

/// Whether `line`, drawn over 3 by 3 tiles, has the dash from `a` to `b` in
/// each and nothing else.
fn tiles_hold(line: PatternLine, a: (f64, f64), b: (f64, f64), w: f64, h: f64) {
    let area = outline(&[
        (-5.0 * w, -5.0 * h),
        (8.0 * w, -5.0 * h),
        (8.0 * w, 8.0 * h),
        (-5.0 * w, 8.0 * h),
    ]);
    let found = strokes(&[area], Islands::Normal, line);
    let near = |p: Point2, x: f64, y: f64| (p.x() - x).hypot(p.y() - y) < 1e-6;
    for i in 0..3 {
        for j in 0..3 {
            let (x, y) = (f64::from(i) * w, f64::from(j) * h);
            let ours = found.iter().filter(|s| match **s {
                PatternStroke::Dash(p, q) => {
                    let (a, b) = ((a.0 + x, a.1 + y), (b.0 + x, b.1 + y));
                    (near(p, a.0, a.1) && near(q, b.0, b.1))
                        || (near(p, b.0, b.1) && near(q, a.0, a.1))
                }
                PatternStroke::Dot(p) => near(p, a.0 + x, a.1 + y),
            });
            assert_eq!(ours.count(), 1, "tile {i}, {j}: {a:?} {b:?}");
        }
    }
    // One for each of the 169 tiles, but for those the outline cuts.
    let one = (a.0 - b.0).hypot(a.1 - b.1);
    let whole = length(&found);
    assert!(
        (whole - 169.0 * one).abs() <= 14.0 * one + 1e-6,
        "{whole} {one}"
    );
}

#[test]
fn a_dash_is_repeated_in_every_tile() {
    let (w, h) = (24.0, 10.0);
    for (a, b) in [
        ((2.0, 3.0), (9.0, 3.0)),
        ((9.0, 3.0), (2.0, 3.0)),
        ((5.0, 1.0), (5.0, 8.0)),
        ((5.0, 8.0), (5.0, 1.0)),
        ((1.0, 1.0), (13.0, 6.0)),
        ((3.0, 9.0), (6.0, 1.5)),
        ((20.0, 2.0), (4.0, 7.0)),
        ((4.0, 7.0), (4.0, 7.0)),
        ((11.0, 9.0), (8.0, 4.0)),
    ] {
        let (line, turned) = PatternLine::tiled(p(a.0, a.1), p(b.0, b.1), w, h).unwrap();
        assert_eq!(turned, 0.0, "{a:?} {b:?}");
        tiles_hold(line, a, b, w, h);
    }
}

#[test]
fn a_dash_as_long_as_its_way_is_a_whole_line() {
    let whole = |a: (f64, f64), b: (f64, f64)| {
        let (line, turned) = PatternLine::tiled(p(a.0, a.1), p(b.0, b.1), 6.0, 4.0).unwrap();
        assert_eq!(turned, 0.0);
        line.dashes().is_empty()
    };
    assert!(whole((1.0, 1.0), (7.0, 1.0)));
    assert!(whole((0.0, 0.0), (6.0, 4.0)));
    assert!(!whole((0.0, 0.0), (5.9, 0.0)));
}

#[test]
fn a_dash_that_does_not_repeat_is_turned_a_little() {
    // The golden ratio is the hardest to come near to.
    let slope = f64::midpoint(1.0, 5f64.sqrt());
    let (a, b) = (p(1.0, 1.0), p(5.0, 1.0 + 4.0 * slope));
    let (line, turned) = PatternLine::tiled(a, b, 10.0, 10.0).unwrap();
    assert!(turned > 0.0 && turned < 1e-3, "{turned}");
    assert!(((line.angle() - slope.atan()).abs() - turned).abs() < 1e-9);
    // About its middle, as long as it was.
    let length = a.distance_to(b);
    assert!((line.dashes()[0] - length).abs() < 1e-9);
    let middle = line.base() + Vector2::from_polar(length / 2.0, line.angle()).unwrap();
    assert!(middle.distance_to(p(3.0, 1.0 + 2.0 * slope)) < 1e-9);
}

#[test]
fn a_tile_has_two_sides() {
    for (w, h) in [
        (0.0, 1.0),
        (1.0, -1.0),
        (f64::NAN, 1.0),
        (1.0, f64::INFINITY),
    ] {
        assert!(PatternLine::tiled(p(0.0, 0.0), p(1.0, 0.0), w, h).is_err());
    }
}

proptest::proptest! {
    /// Fine lines measure the area: their length times their spacing. So no
    /// line leaks out of the boundary and none is missing, whatever the
    /// outline's arcs, the angle and the island.
    #[test]
    fn the_strokes_measure_the_area(
        // Not so far apart, nor so bent, that two arcs of the outline cross.
        radii in proptest::collection::vec((3.0..6.0_f64, -0.25..0.25_f64), 5..9),
        angle in 0.0..PI,
        base in (-1.0..1.0_f64, -1.0..1.0_f64),
    ) {
        let n = radii.len();
        let vertices: Vec<(Point2, f64)> = radii
            .iter()
            .enumerate()
            .map(|(i, &(r, bulge))| {
                let turn = 2.0 * PI * i as f64 / n as f64;
                (p(r * turn.cos(), r * turn.sin()), bulge)
            })
            .collect();
        let mut area = 0.0;
        for (i, &(a, bulge)) in vertices.iter().enumerate() {
            let b = vertices[(i + 1) % n].0;
            area += (a.x() * b.y() - a.y() * b.x()) / 2.0;
            if let Ok((arc, backward)) = Arc::from_bulge(a, b, bulge) {
                let part = arc.radius().powi(2) / 2.0 * (arc.sweep() - arc.sweep().sin());
                area += if backward { -part } else { part };
            }
        }
        let hole = circle(0.1, -0.2, 0.3);
        area -= PI * 0.09;
        let spacing = 0.01;
        let line = family(angle, base.0, base.1, spacing, &[]);
        let found = strokes(&[vertices, hole], Islands::Normal, line);
        let measured = length(&found) * spacing;
        proptest::prop_assert!((measured - area).abs() < 0.02 * area, "{measured} for {area}");
    }
}
