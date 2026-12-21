//! The CPU's image shown by the GPU (ADR 0064 D1): where the CPU shades
//! faster than the card, the viewport keeps presenting with the GPU, which
//! draws the CPU's picture as it came, pixel for pixel, and its overlay
//! over it.

use crate::raster::Image;

const SHADER: &str = r"
@group(0) @binding(0) var picture: texture_2d<f32>;

// One triangle covering the target: its corners at (-1,-1), (3,-1), (-1,3).
@vertex
fn vs_image(@builtin(vertex_index) i: u32) -> @builtin(position) vec4<f32> {
    let x = f32((i << 1u) & 2u) * 2.0 - 1.0;
    let y = f32(i & 2u) * 2.0 - 1.0;
    return vec4<f32>(x, y, 0.0, 1.0);
}

// Each pixel its own texel, unfiltered: the CPU's pixels as they are.
@fragment
fn fs_image(@builtin(position) at: vec4<f32>) -> @location(0) vec4<f32> {
    return textureLoad(picture, vec2<i32>(at.xy), 0);
}
";

/// The CPU's picture on the card, and what draws it.
pub(crate) struct ImageLayer {
    shader: wgpu::ShaderModule,
    layout: wgpu::BindGroupLayout,
    pipeline_layout: wgpu::PipelineLayout,
    samples: u32,
    /// By target format.
    pipelines: Vec<(wgpu::TextureFormat, wgpu::RenderPipeline)>,
    /// The picture uploaded: its texture, its size and how it is bound.
    picture: Option<(wgpu::Texture, (u32, u32), wgpu::BindGroup)>,
    uploads: u64,
}

impl ImageLayer {
    pub(crate) fn new(device: &wgpu::Device, samples: u32) -> Self {
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("ArqStudioCAD CPU image"),
            source: wgpu::ShaderSource::Wgsl(SHADER.into()),
        });
        let layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("ArqStudioCAD CPU image"),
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
            label: Some("ArqStudioCAD CPU image"),
            bind_group_layouts: &[Some(&layout)],
            immediate_size: 0,
        });
        Self {
            shader,
            layout,
            pipeline_layout,
            samples,
            pipelines: Vec::new(),
            picture: None,
            uploads: 0,
        }
    }

    /// Whether a picture of `size` is on the card, to draw again as it is.
    pub(crate) fn holds(&self, size: (u32, u32)) -> bool {
        self.picture.as_ref().is_some_and(|(_, s, _)| *s == size)
    }

    /// How many pictures were uploaded: each changed frame is one.
    pub(crate) fn uploads(&self) -> u64 {
        self.uploads
    }

    /// Puts `image` on the card, in the texture it has when the size is
    /// the same.
    pub(crate) fn upload(&mut self, device: &wgpu::Device, queue: &wgpu::Queue, image: &Image) {
        let size = (image.width, image.height);
        if !self.holds(size) {
            let texture = device.create_texture(&wgpu::TextureDescriptor {
                label: Some("ArqStudioCAD CPU image"),
                size: extent(size),
                mip_level_count: 1,
                sample_count: 1,
                dimension: wgpu::TextureDimension::D2,
                format: wgpu::TextureFormat::Rgba8Unorm,
                usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
                view_formats: &[],
            });
            let view = texture.create_view(&Default::default());
            let bind_group = device.create_bind_group(&wgpu::BindGroupDescriptor {
                label: Some("ArqStudioCAD CPU image"),
                layout: &self.layout,
                entries: &[wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::TextureView(&view),
                }],
            });
            self.picture = Some((texture, size, bind_group));
        }
        let Some((texture, _, _)) = &self.picture else {
            unreachable!("made just above");
        };
        queue.write_texture(
            texture.as_image_copy(),
            &image.pixels,
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(image.width * 4),
                rows_per_image: Some(image.height),
            },
            extent(size),
        );
        self.uploads += 1;
    }

    /// Makes the pipeline for `format`, once.
    pub(crate) fn prepare(&mut self, device: &wgpu::Device, format: wgpu::TextureFormat) {
        if self.pipelines.iter().any(|(f, _)| *f == format) {
            return;
        }
        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("ArqStudioCAD CPU image"),
            layout: Some(&self.pipeline_layout),
            vertex: wgpu::VertexState {
                module: &self.shader,
                entry_point: Some("vs_image"),
                compilation_options: Default::default(),
                buffers: &[],
            },
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: None,
            multisample: wgpu::MultisampleState {
                count: self.samples,
                ..Default::default()
            },
            fragment: Some(wgpu::FragmentState {
                module: &self.shader,
                entry_point: Some("fs_image"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            multiview_mask: None,
            cache: None,
        });
        self.pipelines.push((format, pipeline));
    }

    /// Draws the picture over the whole target; nothing when there is none.
    /// The pipeline for `format` must be prepared.
    pub(crate) fn draw(&self, pass: &mut wgpu::RenderPass<'_>, format: wgpu::TextureFormat) {
        let Some((_, _, bind_group)) = &self.picture else {
            return;
        };
        let Some((_, pipeline)) = self.pipelines.iter().find(|(f, _)| *f == format) else {
            return;
        };
        pass.set_pipeline(pipeline);
        pass.set_bind_group(0, bind_group, &[]);
        pass.draw(0..3, 0..1);
    }
}

fn extent((width, height): (u32, u32)) -> wgpu::Extent3d {
    wgpu::Extent3d {
        width,
        height,
        depth_or_array_layers: 1,
    }
}
