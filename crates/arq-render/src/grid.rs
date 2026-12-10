//! The grid (milestone 02.18), as AutoCAD draws it: faint minor lines and
//! a stronger major line every GRIDMAJOR of them, on the XY plane in every
//! view, from the snap's base and turned by its angle; rectangular, or the
//! two axes of the current isometric plane.
//!
//! The lines are described as overlay strokes in the widget's logical
//! pixels, and drawn *under* the drawing by both renderers: the CPU paints
//! them on the background first, the GPU before the scene, so the scene the
//! GPU keeps is untouched and panning only moves it (ADR 0034).
//!
//! Adaptive (GRIDDISPLAY 2): zoomed out until lines would crowd closer
//! than [`MIN_GAP_PX`], only every GRIDMAJOR-th is kept, then every
//! GRIDMAJOR-th of those, and so on; with subdivision (GRIDDISPLAY 4),
//! zoomed in, lines are added between them the same way. Not adaptive, a
//! grid that dense is not drawn, as AutoCAD's "too dense to display".
//! Beyond the limits (GRIDDISPLAY 1) or within them. Seen edge on, no grid.

use arq_core::GridSnap;

use crate::camera::Camera;
use crate::overlay::OverlayItem;
use crate::view::View;

/// The fewest logical pixels between two lines drawn.
pub const MIN_GAP_PX: f64 = 10.0;

/// The most lines drawn, a guard: the gap above keeps far fewer.
const MOST_LINES: usize = 4000;

/// The grid's colors: its minor and its major lines, straight alpha.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct GridLook {
    /// The minor lines'.
    pub minor: [u8; 4],
    /// The major lines'.
    pub major: [u8; 4],
}

/// What the grid draws: the settings, the model's limits, and its colors.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Grid {
    /// The drawing's grid and snap.
    pub settings: GridSnap,
    /// The model's limits, lower left and upper right (LIMMIN, LIMMAX).
    pub limits: ((f64, f64), (f64, f64)),
    /// Its colors.
    pub look: GridLook,
}

impl Grid {
    /// The lines as `camera` sees the XY plane from `view`, minor ones
    /// first, in logical pixels (`ratio` physical ones each); none when the
    /// grid is off, seen edge on, or too dense and not adaptive.
    pub fn strokes(&self, view: View, camera: &Camera, ratio: f32) -> Vec<OverlayItem> {
        let s = &self.settings;
        if !s.grid {
            return Vec::new();
        }
        let ratio = f64::from(ratio.max(f32::MIN_POSITIVE));
        let Some(frame) = Frame::new(view, camera) else {
            return Vec::new();
        };
        let (e1, e2) = lattice(s);
        let base = s.snap_base;
        let origin = frame.screen(base);
        let d1 = sub(frame.screen(add(base, e1)), origin);
        let d2 = sub(frame.screen(add(base, e2)), origin);
        let area = cross(d1, d2).abs();
        if area < 1e-9 {
            return Vec::new();
        }
        // On screen: the gap between lines along e1 (stepping e2), and
        // between lines along e2 (stepping e1).
        let gap = (area / length(d1)).min(area / length(d2));
        let least = MIN_GAP_PX * ratio;
        let major = u32::from(s.grid_major.max(1));
        let factor = f64::from(major.max(2));
        let mut step = 1.0;
        if gap < least {
            if !s.adaptive {
                return Vec::new();
            }
            while gap * step < least {
                step *= factor;
            }
        } else if s.adaptive && s.subdivide && major > 1 {
            while gap * step / factor >= least {
                step /= factor;
            }
        }
        // The visible part of the plane in lattice coordinates.
        let Some(seen) = frame.seen() else {
            return Vec::new();
        };
        let to_lattice = |p: (f64, f64)| {
            let v = sub(p, base);
            let det = cross(e1, e2);
            (cross(v, e2) / det, cross(e1, v) / det)
        };
        let (mut a0, mut a1, mut b0, mut b1) = (f64::MAX, f64::MIN, f64::MAX, f64::MIN);
        for corner in seen {
            let (a, b) = to_lattice(corner);
            (a0, a1, b0, b1) = (a0.min(a), a1.max(a), b0.min(b), b1.max(b));
        }
        let lines = ((a1 - a0) + (b1 - b0)) / step;
        if !lines.is_finite() || lines > MOST_LINES as f64 {
            return Vec::new();
        }
        let limits = (!s.beyond_limits).then_some(self.limits);
        let (width, height) = camera.size();
        let screen = (f64::from(width), f64::from(height));
        let mut minor = Vec::new();
        let mut majors = Vec::new();
        // Lines along e1, one per step of e2; then along e2.
        for (along, across, from, to, lo, hi) in
            [(e1, e2, a0, a1, b0, b1), (e2, e1, b0, b1, a0, a1)]
        {
            let first = (lo / step).ceil() as i64;
            let last = (hi / step).floor() as i64;
            for k in first..=last {
                let offset = scale(across, k as f64 * step);
                let start = add(add(base, offset), scale(along, from));
                let end = add(add(base, offset), scale(along, to));
                let Some((start, end)) = clip_to_limits(start, end, limits) else {
                    continue;
                };
                let Some((p, q)) = clip_to_screen(frame.screen(start), frame.screen(end), screen)
                else {
                    continue;
                };
                // Every GRIDMAJOR-th line drawn, counted from the base.
                let is_major = k.rem_euclid(i64::from(major)) == 0;
                let crisp = (p.0 - q.0).abs() < 1e-6 || (p.1 - q.1).abs() < 1e-6;
                let stroke = OverlayItem::Stroke {
                    points: vec![logical(p, ratio), logical(q, ratio)],
                    rgba: if is_major {
                        self.look.major
                    } else {
                        self.look.minor
                    },
                    width: 1.0,
                    dashed: false,
                    closed: false,
                    crisp,
                };
                if is_major {
                    majors.push(stroke);
                } else {
                    minor.push(stroke);
                }
            }
        }
        minor.extend(majors);
        minor
    }
}

/// The grid's lattice: its two steps in the XY plane. Rectangular, X and Y
/// by the grid's spacing (the snap's where it is zero); isometric, the two
/// axes of the current plane by the grid's Y spacing; both turned by the
/// snap's angle.
fn lattice(s: &GridSnap) -> ((f64, f64), (f64, f64)) {
    let spacing = |grid: f64, snap: f64| if grid > 0.0 { grid } else { snap };
    let gx = spacing(s.grid_spacing.0, s.snap_spacing.0);
    let gy = spacing(s.grid_spacing.1, s.snap_spacing.1);
    let turn = |degrees: f64, length: f64| {
        let a = degrees.to_radians() + s.snap_angle;
        (a.cos() * length, a.sin() * length)
    };
    if !s.isometric {
        return (turn(0.0, gx), turn(90.0, gy));
    }
    match s.isoplane {
        arq_core::IsoPlane::Left => (turn(90.0, gy), turn(150.0, gy)),
        arq_core::IsoPlane::Top => (turn(30.0, gy), turn(150.0, gy)),
        arq_core::IsoPlane::Right => (turn(30.0, gy), turn(90.0, gy)),
    }
}

/// How the XY plane falls on the screen: through the view's axes, then the
/// camera, in physical pixels.
struct Frame<'a> {
    view: View,
    right: [f64; 3],
    up: [f64; 3],
    camera: &'a Camera,
}

impl<'a> Frame<'a> {
    fn new(view: View, camera: &'a Camera) -> Option<Self> {
        // Seen edge on, the plane is no area on the screen.
        view.plane_point(0.0, 0.0)?;
        let (right, up) = view.axes();
        Some(Self {
            view,
            right,
            up,
            camera,
        })
    }

    fn screen(&self, (x, y): (f64, f64)) -> (f64, f64) {
        let across = x * self.right[0] + y * self.right[1];
        let up = x * self.up[0] + y * self.up[1];
        self.camera.to_screen(across, up)
    }

    /// The screen's corners on the plane.
    fn seen(&self) -> Option<[(f64, f64); 4]> {
        let (w, h) = self.camera.size();
        let (w, h) = (f64::from(w), f64::from(h));
        let corner = |sx: f64, sy: f64| {
            let (across, up) = self.camera.to_world(sx, sy);
            self.view.plane_point(across, up)
        };
        Some([
            corner(0.0, 0.0)?,
            corner(w, 0.0)?,
            corner(w, h)?,
            corner(0.0, h)?,
        ])
    }
}

/// The part of the segment from `a` to `b` within `limits`, when given.
fn clip_to_limits(
    a: (f64, f64),
    b: (f64, f64),
    limits: Option<((f64, f64), (f64, f64))>,
) -> Option<((f64, f64), (f64, f64))> {
    let Some(((x0, y0), (x1, y1))) = limits else {
        return Some((a, b));
    };
    clip(a, b, (x0.min(x1), y0.min(y1)), (x0.max(x1), y0.max(y1)))
}

/// The part of a segment in physical pixels on the screen, a pixel beyond.
fn clip_to_screen(
    a: (f64, f64),
    b: (f64, f64),
    (width, height): (f64, f64),
) -> Option<((f64, f64), (f64, f64))> {
    clip(a, b, (-1.0, -1.0), (width + 1.0, height + 1.0))
}

/// Liang–Barsky: the part of the segment inside the box from `low` to
/// `high`; `None` when none of it is.
fn clip(
    a: (f64, f64),
    b: (f64, f64),
    low: (f64, f64),
    high: (f64, f64),
) -> Option<((f64, f64), (f64, f64))> {
    let d = sub(b, a);
    let (mut t0, mut t1) = (0.0_f64, 1.0_f64);
    for (p, q) in [
        (-d.0, a.0 - low.0),
        (d.0, high.0 - a.0),
        (-d.1, a.1 - low.1),
        (d.1, high.1 - a.1),
    ] {
        if p == 0.0 {
            if q < 0.0 {
                return None;
            }
        } else {
            let t = q / p;
            if p < 0.0 {
                t0 = t0.max(t);
            } else {
                t1 = t1.min(t);
            }
        }
    }
    (t0 <= t1).then(|| (add(a, scale(d, t0)), add(a, scale(d, t1))))
}

fn logical(p: (f64, f64), ratio: f64) -> [f32; 2] {
    [(p.0 / ratio) as f32, (p.1 / ratio) as f32]
}

fn add(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    (a.0 + b.0, a.1 + b.1)
}

fn sub(a: (f64, f64), b: (f64, f64)) -> (f64, f64) {
    (a.0 - b.0, a.1 - b.1)
}

fn scale(a: (f64, f64), k: f64) -> (f64, f64) {
    (a.0 * k, a.1 * k)
}

fn cross(a: (f64, f64), b: (f64, f64)) -> f64 {
    a.0 * b.1 - a.1 * b.0
}

fn length(a: (f64, f64)) -> f64 {
    a.0.hypot(a.1)
}

#[cfg(test)]
#[path = "grid_tests.rs"]
pub(crate) mod tests;
