//! Tests of how annotation scales are drawn (ADR 0073 D5, D8, D9), on the
//! CPU and on the GPU (a submodule of `scene`).

use arq_core::{CadDocument, Transparency};
use arq_document::Document;
use arq_document::sample_sheets::SampleWindow;

use super::*;
use crate::camera::Camera;
use crate::gpu::tests::{assert_same, one_at_a_time, renderer};
use crate::overlay::Overlay;
use crate::raster::{Image, Style, render};
use crate::sheet::tests::{a4, p};
use crate::sheet::{Desk, SheetScene, render_sheet};

/// Three texts: at 1:10 and 1:20, at 1:20 alone, and one of no scale.
fn notes() -> (Document, [EntityId; 3]) {
    let mut doc = Document::new();
    doc.sample_scales(&[10.0, 20.0, 50.0]);
    let both = doc.sample_note("BOTH", 5.0, &[(10.0, (0.0, 0.0)), (20.0, (0.0, 300.0))]);
    let one = doc.sample_note("ONE", 5.0, &[(20.0, (0.0, -300.0))]);
    let mut cad = CadDocument::from_document(doc);
    let (line, _) = cad.add_line(p(-100.0, -50.0), p(600.0, -50.0)).unwrap();
    (cad.document().snapshot(), [both, one, line])
}

fn dimmed(scene: &Scene, id: EntityId) -> bool {
    let entry = scene.entries().iter().find(|e| e.id == id).unwrap();
    entry.style.transparency.is_dimmed()
}

/// The lightest the ink of what is drawn over white gets.
fn darkest(image: &Image) -> u8 {
    image.pixels.chunks(4).map(|c| c[0]).min().unwrap()
}

fn on_white(transparency: bool) -> Style {
    Style {
        background: [255, 255, 255],
        transparency,
        ..Style::default()
    }
}

#[test]
fn the_model_dims_what_lacks_its_scale_even_with_transparency_off() {
    let (mut doc, [both, one, line]) = notes();
    doc.set_current_annotation_scale("1:10").unwrap();
    let scene = Scene::build(&doc);
    assert_eq!(
        [both, one, line].map(|id| dimmed(&scene, id)),
        [false, true, false]
    );
    let camera = Camera::at((250.0, -250.0), 0.5, 400, 80);
    for transparency in [true, false] {
        let image = render(&scene, &camera, on_white(transparency));
        // A third of the ink: neither gone nor as the others.
        let ink = darkest(&image);
        assert!((150..190).contains(&ink), "{transparency}: {ink}");
    }
    assert!(scene.translucent(false) && scene.translucent(true));
    // At its own scale nothing is dimmed, and nothing is drawn translucent.
    doc.set_current_annotation_scale("1:20").unwrap();
    let scene = Scene::build(&doc);
    assert!(!dimmed(&scene, one) && !scene.translucent(true));
}

#[test]
fn a_scene_is_made_again_only_when_another_scale_changes_it() {
    let (mut doc, [_, one, _]) = notes();
    doc.set_current_annotation_scale("1:10").unwrap();
    let mut scene = Scene::build(&doc);
    let made = scene.revision();
    assert!(!scene.look(&doc, doc.model_sight()));
    doc.set_all_annotations_visible(false);
    assert!(scene.look(&doc, doc.model_sight()));
    assert!(scene.items(one).unwrap().is_empty());
    assert_ne!(scene.revision(), made);

    // Nothing annotative, and linetypes that do not follow: as it was.
    let mut plain = Document::new();
    plain.set_linetypes_follow_scale(false);
    let mut scene = Scene::build(&plain);
    let made = scene.revision();
    plain.set_current_annotation_scale("1:50").unwrap();
    assert!(!scene.look(&plain, plain.model_sight()));
    assert_eq!(scene.revision(), made);
    assert_eq!(*scene.sight(), plain.model_sight());
}

#[test]
fn the_dashes_of_the_model_are_as_long_as_its_scale_says() {
    let mut doc = Document::new();
    let line = {
        let mut cad = CadDocument::from_document(doc);
        let (line, _) = cad.add_line(p(0.0, 0.0), p(1000.0, 0.0)).unwrap();
        doc = cad.document().snapshot();
        line
    };
    let long = |doc: &Document| {
        let scene = Scene::build(doc);
        let entry = scene.entries().iter().find(|e| e.id == line).unwrap();
        entry.style.scale
    };
    assert_eq!(long(&doc), 1.0);
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(long(&doc), 50.0);
    doc.set_linetypes_follow_scale(false);
    assert_eq!(long(&doc), 1.0);
}

/// Two viewports of the same model, at 1:10 and at 1:20.
fn on_a_sheet(doc: &mut Document) -> SheetScene {
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    for (x, shows) in [(50.0, 800.0), (150.0, 1600.0)] {
        doc.sample_window(
            layout,
            SampleWindow {
                center: (x, 50.0),
                size: (90.0, 80.0),
                middle: (200.0, 100.0),
                shows,
                ..SampleWindow::default()
            },
        );
    }
    SheetScene::build(doc, layout, &a4()).unwrap()
}

#[test]
fn each_viewport_draws_the_annotations_of_its_scale_and_no_other() {
    let (mut doc, [both, one, line]) = notes();
    let sheet = on_a_sheet(&mut doc);
    let ids: Vec<u64> = sheet.windows().iter().map(|w| w.viewport.id).collect();
    let [ten, twenty] = [ids[0], ids[1]].map(|id| sheet.scene_of(id).unwrap());
    assert!(ten.items(one).unwrap().is_empty());
    assert!(!twenty.items(one).unwrap().is_empty());
    let high = |scene: &Scene| {
        let items = scene.items(both).unwrap();
        items[0].shape.bounds()
    };
    let (small, large) = (high(ten), high(twenty));
    assert!((large.height() / small.height() - 2.0).abs() < 1e-9);
    assert!((large.min().y() - small.min().y() - 300.0).abs() < 30.0);
    assert_eq!(ten.items(line), twenty.items(line));
    assert!(!ten.translucent(true) && !twenty.translucent(true));

    // Where nothing is annotative they are one scene, whatever their scale.
    let mut plain = Document::new();
    plain.sample_scales(&[10.0, 20.0]);
    assert_eq!(on_a_sheet(&mut plain).scene_count(), 1);
}

#[test]
fn the_gpu_draws_annotations_as_the_cpu_does() {
    let _gpu = one_at_a_time();
    let (mut doc, _) = notes();
    doc.set_current_annotation_scale("1:10").unwrap();
    let scene = Scene::build(&doc);
    let shaded = Scene::build_styled(&doc, View::Top, true);
    let sheet = on_a_sheet(&mut doc);
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        let camera = Camera::at((250.0, 0.0), 0.5, 420, 420);
        for (name, scene) in [("plan", &scene), ("shaded", &shaded)] {
            if scene.shaded() && !gpu.shades() {
                continue;
            }
            for transparency in [true, false] {
                let style = on_white(transparency);
                let cpu = render(scene, &camera, style);
                let drawn = gpu
                    .render(scene, &camera, style, &Overlay::default())
                    .unwrap();
                let case = format!("{name}, transparency {transparency}, antialias {antialias}");
                let lit = assert_same(&cpu, &drawn, style, &[], &case);
                assert!(lit > 300, "{case}: {lit}");
            }
        }
        if !gpu.shades() {
            continue;
        }
        let desk = Desk {
            background: [255; 3],
            paper: [255; 3],
            shown: false,
            margins: false,
        };
        let camera = Camera::at((100.0, 50.0), 4.0, 820, 420);
        let frame = sheet.frame(&camera, on_white(true), &desk, Vec::new(), 1.0);
        let cpu = render_sheet(&frame);
        let drawn = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
        let lit = assert_same(&cpu, &drawn, frame.paper.style, &[], "a sheet");
        assert!(lit > 300, "{lit}");
    }
}

#[test]
fn dimmed_is_a_third_of_what_it_would_be() {
    let half = Transparency::from_percent(50);
    assert!((half.dimmed().opacity() - 0.175).abs() < 1e-12);
    assert_eq!(half.dimmed().seen(false), Transparency::OPAQUE.dimmed());
    assert_eq!(half.seen(false), Transparency::OPAQUE);
    assert!(!Transparency::OPAQUE.dimmed().is_opaque());
}
