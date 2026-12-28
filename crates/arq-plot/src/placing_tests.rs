//! Where a sheet goes on its paper (a submodule of `placing`).

use arq_core::Document;

use super::*;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A sheet of 400 by 200 mm with a line of 100 by 50 from (50, 50).
fn sheet() -> SheetScene {
    let mut doc = Document::new();
    let id = doc.sample_sheet("A-01", (400.0, 200.0));
    doc.sample_line_on(id, (50.0, 50.0), (150.0, 100.0));
    let page = doc.layout(id).unwrap().page;
    SheetScene::build_to_plot(&doc, id, &page, None).unwrap()
}

/// Where the sheet's point comes out, in millimetres.
fn at(placed: &Placed, x: f64, y: f64) -> (f64, f64) {
    let mm = |v: f64, origin: f64| {
        let mm = (v - origin) * placed.place.scale / POINTS_PER_MM;
        (mm * 1e6).round() / 1e6
    };
    (mm(x, placed.place.origin.0), mm(y, placed.place.origin.1))
}

#[test]
fn a_sheet_on_its_paper_is_as_it_is() {
    let placed = place(&sheet(), &PlotSetup::default()).unwrap();
    assert_eq!((placed.paper, placed.scale), ((400.0, 200.0), 1.0));
    assert!(placed.fits && placed.only.is_none());
    assert_eq!(at(&placed, 0.0, 0.0), (0.0, 0.0));
    assert_eq!(at(&placed, 150.0, 100.0), (150.0, 100.0));
}

#[test]
fn a_sheet_is_fitted_onto_a_smaller_paper_with_its_margins() {
    let setup = PlotSetup {
        paper: Some((200.0, 150.0)),
        scale: PlotScale::Fit,
        offset: PlotOffset::Centred,
        margins: Some([10.0; 4]),
        ..PlotSetup::default()
    };
    let placed = place(&sheet(), &setup).unwrap();
    assert_eq!(placed.scale, 0.5, "the margins are in the sheet already");
    assert_eq!(at(&placed, 0.0, 0.0), (0.0, 25.0));
    assert_eq!(at(&placed, 400.0, 200.0), (200.0, 125.0));
    assert!(placed.fits);
    // At its own size it does not fit, and it is said.
    let whole = PlotSetup {
        scale: PlotScale::Ratio(1.0),
        ..setup
    };
    assert!(!place(&sheet(), &whole).unwrap().fits);
}

#[test]
fn what_is_drawn_goes_inside_the_margins() {
    let setup = PlotSetup {
        area: PlotArea::Extents,
        scale: PlotScale::Fit,
        margins: Some([10.0, 20.0, 30.0, 40.0]),
        paper: Some((240.0, 260.0)),
        ..PlotSetup::default()
    };
    // 200 by 200 are free: the line of 100 by 50 twice as large.
    let placed = place(&sheet(), &setup).unwrap();
    assert_eq!(placed.scale, 2.0);
    assert_eq!(at(&placed, 50.0, 50.0), (10.0, 20.0));
    let centred = PlotSetup {
        offset: PlotOffset::Centred,
        ..setup
    };
    let placed = place(&sheet(), &centred).unwrap();
    assert_eq!(at(&placed, 50.0, 50.0), (10.0, 70.0));
    // Where the height is what is short, it is what fits.
    let wide = PlotSetup {
        paper: Some((440.0, 110.0)),
        ..centred
    };
    let placed = place(&sheet(), &wide).unwrap();
    assert_eq!(placed.scale, 1.0);
    assert_eq!(at(&placed, 50.0, 50.0), (160.0, 20.0));
}

#[test]
fn a_window_is_all_that_is_plotted() {
    let setup = PlotSetup {
        area: PlotArea::Window(Bounds2::new(p(100.0, 50.0), p(200.0, 100.0))),
        scale: PlotScale::Ratio(2.0),
        offset: PlotOffset::At(5.0, 7.0),
        ..PlotSetup::default()
    };
    let placed = place(&sheet(), &setup).unwrap();
    assert_eq!(at(&placed, 100.0, 50.0), (5.0, 7.0));
    let only = placed.only.unwrap().map(|v| (v / POINTS_PER_MM).round());
    assert_eq!(only, [5.0, 7.0, 205.0, 107.0]);
}

#[test]
fn an_impossible_paper_or_scale_is_refused() {
    let sheet = sheet();
    let with = |change: fn(&mut PlotSetup)| {
        let mut setup = PlotSetup::default();
        change(&mut setup);
        place(&sheet, &setup).unwrap_err()
    };
    assert_eq!(with(|s| s.paper = Some((0.0, 100.0))), PlotProblem::Size);
    assert_eq!(with(|s| s.paper = Some((1e9, 100.0))), PlotProblem::Size);
    assert_eq!(with(|s| s.paper = Some((f64::NAN, 1.0))), PlotProblem::Size);
    assert_eq!(with(|s| s.scale = PlotScale::Ratio(0.0)), PlotProblem::Size);
    assert_eq!(
        with(|s| s.offset = PlotOffset::At(f64::NAN, 0.0)),
        PlotProblem::Size
    );
    assert_eq!(
        with(|s| {
            s.area = PlotArea::Extents;
            s.margins = Some([200.0; 4]);
        }),
        PlotProblem::Size
    );
    let mut doc = Document::new();
    let id = doc.sample_sheet("Empty", (400.0, 200.0));
    let page = doc.layout(id).unwrap().page;
    let empty = SheetScene::build_to_plot(&doc, id, &page, None).unwrap();
    let extents = PlotSetup {
        area: PlotArea::Extents,
        ..PlotSetup::default()
    };
    assert_eq!(place(&empty, &extents).unwrap_err(), PlotProblem::Nothing);
}

#[test]
fn a_sheet_is_seen_on_another_paper_as_its_own() {
    let sheet = sheet();
    // A corner 5 further left and 7 further down than that of the sheet's.
    let own = sheet.page().paper.unwrap();
    let corner = p(own.min().x() - 5.0, own.min().y() - 7.0);
    let setup = PlotSetup {
        paper: Some((600.0, 400.0)),
        on_sheet: Some(Bounds2::new(
            corner,
            p(corner.x() + 600.0, corner.y() + 400.0),
        )),
        ..PlotSetup::default()
    };
    let placed = place(&sheet, &setup).unwrap();
    assert!(placed.fits && placed.paper == (600.0, 400.0));
    let (x, y) = at(&placed, own.min().x(), own.min().y());
    assert!((x - 5.0).abs() < 1e-9 && (y - 7.0).abs() < 1e-9, "{x} {y}");
}
