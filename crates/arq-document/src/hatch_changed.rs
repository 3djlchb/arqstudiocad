//! A hatch of the drawing made in another way (ADR 0070 D5): its fill, how
//! it takes its islands, where its pattern starts, its background, color,
//! layer and transparency. Its boundary, and all that is not changed, stay
//! as they are in the file.

use acadrust::EntityType;
use acadrust::entities::Hatch;
use acadrust::types::Transparency as CodecTransparency;
use arq_geometry::Point2;

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_made::{
    HATCH_ORIGIN, HatchFill, HatchLook, OWN_DATA, codec_transparency, style_of, usable, vector,
};
use crate::hatch_shapes::BACKGROUND;
use crate::ocs::plan_normal;
use crate::translate::{color_to_codec, handle};

/// Which parts of a [`HatchLook`] [`Document::change_hatch`] gives.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
#[allow(clippy::struct_excessive_bools)]
pub struct HatchParts {
    /// What it fills its area with.
    pub fill: bool,
    /// Which of the areas inside one another it fills.
    pub islands: bool,
    /// Where its pattern starts.
    pub origin: bool,
    /// The color behind its pattern, or none.
    pub background: bool,
    /// Its color; the current one when the look has none.
    pub color: bool,
    /// Its layer; the current one when the look has none.
    pub layer: bool,
    /// Its transparency; its layer's when the look has none.
    pub transparency: bool,
    /// Whether it follows its boundary. It can only be left without it: to
    /// follow one it has to be given its objects.
    pub associative: bool,
}

impl Document {
    /// Those of `ids` that are hatches [`Document::change_hatch`] changes.
    pub fn hatches_among(&self, ids: &[EntityId]) -> Vec<EntityId> {
        let is_one = |id: &EntityId| {
            let entity = self.cad().get_entity(handle(*id));
            matches!(entity, Some(EntityType::Hatch(hatch)) if !hatch.is_mpolygon)
        };
        ids.iter().copied().filter(is_one).collect()
    }

    /// HATCHEDIT: gives hatch `id` the `parts` of `look`. Whether that
    /// changed it; one that is so already is left untouched.
    pub fn change_hatch(
        &mut self,
        id: EntityId,
        look: &HatchLook,
        parts: HatchParts,
    ) -> DocumentResult<bool> {
        let before = match self.cad().get_entity(handle(id)) {
            Some(EntityType::Hatch(hatch)) if !hatch.is_mpolygon => hatch,
            Some(_) => return Err(refused("only a hatch can be changed so")),
            None => return Err(DocumentError::EntityNotFound(id)),
        };
        let mut hatch = before.clone();
        if parts.fill || parts.origin {
            self.fill_again(id, &mut hatch, look, parts)?;
        }
        if parts.background {
            let behind = self.new_hatch(&HatchLook {
                background: look.background,
                ..HatchLook::new(HatchFill::Solid)
            })?;
            let data = &mut hatch.common.extended_data;
            for app in [BACKGROUND, OWN_DATA] {
                match behind.common.extended_data.get_record(app) {
                    Some(record) => data.upsert_record(record.clone()),
                    None => drop(data.remove_record(app)),
                }
            }
        }
        if parts.islands {
            hatch.style = style_of(look.islands);
        }
        let common = &mut hatch.common;
        if parts.color {
            let color = look.color.unwrap_or_else(|| self.current_color());
            let color = color_to_codec(usable(color)?);
            if common.color != color {
                common.color = color;
                // The one of a color book it had.
                common.color_name = None;
                common.color_book_handle = None;
            }
        }
        if parts.layer {
            let layer = match &look.layer {
                Some(name) => self
                    .layer_by_name_uncounted(name)
                    .ok_or_else(|| DocumentError::LayerNotFound(name.clone()))?,
                None => self.current_layer_uncounted(),
            };
            if common.layer != layer.name() {
                layer.name().clone_into(&mut common.layer);
                common.layer_handle = Some(handle(layer.id()));
            }
        }
        if parts.transparency {
            common.transparency = match look.transparency {
                Some(percent) => codec_transparency(percent)?,
                None => CodecTransparency::BY_LAYER,
            };
        }
        if parts.associative && !look.associative {
            crate::hatch_follow::unfollow(&mut hatch);
        }
        if hatch == *before {
            return Ok(false);
        }
        for app in [HATCH_ORIGIN, BACKGROUND, OWN_DATA] {
            if hatch.common.extended_data.get_record(app).is_some() {
                self.register_application(app)?;
            }
        }
        // It is written from its fields, no longer as it was read.
        hatch.common.raw_record = None;
        let entity = self.cad_mut().get_entity_mut(handle(id));
        *entity.expect("read above") = EntityType::Hatch(hatch);

        Ok(true)
    }

    /// Gives `hatch`, a copy of `id`, the fill and the origin of `look`, or
    /// only the one that `parts` names.
    fn fill_again(
        &self,
        id: EntityId,
        hatch: &mut Hatch,
        look: &HatchLook,
        parts: HatchParts,
    ) -> DocumentResult<()> {
        let own = hatch.pattern_origin();
        let origin = if parts.origin {
            // Of the drawing, as it lies in the plane of the hatch.
            let n = hatch.normal;
            let normal = plan_normal(n.x, n.y, n.z)
                .ok_or_else(|| refused("the hatch is not in the plan of the drawing"))?;
            let (x, y, _) = normal.map_point(look.origin.x(), look.origin.y(), 0.0);
            Point2::new(x, y)?
        } else {
            Point2::new(own.x, own.y)?
        };
        let fill = if parts.fill {
            look.fill.clone()
        } else {
            let now = self.hatch_look(id);
            now.ok_or_else(|| refused("the hatch has no pattern to move"))?
                .fill
        };
        let lined = !matches!(fill, HatchFill::Solid | HatchFill::Gradient { .. });
        let made = self.new_hatch(&HatchLook {
            origin,
            ..HatchLook::new(fill)
        })?;
        hatch.pattern = made.pattern;
        hatch.pattern_type = made.pattern_type;
        hatch.pattern_angle = made.pattern_angle;
        hatch.pattern_scale = made.pattern_scale;
        hatch.is_double = made.is_double;
        hatch.is_solid = made.is_solid;
        hatch.gradient_color = made.gradient_color;
        if lined && own != vector(origin) {
            hatch.record_pattern_origin(vector(origin));
        }
        Ok(())
    }
}

pub(crate) fn refused(why: &str) -> DocumentError {
    DocumentError::UnsupportedOperation(why.to_owned())
}

#[cfg(test)]
#[path = "hatch_changed_tests.rs"]
mod tests;
