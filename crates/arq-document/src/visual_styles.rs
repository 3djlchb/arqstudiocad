//! Each tiled viewport's visual style, kept in its `*Active` entry as
//! AutoCAD keeps it (maintainer, 2026-12-13): the handle of the named
//! VISUALSTYLE object (DXF 348), and the older render mode (DXF 281)
//! always, which drawings without those objects are read by. Not an edit,
//! as the view is not.
//!
//! ProgeCAD reads the object alone, and X-Ray has no render mode of its
//! own: so the first viewport set to a style whose object the drawing
//! lacks adds AutoCAD's (ADR 0057, amendments from delivery 5 and from
//! ADR 0072's delivery 7). 2D Wireframe needs none: it is what a viewport
//! without one is in.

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
    /// viewport `viewport`: its render mode, and the VISUALSTYLE object of
    /// that name, which the drawing is given when it lacks it. Not an edit.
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
    /// names: the drawing's VISUALSTYLE object and the render mode. A
    /// drawing that lacks the object is given AutoCAD's, except for 2D
    /// Wireframe.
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
            // 2D Wireframe is what a viewport without one is in.
            None if style == STYLES[0].0 => Handle::NULL,
            None => {
                self.touch_structure();
                self.add_style(autocad).unwrap_or(Handle::NULL)
            }
        };
        Ok((handle, mode))
    }

    /// Adds AutoCAD's VISUALSTYLE object of this name to the drawing's
    /// `ACAD_VISUALSTYLE` dictionary and returns its handle; `None`, adding
    /// nothing, when the drawing has no such dictionary.
    fn add_style(&mut self, name: &str) -> Option<Handle> {
        let dictionary = self.cad().header.acad_visualstyle_dict_handle;
        if !matches!(
            self.cad().objects.get(&dictionary),
            Some(ObjectType::Dictionary(_))
        ) {
            return None;
        }
        let handle = self.cad_mut().allocate_handle();
        let style = autocads_style(name, handle, dictionary)?;
        let cad = self.cad_mut();
        if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&dictionary) {
            entries.add_entry(name, handle);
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

/// One of AutoCAD's visual styles beside 2dWireframe, as AutoCAD 2018 writes
/// it in a new drawing (the public sample `anonymous-names.dwg`): its kind,
/// lighting, colors and edges, and the 58 properties AutoCAD 2010 and later
/// keep, in AutoCAD's order. `handle` is its own; `dictionary`, the
/// drawing's `ACAD_VISUALSTYLE`, owns it. `None` for any other name.
fn autocads_style(name: &str, handle: Handle, dictionary: Handle) -> Option<VisualStyle> {
    use VisualStylePropertyValue::{Bool, Color as Col, Double, Long, Text};
    let rgb = |r, g, b| Col(Color::Rgb { r, g, b });
    let seven = || Col(Color::Index(7));
    let none = || Col(Color::None);
    // What tells them apart; the other properties are the same in all.
    let own = match name {
        "Wireframe" => Own {
            kind: 5,
            faces: [0, 2, 0, 0],
            opacity: 0.6,
            edges: [1, 4],
            hidden_edges: 1,
            crease: 1.0,
            edge_modifiers: 0,
            edge_color: none(),
            silhouette: seven(),
            shown: 1,
        },
        "Hidden" => Own {
            kind: 6,
            faces: [1, 2, 2, 0],
            opacity: 0.6,
            edges: [2, 2],
            hidden_edges: 2,
            crease: 40.0,
            edge_modifiers: 0,
            edge_color: none(),
            silhouette: seven(),
            shown: 1,
        },
        "Shaded" => Own {
            kind: 27,
            faces: [2, 2, 1, 2],
            opacity: 0.6,
            edges: [0, 4],
            hidden_edges: 1,
            crease: 1.0,
            edge_modifiers: 8,
            edge_color: none(),
            silhouette: rgb(120, 120, 120),
            shown: 5,
        },
        "Shaded with edges" => Own {
            kind: 26,
            faces: [2, 2, 1, 2],
            opacity: 0.6,
            edges: [1, 2],
            hidden_edges: 2,
            crease: 1.0,
            edge_modifiers: 8,
            edge_color: none(),
            silhouette: seven(),
            shown: 5,
        },
        XRAY => Own {
            kind: 25,
            faces: [2, 2, 1, 1],
            opacity: 0.5,
            edges: [1, 0],
            hidden_edges: 1,
            crease: 1.0,
            edge_modifiers: 8,
            edge_color: seven(),
            silhouette: seven(),
            shown: 13,
        },
        _ => return None,
    };
    let [lighting, quality, colors, modifier] = own.faces;
    let [edge_model, edge_style] = own.edges;
    let values = [
        Long(lighting),
        Long(quality),
        Long(colors),
        Long(modifier),
        Double(own.opacity),
        Double(30.0),
        rgb(255, 255, 255),
        Long(edge_model),
        Long(edge_style),
        seven(),
        none(),
        Long(own.hidden_edges),
        Long(1),
        Double(own.crease),
        Long(own.edge_modifiers),
        own.edge_color,
        Double(1.0),
        Long(1),
        Long(6),
        Long(2),
        own.silhouette,
        Long(3),
        Long(0),
        Long(0),
        Bool(false),
        Long(own.shown),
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
    let short = |value: i32| i16::try_from(value).unwrap_or_default();
    Some(VisualStyle {
        handle,
        owner: dictionary,
        reactors: vec![dictionary],
        description: name.to_owned(),
        style_type: own.kind,
        face_lighting_model: short(lighting),
        face_lighting_quality: short(quality),
        face_color_mode: short(colors),
        face_modifier: modifier,
        edge_model,
        edge_style,
        internal_use_only: false,
        extended_lighting_model: 2,
        properties,
        ..VisualStyle::new()
    })
}

/// What one of AutoCAD's visual styles has of its own.
struct Own {
    /// AutoCAD's number of it.
    kind: i16,
    /// How faces are lit, the quality of it, how colored and what is
    /// applied to them.
    faces: [i32; 4],
    opacity: f64,
    /// Which edges are drawn, and how.
    edges: [i32; 2],
    /// The line of the edges that others hide.
    hidden_edges: i32,
    /// The angle, in degrees, from which a crease is an edge.
    crease: f64,
    edge_modifiers: i32,
    edge_color: VisualStylePropertyValue,
    silhouette: VisualStylePropertyValue,
    /// AutoCAD's display settings.
    shown: i32,
}

#[cfg(test)]
#[path = "visual_styles_tests.rs"]
mod tests;
