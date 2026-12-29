//! Tests of giving scales to objects and taking them away (a submodule of
//! `object_scales`).

use acadrust::entities::{
    AttributeEntity, Dimension, DimensionAligned, Hatch, HatchPatternLine, Insert, Leader, MText,
    Text,
};
use acadrust::objects::{DimContext, DimSubtype, HatchViewContext, LeaderContext};
use acadrust::types::Vector2;

use super::*;
use crate::annotation::tests::{annotate, at, boxed, drawing, drawn, looks, note, p, put, v};

/// Where a text is and how high, at each of `scales`, when it has them.
fn seen(doc: &mut Document, id: EntityId, scales: &[&str]) -> Vec<Option<(f64, f64)>> {
    doc.set_all_annotations_visible(false);
    let mut found = Vec::new();
    for scale in scales {
        doc.set_current_annotation_scale(scale).unwrap();
        let items = drawn(doc, id, &doc.model_sight());
        found.push((!items.is_empty()).then(|| boxed(&items)));
    }
    found
}

const ALL: [&str; 3] = ["1:10", "1:50", "1:100"];

pub(crate) fn read_again(doc: &Document, dxf: bool) -> Document {
    let (bytes, format, name) = if dxf {
        (doc.to_dxf_bytes().unwrap(), crate::FileFormat::Dxf, "a.dxf")
    } else {
        (doc.to_dwg_bytes().unwrap(), crate::FileFormat::Dwg, "a.dwg")
    };
    Document::read(bytes, format, std::path::Path::new(name)).unwrap()
}

fn names(doc: &Document, id: EntityId) -> Vec<String> {
    let held = doc.object_scales(&[id]).scales;
    let held = held.into_iter().filter(|s| s.objects > 0);
    held.map(|s| s.scale.name).collect()
}

fn done(added: usize, removed: usize, last: usize, unable: usize) -> ScalesChanged {
    ScalesChanged {
        added,
        removed,
        last,
        unable,
    }
}

#[test]
fn a_scale_given_starts_where_the_nearest_has_it() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let before = seen(&mut doc, id, &ALL);
    assert_eq!(before[0], None);
    doc.begin_change().unwrap();
    let changed = doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
    assert_eq!(changed, done(1, 0, 0, 0));
    let mut change = doc.commit_change().unwrap();
    // Whoever shows it knows, though only its looks changed.
    assert_eq!(change.summary().modified(), [id]);
    let after = seen(&mut doc, id, &ALL);
    let (x, height) = before[1].unwrap();
    assert_eq!(after[0], Some((x, height / 5.0)));
    assert_eq!(after[1..], before[1..], "the others stay");
    // It is not given twice.
    let again = doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
    assert_eq!(again, done(0, 0, 0, 0));
    for dxf in [false, true] {
        let mut read = read_again(&doc, dxf);
        assert_eq!(seen(&mut read, id, &ALL), after, "dxf: {dxf}");
    }
    doc.undo_change(&mut change).unwrap();
    assert_eq!(seen(&mut doc, id, &ALL), before);
    // The nearest is not always the first.
    doc.change_object_scales(&[id], &[200.0], &[]).unwrap();
    let (x, height) = before[2].unwrap();
    assert_eq!(seen(&mut doc, id, &["1:200"]), [Some((x, height * 2.0))]);
}

/// The looks an extension dictionary keeps, each with its name.
fn kept_looks(doc: &Document, common: &EntityCommon) -> Vec<(String, ObjectContextData)> {
    let objects = &doc.cad().objects;
    let list = doc.looks_in(common.xdictionary_handle.unwrap()).unwrap();
    let Some(ObjectType::Dictionary(list)) = objects.get(&list) else {
        panic!("a dictionary");
    };
    let look = |(name, leaf): &(String, Handle)| match objects.get(leaf) {
        Some(ObjectType::ObjectContextData(data)) => (name.clone(), (**data).clone()),
        other => panic!("{other:?}"),
    };
    list.entries.iter().map(look).collect()
}

#[test]
fn a_look_made_is_one_more_and_not_its_own() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.change_object_scales(&[id], &[10.0, 200.0], &[])
        .unwrap();
    let e = doc.cad().get_entity(handle(id)).unwrap();
    let looks = kept_looks(&doc, e.common());
    let names: std::collections::BTreeSet<_> = looks.iter().map(|(name, _)| name).collect();
    assert_eq!((looks.len(), names.len()), (4, 4));
    let own: Vec<_> = looks.iter().filter(|(_, data)| data.is_default).collect();
    assert_eq!(own.len(), 1);
    assert_eq!(own[0].1.scale, scales[1]);
    // Nothing is left of one taken away.
    doc.change_object_scales(&[id], &[], &[10.0]).unwrap();
    let e = doc.cad().get_entity(handle(id)).unwrap();
    assert_eq!(kept_looks(&doc, e.common()).len(), 3);
}

#[test]
fn a_text_of_a_block_that_has_the_scale_keeps_its_place() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = tag(&mut doc, &scales, true);
    // The block lacks it, its text does not.
    doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
    let place = ObjectContextKind::BlkRef {
        rotation: 0.0,
        insertion: v(100.0, 0.0),
        scale_factor: Vector3::new(1.0, 1.0, 1.0),
    };
    annotate(&mut doc, id, vec![(scales[1], place)]);
    let of_its_text = |doc: &Document| {
        let Some(EntityType::Insert(insert)) = doc.cad().get_entity(handle(id)) else {
            panic!("a block");
        };
        kept_looks(doc, &insert.attributes[0].common)
    };
    let before = of_its_text(&doc);
    let changed = doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
    assert_eq!(changed, done(1, 0, 0, 0));
    assert_eq!(of_its_text(&doc), before);
    // One placed by its start has no second point, at any scale.
    for (_, look) in before {
        let ObjectContextKind::Text { alignment, .. } = look.kind else {
            panic!("a text");
        };
        assert_eq!((alignment.x, alignment.y), (0.0, 0.0));
    }
}

#[test]
fn a_scale_the_list_lacks_is_put_in_it() {
    let (mut doc, scales) = drawing(6, 1000.0);
    let id = note(&mut doc, &scales);
    doc.change_object_scales(&[id], &[75.0], &[]).unwrap();
    assert_eq!(names(&doc, id), ["1:50", "1:75", "1:100"]);
    let kept = doc.kept_scales();
    let made = kept.iter().find(|s| s.name == "1:75").unwrap();
    assert_eq!((made.paper_units, made.drawing_units), (1000.0, 75.0));
}

#[test]
fn a_scale_taken_away_leaves_the_others() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let before = seen(&mut doc, id, &ALL);
    // Not its own data's.
    doc.begin_change().unwrap();
    let changed = doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    assert_eq!(changed, done(0, 1, 0, 0));
    let mut change = doc.commit_change().unwrap();
    assert_eq!(change.summary().modified(), [id]);
    assert_eq!(seen(&mut doc, id, &ALL), [None, before[1], None]);
    doc.undo_change(&mut change).unwrap();
    assert_eq!(seen(&mut doc, id, &ALL), before);
    // Its own data's: they are now those of the one left.
    doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
    for mut doc in [read_again(&doc, false), read_again(&doc, true), doc] {
        assert_eq!(seen(&mut doc, id, &ALL), [None, None, before[2]]);
        let paper = boxed(&drawn(&doc, id, &crate::seen::Sight::default()));
        assert_eq!(Some(paper), before[2]);
    }
}

#[test]
fn an_object_keeps_its_last_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let changed = doc.change_object_scales(&[id], &[], &[50.0, 100.0]);
    // It keeps the one its own data are.
    assert_eq!(changed.unwrap(), done(0, 1, 1, 0));
    assert_eq!(names(&doc, id), ["1:50"]);
    let changed = doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
    assert_eq!(changed, done(0, 0, 1, 0));
    // One it lacks takes nothing; in exchange for another it does go.
    let changed = doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    assert_eq!(changed, done(0, 0, 0, 0));
    let changed = doc.change_object_scales(&[id], &[10.0], &[50.0]).unwrap();
    assert_eq!(changed, done(1, 1, 0, 0));
    assert_eq!(names(&doc, id), ["1:10"]);
    for wrong in [0.0, -5.0, f64::NAN, f64::INFINITY] {
        assert!(doc.change_object_scales(&[id], &[wrong], &[]).is_err());
        assert!(doc.change_object_scales(&[id], &[], &[wrong]).is_err());
    }
}

/// Two scales of a list may be as large: they are given and go as one.
#[test]
fn scales_as_large_are_one() {
    let (mut doc, scales) = drawing(4, 1.0);
    let list = doc.scale_list();
    let mut rows: Vec<_> = list.scales.iter().map(crate::ListedScale::row).collect();
    rows.push(crate::ScaleRow {
        id: None,
        name: "Plan".to_owned(),
        paper: 2.0,
        drawing: 200.0,
    });
    doc.set_scale_list(&rows).unwrap();
    let plan = doc.kept_scales();
    let plan = plan.iter().find(|s| s.name == "Plan").unwrap().handle;
    let mut text = Text::with_value("NOTE", v(0.0, 0.0));
    text.height = 125.0;
    let id = put(&mut doc, EntityType::Text(text));
    let given = vec![
        (scales[1], at(0.0, 0.0)),
        (scales[2], at(9.0, 0.0)),
        (plan, at(9.0, 0.0)),
    ];
    annotate(&mut doc, id, given);
    let held = doc.object_scales(&[id]).scales;
    assert_eq!(held.len(), 3, "the list says it twice");
    assert_eq!(held.iter().map(|s| s.objects).sum::<usize>(), 2);
    doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    assert_eq!(
        doc.looks_of(doc.cad().get_entity(handle(id)).unwrap().common())
            .len(),
        1
    );
}

#[test]
fn a_text_of_several_lines_breaks_where_it_did() {
    let (mut doc, scales) = drawing(4, 1.0);
    let mut text = MText::with_value("SEVERAL WORDS HERE", v(0.0, 0.0));
    (text.height, text.rectangle_width) = (125.0, 600.0);
    (text.extents_width, text.extents_height) = (580.0, 400.0);
    let id = put(&mut doc, EntityType::MText(Box::new(text)));
    doc.set_current_annotation_scale("1:50").unwrap();
    assert!(doc.set_annotative(id, true).unwrap());
    doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    let at = |doc: &Document, scale: Handle| {
        let e = doc.cad().get_entity(handle(id)).unwrap();
        let leaves = doc.leaves_of(e.common());
        let there = leaves.iter().find_map(|leaf| {
            let ObjectType::ObjectContextData(data) = doc.cad().objects.get(leaf)? else {
                return None;
            };
            (data.scale == scale).then(|| doc.entity_at_look(e, *leaf))?
        });
        match there {
            Some(EntityType::MText(text)) => text,
            other => panic!("{other:?}"),
        }
    };
    for doc in [&doc, &read_again(&doc, false), &read_again(&doc, true)] {
        let (small, large) = (at(doc, scales[1]), at(doc, scales[2]));
        assert_eq!((small.height, small.rectangle_width), (125.0, 600.0));
        assert_eq!((large.height, large.rectangle_width), (250.0, 1200.0));
        assert_eq!((large.extents_width, large.extents_height), (1160.0, 800.0));
    }
}

#[test]
fn columns_grow_with_their_text() {
    let mut place = MTextContext {
        attachment: 1,
        x_axis_dir: v(1.0, 0.0),
        insertion: v(7.0, 8.0),
        rect_width: 10.0,
        rect_height: 20.0,
        extents_width: 9.0,
        extents_height: 19.0,
        column_type: 2,
        columns: Some(MTextColumns {
            num_heights: 1,
            width: 10.0,
            gutter: 2.0,
            auto_height: false,
            flow_reversed: false,
            heights: vec![5.0],
        }),
    };
    widen(&mut place, 2.0);
    assert_eq!(place.insertion, v(7.0, 8.0));
    assert_eq!((place.rect_width, place.rect_height), (20.0, 40.0));
    let columns = place.columns.unwrap();
    assert_eq!((columns.width, columns.gutter), (20.0, 4.0));
    assert_eq!(columns.heights, [10.0]);
}

/// A block at the origin with a text at (30, 0), at 1:50, and at 1:100 as
/// large again; the text with scales of its own, or without.
pub(crate) fn tag(doc: &mut Document, scales: &[Handle; 3], own: bool) -> EntityId {
    doc.add_block_record("TAG", Vector3::ZERO).unwrap();
    let mut insert = Insert::new("TAG", v(100.0, 0.0));
    let mut name = AttributeEntity::new("N".to_owned(), "A".to_owned());
    (name.insertion_point, name.height) = (v(130.0, 0.0), 125.0);
    name.common.handle = doc.cad_mut().allocate_handle();
    insert.attributes.push(name);
    let id = put(doc, EntityType::Insert(insert));
    let place = |times: f64| ObjectContextKind::BlkRef {
        rotation: 0.0,
        insertion: v(100.0, 0.0),
        scale_factor: Vector3::new(times, times, times),
    };
    annotate(
        doc,
        id,
        vec![(scales[1], place(1.0)), (scales[2], place(2.0))],
    );
    if own {
        let text = vec![(scales[1], at(130.0, 0.0)), (scales[2], at(160.0, 0.0))];
        let root = looks(doc, Handle::new(id), text);
        if let Some(EntityType::Insert(insert)) = doc.cad_mut().get_entity_mut(handle(id)) {
            insert.attributes[0].common.xdictionary_handle = Some(root);
        }
    }
    id
}

#[test]
fn a_block_is_given_a_scale_with_its_texts() {
    for own in [true, false] {
        let (mut doc, scales) = drawing(4, 1.0);
        let id = tag(&mut doc, &scales, own);
        let before = seen(&mut doc, id, &ALL);
        let changed = doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
        assert_eq!(changed, done(1, 0, 0, 0));
        let after = seen(&mut doc, id, &ALL);
        assert_eq!(after[1..], before[1..]);
        // A fifth as far from where the block is, and as high.
        let (x, height) = before[1].unwrap();
        let side = x - 130.0;
        let there = after[0].unwrap();
        assert_eq!(there.1, height / 5.0, "own: {own}");
        assert!((there.0 - (106.0 + side / 5.0)).abs() <= 1.0, "{there:?}");
        // Its own data's go: block and texts are those of the nearest left.
        doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
        let read = read_again(&doc, false);
        for mut doc in [doc, read] {
            let left = seen(&mut doc, id, &ALL);
            assert_eq!(left, [after[0], None, after[2]], "own: {own}");
            let Some(EntityType::Insert(insert)) = doc.cad().get_entity(handle(id)) else {
                panic!("a block");
            };
            assert_eq!(insert.x_scale(), 2.0);
            assert_eq!(insert.attributes[0].insertion_point.x, 160.0);
            assert_eq!(insert.attributes[0].height, 250.0);
            let looks = doc.looks_of(&insert.attributes[0].common).len();
            assert_eq!(looks, if own { 2 } else { 0 });
        }
    }
}

fn dimension_place(block: Handle) -> ObjectContextKind {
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
            dimline_pt: v(9000.0, 1000.0),
        },
    })
}

/// An annotative dimension of 9000 at 1:50, its block by the program.
pub(crate) fn dimension(doc: &mut Document, scales: &[Handle; 3]) -> EntityId {
    let mut made = DimensionAligned::new(v(0.0, 0.0), v(9000.0, 0.0));
    made.definition_point = v(9000.0, 1000.0);
    made.base.definition_point = made.definition_point;
    let made = Dimension::Aligned(made);
    let parts = crate::dimension_block::generate_at(doc.cad(), &made, "0", 50.0).unwrap();
    let id = put(doc, EntityType::Dimension(Box::new(made)));
    let (name, block) = doc.own_anonymous_block(handle(id), "", "*D").unwrap();
    for part in parts {
        doc.add_copy(part, block).unwrap();
    }
    if let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(handle(id)) {
        d.base_mut().block_name = name;
        let mut mark = ExtendedDataRecord::new(MARK);
        mark.add_value(XDataValue::Integer16(1));
        d.base_mut().common.extended_data.add_record(mark);
    }
    annotate(doc, id, vec![(scales[1], dimension_place(block))]);
    id
}

#[test]
fn a_dimension_is_drawn_for_the_scale_given() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    let blocks = doc.cad().block_records.iter().count();
    let before = seen(&mut doc, id, &["1:50"])[0].unwrap();
    let changed = doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    assert_eq!(changed, done(1, 0, 0, 0));
    assert_eq!(doc.cad().block_records.iter().count(), blocks + 1);
    let after = seen(&mut doc, id, &["1:50", "1:100"]);
    assert_eq!(after[0], Some(before));
    let there = after[1].unwrap();
    assert!(
        (there.1 / before.1 - 2.0).abs() < 0.01,
        "{there:?} {before:?}"
    );
    // Its line stays where it was put.
    doc.set_current_annotation_scale("1:100").unwrap();
    let on_line = |doc: &Document| {
        let items = drawn(doc, id, &doc.model_sight());
        items.iter().any(|item| {
            let b = item.shape.bounds();
            b.min().y() == 1000.0 && b.max().y() == 1000.0 && b.width() > 5000.0
        })
    };
    assert!(on_line(&doc));
    // The look says where its text is.
    let common = doc.cad().get_entity(handle(id)).unwrap().common();
    let looks = kept_looks(&doc, common);
    let ObjectContextKind::Dim(place) = &looks[1].1.kind else {
        panic!("a dimension's");
    };
    assert_eq!(place.def_pt.x, 4500.0);
    assert!(place.def_pt.y > 1000.0, "{:?}", place.def_pt);
    // Without its own, it is the other, and the block of the one gone goes.
    doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
    assert_eq!(doc.cad().block_records.iter().count(), blocks);
    let read = read_again(&doc, false);
    for mut doc in [doc.snapshot(), read] {
        assert_eq!(seen(&mut doc, id, &["1:50", "1:100"]), [None, Some(there)]);
        assert!(on_line(&doc));
    }
    // And the other way round.
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    assert_eq!(seen(&mut doc, id, &["1:50", "1:100"]), [Some(before), None]);
}

#[test]
fn a_dimensional_constraint_is_not_given_scales() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    let link = doc.cad_mut().allocate_handle();
    let dependency = acadrust::objects::AssociativeObject {
        handle: link,
        dxf_name: "ACDBASSOCDEPENDENCY".to_owned(),
        ..Default::default()
    };
    doc.cad_mut()
        .objects
        .insert(link, ObjectType::Associative(dependency));
    let e = doc.cad_mut().get_entity_mut(handle(id)).unwrap();
    e.common_mut().reactors.push(link);
    let changed = doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    assert_eq!(changed, done(0, 0, 0, 1));
}

#[test]
fn the_block_of_a_scale_another_dimension_draws_by_stays() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    let shared = doc.dimension_block_name(id);
    let mut other = DimensionAligned::new(v(0.0, 0.0), v(1.0, 0.0));
    other.base.block_name.clone_from(&shared);
    put(
        &mut doc,
        EntityType::Dimension(Box::new(Dimension::Aligned(other))),
    );
    doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
    assert!(doc.cad().block_records.get(&shared).is_some());
    // So does one that another draws by at a scale it is not at now.
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    let common = doc.cad().get_entity(handle(id)).unwrap().common();
    let ObjectContextKind::Dim(place) = kept_looks(&doc, common).remove(1).1.kind else {
        panic!("a dimension's");
    };
    let shared = doc.block_named_by(place.block).unwrap();
    let mut other = DimensionAligned::new(v(0.0, 0.0), v(1.0, 0.0));
    other.base.block_name = doc.dimension_block_name(id);
    let other = put(
        &mut doc,
        EntityType::Dimension(Box::new(Dimension::Aligned(other))),
    );
    let looks = vec![
        (scales[1], dimension_place(Handle::NULL)),
        (scales[2], dimension_place(place.block)),
    ];
    annotate(&mut doc, other, looks);
    doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    assert!(doc.cad().block_records.get(&shared).is_some());
}

impl Document {
    fn dimension_block_name(&self, id: EntityId) -> String {
        match self.cad().get_entity(handle(id)) {
            Some(EntityType::Dimension(d)) => d.base().block_name.clone(),
            other => panic!("{other:?}"),
        }
    }
}

#[test]
fn a_hatch_keeps_its_pattern_on_the_paper() {
    for in_view in [false, true] {
        let (mut doc, scales) = drawing(4, 1.0);
        let line = HatchPatternLine {
            angle: 0.5,
            base_point: Vector2::new(1.0, 2.0),
            offset: Vector2::new(0.0, 3.0),
            dash_lengths: vec![4.0, -1.0],
        };
        let mut hatch = Hatch::new();
        hatch.pattern.lines = vec![line.clone()];
        hatch.pattern_scale = 50.0;
        let id = put(&mut doc, EntityType::Hatch(Box::new(hatch)));
        let place = HatchScaleContext {
            pattern_lines: vec![line],
            pattern_scale: 50.0,
            pattern_base: v(0.0, 0.0),
            loops: Vec::new(),
        };
        let place = if in_view {
            ObjectContextKind::HatchView(HatchViewContext {
                hatch: place,
                view: Handle::NULL,
                view_normal: v(0.0, 0.0),
                view_rotation: 0.0,
                evaluate_hatch: false,
            })
        } else {
            ObjectContextKind::HatchScale(place)
        };
        annotate(&mut doc, id, vec![(scales[1], place)]);
        doc.change_object_scales(&[id], &[100.0], &[50.0]).unwrap();
        let Some(EntityType::Hatch(hatch)) = doc.cad().get_entity(handle(id)) else {
            panic!("a hatch");
        };
        assert_eq!(hatch.pattern_scale, 100.0);
        let line = &hatch.pattern.lines[0];
        assert_eq!((line.angle, line.offset.y), (0.5, 6.0));
        assert_eq!((line.base_point.x, line.base_point.y), (2.0, 4.0));
        assert_eq!(line.dash_lengths, [8.0, -2.0]);
    }
}

#[test]
fn a_leader_is_not_given_scales_but_loses_them() {
    let (mut doc, scales) = drawing(4, 1.0);
    let leader = Leader::from_vertices(vec![v(0.0, 0.0), v(10.0, 0.0)]);
    let id = put(&mut doc, EntityType::Leader(leader));
    let place = |x: f64| {
        ObjectContextKind::Leader(LeaderContext {
            points: vec![v(0.0, 0.0), v(x, 0.0)],
            x_direction: v(1.0, 0.0),
            annotation_enabled: false,
            insertion_offset: v(0.0, 0.0),
            endpoint_projection: v(0.0, 0.0),
        })
    };
    annotate(
        &mut doc,
        id,
        vec![(scales[1], place(10.0)), (scales[2], place(20.0))],
    );
    let text = note(&mut doc, &scales);
    doc.begin_change().unwrap();
    let changed = doc.change_object_scales(&[id], &[75.0], &[]).unwrap();
    assert_eq!(changed, done(0, 0, 0, 1));
    let change = doc.commit_change().unwrap();
    assert!(change.summary().is_empty(), "the list neither");
    assert_eq!(doc.kept_scales().len(), 3);
    let changed = doc.change_object_scales(&[id, text], &[75.0], &[50.0]);
    assert_eq!(changed.unwrap(), done(1, 2, 0, 1));
    assert_eq!(names(&doc, id), ["1:100"]);
    let Some(EntityType::Leader(leader)) = doc.cad().get_entity(handle(id)) else {
        panic!("a leader");
    };
    assert_eq!(leader.vertices[1].x, 20.0);
}

#[test]
fn what_the_engine_does_not_read_is_never_all_that_is_left() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let leaves = doc.leaves_of(doc.cad().get_entity(handle(id)).unwrap().common());
    // Its look at 1:100 is one the engine only knows the scale of.
    let unread = ObjectType::Unknown {
        type_name: "ACDB_NEWOBJECTCONTEXTDATA_CLASS".to_owned(),
        handle: leaves[1],
        owner: Handle::NULL,
        raw_dxf_codes: None,
        raw_dwg_data: None,
        raw_dwg_version: None,
        raw_dwg_handle_bits: 0,
    };
    doc.cad_mut().objects.insert(leaves[1], unread);
    doc.cad_mut().context_scales.insert(leaves[1], scales[2]);
    assert_eq!(names(&doc, id), ["1:50", "1:100"]);
    let changed = doc.change_object_scales(&[id], &[], &[50.0]).unwrap();
    assert_eq!(changed, done(0, 0, 1, 0));
    // The nearest that can be read is what a new one starts as.
    doc.change_object_scales(&[id], &[90.0], &[]).unwrap();
    assert_eq!(seen(&mut doc, id, &["1:90"])[0].unwrap().1, 225.0);
}

fn plain(doc: &mut Document) -> EntityId {
    let mut text = Text::with_value("PLAIN", v(10.0, 20.0));
    text.height = 125.0;
    put(doc, EntityType::Text(text))
}

#[test]
fn a_text_is_made_annotative_for_the_current_scale() {
    let (mut doc, _) = drawing(4, 1.0);
    doc.cad_mut().app_ids.remove(MARK);
    let id = plain(&mut doc);
    doc.set_current_annotation_scale("1:50").unwrap();
    let before = boxed(&drawn(&doc, id, &doc.model_sight()));
    let said = doc.object_scales(&[id]);
    assert_eq!((said.annotative.len(), said.switchable), (0, 1));
    doc.begin_change().unwrap();
    assert!(doc.set_annotative(id, true).unwrap());
    let mut change = doc.commit_change().unwrap();
    assert_eq!(change.summary().modified(), [id]);
    assert!(!doc.set_annotative(id, true).unwrap(), "it is already");
    assert!(doc.cad().app_ids.contains(MARK), "who marked it is named");
    // It has the size it had, which is that on the paper at 1:50.
    let said = doc.object_scales(&[id]);
    assert_eq!(
        (said.annotative.as_slice(), said.with_current),
        (&[id][..], 1)
    );
    assert_eq!(said.paper_heights, [2.5]);
    for mut doc in [
        read_again(&doc, false),
        read_again(&doc, true),
        doc.snapshot(),
    ] {
        assert_eq!(seen(&mut doc, id, &ALL), [None, Some(before), None]);
        let e = doc.cad().get_entity(handle(id)).unwrap();
        assert!(e.common().extended_data.get_record(MARK).is_some());
    }
    doc.undo_change(&mut change).unwrap();
    assert!(doc.object_scales(&[id]).annotative.is_empty());
    assert_eq!(boxed(&drawn(&doc, id, &doc.model_sight())), before);
}

#[test]
fn a_text_no_longer_annotative_stays_as_it_is_seen() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let there = seen(&mut doc, id, &ALL)[2].unwrap();
    // The current one is 1:100 since: what is seen is not its own data.
    assert!(doc.set_annotative(id, false).unwrap());
    assert!(!doc.set_annotative(id, false).unwrap(), "it is not now");
    for mut doc in [read_again(&doc, false), read_again(&doc, true), doc] {
        assert_eq!(seen(&mut doc, id, &ALL), [Some(there); 3]);
        assert!(!doc.has_annotations());
        let common = doc.cad().get_entity(handle(id)).unwrap().common().clone();
        assert_eq!(common.xdictionary_handle, None);
        assert!(common.extended_data.get_record(MARK).is_none());
    }
}

#[test]
fn what_else_its_extension_dictionary_has_stays() {
    let (mut doc, _) = drawing(4, 1.0);
    let id = plain(&mut doc);
    let cad = doc.cad_mut();
    let [root, other] = [(); 2].map(|()| cad.allocate_handle());
    for (handle, owner, entries) in [
        (root, Handle::new(id), vec![("MINE".to_owned(), other)]),
        (other, root, Vec::new()),
    ] {
        let mut made = acadrust::objects::Dictionary::new();
        (made.handle, made.owner, made.entries) = (handle, owner, entries);
        cad.objects.insert(handle, ObjectType::Dictionary(made));
    }
    let e = cad.get_entity_mut(handle(id)).unwrap();
    e.common_mut().xdictionary_handle = Some(root);
    let entries = |doc: &Document| match doc.cad().objects.get(&root) {
        Some(ObjectType::Dictionary(d)) => d.entries.len(),
        _ => 0,
    };
    doc.set_annotative(id, true).unwrap();
    doc.set_annotative(id, false).unwrap();
    let objects = doc.cad().objects.len();
    doc.set_annotative(id, true).unwrap();
    assert_eq!((entries(&doc), names(&doc, id).len()), (2, 1));
    doc.set_annotative(id, false).unwrap();
    assert_eq!((entries(&doc), names(&doc, id).len()), (1, 0));
    let common = doc.cad().get_entity(handle(id)).unwrap().common();
    assert!(common.extended_data.get_record(MARK).is_none());
    assert_eq!(doc.cad().objects.len(), objects, "nothing is left behind");
}

#[test]
fn only_texts_of_the_model_are_made_annotative() {
    let (mut doc, scales) = drawing(4, 1.0);
    let tag = tag(&mut doc, &scales, false);
    let line = acadrust::entities::Line::from_points(v(0.0, 0.0), v(1.0, 0.0));
    let line = put(&mut doc, EntityType::Line(line));
    for id in [tag, line] {
        assert_eq!(doc.object_scales(&[id]).switchable, 0);
    }
    assert!(doc.set_annotative(line, true).is_err());
    assert!(doc.set_annotative(tag, false).is_err());
    assert!(doc.set_annotative_height(tag, 5.0, true).is_err());
    assert!(doc.set_annotative(9999, true).is_err());
    let text = plain(&mut doc);
    let sheet = doc.cad_mut().add_layout("A-01").unwrap();
    doc.bring_to_front(Space::Layout(sheet.value())).unwrap();
    assert_eq!(doc.working_annotation_scale(), None);
    assert_eq!(doc.object_scales(&[text]).switchable, 0);
    assert!(doc.set_annotative(text, true).is_err());
}

#[test]
fn what_objects_have_is_said_together() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let (only, text) = (note(&mut doc, &scales), plain(&mut doc));
    doc.change_object_scales(&[only], &[], &[100.0]).unwrap();
    doc.set_current_annotation_scale("1:100").unwrap();
    let other = note(&mut doc, &scales);
    let said = doc.object_scales(&[id, only, text, other, 9999]);
    assert_eq!(said.annotative, [id, only, other]);
    assert_eq!((said.switchable, said.with_current), (4, 2));
    assert_eq!(said.sets, [vec![50.0, 100.0], vec![50.0]]);
    assert_eq!(said.current.unwrap().name, "1:100");
    let held: Vec<_> = said
        .scales
        .iter()
        .map(|s| (s.scale.name.as_str(), s.objects))
        .collect();
    assert_eq!(held, [("1:10", 0), ("1:50", 3), ("1:100", 2)]);
    // As high on the paper; in the model one is seen at its nearest scale.
    assert_eq!(said.paper_heights, [2.5]);
    assert_eq!(said.heights, [250.0, 125.0]);
}

#[test]
fn an_entered_viewport_says_its_own_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.set_current_annotation_scale("1:100").unwrap();
    let sheet = doc.cad_mut().add_layout("A-01").unwrap();
    doc.bring_to_front(Space::Layout(sheet.value())).unwrap();
    let made = crate::NewViewport {
        edge: crate::ViewportEdge::Frame(arq_geometry::Bounds2::new(p(0.0, 0.0), p(200.0, 100.0))),
        view: None,
        visual_style: "2dwireframe".to_owned(),
        locked: false,
    };
    let window = doc.add_viewport(&made).unwrap();
    let change = crate::ViewportChange {
        reduction: Some(50.0),
        ..Default::default()
    };
    doc.change_viewport(window, &change).unwrap();
    doc.enter_viewport(Some(window)).unwrap();
    let said = doc.object_scales(&[id]);
    assert_eq!(said.current.unwrap().name, "1:50");
    assert_eq!((said.with_current, said.heights), (1, vec![125.0]));
}

#[test]
fn a_height_is_said_on_the_paper_or_in_the_model() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let before = seen(&mut doc, id, &ALL);
    doc.set_annotative_height(id, 5.0, true).unwrap();
    assert_eq!(doc.object_scales(&[id]).paper_heights, [5.0]);
    let after = seen(&mut doc, id, &ALL);
    for (before, after) in before.iter().zip(&after) {
        assert_eq!(after.map(|(_, h)| h), before.map(|(_, h)| h * 2.0));
    }
    // The current scale is 1:100 since: 300 there are 3 on the paper.
    doc.set_annotative_height(id, 300.0, false).unwrap();
    assert_eq!(doc.object_scales(&[id]).paper_heights, [3.0]);
    assert!(doc.set_annotative_height(id, 0.0, true).is_err());
    let text = plain(&mut doc);
    assert!(doc.set_annotative_height(text, 5.0, true).is_err());
}

#[test]
fn a_scale_is_as_small_as_it_is_whatever_it_is_called() {
    // In metres, the list says 1000 = n but for one called 1:1 that says
    // 1 = 1: what has it is as large as at 1:1000.
    let (mut doc, scales) = drawing(6, 1000.0);
    let id = note(&mut doc, &scales);
    // Written by another program: nothing says what it was measured by.
    doc.keep_said(&[("scale_measure", None), ("scale_edited", None)]);
    let odd = scales[1];
    let mut scale = acadrust::objects::Scale::new("1:1", 1.0, 1.0);
    scale.handle = odd;
    scale.owner_handle = match doc.cad().objects.get(&odd) {
        Some(ObjectType::Scale(there)) => there.owner_handle,
        _ => Handle::NULL,
    };
    doc.cad_mut().objects.insert(odd, ObjectType::Scale(scale));
    let said = |doc: &Document| {
        let held = doc.object_scales(&[id]).scales.into_iter();
        let held = held.filter(|s| s.objects > 0);
        held.map(|s| (s.scale.name, s.scale.reduction.round()))
            .collect::<Vec<_>>()
    };
    let both = [("1:100".to_owned(), 100.0), ("1:1".to_owned(), 1000.0)];
    assert_eq!(said(&doc), both);
    let untouched = doc.snapshot();
    doc.set_current_annotation_scale("1:1").unwrap();
    let held = doc.object_scales(&[id]);
    assert_eq!(held.current.map(|s| s.reduction), Some(1000.0));
    assert_eq!(held.with_current, 1);
    // Taken away and given again, it is the same one.
    let changed = doc.change_object_scales(&[id], &[], &[1000.0]).unwrap();
    assert_eq!(changed, done(0, 1, 0, 0));
    assert_eq!(said(&doc), both[..1]);
    let changed = doc.change_object_scales(&[id], &[1000.0], &[]).unwrap();
    assert_eq!(changed, done(1, 0, 0, 0));
    let sizes: Vec<_> = doc.object_scales(&[id]).sets;
    assert_eq!(sizes, [vec![100.0, 1000.0]]);
    // And another really is 1:1.
    for mut doc in [doc, untouched] {
        doc.change_object_scales(&[id], &[1.0], &[]).unwrap();
        assert_eq!(doc.object_scales(&[id]).sets, [vec![1.0, 100.0, 1000.0]]);
    }
}
