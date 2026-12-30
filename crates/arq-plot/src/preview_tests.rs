//! Tests of a sheet seen before it is plotted (a submodule of `preview`).

use arq_geometry::{Bounds2, Point2};

use super::*;
use crate::PlotArea;
use crate::tests::drawing;

const NOTHING: [u8; 4] = [0; 4];
const WHITE: [u8; 4] = [255; 4];
const RED: PlotInk = PlotInk {
    rgb: [255, 0, 0],
    opacity: 255,
};

fn sheet() -> SheetScene {
    let (doc, id) = drawing();
    let page = doc.layout(id).unwrap().page;
    SheetScene::build_to_plot(&doc, id, &page, None).unwrap()
}

/// The sheet of 254 by 127 mm, a dot a millimetre, 10 from the corner.
const VIEW: PreviewView = PreviewView {
    width: 274,
    height: 147,
    scale: 1.0,
    left: 10.0,
    top: 10.0,
};

fn dot(seen: &Preview, view: &PreviewView, x: u32, y: u32) -> [u8; 4] {
    let at = ((y * view.width + x) * 4) as usize;
    seen.pixels[at..at + 4].try_into().unwrap()
}

fn dark(dot: [u8; 4]) -> bool {
    dot[0] < 140 && dot[3] == 255
}

#[test]
fn a_sheet_is_seen_as_it_is_plotted() {
    let seen = preview(&sheet(), &PlotSetup::default(), &VIEW).unwrap();
    assert_eq!(seen.pixels.len(), 274 * 147 * 4);
    let at = |x, y| dot(&seen, &VIEW, x, y);
    assert_eq!(
        (at(5, 70), at(270, 70)),
        (NOTHING, NOTHING),
        "off the paper"
    );
    assert_eq!((at(12, 12), at(30, 100)), (WHITE, WHITE));
    // The line is 12.7 mm from the bottom; the wall from the middle on.
    assert!(dark(at(30, 124)) || dark(at(30, 123)), "{:?}", at(30, 124));
    let wall = |x| dark(at(x, 73)) || dark(at(x, 74));
    assert!(wall(145) && !wall(130) && !wall(170));
    let (doc, id) = drawing();
    let page = doc.layout(id).unwrap().page;
    let same = SheetScene::build_to_plot(&doc, id, &page, None).unwrap();
    let plotted = crate::plot_sheet(&same, &PlotSetup::default()).unwrap();
    assert_eq!(seen.missing, plotted.missing);
    assert_eq!(seen.placed.scale, plotted.placed.scale);
}

#[test]
fn a_view_close_up_shows_its_part() {
    // Ten dots a millimetre, the end of the wall in the middle.
    let close = PreviewView {
        width: 100,
        height: 100,
        scale: 10.0,
        left: 50.0 - (127.0 + 25.4) * 10.0,
        top: 50.0 - 63.5 * 10.0,
    };
    let seen = preview(&sheet(), &PlotSetup::default(), &close).unwrap();
    let at = |x, y| dot(&seen, &close, x, y);
    assert!(dark(at(20, 50)) && at(80, 50) == WHITE && at(20, 20) == WHITE);
    // Far from the paper there is nothing.
    let away = PreviewView {
        left: 5000.0,
        ..close
    };
    let seen = preview(&sheet(), &PlotSetup::default(), &away).unwrap();
    assert!(seen.pixels.iter().all(|&part| part == 0));
}

#[test]
fn a_page_upside_down_is_seen_so() {
    let setup = PlotSetup {
        upside_down: true,
        ..PlotSetup::default()
    };
    let seen = preview(&sheet(), &setup, &VIEW).unwrap();
    let at = |x, y| dot(&seen, &VIEW, x, y);
    assert!(dark(at(30, 22)) || dark(at(30, 23)), "the line, on top");
    let wall = |x| dark(at(x, 73)) || dark(at(x, 74)) || dark(at(x, 72));
    assert!(wall(125) && !wall(145));
}

#[test]
fn only_the_window_is_seen() {
    let corner = |x, y| Point2::new(x, y).unwrap();
    let setup = PlotSetup {
        area: PlotArea::Window(Bounds2::new(corner(0.0, 0.0), corner(100.0, 50.0))),
        ..PlotSetup::default()
    };
    let seen = preview(&sheet(), &setup, &VIEW).unwrap();
    let line = |x| dark(dot(&seen, &VIEW, x, 123)) || dark(dot(&seen, &VIEW, x, 124));
    assert!(line(60) && !line(150));
}

#[test]
fn an_impossible_view_or_setup_is_refused() {
    let sheet = sheet();
    let with = |change: fn(&mut PreviewView)| {
        let mut view = VIEW;
        change(&mut view);
        preview(&sheet, &PlotSetup::default(), &view).unwrap_err()
    };
    assert_eq!(with(|v| v.width = 0), PlotProblem::Size);
    assert_eq!(with(|v| v.width = 20_000), PlotProblem::Size);
    assert_eq!(with(|v| v.height = 20_000), PlotProblem::Size);
    assert_eq!(with(|v| v.scale = f64::NAN), PlotProblem::Size);
    assert_eq!(with(|v| v.left = f64::INFINITY), PlotProblem::Size);
    let none = PlotSetup {
        paper: Some((0.0, 1.0)),
        ..PlotSetup::default()
    };
    assert_eq!(
        preview(&sheet, &none, &VIEW).unwrap_err(),
        PlotProblem::Size
    );
}

/// What `marks` paint on ten dots by ten, a point each.
fn painted(marks: impl FnOnce(&mut Painter<'_>)) -> impl Fn(u32, u32) -> [u8; 4] {
    let mut pixels = Pixmap::new(10, 10).unwrap();
    let mut painter = Painter {
        pixels: &mut pixels,
        to_dots: Placing {
            x: 0.0,
            y: 10.0,
            across: 1.0,
            up: -1.0,
        },
        scale: 1.0,
        inside: None,
        kept: Vec::new(),
        picture: None,
    };
    painter.paper([0.0, 0.0, 10.0, 10.0]);
    marks(&mut painter);
    move |x, y| {
        let dot = pixels.pixel(x, y).unwrap();
        [dot.red(), dot.green(), dot.blue(), dot.alpha()]
    }
}

fn square(from: f64, to: f64) -> Vec<[f64; 2]> {
    vec![[from, from], [to, from], [to, to], [from, to]]
}

fn area(from: f64, to: f64) -> [PlotStep; 5] {
    let [a, b, c, d]: [[f64; 2]; 4] = square(from, to).try_into().unwrap();
    [
        PlotStep::Move(a),
        PlotStep::Line(b),
        PlotStep::Line(c),
        PlotStep::Line(d),
        PlotStep::Close,
    ]
}

#[test]
fn what_is_entered_is_left_again() {
    let at = painted(|painter| {
        painter.enter(&[square(0.0, 6.0), square(1.0, 2.0)]);
        painter.enter(&[square(4.0, 10.0)]);
        painter.fill(RED, &area(0.0, 10.0), PlotInside::Any);
        painter.leave();
        let blue = PlotInk {
            rgb: [0, 0, 255],
            opacity: 255,
        };
        painter.fill(blue, &area(0.0, 4.0), PlotInside::Any);
        painter.leave();
    });
    // The rows run down: 5 up is row 4.
    assert_eq!(at(5, 4), [255, 0, 0, 255], "in both");
    assert_eq!(at(8, 1), WHITE, "in the second alone");
    assert_eq!(at(3, 7), [0, 0, 255, 255]);
    assert_eq!(at(1, 8), WHITE, "in the hole");
}

#[test]
fn a_hole_is_one_only_when_it_is_filled_so() {
    for (inside, hole) in [
        (PlotInside::Odd, WHITE),
        (PlotInside::Any, [255, 0, 0, 255]),
    ] {
        let at = painted(|painter| {
            let both = [area(0.0, 10.0), area(3.0, 7.0)].concat();
            painter.fill(RED, &both, inside);
        });
        assert_eq!((at(5, 5), at(1, 1)), (hole, [255, 0, 0, 255]));
    }
}

#[test]
fn a_gradient_goes_from_corner_to_corner() {
    let at = painted(|painter| {
        let colors = [[0, 0, 0], [200, 0, 0], [200, 0, 0]];
        let corners = [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0]];
        painter.shade(255, &[PlotTriangle { corners, colors }]);
        // Half seen through, over the paper.
        let corners = [[0.0, 1.0], [9.0, 10.0], [0.0, 10.0]];
        let colors = [[0; 3]; 3];
        painter.shade(128, &[PlotTriangle { corners, colors }]);
    });
    assert_eq!(at(9, 9), [190, 0, 0, 255]);
    assert_eq!(at(3, 9)[0], 70);
    assert_eq!(at(0, 2), [127, 127, 127, 255]);
}

#[test]
fn a_picture_goes_in_its_place_its_white_clear_when_bare() {
    for (bare, corner) in [(true, [255, 0, 0, 255]), (false, WHITE)] {
        let at = painted(|painter| {
            painter.fill(RED, &area(0.0, 10.0), PlotInside::Any);
            painter.enter(&[square(0.0, 10.0)]);
            painter.picture([2.0, 2.0], [4.0, 4.0], 2, 2, bare);
            // Its top row, white and black; the other, blue.
            painter.picture_rows(&[255, 255, 255, 0, 0, 0]);
            painter.picture_rows(&[0, 0, 255, 0, 0, 255]);
            painter.leave();
        });
        assert_eq!(at(2, 6), corner, "bare: {bare}");
        assert_eq!(at(3, 6), [0, 0, 0, 255]);
        assert_eq!((at(2, 7), at(3, 7)), ([0, 0, 255, 255], [0, 0, 255, 255]));
        assert_eq!(at(5, 6), [255, 0, 0, 255], "around it");
    }
}

#[test]
fn a_line_is_seen_to_end_as_its_table_says() {
    // A green line of 50 mm, 10 wide.
    let (doc, id) = drawing();
    let mut cad = arq_core::CadDocument::from_document(doc);
    cad.bring_to_front(arq_core::Space::Layout(id)).unwrap();
    let p = |x, y| Point2::new(x, y).unwrap();
    let (line, _) = cad.add_line(p(150.0, 110.0), p(200.0, 110.0)).unwrap();
    cad.set_entity_color(&[line], arq_core::Color::Index(3))
        .unwrap();
    let page = cad.document().layout(id).unwrap().page;
    let seen = |end| {
        let mut table = arq_core::PlotStyleTable::plain();
        table.set_width(3, Some(1000));
        assert!(table.set_value(3, arq_core::PlotStyleValue::End, end));
        let table = Some(std::sync::Arc::new(table));
        let sheet = SheetScene::build_to_plot(cad.document(), id, &page, table).unwrap();
        let seen = preview(&sheet, &PlotSetup::default(), &VIEW).unwrap();
        // 4 mm past its end, in its middle and near its edge.
        let at = |x: u32, y: u32| dot(&seen, &VIEW, 10 + x, 10 + 127 - y) != WHITE;
        assert!(at(175, 110));
        (at(204, 110), at(204, 114))
    };
    assert_eq!(seen(4), (true, true), "square, as an object's");
    assert_eq!(seen(0), (false, false), "butt");
    assert_eq!(seen(2), (true, false), "round");
}
