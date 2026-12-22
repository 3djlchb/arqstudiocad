//! Angular dimensions edited by their grips, STRETCH and Properties (ADR
//! 0059 delivery 6c), as AutoCAD's, the maintainer's choice of 2026-12-21:
//! a measured point moves alone, the arc's point staying where it is.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::snap::SnapKind;
use arq_geometry::{Bounds2, Line, Point2, Vector2};

use super::{ANGULAR_ARC, ANGULAR_POINTS, DIMENSION_TEXT};
use crate::change::Change;
use crate::dimension_assoc::DimensionAnchor;
use crate::dimension_properties::DimensionProperty;
use crate::dimensions::{AngularDimensionSpec, AngularMeasured};
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentError, DocumentResult, GripKind};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn v(x: f64, y: f64) -> Vector2 {
    Vector2::new(x, y).unwrap()
}

fn r(x: f64) -> f64 {
    (x * 1e6).round() / 1e6 + 0.0
}

fn q(v: Vector3) -> (f64, f64) {
    (r(v.x), r(v.y))
}

/// The right angle at the origin from (10, 0) to (0, 10), its arc
/// through (5, 5).
fn right_angle(doc: &mut Document) -> EntityId {
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Points {
            vertex: p(0.0, 0.0),
            first: p(10.0, 0.0),
            second: p(0.0, 10.0),
        },
        location: p(5.0, 5.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    doc.add_angular_dimension(&spec, [None; 4]).unwrap()[0]
}

fn line(doc: &mut Document, a: (f64, f64), b: (f64, f64)) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    let plan = PlanGeometry::new(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into());
    doc.add_entity(plan, zero).unwrap()
}

/// 45 degrees between the x axis and the diagonal through the origin,
/// by those two lines, associative to them when `lines` are given.
fn two_lines(doc: &mut Document, lines: Option<(EntityId, EntityId)>) -> EntityId {
    let spec = AngularDimensionSpec {
        measured: AngularMeasured::Lines {
            first: [p(-10.0, 0.0), p(10.0, 0.0)],
            second: [p(-10.0, -10.0), p(10.0, 10.0)],
        },
        location: p(8.0, 3.0),
        quadrant: None,
        text: None,
        text_angle: None,
    };
    let anchors = lines.map_or([None; 4], |(a, b)| {
        let on = |e| {
            Some(DimensionAnchor {
                snap: SnapKind::Endpoint,
                entity: Some(e),
            })
        };
        [on(a), on(a), on(b), on(b)]
    });
    doc.add_angular_dimension(&spec, anchors).unwrap()[0]
}

fn dim(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

/// Its block's text and where it is.
fn shown(doc: &Document, id: EntityId) -> (String, (f64, f64)) {
    let name = dim(doc, id).base().block_name.clone();
    doc.cad()
        .entities_in_block(&name)
        .find_map(|e| match e {
            EntityType::MText(m) => Some((m.value.clone(), q(m.insertion_point))),
            _ => None,
        })
        .expect("a text")
}

/// A three-point one's vertex, points and arc point.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 4] {
    let Dimension::Angular3Pt(d) = dim(doc, id) else {
        panic!("three-point");
    };
    assert_eq!(d.base.definition_point, d.definition_point);
    [
        q(d.angle_vertex),
        q(d.first_point),
        q(d.second_point),
        q(d.definition_point),
    ]
}

fn operation(
    doc: &mut Document,
    f: impl FnOnce(&mut Document) -> DocumentResult<()>,
) -> DocumentResult<Change> {
    doc.begin_change()?;
    let done = f(doc).and_then(|()| doc.regenerate_dependents());
    match done {
        Ok(()) => doc.commit_change(),
        Err(e) => {
            doc.rollback_change()?;
            Err(e)
        }
    }
}

fn window(x0: f64, y0: f64, x1: f64, y1: f64) -> Vec<Bounds2> {
    vec![Bounds2::new(p(x0, y0), p(x1, y1))]
}

const FIRST: usize = ANGULAR_POINTS[0];
const SECOND: usize = ANGULAR_POINTS[1];
const VERTEX: usize = ANGULAR_POINTS[2];
const FOURTH: usize = ANGULAR_POINTS[3];

#[test]
fn its_grips_are_its_points_its_arc_and_its_text() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    let grips = doc.grips(&[id]);
    assert!(grips.iter().all(|g| g.kind == GripKind::Dimension));
    let at: Vec<_> = grips
        .iter()
        .map(|g| (g.vertex_index.unwrap(), (r(g.point.x()), r(g.point.y()))))
        .collect();
    let text = q(dim(&doc, id).base().text_middle_point);
    assert_eq!(
        at,
        [
            (FIRST, (10.0, 0.0)),
            (SECOND, (0.0, 10.0)),
            (VERTEX, (0.0, 0.0)),
            (ANGULAR_ARC, (5.0, 5.0)),
            (DIMENSION_TEXT, text),
        ]
    );
    let by_lines = two_lines(&mut doc, None);
    let indices: Vec<_> = doc
        .grips(&[by_lines])
        .iter()
        .map(|g| g.vertex_index.unwrap())
        .collect();
    assert_eq!(
        indices,
        [FIRST, SECOND, VERTEX, FOURTH, ANGULAR_ARC, DIMENSION_TEXT]
    );
    assert!(doc.dimension_properties(id).unwrap().editable);
}

#[test]
fn a_point_moves_alone_and_the_arc_point_stays() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    doc.set_dimension_grip(id, SECOND, p(-10.0, 0.0)).unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (10.0, 0.0), (-10.0, 0.0), (5.0, 5.0)]
    );
    assert_eq!(shown(&doc, id).0, "180°");
    // The vertex moved up past the arc's point: the sector holding it now
    // is the narrow one below, as AutoCAD's.
    doc.set_dimension_grip(id, VERTEX, p(0.0, 20.0)).unwrap();
    let narrow = 2.0 * (10.0f64).atan2(20.0).to_degrees();
    assert_eq!(points(&doc, id)[3], (5.0, 5.0));
    assert_eq!(shown(&doc, id).0, format!("{}°", narrow.round()));
}

#[test]
fn by_two_lines_a_line_turned_measures_the_sector_holding_the_arc() {
    let mut doc = Document::new();
    let id = two_lines(&mut doc, None);
    assert_eq!(shown(&doc, id).0, "45°");
    // The diagonal's end brought down: the lines now meet at (15, 0), and
    // the arc's point, kept at (8, 3), lies between the x axis going left
    // and the line going up to the right.
    doc.set_dimension_grip(id, FOURTH, p(10.0, -2.0)).unwrap();
    let Dimension::Angular2Ln(l) = dim(&doc, id) else {
        panic!("two-line");
    };
    assert_eq!(q(l.dimension_arc), (8.0, 3.0));
    let expected = 180.0 - (8.0f64).atan2(20.0).to_degrees();
    assert_eq!(shown(&doc, id).0, format!("{}°", expected.round()));
}

#[test]
fn the_arc_grip_moves_the_arc_and_chooses_the_sector() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    doc.set_dimension_grip(id, ANGULAR_ARC, p(3.0, 4.0))
        .unwrap();
    assert_eq!(points(&doc, id)[3], (3.0, 4.0));
    assert_eq!(shown(&doc, id).0, "90°");
    doc.set_dimension_grip(id, ANGULAR_ARC, p(-6.0, -6.0))
        .unwrap();
    assert_eq!(shown(&doc, id).0, "270°");
}

#[test]
fn the_text_moves_by_dimtmove() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    // 0: the arc follows the text, which sits above it where it was put.
    doc.set_dimension_property(id, &DimensionProperty::TextMovement(0))
        .unwrap();
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(14.0, 14.0))
        .unwrap();
    let [_, _, _, arc] = points(&doc, id);
    let radius = (arc.0 * arc.0 + arc.1 * arc.1).sqrt();
    assert!(
        radius > 15.0 && radius < 14.0 * std::f64::consts::SQRT_2,
        "{radius}"
    );
    assert!((arc.0 - arc.1).abs() < 1e-6, "its direction kept: {arc:?}");
    let (text, middle) = shown(&doc, id);
    assert_eq!(text, "90°");
    assert!(
        (middle.0 - 14.0).abs() < 1e-6 && (middle.1 - 14.0).abs() < 1e-6,
        "{middle:?}"
    );
    // 2: the text alone, the arc left.
    doc.set_dimension_property(id, &DimensionProperty::TextMovement(2))
        .unwrap();
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(30.0, 2.0))
        .unwrap();
    assert_eq!(points(&doc, id)[3], arc);
    assert_eq!(shown(&doc, id).1, (30.0, 2.0));
}

#[test]
fn what_makes_no_angle_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    let before = points(&doc, id);
    for (index, to) in [
        (FIRST, p(0.0, 0.0)),
        (VERTEX, p(5.0, 5.0)),
        (ANGULAR_ARC, p(0.0, 0.0)),
        (SECOND, p(20.0, 0.0)),
    ] {
        let refused = doc.set_dimension_grip(id, index, to).unwrap_err();
        assert!(
            matches!(refused, DocumentError::Geometry(_)),
            "{index}: {refused:?}"
        );
        assert!(doc.dimension_grip_shapes(id, index, to).is_err());
    }
    assert!(
        doc.set_dimension_grip(id, FOURTH, p(3.0, 3.0)).is_err(),
        "three points"
    );
    assert_eq!(points(&doc, id), before);
}

#[test]
fn stretch_moves_the_points_inside_its_window() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    // The first point only.
    doc.stretch_entity(id, &window(8.0, -1.0, 12.0, 1.0), v(0.0, -10.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (10.0, -10.0), (0.0, 10.0), (5.0, 5.0)]
    );
    assert_eq!(shown(&doc, id).0, "135°");
    // Its points and arc: moved whole.
    let text = dim(&doc, id).base().text_middle_point;
    doc.stretch_entity(id, &window(-1.0, -11.0, 11.0, 11.0), v(1.0, 2.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(1.0, 2.0), (11.0, -8.0), (1.0, 12.0), (6.0, 7.0)]
    );
    assert_eq!(
        q(dim(&doc, id).base().text_middle_point),
        (r(text.x + 1.0), r(text.y + 2.0))
    );
    assert!(
        !dim(&doc, id).base().text_user_positioned,
        "moved whole, its text still where its style puts it"
    );
    // None of it: left.
    let before = points(&doc, id);
    doc.stretch_entity(id, &window(500.0, 500.0, 600.0, 600.0), v(9.0, 9.0))
        .unwrap();
    assert_eq!(points(&doc, id), before);
}

#[test]
fn a_point_moved_off_its_line_frees_that_point_only() {
    let mut doc = Document::new();
    let a = line(&mut doc, (-10.0, 0.0), (10.0, 0.0));
    let b = line(&mut doc, (-10.0, -10.0), (10.0, 10.0));
    let id = two_lines(&mut doc, Some((a, b)));
    operation(&mut doc, |doc| {
        doc.set_dimension_grip(id, ANGULAR_ARC, p(6.0, 1.0))
    })
    .unwrap();
    assert!(doc.is_associative(id), "its arc is its own");
    operation(&mut doc, |doc| {
        doc.set_dimension_grip(id, FOURTH, p(10.0, 12.0))
    })
    .unwrap();
    assert!(doc.is_associative(id), "three points still follow");
    // The other line moved: the dimension still follows it.
    operation(&mut doc, |doc| {
        let plan = PlanGeometry::new(Line::new(p(-10.0, 0.0), p(10.0, 5.0)).unwrap().into());
        doc.set_plan_geometry(a, plan)
    })
    .unwrap();
    let Dimension::Angular2Ln(l) = dim(&doc, id) else {
        panic!("two-line");
    };
    assert_eq!(q(l.second_point), (10.0, 5.0));
    assert_eq!(q(l.definition_point), (10.0, 12.0), "freed, left where put");
}

#[test]
fn its_properties_are_its_angle_format_and_decimals() {
    let mut doc = Document::new();
    let id = right_angle(&mut doc);
    let props = doc.dimension_properties(id).unwrap();
    assert!(props.angular && !props.radial);
    assert_eq!(props.angle_format, 0);
    assert!(
        (props.measurement - std::f64::consts::FRAC_PI_2).abs() < 1e-12,
        "radians"
    );
    doc.set_dimension_property(id, &DimensionProperty::AngleFormat(2))
        .unwrap();
    assert_eq!(shown(&doc, id).0, "100g");
    doc.set_dimension_property(id, &DimensionProperty::AngleFormat(3))
        .unwrap();
    doc.set_dimension_property(id, &DimensionProperty::AngleDecimals(3))
        .unwrap();
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!((props.angle_format, props.angle_decimals), (3, 3));
    let text = shown(&doc, id).0;
    assert!(text == "1,571r" || text == "1.571r", "{text}");
    for bad in [
        DimensionProperty::AngleFormat(4),
        DimensionProperty::AngleDecimals(9),
    ] {
        assert!(doc.set_dimension_property(id, &bad).is_err(), "{bad:?}");
    }
    assert_eq!(shown(&doc, id).0, text, "refused, unchanged");
}
