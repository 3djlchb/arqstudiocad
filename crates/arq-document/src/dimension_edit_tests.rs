use acadrust::entities::Dimension;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use acadrust::{EntityType, Handle};
use arq_geometry::{Bounds2, Point2, Vector2};

use super::{
    DIMENSION_FIRST, DIMENSION_LINE_FIRST, DIMENSION_LINE_SECOND, DIMENSION_SECOND, DIMENSION_TEXT,
};
use crate::dimensions::DimensionSpec;
use crate::entity::EntityId;
use crate::{Document, DocumentError, GripKind};

fn v(x: f64, y: f64) -> Vector2 {
    Vector2::new(x, y).unwrap()
}

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A horizontal dimension from (0, 0) to (100, 30), its line at y = 60,
/// with ISO-25: text 2.5 high, gap 0.625, above the line.
fn usual(doc: &mut Document) -> EntityId {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(100.0, 30.0),
        location: p(50.0, 60.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

/// How far above its line ISO-25 puts a horizontal text's middle: the gap
/// and 7/12 of its height.
const LIFT: f64 = 0.625 + 2.5 * 7.0 / 12.0;

fn dimension(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn block(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let name = dimension(doc, id).base().block_name.clone();
    doc.cad().entities_in_block(&name).cloned().collect()
}

fn text_middle(parts: &[EntityType]) -> (f64, f64) {
    parts
        .iter()
        .find_map(|e| match e {
            EntityType::MText(m) => Some((m.insertion_point.x, m.insertion_point.y)),
            _ => None,
        })
        .expect("a text")
}

type Segment = ((f64, f64), (f64, f64));

fn lines(parts: &[EntityType]) -> Vec<Segment> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Line(l) => Some(((l.start.x, l.start.y), (l.end.x, l.end.y))),
            _ => None,
        })
        .collect()
}

fn near(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).abs() < 1e-6 && (a.1 - b.1).abs() < 1e-6
}

fn has_line(parts: &[EntityType], a: (f64, f64), b: (f64, f64)) -> bool {
    lines(parts)
        .iter()
        .any(|&(s, e)| (near(s, a) && near(e, b)) || (near(s, b) && near(e, a)))
}

/// The measured points and the definition point.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 3] {
    let dim = dimension(doc, id);
    let (a, b) = match dim {
        Dimension::Linear(l) => (l.first_point, l.second_point),
        Dimension::Aligned(a) => (a.first_point, a.second_point),
        _ => panic!("not linear or aligned"),
    };
    let d = dim.base().definition_point;
    [(a.x, a.y), (b.x, b.y), (d.x, d.y)]
}

fn grip_points(doc: &Document, id: EntityId) -> Vec<(f64, f64)> {
    doc.grips(&[id])
        .iter()
        .map(|g| (g.point.x(), g.point.y()))
        .collect()
}

fn set_text_movement(doc: &mut Document, movement: i16) {
    let name = doc.cad().header.current_dimstyle_name.clone();
    doc.cad_mut().dim_styles.get_mut(&name).unwrap().dimtmove = movement;
}

fn window(x0: f64, y0: f64, x1: f64, y1: f64) -> Vec<Bounds2> {
    vec![Bounds2::new(p(x0, y0), p(x1, y1))]
}

#[test]
fn a_dimension_has_its_origins_line_ends_and_text_as_grips() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let grips = doc.grips(&[id]);
    assert!(grips.iter().all(|g| g.kind == GripKind::Dimension));
    let indices: Vec<_> = grips.iter().map(|g| g.vertex_index).collect();
    assert_eq!(indices, (0..5).map(Some).collect::<Vec<_>>());
    let at = grip_points(&doc, id);
    assert!(near(at[DIMENSION_FIRST], (0.0, 0.0)));
    assert!(near(at[DIMENSION_SECOND], (100.0, 30.0)));
    assert!(near(at[DIMENSION_LINE_FIRST], (0.0, 60.0)));
    assert!(near(at[DIMENSION_LINE_SECOND], (100.0, 60.0)));
    assert!(near(at[DIMENSION_TEXT], (50.0, 60.0 + LIFT)));
}

#[test]
fn an_origin_moves_its_point_and_a_linear_line_stays() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    doc.set_dimension_grip(id, DIMENSION_SECOND, p(120.0, 10.0))
        .unwrap();
    let [first, second, definition] = points(&doc, id);
    assert!(near(first, (0.0, 0.0)));
    assert!(near(second, (120.0, 10.0)));
    assert!(near(definition, (120.0, 60.0)));
    assert!((dimension(&doc, id).base().actual_measurement - 120.0).abs() < 1e-9);
    let parts = block(&doc, id);
    assert!(has_line(&parts, (120.0, 10.625), (120.0, 61.25)));
    assert!(near(text_middle(&parts), (60.0, 60.0 + LIFT)));
}

#[test]
fn an_aligned_line_stays_as_far_from_its_points() {
    let mut doc = Document::new();
    let id = doc
        .add_dimension(&DimensionSpec {
            aligned: true,
            first: p(0.0, 0.0),
            second: p(100.0, 0.0),
            location: p(50.0, 20.0),
            rotation: 0.0,
            text: None,
            text_angle: None,
        })
        .unwrap()[0];
    // Turned a quarter: 20 to the left of its points, as it was.
    doc.set_dimension_grip(id, DIMENSION_SECOND, p(0.0, 100.0))
        .unwrap();
    let [_, second, definition] = points(&doc, id);
    assert!(near(second, (0.0, 100.0)));
    assert!(near(definition, (-20.0, 100.0)));
    assert!((dimension(&doc, id).base().actual_measurement - 100.0).abs() < 1e-9);
    // A line end moves the line through it.
    doc.set_dimension_grip(id, DIMENSION_LINE_FIRST, p(-35.0, 40.0))
        .unwrap();
    assert!(near(points(&doc, id)[2], (-35.0, 100.0)));
}

#[test]
fn a_line_end_moves_the_dimension_line_through_it() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    for (index, y) in [(DIMENSION_LINE_FIRST, 80.0), (DIMENSION_LINE_SECOND, 40.0)] {
        doc.set_dimension_grip(id, index, p(37.0, y)).unwrap();
        assert!(near(points(&doc, id)[2], (100.0, y)), "{index}");
        let parts = block(&doc, id);
        assert!(has_line(&parts, (0.0, 0.625), (0.0, y + 1.25)), "{index}");
        assert!(near(text_middle(&parts), (50.0, y + LIFT)), "{index}");
    }
}

#[test]
fn the_text_moves_its_line_with_it_by_dimtmove_0() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(70.0, 90.0))
        .unwrap();
    let dim = dimension(&doc, id);
    assert!(dim.base().text_user_positioned);
    // The text's middle where it was put, its line under it.
    assert!(near(points(&doc, id)[2], (100.0, 90.0 - LIFT)));
    let parts = block(&doc, id);
    assert!(near(text_middle(&parts), (70.0, 90.0)));
    assert!(near(grip_points(&doc, id)[DIMENSION_TEXT], (70.0, 90.0)));
    // Moved with the line after.
    doc.set_dimension_grip(id, DIMENSION_LINE_SECOND, p(100.0, 40.0))
        .unwrap();
    assert!(near(text_middle(&block(&doc, id)), (70.0, 40.0 + LIFT)));
    assert!(near(
        grip_points(&doc, id)[DIMENSION_TEXT],
        (70.0, 40.0 + LIFT)
    ));
    // Past the second extension line: the line runs on under it.
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(130.0, 70.0))
        .unwrap();
    let parts = block(&doc, id);
    let y = 70.0 - LIFT;
    assert!(
        lines(&parts).iter().any(|&(s, e)| (s.1 - y).abs() < 1e-6
            && (e.1 - y).abs() < 1e-6
            && s.0.max(e.0) > 130.0),
        "{:?}",
        lines(&parts)
    );
}

#[test]
fn the_text_alone_moves_by_dimtmove_2() {
    let mut doc = Document::new();
    set_text_movement(&mut doc, 2);
    let id = usual(&mut doc);
    let before = lines(&block(&doc, id)).len();
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(150.0, 90.0))
        .unwrap();
    assert!(near(points(&doc, id)[2], (100.0, 60.0)), "the line stays");
    let parts = block(&doc, id);
    assert!(near(text_middle(&parts), (150.0, 90.0)));
    assert_eq!(lines(&parts).len(), before, "no leader");
}

#[test]
fn dimtmove_1_joins_a_text_off_its_line_with_a_leader() {
    let mut doc = Document::new();
    set_text_movement(&mut doc, 1);
    let id = usual(&mut doc);
    let before = lines(&block(&doc, id)).len();
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(150.0, 90.0))
        .unwrap();
    assert!(near(points(&doc, id)[2], (100.0, 60.0)), "the line stays");
    let parts = block(&doc, id);
    assert_eq!(lines(&parts).len(), before + 1);
    // From the line's middle to the text's nearer end, a gap before it.
    let leader = lines(&parts)
        .into_iter()
        .find(|&(s, _)| near(s, (50.0, 60.0)))
        .expect("a leader from the line's middle");
    let (x, y) = leader.1;
    assert!((y - 90.0).abs() < 1e-6, "{leader:?}");
    assert!(x < 150.0 - 0.625 && x > 140.0, "{leader:?}");
    // Back where the style puts it, on its line: no leader.
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(50.0, 60.0 + LIFT))
        .unwrap();
    assert_eq!(lines(&block(&doc, id)).len(), before);
}

#[test]
fn stretch_moves_the_points_inside_its_window() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    // The second point and the line's end there.
    doc.stretch_entity(id, &window(90.0, -10.0, 110.0, 70.0), v(20.0, 0.0))
        .unwrap();
    let [first, second, definition] = points(&doc, id);
    assert!(near(first, (0.0, 0.0)));
    assert!(near(second, (120.0, 30.0)));
    assert!(near(definition, (120.0, 60.0)));
    assert!((dimension(&doc, id).base().actual_measurement - 120.0).abs() < 1e-9);
    // Its text only: moved, the line with it (DIMTMOVE 0).
    doc.stretch_entity(id, &window(55.0, 60.0, 65.0, 65.0), v(5.0, 10.0))
        .unwrap();
    assert!(near(text_middle(&block(&doc, id)), (65.0, 70.0 + LIFT)));
    assert!(near(points(&doc, id)[2], (120.0, 70.0)));
    // All of it: moved whole.
    let before = points(&doc, id);
    doc.stretch_entity(id, &window(-10.0, -10.0, 130.0, 100.0), v(1.0, 2.0))
        .unwrap();
    let after = points(&doc, id);
    for (a, b) in before.iter().zip(&after) {
        assert!(near((a.0 + 1.0, a.1 + 2.0), *b));
    }
    // None of it: left.
    doc.stretch_entity(id, &window(500.0, 500.0, 600.0, 600.0), v(9.0, 9.0))
        .unwrap();
    assert_eq!(points(&doc, id), after);
}

#[test]
fn the_previews_are_what_the_edit_leaves() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let areas: Vec<_> = window(90.0, -10.0, 110.0, 70.0)
        .into_iter()
        .map(arq_geometry::CrossingArea::Rectangle)
        .collect();
    let offset = v(20.0, 0.0);
    let shapes = doc.stretch_shapes(id, &areas, offset).unwrap();
    assert!(near(points(&doc, id)[1], (100.0, 30.0)), "read only");
    let grip = doc
        .dimension_grip_shapes(id, DIMENSION_SECOND, p(120.0, 30.0))
        .unwrap();
    assert!(near(points(&doc, id)[1], (100.0, 30.0)), "read only");
    assert_eq!(format!("{shapes:?}"), format!("{grip:?}"));
    doc.stretch_entity_in_areas(id, &areas, offset).unwrap();
    let entity = doc.cad().get_entity(Handle::new(id)).unwrap();
    let now = doc.dimension_entity_shapes(entity);
    assert_eq!(format!("{shapes:?}"), format!("{now:?}"));
}

#[test]
fn a_shape_that_measures_nothing_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let before = points(&doc, id);
    // Straight above the first point: nothing measured across.
    let refused = doc.set_dimension_grip(id, DIMENSION_SECOND, p(0.0, 50.0));
    assert!(
        matches!(refused, Err(DocumentError::Geometry(_))),
        "{refused:?}"
    );
    assert!(doc.set_dimension_grip(id, 5, p(1.0, 1.0)).is_err());
    assert_eq!(points(&doc, id), before);
}

#[test]
fn a_dimension_not_made_again_has_no_grips_and_is_only_stretched_whole() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(Handle::new(id)) else {
        panic!("not a dimension")
    };
    let mut record = ExtendedDataRecord::new("AcadAnnotative");
    record.values.push(XDataValue::Integer16(1));
    d.base_mut().common.extended_data.add_record(record);
    assert!(doc.grips(&[id]).is_empty());
    assert!(matches!(
        doc.set_dimension_grip(id, DIMENSION_SECOND, p(120.0, 30.0)),
        Err(DocumentError::NotEditable { .. })
    ));
    let partly = doc.stretch_entity(id, &window(90.0, -10.0, 110.0, 70.0), v(1.0, 0.0));
    assert!(
        matches!(partly, Err(DocumentError::NotEditable { .. })),
        "{partly:?}"
    );
    doc.stretch_entity(id, &window(-10.0, -10.0, 130.0, 100.0), v(1.0, 0.0))
        .unwrap();
    assert!(near(points(&doc, id)[1], (101.0, 30.0)));
}

#[test]
fn a_centred_text_moved_off_its_line_leaves_the_line_whole() {
    let mut doc = Document::new();
    set_text_movement(&mut doc, 2);
    let name = doc.cad().header.current_dimstyle_name.clone();
    doc.cad_mut().dim_styles.get_mut(&name).unwrap().dimtad = 0;
    let id = usual(&mut doc);
    // Centred on its line: the line is cut round it.
    assert!(!has_line(&block(&doc, id), (2.5, 60.0), (97.5, 60.0)));
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(50.0, 90.0))
        .unwrap();
    assert!(has_line(&block(&doc, id), (2.5, 60.0), (97.5, 60.0)));
}
