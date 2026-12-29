//! The plot style tables a drawing names, when a file of theirs is called
//! something else (ADR 0074 D3).

use acadrust::objects::ObjectType;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::file_name;
use crate::sheets::check_table_name;

/// The table an object of the drawing names, if it is one that does: a
/// layout, Model among them, or a page setup with a name.
fn named(object: &ObjectType) -> Option<&str> {
    match object {
        ObjectType::Layout(layout) => Some(file_name(&layout.plot_style_sheet)),
        ObjectType::PlotSettings(setup) => Some(file_name(&setup.current_style_sheet)),
        _ => None,
    }
}

fn names(object: &ObjectType, table: &str) -> bool {
    named(object).is_some_and(|name| name.to_lowercase() == table.trim().to_lowercase())
}

impl Document {
    /// Whether some layout or page setup names the plot style table `table`,
    /// whatever its capitals.
    pub fn names_plot_styles(&self, table: &str) -> bool {
        !table.trim().is_empty() && self.cad().objects.values().any(|each| names(each, table))
    }

    /// Has every layout and page setup that names the table `old` name `new`,
    /// the same table called something else: the layouts still use their page
    /// setup. Refused when none names it, or for a name that cannot be.
    pub fn rename_plot_styles(&mut self, old: &str, new: &str) -> DocumentResult<()> {
        let new = new.trim();
        check_table_name(new)?;
        if new.is_empty() || !self.names_plot_styles(old) {
            return Err(DocumentError::UnsupportedOperation(format!(
                "nothing names the plot style table {old:?}"
            )));
        }
        self.touch_structure();
        self.note_document();
        for object in self.cad_mut().objects.values_mut() {
            if !names(object, old) {
                continue;
            }
            match object {
                ObjectType::Layout(layout) => {
                    // What the file said of its page, as it was written there.
                    layout.raw_plot_settings_codes = None;
                    new.clone_into(&mut layout.plot_style_sheet);
                }
                ObjectType::PlotSettings(setup) => new.clone_into(&mut setup.current_style_sheet),
                _ => {}
            }
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "plot_style_names_tests.rs"]
mod tests;
