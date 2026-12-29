//! Render scene for ArqStudioCAD (contract §8, ADR 0013).
//!
//! Holds graphics data derived from the document (never the source of truth)
//! and is independent of Qt. Geometry is rendered relative to the camera, so
//! large (e.g. georeferenced) coordinates survive the conversion to `f32`
//! pixels.
//!
//! | Need | Use |
//! |---|---|
//! | What to draw, kept up to date from change sets | [`Scene`] |
//! | Which part of the plan is shown | [`Camera`] |
//! | Which way the model is seen | [`View`] |
//! | Where two things seem to cross in a 3D view | [`apparent_intersections`] |
//! | Paint it into an image on the CPU | [`render`] → [`Image`], with a [`Style`] |
//! | Paint the same image on the GPU, offscreen | [`GpuRenderer`] |
//! | The grid under the drawing, for both renderers | [`Grid`] |
//! | A block's preview, in its colors on transparency | [`preview`] |
//! | A sheet's marks on paper, for a PDF | [`SheetScene::plot`] → a [`PlotSink`] |
//! | ACI colors | [`aci_rgb`], [`aci_rgb_on`] |

mod aci;
mod apparent;
mod camera;
mod gpu;
mod gpu_bench;
mod gpu_cut;
mod gpu_image;
mod gpu_overlay;
mod gpu_probe;
mod gpu_shade;
mod grid;
mod hairline;
mod linetype;
mod lineweights;
mod markers;
mod outline;
mod outline_image;
mod overlay;
mod parts;
mod patterns;
mod pens;
mod plot;
mod plot_hidden;
mod plot_path;
mod plot_picture;
mod raster;
mod retained;
mod retained_patterns;
mod scene;
mod shade;
mod shade_cpu;
mod shading;
mod sheet;
mod sheet_colors;
mod thumbnail;
mod turned;
mod view;
mod visual_style;

pub use aci::{aci_rgb, aci_rgb_on, luminance};
pub use apparent::{Apparent, apparent_intersections};
pub use camera::Camera;
pub use gpu::GpuRenderer;
pub use gpu_bench::{
    BENCH_SIZE, ShadingBench, bench_gpu_shading, bench_scene, shading_bench, time_shading,
};
pub use gpu_probe::{
    GpuAdapterInfo, GpuBackend, GpuProbeResult, list_gpu_adapters, probe_gpu_adapter,
    probe_gpu_backend,
};
pub use grid::{Grid, GridLook, MIN_GAP_PX};
pub use linetype::{ComplexGlyph, GlyphRotationMode};
pub use lineweights::LineweightDisplay;
pub use outline::{
    ArrayOutline, Polyline, outline, path_outline, rectangular_array_outline, shapes_outline,
};
pub use outline_image::outline_image;
pub use overlay::{Overlay, OverlayItem, OverlayLabel};
pub use plot::{
    POINTS_PER_MM, PlotInk, PlotInside, PlotLook, PlotPlace, PlotSink, PlotStep, PlotStroke,
    PlotTriangle,
};
pub use plot_picture::DOTS as PICTURE_DOTS;
pub use raster::{Image, Style, preview, render, render_hatch, render_over};
pub use scene::Scene;
pub use sheet::{Desk, SheetFrame, SheetLayer, SheetScene, SheetWindow, render_sheet};
pub use sheet_colors::SheetColors;
pub use thumbnail::{BMP_SIZE, PNG_SIZE, dib, png, thumbnail};
pub use view::{Direction, Projection, View};
pub use visual_style::VisualStyle;
/// The wgpu the renderer is built on, for the boundary that makes surfaces.
pub use wgpu;
