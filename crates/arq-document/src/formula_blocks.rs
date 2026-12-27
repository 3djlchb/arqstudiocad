//! The drawing's blocks in the formulas of its tables (ADR 0069 D10): a cell
//! that draws one, what is known of it and how many there are.

use std::cell::OnceCell;
use std::collections::HashMap;

use crate::block_data::BlockData;
use crate::block_table::BlockField;
use crate::document::Document;
use crate::formula_functions::Args;
use crate::formula_value::{Calculation, Given, Look, Value, Wrong, text};

/// What the names of the functions of blocks begin with.
pub(crate) const PREFIX: &str = "BLOCK";

/// A block as a formula knows it.
#[derive(Clone, Debug, PartialEq)]
pub struct KnownBlock {
    /// Its name, as the drawing spells it.
    pub name: String,
    /// What is known of it.
    pub data: BlockData,
    /// How many the drawing has.
    pub count: u64,
}

/// The blocks formulas can name, found once one does.
pub(crate) struct Blocks<'a> {
    doc: &'a Document,
    known: OnceCell<HashMap<String, KnownBlock>>,
}

fn folded(name: &str) -> String {
    name.trim().to_ascii_lowercase()
}

impl<'a> Blocks<'a> {
    /// Those of `doc`.
    pub(crate) fn of(doc: &'a Document) -> Self {
        Self {
            doc,
            known: OnceCell::new(),
        }
    }

    /// `blocks`, and none of `doc`.
    pub(crate) fn only(doc: &'a Document, blocks: &[KnownBlock]) -> Self {
        let known = blocks.iter().map(|b| (folded(&b.name), b.clone()));
        Self {
            doc,
            known: OnceCell::from(known.collect::<HashMap<_, _>>()),
        }
    }

    fn named(&self, name: &str) -> Result<&KnownBlock, Wrong> {
        let known = self.known.get_or_init(|| {
            let mut data = self.doc.blocks_data();
            let counts = self.doc.block_quantities();
            let names = self.doc.block_names().into_iter();
            names
                .map(|name| {
                    let known = KnownBlock {
                        data: data.remove(&name).unwrap_or_default(),
                        count: counts.get(&name).copied().unwrap_or(0),
                        name,
                    };
                    (folded(&known.name), known)
                })
                .collect()
        });
        known.get(&folded(name)).ok_or(Wrong)
    }
}

/// The block the first value of `args` is, or names.
fn own<'a>(args: &'a Args<'_>) -> Result<&'a KnownBlock, Wrong> {
    match args.value(0)? {
        Value::Block(name) | Value::Text(name) => args.context.blocks.named(&name),
        _ => Err(Wrong),
    }
}

/// BLOCK: the block itself, drawn in its cell.
pub(crate) fn block(args: &Args<'_>) -> Given {
    Ok(Value::Block(own(args)?.name.as_str().into()))
}

/// BLOCK.COUNT: how many the drawing has.
pub(crate) fn count(args: &Args<'_>) -> Given {
    Ok(Value::from(own(args)?.count as f64))
}

/// BLOCK.DATA: what is known of it, empty when nothing is.
pub(crate) fn datum(args: &Args<'_>) -> Given {
    let block = own(args)?;
    let data = &block.data;
    let field = args.context.says.field(&args.text(1)?).ok_or(Wrong)?;
    text(match field {
        BlockField::Name => &block.name,
        BlockField::Code => data.code.trim(),
        BlockField::Type => data.kind.trim(),
        BlockField::Category => data.category.trim(),
        BlockField::Subcategory => data.subcategory.trim(),
        BlockField::Model => data.model.trim(),
        BlockField::Material => data.material.trim(),
        BlockField::Supplier => data.supplier.trim(),
        BlockField::Cost => {
            let Some(cost) = &data.cost else {
                return text("");
            };
            let amount = cost.units as f64 / 10_f64.powi(i32::from(cost.decimals));
            return Ok(Value::Number(amount, Look::Cents));
        }
        _ => return Err(Wrong),
    })
}

impl Calculation {
    /// What `word` calls of a block, in the user's language or as a drawing
    /// keeps it.
    fn field(&self, word: &str) -> Option<BlockField> {
        let plain = |text: &str| -> String {
            let letters = text.trim().chars().flat_map(char::to_lowercase);
            letters.map(crate::block_table::unaccented).collect()
        };
        let word = plain(word);
        let mut own = self.data.iter();
        let kept = own.find(|(said, _)| plain(said) == word);
        BlockField::named(kept.map_or(word.as_str(), |(_, name)| name))
    }
}

#[cfg(test)]
#[path = "formula_blocks_tests.rs"]
mod tests;
