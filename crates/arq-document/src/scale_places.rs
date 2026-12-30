//! Where an annotative object is at each of its scales (ADR 0073 D6): its
//! grips are those of the scale it is seen at, and move it there and nowhere
//! else; ANNORESET puts it at every scale where it is at that one; and what
//! it draws at the others, for its selection. Moving it whole, at all of
//! them, is `annotation_edit`'s.
//!
//! Texts and blocks have a place at each scale. A linear or aligned dimension
//! has its line and its text there, but measures the same points at all: one
//! of those moved, it is drawn again at each. Any other object is moved whole.

use std::borrow::Cow;

use acadrust::entities::{Dimension, EntityCommon};
use acadrust::objects::{DimSubtype, ObjectContextKind, ObjectType};
use acadrust::types::{Vector2, Vector3};
use acadrust::{EntityType, Handle};
use arq_geometry::{GeometryError, Point2, Transform2, Vector2 as Offset};

use crate::annotation::{look_for, nearest, size_of};
use crate::dimension_block::{generate_at, is_constraint, text_point_follows_block};
use crate::dimension_edit::{DIMENSION_FIRST, DIMENSION_SECOND, DimensionEdit, grips_of};
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::scales::same;
use crate::translate::{handle, is_whole_transformable, whole_grip};

/// What [`Document::reset_places`] did with an object.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PlacesReset {
    /// It was elsewhere at some scale, and no longer is.
    Moved,
    /// It was in one place already, or has one scale.
    Together,
    /// Its kind is not put in its place at each scale yet.
    Unable,
}

/// An object as it is at one of its scales.
struct At {
    e: EntityType,
    /// Units of the drawing for one of the paper.
    size: f64,
}

impl Document {
    // --- Where it is seen ---

    /// The scale the object `e` is seen at where one works: none for one not
    /// annotative or not seen there, nor on the paper of a sheet.
    fn size_seen(&self, e: &EntityType) -> Option<f64> {
        let sight = self.working_sight()?;
        let looks = self.looks_of(e.common());
        let at = match look_for(&looks, &sight) {
            Some(at) => at,
            None if sight.others => nearest(&looks, sight.size)?,
            None => return None,
        };
        Some(looks[at].size)
    }

    /// The object `id` as it is seen where one works; none when it is not
    /// seen there.
    pub(crate) fn entity_where_seen(&self, id: EntityId) -> Option<Cow<'_, EntityType>> {
        let e = self.cad().get_entity(handle(id))?;
        if self.working_sight().is_none() || self.looks_of(e.common()).is_empty() {
            return Some(Cow::Borrowed(e));
        }
        let size = self.size_seen(e)?;
        self.at_size(e, size).map(|at| Cow::Owned(at.e))
    }

    /// `e` as it is at its scale of that size; none when it has none.
    pub(crate) fn entity_at_size(&self, e: &EntityType, size: f64) -> Option<EntityType> {
        self.at_size(e, size).map(|at| at.e)
    }

    /// What the object `id` draws at its scale of that size, its texts as
    /// their boxes, with their letters if they are to be `read`; nothing when
    /// it has no such scale.
    pub(crate) fn outline_at(&self, id: EntityId, size: f64, read: bool) -> Vec<Shape> {
        let mut shapes = Vec::new();
        let e = self.cad().get_entity(handle(id));
        if let Some(mut there) = e.and_then(|e| self.entity_at_size(e, size)) {
            // As it is there, not as the scale that is current has it.
            there.common_mut().xdictionary_handle = None;
            self.outline_place(&there, read, &mut shapes);
        }
        shapes
    }

    /// `e` at its scale of that size.
    fn at_size(&self, e: &EntityType, size: f64) -> Option<At> {
        let looks = self.looks_of(e.common());
        let own = self.own_look(&looks);
        let at = if same(looks.get(own)?.size, size) {
            own
        } else {
            looks.iter().position(|look| same(look.size, size))?
        };
        let mut there = if at == own {
            e.clone()
        } else {
            self.looking(e, &looks[own], &looks[at])
        };
        if let EntityType::Insert(insert) = &mut there
            && let Some(texts) = self.attributes_seen(insert, e, &looks[at])
        {
            insert.attributes = texts;
        }
        // Whether its text is where the user put it is said at each scale.
        if at != own
            && let EntityType::Dimension(dimension) = &mut there
            && let Some(ObjectContextKind::Dim(place)) = looks[at].data.map(|data| &data.kind)
        {
            dimension.base_mut().text_user_positioned = !place.is_def_textloc;
        }
        Some(At {
            e: there,
            size: looks[at].size,
        })
    }

    /// The sizes of the scales the object `e` has, each once; those that
    /// cannot be read are left out.
    fn sizes_read(&self, e: &EntityType) -> Vec<f64> {
        let mut sizes: Vec<f64> = Vec::new();
        for look in self.looks_of(e.common()) {
            if look.data.is_some() && !sizes.iter().any(|size| same(*size, look.size)) {
                sizes.push(look.size);
            }
        }
        sizes
    }

    /// What the objects `ids` draw at the scales they are not seen at where
    /// one works.
    pub fn other_places(&self, ids: &[EntityId]) -> Vec<Shape> {
        let mut shapes = Vec::new();
        for id in ids {
            let Some(e) = self.cad().get_entity(handle(*id)) else {
                continue;
            };
            let Some(seen) = self.size_seen(e) else {
                continue;
            };
            for size in self.sizes_read(e) {
                if !same(size, seen) {
                    shapes.extend(self.outline_at(*id, size, false));
                }
            }
        }
        shapes
    }

    /// Adds what `e` draws, its texts as their boxes, with their letters if
    /// they are to be `read`.
    fn outline_place(&self, e: &EntityType, read: bool, shapes: &mut Vec<Shape>) {
        match e {
            EntityType::Text(_) | EntityType::MText(_) | EntityType::AttributeEntity(_) => {
                let boxes = self.shapes_of(e);
                shapes.extend(boxes.filter(|shape| read || matches!(shape, Shape::Text(_))));
            }
            EntityType::Insert(insert) => {
                let mut bare = insert.clone();
                let texts = std::mem::take(&mut bare.attributes);
                shapes.extend(self.shapes_of(&EntityType::Insert(bare)));
                for text in texts {
                    self.outline_place(&EntityType::AttributeEntity(text), read, shapes);
                }
            }
            EntityType::Dimension(dimension) => {
                let block = &dimension.base().block_name;
                for part in self.cad().entities_in_block(block) {
                    // The points it measures are drawn once.
                    if !matches!(part, EntityType::Point(_)) {
                        self.outline_place(part, read, shapes);
                    }
                }
            }
            _ => shapes.extend(self.shapes_of(e)),
        }
    }

    fn shapes_of(&self, e: &EntityType) -> impl Iterator<Item = Shape> {
        let items = self.entity_drawing(e).into_iter();
        items.map(|item| item.shape)
    }

    // --- Moved at one scale ---

    /// Moves the object `id` by `offset` as its grips do: at the scale it is
    /// seen at where one works, where it is at its others staying as it is.
    /// One with a single scale, or whose kind has no place of its own at
    /// each, is moved whole.
    pub fn move_where_seen(&mut self, id: EntityId, offset: Offset) -> DocumentResult<()> {
        let t = Transform2::translation(offset);
        let e = self.entity_to_scale(id)?;
        let sizes = self.sizes_read(&e);
        let seen = self.size_seen(&e);
        let seen = seen.filter(|seen| sizes.iter().any(|size| same(*size, *seen)));
        match seen {
            Some(size) if has_places(&e) => self.move_at(id, e, size, t),
            _ => self.transform_entity(id, t),
        }
    }

    /// Moves the object `id`, which is `e`, by `t` at its scale of that size.
    fn move_at(
        &mut self,
        id: EntityId,
        mut e: EntityType,
        size: f64,
        t: Transform2,
    ) -> DocumentResult<()> {
        let looks = self.looks_to_move_at(id, size);
        let mut moved = e.clone();
        crate::translate::transform_whole(&mut moved, t);
        let own = self.is_own(e.common(), size).unwrap_or(false);
        if let (EntityType::Insert(insert), EntityType::Insert(there)) = (&mut e, &mut moved) {
            for (text, moved) in insert.attributes.iter_mut().zip(&mut there.attributes) {
                // One without that scale goes with its block.
                let moves = self.is_own(&text.common, size).unwrap_or(own);
                let (kept, left) = if own { (moved, text) } else { (text, moved) };
                if moves != own {
                    kept.clone_from(left);
                }
            }
        }
        self.rewrite(id, if own { moved } else { e });
        self.move_looks(id, looks, t)
    }

    /// Whether the own data of `common`'s object are those of its scale of
    /// that size; none when it lacks it.
    fn is_own(&self, common: &EntityCommon, size: f64) -> Option<bool> {
        let looks = self.looks_of(common);
        looks
            .iter()
            .any(|look| same(look.size, size))
            .then(|| same(looks[self.own_look(&looks)].size, size))
    }

    /// Puts the object `id`, at each of its scales, where it is at the one it
    /// is seen at where one works (ANNORESET); how large and how turned it is
    /// at each stays as it is.
    pub fn reset_places(&mut self, id: EntityId) -> DocumentResult<PlacesReset> {
        let e = self.entity_to_scale(id)?;
        let looks = self.looks_of(e.common());
        let seen = self.size_seen(&e);
        let Some(seen) = seen.or_else(|| Some(looks.get(self.own_look(&looks))?.size)) else {
            return Ok(PlacesReset::Together);
        };
        let mut others = self.sizes_read(&e);
        others.retain(|size| !same(*size, seen));
        if others.is_empty() {
            return Ok(PlacesReset::Together);
        }
        let Some(here) = self.at_size(&e, seen) else {
            return Ok(PlacesReset::Unable);
        };
        if let EntityType::Dimension(dimension) = &here.e {
            return self.reset_dimension(id, &e, dimension, &others);
        }
        let Some((_, to)) = whole_grip(&here.e).filter(|_| has_places(&e)) else {
            return Ok(PlacesReset::Unable);
        };
        let mut reset = PlacesReset::Together;
        for size in others {
            let e = self.entity_to_scale(id)?;
            let there = self.at_size(&e, size);
            let Some((_, from)) = there.and_then(|there| whole_grip(&there.e)) else {
                continue;
            };
            let offset = Offset::new(to.x() - from.x(), to.y() - from.y())?;
            if is_far(from, to) {
                self.move_at(id, e, size, Transform2::translation(offset))?;
                reset = PlacesReset::Moved;
            }
        }
        Ok(reset)
    }

    // --- Dimensions ---

    /// The annotative dimension `id` as it is seen where one works, when its
    /// points are edited: a linear or aligned one the program draws.
    fn dimension_where_seen(&self, id: EntityId) -> Option<At> {
        let e = self.cad().get_entity(handle(id))?;
        let size = self.size_seen(e)?;
        self.dimension_at_size(e, size)
    }

    fn dimension_at_size(&self, e: &EntityType, size: f64) -> Option<At> {
        if !matches!(e, EntityType::Dimension(d)
            if matches!(**d, Dimension::Linear(_) | Dimension::Aligned(_)))
            || is_constraint(self.cad(), e)
        {
            return None;
        }
        let at = self.at_size(e, size)?;
        let EntityType::Dimension(dimension) = &at.e else {
            return None;
        };
        generate_at(self.cad(), dimension, &e.common().layer, at.size)?;
        Some(at)
    }

    /// The grips of the dimension `id`, where it is seen.
    pub(crate) fn dimension_grips_seen(&self, id: EntityId) -> Option<Vec<(usize, Point2)>> {
        match self.dimension_where_seen(id) {
            Some(at) => match &at.e {
                EntityType::Dimension(dimension) => grips_of(dimension),
                _ => None,
            },
            None => self.dimension_grip_points(id),
        }
    }

    /// Drags the grip `index` of the annotative dimension `id` to `point`:
    /// its line or its text at the scale it is seen at, a point it measures
    /// at all of them. None for one that is not annotative.
    pub(crate) fn set_grip_where_seen(
        &mut self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<Option<()>> {
        let Some(at) = self.dimension_where_seen(id) else {
            return Ok(None);
        };
        let edit = DimensionEdit::grip_of(&at.e, index, point)?;
        let e = self.entity_to_scale(id)?;
        let measured = matches!(index, DIMENSION_FIRST | DIMENSION_SECOND);
        let mut sizes = vec![at.size];
        if measured {
            sizes = self.sizes_read(&e);
        }
        // All of them before any is written: it is one dimension.
        let mut edited = Vec::new();
        for size in sizes {
            let there = self.dimension_at_size(&e, size);
            let there = there.ok_or(DocumentError::Geometry(GeometryError::ZeroLength))?;
            edited.push((
                self.dimension_moved(there.e, &edit, Some(there.size))?,
                size,
            ));
        }
        for (there, size) in edited {
            self.put_dimension_at(id, &there, size)?;
        }
        Ok(Some(()))
    }

    /// What the annotative dimension `id` draws where it is seen with its
    /// grip `index` at `point`; none for one that is not annotative.
    pub(crate) fn grip_shapes_where_seen(
        &self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<Option<Vec<Shape>>> {
        let Some(at) = self.dimension_where_seen(id) else {
            return Ok(None);
        };
        let edit = DimensionEdit::grip_of(&at.e, index, point)?;
        let there = self.dimension_moved(at.e, &edit, Some(at.size))?;
        let EntityType::Dimension(dimension) = &there else {
            return Ok(None);
        };
        let layer = &there.common().layer;
        let parts = generate_at(self.cad(), dimension, layer, at.size).unwrap_or_default();
        let drawn =
            |shape: &Shape| !matches!(shape, Shape::Point(_) | Shape::Marker(_) | Shape::Text(_));
        let shapes = parts.iter().flat_map(|part| self.shapes_of(part));
        Ok(Some(shapes.filter(drawn).collect()))
    }

    /// What `dimension` draws at the scale of that size, and where its text
    /// comes to be.
    fn drawn_at(
        &self,
        dimension: &Dimension,
        layer: &str,
        size: f64,
    ) -> Option<(Vec<EntityType>, Vector3)> {
        let parts = generate_at(self.cad(), dimension, layer, size)?;
        let text = parts.iter().find_map(|part| match part {
            EntityType::MText(text) => Some(text.insertion_point),
            _ => None,
        });
        let text = text.filter(|_| text_point_follows_block(dimension));
        let text = text.unwrap_or(dimension.base().text_middle_point);
        Some((parts, text))
    }

    /// Has the dimension `id` be `there` at its scale of that size: drawn
    /// again by a block of its own, and what it measures the same at all.
    fn put_dimension_at(
        &mut self,
        id: EntityId,
        there: &EntityType,
        size: f64,
    ) -> DocumentResult<()> {
        let EntityType::Dimension(dimension) = there else {
            return Ok(());
        };
        let drawn = self.drawn_at(dimension, &there.common().layer, size);
        let (parts, text) = drawn.ok_or(DocumentError::Geometry(GeometryError::ZeroLength))?;
        let base = dimension.base();
        let name = base.block_name.clone();
        let (name, block) = self.own_anonymous_block(handle(id), &name, "*D")?;
        for part in parts {
            self.add_copy(part, block)?;
        }
        let e = self.entity_to_scale(id)?;
        let line = match &**dimension {
            Dimension::Aligned(d) => d.definition_point,
            Dimension::Linear(d) => d.definition_point,
            _ => base.definition_point,
        };
        for leaf in self.leaves_at(e.common(), size) {
            if let Some(ObjectType::ObjectContextData(data)) = self.cad_mut().objects.get_mut(&leaf)
                && let ObjectContextKind::Dim(place) = &mut data.kind
            {
                place.def_pt = Vector2::new(text.x, text.y);
                place.is_def_textloc = !base.text_user_positioned;
                place.block = block;
                if let DimSubtype::Aligned { dimline_pt } = &mut place.subtype {
                    *dimline_pt = line;
                }
            }
        }
        let own = self.is_own(e.common(), size).unwrap_or(false);
        let mut now = if own { there.clone() } else { e };
        if let EntityType::Dimension(now) = &mut now {
            if own {
                let base = now.base_mut();
                (base.block_name, base.text_middle_point) = (name, text);
            }
            measure_as(now, dimension);
        }
        self.rewrite(id, now);
        Ok(())
    }

    /// Puts the line and the text of the dimension `id`, which is `e`, where
    /// `here` has them, at its scales of the sizes `others`.
    fn reset_dimension(
        &mut self,
        id: EntityId,
        e: &EntityType,
        here: &Dimension,
        others: &[f64],
    ) -> DocumentResult<PlacesReset> {
        let mut reset = PlacesReset::Together;
        let mut put = Vec::new();
        for size in others {
            let Some(there) = self.dimension_at_size(e, *size) else {
                return Ok(PlacesReset::Unable);
            };
            let EntityType::Dimension(dimension) = &there.e else {
                return Ok(PlacesReset::Unable);
            };
            let mut now = dimension.clone();
            let (line, was) = match (&mut *now, here) {
                (Dimension::Aligned(now), Dimension::Aligned(here)) => {
                    let was = now.definition_point;
                    now.definition_point = here.definition_point;
                    (here.definition_point, was)
                }
                (Dimension::Linear(now), Dimension::Linear(here)) => {
                    let was = now.definition_point;
                    now.definition_point = here.definition_point;
                    (here.definition_point, was)
                }
                _ => return Ok(PlacesReset::Unable),
            };
            let (to, from) = (here.base(), dimension.base());
            let base = now.base_mut();
            base.definition_point = line;
            base.text_user_positioned = to.text_user_positioned;
            let mut far = apart(line.x - was.x, line.y - was.y, line.x, line.y);
            far |= to.text_user_positioned != from.text_user_positioned;
            if to.text_user_positioned {
                base.text_middle_point = to.text_middle_point;
                // Its style places it from there, by how high it is.
                let drawn = self.drawn_at(&now, &e.common().layer, *size);
                let (_, a) = drawn.ok_or(DocumentError::Geometry(GeometryError::ZeroLength))?;
                let b = from.text_middle_point;
                far |= apart(a.x - b.x, a.y - b.y, a.x, a.y);
            }
            if far {
                put.push((EntityType::Dimension(now), *size));
            }
        }
        for (there, size) in put {
            self.put_dimension_at(id, &there, size)?;
            reset = PlacesReset::Moved;
        }
        Ok(reset)
    }

    /// The looks of `common`'s object at its scale of that size.
    fn leaves_at(&self, common: &EntityCommon, size: f64) -> Vec<Handle> {
        let mut leaves = self.leaves_of(common);
        leaves.retain(|leaf| self.is_leaf_at(*leaf, size));
        leaves
    }

    /// Whether the look `leaf` is that of the scale of that size.
    pub(crate) fn is_leaf_at(&self, leaf: Handle, size: f64) -> bool {
        match self.cad().objects.get(&leaf) {
            Some(ObjectType::ObjectContextData(data)) => {
                size_of(self.cad(), data.scale).is_some_and(|its| same(its, size))
            }
            _ => false,
        }
    }
}

/// Whether `e` has a place of its own at each scale.
fn has_places(e: &EntityType) -> bool {
    is_whole_transformable(e)
        && matches!(
            e,
            EntityType::Text(_) | EntityType::MText(_) | EntityType::Insert(_)
        )
}

/// Has `dimension` measure what `other` does.
fn measure_as(dimension: &mut Dimension, other: &Dimension) {
    match (&mut *dimension, other) {
        (Dimension::Aligned(d), Dimension::Aligned(o)) => {
            (d.first_point, d.second_point) = (o.first_point, o.second_point);
        }
        (Dimension::Linear(d), Dimension::Linear(o)) => {
            (d.first_point, d.second_point) = (o.first_point, o.second_point);
        }
        _ => return,
    }
    let measured = other.measurement();
    dimension.base_mut().actual_measurement = measured;
}

fn is_far(from: Point2, to: Point2) -> bool {
    apart(to.x() - from.x(), to.y() - from.y(), to.x(), to.y())
}

/// Whether two points so far from each other are two, by how large their
/// coordinates are.
fn apart(dx: f64, dy: f64, x: f64, y: f64) -> bool {
    dx.hypot(dy) > 1e-12 * (1.0 + x.abs() + y.abs())
}

#[cfg(test)]
#[path = "scale_places_tests.rs"]
mod tests;
