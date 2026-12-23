//! The current linetype and linetype scale (CELTYPE, CELTSCALE), color
//! (CECOLOR) and lineweight (CELWEIGHT): what is drawn next takes them, as
//! AutoCAD gives them to new objects (maintainer, 2026-12-01; the color
//! and lineweight, ADR 0049 D6). Only what is drawn: a copy, an array, an
//! offset or an exploded part keeps its source's, through the helpers that
//! copy it. All are kept in the drawing's header, through DWG and DXF; DXF
//! keeps the color as an index only, as AutoCAD's own DXF header does, so a
//! true color reads back as its nearest index there.

use acadrust::EntityType;
use acadrust::types::{Handle, LineWeight as CodecLineWeight};

use crate::document::Document;
use crate::entity::Color;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::{STANDARD_LINEWEIGHTS, lineweight_text, parse_lineweight};
use crate::translate::{color_from_codec, color_to_codec};

/// A lineweight CELWEIGHT may hold: ByLayer, ByBlock, Default or a
/// standard value; `None` for anything else a file might carry.
fn usable_lineweight(weight: CodecLineWeight) -> Option<CodecLineWeight> {
    match weight {
        CodecLineWeight::Value(v) if !STANDARD_LINEWEIGHTS.contains(&v) => None,
        weight => Some(weight),
    }
}

/// The lineweight an entity or CELWEIGHT takes from `value`: `ByLayer`,
/// `ByBlock`, `Default` or an AutoCAD standard value as layers show it.
pub(crate) fn own_lineweight(value: &str) -> DocumentResult<CodecLineWeight> {
    match value {
        "ByLayer" => Ok(CodecLineWeight::ByLayer),
        "ByBlock" => Ok(CodecLineWeight::ByBlock),
        _ => {
            parse_lineweight(value).map_err(|_| DocumentError::InvalidLineWeight(value.to_owned()))
        }
    }
}

impl Document {
    /// A linetype name as an entity or CELTYPE may hold it: `ByLayer`,
    /// `ByBlock` or one loaded in the drawing, by any case, with its table
    /// entry's handle when it has one.
    pub(crate) fn linetype_entry(&self, name: &str) -> DocumentResult<(String, Option<Handle>)> {
        self.cad()
            .line_types
            .get(name)
            .map(|entry| (entry.name.clone(), Some(entry.handle)))
            .or_else(|| {
                ["ByLayer", "ByBlock"]
                    .into_iter()
                    .find(|mode| mode.eq_ignore_ascii_case(name))
                    .map(|mode| (mode.to_owned(), None))
            })
            .ok_or_else(|| DocumentError::InvalidLinetype(name.to_owned()))
    }

    /// The current linetype (CELTYPE), as the table names it: `ByLayer`
    /// when the file holds none, or one no longer loaded.
    pub fn current_linetype(&self) -> String {
        let name = &self.cad().header.current_linetype_name;
        self.linetype_entry(name)
            .map_or_else(|_| "ByLayer".to_owned(), |(name, _)| name)
    }

    /// Sets the current linetype (CELTYPE): `ByLayer`, `ByBlock` or one
    /// loaded in the drawing, in any case; anything else changes nothing.
    pub fn set_current_linetype(&mut self, name: &str) -> DocumentResult<()> {
        let (name, entry) = self.linetype_entry(name)?;
        // DWG keeps it by its table entry, DXF by its name: both, so both
        // read it back.
        let handle = entry
            .or_else(|| self.cad().line_types.get(&name).map(|e| e.handle))
            .unwrap_or(Handle::NULL);
        let header = &self.cad().header;
        if header.current_linetype_name == name && header.current_linetype_handle == handle {
            return Ok(());
        }
        // The header is structure: undo brings it back from a snapshot.
        self.touch_structure();
        let header = &mut self.cad_mut().header;
        header.current_linetype_name = name;
        header.current_linetype_handle = handle;
        self.note_document();
        Ok(())
    }

    /// The current linetype scale (CELTSCALE): 1 when the file holds no
    /// usable one.
    pub fn current_linetype_scale(&self) -> f64 {
        let scale = self.cad().header.current_entity_linetype_scale;
        if scale.is_finite() && scale > 0.0 {
            scale
        } else {
            1.0
        }
    }

    /// Sets the current linetype scale (CELTSCALE), a finite number above
    /// zero; anything else changes nothing.
    pub fn set_current_linetype_scale(&mut self, scale: f64) -> DocumentResult<()> {
        if !(scale.is_finite() && scale > 0.0) {
            return Err(DocumentError::InvalidLinetypeScale(scale));
        }
        if self.cad().header.current_entity_linetype_scale == scale {
            return Ok(());
        }
        self.touch_structure();
        self.cad_mut().header.current_entity_linetype_scale = scale;
        self.note_document();
        Ok(())
    }

    /// The current color (CECOLOR): ByLayer when the file holds none, or
    /// one no entity may take (no color, index 0).
    pub fn current_color(&self) -> Color {
        match color_from_codec(self.cad().header.current_entity_color) {
            Color::None | Color::Index(0) => Color::ByLayer,
            color => color,
        }
    }

    /// Sets the current color (CECOLOR): ByLayer, ByBlock, an index 1 to
    /// 255 or RGB; anything else changes nothing.
    pub fn set_current_color(&mut self, color: Color) -> DocumentResult<()> {
        match color {
            Color::None => return Err(DocumentError::InvalidCurrentColor),
            Color::Index(0) => return Err(DocumentError::InvalidColorIndex(0)),
            _ => {}
        }
        let codec = color_to_codec(color);
        if self.cad().header.current_entity_color == codec {
            return Ok(());
        }
        self.touch_structure();
        self.cad_mut().header.current_entity_color = codec;
        self.note_document();
        Ok(())
    }

    /// The current lineweight (CELWEIGHT) as layers show theirs: `ByLayer`,
    /// `ByBlock`, `Default` or `"0.25 mm"`; ByLayer when the file holds
    /// none usable.
    pub fn current_lineweight(&self) -> String {
        let weight = CodecLineWeight::from_value(self.cad().header.current_line_weight);
        lineweight_text(usable_lineweight(weight).unwrap_or(CodecLineWeight::ByLayer))
    }

    /// Sets the current lineweight (CELWEIGHT): `ByLayer`, `ByBlock`,
    /// `Default` or an AutoCAD standard value written as layers show it
    /// (`"0.25 mm"`); anything else changes nothing.
    pub fn set_current_lineweight(&mut self, value: &str) -> DocumentResult<()> {
        let weight = own_lineweight(value)?;
        if self.cad().header.current_line_weight == weight.value() {
            return Ok(());
        }
        self.touch_structure();
        self.cad_mut().header.current_line_weight = weight.value();
        self.note_document();
        Ok(())
    }

    /// `e`, just drawn, with the current linetype and scale, color and
    /// lineweight; as it came when they are ByLayer and 1, so nothing
    /// changes for a drawing without them.
    pub(crate) fn drawn(&self, mut e: EntityType) -> EntityType {
        let scale = self.current_linetype_scale();
        // One lookup: the name and its table entry together.
        let (name, handle) = self
            .linetype_entry(&self.cad().header.current_linetype_name)
            .unwrap_or_else(|_| ("ByLayer".to_owned(), None));
        if !(name.eq_ignore_ascii_case("ByLayer") && scale == 1.0) {
            let common = e.common_mut();
            common.linetype = name;
            common.linetype_handle = handle;
            common.linetype_scale = scale;
        }
        let color = self.current_color();
        if color != Color::ByLayer {
            e.common_mut().color = color_to_codec(color);
        }
        let weight = CodecLineWeight::from_value(self.cad().header.current_line_weight);
        match usable_lineweight(weight) {
            None | Some(CodecLineWeight::ByLayer) => {}
            Some(weight) => e.common_mut().line_weight = weight,
        }
        e
    }
}

#[cfg(test)]
#[path = "current_style_tests.rs"]
mod tests;
