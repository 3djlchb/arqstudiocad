//! Associative hatches (ADR 0070 D6): a hatch follows the objects its
//! boundary was found among. When one changes, its loops are found again
//! among the same objects, in the same change (ADR 0056 D2).
//!
//! A file names the objects of each loop, but not how the loop runs along
//! them. That is read from the objects as they were: the loop is one of the
//! outlines they made, and the one they make now that goes the same way
//! round them ([`arq_geometry::Trail`]) takes its place, wherever it is and
//! whatever its size.

use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::f64::consts::TAU;

use acadrust::entities::{BoundaryPath, BoundaryPathFlags, Hatch};
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::{Arc, Geometry2, HatchArea, Islands, Point2, Tolerance, Trail};

use crate::associativity::{Link, LinkKind};
use crate::clipped::copied_edge;
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::hatch_areas::{
    AreaLoop, FoundOutline, LoopKind, Sides, apart, box_of, enclosed, holds, inner_point, segments,
};
use crate::hatch_boundary::{height_of, normal_of};
use crate::hatch_made::path_of;
use crate::translate::{handle, read_entity};

/// The objects `hatch` follows, or `None` when it follows none: it is not
/// associative, it is not in the plan, or one of them is not there.
pub(crate) fn link_of(cad: &CadDocument, hatch: &Hatch) -> Option<Link> {
    if !hatch.is_associative || hatch.is_mpolygon {
        return None;
    }
    normal_of(hatch)?;
    let own = hatch.common.handle;
    let mut references: Vec<Handle> = Vec::new();
    for object in hatch.paths.iter().flat_map(|p| &p.boundary_handles) {
        if references.contains(object) {
            continue;
        }
        // One that follows others itself could close a circle.
        if matches!(
            cad.get_entity(*object)?,
            EntityType::Hatch(_) | EntityType::Dimension(_)
        ) {
            return None;
        }
        references.push(*object);
    }
    (!references.is_empty()).then_some(Link {
        kind: LinkKind::Hatch,
        dependent: own,
        association: own,
        references,
    })
}

/// `hatch` without its objects.
pub(crate) fn unfollow(hatch: &mut Hatch) {
    hatch.is_associative = false;
    for path in &mut hatch.paths {
        path.boundary_handles.clear();
    }
}

/// Marks `hatch` as associative if each of its loops names its objects; if
/// not, as one that is not.
pub(crate) fn follow_if_all_named(hatch: &mut Hatch) {
    let named = |p: &BoundaryPath| !p.boundary_handles.is_empty();
    if !hatch.paths.is_empty() && hatch.paths.iter().all(named) {
        hatch.is_associative = true;
    } else {
        unfollow(hatch);
    }
}

/// The objects of the loops of `hatch` where they were copied, if it is
/// associative and all of them were.
pub(crate) fn copied_objects(
    hatch: &EntityType,
    copies: impl Fn(Handle) -> Option<Handle>,
) -> Option<Vec<Vec<Handle>>> {
    let EntityType::Hatch(hatch) = hatch else {
        return None;
    };
    if !hatch.is_associative {
        return None;
    }
    let of_path = |p: &BoundaryPath| p.boundary_handles.iter().map(|h| copies(*h)).collect();
    hatch.paths.iter().map(of_path).collect()
}

/// Where a loop is found again.
struct Followed {
    path: BoundaryPath,
    /// The height its objects are at; a text may be at any.
    height: Option<f64>,
}

impl Document {
    /// Copies follow copies: each hatch among `copies`, the pairs of an
    /// object and its copy, follows the copies of its objects when all of
    /// them were copied with it, and each viewport is clipped to the copy
    /// of its edge. One copied without them follows nothing.
    pub fn associate_copies(&mut self, copies: &[(EntityId, EntityId)]) {
        let to: BTreeMap<Handle, Handle> = copies
            .iter()
            .map(|&(from, to)| (handle(from), handle(to)))
            .collect();
        for (from, copy) in &to {
            let original = self.cad().get_entity(*from);
            let objects = original.and_then(|e| copied_objects(e, |h| to.get(&h).copied()));
            let edge = original.and_then(|e| copied_edge(e, |h| to.get(&h).copied()));
            if let Some(objects) = objects {
                self.give_objects(*copy, objects);
            }
            if let Some(edge) = edge {
                self.give_edge(*copy, edge);
            }
        }
    }

    /// The same with those brought from `source`, another drawing: `moved`
    /// says where each of its objects is here.
    pub(crate) fn associate_brought(&mut self, source: &Document, moved: &HashMap<Handle, Handle>) {
        for (from, copy) in moved {
            let original = source.cad().get_entity(*from);
            let objects = original.and_then(|e| copied_objects(e, |h| moved.get(&h).copied()));
            let edge = original.and_then(|e| copied_edge(e, |h| moved.get(&h).copied()));
            if let Some(objects) = objects {
                self.give_objects(*copy, objects);
            }
            if let Some(edge) = edge {
                self.give_edge(*copy, edge);
            }
        }
    }

    /// Makes the hatch `at` follow `objects`, those of each of its loops.
    pub(crate) fn give_objects(&mut self, at: Handle, objects: Vec<Vec<Handle>>) {
        let Some(EntityType::Hatch(hatch)) = self.cad_mut().get_entity_mut(at) else {
            return;
        };
        for (path, objects) in hatch.paths.iter_mut().zip(objects) {
            path.boundary_handles = objects;
        }
        follow_if_all_named(hatch);
    }

    /// Whether hatch `id` follows the objects of its boundary.
    pub fn is_hatch_associative(&self, id: EntityId) -> bool {
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::Hatch(hatch)) => link_of(self.cad(), hatch).is_some(),
            _ => false,
        }
    }

    /// Makes the hatch of `link` follow what the change being recorded did
    /// to its objects; whether it still can. It cannot when they no longer
    /// close one of its loops, or when it was moved away from them.
    pub(crate) fn follow_boundary(
        &mut self,
        link: &Link,
        touched: &BTreeSet<Handle>,
    ) -> DocumentResult<bool> {
        let own = link.dependent;
        let Some(EntityType::Hatch(now)) = self.cad().get_entity(own) else {
            return Ok(false);
        };
        let before = match self.before_change(own).flatten() {
            Some(EntityType::Hatch(before)) => before,
            _ => now.clone(),
        };
        let same_paths = before.paths.len() == now.paths.len();
        let is_touched = |h: &Handle| touched.contains(h);
        // Without any of them touched, it is the hatch that was.
        let alone = !link.references.iter().any(is_touched);
        let mut hatch = now.clone();
        let mut height = None;
        let mut changed = false;
        for (at, path) in now.paths.iter().enumerate() {
            let old = before.paths.get(at).filter(|_| same_paths);
            let still = old.is_some_and(|old| old.edges == path.edges)
                && before.normal == now.normal
                && before.elevation == now.elevation;
            let its_own = path.boundary_handles.iter().any(is_touched);
            if path.boundary_handles.is_empty() || (still && !its_own) {
                continue;
            }
            let found = match old {
                Some(old) if old.boundary_handles == path.boundary_handles => {
                    // Moved with them, it may be there already.
                    let gone = if still {
                        None
                    } else {
                        Some((path, now.as_ref()))
                    };
                    self.follow_loop((old, &before), gone, true)?
                }
                _ => self.follow_loop((path, now), None, false)?,
            };
            let Some(found) = found else {
                return Ok(false);
            };
            if let Some(at) = found.height {
                if height.is_some_and(|h: f64| (h - at).abs() > Tolerance::DEFAULT.linear()) {
                    return Ok(false);
                }
                height = Some(at);
            }
            if !self.is_same_path(&found.path, path, now) {
                // Moved alone, it has to be where they are already.
                if alone {
                    return Ok(false);
                }
                hatch.paths[at] = found.path;
                hatch.paths[at]
                    .boundary_handles
                    .clone_from(&path.boundary_handles);
                changed = true;
            }
        }
        let normal = normal_of(now).expect("of a link");
        if let Some(height) = height
            && (height - height_of(now, normal)).abs() > Tolerance::DEFAULT.linear()
        {
            // Those at another height are not all of its objects.
            let found = |p: &BoundaryPath| {
                kind_of(p) == LoopKind::Text || p.boundary_handles.iter().any(is_touched)
            };
            if !hatch.paths.iter().all(found) {
                return Ok(false);
            }
            hatch.elevation = normal.map_point(0.0, 0.0, height).2;
            changed = true;
        }
        if !changed {
            return Ok(true);
        }
        self.place_seeds(&mut hatch);
        hatch.common.raw_record = None;
        self.cad_mut()
            .replace_entity_arc(own, std::sync::Arc::new(EntityType::Hatch(hatch)));
        self.sync_entity(own.value());
        Ok(true)
    }

    /// Whether two paths of the plane of `hatch` are one outline.
    fn is_same_path(&self, a: &BoundaryPath, b: &BoundaryPath, hatch: &Hatch) -> bool {
        let read = |path| self.loop_of_path(path, hatch);
        a.edges == b.edges || matches!((read(a), read(b)), (Some(a), Some(b)) if a.is_same(&b))
    }

    /// The loop that `path`, of the hatch as it was, is now among its
    /// objects; `gone` is where the change took it by itself, if it did.
    /// `was_there` says that it was among them before the change.
    fn follow_loop(
        &self,
        (path, hatch): (&BoundaryPath, &Hatch),
        gone: Option<(&BoundaryPath, &Hatch)>,
        was_there: bool,
    ) -> DocumentResult<Option<Followed>> {
        let (mut now, mut before) = (Sides::default(), Sides::default());
        for &object in &path.boundary_handles {
            let Some(raw) = self.cad().get_entity(object) else {
                return Ok(None);
            };
            self.sides_as(raw, &read_entity(raw), true, &mut now)?;
            match self.before_change(object) {
                None => self.sides_as(raw, &read_entity(raw), true, &mut before)?,
                Some(Some(raw)) => self.sides_as(&raw, &read_entity(&raw), true, &mut before)?,
                Some(None) => {}
            }
        }
        let Some(normal) = normal_of(hatch) else {
            return Ok(None);
        };
        if kind_of(path) == LoopKind::Text {
            return Ok(follow_text(now).map(|text| Followed {
                path: path_of(&text.seen_from(normal)),
                height: None,
            }));
        }
        let Some(old) = self.loop_of_path(path, hatch) else {
            return Ok(None);
        };
        let gone_path = gone.map(|(path, _)| path);
        let gone = gone.and_then(|(path, hatch)| self.loop_of_path(path, hatch));
        let motion = Motion::between(&before, &now).filter(|_| was_there);
        let moved = motion.and_then(|motion| motion.applied(&old));
        // All moved, turned, scaled or mirrored as one: it is where that
        // takes it, without looking for it.
        let height = now.chains.first().map(|(height, _, _)| *height);
        if let Some(moved) = &moved
            && now.chains.iter().all(|(h, _, _)| Some(*h) == height)
        {
            let path = match (&gone, gone_path) {
                (Some(gone), Some(path)) if gone.is_same(moved) => Some(path.clone()),
                (None, None) if old.ellipse.is_none() => {
                    let kind = kind_of(path);
                    let moved = AreaLoop {
                        kind,
                        ..moved.clone()
                    };
                    Some(path_of(&moved.seen_from(normal)))
                }
                _ => None,
            };
            if let Some(path) = path {
                return Ok(Some(Followed { path, height }));
            }
        }
        // Where it went by itself, or where it was if they left it there.
        let places = [gone.as_ref(), Some(&old)];
        let Some(found) = follow(&old, places, before, now) else {
            return Ok(None);
        };
        let mut outline = found.outline;
        outline.kind = kind_of(path);
        Ok(Some(Followed {
            path: path_of(&outline.seen_from(normal)),
            height: Some(found.height),
        }))
    }
}

/// What a file says a loop is.
fn kind_of(path: &BoundaryPath) -> LoopKind {
    let has = |flag: BoundaryPathFlags| path.flags.bits() & flag.bits() != 0;
    if has(BoundaryPathFlags::TEXTBOX) {
        LoopKind::Text
    } else if has(BoundaryPathFlags::EXTERNAL) {
        LoopKind::Outer
    } else if has(BoundaryPathFlags::OUTERMOST) {
        LoopKind::Island
    } else {
        LoopKind::Deeper
    }
}

/// The box around the texts of a loop, if they still make only one.
fn follow_text(now: Sides) -> Option<AreaLoop> {
    let [text] = <[_; 1]>::try_from(apart(now.texts)).ok()?;
    Some(AreaLoop {
        kind: LoopKind::Text,
        depth: 1,
        vertices: text.corners.iter().map(|&c| (c, 0.0)).collect(),
        ellipse: None,
        kept: None,
        objects: Vec::new(),
    })
}

/// The outline of the objects of loop `old` that is that loop now: `before`
/// is what they brought to it, `now` what they bring. It is one of `places`,
/// the first that is an outline, if any is.
fn follow(
    old: &AreaLoop,
    places: [Option<&AreaLoop>; 2],
    before: Sides,
    now: Sides,
) -> Option<FoundOutline> {
    let all = |gap: f64, sides: Sides| sides.finder(gap, Islands::Ignore).outlines();
    let gap = gap_of(old, &before);
    let mut found = all(gap, now);
    let is_there = |one: &AreaLoop| found.iter().position(|each| each.outline.is_same(one));
    if let Some(at) = places.into_iter().flatten().find_map(is_there) {
        return Some(found.swap_remove(at));
    }
    let was: Vec<Trail> = all(gap, before)
        .into_iter()
        .filter(|one| one.outline.is_same(old))
        .map(|one| one.trail)
        .collect();
    let far = |one: &FoundOutline| distance(&one.outline, old);
    let nearest = |some: &dyn Fn(&FoundOutline) -> bool| {
        (0..found.len())
            .filter(|&n| some(&found[n]))
            .min_by(|&a, &b| far(&found[a]).total_cmp(&far(&found[b])))
    };
    let at = nearest(&|one| was.iter().any(|trail| trail.is_same(&one.trail)))
        .or_else(|| nearest(&|one| was.iter().any(|trail| trail.is_beside(&one.trail))))
        // Around the place where it was, with objects more or less.
        .or_else(|| {
            let within = HatchArea::new(vec![old.vertices.clone()], Islands::Normal)?;
            let point = inner_point(&within)?;
            let size = |n: &usize| enclosed(&found[*n].outline.vertices);
            (0..found.len())
                .filter(|&n| holds(&found[n].outline.vertices, point))
                .min_by(|a, b| size(a).total_cmp(&size(b)))
        })?;
    Some(found.swap_remove(at))
}

/// What took some objects from one place to another as one: a point `z`,
/// as a complex number, to `turn * z + to`, or its conjugate in a `mirror`.
struct Motion {
    turn: (f64, f64),
    to: (f64, f64),
    mirror: bool,
}

impl Motion {
    /// The one that took `before` to `now`, if there is one.
    fn between(before: &Sides, now: &Sides) -> Option<Self> {
        let (from, to) = (marks(before), marks(now));
        if from.len() != to.len() {
            return None;
        }
        if let ([from], [to]) = (from.as_slice(), to.as_slice()) {
            return Self::of_circle((*from, before), (*to, now));
        }
        // The farther two are, the better they say how it turned.
        let start = *from.first()?;
        let apart = |n: &usize| start.distance_to(from[*n]);
        let end = (1..from.len()).max_by(|a, b| apart(a).total_cmp(&apart(b)))?;
        let near = 1e-6_f64.max(1e-9 * apart(&end));
        let of = |mirror: bool| {
            let motion = Self::taking((start, from[end]), (to[0], to[end]), mirror)?;
            let fits = |(&a, &b): (&Point2, &Point2)| {
                motion.point(a).is_some_and(|a| a.distance_to(b) <= near)
            };
            from.iter().zip(&to).all(fits).then_some(motion)
        };
        of(false).or_else(|| of(true))
    }

    /// The one that took a whole circle, the only object, to another: its
    /// center to the other's, and its size. Not one that turned the ends of
    /// its arcs, which would say more than the center.
    fn of_circle(from: (Point2, &Sides), to: (Point2, &Sides)) -> Option<Self> {
        let circle = |sides: &Sides| match sides.chains.as_slice() {
            [(_, runs, _)] if sides.ellipses.is_empty() && sides.texts.is_empty() => {
                let ends: Vec<Point2> = runs.iter().flat_map(|r| [r.start(), r.end()]).collect();
                match runs.first()?.curve {
                    Geometry2::Arc(arc) => Some((arc.radius(), ends)),
                    _ => None,
                }
            }
            _ => None,
        };
        let ((old, before), (new, now)) = (circle(from.1)?, circle(to.1)?);
        let size = new / old;
        let motion = Self {
            turn: (size, 0.0),
            to: (to.0.x() - size * from.0.x(), to.0.y() - size * from.0.y()),
            mirror: false,
        };
        let near = 1e-6_f64.max(1e-9 * old);
        let fits = |(&a, &b): (&Point2, &Point2)| {
            motion.point(a).is_some_and(|a| a.distance_to(b) <= near)
        };
        (before.len() == now.len() && before.iter().zip(&now).all(fits)).then_some(motion)
    }

    fn taking(from: (Point2, Point2), to: (Point2, Point2), mirror: bool) -> Option<Self> {
        let side = if mirror { -1.0 } else { 1.0 };
        let (a, b) = (from.1.x() - from.0.x(), side * (from.1.y() - from.0.y()));
        let (c, d) = (to.1.x() - to.0.x(), to.1.y() - to.0.y());
        let size = a * a + b * b;
        if size <= 0.0 {
            return None;
        }
        let turn = ((c * a + d * b) / size, (d * a - c * b) / size);
        let (x, y) = (from.0.x(), side * from.0.y());
        let to = (
            to.0.x() - (turn.0 * x - turn.1 * y),
            to.0.y() - (turn.0 * y + turn.1 * x),
        );
        Some(Self { turn, to, mirror })
    }

    fn point(&self, at: Point2) -> Option<Point2> {
        let (x, y) = (at.x(), if self.mirror { -at.y() } else { at.y() });
        let (a, b) = self.turn;
        Point2::new(a * x - b * y + self.to.0, a * y + b * x + self.to.1).ok()
    }

    /// `old` where it takes it.
    fn applied(&self, old: &AreaLoop) -> Option<AreaLoop> {
        let side = if self.mirror { -1.0 } else { 1.0 };
        let place = |&(at, bulge): &(Point2, f64)| Some((self.point(at)?, side * bulge));
        Some(AreaLoop {
            vertices: old.vertices.iter().map(place).collect::<Option<_>>()?,
            ellipse: None,
            ..old.clone()
        })
    }
}

/// The points that tell how some objects move: the ends of their runs. Those
/// of a whole circle do not turn with it, and those of an arc change places
/// in a mirror; its center does neither.
fn marks(sides: &Sides) -> Vec<Point2> {
    let mut found = Vec::new();
    for (_, runs, _) in &sides.chains {
        let arcs: Vec<Arc> = runs
            .iter()
            .filter_map(|run| match run.curve {
                Geometry2::Arc(arc) => Some(arc),
                _ => None,
            })
            .collect();
        let swept: f64 = arcs.iter().map(|arc| arc.sweep()).sum();
        match arcs.as_slice() {
            [arc] if runs.len() == 1 => found.extend([arc.center(), arc.midpoint()]),
            [arc, rest @ ..]
                if arcs.len() == runs.len()
                    && (swept - TAU).abs() < 1e-9
                    && rest
                        .iter()
                        .all(|a| a.center().distance_to(arc.center()) < 1e-9) =>
            {
                found.push(arc.center());
            }
            _ => found.extend(runs.iter().flat_map(|run| [run.start(), run.end()])),
        }
    }
    found
}

/// How far loop `a` is from being `b`: by their places and their sizes.
fn distance(a: &AreaLoop, b: &AreaLoop) -> f64 {
    match (box_of(&a.vertices), box_of(&b.vertices)) {
        (Some(a), Some(b)) => a.min().distance_to(b.min()) + a.max().distance_to(b.max()),
        _ => f64::INFINITY,
    }
}

/// The widest gap that was closed to make `old`: the longest stretch of its
/// straight sides that is on none of its objects. A file does not keep it.
fn gap_of(old: &AreaLoop, objects: &Sides) -> f64 {
    let near = 1e-6_f64.max(Tolerance::DEFAULT.linear());
    let runs = || objects.chains.iter().flat_map(|(_, runs, _)| runs);
    let ends: Vec<Point2> = runs().flat_map(|run| [run.start(), run.end()]).collect();
    let is_free = |at: Point2| !runs().any(|run| run.curve.distance_to(at) <= near);
    let mut widest = 0.0_f64;
    for side in segments(&old.vertices).flatten() {
        let Geometry2::Line(side) = side else {
            continue;
        };
        // A gap in line with an object is part of the same side.
        let on_it = ends.iter().filter(|&&end| side.distance_to(end) <= near);
        let mut at: Vec<Point2> = [side.start(), side.end()]
            .into_iter()
            .chain(on_it.copied())
            .collect();
        let from = side.start();
        at.sort_by(|a, b| from.distance_to(*a).total_cmp(&from.distance_to(*b)));
        for pair in at.windows(2) {
            let length = pair[0].distance_to(pair[1]);
            if length > widest && length > near && is_free(pair[0].midpoint(pair[1])) {
                widest = length;
            }
        }
    }
    widest * (1.0 + 1e-9)
}

#[cfg(test)]
#[path = "hatch_follow_tests.rs"]
mod tests;
