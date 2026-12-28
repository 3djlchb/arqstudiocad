//! The shaded viewports of a plotted sheet: a picture of each, 300 dots to
//! an inch (ADR 0074 D7), painted as the screen's, a few rows at a time so
//! that one on a large sheet takes no more memory than a small one.

use crate::camera::Camera;
use crate::lineweights::LineweightDisplay;
use crate::plot::{Onto, POINTS_PER_MM, PlotLook, PlotSink};
use crate::raster::{Style, render};
use crate::scene::Scene;

/// Dots in a point of a PDF's pictures, 300 to an inch.
pub const DOTS: f64 = 300.0 / 72.0;
/// The most dots painted at once.
pub(crate) const MOST_AT_ONCE: u64 = 8_000_000;

/// A camera that sees what `onto` shows, this many dots to a point, and
/// where its picture goes: its lower left corner and its upper right one. It
/// may reach a dot beyond what is seen.
pub(crate) fn camera_of(onto: &Onto, per_point: f64) -> (Camera, [f64; 2], [f64; 2]) {
    let [x0, y0, x1, y1] = onto.seen;
    let dots = |length: f64| (length * per_point).ceil().clamp(1.0, 60_000.0) as u32;
    let (columns, rows) = (dots(x1 - x0), dots(y1 - y0));
    let (wide, high) = (f64::from(columns) / per_point, f64::from(rows) / per_point);
    let middle = (x0 + wide / 2.0, y1 - high / 2.0);
    let center = (
        onto.middle.0 + (middle.0 - onto.at.0) / onto.scale,
        onto.middle.1 + (middle.1 - onto.at.1) / onto.scale,
    );
    let camera = Camera::at(center, onto.scale * per_point, columns, rows).within(dots(onto.tall));
    (camera, [x0, y1 - high], [x0 + wide, y1])
}

/// The rows painted at once of a picture this wide.
pub(crate) fn rows_at_once(columns: u32) -> u32 {
    (MOST_AT_ONCE / u64::from(columns)).max(1) as u32
}

/// Gives `sink` the picture of `scene`; with `bare`, nothing where it draws
/// nothing.
pub(crate) fn plot_picture(
    scene: &Scene,
    onto: &Onto,
    look: &PlotLook,
    bare: bool,
    sink: &mut dyn PlotSink,
) {
    let (camera, from, to) = camera_of(onto, look.dots);
    let (columns, rows) = camera.size();
    let dots_per_mm = look.dots * POINTS_PER_MM;
    let style = Style {
        background: [255; 3],
        lineweights: look
            .lineweights
            .then(|| LineweightDisplay::on_paper(look.default_mm, dots_per_mm * look.widths)),
        transparency: look.transparency,
        linetypes: 1.0,
    };
    sink.picture(from, to, columns, rows, bare);
    let step = rows_at_once(columns);
    let mut top = 0;
    while top < rows {
        let high = step.min(rows - top);
        let image = render(scene, &camera.part(0, top, columns, high), style);
        let rgb: Vec<u8> = image
            .pixels
            .as_chunks::<4>()
            .0
            .iter()
            .flat_map(|p| [p[0], p[1], p[2]])
            .collect();
        sink.picture_rows(&rgb);
        top += high;
    }
}

#[cfg(test)]
#[path = "plot_picture_tests.rs"]
mod tests;
