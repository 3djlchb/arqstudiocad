//! Making and placing blocks (ADR 0023 D2): BLOCK turns entities into a new
//! block definition and puts a reference to it where they were; INSERT
//! places a reference to a block, its attributes taking their default
//! values. The Blocks palette reads what it shows of each block here
//! (ADR 0025).

use std::cell::RefCell;
use std::collections::{HashMap, HashSet};

use acadrust::entities::{AttributeEntity, Insert};
use acadrust::tables::{BlockRecord, TableEntry};
use acadrust::types::{Transform, Vector3};
use acadrust::xdata::XDataValue;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::Point2;

use crate::block_editor::block_of;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::translate::handle;

/// A block as the Blocks palette describes it (ADR 0025 D1).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BlockInfo {
    /// Its name, spelled as the block table spells it.
    pub name: String,
    /// Its description; empty when it has none.
    pub description: String,
    /// Its insertion units, as DWG's INSUNITS code: 0 unitless, 1 inches,
    /// 2 feet, 4 millimeters, 5 centimeters, 6 meters…
    pub units: i16,
    /// The attribute definitions it holds, constant ones included.
    pub attributes: usize,
    /// Whether it is a dynamic block (ADR 0023 D3a).
    pub dynamic: bool,
    /// A dynamic block's parameters the user sees, by name, in the file's
    /// order; empty for a static block or when the engine cannot read them.
    pub parameters: Vec<String>,
    /// Whether its references may be exploded (ADR 0023 D2a).
    pub explodable: bool,
    /// Whether its references must be scaled the same in X and Y.
    pub scale_uniformly: bool,
}

/// Where a block's references are (SELECTBLOCK, ADR 0025 step 8d).
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct BlockReferences {
    /// Those in the current space that can be selected, in the order drawn.
    pub shown: Vec<EntityId>,
    /// Those in the current space that draw nothing: on an off or frozen
    /// layer.
    pub hidden: usize,
    /// Those inside other blocks, which are selected as a whole.
    pub nested: usize,
    /// Those in the other spaces: the model, or a layout's paper.
    pub elsewhere: usize,
}

/// What BLOCK does with the objects it makes a block from (ADR 0023 D2a):
/// leaves them as they are, replaces them by a reference to the block at
/// its base point, or deletes them.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BlockObjects {
    /// The objects stay as they are.
    Retain,
    /// A reference to the block takes their place.
    Convert,
    /// The objects are deleted.
    Delete,
}

/// What a block's record holds besides its contents (ADR 0023 D2a): its
/// description, insertion units (DWG's INSUNITS code) and two flags.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BlockDefinition {
    /// Its description; empty for none.
    pub description: String,
    /// Its insertion units, as DWG's INSUNITS code (0 unitless).
    pub units: i16,
    /// Whether its references must be scaled the same in X and Y.
    pub scale_uniformly: bool,
    /// Whether its references may be exploded.
    pub explodable: bool,
}

impl Default for BlockDefinition {
    /// No description, unitless, scaled freely, explodable: what BLOCK
    /// made before the Block Definition dialog.
    fn default() -> Self {
        Self {
            description: String::new(),
            units: 0,
            scale_uniformly: false,
            explodable: true,
        }
    }
}

/// Characters a DWG block name cannot hold.
const FORBIDDEN: &[char] = &[
    '<', '>', '/', '\\', '"', ':', ';', '?', '*', '|', ',', '=', '`',
];

/// The block each reference of a drawing stands for. Every block is looked
/// up once: in a drawing not read from a DWG the codec goes over all its
/// entities to tell whether a block draws a dynamic one, and there may be
/// thousands of references.
pub(crate) struct Definitions<'a> {
    cad: &'a CadDocument,
    /// The copies the codec cannot link (`Document::anonymous_copies`).
    copies: HashMap<Handle, Handle>,
    /// The blocks looked up so far.
    known: RefCell<HashMap<Handle, Handle>>,
}

impl Definitions<'_> {
    /// The block record reference `insert` stands for: its block's, or the
    /// dynamic block's when it draws through an anonymous copy (`*U…`).
    pub(crate) fn of(&self, insert: Handle) -> Option<Handle> {
        // The reference's own link to its dynamic block, else the anonymous
        // block's (AcadRust reads both kinds of file).
        let block = self.cad.dynamic_definition_for_insert(insert)?;
        let mut known = self.known.borrow_mut();
        Some(*known.entry(block).or_insert_with(|| {
            let linked = self.cad.dynamic_block_definition(block).unwrap_or(block);
            self.copies.get(&linked).copied().unwrap_or(linked)
        }))
    }
}

impl Document {
    /// The blocks INSERT can place, sorted ignoring case: not anonymous
    /// (`*U…`, `*D…`), not a layout, not an external reference.
    pub fn block_names(&self) -> Vec<String> {
        let mut names: Vec<String> = self
            .cad()
            .block_records
            .iter()
            .filter(|b| !b.is_anonymous() && !b.is_layout() && !crate::drawing::is_xref(b))
            .filter(|b| !b.is_model_space() && !b.is_paper_space())
            .map(|b| b.name.clone())
            .collect();
        names.sort_by_key(|n| n.to_lowercase());
        names
    }

    /// What the Blocks palette shows of block `name`, found ignoring case;
    /// `None` unless INSERT can place it (see `block_names`).
    pub fn block_info(&self, name: &str) -> Option<BlockInfo> {
        if !self
            .block_names()
            .iter()
            .any(|n| n.eq_ignore_ascii_case(name))
        {
            return None;
        }
        let record = self.cad().block_records.get(name)?;
        let attributes = self
            .cad()
            .entities_in_block(&record.name)
            .filter(|e| matches!(e, EntityType::AttributeDefinition(_)))
            .count();
        let dynamic = self.is_dynamic_block(&record.name);
        let mut parameters: Vec<String> = Vec::new();
        if dynamic {
            let shown = self
                .cad()
                .dynamic_block_properties(record.handle(), None)
                .unwrap_or_default()
                .into_iter()
                .filter(|p| p.show && !p.name.is_empty());
            for property in shown {
                if !parameters.contains(&property.name) {
                    parameters.push(property.name);
                }
            }
        }
        Some(BlockInfo {
            name: record.name.clone(),
            description: record.description.clone(),
            units: record.units,
            attributes,
            dynamic,
            parameters,
            explodable: record.explodable,
            scale_uniformly: record.scale_uniformly,
        })
    }

    /// How many references each block has anywhere in the drawing: model
    /// and paper space, and inside other blocks. A dynamic block's
    /// references are drawn through anonymous copies (`*U…`); they count
    /// for the dynamic block. Blocks without references are left out.
    pub fn block_references(&self) -> HashMap<String, usize> {
        let cad = self.cad();
        let names: HashMap<Handle, &str> = cad
            .block_records
            .iter()
            .map(|b| (b.handle(), b.name.as_str()))
            .collect();
        let definitions = self.definitions();
        let mut counts = HashMap::new();
        for e in cad.entities() {
            if let EntityType::Insert(insert) = e {
                let definition = definitions.of(insert.common.handle);
                if let Some(name) = definition.and_then(|h| names.get(&h)) {
                    *counts.entry((*name).to_owned()).or_insert(0) += 1;
                }
            }
        }
        counts
    }

    /// What tells the block each reference stands for (`Definitions::of`).
    pub(crate) fn definitions(&self) -> Definitions<'_> {
        Definitions {
            cad: self.cad(),
            copies: self.anonymous_copies(),
            known: RefCell::default(),
        }
    }

    /// Anonymous copies (`*U…`) of a dynamic block that lost their link to
    /// it, by the block they copy (ADR 0025 step 8d, maintainer
    /// 2026-10-26). An application that drops dynamic-block data when it
    /// saves keeps the copies its references draw, and AutoCAD's extended
    /// data on them: a copy is linked when its true name
    /// (`AcDbDynamicBlockTrueName`) names a block INSERT can place, or when
    /// exactly one such block has the same edit tag (`AcDbBlockRepETag`)
    /// and draws the same.
    fn anonymous_copies(&self) -> HashMap<Handle, Handle> {
        let cad = self.cad();
        // Read from each record: the codec's inventory would go over the whole
        // drawing, and tables made from the blocks count them in each change.
        let marks = |record: Handle, application: &str| {
            let xdata = cad.object_xdata(record)?;
            let mut records = xdata.records().iter().rev();
            Some(&records.find(|r| r.application_name == application)?.values)
        };
        let true_name = |record: Handle| {
            let values = marks(record, "AcDbDynamicBlockTrueName")?;
            values.iter().find_map(|v| match v {
                XDataValue::String(s) => Some(s),
                _ => None,
            })
        };
        let tag = |record: Handle| marks(record, "AcDbBlockRepETag");
        let named: Vec<(String, Handle)> = self
            .block_names()
            .into_iter()
            .filter_map(|n| cad.block_records.get(&n).map(|r| (n.clone(), r.handle())))
            .collect();
        let mut copies = HashMap::new();
        // Only anonymous ones: a named block is never another's copy. Those
        // the codec links are mapped before these (`Definitions::of`).
        for record in cad.block_records.iter().filter(|b| b.is_anonymous()) {
            let h = record.handle();
            let by_name = true_name(h)
                .and_then(|t| named.iter().find(|(n, _)| n.eq_ignore_ascii_case(t)))
                .map(|(_, d)| *d);
            let by_contents = || {
                let own = tag(h)?;
                let drawn = self.contents_drawing(&record.name);
                let mut same = named
                    .iter()
                    .filter(|(n, d)| tag(*d) == Some(own) && self.contents_drawing(n) == drawn);
                let first = same.next()?.1;
                same.next().is_none().then_some(first)
            };
            if let Some(definition) = by_name.or_else(by_contents) {
                copies.insert(h, definition);
            }
        }
        copies
    }

    /// Where block `name`'s references are, found ignoring case, for
    /// SELECTBLOCK (ADR 0025 step 8d): those placed in the current space that
    /// can be selected, and how many cannot. A dynamic block's anonymous
    /// references count for it, as in `block_references`.
    pub fn find_block_references(&self, name: &str) -> DocumentResult<BlockReferences> {
        let cad = self.cad();
        let block = self
            .block_names()
            .into_iter()
            .find(|n| n.eq_ignore_ascii_case(name))
            .and_then(|n| cad.block_records.get(&n))
            .ok_or_else(|| DocumentError::InvalidBlockName(format!("no block named {name:?}")))?
            .handle();
        let definitions = self.definitions();
        let mut found = BlockReferences::default();
        let mut placed: HashSet<Handle> = HashSet::new();
        // The current space first, in the order drawn, as a window selects.
        for e in self.entities_in(self.current_space()) {
            let h = e.as_entity().handle();
            if !matches!(e, EntityType::Insert(_)) || definitions.of(h) != Some(block) {
                continue;
            }
            placed.insert(h);
            // Selectable as a click finds it: when it draws something.
            if self.drawing(h.value()).is_some_and(|d| !d.is_empty()) {
                found.shown.push(h.value());
            } else {
                found.hidden += 1;
            }
        }
        for e in cad.entities() {
            let EntityType::Insert(insert) = e else {
                continue;
            };
            let h = insert.common.handle;
            if placed.contains(&h) || definitions.of(h) != Some(block) {
                continue;
            }
            let owner = cad
                .block_records
                .iter()
                .find(|b| b.handle() == insert.common.owner_handle);
            let space = |b: &acadrust::tables::BlockRecord| {
                b.is_model_space() || b.is_layout() || b.is_paper_space()
            };
            if owner.is_some_and(space) {
                found.elsewhere += 1;
            } else {
                found.nested += 1;
            }
        }
        Ok(found)
    }

    /// Makes block `name` from `ids` with its base point at `base`, and
    /// replaces them with a reference to it at `base` on the current layer,
    /// as AutoCAD's BLOCK does by default; returns the reference's id. The
    /// entities keep their coordinates, layers and properties inside the
    /// block.
    pub fn create_block(
        &mut self,
        name: &str,
        base: Point2,
        ids: &[EntityId],
    ) -> DocumentResult<EntityId> {
        let placed = self.define_block(
            name,
            base,
            ids,
            BlockObjects::Convert,
            &BlockDefinition::default(),
            false,
        )?;
        placed.ok_or_else(|| DocumentError::UnsupportedOperation("no reference placed".to_owned()))
    }

    /// Makes block `name` from `ids`, based at `base`, with `definition`'s
    /// description, units and flags, and does with the objects what
    /// `objects` says (BLOCK's dialog, ADR 0023 D2a). With `redefine`, block
    /// `name` exists and its contents, base point and record are replaced,
    /// every reference redrawn; a dynamic block, or one that would hold
    /// itself, is refused. Returns the reference placed by Convert.
    pub fn define_block(
        &mut self,
        name: &str,
        base: Point2,
        ids: &[EntityId],
        objects: BlockObjects,
        definition: &BlockDefinition,
        redefine: bool,
    ) -> DocumentResult<Option<EntityId>> {
        // In drawing order, each once.
        let chosen: Vec<EntityId> = self
            .entities_of(self.current_space())
            .iter()
            .map(|e| e.id())
            .filter(|id| ids.contains(id))
            .collect();
        if chosen.is_empty() || ids.iter().any(|id| !chosen.contains(id)) {
            let missing = ids.iter().find(|id| !chosen.contains(id));
            return Err(match missing {
                Some(&id) => DocumentError::EntityNotFound(id),
                None => DocumentError::InvalidBlockName("a block needs objects".to_owned()),
            });
        }
        let point = Vector3::new(base.x(), base.y(), 0.0);
        let block = if redefine {
            let block = self.editable_block(name)?;
            let contents: Vec<EntityType> = chosen
                .iter()
                .filter_map(|&id| self.cad().get_entity(handle(id)).cloned())
                .collect();
            if self
                .blocks_used(&contents)
                .iter()
                .any(|n| n.eq_ignore_ascii_case(&block))
            {
                return Err(DocumentError::InvalidBlockName(format!(
                    "block {block} cannot hold itself"
                )));
            }
            self.touch_structure();
            self.clear_block(&block)?;
            block
        } else {
            // A name in use is refused by the block table itself ("… exists").
            check_block_name(name)?;
            self.touch_structure();
            self.add_block_record(name, point)?;
            name.to_owned()
        };
        let owner = {
            let record = self
                .cad_mut()
                .block_records
                .get_mut(&block)
                .ok_or_else(|| {
                    DocumentError::InvalidBlockName(format!("no block named {block:?}"))
                })?;
            record.base_point = point;
            record.description = definition.description.clone();
            record.units = definition.units;
            record.scale_uniformly = definition.scale_uniformly;
            record.explodable = definition.explodable;
            record.handle()
        };
        let mut copies = Vec::with_capacity(chosen.len());
        for &id in &chosen {
            copies.push((id, self.clone_entity(id, owner)?));
        }
        self.associate_copies(&copies);
        if objects != BlockObjects::Retain {
            for &id in &chosen {
                self.delete_entity(id)?;
            }
        }
        if redefine {
            self.redraw_references(&block);
        }
        match objects {
            BlockObjects::Convert => self.insert_block(&block, base, 1.0, 0.0).map(Some),
            BlockObjects::Retain | BlockObjects::Delete => Ok(None),
        }
    }

    /// Renames block `name`, found ignoring case, to `new_name`; every
    /// reference follows, in model and paper space and inside other blocks
    /// (RENAME, ADR 0025 step 8c). Changing only the case is allowed. A
    /// name in use, a dynamic block, or one INSERT cannot place is refused.
    /// Returns the old name as the drawing spelled it.
    pub fn rename_block(&mut self, name: &str, new_name: &str) -> DocumentResult<String> {
        let block = self.editable_block(name)?;
        check_block_name(new_name)?;
        if block == new_name {
            return Ok(block);
        }
        if !block.eq_ignore_ascii_case(new_name) && self.cad().block_records.contains(new_name) {
            return Err(DocumentError::InvalidBlockName(format!(
                "a block named {new_name:?} exists"
            )));
        }
        let references: Vec<Handle> = self
            .cad()
            .entities()
            .filter(|e| block_of(e).is_some_and(|b| b.eq_ignore_ascii_case(&block)))
            .map(|e| e.as_entity().handle())
            .collect();
        self.touch_structure();
        self.cad_mut()
            .block_records
            .rename(&block, new_name)
            .map_err(|e| DocumentError::InvalidBlockName(e.to_string()))?;
        for h in references {
            if let Some(EntityType::Insert(insert)) = self.cad_mut().get_entity_mut(h) {
                insert.block_name = new_name.to_owned();
            }
            self.sync_entity(h.value());
        }
        self.rename_in_block_tables(&block, new_name);
        self.rename_in_formulas(&block, new_name);
        Ok(block)
    }

    /// Places block `name` at `point`, scaled by `scale` and turned
    /// `rotation` radians, on the current layer; its attributes take their
    /// definitions' default values. Returns the reference's id.
    pub fn insert_block(
        &mut self,
        name: &str,
        point: Point2,
        scale: f64,
        rotation: f64,
    ) -> DocumentResult<EntityId> {
        if !(scale.is_finite() && scale > 0.0) {
            return Err(DocumentError::InvalidBlockName(
                "a block's scale must be a finite number greater than zero".to_owned(),
            ));
        }
        if !rotation.is_finite() {
            return Err(DocumentError::InvalidBlockName(
                "a block's rotation must be a finite number".to_owned(),
            ));
        }
        let record = self
            .cad()
            .block_records
            .get(name)
            .filter(|_| {
                self.block_names()
                    .iter()
                    .any(|n| n.eq_ignore_ascii_case(name))
            })
            .ok_or_else(|| DocumentError::InvalidBlockName(format!("no block named {name:?}")))?;
        let block = record.name.clone();
        let base = record.base_point;
        let at = Vector3::new(point.x(), point.y(), 0.0);
        let mut insert = Insert::new(block.clone(), at);
        insert.set_x_scale(scale);
        insert.set_y_scale(scale);
        insert.set_z_scale(scale);
        insert.rotation = rotation;
        insert.common.layer = self.current_layer_uncounted().name().to_owned();
        // Attributes from the definition, placed as the reference places
        // the block's contents.
        let placed = Transform::from_translation(Vector3::new(-base.x, -base.y, -base.z))
            .then(&Transform::from_scaling(Vector3::new(scale, scale, scale)))
            .then(&Transform::from_rotation(
                Vector3::new(0.0, 0.0, 1.0),
                rotation,
            ))
            .then(&Transform::from_translation(at));
        let definitions: Vec<_> = self
            .cad()
            .entities_in_block(&block)
            .filter_map(|e| match e {
                EntityType::AttributeDefinition(d) if !d.flags.constant => Some(d.clone()),
                _ => None,
            })
            .collect();
        for definition in &definitions {
            let mut attribute =
                EntityType::AttributeEntity(AttributeEntity::from_definition(definition, None));
            attribute.apply_transform(&placed);
            if let EntityType::AttributeEntity(mut attribute) = attribute {
                attribute.common.handle = self.cad_mut().allocate_handle();
                insert.attributes.push(attribute);
            }
        }
        let drawn = self.drawn(EntityType::Insert(insert));
        let h = self.place(drawn)?;
        if let Some(EntityType::Insert(insert)) = self.cad_mut().get_entity_mut(h) {
            for attribute in &mut insert.attributes {
                attribute.common.owner_handle = h;
            }
        }
        self.sync_entity(h.value());
        Ok(h.value())
    }

    /// A new, empty block record `name` with its base point at `base`;
    /// returns its handle. The caller has touched the structure.
    pub(crate) fn add_block_record(&mut self, name: &str, base: Vector3) -> DocumentResult<Handle> {
        let mut record = BlockRecord::new(name);
        let h = self.cad_mut().allocate_handle();
        record.set_handle(h);
        record.block_entity_handle = self.cad_mut().allocate_handle();
        record.block_end_handle = self.cad_mut().allocate_handle();
        record.base_point = base;
        self.cad_mut()
            .block_records
            .add(record)
            .map_err(|e| DocumentError::InvalidBlockName(e.to_string()))?;
        Ok(h)
    }

    /// Adds a copy of entity `id` to the block record `owner` (the current
    /// space when it is null); see [`add_copy`](Self::add_copy). Returns the
    /// copy's id.
    pub(crate) fn clone_entity(&mut self, id: EntityId, owner: Handle) -> DocumentResult<EntityId> {
        let copy = self
            .cad()
            .get_entity(handle(id))
            .ok_or(DocumentError::EntityNotFound(id))?
            .clone();
        let table = matches!(copy, EntityType::Table(_));
        let copy = self.add_copy(copy, owner)?;
        if table {
            self.copy_table_records(None, handle(id), handle(copy));
        }
        Ok(copy)
    }

    /// Adds `copy`, an entity of this drawing or another, to the block
    /// record `owner` (the current space when it is null), without the links a
    /// copy cannot share (reactors, an extension dictionary, cached proxy
    /// graphics); a block reference's attributes get handles of their own.
    /// Returns its id.
    pub(crate) fn add_copy(
        &mut self,
        mut copy: EntityType,
        owner: Handle,
    ) -> DocumentResult<EntityId> {
        let common = copy.common_mut();
        common.handle = Handle::NULL;
        common.owner_handle = owner;
        common.raw_record = None;
        common.reactors.clear();
        common.xdictionary_handle = None;
        common.graphic_data = None;
        // A solid's construction history stays with the original.
        match &mut copy {
            EntityType::Solid3D(s) => s.history_handle = None,
            EntityType::Region(r) => r.history_handle = None,
            EntityType::Surface(s) => s.history_handle = None,
            EntityType::Body(b) => b.history_handle = None,
            // Its objects are not copied with it, for all that is known here.
            EntityType::Hatch(h) => crate::hatch_follow::unfollow(h),
            EntityType::Viewport(v) => crate::clipped::unclip(v),
            _ => {}
        }
        if let EntityType::Insert(insert) = &mut copy {
            for attribute in &mut insert.attributes {
                let h = self.cad_mut().allocate_handle();
                let common = &mut attribute.common;
                common.handle = h;
                common.raw_record = None;
                common.reactors.clear();
                common.xdictionary_handle = None;
            }
            insert.seqend_handle = None;
        }
        let h = self.place(copy)?;
        if let Some(EntityType::Insert(insert)) = self.cad_mut().get_entity_mut(h) {
            for attribute in &mut insert.attributes {
                attribute.common.owner_handle = h;
            }
        }
        self.sync_entity(h.value());
        Ok(h.value())
    }
}

/// A block name AutoCAD accepts: not empty, at most 255 characters, no
/// surrounding spaces, none of the characters DWG forbids, not anonymous.
pub(crate) fn check_block_name(name: &str) -> DocumentResult<()> {
    let bad = name.is_empty()
        || name.chars().count() > 255
        || name.trim() != name
        || name.contains(FORBIDDEN)
        || name.starts_with('*');
    if bad {
        return Err(DocumentError::InvalidBlockName(format!(
            "{name:?} is not a valid block name"
        )));
    }
    Ok(())
}

#[cfg(test)]
#[path = "blocks_tests.rs"]
mod tests;
