use super::*;
use std::f64::consts::PI;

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

fn size([a, b, c]: &[Point2; 3]) -> f64 {
    (*b - *a).cross(*c - *a) / 2.0
}

/// The area its triangles cover, each run counterclockwise.
fn covered(area: &HatchArea) -> f64 {
    let sizes: Vec<f64> = area.filled(0.0).triangles.iter().map(size).collect();
    assert!(sizes.iter().all(|&s| s > 0.0), "{sizes:?}");
    sizes.iter().sum()
}

fn within([a, b, c]: &[Point2; 3], q: Point2) -> bool {
    [(a, b), (b, c), (c, a)]
        .iter()
        .all(|&(&u, &w)| (w - u).cross(q - u) > 0.0)
}

/// Three squares one inside another: 100, 64 and 4 in area.
fn nested(islands: Islands) -> HatchArea {
    let loops = vec![
        square(0.0, 0.0, 10.0),
        square(1.0, 1.0, 8.0),
        square(4.0, 4.0, 2.0),
    ];
    HatchArea::new(loops, islands).unwrap()
}

#[test]
fn a_square_is_two_triangles() {
    let area = HatchArea::new(vec![square(1.0, 2.0, 3.0)], Islands::Normal).unwrap();
    assert_eq!(area.filled(0.0).triangles.len(), 2);
    assert!((covered(&area) - 9.0).abs() < 1e-12);
    assert_eq!(area.bounds(), Bounds2::new(p(1.0, 2.0), p(4.0, 5.0)));
}

#[test]
fn islands_decide_what_is_filled() {
    for (islands, size, middle, ring) in [
        (Islands::Normal, 40.0, true, false),
        (Islands::Outer, 36.0, false, false),
        (Islands::Ignore, 100.0, true, true),
    ] {
        let area = nested(islands);
        assert!((covered(&area) - size).abs() < 1e-12, "{islands:?}");
        assert!(area.contains(p(0.5, 5.0)), "{islands:?}");
        assert_eq!(area.contains(p(5.0, 5.0)), middle, "{islands:?}");
        assert_eq!(area.contains(p(2.0, 5.0)), ring, "{islands:?}");
        assert!(!area.contains(p(-1.0, 5.0)) && !area.contains(p(11.0, 5.0)));
    }
}

#[test]
fn an_arc_is_filled_finely_and_held_exactly() {
    // A disc of radius 5 with a hole of radius 2 off its center.
    let loops = vec![circle(0.0, 0.0, 5.0), circle(1.0, 1.0, 2.0)];
    let area = HatchArea::new(loops, Islands::Normal).unwrap();
    let whole = PI * 21.0;
    let found = covered(&area);
    assert!((found - whole).abs() < 5e-4 * whole, "{found} for {whole}");
    // Its chords are within 0.03 % of the radius; what it holds, exact.
    assert!(area.contains(p(4.999_999, 0.0)) && !area.contains(p(5.000_001, 0.0)));
    assert!(area.contains(p(3.000_001, 1.0)) && !area.contains(p(2.999_999, 1.0)));
    // The box is the disc's, though both its vertices are on one level.
    let b = area.bounds();
    assert!(b.min().distance_to(p(-5.0, -5.0)) < 1e-12);
    assert!(b.max().distance_to(p(5.0, 5.0)) < 1e-12);
}

#[test]
fn a_clockwise_arc_bends_inwards() {
    // A square of 4 with its right side bent in by a half circle of radius 1.
    let mut loop_ = outline(&[
        (0.0, 0.0),
        (4.0, 0.0),
        (4.0, 1.0),
        (4.0, 3.0),
        (4.0, 4.0),
        (0.0, 4.0),
    ]);
    loop_[2].1 = -1.0;
    let area = HatchArea::new(vec![loop_], Islands::Normal).unwrap();
    assert!((covered(&area) - (16.0 - PI / 2.0)).abs() < 2e-3);
    assert!(!area.contains(p(3.5, 2.0)) && area.contains(p(2.9, 2.0)));
    // The points of its chords run on, never back.
    let outline = &area.filled(0.0).outlines[0];
    let longest = (0..outline.len())
        .map(|i| outline[i].distance_to(outline[(i + 1) % outline.len()]))
        .filter(|&d| d < 0.9)
        .fold(0.0, f64::max);
    assert!(longest < 0.05 && outline.len() == 6 + 63, "{longest}");
}

#[test]
fn a_loop_that_crosses_itself_fills_every_other_part() {
    // A bow tie: two triangles of 4 that meet at (2, 2)... and none twice.
    let area = HatchArea::new(
        vec![outline(&[(0.0, 0.0), (4.0, 4.0), (4.0, 0.0), (0.0, 4.0)])],
        Islands::Normal,
    )
    .unwrap();
    assert!((covered(&area) - 8.0).abs() < 1e-9);
    assert!(area.contains(p(1.0, 2.0)) && area.contains(p(3.0, 2.0)));
    assert!(!area.contains(p(2.0, 1.0)) && !area.contains(p(2.0, 3.0)));
}

#[test]
fn a_loop_of_nothing_is_no_area() {
    assert!(HatchArea::new(Vec::new(), Islands::Normal).is_none());
    assert!(HatchArea::new(vec![outline(&[(1.0, 1.0)])], Islands::Normal).is_none());
    // One with an area and one without: the first.
    let area = HatchArea::new(
        vec![outline(&[(90.0, 90.0)]), square(0.0, 0.0, 1.0)],
        Islands::Normal,
    );
    assert_eq!(area.unwrap().bounds().max(), p(1.0, 1.0));
    // Flat: nothing to fill, and no panic.
    let flat = HatchArea::new(vec![outline(&[(0.0, 0.0), (5.0, 0.0)])], Islands::Normal);
    assert!(flat.unwrap().filled(0.0).triangles.is_empty());
}

#[test]
fn a_pattern_is_drawn_inside_it() {
    let line = PatternLine::new(0.0, p(0.0, 0.0), 0.0, 1.0, Vec::new()).unwrap();
    let area = nested(Islands::Normal);
    let region = Bounds2::new(p(-1.0, 4.5), p(20.0, 5.5));
    let found = area.strokes([&line], Some(region), 10).unwrap();
    // At y = 5: 0 to 1, 4 to 6 and 9 to 10.
    assert_eq!(found.len(), 3);
    assert_eq!(area.strokes([&line], Some(region), 2), None);
}

#[test]
fn a_disc_seen_small_is_filled_with_few_chords() {
    let area = HatchArea::new(vec![circle(0.0, 0.0, 10.0)], Islands::Normal).unwrap();
    // 16 chords a turn stray 0.19 from a radius of 10.
    let rough = area.filled(0.2);
    assert_eq!(rough.outlines[0].len(), 16);
    assert!(rough.triangles.len() < 32);
    assert_eq!(area.filled(0.19).outlines[0].len(), 128);
    // Without arcs there is one way, however small it is seen.
    let square = HatchArea::new(vec![square(0.0, 0.0, 1.0)], Islands::Normal).unwrap();
    assert!(std::ptr::eq(square.filled(0.0), square.filled(9.0)));
}

/// A far away area is filled as one at the origin.
#[test]
fn a_far_area_keeps_its_shape() {
    let (x, y) = (650_000.0, 8_250_000.0);
    let loops = vec![circle(x, y, 0.5), square(x - 0.1, y - 0.1, 0.2)];
    let area = HatchArea::new(loops, Islands::Normal).unwrap();
    let wanted = PI * 0.25 - 0.04;
    assert!((covered(&area) - wanted).abs() < 1e-3 * wanted);
}

proptest::proptest! {
    /// Any loops, crossing or not: every point is in one triangle when the
    /// area holds it and in none when it does not.
    #[test]
    fn the_triangles_are_the_area(
        corners in proptest::collection::vec(
            proptest::collection::vec((0.0..10.0_f64, 0.0..10.0_f64), 3..8), 1..4),
        mode in 0..3_usize,
        points in proptest::collection::vec((0.0..10.0_f64, 0.0..10.0_f64), 40),
    ) {
        let islands = [Islands::Normal, Islands::Outer, Islands::Ignore][mode];
        let loops = corners.iter().map(|l| outline(l)).collect();
        let area = HatchArea::new(loops, islands).unwrap();
        for (x, y) in points {
            let q = p(x, y);
            let holds = area.filled(0.0).triangles.iter().filter(|t| within(t, q)).count();
            proptest::prop_assert_eq!(holds, usize::from(area.contains(q)), "{:?}", q);
        }
    }
}
