//! An ACIS body (3DSOLID, SURFACE, REGION, BODY) read into the kernel's
//! own boundary representation (ADR 0024 D2, step 1 of D4): planes,
//! circular and elliptic cylinders, cones, spheres, tori and B-spline
//! (NURBS) surfaces, bounded by straight, elliptic and B-spline edges. A
//! body with anything else (offset and mesh surfaces, procedural curves
//! without their spline) is not translated yet; its ACIS data stays kept
//! as it is, so nothing is lost either way.

use std::collections::HashMap;
use std::fmt;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::sync::{Arc, Mutex};

use acadrust::entities::acis::types::{
    SatBSplineSurface, SatBody, SatCoedge, SatConeSurface, SatDocument, SatEdge, SatEllipseCurve,
    SatFace, SatIntCurve, SatLoop, SatLump, SatPlaneSurface, SatPoint, SatPointer, SatRecord,
    SatShell, SatSphereSurface, SatSplineSurface, SatSplineSurfaceKind, SatStraightCurve,
    SatTorusSurface, SatVertex, Sense,
};
use arq_geometry::{Point3, Tolerance, Transform3, Vector3};
use arq_kernel::{
    Body, BodyBuilder, Coedge, Cone, Curve, Edge, EdgeId, EllipseCurve, EllipticCylinder, Face,
    LineCurve, Loop, Lump, NurbsCurve, NurbsSurface, Plane, Shell, Sphere, Surface, Torus,
    VertexId, Wireframe,
};

use crate::document::Document;
use crate::entity::EntityId;
use crate::translate::handle;

/// Why an ACIS body is not in the kernel's representation yet.
#[derive(Clone, Debug, PartialEq)]
pub enum Untranslated {
    /// Its ACIS data does not parse.
    Unreadable,
    /// It holds a kind of record not translated yet, e.g. `spline-surface`.
    Unsupported(String),
    /// What it holds does not make a body: a misread or a damaged body.
    Invalid(String),
}

impl fmt::Display for Untranslated {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Unreadable => write!(f, "its ACIS data does not parse"),
            Self::Unsupported(kind) => write!(f, "{kind} is not translated yet"),
            Self::Invalid(why) => write!(f, "not a valid body: {why}"),
        }
    }
}

impl Document {
    /// Entity `id` as a body of the kernel, if it is an ACIS body (a
    /// 3DSOLID, SURFACE, REGION or BODY); `None` for anything else.
    pub fn solid(&self, id: EntityId) -> Option<Result<Body, Untranslated>> {
        body_of(self.cad().get_entity(handle(id))?)
    }
}

/// Wireframes of ACIS bodies already seen, keyed by the hash of their
/// ACIS data and the isoline count: the same data always gives the same
/// wireframe, so an edited body never meets a stale one. `None` records a
/// body that does not translate.
#[derive(Default)]
pub(crate) struct WireframeCache {
    entries: Mutex<HashMap<WireframeKey, Option<Arc<Wireframe>>>>,
}

/// The hash of an ACIS body's data, and the isoline count.
type WireframeKey = (u64, usize);

/// Entries kept at most; past it the cache starts over.
const CACHED_WIREFRAMES: usize = 4096;

impl WireframeCache {
    /// The wireframe of ACIS body `e` with `isolines` isolines (chords a
    /// thousandth of its size), computed once per data; `None` if it does
    /// not translate yet.
    pub(crate) fn get(&self, e: &acadrust::EntityType, isolines: usize) -> Option<Arc<Wireframe>> {
        let data = crate::acis::acis_data(e)?;
        let key = (data_hash(data), isolines);
        let mut entries = self.entries.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(found) = entries.get(&key) {
            return found.clone();
        }
        let wire = body_to_draw(e).map(|(body, check)| {
            let size = reach(&body).filter(|s| *s > 0.0).unwrap_or(1.0);
            // A tolerant body by its edges alone: finding where its faces'
            // isolines run takes the kernel up to half a minute for one
            // (Autodesk's condominium, 2026-11-27), its edges a millisecond.
            let isolines = if check == Check::Full { isolines } else { 0 };
            Arc::new(body.wireframe(size * 1e-3, isolines))
        });
        if entries.len() >= CACHED_WIREFRAMES {
            entries.clear();
        }
        entries.insert(key, wire.clone());
        wire
    }
}

/// The hash of an ACIS body's data.
fn data_hash(data: &acadrust::entities::solid3d::AcisData) -> u64 {
    let mut hasher = DefaultHasher::new();
    data.is_binary.hash(&mut hasher);
    data.sat_data.hash(&mut hasher);
    data.sab_data.hash(&mut hasher);
    hasher.finish()
}

/// ACIS bodies' faces as triangles (ADR 0057 D3), keyed by the hash of
/// their data as [`WireframeCache`] keys theirs, with the wireframe's
/// chord, so faces meet the edges it draws. `None` records a body that
/// does not translate, or not fully: a body whose vertices stray from its
/// surfaces is drawn by its edges.
#[derive(Default)]
pub(crate) struct MeshCache {
    entries: Mutex<HashMap<u64, Option<Arc<crate::faces::Faces>>>>,
}

impl MeshCache {
    /// The faces of ACIS body `e`, worked out once per data.
    pub(crate) fn get(&self, e: &acadrust::EntityType) -> Option<Arc<crate::faces::Faces>> {
        let key = data_hash(crate::acis::acis_data(e)?);
        let mut entries = self.entries.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(found) = entries.get(&key) {
            return found.clone();
        }
        let faces = body_to_draw(e)
            .filter(|(_, check)| *check == Check::Full)
            .map(|(body, _)| {
                let size = reach(&body).filter(|s| *s > 0.0).unwrap_or(1.0);
                let mesh = body.mesh(size * 1e-3);
                Arc::new(crate::faces::Faces {
                    points: mesh.points,
                    normals: mesh.normals,
                    triangles: mesh.triangles,
                })
            })
            .filter(|f| !f.is_empty());
        if entries.len() >= CACHED_WIREFRAMES {
            entries.clear();
        }
        entries.insert(key, faces.clone());
        faces
    }
}

/// A body's size as its vertices span it: twice the furthest from their
/// mean. Unlike a box along the axes it does not change when the body
/// turns, so a solid moved or turned is drawn with the same lines moved
/// or turned.
fn reach(body: &Body) -> Option<f64> {
    let points: Vec<Point3> = body.vertices().iter().map(|v| v.point).collect();
    let n = points.len() as f64;
    let first = *points.first()?;
    let mean = points
        .iter()
        .fold(Vector3::ZERO, |sum, p| sum + (*p - first))
        / n;
    let center = first + mean;
    Some(
        2.0 * points
            .iter()
            .map(|p| p.distance_to(center))
            .fold(0.0, f64::max),
    )
}

/// An engine entity as a body of the kernel, if it is an ACIS body.
pub(crate) fn body_of(e: &acadrust::EntityType) -> Option<Result<Body, Untranslated>> {
    let doc = sat_of(e)?;
    Some(
        doc.ok_or(Untranslated::Unreadable)
            .and_then(|d| translate(&d)),
    )
}

/// An engine entity's ACIS document, if it is an ACIS body; `Some(None)`
/// when its data does not parse.
fn sat_of(e: &acadrust::EntityType) -> Option<Option<SatDocument>> {
    let data = crate::acis::acis_data(e)?;
    Some(if data.is_binary {
        acadrust::SabReader::read(&data.sab_data).ok()
    } else {
        SatDocument::parse(&data.sat_data).ok()
    })
}

/// The body an ACIS entity is drawn by, and how it was checked: the body
/// itself, as `body_of` gives it; or, when ACIS keeps its vertices off
/// their curves or surfaces by more than our tolerance (a "tolerant" body,
/// as ACIS writes some), the same parts without that check, so it is
/// outlined by its own edges rather than drawn as a box (maintainer,
/// 2026-11-27). Its topology is checked as ever. Only drawing takes it: a
/// body measured or combined is the one `body_of` checks.
pub(crate) fn body_to_draw(e: &acadrust::EntityType) -> Option<(Body, Check)> {
    let doc = sat_of(e)??;
    match translate(&doc) {
        Ok(body) => Some((body, Check::Full)),
        Err(Untranslated::Invalid(_)) => translate_with(&doc, Check::Topology)
            .ok()
            .map(|body| (body, Check::Topology)),
        Err(_) => None,
    }
}

/// How a translated body is checked.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Check {
    /// Its topology, and each vertex on its curves and surfaces within
    /// ACIS's own tolerance.
    Full,
    /// Its topology alone: a vertex may lie off its curves and surfaces.
    Topology,
}

/// Every body of an ACIS document, as one body of the kernel.
pub(crate) fn translate(doc: &SatDocument) -> Result<Body, Untranslated> {
    translate_with(doc, Check::Full)
}

fn translate_with(doc: &SatDocument, check: Check) -> Result<Body, Untranslated> {
    let mut reader = Reader {
        doc,
        builder: BodyBuilder::new(),
        vertices: HashMap::new(),
        edges: HashMap::new(),
        points: Vec::new(),
    };
    let mut placements = Vec::new();
    for body in doc.bodies() {
        if !body.wire_body().is_null() {
            return Err(Untranslated::Unsupported("wire".into()));
        }
        placements.push(placement(doc, &body)?);
        let mut lump = body.lump();
        while let Some(record) = reader.resolve(lump) {
            let l = SatLump::from_record(record).ok_or_else(|| invalid("a lump"))?;
            let mut shells = Vec::new();
            let mut shell = l.shell();
            while let Some(record) = reader.resolve(shell) {
                let s = SatShell::from_record(record).ok_or_else(|| invalid("a shell"))?;
                shells.push(reader.shell(&s, record)?);
                shell = s.next_shell();
            }
            reader.builder.lump(Lump { shells });
            lump = l.next_lump();
        }
    }
    // One placement for the whole document: AutoCAD writes one body.
    let placement = match placements.as_slice() {
        [] => None,
        [first, rest @ ..] if rest.iter().all(|p| p == first) => *first,
        _ => return Err(Untranslated::Unsupported("bodies placed apart".into())),
    };
    let tolerance = match check {
        Check::Full => tolerance(&reader.points),
        // No distance is too far: only the topology is checked.
        Check::Topology => {
            Tolerance::new(f64::MAX, Tolerance::DEFAULT.angular()).expect("finite and positive")
        }
    };
    let body = reader
        .builder
        .build(tolerance)
        .map_err(|e| Untranslated::Invalid(e.to_string()))?;
    match placement {
        None => Ok(body),
        Some((t, scale)) => body
            .transformed(t, scale)
            .map_err(|e| Untranslated::Invalid(e.to_string())),
    }
}

/// How close a vertex must be to its curves and surfaces: ACIS's 1e-6
/// model units, relative for large bodies and far from the origin.
fn tolerance(points: &[Point3]) -> Tolerance {
    let reach = points
        .iter()
        .flat_map(|p| [p.x().abs(), p.y().abs(), p.z().abs()])
        .fold(1.0_f64, f64::max);
    Tolerance::new(1e-6 * reach, Tolerance::DEFAULT.angular()).expect("finite and positive")
}

/// A body's placement: its transform, rows applied to row vectors as ACIS
/// does, and the uniform scale it gives sizes (radii); `None` without one.
/// The scale is the record's times the matrix's own, so a size folded
/// into the matrix still scales the radii.
fn placement(doc: &SatDocument, body: &SatBody) -> Result<Option<(Transform3, f64)>, Untranslated> {
    let Some(record) = doc.resolve(body.transform()) else {
        return Ok(None);
    };
    if record.entity_type != "transform" {
        return Err(invalid("a transform"));
    }
    let (rows, (x, y, z), scale) = crate::acis::transform_numbers(record)
        .map(|(m, t, s)| (m, (t[0], t[1], t[2]), s))
        .ok_or_else(|| invalid("a transform"))?;
    // p' = p · R · s + t, so the matrix acting on column vectors is Rᵀ · s.
    let linear = [0, 1, 2].map(|i| [0, 1, 2].map(|j| rows[j][i] * scale));
    let offset = Vector3::new(x, y, z).map_err(|_| invalid("a transform"))?;
    let transform =
        Transform3::new(linear, Point3::ORIGIN, offset).map_err(|_| invalid("a transform"))?;
    let size = scale * crate::acis::determinant(rows).abs().cbrt();
    if !(size.is_finite() && size > 0.0) {
        return Err(invalid("a transform"));
    }
    Ok(Some((transform, size)))
}

/// The walk through one ACIS document, record by record.
struct Reader<'a> {
    doc: &'a SatDocument,
    builder: BodyBuilder,
    vertices: HashMap<i32, VertexId>,
    edges: HashMap<i32, EdgeId>,
    points: Vec<Point3>,
}

impl<'a> Reader<'a> {
    fn resolve(&self, ptr: SatPointer) -> Option<&'a SatRecord> {
        self.doc.resolve(ptr)
    }

    fn shell(
        &mut self,
        shell: &SatShell,
        record: &SatRecord,
    ) -> Result<arq_kernel::ShellId, Untranslated> {
        if !shell.subshell().is_null() {
            return Err(Untranslated::Unsupported("subshell".into()));
        }
        // ACIS 1.x shells have no wire pointer: the lump follows the face.
        let has_wire = record.tokens.len() > 5;
        if has_wire && !shell.wire().is_null() {
            return Err(Untranslated::Unsupported("wire".into()));
        }
        let mut faces = Vec::new();
        let mut face = shell.face();
        while let Some(record) = self.resolve(face) {
            let f = SatFace::from_record(record).ok_or_else(|| invalid("a face"))?;
            faces.push(self.face(&f)?);
            face = f.next_face();
        }
        Ok(self.builder.shell(Shell { faces }))
    }

    fn face(&mut self, face: &SatFace) -> Result<arq_kernel::FaceId, Untranslated> {
        let record = self
            .resolve(face.surface())
            .ok_or_else(|| invalid("a face's surface"))?;
        let (surface, inward) = surface(self.doc, record)?;
        let mut loops = Vec::new();
        let mut lp = face.first_loop();
        while let Some(record) = self.resolve(lp) {
            let l = SatLoop::from_record(record).ok_or_else(|| invalid("a loop"))?;
            loops.push(self.add_loop(&l)?);
            lp = l.next_loop();
        }
        let reversed = matches!(face.sense(), Sense::Reversed) != inward;
        Ok(self.builder.face(Face {
            surface,
            loops,
            reversed,
        }))
    }

    fn add_loop(&mut self, lp: &SatLoop) -> Result<arq_kernel::LoopId, Untranslated> {
        let first = lp.first_coedge();
        let mut coedges = Vec::new();
        let mut at = first;
        while let Some(record) = self.resolve(at) {
            let c = SatCoedge::from_record(record).ok_or_else(|| invalid("a coedge"))?;
            let edge = self.edge(c.edge())?;
            coedges.push(self.builder.coedge(Coedge {
                edge,
                reversed: matches!(c.sense(), Sense::Reversed),
            }));
            at = c.next();
            if at == first {
                break;
            }
            if coedges.len() > self.doc.records.len() {
                return Err(invalid("a loop that never closes"));
            }
        }
        Ok(self.builder.add_loop(Loop { coedges }))
    }

    fn edge(&mut self, ptr: SatPointer) -> Result<EdgeId, Untranslated> {
        if let Some(&id) = self.edges.get(&ptr.0) {
            return Ok(id);
        }
        let record = self
            .resolve(ptr)
            .ok_or_else(|| invalid("a coedge's edge"))?;
        let e = SatEdge::from_record(record).ok_or_else(|| invalid("an edge"))?;
        let start = self.vertex(e.start_vertex())?;
        let end = self.vertex(e.end_vertex())?;
        let curve = match self.resolve(e.curve()) {
            Some(record) => Some(curve(self.doc, record)?),
            None => None,
        };
        let id = self.builder.edge(Edge {
            curve,
            start,
            end,
            reversed: matches!(e.sense(), Sense::Reversed),
        });
        self.edges.insert(ptr.0, id);
        Ok(id)
    }

    fn vertex(&mut self, ptr: SatPointer) -> Result<VertexId, Untranslated> {
        if let Some(&id) = self.vertices.get(&ptr.0) {
            return Ok(id);
        }
        let record = self
            .resolve(ptr)
            .ok_or_else(|| invalid("an edge's vertex"))?;
        let v = SatVertex::from_record(record).ok_or_else(|| invalid("a vertex"))?;
        let point = self
            .resolve(v.point())
            .and_then(SatPoint::from_record)
            .ok_or_else(|| invalid("a vertex's point"))?;
        let point = point3(point.position())?;
        self.points.push(point);
        let id = self.builder.vertex(point);
        self.vertices.insert(ptr.0, id);
        Ok(id)
    }
}

/// A face's surface, and whether ACIS's own normal points inward (a
/// sphere or torus of negative radius).
fn surface(doc: &SatDocument, record: &SatRecord) -> Result<(Surface, bool), Untranslated> {
    let bad = |_| invalid(&record.entity_type);
    if let Some(s) = SatPlaneSurface::from_record(record) {
        let plane = Plane::new(point3(s.root_point())?, vector3(s.normal())?).map_err(bad)?;
        return Ok((Surface::Plane(plane), false));
    }
    if let Some(s) = SatConeSurface::from_record(record) {
        let center = point3(s.center())?;
        let axis = vector3(s.axis())?;
        let major = vector3(s.major_axis())?;
        // A negative cosine turns the normal toward the axis.
        let inward = s.cos_half_angle() < 0.0;
        let sign = if inward { -1.0 } else { 1.0 };
        let (sin, cos) = (s.sin_half_angle() * sign, s.cos_half_angle() * sign);
        if (s.ratio() - 1.0).abs() > 1e-9 {
            if sin != 0.0 {
                return Err(Untranslated::Unsupported("elliptic cone-surface".into()));
            }
            let section = EllipseCurve::new(center, axis, major, s.ratio()).map_err(bad)?;
            return Ok((
                Surface::EllipticCylinder(EllipticCylinder::new(section)),
                inward,
            ));
        }
        let mut cone = Cone::new(center, axis, major.length(), sin, cos).map_err(bad)?;
        // Its angle around starts along the major axis, when it has one.
        if let Ok(turned) = cone.with_reference(major) {
            cone = turned;
        }
        return Ok((Surface::Cone(cone), inward));
    }
    if let Some(s) = SatSphereSurface::from_record(record) {
        let radius = s.radius();
        let mut sphere = Sphere::with_pole(point3(s.center())?, radius.abs(), vector3(s.pole())?)
            .map_err(bad)?;
        if let Ok(turned) =
            vector3(s.u_direction()).and_then(|u| sphere.with_reference(u).map_err(bad))
        {
            sphere = turned;
        }
        return Ok((Surface::Sphere(sphere), radius < 0.0));
    }
    if let Some(s) = SatTorusSurface::from_record(record) {
        let minor = s.minor_radius();
        let torus = Torus::new(
            point3(s.center())?,
            vector3(s.normal())?,
            s.major_radius(),
            minor.abs(),
        )
        .map_err(bad)?;
        let torus = vector3(s.u_direction())
            .and_then(|u| torus.with_reference(u).map_err(bad))
            .unwrap_or(torus);
        return Ok((Surface::Torus(torus), minor < 0.0));
    }
    if let Some(s) = SatSplineSurface::from_record(record)
        && matches!(s.kind(), SatSplineSurfaceKind::Spline)
        && s.offset_in(doc).is_none()
        && let Some(b) = s.bspline(doc)
    {
        return Ok((Surface::Nurbs(nurbs_surface(&b).map_err(bad)?), false));
    }
    Err(Untranslated::Unsupported(record.entity_type.clone()))
}

/// A B-spline surface from AcadRust's decoded net: homogeneous control
/// points `[x·w, y·w, z·w, w]`, `v` varying fastest.
fn nurbs_surface(b: &SatBSplineSurface) -> arq_geometry::GeometryResult<NurbsSurface> {
    let (points, weights) = split_homogeneous(&b.control_points)?;
    NurbsSurface::new(
        b.degree_u,
        b.degree_v,
        b.u_knots.clone(),
        b.v_knots.clone(),
        b.control_count_u,
        b.control_count_v,
        points,
        weights,
    )
}

/// Points and weights from homogeneous `[x·w, y·w, z·w, w]`.
fn split_homogeneous(
    control: &[[f64; 4]],
) -> arq_geometry::GeometryResult<(Vec<Point3>, Vec<f64>)> {
    let mut points = Vec::with_capacity(control.len());
    let mut weights = Vec::with_capacity(control.len());
    for &[x, y, z, w] in control {
        if !(w.is_finite() && w > 0.0) {
            return Err(arq_geometry::GeometryError::OutOfRange { what: "weight" });
        }
        points.push(Point3::new(x / w, y / w, z / w)?);
        weights.push(w);
    }
    Ok((points, weights))
}

/// An edge's curve.
fn curve(doc: &SatDocument, record: &SatRecord) -> Result<Curve, Untranslated> {
    let bad = |_| invalid(&record.entity_type);
    if let Some(c) = SatStraightCurve::from_record(record) {
        return Ok(Curve::Line(
            LineCurve::new(point3(c.root_point())?, vector3(c.direction())?).map_err(bad)?,
        ));
    }
    if let Some(c) = SatEllipseCurve::from_record(record) {
        return Ok(Curve::Ellipse(
            EllipseCurve::new(
                point3(c.center())?,
                vector3(c.normal())?,
                vector3(c.major_axis())?,
                c.ratio(),
            )
            .map_err(bad)?,
        ));
    }
    if let Some(c) = SatIntCurve::from_record(record)
        && let Some((degree, knots, control)) = c.bspline_in(doc)
    {
        let curve = split_homogeneous(&control)
            .and_then(|(points, weights)| NurbsCurve::new(degree, knots, points, weights))
            .map_err(bad)?;
        return Ok(Curve::Nurbs(curve));
    }
    Err(Untranslated::Unsupported(record.entity_type.clone()))
}

fn point3((x, y, z): (f64, f64, f64)) -> Result<Point3, Untranslated> {
    Point3::new(x, y, z).map_err(|_| invalid("a point"))
}

fn vector3((x, y, z): (f64, f64, f64)) -> Result<Vector3, Untranslated> {
    Vector3::new(x, y, z).map_err(|_| invalid("a vector"))
}

fn invalid(what: &str) -> Untranslated {
    Untranslated::Invalid(format!("{what} does not read"))
}

#[cfg(test)]
#[path = "solid_tests.rs"]
mod tests;
