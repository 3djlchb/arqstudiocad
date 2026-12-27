//! Tests of the shaded geometry the GPU draws (a submodule of
//! `gpu_shade`), without a GPU.

use arq_core::CadDocument;
use arq_geometry::{Point2, Point3};

use super::*;
use crate::View;
use crate::scene::Scene;
use crate::shade::LINE_DEPTH_BIAS;

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};

fn shaded(cad: &CadDocument) -> Scene {
    Scene::build_styled(cad.document(), View::SwIso, true)
}

#[test]
fn the_shader_and_the_cpu_share_the_line_bias() {
    assert_eq!(LINE_DEPTH_BIAS_TEXT.parse::<f32>(), Ok(LINE_DEPTH_BIAS));
    assert!(shader_source().contains("depth - 0.0001"));
}

#[test]
fn faces_carry_their_depth_and_their_lit_color() {
    let mut cad = CadDocument::new();
    let at = |x, y, z| Point3::new(x, y, z).unwrap();
    cad.add_box(at(-1.0, -1.0, 0.0), at(1.0, 1.0, 2.0)).unwrap();
    let scene = shaded(&cad);
    let shade = scene.shade().unwrap();
    let g = ShadedGeometry::build(shade, scene.revision(), DARK);
    // A box: 12 triangles, three corners each, by index into its vertices,
    // each written once.
    let run = &shade.faces[0];
    assert_eq!(g.indices.len(), 36);
    assert_eq!(g.opaque, 36);
    assert_eq!(g.vertex_count(), run.vertices.len());
    assert!(g.lines.is_empty() && g.wide.is_empty());
    let first = run.faces.triangles[0][0];
    assert_eq!(g.indices[0], first);
    let v = &run.vertices[first as usize];
    let drawn = g.vertex(first as usize);
    assert_eq!(drawn.along, v.depth);
    let shade_of = (255.0 * v.light).round() as u8;
    assert_eq!(drawn.rgba, [shade_of, shade_of, shade_of, 255]);
    assert_eq!(drawn.offset, [0.0, 0.0]);
    assert!(g.serves(scene.revision(), DARK));
    assert!(!g.serves(scene.revision() + 1, DARK));
}

#[test]
fn lines_points_and_lineweights() {
    let mut cad = CadDocument::new();
    let p = |x, y| Point2::new(x, y).unwrap();
    cad.add_line(p(0.0, 0.0), p(4.0, 0.0)).unwrap();
    let scene = shaded(&cad);
    let mut shade = scene.shade().unwrap().clone();
    // A point, a polyline of one point: a cross of two short segments.
    let mut point = shade.lines[0].clone();
    point.points.truncate(1);
    shade.lines.push(point);
    let g = ShadedGeometry::build(&shade, scene.revision(), DARK);
    assert_eq!(g.lines.len(), 2 + 4);
    let cross: Vec<[f32; 2]> = (g.lines.start as usize + 2..g.lines.end as usize)
        .map(|i| g.vertex(i).offset)
        .collect();
    let d = POINT_PX as f32;
    assert_eq!(cross, [[-d, 0.0], [d, 0.0], [0.0, -d], [0.0, d]]);
    // Shown wide: the line as two triangles.
    let (layer, _) = cad.create_layer("thick").unwrap();
    cad.set_layer_lineweight(layer, "2.11 mm").unwrap();
    let all: Vec<_> = cad
        .document()
        .drawing_all()
        .iter()
        .map(|(id, _)| *id)
        .collect();
    cad.set_entity_layer(&all, layer).unwrap();
    let scene = shaded(&cad);
    let wide = Style {
        lineweights: Some(crate::LineweightDisplay::default()),
        ..DARK
    };
    let g = ShadedGeometry::build(scene.shade().unwrap(), scene.revision(), wide);
    assert_eq!(g.wide.len(), 6);
    assert!(g.lines.is_empty());
}

#[test]
fn an_orbit_keeps_the_indices_and_new_faces_make_them_again() {
    let mut cad = CadDocument::new();
    let at = |x, y, z| Point3::new(x, y, z).unwrap();
    cad.add_box(at(-1.0, -1.0, 0.0), at(1.0, 1.0, 2.0)).unwrap();
    let scene = shaded(&cad);
    let mut g = ShadedGeometry::build(scene.shade().unwrap(), scene.revision(), DARK);
    let indices = g.indices.clone();
    let before = g.vertex(0);
    // Turned: every vertex moves, the triangles stay.
    let turned = scene.turned(cad.document(), View::NeIso);
    assert!(!g.rebuild(turned.shade().unwrap(), turned.revision(), DARK));
    assert_eq!(g.indices, indices);
    assert_ne!(g.vertex(0), before);
    // As built afresh, but for the memory.
    let fresh = ShadedGeometry::build(turned.shade().unwrap(), turned.revision(), DARK);
    assert_eq!(g.vertices, fresh.vertices);
    assert_eq!(g.indices, fresh.indices);
    // A second box: new faces, new indices, its vertices after the first's.
    cad.add_box(at(3.0, -1.0, 0.0), at(5.0, 1.0, 2.0)).unwrap();
    let two = shaded(&cad);
    assert!(g.rebuild(two.shade().unwrap(), two.revision(), DARK));
    assert_eq!(g.indices.len(), 72);
    let first = two.shade().unwrap().faces[0].vertices.len() as u32;
    assert!(g.indices[36..].iter().all(|&i| i >= first));
}

#[test]
fn translucent_faces_are_indexed_after_the_opaque_ones() {
    let mut cad = CadDocument::new();
    let at = |x, y, z| Point3::new(x, y, z).unwrap();
    let (glass, _) = cad.create_layer("glass").unwrap();
    cad.set_layer_transparency(glass, 50).unwrap();
    let (front, _) = cad.add_box(at(-1.0, -1.0, 0.0), at(1.0, 1.0, 2.0)).unwrap();
    cad.set_entity_layer(&[front], glass).unwrap();
    cad.add_box(at(3.0, -1.0, 0.0), at(5.0, 1.0, 2.0)).unwrap();
    let scene = shaded(&cad);
    let shade = scene.shade().unwrap();
    let g = ShadedGeometry::build(shade, scene.revision(), DARK);
    assert_eq!((g.opaque, g.indices.len()), (36, 72));
    // The glass box is the first run: its vertices first, drawn last.
    let glass_vertices = shade.faces[0].vertices.len() as u32;
    assert!(g.indices[..36].iter().all(|&i| i >= glass_vertices));
    assert!(g.indices[36..].iter().all(|&i| i < glass_vertices));
    assert_eq!(g.vertex(0).rgba[3], 128);
    // Without transparency shown, all of them opaque.
    let opaque = Style {
        transparency: false,
        ..DARK
    };
    let g = ShadedGeometry::build(shade, scene.revision(), opaque);
    assert_eq!(g.opaque, 72);
}

#[test]
fn with_edges_a_box_gives_lines_over_its_faces() {
    let mut cad = CadDocument::new();
    let at = |x, y, z| Point3::new(x, y, z).unwrap();
    cad.add_box(at(-1.0, -1.0, 0.0), at(1.0, 1.0, 2.0)).unwrap();
    let scene = Scene::build_in_style(
        cad.document(),
        View::SwIso,
        crate::VisualStyle::ShadedWithEdges,
    );
    let g = ShadedGeometry::build(scene.shade().unwrap(), scene.revision(), DARK);
    assert_eq!(g.indices.len(), 36, "the same faces");
    assert!(!g.lines.is_empty(), "and the edges");
}
