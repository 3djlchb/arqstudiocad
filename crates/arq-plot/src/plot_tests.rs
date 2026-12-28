//! A sheet as a PDF, from the drawing to the file.

use arq_core::Document;
use arq_document::sample_sheets::SampleWindow;
use arq_geometry::{Bounds2, Geometry2, Line, Point2};

use super::*;
use crate::pdf::tests::texts;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A sheet of 254 by 127 mm, 720 by 360 points, with a viewport at 1:100 in
/// its middle that shows a wall, and a line across the paper.
pub(crate) fn drawing() -> (Document, u64) {
    let mut doc = Document::new();
    let id = doc.sample_sheet("A-01", (254.0, 127.0));
    let walls = doc.create_layer("Walls").unwrap();
    let line = Line::new(p(0.0, 0.0), p(2540.0, 0.0)).unwrap();
    let line = arq_core::PlanGeometry::new(Geometry2::Line(line));
    doc.add_entity(line, walls).unwrap();
    doc.sample_window(
        id,
        SampleWindow {
            center: (127.0, 63.5),
            shows: 5000.0,
            ..SampleWindow::default()
        },
    );
    doc.sample_line_on(id, (0.0, 12.7), (254.0, 12.7));
    (doc, id)
}

fn plotted(setup: &PlotSetup) -> Plotted {
    let (doc, id) = drawing();
    let page = doc.layout(id).unwrap().page;
    let sheet = SheetScene::build_to_plot(&doc, id, &page, None).unwrap();
    plot_sheet(&sheet, setup).unwrap()
}

#[test]
fn a_sheet_is_plotted_true_to_its_scale() {
    let done = plotted(&PlotSetup::default());
    assert_eq!(done.layers, ["0", "Walls"]);
    assert_eq!((done.missing, done.placed.scale), (0, 1.0));
    let text = &texts(&done.pdf)[0];
    // 2540 units at 1:100 are an inch: 72 points from the middle.
    assert!(text.contains("360 180 m\n432 180 l\nS\n"), "{text}");
    assert!(text.contains("0 36 m\n720 36 l\n"), "{text}");
    // The wall is inside the viewport's edge, the line out of it.
    let (wall, out) = (text.find("432 180").unwrap(), text.find("720 36").unwrap());
    let end = text.find("\nQ\n").unwrap();
    assert!(text.find("W* n").unwrap() < wall && wall < end && end < out);
}

#[test]
fn half_the_paper_is_half_of_everything_but_the_widths() {
    let half = PlotSetup {
        paper: Some((127.0, 63.5)),
        scale: PlotScale::Fit,
        ..PlotSetup::default()
    };
    let done = plotted(&half);
    let text = &texts(&done.pdf)[0];
    assert!(text.contains("180 90 m\n216 90 l\n"), "{text}");
    assert!(text.contains("\n0.709 w\n"), "0.25 mm: {text}");
    let scaled = PlotSetup {
        scale_lineweights: true,
        ..half
    };
    assert!(texts(&plotted(&scaled).pdf)[0].contains("\n0.354 w\n"));
}

#[test]
fn a_window_of_the_sheet_is_clipped() {
    let area = Bounds2::new(p(0.0, 0.0), p(127.0, 25.4));
    let done = plotted(&PlotSetup {
        area: PlotArea::Window(area),
        ..PlotSetup::default()
    });
    let text = &texts(&done.pdf)[0];
    assert!(
        text.contains("q\n0 0 m\n360 0 l\n360 72 l\n0 72 l\nh\nW* n\n"),
        "{text}"
    );
    assert_eq!(text.matches("\nQ").count(), 2, "and the viewport's: {text}");
}

#[test]
fn two_sheets_are_two_pages_of_one_file() {
    let (doc, id) = drawing();
    let page = doc.layout(id).unwrap().page;
    let sheet = SheetScene::build_to_plot(&doc, id, &page, None).unwrap();
    let mut file = PdfFile::new("", "");
    let setup = PlotSetup::default();
    for _ in 0..2 {
        plot_page(&mut file, &sheet, &setup).unwrap();
    }
    let bad = PlotSetup {
        scale: PlotScale::Ratio(-1.0),
        ..setup
    };
    assert_eq!(
        plot_page(&mut file, &sheet, &bad),
        Err(PlotProblem::Size),
        "adds nothing"
    );
    let (pdf, layers) = file.finish();
    assert_eq!(texts(&pdf).len(), 2);
    assert_eq!(layers, ["0", "Walls"], "once each");
}
