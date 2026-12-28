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
    /// Whether they are as wide as on the paper of a sheet, and so grow
    /// with the zoom ([`Self::on_paper`]).
    pub paper: bool,
}

impl Default for LineweightDisplay {
    fn default() -> Self {
        Self {
            default_mm: 0.25,
            scale: 1.0,
            pixel_ratio: 1.0,
            paper: false,
        }
    }
}

/// Millimetres to pixels on a 96-dpi screen.
const PIXELS_PER_MM: f64 = 96.0 / 25.4;

impl LineweightDisplay {
    /// As they are on paper seen `pixels_per_mm` large (ADR 0072 D3): each
    /// as wide as it is plotted, growing with the zoom. `default_mm` is the
    /// width of `Default`.
    pub fn on_paper(default_mm: f64, pixels_per_mm: f64) -> Self {
        Self {
            default_mm,
            scale: pixels_per_mm / PIXELS_PER_MM,
            pixel_ratio: 1.0,
            paper: true,
        }
    }

    /// The same, its scale one of a few: four each time it doubles. The
    /// shaded styles' lines are built again for each scale.
    #[must_use]
    pub(crate) fn stepped(self) -> Self {
        Self {
            scale: ((self.scale.log2() * 4.0).round() / 4.0).exp2(),
            ..self
        }
    }

    /// The width `lineweight` is drawn, in physical pixels: at least one,
    /// as AutoCAD shows a lineweight of 0.
    pub fn pixels(&self, lineweight: Lineweight) -> u32 {
        let mm = lineweight.millimetres(self.default_mm);
        let px = (mm * PIXELS_PER_MM * self.scale * self.pixel_ratio).round();
        if px.is_finite() && px > 1.0 {
            // A lineweight is at most 2.11 mm: a few dozen pixels at most,
            // even at 400 % on a screen of ratio 3. On paper seen from very
            // close it goes on growing, to more than any screen shows.
            let most = if self.paper { 65_535.0 } else { 255.0 };
            px.min(most) as u32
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
