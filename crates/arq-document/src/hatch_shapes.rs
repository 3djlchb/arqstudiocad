//! What a hatch of the drawing fills (ADR 0070 D3), from what the codec
//! reads: its boundary's curves joined into closed loops, and its pattern's
//! line families as they lie in the world.

use std::collections::VecDeque;
use std::f64::consts::PI;

use acadrust::entities::{Hatch, HatchStyleType};
use acadrust::types::{Transform, Vector3};
use acadrust::xdata::XDataValue;
use arq_geometry::{
    Bounds2, Geometry2, Gradient, GradientFigure, Islands, PatternLine, Point2, Vector2,
};

use crate::drawing::ocs_to_world;
use crate::entity::Color;
use crate::ocs::PlanNormal;
use crate::translate::color_from_codec;

/// Two ends this near, for the size of their boundary, are one point.
const NEAR: f64 = 1e-6;

/// Which of the areas inside one another `hatch` fills.
pub(crate) fn islands_of(hatch: &Hatch) -> Islands {
    match hatch.style {
        HatchStyleType::Normal => Islands::Normal,
        HatchStyleType::Outer => Islands::Outer,
        HatchStyleType::Ignore => Islands::Ignore,
    }
}

/// The families of `hatch`'s pattern, which it keeps already scaled, turned
/// and moved to its origin. One that says nothing finite is left out.
pub(crate) fn families_of(hatch: &Hatch, normal: PlanNormal) -> Vec<PatternLine> {
    hatch
        .pattern
        .lines
        .iter()
        .filter_map(|line| {
            let (x, y, _) = normal.map_point(line.base_point.x, line.base_point.y, 0.0);
            let (to_x, to_y, _) = normal.map_point(line.offset.x, line.offset.y, 0.0);
            PatternLine::with_offset(
                normal.map_angle(line.angle),
                Point2::new(x, y).ok()?,
                Vector2::new(to_x, to_y).ok()?,
                line.dash_lengths.clone(),
            )
            .ok()
        })
        .collect()
}

/// The application a hatch keeps the color behind its pattern under.
pub(crate) const BACKGROUND: &str = "HATCHBACKGROUNDCOLOR";

/// The color under `hatch`'s pattern, as it is stored: ByLayer, ByBlock, an
/// index or RGB; `None` when it has none.
pub(crate) fn background_of(hatch: &Hatch) -> Option<Color> {
    let values = &hatch.common.extended_data.get_record(BACKGROUND)?.values;
    let raw = values.iter().find_map(|value| match value {
        XDataValue::Integer32(raw) => Some(*raw),
        _ => None,
    })?;
    color_of_code(raw)
}

/// The color `raw` says, in the form of [`color_code`](crate::hatch_made::color_code).
pub(crate) fn color_of_code(raw: i32) -> Option<Color> {
    // How the color is given, and it.
    let [by, r, g, b] = raw.to_be_bytes();
    match by {
        0xC0 => Some(Color::ByLayer),
        0xC1 => Some(Color::ByBlock),
        0xC2 => Some(Color::Rgb { r, g, b }),
        0xC3 if b > 0 => Some(Color::Index(b)),
        _ => None,
    }
}

/// The two colors of `hatch`'s gradient, as they are stored; `None` without
/// any. One of a single color keeps its lighter or darker one too.
pub(crate) fn colors_of(hatch: &Hatch) -> Option<[Color; 2]> {
    let colors = &hatch.gradient_color.colors;
    let (first, last) = (colors.first()?, colors.last()?);
    Some([first, last].map(|entry| color_from_codec(entry.color)))
}

/// The gradient of `hatch` as it lies in the world. A name nobody knows is
/// drawn as the plain one, from one side to the other.
pub(crate) fn gradient_of(hatch: &Hatch, normal: PlanNormal) -> Gradient {
    let own = &hatch.gradient_color;
    let (figure, inverted) = figure_of(&own.name);
    Gradient {
        figure,
        inverted,
        angle: normal.map_angle(own.angle),
        mirrored: normal == PlanNormal::Down,
        shift: own.shift,
    }
}

/// The figure a gradient's name says, and whether its colors change places.
pub(crate) fn figure_of(name: &str) -> (GradientFigure, bool) {
    let name = name.to_ascii_uppercase();
    let (inverted, plain) = match name.strip_prefix("INV") {
        Some(plain) => (true, plain),
        None => (false, name.as_str()),
    };
    let figure = match plain {
        "CYLINDER" => GradientFigure::Cylinder,
        "SPHERICAL" => GradientFigure::Spherical,
        "HEMISPHERICAL" => GradientFigure::Hemispherical,
        "CURVED" => GradientFigure::Curved,
        _ => GradientFigure::Linear,
    };
    (figure, inverted)
}

/// The name a gradient has in a file, which [`figure_of`] reads.
pub(crate) fn name_of(figure: GradientFigure, inverted: bool) -> String {
    let plain = match figure {
        GradientFigure::Linear => return "LINEAR".to_owned(),
        GradientFigure::Cylinder => "CYLINDER",
        GradientFigure::Spherical => "SPHERICAL",
        GradientFigure::Hemispherical => "HEMISPHERICAL",
        GradientFigure::Curved => "CURVED",
    };
    format!("{}{plain}", if inverted { "INV" } else { "" })
}

/// Turns `hatch`'s gradient half round if `t`, about to be applied to it,
/// is a mirror: what is up in the figure is a quarter turn from its angle,
/// so mirroring that angle, as the codec does, leaves upside down a figure
/// that has a top. The other figures look alike either way.
pub(crate) fn keep_upright(hatch: &mut Hatch, t: &Transform) {
    let own = &hatch.gradient_color;
    let has_top = matches!(
        figure_of(&own.name).0,
        GradientFigure::Hemispherical | GradientFigure::Curved
    );
    if !own.enabled || !has_top {
        return;
    }
    let ocs = ocs_to_world(hatch.normal);
    let (sin, cos) = own.angle.sin_cos();
    let placed = |x, y| t.apply_rotation(ocs.apply(Vector3::new(x, y, 0.0)));
    let normal = t.apply_rotation(hatch.normal);
    if normal.cross(&placed(cos, sin)).dot(&placed(-sin, cos)) < 0.0 {
        hatch.gradient_color.angle += PI;
    }
}

/// Curves joined one after another: the vertices they pass, each with the
/// bulge of what leaves it, and where they end.
struct Run {
    vertices: Vec<(Point2, f64)>,
    end: Point2,
}

impl Run {
    /// `curve`, the way it is stored; an ellipse or a spline by the points
    /// it is drawn with.
    fn of(curve: &Geometry2) -> Option<Self> {
        let through = |points: &[Point2]| {
            let (&end, before) = points.split_last()?;
            Some(Self {
                vertices: before.iter().map(|&p| (p, 0.0)).collect(),
                end,
            })
        };
        match curve {
            Geometry2::Line(l) => through(&[l.start(), l.end()]),
            // In two halves: a bulge cannot say a whole turn.
            Geometry2::Circle(c) => {
                let west = c.point_at(0.5);
                Some(Self {
                    vertices: vec![(c.point_at(0.0), 1.0), (west, 1.0)],
                    end: c.point_at(0.0),
                })
            }
            Geometry2::Arc(a) => {
                let bulge = (a.sweep() / 8.0).tan();
                Some(Self {
                    vertices: vec![(a.start_point(), bulge), (a.midpoint(), bulge)],
                    end: a.end_point(),
                })
            }
            Geometry2::Ellipse(e) => through(&e.flatten()),
            Geometry2::Spline(s) => through(s.flatten()),
        }
    }

    fn start(&self) -> Point2 {
        self.vertices.first().map_or(self.end, |&(p, _)| p)
    }

    /// The same, run from its end.
    fn reversed(self) -> Self {
        let start = self.start();
        let mut vertices = Vec::with_capacity(self.vertices.len());
        let mut from = self.end;
        for &(p, bulge) in self.vertices.iter().rev() {
            vertices.push((from, -bulge));
            from = p;
        }
        Self {
            vertices,
            end: start,
        }
    }

    /// Goes on along `next`, whichever way it starts nearer.
    fn append(&mut self, next: Self) {
        let next = if next.end.distance_to(self.end) < next.start().distance_to(self.end) {
            next.reversed()
        } else {
            next
        };
        // A gap between them is closed straight.
        if next.start() != self.end {
            self.vertices.push((self.end, 0.0));
        }
        self.end = next.end;
        self.vertices.extend(next.vertices);
    }
}

/// The closed loops `curves`, those of one path of a boundary, make. They
/// come in order and end to end, though not all the same way round; where
/// one does not follow, the one that does is looked for, and a gap is closed
/// straight. A path of several loops gives them all.
pub(crate) fn loops_of(curves: &[Geometry2]) -> Vec<Vec<(Point2, f64)>> {
    let Some(extent) = curves.iter().map(Geometry2::bounds).reduce(Bounds2::union) else {
        return Vec::new();
    };
    let near = NEAR * extent.width().max(extent.height());
    let touch = |a: Point2, b: Point2| a.distance_to(b) <= near;
    let mut rest: VecDeque<Run> = curves.iter().filter_map(Run::of).collect();
    let mut loops = Vec::new();
    while let Some(first) = rest.pop_front() {
        let meets = |run: &Run, p: Point2| touch(run.start(), p) || touch(run.end, p);
        // The way round that the next one follows.
        let turned = rest
            .front()
            .is_some_and(|next| !meets(next, first.end) && meets(next, first.start()));
        let mut run = if turned { first.reversed() } else { first };
        while !touch(run.start(), run.end) {
            let place = rest.iter().position(|r| meets(r, run.end)).unwrap_or(0);
            let Some(next) = rest.remove(place) else {
                break;
            };
            run.append(next);
        }
        // Closed within the tolerance: the last segment is not needed.
        if run.end != run.start() && !touch(run.start(), run.end) {
            run.vertices.push((run.end, 0.0));
        }
        loops.push(run.vertices);
    }
    loops
}

#[cfg(test)]
#[path = "hatch_shapes_tests.rs"]
mod tests;
