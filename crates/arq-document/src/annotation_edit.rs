//! What becomes of an annotative object's looks when it is moved or copied
//! (ADR 0073 D6): all of them go with it, wherever each scale has it. Reading
//! them is `annotation`'s.

use acadrust::entities::{Dimension, EntityCommon};
use acadrust::objects::{Dictionary, DimSubtype, ObjectContextData, ObjectContextKind, ObjectType};
use acadrust::types::{Vector2, Vector3};
use acadrust::{EntityType, Handle};
use arq_geometry::{Point2, Transform2};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::translate::{handle, transform_whole};

/// What an extension dictionary calls what keeps an object's looks.
pub(crate) const MANAGER: &str = "AcDbContextDataManager";

/// An object as it is at each of its scales, and which look says so.
pub(crate) struct Looks(Vec<(Handle, EntityType)>);

impl Document {
    /// The looks of `id`, and of a block's texts, before it is moved.
    pub(crate) fn looks_to_move(&self, id: EntityId) -> Looks {
        let Some(e) = self.cad().get_entity(handle(id)) else {
            return Looks(Vec::new());
        };
        let mut looks = self.entity_at_each_scale(e);
        if let EntityType::Insert(insert) = e {
            for attribute in &insert.attributes {
                let attribute = EntityType::AttributeEntity(attribute.clone());
                looks.extend(self.entity_at_each_scale(&attribute));
            }
        }
        Looks(looks)
    }

    /// Those of [`Document::looks_to_move`] at the scale of that size.
    pub(crate) fn looks_to_move_at(&self, id: EntityId, size: f64) -> Looks {
        let Looks(mut looks) = self.looks_to_move(id);
        looks.retain(|(leaf, _)| self.is_leaf_at(*leaf, size));
        Looks(looks)
    }

    /// Moves `looks`, those of `id`, which was moved by `t`.
    pub(crate) fn move_looks(
        &mut self,
        id: EntityId,
        looks: Looks,
        t: Transform2,
    ) -> DocumentResult<()> {
        if looks.0.is_empty() {
            return Ok(());
        }
        self.touch_structure();
        let drawn = self.dimension_block(id);
        for (leaf, mut there) in looks.0 {
            let was = match &there {
                EntityType::Dimension(d) => Some(d.base().block_name.clone()),
                _ => None,
            };
            transform_whole(&mut there, t);
            let Some(ObjectType::ObjectContextData(data)) = self.cad_mut().objects.get_mut(&leaf)
            else {
                continue;
            };
            keep_place(&mut data.kind, &there, t);
            let (own, scale) = (data.is_default, was);
            // A dimension is drawn at each scale by a block, moved too.
            if let Some(name) = scale {
                if own {
                    self.draw_look_by(leaf, drawn);
                } else {
                    self.carry_block(&name, t)?;
                }
            }
        }
        Ok(())
    }

    /// Gives `copy`, a copy of `id`, looks of its own like that one's.
    pub(crate) fn copy_looks(&mut self, id: EntityId, copy: EntityId) -> DocumentResult<()> {
        let (Some(from), Some(to)) = (
            self.cad().get_entity(handle(id)),
            self.cad().get_entity(handle(copy)),
        ) else {
            return Ok(());
        };
        let mut pairs = vec![(self.leaves_of(from.common()), to.common().handle)];
        if let (EntityType::Insert(from), EntityType::Insert(to)) = (from, to) {
            for (a, b) in from.attributes.iter().zip(&to.attributes) {
                pairs.push((self.leaves_of(&a.common), b.common.handle));
            }
        }
        if pairs.iter().all(|(leaves, _)| leaves.is_empty()) {
            return Ok(());
        }
        self.touch_structure();
        let drawn = self.dimension_block(copy);
        for (leaves, owner) in pairs {
            if leaves.is_empty() {
                continue;
            }
            let root = self.give_looks(owner, &leaves);
            let copied = self.leaves_in(root);
            for leaf in copied {
                let (name, own) = match self.cad().objects.get(&leaf) {
                    Some(ObjectType::ObjectContextData(data)) => match &data.kind {
                        ObjectContextKind::Dim(place) => {
                            (self.block_named_by(place.block), data.is_default)
                        }
                        _ => continue,
                    },
                    _ => continue,
                };
                let block = match name {
                    _ if own => drawn,
                    Some(name) => Some(self.copy_anonymous(owner, &name)?),
                    None => None,
                };
                self.draw_look_by(leaf, block);
            }
            self.put_dictionary(copy, owner, root);
        }
        Ok(())
    }

    /// The object as it is at each scale the engine reads, by its look.
    fn entity_at_each_scale(&self, e: &EntityType) -> Vec<(Handle, EntityType)> {
        let leaves = self.leaves_of(e.common());
        let at = |leaf: &Handle| Some((*leaf, self.entity_at_look(e, *leaf)?));
        leaves.iter().filter_map(at).collect()
    }

    pub(crate) fn leaves_of(&self, common: &EntityCommon) -> Vec<Handle> {
        common
            .xdictionary_handle
            .map_or_else(Vec::new, |root| self.leaves_in(root))
    }

    /// A new extension dictionary for `owner`, with a copy of `leaves` in
    /// it; those the engine does not read are not copied.
    fn give_looks(&mut self, owner: Handle, leaves: &[Handle]) -> Handle {
        let read = |leaf: &Handle| match self.cad().objects.get(leaf) {
            Some(ObjectType::ObjectContextData(data)) => Some((**data).clone()),
            _ => None,
        };
        let looks = leaves.iter().filter_map(read).collect();
        self.hang_looks(owner, None, looks)
    }

    /// Hangs `looks` from `owner`'s extension dictionary `root`, which had
    /// none, or from a new one.
    pub(crate) fn hang_looks(
        &mut self,
        owner: Handle,
        root: Option<Handle>,
        looks: Vec<ObjectContextData>,
    ) -> Handle {
        let cad = self.cad_mut();
        let [manager, list] = [(); 2].map(|()| cad.allocate_handle());
        let mut entries = Vec::new();
        for mut data in looks {
            data.handle = cad.allocate_handle();
            data.owner_handle = list;
            data.reactors = vec![list];
            data.xdictionary_handle = None;
            entries.push((format!("*A{}", entries.len() + 1), data.handle));
            cad.objects
                .insert(data.handle, ObjectType::ObjectContextData(Box::new(data)));
        }
        let new = |handle: Handle, owner: Handle, entries: Vec<(String, Handle)>| {
            let mut made = Dictionary::new();
            (made.handle, made.owner, made.entries) = (handle, owner, entries);
            ObjectType::Dictionary(made)
        };
        let named = (MANAGER.to_owned(), manager);
        let there = root.filter(|root| {
            let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(root) else {
                return false;
            };
            d.entries.retain(|(name, _)| name != MANAGER);
            d.entries.push(named.clone());
            true
        });
        let root = there.unwrap_or_else(|| {
            let root = cad.allocate_handle();
            cad.objects.insert(root, new(root, owner, vec![named]));
            root
        });
        for (handle, owner, entries) in [
            (
                manager,
                root,
                vec![("ACDB_ANNOTATIONSCALES".to_owned(), list)],
            ),
            (list, manager, entries),
        ] {
            cad.objects.insert(handle, new(handle, owner, entries));
        }
        root
    }

    /// Gives the object `id`, or the text `owner` of a block, the extension
    /// dictionary `root`.
    fn put_dictionary(&mut self, id: EntityId, owner: Handle, root: Handle) {
        let Some(e) = self.cad_mut().get_entity_mut(handle(id)) else {
            return;
        };
        if e.common().handle == owner {
            e.common_mut().xdictionary_handle = Some(root);
        } else if let EntityType::Insert(insert) = e {
            let attributes = &mut insert.attributes;
            if let Some(a) = attributes.iter_mut().find(|a| a.common.handle == owner) {
                a.common.xdictionary_handle = Some(root);
            }
        }
    }

    // --- The blocks a dimension is drawn by ---

    /// The block the dimension `id` is drawn by.
    fn dimension_block(&self, id: EntityId) -> Option<Handle> {
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::Dimension(d)) => {
                let blocks = &self.cad().block_records;
                blocks.get(&d.base().block_name).map(|b| b.handle)
            }
            _ => None,
        }
    }

    pub(crate) fn block_named_by(&self, block: Handle) -> Option<String> {
        let blocks = &self.cad().block_records;
        let found = blocks.iter().find(|b| b.handle == block);
        found.map(|b| b.name.clone())
    }

    pub(crate) fn draw_look_by(&mut self, leaf: Handle, block: Option<Handle>) {
        if let (Some(block), Some(ObjectType::ObjectContextData(data))) =
            (block, self.cad_mut().objects.get_mut(&leaf))
            && let ObjectContextKind::Dim(place) = &mut data.kind
        {
            place.block = block;
        }
    }

    /// Moves what the block `name` draws.
    fn carry_block(&mut self, name: &str, t: Transform2) -> DocumentResult<()> {
        let parts: Vec<EntityType> = self.cad().entities_in_block(name).cloned().collect();
        let owner = self.clear_block(name)?;
        for mut part in parts {
            transform_whole(&mut part, t);
            self.add_copy(part, owner)?;
        }
        Ok(())
    }

    /// Another block that draws what `name` does.
    fn copy_anonymous(&mut self, of: Handle, name: &str) -> DocumentResult<Handle> {
        let parts: Vec<EntityType> = self.cad().entities_in_block(name).cloned().collect();
        let (_, owner) = self.own_anonymous_block(of, "", "*D")?;
        for part in parts {
            self.add_copy(part, owner)?;
        }
        Ok(owner)
    }
}

/// Has `kind` say where `there` is, moved there by `t`.
fn keep_place(kind: &mut ObjectContextKind, there: &EntityType, t: Transform2) {
    let flat = |p: Vector3| Vector2::new(p.x, p.y);
    match (kind, there) {
        (
            ObjectContextKind::Text {
                rotation,
                insertion,
                alignment,
                ..
            },
            EntityType::Text(text),
        ) => {
            (*rotation, *insertion) = (text.rotation, flat(text.insertion_point));
            if let Some(second) = text.alignment_point {
                *alignment = flat(second);
            }
        }
        (
            ObjectContextKind::Text {
                rotation,
                insertion,
                alignment,
                ..
            },
            EntityType::AttributeEntity(text),
        ) => {
            (*rotation, *insertion) = (text.rotation, flat(text.insertion_point));
            *alignment = flat(text.alignment_point);
        }
        (ObjectContextKind::MTextAttribute(place), EntityType::AttributeEntity(text)) => {
            (place.rotation, place.insertion) = (text.rotation, flat(text.insertion_point));
            place.alignment = flat(text.alignment_point);
            if let (Some(place), Some(text)) = (&mut place.context, &text.embedded_mtext) {
                keep_mtext(&mut place.mtext, text, t);
            }
        }
        (ObjectContextKind::MText(place), EntityType::MText(text)) => keep_mtext(place, text, t),
        (
            ObjectContextKind::BlkRef {
                rotation,
                insertion,
                scale_factor,
            },
            EntityType::Insert(insert),
        ) => {
            (*rotation, *insertion) = (insert.rotation, insert.insert_point);
            *scale_factor = Vector3::new(insert.x_scale(), insert.y_scale(), insert.z_scale());
        }
        (ObjectContextKind::HatchScale(place), EntityType::Hatch(hatch)) => {
            place.pattern_lines.clone_from(&hatch.pattern.lines);
            place.pattern_scale = hatch.pattern_scale;
            let same = place.loops.len() == hatch.paths.len();
            for (there, path) in place.loops.iter_mut().zip(&hatch.paths).filter(|_| same) {
                if let Some(boundary) = &mut there.boundary {
                    boundary.clone_from(path);
                }
            }
        }
        (ObjectContextKind::Dim(place), EntityType::Dimension(dimension)) => {
            place.def_pt = flat(dimension.base().text_middle_point);
            let carry = |p: &mut Vector3| {
                if let Ok(q) = Point2::new(p.x, p.y) {
                    let q = t.apply_point(q);
                    (p.x, p.y) = (q.x(), q.y());
                }
            };
            match &mut place.subtype {
                DimSubtype::Aligned { dimline_pt } => match &**dimension {
                    Dimension::Aligned(d) => *dimline_pt = d.definition_point,
                    Dimension::Linear(d) => *dimline_pt = d.definition_point,
                    _ => carry(dimline_pt),
                },
                DimSubtype::Angular { arc_pt } => carry(arc_pt),
                DimSubtype::Diametric {
                    first_arc_pt,
                    def_pt,
                } => [first_arc_pt, def_pt].into_iter().for_each(carry),
                DimSubtype::Radial { first_arc_pt } => carry(first_arc_pt),
                DimSubtype::RadialLarge {
                    ovr_center,
                    jog_point,
                } => [ovr_center, jog_point].into_iter().for_each(carry),
                DimSubtype::Ordinate {
                    feature_location_pt,
                    leader_endpt,
                } => [feature_location_pt, leader_endpt]
                    .into_iter()
                    .for_each(carry),
            }
        }
        _ => {}
    }
}

fn keep_mtext(
    place: &mut acadrust::objects::MTextContext,
    text: &acadrust::entities::MText,
    t: Transform2,
) {
    let larger = t.scale_factor();
    place.insertion = text.insertion_point;
    place.x_axis_dir = Vector3::new(text.rotation.cos(), text.rotation.sin(), 0.0);
    place.attachment = text.attachment_point as i32;
    place.rect_width = text.rectangle_width;
    for length in [
        &mut place.rect_height,
        &mut place.extents_width,
        &mut place.extents_height,
    ] {
        *length *= larger;
    }
}

#[cfg(test)]
#[path = "annotation_edit_tests.rs"]
mod tests;
