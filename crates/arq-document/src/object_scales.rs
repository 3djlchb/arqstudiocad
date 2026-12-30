//! The scales of an annotative object, given and taken away (ADR 0073 D6):
//! OBJECTSCALE, the current scale added or removed, and a text made
//! annotative or no longer so. What an object looks like at its scales is
//! read in `annotation`; what becomes of it when it moves is in
//! `annotation_edit`.
//!
//! A new look starts where the object was seen at that scale: as at the
//! nearest one it had, larger or smaller. A dimension is drawn again for it.

use acadrust::entities::{Dimension, EntityCommon};
use acadrust::objects::{
    HatchScaleContext, MTextColumns, MTextContext, ObjectContextData, ObjectContextKind,
    ObjectType, Scale,
};
use acadrust::types::{Vector2, Vector3};
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use acadrust::{EntityType, Handle};

use crate::annotation::{AnnotationSight, CurrentScale, Look, nearest, size_of};
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::Space;
use crate::scales::same;
use crate::translate::handle;

/// The extended data that marks an annotative object.
const MARK: &str = "AcadAnnotative";
/// Whether it turns with its viewport; nothing without the mark.
const TURNS: &str = "AcadAnnoPO";

/// A scale, and how many of the objects asked about have it.
#[derive(Clone, Debug, PartialEq)]
pub struct HeldScale {
    /// The scale, as small as it really is: one configured for another unit
    /// than the rest may be called otherwise.
    pub scale: CurrentScale,
    /// How many have it.
    pub objects: usize,
}

/// What some objects have of annotation scales, together.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ObjectScales {
    /// Those that are annotative.
    pub annotative: Vec<EntityId>,
    /// How many can be made so, or no longer so: the texts.
    pub switchable: usize,
    /// The scales of the drawing's list, and any other they have, from the
    /// largest to the smallest.
    pub scales: Vec<HeldScale>,
    /// Each different set of scales some of them has, 1:n.
    pub sets: Vec<Vec<f64>>,
    /// The scale current where one works: the model's, or that of the
    /// viewport entered; none on the paper of a sheet.
    pub current: Option<CurrentScale>,
    /// How many have it.
    pub with_current: usize,
    /// The heights the annotative texts have on the paper, each once.
    pub paper_heights: Vec<f64>,
    /// Those they have in the drawing where one works: at the current scale,
    /// or at the nearest of theirs.
    pub heights: Vec<f64>,
}

/// What [`Document::change_object_scales`] did, in objects.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ScalesChanged {
    /// Were given some scale.
    pub added: usize,
    /// Lost some.
    pub removed: usize,
    /// Kept the one they would have lost: it is their last.
    pub last: usize,
    /// Could not be given one: of a kind not made at another scale yet.
    pub unable: usize,
}

/// A look to be made: what it says, and what a dimension draws there.
struct Made {
    kind: ObjectContextKind,
    drawn: Vec<EntityType>,
}

impl Document {
    // --- What they have ---

    /// How annotations are seen where one works; none on the paper of a
    /// sheet, where they need no scale.
    pub(crate) fn working_sight(&self) -> Option<AnnotationSight> {
        match (self.viewport_entered(), self.space_in_front()) {
            (Some(viewport), _) => Some(self.viewport_annotations_seen(viewport)),
            (None, Space::Layout(_)) => None,
            (None, Space::Model) => self.model_sight().annotations,
        }
    }

    /// The annotation scale current where one works: the model's, or that of
    /// the viewport entered; none on the paper of a sheet.
    pub fn working_annotation_scale(&self) -> Option<CurrentScale> {
        let sight = self.working_sight()?;
        let kept = sight.scale.and_then(|h| self.kept_scale(Handle::new(h)));
        Some(self.scale_of_size(sight.size, kept))
    }

    /// What the objects `ids` have of annotation scales. One that is not
    /// there counts for nothing.
    pub fn object_scales(&self, ids: &[EntityId]) -> ObjectScales {
        let list = self.scale_list();
        let mut sizes: Vec<f64> = Vec::new();
        let mut said = ObjectScales::default();
        let real = |name: String, size: f64| CurrentScale {
            name,
            reduction: size * list.measure,
        };
        for scale in &list.scales {
            let size = scale.drawing / scale.paper;
            // Two of a list may be as large: they are one scale.
            if sizes.iter().any(|known| same(*known, size)) {
                continue;
            }
            let at = sizes.partition_point(|known| *known < size);
            sizes.insert(at, size);
            let scale = real(scale.name.clone(), size);
            said.scales.insert(at, HeldScale { scale, objects: 0 });
        }
        let sight = self.working_sight();
        let current = sight.zip(self.working_annotation_scale());
        said.current = current.map(|(sight, scale)| real(scale.name, sight.size));
        for id in ids {
            let Some(e) = self.cad().get_entity(handle(*id)) else {
                continue;
            };
            let looks = self.looks_of(e.common());
            let text = text_height(e);
            if looks.is_empty() {
                said.switchable += usize::from(text.is_some() && sight.is_some());
                continue;
            }
            said.annotative.push(*id);
            said.switchable += usize::from(text.is_some());
            let mut counted: Vec<f64> = Vec::new();
            let mut held: Vec<f64> = Vec::new();
            for look in &looks {
                if counted.iter().any(|size| same(*size, look.size)) {
                    continue;
                }
                counted.push(look.size);
                let at = sizes.iter().position(|size| same(*size, look.size));
                let at = at.unwrap_or_else(|| {
                    let scale = self.scale_of_size(look.size, self.kept_scale(look.scale));
                    let scale = real(scale.name, look.size);
                    let at = sizes.partition_point(|known| *known < look.size);
                    sizes.insert(at, look.size);
                    said.scales.insert(at, HeldScale { scale, objects: 0 });
                    at
                });
                said.scales[at].objects += 1;
                held.push(said.scales[at].scale.reduction);
            }
            held.sort_by(f64::total_cmp);
            if !said.sets.contains(&held) {
                said.sets.push(held);
            }
            let current = sight.map(|sight| sight.size);
            let has = |size: f64| counted.iter().any(|held| same(*held, size));
            said.with_current += usize::from(current.is_some_and(has));
            if let Some(height) = text {
                let own = looks[self.own_look(&looks)].size;
                let shown = self.size_shown(&looks);
                add_once(&mut said.paper_heights, height / own);
                add_once(&mut said.heights, height / own * shown);
            }
        }
        said
    }

    /// The size of the one of `looks` seen where one works: the current one,
    /// or the nearest to it.
    fn size_shown(&self, looks: &[Look<'_>]) -> f64 {
        looks[self.look_shown(looks)].size
    }

    fn look_shown(&self, looks: &[Look<'_>]) -> usize {
        let own = self.own_look(looks);
        match self.working_sight() {
            Some(sight) => nearest(looks, sight.size).unwrap_or(own),
            None => own,
        }
    }

    // --- Giving and taking away ---

    /// Gives the annotative objects `ids` the scales 1:n of `add` they lack,
    /// and takes from them those of `remove`. A scale the list lacks is put
    /// in it. An object keeps its last scale; one not annotative stays as it
    /// is.
    pub fn change_object_scales(
        &mut self,
        ids: &[EntityId],
        add: &[f64],
        remove: &[f64],
    ) -> DocumentResult<ScalesChanged> {
        if let Some(wrong) = add.iter().chain(remove).find(|n| !positive(**n)) {
            let wrong = format!("1:{wrong} is not a scale");
            return Err(DocumentError::UnsupportedOperation(wrong));
        }
        let measure = self.scale_measure();
        let sizes = |said: &[f64]| said.iter().map(|n| n / measure).collect();
        let (add, remove): (Vec<f64>, Vec<f64>) = (sizes(add), sizes(remove));
        let mut changed = ScalesChanged::default();
        for &id in ids {
            let (mut added, mut unable) = (false, false);
            for &size in &add {
                match self.give_scale(id, size)? {
                    Given::Yes => added = true,
                    Given::Unable => unable = true,
                    Given::HadIt => {}
                }
            }
            let (removed, last) = self.take_scales(id, &remove)?;
            changed.added += usize::from(added);
            changed.unable += usize::from(unable);
            changed.removed += usize::from(removed);
            changed.last += usize::from(last);
        }
        Ok(changed)
    }

    /// Whether `e`, annotative, can be given the scale of so many units of
    /// the drawing for one of the paper.
    pub(crate) fn takes_scale(&self, e: &EntityType, size: f64) -> bool {
        self.look_at(e, size).is_some()
    }

    /// Gives the object `id` the scale of so many units of the drawing for
    /// one of the paper.
    pub(crate) fn give_scale(&mut self, id: EntityId, size: f64) -> DocumentResult<Given> {
        let e = self.entity_to_scale(id)?;
        let looks = self.looks_of(e.common());
        if looks.is_empty() || looks.iter().any(|look| same(look.size, size)) {
            return Ok(Given::HadIt);
        }
        let Some(made) = self.look_at(&e, size) else {
            return Ok(Given::Unable);
        };
        let texts: Vec<(Handle, ObjectContextKind)> = match &e {
            EntityType::Insert(insert) => insert
                .attributes
                .iter()
                .filter_map(|text| {
                    let owner = text.common.xdictionary_handle?;
                    let at = insert.insert_point;
                    let kind = self.text_look_at(text, Vector2::new(at.x, at.y), size)?;
                    Some((owner, kind))
                })
                .collect(),
            _ => Vec::new(),
        };
        self.touch_structure();
        let scale = self.scale_to_give(size)?;
        let root = e.common().xdictionary_handle;
        let leaf = root.and_then(|root| self.add_look(root, scale, made.kind));
        if let (Some(leaf), false) = (leaf, made.drawn.is_empty()) {
            let (_, block) = self.own_anonymous_block(handle(id), "", "*D")?;
            for part in made.drawn {
                self.add_copy(part, block)?;
            }
            self.draw_look_by(leaf, Some(block));
        }
        for (root, kind) in texts {
            self.add_look(root, scale, kind);
        }
        self.rewrite(id, e);
        Ok(Given::Yes)
    }

    /// The scale of the list as large as `size`, put there when it lacks it.
    fn scale_to_give(&mut self, size: f64) -> DocumentResult<Handle> {
        let listed = |doc: &Self| {
            let kept = doc.kept_scales();
            let as_large = |s: &&&Scale| same(s.drawing_units / s.paper_units, size);
            kept.iter().find(as_large).map(|scale| scale.handle)
        };
        // Once written, it need not be gone through for each object.
        if self.scales_written()
            && let Some(scale) = listed(self)
        {
            return Ok(scale);
        }
        self.enlist_size(size);
        listed(self).ok_or_else(|| {
            DocumentError::UnsupportedOperation(format!("no scale is as large as {size}"))
        })
    }

    /// What `e` looks like at a scale it lacks, so many units of the drawing
    /// for one of the paper: as at the nearest one it has. None for a kind
    /// not made at another scale yet.
    fn look_at(&self, e: &EntityType, size: f64) -> Option<Made> {
        let looks = self.looks_of(e.common());
        let from = &looks[nearest_read(&looks, size)?];
        let there = self.looking(e, &looks[self.own_look(&looks)], from);
        let larger = size / from.size;
        let mut kind = from.data?.kind.clone();
        let mut drawn = Vec::new();
        match (&mut kind, &there) {
            (ObjectContextKind::Text { .. }, _) => {}
            (ObjectContextKind::MText(place), _) => widen(place, larger),
            (ObjectContextKind::BlkRef { scale_factor, .. }, _) => {
                *scale_factor = *scale_factor * larger;
            }
            (ObjectContextKind::HatchScale(place), _) => coarsen(place, larger),
            (ObjectContextKind::HatchView(view), _) => coarsen(&mut view.hatch, larger),
            (ObjectContextKind::Dim(place), EntityType::Dimension(dimension)) => {
                let parts = self.dimension_at(e, dimension, size)?;
                let text = parts.iter().find_map(|part| match part {
                    EntityType::MText(text) => Some(text.insertion_point),
                    _ => None,
                });
                if let Some(at) = text {
                    place.def_pt = Vector2::new(at.x, at.y);
                }
                drawn = parts;
            }
            _ => return None,
        }
        Some(Made { kind, drawn })
    }

    /// What the dimension `e` draws, as `there`, at a scale; none for one
    /// the program does not draw.
    fn dimension_at(
        &self,
        e: &EntityType,
        there: &Dimension,
        size: f64,
    ) -> Option<Vec<EntityType>> {
        if crate::dimension_block::is_constraint(self.cad(), e) {
            return None;
        }
        let layer = &there.base().common.layer;
        crate::dimension_block::generate_at(self.cad(), there, layer, size)
    }

    /// What the text `text` of a block at `at` looks like at a scale it
    /// lacks: with its block. None for one without scales of its own, which
    /// goes with it as it is, or that has it already.
    fn text_look_at(
        &self,
        text: &acadrust::entities::AttributeEntity,
        at: Vector2,
        size: f64,
    ) -> Option<ObjectContextKind> {
        let looks = self.looks_of(&text.common);
        if looks.iter().any(|look| same(look.size, size)) {
            return None;
        }
        let from = &looks[nearest_read(&looks, size)?];
        let larger = size / from.size;
        let away = |p: &mut Vector2| {
            // A text placed by its start has no second point.
            if (p.x, p.y) != (0.0, 0.0) {
                (p.x, p.y) = (at.x + (p.x - at.x) * larger, at.y + (p.y - at.y) * larger);
            }
        };
        let mut kind = from.data?.kind.clone();
        match &mut kind {
            ObjectContextKind::Text {
                insertion,
                alignment,
                ..
            } => [insertion, alignment].into_iter().for_each(away),
            ObjectContextKind::MTextAttribute(place) => {
                away(&mut place.insertion);
                away(&mut place.alignment);
                if let Some(paragraphs) = &mut place.context {
                    let there = &mut paragraphs.mtext;
                    let mut flat = Vector2::new(there.insertion.x, there.insertion.y);
                    away(&mut flat);
                    (there.insertion.x, there.insertion.y) = (flat.x, flat.y);
                    widen(there, larger);
                }
            }
            _ => return None,
        }
        Some(kind)
    }

    /// Adds to the looks of the extension dictionary `root` one that says
    /// `kind` at `scale`.
    fn add_look(&mut self, root: Handle, scale: Handle, kind: ObjectContextKind) -> Option<Handle> {
        let list = self.looks_in(root)?;
        let like = self.leaves_in(root).into_iter().find_map(|leaf| {
            match self.cad().objects.get(&leaf)? {
                ObjectType::ObjectContextData(data) => Some((**data).clone()),
                _ => None,
            }
        });
        let cad = self.cad_mut();
        let leaf = cad.allocate_handle();
        let mut data = ObjectContextData {
            handle: leaf,
            owner_handle: list,
            reactors: vec![list],
            xdictionary_handle: None,
            is_default: false,
            scale,
            kind,
            ..like?
        };
        if let ObjectContextKind::MTextAttribute(place) = &mut data.kind
            && let Some(paragraphs) = &mut place.context
        {
            (paragraphs.scale, paragraphs.is_default) = (scale, false);
        }
        let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&list) else {
            return None;
        };
        let name = (1..)
            .map(|n| format!("*A{n}"))
            .find(|name| entries.get(name).is_none())?;
        entries.entries.push((name, leaf));
        cad.objects
            .insert(leaf, ObjectType::ObjectContextData(Box::new(data)));
        Some(leaf)
    }

    /// Takes from the object `id` its scales 1:n of `remove`: whether it
    /// lost some, and whether it kept one because it is its last.
    fn take_scales(&mut self, id: EntityId, remove: &[f64]) -> DocumentResult<(bool, bool)> {
        let e = self.entity_to_scale(id)?;
        let looks = self.looks_of(e.common());
        if looks.is_empty() || remove.is_empty() {
            return Ok((false, false));
        }
        let unwanted = |size: f64| remove.iter().any(|n| same(*n, size));
        let own = self.own_look(&looks);
        // Which is its own data then: the one it is, or the nearest left that
        // can be read. Without any, it keeps the one it is.
        let left: Vec<usize> = (0..looks.len())
            .filter(|&at| !unwanted(looks[at].size) && looks[at].data.is_some())
            .collect();
        let far = |at: &usize| (looks[*at].size / looks[own].size).ln().abs();
        let next = if unwanted(looks[own].size) {
            let near = left.into_iter().min_by(|a, b| far(a).total_cmp(&far(b)));
            near.unwrap_or(own)
        } else {
            own
        };
        let kept = looks[next].size;
        let last = unwanted(kept);
        let gone = |look: &Look<'_>| unwanted(look.size) && !same(look.size, kept);
        if !looks.iter().any(gone) {
            return Ok((false, last));
        }
        let mut now = if next == own {
            e.clone()
        } else {
            self.looking(&e, &looks[own], &looks[next])
        };
        let mut holders = vec![e.common().clone()];
        if let EntityType::Insert(insert) = &mut now {
            if let Some(texts) = self.attributes_seen(insert, &e, &looks[next]) {
                insert.attributes = texts;
            }
            holders.extend(insert.attributes.iter().map(|text| text.common.clone()));
        }
        let gone: Vec<Vec<Handle>> = holders
            .iter()
            .map(|common| self.leaves_gone(common, &gone))
            .collect();
        self.touch_structure();
        for (common, gone) in holders.iter().zip(gone) {
            self.drop_looks(handle(id), common, &gone, kept)?;
        }
        self.rewrite(id, now);
        Ok((true, last))
    }

    /// The leaves of `common`'s object that `gone` says.
    fn leaves_gone(&self, common: &EntityCommon, gone: &impl Fn(&Look<'_>) -> bool) -> Vec<Handle> {
        let looks = self.looks_of(common);
        let leaves = common
            .xdictionary_handle
            .map_or_else(Vec::new, |root| self.leaves_in(root));
        let at = |leaf: &Handle| {
            let scale = match self.cad().objects.get(leaf)? {
                ObjectType::ObjectContextData(data) => data.scale,
                _ => *self.cad().context_scales.get(leaf)?,
            };
            looks.iter().find(|look| look.scale == scale)
        };
        let is_gone = |leaf: &Handle| at(leaf).is_some_and(gone);
        leaves.into_iter().filter(is_gone).collect()
    }

    /// Takes the leaves `gone` from the looks of `common`'s object, of `id`
    /// or a text of it, whose own data is now that at the size `kept`.
    fn drop_looks(
        &mut self,
        id: Handle,
        common: &EntityCommon,
        gone: &[Handle],
        kept: f64,
    ) -> DocumentResult<()> {
        let Some(root) = common.xdictionary_handle else {
            return Ok(());
        };
        let list = self.looks_in(root);
        for leaf in gone {
            let block = match self.cad().objects.get(leaf) {
                Some(ObjectType::ObjectContextData(data)) => match &data.kind {
                    ObjectContextKind::Dim(place) => Some(place.block),
                    _ => None,
                },
                _ => None,
            };
            self.cad_mut().objects.remove(leaf);
            if let Some(block) = block {
                self.drop_dimension_block(id, block)?;
            }
        }
        if let Some(ObjectType::Dictionary(list)) =
            list.and_then(|list| self.cad_mut().objects.get_mut(&list))
        {
            list.entries.retain(|(_, leaf)| !gone.contains(leaf));
        }
        let left = self.leaves_in(root);
        let mut own = None;
        for leaf in &left {
            if let Some(ObjectType::ObjectContextData(data)) = self.cad().objects.get(leaf) {
                let at = size_of(self.cad(), data.scale).is_some_and(|size| same(size, kept));
                // The one it was already, when two are as large.
                if at && (own.is_none() || data.is_default) {
                    own = Some(*leaf);
                }
            }
        }
        if own.is_none() {
            return Ok(());
        }
        for leaf in left {
            if let Some(ObjectType::ObjectContextData(data)) = self.cad_mut().objects.get_mut(&leaf)
            {
                data.is_default = Some(leaf) == own;
            }
        }
        Ok(())
    }

    /// Removes the block a look of the dimension `id` was drawn by, unless
    /// something else is drawn by it.
    fn drop_dimension_block(&mut self, id: Handle, block: Handle) -> DocumentResult<()> {
        let Some(name) = self.block_named_by(block) else {
            return Ok(());
        };
        let another = self.cad().objects.values().any(|o| {
            matches!(o, ObjectType::ObjectContextData(data)
                if matches!(&data.kind, ObjectContextKind::Dim(place) if place.block == block))
        });
        if another || self.drawn_by_another(id, &name) {
            return Ok(());
        }
        self.remove_block(&name)?;
        Ok(())
    }

    // --- Annotative or not ---

    /// Makes the text `id` annotative, for the scale current where one works,
    /// or no longer so: then it stays as it is seen there, one size
    /// everywhere. Whether it changed. Refused for what is no text, and for
    /// a text of the paper of a sheet.
    pub fn set_annotative(&mut self, id: EntityId, annotative: bool) -> DocumentResult<bool> {
        let e = self.entity_to_scale(id)?;
        if self.looks_of(e.common()).is_empty() != annotative {
            return Ok(false);
        }
        if text_height(&e).is_none() {
            let kind = self.entity(id).map_or("object", |e| e.kind());
            return Err(DocumentError::NotEditable { id, kind });
        }
        if annotative {
            self.make_annotative(id, e)?;
        } else {
            self.make_plain(id, e);
        }
        Ok(true)
    }

    fn make_annotative(&mut self, id: EntityId, mut e: EntityType) -> DocumentResult<()> {
        let Some(current) = self.working_sight() else {
            return Err(DocumentError::UnsupportedOperation(
                "nothing needs a scale on the paper of a sheet".to_owned(),
            ));
        };
        let Some(kind) = place_of(&e) else {
            return Ok(());
        };
        self.touch_structure();
        let scale = self.scale_to_give(current.size)?;
        let data = ObjectContextData {
            handle: Handle::NULL,
            owner_handle: Handle::NULL,
            reactors: Vec::new(),
            xdictionary_handle: None,
            class_version: 4,
            has_file_to_extension_dictionary: true,
            uses_legacy_mleader_context_base: false,
            is_default: true,
            scale,
            kind,
        };
        self.cad_mut()
            .register_object_context_class(data.class_name());
        let common = e.common_mut();
        let root = self.hang_looks(common.handle, common.xdictionary_handle, vec![data]);
        common.xdictionary_handle = Some(root);
        if !self.cad().app_ids.contains(MARK) {
            let mut mark = acadrust::tables::AppId::new(MARK);
            mark.handle = self.cad_mut().allocate_handle();
            // It is not there: it cannot be refused.
            let _ = self.cad_mut().app_ids.add(mark);
        }
        let mut mark = ExtendedDataRecord::new(MARK);
        for value in [
            XDataValue::String("AnnotativeData".to_owned()),
            XDataValue::ControlString("{".to_owned()),
            XDataValue::Integer16(1),
            XDataValue::Integer16(1),
            XDataValue::ControlString("}".to_owned()),
        ] {
            mark.add_value(value);
        }
        common.extended_data.upsert_record(mark);
        self.rewrite(id, e);
        Ok(())
    }

    fn make_plain(&mut self, id: EntityId, e: EntityType) {
        let looks = self.looks_of(e.common());
        let (own, shown) = (self.own_look(&looks), self.look_shown(&looks));
        let mut now = if own == shown {
            e.clone()
        } else {
            self.looking(&e, &looks[own], &looks[shown])
        };
        self.touch_structure();
        let common = now.common_mut();
        if let Some(root) = common.xdictionary_handle {
            common.xdictionary_handle = self.unhang_looks(root);
        }
        for app in [MARK, TURNS] {
            common.extended_data.remove_record(app);
        }
        if let EntityType::MText(text) = &mut now {
            text.is_annotative = false;
        }
        self.rewrite(id, now);
    }

    /// Takes all looks from the extension dictionary `root`, which is what
    /// is left of it; none when that is nothing.
    fn unhang_looks(&mut self, root: Handle) -> Option<Handle> {
        let mut gone = self.leaves_in(root);
        gone.extend(self.looks_in(root));
        let cad = self.cad_mut();
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&root) {
            gone.extend(entries.get(crate::annotation_edit::MANAGER));
            let kept = |name: &str| !name.eq_ignore_ascii_case(crate::annotation_edit::MANAGER);
            entries.entries.retain(|(name, _)| kept(name));
            if entries.entries.is_empty() {
                gone.push(root);
            }
        }
        for object in &gone {
            cad.objects.remove(object);
        }
        (!gone.contains(&root)).then_some(root)
    }

    /// Has the annotative text `id` be `height` high: on the paper, or in
    /// the drawing where one works, at the scale it is seen there. At each
    /// scale it is as high as it says.
    pub fn set_annotative_height(
        &mut self,
        id: EntityId,
        height: f64,
        on_paper: bool,
    ) -> DocumentResult<()> {
        let e = self.entity_to_scale(id)?;
        let looks = self.looks_of(e.common());
        if looks.is_empty() {
            let kind = self.entity(id).map_or("object", |e| e.kind());
            return Err(DocumentError::NotEditable { id, kind });
        }
        let own = looks[self.own_look(&looks)].size;
        let paper = if on_paper {
            height
        } else {
            height / self.size_shown(&looks)
        };
        self.set_text(id, None, Some(paper * own), None)
    }

    // --- What they share ---

    pub(crate) fn entity_to_scale(&self, id: EntityId) -> DocumentResult<EntityType> {
        let e = self.cad().get_entity(handle(id));
        e.cloned().ok_or(DocumentError::EntityNotFound(id))
    }

    /// Puts `e` in place of the object `id`: also when only its looks
    /// changed, so that whoever shows it knows.
    pub(crate) fn rewrite(&mut self, id: EntityId, e: EntityType) {
        if let Some(kept) = self.cad_mut().get_entity_mut(handle(id)) {
            *kept = e;
        }
        self.sync_entity(id);
    }
}

/// What became of a scale to be given.
pub(crate) enum Given {
    Yes,
    HadIt,
    Unable,
}

fn positive(n: f64) -> bool {
    n.is_finite() && n > 0.0
}

/// How high a text that can be annotative by itself is.
fn text_height(e: &EntityType) -> Option<f64> {
    match e {
        EntityType::Text(text) => Some(text.height),
        EntityType::MText(text) => Some(text.height),
        _ => None,
    }
}

fn add_once(heights: &mut Vec<f64>, height: f64) {
    if !heights.iter().any(|h| same(*h, height)) {
        heights.push(height);
    }
}

/// Which of the `looks` that can be read is nearest to `size`.
fn nearest_read(looks: &[Look<'_>], size: f64) -> Option<usize> {
    let far = |at: &usize| (looks[*at].size / size).ln().abs();
    (0..looks.len())
        .filter(|&at| looks[at].data.is_some())
        .min_by(|a, b| far(a).total_cmp(&far(b)))
}

/// Makes the box of a text `larger` times as large: its lines break where
/// they did.
fn widen(place: &mut MTextContext, larger: f64) {
    for length in [
        &mut place.rect_width,
        &mut place.rect_height,
        &mut place.extents_width,
        &mut place.extents_height,
    ] {
        *length *= larger;
    }
    if let Some(columns) = &mut place.columns {
        columns.width *= larger;
        columns.gutter *= larger;
        columns.heights.iter_mut().for_each(|h| *h *= larger);
    }
}

/// Makes the pattern of a hatch `larger` times as large.
fn coarsen(place: &mut HatchScaleContext, larger: f64) {
    place.pattern_scale *= larger;
    for line in &mut place.pattern_lines {
        for p in [&mut line.base_point, &mut line.offset] {
            (p.x, p.y) = (p.x * larger, p.y * larger);
        }
        line.dash_lengths
            .iter_mut()
            .for_each(|dash| *dash *= larger);
    }
}

/// Where a text is, as a look says it.
fn place_of(e: &EntityType) -> Option<ObjectContextKind> {
    let flat = |p: Vector3| Vector2::new(p.x, p.y);
    Some(match e {
        EntityType::Text(text) => ObjectContextKind::Text {
            horizontal_mode: text.horizontal_alignment as i16,
            rotation: text.rotation,
            insertion: flat(text.insertion_point),
            alignment: text.alignment_point.map_or(Vector2::new(0.0, 0.0), flat),
        },
        EntityType::MText(text) => {
            let columns = &text.column_data;
            ObjectContextKind::MText(MTextContext {
                attachment: text.attachment_point as i32,
                x_axis_dir: text
                    .dwg_x_direction
                    .unwrap_or_else(|| Vector3::new(text.rotation.cos(), text.rotation.sin(), 0.0)),
                insertion: text.insertion_point,
                rect_width: text.rectangle_width,
                rect_height: text.rectangle_height.unwrap_or(0.0),
                extents_width: text.extents_width,
                extents_height: text.extents_height,
                column_type: columns.column_type.into(),
                columns: (columns.column_type != 0).then(|| MTextColumns {
                    num_heights: columns.column_count,
                    width: columns.width,
                    gutter: columns.gutter,
                    auto_height: columns.auto_height,
                    flow_reversed: columns.flow_reversed,
                    heights: columns.heights.clone(),
                }),
            })
        }
        _ => return None,
    })
}

#[cfg(test)]
#[path = "object_scales_tests.rs"]
pub(crate) mod tests;
