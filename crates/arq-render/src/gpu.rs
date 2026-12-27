//! The GPU renderer (ADR 0007, ADR 0034): a scene and a camera drawn with
//! wgpu, either straight into a window or offscreen into the CPU
//! rasterizer's [`Image`].
//!
//! The drawing is kept on the GPU ([`Retained`]): panning and zooming
//! change only a uniform, and the geometry is built and uploaded again only
//! when the scene changes, the zoom leaves its band or the view leaves its
//! region. Lines are one pixel wide, and what can be shorter than a pixel
//! is drawn as a pixel too, as the CPU shows it, within wgpu's downlevel
//! limits (what OpenGL ES 3.0 offers); 4× multisampled on request, where a
//! hardware adapter offers it.
//! Dashes are cut in the fragment shader along each segment from its start,
//! as the rasterizer cuts them.
//!
//! The window is the viewport's (ADR 0034 D1), its surface made from Qt's
//! native handles at the Python boundary; the offscreen image lets the
//! GPU be checked against the CPU rasterizer, the floor path, on the same
//! input (ADR 0013 D5.8). Errors come back as errors, never panics, so the
//! caller can draw on the CPU instead (ADR 0034 D5).

use std::sync::{Arc, Mutex, mpsc};
use std::time::Duration;

use crate::camera::Camera;
use crate::gpu_cut::Cutter;
use crate::gpu_image::ImageLayer;
use crate::gpu_overlay::OverlayPainter;
use crate::gpu_probe::{GpuBackend, GpuProbeResult, offscreen_adapter, offscreen_adapter_at};
use crate::gpu_shade::ShadedGeometry;
use crate::overlay::Overlay;
use crate::raster::{DASH_PX, Image, Style};
use crate::retained::{Retained, Vertex};
use crate::retained_patterns::RetainedPatterns;
use crate::scene::Scene;

#[path = "gpu_sheet.rs"]
mod sheet;

/// The offscreen image: 8 bits per channel, no sRGB conversion, so colors
/// come back byte for byte.
const OFFSCREEN: wgpu::TextureFormat = wgpu::TextureFormat::Rgba8Unorm;
/// How long a frame may take on the GPU before the renderer gives up.
const FRAME_TIMEOUT: Duration = Duration::from_secs(5);
/// Bytes per vertex: position, offset, along and color.
const VERTEX_BYTES: u64 = 24;
/// Bytes per vertex with a run key, when some color is translucent (ADR
/// 0048 D3): drawings without one keep the smaller vertex.
const KEYED_VERTEX_BYTES: u64 = 28;
/// The depth that keeps each pixel's last run key (ADR 0048 D3): exact for
/// every key below 2^24. In the shaded styles it keeps depths instead (ADR
/// 0057 D4).
const KEYS: wgpu::TextureFormat = wgpu::TextureFormat::Depth32Float;

const SHADER: &str = r"
struct View {
    // The camera's center relative to the geometry's origin, in world units.
    center: vec2<f32>,
    // The target's size in pixels.
    size: vec2<f32>,
    // Pixels per world unit.
    scale: f32,
    // Dashes: on and on plus off, in pixels.
    dash_on: f32,
    dash_period: f32,
    // How much wider than they were built the wide strokes are drawn.
    widths: f32,
};
@group(0) @binding(0) var<uniform> view: View;

struct Out {
    @builtin(position) position: vec4<f32>,
    @location(0) color: vec4<f32>,
    // Pixels from the segment's start; negative when not dashed.
    @location(1) along: f32,
    // The run's key, when translucent colors are drawn.
    @location(2) @interpolate(flat) key: u32,
};

@vertex
fn vs_main(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) along: f32,
    @location(3) color: vec4<f32>,
) -> Out {
    return place(at, offset, along, color, 0u);
}

@vertex
fn vs_keyed(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) along: f32,
    @location(3) color: vec4<f32>,
    @location(4) key: u32,
) -> Out {
    return place(at, offset, along, color, key);
}

fn place(at: vec2<f32>, offset: vec2<f32>, along: f32, color: vec4<f32>, key: u32) -> Out {
    let d = (at - view.center) * view.scale;
    // A wide stroke is told by its place along (WIDE).
    let aside = offset * select(1.0, view.widths, along < -1.5);
    // Screen pixels: origin top-left, y down.
    let px = vec2<f32>(
        d.x + view.size.x * 0.5 + aside.x,
        view.size.y * 0.5 - d.y + aside.y,
    );
    var out: Out;
    out.position = vec4<f32>(
        px.x / view.size.x * 2.0 - 1.0,
        1.0 - px.y / view.size.y * 2.0,
        0.0,
        1.0,
    );
    out.color = color;
    out.along = along * view.scale;
    out.key = key;
    return out;
}

// A dot, only where it falls inside the view: a pixel just outside would
// still bleed into the edge, where the CPU draws nothing.
@vertex
fn vs_end(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) along: f32,
    @location(3) color: vec4<f32>,
) -> Out {
    return inside(place(at, offset, along, color, 0u));
}

@vertex
fn vs_end_keyed(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) along: f32,
    @location(3) color: vec4<f32>,
    @location(4) key: u32,
) -> Out {
    return inside(place(at, offset, along, color, key));
}

fn inside(placed: Out) -> Out {
    var out = placed;
    let px = (out.position.xy * vec2<f32>(0.5, -0.5) + 0.5) * view.size;
    if (px.x < 0.0 || px.y < 0.0 || px.x >= view.size.x || px.y >= view.size.y) {
        out.position = vec4<f32>(4.0, 4.0, 0.0, 1.0);
    }
    return out;
}

@fragment
fn fs_main(in: Out) -> @location(0) vec4<f32> {
    if (in.along >= 0.0 && in.along % view.dash_period >= view.dash_on) {
        discard;
    }
    return in.color;
}

struct Keyed {
    @location(0) color: vec4<f32>,
    @builtin(frag_depth) depth: f32,
};

// Translucent colors (ADR 0048 D3): the run's key as the depth, exact, so
// a pixel its run already painted is not blended again.
@fragment
fn fs_keyed(in: Out) -> Keyed {
    if (in.along >= 0.0 && in.along % view.dash_period >= view.dash_on) {
        discard;
    }
    var out: Keyed;
    out.color = in.color;
    out.depth = f32(in.key) / 16777216.0;
    return out;
}
";

/// A scene drawn on one GPU adapter, into a window or offscreen.
pub struct GpuRenderer {
    adapter: GpuProbeResult,
    device: wgpu::Device,
    queue: wgpu::Queue,
    shader: wgpu::ShaderModule,
    pipeline_layout: wgpu::PipelineLayout,
    /// By target format, topology and how colors are painted.
    pipelines: Vec<(
        (wgpu::TextureFormat, wgpu::PrimitiveTopology, Painting),
        wgpu::RenderPipeline,
    )>,
    /// How each view's uniform is bound.
    view_layout: wgpu::BindGroupLayout,
    samples: u32,
    max_buffer: u64,
    /// The view drawn: the only one, or a sheet's paper.
    kept: Kept,
    /// What a sheet's viewports show, by their ids (ADR 0072 D10).
    windows: Vec<(u64, Kept)>,
    /// What the viewports that are no rectangles are cut out with.
    cutter: Cutter,
    builds: u64,
    offscreen: Option<Offscreen>,
    window: Option<Window>,
    errors: Arc<Mutex<Option<String>>>,
    overlay: OverlayPainter,
    /// What is drawn under the drawing, the grid (02.18): painted by a
    /// painter of its own, so the scene kept is untouched.
    under: OverlayPainter,
    /// Whether this frame has anything under the drawing.
    has_under: bool,
    /// The shaded styles' shader (ADR 0057 D4).
    shaded_shader: wgpu::ShaderModule,
    /// Its pipelines by target format and kind.
    shaded_pipelines: Vec<((wgpu::TextureFormat, Shaded), wgpu::RenderPipeline)>,
    /// Whether the card draws the shaded styles itself: it needs its depth
    /// bias clamped ([`shaded_bias`]), which OpenGL before 4.6 and OpenGL
    /// ES lack (the reference machine's GT 730, OpenGL 4.3). Else the CPU
    /// paints them and the card shows the picture (ADR 0064 D1).
    shades: bool,
    /// The CPU's picture, where the CPU shades and the GPU shows it (ADR
    /// 0064 D1).
    image: ImageLayer,
    /// Keeps the surface's instance alive.
    _instance: Option<wgpu::Instance>,
}

/// What a shaded pipeline draws (ADR 0057 D4).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Shaded {
    /// Opaque faces, writing the depth.
    Faces,
    /// Wide lines as triangles, tested against the depth and writing it.
    Wide,
    /// Lines, tested against the depth and writing it.
    Lines,
    /// Translucent faces, blended where seen, writing no depth.
    Translucent,
}

/// One scene as the card keeps it, and the view of it.
struct Kept {
    uniform: wgpu::Buffer,
    bind_group: wgpu::BindGroup,
    retained: Option<Retained>,
    drawing: Uploaded,
    /// The hatches' patterns, kept apart (ADR 0070 D3).
    retained_patterns: Option<RetainedPatterns>,
    patterns: Uploaded,
    /// Whether what is kept has any pattern to draw.
    has_patterns: bool,
    /// Which of the renderer's builds the drawing is.
    build: u64,
    /// What a shaded scene draws, as uploaded.
    shaded: Option<ShadedGeometry>,
    shaded_vertices: Option<wgpu::Buffer>,
    /// The shaded faces' triangles, by index into `shaded_vertices`.
    shaded_indices: Option<wgpu::Buffer>,
    /// Whether this frame draws a shaded scene: then the depth attachment
    /// holds depths, not run keys.
    shading: bool,
}

impl Kept {
    /// Nothing yet, its view's uniform bound as `layout` says.
    fn new(device: &wgpu::Device, layout: &wgpu::BindGroupLayout) -> Self {
        let uniform = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("ArqStudioCAD renderer view"),
            size: 32,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("ArqStudioCAD renderer view"),
            layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: uniform.as_entire_binding(),
            }],
        });
        Self {
            uniform,
            bind_group,
            retained: None,
            drawing: Uploaded::default(),
            retained_patterns: None,
            patterns: Uploaded::default(),
            has_patterns: false,
            build: 0,
            shaded: None,
            shaded_vertices: None,
            shaded_indices: None,
            shading: false,
        }
    }

    /// Whether some color it draws is translucent: then its pass keeps run
    /// keys.
    fn translucent(&self) -> bool {
        !self.shading && self.retained.as_ref().is_some_and(|r| r.translucent)
    }

    /// Whether its pass needs a depth.
    fn depth(&self) -> bool {
        self.shading || self.translucent()
    }
}

/// Vertices kept on the card: a buffer and what to draw from it, in order.
#[derive(Default)]
struct Uploaded {
    buffer: Option<wgpu::Buffer>,
    batches: Vec<(Batch, std::ops::Range<u32>)>,
    /// Whether the vertices carry run keys.
    keyed: bool,
}

/// What a range of vertices is drawn as.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Batch {
    /// Filled triangles.
    Triangles,
    /// Filled triangles blended over what is there: a pattern too fine to
    /// be told apart.
    Tones,
    /// Segments.
    Lines,
    /// What can be shorter than a pixel, as pixels: a line that short makes
    /// no fragment, and the CPU still shows it as a dot.
    Dots,
    /// The ends of lines and arcs, as pixels.
    Ends,
}

/// How many of the drawing's batches lie under the hatches' patterns: the
/// fills and the solid hatches' outlines.
const UNDER_PATTERNS: usize = 4;

/// How a pipeline paints its colors.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Painting {
    /// Opaque.
    Opaque,
    /// At their opacity, each pixel once a run (ADR 0048 D3).
    Keyed,
    /// At their opacity, whatever was painted: a tone's triangles, which
    /// never overlap. Told whether the pass keeps run keys, which it
    /// leaves as they are.
    Tone { keyed: bool },
}

impl Painting {
    /// Whether the vertices it reads carry run keys, and the pass a depth.
    fn keyed(self) -> bool {
        matches!(self, Self::Keyed | Self::Tone { keyed: true })
    }
}

/// The fills as triangles (ADR 0038), the segments as lines, and what can
/// be shorter than a pixel as pixels; blended and keyed when some color is
/// translucent (ADR 0048 D3).
struct Pipelines {
    triangles: wgpu::RenderPipeline,
    lines: wgpu::RenderPipeline,
    dots: wgpu::RenderPipeline,
    /// Made only when there are patterns.
    tones: Option<wgpu::RenderPipeline>,
    translucent: bool,
}

/// The offscreen textures and the readback buffer, for one size.
struct Offscreen {
    width: u32,
    height: u32,
    /// Bytes per row in the readback buffer, padded as wgpu requires.
    row_bytes: u32,
    resolved: wgpu::Texture,
    multisampled: Option<wgpu::Texture>,
    /// The run keys, made when first needed.
    keys: Option<wgpu::Texture>,
    readback: wgpu::Buffer,
}

/// The window's surface and its multisampled image, if any.
struct Window {
    surface: wgpu::Surface<'static>,
    config: wgpu::SurfaceConfiguration,
    multisampled: Option<wgpu::Texture>,
    /// The run keys, made when first needed.
    keys: Option<wgpu::Texture>,
}

impl GpuRenderer {
    /// An offscreen renderer on `backend`'s adapter, the one its probe
    /// checks, 4× multisampled when `antialias` asks and a hardware adapter
    /// offers it. Run the probe in a child process first (ADR 0007): a
    /// driver can crash where an error cannot be caught.
    pub fn new(backend: GpuBackend, antialias: bool) -> Result<Self, String> {
        pollster::block_on(async {
            let adapter = offscreen_adapter(backend).await?;
            Self::create(backend, adapter, None, antialias).await
        })
    }

    /// [`Self::new`] on the `index`-th card of `backend`'s list, or the one
    /// it prefers when `index` is None.
    pub fn new_on(
        backend: GpuBackend,
        index: Option<usize>,
        antialias: bool,
    ) -> Result<Self, String> {
        pollster::block_on(async {
            let adapter = offscreen_adapter_at(backend, index).await?;
            Self::create(backend, adapter, None, antialias).await
        })
    }

    /// A renderer presenting to a window's `surface`, made by `instance`
    /// on `backend`, `size` in pixels, with `adapter`: the card at that
    /// index of the backend's list, checked by its name (a backend may list
    /// one card twice, Vulkan the UHD 630, and one of the two crash), or
    /// the one `backend` prefers (the discrete card where there are two)
    /// when it is None. Making the surface from the window's native handles
    /// is the caller's: the one `unsafe` step, kept at the Python boundary
    /// (ADR 0034 D1).
    pub fn for_surface(
        backend: GpuBackend,
        instance: wgpu::Instance,
        surface: wgpu::Surface<'static>,
        size: (u32, u32),
        antialias: bool,
        adapter: Option<(usize, &str)>,
    ) -> Result<Self, String> {
        let (width, height) = size;
        pollster::block_on(async {
            let adapter = match adapter {
                Some((index, name)) => {
                    let found = instance
                        .enumerate_adapters(backend.wgpu_backends())
                        .await
                        .into_iter()
                        .nth(index)
                        .filter(|a| a.get_info().name == name)
                        .ok_or_else(|| {
                            format!("{name} is no longer card {index} of {}", backend.name())
                        })?;
                    if !found.is_surface_supported(&surface) {
                        return Err(format!("{name} cannot draw in this window"));
                    }
                    found
                }
                None => instance
                    .request_adapter(&wgpu::RequestAdapterOptions {
                        power_preference: wgpu::PowerPreference::HighPerformance,
                        force_fallback_adapter: false,
                        compatible_surface: Some(&surface),
                        apply_limit_buckets: false,
                    })
                    .await
                    .map_err(|e| e.to_string())?,
            };
            let caps = surface.get_capabilities(&adapter);
            let format = caps
                .formats
                .iter()
                .copied()
                .find(|f| !f.is_srgb())
                .or_else(|| caps.formats.first().copied())
                .ok_or("the window offers no surface format")?;
            let config = wgpu::SurfaceConfiguration {
                usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
                format,
                width: width.max(1),
                height: height.max(1),
                present_mode: wgpu::PresentMode::Fifo,
                desired_maximum_frame_latency: 2,
                alpha_mode: caps
                    .alpha_modes
                    .first()
                    .copied()
                    .unwrap_or(wgpu::CompositeAlphaMode::Auto),
                view_formats: vec![],
                color_space: wgpu::SurfaceColorSpace::Auto,
            };
            let mut renderer = Self::create(backend, adapter, Some(instance), antialias).await?;
            surface.configure(&renderer.device, &config);
            renderer.window = Some(Window {
                surface,
                config,
                multisampled: None,
                keys: None,
            });
            renderer.check()?;
            Ok(renderer)
        })
    }

    async fn create(
        backend: GpuBackend,
        adapter: wgpu::Adapter,
        instance: Option<wgpu::Instance>,
        antialias: bool,
    ) -> Result<Self, String> {
        let info = adapter.get_info();
        let shades = adapter
            .get_downlevel_capabilities()
            .flags
            .contains(wgpu::DownlevelFlags::DEPTH_BIAS_CLAMP);
        // The downlevel rule (ADR 0007): what an OpenGL ES 3.0 device offers.
        let limits = wgpu::Limits::downlevel_webgl2_defaults().using_resolution(adapter.limits());
        let max_buffer = limits.max_buffer_size;
        let (device, queue) = adapter
            .request_device(&wgpu::DeviceDescriptor {
                label: Some("ArqStudioCAD renderer"),
                required_limits: limits,
                ..Default::default()
            })
            .await
            .map_err(|error| error.to_string())?;
        let errors: Arc<Mutex<Option<String>>> = Arc::default();
        let sink = Arc::clone(&errors);
        device.on_uncaptured_error(Arc::new(move |error| {
            let mut slot = sink
                .lock()
                .unwrap_or_else(std::sync::PoisonError::into_inner);
            slot.get_or_insert_with(|| error.to_string());
        }));
        // Multisampling when asked, on hardware only: on a CPU adapter it
        // costs much and gains nothing, and lavapipe drops pixels of
        // multisampled lines (a 5-pixel line drawn as 2, measured on the
        // reference machine). On the GT 730 it doubles a frame's time.
        let samples = if antialias
            && info.device_type != wgpu::DeviceType::Cpu
            && adapter
                .get_texture_format_features(OFFSCREEN)
                .flags
                .sample_count_supported(4)
        {
            4
        } else {
            1
        };

        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("ArqStudioCAD renderer shader"),
            source: wgpu::ShaderSource::Wgsl(SHADER.into()),
        });
        let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("ArqStudioCAD renderer view"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: None,
                },
                count: None,
            }],
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("ArqStudioCAD renderer layout"),
            bind_group_layouts: &[Some(&layout)],
            immediate_size: 0,
        });
        let shaded_shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("ArqStudioCAD renderer shaded"),
            source: wgpu::ShaderSource::Wgsl(crate::gpu_shade::shader_source().into()),
        });
        let overlay = OverlayPainter::new(&device, &layout, samples);
        let under = OverlayPainter::new(&device, &layout, samples);
        let image = ImageLayer::new(&device, samples);
        let cutter = Cutter::new(&device, samples);
        let kept = Kept::new(&device, &layout);
        let renderer = Self {
            adapter: GpuProbeResult {
                backend: backend.name().to_owned(),
                driver: crate::gpu_probe::driver_of(&info),
                adapter: info.name,
                device_type: format!("{:?}", info.device_type),
            },
            device,
            queue,
            shader,
            pipeline_layout,
            pipelines: Vec::new(),
            view_layout: layout,
            samples,
            max_buffer,
            kept,
            windows: Vec::new(),
            cutter,
            builds: 0,
            offscreen: None,
            window: None,
            errors,
            overlay,
            under,
            has_under: false,
            shaded_shader,
            shaded_pipelines: Vec::new(),
            shades,
            image,
            _instance: instance,
        };
        renderer.check()?;
        Ok(renderer)
    }

    /// The backend and adapter it draws on.
    pub fn adapter(&self) -> &GpuProbeResult {
        &self.adapter
    }

    /// Samples per pixel: 4 when antialiasing was asked and a hardware
    /// adapter offers it, else 1.
    pub fn samples(&self) -> u32 {
        self.samples
    }

    /// Whether the card draws the shaded styles itself. When not, drawing a
    /// shaded scene is an error and the caller paints it on the CPU, then
    /// shows it with [`Self::present_image`] (ADR 0064 D1).
    pub fn shades(&self) -> bool {
        self.shades
    }

    /// Whether the CPU paints the shaded styles: when asked, `asked`
    /// (Automatic's choice, ADR 0064 D2), or when the card cannot.
    pub fn shades_on_cpu(&self, asked: bool) -> bool {
        asked || !self.shades
    }

    /// Makes the card one that cannot shade, as the GT 730 is: for the
    /// tests, on a device that can.
    #[cfg(test)]
    pub(crate) fn without_shading(&mut self) {
        self.shades = false;
    }

    /// How many times the drawing was built and uploaded: once, then only
    /// when the scene, the background, the zoom band or the region changed;
    /// a shaded drawing's vertices when the scene or the style changed.
    pub fn builds(&self) -> u64 {
        self.builds
    }

    /// Draws `scene` as `camera` sees it into the window, sized to the
    /// camera. A frame the window cannot take now (hidden, being resized)
    /// is skipped. An error means the GPU cannot draw; the caller draws on
    /// the CPU instead.
    pub fn present(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        style: Style,
        overlay: &Overlay,
    ) -> Result<(), String> {
        self.present_over(scene, camera, style, &Overlay::default(), overlay)
    }

    /// [`Self::present`], with `under` drawn on the background before the
    /// drawing: the grid (milestone 02.18).
    pub fn present_over(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        style: Style,
        under: &Overlay,
        overlay: &Overlay,
    ) -> Result<(), String> {
        let (width, height) = camera.size();
        self.prepare(scene, camera, style)?;
        let Some((frame, format)) = self.acquire(width, height)? else {
            return Ok(());
        };
        let Some(window) = self.window.as_mut() else {
            unreachable!("acquired just above");
        };
        let (translucent, depth) = (self.kept.translucent(), self.kept.depth());
        if depth && window.keys.is_none() {
            window.keys = Some(texture(
                &self.device,
                width,
                height,
                self.samples,
                KEYS,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            ));
        }
        let target = frame.texture.create_view(&Default::default());
        let multisampled = window
            .multisampled
            .as_ref()
            .map(|t| t.create_view(&Default::default()));
        let keys = window
            .keys
            .as_ref()
            .filter(|_| depth)
            .map(|t| t.create_view(&Default::default()));
        let pipelines = self.pipelines_for(format, translucent);
        self.shaded_pipelines_for(format);
        self.overlay
            .prepare(&self.device, &self.queue, overlay, format);
        self.prepare_under(under, format);
        let mut encoder = self.device.create_command_encoder(&Default::default());
        self.pass(
            &mut encoder,
            &target,
            multisampled.as_ref(),
            keys.as_ref(),
            &pipelines,
            style,
            format,
        );
        self.queue.submit([encoder.finish()]);
        self.queue.present(frame);
        self.check()
    }

    /// The window's next frame, sized `width` by `height`, and its format;
    /// `None` for a frame the window cannot take now (hidden, being
    /// resized), to skip. The multisampled target made when it is needed.
    fn acquire(
        &mut self,
        width: u32,
        height: u32,
    ) -> Result<Option<(wgpu::SurfaceTexture, wgpu::TextureFormat)>, String> {
        let Some(window) = self.window.as_mut() else {
            return Err("this renderer has no window".to_owned());
        };
        if (window.config.width, window.config.height) != (width, height) {
            window.config.width = width;
            window.config.height = height;
            window.surface.configure(&self.device, &window.config);
            window.multisampled = None;
            window.keys = None;
        }
        let frame = match window.surface.get_current_texture() {
            wgpu::CurrentSurfaceTexture::Success(f)
            | wgpu::CurrentSurfaceTexture::Suboptimal(f) => f,
            wgpu::CurrentSurfaceTexture::Timeout | wgpu::CurrentSurfaceTexture::Occluded => {
                return Ok(None);
            }
            wgpu::CurrentSurfaceTexture::Outdated => {
                window.surface.configure(&self.device, &window.config);
                return Ok(None);
            }
            other => return Err(format!("the window's surface: {other:?}")),
        };
        let format = window.config.format;
        if self.samples > 1 && window.multisampled.is_none() {
            window.multisampled = Some(texture(
                &self.device,
                width,
                height,
                self.samples,
                format,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            ));
        }
        Ok(Some((frame, format)))
    }

    /// Whether the CPU's picture on the card is `size`, `(width, height)`,
    /// so [`Self::present_image`] can draw it again without a new one.
    pub fn holds_image(&self, size: (u32, u32)) -> bool {
        self.image.holds(size)
    }

    /// How many of the CPU's pictures were put on the card.
    pub fn image_uploads(&self) -> u64 {
        self.image.uploads()
    }

    /// Shows the CPU's picture in the window, with `overlay` over it (ADR
    /// 0064 D1): `image`, sized as `camera`, put on the card first; `None`
    /// draws the one on the card again. A frame the window cannot take now
    /// is skipped. An error means the GPU cannot draw.
    pub fn present_image(
        &mut self,
        image: Option<&Image>,
        camera: &Camera,
        overlay: &Overlay,
    ) -> Result<(), String> {
        let (width, height) = camera.size();
        self.prepare_image(image, camera)?;
        let Some((frame, format)) = self.acquire(width, height)? else {
            return Ok(());
        };
        let Some(window) = self.window.as_ref() else {
            unreachable!("acquired just above");
        };
        let target = frame.texture.create_view(&Default::default());
        let multisampled = window
            .multisampled
            .as_ref()
            .map(|t| t.create_view(&Default::default()));
        self.image.prepare(&self.device, format);
        self.overlay
            .prepare(&self.device, &self.queue, overlay, format);
        let mut encoder = self.device.create_command_encoder(&Default::default());
        match &multisampled {
            Some(m) => self.pass_image(&mut encoder, m, Some(&target), format),
            None => self.pass_image(&mut encoder, &target, None, format),
        }
        self.queue.submit([encoder.finish()]);
        self.queue.present(frame);
        self.check()
    }

    /// [`Self::present_image`] into an image, read back: what the window
    /// would show.
    pub fn render_image(
        &mut self,
        image: Option<&Image>,
        camera: &Camera,
        overlay: &Overlay,
    ) -> Result<Image, String> {
        let (width, height) = camera.size();
        self.prepare_image(image, camera)?;
        if !self
            .offscreen
            .as_ref()
            .is_some_and(|t| (t.width, t.height) == (width, height))
        {
            self.offscreen = Some(self.new_offscreen(width, height));
        }
        self.image.prepare(&self.device, OFFSCREEN);
        self.overlay
            .prepare(&self.device, &self.queue, overlay, OFFSCREEN);
        let Some(target) = &self.offscreen else {
            unreachable!("made just above");
        };
        let resolved = target.resolved.create_view(&Default::default());
        let multisampled = target
            .multisampled
            .as_ref()
            .map(|t| t.create_view(&Default::default()));
        let mut encoder = self.device.create_command_encoder(&Default::default());
        match &multisampled {
            Some(m) => self.pass_image(&mut encoder, m, Some(&resolved), OFFSCREEN),
            None => self.pass_image(&mut encoder, &resolved, None, OFFSCREEN),
        }
        self.read_back(encoder, width, height)
    }

    /// Puts `image` on the card, or checks that the one there serves
    /// `camera`, and sets the view the overlay is drawn in.
    fn prepare_image(&mut self, image: Option<&Image>, camera: &Camera) -> Result<(), String> {
        let size = camera.size();
        match image {
            Some(image) if (image.width, image.height) != size => {
                return Err(format!(
                    "the picture is {}x{}, the view {}x{}",
                    image.width, image.height, size.0, size.1
                ));
            }
            Some(image) => self.image.upload(&self.device, &self.queue, image),
            None if !self.image.holds(size) => {
                return Err("no picture of this size on the card".to_owned());
            }
            None => {}
        }
        // The overlay is drawn in pixels: only the view's size counts.
        self.set_view((0.0, 0.0), camera, 1.0);
        Ok(())
    }

    /// The CPU's picture, then the overlay over it, in one pass.
    fn pass_image(
        &self,
        encoder: &mut wgpu::CommandEncoder,
        view: &wgpu::TextureView,
        resolve_target: Option<&wgpu::TextureView>,
        format: wgpu::TextureFormat,
    ) {
        let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("ArqStudioCAD CPU image"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view,
                depth_slice: None,
                resolve_target,
                ops: wgpu::Operations {
                    // The picture covers every pixel.
                    load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: None,
            timestamp_writes: None,
            occlusion_query_set: None,
            multiview_mask: None,
        });
        self.image.draw(&mut pass, format);
        // The overlay's pipelines read the view.
        pass.set_bind_group(0, &self.kept.bind_group, &[]);
        self.overlay.draw(&mut pass, format);
    }

    /// Paints `scene` as `camera` sees it into an image, like
    /// [`crate::render`], with `overlay` over it: the GPU's drawing,
    /// checked against the CPU's.
    pub fn render(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        style: Style,
        overlay: &Overlay,
    ) -> Result<Image, String> {
        self.render_over(scene, camera, style, &Overlay::default(), overlay)
    }

    /// [`Self::render`], with `under` drawn on the background before the
    /// drawing, as [`crate::render_over`] paints it.
    pub fn render_over(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        style: Style,
        under: &Overlay,
        overlay: &Overlay,
    ) -> Result<Image, String> {
        let (width, height) = camera.size();
        self.prepare(scene, camera, style)?;
        if !self
            .offscreen
            .as_ref()
            .is_some_and(|t| (t.width, t.height) == (width, height))
        {
            self.offscreen = Some(self.new_offscreen(width, height));
        }
        let (translucent, depth) = (self.kept.translucent(), self.kept.depth());
        let pipelines = self.pipelines_for(OFFSCREEN, translucent);
        self.shaded_pipelines_for(OFFSCREEN);
        self.overlay
            .prepare(&self.device, &self.queue, overlay, OFFSCREEN);
        self.prepare_under(under, OFFSCREEN);
        if depth
            && let Some(target) = self.offscreen.as_mut()
            && target.keys.is_none()
        {
            target.keys = Some(texture(
                &self.device,
                width,
                height,
                self.samples,
                KEYS,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            ));
        }
        let Some(target) = &self.offscreen else {
            unreachable!("made just above");
        };
        let keys = target
            .keys
            .as_ref()
            .filter(|_| depth)
            .map(|t| t.create_view(&Default::default()));
        let resolved = target.resolved.create_view(&Default::default());
        let multisampled = target
            .multisampled
            .as_ref()
            .map(|t| t.create_view(&Default::default()));
        let mut encoder = self.device.create_command_encoder(&Default::default());
        let (view, resolve) = match &multisampled {
            Some(m) => (m, Some(&resolved)),
            None => (&resolved, None),
        };
        self.pass_into(
            &mut encoder,
            view,
            resolve,
            keys.as_ref(),
            &pipelines,
            style,
            OFFSCREEN,
        );
        self.read_back(encoder, width, height)
    }

    /// Copies the offscreen target into `encoder`, submits it, waits for
    /// the card and reads the pixels back.
    fn read_back(
        &self,
        mut encoder: wgpu::CommandEncoder,
        width: u32,
        height: u32,
    ) -> Result<Image, String> {
        let Some(target) = &self.offscreen else {
            return Err("no offscreen target".to_owned());
        };
        encoder.copy_texture_to_buffer(
            target.resolved.as_image_copy(),
            wgpu::TexelCopyBufferInfo {
                buffer: &target.readback,
                layout: wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(target.row_bytes),
                    rows_per_image: Some(height),
                },
            },
            wgpu::Extent3d {
                width,
                height,
                depth_or_array_layers: 1,
            },
        );
        let submission = self.queue.submit([encoder.finish()]);
        let (sender, receiver) = mpsc::channel();
        target
            .readback
            .slice(..)
            .map_async(wgpu::MapMode::Read, move |result| {
                let _ = sender.send(result);
            });
        self.device
            .poll(wgpu::PollType::Wait {
                submission_index: Some(submission),
                timeout: Some(FRAME_TIMEOUT),
            })
            .map_err(|error| error.to_string())?;
        receiver
            .recv_timeout(FRAME_TIMEOUT)
            .map_err(|error| error.to_string())?
            .map_err(|error| error.to_string())?;
        let mapped = target
            .readback
            .slice(..)
            .get_mapped_range()
            .map_err(|error| error.to_string())?;
        let row = width as usize * 4;
        let mut pixels = Vec::with_capacity(row * height as usize);
        for y in 0..height as usize {
            let start = y * target.row_bytes as usize;
            pixels.extend_from_slice(&mapped[start..start + row]);
        }
        drop(mapped);
        target.readback.unmap();
        self.check()?;
        Ok(Image {
            width,
            height,
            pixels,
        })
    }

    /// Builds and uploads the drawing if what is kept no longer serves,
    /// then sets the camera.
    fn prepare(&mut self, scene: &Scene, camera: &Camera, style: Style) -> Result<(), String> {
        self.kept.shading = false;
        if let Some(shade) = scene.shade() {
            if !self.shades {
                // Its pipelines would fail on the device and take the
                // window with them: the CPU paints it instead.
                return Err(NO_SHADING.to_owned());
            }
            return self.prepare_shaded(shade, scene.revision(), camera, style);
        }
        if !self
            .kept
            .retained
            .as_ref()
            .is_some_and(|r| r.serves(scene, camera, style))
        {
            let retained =
                Retained::build(scene, camera, style).ok_or("the camera shows nothing finite")?;
            let (fills, wide) = retained.triangles.split_at(retained.fills);
            let mut drawing = std::mem::take(&mut self.kept.drawing);
            let uploaded = self.upload(
                &mut drawing,
                &[
                    (Batch::Triangles, fills),
                    (Batch::Lines, &retained.contours.lines),
                    (Batch::Dots, &retained.contours.dots),
                    (Batch::Ends, &retained.contours.ends),
                    (Batch::Triangles, wide),
                    (Batch::Lines, &retained.vertices),
                    (Batch::Dots, &retained.dots),
                    (Batch::Ends, &retained.ends),
                ],
                retained.translucent,
            );
            self.kept.drawing = drawing;
            uploaded?;
            self.kept.retained = Some(retained);
            self.builds += 1;
            self.kept.build = self.builds;
        }
        let Some(retained) = &self.kept.retained else {
            unreachable!("built just above");
        };
        let center = retained.center(camera);
        let widths = retained.widths(style);
        self.prepare_patterns(scene, camera, style)?;
        self.set_view(center, camera, widths);
        Ok(())
    }

    /// Builds and uploads the hatches' patterns if those kept no longer
    /// serve (ADR 0070 D3): sooner than the drawing's, whose region is
    /// larger.
    fn prepare_patterns(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        style: Style,
    ) -> Result<(), String> {
        let Some(retained) = self
            .kept
            .retained
            .as_ref()
            .filter(|r| !r.hatched.is_empty())
        else {
            self.kept.has_patterns = false;
            return Ok(());
        };
        self.kept.has_patterns = true;
        // The builds counted tell which of them the patterns go with.
        let of = self.kept.build;
        if self
            .kept
            .retained_patterns
            .as_ref()
            .is_some_and(|p| p.serves(of, camera))
        {
            return Ok(());
        }
        let kept = RetainedPatterns::build(scene, retained, of, camera, style)
            .ok_or("the camera shows nothing finite")?;
        let keyed = retained.translucent;
        let mut patterns = std::mem::take(&mut self.kept.patterns);
        let uploaded = self.upload(
            &mut patterns,
            &[
                (Batch::Tones, &kept.tones),
                (Batch::Triangles, &kept.wide),
                (Batch::Lines, &kept.strokes.lines),
                (Batch::Dots, &kept.strokes.dots),
                (Batch::Ends, &kept.strokes.ends),
            ],
            keyed,
        );
        self.kept.patterns = patterns;
        uploaded?;
        self.kept.retained_patterns = Some(kept);
        Ok(())
    }

    /// Builds and uploads a shaded scene's geometry if what is kept no
    /// longer serves, then sets the camera (ADR 0057 D4).
    fn prepare_shaded(
        &mut self,
        shade: &crate::shade::Shade,
        revision: u64,
        camera: &Camera,
        style: Style,
    ) -> Result<(), String> {
        if !self
            .kept
            .shaded
            .as_ref()
            .is_some_and(|g| g.serves(revision, style))
        {
            // Made again in the memory it has: a turn of an orbit rebuilds
            // it every step.
            let mut geometry = self.kept.shaded.take();
            let indices_changed = match &mut geometry {
                Some(g) => g.rebuild(shade, revision, style),
                None => {
                    geometry = Some(ShadedGeometry::build(shade, revision, style));
                    true
                }
            };
            let Some(geometry) = geometry else {
                unreachable!("built just above");
            };
            let count = geometry.vertex_count();
            let bytes = geometry.vertices.len() as u64;
            let index_bytes = geometry.indices.len() as u64 * 4;
            if bytes.max(index_bytes) > self.max_buffer {
                return Err(format!(
                    "{count} shaded vertices or {} indices exceed the GPU's {}-byte buffers",
                    geometry.indices.len(),
                    self.max_buffer
                ));
            }
            sized(
                &self.device,
                &mut self.kept.shaded_vertices,
                bytes.max(VERTEX_BYTES * 2),
                self.max_buffer,
                wgpu::BufferUsages::VERTEX,
            );
            let indices_grew = sized(
                &self.device,
                &mut self.kept.shaded_indices,
                index_bytes.max(8),
                self.max_buffer,
                wgpu::BufferUsages::INDEX,
            );
            if let (Some(buffer), false) =
                (&self.kept.shaded_vertices, geometry.vertices.is_empty())
            {
                self.queue.write_buffer(buffer, 0, &geometry.vertices);
            }
            // The indices only when the faces changed, or their buffer is
            // new: an orbit keeps them.
            if indices_changed || indices_grew {
                let data: Vec<u8> = geometry
                    .indices
                    .iter()
                    .flat_map(|i| i.to_ne_bytes())
                    .collect();
                if let (Some(buffer), false) = (&self.kept.shaded_indices, data.is_empty()) {
                    self.queue.write_buffer(buffer, 0, &data);
                }
            }
            self.kept.shaded = Some(geometry);
            self.builds += 1;
        }
        let Some(geometry) = &self.kept.shaded else {
            unreachable!("built just above");
        };
        let (x, y) = camera.center();
        let center = (x - geometry.origin.0, y - geometry.origin.1);
        self.set_view(center, camera, 1.0);
        self.kept.shading = true;
        Ok(())
    }

    /// Sets the camera, its center relative to the geometry's origin, and
    /// how much wider than they were built the wide strokes are drawn.
    fn set_view(&self, (cx, cy): (f64, f64), camera: &Camera, widths: f32) {
        let (width, height) = camera.size();
        let [on, off] = DASH_PX;
        let view = [
            cx as f32,
            cy as f32,
            width as f32,
            height as f32,
            camera.scale() as f32,
            on,
            on + off,
            widths,
        ];
        let bytes: Vec<u8> = view.iter().flat_map(|v| v.to_ne_bytes()).collect();
        self.queue.write_buffer(&self.kept.uniform, 0, &bytes);
    }

    /// Uploads `batches` in order into `kept`, reusing its buffer when it is
    /// large enough.
    fn upload(
        &self,
        kept: &mut Uploaded,
        batches: &[(Batch, &[Vertex])],
        keyed: bool,
    ) -> Result<(), String> {
        let count: usize = batches.iter().map(|(_, vertices)| vertices.len()).sum();
        let stride = if keyed {
            KEYED_VERTEX_BYTES
        } else {
            VERTEX_BYTES
        };
        let bytes = count as u64 * stride;
        if bytes > self.max_buffer {
            return Err(format!(
                "{count} vertices exceed the GPU's {}-byte buffers",
                self.max_buffer
            ));
        }
        let needed = bytes.max(KEYED_VERTEX_BYTES * 2);
        if !kept.buffer.as_ref().is_some_and(|b| b.size() >= needed) {
            let size = (needed + needed / 2).min(self.max_buffer).max(needed);
            kept.buffer = Some(self.device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("ArqStudioCAD renderer segments"),
                size: size.next_multiple_of(wgpu::COPY_BUFFER_ALIGNMENT),
                usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            }));
        }
        let mut data = Vec::with_capacity(bytes as usize);
        kept.batches.clear();
        let mut start = 0;
        for &(batch, vertices) in batches {
            for v in vertices {
                for f in [v.at[0], v.at[1], v.offset[0], v.offset[1], v.along] {
                    data.extend_from_slice(&f.to_ne_bytes());
                }
                data.extend_from_slice(&v.rgba);
                if keyed {
                    data.extend_from_slice(&v.key.to_ne_bytes());
                }
            }
            let end = start + vertices.len() as u32;
            kept.batches.push((batch, start..end));
            start = end;
        }
        if let (Some(buffer), false) = (&kept.buffer, data.is_empty()) {
            self.queue.write_buffer(buffer, 0, &data);
        }
        kept.keyed = keyed;
        Ok(())
    }

    /// The pass into a window's frame, multisampled or not.
    #[allow(clippy::too_many_arguments)]
    fn pass(
        &self,
        encoder: &mut wgpu::CommandEncoder,
        frame: &wgpu::TextureView,
        multisampled: Option<&wgpu::TextureView>,
        keys: Option<&wgpu::TextureView>,
        pipelines: &Pipelines,
        style: Style,
        format: wgpu::TextureFormat,
    ) {
        match multisampled {
            Some(m) => self.pass_into(encoder, m, Some(frame), keys, pipelines, style, format),
            None => self.pass_into(encoder, frame, None, keys, pipelines, style, format),
        }
    }

    /// The drawing, then the overlay over it. With translucent colors the
    /// drawing keeps its run keys in `keys`, and the overlay, which keeps
    /// none, follows in a pass of its own.
    #[allow(clippy::too_many_arguments)]
    fn pass_into(
        &self,
        encoder: &mut wgpu::CommandEncoder,
        view: &wgpu::TextureView,
        resolve_target: Option<&wgpu::TextureView>,
        keys: Option<&wgpu::TextureView>,
        pipelines: &Pipelines,
        style: Style,
        format: wgpu::TextureFormat,
    ) {
        let keys = keys.filter(|_| pipelines.translucent || self.kept.shading);
        let [r, g, b] = style.background.map(|c| f64::from(c) / 255.0);
        let mut load = wgpu::LoadOp::Clear(wgpu::Color { r, g, b, a: 1.0 });
        if self.has_under {
            // The background and the grid in a pass of their own, which
            // keeps no run keys, then the drawing over them.
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("ArqStudioCAD renderer under"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view,
                    depth_slice: None,
                    resolve_target,
                    ops: wgpu::Operations {
                        load,
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
                multiview_mask: None,
            });
            pass.set_bind_group(0, &self.kept.bind_group, &[]);
            self.under.draw(&mut pass, format);
            load = wgpu::LoadOp::Load;
        }
        let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("ArqStudioCAD renderer lines"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view,
                depth_slice: None,
                resolve_target,
                ops: wgpu::Operations {
                    load,
                    store: wgpu::StoreOp::Store,
                },
            })],
            // Cleared to 1, which is no run's key.
            depth_stencil_attachment: keys.map(|view| wgpu::RenderPassDepthStencilAttachment {
                view,
                depth_ops: Some(wgpu::Operations {
                    load: wgpu::LoadOp::Clear(1.0),
                    store: wgpu::StoreOp::Discard,
                }),
                stencil_ops: None,
            }),
            timestamp_writes: None,
            occlusion_query_set: None,
            multiview_mask: None,
        });
        pass.set_bind_group(0, &self.kept.bind_group, &[]);
        self.draw_kept(&self.kept, &mut pass, pipelines, format);
        if keys.is_none() {
            self.overlay.draw(&mut pass, format);
            return;
        }
        drop(pass);
        let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("ArqStudioCAD renderer overlay"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view,
                depth_slice: None,
                resolve_target,
                ops: wgpu::Operations {
                    load: wgpu::LoadOp::Load,
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: None,
            timestamp_writes: None,
            occlusion_query_set: None,
            multiview_mask: None,
        });
        // The overlay's pipelines read the view, as the drawing's do.
        pass.set_bind_group(0, &self.kept.bind_group, &[]);
        self.overlay.draw(&mut pass, format);
    }

    /// What `kept` holds, seen as its own view says.
    fn draw_kept(
        &self,
        kept: &Kept,
        pass: &mut wgpu::RenderPass<'_>,
        pipelines: &Pipelines,
        format: wgpu::TextureFormat,
    ) {
        pass.set_bind_group(0, &kept.bind_group, &[]);
        if kept.shading {
            self.draw_shaded(kept, pass, format);
        } else {
            self.draw_retained(kept, pass, pipelines);
        }
    }

    /// The drawing kept for the wireframe styles: the fills, as the CPU
    /// paints them, under every line; the hatches' outlines and patterns
    /// (ADR 0070 D3); then the lines and the dots.
    fn draw_retained(&self, kept: &Kept, pass: &mut wgpu::RenderPass<'_>, pipelines: &Pipelines) {
        let (under, over) = kept
            .drawing
            .batches
            .split_at(UNDER_PATTERNS.min(kept.drawing.batches.len()));
        self.draw_batches(pass, pipelines, &kept.drawing, under);
        if kept.has_patterns {
            self.draw_batches(pass, pipelines, &kept.patterns, &kept.patterns.batches);
        }
        self.draw_batches(pass, pipelines, &kept.drawing, over);
    }

    /// Draws `batches` of what was uploaded as `kept`.
    fn draw_batches(
        &self,
        pass: &mut wgpu::RenderPass<'_>,
        pipelines: &Pipelines,
        kept: &Uploaded,
        batches: &[(Batch, std::ops::Range<u32>)],
    ) {
        let (Some(buffer), Some((_, last))) = (&kept.buffer, kept.batches.last()) else {
            return;
        };
        if last.end == 0 || batches.iter().all(|(_, range)| range.is_empty()) {
            return;
        }
        let stride = if kept.keyed {
            KEYED_VERTEX_BYTES
        } else {
            VERTEX_BYTES
        };
        pass.set_vertex_buffer(0, buffer.slice(..u64::from(last.end) * stride));
        for (batch, range) in batches {
            // Without multisampling a line leaves out its last pixel (the
            // diamond-exit rule), which the CPU draws: only then the ends
            // of lines and arcs are drawn as pixels too.
            if range.is_empty() || (*batch == Batch::Ends && self.samples != 1) {
                continue;
            }
            pass.set_pipeline(match batch {
                Batch::Triangles => &pipelines.triangles,
                Batch::Tones => match &pipelines.tones {
                    Some(tones) => tones,
                    None => continue,
                },
                Batch::Lines => &pipelines.lines,
                Batch::Dots | Batch::Ends => &pipelines.dots,
            });
            pass.draw(range.clone(), 0..1);
        }
    }

    /// A shaded scene (ADR 0057 D4): opaque faces writing the depth, wide
    /// lines and lines tested against it, then translucent faces blended.
    fn draw_shaded(
        &self,
        kept: &Kept,
        pass: &mut wgpu::RenderPass<'_>,
        format: wgpu::TextureFormat,
    ) {
        let (Some(g), Some(vertices), Some(indices)) =
            (&kept.shaded, &kept.shaded_vertices, &kept.shaded_indices)
        else {
            return;
        };
        let total = g.vertex_count() as u64;
        if total == 0 {
            return;
        }
        pass.set_vertex_buffer(0, vertices.slice(..total * VERTEX_BYTES));
        let pipeline = |kind| {
            self.shaded_pipelines
                .iter()
                .find(|(key, _)| *key == (format, kind))
                .map(|(_, p)| p)
        };
        let all = g.indices.len() as u32;
        if all > 0 {
            pass.set_index_buffer(
                indices.slice(..u64::from(all) * 4),
                wgpu::IndexFormat::Uint32,
            );
        }
        if let (true, Some(p)) = (g.opaque > 0, pipeline(Shaded::Faces)) {
            pass.set_pipeline(p);
            pass.draw_indexed(0..g.opaque, 0, 0..1);
        }
        for (kind, range) in [(Shaded::Wide, &g.wide), (Shaded::Lines, &g.lines)] {
            if let (false, Some(p)) = (range.is_empty(), pipeline(kind)) {
                pass.set_pipeline(p);
                pass.draw(range.clone(), 0..1);
            }
        }
        if let (true, Some(p)) = (all > g.opaque, pipeline(Shaded::Translucent)) {
            pass.set_pipeline(p);
            pass.draw_indexed(g.opaque..all, 0, 0..1);
        }
    }

    /// The shaded pipelines for a target format, made once, when this
    /// frame draws a shaded scene.
    fn shaded_pipelines_for(&mut self, format: wgpu::TextureFormat) {
        if self.kept.shading {
            for kind in [
                Shaded::Faces,
                Shaded::Wide,
                Shaded::Lines,
                Shaded::Translucent,
            ] {
                self.shaded_pipeline(format, kind);
            }
        }
    }

    /// A shaded pipeline for a target format, made once.
    fn shaded_pipeline(
        &mut self,
        format: wgpu::TextureFormat,
        kind: Shaded,
    ) -> wgpu::RenderPipeline {
        let wanted = (format, kind);
        if let Some((_, p)) = self.shaded_pipelines.iter().find(|(key, _)| *key == wanted) {
            return p.clone();
        }
        let attribute = |format, offset, shader_location| wgpu::VertexAttribute {
            format,
            offset,
            shader_location,
        };
        let attributes = [
            attribute(wgpu::VertexFormat::Float32x2, 0, 0),
            attribute(wgpu::VertexFormat::Float32x2, 8, 1),
            attribute(wgpu::VertexFormat::Float32, 16, 2),
            attribute(wgpu::VertexFormat::Unorm8x4, 20, 3),
        ];
        let blend = wgpu::BlendState {
            color: wgpu::BlendComponent {
                src_factor: wgpu::BlendFactor::SrcAlpha,
                dst_factor: wgpu::BlendFactor::OneMinusSrcAlpha,
                operation: wgpu::BlendOperation::Add,
            },
            alpha: wgpu::BlendComponent {
                src_factor: wgpu::BlendFactor::One,
                dst_factor: wgpu::BlendFactor::OneMinusSrcAlpha,
                operation: wgpu::BlendOperation::Add,
            },
        };
        let bias = shaded_bias(kind);
        let (topology, entry, write, compare, blended) = match kind {
            Shaded::Faces => (
                wgpu::PrimitiveTopology::TriangleList,
                "vs_face",
                true,
                wgpu::CompareFunction::Less,
                false,
            ),
            // Lines write the depth, so a translucent face behind one does
            // not veil it (X-Ray).
            Shaded::Wide => (
                wgpu::PrimitiveTopology::TriangleList,
                "vs_line",
                true,
                wgpu::CompareFunction::LessEqual,
                true,
            ),
            Shaded::Lines => (
                wgpu::PrimitiveTopology::LineList,
                "vs_line",
                true,
                wgpu::CompareFunction::LessEqual,
                true,
            ),
            Shaded::Translucent => (
                wgpu::PrimitiveTopology::TriangleList,
                "vs_face",
                false,
                wgpu::CompareFunction::Less,
                true,
            ),
        };
        let pipeline = self
            .device
            .create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some("ArqStudioCAD renderer shaded"),
                layout: Some(&self.pipeline_layout),
                vertex: wgpu::VertexState {
                    module: &self.shaded_shader,
                    entry_point: Some(entry),
                    compilation_options: Default::default(),
                    buffers: &[Some(wgpu::VertexBufferLayout {
                        array_stride: VERTEX_BYTES,
                        step_mode: wgpu::VertexStepMode::Vertex,
                        attributes: &attributes,
                    })],
                },
                primitive: wgpu::PrimitiveState {
                    topology,
                    ..Default::default()
                },
                depth_stencil: Some(wgpu::DepthStencilState {
                    format: KEYS,
                    depth_write_enabled: Some(write),
                    depth_compare: Some(compare),
                    stencil: wgpu::StencilState::default(),
                    bias,
                }),
                multisample: wgpu::MultisampleState {
                    count: self.samples,
                    ..Default::default()
                },
                fragment: Some(wgpu::FragmentState {
                    module: &self.shaded_shader,
                    entry_point: Some("fs_shaded"),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format,
                        blend: blended.then_some(blend),
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                }),
                multiview_mask: None,
                cache: None,
            });
        self.shaded_pipelines.push((wanted, pipeline.clone()));
        pipeline
    }

    /// Uploads what is drawn under the drawing this frame, if anything.
    fn prepare_under(&mut self, under: &Overlay, format: wgpu::TextureFormat) {
        self.has_under = !under.is_empty();
        if self.has_under {
            self.under.prepare(&self.device, &self.queue, under, format);
        }
    }

    /// The pipelines for a target format, blended and keyed or not.
    fn pipelines_for(&mut self, format: wgpu::TextureFormat, translucent: bool) -> Pipelines {
        let painting = if translucent {
            Painting::Keyed
        } else {
            Painting::Opaque
        };
        let triangles = wgpu::PrimitiveTopology::TriangleList;
        let tone = Painting::Tone { keyed: translucent };
        Pipelines {
            triangles: self.pipeline(format, triangles, painting),
            lines: self.pipeline(format, wgpu::PrimitiveTopology::LineList, painting),
            dots: self.pipeline(format, wgpu::PrimitiveTopology::PointList, painting),
            tones: (self.kept.has_patterns && !self.kept.shading)
                .then(|| self.pipeline(format, triangles, tone)),
            translucent,
        }
    }

    /// A pipeline for a target format and topology, made once. A
    /// keyed one blends source-over and draws a fragment only where
    /// the pixel's key is not its own (ADR 0048 D3).
    fn pipeline(
        &mut self,
        format: wgpu::TextureFormat,
        topology: wgpu::PrimitiveTopology,
        painting: Painting,
    ) -> wgpu::RenderPipeline {
        let wanted = (format, topology, painting);
        let translucent = painting.keyed();
        if let Some((_, p)) = self.pipelines.iter().find(|(key, _)| *key == wanted) {
            return p.clone();
        }
        let blend = wgpu::BlendState {
            color: wgpu::BlendComponent {
                src_factor: wgpu::BlendFactor::SrcAlpha,
                dst_factor: wgpu::BlendFactor::OneMinusSrcAlpha,
                operation: wgpu::BlendOperation::Add,
            },
            alpha: wgpu::BlendComponent {
                src_factor: wgpu::BlendFactor::One,
                dst_factor: wgpu::BlendFactor::OneMinusSrcAlpha,
                operation: wgpu::BlendOperation::Add,
            },
        };
        let attribute = |format, offset, shader_location| wgpu::VertexAttribute {
            format,
            offset,
            shader_location,
        };
        // The run key last, read only by the translucent pipelines.
        let attributes = [
            attribute(wgpu::VertexFormat::Float32x2, 0, 0),
            attribute(wgpu::VertexFormat::Float32x2, 8, 1),
            attribute(wgpu::VertexFormat::Float32, 16, 2),
            attribute(wgpu::VertexFormat::Unorm8x4, 20, 3),
            attribute(wgpu::VertexFormat::Uint32, 24, 4),
        ];
        let pipeline = self
            .device
            .create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some("ArqStudioCAD renderer lines"),
                layout: Some(&self.pipeline_layout),
                vertex: wgpu::VertexState {
                    module: &self.shader,
                    entry_point: Some(match (topology, translucent) {
                        (wgpu::PrimitiveTopology::PointList, false) => "vs_end",
                        (wgpu::PrimitiveTopology::PointList, true) => "vs_end_keyed",
                        (_, false) => "vs_main",
                        (_, true) => "vs_keyed",
                    }),
                    compilation_options: Default::default(),
                    buffers: &[Some(wgpu::VertexBufferLayout {
                        array_stride: if translucent {
                            KEYED_VERTEX_BYTES
                        } else {
                            VERTEX_BYTES
                        },
                        step_mode: wgpu::VertexStepMode::Vertex,
                        attributes: if translucent {
                            &attributes[..]
                        } else {
                            &attributes[..4]
                        },
                    })],
                },
                primitive: wgpu::PrimitiveState {
                    topology,
                    ..Default::default()
                },
                depth_stencil: translucent.then(|| wgpu::DepthStencilState {
                    format: KEYS,
                    depth_write_enabled: Some(painting == Painting::Keyed),
                    depth_compare: Some(if painting == Painting::Keyed {
                        wgpu::CompareFunction::NotEqual
                    } else {
                        wgpu::CompareFunction::Always
                    }),
                    stencil: wgpu::StencilState::default(),
                    bias: wgpu::DepthBiasState::default(),
                }),
                multisample: wgpu::MultisampleState {
                    count: self.samples,
                    ..Default::default()
                },
                fragment: Some(wgpu::FragmentState {
                    module: &self.shader,
                    entry_point: Some(if painting == Painting::Keyed {
                        "fs_keyed"
                    } else {
                        "fs_main"
                    }),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format,
                        blend: (painting != Painting::Opaque).then_some(blend),
                        write_mask: wgpu::ColorWrites::ALL,
                    })],
                }),
                multiview_mask: None,
                cache: None,
            });
        self.pipelines.push((wanted, pipeline.clone()));
        pipeline
    }

    fn new_offscreen(&self, width: u32, height: u32) -> Offscreen {
        let resolved = texture(
            &self.device,
            width,
            height,
            1,
            OFFSCREEN,
            wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        );
        let multisampled = (self.samples > 1).then(|| {
            texture(
                &self.device,
                width,
                height,
                self.samples,
                OFFSCREEN,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            )
        });
        let align = wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let row_bytes = (width * 4).div_ceil(align) * align;
        let readback = self.device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("ArqStudioCAD renderer readback"),
            size: u64::from(row_bytes) * u64::from(height),
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });
        Offscreen {
            width,
            height,
            row_bytes,
            resolved,
            multisampled,
            keys: None,
            readback,
        }
    }

    /// The first error wgpu reported since the last check, if any.
    fn check(&self) -> Result<(), String> {
        let mut slot = self
            .errors
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner);
        match slot.take() {
            Some(error) => Err(error),
            None => Ok(()),
        }
    }
}

fn texture(
    device: &wgpu::Device,
    width: u32,
    height: u32,
    samples: u32,
    format: wgpu::TextureFormat,
    usage: wgpu::TextureUsages,
) -> wgpu::Texture {
    device.create_texture(&wgpu::TextureDescriptor {
        label: Some("ArqStudioCAD renderer image"),
        size: wgpu::Extent3d {
            width,
            height,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: samples,
        dimension: wgpu::TextureDimension::D2,
        format,
        usage,
        view_formats: &[],
    })
}

/// `slot` made a buffer of at least `needed` bytes for `usage`, and
/// written to, if it is not one already: half as large again, so a growing
/// scene does not make it anew every time. Whether it was made.
fn sized(
    device: &wgpu::Device,
    slot: &mut Option<wgpu::Buffer>,
    needed: u64,
    max: u64,
    usage: wgpu::BufferUsages,
) -> bool {
    if slot.as_ref().is_some_and(|b| b.size() >= needed) {
        return false;
    }
    let size = (needed + needed / 2).min(max).max(needed);
    *slot = Some(device.create_buffer(&wgpu::BufferDescriptor {
        label: Some("ArqStudioCAD renderer shaded"),
        size: size.next_multiple_of(wgpu::COPY_BUFFER_ALIGNMENT),
        usage: usage | wgpu::BufferUsages::COPY_DST,
        mapped_at_creation: false,
    }));
    true
}

/// Why a card that cannot shade ([`GpuRenderer::shades`]) drew no shaded
/// scene.
pub(crate) const NO_SHADING: &str =
    "this card cannot clamp a depth bias, so the CPU paints the shaded styles";

/// How a shaded pipeline pushes back what it draws: faces, opaque or
/// translucent, by their slope, as the CPU pushes them (no further than
/// [`crate::shade::MAX_SLOPE_BIAS`]), so the edges on them stay whole (ADR
/// 0057 D6) and, translucent, do not veil them (X-Ray); lines not at all.
fn shaded_bias(kind: Shaded) -> wgpu::DepthBiasState {
    match kind {
        Shaded::Faces | Shaded::Translucent => wgpu::DepthBiasState {
            constant: 0,
            slope_scale: crate::shade::FACE_SLOPE_BIAS,
            clamp: crate::shade::MAX_SLOPE_BIAS,
        },
        Shaded::Wide | Shaded::Lines => wgpu::DepthBiasState::default(),
    }
}

#[cfg(test)]
#[path = "gpu_tests.rs"]
pub(crate) mod tests;
