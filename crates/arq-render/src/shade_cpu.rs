//! The CPU's shaded pass (ADR 0057 D4): a shaded scene's faces painted
//! through a depth buffer, one `f32` a pixel, their colors interpolated
//! from their vertices' (Gouraud); then the lines, each pixel drawn only
//! where no face lies nearer, as tiny-skia's hairlines or the wide
//! strokes paint them ([`Plot`]).
//!
//! Opaque faces come first and write the depth; lines and translucent
//! faces are tested against it but do not write it, so they never hide
//! what lies behind them.

use tiny_skia::Pixmap;

use crate::camera::Camera;
use crate::hairline::{Hairlines, Opaque, Plot, Stamps, Translucent};
use crate::lineweights::{corner_offsets, stroke_pixels};
use crate::raster::{POINT_PX, Style, alpha, clip, fill_convex, ink};
use crate::shade::{LINE_DEPTH_BIAS, Shade, Vertex, lit};

/// Segments are clipped this far beyond the canvas, in pixels.
const PAD_PX: f64 = 4.0;

/// Paints `shade` as `camera` sees it into `pixmap`, whose view starts
/// `margin` pixels in.
pub(crate) fn paint(
    shade: &Shade,
    camera: &Camera,
    style: Style,
    pixmap: &mut Pixmap,
    margin: f32,
) {
    let Some(visible) = camera.visible() else {
        return;
    };
    let (width, height) = (pixmap.width(), pixmap.height());
    let mut depth = vec![f32::INFINITY; (width * height) as usize];
    let margin = f64::from(margin);
    let screen = |v: &Vertex| {
        let (x, y) = camera.to_screen(v.at.0, v.at.1);
        (x + margin, y + margin)
    };
    let seen = |b: &Option<arq_geometry::Bounds2>| {
        b.is_some_and(|b| b.intersects(visible, arq_geometry::Tolerance::default()))
    };
    let opacity = |t| if style.transparency { alpha(t) } else { 255 };
    let pixels = pixmap.data_mut();
    let canvas = Canvas { width, height };
    let mut on_screen: Vec<(f64, f64)> = Vec::new();
    // Opaque faces, writing the depth.
    for run in shade
        .faces
        .iter()
        .filter(|r| opacity(r.transparency) == 255)
    {
        if !seen(&run.bounds) {
            continue;
        }
        let rgb = ink(run.color, style.background);
        // Each vertex placed on screen once: it is the corner of several
        // triangles.
        on_screen.clear();
        on_screen.extend(run.vertices.iter().map(screen));
        for t in &run.faces.triangles {
            let corners = t.map(|i| {
                let v = &run.vertices[i as usize];
                (on_screen[i as usize], v.depth, v.light)
            });
            canvas.triangle(pixels, &mut depth, corners, rgb, 255);
        }
    }
    // Lines, tested against the faces.
    let mut stamps: Option<Stamps> = None;
    for (n, run) in shade.lines.iter().enumerate() {
        if !seen(&run.bounds) {
            continue;
        }
        let [r, g, b] = ink(run.color, style.background);
        let a = opacity(run.transparency);
        let px = stroke_pixels(style.lineweights, run.lineweight);
        let points: Vec<((f64, f64), f32)> =
            run.points.iter().map(|v| (screen(v), v.depth)).collect();
        let segments: Vec<_> = if let [(p, z)] = points[..] {
            // A point: a small cross.
            let d = POINT_PX;
            vec![
                ((p.0 - d, p.1), z, (p.0 + d, p.1), z),
                ((p.0, p.1 - d), z, (p.0, p.1 + d), z),
            ]
        } else {
            points
                .windows(2)
                .map(|w| (w[0].0, w[0].1, w[1].0, w[1].1))
                .collect()
        };
        for (p, zp, q, zq) in segments {
            let Some((from, to)) = canvas.clipped(p, q) else {
                continue;
            };
            let along = |s: (f64, f64)| {
                let (dx, dy) = (q.0 - p.0, q.1 - p.1);
                let length = dx * dx + dy * dy;
                let t = if length > 0.0 {
                    (((s.0 - p.0) * dx + (s.1 - p.1) * dy) / length).clamp(0.0, 1.0)
                } else {
                    0.0
                };
                zp + (zq - zp) * t as f32
            };
            let (za, zb) = (along(from), along(to));
            let (a32, b32) = ((from.0 as f32, from.1 as f32), (to.0 as f32, to.1 as f32));
            let line = Behind {
                depth: &depth,
                width: width as usize,
                from: a32,
                to: b32,
                depths: (za, zb),
                inner: (),
            };
            if a == 255 {
                let plot = line.over(Opaque::new(pixels, [r, g, b]));
                canvas.stroke(plot, a32, b32, from, to, px);
            } else {
                let stamps = stamps.get_or_insert_with(|| Stamps::sized((width * height) as usize));
                let plot = line.over(Translucent {
                    pixels,
                    stamps,
                    rgba: [r, g, b, a],
                    run: n as u32 + 1,
                });
                canvas.stroke(plot, a32, b32, from, to, px);
            }
        }
    }
    // Translucent faces, over what they let through.
    for run in shade.faces.iter().filter(|r| opacity(r.transparency) < 255) {
        if !seen(&run.bounds) {
            continue;
        }
        let rgb = ink(run.color, style.background);
        let a = opacity(run.transparency);
        on_screen.clear();
        on_screen.extend(run.vertices.iter().map(screen));
        for t in &run.faces.triangles {
            let corners = t.map(|i| {
                let v = &run.vertices[i as usize];
                (on_screen[i as usize], v.depth, v.light)
            });
            canvas.triangle(pixels, &mut depth, corners, rgb, a);
        }
    }
}

/// The canvas's size, in pixels.
struct Canvas {
    width: u32,
    height: u32,
}

/// A corner of a triangle on screen: where, its depth and its light.
type Corner = ((f64, f64), f32, f32);

impl Canvas {
    /// Segment `p`–`q` clipped to near the canvas.
    fn clipped(&self, p: (f64, f64), q: (f64, f64)) -> Option<((f64, f64), (f64, f64))> {
        clip(
            p,
            q,
            -PAD_PX,
            -PAD_PX,
            f64::from(self.width) + PAD_PX,
            f64::from(self.height) + PAD_PX,
        )
    }

    /// A segment `px` pixels wide through `plot`: a hairline, or a wide
    /// stroke's quadrilateral.
    fn stroke(
        &self,
        plot: impl Plot,
        a: (f32, f32),
        b: (f32, f32),
        from: (f64, f64),
        to: (f64, f64),
        px: u32,
    ) {
        if px <= 1 {
            Hairlines::with(plot, self.width, self.height).line(a, b);
            return;
        }
        let [s0, s1, e0, e1] = corner_offsets((to.0 - from.0, to.1 - from.1), px as f32);
        let corners = [
            (a.0 + s0[0], a.1 + s0[1]),
            (a.0 + s1[0], a.1 + s1[1]),
            (b.0 + e0[0], b.1 + e0[1]),
            (b.0 + e1[0], b.1 + e1[1]),
        ];
        let mut plot = plot;
        fill_convex(&mut plot, self.width, self.height, &corners);
    }

    /// A triangle painted where it lies nearer than what is there, each
    /// pixel whose center it covers, its depth and light interpolated from
    /// its corners'. Opaque (`alpha` 255), it writes the depth; translucent,
    /// it blends over and writes none.
    fn triangle(
        &self,
        pixels: &mut [u8],
        depth: &mut [f32],
        corners: [Corner; 3],
        rgb: [u8; 3],
        alpha: u8,
    ) {
        let [(a, za, la), (b, zb, lb), (c, zc, lc)] = corners;
        let (w, h) = (f64::from(self.width), f64::from(self.height));
        // Plain comparisons, not `f64::min`, whose care for NaN costs a
        // branch each: a NaN corner is let go by the finite test below.
        let least = |p: f64, q: f64| if p < q { p } else { q };
        let most = |p: f64, q: f64| if p > q { p } else { q };
        let min_x = least(least(a.0, b.0), c.0);
        let max_x = most(most(a.0, b.0), c.0);
        let min_y = least(least(a.1, b.1), c.1);
        let max_y = most(most(a.1, b.1), c.1);
        // Pixels whose centers x + 0.5 lie in [min, max]. Most triangles of
        // a curved solid cover no center at all: they are let go here,
        // first, before anything else is worked out.
        let (right, bottom) = (least(max_x - 0.5, w - 1.0), least(max_y - 0.5, h - 1.0));
        let (left, top) = (most(min_x - 0.5, 0.0), most(min_y - 0.5, 0.0));
        if !(left <= right && top <= bottom) {
            return;
        }
        let (x0, x1) = (ceil(left), floor(right));
        let (y0, y1) = (ceil(top), floor(bottom));
        if x0 > x1 || y0 > y1 {
            return;
        }
        let finite = [a, b, c].iter().all(|p| p.0.is_finite() && p.1.is_finite());
        let area = edge(a, b, c);
        if !finite || area.abs() < 1e-12 {
            return;
        }
        let rgb = (rgb, [la, lb, lc]);
        let row = self.width as usize;
        let alpha_u16 = u16::from(alpha);
        let inverse = 1.0 / area;
        // The edge functions step by a constant a pixel to the right.
        let (step_a, step_b) = (-(c.1 - b.1), -(a.1 - c.1));
        for y in y0..=y1 {
            let py = y as f64 + 0.5;
            let first = (x0 as f64 + 0.5, py);
            let (mut ea, mut eb) = (edge(b, c, first), edge(c, a, first));
            for x in x0..=x1 {
                let (wa, wb) = (ea * inverse, eb * inverse);
                ea += step_a;
                eb += step_b;
                let wc = 1.0 - wa - wb;
                if wa < 0.0 || wb < 0.0 || wc < 0.0 {
                    continue;
                }
                let (wa, wb, wc) = (wa as f32, wb as f32, wc as f32);
                let z = wa * za + wb * zb + wc * zc;
                let i = y * row + x;
                if z >= depth[i] {
                    continue;
                }
                let light = wa * rgb.1[0] + wb * rgb.1[1] + wc * rgb.1[2];
                let color = lit(rgb.0, light);
                let pixel = &mut pixels[i * 4..i * 4 + 4];
                if alpha == 255 {
                    depth[i] = z;
                    for k in 0..3 {
                        // Rounded as `round` does for these, without a call.
                        pixel[k] = (color[k] + 0.5) as u8;
                    }
                    pixel[3] = 255;
                } else {
                    let inv = 255 - alpha_u16;
                    for k in 0..3 {
                        let s = (color[k] + 0.5) as u16;
                        pixel[k] = ((u16::from(pixel[k]) * inv + s * alpha_u16 + 127) / 255) as u8;
                    }
                }
            }
        }
    }
}

/// The least integer at or above `v`, which lies between 0 and the
/// canvas's size: one `i32` conversion, where `f64::ceil` is a call into
/// libm on the floor's CPU target and an `f64` to `usize` conversion a
/// branchy sequence, each a few times a triangle.
fn ceil(v: f64) -> usize {
    let t = v as i32;
    (t + i32::from(f64::from(t) < v)) as usize
}

/// The greatest integer at or below `v`, which lies between 0 and the
/// canvas's size, as [`ceil`].
fn floor(v: f64) -> usize {
    (v as i32) as usize
}

/// Twice the signed area of `a, b, c`.
fn edge(a: (f64, f64), b: (f64, f64), c: (f64, f64)) -> f64 {
    (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0)
}

/// A segment's pixels painted through `inner` only where no face lies
/// nearer: each pixel's depth taken from where its center falls along the
/// segment.
struct Behind<'a, P> {
    depth: &'a [f32],
    width: usize,
    from: (f32, f32),
    to: (f32, f32),
    depths: (f32, f32),
    inner: P,
}

impl<'a> Behind<'a, ()> {
    fn over<P: Plot>(self, inner: P) -> Behind<'a, P> {
        Behind {
            depth: self.depth,
            width: self.width,
            from: self.from,
            to: self.to,
            depths: self.depths,
            inner,
        }
    }
}

impl<P: Plot> Plot for Behind<'_, P> {
    fn pixel(&mut self, index: usize, coverage: u8) {
        let x = (index % self.width) as f32 + 0.5;
        let y = (index / self.width) as f32 + 0.5;
        let (dx, dy) = (self.to.0 - self.from.0, self.to.1 - self.from.1);
        let length = dx * dx + dy * dy;
        let t = if length > 0.0 {
            (((x - self.from.0) * dx + (y - self.from.1) * dy) / length).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let z = self.depths.0 + (self.depths.1 - self.depths.0) * t;
        if z <= self.depth[index] + LINE_DEPTH_BIAS {
            self.inner.pixel(index, coverage);
        }
    }
}

#[cfg(test)]
#[path = "shade_tests.rs"]
mod tests;
