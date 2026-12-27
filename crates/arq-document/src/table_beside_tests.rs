use super::*;
use crate::entity::EntityId;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{change, drawing, edit, table, write};
use crate::table_flow::{Fitting, Flow};
use crate::table_format::CellFormat;
use crate::translate::handle;

const MAX: &str = "=MAX(A3:A4)";
const SECOND: &str = "=ROUND(B3/3,1)";

/// The table of `table_edit_tests` with two formulas AutoCAD cannot read, in
/// the last two cells of its third row, and a text in one line under them.
fn kept_table() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 2, MAX);
    write(&mut doc, id, 3, 2, SECOND);
    let line = CellFormat::Fitting(Fitting::Line);
    edit(&mut doc, id, TableEdit::Format([3, 1, 3, 1], line));
    (doc, id)
}

/// `doc` as another program leaves it, its cells' custom data dropped and
/// then `more` done to the table, opened again.
fn dropped(doc: &Document, id: EntityId, more: impl FnOnce(&mut Table)) -> Document {
    let mut other = doc.snapshot();
    change(&mut other, id, |table| {
        for cell in table.rows.iter_mut().flat_map(|row| &mut row.cells) {
            cell.custom_data_items.clear();
        }
        more(table);
    });
    Document::from_engine(CadDocument::clone(other.cad()))
}

fn typed(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn fitting(doc: &Document, id: EntityId) -> Fitting {
    doc.table_cell(id, 3, 1).unwrap().flow.fitting
}

fn has_record(doc: &Document, id: EntityId) -> bool {
    doc.cad().xrecord(handle(id), KEY).is_some()
}

#[test]
fn what_another_program_drops_comes_back() {
    let (doc, id) = kept_table();
    let mut read = dropped(&doc, id, |_| {});
    assert_eq!(typed(&read, id, 2, 2), MAX);
    assert_eq!(typed(&read, id, 3, 2), SECOND);
    assert_eq!(fitting(&read, id), Fitting::Line);
    // Alive: they follow the cells they name.
    write(&mut read, id, 2, 0, "9");
    assert_eq!(read.table_cell(id, 2, 2).unwrap().shown, "9");
}

#[test]
fn a_cell_changed_there_says_what_it_shows() {
    let (doc, id) = kept_table();
    let read = dropped(&doc, id, |table| table.rows[2].cells[2].set_text("7"));
    assert_eq!(typed(&read, id, 2, 2), "7");
    assert_eq!(typed(&read, id, 3, 2), SECOND);
}

#[test]
fn a_table_of_another_size_takes_nothing_back() {
    let (doc, id) = kept_table();
    let read = dropped(&doc, id, |table| {
        table.rows.pop();
    });
    let cells = |doc: &Document| {
        let rows = &table(doc, id).rows;
        rows.iter()
            .flat_map(|row| &row.cells)
            .map(|cell| ours(cell).count())
            .sum::<usize>()
    };
    assert_eq!(cells(&read), 0);
    assert_eq!(cells(&dropped(&doc, id, |_| {})), 5);
}

#[test]
fn what_is_left_in_the_cells_is_what_counts() {
    // AutoCAD keeps it, and here took one of them away.
    let (doc, id) = kept_table();
    let mut other = doc.snapshot();
    change(&mut other, id, |table| {
        table.rows[2].cells[2].custom_data_items.clear();
    });
    let read = Document::from_engine(CadDocument::clone(other.cad()));
    assert_eq!(typed(&read, id, 2, 2), "4");
    assert_eq!(typed(&read, id, 3, 2), SECOND);
}

#[test]
fn a_record_not_as_ours_is_passed_over() {
    let (mut doc, id) = kept_table();
    let pair = |name: &str, value: &str| (name.to_owned(), value.to_owned());
    let odd = [
        pair(SIZE, "4 3"),
        pair("ARQSTUDIOCAD_FORMULA", "=1"),
        pair(CELL, "2"),
        pair("ARQSTUDIOCAD_FORMULA", "=2"),
        pair(CELL, "90 1"),
        pair("ARQSTUDIOCAD_FORMULA", "=3"),
        pair(CELL, "2 0"),
        pair("OTHER", "=4"),
        pair("ARQSTUDIOCAD_TEXTFLOW", "shrink"),
    ];
    let record = doc.cad_mut().ensure_xrecord(handle(id), KEY);
    let Some(ObjectType::XRecord(xrecord)) = doc.cad_mut().objects.get_mut(&record) else {
        panic!("a record");
    };
    write_pairs(xrecord, odd);
    let read = dropped(&doc, id, |_| {});
    let found: Vec<_> = table(&read, id)
        .rows
        .iter()
        .flat_map(|row| &row.cells)
        .filter(|cell| ours(cell).next().is_some())
        .collect();
    assert_eq!(found.len(), 1);
    assert_eq!(found[0].custom_data_items.len(), 1);
    assert_eq!(Flow::of(found[0]).fitting, Fitting::Shrink);
}

#[test]
fn the_record_goes_with_the_last_of_them_and_undo_brings_it_back() {
    let (mut doc, id) = kept_table();
    assert!(has_record(&doc, id));
    edit(
        &mut doc,
        id,
        TableEdit::Format([0, 0, 3, 2], CellFormat::Clear),
    );
    doc.begin_change().unwrap();
    let texts = [(2, 2, "3".to_owned()), (3, 2, "6".to_owned())];
    doc.set_table_cells(id, &texts, false).unwrap();
    let mut done = doc.commit_change().unwrap();
    assert!(!has_record(&doc, id));
    doc.undo_change(&mut done).unwrap();
    assert_eq!(typed(&dropped(&doc, id, |_| {}), id, 2, 2), MAX);
}

#[test]
fn it_follows_its_cells_and_a_copy_has_its_own() {
    let (mut doc, id) = kept_table();
    let copy = doc.copy_entity(id).unwrap();
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    let read = dropped(&doc, id, |_| {});
    assert_eq!(typed(&read, id, 2, 2), "=ROUND(#REF!/3,1)");
    let read = dropped(&doc, copy, |_| {});
    assert_eq!(typed(&read, copy, 2, 2), MAX);
}
