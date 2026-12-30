//! Tests of the page of model space (a submodule of `model_page`).

use arq_geometry::Point2;

use super::*;
use crate::sheets::PageSetup;

const MILLIMETRES: i16 = 4;
const METRES: i16 = 6;

fn doc(unit: i16) -> Document {
    let mut doc = Document::new();
    let mut units = doc.units();
    units.insertion_units = unit;
    doc.set_units(units).unwrap();
    doc
}

fn a3(placing: PlotPlacing) -> GivenSetup {
    GivenSetup {
        page: PageSetup {
            size: (420.0, 297.0),
            margins: [5.0, 6.0, 7.0, 8.0],
        },
        plot_styles: "monochrome.ctb".to_owned(),
        options: PlotOptions {
            transparency: Some(false),
            ..PlotOptions::default()
        },
        placing,
        shown: None,
    }
}

fn window() -> Bounds2 {
    Bounds2::new(
        Point2::new(-10.0, 20.0).unwrap(),
        Point2::new(110.0, 90.0).unwrap(),
    )
}

fn at_a_scale() -> PlotPlacing {
    PlotPlacing {
        area: PlotArea::Window(window()),
        scale: PlotScale::Ratio(0.01),
        offset: PlotOffset::At(3.0, -4.0),
        upside_down: true,
        ..PlotPlacing::default()
    }
}

/// `doc` as it is, and as DWG and DXF give it back.
fn and_saved(doc: &Document, check: impl Fn(&Document, &str)) {
    let dir = tempfile::tempdir().unwrap();
    check(doc, "in memory");
    for name in ["modelo.dwg", "modelo.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        check(&Document::open(&path).unwrap(), name);
    }
}

fn near(placing: PlotPlacing) -> PlotPlacing {
    let scale = match placing.scale {
        PlotScale::Ratio(ratio) => PlotScale::Ratio((ratio * 1e9).round() / 1e9),
        fit => fit,
    };
    PlotPlacing { scale, ..placing }
}

#[test]
fn without_a_page_all_of_it_fits_in_the_middle() {
    let model = doc(METRES).model_layout();
    assert_eq!((model.name.as_str(), model.page.size), ("Model", None));
    assert_eq!((model.page.unit, model.page.paper), (1000.0, None));
    let placing = model.page.placing;
    assert_eq!(placing.area, PlotArea::Extents);
    assert_eq!(
        (placing.scale, placing.offset),
        (PlotScale::Fit, PlotOffset::Centred)
    );
}

#[test]
fn each_way_to_plot_it_is_kept() {
    let fitted = |area| PlotPlacing {
        area,
        scale: PlotScale::Fit,
        offset: PlotOffset::Centred,
        ..PlotPlacing::default()
    };
    for unit in [0, 1, 4, METRES] {
        for placing in [
            fitted(PlotArea::Extents),
            fitted(PlotArea::Display),
            at_a_scale(),
        ] {
            let mut doc = doc(unit);
            doc.set_model_page(&a3(placing)).unwrap();
            and_saved(&doc, |doc, how| {
                let page = doc.model_layout().page;
                assert_eq!(page.size, Some((420.0, 297.0)), "{unit} {how}");
                assert_eq!(page.margins, [5.0, 6.0, 7.0, 8.0], "{unit} {how}");
                assert_eq!(page.plot_styles, "monochrome.ctb");
                assert_eq!(page.options.transparency, Some(false));
                assert_eq!(near(page.placing), placing, "{unit} {how}");
            });
        }
    }
}

#[test]
fn a_scale_is_written_as_other_programs_read_it() {
    // 1:100 in metres: a unit is 10 mm of paper. In inches, a hundredth.
    for (unit, paper, drawing) in [(METRES, 10.0, 1.0), (4, 1.0, 100.0), (1, 1.0, 100.0)] {
        let mut doc = doc(unit);
        doc.set_model_page(&a3(at_a_scale())).unwrap();
        let layout = doc.codec_model().unwrap();
        assert!((layout.plot_scale_numerator - paper).abs() < 1e-9, "{unit}");
        assert!((layout.plot_scale_denominator - drawing).abs() < 1e-9);
        assert_eq!(layout.plot_type, WINDOW);
        assert_eq!((layout.paper_width, layout.paper_height), (297.0, 420.0));
        assert_eq!(layout.plot_rotation, 3);
    }
}

#[test]
fn the_drawings_limits_say_nothing_of_the_paper_and_stay() {
    let mut doc = doc(4);
    let id = doc.model_layout().id;
    // As large as an A3 that lies, on a page that stands.
    let limits = |doc: &Document| {
        let l = doc.codec_model().unwrap();
        (l.min_limits, l.max_limits)
    };
    let l = doc.codec_layout_mut(id).unwrap();
    (l.min_limits, l.max_limits) = ((0.0, 0.0), (420.0, 297.0));
    let mut upright = a3(at_a_scale());
    upright.page.size = (297.0, 420.0);
    doc.set_model_page(&upright).unwrap();
    assert_eq!(doc.model_layout().page.size, Some((297.0, 420.0)));
    assert_eq!(limits(&doc), ((0.0, 0.0), (420.0, 297.0)));
}

#[test]
fn an_area_we_do_not_offer_stays_until_another_is_chosen() {
    const LIMITS: i16 = 2;
    let mut doc = doc(4);
    doc.set_model_page(&a3(at_a_scale())).unwrap();
    let id = doc.model_layout().id;
    doc.codec_layout_mut(id).unwrap().plot_type = LIMITS;
    let placing = doc.model_layout().page.placing;
    assert_eq!(
        (placing.area, placing.other_area),
        (PlotArea::Extents, true)
    );
    doc.set_model_page(&a3(placing)).unwrap();
    assert_eq!(doc.codec_model().unwrap().plot_type, LIMITS);
    let shown = PlotPlacing {
        area: PlotArea::Display,
        ..placing
    };
    doc.set_model_page(&a3(shown)).unwrap();
    assert!(!doc.model_layout().page.placing.other_area);
}

#[test]
fn what_cannot_be_is_refused_and_changes_nothing() {
    let mut doc = doc(4);
    let before = doc.model_layout();
    let mut none = a3(at_a_scale());
    none.page.size = (0.0, 297.0);
    assert!(doc.set_model_page(&none).is_err());
    let mut scale = a3(at_a_scale());
    scale.placing.scale = PlotScale::Ratio(0.0);
    assert!(doc.set_model_page(&scale).is_err());
    assert!(doc.put_model_page_setup("A3", &scale).is_err());
    assert_eq!(doc.model_layout(), before);
    assert!(doc.model_page_setups().is_empty());
}

#[test]
fn its_page_setups_are_apart_from_those_of_the_sheets() {
    let mut doc = doc(METRES);
    let of_model = a3(at_a_scale());
    doc.put_model_page_setup("Modelo A3", &of_model).unwrap();
    let mut of_sheet = a3(PlotPlacing::default());
    of_sheet.page.size = (297.0, 210.0);
    doc.put_page_setup("Hoja A4", &of_sheet, None).unwrap();
    and_saved(&doc, |doc, how| {
        let names = |found: Vec<Layout>| found.into_iter().map(|s| s.name).collect::<Vec<_>>();
        assert_eq!(names(doc.model_page_setups()), ["Modelo A3"], "{how}");
        assert_eq!(names(doc.page_setups()), ["Hoja A4"], "{how}");
        let page = &doc.model_page_setups()[0].page;
        assert_eq!(near(page.placing), at_a_scale(), "{how}");
        assert_eq!(page.size, Some((420.0, 297.0)));
        assert_eq!(page.options.transparency, Some(false));
    });
    // Each name once, whichever it is of.
    assert!(doc.has_page_setup("modelo a3") && doc.has_page_setup("HOJA A4"));
    assert!(doc.put_model_page_setup("Hoja A4", &of_model).is_err());
    assert!(doc.put_page_setup("Modelo A3", &of_sheet, None).is_err());
    // Written over, it is one still.
    let shown = a3(PlotPlacing {
        area: PlotArea::Display,
        ..at_a_scale()
    });
    doc.put_model_page_setup("Modelo A3", &shown).unwrap();
    let found = doc.model_page_setups();
    assert_eq!(
        (found.len(), found[0].page.placing.area),
        (1, PlotArea::Display)
    );
}

#[test]
fn one_without_a_page_has_its_lineweights_and_its_styles() {
    let mut doc = doc(METRES);
    let handle = doc.codec_model().unwrap().handle;
    let layout = doc.codec_layout_mut(handle.value()).unwrap();
    layout.plot_flags.print_lineweights = false;
    layout.plot_flags.plot_plot_styles = false;
    assert_eq!(doc.model_layout().page.options, PlotOptions::default());
    doc.set_model_page(&a3(at_a_scale())).unwrap();
    let mut other = a3(at_a_scale());
    other.options.lineweights = false;
    other.options.plot_styles = false;
    doc.set_model_page(&other).unwrap();
    assert!(
        !doc.model_layout().page.options.lineweights,
        "as its page says"
    );
}

#[test]
fn it_is_written_as_the_models_and_no_setup_s() {
    let mut doc = doc(METRES);
    let handle = doc.codec_model().unwrap().handle;
    let layout = doc.codec_layout_mut(handle.value()).unwrap();
    layout.plot_flags.model_type = false;
    layout.plot_page_name = "Site".into();
    doc.set_model_page(&a3(at_a_scale())).unwrap();
    let model = doc.codec_model().unwrap();
    assert!(model.plot_flags.model_type);
    assert_eq!(model.plot_page_name, "", "it is no longer that one");
    // Said again, nothing is other, so its name stays.
    let layout = doc.codec_layout_mut(handle.value()).unwrap();
    layout.plot_page_name = "Site".into();
    doc.set_model_page(&a3(at_a_scale())).unwrap();
    assert_eq!(doc.codec_model().unwrap().plot_page_name, "Site");
}

#[test]
fn the_drawings_limits_do_not_turn_its_paper() {
    let mut doc = doc(MILLIMETRES);
    doc.set_model_page(&a3(at_a_scale())).unwrap();
    let handle = doc.codec_model().unwrap().handle;
    // As an A3 that stands would be: they are of the drawing.
    let layout = doc.codec_layout_mut(handle.value()).unwrap();
    (layout.min_limits, layout.max_limits) = ((0.0, 0.0), (297.0, 420.0));
    let page = doc.model_layout().page;
    assert_eq!(page.size, Some((420.0, 297.0)));
    assert_eq!(page.margins, [5.0, 6.0, 7.0, 8.0]);
}
