//! Exact geometric reference points for read-only XYZ identification.
//! No tessellated rendering vertex is a source of coordinates.

use acadrust::EntityType;
use acadrust::types::{Transform, Vector3};
use arq_geometry::snap::{SnapKind, key_points};
use arq_geometry::{Arc, Circle, Geometry2, Line, Point2, Point3, polyline_centroid};

pub(crate) fn points(e: &EntityType) -> Vec<(SnapKind, Point3)> {
    let mut out = Vec::new();
    let mut add = |kind, p: Vector3| {
        if let Ok(p) = Point3::new(p.x, p.y, p.z) {
            out.push((kind, p));
        }
    };
    match e {
        EntityType::Line(l) => {
            add(SnapKind::Endpoint, l.start);
            add(SnapKind::Endpoint, l.end);
            add(SnapKind::Midpoint, l.start + (l.end - l.start) * 0.5);
        }
        EntityType::Point(p) => add(SnapKind::Node, p.location),
        EntityType::Circle(c) => {
            if let Ok(center) = Point2::new(c.center.x, c.center.y)
                && let Ok(circle) = Circle::new(center, c.radius)
            {
                planar(&mut out, circle.into(), c.center.z, c.normal);
            }
        }
        EntityType::Arc(a) => {
            if let Ok(center) = Point2::new(a.center.x, a.center.y)
                && let Ok(arc) = Arc::new(center, a.radius, a.start_angle, a.end_angle)
            {
                planar(&mut out, arc.into(), a.center.z, a.normal);
            }
        }
        EntityType::LwPolyline(p) => {
            let transform = super::drawing::ocs_to_world(p.normal);
            for vertex in &p.vertices {
                if let Ok(point) = world(
                    &transform,
                    vertex.location.x,
                    vertex.location.y,
                    p.elevation,
                ) {
                    out.push((SnapKind::Endpoint, point));
                }
            }
            let n = p.vertices.len();
            let count = if p.is_closed { n } else { n.saturating_sub(1) };
            for i in 0..count {
                let a = &p.vertices[i];
                let b = &p.vertices[(i + 1) % n];
                let (Ok(start), Ok(end)) = (
                    Point2::new(a.location.x, a.location.y),
                    Point2::new(b.location.x, b.location.y),
                ) else {
                    continue;
                };
                let curve = if a.bulge == 0.0 {
                    Line::new(start, end).ok().map(Geometry2::Line)
                } else {
                    Arc::from_bulge(start, end, a.bulge)
                        .ok()
                        .map(|(arc, _)| Geometry2::Arc(arc))
                };
                if let Some(curve) = curve {
                    planar(&mut out, curve, p.elevation, p.normal);
                }
            }
        }
        _ if super::acis::is_body(e) => {
            if let Some(Ok(body)) = super::solid::body_of(e) {
                out.extend(
                    body.vertices()
                        .iter()
                        .map(|v| (SnapKind::Endpoint, v.point)),
                );
            }
        }
        _ => {}
    }
    out
}

/// The object snaps an object gives as a whole rather than by its curves
/// (milestone 02.16), in world coordinates: where a block reference, a table, a
/// text, an MTEXT or an attribute is inserted (its attributes' too, for a
/// block reference), and the geometric center of a closed polyline or a
/// closed spline lying in the plan. As AutoCAD, the object's own: not
/// those of what a block holds.
pub(crate) fn object_points(e: &EntityType) -> Vec<(SnapKind, Point3)> {
    let mut out = Vec::new();
    let mut ocs = |kind, normal: Vector3, x: f64, y: f64, z: f64| {
        if let Ok(p) = world(&super::drawing::ocs_to_world(normal), x, y, z) {
            out.push((kind, p));
        }
    };
    match e {
        EntityType::Insert(i) => {
            let p = i.insert_point;
            ocs(SnapKind::Insertion, i.normal, p.x, p.y, p.z);
            for a in i.attributes.iter().filter(|a| !a.flags.invisible) {
                let (x, y) = attribute_anchor(
                    a.insertion_point,
                    a.alignment_point,
                    a.horizontal_alignment as i16,
                    a.vertical_alignment as i16,
                );
                ocs(SnapKind::Insertion, a.normal, x, y, a.insertion_point.z);
            }
        }
        EntityType::Table(t) => {
            let p = t.insertion_point;
            ocs(SnapKind::Insertion, t.normal, p.x, p.y, p.z);
        }
        EntityType::Text(t) => {
            let (x, y) = super::translate::text_anchor_ocs(t);
            ocs(SnapKind::Insertion, t.normal, x, y, t.insertion_point.z);
        }
        EntityType::AttributeDefinition(a) => {
            let (x, y) = attribute_anchor(
                a.insertion_point,
                a.alignment_point,
                a.horizontal_alignment as i16,
                a.vertical_alignment as i16,
            );
            ocs(SnapKind::Insertion, a.normal, x, y, a.insertion_point.z);
        }
        // An MTEXT keeps its point in world coordinates.
        EntityType::MText(t) => {
            let p = t.insertion_point;
            if let Ok(p) = Point3::new(p.x, p.y, p.z) {
                out.push((SnapKind::Insertion, p));
            }
        }
        EntityType::LwPolyline(p) if p.is_closed => {
            let vertices: Option<Vec<(Point2, f64)>> = p
                .vertices
                .iter()
                .map(|v| {
                    Point2::new(v.location.x, v.location.y)
                        .ok()
                        .map(|at| (at, v.bulge))
                })
                .collect();
            if let Some(c) = vertices.as_deref().and_then(polyline_centroid) {
                ocs(
                    SnapKind::GeometricCenter,
                    p.normal,
                    c.x(),
                    c.y(),
                    p.elevation,
                );
            }
        }
        EntityType::Spline(sp) if sp.flags.closed => {
            if let Some(c) = super::drawing::plan_spline(sp).and_then(|s| s.centroid()) {
                let z = super::drawing::spline_height(sp);
                if let Ok(p) = Point3::new(c.x(), c.y(), z) {
                    out.push((SnapKind::GeometricCenter, p));
                }
            }
        }
        _ => {}
    }
    out
}

/// Where an attribute hangs from, as a TEXT (ADR 0022 D3): its insertion
/// point when left-justified on the baseline (or aligned, or fitted), else
/// its alignment point; by DXF's codes, in its OCS.
fn attribute_anchor(first: Vector3, second: Vector3, h: i16, v: i16) -> (f64, f64) {
    if matches!(h, 0 | 3 | 5) && v == 0 {
        (first.x, first.y)
    } else {
        (second.x, second.y)
    }
}

fn planar(out: &mut Vec<(SnapKind, Point3)>, curve: Geometry2, z: f64, normal: Vector3) {
    let transform = super::drawing::ocs_to_world(normal);
    for snap in key_points(&curve) {
        if let Ok(point) = world(&transform, snap.point.x(), snap.point.y(), z) {
            out.push((snap.kind, point));
        }
    }
}

fn world(t: &Transform, x: f64, y: f64, z: f64) -> Result<Point3, arq_geometry::GeometryError> {
    let p = t.apply(Vector3::new(x, y, z));
    Point3::new(p.x, p.y, p.z)
}

#[cfg(test)]
#[path = "reference_tests.rs"]
mod tests;
