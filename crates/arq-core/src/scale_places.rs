//! Where annotative objects are at each of their scales (ADR 0073 D6): moved
//! at the one they are seen at, as grips do, and put together again
//! (ANNORESET). One undo step however many they are.

use arq_document::{ChangeSet, EntityId, PlacesReset, Shape};
use arq_geometry::Vector2;

use crate::error::{CadError, CadResult};
use crate::history::CadDocument;
use crate::operations::{check_transformable, check_unlocked, distinct};

/// What [`CadDocument::reset_places`] did, in objects.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ResetCount {
    /// Were elsewhere at some scale, and no longer are.
    pub moved: usize,
    /// Were in one place already, or are not annotative.
    pub together: usize,
    /// Are of a kind not put in its place at each scale yet.
    pub unable: usize,
    /// Were left: they are on a locked layer.
    pub locked: usize,
}

impl CadDocument {
    /// Moves entities by `offset` as their grips do: an annotative one only
    /// at the scale it is seen at where one works (see
    /// `Document::move_where_seen`), any other as
    /// [`CadDocument::move_entities`].
    pub fn move_where_seen(&mut self, ids: &[EntityId], offset: Vector2) -> CadResult<ChangeSet> {
        let ids = self.with_edges(ids);
        self.edit_entities("MOVE", &ids, |doc, e| {
            check_transformable(e)?;
            Ok(doc.move_where_seen(e.id(), offset)?)
        })
    }

    /// Puts the objects `ids`, at each of their scales, where they are at
    /// the one they are seen at (ANNORESET; see `Document::reset_places`).
    /// When nothing moves, no undo step is made.
    pub fn reset_places(&mut self, ids: &[EntityId]) -> CadResult<(ResetCount, ChangeSet)> {
        let mut count = ResetCount::default();
        let mut open = Vec::new();
        for id in distinct(ids) {
            let e = self.document().entity(id);
            let e = e.ok_or(CadError::EntityNotFound(id))?;
            match check_unlocked(self.document(), &e) {
                Ok(()) => open.push(id),
                Err(_) => count.locked += 1,
            }
        }
        let ((), changes) = self.transact("ANNORESET", |doc| {
            for id in open {
                match doc.reset_places(id)? {
                    PlacesReset::Moved => count.moved += 1,
                    PlacesReset::Together => count.together += 1,
                    PlacesReset::Unable => count.unable += 1,
                }
            }
            Ok(())
        })?;
        Ok((count, changes))
    }

    /// What the objects `ids` draw at the scales they are not seen at where
    /// one works, for their selection.
    pub fn other_places(&self, ids: &[EntityId]) -> Vec<Shape> {
        self.document().other_places(ids)
    }
}

#[cfg(test)]
#[path = "scale_places_tests.rs"]
mod tests;
