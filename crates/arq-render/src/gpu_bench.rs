//! Whether the CPU shades faster than a graphics card (ADR 0064 D2): a
//! fixed shaded scene timed on both, the card's geometry already uploaded,
//! as a frame is drawn while the cursor moves.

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
/// Solids along each side of the scene's square.
const SIDE: u32 = 8;
/// Frames drawn before the timed ones, and timed.
const WARM: usize = 2;
const TIMED: usize = 5;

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

/// The fixed scene: spheres and boxes in a square, seen from the south-west
/// in Shaded, filling the view.
pub fn bench_scene() -> Result<(Scene, Camera), String> {
    let point = |x, y, z| Point3::new(x, y, z).map_err(|e| e.to_string());
    let mut cad = CadDocument::new();
    for i in 0..SIDE {
        for j in 0..SIDE {
            let (x, y) = (f64::from(i) * 12.0, f64::from(j) * 12.0);
            if (i + j) % 2 == 0 {
                cad.add_sphere(point(x, y, 5.0)?, 5.0)
                    .map_err(|e| e.to_string())?;
            } else {
                cad.add_box(point(x - 4.0, y - 4.0, 0.0)?, point(x + 4.0, y + 4.0, 8.0)?)
                    .map_err(|e| e.to_string())?;
            }
        }
    }
    let scene = Scene::build_styled(cad.document(), View::SwIso, true);
    let mut camera = Camera::new(BENCH_SIZE.0, BENCH_SIZE.1);
    camera.fit(scene.bounds().ok_or("the bench scene shows nothing")?);
    Ok((scene, camera))
}

/// Times [`bench_scene`] on `gpu` and on the CPU: the median of a few
/// frames each, after a few untimed ones (the card's first frames upload
/// the geometry and make the pipelines).
pub fn shading_bench(gpu: &mut GpuRenderer) -> Result<ShadingBench, String> {
    let (scene, camera) = bench_scene()?;
    let style = Style::default();
    let none = Overlay::default();
    let mut gpu_times = Vec::with_capacity(TIMED);
    for i in 0..WARM + TIMED {
        let start = Instant::now();
        gpu.render(&scene, &camera, style, &none)?;
        if i >= WARM {
            gpu_times.push(start.elapsed().as_secs_f64() * 1000.0);
        }
    }
    let mut cpu_times = Vec::with_capacity(TIMED);
    for i in 0..WARM + TIMED {
        let start = Instant::now();
        std::hint::black_box(render(&scene, &camera, style));
        if i >= WARM {
            cpu_times.push(start.elapsed().as_secs_f64() * 1000.0);
        }
    }
    Ok(ShadingBench {
        gpu_ms: median(gpu_times),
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
