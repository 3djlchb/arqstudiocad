//! The annotations a viewport leaves out, for they lack the scale it shows
//! them at (ADR 0073 D4): which they are, and where they would be with it.
//! Giving it to them is `object_scales`'.
//!
//! Only those that would be seen are said: with the scale, some of their box
//! would come within the viewport, or within the object it is clipped to, and
//! their layer shows there.

use std::collections::HashSet;

use acadrust::EntityType;
use arq_geometry::{Bounds2, Geometry2, HatchArea, Line, Point2, Tolerance};

use crate::annotation::{CurrentScale, look_for, nearest};
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::kept_view::view_axes;
use crate::layouts::Space;
use crate::pick::in_triangle;
use crate::scales::same;
use crate::seen::LayerLooks;
use crate::translate::whole_grip;

const TOL: Tolerance = Tolerance::DEFAULT;
/// How many annotations are pointed at with their letters.
const READ: usize = 200;

/// What a viewport of a layout shows of the model's annotations.
#[derive(Clone, Debug, PartialEq)]
pub struct ScalesThrough {
    /// The scale it shows them at, as small as it really is.
    pub scale: CurrentScale,
    /// Whether it is one of the drawing's list, and not what a zoom left.
    pub listed: bool,
    /// How many are seen.
    pub with: usize,
    /// Those that lack it and can be given it.
    pub lacking: Vec<EntityId>,
    /// Those that lack it and cannot: of a kind not made at another scale
    /// yet.
    pub unable: Vec<EntityId>,
}

/// What a viewport shows of the model, on its sheet.
struct Window {
    /// Across it and up it, in the model.
    axes: ([f64; 3], [f64; 3]),
    /// What of them is in its middle.
    middle: (f64, f64),
    /// Units of the sheet for one of the model.
    factor: f64,
    /// Its middle on the sheet.
    center: (f64, f64),
    /// Its own rectangle.
    place: Bounds2,
    /// What it is clipped to, when it is not that.
    shape: Option<HatchArea>,
}

impl Window {
    /// Where the point `p` of the model is on the sheet.
    fn on_sheet(&self, p: [f64; 3]) -> Option<Point2> {
        let along = |axis: [f64; 3]| p[0] * axis[0] + p[1] * axis[1] + p[2] * axis[2];
        let x = self.center.0 + (along(self.axes.0) - self.middle.0) * self.factor;
        let y = self.center.1 + (along(self.axes.1) - self.middle.1) * self.factor;
        Point2::new(x, y).ok()
    }

    /// Whether some of the box `b`, level at `height`, is seen through it.
    fn shows(&self, b: Bounds2, height: f64) -> bool {
        let corners = b.corners().map(|p| self.on_sheet([p.x(), p.y(), height]));
        let [Some(p), Some(q), Some(r), Some(s)] = corners else {
            return false;
        };
        let there = [p, q, r, s];
        let around = Bounds2::from_points(there).expect("four corners");
        if !around.intersects(self.place, TOL) {
            return false;
        }
        let outlines = match &self.shape {
            Some(shape) => shape.filled(0.0).outlines.clone(),
            None => vec![self.place.corners().to_vec()],
        };
        let inside = |p: Point2| match &self.shape {
            Some(shape) => shape.contains(p),
            None => self.place.contains_point(p, TOL),
        };
        let covers = |p: Point2| {
            in_triangle([there[0], there[1], there[2]], p)
                || in_triangle([there[0], there[2], there[3]], p)
        };
        there.into_iter().any(inside)
            || outlines.iter().flatten().any(|p| covers(*p))
            || outlines.iter().any(|outline| cross(outline, &there))
    }
}

/// Whether some side of one closed outline crosses one of the other.
fn cross(a: &[Point2], b: &[Point2]) -> bool {
    let sides = |of: &[Point2]| -> Vec<Geometry2> {
        let next = of.iter().cycle().skip(1);
        let side = |(p, q): (&Point2, &Point2)| Line::new(*p, *q).ok().map(Geometry2::from);
        of.iter().zip(next).filter_map(side).collect()
    };
    let others = sides(b);
    let meets = |side: &Geometry2| {
        let mut others = others.iter();
        others.any(|other| !arq_geometry::intersect(side, other, TOL).is_empty())
    };
    sides(a).iter().any(meets)
}

impl Document {
    /// What the viewport `id` of a layout shows of the annotations, and
    /// which it leaves out for lack of its scale. One that shows nothing
    /// leaves nothing out.
    pub fn scales_through(&self, id: EntityId) -> DocumentResult<ScalesThrough> {
        let sight = {
            self.window_of(id)?;
            self.viewport_annotations_seen(id)
        };
        let kept = sight
            .scale
            .and_then(|h| self.kept_scale(acadrust::Handle::new(h)));
        let mut seen = ScalesThrough {
            scale: CurrentScale {
                name: self.scale_of_size(sight.size, kept).name,
                reduction: sight.size * self.scale_measure(),
            },
            listed: sight.scale.is_some(),
            with: 0,
            lacking: Vec::new(),
            unable: Vec::new(),
        };
        let Some(window) = self.what_it_shows(id)? else {
            return Ok(seen);
        };
        for (e, looks) in self.annotations_on(&self.layer_looks(id)) {
            let has = look_for(&looks, &sight);
            let Some(at) = has.or_else(|| nearest(&looks, sight.size)) else {
                continue;
            };
            let there = self.box_at(e, looks[at].size, sight.size);
            if !there.is_some_and(|(b, height)| window.shows(b, height)) {
                continue;
            }
            let id = e.common().handle.value();
            if has.is_some() {
                seen.with += 1;
            } else if self.takes_scale(e, sight.size) {
                seen.lacking.push(id);
            } else {
                seen.unable.push(id);
            }
        }
        Ok(seen)
    }

    /// The model's annotations that lack the scale the viewport `id` shows
    /// them at, or with none the model's current one: all of those on layers
    /// that show, wherever they are; and what that scale really is, to give
    /// it to them.
    pub fn annotations_without(
        &self,
        id: Option<EntityId>,
    ) -> DocumentResult<(f64, Vec<EntityId>)> {
        let size = match id {
            Some(id) => {
                self.window_of(id)?;
                self.viewport_annotations_seen(id).size
            }
            None => self.current_size(),
        };
        let lacking = self
            .annotations_on(&LayerLooks::default())
            .filter(|(_, looks)| !looks.iter().any(|look| same(look.size, size)))
            .map(|(e, _)| e.common().handle.value())
            .collect();
        Ok((size * self.scale_measure(), lacking))
    }

    /// What each of the annotations `ids` would draw through the viewport
    /// `id` with the scale it shows them at, to be pointed at; its texts
    /// with their boxes, and only those when they are too many to be read.
    /// Nothing for one that cannot be given it.
    pub fn places_given(&self, id: EntityId, ids: &[EntityId]) -> DocumentResult<Vec<Vec<Shape>>> {
        self.window_of(id)?;
        let size = self.viewport_annotations_seen(id).size;
        let mut given = self.snapshot();
        for id in ids {
            given.give_scale(*id, size)?;
        }
        let read = ids.len() <= READ;
        let drawn = |id: &EntityId| given.outline_at(*id, size, read);
        Ok(ids.iter().map(drawn).collect())
    }

    /// The model's annotative objects on layers that show, as `layers` has
    /// them, and their scales.
    fn annotations_on(
        &self,
        layers: &LayerLooks,
    ) -> impl Iterator<Item = (&EntityType, Vec<crate::annotation::Look<'_>>)> {
        let shown: HashSet<String> = self
            .layers_seen(layers)
            .into_iter()
            .filter(|layer| layer.is_visible() && !layer.is_frozen())
            .map(|layer| layer.name().to_lowercase())
            .collect();
        self.entities_in(Space::Model).filter_map(move |e| {
            let looks = self.looks_of(e.common());
            let here = !looks.is_empty()
                && !e.as_entity().is_invisible()
                && shown.contains(&e.common().layer.to_lowercase());
            here.then_some((e, looks))
        })
    }

    /// What the viewport `id` shows of the model; none when it is off or in
    /// perspective, which is not drawn.
    fn what_it_shows(&self, id: EntityId) -> DocumentResult<Option<Window>> {
        let kept = self.window_of(id)?;
        let unit = self.unit_of_sheet(self.sheet_of(kept)?).unwrap_or(1.0);
        let place = crate::viewports::frame_of(kept)?;
        let viewport = self.read_viewport(kept, unit);
        let factor = viewport.factor();
        let Some(factor) = factor.filter(|_| viewport.on && !viewport.perspective) else {
            return Ok(None);
        };
        let view = viewport.view;
        let Some(axes) = view_axes(view.direction, view.twist) else {
            return Ok(None);
        };
        // The middle of the view is kept from its target.
        let aim = |axis: [f64; 3]| (0..3).map(|i| view.target[i] * axis[i]).sum::<f64>();
        Ok(Some(Window {
            axes,
            middle: (view.center.0 + aim(axes.0), view.center.1 + aim(axes.1)),
            factor,
            center: viewport.center,
            place,
            shape: self.viewport_shape(id),
        }))
    }

    /// The box `e` would have at the scale of the size `to`, being as at the
    /// one of the size `from`, which it has; and how high it lies. A text or
    /// a block grows about where it is placed; what grows of a dimension is
    /// its text and its arrows, and its box stays as it is.
    fn box_at(&self, e: &EntityType, from: f64, to: f64) -> Option<(Bounds2, f64)> {
        let there = self.entity_at_size(e, from)?;
        let drawn = self
            .block_extent(&there)
            .or_else(|| crate::translate::bounds_of(&there))?;
        let height = match &there {
            EntityType::Text(text) => text.insertion_point.z,
            EntityType::MText(text) => text.insertion_point.z,
            EntityType::Insert(insert) => insert.insert_point.z,
            _ => 0.0,
        };
        let grown = match whole_grip(&there) {
            Some((_, at)) if !same(from, to) => {
                let larger = to / from;
                let away = |p: Point2| {
                    let x = at.x() + (p.x() - at.x()) * larger;
                    Point2::new(x, at.y() + (p.y() - at.y()) * larger).ok()
                };
                Bounds2::new(away(drawn.min())?, away(drawn.max())?)
            }
            _ => drawn,
        };
        Some((grown, height))
    }
}

#[cfg(test)]
#[path = "missing_scales_tests.rs"]
mod tests;
