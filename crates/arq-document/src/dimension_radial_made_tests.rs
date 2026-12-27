//! Radius and diameter dimensions made as DIMRADIUS and DIMDIAMETER make
//! them, associative to their arc or circle as AutoCAD writes it, and
//! DIMCENTER's mark (ADR 0059 delivery 5b).

use acadrust::entities::Dimension;
use acadrust::objects::{AssocDimensionAssociation, AssociativeData, ObjectType};
use acadrust::types::Vector3;
use acadrust::{EntityType, Handle};
use arq_geometry::{Arc, Circle, Line, Point2, Transform2, Vector2};

use crate::change::Change;
use crate::dimensions::RadialDimensionSpec;
use crate::entity::{EntityId, PlanGeometry};
use crate::{Document, DocumentResult};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn circle(x: f64, y: f64, r: f64) -> PlanGeometry {
    PlanGeometry::new(Circle::new(p(x, y), r).unwrap().into())
}

fn add(doc: &mut Document, plan: PlanGeometry) -> EntityId {
    let zero = doc.layer_by_name("0").unwrap().id();
    doc.add_entity(plan, zero).unwrap()
}

fn spec(diameter: bool, center: (f64, f64), radius: f64, at: (f64, f64)) -> RadialDimensionSpec {
    RadialDimensionSpec {
        diameter,
        center: p(center.0, center.1),
        radius,
        location: p(at.0, at.1),
        text: None,
        text_angle: None,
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

fn dim(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn r(v: Vector3) -> (f64, f64) {
    ((v.x * 1e6).round() / 1e6, (v.y * 1e6).round() / 1e6)
}

/// Its center, the arrow's point, the other point (a diameter's), and
/// where its text is, rounded.
fn points(doc: &Document, id: EntityId) -> [(f64, f64); 4] {
    match dim(doc, id) {
        Dimension::Radius(d) => {
            assert_eq!(d.base.definition_point, d.definition_point);
            [
                r(d.angle_vertex),
                r(d.definition_point),
                r(d.angle_vertex),
                r(d.base.text_middle_point),
            ]
        }
        Dimension::Diameter(d) => [
            r(d.center()),
            r(d.angle_vertex),
            r(d.definition_point),
            r(d.base.text_middle_point),
        ],
        _ => panic!("not radial"),
    }
}

/// The text its block writes.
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

fn written(doc: &Document, id: EntityId) -> AssocDimensionAssociation {
    let link = doc
        .links()
        .into_iter()
        .find(|l| l.dependent == Handle::new(id))
        .expect("a link");
    match doc.cad().objects.get(&link.association) {
        Some(ObjectType::Associative(o)) => match &o.data {
            AssociativeData::DimensionAssociation(a) => a.clone(),
            _ => panic!("not a dimension association"),
        },
        _ => panic!("no association"),
    }
}

#[test]
fn a_radius_and_a_diameter_are_made_toward_their_text() {
    let mut doc = Document::new();
    let radius = doc
        .add_radial_dimension(&spec(false, (10.0, 20.0), 5.0, (30.0, 20.0)), None)
        .unwrap();
    assert_eq!(radius.len(), 1);
    assert_eq!(
        points(&doc, radius[0]),
        [(10.0, 20.0), (15.0, 20.0), (10.0, 20.0), (30.0, 20.0)]
    );
    assert_eq!(text(&doc, radius[0]), "R5");
    let diameter = doc
        .add_radial_dimension(&spec(true, (10.0, 20.0), 5.0, (10.0, 12.0)), None)
        .unwrap();
    // The arrow by the text, the far point across, as AutoCAD keeps them.
    assert_eq!(
        points(&doc, diameter[0]),
        [(10.0, 20.0), (10.0, 15.0), (10.0, 25.0), (10.0, 12.0)]
    );
    assert_eq!(text(&doc, diameter[0]), "\u{2205}10");
    // Put there by the user: ProgeCAD moves it back to its style's place
    // when it follows its circle, if it is not said.
    for id in [radius[0], diameter[0]] {
        assert!(dim(&doc, id).base().text_user_positioned);
    }
    assert!(!doc.is_associative(diameter[0]), "no object named");
    let style = &dim(&doc, radius[0]).base().style_name;
    assert_eq!(style, &doc.cad().header.current_dimstyle_name);
    assert_eq!(
        doc.radial_dimension_text(&spec(true, (0.0, 0.0), 2.5, (9.0, 0.0)))
            .unwrap(),
        Some("\u{2205}5".to_owned())
    );
}

#[test]
fn what_measures_nothing_is_refused_and_changes_nothing() {
    let mut doc = Document::new();
    let count = doc.cad().entities().count();
    for bad in [
        spec(false, (0.0, 0.0), 5.0, (0.0, 0.0)),
        spec(false, (0.0, 0.0), 0.0, (8.0, 0.0)),
        spec(true, (0.0, 0.0), f64::NAN, (8.0, 0.0)),
    ] {
        assert!(doc.add_radial_dimension(&bad, None).is_err(), "{bad:?}");
        assert!(doc.radial_dimension_shapes(&bad).is_err(), "{bad:?}");
    }
    assert_eq!(doc.cad().entities().count(), count);
}

#[test]
fn associative_it_is_written_by_the_center_as_autocad_writes_it() {
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let d = doc
        .add_radial_dimension(&spec(false, (0.0, 0.0), 10.0, (20.0, 0.0)), Some(measured))
        .unwrap()[0];
    assert!(doc.is_associative(d));
    let a = written(&doc, d);
    // AutoCAD 2018's: the second slot, the center snap on the circle, its
    // point zero.
    assert_eq!(a.associativity, 2);
    assert!(a.references[0].is_empty());
    let [reference] = &a.references[1][..] else {
        panic!("one reference");
    };
    assert_eq!(reference.osnap_type, 3);
    assert_eq!(reference.xrefs, [Handle::new(measured)]);
    assert_eq!(reference.osnap_point, Vector3::new(0.0, 0.0, 0.0));
    assert_eq!(reference.osnap_distance, 0.0);
}

#[test]
fn it_follows_its_circle_moved_and_resized_and_undo_puts_it_back() {
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let d = doc
        .add_radial_dimension(&spec(false, (0.0, 0.0), 10.0, (0.0, 20.0)), Some(measured))
        .unwrap()[0];
    let shift = Transform2::translation(Vector2::new(5.0, -3.0).unwrap());
    operation(&mut doc, |doc| doc.transform_entity(measured, shift)).unwrap();
    assert_eq!(
        points(&doc, d),
        [(5.0, -3.0), (5.0, 7.0), (5.0, -3.0), (5.0, 17.0)]
    );
    // Larger: the arrow on it along the same direction, the text as far
    // from the arrow.
    let mut change = operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, circle(5.0, -3.0, 14.0))
    })
    .unwrap();
    assert_eq!(
        points(&doc, d),
        [(5.0, -3.0), (5.0, 11.0), (5.0, -3.0), (5.0, 21.0)]
    );
    assert_eq!(text(&doc, d), "R14", "its block made again");
    assert!(doc.is_associative(d));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(points(&doc, d)[1], (5.0, 7.0));
    assert_eq!(text(&doc, d), "R10");
}

#[test]
fn a_diameter_follows_an_arc() {
    let mut doc = Document::new();
    let arc = Arc::new(p(0.0, 0.0), 4.0, 0.0, std::f64::consts::PI).unwrap();
    let measured = add(&mut doc, PlanGeometry::new(arc.into()));
    let d = doc
        .add_radial_dimension(&spec(true, (0.0, 0.0), 4.0, (6.0, 0.0)), Some(measured))
        .unwrap()[0];
    assert!(doc.is_associative(d));
    let larger = Arc::new(p(0.0, 0.0), 5.0, 0.0, std::f64::consts::PI).unwrap();
    operation(&mut doc, |doc| {
        doc.set_plan_geometry(measured, PlanGeometry::new(larger.into()))
    })
    .unwrap();
    assert_eq!(
        points(&doc, d),
        [(0.0, 0.0), (5.0, 0.0), (-5.0, 0.0), (7.0, 0.0)]
    );
    assert_eq!(text(&doc, d), "\u{2205}10");
}

#[test]
fn moved_alone_it_no_longer_follows() {
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let d = doc
        .add_radial_dimension(&spec(false, (0.0, 0.0), 10.0, (20.0, 0.0)), Some(measured))
        .unwrap()[0];
    let shift = Transform2::translation(Vector2::new(0.0, 50.0).unwrap());
    let change = operation(&mut doc, |doc| doc.transform_entity(d, shift)).unwrap();
    assert_eq!(change.summary().dissociated(), [d]);
    assert!(!doc.is_associative(d));
    // Moved together, it stays.
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let d = doc
        .add_radial_dimension(&spec(false, (0.0, 0.0), 10.0, (20.0, 0.0)), Some(measured))
        .unwrap()[0];
    operation(&mut doc, |doc| {
        doc.transform_entity(measured, shift)?;
        doc.transform_entity(d, shift)
    })
    .unwrap();
    assert!(doc.is_associative(d));
    assert_eq!(points(&doc, d)[0], (0.0, 50.0));
}

#[test]
fn dimassoc_decides_what_is_made() {
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let s = spec(false, (0.0, 0.0), 10.0, (20.0, 0.0));
    doc.set_dimension_associativity(1).unwrap();
    let one = doc.add_radial_dimension(&s, Some(measured)).unwrap();
    assert_eq!(one.len(), 1);
    assert!(!doc.is_associative(one[0]));
    doc.set_dimension_associativity(0).unwrap();
    let parts = doc.add_radial_dimension(&s, Some(measured)).unwrap();
    assert!(parts.len() > 1, "exploded: its lines, arrow and text");
    assert!(parts.iter().all(|id| !matches!(
        doc.cad().get_entity(Handle::new(*id)),
        Some(EntityType::Dimension(_))
    )));
}

#[test]
fn an_associative_radius_is_saved_and_followed_again() {
    let dir = std::env::temp_dir().join(format!("arq-dimradial-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(0.0, 0.0, 10.0));
    let d = doc
        .add_radial_dimension(&spec(false, (0.0, 0.0), 10.0, (20.0, 0.0)), Some(measured))
        .unwrap()[0];
    for name in ["radius.dwg", "radius.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        assert!(back.is_associative(d), "{name}");
        operation(&mut back, |doc| {
            doc.set_plan_geometry(measured, circle(0.0, 0.0, 12.0))
        })
        .unwrap();
        assert_eq!(points(&back, d)[1], (12.0, 0.0), "{name}");
        assert_eq!(text(&back, d), "R12", "{name}");
    }
    let _ = std::fs::remove_dir_all(&dir);
}

/// The lines DIMCENTER drew, rounded.
fn drawn_lines(doc: &Document, ids: &[EntityId]) -> Vec<((f64, f64), (f64, f64))> {
    ids.iter()
        .map(|id| match doc.cad().get_entity(Handle::new(*id)) {
            Some(EntityType::Line(l)) => (r(l.start), r(l.end)),
            other => panic!("not a line: {other:?}"),
        })
        .collect()
}

fn set_dimcen(doc: &mut Document, value: f64) {
    let name = doc.cad().header.current_dimstyle_name.clone();
    let style = doc.cad_mut().dim_styles.get_mut(&name).unwrap();
    style.dimcen = value;
    style.dimscale = 2.0;
}

#[test]
fn dimcenter_marks_the_center_as_the_style_says() {
    let mut doc = Document::new();
    let measured = add(&mut doc, circle(10.0, 10.0, 5.0));
    set_dimcen(&mut doc, 1.0);
    let cross = doc.add_center_mark(measured).unwrap();
    // A cross of DIMCEN by DIMSCALE.
    assert_eq!(
        drawn_lines(&doc, &cross),
        [((8.0, 10.0), (12.0, 10.0)), ((10.0, 8.0), (10.0, 12.0))]
    );
    let current = doc.current_layer_uncounted().name().to_owned();
    for id in &cross {
        let e = doc.cad().get_entity(Handle::new(*id)).unwrap();
        assert_eq!(e.common().layer, current);
    }
    // Negative: center lines too, from twice the mark to past the circle.
    set_dimcen(&mut doc, -1.0);
    let ids = doc.add_center_mark(measured).unwrap();
    let lines = drawn_lines(&doc, &ids);
    assert_eq!(lines.len(), 6);
    assert!(lines.contains(&((14.0, 10.0), (17.0, 10.0))));
    assert!(lines.contains(&((10.0, 6.0), (10.0, 3.0))));
    set_dimcen(&mut doc, 0.0);
    assert!(doc.add_center_mark(measured).unwrap().is_empty());
}

#[test]
fn dimcenter_refuses_what_is_not_an_arc_or_a_circle() {
    let mut doc = Document::new();
    let line = Line::new(p(0.0, 0.0), p(5.0, 0.0)).unwrap();
    let id = add(&mut doc, PlanGeometry::new(line.into()));
    let count = doc.cad().entities().count();
    assert!(doc.add_center_mark(id).is_err());
    assert_eq!(doc.cad().entities().count(), count);
}
