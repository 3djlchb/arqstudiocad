//! The block references the own model owns (ADR 0018 D2, stage 2).
//!
//! An INSERT placed in plan is read once into an [`OwnedInsert`]: the block
//! it draws, where, how large and how turned, and the rows and columns of
//! an array (MINSERT). The model keeps it, and what asks for a reference by
//! its id reads it from there. It names its block by the definition's id, so
//! renaming one changes no reference. Its attributes, texts of their own,
//! stay in the engine's record with everything else the model does not own
//! (XDATA, the linetype…), and what it draws is read from what its block
//! holds.
//!
//! One on a tilted plane, with a value that is not finite, or whose block is
//! not there, is not owned: the engine keeps it whole, as any other kind.

use acadrust::entities::Insert;
use acadrust::{EntityType, Handle};
use arq_geometry::{GeometryError, Point2, Point3};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::ocs::{PlanNormal, plan_normal};
use crate::owned_block::BlockId;
use crate::translate::handle;

/// A block reference in plan.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct OwnedInsert {
    /// The definition it draws.
    block: BlockId,
    /// Where it is, in the world.
    point: Point3,
    scale: [f64; 3],
    /// In its own plane, as the reference holds it: a mirrored one turns
    /// the other way.
    rotation: f64,
    normal: PlanNormal,
    columns: u16,
    rows: u16,
    column_spacing: f64,
    row_spacing: f64,
}

impl OwnedInsert {
    /// `insert`, a reference to `block`, as the model keeps it; refused on a
    /// tilted plane and with a value that is not finite.
    pub(crate) fn read(insert: &Insert, block: BlockId) -> DocumentResult<Self> {
        let n = insert.normal;
        let normal = plan_normal(n.x, n.y, n.z).ok_or(DocumentError::NotEditable {
            id: insert.common.handle.value(),
            kind: "INSERT",
        })?;
        let finite = |what: &'static str, value: f64| {
            if value.is_finite() {
                Ok(value)
            } else {
                Err(GeometryError::NonFinite { what })
            }
        };
        let at = insert.insert_point;
        let (x, y, z) = normal.map_point(at.x, at.y, at.z);
        Ok(Self {
            block,
            point: Point3::new(x, y, z)?,
            scale: [
                finite("scale", insert.x_scale())?,
                finite("scale", insert.y_scale())?,
                finite("scale", insert.z_scale())?,
            ],
            rotation: finite("rotation", insert.rotation)?,
            normal,
            columns: insert.column_count,
            rows: insert.row_count,
            column_spacing: finite("spacing", insert.column_spacing)?,
            row_spacing: finite("spacing", insert.row_spacing)?,
        })
    }

    /// The definition it draws.
    pub(crate) fn block(&self) -> BlockId {
        self.block
    }

    /// Where it is in the world's plan: its grip.
    pub(crate) fn plan_point(&self) -> Point2 {
        Point2::new(self.point.x(), self.point.y()).expect("a finite point")
    }

    /// How many copies of its block it places: its rows times its columns.
    pub(crate) fn copies(&self) -> u64 {
        copies(self.rows, self.columns)
    }

    /// What Properties lists of it, with its block's name and its
    /// `attributes` counted.
    pub(crate) fn details(&self, block: &str, attributes: usize) -> Vec<(String, String)> {
        let p = self.point;
        // Shown in its own coordinates, as the reference holds them.
        let (x, y, z) = self.normal.map_point(p.x(), p.y(), p.z());
        insert_details(
            block,
            [x, y, z],
            self.scale,
            self.rotation,
            attributes,
            (self.columns, self.rows),
        )
    }
}

/// How many copies an array of `rows` and `columns` places; a reference
/// with none of either is one.
fn copies(rows: u16, columns: u16) -> u64 {
    u64::from(rows.max(1)) * u64::from(columns.max(1))
}

/// A block reference's details, as Properties lists them.
fn insert_details(
    block: &str,
    at: [f64; 3],
    scale: [f64; 3],
    rotation: f64,
    attributes: usize,
    (columns, rows): (u16, u16),
) -> Vec<(String, String)> {
    let three = |[x, y, z]: [f64; 3]| format!("{x:.6}, {y:.6}, {z:.6}");
    vec![
        ("Block name".to_owned(), block.to_owned()),
        ("Insertion point".to_owned(), three(at)),
        ("Scale".to_owned(), three(scale)),
        (
            "Rotation".to_owned(),
            format!("{:.6}", rotation.to_degrees()),
        ),
        ("Attributes".to_owned(), attributes.to_string()),
        ("Columns".to_owned(), columns.to_string()),
        ("Rows".to_owned(), rows.to_string()),
    ]
}

/// The details of the engine's `insert`, whether the model owns it or not.
pub(crate) fn details_of(insert: &Insert) -> Vec<(String, String)> {
    let at = insert.insert_point;
    insert_details(
        &insert.block_name,
        [at.x, at.y, at.z],
        [insert.x_scale(), insert.y_scale(), insert.z_scale()],
        insert.rotation,
        insert.attributes.len(),
        (insert.column_count, insert.row_count),
    )
}

impl Document {
    /// The block record that the reference `h` draws, and how many copies of it:
    /// from the own model, or from the engine when the model does not own
    /// the reference. `None` for anything else, and without its block.
    pub(crate) fn placed_block(&self, h: Handle) -> Option<(Handle, u64)> {
        if let Some(insert) = self.owned_insert(h.value()) {
            return Some((handle(insert.block()), insert.copies()));
        }
        match self.cad().get_entity(h)? {
            EntityType::Insert(i) => {
                let block = self.cad().block_records.get(&i.block_name)?;
                Some((block.handle, copies(i.row_count, i.column_count)))
            }
            _ => None,
        }
    }
}

#[cfg(test)]
#[path = "owned_insert_tests.rs"]
mod tests;
