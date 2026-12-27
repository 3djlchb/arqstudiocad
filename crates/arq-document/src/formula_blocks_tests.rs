//! Blocks in the formulas of a table (ADR 0069 7c3).

use acadrust::entities::Table;
use acadrust::{EntityType, Handle};
use arq_geometry::{Line, Point2};

use super::*;
use crate::EntityId;
use crate::block_data::Money;
use crate::change::Change;
use crate::entity::PlanGeometry;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{edit, read_back, says, write};
use crate::table_formulas::shown_block;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// Makes block `name`, a line `long`, with `data`; not placed.
fn block(doc: &mut Document, name: &str, long: f64, data: BlockData) {
    let layer = doc.current_layer().id();
    let line = Line::new(p(0.0, 0.0), p(long, long)).unwrap();
    let id = doc
        .add_entity(PlanGeometry::new(line.into()), layer)
        .unwrap();
    let placed = doc.create_block(name, p(0.0, 0.0), &[id]).unwrap();
    doc.delete_entity(placed).unwrap();
    doc.set_block_data(name, &data).unwrap();
}

fn door() -> BlockData {
    BlockData {
        code: "P1".to_owned(),
        category: "Joinery".to_owned(),
        subcategory: "Doors".to_owned(),
        kind: "Door".to_owned(),
        model: "Flush".to_owned(),
        material: " Pine ".to_owned(),
        supplier: "Timbers".to_owned(),
        cost: Some(Money::parse("850.50", 2, "USD").unwrap()),
    }
}

/// Three doors placed and a window that is not, and the table of the edit
/// tests: a title, a header, and `1 2 3` and `4 5 6`.
fn drawing() -> (Document, EntityId) {
    let (mut doc, id) = crate::table_edit::tests::drawing();
    block(&mut doc, "Door-100", 100.0, door());
    block(&mut doc, "Window", 50.0, BlockData::default());
    for x in 0..3 {
        place(&mut doc, "Door-100", f64::from(x));
    }
    (doc, id)
}

fn place(doc: &mut Document, name: &str, x: f64) -> EntityId {
    doc.insert_block(name, p(1000.0 + x, 0.0), 1.0, 0.0)
        .unwrap()
}

fn table(doc: &Document, id: EntityId) -> &Table {
    doc.table_of_cells(id).unwrap()
}

/// The block the cell at `row` and `column` draws.
fn draws(doc: &Document, id: EntityId, row: usize, column: usize) -> Option<String> {
    shown_block(doc.cad(), &table(doc, id).rows[row].cells[column]).map(str::to_owned)
}

/// The references the table's block holds: the name of each and its scale.
fn pictures(doc: &Document, id: EntityId) -> Vec<(String, f64)> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    doc.cad()
        .entities_in_block(&record.name)
        .filter_map(|e| match e {
            EntityType::Insert(i) => Some((i.block_name.clone(), i.x_scale())),
            _ => None,
        })
        .collect()
}

fn has_nothing_of_a_block(doc: &Document, id: EntityId, row: usize, column: usize) -> bool {
    let cell = &table(doc, id).rows[row].cells[column];
    !crate::table_block::shows_block(cell) && !cell.auto_fit
}

/// What the table's block is made of, by its handles.
fn made(doc: &Document, id: EntityId) -> Vec<Handle> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    let entities = doc.cad().entities_in_block(&record.name);
    entities.map(|e| e.common().handle).collect()
}

/// One change, with what depends on it made again in it.
fn change(doc: &mut Document, f: impl FnOnce(&mut Document)) -> Change {
    doc.begin_change().unwrap();
    f(doc);
    doc.regenerate_dependents().unwrap();
    doc.commit_change().unwrap()
}

#[test]
fn a_formula_knows_the_blocks_and_their_data() {
    let (doc, _) = drawing();
    let known = [KnownBlock {
        name: "Door-100".to_owned(),
        data: door(),
        count: 4,
    }];
    let cells = [vec!["door-100".to_owned(), "Material".to_owned()]];
    for (formula, gives) in [
        ("=BLOCK(\"Door-100\")", "Door-100"),
        ("=block(a1)", "Door-100"),
        ("=BLOCK(\"Window\")", "####"),
        ("=BLOCK(\"\")", "####"),
        ("=BLOCK(5)", "####"),
        ("=BLOCK.COUNT(\" DOOR-100 \")", "4"),
        ("=BLOCK.COUNT(BLOCK(\"Door-100\"))*2", "8"),
        ("=BLOCK.DATA(A1,\"Name\")", "Door-100"),
        ("=BLOCK.DATA(A1,\"code\")", "P1"),
        ("=BLOCK.DATA(A1,\"Type\")", "Door"),
        ("=BLOCK.DATA(A1,\"Category\")", "Joinery"),
        ("=BLOCK.DATA(A1,\"Subcategory\")", "Doors"),
        ("=BLOCK.DATA(A1,\"Model\")", "Flush"),
        ("=BLOCK.DATA(A1,B1)", "Pine"),
        ("=BLOCK.DATA(A1,\"Supplier\")", "Timbers"),
        ("=BLOCK.DATA(A1,\"Cost\")", "850.50"),
        ("=BLOCK.DATA(A1,\"Cost\")*BLOCK.COUNT(A1)", "3402.00"),
        ("=BLOCK.DATA(A1,\"Quantity\")", "####"),
        ("=BLOCK.DATA(A1,\"Picture\")", "####"),
        ("=BLOCK.DATA(A1,\"\")", "####"),
        // A block is a text for the other functions.
        ("=BLOCK(A1)&\"!\"", "Door-100!"),
        ("=BLOCK(A1)=A1", "TRUE"),
        ("=BLOCK(A1)>\"Desk\"", "TRUE"),
        ("=BLOCK(A1)+1", "####"),
        ("=UPPER(BLOCK(A1))", "DOOR-100"),
        ("=IF(A1=\"x\",\"\",BLOCK(A1))", "Door-100"),
        ("=AND(BLOCK(A1))", "####"),
    ] {
        assert_eq!(doc.work_out(formula, &cells, &known), gives, "{formula}");
    }
    let bare = [KnownBlock {
        data: BlockData::default(),
        ..known[0].clone()
    }];
    for name in ["Type", "Cost"] {
        let formula = format!("=\"[\"&BLOCK.DATA(A1,\"{name}\")&\"]\"");
        assert_eq!(doc.work_out(&formula, &cells, &bare), "[]", "{name}");
    }
}

#[test]
fn the_data_are_called_as_the_user_does_too() {
    let (mut doc, id) = drawing();
    doc.set_calculation(Calculation {
        data: vec![
            ("Código".to_owned(), "code".to_owned()),
            ("Costo".to_owned(), "cost".to_owned()),
        ],
        ..Calculation::default()
    });
    for (word, gives) in [("codigo", "P1"), ("COSTO", "850.50"), ("Cost", "850.50")] {
        write(
            &mut doc,
            id,
            2,
            0,
            &format!("=BLOCK.DATA(\"Door-100\",\"{word}\")"),
        );
        assert_eq!(doc.table_cell(id, 2, 0).unwrap().shown, gives, "{word}");
    }
}

#[test]
fn a_cell_draws_its_block_and_others_take_its_data() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=block(\"door-100\")");
    assert_eq!(draws(&doc, id, 2, 0).as_deref(), Some("Door-100"));
    assert_eq!(pictures(&doc, id).len(), 1);
    let cell = doc.table_cell(id, 2, 0).unwrap();
    assert_eq!(cell.text, "=BLOCK(\"door-100\")");
    let again = [(2, 0, "=BLOCK(\"door-100\")".to_owned())];
    assert!(
        !doc.set_table_cells(id, &again, false).unwrap(),
        "it says so"
    );
    assert_eq!((cell.shown.as_str(), cell.hold), ("", None));
    assert_eq!(cell.block.as_deref(), Some("Door-100"));
    write(&mut doc, id, 2, 1, "=BLOCK.DATA(A3,\"Type\")");
    write(&mut doc, id, 2, 2, "=BLOCK.COUNT(A3)");
    assert_eq!(says(&doc, id)[2], ". Door 3");
    // What names a cell with a block has it too, and one put by AutoCAD is
    // as good.
    write(&mut doc, id, 3, 0, "=A3");
    assert_eq!(draws(&doc, id, 3, 0).as_deref(), Some("Door-100"));
    crate::table_edit::tests::change(&mut doc, id, |table| {
        table.rows[2].cells[0].custom_data_items.clear();
    });
    write(&mut doc, id, 3, 1, "=BLOCK.DATA(A3,\"Code\")");
    assert_eq!(doc.table_cell(id, 3, 1).unwrap().shown, "P1");
    // Another block, a text and an error in its place.
    write(&mut doc, id, 3, 0, "=BLOCK(\"Window\")");
    assert_eq!(draws(&doc, id, 3, 0).as_deref(), Some("Window"));
    write(&mut doc, id, 3, 0, "=BLOCK(\"Gone\")");
    assert_eq!(draws(&doc, id, 3, 0), None);
    assert_eq!(doc.table_cell(id, 3, 0).unwrap().shown, "####");
    write(&mut doc, id, 3, 0, "=BLOCK(\"Window\")");
    write(&mut doc, id, 3, 0, "plain");
    assert_eq!(draws(&doc, id, 3, 0), None);
    assert_eq!(doc.table_cell(id, 3, 0).unwrap().text, "plain");
    // Emptied, one with nothing of its own has nothing of a block either.
    crate::table_edit::tests::change(&mut doc, id, |table| {
        let content = &mut table.rows[2].cells[0].contents[0];
        (content.format_property_flags, content.format_override_flags) = (0, 0);
    });
    write(&mut doc, id, 2, 0, "");
    assert!(has_nothing_of_a_block(&doc, id, 2, 0));
    assert!(has_nothing_of_a_block(&doc, id, 3, 0));
}

#[test]
fn a_block_keeps_its_turn_when_it_is_worked_out_again() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
    crate::table_edit::tests::change(&mut doc, id, |table| {
        let cell = &mut table.rows[2].cells[0];
        cell.auto_fit = false;
        cell.contents[0].scale = 0.05;
    });
    write(&mut doc, id, 3, 2, "7");
    let cell = &table(&doc, id).rows[2].cells[0];
    assert!(!cell.auto_fit && (cell.contents[0].scale - 0.05).abs() < 1e-12);
}

#[test]
fn the_table_follows_the_blocks_in_the_change_that_touches_them() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
    write(&mut doc, id, 2, 1, "=BLOCK.DATA(A3,\"Material\")");
    write(&mut doc, id, 2, 2, "=BLOCK.COUNT(A3)");
    let row = |doc: &Document| says(doc, id)[2].clone();
    assert_eq!(row(&doc), ". Pine 3");
    let mut first = change(&mut doc, |doc| {
        place(doc, "Door-100", 9.0);
    });
    assert_eq!(row(&doc), ". Pine 4");
    // Undone in one step, and followed after it.
    doc.undo_change(&mut first).unwrap();
    assert_eq!(row(&doc), ". Pine 3");
    change(&mut doc, |doc| {
        let data = BlockData {
            material: "Oak".to_owned(),
            ..door()
        };
        doc.set_block_data("Door-100", &data).unwrap();
    });
    assert_eq!(row(&doc), ". Oak 3");
    // Its drawing, twice as large, is fitted anew.
    let before = pictures(&doc, id);
    draw_again(&mut doc);
    let after = pictures(&doc, id);
    assert_eq!(after.len(), 1);
    assert!((after[0].1 * 2.0 - before[0].1).abs() < 1e-9);
    // What is not of the blocks changes nothing in it, nor what says the same.
    let same = made(&doc, id);
    change(&mut doc, |doc| {
        place(doc, "Window", 9.0);
    });
    change(&mut doc, |doc| {
        let layer = doc.current_layer().id();
        let line = Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
        doc.add_entity(PlanGeometry::new(line.into()), layer)
            .unwrap();
    });
    assert_eq!(made(&doc, id), same);
}

/// Draws a line twice as long in `Door-100`.
fn draw_again(doc: &mut Document) {
    change(doc, |doc| {
        let mut editor = doc.block_editor("Door-100").unwrap();
        let layer = editor.current_layer().id();
        let line = Line::new(p(0.0, 0.0), p(200.0, 200.0)).unwrap();
        editor
            .add_entity(PlanGeometry::new(line.into()), layer)
            .unwrap();
        doc.replace_block_contents("Door-100", &editor).unwrap();
    });
}

#[test]
fn a_formula_that_shows_the_block_of_another_cell_follows_it() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
    write(&mut doc, id, 3, 0, "=A3");
    // As AutoCAD puts it: no function of blocks is left.
    let alone = |doc: &mut Document, row: usize| {
        crate::table_edit::tests::change(doc, id, |table| {
            table.rows[row].cells[0].custom_data_items.clear();
        });
    };
    alone(&mut doc, 2);
    let before = pictures(&doc, id);
    draw_again(&mut doc);
    let after = pictures(&doc, id);
    assert_eq!((before.len(), after.len()), (2, 2));
    assert!((after[1].1 * 2.0 - before[1].1).abs() < 1e-9);
    // With no formula, it is not ours to follow.
    alone(&mut doc, 3);
    let same = made(&doc, id);
    draw_again(&mut doc);
    assert_eq!(made(&doc, id), same);
}

#[test]
fn a_formula_draws_what_it_comes_to_give() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 1, "Door-100");
    write(
        &mut doc,
        id,
        2,
        0,
        "=IF(B3=\"\",\"none\",IF(B3=\"no\",1/0,BLOCK(B3)))",
    );
    assert_eq!(draws(&doc, id, 2, 0).as_deref(), Some("Door-100"));
    let scale = pictures(&doc, id)[0].1;
    write(&mut doc, id, 2, 1, "Window");
    assert_eq!(draws(&doc, id, 2, 0).as_deref(), Some("Window"));
    let shown = pictures(&doc, id);
    assert_eq!(shown.len(), 1);
    assert!((shown[0].1 - 2.0 * scale).abs() < 1e-9, "fitted anew");
    for (text, shows) in [("", "none"), ("no", "####")] {
        write(&mut doc, id, 2, 1, text);
        assert_eq!(draws(&doc, id, 2, 0), None);
        assert_eq!(doc.table_cell(id, 2, 0).unwrap().shown, shows);
        assert_eq!(pictures(&doc, id).len(), 0);
        assert!(has_nothing_of_a_block(&doc, id, 2, 0));
        write(&mut doc, id, 2, 1, "Window");
        assert_eq!(pictures(&doc, id).len(), 1);
    }
}

#[test]
fn a_block_renamed_is_named_so_in_the_formulas() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"door-100\")");
    write(&mut doc, id, 2, 1, "=BLOCK.DATA(A3,\"Name\")");
    write(
        &mut doc,
        id,
        2,
        2,
        "=BLOCK.COUNT(\"Door-100\")&\"Door-100\"",
    );
    write(&mut doc, id, 3, 0, "=BLOCK(\"Window\")");
    change(&mut doc, |doc| {
        doc.rename_block("Door-100", "Gate").unwrap();
    });
    assert_eq!(draws(&doc, id, 2, 0).as_deref(), Some("Gate"));
    let text = |row, column| doc.table_cell(id, row, column).unwrap().text;
    assert_eq!(text(2, 0), "=BLOCK(\"Gate\")");
    assert_eq!(text(2, 2), "=BLOCK.COUNT(\"Gate\")&\"Door-100\"");
    assert_eq!(text(3, 0), "=BLOCK(\"Window\")");
    assert_eq!(says(&doc, id)[2], ". Gate 3Door-100");
}

#[test]
fn a_file_keeps_the_block_and_its_formula() {
    let made = || {
        let (mut doc, id) = drawing();
        write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
        write(&mut doc, id, 2, 1, "=BLOCK.COUNT(A3)");
        (doc, id)
    };
    read_back(made, |back, id, form| {
        assert_eq!(draws(back, id, 2, 0).as_deref(), Some("Door-100"), "{form}");
        let cell = back.table_cell(id, 2, 0).unwrap();
        assert_eq!(cell.text, "=BLOCK(\"Door-100\")", "{form}");
        change(back, |doc| {
            place(doc, "Door-100", 9.0);
        });
        assert_eq!(says(back, id)[2], ". 4 3", "{form}");
    });
}

#[test]
fn a_file_saved_again_has_the_new_name() {
    let made = || {
        let (mut doc, id) = drawing();
        write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
        (doc, id)
    };
    read_back(made, |back, id, form| {
        change(back, |doc| {
            doc.rename_block("Door-100", "Gate").unwrap();
        });
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join(form.split_once(' ').unwrap().1);
        back.save(&path).unwrap();
        let again = Document::open(&path).unwrap();
        let cell = again.table_cell(id, 2, 0).unwrap();
        assert_eq!(cell.text, "=BLOCK(\"Gate\")", "{form}");
        assert_eq!(cell.block.as_deref(), Some("Gate"), "{form}");
        // And where a program that drops what the cells keep looks for it.
        let mut dropped = again.snapshot();
        crate::table_edit::tests::change(&mut dropped, id, |table| {
            for cell in table.rows.iter_mut().flat_map(|row| &mut row.cells) {
                cell.custom_data_items.clear();
            }
        });
        let read = Document::from_engine(acadrust::CadDocument::clone(dropped.cad()));
        let cell = read.table_cell(id, 2, 0).unwrap();
        assert_eq!(cell.text, "=BLOCK(\"Gate\")", "{form}");
    });
}

#[test]
fn a_block_changed_by_another_program_is_what_counts() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
    let window = doc.cad().block_records.get("Window").unwrap().handle;
    crate::table_edit::tests::change(&mut doc, id, |table| {
        table.rows[2].cells[0].contents[0].block_handle = Some(window);
    });
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().text, "");
    write(&mut doc, id, 3, 0, "x");
    assert_eq!(draws(&doc, id, 2, 0).as_deref(), Some("Window"));
}

#[test]
fn copies_and_other_drawings_have_the_formula_too() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=BLOCK(\"Door-100\")");
    write(&mut doc, id, 2, 1, "=BLOCK.COUNT(A3)");
    // Pasted in the row below, it names that row's.
    let clip = Box::new(doc.copy_table_cells(id, [2, 0, 2, 1]).unwrap());
    edit(&mut doc, id, TableEdit::Paste([3, 0, 3, 1], clip.clone()));
    assert_eq!(draws(&doc, id, 3, 0).as_deref(), Some("Door-100"));
    assert_eq!(doc.table_cell(id, 3, 1).unwrap().text, "=BLOCK.COUNT(A4)");
    // A copy of the table follows them as the first one does.
    let copy = doc.copy_entity(id).unwrap();
    change(&mut doc, |doc| {
        place(doc, "Door-100", 9.0);
    });
    for id in [id, copy] {
        assert_eq!(says(&doc, id)[2], ". 4 3");
    }
    // Where there is no such block it is an error, and works once it is.
    let (mut other, there) = crate::table_edit::tests::drawing();
    edit(&mut other, there, TableEdit::Paste([2, 0, 2, 1], clip));
    assert_eq!(says(&other, there)[2], "#### #### 3");
    change(&mut other, |doc| {
        block(doc, "Door-100", 10.0, BlockData::default());
    });
    assert_eq!(says(&other, there)[2], ". 0 3");
    assert_eq!(draws(&other, there, 2, 0).as_deref(), Some("Door-100"));
}

#[test]
fn a_table_inside_a_block_holds_no_block_that_holds_it() {
    let (mut doc, _) = drawing();
    let mut editor = doc.block_editor("Window").unwrap();
    let inside = editor
        .add_table(&crate::TableSpec {
            insertion: p(0.0, 0.0),
            columns: 1,
            column_width: 50.0,
            data_rows: 1,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    write(&mut editor, inside, 2, 0, "=BLOCK(\"Door-100\")");
    doc.replace_block_contents("Window", &editor).unwrap();
    let tables: Vec<Handle> = doc
        .cad()
        .entities_in_block("Window")
        .filter(|e| matches!(e, EntityType::Table(_)))
        .map(|e| e.common().handle)
        .collect();
    let [brought] = tables[..] else {
        panic!("one table");
    };
    assert_eq!(
        draws(&doc, brought.value(), 2, 0).as_deref(),
        Some("Door-100")
    );
    write(&mut editor, inside, 2, 0, "=BLOCK(\"Window\")");
    let error = doc.replace_block_contents("Window", &editor).unwrap_err();
    assert!(error.to_string().contains("cannot hold itself"), "{error}");
}
