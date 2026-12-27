//! Tests of the shaded scene and the CPU's shaded pass (ADR 0057 D4, D5),
//! a submodule of `shade_cpu`.
//!
//! The camera is 100 × 100 pixels, one a unit, on the origin: screen
//! x = wx + 50, y = 50 - wy on the view's plane. The expected light is
//! worked out by hand: from the top, the light runs along
//! (-0.5, 0.5, 1) / √1.5, so a face up is lit 0.3 + 0.7 / √1.5 = 0.8715,
//! white 255 × 0.8715 = 222.

use std::sync::Arc;

use arq_core::{CadDocument, Document};
use arq_geometry::{Point2, Point3};

use crate::raster::{Image, Style, render};
use crate::scene::Scene;
use crate::shade::{AMBIENT, DIFFUSE};
use crate::{Camera, View, VisualStyle};

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};

const LIGHT: Style = Style {
    background: [255, 255, 255],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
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
    // The scene's depths in the near half, the rest headroom for faces
    // pushed back by their slope.
    assert_eq!((low, high), (0.0, crate::shade::DEPTH_SPAN as f32));
}

#[test]
fn a_face_pushed_back_by_its_slope_stays_short_of_the_far_end() {
    // Seen edge-on all but a little, the farthest faces in the scene are
    // pushed back the most: never past the far end, where a GPU drops them.
    let mut cad = CadDocument::new();
    cad.add_sphere(p3(0.0, 0.0, 0.0), 30.0).unwrap();
    let scene = xray(cad.document(), View::Front);
    let mut camera = Camera::new(200, 200);
    camera.fit(scene.bounds().unwrap());
    let shade = scene.shade().unwrap();
    let screen = |v: &crate::shade::Vertex| camera.to_screen(v.at.0, v.at.1);
    let mut most = 0.0_f32;
    for run in &shade.faces {
        for t in &run.faces.triangles {
            let [a, b, c] = t.map(|i| &run.vertices[i as usize]);
            let (pa, pb, pc) = (screen(a), screen(b), screen(c));
            let (u, v) = ((pb.0 - pa.0, pb.1 - pa.1), (pc.0 - pa.0, pc.1 - pa.1));
            let det = u.0 * v.1 - u.1 * v.0;
            if det.abs() < 1e-9 {
                continue;
            }
            let (dzb, dzc) = (f64::from(b.depth - a.depth), f64::from(c.depth - a.depth));
            let slope = ((dzb * v.1 - dzc * u.1) / det)
                .abs()
                .max(((dzc * u.0 - dzb * v.0) / det).abs());
            let pushed =
                (slope as f32 * crate::shade::FACE_SLOPE_BIAS).min(crate::shade::MAX_SLOPE_BIAS);
            most = most.max(a.depth.max(b.depth).max(c.depth) + pushed);
        }
    }
    assert!(most > 0.6, "some face pushed into the headroom: {most}");
    assert!(most < 1.0, "none past the far end: {most}");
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
fn a_face_seen_all_but_edge_on_is_pushed_back_short_of_the_far_end() {
    let canvas = super::Canvas {
        width: 4,
        height: 4,
    };
    // Its top row at the scene's far end, its depth coming nearer by 50
    // ranges a pixel down: pushed back no further than the headroom, so
    // that row is still drawn against a depth cleared to the far end, as
    // the GPU's is.
    let far = crate::shade::DEPTH_SPAN as f32;
    let corners = [
        ((-10.0, 0.5), far, 1.0),
        ((30.0, 0.5), far, 1.0),
        ((-10.0, 40.5), far - 50.0 * 40.0, 1.0),
    ];
    for alpha in [255, 128] {
        let mut pixels = vec![0u8; 4 * 4 * 4];
        let mut depth = vec![1.0_f32; 4 * 4];
        canvas.triangle(
            &mut pixels,
            &mut depth,
            &(0..4),
            corners,
            [200, 100, 50],
            alpha,
        );
        assert!(
            pixels[..16].iter().any(|&c| c > 0),
            "its top row drawn, alpha {alpha}"
        );
    }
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

// Shaded with Edges (ADR 0057 D6).

fn edged(doc: &Document, view: View) -> Scene {
    Scene::build_in_style(doc, view, VisualStyle::ShadedWithEdges)
}

#[test]
fn shaded_with_edges_draws_the_edges_over_the_faces() {
    let (cad, _) = boxed();
    let plain = shaded(cad.document(), View::Top);
    assert!(plain.shade().unwrap().lines.is_empty(), "Shaded: no edges");
    let scene = edged(cad.document(), View::Top);
    let shade = scene.shade().unwrap();
    // The box's 12 edges, its top's four seen from above.
    assert!(!shade.lines.is_empty());
    assert_eq!(shade.faces.len(), plain.shade().unwrap().faces.len());
    let img = render(&scene, &Camera::new(100, 100), DARK);
    let before = render(&plain, &Camera::new(100, 100), DARK);
    assert_eq!(pixel(&img, 50, 50), [222, 222, 222], "the top, filled");
    // The top's left edge, x = -10: drawn in the box's white over its face.
    let edge = (35..45)
        .map(|x| pixel(&img, x, 50))
        .max_by_key(|c| c[0])
        .unwrap();
    // Antialiased, the edge on a pixel's border: brighter than the face.
    assert!(edge[0] > 230, "the edge over the face: {edge:?}");
    let differ = (0..100)
        .flat_map(|y| (0..100).map(move |x| (x, y)))
        .filter(|&(x, y)| pixel(&img, x, y) != pixel(&before, x, y))
        .count();
    assert!(differ > 40, "{differ} pixels the edges changed");
}

#[test]
fn a_hidden_edge_stays_hidden() {
    // From the front the box's back edges lie behind its front face.
    let (cad, _) = boxed();
    let mut camera = Camera::new(100, 100);
    let scene = edged(cad.document(), View::Front);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    let plain = render(&shaded(cad.document(), View::Front), &camera, DARK);
    // The middle of the front face: no edge crosses it, front or back.
    assert_eq!(pixel(&img, 50, 50), pixel(&plain, 50, 50));
}

#[test]
fn the_style_is_kept_as_the_scene_turns_restyles_and_changes() {
    let (mut cad, id) = boxed();
    let doc = cad.document();
    let scene = shaded(doc, View::Top).in_style(doc, VisualStyle::ShadedWithEdges);
    let edged = |s: &Scene| {
        s.visual_style() == VisualStyle::ShadedWithEdges && !s.shade().unwrap().lines.is_empty()
    };
    assert!(edged(&scene));
    let turned = scene.turned(doc, View::SwIso);
    assert!(edged(&turned));
    assert!(edged(&turned.turned(doc, View::Top)));
    // To wireframe and back: built again.
    let wire = scene.styled(doc, false);
    assert!(wire.visual_style() == VisualStyle::Wireframe && wire.shade().is_none());
    assert_eq!(
        scene.styled(doc, true).visual_style(),
        VisualStyle::ShadedWithEdges
    );
    assert_eq!(wire.styled(doc, true).visual_style(), VisualStyle::Shaded);
    let again = wire.in_style(doc, VisualStyle::ShadedWithEdges);
    assert!(edged(&again));
    // An edit, then one that redraws everything (a layer made).
    let mut kept = again.clone();
    let changes = cad
        .move_entities(&[id], arq_geometry::Vector2::new(5.0, 0.0).unwrap())
        .unwrap();
    assert!(kept.update(cad.document(), &changes));
    assert!(edged(&kept));
    let (_, changes) = cad.create_layer("other").unwrap();
    assert!(kept.update(cad.document(), &changes));
    assert!(edged(&kept));
    // Between shaded styles: the shade worked out again, a new revision
    // for the GPU, the faces kept.
    let off = kept.in_style(cad.document(), VisualStyle::Shaded);
    assert!(off.shade().unwrap().lines.is_empty());
    assert_ne!(off.revision(), kept.revision());
    assert_eq!(
        kept.in_style(cad.document(), VisualStyle::ShadedWithEdges)
            .revision(),
        kept.revision(),
        "unchanged"
    );
}

#[test]
fn lines_without_faces_are_drawn_alike_with_or_without_edges() {
    let mut cad = CadDocument::new();
    cad.add_line(p(-20.0, 0.0), p(20.0, 0.0)).unwrap();
    let plain = shaded(cad.document(), View::Top);
    let scene = edged(cad.document(), View::Top);
    assert_eq!(
        format!("{:?}", plain.shade().unwrap().lines),
        format!("{:?}", scene.shade().unwrap().lines)
    );
}

/// The rows in the middle half of a cylinder's height where the edges
/// brighten fewer than `runs` separate stretches of pixels clearly (by
/// over 16, not an antialiased fringe): its visible isolines broken up.
pub(crate) fn rows_missing_isolines(edges: &Image, plain: &Image, runs: usize) -> Vec<u32> {
    let changed = |x: u32, y: u32| pixel(edges, x, y)[0] > pixel(plain, x, y)[0].saturating_add(16);
    let rows: Vec<u32> = (0..plain.height)
        .filter(|&y| (0..plain.width).any(|x| pixel(plain, x, y) != pixel(plain, 0, 0)))
        .collect();
    let (top, bottom) = (rows[0], rows[rows.len() - 1]);
    let quarter = (bottom - top) / 4;
    ((top + 2 * quarter)..(bottom - quarter))
        .filter(|&y| {
            let stretches = (0..plain.width)
                .filter(|&x| changed(x, y) && (x == 0 || !changed(x - 1, y)))
                .count();
            stretches < runs
        })
        .collect()
}

/// A cylinder standing on the origin, 70 across and 150 high.
pub(crate) fn cylinder() -> CadDocument {
    let mut cad = CadDocument::new();
    cad.add_cylinder(p3(0.0, 0.0, 0.0), 70.0, 150.0).unwrap();
    cad
}

#[test]
fn isolines_on_a_face_seen_aslant_stay_whole() {
    // From SwIso a cylinder shows two of its four isolines, one on its
    // side seen at a grazing angle: there its faces change depth fast
    // across a pixel, and only their slope's bias keeps the line over
    // them.
    let cad = cylinder();
    let scene = edged(cad.document(), View::SwIso);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    let plain = render(&shaded(cad.document(), View::SwIso), &camera, DARK);
    let missing = rows_missing_isolines(&img, &plain, 2);
    assert!(
        missing.is_empty(),
        "rows with an isoline broken: {missing:?}"
    );
}

// Hidden (ADR 0057 D6).

fn hidden(doc: &Document, view: View) -> Scene {
    Scene::build_in_style(doc, view, VisualStyle::Hidden)
}

#[test]
fn hidden_faces_take_the_background_and_hide_what_lies_behind() {
    let (mut cad, _) = boxed();
    // A line under the box: hidden where the box covers it from above.
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let scene = hidden(cad.document(), View::Top);
    let shade = scene.shade().unwrap();
    assert!(shade.hidden);
    assert!(shade.faces.iter().all(|f| f.transparency.is_opaque()));
    assert!(
        shade
            .faces
            .iter()
            .flat_map(|f| &f.vertices)
            .all(|v| v.light == 1.0)
    );
    for style in [DARK, LIGHT] {
        let img = render(&scene, &Camera::new(100, 100), style);
        assert_eq!(pixel(&img, 45, 55), style.background, "the top, unlit");
        assert_eq!(
            pixel(&img, 50, 49),
            style.background,
            "the line under it, hidden"
        );
        assert_ne!(pixel(&img, 15, 49), style.background, "the line beside it");
        let edge = (35..45).map(|x| pixel(&img, x, 55)).collect::<Vec<_>>();
        assert!(
            edge.iter().any(|&c| c != style.background),
            "the box's edge: {edge:?}"
        );
    }
}

#[test]
fn a_flat_face_has_no_silhouette_a_curved_one_has() {
    let (cad, _) = boxed();
    let flat = hidden(cad.document(), View::SwIso)
        .shade()
        .unwrap()
        .lines
        .len();
    let edges = edged(cad.document(), View::SwIso)
        .shade()
        .unwrap()
        .lines
        .len();
    assert_eq!(flat, edges, "a box: its edges, no silhouette");
    let mut ball = CadDocument::new();
    ball.add_sphere(p3(0.0, 0.0, 0.0), 30.0).unwrap();
    let round = hidden(ball.document(), View::SwIso)
        .shade()
        .unwrap()
        .lines
        .len();
    let edges = edged(ball.document(), View::SwIso)
        .shade()
        .unwrap()
        .lines
        .len();
    assert!(
        round > edges + 20,
        "a sphere: its silhouette too, {round} > {edges}"
    );
}

#[test]
fn a_sphere_s_silhouette_is_its_outline_from_every_view() {
    let (r, at) = (30.0, p3(5.0, -3.0, 8.0));
    let mut ball = CadDocument::new();
    ball.add_sphere(at, r).unwrap();
    let turned = View::looking([0.3, -0.8, 0.5]).unwrap();
    for view in [View::Top, View::Front, View::SwIso, turned] {
        let edges = edged(ball.document(), view).shade().unwrap().lines.len();
        let scene = hidden(ball.document(), view);
        let silhouettes = &scene.shade().unwrap().lines[edges..];
        assert!(
            silhouettes.len() > 40,
            "{}: {}",
            view.name(),
            silhouettes.len()
        );
        let centre = view.project(at);
        for run in silhouettes {
            for v in &run.points {
                let d = (v.at.0 - centre.0).hypot(v.at.1 - centre.1);
                // The mesh strays a chord of 1/200 of its size from the sphere.
                assert!((d - r).abs() < r / 50.0, "{}: {d} from {r}", view.name());
            }
        }
    }
}

#[test]
fn triangles_meet_by_their_points_across_smooth_edges_only() {
    // A box's 12 triangles meet along 18 edges, but only the diagonal
    // inside each of its 6 faces is smooth: the 12 others are creases.
    let (cad, id) = boxed();
    let drawn = cad.document().shaded(id).unwrap();
    let faces = crate::shade::EntityFaces::new(drawn.faced, drawn.faces);
    let adjacent = faces.adjacent(0);
    assert_eq!(faces.faces[0].faces.triangles.len(), 12);
    assert_eq!(adjacent.len(), 6);
    assert!(
        Arc::ptr_eq(&adjacent, &faces.adjacent(0)),
        "worked out once, kept"
    );
    // A sphere's mesh repeats its points along its seams: by their points
    // its triangles still meet, nearly every edge shared by two.
    let mut ball = CadDocument::new();
    let (id, _) = ball.add_sphere(p3(0.0, 0.0, 0.0), 30.0).unwrap();
    let drawn = ball.document().shaded(id).unwrap();
    let faces = crate::shade::EntityFaces::new(drawn.faced, drawn.faces);
    let mesh = &faces.faces[0].faces;
    let shared = faces.adjacent(0).len();
    let mut seen = std::collections::HashSet::new();
    let by_index = mesh
        .triangles
        .iter()
        .flat_map(|t| (0..3).map(move |k| (t[k].min(t[(k + 1) % 3]), t[k].max(t[(k + 1) % 3]))))
        .filter(|e| !seen.insert(*e))
        .count();
    assert!(
        shared > by_index,
        "{shared} by their points, {by_index} by index"
    );
    let edges = 3 * mesh.triangles.len() / 2;
    assert!(shared * 100 > edges * 99, "{shared} of {edges}");
}

#[test]
fn isolines_and_silhouettes_stay_whole_in_hidden() {
    // From SwIso a hidden cylinder shows, across its middle, its two
    // silhouettes and its two isolines seen: four lines in each row.
    let cad = cylinder();
    let scene = hidden(cad.document(), View::SwIso);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    let missing = rows_missing_lines(&img, DARK.background, 4);
    assert!(missing.is_empty(), "rows with a line broken: {missing:?}");
}

/// The rows from half to three quarters down what `img` draws over
/// `background` (below a cylinder's top, seen from above) where fewer than
/// `runs` separate stretches of pixels are clearly lit (by over 64): lines
/// broken up.
pub(crate) fn rows_missing_lines(img: &Image, background: [u8; 3], runs: usize) -> Vec<u32> {
    let lit = |x: u32, y: u32| pixel(img, x, y)[0] > background[0].saturating_add(64);
    let rows: Vec<u32> = (0..img.height)
        .filter(|&y| (0..img.width).any(|x| lit(x, y)))
        .collect();
    let (top, bottom) = (rows[0], rows[rows.len() - 1]);
    let quarter = (bottom - top) / 4;
    ((top + 2 * quarter)..(bottom - quarter))
        .filter(|&y| {
            (0..img.width)
                .filter(|&x| lit(x, y) && (x == 0 || !lit(x - 1, y)))
                .count()
                < runs
        })
        .collect()
}

#[test]
fn hidden_faces_are_opaque_on_a_translucent_layer() {
    // AutoCAD's Hidden draws no face see-through: a box on a layer 50 %
    // transparent still hides the line under it.
    let (mut cad, id) = boxed();
    let (glass, _) = cad.create_layer("glass").unwrap();
    cad.set_layer_transparency(glass, 50).unwrap();
    cad.set_entity_layer(&[id], glass).unwrap();
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let shaded = shaded(cad.document(), View::Top);
    assert!(
        shaded
            .shade()
            .unwrap()
            .faces
            .iter()
            .all(|f| !f.transparency.is_opaque())
    );
    let scene = hidden(cad.document(), View::Top);
    let img = render(&scene, &Camera::new(100, 100), DARK);
    assert_eq!(
        pixel(&img, 50, 49),
        DARK.background,
        "the line under it, hidden"
    );
    assert_eq!(pixel(&img, 45, 55), DARK.background, "the top, opaque");
}

#[test]
fn a_sliver_faces_as_its_normals_say_a_triangle_as_its_plane() {
    let point = |x, y, z| arq_geometry::Point3::new(x, y, z).unwrap();
    let normal = |x, y, z| arq_geometry::Vector3::new(x, y, z).unwrap();
    // Its corners all but in a line: its plane, round-off, points up; its
    // normals, the surface's, say it faces away.
    let sliver = arq_core::Faces {
        points: vec![
            point(0.0, 0.0, 0.0),
            point(1.0, 0.0, 0.0),
            point(2.0, 1e-7, 0.0),
        ],
        normals: vec![normal(0.0, -1.0, 0.0); 3],
        triangles: vec![[0, 1, 2]],
    };
    let toward = [0.0, 1.0, 1.0];
    assert!(!crate::shade::faces_toward(&sliver, &[0, 1, 2], toward));
    // A true triangle, as thin as a mesh's get, faces as its plane does,
    // turned to its normals' side, where the normals alone say otherwise.
    let thin = arq_core::Faces {
        points: vec![
            point(0.0, 0.0, 0.0),
            point(1.0, 0.0, 0.0),
            point(2.0, 0.02, 0.0),
        ],
        normals: vec![normal(0.0, 0.9, 0.1); 3],
        triangles: vec![[0, 1, 2]],
    };
    let toward = [0.0, -1.0, 0.05];
    assert!(crate::shade::faces_toward(&thin, &[0, 1, 2], toward));
}

#[test]
fn a_silhouette_is_drawn_just_out_of_its_outline() {
    // Its own faces, edge-on at the outline, could hide it however a
    // rasterizer rounds: it is drawn outside, on either renderer.
    let (r, at) = (30.0, p3(0.0, 0.0, 0.0));
    let mut ball = CadDocument::new();
    ball.add_sphere(at, r).unwrap();
    let edges = edged(ball.document(), View::Front)
        .shade()
        .unwrap()
        .lines
        .len();
    let scene = hidden(ball.document(), View::Front);
    let shade = scene.shade().unwrap();
    for run in &shade.lines[edges..] {
        let (x, y) = run.outward.expect("a silhouette's side away");
        let [a, b] = [&run.points[0], &run.points[1]];
        let middle = ((a.at.0 + b.at.0) / 2.0, (a.at.1 + b.at.1) / 2.0);
        assert!(
            x * middle.0 + y * middle.1 > 0.0,
            "out of the sphere: {middle:?}"
        );
        assert!(((x * x + y * y) - 1.0).abs() < 1e-9);
    }
    assert!(shade.lines[..edges].iter().all(|run| run.outward.is_none()));
    let mut camera = Camera::new(200, 200);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    let lit = outline_lit(&img, &camera, View::Front.project(at), r, DARK.background);
    assert!(
        lit > 0.9,
        "lit a pixel out of the outline at {:.0} % of it",
        lit * 100.0
    );
}

/// The share of the circle a pixel out of the outline of radius `r` around
/// `centre` (in the view) where `img` is clearly lit, by over 64.
pub(crate) fn outline_lit(
    img: &Image,
    camera: &Camera,
    centre: (f64, f64),
    r: f64,
    background: [u8; 3],
) -> f64 {
    let (cx, cy) = camera.to_screen(centre.0, centre.1);
    let radius = r * camera.scale() + 1.0;
    let turns = 360;
    let lit = (0..turns)
        .filter(|k| {
            let angle = f64::from(*k) * std::f64::consts::TAU / f64::from(turns);
            let (x, y) = (cx + radius * angle.cos(), cy + radius * angle.sin());
            pixel(img, x as u32, y as u32)[0] > background[0].saturating_add(64)
        })
        .count();
    lit as f64 / f64::from(turns)
}

#[test]
fn silhouettes_do_not_hang_on_the_last_bits_of_a_seam() {
    // Another system's sine and cosine work a seam's copies of a point
    // out a few last bits off otherwise: moved so here, each copy its own
    // way, a sphere's mesh still turns only at its outline.
    let (r, at) = (30.0, p3(5.0, -3.0, 8.0));
    let mut ball = CadDocument::new();
    let (id, _) = ball.add_sphere(at, r).unwrap();
    let drawn = ball.document().shaded(id).unwrap();
    let mut mesh = (*drawn.faces[0].faces).clone();
    let nudge = |v: f64, k: usize| {
        v + v.abs() * f64::EPSILON * (k % 7) as f64 - 3.0 * f64::EPSILON * v.abs()
    };
    mesh.points = mesh
        .points
        .iter()
        .enumerate()
        .map(|(i, p)| p3(nudge(p.x(), i), nudge(p.y(), i / 7), nudge(p.z(), i / 49)))
        .collect();
    let adjacent = crate::shade::adjacency(&mesh);
    let shared = adjacent.len();
    assert!(
        shared * 100 > 3 * mesh.triangles.len() / 2 * 99,
        "{shared} edges shared"
    );
    for toward in [
        [0.0, 0.0, 1.0],
        [0.0, -1.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.3, -0.8, 0.5],
    ] {
        let n = toward.iter().map(|c| c * c).sum::<f64>().sqrt();
        let unit = toward.map(|c| c / n);
        let edges = crate::shade::silhouette_edges(&mesh, &adjacent, toward);
        assert!(edges.len() > 100, "{toward:?}: {}", edges.len());
        for &[a, b, _, _] in &edges {
            for i in [a, b] {
                let p = mesh.points[i as usize];
                let w = [p.x() - at.x(), p.y() - at.y(), p.z() - at.z()];
                let along = w[0] * unit[0] + w[1] * unit[1] + w[2] * unit[2];
                let across = (w.iter().map(|c| c * c).sum::<f64>() - along * along).sqrt();
                assert!(
                    (across - r).abs() < r / 50.0,
                    "{toward:?}: {across} from {r}"
                );
            }
        }
    }
}

// X-Ray (ADR 0057, delivery 4).

fn xray(doc: &Document, view: View) -> Scene {
    Scene::build_in_style(doc, view, VisualStyle::XRay)
}

#[test]
fn xray_faces_are_lit_and_at_least_half_see_through() {
    let mut cad = CadDocument::new();
    let at = |x: f64| (p3(x, -10.0, 0.0), p3(x + 20.0, 10.0, 10.0));
    let mut layer = |name: &str, percent: u8, x: f64| {
        let (corner, far) = at(x);
        let (id, _) = cad.add_box(corner, far).unwrap();
        if percent > 0 {
            let (layer, _) = cad.create_layer(name).unwrap();
            cad.set_layer_transparency(layer, percent).unwrap();
            cad.set_entity_layer(&[id], layer).unwrap();
        }
    };
    layer("solid", 0, 0.0);
    layer("faint", 20, 40.0);
    layer("glass", 80, 80.0);
    let scene = xray(cad.document(), View::SwIso);
    let shade = scene.shade().unwrap();
    assert!(!shade.hidden);
    let mut kept: Vec<u8> = shade
        .faces
        .iter()
        .map(|f| f.transparency.percent())
        .collect();
    kept.sort_unstable();
    kept.dedup();
    assert_eq!(kept, [50, 80], "50 % at least, 80 % kept");
    let lights: Vec<f32> = shade
        .faces
        .iter()
        .flat_map(|f| &f.vertices)
        .map(|v| v.light)
        .collect();
    assert!(
        lights.iter().any(|l| *l < 0.99),
        "lit, not flat: {:?}",
        &lights[..4]
    );
    assert!(!shade.lines.is_empty(), "the edges drawn");
    // Shaded keeps the objects' own.
    let plain = shaded(cad.document(), View::SwIso);
    let mut own: Vec<u8> = plain
        .shade()
        .unwrap()
        .faces
        .iter()
        .map(|f| f.transparency.percent())
        .collect();
    own.sort_unstable();
    own.dedup();
    assert_eq!(own, [0, 20, 80]);
}

/// The row of `img` where the column `x` is brightest: a line across it.
fn brightest_row(img: &Image, x: u32) -> u32 {
    (0..img.height)
        .max_by_key(|&y| pixel(img, x, y)[0])
        .unwrap()
}

#[test]
fn a_line_behind_a_face_is_seen_through_it_veiled_one_in_front_is_not() {
    // A line on the box's bottom: from above, the top lies between; from
    // below, nothing does.
    let (mut cad, id) = boxed();
    cad.add_line(p(-40.0, 0.5), p(40.0, 0.5)).unwrap();
    let camera = Camera::new(100, 100);
    let img = render(&xray(cad.document(), View::Top), &camera, DARK);
    let y = brightest_row(&img, 15);
    let (beside, under, face) = (
        pixel(&img, 15, y)[0],
        pixel(&img, 50, y)[0],
        pixel(&img, 50, y + 4)[0],
    );
    assert!(under < beside, "veiled by the top: {under} < {beside}");
    assert!(
        under > face + 30,
        "seen through it: {under} over the face's {face}"
    );
    for scene in [xray(cad.document(), View::Bottom), {
        // On a translucent layer, Shaded alike: a line in front of a
        // translucent face is not veiled by it.
        let (glass, _) = cad.create_layer("glass").unwrap();
        cad.set_layer_transparency(glass, 50).unwrap();
        cad.set_entity_layer(&[id], glass).unwrap();
        shaded(cad.document(), View::Bottom)
    }] {
        let img = render(&scene, &camera, DARK);
        let y = brightest_row(&img, 15);
        let (beside, on) = (pixel(&img, 15, y), pixel(&img, 50, y));
        assert_eq!(on, beside, "in front of the faces, as beside them");
    }
}

#[test]
fn edges_on_a_curved_face_stay_unveiled_in_xray() {
    // A cylinder's front isolines lie on faces seen aslant: pushed back by
    // their slope, the faces neither break nor veil them.
    let cad = cylinder();
    let scene = xray(cad.document(), View::SwIso);
    let mut camera = Camera::new(240, 240);
    camera.fit(scene.bounds().unwrap());
    let img = render(&scene, &camera, DARK);
    // Each row's brightest pixel, the front isoline's, near white: a face
    // veiling it would halve it toward its own gray (120 or so).
    for y in 90..150 {
        let most = (0..img.width).map(|x| pixel(&img, x, y)[0]).max().unwrap();
        assert!(most > 200, "row {y}: {most}");
    }
}

#[test]
fn a_line_across_the_whole_view_is_drawn_from_edge_to_edge() {
    // Found on a sheet (ADR 0072): one that left the canvas was drawn
    // shifted, or not at all.
    let at = |x, y| arq_geometry::Point2::new(x, y).unwrap();
    for (from, to) in [
        ((-1000.0, -300.0), (1000.0, 300.0)),
        ((-300.0, -1000.0), (300.0, 1000.0)),
        ((1000.0, -300.0), (-1000.0, 300.0)),
        ((-1000.0, 0.0), (1000.0, 0.0)),
    ] {
        let mut cad = arq_core::CadDocument::new();
        cad.add_line(at(from.0, from.1), at(to.0, to.1)).unwrap();
        let scene = Scene::build_in_style(cad.document(), View::Top, crate::VisualStyle::Hidden);
        let camera = Camera::at((0.0, 0.0), 1.0, 100, 100);
        let image = render(&scene, &camera, DARK);
        for part in [-0.95, -0.5, 0.0, 0.5, 0.95] {
            // As far along it as the view reaches.
            let reach = 50.0 / f64::max(f64::abs(to.0), f64::abs(to.1));
            let (x, y) = camera.to_screen(to.0 * reach * part, to.1 * reach * part);
            let lit = (-1..=1).any(|dy: i32| {
                (-1..=1).any(|dx: i32| {
                    let (x, y) = (x as i32 + dx, y as i32 + dy);
                    let inside = (0..100).contains(&x) && (0..100).contains(&y);
                    let i = ((y.max(0) * 100 + x.max(0)) * 4) as usize;
                    inside && image.pixels[i] > 120
                })
            });
            assert!(lit, "{from:?} to {to:?}, at {part}");
        }
    }
}
