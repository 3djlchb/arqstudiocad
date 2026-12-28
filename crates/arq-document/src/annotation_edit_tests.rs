//! Tests of moving and copying annotative objects (a submodule of
//! `annotation_edit`).

use arq_geometry::Vector2 as Offset;

use super::*;
use crate::annotation::tests::{annotate, at, boxed, drawing, drawn, note, put, v};
use crate::seen::Sight;

fn moved(x: f64, y: f64) -> Transform2 {
    Transform2::translation(Offset::new(x, y).unwrap())
}

/// Where the text is at each of its scales, and how high.
fn places(doc: &mut Document, id: EntityId) -> [(f64, f64); 2] {
    ["1:50", "1:100"].map(|scale| {
        doc.set_current_annotation_scale(scale).unwrap();
        let sight: Sight = doc.model_sight();
        boxed(&drawn(doc, id, &sight))
    })
}

#[test]
fn moving_a_text_moves_it_at_every_scale() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let before = places(&mut doc, id);
    doc.begin_change().unwrap();
    doc.transform_entity(id, moved(300.0, 0.0)).unwrap();
    let mut change = doc.commit_change().unwrap();
    let after = places(&mut doc, id);
    assert_eq!(after, before.map(|(x, height)| (x + 300.0, height)));
    // All of it is one step back.
    doc.undo_change(&mut change).unwrap();
    assert_eq!(places(&mut doc, id), before);
}

#[test]
fn a_copy_has_its_scales_and_goes_its_own_way() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let before = places(&mut doc, id);
    let copy = doc.copy_entity(id).unwrap();
    assert_eq!(places(&mut doc, copy), before);
    doc.transform_entity(copy, moved(0.0, 50.0)).unwrap();
    doc.transform_entity(copy, moved(70.0, 0.0)).unwrap();
    assert_eq!(places(&mut doc, id), before, "the first one stays");
    let there = before.map(|(x, height)| (x + 70.0, height));
    assert_eq!(places(&mut doc, copy), there);
    // It is hidden where its scale is not, as the first one is.
    doc.set_all_annotations_visible(false);
    doc.set_current_annotation_scale("1:10").unwrap();
    assert!(drawn(&doc, copy, &doc.model_sight()).is_empty());
    let bytes = doc.to_dwg_bytes().unwrap();
    let mut read =
        Document::read(bytes, crate::FileFormat::Dwg, std::path::Path::new("a.dwg")).unwrap();
    assert_eq!(places(&mut read, copy), there);
}

#[test]
fn a_dimension_is_moved_and_copied_with_the_blocks_of_its_scales() {
    use acadrust::entities::DimensionAligned;
    use acadrust::objects::DimContext;
    use acadrust::tables::BlockRecord;
    let (mut doc, scales) = drawing(4, 1.0);
    let mut looks = Vec::new();
    for (n, x) in [(1, 10.0), (2, 20.0)] {
        let mut record = BlockRecord::new(format!("*D{n}"));
        record.handle = doc.cad_mut().allocate_handle();
        let block = record.handle;
        doc.cad_mut().block_records.add(record).unwrap();
        let mut line = acadrust::entities::Line::from_points(v(x, 0.0), v(x, 5.0));
        line.common.owner_handle = block;
        doc.cad_mut().add_entity(EntityType::Line(line)).unwrap();
        let place = DimContext {
            def_pt: Vector2::new(x, 1.0),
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
        };
        looks.push((scales[n], ObjectContextKind::Dim(place)));
    }
    let mut dimension = DimensionAligned::new(v(0.0, 0.0), v(5.0, 0.0));
    dimension.base.block_name = "*D1".to_owned();
    // Annotative by its style too: the program does not make its block.
    let id = put(
        &mut doc,
        EntityType::Dimension(Box::new(Dimension::Aligned(dimension))),
    );
    annotate(&mut doc, id, looks);
    let at_100 = |doc: &mut Document, id| {
        doc.set_current_annotation_scale("1:100").unwrap();
        let sight = doc.model_sight();
        drawn(doc, id, &sight)[0].shape.bounds().min().x()
    };
    assert_eq!(at_100(&mut doc, id), 20.0);
    let copy = doc.copy_entity(id).unwrap();
    doc.transform_entity(copy, moved(100.0, 0.0)).unwrap();
    assert_eq!(at_100(&mut doc, copy), 120.0);
    assert_eq!(at_100(&mut doc, id), 20.0);
    doc.transform_entity(id, moved(7.0, 0.0)).unwrap();
    assert_eq!(
        (at_100(&mut doc, id), at_100(&mut doc, copy)),
        (27.0, 120.0)
    );
}

#[test]
fn a_block_and_its_texts_are_moved_at_every_scale() {
    use acadrust::entities::{AttributeEntity, Insert};
    let (mut doc, scales) = drawing(4, 1.0);
    doc.add_block_record("TAG", Vector3::ZERO).unwrap();
    let mut insert = Insert::new("TAG", v(0.0, 0.0));
    let mut name = AttributeEntity::new("N".to_owned(), "A".to_owned());
    (name.insertion_point, name.height) = (v(0.0, 0.0), 125.0);
    name.common.handle = doc.cad_mut().allocate_handle();
    insert.attributes.push(name);
    let id = put(&mut doc, EntityType::Insert(insert));
    let place = |x: f64, times: f64| ObjectContextKind::BlkRef {
        rotation: 0.0,
        insertion: v(x, 0.0),
        scale_factor: Vector3::new(times, times, times),
    };
    let looks = vec![(scales[1], place(0.0, 1.0)), (scales[2], place(900.0, 2.0))];
    annotate(&mut doc, id, looks);
    // Its text has places of its own, not the block's.
    let text = vec![(scales[1], at(0.0, 0.0)), (scales[2], at(500.0, 0.0))];
    let root = crate::annotation::tests::looks(&mut doc, Handle::new(id), text);
    if let Some(EntityType::Insert(insert)) = doc.cad_mut().get_entity_mut(handle(id)) {
        insert.attributes[0].common.xdictionary_handle = Some(root);
    }
    let before = places(&mut doc, id);
    assert_eq!(before[1].0 - before[0].0, 500.0);
    let copy = doc.copy_entity(id).unwrap();
    doc.transform_entity(copy, moved(40.0, 0.0)).unwrap();
    assert_eq!(places(&mut doc, copy), before.map(|(x, h)| (x + 40.0, h)));
    assert_eq!(places(&mut doc, id), before);
}
