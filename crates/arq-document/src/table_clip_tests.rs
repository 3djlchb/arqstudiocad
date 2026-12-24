use super::*;
use crate::cell_text::{Emphasis, NumberKind};
use crate::entity::Color;
use crate::table_cells::CellText;
use crate::table_edit::tests::{
    change, drawing, edit, fails, heights, read_back, says, table, write,
};
use crate::table_edit::{MergeHow, TableEdit};
use crate::table_format::{CellBorders, CellFormat};

const BLUE: Color = Color::Rgb {
    r: 74,
    g: 144,
    b: 208,
};

fn copy(doc: &Document, id: EntityId, cells: CellBox) -> Box<CellClip> {
    Box::new(doc.copy_table_cells(id, cells).unwrap())
}

/// Copies the cells `from` and pastes them on `to`.
fn paste(doc: &mut Document, id: EntityId, to: CellBox, from: CellBox) {
    let clip = copy(doc, id, from);
    edit(doc, id, TableEdit::Paste(to, clip));
}

fn text(given: &str) -> Box<CellClip> {
    Box::new(CellClip::from_text(given).unwrap())
}

fn format(doc: &mut Document, id: EntityId, cells: CellBox, format: CellFormat) {
    edit(doc, id, TableEdit::Format(cells, format));
}

fn bold() -> CellFormat {
    CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    }
}

fn money() -> NumberFormat {
    NumberFormat {
        kind: NumberKind::Currency,
        decimals: 2,
        thousands: true,
        before: "$ ".to_owned(),
        after: String::new(),
    }
}

/// Whether the line of a cell at `edge` is seen, as it says it.
fn line(doc: &Document, id: EntityId, row: usize, column: usize, edge: E) -> Option<bool> {
    stated(&table(doc, id).rows[row].cells[column], edge)
}

#[test]
fn a_text_with_tabs_is_cells_and_back() {
    let rows = |text: &str| fields(text);
    assert_eq!(rows("a\tb\r\nc\td\r\n"), [["a", "b"], ["c", "d"]]);
    assert_eq!(rows("a\n\nb"), [["a"], [""], ["b"]]);
    // Spreadsheets put quotes round what has lines, tabs or both.
    assert_eq!(
        rows("\"one\ntwo\"\t3\n\"say \"\"hi\"\"\"\t4"),
        [["one\ntwo", "3"], ["say \"hi\"", "4"]]
    );
    // And none round a text that has its own.
    assert_eq!(
        rows("\"door\"\t12\"\n\"a\" b\tc"),
        [["\"door\"", "12\""], ["\"a\" b", "c"]]
    );
    assert!(CellClip::from_text("").is_none());

    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "one\ntwo");
    write(&mut doc, id, 2, 1, "\"door\"");
    let copied = copy(&doc, id, [2, 0, 3, 2]);
    assert_eq!(copied.text(), "\"one\ntwo\"\t\"\"\"door\"\"\"\t3\n4\t5\t6");
    assert_eq!(rows(&copied.text())[0], ["one\ntwo", "\"door\"", "3"]);
    assert_eq!(copied.size(), (2, 3));
}

#[test]
fn a_text_pasted_goes_from_the_first_cell_on_and_adds_the_rows_it_needs() {
    let (mut doc, id) = drawing();
    let data = heights(&doc, id)[3];
    assert!(edit(
        &mut doc,
        id,
        TableEdit::Paste([3, 1, 3, 1], text("7\t8\n9\t10\n11\t\n\t\n"))
    ));
    assert_eq!(
        says(&doc, id),
        ["T . .", "A B C", "1 2 3", "4 7 8", ". 9 10", ". 11 ."]
    );
    // The new rows are as the last one.
    assert_eq!(heights(&doc, id)[4..], [data, data]);
    // Said already: nothing changes.
    assert!(!edit(
        &mut doc,
        id,
        TableEdit::Paste([3, 1, 3, 1], text("7\t8"))
    ));
    // A number goes in the format its cell has.
    format(
        &mut doc,
        id,
        [3, 2, 3, 2],
        CellFormat::Number(Some(money())),
    );
    edit(
        &mut doc,
        id,
        TableEdit::Paste([3, 2, 3, 2], text("1234.5\n")),
    );
    assert_eq!(doc.table_cell(id, 3, 2).unwrap().shown, "$ 1,234.50");
}

#[test]
fn what_does_not_fit_is_refused_and_nothing_changes() {
    let (mut doc, id) = drawing();
    let wide = fails(
        &mut doc,
        id,
        TableEdit::Paste([2, 1, 2, 1], text("7\t8\t9")),
    );
    assert!(wide.contains("wider than the table"), "{wide}");
    // Empty cells past the edge are nothing.
    edit(
        &mut doc,
        id,
        TableEdit::Paste([2, 1, 2, 1], text("7\t8\t\n")),
    );
    assert_eq!(says(&doc, id)[2], "1 7 8");
    let merged = fails(
        &mut doc,
        id,
        TableEdit::Paste([0, 0, 0, 2], text("a\tb\tc")),
    );
    assert!(merged.contains("do not fit the merged ones"), "{merged}");
    let many = "x\n".repeat(200_000);
    let many = fails(&mut doc, id, TableEdit::Paste([2, 0, 2, 0], text(&many)));
    assert!(many.contains("at most"), "{many}");
    change(&mut doc, id, |t| {
        t.rows[3].cells[0].state |= CellStateFlags::CONTENT_LOCKED;
    });
    let locked = fails(&mut doc, id, TableEdit::Paste([2, 0, 3, 0], text("x")));
    assert!(locked.contains("locked"), "{locked}");
    // One that says it already is not written in.
    edit(&mut doc, id, TableEdit::Paste([2, 0, 2, 0], text("x\n4")));
    assert_eq!(says(&doc, id)[2..], ["x 7 8", "4 5 6"]);
}

/// A cell with every format there is, at the first data row.
fn dressed() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    for how in [
        bold(),
        CellFormat::Fill(Some(BLUE)),
        CellFormat::Color(Some(Color::Index(1))),
        CellFormat::Number(Some(money())),
        CellFormat::Height(7.0),
        CellFormat::Borders(CellBorders::Hidden),
    ] {
        format(&mut doc, id, [2, 0, 2, 0], how);
    }
    (doc, id)
}

#[test]
fn cells_are_pasted_with_how_they_look() {
    let check = |doc: &mut Document, id: EntityId, how: &str| {
        let from = doc.table_cell(id, 2, 0).unwrap();
        let tall = heights(doc, id)[2];
        let clip = copy(doc, id, [2, 0, 2, 0]);
        assert_eq!(clip.text(), "1");
        edit(doc, id, TableEdit::Paste([3, 2, 3, 2], clip));
        assert_eq!(doc.table_cell(id, 3, 2).unwrap(), from);
        assert_eq!(heights(doc, id)[3], tall, "as high as its text needs");
        // The lines it shares are said by both cells.
        for (row, column, edge) in [
            (3, 2, E::TOP),
            (3, 2, E::LEFT),
            (2, 2, E::BOTTOM),
            (3, 1, E::RIGHT),
        ] {
            assert_eq!(
                line(doc, id, row, column, edge),
                Some(false),
                "{how} {row} {edge:?}"
            );
        }
        assert_eq!(line(doc, id, 3, 1, E::LEFT), None);
        // One with no lines of its own puts them back as the style has them.
        paste(doc, id, [3, 2, 3, 2], [2, 2, 2, 2]);
        let plain = doc.table_cell(id, 2, 2).unwrap();
        assert_eq!(doc.table_cell(id, 3, 2).unwrap(), plain);
        assert_eq!(line(doc, id, 3, 1, E::RIGHT), None);
    };
    let (mut doc, id) = dressed();
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().shown, "$ 1.00");
    check(&mut doc, id, "");
    read_back(dressed, |doc, id, how| {
        // Before 2007 a cell keeps the text it shows alone.
        if doc.table_cell(id, 2, 0).unwrap().number.is_some() {
            check(doc, id, how);
        }
    });
}

#[test]
fn a_line_two_pasted_cells_do_not_agree_on_is_seen() {
    let (mut doc, id) = drawing();
    let borders = |doc: &mut Document, column: usize, how: CellBorders| {
        format(doc, id, [2, column, 2, column], CellFormat::Borders(how));
    };
    // Hidden at its left, seen at its right.
    borders(&mut doc, 0, CellBorders::Hidden);
    borders(&mut doc, 1, CellBorders::All);
    paste(&mut doc, id, [3, 0, 3, 2], [2, 0, 2, 0]);
    let lines = |column: usize| {
        [
            line(&doc, id, 3, column, E::LEFT),
            line(&doc, id, 3, column, E::RIGHT),
        ]
    };
    assert_eq!(lines(0), [Some(false), Some(true)]);
    assert_eq!(lines(1), [Some(true); 2]);
    assert_eq!(lines(2), [Some(true); 2]);
}

#[test]
fn a_copy_fills_what_it_fits_in_and_brings_its_merged_cells() {
    let (mut doc, id) = drawing();
    paste(&mut doc, id, [2, 0, 3, 2], [2, 1, 2, 1]);
    assert_eq!(says(&doc, id)[2..], ["2 2 2", "2 2 2"]);
    // Twice down, once across.
    let clip = text("x\ty");
    assert_eq!(clip.over([1, 0, 3, 0]), [1, 0, 3, 1]);
    assert_eq!(clip.over([1, 0, 3, 2]), [1, 0, 3, 1]);
    assert_eq!(text("x\ny").over([1, 0, 3, 0]), [1, 0, 2, 0]);

    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::Merge([2, 0, 2, 1], MergeHow::All));
    let clip = copy(&doc, id, [2, 0, 2, 2]);
    edit(&mut doc, id, TableEdit::Paste([3, 0, 3, 0], clip.clone()));
    let mut merged = doc.table_grid(id).unwrap().merged;
    merged.sort_unstable();
    assert_eq!(merged, [[0, 0, 0, 2], [2, 0, 2, 1], [3, 0, 3, 1]]);
    assert_eq!(says(&doc, id)[3], "1 . 3");
    // On one that goes out of them, or half of one of its own: refused.
    let merge = TableEdit::Merge([3, 1, 3, 2], MergeHow::All);
    edit(&mut doc, id, TableEdit::Unmerge([3, 0, 3, 1]));
    edit(&mut doc, id, merge);
    let two = copy(&doc, id, [1, 0, 1, 1]);
    assert!(fails(&mut doc, id, TableEdit::Paste([3, 0, 3, 0], two)).contains("do not fit"));
    // One alone goes in a merged one and leaves it so.
    paste(&mut doc, id, [3, 1, 3, 2], [2, 2, 2, 2]);
    assert_eq!(says(&doc, id)[3], "1 3 .");
    assert!(doc.table_grid(id).unwrap().merged.contains(&[3, 1, 3, 2]));
    // Its own merged cells give way to what covers them.
    paste(&mut doc, id, [3, 0, 3, 0], [1, 0, 1, 2]);
    assert_eq!(says(&doc, id)[3], "A B C");
    assert_eq!(doc.table_grid(id).unwrap().merged.len(), 2);
}

#[test]
fn a_whole_column_goes_under_the_title() {
    let (mut doc, id) = drawing();
    format(&mut doc, id, [2, 0, 2, 0], bold());
    let clip = copy(&doc, id, [0, 0, 3, 0]);
    assert_eq!(clip.text(), "\nA\n1\n4");
    edit(&mut doc, id, TableEdit::Paste([0, 2, 3, 2], clip));
    assert_eq!(says(&doc, id)[0], "T . .");
    let column: Vec<String> = (1..4)
        .map(|row| doc.table_cell(id, row, 2).unwrap().shown)
        .collect();
    assert_eq!(column, ["A", "1", "4"]);
    assert!(doc.table_cell(id, 2, 2).unwrap().emphasis.bold);
    assert_eq!(doc.table_grid(id).unwrap().merged, [[0, 0, 0, 2]]);
}

#[test]
fn what_a_copy_names_is_found_by_its_name_in_another_drawing() {
    let (mut doc, id) = drawing();
    doc.create_text_style("Notes", None).unwrap();
    let handle = |doc: &Document, name: &str| doc.cad().text_styles.get(name).map(|s| s.handle);
    let notes = handle(&doc, "Notes").unwrap();
    change(&mut doc, id, |t| {
        let style = own_style(&mut t.rows[2].cells[0]);
        style.text_style_handle = Some(notes);
        style.override_flags |=
            acadrust::entities::table::CellStylePropertyFlags::TEXT_STYLE.bits() as i32;
        let content = &mut t.rows[2].cells[0].contents[0];
        content.text_style_handle = Some(notes);
    });
    let clip = copy(&doc, id, [2, 0, 2, 0]);
    let named = |doc: &Document, id: EntityId| {
        let cell = &table(doc, id).rows[3].cells[0];
        let style = cell.style.as_ref().unwrap().text_style_handle;
        (style, cell.contents[0].text_style_handle)
    };
    // There it has another handle, or is not there.
    let (mut other, there) = drawing();
    edit(
        &mut other,
        there,
        TableEdit::Paste([3, 0, 3, 0], clip.clone()),
    );
    assert_eq!(named(&other, there), (None, None));
    other.create_text_style("More", None).unwrap();
    other.create_text_style("Notes", None).unwrap();
    let own = handle(&other, "Notes");
    assert_ne!(own, Some(notes));
    edit(&mut other, there, TableEdit::Paste([3, 0, 3, 0], clip));
    assert_eq!(named(&other, there), (own, own));
}

#[test]
fn filling_repeats_the_cells_any_way() {
    let (mut doc, id) = drawing();
    format(&mut doc, id, [2, 0, 2, 0], bold());
    edit(&mut doc, id, TableEdit::Fill([2, 0, 2, 1], [3, 0, 3, 1]));
    assert_eq!(
        doc.table_cell(id, 3, 0).unwrap(),
        doc.table_cell(id, 2, 0).unwrap()
    );
    assert_eq!(doc.table_cell(id, 3, 1).unwrap().shown, "2");
    assert_eq!(doc.table_cell(id, 3, 2).unwrap().shown, "6");

    // Upwards, the last one is beside the first.
    let (mut doc, id) = drawing();
    edit(
        &mut doc,
        id,
        TableEdit::Paste([3, 0, 3, 0], text("4\n7\n8\n9")),
    );
    edit(&mut doc, id, TableEdit::Fill([5, 0, 6, 0], [2, 0, 4, 0]));
    assert_eq!(
        says(&doc, id)[2..],
        ["9 2 3", "8 5 6", "9 . .", "8 . .", "9 . ."]
    );
    // At its left, over what there was.
    edit(&mut doc, id, TableEdit::Fill([2, 2, 2, 2], [2, 0, 2, 1]));
    assert_eq!(says(&doc, id)[2], "3 3 3");
}

#[test]
fn a_copy_gives_its_look_and_nothing_else() {
    let (mut doc, id) = dressed();
    let from = doc.table_cell(id, 2, 0).unwrap();
    let clip = copy(&doc, id, [2, 0, 2, 2]);
    assert!(edit(&mut doc, id, TableEdit::Paint([3, 0, 3, 1], clip)));
    let cell = doc.table_cell(id, 3, 1).unwrap();
    assert_eq!((cell.text.as_str(), cell.shown.as_str()), ("5", "$ 5.00"));
    let alike = CellText {
        text: from.text.clone(),
        shown: from.shown.clone(),
        ..cell
    };
    assert_eq!(alike, from);
    assert_eq!(line(&doc, id, 3, 2, E::LEFT), Some(false));
    // And takes it back.
    let plain = doc.table_cell(id, 2, 1).unwrap();
    let clip = copy(&doc, id, [2, 1, 2, 1]);
    edit(&mut doc, id, TableEdit::Paint([2, 0, 3, 2], clip));
    let cell = doc.table_cell(id, 3, 1).unwrap();
    assert_eq!(
        (cell.shown.as_str(), cell.emphasis),
        ("5", Emphasis::default())
    );
    assert_eq!((cell.fill, cell.height), (plain.fill, plain.height));

    // An empty cell keeps it for what is written later.
    let (mut doc, id) = dressed();
    write(&mut doc, id, 3, 1, "");
    let clip = copy(&doc, id, [2, 0, 2, 0]);
    edit(&mut doc, id, TableEdit::Paint([3, 1, 3, 1], clip));
    write(&mut doc, id, 3, 1, "8");
    let cell = doc.table_cell(id, 3, 1).unwrap();
    assert_eq!((cell.shown.as_str(), cell.height), ("$ 8.00", 7.0));
}

/// A table whose data rows say `texts` in their first column, and their
/// place in the second.
fn list(texts: &[&str]) -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    let rows: Vec<String> = (0..)
        .zip(texts)
        .map(|(at, t)| format!("{t}\t{at}\t."))
        .collect();
    edit(
        &mut doc,
        id,
        TableEdit::Paste([2, 0, 2, 0], text(&rows.join("\n"))),
    );
    (doc, id)
}

fn places(doc: &Document, id: EntityId) -> String {
    let rows = table(doc, id).rows.len();
    (2..rows)
        .map(|row| doc.table_cell(id, row, 1).unwrap().text)
        .collect()
}

fn sorted(cells: CellBox, descending: bool) -> TableEdit {
    TableEdit::Sort { cells, descending }
}

#[test]
fn rows_are_sorted_numbers_first_and_the_empty_ones_last() {
    let given = ["P10", "", "12.5", "árbol", "P2", "1,000", "Zinc", "-3", "9"];
    let (mut doc, id) = list(&given);
    assert!(edit(&mut doc, id, sorted([4, 0, 4, 0], false)));
    assert_eq!(places(&doc, id), "782534061");
    assert_eq!(says(&doc, id)[..2], ["T . .", "A B C"]);
    assert!(!edit(&mut doc, id, sorted([4, 0, 4, 0], false)));
    edit(&mut doc, id, sorted([0, 0, 10, 0], true));
    let mut back: Vec<char> = places(&doc, id).chars().collect();
    assert_eq!(back.pop(), Some('1'));
    back.reverse();
    edit(&mut doc, id, sorted([2, 0, 2, 0], false));
    assert_eq!(places(&doc, id), back.into_iter().collect::<String>() + "1");
}

#[test]
fn only_the_rows_selected_are_sorted_and_those_alike_stay_in_order() {
    let (mut doc, id) = list(&["3", "2", "2", "1", "0"]);
    edit(&mut doc, id, sorted([2, 0, 5, 1], false));
    assert_eq!(places(&doc, id), "31204");
}

#[test]
fn a_row_moves_with_its_look_its_height_and_its_merged_cells() {
    let (mut doc, id) = list(&["2", "3", "1"]);
    format(&mut doc, id, [2, 0, 2, 0], bold());
    edit(&mut doc, id, TableEdit::Merge([3, 1, 3, 2], MergeHow::All));
    let sizes = TableEdit::Sizes {
        columns: vec![],
        rows: vec![(4, 30.0)],
    };
    edit(&mut doc, id, sizes);
    let under = TableEdit::Format([4, 0, 4, 2], CellFormat::Borders(CellBorders::Bottom));
    edit(&mut doc, id, under);
    edit(&mut doc, id, sorted([2, 0, 2, 0], false));
    assert_eq!(places(&doc, id), "201");
    assert_eq!(heights(&doc, id)[2], 30.0);
    assert!(doc.table_cell(id, 3, 0).unwrap().emphasis.bold);
    assert_eq!(
        doc.table_grid(id).unwrap().merged,
        [[0, 0, 0, 2], [4, 1, 4, 2]]
    );
    // The lines are the table's: the one under the last row stays there.
    assert_eq!(line(&doc, id, 2, 0, E::BOTTOM), None);
    assert_eq!(line(&doc, id, 4, 0, E::BOTTOM), Some(true));

    edit(&mut doc, id, TableEdit::Merge([2, 2, 3, 2], MergeHow::All));
    let down = fails(&mut doc, id, sorted([2, 0, 2, 0], true));
    assert!(down.contains("merged down"), "{down}");
    edit(&mut doc, id, TableEdit::Unmerge([2, 2, 3, 2]));
    change(&mut doc, id, |t| {
        t.rows[2].cells[0].value_handle = Some(Handle::new(0x99))
    });
    let field = fails(&mut doc, id, sorted([2, 0, 2, 0], true));
    assert!(field.contains("fields"), "{field}");
}

#[test]
fn what_is_selected_adds_up() {
    let (mut doc, id) = drawing();
    let sums = |doc: &Document, cells| doc.table_sums(id, cells).unwrap();
    let all = sums(&doc, [0, 0, 3, 2]);
    assert_eq!((all.count, all.numbers), (10, 6));
    assert_eq!((all.sum.as_str(), all.average.as_str()), ("21", "3.5"));
    // A title over a column is not in it.
    let column = sums(&doc, [0, 0, 3, 0]);
    assert_eq!((column.count, column.sum.as_str()), (3, "5"));
    let none = sums(&doc, [0, 0, 1, 2]);
    assert_eq!((none.count, none.numbers, none.sum.as_str()), (4, 0, ""));
    edit(
        &mut doc,
        id,
        TableEdit::Paste([2, 0, 2, 0], text("0.1\t0.2\n1\t")),
    );
    assert_eq!(sums(&doc, [2, 0, 2, 1]).sum, "0.3");
    let thirds = sums(&doc, [2, 0, 3, 1]);
    assert_eq!((thirds.count, thirds.average.as_str()), (3, "0.4333333333"));
    format(
        &mut doc,
        id,
        [2, 0, 3, 0],
        CellFormat::Number(Some(money())),
    );
    let shown = sums(&doc, [2, 0, 3, 1]);
    assert_eq!(
        (shown.sum.as_str(), shown.average.as_str()),
        ("$ 1.30", "$ 0.43")
    );
}
