//! Named views (ADR 0051): views of model space saved under a name in
//! the drawing's VIEW table, as AutoCAD keeps them, so they travel with
//! the file and AutoCAD's own named views show here.
//!
//! A named view keeps what the kept view keeps (ADR 0030 D2): where it is
//! seen from, its center and how much it shows, high and wide. Saving,
//! renaming and deleting one are edits, as in AutoCAD: each is an undo
//! step and leaves the drawing modified. The VIEW table's other entries,
//! paper space's views, are kept as they are and not listed.

use acadrust::tables::View as CodecView;
use arq_geometry::{GeometryError, Vector3};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::kept_view::KeptView;
use crate::layers::validate_name;

/// A view of model space saved under a name.
#[derive(Clone, Debug, PartialEq)]
pub struct NamedView {
    /// Its name, as the drawing spells it.
    pub name: String,
    /// Where it is seen from and what it shows, as the kept view holds it.
    pub view: KeptView,
    /// How many model units it shows, left to right.
    pub width: f64,
}

impl Document {
    /// The named views of model space, by name, ignoring case.
    pub fn named_views(&self) -> Vec<NamedView> {
        let mut views: Vec<NamedView> = self
            .cad()
            .views
            .iter()
            .filter(|v| !v.paper_space)
            .map(named)
            .collect();
        views.sort_by_key(|v| v.name.to_lowercase());
        views
    }

    /// The named view of model space called `name`, ignoring case.
    pub fn named_view(&self, name: &str) -> Option<NamedView> {
        self.cad()
            .views
            .get(name)
            .filter(|v| !v.paper_space)
            .map(named)
    }

    /// Saves the view seen from `direction`, without a turn, its middle at
    /// `center` on the view's plane (across and up, from the origin),
    /// `height` model units high and `width` wide, under `name`; a view of
    /// that name is redefined, as AutoCAD's `-VIEW` Save does. An edit.
    pub fn save_named_view(
        &mut self,
        name: &str,
        direction: [f64; 3],
        center: (f64, f64),
        height: f64,
        width: f64,
    ) -> DocumentResult<()> {
        if validate_name(name).is_err() {
            return Err(DocumentError::InvalidViewName(name.to_owned()));
        }
        let [x, y, z] = direction;
        Vector3::new(x, y, z)?.normalized()?;
        if !(center.0.is_finite() && center.1.is_finite()) {
            return Err(GeometryError::NonFinite {
                what: "view center",
            }
            .into());
        }
        for (size, what) in [(height, "view height"), (width, "view width")] {
            if !(size.is_finite() && size > 0.0) {
                return Err(GeometryError::NegativeOrNonFinite { what }.into());
            }
        }
        if self.cad().views.get(name).is_some_and(|v| v.paper_space) {
            return Err(DocumentError::ViewExists(name.to_owned()));
        }
        self.touch_structure();
        let fresh = !self.cad().views.contains(name);
        if fresh {
            let mut view = CodecView::new(name);
            view.handle = self.cad_mut().allocate_handle();
            self.cad_mut()
                .views
                .add(view)
                .map_err(|e| DocumentError::Codec(e.to_string()))?;
        }
        if let Some(view) = self.cad_mut().views.get_mut(name) {
            view.direction = acadrust::types::Vector3::new(x, y, z);
            // The view's plane through the origin: its center is then the
            // view's own across and up, as the kept view's.
            view.target = acadrust::types::Vector3::new(0.0, 0.0, 0.0);
            view.center = acadrust::types::Vector3::new(center.0, center.1, 0.0);
            view.height = height;
            view.width = width;
            view.twist_angle = 0.0;
            view.perspective = false;
        }
        self.note_document();
        Ok(())
    }

    /// Renames the named view `old` to `new`; changing only the case of
    /// its name is allowed. An edit.
    pub fn rename_named_view(&mut self, old: &str, new: &str) -> DocumentResult<()> {
        let Some(view) = self.named_view(old) else {
            return Err(DocumentError::ViewNotFound(old.to_owned()));
        };
        if validate_name(new).is_err() {
            return Err(DocumentError::InvalidViewName(new.to_owned()));
        }
        if view.name == new {
            return Ok(());
        }
        let same = view.name.to_lowercase() == new.to_lowercase();
        if !same && self.cad().views.contains(new) {
            return Err(DocumentError::ViewExists(new.to_owned()));
        }
        self.touch_structure();
        self.cad_mut()
            .views
            .rename(&view.name, new)
            .map_err(|e| DocumentError::Codec(e.to_string()))?;
        self.note_document();
        Ok(())
    }

    /// Deletes the named view `name`. An edit.
    pub fn delete_named_view(&mut self, name: &str) -> DocumentResult<()> {
        if self.named_view(name).is_none() {
            return Err(DocumentError::ViewNotFound(name.to_owned()));
        }
        self.touch_structure();
        self.cad_mut().views.remove(name);
        self.note_document();
        Ok(())
    }
}

fn named(view: &CodecView) -> NamedView {
    let (d, t, c) = (view.direction, view.target, view.center);
    NamedView {
        name: view.name.clone(),
        view: KeptView {
            direction: [d.x, d.y, d.z],
            target: [t.x, t.y, t.z],
            twist: view.twist_angle,
            center: (c.x, c.y),
            height: view.height,
        },
        width: view.width,
    }
}

#[cfg(test)]
#[path = "named_views_tests.rs"]
mod tests;
