//! Tests of the point markers (a submodule of `markers`).

use arq_core::{Marker, MarkerSize};
use arq_geometry::Point2;

use super::*;

fn marker(mode: i16, size: MarkerSize) -> Marker {
    Marker {
        at: Point2::new(10.0, 20.0).unwrap(),
        mode,
        size,
    }
}

/// A 200 × 100 view of (10, 20), two pixels a unit.
fn camera() -> Camera {
    let mut camera = Camera::new(200, 100);
    camera.show((10.0, 20.0), 50.0);
    camera
}

#[test]
fn a_point_sized_by_the_view_keeps_its_pixels_whatever_the_zoom() {
    let m = marker(2, MarkerSize::View(0.1));
    let mut camera = camera();
    assert!(
        (half_pixels(&m, &camera) - 5.0).abs() < 1e-9,
        "10 % of 100 pixels"
    );
    camera.zoom_at(100.0, 50.0, 4.0);
    assert!((half_pixels(&m, &camera) - 5.0).abs() < 1e-9);
    camera.resize(200, 300);
    assert!(
        (half_pixels(&m, &camera) - 15.0).abs() < 1e-9,
        "the view's height"
    );
}

#[test]
fn a_point_sized_in_units_zooms_with_the_drawing() {
    let m = marker(2, MarkerSize::Units(4.0));
    let mut camera = camera();
    assert!(
        (half_pixels(&m, &camera) - 4.0).abs() < 1e-9,
        "2 units, 2 pixels each"
    );
    camera.zoom_at(100.0, 50.0, 2.0);
    assert!((half_pixels(&m, &camera) - 8.0).abs() < 1e-9);
}

#[test]
fn the_figure_lies_round_the_point_on_screen() {
    let camera = camera();
    let cross = screen_lines(&marker(2, MarkerSize::View(0.1)), &camera);
    assert_eq!(
        cross,
        [
            vec![(95.0, 50.0), (105.0, 50.0)],
            vec![(100.0, 55.0), (100.0, 45.0)]
        ],
        "centred on (100, 50), y down"
    );
    let tick = screen_lines(&marker(4, MarkerSize::View(0.1)), &camera);
    assert_eq!(
        tick,
        [vec![(100.0, 50.0), (100.0, 45.0)]],
        "up from the point"
    );
    let dot = screen_lines(&marker(0, MarkerSize::View(0.1)), &camera);
    assert_eq!(dot, [vec![(99.5, 50.0), (100.5, 50.0)]], "one pixel");
    assert!(screen_lines(&marker(1, MarkerSize::View(0.1)), &camera).is_empty());
    let ringed = screen_lines(&marker(33, MarkerSize::View(0.1)), &camera);
    assert_eq!(ringed.len(), 1);
    assert!(
        ringed[0]
            .iter()
            .all(|&(x, y)| ((x - 100.0).hypot(y - 50.0) - 5.0).abs() < 1e-9),
        "a circle of half the size"
    );
}

#[test]
fn a_figure_is_made_once_and_is_the_same_for_the_bits_that_make_it() {
    for mode in [0, 1, 2, 3, 4, 32, 35, 66, 99, 100] {
        let lines = figure_lines(mode);
        assert_eq!(lines, made_lines(mode).as_slice());
        assert!(std::ptr::eq(lines, figure_lines(mode)), "{mode}: kept");
        // Bits no figure has, as a damaged file may bring.
        assert!(std::ptr::eq(lines, figure_lines(mode | 128)), "{mode}");
        assert_eq!(arq_core::figure(mode), arq_core::figure(mode | 128));
    }
    assert_eq!(figure_lines(-1), made_lines(-1).as_slice());
}
