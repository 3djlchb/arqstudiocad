//! Fitting a sheet's viewports to another paper (ADR 0074 D11, C4): moved
//! and trimmed, as they were on the one before, at the scale they had.

use acadrust::entities::{EntityType, Viewport};
use arq_geometry::{Bounds2, Point2, Transform2, Vector2};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{LayoutId, Page, Space};
use crate::viewports::{ViewportChange, frame_of};

/// How far out of what is printed, in millimetres, is still in it.
const SLACK: f64 = 0.6;

impl Page {
    /// What of the paper the printer reaches, on the sheet; `None` without
    /// a size.
    pub fn printable(&self) -> Option<Bounds2> {
        let paper = self.paper?;
        let [left, bottom, right, top] = self.margins.map(|margin| margin / self.unit);
        let from = Point2::new(paper.min().x() + left, paper.min().y() + bottom).ok()?;
        let to = Point2::new(paper.max().x() - right, paper.max().y() - top).ok()?;
        (from.x() < to.x() && from.y() < to.y()).then(|| Bounds2::new(from, to))
    }
}

impl Document {
    /// The viewports of the layout `id`, but the sheet's own.
    fn windows_on(&self, id: LayoutId) -> impl Iterator<Item = &Viewport> {
        self.entities_in(Space::Layout(id))
            .filter_map(|entity| match entity {
                EntityType::Viewport(viewport) => Some(&**viewport),
                _ => None,
            })
    }

    /// The viewports of the layout `id` that a part of falls out of what is
    /// printed of its paper.
    pub fn viewports_cut(&self, id: LayoutId) -> DocumentResult<Vec<EntityId>> {
        let page = self
            .layout(id)
            .ok_or(DocumentError::LayoutNotFound(id))?
            .page;
        let Some(room) = page.printable() else {
            return Ok(Vec::new());
        };
        let slack = SLACK / page.unit;
        let cut = |frame: Bounds2| {
            frame.min().x() < room.min().x() - slack
                || frame.min().y() < room.min().y() - slack
                || frame.max().x() > room.max().x() + slack
                || frame.max().y() > room.max().y() + slack
        };
        Ok(self
            .windows_on(id)
            .filter(|viewport| frame_of(viewport).is_ok_and(cut))
            .map(|viewport| viewport.common.handle.value())
            .collect())
    }

    /// Puts the viewports of the layout `id` in what is printed of its paper
    /// as they were in `before`, what was printed of another: each moved,
    /// with what it shows, and trimmed around its middle, at the scale it
    /// had. One clipped to an object, whose edge that is, is only moved, and
    /// the object with it. `into` is the part of the paper they fill, when
    /// it is not all that is printed.
    pub fn fit_viewports(
        &mut self,
        id: LayoutId,
        before: Bounds2,
        into: Option<Bounds2>,
    ) -> DocumentResult<()> {
        let page = self
            .layout(id)
            .ok_or(DocumentError::LayoutNotFound(id))?
            .page;
        let Some(room) = into.or_else(|| page.printable()) else {
            return Ok(());
        };
        if !(before.width() > 0.0 && before.height() > 0.0) {
            return Err(arq_geometry::GeometryError::OutOfRange {
                what: "printable area",
            }
            .into());
        }
        let (across, up) = (
            room.width() / before.width(),
            room.height() / before.height(),
        );
        let there = |p: Point2| {
            Point2::new(
                room.min().x() + (p.x() - before.min().x()) * across,
                room.min().y() + (p.y() - before.min().y()) * up,
            )
        };
        let windows = self
            .windows_on(id)
            .map(|viewport| {
                let clip = viewport.clip_boundary_handle;
                let frame = frame_of(viewport)?;
                Ok((viewport.common.handle.value(), clip, frame))
            })
            .collect::<DocumentResult<Vec<_>>>()?;
        for (viewport, clip, frame) in windows {
            let fitted = Bounds2::new(there(frame.min())?, there(frame.max())?);
            let (from, to) = (frame.center(), fitted.center());
            let moved =
                Transform2::translation(Vector2::new(to.x() - from.x(), to.y() - from.y())?);
            if clip.is_null() || self.cad().get_entity(clip).is_none() {
                self.transform_viewport(viewport, moved)?;
                let change = ViewportChange {
                    frame: Some(fitted),
                    ..ViewportChange::default()
                };
                self.change_viewport(viewport, &change)?;
            } else {
                self.transform_entity(viewport, moved)?;
                self.transform_entity(clip.value(), moved)?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "page_fit_tests.rs"]
mod tests;
