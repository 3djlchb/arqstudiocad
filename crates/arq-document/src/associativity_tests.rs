//! Tests of the parametric engine in the document (ADR 0056), with
//! evaluators of the tests only: an aligned dimension that follows the line
//! it measures.

use acadrust::entities::Dimension;
use acadrust::types::Vector3;
use arq_geometry::{Line, Point2};

use super::*;
use crate::associativity_support::{FollowEnds, Refuses, associate, associate_with, dimension};
use crate::change::Change;
use crate::entity::PlanGeometry;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(a: (f64, f64), b: (f64, f64)) -> PlanGeometry {
    PlanGeometry::new(Line::new(p(a.0, a.1), p(b.0, b.1)).unwrap().into())
}

/// A drawing with a line from (0,0) to (10,0) and an aligned dimension
/// associative to it, followed by `evaluator`.
fn drawing(evaluator: Arc<dyn Evaluator>) -> (Document, u64, Handle, Handle) {
    let mut doc = Document::new();
    let zero = doc.layer_by_name("0").unwrap().id();
    let measured = doc.add_entity(line((0.0, 0.0), (10.0, 0.0)), zero).unwrap();
    let dim = dimension(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let association = associate(&mut doc, dim, &[Handle::new(measured)]);
    doc.set_evaluator(LinkKind::Dimension, evaluator);
    (doc, measured, dim, association)
}

fn ends(doc: &Document, dim: Handle) -> (Vector3, Vector3) {
    match doc.cad().get_entity(dim) {
        Some(EntityType::Dimension(d)) => match d.as_ref() {
            Dimension::Aligned(d) => (d.first_point, d.second_point),
            _ => panic!("not aligned"),
        },
        _ => panic!("no dimension"),
    }
}

/// `f` and the regeneration, recorded as one change, as `arq-core`'s
/// transaction records an operation.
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

fn v(x: f64, y: f64) -> Vector3 {
    Vector3::new(x, y, 0.0)
}

#[test]
fn links_are_derived_only_for_kinds_with_an_evaluator() {
    let mut doc = Document::new();
    let zero = doc.layer_by_name("0").unwrap().id();
    let measured = doc.add_entity(line((0.0, 0.0), (10.0, 0.0)), zero).unwrap();
    let dim = dimension(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let association = associate(&mut doc, dim, &[Handle::new(measured)]);
    doc.clear_evaluators();
    assert!(
        doc.links().is_empty(),
        "no evaluator: kept as read, not followed"
    );
    assert!(!doc.is_associative(dim.value()));
    doc.set_evaluator(LinkKind::Dimension, Arc::new(FollowEnds));
    assert_eq!(
        doc.links(),
        [Link {
            kind: LinkKind::Dimension,
            dependent: dim,
            association,
            references: vec![Handle::new(measured)],
        }]
    );
    assert!(doc.is_associative(dim.value()));
    assert!(
        doc.snapshot().is_associative(dim.value()),
        "a snapshot keeps them"
    );
}

#[test]
fn editing_what_a_dimension_measures_regenerates_it_in_the_same_change() {
    let (mut doc, measured, dim, _) = drawing(Arc::new(FollowEnds));
    let mut change = operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 5.0), (20.0, 5.0)))
    })
    .unwrap();
    assert_eq!(ends(&doc, dim), (v(0.0, 5.0), v(20.0, 5.0)));
    let mut modified = change.summary().modified().to_vec();
    modified.sort_unstable();
    assert_eq!(
        modified,
        [measured, dim.value()],
        "the dimension reported too"
    );
    assert!(change.summary().dissociated().is_empty());
    assert_eq!(doc.check_model(), Vec::<String>::new());
    doc.undo_change(&mut change).unwrap();
    assert_eq!(
        ends(&doc, dim),
        (v(0.0, 0.0), v(10.0, 0.0)),
        "one undo step"
    );
    doc.redo_change(&mut change).unwrap();
    assert_eq!(ends(&doc, dim), (v(0.0, 5.0), v(20.0, 5.0)));
}

#[test]
fn an_unrelated_edit_regenerates_nothing() {
    let (mut doc, _, dim, _) = drawing(Arc::new(Refuses));
    let zero = doc.layer_by_name("0").unwrap().id();
    let other = doc.add_entity(line((0.0, 0.0), (1.0, 0.0)), zero).unwrap();
    let change = operation(&mut doc, |d| {
        d.set_plan_geometry(other, line((0.0, 0.0), (666.0, 0.0)))
    })
    .unwrap();
    assert_eq!(change.summary().modified(), [other]);
    assert_eq!(ends(&doc, dim), (v(0.0, 0.0), v(10.0, 0.0)));
}

#[test]
fn an_evaluators_error_fails_the_whole_operation() {
    let (mut doc, measured, dim, _) = drawing(Arc::new(Refuses));
    let before = doc.entity(measured).unwrap();
    let error = operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 0.0), (666.0, 0.0)))
    })
    .err()
    .unwrap();
    assert_eq!(
        error,
        DocumentError::Regeneration {
            id: dim.value(),
            reason: "no solution".into()
        }
    );
    assert_eq!(doc.entity(measured).unwrap(), before, "rolled back");
    assert!(doc.is_associative(dim.value()));
}

#[test]
fn erasing_what_a_dimension_measures_dissociates_it() {
    let (mut doc, measured, dim, association) = drawing(Arc::new(FollowEnds));
    let dictionary = doc.cad().extension_dictionary_handle(dim).unwrap();
    let mut change = operation(&mut doc, |d| d.delete_entity(measured)).unwrap();
    assert_eq!(change.summary().dissociated(), [dim.value()]);
    assert_eq!(change.summary().deleted(), [measured]);
    assert_eq!(
        ends(&doc, dim),
        (v(0.0, 0.0), v(10.0, 0.0)),
        "left as it was"
    );
    assert!(!doc.is_associative(dim.value()));
    assert!(!doc.cad().objects.contains_key(&association));
    let Some(ObjectType::Dictionary(d)) = doc.cad().objects.get(&dictionary) else {
        panic!("the extension dictionary stays");
    };
    assert!(d.entries.iter().all(|(_, h)| *h != association));
    assert!(change.summary().inverted().dissociated().is_empty());
    // Undone, it is associative again; redone, not.
    doc.undo_change(&mut change).unwrap();
    assert!(doc.cad().objects.contains_key(&association));
    assert!(doc.is_associative(dim.value()));
    doc.redo_change(&mut change).unwrap();
    assert!(!doc.is_associative(dim.value()));
    assert_eq!(doc.check_model(), Vec::<String>::new());
}

#[test]
fn a_reference_that_gives_no_place_dissociates_and_loses_its_reactor() {
    let (mut doc, _, dim, _) = drawing(Arc::new(FollowEnds));
    // Another dimension on a circle: no ends to follow.
    let zero = doc.layer_by_name("0").unwrap().id();
    let circle = doc
        .add_entity(
            PlanGeometry::new(arq_geometry::Circle::new(p(0.0, 0.0), 1.0).unwrap().into()),
            zero,
        )
        .unwrap();
    let other = dimension(&mut doc, (0.0, 0.0), (1.0, 0.0));
    let second = associate(&mut doc, other, &[Handle::new(circle)]);
    doc.derive_links();
    let change = operation(&mut doc, |d| {
        d.set_plan_geometry(
            circle,
            PlanGeometry::new(arq_geometry::Circle::new(p(5.0, 0.0), 1.0).unwrap().into()),
        )
    })
    .unwrap();
    assert_eq!(change.summary().dissociated(), [other.value()]);
    let reactors = doc
        .cad()
        .get_entity(Handle::new(circle))
        .unwrap()
        .common()
        .reactors
        .clone();
    assert!(!reactors.contains(&second), "its reactor goes with it");
    assert!(doc.is_associative(dim.value()), "the other link stays");
}

#[test]
fn dependents_regenerate_in_order_after_what_they_reference() {
    // A second dimension follows the first, which follows the line.
    let (mut doc, measured, first, _) = drawing(Arc::new(FollowEnds));
    let second = dimension(&mut doc, (0.0, 1.0), (10.0, 1.0));
    associate(&mut doc, second, &[first]);
    doc.derive_links();
    operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 2.0), (4.0, 2.0)))
    })
    .unwrap();
    assert_eq!(ends(&doc, first), (v(0.0, 2.0), v(4.0, 2.0)));
    assert_eq!(
        ends(&doc, second),
        (v(0.0, 3.0), v(4.0, 3.0)),
        "after the first, from its new place"
    );
}

#[test]
fn a_link_that_would_close_a_cycle_is_not_followed() {
    // Two dimensions, each on the other: the one with the lower handle is
    // followed, the other's link would close the cycle.
    let mut doc = Document::new();
    let a = dimension(&mut doc, (0.0, 0.0), (1.0, 0.0));
    let b = dimension(&mut doc, (0.0, 1.0), (1.0, 1.0));
    let zero = doc.layer_by_name("0").unwrap().id();
    let other = Handle::new(doc.add_entity(line((0.0, 9.0), (5.0, 9.0)), zero).unwrap());
    associate(&mut doc, a, &[b]);
    associate(&mut doc, b, &[other, a]);
    doc.set_evaluator(LinkKind::Dimension, Arc::new(FollowEnds));
    let followed: Vec<Handle> = doc.links().iter().map(|l| l.dependent).collect();
    assert_eq!(followed, [a.min(b)]);
    // None of its edges is left, not even those that close nothing.
    let graph = &mut doc.associativity.graph;
    assert!(!graph.remove_dependency(node(other), node(b)));
    // A dependent with two associations follows the first only.
    let measured = Handle::new(doc.add_entity(line((0.0, 0.0), (5.0, 0.0)), zero).unwrap());
    let c = dimension(&mut doc, (0.0, 0.0), (5.0, 0.0));
    associate(&mut doc, c, &[measured]);
    associate(&mut doc, c, &[a]);
    doc.derive_links();
    let of_c: Vec<Link> = doc
        .links()
        .into_iter()
        .filter(|l| l.dependent == c)
        .collect();
    assert_eq!(of_c.len(), 1);
}

#[test]
fn links_the_engine_cannot_follow_are_kept_as_read() {
    let mut doc = Document::new();
    let zero = doc.layer_by_name("0").unwrap().id();
    let measured = doc.add_entity(line((0.0, 0.0), (10.0, 0.0)), zero).unwrap();
    let paper = dimension(&mut doc, (0.0, 0.0), (10.0, 0.0));
    let paper_link = associate_with(&mut doc, paper, &[Handle::new(measured)], |a| {
        a.trans_space = true;
    });
    let xref = dimension(&mut doc, (0.0, 0.0), (10.0, 0.0));
    associate_with(&mut doc, xref, &[Handle::new(measured)], |a| {
        a.references[0][0].xref_paths = vec!["OTHER".into()];
    });
    let missing = dimension(&mut doc, (0.0, 0.0), (10.0, 0.0));
    associate(&mut doc, missing, &[Handle::new(0x00FF_FFFF)]);
    doc.set_evaluator(LinkKind::Dimension, Arc::new(FollowEnds));
    assert!(doc.links().is_empty());
    let change = operation(&mut doc, |d| d.delete_entity(measured)).unwrap();
    assert!(
        change.summary().dissociated().is_empty(),
        "nothing waits on them"
    );
    assert!(doc.cad().objects.contains_key(&paper_link), "kept as read");
}

#[test]
fn erasing_the_dimension_itself_forgets_its_link_quietly() {
    let (mut doc, measured, dim, _) = drawing(Arc::new(FollowEnds));
    let change = operation(&mut doc, |d| {
        d.delete_entity(dim.value())?;
        d.set_plan_geometry(measured, line((0.0, 5.0), (20.0, 5.0)))
    })
    .unwrap();
    assert!(change.summary().dissociated().is_empty());
    assert!(doc.links().is_empty());
}

#[test]
fn a_reference_changed_twice_undoes_to_its_state_before_the_change() {
    let (mut doc, measured, dim, _) = drawing(Arc::new(FollowEnds));
    let before = doc.entity(measured).unwrap();
    let mut change = operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 5.0), (20.0, 5.0)))?;
        d.regenerate_dependents()?;
        d.set_plan_geometry(measured, line((0.0, 7.0), (30.0, 7.0)))
    })
    .unwrap();
    assert_eq!(ends(&doc, dim), (v(0.0, 7.0), v(30.0, 7.0)));
    doc.undo_change(&mut change).unwrap();
    assert_eq!(doc.entity(measured).unwrap(), before, "its first image");
    assert_eq!(ends(&doc, dim), (v(0.0, 0.0), v(10.0, 0.0)));
}

#[test]
fn an_evaluator_must_give_back_the_same_entity() {
    struct Swaps;
    impl Evaluator for Swaps {
        fn regenerate(
            &self,
            cad: &CadDocument,
            link: &Link,
            _touched: &std::collections::BTreeSet<Handle>,
        ) -> Result<Regenerated, EvaluateError> {
            let mut other = cad.get_entity(link.references[0]).unwrap().clone();
            other.common_mut().handle = link.dependent;
            Ok(Regenerated::Entity(Box::new(other)))
        }
    }
    let (mut doc, measured, dim, _) = drawing(Arc::new(Swaps));
    let error = operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 5.0), (20.0, 5.0)))
    })
    .err()
    .unwrap();
    assert!(matches!(error, DocumentError::Regeneration { id, .. } if id == dim.value()));
}

#[test]
fn a_dissociation_survives_saving_and_reading_back() {
    let dir = std::env::temp_dir().join(format!("arq-assoc-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let (mut doc, measured, dim, association) = drawing(Arc::new(FollowEnds));
    operation(&mut doc, |d| {
        d.set_plan_geometry(measured, line((0.0, 5.0), (20.0, 5.0)))
    })
    .unwrap();
    for name in ["kept.dwg", "kept.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let mut back = Document::open(&path).unwrap();
        back.set_evaluator(LinkKind::Dimension, Arc::new(FollowEnds));
        assert!(
            back.is_associative(dim.value()),
            "{name}: still associative"
        );
        assert_eq!(ends(&back, dim), (v(0.0, 5.0), v(20.0, 5.0)), "{name}");
    }
    operation(&mut doc, |d| d.delete_entity(measured)).unwrap();
    for name in ["gone.dwg", "gone.dxf"] {
        let path = dir.join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert!(!back.cad().objects.contains_key(&association), "{name}");
    }
    std::fs::remove_dir_all(&dir).ok();
}
