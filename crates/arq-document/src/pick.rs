//! Picking, window selection and object snaps (ADR 0016 D2, D5), on what
//! is drawn: the shapes of `drawing.rs`, so blocks count as a whole and
//! entities on off or frozen layers, which draw nothing, are never found.
//!
//! Exact geometry checks operate on drawn primitives. The core may supply
//! broad-phase candidates from its private spatial index. Distances and
//! apertures are in world units, converted from pixels by the interface.

use arq_geometry::snap::{
    SnapKind, SnapPoint, intersection_points, key_points, nearest_point, perpendicular_points,
    tangent_points,
};
use arq_geometry::{
    Arc, Bounds2, Geometry2, HatchPattern, Line, PatternStroke, Point2, SelectionPolygon,
    Tolerance, intersect,
};

use crate::document::Document;
use crate::drawing::{DrawItem, Shape};
use crate::entity::EntityId;

const TOL: Tolerance = Tolerance::DEFAULT;

impl Document {
    /// The entity whose drawn geometry passes closest to `at`, within
    /// `aperture`; on a tie, the one drawn last (on top). A text or an
    /// entity not drawn yet is picked anywhere inside its box, as AutoCAD
    /// picks a text. `None` if nothing is that close, or the aperture is
    /// not a finite distance.
    pub fn pick(&self, at: Point2, aperture: f64) -> Option<EntityId> {
        if !(aperture.is_finite() && aperture >= 0.0) {
            return None;
        }
        self.pick_drawings(self.drawing_all(), at, aperture)
    }

    /// Picks exactly among broad-phase candidates supplied in drawing order.
    pub fn pick_candidates(
        &self,
        at: Point2,
        aperture: f64,
        candidates: &[EntityId],
    ) -> Option<EntityId> {
        if !(aperture.is_finite() && aperture >= 0.0) {
            return None;
        }
        self.pick_drawings(self.drawing_entities(candidates), at, aperture)
    }

    /// The hatch drawn last that fills `at`, whether on one of its strokes
    /// or between them, among candidates in drawing order.
    pub fn hatch_at(&self, at: Point2, candidates: &[EntityId]) -> Option<EntityId> {
        let fills = |item: &DrawItem| match &item.shape {
            Shape::Fill(area) => area.contains(at),
            Shape::Gradient(fill) => fill.gradient.area().contains(at),
            Shape::Pattern(pattern) => pattern.area.contains(at),
            _ => false,
        };
        let drawings = self.drawing_entities(candidates);
        let hatch = |id: EntityId| self.entity(id).is_some_and(|e| e.kind() == "HATCH");
        let mut there = drawings.iter().rev();
        there
            .find(|(id, items)| hatch(*id) && items.iter().any(fills))
            .map(|(id, _)| *id)
    }

    fn pick_drawings(
        &self,
        drawings: Vec<(EntityId, Vec<DrawItem>)>,
        at: Point2,
        aperture: f64,
    ) -> Option<EntityId> {
        pick_among(
            drawings.iter().map(|(id, items)| (*id, items.as_slice())),
            at,
            aperture,
        )
    }

    /// The entities wholly inside `area` (a window), or, with `crossing`,
    /// those whose drawn geometry touches it; exact, not by bounding box.
    /// In drawing order.
    pub fn select_window(&self, area: Bounds2, crossing: bool) -> Vec<EntityId> {
        self.select_drawings(self.drawing_all(), area, crossing)
    }

    /// Selects exactly among broad-phase candidates supplied in drawing order.
    pub fn select_window_candidates(
        &self,
        area: Bounds2,
        crossing: bool,
        candidates: &[EntityId],
    ) -> Vec<EntityId> {
        self.select_drawings(self.drawing_entities(candidates), area, crossing)
    }

    /// Crossing-polygon selection over visible drawings of spatial candidates.
    pub fn select_polygon_candidates(
        &self,
        polygon: &SelectionPolygon,
        candidates: &[EntityId],
    ) -> Vec<EntityId> {
        self.drawing_entities(candidates)
            .into_iter()
            .filter(|(_, items)| {
                items
                    .iter()
                    .any(|item| touches_polygon(&item.shape, polygon))
            })
            .map(|(id, _)| id)
            .collect()
    }

    /// Window-polygon selection (AutoCAD's WP, and the window lasso): the
    /// visible candidates every drawn item of which lies wholly inside the
    /// polygon, touching neither its edges nor outside it.
    pub fn select_window_polygon_candidates(
        &self,
        polygon: &SelectionPolygon,
        candidates: &[EntityId],
    ) -> Vec<EntityId> {
        let edges = polygon_edges(polygon);
        self.drawing_entities(candidates)
            .into_iter()
            .filter(|(_, items)| {
                !items.is_empty()
                    && items
                        .iter()
                        .all(|item| inside_polygon(&item.shape, polygon, &edges))
            })
            .map(|(id, _)| id)
            .collect()
    }

    /// Fence selection (AutoCAD's F, and the fence lasso): the visible
    /// candidates whose drawn geometry meets one of the path's segments.
    pub fn select_fence_candidates(
        &self,
        path: &[Point2],
        candidates: &[EntityId],
    ) -> Vec<EntityId> {
        let segments: Vec<Line> = path
            .windows(2)
            .filter_map(|pair| Line::new(pair[0], pair[1]).ok())
            .collect();
        self.drawing_entities(candidates)
            .into_iter()
            .filter(|(_, items)| {
                items
                    .iter()
                    .any(|item| segments.iter().any(|&s| meets_segment(&item.shape, s)))
            })
            .map(|(id, _)| id)
            .collect()
    }

    fn select_drawings(
        &self,
        drawings: Vec<(EntityId, Vec<DrawItem>)>,
        area: Bounds2,
        crossing: bool,
    ) -> Vec<EntityId> {
        select_among(
            drawings.iter().map(|(id, items)| (*id, items.as_slice())),
            area,
            crossing,
        )
    }

    /// Exact first curve/fence intersections among visible candidate entities,
    /// ordered from the fence start. Filled bands do not replace exact curves.
    pub fn fence_candidates(
        &self,
        start: Point2,
        end: Point2,
        candidates: &[EntityId],
    ) -> Vec<(EntityId, Point2)> {
        let Ok(fence) = Line::new(start, end) else {
            return Vec::new();
        };
        let mut hits = Vec::new();
        for (id, items) in self.drawing_entities(candidates) {
            let Some(entity) = self.entity(id) else {
                continue;
            };
            if entity.plan().is_none() && entity.kind() != "LWPOLYLINE" {
                continue;
            }
            let point = items
                .into_iter()
                .filter_map(|item| item.shape.curve())
                .flat_map(|g| intersection_points(&fence.into(), &g, TOL))
                .map(|snap| snap.point)
                .min_by(|a, b| start.distance_to(*a).total_cmp(&start.distance_to(*b)));
            if let Some(point) = point {
                hits.push((id, point));
            }
        }
        hits.sort_by(|(a_id, a), (b_id, b)| {
            start
                .distance_to(*a)
                .total_cmp(&start.distance_to(*b))
                .then(a_id.cmp(b_id))
        });
        hits
    }

    /// The object snap for the cursor at `cursor`, among the active
    /// `modes`, within `aperture`; `from` is the last point, which
    /// Perpendicular and Tangent need.
    ///
    /// As AutoCAD: a point snap (Endpoint, Midpoint, Quadrant,
    /// Intersection, Node) whose point lies within the aperture wins, the
    /// closest first; else Center, Perpendicular or Tangent of a curve of
    /// the object the cursor rests on, or that object's Insertion or
    /// Geometric center, wherever their point is; Nearest last. Snaps work
    /// on what is drawn, blocks and polylines included, and Intersection
    /// between any two curves; Insertion and Geometric center on the
    /// object itself, not on what a block holds. In the plan everything is
    /// seen where it crosses, so Apparent intersection finds what
    /// Intersection finds, under its own name when Intersection is off.
    pub fn snap(
        &self,
        cursor: Point2,
        aperture: f64,
        modes: &[SnapKind],
        from: Option<Point2>,
    ) -> Option<SnapPoint> {
        self.snaps(cursor, aperture, modes, from, false)
            .into_iter()
            .next()
    }

    /// The object snaps for the cursor, in the order [`Document::snap`]
    /// chooses: its first is that snap, the rest what Tab steps through
    /// (AutoCAD's AutoSnap). One a place: a point found again under
    /// another kind is left out. With `every`, all of them; without, only
    /// those of the first kind that finds one (the point snaps within the
    /// aperture, or the snaps of the object under the cursor, or Nearest),
    /// as cheap as finding the first.
    pub fn snaps(
        &self,
        cursor: Point2,
        aperture: f64,
        modes: &[SnapKind],
        from: Option<Point2>,
        every: bool,
    ) -> Vec<SnapPoint> {
        if !(aperture.is_finite() && aperture >= 0.0) || modes.is_empty() {
            return Vec::new();
        }
        self.snap_drawings(self.drawing_all(), cursor, aperture, modes, from, every)
    }

    /// Snaps exactly among broad-phase candidates supplied in drawing order.
    pub fn snap_candidates(
        &self,
        cursor: Point2,
        aperture: f64,
        modes: &[SnapKind],
        from: Option<Point2>,
        candidates: &[EntityId],
    ) -> Option<SnapPoint> {
        self.snaps_candidates(cursor, aperture, modes, from, candidates, false)
            .into_iter()
            .next()
    }

    /// Every snap, as [`Document::snaps`], among broad-phase candidates
    /// supplied in drawing order.
    pub fn snaps_candidates(
        &self,
        cursor: Point2,
        aperture: f64,
        modes: &[SnapKind],
        from: Option<Point2>,
        candidates: &[EntityId],
        every: bool,
    ) -> Vec<SnapPoint> {
        if !(aperture.is_finite() && aperture >= 0.0) || modes.is_empty() {
            return Vec::new();
        }
        self.snap_drawings(
            self.drawing_entities(candidates),
            cursor,
            aperture,
            modes,
            from,
            every,
        )
    }

    fn snap_drawings(
        &self,
        drawings: Vec<(EntityId, Vec<crate::drawing::DrawItem>)>,
        cursor: Point2,
        aperture: f64,
        modes: &[SnapKind],
        from: Option<Point2>,
        every: bool,
    ) -> Vec<SnapPoint> {
        let on = |kind: SnapKind| modes.contains(&kind);
        // The objects the cursor rests on, closest first, each with its
        // curves that are within the aperture; and those curves, closest
        // first. One distance a shape.
        let mut objects: Vec<(EntityId, f64, std::ops::Range<usize>)> = Vec::new();
        let mut near: Vec<(Geometry2, f64)> = Vec::new();
        let mut nodes: Vec<Point2> = Vec::new();
        for (id, items) in drawings {
            let first = near.len();
            let mut closest = f64::INFINITY;
            for item in items {
                let d = match item.shape.curve() {
                    Some(g) => {
                        let d = g.distance_to(cursor);
                        if d <= aperture {
                            near.push((g, d));
                        }
                        d
                    }
                    None => {
                        let d = distance(&item.shape, cursor);
                        let node = match item.shape {
                            Shape::Point(p) => Some(p),
                            Shape::Marker(m) => Some(m.at),
                            _ => None,
                        };
                        if let Some(p) = node
                            && d <= aperture
                        {
                            nodes.push(p);
                        }
                        d
                    }
                };
                closest = closest.min(d);
            }
            if closest <= aperture {
                near[first..].sort_by(|a, b| a.1.total_cmp(&b.1));
                objects.push((id, closest, first..near.len()));
            } else {
                near.truncate(first);
            }
        }
        objects.sort_by(|a, b| a.1.total_cmp(&b.1));
        let by_object = near.clone();
        near.sort_by(|a, b| a.1.total_cmp(&b.1));

        let within = |p: &SnapPoint| p.point.distance_to(cursor) <= aperture;
        // Closest first; a tie keeps the order found.
        let by_distance = |points: &mut Vec<SnapPoint>| {
            points.sort_by(|a, b| {
                a.point
                    .distance_to(cursor)
                    .total_cmp(&b.point.distance_to(cursor))
            });
        };

        let mut points: Vec<SnapPoint> = near
            .iter()
            .flat_map(|(g, _)| key_points(g))
            .filter(|p| p.kind != SnapKind::Center && on(p.kind) && within(p))
            .collect();
        let crossing = if on(SnapKind::Intersection) {
            Some(SnapKind::Intersection)
        } else if on(SnapKind::ApparentIntersection) {
            Some(SnapKind::ApparentIntersection)
        } else {
            None
        };
        if let Some(kind) = crossing {
            for (i, (a, _)) in near.iter().enumerate() {
                for (b, _) in &near[i + 1..] {
                    points.extend(
                        intersection_points(a, b, TOL)
                            .into_iter()
                            .filter(within)
                            .map(|p| SnapPoint { kind, ..p }),
                    );
                }
            }
        }
        if on(SnapKind::Node) {
            points.extend(nodes.into_iter().map(|p| SnapPoint {
                kind: SnapKind::Node,
                point: p,
            }));
        }
        by_distance(&mut points);
        if !every && !points.is_empty() {
            return distinct_places(points);
        }
        let mut out = points;

        // The object under the cursor decides; its point may be far away.
        let whole = [SnapKind::Insertion, SnapKind::GeometricCenter];
        for (id, _, curves) in &objects {
            let mut found: Vec<SnapPoint> = Vec::new();
            for (g, _) in &by_object[curves.clone()] {
                if on(SnapKind::Center) {
                    found.extend(
                        key_points(g)
                            .into_iter()
                            .filter(|p| p.kind == SnapKind::Center),
                    );
                }
                if let Some(from) = from {
                    if on(SnapKind::Perpendicular) {
                        found.extend(perpendicular_points(g, from, TOL));
                    }
                    if on(SnapKind::Tangent) {
                        found.extend(tangent_points(g, from, TOL));
                    }
                }
            }
            if whole.iter().any(|&kind| on(kind)) {
                found.extend(
                    self.object_points3(*id)
                        .into_iter()
                        .filter(|(kind, _)| on(*kind))
                        .filter_map(|(kind, p)| {
                            Some(SnapPoint {
                                kind,
                                point: Point2::new(p.x(), p.y()).ok()?,
                            })
                        }),
                );
            }
            by_distance(&mut found);
            let any = !found.is_empty();
            out.extend(found);
            if !every && any {
                return distinct_places(out);
            }
        }

        if on(SnapKind::Nearest)
            && let Some((g, _)) = near.first()
        {
            out.push(nearest_point(g, cursor));
        }
        distinct_places(out)
    }
}

/// `points` in their order, each place once: the first found there stays.
fn distinct_places(points: Vec<SnapPoint>) -> Vec<SnapPoint> {
    let mut out: Vec<SnapPoint> = Vec::with_capacity(points.len());
    for p in points {
        if !out
            .iter()
            .any(|q| q.point.distance_to(p.point) <= TOL.linear())
        {
            out.push(p);
        }
    }
    out
}

/// A straight or circular segment drawn under the cursor, for object snap
/// tracking (milestone 02.16): Extension follows a line or an arc past its
/// ends, Parallel a line's direction. A polyline's or a block's segments
/// count one by one, as they are drawn.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum TrackCurve {
    /// A line, or a polyline's straight segment.
    Line(Line),
    /// An arc, or a polyline's bulged segment.
    Arc(Arc),
}

impl Document {
    /// The line or arc drawn closest to `cursor`, within `aperture` (world
    /// units); on a tie, the one drawn last. `None` if none is that close,
    /// or the aperture is not a finite distance.
    pub fn track_curve(&self, cursor: Point2, aperture: f64) -> Option<TrackCurve> {
        if !(aperture.is_finite() && aperture >= 0.0) {
            return None;
        }
        track_curve_among(self.drawing_all(), cursor, aperture)
    }

    /// [`Document::track_curve`] among broad-phase candidates supplied in
    /// drawing order.
    pub fn track_curve_candidates(
        &self,
        cursor: Point2,
        aperture: f64,
        candidates: &[EntityId],
    ) -> Option<TrackCurve> {
        if !(aperture.is_finite() && aperture >= 0.0) {
            return None;
        }
        track_curve_among(self.drawing_entities(candidates), cursor, aperture)
    }
}

fn track_curve_among(
    drawings: Vec<(EntityId, Vec<DrawItem>)>,
    cursor: Point2,
    aperture: f64,
) -> Option<TrackCurve> {
    let mut best: Option<(TrackCurve, f64)> = None;
    for (_, items) in &drawings {
        // A text's letters are drawn as lines after its box: not segments.
        let mut texts: Vec<Bounds2> = Vec::new();
        for item in items {
            let (curve, d) = match item.shape {
                Shape::Text(b) => {
                    texts.push(b);
                    continue;
                }
                Shape::Line(l) if texts.iter().any(|b| in_box(*b, l)) => continue,
                Shape::Line(l) => (TrackCurve::Line(l), l.distance_to(cursor)),
                Shape::Arc(a) => (TrackCurve::Arc(a), a.distance_to(cursor)),
                Shape::Edge(Geometry2::Line(l)) => (TrackCurve::Line(l), l.distance_to(cursor)),
                Shape::Edge(Geometry2::Arc(a)) => (TrackCurve::Arc(a), a.distance_to(cursor)),
                _ => continue,
            };
            // `<=`: on a tie, the one drawn later.
            if d <= aperture && best.is_none_or(|(_, b)| d <= b) {
                best = Some((curve, d));
            }
        }
    }
    best.map(|(curve, _)| curve)
}

/// Whether a line lies in a text's box: one of its letters' strokes.
fn in_box(b: Bounds2, l: Line) -> bool {
    b.contains_point(l.start(), TOL) && b.contains_point(l.end(), TOL)
}

/// [`Document::pick`] among shapes drawn elsewhere: in a view's plane
/// (ADR 0030), by the same rules. `drawings` in drawing order.
pub fn pick_among<'a>(
    drawings: impl IntoIterator<Item = (EntityId, &'a [DrawItem])>,
    at: Point2,
    aperture: f64,
) -> Option<EntityId> {
    if !(aperture.is_finite() && aperture >= 0.0) {
        return None;
    }
    let tie = TOL.linear() * (1.0 + aperture);
    let mut best: Option<(EntityId, f64)> = None;
    // A hatch lies under the rest: only where nothing else is.
    let mut best_hatch: Option<(EntityId, f64)> = None;
    for (id, items) in drawings {
        let (mut d, mut hatch) = (f64::INFINITY, f64::INFINITY);
        for item in items {
            if !item.shape.is_hatch() {
                d = d.min(distance(&item.shape, at));
            } else if best.is_none() {
                hatch = hatch.min(hatch_distance(&item.shape, at, aperture));
            }
        }
        if d <= aperture && best.is_none_or(|(_, b)| d <= b + tie) {
            best = Some((id, d));
        }
        if hatch <= aperture && best_hatch.is_none_or(|(_, b)| hatch <= b + tie) {
            best_hatch = Some((id, hatch));
        }
    }
    best.or(best_hatch).map(|(id, _)| id)
}

/// [`Document::select_window`] among shapes drawn elsewhere: in a view's
/// plane (ADR 0030), by the same rules. In drawing order.
pub fn select_among<'a>(
    drawings: impl IntoIterator<Item = (EntityId, &'a [DrawItem])>,
    area: Bounds2,
    crossing: bool,
) -> Vec<EntityId> {
    drawings
        .into_iter()
        .filter(|(_, items)| !items.is_empty())
        .filter(|(_, items)| {
            if crossing {
                items.iter().any(|item| touches(&item.shape, area))
            } else {
                items
                    .iter()
                    .all(|item| area.contains(item.shape.bounds(), TOL))
            }
        })
        .map(|(id, _)| id)
        .collect()
}

/// How far a shape is from `at`: to the curve, the point, or a box (zero
/// inside it).
fn distance(shape: &Shape, at: Point2) -> f64 {
    match *shape {
        Shape::Point(p) => p.distance_to(at),
        Shape::Marker(m) => m.at.distance_to(at),
        Shape::Text(b) | Shape::Placeholder(b) => {
            let dx = (b.min().x() - at.x()).max(at.x() - b.max().x()).max(0.0);
            let dy = (b.min().y() - at.y()).max(at.y() - b.max().y()).max(0.0);
            dx.hypot(dy)
        }
        // A wide polyline is picked anywhere on its band.
        Shape::Triangle(t) if in_triangle(t, at) => 0.0,
        Shape::Triangle([a, b, c]) => [(a, b), (b, c), (c, a)]
            .into_iter()
            .filter_map(|(p, q)| Line::new(p, q).ok())
            .map(|l| l.distance_to(at))
            .fold(f64::INFINITY, f64::min),
        // An area is no curve to snap to: [`hatch_distance`] picks it.
        Shape::Fill(_) | Shape::Gradient(_) | Shape::Pattern(_) => f64::INFINITY,
        _ => shape.curve().map_or(f64::INFINITY, |g| g.distance_to(at)),
    }
}

/// How far what a hatch draws is from `at`, up to `aperture`: a solid fill
/// anywhere on it, a pattern by its strokes. Its boundary, as any curve.
fn hatch_distance(shape: &Shape, at: Point2, aperture: f64) -> f64 {
    match shape {
        Shape::Fill(area) if area.contains(at) => 0.0,
        Shape::Gradient(fill) if fill.gradient.area().contains(at) => 0.0,
        Shape::Pattern(pattern) => {
            let Ok(around) = Bounds2::from_point(at).expanded(aperture) else {
                return f64::INFINITY;
            };
            match strokes_in(pattern, around) {
                Some(strokes) => strokes
                    .iter()
                    .map(|s| match *s {
                        PatternStroke::Dash(a, b) => {
                            Line::new(a, b).map_or(a.distance_to(at), |l| l.distance_to(at))
                        }
                        PatternStroke::Dot(p) => p.distance_to(at),
                    })
                    .fold(f64::INFINITY, f64::min),
                // Too many to tell apart: an even tone.
                None if pattern.area.contains(at) => 0.0,
                None => f64::INFINITY,
            }
        }
        _ => distance(shape, at),
    }
}

/// The strokes of `pattern` in `region`; `None` when they are too many to
/// go through one by one.
fn strokes_in(pattern: &HatchPattern, region: Bounds2) -> Option<Vec<PatternStroke>> {
    if !pattern.area.bounds().intersects(region, TOL) {
        return Some(Vec::new());
    }
    pattern
        .area
        .strokes(&pattern.lines, Some(region), MOST_STROKES)
}

/// The most strokes gone through to pick or select a pattern.
const MOST_STROKES: usize = 10_000;

/// Whether `test` holds for some stroke of `pattern` in `region`, or the
/// strokes there are too many and `point` lies among them.
fn some_stroke(
    pattern: &HatchPattern,
    region: Bounds2,
    point: Point2,
    test: impl Fn(&PatternStroke) -> bool,
) -> bool {
    match strokes_in(pattern, region) {
        Some(strokes) => strokes.iter().any(test),
        None => pattern.area.contains(point),
    }
}

/// Whether a shape touches `area`: a point inside it, a box overlapping it,
/// a curve with a point inside it or crossing one of its edges.
fn touches(shape: &Shape, area: Bounds2) -> bool {
    if !area.intersects(shape.bounds(), TOL) {
        return false;
    }
    if let Shape::Triangle(t) = *shape {
        // Inside one another, or an edge crossing.
        return t.iter().any(|&p| area.contains_point(p, TOL))
            || area.corners().iter().any(|&p| in_triangle(t, p))
            || [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])]
                .into_iter()
                .filter_map(|(p, q)| Line::new(p, q).ok().map(Geometry2::from))
                .any(|side| {
                    edges(area)
                        .into_iter()
                        .any(|edge| !arq_geometry::intersect(&side, &edge, TOL).is_empty())
                });
    }
    // Its boundary comes as curves too: here, a window inside it.
    match shape {
        Shape::Fill(filled) => return filled.contains(area.center()),
        Shape::Gradient(fill) => return fill.gradient.area().contains(area.center()),
        Shape::Pattern(pattern) => {
            return some_stroke(pattern, area, area.center(), |_| true);
        }
        _ => {}
    }
    let Some(g) = shape.curve() else {
        return true; // a point or box whose box meets the area
    };
    if area.contains_point(g.point_at(0.0), TOL) {
        return true;
    }
    edges(area)
        .into_iter()
        .any(|edge| !arq_geometry::intersect(&g, &edge, TOL).is_empty())
}

/// Polygon counterpart of `touches`, using exact curves and the same text boxes.
fn touches_polygon(shape: &Shape, polygon: &SelectionPolygon) -> bool {
    if !polygon.bounds().intersects(shape.bounds(), TOL) {
        return false;
    }
    if let Some(curve) = shape.curve() {
        return polygon.touches_curve(&curve, TOL);
    }
    match *shape {
        Shape::Point(point) => polygon.contains(point, TOL),
        Shape::Marker(m) => polygon.contains(m.at, TOL),
        Shape::Text(bounds) | Shape::Placeholder(bounds) => {
            bounds
                .corners()
                .iter()
                .any(|&point| polygon.contains(point, TOL))
                || polygon
                    .vertices()
                    .iter()
                    .any(|&point| bounds.contains_point(point, TOL))
                || edges(bounds)
                    .into_iter()
                    .any(|edge| polygon.touches_curve(&edge, TOL))
        }
        Shape::Triangle(triangle) => {
            triangle.iter().any(|&point| polygon.contains(point, TOL))
                || polygon
                    .vertices()
                    .iter()
                    .any(|&point| in_triangle(triangle, point))
                || [
                    (triangle[0], triangle[1]),
                    (triangle[1], triangle[2]),
                    (triangle[2], triangle[0]),
                ]
                .into_iter()
                .filter_map(|(a, b)| Line::new(a, b).ok())
                .any(|edge| polygon.touches_curve(&edge.into(), TOL))
        }
        // Its boundary comes as curves too: here, a polygon inside it.
        Shape::Fill(ref area) => area.contains(polygon.vertices()[0]),
        Shape::Gradient(ref fill) => fill.gradient.area().contains(polygon.vertices()[0]),
        Shape::Pattern(ref pattern) => some_stroke(
            pattern,
            polygon.bounds(),
            polygon.vertices()[0],
            |stroke| match *stroke {
                PatternStroke::Dash(a, b) => {
                    Line::new(a, b).is_ok_and(|l| polygon.touches_curve(&l.into(), TOL))
                }
                PatternStroke::Dot(p) => polygon.contains(p, TOL),
            },
        ),
        _ => unreachable!("curves handled above"),
    }
}

/// A selection polygon's edges, as curves to intersect.
fn polygon_edges(polygon: &SelectionPolygon) -> Vec<Geometry2> {
    let corners = polygon.vertices();
    (0..corners.len())
        .filter_map(|i| Line::new(corners[i], corners[(i + 1) % corners.len()]).ok())
        .map(Geometry2::from)
        .collect()
}

/// Whether a shape lies wholly inside the polygon: a point of it inside and
/// none of its outline meeting an edge.
fn inside_polygon(shape: &Shape, polygon: &SelectionPolygon, edges: &[Geometry2]) -> bool {
    if !polygon.bounds().contains(shape.bounds(), TOL) {
        return false;
    }
    let clear = |g: &Geometry2| edges.iter().all(|e| intersect(g, e, TOL).is_empty());
    if let Some(curve) = shape.curve() {
        return polygon.contains(curve.point_at(0.0), TOL) && clear(&curve);
    }
    match *shape {
        Shape::Point(point) => polygon.contains(point, TOL),
        Shape::Marker(m) => polygon.contains(m.at, TOL),
        Shape::Text(bounds) | Shape::Placeholder(bounds) => {
            bounds
                .corners()
                .iter()
                .all(|&point| polygon.contains(point, TOL))
                && edges_of(bounds).iter().all(clear)
        }
        Shape::Triangle(triangle) => {
            triangle.iter().all(|&point| polygon.contains(point, TOL))
                && triangle_edges(triangle).iter().all(clear)
        }
        // Its boundary, which comes as curves too, says it.
        Shape::Fill(_) | Shape::Gradient(_) | Shape::Pattern(_) => true,
        _ => unreachable!("curves handled above"),
    }
}

/// Whether a shape meets a fence segment.
fn meets_segment(shape: &Shape, segment: Line) -> bool {
    let reach = Bounds2::new(segment.start(), segment.end());
    if !reach.intersects(shape.bounds(), TOL) {
        return false;
    }
    let fence: Geometry2 = segment.into();
    let crossed = |g: &Geometry2| !intersect(g, &fence, TOL).is_empty();
    if let Some(curve) = shape.curve() {
        return crossed(&curve);
    }
    match *shape {
        Shape::Point(point) => segment.distance_to(point) <= TOL.linear(),
        Shape::Marker(m) => segment.distance_to(m.at) <= TOL.linear(),
        Shape::Text(bounds) | Shape::Placeholder(bounds) => {
            bounds.contains_point(segment.start(), TOL) || edges_of(bounds).iter().any(crossed)
        }
        Shape::Triangle(triangle) => {
            in_triangle(triangle, segment.start()) || triangle_edges(triangle).iter().any(crossed)
        }
        // Its boundary comes as curves too: here, a fence inside it.
        Shape::Fill(ref area) => area.contains(segment.start()),
        Shape::Gradient(ref fill) => fill.gradient.area().contains(segment.start()),
        Shape::Pattern(ref pattern) => {
            some_stroke(pattern, reach, segment.start(), |stroke| match *stroke {
                PatternStroke::Dash(a, b) => Line::new(a, b).is_ok_and(|l| crossed(&l.into())),
                PatternStroke::Dot(p) => segment.distance_to(p) <= TOL.linear(),
            })
        }
        _ => unreachable!("curves handled above"),
    }
}

fn triangle_edges([a, b, c]: [Point2; 3]) -> Vec<Geometry2> {
    [(a, b), (b, c), (c, a)]
        .into_iter()
        .filter_map(|(p, q)| Line::new(p, q).ok().map(Geometry2::from))
        .collect()
}

/// Whether `q` lies in the triangle, its edges included.
pub(crate) fn in_triangle([a, b, c]: [Point2; 3], q: Point2) -> bool {
    let side = |u: Point2, w: Point2| (w - u).cross(q - u);
    let (d1, d2, d3) = (side(a, b), side(b, c), side(c, a));
    (d1 >= 0.0 && d2 >= 0.0 && d3 >= 0.0) || (d1 <= 0.0 && d2 <= 0.0 && d3 <= 0.0)
}

/// The edges of a box; none of zero length (a flat box is one segment, a
/// point box has no edges).
fn edges_of(area: Bounds2) -> Vec<Geometry2> {
    edges(area)
}

fn edges(area: Bounds2) -> Vec<Geometry2> {
    let [a, b, c, d] = area.corners();
    [(a, b), (b, c), (c, d), (d, a)]
        .into_iter()
        .filter_map(|(p, q)| Line::new(p, q).ok().map(Geometry2::from))
        .collect()
}

#[cfg(test)]
#[path = "pick_tests.rs"]
mod tests;
