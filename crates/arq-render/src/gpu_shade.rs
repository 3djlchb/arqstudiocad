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

use arq_geometry::Bounds2;

use crate::lineweights::{corner_offsets, stroke_pixels};
use crate::raster::{POINT_PX, Style, alpha, ink};
use crate::retained::Vertex;
use crate::shade::{LINE_DEPTH_BIAS_TEXT, Shade, lit};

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

/// What the GPU draws for a shaded scene, in drawing order: opaque faces,
/// wide lines, lines, translucent faces.
#[derive(Clone, Debug)]
pub(crate) struct ShadedGeometry {
    /// The scene's revision and the style it was built for.
    pub(crate) revision: u64,
    pub(crate) style: Style,
    /// Where `at` is measured from, in the view's plane.
    pub(crate) origin: (f64, f64),
    pub(crate) faces: Vec<Vertex>,
    pub(crate) wide: Vec<Vertex>,
    pub(crate) lines: Vec<Vertex>,
    pub(crate) translucent: Vec<Vertex>,
}

impl ShadedGeometry {
    /// `shade` as the GPU draws it in `style`.
    pub(crate) fn build(shade: &Shade, revision: u64, style: Style) -> ShadedGeometry {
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
        let at = |p: (f64, f64)| [(p.0 - origin.0) as f32, (p.1 - origin.1) as f32];
        let opacity = |t| if style.transparency { alpha(t) } else { 255 };
        let mut g = ShadedGeometry {
            revision,
            style,
            origin,
            faces: Vec::new(),
            wide: Vec::new(),
            lines: Vec::new(),
            translucent: Vec::new(),
        };
        for run in &shade.faces {
            let rgb = ink(run.color, style.background);
            let a = opacity(run.transparency);
            let out = if a == 255 {
                &mut g.faces
            } else {
                &mut g.translucent
            };
            for t in &run.faces.triangles {
                for &i in t {
                    let v = &run.vertices[i as usize];
                    let [r, gg, b] = lit(rgb, v.light).map(|c| c.round() as u8);
                    out.push(Vertex {
                        at: at(v.at),
                        offset: [0.0, 0.0],
                        along: v.depth,
                        rgba: [r, gg, b, a],
                        key: 0,
                    });
                }
            }
        }
        for run in &shade.lines {
            let [r, gg, b] = ink(run.color, style.background);
            let rgba = [r, gg, b, opacity(run.transparency)];
            let px = stroke_pixels(style.lineweights, run.lineweight);
            let vertex = |p: (f64, f64), depth: f32, offset: [f32; 2]| Vertex {
                at: at(p),
                offset,
                along: depth,
                rgba,
                key: 0,
            };
            if let [v] = run.points[..] {
                // A point: a small cross, as the CPU draws it.
                let d = POINT_PX as f32;
                for (o, q) in [([-d, 0.0], [d, 0.0]), ([0.0, -d], [0.0, d])] {
                    g.lines.push(vertex(v.at, v.depth, o));
                    g.lines.push(vertex(v.at, v.depth, q));
                }
                continue;
            }
            for w in run.points.windows(2) {
                let (a, b) = (&w[0], &w[1]);
                if px <= 1 {
                    g.lines.push(vertex(a.at, a.depth, [0.0, 0.0]));
                    g.lines.push(vertex(b.at, b.depth, [0.0, 0.0]));
                    continue;
                }
                // Screen y runs down.
                let direction = (b.at.0 - a.at.0, a.at.1 - b.at.1);
                let [s0, s1, e0, e1] = corner_offsets(direction, px as f32);
                let corners = [
                    vertex(a.at, a.depth, s0),
                    vertex(a.at, a.depth, s1),
                    vertex(b.at, b.depth, e0),
                    vertex(b.at, b.depth, e1),
                ];
                for k in [0, 1, 2, 0, 2, 3] {
                    g.wide.push(corners[k]);
                }
            }
        }
        g
    }

    /// Whether it still draws `revision` in `style`.
    pub(crate) fn serves(&self, revision: u64, style: Style) -> bool {
        self.revision == revision && self.style == style
    }
}

#[cfg(test)]
#[path = "gpu_shade_tests.rs"]
mod tests;
