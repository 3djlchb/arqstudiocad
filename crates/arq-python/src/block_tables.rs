//! `CadBlockTable`: how a table made from the drawing's blocks is made (ADR
//! 0069 D9), given to `CadDocument.add_block_table` and read back, as the
//! table is now, with `CadDocument.block_table`.

use std::collections::BTreeMap;

use arq_core::{BlockColumn, BlockField, BlockGrouping, BlockOrder, BlockTable, Costless};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// A column: its field, its heading and its width.
type Column = (String, String, f64);

/// The configuration of a table made from the drawing's blocks.
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadBlockTable(pub BlockTable);

/// The one `named` finds, or a `ValueError`.
fn known<T>(what: &str, name: &str, named: impl Fn(&str) -> Option<T>) -> PyResult<T> {
    named(name).ok_or_else(|| PyValueError::new_err(format!("no {what} named {name:?}")))
}

#[pymethods]
impl CadBlockTable {
    #[new]
    #[allow(clippy::too_many_arguments)]
    #[pyo3(signature = (
        title,
        columns,
        *,
        grouping = "subcategories",
        order = "type",
        blocks = Vec::new(),
        groups = Vec::new(),
        headings = true,
        subtotals = true,
        total = true,
        costless = "apart",
        hidden = Vec::new(),
        added = Vec::new(),
        skipped = Vec::new(),
        picture = 3.0,
        turn = 0,
        labels = BTreeMap::new(),
    ))]
    fn new(
        title: String,
        columns: Vec<Column>,
        grouping: &str,
        order: &str,
        blocks: Vec<String>,
        groups: Vec<String>,
        headings: bool,
        subtotals: bool,
        total: bool,
        costless: &str,
        hidden: Vec<String>,
        added: Vec<String>,
        skipped: Vec<String>,
        picture: f64,
        turn: u8,
        labels: BTreeMap<String, String>,
    ) -> PyResult<Self> {
        let columns = columns
            .into_iter()
            .map(|(field, heading, width)| {
                let field = known("field", &field, BlockField::named)?;
                Ok(BlockColumn::new(field, &heading, width))
            })
            .collect::<PyResult<_>>()?;
        Ok(Self(BlockTable {
            title,
            columns,
            grouping: known("grouping", grouping, BlockGrouping::named)?,
            order: known("order", order, BlockOrder::named)?,
            blocks,
            groups,
            headings,
            subtotals,
            total,
            costless: known("place for the costless", costless, Costless::named)?,
            hidden,
            added,
            skipped,
            picture,
            turn: turn % 4,
            labels,
        }))
    }

    /// What its title says.
    #[getter]
    fn title(&self) -> &str {
        &self.0.title
    }

    /// Its columns: the field by its stable name ("number", "item", "picture",
    /// "code", "type"… or "text1" for one the user writes in), the heading,
    /// and the width in heights of the table's text.
    #[getter]
    fn columns(&self) -> Vec<Column> {
        self.0
            .columns
            .iter()
            .map(|c| (c.field.name(), c.heading.clone(), c.width))
            .collect()
    }

    /// What its rows are grouped by: "subcategories", "category",
    /// "subcategory", "material", "supplier" or "none".
    #[getter]
    fn grouping(&self) -> &'static str {
        self.0.grouping.name()
    }

    /// What a group's rows are in order of: "type", "code", "quantity",
    /// "cost" or "hand".
    #[getter]
    fn order(&self) -> &'static str {
        self.0.order.name()
    }

    /// The blocks in the user's order.
    #[getter]
    fn blocks(&self) -> Vec<String> {
        self.0.blocks.clone()
    }

    /// The groups in the user's order.
    #[getter]
    fn groups(&self) -> Vec<String> {
        self.0.groups.clone()
    }

    /// Whether each group has a heading.
    #[getter]
    fn headings(&self) -> bool {
        self.0.headings
    }

    /// Whether each group has its subtotal.
    #[getter]
    fn subtotals(&self) -> bool {
        self.0.subtotals
    }

    /// Whether it has a total.
    #[getter]
    fn total(&self) -> bool {
        self.0.total
    }

    /// Where the blocks without a cost go: "apart", "with" the others, or
    /// "out".
    #[getter]
    fn costless(&self) -> &'static str {
        self.0.costless.name()
    }

    /// The blocks taken out.
    #[getter]
    fn hidden(&self) -> Vec<String> {
        self.0.hidden.clone()
    }

    /// The blocks shown though the drawing places none.
    #[getter]
    fn added(&self) -> Vec<String> {
        self.0.added.clone()
    }

    /// The categories taken out.
    #[getter]
    fn skipped(&self) -> Vec<String> {
        self.0.skipped.clone()
    }

    /// How high its pictures' rows are, in heights of its text.
    #[getter]
    fn picture(&self) -> f64 {
        self.0.picture
    }

    /// How many quarters of a turn its pictures are turned.
    #[getter]
    fn turn(&self) -> u8 {
        self.0.turn
    }

    /// The words it writes, by what they are for: "subtotal", "total",
    /// "each", "no_cost", "no_category", "no_subcategory", "no_material"
    /// and "no_supplier".
    #[getter]
    fn labels(&self) -> BTreeMap<String, String> {
        self.0.labels.clone()
    }

    fn __repr__(&self) -> String {
        format!(
            "CadBlockTable({:?}, {} columns)",
            self.0.title,
            self.0.columns.len()
        )
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadBlockTable>()
}
