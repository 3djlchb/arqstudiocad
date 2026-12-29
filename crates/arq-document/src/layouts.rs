//! Layouts (ADR 0072): the sheets of paper a drawing keeps, their page and
//! the viewports that show model space on them at a scale, as AutoCAD keeps
//! them: a LAYOUT object, its `*Paper_Space…` block and the VIEWPORT
//! entities in it.
//!
//! A length on a sheet is in the sheet's own units ([`Page::unit`]); the
//! paper itself is measured in millimetres.
//!
//! Which tab is in front and how a sheet is seen are no edits, as model
//! space's views are not (ADR 0030 D2): they make no undo step, and are
//! saved with the drawing.

use acadrust::Handle;
use acadrust::entities::{EntityType, Viewport};
use acadrust::objects::{Layout as CodecLayout, ObjectType};
use acadrust::tables::BlockRecord;
use arq_geometry::{Bounds2, HatchArea, Islands, Point2};

use crate::boundary::vertices;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_shapes::loops_of;
use crate::kept_view::KeptView;
use crate::layers::LayerId;
use crate::plot_options::PlotOptions;
use crate::plot_placing::{self, PlotPlacing};
use crate::regions::Part;
use crate::seen::{LayerLooks, Sight};

/// The block of the layout last used.
const ACTIVE: &str = "*Paper_Space";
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
    /// Whether it is model space, or a page setup for it.
    pub model: bool,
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
    /// The plot style table (`.ctb` or `.stb`) it names, without the folder
    /// some programs write before it, one of the computer it was made on.
    pub plot_styles: String,
    /// Whether the sheet is seen with that table while working on it, as it
    /// will be plotted (ADR 0074 D4).
    pub plot_styles_shown: bool,
    /// How it is plotted.
    pub options: PlotOptions,
    /// What of it is plotted, how large and where on the paper.
    pub placing: PlotPlacing,
    /// The page setup with a name it uses, by that name; empty when it has
    /// its own. The drawing may have none called so.
    pub setup: String,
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
        found.into_iter().map(|l| self.read_layout(l)).collect()
    }

    /// The layout `id`; `None` when there is none, or it is Model.
    pub fn layout(&self, id: LayoutId) -> Option<Layout> {
        let layout = self.codec_layout(id)?;
        self.sheet_block(layout).map(|_| self.read_layout(layout))
    }

    fn read_layout(&self, layout: &CodecLayout) -> Layout {
        read_layout(layout, self.plot_options(layout))
    }

    /// The space whose tab is in front: the one last chosen, else the one
    /// that was when the drawing was saved (TILEMODE).
    pub fn space_in_front(&self) -> Space {
        match self.front {
            Some(Space::Model) => Space::Model,
            Some(Space::Layout(id)) if self.layout(id).is_some() => Space::Layout(id),
            // The one chosen is no more.
            Some(Space::Layout(_)) => Space::Model,
            None if self.cad().header.show_model_space => Space::Model,
            None => self.active_layout().map_or(Space::Model, Space::Layout),
        }
    }

    /// Brings the tab of `space` to the front. No edit; refused when there
    /// is no such layout.
    pub fn bring_to_front(&mut self, space: Space) -> DocumentResult<()> {
        if let Space::Layout(id) = space {
            self.sheet(id)?;
        }
        if space != self.space_in_front() {
            self.entered = None;
        }
        self.front = Some(space);
        Ok(())
    }

    /// The viewport of the sheet in front that was entered; `None` on the
    /// paper, and in model space's tab.
    pub fn viewport_entered(&self) -> Option<EntityId> {
        self.entered.filter(|id| self.can_enter(*id).is_ok())
    }

    /// Enters the viewport `id` of the sheet in front, to work on the model
    /// through it, or with `None` goes back to the paper (MSPACE, PSPACE).
    /// Not an edit. Refused when there is no such viewport there, or it
    /// shows nothing of the model.
    pub fn enter_viewport(&mut self, id: Option<EntityId>) -> DocumentResult<()> {
        if let Some(id) = id {
            self.can_enter(id)?;
        }
        self.entered = id;
        Ok(())
    }

    fn can_enter(&self, id: EntityId) -> DocumentResult<()> {
        let Some(EntityType::Viewport(viewport)) = self.cad().get_entity(Handle::new(id)) else {
            return Err(DocumentError::EntityNotFound(id));
        };
        let here = self.among_space(&[id], self.space_in_front()) == [id];
        if !here {
            return Err(DocumentError::EntityNotFound(id));
        }
        let read = self.read_viewport(viewport, 1.0);
        if !read.on || read.perspective || read.factor().is_none() {
            return Err(DocumentError::UnsupportedOperation(
                "the viewport is off, or shows the model in perspective".to_owned(),
            ));
        }
        Ok(())
    }

    /// The current space, where what is made goes and where objects are
    /// picked (ADR 0072 D9): the one in front, or model space through a
    /// viewport of the sheet.
    pub fn current_space(&self) -> Space {
        match self.viewport_entered() {
            Some(_) => Space::Model,
            None => self.space_in_front(),
        }
    }

    /// Adds `entity` to the drawing: one that says no owner, to the current
    /// space.
    pub(crate) fn place(&mut self, mut entity: EntityType) -> DocumentResult<Handle> {
        if entity.common().owner_handle.is_null()
            && let space @ Space::Layout(_) = self.current_space()
            && let Some(block) = self.space_block(space).map(|b| b.handle)
        {
            entity.common_mut().owner_handle = block;
        }
        Ok(self.cad_mut().add_entity(entity)?)
    }

    /// The layout last used, as the file says it: the one whose block is
    /// `*Paper_Space`, the others' being numbered.
    fn active_layout(&self) -> Option<LayoutId> {
        self.codec_layouts()
            .find(|l| {
                self.sheet_block(l)
                    .is_some_and(|b| b.name.eq_ignore_ascii_case(ACTIVE))
            })
            .map(|l| l.handle.value())
    }

    /// The engine's data with the tab in front as a file says it, when they
    /// do not say so already: its layout's block is the one called
    /// `*Paper_Space`, which takes its number from it.
    pub(crate) fn with_front(&self) -> Option<acadrust::CadDocument> {
        let front = self.space_in_front();
        let model = front == Space::Model;
        let active = self.active_layout();
        let swap = match front {
            Space::Layout(id) if active != Some(id) => self
                .codec_layout(id)
                .and_then(|l| self.sheet_block(l))
                .map(|b| (b.name.clone(), b.handle)),
            _ => None,
        };
        if swap.is_none() && self.cad().header.show_model_space == model {
            return None;
        }
        let mut cad = acadrust::CadDocument::clone(self.cad());
        cad.header.show_model_space = model;
        if let Some((numbered, block)) = swap {
            let blocks = &mut cad.block_records;
            // Three steps, as no two blocks may have one name meanwhile.
            let passing = "*Paper_Space_in_passing";
            let renamed = blocks.rename(&numbered, passing).is_ok()
                && (!blocks.contains(ACTIVE) || blocks.rename(ACTIVE, numbered.as_str()).is_ok())
                && blocks.rename(passing, ACTIVE).is_ok();
            debug_assert!(renamed, "the sheets' blocks are there");
            cad.header.paper_space_block_handle = block;
        }
        Some(cad)
    }

    /// The layout `id`, or the error that says there is none.
    fn sheet(&self, id: LayoutId) -> DocumentResult<(&CodecLayout, &BlockRecord)> {
        self.codec_layout(id)
            .and_then(|l| self.sheet_block(l).map(|b| (l, b)))
            .ok_or(DocumentError::LayoutNotFound(id))
    }

    /// The block with the objects of `space`; `None` when there is no such
    /// layout.
    pub(crate) fn space_block(&self, space: Space) -> Option<&BlockRecord> {
        match space {
            Space::Model => self.cad().block_records.get("*Model_Space"),
            Space::Layout(id) => self.sheet(id).ok().map(|(_, block)| block),
        }
    }

    /// The objects of `space`, in drawing order, without the sheet's own
    /// viewport; none of a layout that is not there.
    pub(crate) fn entities_in(&self, space: Space) -> impl Iterator<Item = &EntityType> + '_ {
        let own = self.own_viewport(space);
        self.space_block(space)
            .into_iter()
            .flat_map(|block| block.entity_handles.iter())
            .filter(move |h| Some(**h) != own)
            .filter_map(|h| self.cad().get_entity(*h))
    }

    /// The own viewport of the sheet `space` is; `None` in model space.
    fn own_viewport(&self, space: Space) -> Option<Handle> {
        match space {
            Space::Model => None,
            Space::Layout(_) => {
                let own = self.sheets_own(self.space_block(space)?)?;
                Some(own.common.handle)
            }
        }
    }

    /// Those of `ids` that are of `space`, in the same order; never the
    /// sheet's own viewport.
    pub fn among_space(&self, ids: &[EntityId], space: Space) -> Vec<EntityId> {
        let Some(block) = self.space_block(space).map(|b| b.handle) else {
            return Vec::new();
        };
        let own = self.own_viewport(space).map(|h| h.value());
        let here = |id: &EntityId| {
            Some(*id) != own
                && self
                    .cad()
                    .get_entity(Handle::new(*id))
                    .is_some_and(|e| e.common().owner_handle == block)
        };
        ids.iter().copied().filter(here).collect()
    }

    /// The viewport of the sheet itself, its first one: it keeps how the
    /// sheet is seen, and is never listed, picked or deleted.
    pub(crate) fn sheets_own<'a>(&'a self, block: &'a BlockRecord) -> Option<&'a Viewport> {
        self.viewports_in(block).next()
    }

    fn viewports_in<'a>(&'a self, block: &'a BlockRecord) -> impl Iterator<Item = &'a Viewport> {
        block
            .entity_handles
            .iter()
            .filter_map(|h| match self.cad().get_entity(*h) {
                Some(EntityType::Viewport(v)) => Some(&**v),
                _ => None,
            })
    }

    /// Whether `viewport` is a window on some sheet: not the sheet's own,
    /// nor one lost in a block.
    pub(crate) fn is_window(&self, viewport: &Viewport) -> bool {
        self.cad()
            .block_records
            .iter()
            .find(|b| b.handle == viewport.common.owner_handle)
            .filter(|b| b.is_paper_space())
            .and_then(|b| self.sheets_own(b))
            .is_some_and(|own| own.common.handle != viewport.common.handle)
    }

    /// What is seen of the paper of the layout `id`: its objects, with the
    /// layers frozen on the sheet itself.
    pub fn sheet_sight(&self, id: LayoutId) -> Option<Sight> {
        let (_, block) = self.sheet(id).ok()?;
        let layers = self
            .sheets_own(block)
            .map_or_else(LayerLooks::default, |own| self.looks_through(own));
        Some(Sight {
            space: Space::Layout(id),
            layers,
            ..Sight::default()
        })
    }

    /// How the sheet of the layout `id` is seen, as it was last left: its
    /// middle and the height shown, in the sheet's units. `None` when no
    /// one saw it yet, or there is no such layout.
    pub fn sheet_view(&self, id: LayoutId) -> Option<((f64, f64), f64)> {
        let (_, block) = self.sheet(id).ok()?;
        let own = self.sheets_own(block)?;
        let (center, height) = (own.view_center, own.view_height);
        let seen = height.is_finite() && height > 0.0 && center.x.is_finite();
        // What the engine gives one no program ever showed.
        let made = Viewport::new();
        let untouched = (center.x, center.y, height)
            == (made.view_center.x, made.view_center.y, made.view_height);
        (seen && !untouched).then_some(((center.x, center.y), height))
    }

    /// Keeps how the sheet of the layout `id` is seen: its middle, and the
    /// width and height shown. Not an edit. Refused when there is no such
    /// layout, or the numbers are not finite and positive.
    pub fn keep_sheet_view(
        &mut self,
        id: LayoutId,
        center: (f64, f64),
        width: f64,
        height: f64,
    ) -> DocumentResult<()> {
        crate::kept_view::check_view([0.0, 0.0, 1.0], center, height)?;
        crate::kept_view::check_view([0.0, 0.0, 1.0], center, width)?;
        let (_, block) = self.sheet(id)?;
        let Some(own) = self.sheets_own(block).map(|v| v.common.handle) else {
            return Ok(());
        };
        if let Some(EntityType::Viewport(own)) = self.cad_mut().get_entity_mut(own) {
            // Its frame is what it shows, at 1:1: the paper is as large.
            (own.center.x, own.center.y) = center;
            (own.view_center.x, own.view_center.y) = center;
            (own.width, own.height, own.view_height) = (width, height, height);
        }
        Ok(())
    }

    /// Has the viewport `id` of a layout show `height` model units, `center`
    /// at its middle, as it keeps them ([`KeptView`]). An edit: it changes
    /// what is plotted (ADR 0072 D1). Refused when there is no such
    /// viewport, or the numbers are not finite and positive.
    pub fn set_viewport_view(
        &mut self,
        id: EntityId,
        center: (f64, f64),
        height: f64,
    ) -> DocumentResult<()> {
        crate::kept_view::check_view([0.0, 0.0, 1.0], center, height)?;
        let Some(EntityType::Viewport(viewport)) = self.cad().get_entity(Handle::new(id)) else {
            return Err(DocumentError::EntityNotFound(id));
        };
        if !self.is_window(viewport) {
            return Err(DocumentError::EntityNotFound(id));
        }
        let kept = (viewport.view_center.x, viewport.view_center.y);
        if (kept, viewport.view_height) == (center, height) {
            return Ok(());
        }
        if let Some(EntityType::Viewport(v)) = self.cad_mut().get_entity_mut(Handle::new(id)) {
            (v.view_center.x, v.view_center.y, v.view_height) = (center.0, center.1, height);
            v.custom_scale = v.height.abs() / height;
        }
        Ok(())
    }

    /// What the viewport `id` of a layout is clipped to, when that is an
    /// object and not its own rectangle; `None` as well when the object is
    /// not a closed curve.
    pub fn viewport_shape(&self, id: EntityId) -> Option<HatchArea> {
        let Some(EntityType::Viewport(viewport)) = self.cad().get_entity(Handle::new(id)) else {
            return None;
        };
        let boundary = viewport.clip_boundary_handle;
        (!boundary.is_null())
            .then(|| self.area_of(boundary.value()))
            .flatten()
    }

    /// What is inside the object `id`, its ends joined if it is open;
    /// `None` when it has no curves.
    pub(crate) fn area_of(&self, id: EntityId) -> Option<HatchArea> {
        let loops = match self.region_part(id).ok()? {
            Part::Runs(runs, _) => vec![vertices(&runs)],
            // One this program makes no region of, as its curves are drawn.
            Part::Rejected | Part::Ignored => {
                let curves: Vec<_> = self
                    .drawing(id)?
                    .iter()
                    .filter_map(|item| item.shape.curve())
                    .collect();
                loops_of(&curves)
            }
        };
        HatchArea::new(loops, Islands::Ignore)
    }

    /// Whether the dashes of the linetypes are as long on the paper through
    /// every viewport of the layout `id`, whatever its scale (PSLTSCALE).
    pub fn paper_linetypes(&self, id: LayoutId) -> bool {
        // The header says it of the layout last used, each layout of itself.
        let last = || self.cad().header.paper_space_linetype_scaling;
        self.codec_layout(id)
            .is_some_and(|l| l.flags & 1 != 0 || (self.active_layout() == Some(id) && last()))
    }

    /// The viewports of the layout `id`, in drawing order; `None` when
    /// there is no such layout. The sheet's own viewport, its first one,
    /// keeps how the sheet itself is seen and is not among them.
    pub fn layout_viewports(&self, id: LayoutId) -> Option<Vec<LayoutViewport>> {
        let layout = self.codec_layout(id)?;
        let block = self.sheet_block(layout)?;
        let unit = sheet_unit(layout);
        let found = self
            .viewports_in(block)
            .skip(1)
            .map(|v| self.read_viewport(v, unit))
            .collect();
        Some(found)
    }

    /// How many millimetres of paper a unit of the sheet `id` is.
    pub(crate) fn unit_of_sheet(&self, id: LayoutId) -> Option<f64> {
        self.codec_layout(id).map(sheet_unit)
    }

    pub(crate) fn read_viewport(&self, v: &Viewport, unit: f64) -> LayoutViewport {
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

    fn codec_layouts(&self) -> impl Iterator<Item = &CodecLayout> + '_ {
        self.cad().objects.values().filter_map(|o| match o {
            ObjectType::Layout(l) => Some(&**l),
            _ => None,
        })
    }

    pub(crate) fn codec_layout(&self, id: LayoutId) -> Option<&CodecLayout> {
        match self.cad().objects.get(&Handle::new(id)) {
            Some(ObjectType::Layout(l)) => Some(l),
            _ => None,
        }
    }

    pub(crate) fn codec_layout_mut(&mut self, id: LayoutId) -> Option<&mut CodecLayout> {
        match self.cad_mut().objects.get_mut(&Handle::new(id)) {
            Some(ObjectType::Layout(l)) => Some(&mut **l),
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
///
/// Its page setup's scale tells it. When not the whole sheet is plotted, that
/// scale may be only how the rest is: the paper on the sheet says so, being
/// as large as without it.
pub(crate) fn sheet_unit(layout: &CodecLayout) -> f64 {
    let unit = base_unit(layout);
    let scale = layout.plot_scale_numerator / layout.plot_scale_denominator;
    if !(scale.is_finite() && scale > 0.0) {
        return unit;
    }
    let scaled = unit * scale;
    let apart = layout.plot_type != plot_placing::LAYOUT
        && by_limits(layout, scaled).is_none()
        && by_limits(layout, unit).is_some();
    if apart { unit } else { scaled }
}

/// How many millimetres of paper a unit of the sheet is at 1:1.
pub(crate) fn base_unit(layout: &CodecLayout) -> f64 {
    if inches(layout) { INCH } else { 1.0 }
}

/// Whether the sheet is in inches. One without paper yet says so too, being
/// what a new one is made with: it says nothing.
fn inches(layout: &CodecLayout) -> bool {
    layout.plot_paper_units == 0 && layout.paper_width > 0.0 && layout.paper_height > 0.0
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

/// How many quarters the sheet is turned on its paper, counterclockwise.
/// What its limits say of it is right where its page setup is not.
pub(crate) fn turn_of(layout: &CodecLayout, unit: f64) -> i16 {
    match (by_limits(layout, unit), layout.plot_rotation) {
        (Some((_, false)), 1 | 3) => 0,
        (Some((_, true)), 0 | 2) => 1,
        (_, rotation) => rotation,
    }
}

pub(crate) fn read_layout(layout: &CodecLayout, options: PlotOptions) -> Layout {
    let unit = sheet_unit(layout);
    let (width, height) = (layout.paper_width, layout.paper_height);
    let given = width.is_finite() && height.is_finite() && width > 0.0 && height > 0.0;
    let limits = given.then(|| by_limits(layout, unit)).flatten();
    let rotation = if given {
        turn_of(layout, unit)
    } else {
        layout.plot_rotation
    };
    let ((width, height), margins) = turned_page(layout, rotation);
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
            plot_styles: file_name(&layout.plot_style_sheet).to_owned(),
            plot_styles_shown: layout.plot_flags.show_plot_styles,
            options,
            placing: plot_placing::read_placing(layout, unit, margins, paper, rotation),
            setup: layout.plot_page_name.trim().to_owned(),
        },
        model: false,
    }
}

/// The size of the paper of `layout` and its margins as they are seen: left,
/// bottom, right and top.
///
/// The page is the printer's, upright; the drawing is turned on it by
/// quarters, counterclockwise, so the sheet turns the other way.
pub(crate) fn turned_page(layout: &CodecLayout, rotation: i16) -> ((f64, f64), [f64; 4]) {
    let (width, height) = (layout.paper_width, layout.paper_height);
    let [left, bottom, right, top] = [
        layout.plot_margin_left,
        layout.plot_margin_bottom,
        layout.plot_margin_right,
        layout.plot_margin_top,
    ];
    match rotation {
        1 => ((height, width), [bottom, right, top, left]),
        2 => ((width, height), [right, top, left, bottom]),
        3 => ((height, width), [top, left, bottom, right]),
        _ => ((width, height), [left, bottom, right, top]),
    }
}

/// The name of a file a drawing names with its folder or without.
pub(crate) fn file_name(path: &str) -> &str {
    path.rsplit(['/', '\\']).next().unwrap_or(path).trim()
}

#[cfg(test)]
#[path = "layouts_tests.rs"]
mod tests;
