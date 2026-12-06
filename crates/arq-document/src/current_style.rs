//! The current linetype and linetype scale (CELTYPE, CELTSCALE): what is
//! drawn next takes them, as AutoCAD gives them to new objects (maintainer,
//! 2026-12-01). Only what is drawn: a copy, an array, an offset or an
//! exploded part keeps its source's, through the helpers that copy it.
//! Both are kept in the drawing's header, through DWG and DXF.

use acadrust::EntityType;
use acadrust::types::Handle;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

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

    /// `e`, just drawn, with the current linetype and scale; as it came
    /// when they are ByLayer and 1, so nothing changes for a drawing
    /// without them.
    pub(crate) fn drawn(&self, mut e: EntityType) -> EntityType {
        let scale = self.current_linetype_scale();
        // One lookup: the name and its table entry together.
        let (name, handle) = self
            .linetype_entry(&self.cad().header.current_linetype_name)
            .unwrap_or_else(|_| ("ByLayer".to_owned(), None));
        if name.eq_ignore_ascii_case("ByLayer") && scale == 1.0 {
            return e;
        }
        let common = e.common_mut();
        common.linetype = name;
        common.linetype_handle = handle;
        common.linetype_scale = scale;
        e
    }
}

#[cfg(test)]
#[path = "current_style_tests.rs"]
mod tests;
