//! Associative dimensions follow their objects (ADR 0059 D4, delivery 4a):
//! the parametric engine's first real evaluator (ADR 0056 D4).
//!
//! An `AcDbDimAssoc` names, for each of a dimension's measured points, an
//! object snap on an object, as AutoCAD's samples write it:
//! - the snap: endpoint (1), midpoint (2), center (3), intersection (6)
//!   with its second object, nearest (10), start point (13);
//! - the object, and on a lightweight polyline the segment (its GS
//!   marker: segment `k` runs from vertex `k - 1` to vertex `k`);
//! - a place along it (`osnap_distance`): 0 at a line's or a segment's
//!   start and 1 at its end, an angle on an arc or a circle, the place on
//!   the first object for an intersection.
//!
//! ProgeCAD goes by the snap alone: an arc's end is an endpoint, whatever
//! its angle, and its start a start point. Ours wrote both as start points
//! until 2026-12-27; those are still read by their angle, and written right
//! once they follow their arc.
//!
//! The evaluator finds each point on the object as it is now. When it
//! moved because the object did, the dimension follows it, its block made
//! again. When it moved because the dimension itself was edited alone (a
//! MOVE of the dimension, a grip or STRETCH of an extension line's
//! origin), that point no longer holds, as AutoCAD's: its reference is
//! dropped, and a dimension left with none is no longer associative.
//!
//! Followed: linear (rotated) and aligned dimensions, the first two slots,
//! one reference each, on lines, arcs, circles and lightweight polylines
//! in the plan; radius and diameter dimensions by their arc's or circle's
//! center, the second slot (delivery 5b); angular dimensions (delivery
//! 6b) by the slots of ObjectARX's `dbdimassoc.h`: by two lines, the first
//! line's start and end, then the second's; by three points, the first and
//! second points, then the vertex. An angle by a circle keeps the points
//! picked on it by their angles, as ProgeCAD's (nearest, on a whole circle
//! only). Anything else is kept as read, its dimension as stored.

use std::collections::BTreeSet;
use std::f64::consts::TAU;

use acadrust::entities::Dimension;
use acadrust::objects::{AssocDimensionAssociation, AssocDimensionReference};
use acadrust::types::Vector3;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::snap::intersection_points;
use arq_geometry::{Arc, Circle, Geometry2, Line, Point2, Tolerance};

use crate::associativity::{EvaluateError, Evaluator, Link, Regenerated};

/// AutoCAD's snap kinds, as `AcDbOsnapPointRef` keeps them.
const ENDPOINT: u8 = 1;
const MIDPOINT: u8 = 2;
const CENTER: u8 = 3;
const INTERSECTION: u8 = 6;
const NEAREST: u8 = 10;
const START: u8 = 13;

/// How close a point is to where its reference puts it to be the same.
fn same(a: Point2, b: Point2) -> bool {
    a.distance_to(b) <= 1e-9 * (1.0 + a.x().abs().max(a.y().abs()))
}

/// The evaluator of associative dimensions.
pub(crate) struct DimensionFollows;

impl Evaluator for DimensionFollows {
    fn follows(&self, cad: &CadDocument, association: &AssocDimensionAssociation) -> bool {
        // One the generator does not make (an annotative one, 04.14) could
        // not be drawn where it goes: kept as read, as stored.
        let Some(EntityType::Dimension(d)) = cad.get_entity(association.dimension) else {
            return false;
        };
        if crate::dimension_block::generate(cad, d, &d.base().common.layer).is_none() {
            return false;
        }
        let [first, second, third, fourth] = &association.references;
        if matches!(d.as_ref(), Dimension::Radius(_) | Dimension::Diameter(_)) {
            // A radius or diameter by its arc's or circle's center, the
            // second slot, as AutoCAD writes it.
            return first.is_empty()
                && third.is_empty()
                && fourth.is_empty()
                && matches!(&second[..], [r] if r.osnap_type == CENTER
                    && supported(cad, r)
                    && circle_of(cad, r.xrefs[0]).is_some());
        }
        let one_each = |slots: &[&Vec<AssocDimensionReference>]| {
            slots.iter().any(|slot| !slot.is_empty())
                && slots
                    .iter()
                    .all(|slot| slot.len() <= 1 && slot.iter().all(|r| supported(cad, r)))
        };
        match d.as_ref() {
            Dimension::Angular2Ln(_) => return one_each(&[first, second, third, fourth]),
            Dimension::Angular3Pt(_) => {
                return fourth.is_empty() && one_each(&[first, second, third]);
            }
            _ => {}
        }
        let measured = matches!(d.as_ref(), Dimension::Linear(_) | Dimension::Aligned(_));
        measured
            && third.is_empty()
            && fourth.is_empty()
            && !(first.is_empty() && second.is_empty())
            && [first, second]
                .into_iter()
                .all(|slot| slot.len() <= 1 && slot.iter().all(|r| supported(cad, r)))
    }

    fn regenerate(
        &self,
        cad: &CadDocument,
        link: &Link,
        touched: &BTreeSet<Handle>,
    ) -> Result<Regenerated, EvaluateError> {
        let Some(EntityType::Dimension(dim)) = cad.get_entity(link.dependent) else {
            return Ok(Regenerated::Dissociate);
        };
        let Some(association) = association_of(cad, link.association) else {
            return Ok(Regenerated::Dissociate);
        };
        let mut association = association.clone();
        let edited = touched.contains(&link.dependent);
        if let Some(r) = crate::dimension_block::radial_of(dim) {
            return Ok(follow_radial(cad, dim, &r, association, edited, touched));
        }
        let now = measured_points(dim);
        let mut moved: [Option<Point2>; 4] = [None; 4];
        for (slot, at) in now.iter().enumerate() {
            let Some(reference) = association.references[slot].first_mut() else {
                continue;
            };
            let objects_edited = reference
                .xrefs
                .iter()
                .chain(&reference.intersection_objects)
                .any(|h| touched.contains(h));
            if edited
                && objects_edited
                && let Some(along) = at.and_then(|at| round_circle(cad, reference, at))
            {
                // Turned or mirrored with its circle: still on it, at
                // another angle.
                reference.osnap_distance = along;
                continue;
            }
            let (Some(found), Some(at)) = (place(cad, reference, *at), *at) else {
                association.references[slot].clear();
                continue;
            };
            if same(found.point, at) {
                continue;
            }
            if edited && !objects_edited {
                // The dimension's own point moved away from its object.
                association.references[slot].clear();
                continue;
            }
            reference.osnap_distance = found.along;
            reference.osnap_type = found.snap;
            moved[slot] = Some(found.point);
        }
        let original = association_of(cad, link.association);
        if moved == [None; 4] {
            return Ok(if original == Some(&association) {
                Regenerated::Unchanged
            } else {
                Regenerated::Followed {
                    entity: None,
                    association: Box::new(association),
                }
            });
        }
        let mut followed = dim.clone();
        if matches!(
            dim.as_ref(),
            Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_)
        ) {
            // Each point moved in the plan, at its height.
            let z = dim.base().definition_point.z;
            let lifted = moved.map(|p| p.map(|p| Vector3::new(p.x(), p.y(), z)));
            match crate::dimension_block::angular_followed(dim, lifted) {
                Some(d) => *followed = d,
                // Its lines or points make no angle now, as AutoCAD's then.
                None => return Ok(Regenerated::Dissociate),
            }
        } else if crate::dimension_edit::follow(&mut followed, moved[0], moved[1]).is_err() {
            // Its points met: it measures nothing, as AutoCAD's then.
            return Ok(Regenerated::Dissociate);
        }
        let layer = followed.base().common.layer.clone();
        if crate::dimension_block::generate(cad, &followed, &layer).is_none() {
            return Ok(Regenerated::Unchanged); // drawn by its stored block
        }
        let mut entity = EntityType::Dimension(followed);
        // Written from its fields: the bytes it was read from would say
        // where it was.
        entity.common_mut().raw_record = None;
        Ok(Regenerated::Followed {
            entity: Some(Box::new(entity)),
            association: Box::new(association),
        })
    }
}

/// A radius or diameter `dim`, `r` its points, following its arc or
/// circle: moved with its center, its arrow at the radius now along the
/// same direction, its text kept as far from its arrow. Edited alone, it
/// no longer follows it.
fn follow_radial(
    cad: &CadDocument,
    dim: &Dimension,
    r: &crate::dimension_block::RadialPoints,
    mut association: AssocDimensionAssociation,
    edited: bool,
    touched: &BTreeSet<Handle>,
) -> Regenerated {
    let reference = &association.references[1][0];
    let object = reference.xrefs[0];
    let Some((center, radius)) = circle_of(cad, object) else {
        return Regenerated::Dissociate;
    };
    let was = Point2::new(r.center.x, r.center.y).ok();
    let same_radius = (radius - r.radius).abs() <= 1e-9 * (1.0 + radius);
    if was.is_some_and(|w| same(w, center)) && same_radius {
        return Regenerated::Unchanged;
    }
    if edited && !touched.contains(&object) {
        association.references[1].clear();
        return Regenerated::Followed {
            entity: None,
            association: Box::new(association),
        };
    }
    let mut followed = dim.clone();
    let c = Vector3::new(center.x(), center.y(), r.center.z);
    let u = (r.tip - r.center) * (1.0 / r.radius);
    let tip = c + u * radius;
    let shift = tip - r.tip;
    match &mut followed {
        Dimension::Radius(d) => {
            d.angle_vertex = c;
            d.definition_point = tip;
            d.base.definition_point = tip;
        }
        Dimension::Diameter(d) => {
            d.angle_vertex = tip;
            d.definition_point = c - u * radius;
            d.base.definition_point = d.definition_point;
        }
        _ => return Regenerated::Unchanged,
    }
    followed.base_mut().text_middle_point = followed.base().text_middle_point + shift;
    let layer = followed.base().common.layer.clone();
    if crate::dimension_block::generate(cad, &followed, &layer).is_none() {
        return Regenerated::Unchanged;
    }
    let mut entity = EntityType::Dimension(Box::new(followed));
    entity.common_mut().raw_record = None;
    Regenerated::Followed {
        entity: Some(Box::new(entity)),
        association: Box::new(association),
    }
}

/// The center and radius of arc or circle `h`, in the plan.
pub(crate) fn circle_of(cad: &CadDocument, h: Handle) -> Option<(Point2, f64)> {
    match curve_of(cad, h, 0)? {
        (Geometry2::Arc(a), _) => Some((a.center(), a.radius())),
        (Geometry2::Circle(c), _) => Some((c.center(), c.radius())),
        _ => None,
    }
}

fn association_of(cad: &CadDocument, handle: Handle) -> Option<&AssocDimensionAssociation> {
    use acadrust::objects::{AssociativeData, ObjectType};
    match cad.objects.get(&handle) {
        Some(ObjectType::Associative(o)) => match &o.data {
            AssociativeData::DimensionAssociation(a) => Some(a),
            _ => None,
        },
        _ => None,
    }
}

/// A dimension's measured points, in plan: what its slots' references
/// give.
fn measured_points(dim: &Dimension) -> [Option<Point2>; 4] {
    let plan = |v: Vector3| Point2::new(v.x, v.y).ok();
    match dim {
        Dimension::Linear(l) => [plan(l.first_point), plan(l.second_point), None, None],
        Dimension::Aligned(a) => [plan(a.first_point), plan(a.second_point), None, None],
        // A radius's or diameter's center, which its arc or circle gives.
        Dimension::Radius(r) => [None, plan(r.angle_vertex), None, None],
        Dimension::Diameter(d) => [None, plan(d.center()), None, None],
        // kXline1Start, kXline1End, kXline2Start, kXline2End.
        Dimension::Angular2Ln(a) => [
            plan(a.first_point),
            plan(a.second_point),
            plan(a.angle_vertex),
            plan(a.definition_point),
        ],
        // kXline1Point, kXline2Point, kVertexPoint.
        Dimension::Angular3Pt(a) => [
            plan(a.first_point),
            plan(a.second_point),
            plan(a.angle_vertex),
            None,
        ],
        _ => [None; 4],
    }
}

/// Whether the evaluator follows `reference`: a snap and objects it knows.
fn supported(cad: &CadDocument, reference: &AssocDimensionReference) -> bool {
    let known = |h: &Handle| {
        matches!(
            cad.get_entity(*h),
            Some(
                EntityType::Line(_)
                    | EntityType::Arc(_)
                    | EntityType::Circle(_)
                    | EntityType::LwPolyline(_)
            )
        )
    };
    let crossing = if reference.osnap_type == INTERSECTION {
        reference.intersection_objects.len() == 1 && known(&reference.intersection_objects[0])
    } else {
        reference.intersection_objects.is_empty()
    };
    // The nearest point is a whole circle's: how it is kept on the others
    // is not known from a sample.
    let snapped = match reference.osnap_type {
        ENDPOINT | MIDPOINT | CENTER | INTERSECTION | START => true,
        NEAREST => matches!(
            reference.xrefs.first().and_then(|h| cad.get_entity(*h)),
            Some(EntityType::Circle(_))
        ),
        _ => false,
    };
    reference.class_name == "AcDbOsnapPointRef"
        && snapped
        && reference.xrefs.len() == 1
        && known(&reference.xrefs[0])
        && crossing
        && reference.xref_paths.is_empty()
        && reference.intersection_xref_paths.is_empty()
}

/// Where a reference puts its point, and its place along its object.
struct Found {
    point: Point2,
    along: f64,
    /// The snap that names it.
    snap: u8,
}

/// One curve of an object, as a reference names it, and whether it runs
/// against its parameter (a polyline's segment bulging clockwise).
fn curve_of(cad: &CadDocument, handle: Handle, marker: i32) -> Option<(Geometry2, bool)> {
    let flat = |n: Vector3| n.x.abs() < 1e-12 && n.y.abs() < 1e-12 && n.z > 0.0;
    let at = |x: f64, y: f64| Point2::new(x, y).ok();
    match cad.get_entity(handle)? {
        EntityType::Line(l) => {
            let line = Line::new(at(l.start.x, l.start.y)?, at(l.end.x, l.end.y)?).ok()?;
            Some((line.into(), false))
        }
        EntityType::Arc(a) if flat(a.normal) => {
            let arc = Arc::new(
                at(a.center.x, a.center.y)?,
                a.radius,
                a.start_angle,
                a.end_angle,
            )
            .ok()?;
            Some((arc.into(), false))
        }
        EntityType::Circle(c) if flat(c.normal) => {
            let circle = Circle::new(at(c.center.x, c.center.y)?, c.radius).ok()?;
            Some((circle.into(), false))
        }
        EntityType::LwPolyline(p) if flat(p.normal) => {
            let n = p.vertices.len();
            let segments = if p.is_closed { n } else { n.saturating_sub(1) };
            let k = usize::try_from(marker).ok()?;
            if k == 0 || k > segments {
                return None;
            }
            let (a, b) = (&p.vertices[k - 1], &p.vertices[k % n]);
            let (start, end) = (
                at(a.location.x, a.location.y)?,
                at(b.location.x, b.location.y)?,
            );
            if a.bulge == 0.0 {
                Some((Line::new(start, end).ok()?.into(), false))
            } else {
                let (arc, reversed) = Arc::from_bulge(start, end, a.bulge).ok()?;
                Some((arc.into(), reversed))
            }
        }
        _ => None,
    }
}

/// The point at `t` along `curve` (0 its start, 1 its end; an angle on a
/// whole circle).
fn point_along(curve: &Geometry2, reversed: bool, t: f64) -> Option<Point2> {
    match *curve {
        Geometry2::Line(l) => Some(l.point_at(t)),
        Geometry2::Arc(a) if reversed => Some(a.point_at(1.0 - t)),
        Geometry2::Arc(a) => Some(a.point_at(t)),
        Geometry2::Circle(c) => Some(c.point_at_angle(t)),
        _ => None,
    }
}

/// An angle's distance to another, round the circle.
fn turn_between(a: f64, b: f64) -> f64 {
    let d = (a - b).rem_euclid(TAU);
    d.min(TAU - d)
}

/// The angle of `point` round the circle `reference` keeps it on by one
/// (nearest); `None` when it is not on that circle now.
fn round_circle(
    cad: &CadDocument,
    reference: &AssocDimensionReference,
    point: Point2,
) -> Option<f64> {
    if reference.osnap_type != NEAREST {
        return None;
    }
    let object = *reference.xrefs.first()?;
    let (curve, reversed) = curve_of(cad, object, reference.main_gs_marker)?;
    (matches!(curve, Geometry2::Circle(_)) && on_curve(&curve, point))
        .then(|| along_of(cad, object, &curve, reversed, point).rem_euclid(TAU))
}

/// Whether `point` is on `curve`.
fn on_curve(curve: &Geometry2, point: Point2) -> bool {
    curve.distance_to(point) <= 1e-9 * (1.0 + point.x().abs().max(point.y().abs()))
}

/// Where `reference` puts its point now; `None` when its object no longer
/// gives one. `at` is where the dimension has it, to choose among
/// intersections.
fn place(
    cad: &CadDocument,
    reference: &AssocDimensionReference,
    at: Option<Point2>,
) -> Option<Found> {
    let object = *reference.xrefs.first()?;
    let (curve, reversed) = curve_of(cad, object, reference.main_gs_marker)?;
    let along = reference.osnap_distance;
    let whole_arc = matches!(cad.get_entity(object), Some(EntityType::Arc(_)));
    let snap = reference.osnap_type;
    let found = |point| Some(Found { point, along, snap });
    match (reference.osnap_type, &curve) {
        (CENTER, Geometry2::Arc(a)) => found(a.center()),
        (CENTER, Geometry2::Circle(c)) => found(c.center()),
        (NEAREST, Geometry2::Circle(c)) => found(c.point_at_angle(along)),
        (MIDPOINT, Geometry2::Line(l)) => found(l.midpoint()),
        (MIDPOINT, Geometry2::Arc(a)) => found(a.midpoint()),
        // An arc's ends are kept by their angle: the nearer end to it.
        (ENDPOINT | START, Geometry2::Arc(a)) if whole_arc => {
            // The end it was written at, else the one it names, or the
            // nearer to a start point, which may be an end written by us;
            // the end when both are as near (it grew or shrank from it).
            let start = turn_between(along, a.start_angle());
            let end = turn_between(along, a.end_angle());
            let exact = 1e-12;
            if start <= exact || (snap == START && end > exact && start < end) {
                Some(Found {
                    point: a.start_point(),
                    along: a.start_angle(),
                    snap: START,
                })
            } else {
                let mut angle = a.end_angle();
                if angle < a.start_angle() {
                    angle += TAU;
                }
                Some(Found {
                    point: a.end_point(),
                    along: angle,
                    snap: ENDPOINT,
                })
            }
        }
        (ENDPOINT | START, Geometry2::Line(_) | Geometry2::Arc(_)) => {
            found(point_along(&curve, reversed, along.clamp(0.0, 1.0))?)
        }
        (INTERSECTION, _) => {
            let other = *reference.intersection_objects.first()?;
            let (second, _) = curve_of(cad, other, reference.intersection_gs_marker)?;
            let near = if whole_arc {
                match &curve {
                    Geometry2::Arc(a) => Some(a.circle().point_at_angle(along)),
                    _ => None,
                }
            } else {
                point_along(&curve, reversed, along)
            }
            .or(at)?;
            intersection_points(&curve, &second, Tolerance::DEFAULT)
                .into_iter()
                .map(|s| s.point)
                .min_by(|a, b| a.distance_to(near).total_cmp(&b.distance_to(near)))
                .and_then(found)
        }
        _ => None,
    }
}

/// How a dimension's measured point was given, for it to be associative
/// (ADR 0059 D4, delivery 4b): the object snap it was picked with, and the
/// object picked when the user picked one whole (`<select object>`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DimensionAnchor {
    /// The snap: endpoint, midpoint, center or intersection (apparent
    /// intersection counted as one, as in the plan they are the same), or
    /// nearest for a point of the circle `entity` names.
    pub snap: arq_geometry::snap::SnapKind,
    /// The object it is on, when known; otherwise the drawing's objects
    /// through the point are looked at.
    pub entity: Option<crate::EntityId>,
}

/// AutoCAD's snap number for `snap`, when a dimension follows it.
fn snap_number(snap: arq_geometry::snap::SnapKind) -> Option<u8> {
    use arq_geometry::snap::SnapKind as K;
    match snap {
        K::Endpoint => Some(ENDPOINT),
        K::Midpoint => Some(MIDPOINT),
        K::Center => Some(CENTER),
        K::Intersection | K::ApparentIntersection => Some(INTERSECTION),
        _ => None,
    }
}

/// The curves of `handle` a reference can name: the object itself, or a
/// lightweight polyline's segments by their GS marker.
fn curves(cad: &CadDocument, handle: Handle) -> Vec<(i32, Geometry2, bool)> {
    let markers: Vec<i32> = match cad.get_entity(handle) {
        Some(EntityType::Line(_) | EntityType::Arc(_) | EntityType::Circle(_)) => vec![0],
        Some(EntityType::LwPolyline(p)) => {
            let n = p.vertices.len();
            let segments = if p.is_closed { n } else { n.saturating_sub(1) };
            (1..=segments)
                .filter_map(|k| i32::try_from(k).ok())
                .collect()
        }
        _ => Vec::new(),
    };
    markers
        .into_iter()
        .filter_map(|m| curve_of(cad, handle, m).map(|(g, reversed)| (m, g, reversed)))
        .collect()
}

/// Where `point` lies along `curve` as a reference keeps it: a line's or a
/// segment's parameter from 0 to 1, an arc's or a circle's angle.
fn along_of(
    cad: &CadDocument,
    handle: Handle,
    curve: &Geometry2,
    reversed: bool,
    point: Point2,
) -> f64 {
    let whole_arc = matches!(cad.get_entity(handle), Some(EntityType::Arc(_)));
    match *curve {
        Geometry2::Line(l) => {
            let v = l.vector();
            let w = point - l.start();
            (w.x() * v.x() + w.y() * v.y()) / (v.x() * v.x() + v.y() * v.y())
        }
        Geometry2::Circle(c) => (point.y() - c.center().y()).atan2(point.x() - c.center().x()),
        Geometry2::Arc(a) => {
            let angle = (point.y() - a.center().y()).atan2(point.x() - a.center().x());
            let turned = (angle - a.start_angle()).rem_euclid(TAU);
            if whole_arc {
                a.start_angle() + turned
            } else {
                let t = turned / a.sweep();
                if reversed { 1.0 - t } else { t }
            }
        }
        _ => 0.0,
    }
}

/// A reference to `object`, its segment `marker`, by the snap `kind` at
/// `along`; an intersection with the `other` object and its segment.
fn snapped_on(
    object: Handle,
    marker: i32,
    kind: u8,
    along: f64,
    other: Option<(Handle, i32)>,
) -> AssocDimensionReference {
    AssocDimensionReference {
        class_name: "AcDbOsnapPointRef".into(),
        osnap_type: kind,
        xrefs: vec![object],
        main_subent_type: 2,
        main_gs_marker: marker,
        osnap_distance: along,
        // Unset, as AutoCAD writes it.
        osnap_point: Vector3::new(0.0, 0.0, 2e50),
        intersection_objects: other.map(|(h, _)| h).into_iter().collect(),
        intersection_subent_type: if other.is_some() { 2 } else { 0 },
        intersection_gs_marker: other.map_or(0, |(_, m)| m),
        ..AssocDimensionReference::default()
    }
}

/// The reference that puts a point at `point` by `anchor`'s snap, as
/// AutoCAD writes it: `None` when no line, arc, circle or lightweight
/// polyline gives it there. The object `anchor` names comes first; else
/// the last drawn, as the one seen on top.
fn reference_at(
    cad: &CadDocument,
    anchor: DimensionAnchor,
    point: Point2,
) -> Option<AssocDimensionReference> {
    let snap = match (anchor.snap, anchor.entity) {
        // A point on the circle an angle measures, by its angle.
        (arq_geometry::snap::SnapKind::Nearest, Some(circle)) => {
            let mut near = snapped_on(Handle::new(circle), 0, NEAREST, 0.0, None);
            near.osnap_distance = round_circle(cad, &near, point)?;
            return Some(near);
        }
        (kind, _) => snap_number(kind)?,
    };
    let mut handles: Vec<Handle> = cad
        .entities()
        .filter(|e| {
            matches!(
                e,
                EntityType::Line(_)
                    | EntityType::Arc(_)
                    | EntityType::Circle(_)
                    | EntityType::LwPolyline(_)
            )
        })
        .map(|e| e.common().handle)
        .collect();
    handles.sort_by_key(|h| std::cmp::Reverse(*h));
    if let Some(first) = anchor.entity.map(Handle::new) {
        handles.retain(|h| *h != first);
        handles.insert(0, first);
    }
    // The curves through the point, in that order.
    let through: Vec<(Handle, i32, Geometry2, bool)> = handles
        .iter()
        .flat_map(|h| {
            curves(cad, *h)
                .into_iter()
                .filter(|(_, g, _)| snap == CENTER || on_curve(g, point))
                .map(move |(m, g, r)| (*h, m, g, r))
        })
        .collect();
    let reference = snapped_on;
    let holds = |r: &AssocDimensionReference| {
        place(cad, r, Some(point)).is_some_and(|f| same(f.point, point))
    };
    for (i, (h, m, g, reversed)) in through.iter().enumerate() {
        let candidates: Vec<AssocDimensionReference> = match snap {
            ENDPOINT => {
                let start = reference(*h, *m, START, along_of(cad, *h, g, *reversed, point), None);
                let end = reference(
                    *h,
                    *m,
                    ENDPOINT,
                    along_of(cad, *h, g, *reversed, point),
                    None,
                );
                // A line's or a segment's ends are its parameter's 0 and 1.
                let at_ends = |mut r: AssocDimensionReference, t: f64| {
                    if !matches!(cad.get_entity(*h), Some(EntityType::Arc(_))) {
                        r.osnap_distance = t;
                    }
                    r
                };
                vec![at_ends(start, 0.0), at_ends(end, 1.0)]
            }
            MIDPOINT => vec![reference(*h, *m, MIDPOINT, 0.5, None)],
            CENTER => vec![reference(*h, *m, CENTER, 0.0, None)],
            INTERSECTION => through[i + 1..]
                .iter()
                .filter(|(o, om, _, _)| (o, om) != (h, m))
                .map(|(o, om, _, _)| {
                    reference(
                        *h,
                        *m,
                        INTERSECTION,
                        along_of(cad, *h, g, *reversed, point),
                        Some((*o, *om)),
                    )
                })
                .collect(),
            _ => Vec::new(),
        };
        if let Some(mut found) = candidates.into_iter().find(|r| holds(r)) {
            // Which of an arc's ends it is, its angle says.
            if let Some(there) = place(cad, &found, Some(point)) {
                found.osnap_type = there.snap;
            }
            return Some(found);
        }
    }
    None
}

impl crate::Document {
    /// Makes dimension `id` associative by `anchors`, one a slot (ADR 0059
    /// D4, delivery 4b; the angular slots, delivery 6b), as AutoCAD writes it: an
    /// `AcDbDimAssoc` in the dimension's extension dictionary, its slots'
    /// mask, each reference's snap, object, segment and place, and the
    /// reactors that tie them. A point no object gives is left free; with
    /// none, nothing is written. Returns whether it is associative.
    pub(crate) fn associate_dimension(
        &mut self,
        id: crate::EntityId,
        anchors: &[Option<DimensionAnchor>],
    ) -> crate::DocumentResult<bool> {
        self.associate_dimension_with(id, anchors, &[])
    }

    /// The reference dimension `id` follows in `slot`, when it follows one
    /// there.
    pub(crate) fn dimension_reference(
        &self,
        id: crate::EntityId,
        slot: usize,
    ) -> Option<AssocDimensionReference> {
        let link = self
            .links()
            .into_iter()
            .find(|l| l.dependent == Handle::new(id))?;
        let association = association_of(self.cad(), link.association)?;
        match association.references.get(slot).map(Vec::as_slice) {
            Some([reference]) => Some(reference.clone()),
            _ => None,
        }
    }

    /// The reference to where the objects `first` and `second` follow
    /// meet at `point`, as AutoCAD writes an intersection: a two-line
    /// angle's vertex, for the dimensions DIMBASELINE and DIMCONTINUE make
    /// from it (delivery 7b). `None` when they do not meet there.
    pub(crate) fn intersection_reference(
        &self,
        first: &AssocDimensionReference,
        second: &AssocDimensionReference,
        point: Point2,
    ) -> Option<AssocDimensionReference> {
        let cad = self.cad();
        let ([a], [b]) = (&first.xrefs[..], &second.xrefs[..]) else {
            return None;
        };
        let (curve, reversed) = curve_of(cad, *a, first.main_gs_marker)?;
        let reference = AssocDimensionReference {
            class_name: "AcDbOsnapPointRef".into(),
            osnap_type: INTERSECTION,
            xrefs: vec![*a],
            main_subent_type: 2,
            main_gs_marker: first.main_gs_marker,
            osnap_distance: along_of(cad, *a, &curve, reversed, point),
            // Unset, as AutoCAD writes it.
            osnap_point: Vector3::new(0.0, 0.0, 2e50),
            intersection_objects: vec![*b],
            intersection_subent_type: 2,
            intersection_gs_marker: second.main_gs_marker,
            ..AssocDimensionReference::default()
        };
        ((a, first.main_gs_marker) != (b, second.main_gs_marker)
            && place(cad, &reference, Some(point)).is_some_and(|f| same(f.point, point)))
        .then_some(reference)
    }

    /// As [`Document::associate_dimension`], a slot `copied` names taking
    /// that reference as it is: a point a dimension shares with another
    /// (DIMBASELINE, DIMCONTINUE; delivery 7a) follows the same object.
    pub(crate) fn associate_dimension_with(
        &mut self,
        id: crate::EntityId,
        anchors: &[Option<DimensionAnchor>],
        copied: &[Option<AssocDimensionReference>],
    ) -> crate::DocumentResult<bool> {
        use acadrust::objects::{AssociativeData, AssociativeObject, ObjectType};
        let h = Handle::new(id);
        let Some(EntityType::Dimension(dim)) = self.cad().get_entity(h) else {
            return Err(crate::DocumentError::EntityNotFound(id));
        };
        let points = measured_points(dim);
        let radial = matches!(dim.as_ref(), Dimension::Radius(_) | Dimension::Diameter(_));
        let angular = matches!(
            dim.as_ref(),
            Dimension::Angular2Ln(_) | Dimension::Angular3Pt(_)
        );
        let mut association = AssocDimensionAssociation {
            dimension: h,
            ..AssocDimensionAssociation::default()
        };
        for (slot, reference) in copied.iter().enumerate().take(4) {
            if let Some(reference) = reference {
                association.associativity |= 1 << slot;
                association.references[slot].push(reference.clone());
            }
        }
        for (slot, anchor) in anchors.iter().enumerate().take(4) {
            if !association.references[slot].is_empty() {
                continue; // copied
            }
            let (Some(anchor), Some(point)) = (anchor, points[slot]) else {
                continue;
            };
            if let Some(mut reference) = reference_at(self.cad(), *anchor, point) {
                if radial || (angular && reference.osnap_type == CENTER) {
                    // A radial dimension's center, an angle's vertex at a
                    // center, as AutoCAD writes them (LibreDWG's
                    // `example_2000.dwg`).
                    reference.osnap_point = Vector3::new(0.0, 0.0, 0.0);
                }
                association.associativity |= 1 << slot;
                association.references[slot].push(reference);
            }
        }
        if association.associativity == 0 {
            return Ok(false);
        }
        let named: Vec<Handle> = {
            let mut named = Vec::new();
            for r in association.references.iter().flatten() {
                for o in r.xrefs.iter().chain(&r.intersection_objects) {
                    if !named.contains(o) {
                        named.push(*o);
                    }
                }
            }
            named
        };
        self.touch_structure();
        let cad = self.cad_mut();
        let handle = cad.allocate_handle();
        let dictionary = cad.ensure_extension_dictionary(h);
        if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&dictionary) {
            d.entries.push(("ACAD_DIMASSOC".into(), handle));
        }
        let mut object = AssociativeObject::new("DIMASSOC", "AcDbDimAssoc");
        object.handle = handle;
        object.owner = dictionary;
        object.reactors = vec![dictionary];
        object.data = AssociativeData::DimensionAssociation(association);
        cad.objects.insert(handle, ObjectType::Associative(object));
        for reference in named.iter().copied().chain(std::iter::once(h)) {
            if let Some(entity) = cad.get_entity_mut(reference)
                && !entity.common().reactors.contains(&handle)
            {
                entity.common_mut().reactors.push(handle);
            }
        }
        self.derive_links();
        Ok(self.is_associative(id))
    }

    /// DIMASSOC, kept in the drawing as AutoCAD keeps it (ADR 0059 D4): 2,
    /// associative, a new drawing's; 1, non-associative; 0, exploded.
    pub fn dimension_associativity(&self) -> i16 {
        self.cad().header.dimension_associativity
    }

    /// Sets DIMASSOC: 0, 1 or 2; anything else is refused, the drawing
    /// unchanged. Dimensions already made keep what they are.
    pub fn set_dimension_associativity(&mut self, value: i16) -> crate::DocumentResult<()> {
        if !(0..=2).contains(&value) {
            return Err(crate::DocumentError::UnsupportedOperation(format!(
                "DIMASSOC is 0, 1 or 2, not {value}"
            )));
        }
        if self.dimension_associativity() == value {
            return Ok(());
        }
        self.touch_structure();
        self.cad_mut().header.dimension_associativity = value;
        self.note_document();
        Ok(())
    }
}

#[cfg(test)]
#[path = "dimension_assoc_tests.rs"]
mod tests;
