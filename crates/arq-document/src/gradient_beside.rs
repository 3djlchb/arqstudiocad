//! Gradients in a DWG before 2004, which has no place for them (ADR 0070 D3).
//! Each is written there as a solid of its first color, which is what any
//! program shows, and what it was goes beside it, in a record of the hatch's
//! extension dictionary. Read again here, it is the gradient it was. The
//! drawing in memory keeps its gradients as they are.

use acadrust::entities::hatch::GradientColorEntry;
use acadrust::entities::{Hatch, HatchGradientPattern};
use acadrust::objects::ObjectType;
use acadrust::types::DxfVersion;
use acadrust::{CadDocument, Color, EntityType, Handle};

use crate::block_data::{read_pairs, write_pairs};
use crate::document::Document;
use crate::hatch_made::color_code;
use crate::hatch_shapes::color_of_code;
use crate::table_rules::forget_record;
use crate::translate::{color_from_codec, color_to_codec};

/// The record's name in the dictionary.
const KEY: &str = "ARQSTUDIOCAD_GRADIENT";
/// The color the solid has in the file: with another, someone changed it.
const SOLID: &str = "solid";
/// The hatch's own color.
const COLOR: &str = "color";
const FIGURE: &str = "figure";
const ANGLE: &str = "angle";
const SHIFT: &str = "shift";
/// Darker or lighter, for one of a single color.
const TINT: &str = "tint";
/// A place from 0 to 1 and the color there, one pair for each.
const STOP: &str = "stop";

/// Whether a DWG of `version` has no place for gradients. An older drawing,
/// or one of unknown version, is saved as 2018.
fn has_no_place(version: DxfVersion) -> bool {
    matches!(
        version,
        DxfVersion::AC1012 | DxfVersion::AC1014 | DxfVersion::AC1015
    )
}

fn gradients(cad: &CadDocument) -> impl Iterator<Item = &Hatch> {
    cad.entities().filter_map(|entity| match entity {
        EntityType::Hatch(hatch) if hatch.gradient_color.enabled => Some(&**hatch),
        _ => None,
    })
}

fn code(color: Color) -> String {
    color_code(color_from_codec(color)).to_string()
}

fn color(code: &str) -> Option<Color> {
    Some(color_to_codec(color_of_code(code.parse().ok()?)?))
}

/// The color a solid has in place of `hatch`'s gradient: its first one, as
/// these versions can keep it.
fn solid_color(hatch: &Hatch) -> Color {
    let own = &hatch.common.color;
    let first = hatch.gradient_color.colors.first();
    Color::from_index(first.map_or(own, |stop| &stop.color).approximate_index())
}

/// What `hatch` is, as its record says it.
fn pairs(hatch: &Hatch) -> Vec<(String, String)> {
    let own = &hatch.gradient_color;
    let mut pairs = vec![
        (SOLID, code(solid_color(hatch))),
        (COLOR, code(hatch.common.color)),
        (FIGURE, own.name.clone()),
        (ANGLE, own.angle.to_string()),
        (SHIFT, own.shift.to_string()),
    ];
    if own.is_single_color {
        pairs.push((TINT, own.color_tint.to_string()));
    }
    let stops = own.colors.iter();
    pairs.extend(stops.map(|stop| (STOP, format!("{} {}", stop.value, code(stop.color)))));
    let named = pairs.into_iter();
    named
        .map(|(name, value)| (name.to_owned(), value))
        .collect()
}

/// What a record says: the color of its solid, the hatch's own and the
/// gradient. `None` if it cannot be understood.
fn said(pairs: &[(String, String)]) -> Option<(Color, Color, HatchGradientPattern)> {
    let value = |name: &str| {
        let mut found = pairs.iter().filter(|(n, _)| n == name);
        found.next().map(|(_, value)| value.as_str())
    };
    let number = |text: &str| text.parse().ok().filter(|n: &f64| n.is_finite());
    let mut own = HatchGradientPattern::new();
    own.enabled = true;
    own.name = value(FIGURE)?.to_owned();
    own.angle = number(value(ANGLE)?)?;
    own.shift = number(value(SHIFT)?)?;
    if let Some(tint) = value(TINT) {
        own.is_single_color = true;
        own.color_tint = number(tint)?;
    }
    for (_, stop) in pairs.iter().filter(|(name, _)| name == STOP) {
        let (at, there) = stop.split_once(' ')?;
        own.colors.push(GradientColorEntry {
            value: number(at)?,
            color: color(there)?,
            color_name: None,
            book_name: None,
        });
    }
    Some((color(value(SOLID)?)?, color(value(COLOR)?)?, own))
}

/// Makes `cad`, about to be written as a DWG, have solids in place of its
/// gradients, each with its record, if its version has no gradients.
pub(crate) fn put_beside(cad: &mut CadDocument) {
    if !has_no_place(cad.version) {
        return;
    }
    let found: Vec<(Handle, Color, Vec<_>)> = gradients(cad)
        .map(|hatch| (hatch.common.handle, solid_color(hatch), pairs(hatch)))
        .collect();
    for (h, solid, pairs) in found {
        let record = cad.ensure_xrecord(h, KEY);
        if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&record) {
            write_pairs(xrecord, pairs);
        }
        if let Some(EntityType::Hatch(hatch)) = cad.get_entity_mut(h) {
            hatch.common.color = solid;
        }
    }
}

/// Gives the hatches of `cad`, just read, the gradients their records keep.
/// One that another program has given another color, a pattern or a gradient
/// stays as it left it. The records go either way: they are for the file.
pub(crate) fn take_back(cad: &mut CadDocument) {
    let old = has_no_place(cad.version);
    let found: Vec<_> = cad
        .entities()
        .filter_map(|entity| {
            let EntityType::Hatch(hatch) = entity else {
                return None;
            };
            let h = hatch.common.handle;
            let (_, pairs) = read_pairs(cad.xrecord(h, KEY)?)?;
            let (solid, own_color, gradient) = said(&pairs)?;
            // In an old version, what AutoCAD leaves beside a gradient says
            // less of it than ours.
            let untouched = hatch.is_solid
                && hatch.common.color == solid
                && (old || !hatch.gradient_color.enabled);
            Some((h, untouched.then_some((own_color, gradient))))
        })
        .collect();
    for (h, back) in found {
        if let (Some((own_color, gradient)), Some(EntityType::Hatch(hatch))) =
            (back, cad.get_entity_mut(h))
        {
            hatch.common.color = own_color;
            hatch.gradient_color = gradient;
        }
        forget_record(cad, h, KEY);
    }
}

impl Document {
    /// How many gradients other programs show as solids in this drawing's
    /// DWG, which is of a version without them. Opened here, they are
    /// gradients again.
    pub fn gradients_saved_solid(&self) -> usize {
        if has_no_place(self.cad().version) {
            gradients(self.cad()).count()
        } else {
            0
        }
    }
}

#[cfg(test)]
#[path = "gradient_beside_tests.rs"]
mod tests;
