//! Whether the CPU shades faster than a graphics card (ADR 0064 D2): a
//! fixed shaded scene timed on both, the card's geometry already uploaded.
//!
//! The scene is heavy on purpose: the 400 curved solids ADR 0057 D8 is
//! measured with (`tools/shaded_measure.py`). A card's cost grows faster
//! with the triangles than the CPU's: on the reference machine's GT 730
//! the card drew 64 solids sooner than the CPU (12.9 against 17.7 ms) and
//! 400 later (89 against 45 ms). Chosen on the heavy scene, a light
//! drawing loses a few milliseconds where a heavy one gains tens.

use std::time::Instant;

use arq_core::CadDocument;
use arq_geometry::Point3;

use crate::camera::Camera;
use crate::gpu::GpuRenderer;
use crate::gpu_probe::GpuBackend;
use crate::overlay::Overlay;
use crate::raster::{Style, render};
use crate::scene::Scene;
use crate::view::View;

/// The scene's size in pixels: the reference machine's viewport.
pub const BENCH_SIZE: (u32, u32) = (1280, 800);
/// The scene's solids, and the distance between their centers.
const SOLIDS: u32 = 400;
const SPACING: f64 = 30.0;
/// Frames drawn before the timed ones, and timed.
pub(crate) const WARM: usize = 2;
pub(crate) const TIMED: usize = 5;

/// What [`shading_bench`] found: each renderer's median frame, ms.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ShadingBench {
    /// The card drawing the scene and handing its pixels back.
    pub gpu_ms: f64,
    /// The CPU painting the same scene.
    pub cpu_ms: f64,
}

impl ShadingBench {
    /// Whether the CPU drew the scene sooner.
    pub fn cpu_faster(&self) -> bool {
        self.cpu_ms < self.gpu_ms
    }
}

/// The fixed scene: [`SOLIDS`] curved solids in a square, sphere,
/// cylinder, cone and torus in turn, as `tools/shaded_measure.py` makes
/// them, seen from the south-west in Shaded, filling the view.
pub fn bench_scene() -> Result<(Scene, Camera), String> {
    let point = |x, y, z| Point3::new(x, y, z).map_err(|e| e.to_string());
    let mut cad = CadDocument::new();
    let side = SOLIDS.isqrt();
    for k in 0..SOLIDS {
        let (x, y) = (f64::from(k % side) * SPACING, f64::from(k / side) * SPACING);
        let added = match k % 4 {
            0 => cad.add_sphere(point(x, y, 10.0)?, 10.0),
            1 => cad.add_cylinder(point(x, y, 0.0)?, 8.0, 20.0),
            2 => cad.add_cone(point(x, y, 0.0)?, 10.0, 3.0, 20.0),
            _ => cad.add_torus(point(x, y, 5.0)?, 9.0, 3.0),
        };
        added.map_err(|e| e.to_string())?;
    }
    let scene = Scene::build_styled(cad.document(), View::SwIso, true);
    let mut camera = Camera::new(BENCH_SIZE.0, BENCH_SIZE.1);
    camera.fit(scene.bounds().ok_or("the bench scene shows nothing")?);
    Ok((scene, camera))
}

/// Times [`bench_scene`] on `gpu` and on the CPU.
pub fn shading_bench(gpu: &mut GpuRenderer) -> Result<ShadingBench, String> {
    let (scene, camera) = bench_scene()?;
    time_shading(gpu, &scene, &camera)
}

/// Times `scene` as `camera` sees it on `gpu` and on the CPU: the median
/// of a few frames each, after a few untimed ones (the card's first frames
/// make the pipelines).
///
/// A card that cannot draw the shaded styles ([`GpuRenderer::shades`])
/// takes forever: the CPU is faster, as it then paints them anyway.
///
/// Each frame changes what the card holds, as each step of an orbit does:
/// two backgrounds one shade apart, in turn, so the card's vertices are
/// worked out and uploaded again every frame. Timing frames that change
/// nothing misses that cost: on the reference machine's GT 730 it put the
/// card level with the CPU (45 against 42 ms) where an orbit step costs it
/// 159 ms against the CPU's 106.
pub fn time_shading(
    gpu: &mut GpuRenderer,
    scene: &Scene,
    camera: &Camera,
) -> Result<ShadingBench, String> {
    let first = Style::default();
    let mut second = first;
    second.background[0] = first.background[0].wrapping_add(1);
    let style = |i: usize| if i.is_multiple_of(2) { first } else { second };
    let none = Overlay::default();
    let mut gpu_times = Vec::with_capacity(TIMED);
    let card = if gpu.shades() { WARM + TIMED } else { 0 };
    for i in 0..card {
        let start = Instant::now();
        gpu.render(scene, camera, style(i), &none)?;
        if i >= WARM {
            gpu_times.push(start.elapsed().as_secs_f64() * 1000.0);
        }
    }
    let mut cpu_times = Vec::with_capacity(TIMED);
    for i in 0..WARM + TIMED {
        let start = Instant::now();
        std::hint::black_box(render(scene, camera, style(i)));
        if i >= WARM {
            cpu_times.push(start.elapsed().as_secs_f64() * 1000.0);
        }
    }
    Ok(ShadingBench {
        gpu_ms: if gpu.shades() {
            median(gpu_times)
        } else {
            f64::INFINITY
        },
        cpu_ms: median(cpu_times),
    })
}

fn median(mut times: Vec<f64>) -> f64 {
    times.sort_by(f64::total_cmp);
    times[times.len() / 2]
}

/// [`shading_bench`] on the `index`-th card of `backend`'s list, or the one
/// it prefers, antialiased as the viewports are. In a child process (ADR
/// 0007): a driver can crash where an error cannot be caught.
pub fn bench_gpu_shading(
    backend: GpuBackend,
    index: Option<usize>,
    antialias: bool,
) -> Result<ShadingBench, String> {
    let mut gpu = GpuRenderer::new_on(backend, index, antialias)?;
    shading_bench(&mut gpu)
}
