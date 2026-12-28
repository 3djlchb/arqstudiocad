//! The viewports of a plotted sheet that hide what is behind (Hidden, ADR
//! 0057): their lines are lines on paper too, cut where a face covers them.
//!
//! What covers them is told as on screen, from how far the nearest face is in
//! each dot of a picture 300 to an inch, made a few rows at a time. So a line
//! is cut within a tenth of a millimetre of where it should be.

use crate::camera::Camera;
use crate::plot::{Onto, PlotInk, PlotLook, PlotSink, PlotStroke};
use crate::plot_path::{Reach, Strokes};
use crate::plot_picture::{camera_of, rows_at_once};
use crate::raster::{alpha, clip, ink};
use crate::scene::Scene;
use crate::shade::{LINE_DEPTH_BIAS, LineRun, Shade, Vertex, silhouette_shift};
use crate::shade_cpu::depths;

/// Stretches seen, or hidden, shorter than this many dots are rounding, not
/// the drawing.
const LEAST: f64 = 1.5;

/// A line's piece between two points, and what of it is seen: stretches, from
/// 0 at its start to 1.
#[derive(Clone, Debug, Default)]
struct Piece {
    seen: Vec<(f64, f64)>,
}

/// Gives `sink` the lines `scene` shows, hidden ones left out.
pub(crate) fn plot_hidden(scene: &Scene, onto: &Onto, look: &PlotLook, sink: &mut dyn PlotSink) {
    let Some(shade) = scene.shade() else {
        return;
    };
    let seen = seen_of(shade, onto, look.dots);
    let mut strokes = Strokes::new(sink);
    let reach = Reach::around(onto.seen, 0.0);
    let place = |v: &Vertex| onto.place(v.at.0, v.at.1);
    for (run, pieces) in shade.lines.iter().zip(seen) {
        let ink = PlotInk {
            rgb: ink(run.color, [255; 3]),
            opacity: alpha(run.transparency.seen(look.transparency)),
        };
        strokes.style(
            run.layer.as_ref(),
            ink,
            PlotStroke::new(look.width(run.lineweight), None),
        );
        if let [point] = run.points[..] {
            if pieces.first().is_some_and(|p| !p.seen.is_empty()) {
                strokes.dot(place(&point), (1.0, 0.0));
            }
        } else {
            for (ends, piece) in run.points.windows(2).zip(pieces) {
                let (a, b) = (place(&ends[0]), place(&ends[1]));
                let at = |t: f64| {
                    // The ends themselves, so that a corner is one.
                    if t <= 0.0 {
                        a
                    } else if t >= 1.0 {
                        b
                    } else {
                        (a.0 + (b.0 - a.0) * t, a.1 + (b.1 - a.1) * t)
                    }
                };
                for (from, to) in piece.seen {
                    if let Some((a, b)) = reach.cut(at(from), at(to)) {
                        strokes.line(a, b);
                    }
                }
            }
        }
        strokes.end_object();
    }
    strokes.flush();
}

/// What is seen of each piece of each line.
fn seen_of(shade: &Shade, onto: &Onto, dots: f64) -> Vec<Vec<Piece>> {
    let (camera, _, _) = camera_of(onto, dots);
    let (columns, rows) = camera.size();
    let count = |run: &LineRun| run.points.len().saturating_sub(1).max(1);
    let mut seen: Vec<Vec<Piece>> = shade
        .lines
        .iter()
        .map(|run| vec![Piece::default(); count(run)])
        .collect();
    let step = rows_at_once(columns);
    let mut top = 0;
    while top < rows {
        let high = step.min(rows - top);
        let part = camera.part(0, top, columns, high);
        let depth = Depth {
            of: depths(shade, &part),
            columns: columns as usize,
            rows: high as usize,
        };
        if let Some(world) = part.visible() {
            for (run, pieces) in shade.lines.iter().zip(&mut seen) {
                let near = |b| world.intersects(b, arq_geometry::Tolerance::default());
                if run.bounds.is_some_and(near) {
                    depth.look(run, &part, pieces);
                }
            }
        }
        top += high;
    }
    for (run, pieces) in shade.lines.iter().zip(&mut seen) {
        for (i, piece) in pieces.iter_mut().enumerate() {
            let length = match run.points.get(i..i + 2) {
                Some([a, b]) => (b.at.0 - a.at.0).hypot(b.at.1 - a.at.1) * camera.scale(),
                _ => 0.0,
            };
            tidy(&mut piece.seen, length);
        }
    }
    seen
}

/// How far the nearest face is in each dot of some rows.
struct Depth {
    of: Vec<f32>,
    columns: usize,
    rows: usize,
}

impl Depth {
    /// Adds to `pieces` what is seen here of each piece of `run`.
    fn look(&self, run: &LineRun, camera: &Camera, pieces: &mut [Piece]) {
        // A silhouette is told a dot out of its outline, where its own faces
        // are not, as on screen; it is drawn on it.
        let shift = run.outward.map_or((0.0, 0.0), |(x, y)| {
            let shift = silhouette_shift(1);
            (x * shift, -y * shift)
        });
        let place = |v: &Vertex| {
            let (x, y) = camera.to_screen(v.at.0, v.at.1);
            ((x + shift.0, y + shift.1), v.depth)
        };
        if let [point] = &run.points[..] {
            let (p, z) = place(point);
            if self.shows(p, (1.0, 0.0), z) {
                pieces[0].seen.push((0.0, 1.0));
            }
            return;
        }
        let (width, height) = (self.columns as f64, self.rows as f64);
        for (ends, piece) in run.points.windows(2).zip(pieces) {
            let ((a, za), (b, zb)) = (place(&ends[0]), place(&ends[1]));
            let (dx, dy) = (b.0 - a.0, b.1 - a.1);
            let length = dx.hypot(dy);
            let Some((from, to)) = clip(a, b, 0.0, 0.0, width, height) else {
                continue;
            };
            if length <= 0.0 {
                // Seen end on.
                if self.shows(a, (1.0, 0.0), za.min(zb)) {
                    piece.seen.push((0.0, 1.0));
                }
                continue;
            }
            let along = |p: (f64, f64)| ((p.0 - a.0) * dx + (p.1 - a.1) * dy) / (length * length);
            let (t0, t1) = (along(from).clamp(0.0, 1.0), along(to).clamp(0.0, 1.0));
            // One look a dot, each telling of the stretch around it.
            let looks = (((t1 - t0) * length).ceil() as usize).max(1);
            let step = (t1 - t0) / looks as f64;
            let across = (-dy / length, dx / length);
            let mut open: Option<f64> = None;
            for i in 0..looks {
                let t = t0 + step * (i as f64 + 0.5);
                let p = (a.0 + dx * t, a.1 + dy * t);
                let z = za + (zb - za) * t as f32;
                let start = t0 + step * i as f64;
                match (self.shows(p, across, z), open) {
                    (true, None) => open = Some(start),
                    (false, Some(began)) => {
                        piece.seen.push((began, start));
                        open = None;
                    }
                    _ => {}
                }
            }
            if let Some(began) = open {
                piece.seen.push((began, t1));
            }
        }
    }

    /// Whether something `z` far at `p` is seen: there, or a dot to either
    /// side of its line, whose way across is `across`. A line on the edge of
    /// its own face would be lost half the times by looking in one place.
    fn shows(&self, p: (f64, f64), across: (f64, f64), z: f32) -> bool {
        [0.0, 1.0, -1.0].iter().any(|side| {
            let (x, y) = (p.0 + across.0 * side, p.1 + across.1 * side);
            if x < 0.0 || y < 0.0 {
                return false;
            }
            let (column, row) = (x as usize, y as usize);
            column < self.columns
                && row < self.rows
                && z <= self.of[row * self.columns + column] + LINE_DEPTH_BIAS
        })
    }
}

/// Joins the stretches of a piece `length` dots long that touch, or almost,
/// and drops those too short to be true.
fn tidy(seen: &mut Vec<(f64, f64)>, length: f64) {
    if length <= 0.0 {
        seen.truncate(1);
        return;
    }
    let least = LEAST / length;
    seen.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut whole: Vec<(f64, f64)> = Vec::with_capacity(seen.len());
    for &(from, to) in seen.iter() {
        match whole.last_mut() {
            Some(last) if from <= last.1 + least => last.1 = last.1.max(to),
            _ => whole.push((from, to)),
        }
    }
    for stretch in &mut whole {
        if stretch.0 <= least {
            stretch.0 = 0.0;
        }
        if stretch.1 >= 1.0 - least {
            stretch.1 = 1.0;
        }
    }
    whole.retain(|(from, to)| to - from > least || (*from == 0.0 && *to == 1.0));
    *seen = whole;
}

#[cfg(test)]
#[path = "plot_hidden_tests.rs"]
mod tests;
