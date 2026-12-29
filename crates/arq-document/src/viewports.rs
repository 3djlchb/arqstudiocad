//! Making and changing the viewports of a layout (ADR 0072 D4). Everything
//! here changes what is plotted, so it is an edit, with its undo step.
//!
//! What a viewport shows stays where it is on the paper when its frame is
//! moved by a side or a corner: more or less of the model is seen, at the
//! same scale.

use acadrust::Handle;
use acadrust::entities::{EntityType, Viewport};
use acadrust::objects::ObjectType;
use acadrust::types::Vector3;
use arq_geometry::{Bounds2, CrossingArea, GeometryError, Point2, Transform2, Vector2};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::kept_view::{KeptView, check_view};
use crate::layouts::Space;
use crate::tiled_viewports::ViewportLayout;

/// How much a side may be, at least, of the sheet's unit.
const THINNEST: f64 = 1e-6;
/// The gap between viewports made at once, in millimetres, and how much of
/// the shorter side it takes at most.
const GAP: (f64, f64) = (6.0, 0.05);
/// How much of a viewport the model takes when no scale is known.
const SHARE: f64 = 0.95;

/// The edge of a new viewport.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ViewportEdge {
    /// A rectangle of its own.
    Frame(Bounds2),
    /// A closed object of the same sheet, which it is clipped to.
    Object(EntityId),
}

/// What a new viewport is.
#[derive(Clone, Debug, PartialEq)]
pub struct NewViewport {
    /// Its edge on the paper.
    pub edge: ViewportEdge,
    /// What it shows, its height being that of the whole frame; the whole
    /// model from above, at the largest scale in use, with none.
    pub view: Option<KeptView>,
    /// Its visual style, by the application's name.
    pub visual_style: String,
    /// Whether what it shows is locked.
    pub locked: bool,
}

/// What of a viewport to change; what is `None` stays.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct ViewportChange {
    /// Its rectangle on the paper: what it shows stays where it is there.
    pub frame: Option<Bounds2>,
    /// Another view of the model, whose height is that of the whole frame.
    pub view: Option<KeptView>,
    /// Where the model is seen from, toward the viewer: what is in its
    /// middle stays there, at its scale, no longer turned.
    pub direction: Option<[f64; 3]>,
    /// All of the model from above, at the largest scale in use that shows
    /// it, as a new viewport does.
    pub whole: bool,
    /// Units of the sheet for each model unit, its middle staying.
    pub factor: Option<f64>,
    /// The same as a scale says it, 50 for 1:50; refused when the drawing
    /// says no units.
    pub reduction: Option<f64>,
    /// Its visual style, by the application's name.
    pub visual_style: Option<String>,
    /// Whether what it shows is locked.
    pub locked: Option<bool>,
    /// Whether it shows anything.
    pub on: Option<bool>,
}

/// What STRETCH makes of a viewport.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum Stretched {
    /// None of its corners is taken: it stays.
    Not,
    /// All of them are: it moves, with what it shows.
    Whole,
    /// Another rectangle, what it shows staying where it is on the paper.
    To(Bounds2),
}

impl Document {
    /// Puts a viewport on the paper of the layout in front, on the current
    /// layer and over what is there. The layers that say so are frozen in
    /// it (AutoCAD's VP Freeze in new viewports).
    pub fn add_viewport(&mut self, new: &NewViewport) -> DocumentResult<EntityId> {
        let Space::Layout(layout) = self.current_space() else {
            return Err(DocumentError::UnsupportedOperation(
                "a viewport is made on the paper of a layout".to_owned(),
            ));
        };
        let frame = match new.edge {
            ViewportEdge::Object(edge) => self.new_edge(edge, layout)?,
            ViewportEdge::Frame(frame) => frame,
        };
        check_frame(frame)?;
        let (view, scale) = match &new.view {
            Some(view) => (*view, None),
            None => self.view_of_model(frame, layout)?,
        };
        check_view(view.direction, view.center, view.height)?;
        self.ensure_own(layout)?;
        let (style, mode) = self.style_to_keep(&new.visual_style)?;
        let mut made = Viewport::new();
        made.common.layer = self.current_layer_uncounted().name().to_owned();
        put_frame(&mut made, frame);
        put_view(&mut made, &view);
        (made.visual_style_handle, made.render_mode) = (style, mode);
        made.status.locked = new.locked;
        // As AutoCAD's: an axes' icon of its own.
        (made.status.ucs_icon_visible, made.status.ucs_icon_at_origin) = (true, true);
        made.ucs_per_viewport = true;
        made.frozen_layers = self
            .cad()
            .layers
            .iter()
            .filter(|layer| layer.flags.frozen_in_new_viewport)
            .map(|layer| layer.handle)
            .collect();
        let id = self.place(EntityType::Viewport(Box::new(made)))?.value();
        self.enlist_viewport(id, layout);
        if let ViewportEdge::Object(edge) = new.edge {
            self.give_edge(Handle::new(id), Handle::new(edge));
        }
        if let Some(scale) = scale {
            self.take_scale(id, scale);
        }
        Ok(id)
    }

    /// The box around all that is drawn in the model, seen from above;
    /// `None` when nothing is.
    pub fn model_bounds(&self) -> Option<Bounds2> {
        self.entity_bounds(Space::Model)
            .map(|(_, bounds)| bounds)
            .reduce(Bounds2::union)
    }

    /// The whole model from above in `frame` of the sheet of `layout`: at
    /// the largest scale in use at which it fits, or filling it when the
    /// drawing says no units. An empty model shows its limits. With it, the
    /// scale it is at: 50 for 1:50.
    fn view_of_model(
        &self,
        frame: Bounds2,
        layout: crate::layouts::LayoutId,
    ) -> DocumentResult<(KeptView, Option<f64>)> {
        let shown = match self.model_bounds() {
            Some(drawn) => drawn,
            None => {
                let (min, max) = self.limits();
                Bounds2::new(Point2::new(min.0, min.1)?, Point2::new(max.0, max.1)?)
            }
        };
        let room = (frame.width(), frame.height());
        let size = (shown.width(), shown.height());
        let unit = self.unit_of_sheet(layout).unwrap_or(1.0);
        let usual = self
            .usual_scale_for(size, room, unit)
            .zip(self.model_unit());
        let factor = match &usual {
            Some((scale, model)) => model / (scale.reduction * unit),
            None => {
                let fits = |room: f64, size: f64| if size > 0.0 { room / size } else { f64::MAX };
                let fitting = fits(room.0, size.0).min(fits(room.1, size.1)) * SHARE;
                // A point, or nothing: at its size.
                if fitting < f64::MAX * SHARE {
                    fitting
                } else {
                    1.0
                }
            }
        };
        let middle = shown.center();
        let view = KeptView {
            direction: [0.0, 0.0, 1.0],
            target: [0.0; 3],
            twist: 0.0,
            center: (middle.x(), middle.y()),
            height: frame.height() / factor,
        };
        Ok((view, usual.map(|(scale, _)| scale.reduction)))
    }

    /// `frame` of the sheet in front shared as `arrangement` says, with a
    /// gap between each two.
    pub fn viewport_frames(
        &self,
        frame: Bounds2,
        arrangement: ViewportLayout,
    ) -> DocumentResult<Vec<Bounds2>> {
        check_frame(frame)?;
        let unit = match self.space_in_front() {
            Space::Layout(id) => self.unit_of_sheet(id).unwrap_or(1.0),
            Space::Model => 1.0,
        };
        let (width, height) = (frame.width(), frame.height());
        let half = (GAP.0 / unit).min(GAP.1 * width.min(height)) / 2.0;
        let inner = |at: f64, by: f64| {
            if at <= 0.0 || at >= 1.0 { 0.0 } else { by }
        };
        arrangement
            .tiles()
            .into_iter()
            .map(|[x0, y0, x1, y1]| {
                let at = |x: f64, y: f64, sign: f64| {
                    Point2::new(
                        frame.min().x() + x * width + inner(x, half) * sign,
                        frame.min().y() + y * height + inner(y, half) * sign,
                    )
                };
                Ok(Bounds2::new(at(x0, y0, 1.0)?, at(x1, y1, -1.0)?))
            })
            .collect()
    }

    /// Changes the viewport `id` of a layout. Refused when there is none,
    /// when a number is not finite and positive, or for a new frame of one
    /// clipped to an object, whose edge that object is.
    pub fn change_viewport(&mut self, id: EntityId, change: &ViewportChange) -> DocumentResult<()> {
        let kept = self.window_of(id)?;
        let clipped = !kept.clip_boundary_handle.is_null();
        let mut changed = kept.clone();
        // A scale chosen for it, which the drawing's list then has.
        let mut scale = change.reduction;
        if let Some(frame) = change.frame {
            check_frame(frame)?;
            if clipped {
                return Err(DocumentError::UnsupportedOperation(
                    "the viewport is clipped to an object, which is its edge".to_owned(),
                ));
            }
            reframe(&mut changed, frame);
        }
        if change.whole {
            let (view, usual) = self.view_of_model(frame_of(&changed)?, self.sheet_of(kept)?)?;
            check_view(view.direction, view.center, view.height)?;
            put_view(&mut changed, &view);
            if change.view.is_none() && change.factor.is_none() {
                scale = scale.or(usual);
            }
        }
        if let Some(view) = &change.view {
            check_view(view.direction, view.center, view.height)?;
            put_view(&mut changed, view);
        }
        if let Some(direction) = change.direction {
            check_view(direction, (0.0, 0.0), changed.view_height)?;
            see_from(&mut changed, direction);
        }
        let factor = match change.reduction {
            Some(reduction) => Some(self.factor_of(kept, reduction)?),
            None => change.factor,
        };
        if let Some(factor) = factor {
            if !(factor.is_finite() && factor > 0.0) {
                return Err(GeometryError::OutOfRange { what: "scale" }.into());
            }
            let height = changed.height.abs() / factor;
            let center = (changed.view_center.x, changed.view_center.y);
            check_view([0.0, 0.0, 1.0], center, height)?;
            (changed.view_height, changed.custom_scale) = (height, factor);
        }
        if let Some(locked) = change.locked {
            changed.status.locked = locked;
        }
        if let Some(on) = change.on {
            (changed.status.is_on, changed.status.is_off) = (on, !on);
            // What the file said of it goes with it.
            changed.dxf_status = None;
        }
        if let Some(style) = &change.visual_style {
            (changed.visual_style_handle, changed.render_mode) = self.style_to_keep(style)?;
        }
        self.put_viewport(id, changed);
        if let Some(scale) = scale {
            self.take_scale(id, scale);
        }
        Ok(())
    }

    /// The viewport `id` was given the scale 1:`reduction`, by whoever chose
    /// it: the drawing's list has it, and its annotations are seen at it
    /// (ADR 0073 D3, D11). One that only came of a zoom, or of SCALE, does
    /// not pass by here.
    fn take_scale(&mut self, id: EntityId, reduction: f64) {
        self.enlist_scale(reduction);
        self.annotate_viewport_at(id, reduction);
    }

    /// Units of the sheet for each model unit at 1:`reduction` in
    /// `viewport`.
    fn factor_of(&self, viewport: &Viewport, reduction: f64) -> DocumentResult<f64> {
        let unit = self.unit_of_sheet(self.sheet_of(viewport)?);
        match self.model_unit().zip(unit) {
            Some((model, unit)) => Ok(model / (reduction * unit)),
            None => Err(DocumentError::UnsupportedOperation(
                "a scale needs the unit the model is drawn in".to_owned(),
            )),
        }
    }

    /// The layout whose sheet `viewport` is on.
    pub(crate) fn sheet_of(&self, viewport: &Viewport) -> DocumentResult<crate::layouts::LayoutId> {
        let mut layouts = self.layouts().into_iter();
        let found = layouts.find(|l| self.on_sheet(viewport, l.id));
        found
            .map(|l| l.id)
            .ok_or_else(|| DocumentError::EntityNotFound(viewport.common.handle.value()))
    }

    /// Moves, scales or mirrors the viewport `id` on its paper, as AutoCAD:
    /// what it shows goes with it. Scaled, it shows the same larger; locked,
    /// more of the model at the scale it had. One cannot be turned yet.
    pub(crate) fn transform_viewport(&mut self, id: EntityId, t: Transform2) -> DocumentResult<()> {
        let mut changed = self.window_of(id)?.clone();
        let center = t.apply_point(Point2::new(changed.center.x, changed.center.y)?);
        let [[a, b, _], [c, d, _]] = t.affine();
        let scale = t.scale_factor();
        let straight = b.abs().max(c.abs()) <= scale * 1e-9;
        // Turned half round, both its axes are reversed.
        if !straight || (a < 0.0 && d < 0.0) {
            return Err(DocumentError::UnsupportedOperation(
                "a viewport cannot be turned yet".to_owned(),
            ));
        }
        (changed.center.x, changed.center.y) = (center.x(), center.y());
        if scale != 1.0 {
            changed.width *= scale;
            changed.height *= scale;
            if changed.status.locked {
                changed.view_height *= scale;
            } else {
                changed.custom_scale *= scale;
            }
        }
        self.put_viewport(id, changed);
        Ok(())
    }

    /// What STRETCH makes of the viewport `id` when the corners of it
    /// inside `areas` move by `offset`.
    pub(crate) fn stretched_viewport(
        &self,
        id: EntityId,
        areas: &[CrossingArea],
        offset: Vector2,
    ) -> DocumentResult<Stretched> {
        let kept = self.window_of(id)?;
        let frame = frame_of(kept)?;
        let tolerance = arq_geometry::Tolerance::default();
        let corners = corners_of(frame)?;
        let inside = corners.map(|p| areas.iter().any(|area| area.contains(p, tolerance)));
        if !inside.contains(&true) {
            return Ok(Stretched::Not);
        }
        if !inside.contains(&false) {
            return Ok(Stretched::Whole);
        }
        let mut sides = [frame.min(), frame.max()].map(|p| [p.x(), p.y()]);
        let delta = [offset.x(), offset.y()];
        for axis in 0..2 {
            let moved = [0, 1].map(|end| (0..4).any(|i| inside[i] && corner_end(i, axis) == end));
            for end in 0..2 {
                // Both ends of a side taken along it: it does not change so.
                if moved[end] && !moved[1 - end] {
                    sides[end][axis] += delta[axis];
                }
            }
        }
        let [a, b] = sides;
        let stretched = Bounds2::new(Point2::new(a[0], a[1])?, Point2::new(b[0], b[1])?);
        check_frame(stretched)?;
        Ok(Stretched::To(stretched))
    }

    /// The corners of the viewport `id`, from the lower left one
    /// counterclockwise, and its middle: its grips. `None` for one that is
    /// clipped, whose edge is another object, but its middle.
    pub(crate) fn viewport_grip_points(
        &self,
        id: EntityId,
    ) -> Option<(Point2, Option<[Point2; 4]>)> {
        let kept = self.window_of(id).ok()?;
        let frame = frame_of(kept).ok()?;
        let clipped = !kept.clip_boundary_handle.is_null();
        let corners = (!clipped).then(|| corners_of(frame).ok()).flatten();
        Some((frame.center(), corners))
    }

    /// The rectangle of the viewport `id` with its corner `index` (from the
    /// lower left one, counterclockwise) at `point`, the opposite one where
    /// it is.
    pub fn viewport_with_corner(
        &self,
        id: EntityId,
        index: usize,
        point: Point2,
    ) -> DocumentResult<Bounds2> {
        let corners = corners_of(frame_of(self.window_of(id)?)?)?;
        let fixed = corners
            .get((index + 2) % 4)
            .filter(|_| index < 4)
            .ok_or(GeometryError::OutOfRange { what: "corner" })?;
        let frame = Bounds2::new(*fixed, point);
        check_frame(frame)?;
        Ok(frame)
    }

    /// The viewport `id` of a layout's sheet.
    pub(crate) fn window_of(&self, id: EntityId) -> DocumentResult<&Viewport> {
        match self.cad().get_entity(Handle::new(id)) {
            Some(EntityType::Viewport(viewport)) if self.is_window(viewport) => Ok(viewport),
            _ => Err(DocumentError::EntityNotFound(id)),
        }
    }

    /// Writes the viewport `id`, unless it is what it was.
    pub(crate) fn put_viewport(&mut self, id: EntityId, mut changed: Viewport) {
        if self.window_of(id).is_ok_and(|kept| *kept == changed) {
            return;
        }
        changed.common.raw_record = None;
        if let Some(EntityType::Viewport(kept)) = self.cad_mut().get_entity_mut(Handle::new(id)) {
            **kept = changed;
        }
    }

    /// Gives the sheet of `layout` the viewport that is its own, when no
    /// program has: its first one, whatever it is, is read as such.
    fn ensure_own(&mut self, layout: crate::layouts::LayoutId) -> DocumentResult<()> {
        let space = Space::Layout(layout);
        let block = self
            .space_block(space)
            .ok_or(DocumentError::LayoutNotFound(layout))?;
        if self.sheets_own(block).is_some() {
            return Ok(());
        }
        let owner = block.handle;
        let paper = self
            .layouts()
            .into_iter()
            .find(|l| l.id == layout)
            .and_then(|l| l.page.paper);
        let mut own = Viewport::new();
        own.id = 1;
        own.status = acadrust::entities::ViewportStatusFlags::default_on();
        own.common.owner_handle = owner;
        if let Some(paper) = paper {
            put_frame(&mut own, paper);
            own.view_center = own.center;
            own.view_height = own.height;
        }
        self.touch_structure();
        let handle = self
            .cad_mut()
            .add_entity(EntityType::Viewport(Box::new(own)))?;
        if let Some(ObjectType::Layout(kept)) = self.cad_mut().objects.get_mut(&Handle::new(layout))
        {
            kept.viewport = handle;
            kept.viewports.insert(0, handle);
        }
        Ok(())
    }

    /// Gives a viewport just put on the sheet of `layout` a number of its
    /// own there, and its place in the layout's list.
    pub(crate) fn enlist_viewport(&mut self, id: EntityId, layout: crate::layouts::LayoutId) {
        let handle = Handle::new(id);
        let numbers: Vec<i16> = self
            .cad()
            .entities()
            .filter_map(|e| match e {
                EntityType::Viewport(v) => Some(v),
                _ => None,
            })
            .filter(|v| v.common.handle != handle && self.on_sheet(v, layout))
            .map(|v| v.id)
            .collect();
        // 1 is the sheet's own.
        let number = (2..i16::MAX).find(|n| !numbers.contains(n)).unwrap_or(0);
        if let Some(EntityType::Viewport(v)) = self.cad_mut().get_entity_mut(handle) {
            (v.id, v.dxf_status) = (number, None);
        }
        self.touch_structure();
        if let Some(ObjectType::Layout(kept)) = self.cad_mut().objects.get_mut(&Handle::new(layout))
            && !kept.viewports.contains(&handle)
        {
            kept.viewports.push(handle);
        }
    }

    /// Takes a viewport being erased off its layout's list.
    pub(crate) fn strike_viewport(&mut self, id: EntityId) {
        let handle = Handle::new(id);
        let listed = self.cad().objects.iter().find_map(|(at, o)| match o {
            ObjectType::Layout(l) if l.viewports.contains(&handle) => Some(*at),
            _ => None,
        });
        let Some(at) = listed else {
            return;
        };
        self.touch_structure();
        if let Some(ObjectType::Layout(kept)) = self.cad_mut().objects.get_mut(&at) {
            kept.viewports.retain(|v| *v != handle);
        }
    }

    fn on_sheet(&self, viewport: &Viewport, layout: crate::layouts::LayoutId) -> bool {
        self.space_block(Space::Layout(layout))
            .is_some_and(|block| block.handle == viewport.common.owner_handle)
    }
}

/// Which end of `axis` corner `index` is at: 0 the lower, 1 the upper.
fn corner_end(index: usize, axis: usize) -> usize {
    let (x, y) = [(0, 0), (1, 0), (1, 1), (0, 1)][index];
    if axis == 0 { x } else { y }
}

fn corners_of(frame: Bounds2) -> DocumentResult<[Point2; 4]> {
    let (a, b) = (frame.min(), frame.max());
    Ok([a, Point2::new(b.x(), a.y())?, b, Point2::new(a.x(), b.y())?])
}

/// The sides of `frame`, as they are drawn.
pub(crate) fn sides_of(frame: Bounds2) -> DocumentResult<Vec<crate::drawing::Shape>> {
    let corners = corners_of(frame)?;
    (0..4)
        .map(|i| {
            let side = arq_geometry::Line::new(corners[i], corners[(i + 1) % 4])?;
            Ok(crate::drawing::Shape::Line(side))
        })
        .collect()
}

pub(crate) fn frame_of(viewport: &Viewport) -> DocumentResult<Bounds2> {
    let (c, w, h) = (
        viewport.center,
        viewport.width.abs() / 2.0,
        viewport.height.abs() / 2.0,
    );
    Ok(Bounds2::new(
        Point2::new(c.x - w, c.y - h)?,
        Point2::new(c.x + w, c.y + h)?,
    ))
}

/// Whether a viewport can be as small as `frame`.
pub(crate) fn is_large(frame: Bounds2) -> bool {
    let large = |side: f64| side.is_finite() && side >= THINNEST;
    large(frame.width()) && large(frame.height())
}

fn check_frame(frame: Bounds2) -> DocumentResult<()> {
    if is_large(frame) {
        Ok(())
    } else {
        Err(GeometryError::OutOfRange {
            what: "viewport size",
        }
        .into())
    }
}

fn put_frame(viewport: &mut Viewport, frame: Bounds2) {
    let middle = frame.center();
    (viewport.center.x, viewport.center.y) = (middle.x(), middle.y());
    (viewport.width, viewport.height) = (frame.width(), frame.height());
}

/// Another frame, what is seen in it staying where it is on the paper.
pub(crate) fn reframe(viewport: &mut Viewport, frame: Bounds2) {
    let (before, middle) = (viewport.center, frame.center());
    let factor = viewport.height.abs() / viewport.view_height.abs();
    if factor.is_finite() && factor > 0.0 {
        viewport.view_center.x += (middle.x() - before.x) / factor;
        viewport.view_center.y += (middle.y() - before.y) / factor;
        viewport.view_height = frame.height() / factor;
    }
    put_frame(viewport, frame);
}

fn put_view(viewport: &mut Viewport, view: &KeptView) {
    let vector = |[x, y, z]: [f64; 3]| Vector3::new(x, y, z);
    viewport.view_direction = vector(view.direction);
    viewport.view_target = vector(view.target);
    viewport.twist_angle = view.twist;
    viewport.view_center = Vector3::new(view.center.0, view.center.1, 0.0);
    viewport.view_height = view.height;
    viewport.custom_scale = viewport.height.abs() / view.height;
    viewport.status.perspective = false;
}

/// Has `viewport` see from `direction` the point it has in its middle.
fn see_from(viewport: &mut Viewport, direction: [f64; 3]) {
    let was = &viewport.view_direction;
    let (right, up) = plane_of([was.x, was.y, was.z], viewport.twist_angle);
    let (across, high) = (viewport.view_center.x, viewport.view_center.y);
    let target = &mut viewport.view_target;
    target.x += across * right[0] + high * up[0];
    target.y += across * right[1] + high * up[1];
    target.z += across * right[2] + high * up[2];
    viewport.view_direction = Vector3::new(direction[0], direction[1], direction[2]);
    viewport.view_center = Vector3::new(0.0, 0.0, 0.0);
    viewport.twist_angle = 0.0;
    viewport.status.perspective = false;
}

/// Which way across and up go in a view seen from `direction` and turned by
/// `twist`, by the format's arbitrary axis algorithm.
fn plane_of(direction: [f64; 3], twist: f64) -> ([f64; 3], [f64; 3]) {
    const NEAR: f64 = 1.0 / 64.0;
    let unit = |v: [f64; 3]| {
        let length = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
        v.map(|c| c / length)
    };
    let cross = |a: [f64; 3], b: [f64; 3]| {
        [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
    };
    let d = unit(direction);
    let flat = d[0].abs() < NEAR && d[1].abs() < NEAR;
    let hint = if flat {
        [0.0, 1.0, 0.0]
    } else {
        [0.0, 0.0, 1.0]
    };
    let right = unit(cross(hint, d));
    let up = cross(d, right);
    let (sin, cos) = twist.sin_cos();
    let mix = |a: f64, b: f64| [0, 1, 2].map(|i| a * right[i] + b * up[i]);
    (mix(cos, -sin), mix(sin, cos))
}

#[cfg(test)]
#[path = "viewports_tests.rs"]
mod tests;
