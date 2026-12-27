//! Tests of the faces shaded styles show (ADR 0057 D2), a submodule of
//! `faces`. Each expected area is worked out by hand in the comments.

use std::f64::consts::PI;

use acadrust::EntityType;
use acadrust::entities::{
    Circle, Face3D, Line, LwPolyline, Mesh, PolyfaceMesh, PolygonMeshEntity as PolygonMesh,
    PolygonMeshFlags, PolygonMeshVertex, Solid, Solid3D,
};
use acadrust::types::{Vector2, Vector3 as V};
use arq_geometry::Point2;

use super::*;
use crate::{Document, SpaceItem};

fn v(x: f64, y: f64, z: f64) -> V {
    V::new(x, y, z)
}

fn engine(entities: Vec<EntityType>) -> Document {
    let mut cad = acadrust::CadDocument::new();
    for e in entities {
        cad.add_entity(e).unwrap();
    }
    Document::from_engine(cad)
}

/// Every polyline in space of the whole drawing.
fn in_space(doc: &Document) -> Vec<SpaceItem> {
    doc.space_drawing_all(&crate::Sight::default())
        .into_iter()
        .flat_map(|(_, items)| items)
        .collect()
}

/// The lines and faces of the whole drawing in the shaded styles.
fn shaded(doc: &Document) -> (Vec<SpaceItem>, Vec<FaceItem>) {
    let mut lines = Vec::new();
    let mut faces = Vec::new();
    for (_, s) in doc.shaded_all(&crate::Sight::default()) {
        assert_eq!(s.faced.len(), s.lines.len());
        lines.extend(s.lines);
        faces.extend(s.faces);
    }
    (lines, faces)
}

/// The area of every triangle, after checking each vertex normal is a
/// unit vector along its flat triangle's normal or against it.
fn area(items: &[FaceItem], flat: bool) -> f64 {
    let mut sum = 0.0;
    for item in items {
        let f = &item.faces;
        assert_eq!(f.points.len(), f.normals.len());
        for t in &f.triangles {
            let [a, b, c] = t.map(|i| f.points[i as usize]);
            let cross = (b - a).cross(c - a);
            sum += cross.length() / 2.0;
            for &i in t {
                let n = f.normals[i as usize];
                assert!((n.length() - 1.0).abs() < 1e-9, "a unit normal");
                if flat {
                    let along = n.dot(cross) / cross.length();
                    assert!((along.abs() - 1.0).abs() < 1e-9, "along the face");
                }
            }
        }
    }
    sum
}

fn box_solid(center: [f64; 3], dx: f64, dy: f64, dz: f64) -> EntityType {
    let sat = acadrust::entities::acis::primitives::build_box(center, dx, dy, dz);
    EntityType::Solid3D(Solid3D::from_sat(&sat.to_sat_string()))
}

#[test]
fn a_solid_shows_its_faces_and_no_lines() {
    // A box 2 × 4 × 10: 2 (8 + 20 + 40) = 136.
    let doc = engine(vec![box_solid([0.0, 0.0, 5.0], 2.0, 4.0, 10.0)]);
    let (lines, faces) = shaded(&doc);
    assert_eq!(lines, in_space(&doc), "its edges, to pick it by");
    assert_eq!(faces.len(), 1);
    assert!((area(&faces, true) - 136.0).abs() < 1e-9);
    let f = &faces[0].faces;
    let zs: Vec<f64> = f.points.iter().map(|p| p.z()).collect();
    assert_eq!(zs.iter().copied().fold(f64::INFINITY, f64::min), 0.0);
    assert_eq!(zs.iter().copied().fold(f64::NEG_INFINITY, f64::max), 10.0);
    // The same faces again from the cache.
    let again = shaded(&doc).1;
    assert!(Arc::ptr_eq(&faces[0].faces, &again[0].faces));
}

#[test]
fn a_solid_in_a_block_is_shaded_where_its_reference_puts_it() {
    let mut cad = acadrust::CadDocument::new();
    let solid = cad
        .add_entity(box_solid([0.0, 0.0, 5.0], 2.0, 4.0, 10.0))
        .unwrap()
        .value();
    let mut doc = Document::from_engine(cad);
    doc.create_block("CAJA", Point2::ORIGIN, &[solid]).unwrap();
    let placed = doc
        .insert_block("CAJA", Point2::new(100.0, 0.0).unwrap(), 1.0, 0.0)
        .unwrap();
    let shaded = doc.shaded(placed).unwrap();
    assert_eq!(shaded.lines, doc.space_drawing(placed).unwrap());
    assert!(shaded.faced.iter().all(|&f| f), "the solid's edges");
    let faces = shaded.faces;
    let xs: Vec<f64> = faces[0].faces.points.iter().map(|p| p.x()).collect();
    assert!(xs.iter().all(|&x| (99.0..=101.0).contains(&x)), "{xs:?}");
    assert!((area(&faces, true) - 136.0).abs() < 1e-9);
}

#[test]
fn a_round_solid_is_shaded_smoothly() {
    // A sphere of radius 2: 16 π, its normals along the radius.
    let sat = acadrust::entities::acis::primitives::build_sphere([0.0, 0.0, 0.0], 2.0);
    let doc = engine(vec![EntityType::Solid3D(Solid3D::from_sat(
        &sat.to_sat_string(),
    ))]);
    let faces = shaded(&doc).1;
    let got = area(&faces, false);
    assert!((got - 16.0 * PI).abs() / (16.0 * PI) < 5e-3, "{got}");
    let f = &faces[0].faces;
    for (p, n) in f.points.iter().zip(&f.normals) {
        let radial = arq_geometry::Vector3::new(p.x(), p.y(), p.z()).unwrap();
        assert!(n.dot(radial) / radial.length() > 0.999);
    }
}

#[test]
fn a_3dface_is_two_triangles_or_one() {
    // A unit square at z 1, and a triangle (its fourth corner its third).
    let square = Face3D::new(
        v(0.0, 0.0, 1.0),
        v(1.0, 0.0, 1.0),
        v(1.0, 1.0, 1.0),
        v(0.0, 1.0, 1.0),
    );
    let triangle = Face3D::new(
        v(0.0, 0.0, 0.0),
        v(2.0, 0.0, 0.0),
        v(0.0, 2.0, 0.0),
        v(0.0, 2.0, 0.0),
    );
    let faces = shaded(&engine(vec![
        EntityType::Face3D(square),
        EntityType::Face3D(triangle),
    ]))
    .1;
    assert_eq!(faces[0].faces.triangles.len(), 2);
    assert_eq!(faces[1].faces.triangles.len(), 1);
    assert!((area(&faces[..1], true) - 1.0).abs() < 1e-12);
    assert!((area(&faces[1..], true) - 2.0).abs() < 1e-12);
}

#[test]
fn a_2d_solid_with_a_thickness_is_a_capped_prism() {
    // Corners crossed as a SOLID's are: a 2 × 1 rectangle. Thickness 3:
    // caps 2 + 2, walls 3 × 6 = 18, in all 22.
    let solid = Solid::new(
        v(0.0, 0.0, 0.0),
        v(2.0, 0.0, 0.0),
        v(0.0, 1.0, 0.0),
        v(2.0, 1.0, 0.0),
    );
    let flat = shaded(&engine(vec![EntityType::Solid(solid.clone())])).1;
    assert!(
        (area(&flat, true) - 2.0).abs() < 1e-12,
        "the outline uncrossed"
    );
    let thick = shaded(&engine(vec![EntityType::Solid(solid.with_thickness(3.0))])).1;
    assert!((area(&thick, true) - 22.0).abs() < 1e-12);
}

#[test]
fn meshes_show_their_faces() {
    // A polyface: a unit square of two triangles. A polygon mesh: 3 × 2
    // vertices one apart, 2 × 1 quads. A MESH: one quad 2 × 2.
    let mut polyface = PolyfaceMesh::new();
    for (x, y) in [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] {
        polyface.add_vertex_xyz(x, y, 0.0);
    }
    polyface.add_triangle(1, 2, 3);
    polyface.add_triangle(1, -3, 4);
    let mut grid = PolygonMesh::new();
    grid.m_vertex_count = 3;
    grid.n_vertex_count = 2;
    for i in 0..3 {
        for j in 0..2 {
            grid.vertices
                .push(PolygonMeshVertex::at(v(f64::from(i), f64::from(j), 0.0)));
        }
    }
    let mesh = Mesh::from_quads(
        vec![
            v(0.0, 0.0, 0.0),
            v(2.0, 0.0, 0.0),
            v(2.0, 2.0, 0.0),
            v(0.0, 2.0, 0.0),
        ],
        &[(0, 1, 2, 3)],
    );
    let faces = shaded(&engine(vec![
        EntityType::PolyfaceMesh(polyface),
        EntityType::PolygonMesh(grid.clone()),
        EntityType::Mesh(mesh),
    ]))
    .1;
    let areas: Vec<f64> = faces
        .iter()
        .map(|f| area(std::slice::from_ref(f), true))
        .collect();
    assert_eq!(areas, [1.0, 2.0, 4.0]);
    // Closed in M: the last row joins the first, a strip folded back.
    grid.flags |= PolygonMeshFlags::CLOSED_M;
    let closed = shaded(&engine(vec![EntityType::PolygonMesh(grid)])).1;
    assert_eq!(closed[0].faces.triangles.len(), 6);
}

#[test]
fn a_thickness_raises_walls_and_closed_outlines_are_capped() {
    // A line 4 long, 3 up: 12. A line without one: a line, no faces.
    let mut wall = Line::from_points(v(0.0, 0.0, 0.0), v(4.0, 0.0, 0.0));
    wall.thickness = 3.0;
    let plain = Line::from_points(v(0.0, 0.0, 0.0), v(4.0, 0.0, 0.0));
    let doc = engine(vec![EntityType::Line(wall), EntityType::Line(plain)]);
    let all = doc.shaded_all(&crate::Sight::default());
    assert_eq!(all[0].1.faces.len(), 1, "the wall");
    assert!(all[0].1.faced.iter().all(|&f| f));
    assert!(all[1].1.faces.is_empty(), "the plain line has none");
    assert_eq!(all[1].1.faced, [false], "and is drawn");
    assert!((area(&all[0].1.faces, true) - 12.0).abs() < 1e-12);

    // A circle of radius 1 and 2 up: 2 π · 2 + 2 π, flattened.
    let mut circle = Circle::new();
    circle.radius = 1.0;
    circle.thickness = 2.0;
    let faces = shaded(&engine(vec![EntityType::Circle(circle)])).1;
    let got = area(&faces, true);
    assert!((got - 6.0 * PI).abs() / (6.0 * PI) < 2e-3, "{got}");

    // An L, not convex: caps 3 + 3, walls 8 × 1, in all 14.
    let mut l = LwPolyline::new();
    for (x, y) in [
        (0.0, 0.0),
        (2.0, 0.0),
        (2.0, 1.0),
        (1.0, 1.0),
        (1.0, 2.0),
        (0.0, 2.0),
    ] {
        l.add_point_with_bulge(Vector2::new(x, y), 0.0);
    }
    l.is_closed = true;
    l.thickness = 1.0;
    let faces = shaded(&engine(vec![EntityType::LwPolyline(l.clone())])).1;
    assert!((area(&faces, true) - 14.0).abs() < 1e-12);
    // Open, it has walls only: the closing side and the caps go, 8 - 2.
    l.is_closed = false;
    let faces = shaded(&engine(vec![EntityType::LwPolyline(l)])).1;
    assert!((area(&faces, true) - 6.0).abs() < 1e-12);
}

#[test]
fn a_wide_polyline_shows_its_band() {
    // 4 long and 1 wide: 4.
    let mut pl = LwPolyline::new();
    pl.add_point_with_bulge(Vector2::new(0.0, 0.0), 0.0);
    pl.add_point_with_bulge(Vector2::new(4.0, 0.0), 0.0);
    pl.constant_width = 1.0;
    let faces = shaded(&engine(vec![EntityType::LwPolyline(pl)])).1;
    assert!((area(&faces, true) - 4.0).abs() < 1e-12);
}

#[test]
fn in_a_block_only_what_has_faces_hides_its_lines() {
    // A block of a box and a loose line: the box's edges are faced, the
    // line is not.
    let mut cad = acadrust::CadDocument::new();
    let solid = cad
        .add_entity(box_solid([0.0, 0.0, 5.0], 2.0, 4.0, 10.0))
        .unwrap()
        .value();
    let line = cad
        .add_entity(EntityType::Line(Line::from_points(
            v(5.0, 0.0, 0.0),
            v(6.0, 0.0, 0.0),
        )))
        .unwrap()
        .value();
    let mut doc = Document::from_engine(cad);
    doc.create_block("MIXTO", Point2::ORIGIN, &[solid, line])
        .unwrap();
    let placed = doc.insert_block("MIXTO", Point2::ORIGIN, 1.0, 0.0).unwrap();
    let shaded = doc.shaded(placed).unwrap();
    let shown: Vec<&SpaceItem> = shaded
        .lines
        .iter()
        .zip(&shaded.faced)
        .filter(|(_, faced)| !**faced)
        .map(|(line, _)| line)
        .collect();
    assert_eq!(shown.len(), 1, "the loose line");
    assert!(shaded.faced.iter().filter(|&&f| f).count() > 1, "the edges");
    assert_eq!(shaded.faces.len(), 1);
}
