//! What the application says of the title block of a sheet (ADR 0074 D13): a
//! text of its own, which the core keeps and does not read, so that the title
//! block is found when it changes. Other programs keep it and do not read it.

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::LayoutId;

/// What our record of the layouts calls the title block of the layout `id`.
fn key(id: LayoutId) -> String {
    format!("title_{id:X}")
}

impl Document {
    /// What is said of the title block of the sheet `id`, if something is.
    pub fn sheet_title(&self, id: LayoutId) -> Option<String> {
        self.kept_said(&key(id)).filter(|said| !said.is_empty())
    }

    /// Says `said` of the title block of the sheet `id`, or nothing. An edit;
    /// refused when there is no such layout.
    pub fn set_sheet_title(&mut self, id: LayoutId, said: Option<&str>) -> DocumentResult<()> {
        if self.layout(id).is_none() {
            return Err(DocumentError::LayoutNotFound(id));
        }
        let said = said.filter(|said| !said.is_empty()).map(str::to_owned);
        if said != self.sheet_title(id) {
            self.touch_structure();
            self.note_document();
            self.keep_said(&[(&key(id), said)]);
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "sheet_title_tests.rs"]
mod tests;
