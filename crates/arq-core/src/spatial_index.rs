//! The document's private, derived index for entity bounding boxes.

use std::collections::HashMap;

use arq_document::{ChangeSet, Document, EntityId, Space};
use arq_geometry::{Bounds2, Tolerance};
use rstar::{AABB, RTree, RTreeObject};

/// An entity in the tree: its box kept once, as the envelope, whose corners
/// are the box's own. 48 bytes, not 80 with the box kept twice: building
/// the tree moves every entry many times, which took a tenth of opening
/// 100,000 lines on the reference machine (2026-12-11).
#[derive(Clone, Debug, PartialEq)]
struct Entry {
    id: EntityId,
    order: usize,
    envelope: AABB<[f64; 2]>,
}

impl Entry {
    fn new(id: EntityId, order: usize, bounds: Bounds2) -> Self {
        Self {
            id,
            order,
            envelope: envelope(bounds),
        }
    }

    /// Its box, the very one it was made from.
    fn bounds(&self) -> Option<Bounds2> {
        let [x0, y0] = self.envelope.lower();
        let [x1, y1] = self.envelope.upper();
        Some(Bounds2::new(
            arq_geometry::Point2::new(x0, y0).ok()?,
            arq_geometry::Point2::new(x1, y1).ok()?,
        ))
    }
}

impl RTreeObject for Entry {
    type Envelope = AABB<[f64; 2]>;

    fn envelope(&self) -> Self::Envelope {
        self.envelope
    }
}

/// A bounding-box index kept in step with the document's committed changes.
pub(crate) struct SpatialIndex {
    /// The space whose entities it holds.
    space: Space,
    tree: RTree<Entry>,
    entries: HashMap<EntityId, Entry>,
    /// Drawing order survives deletion and undo for the life of this document.
    order: HashMap<EntityId, usize>,
    next_order: usize,
}

impl SpatialIndex {
    pub(crate) fn from_document(document: &Document, space: Space) -> Self {
        // Sized once: grown entry by entry, the maps rehash each time they
        // double. With 100,000 entities sizing them first took their filling
        // from 23.8 to 13.2 ms on the reference machine (2026-11-22).
        let all: Vec<_> = document.entity_bounds(space).collect();
        let mut entries = HashMap::with_capacity(all.len());
        let mut order = HashMap::with_capacity(all.len());
        let mut indexed = Vec::with_capacity(all.len());
        for (position, (id, bounds)) in all.into_iter().enumerate() {
            let entry = Entry::new(id, position, bounds);
            order.insert(id, position);
            entries.insert(id, entry.clone());
            indexed.push(entry);
        }
        let next_order = indexed.len();
        Self {
            space,
            tree: RTree::bulk_load(indexed),
            entries,
            order,
            next_order,
        }
    }

    /// Root envelope, maintained by the R-tree; never scans the entities.
    pub(crate) fn space(&self) -> Space {
        self.space
    }

    pub(crate) fn bounds(&self) -> Option<Bounds2> {
        if self.tree.size() == 0 {
            return None;
        }
        let envelope = self.tree.root().envelope();
        let [x0, y0] = envelope.lower();
        let [x1, y1] = envelope.upper();
        Some(Bounds2::new(
            arq_geometry::Point2::new(x0, y0).ok()?,
            arq_geometry::Point2::new(x1, y1).ok()?,
        ))
    }

    pub(crate) fn query(&self, area: Bounds2) -> Vec<EntityId> {
        let tol = Tolerance::default();
        let search = area.expanded(tol.linear()).unwrap_or(area);
        let mut candidates: Vec<_> = self
            .tree
            .locate_in_envelope_intersecting(envelope(search))
            .filter(|entry| entry.bounds().is_some_and(|b| b.intersects(area, tol)))
            .map(|entry| (entry.order, entry.id))
            .collect();
        candidates.sort_unstable();
        candidates.into_iter().map(|(_, id)| id).collect()
    }

    pub(crate) fn apply_change(&mut self, document: &Document, change: &ChangeSet) {
        for &id in change.deleted() {
            self.remove(id);
        }
        let touched = [change.modified(), change.created()].concat();
        for id in document.among_space(&touched, self.space) {
            let bounds = document.entity(id).and_then(|entity| entity.bounds());
            if self.entries.get(&id).map(|entry| entry.envelope) == bounds.map(envelope) {
                continue;
            }
            self.remove(id);
            if let Some(bounds) = bounds {
                let order = *self.order.entry(id).or_insert_with(|| {
                    let order = self.next_order;
                    self.next_order += 1;
                    order
                });
                let entry = Entry::new(id, order, bounds);
                self.tree.insert(entry.clone());
                self.entries.insert(id, entry);
            }
        }
    }

    fn remove(&mut self, id: EntityId) {
        if let Some(entry) = self.entries.remove(&id) {
            self.tree.remove(&entry);
        }
    }
}

fn envelope(bounds: Bounds2) -> AABB<[f64; 2]> {
    let min = bounds.min();
    let max = bounds.max();
    AABB::from_corners([min.x(), min.y()], [max.x(), max.y()])
}

#[cfg(test)]
mod tests {
    use super::Entry;

    #[test]
    fn an_entry_keeps_its_box_once() {
        // Building the tree moves every entry many times: it stays small.
        assert!(
            std::mem::size_of::<Entry>() <= 48,
            "{}",
            std::mem::size_of::<Entry>()
        );
    }
}
