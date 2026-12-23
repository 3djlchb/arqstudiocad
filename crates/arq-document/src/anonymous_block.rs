//! The anonymous block an object is drawn by: a dimension's `*Dn` (ADR 0059
//! D2) and a table's `*Tn` (ADR 0069 D2). Each object has its own, replaced
//! in the same change as the object.

use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};

use crate::document::Document;
use crate::error::DocumentResult;

impl Document {
    /// Object `h`'s own block, emptied, or a new one: its name and handle.
    /// `name` is the block it is drawn by now, empty when it has none. One
    /// another object is drawn by too (a copy) is left to it, and a new one
    /// made, `prefix` and the first free number (`*D7`).
    pub(crate) fn own_anonymous_block(
        &mut self,
        h: Handle,
        name: &str,
        prefix: &str,
    ) -> DocumentResult<(String, Handle)> {
        self.touch_structure();
        if !name.is_empty() && !self.drawn_by_another(h, name) {
            let own = self.cad().block_records.get(name).map(|r| r.name.clone());
            if let Some(own) = own {
                let owner = self.clear_block(&own)?;
                return Ok((own, owner));
            }
        }
        let name = self.free_anonymous_name(prefix);
        let owner = self.add_block_record(&name, Vector3::ZERO)?;
        if let Some(record) = self.cad_mut().block_records.get_mut(&name) {
            record.flags.anonymous = true;
        }
        Ok((name, owner))
    }

    /// Whether an object other than `h`, anywhere in the drawing, is drawn
    /// by block `name`.
    pub(crate) fn drawn_by_another(&self, h: Handle, name: &str) -> bool {
        let cad = self.cad();
        cad.entities().any(|e| {
            let block = match e {
                EntityType::Dimension(d) => d.base().block_name.as_str(),
                EntityType::Insert(i) => i.block_name.as_str(),
                EntityType::Table(t) => {
                    crate::tables::block_record(cad, t).map_or("", |r| r.name.as_str())
                }
                _ => return false,
            };
            block.eq_ignore_ascii_case(name) && e.as_entity().handle() != h
        })
    }

    /// The first `prefix` and number no block of the drawing is called.
    fn free_anonymous_name(&self, prefix: &str) -> String {
        let used = self
            .cad()
            .block_records
            .iter()
            .filter_map(|r| {
                let (head, number) = r.name.split_at_checked(prefix.len())?;
                head.eq_ignore_ascii_case(prefix)
                    .then(|| number.parse::<u64>().ok())?
            })
            .max()
            .unwrap_or(0);
        format!("{prefix}{}", used + 1)
    }
}
