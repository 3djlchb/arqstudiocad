//! How wide a lineweight is drawn on screen (ADR 0047 D3).

use arq_core::Lineweight;

/// Lineweights shown, and how: LWDEFAULT, the display scale and the screen's
/// physical pixels per logical one. A [`crate::Style`] without one draws
/// every stroke one pixel wide (LWDISPLAY off).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct LineweightDisplay {
    /// The width of `Default`, in millimetres (LWDEFAULT, 0.25 at first).
    pub default_mm: f64,
    /// The display scale in model space: 1.0 is 100 %.
    pub scale: f64,
    /// Physical pixels per logical pixel (Qt's device pixel ratio).
    pub pixel_ratio: f64,
}

impl Default for LineweightDisplay {
    fn default() -> Self {
        Self {
            default_mm: 0.25,
            scale: 1.0,
            pixel_ratio: 1.0,
        }
    }
}

/// Millimetres to pixels on a 96-dpi screen.
const PIXELS_PER_MM: f64 = 96.0 / 25.4;

impl LineweightDisplay {
    /// The width `lineweight` is drawn, in physical pixels: at least one,
    /// as AutoCAD shows a lineweight of 0.
    pub fn pixels(&self, lineweight: Lineweight) -> u32 {
        let mm = lineweight.millimetres(self.default_mm);
        let px = (mm * PIXELS_PER_MM * self.scale * self.pixel_ratio).round();
        if px.is_finite() && px > 1.0 {
            // A lineweight is at most 2.11 mm: a few dozen pixels at most,
            // even at 400 % on a screen of ratio 3.
            px.min(255.0) as u32
        } else {
            1
        }
    }
}

/// The width a stroke is drawn: one pixel when lineweights are not shown.
pub(crate) fn stroke_pixels(display: Option<LineweightDisplay>, lineweight: Lineweight) -> u32 {
    display.map_or(1, |display| display.pixels(lineweight))
}

/// The four corners of a wide stroke around its centerline, as offsets in
/// screen pixels (y down) from the segment's ends: `[start, start, end,
/// end]` offsets, in that order around it (ADR 0047 D4). `direction` is the
/// segment's direction on screen, y down; a zero one draws a square, as a
/// dot. Its ends reach half the width past each end: square ends, so the
/// chords of an arc and a polyline's segments meet without gaps. Always
/// the same way round, so overlapping strokes fill as one.
pub(crate) fn corner_offsets(direction: (f64, f64), width: f32) -> [[f32; 2]; 4] {
    let length = direction.0.hypot(direction.1);
    let (sx, sy) = if length > 0.0 && length.is_finite() {
        (direction.0 / length, direction.1 / length)
    } else {
        (1.0, 0.0)
    };
    let h = f64::from(width) / 2.0;
    // Along the stroke (s) and across it (n), half a width each.
    let (ax, ay, nx, ny) = (sx * h, sy * h, -sy * h, sx * h);
    [
        [(-ax + nx) as f32, (-ay + ny) as f32],
        [(-ax - nx) as f32, (-ay - ny) as f32],
        [(ax - nx) as f32, (ay - ny) as f32],
        [(ax + nx) as f32, (ay + ny) as f32],
    ]
}

#[cfg(test)]
#[path = "lineweights_tests.rs"]
mod tests;
