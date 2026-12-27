//! Tests of the GPU renderer (a submodule of `gpu`): each scene drawn by the
//! CPU rasterizer, the floor path, and by the GPU, which must draw the same
//! thing (ADR 0013 D5.8).
//!
//! They need a graphics adapter. Without one they say so and pass, unless
//! `ARQ_GPU_TESTS=require` is set, as on the reference machine, where a
//! missing adapter fails them. `ARQ_GPU_BACKEND` picks the backend (`vulkan`,
//! `opengl`, `software`, ...); by default a hardware adapter, else the first
//! software one.
//!
//! Antialiasing differs between tiny-skia and the GPU, so images are compared
//! by what they draw: where one draws a pixel with some contrast, the other
//! must draw something, however faint, within one pixel of it; and full
//! colors must be the same.
//!
//! One at a time ([`one_at_a_time`]): two threads making Vulkan instances at
//! once crash NVIDIA's loader. The application never does, its checks each
//! in a child process (ADR 0007); the test harness runs tests on threads.

use arq_core::{CadDocument, Color, DrawItem, Shape};
use arq_geometry::{Bounds2, Point2};

use super::*;
use crate::View;
use crate::overlay::{Overlay, OverlayItem, OverlayLabel};
use crate::raster::render;

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};
const LIGHT: Style = Style {
    background: [250, 250, 250],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};
const WHITE: [u8; 3] = [255, 255, 255];
/// Below this difference from the background in every channel, a pixel is
/// an antialiasing ghost.
const GHOST: u8 = 24;

/// Held by each test that makes a GPU instance, for the whole test.
pub(super) fn one_at_a_time() -> std::sync::MutexGuard<'static, ()> {
    static GPU: std::sync::Mutex<()> = std::sync::Mutex::new(());
    // A failed test poisons the lock; the next one still runs alone.
    GPU.lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner)
}

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A renderer, or `None` with a note when this machine has no adapter.
pub(super) fn renderer(antialias: bool) -> Option<GpuRenderer> {
    let wanted = std::env::var("ARQ_GPU_BACKEND")
        .ok()
        .filter(|v| !v.is_empty());
    let candidates: Vec<GpuBackend> = match wanted.as_deref() {
        Some(name) => vec![GpuBackend::parse(name).expect("ARQ_GPU_BACKEND")],
        None => vec![
            GpuBackend::Dx12,
            GpuBackend::Metal,
            GpuBackend::Vulkan,
            GpuBackend::OpenGl,
            GpuBackend::Software,
        ],
    };
    let mut errors = Vec::new();
    let mut software = None;
    for backend in candidates {
        // Only a missing adapter skips: where one exists, the renderer must
        // build on it, or the test fails.
        if let Err(e) = pollster::block_on(crate::gpu_probe::offscreen_adapter(backend)) {
            errors.push(format!("{}: {e}", backend.name()));
            continue;
        }
        let r = GpuRenderer::new(backend, antialias)
            .unwrap_or_else(|e| panic!("{}: an adapter, but no renderer: {e}", backend.name()));
        if r.adapter().device_type != "Cpu" {
            return Some(r);
        }
        software = software.or(Some(r));
    }
    if software.is_some() {
        return software;
    }
    let required = std::env::var("ARQ_GPU_TESTS").is_ok_and(|v| v == "require");
    assert!(
        !required,
        "ARQ_GPU_TESTS=require but no adapter: {errors:?}"
    );
    eprintln!("no graphics adapter, GPU renderer not checked: {errors:?}");
    None
}

fn pixel(img: &Image, x: u32, y: u32) -> [u8; 3] {
    let i = ((y * img.width + x) * 4) as usize;
    [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]]
}

/// Pixels touched at all, however faintly.
fn drew(img: &Image, style: Style) -> Vec<bool> {
    img.pixels
        .as_chunks::<4>()
        .0
        .iter()
        .map(|px| [px[0], px[1], px[2]] != style.background)
        .collect()
}

/// Pixels drawn with some contrast. Antialiasing spreads a line's faint
/// edges differently in tiny-skia and on the GPU.
fn lit(img: &Image, style: Style) -> Vec<bool> {
    img.pixels
        .as_chunks::<4>()
        .0
        .iter()
        .map(|px| (0..3).any(|c| px[c].abs_diff(style.background[c]) >= GHOST))
        .collect()
}

/// Whether `mask` lights a pixel within one of `(x, y)`.
/// Beyond the image's edge nothing can be seen, so a neighbor there counts:
/// a line a tenth of a pixel outside the view lights the edge row on the
/// CPU, whose antialiasing spreads half a pixel, and the row beyond on the
/// GPU.
fn near(mask: &[bool], width: u32, height: u32, x: u32, y: u32) -> bool {
    let (x, y) = (i64::from(x), i64::from(y));
    (-1..=1).any(|dy| {
        (-1..=1).any(|dx| {
            let (nx, ny) = (x + dx, y + dy);
            let outside = nx < 0 || ny < 0 || nx >= i64::from(width) || ny >= i64::from(height);
            outside || mask[(ny * i64::from(width) + nx) as usize]
        })
    })
}

/// The GPU draws what the CPU draws: same size, what either draws clearly
/// drawn by the other within one pixel, and each of the shapes' `inks` in
/// both.
/// Returns how many pixels the CPU lit, so a case that draws nothing shows.
pub(super) fn assert_same(
    cpu: &Image,
    gpu: &Image,
    style: Style,
    inks: &[[u8; 3]],
    case: &str,
) -> usize {
    assert_eq!(
        (gpu.width, gpu.height, gpu.pixels.len()),
        (cpu.width, cpu.height, cpu.pixels.len()),
        "{case}: size"
    );
    assert!(
        gpu.pixels.as_chunks::<4>().0.iter().all(|px| px[3] == 255),
        "{case}: opaque"
    );
    let (w, h) = (cpu.width, cpu.height);
    let (cpu_lit, gpu_lit) = (lit(cpu, style), lit(gpu, style));
    let (cpu_drew, gpu_drew) = (drew(cpu, style), drew(gpu, style));
    for y in 0..h {
        for x in 0..w {
            let i = (y * w + x) as usize;
            assert!(
                !gpu_lit[i] || near(&cpu_drew, w, h, x, y),
                "{case}: the GPU lit ({x}, {y}) {:?}, far from what the CPU drew",
                pixel(gpu, x, y)
            );
            assert!(
                !cpu_lit[i] || near(&gpu_drew, w, h, x, y),
                "{case}: the GPU left ({x}, {y}) and all around it empty, \
                 where the CPU drew {:?}",
                pixel(cpu, x, y)
            );
        }
    }
    let has = |img: &Image, ink: [u8; 3]| {
        img.pixels
            .as_chunks::<4>()
            .0
            .iter()
            .any(|px| [px[0], px[1], px[2]] == ink)
    };
    for &ink in inks {
        assert!(has(cpu, ink), "{case}: the CPU never draws {ink:?}");
        assert!(has(gpu, ink), "{case}: the GPU never draws {ink:?}");
    }
    cpu_lit.iter().filter(|&&l| l).count()
}

/// Whether `gpu` draws the shaded styles itself. A card that cannot clamp
/// a depth bias, as the reference machine's GT 730, leaves them to the CPU
/// (`a_card_that_cannot_clamp_a_depth_bias_leaves_the_shaded_styles_to_the_cpu`):
/// there is nothing of its own to compare.
fn shades(gpu: &GpuRenderer) -> bool {
    if !gpu.shades() {
        eprintln!(
            "{}: the CPU paints the shaded styles, not compared",
            gpu.adapter().adapter
        );
    }
    gpu.shades()
}

fn both(gpu: &mut GpuRenderer, scene: &Scene, camera: &Camera, style: Style) -> (Image, Image) {
    let cpu = render(scene, camera, style);
    let drawn = gpu
        .render(scene, camera, style, &Overlay::default())
        .expect("the GPU draws");
    (cpu, drawn)
}

#[test]
fn the_gpu_draws_what_the_cpu_draws() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        draws_what_the_cpu_draws(&mut gpu);
    }
}

fn draws_what_the_cpu_draws(gpu: &mut GpuRenderer) {
    eprintln!(
        "GPU renderer on {:?}, {} samples",
        gpu.adapter(),
        gpu.samples()
    );
    let camera = Camera::new(100, 100);

    // A line on row 50, hand-checked as in the rasterizer's tests.
    let mut cad = CadDocument::new();
    cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert_eq!(pixel(&img, 50, 50), [255, 255, 255], "ACI 7 white on dark");
    assert_eq!(pixel(&img, 50, 45), DARK.background, "rows away stay empty");
    assert_eq!(pixel(&img, 10, 50), DARK.background, "beyond its end");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "a line") > 0);

    // A ByLayer pattern must reach both implementations of the model-space
    // renderer from the same derived scene.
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
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    // Fitted to its ends: the first dash to column 27.5, the last from
    // 72.5 to the end.
    assert_eq!(pixel(&img, 22, 50), WHITE);
    assert_eq!(pixel(&img, 30, 50), DARK.background);
    assert_eq!(pixel(&img, 35, 50), WHITE);
    assert_eq!(pixel(&img, 79, 50), WHITE, "it ends on a dash");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "layer linetype") > 0);

    // Too fine to show: continuous in both, the same pixels.
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "FINE".to_owned(),
        description: "Fine".to_owned(),
        // A 1.8-pixel repetition, its 1.5-pixel gaps wide enough to leave
        // pixels empty if they were drawn.
        pattern: vec![0.3, -1.5],
        complex: Vec::new(),
    }])
    .unwrap();
    cad.set_layer_linetype(layer, "FINE").unwrap();
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    for x in 21..80 {
        assert_eq!(pixel(&img, x, 50), WHITE, "no gap drawn at column {x}");
    }
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "too fine a linetype") > 0);

    // A block's contents, each by its own linetype, the same in both.
    let (cad, _) = crate::raster::tests::block_of_three_linetypes();
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert_eq!(img.pixels.len(), cpu.pixels.len());
    assert_eq!(pixel(&img, 30, 50), DARK.background, "DASHED's gap");
    assert_eq!(pixel(&img, 27, 40), WHITE, "CENTER's dash");
    assert_eq!(pixel(&img, 25, 60), DARK.background, "HIDDEN's gap");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "a block's linetypes") > 0);

    // SHX strokes inserted at complex pattern anchors use the same vectors
    // in the CPU rasterizer and retained GPU geometry.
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
    let mut scene = Scene::build(cad.document());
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
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert!(
        // At the end of the first dash, grown to x -15 (column 35).
        (46..50).any(|y| (34..40).any(|x| pixel(&cpu, x, y) == WHITE)),
        "CPU reference contains the SHX strokes"
    );
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "complex SHX linetype") > 0);

    // Colors on a light background.
    let mut cad = CadDocument::new();
    let (red, _) = cad.add_line(p(-30.0, 10.5), p(30.0, 10.5)).unwrap();
    cad.set_entity_color(&[red], Color::Index(1)).unwrap();
    let (rgb, _) = cad.add_line(p(-30.0, -10.5), p(30.0, -10.5)).unwrap();
    let green = Color::Rgb {
        r: 10,
        g: 200,
        b: 30,
    };
    cad.set_entity_color(&[rgb], green).unwrap();
    cad.add_line(p(-30.0, -20.5), p(30.0, -20.5)).unwrap();
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, LIGHT);
    assert_eq!(pixel(&img, 50, 39), [255, 0, 0]);
    assert_eq!(pixel(&img, 50, 60), [10, 200, 30]);
    assert_eq!(pixel(&img, 50, 70), [0, 0, 0], "ACI 7 black on light");
    assert!(
        assert_same(
            &cpu,
            &img,
            LIGHT,
            &[[255, 0, 0], [10, 200, 30], [0, 0, 0]],
            "colors"
        ) > 0
    );

    // Circles and arcs, large and down to a dot, and a diagonal.
    let mut cad = CadDocument::new();
    cad.add_circle(p(0.0, 0.0), 20.5).unwrap();
    cad.add_circle(p(-30.0, 30.0), 3.0).unwrap();
    cad.add_circle(p(30.0, 30.0), 0.2).unwrap();
    cad.add_arc(p(0.0, 0.0), 40.0, 0.3, 2.5).unwrap();
    cad.add_line(p(-45.0, -45.0), p(45.0, -10.0)).unwrap();
    let scene = Scene::build(cad.document());
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert_eq!(pixel(&img, 50, 50), DARK.background, "a circle is hollow");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "curves") > 0);

    // Points, and an entity not drawn yet outlined dashed, on pixel middles
    // so both draw them in full.
    let items = vec![
        DrawItem {
            shape: Shape::Point(p(-20.5, 20.5)),
            color: Color::Index(2),
            linetype: None,
            run: None,
        },
        DrawItem {
            shape: Shape::Placeholder(Bounds2::new(p(-10.5, -30.5), p(40.5, 10.5))),
            color: Color::Index(4),
            linetype: None,
            run: None,
        },
    ];
    let scene = Scene::from_items(items);
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert!(
        assert_same(
            &cpu,
            &img,
            DARK,
            &[[255, 255, 0], [0, 255, 255]],
            "points and dashes"
        ) > 0
    );

    // Survey coordinates, and a line zoomed in a million times.
    let mut cad = CadDocument::new();
    let (x0, y0) = (500_000.0, 9_977_000.0);
    cad.add_line(p(x0 - 30.0, y0 - 0.5), p(x0 + 30.0, y0 - 0.5))
        .unwrap();
    let mut survey = camera;
    survey.fit(Bounds2::new(
        p(x0 - 45.0, y0 - 45.0),
        p(x0 + 45.0, y0 + 45.0),
    ));
    let (cpu, img) = both(gpu, &Scene::build(cad.document()), &survey, DARK);
    assert_eq!(
        pixel(&img, 50, 50),
        [255, 255, 255],
        "row 50, as at the origin"
    );
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "survey coordinates") > 0);
    let mut cad = CadDocument::new();
    cad.add_line(p(-1000.0, 0.0000005), p(1000.0, 0.0000005))
        .unwrap();
    let mut close = camera;
    close.zoom_at(50.0, 50.0, 1e6);
    let (cpu, img) = both(gpu, &Scene::build(cad.document()), &close, DARK);
    assert_eq!(pixel(&img, 0, 49), [255, 255, 255]);
    assert_eq!(pixel(&img, 99, 49), [255, 255, 255]);
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "a million times closer") > 0);

    // A busy drawing at another size, which renews the GPU's images.
    let mut cad = CadDocument::new();
    let mut seed: u64 = 0x9E37_79B9_7F4A_7C15;
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        (seed >> 11) as f64 / (1u64 << 53) as f64 * 200.0 - 100.0
    };
    for _ in 0..400 {
        let (x, y) = (next(), next());
        cad.add_line(p(x, y), p(x + next() / 10.0, y + next() / 10.0))
            .unwrap();
    }
    let mut wide = Camera::new(320, 180);
    let scene = Scene::build(cad.document());
    wide.fit(scene.bounds().unwrap());
    let (cpu, img) = both(gpu, &scene, &wide, DARK);
    assert!(assert_same(&cpu, &img, DARK, &[], "400 lines at 320x180") > 1000);

    // A long diagonal seen a million times closer: kept relative to its
    // region, it lands where the CPU puts it, not off by its endpoints'
    // rounding.
    let mut cad = CadDocument::new();
    // Through (0, -0.00003): inside the view, which spans ±0.00005.
    cad.add_line(p(-1000.0, -1000.00003), p(1000.0, 999.99997))
        .unwrap();
    let mut close = camera;
    close.zoom_at(50.0, 50.0, 1e6);
    let (cpu, img) = both(gpu, &Scene::build(cad.document()), &close, DARK);
    assert!(assert_same(&cpu, &img, DARK, &[], "a diagonal 10^6 closer") > 50);

    // Kept on the GPU: panning within the region and zooming within the
    // band draw from what was built; leaving the band builds again. Each
    // frame matches the CPU.
    let scene = Scene::build(cad_with_lines(300).document());
    let mut cam = Camera::new(160, 120);
    cam.fit(scene.bounds().unwrap());
    let (cpu, img) = both(gpu, &scene, &cam, DARK);
    assert!(assert_same(&cpu, &img, DARK, &[], "kept: first") > 200);
    let built = gpu.builds();
    cam.pan(37.0, -21.0);
    cam.zoom_at(80.0, 60.0, 1.6);
    let (cpu, img) = both(gpu, &scene, &cam, DARK);
    assert!(assert_same(&cpu, &img, DARK, &[], "kept: panned, zoomed") > 100);
    assert_eq!(gpu.builds(), built, "nothing built again");
    cam.zoom_at(80.0, 60.0, 1.6);
    let (cpu, img) = both(gpu, &scene, &cam, DARK);
    assert!(assert_same(&cpu, &img, DARK, &[], "kept: past the band") > 50);
    assert_eq!(gpu.builds(), built + 1, "built again past the band");

    // Nothing to draw: the background alone.
    let img = gpu
        .render(&Scene::default(), &camera, DARK, &Overlay::default())
        .expect("empty");
    assert!(lit(&img, DARK).iter().all(|&l| !l), "an empty scene");
}

/// `count` random short lines over ±100.
fn cad_with_lines(count: usize) -> CadDocument {
    let mut cad = CadDocument::new();
    let mut seed: u64 = 0x2545_F491_4F6C_DD1D;
    let mut next = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        (seed >> 11) as f64 / (1u64 << 53) as f64 * 200.0 - 100.0
    };
    for _ in 0..count {
        let (x, y) = (next(), next());
        cad.add_line(p(x, y), p(x + next() / 10.0, y + next() / 10.0))
            .unwrap();
    }
    cad
}

#[test]
fn the_gpu_fills_what_the_cpu_fills() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        fills_what_the_cpu_fills(&mut gpu);
    }
}

/// Wide polylines (ADR 0038): a mitered frame, an arc's ring, a taper, and
/// a red line across a band, drawn over it by both.
fn fills_what_the_cpu_fills(gpu: &mut GpuRenderer) {
    let camera = Camera::new(100, 100);
    let mut cad = CadDocument::new();
    let wide = |width| arq_core::PolylineStyle {
        width,
        ..Default::default()
    };
    let ring = [(-40.0, -30.0), (10.0, -30.0), (10.0, 0.0), (-40.0, 0.0)];
    let vertices: Vec<_> = ring.iter().map(|&(x, y)| (p(x, y), 0.0)).collect();
    cad.add_polyline_with(&vertices, true, wide(5.0)).unwrap();
    cad.add_polyline_with(
        &[(p(15.0, 20.0), 1.0), (p(40.0, 20.0), 0.0)],
        false,
        wide(3.0),
    )
    .unwrap();
    let (red, _) = cad.add_line(p(-45.0, -20.5), p(45.0, -20.5)).unwrap();
    cad.set_entity_color(&[red], Color::Index(1)).unwrap();
    let scene = Scene::build(cad.document());
    for style in [DARK, LIGHT] {
        let (cpu, img) = both(gpu, &scene, &camera, style);
        let lit = assert_same(&cpu, &img, style, &[[255, 0, 0]], "wide polylines");
        assert!(lit > 800, "the bands are filled: {lit} pixels");
        // The red line crosses the frame's left side (x = -40, column 10)
        // on row 70, over its band.
        assert_eq!(
            pixel(&cpu, 10, 70),
            [255, 0, 0],
            "CPU: the line over the band"
        );
        assert_eq!(
            pixel(&img, 10, 70),
            [255, 0, 0],
            "GPU: the line over the band"
        );
    }
}

#[test]
fn the_overlay_is_drawn_over_the_drawing() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        overlay_draws(&mut gpu);
    }
}

fn overlay_draws(gpu: &mut GpuRenderer) {
    const BLUE: [u8; 4] = [30, 144, 255, 255];
    let camera = Camera::new(100, 100);
    let stroke = |points: Vec<[f32; 2]>, width, dashed, crisp| OverlayItem::Stroke {
        points,
        rgba: BLUE,
        width,
        dashed,
        closed: false,
        crisp,
    };
    let draw = |gpu: &mut GpuRenderer, items: Vec<OverlayItem>, labels, ratio| {
        let overlay = Overlay {
            items,
            labels,
            ratio,
        };
        gpu.render(&Scene::default(), &camera, DARK, &overlay)
            .expect("drawn")
    };
    let blue = [30, 144, 255];
    let bg = DARK.background;

    // A translucent fill, blended over the background.
    let img = draw(
        gpu,
        vec![OverlayItem::Fill {
            min: [10.0, 10.0],
            max: [30.0, 20.0],
            rgba: [30, 144, 255, 40],
        }],
        vec![],
        1.0,
    );
    let mixed: Vec<u8> = (0..3)
        .map(|c| {
            let (b, f) = (f32::from(bg[c]), f32::from(blue[c]));
            (b + (f - b) * 40.0 / 255.0).round() as u8
        })
        .collect();
    for (got, want) in pixel(&img, 20, 15).iter().zip(&mixed) {
        assert!(
            got.abs_diff(*want) <= 2,
            "fill {:?} vs {mixed:?}",
            pixel(&img, 20, 15)
        );
    }
    assert_eq!(pixel(&img, 5, 15), bg, "outside the fill");

    // Three wide through row 50's middle: rows 49 to 51 full, 47 and 53
    // untouched.
    let img = draw(
        gpu,
        vec![stroke(vec![[10.0, 50.5], [90.0, 50.5]], 3.0, false, false)],
        vec![],
        1.0,
    );
    for row in 49..=51 {
        assert_eq!(pixel(&img, 50, row), blue, "row {row}");
    }
    assert_eq!(pixel(&img, 50, 47), bg);
    assert_eq!(pixel(&img, 50, 53), bg);

    // Crisp, one wide: exactly row 30, ends included.
    let img = draw(
        gpu,
        vec![stroke(vec![[10.3, 30.8], [20.6, 30.2]], 1.0, false, true)],
        vec![],
        1.0,
    );
    for x in 10..=20 {
        assert_eq!(pixel(&img, x, 30), blue, "column {x}");
    }
    assert_eq!(pixel(&img, 15, 29), bg);
    assert_eq!(pixel(&img, 15, 31), bg);
    assert_eq!(pixel(&img, 21, 30), bg);

    // Dashed and crisp: four on, two off, from x = 10.
    let img = draw(
        gpu,
        vec![stroke(vec![[10.0, 70.0], [40.0, 70.0]], 1.0, true, true)],
        vec![],
        1.0,
    );
    let row: Vec<bool> = (10..30).map(|x| pixel(&img, x, 70) == blue).collect();
    assert!(row[0] && row[3] && !row[5] && row[7] && !row[11], "{row:?}");

    // A text Qt painted, premultiplied, at its whole pixels.
    let red = OverlayLabel {
        at: [60, 60],
        width: 3,
        height: 2,
        pixels: [255, 0, 0, 255].repeat(6),
    };
    let img = draw(gpu, vec![], vec![red], 1.0);
    assert_eq!(pixel(&img, 60, 60), [255, 0, 0]);
    assert_eq!(pixel(&img, 62, 61), [255, 0, 0]);
    assert_eq!(pixel(&img, 63, 60), bg);
    assert_eq!(pixel(&img, 60, 62), bg);

    // A convex polygon, filled flat: a diamond around (50, 50).
    let diamond = OverlayItem::Polygon {
        points: vec![[50.0, 30.0], [70.0, 50.0], [50.0, 70.0], [30.0, 50.0]],
        rgba: BLUE,
    };
    let img = draw(gpu, vec![diamond.clone()], vec![], 1.0);
    assert_eq!(pixel(&img, 50, 50), blue);
    assert_eq!(pixel(&img, 50, 33), blue, "near its top corner");
    assert_eq!(pixel(&img, 35, 35), bg, "outside its side");

    // A picture on its parallelogram, in its place among the items: over
    // the diamond, under the fill drawn after it. Two red pixels stretched
    // over 20 by 10, from (40, 45).
    let red = OverlayItem::Picture {
        width: 2,
        height: 1,
        pixels: [255, 0, 0, 255].repeat(2),
        at: [40.0, 45.0],
        across: [20.0, 0.0],
        down: [0.0, 10.0],
    };
    let green = OverlayItem::Fill {
        min: [55.0, 45.0],
        max: [65.0, 55.0],
        rgba: [0, 200, 0, 255],
    };
    let img = draw(gpu, vec![diamond, red, green], vec![], 1.0);
    assert_eq!(
        pixel(&img, 45, 50),
        [255, 0, 0],
        "the picture over the diamond"
    );
    assert_eq!(
        pixel(&img, 58, 50),
        [0, 200, 0],
        "the fill over the picture"
    );
    assert_eq!(pixel(&img, 50, 40), blue, "the diamond outside the picture");
    assert_eq!(pixel(&img, 38, 50), blue, "the picture starts at x = 40");

    // Sampled smoothly, as QPainter's smooth transform: red to blue across
    // 20 pixels blends between them in the middle, not a hard step.
    let ramp = OverlayItem::Picture {
        width: 2,
        height: 1,
        pixels: [[255, 0, 0, 255], [0, 0, 255, 255]].concat(),
        at: [40.0, 80.0],
        across: [20.0, 0.0],
        down: [0.0, 10.0],
    };
    let img = draw(gpu, vec![ramp], vec![], 1.0);
    let [r, g, b] = pixel(&img, 50, 85);
    assert!(
        r > 60 && b > 60 && g < 10,
        "blended in the middle: {:?}",
        [r, g, b]
    );
    assert_eq!(pixel(&img, 41, 85), [255, 0, 0], "red at its left");
    assert_eq!(pixel(&img, 58, 85), [0, 0, 255], "blue at its right");

    // Slanted: its top edge going down-right, its left edge down-left.
    let slanted = OverlayItem::Picture {
        width: 2,
        height: 1,
        pixels: [255, 0, 0, 255].repeat(2),
        at: [20.0, 20.0],
        across: [20.0, 20.0],
        down: [-10.0, 10.0],
    };
    let img = draw(gpu, vec![slanted], vec![], 1.0);
    assert_eq!(pixel(&img, 25, 30), [255, 0, 0], "inside the parallelogram");
    assert_eq!(pixel(&img, 30, 22), bg, "above its top edge");
    assert_eq!(pixel(&img, 22, 20), bg, "beside its corner");

    // Twice the pixels per logical pixel: places and widths doubled.
    let img = draw(
        gpu,
        vec![stroke(vec![[5.0, 20.25], [45.0, 20.25]], 1.0, false, false)],
        vec![],
        2.0,
    );
    assert_eq!(pixel(&img, 50, 40), blue);
    assert_eq!(pixel(&img, 50, 37), bg);
}

#[test]
fn the_gpu_draws_the_grid_under_the_drawing_as_the_cpu() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        grid_draws(&mut gpu);
    }
}

fn grid_draws(gpu: &mut GpuRenderer) {
    let (scene, camera, items) = crate::grid::tests::under_a_line(crate::View::Top);
    let cpu = crate::raster::render_over(&scene, &camera, DARK, &items, 1.0);
    let under = Overlay {
        items,
        labels: vec![],
        ratio: 1.0,
    };
    let img = gpu
        .render_over(&scene, &camera, DARK, &under, &Overlay::default())
        .expect("the grid under the drawing");
    assert_eq!(pixel(&img, 60, 25), [10, 20, 30], "a minor column");
    assert_eq!(pixel(&img, 50, 25), [40, 50, 60], "the major column");
    assert_eq!(pixel(&img, 61, 25), DARK.background, "one pixel wide");
    assert_eq!(pixel(&img, 60, 50), WHITE, "the drawing over the grid");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "the grid") > 0);
    // The next frame without it: the underlay is not kept.
    let (cpu, img) = both(gpu, &scene, &camera, DARK);
    assert_eq!(pixel(&img, 60, 25), DARK.background, "no grid");
    assert_same(&cpu, &img, DARK, &[WHITE], "no grid");
    // Seen from the SW isometric: slanted lines, antialiased on both.
    // In bright colors, which the comparison sees: the grid's faint ones
    // are below its ghosts.
    let (scene, camera, mut items) = crate::grid::tests::under_a_line(crate::View::SwIso);
    assert!(
        items
            .iter()
            .any(|i| matches!(i, OverlayItem::Stroke { crisp: false, .. }))
    );
    for item in &mut items {
        if let OverlayItem::Stroke { rgba, .. } = item {
            *rgba = [230, 120, 40, 255];
        }
    }
    let cpu = crate::raster::render_over(&scene, &camera, DARK, &items, 1.0);
    let under = Overlay {
        items,
        labels: vec![],
        ratio: 1.0,
    };
    let img = gpu
        .render_over(&scene, &camera, DARK, &under, &Overlay::default())
        .expect("the slanted grid");
    assert!(assert_same(&cpu, &img, DARK, &[WHITE], "the slanted grid") > 400);
}

#[test]
fn every_card_of_a_backend_is_listed_and_one_checked_by_its_index() {
    let _gpu = one_at_a_time();
    // Listing creates no device: safe in this process for every backend. A
    // card is checked only on the software backend: a driver may crash on
    // a real one, which the application does in a child process (Vulkan
    // on the UHD 630 under Windows).
    let mut listed = Vec::new();
    for backend in [
        GpuBackend::Dx12,
        GpuBackend::Metal,
        GpuBackend::Vulkan,
        GpuBackend::OpenGl,
        GpuBackend::Software,
    ] {
        let Ok(cards) = crate::list_gpu_adapters(backend) else {
            continue;
        };
        for card in &cards {
            assert!(
                !card.name.is_empty(),
                "{}: a card without a name",
                backend.name()
            );
            assert!(
                ["DiscreteGpu", "IntegratedGpu", "VirtualGpu", "Cpu", "Other"]
                    .contains(&card.device_type.as_str()),
                "{}: {card:?}",
                backend.name()
            );
        }
        if !cards.is_empty() {
            let past = crate::probe_gpu_adapter(backend, cards.len()).unwrap_err();
            assert!(past.contains("has no adapter"), "{past}");
            listed.push((backend.name(), cards));
        }
    }
    if let Some((_, cards)) = listed.iter().find(|(name, _)| *name == "software") {
        let checked = crate::probe_gpu_adapter(GpuBackend::Software, 0)
            .unwrap_or_else(|e| panic!("the software card, listed, fails its check: {e}"));
        assert_eq!(checked.adapter, cards[0].name);
    }
    let required = std::env::var("ARQ_GPU_TESTS").is_ok_and(|v| v == "require");
    assert!(
        !required || !listed.is_empty(),
        "ARQ_GPU_TESTS=require but no card listed"
    );
    eprintln!("cards listed: {listed:?}");
}

#[test]
fn the_gpu_draws_lineweights_as_the_cpu() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        draws_lineweights_as_the_cpu(&mut gpu);
    }
}

/// Lineweights shown (ADR 0047 D4): lines 2 and 8 pixels wide, a circle 4
/// wide, a wide dashed line, and a thin red line over them, at two zooms;
/// then, not shown, the same drawing one pixel wide.
fn draws_lineweights_as_the_cpu(gpu: &mut GpuRenderer) {
    let shown = Style {
        lineweights: Some(crate::LineweightDisplay::default()),
        transparency: true,
        ..DARK
    };
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![8.0, -6.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let weighted = |cad: &mut CadDocument, name: &str, weight: &str| {
        let (layer, _) = cad.create_layer(name).unwrap();
        cad.set_layer_lineweight(layer, weight).unwrap();
        layer
    };
    let half = weighted(&mut cad, "half", "0.50 mm");
    let thick = weighted(&mut cad, "thick", "2.11 mm");
    let one = weighted(&mut cad, "one", "1.00 mm");
    let (a, _) = cad.add_line(p(-40.0, 30.5), p(40.0, 20.5)).unwrap();
    let (b, _) = cad.add_line(p(-40.0, -30.5), p(40.0, -10.5)).unwrap();
    let (c, _) = cad.add_circle(p(0.0, 0.0), 15.0).unwrap();
    let (d, _) = cad.add_line(p(-40.0, 40.5), p(40.0, 40.5)).unwrap();
    cad.set_entity_layer(&[a], half).unwrap();
    cad.set_entity_layer(&[b], thick).unwrap();
    cad.set_entity_layer(&[c, d], one).unwrap();
    cad.set_entity_linetype(&[d], "DASHED").unwrap();
    let (red, _) = cad.add_line(p(0.5, -45.0), p(0.5, 45.0)).unwrap();
    cad.set_entity_color(&[red], Color::Index(1)).unwrap();
    let scene = Scene::build(cad.document());
    let mut camera = Camera::new(100, 100);
    let white = [255, 255, 255];
    let (cpu, img) = both(gpu, &scene, &camera, shown);
    let lit = assert_same(&cpu, &img, shown, &[white, [255, 0, 0]], "lineweights");
    // Every wide stroke drawn wide, not as a hairline: far more lit.
    let (thin_cpu, thin_gpu) = both(gpu, &scene, &camera, DARK);
    let thin = assert_same(&thin_cpu, &thin_gpu, DARK, &[white], "not shown");
    assert!(lit > 2 * thin, "{lit} pixels shown, {thin} not");
    // The thin red line on top of the wide one, on both.
    assert_eq!(pixel(&img, 50, 72), [255, 0, 0]);
    // Closer, the same widths in pixels: drawn again from what is kept.
    camera.zoom_at(50.0, 50.0, 3.0);
    let (cpu, img) = both(gpu, &scene, &camera, shown);
    assert_same(&cpu, &img, shown, &[white], "lineweights, closer");
}

/// A scene, the style it is seen in, and pixels to look at.
type Case = (&'static str, Scene, Style, Vec<(u32, u32)>);
/// A pixel and the color it must have.
type Probe = (u32, u32, [f64; 3]);

#[test]
fn the_gpu_blends_as_the_cpu_does() {
    use crate::raster::transparency_tests as t;
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        let white = [255, 255, 255];
        let half = t::blended(t::DARK.background, white, 0.5, 1);
        let twice = t::blended(t::DARK.background, white, 0.5, 2);
        // Each scene, the style it is seen in, and pixels with the color
        // they must have: an entity blended once at its joints and
        // crossings, its fills and strokes together; two entities twice.
        let cases: [(&str, Scene, Style, Vec<Probe>); 5] = [
            (
                "a polyline crossing itself",
                t::crossing_polyline(),
                t::DARK,
                vec![(35, 50, half), (50, 50, half), (79, 40, half)],
            ),
            (
                "two lines crossing",
                t::crossing_lines(),
                t::DARK,
                vec![(35, 50, half), (50, 50, twice)],
            ),
            (
                "a wide corner",
                t::wide_corner(),
                t::WIDE,
                vec![
                    (30, 50, half),
                    (50, 50, half),
                    (52, 52, half),
                    (50, 70, half),
                ],
            ),
            (
                "a band and its centerline",
                t::translucent_band(),
                t::DARK,
                vec![(50, 60, half), (20, 60, half), (50, 50, [33.0, 40.0, 48.0])],
            ),
            (
                "a block's contents",
                t::block_contents(),
                t::DARK,
                vec![(50, 50, half), (50, 60, [255.0, 0.0, 0.0])],
            ),
        ];
        for (case, scene, style, probes) in cases {
            let (cpu, img) = both(&mut gpu, &scene, &t::camera(), style);
            assert_same(&cpu, &img, style, &[], case);
            for (x, y, want) in probes {
                let got = t::pixel(&img, x, y);
                // The GPU rounds its blend otherwise than the CPU.
                assert!(
                    t::near(got, want, 2.0),
                    "{case}, {} samples: ({x}, {y}) is {got:?} on the GPU, not {want:?} \
                     (the CPU's {:?})",
                    gpu.samples(),
                    t::pixel(&cpu, x, y)
                );
            }
        }
        // The overlay, drawn in a pass of its own while translucent colors
        // keep their keys, opaque over the blended drawing.
        const BLUE: [u8; 4] = [30, 144, 255, 255];
        let overlay = Overlay {
            items: vec![OverlayItem::Stroke {
                points: vec![[10.3, 30.8], [90.6, 30.2]],
                rgba: BLUE,
                width: 1.0,
                dashed: false,
                closed: false,
                crisp: true,
            }],
            labels: vec![],
            ratio: 1.0,
        };
        let img = gpu
            .render(&t::crossing_lines(), &t::camera(), t::DARK, &overlay)
            .expect("the overlay over a translucent drawing");
        assert_eq!(t::pixel(&img, 50, 30), [30, 144, 255], "the overlay");
        assert!(
            t::near(t::pixel(&img, 50, 50), twice, 2.0),
            "the drawing under it"
        );
        // Shown off: the GPU draws it opaque, as the CPU.
        let off = Style {
            transparency: false,
            ..t::DARK
        };
        let (cpu, img) = both(&mut gpu, &t::crossing_lines(), &t::camera(), off);
        assert_eq!(t::pixel(&img, 50, 50), white);
        assert_same(&cpu, &img, off, &[white], "transparency off");
    }
}

#[test]
fn the_gpu_draws_hatches_as_the_cpu_does() {
    use crate::raster::hatch_tests as h;
    use crate::raster::transparency_tests as t;
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        // Each scene, the style it is seen in, and where both must have
        // the same color.
        let cases: [Case; 10] = [
            (
                "gradients",
                h::gradients(),
                t::DARK,
                vec![(11, 20), (50, 25), (88, 38), (50, 70), (20, 60), (2, 50)],
            ),
            (
                "translucent gradients",
                h::glass_gradients(),
                t::DARK,
                vec![(15, 50), (45, 20), (70, 50), (24, 50), (34, 50)],
            ),
            (
                "a color behind a pattern",
                h::a_color_behind_a_pattern(),
                t::DARK,
                vec![(30, 49), (30, 45), (15, 45)],
            ),
            (
                "a solid under lines",
                h::solid_under_lines(),
                t::DARK,
                vec![(25, 25), (75, 75), (45, 45), (60, 25), (25, 50)],
            ),
            (
                "a pattern under a line",
                h::lines_under_a_line(),
                t::DARK,
                vec![(30, 49), (60, 49), (30, 45), (30, 89)],
            ),
            (
                "a pattern too fine",
                h::too_fine(),
                t::DARK,
                vec![(25, 25), (50, 70), (60, 40), (15, 25)],
            ),
            (
                "translucent hatches",
                h::glass(),
                t::DARK,
                vec![(20, 20), (55, 49), (60, 49), (60, 45), (65, 45), (20, 70)],
            ),
            (
                "wide dashes",
                h::wide_dashes(),
                t::WIDE,
                vec![(60, 49), (60, 51), (80, 49), (60, 40)],
            ),
            ("a sliver", h::sliver(), t::DARK, vec![(50, 47)]),
            (
                "a sliver of a gradient",
                h::shaded_sliver(),
                t::DARK,
                vec![(50, 47)],
            ),
        ];
        for (case, scene, style, probes) in cases {
            let (cpu, img) = both(&mut gpu, &scene, &t::camera(), style);
            assert!(assert_same(&cpu, &img, style, &[], case) > 50);
            for (x, y) in probes {
                let (want, got) = (t::pixel(&cpu, x, y), t::pixel(&img, x, y));
                assert!(
                    t::near(got, want.map(f64::from), 2.0),
                    "{case}, {} samples: ({x}, {y}) is {got:?} on the GPU, {want:?} on the CPU",
                    gpu.samples(),
                );
            }
        }
    }
}

#[test]
fn a_gradients_outline_has_its_colors_on_the_gpu() {
    use crate::raster::hatch_tests as h;
    use crate::raster::transparency_tests as t;
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        // All that shows of it is its outline: from red to blue.
        let (_, img) = both(&mut gpu, &h::shaded_sliver(), &t::camera(), t::DARK);
        let seen = |x: u32| {
            let column = (48..53).map(|y| t::pixel(&img, x, y));
            let [r, _, b] = column.max_by_key(|p| p[0].max(p[2])).unwrap();
            i32::from(r) - i32::from(b)
        };
        let ends = (seen(24), seen(50), seen(75));
        assert!(
            ends.0 > 100 && ends.1.abs() < 20 && ends.2 < -100,
            "{ends:?}"
        );
    }
}

#[test]
fn patterns_are_made_again_when_the_view_leaves_them() {
    use crate::raster::hatch_tests as h;
    use crate::raster::transparency_tests as t;
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    let scene = h::too_fine();
    let mut camera = t::camera();
    let mut check = |camera: &Camera, case: &str| {
        let (cpu, img) = both(&mut gpu, &scene, camera, t::DARK);
        assert_same(&cpu, &img, t::DARK, &[], case);
        // Whether it is one tone, on both the same.
        let even = |img: &Image| {
            let color = t::pixel(img, 25, 25);
            (40..60).all(|y| (22..58).all(|x| t::pixel(img, x, y) == color))
        };
        assert_eq!(even(&cpu), even(&img), "{case}");
        (gpu.builds(), even(&img))
    };
    let (built, even) = check(&camera, "a tone");
    assert!(even);
    // Closer, within the drawing's band but past the patterns' level: the
    // lines themselves; and back.
    camera.zoom_at(50.0, 50.0, 1.9);
    assert_eq!(check(&camera, "its lines"), (built, false));
    camera.zoom_at(50.0, 50.0, 1.0 / 1.9);
    assert_eq!(check(&camera, "a tone again"), (built, true));
    // Another scene without patterns, and this one again.
    let (cpu, img) = both(&mut gpu, &h::sliver(), &camera, t::DARK);
    assert_same(&cpu, &img, t::DARK, &[], "no patterns");
    let (cpu, img) = both(&mut gpu, &scene, &camera, t::DARK);
    let want = t::pixel(&cpu, 25, 25).map(f64::from);
    assert!(t::near(t::pixel(&img, 25, 25), want, 2.0), "after another");
}

/// Where both images are fully inside a face (every neighbor drawn alike
/// by the CPU), the GPU's color is the CPU's within `tolerance` in each
/// channel: the same light, the same formula (ADR 0057 D5).
fn assert_same_shades(cpu: &Image, gpu: &Image, tolerance: u8, case: &str) -> usize {
    let (w, h) = (cpu.width, cpu.height);
    let mut compared = 0;
    for y in 1..h - 1 {
        for x in 1..w - 1 {
            let c = pixel(cpu, x, y);
            let flat = (-1..=1).all(|dy: i32| {
                (-1..=1).all(|dx: i32| {
                    let n = pixel(cpu, (x as i32 + dx) as u32, (y as i32 + dy) as u32);
                    (0..3).all(|k| n[k].abs_diff(c[k]) <= 1)
                })
            });
            if !flat {
                continue;
            }
            let g = pixel(gpu, x, y);
            assert!(
                (0..3).all(|k| g[k].abs_diff(c[k]) <= tolerance),
                "{case}: at ({x}, {y}) the GPU shades {g:?}, the CPU {c:?}"
            );
            compared += 1;
        }
    }
    compared
}

#[test]
fn the_gpu_shades_what_the_cpu_shades() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        if !shades(&gpu) {
            return;
        }
        shades_what_the_cpu_shades(&mut gpu);
    }
}

#[test]
fn the_gpu_draws_the_edges_the_cpu_draws() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        if !shades(&gpu) {
            return;
        }
        edges_as_the_cpu_draws_them(&mut gpu);
    }
}

/// Shaded with Edges (ADR 0057 D6): the faced objects' edges and
/// isolines over their faces, hidden behind them, on the GPU as on the
/// CPU.
fn edges_as_the_cpu_draws_them(gpu: &mut GpuRenderer) {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    cad.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    let turned = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [View::Top, View::SwIso, View::Front, turned] {
        let scene =
            Scene::build_in_style(cad.document(), view, crate::VisualStyle::ShadedWithEdges);
        let plain = Scene::build_styled(cad.document(), view, true);
        let mut camera = Camera::new(120, 100);
        camera.fit(scene.bounds().unwrap());
        for style in [DARK, LIGHT] {
            let case = format!("edges {} on {:?}", view.name(), style.background);
            let (cpu, img) = both(gpu, &scene, &camera, style);
            let lit = assert_same(&cpu, &img, style, &[], &case);
            assert!(lit > 600, "{case}: {lit} pixels drawn");
            let compared = assert_same_shades(&cpu, &img, 3, &case);
            assert!(compared > 200, "{case}: {compared} pixels compared");
            let (_, without) = both(gpu, &plain, &camera, style);
            let changed = img
                .pixels
                .as_chunks::<4>()
                .0
                .iter()
                .zip(without.pixels.as_chunks::<4>().0)
                .filter(|(a, b)| a != b)
                .count();
            assert!(
                changed > 50,
                "{case}: the GPU drew {changed} pixels of edges"
            );
        }
    } // Isolines on a side seen aslant stay whole: the faces' slope bias on
    // the GPU as on the CPU.
    let cylinder = crate::shade_cpu::tests::cylinder();
    let scene = Scene::build_in_style(
        cylinder.document(),
        View::SwIso,
        crate::VisualStyle::ShadedWithEdges,
    );
    let plain = Scene::build_styled(cylinder.document(), View::SwIso, true);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let (_, img) = both(gpu, &scene, &camera, DARK);
    let (_, without) = both(gpu, &plain, &camera, DARK);
    let missing = crate::shade_cpu::tests::rows_missing_isolines(&img, &without, 2);
    assert!(
        missing.is_empty(),
        "the GPU broke an isoline in rows {missing:?}"
    );
}

#[test]
fn faces_are_pushed_back_by_their_slope_as_on_the_cpu_and_no_further() {
    // The CPU's raster pushes every face so; lines are not pushed.
    for kind in [Shaded::Faces, Shaded::Translucent] {
        let bias = super::shaded_bias(kind);
        assert_eq!(bias.constant, 0, "{kind:?}");
        assert_eq!(bias.slope_scale, crate::shade::FACE_SLOPE_BIAS, "{kind:?}");
        assert_eq!(bias.clamp, crate::shade::MAX_SLOPE_BIAS, "{kind:?}");
    }
    for kind in [Shaded::Wide, Shaded::Lines] {
        assert_eq!(super::shaded_bias(kind), wgpu::DepthBiasState::default());
    }
    // Short of the far end, from the scene's farthest depth.
    let far = crate::shade::DEPTH_SPAN as f32 + crate::shade::MAX_SLOPE_BIAS;
    assert!(far < 1.0, "{far}");
}

#[test]
fn the_gpu_draws_xray_as_the_cpu_does() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        if !shades(&gpu) {
            return;
        }
        xray_as_the_cpu_draws_it(&mut gpu);
    }
}

/// X-Ray (ADR 0057, delivery 4): faces lit and half see-through, the
/// edges over them, those behind a face veiled by it, on the GPU as on the
/// CPU.
fn xray_as_the_cpu_draws_it(gpu: &mut GpuRenderer) {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    cad.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    // A line on the box's bottom: behind its top from above, in front of
    // it all from below.
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let turned = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [View::Top, View::SwIso, View::Front, turned] {
        let scene = Scene::build_in_style(cad.document(), view, crate::VisualStyle::XRay);
        let mut camera = Camera::new(120, 100);
        camera.fit(scene.bounds().unwrap());
        for style in [DARK, LIGHT] {
            let case = format!("x-ray {} on {:?}", view.name(), style.background);
            let (cpu, img) = both(gpu, &scene, &camera, style);
            let lit = assert_same(&cpu, &img, style, &[], &case);
            assert!(lit > 100, "{case}: {lit} pixels drawn");
            assert_same_shades(&cpu, &img, 3, &case);
        }
    }
    let row = |img: &Image| {
        (0..img.height)
            .max_by_key(|&y| pixel(img, 15, y)[0])
            .unwrap()
    };
    let camera = Camera::new(100, 100);
    let scene = Scene::build_in_style(cad.document(), View::Top, crate::VisualStyle::XRay);
    let (_, img) = both(gpu, &scene, &camera, DARK);
    let y = row(&img);
    let (beside, under) = (pixel(&img, 15, y)[0], pixel(&img, 50, y)[0]);
    assert!(
        under < beside && under > pixel(&img, 50, y + 4)[0] + 30,
        "veiled, seen"
    );
    let scene = Scene::build_in_style(cad.document(), View::Bottom, crate::VisualStyle::XRay);
    let (_, img) = both(gpu, &scene, &camera, DARK);
    let y = row(&img);
    assert_eq!(
        pixel(&img, 50, y),
        pixel(&img, 15, y),
        "in front, not veiled"
    );
    // A cylinder's front isolines, on faces seen aslant, not veiled by
    // them: each row's brightest pixel near white.
    let cylinder = crate::shade_cpu::tests::cylinder();
    let scene = Scene::build_in_style(cylinder.document(), View::SwIso, crate::VisualStyle::XRay);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let (_, img) = both(gpu, &scene, &camera, DARK);
    for y in 90..150 {
        let most = (0..img.width).map(|x| pixel(&img, x, y)[0]).max().unwrap();
        assert!(most > 200, "the GPU veiled an isoline in row {y}: {most}");
    }
    // A sphere alone: its faces at the outline, all but edge-on, pushed
    // back the most, drawn as the CPU draws them.
    let mut ball = CadDocument::new();
    ball.add_sphere(point(0.0, 0.0, 0.0), 30.0).unwrap();
    for view in [View::Front, View::SwIso] {
        let scene = Scene::build_in_style(ball.document(), view, crate::VisualStyle::XRay);
        let mut camera = Camera::new(200, 200);
        camera.fit(scene.bounds().unwrap());
        for style in [DARK, LIGHT] {
            let case = format!("x-ray sphere {} on {:?}", view.name(), style.background);
            let (cpu, img) = both(gpu, &scene, &camera, style);
            assert_same(&cpu, &img, style, &[], &case);
            assert_same_shades(&cpu, &img, 3, &case);
        }
    }
}

#[test]
fn the_gpu_draws_hidden_as_the_cpu_does() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        if !shades(&gpu) {
            return;
        }
        hidden_as_the_cpu_draws_it(&mut gpu);
    }
}

/// Hidden (ADR 0057 D6): faces in the background's color, hiding what lies
/// behind them, the edges and the silhouettes over them, on the GPU as on
/// the CPU.
fn hidden_as_the_cpu_draws_it(gpu: &mut GpuRenderer) {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    cad.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    // A line under the box: hidden where the box covers it.
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let turned = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [View::Top, View::SwIso, View::Front, turned] {
        let scene = Scene::build_in_style(cad.document(), view, crate::VisualStyle::Hidden);
        let mut camera = Camera::new(120, 100);
        camera.fit(scene.bounds().unwrap());
        for style in [DARK, LIGHT] {
            let case = format!("hidden {} on {:?}", view.name(), style.background);
            let (cpu, img) = both(gpu, &scene, &camera, style);
            let lit = assert_same(&cpu, &img, style, &[], &case);
            assert!(lit > 100, "{case}: {lit} pixels drawn");
            assert_same_shades(&cpu, &img, 3, &case);
        }
    }
    // From the top the box's top hides the line, in the background's color.
    let scene = Scene::build_in_style(cad.document(), View::Top, crate::VisualStyle::Hidden);
    let (_, img) = both(gpu, &scene, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 45, 55), DARK.background, "the top, unlit");
    assert_eq!(pixel(&img, 50, 49), DARK.background, "the line under it");
    // Its lines whole, the silhouettes with them.
    let cylinder = crate::shade_cpu::tests::cylinder();
    let scene = Scene::build_in_style(cylinder.document(), View::SwIso, crate::VisualStyle::Hidden);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let (_, img) = both(gpu, &scene, &camera, DARK);
    let missing = crate::shade_cpu::tests::rows_missing_lines(&img, DARK.background, 4);
    assert!(
        missing.is_empty(),
        "the GPU broke a line in rows {missing:?}"
    );
    // A sphere's silhouette just out of its outline, where its own faces,
    // edge-on, cannot hide it.
    let (r, at) = (30.0, point(0.0, 0.0, 0.0));
    let mut ball = CadDocument::new();
    ball.add_sphere(at, r).unwrap();
    let scene = Scene::build_in_style(ball.document(), View::Front, crate::VisualStyle::Hidden);
    let mut camera = Camera::new(200, 200);
    camera.fit(scene.bounds().unwrap());
    let (_, img) = both(gpu, &scene, &camera, DARK);
    let outline = View::Front.project(at);
    let lit = crate::shade_cpu::tests::outline_lit(&img, &camera, outline, r, DARK.background);
    assert!(lit > 0.9, "the GPU lit {:.0} % of the outline", lit * 100.0);
}

fn shades_what_the_cpu_shades(gpu: &mut GpuRenderer) {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    cad.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    // A line under the box: hidden where the box covers it from above.
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let turned = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [View::Top, View::SwIso, View::Front, turned] {
        let scene = Scene::build_styled(cad.document(), view, true);
        let mut camera = Camera::new(120, 100);
        camera.fit(scene.bounds().unwrap());
        for style in [DARK, LIGHT] {
            let case = format!("{} on {:?}", view.name(), style.background);
            let (cpu, img) = both(gpu, &scene, &camera, style);
            let lit = assert_same(&cpu, &img, style, &[], &case);
            assert!(lit > 600, "{case}: {lit} pixels drawn");
            let compared = assert_same_shades(&cpu, &img, 3, &case);
            assert!(compared > 300, "{case}: {compared} pixels compared");
        }
    }
    // Lineweights shown: a thick line across the box, hidden under it but
    // wide beside it, on the GPU as on the CPU.
    let shown = Style {
        lineweights: Some(crate::LineweightDisplay::default()),
        ..DARK
    };
    let mut thick = CadDocument::new();
    thick
        .add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    let (layer, _) = thick.create_layer("thick").unwrap();
    thick.set_layer_lineweight(layer, "2.11 mm").unwrap();
    let (line, _) = thick.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    thick.set_entity_layer(&[line], layer).unwrap();
    let scene = Scene::build_styled(thick.document(), View::Top, true);
    let (cpu, img) = both(gpu, &scene, &Camera::new(100, 100), shown);
    assert_same(&cpu, &img, shown, &[WHITE], "a wide line shaded");
    assert_eq!(pixel(&img, 50, 47), [222, 222, 222], "under the top");
    assert_eq!(pixel(&img, 15, 47), WHITE, "wide beside the box");
    // The line, hidden under the box's top, beside it shown, on the GPU.
    let scene = Scene::build_styled(cad.document(), View::Top, true);
    let (_, img) = both(gpu, &scene, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 50, 49), [222, 222, 222], "under the top");
    assert_eq!(pixel(&img, 15, 49), WHITE, "beside the box");
    // A glass box before an opaque sphere: its faces indexed after the
    // sphere's, though its vertices come first, and blended over it.
    let mut glass = CadDocument::new();
    let (layer, _) = glass.create_layer("glass").unwrap();
    glass.set_layer_transparency(layer, 50).unwrap();
    let (front, _) = glass
        .add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    glass.set_entity_layer(&[front], layer).unwrap();
    glass.add_sphere(point(0.0, 0.0, 5.0), 6.0).unwrap();
    glass.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    for view in [View::Top, View::SwIso] {
        let scene = Scene::build_styled(glass.document(), view, true);
        let mut camera = Camera::new(120, 100);
        camera.fit(scene.bounds().unwrap());
        let case = format!("glass, {}", view.name());
        let (cpu, img) = both(gpu, &scene, &camera, DARK);
        let lit = assert_same(&cpu, &img, DARK, &[], &case);
        assert!(lit > 600, "{case}: {lit} pixels drawn");
        let compared = assert_same_shades(&cpu, &img, 3, &case);
        assert!(compared > 300, "{case}: {compared} pixels compared");
    }
}

#[test]
fn the_gpu_shows_the_cpus_image_as_it_is() {
    let _gpu = one_at_a_time();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        shows_the_cpus_image(&mut gpu);
    }
}

/// ADR 0064 D1: the CPU's shaded picture, every pixel as the CPU painted
/// it, the overlay over it, drawn again without a new upload.
fn shows_the_cpus_image(gpu: &mut GpuRenderer) {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_box(point(-10.0, -10.0, 0.0), point(10.0, 10.0, 10.0))
        .unwrap();
    cad.add_sphere(point(25.0, 25.0, 5.0), 8.0).unwrap();
    let scene = Scene::build_styled(cad.document(), View::SwIso, true);
    let mut camera = Camera::new(120, 100);
    camera.fit(scene.bounds().unwrap());
    let cpu = render(&scene, &camera, DARK);
    let none = Overlay::default();
    assert!(!gpu.holds_image((120, 100)), "nothing on the card yet");
    assert!(
        gpu.render_image(None, &camera, &none).is_err(),
        "nothing to draw again"
    );
    let shown = gpu.render_image(Some(&cpu), &camera, &none).unwrap();
    assert_eq!(shown, cpu, "the CPU's pixels, unchanged");
    assert!(gpu.holds_image((120, 100)));
    assert_eq!(gpu.image_uploads(), 1);
    // The overlay over it; the picture drawn again, not uploaded.
    let green = Overlay {
        items: vec![OverlayItem::Fill {
            min: [10.0, 10.0],
            max: [30.0, 20.0],
            rgba: [0, 255, 0, 255],
        }],
        labels: Vec::new(),
        ratio: 1.0,
    };
    let over = gpu.render_image(None, &camera, &green).unwrap();
    assert_eq!(gpu.image_uploads(), 1, "drawn again from the card");
    assert_eq!(pixel(&over, 20, 15), [0, 255, 0], "the overlay over it");
    for (x, y) in [(5, 5), (60, 50), (100, 80), (40, 25)] {
        assert_eq!(pixel(&over, x, y), pixel(&cpu, x, y), "({x}, {y})");
    }
    // A picture of another size is refused, and the one there stays.
    let small = render(&scene, &Camera::new(60, 50), DARK);
    assert!(gpu.render_image(Some(&small), &camera, &none).is_err());
    assert!(gpu.holds_image((120, 100)));
    // A view of another size takes its own picture.
    let mut wide = Camera::new(160, 90);
    wide.fit(scene.bounds().unwrap());
    let cpu_wide = render(&scene, &wide, DARK);
    assert!(gpu.render_image(None, &wide, &none).is_err());
    assert_eq!(
        gpu.render_image(Some(&cpu_wide), &wide, &none).unwrap(),
        cpu_wide
    );
    assert_eq!(gpu.image_uploads(), 2);
}

#[test]
fn the_bench_times_the_card_and_the_cpu_on_the_same_scene() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    // A small shaded scene: the bench's own, 400 solids, is timed on the
    // reference machine, too slow to triangulate in a debug test.
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_sphere(point(0.0, 0.0, 10.0), 10.0).unwrap();
    cad.add_torus(point(30.0, 0.0, 5.0), 9.0, 3.0).unwrap();
    let scene = Scene::build_styled(cad.document(), View::SwIso, true);
    let mut camera = Camera::new(160, 100);
    camera.fit(scene.bounds().unwrap());
    let built = gpu.builds();
    let bench = crate::time_shading(&mut gpu, &scene, &camera).unwrap();
    if shades(&gpu) {
        // Every frame changed what the card holds, as an orbit's steps do.
        let frames = crate::gpu_bench::WARM + crate::gpu_bench::TIMED;
        assert_eq!(
            gpu.builds() - built,
            frames as u64,
            "built again each frame"
        );
        for ms in [bench.gpu_ms, bench.cpu_ms] {
            assert!(ms.is_finite() && ms > 0.0, "{bench:?}");
        }
    } else {
        assert_eq!(gpu.builds(), built, "the card drew nothing");
        assert!(
            bench.gpu_ms.is_infinite() && bench.cpu_ms > 0.0,
            "{bench:?}"
        );
    }
    assert_eq!(bench.cpu_faster(), bench.cpu_ms < bench.gpu_ms);
    assert_eq!(
        crate::BENCH_SIZE,
        (1280, 800),
        "the reference machine's view"
    );
}

#[test]
fn a_card_that_cannot_clamp_a_depth_bias_leaves_the_shaded_styles_to_the_cpu() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    // The GT 730 on OpenGL 4.3: its shaded pipelines failed, and the
    // window fell back to the CPU for the session (#479).
    assert!(gpu.shades_on_cpu(true), "asked");
    gpu.without_shading();
    assert!(!gpu.shades());
    assert!(gpu.shades_on_cpu(false), "the CPU paints them, unasked");
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let mut cad = CadDocument::new();
    cad.add_sphere(point(0.0, 0.0, 10.0), 10.0).unwrap();
    let shaded = Scene::build_styled(cad.document(), View::SwIso, true);
    let mut camera = Camera::new(160, 100);
    camera.fit(shaded.bounds().unwrap());
    let none = Overlay::default();
    let error = gpu
        .render(&shaded, &camera, Style::default(), &none)
        .unwrap_err();
    assert_eq!(error, NO_SHADING);
    // No pipeline was made, so the device holds no error: the card still
    // draws the wireframe and shows the CPU's picture.
    let wire = Scene::build_styled(cad.document(), View::SwIso, false);
    gpu.render(&wire, &camera, Style::default(), &none).unwrap();
    let picture = render(&shaded, &camera, Style::default());
    let shown = gpu.render_image(Some(&picture), &camera, &none).unwrap();
    assert_eq!(shown, picture, "the CPU's picture, as painted");
    let built = gpu.builds();
    let bench = crate::time_shading(&mut gpu, &shaded, &camera).unwrap();
    assert_eq!(gpu.builds(), built, "the card drew nothing");
    assert!(
        bench.gpu_ms.is_infinite() && bench.cpu_ms.is_finite(),
        "{bench:?}"
    );
    assert!(bench.cpu_faster());
}
