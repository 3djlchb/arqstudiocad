//! The drawing's table styles, managed as AutoCAD's Table Style manager does
//! (TABLESTYLE, ADR 0069 D6): listed, made, changed, renamed and deleted, each
//! one undo step. A change makes the tables in the style again.

use std::collections::HashSet;

use acadrust::entities::Table;
use acadrust::objects::{ObjectType, TableStyle};
use acadrust::tables::normalize_name;
use acadrust::{CadDocument, EntityType, Handle};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::validate_name;
use crate::table_block::undrawable;
use crate::table_designs::{Roles, forget_design, rename_base, undress};
use crate::table_dress::{Formats, dress};
use crate::table_edit::TableEdit;
use crate::table_formulas::lifted;
use crate::table_scale::style_of;
use crate::table_style_map::{keep_map, whole};
use crate::table_style_settings::{TableStyleSettings, styled};
use crate::text_list::hang;

/// The variable that names the current table style, with the drawing's other
/// ones: a DWG says it nowhere else, and its header here is the codec's alone.
const CURRENT: &str = "CTABLESTYLE";

/// Reads which table style is the current one of a drawing just read.
pub(crate) fn take_current(cad: &mut CadDocument) {
    let named = cad.drawing_variable(CURRENT).and_then(|current| {
        let mut names = cad.objects.values().filter_map(|object| match object {
            ObjectType::TableStyle(style) => Some(&style.name),
            _ => None,
        });
        names
            .find(|name| name.eq_ignore_ascii_case(current))
            .cloned()
    });
    if let Some(name) = named {
        cad.header.current_table_style_name = name;
    }
}

/// Makes `name` the current table style of the drawing.
pub(crate) fn put_current(cad: &mut CadDocument, name: &str) {
    name.clone_into(&mut cad.header.current_table_style_name);
    cad.set_drawing_variable(CURRENT, name);
}

/// A table style as the manager lists it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TableStyleSummary {
    /// Its name, as the drawing spells it.
    pub name: String,
    /// How many tables are in it, those in blocks included.
    pub uses: usize,
}

/// A table about to change with its style: as it is, and which of its rows
/// follow what they hold.
struct Waiting {
    id: EntityId,
    table: Table,
    free: Vec<bool>,
}

impl Document {
    /// The drawing's table styles, by name ignoring case, each with its uses.
    /// Standard is there though the drawing has none, as those older than
    /// tables.
    pub fn table_style_summaries(&self) -> Vec<TableStyleSummary> {
        let mut found: Vec<TableStyleSummary> = self
            .table_styles()
            .into_iter()
            .map(|name| TableStyleSummary {
                uses: self.tables_in(&name).len(),
                name,
            })
            .collect();
        if found.is_empty() {
            found.push(TableStyleSummary {
                name: TableStyle::STANDARD.to_owned(),
                uses: 0,
            });
        }
        found
    }

    /// The tables in table style `name`.
    fn tables_in(&self, name: &str) -> Vec<EntityId> {
        let Some(style) = self.table_style(name).map(|style| style.handle) else {
            return Vec::new();
        };
        self.cad()
            .entities()
            .filter_map(|e| match e {
                EntityType::Table(t) if t.table_style_handle == Some(style) => {
                    Some(t.common.handle.value())
                }
                _ => None,
            })
            .collect()
    }

    /// A name a new table style may take.
    pub(crate) fn free_table_style_name(&self, name: &str) -> DocumentResult<()> {
        validate_name(name)?;
        let taken = self.table_style(name).is_some()
            || self.table_styles().is_empty() && name.eq_ignore_ascii_case(TableStyle::STANDARD);
        (!taken)
            .then_some(())
            .ok_or_else(|| DocumentError::TableStyleExists(name.to_owned()))
    }

    /// Makes table style `name`, a copy of style `like`, or of the current
    /// one, as `settings` says when given. An edit.
    pub fn create_table_style(
        &mut self,
        name: &str,
        like: Option<&str>,
        settings: Option<&TableStyleSettings>,
    ) -> DocumentResult<()> {
        self.free_table_style_name(name)?;
        let source = self.style_for(like)?;
        let mut style = whole(self.cad(), &source);
        let as_read = TableStyleSettings::of(self.cad(), &style);
        style = styled(self.cad(), &style, settings.unwrap_or(&as_read))?;
        name.clone_into(&mut style.name);
        name.clone_into(&mut style.description);
        // A starting table is its own style's.
        style.modern_cell_style_handle = Handle::NULL;
        if source.handle.is_null() {
            // The drawing's first: Standard comes with it.
            self.add_table_style(source)?;
        }
        let handle = self.add_table_style(style)?;
        keep_map(self.cad_mut(), handle);
        self.note_document();
        Ok(())
    }

    /// Sets table style `name` as `settings` says, and makes again the tables
    /// in it, their rows as high as they then need. The cells in a cell style
    /// it no longer has take their row's; its rows, the data's. An edit.
    pub fn change_table_style(
        &mut self,
        name: &str,
        settings: &TableStyleSettings,
    ) -> DocumentResult<()> {
        let source = self.style_for(Some(name))?;
        let old = whole(self.cad(), &source);
        if TableStyleSettings::of(self.cad(), &old) == *settings {
            return Ok(());
        }
        let new = styled(self.cad(), &old, settings)?;
        let gone: Vec<i32> = old
            .cell_styles()
            .map(|named| named.id)
            .filter(|id| new.cell_style_by_id(*id).is_none())
            .collect();
        let waiting: Vec<Waiting> = self
            .tables_in(&source.name)
            .into_iter()
            .filter_map(|id| self.waiting(id))
            .collect();
        self.touch_structure();
        let handle = if source.handle.is_null() {
            self.add_table_style(new)?
        } else {
            let cad = self.cad_mut();
            if let Some(ObjectType::TableStyle(own)) = cad.objects.get_mut(&source.handle) {
                **own = new;
            }
            source.handle
        };
        keep_map(self.cad_mut(), handle);
        forget_design(self.cad_mut(), handle);
        self.forget_cell_styles(&source.name, &gone);
        for each in waiting {
            self.dress_again(each, &old, &gone)?;
        }
        self.note_document();
        Ok(())
    }

    /// Table `id` as it is before its style changes.
    fn waiting(&self, id: EntityId) -> Option<Waiting> {
        let table = self.table_of_cells(id).ok()?;
        let table = lifted(self.cad(), table).into_owned();
        let free = self.free_rows(&table, self.laid_now(id).as_ref());
        Some(Waiting { id, table, free })
    }

    /// Takes the cell styles `gone` out of the tables in style `name` ours
    /// does not draw.
    fn forget_cell_styles(&mut self, name: &str, gone: &[i32]) {
        if gone.is_empty() {
            return;
        }
        for id in self.tables_in(name) {
            let h = crate::translate::handle(id);
            if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(h)
                && take_ids(table, gone)
            {
                table.common.raw_record = None;
            }
        }
    }

    /// Makes `waiting` again, its style no longer `old`.
    fn dress_again(
        &mut self,
        waiting: Waiting,
        old: &TableStyle,
        gone: &[i32],
    ) -> DocumentResult<()> {
        let Waiting {
            id,
            mut table,
            free,
        } = waiting;
        if Roles::of(style_of(self.cad(), &table)).is_none() {
            undress(&mut table, Some(old));
        }
        take_ids(&mut table, gone);
        let laid = self.laid_now(id);
        let cad = self.cad();
        if laid.is_none() {
            let now = Formats::of(style_of(cad, &table));
            dress(&mut table, &Formats::of(Some(old)), &now);
        }
        hang(cad, None, &mut table);
        if undrawable(cad, &table).is_some() {
            // One ours does not draw keeps its block.
            return Ok(());
        }
        self.settle_rows(&mut table, laid.as_ref(), &free);
        self.put_table(id, table, None)
    }

    /// Gives table `target` the table style of `from`, another one, and shows
    /// the same parts of its design (MATCHPROP). One ours does not draw keeps
    /// its block. Returns whether anything changed.
    pub(crate) fn match_table(&mut self, from: &Table, target: EntityId) -> DocumentResult<bool> {
        let style = style_of(self.cad(), from);
        let shown = Roles::of(style).map(|_| self.design_options(from.common.handle));
        let name = style.map(|style| style.name.clone());
        let Some(name) = name.filter(|_| {
            let grid = self.table_grid(target);
            grid.is_ok_and(|grid| grid.hold.is_none())
        }) else {
            let own = self.table_of_cells(target)?.table_style_handle;
            if own == from.table_style_handle {
                return Ok(false);
            }
            let h = crate::translate::handle(target);
            if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(h) {
                table.table_style_handle = from.table_style_handle;
                table.common.raw_record = None;
            }
            self.sync_entity(target);
            return Ok(true);
        };
        let mut changed = self.edit_table(target, &TableEdit::Style(name))?;
        if let Some(options) = shown {
            changed |= self.show_design(target, options)?;
        }
        Ok(changed)
    }

    /// Renames table style `old` to `new`; only the case may change, too.
    /// Standard is refused. An edit.
    pub fn rename_table_style(&mut self, old: &str, new: &str) -> DocumentResult<()> {
        let style = self.style_for(Some(old))?;
        validate_name(new)?;
        if style.name == new {
            return Ok(());
        }
        if style.name.eq_ignore_ascii_case(TableStyle::STANDARD) {
            return Err(DocumentError::ProtectedTableStyle(style.name));
        }
        if normalize_name(new) != normalize_name(&style.name) {
            self.free_table_style_name(new)?;
        }
        self.touch_structure();
        let current = self.current_table_style() == style.name;
        let cad = self.cad_mut();
        if let Some(ObjectType::TableStyle(own)) = cad.objects.get_mut(&style.handle) {
            new.clone_into(&mut own.name);
            own.raw_dxf_codes = None;
        }
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&style.owner_handle) {
            for (name, handle) in &mut entries.entries {
                if *handle == style.handle {
                    new.clone_into(name);
                }
            }
        }
        if current {
            put_current(cad, new);
        }
        rename_base(cad, &style.name, new);
        self.note_document();
        Ok(())
    }

    /// Deletes table style `name`: Standard, the current one and one some
    /// table is in are refused. An edit.
    pub fn delete_table_style(&mut self, name: &str) -> DocumentResult<()> {
        let style = self.style_for(Some(name))?;
        if style.name.eq_ignore_ascii_case(TableStyle::STANDARD)
            || style.name == self.current_table_style()
        {
            return Err(DocumentError::ProtectedTableStyle(style.name));
        }
        if !self.tables_in(&style.name).is_empty() {
            return Err(DocumentError::TableStyleInUse(style.name));
        }
        self.touch_structure();
        let cad = self.cad_mut();
        // With what it owns, and what that owns.
        let mut gone: HashSet<Handle> = HashSet::from([style.handle]);
        gone.extend(cad.extension_dictionary_handle(style.handle));
        loop {
            let owned = |h: &Handle| cad.object_owner(*h).is_some_and(|o| gone.contains(&o));
            let more: Vec<Handle> = cad
                .objects
                .keys()
                .copied()
                .filter(|h| !gone.contains(h) && owned(h))
                .collect();
            if more.is_empty() {
                break;
            }
            gone.extend(more);
        }
        for handle in &gone {
            cad.objects.remove(handle);
        }
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&style.owner_handle) {
            entries
                .entries
                .retain(|(_, handle)| *handle != style.handle);
        }
        self.note_document();
        Ok(())
    }

    /// Whether a table style writes its texts in the text style `handle`, or
    /// draws its borders in that linetype.
    pub(crate) fn in_table_styles(&self, handle: Handle) -> bool {
        let named = |style: &TableStyle| {
            style.cell_styles().any(|named| {
                let own = &named.cell_style;
                own.content_format.text_style == handle
                    || own.borders.iter().any(|grid| grid.line_type == handle)
            })
        };
        let rows = |style: &TableStyle| {
            let own = [
                &style.title_row_style,
                &style.header_row_style,
                &style.data_row_style,
            ];
            own.iter().any(|row| match row.text_style_handle {
                Some(own) => own == handle,
                None => {
                    let known = self.cad().text_styles.get(&row.text_style_name);
                    known.is_some_and(|own| own.handle == handle)
                }
            })
        };
        !handle.is_null()
            && self.cad().objects.values().any(|object| match object {
                ObjectType::TableStyle(style) if style.modern_overrides.is_empty() => rows(style),
                ObjectType::TableStyle(style) => named(style),
                _ => false,
            })
    }
}

/// Takes the cell styles `gone` out of `table`; whether it had any.
fn take_ids(table: &mut Table, gone: &[i32]) -> bool {
    let mut found = false;
    let mut take = |id: &mut i32, instead: i32| {
        if gone.contains(id) {
            (*id, found) = (instead, true);
        }
    };
    for row in &mut table.rows {
        take(&mut row.style_id, 3);
        row.cells.iter_mut().for_each(|c| take(&mut c.style_id, 0));
    }
    let columns = table.columns.iter_mut();
    columns.for_each(|column| take(&mut column.style_id, 0));
    found
}

#[cfg(test)]
#[path = "table_styles_tests.rs"]
mod tests;
