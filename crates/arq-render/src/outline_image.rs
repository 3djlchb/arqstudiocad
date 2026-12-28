//! Many outlines painted into an image of their own, to be laid over the
//! drawing's (ADR 0034 D4): a selection of thousands of objects, which
//! `QPainter` took a quarter of a second to paint on the reference machine
//! (2026-12-27), object by object from Python.
//!
//! All have one color, so how much each pixel is covered is worked out
//! first, the most any of them covers it, and colored once: a translucent
//! color is not darker where two outlines cross.

use crate::outline::Polyline;
use crate::raster::{Image, clip};

/// Paints `paths`, in pixels, `width` pixels wide and antialiased, on a
/// transparent background of `size`, their ends square as Qt's: half a
/// width past each end, which also fills the corners.
pub fn outline_image(paths: &[Polyline], size: (u32, u32), rgba: [u8; 4], width: f32) -> Image {
    let mut cover = Cover {
        width: size.0 as usize,
        height: size.1 as usize,
        covered: vec![0; size.0 as usize * size.1 as usize],
    };
    let half = f64::from(width.max(1.0)) / 2.0;
    let pad = 2.0 * half + 1.0;
    let (right, bottom) = (f64::from(size.0) + pad, f64::from(size.1) + pad);
    for pair in paths.iter().flat_map(|path| path.windows(2)) {
        if let Some((a, b)) = clip(pair[0], pair[1], -pad, -pad, right, bottom) {
            cover.segment(a, b, half);
        }
    }
    // Premultiplied, for each coverage there can be.
    let [r, g, b, alpha] = rgba.map(u32::from);
    let colors: Vec<[u8; 4]> = (0..=255)
        .map(|part| {
            let alpha = (alpha * part + 127) / 255;
            let of = |v: u32| ((v * alpha + 127) / 255) as u8;
            [of(r), of(g), of(b), alpha as u8]
        })
        .collect();
    let mut pixels = vec![0; cover.covered.len() * 4];
    for (pixel, &part) in pixels.as_chunks_mut::<4>().0.iter_mut().zip(&cover.covered) {
        if part > 0 {
            *pixel = colors[usize::from(part)];
        }
    }
    Image {
        width: size.0,
        height: size.1,
        pixels,
    }
}

/// How much of each pixel is covered, 255 for all of it.
struct Cover {
    width: usize,
    height: usize,
    covered: Vec<u8>,
}

impl Cover {
    /// Covers a segment `half` pixels to each side and past each end, faded
    /// over the pixel at its edge, as the GPU's strokes are.
    fn segment(&mut self, a: (f64, f64), b: (f64, f64), half: f64) {
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let length = dx.hypot(dy);
        // One point is a square, as Qt's caps make it.
        let (ux, uy) = if length > 0.0 {
            (dx / length, dy / length)
        } else {
            (1.0, 0.0)
        };
        let middle = ((a.0 + b.0) / 2.0, (a.1 + b.1) / 2.0);
        // How far from the middle, across and along, it still covers some.
        let (across, along) = (half + 0.5, length / 2.0 + half + 0.5);
        let tall = across * ux.abs() + along * uy.abs();
        let Some((top, bottom)) = pixels(middle.1 - tall, middle.1 + tall, self.height) else {
            return;
        };
        for y in top..=bottom {
            let from = y as f64 + 0.5 - middle.1;
            // The columns between its two sides and its two ends.
            let (mut left, mut right) = (f64::NEG_INFINITY, f64::INFINITY);
            for (slope, offset, reach) in [(uy, -from * ux, across), (ux, from * uy, along)] {
                // |slope * x + offset| <= reach
                if slope.abs() > 1e-9 {
                    let (p, q) = ((-reach - offset) / slope, (reach - offset) / slope);
                    left = left.max(p.min(q));
                    right = right.min(p.max(q));
                }
            }
            let Some((first, last)) = pixels(middle.0 + left, middle.0 + right, self.width) else {
                continue;
            };
            let row = &mut self.covered[y * self.width + first..=y * self.width + last];
            for (x, covered) in (first..).zip(row) {
                let to = x as f64 + 0.5 - middle.0;
                let side = across - (to * uy - from * ux).abs();
                let end = along - (to * ux + from * uy).abs();
                let part = side.clamp(0.0, 1.0) * end.clamp(0.0, 1.0);
                *covered = (*covered).max((part * 255.0 + 0.5) as u8);
            }
        }
    }
}

/// The first and last of `count` pixels whose middles lie from `low` to
/// `high`; `None` when none does.
fn pixels(low: f64, high: f64, count: usize) -> Option<(usize, usize)> {
    let first = (low - 0.5).ceil().max(0.0);
    let last = (high - 0.5).floor().min(count as f64 - 1.0);
    (first <= last).then_some((first as usize, last as usize))
}

#[cfg(test)]
#[path = "outline_image_tests.rs"]
mod tests;
