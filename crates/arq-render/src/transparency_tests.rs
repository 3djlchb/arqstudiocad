//! Transparency on the CPU (ADR 0048 D3): each entity blended over what is
//! under it, each pixel once however many of its own strokes cover it. The
//! scenes are shared with the GPU's tests, which must draw the same.

use std::sync::Arc;

use arq_core::{CadDocument, Color, DrawItem, LineStyle, Lineweight, Shape, Transparency};
use arq_geometry::{Line, Point2};

use super::*;
use crate::scene::Scene;

pub(crate) const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};
/// Lineweights shown at 96 dpi, transparency too.
pub(crate) const WIDE: Style = Style {
    background: [33, 40, 48],
    lineweights: Some(crate::LineweightDisplay {
        default_mm: 0.25,
        scale: 1.0,
        pixel_ratio: 1.0,
        paper: false,
    }),
    transparency: true,
    linetypes: 1.0,
};
const WHITE: [u8; 3] = [255, 255, 255];

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

pub(crate) fn pixel(img: &Image, x: u32, y: u32) -> [u8; 3] {
    let i = ((y * img.width + x) * 4) as usize;
    [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]]
}

/// `over` drawn at `opacity` over `under`, `times` times, as exact numbers.
pub(crate) fn blended(under: [u8; 3], over: [u8; 3], opacity: f64, times: i32) -> [f64; 3] {
    let kept = (1.0 - opacity).powi(times);
    [0, 1, 2].map(|c| f64::from(under[c]) * kept + f64::from(over[c]) * (1.0 - kept))
}

/// Whether `got` is `want` within `slack` in each channel.
pub(crate) fn near(got: [u8; 3], want: [f64; 3], slack: f64) -> bool {
    (0..3).all(|c| (f64::from(got[c]) - want[c]).abs() <= slack)
}

/// A layer at `percent` % transparency.
fn glass(cad: &mut CadDocument, name: &str, percent: u8) -> arq_core::LayerId {
    let (layer, _) = cad.create_layer(name).unwrap();
    cad.set_layer_transparency(layer, percent).unwrap();
    layer
}

/// A 100 x 100 view of the origin at one pixel per unit.
pub(crate) fn camera() -> Camera {
    Camera::new(100, 100)
}

/// On a layer at 50 %, a polyline along row 50 from column 20 to 79 that
/// turns up at column 79 to row 29, runs back along row 29 and comes down
/// column 50, crossing its first segment at (50, 50). Pixel centers all.
pub(crate) fn crossing_polyline() -> Scene {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    let path = [
        (-29.5, -0.5),
        (29.5, -0.5),
        (29.5, 20.5),
        (0.5, 20.5),
        (0.5, -20.5),
    ];
    let vertices: Vec<_> = path.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    let (id, _) = cad.add_polyline(&vertices, false).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();
    Scene::build(cad.document())
}

/// The same crossing, as two lines: two entities.
pub(crate) fn crossing_lines() -> Scene {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    let (a, _) = cad.add_line(p(-29.5, -0.5), p(29.5, -0.5)).unwrap();
    let (b, _) = cad.add_line(p(0.5, 20.5), p(0.5, -20.5)).unwrap();
    cad.set_entity_layer(&[a, b], layer).unwrap();
    Scene::build(cad.document())
}

/// On a layer at 50 % and 2.11 mm (8 pixels), a polyline along row 50 that
/// turns down column 50 at (50, 50), its two strokes overlapping there.
pub(crate) fn wide_corner() -> Scene {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    cad.set_layer_lineweight(layer, "2.11 mm").unwrap();
    let path = [(-29.5, -0.5), (0.5, -0.5), (0.5, -30.5)];
    let vertices: Vec<_> = path.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    let (id, _) = cad.add_polyline(&vertices, false).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();
    Scene::build(cad.document())
}

/// On a layer at 50 %, a frame drawn as a band 6 units wide, its corners
/// two triangles overlapping each other.
pub(crate) fn translucent_band() -> Scene {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    let ring = [(-30.0, -10.0), (30.0, -10.0), (30.0, 10.0), (-30.0, 10.0)];
    let vertices: Vec<_> = ring.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    let style = arq_core::PolylineStyle {
        width: 6.0,
        ..Default::default()
    };
    let (id, _) = cad.add_polyline_with(&vertices, true, style).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();
    Scene::build(cad.document())
}

/// A block's contents as the document gives them: a white line on row 50
/// at 50 %, its own, and a red one on row 60, opaque.
pub(crate) fn block_contents() -> Scene {
    let style = |percent| {
        Some(Arc::new(LineStyle {
            name: "Continuous".into(),
            scale: 1.0,
            lineweight: Lineweight::Default,
            transparency: Transparency::from_percent(percent),
            layer: None,
            plotted: None,
        }))
    };
    let line = |y: f64| Shape::Line(Line::new(p(-29.5, y), p(29.5, y)).unwrap());
    Scene::from_items(vec![
        DrawItem {
            shape: line(-0.5),
            color: Color::Index(7),
            linetype: style(50),
            run: None,
        },
        DrawItem {
            shape: line(-10.5),
            color: Color::Index(1),
            linetype: style(0),
            run: None,
        },
    ])
}

#[test]
fn a_translucent_line_lets_what_is_under_it_show() {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    let (line, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[line], layer).unwrap();
    let scene = Scene::build(cad.document());
    let img = render(&scene, &camera(), DARK);
    let half = blended(DARK.background, WHITE, 0.5, 1);
    assert!(
        near(pixel(&img, 50, 50), half, 1.0),
        "{:?}",
        pixel(&img, 50, 50)
    );
    // TRANSPARENCYDISPLAY off: opaque, as ever.
    let off = Style {
        transparency: false,
        ..DARK
    };
    assert_eq!(pixel(&render(&scene, &camera(), off), 50, 50), WHITE);
    // At 90 %, a tenth of the line.
    cad.set_layer_transparency(layer, 90).unwrap();
    let img = render(&Scene::build(cad.document()), &camera(), DARK);
    let tenth = blended(DARK.background, WHITE, 0.1, 1);
    assert!(
        near(pixel(&img, 50, 50), tenth, 1.0),
        "{:?}",
        pixel(&img, 50, 50)
    );
}

#[test]
fn an_entity_blends_once_at_its_joints_and_its_own_crossings() {
    let img = render(&crossing_polyline(), &camera(), DARK);
    let half = blended(DARK.background, WHITE, 0.5, 1);
    for (x, y, what) in [
        (35, 50, "along the first segment"),
        (50, 50, "where it crosses itself"),
        (79, 50, "its first corner"),
        (79, 40, "along the second segment"),
        (50, 29, "its third corner"),
    ] {
        assert!(
            near(pixel(&img, x, y), half, 2.0),
            "{what}: ({x}, {y}) is {:?}, not {half:?}",
            pixel(&img, x, y)
        );
    }
    // Two entities crossing blend twice where they cross.
    let img = render(&crossing_lines(), &camera(), DARK);
    let twice = blended(DARK.background, WHITE, 0.5, 2);
    assert!(
        near(pixel(&img, 50, 50), twice, 2.0),
        "{:?}",
        pixel(&img, 50, 50)
    );
    assert!(
        near(pixel(&img, 35, 50), half, 1.0),
        "{:?}",
        pixel(&img, 35, 50)
    );
}

#[test]
fn a_wide_stroke_blends_once_where_its_strokes_overlap() {
    let img = render(&wide_corner(), &camera(), WIDE);
    let half = blended(WIDE.background, WHITE, 0.5, 1);
    for (x, y) in [(30, 50), (50, 50), (52, 52), (47, 47), (50, 70)] {
        assert!(
            near(pixel(&img, x, y), half, 1.0),
            "({x}, {y}) is {:?}, not {half:?}",
            pixel(&img, x, y)
        );
    }
}

#[test]
fn a_translucent_band_blends_once_where_its_triangles_overlap() {
    let img = render(&translucent_band(), &camera(), DARK);
    let half = blended(DARK.background, WHITE, 0.5, 1);
    // Its bottom side, a corner where the sides' triangles overlap, under
    // its centerline too, and inside it, where nothing is.
    assert!(
        near(pixel(&img, 50, 60), half, 1.0),
        "{:?}",
        pixel(&img, 50, 60)
    );
    assert!(
        near(pixel(&img, 20, 60), half, 1.0),
        "{:?}",
        pixel(&img, 20, 60)
    );
    assert_eq!(pixel(&img, 50, 50), DARK.background);
}

#[test]
fn a_blocks_contents_blend_each_by_its_own_transparency() {
    let img = render(&block_contents(), &camera(), DARK);
    let half = blended(DARK.background, WHITE, 0.5, 1);
    assert!(
        near(pixel(&img, 50, 50), half, 1.0),
        "{:?}",
        pixel(&img, 50, 50)
    );
    assert_eq!(pixel(&img, 50, 60), [255, 0, 0], "the opaque one");
}

#[test]
fn a_drawing_without_transparency_is_drawn_as_ever() {
    // Nothing translucent: the very pixels, transparency shown or not.
    let mut cad = CadDocument::new();
    cad.add_line(p(-30.0, -0.5), p(30.0, 10.0)).unwrap();
    cad.add_circle(p(0.0, 0.0), 20.0).unwrap();
    let scene = Scene::build(cad.document());
    let off = Style {
        transparency: false,
        ..DARK
    };
    assert_eq!(
        render(&scene, &camera(), DARK),
        render(&scene, &camera(), off)
    );
}

#[test]
fn the_scene_follows_an_entity_put_on_a_translucent_layer() {
    let mut cad = CadDocument::new();
    let layer = glass(&mut cad, "glass", 50);
    let (line, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    let mut scene = Scene::build(cad.document());
    assert!(!scene.translucent(true));
    assert_eq!(pixel(&render(&scene, &camera(), DARK), 50, 50), WHITE);
    let changes = cad.set_entity_layer(&[line], layer).unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert!(
        scene.translucent(true),
        "worked out again when the entries change"
    );
    let half = blended(DARK.background, WHITE, 0.5, 1);
    let img = render(&scene, &camera(), DARK);
    assert!(
        near(pixel(&img, 50, 50), half, 1.0),
        "{:?}",
        pixel(&img, 50, 50)
    );
}
