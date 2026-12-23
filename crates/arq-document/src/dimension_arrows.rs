//! Arrowheads with a color of their own (ADR 0059 delivery 8, the
//! maintainer's choice, 2026-12-23). AutoCAD has no variable for it: an
//! arrow takes the dimension line's (DIMCLRD). What it does let a style
//! name is any block of the drawing as its arrow (DIMBLK), so an arrow in
//! a color of its own is a block of the drawing whose lines carry that
//! color: `Arrow_Open_1` is the open arrow in red, `Arrow_ClosedFilled_`
//! `255-128-0` the closed filled one in a true color. AutoCAD shows such a
//! style's arrows as User Arrow, and draws them in their color.
//!
//! Here the block is read back as its arrow and its color, by its name and
//! by what it holds: one changed since is a block like any other. The
//! generator draws the arrow itself, not the block, so that it is exactly
//! the uncolored one in another color.

use std::collections::HashSet;

use acadrust::xdata::XDataValue;
use acadrust::{CadDocument, EntityType, Handle};

use crate::dimension_block::arrow_block;
use crate::dimension_properties::{DIMENSION_ARROWS, arrow_block_name, arrow_name};
use crate::dimension_style::overrides;
use crate::document::Document;
use crate::entity::Color;
use crate::error::{DocumentError, DocumentResult};
use crate::translate::color_to_codec;

/// What the blocks' names start with: no underscore, which AutoCAD keeps
/// for its own arrows.
const PREFIX: &str = "Arrow_";
/// The closed filled arrow in a block's name: AutoCAD's own has none.
const CLOSED_FILLED: &str = "ClosedFilled";

/// A color as an arrow's block name tells it; `None` for one an arrow
/// cannot have apart from its line: ByBlock is the line's there.
fn color_word(color: Color) -> Option<String> {
    match color {
        Color::ByLayer => Some("ByLayer".to_owned()),
        Color::Index(i) => Some(i.to_string()),
        Color::Rgb { r, g, b } => Some(format!("{r}-{g}-{b}")),
        Color::ByBlock | Color::None => None,
    }
}

fn read_color(word: &str) -> Option<Color> {
    if word.eq_ignore_ascii_case("ByLayer") {
        return Some(Color::ByLayer);
    }
    let parts: Vec<u8> = word
        .split('-')
        .map(|n| n.parse().ok())
        .collect::<Option<_>>()?;
    match parts[..] {
        [i] => Color::index(i).ok(),
        [r, g, b] => Some(Color::Rgb { r, g, b }),
        _ => None,
    }
}

/// `color` as an arrow's own: none for ByBlock, which is its line's.
pub(crate) fn own_color(color: Option<Color>) -> Option<Color> {
    color.filter(|&c| color_word(c).is_some())
}

/// Whether arrow `name` can have a color: AutoCAD's own that draw
/// something; a user's block has the colors it was drawn with.
pub(crate) fn takes_color(name: &str) -> bool {
    !name.eq_ignore_ascii_case("_NONE")
        && DIMENSION_ARROWS
            .iter()
            .any(|a| a.eq_ignore_ascii_case(name))
}

/// The block of arrow `name` in `color`.
fn colored_name(name: &str, color: Color) -> Option<String> {
    let kind = match arrow_block_name(name) {
        Some(block) => block.trim_start_matches('_'),
        None => CLOSED_FILLED,
    };
    Some(format!("{PREFIX}{kind}_{}", color_word(color)?))
}

/// The arrow, as [`DIMENSION_ARROWS`] spells it, and the color block `name`
/// stands for: its name tells them and what it holds is in that color.
pub(crate) fn colored_arrow(cad: &CadDocument, name: &str) -> Option<(&'static str, Color)> {
    let start = name.get(..PREFIX.len())?;
    if !start.eq_ignore_ascii_case(PREFIX) {
        return None;
    }
    let (kind, word) = name[PREFIX.len()..].rsplit_once('_')?;
    let color = read_color(word)?;
    let arrow = DIMENSION_ARROWS.into_iter().find(|a| {
        takes_color(a)
            && arrow_block_name(a)
                .map_or(CLOSED_FILLED, |b| b.trim_start_matches('_'))
                .eq_ignore_ascii_case(kind)
    })?;
    // The line behind an open arrow or a dot is the dimension line's.
    let codec = color_to_codec(color);
    let mut found = false;
    for e in cad.entities_in_block(name) {
        let own = e.as_entity().common().color;
        found |= own == codec;
        if own != codec && own != acadrust::Color::ByBlock {
            return None;
        }
    }
    found.then_some((arrow, color))
}

/// Arrow block `name` as the arrow it is, whatever its color.
pub(crate) fn plain_arrow(cad: &CadDocument, name: &str) -> String {
    colored_arrow(cad, name).map_or_else(|| arrow_name(name), |(a, _)| a.to_owned())
}

/// The color arrow `end` of `names` has, which another put there keeps:
/// its own, or the other end's when it is one that takes none.
pub(crate) fn color_at(cad: &CadDocument, names: &[String; 2], end: usize) -> Option<Color> {
    let color = |i: usize| colored_arrow(cad, &names[i]).map(|(_, c)| c);
    color(end).or_else(|| {
        (!takes_color(&names[end]))
            .then(|| color(1 - end))
            .flatten()
    })
}

/// A style's arrows and the color they share: `None` as
/// the dimension line. Two colors, which another program may give, leave
/// both arrows as the blocks they are.
pub(crate) fn arrows_and_color(
    cad: &CadDocument,
    names: &[String; 2],
) -> ([String; 2], Option<Color>) {
    let plain = [arrow_name(&names[0]), arrow_name(&names[1])];
    let told = [colored_arrow(cad, &names[0]), colored_arrow(cad, &names[1])];
    let color = match told {
        [Some((_, a)), Some((_, b))] if a == b => a,
        [Some((_, c)), None] if !takes_color(&plain[1]) => c,
        [None, Some((_, c))] if !takes_color(&plain[0]) => c,
        _ => return (plain, None),
    };
    let [first, second] = plain;
    let named = |told: Option<(&str, Color)>, name| told.map_or(name, |(a, _)| a.to_owned());
    ([named(told[0], first), named(told[1], second)], Some(color))
}

impl Document {
    /// Refuses `color` for arrow `name` when the drawing has a block of
    /// that arrow's name which is not one: never written over.
    pub(crate) fn check_arrow_color(&self, name: &str, color: Option<Color>) -> DocumentResult<()> {
        let Some(block) = own_color(color)
            .filter(|_| takes_color(name))
            .and_then(|c| colored_name(name, c))
        else {
            return Ok(());
        };
        if self.cad().block_records.get(&block).is_some()
            && colored_arrow(self.cad(), &block).is_none()
        {
            return Err(DocumentError::UnsupportedOperation(format!(
                "block {block:?} of the drawing is not that arrow"
            )));
        }
        Ok(())
    }

    /// The block of arrow `name` in `color`, and its name, made when the
    /// drawing has none; `None` when the arrow takes the line's color. The
    /// caller has checked it ([`Self::check_arrow_color`]).
    pub(crate) fn colored_arrow_block(
        &mut self,
        name: &str,
        color: Option<Color>,
    ) -> DocumentResult<Option<(Handle, String)>> {
        let Some(color) = own_color(color).filter(|_| takes_color(name)) else {
            return Ok(None);
        };
        let Some(block) = colored_name(name, color) else {
            return Ok(None);
        };
        if let Some(record) = self.cad().block_records.get(&block) {
            return Ok(Some((record.handle, record.name.clone())));
        }
        let mut parts = arrow_block(self.cad(), name).unwrap_or_default();
        for part in &mut parts {
            part.as_entity_mut().common_mut().color = color_to_codec(color);
        }
        // AutoCAD ends the dimension line at the tail of an arrow it does
        // not know, which its own open arrow and dot are drawn through: the
        // block brings that line, in the dimension line's color.
        if ["_OPEN", "_DOT"]
            .iter()
            .any(|a| a.eq_ignore_ascii_case(name))
        {
            let mut line = acadrust::entities::Line::from_points(
                acadrust::types::Vector3::new(-1.0, 0.0, 0.0),
                acadrust::types::Vector3::new(0.0, 0.0, 0.0),
            );
            line.common.layer = "0".to_owned();
            line.common.color = acadrust::Color::ByBlock;
            line.common.linetype = "ByBlock".to_owned();
            line.common.line_weight = acadrust::types::LineWeight::ByBlock;
            parts.push(EntityType::Line(line));
        }
        let owner = self.add_block_record(&block, acadrust::types::Vector3::new(0.0, 0.0, 0.0))?;
        for part in parts {
            self.add_copy(part, owner)?;
        }
        Ok(Some((owner, block)))
    }

    /// The blocks the drawing's dimension styles, dimensions and leaders
    /// name as their arrows, whether or not any is drawn with them.
    pub(crate) fn blocks_as_arrows(&self) -> HashSet<String> {
        let cad = self.cad();
        let mut named: HashSet<Handle> = HashSet::new();
        for s in cad.dim_styles.iter() {
            named.extend([s.dimblk, s.dimblk1, s.dimblk2, s.dimldrblk]);
        }
        for e in cad.entities() {
            let data = match e {
                EntityType::Dimension(d) => &d.base().common.extended_data,
                EntityType::Leader(l) => &l.common.extended_data,
                _ => continue,
            };
            // Pairs of a variable's code and its value: DIMLDRBLK, DIMBLK,
            // DIMBLK1 and DIMBLK2.
            for pair in overrides(data).as_chunks::<2>().0 {
                if let [XDataValue::Integer16(341..=344), XDataValue::Handle(h)] = pair {
                    named.insert(*h);
                }
            }
        }
        named.remove(&Handle::NULL);
        cad.block_records
            .iter()
            .filter(|r| named.contains(&r.handle))
            .map(|r| r.name.clone())
            .collect()
    }
}

#[cfg(test)]
#[path = "dimension_arrows_tests.rs"]
mod tests;
