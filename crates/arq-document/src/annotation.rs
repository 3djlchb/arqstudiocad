//! Annotation scales (ADR 0073 D1, D5, D8): what an annotative object looks
//! like at each of its scales, at which one each place shows them, and the
//! scale current in the model. All that asks about it asks here: the painter,
//! the scenes, the viewports and what is saved.
//!
//! In the file an annotative object is drawn as one of its scales says, its
//! own data, and its extension dictionary has a look for each scale
//! (`AcDbContextDataManager`, `ACDB_ANNOTATIONSCALES`): where it is there. How
//! large it is comes from the scale. The one of its own data is marked as the
//! default one.
//!
//! The current scale of the model (CANNOSCALE), whether the others are seen
//! too (ANNOALLVISIBLE) and whether the linetypes follow it (MSLTSCALE) are
//! the drawing's and saved with it, but no edit: undo leaves them as they are.

use acadrust::Handle;
use acadrust::entities::{
    AttachmentPoint, Dimension, EntityCommon, HorizontalAlignment, Insert, MText,
    TextHorizontalAlignment,
};
use acadrust::objects::{MTextContext, ObjectContextData, ObjectContextKind, ObjectType, Scale};
use acadrust::types::{Matrix3, Matrix4, Transform, Vector2, Vector3};
use acadrust::{CadDocument, EntityType};
use arq_geometry::Bounds2;

use crate::document::Document;
use crate::drawing::insert_copies;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::Space;
use crate::scales::same;
use crate::seen::Sight;
use crate::translate::handle;

/// The variables a drawing keeps it in.
const CURRENT: &str = "CANNOSCALE";
const ALL_VISIBLE: &str = "ANNOALLVISIBLE";
const LINETYPES: &str = "MSLTSCALE";
/// The scale every drawing has.
const LIFE_SIZE: &str = "1:1";

/// At which scale annotations are seen in a place, and what becomes of those
/// that lack it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AnnotationSight {
    /// The scale of the drawing's list; none when the list lacks it.
    pub scale: Option<u64>,
    /// Units of the drawing for one of the paper at it: how large what is
    /// annotative is.
    pub size: f64,
    /// Whether those that lack it are seen, dimmed and at the scale of
    /// theirs nearest to it; else they are not there.
    pub others: bool,
}

/// The current annotation scale of the model.
#[derive(Clone, Debug, PartialEq)]
pub struct CurrentScale {
    /// Its name in the list; what it is, `≈1:98`, when the list lacks it.
    pub name: String,
    /// What it really is: 100 for 1:100.
    pub reduction: f64,
}

/// The annotation scale of a viewport.
#[derive(Clone, Debug, PartialEq)]
pub struct ViewportAnnotations {
    /// The same as [`CurrentScale`].
    pub scale: CurrentScale,
    /// Whether it is the one the model is seen at through it.
    pub matches: bool,
}

/// How an object is seen at a scale.
pub(crate) enum Seen {
    /// Not at all.
    Hidden,
    /// By its own data, or as here; and whether dimmed.
    There(Option<Box<EntityType>>, bool),
}

/// One of the scales of an object.
pub(crate) struct Look<'a> {
    pub(crate) scale: Handle,
    /// Units of the drawing for one of the paper.
    pub(crate) size: f64,
    /// Where it is there; none when the engine does not read it.
    pub(crate) data: Option<&'a ObjectContextData>,
}

/// What of all this undo leaves as it is.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Kept {
    name: String,
    value: f64,
    all_visible: Option<String>,
    linetypes: Option<String>,
}

impl Document {
    // --- What is seen ---

    /// What the Model tab shows: model space, its annotations at the
    /// current scale.
    pub fn model_sight(&self) -> Sight {
        let current = self.current_size();
        Sight {
            annotations: Some(AnnotationSight {
                scale: self.current_listed().map(|s| s.handle.value()),
                size: current,
                others: self.all_annotations_visible(),
            }),
            linetypes: if self.linetypes_follow_scale() {
                current
            } else {
                1.0
            },
            ..Sight::default()
        }
    }

    /// What the viewport `id` of a layout shows: model space, the layers as
    /// they look through it and only the annotations with its scale.
    pub fn viewport_sight(&self, id: EntityId) -> Sight {
        Sight {
            layers: self.layer_looks(id),
            // Without any, viewports at other scales see the same.
            annotations: self
                .has_annotations()
                .then(|| self.viewport_annotations_seen(id)),
            ..Sight::default()
        }
    }

    /// What is seen in the current space, where one picks and snaps.
    pub(crate) fn current_sight(&self) -> Sight {
        match (self.viewport_entered(), self.space_in_front()) {
            (Some(viewport), _) => Sight {
                layers: self.layer_looks(viewport),
                annotations: Some(self.viewport_annotations_seen(viewport)),
                ..Sight::default()
            },
            (None, Space::Layout(id)) => self.sheet_sight(id).unwrap_or_default(),
            (None, Space::Model) => self.model_sight(),
        }
    }

    /// Whether some object has a look for a scale.
    pub fn has_annotations(&self) -> bool {
        let cad = self.cad();
        let look = |o: &ObjectType| matches!(o, ObjectType::ObjectContextData(_));
        !cad.context_scales.is_empty() || cad.objects.values().any(look)
    }

    /// Whether the object `id` is dimmed where annotations are seen as
    /// `sight` says.
    pub fn is_annotation_dimmed(&self, id: EntityId, sight: &AnnotationSight) -> bool {
        sight.others
            && self.cad().get_entity(handle(id)).is_some_and(|e| {
                let looks = self.looks_of(e.common());
                !looks.is_empty() && look_for(&looks, sight).is_none()
            })
    }

    /// How `e` is seen where annotations are as `sight` says; `None` when
    /// it is not annotative.
    pub(crate) fn annotation_seen(&self, e: &EntityType, sight: &AnnotationSight) -> Option<Seen> {
        let looks = self.looks_of(e.common());
        if looks.is_empty() {
            return None;
        }
        let (at, dimmed) = match look_for(&looks, sight) {
            Some(at) => (at, false),
            None if !sight.others => return Some(Seen::Hidden),
            None => (nearest(&looks, sight.size)?, true),
        };
        let own = self.own_look(&looks);
        let mut seen = (at != own).then(|| Box::new(self.looking(e, &looks[own], &looks[at])));
        // A block's texts have scales of their own.
        if let EntityType::Insert(insert) = seen.as_deref().unwrap_or(e)
            && let Some(attributes) = self.attributes_seen(insert, e, &looks[at])
        {
            let mut insert = insert.clone();
            insert.attributes = attributes;
            seen = Some(Box::new(EntityType::Insert(insert)));
        }
        Some(Seen::There(seen, dimmed))
    }

    /// The box around `e` at every one of its scales but its own, for what
    /// looks for it wherever it is seen; none for one not annotative.
    pub(crate) fn annotation_reach(&self, e: &EntityType) -> Option<Bounds2> {
        let looks = self.looks_of(e.common());
        if looks.len() < 2 {
            return None;
        }
        let own = self.own_look(&looks);
        let others = looks.iter().enumerate().filter(|(at, _)| *at != own);
        others
            .filter_map(|(_, look)| {
                let mut there = self.looking(e, &looks[own], look);
                if let EntityType::Insert(insert) = &mut there
                    && let Some(texts) = self.attributes_seen(insert, e, look)
                {
                    insert.attributes = texts;
                }
                self.block_extent(&there)
                    .or_else(|| crate::translate::bounds_of(&there))
            })
            .reduce(Bounds2::union)
    }

    /// `e` as the look `leaf`, one of its own, has it; none when the engine
    /// does not read it.
    pub(crate) fn entity_at_look(&self, e: &EntityType, leaf: Handle) -> Option<EntityType> {
        let looks = self.looks_of(e.common());
        let its = |l: &&Look<'_>| l.data.is_some_and(|d| d.handle == leaf);
        let look = looks.iter().find(its)?;
        let own = &looks[self.own_look(&looks)];
        let mine = own.data.is_some_and(|d| d.handle == leaf);
        Some(if mine {
            e.clone()
        } else {
            self.looking(e, own, look)
        })
    }

    /// The dictionary an extension dictionary keeps an object's looks in.
    pub(crate) fn looks_in(&self, root: Handle) -> Option<Handle> {
        let within = |h: Handle, key: &str| match self.cad().objects.get(&h) {
            Some(ObjectType::Dictionary(d)) => d.get(key),
            _ => None,
        };
        within(root, "AcDbContextDataManager").and_then(|h| within(h, "ACDB_ANNOTATIONSCALES"))
    }

    /// The looks an extension dictionary has.
    pub(crate) fn leaves_in(&self, root: Handle) -> Vec<Handle> {
        let list = self.looks_in(root).and_then(|h| self.cad().objects.get(&h));
        let Some(ObjectType::Dictionary(list)) = list else {
            return Vec::new();
        };
        list.entries.iter().map(|(_, leaf)| *leaf).collect()
    }

    /// The scales `common`'s object has a look for.
    pub(crate) fn looks_of(&self, common: &EntityCommon) -> Vec<Look<'_>> {
        let cad = self.cad();
        let Some(root) = common.xdictionary_handle else {
            return Vec::new();
        };
        let look = |leaf: &Handle| {
            let (scale, data) = match cad.objects.get(leaf)? {
                ObjectType::ObjectContextData(data) => (data.scale, Some(&**data)),
                _ => (*cad.context_scales.get(leaf)?, None),
            };
            let size = size_of(cad, scale)?;
            Some(Look { scale, size, data })
        };
        self.leaves_in(root).iter().filter_map(look).collect()
    }

    /// Which of `looks` the object's own data is.
    pub(crate) fn own_look(&self, looks: &[Look<'_>]) -> usize {
        let marked = |l: &Look<'_>| l.data.is_some_and(|d| d.is_default);
        let current = || self.current_listed().map(|s| s.handle);
        looks
            .iter()
            .position(marked)
            .or_else(|| {
                let current = current();
                looks.iter().position(|l| Some(l.scale) == current)
            })
            .unwrap_or(0)
    }

    /// `e` as it is at the scale `to`, its own data being those of `from`.
    pub(crate) fn looking(&self, e: &EntityType, from: &Look<'_>, to: &Look<'_>) -> EntityType {
        let mut e = e.clone();
        let larger = to.size / from.size;
        let kind = to.data.map(|data| &data.kind);
        match (&mut e, kind) {
            (EntityType::Text(t), Some(ObjectContextKind::Text { .. })) => {
                let Some(place) = kind.and_then(text_place) else {
                    return e;
                };
                flat(&mut t.insertion_point, place.at);
                if let Some(second) = &mut t.alignment_point {
                    flat(second, place.second);
                }
                t.rotation = place.rotation;
                t.horizontal_alignment = match HorizontalAlignment::from_value(place.mode) {
                    HorizontalAlignment::Left => TextHorizontalAlignment::Left,
                    HorizontalAlignment::Center => TextHorizontalAlignment::Center,
                    HorizontalAlignment::Right => TextHorizontalAlignment::Right,
                    HorizontalAlignment::Aligned => TextHorizontalAlignment::Aligned,
                    HorizontalAlignment::Middle => TextHorizontalAlignment::Middle,
                    HorizontalAlignment::Fit => TextHorizontalAlignment::Fit,
                };
                t.height *= larger;
            }
            (EntityType::AttributeEntity(a), Some(kind)) => {
                if let Some(place) = text_place(kind) {
                    flat(&mut a.insertion_point, place.at);
                    flat(&mut a.alignment_point, place.second);
                    a.rotation = place.rotation;
                    a.horizontal_alignment = HorizontalAlignment::from_value(place.mode);
                    a.height *= larger;
                    paragraphs(a.embedded_mtext.as_deref_mut(), kind, larger);
                }
            }
            (EntityType::AttributeDefinition(a), Some(kind)) => {
                if let Some(place) = text_place(kind) {
                    flat(&mut a.insertion_point, place.at);
                    flat(&mut a.alignment_point, place.second);
                    a.rotation = place.rotation;
                    a.horizontal_alignment = HorizontalAlignment::from_value(place.mode);
                    a.height *= larger;
                    paragraphs(a.embedded_mtext.as_deref_mut(), kind, larger);
                }
            }
            (EntityType::MText(t), Some(ObjectContextKind::MText(place))) => {
                place_mtext(t, place, larger);
            }
            (
                EntityType::Insert(i),
                Some(ObjectContextKind::BlkRef {
                    rotation,
                    insertion,
                    scale_factor,
                }),
            ) => {
                (i.rotation, i.insert_point) = (*rotation, *insertion);
                i.set_x_scale(scale_factor.x);
                i.set_y_scale(scale_factor.y);
                i.set_z_scale(scale_factor.z);
            }
            (EntityType::Dimension(d), Some(ObjectContextKind::Dim(place))) => {
                // Drawn already for each scale, in a block of its own.
                let blocks = &self.cad().block_records;
                if let Some(block) = blocks.iter().find(|b| b.handle == place.block) {
                    d.base_mut().block_name.clone_from(&block.name);
                    flat(&mut d.base_mut().text_middle_point, place.def_pt);
                    use acadrust::objects::DimSubtype;
                    if let DimSubtype::Aligned { dimline_pt } = &place.subtype {
                        match &mut **d {
                            Dimension::Aligned(d) => d.definition_point = *dimline_pt,
                            Dimension::Linear(d) => d.definition_point = *dimline_pt,
                            _ => {}
                        }
                    }
                }
            }
            (EntityType::Hatch(h), Some(kind)) => {
                let place = match kind {
                    ObjectContextKind::HatchScale(place) => place,
                    ObjectContextKind::HatchView(view) => &view.hatch,
                    _ => return e,
                };
                h.pattern.lines.clone_from(&place.pattern_lines);
                h.pattern_scale = place.pattern_scale;
                if place.loops.len() == h.paths.len() {
                    for (path, there) in h.paths.iter_mut().zip(&place.loops) {
                        if let Some(boundary) = &there.boundary {
                            path.clone_from(boundary);
                        }
                    }
                }
            }
            (EntityType::MultiLeader(m), Some(ObjectContextKind::MLeader(place))) => {
                m.context.clone_from(place);
            }
            (EntityType::Leader(l), Some(ObjectContextKind::Leader(place))) => {
                l.vertices.clone_from(&place.points);
                l.horizontal_direction = place.x_direction;
                l.annotation_offset = place.insertion_offset;
                l.arrow_size *= larger;
                l.text_height *= larger;
                l.text_width *= larger;
            }
            (
                EntityType::Tolerance(t),
                Some(ObjectContextKind::Fcf {
                    location,
                    horizontal_direction,
                }),
            ) => {
                (t.insertion_point, t.direction) = (*location, *horizontal_direction);
                t.text_height *= larger;
            }
            _ => {}
        }
        e
    }

    /// The attributes of `insert`, `before` as it is seen, at the scale of
    /// `to`: those with scales of their own as they are at it, the others
    /// moved with their block. None when they stay as they are.
    pub(crate) fn attributes_seen(
        &self,
        insert: &Insert,
        before: &EntityType,
        to: &Look<'_>,
    ) -> Option<Vec<acadrust::entities::AttributeEntity>> {
        let EntityType::Insert(before) = before else {
            return None;
        };
        let origin = Vector3::new(0.0, 0.0, 0.0);
        let place = |insert: &Insert| insert_copies(insert, origin).into_iter().next();
        let (from, moved) = (place(before)?, place(insert)?);
        let carry = back(&from).map(|back| back.then(&moved));
        let mut changed = false;
        let seen = insert.attributes.iter().map(|own| {
            let looks = self.looks_of(&own.common);
            let entity = EntityType::AttributeEntity(own.clone());
            let there = looks.iter().position(|l| l.scale == to.scale);
            let there = match there {
                Some(at) if at == self.own_look(&looks) => return own.clone(),
                Some(at) => self.looking(&entity, &looks[self.own_look(&looks)], &looks[at]),
                None => match &carry {
                    Some(carry) if from != moved => carried(entity, carry),
                    _ => return own.clone(),
                },
            };
            changed = true;
            match there {
                EntityType::AttributeEntity(there) => there,
                _ => own.clone(),
            }
        });
        let seen: Vec<_> = seen.collect();
        changed.then_some(seen)
    }

    // --- The current scale and what goes with it ---

    /// The current annotation scale of the model (CANNOSCALE).
    pub fn current_annotation_scale(&self) -> CurrentScale {
        self.scale_of_size(self.current_size(), self.current_listed())
    }

    /// Makes the scale `text` says, a name of the list or `1:35`, the
    /// current one (CANNOSCALE). Not an edit. Refused when it says none.
    pub fn set_current_annotation_scale(&mut self, text: &str) -> DocumentResult<()> {
        let list = self.scale_list();
        let named = |name: &str| name.trim().eq_ignore_ascii_case(text.trim());
        let (name, size) = match list.scales.iter().find(|s| named(&s.name)) {
            Some(scale) => (scale.name.clone(), scale.drawing / scale.paper),
            None => {
                let reduction = self.parse_scale(text).ok_or_else(|| {
                    DocumentError::UnsupportedOperation(format!("no such scale: {text}"))
                })?;
                let listed = list.scales.iter().find(|s| same(s.reduction, reduction));
                match listed {
                    Some(scale) => (scale.name.clone(), scale.drawing / scale.paper),
                    None => (self.scale_name(reduction), reduction / list.measure),
                }
            }
        };
        self.put_current(&name, size);
        Ok(())
    }

    /// Whether the model shows, dimmed, the annotations without the current
    /// scale (ANNOALLVISIBLE), as when no one said.
    pub fn all_annotations_visible(&self) -> bool {
        self.cad().drawing_variable(ALL_VISIBLE).map(str::trim) != Some("0")
    }

    /// Shows them, or not. Not an edit.
    pub fn set_all_annotations_visible(&mut self, visible: bool) {
        self.put_variable(ALL_VISIBLE, visible);
    }

    /// Whether the model's linetypes are drawn for the current scale
    /// (MSLTSCALE), as when no one said.
    pub fn linetypes_follow_scale(&self) -> bool {
        self.cad().drawing_variable(LINETYPES).map(str::trim) != Some("0")
    }

    /// Has them do so, or not. Not an edit.
    pub fn set_linetypes_follow_scale(&mut self, follow: bool) {
        self.put_variable(LINETYPES, follow);
    }

    fn put_variable(&mut self, name: &str, on: bool) {
        self.cad_mut()
            .set_drawing_variable(name, if on { "1" } else { "0" });
    }

    fn put_current(&mut self, name: &str, size: f64) {
        let cad = self.cad_mut();
        name.clone_into(&mut cad.header.current_annotation_scale);
        cad.header.annotation_scale_value = size.recip();
        cad.set_drawing_variable(CURRENT, name);
    }

    /// Units of the drawing for one of the paper at the current scale.
    pub(crate) fn current_size(&self) -> f64 {
        let value = self.cad().header.annotation_scale_value;
        let size = value.recip();
        if size.is_finite() && size > 0.0 {
            size
        } else {
            1.0
        }
    }

    /// The current scale among those the drawing keeps: the one of its name,
    /// or else one as large.
    fn current_listed(&self) -> Option<&Scale> {
        let (kept, size) = (self.kept_scales(), self.current_size());
        let name = &self.cad().header.current_annotation_scale;
        let alike = |s: &&Scale| same(s.drawing_units / s.paper_units, size);
        let named = |s: &&&Scale| s.name.eq_ignore_ascii_case(name);
        let mut found = kept.into_iter().filter(alike).peekable();
        let first = found.peek().copied();
        let named = found.collect::<Vec<_>>().iter().find(named).copied();
        named.or(first)
    }

    /// How the scale of so many units of the drawing for one of the paper is
    /// called, `kept` being the one the drawing has for it.
    pub(crate) fn scale_of_size(&self, size: f64, kept: Option<&Scale>) -> CurrentScale {
        let list = self.scale_list();
        let id = kept.map(|s| s.handle.value());
        let alike = |s: &&crate::ListedScale| same(s.drawing / s.paper, size);
        let its_own = |s: &&crate::ListedScale| s.id.is_some() && s.id == id;
        let found = list
            .scales
            .iter()
            .find(|s| its_own(s) && alike(s))
            .or_else(|| list.scales.iter().find(alike));
        match found {
            Some(scale) => CurrentScale {
                name: scale.name.clone(),
                reduction: scale.reduction,
            },
            None => CurrentScale {
                name: self.scale_name(size * list.measure),
                reduction: size * list.measure,
            },
        }
    }

    /// The list was written again: the current scale is the one as large as
    /// it was, whatever it is called now.
    pub(crate) fn find_current_scale_again(&mut self) {
        let Some(scale) = self.current_listed() else {
            return;
        };
        let (name, size) = (scale.name.clone(), scale.drawing_units / scale.paper_units);
        if name != self.cad().header.current_annotation_scale {
            self.put_current(&name, size);
        }
    }

    /// The drawing to be saved in place of this one, when its list lacks the
    /// current scale: another program would not find it.
    pub(crate) fn with_current_scale(&self) -> Option<Document> {
        let header = &self.cad().header;
        let untouched = header.current_annotation_scale == LIFE_SIZE && self.current_size() == 1.0;
        if untouched || self.current_listed().is_some() {
            return None;
        }
        let mut saved = self.snapshot();
        let reduction = self.current_annotation_scale().reduction;
        saved.enlist_scale(reduction);
        saved.find_current_scale_again();
        Some(saved)
    }

    /// What undo and redo leave as it is.
    pub(crate) fn annotating(&self) -> Kept {
        let cad = self.cad();
        let said = |name| cad.drawing_variable(name).map(str::to_owned);
        Kept {
            name: cad.header.current_annotation_scale.clone(),
            value: cad.header.annotation_scale_value,
            all_visible: said(ALL_VISIBLE),
            linetypes: said(LINETYPES),
        }
    }

    /// Leaves it as `kept` says, the tables having been put back.
    pub(crate) fn keep_annotating(&mut self, kept: Kept) {
        let now = self.annotating();
        if now == kept {
            return;
        }
        let cad = self.cad_mut();
        if (&now.name, now.value) != (&kept.name, kept.value) {
            cad.set_drawing_variable(CURRENT, &kept.name);
            cad.header.current_annotation_scale = kept.name;
            cad.header.annotation_scale_value = kept.value;
        }
        for (name, said) in [(ALL_VISIBLE, kept.all_visible), (LINETYPES, kept.linetypes)] {
            // As good as said, when no one had.
            let said = said.unwrap_or_else(|| "1".to_owned());
            if cad.drawing_variable(name).unwrap_or("1") != said {
                cad.set_drawing_variable(name, &said);
            }
        }
    }

    /// What of this `written` has otherwise.
    pub(crate) fn compare_annotating(&self, written: &Document, differences: &mut Vec<String>) {
        if !same(self.current_size(), written.current_size()) {
            differences.push("the current annotation scale is not what it was".to_owned());
        }
        if self.all_annotations_visible() != written.all_annotations_visible()
            || self.linetypes_follow_scale() != written.linetypes_follow_scale()
        {
            differences.push("how annotation scales are seen is not what it was".to_owned());
        }
    }

    // --- The viewports ---

    /// The annotation scale of the viewport `id` of a layout, and whether
    /// the model is seen at it.
    pub fn viewport_annotations(&self, id: EntityId) -> DocumentResult<ViewportAnnotations> {
        self.window_of(id)?;
        let seen = self.viewport_annotations_seen(id);
        let listed = seen.scale.and_then(|h| self.kept_scale(Handle::new(h)));
        let scale = self.scale_of_size(seen.size, listed);
        let at = |shown: f64| (shown / seen.size - 1.0).abs() < 1e-6;
        Ok(ViewportAnnotations {
            scale,
            // By the numbers of both too: a drawing may declare another unit
            // than the one it is in, and its scales measure the paper right.
            matches: self.shown_size(id).is_none_or(at) || self.drawn_size(id).is_some_and(at),
        })
    }

    /// Has the viewport `id` show its annotations at 1:`reduction`, a scale
    /// of the drawing's list.
    pub(crate) fn annotate_viewport_at(&mut self, id: EntityId, reduction: f64) {
        let list = self.scale_list();
        let found = list.scales.iter().filter(|s| same(s.reduction, reduction));
        if let Some(scale) = found.filter_map(|s| s.id).next() {
            self.touch_structure();
            self.cad_mut()
                .set_viewport_annotation_scale(handle(id), Handle::new(scale));
        }
    }

    /// Has the viewport `copy` show its annotations at the scale the file
    /// says for `id`, which it was copied from.
    pub(crate) fn copy_annotation_scale(&mut self, id: EntityId, copy: EntityId) {
        if let Some(scale) = self.cad().viewport_annotation_scale(handle(id)) {
            self.touch_structure();
            self.cad_mut()
                .set_viewport_annotation_scale(handle(copy), scale);
        }
    }

    /// The same for one brought from `source`, another drawing: this one's
    /// scale that really is as large, put in its list when it lacks it.
    pub(crate) fn bring_annotation_scale(&mut self, source: &Document, id: EntityId, to: EntityId) {
        let said = source.cad().viewport_annotation_scale(handle(id));
        if let Some(scale) = said.and_then(|scale| source.kept_scale(scale)) {
            let size = scale.drawing_units / scale.paper_units;
            let reduction = source.scale_of_size(size, Some(scale)).reduction;
            self.enlist_scale(reduction);
            self.annotate_viewport_at(to, reduction);
        }
    }

    /// How the viewport `id` shows annotations: at the scale the file says,
    /// or else at the one it shows the model.
    pub(crate) fn viewport_annotations_seen(&self, id: EntityId) -> AnnotationSight {
        let said = self
            .cad()
            .viewport_annotation_scale(handle(id))
            .and_then(|scale| self.kept_scale(scale));
        let size = match said {
            Some(scale) => scale.drawing_units / scale.paper_units,
            None => self.shown_size(id).unwrap_or(1.0),
        };
        let scale = said.or_else(|| {
            let alike = |s: &&Scale| same(s.drawing_units / s.paper_units, size);
            self.kept_scales().into_iter().find(alike)
        });
        AnnotationSight {
            scale: scale.map(|s| s.handle.value()),
            size,
            others: false,
        }
    }

    /// Units of the drawing for one of the paper at the scale the viewport
    /// `id` shows the model.
    fn shown_size(&self, id: EntityId) -> Option<f64> {
        let kept = self.window_of(id).ok()?;
        let unit = self.unit_of_sheet(self.sheet_of(kept).ok()?)?;
        let viewport = self.read_viewport(kept, unit);
        match viewport.reduction {
            Some(reduction) => Some(reduction / self.scale_measure()),
            None => viewport.factor().map(f64::recip),
        }
    }

    /// The same by what is drawn alone, whatever the drawing's unit is said
    /// to be; the sheet's is what the paper of its scales is measured in.
    fn drawn_size(&self, id: EntityId) -> Option<f64> {
        let kept = self.window_of(id).ok()?;
        let unit = self.unit_of_sheet(self.sheet_of(kept).ok()?)?;
        self.read_viewport(kept, unit).factor().map(f64::recip)
    }

    pub(crate) fn kept_scale(&self, scale: Handle) -> Option<&Scale> {
        match self.cad().objects.get(&scale) {
            Some(ObjectType::Scale(s)) if usable(s) => Some(s),
            _ => None,
        }
    }
}

/// Which of `looks` is at the scale of `sight`: that very one, or one as
/// large, as a list may have a scale twice.
pub(crate) fn look_for(looks: &[Look<'_>], sight: &AnnotationSight) -> Option<usize> {
    let that = |l: &Look<'_>| Some(l.scale.value()) == sight.scale;
    let as_large = |l: &Look<'_>| same(l.size, sight.size);
    let found = looks.iter().position(that);
    found.or_else(|| looks.iter().position(as_large))
}

/// Which of `looks` is nearest to `size`, as many times larger as smaller.
pub(crate) fn nearest(looks: &[Look<'_>], size: f64) -> Option<usize> {
    let far = |l: &Look<'_>| (l.size / size).ln().abs();
    (0..looks.len()).min_by(|&a, &b| far(&looks[a]).total_cmp(&far(&looks[b])))
}

/// Units of the drawing for one of the paper at `scale`; none when there is
/// no such scale.
pub(crate) fn size_of(cad: &CadDocument, scale: Handle) -> Option<f64> {
    match cad.objects.get(&scale) {
        Some(ObjectType::Scale(s)) if usable(s) => Some(s.drawing_units / s.paper_units),
        _ => None,
    }
}

/// Whether both numbers of `scale` are ones.
pub(crate) fn usable(scale: &Scale) -> bool {
    let good = |n: f64| n.is_finite() && n > 0.0;
    good(scale.paper_units) && good(scale.drawing_units)
}

/// Where a text of one line is at a scale.
struct TextPlace {
    mode: i16,
    rotation: f64,
    at: Vector2,
    second: Vector2,
}

fn text_place(kind: &ObjectContextKind) -> Option<TextPlace> {
    match kind {
        ObjectContextKind::Text {
            horizontal_mode,
            rotation,
            insertion,
            alignment,
        } => Some(TextPlace {
            mode: *horizontal_mode,
            rotation: *rotation,
            at: *insertion,
            second: *alignment,
        }),
        ObjectContextKind::MTextAttribute(place) => Some(TextPlace {
            mode: place.horizontal_mode,
            rotation: place.rotation,
            at: place.insertion,
            second: place.alignment,
        }),
        _ => None,
    }
}

/// The paragraphs of an attribute, `larger` times as large, where `kind`
/// says.
fn paragraphs(text: Option<&mut MText>, kind: &ObjectContextKind, larger: f64) {
    let Some(text) = text else { return };
    match kind {
        ObjectContextKind::MTextAttribute(place) if place.context.is_some() => {
            let place = place.context.as_ref().expect("just looked");
            place_mtext(text, &place.mtext, larger);
        }
        _ => text.height *= larger,
    }
}

fn place_mtext(text: &mut MText, place: &MTextContext, larger: f64) {
    text.insertion_point = place.insertion;
    text.attachment_point = match place.attachment {
        2 => AttachmentPoint::TopCenter,
        3 => AttachmentPoint::TopRight,
        4 => AttachmentPoint::MiddleLeft,
        5 => AttachmentPoint::MiddleCenter,
        6 => AttachmentPoint::MiddleRight,
        7 => AttachmentPoint::BottomLeft,
        8 => AttachmentPoint::BottomCenter,
        9 => AttachmentPoint::BottomRight,
        _ => AttachmentPoint::TopLeft,
    };
    let along = place.x_axis_dir;
    if along.x != 0.0 || along.y != 0.0 {
        text.rotation = along.y.atan2(along.x);
        text.dwg_x_direction = text.dwg_x_direction.map(|_| along);
    }
    text.height *= larger;
    text.rectangle_width = place.rect_width;
    text.rectangle_height = text.rectangle_height.map(|_| place.rect_height);
    (text.extents_width, text.extents_height) = (place.extents_width, place.extents_height);
}

/// Moves `point` in its plane.
fn flat(point: &mut Vector3, to: Vector2) {
    (point.x, point.y) = (to.x, to.y);
}

fn carried(mut e: EntityType, by: &Transform) -> EntityType {
    e.apply_transform(by);
    e
}

/// What undoes `t`; none when it flattens.
fn back(t: &Transform) -> Option<Transform> {
    let m = &t.matrix.m;
    let turn = Matrix3 {
        m: std::array::from_fn(|row| std::array::from_fn(|column| m[row][column])),
    };
    let turn = turn.inverse()?.m;
    let moved = |row: usize| -(0..3).map(|k| turn[row][k] * m[k][3]).sum::<f64>();
    let row = |row: usize| [turn[row][0], turn[row][1], turn[row][2], moved(row)];
    Some(Transform::from_matrix(Matrix4 {
        m: [row(0), row(1), row(2), [0.0, 0.0, 0.0, 1.0]],
    }))
}

/// The current scale of a drawing just read, by the variable that names it:
/// the engine takes it so from a DWG alone.
pub(crate) fn take_current(cad: &mut CadDocument) {
    let Some(name) = cad.drawing_variable(CURRENT).map(str::to_owned) else {
        return;
    };
    let size = cad.objects.values().find_map(|o| match o {
        ObjectType::Scale(s) if usable(s) && s.name.eq_ignore_ascii_case(&name) => {
            Some(s.paper_units / s.drawing_units)
        }
        _ => None,
    });
    if let Some(value) = size {
        cad.header.current_annotation_scale = name;
        cad.header.annotation_scale_value = value;
    }
}

#[cfg(test)]
#[path = "annotation_tests.rs"]
pub(crate) mod tests;
