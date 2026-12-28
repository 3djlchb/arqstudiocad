//! The scales of annotative objects, given and taken away (ADR 0073 D6): one
//! undo step however many they are.

use arq_document::{ChangeSet, EntityId, ScalesChanged};

use crate::error::{CadError, CadResult};
use crate::history::CadDocument;
use crate::operations::{check_unlocked, distinct};

impl CadDocument {
    /// Gives the annotative objects `ids` the scales 1:n of `add` they lack
    /// and takes from them those of `remove` (OBJECTSCALE; see
    /// `Document::change_object_scales`). Those on a locked layer are left
    /// and counted, as MATCHPROP leaves them. When nothing changes, no undo
    /// step is made.
    pub fn change_object_scales(
        &mut self,
        ids: &[EntityId],
        add: &[f64],
        remove: &[f64],
    ) -> CadResult<(ScalesChanged, usize, ChangeSet)> {
        let doc = self.document();
        let mut open = Vec::new();
        let mut locked = 0;
        for id in distinct(ids) {
            let e = doc.entity(id).ok_or(CadError::EntityNotFound(id))?;
            match check_unlocked(doc, &e) {
                Ok(()) => open.push(id),
                Err(_) => locked += 1,
            }
        }
        let (changed, changes) = self.transact("OBJECTSCALE", |doc| {
            Ok(doc.change_object_scales(&open, add, remove)?)
        })?;
        Ok((changed, locked, changes))
    }

    /// Makes the texts `ids` annotative, for the scale current where one
    /// works, or no longer so (see `Document::set_annotative`).
    pub fn set_annotative(&mut self, ids: &[EntityId], annotative: bool) -> CadResult<ChangeSet> {
        self.edit_entities("PROPERTIES", ids, |doc, e| {
            doc.set_annotative(e.id(), annotative)?;
            Ok(())
        })
    }

    /// Has the annotative texts `ids` be `height` high, on the paper or in
    /// the drawing where one works (see `Document::set_annotative_height`).
    pub fn set_annotative_height(
        &mut self,
        ids: &[EntityId],
        height: f64,
        on_paper: bool,
    ) -> CadResult<ChangeSet> {
        self.edit_entities("PROPERTIES", ids, |doc, e| {
            Ok(doc.set_annotative_height(e.id(), height, on_paper)?)
        })
    }
}

#[cfg(test)]
#[path = "object_scales_tests.rs"]
mod tests;
