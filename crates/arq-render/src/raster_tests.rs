//! Tests of the rasterizer (a submodule of `raster`).
//!
//! Pixel positions are worked out by hand from the camera: screen
//! x = (wx - cx) * scale + width / 2 and y = height / 2 - (wy - cy) * scale.
//! A hairline lights the pixel row its screen y falls in, so lines are put at
//! world positions that land on a pixel's middle (y = 50.5 is row 50).

use arq_core::{CadDocument, Color, Document};
use arq_geometry::{Line, Point2, Vector2};

use super::*;
use crate::scene::Scene;

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn pixel(img: &Image, x: u32, y: u32) -> [u8; 3] {
    let i = ((y * img.width + x) * 4) as usize;
    [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]]
}

fn is_background(img: &Image, x: u32, y: u32, style: Style) -> bool {
    pixel(img, x, y) == style.background
}

/// A 100 x 100 view of the origin at one pixel per unit.
fn camera() -> Camera {
    Camera::new(100, 100)
}

fn scene_of(cad: &CadDocument) -> Scene {
    Scene::build(cad.document())
}

#[test]
fn a_line_lands_on_its_pixels() {
    let mut cad = CadDocument::new();
    // World y = -0.5 -> screen y = 50 + 0.5 = 50.5: row 50. x from -30 to 30
    // -> columns 20 to 80.
    cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(
        (img.width, img.height, img.pixels.len()),
        (100, 100, 40_000)
    );
    assert_eq!(
        pixel(&img, 50, 50),
        [255, 255, 255],
        "ACI 7 is white on dark"
    );
    assert_eq!(pixel(&img, 25, 50), [255, 255, 255]);
    assert!(is_background(&img, 50, 45, DARK), "rows away stay empty");
    assert!(is_background(&img, 10, 50, DARK), "beyond its end");
    assert!(is_background(&img, 90, 50, DARK), "beyond its other end");
}

#[test]
fn layer_assigned_linetype_is_visible_in_the_cpu_viewport() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![5.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    let (line, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[line], layer).unwrap();

    // Fitted to its ends, as AutoCAD's: 60 units are a dash, 5 repetitions
    // and 5 left over, shared by the first and the last dash (x -30 to
    // -22.5 and 22.5 to 30, columns 20 to 27.5 and 72.5 to 80).
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(pixel(&img, 20, 50), [255, 255, 255], "it starts on a dash");
    assert_eq!(pixel(&img, 26, 50), [255, 255, 255]);
    assert!(is_background(&img, 30, 50, DARK), "the first gap is empty");
    assert_eq!(pixel(&img, 35, 50), [255, 255, 255]);
    assert!(is_background(&img, 70, 50, DARK), "the last gap is empty");
    assert_eq!(pixel(&img, 74, 50), [255, 255, 255]);
    assert_eq!(pixel(&img, 79, 50), [255, 255, 255], "it ends on a dash");
}

#[test]
fn each_entity_starts_its_pattern_even_when_drawn_like_the_one_before() {
    // Two lines on one dashed layer share one style; the second still
    // starts with a dash. Had the first's 27 units carried over, it would
    // start 7 units in, in a gap.
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![5.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    let (first, _) = cad.add_line(p(-30.0, -0.5), p(-3.0, -0.5)).unwrap();
    let (second, _) = cad.add_line(p(3.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[first, second], layer).unwrap();

    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(
        pixel(&img, 55, 50),
        [255, 255, 255],
        "its first dash, 3 to 8"
    );
    assert!(is_background(&img, 60, 50, DARK), "its first gap, 8 to 13");
    assert_eq!(pixel(&img, 65, 50), [255, 255, 255], "its second dash");
    // As the second line alone draws it.
    cad.delete_entities(&[first]).unwrap();
    let alone = render(&scene_of(&cad), &camera(), DARK);
    for x in 50..85 {
        assert_eq!(pixel(&img, x, 50), pixel(&alone, x, 50), "column {x}");
    }
}

#[test]
fn a_resolved_shx_shape_is_drawn_at_its_linetype_pattern_anchor() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "GAS".to_owned(),
        description: "Gas".to_owned(),
        pattern: vec![10.0, -10.0],
        complex: vec![arq_core::LinetypeComplexDefinition {
            segment_index: 0,
            content: arq_core::LinetypeComplexContent::Shape {
                name: "MARK".to_owned(),
                shape_file: "symbols.shx".to_owned(),
            },
            scale: 0.5,
            rotation: 0.0,
            rotation_mode: arq_core::LinetypeRotationMode::Relative,
            offset: [0.0, 0.0],
        }],
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Gas layer").unwrap();
    cad.set_layer_linetype(layer, "GAS").unwrap();
    let (line, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[line], layer).unwrap();
    let mut scene = scene_of(&cad);
    scene.set_complex_glyphs(vec![crate::ComplexGlyph {
        linetype: "GAS".to_owned(),
        segment_index: 0,
        scale: 0.5,
        rotation: 0.0,
        rotation_mode: crate::GlyphRotationMode::Relative,
        offset: [0.0, 0.0],
        paths: vec![vec![
            (0.0, 0.0),
            (3.0, 0.0),
            (3.0, 3.0),
            (0.0, 3.0),
            (0.0, 0.0),
        ]],
    }]);

    let image = render(&scene, &camera(), DARK);
    // The first dash, grown by 5 units (60 = 10 + 2 x 20 + 10 left over),
    // runs from x -30 to -15: its shape there, at column 35.
    assert_eq!(pixel(&image, 20, 50), [255, 255, 255], "the dash remains");
    assert!(
        (46..50).any(|y| (34..40).any(|x| pixel(&image, x, y) == [255, 255, 255])),
        "the shape has strokes above the line at the end of its dash"
    );
}

#[test]
fn colors_and_a_light_background() {
    let mut cad = CadDocument::new();
    let (red, _) = cad.add_line(p(-30.0, 10.5), p(30.0, 10.5)).unwrap(); // row 39
    cad.set_entity_color(&[red], Color::Index(1)).unwrap();
    let (rgb, _) = cad.add_line(p(-30.0, -10.5), p(30.0, -10.5)).unwrap(); // row 60
    cad.set_entity_color(
        &[rgb],
        Color::Rgb {
            r: 10,
            g: 200,
            b: 30,
        },
    )
    .unwrap();
    cad.add_line(p(-30.0, -20.5), p(30.0, -20.5)).unwrap(); // row 70, ACI 7
    let light = Style {
        background: [250, 250, 250],
        lineweights: None,
        transparency: true,
        linetypes: 1.0,
    };
    let img = render(&scene_of(&cad), &camera(), light);
    assert_eq!(pixel(&img, 50, 39), [255, 0, 0]);
    assert_eq!(pixel(&img, 50, 60), [10, 200, 30]);
    assert_eq!(pixel(&img, 50, 70), [0, 0, 0], "ACI 7 is black on light");
    // The same scene on dark: each line in its own ink, whatever was inked
    // before it, ACI 7 white again.
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(pixel(&img, 50, 39), [255, 0, 0]);
    assert_eq!(pixel(&img, 50, 60), [10, 200, 30]);
    assert_eq!(pixel(&img, 50, 70), [255, 255, 255]);
}

#[test]
fn colors_alternating_and_repeated_keep_their_ink() {
    // Red, red, ACI 7, red: a color inked again after another is not the
    // other's.
    let mut cad = CadDocument::new();
    for (i, color) in [1, 1, 7, 1].into_iter().enumerate() {
        let y = 20.5 - 10.0 * i as f64; // rows 29, 39, 49, 59
        let (id, _) = cad.add_line(p(-30.0, y), p(30.0, y)).unwrap();
        cad.set_entity_color(&[id], Color::Index(color)).unwrap();
    }
    let img = render(&scene_of(&cad), &camera(), DARK);
    let rows: Vec<_> = [29, 39, 49, 59].map(|r| pixel(&img, 50, r)).to_vec();
    assert_eq!(
        rows,
        [[255, 0, 0], [255, 0, 0], [255, 255, 255], [255, 0, 0]]
    );
}

#[test]
fn circles_and_arcs() {
    let mut cad = CadDocument::new();
    // Circle of radius 20.5 around (0,0): its top is screen y = 50 - 20.5
    // = 29.5 (row 29) at column 50; its right side x = 70.5 (column 70).
    cad.add_circle(p(0.0, 0.0), 20.5).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_ne!(pixel(&img, 50, 29), DARK.background);
    assert_ne!(pixel(&img, 70, 50), DARK.background);
    assert!(is_background(&img, 50, 50, DARK), "hollow");

    // Upper half only: the bottom (row 70) stays empty.
    let mut cad = CadDocument::new();
    cad.add_arc(p(0.0, 0.0), 20.5, 0.0, std::f64::consts::PI)
        .unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_ne!(pixel(&img, 50, 29), DARK.background);
    assert!(is_background(&img, 50, 70, DARK));
}

#[test]
fn survey_coordinates_keep_their_precision() {
    let mut cad = CadDocument::new();
    let (x0, y0) = (500_000.0, 9_977_000.0);
    cad.add_line(p(x0 - 30.0, y0 - 0.5), p(x0 + 30.0, y0 - 0.5))
        .unwrap();
    let mut cam = camera();
    cam.fit(arq_geometry::Bounds2::new(
        p(x0 - 45.0, y0 - 45.0),
        p(x0 + 45.0, y0 + 45.0),
    ));
    assert_eq!(cam.scale(), 1.0);
    let img = render(&scene_of(&cad), &cam, DARK);
    assert_eq!(
        pixel(&img, 50, 50),
        [255, 255, 255],
        "same row as at the origin"
    );
    assert!(is_background(&img, 50, 49, DARK) && is_background(&img, 50, 51, DARK));
}

#[test]
fn far_and_huge_geometry() {
    let mut cad = CadDocument::new();
    // Far outside the view: nothing drawn.
    cad.add_circle(p(10_000.0, 10_000.0), 1.0).unwrap();
    // Zoomed in a million times on a line crossing the view: clipped, drawn.
    cad.add_line(p(-1000.0, 0.0000005), p(1000.0, 0.0000005))
        .unwrap();
    let mut cam = camera();
    cam.zoom_at(50.0, 50.0, 1e6);
    let img = render(&scene_of(&cad), &cam, DARK);
    // y = 0.0000005 -> 50 - 0.5 = 49.5: row 49.
    assert_eq!(pixel(&img, 0, 49), [255, 255, 255]);
    assert_eq!(pixel(&img, 99, 49), [255, 255, 255]);
    let drawn = (0..100 * 100)
        .filter(|&i| !is_background(&img, i % 100, i / 100, DARK))
        .count();
    assert_eq!(drawn, 100, "only that row");
}

#[test]
fn the_scene_follows_changes() {
    let mut cad = CadDocument::new();
    let mut scene = Scene::build(cad.document());
    assert_eq!(scene.shape_count(), 0);
    let (id, made) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    assert!(scene.update(cad.document(), &made));
    assert_eq!(scene.shape_count(), 1);

    let moved = cad
        .move_entities(&[id], Vector2::new(0.0, 10.0).unwrap())
        .unwrap();
    scene.update(cad.document(), &moved);
    let img = render(&scene, &camera(), DARK);
    assert!(is_background(&img, 50, 50, DARK), "left its old row");
    assert_eq!(pixel(&img, 50, 40), [255, 255, 255], "now on row 40");

    let zero = cad.document().current_layer().id();
    let recolored = cad.set_layer_color(zero, Color::Index(5)).unwrap();
    scene.update(cad.document(), &recolored);
    let img = render(&scene, &camera(), DARK);
    assert_eq!(
        pixel(&img, 50, 40),
        [0, 0, 255],
        "ByLayer follows the layer"
    );

    let hidden = cad.set_layer_visible(zero, false).unwrap();
    scene.update(cad.document(), &hidden);
    assert_eq!(scene.shape_count(), 0, "off layer");

    let shown = cad.set_layer_visible(zero, true).unwrap();
    scene.update(cad.document(), &shown);
    let gone = cad.delete_entities(&[id]).unwrap();
    scene.update(cad.document(), &gone);
    assert_eq!(scene.shape_count(), 0);
    assert!(scene.bounds().is_none());
    let nothing = cad.delete_entities(&[]).unwrap();
    assert!(!scene.update(cad.document(), &nothing), "no change");
}

#[test]
fn texts_are_drawn_as_their_letters() {
    let mut doc = Document::new();
    doc.insert_text_for_tests("NOTA", 0.0, 0.0);
    let cad = CadDocument::from_document(doc);
    let scene = scene_of(&cad);
    let bounds = scene.bounds().expect("the text has a box");
    let mut cam = camera();
    cam.fit(bounds);
    let img = render(&scene, &cam, DARK);
    let drawn = (0..100 * 100)
        .filter(|&i| !is_background(&img, i % 100, i / 100, DARK))
        .count();
    assert!(drawn > 50, "its letters are drawn ({drawn} pixels)");
    // "NOTA" in the built-in font: dozens of strokes, plus its picking box.
    assert!(scene.shape_count() > 20, "{} shapes", scene.shape_count());
}

#[test]
fn clipping() {
    // Inside, crossing, outside, degenerate, non-finite.
    let r = |a, b| clip(a, b, 0.0, 0.0, 10.0, 10.0);
    assert_eq!(r((1.0, 1.0), (2.0, 2.0)), Some(((1.0, 1.0), (2.0, 2.0))));
    assert_eq!(r((-5.0, 5.0), (15.0, 5.0)), Some(((0.0, 5.0), (10.0, 5.0))));
    assert_eq!(r((-5.0, -5.0), (-1.0, 20.0)), None);
    assert_eq!(r((3.0, 3.0), (3.0, 3.0)), Some(((3.0, 3.0), (3.0, 3.0))));
    assert_eq!(r((f64::NAN, 0.0), (1.0, 1.0)), None);
}

#[test]
fn a_diagonal_stays_exact_when_zoomed_in_a_million_times() {
    // y = x + 0.0000005 at 1e6 pixels per unit: screen y = 49.5 - (sx - 50),
    // so it lights (50, 49), (60, 39), (40, 59). Its ends are ±1e9 pixels
    // away, where f32 cannot tell pixels apart: only clipping in f64 before
    // converting keeps it on those pixels.
    let mut cad = CadDocument::new();
    cad.add_line(
        p(-1000.0, -1000.0 + 0.0000005),
        p(1000.0, 1000.0 + 0.0000005),
    )
    .unwrap();
    let mut cam = camera();
    cam.zoom_at(50.0, 50.0, 1e6);
    let img = render(&scene_of(&cad), &cam, DARK);
    for (x, y) in [(50, 49), (60, 39), (40, 59)] {
        assert_ne!(pixel(&img, x, y), DARK.background, "({x}, {y})");
    }
}

#[test]
fn a_preview_is_inked_on_transparency_and_fitted() {
    use arq_core::DrawItem;
    let item = |a: (f64, f64), b: (f64, f64)| DrawItem {
        shape: Shape::Line(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap()),
        color: Color::Index(1),
        linetype: None,
        run: None,
    };
    // A square far from the origin: it fills the preview whatever its place.
    let square = [
        item((1000.0, 1000.0), (1010.0, 1000.0)),
        item((1010.0, 1000.0), (1010.0, 1010.0)),
        item((1010.0, 1010.0), (1000.0, 1010.0)),
        item((1000.0, 1010.0), (1000.0, 1000.0)),
    ];
    let ink = [200, 210, 220];
    let image = crate::preview(&square, 40, [33, 40, 48], Some(ink));
    assert_eq!(
        (image.width, image.height, image.pixels.len()),
        (40, 40, 40 * 40 * 4)
    );
    let at = |x: usize, y: usize| {
        let i = (y * 40 + x) * 4;
        <[u8; 4]>::try_from(&image.pixels[i..i + 4]).unwrap()
    };
    assert_eq!(at(20, 20)[3], 0, "transparent inside the square");
    assert_eq!(at(0, 0)[3], 0, "and around it");
    // The square's left side, 5 % in: about two pixels from the edge.
    let left: Vec<[u8; 4]> = (1..4).map(|x| at(x, 20)).collect();
    assert!(
        left.iter().any(|px| px[3] > 0),
        "the left side is drawn: {left:?}"
    );
    for px in image
        .pixels
        .as_chunks::<4>()
        .0
        .iter()
        .filter(|px| px[3] == 255)
    {
        assert_eq!(&px[..3], ink, "every opaque pixel is the ink");
    }
    assert!(
        crate::preview(&[], 8, [33, 40, 48], Some(ink))
            .pixels
            .iter()
            .all(|&b| b == 0),
        "nothing: empty"
    );
}

#[test]
fn a_preview_keeps_each_shape_color_on_its_background() {
    use arq_core::DrawItem;
    let line = |y: f64, color: Color| DrawItem {
        shape: Shape::Line(Line::new(p(0.0, y), p(10.0, y)).unwrap()),
        color,
        linetype: None,
        run: None,
    };
    let items = [line(0.0, Color::Index(1)), line(10.0, Color::Index(7))];
    // The colors of the strokes, back from premultiplied alpha.
    let colors = |background: [u8; 3]| -> Vec<[u8; 3]> {
        let image = crate::preview(&items, 40, background, None);
        let (pixels, _) = image.pixels.as_chunks::<4>();
        pixels
            .iter()
            .filter(|px| px[3] >= 96)
            .map(|px| {
                let a = f64::from(px[3]);
                [0, 1, 2].map(|i| (f64::from(px[i]) * 255.0 / a).round().min(255.0) as u8)
            })
            .collect()
    };
    let near = |found: &[[u8; 3]], want: [u8; 3]| {
        found
            .iter()
            .any(|c| (0..3).all(|i| c[i].abs_diff(want[i]) <= 6))
    };
    let dark = colors([33, 40, 48]);
    assert!(near(&dark, [255, 0, 0]), "red, as its layer says");
    assert!(near(&dark, [255, 255, 255]), "ACI 7 white on dark");
    let light = colors([255, 255, 255]);
    assert!(near(&light, [255, 0, 0]));
    assert!(near(&light, [0, 0, 0]), "ACI 7 black on light");
    assert!(!near(&light, [255, 255, 255]));
}

#[test]
fn a_line_entering_at_the_top_edge_is_drawn_where_it_is() {
    // Found against the GPU renderer: tiny-skia, clipping a hairline that
    // starts above its canvas, drew it a pixel lower. The same line drawn
    // ten pixels lower, wholly inside, must give the same pixels shifted.
    let cam = Camera::new(160, 120);
    let rows = |shift: f64| {
        let mut cad = CadDocument::new();
        let (a, b) = ((148.8, -1.19 + shift), (160.17, 3.81 + shift));
        // Screen to world at one pixel per unit: x - 80, 60 - y.
        cad.add_line(p(a.0 - 80.0, 60.0 - a.1), p(b.0 - 80.0, 60.0 - b.1))
            .unwrap();
        let img = render(&scene_of(&cad), &cam, DARK);
        let top = shift as u32;
        (top..top + 3)
            .map(|y| (140..160).map(|x| pixel(&img, x, y)).collect::<Vec<_>>())
            .collect::<Vec<_>>()
    };
    let (entering, inside) = (rows(0.0), rows(10.0));
    assert!(
        inside.iter().flatten().any(|&c| c != DARK.background),
        "the line is drawn"
    );
    assert_eq!(entering, inside);
}

/// A 60 × 20 rectangle about the origin, its sides 6 wide (ADR 0038).
fn wide_frame(cad: &mut CadDocument, width: f64) -> arq_core::EntityId {
    let ring = [(-30.0, -10.0), (30.0, -10.0), (30.0, 10.0), (-30.0, 10.0)];
    let vertices: Vec<_> = ring.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    let style = arq_core::PolylineStyle {
        width,
        ..Default::default()
    };
    cad.add_polyline_with(&vertices, true, style).unwrap().0
}

#[test]
fn a_wide_polyline_fills_its_band() {
    let mut cad = CadDocument::new();
    wide_frame(&mut cad, 6.0);
    let img = render(&scene_of(&cad), &camera(), DARK);
    // Its bottom side runs on y = -10 (row 60), 6 wide: rows 57 to 62.
    for row in [58, 60, 62] {
        assert_eq!(pixel(&img, 50, row), [255, 255, 255], "row {row} is filled");
    }
    assert!(is_background(&img, 50, 65, DARK) && is_background(&img, 50, 54, DARK));
    assert!(
        is_background(&img, 50, 50, DARK),
        "the frame's middle stays empty"
    );
    // The mitered corner is filled out to (32, -12): column 82, row 62.
    assert_eq!(pixel(&img, 81, 61), [255, 255, 255]);
}

/// Records what a trace sends, in order.
#[derive(Default)]
struct Recorder {
    calls: Vec<char>,
}

impl Sink for Recorder {
    fn style(&mut self, _: [u8; 4], _: bool, _: u32) {}
    fn segment(&mut self, _: (f32, f32), _: (f32, f32)) {
        self.calls.push('s');
    }
    fn triangle(&mut self, _: (f32, f32), _: (f32, f32), _: (f32, f32)) {
        self.calls.push('t');
    }
    fn wide(&mut self, _: (f32, f32), _: (f32, f32), _: f32) {
        self.calls.push('w');
    }
    fn shade(&mut self, _: Option<PartShading>) {}
}

#[test]
fn fills_come_before_every_stroke() {
    let mut cad = CadDocument::new();
    // A line drawn before the wide polyline still ends on top of its band.
    cad.add_line(p(0.0, -40.0), p(0.0, 40.0)).unwrap();
    wide_frame(&mut cad, 6.0);
    let mut sink = Recorder::default();
    trace(&scene_of(&cad), &camera(), DARK, &mut sink);
    let first_segment = sink.calls.iter().position(|&c| c == 's').unwrap();
    let last_triangle = sink.calls.iter().rposition(|&c| c == 't').unwrap();
    assert!(last_triangle < first_segment, "{:?}", sink.calls);
    // Without width there is nothing to fill.
    let mut cad = CadDocument::new();
    wide_frame(&mut cad, 0.0);
    let mut sink = Recorder::default();
    trace(&scene_of(&cad), &camera(), DARK, &mut sink);
    assert!(!sink.calls.contains(&'t') && sink.calls.contains(&'s'));
}

#[test]
fn an_entry_knows_whether_it_fills() {
    // The fills' pass passes by the entries that have none, and still
    // fills those that have, among lines before and after them.
    let mut cad = CadDocument::new();
    cad.add_line(p(0.0, -40.0), p(0.0, 40.0)).unwrap();
    wide_frame(&mut cad, 6.0);
    wide_frame(&mut cad, 0.0);
    cad.add_circle(p(0.0, 0.0), 5.0).unwrap();
    let scene = scene_of(&cad);
    let fills: Vec<_> = scene.entries().iter().map(|e| e.fills).collect();
    assert_eq!(fills, [false, true, false, false]);
    let mut sink = Recorder::default();
    trace(&scene, &camera(), DARK, &mut sink);
    let triangles = sink.calls.iter().filter(|&&c| c == 't').count();
    assert!(triangles >= 8, "the wide frame's four sides: {triangles}");
    let first_segment = sink.calls.iter().position(|&c| c == 's').unwrap();
    assert!(sink.calls[..first_segment].iter().all(|&c| c == 't'));
}

#[test]
fn a_band_seen_a_million_times_closer_is_still_filled() {
    let mut cad = CadDocument::new();
    wide_frame(&mut cad, 6.0);
    let mut cam = camera();
    // Deep inside the bottom side: every pixel is in the band.
    cam.zoom_at(50.0, 60.0, 1e6);
    let img = render(&scene_of(&cad), &cam, DARK);
    for (x, y) in [(0, 0), (50, 50), (99, 99)] {
        assert_eq!(pixel(&img, x, y), [255, 255, 255], "({x}, {y})");
    }
}

#[test]
fn a_polygon_is_clipped_to_the_rectangle() {
    // A triangle with a corner outside on the right: a quadrilateral left.
    let kept = clip_polygon(
        &[(0.0, 0.0), (20.0, 0.0), (0.0, 10.0)],
        -1.0,
        -1.0,
        10.0,
        11.0,
    );
    assert_eq!(kept.len(), 4, "{kept:?}");
    assert!(
        kept.iter()
            .all(|&(x, y)| (-1.0..=10.0).contains(&x) && (-1.0..=11.0).contains(&y))
    );
    assert!(kept.contains(&(10.0, 0.0)) && kept.contains(&(10.0, 5.0)));
    // Wholly inside: unchanged; wholly outside: nothing.
    let inside = [(1.0, 1.0), (2.0, 1.0), (1.0, 2.0)];
    assert_eq!(clip_polygon(&inside, 0.0, 0.0, 5.0, 5.0), inside.to_vec());
    assert!(clip_polygon(&inside, 10.0, 10.0, 20.0, 20.0).is_empty());
    // A huge one round the rectangle: the rectangle itself.
    let huge = [(-1e9, -1e9), (1e9, -1e9), (0.0, 1e9)];
    let kept = clip_polygon(&huge, 0.0, 0.0, 4.0, 3.0);
    assert_eq!(kept.len(), 4, "{kept:?}");
}

#[test]
fn an_ellipse_draws_the_pixels_its_chords_drew() {
    // ADR 0040: an ellipse is now one exact shape, drawn chord by chord;
    // the image is the one its chords, as lines, made before.
    let e = arq_geometry::Ellipse::new(
        p(10.0, -5.0),
        Vector2::new(30.0, 12.0).unwrap(),
        0.45,
        0.3,
        4.9,
    )
    .unwrap();
    let mut exact = CadDocument::new();
    exact.add_ellipse(e).unwrap();
    let mut chords = CadDocument::new();
    for w in e.flatten().windows(2) {
        chords.add_line(w[0], w[1]).unwrap();
    }
    let light = Style {
        background: [250, 250, 250],
        lineweights: None,
        transparency: true,
        linetypes: 1.0,
    };
    for style in [DARK, light] {
        assert_eq!(
            render(&scene_of(&exact), &camera(), style),
            render(&scene_of(&chords), &camera(), style)
        );
    }
}

/// A non-uniform cubic spline, as one exact shape and as its chords.
fn spline_and_chords() -> (Scene, Scene) {
    let points = vec![
        p(-30.0, -10.0),
        p(-10.0, 25.0),
        p(5.0, -20.0),
        p(20.0, 18.0),
        p(35.0, 0.0),
    ];
    let knots = vec![0.0, 0.0, 0.0, 0.0, 0.35, 1.0, 1.0, 1.0, 1.0];
    let s = arq_geometry::Spline::new(3, points, vec![], knots, false).unwrap();
    let color = Color::Index(2);
    let chords = s
        .flatten()
        .windows(2)
        .filter_map(|w| Line::new(w[0], w[1]).ok())
        .map(|l| arq_core::DrawItem {
            shape: arq_core::Shape::Line(l),
            color,
            linetype: None,
            run: None,
        })
        .collect();
    let exact = vec![arq_core::DrawItem {
        shape: arq_core::Shape::Spline(std::sync::Arc::new(s)),
        color,
        linetype: None,
        run: None,
    }];
    (Scene::from_items(exact), Scene::from_items(chords))
}

#[test]
fn a_spline_draws_the_pixels_its_chords_drew() {
    // ADR 0042: a spline is one exact shape, drawn chord by chord.
    let (exact, chords) = spline_and_chords();
    let light = Style {
        background: [250, 250, 250],
        lineweights: None,
        transparency: true,
        linetypes: 1.0,
    };
    for style in [DARK, light] {
        assert_eq!(
            render(&exact, &camera(), style),
            render(&chords, &camera(), style)
        );
    }
}

/// The painter as it was before `Hairlines`: every stroke through
/// tiny-skia, one path per color.
struct TinySkia {
    pixmap: Pixmap,
    path: PathBuilder,
    fill: PathBuilder,
    rgb: Option<[u8; 3]>,
    dashed: bool,
}

impl Sink for TinySkia {
    fn style(&mut self, [r, g, b, _]: [u8; 4], dashed: bool, _: u32) {
        self.flush();
        self.rgb = Some([r, g, b]);
        self.dashed = dashed;
    }
    fn segment(&mut self, a: (f32, f32), b: (f32, f32)) {
        self.path.move_to(a.0, a.1);
        self.path.line_to(b.0, b.1);
    }
    fn triangle(&mut self, a: (f32, f32), b: (f32, f32), c: (f32, f32)) {
        self.fill.move_to(a.0, a.1);
        self.fill.line_to(b.0, b.1);
        self.fill.line_to(c.0, c.1);
        self.fill.close();
    }
    fn wide(&mut self, _: (f32, f32), _: (f32, f32), _: f32) {
        unreachable!("the former painter knew no lineweights");
    }
    fn shade(&mut self, _: Option<PartShading>) {
        unreachable!("nor gradients");
    }
}

impl TinySkia {
    fn flush(&mut self) {
        let Some([r, g, b]) = self.rgb else {
            return;
        };
        let mut paint = Paint::default();
        paint.set_color_rgba8(r, g, b, 255);
        let shift = Transform::from_translate(MARGIN_PX, MARGIN_PX);
        if let Some(fill) = std::mem::replace(&mut self.fill, PathBuilder::new()).finish() {
            paint.anti_alias = false;
            let rule = FillRule::Winding;
            self.pixmap.fill_path(&fill, &paint, rule, shift, None);
        }
        if let Some(path) = std::mem::replace(&mut self.path, PathBuilder::new()).finish() {
            paint.anti_alias = true;
            let stroke = Stroke {
                width: 0.0,
                dash: StrokeDash::new(DASH_PX.to_vec(), 0.0).filter(|_| self.dashed),
                ..Stroke::default()
            };
            self.pixmap.stroke_path(&path, &paint, &stroke, shift, None);
        }
    }

    /// `scene` through `camera` as tiny-skia alone painted it.
    fn render(scene: &Scene, camera: &Camera, style: Style) -> Image {
        let (width, height) = camera.size();
        let margin = MARGIN_PX as u32;
        let mut pixmap = Pixmap::new(width + 2 * margin, height + 2 * margin).unwrap();
        let [r, g, b] = style.background;
        pixmap.fill(tiny_skia::Color::from_rgba8(r, g, b, 255));
        let mut sink = TinySkia {
            pixmap,
            path: PathBuilder::new(),
            fill: PathBuilder::new(),
            rgb: None,
            dashed: false,
        };
        trace(scene, camera, style, &mut sink);
        sink.flush();
        let full = sink.pixmap.take();
        let (row, stride) = (width as usize * 4, (width + 2 * margin) as usize * 4);
        let pixels = (0..height as usize)
            .flat_map(|y| {
                let start = (y + margin as usize) * stride + margin as usize * 4;
                full[start..start + row].to_vec()
            })
            .collect();
        Image {
            width,
            height,
            pixels,
        }
    }
}

#[test]
fn a_drawing_paints_the_pixels_tiny_skia_painted() {
    let mut cad = CadDocument::new();
    for i in 0..60 {
        let (x, y) = ((i % 10) as f64 * 9.0 - 45.0, (i / 10) as f64 * 13.0 - 40.0);
        let color = Color::Index((i % 7 + 1) as u8);
        let (line, _) = cad.add_line(p(x, y), p(x + 7.3, y + 2.9)).unwrap();
        let (circle, _) = cad
            .add_circle(p(x + 3.0, y + 6.0), 2.2 + i as f64 * 0.01)
            .unwrap();
        cad.set_entity_color(&[line, circle], color).unwrap();
        cad.add_arc(p(x + 4.0, y + 4.0), 3.1, 0.2, 2.9).unwrap();
    }
    cad.add_line(p(-48.0, 0.0), p(48.0, 0.0)).unwrap(); // level
    cad.add_line(p(0.5, -48.0), p(0.5, 48.0)).unwrap(); // plumb
    cad.add_line(p(-500.0, -400.0), p(600.0, 450.0)).unwrap(); // beyond the view
    wide_frame(&mut cad, 4.0); // fills under strokes of the same color
    let scene = scene_of(&cad);
    let mut zoomed = Camera::new(300, 200);
    zoomed.zoom_at(150.0, 100.0, 7.0);
    let mut cameras = [Camera::new(300, 200), zoomed];
    cameras[0].fit(scene.bounds().unwrap());
    for camera in cameras {
        for style in [
            DARK,
            Style {
                background: [255, 255, 255],
                lineweights: None,
                transparency: true,
                linetypes: 1.0,
            },
        ] {
            let expected = TinySkia::render(&scene, &camera, style);
            assert!(
                expected
                    .pixels
                    .chunks(4)
                    .any(|c| c[..3] != style.background)
            );
            assert!(
                render(&scene, &camera, style) == expected,
                "{camera:?} {style:?}"
            );
        }
    }
    // A band first, crossed by lines of its color: its fill, painted
    // after them now, changes none of their pixels.
    let mut cad = CadDocument::new();
    wide_frame(&mut cad, 6.0);
    cad.add_line(p(0.3, -45.0), p(2.9, 45.0)).unwrap();
    let scene = scene_of(&cad);
    let expected = TinySkia::render(&scene, &camera(), DARK);
    assert!(
        render(&scene, &camera(), DARK) == expected,
        "fills under strokes"
    );
    // Dashed outlines, still tiny-skia's, between solid lines of their color.
    let line = |x: f64| DrawItem {
        shape: Shape::Line(Line::new(p(x, -30.0), p(x + 20.0, 25.0)).unwrap()),
        color: Color::Index(4),
        linetype: None,
        run: None,
    };
    let dashed = |x: f64| DrawItem {
        shape: Shape::Placeholder(arq_geometry::Bounds2::new(p(x, -20.3), p(x + 15.7, 10.4))),
        color: Color::Index(4),
        linetype: None,
        run: None,
    };
    let scene = Scene::from_items(vec![line(-40.0), dashed(-35.0), line(-10.0), dashed(5.0)]);
    let expected = TinySkia::render(&scene, &camera(), DARK);
    assert!(render(&scene, &camera(), DARK) == expected);
}

#[test]
fn a_pattern_too_fine_to_show_is_drawn_continuous() {
    // A 1.8-unit pattern at one pixel per unit: its dashes and gaps cannot
    // be told apart, so the line is drawn whole, as AutoCAD draws it; its
    // 1.5-pixel gaps would leave pixels empty if they were drawn.
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "FINE".to_owned(),
        description: "Fine".to_owned(),
        pattern: vec![0.3, -1.5],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Fine layer").unwrap();
    cad.set_layer_linetype(layer, "FINE").unwrap();
    let (line, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[line], layer).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    for x in 21..80 {
        assert_eq!(pixel(&img, x, 50), [255, 255, 255], "column {x}");
    }
    // LTSCALE 10: 3-pixel dashes and 15-pixel gaps, drawn as such, the
    // first dash grown to reach the end: x -30 to -25.5, then -10.5 to
    // -7.5 (columns 39.5 to 42.5).
    cad.set_global_linetype_scale(10.0).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(pixel(&img, 21, 50), [255, 255, 255]);
    assert!(is_background(&img, 30, 50, DARK), "the first gap is empty");
    assert_eq!(pixel(&img, 41, 50), [255, 255, 255]);
}

/// A block of three lines, each with its own linetype, inserted on a layer
/// drawn CENTER: one DASHED of its own (row 50), one ByBlock (row 40),
/// one ByLayer on a HIDDEN layer (row 60). Returns the drawing and the
/// insert.
pub(crate) fn block_of_three_linetypes() -> (CadDocument, arq_core::EntityId) {
    let mut cad = CadDocument::new();
    let definitions = [
        ("DASHED", vec![5.0, -5.0]),
        ("CENTER", vec![15.0, -5.0]),
        ("HIDDEN", vec![3.0, -5.0]),
    ]
    .map(|(name, pattern)| arq_core::LinetypeDefinition {
        name: name.to_owned(),
        description: String::new(),
        pattern,
        complex: Vec::new(),
    });
    cad.load_linetypes(&definitions).unwrap();
    let (hidden, _) = cad.create_layer("Hidden layer").unwrap();
    cad.set_layer_linetype(hidden, "HIDDEN").unwrap();
    let (center, _) = cad.create_layer("Center layer").unwrap();
    cad.set_layer_linetype(center, "CENTER").unwrap();
    let (own, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_linetype(&[own], "dashed").unwrap();
    let (by_block, _) = cad.add_line(p(-30.0, 9.5), p(30.0, 9.5)).unwrap();
    cad.set_entity_linetype(&[by_block], "ByBlock").unwrap();
    let (by_layer, _) = cad.add_line(p(-30.0, -10.5), p(30.0, -10.5)).unwrap();
    cad.set_entity_layer(&[by_layer], hidden).unwrap();
    // Written out, as drawings from other programs have it.
    cad.set_entity_linetype(&[by_layer], "ByLayer").unwrap();
    let (insert, _) = cad
        .create_block("THREE", p(0.0, 0.0), &[own, by_block, by_layer])
        .unwrap();
    cad.set_entity_layer(&[insert], center).unwrap();
    (cad, insert)
}

#[test]
fn a_blocks_contents_are_drawn_each_by_its_own_linetype() {
    let (cad, insert) = block_of_three_linetypes();
    let names: Vec<_> = cad
        .document()
        .drawing(insert)
        .unwrap()
        .iter()
        .map(|item| item.linetype.as_ref().map(|style| style.name.to_string()))
        .collect();
    assert_eq!(
        names,
        [
            Some("DASHED".to_owned()),
            Some("CENTER".to_owned()),
            Some("HIDDEN".to_owned())
        ]
    );
    let img = render(&scene_of(&cad), &camera(), DARK);
    // Each fitted to its ends. Its own DASHED: 5 on, 5 off, the first
    // dash to column 27.5.
    assert_eq!(pixel(&img, 22, 50), [255, 255, 255]);
    assert!(is_background(&img, 30, 50, DARK), "DASHED's first gap");
    // ByBlock, the insert's CENTER: 15 on, 5 off, the first dash to 37.5.
    assert_eq!(pixel(&img, 27, 40), [255, 255, 255], "CENTER's dash");
    assert!(is_background(&img, 40, 40, DARK), "CENTER's first gap");
    // ByLayer on its HIDDEN layer: 3 on, 5 off, the first dash to 23.5.
    assert_eq!(pixel(&img, 21, 60), [255, 255, 255]);
    assert!(is_background(&img, 25, 60, DARK), "HIDDEN's first gap");
}

/// Lineweights shown at 100 %, LWDEFAULT 0.25 mm (ADR 0047).
const SHOWN: Style = Style {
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

/// The rows lit in column `x`.
fn lit_rows(img: &Image, x: u32, style: Style) -> Vec<u32> {
    (0..img.height)
        .filter(|&y| !is_background(img, x, y, style))
        .collect()
}

/// A layer of `weight`, and a level line on it across the view at `y`.
fn weighted_line(cad: &mut CadDocument, name: &str, weight: &str, y: f64) -> arq_core::EntityId {
    let (layer, _) = cad.create_layer(name).unwrap();
    cad.set_layer_lineweight(layer, weight).unwrap();
    let (line, _) = cad.add_line(p(-40.0, y), p(40.0, y)).unwrap();
    cad.set_entity_layer(&[line], layer).unwrap();
    line
}

#[test]
fn a_lineweight_is_drawn_as_wide_as_its_pixels_when_shown() {
    let mut cad = CadDocument::new();
    weighted_line(&mut cad, "half", "0.50 mm", -0.5); // 2 pixels, row 50
    weighted_line(&mut cad, "thick", "2.11 mm", -30.5); // 8 pixels, row 80
    let scene = scene_of(&cad);
    let shown = render(&scene, &camera(), SHOWN);
    let rows = lit_rows(&shown, 50, SHOWN);
    let half: Vec<_> = rows.iter().copied().filter(|&y| y < 65).collect();
    let thick: Vec<_> = rows.iter().copied().filter(|&y| y >= 65).collect();
    assert_eq!(half.len(), 2, "{half:?}");
    assert!(half.contains(&50), "{half:?}");
    assert_eq!(thick.len(), 8, "{thick:?}");
    assert!(thick.contains(&80), "{thick:?}");
    // Square ends: half the width past each end, x -40 is column 10.
    assert!(
        !is_background(&shown, 7, 80, SHOWN),
        "8 / 2 pixels past its start"
    );
    assert!(is_background(&shown, 4, 80, SHOWN), "no further");
    // Not shown: one pixel each, as ever.
    let hidden = render(&scene, &camera(), DARK);
    assert_eq!(lit_rows(&hidden, 50, DARK), [50, 80]);
}

#[test]
fn a_thin_line_crossing_a_wide_one_stays_on_top() {
    let mut cad = CadDocument::new();
    let (red, _) = cad.add_line(p(0.5, -40.0), p(0.5, 40.0)).unwrap();
    cad.set_entity_color(&[red], Color::Index(1)).unwrap();
    // Drawn after the red line, and wide: still under it.
    weighted_line(&mut cad, "thick", "2.11 mm", -0.5);
    let img = render(&scene_of(&cad), &camera(), SHOWN);
    assert_eq!(
        pixel(&img, 50, 50),
        [255, 0, 0],
        "the thin red over the wide"
    );
    assert_eq!(pixel(&img, 40, 50), [255, 255, 255], "the wide elsewhere");
}

#[test]
fn default_takes_lwdefault_and_a_shown_hairline_draws_as_ever() {
    let mut cad = CadDocument::new();
    let (line, _) = cad.add_line(p(-40.0, -0.5), p(40.0, -0.5)).unwrap();
    let (circle, _) = cad.add_circle(p(10.0, 20.0), 9.3).unwrap();
    weighted_line(&mut cad, "thin", "0.25 mm", 10.5);
    let scene = scene_of(&cad);
    // Every lineweight one pixel: shown or not, the very same pixels.
    assert!(render(&scene, &camera(), SHOWN) == render(&scene, &camera(), DARK));
    // A wider LWDEFAULT widens what is drawn Default (layer 0's).
    let wide_default = Style {
        lineweights: Some(crate::LineweightDisplay {
            default_mm: 0.53,
            ..crate::LineweightDisplay::default()
        }),
        ..SHOWN
    };
    let img = render(&scene, &camera(), wide_default);
    let near_line: Vec<_> = lit_rows(&img, 30, wide_default)
        .into_iter()
        .filter(|&y| (45..55).contains(&y))
        .collect();
    assert_eq!(near_line.len(), 2, "{near_line:?}");
    let _ = (line, circle);
}

#[test]
fn a_wide_dashed_line_keeps_its_gaps() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![10.0, -10.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let line = weighted_line(&mut cad, "dashed", "1.00 mm", -0.5);
    cad.set_entity_linetype(&[line], "DASHED").unwrap();
    let img = render(&scene_of(&cad), &camera(), SHOWN);
    // Fitted from x -40 (column 10): the first dash grown to 15 (10-25),
    // 25-35 a gap, 35-45 drawn.
    assert_eq!(lit_rows(&img, 15, SHOWN).len(), 4, "a dash, 4 pixels wide");
    assert!(lit_rows(&img, 30, SHOWN).is_empty(), "the gap between");
    assert_eq!(lit_rows(&img, 40, SHOWN).len(), 4);
}

#[test]
fn a_point_on_a_wide_layer_is_still_drawn_as_its_cross() {
    // A POINT of its own lineweight, 2.11 mm (group 370), as a file has it.
    let dxf = "0\nSECTION\n2\nENTITIES\n0\nPOINT\n8\n0\n370\n211\n\
               10\n0.5\n20\n-0.5\n30\n0\n0\nENDSEC\n0\nEOF\n";
    let path = std::env::temp_dir().join(format!("wide-point-{}.dxf", std::process::id()));
    std::fs::write(&path, dxf).unwrap();
    let cad = CadDocument::open(&path).unwrap();
    std::fs::remove_file(&path).unwrap();
    let own: Vec<_> = cad
        .document()
        .styles_in(arq_core::Space::Model)
        .map(|s| s.lineweight)
        .collect();
    assert_eq!(own, [arq_core::LineweightSetting::Hundredths(211)]);
    let img = render(&scene_of(&cad), &camera(), SHOWN);
    assert!(
        !is_background(&img, 50, 50, SHOWN),
        "its cross, one pixel wide"
    );
    assert!(is_background(&img, 50, 54, SHOWN), "not 8 pixels wide");
}

#[test]
fn a_dashed_circle_keeps_its_pattern_along_its_chords() {
    // A circle is drawn in short chords: the pattern runs on across them,
    // so its gaps show; were each chord a curve of its own, shorter than a
    // dash, the circle would be drawn whole.
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![5.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (circle, _) = cad.add_circle(p(0.0, 0.0), 30.0).unwrap();
    cad.set_entity_linetype(&[circle], "DASHED").unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    let lit = (0..360)
        .filter(|&degrees| {
            let a = f64::from(degrees).to_radians();
            let (x, y) = (50.0 + 30.0 * a.cos(), 50.0 - 30.0 * a.sin());
            !is_background(&img, x.round() as u32, y.round() as u32, DARK)
        })
        .count();
    assert!((90..270).contains(&lit), "about half drawn: {lit} of 360");
}

#[test]
fn a_point_is_drawn_with_the_drawing_s_point_style() {
    // At (0.5, -0.5): the middle of pixel (50, 50).
    let mut cad = CadDocument::new();
    cad.add_point(arq_geometry::Point3::new(0.5, -0.5, 0.0).unwrap())
        .unwrap();
    let mut zoomed = camera();
    zoomed.zoom_at(50.5, 50.5, 4.0);
    // A cross 20 % of the view: 10 pixels each side, whatever the zoom;
    // the scene drawn before takes the new style.
    let mut scene = scene_of(&cad);
    let changes = cad.set_point_style(2, -20.0).unwrap();
    assert!(scene.update(cad.document(), &changes));
    for cam in [camera(), zoomed] {
        let img = render(&scene, &cam, DARK);
        assert_eq!(pixel(&img, 45, 50), [255, 255, 255], "the cross's arm");
        assert_eq!(pixel(&img, 50, 45), [255, 255, 255]);
        assert!(is_background(&img, 35, 50, DARK), "past its end");
    }
    // 20 units: 10 pixels each side at one a unit, 40 zoomed in 4 times.
    cad.set_point_style(2, 20.0).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert!(is_background(&img, 35, 50, DARK));
    let img = render(&scene_of(&cad), &zoomed, DARK);
    assert_eq!(
        pixel(&img, 35, 50),
        [255, 255, 255],
        "it zooms with the drawing"
    );
    // Nothing for PDMODE 1, a lone pixel for a dot.
    cad.set_point_style(1, -20.0).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert!(is_background(&img, 50, 50, DARK) && is_background(&img, 45, 50, DARK));
    cad.set_point_style(0, -20.0).unwrap();
    let img = render(&scene_of(&cad), &camera(), DARK);
    assert_eq!(pixel(&img, 50, 50), [255, 255, 255], "a dot");
    assert!(is_background(&img, 52, 50, DARK) && is_background(&img, 50, 48, DARK));
}

#[test]
fn viewports_painted_at_once_are_as_one_after_another() {
    use crate::sheet::tests::{DESK, camera, side_by_side};

    let sheet = side_by_side();
    let frame = sheet.frame(&camera(), Style::default(), &DESK, Vec::new(), 1.0);
    let painted = |at_once: bool| {
        let mut picture = canvas(frame.paper.camera.size());
        paint_under(&mut picture, &frame.under, frame.ratio, MARGIN_PX);
        for run in frame.runs_apart() {
            if at_once {
                paint_windows(&mut picture, run);
            } else {
                for layer in run {
                    let (own, mask) = paint_window(&picture, layer);
                    put_back(&mut picture, layer, &own, mask.as_ref());
                }
            }
        }
        cut_out(&picture, frame.paper.camera.size()).pixels
    };
    let (one_by_one, at_once) = (painted(false), painted(true));
    assert!(one_by_one.as_chunks::<4>().0.iter().any(|px| px[0] < 60));
    assert!(one_by_one == at_once);
}
