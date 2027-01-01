//! Tests of the block definitions the own model owns (a submodule of
//! `owned_block`).

use acadrust::EntityType;
use acadrust::entities::Insert;
use acadrust::tables::BlockRecord;
use acadrust::types::Vector3;
use arq_geometry::{Circle, Point2};

use super::OwnedBlock;
use crate::blocks::{BlockDefinition, BlockObjects};
use crate::document::Document;
use crate::entity::{EntityId, PlanGeometry};
use crate::error::DocumentError;
use crate::table_made::TableSpec;
use crate::test_dxf::{LAYERS, dxf};
use crate::translate::handle;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn circle(doc: &mut Document) -> EntityId {
    let layer = doc.current_layer().id();
    let circle = Circle::new(p(5.0, 0.0), 1.0).unwrap();
    doc.add_entity(PlanGeometry::new(circle.into()), layer)
        .unwrap()
}

fn described() -> BlockDefinition {
    BlockDefinition {
        description: "A tree".to_owned(),
        units: 6,
        scale_uniformly: true,
        explodable: false,
    }
}

/// A drawing with block TREE, described, placed once at its base point.
fn sample() -> (Document, EntityId) {
    let mut doc = Document::new();
    let id = circle(&mut doc);
    let (convert, tree) = (BlockObjects::Convert, described());
    let placed = doc.define_block("TREE", p(5.0, 0.0), &[id], convert, &tree, false);
    let placed = placed.unwrap().unwrap();
    (doc, placed)
}

fn in_step(doc: &Document, after: &str) {
    let problems = doc.check_model();
    assert!(problems.is_empty(), "after {after}: {problems:?}");
}

fn named<'a>(doc: &'a Document, name: &str) -> &'a OwnedBlock {
    doc.owned_block(name).expect("owned by the model").1
}

fn record<'a>(doc: &'a mut Document, name: &str) -> &'a mut BlockRecord {
    let records = &mut doc.cad_mut().block_records;
    records.get_mut(name).expect("the record")
}

#[test]
fn the_model_owns_a_definition_whole() {
    let (doc, _) = sample();
    let tree = named(&doc, "tree");
    assert_eq!((tree.name(), tree.definition()), ("TREE", &described()));
    let base = tree.base().unwrap();
    assert_eq!((base.x(), base.y(), base.z()), (5.0, 0.0, 0.0));
    assert!(tree.is_placeable() && !tree.is_anonymous());
    // The spaces are not blocks: only it is.
    assert_eq!(doc.model.blocks.len(), 1);
    assert!(doc.owned_block("*Model_Space").is_none());
    assert!(doc.owned_block("*Paper_Space").is_none());
    in_step(&doc, "making it");
}

#[test]
fn reads_come_from_the_model() {
    let (mut doc, placed) = sample();
    let info = doc.block_info("TREE").unwrap();
    // Change the engine's record behind the model's back.
    let engine = record(&mut doc, "TREE");
    engine.name = "PINE".to_owned();
    engine.description = "Another".to_owned();
    (engine.units, engine.explodable) = (4, true);
    engine.scale_uniformly = false;
    engine.flags.is_xref = true;
    engine.base_point.x = 99.0;
    let id = engine.handle.value();

    assert_eq!(doc.block_names(), ["TREE"]);
    assert_eq!(doc.block_references()["TREE"], 1);
    assert_eq!(doc.block_quantities()["TREE"], 1);
    let entity = doc.entity(placed).unwrap();
    let block = entity.details().iter().find(|(n, _)| n == "Block name");
    assert_eq!(block.unwrap().1, "TREE");
    let now = doc.block_info("tree").unwrap();
    assert_eq!(
        (&now.name, &now.description),
        (&info.name, &info.description)
    );
    assert_eq!((now.units, now.explodable), (6, false));
    assert!(now.scale_uniformly);
    let refused = doc.explode_insert(placed).unwrap_err().to_string();
    assert!(refused.contains("cannot be exploded"), "{refused}");
    assert_eq!(
        doc.check_model(),
        [format!("block {id}: not as the engine has it")]
    );
}

#[test]
fn every_change_of_a_definition_reaches_the_model() {
    let (mut doc, _) = sample();
    let (id, _) = doc.owned_block("TREE").unwrap();
    // Redefined: another base point, description, units and flags.
    let new = circle(&mut doc);
    let plain = BlockDefinition::default();
    doc.define_block(
        "TREE",
        p(1.0, 2.0),
        &[new],
        BlockObjects::Delete,
        &plain,
        true,
    )
    .unwrap();
    in_step(&doc, "redefining it");
    let tree = named(&doc, "TREE");
    assert_eq!(tree.definition(), &plain);
    assert_eq!(tree.base().map(|b| (b.x(), b.y())), Some((1.0, 2.0)));

    doc.rename_block("TREE", "PINE").unwrap();
    in_step(&doc, "renaming it");
    assert!(doc.owned_block("TREE").is_none());
    assert_eq!(doc.owned_block("PINE").unwrap().0, id, "the same one");
    assert_eq!(doc.block_names(), ["PINE"]);

    // Nothing uses it: purged.
    let refers: Vec<_> = doc.owned_inserts().map(|(id, _)| id).collect();
    for id in refers {
        doc.delete_entity(id).unwrap();
    }
    doc.purge_blocks(&["PINE".to_owned()], false).unwrap();
    in_step(&doc, "purging it");
    assert!(doc.model.blocks.is_empty() && doc.block_names().is_empty());
}

#[test]
fn undo_and_redo_keep_the_definitions_in_step() {
    let (mut doc, placed) = sample();
    let before = doc.model.clone();
    doc.begin_change().unwrap();
    doc.rename_block("TREE", "PINE").unwrap();
    let id = circle(&mut doc);
    doc.create_block("BUSH", p(5.0, 0.0), &[id]).unwrap();
    let mut change = doc.commit_change().unwrap();
    let after = doc.model.clone();
    assert_eq!(doc.block_names(), ["BUSH", "PINE"]);

    doc.undo_change(&mut change).unwrap();
    in_step(&doc, "undoing");
    assert_eq!(doc.model, before);
    assert_eq!(doc.block_names(), ["TREE"]);
    assert!(doc.owned_insert(placed).is_some());

    doc.redo_change(&mut change).unwrap();
    in_step(&doc, "redoing");
    assert_eq!(doc.model, after);
}

#[test]
fn a_copy_to_save_keeps_the_definitions_it_was_taken_with() {
    let (mut doc, _) = sample();
    let copy = doc.snapshot();
    doc.rename_block("TREE", "PINE").unwrap();
    assert_eq!(copy.block_names(), ["TREE"]);
    in_step(&copy, "taking it");
    assert_eq!(doc.block_names(), ["PINE"]);
}

#[test]
fn a_block_copied_from_another_drawing_is_owned_as_it_was_there() {
    let (source, _) = sample();
    let mut doc = Document::new();
    doc.copy_block(&source, "TREE", &Default::default())
        .unwrap();
    in_step(&doc, "copying it");
    assert_eq!(named(&doc, "TREE"), named(&source, "TREE"));
}

#[test]
fn only_what_insert_can_place_is_listed() {
    let (mut doc, _) = sample();
    let mut external = BlockRecord::new("SITE");
    external.flags.is_xref = true;
    let mut hidden = BlockRecord::new("U7");
    hidden.flags.anonymous = true;
    for (at, mut block) in [external, hidden, BlockRecord::new("*D1")]
        .into_iter()
        .enumerate()
    {
        block.handle = acadrust::Handle::new(9_000 + at as u64);
        let name = block.name.clone();
        doc.cad_mut().block_records.add(block).unwrap();
        doc.sync_block(&name);
        assert!(!named(&doc, &name).is_placeable(), "{name}");
        assert!(doc.block_info(&name).is_none(), "{name}");
        let refused = doc.insert_block(&name, p(0.0, 0.0), 1.0, 0.0);
        assert!(matches!(refused, Err(DocumentError::InvalidBlockName(_))));
    }
    assert!(named(&doc, "U7").is_anonymous() && named(&doc, "*D1").is_anonymous());
    assert!(!named(&doc, "SITE").is_anonymous());
    assert_eq!(doc.block_names(), ["TREE"]);
}

#[test]
fn a_base_point_that_is_not_finite_places_nothing() {
    let (mut doc, placed) = sample();
    record(&mut doc, "TREE").base_point = Vector3::new(f64::NAN, 0.0, 0.0);
    doc.sync_block("TREE");
    in_step(&doc, "reading it");
    assert_eq!(doc.block_names(), ["TREE"], "it is there all the same");
    let count = doc.entities().len();
    let refused = doc.insert_block("TREE", p(0.0, 0.0), 1.0, 0.0);
    let said = refused.unwrap_err().to_string();
    assert!(said.contains("base point"), "{said}");
    assert_eq!(doc.entities().len(), count);
    assert!(doc.owned_insert(placed).is_some());
}

#[test]
fn attributes_are_placed_about_the_base_point() {
    let block = [
        "0", "BLOCK", "8", "0", "2", "ROTULO", "70", "2", "10", "3", "20", "1", "30", "0", "3",
        "ROTULO", //
        "0", "ATTDEF", "8", "0", "10", "1", "20", "2", "30", "0", "40", "0.5", "1", "P-00", "3",
        "Number", "2", "NUM", "70", "0", //
        "0", "ENDBLK", "8", "0",
    ];
    let mut doc = dxf(LAYERS, &[&block], &[]);
    let id = doc.insert_block("ROTULO", p(10.0, 5.0), 2.0, 0.0).unwrap();
    let Some(EntityType::Insert(insert)) = doc.cad().get_entity(handle(id)) else {
        panic!("not a reference");
    };
    let at = insert.attributes[0].insertion_point;
    assert_eq!((at.x, at.y), (6.0, 7.0), "2 to the left, 1 up, twice");
}

/// The name of the block that table `id` is drawn by.
fn block_of_table(doc: &Document, id: EntityId) -> String {
    let Some(EntityType::Table(table)) = doc.cad().get_entity(handle(id)) else {
        panic!("not a table");
    };
    let record = crate::tables::block_record(doc.cad(), table);
    record.expect("a block").name.clone()
}

#[test]
fn a_table_s_block_keeps_its_base_point_when_it_is_written_again() {
    let table = |doc: &mut Document| {
        let spec = TableSpec {
            insertion: p(0.0, 0.0),
            columns: 2,
            column_width: 20.0,
            data_rows: 1,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        };
        doc.add_table(&spec).unwrap()
    };
    let mut doc = Document::new();
    let id = table(&mut doc);
    let (name, base) = (block_of_table(&doc, id), Vector3::new(1.0, 2.0, 0.0));
    record(&mut doc, &name).base_point = base;
    doc.sync_block(&name);

    let copy = doc.copy_entity(id).unwrap();
    in_step(&doc, "copying the table");
    let own = block_of_table(&doc, copy);
    assert_ne!(own, name);
    assert_eq!(named(&doc, &own).base(), named(&doc, &name).base());

    let mut other = Document::new();
    let id_there = table(&mut other);
    other.bring_table_block(id_there, &doc).unwrap();
    in_step(&other, "bringing a table's block");
}

/// A DXF as other programs may write it, its blocks without handles.
#[test]
fn blocks_without_handles_in_the_file_are_told_apart() {
    let table = "0 TABLE 2 BLOCK_RECORD 70 2 0 BLOCK_RECORD 2 TREE 0 BLOCK_RECORD 2 PINE 0 ENDTAB";
    let line = "0 LINE 8 0 10 0 20 0 30 0 11 1 21 0 31 0";
    let block =
        |name| format!("0 BLOCK 8 0 2 {name} 70 0 10 0 20 0 30 0 3 {name} {line} 0 ENDBLK 8 0");
    let blocks = [block("TREE"), block("PINE")].join(" ");
    for (version, table) in [("AC1015", table), ("AC1009", "")] {
        let codes = format!(
            "0 SECTION 2 HEADER 9 $ACADVER 1 {version} 0 ENDSEC \
             0 SECTION 2 TABLES {table} 0 ENDSEC \
             0 SECTION 2 BLOCKS {blocks} 0 ENDSEC \
             0 SECTION 2 ENTITIES 0 INSERT 8 0 2 PINE 10 0 20 0 30 0 0 ENDSEC 0 EOF"
        );
        let codes: Vec<&str> = codes.split_whitespace().collect();
        let doc = Document::from_dxf_bytes((codes.join("\n") + "\n").into_bytes()).unwrap();
        in_step(&doc, version);
        assert_eq!(doc.block_names(), ["PINE", "TREE"], "{version}");
        let quantities = doc.block_quantities();
        assert_eq!(quantities.len(), 1, "{version}");
        assert_eq!(quantities["PINE"], 1, "{version}");
    }
}

#[test]
fn saved_and_opened_the_model_owns_the_same_definitions() {
    let (mut doc, _) = sample();
    let id = circle(&mut doc);
    doc.create_block("PINE", p(1.0, 1.0), &[id]).unwrap();
    let dir = tempfile::tempdir().unwrap();
    for name in ["casa.dwg", "casa.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        in_step(&back, name);
        assert_eq!(back.model.blocks, doc.model.blocks, "{name}");
    }
}

/// The names INSERT can place, straight from the engine's table.
fn placeable_in_engine(doc: &Document) -> Vec<String> {
    let records = doc.cad().block_records.iter();
    let mut names: Vec<String> = records
        .filter(|b| !b.is_anonymous() && !b.is_layout() && !crate::drawing::is_xref(b))
        .filter(|b| !b.is_model_space() && !b.is_paper_space())
        .map(|b| b.name.clone())
        .collect();
    names.sort_by_key(|n| n.to_lowercase());
    names
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn the_samples_definitions_read_as_the_engine_has_them() {
    let samples = concat!(env!("CARGO_MANIFEST_DIR"), "/../../target/corpus");
    let mut folders = vec![std::path::PathBuf::from(samples)];
    let (mut blocks, mut owned, mut lost) = (0, 0, 0);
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
            let said = path.display();
            assert_eq!(doc.block_names(), placeable_in_engine(&doc), "{said}");
            let space =
                |b: &&BlockRecord| b.is_model_space() || b.is_paper_space() || b.is_layout();
            let records = doc.cad().block_records.iter();
            let there = records.filter(|b| !space(b)).count();
            assert_eq!(doc.model.blocks.len(), there, "{said}");
            blocks += there;
            owned += doc.owned_inserts().count();
            lost += doc.model.lost.len();
        }
    }
    println!("{blocks} definitions, {owned} references, {lost} of no block");
    assert!(blocks > 0 && owned > 0, "no block in the samples");
}

#[test]
fn an_insert_of_a_space_stays_in_the_engine() {
    let (mut doc, _) = sample();
    let mut insert = Insert::new("*Paper_Space", Vector3::new(0.0, 0.0, 0.0));
    insert.common.layer = "0".to_owned();
    let id = doc.cad_mut().add_entity(EntityType::Insert(insert));
    let id = id.unwrap().value();
    doc.sync_entity(id);
    in_step(&doc, "adding it");
    assert!(doc.owned_insert(id).is_none());
    assert_eq!(doc.entity(id).unwrap().kind(), "INSERT");
    assert_eq!(doc.block_names(), ["TREE"]);
}
