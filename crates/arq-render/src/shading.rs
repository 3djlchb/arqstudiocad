//! A color that changes from place to place, evenly along a triangle or a
//! line: a hatch's gradient (ADR 0070 D3), the same on the CPU, pixel by
//! pixel, and on the GPU, which is given the colors at the corners.

use crate::hairline::{Opaque, Plot, Translucent};

/// The color at each place of a plane.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Shading {
    at: (f64, f64),
    base: [f64; 3],
    /// How much it changes for each unit to the right, and up or down.
    dx: [f64; 3],
    dy: [f64; 3],
}

/// The color `shade` of the way from the first of `ends` to the second.
pub(crate) fn mix(ends: [[u8; 3]; 2], shade: f64) -> [f64; 3] {
    let [from, to] = ends.map(|rgb| rgb.map(f64::from));
    std::array::from_fn(|i| from[i] + (to[i] - from[i]) * shade)
}

impl Shading {
    /// The same color everywhere.
    pub(crate) fn flat(color: [f64; 3]) -> Self {
        Self {
            at: (0.0, 0.0),
            base: color,
            dx: [0.0; 3],
            dy: [0.0; 3],
        }
    }

    /// The colors at three corners, and evenly between them.
    pub(crate) fn across(corners: [(f64, f64); 3], colors: [[f64; 3]; 3]) -> Self {
        let [a, b, c] = corners;
        let (u, v) = ((b.0 - a.0, b.1 - a.1), (c.0 - a.0, c.1 - a.1));
        let twice = u.0 * v.1 - u.1 * v.0;
        let slopes = |i: usize| {
            let (p, q) = (colors[1][i] - colors[0][i], colors[2][i] - colors[0][i]);
            ((p * v.1 - q * u.1) / twice, (q * u.0 - p * v.0) / twice)
        };
        Self::sloped(a, colors[0], slopes)
    }

    /// The colors at the ends of a line, and evenly along it.
    pub(crate) fn along(a: (f64, f64), b: (f64, f64), colors: [[f64; 3]; 2]) -> Self {
        let (x, y) = (b.0 - a.0, b.1 - a.1);
        let squared = x * x + y * y;
        Self::sloped(a, colors[0], |i| {
            let by = (colors[1][i] - colors[0][i]) / squared;
            (by * x, by * y)
        })
    }

    /// One color where its slopes are not finite: a line or a triangle that
    /// is no more than a point.
    fn sloped(at: (f64, f64), base: [f64; 3], slopes: impl Fn(usize) -> (f64, f64)) -> Self {
        let mut shading = Self {
            at,
            ..Self::flat(base)
        };
        for i in 0..3 {
            let (x, y) = slopes(i);
            if x.is_finite() && y.is_finite() {
                (shading.dx[i], shading.dy[i]) = (x, y);
            }
        }
        shading
    }

    /// The color at (`x`, `y`), from 0 to 255 but for what is rounded.
    #[inline]
    fn color(&self, x: f64, y: f64) -> [f64; 3] {
        let (x, y) = (x - self.at.0, y - self.at.1);
        [0, 1, 2].map(|i| self.base[i] + self.dx[i] * x + self.dy[i] * y)
    }

    /// The color at (`x`, `y`), as it is painted.
    #[inline]
    pub(crate) fn rgb(&self, x: f64, y: f64) -> [u8; 3] {
        // `as` holds it within 0 and 255.
        self.color(x, y).map(|c| (c + 0.5) as u8)
    }
}

/// What a gradient is painted with, its color set for each pixel.
pub(crate) enum Ink<'a> {
    Opaque(Opaque<'a>),
    Translucent(Translucent<'a>),
}

/// Paints with `ink`, each pixel in the color `shading` has at its middle,
/// `margin` pixels off, in rows of `width`.
pub(crate) struct Shaded<'a> {
    pub(crate) ink: Ink<'a>,
    pub(crate) shading: Shading,
    pub(crate) width: usize,
    pub(crate) margin: f64,
}

impl Shaded<'_> {
    /// The place on screen of the middle of a pixel, by its column or row.
    fn middle(&self, i: usize) -> f64 {
        i as f64 + 0.5 - self.margin
    }
}

impl Plot for Shaded<'_> {
    #[inline]
    fn pixel(&mut self, index: usize, coverage: u8) {
        let (x, y) = (index % self.width, index / self.width);
        let [r, g, b] = self.shading.rgb(self.middle(x), self.middle(y));
        match &mut self.ink {
            Ink::Opaque(ink) => {
                ink.rgba = [r, g, b, 255];
                ink.pixel(index, coverage);
            }
            Ink::Translucent(ink) => {
                ink.rgba = [r, g, b, ink.rgba[3]];
                ink.pixel(index, coverage);
            }
        }
    }

    /// Always of one row: the color there first, and what each column adds.
    fn span(&mut self, from: usize, to: usize) {
        let (x, y) = (from % self.width, from / self.width);
        let start = self.shading.color(self.middle(x), self.middle(y));
        // Half a step more, to round: `as` holds it within 0 and 255.
        let start = start.map(|c| c as f32 + 0.5);
        let step = self.shading.dx.map(|c| c as f32);
        let rgb = |i: usize| {
            let i = i as f32;
            [0, 1, 2].map(|c| (start[c] + step[c] * i) as u8)
        };
        match &mut self.ink {
            Ink::Opaque(ink) => {
                let row = ink.pixels[from * 4..to * 4].as_chunks_mut::<4>().0;
                for (i, pixel) in row.iter_mut().enumerate() {
                    let [r, g, b] = rgb(i);
                    *pixel = [r, g, b, 255];
                }
            }
            Ink::Translucent(ink) => {
                for (i, index) in (from..to).enumerate() {
                    let [r, g, b] = rgb(i);
                    ink.rgba = [r, g, b, ink.rgba[3]];
                    ink.pixel(index, 255);
                }
            }
        }
    }
}
