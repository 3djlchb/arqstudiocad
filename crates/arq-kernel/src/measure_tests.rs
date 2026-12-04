//! Tests of measuring a body (a submodule of `measure`): solids built by
//! hand whose volume, area, centroid and bounds are known in closed form,
//! moved about to show the results follow.

use std::collections::HashMap;
use std::f64::consts::PI;

use arq_geometry::{Point3, Tolerance, Transform3, Vector3};

use crate::brep::{
    Body, BodyBuilder, Coedge, Edge, EdgeId, Face, Loop, LoopId, Lump, Shell, VertexId,
};
use crate::curve::{Curve, EllipseCurve, LineCurve};
use crate::nurbs::NurbsSurface;
use crate::surface::{Cone, Plane, Sphere, Surface, Torus};

use super::{MassProperties, MeasureError};

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

fn v(x: f64, y: f64, z: f64) -> Vector3 {
    Vector3::new(x, y, z).unwrap()
}

fn tol() -> Tolerance {
    Tolerance::new(1e-7, 1e-9).unwrap()
}

/// `a` and `b` agree to `rel` of `scale`.
#[track_caller]
fn close(a: f64, b: f64, scale: f64, rel: f64) {
    assert!((a - b).abs() <= rel * scale, "{a} != {b} (scale {scale})");
}

#[track_caller]
fn same_point(a: Point3, b: Point3, scale: f64) {
    for (x, y) in [(a.x(), b.x()), (a.y(), b.y()), (a.z(), b.z())] {
        close(x, y, scale, 1e-9);
    }
}

#[track_caller]
fn measured(body: &Body) -> MassProperties {
    body.mass_properties().expect("measurable")
}

/// A circle around `normal` through `center`, counterclockwise about it,
/// starting where the chart's frame starts.
fn circle(center: Point3, normal: Vector3, radius: f64) -> Curve {
    let (e1, _) = crate::chart::frame(normal.normalized().unwrap());
    Curve::Ellipse(EllipseCurve::new(center, normal, e1 * radius, 1.0).unwrap())
}

fn plane(origin: Point3, normal: Vector3) -> Surface {
    Surface::Plane(Plane::new(origin, normal).unwrap())
}

fn line(from: Point3, to: Point3) -> Curve {
    Curve::Line(LineCurve::new(from, to - from).unwrap())
}

/// A loop of edges, each used forward or reversed.
fn loop_of(b: &mut BodyBuilder, uses: &[(EdgeId, bool)]) -> LoopId {
    let coedges = uses
        .iter()
        .map(|&(edge, reversed)| b.coedge(Coedge { edge, reversed }))
        .collect();
    b.add_loop(Loop { coedges })
}

fn face(b: &mut BodyBuilder, surface: Surface, loops: Vec<LoopId>) -> crate::brep::FaceId {
    b.face(Face {
        surface,
        loops,
        reversed: false,
    })
}

fn closed_edge(b: &mut BodyBuilder, curve: Curve, at: VertexId) -> EdgeId {
    b.edge(Edge {
        curve: Some(curve),
        start: at,
        end: at,
        reversed: false,
    })
}

fn finish(mut b: BodyBuilder, shells: Vec<Vec<crate::brep::FaceId>>) -> Body {
    let shells = shells
        .into_iter()
        .map(|faces| b.shell(Shell { faces }))
        .collect();
    b.lump(Lump { shells });
    b.build(tol()).unwrap()
}

/// The flat faces of a body, added to `b`: `faces` lists vertex indices
/// counterclockwise seen from outside.
fn flat_faces(
    b: &mut BodyBuilder,
    points: &[Point3],
    faces: &[&[usize]],
) -> Vec<crate::brep::FaceId> {
    let ids: Vec<VertexId> = points.iter().map(|&q| b.vertex(q)).collect();
    let mut edges = HashMap::new();
    let mut out = Vec::new();
    for corners in faces {
        let mut uses = Vec::new();
        for k in 0..corners.len() {
            let (i, j) = (corners[k], corners[(k + 1) % corners.len()]);
            let key = (i.min(j), i.max(j));
            let edge = *edges.entry(key).or_insert_with(|| {
                b.edge(Edge {
                    curve: Some(line(points[key.0], points[key.1])),
                    start: ids[key.0],
                    end: ids[key.1],
                    reversed: false,
                })
            });
            uses.push((edge, i > j));
        }
        let lp = loop_of(b, &uses);
        let (a, c, d) = (points[corners[0]], points[corners[1]], points[corners[2]]);
        out.push(face(b, plane(a, (c - a).cross(d - a)), vec![lp]));
    }
    out
}

/// A box's corners from `lo`, of size `a × b × c`, and its faces.
fn box_parts(lo: Point3, a: f64, b: f64, c: f64) -> ([Point3; 8], [&'static [usize]; 6]) {
    let (x, y, z) = (lo.x(), lo.y(), lo.z());
    (
        [
            p(x, y, z),
            p(x + a, y, z),
            p(x + a, y + b, z),
            p(x, y + b, z),
            p(x, y, z + c),
            p(x + a, y, z + c),
            p(x + a, y + b, z + c),
            p(x, y + b, z + c),
        ],
        [
            &[0, 3, 2, 1],
            &[4, 5, 6, 7],
            &[0, 1, 5, 4],
            &[1, 2, 6, 5],
            &[2, 3, 7, 6],
            &[3, 0, 4, 7],
        ],
    )
}

fn cuboid(lo: Point3, a: f64, b: f64, c: f64) -> Body {
    let mut builder = BodyBuilder::new();
    let (points, faces) = box_parts(lo, a, b, c);
    let faces = flat_faces(&mut builder, &points, &faces);
    finish(builder, vec![faces])
}

#[test]
fn a_box() {
    let m = measured(&cuboid(p(1.0, -2.0, 3.0), 2.0, 3.0, 4.0));
    close(m.volume, 24.0, 24.0, 1e-12);
    close(m.area, 52.0, 52.0, 1e-12);
    same_point(m.centroid, p(2.0, -0.5, 5.0), 5.0);
    same_point(m.bounds.min(), p(1.0, -2.0, 3.0), 5.0);
    same_point(m.bounds.max(), p(3.0, 1.0, 7.0), 5.0);
}

/// A cylinder of `radius` and `height` standing on the origin along z.
fn cylinder(radius: f64, height: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let mut b = BodyBuilder::new();
    let lo = b.vertex(p(0.0, 0.0, 0.0) + start * radius);
    let hi = b.vertex(p(0.0, 0.0, height) + start * radius);
    let bottom = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, radius), lo);
    let top = closed_edge(&mut b, circle(p(0.0, 0.0, height), z, radius), hi);
    // Seen from outside: the bottom disk clockwise about z, the top one
    // counterclockwise; the side has the bottom forward, the top back.
    let under = loop_of(&mut b, &[(bottom, true)]);
    let over = loop_of(&mut b, &[(top, false)]);
    let low = loop_of(&mut b, &[(bottom, false)]);
    let high = loop_of(&mut b, &[(top, true)]);
    let side = Surface::Cone(Cone::new(p(0.0, 0.0, 0.0), z, radius, 0.0, 1.0).unwrap());
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), vec![under]),
        face(&mut b, plane(p(0.0, 0.0, height), z), vec![over]),
        face(&mut b, side, vec![low, high]),
    ];
    finish(b, vec![faces])
}

#[test]
fn a_cylinder() {
    let (r, h) = (1.5, 2.0);
    let m = measured(&cylinder(r, h));
    close(m.volume, PI * r * r * h, 15.0, 1e-10);
    close(m.area, 2.0 * PI * r * (h + r), 35.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, 1.0), 2.0);
    same_point(m.bounds.min(), p(-r, -r, 0.0), 2.0);
    same_point(m.bounds.max(), p(r, r, h), 2.0);
}

#[test]
fn moved_and_turned_it_measures_the_same() {
    let body = cylinder(1.5, 2.0);
    let axis = v(1.0, 2.0, 3.0).normalized().unwrap();
    let turn = Transform3::translation(v(100.0, -50.0, 1e4))
        .then(Transform3::rotation(axis, 37f64.to_radians()).unwrap());
    let moved = body.transformed(turn, 1.0).unwrap();
    let (a, b) = (measured(&body), measured(&moved));
    close(b.volume, a.volume, a.volume, 1e-10);
    close(b.area, a.area, a.area, 1e-10);
    same_point(b.centroid, turn.apply_point(a.centroid), 1e4);
}

/// A cone of base `radius` on the origin and apex at `height` on z.
fn cone(radius: f64, height: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let slant = radius.hypot(height);
    let mut b = BodyBuilder::new();
    let rim = b.vertex(p(0.0, 0.0, 0.0) + start * radius);
    let edge = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, radius), rim);
    let base = loop_of(&mut b, &[(edge, true)]);
    let side = loop_of(&mut b, &[(edge, false)]);
    let surface = Cone::new(p(0.0, 0.0, 0.0), z, radius, -radius / slant, height / slant).unwrap();
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), vec![base]),
        face(&mut b, Surface::Cone(surface), vec![side]),
    ];
    finish(b, vec![faces])
}

#[test]
fn a_cone_to_its_apex() {
    let (r, h) = (2.0, 3.0);
    let m = measured(&cone(r, h));
    close(m.volume, PI * r * r * h / 3.0, 13.0, 1e-10);
    close(m.area, PI * r * (r.hypot(h) + r), 35.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, h / 4.0), 3.0);
    // The apex is no vertex, and still bounds it.
    same_point(m.bounds.min(), p(-r, -r, 0.0), 3.0);
    same_point(m.bounds.max(), p(r, r, h), 3.0);
}

fn single_face_body(surface: Surface) -> Body {
    let mut b = BodyBuilder::new();
    let whole = face(&mut b, surface, vec![]);
    finish(b, vec![vec![whole]])
}

#[test]
fn a_whole_sphere() {
    let r = 2.0;
    let c = p(1.0, 2.0, 3.0);
    let m = measured(&single_face_body(Surface::Sphere(
        Sphere::new(c, r).unwrap(),
    )));
    close(m.volume, 4.0 / 3.0 * PI * r.powi(3), 34.0, 1e-10);
    close(m.area, 4.0 * PI * r * r, 50.0, 1e-10);
    same_point(m.centroid, c, 3.0);
    same_point(m.bounds.min(), p(-1.0, 0.0, 1.0), 3.0);
    same_point(m.bounds.max(), p(3.0, 4.0, 5.0), 3.0);
}

#[test]
fn a_lemon_on_the_far_side_of_its_torus() {
    // A spindle torus round z, major radius 0.2 and minor 1: its far part,
    // v from 120° to 240°, is a lemon from radius 0.3 to 0.8, there taken
    // as distance -(0.2 + cos v). Closed inside by a cylinder of radius
    // 0.3, between z ±h.
    let (big, small) = (0.2, 1.0);
    let h = 3f64.sqrt() / 2.0;
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let mut b = BodyBuilder::new();
    let lo = b.vertex(p(0.0, 0.0, -h) + start * 0.3);
    let hi = b.vertex(p(0.0, 0.0, h) + start * 0.3);
    let bottom = closed_edge(&mut b, circle(p(0.0, 0.0, -h), z, 0.3), lo);
    let top = closed_edge(&mut b, circle(p(0.0, 0.0, h), z, 0.3), hi);
    let (lemon_low, lemon_high) = (
        loop_of(&mut b, &[(bottom, false)]),
        loop_of(&mut b, &[(top, true)]),
    );
    let (core_low, core_high) = (
        loop_of(&mut b, &[(bottom, true)]),
        loop_of(&mut b, &[(top, false)]),
    );
    let torus = Surface::Torus(Torus::new(p(0.0, 0.0, 0.0), z, big, small).unwrap());
    let core = Surface::Cone(Cone::new(p(0.0, 0.0, -h), z, 0.3, 0.0, 1.0).unwrap());
    let lemon = b.face(Face {
        surface: torus,
        loops: vec![lemon_low, lemon_high],
        reversed: false,
    });
    let inside = b.face(Face {
        surface: core,
        loops: vec![core_low, core_high],
        reversed: true,
    });
    let m = measured(&finish(b, vec![vec![lemon, inside]]));
    let c = -big;
    let volume = PI
        * (2.0 * h * c * c + 2.0 * c * (h / 2.0 + PI / 3.0) + 2.0 * h
            - 2.0 * h.powi(3) / 3.0
            - 2.0 * h * (c + 0.5).powi(2));
    close(m.volume, volume, 1.0, 1e-10);
    let area = 2.0 * PI * (c * 2.0 * PI / 3.0 + 3f64.sqrt()) + 2.0 * PI * 0.3 * 2.0 * h;
    close(m.area, area, 1.0, 1e-10);
}

#[test]
fn a_whole_torus() {
    let (big, small) = (3.0, 1.0);
    let c = p(1.0, 2.0, 3.0);
    let axis = v(0.0, 1.0, 1.0).normalized().unwrap();
    let m = measured(&single_face_body(Surface::Torus(
        Torus::new(c, axis, big, small).unwrap(),
    )));
    close(m.volume, 2.0 * PI * PI * big * small * small, 60.0, 1e-10);
    close(m.area, 4.0 * PI * PI * big * small, 120.0, 1e-10);
    same_point(m.centroid, c, 4.0);
    // Along x, perpendicular to the axis: the outer equator.
    close(m.bounds.max().x(), c.x() + big + small, 4.0, 1e-9);
    // Along y, at 45° to the axis: the tube's circle tilted.
    close(
        m.bounds.max().y(),
        c.y() + big * 0.5f64.sqrt() + small,
        4.0,
        1e-9,
    );
}

/// The half ball above z = 0 and its flat face.
fn hemisphere(r: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let mut b = BodyBuilder::new();
    let rim = b.vertex(p(0.0, 0.0, 0.0) + start * r);
    let edge = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, r), rim);
    let flat = loop_of(&mut b, &[(edge, true)]);
    let dome = loop_of(&mut b, &[(edge, false)]);
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), vec![flat]),
        face(
            &mut b,
            Surface::Sphere(Sphere::new(p(0.0, 0.0, 0.0), r).unwrap()),
            vec![dome],
        ),
    ];
    finish(b, vec![faces])
}

#[test]
fn a_hemisphere_holds_one_pole() {
    let r = 2.0;
    let m = measured(&hemisphere(r));
    close(m.volume, 2.0 / 3.0 * PI * r.powi(3), 17.0, 1e-10);
    close(m.area, 3.0 * PI * r * r, 38.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, 3.0 * r / 8.0), 2.0);
    same_point(m.bounds.min(), p(-r, -r, 0.0), 2.0);
    same_point(m.bounds.max(), p(r, r, r), 2.0);
    // Upside down, it holds the other pole.
    let flip = Transform3::rotation(v(1.0, 0.0, 0.0), PI).unwrap();
    let m = measured(&hemisphere(r).transformed(flip, 1.0).unwrap());
    close(m.volume, 2.0 / 3.0 * PI * r.powi(3), 17.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, -3.0 * r / 8.0), 2.0);
    close(m.bounds.min().z(), -r, 2.0, 1e-9);
}

/// A ball of radius `r` cut by the plane x = `x0`: its sphere face holds
/// both poles around a loop that does not wind round the axis.
fn cut_ball(r: f64, x0: f64) -> Body {
    let x = v(1.0, 0.0, 0.0);
    let (start, _) = crate::chart::frame(x);
    let rho = (r * r - x0 * x0).sqrt();
    let mut b = BodyBuilder::new();
    let rim = b.vertex(p(x0, 0.0, 0.0) + start * rho);
    let edge = closed_edge(&mut b, circle(p(x0, 0.0, 0.0), x, rho), rim);
    let flat = loop_of(&mut b, &[(edge, false)]);
    let round = loop_of(&mut b, &[(edge, true)]);
    let faces = vec![
        face(&mut b, plane(p(x0, 0.0, 0.0), x), vec![flat]),
        face(
            &mut b,
            Surface::Sphere(Sphere::new(p(0.0, 0.0, 0.0), r).unwrap()),
            vec![round],
        ),
    ];
    finish(b, vec![faces])
}

#[test]
fn a_ball_cut_off_its_axis_holds_both_poles() {
    let (r, x0) = (2.0, 1.2);
    let h = r - x0;
    let cap = PI * h * h * (3.0 * r - h) / 3.0;
    let ball = 4.0 / 3.0 * PI * r.powi(3);
    let m = measured(&cut_ball(r, x0));
    close(m.volume, ball - cap, 34.0, 1e-10);
    close(
        m.area,
        4.0 * PI * r * r - 2.0 * PI * r * h + PI * (r * r - x0 * x0),
        50.0,
        1e-10,
    );
    // The cap's centroid, from the center.
    let cap_x = 3.0 * (2.0 * r - h).powi(2) / (4.0 * (3.0 * r - h));
    same_point(m.centroid, p(-cap * cap_x / (ball - cap), 0.0, 0.0), 2.0);
    close(m.bounds.max().x(), x0, 2.0, 1e-9);
    same_point(m.bounds.min(), p(-r, -r, -r), 2.0);
    close(m.bounds.max().z(), r, 2.0, 1e-9);
}

#[test]
fn a_void_is_taken_out() {
    // A box with a ball-shaped void, whose face points into it.
    let mut b = BodyBuilder::new();
    let (points, faces) = box_parts(p(0.0, 0.0, 0.0), 4.0, 4.0, 4.0);
    let outer = flat_faces(&mut b, &points, &faces);
    let void = b.face(Face {
        surface: Surface::Sphere(Sphere::new(p(2.0, 2.0, 2.0), 1.0).unwrap()),
        loops: vec![],
        reversed: true,
    });
    let m = measured(&finish(b, vec![outer, vec![void]]));
    close(m.volume, 64.0 - 4.0 / 3.0 * PI, 64.0, 1e-10);
    close(m.area, 96.0 + 4.0 * PI, 110.0, 1e-10);
    same_point(m.centroid, p(2.0, 2.0, 2.0), 4.0);
}

/// Half a cylinder (y ≥ 0): its curved face is a piece of a closed
/// surface whose loop does not wind around it.
fn half_cylinder(r: f64, h: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let mut b = BodyBuilder::new();
    let (a0, b0, a1, b1) = (p(r, 0.0, 0.0), p(-r, 0.0, 0.0), p(r, 0.0, h), p(-r, 0.0, h));
    let (va0, vb0, va1, vb1) = (b.vertex(a0), b.vertex(b0), b.vertex(a1), b.vertex(b1));
    let arc = |zc: f64| {
        Curve::Ellipse(EllipseCurve::new(p(0.0, 0.0, zc), z, v(r, 0.0, 0.0), 1.0).unwrap())
    };
    let edge = |b: &mut BodyBuilder, curve, start, end| {
        b.edge(Edge {
            curve: Some(curve),
            start,
            end,
            reversed: false,
        })
    };
    // Arcs counterclockwise from +x to −x, through +y.
    let low = edge(&mut b, arc(0.0), va0, vb0);
    let high = edge(&mut b, arc(h), va1, vb1);
    let right = edge(&mut b, line(a0, a1), va0, va1);
    let left = edge(&mut b, line(b0, b1), vb0, vb1);
    let floor = edge(&mut b, line(a0, b0), va0, vb0);
    let roof = edge(&mut b, line(b1, a1), vb1, va1);
    let side = loop_of(
        &mut b,
        &[(low, false), (left, false), (high, true), (right, true)],
    );
    let under = loop_of(&mut b, &[(low, true), (floor, false)]);
    let over = loop_of(&mut b, &[(high, false), (roof, false)]);
    let back = loop_of(
        &mut b,
        &[(floor, true), (right, false), (roof, true), (left, true)],
    );
    let surface = Surface::Cone(Cone::new(p(0.0, 0.0, 0.0), z, r, 0.0, 1.0).unwrap());
    let faces = vec![
        face(&mut b, surface, vec![side]),
        face(&mut b, plane(a0, -z), vec![under]),
        face(&mut b, plane(a1, z), vec![over]),
        face(&mut b, plane(a0, v(0.0, -1.0, 0.0)), vec![back]),
    ];
    finish(b, vec![faces])
}

#[test]
fn half_a_cylinder() {
    let (r, h) = (2.0, 3.0);
    let m = measured(&half_cylinder(r, h));
    close(m.volume, PI * r * r * h / 2.0, 19.0, 1e-10);
    close(m.area, PI * r * h + PI * r * r + 2.0 * r * h, 45.0, 1e-10);
    same_point(m.centroid, p(0.0, 4.0 * r / (3.0 * PI), h / 2.0), 3.0);
    same_point(m.bounds.min(), p(-r, 0.0, 0.0), 3.0);
    same_point(m.bounds.max(), p(r, r, h), 3.0);
}

/// A 2 × 3 × 4 box whose top lies on a bilinear NURBS patch wider than
/// the face.
fn nurbs_topped_box() -> Body {
    let mut b = BodyBuilder::new();
    let (points, faces) = box_parts(p(0.0, 0.0, 0.0), 2.0, 3.0, 4.0);
    let mut ids = flat_faces(&mut b, &points, &faces);
    let top = ids.remove(1);
    let mut body_faces: Vec<crate::brep::FaceId> = ids;
    let patch = NurbsSurface::new(
        1,
        1,
        vec![0.0, 0.0, 1.0, 1.0],
        vec![0.0, 0.0, 1.0, 1.0],
        2,
        2,
        vec![
            p(-1.0, -1.0, 4.0),
            p(-1.0, 5.0, 4.0),
            p(4.0, -1.0, 4.0),
            p(4.0, 5.0, 4.0),
        ],
        vec![1.0; 4],
    )
    .unwrap();
    // The flat top's loop, on the patch instead.
    let replaced = b.face_mut(top);
    replaced.surface = Surface::Nurbs(patch);
    body_faces.insert(1, top);
    finish(b, vec![body_faces])
}

#[test]
fn a_nurbs_face_trimmed_by_its_loop() {
    let m = measured(&nurbs_topped_box());
    close(m.volume, 24.0, 24.0, 1e-10);
    close(m.area, 52.0, 52.0, 1e-10);
    same_point(m.centroid, p(1.0, 1.5, 2.0), 4.0);
}

#[test]
fn an_open_body_is_not_measured() {
    // A box without its top.
    let mut b = BodyBuilder::new();
    let (points, faces) = box_parts(p(0.0, 0.0, 0.0), 1.0, 1.0, 1.0);
    let mut ids = flat_faces(&mut b, &points, &faces);
    ids.remove(1);
    let body = finish(b, vec![ids]);
    assert!(matches!(
        body.mass_properties(),
        Err(MeasureError::NotClosed { .. })
    ));
}

/// An elliptic cylinder of semi-axes `a` (along x) and `b`, `height` up z.
fn elliptic_cylinder(a: f64, b: f64, height: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let section = |zc: f64| EllipseCurve::new(p(0.0, 0.0, zc), z, v(a, 0.0, 0.0), b / a).unwrap();
    let mut builder = BodyBuilder::new();
    let lo = builder.vertex(p(a, 0.0, 0.0));
    let hi = builder.vertex(p(a, 0.0, height));
    let bottom = closed_edge(&mut builder, Curve::Ellipse(section(0.0)), lo);
    let top = closed_edge(&mut builder, Curve::Ellipse(section(height)), hi);
    let under = loop_of(&mut builder, &[(bottom, true)]);
    let over = loop_of(&mut builder, &[(top, false)]);
    let low = loop_of(&mut builder, &[(bottom, false)]);
    let high = loop_of(&mut builder, &[(top, true)]);
    let side = Surface::EllipticCylinder(crate::surface::EllipticCylinder::new(section(0.0)));
    let faces = vec![
        face(&mut builder, plane(p(0.0, 0.0, 0.0), -z), vec![under]),
        face(&mut builder, plane(p(0.0, 0.0, height), z), vec![over]),
        face(&mut builder, side, vec![low, high]),
    ];
    finish(builder, vec![faces])
}

/// An ellipse's perimeter, by the Gauss–Kummer series.
fn perimeter(a: f64, b: f64) -> f64 {
    let h = ((a - b) / (a + b)).powi(2);
    let (mut sum, mut coefficient, mut power) = (1.0, 1.0, 1.0);
    for n in 1..60 {
        // binom(1/2, n), squared.
        coefficient *= (0.5 - (n - 1) as f64) / n as f64;
        power *= h;
        sum += coefficient * coefficient * power;
    }
    PI * (a + b) * sum
}

#[test]
fn an_elliptic_cylinder() {
    let (a, b, h) = (3.0, 1.5, 2.0);
    let m = measured(&elliptic_cylinder(a, b, h));
    close(m.volume, PI * a * b * h, 30.0, 1e-10);
    close(m.area, 2.0 * PI * a * b + h * perimeter(a, b), 60.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, 1.0), 3.0);
    same_point(m.bounds.min(), p(-a, -b, 0.0), 3.0);
    same_point(m.bounds.max(), p(a, b, h), 3.0);
}

#[test]
fn an_arc_running_against_its_curve() {
    // The half cylinder with its top arc drawn clockwise: the edge runs
    // against its curve.
    let (r, h) = (2.0, 3.0);
    let z = v(0.0, 0.0, 1.0);
    let mut b = BodyBuilder::new();
    let (a0, b0, a1, b1) = (p(r, 0.0, 0.0), p(-r, 0.0, 0.0), p(r, 0.0, h), p(-r, 0.0, h));
    let (va0, vb0, va1, vb1) = (b.vertex(a0), b.vertex(b0), b.vertex(a1), b.vertex(b1));
    let arc = |zc: f64, normal: Vector3| {
        Curve::Ellipse(EllipseCurve::new(p(0.0, 0.0, zc), normal, v(r, 0.0, 0.0), 1.0).unwrap())
    };
    let edge = |b: &mut BodyBuilder, curve, start, end, reversed| {
        b.edge(Edge {
            curve: Some(curve),
            start,
            end,
            reversed,
        })
    };
    let low = edge(&mut b, arc(0.0, z), va0, vb0, false);
    let high = edge(&mut b, arc(h, -z), va1, vb1, true);
    let right = edge(&mut b, line(a0, a1), va0, va1, false);
    let left = edge(&mut b, line(b0, b1), vb0, vb1, false);
    let floor = edge(&mut b, line(a0, b0), va0, vb0, false);
    let roof = edge(&mut b, line(b1, a1), vb1, va1, false);
    let side = loop_of(
        &mut b,
        &[(low, false), (left, false), (high, true), (right, true)],
    );
    let under = loop_of(&mut b, &[(low, true), (floor, false)]);
    let over = loop_of(&mut b, &[(high, false), (roof, false)]);
    let back = loop_of(
        &mut b,
        &[(floor, true), (right, false), (roof, true), (left, true)],
    );
    let surface = Surface::Cone(Cone::new(p(0.0, 0.0, 0.0), z, r, 0.0, 1.0).unwrap());
    let faces = vec![
        face(&mut b, surface, vec![side]),
        face(&mut b, plane(a0, -z), vec![under]),
        face(&mut b, plane(a1, z), vec![over]),
        face(&mut b, plane(a0, v(0.0, -1.0, 0.0)), vec![back]),
    ];
    let m = measured(&finish(b, vec![faces]));
    close(m.volume, PI * r * r * h / 2.0, 19.0, 1e-10);
    same_point(m.centroid, p(0.0, 4.0 * r / (3.0 * PI), h / 2.0), 3.0);
    close(m.bounds.max().y(), r, 3.0, 1e-9);
}

/// The torus around z of radii `big` and `small`, above z = 0: its face is
/// bounded by the outer and inner equators, which wind around the axis.
fn upper_torus(big: f64, small: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let mut b = BodyBuilder::new();
    let (outer_at, inner_at) = (
        b.vertex(p(0.0, 0.0, 0.0) + start * (big + small)),
        b.vertex(p(0.0, 0.0, 0.0) + start * (big - small)),
    );
    let outer = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, big + small), outer_at);
    let inner = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, big - small), inner_at);
    // The ring below, facing down: clockwise outside, counterclockwise in.
    let ring = [
        loop_of(&mut b, &[(outer, true)]),
        loop_of(&mut b, &[(inner, false)]),
    ];
    // The torus above: the outer equator counterclockwise, the inner back.
    let tube = [
        loop_of(&mut b, &[(outer, false)]),
        loop_of(&mut b, &[(inner, true)]),
    ];
    let torus = Surface::Torus(Torus::new(p(0.0, 0.0, 0.0), z, big, small).unwrap());
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), ring.to_vec()),
        face(&mut b, torus, tube.to_vec()),
    ];
    finish(b, vec![faces])
}

#[test]
fn half_a_torus_either_way_up() {
    let (big, small) = (3.0, 1.0);
    let volume = PI * PI * big * small * small;
    // The half tube's: the ring's width weighs both sides alike.
    let rise = 4.0 * small / (3.0 * PI);
    let m = measured(&upper_torus(big, small));
    close(m.volume, volume, 30.0, 1e-10);
    close(
        m.area,
        2.0 * PI * PI * big * small + PI * ((big + small).powi(2) - (big - small).powi(2)),
        100.0,
        1e-10,
    );
    same_point(m.centroid, p(0.0, 0.0, rise), 4.0);
    same_point(m.bounds.max(), p(big + small, big + small, small), 4.0);
    let flip = Transform3::rotation(v(1.0, 0.0, 0.0), PI).unwrap();
    let m = measured(&upper_torus(big, small).transformed(flip, 1.0).unwrap());
    close(m.volume, volume, 30.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, -rise), 4.0);
    close(m.bounds.min().z(), -small, 4.0, 1e-9);
}

/// A cone cut short: radius `r0` at z = 0, `r1` at `height`.
fn frustum(r0: f64, r1: f64, height: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (start, _) = crate::chart::frame(z);
    let slant = (r0 - r1).hypot(height);
    let mut b = BodyBuilder::new();
    let lo = b.vertex(p(0.0, 0.0, 0.0) + start * r0);
    let hi = b.vertex(p(0.0, 0.0, height) + start * r1);
    let bottom = closed_edge(&mut b, circle(p(0.0, 0.0, 0.0), z, r0), lo);
    let top = closed_edge(&mut b, circle(p(0.0, 0.0, height), z, r1), hi);
    let under = loop_of(&mut b, &[(bottom, true)]);
    let over = loop_of(&mut b, &[(top, false)]);
    let low = loop_of(&mut b, &[(bottom, false)]);
    let high = loop_of(&mut b, &[(top, true)]);
    let side = Cone::new(p(0.0, 0.0, 0.0), z, r0, (r1 - r0) / slant, height / slant).unwrap();
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), vec![under]),
        face(&mut b, plane(p(0.0, 0.0, height), z), vec![over]),
        face(&mut b, Surface::Cone(side), vec![low, high]),
    ];
    finish(b, vec![faces])
}

#[test]
fn a_frustum() {
    let (r0, r1, h) = (2.0, 1.0, 1.5);
    let m = measured(&frustum(r0, r1, h));
    let volume = PI * h / 3.0 * (r0 * r0 + r0 * r1 + r1 * r1);
    close(m.volume, volume, 12.0, 1e-10);
    close(
        m.area,
        PI * (r0 + r1) * (r0 - r1).hypot(h) + PI * (r0 * r0 + r1 * r1),
        30.0,
        1e-10,
    );
    let z = h * (r0 * r0 + 2.0 * r0 * r1 + 3.0 * r1 * r1) / (4.0 * (r0 * r0 + r0 * r1 + r1 * r1));
    same_point(m.centroid, p(0.0, 0.0, z), 2.0);
}

#[test]
fn a_rim_drawn_as_a_spline() {
    // A cylinder whose bottom rim is a rational spline circle: its
    // parameter is not the angle, so the rules refine before settling.
    let (r, h) = (2.0, 3.0);
    let z = v(0.0, 0.0, 1.0);
    let w = 0.5f64.sqrt();
    let ring = [
        (1.0, 0.0, 1.0),
        (1.0, 1.0, w),
        (0.0, 1.0, 1.0),
        (-1.0, 1.0, w),
        (-1.0, 0.0, 1.0),
        (-1.0, -1.0, w),
        (0.0, -1.0, 1.0),
        (1.0, -1.0, w),
        (1.0, 0.0, 1.0),
    ];
    let spline = crate::nurbs::NurbsCurve::new(
        2,
        vec![0.0, 0.0, 0.0, 1.0, 1.0, 2.0, 2.0, 3.0, 3.0, 4.0, 4.0, 4.0],
        ring.iter().map(|&(x, y, _)| p(r * x, r * y, 0.0)).collect(),
        ring.iter().map(|&(_, _, wt)| wt).collect(),
    )
    .unwrap();
    let mut b = BodyBuilder::new();
    let lo = b.vertex(p(r, 0.0, 0.0));
    let hi = b.vertex(p(r, 0.0, h));
    let bottom = closed_edge(&mut b, Curve::Nurbs(spline), lo);
    let top = closed_edge(
        &mut b,
        Curve::Ellipse(EllipseCurve::new(p(0.0, 0.0, h), z, v(r, 0.0, 0.0), 1.0).unwrap()),
        hi,
    );
    let under = loop_of(&mut b, &[(bottom, true)]);
    let over = loop_of(&mut b, &[(top, false)]);
    let low = loop_of(&mut b, &[(bottom, false)]);
    let high = loop_of(&mut b, &[(top, true)]);
    let side = Surface::Cone(Cone::new(p(0.0, 0.0, 0.0), z, r, 0.0, 1.0).unwrap());
    let faces = vec![
        face(&mut b, plane(p(0.0, 0.0, 0.0), -z), vec![under]),
        face(&mut b, plane(p(0.0, 0.0, h), z), vec![over]),
        face(&mut b, side, vec![low, high]),
    ];
    let m = measured(&finish(b, vec![faces]));
    close(m.volume, PI * r * r * h, 40.0, 1e-10);
    close(m.area, 2.0 * PI * r * (h + r), 65.0, 1e-10);
    same_point(m.centroid, p(0.0, 0.0, h / 2.0), 3.0);
}

#[test]
fn the_bounds_follow_what_a_cut_leaves() {
    // Cut by x = x0, a ball keeps its poles only when x0 is past them.
    let r = 2.0;
    for x0 in [-1.6, -0.8, 0.3, 1.1, 1.7] {
        let m = measured(&cut_ball(r, x0));
        let top = if x0 >= 0.0 {
            r
        } else {
            (r * r - x0 * x0).sqrt()
        };
        close(m.bounds.max().z(), top, 2.0, 1e-9);
        close(m.bounds.min().z(), -top, 2.0, 1e-9);
        close(m.bounds.min().x(), -r, 2.0, 1e-9);
        close(m.bounds.max().x(), x0, 2.0, 1e-9);
    }
}

/// The piece of a torus around z between the angles `from` and `to`
/// around the axis, closed by its two round sections: the torus face's
/// loops wind around the tube.
fn torus_piece(big: f64, small: f64, from: f64, to: f64) -> Body {
    let z = v(0.0, 0.0, 1.0);
    let (e1, e2) = crate::chart::frame(z);
    let dir = |u: f64| e1 * u.cos() + e2 * u.sin();
    let turn = |u: f64| e2 * u.cos() - e1 * u.sin();
    let mut b = BodyBuilder::new();
    let origin = p(0.0, 0.0, 0.0);
    let section = |b: &mut BodyBuilder, u: f64| {
        let center = origin + dir(u) * big;
        let at = b.vertex(center + dir(u) * small);
        let curve = EllipseCurve::new(center, turn(u), dir(u) * small, 1.0).unwrap();
        (closed_edge(b, Curve::Ellipse(curve), at), center)
    };
    let (start, start_center) = section(&mut b, from);
    let (end, end_center) = section(&mut b, to);
    // The end section faces on around the axis, the start one back.
    let end_disk = loop_of(&mut b, &[(end, false)]);
    let start_disk = loop_of(&mut b, &[(start, true)]);
    let tube = [
        loop_of(&mut b, &[(end, true)]),
        loop_of(&mut b, &[(start, false)]),
    ];
    let torus = Surface::Torus(Torus::new(origin, z, big, small).unwrap());
    let faces = vec![
        face(&mut b, plane(end_center, turn(to)), vec![end_disk]),
        face(&mut b, plane(start_center, -turn(from)), vec![start_disk]),
        face(&mut b, torus, tube.to_vec()),
    ];
    finish(b, vec![faces])
}

#[test]
fn pieces_of_a_torus_small_and_large() {
    let (big, small) = (3.0, 1.0);
    for (from, to) in [(0.3, 0.3 + PI / 2.0), (0.3, 0.3 + 1.5 * PI), (-2.0, 2.5)] {
        let share = (to - from) / (2.0 * PI);
        let m = measured(&torus_piece(big, small, from, to));
        close(
            m.volume,
            share * 2.0 * PI * PI * big * small * small,
            60.0,
            1e-10,
        );
        let area = share * 4.0 * PI * PI * big * small + 2.0 * PI * small * small;
        close(m.area, area, 120.0, 1e-10);
    }
}

#[test]
fn a_mirrored_solid_measures_the_same_mirrored() {
    // Reflected across x = 1 (as a block inserted with a negative scale),
    // then turned: the volume and area stay, the centroid and the box follow.
    let flip_x = [[-1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]];
    let mirror = Transform3::new(flip_x, p(1.0, 0.0, 0.0), v(0.0, 0.0, 0.0)).unwrap();
    let turn = Transform3::rotation(v(1.0, 1.0, 0.0).normalized().unwrap(), 0.7).unwrap();
    let solids = [
        ("box", cuboid(p(1.0, -2.0, 3.0), 2.0, 3.0, 4.0)),
        ("cylinder", cylinder(1.5, 2.0)),
        ("cone", cone(2.0, 3.0)),
        ("frustum", frustum(2.0, 1.0, 1.5)),
        ("hemisphere", hemisphere(2.0)),
        ("cut ball", cut_ball(2.0, 1.2)),
        ("half cylinder", half_cylinder(2.0, 3.0)),
        ("elliptic cylinder", elliptic_cylinder(3.0, 1.5, 2.0)),
        ("torus piece", torus_piece(3.0, 1.0, 0.3, 0.3 + 1.5 * PI)),
        ("upper torus", upper_torus(3.0, 1.0)),
        ("NURBS-topped box", nurbs_topped_box()),
    ];
    for (name, body) in solids {
        let a = measured(&body);
        let mirrored = body.transformed(mirror, 1.0).unwrap();
        // Still a body: each loop runs end to start, its faces on the left.
        mirrored
            .check(tol())
            .unwrap_or_else(|e| panic!("{name}: {e}"));
        let b = mirrored
            .mass_properties()
            .unwrap_or_else(|e| panic!("{name}: {e}"));
        close(b.volume, a.volume, a.volume, 1e-10);
        close(b.area, a.area, a.area, 1e-10);
        same_point(b.centroid, mirror.apply_point(a.centroid), 10.0);
        let (lo, hi) = (
            mirror.apply_point(a.bounds.max()),
            mirror.apply_point(a.bounds.min()),
        );
        same_point(
            b.bounds.min(),
            p(lo.x(), a.bounds.min().y(), a.bounds.min().z()),
            10.0,
        );
        same_point(
            b.bounds.max(),
            p(hi.x(), a.bounds.max().y(), a.bounds.max().z()),
            10.0,
        );
        let both = mirror.then(turn);
        let c = body
            .transformed(both, 1.0)
            .unwrap()
            .mass_properties()
            .unwrap();
        close(c.volume, a.volume, a.volume, 1e-10);
        same_point(c.centroid, both.apply_point(a.centroid), 10.0);
    }
}

#[test]
fn millimetre_solids_measure_as_well_as_metre_ones() {
    // A wall 6 m × 200 mm × 3 m and a column, drawn in millimetres. The
    // rule along a plane's u was once cut every π/4 of length, thousands of
    // pieces at this size: slow, and summing them cost digits.
    let wall = Body::cuboid(p(0.0, 0.0, 0.0), p(6000.0, 200.0, 3000.0)).unwrap();
    let start = std::time::Instant::now();
    let m = wall.mass_properties().unwrap();
    let wall_time = start.elapsed();
    let exact = 6000.0 * 200.0 * 3000.0;
    assert!((m.volume - exact).abs() <= 2e-15 * exact, "{:e}", m.volume);
    let area = 2.0 * (6000.0 * 200.0 + 6000.0 * 3000.0 + 200.0 * 3000.0);
    assert!((m.area - area).abs() <= 2e-15 * area, "{:e}", m.area);
    assert!(m.centroid.distance_to(p(3000.0, 100.0, 1500.0)) <= 1e-12 * 6000.0);
    let column = Body::cylinder(p(0.0, 0.0, 0.0), 300.0, 3000.0).unwrap();
    let start = std::time::Instant::now();
    let c = column.mass_properties().unwrap();
    let column_time = start.elapsed();
    let exact = PI * 300.0 * 300.0 * 3000.0;
    assert!((c.volume - exact).abs() <= 1e-12 * exact);
    // Seconds before; milliseconds now, with a wide margin for slow runners.
    assert!(
        wall_time.as_millis() < 200 && column_time.as_millis() < 500,
        "{wall_time:?} {column_time:?}"
    );
}

/// Checks that each face `settles_at_once` says should agrees, first
/// rules against the finest, within `1e-14` of the body's size to each
/// sum's power, and is measured by its first rules; the others not.
fn assert_first_rules_suffice(body: &Body, expected: &[bool]) {
    let origin = body.vertex_bounds().unwrap().center();
    let size = body.vertex_bounds().unwrap().size().length();
    let found: Vec<bool> = body
        .faces()
        .iter()
        .map(|f| super::settles_at_once(body, f))
        .collect();
    assert_eq!(found, expected);
    for (i, face) in body.faces().iter().enumerate() {
        if !found[i] {
            continue;
        }
        let once = super::integrate_face(body, face, i, origin, 1, false)
            .unwrap()
            .sums;
        let finest = super::integrate_face(body, face, i, origin, 16, false)
            .unwrap()
            .sums;
        for k in 0..8 {
            let scale = size.powi([2, 3, 4, 4, 4, 2, 2, 2][k]);
            assert!(
                (once[k] - finest[k]).abs() <= 1e-14 * scale,
                "face {i} sum {k}"
            );
        }
        assert_eq!(
            super::face_sums(body, face, i, origin, size, false)
                .unwrap()
                .sums,
            once
        );
    }
}

#[test]
fn flat_faces_of_lines_and_arcs_are_integrated_once() {
    // Turned askew and far off, in millimetres.
    let t = Transform3::rotation(v(1.0, 2.0, 3.0), 0.7)
        .unwrap()
        .then(Transform3::translation(v(5000.0, -3000.0, 200.0)));
    let wall = Body::cuboid(p(0.0, 0.0, 0.0), p(6000.0, 200.0, 3000.0))
        .unwrap()
        .transformed(t, 1.0)
        .unwrap();
    assert_first_rules_suffice(&wall, &[true; 6]);
    // A column's caps, bounded by a circle; its side is curved.
    let column = Body::cylinder(p(0.0, 0.0, 0.0), 300.0, 3000.0)
        .unwrap()
        .transformed(t, 1.0)
        .unwrap();
    let caps: Vec<bool> = column
        .faces()
        .iter()
        .map(|f| matches!(f.surface, Surface::Plane(_)))
        .collect();
    assert_first_rules_suffice(&column, &caps);
    // A slot: two lines and two half circles, extruded.
    let q = |x: f64, y: f64| arq_geometry::Point2::new(x, y).unwrap();
    let line = |a, b| crate::primitives::ProfilePiece {
        curve: arq_geometry::Geometry2::Line(arq_geometry::Line::new(a, b).unwrap()),
        backward: false,
    };
    let half = |c, from: f64| crate::primitives::ProfilePiece {
        curve: arq_geometry::Geometry2::Arc(
            arq_geometry::Arc::new(c, 400.0, from, from + PI).unwrap(),
        ),
        backward: false,
    };
    let slot = [
        line(q(0.0, -400.0), q(2000.0, -400.0)),
        half(q(2000.0, 0.0), -PI / 2.0),
        line(q(2000.0, 400.0), q(0.0, 400.0)),
        half(q(0.0, 0.0), PI / 2.0),
    ];
    let slab = Body::extrusion(&slot, 0.0, 250.0)
        .unwrap()
        .transformed(t, 1.0)
        .unwrap();
    let flat: Vec<bool> = slab
        .faces()
        .iter()
        .map(|f| matches!(f.surface, Surface::Plane(_)))
        .collect();
    assert_first_rules_suffice(&slab, &flat);
    let m = slab.mass_properties().unwrap();
    let exact = (2000.0 * 800.0 + PI * 400.0 * 400.0) * 250.0;
    assert!((m.volume - exact).abs() <= 1e-14 * exact, "{:e}", m.volume);
}

/// How many samples of its integrands measuring `face` of `body` takes.
fn samples(body: &Body, index: usize) -> usize {
    // A whole sphere or torus has no vertex: its measured bounds then.
    let b = body
        .vertex_bounds()
        .unwrap_or_else(|| body.mass_properties().unwrap().bounds);
    super::SAMPLES.with(|n| n.set(0));
    super::face_sums(
        body,
        &body.faces()[index],
        index,
        b.center(),
        b.size().length(),
        false,
    )
    .unwrap();
    super::SAMPLES.with(std::cell::Cell::get)
}

#[test]
fn what_measuring_a_face_costs() {
    // In millimetres, where the cost once grew with the size.
    let wall = Body::cuboid(p(0.0, 0.0, 0.0), p(6000.0, 200.0, 3000.0)).unwrap();
    // Four edges of 16 nodes, each an 8-point rule along u, once.
    for i in 0..wall.faces().len() {
        assert_eq!(samples(&wall, i), 4 * 16 * 8, "face {i}");
    }
    let column = Body::cylinder(p(0.0, 0.0, 0.0), 300.0, 3000.0).unwrap();
    for (i, face) in column.faces().iter().enumerate() {
        let n = samples(&column, i);
        match face.surface {
            // A circle of 128 nodes, each an 8-point rule along u, once.
            Surface::Plane(_) => assert_eq!(n, 128 * 8, "cap {i}"),
            // The closed form's 32 samples, for each of the two rules the
            // loops take before they settle.
            _ => assert_eq!(n, 2 * 32, "side {i}"),
        }
    }
    let cone = Body::cone(p(0.0, 0.0, 0.0), 300.0, 0.0, 3000.0).unwrap();
    for (i, face) in cone.faces().iter().enumerate() {
        if !matches!(face.surface, Surface::Plane(_)) {
            assert!(samples(&cone, i) <= 2 * 32, "side {i}");
        }
    }
}

/// A profile piece: the segment from `a` to `b`.
fn profile_segment(a: (f64, f64), b: (f64, f64)) -> crate::primitives::ProfilePiece {
    let q = |x: f64, y: f64| arq_geometry::Point2::new(x, y).unwrap();
    crate::primitives::ProfilePiece {
        curve: arq_geometry::Geometry2::Line(
            arq_geometry::Line::new(q(a.0, a.1), q(b.0, b.1)).unwrap(),
        ),
        backward: false,
    }
}

/// A profile piece: the arc round `c` of radius `r` from `from` to `to`.
fn profile_arc(c: (f64, f64), r: f64, from: f64, to: f64) -> crate::primitives::ProfilePiece {
    let center = arq_geometry::Point2::new(c.0, c.1).unwrap();
    crate::primitives::ProfilePiece {
        curve: arq_geometry::Geometry2::Arc(arq_geometry::Arc::new(center, r, from, to).unwrap()),
        backward: false,
    }
}

#[test]
fn what_measuring_a_sphere_or_a_torus_costs() {
    let frame = crate::primitives::RevolutionFrame {
        origin: p(0.0, 0.0, 0.0),
        axis: v(0.0, 0.0, 1.0),
        radial: v(1.0, 0.0, 0.0),
    };
    // A quarter disc and a disc off the axis, turned three quarters of a
    // turn: pieces of a sphere and of a torus, bounded by arcs.
    let quarter = [
        profile_segment((0.0, 0.0), (2.0, 0.0)),
        profile_arc((0.0, 0.0), 2.0, 0.0, PI / 2.0),
        profile_segment((0.0, 2.0), (0.0, 0.0)),
    ];
    let ring = [
        profile_arc((3.0, 0.0), 1.0, -PI / 2.0, PI / 2.0),
        profile_arc((3.0, 0.0), 1.0, PI / 2.0, 1.5 * PI),
    ];
    let dome = Body::revolution(&quarter, frame, 1.5 * PI).unwrap();
    let tube = Body::revolution(&ring, frame, 1.5 * PI).unwrap();
    let whole = [
        Body::sphere(p(0.0, 0.0, 0.0), 2.0).unwrap(),
        Body::torus(p(0.0, 0.0, 0.0), 3.0, 1.0).unwrap(),
    ];
    for body in [&dome, &tube, &whole[0], &whole[1]] {
        for (i, face) in body.faces().iter().enumerate() {
            if matches!(face.surface, Surface::Sphere(_) | Surface::Torus(_)) {
                // The closed form's 8 × 10 samples, for each of the two
                // rules the loops take before they settle: hundreds of
                // thousands, a million on a torus, before.
                assert_eq!(samples(body, i), 2 * 80, "face {i}");
            }
        }
    }
    // And exact: three quarters of a half ball and of a torus.
    let near = |a: f64, b: f64| (a - b).abs() <= 1e-14 * b;
    assert!(near(dome.mass_properties().unwrap().volume, 4.0 * PI));
    assert!(near(tube.mass_properties().unwrap().volume, 4.5 * PI * PI));
    assert!(near(
        whole[1].mass_properties().unwrap().area,
        12.0 * PI * PI
    ));
}

// Second moments (MASSPROP's inertia), against the textbook values.

/// The body's second moments about its centroid, and its volume.
fn central(body: &Body) -> ([f64; 6], f64) {
    let m = body.mass_properties_with_inertia().unwrap();
    (m.central.expect("asked for").0, m.volume)
}

fn all_close(found: [f64; 6], want: [f64; 6], scale: f64) {
    for (f, w) in found.iter().zip(want) {
        close(*f, w, scale, 1e-10);
    }
}

#[test]
fn a_boxs_second_moments_are_a_twelfth_of_its_sides_squared() {
    let (a, b, c) = (4.0, 2.0, 1.0);
    let (m, vol) = central(&Body::cuboid(p(10.0, 20.0, 30.0), p(14.0, 22.0, 31.0)).unwrap());
    let k = vol / 12.0;
    all_close(
        m,
        [k * a * a, k * b * b, k * c * c, 0.0, 0.0, 0.0],
        vol * a * a,
    );
}

#[test]
fn round_solids_second_moments_are_exact() {
    let (r, h) = (1.5, 4.0);
    // A cylinder: ∫ξ² = V r²/4, ∫ζ² = V h²/12.
    let (m, vol) = central(&Body::cylinder(p(3.0, -2.0, 1.0), r, h).unwrap());
    let q = vol * r * r / 4.0;
    all_close(m, [q, q, vol * h * h / 12.0, 0.0, 0.0, 0.0], vol * h * h);
    // A cone on its base: ∫ξ² = 3/20 V r², ∫ζ² about its centroid 3/80 V h².
    let (m, vol) = central(&Body::cone(p(0.0, 0.0, 0.0), r, 0.0, h).unwrap());
    let q = 3.0 / 20.0 * vol * r * r;
    all_close(
        m,
        [q, q, 3.0 / 80.0 * vol * h * h, 0.0, 0.0, 0.0],
        vol * h * h,
    );
    // A sphere: V r²/5 each way.
    let (m, vol) = central(&Body::sphere(p(1.0, 2.0, 3.0), r).unwrap());
    let q = vol * r * r / 5.0;
    all_close(m, [q, q, q, 0.0, 0.0, 0.0], vol * r * r);
    // A torus: ∫ξ² = V (R²/2 + 3r²/8), ∫ζ² = V r²/4.
    let (big, small) = (3.0, 1.0);
    let (m, vol) = central(&Body::torus(p(0.0, 0.0, 0.0), big, small).unwrap());
    let q = vol * (big * big / 2.0 + 3.0 * small * small / 8.0);
    all_close(
        m,
        [q, q, vol * small * small / 4.0, 0.0, 0.0, 0.0],
        vol * big * big,
    );
}

#[test]
fn a_turned_boxs_products_appear_and_its_principal_axes_are_its_sides() {
    let (a, b, c) = (4.0, 2.0, 1.0);
    let turn = Transform3::rotation(v(0.0, 0.0, 1.0), PI / 6.0).unwrap();
    let body = Body::cuboid(p(-2.0, -1.0, -0.5), p(2.0, 1.0, 0.5))
        .unwrap()
        .transformed(turn, 1.0)
        .unwrap();
    let m = body.mass_properties_with_inertia().unwrap();
    let moments = m.central.unwrap();
    let k = m.volume / 12.0;
    // About Z: a 30° turn mixes ξ and η.
    let (sin, cos) = (PI / 6.0).sin_cos();
    let xy = (k * a * a - k * b * b) * sin * cos;
    close(moments.products_of_inertia()[0], xy, k * a * a, 1e-10);
    let principal = moments.principal();
    // The inertia about each side's axis, given to X, Y, Z by nearness.
    let want = [
        k * (b * b + c * c),
        k * (a * a + c * c),
        k * (a * a + b * b),
    ];
    for (axis, &(value, direction)) in principal.iter().enumerate() {
        close(value, want[axis], k * a * a, 1e-10);
        let along = match axis {
            0 => [cos, sin, 0.0],
            1 => [-sin, cos, 0.0],
            _ => [0.0, 0.0, 1.0],
        };
        let dot: f64 = direction.iter().zip(along).map(|(d, e)| d * e).sum();
        close(dot.abs(), 1.0, 1.0, 1e-12);
    }
}

#[test]
fn moments_about_another_point_follow_the_parallel_axis_theorem() {
    let body = Body::cuboid(p(0.0, 0.0, 0.0), p(2.0, 2.0, 2.0)).unwrap();
    let m = body.mass_properties_with_inertia().unwrap();
    let c = m.centroid;
    let about_origin = m.central.unwrap().moved(m.volume, [c.x(), c.y(), c.z()]);
    // ∫x² over [0, 2]³: 8 × 4/3 each; ∫xy: 8 × 1 each.
    all_close(
        about_origin.0,
        [32.0 / 3.0, 32.0 / 3.0, 32.0 / 3.0, 8.0, 8.0, 8.0],
        10.0,
    );
    assert_eq!(
        about_origin.moments_of_inertia().map(|i| (i * 3.0).round()),
        [64.0; 3]
    );
    assert!(
        body.mass_properties().unwrap().central.is_none(),
        "only when asked"
    );
}

#[test]
fn equal_principal_moments_take_the_axes_nearest() {
    // A cylinder laid along X far from the origin, as the tube of
    // LibreDWG's ATMOS sample: two equal moments across X, whose rounding
    // noise turns Jacobi's directions anywhere in their plane; the axes are
    // reported. A cube: all three equal, the axes too.
    let laid = Transform3::rotation(v(0.0, 1.0, 0.0), PI / 2.0)
        .unwrap()
        .then(Transform3::translation(v(828.0, 485.0, 930.0)));
    for body in [
        Body::cylinder(p(0.0, 0.0, -35.0), 19.0, 70.0)
            .unwrap()
            .transformed(laid, 1.0)
            .unwrap(),
        Body::cuboid(p(10.0, 20.0, 30.0), p(12.0, 22.0, 32.0)).unwrap(),
    ] {
        let principal = body
            .mass_properties_with_inertia()
            .unwrap()
            .central
            .unwrap()
            .principal();
        for (axis, &(_, direction)) in principal.iter().enumerate() {
            let mut want = [0.0; 3];
            want[axis] = 1.0;
            for k in 0..3 {
                close(direction[k], want[k], 1.0, 1e-9);
            }
        }
    }
}

#[test]
fn rounding_noise_between_equal_moments_does_not_turn_the_axes() {
    // ∫η² = ∫ζ² and a product of rounding noise: Jacobi turns the pair a
    // full 45°; the axes are still what is reported, the lone one along X.
    let b = 1234.5;
    let noisy = super::SecondMoments([10.0, b, b, 0.0, 1e-10 * b, 0.0]);
    let principal = noisy.principal();
    for (axis, &(_, direction)) in principal.iter().enumerate() {
        let mut want = [0.0; 3];
        want[axis] = 1.0;
        for k in 0..3 {
            close(direction[k], want[k], 1.0, 1e-9);
        }
    }
    close(principal[0].0, 2.0 * b, b, 1e-12);
}
