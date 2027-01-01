//! Tests of the block references the own model owns (a submodule of
//! `owned_insert`).

use acadrust::EntityType;
use acadrust::entities::{Insert, Line as CodecLine};
use acadrust::types::Vector3;
use arq_geometry::{Bounds2, Circle, Point2, Transform2, Vector2};

use super::details_of;
use crate::document::Document;
use crate::entity::{EntityId, PlanGeometry};
use crate::ocs::PlanNormal;
use crate::translate::{handle, whole_grip};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A drawing with block TREE, a circle of radius 1 about its base point,
/// placed once at (5, 0).
fn sample() -> (Document, EntityId) {
    let mut doc = Document::new();
    let layer = doc.current_layer().id();
    let circle = Circle::new(p(5.0, 0.0), 1.0).unwrap();
    let id = doc
        .add_entity(PlanGeometry::new(circle.into()), layer)
        .unwrap();
    let id = doc.create_block("TREE", p(5.0, 0.0), &[id]).unwrap();
    (doc, id)
}

/// `insert` put in `doc` as a reader leaves it.
fn put(doc: &mut Document, insert: Insert) -> EntityId {
    let entity = EntityType::Insert(insert);
    let id = doc.cad_mut().add_entity(entity).unwrap().value();
    doc.sync_entity(id);
    id
}

/// The engine's record of reference `id`.
fn raw(doc: &mut Document, id: EntityId) -> &mut Insert {
    match doc.cad_mut().get_entity_mut(handle(id)) {
        Some(EntityType::Insert(insert)) => insert,
        _ => panic!("not a block reference"),
    }
}

/// An array of three columns and two rows of TREE at (2, 3, 4) of a plane
/// facing `up` or down, turned a quarter.
fn array(up: bool) -> Insert {
    let mut insert = Insert::new("TREE", Vector3::new(2.0, 3.0, 4.0))
        .with_scale(2.0, 3.0, 1.0)
        .with_rotation(std::f64::consts::FRAC_PI_2);
    (insert.column_count, insert.row_count) = (3, 2);
    (insert.column_spacing, insert.row_spacing) = (10.0, 20.0);
    insert.normal = Vector3::new(0.0, 0.0, if up { 1.0 } else { -1.0 });
    insert.common.layer = "0".to_owned();
    insert
}

fn in_step(doc: &Document, after: &str) {
    let problems = doc.check_model();
    assert!(problems.is_empty(), "after {after}: {problems:?}");
}

fn detail(doc: &Document, id: EntityId, name: &str) -> String {
    let entity = doc.entity(id).unwrap();
    let found = entity.details().iter().find(|(n, _)| n == name);
    found.expect("the detail").1.clone()
}

fn at(doc: &Document, id: EntityId) -> Point2 {
    doc.owned_insert(id).expect("owned").plan_point()
}

/// The name of the block that reference `id` draws, by the model.
fn block_of(doc: &Document, id: EntityId) -> &str {
    let block = doc.owned_insert(id).expect("owned").block();
    doc.model.blocks[&block].name()
}

#[test]
fn the_model_owns_a_reference_whole() {
    let (mut doc, first) = sample();
    assert_eq!(at(&doc, first), p(5.0, 0.0));
    let id = put(&mut doc, array(true));
    let owned = doc.owned_insert(id).expect("owned by the model");
    assert_eq!((block_of(&doc, id), owned.copies()), ("TREE", 6));
    let point = owned.point;
    assert_eq!((point.x(), point.y(), point.z()), (2.0, 3.0, 4.0));
    assert_eq!(owned.scale, [2.0, 3.0, 1.0]);
    assert_eq!(owned.rotation, std::f64::consts::FRAC_PI_2);
    assert_eq!((owned.columns, owned.rows), (3, 2));
    assert_eq!((owned.column_spacing, owned.row_spacing), (10.0, 20.0));
    assert!(doc.entity(id).unwrap().is_transformable());
    in_step(&doc, "adding it");
}

#[test]
fn a_reference_facing_down_is_owned_in_the_world() {
    let (mut doc, _) = sample();
    let id = put(&mut doc, array(false));
    let owned = doc.owned_insert(id).unwrap();
    let point = owned.point;
    assert_eq!((point.x(), point.y(), point.z()), (-2.0, 3.0, -4.0));
    assert_eq!(owned.normal, PlanNormal::Down);
    // Its details stay those of its own plane, as before.
    let said = detail(&doc, id, "Insertion point");
    assert_eq!(said, "2.000000, 3.000000, 4.000000");
    assert_eq!(doc.grips(&[id])[0].point, p(-2.0, 3.0));
}

#[test]
fn reads_come_from_the_model() {
    let (mut doc, id) = sample();
    let details = doc.entity(id).unwrap().details().to_vec();
    // Change the engine's record behind the model's back.
    let engine = raw(&mut doc, id);
    engine.insert_point.x = 99.0;
    engine.rotation = 1.0;
    engine.set_x_scale(4.0);
    engine.row_count = 7;

    assert_eq!(doc.entity(id).unwrap().details(), details);
    assert_eq!(doc.grips(&[id])[0].point, p(5.0, 0.0));
    assert_eq!(doc.block_quantities()["TREE"], 1);
    assert_eq!(
        doc.check_model(),
        [format!("entity {id}: not as the engine has it")]
    );
}

#[test]
fn every_edit_reaches_the_model() {
    let (mut doc, _) = sample();
    let id = doc.insert_block("TREE", p(1.0, 1.0), 2.0, 0.5).unwrap();
    in_step(&doc, "inserting it");
    assert_eq!(doc.owned_insert(id).unwrap().scale, [2.0; 3]);

    let shift = Vector2::new(1.0, 2.0).unwrap();
    doc.transform_entity(id, Transform2::translation(shift))
        .unwrap();
    in_step(&doc, "moving it");
    assert_eq!(at(&doc, id), p(2.0, 3.0));

    let around = Bounds2::new(p(1.5, 2.5), p(2.5, 3.5));
    doc.stretch_entity(id, &[around], shift).unwrap();
    in_step(&doc, "stretching it");
    assert_eq!(at(&doc, id), p(3.0, 5.0));

    let copy = doc.copy_entity(id).unwrap();
    in_step(&doc, "copying it");
    assert_eq!(doc.owned_insert(copy), doc.owned_insert(id));

    doc.rename_block("TREE", "PINE").unwrap();
    in_step(&doc, "renaming its block");
    assert_eq!(block_of(&doc, id), "PINE");
    assert_eq!(detail(&doc, copy, "Block name"), "PINE");
    assert_eq!(doc.block_quantities()["PINE"], 3);

    doc.explode_insert(copy).unwrap();
    in_step(&doc, "exploding it");
    assert!(doc.owned_insert(copy).is_none());

    // Held by another block, it is owned there.
    let forest = doc.create_block("FOREST", p(0.0, 0.0), &[id]).unwrap();
    in_step(&doc, "making a block of it");
    assert!(doc.owned_insert(id).is_none());
    assert_eq!(block_of(&doc, forest), "FOREST");
    let held: Vec<_> = doc
        .cad()
        .entities_in_block("FOREST")
        .map(|e| e.common().handle.value())
        .collect();
    assert_eq!(block_of(&doc, held[0]), "PINE");

    doc.delete_entity(forest).unwrap();
    in_step(&doc, "erasing it");
    assert!(doc.owned_insert(forest).is_none());
}

#[test]
fn undo_and_redo_keep_the_reference_in_step() {
    let (mut doc, id) = sample();
    let before = doc.owned_insert(id).cloned();
    doc.begin_change().unwrap();
    let shift = Transform2::translation(Vector2::new(1.0, 0.0).unwrap());
    doc.transform_entity(id, shift).unwrap();
    doc.rename_block("TREE", "PINE").unwrap();
    let made = doc.insert_block("PINE", p(0.0, 0.0), 1.0, 0.0).unwrap();
    let mut change = doc.commit_change().unwrap();
    let after = doc.owned_insert(id).cloned();
    assert_ne!(before, after);

    doc.undo_change(&mut change).unwrap();
    in_step(&doc, "undoing");
    assert_eq!(doc.owned_insert(id).cloned(), before);
    assert!(doc.owned_insert(made).is_none());

    doc.redo_change(&mut change).unwrap();
    in_step(&doc, "redoing");
    assert_eq!(doc.owned_insert(id).cloned(), after);
    assert!(doc.owned_insert(made).is_some());
}

#[test]
fn its_box_is_what_its_block_draws() {
    let (mut doc, _) = sample();
    for up in [true, false] {
        let id = put(&mut doc, array(up));
        let engine = EntityType::Insert(raw(&mut doc, id).clone());
        let drawn = doc.drawn_extent(&engine);
        assert!(drawn.is_some());
        assert_eq!(doc.entity(id).unwrap().bounds(), drawn);
        assert_eq!(doc.entity_reach(id), drawn);
    }
    // Its block changed, its box follows, though the reference did not.
    let (mut doc, id) = sample();
    let before = doc.entity(id).unwrap().bounds();
    let layer = doc.current_layer().id();
    let wide = Circle::new(p(0.0, 0.0), 9.0).unwrap();
    let wide = doc
        .add_entity(PlanGeometry::new(wide.into()), layer)
        .unwrap();
    let (keep, none) = (crate::blocks::BlockObjects::Delete, Default::default());
    doc.define_block("TREE", p(0.0, 0.0), &[wide], keep, &none, true)
        .unwrap();
    let after = doc.entity(id).unwrap().bounds().unwrap();
    assert_ne!(Some(after), before);
    assert!((after.width() - 18.0).abs() < 1e-9);
    in_step(&doc, "redefining its block");
}

#[test]
fn what_the_model_cannot_hold_stays_in_the_engine() {
    let (mut doc, _) = sample();
    let mut tilted = array(true);
    tilted.normal = Vector3::new(1.0, 0.0, 0.0);
    let tilted = put(&mut doc, tilted);
    let mut endless = array(true);
    endless.row_spacing = f64::NAN;
    let endless = put(&mut doc, endless);
    for id in [tilted, endless] {
        assert!(doc.owned_insert(id).is_none());
        assert_eq!(doc.entity(id).unwrap().kind(), "MINSERT");
        assert_eq!(detail(&doc, id, "Columns"), "3");
    }
    assert!(!doc.entity(tilted).unwrap().is_transformable());
    // Counted all the same: six each, and the first one.
    assert_eq!(doc.block_quantities()["TREE"], 13);
    in_step(&doc, "reading them");
}

#[test]
fn what_the_model_does_not_own_survives_an_edit() {
    let (mut doc, id) = sample();
    let mut attribute = acadrust::entities::AttributeEntity::new("CODE".to_owned(), "P-1".into());
    attribute.common.layer = "0".to_owned();
    let engine = raw(&mut doc, id);
    engine.attributes.push(attribute);
    engine.common.linetype = "DASHED".to_owned();
    let shift = Transform2::translation(Vector2::new(1.0, 0.0).unwrap());
    doc.transform_entity(id, shift).unwrap();
    assert_eq!(detail(&doc, id, "Attributes"), "1");
    let engine = raw(&mut doc, id);
    assert_eq!(engine.common.linetype, "DASHED");
    assert_eq!(engine.attributes[0].get_value(), "P-1");
    in_step(&doc, "moving it");
}

#[test]
fn a_reference_to_a_block_that_is_missing_waits_for_it() {
    let mut doc = Document::new();
    let id = put(&mut doc, array(true));
    assert!(doc.owned_insert(id).is_none());
    let entity = doc.entity(id).unwrap();
    assert_eq!((entity.kind(), entity.layer()), ("MINSERT", "0"));
    assert!(entity.is_transformable());
    assert_eq!(detail(&doc, id, "Block name"), "TREE");
    assert!(doc.drawing(id).unwrap().is_empty());
    assert!(doc.block_quantities().is_empty());
    in_step(&doc, "reading it");

    // A block of its name is made: it is a reference to it from then on.
    let layer = doc.current_layer().id();
    let mut circle = || {
        let circle = Circle::new(p(0.0, 0.0), 1.0).unwrap();
        doc.add_entity(PlanGeometry::new(circle.into()), layer)
            .unwrap()
    };
    let (one, other) = (circle(), circle());
    doc.begin_change().unwrap();
    doc.create_block("tree", p(0.0, 0.0), &[one]).unwrap();
    let mut made = doc.commit_change().unwrap();
    in_step(&doc, "making its block");
    assert_eq!(block_of(&doc, id), "tree");
    assert_eq!(doc.block_quantities()["tree"], 7);
    doc.undo_change(&mut made).unwrap();
    in_step(&doc, "undoing it");
    assert!(doc.owned_insert(id).is_none());
    doc.redo_change(&mut made).unwrap();
    in_step(&doc, "redoing it");
    assert_eq!(block_of(&doc, id), "tree");
    doc.undo_change(&mut made).unwrap();

    // Or one that is there is given its name.
    doc.create_block("PINE", p(0.0, 0.0), &[other]).unwrap();
    assert!(doc.owned_insert(id).is_none());
    doc.begin_change().unwrap();
    doc.rename_block("PINE", "TREE").unwrap();
    let mut renamed = doc.commit_change().unwrap();
    in_step(&doc, "renaming a block to it");
    assert_eq!(block_of(&doc, id), "TREE");
    doc.undo_change(&mut renamed).unwrap();
    in_step(&doc, "undoing the name");
    assert!(doc.owned_insert(id).is_none());

    doc.delete_entity(id).unwrap();
    in_step(&doc, "erasing it");
}

#[test]
fn a_reference_shows_its_block_as_the_table_spells_it() {
    let (mut doc, _) = sample();
    let mut insert = array(true);
    insert.block_name = "tree".to_owned();
    let id = put(&mut doc, insert);
    assert_eq!(detail(&doc, id, "Block name"), "TREE");
    assert_eq!(doc.block_quantities()["TREE"], 7);
}

#[test]
fn saved_and_opened_the_model_owns_the_same_references() {
    let (mut doc, first) = sample();
    let ids = [
        first,
        put(&mut doc, array(true)),
        put(&mut doc, array(false)),
    ];
    let dir = tempfile::tempdir().unwrap();
    for name in ["casa.dwg", "casa.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        in_step(&back, name);
        for id in ids {
            let owned = back.owned_insert(id);
            assert!(owned.is_some(), "{name}");
            assert_eq!(owned, doc.owned_insert(id), "{name}");
        }
    }
}

#[test]
fn anything_else_places_no_block() {
    let mut doc = Document::new();
    let line = EntityType::Line(CodecLine::from_coords(0.0, 0.0, 0.0, 1.0, 0.0, 0.0));
    let id = doc.cad_mut().add_entity(line).unwrap();
    doc.sync_entity(id.value());
    assert!(doc.owned_insert(id.value()).is_none());
    assert!(doc.placed_block(id).is_none());
    assert!(doc.placed_block(handle(9_999)).is_none());
}

#[test]
fn layers_and_blocks_in_any_order_are_told_apart() {
    let (mut doc, tree) = sample();
    let pine = {
        let layer = doc.current_layer().id();
        let circle = Circle::new(p(0.0, 0.0), 2.0).unwrap();
        let id = doc
            .add_entity(PlanGeometry::new(circle.into()), layer)
            .unwrap();
        doc.create_block("PINE", p(0.0, 0.0), &[id]).unwrap()
    };
    let walls = doc.create_layer("WALLS").unwrap();
    doc.set_entity_layer(pine, walls).unwrap();
    // Alternating, and two of the same together at the end.
    let rest: Vec<_> = [tree, pine, tree, tree]
        .into_iter()
        .map(|id| doc.copy_entity(id).unwrap())
        .collect();
    let quantities = doc.block_quantities();
    assert_eq!((quantities["TREE"], quantities["PINE"]), (4, 2));

    // Built whole, the model says what it said entity by entity.
    let one_by_one = doc.model.entities.clone();
    doc.rebuild_model();
    assert_eq!(doc.model.entities, one_by_one);
    let layers: Vec<_> = [vec![tree, pine], rest]
        .concat()
        .iter()
        .map(|&id| doc.entity(id).unwrap().layer().to_owned())
        .collect();
    assert_eq!(layers, ["0", "WALLS", "0", "WALLS", "0", "0"]);

    // What a block holds counts for the block that is placed, not for the
    // one of the reference before.
    let held = doc.copy_entity(pine).unwrap();
    let forest = doc.create_block("FOREST", p(0.0, 0.0), &[held]).unwrap();
    doc.copy_entity(forest).unwrap();
    let quantities = doc.block_quantities();
    let count = |name: &str| quantities[name];
    assert_eq!((count("TREE"), count("PINE"), count("FOREST")), (4, 4, 2));
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn the_samples_references_read_as_the_engine_has_them() {
    let samples = concat!(env!("CARGO_MANIFEST_DIR"), "/../../target/corpus/libredwg");
    let mut folders = vec![std::path::PathBuf::from(samples)];
    let mut seen = 0;
    while let Some(folder) = folders.pop() {
        for entry in std::fs::read_dir(folder).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                folders.push(path);
                continue;
            }
            let Ok(doc) = Document::open(&path) else {
                continue; // refused on purpose, or no drawing
            };
            for e in doc.cad().entities() {
                let EntityType::Insert(insert) = e else {
                    continue;
                };
                let Some(owned) = doc.owned_insert(insert.common.handle.value()) else {
                    continue;
                };
                let said = path.display();
                assert_eq!(
                    owned.details(&insert.block_name, insert.attributes.len()),
                    details_of(insert),
                    "{said}"
                );
                let block = doc.model.blocks[&owned.block()].name();
                assert!(block.eq_ignore_ascii_case(&insert.block_name), "{said}");
                let (_, grip) = whole_grip(e).unwrap();
                assert_eq!(owned.plan_point(), grip, "{said}");
                seen += 1;
            }
        }
    }
    println!("{seen} references");
    assert!(seen > 0, "no reference in the samples");
}
