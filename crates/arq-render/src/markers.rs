//! Points drawn with the drawing's point style (ADR 0066 D1), shared by
//! the CPU rasterizer, the GPU geometry and the overlay's outlines, so all
//! three draw the same figure.
//!
//! A figure is lines in halves of its size around the point, y up: PDMODE
//! 0's dot is a line of no length, the circle of 32 a polygon fine enough
//! for any size a point is drawn at.

use std::sync::OnceLock;

use arq_core::{Marker, MarkerSize};

use crate::camera::Camera;

/// The circle of PDMODE 32 as a polygon of this many sides.
const CIRCLE_SIDES: usize = 32;

/// A figure's lines, each a polyline in halves of the size around the
/// point, y up; a dot is one point.
type Lines = Vec<Vec<[f64; 2]>>;

/// The bits of PDMODE a figure is made of: the stroke, the circle and the
/// square.
const FIGURE_BITS: i16 = 127;

/// The lines of the figure of PDMODE `mode`, made once: a survey's cloud is
/// 100,000 points of one figure, drawn at every frame.
pub(crate) fn figure_lines(mode: i16) -> &'static [Vec<[f64; 2]>] {
    static FIGURES: [OnceLock<Lines>; FIGURE_BITS as usize + 1] =
        [const { OnceLock::new() }; FIGURE_BITS as usize + 1];
    let mode = mode & FIGURE_BITS;
    FIGURES[mode as usize].get_or_init(|| made_lines(mode))
}

fn made_lines(mode: i16) -> Lines {
    let figure = arq_core::figure(mode);
    let mut lines: Lines = figure
        .strokes
        .iter()
        .map(|&(a, b)| if a == b { vec![a] } else { vec![a, b] })
        .collect();
    if figure.circle {
        lines.push(
            (0..=CIRCLE_SIDES)
                .map(|i| {
                    let t = std::f64::consts::TAU * i as f64 / CIRCLE_SIDES as f64;
                    [t.cos(), t.sin()]
                })
                .collect(),
        );
    }
    lines
}

/// Half the figure's size in pixels, as `camera` shows it.
pub(crate) fn half_pixels(marker: &Marker, camera: &Camera) -> f64 {
    match marker.size {
        MarkerSize::Units(size) => size / 2.0 * camera.scale(),
        MarkerSize::View(part) => part * f64::from(camera.whole_height()) / 2.0,
    }
}

/// The figure's lines on screen, in pixels (y down); a dot is one pixel
/// wide.
pub(crate) fn screen_lines(marker: &Marker, camera: &Camera) -> Vec<Vec<(f64, f64)>> {
    let mut lines: Vec<Vec<(f64, f64)>> = Vec::new();
    screen_segments(marker, camera, |first, a, b| {
        if first {
            lines.push(vec![a]);
        }
        lines.last_mut().expect("begun").push(b);
    });
    lines
}

/// Gives `emit` each segment of the figure's lines, as [`screen_lines`] has
/// them, and whether it is the first of its line.
pub(crate) fn screen_segments(
    marker: &Marker,
    camera: &Camera,
    mut emit: impl FnMut(bool, (f64, f64), (f64, f64)),
) {
    let (x, y) = camera.to_screen(marker.at.x(), marker.at.y());
    let half = half_pixels(marker, camera);
    let place = |p: &[f64; 2]| (x + p[0] * half, y - p[1] * half);
    for line in figure_lines(marker.mode) {
        let [start, rest @ ..] = line.as_slice() else {
            continue;
        };
        if rest.is_empty() {
            emit(true, (x - 0.5, y), (x + 0.5, y));
            continue;
        }
        let (mut from, mut first) = (place(start), true);
        for to in rest.iter().map(place) {
            emit(first, from, to);
            (from, first) = (to, false);
        }
    }
}

#[cfg(test)]
#[path = "markers_tests.rs"]
mod tests;
