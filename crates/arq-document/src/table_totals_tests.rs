use super::*;
use crate::cell_text::{NumberFormat, NumberKind};
use crate::entity::Color;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{change, drawing, edit, fails, read_back, says, table, write};
use crate::table_format::CellFormat;
use crate::table_formulas::lifted;

/// Five rows of doors and windows, in no order but the first two:
///
/// ```text
/// T
/// A B C
/// door 2 10
/// door 3 20
/// window 1 30
/// door 1 40
/// Window 5 50
/// ```
fn schedule() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    let rows = [
        ["door", "2", "10"],
        ["door", "3", "20"],
        ["window", "1", "30"],
        ["door", "1", "40"],
        ["Window", "5", "50"],
    ];
    let more = TableEdit::InsertRows {
        row: 3,
        count: 3,
        after: true,
    };
    edit(&mut doc, id, more);
    let texts: Vec<_> = rows
        .iter()
        .enumerate()
        .flat_map(|(row, cells)| {
            let cells = cells.iter().enumerate();
            cells.map(move |(column, text)| (row + 2, column, (*text).to_owned()))
        })
        .collect();
    doc.set_table_cells(id, &texts, false).unwrap();
    (doc, id)
}

fn by_kind() -> Subtotals {
    Subtotals {
        by: 0,
        function: CellFunction::Sum,
        columns: vec![1, 2],
        sort: true,
        label: "Total {name}".to_owned(),
        total: Some("All".to_owned()),
    }
}

fn give(doc: &mut Document, id: EntityId, new: Subtotals) {
    edit(doc, id, TableEdit::Subtotals(Some(new)));
}

fn typed(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn rows(doc: &Document, id: EntityId) -> (Vec<usize>, Option<usize>) {
    let found = doc.table_totals(id).unwrap();
    let own = TotalRows::of(doc, &lifted(doc.cad(), table(doc, id)));
    assert_eq!(found, own, "read from the drawing, or while it is changed");
    (found.subtotals, found.total)
}

fn insert(row: usize, count: usize, after: bool) -> TableEdit {
    TableEdit::InsertRows { row, count, after }
}

#[test]
fn each_group_has_its_subtotal_and_all_of_them_the_total() {
    let (mut doc, id) = schedule();
    assert_eq!(rows(&doc, id), (vec![], None));
    give(&mut doc, id, by_kind());
    let sorted = [
        "door 2 10",
        "door 3 20",
        "door 1 40",
        "Total door 6 70",
        "Window 5 50",
        "window 1 30",
        "Total Window 6 80",
        "All 12 150",
    ];
    assert_eq!(says(&doc, id)[2..], sorted);
    assert_eq!(typed(&doc, id, 5, 1), "=SUM(B3:B5)");
    assert_eq!(typed(&doc, id, 9, 2), "=SUM(C3:C5,C7:C8)");
    assert_eq!(rows(&doc, id), (vec![5, 8], Some(9)));

    // Given again, with others, those take their place.
    let new = Subtotals {
        function: CellFunction::Average,
        columns: vec![0, 2],
        sort: false,
        total: None,
        ..by_kind()
    };
    give(&mut doc, id, new);
    assert_eq!(says(&doc, id)[5], "Total door . 23.33333333");
    assert_eq!(says(&doc, id)[8], "Total Window . 40");
    assert_eq!(rows(&doc, id), (vec![5, 8], None));
    edit(&mut doc, id, TableEdit::Subtotals(None));
    assert_eq!(says(&doc, id).len(), 7);
    assert_eq!(rows(&doc, id), (vec![], None));
    assert!(!edit(&mut doc, id, TableEdit::Subtotals(None)));
}

#[test]
fn rows_go_in_groups_as_they_are_unless_they_are_sorted() {
    let (mut doc, id) = schedule();
    // One that says nothing is of the one over it.
    write(&mut doc, id, 3, 0, "");
    let new = Subtotals {
        sort: false,
        ..by_kind()
    };
    give(&mut doc, id, new);
    let first: Vec<String> = says(&doc, id)
        .iter()
        .filter(|row| row.starts_with("Total"))
        .cloned()
        .collect();
    let groups = [
        "Total door 5 30",
        "Total window 1 30",
        "Total door 1 40",
        "Total Window 5 50",
    ];
    assert_eq!(first, groups);
    // Sorted, it is at the end, of no group and in the total.
    give(&mut doc, id, by_kind());
    assert_eq!(
        says(&doc, id)[7..],
        ["Total Window 6 80", ". 3 20", "All 12 150"]
    );
    assert_eq!(typed(&doc, id, 9, 1), "=SUM(B3:B4,B6:B7,B9:B9)");
}

#[test]
fn the_total_row_adds_up_the_columns_of_numbers() {
    let (mut doc, id) = schedule();
    let put = |label: &str| TableEdit::TotalRow(Some(label.to_owned()));
    edit(&mut doc, id, put("Total"));
    assert_eq!(says(&doc, id)[7], "Total 12 150");
    assert_eq!(typed(&doc, id, 7, 1), "=SUM(B3:B7)");
    assert_eq!(rows(&doc, id), (vec![], Some(7)));
    // One is enough.
    edit(&mut doc, id, put("Sum"));
    assert_eq!(says(&doc, id).len(), 8);
    assert_eq!(says(&doc, id)[7], "Sum 12 150");
    // Each column takes a function of its own, and it goes on being one.
    edit(
        &mut doc,
        id,
        TableEdit::Total([7, 2, 7, 2], CellFunction::Average),
    );
    assert_eq!(says(&doc, id)[7], "Sum 12 30");
    assert_eq!(rows(&doc, id), (vec![], Some(7)));
    // The first column names it, though it has numbers.
    edit(&mut doc, id, TableEdit::TotalRow(None));
    assert_eq!(says(&doc, id).len(), 7);
    assert!(!edit(&mut doc, id, TableEdit::TotalRow(None)));
    write(&mut doc, id, 2, 0, "1");
    edit(&mut doc, id, put("Total"));
    assert_eq!(says(&doc, id)[7], "Total 12 150");
    // Over subtotals, it adds up the data alone.
    let new = Subtotals {
        total: None,
        ..by_kind()
    };
    write(&mut doc, id, 2, 0, "door");
    give(&mut doc, id, new);
    edit(&mut doc, id, put("Total"));
    assert_eq!(typed(&doc, id, 9, 1), "=SUM(B3:B5,B7:B8)");
    assert_eq!(rows(&doc, id), (vec![5, 8], Some(9)));
}

#[test]
fn numbers_in_the_first_column_alone_are_not_added_up() {
    let (mut doc, id) = schedule();
    for row in 2..7 {
        for (column, text) in ["1", "x", "x"].into_iter().enumerate() {
            write(&mut doc, id, row, column, text);
        }
    }
    let total = TableEdit::TotalRow(Some("Total".to_owned()));
    assert!(fails(&mut doc, id, total).contains("no numbers"));
}

#[test]
fn rows_of_no_group_are_of_the_total_alone() {
    let (mut doc, id) = schedule();
    for row in 4..7 {
        write(&mut doc, id, row, 0, "");
    }
    let mut new = Subtotals {
        total: None,
        ..by_kind()
    };
    give(&mut doc, id, new.clone());
    // The one there is, not the last row, is a subtotal.
    assert_eq!(rows(&doc, id), (vec![4], None));
    new.total = by_kind().total;
    give(&mut doc, id, new);
    assert_eq!(says(&doc, id)[8], "All 12 150");
    assert_eq!(rows(&doc, id), (vec![4], Some(8)));
}

#[test]
fn a_group_is_named_in_one_line_and_its_rows_keep_their_height() {
    let (mut doc, id) = schedule();
    for row in [2, 3, 5] {
        write(&mut doc, id, row, 0, "front\n  door");
    }
    let tall = TableEdit::Sizes {
        columns: Vec::new(),
        rows: vec![(5, 90.0)],
    };
    edit(&mut doc, id, tall);
    give(&mut doc, id, by_kind());
    assert_eq!(typed(&doc, id, 5, 0), "Total front door");
    let high: Vec<bool> = table(&doc, id)
        .rows
        .iter()
        .map(|r| r.height > 80.0)
        .collect();
    assert_eq!(high.iter().position(|high| *high), Some(4));
    assert_eq!(high.iter().filter(|high| **high).count(), 1);
}

#[test]
fn a_range_written_backwards_takes_the_new_rows_too() {
    let (mut doc, id) = schedule();
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    write(&mut doc, id, 7, 1, "=SUM(B7:B3)");
    edit(&mut doc, id, insert(6, 1, true));
    edit(&mut doc, id, insert(2, 1, false));
    assert_eq!(typed(&doc, id, 9, 1), "=SUM(B9:B3)");
}

#[test]
fn how_many_there_are_has_no_format_of_theirs() {
    let (mut doc, id) = schedule();
    let money = NumberFormat {
        kind: NumberKind::Currency,
        decimals: 2,
        thousands: true,
        before: "$ ".to_owned(),
        after: String::new(),
    };
    edit(
        &mut doc,
        id,
        TableEdit::Format([2, 2, 6, 2], CellFormat::Number(Some(money))),
    );
    give(&mut doc, id, by_kind());
    assert_eq!(says(&doc, id)[9], "All 12 $ 150.00");
    let new = Subtotals {
        function: CellFunction::Count,
        ..by_kind()
    };
    give(&mut doc, id, new);
    assert_eq!(says(&doc, id)[9], "All 5 5");
    edit(&mut doc, id, TableEdit::Subtotals(None));
    let all = TableEdit::Total([2, 2, 6, 2], CellFunction::Count);
    edit(&mut doc, id, all);
    assert_eq!(says(&doc, id)[7], ". . 5");
}

#[test]
fn a_row_put_in_a_group_is_of_its_totals() {
    let make = || {
        let (mut doc, id) = schedule();
        give(&mut doc, id, by_kind());
        (doc, id)
    };
    let group = |doc: &Document, at: usize, total: usize| {
        (
            typed(doc, id_of(doc), at, 1),
            typed(doc, id_of(doc), total, 1),
        )
    };
    // After the last of the first group, before the first of the second,
    // over the first one's subtotal, and under it.
    let cases = [
        (insert(4, 2, true), 7, "=SUM(B3:B7)", "=SUM(B3:B7,B9:B10)"),
        (insert(6, 1, false), 9, "=SUM(B7:B9)", "=SUM(B3:B5,B7:B9)"),
        (insert(5, 1, false), 6, "=SUM(B3:B6)", "=SUM(B3:B6,B8:B9)"),
        (insert(5, 1, true), 9, "=SUM(B8:B9)", "=SUM(B3:B5,B8:B9)"),
        (insert(2, 1, false), 6, "=SUM(B3:B6)", "=SUM(B3:B6,B8:B9)"),
        (insert(3, 1, true), 6, "=SUM(B3:B6)", "=SUM(B3:B6,B8:B9)"),
        (insert(9, 1, false), 8, "=SUM(B7:B8)", "=SUM(B3:B5,B7:B8)"),
    ];
    for (put, at, sub, total) in cases {
        let (mut doc, id) = make();
        edit(&mut doc, id, put.clone());
        let last = says(&doc, id)
            .iter()
            .rposition(|row| row.starts_with("All"));
        let found = group(&doc, at, last.unwrap());
        assert_eq!(found, (sub.to_owned(), total.to_owned()), "{put:?}");
        // The same rows of totals, and new ones that are data.
        assert_eq!(doc.table_totals(id).unwrap().subtotals.len(), 2);
    }
    // What the user adds up elsewhere is the user's.
    let (mut doc, id) = make();
    write(&mut doc, id, 2, 0, "=SUM(B4:B5)");
    edit(&mut doc, id, insert(4, 1, true));
    assert_eq!(typed(&doc, id, 2, 0), "=SUM(B4:B5)");
}

fn id_of(doc: &Document) -> EntityId {
    let mut tables = doc.cad().entities();
    tables
        .find(|e| matches!(e, acadrust::EntityType::Table(_)))
        .map(|e| e.common().handle.value())
        .unwrap()
}

#[test]
fn a_new_row_beside_a_total_looks_as_the_data() {
    let (mut doc, id) = schedule();
    give(&mut doc, id, by_kind());
    let fill = |color: u8| CellFormat::Fill(Some(Color::Index(color)));
    edit(&mut doc, id, TableEdit::Format([4, 0, 4, 2], fill(3)));
    edit(&mut doc, id, TableEdit::Format([5, 0, 5, 2], fill(1)));
    for after in [true, false] {
        edit(&mut doc, id, insert(5, 1, after));
    }
    for (row, color) in [(4, 3), (5, 3), (6, 1), (7, 3)] {
        let cell = doc.table_cell(id, row, 0).unwrap();
        assert_eq!(cell.fill, Some(Color::Index(color)), "{row}");
    }
    // The last subtotal is no data either.
    edit(&mut doc, id, TableEdit::Format([10, 0, 10, 2], fill(1)));
    edit(&mut doc, id, insert(11, 1, false));
    assert_eq!(doc.table_cell(id, 11, 0).unwrap().fill, None);
}

#[test]
fn a_group_taken_out_takes_its_subtotal_with_it() {
    let (mut doc, id) = schedule();
    give(&mut doc, id, by_kind());
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(typed(&doc, id, 4, 1), "=SUM(B3:B4)");
    edit(&mut doc, id, TableEdit::RemoveRows(5, 6));
    let left = ["door 3 20", "door 1 40", "Total door 4 60", "All 4 60"];
    assert_eq!(says(&doc, id)[2..], left);
    assert_eq!(typed(&doc, id, 5, 1), "=SUM(B3:B4)");
    edit(&mut doc, id, TableEdit::RemoveRows(2, 3));
    assert_eq!(says(&doc, id), ["T . .", "A B C"]);
    // One that adds nothing up is not left alone in the table.
    let (mut doc, id) = schedule();
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    edit(&mut doc, id, TableEdit::RemoveRows(0, 6));
    assert_eq!(says(&doc, id).len(), 1);
}

#[test]
fn a_row_of_totals_is_known_by_its_formulas() {
    let (mut doc, id) = schedule();
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    let is = |doc: &mut Document, column: usize, text: &str| {
        write(doc, id, 7, column, text);
        rows(doc, id).1.is_some()
    };
    assert!(is(&mut doc, 1, "=AVERAGE(B3,B5:B7)"));
    for other in ["=SUM(B3:B7)*2", "=SUM(C3:C7)", "=SUM(B3:B7,8)", "12", "=B3"] {
        assert!(!is(&mut doc, 1, other), "{other}");
    }
    assert!(is(&mut doc, 1, ""));
    assert!(!is(&mut doc, 2, ""), "it adds nothing up");
    // The header's, or one of rows under it, is none.
    write(&mut doc, id, 1, 1, "=SUM(B1)");
    write(&mut doc, id, 2, 1, "=SUM(B4:B7)");
    write(&mut doc, id, 2, 2, "=SUM(C4:C7)");
    assert_eq!(rows(&doc, id), (vec![], None));
    write(&mut doc, id, 2, 2, "10");
    // Of its own row or one under it, it is no total.
    write(&mut doc, id, 2, 1, "=SUM(B4:B7)");
    assert_eq!(rows(&doc, id), (vec![], None));
}

#[test]
fn sorting_leaves_the_total_and_refuses_the_subtotals() {
    let (mut doc, id) = schedule();
    let sort = |cells: CellBox| TableEdit::Sort {
        cells,
        descending: true,
    };
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    for cells in [[3, 2, 3, 2], [2, 2, 7, 2]] {
        write(&mut doc, id, 2, 2, "60");
        write(&mut doc, id, 3, 2, "70");
        edit(&mut doc, id, sort(cells));
        assert!(says(&doc, id)[2].ends_with(" 70"));
        assert!(says(&doc, id)[7].starts_with("Total 12"));
    }
    give(&mut doc, id, by_kind());
    let why = fails(&mut doc, id, sort([3, 2, 3, 2]));
    assert!(why.contains("rows with subtotals"), "{why}");
    fails(&mut doc, id, sort([4, 2, 6, 2]));
    // Those of one group are.
    edit(&mut doc, id, sort([2, 1, 4, 1]));
    assert_eq!(rows(&doc, id), (vec![5, 8], Some(9)));
}

#[test]
fn what_cannot_be_grouped_is_refused() {
    let (mut doc, id) = schedule();
    let give = |new: Subtotals| TableEdit::Subtotals(Some(new));
    let none = Subtotals {
        columns: vec![0],
        ..by_kind()
    };
    assert!(fails(&mut doc, id, give(none)).contains("no column"));
    let out = Subtotals { by: 3, ..by_kind() };
    fails(&mut doc, id, give(out));
    let out = Subtotals {
        columns: vec![1, 9],
        ..by_kind()
    };
    fails(&mut doc, id, give(out));
    let down = TableEdit::Merge([2, 0, 3, 0], crate::table_edit::MergeHow::All);
    edit(&mut doc, id, down);
    let unsorted = Subtotals {
        sort: false,
        ..by_kind()
    };
    assert!(fails(&mut doc, id, give(unsorted)).contains("cannot be grouped"));
    // Merged across is no matter.
    let (mut doc, id) = schedule();
    let across = TableEdit::Merge([2, 1, 2, 2], crate::table_edit::MergeHow::All);
    edit(&mut doc, id, across);
    edit(&mut doc, id, give(by_kind()));
    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::RemoveRows(2, 3));
    assert!(fails(&mut doc, id, give(by_kind())).contains("no numbers"));
    let total = TableEdit::TotalRow(Some("Total".to_owned()));
    assert!(fails(&mut doc, id, total).contains("no numbers"));
}

#[test]
fn too_many_groups_for_one_formula_are_refused() {
    let mut doc = Document::new();
    let id = doc
        .add_table(&crate::table_made::TableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).unwrap(),
            columns: 2,
            column_width: 50.0,
            data_rows: 900,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    let texts: Vec<_> = (0..900)
        .flat_map(|row| {
            [
                (row + 2, 0, format!("g{row}")),
                (row + 2, 1, "1".to_owned()),
            ]
        })
        .collect();
    doc.set_table_cells(id, &texts, false).unwrap();
    let mut new = Subtotals {
        columns: vec![1],
        ..by_kind()
    };
    let all = TableEdit::Subtotals(Some(new.clone()));
    assert!(fails(&mut doc, id, all).contains("too many groups"));
    new.total = None;
    give(&mut doc, id, new);
    assert_eq!(rows(&doc, id).0.len(), 900);
}

#[test]
fn a_full_table_has_no_room_for_them() {
    let mut doc = Document::new();
    let id = doc
        .add_table(&crate::table_made::TableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).unwrap(),
            columns: 100,
            column_width: 50.0,
            data_rows: MOST_CELLS / 100 - 2,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    write(&mut doc, id, 2, 0, "a");
    write(&mut doc, id, 2, 1, "1");
    let total = TableEdit::TotalRow(Some("Total".to_owned()));
    assert!(fails(&mut doc, id, total).contains("at most"));
    let all = TableEdit::Subtotals(Some(by_kind()));
    assert!(fails(&mut doc, id, all.clone()).contains("at most"));
    // One group and the total: two rows are enough.
    edit(&mut doc, id, TableEdit::RemoveRows(900, 901));
    edit(&mut doc, id, all);
    assert_eq!(rows(&doc, id), (vec![3], Some(999)));
}

#[test]
fn they_are_read_back_in_every_version() {
    let make = || {
        let (mut doc, id) = schedule();
        give(&mut doc, id, by_kind());
        (doc, id)
    };
    read_back(make, |doc, id, what| {
        assert_eq!(rows(doc, id), (vec![5, 8], Some(9)), "{what}");
        write(doc, id, 2, 1, "7");
        assert_eq!(says(doc, id)[9], "All 17 150", "{what}");
    });
}

#[test]
fn they_are_undone_in_one_step() {
    let (mut doc, id) = schedule();
    let before = table(&doc, id).clone();
    doc.begin_change().unwrap();
    give(&mut doc, id, by_kind());
    let mut done = doc.commit_change().unwrap();
    doc.undo_change(&mut done).unwrap();
    assert_eq!(*table(&doc, id), before);
    change(&mut doc, id, |_| {});
    assert_eq!(rows(&doc, id), (vec![], None));
}

#[test]
fn a_column_is_called_as_its_header() {
    let (mut doc, id) = schedule();
    let columns = |doc: &Document| doc.table_columns(id).unwrap();
    let own = |text: &str, numbers: bool| (text.to_owned(), numbers);
    write(&mut doc, id, 1, 2, "Cost");
    assert_eq!(
        columns(&doc),
        [own("A", false), own("B", true), own("Cost", true)]
    );
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    for row in 2..7 {
        write(&mut doc, id, row, 1, "x");
    }
    assert!(!columns(&doc)[1].1, "the total is none of its numbers");
    edit(
        &mut doc,
        id,
        TableEdit::Merge([1, 1, 1, 2], crate::table_edit::MergeHow::All),
    );
    assert_eq!(columns(&doc)[2].0, columns(&doc)[1].0, "one for both");
    // Without one, the title calls none.
    edit(&mut doc, id, TableEdit::RemoveRows(1, 1));
    assert_eq!(columns(&doc)[2], own("", true));
}
