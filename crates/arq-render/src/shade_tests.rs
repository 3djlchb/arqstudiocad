//! Tests of the shaded scene and the CPU's shaded pass (ADR 0057 D4, D5),
//! a submodule of `shade_cpu`.
//!
//! The camera is 100 × 100 pixels, one a unit, on the origin: screen
//! x = wx + 50, y = 50 - wy on the view's plane. The expected light is
//! worked out by hand: from the top, the light runs along
//! (-0.5, 0.5, 1) / √1.5, so a face up is lit 0.3 + 0.7 / √1.5 = 0.8715,
//! white 255 × 0.8715 = 222.

use arq_core::{CadDocument, Document};
use arq_geometry::{Point2, Point3};

use crate::raster::{Image, Style, render};
use crate::scene::Scene;
use crate::shade::{AMBIENT, DIFFUSE};
use crate::{Camera, View};

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
};

fn p3(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn pixel(img: &Image, x: u32, y: u32) -> [u8; 3] {
    let i = ((y * img.width + x) * 4) as usize;
    [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]]
}

fn shaded(doc: &Document, view: View) -> Scene {
    Scene::build_styled(doc, view, true)
}

/// A box 20 × 20 × 10 on the origin, from z 0 up.
fn boxed() -> (CadDocument, arq_core::EntityId) {
    let mut cad = CadDocument::new();
    let (id, _) = cad
        .add_box(p3(-10.0, -10.0, 0.0), p3(10.0, 10.0, 10.0))
        .unwrap();
    (cad, id)
}

#[test]
fn a_face_up_is_lit_from_the_upper_left() {
    let (cad, _) = boxed();
    let scene = shaded(cad.document(), View::Top);
    let img = render(&scene, &Camera::new(100, 100), DARK);
    let up = AMBIENT + DIFFUSE / 1.5_f32.sqrt();
    assert_eq!((255.0 * up).round() as u8, 222);
    assert_eq!(pixel(&img, 50, 50), [222, 222, 222], "the top, filled");
    assert_eq!(pixel(&img, 45, 55), [222, 222, 222]);
    assert_eq!(pixel(&img, 5, 5), DARK.background, "beyond the box");
}

#[test]
fn the_wireframe_is_drawn_as_before() {
    let (cad, _) = boxed();
    let scene = Scene::build_in(cad.document(), View::Top);
    assert!(scene.shade().is_none());
    let img = render(&scene, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 50, 50), DARK.background, "no faces");
}

#[test]
fn seen_from_a_corner_each_face_has_its_own_light() {
    let (cad, _) = boxed();
    let scene = shaded(cad.document(), View::SwIso);
    let mut camera = Camera::new(100, 100);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    // Below the middle the front (−Y) and left (−X) faces meet at the
    // near corner: the left one left of it, the front one right of it.
    let (left, right) = (pixel(&img, 40, 65), pixel(&img, 60, 65));
    let top = pixel(&img, 50, 30);
    for c in [left, right, top] {
        assert_ne!(c, DARK.background, "{left:?} {right:?} {top:?}");
        assert!(c[0] == c[1] && c[1] == c[2], "white stays grey: {c:?}");
    }
    assert!(
        left != right && right != top && top != left,
        "lit differently"
    );
}

#[test]
fn a_line_behind_a_face_is_hidden_and_beside_it_shown() {
    // A line along y = 0.5 at z 0 (screen row 49), under the box's top:
    // from above, hidden where the box covers it, from x -40 to 40.
    let (mut cad, _) = boxed();
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let scene = shaded(cad.document(), View::Top);
    let img = render(&scene, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 50, 49), [222, 222, 222], "under the top");
    assert_eq!(pixel(&img, 20, 49), [255, 255, 255], "beside the box");
    // From below it lies on the box's bottom face: drawn over it. Seen
    // from below, x runs the other way; the row is the same.
    let below = scene.turned(cad.document(), View::Bottom);
    let img = render(&below, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 50, 49), [255, 255, 255], "on the face");
}

#[test]
fn a_shaded_scene_picks_as_ever() {
    let (cad, id) = boxed();
    let scene = shaded(cad.document(), View::Top);
    assert_eq!(scene.pick(p(10.0, 0.0), 0.5), Some(id), "by its edge");
    let turned = scene.turned(cad.document(), View::Front);
    assert!(turned.shaded(), "turning keeps the style");
    assert_eq!(turned.shade().unwrap().faces.len(), 1);
    // To the plan too it only projects what it keeps: an empty drawing
    // given in its place is not read.
    let plan = turned.turned(CadDocument::new().document(), View::Top);
    assert!(plan.shaded() && plan.keeps_space());
    assert_eq!(plan.shade().unwrap().faces.len(), 1);
}

#[test]
fn a_shaded_scene_follows_its_entities() {
    let (mut cad, id) = boxed();
    let mut scene = shaded(cad.document(), View::Top);
    assert!(
        scene.shade().unwrap().lines.is_empty(),
        "its edges are faced"
    );
    let (_, changes) = cad.add_line(p(20.0, 0.0), p(30.0, 0.0)).unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert_eq!(scene.shade().unwrap().lines.len(), 1);
    let changes = cad.delete_entities(&[id]).unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert!(scene.shade().unwrap().faces.is_empty());
    // Back to wireframe and shaded again.
    let wire = scene.styled(cad.document(), false);
    assert!(!wire.shaded() && wire.shade().is_none());
    assert!(wire.styled(cad.document(), true).shaded());
}

#[test]
fn depth_runs_from_near_to_far() {
    let (cad, _) = boxed();
    let scene = shaded(cad.document(), View::Front);
    let shade = scene.shade().unwrap();
    let depths: Vec<f32> = shade.faces[0].vertices.iter().map(|v| v.depth).collect();
    let low = depths.iter().copied().fold(f32::INFINITY, f32::min);
    let high = depths.iter().copied().fold(f32::NEG_INFINITY, f32::max);
    assert_eq!((low, high), (0.0, 1.0));
}

#[test]
fn rounding_without_libm_agrees_with_it() {
    for v in [
        0.0, 0.25, 0.5, 0.999_999, 1.0, 1.000_001, 7.5, 1279.0, 1279.4,
    ] {
        assert_eq!(super::ceil(v), v.ceil() as usize, "ceil {v}");
        assert_eq!(super::floor(v), v.floor() as usize, "floor {v}");
    }
}

/// The pixels a lone triangle paints on a 4 × 4 canvas.
fn painted(corners: [(f64, f64); 3]) -> Vec<(usize, usize)> {
    let canvas = super::Canvas {
        width: 4,
        height: 4,
    };
    let mut pixels = vec![0u8; 4 * 4 * 4];
    let mut depth = vec![f32::INFINITY; 4 * 4];
    let corners = corners.map(|at| (at, 0.5, 1.0));
    canvas.triangle(
        &mut pixels,
        &mut depth,
        &(0..4),
        corners,
        [200, 100, 50],
        255,
    );
    (0..16)
        .filter(|i| depth[*i].is_finite())
        .map(|i| (i % 4, i / 4))
        .collect()
}

#[test]
fn a_triangle_paints_the_pixels_whose_centers_it_covers() {
    // Covering pixel (1, 1)'s center only.
    assert_eq!(painted([(1.2, 1.2), (1.9, 1.3), (1.4, 1.9)]), vec![(1, 1)]);
    // Covering no center at all, as most of a curved solid's do.
    assert!(painted([(1.6, 1.6), (1.9, 1.6), (1.7, 1.9)]).is_empty());
    // Off the canvas, on any side, or with a corner not a number.
    assert!(painted([(-3.0, 1.0), (-1.0, 1.0), (-2.0, 3.0)]).is_empty());
    assert!(painted([(5.0, 1.0), (7.0, 1.0), (6.0, 3.0)]).is_empty());
    assert!(painted([(1.0, 1.0), (f64::NAN, 1.0), (2.0, 3.0)]).is_empty());
    // A large one covers every pixel, its rows stepped across.
    assert_eq!(
        painted([(-10.0, -10.0), (30.0, -10.0), (-10.0, 30.0)]).len(),
        16
    );
    // Half the canvas, below its diagonal: pixel centers on it count.
    let half = painted([(0.0, 0.0), (4.0, 4.0), (0.0, 4.0)]);
    assert_eq!(half.len(), 10, "{half:?}");
    assert!(half.iter().all(|&(x, y)| x <= y), "{half:?}");
}

#[test]
fn a_triangle_in_a_band_paints_only_the_band_s_rows() {
    let canvas = super::Canvas {
        width: 4,
        height: 4,
    };
    // Rows 2 and 3 of a triangle covering the whole canvas.
    let mut pixels = vec![0u8; 2 * 4 * 4];
    let mut depth = vec![f32::INFINITY; 2 * 4];
    let corners = [(-10.0, -10.0), (30.0, -10.0), (-10.0, 30.0)].map(|at| (at, 0.5, 1.0));
    canvas.triangle(
        &mut pixels,
        &mut depth,
        &(2..4),
        corners,
        [200, 100, 50],
        255,
    );
    assert!(depth.iter().all(|d| d.is_finite()), "{depth:?}");
    // A band past the canvas's foot: its rows on the canvas only.
    let mut depth = vec![f32::INFINITY; 4];
    let mut pixels = vec![0u8; 4 * 4];
    canvas.triangle(
        &mut pixels,
        &mut depth,
        &(3..5),
        corners,
        [200, 100, 50],
        255,
    );
    assert!(depth.iter().all(|d| d.is_finite()), "row 3");
}

/// Boxes and spheres in a row, some on a layer at 50 %, and lines across
/// them: faces opaque and translucent, and lines hidden and shown.
fn crowd() -> CadDocument {
    let mut cad = CadDocument::new();
    let glass = cad.create_layer("glass").unwrap().0;
    cad.set_layer_transparency(glass, 50).unwrap();
    for k in 0..6 {
        let x = f64::from(k) * 25.0 - 75.0;
        let (a, _) = cad
            .add_box(p3(x - 10.0, -10.0, 0.0), p3(x + 10.0, 10.0, 10.0))
            .unwrap();
        let (b, _) = cad.add_sphere(p3(x, 0.0, 18.0), 9.0).unwrap();
        if k % 2 == 1 {
            cad.set_entity_layer(&[a, b], glass).unwrap();
        }
        cad.add_line(p(x - 12.0, -12.0), p(x + 12.0, 12.0)).unwrap();
    }
    cad
}

#[test]
fn a_shade_split_into_parts_is_the_same() {
    let cad = crowd();
    let scene = shaded(cad.document(), View::SwIso);
    let whole = format!("{:?}", scene.shade_in_parts(1).unwrap());
    for parts in [2, 3, 7, 64] {
        let split = format!("{:?}", scene.shade_in_parts(parts).unwrap());
        assert!(split == whole, "{parts} parts");
    }
}

#[test]
fn faces_painted_in_bands_are_the_same_image() {
    let cad = crowd();
    let scene = shaded(cad.document(), View::SwIso);
    let shade = scene.shade().unwrap();
    assert!(shade.faces.iter().any(|r| r.vertices.len() > 100));
    let mut camera = Camera::new(160, 97);
    camera.fit(scene.bounds().unwrap());
    let paint = |bands| {
        let mut pixmap = tiny_skia::Pixmap::new(166, 103).unwrap();
        super::paint_in_bands(shade, &camera, DARK, &mut pixmap, 3.0, bands);
        pixmap.data().to_vec()
    };
    let whole = paint(1);
    assert!(whole.chunks(4).any(|px| px[3] == 255), "something painted");
    for bands in [2, 3, 7, 103, 500] {
        assert!(paint(bands) == whole, "{bands} bands");
    }
}
