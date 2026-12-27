//! Tests of layouts (a submodule of `layouts`).

use std::f64::consts::FRAC_PI_6;

use acadrust::entities::{Circle, ViewportRenderMode, ViewportStatusFlags};
use acadrust::types::Vector3;

use super::*;

/// An A1 sheet, "A-01", after the new drawing's own, with a viewport at
/// 1:50 of a drawing in metres, clipped, locked and with a layer frozen;
/// and one turned off.
fn sheet() -> (Document, LayoutId, LayerId) {
    let mut doc = Document::new();
    let frozen = doc.create_layer("Muebles").unwrap();
    let cad = doc.cad_mut();
    cad.header.insertion_units = 6;
    let id = cad.add_layout("A-01").unwrap();
    let Some(ObjectType::Layout(layout)) = cad.objects.get_mut(&id) else {
        panic!("no layout")
    };
    (layout.paper_width, layout.paper_height) = (841.0, 594.0);
    layout.plot_paper_units = 1;
    layout.paper_size = "ISO_A1_(841.00_x_594.00_MM)".to_owned();
    layout.plot_printer_name = "DWG To PDF.pc3".to_owned();
    layout.plot_style_sheet = "monochrome.ctb".to_owned();
    (layout.plot_margin_left, layout.plot_margin_right) = (5.0, 7.0);
    (layout.plot_margin_bottom, layout.plot_margin_top) = (17.0, 19.0);
    let circle = Circle::from_center_radius(Vector3::new(160.0, 125.0, 0.0), 100.0);
    let edge = cad
        .add_entity_to_layout(EntityType::Circle(circle), "A-01")
        .unwrap();

    let mut view = Viewport::with_size(Vector3::new(160.0, 125.0, 0.0), 300.0, 215.0);
    view.id = 2;
    view.view_height = 10.75;
    view.view_center = Vector3::new(4.0, 3.0, 0.0);
    view.view_target = Vector3::new(1.0, 2.0, 0.0);
    view.twist_angle = FRAC_PI_6;
    view.render_mode = ViewportRenderMode::HiddenLine;
    view.frozen_layers = vec![Handle::new(frozen)];
    view.clip_boundary_handle = edge;
    view.status = ViewportStatusFlags {
        locked: true,
        non_rectangular_clipping: true,
        ..ViewportStatusFlags::default_on()
    };
    cad.add_entity_to_layout(EntityType::Viewport(Box::new(view)), "A-01")
        .unwrap();

    let mut off = Viewport::with_size(Vector3::new(500.0, 125.0, 0.0), 100.0, 80.0);
    off.id = 3;
    off.status.is_off = true;
    cad.add_entity_to_layout(EntityType::Viewport(Box::new(off)), "A-01")
        .unwrap();
    (doc, id.value(), frozen)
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

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-9
}

fn corners(page: &Page) -> [f64; 4] {
    let paper = page.paper.expect("a paper");
    let (min, max) = (paper.min(), paper.max());
    [min.x(), min.y(), max.x(), max.y()]
}

/// A page read from a codec layout of `width` by `height` millimetres,
/// margins 1, 2, 3 and 4 (left, bottom, right, top).
fn page(width: f64, height: f64, change: impl FnOnce(&mut CodecLayout)) -> Page {
    let mut layout = CodecLayout::new("A-01");
    (layout.paper_width, layout.paper_height) = (width, height);
    layout.plot_paper_units = 1;
    (layout.plot_margin_left, layout.plot_margin_bottom) = (1.0, 2.0);
    (layout.plot_margin_right, layout.plot_margin_top) = (3.0, 4.0);
    change(&mut layout);
    read_layout(&layout).page
}

#[test]
fn a_new_drawing_has_one_sheet_without_a_page() {
    let doc = Document::new();
    let layouts = doc.layouts();
    let names: Vec<&str> = layouts.iter().map(|l| l.name.as_str()).collect();
    assert_eq!(names, ["Layout1"], "Model is not among them");
    assert_eq!((layouts[0].page.size, layouts[0].page.paper), (None, None));
    assert_eq!(doc.layout_viewports(layouts[0].id), Some(Vec::new()));
    assert_eq!(doc.space_in_front(), Space::Model);
}

#[test]
fn a_sheet_and_its_page_are_read_from_dwg_and_dxf() {
    let (doc, id, _) = sheet();
    and_saved(&doc, |doc, from| {
        let layouts = doc.layouts();
        let names: Vec<&str> = layouts.iter().map(|l| l.name.as_str()).collect();
        assert_eq!(names, ["Layout1", "A-01"], "{from}: in the tabs' order");
        assert_eq!(doc.layout(id).as_ref(), Some(&layouts[1]), "{from}");
        let page = &layouts[1].page;
        assert_eq!(page.size, Some((841.0, 594.0)), "{from}");
        assert_eq!(page.margins, [5.0, 17.0, 7.0, 19.0], "{from}");
        assert_eq!(corners(page), [-5.0, -17.0, 836.0, 577.0], "{from}");
        assert_eq!((page.unit, page.inches), (1.0, false), "{from}");
        assert_eq!(page.paper_name, "ISO_A1_(841.00_x_594.00_MM)", "{from}");
        assert_eq!(page.printer, "DWG To PDF.pc3", "{from}");
        assert_eq!(page.plot_styles, "monochrome.ctb", "{from}");
    });
}

#[test]
fn a_sheets_viewports_are_read_without_its_own() {
    let (doc, id, frozen) = sheet();
    and_saved(&doc, |doc, from| {
        let found = doc.layout_viewports(id).unwrap();
        assert_eq!(found.len(), 2, "{from}");
        let view = &found[0];
        assert_eq!(
            (view.center, view.width, view.height),
            ((160.0, 125.0), 300.0, 215.0),
            "{from}"
        );
        assert_eq!(view.view.direction, [0.0, 0.0, 1.0], "{from}");
        assert_eq!(view.view.target, [1.0, 2.0, 0.0], "{from}");
        assert_eq!(view.view.center, (4.0, 3.0), "{from}");
        assert!(near(view.view.height, 10.75), "{from}");
        assert!(near(view.view.twist, FRAC_PI_6), "{from}");
        assert!(near(view.factor().unwrap(), 20.0), "{from}");
        assert!(near(view.reduction.unwrap(), 50.0), "{from}: 1:50");
        assert!(view.on && view.locked && !view.perspective, "{from}");
        assert_eq!(view.visual_style, "hidden", "{from}");
        assert_eq!(view.frozen_layers, [frozen], "{from}");
        let edge = view.boundary.expect("a boundary");
        assert_eq!(doc.entity(edge).unwrap().kind(), "CIRCLE", "{from}");
        assert!(!found[1].on, "{from}: turned off");
        assert!(!found[1].locked && found[1].boundary.is_none(), "{from}");
    });
}

#[test]
fn a_scale_needs_the_drawings_units() {
    let (mut doc, id, _) = sheet();
    for (insunits, reduction) in [(4, Some(0.05)), (5, Some(0.5)), (0, None)] {
        doc.cad_mut().header.insertion_units = insunits;
        let view = &doc.layout_viewports(id).unwrap()[0];
        assert!(near(view.factor().unwrap(), 20.0));
        match reduction {
            Some(wanted) => assert!(near(view.reduction.unwrap(), wanted), "{insunits}"),
            None => assert_eq!(view.reduction, None),
        }
    }
}

#[test]
fn a_view_without_height_has_no_scale() {
    let (mut doc, id, _) = sheet();
    let view = doc.layout_viewports(id).unwrap()[0].id;
    let Some(EntityType::Viewport(v)) = doc.cad_mut().get_entity_mut(Handle::new(view)) else {
        panic!("no viewport")
    };
    v.view_height = 0.0;
    let view = &doc.layout_viewports(id).unwrap()[0];
    assert_eq!((view.factor(), view.reduction), (None, None));
}

#[test]
fn a_page_turns_with_its_margins() {
    // The drawing is turned counterclockwise on the paper, so the paper's
    // bottom is the sheet's left at 90 degrees, and its top at 270.
    for (rotation, size, margins) in [
        (0, (210.0, 297.0), [1.0, 2.0, 3.0, 4.0]),
        (1, (297.0, 210.0), [2.0, 3.0, 4.0, 1.0]),
        (2, (210.0, 297.0), [3.0, 4.0, 1.0, 2.0]),
        (3, (297.0, 210.0), [4.0, 1.0, 2.0, 3.0]),
    ] {
        let page = page(210.0, 297.0, |l| l.plot_rotation = rotation);
        assert_eq!(page.size, Some(size), "{rotation}");
        assert_eq!(page.margins, margins, "{rotation}");
        let [left, bottom, right, top] = corners(&page);
        assert_eq!((left, bottom), (-margins[0], -margins[1]), "{rotation}");
        assert_eq!((right - left, top - bottom), size, "{rotation}");
    }
}

#[test]
fn a_sheets_limits_say_where_its_paper_is() {
    // Plotted by its extents: the paper is not at the origin.
    let moved = page(210.0, 297.0, |l| {
        l.plot_rotation = 1;
        (l.min_limits, l.max_limits) = ((-15.2, -3.4), (281.8, 206.6));
    });
    assert_eq!(corners(&moved)[..2], [-15.2, -3.4]);
    assert_eq!(moved.size, Some((297.0, 210.0)));
    // ProgeCAD's: it says 90 degrees, and lies as the paper does.
    let still = page(594.0, 420.0, |l| {
        l.plot_rotation = 1;
        (l.min_limits, l.max_limits) = ((-1.0, -2.0), (593.0, 418.0));
    });
    assert_eq!(still.size, Some((594.0, 420.0)));
    assert_eq!(still.margins, [1.0, 2.0, 3.0, 4.0]);
    assert_eq!(corners(&still), [-1.0, -2.0, 593.0, 418.0]);
    // And one turned that does not say so.
    let turned = page(594.0, 420.0, |l| {
        (l.min_limits, l.max_limits) = ((-2.0, -3.0), (418.0, 591.0));
    });
    assert_eq!(turned.size, Some((420.0, 594.0)));
    // Limits that are not the paper's say nothing.
    let other = page(210.0, 297.0, |l| l.max_limits = (12.0, 9.0));
    assert_eq!(corners(&other), [-1.0, -2.0, 209.0, 295.0]);
}

#[test]
fn a_sheet_in_inches_or_at_a_scale_has_its_own_unit() {
    let inches = page(279.4, 215.9, |l| {
        l.plot_paper_units = 0;
        (l.min_limits, l.max_limits) = ((-0.25, -0.5), (10.75, 8.0));
    });
    assert_eq!((inches.unit, inches.inches), (25.4, true));
    let [left, bottom, right, top] = corners(&inches);
    assert!(near(left, -0.25) && near(bottom, -0.5) && near(right, 10.75) && near(top, 8.0));
    // Plotted at 1:100, each unit is a hundredth of a millimetre.
    let scaled = page(210.0, 297.0, |l| l.plot_scale_denominator = 100.0);
    assert!(near(scaled.unit, 0.01));
    let [left, _, right, _] = corners(&scaled);
    assert!(near(left, -100.0) && near(right, 20900.0));
    // A scale of nothing is no scale.
    assert_eq!(
        page(210.0, 297.0, |l| l.plot_scale_denominator = 0.0).unit,
        1.0
    );
}

#[test]
fn a_page_without_a_size_has_no_paper() {
    for (width, height) in [(0.0, 0.0), (210.0, 0.0), (-1.0, 5.0), (f64::NAN, 5.0)] {
        let page = page(width, height, |_| {});
        assert_eq!((page.size, page.paper), (None, None), "{width} {height}");
    }
}

#[test]
fn the_tab_in_front_is_the_one_saved() {
    let (mut doc, _, _) = sheet();
    doc.cad_mut().header.show_model_space = false;
    let first = doc.layouts()[0].id;
    and_saved(&doc, |doc, from| {
        assert_eq!(doc.space_in_front(), Space::Layout(first), "{from}");
    });
}

/// The kinds of what is drawn in `space`.
fn kinds(doc: &Document, space: Space) -> Vec<String> {
    doc.entities_in(space)
        .map(|e| {
            let id = e.common().handle.value();
            doc.entity(id).expect("an entity").kind().to_owned()
        })
        .collect()
}

#[test]
fn another_tab_brought_to_the_front_is_saved_so() {
    let (mut doc, id, _) = sheet();
    let first = doc.layouts()[0].id;
    let other = doc.sample_sheet("A-02", (420.0, 297.0));
    doc.sample_line_on(other, (0.0, 0.0), (1.0, 1.0));
    doc.sample_circle_on(first, (5.0, 5.0), 2.0);
    let drawn = |doc: &Document| [first, id, other].map(|l| kinds(doc, Space::Layout(l)));
    let wanted = drawn(&doc);
    assert!(wanted.iter().all(|kinds| !kinds.is_empty()));
    let names = |doc: &Document| -> Vec<_> { doc.layouts().into_iter().map(|l| l.name).collect() };
    assert_eq!(doc.space_in_front(), Space::Model);
    for front in [id, other, first] {
        doc.bring_to_front(Space::Layout(front)).unwrap();
        and_saved(&doc, |saved, from| {
            assert_eq!(saved.space_in_front(), Space::Layout(front), "{from}");
            // Each sheet keeps what is on it, but for the viewport a file
            // adds to one never seen: its own.
            for (got, wanted) in drawn(saved).iter().zip(&wanted) {
                let ends = got.ends_with(wanted);
                assert!(ends, "{from}, {front}: {got:?}, not {wanted:?}");
            }
            assert_eq!(names(saved), names(&doc), "{from}: the tabs' order");
        });
    }
    doc.bring_to_front(Space::Model).unwrap();
    and_saved(&doc, |doc, from| {
        assert_eq!(doc.space_in_front(), Space::Model, "{from}");
    });
    assert!(doc.bring_to_front(Space::Layout(999_999)).is_err());
    assert_eq!(doc.space_in_front(), Space::Model, "as it was");
}

#[test]
fn how_a_sheet_is_seen_is_kept_with_it() {
    let (mut doc, id, _) = sheet();
    // Its own viewport, which a file always has for a sheet once seen.
    let own = Viewport::new();
    let mut fresh = Document::new();
    let layout = fresh.layouts()[0].id;
    fresh
        .cad_mut()
        .add_entity_to_layout(EntityType::Viewport(Box::new(own)), "Layout1")
        .unwrap();
    assert_eq!(fresh.sheet_view(layout), None, "never seen");
    doc.keep_sheet_view(id, (400.0, 300.0), 1000.0, 700.0)
        .unwrap();
    and_saved(&doc, |doc, from| {
        let ((x, y), height) = doc.sheet_view(id).expect("kept");
        assert!(
            near(x, 400.0) && near(y, 300.0) && near(height, 700.0),
            "{from}"
        );
        assert_eq!(
            doc.layout_viewports(id).unwrap().len(),
            2,
            "{from}: no more"
        );
    });
    let kept = doc.sheet_view(id);
    for (width, height) in [(0.0, 1.0), (1.0, f64::NAN)] {
        assert!(doc.keep_sheet_view(id, (0.0, 0.0), width, height).is_err());
    }
    assert!(doc.keep_sheet_view(0, (0.0, 0.0), 1.0, 1.0).is_err());
    assert_eq!(doc.sheet_view(id), kept);
}

#[test]
fn each_space_has_its_own_objects() {
    let (mut doc, id, _) = sheet();
    let p = |x, y| Point2::new(x, y).unwrap();
    let line = doc
        .add_polyline(&[(p(0.0, 0.0), 0.0), (p(1.0, 0.0), 0.0)], false)
        .unwrap();
    let on_paper = doc.sample_circle_on(id, (10.0, 10.0), 3.0);
    let ids = [on_paper, line, 999_999];
    assert_eq!(doc.among_space(&ids, Space::Model), [line]);
    assert_eq!(doc.among_space(&ids, Space::Layout(id)), [on_paper]);
    assert!(doc.among_space(&ids, Space::Layout(999_999)).is_empty());
    assert_eq!(kinds(&doc, Space::Model), ["LWPOLYLINE"]);
    assert_eq!(kinds(&doc, Space::Layout(999_999)), [""; 0]);
}

#[test]
fn a_viewports_edge_is_drawn_unless_it_is_clipped() {
    let (doc, id, _) = sheet();
    let sight = doc.sheet_sight(id).unwrap();
    let drawn = doc.drawing_all_with_styles(&sight);
    let edges = |id: EntityId| {
        drawn
            .iter()
            .find(|(own, _)| own.id == id)
            .map_or(0, |(_, items)| items.len())
    };
    let found = doc.layout_viewports(id).unwrap();
    assert_eq!(edges(found[0].id), 0, "its circle is its edge");
    assert_eq!(edges(found[1].id), 4, "its four sides");
    let own = doc.sheet(id).unwrap().1.entity_handles[1].value();
    assert_ne!(own, found[0].id);
    let all: usize = drawn.iter().map(|(_, items)| items.len()).sum();
    assert_eq!(all, 1 + 4, "nothing for the sheet's own");
}

#[test]
fn a_viewports_shape_is_its_boundarys() {
    let (doc, id, _) = sheet();
    let found = doc.layout_viewports(id).unwrap();
    let shape = doc.viewport_shape(found[0].id).expect("the circle");
    let at = |x, y| Point2::new(x, y).unwrap();
    assert!(shape.contains(at(160.0, 125.0)) && shape.contains(at(250.0, 125.0)));
    assert!(!shape.contains(at(240.0, 205.0)), "a corner of its box");
    assert!(near(shape.bounds().width(), 200.0));
    assert_eq!(doc.viewport_shape(found[1].id), None, "a rectangle");
    assert_eq!(doc.viewport_shape(id), None, "no viewport");
}

#[test]
fn paper_linetypes_are_told_by_each_layout() {
    let (mut doc, id, _) = sheet();
    doc.cad_mut().header.paper_space_linetype_scaling = false;
    doc.sample_paper_linetypes(id, false);
    assert!(!doc.paper_linetypes(id));
    doc.sample_paper_linetypes(id, true);
    let first = doc.layouts()[0].id;
    doc.sample_paper_linetypes(first, false);
    and_saved(&doc, |doc, from| {
        assert!(doc.paper_linetypes(id), "{from}");
        assert!(!doc.paper_linetypes(first), "{from}");
    });
    assert!(!doc.paper_linetypes(999_999));
}

#[test]
fn model_and_what_is_not_a_layout_are_refused() {
    let (doc, _, _) = sheet();
    let model = doc
        .codec_layouts()
        .find(|l| doc.sheet_block(l).is_none())
        .expect("Model's own")
        .handle
        .value();
    for id in [model, 0, 999_999] {
        assert_eq!(doc.layout(id), None, "{id}");
        assert_eq!(doc.layout_viewports(id), None, "{id}");
    }
}
