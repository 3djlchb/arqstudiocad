//! Tests of a layout's sheet, painted on the CPU (a submodule of `sheet`).

use std::f64::consts::FRAC_PI_2;

use arq_core::{CadDocument, Space};
use arq_document::sample_sheets::SampleWindow;

use super::*;

pub(crate) const DESK: Desk = Desk {
    background: [90, 90, 90],
    paper: [255, 255, 255],
    shown: true,
    margins: true,
};
const DESK_COLOR: [u8; 3] = [90, 90, 90];
const PAPER: [u8; 3] = [255, 255, 255];

pub(crate) fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A page for the layouts that have none.
pub(crate) fn a4() -> Page {
    Document::new().layouts().remove(0).page
}

/// A sheet of 200 by 100 mm and the drawing it is of, `windows` on it and
/// `draw` in its model.
pub(crate) fn sheet(
    windows: Vec<SampleWindow>,
    draw: impl FnOnce(&mut CadDocument),
) -> (CadDocument, LayoutId, SheetScene) {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    for window in windows {
        doc.sample_window(layout, window);
    }
    let mut cad = CadDocument::from_document(doc);
    draw(&mut cad);
    let sheet = SheetScene::build(cad.document(), layout, &a4()).expect("a layout");
    (cad, layout, sheet)
}

/// Two pixels a millimetre, the paper from (10, 10) to (410, 210).
pub(crate) fn camera() -> Camera {
    Camera::at((100.0, 50.0), 2.0, 420, 220)
}

pub(crate) fn painted(sheet: &SheetScene) -> Image {
    render_sheet(&sheet.frame(&camera(), Style::default(), &DESK, Vec::new(), 1.0))
}

pub(crate) fn pixel(image: &Image, x: u32, y: u32) -> [u8; 3] {
    let i = ((y * image.width + x) * 4) as usize;
    [image.pixels[i], image.pixels[i + 1], image.pixels[i + 2]]
}

/// Whether something is drawn in ink, half a pixel of it at least, within a
/// pixel of the sheet's point.
fn inked(image: &Image, x: f64, y: f64) -> bool {
    let (px, py) = camera().to_screen(x, y);
    (-1..=1).any(|dy| {
        (-1..=1).any(|dx| {
            let at = |v: f64, d: i32| (v.floor() as i32 + d).max(0) as u32;
            pixel(image, at(px, dx), at(py, dy))
                .iter()
                .all(|c| *c < 140)
        })
    })
}

/// A viewport from (20, 25) to (120, 75), at 1:10.
fn at_one_to_ten() -> SampleWindow {
    SampleWindow {
        center: (70.0, 50.0),
        middle: (1000.0, 500.0),
        shows: 500.0,
        ..SampleWindow::default()
    }
}

/// A line across the middle of what [`at_one_to_ten`] shows, and beyond.
fn long_line(cad: &mut CadDocument) {
    cad.add_line(p(0.0, 500.0), p(5000.0, 500.0)).unwrap();
}

#[test]
fn the_paper_lies_on_the_desk_with_its_shadow() {
    let (_, _, sheet) = sheet(Vec::new(), |_| ());
    let image = painted(&sheet);
    assert_eq!(pixel(&image, 2, 2), DESK_COLOR);
    assert_eq!(pixel(&image, 200, 100), PAPER);
    let shadow = pixel(&image, 200, 212);
    assert!(shadow[0] < DESK_COLOR[0], "{shadow:?}");
    let mut page = sheet.page().clone();
    page.margins = [10.0, 10.0, 10.0, 10.0];
    let marked = SheetScene {
        page,
        ..sheet.clone()
    };
    let image = painted(&marked);
    // The printable area's edge, dashed: at 10 mm, two pixels each.
    let row: Vec<_> = (30..390).map(|x| pixel(&image, x, 190) != PAPER).collect();
    let on = row.iter().filter(|on| **on).count();
    assert!((180..260).contains(&on), "dashes of 6 with gaps of 4: {on}");
    let plain = Desk {
        shown: false,
        margins: false,
        ..DESK
    };
    let frame = marked.frame(&camera(), Style::default(), &plain, Vec::new(), 1.0);
    let image = render_sheet(&frame);
    assert!(
        image
            .pixels
            .as_chunks::<4>()
            .0
            .iter()
            .all(|px| px[..3] == PAPER),
        "nothing but the paper's color"
    );
}

#[test]
fn a_viewport_shows_the_model_at_its_scale_and_no_farther_than_its_edge() {
    let (cad, _, sheet) = sheet(vec![at_one_to_ten()], |cad| {
        long_line(cad);
        cad.add_circle(p(1000.0, 500.0), 200.0).unwrap();
    });
    let image = painted(&sheet);
    assert!(inked(&image, 40.0, 50.0) && inked(&image, 110.0, 50.0));
    assert!(!inked(&image, 15.0, 50.0), "past its left edge");
    assert!(!inked(&image, 130.0, 50.0), "past its right edge");
    // 200 units are 20 mm.
    assert!(inked(&image, 70.0, 70.0) && inked(&image, 90.0, 50.0));
    assert!(!inked(&image, 70.0, 66.0));
    // Its own edge, drawn on the paper.
    assert!(inked(&image, 20.0, 30.0) && inked(&image, 60.0, 75.0));
    let window = &sheet.windows()[0];
    assert!(window.shows() && window.holds(p(70.0, 50.0)) && !window.holds(p(10.0, 10.0)));
    // What is under a pixel of the sheet is found through its camera.
    let own = window.camera(&camera());
    let (x, y) = camera().to_screen(90.0, 50.0);
    let (u, v) = own.to_world(x, y);
    assert!((u - 1200.0).abs() < 1e-6 && (v - 500.0).abs() < 1e-6);
    let scene = sheet.scene_of(window.viewport.id).unwrap();
    assert!(scene.pick(p(u, v), 5.0).is_some());
    drop(cad);
}

#[test]
fn a_viewport_turned_off_or_in_perspective_shows_nothing() {
    let off = SampleWindow {
        on: false,
        ..at_one_to_ten()
    };
    let (_, _, sheet) = sheet(vec![off], long_line);
    assert_eq!((sheet.windows().len(), sheet.scene_count()), (1, 0));
    let image = painted(&sheet);
    assert!(!inked(&image, 70.0, 50.0));
    assert!(inked(&image, 20.0, 30.0), "only its edge");
}

#[test]
fn a_viewport_is_clipped_to_its_shape() {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let circle = doc.sample_circle_on(layout, (70.0, 50.0), 20.0);
    doc.sample_window(
        layout,
        SampleWindow {
            boundary: Some(circle),
            ..at_one_to_ten()
        },
    );
    let mut cad = CadDocument::from_document(doc);
    long_line(&mut cad);
    let sheet = SheetScene::build(cad.document(), layout, &a4()).unwrap();
    let image = painted(&sheet);
    assert!(inked(&image, 60.0, 50.0) && inked(&image, 85.0, 50.0));
    assert!(!inked(&image, 40.0, 50.0) && !inked(&image, 100.0, 50.0));
    assert!(inked(&image, 70.0, 70.0), "the circle itself");
    assert!(!inked(&image, 20.0, 30.0), "no rectangle");
    let window = &sheet.windows()[0];
    assert!(window.holds(p(60.0, 50.0)) && !window.holds(p(40.0, 50.0)));
}

#[test]
fn a_layer_frozen_in_one_viewport_is_seen_in_the_others() {
    let mut doc = Document::new();
    let layer = doc.create_layer("Muebles").unwrap();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let half = |x| SampleWindow {
        center: (x, 50.0),
        size: (50.0, 50.0),
        ..at_one_to_ten()
    };
    doc.sample_window(
        layout,
        SampleWindow {
            frozen: vec![layer],
            ..half(50.0)
        },
    );
    doc.sample_window(layout, half(150.0));
    doc.sample_window(layout, half(100.0));
    let mut cad = CadDocument::from_document(doc);
    cad.set_current_layer(layer).unwrap();
    long_line(&mut cad);
    let sheet = SheetScene::build(cad.document(), layout, &a4()).unwrap();
    assert_eq!(sheet.scene_count(), 2, "those alike share theirs");
    let image = painted(&sheet);
    assert!(!inked(&image, 50.0, 50.0) && inked(&image, 150.0, 50.0));
}

#[test]
fn a_viewport_turned_shows_the_plan_turned() {
    let turned = SampleWindow {
        middle: (0.0, 1000.0),
        twist: FRAC_PI_2,
        ..at_one_to_ten()
    };
    let (_, _, sheet) = sheet(vec![turned], |cad| {
        cad.add_line(p(0.0, 0.0), p(5000.0, 0.0)).unwrap();
    });
    let image = painted(&sheet);
    assert!(
        inked(&image, 70.0, 40.0) && inked(&image, 70.0, 70.0),
        "upright"
    );
    assert!(!inked(&image, 50.0, 50.0));
}

#[test]
fn what_changes_is_drawn_where_it_is_and_only_there() {
    let (mut cad, layout, mut sheet) = sheet(vec![at_one_to_ten(), at_one_to_ten()], |_| ());
    let before = sheet.paper().shape_count();
    let (id, changes) = cad.add_line(p(0.0, 500.0), p(5000.0, 500.0)).unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert_eq!(sheet.paper().shape_count(), before, "not on the paper");
    let window = sheet.windows()[0].viewport.id;
    assert!(sheet.scene_of(window).unwrap().items(id).is_some());
    assert_eq!(sheet.scene_count(), 1);
    assert!(inked(&painted(&sheet), 70.0, 50.0));
    let changes = cad.delete_entities(&[id]).unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert!(!inked(&painted(&sheet), 70.0, 50.0));
    assert!(!sheet.update(cad.document(), &CadChangeSet::default(), &a4()));
    assert_eq!(sheet.layout(), layout);
    // A layer's color changes what every scene shows.
    long_line(&mut cad);
    let (_, changes) = cad.create_layer("Otra").unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert!(inked(&painted(&sheet), 70.0, 50.0));
}

#[test]
fn linetypes_are_as_long_on_the_paper_when_the_layout_says_so() {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    doc.sample_window(layout, at_one_to_ten());
    let factor = |doc: &Document| {
        let sheet = SheetScene::build(doc, layout, &a4()).unwrap();
        let frame = sheet.frame(&camera(), Style::default(), &DESK, Vec::new(), 1.0);
        (
            frame.windows[0].style.linetypes,
            frame.paper.style.linetypes,
        )
    };
    doc.sample_paper_linetypes(layout, true);
    assert_eq!(factor(&doc), (10.0, 1.0), "ten times those at 1:1");
    doc.sample_paper_linetypes(layout, false);
    assert_eq!(factor(&doc), (1.0, 1.0));
}

#[test]
fn lineweights_are_as_wide_as_on_the_paper() {
    let (_, _, sheet) = sheet(vec![at_one_to_ten()], long_line);
    let shown = Style {
        lineweights: Some(LineweightDisplay::default()),
        ..Style::default()
    };
    let width = |scale: f64| {
        let camera = Camera::at((100.0, 50.0), scale, 420, 220);
        let frame = sheet.frame(&camera, shown, &DESK, Vec::new(), 1.0);
        let millimetre = arq_core::Lineweight::Hundredths(100);
        let of = |style: Style| style.lineweights.unwrap().pixels(millimetre);
        assert_eq!(of(frame.windows[0].style), of(frame.paper.style));
        of(frame.paper.style)
    };
    assert_eq!(width(2.0), 2);
    assert_eq!(width(20.0), 20, "a millimetre, twenty pixels");
    let hidden = sheet.frame(&camera(), Style::default(), &DESK, Vec::new(), 1.0);
    assert_eq!(hidden.paper.style.lineweights, None);
}

#[test]
fn a_layout_without_paper_is_shown_on_the_one_given() {
    let doc = Document::new();
    let layout = doc.layouts()[0].id;
    let given = Page {
        size: Some((297.0, 210.0)),
        margins: [5.0, 6.0, 7.0, 8.0],
        ..a4()
    };
    let sheet = SheetScene::build(&doc, layout, &given).unwrap();
    let paper = sheet.page().paper.expect("the one given");
    assert_eq!(
        (paper.min(), paper.max()),
        (p(-5.0, -6.0), p(292.0, 204.0)),
        "in millimetres"
    );
    assert_eq!(sheet.bounds(), Some(paper));
    assert!(SheetScene::build(&doc, 999_999, &given).is_none());
    assert_eq!(doc.layout(layout).unwrap().page.paper, None, "not written");
}

#[test]
fn a_viewport_partly_out_of_sight_shows_its_part() {
    let (_, _, sheet) = sheet(vec![at_one_to_ten()], |cad| {
        cad.add_circle(p(1000.0, 500.0), 200.0).unwrap();
    });
    let whole = painted(&sheet);
    // The same sheet, 100 pixels to the left and 60 up.
    let mut moved = camera();
    moved.pan(-100.0, -60.0);
    let part = render_sheet(&sheet.frame(&moved, Style::default(), &DESK, Vec::new(), 1.0));
    for y in 0..150 {
        for x in 0..310 {
            let (a, b) = (pixel(&whole, x + 100, y + 60), pixel(&part, x, y));
            assert!(
                (0..3).all(|c| a[c].abs_diff(b[c]) <= 2),
                "({x}, {y}): {a:?} and {b:?}"
            );
        }
    }
    let mut away = camera();
    away.pan(2000.0, 0.0);
    let frame = sheet.frame(&away, Style::default(), &DESK, Vec::new(), 1.0);
    assert_eq!(frame.window_count(), 0);
}

#[test]
fn a_viewport_zoomed_shows_what_its_camera_showed() {
    for twist in [0.0, FRAC_PI_2] {
        let window = SampleWindow {
            twist,
            ..at_one_to_ten()
        };
        let (mut cad, layout, scene) = sheet(vec![window], |_| {});
        let (id, desk) = (scene.windows()[0].viewport.id, camera());
        let mut eye = scene.windows()[0].camera(&desk);
        eye.zoom_at(90.0, 70.0, 2.5);
        eye.pan(13.0, -7.0);
        let (center, height) = scene.windows()[0].view_as(&desk, &eye);
        cad.see_through(id, center, height).unwrap();
        let after = SheetScene::build(cad.document(), layout, &a4()).unwrap();
        let now = after.windows()[0].camera(&desk);
        for pixel in [(0.0, 0.0), (90.0, 70.0), (400.0, 200.0)] {
            let (a, b) = (
                eye.to_world(pixel.0, pixel.1),
                now.to_world(pixel.0, pixel.1),
            );
            assert!(
                (a.0 - b.0).abs() < 1e-9 && (a.1 - b.1).abs() < 1e-9,
                "turned {twist}: {a:?} {b:?}"
            );
        }
    }
}

#[test]
fn a_viewport_shows_all_of_the_model() {
    let (mut cad, layout, scene) = sheet(vec![at_one_to_ten()], |cad| {
        cad.add_line(p(1000.0, 1000.0), p(5000.0, 1200.0)).unwrap();
    });
    let window = &scene.windows()[0];
    let (id, bounds) = (
        window.viewport.id,
        scene
            .scene_of(window.viewport.id)
            .unwrap()
            .bounds()
            .unwrap(),
    );
    let (center, height) = window.view_of_all(&camera(), bounds);
    cad.see_through(id, center, height).unwrap();
    let after = SheetScene::build(cad.document(), layout, &a4()).unwrap();
    let window = &after.windows()[0];
    let eye = window.camera(&camera());
    let place = window.edge(&camera()).remove(0);
    let ((left, top), (right, bottom)) = (place[0], place[2]);
    let (a, b) = (eye.to_screen(1000.0, 1000.0), eye.to_screen(5000.0, 1200.0));
    assert!(left <= a.0 && b.0 <= right && top <= b.1 && a.1 <= bottom);
    assert!((b.0 - a.0) > 0.8 * (right - left), "as large as it fits");
}

#[test]
fn moving_a_viewports_view_leaves_what_the_card_keeps_of_the_model() {
    let (mut cad, layout, mut sheet) = sheet(vec![at_one_to_ten()], long_line);
    let shown = sheet.windows()[0].viewport.id;
    let model = |sheet: &SheetScene| sheet.scene_of(shown).unwrap().revision();
    let paper = |sheet: &SheetScene| sheet.paper().revision();
    let before = (model(&sheet), paper(&sheet));
    cad.bring_to_front(Space::Layout(layout)).unwrap();
    cad.enter_viewport(Some(shown)).unwrap();
    let changes = cad.see_through(shown, (3.0, 4.0), 500.0).unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert_eq!(model(&sheet), before.0, "the model is the same");
    assert_ne!(paper(&sheet), before.1, "the viewport is the paper's");

    let (before, line) = (paper(&sheet), cad.document().entities()[0].id());
    let changes = cad.delete_entities(&[line]).unwrap();
    assert!(sheet.update(cad.document(), &changes, &a4()));
    assert_ne!(model(&sheet), before);
    assert_eq!(paper(&sheet), before, "nor is the paper another");
    assert_eq!(sheet.scene_of(shown).unwrap().shape_count(), 0);
}

/// Six viewports side by side, two of them sharing an edge and one a circle,
/// a seventh over the fifth and the sixth, and lines of every slope under
/// them all.
pub(crate) fn side_by_side() -> SheetScene {
    let mut doc = Document::new();
    let layout = doc.sample_sheet("A-01", (200.0, 100.0));
    let circle = doc.sample_circle_on(layout, (40.0, 75.0), 18.0);
    let mut add = |center, size, boundary| {
        doc.sample_window(
            layout,
            SampleWindow {
                center,
                size,
                middle: (1000.0, 500.0),
                shows: 400.0,
                boundary,
                ..SampleWindow::default()
            },
        );
    };
    for row in [75.0, 25.0] {
        for column in [40.0, 95.0, 150.0] {
            let first = (column, row) == (40.0, 75.0);
            let width = if column == 95.0 { 60.0 } else { 50.0 };
            add((column, row), (width, 40.0), first.then_some(circle));
        }
    }
    add((120.0, 20.0), (40.0, 30.0), None);
    let mut cad = CadDocument::from_document(doc);
    for i in 0..40 {
        let y = f64::from(i) * 30.0;
        cad.add_line(p(0.0, y), p(2000.0, 1000.0 - y)).unwrap();
    }
    SheetScene::build(cad.document(), layout, &a4()).unwrap()
}

#[test]
fn viewports_that_are_not_one_over_another_go_together() {
    let sheet = side_by_side();
    let frame = sheet.frame(&camera(), Style::default(), &DESK, Vec::new(), 1.0);
    let runs: Vec<_> = frame.runs_apart().iter().map(|r| r.len()).collect();
    // Two that share an edge share no pixel.
    assert_eq!(runs, [6, 1]);
    let runs = frame.runs_apart().concat();
    let ids = |layers: &[SheetLayer<'_>]| layers.iter().map(|l| l.id).collect::<Vec<_>>();
    assert_eq!(ids(&runs), ids(&frame.windows), "in their order");
    let none = SheetFrame {
        windows: Vec::new(),
        ..frame
    };
    assert!(none.runs_apart().is_empty());
}
