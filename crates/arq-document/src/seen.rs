//! What is seen of a drawing (ADR 0072 D9, D10): which space, and how its
//! layers look there. A viewport of a layout freezes layers of its own and
//! may give a layer another color, linetype, lineweight or transparency;
//! model space's tab sees them as the layer table says.

use std::collections::BTreeMap;
use std::sync::Arc;

use acadrust::Handle;
use acadrust::entities::{EntityType, Viewport};
use acadrust::objects::{KnownXRecordKind, XRecordEntry, XRecordValue};
use acadrust::types::{Color as CodecColor, LineWeight, Transparency as CodecTransparency};

use crate::annotation::AnnotationSight;
use crate::change::LayerNote;
use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::layers::{Layer, LayerId};
use crate::layouts::Space;
use crate::lineweights::{Lineweight, LineweightSetting};
use crate::plot_styles::PlotStyleTable;
use crate::translate::{color_from_codec, handle};
use crate::transparency::Transparency;

/// Where a layer keeps what each viewport gives it, and by which code.
const LOOKS: [(KnownXRecordKind, &str, i32); 4] = [
    (
        KnownXRecordKind::LayerViewportColorOverride,
        "ADSK_XREC_LAYER_COLOR_OVR",
        420,
    ),
    (
        KnownXRecordKind::LayerViewportLinetypeOverride,
        "ADSK_XREC_LAYER_LINETYPE_OVR",
        343,
    ),
    (
        KnownXRecordKind::LayerViewportLineweightOverride,
        "ADSK_XREC_LAYER_LINEWT_OVR",
        91,
    ),
    (
        KnownXRecordKind::LayerViewportAlphaOverride,
        "ADSK_XREC_LAYER_ALPHA_OVR",
        440,
    ),
];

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
/// look there, and its annotations at a scale. By default model space with
/// every layer as the table says and every annotation as its own data.
#[derive(Clone, Debug, PartialEq)]
pub struct Sight {
    /// The space whose objects are seen.
    pub space: Space,
    /// How the layers look.
    pub layers: LayerLooks,
    /// At which scale annotations are seen (ADR 0073 D5); as their own data
    /// say when none is given, as on the paper.
    pub annotations: Option<AnnotationSight>,
    /// How many times longer the linetypes are (MSLTSCALE).
    pub linetypes: f64,
    /// The table whose colors and widths it is seen with, as it will be
    /// plotted (ADR 0074 D4); `None`: with the drawing's own.
    pub plot_styles: Option<Arc<PlotStyleTable>>,
    /// Whether it is seen as it reaches the paper (ADR 0074 D8): without
    /// what is on a layer that is not plotted, and each thing saying its
    /// layer ([`crate::LineStyle::layer`]).
    pub plotted: bool,
}

impl Default for Sight {
    fn default() -> Self {
        Self {
            space: Space::Model,
            layers: LayerLooks::default(),
            annotations: None,
            linetypes: 1.0,
            plot_styles: None,
            plotted: false,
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

    /// Freezes `layers` in `viewports` of the layouts, or thaws them there;
    /// with `None`, each is as in a new viewport. Elsewhere they stay as
    /// they are, and one frozen in the whole drawing stays frozen.
    pub fn freeze_layers_in(
        &mut self,
        viewports: &[EntityId],
        layers: &[LayerId],
        frozen: Option<bool>,
    ) -> DocumentResult<()> {
        let mut wanted = Vec::with_capacity(layers.len());
        for id in layers {
            let layer = self
                .layer_uncounted(*id)
                .ok_or(DocumentError::LayerIdNotFound(*id))?;
            let frozen = frozen.unwrap_or(layer.is_frozen_in_new_viewports());
            wanted.push((handle(*id), frozen));
        }
        for id in viewports {
            let mut changed = self.window_of(*id)?.clone();
            for (layer, frozen) in &wanted {
                if !frozen {
                    changed.frozen_layers.retain(|l| l != layer);
                } else if !changed.frozen_layers.contains(layer) {
                    changed.frozen_layers.push(*layer);
                }
            }
            self.put_viewport(*id, changed);
        }
        Ok(())
    }

    /// The layers have in `viewports` the color, linetype, lineweight and
    /// transparency they have in the drawing: what each gave them of its
    /// own is dropped. Those frozen in it stay so.
    pub fn drop_layer_looks(&mut self, viewports: &[EntityId]) -> DocumentResult<()> {
        for id in viewports {
            self.window_of(*id)?;
        }
        let gone: Vec<Handle> = viewports.iter().map(|id| handle(*id)).collect();
        let layers: Vec<Handle> = self.cad().layers.iter().map(|l| l.handle).collect();
        for layer in layers {
            for (kind, key, code) in LOOKS {
                let given = self.cad().layer_viewport_overrides(layer, kind);
                if !given.iter().any(|(viewport, _)| gone.contains(viewport)) {
                    continue;
                }
                self.touch_structure();
                self.note_layer(layer.value(), LayerNote::Modified);
                if let Some(record) = self.cad_mut().xrecord_mut(layer, key) {
                    drop_given(&mut record.entries, &gone, code);
                    record.synchronize_object_references();
                }
            }
        }
        Ok(())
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

/// Takes from a layer's record what it gives in the viewports `gone`: the
/// viewport and the value of `code` after it, and the section they were in,
/// if nothing is left there.
fn drop_given(entries: &mut Vec<XRecordEntry>, gone: &[Handle], code: i32) {
    let is_gone =
        |e: &XRecordEntry| e.code == 335 && e.value.as_handle().is_some_and(|h| gone.contains(&h));
    let mut kept: Vec<XRecordEntry> = Vec::with_capacity(entries.len());
    let mut all = std::mem::take(entries).into_iter().peekable();
    while let Some(entry) = all.next() {
        if is_gone(&entry) {
            all.next_if(|next| next.code == code);
            continue;
        }
        let closes = is_mark(&entry, |text| text.ends_with('}'));
        if closes
            && kept
                .last()
                .is_some_and(|e| is_mark(e, |t| t.starts_with('{')))
        {
            kept.pop();
            continue;
        }
        kept.push(entry);
    }
    *entries = kept;
}

/// Whether `entry` opens or closes a section, as `says`.
fn is_mark(entry: &XRecordEntry, says: impl Fn(&str) -> bool) -> bool {
    entry.code == 102 && matches!(&entry.value, XRecordValue::String(text) if says(text))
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
