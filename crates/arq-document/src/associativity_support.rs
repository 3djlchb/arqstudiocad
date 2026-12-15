//! Associative drawings for tests (ADR 0056): an aligned dimension kept
//! associative to what it measures as AutoCAD keeps it, and evaluators of
//! the tests only. This crate's tests use them; other crates' tests reach
//! them through the `test-support` feature.

use acadrust::entities::{Dimension, DimensionAligned};
use acadrust::objects::{
    AssocDimensionAssociation, AssocDimensionReference, AssociativeData, AssociativeObject,
    ObjectType,
};
use acadrust::types::Vector3;
use acadrust::{CadDocument, EntityType, Handle};

use crate::associativity::{EvaluateError, Evaluator, Link, Regenerated};
use crate::document::Document;

/// The aligned dimension's points follow the first line it references, as
/// a dimension measuring its ends would; one referencing a dimension
/// takes that dimension's points shifted 1 up. Anything else dissociates.
pub(crate) struct FollowEnds;

impl Evaluator for FollowEnds {
    fn regenerate(
        &self,
        cad: &CadDocument,
        link: &Link,
        _touched: &std::collections::BTreeSet<Handle>,
    ) -> Result<Regenerated, EvaluateError> {
        let (a, b) = match cad.get_entity(link.references[0]) {
            Some(EntityType::Line(l)) => (l.start, l.end),
            Some(EntityType::Dimension(d)) => match d.as_ref() {
                Dimension::Aligned(d) => (
                    d.first_point + Vector3::new(0.0, 1.0, 0.0),
                    d.second_point + Vector3::new(0.0, 1.0, 0.0),
                ),
                _ => return Ok(Regenerated::Dissociate),
            },
            _ => return Ok(Regenerated::Dissociate),
        };
        if a.x.is_nan() {
            return Err(EvaluateError("no place".into()));
        }
        let Some(EntityType::Dimension(dimension)) = cad.get_entity(link.dependent) else {
            return Ok(Regenerated::Dissociate);
        };
        let mut dimension = dimension.clone();
        if let Dimension::Aligned(d) = dimension.as_mut() {
            d.first_point = a;
            d.second_point = b;
        }
        Ok(Regenerated::Entity(Box::new(EntityType::Dimension(
            dimension,
        ))))
    }
}

/// Fails for any line ending at x = 666.
pub(crate) struct Refuses;

impl Evaluator for Refuses {
    fn regenerate(
        &self,
        cad: &CadDocument,
        link: &Link,
        _touched: &std::collections::BTreeSet<Handle>,
    ) -> Result<Regenerated, EvaluateError> {
        match cad.get_entity(link.references[0]) {
            Some(EntityType::Line(l)) if l.end.x == 666.0 => {
                Err(EvaluateError("no solution".into()))
            }
            _ => FollowEnds.regenerate(cad, link, _touched),
        }
    }
}

/// An aligned dimension in model space; its handle.
pub(crate) fn dimension(doc: &mut Document, a: (f64, f64), b: (f64, f64)) -> Handle {
    let made = DimensionAligned::new(Vector3::new(a.0, a.1, 0.0), Vector3::new(b.0, b.1, 0.0));
    let handle = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(Dimension::Aligned(made))))
        .unwrap();
    doc.sync_entity(handle.value());
    handle
}

/// Makes `dependent` associative to `references` as AutoCAD keeps it: an
/// `AcDbDimAssoc` in its extension dictionary, a reactor of each
/// reference. Returns the association's handle.
pub(crate) fn associate(doc: &mut Document, dependent: Handle, references: &[Handle]) -> Handle {
    associate_with(doc, dependent, references, |_| {})
}

pub(crate) fn associate_with(
    doc: &mut Document,
    dependent: Handle,
    references: &[Handle],
    adjust: impl FnOnce(&mut AssocDimensionAssociation),
) -> Handle {
    let cad = doc.cad_mut();
    let handle = cad.allocate_handle();
    let dictionary = cad.ensure_extension_dictionary(dependent);
    if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&dictionary) {
        d.entries.push(("ACAD_DIMASSOC".into(), handle));
    }
    let mut association = AssocDimensionAssociation {
        associativity: 3,
        dimension: dependent,
        ..AssocDimensionAssociation::default()
    };
    for (slot, reference) in references.iter().enumerate() {
        association.references[slot].push(AssocDimensionReference {
            class_name: "AcDbOsnapPointRef".into(),
            osnap_type: 1, // endpoint
            xrefs: vec![*reference],
            ..AssocDimensionReference::default()
        });
    }
    adjust(&mut association);
    let mut object = AssociativeObject::new("DIMASSOC", "AcDbDimAssoc");
    object.handle = handle;
    object.owner = dictionary;
    object.data = AssociativeData::DimensionAssociation(association);
    cad.objects.insert(handle, ObjectType::Associative(object));
    for reference in references {
        if let Some(entity) = cad.get_entity_mut(*reference) {
            entity.common_mut().reactors.push(handle);
        }
    }
    handle
}

#[cfg(feature = "test-support")]
mod for_other_crates {
    use std::sync::Arc;

    use super::*;
    use crate::EntityId;
    use crate::associativity::LinkKind;

    impl Document {
        /// Inserts an aligned dimension measuring the line `measured`,
        /// associative to it, and has the document follow such links with an
        /// evaluator of the tests: the dimension's points go to the line's
        /// ends; a line ending at x = 666 has no solution (an evaluator error).
        /// Returns the dimension's id.
        pub fn associate_dimension_for_tests(&mut self, measured: EntityId) -> EntityId {
            let (a, b) = match self.cad().get_entity(Handle::new(measured)) {
                Some(EntityType::Line(l)) => ((l.start.x, l.start.y), (l.end.x, l.end.y)),
                _ => panic!("entity {measured} is not a line"),
            };
            let dim = dimension(self, a, b);
            associate(self, dim, &[Handle::new(measured)]);
            self.set_evaluator(LinkKind::Dimension, Arc::new(Refuses));
            dim.value()
        }

        /// The two points an aligned dimension measures, in plan.
        pub fn dimension_points_for_tests(&self, id: EntityId) -> ((f64, f64), (f64, f64)) {
            match self.cad().get_entity(Handle::new(id)) {
                Some(EntityType::Dimension(d)) => match d.as_ref() {
                    Dimension::Aligned(d) => (
                        (d.first_point.x, d.first_point.y),
                        (d.second_point.x, d.second_point.y),
                    ),
                    _ => panic!("entity {id} is not an aligned dimension"),
                },
                _ => panic!("entity {id} is not a dimension"),
            }
        }
    }
}
