//! What is seen of a drawing (ADR 0072 D9, D10): which space, and how its
//! layers look there. A viewport of a layout freezes layers of its own and
//! may give a layer another color, linetype, lineweight or transparency;
//! model space's tab sees them as the layer table says.

use std::collections::BTreeMap;

use acadrust::Handle;
use acadrust::entities::{EntityType, Viewport};
use acadrust::objects::{KnownXRecordKind, XRecordValue};
use acadrust::types::{Color as CodecColor, LineWeight, Transparency as CodecTransparency};

use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::layers::{Layer, LayerId};
use crate::layouts::Space;
use crate::lineweights::{Lineweight, LineweightSetting};
use crate::translate::{color_from_codec, handle};
use crate::transparency::Transparency;

/// How one layer looks where it looks otherwise than the layer table says.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct LayerLook {
    /// Whether it is frozen here, though it is not elsewhere.
    pub frozen: bool,
    /// Its color here, when it has one of its own.
    pub color: Option<Color>,
    /// Its linetype here, by name.
    pub linetype: Option<String>,
    /// Its lineweight here.
    pub lineweight: Option<Lineweight>,
    /// Its transparency here.
    pub transparency: Option<Transparency>,
}

/// How a viewport sees the layers: those it does not see as the layer
/// table says. Empty in model space's tab.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct LayerLooks(BTreeMap<LayerId, LayerLook>);

impl LayerLooks {
    /// `layers` as they are seen here.
    pub(crate) fn seen(&self, layers: Vec<Layer>) -> Vec<Layer> {
        if self.0.is_empty() {
            return layers;
        }
        layers
            .into_iter()
            .map(|layer| match self.0.get(&layer.id()) {
                Some(look) => layer.looking(look),
                None => layer,
            })
            .collect()
    }

    /// How `layer` looks here, when it is not as the layer table says.
    pub fn of(&self, layer: LayerId) -> Option<&LayerLook> {
        self.0.get(&layer)
    }

    /// Whether every layer is seen as the layer table says.
    pub fn is_empty(&self) -> bool {
        self.0.is_empty()
    }
}

/// What a scene shows of a drawing: one of its spaces, its layers as they
/// look there. By default model space, as its tab shows it.
#[derive(Clone, Debug, PartialEq)]
pub struct Sight {
    /// The space whose objects are seen.
    pub space: Space,
    /// How the layers look.
    pub layers: LayerLooks,
}

impl Default for Sight {
    fn default() -> Self {
        Self {
            space: Space::Model,
            layers: LayerLooks::default(),
        }
    }
}

impl Document {
    /// The layers as `looks` shows them, their objects not counted: "0"
    /// first, then by name.
    pub fn layers_seen(&self, looks: &LayerLooks) -> Vec<Layer> {
        looks.seen(self.layers_uncounted())
    }

    /// How the layers look through the viewport `id` of a layout; as the
    /// layer table says when there is no such viewport.
    pub fn layer_looks(&self, id: EntityId) -> LayerLooks {
        let Some(EntityType::Viewport(viewport)) = self.cad().get_entity(handle(id)) else {
            return LayerLooks::default();
        };
        self.looks_through(viewport)
    }

    pub(crate) fn looks_through(&self, viewport: &Viewport) -> LayerLooks {
        let mut looks: BTreeMap<LayerId, LayerLook> = BTreeMap::new();
        for layer in &viewport.frozen_layers {
            looks.entry(layer.value()).or_default().frozen = true;
        }
        let here = viewport.common.handle;
        for layer in self.cad().layers.iter() {
            let given = |kind| self.look_given(layer.handle, kind, here);
            let look = LayerLook {
                frozen: false,
                color: given(KnownXRecordKind::LayerViewportColorOverride).and_then(color_of),
                linetype: given(KnownXRecordKind::LayerViewportLinetypeOverride)
                    .and_then(|value| self.linetype_of(&value)),
                lineweight: given(KnownXRecordKind::LayerViewportLineweightOverride)
                    .and_then(|value| lineweight_of(&value)),
                transparency: given(KnownXRecordKind::LayerViewportAlphaOverride)
                    .and_then(|value| transparency_of(&value)),
            };
            if look != LayerLook::default() {
                let kept = looks.entry(layer.handle.value()).or_default();
                *kept = LayerLook {
                    frozen: kept.frozen,
                    ..look
                };
            }
        }
        looks.retain(|id, _| self.layer_uncounted(*id).is_some());
        LayerLooks(looks)
    }

    /// What `layer` is given of `kind` in the viewport `here`.
    fn look_given(
        &self,
        layer: Handle,
        kind: KnownXRecordKind,
        here: Handle,
    ) -> Option<XRecordValue> {
        self.cad()
            .layer_viewport_overrides(layer, kind)
            .into_iter()
            .find(|(viewport, _)| *viewport == here)
            .map(|(_, value)| value)
    }

    fn linetype_of(&self, value: &XRecordValue) -> Option<String> {
        let XRecordValue::Handle(found) = value else {
            return None;
        };
        self.cad()
            .line_types
            .iter()
            .find(|l| l.handle == *found)
            .map(|l| l.name.clone())
    }
}

/// A color as DWG packs it in 32 bits: what gives it in the top byte, an
/// index or red, green and blue in the others.
fn color_of(value: XRecordValue) -> Option<Color> {
    let XRecordValue::Int32(packed) = value else {
        return None;
    };
    let [blue, green, red, method] = packed.to_le_bytes();
    let color = match method {
        0xC2 => CodecColor::Rgb {
            r: red,
            g: green,
            b: blue,
        },
        0xC3 => CodecColor::Index(blue),
        _ => return None,
    };
    Some(color_from_codec(color))
}

fn lineweight_of(value: &XRecordValue) -> Option<Lineweight> {
    let XRecordValue::Int32(value) = value else {
        return None;
    };
    let weight = LineWeight::from_value(i16::try_from(*value).ok()?);
    Some(LineweightSetting::from_codec(weight).of_layer())
}

fn transparency_of(value: &XRecordValue) -> Option<Transparency> {
    let XRecordValue::Int32(value) = value else {
        return None;
    };
    CodecTransparency::from_layer_alpha_value(value.cast_unsigned()).map(Transparency::of_layer)
}

#[cfg(test)]
#[path = "seen_tests.rs"]
mod tests;
