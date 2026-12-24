use super::*;
use arq_geometry::{HatchArea, Islands};
use std::f64::consts::{FRAC_PI_2, FRAC_PI_4};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// Lines `across` apart at `angle`, with `dashes`.
fn family(angle: f64, across: f64, dashes: &[f64]) -> PatternLine {
    PatternLine::new(angle, p(0.0, 0.0), 0.0, across, dashes.to_vec()).unwrap()
}

/// How many families of `lines` keep their strokes at `scale`, and the tone
/// of the rest.
fn at(lines: &[PatternLine], scale: f64) -> (usize, f64) {
    let seen = seen(lines, level(scale));
    (seen.strokes.len(), seen.tone)
}

#[test]
fn a_level_is_half_a_doubling() {
    assert_eq!(level(1.0), 0);
    assert_eq!(level(1.41), 0);
    assert_eq!(level(1.42), 1);
    assert_eq!(level(2.0), 2);
    assert_eq!(level(0.99), -1);
    for scale in [1e-6, 0.3, 1.0, 7.0, 1e9] {
        let level = level(scale);
        assert!(lowest_scale(level) <= scale * (1.0 + 1e-12));
        assert!(lowest_scale(level + 1) > scale);
    }
}

#[test]
fn close_lines_become_a_tone_as_dark_as_they_were() {
    let lines = [family(0.0, 1.0, &[])];
    // Told apart ten pixels from one another, and still at three.
    assert_eq!(at(&lines, 10.0), (1, 0.0));
    assert_eq!(at(&lines, 3.0), (1, 0.0));
    // At two, half the area is ink, a level's middle more or less.
    let (strokes, tone) = at(&lines, 2.0);
    assert_eq!(strokes, 0);
    assert!((0.4..0.5).contains(&tone), "{tone}");
    // Closer than a pixel, all of it.
    assert_eq!(at(&lines, 0.5), (0, 1.0));
    // A slanted line a pixel wide across the screen is thinner.
    let (_, level) = at(&lines, 1.0);
    let (_, slanted) = at(&[family(FRAC_PI_4, 1.0, &[])], 1.0);
    assert!((slanted / level - FRAC_PI_4.cos()).abs() < 1e-9);
}

#[test]
fn close_lines_of_few_dashes_are_told_apart() {
    // As a pattern made from a drawing has them: a tenth of a pixel from
    // one another, a dash of 5 every 1000.
    let sparse = family(0.0, 0.1, &[5.0, -995.0]);
    assert_eq!(at(&[sparse], 1.0), (1, 0.0));
    // A hundred of them, each elsewhere, are not.
    let many: Vec<_> = (0..100).map(|_| family(0.0, 0.1, &[5.0, -995.0])).collect();
    let (strokes, tone) = at(&many, 1.0);
    assert!(strokes < 10 && tone > 0.9, "{strokes} {tone}");
}

#[test]
fn many_dots_are_a_tone_before_they_fill_the_area() {
    // A dot every ten pixels both ways; and every three.
    let dots = [family(0.0, 1.0, &[0.0, -1.0])];
    assert_eq!(at(&dots, 10.0), (1, 0.0));
    let (strokes, tone) = at(&dots, 3.0);
    assert_eq!(strokes, 0);
    assert!((0.05..0.2).contains(&tone), "{tone}");
}

#[test]
fn the_families_that_ink_most_give_way_first() {
    let dense = family(0.0, 0.5, &[]);
    let open = family(FRAC_PI_4, 20.0, &[]);
    let lines = [dense, open.clone()];
    let found = seen(&lines, 0);
    assert_eq!(found.strokes, [&open]);
    assert!(found.tone > 0.99);
    // Two alike go together: never a grid's lines one way.
    let grid = [family(0.0, 1.0, &[]), family(FRAC_PI_2, 1.0, &[])];
    assert_eq!(at(&grid, 6.0), (2, 0.0));
    let (strokes, tone) = at(&grid, 4.0);
    assert_eq!(strokes, 0);
    assert!((0.35..0.45).contains(&tone), "{tone}");
    // A line alone, which never repeats, is always one.
    assert_eq!(at(&[family(0.0, 0.0, &[])], 1e-9), (1, 0.0));
}

#[test]
fn strokes_past_the_limit_are_a_tone() {
    let square = [(0.0, 0.0), (9.0, 0.0), (9.0, 9.0), (0.0, 9.0)];
    let square = square.map(|(x, y)| (p(x, y), 0.0)).into();
    let pattern = |line| HatchPattern {
        area: HatchArea::new(vec![square], Islands::Normal)
            .unwrap()
            .into(),
        lines: vec![line],
    };
    let region = Bounds2::new(p(0.0, 0.0), p(9.0, 9.0));
    // Nine million rows with a dash in a million: too many to look at.
    let sparse = pattern(family(0.0, 1e-6, &[1.0, -1e6]));
    let (strokes, tone) = drawn(&sparse, 8, region);
    assert!(strokes.is_empty());
    assert!(tone > 0.05, "{tone}");
}

#[test]
fn a_tone_is_no_darker_than_its_hatch() {
    assert_eq!(tone_alpha(255, 1.0), 255);
    assert_eq!(tone_alpha(255, 0.5), 128);
    assert_eq!(tone_alpha(100, 0.5), 50);
    assert_eq!(tone_alpha(255, 0.0), 0);
}

#[test]
fn a_contour_leaves_out_what_is_shorter_than_a_pixel() {
    let square = [p(0.0, 0.0), p(10.0, 0.0), p(10.0, 10.0), p(0.0, 10.0)];
    let whole = contour(&square, 1.0);
    assert_eq!(whole.len(), 4);
    assert_eq!(whole[3], (square[3], square[0]));
    // A disc of radius 1 in 128 chords, half a unit at least each.
    let disc: Vec<_> = (0..128)
        .map(|i| {
            let a = f64::from(i) * std::f64::consts::TAU / 128.0;
            p(a.cos(), a.sin())
        })
        .collect();
    let few = contour(&disc, 0.5);
    assert!((10..=13).contains(&few.len()), "{}", few.len());
    assert!(few.windows(2).all(|w| w[0].1 == w[1].0));
    assert_eq!(few.last().unwrap().1, disc[0]);
    // All of it shorter: still something, never nothing.
    assert_eq!(contour(&disc, 100.0).len(), 1);
    assert!(contour(&[], 1.0).is_empty());
}
