//! The plan turned about the line of sight, as a viewport on a sheet may
//! show it (ADR 0072): the plan's own shapes turned, so its hatches, its
//! polylines' widths and its exact curves are drawn as in the plan.

use std::sync::Arc;

use arq_core::{DrawItem, GradientFill, Shape};
use arq_geometry::{Bounds2, Point2, Transform2};

/// `items` turned by `angle` radians about the origin; what goes out of
/// reach is left out.
pub(crate) fn turn(items: Vec<DrawItem>, angle: f64) -> Vec<DrawItem> {
    if angle == 0.0 {
        return items;
    }
    let Ok(t) = Transform2::rotation(Point2::ORIGIN, angle) else {
        return Vec::new();
    };
    items
        .into_iter()
        .filter_map(|item| {
            Some(DrawItem {
                shape: turned(&item.shape, t, angle)?,
                ..item
            })
        })
        .collect()
}

fn turned(shape: &Shape, t: Transform2, angle: f64) -> Option<Shape> {
    let point = |p: Point2| t.checked_apply_point(p).ok();
    Some(match shape {
        Shape::Edge(curve) => Shape::Edge(t.apply(curve).ok()?),
        Shape::Point(p) => Shape::Point(point(*p)?),
        Shape::Marker(m) => Shape::Marker(arq_core::Marker {
            at: point(m.at)?,
            ..*m
        }),
        Shape::Text(b) => Shape::Text(around(*b, t)?),
        Shape::Placeholder(b) => Shape::Placeholder(around(*b, t)?),
        Shape::Triangle([a, b, c]) => Shape::Triangle([point(*a)?, point(*b)?, point(*c)?]),
        Shape::Fill(area) => Shape::Fill(Arc::new(area.transformed(t)?)),
        Shape::Gradient(fill) => Shape::Gradient(Arc::new(GradientFill {
            gradient: fill.gradient.turned(Point2::ORIGIN, angle)?,
            colors: fill.colors,
        })),
        Shape::Pattern(pattern) => Shape::Pattern(Arc::new(pattern.turned(Point2::ORIGIN, angle)?)),
        curve => t.apply(&curve.curve()?).ok()?.into(),
    })
}

/// The box around a box turned.
fn around(b: Bounds2, t: Transform2) -> Option<Bounds2> {
    let (min, max) = (b.min(), b.max());
    let corner = |x, y| {
        let p = Point2::new(x, y).ok()?;
        t.checked_apply_point(p).ok()
    };
    let (a, c) = (corner(min.x(), min.y())?, corner(max.x(), max.y())?);
    let (b, d) = (corner(max.x(), min.y())?, corner(min.x(), max.y())?);
    Some(Bounds2::new(a, c).including(b).including(d))
}

#[cfg(test)]
#[path = "turned_tests.rs"]
mod tests;
