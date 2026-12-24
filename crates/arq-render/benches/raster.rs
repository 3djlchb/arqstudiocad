//! Rasterizing a 100,000-entity drawing at 1920 x 1080 (ADR 0013, D5.3).
//!
//! `cargo bench -p arq-render`. A measurement target for the floor machine
//! (ADR 0013, D5.8), not a promise. The GPU renderer is measured too where
//! this machine has a hardware adapter (`ARQ_GPU_BACKEND` picks one).

use std::hint::black_box;

use arq_core::{Document, PlanGeometry};
use arq_geometry::{Arc, Circle, Geometry2, Line, Point2};
use arq_render::{Camera, GpuBackend, GpuRenderer, Overlay, Scene, Style, render};
use criterion::{Criterion, criterion_group, criterion_main};

const SIDE: usize = 317; // 317² ≈ 100,000 cells, one entity each
const STEP: f64 = 10.0;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).expect("finite")
}

fn drawing() -> Document {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    for i in 0..SIDE * SIDE {
        let (x, y) = ((i % SIDE) as f64 * STEP, (i / SIDE) as f64 * STEP);
        let g: Geometry2 = match i % 3 {
            0 => Line::new(p(x, y), p(x + 6.0, y + 3.0))
                .expect("line")
                .into(),
            1 => Circle::new(p(x + 3.0, y + 3.0), 2.5)
                .expect("circle")
                .into(),
            _ => Arc::new(p(x + 3.0, y + 3.0), 2.5, 0.3, 2.8)
                .expect("arc")
                .into(),
        };
        doc.add_entity(PlanGeometry::new(g), layer).expect("add");
    }
    doc
}

/// 900 rooms of 10 by 10 side by side: a brick pattern in each, its lines
/// closer than a pixel when all are in view (ADR 0070 D3), and every third
/// a solid; or in each a gradient, of three figures.
fn hatched(shaded: bool) -> Document {
    let mut dxf = String::from("0\nSECTION\n2\nENTITIES\n");
    let mut add = |codes: &[&str]| {
        for code in codes {
            dxf.push_str(code);
            dxf.push('\n');
        }
    };
    for i in 0..900 {
        let (x, y) = (f64::from(i % 30) * 10.0, f64::from(i / 30) * 10.0);
        let solid = shaded || i % 3 == 0;
        add(&[
            "0", "HATCH", "8", "0", "10", "0", "20", "0", "30", "0", "210", "0", "220", "0", "230",
            "1", "2", "B",
        ]);
        add(&["70", if solid { "1" } else { "0" }, "71", "0", "91", "1"]);
        add(&["92", "2", "72", "0", "73", "1", "93", "4"]);
        for (dx, dy) in [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)] {
            add(&["10", &(x + dx).to_string(), "20", &(y + dy).to_string()]);
        }
        add(&["97", "0", "75", "0", "76", "1"]);
        if !solid {
            add(&["52", "0", "41", "1", "77", "0", "78", "3"]);
            add(&["53", "0", "43", "0", "44", "0", "45", "0", "46", "0.25"]);
            add(&["79", "0"]);
            for at in ["0", "0.25"] {
                add(&["53", "90", "43", at, "44", at, "45", "-0.5", "46", "0"]);
                add(&["79", "2", "49", "0.25", "49", "-0.25"]);
            }
        }
        add(&["98", "0"]);
        if shaded {
            let name = ["LINEAR", "SPHERICAL", "INVCURVED"][i as usize % 3];
            add(&["450", "1", "451", "0", "460", "0.5", "461", "0", "452", "0"]);
            add(&["462", "0", "453", "2", "463", "0", "63", "5", "463", "1"]);
            add(&["63", "1", "470", name]);
        }
    }
    add(&["0", "ENDSEC", "0", "EOF"]);
    Document::from_dxf_bytes(dxf.into_bytes()).expect("a drawing")
}

/// Hatches: from far, where patterns are tones, and from where they are
/// some 20,000 strokes in view; and on the GPU both the frame that only
/// moves the view and the one that makes the patterns again.
fn hatches(c: &mut Criterion) {
    let scene = Scene::build(&hatched(false));
    let mut far = Camera::new(1920, 1080);
    far.fit(scene.bounds().expect("not empty"));
    let mut near = far;
    near.zoom_at(960.0, 540.0, 6.0);
    let mut nearer = far;
    nearer.zoom_at(960.0, 540.0, 9.0);
    let style = Style::default();

    let mut group = c.benchmark_group("900 hatches at 1920x1080");
    group.sample_size(10);
    group.bench_function("render tones", |b| {
        b.iter(|| black_box(render(&scene, &far, style)))
    });
    group.bench_function("render strokes", |b| {
        b.iter(|| black_box(render(&scene, &near, style)))
    });
    if let Some(mut gpu) = gpu_renderer() {
        let mut frame = |camera: &Camera| {
            gpu.render(&scene, camera, style, &Overlay::default())
                .expect("drawn")
        };
        group.bench_function("GPU render strokes", |b| b.iter(|| black_box(frame(&near))));
        group.bench_function("GPU two frames, patterns made again", |b| {
            b.iter(|| (black_box(frame(&near)), black_box(frame(&nearer))))
        });
    }
    group.finish();

    let scene = Scene::build(&hatched(true));
    let mut group = c.benchmark_group("900 gradients at 1920x1080");
    group.sample_size(10);
    for (name, camera) in [("far", &far), ("near", &near)] {
        group.bench_function(format!("render {name}"), |b| {
            b.iter(|| black_box(render(&scene, camera, style)))
        });
    }
    if let Some(mut gpu) = gpu_renderer() {
        group.bench_function("GPU render far", |b| {
            b.iter(|| {
                let drawn = gpu.render(&scene, &far, style, &Overlay::default());
                black_box(drawn.expect("drawn"))
            })
        });
    }
    group.finish();
}

fn rasterize(c: &mut Criterion) {
    let doc = drawing();
    let scene = Scene::build(&doc);
    let mut all = Camera::new(1920, 1080);
    all.fit(scene.bounds().expect("not empty"));
    let mut detail = all;
    detail.zoom_at(960.0, 540.0, 10.0); // about 1% of the drawing
    let style = Style::default();

    let mut group = c.benchmark_group("100k entities at 1920x1080");
    group.sample_size(10);
    group.bench_function("build scene from the document", |b| {
        b.iter(|| black_box(Scene::build(&doc)))
    });
    group.bench_function("render all", |b| {
        b.iter(|| black_box(render(&scene, &all, style)))
    });
    group.bench_function("render 1% (zoomed in)", |b| {
        b.iter(|| black_box(render(&scene, &detail, style)))
    });
    if let Some(mut gpu) = gpu_renderer() {
        eprintln!("GPU renderer on {:?}", gpu.adapter());
        group.bench_function("GPU render all", |b| {
            b.iter(|| {
                black_box(
                    gpu.render(&scene, &all, style, &Overlay::default())
                        .expect("drawn"),
                )
            })
        });
        group.bench_function("GPU render 1% (zoomed in)", |b| {
            b.iter(|| {
                black_box(
                    gpu.render(&scene, &detail, style, &Overlay::default())
                        .expect("drawn"),
                )
            })
        });
    }
    group.finish();
}

/// The backend `ARQ_GPU_BACKEND` names, or the first hardware adapter.
fn gpu_renderer() -> Option<GpuRenderer> {
    if let Some(name) = std::env::var("ARQ_GPU_BACKEND")
        .ok()
        .filter(|v| !v.is_empty())
    {
        return GpuRenderer::new(GpuBackend::parse(&name).expect("ARQ_GPU_BACKEND"), false).ok();
    }
    [
        GpuBackend::Dx12,
        GpuBackend::Metal,
        GpuBackend::Vulkan,
        GpuBackend::OpenGl,
    ]
    .into_iter()
    .filter_map(|b| GpuRenderer::new(b, false).ok())
    .find(|r| r.adapter().device_type != "Cpu")
}

criterion_group!(benches, rasterize, hatches);
criterion_main!(benches);
