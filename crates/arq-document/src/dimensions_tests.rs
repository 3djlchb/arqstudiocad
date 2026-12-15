use acadrust::entities::Dimension;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use acadrust::{EntityType, Handle};
use arq_geometry::{Line, Point2, Transform2, Vector2};

use super::DimensionSpec;
use crate::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn spec(first: (f64, f64), second: (f64, f64), at: (f64, f64)) -> DimensionSpec {
    DimensionSpec {
        aligned: false,
        first: p(first.0, first.1),
        second: p(second.0, second.1),
        location: p(at.0, at.1),
        rotation: 0.0,
        text: None,
        text_angle: None,
    }
}

/// The usual one: from (0, 0) to (100, 30), its line at y = 60.
fn usual() -> DimensionSpec {
    spec((0.0, 0.0), (100.0, 30.0), (50.0, 60.0))
}

fn dimension(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn block_name(doc: &Document, id: EntityId) -> String {
    dimension(doc, id).base().block_name.clone()
}

/// The entities of dimension `id`'s block.
fn block(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let name = block_name(doc, id);
    assert!(!name.is_empty(), "the dimension has a block");
    doc.cad().entities_in_block(&name).cloned().collect()
}

fn text(parts: &[EntityType]) -> &acadrust::MText {
    parts
        .iter()
        .find_map(|e| match e {
            EntityType::MText(m) => Some(m.as_ref()),
            _ => None,
        })
        .expect("a text")
}

type Segment = (f64, f64, f64, f64);

fn lines(parts: &[EntityType]) -> Vec<Segment> {
    let r = |v: f64| (v * 1e6).round() / 1e6;
    let mut out: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Line(l) => Some((r(l.start.x), r(l.start.y), r(l.end.x), r(l.end.y))),
            _ => None,
        })
        .collect();
    out.sort_by(|a, b| a.partial_cmp(b).unwrap());
    out
}

fn has_line(parts: &[EntityType], a: (f64, f64), b: (f64, f64)) -> bool {
    let near = |x: f64, y: f64, q: (f64, f64)| (x - q.0).abs() < 1e-6 && (y - q.1).abs() < 1e-6;
    lines(parts).iter().any(|&(x1, y1, x2, y2)| {
        (near(x1, y1, a) && near(x2, y2, b)) || (near(x1, y1, b) && near(x2, y2, a))
    })
}

fn points(parts: &[EntityType]) -> usize {
    parts
        .iter()
        .filter(|e| matches!(e, EntityType::Point(_)))
        .count()
}

fn model_count(doc: &Document) -> usize {
    doc.cad().model_space_entities().count()
}

fn by(x: f64, y: f64) -> Transform2 {
    Transform2::translation(Vector2::new(x, y).unwrap())
}

#[test]
fn a_horizontal_dimension_is_one_entity_with_its_block() {
    let mut doc = Document::new();
    assert!(!doc.cad().layers.contains("Defpoints"));
    let ids = doc.add_dimension(&usual()).unwrap();
    assert_eq!(ids.len(), 1);
    let dim = dimension(&doc, ids[0]);
    let Dimension::Linear(linear) = dim else {
        panic!("not linear")
    };
    // Stored as AutoCAD stores it: the definition point where the second
    // extension line meets the dimension line.
    assert!((linear.definition_point.x - 100.0).abs() < 1e-9);
    assert!((linear.definition_point.y - 60.0).abs() < 1e-9);
    assert!((dim.base().actual_measurement - 100.0).abs() < 1e-9);
    assert!(dim.base().block_name.starts_with("*D"));
    let record = doc.cad().block_records.get(&dim.base().block_name).unwrap();
    assert!(record.flags.anonymous);
    let parts = block(&doc, ids[0]);
    // ISO-25: extension lines from 0.625 off the points to 1.25 past the
    // dimension line; the line between the arrows, 2.5 long.
    assert!(has_line(&parts, (0.0, 0.625), (0.0, 61.25)));
    assert!(has_line(&parts, (100.0, 30.625), (100.0, 61.25)));
    assert!(has_line(&parts, (2.5, 60.0), (97.5, 60.0)));
    assert_eq!(lines(&parts).len(), 3);
    assert_eq!(points(&parts), 3);
    assert!(doc.cad().layers.contains("Defpoints"), "made with it");
    assert_eq!(text(&parts).value, "100");
    assert_eq!(
        doc.dimension_text(&usual()).unwrap().as_deref(),
        Some("100")
    );
    // The text's middle is stored, as AutoCAD stores it.
    let middle = dim.base().text_middle_point;
    assert!((middle.x - 50.0).abs() < 1e-9 && middle.y > 60.0);
}

#[test]
fn rotated_and_aligned_dimensions_measure_their_direction() {
    let mut doc = Document::new();
    let mut vertical = spec((0.0, 0.0), (100.0, 30.0), (150.0, 10.0));
    vertical.rotation = std::f64::consts::FRAC_PI_2;
    let v = doc.add_dimension(&vertical).unwrap()[0];
    assert!((dimension(&doc, v).base().actual_measurement - 30.0).abs() < 1e-9);
    assert_eq!(text(&block(&doc, v)).value, "30");
    assert!(has_line(&block(&doc, v), (150.0, 2.5), (150.0, 27.5)));
    let mut aligned = spec((0.0, 0.0), (30.0, 40.0), (0.0, 50.0));
    aligned.aligned = true;
    let a = doc.add_dimension(&aligned).unwrap()[0];
    assert!((dimension(&doc, a).base().actual_measurement - 50.0).abs() < 1e-9);
    // Its line parallel to the points, through the location's offset.
    let Dimension::Aligned(d) = dimension(&doc, a) else {
        panic!("not aligned")
    };
    let offset = d.definition_point - d.second_point;
    assert!(
        offset
            .dot(&acadrust::types::Vector3::new(30.0, 40.0, 0.0))
            .abs()
            < 1e-9
    );
    assert!((offset.length() - 30.0).abs() < 1e-9);
    assert_ne!(
        block_name(&doc, v),
        block_name(&doc, a),
        "each its own block"
    );
}

#[test]
fn the_text_and_its_angle_are_the_users() {
    let mut doc = Document::new();
    let mut s = spec((0.0, 0.0), (100.0, 0.0), (50.0, 20.0));
    s.text = Some("<> mm".into());
    s.text_angle = Some(0.5);
    let id = doc.add_dimension(&s).unwrap()[0];
    let parts = block(&doc, id);
    let t = text(&parts);
    assert_eq!(t.value, "100 mm");
    assert!((t.rotation - 0.5).abs() < 1e-12);
    assert_eq!(dimension(&doc, id).base().text_override(), Some("<> mm"));
}

#[test]
fn with_dimassoc_0_the_dimension_is_made_exploded() {
    let mut doc = Document::new();
    doc.cad_mut().header.dimension_associativity = 0;
    let ids = doc.add_dimension(&usual()).unwrap();
    assert!(ids.len() > 3);
    let parts: Vec<EntityType> = ids
        .iter()
        .map(|&id| doc.cad().get_entity(Handle::new(id)).unwrap().clone())
        .collect();
    assert!(parts.iter().all(|e| !matches!(e, EntityType::Dimension(_))));
    assert!(has_line(&parts, (2.5, 60.0), (97.5, 60.0)));
    assert_eq!(text(&parts).value, "100");
    // Its definition points on Defpoints, made for them; the rest on the
    // current layer.
    for e in &parts {
        let layer = &e.as_entity().common().layer;
        match e {
            EntityType::Point(_) => assert_eq!(layer, "Defpoints"),
            _ => assert_eq!(layer, "0"),
        }
    }
    assert_eq!(points(&parts), 3);
    assert!(doc.cad().layers.contains("Defpoints"));
}

#[test]
fn no_dimension_between_one_point_or_across_its_direction() {
    let mut doc = Document::new();
    let before = model_count(&doc);
    assert!(
        doc.add_dimension(&spec((5.0, 5.0), (5.0, 5.0), (5.0, 9.0)))
            .is_err()
    );
    // Horizontal between two points one above the other: nothing measured.
    assert!(
        doc.add_dimension(&spec((5.0, 0.0), (5.0, 9.0), (9.0, 5.0)))
            .is_err()
    );
    let mut nan = usual();
    nan.rotation = f64::NAN;
    assert!(doc.add_dimension(&nan).is_err());
    assert_eq!(model_count(&doc), before);
}

#[test]
fn a_moved_or_turned_dimension_is_made_again_where_it_goes() {
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    let name = block_name(&doc, id);
    doc.transform_entity(id, by(10.0, 5.0)).unwrap();
    assert_eq!(block_name(&doc, id), name, "its block kept");
    let parts = block(&doc, id);
    assert!(has_line(&parts, (12.5, 65.0), (107.5, 65.0)));
    assert_eq!(lines(&parts).len(), 3, "the old contents gone");
    // A quarter turn about the origin: its line now vertical.
    let turn = Transform2::rotation(p(0.0, 0.0), std::f64::consts::FRAC_PI_2).unwrap();
    doc.transform_entity(id, turn).unwrap();
    let parts = block(&doc, id);
    assert!(has_line(&parts, (-65.0, 12.5), (-65.0, 107.5)));
    assert_eq!(text(&parts).value, "100");
}

#[test]
fn a_scaled_dimension_measures_the_new_size() {
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    doc.transform_entity(id, Transform2::scaling(p(0.0, 0.0), 2.0).unwrap())
        .unwrap();
    assert!((dimension(&doc, id).base().actual_measurement - 200.0).abs() < 1e-9);
    let parts = block(&doc, id);
    assert_eq!(text(&parts).value, "200");
    // Its arrows keep the style's size, not scaled.
    assert!(has_line(&parts, (2.5, 120.0), (197.5, 120.0)));
}

#[test]
fn a_mirrored_dimension_still_reads_left_to_right() {
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    let axis = Line::new(p(0.0, 0.0), p(0.0, 1.0)).unwrap();
    doc.transform_entity(id, Transform2::mirror(axis)).unwrap();
    let parts = block(&doc, id);
    assert!(has_line(&parts, (-2.5, 60.0), (-97.5, 60.0)));
    let t = text(&parts);
    let turned = t.rotation.rem_euclid(std::f64::consts::TAU);
    assert!(
        turned.min(std::f64::consts::TAU - turned) < 1e-9,
        "{turned}"
    );
    assert!(t.insertion_point.y > 60.0, "still above its line");
}

#[test]
fn a_copy_gets_a_block_of_its_own() {
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    let copy = doc.copy_entity(id).unwrap();
    assert_ne!(block_name(&doc, id), block_name(&doc, copy));
    doc.transform_entity(copy, by(0.0, 100.0)).unwrap();
    assert!(has_line(&block(&doc, id), (2.5, 60.0), (97.5, 60.0)));
    assert!(has_line(&block(&doc, copy), (2.5, 160.0), (97.5, 160.0)));
}

/// A dimension the generator does not make again: an annotative one.
fn not_made_again(doc: &mut Document) -> EntityId {
    let id = doc.add_dimension(&usual()).unwrap()[0];
    let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(Handle::new(id)) else {
        panic!("not a dimension")
    };
    let mut record = ExtendedDataRecord::new("AcadAnnotative");
    record.values.push(XDataValue::Integer16(1));
    d.base_mut().common.extended_data.add_record(record);
    id
}

#[test]
fn a_dimension_not_made_again_carries_its_block_and_is_not_scaled() {
    let mut doc = Document::new();
    let id = not_made_again(&mut doc);
    doc.transform_entity(id, by(10.0, 5.0)).unwrap();
    let parts = block(&doc, id);
    assert!(has_line(&parts, (12.5, 65.0), (107.5, 65.0)));
    assert_eq!(lines(&parts).len(), 3, "the old contents gone");
    assert_eq!(text(&parts).value, "100");
    let before = lines(&parts);
    let measured = dimension(&doc, id).base().actual_measurement;
    let scale = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    assert!(doc.transform_entity(id, scale).is_err());
    assert_eq!(lines(&block(&doc, id)), before, "nothing changed");
    assert_eq!(dimension(&doc, id).base().actual_measurement, measured);
    // A copy of it gets the block's contents in a block of its own.
    let copy = doc.copy_entity(id).unwrap();
    assert_ne!(block_name(&doc, id), block_name(&doc, copy));
    assert_eq!(lines(&block(&doc, copy)), before);
}

#[test]
fn exploding_leaves_its_lines_arrows_and_text() {
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    let before = model_count(&doc);
    let ids = doc.explode_dimension(id).unwrap();
    assert!(doc.cad().get_entity(Handle::new(id)).is_none());
    let parts: Vec<EntityType> = ids
        .iter()
        .map(|&i| doc.cad().get_entity(Handle::new(i)).unwrap().clone())
        .collect();
    assert_eq!(model_count(&doc), before - 1 + ids.len());
    assert_eq!(points(&parts), 3, "its definition points stay");
    assert_eq!(lines(&parts).len(), 3);
    assert_eq!(text(&parts).value, "100");
    assert!(
        parts.iter().any(|e| matches!(e, EntityType::Solid(_))),
        "its arrowheads"
    );
    // ByBlock parts take the dimension's own properties.
    assert!(
        parts
            .iter()
            .all(|e| e.as_entity().common().color != acadrust::types::Color::ByBlock)
    );
}

#[test]
fn the_preview_is_what_it_draws_without_its_points() {
    let doc = Document::new();
    let shapes = doc.dimension_shapes(&usual()).unwrap();
    assert!(
        shapes
            .iter()
            .all(|s| !matches!(s, Shape::Point(_) | Shape::Text(_)))
    );
    assert!(shapes.iter().any(|s| matches!(s, Shape::Line(_))));
    // Its extension lines, its line, its arrowheads' edges and its text's
    // letters.
    assert!(
        shapes
            .iter()
            .filter(|s| matches!(s, Shape::Line(_)))
            .count()
            > 5
    );
    assert_eq!(model_count(&doc), 0, "nothing added");
}

/// A dimensional constraint: a dependency of the associative network
/// among its reactors (ADR 0059).
fn constrain(doc: &mut Document, id: EntityId) {
    use acadrust::objects::{AssociativeObject, ObjectType};
    let handle = doc.cad_mut().allocate_handle();
    let object = AssociativeObject {
        dxf_name: "ACDBASSOCDEPENDENCY".into(),
        ..AssociativeObject::default()
    };
    doc.cad_mut()
        .objects
        .insert(handle, ObjectType::Associative(object));
    let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(Handle::new(id)) else {
        panic!("not a dimension")
    };
    d.base_mut().common.reactors.push(handle);
}

#[test]
fn a_constraint_carries_the_block_it_was_stored_with() {
    // LibreDWG's example_2000.dwg, entity 894: a dimensional constraint
    // with its *D block, drawn by it.
    let mut doc = Document::new();
    let id = doc.add_dimension(&usual()).unwrap()[0];
    constrain(&mut doc, id);
    let name = block_name(&doc, id);
    let quarter = Transform2::rotation(p(0.0, 0.0), std::f64::consts::FRAC_PI_2).unwrap();
    doc.transform_entity(id, quarter).unwrap();
    assert_eq!(block_name(&doc, id), name);
    let parts = block(&doc, id);
    // Turned whole, its text too: not made again.
    assert!(has_line(&parts, (-60.0, 2.5), (-60.0, 97.5)));
    let t = text(&parts);
    assert!((t.rotation - std::f64::consts::FRAC_PI_2).abs() < 1e-9);
    let before = lines(&parts);
    let scale = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    assert!(doc.transform_entity(id, scale).is_err());
    assert_eq!(lines(&block(&doc, id)), before, "nothing changed");
}
