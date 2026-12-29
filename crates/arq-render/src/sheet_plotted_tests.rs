//! Tests of a sheet seen as it will be plotted (a submodule of `sheet`,
//! ADR 0074 D4).

use arq_core::{Color, EntityId, Space, ViewportChange};
use arq_document::sample_sheets::SampleWindow;

use super::tests::{DESK, a4, camera, p, painted, pixel, sheet};
use super::*;

const RED: [u8; 3] = [255, 0, 0];
const BLACK: [u8; 3] = [0; 3];
/// Where the two lines are on the sheet, in the middle of a row of pixels.
const MIDDLE: f64 = 50.25;
const ABOVE: f64 = 65.25;

/// Red is plotted black and a millimetre wide.
fn table() -> Option<Arc<PlotStyleTable>> {
    let mut table = PlotStyleTable::plain();
    table.set_color(1, Some(BLACK));
    table.set_width(1, Some(100));
    Some(Arc::new(table))
}

/// A sheet with a viewport at 1:10 that shows a red line in its middle and
/// one in true red above.
fn red() -> (arq_core::CadDocument, LayoutId, SheetScene) {
    let window = SampleWindow {
        center: (70.0, 50.0),
        middle: (1000.0, 500.0),
        shows: 500.0,
        ..SampleWindow::default()
    };
    let (cad, layout, sheet) = sheet(vec![window], |cad| {
        let (index, _) = cad.add_line(p(0.0, 502.5), p(5000.0, 502.5)).unwrap();
        let (own, _) = cad.add_line(p(0.0, 652.5), p(5000.0, 652.5)).unwrap();
        cad.set_entity_color(&[index], Color::Index(1)).unwrap();
        let [r, g, b] = RED;
        cad.set_entity_color(&[own], Color::Rgb { r, g, b })
            .unwrap();
    });
    (cad, layout, sheet)
}

/// What is drawn at the sheet's point and a pixel above and below it: the
/// farthest from white.
fn at(sheet: &SheetScene, x: f64, y: f64) -> [u8; 3] {
    let image = painted(sheet);
    let (px, py) = camera().to_screen(x, y);
    (-1..=1)
        .map(|d| pixel(&image, px as u32, (py.floor() as i32 + d) as u32))
        .min_by_key(|c| c.iter().map(|c| u32::from(*c)).sum::<u32>())
        .unwrap()
}

#[test]
fn index_colors_are_seen_as_their_table_plots_them_and_true_colors_stay() {
    let (cad, layout, mut sheet) = red();
    assert_eq!(
        (at(&sheet, 70.0, MIDDLE), at(&sheet, 70.0, ABOVE)),
        (RED, RED)
    );
    assert!(sheet.set_plot_styles(cad.document(), table()));
    assert!(!sheet.set_plot_styles(cad.document(), table()), "the same");
    assert_eq!(
        (at(&sheet, 70.0, MIDDLE), at(&sheet, 70.0, ABOVE)),
        (BLACK, RED)
    );
    // As one built so.
    let built = SheetScene::build_plotted(cad.document(), layout, &a4(), table()).unwrap();
    assert_eq!(painted(&built), painted(&sheet));
    assert!(sheet.set_plot_styles(cad.document(), None));
    assert_eq!(at(&sheet, 70.0, MIDDLE), RED);
}

#[test]
fn a_tables_widths_are_drawn_where_lineweights_are() {
    let (cad, layout, _) = red();
    let sheet = SheetScene::build_plotted(cad.document(), layout, &a4(), table()).unwrap();
    let shown = Style {
        lineweights: Some(LineweightDisplay::default()),
        ..Style::default()
    };
    let near = Camera::at((70.0, MIDDLE), 10.0, 420, 220);
    let image = render_sheet(&sheet.frame(&near, shown, &DESK, Vec::new(), 1.0));
    let column: Vec<_> = (0..220).map(|y| pixel(&image, 210, y)).collect();
    let black = column.iter().filter(|c| **c == BLACK).count();
    assert!(
        (9..=11).contains(&black),
        "a millimetre is ten pixels: {black}"
    );
}

#[test]
fn what_changes_is_drawn_with_the_table_too() {
    let (mut cad, layout, _) = red();
    let mut sheet = SheetScene::build_plotted(cad.document(), layout, &a4(), table()).unwrap();
    let ids: Vec<EntityId> = cad.document().entities().iter().map(|e| e.id()).collect();
    let changes = cad.set_entity_color(&ids[1..], Color::Index(1)).unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert_eq!(at(&sheet, 70.0, ABOVE), BLACK);
    // A layer's change draws everything again; the table stays.
    let (_, changes) = cad.create_layer("Otra").unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert_eq!(at(&sheet, 70.0, MIDDLE), BLACK);
    // The table and the change at once.
    let changes = cad.show_plot_styles(layout, false).unwrap();
    assert!(sheet.update_plotted(cad.document(), &changes, &a4(), None));
    assert!(sheet.plot_styles().is_none());
    assert_eq!(
        (at(&sheet, 70.0, MIDDLE), at(&sheet, 70.0, ABOVE)),
        (RED, RED)
    );
    assert!(sheet.update_plotted(cad.document(), &CadChangeSet::default(), &a4(), table()));
    assert_eq!(at(&sheet, 70.0, MIDDLE), BLACK);
}

#[test]
fn lit_faces_keep_their_colors_and_hidden_lines_take_the_tables() {
    let (mut cad, layout, _) = red();
    let window = cad.document().layout_viewports(layout).unwrap()[0].id;
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    for (style, expected) in [("shaded", RED), ("hidden", BLACK), ("2dwireframe", BLACK)] {
        let change = ViewportChange {
            visual_style: Some(style.to_owned()),
            ..ViewportChange::default()
        };
        cad.change_viewports(&[window], &change).unwrap();
        let sheet = SheetScene::build_plotted(cad.document(), layout, &a4(), table()).unwrap();
        assert_eq!(at(&sheet, 70.0, MIDDLE), expected, "{style}");
        assert_eq!(at(&sheet, 70.0, ABOVE), RED, "{style}: a true color");
    }
}
