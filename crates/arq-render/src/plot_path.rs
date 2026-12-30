//! Lines on their way to a [`PlotSink`]: those drawn alike are gathered in
//! one path, and one that begins where the last ended goes on from it, so a
//! wall's corners are corners and a file of 100,000 lines says its color
//! once.

use std::sync::Arc;

use arq_core::PlotEnd;

use crate::plot::{PlotInk, PlotInside, PlotSink, PlotStep, PlotStroke, cut};

/// The most steps gathered in a path: a reader takes longer over one path
/// that is ten times as long than over ten.
const MOST_STEPS: usize = 4_000;
/// Two points nearer than this are one.
const SAME: f64 = 1e-6;
/// How long a dot is: as wide as its line, its ends make it a square, but a
/// line of no length has no direction to draw them.
const DOT_LENGTH: f64 = 0.01;
/// Beyond how many points a curve is no longer given whole: a reader keeps
/// its places with seven digits.
const FARTHEST: f64 = 20_000.0;

/// Where on the paper lines are drawn.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Reach([f64; 4]);

impl Reach {
    /// `pad` points around `seen`.
    pub(crate) fn around(seen: [f64; 4], pad: f64) -> Self {
        let [x0, y0, x1, y1] = seen;
        Self([x0 - pad, y0 - pad, x1 + pad, y1 + pad])
    }

    pub(crate) fn cut(&self, a: (f64, f64), b: (f64, f64)) -> Option<((f64, f64), (f64, f64))> {
        cut(a, b, self.0)
    }

    /// Whether a round curve in view, this large, is given whole.
    pub(crate) fn keeps(&self, radius: f64) -> bool {
        radius <= FARTHEST
    }

    pub(crate) fn near(&self, p: (f64, f64)) -> bool {
        p.0.abs() <= FARTHEST && p.1.abs() <= FARTHEST
    }
}

/// A circle or an ellipse on the paper: its middle and its two half axes.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Ends {
    pub(crate) center: (f64, f64),
    pub(crate) u: (f64, f64),
    pub(crate) v: (f64, f64),
}

impl Ends {
    pub(crate) fn arc(center: (f64, f64), radius: f64) -> Self {
        Self {
            center,
            u: (radius, 0.0),
            v: (0.0, radius),
        }
    }

    /// Its point at `t` radians, and which way it goes there.
    pub(crate) fn at(&self, t: f64) -> ((f64, f64), (f64, f64)) {
        let (sin, cos) = t.sin_cos();
        let (u, v, c) = (self.u, self.v, self.center);
        (
            (c.0 + u.0 * cos + v.0 * sin, c.1 + u.1 * cos + v.1 * sin),
            (v.0 * cos - u.0 * sin, v.1 * cos - u.1 * sin),
        )
    }
}

#[derive(Clone, PartialEq)]
enum Style {
    Line(PlotStroke),
    Area,
}

/// The lines and triangles gathered, all of one style.
pub(crate) struct Strokes<'a> {
    sink: &'a mut dyn PlotSink,
    layer: Option<Arc<str>>,
    ink: PlotInk,
    style: Style,
    path: Vec<PlotStep>,
    /// Where the line being gathered began, and where it is.
    began: Option<[f64; 2]>,
    at: [f64; 2],
}

impl<'a> Strokes<'a> {
    pub(crate) fn new(sink: &'a mut dyn PlotSink) -> Self {
        sink.layer(None);
        Self {
            sink,
            layer: None,
            ink: PlotInk {
                rgb: [0; 3],
                opacity: 255,
            },
            style: Style::Area,
            path: Vec::new(),
            began: None,
            at: [0.0; 2],
        }
    }

    /// The sink, for a mark on `layer` over all that was gathered.
    pub(crate) fn on(&mut self, layer: Option<&Arc<str>>) -> &mut dyn PlotSink {
        self.flush();
        self.set_layer(layer);
        self.sink
    }

    fn set_layer(&mut self, layer: Option<&Arc<str>>) {
        if self.layer.as_ref() != layer {
            self.layer = layer.cloned();
            self.sink.layer(self.layer.as_deref());
        }
    }

    fn set(&mut self, layer: Option<&Arc<str>>, ink: PlotInk, style: Style) {
        if self.layer.as_ref() != layer || self.ink != ink || self.style != style {
            self.flush();
            self.set_layer(layer);
            (self.ink, self.style) = (ink, style);
        }
    }

    /// What follows is drawn on `layer`, in `ink`, as `stroke` says.
    pub(crate) fn style(&mut self, layer: Option<&Arc<str>>, ink: PlotInk, stroke: PlotStroke) {
        self.set(layer, ink, Style::Line(stroke));
    }

    /// A filled triangle.
    pub(crate) fn triangle(
        &mut self,
        layer: Option<&Arc<str>>,
        ink: PlotInk,
        [a, b, c]: [(f64, f64); 3],
    ) {
        self.set(layer, ink, Style::Area);
        let twice = (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0);
        if twice == 0.0 {
            return;
        }
        // All turning the same way: one over another is still inside.
        let (b, c) = if twice > 0.0 { (b, c) } else { (c, b) };
        self.path.extend([
            PlotStep::Move(a.into()),
            PlotStep::Line(b.into()),
            PlotStep::Line(c.into()),
            PlotStep::Close,
        ]);
        self.flush_long();
    }

    pub(crate) fn line(&mut self, a: (f64, f64), b: (f64, f64)) {
        self.from(a);
        self.path.push(PlotStep::Line(b.into()));
        self.at = b.into();
    }

    pub(crate) fn bezier(&mut self, a: (f64, f64), p: (f64, f64), q: (f64, f64), b: (f64, f64)) {
        self.from(a);
        self.path
            .push(PlotStep::Curve(p.into(), q.into(), b.into()));
        self.at = b.into();
    }

    /// The part of `round` from `start` on, `sweep` radians of it: each
    /// quarter a curve, a hundred-thousandth of its size away from it at
    /// most.
    pub(crate) fn curve(&mut self, round: &Ends, start: f64, sweep: f64) {
        let quarters = (sweep.abs() / std::f64::consts::FRAC_PI_4 - 1e-9).ceil();
        let n = (quarters as usize).clamp(1, 1_000);
        let step = sweep / n as f64;
        let handle = 4.0 / 3.0 * (step / 4.0).tan();
        let (mut a, mut va) = round.at(start);
        for i in 1..=n {
            let (b, vb) = round.at(start + step * i as f64);
            self.bezier(
                a,
                (a.0 + va.0 * handle, a.1 + va.1 * handle),
                (b.0 - vb.0 * handle, b.1 - vb.1 * handle),
                b,
            );
            (a, va) = (b, vb);
        }
    }

    /// A dot at `p` of a line that goes `way`.
    pub(crate) fn dot(&mut self, p: (f64, f64), way: (f64, f64)) {
        let length = way.0.hypot(way.1);
        let (x, y) = if length > 0.0 && length.is_finite() {
            (way.0 / length, way.1 / length)
        } else {
            (1.0, 0.0)
        };
        // A line that ends where it says is as long as its dots are wide.
        let half = match &self.style {
            Style::Line(stroke) if stroke.end == PlotEnd::Butt => stroke.width / 2.0,
            _ => DOT_LENGTH / 2.0,
        };
        self.line(
            (p.0 - x * half, p.1 - y * half),
            (p.0 + x * half, p.1 + y * half),
        );
    }

    /// Goes on from `a`: from where the line is, or beginning another.
    fn from(&mut self, a: (f64, f64)) {
        let a: [f64; 2] = a.into();
        if self.began.is_some() && same(a, self.at) {
            return;
        }
        self.end_line();
        self.flush_long();
        self.path.push(PlotStep::Move(a));
        (self.began, self.at) = (Some(a), a);
    }

    /// Ends the line being gathered; closed when it came back, so that its
    /// first corner is as the others.
    fn end_line(&mut self) {
        let Some(began) = self.began.take() else {
            return;
        };
        let steps = self.path.iter().rev();
        let steps = steps
            .take_while(|step| !matches!(step, PlotStep::Move(_)))
            .count();
        if !same(began, self.at) || steps < 2 {
            return;
        }
        if steps > 2 && matches!(self.path.last(), Some(PlotStep::Line(_))) {
            self.path.pop();
        }
        self.path.push(PlotStep::Close);
    }

    /// Ends an entity: a translucent one is a mark of its own.
    pub(crate) fn end_object(&mut self) {
        if self.ink.opacity < 255 {
            self.flush();
        }
    }

    fn flush_long(&mut self) {
        if self.ink.opacity == 255 && self.path.len() >= MOST_STEPS {
            self.flush();
        }
    }

    /// Gives the sink what was gathered.
    pub(crate) fn flush(&mut self) {
        self.end_line();
        if self.path.is_empty() {
            return;
        }
        match self.style {
            Style::Line(stroke) => self.sink.stroke(self.ink, stroke, &self.path),
            Style::Area => self.sink.fill(self.ink, &self.path, PlotInside::Any),
        }
        self.path.clear();
    }
}

fn same(a: [f64; 2], b: [f64; 2]) -> bool {
    (a[0] - b[0]).abs() < SAME && (a[1] - b[1]).abs() < SAME
}
