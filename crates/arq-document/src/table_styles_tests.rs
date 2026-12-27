use acadrust::types::DxfVersion;

use super::*;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{drawing, edit, heights, table, write};
use crate::table_format::CellFormat;
use crate::{Color, TableStyleSettings};

fn names(doc: &Document) -> Vec<(String, usize)> {
    let all = doc.table_style_summaries().into_iter();
    all.map(|s| (s.name, s.uses)).collect()
}

fn settings(doc: &Document, name: &str) -> TableStyleSettings {
    doc.table_style_settings(name).unwrap()
}

fn error<T: std::fmt::Debug>(result: DocumentResult<T>) -> String {
    result.unwrap_err().to_string()
}

fn saved(doc: &Document, name: &str) -> Document {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join(name);
    doc.save(&path).unwrap();
    Document::open(&path).unwrap()
}

/// A drawing older than tables: with no table style.
fn bare() -> Document {
    let mut doc = Document::new();
    let cad = doc.cad_mut();
    cad.objects
        .retain(|_, object| !matches!(object, ObjectType::TableStyle(_)));
    doc
}

#[test]
fn a_style_is_made_like_another_and_used() {
    let (mut doc, id) = drawing();
    let mut wanted = settings(&doc, "Standard");
    wanted.cells[2].fill = Some(Color::Index(3));
    doc.create_table_style("Rooms", None, Some(&wanted))
        .unwrap();
    doc.create_table_style("again", Some("rooms"), None)
        .unwrap();
    let all = [("again", 0), ("Rooms", 0), ("Standard", 1)];
    let all: Vec<(String, usize)> = all.map(|(n, u)| (n.to_owned(), u)).into();
    assert_eq!(names(&doc), all);
    assert_eq!(settings(&doc, "again"), wanted);
    assert_eq!(settings(&doc, "Standard").cells[2].fill, None);
    let rooms = doc.table_style("Rooms").unwrap();
    assert_eq!(rooms.description, "Rooms");
    // One started from a table is its own: a copy is not.
    let (handle, block) = (rooms.handle, table(&doc, id).block_record_handle.unwrap());
    let cad = doc.cad_mut();
    if let Some(ObjectType::TableStyle(own)) = cad.objects.get_mut(&handle) {
        own.modern_cell_style_handle = block;
    }
    doc.create_table_style("Copy", Some("Rooms"), None).unwrap();
    let copy = doc.table_style("Copy").unwrap();
    assert!(copy.modern_cell_style_handle.is_null());
    doc.delete_table_style("Copy").unwrap();
    if let Some(ObjectType::TableStyle(own)) = doc.cad_mut().objects.get_mut(&handle) {
        own.modern_cell_style_handle = Handle::NULL;
    }
    edit(&mut doc, id, TableEdit::Style("rooms".into()));
    assert_eq!(
        names(&doc)[1..],
        [("Rooms".into(), 1), ("Standard".into(), 0)]
    );
    for (name, why) in [
        ("ROOMS", "already exists"),
        ("standard", "already exists"),
        ("", "not a valid"),
        ("a*b", "not a valid"),
    ] {
        let why_not = error(doc.create_table_style(name, None, None));
        assert!(why_not.contains(why), "{why_not}");
    }
    assert!(doc.create_table_style("x", Some("none"), None).is_err());
    for name in ["s.dwg", "s.dxf"] {
        let back = saved(&doc, name);
        assert_eq!(names(&back), names(&doc));
        assert_eq!(settings(&back, "again"), wanted);
        assert_eq!(back.table_style_of(id).unwrap().unwrap(), "Rooms");
    }
}

#[test]
fn a_drawing_with_no_table_styles_has_standard() {
    let mut doc = bare();
    assert_eq!(names(&doc), [("Standard".to_owned(), 0)]);
    assert!(doc.create_table_style("Standard", None, None).is_err());
    let said = settings(&doc, "Standard");
    doc.create_table_style("Rooms", None, None).unwrap();
    assert_eq!(names(&doc).len(), 2);
    let mut doc = bare();
    let mut wanted = said;
    wanted.up = true;
    doc.change_table_style("Standard", &wanted).unwrap();
    assert_eq!(doc.table_styles(), ["Standard"]);
    assert_eq!(settings(&saved(&doc, "s.dwg"), "Standard"), wanted);
}

#[test]
fn changing_a_style_makes_its_tables_again_and_no_others() {
    let (mut doc, id) = drawing();
    doc.create_table_style("Other", None, None).unwrap();
    let other = doc
        .add_table(&crate::TableSpec {
            insertion: arq_geometry::Point2::ORIGIN,
            columns: 2,
            column_width: 50.0,
            data_rows: 1,
            row_lines: 1,
            style: Some("Other".into()),
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    let sizes = TableEdit::Sizes {
        columns: vec![],
        rows: vec![(3, 30.0)],
    };
    edit(&mut doc, id, sizes);
    let untouched = table(&doc, other).clone();
    let mut wanted = settings(&doc, "Standard");
    wanted.cells[2].height = 9.0;
    doc.change_table_style("Standard", &wanted).unwrap();
    // The row nobody gave a height follows its texts; the other, not.
    assert_eq!(heights(&doc, id), [11.0, 9.0, 15.0, 30.0]);
    assert_eq!(*table(&doc, other), untouched);
    wanted.cells[2].height = 4.5;
    doc.change_table_style("Standard", &wanted).unwrap();
    assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0, 30.0]);
    // The same again is no change.
    let block = table(&doc, id).block_record_handle;
    let same = doc.snapshot();
    doc.change_table_style("Standard", &wanted).unwrap();
    assert_eq!(table(&doc, id).block_record_handle, block);
    assert_eq!(doc.cad().objects, same.cad().objects);
    assert!(doc.change_table_style("None", &wanted).is_err());
}

#[test]
fn a_cell_style_taken_away_leaves_its_cells_as_their_row_s() {
    let (mut doc, id) = drawing();
    let mut wanted = settings(&doc, "Standard");
    let mut own = wanted.cells[1].clone();
    (own.id, own.name) = (0, "Total".into());
    own.color = Color::Index(1);
    wanted.cells.push(own);
    doc.change_table_style("Standard", &wanted).unwrap();
    let kinds = doc.table_cell_kinds(id).unwrap();
    assert_eq!(kinds[3], (101, "Total".to_owned()));
    edit(
        &mut doc,
        id,
        TableEdit::Format([3, 0, 3, 1], CellFormat::Kind(101)),
    );
    // And a table ours does not draw.
    let other = doc.copy_entity(id).unwrap();
    for id in [id, other] {
        crate::table_edit::tests::change(&mut doc, id, |table| {
            table.rows[2].style_id = 101;
            table.columns[2].style_id = 101;
        });
    }
    crate::table_edit::tests::change(&mut doc, other, |t| t.rows[2].cells[0].rotation = 0.7);
    assert_eq!(doc.table_cell(id, 3, 0).unwrap().color, Color::Index(1));
    let fewer = settings(&doc, "Standard");
    let fewer = TableStyleSettings {
        cells: fewer.cells[..3].to_vec(),
        ..fewer
    };
    doc.change_table_style("Standard", &fewer).unwrap();
    for id in [id, other] {
        let table = table(&doc, id);
        let cells = table.rows[3].cells.iter().map(|c| c.style_id);
        assert_eq!(cells.collect::<Vec<i32>>(), [0; 3]);
        assert_eq!((table.rows[2].style_id, table.columns[2].style_id), (3, 0));
    }
    assert_eq!(doc.table_cell(id, 3, 0).unwrap().color, Color::ByBlock);
    // The next one made is not taken for the last.
    assert_eq!(settings(&doc, "Standard").cells.len(), 3);
}

#[test]
fn a_style_is_renamed_with_its_tables_and_as_the_current_one() {
    let (mut doc, id) = drawing();
    doc.create_table_style("Rooms", None, None).unwrap();
    doc.set_current_table_style("Rooms").unwrap();
    edit(&mut doc, id, TableEdit::Style("Rooms".into()));
    doc.rename_table_style("rooms", "Areas").unwrap();
    assert_eq!(doc.current_table_style(), "Areas");
    assert_eq!(doc.table_style_of(id).unwrap().unwrap(), "Areas");
    doc.rename_table_style("Areas", "AREAS").unwrap();
    assert_eq!(doc.table_styles(), ["AREAS", "Standard"]);
    assert!(error(doc.rename_table_style("AREAS", "standard")).contains("already exists"));
    assert!(error(doc.rename_table_style("Standard", "x")).contains("cannot be changed"));
    assert!(doc.rename_table_style("AREAS", "a|b").is_err());
    // Another program writes it as it was typed.
    let cad = doc.cad_mut();
    cad.set_drawing_variable(CURRENT, "areas");
    cad.header.current_table_style_name.clear();
    take_current(cad);
    assert_eq!(doc.current_table_style(), "AREAS");
    for name in ["s.dwg", "s.dxf"] {
        let back = saved(&doc, name);
        assert_eq!(back.table_styles(), ["AREAS", "Standard"], "{name}");
        assert_eq!(back.current_table_style(), "AREAS", "{name}");
    }
}

#[test]
fn only_a_style_nothing_needs_is_deleted() {
    let (mut doc, id) = drawing();
    for name in ["Used", "Current", "Free"] {
        doc.create_table_style(name, None, None).unwrap();
    }
    edit(&mut doc, id, TableEdit::Style("Used".into()));
    doc.set_current_table_style("Current").unwrap();
    assert!(error(doc.delete_table_style("used")).contains("in use"));
    assert!(error(doc.delete_table_style("Current")).contains("cannot be changed"));
    assert!(error(doc.delete_table_style("standard")).contains("cannot be changed"));
    let maps = |doc: &Document| {
        let kept = doc.cad().objects.values();
        kept.filter(|o| matches!(o, ObjectType::DataObject(_)))
            .count()
    };
    let before = maps(&doc);
    doc.delete_table_style("free").unwrap();
    assert_eq!(doc.table_styles(), ["Current", "Standard", "Used"]);
    // With what it kept beside it.
    assert_eq!(maps(&doc), before - 1);
    let named = doc.cad().objects.values().any(|object| match object {
        ObjectType::Dictionary(entries) => entries.get("Free").is_some(),
        _ => false,
    });
    assert!(!named);
    assert!(doc.delete_table_style("Free").is_err());
    for name in ["s.dwg", "s.dxf"] {
        assert_eq!(saved(&doc, name).table_styles().len(), 3, "{name}");
    }
}

#[test]
fn what_a_table_style_writes_and_draws_with_is_in_use() {
    let (mut doc, _) = drawing();
    doc.create_text_style("Fancy", None).unwrap();
    let dashed = crate::Document::parse_linetype_file("*Dashes,_ _\nA,1,-1\n").unwrap();
    doc.load_linetypes(&dashed).unwrap();
    assert!(!doc.text_style_in_use("Fancy"));
    assert!(doc.used_linetypes().is_empty());
    // No table is in it: the style alone needs them.
    let mut wanted = settings(&doc, "Standard");
    wanted.cells[0].text_style = "Fancy".into();
    wanted.cells[1].borders[5].linetype = "Dashes".into();
    doc.create_table_style("Rooms", None, Some(&wanted))
        .unwrap();
    assert!(doc.text_style_in_use("Fancy"));
    assert_eq!(doc.used_linetypes(), ["Dashes"]);
    assert!(doc.delete_text_style("Fancy").is_err());
    assert!(doc.delete_linetype("Dashes").is_err());
    doc.rename_text_style("Fancy", "Plain").unwrap();
    assert_eq!(settings(&doc, "Rooms").cells[0].text_style, "Plain");
    for version in [DxfVersion::AC1021, DxfVersion::AC1032] {
        doc.cad_mut().version = version;
        for name in ["s.dwg", "s.dxf"] {
            let back = saved(&doc, name);
            assert_eq!(settings(&back, "Rooms"), settings(&doc, "Rooms"));
            assert!(back.text_style_in_use("Plain"));
            // What was read is not written over the new name.
            let mut again = back;
            again.rename_text_style("Plain", "Bold").unwrap();
            let again = saved(&again, name);
            assert_eq!(settings(&again, "Rooms").cells[0].text_style, "Bold");
        }
    }
    // One of an older program, which has its rows alone.
    for object in doc.cad_mut().objects.values_mut() {
        if let ObjectType::TableStyle(own) = object {
            own.modern_overrides.clear();
        }
    }
    assert!(doc.text_style_in_use("Plain"));
}

#[test]
fn a_table_ours_does_not_draw_keeps_its_block() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "9");
    crate::table_edit::tests::change(&mut doc, id, |t| t.rows[2].cells[0].rotation = 0.7);
    let before = table(&doc, id).clone();
    let mut wanted = settings(&doc, "Standard");
    wanted.cells[2].height = 12.0;
    doc.change_table_style("Standard", &wanted).unwrap();
    assert_eq!(*table(&doc, id), before);
}
