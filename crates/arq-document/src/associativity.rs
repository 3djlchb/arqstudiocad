//! The parametric engine in the document (milestone 04.1, ADR 0056).
//!
//! The document's links say which entity depends on which: a dimension on
//! the line it measures. They are derived from the associative objects the
//! drawing keeps (ADR 0056 D1): an `AcDbDimAssoc` now, read by AcadRust as
//! an [`AssocDimensionAssociation`]. They are never saved themselves; the
//! objects they come from are, as read or as regeneration left them.
//!
//! A link is followed only when an [`Evaluator`] for its kind is set: what
//! ours cannot regenerate is kept as read, its dependent as stored, and
//! nothing waits on it. Before a change is committed, the dependents of
//! what it touched are regenerated in the graph's order (D2); one whose
//! reference is gone, or that its evaluator cannot place, dissociates
//! (D3). Evaluators are pure Rust functions (D4).

use std::collections::{BTreeMap, BTreeSet};
use std::fmt;
use std::sync::Arc;

use acadrust::objects::{AssocDimensionAssociation, AssociativeData, ObjectType};
use acadrust::{CadDocument, EntityType, Handle};

use crate::dependency_graph::{DependencyGraph, DependencyNode};
use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// What kind of associative object a link comes from, and so which
/// evaluator regenerates its dependent.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum LinkKind {
    /// An associative dimension (`AcDbDimAssoc`).
    Dimension,
    /// An associative hatch, which names its objects itself (ADR 0070 D6):
    /// the document finds its loops again, without an evaluator.
    Hatch,
    /// A layout's viewport clipped to an object, its edge (ADR 0072 D4):
    /// the document puts the box around it, without an evaluator.
    Viewport,
}

/// One dependent and what it depends on, as the drawing's associative
/// object says.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Link {
    /// What regenerates it.
    pub kind: LinkKind,
    /// The entity regenerated: the dimension, the hatch.
    pub dependent: Handle,
    /// The associative object the link comes from (the `AcDbDimAssoc`), or
    /// the hatch itself.
    pub association: Handle,
    /// The entities it depends on, each once, in the order the object
    /// names them.
    pub references: Vec<Handle>,
}

impl Link {
    /// Whether the dependent itself names what it follows, without an
    /// associative object that says so.
    pub(crate) fn is_its_own(&self) -> bool {
        matches!(self.kind, LinkKind::Hatch | LinkKind::Viewport)
    }
}

/// What an evaluator makes of a dependent.
#[derive(Clone, Debug, PartialEq)]
pub enum Regenerated {
    /// Its new state, the same entity: same handle and kind.
    Entity(Box<EntityType>),
    /// Nothing to do: it is where its references put it.
    Unchanged,
    /// Its new state, if it changed, and its association as it is now: a
    /// reference that no longer holds dropped (a dimension's point moved
    /// away from its object, as AutoCAD's), a place along its object
    /// written again. An association left with no reference dissociates
    /// the dependent.
    Followed {
        /// The dependent's new state, or `None` when only its association
        /// changed.
        entity: Option<Box<EntityType>>,
        /// The association as it is to be kept.
        association: Box<AssocDimensionAssociation>,
    },
    /// Its references no longer give it a place (the point a snap named is
    /// gone): it stays as it was, no longer associative (ADR 0056 D3).
    Dissociate,
}

/// Why an evaluator could not regenerate a dependent: the whole operation
/// fails, the drawing unchanged (ADR 0056 D2).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct EvaluateError(pub String);

impl fmt::Display for EvaluateError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0)
    }
}

/// Regenerates one kind of dependent (ADR 0056 D4): a pure function of
/// the drawing as it is and the link, which edits nothing itself.
pub trait Evaluator: Send + Sync {
    /// The dependent's new state, read from its references in `cad`;
    /// `touched` holds what the change has edited so far, the dependent
    /// itself maybe among them.
    fn regenerate(
        &self,
        cad: &CadDocument,
        link: &Link,
        touched: &BTreeSet<Handle>,
    ) -> Result<Regenerated, EvaluateError>;

    /// Whether this evaluator follows the dimension `association` links: one
    /// it does not is kept as read, its dimension as stored (ADR 0059 D4).
    fn follows(&self, _cad: &CadDocument, _association: &AssocDimensionAssociation) -> bool {
        true
    }
}

/// The links, their graph and the evaluators, owned by the document.
#[derive(Clone, Default)]
pub(crate) struct Associativity {
    evaluators: BTreeMap<LinkKind, Arc<dyn Evaluator>>,
    /// By dependent.
    links: BTreeMap<Handle, Link>,
    graph: DependencyGraph,
}

fn node(handle: Handle) -> DependencyNode {
    DependencyNode::new(handle.value())
}

impl Associativity {
    /// Whether nothing is followed: no evaluator, or no link.
    pub(crate) fn is_idle(&self) -> bool {
        self.links.is_empty()
    }

    /// The links and the graph derived again from `cad`'s associative
    /// objects (ADR 0056 D1): those an evaluator is set for, whose
    /// dependent and references are entities of the drawing, and that
    /// close no cycle (D5). Without an evaluator nothing is walked.
    ///
    /// The hatches and the viewports are kept as they are: they are
    /// entities, followed one by one as they change
    /// ([`Self::derive_followers`]).
    pub(crate) fn derive(&mut self, cad: &CadDocument) {
        let all = std::mem::take(&mut self.links);
        self.graph = DependencyGraph::default();
        for link in all.into_values().filter(Link::is_its_own) {
            self.follow(link);
        }
        if self.evaluators.is_empty() {
            return;
        }
        // By handle, so a cycle refused is always the same one.
        let mut found: Vec<Link> = cad
            .objects
            .values()
            .filter_map(|object| self.link_of(cad, object))
            .collect();
        found.sort_by_key(|link| link.dependent);
        for link in found {
            if self.links.contains_key(&link.dependent) {
                continue; // a second association for one dimension: the first
            }
            self.follow(link);
        }
    }

    /// The links of `followers`, hatches and viewports, derived again from
    /// them as they are in `cad`.
    pub(crate) fn derive_followers(
        &mut self,
        cad: &CadDocument,
        followers: impl IntoIterator<Item = Handle>,
    ) {
        for handle in followers {
            if let Some(link) = self.links.get(&handle).cloned() {
                self.forget(&link);
            }
            let link = match cad.get_entity(handle) {
                Some(EntityType::Hatch(hatch)) => crate::hatch_follow::link_of(cad, hatch),
                Some(EntityType::Viewport(v)) => crate::clipped::link_of(cad, v),
                _ => None,
            };
            if let Some(link) = link {
                self.follow(link);
            }
        }
    }

    /// Follows `link` from now on, unless it would close a cycle.
    fn follow(&mut self, link: Link) {
        if self.add_edges(&link) {
            self.links.insert(link.dependent, link);
        }
    }

    /// The link `object` makes, if it is one this document follows.
    fn link_of(&self, cad: &CadDocument, object: &ObjectType) -> Option<Link> {
        let ObjectType::Associative(object) = object else {
            return None;
        };
        let AssociativeData::DimensionAssociation(association) = &object.data else {
            return None;
        };
        let evaluator = self.evaluators.get(&LinkKind::Dimension)?;
        // From paper space to model space through a viewport waits for
        // layouts (04.5); a reference into an xref too.
        if association.trans_space {
            return None;
        }
        let mut references = Vec::new();
        for reference in association.references.iter().flatten() {
            if !reference.xref_paths.is_empty() || !reference.intersection_xref_paths.is_empty() {
                return None;
            }
            for handle in reference
                .xrefs
                .iter()
                .chain(&reference.intersection_objects)
            {
                if !handle.is_null() && !references.contains(handle) {
                    references.push(*handle);
                }
            }
        }
        let dependent = association.dimension;
        let exists = |h: &Handle| cad.get_entity(*h).is_some();
        if !exists(&dependent) || references.is_empty() || !references.iter().all(exists) {
            return None;
        }
        if references.contains(&dependent) || !evaluator.follows(cad, association) {
            return None;
        }
        Some(Link {
            kind: LinkKind::Dimension,
            dependent,
            association: object.handle,
            references,
        })
    }

    /// Adds `link`'s edges, all or none: false if one would close a cycle.
    fn add_edges(&mut self, link: &Link) -> bool {
        self.graph.add_node(node(link.dependent));
        for (at, reference) in link.references.iter().enumerate() {
            self.graph.add_node(node(*reference));
            let edge = self
                .graph
                .add_dependency(node(*reference), node(link.dependent));
            if edge.is_err() {
                for added in &link.references[..at] {
                    self.graph
                        .remove_dependency(node(*added), node(link.dependent));
                }
                return false;
            }
        }
        true
    }

    /// Forgets `link`: its edges leave the graph.
    fn forget(&mut self, link: &Link) {
        self.links.remove(&link.dependent);
        for reference in &link.references {
            self.graph
                .remove_dependency(node(*reference), node(link.dependent));
        }
    }
}

impl Document {
    /// Sets the evaluator of one kind of link (ADR 0056 D4) and derives
    /// the links again: from now on the dependents of that kind follow
    /// what they reference.
    pub fn set_evaluator(&mut self, kind: LinkKind, evaluator: Arc<dyn Evaluator>) {
        self.associativity.evaluators.insert(kind, evaluator);
        self.derive_links();
    }

    /// No evaluator set: nothing followed, every link kept as read.
    #[cfg(test)]
    pub(crate) fn clear_evaluators(&mut self) {
        self.associativity.evaluators.clear();
        self.derive_links();
    }

    /// The links this document follows, by dependent.
    pub fn links(&self) -> Vec<Link> {
        self.associativity.links.values().cloned().collect()
    }

    /// Finds the hatches and the viewports that follow their objects, on
    /// opening a drawing or after filling one outside a change.
    pub(crate) fn find_followers(&mut self) {
        let is_one = |e: &&EntityType| match e {
            EntityType::Hatch(h) => h.is_associative,
            EntityType::Viewport(v) => !v.clip_boundary_handle.is_null(),
            _ => false,
        };
        let followers = self.cad().entities().filter(is_one);
        let mut followers: Vec<Handle> = followers.map(|e| e.common().handle).collect();
        let known = self.associativity.links.values();
        followers.extend(
            known
                .filter(|link| link.is_its_own())
                .map(|link| link.dependent),
        );
        self.derive_followers(followers);
    }

    /// The links of `followers`, hatches and viewports, derived again:
    /// after a change, undo or redo that touched them.
    pub(crate) fn derive_followers(&mut self, followers: Vec<Handle>) {
        if followers.is_empty() {
            return;
        }
        let mut associativity = std::mem::take(&mut self.associativity);
        associativity.derive_followers(self.cad(), followers);
        self.associativity = associativity;
    }

    /// Whether `id` is a dependent this document regenerates.
    pub fn is_associative(&self, id: crate::EntityId) -> bool {
        self.associativity.links.contains_key(&Handle::new(id))
    }

    /// The links derived again from the drawing's associative objects: on
    /// opening it, and after a change, undo or redo that touched them.
    pub(crate) fn derive_links(&mut self) {
        let mut associativity = std::mem::take(&mut self.associativity);
        associativity.derive(self.cad());
        self.associativity = associativity;
    }

    /// Makes what depends on what the change being recorded has touched
    /// follow it, before the change ends (ADR 0056 D2): the dependents the
    /// links name, then the tables made from the drawing's blocks (ADR 0069
    /// D9).
    pub fn regenerate_dependents(&mut self) -> DocumentResult<()> {
        self.regenerate_links()?;
        self.regenerate_block_tables()
    }

    /// Regenerates the dependents of what the change being recorded has
    /// touched so far, in the graph's order, each once (ADR 0056 D2, D5):
    /// an evaluator's state written in place, a dependent whose reference
    /// is gone dissociated (D3). An evaluator's error is returned, for the
    /// caller to roll the whole change back.
    fn regenerate_links(&mut self) -> DocumentResult<()> {
        if self.associativity.is_idle() || self.recording.is_none() {
            return Ok(());
        }
        let touched = self.touched_so_far();
        let changed: Vec<DependencyNode> = touched
            .iter()
            .map(|h| node(*h))
            .filter(|n| self.associativity.graph.contains_node(*n))
            .collect();
        if changed.is_empty() {
            return Ok(());
        }
        // A dependent edited itself still follows what it references.
        let stale: Vec<DependencyNode> = touched
            .iter()
            .filter(|h| self.associativity.links.contains_key(h))
            .map(|h| node(*h))
            .collect();
        let order = self
            .associativity
            .graph
            .regeneration_order_with(changed, stale)
            .map_err(|e| DocumentError::UnsupportedOperation(e.to_string()))?;
        for dependent in order {
            let handle = Handle::new(dependent.value());
            let Some(link) = self.associativity.links.get(&handle).cloned() else {
                continue; // a reference only
            };
            if self.cad().get_entity(link.dependent).is_none() {
                // The dependent itself is gone: its association goes with
                // it when the drawing is written.
                self.associativity.forget(&link);
                continue;
            }
            if link
                .references
                .iter()
                .any(|r| self.cad().get_entity(*r).is_none())
            {
                self.dissociate(&link);
                continue;
            }
            if link.is_its_own() {
                let follows = match link.kind {
                    LinkKind::Viewport => self.follow_edge(&link)?,
                    _ => self.follow_boundary(&link, &touched)?,
                };
                if !follows {
                    self.dissociate(&link);
                }
                continue;
            }
            let evaluator = Arc::clone(&self.associativity.evaluators[&link.kind]);
            match evaluator.regenerate(self.cad(), &link, &touched) {
                Ok(Regenerated::Entity(entity)) => self.write_regenerated(&link, entity)?,
                Ok(Regenerated::Unchanged) => {}
                Ok(Regenerated::Followed {
                    entity,
                    association,
                }) => {
                    if association.references.iter().all(Vec::is_empty) {
                        self.dissociate(&link);
                        continue;
                    }
                    if let Some(entity) = entity {
                        self.write_regenerated(&link, entity)?;
                    }
                    self.write_association(&link, *association);
                }
                Ok(Regenerated::Dissociate) => self.dissociate(&link),
                Err(error) => {
                    return Err(DocumentError::Regeneration {
                        id: link.dependent.value(),
                        reason: error.0,
                    });
                }
            }
        }
        Ok(())
    }

    /// Writes an evaluator's new state of `link`'s dependent in place.
    fn write_regenerated(&mut self, link: &Link, entity: Box<EntityType>) -> DocumentResult<()> {
        let id = link.dependent.value();
        let before = self
            .cad()
            .get_entity(link.dependent)
            .ok_or(DocumentError::EntityNotFound(id))?;
        let same_kind = std::mem::discriminant(before) == std::mem::discriminant(entity.as_ref());
        if entity.common().handle != link.dependent || !same_kind {
            return Err(DocumentError::Regeneration {
                id,
                reason: "the evaluator made another entity".into(),
            });
        }
        let dimension = matches!(entity.as_ref(), EntityType::Dimension(_));
        self.cad_mut()
            .replace_entity_arc(link.dependent, Arc::from(entity));
        // A dimension is drawn by its block: made again from where it is
        // now (ADR 0059 D2), when the generator makes it; one it does not
        // keeps the block it has.
        if dimension {
            self.write_dimension_block(link.dependent)?;
        }
        self.sync_entity(id);
        Ok(())
    }

    /// Keeps `association` as `link`'s association object, when it
    /// changed: a reference it no longer names loses its reactor to it.
    fn write_association(&mut self, link: &Link, association: AssocDimensionAssociation) {
        let unchanged = matches!(
            self.cad().objects.get(&link.association),
            Some(ObjectType::Associative(o))
                if matches!(&o.data, AssociativeData::DimensionAssociation(a) if *a == association)
        );
        if unchanged {
            return;
        }
        self.touch_structure();
        let named: BTreeSet<Handle> = association
            .references
            .iter()
            .flatten()
            .flat_map(|r| r.xrefs.iter().chain(&r.intersection_objects))
            .copied()
            .collect();
        let handle = link.association;
        let cad = self.cad_mut();
        if let Some(ObjectType::Associative(o)) = cad.objects.get_mut(&handle) {
            o.data = AssociativeData::DimensionAssociation(association);
        }
        for reference in link.references.iter().filter(|r| !named.contains(r)) {
            if let Some(entity) = cad.get_entity_mut(*reference) {
                entity.common_mut().reactors.retain(|h| *h != handle);
            }
        }
    }

    /// `link`'s dependent no longer associative (ADR 0056 D3): a hatch
    /// without its objects, a viewport without its edge, or a dimension's
    /// association removed, with the dictionary entry; and the reactors that
    /// name it, in the change being recorded.
    pub(crate) fn dissociate(&mut self, link: &Link) {
        let association = link.association;
        if link.is_its_own() {
            match self.cad_mut().get_entity_mut(association) {
                Some(EntityType::Hatch(hatch)) => crate::hatch_follow::unfollow(hatch),
                Some(EntityType::Viewport(v)) => crate::clipped::unclip(v),
                _ => {}
            }
        } else {
            self.touch_structure();
            let cad = self.cad_mut();
            cad.objects.remove(&association);
            for object in cad.objects.values_mut() {
                if let ObjectType::Dictionary(dictionary) = object {
                    dictionary.entries.retain(|(_, h)| *h != association);
                }
            }
        }
        let cad = self.cad_mut();
        for reference in &link.references {
            let names = cad
                .get_entity(*reference)
                .is_some_and(|e| e.common().reactors.contains(&association));
            if names && let Some(entity) = cad.get_entity_mut(*reference) {
                entity.common_mut().reactors.retain(|h| *h != association);
            }
        }
        self.associativity.forget(link);
        // A viewport is a rectangle from then on, which is seen.
        if link.kind != LinkKind::Viewport {
            self.note_dissociated(link.dependent.value());
        }
    }

    /// Every entity the change being recorded has touched so far.
    fn touched_so_far(&mut self) -> BTreeSet<Handle> {
        self.take_touched();
        self.recording
            .as_ref()
            .map(|r| r.taken_handles())
            .unwrap_or_default()
    }
}

#[cfg(test)]
#[path = "associativity_tests.rs"]
mod tests;
