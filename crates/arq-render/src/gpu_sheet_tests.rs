//! Tests of a layout's sheet on the GPU (a submodule of the GPU renderer's
//! `sheet`): it must be what the CPU paints (ADR 0072 D10).

use std::sync::Arc;

use arq_core::{CadDocument, LayoutId, PlotStyleTable};
use arq_document::Document;
use arq_document::sample_sheets::SampleWindow;

use super::super::tests::{assert_same, one_at_a_time, renderer};
use super::*;
use crate::camera::Camera;
use crate::lineweights::LineweightDisplay;
use crate::raster::Style;
use crate::sheet::tests::{DESK, a4, camera, p, pixel};
use crate::sheet::{Desk, SheetScene, render_sheet};

/// Everything over the paper's own color, so what is drawn is told from it.
const ALL_PAPER: Desk = Desk {
    shown: false,
    margins: false,
    ..DESK
};

/// A sheet with a rectangle at 1:10, a circle at 1:20 with translucent
/// things, a turned one and one that hides what is behind.
fn sheet() -> SheetScene {
    let (cad, layout) = drawing();
    SheetScene::build(cad.document(), layout, &a4()).unwrap()
}

/// What [`sheet`] is of.
fn drawing() -> (CadDocument, LayoutId) {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let circle = doc.sample_circle_on(layout, (150.0, 70.0), 22.0);
    let model = SampleWindow {
        middle: (0.0, 0.0),
        ..SampleWindow::default()
    };
    for window in [
        SampleWindow {
            center: (45.0, 70.0),
            size: (80.0, 45.0),
            shows: 450.0,
            ..model.clone()
        },
        SampleWindow {
            center: (150.0, 70.0),
            size: (60.0, 50.0),
            shows: 1000.0,
            boundary: Some(circle),
            ..model.clone()
        },
        SampleWindow {
            center: (45.0, 22.0),
            size: (80.0, 40.0),
            shows: 600.0,
            twist: 0.5,
            ..model.clone()
        },
        SampleWindow {
            center: (150.0, 22.0),
            size: (80.0, 40.0),
            shows: 600.0,
            direction: [1.0, -1.0, 1.0],
            hidden: true,
            ..model
        },
    ] {
        doc.sample_window(layout, window);
    }
    doc.sample_line_on(layout, (5.0, 5.0), (195.0, 95.0));
    let mut cad = CadDocument::from_document(doc);
    let (a, _) = cad.add_line(p(-1000.0, -300.0), p(1000.0, 300.0)).unwrap();
    let (b, _) = cad.add_circle(p(0.0, 0.0), 150.0).unwrap();
    let (c, _) = cad.add_line(p(-1000.0, 20.0), p(1000.0, 20.0)).unwrap();
    cad.set_entity_lineweight(&[a, b], "1.00 mm").unwrap();
    let (glass, _) = cad.create_layer("Vidrio").unwrap();
    cad.set_layer_transparency(glass, 50).unwrap();
    cad.set_entity_layer(&[c], glass).unwrap();
    (cad, layout)
}

fn shown(lineweights: bool) -> Style {
    Style {
        lineweights: lineweights.then(LineweightDisplay::default),
        ..Style::default()
    }
}

#[test]
fn the_gpu_draws_a_sheet_as_the_cpu_does() {
    let _gpu = one_at_a_time();
    let sheet = sheet();
    for antialias in [false, true] {
        let Some(mut gpu) = renderer(antialias) else {
            return;
        };
        if !gpu.shades() {
            return;
        }
        for (case, lineweights, scale) in [("thin", false, 2.0), ("as wide as on paper", true, 6.0)]
        {
            let camera = Camera::at((100.0, 50.0), scale, 420, 220);
            let frame = sheet.frame(&camera, shown(lineweights), &ALL_PAPER, Vec::new(), 1.0);
            let cpu = render_sheet(&frame);
            let drawn = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
            let case = format!("{case}, antialias {antialias}");
            let lit = assert_same(&cpu, &drawn, frame.paper.style, &[[0, 0, 0]], &case);
            assert!(lit > 1000, "{case}: {lit}");
        }
        // The desk: the same colors.
        let frame = sheet.frame(&camera(), shown(false), &DESK, Vec::new(), 1.0);
        let cpu = render_sheet(&frame);
        let drawn = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
        for at in [(2, 2), (200, 212), (420 - 5, 100), (205, 15)] {
            let (a, b) = (pixel(&cpu, at.0, at.1), pixel(&drawn, at.0, at.1));
            let near = (0..3).all(|c| a[c].abs_diff(b[c]) <= 2);
            assert!(near, "{at:?}: {a:?} and {b:?}");
        }
    }
}

#[test]
fn the_gpu_draws_a_plot_style_table_as_the_cpu_does() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    if !gpu.shades() {
        return;
    }
    let (doc, layout) = drawing();
    let mut table = PlotStyleTable::plain();
    table.set_color(7, Some([200, 0, 0]));
    table.set_width(7, Some(70));
    let table = Some(Arc::new(table));
    let sheet = SheetScene::build_plotted(doc.document(), layout, &a4(), table).unwrap();
    let camera = Camera::at((100.0, 50.0), 6.0, 420, 220);
    let frame = sheet.frame(&camera, shown(true), &ALL_PAPER, Vec::new(), 1.0);
    let cpu = render_sheet(&frame);
    let drawn = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
    let lit = assert_same(&cpu, &drawn, frame.paper.style, &[[200, 0, 0]], "plotted");
    assert!(lit > 1000, "{lit}");
}

#[test]
fn a_viewport_that_is_no_rectangle_is_cut_out_on_the_gpu() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    if !gpu.shades() {
        return;
    }
    let sheet = sheet();
    let frame = sheet.frame(&camera(), shown(false), &ALL_PAPER, Vec::new(), 1.0);
    let drawn = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
    // The level line of its middle: seen in the circle, cut beyond it. Half
    // transparent, on the paper: grey.
    let at = |x: f64| {
        let (px, py) = camera().to_screen(x, 71.0);
        let near = (-1..=1).map(|d| pixel(&drawn, px as u32, (py as i32 + d) as u32));
        near.map(|c| c[0]).min().unwrap()
    };
    let inside = at(135.0);
    assert!(
        (120..=135).contains(&inside),
        "blended over paper: {inside}"
    );
    assert_eq!(at(124.0), 255, "in its rectangle, out of its circle");
}

#[test]
fn panning_and_zooming_a_sheet_build_nothing_again() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    if !gpu.shades() {
        return;
    }
    let sheet = sheet();
    let mut camera = Camera::at((100.0, 50.0), 7.5, 420, 220);
    let draw = |gpu: &mut GpuRenderer, camera: &Camera| {
        let frame = sheet.frame(camera, shown(true), &DESK, Vec::new(), 1.0);
        gpu.render_sheet(&frame, &Overlay::default()).unwrap();
        gpu.builds()
    };
    let built = draw(&mut gpu, &camera);
    assert!(built >= 4, "each viewport and the paper: {built}");
    camera.pan(15.0, -10.0);
    camera.zoom_at(200.0, 100.0, 1.05);
    // Wider strokes too, without being built again.
    assert_eq!(draw(&mut gpu, &camera), built);
    let frame = sheet.frame(&camera, shown(true), &ALL_PAPER, Vec::new(), 1.0);
    camera.zoom_at(200.0, 100.0, 1.6);
    let near = sheet.frame(&camera, shown(true), &ALL_PAPER, Vec::new(), 1.0);
    let widest = |frame: &SheetFrame<'_>, gpu: &mut GpuRenderer| {
        let image = gpu.render_sheet(frame, &Overlay::default()).unwrap();
        let pixels = image.pixels.as_chunks::<4>().0;
        pixels.iter().filter(|px| px[0] < 60).count()
    };
    let (before, after) = (widest(&frame, &mut gpu), widest(&near, &mut gpu));
    assert!(after > before, "{before} dark pixels, then {after}");
    let cpu = render_sheet(&near);
    let drawn = gpu.render_sheet(&near, &Overlay::default()).unwrap();
    assert_same(&cpu, &drawn, near.paper.style, &[], "after zooming");
}

#[test]
fn viewports_drawn_together_are_as_each_alone() {
    let _gpu = one_at_a_time();
    let Some(mut gpu) = renderer(false) else {
        return;
    };
    let sheet = crate::sheet::tests::side_by_side();
    let frame = sheet.frame(&camera(), shown(false), &ALL_PAPER, Vec::new(), 1.0);
    let all = gpu.render_sheet(&frame, &Overlay::default()).unwrap();
    // The seventh is over two of them.
    let mut apart = frame.clone();
    let (seventh, others) = apart.windows.split_last().unwrap();
    let (seventh, others) = (seventh.clone(), others.to_vec());
    let of = |l: &SheetLayer<'_>| (l.at, l.camera.size());
    let inside = |((left, top), (width, height)): ((u32, u32), (u32, u32)), x: u32, y: u32| {
        (left..left + width).contains(&x) && (top..top + height).contains(&y)
    };
    let mut inked = 0;
    for layer in others {
        let place = of(&layer);
        apart.windows = vec![layer];
        let alone = gpu.render_sheet(&apart, &Overlay::default()).unwrap();
        let ((left, top), (width, height)) = place;
        for y in top..top + height {
            for x in left..left + width {
                if inside(of(&seventh), x, y) {
                    continue;
                }
                let (one, together) = (pixel(&alone, x, y), pixel(&all, x, y));
                assert_eq!(one, together, "({x}, {y})");
                inked += usize::from(together[0] < 128);
            }
        }
    }
    assert!(inked > 1000, "{inked}");
}
