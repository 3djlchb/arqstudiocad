//! Tests of where an object is at each of its scales (a submodule of
//! `scale_places`).

use acadrust::types::Vector3;

use super::*;
use crate::annotation::tests::{at, drawing, drawn, note, p, put, v};
use crate::dimension_edit::{DIMENSION_LINE_FIRST, DIMENSION_LINE_SECOND, DIMENSION_TEXT};
use crate::layouts::Space;
use crate::object_scales::tests::{dimension, read_again, tag};

type Places = Vec<(f64, f64)>;

fn by(x: f64, y: f64) -> Offset {
    Offset::new(x, y).unwrap()
}

/// Where the first grip of `id` is at each of `scales`.
fn places(doc: &Document, id: EntityId, scales: &[&str]) -> Places {
    let mut doc = doc.snapshot();
    let grip = |scale: &&str| {
        doc.set_current_annotation_scale(scale).unwrap();
        let point = doc.grips(&[id])[0].point;
        (point.x(), point.y())
    };
    scales.iter().map(grip).collect()
}

const BOTH: [&str; 2] = ["1:50", "1:100"];

/// Where the box of what `id` draws at `scale` starts.
fn corner(doc: &Document, id: EntityId, scale: &str) -> (f64, f64) {
    let mut doc = doc.snapshot();
    doc.set_current_annotation_scale(scale).unwrap();
    let items = drawn(&doc, id, &doc.model_sight());
    let mut boxes = items.iter().filter_map(|item| match item.shape {
        Shape::Text(b) => Some((b.min().x().round(), b.min().y().round())),
        _ => None,
    });
    boxes.next_back().expect("a text")
}

#[test]
fn a_text_moved_at_a_scale_stays_where_it_was_at_the_other() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    assert_eq!(places(&doc, id, &BOTH), [(0.0, 0.0), (1000.0, 0.0)]);
    // Its own data's scale, and one that is not.
    doc.set_current_annotation_scale("1:50").unwrap();
    doc.begin_change().unwrap();
    doc.move_where_seen(id, by(10.0, 20.0)).unwrap();
    let mut change = doc.commit_change().unwrap();
    let there = [(10.0, 20.0), (1000.0, 0.0)];
    assert_eq!(places(&doc, id, &BOTH), there);
    doc.undo_change(&mut change).unwrap();
    assert_eq!(places(&doc, id, &BOTH), [(0.0, 0.0), (1000.0, 0.0)]);
    doc.redo_change(&mut change).unwrap();
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.move_where_seen(id, by(-5.0, 7.0)).unwrap();
    let there = [(10.0, 20.0), (995.0, 7.0)];
    for doc in [
        doc.snapshot(),
        read_again(&doc, false),
        read_again(&doc, true),
    ] {
        assert_eq!(places(&doc, id, &BOTH), there);
    }
    // Moved whole, all of them go.
    doc.transform_entity(id, Transform2::translation(by(1.0, 1.0)))
        .unwrap();
    assert_eq!(places(&doc, id, &BOTH), [(11.0, 21.0), (996.0, 8.0)]);
}

#[test]
fn without_the_current_scale_the_one_that_is_seen_moves() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.set_current_annotation_scale("1:10").unwrap();
    assert_eq!(doc.grips(&[id])[0].point, p(0.0, 0.0));
    doc.move_where_seen(id, by(3.0, 0.0)).unwrap();
    assert_eq!(places(&doc, id, &BOTH), [(3.0, 0.0), (1000.0, 0.0)]);
    // Not seen, it has nothing to take it by.
    doc.set_all_annotations_visible(false);
    assert!(doc.grips(&[id]).is_empty());
    assert!(doc.other_places(&[id]).is_empty());
    doc.set_current_annotation_scale("1:100").unwrap();
    assert_eq!(doc.grips(&[id])[0].point, p(1000.0, 0.0));
    // It is put together all the same, where its own data have it.
    doc.set_current_annotation_scale("1:10").unwrap();
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(places(&doc, id, &BOTH), [(3.0, 0.0), (3.0, 0.0)]);
}

#[test]
fn a_file_moved_and_moved_again_keeps_each_place() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let (mut other, line) = measured();
    for (n, dxf) in [false, true, false].into_iter().enumerate() {
        doc = read_again(&doc, dxf);
        other = read_again(&other, dxf);
        let there = (n + 1) as f64;
        for (scale, side) in [("1:50", 1.0), ("1:100", -1.0)] {
            doc.set_current_annotation_scale(scale).unwrap();
            doc.move_where_seen(id, by(0.0, side)).unwrap();
            other.set_current_annotation_scale(scale).unwrap();
            let height = 1000.0 + side * there;
            other
                .set_dimension_grip(line, DIMENSION_LINE_FIRST, p(0.0, height))
                .unwrap();
        }
        let again = read_again(&doc, dxf);
        assert_eq!(places(&again, id, &BOTH), [(0.0, there), (1000.0, -there)]);
        let again = read_again(&other, dxf);
        for (scale, height) in [("1:50", 1000.0 + there), ("1:100", 1000.0 - there)] {
            assert_eq!(line_height(&again, line, scale), height, "{scale}");
            assert_eq!(grips(&again, line, scale)[2], (0.0, height), "{scale}");
        }
    }
}

#[test]
fn what_the_engine_does_not_read_is_left_where_it_is() {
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
    doc.set_current_annotation_scale("1:50").unwrap();
    assert!(doc.other_places(&[id]).is_empty());
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
}

#[test]
fn a_scale_the_list_has_twice_is_one_place() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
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
    let looks = vec![
        (scales[1], at(0.0, 0.0)),
        (scales[2], at(1000.0, 0.0)),
        (plan, at(1000.0, 0.0)),
    ];
    crate::annotation::tests::annotate(&mut doc, id, looks);
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(doc.other_places(&[id]).len(), 1);
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(places(&doc, id, &BOTH), [(0.0, 0.0), (0.0, 0.0)]);
}

#[test]
fn what_has_one_place_is_moved_whole() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.change_object_scales(&[id], &[], &[100.0]).unwrap();
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.move_where_seen(id, by(3.0, 0.0)).unwrap();
    assert_eq!(places(&doc, id, &["1:50"]), [(3.0, 0.0)]);
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
    let line = acadrust::entities::Line::from_points(v(0.0, 0.0), v(10.0, 0.0));
    let line = put(&mut doc, EntityType::Line(line));
    doc.move_where_seen(line, by(0.0, 5.0)).unwrap();
    assert_eq!(doc.grips(&[line])[0].point, p(0.0, 5.0));
    assert_eq!(doc.reset_places(line).unwrap(), PlacesReset::Together);
    assert!(doc.other_places(&[id, line, 9999]).is_empty());
    assert!(doc.move_where_seen(9999, by(0.0, 5.0)).is_err());
}

#[test]
fn on_the_paper_of_a_sheet_there_is_no_scale_to_move_at() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let sheet = doc.cad_mut().add_layout("A-01").unwrap();
    doc.bring_to_front(Space::Layout(sheet.value())).unwrap();
    doc.move_where_seen(id, by(2.0, 0.0)).unwrap();
    assert!(doc.other_places(&[id]).is_empty());
    assert_eq!(doc.grips(&[id])[0].point, p(2.0, 0.0));
    doc.bring_to_front(Space::Model).unwrap();
    assert_eq!(places(&doc, id, &BOTH), [(2.0, 0.0), (1002.0, 0.0)]);
}

#[test]
fn a_block_goes_with_its_texts_at_that_scale_alone() {
    for own in [true, false] {
        for (moves, stays) in [("1:50", "1:100"), ("1:100", "1:50")] {
            let (mut doc, scales) = drawing(4, 1.0);
            let id = tag(&mut doc, &scales, own);
            let before = [moves, stays].map(|scale| corner(&doc, id, scale));
            doc.set_current_annotation_scale(moves).unwrap();
            doc.move_where_seen(id, by(400.0, 30.0)).unwrap();
            for doc in [doc.snapshot(), read_again(&doc, false)] {
                let case = format!("own: {own}, at {moves}");
                assert_eq!(places(&doc, id, &[moves]), [(500.0, 30.0)], "{case}");
                assert_eq!(places(&doc, id, &[stays]), [(100.0, 0.0)], "{case}");
                let (x, y) = before[0];
                assert_eq!(corner(&doc, id, moves), (x + 400.0, y + 30.0), "{case}");
                assert_eq!(corner(&doc, id, stays), before[1], "{case}");
            }
            // And back to one place, seen from either.
            doc.set_current_annotation_scale(stays).unwrap();
            assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
            assert_eq!(places(&doc, id, &[moves]), [(100.0, 0.0)]);
            assert_eq!(corner(&doc, id, moves), before[0]);
            assert_eq!(corner(&doc, id, stays), before[1]);
            assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
        }
    }
}

#[test]
fn a_text_of_a_block_whose_own_data_are_of_another_scale_stays_right() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = tag(&mut doc, &scales, true);
    // Its text's own data become those of 1:100, the block's staying.
    let Some(EntityType::Insert(insert)) = doc.cad().get_entity(handle(id)) else {
        panic!("a block");
    };
    let leaves = doc.leaves_of(&insert.attributes[0].common);
    for (n, leaf) in leaves.into_iter().enumerate() {
        let Some(ObjectType::ObjectContextData(data)) = doc.cad_mut().objects.get_mut(&leaf) else {
            panic!("a look");
        };
        data.is_default = n == 1;
    }
    if let Some(EntityType::Insert(insert)) = doc.cad_mut().get_entity_mut(handle(id)) {
        let text = &mut insert.attributes[0];
        (text.insertion_point, text.height) = (v(160.0, 0.0), 250.0);
    }
    let before = BOTH.map(|scale| corner(&doc, id, scale));
    doc.set_current_annotation_scale("1:50").unwrap();
    doc.move_where_seen(id, by(400.0, 0.0)).unwrap();
    assert_eq!(corner(&doc, id, "1:50"), (before[0].0 + 400.0, before[0].1));
    assert_eq!(corner(&doc, id, "1:100"), before[1]);
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.move_where_seen(id, by(0.0, 60.0)).unwrap();
    assert_eq!(corner(&doc, id, "1:50"), (before[0].0 + 400.0, before[0].1));
    assert_eq!(corner(&doc, id, "1:100"), (before[1].0, before[1].1 + 60.0));
}

#[test]
fn resetting_takes_the_place_of_the_scale_that_is_seen() {
    for scale in BOTH {
        let (mut doc, scales) = drawing(4, 1.0);
        let id = note(&mut doc, &scales);
        let to = places(&doc, id, &[scale])[0];
        doc.set_current_annotation_scale(scale).unwrap();
        assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
        assert_eq!(places(&doc, id, &BOTH), [to, to]);
    }
    // The own data's scale among those put, neither the first nor the last.
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    let looks = [2, 1, 0].map(|n| (scales[n], at(n as f64 * 1000.0, 0.0)));
    crate::annotation::tests::annotate(&mut doc, id, looks.to_vec());
    doc.change_object_scales(&[id], &[20.0], &[]).unwrap();
    doc.set_current_annotation_scale("1:20").unwrap();
    doc.move_where_seen(id, by(0.0, 70.0)).unwrap();
    let to = places(&doc, id, &["1:20"])[0];
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    let every = ["1:10", "1:20", "1:50", "1:100"];
    assert_eq!(places(&doc, id, &every), [to; 4]);
    // One placed by its second point is put by it, both going together.
    let (mut doc, scales) = drawing(4, 1.0);
    let mut text = acadrust::entities::Text::with_value("NOTE", v(-50.0, 0.0));
    text.height = 125.0;
    text.horizontal_alignment = acadrust::entities::TextHorizontalAlignment::Center;
    text.alignment_point = Some(v(0.0, 0.0));
    let id = put(&mut doc, EntityType::Text(text));
    let centered = |start: f64, middle: f64| match at(start, 0.0) {
        ObjectContextKind::Text { insertion, .. } => ObjectContextKind::Text {
            horizontal_mode: 1,
            rotation: 0.0,
            insertion,
            alignment: Vector2::new(middle, 0.0),
        },
        other => other,
    };
    let looks = vec![
        (scales[1], centered(-50.0, 0.0)),
        (scales[2], centered(900.0, 1000.0)),
    ];
    crate::annotation::tests::annotate(&mut doc, id, looks);
    assert_eq!(places(&doc, id, &BOTH), [(0.0, 0.0), (1000.0, 0.0)]);
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(places(&doc, id, &BOTH), [(0.0, 0.0), (0.0, 0.0)]);
    let e = doc.cad().get_entity(handle(id)).unwrap();
    let Some(EntityType::Text(there)) = doc.at_size(e, 100.0).map(|at| at.e) else {
        panic!("a text");
    };
    assert_eq!(there.insertion_point, v(-100.0, 0.0));
}

#[test]
fn far_from_the_origin_what_rounding_leaves_is_no_other_place() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.transform_entity(id, Transform2::translation(by(6e6, 6e6)))
        .unwrap();
    for (apart, reset) in [(2e-7, PlacesReset::Together), (1e-3, PlacesReset::Moved)] {
        let looks = vec![(scales[1], at(6e6, 6e6)), (scales[2], at(6e6 + apart, 6e6))];
        crate::annotation::tests::annotate(&mut doc, id, looks);
        assert_eq!(doc.reset_places(id).unwrap(), reset, "{apart}");
    }
}

#[test]
fn the_other_places_are_what_is_drawn_there() {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = note(&mut doc, &scales);
    doc.change_object_scales(&[id], &[10.0], &[]).unwrap();
    for (scale, others) in [
        ("1:50", vec!["1:100", "1:10"]),
        ("1:100", vec!["1:50", "1:10"]),
        ("1:10", vec!["1:50", "1:100"]),
    ] {
        doc.set_current_annotation_scale(scale).unwrap();
        let shapes = doc.other_places(&[id]);
        let boxes: Places = shapes.iter().map(start).collect();
        let there: Places = others.iter().map(|at| corner(&doc, id, at)).collect();
        assert_eq!(boxes, there, "at {scale}");
    }
}

fn start(shape: &Shape) -> (f64, f64) {
    let b = shape.bounds();
    (b.min().x().round(), b.min().y().round())
}

#[test]
fn a_block_draws_its_texts_where_they_are_at_the_other_scale() {
    for own in [true, false] {
        let (mut doc, scales) = drawing(4, 1.0);
        let id = tag(&mut doc, &scales, own);
        doc.set_current_annotation_scale("1:50").unwrap();
        let shapes = doc.other_places(&[id]);
        assert_eq!(start(shapes.last().unwrap()), corner(&doc, id, "1:100"));
        if let Some(EntityType::Insert(insert)) = doc.cad_mut().get_entity_mut(handle(id)) {
            insert.attributes[0].flags.invisible = true;
        }
        doc.sync_entity(id);
        let shapes = doc.other_places(&[id]);
        assert!(!shapes.iter().any(|s| matches!(s, Shape::Text(_))));
    }
}

#[test]
fn a_dimension_is_drawn_where_it_is_at_the_other_scale() {
    let (mut doc, id) = measured();
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.set_dimension_grip(id, DIMENSION_LINE_FIRST, p(0.0, 3000.0))
        .unwrap();
    // The points it measures, as other programs have them in its blocks.
    let blocks: Vec<Handle> = doc.cad().block_records.iter().map(|r| r.handle).collect();
    for block in blocks {
        let point = acadrust::entities::Point::from_coords(0.0, 0.0, 0.0);
        doc.add_copy(EntityType::Point(point), block).unwrap();
    }
    for (scale, other) in [("1:50", 3000.0), ("1:100", 1000.0)] {
        doc.set_current_annotation_scale(scale).unwrap();
        let shapes = doc.other_places(&[id]);
        let lines = shapes.iter().map(Shape::bounds);
        let long: Vec<f64> = lines
            .filter(|b| b.height() < 1e-9 && b.width() > 5000.0)
            .map(|b| b.min().y())
            .collect();
        assert_eq!(long, [other], "at {scale}");
        let texts = shapes.iter().filter(|s| matches!(s, Shape::Text(_)));
        assert_eq!(texts.count(), 1);
        let point = |s: &Shape| matches!(s, Shape::Point(_) | Shape::Marker(_));
        assert!(!shapes.iter().any(point));
    }
}

// --- Dimensions ---

/// The grips of the dimension `id` at `scale`, in their order.
fn grips(doc: &Document, id: EntityId, scale: &str) -> Places {
    let mut doc = doc.snapshot();
    doc.set_current_annotation_scale(scale).unwrap();
    let grips = doc.grips(&[id]);
    let indices: Vec<_> = grips.iter().filter_map(|g| g.vertex_index).collect();
    assert_eq!(indices, [0, 1, 2, 3, 4]);
    let place = |x: f64| (x * 1000.0).round() / 1000.0;
    let point = |g: &crate::Grip| (place(g.point.x()), place(g.point.y()));
    grips.iter().map(point).collect()
}

/// A dimension of 9000 at 1:50 and 1:100, its line at 1000.
fn measured() -> (Document, EntityId) {
    let (mut doc, scales) = drawing(4, 1.0);
    let id = dimension(&mut doc, &scales);
    doc.change_object_scales(&[id], &[100.0], &[]).unwrap();
    doc.set_current_annotation_scale("1:50").unwrap();
    (doc, id)
}

/// How high the dimension line is drawn at `scale`.
fn line_height(doc: &Document, id: EntityId, scale: &str) -> f64 {
    let mut doc = doc.snapshot();
    doc.set_current_annotation_scale(scale).unwrap();
    let items = drawn(&doc, id, &doc.model_sight());
    let line = items.iter().find_map(|item| {
        let b = item.shape.bounds();
        (b.height() < 1e-9 && b.width() > 5000.0).then(|| b.min().y())
    });
    line.expect("a dimension line")
}

#[test]
fn a_dimension_line_has_its_height_at_each_scale() {
    for (moves, stays) in [("1:50", "1:100"), ("1:100", "1:50")] {
        for index in [DIMENSION_LINE_FIRST, DIMENSION_LINE_SECOND] {
            let (mut doc, id) = measured();
            let before = grips(&doc, id, stays);
            let blocks = doc.cad().block_records.iter().count();
            doc.set_current_annotation_scale(moves).unwrap();
            let shapes = doc
                .dimension_grip_shapes(id, index, p(0.0, 3000.0))
                .unwrap();
            assert!(shapes.iter().any(|s| s.bounds().min().y() == 3000.0));
            assert!(!shapes.iter().any(|s| matches!(s, Shape::Text(_))));
            assert_eq!(line_height(&doc, id, moves), 1000.0, "nothing changed yet");
            doc.set_dimension_grip(id, index, p(0.0, 3000.0)).unwrap();
            assert_eq!(doc.cad().block_records.iter().count(), blocks);
            for doc in [
                doc.snapshot(),
                read_again(&doc, false),
                read_again(&doc, true),
            ] {
                assert_eq!(line_height(&doc, id, moves), 3000.0, "{moves}");
                assert_eq!(line_height(&doc, id, stays), 1000.0, "{moves}");
                assert_eq!(grips(&doc, id, stays), before);
                assert_eq!(grips(&doc, id, moves)[2], (0.0, 3000.0));
            }
        }
    }
}

#[test]
fn what_a_dimension_measures_is_the_same_at_every_scale() {
    let (mut doc, id) = measured();
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.set_dimension_grip(id, DIMENSION_LINE_FIRST, p(0.0, 3000.0))
        .unwrap();
    doc.set_dimension_grip(id, DIMENSION_SECOND, p(6000.0, 0.0))
        .unwrap();
    for doc in [doc.snapshot(), read_again(&doc, false)] {
        for (scale, height) in [("1:50", 1000.0), ("1:100", 3000.0)] {
            let at = grips(&doc, id, scale);
            assert_eq!(at[1], (6000.0, 0.0), "{scale}");
            assert_eq!(at[3], (6000.0, height), "{scale}");
            assert_eq!(at[4].0, 3000.0, "its text in the middle, {scale}");
            assert_eq!(line_height(&doc, id, scale), height, "{scale}");
        }
        let Some(EntityType::Dimension(d)) = doc.cad().get_entity(handle(id)) else {
            panic!("a dimension");
        };
        assert_eq!(d.base().actual_measurement, 6000.0);
    }
    // The other way round, from the scale of its own data.
    doc.set_current_annotation_scale("1:50").unwrap();
    doc.set_dimension_grip(id, DIMENSION_FIRST, p(-1000.0, 0.0))
        .unwrap();
    for scale in BOTH {
        assert_eq!(grips(&doc, id, scale)[0], (-1000.0, 0.0), "{scale}");
    }
    // One that would measure nothing changes nothing.
    let before = grips(&doc, id, "1:50");
    let onto = doc.set_dimension_grip(id, DIMENSION_FIRST, p(6000.0, 0.0));
    assert!(onto.is_err());
    assert_eq!(grips(&doc, id, "1:50"), before);
    assert!(doc.set_dimension_grip(id, 8, p(0.0, 0.0)).is_err());
    assert!(doc.dimension_grip_shapes(id, 8, p(0.0, 0.0)).is_err());
}

#[test]
fn a_dimensions_text_is_put_at_one_scale_and_reset_at_all() {
    let (mut doc, id) = measured();
    let before = [grips(&doc, id, "1:50"), grips(&doc, id, "1:100")];
    doc.set_current_annotation_scale("1:100").unwrap();
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(2000.0, 4000.0))
        .unwrap();
    assert_eq!(grips(&doc, id, "1:50"), before[0]);
    let there = grips(&doc, id, "1:100")[4];
    assert_eq!(there, (2000.0, 4000.0));
    // A point moved draws both again, the text where each has it.
    doc.set_dimension_grip(id, DIMENSION_SECOND, p(8000.0, 0.0))
        .unwrap();
    let (x, y) = grips(&doc, id, "1:50")[4];
    assert!(x == 4000.0 && y > 1000.0 && y < 1100.0, "{y}");
    assert_eq!(grips(&doc, id, "1:100")[4].0, 2000.0);
    // Seen at 1:50, all are as there: the text no longer put by the user.
    doc.set_current_annotation_scale("1:50").unwrap();
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(line_height(&doc, id, "1:100"), 1000.0);
    assert_eq!(grips(&doc, id, "1:100")[4].0, 4000.0);
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
    // Put by the user at one of them, the line being in one place.
    doc.set_current_annotation_scale("1:100").unwrap();
    let (x, y) = grips(&doc, id, "1:100")[4];
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(x, y)).unwrap();
    let there = grips(&doc, id, "1:100")[4];
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
    doc.set_dimension_grip(id, DIMENSION_SECOND, p(9000.0, 0.0))
        .unwrap();
    assert_eq!(grips(&doc, id, "1:100")[4], there);
    // And elsewhere.
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(1500.0, 5000.0))
        .unwrap();
    let there = line_height(&doc, id, "1:100");
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    for doc in [doc.snapshot(), read_again(&doc, false)] {
        assert_eq!(line_height(&doc, id, "1:50"), there);
        assert_eq!(grips(&doc, id, "1:50")[4].0, 1500.0);
    }
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(handle(id)) else {
        panic!("a dimension");
    };
    assert_eq!(d.base().definition_point.y, there);
    // Only along its line.
    let (_, y) = grips(&doc, id, "1:100")[4];
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(2500.0, y))
        .unwrap();
    assert_eq!(line_height(&doc, id, "1:100"), there);
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Moved);
    assert_eq!(grips(&doc, id, "1:50")[4].0, 2500.0);
}

#[test]
fn a_block_that_draws_another_dimension_too_is_left_to_it() {
    for scale in BOTH {
        let (mut doc, id) = measured();
        doc.set_current_annotation_scale(scale).unwrap();
        let e = doc.entity_where_seen(id).unwrap().into_owned();
        let mut copy = e.clone();
        copy.common_mut().handle = Handle::NULL;
        copy.common_mut().xdictionary_handle = None;
        let copy = put(&mut doc, copy);
        doc.set_dimension_grip(id, DIMENSION_LINE_FIRST, p(0.0, 3000.0))
            .unwrap();
        assert_eq!(line_height(&doc, copy, scale), 1000.0, "{scale}");
        for scale in BOTH {
            // Whichever its own data are of.
            let mut doc = doc.snapshot();
            let other = if scale == "1:50" { 100.0 } else { 50.0 };
            let before = line_height(&doc, id, scale);
            doc.change_object_scales(&[id], &[], &[other]).unwrap();
            assert_eq!(line_height(&doc, id, scale), before, "{scale}");
        }
        assert_eq!(line_height(&doc, id, scale), 3000.0, "{scale}");
    }
}

#[test]
fn what_is_not_put_at_each_scale_yet_is_said_and_moved_whole() {
    let (mut doc, id) = measured();
    // The grips' Move takes the points it measures: all of it.
    doc.move_where_seen(id, by(0.0, 500.0)).unwrap();
    for scale in BOTH {
        assert_eq!(grips(&doc, id, scale)[0], (0.0, 500.0), "{scale}");
        assert_eq!(line_height(&doc, id, scale), 1500.0, "{scale}");
    }
    // A dimensional constraint has no grips of these.
    assert!(doc.dimension_where_seen(id).is_some());
    let link = doc.cad_mut().allocate_handle();
    let network = acadrust::objects::AssociativeObject {
        handle: link,
        dxf_name: "ACDBASSOCDEPENDENCY".into(),
        ..acadrust::objects::AssociativeObject::default()
    };
    let network = ObjectType::Associative(network);
    doc.cad_mut().objects.insert(link, network);
    if let Some(e) = doc.cad_mut().get_entity_mut(handle(id)) {
        e.common_mut().reactors.push(link);
    }
    assert!(doc.dimension_where_seen(id).is_none());
    assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Unable);
    let mut hatch = acadrust::entities::Hatch::new();
    hatch.pattern_scale = 1.0;
    let hatch = put(&mut doc, EntityType::Hatch(Box::new(hatch)));
    let leader = acadrust::entities::Leader::new();
    let leader = put(&mut doc, EntityType::Leader(leader));
    let scales = ["1:50", "1:100"].map(|name| {
        let kept = doc.kept_scales();
        kept.iter().find(|s| s.name == name).unwrap().handle
    });
    for id in [hatch, leader] {
        let look = ObjectContextKind::BlkRef {
            rotation: 0.0,
            insertion: Vector3::ZERO,
            scale_factor: v(1.0, 1.0),
        };
        let looks = vec![(scales[0], look.clone()), (scales[1], look)];
        crate::annotation::tests::annotate(&mut doc, id, looks.clone());
        assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Unable);
        crate::annotation::tests::annotate(&mut doc, id, looks[..1].to_vec());
        assert_eq!(doc.reset_places(id).unwrap(), PlacesReset::Together);
    }
}

/// Found by a click, or drawn, where its texts are at any of its scales.
#[test]
fn a_block_reaches_as_far_as_its_texts_at_each_scale() {
    for own in [true, false] {
        let (mut doc, scales) = drawing(4, 1.0);
        let id = tag(&mut doc, &scales, own);
        let reach = doc.entity_reach(id).unwrap();
        for size in doc.sizes_read(doc.cad().get_entity(handle(id)).unwrap()) {
            let there = doc.entity_at_size(doc.cad().get_entity(handle(id)).unwrap(), size);
            let drawn = doc.block_extent(&there.unwrap()).unwrap();
            assert_eq!(reach.union(drawn), reach, "{own} {size}");
        }
        assert!(reach.height() >= 250.0, "{own}: the larger text whole");
    }
}
