//! Rows numbered one after another (ADR 0069 7c2).

use acadrust::entities::table::{CellRange, CellStateFlags};

use super::*;
use crate::EntityId;
use crate::cell_text::{NumberFormat, NumberKind};
use crate::formula::CellFunction;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{alignment, change, drawing, edit, fails, says, write};
use crate::table_format::CellFormat;

fn numbers(cells: CellBox) -> TableEdit {
    TableEdit::Number {
        cells,
        heading: "No.".to_owned(),
    }
}

fn typed(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

/// The table of `table_edit_tests`, a title, a header and `1 2 3` and
/// `4 5 6`, with an empty column before them.
fn with_a_column() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    let column = TableEdit::InsertColumns {
        column: 0,
        count: 1,
        after: false,
    };
    edit(&mut doc, id, column);
    (doc, id)
}

fn rows(at: usize, count: usize, after: bool) -> TableEdit {
    TableEdit::InsertRows {
        row: at,
        count,
        after,
    }
}

#[test]
fn from_one_empty_cell_down_to_the_last() {
    let (mut doc, id) = with_a_column();
    write(&mut doc, id, 1, 0, "");
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    write(&mut doc, id, 4, 0, "");
    edit(&mut doc, id, numbers([2, 0, 2, 0]));
    assert_eq!(says(&doc, id)[2..4], ["1 1 2 3", "2 4 5 6"]);
    assert_eq!(typed(&doc, id, 1, 0), "No.");
    assert_eq!(typed(&doc, id, 4, 0), "", "the total is no item");
    assert_eq!(typed(&doc, id, 3, 0), "=SERIAL()");
    // Again it is the same.
    assert!(!doc.edit_table(id, &numbers([3, 0, 3, 0])).unwrap());
    // A column that says something is not lost, and its heading stays.
    let why = fails(&mut doc, id, numbers([2, 1, 2, 1]));
    assert!(why.contains("says something already"), "{why}");
    write(&mut doc, id, 1, 0, "Item");
    edit(&mut doc, id, numbers([0, 0, 0, 0]));
    assert_eq!(typed(&doc, id, 1, 0), "Item");
}

#[test]
fn those_selected_take_numbers_whatever_they_said() {
    let (mut doc, id) = drawing();
    let money = NumberFormat {
        kind: NumberKind::Currency,
        before: "S/ ".to_owned(),
        ..NumberFormat::default()
    };
    let format = CellFormat::Number(Some(money));
    edit(&mut doc, id, TableEdit::Format([2, 1, 3, 1], format));
    edit(&mut doc, id, numbers([0, 1, 3, 2]));
    assert_eq!(says(&doc, id)[2..], ["1 1 3", "4 2 6"], "a number alone");
    let why = fails(&mut doc, id, numbers([0, 0, 1, 0]));
    assert!(why.contains("no data rows"), "{why}");
    // A merged cell counts once, and what is locked stays.
    let (mut doc, id) = with_a_column();
    change(&mut doc, id, |table| {
        table.merge_cells(CellRange::new(2, 0, 3, 0));
    });
    edit(&mut doc, id, numbers([2, 0, 3, 0]));
    assert_eq!(typed(&doc, id, 2, 0), "=SERIAL()");
    let table = doc.table_of_cells(id).unwrap();
    assert_eq!(
        table.rows[3].cells[0].text_value(),
        "",
        "nor the one hidden"
    );
    let (mut doc, id) = with_a_column();
    change(&mut doc, id, |table| {
        table.rows[3].cells[0].state = CellStateFlags::CONTENT_LOCKED;
    });
    let why = fails(&mut doc, id, numbers([2, 0, 3, 0]));
    assert!(why.contains("locked"), "{why}");
    assert_eq!(typed(&doc, id, 2, 0), "", "nothing changed");
}

#[test]
fn a_number_is_centered_where_the_format_is_not_locked() {
    let (mut doc, id) = with_a_column();
    let left = TableEdit::Align {
        cells: [2, 0, 3, 0],
        across: Some(CellSide::Start),
        up: Some(CellSide::End),
    };
    edit(&mut doc, id, left);
    change(&mut doc, id, |table| {
        table.rows[3].cells[0].state = CellStateFlags::FORMAT_LOCKED;
    });
    edit(&mut doc, id, numbers([2, 0, 2, 0]));
    assert_eq!(says(&doc, id)[2..], ["1 1 2 3", "2 4 5 6"]);
    assert_eq!([2, 3].map(|row| alignment(&doc, id, row, 0)), [8, 7]);
}

#[test]
fn only_an_empty_free_header_takes_the_heading() {
    let (mut doc, id) = with_a_column();
    change(&mut doc, id, |table| {
        table.rows[1].cells[0].state = CellStateFlags::CONTENT_LOCKED;
    });
    edit(&mut doc, id, numbers([2, 0, 2, 0]));
    assert_eq!(typed(&doc, id, 1, 0), "");
    // Merged with the one beside it, its first cell speaks for both.
    let (mut doc, id) = with_a_column();
    write(&mut doc, id, 2, 1, "");
    write(&mut doc, id, 3, 1, "");
    change(&mut doc, id, |table| {
        table.merge_cells(CellRange::new(1, 0, 1, 1));
    });
    edit(&mut doc, id, numbers([2, 1, 2, 1]));
    assert_eq!(typed(&doc, id, 3, 1), "=SERIAL()");
    let under = |doc: &Document| {
        let table = doc.table_of_cells(id).unwrap();
        table.rows[1].cells[1].text_value().to_owned()
    };
    assert_ne!(under(&doc), "No.");
    // Under a title alone, it says nothing.
    let (mut doc, id) = with_a_column();
    edit(&mut doc, id, TableEdit::RemoveRows(1, 1));
    write(&mut doc, id, 0, 0, "");
    edit(&mut doc, id, numbers([1, 0, 1, 0]));
    assert_eq!(typed(&doc, id, 0, 0), "", "a title is no heading");
}

#[test]
fn a_row_put_beside_a_numbered_one_takes_its_number() {
    let (mut doc, id) = with_a_column();
    edit(&mut doc, id, numbers([2, 0, 2, 0]));
    let column = |doc: &Document| -> Vec<String> {
        let all = doc.table_grid(id).unwrap().rows.len() - 1;
        (2..all)
            .map(|row| says(doc, id)[row].split(' ').next().unwrap().to_owned())
            .collect()
    };
    edit(&mut doc, id, rows(2, 2, true));
    assert_eq!(column(&doc), ["1", "2", "3", "4"]);
    edit(&mut doc, id, rows(2, 1, false));
    // Under the header it is like the first one.
    edit(&mut doc, id, rows(1, 1, true));
    assert_eq!(column(&doc), ["1", "2", "3", "4", "5", "6"]);
    // With Tab, at the end.
    doc.set_table_cells(id, &[], true).unwrap();
    assert_eq!(column(&doc).len(), 7);
    assert_eq!(column(&doc)[6], "7");
    // Pasted past the end.
    let clip = doc.copy_table_cells(id, [2, 1, 4, 1]).unwrap();
    edit(&mut doc, id, TableEdit::Paste([7, 1, 7, 1], Box::new(clip)));
    assert_eq!(column(&doc).last().unwrap(), "8");
    // Totals number nothing, and a row put over one does.
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    assert_eq!(column(&doc).last().unwrap(), "Total");
    let last = 2 + column(&doc).len() - 1;
    edit(&mut doc, id, rows(last, 1, false));
    assert_eq!(column(&doc)[last - 2..], ["9", "Total"]);
}

#[test]
fn what_uses_the_number_is_no_running_number() {
    let (mut doc, id) = with_a_column();
    write(&mut doc, id, 3, 0, "=SERIAL()*10");
    edit(&mut doc, id, rows(3, 1, true));
    assert_eq!(typed(&doc, id, 4, 0), "");
}

#[test]
fn the_greatest_and_the_least_are_totals_too() {
    let (mut doc, id) = drawing();
    edit(
        &mut doc,
        id,
        TableEdit::Total([2, 0, 3, 2], CellFunction::Max),
    );
    assert_eq!(says(&doc, id)[4], "4 5 6");
    assert_eq!(typed(&doc, id, 4, 0), "=MAX(A3:A4)");
    assert_eq!(doc.table_totals(id).unwrap().total, Some(4));
    edit(
        &mut doc,
        id,
        TableEdit::Total([4, 0, 4, 0], CellFunction::Min),
    );
    assert_eq!(says(&doc, id)[4], "1 5 6");
    edit(
        &mut doc,
        id,
        TableEdit::Total([4, 0, 4, 2], CellFunction::Sum),
    );
    assert_eq!(says(&doc, id)[4], "5 7 9");
    // Those AutoCAD has are fields again, and the others are ours.
    let own = |doc: &Document| {
        let table = doc.table_of_cells(id).unwrap();
        table.rows[4].cells[0].custom_data_items.len()
    };
    assert_eq!(own(&doc), 0);
    edit(
        &mut doc,
        id,
        TableEdit::Total([4, 0, 4, 0], CellFunction::Max),
    );
    assert!(own(&doc) > 0);
}

#[test]
fn a_table_s_formulas_are_told_as_they_were_written() {
    let (mut doc, id) = drawing();
    assert_eq!(doc.table_formulas(id).unwrap(), []);
    write(&mut doc, id, 2, 2, "=sum(a3:b3)");
    write(&mut doc, id, 3, 0, "=IF(A3>0;\"a;b\";2)");
    let told = [
        (2, 2, "=SUM(A3:B3)".to_owned()),
        (3, 0, "=IF(A3>0,\"a;b\",2)".to_owned()),
    ];
    assert_eq!(doc.table_formulas(id).unwrap(), told);
}

#[test]
fn an_example_is_worked_out_with_no_table() {
    let (doc, _) = drawing();
    let cells = [["Ground floor", "24.50"], ["Upper floor", "10"]];
    let cells = cells.map(|row| row.map(str::to_owned).to_vec());
    for (formula, gives) in [
        ("=SUM(B1:B2)", "34.5"),
        ("=IF(B1>20,\"Large\",\"Normal\")", "Large"),
        ("=UPPER(A2)", "UPPER FLOOR"),
        ("=SERIAL()", "1"),
        ("=1=1", "TRUE"),
        ("=DATE(2027,3,15)", "15/03/2027"),
        ("=C9", "####"),
        ("=C9+1", "####"),
        ("=COUNTA(B1:B9)", "9"),
        ("=NOTHING(", "####"),
        ("", "####"),
    ] {
        assert_eq!(doc.work_out(formula, &cells, &[]), gives, "{formula}");
    }
}
