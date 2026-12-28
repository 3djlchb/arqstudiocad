//! Tests of the page setups with a name (a submodule of `page_setups`).

use arq_geometry::{Bounds2, Point2};

use super::*;
use crate::plot_placing::{PlotArea, PlotOffset, PlotScale};

const A3: PageSetup = PageSetup {
    size: (420.0, 297.0),
    margins: [5.0, 6.0, 7.0, 8.0],
};

fn a3() -> GivenSetup {
    GivenSetup {
        page: A3,
        plot_styles: "monochrome.ctb".to_owned(),
        options: PlotOptions::default(),
        placing: PlotPlacing::default(),
        shown: Some(true),
    }
}

fn a4() -> GivenSetup {
    let window = Bounds2::new(
        Point2::new(10.0, 20.0).unwrap(),
        Point2::new(110.0, 90.0).unwrap(),
    );
    GivenSetup {
        page: PageSetup {
            size: (210.0, 297.0),
            margins: [1.0, 2.0, 3.0, 4.0],
        },
        plot_styles: String::new(),
        options: PlotOptions {
            lineweights: false,
            scale_lineweights: true,
            transparency: Some(false),
            plot_styles: false,
            paper_on_top: false,
        },
        placing: PlotPlacing {
            area: PlotArea::Window(window),
            scale: PlotScale::Ratio(0.5),
            offset: PlotOffset::At(3.0, 4.0),
            upside_down: true,
            ..PlotPlacing::default()
        },
        shown: Some(false),
    }
}

/// What the page `page` says, as it is given.
fn given(page: &crate::Page) -> GivenSetup {
    let round = |value: f64| (value * 1e6).round() / 1e6;
    let placing = PlotPlacing {
        scale: match page.placing.scale {
            PlotScale::Ratio(ratio) => PlotScale::Ratio(round(ratio)),
            fit => fit,
        },
        offset: match page.placing.offset {
            PlotOffset::At(x, y) => PlotOffset::At(round(x), round(y)),
            centred => centred,
        },
        ..page.placing
    };
    GivenSetup {
        page: PageSetup {
            size: page.size.unwrap(),
            margins: page.margins,
        },
        plot_styles: page.plot_styles.clone(),
        options: page.options,
        placing,
        shown: Some(page.plot_styles_shown),
    }
}

fn names(doc: &Document) -> Vec<String> {
    doc.page_setups().into_iter().map(|s| s.name).collect()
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

#[test]
fn page_setups_are_kept_and_used() {
    let mut doc = Document::new();
    let sheet = doc.add_layout("A-01", Some(A3)).unwrap();
    assert!(doc.page_setups().is_empty());
    doc.put_page_setup(" Entrega ", &a3(), None).unwrap();
    doc.put_page_setup("borrador", &a4(), None).unwrap();
    let whole = GivenSetup {
        placing: PlotPlacing {
            scale: PlotScale::Ratio(0.5),
            offset: PlotOffset::Centred,
            ..PlotPlacing::default()
        },
        ..a3()
    };
    doc.put_page_setup("Mitad", &whole, None).unwrap();
    doc.use_page_setup(&[sheet], "BORRADOR").unwrap();
    and_saved(&doc, |doc, how| {
        let setups = doc.page_setups();
        assert_eq!(names(doc), ["borrador", "Entrega", "Mitad"], "{how}");
        let said: Vec<GivenSetup> = setups.iter().map(|s| given(&s.page)).collect();
        assert_eq!(said, [a4(), a3(), whole.clone()], "{how}");
        let page = doc.layout(sheet).unwrap().page;
        assert_eq!((given(&page), page.unit), (a4(), 1.0), "{how}");
        assert_eq!(page.setup, "borrador", "{how}");
        assert_eq!(doc.sheets_with_setup("Borrador"), [sheet], "{how}");
    });
    // From one that says nothing of transparency, neither does the sheet.
    doc.use_page_setup(&[sheet], "Entrega").unwrap();
    assert_eq!(given(&doc.layout(sheet).unwrap().page), a3());
}

#[test]
fn changing_one_changes_the_sheets_that_use_it() {
    let mut doc = Document::new();
    let one = doc.add_layout("A", Some(A3)).unwrap();
    let two = doc.add_layout("B", Some(A3)).unwrap();
    let alone = doc.add_layout("C", Some(A3)).unwrap();
    doc.put_page_setup("Entrega", &a3(), None).unwrap();
    doc.use_page_setup(&[one, two], "Entrega").unwrap();
    // One with a page of its own does not use it any more.
    doc.set_plot_styles(&[two], "grayscale.ctb").unwrap();
    assert_eq!(doc.sheets_with_setup("Entrega"), [one]);
    let before = doc.layout(alone).unwrap();

    doc.put_page_setup("Final", &a4(), Some("Entrega")).unwrap();
    assert_eq!(names(&doc), ["Final"]);
    let page = doc.layout(one).unwrap().page;
    assert_eq!((given(&page), &*page.setup), (a4(), "Final"));
    assert_eq!(doc.layout(alone).unwrap(), before);
    assert_eq!(doc.layout(two).unwrap().page.plot_styles, "grayscale.ctb");
    // Without a name, as it is, and it follows none.
    doc.use_page_setup(&[one], " ").unwrap();
    let page = doc.layout(one).unwrap().page;
    assert_eq!((given(&page), &*page.setup), (a4(), ""));
    doc.use_page_setup(&[one], "Final").unwrap();
    // Its capitals alone may change.
    doc.put_page_setup("FINAL", &a4(), Some("final")).unwrap();
    assert_eq!(names(&doc), ["FINAL"]);

    doc.remove_page_setup("Final").unwrap();
    assert!(doc.page_setups().is_empty());
    let page = doc.layout(one).unwrap().page;
    assert_eq!((given(&page), &*page.setup), (a4(), ""), "as it was");
}

#[test]
fn a_page_of_its_own_uses_no_setup() {
    let mut doc = Document::new();
    let sheet = doc.add_layout("A", Some(A3)).unwrap();
    doc.put_page_setup("Entrega", &a3(), None).unwrap();
    let uses = |doc: &Document| !doc.sheets_with_setup("Entrega").is_empty();
    type Change = fn(&mut Document, LayoutId);
    let changes: [(Change, bool); 5] = [
        (|doc, id| doc.set_page(id, a4().page).unwrap(), false),
        (|doc, id| doc.change_setup(&[id], &a4()).unwrap(), false),
        // The same again, and how it is seen meanwhile, change nothing.
        (|doc, id| doc.set_page(id, A3).unwrap(), true),
        (|doc, id| doc.change_setup(&[id], &a3()).unwrap(), true),
        (|doc, id| doc.show_plot_styles(id, true).unwrap(), true),
    ];
    for (number, (change, stays)) in changes.into_iter().enumerate() {
        doc.use_page_setup(&[sheet], "Entrega").unwrap();
        assert!(uses(&doc));
        change(&mut doc, sheet);
        assert_eq!(uses(&doc), stays, "{number}");
    }
}

#[test]
fn a_page_is_seen_before_it_is_given() {
    let sheets = || {
        let mut doc = Document::new();
        doc.add_layout("A", Some(a4().page)).unwrap();
        doc.add_layout("B", None).unwrap();
        let window = doc.add_layout("C", Some(A3)).unwrap();
        doc.change_setup(&[window], &a4()).unwrap();
        doc
    };
    for number in 0..3 {
        for wanted in [a3(), a4()] {
            let mut doc = sheets();
            let before = doc.layouts()[number].clone();
            let seen = doc.layout_with(before.id, &wanted).unwrap();
            assert_eq!(doc.layouts()[number], before, "nothing changes");
            doc.change_setup(&[before.id], &wanted).unwrap();
            assert_eq!(doc.layouts()[number], seen, "{} {wanted:?}", before.name);
        }
    }
    let mut doc = sheets();
    let window = doc.layouts()[2].id;
    let mut unsaid = a4();
    unsaid.shown = None;
    assert!(
        !doc.layout_with(window, &unsaid)
            .unwrap()
            .page
            .plot_styles_shown
    );
    doc.show_plot_styles(window, true).unwrap();
    assert!(
        doc.layout_with(window, &unsaid)
            .unwrap()
            .page
            .plot_styles_shown
    );
    doc.change_setup(&[window], &unsaid).unwrap();
    assert!(doc.layout(window).unwrap().page.plot_styles_shown);
    assert!(doc.layout_with(99_999, &a3()).is_err());
    unsaid.page.size = (0.0, 5.0);
    assert!(doc.layout_with(window, &unsaid).is_err());
}

#[test]
fn a_window_as_large_as_the_paper_is_the_whole_sheet() {
    let mut doc = Document::new();
    let window = |x: f64, y: f64, width: f64| {
        let corner = |x, y| Point2::new(x, y).unwrap();
        PlotArea::Window(Bounds2::new(corner(x, y), corner(x + width, y + 297.0)))
    };
    let mut setup = a3();
    for (width, area) in [
        (420.0, PlotArea::Layout),
        (400.0, window(100.0, 200.0, 400.0)),
    ] {
        setup.placing = PlotPlacing {
            area: window(100.0, 200.0, width),
            ..PlotPlacing::default()
        };
        let name = width.to_string();
        doc.put_page_setup(&name, &setup, None).unwrap();
        and_saved(&doc, |doc, how| {
            let found = doc.page_setups().into_iter().find(|s| s.name == name);
            assert_eq!(found.unwrap().page.placing.area, area, "{how}");
        });
    }
}

#[test]
fn what_cannot_be_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let sheet = doc.add_layout("A", Some(A3)).unwrap();
    doc.put_page_setup("Entrega", &a3(), None).unwrap();
    doc.put_page_setup("Otra", &a3(), None).unwrap();
    let long = "x".repeat(256);
    for name in ["", "  ", "a/b", "a\nb", "entrega", &long] {
        assert!(doc.put_page_setup(name, &a4(), None).is_err(), "{name:?}");
    }
    assert!(doc.put_page_setup("Otra", &a4(), Some("Entrega")).is_err());
    assert!(doc.put_page_setup("Tres", &a4(), Some("Ninguna")).is_err());
    let (mut margins, mut table, mut scale) = (a3(), a3(), a3());
    margins.page.margins = [500.0; 4];
    table.plot_styles = "c:/a.ctb".to_owned();
    scale.placing.scale = PlotScale::Ratio(0.0);
    for bad in [margins, table, scale] {
        assert!(doc.put_page_setup("Tres", &bad, None).is_err());
        assert!(doc.put_page_setup("Otra", &bad, Some("Otra")).is_err());
        assert!(doc.change_setup(&[sheet], &bad).is_err());
    }
    assert!(doc.change_setup(&[sheet, 99_999], &a4()).is_err());
    assert_eq!(given(&doc.layout(sheet).unwrap().page).page, A3);
    assert!(doc.use_page_setup(&[sheet], "Ninguna").is_err());
    assert!(doc.use_page_setup(&[sheet, 99_999], "Otra").is_err());
    assert!(doc.remove_page_setup("Ninguna").is_err());
    assert_eq!(names(&doc), ["Entrega", "Otra"]);
    assert_eq!(doc.layout(sheet).unwrap().page.setup, "");
}

#[test]
fn some_are_brought_from_another_drawing() {
    let mut source = Document::new();
    source.put_page_setup("Entrega", &a4(), None).unwrap();
    source.put_page_setup("Otra", &a3(), None).unwrap();
    let mut doc = Document::new();
    doc.put_page_setup("entrega", &a3(), None).unwrap();
    assert!(
        doc.bring_page_setups(&source, &["Otra", "Ninguna"])
            .is_err()
    );
    assert_eq!(names(&doc), ["entrega"], "all of them or none");
    let brought = doc
        .bring_page_setups(&source, &["Entrega", "Otra"])
        .unwrap();
    assert_eq!(brought, ["Entrega (2)", "Otra"]);
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["entrega", "Entrega (2)", "Otra"], "{how}");
        assert_eq!(given(&doc.page_setups()[1].page), a4(), "{how}");
    });
    assert_eq!(doc.free_setup_name("ENTREGA"), "ENTREGA (3)");
}

#[test]
fn what_we_do_not_offer_goes_with_it() {
    let mut doc = Document::new();
    let sheet = doc.add_layout("A", Some(A3)).unwrap();
    doc.put_page_setup("Entrega", &a3(), None).unwrap();
    let change = |doc: &mut Document, change: fn(&mut PlotSettings)| {
        let handle = doc.codec_setup("Entrega").unwrap().handle;
        let Some(ObjectType::PlotSettings(setup)) = doc.cad_mut().objects.get_mut(&handle) else {
            panic!("the setup")
        };
        change(setup);
    };
    change(&mut doc, |setup| {
        setup.printer_name = "Plotter.pc3".to_owned();
        setup.paper_size = "ISO_expand_A3".to_owned();
        setup.shade_plot_mode = ShadePlotMode::from_code(2);
        setup.shade_plot_dpi = 450;
        setup.flags.plot_viewport_borders = true;
    });
    let shaded = |doc: &Document| {
        let Some(ObjectType::Layout(l)) = doc.cad().objects.get(&Handle::new(sheet)) else {
            panic!("the layout")
        };
        (
            l.shade_plot_mode,
            l.shade_plot_dpi,
            l.plot_printer_name.clone(),
        )
    };
    doc.use_page_setup(&[sheet], "Entrega").unwrap();
    assert_eq!(shaded(&doc), (2, 450, "Plotter.pc3".to_owned()));
    assert_eq!(doc.layout(sheet).unwrap().page.paper_name, "ISO_expand_A3");
    // Changed, it keeps them.
    let table = GivenSetup {
        plot_styles: String::new(),
        ..a3()
    };
    doc.put_page_setup("Entrega", &table, Some("Entrega"))
        .unwrap();
    let kept = doc.codec_setup("Entrega").unwrap();
    assert!(kept.flags.plot_viewport_borders);
    assert_eq!(
        (kept.shade_plot_dpi, &*kept.printer_name),
        (450, "Plotter.pc3")
    );
    // One for model space is not one for sheets, but its name is taken.
    change(&mut doc, |setup| setup.flags.model_type = true);
    assert!(doc.page_setups().is_empty());
    assert!(doc.put_page_setup("Entrega", &a3(), None).is_err());
}
