//! Hatches on the CPU (ADR 0070 D3): what is filled, in which order, and
//! what is too fine to be told apart. The scenes are shared with the GPU's
//! tests, which must draw the same.

use std::f64::consts::FRAC_PI_2;
use std::sync::Arc;

use arq_core::{Color, DrawItem, GradientFill, LineStyle, Lineweight, Shape, Transparency};
use arq_geometry::{
    Gradient, GradientFigure, HatchArea, HatchGradient, HatchPattern, Islands, Line, PatternLine,
    Point2,
};

use super::transparency_tests::{DARK, WIDE, blended, camera, near, pixel};
use super::*;
use crate::scene::Scene;

const RED: [u8; 3] = [255, 0, 0];
const WHITE: [u8; 3] = [255, 255, 255];

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// The rectangle from (x0, y0) to (x1, y1), with a square hole of `hole`
/// around the origin if it is not 0.
fn area(x0: f64, y0: f64, x1: f64, y1: f64, hole: f64) -> HatchArea {
    let ring = |x0, y0, x1, y1| {
        [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            .map(|(x, y)| (p(x, y), 0.0))
            .to_vec()
    };
    let mut loops = vec![ring(x0, y0, x1, y1)];
    if hole > 0.0 {
        loops.push(ring(-hole, -hole, hole, hole));
    }
    HatchArea::new(loops, Islands::Normal).unwrap()
}

fn solid(area: HatchArea) -> Shape {
    Shape::Fill(Arc::new(area))
}

/// `area` with lines `apart` from one another, at each of `angles`, through
/// the middle of a pixel; dashed if `dashes` is not empty.
fn lined(area: HatchArea, apart: f64, angles: &[f64], dashes: &[f64]) -> Shape {
    let lines = angles
        .iter()
        .map(|&a| PatternLine::new(a, p(0.5, 0.5), 0.0, apart, dashes.to_vec()).unwrap())
        .collect();
    Shape::Pattern(Arc::new(HatchPattern {
        area: area.into(),
        lines,
    }))
}

/// `shape` in ACI `color`, `glass` % transparent and `mm` wide.
fn item(shape: Shape, color: u8, glass: u8, mm: Lineweight) -> DrawItem {
    DrawItem {
        shape,
        color: Color::Index(color),
        linetype: Some(Arc::new(LineStyle {
            name: "Continuous".into(),
            scale: 1.0,
            lineweight: mm,
            transparency: Transparency::from_percent(glass),
            layer: None,
            plotted: None,
        })),
        run: None,
    }
}

pub(crate) fn plain(shape: Shape, color: u8) -> DrawItem {
    item(shape, color, 0, Lineweight::Default)
}

fn line(a: (f64, f64), b: (f64, f64)) -> Shape {
    Shape::Line(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap())
}

/// A red line on column 60 and row 50, and over them, but drawn under, a
/// white solid from column 20 to 79 with a hole from 40 to 59.
pub(crate) fn solid_under_lines() -> Scene {
    Scene::from_items(vec![
        plain(line((10.5, 40.0), (10.5, -40.0)), 1),
        plain(line((-40.0, -0.5), (40.0, -0.5)), 1),
        plain(solid(area(-30.0, -30.0, 30.0, 30.0, 10.0)), 7),
        // Its side is there to be picked, never seen.
        plain(
            Shape::Edge(Line::new(p(-45.0, 0.0), p(-45.0, 40.0)).unwrap().into()),
            7,
        ),
    ])
}

/// White lines on every tenth row, 9 to 89, from column 20 to 79, under a
/// red line down column 60.
pub(crate) fn lines_under_a_line() -> Scene {
    Scene::from_items(vec![
        plain(line((10.5, 48.0), (10.5, -48.0)), 1),
        plain(
            lined(area(-30.0, -45.0, 30.0, 45.0, 0.0), 10.0, &[0.0], &[]),
            7,
        ),
    ])
}

/// White lines half a pixel apart, all one tone, and over them, from the
/// same hatch, dots ten pixels apart; and a red line down column 60.
pub(crate) fn too_fine() -> Scene {
    let place = area(-30.0, -30.0, 30.0, 30.0, 0.0);
    let dots = PatternLine::new(0.0, p(0.5, 0.5), 0.0, 10.0, vec![0.0, -10.0]).unwrap();
    let close = PatternLine::new(0.0, p(0.0, 0.0), 0.0, 10.0, vec![]).unwrap();
    let grey = lined(place.clone(), 2.0, &[0.0], &[]);
    let mixed = Shape::Pattern(Arc::new(HatchPattern {
        area: area(-30.0, 32.0, 30.0, 45.0, 0.0).into(),
        lines: vec![dots, close],
    }));
    Scene::from_items(vec![
        plain(line((10.5, 48.0), (10.5, -40.0)), 1),
        plain(grey, 7),
        plain(mixed, 7),
    ])
}

/// At 50 %: a solid from column 10 to 39, a grid from 50 to 89, whose lines
/// cross, and a tone over the solid's lower half.
pub(crate) fn glass() -> Scene {
    let half = |shape, color| item(shape, color, 50, Lineweight::Default);
    let grid = lined(
        area(0.0, -40.0, 40.0, 40.0, 0.0),
        10.0,
        &[0.0, FRAC_PI_2],
        &[],
    );
    Scene::from_items(vec![
        half(solid(area(-40.0, -40.0, -10.0, 40.0, 0.0)), 7),
        half(grid, 7),
        half(
            lined(area(-40.0, -40.0, -10.0, 0.0, 0.0), 0.5, &[0.0], &[]),
            1,
        ),
    ])
}

/// Dashes 20 long and 8 pixels wide, 20 apart.
pub(crate) fn wide_dashes() -> Scene {
    Scene::from_items(vec![item(
        lined(
            area(-40.0, -40.0, 40.0, 40.0, 0.0),
            20.0,
            &[0.0],
            &[20.0, -20.0],
        ),
        7,
        0,
        Lineweight::Hundredths(211),
    )])
}

/// A solid a hundredth of a pixel wide on row 50, just past the middle of
/// its pixels.
pub(crate) fn sliver() -> Scene {
    Scene::from_items(vec![plain(solid(area(-30.0, -0.49, 30.0, -0.48, 0.0)), 7)])
}

/// `area` from `from` to `to`, by `figure`.
fn shaded(area: HatchArea, figure: GradientFigure, from: u8, to: u8) -> Shape {
    let gradient = Gradient {
        figure,
        inverted: false,
        angle: 0.0,
        mirrored: false,
        shift: 0.0,
    };
    Shape::Gradient(Arc::new(GradientFill {
        gradient: HatchGradient::new(area.into(), gradient).unwrap(),
        colors: [from, to].map(Color::Index),
    }))
}

/// From red, column 10, to blue, column 90, above row 40; round from white
/// to red at the middle below it, over a green solid; a yellow line over
/// both, and another green solid at the left, to column 5.
pub(crate) fn gradients() -> Scene {
    let above = area(-40.0, 10.0, 40.0, 40.0, 0.0);
    let below = area(-40.0, -40.0, 40.0, 0.0, 0.0);
    Scene::from_items(vec![
        plain(line((20.5, 48.0), (20.5, -48.0)), 2),
        plain(solid(area(-40.0, -40.0, 40.0, 0.0, 0.0)), 3),
        plain(shaded(above, GradientFigure::Linear, 1, 5), 3),
        plain(shaded(below, GradientFigure::Spherical, 7, 1), 3),
        plain(solid(area(-50.0, -48.0, -45.0, 48.0, 0.0)), 3),
    ])
}

/// [`sliver`], from red to blue.
pub(crate) fn shaded_sliver() -> Scene {
    let place = area(-30.0, -0.49, 30.0, -0.48, 0.0);
    let shape = shaded(place, GradientFigure::Linear, 1, 5);
    Scene::from_items(vec![plain(shape, 7)])
}

/// At 50 %: a gradient from red to blue, and over its right half another
/// from white to white; and in the color all of them have for their own,
/// green, a solid under them from column 20 to 27 and one over them from 30
/// to 37.
pub(crate) fn glass_gradients() -> Scene {
    let half = |shape| item(shape, 3, 50, Lineweight::Default);
    let whole = area(-40.0, -40.0, 40.0, 40.0, 0.0);
    let right = area(0.0, -40.0, 40.0, 40.0, 0.0);
    Scene::from_items(vec![
        half(solid(area(-30.0, -40.0, -22.0, 40.0, 0.0))),
        half(shaded(whole, GradientFigure::Linear, 1, 5)),
        half(solid(area(-20.0, -40.0, -12.0, 40.0, 0.0))),
        half(shaded(right, GradientFigure::Curved, 7, 7)),
    ])
}

/// Red lines on every tenth row, 9 to 89, over white.
pub(crate) fn a_color_behind_a_pattern() -> Scene {
    let place = area(-30.0, -45.0, 30.0, 45.0, 0.0);
    Scene::from_items(vec![
        plain(solid(place.clone()), 7),
        plain(lined(place, 10.0, &[0.0], &[]), 1),
    ])
}

fn background(img: &Image, x: u32, y: u32) -> bool {
    pixel(img, x, y) == DARK.background
}

#[test]
fn a_solid_is_filled_under_every_line() {
    let img = render(&solid_under_lines(), &camera(), DARK);
    assert_eq!(pixel(&img, 25, 25), WHITE);
    assert_eq!(pixel(&img, 75, 75), WHITE);
    assert!(background(&img, 45, 45), "its hole");
    assert!(background(&img, 15, 25), "beyond it");
    assert_eq!(pixel(&img, 60, 25), RED, "a line drawn before it");
    assert_eq!(pixel(&img, 25, 50), RED);
    // The edge of column 5 is not drawn.
    assert!((0..50).all(|y| (3..8).all(|x| background(&img, x, y))));
}

#[test]
fn a_solid_narrower_than_a_pixel_still_shows() {
    let img = render(&sliver(), &camera(), DARK);
    let white = WHITE.map(f64::from);
    assert!((22..78).all(|x| near(pixel(&img, x, 50), white, 9.0)));
    assert!((22..78).all(|x| background(&img, x, 47) && background(&img, x, 53)));
}

#[test]
fn a_pattern_is_drawn_under_the_other_objects() {
    let img = render(&lines_under_a_line(), &camera(), DARK);
    let rows: Vec<_> = (0..100).filter(|&y| !background(&img, 30, y)).collect();
    assert_eq!(rows, [9, 19, 29, 39, 49, 59, 69, 79, 89]);
    assert!(rows.iter().all(|&y| pixel(&img, 30, y) == WHITE));
    assert!(rows.iter().all(|&y| pixel(&img, 60, y) == RED));
    assert!(background(&img, 15, 49) && background(&img, 85, 49));
}

#[test]
fn a_pattern_too_fine_is_an_even_tone() {
    let mut camera = camera();
    let lit = |img: &Image, y| (22..58).filter(|&x| pixel(img, x, y) == WHITE).count();
    // Two pixels apart: near half the way from the background to white.
    let img = render(&too_fine(), &camera, DARK);
    let tone = pixel(&img, 25, 25);
    assert!((22..78).all(|y| (22..58).all(|x| pixel(&img, x, y) == tone)));
    let half = blended(DARK.background, WHITE, 0.42, 1);
    assert!(near(tone, half, 3.0), "{tone:?} {half:?}");
    assert_eq!(pixel(&img, 60, 40), RED);
    // Closer, the lines themselves: six rows apart, and nothing between.
    camera.zoom_at(50.0, 50.0, 3.0);
    let img = render(&too_fine(), &camera, DARK);
    let rows: Vec<_> = (0..100).filter(|&y| lit(&img, y) == 36).collect();
    assert_eq!((rows[0], rows.len()), (0, 17));
    assert!(rows.windows(2).all(|w| w[1] - w[0] == 6));
    assert!(background(&img, 30, rows[0] + 2));
}

#[test]
fn translucent_hatches_blend_once() {
    let img = render(&glass(), &camera(), DARK);
    let half = blended(DARK.background, WHITE, 0.5, 1);
    // The solid, inside and on its outline, drawn twice.
    for (x, y) in [(20, 20), (10, 20), (39, 20), (20, 10)] {
        assert!(near(pixel(&img, x, y), half, 1.0), "({x}, {y})");
    }
    // The grid's lines, and where they cross.
    for (x, y) in [(55, 49), (60, 45), (60, 49), (70, 29)] {
        assert!(near(pixel(&img, x, y), half, 1.0), "({x}, {y})");
    }
    assert!(background(&img, 65, 45));
    // The red tone over the solid: half red over what the solid left.
    let over = blended(half.map(|c| c.round() as u8), RED, 0.5, 1);
    assert!(near(pixel(&img, 20, 70), over, 2.0));
    // Transparency not shown: opaque, tones as dark as they are.
    let off = Style {
        transparency: false,
        ..DARK
    };
    let img = render(&glass(), &camera(), off);
    assert_eq!(pixel(&img, 20, 20), WHITE);
    assert_eq!(pixel(&img, 20, 70), RED);
}

#[test]
fn a_patterns_strokes_are_as_wide_as_their_lineweight() {
    let count = |img: &Image, x: u32| {
        let rows = (0..100).filter(|&y| pixel(img, x, y) == WHITE);
        rows.count()
    };
    let img = render(&wide_dashes(), &camera(), WIDE);
    // From column 50 a dash to 70, then a gap to 90: rows 9, 29, … 89, but
    // the first is out of the area at its sides.
    assert_eq!(count(&img, 60), 4 * 8);
    assert_eq!(count(&img, 80), 0);
    let img = render(&wide_dashes(), &camera(), DARK);
    assert_eq!(count(&img, 60), 4);
}

/// `shade` of the way from `from` to `to`.
fn between(from: [u8; 3], to: [u8; 3], shade: f64) -> [f64; 3] {
    blended(from, to, shade, 1)
}

const BLUE: [u8; 3] = [0, 0, 255];

#[test]
fn a_gradient_goes_evenly_from_one_color_to_the_other() {
    let img = render(&gradients(), &camera(), DARK);
    for x in [11, 25, 50, 64, 88] {
        let shade = (f64::from(x) + 0.5 - 10.0) / 80.0;
        let want = between(RED, BLUE, shade);
        for y in [11, 25, 38] {
            let got = pixel(&img, x, y);
            assert!(near(got, want, 1.0), "({x}, {y}): {got:?}, not {want:?}");
        }
    }
    // The other's middle is at (50, 70); its corners are the farthest.
    assert!(near(pixel(&img, 50, 70), RED.map(f64::from), 2.0));
    assert!(near(pixel(&img, 11, 51), WHITE.map(f64::from), 4.0));
    let half = pixel(&img, 50, 88);
    assert!(near(half, between(WHITE, RED, 0.63), 3.0), "{half:?}");
    assert!(background(&img, 50, 45), "between the two");
    assert_eq!(pixel(&img, 2, 50), [0, 255, 0], "a solid after them");
    let yellow = [255, 255, 0];
    assert_eq!([pixel(&img, 70, 20), pixel(&img, 70, 70)], [yellow; 2]);
}

#[test]
fn a_gradient_narrower_than_a_pixel_still_shows() {
    let img = render(&shaded_sliver(), &camera(), DARK);
    for x in 22..78 {
        let want = between(RED, BLUE, (f64::from(x) + 0.5 - 20.0) / 60.0);
        assert!(near(pixel(&img, x, 50), want, 9.0), "{x}");
    }
}

#[test]
fn a_gradient_keeps_its_colors_closer_and_farther() {
    // Its middle at column 50 whatever the zoom: half way.
    for factor in [0.2, 0.5, 5.0, 400.0] {
        let mut camera = camera();
        camera.zoom_at(50.0, 25.0, factor);
        let img = render(&gradients(), &camera, DARK);
        let want = between(RED, BLUE, 0.5 + 0.5 / 80.0 / factor);
        let got = pixel(&img, 50, 25);
        assert!(near(got, want, 2.0), "{factor}: {got:?}, not {want:?}");
    }
}

#[test]
fn a_translucent_gradient_blends_once() {
    let img = render(&glass_gradients(), &camera(), DARK);
    let mixed = |x: u32| between(RED, BLUE, (f64::from(x) + 0.5 - 10.0) / 80.0);
    let once = |x: u32| blended(DARK.background, mixed(x).map(|c| c.round() as u8), 0.5, 1);
    // Inside it, and on the outline, drawn over its triangles.
    for (x, y) in [(15, 50), (45, 20), (45, 10), (45, 89), (10, 50)] {
        let got = pixel(&img, x, y);
        assert!(near(got, once(x), 2.0), "({x}, {y}): {got:?}");
    }
    // The white one over it, and the solids, over it and under it.
    let green = [0, 255, 0];
    let rounded = |rgb: [f64; 3]| rgb.map(|c| c.round() as u8);
    for (x, under, over) in [
        (70, rounded(once(70)), WHITE),
        (34, rounded(once(34)), green),
        (
            24,
            rounded(blended(DARK.background, green, 0.5, 1)),
            rounded(mixed(24)),
        ),
    ] {
        let (got, want) = (pixel(&img, x, 50), blended(under, over, 0.5, 1));
        assert!(near(got, want, 2.0), "{x}: {got:?}, not {want:?}");
    }
}

#[test]
fn a_color_behind_a_pattern_is_under_its_lines() {
    let img = render(&a_color_behind_a_pattern(), &camera(), DARK);
    assert_eq!(pixel(&img, 30, 49), RED);
    assert_eq!(pixel(&img, 30, 45), WHITE);
    assert!(background(&img, 15, 45));
}

#[test]
fn a_preview_in_one_ink_has_no_gradients() {
    let square = shaded(area(0.0, 0.0, 9.0, 9.0, 0.0), GradientFigure::Linear, 1, 5);
    let items = [plain(square, 3)];
    let colors = |ink| {
        let img = preview(&items, 40, DARK.background, ink);
        let lit = img.pixels.as_chunks::<4>().0.iter().filter(|p| p[3] == 255);
        lit.map(|p| [p[0], p[1], p[2]])
            .collect::<std::collections::HashSet<_>>()
    };
    assert!(colors(None).len() > 20);
    assert_eq!(colors(Some([9, 99, 199])), [[9, 99, 199]].into());
}

#[test]
fn a_hatch_still_to_be_made_goes_under_the_lines() {
    let line = |y: f64| Shape::Line(Line::new(p(-40.0, y), p(40.0, y)).unwrap());
    // A solid and a line there.
    let scene = Scene::from_items(vec![
        plain(solid(area(-40.0, -40.0, 0.0, 40.0, 0.0)), 5),
        plain(line(0.5), 7),
    ]);
    let new = |glass| {
        vec![item(
            solid(area(-20.0, -30.0, 20.0, 30.0, 0.0)),
            1,
            glass,
            Lineweight::Default,
        )]
    };
    let img = render_hatch(new(0), &scene, &camera(), DARK);
    // Over the solid there, which is not painted again, and under the lines.
    assert_eq!(pixel(&img, 40, 60), RED);
    assert_eq!(pixel(&img, 60, 60), RED);
    assert_eq!(pixel(&img, 60, 49), WHITE);
    let clear = |x: usize, y: usize| img.pixels[(y * 100 + x) * 4 + 3] == 0;
    assert!(clear(20, 60) && clear(80, 60) && clear(50, 90));
    assert_eq!(pixel(&img, 80, 49), WHITE);
    // A part of the view is the same pixels.
    let part = render_hatch(new(0), &scene, &camera().part(25, 15, 40, 60), DARK);
    assert_eq!((part.width, part.height), (40, 60));
    for y in 0..60 {
        let (whole, own) = (((y + 15) * 100 + 25) * 4, y * 40 * 4);
        assert_eq!(part.pixels[own..own + 160], img.pixels[whole..whole + 160]);
    }
    // As transparent as it will be.
    let img = render_hatch(new(50), &scene, &camera(), DARK);
    assert!(img.pixels[(60 * 100 + 60) * 4 + 3].abs_diff(128) <= 1);
}
