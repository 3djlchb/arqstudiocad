use acadrust::EntityType;
use acadrust::types::DxfVersion;
use arq_geometry::Point2;

use super::*;
use crate::table_made::{RowKind, TableSpec};

const ALL: [DxfVersion; 6] = [
    DxfVersion::AC1015,
    DxfVersion::AC1018,
    DxfVersion::AC1021,
    DxfVersion::AC1024,
    DxfVersion::AC1027,
    DxfVersion::AC1032,
];

/// A table of three columns 50 wide: a title of 11, over them all, a header
/// and two data rows of 9.
///
/// ```text
/// T
/// A B C
/// 1 2 3
/// 4 5 6
/// ```
pub(crate) fn drawing() -> (Document, EntityId) {
    made(None, 3)
}

fn made(row_kinds: Option<[RowKind; 3]>, columns: usize) -> (Document, EntityId) {
    let mut doc = Document::new();
    let id = doc
        .add_table(&TableSpec {
            insertion: Point2::new(100.0, 200.0).unwrap(),
            columns,
            column_width: 50.0,
            data_rows: 2,
            row_lines: 1,
            style: None,
            row_kinds,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    let all = ["A", "B", "C", "1", "2", "3", "4", "5", "6"];
    let mut texts = vec![(0, 0, "T".to_owned())];
    for (at, text) in all.iter().enumerate() {
        if at % 3 < columns {
            texts.push((1 + at / 3, at % 3, (*text).to_owned()));
        }
    }
    doc.set_table_cells(id, &texts, false).unwrap();
    (doc, id)
}

pub(crate) fn table(doc: &Document, id: EntityId) -> &Table {
    doc.table_of_cells(id).unwrap()
}

pub(crate) fn change(doc: &mut Document, id: EntityId, change: impl FnOnce(&mut Table)) {
    match doc.cad_mut().get_entity_mut(handle(id)) {
        Some(EntityType::Table(table)) => change(table),
        other => panic!("{other:?}"),
    }
}

pub(crate) fn edit(doc: &mut Document, id: EntityId, edit: TableEdit) -> bool {
    doc.edit_table(id, &edit).unwrap()
}

pub(crate) fn fails(doc: &mut Document, id: EntityId, edit: TableEdit) -> String {
    let before = table(doc, id).clone();
    let error = doc.edit_table(id, &edit).unwrap_err().to_string();
    assert_eq!(*table(doc, id), before, "{edit:?}");
    error
}

pub(crate) fn write(doc: &mut Document, id: EntityId, row: usize, column: usize, text: &str) {
    doc.set_table_cells(id, &[(row, column, text.to_owned())], false)
        .unwrap();
}

/// What each row says, its cells apart, one with nothing a dot.
pub(crate) fn says(doc: &Document, id: EntityId) -> Vec<String> {
    let text = |cell: &TableCell| match cell.text_value() {
        "" => ".".to_owned(),
        text => text.to_owned(),
    };
    table(doc, id)
        .rows
        .iter()
        .map(|row| row.cells.iter().map(text).collect::<Vec<_>>().join(" "))
        .collect()
}

fn merged(doc: &Document, id: EntityId) -> Vec<CellBox> {
    let mut merged = doc.table_grid(id).unwrap().merged;
    merged.sort_unstable();
    merged
}

fn kinds(doc: &Document, id: EntityId) -> Vec<i32> {
    let table = table(doc, id);
    (0..table.rows.len())
        .map(|row| row_style_id(style_of(doc.cad(), table), table, row))
        .collect()
}

fn rounded(sizes: impl Iterator<Item = f64>) -> Vec<f64> {
    sizes.map(|size| (size * 1e6).round() / 1e6).collect()
}

pub(crate) fn heights(doc: &Document, id: EntityId) -> Vec<f64> {
    rounded(table(doc, id).rows.iter().map(|r| r.height))
}

fn widths(doc: &Document, id: EntityId) -> Vec<f64> {
    rounded(table(doc, id).columns.iter().map(|c| c.width))
}

pub(crate) fn alignment(doc: &Document, id: EntityId, row: usize, column: usize) -> u8 {
    doc.table_cell(id, row, column).unwrap().alignment
}

fn rows(row: usize, count: usize, after: bool) -> TableEdit {
    TableEdit::InsertRows { row, count, after }
}

fn columns(column: usize, count: usize, after: bool) -> TableEdit {
    TableEdit::InsertColumns {
        column,
        count,
        after,
    }
}

fn to(cells: CellBox, across: Option<CellSide>, up: Option<CellSide>) -> TableEdit {
    TableEdit::Align { cells, across, up }
}

/// The table saved and opened again in every version, as a DWG and a DXF.
pub(crate) fn read_back(
    make: impl Fn() -> (Document, EntityId),
    check: impl Fn(&mut Document, EntityId, &str),
) {
    for version in ALL {
        let (mut doc, id) = make();
        doc.cad_mut().version = version;
        let dir = tempfile::tempdir().unwrap();
        for name in ["table.dwg", "table.dxf"] {
            // Its table style is not saved.
            if (version, name) == (DxfVersion::AC1015, "table.dwg") {
                continue;
            }
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let mut read = Document::open(&path).unwrap();
            check(&mut read, id, &format!("{version:?} {name}"));
        }
    }
}

#[test]
fn rows_go_in_beside_a_row_and_like_it() {
    let (mut doc, id) = drawing();
    edit(&mut doc, id, to([2, 1, 2, 1], Some(CellSide::End), None));
    let sizes = TableEdit::Sizes {
        columns: vec![],
        rows: vec![(2, 20.0)],
    };
    edit(&mut doc, id, sizes);
    assert!(edit(&mut doc, id, rows(2, 2, true)));
    let now = ["T . .", "A B C", "1 2 3", ". . .", ". . .", "4 5 6"];
    assert_eq!(says(&doc, id), now);
    assert_eq!(heights(&doc, id), [11.0, 9.0, 20.0, 20.0, 20.0, 9.0]);
    let like = [2, 3, 4, 5].map(|row| alignment(&doc, id, row, 1));
    assert_eq!(like, [3, 3, 3, 2]);
    assert_eq!(merged(&doc, id), [[0, 0, 0, 2]]);
    // One nobody raised follows what is written in it.
    edit(&mut doc, id, rows(5, 1, false));
    assert_eq!(heights(&doc, id)[5], 9.0);
    write(&mut doc, id, 5, 0, "two\nlines");
    assert!(heights(&doc, id)[5] > 9.0);
}

#[test]
fn no_row_goes_in_over_the_title_or_the_header() {
    for (row, after) in [(0, false), (0, true), (1, false), (1, true)] {
        let (mut doc, id) = drawing();
        edit(&mut doc, id, rows(row, 1, after));
        let now = ["T . .", "A B C", ". . .", "1 2 3", "4 5 6"];
        assert_eq!(says(&doc, id), now);
        assert_eq!(kinds(&doc, id), [1, 2, 3, 3, 3]);
        assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0, 9.0, 9.0]);
    }
    // One with nothing but them takes a plain data row.
    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::RemoveRows(2, 3));
    edit(&mut doc, id, rows(0, 1, false));
    assert_eq!(says(&doc, id), ["T . .", "A B C", ". . ."]);
    assert_eq!(kinds(&doc, id), [1, 2, 3]);
    assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0]);
}

#[test]
fn a_block_in_a_cell_is_not_copied_to_the_rows_beside_it() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |table| {
        let cell = &mut table.rows[2].cells[0];
        cell.contents = vec![acadrust::entities::CellContent::block(
            acadrust::Handle::new(0x1f),
        )];
        cell.cell_type = acadrust::entities::CellType::Block;
    });
    edit(&mut doc, id, rows(2, 1, true));
    let table = table(&doc, id);
    assert!(shows_block(&table.rows[2].cells[0]));
    assert!(!shows_block(&table.rows[3].cells[0]));
}

#[test]
fn columns_go_in_beside_a_column_under_the_same_title() {
    let (mut doc, id) = drawing();
    let sizes = TableEdit::Sizes {
        columns: vec![(1, 70.0)],
        rows: vec![],
    };
    edit(&mut doc, id, sizes);
    edit(&mut doc, id, to([3, 1, 3, 1], Some(CellSide::Start), None));
    edit(&mut doc, id, columns(1, 2, true));
    let now = ["T . . . .", "A B . . C", "1 2 . . 3", "4 5 . . 6"];
    assert_eq!(says(&doc, id), now);
    assert_eq!(widths(&doc, id), [50.0, 70.0, 70.0, 70.0, 50.0]);
    assert_eq!([2, 3].map(|c| alignment(&doc, id, 3, c)), [1, 1]);
    assert_eq!(merged(&doc, id), [[0, 0, 0, 4]]);

    // At either end the title goes on over all of them.
    edit(&mut doc, id, columns(4, 1, true));
    edit(&mut doc, id, columns(0, 2, false));
    assert_eq!(says(&doc, id)[..2], ["T . . . . . . .", ". . A B . . C ."]);
    assert_eq!(merged(&doc, id), [[0, 0, 0, 7]]);

    let (mut doc, id) = made(None, 1);
    edit(&mut doc, id, columns(0, 1, false));
    assert_eq!(says(&doc, id), ["T .", ". A", ". 1", ". 4"]);
    assert_eq!(merged(&doc, id), [[0, 0, 0, 1]]);
}

#[test]
fn what_is_put_in_or_taken_out_moves_the_merged_cells() {
    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::Merge([2, 1, 3, 2], MergeHow::All));
    edit(&mut doc, id, rows(2, 1, true));
    edit(&mut doc, id, columns(1, 1, true));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 3], [2, 1, 4, 3]]);
    edit(&mut doc, id, rows(2, 1, false));
    edit(&mut doc, id, columns(0, 1, true));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 4], [3, 2, 5, 4]]);
    assert_eq!(says(&doc, id)[3], "1 . 2 . .");
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    edit(&mut doc, id, TableEdit::RemoveColumns(1, 1));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 3], [2, 1, 4, 3]]);
    // Its first cell goes and what it says stays.
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 3], [2, 1, 3, 3]]);
    assert_eq!(says(&doc, id)[2], ". 2 . .");
    edit(&mut doc, id, TableEdit::RemoveColumns(0, 1));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 1], [2, 0, 3, 1]]);
    assert_eq!(says(&doc, id), ["T .", ". C", "2 .", ". ."]);
    // Its last ones.
    edit(&mut doc, id, TableEdit::RemoveRows(3, 3));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 1], [2, 0, 2, 1]]);
    edit(&mut doc, id, TableEdit::RemoveColumns(1, 1));
    assert_eq!(merged(&doc, id), Vec::<CellBox>::new());
    assert_eq!(says(&doc, id), ["T", ".", "2"]);
}

#[test]
fn a_table_keeps_a_row_and_a_column() {
    let (mut doc, id) = drawing();
    let error = fails(&mut doc, id, TableEdit::RemoveRows(0, 3));
    assert!(error.contains("at least one row"), "{error}");
    let error = fails(&mut doc, id, TableEdit::RemoveColumns(0, 2));
    assert!(error.contains("at least one column"), "{error}");
}

#[test]
fn rows_keep_their_style_when_the_title_or_the_header_goes() {
    type Case = ((usize, usize), &'static [i32], &'static str);
    let cases: [Case; 3] = [
        ((0, 0), &[2, 3, 3], "A B C"),
        ((1, 1), &[1, 3, 3], "T . ."),
        ((0, 1), &[3, 3], "1 2 3"),
    ];
    for ((first, last), expected, says_first) in cases {
        let make = || {
            let (mut doc, id) = drawing();
            edit(&mut doc, id, TableEdit::RemoveRows(first, last));
            (doc, id)
        };
        let (doc, id) = make();
        assert_eq!(kinds(&doc, id), expected);
        assert_eq!(says(&doc, id)[0], says_first);
        read_back(make, |doc, id, what| {
            assert_eq!(kinds(doc, id), expected, "{what}");
            assert_eq!(says(doc, id)[0], says_first, "{what}");
        });
    }
}

#[test]
fn a_size_is_never_less_than_the_texts_need() {
    let (mut doc, id) = drawing();
    let sizes = |columns: &[(usize, f64)], rows: &[(usize, f64)]| TableEdit::Sizes {
        columns: columns.to_vec(),
        rows: rows.to_vec(),
    };
    edit(
        &mut doc,
        id,
        sizes(&[(0, 60.0), (2, 30.0)], &[(2, 15.0), (3, 2.0)]),
    );
    assert_eq!(widths(&doc, id), [60.0, 50.0, 30.0]);
    assert_eq!(heights(&doc, id), [11.0, 9.0, 15.0, 9.0]);
    // A column made narrower makes its row higher, and back.
    write(&mut doc, id, 3, 1, "some words in a cell");
    assert_eq!(heights(&doc, id)[3], 16.5);
    edit(&mut doc, id, sizes(&[(1, 100.0)], &[]));
    assert_eq!(heights(&doc, id), [11.0, 9.0, 15.0, 9.0]);
    assert!(!edit(&mut doc, id, sizes(&[(1, 100.0)], &[(2, 15.0)])));
    for wrong in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        fails(&mut doc, id, sizes(&[(0, wrong)], &[]));
        fails(&mut doc, id, sizes(&[], &[(2, wrong)]));
    }
    fails(&mut doc, id, sizes(&[(3, 5.0)], &[]));
    fails(&mut doc, id, sizes(&[], &[(4, 5.0)]));
}

#[test]
fn columns_and_rows_are_made_alike() {
    let sized = || {
        let (mut doc, id) = drawing();
        let sizes = TableEdit::Sizes {
            columns: vec![(0, 20.0), (1, 40.0), (2, 90.0)],
            rows: vec![(0, 30.0), (2, 12.0), (3, 18.0)],
        };
        edit(&mut doc, id, sizes);
        (doc, id)
    };
    let cases: [(CellBox, [f64; 3]); 2] = [
        ([2, 0, 3, 1], [30.0, 30.0, 90.0]),
        ([2, 1, 3, 1], [50.0, 50.0, 50.0]),
    ];
    for (cells, expected) in cases {
        let (mut doc, id) = sized();
        edit(&mut doc, id, TableEdit::EvenColumns(cells));
        assert_eq!(widths(&doc, id), expected);
    }
    let cases: [(CellBox, [f64; 4]); 2] = [
        ([1, 0, 2, 1], [30.0, 12.0, 12.0, 18.0]),
        ([2, 0, 2, 2], [30.0, 9.0, 18.0, 18.0]),
    ];
    for (cells, expected) in cases {
        let (mut doc, id) = sized();
        edit(&mut doc, id, TableEdit::EvenRows(cells));
        assert_eq!(heights(&doc, id), expected);
    }
    // They were given that height: writing less does not lower them.
    let (mut doc, id) = sized();
    edit(&mut doc, id, TableEdit::EvenRows([2, 0, 3, 0]));
    write(&mut doc, id, 2, 0, "");
    assert_eq!(heights(&doc, id)[2], 18.0);
}

#[test]
fn cells_are_fitted_to_their_texts() {
    let fit = |cells, columns, rows| TableEdit::Fit {
        cells,
        columns,
        rows,
    };
    let (mut doc, id) = drawing();
    write(
        &mut doc,
        id,
        0,
        0,
        "A title far wider than the first column",
    );
    write(&mut doc, id, 2, 1, "some words in a cell that is narrow");
    let high = heights(&doc, id)[2];
    assert!(high > 20.0);
    edit(&mut doc, id, fit([2, 1, 2, 1], true, false));
    let wide = widths(&doc, id);
    assert_eq!([wide[0], wide[2]], [50.0, 50.0]);
    assert!(wide[1] > 80.0);
    assert_eq!(heights(&doc, id)[2], 9.0, "on one line, with room to spare");
    // The title is over them all and does not count.
    edit(&mut doc, id, fit([0, 0, 3, 2], true, false));
    assert!(widths(&doc, id)[0] < 20.0);

    // One with nothing keeps its width.
    let (mut doc, id) = drawing();
    for row in 1..4 {
        write(&mut doc, id, row, 2, "");
    }
    assert!(!edit(&mut doc, id, fit([1, 2, 3, 2], true, false)));

    let sizes = TableEdit::Sizes {
        columns: vec![],
        rows: vec![(1, 30.0), (2, 30.0)],
    };
    edit(&mut doc, id, sizes);
    edit(&mut doc, id, fit([2, 0, 3, 2], false, true));
    assert_eq!(heights(&doc, id), [11.0, 30.0, 9.0, 9.0]);
}

#[test]
fn merged_cells_keep_the_first_text_and_its_format() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "");
    edit(&mut doc, id, to([2, 1, 2, 1], Some(CellSide::End), None));
    let all = TableEdit::Merge([2, 0, 3, 1], MergeHow::All);
    assert!(edit(&mut doc, id, all.clone()));
    assert_eq!(says(&doc, id)[2..], ["2 . 3", ". . 6"]);
    assert_eq!(alignment(&doc, id, 2, 0), 3);
    assert_eq!(merged(&doc, id), [[0, 0, 0, 2], [2, 0, 3, 1]]);
    assert!(!edit(&mut doc, id, all));
    // Set apart, they stay empty.
    assert!(edit(&mut doc, id, TableEdit::Unmerge([3, 1, 3, 2])));
    assert_eq!(merged(&doc, id), [[0, 0, 0, 2]]);
    assert_eq!(says(&doc, id)[2..], ["2 . 3", ". . 6"]);
    assert!(!edit(&mut doc, id, TableEdit::Unmerge([1, 0, 3, 2])));

    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::Merge([2, 0, 3, 1], MergeHow::Rows));
    assert_eq!(says(&doc, id)[2..], ["1 . 3", "4 . 6"]);
    let ranges = [[0, 0, 0, 2], [2, 0, 2, 1], [3, 0, 3, 1]];
    assert_eq!(merged(&doc, id), ranges);
    // Merged again over them, the other way.
    let columns = TableEdit::Merge([1, 0, 3, 1], MergeHow::Columns);
    edit(&mut doc, id, columns);
    assert_eq!(says(&doc, id)[1..], ["A B C", ". . 3", ". . 6"]);
    let ranges = [[0, 0, 0, 2], [1, 0, 3, 0], [1, 1, 3, 1]];
    assert_eq!(merged(&doc, id), ranges);
}

#[test]
fn a_cell_alone_or_a_locked_one_is_not_merged() {
    let (mut doc, id) = drawing();
    for (cells, how) in [
        ([2, 1, 2, 1], MergeHow::All),
        ([2, 1, 3, 1], MergeHow::Rows),
        ([2, 0, 2, 2], MergeHow::Columns),
    ] {
        let error = fails(&mut doc, id, TableEdit::Merge(cells, how));
        assert!(error.contains("alone"), "{error}");
    }
    change(&mut doc, id, |table| {
        table.rows[2].cells[1].state = CellStateFlags::CONTENT_LOCKED;
    });
    let merge = TableEdit::Merge([2, 0, 2, 1], MergeHow::All);
    let error = fails(&mut doc, id, merge);
    assert!(error.contains("locked"), "{error}");
    // It keeps what it says when it is the first.
    let merge = TableEdit::Merge([2, 1, 2, 2], MergeHow::All);
    edit(&mut doc, id, merge);
    assert_eq!(says(&doc, id)[2], "1 2 .");
}

#[test]
fn a_box_with_a_part_of_merged_cells_leaves_them_as_they_are() {
    let (mut doc, id) = drawing();
    let title = alignment(&doc, id, 0, 0);
    assert!(edit(
        &mut doc,
        id,
        to([0, 0, 3, 0], Some(CellSide::End), None)
    ));
    assert_eq!(alignment(&doc, id, 0, 0), title);
    assert_eq!(alignment(&doc, id, 3, 0) % 3, 0);
    for how in [MergeHow::All, MergeHow::Rows, MergeHow::Columns] {
        let error = fails(&mut doc, id, TableEdit::Merge([0, 0, 3, 1], how));
        assert!(error.contains("cuts through merged"), "{error}");
    }
    assert_eq!(merged(&doc, id), [[0, 0, 0, 2]]);
    // All of them, they are merged with the rest.
    assert!(edit(
        &mut doc,
        id,
        TableEdit::Merge([0, 0, 1, 2], MergeHow::All)
    ));
    assert_eq!(merged(&doc, id), [[0, 0, 1, 2]]);
    assert!(edit(
        &mut doc,
        id,
        to([0, 0, 1, 2], Some(CellSide::End), None)
    ));
    assert_eq!(alignment(&doc, id, 0, 0) % 3, 0);
}

#[test]
fn contents_move_across_and_up_their_cells() {
    let (mut doc, id) = drawing();
    let cells = [2, 0, 3, 1];
    let (start, middle, end) = (CellSide::Start, CellSide::Middle, CellSide::End);
    assert_eq!(alignment(&doc, id, 2, 0), 2);
    for (across, up, expected) in [
        (Some(end), None, 3),
        (None, Some(end), 9),
        (Some(start), None, 7),
        (None, Some(middle), 4),
        (Some(middle), None, 5),
        (Some(start), Some(start), 1),
    ] {
        assert!(edit(&mut doc, id, to(cells, across, up)));
        assert_eq!(alignment(&doc, id, 2, 0), expected);
        assert_eq!(alignment(&doc, id, 3, 1), expected);
        assert_eq!(alignment(&doc, id, 3, 2), 2, "out of the box");
        assert!(!edit(&mut doc, id, to(cells, across, up)));
    }
    // Over what its content says itself.
    change(&mut doc, id, |table| {
        let content = &mut table.rows[2].cells[2].contents[0];
        content.format_override_flags |= P::ALIGNMENT.bits() as i32;
        content.alignment = 9;
    });
    assert_eq!(alignment(&doc, id, 2, 2), 9);
    edit(&mut doc, id, to([2, 2, 2, 2], Some(start), None));
    assert_eq!(alignment(&doc, id, 2, 2), 7);
}

#[test]
fn an_edited_table_is_read_back_in_every_version() {
    let make = || {
        let (mut doc, id) = drawing();
        edit(&mut doc, id, rows(3, 2, true));
        edit(&mut doc, id, columns(2, 1, true));
        edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
        edit(&mut doc, id, TableEdit::RemoveColumns(1, 1));
        edit(&mut doc, id, TableEdit::Merge([2, 1, 3, 2], MergeHow::All));
        edit(&mut doc, id, to([2, 0, 3, 2], Some(CellSide::End), None));
        let up = Some(CellSide::End);
        edit(&mut doc, id, to([4, 0, 4, 0], None, up));
        let sizes = TableEdit::Sizes {
            columns: vec![(0, 33.0)],
            rows: vec![(4, 21.0)],
        };
        edit(&mut doc, id, sizes);
        (doc, id)
    };
    read_back(make, |doc, id, what| {
        let now = ["T . .", "A C .", "4 6 .", ". . .", ". . ."];
        assert_eq!(says(doc, id), now, "{what}");
        assert_eq!(kinds(doc, id), [1, 2, 3, 3, 3], "{what}");
        assert_eq!(merged(doc, id), [[0, 0, 0, 2], [2, 1, 3, 2]], "{what}");
        assert_eq!(widths(doc, id), [33.0, 50.0, 50.0], "{what}");
        assert_eq!(heights(doc, id), [11.0, 9.0, 9.0, 9.0, 21.0], "{what}");
        let at = [(2, 0), (2, 1), (3, 0), (4, 0), (4, 1)];
        let at = at.map(|(row, column)| alignment(doc, id, row, column));
        assert_eq!(at, [3, 3, 3, 8, 2], "{what}");
    });
}

#[test]
fn a_table_read_from_a_file_is_edited_too() {
    // As the form below R2010 keeps the overrides, and the later one.
    for version in ALL {
        let (mut doc, id) = drawing();
        edit(&mut doc, id, to([2, 0, 2, 0], Some(CellSide::End), None));
        doc.cad_mut().version = version;
        let dir = tempfile::tempdir().unwrap();
        for (first, second) in [("a.dwg", "b.dwg"), ("a.dxf", "b.dxf")] {
            if (version, first) == (DxfVersion::AC1015, "a.dwg") {
                continue;
            }
            let what = format!("{version:?} {first}");
            doc.save(dir.path().join(first)).unwrap();
            let mut read = Document::open(dir.path().join(first)).unwrap();
            edit(&mut read, id, to([2, 0, 3, 1], None, Some(CellSide::End)));
            edit(&mut read, id, rows(2, 1, true));
            edit(&mut read, id, TableEdit::RemoveRows(0, 0));
            read.save(dir.path().join(second)).unwrap();
            let read = Document::open(dir.path().join(second)).unwrap();
            assert_eq!(says(&read, id), ["A B C", "1 2 3", ". . .", "4 5 6"]);
            assert_eq!(kinds(&read, id), [2, 3, 3, 3], "{what}");
            let at = [(1, 0), (1, 1), (1, 2), (2, 0), (2, 1), (3, 0)];
            let at = at.map(|(row, column)| alignment(&read, id, row, column));
            assert_eq!(at, [9, 8, 2, 9, 8, 8], "{what}");
        }
    }
}

#[test]
fn what_cannot_be_is_refused() {
    let (mut doc, id) = drawing();
    for wrong in [
        rows(4, 1, true),
        rows(0, 0, true),
        rows(2, usize::MAX, true),
        rows(2, MOST_CELLS / 3, true),
        columns(3, 1, true),
        columns(0, 0, true),
        columns(0, MOST_COLUMNS - 2, true),
        TableEdit::RemoveRows(3, 4),
        TableEdit::RemoveRows(3, 2),
        TableEdit::RemoveColumns(2, 3),
        TableEdit::EvenColumns([0, 0, 0, 3]),
        TableEdit::EvenRows([0, 0, 4, 0]),
        TableEdit::Merge([0, 0, 4, 0], MergeHow::All),
        TableEdit::Unmerge([2, 0, 1, 0]),
        to([0, 2, 0, 1], Some(CellSide::End), None),
        TableEdit::Fit {
            cells: [4, 0, 4, 0],
            columns: true,
            rows: true,
        },
    ] {
        fails(&mut doc, id, wrong);
    }
    assert!(edit(&mut doc, id, columns(0, MOST_COLUMNS - 3, true)));
    // One ours does not draw stays as it is.
    change(&mut doc, id, |table| table.rows[2].cells[0].rotation = 1.0);
    let error = fails(&mut doc, id, rows(2, 1, true));
    assert!(error.contains("cannot be changed"), "{error}");
    assert!(doc.edit_table(id + 9999, &rows(2, 1, true)).is_err());
}

#[test]
fn its_block_shows_the_change() {
    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::RemoveRows(3, 3));
    let record = crate::tables::block_record(doc.cad(), table(&doc, id)).unwrap();
    let texts: Vec<String> = doc
        .cad()
        .entities_in_block(&record.name)
        .filter_map(|e| match e {
            EntityType::MText(t) => Some(t.value.clone()),
            _ => None,
        })
        .collect();
    assert_eq!(texts, ["T", "A", "B", "C", "1", "2", "3"]);
}
