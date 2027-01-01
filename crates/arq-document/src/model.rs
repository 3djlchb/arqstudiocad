//! The own internal model (ADR 0018 D2).
//!
//! ArqStudioCAD's document model is its own; the DWG engine is an adapter.
//! The model owns the layers (name, color, linetype, lineweight, transparency, description,
//! on, frozen, locked, plotted), the current layer, and every LINE, CIRCLE
//! and ARC drawn in plan (geometry, elevation, layer, color): stage 1; and
//! every LWPOLYLINE and INSERT drawn in plan ([`OwnedPolyline`],
//! [`OwnedInsert`], layer, color), and every block definition
//! ([`OwnedBlock`]): stage 2. Reads of those come from here.
//!
//! The model and the engine's database are written together (write-through):
//! every operation that changes an owned thing updates both in the same
//! step, so saving needs no conversion, and what the model does not own
//! (linetype definitions, a curve's thickness and its normal's direction,
//! XDATA, every other kind of entity) stays in the engine's records untouched. Undo and
//! redo restore the engine's images and refresh the model from them.
//! [`Document::check_model`] says whether both still agree.

use std::collections::{BTreeMap, BTreeSet};
use std::sync::Arc as Shared;

use acadrust::EntityType;
use acadrust::tables::normalize_name;

use crate::document::Document;
use crate::entity::{Color, Entity, EntityId, PlanGeometry};
use crate::layers::{Layer, LayerId, read_layer};
use crate::owned_block::{BlockId, OwnedBlock};
use crate::owned_insert::OwnedInsert;
use crate::owned_polyline::OwnedPolyline;
use crate::translate::{
    color_from_codec, handle, plan_of, read_entity_with, read_insert, read_polyline,
};

/// The geometry the model owns of an entity.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum OwnedShape {
    /// A LINE, CIRCLE, ARC, or an ELLIPSE or SPLINE lying in the plan.
    Plan(PlanGeometry),
    /// An LWPOLYLINE.
    Polyline(OwnedPolyline),
    /// An INSERT.
    Insert(OwnedInsert),
}

/// What the model owns of an entity.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct OwnedEntity {
    pub(crate) layer: LayerId,
    pub(crate) color: Color,
    pub(crate) shape: OwnedShape,
}

/// The own model of one drawing.
#[derive(Clone, Debug, Default, PartialEq)]
pub(crate) struct OwnModel {
    /// Every layer, including its assigned linetype, lineweight and transparency. The
    /// linetype definitions remain in the codec's drawing table.
    pub(crate) layers: BTreeMap<LayerId, Layer>,
    /// The current layer (AutoCAD's CLAYER).
    pub(crate) current: LayerId,
    /// Every entity of the kinds it owns, drawn in plan, in any space.
    /// Shared with the snapshots taken: the first edit while one lives
    /// copies the map, and no other.
    pub(crate) entities: Shared<BTreeMap<EntityId, OwnedEntity>>,
    /// Every block definition that is not a space, shared as the entities.
    pub(crate) blocks: Shared<BTreeMap<BlockId, OwnedBlock>>,
    /// The references to a block that is not there: none in a sound file.
    pub(crate) lost: BTreeSet<EntityId>,
}

/// The id found for a name, kept for the next one: what follows an entity
/// is most often on the same layer, or a reference to the same block.
struct LastNamed<'e, F> {
    find: F,
    last: Option<(&'e str, u64)>,
}

impl<'e, F: Fn(&str) -> Option<u64>> LastNamed<'e, F> {
    fn new(find: F) -> Self {
        Self { find, last: None }
    }

    fn id(&mut self, name: &'e str) -> Option<u64> {
        match self.last {
            Some((known, id)) if known == name => Some(id),
            _ => {
                let id = (self.find)(name)?;
                self.last = Some((name, id));
                Some(id)
            }
        }
    }
}

/// What the model owns of `e`, if it is of a kind it owns, drawn in plan on
/// a layer of the table, which `layer` finds by its name; `block` finds a
/// reference's block.
fn owned_of<'e>(
    e: &'e EntityType,
    layer: impl FnOnce(&'e str) -> Option<LayerId>,
    block: impl FnOnce(&'e str) -> Option<BlockId>,
) -> Option<OwnedEntity> {
    let shape = match e {
        EntityType::LwPolyline(p) => OwnedShape::Polyline(OwnedPolyline::read(p).ok()?),
        EntityType::Insert(i) => {
            OwnedShape::Insert(OwnedInsert::read(i, block(&i.block_name)?).ok()?)
        }
        _ => OwnedShape::Plan(plan_of(e)?),
    };
    let common = e.common();
    Some(OwnedEntity {
        layer: layer(&common.layer)?,
        color: color_from_codec(common.color),
        shape,
    })
}

impl Document {
    /// The model as the engine's database describes it now.
    fn model_from_engine(&self) -> OwnModel {
        let mut model = OwnModel {
            layers: self
                .cad()
                .layers
                .iter()
                .map(|l| (l.handle.value(), read_layer(l)))
                .collect(),
            ..OwnModel::default()
        };
        model.current = self.current_layer_from_engine();
        model.blocks = Shared::new(self.blocks_in_engine());
        let mut layers = LastNamed::new(|name: &str| self.layer_in_engine(name));
        let mut blocks = LastNamed::new(|name: &str| self.block_in_engine(name));
        let mut lost = BTreeSet::new();
        // Collected, the map is built at once, not one insertion at a time.
        let owned = self.cad().entities().filter_map(|e| {
            let id = e.common().handle.value();
            let owned = owned_of(e, |name| layers.id(name), |name| blocks.id(name));
            if owned.is_none() && self.is_lost(e) {
                lost.insert(id);
            }
            Some((id, owned?))
        });
        model.entities = Shared::new(owned.collect());
        model.lost = lost;
        model
    }

    fn current_layer_from_engine(&self) -> LayerId {
        let cad = self.cad();
        cad.layers
            .get(&cad.header.current_layer_name)
            .or_else(|| cad.layers.get("0"))
            .map(|l| l.handle.value())
            .expect("layer 0 always exists")
    }

    fn layer_in_engine(&self, name: &str) -> Option<LayerId> {
        Some(self.cad().layers.get(name)?.handle.value())
    }

    /// Whether `e` is a reference to a block that is not there.
    fn is_lost(&self, e: &EntityType) -> bool {
        matches!(e, EntityType::Insert(i) if self.block_in_engine(&i.block_name).is_none())
    }

    /// Builds the whole model from the engine (opening a drawing).
    pub(crate) fn rebuild_model(&mut self) {
        self.model = self.model_from_engine();
    }

    /// Writes the engine's present state of one entity into the model:
    /// added, changed, or gone if the entity no longer exists or is not
    /// owned.
    pub(crate) fn sync_entity(&mut self, id: EntityId) {
        let entity = self.cad().get_entity(handle(id));
        let owned = entity.and_then(|e| {
            let layer = |name: &str| self.layer_in_engine(name);
            owned_of(e, layer, |name| self.block_in_engine(name))
        });
        let lost = owned.is_none() && entity.is_some_and(|e| self.is_lost(e));
        match owned {
            Some(o) => {
                self.model.lost.remove(&id);
                Shared::make_mut(&mut self.model.entities).insert(id, o);
            }
            None => self.forget_entity(id),
        }
        if lost {
            self.model.lost.insert(id);
        }
    }

    /// Takes one entity out of the model, if it is there: the map is copied
    /// for no other.
    pub(crate) fn forget_entity(&mut self, id: EntityId) {
        self.model.lost.remove(&id);
        if self.model.entities.contains_key(&id) {
            Shared::make_mut(&mut self.model.entities).remove(&id);
        }
    }

    /// Writes the engine's layer table and current layer into the model.
    pub(crate) fn sync_layers(&mut self) {
        self.model.layers = self
            .cad()
            .layers
            .iter()
            .map(|l| (l.handle.value(), read_layer(l)))
            .collect();
        self.model.current = self.current_layer_from_engine();
    }

    /// An owned entity as the model describes it.
    pub(crate) fn owned_view(&self, id: EntityId) -> Option<Entity> {
        let owned = self.model.entities.get(&id)?;
        let layer = self.model.layers.get(&owned.layer)?;
        let codec = self.cad().get_entity(handle(id))?;
        let mut entity = match &owned.shape {
            OwnedShape::Plan(plan) => {
                let mut entity = read_entity_with(codec, Some(plan.clone()));
                entity.kind = plan.geometry().kind().name();
                entity
            }
            OwnedShape::Polyline(polyline) => read_polyline(codec, polyline),
            OwnedShape::Insert(insert) => {
                let block = self.model.blocks.get(&insert.block())?;
                read_insert(codec, insert, block.name(), self.block_extent(codec))
            }
        };
        entity.layer = layer.name().to_owned();
        entity.color = owned.color;
        Some(entity)
    }

    /// The lightweight polyline `id` as the model keeps it, if it owns it.
    pub(crate) fn owned_polyline(&self, id: EntityId) -> Option<&OwnedPolyline> {
        match &self.model.entities.get(&id)?.shape {
            OwnedShape::Polyline(polyline) => Some(polyline),
            _ => None,
        }
    }

    /// The block reference `id` as the model keeps it, if it owns it.
    pub(crate) fn owned_insert(&self, id: EntityId) -> Option<&OwnedInsert> {
        match &self.model.entities.get(&id)?.shape {
            OwnedShape::Insert(insert) => Some(insert),
            _ => None,
        }
    }

    /// Every block reference the model owns, anywhere in the drawing.
    pub(crate) fn owned_inserts(&self) -> impl Iterator<Item = (EntityId, &OwnedInsert)> + '_ {
        let entities = self.model.entities.iter();
        entities.filter_map(|(&id, owned)| match &owned.shape {
            OwnedShape::Insert(insert) => Some((id, insert)),
            _ => None,
        })
    }

    /// The layer named `name` (ignoring case), from the model.
    pub(crate) fn model_layer_by_name(&self, name: &str) -> Option<&Layer> {
        let key = normalize_name(name);
        self.model
            .layers
            .values()
            .find(|l| normalize_name(l.name()) == key)
    }

    /// Where the own model and the engine's database disagree: an empty
    /// list when they describe the same drawing. Checked after every core
    /// transaction in debug builds, and by the round-trip corpus.
    pub fn check_model(&self) -> Vec<String> {
        let truth = self.model_from_engine();
        let mut problems = Vec::new();
        if truth.current != self.model.current {
            problems.push(format!(
                "current layer: model {}, engine {}",
                self.model.current, truth.current
            ));
        }
        for (id, layer) in &truth.layers {
            if self.model.layers.get(id) != Some(layer) {
                problems.push(format!("layer {id}: not as the engine has it"));
            }
        }
        for id in self.model.layers.keys() {
            if !truth.layers.contains_key(id) {
                problems.push(format!("layer {id}: in the model only"));
            }
        }
        for (id, block) in truth.blocks.iter() {
            if self.model.blocks.get(id) != Some(block) {
                problems.push(format!("block {id}: not as the engine has it"));
            }
        }
        for id in self.model.blocks.keys() {
            if !truth.blocks.contains_key(id) {
                problems.push(format!("block {id}: in the model only"));
            }
        }
        if truth.lost != self.model.lost {
            problems.push(format!(
                "references to no block: model {:?}, engine {:?}",
                self.model.lost, truth.lost
            ));
        }
        for (id, owned) in truth.entities.iter() {
            if self.model.entities.get(id) != Some(owned) {
                problems.push(format!("entity {id}: not as the engine has it"));
            }
        }
        for id in self.model.entities.keys() {
            if !truth.entities.contains_key(id) {
                problems.push(format!("entity {id}: in the model only"));
            }
        }
        problems
    }
}

#[cfg(test)]
#[path = "model_tests.rs"]
mod tests;
