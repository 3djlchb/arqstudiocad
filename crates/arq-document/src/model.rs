//! The own internal model (ADR 0018 D2).
//!
//! ArqStudioCAD's document model is its own; the DWG engine is an adapter.
//! The model owns the layers (name, color, linetype, lineweight, transparency, description,
//! on, frozen, locked, plotted), the current layer, and every LINE, CIRCLE
//! and ARC drawn in plan (geometry, elevation, layer, color): stage 1; and
//! every LWPOLYLINE drawn in plan ([`OwnedPolyline`], layer, color), the
//! first of stage 2. Reads of those come from here.
//!
//! The model and the engine's database are written together (write-through):
//! every operation that changes an owned thing updates both in the same
//! step, so saving needs no conversion, and what the model does not own
//! (linetype definitions, a curve's thickness and its normal's direction,
//! XDATA, every other kind of entity) stays in the engine's records untouched. Undo and
//! redo restore the engine's images and refresh the model from them.
//! [`Document::check_model`] says whether both still agree.

use std::collections::BTreeMap;
use std::sync::Arc as Shared;

use acadrust::EntityType;
use acadrust::tables::normalize_name;

use crate::document::Document;
use crate::entity::{Color, Entity, EntityId, PlanGeometry};
use crate::layers::{Layer, LayerId, read_layer};
use crate::owned_polyline::OwnedPolyline;
use crate::translate::{color_from_codec, handle, plan_of, read_entity_with, read_polyline};

/// The geometry the model owns of an entity.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum OwnedShape {
    /// A LINE, CIRCLE, ARC, or an ELLIPSE or SPLINE lying in the plan.
    Plan(PlanGeometry),
    /// An LWPOLYLINE.
    Polyline(OwnedPolyline),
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
        // Collected, the map is built at once, not one insertion at a time.
        let owned = self
            .cad()
            .entities()
            .filter_map(|e| Some((e.as_entity().handle().value(), self.owned_from_engine(e)?)));
        model.entities = Shared::new(owned.collect());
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

    /// What the model owns of `e`, if it is of a kind it owns, drawn in
    /// plan on a layer of the table.
    fn owned_from_engine(&self, e: &EntityType) -> Option<OwnedEntity> {
        let shape = match e {
            EntityType::LwPolyline(p) => OwnedShape::Polyline(OwnedPolyline::read(p).ok()?),
            _ => OwnedShape::Plan(plan_of(e)?),
        };
        let common = e.as_entity();
        let layer = self.cad().layers.get(common.layer())?.handle.value();
        Some(OwnedEntity {
            layer,
            color: color_from_codec(common.color()),
            shape,
        })
    }

    /// Builds the whole model from the engine (opening a drawing).
    pub(crate) fn rebuild_model(&mut self) {
        self.model = self.model_from_engine();
    }

    /// Writes the engine's present state of one entity into the model:
    /// added, changed, or gone if the entity no longer exists or is not
    /// owned.
    pub(crate) fn sync_entity(&mut self, id: EntityId) {
        let owned = self
            .cad()
            .get_entity(handle(id))
            .and_then(|e| self.owned_from_engine(e));
        match owned {
            Some(o) => {
                Shared::make_mut(&mut self.model.entities).insert(id, o);
            }
            None => self.forget_entity(id),
        }
    }

    /// Takes one entity out of the model, if it is there: the map is copied
    /// for no other.
    pub(crate) fn forget_entity(&mut self, id: EntityId) {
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
        };
        entity.layer = layer.name().to_owned();
        entity.color = owned.color;
        Some(entity)
    }

    /// The lightweight polyline `id` as the model keeps it, if it owns it.
    pub(crate) fn owned_polyline(&self, id: EntityId) -> Option<&OwnedPolyline> {
        match &self.model.entities.get(&id)?.shape {
            OwnedShape::Polyline(polyline) => Some(polyline),
            OwnedShape::Plan(_) => None,
        }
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
