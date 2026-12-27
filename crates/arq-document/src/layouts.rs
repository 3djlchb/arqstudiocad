//! Layouts (ADR 0072): the sheets of paper a drawing keeps, their page and
//! the viewports that show model space on them at a scale, as AutoCAD keeps
//! them: a LAYOUT object, its `*Paper_Space…` block and the VIEWPORT
//! entities in it.
//!
//! This only reads them. A length on a sheet is in the sheet's own units
//! ([`Page::unit`]); the paper itself is measured in millimetres.

use acadrust::Handle;
use acadrust::entities::{EntityType, Viewport};
use acadrust::objects::{Layout as CodecLayout, ObjectType};
use acadrust::tables::BlockRecord;
use arq_geometry::{Bounds2, Point2};

use crate::document::Document;
use crate::entity::EntityId;
use crate::kept_view::KeptView;
use crate::layers::LayerId;

/// How many millimetres an inch is.
const INCH: f64 = 25.4;
/// How many millimetres two sizes of a paper may differ by and be the same.
const SAME: f64 = 0.5;

/// Identity of a layout: its LAYOUT object's handle.
pub type LayoutId = u64;

/// Where objects are: model space, or the paper of a layout.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Space {
    /// Model space.
    Model,
    /// The paper of this layout.
    Layout(LayoutId),
}

/// A sheet of paper of the drawing, without what is drawn on it.
#[derive(Clone, Debug, PartialEq)]
pub struct Layout {
    /// Its identity.
    pub id: LayoutId,
    /// Its name, as its tab shows it.
    pub name: String,
    /// Its paper.
    pub page: Page,
}

/// The paper of a layout, as it is seen on the screen: already turned.
#[derive(Clone, Debug, PartialEq)]
pub struct Page {
    /// Its width and height in millimetres; `None` when the drawing gives
    /// no paper.
    pub size: Option<(f64, f64)>,
    /// What the printer cannot reach, in millimetres: left, bottom, right
    /// and top.
    pub margins: [f64; 4],
    /// The paper on the sheet, in the sheet's units, where the drawing's
    /// limits put it; without them its printable area starts at the origin,
    /// as AutoCAD's. `None` without a size.
    pub paper: Option<Bounds2>,
    /// How many millimetres of paper a unit of the sheet is: 1, or 25.4 on
    /// a sheet in inches, unless its page setup plots at another scale.
    pub unit: f64,
    /// Whether the sheet is in inches.
    pub inches: bool,
    /// The paper's name, as the printer gives it (`ISO_A1_(841.00_x_…`).
    pub paper_name: String,
    /// The printer or the plotter configuration it names.
    pub printer: String,
    /// The plot style table (`.ctb` or `.stb`) it names.
    pub plot_styles: String,
}

/// A viewport of a layout: a window on the paper that shows model space.
#[derive(Clone, Debug, PartialEq)]
pub struct LayoutViewport {
    /// Its identity, as any other object's.
    pub id: EntityId,
    /// Its middle on the sheet.
    pub center: (f64, f64),
    /// Its width on the sheet.
    pub width: f64,
    /// Its height on the sheet.
    pub height: f64,
    /// Where model space is seen from through it, and how much it shows.
    pub view: KeptView,
    /// Whether it is seen in perspective.
    pub perspective: bool,
    /// Its visual style, by the application's name (`"2dwireframe"`…).
    pub visual_style: &'static str,
    /// Whether it shows model space; one turned off is blank.
    pub on: bool,
    /// Whether its view and scale are locked.
    pub locked: bool,
    /// The layers frozen in it alone.
    pub frozen_layers: Vec<LayerId>,
    /// The object that clips it, when it is not a plain rectangle.
    pub boundary: Option<EntityId>,
    /// How many times smaller than life it shows the model: 50 at 1:50.
    /// `None` when the drawing says no units, or its view has no height.
    pub reduction: Option<f64>,
}

impl LayoutViewport {
    /// Units of the sheet for each model unit, as every program computes
    /// it; `None` when its view has no height.
    pub fn factor(&self) -> Option<f64> {
        let factor = self.height / self.view.height;
        (factor.is_finite() && factor > 0.0).then_some(factor)
    }
}

impl Document {
    /// The drawing's layouts, in the order of their tabs, without Model.
    pub fn layouts(&self) -> Vec<Layout> {
        let mut found: Vec<&CodecLayout> = self
            .codec_layouts()
            .filter(|l| self.sheet_block(l).is_some())
            .collect();
        found.sort_by_key(|l| (l.tab_order, l.handle.value()));
        found.into_iter().map(read_layout).collect()
    }

    /// The layout `id`; `None` when there is none, or it is Model.
    pub fn layout(&self, id: LayoutId) -> Option<Layout> {
        let layout = self.codec_layout(id)?;
        self.sheet_block(layout).map(|_| read_layout(layout))
    }

    /// The space whose tab was in front when the drawing was saved
    /// (TILEMODE): the last layout used is the one whose block is
    /// `*Paper_Space`, the others' being numbered.
    pub fn space_in_front(&self) -> Space {
        if self.cad().header.show_model_space {
            return Space::Model;
        }
        self.codec_layouts()
            .find(|l| {
                self.sheet_block(l)
                    .is_some_and(|b| b.name.eq_ignore_ascii_case("*Paper_Space"))
            })
            .map_or(Space::Model, |l| Space::Layout(l.handle.value()))
    }

    /// The viewports of the layout `id`, in drawing order; `None` when
    /// there is no such layout. The sheet's own viewport, its first one,
    /// keeps how the sheet itself is seen and is not among them.
    pub fn layout_viewports(&self, id: LayoutId) -> Option<Vec<LayoutViewport>> {
        let layout = self.codec_layout(id)?;
        let block = self.sheet_block(layout)?;
        let unit = sheet_unit(layout);
        let found = block
            .entity_handles
            .iter()
            .filter_map(|h| match self.cad().get_entity(*h) {
                Some(EntityType::Viewport(v)) => Some(v),
                _ => None,
            })
            .skip(1)
            .map(|v| self.read_viewport(v, unit))
            .collect();
        Some(found)
    }

    fn read_viewport(&self, v: &Viewport, unit: f64) -> LayoutViewport {
        let (d, t, c) = (v.view_direction, v.view_target, v.view_center);
        let mut read = LayoutViewport {
            id: v.common.handle.value(),
            center: (v.center.x, v.center.y),
            width: v.width.abs(),
            height: v.height.abs(),
            view: KeptView {
                direction: [d.x, d.y, d.z],
                target: [t.x, t.y, t.z],
                twist: v.twist_angle,
                center: (c.x, c.y),
                height: v.view_height.abs(),
            },
            perspective: v.status.perspective,
            visual_style: self.visual_style_among(v.visual_style_handle, v.render_mode),
            // DXF's 68 says 0 for one turned off, whatever its flags say.
            on: v.status.is_on && !v.status.is_off && v.dxf_status != Some(0),
            locked: v.status.locked,
            frozen_layers: v
                .frozen_layers
                .iter()
                .map(|h| h.value())
                .filter(|id| self.layer_uncounted(*id).is_some())
                .collect(),
            boundary: (!v.clip_boundary_handle.is_null()
                && self.cad().get_entity(v.clip_boundary_handle).is_some())
            .then(|| v.clip_boundary_handle.value()),
            reduction: None,
        };
        read.reduction = self
            .model_unit()
            .zip(read.factor())
            .map(|(model, factor)| model / (factor * unit));
        read
    }

    /// How many millimetres a model unit is, by INSUNITS; `None` when the
    /// drawing says no units.
    fn model_unit(&self) -> Option<f64> {
        let header = &self.cad().header;
        let units = self.units().insertion_units;
        (units != 0)
            .then(|| crate::light_glyph::metres_per_unit(units, header.measurement) * 1000.0)
    }

    fn codec_layouts(&self) -> impl Iterator<Item = &CodecLayout> + '_ {
        self.cad().objects.values().filter_map(|o| match o {
            ObjectType::Layout(l) => Some(&**l),
            _ => None,
        })
    }

    fn codec_layout(&self, id: LayoutId) -> Option<&CodecLayout> {
        match self.cad().objects.get(&Handle::new(id)) {
            Some(ObjectType::Layout(l)) => Some(l),
            _ => None,
        }
    }

    /// The block with what is on the paper of `layout`; `None` for Model,
    /// or when the drawing lost it.
    fn sheet_block(&self, layout: &CodecLayout) -> Option<&BlockRecord> {
        self.cad()
            .block_records
            .iter()
            .find(|b| b.handle == layout.block_record)
            .filter(|b| !b.is_model_space())
    }
}

/// How many millimetres of paper a unit of the sheet is.
fn sheet_unit(layout: &CodecLayout) -> f64 {
    let unit = if inches(layout) { INCH } else { 1.0 };
    let scale = layout.plot_scale_numerator / layout.plot_scale_denominator;
    if scale.is_finite() && scale > 0.0 {
        unit * scale
    } else {
        unit
    }
}

fn inches(layout: &CodecLayout) -> bool {
    layout.plot_paper_units == 0
}

/// The corner of the paper that the sheet's limits (LIMMIN, LIMMAX) give and
/// whether it lies sideways, when they are as large as the paper; `None`
/// when they are not the paper's.
///
/// AutoCAD keeps the paper there, and it is right where the page setup is
/// not enough: the paper is placed by what is plotted (the extents, a
/// window…), and ProgeCAD names a turn on sheets it does not turn.
fn by_limits(layout: &CodecLayout, unit: f64) -> Option<((f64, f64), bool)> {
    let (from, to) = (layout.min_limits, layout.max_limits);
    let across = (to.0 - from.0) * unit;
    let up = (to.1 - from.1) * unit;
    let (width, height) = (layout.paper_width, layout.paper_height);
    let near = |w: f64, h: f64| (across - w).abs() < SAME && (up - h).abs() < SAME;
    let turned = matches!(layout.plot_rotation, 1 | 3);
    match (near(width, height), near(height, width)) {
        (true, true) => Some((from, turned)),
        (true, false) => Some((from, false)),
        (false, true) => Some((from, true)),
        (false, false) => None,
    }
}

fn read_layout(layout: &CodecLayout) -> Layout {
    let unit = sheet_unit(layout);
    let (width, height) = (layout.paper_width, layout.paper_height);
    let given = width.is_finite() && height.is_finite() && width > 0.0 && height > 0.0;
    let limits = given.then(|| by_limits(layout, unit)).flatten();
    let rotation = match (limits, layout.plot_rotation) {
        (Some((_, false)), 1 | 3) => 0,
        (Some((_, true)), 0 | 2) => 1,
        (_, rotation) => rotation,
    };
    let [left, bottom, right, top] = [
        layout.plot_margin_left,
        layout.plot_margin_bottom,
        layout.plot_margin_right,
        layout.plot_margin_top,
    ];
    // The page is the printer's, upright; the drawing is turned on it by
    // quarters, counterclockwise, so the sheet turns the other way.
    let ((width, height), margins) = match rotation {
        1 => ((height, width), [bottom, right, top, left]),
        2 => ((width, height), [right, top, left, bottom]),
        3 => ((height, width), [top, left, bottom, right]),
        _ => ((width, height), [left, bottom, right, top]),
    };
    let size = given.then_some((width, height));
    let paper = size.and_then(|(width, height)| {
        let (x, y) = limits.map_or(
            (
                (-margins[0] - layout.plot_origin_x) / unit,
                (-margins[1] - layout.plot_origin_y) / unit,
            ),
            |(corner, _)| corner,
        );
        let from = Point2::new(x, y).ok()?;
        let to = Point2::new(x + width / unit, y + height / unit).ok()?;
        Some(Bounds2::new(from, to))
    });
    Layout {
        id: layout.handle.value(),
        name: layout.name.clone(),
        page: Page {
            size,
            margins,
            paper,
            unit,
            inches: inches(layout),
            paper_name: layout.paper_size.clone(),
            printer: layout.plot_printer_name.clone(),
            plot_styles: layout.plot_style_sheet.clone(),
        },
    }
}

#[cfg(test)]
#[path = "layouts_tests.rs"]
mod tests;
