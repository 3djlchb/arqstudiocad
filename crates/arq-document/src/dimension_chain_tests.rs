//! DIMBASELINE's and DIMCONTINUE's dimensions (ADR 0059 delivery 7a),
//! from a linear or aligned base, associative as AutoCAD's.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::snap::SnapKind;
use arq_geometry::{Line, Point2};

use super::ChainedDimensionSpec;
use crate::change::Change;
use crate::dimension_assoc::DimensionAnchor;
use crate::dimensions::{DimensionSpec, RadialDimensionSpec};
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentResult};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn r(v: Vector3) -> (f64, f64) {
    (
        (v.x * 1e6).round() / 1e6 + 0.0,
        (v.y * 1e6).round() / 1e6 + 0.0,
    )
}

fn spec(a: (f64, f64), b: (f64, f64), at: (f64, f64), aligned: bool) -> DimensionSpec {
    DimensionSpec {
        first: p(a.0, a.1),
        second: p(b.0, b.1),
        location: p(at.0, at.1),
        aligned,
        rotation: 0.0,
        text: None,
        text_angle: None,
    }
}

/// From (0, 0) to (10, 0), its line at y = `y`.
fn base(doc: &mut Document, y: f64) -> EntityId {
    doc.add_dimension(&spec((0.0, 0.0), (10.0, 0.0), (5.0, y), false))
        .unwrap()[0]
}

fn chain(base: EntityId, from: usize, to: (f64, f64), continued: bool) -> ChainedDimensionSpec {
    ChainedDimensionSpec {
        base,
        from,
        point: p(to.0, to.1),
        continued,
    }
}

/// Its points and its line's end at the second, rounded.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 3] {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => match d.as_ref() {
            Dimension::Linear(l) => [r(l.first_point), r(l.second_point), r(l.definition_point)],
            Dimension::Aligned(a) => [r(a.first_point), r(a.second_point), r(a.definition_point)],
            other => panic!("not linear: {other:?}"),
        },
        other => panic!("not a dimension: {other:?}"),
    }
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

#[test]
fn continued_it_starts_at_the_bases_second_point_on_its_line() {
    let mut doc = Document::new();
    let b = base(&mut doc, 5.0);
    let s = chain(b, 1, (25.0, 3.0), true);
    assert_eq!(
        doc.chained_dimension_text(&s).unwrap(),
        Some("15".to_owned())
    );
    let next = doc.add_chained_dimension(&s, None).unwrap()[0];
    assert_eq!(points(&doc, next), [(10.0, 0.0), (25.0, 3.0), (25.0, 5.0)]);
    // And on from it.
    let last = doc
        .add_chained_dimension(&chain(next, 1, (40.0, 0.0), true), None)
        .unwrap()[0];
    assert_eq!(points(&doc, last), [(25.0, 3.0), (40.0, 0.0), (40.0, 5.0)]);
    // From its first point, picked so: the other way.
    let back = doc
        .add_chained_dimension(&chain(b, 0, (-8.0, 0.0), true), None)
        .unwrap()[0];
    assert_eq!(points(&doc, back), [(0.0, 0.0), (-8.0, 0.0), (-8.0, 5.0)]);
    assert!(!doc.chained_dimension_shapes(&s).unwrap().is_empty());
}

#[test]
fn baseline_it_starts_at_the_bases_first_point_dimdli_further_out() {
    let mut doc = Document::new();
    let style = doc.cad().header.current_dimstyle_name.clone();
    let dli = doc.cad().dim_styles.get(&style).unwrap().dimdli;
    assert!(dli > 0.0);
    let b = base(&mut doc, 5.0);
    let next = doc
        .add_chained_dimension(&chain(b, 0, (25.0, 0.0), false), None)
        .unwrap()[0];
    let y = (5.0 + dli) * 1e6;
    let y = y.round() / 1e6;
    assert_eq!(points(&doc, next), [(0.0, 0.0), (25.0, 0.0), (25.0, y)]);
    let last = doc
        .add_chained_dimension(&chain(next, 0, (40.0, 0.0), false), None)
        .unwrap()[0];
    assert_eq!(
        points(&doc, last)[2].1,
        ((5.0 + 2.0 * dli) * 1e6).round() / 1e6
    );
    // A line below its points goes on down; DIMSCALE scales the spacing.
    let below = base(&mut doc, -5.0);
    doc.cad_mut().dim_styles.get_mut(&style).unwrap().dimscale = 2.0;
    let under = doc
        .add_chained_dimension(&chain(below, 0, (25.0, 0.0), false), None)
        .unwrap()[0];
    assert_eq!(
        points(&doc, under)[2].1,
        ((-5.0 - 2.0 * dli) * 1e6).round() / 1e6
    );
}

#[test]
fn an_aligned_one_runs_along_its_own_points_on_the_bases_side() {
    let mut doc = Document::new();
    // From (0, 0) to (10, 10), its line 5 above-left of its points.
    let b = doc
        .add_dimension(&spec((0.0, 0.0), (10.0, 10.0), (-3.0, 4.0), true))
        .unwrap()[0];
    let [_, _, end] = points(&doc, b);
    let next = doc
        .add_chained_dimension(&chain(b, 1, (20.0, 20.0), true), None)
        .unwrap()[0];
    let [first, second, line] = points(&doc, next);
    assert_eq!((first, second), ((10.0, 10.0), (20.0, 20.0)));
    // Its line as far out as the base's, on the same side.
    let offset = |d: (f64, f64), at: (f64, f64)| (d.0 - at.0 + d.1 - at.1).abs() < 1e-6;
    assert!(
        offset(end, (10.0, 10.0)) && offset(line, (20.0, 20.0)),
        "{end:?} {line:?}"
    );
    assert!(line.1 > line.0, "above-left as the base's: {line:?}");
    let Some(EntityType::Dimension(d)) = doc.cad().get_entity(Handle::new(next)) else {
        panic!("made");
    };
    assert!(matches!(d.as_ref(), Dimension::Aligned(_)));
}

#[test]
fn what_cannot_be_a_base_or_measures_nothing_is_refused() {
    let mut doc = Document::new();
    let b = base(&mut doc, 5.0);
    let radius = doc
        .add_radial_dimension(
            &RadialDimensionSpec {
                diameter: false,
                center: p(50.0, 50.0),
                radius: 5.0,
                location: p(60.0, 50.0),
                text: None,
                text_angle: None,
            },
            None,
        )
        .unwrap()[0];
    let count = doc.cad().entities().count();
    for bad in [
        chain(radius, 0, (25.0, 0.0), true),
        chain(b, 1, (10.0, 0.0), true),
        chain(b, 1, (10.0, 9.0), true), // nothing along the base's direction
        chain(b, 2, (25.0, 0.0), false),
        chain(9_999_999, 0, (25.0, 0.0), false),
    ] {
        assert!(doc.add_chained_dimension(&bad, None).is_err(), "{bad:?}");
        assert!(doc.chained_dimension_shapes(&bad).is_err(), "{bad:?}");
    }
    assert_eq!(doc.cad().entities().count(), count);
}

fn line(doc: &mut Document, a: (f64, f64), b: (f64, f64)) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    let plan = PlanGeometry::new(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into());
    doc.add_entity(plan, zero).unwrap()
}

fn end_on(entity: EntityId) -> Option<DimensionAnchor> {
    Some(DimensionAnchor {
        snap: SnapKind::Endpoint,
        entity: Some(entity),
    })
}

#[test]
fn associative_its_shared_point_follows_what_the_bases_follows() {
    let mut doc = Document::new();
    let wall = line(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let next_wall = line(&mut doc, (10.0, 0.0), (25.0, 0.0));
    let b = doc
        .add_dimension_anchored(
            &spec((0.0, 0.0), (10.0, 0.0), (5.0, 5.0), false),
            [end_on(wall), end_on(wall)],
        )
        .unwrap()[0];
    let next = doc
        .add_chained_dimension(&chain(b, 1, (25.0, 0.0), true), end_on(next_wall))
        .unwrap()[0];
    assert!(doc.is_associative(next));
    let shared = doc
        .dimension_reference(next, 0)
        .expect("the shared point's");
    assert_eq!(
        Some(shared),
        doc.dimension_reference(b, 1),
        "the base's, as it is"
    );
    assert_eq!(
        doc.dimension_reference(next, 1).unwrap().xrefs,
        [Handle::new(next_wall)]
    );
    // The wall's end moved: both dimensions follow it.
    operation(&mut doc, |doc| {
        let moved = Line::new(p(0.0, 0.0), p(12.0, 0.0)).unwrap();
        doc.set_plan_geometry(wall, PlanGeometry::new(moved.into()))
    })
    .unwrap();
    assert_eq!(points(&doc, b)[1], (12.0, 0.0));
    assert_eq!(points(&doc, next)[0], (12.0, 0.0));
    // A base that follows nothing there: only the new point follows.
    let free = base(&mut doc, 20.0);
    let made = doc
        .add_chained_dimension(&chain(free, 1, (25.0, 0.0), true), end_on(next_wall))
        .unwrap()[0];
    assert!(doc.dimension_reference(made, 0).is_none());
    assert!(doc.dimension_reference(made, 1).is_some());
    // DIMASSOC 1: none.
    doc.set_dimension_associativity(1).unwrap();
    let plain = doc
        .add_chained_dimension(&chain(b, 1, (25.0, 0.0), true), end_on(next_wall))
        .unwrap()[0];
    assert!(!doc.is_associative(plain));
}

#[test]
fn a_pick_chooses_the_extension_line_it_is_nearer() {
    let mut doc = Document::new();
    let b = base(&mut doc, 5.0);
    assert_eq!(doc.chained_dimension_from(b, p(1.0, 4.0)).unwrap(), 0);
    assert_eq!(doc.chained_dimension_from(b, p(9.0, 4.0)).unwrap(), 1);
    // Past the line's end: still the nearer extension line.
    assert_eq!(doc.chained_dimension_from(b, p(-3.0, 9.0)).unwrap(), 0);
    assert!(doc.chained_dimension_from(9_999_999, p(0.0, 0.0)).is_err());
}

#[path = "dimension_chain_angular_tests.rs"]
mod angular;
