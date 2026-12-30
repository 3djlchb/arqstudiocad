//! A plot style table as a scene is drawn with it (ADR 0074 D10): each index
//! color's ink on white paper, and its width. The table goes into the scene,
//! as the layers' colors do, so whoever paints it, the CPU, the GPU or a
//! PDF, paints the same.
//!
//! True colors are not in a table: they are drawn as they are (D3).

use std::collections::HashMap;
use std::sync::Arc;

use arq_core::{
    Color, DrawItem, GradientFill, LineStyle, Lineweight, PlotLine, PlotStyleTable, Shape,
};

use crate::aci::aci_rgb_on;
use crate::scene::EntryStyle;

/// The paper it is plotted on.
const PAPER: [u8; 3] = [255; 3];

/// How a table draws lines: as wide, when not as the object says, and with
/// that linetype, ends and corners.
type Look = (Option<Lineweight>, Option<Arc<PlotLine>>);

/// What a table makes of each color.
#[derive(Debug)]
pub(crate) struct Pens(Vec<(Color, Look)>);

impl Pens {
    pub(crate) fn new(table: &PlotStyleTable) -> Self {
        // Those that draw lines alike share it.
        let mut lines: Vec<Arc<PlotLine>> = Vec::new();
        let mut shared = |line: PlotLine| {
            if line.is_the_objects() {
                return None;
            }
            let found = lines.iter().find(|kept| ***kept == line).cloned();
            Some(found.unwrap_or_else(|| {
                lines.push(Arc::new(line));
                lines[lines.len() - 1].clone()
            }))
        };
        let pen = |index| {
            // What has no color is drawn in 7, as `raster::ink` says.
            let index = if index == 0 { 7 } else { index };
            let pen = table.pen(index);
            let [r, g, b] = pen.ink(aci_rgb_on(index, PAPER));
            (Color::Rgb { r, g, b }, (pen.lineweight, shared(pen.line)))
        };
        Self((0..=255).map(pen).collect())
    }

    fn of(&self, color: Color) -> Option<&(Color, Look)> {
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
        self.of(color).and_then(|(_, (width, _))| *width)
    }

    /// How the lines of `color` are plotted.
    fn look(&self, color: Color) -> &Look {
        const OWN: &Look = &(None, None);
        self.of(color).map_or(OWN, |(_, look)| look)
    }
}

/// A style as the drawing has it, and as its table plots it.
type OwnAndPlotted = (Arc<EntryStyle>, Arc<EntryStyle>);

/// Gives entities the colors and widths of a table, those drawn alike still
/// sharing their style.
#[derive(Default)]
pub(crate) struct Plotted {
    /// Each style with the width and the lines of a pen, by the style it
    /// was and them.
    styles: HashMap<(*const EntryStyle, Lineweight, Option<*const PlotLine>), OwnAndPlotted>,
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
        let mut looks = items
            .iter()
            .filter(|item| item.linetype.is_none())
            .map(|item| pens.look(item.color));
        let first = looks.next();
        let alike = looks.all(|look| Some(look) == first);
        // An entity of several colors: each of its parts, its own look.
        let mut parts: Vec<(&Look, Arc<LineStyle>)> = Vec::new();
        for item in &mut *items {
            let look = pens.look(item.color);
            if let Some(line) = &item.linetype {
                let lineweight = look.0.unwrap_or(line.lineweight);
                if (lineweight, &look.1) != (line.lineweight, &line.plotted) {
                    item.linetype = Some(Arc::new(LineStyle {
                        lineweight,
                        plotted: look.1.clone(),
                        ..(**line).clone()
                    }));
                }
            } else if !alike {
                let found = parts.iter().find(|(l, _)| *l == look);
                let line = found.map(|(_, line)| line.clone()).unwrap_or_else(|| {
                    let line = Arc::new(LineStyle {
                        name: style.name.clone(),
                        scale: style.scale / global,
                        lineweight: look.0.unwrap_or(own),
                        transparency: style.transparency,
                        layer: style.layer.clone(),
                        plotted: look.1.clone(),
                    });
                    parts.push((look, line.clone()));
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
        let (width, line) = first.filter(|_| alike).cloned().unwrap_or_default();
        let width = width.unwrap_or(own);
        if width == style.lineweight && line == style.plotted {
            return style;
        }
        let kept = self
            .styles
            .entry((Arc::as_ptr(&style), width, line.as_ref().map(Arc::as_ptr)))
            .or_insert_with(|| {
                let plotted = Arc::new(EntryStyle {
                    lineweight: width,
                    unplotted: Some(own),
                    plotted: line,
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
