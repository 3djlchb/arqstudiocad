//! The block definitions the own model owns (ADR 0018 D2, stage 2).
//!
//! Of every block that is not a space (the model, or a layout's paper) the
//! model keeps the name, the base point, the description, the units and the
//! flags, by its record's handle: its [`BlockId`], which the references
//! name it by. What lists, describes and places blocks reads it from there.
//!
//! What a definition holds is kept as what a space holds is: its entities
//! of the kinds the model owns are in the model, and the list of all of
//! them, in the order they are drawn, stays in the engine's record, with
//! the data of dynamic blocks, the budget's and external references' paths.
//!
//! A reference to a block that is not there cannot name it: it stays in the
//! engine, and the model remembers it (`OwnModel::lost`) in case a block of
//! that name is made.

use std::collections::BTreeMap;
use std::sync::Arc as Shared;

use acadrust::tables::BlockRecord;
use arq_geometry::Point3;

use crate::blocks::BlockDefinition;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// A block definition's permanent id: its record's handle.
pub(crate) type BlockId = u64;

/// What a block is there for.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum BlockKind {
    /// INSERT can place it.
    Placeable,
    /// What an object is drawn by (`*D…`, `*T…`), or a dynamic block's copy
    /// (`*U…`).
    Anonymous,
    /// An external reference.
    External,
}

/// A block definition.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct OwnedBlock {
    name: Shared<str>,
    /// Its base point; none when the file gives a value that is not finite.
    base: Option<Point3>,
    definition: BlockDefinition,
    kind: BlockKind,
}

impl OwnedBlock {
    /// `record` as the model keeps it; none for a space's.
    pub(crate) fn read(record: &BlockRecord) -> Option<Self> {
        if is_space(record) {
            return None;
        }
        let kind = if record.is_anonymous() {
            BlockKind::Anonymous
        } else if crate::drawing::is_xref(record) {
            BlockKind::External
        } else {
            BlockKind::Placeable
        };
        let base = record.base_point;
        Some(Self {
            name: Shared::from(record.name.as_str()),
            base: Point3::new(base.x, base.y, base.z).ok(),
            definition: BlockDefinition {
                description: record.description.clone(),
                units: record.units,
                scale_uniformly: record.scale_uniformly,
                explodable: record.explodable,
            },
            kind,
        })
    }

    /// Its name, as the block table spells it.
    pub(crate) fn name(&self) -> &str {
        &self.name
    }

    /// Its base point; none when the file gives no finite one.
    pub(crate) fn base(&self) -> Option<Point3> {
        self.base
    }

    /// Its description, units and flags.
    pub(crate) fn definition(&self) -> &BlockDefinition {
        &self.definition
    }

    /// Whether INSERT can place it: not anonymous nor an external reference.
    pub(crate) fn is_placeable(&self) -> bool {
        self.kind == BlockKind::Placeable
    }

    /// Whether it is anonymous (`*U…`, `*D…`, `*T…`).
    pub(crate) fn is_anonymous(&self) -> bool {
        self.kind == BlockKind::Anonymous
    }
}

/// Whether `record` holds a space: the model, or a layout's paper.
fn is_space(record: &BlockRecord) -> bool {
    record.is_model_space() || record.is_paper_space() || record.is_layout()
}

impl Document {
    /// Every block definition, as the engine's table has them now.
    pub(crate) fn blocks_in_engine(&self) -> BTreeMap<BlockId, OwnedBlock> {
        let records = self.cad().block_records.iter();
        records
            .filter_map(|r| Some((r.handle.value(), OwnedBlock::read(r)?)))
            .collect()
    }

    /// The id of the definition named `name`, ignoring case, by the
    /// engine's index; none for a space, or when there is none.
    pub(crate) fn block_in_engine(&self, name: &str) -> Option<BlockId> {
        let record = self.cad().block_records.get(name)?;
        (!is_space(record)).then(|| record.handle.value())
    }

    /// The definition named `name`, ignoring case, whatever it is for.
    pub(crate) fn owned_block(&self, name: &str) -> Option<(BlockId, &OwnedBlock)> {
        let id = self.block_in_engine(name)?;
        Some((id, self.model.blocks.get(&id)?))
    }

    /// The definition named `name`, found ignoring case, if INSERT can
    /// place it.
    pub(crate) fn placeable_block(&self, name: &str) -> DocumentResult<(BlockId, &OwnedBlock)> {
        self.owned_block(name)
            .filter(|(_, b)| b.is_placeable() && b.name().eq_ignore_ascii_case(name))
            .ok_or_else(|| DocumentError::InvalidBlockName(format!("no block named {name:?}")))
    }

    /// Those INSERT can place, in no order that matters.
    pub(crate) fn placeable_blocks(&self) -> impl Iterator<Item = (BlockId, &OwnedBlock)> + '_ {
        let blocks = self.model.blocks.iter().map(|(&id, block)| (id, block));
        blocks.filter(|(_, block)| block.is_placeable())
    }

    /// Writes the engine's present state of the definition named `name`
    /// into the model, made or changed. References that were waiting for a
    /// block of that name find it.
    pub(crate) fn sync_block(&mut self, name: &str) {
        let Some(record) = self.cad().block_records.get(name) else {
            return;
        };
        if let Some(block) = OwnedBlock::read(record) {
            let id = record.handle.value();
            Shared::make_mut(&mut self.model.blocks).insert(id, block);
            self.find_lost();
        }
    }

    /// Takes a definition nothing refers to out of the model.
    pub(crate) fn forget_block(&mut self, id: BlockId) {
        if self.model.blocks.contains_key(&id) {
            Shared::make_mut(&mut self.model.blocks).remove(&id);
        }
    }

    /// Writes the engine's whole table of blocks into the model, when undo
    /// or redo put another in its place: a reference whose block is gone, or
    /// is called otherwise, is read again.
    pub(crate) fn sync_blocks(&mut self) {
        let now = self.blocks_in_engine();
        if *self.model.blocks == now {
            return;
        }
        let same = |id: &BlockId, was: &OwnedBlock| {
            let is = now.get(id);
            is.is_some_and(|is| is.name == was.name)
        };
        let before = &self.model.blocks;
        let other: Vec<BlockId> = before
            .iter()
            .filter(|(id, was)| !same(id, was))
            .map(|(&id, _)| id)
            .collect();
        self.model.blocks = Shared::new(now);
        if !other.is_empty() {
            let of_them: Vec<EntityId> = self
                .owned_inserts()
                .filter(|(_, insert)| other.binary_search(&insert.block()).is_ok())
                .map(|(id, _)| id)
                .collect();
            for id in of_them {
                self.sync_entity(id);
            }
        }
        self.find_lost();
    }

    /// Reads again the references to blocks that were not there.
    fn find_lost(&mut self) {
        if self.model.lost.is_empty() {
            return;
        }
        for id in self.model.lost.clone() {
            self.sync_entity(id);
        }
    }
}

#[cfg(test)]
#[path = "owned_block_tests.rs"]
mod tests;
