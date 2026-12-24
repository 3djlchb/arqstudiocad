use super::*;
use crate::raster::hatch_tests::{glass, lines_under_a_line, too_fine, wide_dashes};
use crate::raster::transparency_tests::{DARK, WIDE, camera};

fn built(scene: &Scene, camera: &Camera, style: Style) -> (Retained, RetainedPatterns) {
    let retained = Retained::build(scene, camera, style).unwrap();
    let patterns = RetainedPatterns::build(scene, &retained, 7, camera, style).unwrap();
    (retained, patterns)
}

#[test]
fn strokes_are_apart_from_the_drawings() {
    let (retained, kept) = built(&lines_under_a_line(), &camera(), DARK);
    // Nine lines; the red one is the drawing's.
    assert_eq!(kept.strokes.lines.len(), 18);
    assert_eq!(retained.vertices.len(), 2);
    assert!(kept.tones.is_empty() && kept.wide.is_empty());
    let (_, kept) = built(&too_fine(), &camera(), DARK);
    // Two triangles for each of the tones, and what is not one.
    assert_eq!(kept.tones.len(), 6);
    let (_, kept) = built(&wide_dashes(), &camera(), WIDE);
    assert!(!kept.wide.is_empty() && kept.strokes.lines.is_empty());
}

#[test]
fn they_serve_their_region_at_their_level() {
    let (_, kept) = built(&lines_under_a_line(), &camera(), DARK);
    let mut near = camera();
    near.pan(40.0, -40.0);
    assert!(kept.serves(7, &near));
    assert!(!kept.serves(8, &near), "another drawing");
    near.pan(20.0, 0.0);
    assert!(!kept.serves(7, &near), "past its region");
    let mut closer = camera();
    closer.zoom_at(50.0, 50.0, 1.3);
    assert!(kept.serves(7, &closer));
    closer.zoom_at(50.0, 50.0, 1.2);
    assert!(!kept.serves(7, &closer), "another level");
}

#[test]
fn each_blends_in_a_run_of_its_own() {
    let (retained, kept) = built(&glass(), &camera(), DARK);
    let mut keys: Vec<_> = kept.strokes.lines.iter().map(|v| v.key).collect();
    keys.dedup();
    assert_eq!(keys.len(), 1, "a grid's lines cross in one run");
    let used = retained.triangles.iter().map(|v| v.key);
    assert!(used.into_iter().all(|key| key != keys[0]));
}

#[test]
fn past_the_most_strokes_only_the_view_is_kept() {
    let (scene, camera) = (lines_under_a_line(), camera());
    let retained = Retained::build(&scene, &camera, DARK).unwrap();
    let view = camera.visible().unwrap();
    let within = |most| RetainedPatterns::within(view, most, &scene, &retained, 7, &camera, DARK);
    assert!(within(8).is_none());
    assert!(within(9).unwrap().serves(7, &camera));
}
