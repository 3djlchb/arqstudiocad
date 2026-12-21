//! Radius and diameter dimensions edited by their grips, STRETCH and
//! Properties (ADR 0059 delivery 5c), kept on their circle as the
//! maintainer chose on 2026-12-21.

use acadrust::entities::Dimension;
use acadrust::{EntityType, Handle};
use arq_geometry::{Bounds2, Circle, Point2, Vector2};

use super::{DIMENSION_TEXT, RADIAL_ARROW, RADIAL_CENTER, RADIAL_FAR};
use crate::change::Change;
use crate::dimension_properties::DimensionProperty;
use crate::dimensions::RadialDimensionSpec;
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentError, DocumentResult, GripKind};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn v(x: f64, y: f64) -> Vector2 {
    Vector2::new(x, y).unwrap()
}

/// A radius or diameter of the circle at the origin of radius 10, its
/// text at (20, 0), with the drawing's style.
fn radial(doc: &mut Document, diameter: bool, of: Option<EntityId>) -> EntityId {
    let spec = RadialDimensionSpec {
        diameter,
        center: p(0.0, 0.0),
        radius: 10.0,
        location: p(20.0, 0.0),
        text: None,
        text_angle: None,
    };
    doc.add_radial_dimension(&spec, of).unwrap()[0]
}

fn circle(doc: &mut Document, r: f64) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    let plan = PlanGeometry::new(Circle::new(p(0.0, 0.0), r).unwrap().into());
    doc.add_entity(plan, zero).unwrap()
}

fn dim(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn r(x: f64) -> f64 {
    (x * 1e6).round() / 1e6 + 0.0
}

/// Its center, its arrow, its other point (a radius's center again) and
/// its text, rounded.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 4] {
    let q = |v: acadrust::types::Vector3| (r(v.x), r(v.y));
    match dim(doc, id) {
        Dimension::Radius(d) => {
            assert_eq!(d.base.definition_point, d.definition_point);
            [
                q(d.angle_vertex),
                q(d.definition_point),
                q(d.angle_vertex),
                q(d.base.text_middle_point),
            ]
        }
        Dimension::Diameter(d) => [
            q(d.center()),
            q(d.angle_vertex),
            q(d.definition_point),
            q(d.base.text_middle_point),
        ],
        _ => panic!("not radial"),
    }
}

fn text(doc: &Document, id: EntityId) -> String {
    let name = dim(doc, id).base().block_name.clone();
    doc.cad()
        .entities_in_block(&name)
        .find_map(|e| match e {
            EntityType::MText(m) => Some(m.value.clone()),
            _ => None,
        })
        .expect("a text")
}

fn block_lines(doc: &Document, id: EntityId) -> Vec<((f64, f64), (f64, f64))> {
    let name = dim(doc, id).base().block_name.clone();
    doc.cad()
        .entities_in_block(&name)
        .filter_map(|e| match e {
            EntityType::Line(l) => Some(((r(l.start.x), r(l.start.y)), (r(l.end.x), r(l.end.y)))),
            _ => None,
        })
        .collect()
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

#[test]
fn a_radius_has_its_center_arrow_and_text_as_grips_a_diameter_its_arrows() {
    let mut doc = Document::new();
    let radius = radial(&mut doc, false, None);
    let grips = doc.grips(&[radius]);
    assert!(grips.iter().all(|g| g.kind == GripKind::Dimension));
    let at: Vec<_> = grips
        .iter()
        .map(|g| (g.vertex_index, (r(g.point.x()), r(g.point.y()))))
        .collect();
    assert_eq!(
        at,
        [
            (Some(RADIAL_CENTER), (0.0, 0.0)),
            (Some(RADIAL_ARROW), (10.0, 0.0)),
            (Some(DIMENSION_TEXT), (20.0, 0.0)),
        ]
    );
    let diameter = radial(&mut doc, true, None);
    let indices: Vec<_> = doc
        .grips(&[diameter])
        .iter()
        .map(|g| g.vertex_index)
        .collect();
    assert_eq!(
        indices,
        [Some(RADIAL_ARROW), Some(RADIAL_FAR), Some(DIMENSION_TEXT)]
    );
    assert!(doc.dimension_properties(radius).unwrap().editable);
}

#[test]
fn the_text_moves_where_it_is_put_and_the_arrow_follows_round_the_circle() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    doc.set_dimension_grip(id, DIMENSION_TEXT, p(0.0, 30.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (0.0, 10.0), (0.0, 0.0), (0.0, 30.0)]
    );
    assert_eq!(text(&doc, id), "R10", "the radius kept");
    // Inside the circle, past the center: the arrow on the far side.
    let diameter = radial(&mut doc, true, None);
    doc.set_dimension_grip(diameter, DIMENSION_TEXT, p(-3.0, 0.0))
        .unwrap();
    assert_eq!(
        points(&doc, diameter),
        [(0.0, 0.0), (-10.0, 0.0), (10.0, 0.0), (-3.0, 0.0)]
    );
}

#[test]
fn an_arrow_slides_round_the_circle_and_the_text_turns_with_it() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    doc.set_dimension_grip(id, RADIAL_ARROW, p(0.0, -50.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (0.0, -10.0), (0.0, 0.0), (0.0, -20.0)]
    );
    // A diameter's other arrow: the first goes across from it.
    let diameter = radial(&mut doc, true, None);
    doc.set_dimension_grip(diameter, RADIAL_FAR, p(0.0, 5.0))
        .unwrap();
    assert_eq!(
        points(&doc, diameter),
        [(0.0, 0.0), (0.0, -10.0), (0.0, 10.0), (0.0, -20.0)]
    );
    assert_eq!(text(&doc, diameter), "\u{2205}20");
}

#[test]
fn the_center_moves_the_whole_radius() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    doc.set_dimension_grip(id, RADIAL_CENTER, p(5.0, 5.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(5.0, 5.0), (15.0, 5.0), (5.0, 5.0), (25.0, 5.0)]
    );
}

#[test]
fn a_point_at_the_center_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    let before = points(&doc, id);
    for index in [DIMENSION_TEXT, RADIAL_ARROW] {
        let refused = doc.set_dimension_grip(id, index, p(0.0, 0.0)).unwrap_err();
        assert!(matches!(refused, DocumentError::Geometry(_)), "{refused:?}");
        assert!(doc.dimension_grip_shapes(id, index, p(0.0, 0.0)).is_err());
    }
    assert!(
        doc.set_dimension_grip(id, RADIAL_FAR, p(3.0, 3.0)).is_err(),
        "a radius has none"
    );
    assert_eq!(points(&doc, id), before);
}

#[test]
fn associative_it_stays_so_on_its_circle_and_is_freed_by_its_center() {
    let mut doc = Document::new();
    let measured = circle(&mut doc, 10.0);
    let id = radial(&mut doc, false, Some(measured));
    operation(&mut doc, |doc| {
        doc.set_dimension_grip(id, DIMENSION_TEXT, p(0.0, 30.0))
    })
    .unwrap();
    assert!(doc.is_associative(id), "its center did not move");
    operation(&mut doc, |doc| {
        let plan = PlanGeometry::new(Circle::new(p(0.0, 0.0), 12.0).unwrap().into());
        doc.set_plan_geometry(measured, plan)
    })
    .unwrap();
    assert_eq!(points(&doc, id)[1], (0.0, 12.0), "still following");
    let change = operation(&mut doc, |doc| {
        doc.set_dimension_grip(id, RADIAL_CENTER, p(40.0, 0.0))
    })
    .unwrap();
    assert_eq!(change.summary().dissociated(), [id]);
    assert!(!doc.is_associative(id));
}

#[test]
fn stretch_moves_the_points_inside_its_window_the_text_first() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    // The text only: moved, the arrow following it.
    doc.stretch_entity(id, &window(18.0, -2.0, 22.0, 2.0), v(-20.0, 20.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (0.0, 10.0), (0.0, 0.0), (0.0, 20.0)]
    );
    // The arrow only: it slides, the text turning with it.
    doc.stretch_entity(id, &window(-2.0, 8.0, 2.0, 12.0), v(-10.0, -10.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(0.0, 0.0), (-10.0, 0.0), (0.0, 0.0), (-20.0, 0.0)]
    );
    // All of it: moved whole.
    doc.stretch_entity(id, &window(-30.0, -5.0, 5.0, 5.0), v(1.0, 2.0))
        .unwrap();
    assert_eq!(
        points(&doc, id),
        [(1.0, 2.0), (-9.0, 2.0), (1.0, 2.0), (-19.0, 2.0)]
    );
    // None of it: left.
    let before = points(&doc, id);
    doc.stretch_entity(id, &window(500.0, 500.0, 600.0, 600.0), v(9.0, 9.0))
        .unwrap();
    assert_eq!(points(&doc, id), before);
}

#[test]
fn its_properties_are_its_center_mark_and_line_inside() {
    let mut doc = Document::new();
    let id = radial(&mut doc, false, None);
    let style = doc.cad().header.current_dimstyle_name.clone();
    let table = doc.cad().dim_styles.get(&style).unwrap();
    let (dimcen, dimtofl) = (table.dimcen, table.dimtofl);
    let props = doc.dimension_properties(id).unwrap();
    assert!(props.radial);
    assert_eq!((props.center_mark, props.line_inside), (dimcen, dimtofl));
    // Its text outside, without the line inside: a mark at the center.
    doc.set_dimension_property(id, &DimensionProperty::LineInside(false))
        .unwrap();
    doc.set_dimension_property(id, &DimensionProperty::CenterMark(-2.0))
        .unwrap();
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!((props.center_mark, props.line_inside), (-2.0, false));
    let lines = block_lines(&doc, id);
    assert!(lines.contains(&((-2.0, 0.0), (2.0, 0.0))), "{lines:?}");
    assert!(
        lines.contains(&((0.0, 4.0), (0.0, 12.0))),
        "a center line: {lines:?}"
    );
    // The line inside: from the center to the arrow, and no mark.
    doc.set_dimension_property(id, &DimensionProperty::LineInside(true))
        .unwrap();
    let lines = block_lines(&doc, id);
    assert!(lines.contains(&((0.0, 0.0), (10.0, 0.0))), "{lines:?}");
    assert!(!lines.contains(&((-2.0, 0.0), (2.0, 0.0))));
    assert!(
        doc.set_dimension_property(id, &DimensionProperty::CenterMark(f64::NAN))
            .is_err()
    );
    assert_eq!(doc.dimension_properties(id).unwrap().center_mark, -2.0);
}
