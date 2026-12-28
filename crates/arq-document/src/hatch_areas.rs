//! The areas HATCH fills (ADR 0070 D4): the one around a point picked
//! inside, among the objects of a boundary set, or those the objects
//! selected close; with the islands in them and the texts left clear.
//!
//! The objects are those BOUNDARY takes, and more: ellipses and splines go
//! by their chords, a block reference by what it draws, and a text by the
//! box around it. An ellipse nothing cuts is given back whole.

use std::sync::Arc as Shared;

use acadrust::EntityType;
use acadrust::entities::BoundaryPath;
use arq_geometry::{
    Arc, BoundaryFinder, Bounds2, Ellipse, Geometry2, HatchArea, Islands, Line, Nested,
    PatternLine, PatternStroke, Point2, Run, Tolerance, Trail, closed_loops, intersect,
};

use crate::boundary::{same_loop, vertices};
use crate::document::Document;
use crate::drawing::{DrawItem, Shape};
use crate::entity::{Entity, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_boundary::same_shape;
use crate::regions::Part;
use crate::translate::{handle, text_box};

/// Chords a whole turn of an ellipse goes by, as it is filled.
pub(crate) const TURN: usize = 128;

/// How HATCH looks for areas.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct AreaSearch {
    /// Which of the areas inside one another are filled.
    pub islands: Islands,
    /// Whether texts are left clear.
    pub texts: bool,
    /// The widest gap closed between the ends of the objects; 0 for none.
    pub gap: f64,
}

/// What a loop of an area is.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum LoopKind {
    /// The one around it.
    Outer,
    /// An island directly inside it.
    Island,
    /// An outline inside an island.
    Deeper,
    /// The box of a text left clear.
    Text,
}

/// A closed loop of an area.
#[derive(Clone, Debug, PartialEq)]
pub struct AreaLoop {
    /// What it is.
    pub kind: LoopKind,
    /// How many of the others it is inside of, texts apart.
    pub(crate) depth: usize,
    /// Its vertices, each with the bulge of the segment that leaves it, the
    /// last one running back to the first.
    pub vertices: Vec<(Point2, f64)>,
    /// The ellipse it is, if it is a whole one: its vertices are its chords'.
    pub ellipse: Option<Ellipse>,
    /// The path it is in the hatch it was read from, in the plane of that
    /// hatch: only there is it written back so.
    pub(crate) kept: Option<Shared<BoundaryPath>>,
    /// The objects it runs along, for an associative hatch to follow; none
    /// when they are not known.
    pub objects: Vec<EntityId>,
}

impl AreaLoop {
    /// Whether both are one outline.
    pub(crate) fn is_same(&self, other: &Self) -> bool {
        same_shape(&self.vertices, &other.vertices)
    }
}

/// An area HATCH fills.
#[derive(Clone, Debug, PartialEq)]
pub struct FoundArea {
    /// Its loops, the one around it first.
    pub loops: Vec<AreaLoop>,
    /// The height its objects are at.
    pub height: f64,
    /// The point it was picked by, or one that is filled.
    pub seed: Point2,
}

impl FoundArea {
    /// The box around it.
    pub fn bounds(&self) -> Bounds2 {
        box_of(&self.loops[0].vertices).expect("a loop has vertices")
    }

    /// How much of it is filled, in square drawing units.
    pub fn size(&self) -> f64 {
        self.loops
            .iter()
            .map(|l| {
                let size = match l.ellipse {
                    Some(e) => {
                        std::f64::consts::PI * e.major_axis().length() * e.minor_axis().length()
                    }
                    None => enclosed(&l.vertices),
                };
                // Filled and left empty by turns, from the outermost.
                if l.kind != LoopKind::Text && l.depth % 2 == 0 {
                    size
                } else {
                    -size
                }
            })
            .sum()
    }

    /// What of it is filled.
    pub(crate) fn filled(&self) -> Option<HatchArea> {
        let loops = self.loops.iter().map(|l| l.vertices.clone()).collect();
        HatchArea::new(loops, Islands::Normal)
    }

    /// Whether `other`, which `filled` says of this one, is filled by it.
    fn covers(&self, filled: Option<&HatchArea>, other: &Self) -> bool {
        let edge = &other.loops[0].vertices;
        self.height == other.height
            && is_inside(filled, other.seed)
            && (self.loops.iter().any(|l| same_shape(&l.vertices, edge))
                || !self.loops.iter().any(|l| meet(&l.vertices, edge)))
    }

    /// Whether it is inside the outline of `other`.
    pub(crate) fn is_within(&self, other: &Self) -> bool {
        holds(&other.loops[0].vertices, self.seed)
    }

    /// Whether what it fills has `point` in it.
    pub fn fills(&self, point: Point2) -> bool {
        is_inside(self.filled().as_ref(), point)
    }

    /// The area with the islands and texts any of `points` is in filled
    /// too, whole, with all there is inside them.
    pub fn without_islands(&self, points: &[Point2]) -> Self {
        let mut area = self.clone();
        for &point in points {
            let around = area.loops[1..]
                .iter()
                .filter(|l| holds(&l.vertices, point))
                .max_by(|a, b| enclosed(&a.vertices).total_cmp(&enclosed(&b.vertices)));
            let Some(island) = around.and_then(|l| outline_of(&l.vertices)) else {
                continue;
            };
            let edge = around.map(|l| l.vertices.clone()).unwrap_or_default();
            let mut place = 0;
            area.loops.retain(|l| {
                place += 1;
                place == 1 || l.vertices != edge && !is_inside(Some(&island), l.vertices[0].0)
            });
        }
        area
    }

    /// How many islands it has, without its texts.
    pub fn islands(&self) -> usize {
        self.loops
            .iter()
            .filter(|l| l.kind == LoopKind::Island)
            .count()
    }
}

/// `areas` without those another of them fills already: the same one picked
/// twice, or one inside an island of another that is filled too.
pub fn distinct_areas(areas: Vec<FoundArea>) -> Vec<FoundArea> {
    let mut kept: Vec<(Option<HatchArea>, FoundArea)> = Vec::new();
    for area in areas {
        if kept
            .iter()
            .any(|(own, other)| other.covers(own.as_ref(), &area))
        {
            continue;
        }
        let own = area.filled();
        kept.retain(|(_, other)| !area.covers(own.as_ref(), other));
        kept.push((own, area));
    }
    kept.into_iter().map(|(_, area)| area).collect()
}

/// The box of a text, or the one around some that overlap.
#[derive(Clone, Debug)]
pub(crate) struct TextBox {
    pub(crate) corners: [Point2; 4],
    /// The texts in it.
    pub(crate) objects: Vec<EntityId>,
}

/// What some objects bring to the search.
#[derive(Default)]
pub(crate) struct Sides {
    /// Chains of runs, each at its height, and of which object.
    pub(crate) chains: Vec<(f64, Vec<Run>, EntityId)>,
    pub(crate) ellipses: Vec<Ellipse>,
    pub(crate) texts: Vec<TextBox>,
}

/// The faces some objects bound at one height.
struct Level {
    height: f64,
    finder: BoundaryFinder,
    /// The object of each of its chains.
    owners: Vec<EntityId>,
}

impl Level {
    /// The objects chains `numbers` are of, each once.
    fn objects(&self, numbers: &[usize]) -> Vec<EntityId> {
        objects_of(&self.owners, numbers)
    }
}

fn objects_of(owners: &[EntityId], numbers: &[usize]) -> Vec<EntityId> {
    let mut found: Vec<EntityId> = numbers.iter().map(|&n| owners[n]).collect();
    found.sort_unstable();
    found.dedup();
    found
}

/// A closed outline some objects make, as [`AreaFinder::outlines`] gives it.
pub(crate) struct FoundOutline {
    pub(crate) height: f64,
    pub(crate) outline: AreaLoop,
    pub(crate) trail: Trail,
}

/// The areas some objects bound, worked out once to look for the one around
/// any number of points.
pub struct AreaFinder {
    levels: Vec<Level>,
    ellipses: Vec<Ellipse>,
    texts: Vec<TextBox>,
    islands: Islands,
}

impl AreaFinder {
    /// The area around `point`: the smallest at any height. `None` when
    /// nothing closed goes round it.
    pub fn at(&self, point: Point2) -> Option<FoundArea> {
        let nested = match self.islands {
            Islands::Normal => Nested::All,
            Islands::Outer => Nested::Direct,
            Islands::Ignore => Nested::None,
        };
        let (level, found) = self
            .levels
            .iter()
            .filter_map(|level| Some((level, level.finder.around(point, nested)?)))
            .min_by(|a, b| a.1.area.total_cmp(&b.1.area))?;
        let own = level.objects(&found.objects);
        let mut loops = vec![self.loop_of(&found.outer, LoopKind::Outer, own)];
        for (island, objects) in found.islands.iter().zip(&found.island_objects) {
            loops.push(self.loop_of(island, LoopKind::Island, level.objects(objects)));
        }
        mark_deeper(&mut loops);
        self.clear_texts(&mut loops);
        Some(FoundArea {
            loops,
            height: level.height,
            seed: point,
        })
    }

    /// Every closed outline of the objects, whatever is inside them.
    pub(crate) fn outlines(&self) -> Vec<FoundOutline> {
        let of_level = |level: &Level| {
            let found = level.finder.outlines().into_iter();
            found
                .map(|one| FoundOutline {
                    height: level.height,
                    outline: self.loop_of(&one.runs, LoopKind::Outer, Vec::new()),
                    trail: one.trail,
                })
                .collect::<Vec<_>>()
        };
        self.levels.iter().flat_map(of_level).collect()
    }

    fn loop_of(&self, runs: &[Run], kind: LoopKind, objects: Vec<EntityId>) -> AreaLoop {
        AreaLoop {
            kind,
            depth: 0,
            vertices: vertices(runs),
            ellipse: self.ellipses.iter().find(|e| is_whole(runs, e)).copied(),
            kept: None,
            objects,
        }
    }

    /// Adds the box of each text that is in what `loops` fill, in place of
    /// the outlines inside it. One across a loop is left out: the part past
    /// it would be filled.
    fn clear_texts(&self, loops: &mut Vec<AreaLoop>) {
        if self.islands == Islands::Ignore || self.texts.is_empty() {
            return;
        }
        let outlines = loops.iter().map(|l| l.vertices.clone()).collect();
        let Some(area) = HatchArea::new(outlines, self.islands) else {
            return;
        };
        let bounds: Vec<Option<Bounds2>> = loops.iter().map(|l| box_of(&l.vertices)).collect();
        let mut covered = vec![false; loops.len()];
        let mut boxes = Vec::new();
        for TextBox { corners, objects } in &self.texts {
            if !corners.iter().all(|&c| is_inside(Some(&area), c)) {
                continue;
            }
            let vertices: Vec<_> = corners.iter().map(|&c| (c, 0.0)).collect();
            let Some(own) = box_of(&vertices) else {
                continue;
            };
            let near: Vec<usize> = (0..loops.len())
                .filter(|&n| bounds[n].is_some_and(|b| b.intersects(own, Tolerance::DEFAULT)))
                .collect();
            if near.iter().any(|&n| meet(&loops[n].vertices, &vertices)) {
                continue;
            }
            for n in near {
                covered[n] |= holds(&vertices, loops[n].vertices[0].0);
            }
            boxes.push(AreaLoop {
                kind: LoopKind::Text,
                depth: 1,
                vertices,
                ellipse: None,
                kept: None,
                objects: objects.clone(),
            });
        }
        let mut covered = covered.into_iter();
        loops.retain(|_| !covered.next().unwrap_or(false));
        loops.append(&mut boxes);
    }
}

impl Document {
    /// What finds the area around a point among objects `ids`. Those that
    /// bound nothing (hatches, dimensions, solids) are passed over.
    pub fn area_finder(&self, ids: &[EntityId], search: AreaSearch) -> DocumentResult<AreaFinder> {
        check_gap(search.gap)?;
        let mut sides = Sides::default();
        for &id in ids {
            self.sides_of(id, search.texts, &mut sides)?;
        }
        Ok(sides.finder(search.gap, search.islands))
    }

    /// The areas objects `ids` close, each alone or chained end to end, as
    /// HATCH's Select objects: those inside another are its islands, the
    /// texts selected too. The objects that close none come second.
    pub fn areas_of(
        &self,
        ids: &[EntityId],
        search: AreaSearch,
    ) -> DocumentResult<(Vec<FoundArea>, Vec<EntityId>)> {
        check_gap(search.gap)?;
        let mut sides = Sides::default();
        let mut rejected = Vec::new();
        for &id in ids {
            let (chains, texts) = (sides.chains.len(), sides.texts.len());
            self.sides_of(id, search.texts, &mut sides)?;
            if chains == sides.chains.len() && texts == sides.texts.len() {
                rejected.push(id);
            }
        }
        let owners: Vec<EntityId> = sides.chains.iter().map(|(_, _, id)| *id).collect();
        let mut closing = vec![false; owners.len()];
        let mut areas = Vec::new();
        let finder = AreaFinder {
            levels: Vec::new(),
            ellipses: sides.ellipses,
            texts: apart(sides.texts),
            islands: search.islands,
        };
        let numbered = sides
            .chains
            .into_iter()
            .enumerate()
            .map(|(n, (height, chain, _))| (height, (n, chain)));
        for (height, chains) in by_height(numbered.collect()) {
            let (numbers, chains): (Vec<usize>, Vec<Vec<Run>>) = chains.into_iter().unzip();
            let mut loops: Vec<AreaLoop> = Vec::new();
            for found in closed_loops(&chains, Tolerance::DEFAULT) {
                let objects: Vec<usize> = found.objects.iter().map(|&n| numbers[n]).collect();
                for &n in &objects {
                    closing[n] = true;
                }
                let objects = objects_of(&owners, &objects);
                loops.push(finder.loop_of(&found.runs, LoopKind::Outer, objects));
            }
            for mut loops in grouped(loops, search.islands) {
                finder.clear_texts(&mut loops);
                let mut area = FoundArea {
                    seed: loops[0].vertices[0].0,
                    loops,
                    height,
                };
                if let Some(point) = area.filled().and_then(|filled| inner_point(&filled)) {
                    area.seed = point;
                }
                areas.push(area);
            }
        }
        for (id, _) in owners.iter().zip(&closing).filter(|(_, closes)| !**closes) {
            let all_open = owners
                .iter()
                .zip(&closing)
                .all(|(other, closes)| other != id || !closes);
            if all_open && !rejected.contains(id) {
                rejected.push(*id);
            }
        }
        Ok((areas, rejected))
    }

    /// Adds what object `id` brings to `sides`.
    fn sides_of(&self, id: EntityId, texts: bool, sides: &mut Sides) -> DocumentResult<()> {
        let raw = self.cad().get_entity(handle(id));
        let raw = raw.ok_or(DocumentError::EntityNotFound(id))?;
        let entity = self.entity(id).ok_or(DocumentError::EntityNotFound(id))?;
        self.sides_as(raw, &entity, texts, sides)
    }

    /// Adds what object `raw`, read as `entity`, brings to `sides`: as it is
    /// in the drawing, or as it was.
    pub(crate) fn sides_as(
        &self,
        raw: &EntityType,
        entity: &Entity,
        texts: bool,
        sides: &mut Sides,
    ) -> DocumentResult<()> {
        let id = entity.id();
        match Self::region_part_as(raw, entity)? {
            Part::Runs(runs, height) => {
                sides.chains.push((height, runs, id));
                return Ok(());
            }
            Part::Rejected | Part::Ignored => {}
        }
        match raw {
            EntityType::Ellipse(_) | EntityType::Spline(_) => {
                if let Some(plan) = entity.plan() {
                    sides.curve(&plan.geometry(), plan.elevation(), id);
                }
            }
            EntityType::Text(_) | EntityType::MText(_) | EntityType::AttributeDefinition(_) => {
                if texts && let Some(corners) = text_box(raw) {
                    let objects = vec![id];
                    sides.texts.push(TextBox { corners, objects });
                }
            }
            EntityType::Insert(_)
            | EntityType::Polyline(_)
            | EntityType::Polyline2D(_)
            | EntityType::Polyline3D(_)
            | EntityType::MLine(_)
            | EntityType::Solid(_)
            | EntityType::Region(_) => {
                let height = raw.as_entity().bounding_box().min.z;
                let height = if height.is_finite() { height } else { 0.0 };
                sides.drawn(&self.drawing_as(raw), height, texts, id);
            }
            _ => {}
        }
        Ok(())
    }
}

impl Sides {
    /// What finds the areas among them.
    pub(crate) fn finder(self, gap: f64, islands: Islands) -> AreaFinder {
        let chains = self.chains.into_iter();
        let levels = by_height(chains.map(|(h, runs, id)| (h, (runs, id))).collect())
            .into_iter()
            .map(|(height, chains)| {
                let (chains, owners): (Vec<Vec<Run>>, Vec<EntityId>) = chains.into_iter().unzip();
                Level {
                    height,
                    finder: BoundaryFinder::new(&chains, gap, Tolerance::DEFAULT),
                    owners,
                }
            })
            .collect();
        AreaFinder {
            levels,
            ellipses: self.ellipses,
            texts: apart(self.texts),
            islands,
        }
    }

    /// Adds a curve of object `id`: an ellipse or a spline by its chords.
    fn curve(&mut self, curve: &Geometry2, height: f64, id: EntityId) {
        let run = |curve| Run {
            curve,
            backward: false,
        };
        let runs = match curve {
            Geometry2::Line(_) | Geometry2::Arc(_) => vec![run(curve.clone())],
            Geometry2::Circle(c) => [0.0, std::f64::consts::PI]
                .into_iter()
                .filter_map(|from| {
                    let to = from + std::f64::consts::PI;
                    Some(run(Geometry2::Arc(
                        Arc::new(c.center(), c.radius(), from, to).ok()?,
                    )))
                })
                .collect(),
            Geometry2::Ellipse(_) | Geometry2::Spline(_) => {
                if let Geometry2::Ellipse(e) = curve
                    && e.ends().is_none()
                {
                    self.ellipses.push(*e);
                }
                crate::pattern_objects::chords_of(curve, TURN)
                    .iter()
                    .filter_map(|chord| Line::new(chord.start, chord.end).ok())
                    .map(|line| run(Geometry2::Line(line)))
                    .collect()
            }
        };
        if !runs.is_empty() {
            self.chains.push((height, runs, id));
        }
    }

    /// Adds what object `id` draws: its curves, and the boxes of its texts
    /// without their letters. What a hatch in it fills bounds nothing.
    fn drawn(&mut self, items: &[DrawItem], height: f64, texts: bool, id: EntityId) {
        let mut letters: Option<Bounds2> = None;
        for item in items {
            match &item.shape {
                Shape::Text(bounds) => {
                    letters = Some(*bounds);
                    if texts {
                        let (a, b) = (bounds.min(), bounds.max());
                        let corner = |x, y| Point2::new(x, y).ok();
                        if let (Some(right), Some(left)) =
                            (corner(b.x(), a.y()), corner(a.x(), b.y()))
                            && a.x() < b.x()
                            && a.y() < b.y()
                        {
                            self.texts.push(TextBox {
                                corners: [a, right, b, left],
                                objects: vec![id],
                            });
                        }
                    }
                }
                Shape::Edge(_) => {}
                shape => {
                    let within = |around: Bounds2| {
                        let own = shape.bounds();
                        let tol = Tolerance::DEFAULT;
                        around.contains_point(own.min(), tol)
                            && around.contains_point(own.max(), tol)
                    };
                    if letters.is_some_and(within) {
                        continue;
                    }
                    letters = None;
                    if let Some(curve) = shape.curve() {
                        self.curve(&curve, height, id);
                    }
                }
            }
        }
    }
}

/// A point well inside what `area` fills: the middle of the longest of a
/// few level lines across it.
pub(crate) fn inner_point(area: &HatchArea) -> Option<Point2> {
    let bounds = area.bounds();
    let step = bounds.height() / 7.0;
    let lines = [PatternLine::new(0.0, bounds.center(), 0.0, step, Vec::new()).ok()?];
    let across = area.strokes(&lines, Some(bounds), 10_000)?;
    across
        .into_iter()
        .filter_map(|stroke| match stroke {
            PatternStroke::Dash(a, b) => Some((a.distance_to(b), a.midpoint(b))),
            PatternStroke::Dot(_) => None,
        })
        .max_by(|a, b| a.0.total_cmp(&b.0))
        .map(|(_, middle)| middle)
}

fn check_gap(gap: f64) -> DocumentResult<()> {
    if gap.is_finite() && gap >= 0.0 {
        return Ok(());
    }
    Err(DocumentError::Geometry(
        arq_geometry::GeometryError::OutOfRange { what: "gap" },
    ))
}

/// Things by the height they are at, those within the tolerance together.
fn by_height<T>(things: Vec<(f64, T)>) -> Vec<(f64, Vec<T>)> {
    let mut levels: Vec<(f64, Vec<T>)> = Vec::new();
    for (height, thing) in things {
        let same =
            |level: &&mut (f64, Vec<T>)| (level.0 - height).abs() <= Tolerance::DEFAULT.linear();
        match levels.iter_mut().find(same) {
            Some((_, there)) => there.push(thing),
            None => levels.push((height, vec![thing])),
        }
    }
    levels
}

/// The boxes of the texts, those that overlap as one around them.
pub(crate) fn apart(mut boxes: Vec<TextBox>) -> Vec<TextBox> {
    let around = |corners: &[Point2; 4]| Bounds2::from_points(corners.iter().copied());
    let outline = |c: &[Point2; 4]| c.iter().map(|&p| (p, 0.0)).collect::<Vec<_>>();
    let mut at = 0;
    while at < boxes.len() {
        let (one, own) = (outline(&boxes[at].corners), around(&boxes[at].corners));
        let over = (at + 1..boxes.len()).find(|&n| {
            let (Some(a), Some(b)) = (own, around(&boxes[n].corners)) else {
                return false;
            };
            let other = outline(&boxes[n].corners);
            a.intersects(b, Tolerance::DEFAULT)
                && (meet(&one, &other) || holds(&one, other[0].0) || holds(&other, one[0].0))
        });
        let Some(over) = over else {
            at += 1;
            continue;
        };
        let other = boxes.swap_remove(over);
        let both = own.zip(around(&other.corners)).map(|(a, b)| a.union(b));
        for text in other.objects {
            if !boxes[at].objects.contains(&text) {
                boxes[at].objects.push(text);
            }
        }
        if let Some(both) = both {
            let (a, b) = (both.min(), both.max());
            let corner = |x, y| Point2::new(x, y).expect("finite");
            boxes[at].corners = [a, corner(b.x(), a.y()), b, corner(a.x(), b.y())];
        }
        // It may overlap those already seen now.
        at = 0;
    }
    boxes
}

/// The loops of selected objects, each outermost one with those inside it
/// that count.
pub(crate) fn grouped(mut loops: Vec<AreaLoop>, islands: Islands) -> Vec<Vec<AreaLoop>> {
    loops.sort_by(|a, b| enclosed(&b.vertices).total_cmp(&enclosed(&a.vertices)));
    let mut areas: Vec<(Option<HatchArea>, Vec<AreaLoop>)> = Vec::new();
    for mut one in loops {
        let start = one.vertices[0].0;
        match areas
            .iter_mut()
            .find(|(outline, _)| is_inside(outline.as_ref(), start))
        {
            Some((_, area)) => {
                one.kind = LoopKind::Island;
                area.push(one);
            }
            None => areas.push((outline_of(&one.vertices), vec![one])),
        }
    }
    let mut areas: Vec<Vec<AreaLoop>> = areas.into_iter().map(|(_, area)| area).collect();
    for area in &mut areas {
        mark_deeper(area);
        area.retain(|l| match islands {
            Islands::Normal => true,
            Islands::Outer => l.kind != LoopKind::Deeper,
            Islands::Ignore => l.kind == LoopKind::Outer,
        });
    }
    areas
}

/// Finds how deep each island is, which tells those inside another.
fn mark_deeper(loops: &mut [AreaLoop]) {
    let outlines: Vec<(Option<HatchArea>, f64)> = loops
        .iter()
        .map(|l| (outline_of(&l.vertices), enclosed(&l.vertices)))
        .collect();
    for (n, one) in loops.iter_mut().enumerate() {
        if one.kind != LoopKind::Island {
            continue;
        }
        let start = one.vertices[0].0;
        // The outermost, the first, and the islands larger than it.
        let around = |(k, (outline, size)): (usize, &(Option<HatchArea>, f64))| {
            k != n && *size > outlines[n].1 && is_inside(outline.as_ref(), start)
        };
        let inside = outlines.iter().enumerate().skip(1);
        one.depth = 1 + inside.filter(|&each| around(each)).count();
        if one.depth > 1 {
            one.kind = LoopKind::Deeper;
        }
    }
}

/// Whether `runs` are the chords of the whole of `ellipse`, from any of
/// them, either way round.
fn is_whole(runs: &[Run], ellipse: &Ellipse) -> bool {
    if runs.len() != TURN || !runs.iter().all(|r| matches!(r.curve, Geometry2::Line(_))) {
        return false;
    }
    let chords: Vec<Run> = crate::pattern_objects::chords_of(&Geometry2::Ellipse(*ellipse), TURN)
        .iter()
        .filter_map(|c| {
            Some(Run {
                curve: Geometry2::Line(Line::new(c.start, c.end).ok()?),
                backward: false,
            })
        })
        .collect();
    same_loop(runs, &chords)
}

/// The sides of a closed outline; `None` for one with no length.
pub(crate) fn segments(vertices: &[(Point2, f64)]) -> impl Iterator<Item = Option<Geometry2>> + '_ {
    (0..vertices.len()).map(|n| {
        let (a, bulge) = vertices[n];
        let b = vertices[(n + 1) % vertices.len()].0;
        if bulge == 0.0 {
            return Line::new(a, b).ok().map(Geometry2::Line);
        }
        Arc::from_bulge(a, b, bulge)
            .ok()
            .map(|(arc, _)| Geometry2::Arc(arc))
    })
}

/// The box around a closed outline.
pub(crate) fn box_of(vertices: &[(Point2, f64)]) -> Option<Bounds2> {
    let around = Bounds2::from_points(vertices.iter().map(|&(p, _)| p))?;
    let sides = segments(vertices).flatten().map(|side| side.bounds());
    Some(sides.fold(around, Bounds2::union))
}

/// Whether two outlines touch or cross.
fn meet(a: &[(Point2, f64)], b: &[(Point2, f64)]) -> bool {
    let tol = Tolerance::DEFAULT;
    let others: Vec<(Geometry2, Bounds2)> = segments(b)
        .flatten()
        .map(|side| (side.clone(), side.bounds()))
        .collect();
    segments(a).flatten().any(|side| {
        let own = side.bounds();
        others.iter().any(|(other, bounds)| {
            own.intersects(*bounds, tol) && !intersect(&side, other, tol).is_empty()
        })
    })
}

/// A closed outline as an area, to ask it for many points.
fn outline_of(vertices: &[(Point2, f64)]) -> Option<HatchArea> {
    HatchArea::new(vec![vertices.to_vec()], Islands::Normal)
}

/// Whether `p` is in what `area` fills, most often seen by its box.
fn is_inside(area: Option<&HatchArea>, p: Point2) -> bool {
    area.is_some_and(|area| area.bounds().contains_point(p, Tolerance::DEFAULT) && area.contains(p))
}

/// Whether `p` is inside a closed outline.
pub(crate) fn holds(vertices: &[(Point2, f64)], p: Point2) -> bool {
    is_inside(outline_of(vertices).as_ref(), p)
}

/// What a closed outline encloses.
pub(crate) fn enclosed(vertices: &[(Point2, f64)]) -> f64 {
    let Some(&(near, _)) = vertices.first() else {
        return 0.0;
    };
    let twice: f64 = (0..vertices.len())
        .map(|n| {
            let (a, bulge) = vertices[n];
            let b = vertices[(n + 1) % vertices.len()].0;
            let bow = match Arc::from_bulge(a, b, bulge) {
                Ok((arc, _)) if bulge != 0.0 => {
                    let turn = arc.sweep();
                    (arc.radius().powi(2) * (turn - turn.sin())).copysign(bulge)
                }
                _ => 0.0,
            };
            // Counted from one of its own points, so that far from 0,0 no
            // digits are lost.
            (a - near).cross(b - near) + bow
        })
        .sum();
    (twice / 2.0).abs()
}

#[cfg(test)]
#[path = "hatch_areas_tests.rs"]
pub(crate) mod tests;
