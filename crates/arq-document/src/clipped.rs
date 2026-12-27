//! Viewports clipped to an object (ADR 0072 D4): a closed curve on the same
//! sheet is the edge. Both are one thing to whoever draws: they are moved,
//! copied and erased together. The viewport's own rectangle is the box
//! around its edge, and follows it when it changes, in the same change (ADR
//! 0056 D2); without an edge that closes, a plain rectangle is left.
//!
//! The edge names the viewport among its reactors, as AutoCAD writes it.

use std::collections::BTreeSet;

use acadrust::entities::{EntityType, Viewport};
use acadrust::{CadDocument, Handle};
use arq_geometry::{Bounds2, HatchArea, Tolerance};

use crate::associativity::{Link, LinkKind};
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{LayoutId, Space};
use crate::regions::Part;
use crate::translate::{handle, read_entity};
use crate::viewports::{frame_of, is_large, reframe};

/// How different, for its size, a frame may be and still be the same one.
const SAME: f64 = 1e-9;

/// The edge `viewport` follows: `None` for a plain rectangle, or when the
/// edge is not there or could close a circle by following others itself.
pub(crate) fn link_of(cad: &CadDocument, viewport: &Viewport) -> Option<Link> {
    let edge = viewport.clip_boundary_handle;
    if edge.is_null() {
        return None;
    }
    let object = cad.get_entity(edge)?;
    if matches!(
        object,
        EntityType::Hatch(_) | EntityType::Dimension(_) | EntityType::Viewport(_)
    ) {
        return None;
    }
    let own = viewport.common.handle;
    Some(Link {
        kind: LinkKind::Viewport,
        dependent: own,
        association: own,
        references: vec![edge],
    })
}

/// `viewport` as a plain rectangle.
pub(crate) fn unclip(viewport: &mut Viewport) {
    clip_to(viewport, Handle::NULL);
}

/// `viewport` clipped to `edge`, or to nothing when it is null.
fn clip_to(viewport: &mut Viewport, edge: Handle) {
    if viewport.clip_boundary_handle == edge {
        return;
    }
    viewport.clip_boundary_handle = edge;
    viewport.status.non_rectangular_clipping = !edge.is_null();
    // What the file said of it goes with it.
    viewport.dxf_status = None;
    viewport.common.raw_record = None;
}

/// The copy of the edge of `viewport`, if it is clipped and its edge was
/// copied.
pub(crate) fn copied_edge(
    viewport: &EntityType,
    copies: impl Fn(Handle) -> Option<Handle>,
) -> Option<Handle> {
    match viewport {
        EntityType::Viewport(v) if !v.clip_boundary_handle.is_null() => {
            copies(v.clip_boundary_handle)
        }
        _ => None,
    }
}

impl Document {
    /// What is inside the object `id`, when it closes: a polyline, a
    /// circle, an ellipse, a spline or a region that does; `None` for
    /// anything else.
    fn closed_area(&self, id: EntityId) -> Option<HatchArea> {
        let raw = self.cad().get_entity(handle(id))?;
        let closes = match Self::region_part_as(raw, &read_entity(raw)).ok()? {
            Part::Runs(runs, _) => {
                let (first, last) = (runs.first()?, runs.last()?);
                let near = Tolerance::DEFAULT.linear();
                first.start().distance_to(last.end()) <= near
            }
            Part::Rejected => true,
            Part::Ignored => match raw {
                EntityType::Region(_) => true,
                EntityType::Polyline2D(p) => p.is_closed(),
                _ => false,
            },
        };
        closes.then(|| self.area_of(id)).flatten()
    }

    /// The box around the object `id` of the sheet of `layout`, to be the
    /// edge of a new viewport. Refused for one that is not there, does not
    /// close, or is the edge of another already.
    pub(crate) fn new_edge(&self, id: EntityId, layout: LayoutId) -> DocumentResult<Bounds2> {
        let sheet = self.space_block(Space::Layout(layout)).map(|b| b.handle);
        let on_it = |e: &&EntityType| Some(e.common().owner_handle) == sheet;
        self.cad()
            .get_entity(handle(id))
            .filter(on_it)
            .ok_or(DocumentError::EntityNotFound(id))?;
        let taken = |e: &EntityType| matches!(e, EntityType::Viewport(v) if v.clip_boundary_handle == handle(id));
        if self.entities_in(Space::Layout(layout)).any(taken) {
            return Err(DocumentError::UnsupportedOperation(
                "the object is the edge of another viewport".to_owned(),
            ));
        }
        let frame = self.closed_area(id).map(|area| area.bounds());
        frame
            .filter(|f| is_large(*f))
            .ok_or(DocumentError::UnsupportedOperation(
                "a viewport is clipped to a closed object".to_owned(),
            ))
    }

    /// Whether the object `id` of the sheet in front can be the edge of a
    /// new viewport.
    pub fn can_be_edge(&self, id: EntityId) -> bool {
        match self.current_space() {
            Space::Layout(layout) => self.new_edge(id, layout).is_ok(),
            Space::Model => false,
        }
    }

    /// `ids`, each once and in their order, and with each viewport clipped
    /// among them its edge, and with each edge its viewport: what is done
    /// to one is done to both.
    pub fn with_edges(&self, ids: &[EntityId]) -> Vec<EntityId> {
        let mut seen = BTreeSet::new();
        let mut all: Vec<EntityId> = ids.iter().copied().filter(|id| seen.insert(*id)).collect();
        for (viewport, edge) in self.clipped_pairs() {
            for (one, other) in [(viewport, edge), (edge, viewport)] {
                if seen.contains(&one) && seen.insert(other) {
                    all.push(other);
                }
            }
        }
        all
    }

    /// The viewports clipped of the current space, each with its edge.
    pub fn clipped_pairs(&self) -> Vec<(EntityId, EntityId)> {
        let space = self.current_space();
        if space == Space::Model {
            return Vec::new();
        }
        let pair = |e: &EntityType| match e {
            EntityType::Viewport(v) => {
                let edge = v.clip_boundary_handle;
                self.cad().get_entity(edge)?;
                Some((v.common.handle.value(), edge.value()))
            }
            _ => None,
        };
        self.entities_in(space).filter_map(pair).collect()
    }

    /// Has the viewport of `link` follow its edge; whether it still can.
    /// What it shows stays where it is on the paper; it goes with an edge
    /// that was only moved.
    pub(crate) fn follow_edge(&mut self, link: &Link) -> DocumentResult<bool> {
        let (id, edge) = (link.dependent.value(), link.references[0].value());
        let Ok(kept) = self.window_of(id) else {
            return Ok(true); // lost in a block: as it was read
        };
        let frame = self.closed_area(edge).map(|area| area.bounds());
        let Some(frame) = frame.filter(|f| is_large(*f)) else {
            return Ok(false);
        };
        let before = frame_of(kept)?;
        let far = [before.min(), before.max(), frame.min(), frame.max()]
            .iter()
            .fold(0.0_f64, |far, p| far.max(p.x().abs()).max(p.y().abs()));
        let same = |a: f64, b: f64| (a - b).abs() <= far * SAME;
        let sized = same(before.width(), frame.width()) && same(before.height(), frame.height());
        let (was, middle) = (before.center(), frame.center());
        if sized && same(was.x(), middle.x()) && same(was.y(), middle.y()) {
            return Ok(true);
        }
        let mut changed = kept.clone();
        if sized {
            (changed.center.x, changed.center.y) = (middle.x(), middle.y());
        } else {
            reframe(&mut changed, frame);
        }
        self.put_viewport(id, changed);
        Ok(true)
    }

    /// Clips the viewport `at`, of a layout or just copied to one, to
    /// `edge`, which names it from now on.
    pub(crate) fn give_edge(&mut self, at: Handle, edge: Handle) {
        let cad = self.cad_mut();
        if let Some(EntityType::Viewport(v)) = cad.get_entity_mut(at) {
            clip_to(v, edge);
        }
        if let Some(edge) = cad.get_entity_mut(edge) {
            let common = edge.common_mut();
            if !common.reactors.contains(&at) {
                common.reactors.push(at);
                common.raw_record = None;
            }
        }
    }
}

#[cfg(test)]
#[path = "clipped_tests.rs"]
mod tests;
