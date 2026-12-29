//! Tests of the annotation scales (a submodule of `annotation`).

use acadrust::entities::{AttributeEntity, Hatch, Text};
use acadrust::objects::{Dictionary, DimContext, DimSubtype, HatchScaleContext};
use acadrust::tables::BlockRecord;
use arq_geometry::{Geometry2, Line, Point2};

use super::*;
use crate::drawing::{DrawItem, Shape};
use crate::entity::PlanGeometry;
use crate::viewports::{NewViewport, ViewportChange, ViewportEdge};

pub(crate) fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

pub(crate) fn v(x: f64, y: f64) -> Vector3 {
    Vector3::new(x, y, 0.0)
}

/// A drawing in `units` whose list is 1:10, 1:50 and 1:100 as `measure`
/// units of paper have them; and those scales.
pub(crate) fn drawing(units: i16, measure: f64) -> (Document, [Handle; 3]) {
    let mut doc = Document::new();
    doc.cad_mut().header.insertion_units = units;
    doc.cad_mut().header.measurement = 1;
    let rows = [10.0, 50.0, 100.0].map(|drawing| crate::ScaleRow {
        id: None,
        name: format!("1:{drawing}"),
        paper: measure,
        drawing,
    });
    doc.set_scale_list(&rows).unwrap();
    let scales = rows.map(|row| {
        let kept = doc.kept_scales();
        kept.iter().find(|s| s.name == row.name).unwrap().handle
    });
    (doc, scales)
}

/// An extension dictionary for `owner` with a look for each scale, the first
/// being its own data.
pub(crate) fn looks(
    doc: &mut Document,
    owner: Handle,
    looks: Vec<(Handle, ObjectContextKind)>,
) -> Handle {
    let cad = doc.cad_mut();
    let [root, manager, list] = [(); 3].map(|()| cad.allocate_handle());
    let mut entries = Vec::new();
    for (n, (scale, kind)) in looks.into_iter().enumerate() {
        let leaf = cad.allocate_handle();
        entries.push((format!("*A{}", n + 1), leaf));
        let data = ObjectContextData {
            handle: leaf,
            owner_handle: list,
            reactors: vec![list],
            xdictionary_handle: None,
            class_version: 4,
            has_file_to_extension_dictionary: true,
            uses_legacy_mleader_context_base: false,
            is_default: n == 0,
            scale,
            kind,
        };
        cad.objects
            .insert(leaf, ObjectType::ObjectContextData(Box::new(data)));
    }
    let named = |name: &str, handle| vec![(name.to_owned(), handle)];
    for (handle, owner, entries) in [
        (root, owner, named("AcDbContextDataManager", manager)),
        (manager, root, named("ACDB_ANNOTATIONSCALES", list)),
        (list, manager, entries),
    ] {
        let mut made = Dictionary::new();
        (made.handle, made.owner, made.entries) = (handle, owner, entries);
        cad.objects.insert(handle, ObjectType::Dictionary(made));
    }
    root
}

/// Gives the object `id` such looks.
pub(crate) fn annotate(doc: &mut Document, id: EntityId, given: Vec<(Handle, ObjectContextKind)>) {
    let root = looks(doc, handle(id), given);
    let entity = doc.cad_mut().get_entity_mut(handle(id)).unwrap();
    entity.common_mut().xdictionary_handle = Some(root);
}

pub(crate) fn at(x: f64, y: f64) -> ObjectContextKind {
    ObjectContextKind::Text {
        horizontal_mode: 0,
        rotation: 0.0,
        insertion: Vector2::new(x, y),
        alignment: Vector2::new(0.0, 0.0),
    }
}

pub(crate) fn put(doc: &mut Document, entity: EntityType) -> EntityId {
    let id = doc.place(entity).unwrap().value();
    doc.sync_entity(id);
    id
}

/// A text of 2.5 on the paper, at the origin at 1:50 and at (1000, 0) at
/// 1:100; 1:10 it lacks.
pub(crate) fn note(doc: &mut Document, scales: &[Handle; 3]) -> EntityId {
    let mut text = Text::with_value("NOTE", v(0.0, 0.0));
    text.height = 125.0;
    let id = put(doc, EntityType::Text(text));
    let looks = vec![(scales[1], at(0.0, 0.0)), (scales[2], at(1000.0, 0.0))];
    annotate(doc, id, looks);
    id
}

pub(crate) fn drawn(doc: &Document, id: EntityId, sight: &Sight) -> Vec<DrawItem> {
    doc.drawing_seen(id, sight).unwrap()
}

/// Where the box of a text starts, and how high it is.
pub(crate) fn boxed(items: &[DrawItem]) -> (f64, f64) {
    let found = items.iter().find_map(|i| match i.shape {
        Shape::Text(b) => Some((b.min().x().round(), b.height().round())),
        _ => None,
    });
    found.expect("a text")
}

fn on_a_sheet(doc: &mut Document) -> EntityId {
    let id = doc.cad_mut().add_layout("A-01").unwrap();
    if let Some(ObjectType::Layout(layout)) = doc.cad_mut().objects.get_mut(&id) {
        (layout.paper_width, layout.paper_height) = (420.0, 297.0);
        layout.plot_paper_units = 1;
    }
    doc.bring_to_front(Space::Layout(id.value())).unwrap();
    viewport(doc)
}

fn viewport(doc: &mut Document) -> EntityId {
    let made = NewViewport {
        edge: ViewportEdge::Frame(Bounds2::new(p(0.0, 0.0), p(200.0, 100.0))),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    };
    doc.add_viewport(&made).unwrap()
}

fn at_scale(reduction: f64) -> ViewportChange {
    ViewportChange {
        reduction: Some(reduction),
        ..ViewportChange::default()
    }
}

#[test]
fn the_model_shows_a_text_at_the_current_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.set_current_annotation_scale("1:50").unwrap();
    let (own, height) = boxed(&drawn(&doc, id, &doc.model_sight()));
    doc.set_current_annotation_scale("1:100").unwrap();
    let there = boxed(&drawn(&doc, id, &doc.model_sight()));
    // Where that scale has it, and as large again: the same on the paper.
    assert_eq!(there, (own + 1000.0, height * 2.0));
    let sight = doc.model_sight();
    assert!(!doc.is_annotation_dimmed(id, &sight.annotations.unwrap()));
    // By its own data when nobody says a scale, as on the paper.
    assert_eq!(boxed(&drawn(&doc, id, &Sight::default())), (own, height));
}

#[test]
fn one_without_the_current_scale_is_dimmed_at_the_nearest_or_not_there() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.set_current_annotation_scale("1:10").unwrap();
    let sight = doc.model_sight();
    let nearest = boxed(&drawn(&doc, id, &sight));
    assert_eq!(nearest, boxed(&drawn(&doc, id, &Sight::default())));
    assert!(doc.is_annotation_dimmed(id, &sight.annotations.unwrap()));
    // Nearer to 1:100 as many times larger as smaller: 80 is 1.6 times 50.
    doc.set_current_annotation_scale("1:80").unwrap();
    assert_eq!(
        boxed(&drawn(&doc, id, &doc.model_sight())).0,
        nearest.0 + 1000.0
    );

    doc.set_all_annotations_visible(false);
    assert!(drawn(&doc, id, &doc.model_sight()).is_empty());
    // What is not there is not picked.
    assert_eq!(doc.pick(p(1100.0, 100.0), 200.0), None);
    doc.set_all_annotations_visible(true);
    assert_eq!(doc.pick(p(1100.0, 100.0), 200.0), Some(id));
}

#[test]
fn a_text_is_found_wherever_a_scale_has_it() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let around = doc.entity_reach(id).unwrap();
    assert!(around.min().x() < 100.0 && around.max().x() > 1100.0);
    let all: Vec<_> = doc.entity_bounds(Space::Model).collect();
    assert_eq!(all, [(id, around)]);
}

#[test]
fn a_viewport_shows_only_those_with_its_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let window = on_a_sheet(&mut doc);
    let seen = |doc: &Document| drawn(doc, id, &doc.viewport_sight(window));
    doc.change_viewport(window, &at_scale(50.0)).unwrap();
    let own = boxed(&seen(&doc));
    doc.change_viewport(window, &at_scale(100.0)).unwrap();
    assert_eq!(boxed(&seen(&doc)), (own.0 + 1000.0, own.1 * 2.0));
    doc.change_viewport(window, &at_scale(10.0)).unwrap();
    assert!(seen(&doc).is_empty());
    // Inside it one picks what it shows.
    doc.enter_viewport(Some(window)).unwrap();
    assert_eq!(doc.pick(p(1100.0, 100.0), 200.0), None);
}

#[test]
fn a_viewport_keeps_its_scale_through_a_zoom_and_says_they_differ() {
    let (mut doc, scales) = drawing(4, 1.0);
    note(&mut doc, &scales);
    let window = on_a_sheet(&mut doc);
    doc.change_viewport(window, &at_scale(50.0)).unwrap();
    let kept = doc.cad().viewport_annotation_scale(handle(window));
    assert_eq!(kept, Some(scales[1]));
    let said = doc.viewport_annotations(window).unwrap();
    assert_eq!((said.scale.name.as_str(), said.matches), ("1:50", true));

    let zoomed = ViewportChange {
        factor: Some(1.0 / 98.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(window, &zoomed).unwrap();
    let said = doc.viewport_annotations(window).unwrap();
    assert_eq!((said.scale.name.as_str(), said.matches), ("1:50", false));
    // SCALE makes it larger: the scale of its annotations was not chosen.
    let larger = arq_geometry::Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    doc.transform_viewport(window, larger).unwrap();
    assert_eq!(doc.cad().viewport_annotation_scale(handle(window)), kept);
}

/// In metres, but said to be in millimetres: 1:50 is 1000 of paper to 50,
/// and so is a viewport that shows a unit 20 long.
#[test]
fn a_viewport_is_at_its_scale_whatever_unit_the_drawing_declares() {
    let (mut doc, scales) = drawing(6, 1000.0);
    note(&mut doc, &scales);
    let window = on_a_sheet(&mut doc);
    let cad = doc.cad_mut();
    cad.header.insertion_units = 4;
    cad.set_viewport_annotation_scale(handle(window), scales[1]);
    for (factor, matches) in [(20.0, true), (10.0, false)] {
        doc.change_viewport(
            window,
            &ViewportChange {
                factor: Some(factor),
                ..ViewportChange::default()
            },
        )
        .unwrap();
        let said = doc.viewport_annotations(window).unwrap();
        assert_eq!((said.scale.name.as_str(), said.matches), ("1:50", matches));
    }
}

#[test]
fn a_viewport_no_program_gave_a_scale_takes_the_one_it_shows() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let window = on_a_sheet(&mut doc);
    let factor = ViewportChange {
        factor: Some(0.01),
        ..ViewportChange::default()
    };
    doc.change_viewport(window, &factor).unwrap();
    let record = doc.cad().viewport_annotation_scale(handle(window)).unwrap();
    // As a drawing of before annotation scales has it.
    doc.cad_mut().objects.remove(&record);
    let sight = doc.viewport_sight(window).annotations.unwrap();
    assert_eq!(
        (sight.scale, sight.others),
        (Some(scales[2].value()), false)
    );
    assert!((sight.size - 100.0).abs() < 1e-9);
    assert!(!drawn(&doc, id, &doc.viewport_sight(window)).is_empty());
}

#[test]
fn viewports_see_alike_where_nothing_is_annotative() {
    let (mut doc, scales) = drawing(4, 1.0);
    let window = on_a_sheet(&mut doc);
    assert_eq!(doc.viewport_sight(window).annotations, None);
    doc.bring_to_front(Space::Model).unwrap();
    note(&mut doc, &scales);
    assert!(doc.viewport_sight(window).annotations.is_some());
}

#[test]
fn copied_and_brought_sheets_keep_their_annotation_scales() {
    let (mut doc, scales) = drawing(4, 1.0);
    note(&mut doc, &scales);
    let window = on_a_sheet(&mut doc);
    // Seen at 1:98, annotated at 1:50: two scales, as it came.
    doc.change_viewport(window, &at_scale(50.0)).unwrap();
    let zoomed = ViewportChange {
        factor: Some(1.0 / 98.0),
        ..ViewportChange::default()
    };
    doc.change_viewport(window, &zoomed).unwrap();
    let Space::Layout(sheet) = doc.space_in_front() else {
        panic!("a sheet is in front")
    };
    let of = |doc: &Document, layout| {
        let ids = doc.layout_viewports(layout).unwrap();
        let said = doc.viewport_annotations(ids[0].id).unwrap();
        (said.scale.name, said.matches)
    };
    let copy = doc.copy_layout(sheet, "A-02").unwrap().id;
    assert_eq!(of(&doc, copy), ("1:50".to_owned(), false));

    // In another drawing it is that one's scale of the same.
    let (mut other, _) = drawing(4, 1.0);
    let brought = other.bring_layout(&doc, sheet, "A-03").unwrap().id;
    assert_eq!(of(&other, brought), ("1:50".to_owned(), false));
    let id = other.layout_viewports(brought).unwrap()[0].id;
    let scale = other.cad().viewport_annotation_scale(handle(id)).unwrap();
    assert!(other.kept_scales().iter().any(|s| s.handle == scale));
}

#[test]
fn the_current_scale_is_saved_and_is_no_edit() {
    let (mut doc, scales) = drawing(4, 1.0);
    doc.begin_change().unwrap();
    note(&mut doc, &scales);
    let layer = doc.create_layer("NOTES").unwrap();
    let mut change = doc.commit_change().unwrap();
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.set_all_annotations_visible(false);
    doc.set_linetypes_follow_scale(false);
    let said = |doc: &Document| {
        let (all, lines) = (doc.all_annotations_visible(), doc.linetypes_follow_scale());
        (doc.current_annotation_scale().name, all, lines)
    };
    let wanted = ("1:100".to_owned(), false, false);
    doc.undo_change(&mut change).unwrap();
    assert!(doc.layer_uncounted(layer).is_none());
    assert_eq!(said(&doc), wanted);
    doc.redo_change(&mut change).unwrap();
    assert_eq!(said(&doc), wanted);
    for bytes in [
        (doc.to_dwg_bytes().unwrap(), crate::FileFormat::Dwg),
        (doc.to_dxf_bytes().unwrap(), crate::FileFormat::Dxf),
    ] {
        let read = Document::read(bytes.0, bytes.1, std::path::Path::new("a")).unwrap();
        assert_eq!(said(&read), wanted, "{:?}", bytes.1);
        assert!(doc.validate_roundtrip(&read).is_empty());
    }
}

#[test]
fn saving_compares_how_annotations_are_seen() {
    let (mut doc, _) = drawing(4, 1.0);
    doc.set_current_annotation_scale("1:50").unwrap();
    assert!(doc.validate_roundtrip(&doc.snapshot()).is_empty());
    type Change = fn(&mut Document);
    let changes: [(Change, &str); 3] = [
        (
            |doc| doc.set_current_annotation_scale("1:100").unwrap(),
            "the current annotation scale is not what it was",
        ),
        (
            |doc| doc.set_all_annotations_visible(false),
            "how annotation scales are seen is not what it was",
        ),
        (
            |doc| doc.set_linetypes_follow_scale(false),
            "how annotation scales are seen is not what it was",
        ),
    ];
    for (change, says) in changes {
        let mut written = doc.snapshot();
        change(&mut written);
        assert_eq!(doc.validate_roundtrip(&written), [says]);
    }
}

#[test]
fn a_scale_the_list_lacks_is_saved_with_the_drawing() {
    let mut doc = Document::new();
    doc.set_current_annotation_scale("1:35").unwrap();
    assert!(doc.kept_scales().is_empty(), "nothing is written yet");
    let bytes = doc.to_dwg_bytes().unwrap();
    let read =
        Document::read(bytes, crate::FileFormat::Dwg, std::path::Path::new("a.dwg")).unwrap();
    assert_eq!(read.current_annotation_scale().name, "1:35");
    assert!(read.kept_scales().iter().any(|s| s.name == "1:35"));
    assert!(doc.set_current_annotation_scale("nothing").is_err());
}

#[test]
fn another_unit_changes_the_name_of_the_current_scale_never_its_size() {
    let mut doc = Document::new();
    doc.cad_mut().header.insertion_units = 6;
    // One unit of paper in one of the drawing is 1:1000 in metres.
    assert_eq!(doc.current_annotation_scale().name, "1:1000");
    assert_eq!(doc.model_sight().linetypes, 1.0);
    doc.set_current_annotation_scale("1:100").unwrap();
    assert!((doc.model_sight().linetypes - 0.1).abs() < 1e-12);
    doc.enlist_scale(100.0);
    doc.set_scale_unit(Some(5)).unwrap();
    assert!((doc.model_sight().linetypes - 0.1).abs() < 1e-12);
    assert_eq!(doc.current_annotation_scale().name, "1:1");
}

#[test]
fn the_linetypes_of_the_model_follow_its_scale_unless_told_not_to() {
    let (mut doc, _) = drawing(4, 1.0);
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(doc.model_sight().linetypes, 50.0);
    doc.set_linetypes_follow_scale(false);
    assert_eq!(doc.model_sight().linetypes, 1.0);
}

#[test]
fn a_block_is_where_its_scale_has_it_and_its_texts_go_with_it() {
    let (mut doc, scales) = drawing(4, 1.0);
    let mut record = BlockRecord::new("TAG");
    record.handle = doc.cad_mut().allocate_handle();
    let owner = record.handle;
    doc.cad_mut().block_records.add(record).unwrap();
    let mut line = acadrust::entities::Line::from_points(v(0.0, 0.0), v(1.0, 0.0));
    line.common.owner_handle = owner;
    doc.cad_mut().add_entity(EntityType::Line(line)).unwrap();
    let mut insert = Insert::new("TAG", v(0.0, 0.0));
    insert.set_x_scale(50.0);
    insert.set_y_scale(50.0);
    let mut name = AttributeEntity::new("N".to_owned(), "A".to_owned());
    (name.insertion_point, name.height) = (v(50.0, 0.0), 100.0);
    insert.attributes.push(name);
    let id = put(&mut doc, EntityType::Insert(insert));
    let place = |x: f64, times: f64| ObjectContextKind::BlkRef {
        rotation: 0.0,
        insertion: v(x, 0.0),
        scale_factor: Vector3::new(times, times, times),
    };
    let looks = vec![
        (scales[1], place(0.0, 50.0)),
        (scales[2], place(700.0, 100.0)),
    ];
    annotate(&mut doc, id, looks);
    let long = |items: &[DrawItem]| {
        items.iter().find_map(|i| match i.shape {
            Shape::Line(l) if i.linetype.is_some() => Some((l.start().x(), l.end().x())),
            _ => None,
        })
    };
    doc.set_current_annotation_scale("1:50").unwrap();
    let (_, height) = boxed(&drawn(&doc, id, &doc.model_sight()));
    doc.set_current_annotation_scale("1:100").unwrap();
    let there = drawn(&doc, id, &doc.model_sight());
    assert_eq!(long(&there), Some((700.0, 800.0)));
    // Its text, 50 to the right, is 100 now, and twice as large.
    let (x, tall) = boxed(&there);
    assert!((800.0..850.0).contains(&x), "{x}");
    assert_eq!(tall, height * 2.0);
    // Nested, all of it is dimmed when it lacks the scale.
    doc.set_current_annotation_scale("1:10").unwrap();
    let dimmed = drawn(&doc, id, &doc.model_sight());
    let styles = dimmed.iter().filter_map(|i| i.linetype.as_ref());
    assert!(styles.clone().count() > 0);
    assert!(styles.into_iter().all(|l| l.transparency.is_dimmed()));
}

#[test]
fn one_inside_a_block_is_placed_with_it() {
    let (mut doc, scales) = drawing(4, 1.0);
    let mut record = BlockRecord::new("PLAN");
    record.handle = doc.cad_mut().allocate_handle();
    let owner = record.handle;
    doc.cad_mut().block_records.add(record).unwrap();
    let mut text = Text::with_value("NOTE", v(0.0, 0.0));
    (text.height, text.common.owner_handle) = (125.0, owner);
    let inner = doc.cad_mut().add_entity(EntityType::Text(text)).unwrap();
    let looks = vec![(scales[1], at(0.0, 0.0)), (scales[2], at(1000.0, 0.0))];
    annotate(&mut doc, inner.value(), looks);
    let id = put(
        &mut doc,
        EntityType::Insert(Insert::new("PLAN", v(5000.0, 0.0))),
    );
    doc.set_current_annotation_scale("1:50").unwrap();
    let (x, height) = boxed(&drawn(&doc, id, &doc.model_sight()));
    assert!(x >= 5000.0);
    doc.set_current_annotation_scale("1:100").unwrap();
    let there = boxed(&drawn(&doc, id, &doc.model_sight()));
    assert_eq!(there, (x + 1000.0, height * 2.0));
    doc.set_current_annotation_scale("1:10").unwrap();
    doc.set_all_annotations_visible(false);
    assert!(drawn(&doc, id, &doc.model_sight()).is_empty());
}

#[test]
fn a_dimension_is_drawn_by_the_block_of_its_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let mut blocks = Vec::new();
    for (name, x) in [("*D1", 10.0), ("*D2", 20.0)] {
        let mut record = BlockRecord::new(name);
        record.handle = doc.cad_mut().allocate_handle();
        blocks.push(record.handle);
        doc.cad_mut().block_records.add(record).unwrap();
        let mut line = acadrust::entities::Line::from_points(v(x, 0.0), v(x, 5.0));
        line.common.owner_handle = *blocks.last().unwrap();
        doc.cad_mut().add_entity(EntityType::Line(line)).unwrap();
    }
    let mut dimension = acadrust::entities::DimensionAligned::new(v(0.0, 0.0), v(5.0, 0.0));
    dimension.base.block_name = "*D1".to_owned();
    let id = put(
        &mut doc,
        EntityType::Dimension(Box::new(Dimension::Aligned(dimension))),
    );
    let place = |block| {
        ObjectContextKind::Dim(DimContext {
            def_pt: Vector2::new(0.0, 0.0),
            is_def_textloc: true,
            text_rotation: 0.0,
            block,
            b293: false,
            dimtofl: false,
            dimosxd: false,
            dimatfit: false,
            dimtix: false,
            dimtmove: false,
            override_code: 0,
            has_arrow2: false,
            flip_arrow2: false,
            flip_arrow1: false,
            subtype: DimSubtype::Aligned {
                dimline_pt: v(0.0, 3.0),
            },
        })
    };
    let looks = vec![(scales[1], place(blocks[0])), (scales[2], place(blocks[1]))];
    annotate(&mut doc, id, looks);
    let x = |items: Vec<DrawItem>| items[0].shape.bounds().min().x();
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(x(drawn(&doc, id, &doc.model_sight())), 10.0);
    doc.set_current_annotation_scale("1:100").unwrap();
    assert_eq!(x(drawn(&doc, id, &doc.model_sight())), 20.0);
}

#[test]
fn a_hatch_has_the_pattern_of_its_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let lines = |apart: f64| {
        vec![acadrust::entities::HatchPatternLine {
            angle: 0.0,
            base_point: Vector2::new(0.0, 0.0),
            offset: Vector2::new(0.0, apart),
            dash_lengths: Vec::new(),
        }]
    };
    let mut hatch = Hatch::new();
    hatch.pattern.name = "LINES".to_owned();
    hatch.is_solid = false;
    hatch.pattern.lines = lines(5.0);
    let id = put(&mut doc, EntityType::Hatch(Box::new(hatch)));
    let place = |apart: f64| {
        ObjectContextKind::HatchScale(HatchScaleContext {
            pattern_lines: lines(apart),
            pattern_scale: apart,
            pattern_base: v(0.0, 0.0),
            loops: Vec::new(),
        })
    };
    let looks = vec![(scales[1], place(5.0)), (scales[2], place(10.0))];
    annotate(&mut doc, id, looks);
    doc.set_current_annotation_scale("1:100").unwrap();
    let entity = doc.cad().get_entity(handle(id)).unwrap();
    let seen = doc.annotation_seen(entity, &doc.model_sight().annotations.unwrap());
    let Some(Seen::There(Some(there), false)) = seen else {
        panic!("seen at its scale")
    };
    let EntityType::Hatch(there) = *there else {
        panic!("a hatch")
    };
    assert_eq!(there.pattern.lines, lines(10.0));
}

#[test]
fn paragraphs_take_the_width_and_place_of_their_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let mut text = MText::new();
    (text.value, text.height) = ("NOTE".to_owned(), 125.0);
    let id = put(&mut doc, EntityType::MText(Box::new(text)));
    let place = |x: f64, attachment: i32| {
        ObjectContextKind::MText(MTextContext {
            attachment,
            x_axis_dir: v(0.0, 2.0),
            insertion: v(x, 0.0),
            rect_width: x,
            rect_height: 0.0,
            extents_width: 0.0,
            extents_height: 0.0,
            column_type: 0,
            columns: None,
        })
    };
    annotate(
        &mut doc,
        id,
        vec![(scales[1], place(0.0, 1)), (scales[2], place(900.0, 9))],
    );
    let entity = doc.cad().get_entity(handle(id)).unwrap();
    let sight = AnnotationSight {
        scale: None,
        size: 100.0,
        others: false,
    };
    let Some(Seen::There(Some(there), false)) = doc.annotation_seen(entity, &sight) else {
        panic!("seen at its scale")
    };
    let EntityType::MText(there) = *there else {
        panic!("paragraphs")
    };
    assert_eq!((there.height, there.rectangle_width), (250.0, 900.0));
    assert_eq!(there.attachment_point, AttachmentPoint::BottomRight);
    assert!((there.rotation - std::f64::consts::FRAC_PI_2).abs() < 1e-12);
}

#[test]
fn what_is_not_annotative_is_as_ever() {
    let (mut doc, _) = drawing(4, 1.0);
    let layer = doc.current_layer().id();
    let line = Line::new(p(0.0, 0.0), p(10.0, 0.0)).unwrap();
    let id = doc
        .add_entity(PlanGeometry::new(Geometry2::Line(line)), layer)
        .unwrap();
    doc.set_all_annotations_visible(false);
    assert_eq!(drawn(&doc, id, &doc.model_sight()).len(), 1);
    assert!(!doc.has_annotations());
}
