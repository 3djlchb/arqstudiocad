use std::f64::consts::PI;

use acadrust::entities::table::{CellStylePropertyFlags as P, TableBreakRange};
use acadrust::entities::{Insert, Line as CodecLine, MText, Table};
use acadrust::types::{Color as CodecColor, Vector3};
use acadrust::{EntityType, Handle};
use arq_geometry::snap::SnapKind;
use arq_geometry::{Line, Point2, Transform2, Vector2};

use crate::drawing::{DrawItem, Shape};
use crate::entity::{Color, EntityId};
use crate::translate::handle;
use crate::{BlockObjects, Document, GripKind};

const WIDTHS: [f64; 2] = [10.0, 20.0];
const HEIGHTS: [f64; 3] = [6.0, 4.0, 4.0];
/// Where the table is inserted, its top left corner.
const AT: (f64, f64) = (100.0, 50.0);

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn moved(x: f64, y: f64) -> Transform2 {
    Transform2::translation(Vector2::new(x, y).unwrap())
}

fn mirror(a: (f64, f64), b: (f64, f64)) -> Transform2 {
    Transform2::mirror(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap())
}

/// A table of 2 columns and 3 rows, 30 by 14, with the block a producer
/// stores for it: its grid, and the text of its second row's first cell.
fn with_table(doc: &mut Document, name: &str) -> EntityId {
    let owner = doc.add_block_record(name, Vector3::ZERO).unwrap();
    let mut line = |a: (f64, f64), b: (f64, f64)| {
        let mut line = CodecLine::from_coords(a.0, a.1, 0.0, b.0, b.1, 0.0);
        line.common.color = CodecColor::ByBlock;
        doc.add_copy(EntityType::Line(line), owner).unwrap();
    };
    for x in [0.0, 10.0, 30.0] {
        line((x, 0.0), (x, -14.0));
    }
    for y in [0.0, -6.0, -10.0, -14.0] {
        line((0.0, y), (30.0, y));
    }
    let mut text = MText::with_value("Door", Vector3::new(1.0, -8.0, 0.0));
    text.height = 1.5;
    text.rectangle_width = 8.0;
    text.attachment_point = acadrust::entities::AttachmentPoint::MiddleLeft;
    text.common.color = CodecColor::ByBlock;
    doc.add_copy(EntityType::MText(Box::new(text)), owner)
        .unwrap();
    let mut table = Table::new(Vector3::new(AT.0, AT.1, 0.0), 3, 2);
    for (column, width) in table.columns.iter_mut().zip(WIDTHS) {
        column.width = width;
    }
    for (row, height) in table.rows.iter_mut().zip(HEIGHTS) {
        row.height = height;
    }
    table.set_cell_text(1, 0, "Door");
    table.block_record_handle = Some(owner);
    table.common.layer = "0".to_owned();
    let style =
        doc.cad().objects.iter().find_map(|(h, o)| {
            matches!(o, acadrust::objects::ObjectType::TableStyle(_)).then_some(*h)
        });
    table.table_style_handle = Some(style.expect("a new drawing has a table style"));
    doc.add_copy(EntityType::Table(Box::new(table)), Handle::NULL)
        .unwrap()
}

fn new() -> (Document, EntityId) {
    let mut doc = Document::new();
    let id = with_table(&mut doc, "*T1");
    (doc, id)
}

fn table(doc: &Document, id: EntityId) -> &Table {
    match doc.cad().get_entity(handle(id)) {
        Some(EntityType::Table(t)) => t,
        other => panic!("not a table: {other:?}"),
    }
}

fn table_mut(doc: &mut Document, id: EntityId) -> &mut Table {
    match doc.cad_mut().get_entity_mut(handle(id)) {
        Some(EntityType::Table(t)) => t,
        other => panic!("not a table: {other:?}"),
    }
}

fn block_name(doc: &Document, id: EntityId) -> String {
    super::block_record(doc.cad(), table(doc, id))
        .expect("a block")
        .name
        .clone()
}

fn contents(doc: &Document, name: &str) -> Vec<EntityType> {
    let mut parts: Vec<EntityType> = doc.cad().entities_in_block(name).cloned().collect();
    for part in &mut parts {
        part.common_mut().handle = Handle::NULL;
        part.common_mut().owner_handle = Handle::NULL;
    }
    parts
}

type Segment = ((f64, f64), (f64, f64));

fn rounded(v: f64) -> f64 {
    (v * 1e6).round() / 1e6 + 0.0
}

fn segment(a: (f64, f64), b: (f64, f64)) -> Segment {
    let r = |p: (f64, f64)| (rounded(p.0), rounded(p.1));
    let (a, b) = (r(a), r(b));
    if a <= b { (a, b) } else { (b, a) }
}

/// The straight lines drawn that are as long as a row or a column of the
/// grid is, texts' strokes left out, sorted.
fn grid(items: &[DrawItem], shortest: f64) -> Vec<Segment> {
    let mut lines: Vec<Segment> = items
        .iter()
        .filter_map(|item| match &item.shape {
            Shape::Line(l) if l.length() > shortest => Some(segment(
                (l.start().x(), l.start().y()),
                (l.end().x(), l.end().y()),
            )),
            _ => None,
        })
        .collect();
    lines.sort_by(|a, b| a.partial_cmp(b).unwrap());
    lines
}

/// The grid of a table with its corner at `at`, taken by `t`.
fn expected(at: (f64, f64), t: Transform2) -> Vec<Segment> {
    let place = |x: f64, y: f64| {
        let q = t.apply_point(p(at.0 + x, at.1 + y));
        (q.x(), q.y())
    };
    let mut lines: Vec<Segment> = [0.0, 10.0, 30.0]
        .iter()
        .map(|&x| segment(place(x, 0.0), place(x, -14.0)))
        .chain(
            [0.0, -6.0, -10.0, -14.0]
                .iter()
                .map(|&y| segment(place(0.0, y), place(30.0, y))),
        )
        .collect();
    lines.sort_by(|a, b| a.partial_cmp(b).unwrap());
    lines
}

fn drawn(doc: &Document, id: EntityId) -> Vec<DrawItem> {
    doc.drawing(id).unwrap()
}

/// The text of the table as it is drawn: where, which way and how high.
fn text(doc: &Document, id: EntityId) -> (f64, f64, f64, f64) {
    doc.table_parts(table(doc, id), None)
        .iter()
        .find_map(|e| match e {
            EntityType::MText(m) => Some((
                rounded(m.insertion_point.x),
                rounded(m.insertion_point.y),
                rounded(m.rotation.rem_euclid(2.0 * PI)),
                rounded(m.height),
            )),
            _ => None,
        })
        .expect("a text")
}

#[test]
fn it_is_drawn_from_its_block_where_it_is() {
    let (doc, id) = new();
    let items = drawn(&doc, id);
    assert_eq!(grid(&items, 13.0), expected(AT, Transform2::IDENTITY));
    assert_eq!(text(&doc, id), (101.0, 42.0, 0.0, 1.5), "its own height");
    let bounds = doc.entity(id).unwrap().bounds().unwrap();
    assert_eq!((bounds.min().x(), bounds.max().y()), AT);
    assert_eq!((bounds.max().x(), bounds.min().y()), (130.0, 36.0));
    // In space too, for the other views.
    assert_eq!(doc.space_drawing(id).unwrap().len(), items.len());
}

#[test]
fn its_direction_turns_it() {
    let (mut doc, id) = new();
    let angle: f64 = 0.5;
    table_mut(&mut doc, id).horizontal_direction = Vector3::new(angle.cos(), angle.sin(), 0.0);
    let turned = Transform2::rotation(p(AT.0, AT.1), angle).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, turned));
    assert_eq!(text(&doc, id).2, rounded(angle));
}

#[test]
fn a_block_stored_turned_is_not_turned_again() {
    for angle in [0.5, PI / 2.0, PI] {
        let (mut doc, id) = new();
        let about = Transform2::rotation(Point2::ORIGIN, angle).unwrap();
        let mut turned = table(&doc, id).clone();
        doc.change_table_block(&mut turned, |part| {
            crate::translate::transform_whole(part, about);
        })
        .unwrap();
        turned.horizontal_direction = Vector3::new(angle.cos(), angle.sin(), 0.0);
        *table_mut(&mut doc, id) = turned;
        let once = Transform2::rotation(p(AT.0, AT.1), angle).unwrap();
        assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, once), "{angle}");
        // Turned again, it follows.
        let more = Transform2::rotation(p(0.0, 0.0), 0.3).unwrap();
        doc.transform_entity(id, more).unwrap();
        assert_eq!(
            grid(&drawn(&doc, id), 13.0),
            expected(AT, once.then(more)),
            "{angle}"
        );
        assert_eq!(text(&doc, id).2, rounded(angle + 0.3));
    }
}

#[test]
fn a_square_table_turned_is_taken_as_stored_level() {
    // Turned a quarter clockwise, its size does not tell the two apart.
    let (mut doc, id) = new();
    let square = table_mut(&mut doc, id);
    square.rows[2].height += 16.0;
    square.horizontal_direction = Vector3::new(0.0, -1.0, 0.0);
    let turned = Transform2::rotation(p(AT.0, AT.1), -PI / 2.0).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, turned));
}

#[test]
fn its_box_is_what_it_draws_and_broken_it_is_mirrored_by_it() {
    // Broken in two: its second part at the right of the first.
    let (mut doc, id) = new();
    let owner = table(&doc, id).block_record_handle.unwrap();
    let second = CodecLine::from_coords(40.0, 0.0, 0.0, 70.0, 0.0, 0.0);
    doc.add_copy(EntityType::Line(second), owner).unwrap();
    let range = |start_row, end_row| TableBreakRange {
        position: Vector3::ZERO,
        start_row,
        end_row,
    };
    table_mut(&mut doc, id).break_ranges = vec![range(0, 1), range(2, 2)];
    let sides = |doc: &Document| {
        let bounds = doc.entity(id).unwrap().bounds().unwrap();
        (bounds.min().x(), bounds.max().x())
    };
    assert_eq!(sides(&doc), (100.0, 170.0));
    doc.transform_entity(id, mirror((0.0, 0.0), (0.0, 1.0)))
        .unwrap();
    assert_eq!(sides(&doc), (-170.0, -100.0));
}

#[test]
fn moved_it_keeps_its_block_and_turned_its_block_turns() {
    let (mut doc, id) = new();
    let before = contents(&doc, "*T1");
    let there = moved(7.0, -3.0);
    doc.transform_entity(id, there).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, there));
    assert_eq!(contents(&doc, "*T1"), before);
    let t = Transform2::rotation(p(1.0, 2.0), 1.2).unwrap();
    doc.transform_entity(id, t).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, there.then(t)));
    assert_eq!(block_name(&doc, id), "*T1");
    // As ProgeCAD, which draws the block as it is where the table is.
    assert_eq!(stored(&doc, id), turned_about_zero(1.2));
    // Turned back, it lies along X again.
    let back = Transform2::rotation(p(1.0, 2.0), -1.2).unwrap();
    doc.transform_entity(id, back).unwrap();
    assert_eq!(stored(&doc, id), turned_about_zero(0.0));
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, there));
}

/// The grid in the block of table `id`, as it is there.
fn stored(doc: &Document, id: EntityId) -> Vec<Segment> {
    let mut lines: Vec<Segment> = contents(doc, &block_name(doc, id))
        .iter()
        .filter_map(|part| match part {
            EntityType::Line(l) => Some(segment((l.start.x, l.start.y), (l.end.x, l.end.y))),
            _ => None,
        })
        .collect();
    lines.sort_by(|a, b| a.partial_cmp(b).unwrap());
    lines
}

fn turned_about_zero(angle: f64) -> Vec<Segment> {
    let turn = Transform2::rotation(Point2::ORIGIN, angle).unwrap();
    expected((0.0, 0.0), turn)
}

#[test]
fn a_turned_table_made_again_is_stored_turned() {
    for angle in [0.5, PI / 2.0, PI, -PI / 2.0] {
        let (mut doc, id) = new();
        let t = Transform2::rotation(p(AT.0, AT.1), angle).unwrap();
        doc.transform_entity(id, t).unwrap();
        doc.write_table_block(handle(id)).unwrap();
        let (lines, made) = (stored(&doc, id), table(&doc, id));
        // Two of its corners, beside the one it is placed by.
        let turn = Transform2::rotation(Point2::ORIGIN, angle).unwrap();
        for corner in [(made.total_width(), 0.0), (0.0, -made.total_height())] {
            let corner = turn.apply_point(p(corner.0, corner.1));
            let there = |end: (f64, f64)| {
                (end.0 - corner.x()).abs() < 1e-3 && (end.1 - corner.y()).abs() < 1e-3
            };
            let found = lines.iter().any(|line| there(line.0) || there(line.1));
            assert!(found, "{angle} {corner:?} {lines:?}");
        }
        assert_eq!(text(&doc, id).2, rounded(angle.rem_euclid(2.0 * PI)));
    }
}

#[test]
fn a_square_table_stored_turned_is_told_by_the_way_its_rows_go() {
    for angle in [PI / 2.0, -PI / 2.0] {
        let (mut doc, id) = new();
        let owner = table(&doc, id).block_record_handle.unwrap();
        table_mut(&mut doc, id).rows[2].height += 16.0;
        let low = CodecLine::from_coords(0.0, -30.0, 0.0, 30.0, -30.0, 0.0);
        doc.add_copy(EntityType::Line(low), owner).unwrap();
        let t = Transform2::rotation(p(AT.0, AT.1), angle).unwrap();
        doc.transform_entity(id, t).unwrap();
        assert_eq!(text(&doc, id).2, rounded(angle.rem_euclid(2.0 * PI)));
        // Turned again from there, not from X.
        doc.transform_entity(id, t).unwrap();
        assert_eq!(
            text(&doc, id).2,
            rounded((2.0 * angle).rem_euclid(2.0 * PI))
        );
    }
}

#[test]
fn with_no_lines_its_texts_tell_how_it_is_stored() {
    for angle in [0.05, 0.5, PI / 2.0, PI] {
        let (mut doc, id) = new();
        // A block with its text alone.
        let texts: Vec<EntityType> = contents(&doc, "*T1")
            .into_iter()
            .filter(|part| matches!(part, EntityType::MText(_)))
            .collect();
        let owner = doc.add_block_record("*T2", Vector3::ZERO).unwrap();
        for part in texts {
            doc.add_copy(part, owner).unwrap();
        }
        table_mut(&mut doc, id).block_record_handle = Some(owner);
        let t = Transform2::rotation(p(AT.0, AT.1), angle).unwrap();
        // The middle of the table, where both ways of storing it have it.
        let (x, y, _, _) = text(&doc, id);
        doc.transform_entity(id, t).unwrap();
        let to = t.apply_point(p(x, y));
        let (x, y, turn, _) = text(&doc, id);
        assert_eq!((x, y), (rounded(to.x()), rounded(to.y())), "{angle}");
        assert_eq!(turn, rounded(angle));
    }
}

#[test]
fn scaled_it_takes_its_sizes_with_it_and_not_its_style() {
    let (mut doc, id) = new();
    let style = crate::table_scale::style_of(doc.cad(), table(&doc, id))
        .unwrap()
        .clone();
    let t = Transform2::scaling(p(90.0, 40.0), 2.5).unwrap();
    doc.transform_entity(id, t).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected(AT, t));
    assert_eq!(text(&doc, id).3, 3.75);
    let scaled = table(&doc, id);
    assert_eq!((scaled.total_width(), scaled.total_height()), (75.0, 35.0));
    // What the style gives each row, now the table's own.
    let kept = [
        &style.title_row_style,
        &style.header_row_style,
        &style.data_row_style,
    ];
    for (row, kind) in scaled.rows.iter().zip(kept) {
        let own = row.cells[0].style.as_ref().unwrap();
        assert!(own.sets(P::TEXT_HEIGHT));
        assert!((own.text_height - kind.text_height * 2.5).abs() < 1e-12);
    }
    let margins = scaled.legacy_style_override.as_ref().unwrap();
    assert_eq!(
        margins.horizontal_cell_margin,
        Some(style.horizontal_margin * 2.5)
    );
    assert_eq!(
        margins.vertical_cell_margin,
        Some(style.vertical_margin * 2.5)
    );
    assert_eq!(
        crate::table_scale::style_of(doc.cad(), scaled),
        Some(&style)
    );
    // Scaled back, as it was; a second scale does not take the style again.
    doc.transform_entity(id, t.inverse()).unwrap();
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected(AT, Transform2::IDENTITY)
    );
    let own = table(&doc, id).rows[2].cells[1].style.as_ref().unwrap();
    assert!((own.text_height - style.data_row_style.text_height).abs() < 1e-12);
}

#[test]
fn scaled_a_table_of_the_later_form_says_it_row_by_row() {
    let (mut doc, id) = new();
    let stored = table_mut(&mut doc, id);
    for (row, kind) in stored.rows.iter_mut().zip([1, 2, 3]) {
        row.style_id = kind;
    }
    stored.break_ranges.push(TableBreakRange {
        position: Vector3::new(0.0, -2.0, 0.0),
        start_row: 0,
        end_row: 2,
    });
    let style = crate::table_scale::style_of(doc.cad(), table(&doc, id))
        .unwrap()
        .clone();
    doc.transform_entity(id, Transform2::scaling(p(0.0, 0.0), 2.0).unwrap())
        .unwrap();
    let scaled = table(&doc, id);
    let row = scaled.rows[2].style.as_ref().unwrap();
    assert!(row.sets(P::TEXT_HEIGHT));
    assert!((row.text_height - style.data_row_style.text_height * 2.0).abs() < 1e-12);
    assert!(scaled.rows[2].cells[0].style.is_none());
    let base = scaled.base_style.as_ref().unwrap();
    assert!(base.sets(P::MARGIN_LEFT) && base.margin_override_flags == 1);
    assert_eq!(base.margin_left, style.horizontal_margin * 2.0);
    assert_eq!(scaled.break_ranges[0].position.y, -4.0);
}

#[test]
fn mirrored_it_fills_the_mirrored_box_and_stays_readable() {
    // Across an upright axis: its columns still go left to right.
    let (mut doc, id) = new();
    let axis = mirror((0.0, 0.0), (0.0, 1.0));
    doc.transform_entity(id, axis).unwrap();
    let corner = (-130.0, 50.0);
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected(corner, Transform2::IDENTITY)
    );
    assert_eq!(text(&doc, id), (-129.0, 42.0, 0.0, 1.5));
    // Across a level axis: its rows still go down.
    let (mut doc, id) = new();
    doc.transform_entity(id, mirror((0.0, 0.0), (1.0, 0.0)))
        .unwrap();
    let corner = (100.0, -36.0);
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected(corner, Transform2::IDENTITY)
    );
    assert_eq!(text(&doc, id), (101.0, -44.0, 0.0, 1.5));
    // Mirrored twice, it is back.
    doc.transform_entity(id, mirror((0.0, 0.0), (1.0, 0.0)))
        .unwrap();
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected(AT, Transform2::IDENTITY)
    );
}

#[test]
fn mirrored_across_a_slope_its_text_reads_as_a_text_does() {
    for slope in [0.2, 0.7, 1.1, 1.5, 2.0, 2.9] {
        let axis = mirror((3.0, 5.0), (3.0 + f64::cos(slope), 5.0 + f64::sin(slope)));
        let (mut doc, id) = new();
        let alone = doc.add_text("Door", p(100.0, 50.0), 1.5, 0.0).unwrap();
        doc.transform_entity(id, axis).unwrap();
        doc.transform_entity(alone, axis).unwrap();
        let reading = doc.entity(alone).unwrap().text().unwrap().rotation();
        assert_eq!(
            text(&doc, id).2,
            rounded(reading.rem_euclid(2.0 * PI)),
            "{slope}"
        );
        // The same four corners as the mirrored box.
        let corners = |lines: Vec<Segment>| {
            let mut ends: Vec<_> = lines.into_iter().flat_map(|(a, b)| [a, b]).collect();
            ends.sort_by(|a, b| a.partial_cmp(b).unwrap());
            (ends[0], ends[ends.len() - 1])
        };
        assert_eq!(
            corners(grid(&drawn(&doc, id), 13.0)),
            corners(expected(AT, axis)),
            "{slope}"
        );
    }
}

#[test]
fn a_table_whose_rows_go_up_or_that_faces_down_is_carried_too() {
    // Rows up: its corner is the lower left one.
    let (mut doc, id) = new();
    let mut up = table(&doc, id).clone();
    let raise = moved(0.0, 14.0);
    doc.change_table_block(&mut up, |part| {
        crate::translate::transform_whole(part, raise);
    })
    .unwrap();
    *table_mut(&mut doc, id) = up;
    let high = (AT.0, AT.1 + 14.0);
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected(high, Transform2::IDENTITY)
    );
    doc.transform_entity(id, mirror((0.0, 0.0), (0.0, 1.0)))
        .unwrap();
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected((-130.0, 64.0), Transform2::IDENTITY)
    );
    let (mut doc, id) = (doc, id);
    doc.transform_entity(id, mirror((0.0, 0.0), (1.0, 0.0)))
        .unwrap();
    assert_eq!(
        grid(&drawn(&doc, id), 13.0),
        expected((-130.0, -50.0), Transform2::IDENTITY),
        "its rows still go up"
    );
    assert_eq!(table(&doc, id).insertion_point.y, -64.0);
    // Facing down, as a block reference would: seen from behind.
    let (mut doc, id) = new();
    let table = table_mut(&mut doc, id);
    table.normal = Vector3::new(0.0, 0.0, -1.0);
    table.horizontal_direction = Vector3::new(-1.0, 0.0, 0.0);
    let before = grid(&drawn(&doc, id), 13.0);
    assert_eq!(
        before,
        expected(
            (0.0, 0.0),
            mirror((0.0, 0.0), (0.0, 1.0)).then(moved(-100.0, 50.0))
        )
    );
    let t = moved(4.0, 9.0).then(Transform2::rotation(p(0.0, 0.0), 0.4).unwrap());
    let all = mirror((0.0, 0.0), (0.0, 1.0))
        .then(moved(-100.0, 50.0))
        .then(t);
    doc.transform_entity(id, t).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 13.0), expected((0.0, 0.0), all));
}

#[test]
fn a_copy_has_a_block_of_its_own() {
    let (mut doc, id) = new();
    let copy = doc.copy_entity(id).unwrap();
    assert_eq!(block_name(&doc, copy), "*T2");
    assert!(doc.cad().block_records.get("*T2").unwrap().flags.anonymous);
    assert_eq!(contents(&doc, "*T2"), contents(&doc, "*T1"));
    let before = drawn(&doc, id);
    assert_eq!(drawn(&doc, copy), before);
    doc.transform_entity(copy, Transform2::scaling(p(0.0, 0.0), 3.0).unwrap())
        .unwrap();
    assert_eq!(drawn(&doc, id), before, "the original stays");
}

#[test]
fn two_tables_of_one_block_part_when_one_is_scaled() {
    let (mut doc, id) = new();
    let other = doc.clone_entity(id, Handle::NULL).unwrap();
    assert_eq!(block_name(&doc, other), "*T1");
    let before = drawn(&doc, id);
    let t = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    doc.transform_entity(other, t).unwrap();
    assert_eq!(
        (block_name(&doc, other), drawn(&doc, id)),
        ("*T2".into(), before.clone())
    );
    assert_eq!(grid(&drawn(&doc, other), 13.0), expected(AT, t));
    // Its block stays while a table is drawn by it.
    let third = doc.clone_entity(id, Handle::NULL).unwrap();
    doc.delete_entity(third).unwrap();
    assert_eq!(drawn(&doc, id), before);
}

#[test]
fn erased_its_block_goes_and_undo_brings_both_back() {
    let (mut doc, id) = new();
    let before = drawn(&doc, id);
    doc.begin_change().unwrap();
    doc.delete_entity(id).unwrap();
    let mut change = doc.commit_change().unwrap();
    assert!(doc.cad().block_records.get("*T1").is_none());
    assert!(change.summary().deleted().contains(&id));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(
        (drawn(&doc, id), block_name(&doc, id)),
        (before, "*T1".into())
    );
    doc.redo_change(&mut change).unwrap();
    assert!(doc.cad().block_records.get("*T1").is_none() && doc.entity(id).is_none());
}

#[test]
fn a_scale_and_a_copy_are_undone_whole() {
    let (mut doc, id) = new();
    let before = drawn(&doc, id);
    let stored = table(&doc, id).clone();
    doc.begin_change().unwrap();
    let copy = doc.copy_entity(id).unwrap();
    doc.transform_entity(id, Transform2::scaling(p(0.0, 0.0), 2.0).unwrap())
        .unwrap();
    let after = drawn(&doc, id);
    let mut change = doc.commit_change().unwrap();
    assert_eq!(
        (change.summary().created(), change.summary().modified()),
        (&[copy][..], &[id][..])
    );
    doc.undo_change(&mut change).unwrap();
    assert_eq!(drawn(&doc, id), before);
    assert_eq!(table(&doc, id), &stored);
    assert!(doc.cad().block_records.get("*T2").is_none());
    doc.redo_change(&mut change).unwrap();
    assert_eq!((drawn(&doc, id), drawn(&doc, copy)), (after, before));
}

#[test]
fn exploded_it_leaves_what_it_drew_on_its_layer() {
    let (mut doc, id) = new();
    let layer = doc.create_layer("Schedules").unwrap();
    doc.set_entity_layer(id, layer).unwrap();
    doc.set_entity_color(id, Color::Index(3)).unwrap();
    doc.transform_entity(id, Transform2::rotation(p(0.0, 0.0), 0.3).unwrap())
        .unwrap();
    let before = drawn(&doc, id);
    let parts = doc.explode_table(id).unwrap();
    assert_eq!(parts.len(), 8);
    let after: Vec<Shape> = parts
        .iter()
        .flat_map(|&part| drawn(&doc, part))
        .map(|item| item.shape)
        .collect();
    assert_eq!(
        after,
        before.into_iter().map(|i| i.shape).collect::<Vec<_>>()
    );
    for part in parts {
        let part = doc.entity(part).unwrap();
        assert_eq!((part.layer(), part.color()), ("Schedules", Color::Index(3)));
    }
    assert!(doc.entity(id).is_none() && doc.cad().block_records.get("*T1").is_none());
}

#[test]
fn its_parts_change_layer_with_it() {
    let (mut doc, id) = new();
    let (first, second) = (
        doc.create_layer("First").unwrap(),
        doc.create_layer("Second").unwrap(),
    );
    doc.set_entity_layer(id, first).unwrap();
    // As AutoCAD stores them: on the table's own layer, one apart.
    let mut own = table(&doc, id).clone();
    let kept = std::cell::Cell::new(0);
    doc.change_table_block(&mut own, |part| {
        kept.set(kept.get() + 1);
        part.common_mut().layer = if kept.get() == 1 { "Other" } else { "First" }.to_owned();
    })
    .unwrap();
    *table_mut(&mut doc, id) = own;
    doc.create_layer("Other").unwrap();
    doc.set_entity_layer(id, second).unwrap();
    let layers = |doc: &Document| -> Vec<String> {
        contents(doc, &block_name(doc, id))
            .iter()
            .map(|e| e.common().layer.clone())
            .collect()
    };
    let after = layers(&doc);
    assert_eq!(after.iter().filter(|l| *l == "Second").count(), 7);
    assert_eq!(after.iter().filter(|l| *l == "Other").count(), 1);
    // Its layer off hides what is on it, and not what is not.
    doc.set_layer_visible(second, false).unwrap();
    assert_eq!(drawn(&doc, id).len(), 1);
    doc.set_layer_frozen(second, true).unwrap();
    assert!(drawn(&doc, id).is_empty());
}

#[test]
fn it_is_picked_and_snapped_by_what_it_draws() {
    let (mut doc, id) = new();
    let grips = doc.grips(&[id]);
    // Its insertion point, and those of its columns, its rows and its corner.
    assert_eq!(grips.len(), 7);
    assert_eq!(
        (grips[0].kind, grips[0].point),
        (GripKind::Insertion, p(AT.0, AT.1))
    );
    let snaps = doc.object_points3(id);
    assert_eq!(snaps.len(), 1);
    assert_eq!((snaps[0].0, snaps[0].1.x()), (SnapKind::Insertion, 100.0));
    // The ends of its grid, in space.
    let ends = doc.reference_points3(&[id]);
    assert!(
        ends.iter()
            .any(|(k, q)| *k == SnapKind::Endpoint && (q.x(), q.y()) == (130.0, 36.0)),
        "{ends:?}"
    );
    // STRETCH moves it whole, by its insertion point.
    let details: Vec<_> = doc.entity(id).unwrap().details().to_vec();
    assert!(
        details.contains(&("Rows".to_owned(), "3".to_owned())),
        "{details:?}"
    );
    doc.transform_entity(id, moved(1.0, 0.0)).unwrap();
    assert_eq!(doc.grips(&[id])[0].point, p(101.0, 50.0));
}

/// A block "Sheet" holding the table, its base point at the origin.
fn in_a_block(doc: &mut Document, id: EntityId) {
    doc.define_block(
        "Sheet",
        p(0.0, 0.0),
        &[id],
        BlockObjects::Delete,
        &crate::BlockDefinition::default(),
        false,
    )
    .unwrap();
}

fn insert(doc: &mut Document, change: impl FnOnce(&mut Insert)) -> EntityId {
    let mut ins = Insert::new("Sheet", Vector3::new(5.0, 6.0, 0.0));
    change(&mut ins);
    doc.add_copy(EntityType::Insert(ins), Handle::NULL).unwrap()
}

#[test]
fn inside_a_block_it_follows_the_reference() {
    let (mut doc, id) = new();
    in_a_block(&mut doc, id);
    let turned = |scale: f64, angle: f64| {
        Transform2::scaling(p(0.0, 0.0), scale)
            .unwrap()
            .then(Transform2::rotation(p(0.0, 0.0), angle).unwrap())
            .then(moved(5.0, 6.0))
    };
    let placed = insert(&mut doc, |i| {
        i.set_x_scale(2.0);
        i.set_y_scale(2.0);
        i.rotation = 0.3;
    });
    let before = drawn(&doc, placed);
    assert_eq!(grid(&before, 13.0), expected(AT, turned(2.0, 0.3)));
    // Exploded, the table is one again, as big as it was seen.
    let parts = doc.explode_insert(placed).unwrap();
    assert_eq!(parts.len(), 1);
    assert_eq!(doc.entity(parts[0]).unwrap().kind(), "ACAD_TABLE");
    assert_eq!(
        grid(&drawn(&doc, parts[0]), 13.0),
        expected(AT, turned(2.0, 0.3))
    );
    // Stretched, which a table cannot be: its lines and texts.
    let placed = insert(&mut doc, |i| i.set_x_scale(3.0));
    let before = grid(&drawn(&doc, placed), 13.0);
    let parts = doc.explode_insert(placed).unwrap();
    assert_eq!(parts.len(), 8);
    let mut after: Vec<Segment> = parts
        .iter()
        .flat_map(|&part| grid(&drawn(&doc, part), 13.0))
        .collect();
    after.sort_by(|a, b| a.partial_cmp(b).unwrap());
    assert_eq!(after, before);
}

#[test]
fn the_block_editor_brings_back_a_table_it_scaled() {
    let (mut doc, id) = new();
    in_a_block(&mut doc, id);
    let placed = insert(&mut doc, |i| i.insert_point = Vector3::ZERO);
    let mut editor = doc.block_editor("Sheet").unwrap();
    let inside = editor.entities()[0].id();
    let t = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    editor.transform_entity(inside, t).unwrap();
    doc.replace_block_contents("Sheet", &editor).unwrap();
    assert_eq!(grid(&drawn(&doc, placed), 13.0), expected(AT, t));
    let blocks = doc
        .cad()
        .block_records
        .iter()
        .filter(|r| r.name.starts_with("*T"))
        .count();
    assert_eq!(blocks, 1, "the one it had before is gone");
}

#[test]
fn a_block_shown_in_a_cell_is_in_use() {
    let (mut doc, id) = new();
    let window = doc.add_block_record("Window", Vector3::ZERO).unwrap();
    assert_eq!(doc.unused_blocks(), ["Window"]);
    table_mut(&mut doc, id).rows[2].cells[1] = acadrust::entities::table::TableCell::block(window);
    assert!(doc.unused_blocks().is_empty());
}

#[test]
fn stored_with_no_block_it_is_still_drawn_and_carried() {
    let (mut doc, id) = new();
    let table = table_mut(&mut doc, id);
    (table.block_record_handle, table.block_name) = (None, String::new());
    // By our own generator, its text as high as its style says: wider than
    // its column, so the grid is what is compared.
    let still = Transform2::scaling(p(0.0, 0.0), 1.0).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 9.0), expected(AT, still));
    let high = |doc: &Document| {
        let bounds = doc.entity(id).unwrap().bounds().unwrap();
        bounds.max().y() - bounds.min().y()
    };
    assert_eq!(high(&doc), 14.0);
    let t = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    doc.transform_entity(id, t).unwrap();
    assert_eq!(grid(&drawn(&doc, id), 18.0), expected(AT, t));
    assert_eq!(high(&doc), 28.0);
    assert!(doc.copy_entity(id).is_ok());
    assert!(!doc.explode_table(id).unwrap().is_empty());
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn a_sample_table_is_its_block_and_a_carried_one_is_saved() {
    let samples =
        std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    let folder = tempfile::tempdir().unwrap();
    for name in ["example_2000.dwg", "example_2007.dwg", "example_2013.dwg"] {
        let mut doc = Document::open(samples.join(name)).unwrap();
        let tables: Vec<EntityId> = doc
            .entities()
            .iter()
            .filter(|e| e.kind() == "ACAD_TABLE")
            .map(|e| e.id())
            .collect();
        assert_eq!(tables.len(), 1, "{name}");
        let id = tables[0];
        let bounds = doc.entity(id).unwrap().bounds().unwrap();
        let size = (bounds.width(), bounds.height());
        assert!(
            (size.0 - 571.5).abs() < 1e-6 && (size.1 - 182.0).abs() < 1e-6,
            "{name} {size:?}"
        );
        let t = Transform2::scaling(p(3000.0, 800.0), 0.5)
            .unwrap()
            .then(mirror((3000.0, 0.0), (3000.0, 1.0)))
            .then(Transform2::rotation(p(3000.0, 800.0), 0.7).unwrap());
        let copy = doc.copy_entity(id).unwrap();
        doc.transform_entity(copy, t).unwrap();
        for extension in ["dwg", "dxf"] {
            let path = folder.path().join(format!("{name}.{extension}"));
            doc.save(&path).unwrap();
            let read = Document::open(&path).unwrap();
            for (id, what) in [(id, "as read"), (copy, "carried")] {
                let (a, b) = (drawn(&doc, id), drawn(&read, id));
                assert!(a.len() > 40, "{name} {extension} {what}");
                assert_eq!(grid(&a, 50.0), grid(&b, 50.0), "{name} {extension} {what}");
                assert_eq!(text(&doc, id), text(&read, id), "{name} {extension} {what}");
            }
        }
    }
}
