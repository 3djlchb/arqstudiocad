//! The hatches' patterns kept on the GPU (ADR 0070 D3), apart from the rest
//! of the drawing: their strokes are many more, so they cover a smaller
//! region around the view, and they are made again at each level of zoom,
//! where what is told apart changes ([`crate::patterns`]).

use arq_core::Shape;
use arq_geometry::{Bounds2, PatternStroke, Tolerance};

use crate::camera::Camera;
use crate::lineweights::stroke_pixels;
use crate::patterns;
use crate::raster::{ARC_TOLERANCE_PX, Style, alpha, contains, ink};
use crate::retained::{Builder, RUNS, Retained, Strokes, Vertex};
use crate::scene::{Scene, shape_bounds};

/// How much the region reaches beyond the view on each side, in views.
const REGION_VIEWS: f64 = 0.5;
/// The most strokes kept for that: past it, those of the view alone.
const MOST_STROKES: usize = 1_000_000;

/// The strokes and tones of the patterns around a view, relative to the
/// center of the [`Retained`] they go with.
#[derive(Clone, Debug)]
pub(crate) struct RetainedPatterns {
    /// Of which [`Retained`]: each has a number of its own.
    of: u64,
    level: i32,
    region: Bounds2,
    /// Triangle-list vertices: the even tones, their alpha how dark. Drawn
    /// over the drawing's fills.
    pub(crate) tones: Vec<Vertex>,
    /// Triangle-list vertices: the wide strokes (ADR 0047 D4).
    pub(crate) wide: Vec<Vertex>,
    /// The strokes a pixel wide.
    pub(crate) strokes: Strokes,
}

impl RetainedPatterns {
    /// The patterns of `scene`, which `retained` was built from, around what
    /// `camera` shows. `None` when the camera shows nothing finite.
    pub(crate) fn build(
        scene: &Scene,
        retained: &Retained,
        of: u64,
        camera: &Camera,
        style: Style,
    ) -> Option<Self> {
        let view = camera.visible()?;
        let around = view
            .expanded(REGION_VIEWS * view.width().max(view.height()))
            .ok()?;
        Self::within(around, MOST_STROKES, scene, retained, of, camera, style)
            .or_else(|| Self::within(view, usize::MAX, scene, retained, of, camera, style))
    }

    /// The patterns in `region`; `None` when they have more than `most`
    /// strokes.
    #[allow(clippy::too_many_arguments)]
    fn within(
        region: Bounds2,
        most: usize,
        scene: &Scene,
        retained: &Retained,
        of: u64,
        camera: &Camera,
        style: Style,
    ) -> Option<Self> {
        let mut count = 0;
        let level = patterns::level(camera.scale());
        // Ends and dots for the smallest scale of the level, chords for the
        // largest.
        let coarse = patterns::lowest_scale(level);
        let fine = patterns::lowest_scale(level + 1);
        let mut builder = Builder::new(
            retained.origin,
            region,
            camera.whole_height(),
            (coarse, fine),
        );
        let mut runs = RUNS;
        let tol = Tolerance::default();
        for &index in &retained.hatched {
            let entry = &scene.entries()[index];
            for item in &entry.items {
                let Shape::Pattern(pattern) = &item.shape else {
                    continue;
                };
                if !shape_bounds(&item.shape).intersects(region, tol) {
                    continue;
                }
                let line = item.linetype.as_deref();
                let [r, g, b] = ink(item.color, style.background);
                let opacity = if retained.translucent {
                    alpha(line.map_or(entry.style.transparency, |l| l.transparency))
                } else {
                    255
                };
                let (strokes, tone) = patterns::drawn(pattern, level, region);
                count += strokes.len();
                if count > most {
                    return None;
                }
                let tone = patterns::tone_alpha(opacity, tone);
                if tone > 0 {
                    builder.rgba = [r, g, b, tone];
                    let filled = pattern.area.filled(ARC_TOLERANCE_PX / fine);
                    for &t in &filled.triangles {
                        builder.triangle(t);
                    }
                }
                let lineweight = line.map_or(entry.style.lineweight, |l| l.lineweight);
                // As the drawing it goes with was built.
                let px = stroke_pixels(retained.lineweights(), lineweight);
                builder.width = (px > 1).then_some(px as f32);
                builder.rgba = [r, g, b, opacity];
                // Keys of their own: the drawing's count up from 1.
                runs = if runs <= RUNS / 2 { RUNS } else { runs - 1 };
                builder.run = runs;
                for stroke in strokes {
                    match stroke {
                        PatternStroke::Dash(a, b) => builder.dash(a, b),
                        PatternStroke::Dot(p) => builder.dot((p.x(), p.y())),
                    }
                }
            }
        }
        Some(Self {
            of,
            level,
            region,
            tones: builder.triangles,
            wide: builder.wide,
            strokes: builder.strokes,
        })
    }

    /// Whether these still serve what `camera` shows of the [`Retained`]
    /// numbered `of`.
    pub(crate) fn serves(&self, of: u64, camera: &Camera) -> bool {
        self.of == of
            && self.level == patterns::level(camera.scale())
            && camera
                .visible()
                .is_some_and(|view| contains(self.region, view))
    }
}

#[cfg(test)]
#[path = "retained_patterns_tests.rs"]
mod tests;
