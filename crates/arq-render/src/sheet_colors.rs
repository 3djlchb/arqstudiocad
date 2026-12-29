//! Which colors a sheet shows, and in how many objects (ADR 0074 D3): those
//! a plot style table is made for.

use std::collections::{BTreeMap, HashSet};

use arq_core::{Color, EntityId, Shape};
use arq_geometry::{Bounds2, Point2, Tolerance};

use crate::scene::{Entry, shape_bounds};
use crate::sheet::{SheetScene, SheetWindow};

/// How many objects of a sheet show each color.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SheetColors {
    /// By their index color.
    pub indexed: BTreeMap<u8, usize>,
    /// With a true color, which a table does not change.
    pub true_colors: usize,
}

impl SheetScene {
    /// The colors of what the sheet shows, on the paper and in its viewports,
    /// an object of several in each of them and one that several viewports
    /// show, once. Of a sheet without a plot style table: with one, its
    /// objects are in the colors that gives them.
    pub fn colors(&self) -> SheetColors {
        let mut colors = SheetColors::default();
        let mut seen = HashSet::new();
        for entry in self.paper().entries() {
            count(entry, None, &mut seen, &mut colors);
        }
        for window in self.windows() {
            if let (Some(scene), Some(view)) = (self.scene_shown(window), view_of(window)) {
                for entry in scene.entries() {
                    count(entry, Some(view), &mut seen, &mut colors);
                }
            }
        }
        colors
    }
}

/// What of the drawing's plane `window` shows, if anything.
fn view_of(window: &SheetWindow) -> Option<Bounds2> {
    let ((x, y), factor) = window.view_plane();
    let center = window.viewport.center;
    let corner = |p: Point2| {
        let from = |at: f64, center: f64, middle: f64| middle + (at - center) / factor;
        Point2::new(from(p.x(), center.0, x), from(p.y(), center.1, y)).ok()
    };
    let (low, high) = (corner(window.place.min())?, corner(window.place.max())?);
    Some(Bounds2::new(low, high))
}

/// Counts the colors `entry` shows in `view`, those not `seen` of it yet.
fn count(
    entry: &Entry,
    view: Option<Bounds2>,
    seen: &mut HashSet<(EntityId, Option<u8>)>,
    colors: &mut SheetColors,
) {
    let mut one = |color: Color| {
        let index = match color {
            Color::Rgb { .. } => None,
            Color::Index(index @ 1..) => Some(index),
            // As it is drawn.
            _ => Some(7),
        };
        if seen.insert((entry.id, index)) {
            match index {
                Some(index) => *colors.indexed.entry(index).or_default() += 1,
                None => colors.true_colors += 1,
            }
        }
    };
    let tol = Tolerance::default();
    for item in &entry.items {
        let drawn = !matches!(item.shape, Shape::Edge(_) | Shape::Text(_));
        if !drawn || view.is_some_and(|view| !shape_bounds(&item.shape).intersects(view, tol)) {
            continue;
        }
        match &item.shape {
            Shape::Gradient(fill) => fill.colors.iter().for_each(|color| one(*color)),
            _ => one(item.color),
        }
    }
}

#[cfg(test)]
#[path = "sheet_colors_tests.rs"]
mod tests;
