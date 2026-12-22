//! What the GPU draws in the shaded visual styles (ADR 0057 D4): a
//! shaded scene's faces and lines as vertices with a depth, built on the
//! CPU once a scene and a style, drawn through a depth attachment.
//!
//! The vertices are the drawing's ([`Vertex`]), their `along` holding the
//! depth: from 0, nearest, to 1. Their colors are lit already, by the
//! formula the CPU uses ([`lit`]), and interpolated across each triangle,
//! as the CPU interpolates its light (Gouraud).
//!
//! In the shaded styles the depth attachment holds depths, not the run
//! keys of translucent colors (ADR 0048 D3): a translucent face or line is
//! blended where it is seen, and nothing keeps a run from blending a pixel
//! twice where its own strokes cross.

use std::ops::Range;
use std::sync::Arc;

use arq_core::{Faces, Transparency};
use arq_geometry::Bounds2;

use crate::lineweights::{corner_offsets, stroke_pixels};
use crate::parts::{each_part_into, parts_for};
use crate::raster::{POINT_PX, Style, alpha, ink};
#[cfg(test)]
use crate::retained::Vertex;
use crate::shade::{FaceRun, LINE_DEPTH_BIAS_TEXT, Shade, lit, silhouette_shift};

pub(crate) const SHADED_SHADER: &str = r"
struct View {
    center: vec2<f32>,
    size: vec2<f32>,
    scale: f32,
    dash_on: f32,
    dash_period: f32,
    unused: f32,
};
@group(0) @binding(0) var<uniform> view: View;

struct Out {
    @builtin(position) position: vec4<f32>,
    @location(0) color: vec4<f32>,
};

fn placed(at: vec2<f32>, offset: vec2<f32>, depth: f32, color: vec4<f32>) -> Out {
    let d = (at - view.center) * view.scale;
    let px = vec2<f32>(
        d.x + view.size.x * 0.5 + offset.x,
        view.size.y * 0.5 - d.y + offset.y,
    );
    var out: Out;
    out.position = vec4<f32>(
        px.x / view.size.x * 2.0 - 1.0,
        1.0 - px.y / view.size.y * 2.0,
        depth,
        1.0,
    );
    out.color = color;
    return out;
}

@vertex
fn vs_face(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) depth: f32,
    @location(3) color: vec4<f32>,
) -> Out {
    return placed(at, offset, depth, color);
}

// A line a little nearer than it lies, so one on a face is drawn over it,
// as the CPU draws it.
@vertex
fn vs_line(
    @location(0) at: vec2<f32>,
    @location(1) offset: vec2<f32>,
    @location(2) depth: f32,
    @location(3) color: vec4<f32>,
) -> Out {
    return placed(at, offset, max(depth - LINE_DEPTH_BIAS, 0.0), color);
}

@fragment
fn fs_shaded(in: Out) -> @location(0) vec4<f32> {
    return in.color;
}
";

/// The shader's source, its constants filled in.
pub(crate) fn shader_source() -> String {
    SHADED_SHADER.replace("LINE_DEPTH_BIAS", LINE_DEPTH_BIAS_TEXT)
}

/// Bytes per vertex: position, offset, depth and color, as the shaded
/// pipelines read them.
pub(crate) const SHADED_VERTEX_BYTES: usize = 24;

/// What the GPU draws for a shaded scene, in drawing order: opaque faces,
/// wide lines, lines, translucent faces.
///
/// A face's vertex is written once and its triangles drawn by index: a
/// curved solid's vertex is the corner of about six triangles. The
/// indices depend only on the faces, so an orbit, which moves every
/// vertex, keeps them. The buffers are kept from one build to the next.
#[derive(Clone, Debug)]
pub(crate) struct ShadedGeometry {
    /// The scene's revision and the style it was built for.
    pub(crate) revision: u64,
    pub(crate) style: Style,
    /// Where `at` is measured from, in the view's plane.
    pub(crate) origin: (f64, f64),
    /// The vertices, [`SHADED_VERTEX_BYTES`] each, as uploaded: every
    /// face's, run after run, then the wide lines', then the lines'.
    pub(crate) vertices: Vec<u8>,
    /// The faces' triangles, three indices into `vertices` each: the
    /// opaque runs', then the translucent ones'.
    pub(crate) indices: Vec<u32>,
    /// How many of `indices` the opaque faces take.
    pub(crate) opaque: u32,
    /// The wide lines' and the lines' vertices, by their numbers.
    pub(crate) wide: Range<u32>,
    pub(crate) lines: Range<u32>,
    /// The faces the indices were made for, and whether each was opaque.
    topology: Vec<(Arc<Faces>, bool)>,
}

impl ShadedGeometry {
    /// `shade` as the GPU draws it in `style`.
    pub(crate) fn build(shade: &Shade, revision: u64, style: Style) -> ShadedGeometry {
        let mut g = ShadedGeometry {
            revision,
            style,
            origin: (0.0, 0.0),
            vertices: Vec::new(),
            indices: Vec::new(),
            opaque: 0,
            wide: 0..0,
            lines: 0..0,
            topology: Vec::new(),
        };
        g.rebuild(shade, revision, style);
        g
    }

    /// Made again for `shade` in `style`, in the memory it has. Whether
    /// the indices changed: when they did not, they need no upload.
    pub(crate) fn rebuild(&mut self, shade: &Shade, revision: u64, style: Style) -> bool {
        let bounds = shade
            .faces
            .iter()
            .filter_map(|r| r.bounds)
            .chain(shade.lines.iter().filter_map(|r| r.bounds))
            .reduce(Bounds2::union);
        let origin = bounds.map_or((0.0, 0.0), |b| {
            let c = b.center();
            (c.x(), c.y())
        });
        self.revision = revision;
        self.style = style;
        self.origin = origin;
        let opacity = |t| if style.transparency { alpha(t) } else { 255 };
        // The faces' vertices, a run's at a time, split across the cores.
        let face_vertices: usize = shade.faces.iter().map(|r| r.vertices.len()).sum();
        self.vertices.clear();
        self.vertices.resize(face_vertices * SHADED_VERTEX_BYTES, 0);
        let size = |r: &FaceRun| r.vertices.len() * SHADED_VERTEX_BYTES;
        let parts = parts_for(face_vertices);
        each_part_into(
            &shade.faces,
            parts,
            size,
            &mut self.vertices,
            |runs, out| {
                let mut out = out.as_chunks_mut::<SHADED_VERTEX_BYTES>().0.iter_mut();
                for run in runs {
                    // Hidden: faces in the background's own color.
                    let rgb = if shade.hidden {
                        style.background
                    } else {
                        ink(run.color, style.background)
                    };
                    let a = opacity(run.transparency);
                    for (v, bytes) in run.vertices.iter().zip(&mut out) {
                        let [r, g, b] = lit(rgb, v.light).map(|c| (c + 0.5) as u8);
                        write(bytes, at(origin, v.at), [0.0, 0.0], v.depth, [r, g, b, a]);
                    }
                }
            },
        );
        let changed = self.index(shade, opacity);
        // The lines, after the faces.
        let push = |vertices: &mut Vec<u8>, p: (f64, f64), depth, offset, rgba| {
            let start = vertices.len();
            vertices.resize(start + SHADED_VERTEX_BYTES, 0);
            write(&mut vertices[start..], at(origin, p), offset, depth, rgba);
        };
        let count = |vertices: &Vec<u8>| (vertices.len() / SHADED_VERTEX_BYTES) as u32;
        let wide_start = count(&self.vertices);
        let mut thin = Vec::new();
        for run in &shade.lines {
            let [r, gg, b] = ink(run.color, style.background);
            let rgba = [r, gg, b, opacity(run.transparency)];
            let px = stroke_pixels(style.lineweights, run.lineweight);
            // A silhouette out of its outline, as the CPU draws it; the
            // screen's y runs down.
            let shift = run.outward.map_or([0.0, 0.0], |(x, y)| {
                let by = silhouette_shift(px);
                [(x * by) as f32, (-y * by) as f32]
            });
            let moved = |o: [f32; 2]| [o[0] + shift[0], o[1] + shift[1]];
            if let [v] = run.points[..] {
                // A point: a small cross, as the CPU draws it.
                let d = POINT_PX as f32;
                for (o, q) in [([-d, 0.0], [d, 0.0]), ([0.0, -d], [0.0, d])] {
                    thin.push((v.at, v.depth, o, rgba));
                    thin.push((v.at, v.depth, q, rgba));
                }
                continue;
            }
            for w in run.points.windows(2) {
                let (a, b) = (&w[0], &w[1]);
                if px <= 1 {
                    thin.push((a.at, a.depth, shift, rgba));
                    thin.push((b.at, b.depth, shift, rgba));
                    continue;
                }
                // Screen y runs down.
                let direction = (b.at.0 - a.at.0, a.at.1 - b.at.1);
                let [s0, s1, e0, e1] = corner_offsets(direction, px as f32);
                let corners = [(a, s0), (a, s1), (b, e0), (b, e1)];
                for k in [0, 1, 2, 0, 2, 3] {
                    let (v, offset) = corners[k];
                    push(&mut self.vertices, v.at, v.depth, moved(offset), rgba);
                }
            }
        }
        let lines_start = count(&self.vertices);
        for (p, depth, offset, rgba) in thin {
            push(&mut self.vertices, p, depth, offset, rgba);
        }
        self.wide = wide_start..lines_start;
        self.lines = lines_start..count(&self.vertices);
        changed
    }

    /// The faces' indices made again if the faces changed. Whether they
    /// did.
    fn index(&mut self, shade: &Shade, opacity: impl Fn(Transparency) -> u8) -> bool {
        let same = self.topology.len() == shade.faces.len()
            && self
                .topology
                .iter()
                .zip(&shade.faces)
                .all(|((faces, opaque), run)| {
                    Arc::ptr_eq(faces, &run.faces) && *opaque == (opacity(run.transparency) == 255)
                });
        if same {
            return false;
        }
        self.topology.clear();
        self.topology.extend(
            shade
                .faces
                .iter()
                .map(|r| (Arc::clone(&r.faces), opacity(r.transparency) == 255)),
        );
        let mut first = Vec::with_capacity(shade.faces.len());
        let mut base = 0u32;
        for run in &shade.faces {
            first.push(base);
            base += run.vertices.len() as u32;
        }
        self.indices.clear();
        for opaque in [true, false] {
            for ((faces, o), base) in self.topology.iter().zip(&first) {
                if *o == opaque {
                    self.indices
                        .extend(faces.triangles.iter().flat_map(|t| t.map(|i| base + i)));
                }
            }
            if opaque {
                self.opaque = self.indices.len() as u32;
            }
        }
        true
    }

    /// Whether it still draws `revision` in `style`.
    pub(crate) fn serves(&self, revision: u64, style: Style) -> bool {
        self.revision == revision && self.style == style
    }

    /// How many vertices it has.
    pub(crate) fn vertex_count(&self) -> usize {
        self.vertices.len() / SHADED_VERTEX_BYTES
    }

    /// Vertex `i`, read back: for tests.
    #[cfg(test)]
    pub(crate) fn vertex(&self, i: usize) -> Vertex {
        let b = &self.vertices[i * SHADED_VERTEX_BYTES..(i + 1) * SHADED_VERTEX_BYTES];
        let f = |k: usize| f32::from_ne_bytes([b[k], b[k + 1], b[k + 2], b[k + 3]]);
        Vertex {
            at: [f(0), f(4)],
            offset: [f(8), f(12)],
            along: f(16),
            rgba: [b[20], b[21], b[22], b[23]],
            key: 0,
        }
    }
}

/// `p` measured from `origin`, as the GPU reads it.
fn at(origin: (f64, f64), p: (f64, f64)) -> [f32; 2] {
    [(p.0 - origin.0) as f32, (p.1 - origin.1) as f32]
}

/// One vertex written into `bytes`, as the shaded pipelines read it.
fn write(bytes: &mut [u8], at: [f32; 2], offset: [f32; 2], depth: f32, rgba: [u8; 4]) {
    for (k, f) in [at[0], at[1], offset[0], offset[1], depth]
        .into_iter()
        .enumerate()
    {
        bytes[k * 4..k * 4 + 4].copy_from_slice(&f.to_ne_bytes());
    }
    bytes[20..24].copy_from_slice(&rgba);
}

#[cfg(test)]
#[path = "gpu_shade_tests.rs"]
mod tests;
