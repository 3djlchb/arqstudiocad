//! Tests of what of a sheet its page setup plots (a submodule of
//! `plot_placing`).

use acadrust::objects::ObjectType;

use super::*;
use crate::sheets::PageSetup;

const A3: PageSetup = PageSetup {
    size: (420.0, 297.0),
    margins: [5.0, 6.0, 7.0, 8.0],
};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn sheet() -> (Document, LayoutId) {
    let mut doc = Document::new();
    let id = doc.add_layout("A-01", Some(A3)).unwrap();
    (doc, id)
}

fn change(doc: &mut Document, id: LayoutId, change: impl FnOnce(&mut CodecLayout)) {
    let Some(ObjectType::Layout(layout)) = doc.cad_mut().objects.get_mut(&Handle::new(id)) else {
        panic!("the layout")
    };
    change(layout);
}

/// `doc` as it is, and as DWG and DXF give it back.
fn and_saved(doc: &Document, check: impl Fn(&Document, &str)) {
    let dir = tempfile::tempdir().unwrap();
    check(doc, "in memory");
    for name in ["hojas.dwg", "hojas.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        check(&Document::open(&path).unwrap(), name);
    }
}

fn round(value: f64) -> f64 {
    (value * 1e6).round() / 1e6
}

/// The same, but for what a file rounds.
fn rounded(placing: PlotPlacing) -> PlotPlacing {
    PlotPlacing {
        scale: match placing.scale {
            PlotScale::Ratio(ratio) => PlotScale::Ratio(round(ratio)),
            fit => fit,
        },
        offset: match placing.offset {
            PlotOffset::At(x, y) => PlotOffset::At(round(x), round(y)),
            centred => centred,
        },
        ..placing
    }
}

const WINDOWED: fn() -> PlotArea = || PlotArea::Window(Bounds2::new(p(20.0, 30.0), p(120.0, 80.0)));

#[test]
fn each_way_to_plot_a_sheet_is_kept_and_leaves_it_as_it_is() {
    let whole = PlotPlacing::default();
    let ways = [
        // Half as large in the middle, and out of its place.
        PlotPlacing {
            scale: PlotScale::Ratio(0.5),
            offset: PlotOffset::Centred,
            ..whole
        },
        PlotPlacing {
            offset: PlotOffset::At(3.0, -4.0),
            ..whole
        },
        PlotPlacing {
            area: PlotArea::Extents,
            scale: PlotScale::Fit,
            offset: PlotOffset::Centred,
            ..whole
        },
        PlotPlacing {
            area: WINDOWED(),
            scale: PlotScale::Ratio(2.5),
            offset: PlotOffset::At(10.0, 20.0),
            ..whole
        },
        PlotPlacing {
            area: WINDOWED(),
            upside_down: true,
            ..whole
        },
        PlotPlacing {
            upside_down: true,
            ..whole
        },
        whole,
    ];
    let (mut doc, id) = sheet();
    let before = doc.layout(id).unwrap().page;
    assert_eq!(before.placing, whole);
    // One after another: none leaves anything to the next.
    for way in ways {
        doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
            .unwrap();
        and_saved(&doc, |doc, how| {
            let page = doc.layout(id).unwrap().page;
            assert_eq!(rounded(page.placing), way, "{how}");
            assert_eq!(
                (page.size, page.margins, page.paper, page.unit),
                (before.size, before.margins, before.paper, before.unit),
                "{how}: {way:?}"
            );
        });
    }
}

#[test]
fn a_whole_sheet_fitted_to_its_paper_is_as_it_is() {
    let (mut doc, id) = sheet();
    let fitted = PlotPlacing {
        scale: PlotScale::Fit,
        offset: PlotOffset::Centred,
        ..PlotPlacing::default()
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&fitted))
        .unwrap();
    assert_eq!(doc.layout(id).unwrap().page.placing, PlotPlacing::default());
}

#[test]
fn what_other_programs_write_is_read() {
    let (mut doc, id) = sheet();
    // The extents at 1:2: the paper is twice as large on the sheet.
    change(&mut doc, id, |l| {
        l.plot_type = EXTENTS;
        (l.plot_scale_numerator, l.plot_scale_denominator) = (1.0, 2.0);
        l.plot_scale_type = CUSTOM;
        l.plot_flags.use_standard_scale = false;
        (l.plot_origin_x, l.plot_origin_y) = (11.0, 12.0);
        (l.min_limits, l.max_limits) = ((-10.0, -12.0), (830.0, 582.0));
    });
    let page = doc.layout(id).unwrap().page;
    assert_eq!(page.unit, 0.5);
    assert_eq!(
        page.placing,
        PlotPlacing {
            area: PlotArea::Extents,
            offset: PlotOffset::At(11.0, 12.0),
            ..PlotPlacing::default()
        },
        "half of the sheet, which is twice the paper"
    );
    // It cannot be at another scale without its sheet changing.
    let other = PlotPlacing {
        scale: PlotScale::Ratio(2.0),
        ..page.placing
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&other))
        .unwrap();
    assert_eq!(doc.layout(id).unwrap().page, page);
    // Fitted it can, and whole.
    for way in [
        PlotPlacing {
            scale: PlotScale::Fit,
            ..page.placing
        },
        PlotPlacing::default(),
    ] {
        doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
            .unwrap();
        and_saved(&doc, |doc, how| {
            let now = doc.layout(id).unwrap().page;
            assert_eq!(rounded(now.placing), way, "{how}");
            assert_eq!((now.unit, now.paper), (page.unit, page.paper), "{how}");
        });
    }
    // The limits, the screen and a named view are plotted as the extents.
    for kind in [0, 2, 3] {
        change(&mut doc, id, |l| l.plot_type = kind);
        let placing = doc.layout(id).unwrap().page.placing;
        assert_eq!(
            (placing.area, placing.other_area),
            (PlotArea::Extents, true)
        );
        doc.set_plot_setup(id, "a.ctb", PlotOptions::default(), Some(&placing))
            .unwrap();
        change(&mut doc, id, |l| assert_eq!(l.plot_type, kind, "kept"));
    }
}

#[test]
fn a_sheet_without_limits_stays_where_it_was() {
    let (mut doc, id) = sheet();
    change(&mut doc, id, |l| {
        (l.min_limits, l.max_limits) = ((0.0, 0.0), (0.0, 0.0));
    });
    let before = doc.layout(id).unwrap().page;
    let way = PlotPlacing {
        area: WINDOWED(),
        offset: PlotOffset::At(30.0, 40.0),
        ..PlotPlacing::default()
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
        .unwrap();
    assert_eq!(doc.layout(id).unwrap().page.paper, before.paper);
}

#[test]
fn a_sheet_in_inches_keeps_its_scale() {
    let (mut doc, id) = sheet();
    change(&mut doc, id, |l| {
        l.plot_paper_units = 0;
        (l.min_limits, l.max_limits) = ((0.0, 0.0), (420.0 / 25.4, 297.0 / 25.4));
    });
    let before = doc.layout(id).unwrap().page;
    let way = PlotPlacing {
        area: PlotArea::Window(Bounds2::new(p(1.0, 1.0), p(5.0, 4.0))),
        scale: PlotScale::Ratio(2.0),
        ..PlotPlacing::default()
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
        .unwrap();
    let page = doc.layout(id).unwrap().page;
    assert_eq!((page.unit, page.paper), (25.4, before.paper));
    assert_eq!(rounded(page.placing), way);
}

#[test]
fn the_options_and_the_table_are_kept_alone_or_with_the_rest() {
    let (mut doc, id) = sheet();
    let before = doc.layout(id).unwrap().page;
    let options = PlotOptions {
        lineweights: false,
        scale_lineweights: true,
        transparency: Some(true),
        plot_styles: false,
        paper_on_top: false,
    };
    doc.set_plot_setup(id, " Office.ctb ", options, None)
        .unwrap();
    and_saved(&doc, |doc, how| {
        let page = doc.layout(id).unwrap().page;
        assert_eq!(
            (page.options, &*page.plot_styles),
            (options, "Office.ctb"),
            "{how}"
        );
        assert_eq!(
            (page.placing, page.paper),
            (before.placing, before.paper),
            "{how}"
        );
    });
    doc.set_plot_setup(
        id,
        "",
        PlotOptions {
            transparency: Some(false),
            ..options
        },
        None,
    )
    .unwrap();
    assert_eq!(
        doc.layout(id).unwrap().page.options.transparency,
        Some(false)
    );
}

#[test]
fn a_page_given_later_keeps_the_sheet_upside_down() {
    let (mut doc, id) = sheet();
    let way = PlotPlacing {
        upside_down: true,
        ..PlotPlacing::default()
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
        .unwrap();
    let page = PageSetup {
        size: (297.0, 420.0),
        margins: [1.0, 2.0, 3.0, 4.0],
    };
    doc.set_page(id, page).unwrap();
    let now = doc.layout(id).unwrap().page;
    assert!(now.placing.upside_down);
    assert_eq!((now.size, now.margins), (Some(page.size), page.margins));
}

#[test]
fn an_impossible_placing_changes_nothing() {
    let (mut doc, id) = sheet();
    let before = doc.layout(id).unwrap();
    let whole = PlotPlacing::default();
    for wrong in [
        PlotPlacing {
            scale: PlotScale::Ratio(0.0),
            ..whole
        },
        PlotPlacing {
            scale: PlotScale::Ratio(f64::NAN),
            ..whole
        },
        PlotPlacing {
            offset: PlotOffset::At(0.0, f64::INFINITY),
            ..whole
        },
        PlotPlacing {
            area: PlotArea::Window(Bounds2::new(p(1.0, 1.0), p(1.0, 5.0))),
            ..whole
        },
    ] {
        let done = doc.set_plot_setup(id, "a.ctb", PlotOptions::default(), Some(&wrong));
        assert!(done.is_err(), "{wrong:?}");
    }
    let done = doc.set_plot_setup(id, "../a.ctb", PlotOptions::default(), None);
    assert!(done.is_err());
    assert!(
        doc.set_plot_setup(999_999, "", PlotOptions::default(), None)
            .is_err()
    );
    assert_eq!(doc.layout(id).unwrap(), before);
}

#[test]
fn another_paper_is_measured_as_the_one_before() {
    let (mut doc, id) = sheet();
    // Its page says 1:2 of what is in the window, not of the sheet.
    let way = PlotPlacing {
        area: WINDOWED(),
        scale: PlotScale::Ratio(0.5),
        ..PlotPlacing::default()
    };
    doc.set_plot_setup(id, "", PlotOptions::default(), Some(&way))
        .unwrap();
    let page = PageSetup {
        size: (594.0, 420.0),
        ..A3
    };
    doc.set_page(id, page).unwrap();
    and_saved(&doc, |doc, how| {
        let now = doc.layout(id).unwrap().page;
        assert_eq!((now.unit, rounded(now.placing)), (1.0, way), "{how}");
        assert_eq!(now.paper.unwrap().width(), 594.0, "{how}");
    });
}
