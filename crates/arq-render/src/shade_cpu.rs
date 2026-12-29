//! The CPU's shaded pass (ADR 0057 D4): a shaded scene's faces painted
//! through a depth buffer, one `f32` a pixel, their colors interpolated
//! from their vertices' (Gouraud); then the lines, each pixel drawn only
//! where no face lies nearer, as tiny-skia's hairlines or the wide
//! strokes paint them ([`Plot`]).
//!
//! Opaque faces come first and write the depth; then the lines, tested
//! against it and writing it where they mostly cover a pixel, so that a
//! translucent face behind a line does not veil it (X-Ray, ADR 0057
//! delivery 4); last the translucent faces, tested against it but not
//! writing it, so they never hide what lies behind them.

use std::ops::Range;

use arq_core::Transparency;
use arq_geometry::Bounds2;
use tiny_skia::Pixmap;

use crate::camera::Camera;
use crate::hairline::{Hairlines, Opaque, Plot, Stamps, Translucent};
use crate::lineweights::{corner_offsets, stroke_pixels};
use crate::parts::{each_band, parts_for};
use crate::raster::{POINT_PX, Style, alpha, clip, fill_convex, ink};
use crate::shade::{
    FACE_SLOPE_BIAS, LINE_DEPTH_BIAS, MAX_SLOPE_BIAS, Shade, Vertex, lit, silhouette_shift,
};

/// Segments are clipped this far beyond the view, in pixels.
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
    let work = shade.faces.iter().map(|r| r.vertices.len()).sum();
    paint_in_bands(shade, camera, style, pixmap, margin, parts_for(work));
}

/// [`paint`], the faces painted in `bands` bands of rows at once.
pub(crate) fn paint_in_bands(
    shade: &Shade,
    camera: &Camera,
    style: Style,
    pixmap: &mut Pixmap,
    margin: f32,
    bands: usize,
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
    let seen = |b: &Option<Bounds2>| {
        b.is_some_and(|b| b.intersects(visible, arq_geometry::Tolerance::default()))
    };
    let opacity = |t: Transparency| alpha(t.seen(style.transparency));
    let pixels = pixmap.data_mut();
    let canvas = Canvas { width, height };
    // The faces in bands of rows, a band a core, when there are enough of
    // them: a pixel's triangles are painted in the same order in any band,
    // so the image is the same however many there are.
    let rows = (height as usize).div_ceil(bands.max(1));
    let row = width as usize;
    let faces = |opaque: bool, pixels: &mut [u8], depth: &mut [f32]| {
        each_band(pixels, row * 4, depth, row, rows, |pixels, depth, first| {
            let band = first..first + depth.len() / row.max(1);
            let mut on_screen: Vec<(f64, f64)> = Vec::new();
            for run in shade.faces.iter() {
                let a = opacity(run.transparency);
                if (a == 255) != opaque || !seen(&run.bounds) {
                    continue;
                }
                if !run.bounds.is_some_and(|b| meets(camera, margin, b, &band)) {
                    continue;
                }
                // Hidden: faces in the background's own color.
                let rgb = if shade.hidden {
                    style.background
                } else {
                    ink(run.color, style.background)
                };
                // Each vertex placed on screen once: it is the corner of
                // several triangles.
                on_screen.clear();
                on_screen.extend(run.vertices.iter().map(screen));
                for t in &run.faces.triangles {
                    let corners = t.map(|i| {
                        let v = &run.vertices[i as usize];
                        (on_screen[i as usize], v.depth, v.light)
                    });
                    canvas.triangle(pixels, depth, &band, corners, rgb, a);
                }
            }
        });
    };
    // Opaque faces, writing the depth.
    faces(true, pixels, &mut depth);
    // Lines, tested against the faces.
    let mut stamps: Option<Stamps> = None;
    for (n, run) in shade.lines.iter().enumerate() {
        if !seen(&run.bounds) {
            continue;
        }
        let [r, g, b] = ink(run.color, style.background);
        let a = opacity(run.transparency);
        let px = stroke_pixels(style.lineweights, run.lineweight);
        // A silhouette out of its outline, as the GPU draws it; the screen's
        // y runs down.
        let (ox, oy) = run.outward.map_or((0.0, 0.0), |(x, y)| {
            let shift = silhouette_shift(px);
            (x * shift, -y * shift)
        });
        let points: Vec<((f64, f64), f32)> = run
            .points
            .iter()
            .map(|v| {
                let (x, y) = screen(v);
                ((x + ox, y + oy), v.depth)
            })
            .collect();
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
            let Some((from, to)) = canvas.clipped(p, q, margin) else {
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
                depth: &mut depth,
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
                    part: [r, g, b, a],
                });
                canvas.stroke(plot, a32, b32, from, to, px);
            }
        }
    }
    // Translucent faces, over what they let through.
    faces(false, pixels, &mut depth);
}

/// How far the nearest opaque face is in each pixel `camera` sees, row by
/// row; infinite where there is none.
pub(crate) fn depths(shade: &Shade, camera: &Camera) -> Vec<f32> {
    let size = camera.size();
    let (width, height) = (size.0 as usize, size.1 as usize);
    let canvas = Canvas {
        width: size.0,
        height: size.1,
    };
    let mut depth = vec![f32::INFINITY; width * height];
    let mut pixels = vec![0; width * height * 4];
    let work = shade.faces.iter().map(|r| r.vertices.len()).sum();
    let rows = height.div_ceil(parts_for(work));
    each_band(
        &mut pixels,
        width * 4,
        &mut depth,
        width,
        rows,
        |pixels, depth, first| {
            let band = first..first + depth.len() / width;
            let mut on_screen: Vec<(f64, f64)> = Vec::new();
            for run in &shade.faces {
                if !run.bounds.is_some_and(|b| meets(camera, 0.0, b, &band)) {
                    continue;
                }
                on_screen.clear();
                let place = |v: &Vertex| camera.to_screen(v.at.0, v.at.1);
                on_screen.extend(run.vertices.iter().map(place));
                for t in &run.faces.triangles {
                    let corners = t.map(|i| {
                        let v = &run.vertices[i as usize];
                        (on_screen[i as usize], v.depth, v.light)
                    });
                    canvas.triangle(pixels, depth, &band, corners, [0; 3], 255);
                }
            }
        },
    );
    depth
}

/// Whether `bounds`, on the view's plane, reach the screen's rows `band`.
fn meets(camera: &Camera, margin: f64, bounds: Bounds2, band: &Range<usize>) -> bool {
    let (min, max) = (bounds.min(), bounds.max());
    let ys = [
        camera.to_screen(min.x(), min.y()).1,
        camera.to_screen(min.x(), max.y()).1,
        camera.to_screen(max.x(), min.y()).1,
        camera.to_screen(max.x(), max.y()).1,
    ];
    let (mut top, mut bottom) = (f64::INFINITY, f64::NEG_INFINITY);
    for y in ys {
        top = top.min(y + margin);
        bottom = bottom.max(y + margin);
    }
    // Rows whose centers y + 0.5 a triangle within may cover.
    bottom - 0.5 >= band.start as f64 && top - 0.5 <= band.end as f64 - 1.0
}

/// The canvas's size, in pixels.
struct Canvas {
    width: u32,
    height: u32,
}

/// A corner of a triangle on screen: where, its depth and its light.
type Corner = ((f64, f64), f32, f32);

impl Canvas {
    /// Segment `p`–`q` clipped to near the view, which starts `margin`
    /// pixels in, and always within the canvas: a hairline that starts
    /// outside it is not drawn at all ([`Hairlines`]).
    fn clipped(
        &self,
        p: (f64, f64),
        q: (f64, f64),
        margin: f64,
    ) -> Option<((f64, f64), (f64, f64))> {
        let from = (margin - PAD_PX).max(0.0);
        let (width, height) = (f64::from(self.width), f64::from(self.height));
        clip(p, q, from, from, width - from, height - from)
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
    /// pixel whose center it covers in the rows `band`, of which `pixels`
    /// and `depth` hold, its depth and light interpolated from its
    /// corners', pushed back by its slope ([`FACE_SLOPE_BIAS`]), so the
    /// lines on it stay whole and unveiled. Opaque (`alpha` 255), it
    /// writes the depth; translucent, it blends over and writes none.
    fn triangle(
        &self,
        pixels: &mut [u8],
        depth: &mut [f32],
        band: &Range<usize>,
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
        let (first, last) = (band.start as f64, least(band.end as f64, h) - 1.0);
        let (right, bottom) = (least(max_x - 0.5, w - 1.0), least(max_y - 0.5, last));
        let (left, top) = (most(min_x - 0.5, 0.0), most(min_y - 0.5, first));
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
        // Pushed back by how fast its depth runs across a pixel, as the
        // GPU's depth bias: the plane's steeper gradient, x or y.
        let bias = {
            let (u, v) = ((b.0 - a.0, b.1 - a.1), (c.0 - a.0, c.1 - a.1));
            let (dzb, dzc) = (f64::from(zb - za), f64::from(zc - za));
            let det = u.0 * v.1 - u.1 * v.0;
            let dx = (dzb * v.1 - dzc * u.1) / det;
            let dy = (dzc * u.0 - dzb * v.0) / det;
            let slope = most(dx.abs(), dy.abs());
            ((f64::from(FACE_SLOPE_BIAS) * slope) as f32).min(MAX_SLOPE_BIAS)
        };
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
                let z = wa * za + wb * zb + wc * zc + bias;
                let i = (y - band.start) * row + x;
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
/// segment, and written, a little nearer, where it covers at least half
/// the pixel (as the GPU's line, drawn that much nearer, writes it).
struct Behind<'a, P> {
    depth: &'a mut [f32],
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
            let drawn = z - LINE_DEPTH_BIAS;
            if coverage >= 128 && drawn < self.depth[index] {
                self.depth[index] = drawn;
            }
        }
    }
}

#[cfg(test)]
#[path = "shade_tests.rs"]
pub(crate) mod tests;
