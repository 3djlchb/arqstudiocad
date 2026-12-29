//! The current annotation scale and how the others are seen (ADR 0073 D1):
//! kept in the drawing and saved with it, but no edit. There is no undo
//! step; another makes the drawing modified, as another view does.

use crate::error::CadResult;
use crate::history::CadDocument;

impl CadDocument {
    /// Makes the scale `text` says the model's current one (CANNOSCALE; see
    /// `Document::set_current_annotation_scale`).
    pub fn set_current_annotation_scale(&mut self, text: &str) -> CadResult<()> {
        self.keep_seen(|doc| {
            let before = doc.current_annotation_scale();
            doc.set_current_annotation_scale(text)?;
            Ok(doc.current_annotation_scale() != before)
        })
    }

    /// Shows in the model the annotations without the current scale, or not
    /// (ANNOALLVISIBLE).
    pub fn set_all_annotations_visible(&mut self, visible: bool) -> CadResult<()> {
        self.keep_seen(|doc| {
            let changed = doc.all_annotations_visible() != visible;
            if changed {
                doc.set_all_annotations_visible(visible);
            }
            Ok(changed)
        })
    }

    /// Has the model's linetypes drawn for the current scale, or not
    /// (MSLTSCALE).
    pub fn set_linetypes_follow_scale(&mut self, follow: bool) -> CadResult<()> {
        self.keep_seen(|doc| {
            let changed = doc.linetypes_follow_scale() != follow;
            if changed {
                doc.set_linetypes_follow_scale(follow);
            }
            Ok(changed)
        })
    }
}

#[cfg(test)]
#[path = "annotation_tests.rs"]
mod tests;
