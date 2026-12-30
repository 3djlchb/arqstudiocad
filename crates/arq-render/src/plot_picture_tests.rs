//! Shaded viewports on paper (a submodule of `plot_picture`).

use arq_document::sample_sheets::SampleWindow;
use arq_geometry::Point3;

use super::*;
use crate::plot::tests::{LOOK, Mark, PLACE, Written};
use crate::sheet::SheetScene;
use crate::sheet::tests::{a4, sheet};

fn p3(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

/// A viewport of 100 by 50 mm with a box in its middle, drawn in `style`.
fn boxed(style: &str, windows: usize) -> Vec<Mark> {
    let window = SampleWindow {
        center: (100.0, 50.0),
        ..SampleWindow::default()
    };
    let (mut cad, layout, _) = sheet(vec![window; windows], |cad| {
        cad.add_box(p3(-10.0, -10.0, 0.0), p3(10.0, 10.0, 10.0))
            .unwrap();
    });
    let ids: Vec<_> = cad
        .document()
        .layout_viewports(layout)
        .unwrap()
        .iter()
        .map(|v| v.id)
        .collect();
    let look = arq_core::ViewportChange {
        visual_style: Some(style.to_owned()),
        ..Default::default()
    };
    cad.change_viewports(&ids, &look).unwrap();
    let sheet = SheetScene::build_to_plot(cad.document(), layout, &a4(), None).unwrap();
    let mut sink = Written::default();
    sheet.plot(&PLACE, &LOOK, &mut sink);
    sink.marks
}

#[test]
fn a_shaded_viewport_is_a_picture_of_three_hundred_dots_an_inch() {
    let marks = boxed("shaded", 1);
    let Mark::Picture(from, to, columns, rows, bare, rgb) = &marks[1] else {
        panic!("no picture")
    };
    let inch = |points: f64| points / 72.0;
    let dots = f64::from(*columns) / inch(to[0] - from[0]);
    assert!((dots - 300.0).abs() < 1e-6, "{dots}");
    // 100 mm are 1181.1 dots: the next whole one.
    assert_eq!((*columns, *rows), (1182, 591));
    assert!((from[0] - 50.0 * POINTS_PER_MM).abs() < 1e-9);
    assert!((to[1] - 75.0 * POINTS_PER_MM).abs() < 1e-9);
    assert!(!bare, "alone, under the paper's own objects");
    assert_eq!(rgb.len(), *columns as usize * *rows as usize * 3);
    let at = |x: usize, y: usize| {
        let i = (y * *columns as usize + x) * 3;
        [rgb[i], rgb[i + 1], rgb[i + 2]]
    };
    assert_eq!(at(5, 5), [255; 3], "the paper");
    assert_ne!(at(591, 295), [255; 3], "the box");
    // It is 20 mm wide: 118 dots to each side of the middle.
    assert_ne!(at(591 - 112, 295), [255; 3]);
    assert_eq!(at(591 - 126, 295), [255; 3]);
}

#[test]
fn one_over_another_leaves_its_background_out() {
    let bare = |marks: Vec<Mark>| {
        let picture = |m: &Mark| match m {
            Mark::Picture(_, _, _, _, bare, _) => Some(*bare),
            _ => None,
        };
        marks.iter().filter_map(picture).collect::<Vec<_>>()
    };
    assert_eq!(bare(boxed("shaded", 2)), [true, true]);
}

#[test]
fn a_picture_in_parts_is_the_whole_one() {
    let onto = Onto {
        middle: (0.0, 0.0),
        at: (100.0, 100.0),
        scale: 1.0,
        seen: [0.0, 0.0, 200.0, 200.0],
        tall: 200.0,
    };
    let scene = crate::raster::hatch_tests::gradients();
    let (camera, _, _) = camera_of(&onto, DOTS);
    let (columns, rows) = camera.size();
    let style = Style {
        background: [255; 3],
        ..Style::default()
    };
    let whole = render(&scene, &camera, style).pixels;
    let half = rows / 2;
    let mut parts = render(&scene, &camera.part(0, 0, columns, half), style).pixels;
    let below = camera.part(0, half, columns, rows - half);
    parts.extend(render(&scene, &below, style).pixels);
    let off = whole
        .iter()
        .zip(&parts)
        .filter(|(a, b)| a.abs_diff(**b) > 3);
    let off = off.count();
    assert!(off < whole.len() / 1000, "{off} of {}", whole.len());
}
