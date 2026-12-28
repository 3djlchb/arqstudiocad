//! The kind of plan of a sheet (ADR 0074 D12, P3): architecture,
//! structures… and how those of it are numbered. Said whole in the drawing,
//! so that whoever opens it numbers the next one alike. Other programs keep it
//! and do not read it.

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::LayoutId;
use crate::sheets::{check_name, taken};

/// How many figures a number may have.
const DIGITS: std::ops::RangeInclusive<u8> = 1..=6;
/// Between its parts, as our record says it. No layout may have it in its
/// name, so no number may start with it.
const BETWEEN: char = ';';

/// A kind of plan.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SheetKind {
    /// How it is called.
    pub name: String,
    /// What the numbers of its sheets start with.
    pub prefix: String,
    /// How many figures they have at least.
    pub digits: u8,
}

impl SheetKind {
    fn read(said: &str) -> Option<Self> {
        let mut parts = said.splitn(3, BETWEEN);
        let digits = parts.next()?.parse().ok()?;
        let prefix = parts.next()?.to_owned();
        let name = parts.next()?.to_owned();
        let kind = Self {
            name,
            prefix,
            digits,
        };
        kind.is_valid().then_some(kind)
    }

    fn said(&self) -> String {
        format!(
            "{}{BETWEEN}{}{BETWEEN}{}",
            self.digits, self.prefix, self.name
        )
    }

    fn is_valid(&self) -> bool {
        let plain = |text: &str| !text.chars().any(char::is_control);
        !self.name.trim().is_empty()
            && plain(&self.name)
            && plain(&self.prefix)
            && !self.prefix.contains(BETWEEN)
            && DIGITS.contains(&self.digits)
    }
}

/// What our record of the layouts calls the kind of the layout `id`.
fn key(id: LayoutId) -> String {
    format!("kind_{id:X}")
}

impl Document {
    /// The kind of plan the sheet `id` is, if one is said.
    pub fn sheet_kind(&self, id: LayoutId) -> Option<SheetKind> {
        self.kept_said(&key(id))
            .and_then(|said| SheetKind::read(&said))
    }

    /// Says which kind of plan the sheet `id` is, or that it is none. An
    /// edit; refused when there is no such layout, or for a kind without a
    /// name or that could not number a layout.
    pub fn set_sheet_kind(&mut self, id: LayoutId, kind: Option<&SheetKind>) -> DocumentResult<()> {
        if self.layout(id).is_none() {
            return Err(DocumentError::LayoutNotFound(id));
        }
        if let Some(kind) = kind.filter(|kind| !kind.is_valid()) {
            let why = format!("{:?} cannot be a kind of plan", kind.name);
            return Err(DocumentError::UnsupportedOperation(why));
        }
        if kind != self.sheet_kind(id).as_ref() {
            self.touch_structure();
            self.note_document();
            self.keep_said(&[(&key(id), kind.map(SheetKind::said))]);
        }
        Ok(())
    }

    /// Renames several layouts at once: each may take the name another one
    /// leaves. Refused, with nothing renamed, when two would be called alike
    /// or a name cannot be.
    pub fn rename_layouts(&mut self, names: &[(LayoutId, String)]) -> DocumentResult<()> {
        for (id, name) in names {
            if self.layout(*id).is_none() {
                return Err(DocumentError::LayoutNotFound(*id));
            }
            // Whether it is taken at the end is seen below.
            check_name(name)?;
        }
        let after: Vec<String> = self
            .layouts()
            .iter()
            .map(|layout| {
                let given = names.iter().rev().find(|(id, _)| *id == layout.id);
                given.map_or(&layout.name, |(_, name)| name).to_lowercase()
            })
            .collect();
        if let Some(twice) = names.iter().find(|(_, name)| {
            let name = name.to_lowercase();
            after.iter().filter(|other| **other == name).count() > 1
        }) {
            return Err(taken(&twice.1));
        }
        // Those that change get out of each other's way first.
        for (id, name) in names {
            if self.layout(*id).is_some_and(|layout| layout.name != *name) {
                let mut aside = format!("~{id:X}");
                while self
                    .layouts()
                    .iter()
                    .any(|l| l.name.eq_ignore_ascii_case(&aside))
                {
                    aside.push('~');
                }
                self.rename_layout(*id, &aside)?;
            }
        }
        for (id, name) in names {
            self.rename_layout(*id, name)?;
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "sheet_kind_tests.rs"]
mod tests;
