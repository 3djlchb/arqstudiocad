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

use acadrust::objects::{AssociativeData, ObjectType};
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
}

/// One dependent and what it depends on, as the drawing's associative
/// object says.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Link {
    /// What regenerates it.
    pub kind: LinkKind,
    /// The entity regenerated: the dimension.
    pub dependent: Handle,
    /// The associative object the link comes from (the `AcDbDimAssoc`).
    pub association: Handle,
    /// The entities it depends on, each once, in the order the object
    /// names them.
    pub references: Vec<Handle>,
}

/// What an evaluator makes of a dependent.
#[derive(Clone, Debug, PartialEq)]
pub enum Regenerated {
    /// Its new state, the same entity: same handle and kind.
    Entity(Box<EntityType>),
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
    /// The dependent's new state, read from its references in `cad`.
    fn regenerate(&self, cad: &CadDocument, link: &Link) -> Result<Regenerated, EvaluateError>;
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
    pub(crate) fn derive(&mut self, cad: &CadDocument) {
        self.links.clear();
        self.graph = DependencyGraph::default();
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
            if self.add_edges(&link) {
                self.links.insert(link.dependent, link);
            }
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
        if !self.evaluators.contains_key(&LinkKind::Dimension) {
            return None;
        }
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
        if references.contains(&dependent) {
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
        let mut trial = self.graph.clone();
        trial.add_node(node(link.dependent));
        for reference in &link.references {
            trial.add_node(node(*reference));
            if trial
                .add_dependency(node(*reference), node(link.dependent))
                .is_err()
            {
                return false;
            }
        }
        self.graph = trial;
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

    /// The links this document follows, by dependent.
    pub fn links(&self) -> Vec<Link> {
        self.associativity.links.values().cloned().collect()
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

    /// Regenerates the dependents of what the change being recorded has
    /// touched so far, in the graph's order, each once (ADR 0056 D2, D5):
    /// an evaluator's state written in place, a dependent whose reference
    /// is gone dissociated (D3). An evaluator's error is returned, for the
    /// caller to roll the whole change back.
    pub fn regenerate_dependents(&mut self) -> DocumentResult<()> {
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
            let evaluator = Arc::clone(&self.associativity.evaluators[&link.kind]);
            match evaluator.regenerate(self.cad(), &link) {
                Ok(Regenerated::Entity(entity)) => self.write_regenerated(&link, entity)?,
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
        self.cad_mut()
            .replace_entity_arc(link.dependent, Arc::from(entity));
        self.sync_entity(id);
        Ok(())
    }

    /// `link`'s dependent no longer associative (ADR 0056 D3): its
    /// association object removed, with the dictionary entry and the
    /// reactors that name it, in the change being recorded.
    fn dissociate(&mut self, link: &Link) {
        self.touch_structure();
        let association = link.association;
        let cad = self.cad_mut();
        cad.objects.remove(&association);
        for object in cad.objects.values_mut() {
            if let ObjectType::Dictionary(dictionary) = object {
                dictionary.entries.retain(|(_, h)| *h != association);
            }
        }
        for reference in &link.references {
            let names = cad
                .get_entity(*reference)
                .is_some_and(|e| e.common().reactors.contains(&association));
            if names && let Some(entity) = cad.get_entity_mut(*reference) {
                entity.common_mut().reactors.retain(|h| *h != association);
            }
        }
        self.associativity.forget(link);
        self.note_dissociated(link.dependent.value());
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
