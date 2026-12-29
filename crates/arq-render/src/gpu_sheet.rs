//! A layout's sheet drawn by the GPU (ADR 0072 D10): its paper, every
//! viewport on it and the paper's objects, in one frame of one window.
//!
//! Each viewport keeps its own geometry on the card, as the drawing's only
//! view does, so panning and zooming the sheet change uniforms alone. Each
//! is painted in its part of the picture, in one pass with those it is not
//! over: one with translucent colors or shaded faces needs the depth cleared
//! where it is.

use super::{GpuRenderer, KEYS, Kept, OFFSCREEN, Pipelines, texture};
use crate::overlay::Overlay;
use crate::raster::Image;
use crate::sheet::{SheetFrame, SheetLayer};

/// What a frame of a sheet draws with, worked out before it is encoded.
struct Prepared {
    /// Of each viewport, in the frame's order.
    windows: Vec<Pipelines>,
    /// The vertices each one is cut out with, if it is.
    cuts: Vec<Option<std::ops::Range<u32>>>,
    paper: Pipelines,
    /// Whether some pass needs a depth.
    depth: bool,
}

/// The target of a frame.
struct Target<'a> {
    view: &'a wgpu::TextureView,
    resolve: Option<&'a wgpu::TextureView>,
    keys: Option<&'a wgpu::TextureView>,
    format: wgpu::TextureFormat,
}

impl GpuRenderer {
    /// Draws a sheet into the window, sized to its camera, with `overlay`
    /// over it. A frame the window cannot take now is skipped. An error
    /// means the GPU cannot draw it; the caller draws on the CPU instead.
    pub fn present_sheet(
        &mut self,
        frame: &SheetFrame<'_>,
        overlay: &Overlay,
    ) -> Result<(), String> {
        let (width, height) = frame.paper.camera.size();
        let Some((picture, format)) = self.acquire(width, height)? else {
            return Ok(());
        };
        let prepared = self.prepare_sheet(frame, overlay, format)?;
        let Some(window) = self.window.as_mut() else {
            unreachable!("acquired just above");
        };
        if prepared.depth && window.keys.is_none() {
            window.keys = Some(texture(
                &self.device,
                width,
                height,
                self.samples,
                KEYS,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            ));
        }
        let shown = picture.texture.create_view(&Default::default());
        let of = |t: &Option<wgpu::Texture>| t.as_ref().map(|t| t.create_view(&Default::default()));
        let (multisampled, keys) = (of(&window.multisampled), of(&window.keys));
        let (view, resolve) = match &multisampled {
            Some(m) => (m, Some(&shown)),
            None => (&shown, None),
        };
        let target = Target {
            view,
            resolve,
            keys: keys.as_ref(),
            format,
        };
        let mut encoder = self.device.create_command_encoder(&Default::default());
        self.draw_sheet(&mut encoder, frame, &prepared, &target);
        self.queue.submit([encoder.finish()]);
        self.queue.present(picture);
        self.check()
    }

    /// Paints a sheet into an image, like [`crate::render_sheet`], with
    /// `overlay` over it: the GPU's drawing, checked against the CPU's.
    pub fn render_sheet(
        &mut self,
        frame: &SheetFrame<'_>,
        overlay: &Overlay,
    ) -> Result<Image, String> {
        let (width, height) = frame.paper.camera.size();
        let prepared = self.prepare_sheet(frame, overlay, OFFSCREEN)?;
        if !self
            .offscreen
            .as_ref()
            .is_some_and(|t| (t.width, t.height) == (width, height))
        {
            self.offscreen = Some(self.new_offscreen(width, height));
        }
        let Some(target) = self.offscreen.as_mut() else {
            unreachable!("made just above");
        };
        if prepared.depth && target.keys.is_none() {
            target.keys = Some(texture(
                &self.device,
                width,
                height,
                self.samples,
                KEYS,
                wgpu::TextureUsages::RENDER_ATTACHMENT,
            ));
        }
        let of = |t: &Option<wgpu::Texture>| t.as_ref().map(|t| t.create_view(&Default::default()));
        let resolved = target.resolved.create_view(&Default::default());
        let (multisampled, keys) = (of(&target.multisampled), of(&target.keys));
        let (view, resolve) = match &multisampled {
            Some(m) => (m, Some(&resolved)),
            None => (&resolved, None),
        };
        let target = Target {
            view,
            resolve,
            keys: keys.as_ref(),
            format: OFFSCREEN,
        };
        let mut encoder = self.device.create_command_encoder(&Default::default());
        self.draw_sheet(&mut encoder, frame, &prepared, &target);
        self.read_back(encoder, width, height)
    }

    /// Builds and uploads what is kept no longer serves, sets every camera
    /// and makes the pipelines the frame is drawn with.
    fn prepare_sheet(
        &mut self,
        frame: &SheetFrame<'_>,
        overlay: &Overlay,
        format: wgpu::TextureFormat,
    ) -> Result<Prepared, String> {
        // What a viewport that is no more kept is let go.
        self.windows.retain(|(id, _)| frame.ids.contains(id));
        let mut depth = false;
        let mut windows = Vec::with_capacity(frame.windows.len());
        for layer in &frame.windows {
            if !self.windows.iter().any(|(id, _)| *id == layer.id) {
                let kept = Kept::new(&self.device, &self.view_layout);
                self.windows.push((layer.id, kept));
            }
            let Some(place) = self.windows.iter().position(|(id, _)| *id == layer.id) else {
                unreachable!("added just above");
            };
            // Prepared as the only view is, in its place.
            std::mem::swap(&mut self.kept, &mut self.windows[place].1);
            let prepared = self.prepare_layer(layer, format);
            depth |= self.kept.depth();
            std::mem::swap(&mut self.kept, &mut self.windows[place].1);
            windows.push(prepared?);
        }
        let paper = self.prepare_layer(&frame.paper, format)?;
        depth |= self.kept.depth();
        let outlines: Vec<_> = frame
            .windows
            .iter()
            .filter_map(|l| l.cut.as_ref())
            .map(|cut| cut.triangles.as_slice())
            .collect();
        let size = frame.paper.camera.size();
        let mut ranges = self
            .cutter
            .prepare(&self.device, &self.queue, format, size, &outlines)
            .into_iter();
        let cuts = frame
            .windows
            .iter()
            .map(|l| l.cut.as_ref().and_then(|_| ranges.next()))
            .collect();
        self.overlay
            .prepare(&self.device, &self.queue, overlay, format);
        let under = Overlay {
            items: frame.under.clone(),
            labels: Vec::new(),
            ratio: frame.ratio,
        };
        self.prepare_under(&under, format);
        Ok(Prepared {
            windows,
            cuts,
            paper,
            depth,
        })
    }

    fn prepare_layer(
        &mut self,
        layer: &SheetLayer<'_>,
        format: wgpu::TextureFormat,
    ) -> Result<Pipelines, String> {
        self.prepare(layer.scene, &layer.camera, layer.style)?;
        let pipelines = self.pipelines_for(format, self.kept.translucent());
        self.shaded_pipelines_for(format);
        Ok(pipelines)
    }

    /// The whole frame: what is under it, each viewport, the paper's
    /// objects and the overlay.
    fn draw_sheet(
        &self,
        encoder: &mut wgpu::CommandEncoder,
        frame: &SheetFrame<'_>,
        prepared: &Prepared,
        target: &Target<'_>,
    ) {
        let [r, g, b] = frame.background.map(|c| f64::from(c) / 255.0);
        let clear = wgpu::LoadOp::Clear(wgpu::Color { r, g, b, a: 1.0 });
        {
            let mut pass = begin(encoder, target.view, None, clear, None);
            if self.has_under {
                pass.set_bind_group(0, &self.kept.bind_group, &[]);
                self.under.draw(&mut pass, target.format);
            }
        }
        let load = wgpu::LoadOp::Load;
        let mut drawn = 0;
        for run in frame.runs_apart() {
            let windows = drawn..drawn + run.len();
            drawn = windows.end;
            self.draw_run(encoder, frame, prepared, target, windows);
        }
        // The paper's own, and over it the overlay, which keeps no depth.
        let keys = target.keys.filter(|_| self.kept.depth());
        if keys.is_some() {
            let mut pass = begin(encoder, target.view, None, load, keys);
            self.draw_kept(&self.kept, &mut pass, &prepared.paper, target.format);
        }
        let mut pass = begin(encoder, target.view, target.resolve, load, None);
        if keys.is_none() {
            self.draw_kept(&self.kept, &mut pass, &prepared.paper, target.format);
        }
        pass.set_bind_group(0, &self.kept.bind_group, &[]);
        self.overlay.draw(&mut pass, target.format);
    }

    /// Viewports none of which is over another, in as few passes as they
    /// need: those with a depth apart from those without, and those cut out
    /// first on nothing and then onto the sheet. A pass of its own for each
    /// one cut out cleared and resolved the whole picture every time: 74 ms
    /// a frame with 200 (reference machine, 2026-12-27).
    fn draw_run(
        &self,
        encoder: &mut wgpu::CommandEncoder,
        frame: &SheetFrame<'_>,
        prepared: &Prepared,
        target: &Target<'_>,
        run: std::ops::Range<usize>,
    ) {
        let load = wgpu::LoadOp::Load;
        let windows: Vec<_> = run
            .filter_map(|i| {
                let layer = &frame.windows[i];
                let (_, kept) = self.windows.iter().find(|(id, _)| *id == layer.id)?;
                Some((layer, kept, &prepared.windows[i], &prepared.cuts[i]))
            })
            .collect();
        for (deep, is_cut) in [(false, false), (true, false), (false, true), (true, true)] {
            let mut some = windows
                .iter()
                .filter(|(_, kept, _, cut)| (kept.depth(), cut.is_some()) == (deep, is_cut))
                .peekable();
            if some.peek().is_none() {
                continue;
            }
            let keys = target.keys.filter(|_| deep);
            let apart = self.cutter.target().filter(|_| is_cut);
            let mut pass = match apart {
                Some((view, resolve)) => {
                    let nothing = wgpu::LoadOp::Clear(wgpu::Color::TRANSPARENT);
                    begin(encoder, view, resolve, nothing, keys)
                }
                None => begin(encoder, target.view, None, load, keys),
            };
            for (layer, kept, pipelines, _) in some.clone() {
                let (x, y) = layer.at;
                let (width, height) = layer.camera.size();
                pass.set_viewport(x as f32, y as f32, width as f32, height as f32, 0.0, 1.0);
                pass.set_scissor_rect(x, y, width, height);
                self.draw_kept(kept, &mut pass, pipelines, target.format);
            }
            drop(pass);
            if apart.is_none() {
                continue;
            }
            let mut pass = begin(encoder, target.view, None, load, None);
            for (layer, _, _, cut) in some {
                let (x, y) = layer.at;
                let (width, height) = layer.camera.size();
                pass.set_scissor_rect(x, y, width, height);
                if let Some(range) = cut {
                    self.cutter.draw(&mut pass, target.format, range.clone());
                }
            }
        }
    }
}

fn begin<'e>(
    encoder: &'e mut wgpu::CommandEncoder,
    view: &wgpu::TextureView,
    resolve_target: Option<&wgpu::TextureView>,
    load: wgpu::LoadOp<wgpu::Color>,
    keys: Option<&wgpu::TextureView>,
) -> wgpu::RenderPass<'e> {
    encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
        label: Some("ArqStudioCAD sheet"),
        color_attachments: &[Some(wgpu::RenderPassColorAttachment {
            view,
            depth_slice: None,
            resolve_target,
            ops: wgpu::Operations {
                load,
                store: wgpu::StoreOp::Store,
            },
        })],
        // Cleared to 1, which is no run's key and the farthest depth.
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
    })
}

#[cfg(test)]
#[path = "gpu_sheet_tests.rs"]
mod tests;
