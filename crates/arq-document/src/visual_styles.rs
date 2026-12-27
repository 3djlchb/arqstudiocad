//! Each tiled viewport's visual style, kept in its `*Active` entry as
//! AutoCAD keeps it (maintainer, 2026-12-13): the handle of the named
//! VISUALSTYLE object (DXF 348) when the drawing has one by that name, and
//! the older render mode (DXF 281) always, which drawings without those
//! objects are read by. Not an edit, as the view is not.
//!
//! X-Ray has no render mode of its own, so a drawing keeps it by its object
//! alone: the first viewport set to it in a drawing without that object
//! adds AutoCAD's (ADR 0057, amendments from delivery 5).

use acadrust::Handle;
use acadrust::entities::ViewportRenderMode;
use acadrust::objects::{ObjectType, VisualStyle, VisualStyleProperty, VisualStylePropertyValue};
use acadrust::types::Color;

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
    // No render mode of its own: read back by its object alone, which
    // the drawing is given when it lacks it.
    ("xray", XRAY, ViewportRenderMode::GouraudShaded),
];

impl Document {
    /// The visual style the tiled viewport `viewport` keeps, by the
    /// application's name (`"2dwireframe"`, `"wireframe"`…): its
    /// VISUALSTYLE object's when it names one of them, else its render
    /// mode's; `"2dwireframe"` for any other. `None` when there is no such
    /// viewport.
    pub fn visual_style_of(&self, viewport: u64) -> Option<&'static str> {
        let vport = self.tiled_entry(viewport)?;
        Some(self.visual_style_among(vport.visual_style_handle, vport.render_mode))
    }

    /// The visual style, by the application's name, that a viewport with
    /// this VISUALSTYLE object and render mode has.
    pub(crate) fn visual_style_among(
        &self,
        style: Handle,
        mode: ViewportRenderMode,
    ) -> &'static str {
        let by_name = self.visual_style_name(style).and_then(|name| {
            STYLES
                .iter()
                .find(|(_, autocad, _)| autocad.eq_ignore_ascii_case(name))
        });
        let by_mode = || STYLES.iter().find(|(_, _, m)| *m == mode);
        by_name.or_else(by_mode).map_or(STYLES[0].0, |s| s.0)
    }

    /// Keeps `style` (one of the application's names) in the tiled
    /// viewport `viewport`: its render mode, and the drawing's VISUALSTYLE
    /// object of that name when it has one (else none). Not an edit.
    /// Returns whether anything changed; refused for an unknown style or
    /// viewport.
    pub fn set_visual_style_of(&mut self, viewport: u64, style: &str) -> DocumentResult<bool> {
        if self.tiled_entry(viewport).is_none() {
            return Err(DocumentError::ViewportNotFound(viewport));
        }
        let (handle, mode) = self.style_to_keep(style)?;
        let vport = self
            .tiled_entry_mut(viewport)
            .ok_or(DocumentError::ViewportNotFound(viewport))?;
        let changed = vport.render_mode != mode || vport.visual_style_handle != handle;
        vport.render_mode = mode;
        vport.visual_style_handle = handle;
        Ok(changed)
    }

    /// What a viewport keeps to be in `style`, one of the application's
    /// names: the drawing's VISUALSTYLE object, when it has one, and the
    /// render mode. X-Ray's is added when it lacks it.
    pub(crate) fn style_to_keep(
        &mut self,
        style: &str,
    ) -> DocumentResult<(Handle, ViewportRenderMode)> {
        let (_, autocad, mode) = *STYLES
            .iter()
            .find(|(name, _, _)| *name == style)
            .ok_or_else(|| {
                DocumentError::UnsupportedOperation(format!("unknown visual style {style:?}"))
            })?;
        let handle = match self.visual_style_handle(autocad) {
            Some(handle) => handle,
            None if style == "xray" => {
                self.touch_structure();
                self.add_xray_style().unwrap_or(Handle::NULL)
            }
            None => Handle::NULL,
        };
        Ok((handle, mode))
    }

    /// Adds AutoCAD's "X-Ray" VISUALSTYLE object to the drawing's
    /// `ACAD_VISUALSTYLE` dictionary and returns its handle; `None`, adding
    /// nothing, when the drawing has no such dictionary.
    fn add_xray_style(&mut self) -> Option<Handle> {
        let dictionary = self.cad().header.acad_visualstyle_dict_handle;
        if !matches!(
            self.cad().objects.get(&dictionary),
            Some(ObjectType::Dictionary(_))
        ) {
            return None;
        }
        let handle = self.cad_mut().allocate_handle();
        let style = xray_style(handle, dictionary);
        let cad = self.cad_mut();
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&dictionary) {
            entries.add_entry(XRAY, handle);
        }
        cad.objects.insert(handle, ObjectType::VisualStyle(style));
        Some(handle)
    }

    /// After an undo or a redo put back the drawing's objects, but not its
    /// viewports: a VISUALSTYLE object a viewport points to that the
    /// objects put back lack (an X-Ray one added since) is taken again from
    /// `displaced`, the objects taken away, with its dictionary entry.
    /// One not there either is pointed to no more.
    pub(crate) fn keep_viewports_visual_styles(&mut self, displaced: &acadrust::CadDocument) {
        let missing: Vec<Handle> = self
            .cad()
            .vports
            .iter()
            .map(|vport| vport.visual_style_handle)
            .filter(|handle| !handle.is_null() && !self.cad().objects.contains_key(handle))
            .collect();
        for handle in missing {
            let style = match displaced.objects.get(&handle) {
                Some(ObjectType::VisualStyle(style)) => Some(style.clone()),
                _ => None,
            };
            let cad = self.cad_mut();
            let dictionary =
                style
                    .as_ref()
                    .and_then(|style| match cad.objects.get_mut(&style.owner) {
                        Some(ObjectType::Dictionary(entries)) => Some(entries),
                        _ => None,
                    });
            match (style, dictionary) {
                (Some(style), Some(entries)) => {
                    if !entries.entries.iter().any(|(_, h)| *h == handle) {
                        entries.add_entry(style.description.clone(), handle);
                    }
                    cad.objects.insert(handle, ObjectType::VisualStyle(style));
                }
                _ => {
                    for vport in cad.vports.iter_mut() {
                        if vport.visual_style_handle == handle {
                            vport.visual_style_handle = Handle::NULL;
                        }
                    }
                }
            }
        }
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

/// AutoCAD's name of the X-Ray visual style.
const XRAY: &str = "X-Ray";

/// AutoCAD's "X-Ray" visual style, as AutoCAD 2018 writes it in a new
/// drawing (the public sample `anonymous-names.dwg`): its kind, lighting,
/// colors and edges, and the 58 properties AutoCAD 2010 and later keep,
/// in AutoCAD's order. `handle` is its own; `dictionary`, the drawing's
/// `ACAD_VISUALSTYLE`, owns it.
fn xray_style(handle: Handle, dictionary: Handle) -> VisualStyle {
    use VisualStylePropertyValue::{Bool, Color as Col, Double, Long, Text};
    let rgb = |r, g, b| Col(Color::Rgb { r, g, b });
    let values = [
        Long(2),
        Long(2),
        Long(1),
        Long(1),
        Double(0.5),
        Double(30.0),
        rgb(255, 255, 255),
        Long(1),
        Long(0),
        Col(Color::Index(7)),
        Col(Color::None),
        Long(1),
        Long(1),
        Double(1.0),
        Long(8),
        Col(Color::Index(7)),
        Double(1.0),
        Long(1),
        Long(6),
        Long(2),
        Col(Color::Index(7)),
        Long(3),
        Long(0),
        Long(0),
        Bool(false),
        Long(13),
        Double(0.0),
        Long(0),
        Bool(false),
        Bool(true),
        Bool(true),
        Bool(false),
        Bool(false),
        Bool(false),
        Bool(false),
        Bool(false),
        Bool(false),
        Long(50),
        Double(0.0),
        Double(1.0),
        Long(0),
        rgb(0, 0, 0),
        Long(50),
        Long(3),
        rgb(0, 0, 255),
        Bool(false),
        Long(50),
        Long(50),
        Long(50),
        Bool(false),
        Long(50),
        Col(Color::ByLayer),
        Double(1.0),
        Long(2),
        Text("strokes_ogs.tif".to_owned()),
        Bool(false),
        Double(1.0),
        Double(1.0),
    ];
    // AutoCAD leaves two of them (51 and 52) not enabled.
    let properties = values
        .into_iter()
        .enumerate()
        .map(|(index, value)| VisualStyleProperty {
            value,
            enabled: i16::from(!matches!(index, 51 | 52)),
        })
        .collect();
    VisualStyle {
        handle,
        owner: dictionary,
        reactors: vec![dictionary],
        description: XRAY.to_owned(),
        style_type: 25,
        face_lighting_model: 2,
        face_lighting_quality: 2,
        face_color_mode: 1,
        face_modifier: 1,
        edge_model: 1,
        edge_style: 0,
        internal_use_only: false,
        extended_lighting_model: 2,
        properties,
        ..VisualStyle::new()
    }
}

#[cfg(test)]
#[path = "visual_styles_tests.rs"]
mod tests;
