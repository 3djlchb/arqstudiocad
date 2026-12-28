//! The viewports of a sheet that are no rectangles, on the GPU (ADR 0072
//! D10): what each shows is painted apart, on nothing, and then laid on the
//! sheet inside its outline only. A target of their own costs nothing to a
//! sheet without them.

const SHADER: &str = r"
@group(0) @binding(0) var picture: texture_2d<f32>;

@vertex
fn vs_cut(@location(0) at: vec2<f32>) -> @builtin(position) vec4<f32> {
    return vec4<f32>(at, 0.0, 1.0);
}

// Each pixel its own texel: the picture is as large as the target.
@fragment
fn fs_cut(@builtin(position) at: vec4<f32>) -> @location(0) vec4<f32> {
    return textureLoad(picture, vec2<i32>(at.xy), 0);
}
";
/// Bytes per vertex: its place on the target, from -1 to 1.
const VERTEX_BYTES: u64 = 8;

/// Cuts pictures out.
pub(crate) struct Cutter {
    shader: wgpu::ShaderModule,
    layout: wgpu::BindGroupLayout,
    pipeline_layout: wgpu::PipelineLayout,
    samples: u32,
    /// By target format.
    pipelines: Vec<(wgpu::TextureFormat, wgpu::RenderPipeline)>,
    target: Option<Target>,
    vertices: Option<wgpu::Buffer>,
}

/// Where a viewport is painted before it is cut out: one after another.
struct Target {
    size: (u32, u32),
    format: wgpu::TextureFormat,
    view: wgpu::TextureView,
    multisampled: Option<wgpu::TextureView>,
    bind_group: wgpu::BindGroup,
}

impl Cutter {
    pub(crate) fn new(device: &wgpu::Device, samples: u32) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("ArqStudioCAD cut viewport"),
            source: wgpu::ShaderSource::Wgsl(SHADER.into()),
        });
        let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("ArqStudioCAD cut viewport"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::FRAGMENT,
                ty: wgpu::BindingType::Texture {
                    sample_type: wgpu::TextureSampleType::Float { filterable: false },
                    view_dimension: wgpu::TextureViewDimension::D2,
                    multisampled: false,
                },
                count: None,
            }],
        });
        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("ArqStudioCAD cut viewport"),
            bind_group_layouts: &[Some(&layout)],
            immediate_size: 0,
        });
        Self {
            shader,
            layout,
            pipeline_layout,
            samples,
            pipelines: Vec::new(),
            target: None,
            vertices: None,
        }
    }

    /// Makes what a picture of `size` in `format` needs, and uploads the
    /// triangles of every outline of it, in pixels: each one's range of
    /// vertices, to draw it with.
    pub(crate) fn prepare(
        &mut self,
        device: &wgpu::Device,
        queue: &wgpu::Queue,
        format: wgpu::TextureFormat,
        size: (u32, u32),
        outlines: &[&[[[f32; 2]; 3]]],
    ) -> Vec<std::ops::Range<u32>> {
        if outlines.is_empty() {
            return Vec::new();
        }
        self.make_target(device, format, size);
        self.make_pipeline(device, format);
        let mut data = Vec::new();
        let mut ranges = Vec::with_capacity(outlines.len());
        let mut end = 0;
        for triangles in outlines {
            let start = end;
            for [x, y] in triangles.iter().flatten() {
                let x = x / size.0 as f32 * 2.0 - 1.0;
                let y = 1.0 - y / size.1 as f32 * 2.0;
                data.extend_from_slice(&x.to_ne_bytes());
                data.extend_from_slice(&y.to_ne_bytes());
                end += 1;
            }
            ranges.push(start..end);
        }
        let needed = (data.len() as u64).max(VERTEX_BYTES * 3);
        if !self.vertices.as_ref().is_some_and(|b| b.size() >= needed) {
            self.vertices = Some(device.create_buffer(&wgpu::BufferDescriptor {
                label: Some("ArqStudioCAD cut viewport"),
                size: (needed + needed / 2).next_multiple_of(wgpu::COPY_BUFFER_ALIGNMENT),
                usage: wgpu::BufferUsages::VERTEX | wgpu::BufferUsages::COPY_DST,
                mapped_at_creation: false,
            }));
        }
        if let (Some(buffer), false) = (&self.vertices, data.is_empty()) {
            queue.write_buffer(buffer, 0, &data);
        }
        ranges
    }

    fn make_target(
        &mut self,
        device: &wgpu::Device,
        format: wgpu::TextureFormat,
        size: (u32, u32),
    ) {
        if self
            .target
            .as_ref()
            .is_some_and(|t| (t.size, t.format) == (size, format))
        {
            return;
        }
        let texture = |samples, usage| {
            device
                .create_texture(&wgpu::TextureDescriptor {
                    label: Some("ArqStudioCAD cut viewport"),
                    size: wgpu::Extent3d {
                        width: size.0,
                        height: size.1,
                        depth_or_array_layers: 1,
                    },
                    mip_level_count: 1,
                    sample_count: samples,
                    dimension: wgpu::TextureDimension::D2,
                    format,
                    usage,
                    view_formats: &[],
                })
                .create_view(&Default::default())
        };
        let drawn = wgpu::TextureUsages::RENDER_ATTACHMENT;
        let view = texture(1, drawn | wgpu::TextureUsages::TEXTURE_BINDING);
        let bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("ArqStudioCAD cut viewport"),
            layout: &self.layout,
            entries: &[wgpu::BindGroupEntry {
                binding: 0,
                resource: wgpu::BindingResource::TextureView(&view),
            }],
        });
        self.target = Some(Target {
            size,
            format,
            view,
            multisampled: (self.samples > 1).then(|| texture(self.samples, drawn)),
            bind_group,
        });
    }

    fn make_pipeline(&mut self, device: &wgpu::Device, format: wgpu::TextureFormat) {
        if self.pipelines.iter().any(|(f, _)| *f == format) {
            return;
        }
        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("ArqStudioCAD cut viewport"),
            layout: Some(&self.pipeline_layout),
            vertex: wgpu::VertexState {
                module: &self.shader,
                entry_point: Some("vs_cut"),
                compilation_options: Default::default(),
                buffers: &[Some(wgpu::VertexBufferLayout {
                    array_stride: VERTEX_BYTES,
                    step_mode: wgpu::VertexStepMode::Vertex,
                    attributes: &[wgpu::VertexAttribute {
                        format: wgpu::VertexFormat::Float32x2,
                        offset: 0,
                        shader_location: 0,
                    }],
                })],
            },
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: None,
            multisample: wgpu::MultisampleState {
                count: self.samples,
                ..Default::default()
            },
            fragment: Some(wgpu::FragmentState {
                module: &self.shader,
                entry_point: Some("fs_cut"),
                compilation_options: Default::default(),
                // What was painted on nothing has its colors premultiplied.
                targets: &[Some(wgpu::ColorTargetState {
                    format,
                    blend: Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            multiview_mask: None,
            cache: None,
        });
        self.pipelines.push((format, pipeline));
    }

    /// Where to paint what is cut out next, and what to resolve it into.
    pub(crate) fn target(&self) -> Option<(&wgpu::TextureView, Option<&wgpu::TextureView>)> {
        let target = self.target.as_ref()?;
        Some(match &target.multisampled {
            Some(m) => (m, Some(&target.view)),
            None => (&target.view, None),
        })
    }

    /// Lays what was painted there on the pass, inside the triangles
    /// `range` of what was prepared.
    pub(crate) fn draw(
        &self,
        pass: &mut wgpu::RenderPass<'_>,
        format: wgpu::TextureFormat,
        range: std::ops::Range<u32>,
    ) {
        let pipeline = self.pipelines.iter().find(|(f, _)| *f == format);
        let (Some((_, pipeline)), Some(target), Some(vertices)) =
            (pipeline, &self.target, &self.vertices)
        else {
            return;
        };
        if range.is_empty() {
            return;
        }
        pass.set_pipeline(pipeline);
        pass.set_bind_group(0, &target.bind_group, &[]);
        pass.set_vertex_buffer(0, vertices.slice(..u64::from(range.end) * VERTEX_BYTES));
        pass.draw(range, 0..1);
    }
}
