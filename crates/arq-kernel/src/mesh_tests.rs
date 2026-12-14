//! Tests of a body's triangles (a submodule of `mesh`): what they enclose
//! and their area against the kernel's exact measure, which integrates
//! the faces without triangulating them; their normals outward; a planar
//! solid closed without a crack.

use std::collections::HashMap;
use std::f64::consts::PI;

use arq_geometry::{Point3, Transform3, Vector3};

use crate::brep::Body;

use super::Mesh;

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

fn cuboid(a: (f64, f64, f64), b: (f64, f64, f64)) -> Body {
    Body::cuboid(p(a.0, a.1, a.2), p(b.0, b.1, b.2)).unwrap()
}

/// The chord the document shades a body with: a thousandth of its size.
fn chord_of(body: &Body) -> f64 {
    body.vertex_bounds()
        .map_or(1.0, |b| b.size().length())
        .max(1.0)
        * 1e-3
}

/// The volume the triangles enclose, by the divergence theorem: positive
/// when they face outward.
fn enclosed(mesh: &Mesh) -> f64 {
    mesh.triangles
        .iter()
        .map(|t| {
            let [a, b, c] = t.map(|i| mesh.points[i as usize].to_vector());
            a.dot(b.cross(c)) / 6.0
        })
        .sum()
}

/// The triangles of `body` with its chord, checked against its measure
/// within `share` and every triangle facing as its vertices' normals.
fn checked(body: &Body, share: f64) -> Mesh {
    let mesh = body.mesh(chord_of(body));
    let exact = body.mass_properties().unwrap();
    assert!(!mesh.triangles.is_empty());
    let (volume, area) = (enclosed(&mesh), mesh.area());
    assert!(
        (volume - exact.volume).abs() <= share * exact.volume,
        "volume {volume} for {}",
        exact.volume
    );
    assert!(
        (area - exact.area).abs() <= share * exact.area,
        "area {area} for {}",
        exact.area
    );
    assert_eq!(mesh.points.len(), mesh.normals.len());
    for t in &mesh.triangles {
        let [a, b, c] = t.map(|i| mesh.points[i as usize]);
        let facing = (b - a).cross(c - a);
        // A triangle with no area, its corners in a row, faces no way:
        // the sign of its cross product is rounding, and differs between
        // platforms' sine and cosine (Windows' CI, 2026-12-14).
        let longest = [b - a, c - b, a - c]
            .map(|e| e.length())
            .into_iter()
            .fold(0.0, f64::max);
        if facing.length() <= 1e-9 * longest * longest {
            continue;
        }
        let normal = t
            .iter()
            .fold(Vector3::ZERO, |s, &i| s + mesh.normals[i as usize]);
        assert!(facing.dot(normal) > 0.0, "a triangle faces in");
    }
    for n in &mesh.normals {
        assert!((n.length() - 1.0).abs() < 1e-9);
    }
    mesh
}

/// Each edge between two triangles, by its ends' places, is met once each
/// way: no crack, no triangle the wrong way round.
fn assert_closed(mesh: &Mesh) {
    let place = |i: u32| {
        let q = mesh.points[i as usize];
        [q.x(), q.y(), q.z()].map(|x| (x * 1e9).round() as i64)
    };
    let mut sides: HashMap<([i64; 3], [i64; 3]), i32> = HashMap::new();
    for t in &mesh.triangles {
        for k in 0..3 {
            let (a, b) = (place(t[k]), place(t[(k + 1) % 3]));
            *sides.entry((a, b)).or_default() += 1;
            *sides.entry((b, a)).or_default() -= 1;
        }
    }
    assert!(sides.values().all(|&n| n == 0), "the mesh has open edges");
}

#[test]
fn a_box_is_twelve_triangles_closed() {
    let mesh = checked(&cuboid((0.0, 0.0, 0.0), (3.0, 2.0, 1.0)), 1e-12);
    assert_eq!(mesh.triangles.len(), 12);
    assert_closed(&mesh);
    // Flat faces keep their own vertices, their normals the faces'.
    assert_eq!(mesh.points.len(), 24);
}

#[test]
fn a_wedge_and_a_slab_with_a_square_hole() {
    let wedge = Body::wedge(p(0.0, 0.0, 0.0), p(2.0, 1.0, 1.0)).unwrap();
    assert_closed(&checked(&wedge, 1e-12));
    let slab = cuboid((0.0, 0.0, 0.0), (4.0, 4.0, 1.0));
    let holed = slab
        .difference(&cuboid((1.0, 1.0, -1.0), (2.0, 3.0, 2.0)))
        .unwrap()
        .unwrap();
    assert_closed(&checked(&holed, 1e-12));
}

#[test]
fn round_solids_within_their_chord() {
    let c = p(1.0, -2.0, 0.5);
    for body in [
        Body::cylinder(c, 1.5, 2.0).unwrap(),
        Body::cone(c, 1.5, 0.0, 2.0).unwrap(),
        Body::cone(c, 1.5, 0.5, 2.0).unwrap(),
        Body::sphere(c, 1.5).unwrap(),
        Body::torus(c, 2.0, 0.5).unwrap(),
    ] {
        checked(&body, 5e-3);
    }
}

#[test]
fn vertices_lie_on_the_sphere_and_its_normals_point_away() {
    let c = p(0.0, 0.0, 0.0);
    let mesh = checked(&Body::sphere(c, 2.0).unwrap(), 5e-3);
    for (q, n) in mesh.points.iter().zip(&mesh.normals) {
        assert!((q.distance_to(c) - 2.0).abs() < 1e-9);
        assert!((*q - c).normalized().unwrap().dot(*n) > 1.0 - 1e-9);
    }
}

#[test]
fn faces_cut_by_booleans() {
    let slab = cuboid((0.0, 0.0, 0.0), (4.0, 4.0, 1.0));
    let column = Body::cylinder(p(2.0, 2.0, -1.0), 0.5, 3.0).unwrap();
    // A round hole through flat faces, and the hole's wall.
    checked(&slab.difference(&column).unwrap().unwrap(), 5e-3);
    // A void: a second shell, facing in.
    let block = cuboid((0.0, 0.0, 0.0), (4.0, 4.0, 4.0));
    let inner = Body::cylinder(p(2.0, 2.0, 1.0), 1.0, 2.0).unwrap();
    checked(&block.difference(&inner).unwrap().unwrap(), 5e-3);
    // A column cut by a turned box: elliptic loops across its seam.
    let col = Body::cylinder(p(0.0, 0.0, 0.0), 1.0, 4.0).unwrap();
    let turn = Transform3::rotation(Vector3::new(1.0, 0.3, 0.0).unwrap(), 0.4)
        .unwrap()
        .then(Transform3::translation(
            Vector3::new(0.1, -0.2, 1.0).unwrap(),
        ));
    let cutter = cuboid((-2.0, -2.0, 0.0), (2.0, 2.0, 1.5))
        .transformed(turn, 1.0)
        .unwrap();
    checked(&col.difference(&cutter).unwrap().unwrap(), 1e-2);
    checked(&col.intersection(&cutter).unwrap().unwrap(), 1e-2);
    // A ball less a box: a sphere's face bounded by circles, no pole in
    // some.
    let ball = Body::sphere(p(0.0, 0.0, 0.0), 2.0).unwrap();
    let corner = cuboid((0.0, 0.0, 0.0), (3.0, 3.0, 3.0));
    let rest = ball.difference(&corner).unwrap().unwrap();
    checked(&rest, 1e-2);
    // Its loop runs through the sphere's pole; a finer chord comes closer.
    let exact = rest.mass_properties().unwrap().area;
    let off = |chord: f64| (rest.mesh(chord).area() - exact).abs() / exact;
    assert!(off(1e-3) < off(1e-2) / 10.0);
}

#[test]
fn a_finer_chord_comes_closer() {
    let sphere = Body::sphere(p(0.0, 0.0, 0.0), 1.0).unwrap();
    let exact = 4.0 * PI;
    let coarse = (sphere.mesh(1e-2).area() - exact).abs();
    let fine = (sphere.mesh(1e-4).area() - exact).abs();
    assert!(fine < coarse / 10.0, "{coarse} then {fine}");
}
