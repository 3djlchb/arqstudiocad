//! What an entity shows as faces in the shaded visual styles (ADR 0057 D2),
//! as AutoCAD shades it:
//!
//! - solids, regions, bodies and surfaces: their faces, triangulated by
//!   the kernel ([`arq_kernel::Body::mesh`]), kept in the document's cache
//!   (`solid.rs`);
//! - a 3DFACE, a polyface or polygon mesh and a MESH (at its cage, until
//!   free geometry smooths it): their own faces;
//! - a 2D SOLID or TRACE: its quadrilateral, and with a thickness the prism
//!   it rises to, capped;
//! - a line, arc or open polyline with a thickness: the walls it rises to;
//!   a circle's and a closed polyline's capped top and bottom; a wide
//!   polyline's band.
//!
//! Everything else has no faces and is drawn by its lines.

use std::f64::consts::TAU;
use std::sync::Arc;

use acadrust::EntityType;
use acadrust::types::{Transform, Vector3 as CodecVector};
use arq_geometry::{Point3, Vector3};

use crate::SpaceItem;
use crate::drawing::{ocs_arc, ocs_to_world, plane_z, point3, polyline_band};
use crate::entity::Color;

/// Triangles to shade, each vertex with a unit normal.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Faces {
    /// The vertices, in world coordinates.
    pub points: Vec<Point3>,
    /// Each vertex's unit normal: a flat face's at its corners, a curved
    /// surface's own where it is smooth. Which side it points to does not
    /// matter: faces are lit from the side seen.
    pub normals: Vec<Vector3>,
    /// Indices into `points`.
    pub triangles: Vec<[u32; 3]>,
}

/// An entity's faces with their resolved color.
#[derive(Clone, Debug, PartialEq)]
pub struct FaceItem {
    /// The faces, shared with the cache for a body.
    pub faces: Arc<Faces>,
    /// The color they are shaded in.
    pub color: Color,
}

/// What an entity shows in the shaded styles.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Shaded {
    /// Its lines placed in space, every one, as in the wireframe: they pick
    /// it.
    pub lines: Vec<SpaceItem>,
    /// For each of `lines`, whether it is the edge of something with faces
    /// (a solid's, a thickness's): hidden in Shaded, where the faces stand
    /// for it.
    pub faced: Vec<bool>,
    /// Its faces, placed, in their colors.
    pub faces: Vec<FaceItem>,
}

impl Faces {
    /// Whether there is nothing to shade.
    pub fn is_empty(&self) -> bool {
        self.triangles.is_empty()
    }

    /// A flat triangle, its corners with its own normal; nothing when it
    /// has no area.
    fn triangle(&mut self, a: Point3, b: Point3, c: Point3) {
        let Ok(n) = (b - a).cross(c - a).normalized() else {
            return;
        };
        let base = self.points.len() as u32;
        self.points.extend([a, b, c]);
        self.normals.extend([n, n, n]);
        self.triangles.push([base, base + 1, base + 2]);
    }

    /// A flat quadrilateral `a, b, c, d` in order, as two triangles.
    fn quad(&mut self, a: Point3, b: Point3, c: Point3, d: Point3) {
        self.triangle(a, b, c);
        self.triangle(a, c, d);
    }

    /// A polygon fanned from its first corner: a convex face.
    fn fan(&mut self, corners: &[Point3]) {
        for w in corners.windows(2).skip(1) {
            self.triangle(corners[0], w[0], w[1]);
        }
    }

    /// A plane polygon, `outline` in its own plane's coordinates and
    /// `corners` where they lie, cut into triangles: any simple outline,
    /// convex or not.
    fn cap(&mut self, outline: &[(f64, f64)], corners: &[Point3]) {
        for [a, b, c] in arq_kernel::triangulate_polygon(outline) {
            let at = |i: u32| corners[i as usize];
            self.triangle(at(a), at(b), at(c));
        }
    }

    /// The walls between the polyline `base` and the same moved by `up`,
    /// and its last point back to its first when `closed`.
    fn walls(&mut self, base: &[Point3], up: Vector3, closed: bool) {
        let n = base.len();
        let segments = if closed { n } else { n.saturating_sub(1) };
        for i in 0..segments {
            let (a, b) = (base[i], base[(i + 1) % n]);
            self.quad(a, b, b + up, a + up);
        }
    }

    /// The same placed by `t`: points moved, normals turned.
    pub(crate) fn placed(&self, t: &Transform) -> Faces {
        let point =
            |p: &Point3| point3(t.apply(CodecVector::new(p.x(), p.y(), p.z()))).unwrap_or(*p);
        let normal = |n: &Vector3| {
            let d = t.apply_rotation(CodecVector::new(n.x(), n.y(), n.z()));
            Vector3::new(d.x, d.y, d.z)
                .and_then(Vector3::normalized)
                .unwrap_or(*n)
        };
        Faces {
            points: self.points.iter().map(point).collect(),
            normals: self.normals.iter().map(normal).collect(),
            triangles: self.triangles.clone(),
        }
    }
}

/// The vector `thickness` long along `normal`; `None` without a thickness.
fn rise(normal: CodecVector, thickness: f64) -> Option<Vector3> {
    let length = normal.length();
    if thickness == 0.0 || !thickness.is_finite() || !(length.is_finite() && length > 0.0) {
        return None;
    }
    let f = thickness / length;
    Vector3::new(normal.x * f, normal.y * f, normal.z * f).ok()
}

/// Segments of a full turn when a circle or arc is flattened for its
/// walls.
const TURN_SEGMENTS: f64 = 64.0;

/// The faces `e` shows in the shaded styles, other than an ACIS body's;
/// `None` for an entity drawn by its lines.
pub(crate) fn faces_of(e: &EntityType) -> Option<Faces> {
    let mut f = Faces::default();
    match e {
        EntityType::Face3D(face) => {
            let c: Vec<Point3> = [
                face.first_corner,
                face.second_corner,
                face.third_corner,
                face.fourth_corner,
            ]
            .into_iter()
            .filter_map(point3)
            .collect();
            if c.len() == 4 {
                if c[2] == c[3] {
                    f.triangle(c[0], c[1], c[2]);
                } else {
                    f.quad(c[0], c[1], c[2], c[3]);
                }
            }
        }
        EntityType::Solid(s) => {
            let ocs = ocs_to_world(s.normal);
            // A SOLID's third and fourth corners are crossed: its outline
            // runs 1, 2, 4, 3.
            let c: Vec<Point3> = [
                s.first_corner,
                s.second_corner,
                s.fourth_corner,
                s.third_corner,
            ]
            .into_iter()
            .filter_map(|v| point3(ocs.apply(v)))
            .collect();
            if c.len() == 4 {
                let mut outline = c.clone();
                outline.dedup();
                if outline.len() > 1 && outline[0] == outline[outline.len() - 1] {
                    outline.pop();
                }
                f.fan(&outline);
                if let Some(up) = rise(s.normal, s.thickness) {
                    let top: Vec<Point3> = outline.iter().map(|&p| p + up).collect();
                    f.fan(&top);
                    f.walls(&outline, up, true);
                }
            }
        }
        EntityType::PolyfaceMesh(m) => {
            let at = |i: i16| m.vertex(i.abs()).and_then(|v| point3(v.location));
            for face in &m.faces {
                let corners: Vec<Point3> = [face.index1, face.index2, face.index3, face.index4]
                    .into_iter()
                    .filter(|&i| i != 0)
                    .filter_map(at)
                    .collect();
                f.fan(&corners);
            }
        }
        EntityType::PolygonMesh(m) => {
            let (rows, columns) = (
                m.m_vertex_count.max(0) as usize,
                m.n_vertex_count.max(0) as usize,
            );
            if rows * columns <= m.vertices.len() && rows > 1 && columns > 1 {
                let at = |i: usize, j: usize| {
                    point3(m.vertices[(i % rows) * columns + j % columns].location)
                };
                let (last_i, last_j) = (
                    if m.is_closed_m() { rows } else { rows - 1 },
                    if m.is_closed_n() {
                        columns
                    } else {
                        columns - 1
                    },
                );
                for i in 0..last_i {
                    for j in 0..last_j {
                        if let (Some(a), Some(b), Some(c), Some(d)) =
                            (at(i, j), at(i + 1, j), at(i + 1, j + 1), at(i, j + 1))
                        {
                            f.quad(a, b, c, d);
                        }
                    }
                }
            }
        }
        EntityType::Mesh(m) => {
            for face in &m.faces {
                let corners: Vec<Point3> = face
                    .vertices
                    .iter()
                    .filter_map(|&i| m.vertices.get(i).copied().and_then(point3))
                    .collect();
                f.fan(&corners);
            }
        }
        EntityType::Line(l) => {
            let up = rise(l.normal, l.thickness)?;
            let base: Vec<Point3> = [l.start, l.end].into_iter().filter_map(point3).collect();
            f.walls(&base, up, false);
        }
        EntityType::Arc(a) => {
            let up = rise(a.normal, a.thickness)?;
            let mut end = a.end_angle;
            while end <= a.start_angle {
                end += TAU;
            }
            let base = ocs_arc(a.normal, a.center, a.radius, a.start_angle, end);
            f.walls(&base, up, false);
        }
        EntityType::Circle(c) => {
            let up = rise(c.normal, c.thickness)?;
            let mut base = ocs_arc(c.normal, c.center, c.radius, 0.0, TAU);
            if base.len() > 1 && base[0] == base[base.len() - 1] {
                base.pop();
            }
            f.walls(&base, up, true);
            f.fan(&base);
            let top: Vec<Point3> = base.iter().map(|&p| p + up).collect();
            f.fan(&top);
        }
        EntityType::LwPolyline(p) => {
            // Its width's band, where it lies in plan.
            let z = plane_z(e);
            for [a, b, c] in polyline_band(p) {
                let at = |q: arq_geometry::Point2| Point3::new(q.x(), q.y(), z).ok();
                if let (Some(a), Some(b), Some(c)) = (at(a), at(b), at(c)) {
                    f.triangle(a, b, c);
                }
            }
            if let Some(up) = rise(p.normal, p.thickness) {
                let (outline, base) = polyline_points(p);
                f.walls(&base, up, p.is_closed);
                if p.is_closed && base.len() == outline.len() {
                    let top: Vec<Point3> = base.iter().map(|&q| q + up).collect();
                    f.cap(&outline, &base);
                    f.cap(&outline, &top);
                }
            }
            if f.is_empty() {
                return None;
            }
        }
        _ => return None,
    }
    Some(f)
}

/// A lightweight polyline's points in its plane and in world coordinates,
/// its arcs flattened.
fn polyline_points(p: &acadrust::entities::LwPolyline) -> (Vec<(f64, f64)>, Vec<Point3>) {
    let ocs = ocs_to_world(p.normal);
    let mut plane = Vec::new();
    let mut out = Vec::new();
    let mut at = |x: f64, y: f64| {
        if let Some(q) = point3(ocs.apply(CodecVector::new(x, y, p.elevation))) {
            plane.push((x, y));
            out.push(q);
        }
    };
    let n = p.vertices.len();
    for i in 0..n {
        let v = &p.vertices[i];
        at(v.location.x, v.location.y);
        let last = i + 1 == n;
        if last && !p.is_closed {
            break;
        }
        let w = &p.vertices[(i + 1) % n];
        if v.bulge == 0.0 || !v.bulge.is_finite() {
            continue;
        }
        // An arc's points between the two, by its bulge.
        let (x0, y0, x1, y1) = (v.location.x, v.location.y, w.location.x, w.location.y);
        let sweep = 4.0 * v.bulge.atan();
        let chord = ((x1 - x0).powi(2) + (y1 - y0).powi(2)).sqrt();
        if chord == 0.0 {
            continue;
        }
        let radius = chord / (2.0 * (sweep / 2.0).sin().abs());
        let (mx, my) = ((x0 + x1) / 2.0, (y0 + y1) / 2.0);
        let d = radius * (sweep / 2.0).cos() * sweep.signum();
        let (cx, cy) = (mx - d * (y1 - y0) / chord, my + d * (x1 - x0) / chord);
        let start = (y0 - cy).atan2(x0 - cx);
        let steps = ((sweep.abs() / TAU * TURN_SEGMENTS).ceil() as usize).max(2);
        for k in 1..steps {
            let a = start + sweep * k as f64 / steps as f64;
            at(cx + radius * a.cos(), cy + radius * a.sin());
        }
    }
    (plane, out)
}

#[cfg(test)]
#[path = "faces_tests.rs"]
mod tests;
