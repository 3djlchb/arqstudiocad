//! Tests of the colors a sheet shows (a submodule of `sheet_colors`).

use arq_core::Space;
use arq_document::sample_sheets::SampleWindow;

use crate::sheet::tests::{a4, p, sheet};

use super::*;

/// Shows the model from 500 to 1500 by 250 to 750.
fn window(center: (f64, f64)) -> SampleWindow {
    SampleWindow {
        center,
        middle: (1000.0, 500.0),
        shows: 500.0,
        ..SampleWindow::default()
    }
}

#[test]
fn a_sheets_colors_are_counted_by_object() {
    let windows = vec![window((70.0, 25.0)), window((70.0, 75.0))];
    let (mut cad, layout, _) = sheet(windows, |cad| {
        let mut line = |x: f64, color| {
            let ends = (p(x, 400.0), p(x + 10.0, 600.0));
            let (id, _) = cad.add_line(ends.0, ends.1).unwrap();
            cad.set_entity_color(&[id], color).unwrap();
        };
        line(900.0, Color::Index(1));
        line(950.0, Color::Index(1));
        line(1000.0, Color::Index(3));
        line(1050.0, Color::Rgb { r: 1, g: 2, b: 3 });
        // Neither viewport shows it.
        line(5000.0, Color::Index(6));
    });
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    let (id, _) = cad.add_line(p(5.0, 5.0), p(9.0, 9.0)).unwrap();
    cad.set_entity_color(&[id], Color::Index(3)).unwrap();
    let sheet = SheetScene::build(cad.document(), layout, &a4()).unwrap();
    let colors = sheet.colors();
    // Each once, though two viewports show it; 7 are the viewports' edges.
    assert_eq!(colors.indexed.get(&1), Some(&2));
    assert_eq!(colors.indexed.get(&3), Some(&2));
    assert_eq!(colors.indexed.get(&6), None);
    assert_eq!(colors.true_colors, 1);
}
