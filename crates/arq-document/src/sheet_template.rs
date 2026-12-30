//! The template of the user's a sheet was made with (ADR 0074 D12), said in
//! the drawing: when the template changes, its sheets are known. Other
//! programs keep it and do not read it.

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::LayoutId;

/// What our record of the layouts calls the template of the layout `id`.
fn key(id: LayoutId) -> String {
    format!("template_{id:X}")
}

impl Document {
    /// The name of the template the sheet `id` was made with, if one is said.
    pub fn sheet_template(&self, id: LayoutId) -> Option<String> {
        self.kept_said(&key(id))
            .filter(|name| !name.trim().is_empty())
    }

    /// Says that the sheet `id` was made with the template `name`, or with
    /// none. An edit; refused when there is no such layout.
    pub fn set_sheet_template(&mut self, id: LayoutId, name: Option<&str>) -> DocumentResult<()> {
        if self.layout(id).is_none() {
            return Err(DocumentError::LayoutNotFound(id));
        }
        let name = name.map(str::trim).filter(|name| !name.is_empty());
        if name.map(str::to_owned) != self.sheet_template(id) {
            self.touch_structure();
            self.note_document();
            self.keep_said(&[(&key(id), name.map(str::to_owned))]);
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "sheet_template_tests.rs"]
mod tests;
