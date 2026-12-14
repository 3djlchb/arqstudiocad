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
};

fn shaded(cad: &CadDocument) -> Scene {
    Scene::build_styled(cad.document(), View::SwIso, true)
}

#[test]
fn the_shader_and_the_cpu_share_the_line_bias() {
    assert_eq!(LINE_DEPTH_BIAS_TEXT.parse::<f32>(), Ok(LINE_DEPTH_BIAS));
    assert!(shader_source().contains("depth - 0.0002"));
}

#[test]
fn faces_carry_their_depth_and_their_lit_color() {
    let mut cad = CadDocument::new();
    let at = |x, y, z| Point3::new(x, y, z).unwrap();
    cad.add_box(at(-1.0, -1.0, 0.0), at(1.0, 1.0, 2.0)).unwrap();
    let scene = shaded(&cad);
    let shade = scene.shade().unwrap();
    let g = ShadedGeometry::build(shade, scene.revision(), DARK);
    // A box: 12 triangles, three corners each.
    assert_eq!(g.faces.len(), 36);
    assert!(g.lines.is_empty() && g.wide.is_empty() && g.translucent.is_empty());
    let run = &shade.faces[0];
    let first = run.faces.triangles[0][0] as usize;
    let v = &run.vertices[first];
    assert_eq!(g.faces[0].along, v.depth);
    let shade_of = (255.0 * v.light).round() as u8;
    assert_eq!(g.faces[0].rgba, [shade_of, shade_of, shade_of, 255]);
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
    let cross: Vec<[f32; 2]> = g.lines[2..].iter().map(|v| v.offset).collect();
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
