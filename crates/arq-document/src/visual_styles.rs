//! Each tiled viewport's visual style, kept in its `*Active` entry as
//! AutoCAD keeps it (maintainer, 2026-12-13): the handle of the named
//! VISUALSTYLE object (DXF 348) when the drawing has one by that name, and
//! the older render mode (DXF 281) always, which drawings without those
//! objects are read by. Not an edit, as the view is not.

use acadrust::Handle;
use acadrust::entities::ViewportRenderMode;
use acadrust::objects::ObjectType;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The visual styles a viewport keeps, by the name the application gives
/// them: AutoCAD's VISUALSTYLE object's name and its render mode.
const STYLES: [(&str, &str, ViewportRenderMode); 6] = [
    (
        "2dwireframe",
        "2dWireframe",
        ViewportRenderMode::Wireframe2D,
    ),
    ("wireframe", "Wireframe", ViewportRenderMode::Wireframe3D),
    ("hidden", "Hidden", ViewportRenderMode::HiddenLine),
    ("shaded", "Shaded", ViewportRenderMode::GouraudShaded),
    (
        "shadededges",
        "Shaded with edges",
        ViewportRenderMode::GouraudShadedWithEdges,
    ),
    // No render mode of its own: read back by its object alone.
    ("xray", "X-Ray", ViewportRenderMode::GouraudShaded),
];

impl Document {
    /// The visual style the tiled viewport `viewport` keeps, by the
    /// application's name (`"2dwireframe"`, `"wireframe"`…): its
    /// VISUALSTYLE object's when it names one of them, else its render
    /// mode's; `"2dwireframe"` for any other. `None` when there is no such
    /// viewport.
    pub fn visual_style_of(&self, viewport: u64) -> Option<&'static str> {
        let vport = self.tiled_entry(viewport)?;
        let named = self.visual_style_name(vport.visual_style_handle);
        let by_name = named.and_then(|name| {
            STYLES
                .iter()
                .find(|(_, autocad, _)| autocad.eq_ignore_ascii_case(name))
        });
        let by_mode = || {
            STYLES
                .iter()
                .find(|(_, _, mode)| *mode == vport.render_mode)
        };
        Some(by_name.or_else(by_mode).map_or(STYLES[0].0, |s| s.0))
    }

    /// Keeps `style` (one of the application's names) in the tiled
    /// viewport `viewport`: its render mode, and the drawing's VISUALSTYLE
    /// object of that name when it has one (else none). Not an edit.
    /// Returns whether anything changed; refused for an unknown style or
    /// viewport.
    pub fn set_visual_style_of(&mut self, viewport: u64, style: &str) -> DocumentResult<bool> {
        let (_, autocad, mode) = *STYLES
            .iter()
            .find(|(name, _, _)| *name == style)
            .ok_or_else(|| {
                DocumentError::UnsupportedOperation(format!("unknown visual style {style:?}"))
            })?;
        let handle = self.visual_style_handle(autocad).unwrap_or(Handle::NULL);
        let vport = self
            .tiled_entry_mut(viewport)
            .ok_or(DocumentError::ViewportNotFound(viewport))?;
        let changed = vport.render_mode != mode || vport.visual_style_handle != handle;
        vport.render_mode = mode;
        vport.visual_style_handle = handle;
        Ok(changed)
    }

    fn visual_style_name(&self, handle: Handle) -> Option<&str> {
        if handle.is_null() {
            return None;
        }
        match self.cad().objects.get(&handle) {
            Some(ObjectType::VisualStyle(style)) => Some(style.description.as_str()),
            _ => None,
        }
    }

    fn visual_style_handle(&self, name: &str) -> Option<Handle> {
        self.cad()
            .objects
            .iter()
            .find_map(|(handle, object)| match object {
                ObjectType::VisualStyle(style) if style.description.eq_ignore_ascii_case(name) => {
                    Some(*handle)
                }
                _ => None,
            })
    }
}

#[cfg(test)]
#[path = "visual_styles_tests.rs"]
mod tests;
