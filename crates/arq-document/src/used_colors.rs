//! The colors a drawing uses, for the color selector's first tab (ADR 0071).

use std::collections::HashMap;

use acadrust::EntityType;

use crate::document::Document;
use crate::entity::Color;
use crate::hatch_shapes::{background_of, colors_of};
use crate::translate::color_from_codec;

/// A color the drawing uses, and how much.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct UsedColor {
    /// An index or RGB.
    pub color: Color,
    /// How many layers have it.
    pub layers: usize,
    /// How many objects have it of their own, in model space, in a layout or
    /// inside a block.
    pub objects: usize,
}

impl Document {
    /// The colors the layers have, and those the objects have of their own:
    /// a hatch's gradient and background too. In the order they are found,
    /// the layers' first. ByLayer, ByBlock and no color are left out. Read
    /// from the engine's records, without building an entity.
    pub fn used_colors(&self) -> Vec<UsedColor> {
        let mut found = Found::default();
        for layer in self.layers() {
            if let Some(used) = found.of(layer.color()) {
                used.layers += 1;
            }
        }
        for entity in self.cad().entities() {
            let own = color_from_codec(entity.common().color);
            let (first, second) = match entity {
                EntityType::Hatch(hatch) => match colors_of(hatch) {
                    // A gradient's own color is not seen: its two are.
                    Some([first, last]) if hatch.gradient_color.enabled => (first, Some(last)),
                    _ => (own, background_of(hatch)),
                },
                _ => (own, None),
            };
            // An object that has a color twice is counted once.
            let second = second.filter(|color| *color != first);
            for color in std::iter::once(first).chain(second) {
                if let Some(used) = found.of(color) {
                    used.objects += 1;
                }
            }
        }
        found.colors
    }
}

/// The colors found so far, and where each one is.
#[derive(Default)]
struct Found {
    colors: Vec<UsedColor>,
    at: HashMap<Color, usize>,
}

impl Found {
    /// The count of `color`, `None` for one that is not of its own.
    fn of(&mut self, color: Color) -> Option<&mut UsedColor> {
        if !matches!(color, Color::Index(_) | Color::Rgb { .. }) {
            return None;
        }
        let at = *self.at.entry(color).or_insert_with(|| {
            self.colors.push(UsedColor {
                color,
                layers: 0,
                objects: 0,
            });
            self.colors.len() - 1
        });
        self.colors.get_mut(at)
    }
}

#[cfg(test)]
#[path = "used_colors_tests.rs"]
mod tests;
