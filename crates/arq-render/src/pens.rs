//! A plot style table as a scene is drawn with it (ADR 0074 D10): each index
//! color's ink on white paper, and its width. The table goes into the scene,
//! as the layers' colors do, so whoever paints it, the CPU, the GPU or a
//! PDF, paints the same.
//!
//! True colors are not in a table: they are drawn as they are (D3).

use std::collections::HashMap;
use std::sync::Arc;

use arq_core::{Color, DrawItem, GradientFill, LineStyle, Lineweight, PlotStyleTable, Shape};

use crate::aci::aci_rgb_on;
use crate::scene::EntryStyle;

/// The paper it is plotted on.
const PAPER: [u8; 3] = [255; 3];

/// What a table makes of each color.
#[derive(Debug)]
pub(crate) struct Pens(Vec<(Color, Option<Lineweight>)>);

impl Pens {
    pub(crate) fn new(table: &PlotStyleTable) -> Self {
        let pen = |index| {
            // What has no color is drawn in 7, as `raster::ink` says.
            let index = if index == 0 { 7 } else { index };
            let pen = table.pen(index);
            let [r, g, b] = pen.ink(aci_rgb_on(index, PAPER));
            (Color::Rgb { r, g, b }, pen.lineweight)
        };
        Self((0..=255).map(pen).collect())
    }

    fn of(&self, color: Color) -> Option<&(Color, Option<Lineweight>)> {
        match color {
            Color::Rgb { .. } => None,
            Color::Index(index) => self.0.get(usize::from(index)),
            _ => self.0.first(),
        }
    }

    /// The color `color` is plotted in.
    pub(crate) fn color(&self, color: Color) -> Color {
        self.of(color).map_or(color, |(ink, _)| *ink)
    }

    /// The width what is of `color` is plotted with, when it is not its own.
    pub(crate) fn width(&self, color: Color) -> Option<Lineweight> {
        self.of(color).and_then(|(_, width)| *width)
    }
}

/// A style as the drawing has it, and as its table plots it.
type OwnAndPlotted = (Arc<EntryStyle>, Arc<EntryStyle>);

/// Gives entities the colors and widths of a table, those drawn alike still
/// sharing their style.
#[derive(Default)]
pub(crate) struct Plotted {
    /// Each style as wide as a pen, by the style it was.
    styles: HashMap<(*const EntryStyle, Lineweight), OwnAndPlotted>,
}

impl Plotted {
    /// `items` and the style they are drawn in as `pens` plot them; `global`
    /// is the drawing's linetype scale, already in `style`'s.
    pub(crate) fn apply(
        &mut self,
        pens: &Pens,
        items: &mut [DrawItem],
        style: Arc<EntryStyle>,
        global: f64,
    ) -> Arc<EntryStyle> {
        // The width its objects have, before any pen: a scene turned to
        // another view gives them theirs again.
        let own = style.unplotted.unwrap_or(style.lineweight);
        let mut widths = items
            .iter()
            .filter(|item| item.linetype.is_none())
            .map(|item| pens.width(item.color));
        let first = widths.next().flatten();
        let alike = widths.all(|width| width == first);
        // An entity of several colors: each of its parts, its own width.
        let mut parts: Vec<(Lineweight, Arc<LineStyle>)> = Vec::new();
        for item in &mut *items {
            let width = pens.width(item.color);
            if let Some(line) = &item.linetype {
                if let Some(width) = width.filter(|width| *width != line.lineweight) {
                    item.linetype = Some(Arc::new(LineStyle {
                        lineweight: width,
                        ..(**line).clone()
                    }));
                }
            } else if !alike {
                let width = width.unwrap_or(own);
                let found = parts.iter().find(|(w, _)| *w == width);
                let line = found.map(|(_, line)| line.clone()).unwrap_or_else(|| {
                    let line = Arc::new(LineStyle {
                        name: style.name.clone(),
                        scale: style.scale / global,
                        lineweight: width,
                        transparency: style.transparency,
                        layer: style.layer.clone(),
                    });
                    parts.push((width, line.clone()));
                    line
                });
                item.linetype = Some(line);
            }
            item.color = pens.color(item.color);
            if let Shape::Gradient(fill) = &mut item.shape {
                *fill = Arc::new(GradientFill {
                    gradient: fill.gradient.clone(),
                    colors: fill.colors.map(|color| pens.color(color)),
                });
            }
        }
        let width = first.filter(|_| alike).unwrap_or(own);
        if width == style.lineweight {
            return style;
        }
        let kept = self
            .styles
            .entry((Arc::as_ptr(&style), width))
            .or_insert_with(|| {
                let plotted = Arc::new(EntryStyle {
                    lineweight: width,
                    unplotted: Some(own),
                    ..(*style).clone()
                });
                // The one it was is kept, so nothing else takes its place
                // in memory while this is used.
                (style, plotted)
            });
        kept.1.clone()
    }
}

#[cfg(test)]
#[path = "pens_tests.rs"]
mod tests;
