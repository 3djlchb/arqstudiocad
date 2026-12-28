//! Tests of the list of scales (a submodule of `scale_list`).

use acadrust::objects::{ObjectContextData, ObjectContextKind};
use acadrust::types::DxfVersion;
use arq_geometry::{Bounds2, Geometry2, Line, Point2};

use super::*;
use crate::entity::{EntityId, PlanGeometry};
use crate::layouts::Space;
use crate::viewports::{NewViewport, ViewportChange, ViewportEdge};

fn drawing(units: i16) -> Document {
    let mut doc = Document::new();
    doc.cad_mut().header.insertion_units = units;
    doc.cad_mut().header.measurement = i16::from(!matches!(units, 1 | 2));
    doc
}

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// `drawing` with a line of so many units, a sheet of 420 by 297 mm in
/// front and a viewport on it.
fn with_viewport(units: i16, long: f64) -> (Document, EntityId) {
    let mut doc = drawing(units);
    let layer = doc.current_layer().id();
    let line = Line::new(p(0.0, 0.0), p(long, long / 2.0)).unwrap();
    doc.add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap();
    let cad = doc.cad_mut();
    let id = cad.add_layout("A-01").unwrap();
    if let Some(ObjectType::Layout(layout)) = cad.objects.get_mut(&id) {
        (layout.paper_width, layout.paper_height) = (420.0, 297.0);
        layout.plot_paper_units = 1;
    }
    doc.bring_to_front(Space::Layout(id.value())).unwrap();
    let made = NewViewport {
        edge: ViewportEdge::Frame(Bounds2::new(p(0.0, 0.0), p(400.0, 200.0))),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    };
    let id = doc.add_viewport(&made).unwrap();
    (doc, id)
}

/// Puts scales as another program keeps them, one unit of paper in
/// `measure` of the unit. Returns their objects.
fn foreign(doc: &mut Document, scales: &[(&str, f64, f64)]) -> Vec<u64> {
    let list = doc.ensure_scale_dictionary();
    let mut made = Vec::new();
    for (n, (name, paper, drawing)) in scales.iter().enumerate() {
        let handle = doc.cad_mut().allocate_handle();
        let mut scale = Scale::new(name, *paper, *drawing);
        (scale.handle, scale.owner_handle) = (handle, list);
        let cad = doc.cad_mut();
        cad.objects.insert(handle, ObjectType::Scale(scale));
        if let Some(ObjectType::Dictionary(list)) = cad.objects.get_mut(&list) {
            list.add_entry(format!("A{n}"), handle);
        }
        made.push(handle.value());
    }
    made
}

/// Gives a new line a look at `scale`, as an annotative object has.
fn annotate(doc: &mut Document, scale: u64) -> EntityId {
    let layer = doc.current_layer().id();
    let line = Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    let line = doc
        .add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap();
    let cad = doc.cad_mut();
    let handle = cad.allocate_handle();
    let mut looks = Dictionary::new();
    (looks.handle, looks.owner) = (handle, Handle::new(line));
    let leaf = cad.allocate_handle();
    looks.add_entry("*A1", leaf);
    cad.objects.insert(handle, ObjectType::Dictionary(looks));
    let data = ObjectContextData {
        handle: leaf,
        owner_handle: handle,
        reactors: vec![handle],
        xdictionary_handle: None,
        class_version: 4,
        has_file_to_extension_dictionary: true,
        uses_legacy_mleader_context_base: false,
        is_default: true,
        scale: Handle::new(scale),
        kind: ObjectContextKind::AnnotScale,
    };
    cad.objects
        .insert(leaf, ObjectType::ObjectContextData(Box::new(data)));
    line
}

fn numbers_of(doc: &Document, name: &str) -> (f64, f64) {
    let list = doc.scale_list();
    let found = list.scales.iter().find(|s| s.name == name);
    let scale = found.unwrap_or_else(|| panic!("no {name}"));
    (scale.paper, scale.drawing)
}

fn rows(doc: &Document) -> Vec<ScaleRow> {
    let list = doc.scale_list();
    list.scales.iter().map(ListedScale::row).collect()
}

fn kept(doc: &Document) -> Vec<(u64, String, f64, f64)> {
    let of = |s: &&Scale| {
        let (paper, drawing) = (s.paper_units, s.drawing_units);
        (s.handle.value(), s.name.clone(), paper, drawing)
    };
    doc.kept_scales().iter().map(of).collect()
}

#[test]
fn the_list_is_configured_by_the_unit() {
    for (units, hundred, ten, double) in [
        (4, (1.0, 100.0), (1.0, 10.0), (2.0, 1.0)),
        (5, (10.0, 100.0), (10.0, 10.0), (20.0, 1.0)),
        (6, (1000.0, 100.0), (1000.0, 10.0), (2000.0, 1.0)),
    ] {
        let doc = drawing(units);
        let list = doc.scale_list();
        assert!(list.configured);
        assert_eq!(list.scales.len(), 28);
        assert_eq!(numbers_of(&doc, "1:100"), hundred, "{units}");
        assert_eq!(numbers_of(&doc, "1:10"), ten, "{units}");
        assert_eq!(numbers_of(&doc, "2:1"), double, "{units}");
        assert!(list.scales.iter().all(|s| s.id.is_none() && !s.in_use()));
        for scale in &list.scales {
            let (a, b) = sides(&scale.name).unwrap();
            assert!(same(scale.reduction, b / a), "{}", scale.name);
            let read = scale.drawing / scale.paper * list.measure;
            assert!(same(read, scale.reduction), "{}", scale.name);
        }
    }
    // A quarter of an inch for a foot, in inches and in feet.
    let quarter = "1/4\" = 1'-0\"";
    assert_eq!(numbers_of(&drawing(1), quarter), (0.25, 12.0));
    assert_eq!(numbers_of(&drawing(2), quarter), (0.25, 1.0));
    assert_eq!(drawing(1).scale_list().scales.len(), 22);
}

#[test]
fn the_scales_offered_are_those_of_the_list_once_each() {
    let names = |doc: &Document| -> Vec<String> {
        doc.usual_scales().into_iter().map(|s| s.name).collect()
    };
    let mut doc = drawing(6);
    assert_eq!(names(&doc).len(), 28);
    assert!(names(&doc).contains(&"1:750".to_owned()));
    // Those of the other system came with it and nobody chose them; a
    // second one of the same number says nothing new.
    foreign(
        &mut doc,
        &[
            ("1:1", 1.0, 1.0),
            ("1/4\" = 1'-0\"", 0.25, 12.0),
            ("1:33", 1000.0, 33.0),
            ("Detail", 1000.0, 50.0),
        ],
    );
    let offered = names(&doc);
    assert_eq!(offered.len(), 29);
    assert!(offered.contains(&"1:33".to_owned()));
    assert!(
        !offered
            .iter()
            .any(|name| name.contains('"') || name == "1:48")
    );
    // Edited, what is in it is all there is.
    let left = [ScaleRow {
        id: None,
        name: "1/4\" = 1'-0\"".to_owned(),
        paper: 1000.0,
        drawing: 48.0,
    }];
    doc.set_scale_list(&left).unwrap();
    assert_eq!(names(&doc), ["1:48"]);
}

#[test]
fn a_viewport_brings_its_scale_and_the_list_is_written() {
    // 20 by 10 metres in a frame of 400 by 200: at 1:50 in any unit.
    for (units, long, fifty) in [
        (4, 20_000.0, (1.0, 50.0)),
        (5, 2_000.0, (10.0, 50.0)),
        (6, 20.0, (1000.0, 50.0)),
    ] {
        let (mut doc, id) = with_viewport(units, long);
        assert_eq!(kept(&doc).len(), 28, "{units}");
        assert_eq!(numbers_of(&doc, "1:50"), fifty);
        let to = |reduction| ViewportChange {
            reduction: Some(reduction),
            ..ViewportChange::default()
        };
        let before = kept(&doc);
        doc.change_viewport(id, &to(10.0)).unwrap();
        assert_eq!(kept(&doc), before);
        let list = doc.scale_list();
        let users = |name: &str| {
            let of = list.scales.iter().find(|s| s.name == name);
            of.map(|s| (s.annotations, s.viewports))
        };
        assert_eq!((users("1:10"), users("1:50")), (Some((0, 1)), Some((0, 0))));
        // One that is not there is added; the others stay the same objects.
        doc.change_viewport(id, &to(33.0)).unwrap();
        assert_eq!(kept(&doc).len(), 29);
        assert!(before.iter().all(|scale| kept(&doc).contains(scale)));
        assert!(same(numbers_of(&doc, "1:33").1, 33.0));
        // A zoom through it is no scale of the list.
        let zoom = ViewportChange {
            factor: Some(0.123),
            ..ViewportChange::default()
        };
        doc.change_viewport(id, &zoom).unwrap();
        assert_eq!(kept(&doc).len(), 29);
    }
}

#[test]
fn shown_whole_again_its_scale_is_in_the_list() {
    let (mut doc, id) = with_viewport(6, 20.0);
    let to = |reduction, whole| ViewportChange {
        reduction,
        whole,
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &to(Some(10.0), false)).unwrap();
    let ten: Vec<ScaleRow> = rows(&doc)
        .into_iter()
        .filter(|r| r.name == "1:10")
        .collect();
    doc.set_scale_list(&ten).unwrap();
    doc.change_viewport(id, &to(None, true)).unwrap();
    let names: Vec<String> = kept(&doc).into_iter().map(|s| s.1).collect();
    assert_eq!(names, ["1:10", "1:50"]);
}

#[test]
fn a_viewport_without_units_brings_none() {
    let (doc, _) = with_viewport(0, 20.0);
    assert!(kept(&doc).is_empty());
}

#[test]
fn one_metre_at_1_10_in_centimetres_measures_a_tenth_on_the_sheet() {
    let (mut doc, id) = with_viewport(5, 2_000.0);
    assert_eq!(numbers_of(&doc, "1:10"), (10.0, 10.0));
    let change = ViewportChange {
        reduction: Some(10.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &change).unwrap();
    let Space::Layout(layout) = doc.current_space() else {
        panic!("a sheet")
    };
    let all = doc.layout_viewports(layout).unwrap();
    let factor = all.iter().find(|v| v.id == id).unwrap().factor().unwrap();
    assert!((100.0 * factor - 100.0).abs() < 1e-9);
    // Which is what the numbers of the scale say too.
    let (paper, drawing) = numbers_of(&doc, "1:10");
    assert!(same(factor, paper / drawing));
}

#[test]
fn it_is_edited_whole_or_not_at_all() {
    let mut doc = drawing(6);
    let all = rows(&doc);
    let new = |name: &str, paper: f64, drawing: f64| ScaleRow {
        id: None,
        name: name.to_owned(),
        paper,
        drawing,
    };
    for wrong in [
        new("", 1.0, 1.0),
        new("  ", 1.0, 1.0),
        new("1:30", 1000.0, 30.0),
        new("a", 0.0, 1.0),
        new("a", 1.0, -1.0),
        new("a", f64::NAN, 1.0),
        new("a", 1.0, f64::INFINITY),
        ScaleRow {
            id: Some(0xFFFF),
            ..new("a", 1.0, 1.0)
        },
    ] {
        let mut rows = all.clone();
        rows.push(wrong.clone());
        assert!(doc.set_scale_list(&rows).is_err(), "{wrong:?}");
        assert!(kept(&doc).is_empty());
    }
    let mut less: Vec<ScaleRow> = all.into_iter().filter(|r| r.name != "1:16").collect();
    less.push(new(" Detail ", 1000.0, 3.0));
    doc.set_scale_list(&less).unwrap();
    let list = doc.scale_list();
    assert_eq!(list.scales.len(), 28);
    assert!(!list.scales.iter().any(|s| s.name == "1:16"));
    assert_eq!(numbers_of(&doc, "Detail"), (1000.0, 3.0));
    // Changed, it is the same object.
    let mut rows = rows(&doc);
    let detail = rows.iter_mut().find(|r| r.name == "Detail").unwrap();
    let id = detail.id;
    (detail.name, detail.drawing) = ("Joint".to_owned(), 4.0);
    doc.set_scale_list(&rows).unwrap();
    let joint = doc.scale_list().scales.into_iter().find(|s| s.id == id);
    assert_eq!(
        joint.map(|s| (s.name, s.reduction)),
        Some(("Joint".to_owned(), 4.0))
    );
    rows.push(rows[0].clone());
    assert!(doc.set_scale_list(&rows).is_err());
    // An empty one is one too.
    doc.set_scale_list(&[]).unwrap();
    assert!(doc.scale_list().scales.is_empty() && kept(&doc).is_empty());
}

#[test]
fn one_in_use_is_neither_changed_nor_removed() {
    let (mut doc, _) = with_viewport(6, 20.0);
    let all = rows(&doc);
    let at = all.iter().position(|r| r.name == "1:50").unwrap();
    let mut gone = all.clone();
    gone.remove(at);
    let mut renamed = all.clone();
    renamed[at].name = "Plan".to_owned();
    let mut other = all.clone();
    other[at].drawing = 51.0;
    let before = kept(&doc);
    for rows in [gone, renamed, other] {
        assert!(doc.set_scale_list(&rows).is_err());
        assert_eq!(kept(&doc), before);
    }
    doc.set_scale_list(&all[at..=at]).unwrap();
    assert_eq!(kept(&doc).len(), 1);
}

#[test]
fn a_list_of_other_units_is_read_by_its_names() {
    // Another program's own, all in millimetres, in a drawing in metres.
    let theirs = [
        ("1:1", 1.0, 1.0),
        ("1:50", 1.0, 50.0),
        ("1-100", 1.0, 100.0),
    ];
    let mut doc = drawing(6);
    let ids = foreign(&mut doc, &theirs);
    let list = doc.scale_list();
    assert!(list.configured);
    let fifty = list.scales.iter().find(|s| s.id == Some(ids[1])).unwrap();
    assert_eq!(
        (fifty.reduction, fifty.paper, fifty.drawing),
        (50.0, 1000.0, 50.0)
    );
    let hundred = list.scales.iter().find(|s| s.id == Some(ids[2])).unwrap();
    assert_eq!(
        (hundred.reduction, hundred.paper, hundred.drawing),
        (100.0, 1000.0, 100.0)
    );
    assert_eq!(hundred.name, "1-100");
    assert!(
        !list.scales.iter().any(|s| s.name == "1:100"),
        "no second one"
    );
    // Read, nothing of the file has changed; the first use writes it.
    assert_eq!(kept(&doc)[1].2, 1.0);
    doc.enlist_scale(50.0);
    let fifty = kept(&doc).into_iter().find(|s| s.0 == ids[1]).unwrap();
    assert_eq!((fifty.1.as_str(), fifty.2, fifty.3), ("1:50", 1000.0, 50.0));
}

#[test]
fn a_list_in_use_is_kept_as_it_came() {
    let theirs = [
        ("1:1", 1.0, 1.0),
        ("1:50", 1.0, 50.0),
        ("1:100", 1.0, 100.0),
    ];
    let mut doc = drawing(6);
    let ids = foreign(&mut doc, &theirs);
    let line = annotate(&mut doc, ids[1]);
    let list = doc.scale_list();
    assert!(!list.configured);
    assert_eq!(list.measure, 1.0);
    let fifty = list.scales.iter().find(|s| s.id == Some(ids[1])).unwrap();
    assert_eq!((fifty.annotations, fifty.reduction), (1, 50.0));
    assert!(fifty.in_use());
    // All of it goes on measuring as its annotations do: none changes, and
    // the ones added are like them.
    let before = kept(&doc);
    doc.enlist_scale(25.0);
    assert!(before.iter().all(|scale| kept(&doc).contains(scale)));
    assert_eq!(numbers_of(&doc, "1:25"), (1.0, 25.0));
    assert!(doc.usual_scales().iter().any(|s| s.name == "1:50"));
    // The annotation erased, its list is one more.
    doc.delete_entity(line).unwrap();
    let list = doc.scale_list();
    assert!(list.configured);
    assert_eq!(numbers_of(&doc, "1:50"), (1000.0, 50.0));
}

#[test]
fn a_new_unit_measures_the_list_again() {
    let mut doc = drawing(6);
    let mut all = rows(&doc);
    all.push(ScaleRow {
        id: None,
        name: "Detail".to_owned(),
        paper: 1000.0,
        drawing: 3.0,
    });
    doc.set_scale_list(&all).unwrap();
    let ids: Vec<u64> = kept(&doc).iter().map(|s| s.0).collect();
    let mut units = doc.units();
    units.insertion_units = 5;
    doc.set_units(units).unwrap();
    let of = |doc: &Document, name: &str| {
        let found = kept(doc).into_iter().find(|s| s.1 == name).unwrap();
        (found.2, found.3)
    };
    assert_eq!(of(&doc, "1:50"), (10.0, 50.0));
    assert_eq!(of(&doc, "Detail"), (10.0, 3.0));
    assert_eq!(kept(&doc).iter().map(|s| s.0).collect::<Vec<_>>(), ids);
    // Said only for its scales, the same.
    doc.set_scale_unit(Some(4)).unwrap();
    assert_eq!(of(&doc, "1:50"), (1.0, 50.0));
    assert_eq!(of(&doc, "Detail"), (1.0, 3.0));
    // Nothing is written in a drawing that never had it.
    let mut doc = drawing(6);
    doc.set_scale_unit(Some(4)).unwrap();
    assert!(kept(&doc).is_empty());
}

#[test]
fn the_list_and_what_was_said_of_it_are_saved() {
    let (mut doc, _) = with_viewport(5, 2_000.0);
    let mut all = rows(&doc);
    all.retain(|r| r.name != "1:16");
    doc.set_scale_list(&all).unwrap();
    let dir = tempfile::tempdir().unwrap();
    for version in [
        DxfVersion::AC1015,
        DxfVersion::AC1018,
        DxfVersion::AC1021,
        DxfVersion::AC1024,
        DxfVersion::AC1027,
        DxfVersion::AC1032,
    ] {
        doc.cad_mut().version = version;
        for name in ["list.dwg", "list.dxf"] {
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let back = Document::open(&path).unwrap();
            assert_eq!(kept(&back), kept(&doc), "{version:?} {name}");
            assert_eq!(back.scale_list(), doc.scale_list());
        }
    }
    // Lost or changed on the way, saving would say so.
    let mut other = Document::open(dir.path().join("list.dwg")).unwrap();
    let lost = kept(&other)[3].0;
    other.cad_mut().objects.remove(&Handle::new(lost));
    assert_eq!(doc.validate_roundtrip(&other).len(), 1);
    let mut other = Document::open(dir.path().join("list.dwg")).unwrap();
    if let Some(ObjectType::Scale(s)) = other.cad_mut().objects.get_mut(&Handle::new(lost)) {
        s.paper_units = 3.0;
    }
    assert_eq!(doc.validate_roundtrip(&other).len(), 1);
}

#[test]
fn undone_the_list_is_what_it_was() {
    let (mut doc, id) = with_viewport(6, 20.0);
    let before = doc.scale_list();
    doc.begin_change().unwrap();
    let change = ViewportChange {
        reduction: Some(33.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(id, &change).unwrap();
    let after = doc.scale_list();
    assert_ne!(after, before);
    let mut change = doc.commit_change().unwrap();
    doc.undo_change(&mut change).unwrap();
    assert_eq!(doc.scale_list(), before);
    doc.redo_change(&mut change).unwrap();
    assert_eq!(doc.scale_list(), after);
}

#[test]
fn a_scale_typed_gives_its_two_numbers() {
    let doc = drawing(6);
    assert_eq!(doc.configure_scale("1:30"), Some((1000.0, 30.0)));
    assert_eq!(doc.configure_scale("30"), Some((1000.0, 30.0)));
    assert_eq!(doc.configure_scale("Detail"), None);
    let feet = drawing(2);
    assert_eq!(feet.configure_scale("1/4\" = 1'"), Some((0.25, 1.0)));
    for unit in [1, 2, 4, 5, 6] {
        assert_eq!(usual_scales_in(unit), drawing(unit).usual_scale_rows());
    }
    assert!(usual_scales_in(0).is_empty() && usual_scales_in(99).is_empty());
    let usual = drawing(5).usual_scale_rows();
    assert_eq!(usual.len(), 28);
    let ten = usual.iter().find(|r| r.name == "1:10").unwrap();
    assert_eq!((ten.id, ten.paper, ten.drawing), (None, 10.0, 10.0));
}

#[test]
fn the_usual_ones_back_it_is_as_never_edited() {
    let mut doc = drawing(6);
    let all = rows(&doc);
    doc.set_scale_list(&all[..5]).unwrap();
    assert_eq!(doc.scale_list().scales.len(), 5);
    let mut back = rows(&doc);
    back.extend_from_slice(&all[5..]);
    doc.set_scale_list(&back).unwrap();
    assert_eq!(doc.kept_said(EDITED), None);
    // In inches it is then the architectural ones that are offered.
    doc.set_scale_unit(Some(1)).unwrap();
    doc.cad_mut().header.measurement = 0;
    doc.cad_mut().header.insertion_units = 1;
    let offered = doc.usual_scales();
    assert_eq!(offered.len(), 22);
    assert!(offered.iter().any(|s| s.name == "1/4\" = 1'-0\""));
    // One of the other system that was chosen is offered too.
    let mut doc = drawing(6);
    let mut more = all;
    more.push(ScaleRow {
        id: None,
        name: "1/4\" = 1'-0\"".to_owned(),
        paper: 1000.0,
        drawing: 48.0,
    });
    doc.set_scale_list(&more).unwrap();
    assert!(doc.usual_scales().iter().any(|s| s.name == "1:48"));
}
