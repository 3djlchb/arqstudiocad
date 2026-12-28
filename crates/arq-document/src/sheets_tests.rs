//! Tests of making and changing layouts (a submodule of `sheets`).

use arq_geometry::{Bounds2, Geometry2, Line};

use super::*;
use crate::entity::PlanGeometry;
use crate::viewports::{NewViewport, ViewportChange};

const A3: PageSetup = PageSetup {
    size: (420.0, 297.0),
    margins: [5.0, 6.0, 7.0, 8.0],
};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(doc: &mut Document, from: (f64, f64), to: (f64, f64)) -> EntityId {
    let layer = doc.current_layer().id();
    let line = Line::new(p(from.0, from.1), p(to.0, to.1)).unwrap();
    doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap()
}

/// A drawing in metres with 20 by 10 of them drawn.
fn drawing() -> Document {
    let mut doc = Document::new();
    doc.cad_mut().header.insertion_units = 6;
    line(&mut doc, (0.0, 0.0), (20.0, 10.0));
    doc
}

fn names(doc: &Document) -> Vec<String> {
    doc.layouts().into_iter().map(|l| l.name).collect()
}

fn viewport(x: f64) -> NewViewport {
    NewViewport {
        edge: crate::ViewportEdge::Frame(Bounds2::new(p(x, 0.0), p(x + 100.0, 80.0))),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: true,
    }
}

/// A sheet called `A-01` in front, with a viewport and a line on it.
fn with_sheet() -> (Document, LayoutId) {
    let mut doc = drawing();
    let id = doc.add_layout("A-01", Some(A3)).unwrap();
    doc.bring_to_front(Space::Layout(id)).unwrap();
    doc.add_viewport(&viewport(10.0)).unwrap();
    line(&mut doc, (0.0, 200.0), (50.0, 200.0));
    (doc, id)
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
    (a - b).abs() < 1e-6
}

fn page_of(doc: &Document, name: &str) -> crate::layouts::Page {
    let mut all = doc.layouts().into_iter();
    all.find(|l| l.name == name).expect(name).page
}

#[test]
fn a_layout_is_added_after_the_others_on_its_page() {
    let mut doc = drawing();
    let id = doc.add_layout("A-01", Some(A3)).unwrap();
    assert_eq!(names(&doc), ["Layout1", "A-01"]);
    assert_eq!(doc.space_in_front(), Space::Model, "the caller chooses");
    assert_eq!(doc.layout_viewports(id).unwrap(), [], "none yet");
    assert!(doc.paper_linetypes(id));
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1", "A-01"], "{how}");
        let page = page_of(doc, "A-01");
        let (width, height) = page.size.expect(how);
        assert!(near(width, 420.0) && near(height, 297.0), "{how}");
        for (margin, given) in page.margins.into_iter().zip(A3.margins) {
            assert!(near(margin, given), "{how}: {:?}", page.margins);
        }
        // Its printable area starts at the origin, as AutoCAD's.
        let paper = page.paper.expect(how);
        assert!(near(paper.min().x(), -5.0) && near(paper.min().y(), -6.0));
        assert!((page.unit, page.inches) == (1.0, false), "{how}");
        assert_eq!(page.paper_name, "ISO_A3_(297.00_x_420.00_MM)", "{how}");
        assert_eq!(page.printer, "none_device", "{how}");
    });
}

#[test]
fn an_imperial_drawings_sheet_is_in_inches() {
    let mut doc = drawing();
    doc.cad_mut().header.insertion_units = 2;
    let page = PageSetup {
        size: (431.8, 279.4),
        margins: [6.35; 4],
    };
    doc.add_layout("Plan", Some(page)).unwrap();
    and_saved(&doc, |doc, how| {
        let page = page_of(doc, "Plan");
        assert!(page.inches && near(page.unit, 25.4), "{how}");
        let paper = page.paper.expect(how);
        assert!(near(paper.width(), 17.0) && near(paper.height(), 11.0));
        assert_eq!(page.paper_name, "ANSI_B_(11.00_x_17.00_Inches)");
    });
}

#[test]
fn a_page_changes_and_what_is_drawn_stays() {
    let (mut doc, id) = with_sheet();
    let viewport = doc.layout_viewports(id).unwrap()[0].clone();
    // Upright, with other margins.
    let page = PageSetup {
        size: (210.0, 297.0),
        margins: [10.0, 11.0, 12.0, 13.0],
    };
    doc.set_page(id, page).unwrap();
    let codec = doc.codec_layout(id).unwrap();
    assert_eq!((codec.paper_width, codec.plot_rotation), (210.0, 0));
    // One of one's own.
    let own = doc.add_layout("Own", Some(A3)).unwrap();
    let size = PageSetup {
        size: (500.0, 250.5),
        margins: [0.0; 4],
    };
    doc.set_page(own, size).unwrap();
    // As AutoCAD writes it: upright, and turned on it.
    let codec = doc.codec_layout(own).unwrap();
    assert_eq!((codec.paper_width, codec.plot_rotation), (250.5, 1));
    and_saved(&doc, |doc, how| {
        let read = page_of(doc, "A-01");
        assert_eq!(read.paper_name, "ISO_A4_(210.00_x_297.00_MM)", "{how}");
        let (width, height) = read.size.unwrap();
        assert!(near(width, 210.0) && near(height, 297.0), "{how}");
        for (margin, given) in read.margins.into_iter().zip(page.margins) {
            assert!(near(margin, given), "{how}: {:?}", read.margins);
        }
        assert!(near(read.paper.unwrap().min().x(), -10.0), "{how}");
        let id = doc.layouts().iter().find(|l| l.name == "A-01").unwrap().id;
        let kept = &doc.layout_viewports(id).unwrap()[0];
        assert_eq!(
            (kept.center, kept.reduction),
            (viewport.center, viewport.reduction)
        );
        let read = page_of(doc, "Own");
        let (width, height) = read.size.unwrap();
        assert!(near(width, 500.0) && near(height, 250.5), "{how}");
        assert_eq!(read.paper_name, "UserDefinedMetric_(250.50_x_500.00MM)");
    });
}

#[test]
fn a_page_read_from_a_file_changes_there_too() {
    let (doc, _) = with_sheet();
    let dir = tempfile::tempdir().unwrap();
    for how in ["antes.dwg", "antes.dxf"] {
        let path = dir.path().join(how);
        doc.save(&path).unwrap();
        let mut again = Document::open(&path).unwrap();
        let id = again.layouts()[1].id;
        let page = PageSetup {
            size: (210.0, 297.0),
            ..A3
        };
        again.set_page(id, page).unwrap();
        and_saved(&again, |doc, then| {
            let size = page_of(doc, "A-01").size;
            assert_eq!(size, Some((210.0, 297.0)), "{how}, {then}");
        });
    }
}

#[test]
fn a_paper_placed_elsewhere_keeps_its_corner_and_its_printer() {
    let (mut doc, id) = with_sheet();
    if let Some(layout) = doc.codec_layout_mut(id) {
        layout.min_limits = (1000.0, 500.0);
        layout.max_limits = (1420.0, 797.0);
        "DWG To PDF.pc3".clone_into(&mut layout.plot_printer_name);
        "monochrome.ctb".clone_into(&mut layout.plot_style_sheet);
        layout.plot_type = 1;
    }
    let page = PageSetup {
        size: (841.0, 594.0),
        margins: [5.0; 4],
    };
    doc.set_page(id, page).unwrap();
    and_saved(&doc, |doc, how| {
        let read = page_of(doc, "A-01");
        let paper = read.paper.unwrap();
        assert!(near(paper.min().x(), 1000.0) && near(paper.min().y(), 500.0));
        assert!(near(paper.width(), 841.0), "{how}");
        assert_eq!(read.printer, "DWG To PDF.pc3", "{how}");
        assert_eq!(read.plot_styles, "monochrome.ctb", "{how}");
    });
    let kind = doc.codec_layout(id).unwrap().plot_type;
    assert_eq!(kind, 1, "what it plots is not the page's");
}

#[test]
fn a_page_that_cannot_be_is_refused() {
    let (mut doc, id) = with_sheet();
    let before = page_of(&doc, "A-01");
    let page = |size, margins| PageSetup { size, margins };
    for wrong in [
        page((0.0, 297.0), [0.0; 4]),
        page((f64::NAN, 297.0), [0.0; 4]),
        page((420.0, 1e6), [0.0; 4]),
        page((420.0, 297.0), [-1.0, 0.0, 0.0, 0.0]),
        page((420.0, 297.0), [0.0, 150.0, 0.0, 150.0]),
        page((420.0, 297.0), [210.0, 0.0, 210.0, 0.0]),
    ] {
        assert!(doc.set_page(id, wrong).is_err(), "{wrong:?}");
        assert!(doc.add_layout("B", Some(wrong)).is_err(), "{wrong:?}");
    }
    assert_eq!(page_of(&doc, "A-01"), before);
    assert_eq!(names(&doc), ["Layout1", "A-01"]);
    assert!(doc.set_page(999_999, A3).is_err());
}

#[test]
fn a_layout_is_renamed_everywhere_it_is_named() {
    let (mut doc, id) = with_sheet();
    doc.rename_layout(id, "a-01").unwrap();
    doc.rename_layout(id, "Planta baja").unwrap();
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1", "Planta baja"], "{how}");
        let cad = doc.cad();
        let at = cad.header.acad_layout_dict_handle;
        let Some(ObjectType::Dictionary(entries)) = cad.objects.get(&at) else {
            panic!("{how}: the dictionary of layouts");
        };
        let mut keys: Vec<&str> = entries.entries.iter().map(|(k, _)| k.as_str()).collect();
        keys.sort_unstable();
        assert_eq!(keys, ["Layout1", "Model", "Planta baja"], "{how}");
    });
    for wrong in ["", " A", "layout1", "MODEL", "a/b", "a*", &"x".repeat(256)] {
        assert!(doc.rename_layout(id, wrong).is_err(), "{wrong:?}");
        assert!(doc.add_layout(wrong, None).is_err(), "{wrong:?}");
    }
    assert!(doc.rename_layout(999_999, "B").is_err());
}

#[test]
fn a_layout_moves_among_the_tabs() {
    let mut doc = drawing();
    let b = doc.add_layout("B", Some(A3)).unwrap();
    doc.add_layout("C", Some(A3)).unwrap();
    doc.move_layout(b, 0).unwrap();
    assert_eq!(names(&doc), ["B", "Layout1", "C"]);
    doc.move_layout(b, 9).unwrap();
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1", "C", "B"], "{how}")
    });
    assert!(doc.move_layout(999_999, 0).is_err());
}

#[test]
fn a_layout_is_deleted_with_what_is_on_it() {
    let (mut doc, id) = with_sheet();
    let first = doc.layouts()[0].id;
    let erased = line(&mut doc, (0.0, 210.0), (50.0, 210.0));
    doc.delete_entity(erased).unwrap();
    let before = doc.cad().entities().count();
    doc.delete_layout(id).unwrap();
    assert_eq!(names(&doc), ["Layout1"]);
    assert_eq!(doc.space_in_front(), Space::Model, "it was in front");
    // The line, the viewport, the sheet's own one, and the ends of its block.
    assert!(before - doc.cad().entities().count() >= 3);
    assert!(doc.delete_layout(first).is_err(), "the only one");
    assert!(doc.delete_layout(id).is_err(), "gone");
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1"], "{how}")
    });
}

#[test]
fn deleting_the_one_last_used_leaves_another_so() {
    let (mut doc, id) = with_sheet();
    let first = doc.layouts()[0].id;
    doc.bring_to_front(Space::Model).unwrap();
    doc.delete_layout(first).unwrap();
    let block = doc.space_block(Space::Layout(id)).unwrap();
    assert_eq!(block.name, "*Paper_Space");
    assert_eq!(doc.cad().header.paper_space_block_handle, block.handle);
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["A-01"], "{how}");
        let id = doc.layouts()[0].id;
        assert_eq!(doc.layout_viewports(id).unwrap().len(), 1, "{how}");
        assert_eq!(doc.entities_in(Space::Layout(id)).count(), 2, "{how}");
    });
}

/// A closed polyline round (150, 40) that clips a new viewport of the sheet
/// in front.
fn clipped(doc: &mut Document) -> (EntityId, EntityId) {
    let edge = doc
        .add_polyline(
            &[
                (p(120.0, 10.0), 0.0),
                (p(200.0, 10.0), 0.0),
                (p(160.0, 70.0), 0.0),
            ],
            true,
        )
        .unwrap();
    let id = doc.add_viewport(&viewport(110.0)).unwrap();
    if let Some(EntityType::Viewport(v)) = doc.cad_mut().get_entity_mut(Handle::new(id)) {
        v.clip_boundary_handle = Handle::new(edge);
        v.status.non_rectangular_clipping = true;
    }
    (id, edge)
}

#[test]
fn a_copy_of_a_layout_has_its_page_and_what_is_on_it() {
    let (mut doc, id) = with_sheet();
    clipped(&mut doc);
    let kept = doc.layout_viewports(id).unwrap();
    doc.enter_viewport(Some(kept[0].id)).unwrap();
    let made = doc.copy_layout(id, "A-02").unwrap();
    assert_eq!(doc.viewport_entered(), Some(kept[0].id), "as it was");
    assert!(made.left_out.is_empty());
    assert_eq!(doc.space_in_front(), Space::Layout(id), "as it was");
    let made = made.id;
    // Of its own: the first one's change does not show in it.
    let line = doc.entities_in(Space::Layout(id)).last().unwrap();
    let line = line.common().handle.value();
    doc.delete_entity(line).ok();
    let moved = ViewportChange {
        on: Some(false),
        ..Default::default()
    };
    doc.change_viewport(kept[0].id, &moved).unwrap();
    let _ = made;
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1", "A-01", "A-02"], "{how}");
        assert_eq!(page_of(doc, "A-02").size, page_of(doc, "A-01").size);
        let copy = doc.layouts()[2].id;
        let all = doc.layout_viewports(copy).unwrap();
        assert_eq!(all.len(), 2, "{how}");
        for (copy, kept) in all.iter().zip(&kept) {
            assert_eq!((copy.center, copy.width), (kept.center, kept.width));
            assert_eq!((copy.view, copy.locked, copy.on), (kept.view, true, true));
        }
        let edge = all[1].boundary.expect(how);
        assert!(
            doc.among_space(&[edge], Space::Layout(copy)) == [edge],
            "{how}: its own edge"
        );
        assert_eq!(doc.entities_in(Space::Layout(copy)).count(), 4, "{how}");
    });
}

#[test]
fn a_layout_comes_from_another_drawing_with_what_it_uses() {
    let (mut source, id) = with_sheet();
    let layer = source.create_layer("Cajetín").unwrap();
    let frame = line(&mut source, (300.0, 0.0), (400.0, 40.0));
    source.set_entity_layer(frame, layer).unwrap();
    source
        .create_block("CAJETIN", p(300.0, 0.0), &[frame])
        .unwrap();
    let (window, edge) = clipped(&mut source);
    if let Some(EntityType::Viewport(v)) = source.cad_mut().get_entity_mut(Handle::new(window)) {
        v.frozen_layers = vec![Handle::new(layer)];
    }
    // A kind that is not carried yet.
    let mut odd = acadrust::entities::Tolerance::new();
    odd.common.layer = "0".to_owned();
    source.place(EntityType::Tolerance(odd)).unwrap();
    let mut doc = drawing();
    // Here that layer has another handle.
    doc.create_layer("Otra").unwrap();
    doc.create_layer("Cajetín").unwrap();
    let made = doc.bring_layout(&source, id, "Plantilla").unwrap();
    assert_eq!(made.left_out, BTreeMap::from([("TOLERANCE".to_owned(), 1)]));
    let kept = source.layout_viewports(id).unwrap();
    and_saved(&doc, |doc, how| {
        assert_eq!(names(doc), ["Layout1", "Plantilla"], "{how}");
        assert_eq!(page_of(doc, "Plantilla").size, Some((420.0, 297.0)));
        let id = doc.layouts()[1].id;
        let all = doc.layout_viewports(id).unwrap();
        assert_eq!(all.len(), 2, "{how}");
        assert_eq!(
            (all[0].view, all[0].reduction),
            (kept[0].view, kept[0].reduction)
        );
        let frozen = &all[1].frozen_layers;
        let frozen: Vec<String> = frozen
            .iter()
            .map(|l| doc.layer(*l).expect(how).name().to_owned())
            .collect();
        assert_eq!(frozen, ["Cajetín"], "{how}");
        assert!(
            all[1].boundary.is_some() && all[0].boundary.is_none(),
            "{how}"
        );
        // The block with its line, two lines, two viewports.
        assert_eq!(doc.entities_in(Space::Layout(id)).count(), 5, "{how}");
        assert!(doc.block_names().iter().any(|n| n == "CAJETIN"), "{how}");
    });
    let _ = edge;
    assert!(doc.bring_layout(&source, id, "plantilla").is_err(), "taken");
    assert!(doc.bring_layout(&source, 999_999, "X").is_err());
}

#[test]
fn the_papers_are_known_by_their_size() {
    assert_eq!(paper_of((420.0, 297.0)).map(|p| p.name), Some("A3"));
    assert_eq!(paper_of((594.2, 841.1)).map(|p| p.name), Some("A1"));
    assert_eq!(paper_of((300.0, 420.0)), None);
    for paper in PAPERS {
        assert!(paper.size.0 < paper.size.1, "{}", paper.name);
        assert_eq!(paper_of(paper.size), Some(&paper).copied().as_ref());
    }
}

#[test]
fn a_layout_names_a_plot_style_table_and_is_shown_with_it() {
    let (mut doc, id) = with_sheet();
    let other = doc.add_layout("A-02", None).unwrap();
    let before = doc.layout(id).unwrap().page;
    assert!(before.plot_styles.is_empty() && !before.plot_styles_shown);
    doc.set_plot_styles(&[id, other], " Láminas 1-100.ctb ")
        .unwrap();
    doc.show_plot_styles(id, true).unwrap();
    and_saved(&doc, |doc, how| {
        let said = |id| {
            let page = doc.layout(id).unwrap().page;
            (page.plot_styles, page.plot_styles_shown)
        };
        let name = "Láminas 1-100.ctb".to_owned();
        assert_eq!(said(id), (name.clone(), true), "{how}");
        assert_eq!(said(other), (name, false), "{how}");
        let page = doc.layout(id).unwrap().page;
        assert_eq!(
            (page.size, page.paper),
            (before.size, before.paper),
            "{how}"
        );
    });
    // A page given later to one without it leaves it shown.
    doc.show_plot_styles(other, true).unwrap();
    doc.set_page(other, A3).unwrap();
    assert!(doc.layout(other).unwrap().page.plot_styles_shown);
    doc.set_plot_styles(&[id], "").unwrap();
    doc.show_plot_styles(id, false).unwrap();
    assert_eq!(doc.layout(id).unwrap().page, before);
}

#[test]
fn a_tables_name_that_is_no_files_or_a_layout_that_is_not_changes_nothing() {
    let (mut doc, id) = with_sheet();
    let before = doc.layout(id).unwrap();
    for wrong in ["C:\\tables\\a.ctb", "../a.ctb", "a\n.ctb", &"a".repeat(256)] {
        assert_eq!(
            doc.set_plot_styles(&[id], wrong),
            Err(DocumentError::InvalidTableName(wrong.to_owned()))
        );
    }
    assert!(doc.set_plot_styles(&[id, 999_999], "a.ctb").is_err());
    assert!(doc.show_plot_styles(999_999, true).is_err());
    assert_eq!(doc.layout(id).unwrap(), before);
}
