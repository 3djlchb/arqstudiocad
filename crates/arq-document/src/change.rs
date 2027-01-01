//! Recording changes for transactions and undo (ADR 0011, D3.5).
//!
//! A change starts with [`Document::begin_change`] and ends with
//! [`Document::commit_change`] in the **same call on the same thread**: the
//! codec's recorder is thread-local. Commit returns an opaque [`Change`]
//! holding before/after images of every touched entity (shared `Arc`s, no
//! geometry copy) and, when tables were touched, a structure snapshot.
//! [`Document::undo_change`] and [`Document::redo_change`] move the document
//! between both sides of a change.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc as Shared;

use acadrust::document::EntityChangeRecorder;
use acadrust::{CadDocument, EntityType, Handle};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::LayerId;

/// What a change did, for the interface to refresh only that (D3.7).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ChangeSet {
    created: Vec<EntityId>,
    modified: Vec<EntityId>,
    deleted: Vec<EntityId>,
    layers_created: Vec<LayerId>,
    layers_modified: Vec<LayerId>,
    layers_deleted: Vec<LayerId>,
    blocks_created: Vec<String>,
    blocks_modified: Vec<String>,
    blocks_deleted: Vec<String>,
    document: bool,
    dissociated: Vec<EntityId>,
}

impl ChangeSet {
    /// Entities that now exist and did not before.
    pub fn created(&self) -> &[EntityId] {
        &self.created
    }
    /// Entities whose geometry or properties changed.
    pub fn modified(&self) -> &[EntityId] {
        &self.modified
    }
    /// Entities that no longer exist.
    pub fn deleted(&self) -> &[EntityId] {
        &self.deleted
    }
    /// Layers created.
    pub fn layers_created(&self) -> &[LayerId] {
        &self.layers_created
    }
    /// Layers renamed or with changed properties.
    pub fn layers_modified(&self) -> &[LayerId] {
        &self.layers_modified
    }
    /// Layers deleted.
    pub fn layers_deleted(&self) -> &[LayerId] {
        &self.layers_deleted
    }
    /// Block definitions created, by name (ADR 0025 D3).
    pub fn blocks_created(&self) -> &[String] {
        &self.blocks_created
    }
    /// Block definitions whose contents or data changed, by name.
    pub fn blocks_modified(&self) -> &[String] {
        &self.blocks_modified
    }
    /// Block definitions removed, by name; a renamed block is one name
    /// removed and another created.
    pub fn blocks_deleted(&self) -> &[String] {
        &self.blocks_deleted
    }
    /// Whether a document-level setting changed (e.g. the current layer).
    pub fn document_changed(&self) -> bool {
        self.document
    }
    /// Dependents no longer associative: what they depended on was erased
    /// or no longer gives them a place (ADR 0056 D3).
    pub fn dissociated(&self) -> &[EntityId] {
        &self.dissociated
    }
    /// Whether nothing changed.
    pub fn is_empty(&self) -> bool {
        *self == Self::default()
    }

    /// The change seen backwards, as undo produces it.
    pub fn inverted(&self) -> Self {
        Self {
            created: self.deleted.clone(),
            modified: self.modified.clone(),
            deleted: self.created.clone(),
            layers_created: self.layers_deleted.clone(),
            layers_modified: self.layers_modified.clone(),
            layers_deleted: self.layers_created.clone(),
            blocks_created: self.blocks_deleted.clone(),
            blocks_modified: self.blocks_modified.clone(),
            blocks_deleted: self.blocks_created.clone(),
            document: self.document,
            // Undone, a dissociation associates again: nothing dissociates.
            dissociated: Vec::new(),
        }
    }

    /// This change followed by `next`, as one: an entity created then
    /// modified is created; created then deleted is nothing; modified then
    /// deleted is deleted.
    pub fn then(&self, next: &Self) -> Self {
        type Three<'a, T> = (&'a [T], &'a [T], &'a [T]);
        fn merge<T: Ord + Clone>(a: Three<'_, T>, b: Three<'_, T>) -> [Vec<T>; 3] {
            let mut created: BTreeSet<T> = a.0.iter().cloned().collect();
            let mut modified: BTreeSet<T> = a.1.iter().cloned().collect();
            let mut deleted: BTreeSet<T> = a.2.iter().cloned().collect();
            for id in b.0 {
                if !deleted.remove(id) {
                    created.insert(id.clone());
                } else {
                    modified.insert(id.clone()); // deleted then re-created: changed
                }
            }
            for id in b.1 {
                if !created.contains(id) {
                    modified.insert(id.clone());
                }
            }
            for id in b.2 {
                if !created.remove(id) {
                    modified.remove(id);
                    deleted.insert(id.clone());
                }
            }
            [created, modified, deleted].map(|s| s.into_iter().collect())
        }
        let [created, modified, deleted] = merge(
            (&self.created, &self.modified, &self.deleted),
            (&next.created, &next.modified, &next.deleted),
        );
        let [layers_created, layers_modified, layers_deleted] = merge(
            (
                &self.layers_created,
                &self.layers_modified,
                &self.layers_deleted,
            ),
            (
                &next.layers_created,
                &next.layers_modified,
                &next.layers_deleted,
            ),
        );
        let [blocks_created, blocks_modified, blocks_deleted] = merge(
            (
                &self.blocks_created,
                &self.blocks_modified,
                &self.blocks_deleted,
            ),
            (
                &next.blocks_created,
                &next.blocks_modified,
                &next.blocks_deleted,
            ),
        );
        Self {
            created,
            modified,
            deleted,
            layers_created,
            layers_modified,
            layers_deleted,
            blocks_created,
            blocks_modified,
            blocks_deleted,
            document: self.document || next.document,
            dissociated: self
                .dissociated
                .iter()
                .chain(&next.dissociated)
                .copied()
                .collect::<BTreeSet<_>>()
                .into_iter()
                .collect(),
        }
    }
}

struct Image {
    handle: Handle,
    before: Option<Shared<EntityType>>,
    after: Option<Shared<EntityType>>,
}

/// The hatches among `images`, on either side.
fn followers_in(images: &[Image]) -> Vec<Handle> {
    let is_one = |e: &Option<Shared<EntityType>>| {
        matches!(
            e.as_deref(),
            Some(EntityType::Hatch(_) | EntityType::Viewport(_))
        )
    };
    let followers = images
        .iter()
        .filter(|image| is_one(&image.before) || is_one(&image.after));
    followers.map(|image| image.handle).collect()
}

/// One recorded change: opaque, only undone or redone by the document it
/// came from.
pub struct Change {
    images: Vec<Image>,
    /// The structure (tables, header…) of the side not currently applied.
    structure: Option<Box<CadDocument>>,
    summary: ChangeSet,
}

impl Change {
    /// What this change did when applied.
    pub fn summary(&self) -> &ChangeSet {
        &self.summary
    }
}

/// State while a change is being recorded.
pub(crate) struct Recording {
    recorder: Shared<EntityChangeRecorder>,
    structure_before: Option<Box<CadDocument>>,
    all_entities_recorded: bool,
    layers_created: BTreeSet<LayerId>,
    layers_modified: BTreeSet<LayerId>,
    layers_deleted: BTreeSet<LayerId>,
    /// Blocks whose data changed (ADR 0027), by name.
    blocks: BTreeSet<String>,
    document: bool,
    /// Entity images taken from the recorder before the change ends, to
    /// see what it touched so far (ADR 0056 D2); the first image of each
    /// entity is its state before the change.
    taken: Vec<(Handle, Option<Shared<EntityType>>)>,
    /// Where in it the first image of each entity is.
    first: BTreeMap<Handle, usize>,
    dissociated: BTreeSet<EntityId>,
}

impl Recording {
    /// How `handle` was before the change, if its image was taken: `None`
    /// inside when it was not there.
    fn before(&self, handle: Handle) -> Option<Option<&EntityType>> {
        let (_, image) = &self.taken[*self.first.get(&handle)?];
        Some(image.as_deref())
    }

    /// Every entity whose image was taken so far.
    pub(crate) fn taken_handles(&self) -> BTreeSet<Handle> {
        self.first.keys().copied().collect()
    }
}

/// What a change touched so far of what the tables made from the drawing's
/// blocks show (ADR 0069 D9).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct BlocksTouched {
    /// Which blocks are placed, how many times, or their data.
    pub(crate) counts: bool,
    /// What a block draws.
    pub(crate) contents: bool,
}

impl BlocksTouched {
    pub(crate) fn any(self) -> bool {
        self.counts || self.contents
    }
}

impl Document {
    /// What the change being recorded touched so far of the blocks.
    pub(crate) fn blocks_touched(&mut self) -> BlocksTouched {
        self.take_touched();
        let Some(rec) = &self.recording else {
            return BlocksTouched::default();
        };
        let mut touched = BlocksTouched {
            counts: rec.document || !rec.blocks.is_empty(),
            contents: false,
        };
        let cad = self.cad();
        // Whether each record is a block's, and not one a table or a
        // dimension is drawn by, or model space or a layout.
        let records: BTreeMap<Handle, Option<bool>> = cad
            .block_records
            .iter()
            .map(|b| {
                let space = b.is_model_space() || b.is_paper_space() || b.is_layout();
                let own = ["*T", "*D"].iter().any(|prefix| {
                    let head = b.name.get(..prefix.len());
                    head.is_some_and(|head| head.eq_ignore_ascii_case(prefix))
                });
                (b.handle, (!own).then_some(!space))
            })
            .collect();
        let mut seen = BTreeSet::new();
        for (handle, before) in rec.taken.iter().filter(|(h, _)| seen.insert(*h)) {
            let after = cad.get_entity(*handle);
            let sides = [before.as_deref(), after];
            // One in a block that is gone was drawn by a table that is too,
            // or was in a block nothing placed.
            let place = sides.into_iter().flatten().find_map(|e| {
                let owner = e.common().owner_handle;
                if owner.is_null() {
                    Some(false) // model space, in old releases
                } else {
                    records.get(&owner).copied().flatten()
                }
            });
            let Some(in_block) = place else {
                continue;
            };
            touched.contents |= in_block;
            let placed = |e: Option<&EntityType>| match e {
                Some(EntityType::Insert(i)) => {
                    Some((i.block_name.clone(), i.row_count, i.column_count))
                }
                _ => None,
            };
            touched.counts |= placed(sides[0]) != placed(sides[1]);
        }
        touched
    }

    /// How entity `handle` was before the change being recorded, among what
    /// it has touched up to the last time that was read: `None` when it did
    /// not touch it, and `None` inside when it made it.
    pub(crate) fn before_change(&self, handle: Handle) -> Option<Option<EntityType>> {
        let rec = self.recording.as_ref()?;
        rec.before(handle).map(|before| before.cloned())
    }

    /// Whether a change is being recorded.
    pub fn is_recording(&self) -> bool {
        self.recording.is_some()
    }

    /// Starts recording a change.
    pub fn begin_change(&mut self) -> DocumentResult<()> {
        if self.recording.is_some() {
            return Err(DocumentError::ChangeInProgress);
        }
        let recorder = self.cad_mut().begin_entity_change_recording();
        self.recording = Some(Recording {
            recorder,
            structure_before: None,
            all_entities_recorded: false,
            layers_created: BTreeSet::new(),
            layers_modified: BTreeSet::new(),
            layers_deleted: BTreeSet::new(),
            blocks: BTreeSet::new(),
            document: false,
            taken: Vec::new(),
            first: BTreeMap::new(),
            dissociated: BTreeSet::new(),
        });
        Ok(())
    }

    /// Takes the images the recorder holds so far into the recording, so
    /// what the change touched can be read before it ends.
    pub(crate) fn take_touched(&mut self) {
        if let Some(rec) = self.recording.as_mut() {
            for (handle, image) in rec.recorder.take_before_images() {
                rec.first.entry(handle).or_insert(rec.taken.len());
                rec.taken.push((handle, image));
            }
        }
    }

    pub(crate) fn note_dissociated(&mut self, id: EntityId) {
        if let Some(rec) = self.recording.as_mut() {
            rec.dissociated.insert(id);
        }
    }

    /// Ends recording and returns the change.
    pub fn commit_change(&mut self) -> DocumentResult<Change> {
        let rec = self
            .recording
            .take()
            .ok_or(DocumentError::NoChangeInProgress)?;
        self.cad_mut().end_entity_change_recording();
        let mut images = Vec::new();
        let mut summary = ChangeSet::default();
        // Every entity made, a block's contents too, keeps its handle on undo;
        // only model-space entities are reported (a block's contents are
        // drawn through the references to it). Owners are not reliable for
        // model space (old releases), so what a block definition owns is
        // left out rather than what model space owns kept.
        let mut created = Vec::new();
        let definitions: BTreeSet<Handle> = self
            .cad()
            .block_records
            .iter()
            .filter(|b| !b.is_model_space() && !b.is_paper_space() && !b.is_layout())
            .map(|b| b.handle)
            .collect();
        let in_model = |e: &EntityType| !definitions.contains(&e.common().owner_handle);
        // The definitions whose contents the change touched.
        let mut touched: BTreeSet<Handle> = BTreeSet::new();
        // An entity's first image is its state before the change; one
        // taken again after an earlier take is a state within it.
        let mut seen = BTreeSet::new();
        let all = rec
            .taken
            .into_iter()
            .chain(rec.recorder.take_before_images())
            .filter(|(handle, _)| seen.insert(*handle));
        for (handle, before) in all {
            let after = self.cad().get_entity_arc(handle);
            let id = handle.value();
            for side in [&before, &after].into_iter().flatten() {
                let owner = side.common().owner_handle;
                if definitions.contains(&owner) {
                    touched.insert(owner);
                }
            }
            let shown = before.as_deref().or(after.as_deref()).is_some_and(in_model);
            match (&before, &after) {
                (None, None) => continue, // created and deleted in the same change
                (None, Some(_)) => {
                    created.push(handle);
                    if shown {
                        summary.created.push(id);
                    }
                }
                (Some(_), None) if shown => summary.deleted.push(id),
                (Some(b), Some(a)) if Shared::ptr_eq(b, a) => continue, // untouched
                (Some(_), Some(_)) if shown => summary.modified.push(id),
                _ => {}
            }
            images.push(Image {
                handle,
                before,
                after,
            });
        }
        // Definitions by name, before (the structure snapshot, if tables
        // were touched) and now.
        let names = |cad: &CadDocument| -> BTreeSet<String> {
            cad.block_records
                .iter()
                .filter(|b| !b.is_model_space() && !b.is_paper_space() && !b.is_layout())
                .map(|b| b.name.clone())
                .collect()
        };
        let now = names(self.cad());
        let before = rec
            .structure_before
            .as_deref()
            .map_or_else(|| now.clone(), names);
        summary.blocks_created = now.difference(&before).cloned().collect();
        summary.blocks_deleted = before.difference(&now).cloned().collect();
        summary.blocks_modified = self
            .cad()
            .block_records
            .iter()
            .filter(|b| touched.contains(&b.handle) || rec.blocks.contains(&b.name))
            .map(|b| b.name.clone())
            .filter(|n| before.contains(n) && now.contains(n))
            .collect::<BTreeSet<_>>()
            .into_iter()
            .collect();
        let structure = rec.structure_before.map(|mut before| {
            // Undo must not roll back the handle counter: ids are never reused.
            CadDocument::align_added_entity_structure(&mut before, self.cad(), &created);
            before
        });
        summary.layers_created = rec.layers_created.into_iter().collect();
        summary.layers_modified = rec
            .layers_modified
            .into_iter()
            .filter(|id| !summary.layers_created.contains(id) && !rec.layers_deleted.contains(id))
            .collect();
        summary.layers_deleted = rec.layers_deleted.into_iter().collect();
        summary.document = rec.document;
        summary.dissociated = rec.dissociated.into_iter().collect();
        if structure.is_some() {
            // Tables or objects changed: the associative ones maybe too.
            self.derive_links();
        }
        self.derive_followers(followers_in(&images));
        Ok(Change {
            images,
            structure,
            summary,
        })
    }

    /// Ends recording and puts everything back as it was before the change.
    pub fn rollback_change(&mut self) -> DocumentResult<()> {
        let mut change = self.commit_change()?;
        self.undo_change(&mut change)?;
        Ok(())
    }

    /// Reverts a committed change; returns what that did.
    pub fn undo_change(&mut self, change: &mut Change) -> DocumentResult<ChangeSet> {
        if self.recording.is_some() {
            return Err(DocumentError::ChangeInProgress);
        }
        for img in change.images.iter().rev() {
            match (&img.before, &img.after) {
                (Some(b), Some(_)) => {
                    self.cad_mut()
                        .replace_entity_arc(img.handle, Shared::clone(b));
                }
                (None, Some(_)) => {
                    self.cad_mut().remove_entity_arc(img.handle);
                }
                (Some(b), None) => {
                    self.cad_mut().restore_entity_arc(Shared::clone(b));
                }
                (None, None) => {}
            }
        }
        self.swap_structure(change);
        self.sync_after(change);
        Ok(change.summary.inverted())
    }

    /// Applies again a change that was undone; returns what that did.
    pub fn redo_change(&mut self, change: &mut Change) -> DocumentResult<ChangeSet> {
        if self.recording.is_some() {
            return Err(DocumentError::ChangeInProgress);
        }
        self.swap_structure(change);
        for img in &change.images {
            match (&img.before, &img.after) {
                (_, Some(a)) if img.before.is_some() => {
                    self.cad_mut()
                        .replace_entity_arc(img.handle, Shared::clone(a));
                }
                (None, Some(a)) => {
                    self.cad_mut().restore_entity_arc(Shared::clone(a));
                }
                (Some(_), None) => {
                    self.cad_mut().remove_entity_arc(img.handle);
                }
                _ => {}
            }
        }
        self.sync_after(change);
        Ok(change.summary.clone())
    }

    /// The engine's images were put back: the own model follows them.
    fn sync_after(&mut self, change: &Change) {
        for img in &change.images {
            self.sync_entity(img.handle.value());
        }
        self.sync_layers();
        if change.structure.is_some() {
            self.sync_blocks();
            // The objects as they were: the links derived from them again.
            self.derive_links();
        }
        self.derive_followers(followers_in(&change.images));
    }

    fn swap_structure(&mut self, change: &mut Change) {
        if let Some(other) = change.structure.take() {
            let seed = self.cad().header.handle_seed;
            let annotating = self.annotating();
            let mut displaced = self.cad_mut().swap_structure(*other);
            // The viewports, their views, grids and snaps are no edit (ADR
            // 0030 D2, 02.18, ADR 0052): undo and redo leave them as they
            // are now.
            std::mem::swap(&mut self.cad_mut().vports, &mut displaced.vports);
            // And so are the visual style objects they were given since.
            self.keep_viewports_visual_styles(&displaced);
            // A handle given out since, to a new viewport, is never given
            // out again.
            let header = &mut self.cad_mut().header;
            header.handle_seed = header.handle_seed.max(seed);
            // Nor is the current annotation scale an edit (ADR 0073 D1).
            self.keep_annotating(annotating);
            change.structure = Some(Box::new(displaced));
        }
    }

    /// Takes the structure snapshot before the first table change of the
    /// current recording.
    pub(crate) fn touch_structure(&mut self) {
        if self
            .recording
            .as_ref()
            .is_some_and(|r| r.structure_before.is_none())
        {
            let snapshot = self.cad_mut().snapshot_structure();
            if let Some(rec) = self.recording.as_mut() {
                rec.structure_before = Some(Box::new(snapshot));
            }
        }
    }

    /// Records every entity's image before an operation that may rewrite
    /// many entities internally (renaming a layer).
    pub(crate) fn record_all_entities(&mut self) {
        if self
            .recording
            .as_ref()
            .is_some_and(|r| !r.all_entities_recorded)
        {
            self.cad().record_all_entities_for_transaction();
            if let Some(rec) = self.recording.as_mut() {
                rec.all_entities_recorded = true;
            }
        }
    }

    pub(crate) fn note_layer(&mut self, id: LayerId, what: LayerNote) {
        if let Some(rec) = self.recording.as_mut() {
            match what {
                LayerNote::Created => rec.layers_created.insert(id),
                LayerNote::Modified => rec.layers_modified.insert(id),
                LayerNote::Deleted => rec.layers_deleted.insert(id),
            };
        }
    }

    /// Block `name`'s record changed, not its contents (its data).
    pub(crate) fn note_block(&mut self, name: &str) {
        if let Some(rec) = self.recording.as_mut() {
            rec.blocks.insert(name.to_owned());
        }
    }

    pub(crate) fn note_document(&mut self) {
        if let Some(rec) = self.recording.as_mut() {
            rec.document = true;
        }
    }
}

/// How a layer was touched within a change.
#[derive(Clone, Copy)]
pub(crate) enum LayerNote {
    Created,
    Modified,
    Deleted,
}

#[cfg(test)]
#[path = "change_tests.rs"]
mod tests;
