//! The boundary of a hatch of the drawing (ADR 0070 D5): read as the areas
//! it fills, given others, split into a hatch for each, made again as
//! objects; and EXPLODE, which turns its pattern into lines and points.
//!
//! A loop that stays is written as the file had it, with its ellipses and
//! splines, and not by the chords it is worked with.

use std::collections::BTreeSet;
use std::f64::consts::TAU;
use std::sync::Arc as Shared;

use acadrust::EntityType;
use acadrust::entities::{BoundaryEdge, BoundaryPath, BoundaryPathFlags, Hatch, HatchStyleType};
use acadrust::types::{Handle, Vector3};
use arq_geometry::{Arc, Geometry2, Islands, Line, PatternStroke, Point2, Tolerance};
use arq_kernel::{Body, ProfilePiece};

use crate::boundary::BoundaryKind;
use crate::document::Document;
use crate::drawing::{Shape, boundary_parts, path_parts};
use crate::entity::{EntityId, PolylineStyle};
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_areas::{
    AreaLoop, FoundArea, LoopKind, TURN, box_of, distinct_areas, enclosed, grouped, holds,
    inner_point, segments,
};
use crate::hatch_changed::refused;
use crate::hatch_follow::{copied_objects, follow_if_all_named, unfollow};
use crate::hatch_made::{joined, path_of, pixel_of, vector};
use crate::hatch_shapes::{islands_of, loops_of};
use crate::ocs::{PlanNormal, plan_normal};
use crate::translate::handle;

/// The most lines and points a hatch is exploded into.
const MOST_STROKES: usize = 100_000;

/// What the boundary of a hatch is, in the plan of the drawing.
struct Outline {
    normal: PlanNormal,
    height: f64,
    /// What it fills.
    areas: Vec<FoundArea>,
    /// The loops that bound none: those its style passes over, and those
    /// that are there twice, which fill nothing between them (of a text, the
    /// second).
    hidden: Vec<AreaLoop>,
}

impl Document {
    /// The areas hatch `id` fills, to change them with
    /// [`Self::change_hatch_area`]; none when it is no hatch, or not in the
    /// plan.
    pub fn areas_of_hatch(&self, id: EntityId) -> Vec<FoundArea> {
        self.hatch(id)
            .and_then(|hatch| self.outline(hatch))
            .map(|outline| outline.areas)
            .unwrap_or_default()
    }

    /// Makes hatch `id` fill `areas`, all else as it is; whether that
    /// changed it. The loops it had among them stay as they were. One that
    /// follows its objects follows those of `areas` from now on, if all are
    /// known.
    pub fn change_hatch_area(&mut self, id: EntityId, areas: &[FoundArea]) -> DocumentResult<bool> {
        let before = self.hatch(id).ok_or(DocumentError::EntityNotFound(id))?;
        let now = self.outline(before).ok_or_else(not_in_plan)?;
        let areas = distinct_areas(areas.to_vec());
        if areas.is_empty() {
            return Err(refused("a hatch needs an area to fill"));
        }
        if areas
            .iter()
            .any(|a| (a.height - now.height).abs() > Tolerance::DEFAULT.linear())
        {
            return Err(refused("the area is at another height than the hatch"));
        }
        let all: Vec<&FoundArea> = areas.iter().collect();
        let loops = joined(&all);
        let mut hatch = before.clone();
        let nested = |a: &&FoundArea| areas.iter().any(|b| !std::ptr::eq(*a, b) && a.is_within(b));
        if hatch.style == HatchStyleType::Outer && all.iter().any(nested) {
            // The outermost only would leave empty the one inside.
            hatch.style = HatchStyleType::Normal;
        }
        let gone: Vec<&AreaLoop> = now
            .areas
            .iter()
            .flat_map(|a| &a.loops)
            .filter(|one| !loops.iter().any(|other| other.is_same(one)))
            .collect();
        let had: usize = now.areas.iter().map(|a| a.loops.len()).sum();
        if gone.is_empty() && loops.len() == had {
            return Ok(false);
        }
        // What bounds nothing stays while all that is around it does.
        let hidden = now.hidden.iter().filter(|h| {
            let first = h.vertices[0].0;
            let out = |one: &&AreaLoop| one.is_same(h) || holds(&one.vertices, first);
            hatch.style == before.style && !gone.iter().any(out)
        });
        hatch.paths = loops
            .iter()
            .copied()
            .chain(hidden)
            .map(|one| match &one.kept {
                Some(path) => BoundaryPath::clone(path),
                None => path_of(&one.seen_from(now.normal)),
            })
            .collect();
        hatch.seed_points = areas
            .iter()
            .map(|a| vector(mapped(now.normal, a.seed)))
            .collect();
        hatch.pixel_size = pixel_of(&all);
        if before.is_associative {
            follow_if_all_named(&mut hatch);
        } else {
            unfollow(&mut hatch);
        }
        let named = |hatch: &Hatch| -> BTreeSet<Handle> {
            let paths = hatch.paths.iter();
            paths.flat_map(|p| p.boundary_handles.clone()).collect()
        };
        // Those that are no longer of its boundary.
        let objects = &named(before) - &named(&hatch);
        hatch.common.raw_record = None;
        let own = handle(id);
        let cad = self.cad_mut();
        for object in objects {
            let names = cad
                .get_entity(object)
                .is_some_and(|e| e.common().reactors.contains(&own));
            if names && let Some(entity) = cad.get_entity_mut(object) {
                entity.common_mut().reactors.retain(|h| *h != own);
            }
        }
        *cad.get_entity_mut(own).expect("read above") = EntityType::Hatch(Box::new(hatch));
        self.sync_entity(id);
        Ok(true)
    }

    /// Splits hatch `id` into one for each of the areas it fills, all alike:
    /// it keeps the first. The new ones; none when it fills only one.
    pub fn separate_hatch(&mut self, id: EntityId) -> DocumentResult<Vec<EntityId>> {
        let hatch = self.hatch(id).ok_or(DocumentError::EntityNotFound(id))?;
        let whole = EntityType::Hatch(Box::new(hatch.clone()));
        let objects = copied_objects(&whole, Some);
        let areas = self.outline(hatch).ok_or_else(not_in_plan)?.areas;
        let Some((first, others)) = areas.split_first() else {
            return Ok(Vec::new());
        };
        let mut made = Vec::with_capacity(others.len());
        for area in others {
            let copy = self.add_copy(whole.clone(), Handle::NULL)?;
            if let Some(objects) = objects.clone() {
                self.give_objects(handle(copy), objects);
            }
            self.change_hatch_area(copy, std::slice::from_ref(area))?;
            made.push(copy);
        }
        if !made.is_empty() {
            self.change_hatch_area(id, std::slice::from_ref(first))?;
        }
        Ok(made)
    }

    /// The boundary of hatch `id` as objects of the current layer: a `kind`
    /// for each loop, but those around texts. An ellipse is an ellipse, and
    /// a loop with a piece of one or a spline, its curves one by one; none
    /// of them can be a region yet. With `associate`, the hatch follows them
    /// from now on.
    pub fn make_hatch_boundary(
        &mut self,
        id: EntityId,
        kind: BoundaryKind,
        associate: bool,
    ) -> DocumentResult<Vec<EntityId>> {
        let hatch = self.hatch(id).ok_or(DocumentError::EntityNotFound(id))?;
        let normal = normal_of(hatch).ok_or_else(not_in_plan)?;
        let height = height_of(hatch, normal);
        let layer = self.current_layer_uncounted().name().to_owned();
        let read: Vec<_> = hatch
            .paths
            .iter()
            .zip(boundary_parts(hatch, normal))
            .enumerate()
            .filter(|(_, (path, _))| path.flags.bits() & BoundaryPathFlags::TEXTBOX.bits() == 0)
            .map(|(at, (path, parts))| {
                let curves = self.curves(&parts);
                let loops = loops_in(path, &curves, normal);
                (at, curves, loops)
            })
            .collect();
        // The texts it leaves clear are followed as they were.
        let mut objects: Vec<Vec<Handle>> = hatch
            .paths
            .iter()
            .map(|path| path.boundary_handles.clone())
            .collect();
        let mut made = Vec::new();
        for (at, curves, loops) in read {
            let before = made.len();
            let exact = !curves
                .iter()
                .any(|c| matches!(c, Geometry2::Ellipse(_) | Geometry2::Spline(_)));
            match kind {
                BoundaryKind::Region if !exact => {
                    return Err(refused(
                        "a boundary with ellipses or splines cannot be a region yet",
                    ));
                }
                BoundaryKind::Region => {
                    for one in loops {
                        let body = Body::region(&pieces(&one.vertices), height)
                            .map_err(|e| refused(&e.to_string()))?;
                        made.push(self.add_region_on(&body, &layer)?);
                    }
                }
                BoundaryKind::Polyline if exact => {
                    for one in loops {
                        let style = PolylineStyle {
                            elevation: height,
                            ..PolylineStyle::default()
                        };
                        made.push(self.add_polyline_with(&one.vertices, true, style)?);
                    }
                }
                BoundaryKind::Polyline => {
                    for curve in curves {
                        made.push(self.add_curve(&curve, height)?);
                    }
                }
            }
            objects[at] = made[before..].iter().map(|&id| handle(id)).collect();
        }
        if made.is_empty() {
            return Err(refused("the hatch has no boundary"));
        }
        if associate {
            self.give_objects(handle(id), objects);
        }
        Ok(made)
    }

    /// EXPLODE: the lines and points of hatch `id`'s pattern in its place,
    /// on its layer and with its color, linetype, lineweight and
    /// transparency. What a solid or a gradient fills has none, and it is
    /// refused.
    pub fn explode_hatch(&mut self, id: EntityId) -> DocumentResult<Vec<EntityId>> {
        let hatch = self.hatch(id).ok_or(DocumentError::EntityNotFound(id))?;
        let normal = normal_of(hatch).ok_or_else(not_in_plan)?;
        let height = height_of(hatch, normal);
        let mut common = hatch.common.clone();
        common.extended_data = acadrust::xdata::ExtendedData::default();
        let drawn = self.styled_drawing(&EntityType::Hatch(Box::new(hatch.clone())));
        let pattern = drawn.iter().find_map(|item| match &item.shape {
            Shape::Pattern(pattern) => Some(pattern),
            _ => None,
        });
        let pattern = pattern.ok_or_else(|| refused("the hatch has no lines to explode into"))?;
        let strokes = pattern
            .area
            .strokes(&pattern.lines, None, MOST_STROKES)
            .ok_or_else(|| refused("the pattern has too many lines to explode"))?;
        if strokes.is_empty() {
            return Err(refused("the hatch has no lines to explode into"));
        }
        let at = |p: Point2| Vector3::new(p.x(), p.y(), height);
        let mut made = Vec::with_capacity(strokes.len());
        for stroke in strokes {
            let mut part = match stroke {
                PatternStroke::Dash(a, b) => {
                    EntityType::Line(acadrust::entities::Line::from_points(at(a), at(b)))
                }
                PatternStroke::Dot(p) => {
                    let mut point = acadrust::entities::Point::new();
                    point.location = at(p);
                    EntityType::Point(point)
                }
            };
            *part.common_mut() = common.clone();
            made.push(self.add_copy(part, Handle::NULL)?);
        }
        self.delete_entity(id)?;
        Ok(made)
    }

    /// Hatch `id`; not an MPOLYGON, whose boundary is its own.
    pub(crate) fn hatch(&self, id: EntityId) -> Option<&Hatch> {
        match self.cad().get_entity(handle(id))? {
            EntityType::Hatch(hatch) if !hatch.is_mpolygon => Some(hatch),
            _ => None,
        }
    }

    fn curves(&self, parts: &[EntityType]) -> Vec<Geometry2> {
        parts
            .iter()
            .flat_map(|part| self.styled_drawing(part))
            .filter_map(|item| item.shape.curve())
            .collect()
    }

    /// The only loop `path`, one of `hatch`, has.
    pub(crate) fn loop_of_path(&self, path: &BoundaryPath, hatch: &Hatch) -> Option<AreaLoop> {
        let normal = normal_of(hatch)?;
        <[_; 1]>::try_from(self.loops_of_path(path, hatch, normal))
            .ok()
            .map(|[one]| one)
    }

    /// The loops of `path`, one of `hatch`. A polyline has its own in its
    /// vertices: only what other edges draw is needed.
    fn loops_of_path(
        &self,
        path: &BoundaryPath,
        hatch: &Hatch,
        normal: PlanNormal,
    ) -> Vec<AreaLoop> {
        let curves = match path.edges.as_slice() {
            [BoundaryEdge::Polyline(_)] => Vec::new(),
            _ => self.curves(&path_parts(path, hatch, normal)),
        };
        loops_in(path, &curves, normal)
    }

    /// Gives `hatch` a point in each of the areas it fills, those it had
    /// that are still in them first.
    pub(crate) fn place_seeds(&self, hatch: &mut Hatch) {
        let Some(outline) = self.outline(hatch) else {
            return;
        };
        let seeds = outline.areas.iter();
        hatch.seed_points = seeds
            .map(|a| vector(mapped(outline.normal, a.seed)))
            .collect();
        hatch.pixel_size = pixel_of(&outline.areas.iter().collect::<Vec<_>>());
    }

    fn outline(&self, hatch: &Hatch) -> Option<Outline> {
        let normal = normal_of(hatch)?;
        let height = height_of(hatch, normal);
        let (mut loops, mut texts) = (Vec::new(), Vec::new());
        for path in &hatch.paths {
            let mut read = self.loops_of_path(path, hatch, normal);
            if let [one] = read.as_mut_slice() {
                one.kept = Some(Shared::new(path.clone()));
            }
            if !hatch.is_associative {
                read.iter_mut().for_each(|one| one.objects.clear());
            }
            let is_text = path.flags.bits() & BoundaryPathFlags::TEXTBOX.bits() != 0;
            if is_text { &mut texts } else { &mut loops }.append(&mut read);
        }
        let islands = islands_of(hatch);
        let (loops, twice) = once(loops);
        let mut hidden = loops.clone();
        let mut areas: Vec<FoundArea> = grouped(loops, islands)
            .into_iter()
            .map(|loops| FoundArea {
                seed: loops[0].vertices[0].0,
                loops,
                height,
            })
            .collect();
        hidden.retain(|one| {
            let mut seen = areas.iter().flat_map(|a| &a.loops);
            !seen.any(|other| other.vertices == one.vertices)
        });
        hidden.extend(twice);
        for mut text in texts {
            text.kind = LoopKind::Text;
            text.depth = 1;
            match areas.iter_mut().find(|area| area.fills(text.vertices[0].0)) {
                Some(area)
                    if islands != Islands::Ignore
                        && !area.loops.iter().any(|one| one.is_same(&text)) =>
                {
                    area.loops.push(text);
                }
                _ => hidden.push(text),
            }
        }
        let seeds: Vec<Point2> = hatch
            .seed_points
            .iter()
            .filter_map(|p| Some(mapped(normal, Point2::new(p.x, p.y).ok()?)))
            .collect();
        for area in &mut areas {
            let filled = area.filled();
            let own = seeds
                .iter()
                .copied()
                .find(|&p| filled.as_ref().is_some_and(|f| f.contains(p)));
            if let Some(seed) = own.or_else(|| inner_point(filled.as_ref()?)) {
                area.seed = seed;
            }
        }
        Some(Outline {
            normal,
            height,
            areas,
            hidden,
        })
    }

    /// A curve of the plan as an object of the current layer.
    fn add_curve(&mut self, curve: &Geometry2, height: f64) -> DocumentResult<EntityId> {
        match curve {
            Geometry2::Ellipse(e) => self.add_ellipse(*e, height),
            Geometry2::Spline(s) => self.add_spline(s, height),
            Geometry2::Line(l) => self.add_open(&[(l.start(), 0.0), (l.end(), 0.0)], height),
            Geometry2::Arc(a) => {
                let bulge = (a.sweep() / 4.0).tan();
                self.add_open(&[(a.start_point(), bulge), (a.end_point(), 0.0)], height)
            }
            Geometry2::Circle(c) => {
                let half = [(c.point_at(0.0), 1.0), (c.point_at(0.5), 1.0)];
                let style = PolylineStyle {
                    elevation: height,
                    ..PolylineStyle::default()
                };
                self.add_polyline_with(&half, true, style)
            }
        }
    }

    fn add_open(&mut self, vertices: &[(Point2, f64)], height: f64) -> DocumentResult<EntityId> {
        let style = PolylineStyle {
            elevation: height,
            ..PolylineStyle::default()
        };
        self.add_polyline_with(vertices, false, style)
    }
}

impl AreaLoop {
    /// As it is in the plane of a hatch that looks to `normal`.
    pub(crate) fn seen_from(&self, normal: PlanNormal) -> Self {
        let mut own = self.clone();
        if normal == PlanNormal::Up {
            return own;
        }
        for (p, bulge) in &mut own.vertices {
            (*p, *bulge) = (mapped(normal, *p), -*bulge);
        }
        own.ellipse = own.ellipse.and_then(|e| {
            let axis = e.major_axis();
            let axis = arq_geometry::Vector2::new(-axis.x(), axis.y()).ok()?;
            let ratio = e.minor_axis().length() / axis.length();
            arq_geometry::Ellipse::new(mapped(normal, e.center()), axis, ratio, 0.0, TAU).ok()
        });
        own
    }
}

fn not_in_plan() -> DocumentError {
    refused("the hatch is not in the plan of the drawing")
}

pub(crate) fn normal_of(hatch: &Hatch) -> Option<PlanNormal> {
    plan_normal(hatch.normal.x, hatch.normal.y, hatch.normal.z)
}

pub(crate) fn height_of(hatch: &Hatch, normal: PlanNormal) -> f64 {
    normal.map_point(0.0, 0.0, hatch.elevation).2
}

fn mapped(normal: PlanNormal, p: Point2) -> Point2 {
    let (x, y, _) = normal.map_point(p.x(), p.y(), 0.0);
    Point2::new(x, y).expect("finite, as it was")
}

/// The closed loops of `path`, whose curves are `curves` in the plan: those
/// of a polyline by its own vertices, and an ellipse or a spline by the
/// chords the areas of HATCH have.
fn loops_in(path: &BoundaryPath, curves: &[Geometry2], normal: PlanNormal) -> Vec<AreaLoop> {
    let one = |vertices, ellipse| AreaLoop {
        kind: LoopKind::Outer,
        depth: 0,
        vertices,
        ellipse,
        kept: None,
        objects: path.boundary_handles.iter().map(|h| h.value()).collect(),
    };
    if let [BoundaryEdge::Polyline(line)] = path.edges.as_slice() {
        let turn = if normal == PlanNormal::Down {
            -1.0
        } else {
            1.0
        };
        let mut vertices: Vec<(Point2, f64)> = Vec::with_capacity(line.vertices.len());
        for v in &line.vertices {
            let Ok(p) = Point2::new(v.x, v.y) else {
                continue;
            };
            let bulge = if v.z.is_finite() { v.z * turn } else { 0.0 };
            let p = mapped(normal, p);
            match vertices.last_mut() {
                Some(last) if last.0 == p => last.1 = bulge,
                _ => vertices.push((p, bulge)),
            }
        }
        if vertices.len() > 1 && vertices.first().map(|v| v.0) == vertices.last().map(|v| v.0) {
            vertices.pop();
        }
        return if vertices.len() > 1 {
            vec![one(vertices, None)]
        } else {
            Vec::new()
        };
    }
    let whole = match curves {
        [Geometry2::Ellipse(e)] if e.ends().is_none() => Some(*e),
        _ => None,
    };
    let chords: Vec<Geometry2> = curves
        .iter()
        .flat_map(|curve| match curve {
            Geometry2::Ellipse(_) | Geometry2::Spline(_) => {
                crate::pattern_objects::chords_of(curve, TURN)
                    .iter()
                    .filter_map(|c| Line::new(c.start, c.end).ok().map(Geometry2::Line))
                    .collect()
            }
            _ => vec![curve.clone()],
        })
        .collect();
    loops_of(&chords)
        .into_iter()
        .map(without_specks)
        .filter(|vertices| vertices.len() > 1)
        .map(|vertices| one(whole_arcs(vertices), whole))
        .collect()
}

/// `vertices` without the sides that only join two pieces of a file whose
/// ends are not the same to the last digit.
fn without_specks(vertices: Vec<(Point2, f64)>) -> Vec<(Point2, f64)> {
    let near = Tolerance::DEFAULT.linear();
    let speck = |n: usize| {
        let (a, bulge) = vertices[n];
        bulge == 0.0 && a.distance_to(vertices[(n + 1) % vertices.len()].0) <= near
    };
    let kept = (0..vertices.len()).filter(|&n| !speck(n));
    kept.map(|n| vertices[n]).collect()
}

/// Those of `loops` that are there once, and those that are there twice: a
/// file may have a loop and the same as its island.
fn once(loops: Vec<AreaLoop>) -> (Vec<AreaLoop>, Vec<AreaLoop>) {
    let (mut single, mut twice): (Vec<AreaLoop>, Vec<AreaLoop>) = (Vec::new(), Vec::new());
    for one in loops {
        match single.iter().position(|other| other.is_same(&one)) {
            Some(place) => twice.extend([single.remove(place), one]),
            None => single.push(one),
        }
    }
    (single, twice)
}

/// `vertices` with each arc that was split in its middle whole again.
fn whole_arcs(mut vertices: Vec<(Point2, f64)>) -> Vec<(Point2, f64)> {
    let count = vertices.len();
    if count < 3 {
        return vertices;
    }
    let near = Tolerance::DEFAULT.linear();
    // The bulge of the arc that starts at `at`, if the next is its middle.
    let whole = |of: &[(Point2, f64)], at: usize| {
        let ((a, bulge), (middle, next)) = (of[at], of[(at + 1) % count]);
        if bulge == 0.0 || next != bulge {
            return None;
        }
        let whole = (2.0 * bulge.atan()).tan();
        let (arc, _) = Arc::from_bulge(a, of[(at + 2) % count].0, whole).ok()?;
        let off = arc.midpoint().distance_to(middle);
        (off <= near * arc.radius().max(1.0)).then_some(whole)
    };
    if whole(&vertices, count - 1).is_some() && whole(&vertices, 0).is_none() {
        // It starts in the middle of one.
        vertices.rotate_right(1);
    }
    let mut out: Vec<(Point2, f64)> = Vec::with_capacity(count);
    let mut at = 0;
    while at < count {
        let (a, bulge) = vertices[at];
        let half = if at + 1 < count {
            whole(&vertices, at)
        } else {
            None
        };
        out.push((a, half.unwrap_or(bulge)));
        at += if half.is_some() { 2 } else { 1 };
    }
    out
}

/// A closed outline as the kernel's profile pieces.
fn pieces(vertices: &[(Point2, f64)]) -> Vec<ProfilePiece> {
    segments(vertices)
        .zip(vertices)
        .filter_map(|(side, (_, bulge))| {
            Some(ProfilePiece {
                curve: side?,
                backward: *bulge < 0.0,
            })
        })
        .collect()
}

/// Whether two closed outlines are one, whichever corners each has on it: a
/// file's boundary and the one found now among the same objects may be
/// split at other points.
pub(crate) fn same_shape(a: &[(Point2, f64)], b: &[(Point2, f64)]) -> bool {
    if a == b {
        return !a.is_empty();
    }
    let (Some(own), Some(other)) = (box_of(a), box_of(b)) else {
        return false;
    };
    let side = own.width().max(own.height());
    let near = Tolerance::DEFAULT.linear().max(1e-7 * side);
    if own.min().distance_to(other.min()) > near || own.max().distance_to(other.max()) > near {
        return false;
    }
    if (enclosed(a) - enclosed(b)).abs() > 4.0 * near * side {
        return false;
    }
    let lies = |one: &[(Point2, f64)], on: &[(Point2, f64)]| {
        let sides: Vec<Geometry2> = segments(on).flatten().collect();
        let touches = |p: Point2| sides.iter().any(|s| s.distance_to(p) <= near);
        segments(one).flatten().all(|s| {
            let (start, middle) = match &s {
                Geometry2::Arc(arc) => (arc.start_point(), arc.midpoint()),
                Geometry2::Line(line) => (line.start(), line.start().midpoint(line.end())),
                _ => return false,
            };
            touches(start) && touches(middle)
        })
    };
    lies(a, b) && lies(b, a)
}

#[cfg(test)]
#[path = "hatch_boundary_tests.rs"]
mod tests;
