use super::*;
use acadrust::EntityType;
use acadrust::entities::{AttachmentPoint as A, MText};

use crate::table_edit::tests::{drawing, edit, fails, heights, read_back, says, table, write};
use crate::table_edit::{CellBox, CellSide, MergeHow, TableEdit};
use crate::table_format::{CellBorders, CellFormat};
use crate::{CellText, Document, EntityId};

const A3: CellBox = [2, 0, 2, 0];
const LONG: &str = "a long line of text for one cell";

fn format(doc: &mut Document, id: EntityId, cells: CellBox, format: CellFormat) -> bool {
    edit(doc, id, TableEdit::Format(cells, format))
}

fn cell(doc: &Document, id: EntityId, row: usize, column: usize) -> CellText {
    doc.table_cell(id, row, column).unwrap()
}

fn parts(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let table = table(doc, id);
    let cad = doc.cad();
    let record = cad
        .block_records
        .iter()
        .find(|r| Some(r.handle) == table.block_record_handle)
        .unwrap();
    record
        .entity_handles
        .iter()
        .filter_map(|h| cad.get_entity(*h).cloned())
        .collect()
}

/// The text of the block whose content has `part`.
fn drawn(doc: &Document, id: EntityId, part: &str) -> MText {
    parts(doc, id)
        .into_iter()
        .find_map(|e| match e {
            EntityType::MText(text) if text.value.contains(part) => Some(*text),
            _ => None,
        })
        .unwrap_or_else(|| panic!("no text {part:?}"))
}

/// Whether the line up at `x`, or level at `y`, is drawn over all of the
/// span from `a` to `b`.
fn ruled(doc: &Document, id: EntityId, up: bool, at: f64, [a, b]: [f64; 2]) -> bool {
    let near = |x: f64, y: f64| (x - y).abs() < 1e-6;
    parts(doc, id).iter().any(|e| match e {
        EntityType::Line(line) => {
            let (s, t) = (line.start, line.end);
            let (fixed, other) = if up {
                ([s.x, t.x], [s.y, t.y])
            } else {
                ([s.y, t.y], [s.x, t.x])
            };
            near(fixed[0], at)
                && near(fixed[1], at)
                && other[0].min(other[1]) <= a.min(b) + 1e-6
                && other[0].max(other[1]) >= a.max(b) - 1e-6
        }
        _ => false,
    })
}

/// The third row's place, up.
const THIRD: [f64; 2] = [-20.0, -29.0];

#[test]
fn a_text_in_one_line_goes_over_the_empty_cells_beside_it() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, LONG);
    assert!(heights(&doc, id)[2] > 9.0, "in lines, as always");
    format(&mut doc, id, A3, CellFormat::Fitting(Fitting::Line));
    assert_eq!(heights(&doc, id)[2], 9.0);
    // Cut at the cell beside it, which holds something.
    let cut = drawn(&doc, id, "of");
    assert!(
        LONG[1..LONG.len() - 1].contains(&cut.value),
        "{}",
        cut.value
    );
    assert_eq!(cut.rectangle_width, 0.0);
    assert!(ruled(&doc, id, true, 50.0, THIRD));
    assert_eq!(cell(&doc, id, 2, 0).text, LONG, "it says all of it");
    // Centered, it is cut at both sides: with one empty, it goes on there.
    let left = TableEdit::Align {
        cells: A3,
        across: Some(CellSide::Start),
        up: None,
    };
    edit(&mut doc, id, left);
    let beginning = drawn(&doc, id, "a long");
    assert_eq!(beginning.insertion_point.x, 1.5);
    write(&mut doc, id, 2, 1, "");
    let more = drawn(&doc, id, "a long");
    assert!(more.value.len() > beginning.value.len());
    assert!(LONG.starts_with(&more.value) && more.value != LONG);
    assert!(!ruled(&doc, id, true, 50.0, THIRD), "under the text");
    assert!(ruled(&doc, id, true, 100.0, THIRD));
    write(&mut doc, id, 2, 2, "");
    assert_eq!(drawn(&doc, id, "a long").value, LONG);
    // A line one of the cells has of its own is drawn.
    let all = CellFormat::Borders(CellBorders::All);
    format(&mut doc, id, [2, 1, 2, 1], all);
    assert!(ruled(&doc, id, true, 50.0, THIRD));
    // As it was.
    format(&mut doc, id, A3, CellFormat::Fitting(Fitting::Wrap));
    assert_eq!(cell(&doc, id, 2, 0).flow, Flow::default());
    assert!(
        table(&doc, id).rows[2].cells[0]
            .custom_data_items
            .is_empty()
    );
}

#[test]
fn a_text_centered_in_one_line_goes_both_ways() {
    let (mut doc, id) = drawing();
    for (column, text) in [(0, ""), (1, LONG), (2, "")] {
        write(&mut doc, id, 2, column, text);
    }
    let middle = [2, 1, 2, 1];
    format(&mut doc, id, middle, CellFormat::Fitting(Fitting::Line));
    let text = drawn(&doc, id, "long");
    assert_eq!(text.value, LONG);
    assert!(text.insertion_point.x < 50.0, "{}", text.insertion_point.x);
    assert_eq!(text.attachment_point, A::TopLeft);
    assert!(
        [50.0, 100.0]
            .iter()
            .all(|x| !ruled(&doc, id, true, *x, THIRD))
    );
    // Another text does not go over the same cells.
    write(&mut doc, id, 2, 1, "");
    write(&mut doc, id, 2, 0, &LONG.repeat(2));
    write(&mut doc, id, 2, 2, &LONG.repeat(2));
    let side = |across, column| TableEdit::Align {
        cells: [2, column, 2, column],
        across: Some(across),
        up: None,
    };
    edit(&mut doc, id, side(CellSide::Start, 0));
    edit(&mut doc, id, side(CellSide::End, 2));
    let line = CellFormat::Fitting(Fitting::Line);
    format(&mut doc, id, [2, 0, 2, 2], line);
    let second = parts(&doc, id)
        .into_iter()
        .filter_map(|e| match e {
            EntityType::MText(text) if text.insertion_point.x >= 50.0 => Some(*text),
            _ => None,
        })
        .find(|text| text.insertion_point.y == -21.5)
        .unwrap();
    assert!(second.insertion_point.x >= 101.5, "{second:?}");
}

#[test]
fn a_text_in_one_line_stops_at_what_is_not_free() {
    let line = CellFormat::Fitting(Fitting::Line);
    let side = |column, across| TableEdit::Align {
        cells: [2, column, 2, column],
        across: Some(across),
        up: None,
    };
    let empty = |doc: &mut Document, id| {
        for column in 0..3 {
            write(doc, id, 2, column, "");
        }
    };
    // Merged cells, though they are empty.
    let (mut doc, id) = drawing();
    empty(&mut doc, id);
    edit(&mut doc, id, TableEdit::Merge([2, 1, 3, 1], MergeHow::All));
    write(&mut doc, id, 2, 1, "");
    write(&mut doc, id, 2, 0, LONG);
    edit(&mut doc, id, side(0, CellSide::Start));
    format(&mut doc, id, A3, line.clone());
    assert_ne!(drawn(&doc, id, "a long").value, LONG);
    assert!(ruled(&doc, id, true, 50.0, THIRD));
    // Those another text is centered over.
    let (mut doc, id) = drawing();
    empty(&mut doc, id);
    write(&mut doc, id, 2, 0, "over");
    write(&mut doc, id, 2, 2, &LONG.repeat(3));
    format(
        &mut doc,
        id,
        [2, 0, 2, 1],
        CellFormat::Over(Some(Over::Row)),
    );
    edit(&mut doc, id, side(2, CellSide::End));
    format(&mut doc, id, [2, 2, 2, 2], line.clone());
    assert!(drawn(&doc, id, "cell").insertion_point.x >= 101.5);
    assert!(ruled(&doc, id, true, 100.0, THIRD));
    // It goes only where it needs to.
    let (mut doc, id) = drawing();
    empty(&mut doc, id);
    write(&mut doc, id, 2, 1, "a text of a cell");
    edit(&mut doc, id, side(1, CellSide::End));
    format(&mut doc, id, [2, 1, 2, 1], line);
    assert!(!ruled(&doc, id, true, 50.0, THIRD) && ruled(&doc, id, true, 100.0, THIRD));
}

#[test]
fn a_number_that_does_not_fit_is_not_read_short() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "123456789012345678901234567890");
    write(&mut doc, id, 2, 1, "");
    format(&mut doc, id, A3, CellFormat::Fitting(Fitting::Line));
    let shown = drawn(&doc, id, "#").value;
    assert!(
        shown.len() > 3 && shown.chars().all(|c| c == '#'),
        "{shown}"
    );
    let factor = 1.0;
    assert!(mtext_width(&shown, 4.5, factor) <= 47.0);
    assert!(mtext_width(&format!("{shown}#"), 4.5, factor) > 47.0);
    assert!(ruled(&doc, id, true, 50.0, THIRD));
}

#[test]
fn a_text_shrinks_until_it_fits() {
    let (mut doc, id) = drawing();
    format(
        &mut doc,
        id,
        [2, 0, 2, 1],
        CellFormat::Fitting(Fitting::Shrink),
    );
    write(&mut doc, id, 2, 0, LONG);
    let small = drawn(&doc, id, "long");
    assert_eq!(heights(&doc, id)[2], 9.0);
    assert_eq!((small.value.as_str(), small.rectangle_width), (LONG, 0.0));
    let wide = mtext_width(LONG, 4.5, 1.0) + SPARE * 4.5;
    assert!((small.height - 4.5 * 47.0 / wide).abs() < 1e-9);
    assert_eq!(cell(&doc, id, 2, 0).height, 4.5, "what it was given");
    assert_eq!(drawn(&doc, id, "2").height, 4.5, "one that fits stays");
    // Turned, along the row, which does not grow.
    format(&mut doc, id, A3, CellFormat::Turn(1));
    assert_eq!(heights(&doc, id)[2], 9.0);
    let turned = drawn(&doc, id, "long");
    assert!((turned.height - 4.5 * 6.0 / wide).abs() < 1e-9);
    // Its column is as wide as it needs whole.
    format(&mut doc, id, A3, CellFormat::Turn(0));
    let fit = TableEdit::Fit {
        cells: A3,
        columns: true,
        rows: false,
    };
    edit(&mut doc, id, fit);
    assert_eq!(drawn(&doc, id, "long").height, 4.5);
}

#[test]
fn letters_go_one_under_another() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "Muro {A}");
    format(&mut doc, id, A3, CellFormat::Turn(1));
    format(&mut doc, id, A3, CellFormat::Stack(true));
    let text = drawn(&doc, id, "M\\P");
    assert_eq!(text.value, "M\\Pu\\Pr\\Po\\P \\P\\{\\PA\\P\\}");
    assert_eq!((text.rotation, text.rectangle_width), (0.0, 0.0));
    let tall = heights(&doc, id)[2];
    assert!((tall - (text_rise(4.5, 8) + 3.0)).abs() < 1e-9, "{tall}");
    let now = cell(&doc, id, 2, 0);
    assert_eq!(
        (now.text.as_str(), now.flow.stacked, now.turn),
        ("Muro {A}", true, 0)
    );
    // As wide as a letter.
    let fit = TableEdit::Fit {
        cells: [2, 0, 2, 0],
        columns: true,
        rows: false,
    };
    write(&mut doc, id, 1, 0, "");
    write(&mut doc, id, 3, 0, "");
    edit(&mut doc, id, fit);
    assert!(table(&doc, id).columns[0].width < 12.0);
    // In a row given a height, smaller.
    format(&mut doc, id, A3, CellFormat::Fitting(Fitting::Shrink));
    assert!(drawn(&doc, id, "M\\P").height <= 4.5);
    let low = TableEdit::Sizes {
        columns: Vec::new(),
        rows: vec![(2, 23.0)],
    };
    edit(&mut doc, id, low);
    assert_eq!(heights(&doc, id)[2], 23.0);
    let small = drawn(&doc, id, "M\\P");
    assert!((text_rise(small.height, 8) - 20.0).abs() < 1e-9);
    // Turned, they are in a line again.
    format(&mut doc, id, A3, CellFormat::Turn(3));
    assert!(!cell(&doc, id, 2, 0).flow.stacked);
    assert_eq!(drawn(&doc, id, "Muro").value, "Muro \\{A\\}");
}

#[test]
fn a_text_is_centered_over_the_empty_cells_after_it() {
    let (mut doc, id) = drawing();
    let row = [2, 0, 2, 2];
    let over = |over| CellFormat::Over(over);
    format(&mut doc, id, row, over(Some(Over::Row)));
    // Each over its own, as none is empty.
    assert!(
        [50.0, 100.0]
            .iter()
            .all(|x| ruled(&doc, id, true, *x, THIRD))
    );
    write(&mut doc, id, 2, 1, "");
    write(&mut doc, id, 2, 0, "over two");
    let text = drawn(&doc, id, "over two");
    assert_eq!((text.insertion_point.x, text.rectangle_width), (50.0, 97.0));
    assert_eq!(text.attachment_point, A::TopCenter);
    assert!(!ruled(&doc, id, true, 50.0, THIRD) && ruled(&doc, id, true, 100.0, THIRD));
    // They stay apart: writing in one ends it there.
    write(&mut doc, id, 2, 2, "");
    assert_eq!(drawn(&doc, id, "over two").insertion_point.x, 75.0);
    write(&mut doc, id, 2, 1, "x");
    assert_eq!(drawn(&doc, id, "over two").insertion_point.x, 25.0);
    write(&mut doc, id, 2, 1, "");
    // Its columns are not as wide as it.
    let fit = TableEdit::Fit {
        cells: [2, 0, 2, 0],
        columns: true,
        rows: false,
    };
    edit(&mut doc, id, fit);
    assert!(
        table(&doc, id).columns[0].width < 12.0,
        "as its others need"
    );
    // A side given takes it off.
    let left = TableEdit::Align {
        cells: A3,
        across: Some(CellSide::Start),
        up: None,
    };
    edit(&mut doc, id, left);
    assert_eq!(cell(&doc, id, 2, 0).flow.over, None);
    assert_eq!(drawn(&doc, id, "over").attachment_point, A::TopLeft);
}

#[test]
fn a_text_is_centered_over_the_cells_under_it() {
    let (mut doc, id) = drawing();
    edit(
        &mut doc,
        id,
        TableEdit::InsertRows {
            row: 3,
            count: 1,
            after: true,
        },
    );
    let column = [2, 0, 4, 0];
    format(&mut doc, id, column, CellFormat::Over(Some(Over::Column)));
    write(&mut doc, id, 3, 0, "");
    let text = drawn(&doc, id, "1");
    assert_eq!(text.attachment_point, A::MiddleCenter);
    assert!((text.insertion_point.y + 33.5).abs() < 1e-9);
    assert!(
        [-29.0, -38.0]
            .iter()
            .all(|y| !ruled(&doc, id, false, *y, [0.0, 50.0]))
    );
    assert!(
        [-29.0, -38.0]
            .iter()
            .all(|y| ruled(&doc, id, false, *y, [50.0, 150.0]))
    );
    // One that needs more raises the last row.
    write(&mut doc, id, 2, 0, "one\ntwo\nthree\nfour");
    let tall = heights(&doc, id);
    assert_eq!((tall[2], tall[3]), (9.0, 9.0));
    assert!(
        (tall[4] - (text_rise(4.5, 4) + 3.0 - 18.0)).abs() < 1e-9,
        "{tall:?}"
    );
    // The other way replaces it, and moving it up or down takes it off.
    let up = TableEdit::Align {
        cells: column,
        across: None,
        up: Some(CellSide::End),
    };
    edit(&mut doc, id, up);
    assert_eq!(cell(&doc, id, 2, 0).flow.over, None);
    assert_eq!(drawn(&doc, id, "one").attachment_point, A::BottomCenter);
}

#[test]
fn rows_and_columns_put_among_them_join_them() {
    let (mut doc, id) = drawing();
    let over = |cells, over| TableEdit::Format(cells, CellFormat::Over(Some(over)));
    let ways = |doc: &Document, row: usize| -> Vec<Option<Over>> {
        let line = &table(doc, id).rows[row].cells;
        line.iter().map(|c| Flow::of(c).over).collect()
    };
    edit(&mut doc, id, over([2, 0, 3, 0], Over::Column));
    edit(&mut doc, id, over([2, 1, 2, 2], Over::Row));
    for (row, count) in [(2, 2), (5, 1)] {
        let after = true;
        edit(&mut doc, id, TableEdit::InsertRows { row, count, after });
    }
    let (row, column) = (Some(Over::Row), Some(Over::Column));
    assert_eq!(ways(&doc, 2), [column, row, row]);
    assert_eq!(ways(&doc, 3), [column, row, row]);
    assert_eq!(ways(&doc, 5), [column, None, None]);
    assert_eq!(ways(&doc, 6), [None, None, None], "past the last one");
    for (column, count) in [(1, 1), (3, 1)] {
        let after = true;
        edit(
            &mut doc,
            id,
            TableEdit::InsertColumns {
                column,
                count,
                after,
            },
        );
    }
    assert_eq!(ways(&doc, 2), [column, row, row, row, None]);
}

#[test]
fn what_cannot_be_centered_over_others_is_refused() {
    let (mut doc, id) = drawing();
    let over = |cells, over| TableEdit::Format(cells, CellFormat::Over(Some(over)));
    assert!(fails(&mut doc, id, over(A3, Over::Row)).contains("over several cells"));
    assert!(fails(&mut doc, id, over([2, 0, 2, 2], Over::Column)).contains("over several"));
    assert!(fails(&mut doc, id, over([0, 0, 0, 2], Over::Row)).contains("titles and merged"));
    edit(&mut doc, id, TableEdit::Merge([2, 0, 2, 1], MergeHow::All));
    // The merged ones are left as they are.
    edit(&mut doc, id, over([2, 0, 2, 2], Over::Row));
    assert_eq!(cell(&doc, id, 2, 0).flow.over, None);
    assert_eq!(cell(&doc, id, 2, 2).flow.over, Some(Over::Row));
    // Nor a title given the format of one that is.
    let clip = Box::new(doc.copy_table_cells(id, [2, 2, 2, 2]).unwrap());
    edit(&mut doc, id, TableEdit::Unmerge([0, 0, 0, 2]));
    write(&mut doc, id, 0, 0, "a title");
    edit(&mut doc, id, TableEdit::Paint([0, 0, 0, 2], clip));
    assert_eq!(drawn(&doc, id, "a title").insertion_point.x, 25.0);
    // Nor one way over a cell that has the other.
    edit(&mut doc, id, TableEdit::Unmerge([2, 0, 2, 1]));
    edit(&mut doc, id, over([2, 0, 2, 1], Over::Row));
    write(&mut doc, id, 2, 0, "one way");
    assert_eq!(drawn(&doc, id, "one way").insertion_point.x, 50.0);
    edit(&mut doc, id, over([2, 1, 3, 1], Over::Column));
    assert_eq!(drawn(&doc, id, "one way").insertion_point.x, 25.0);
    // A block goes over none, and is not set in lines.
    crate::table_edit::tests::change(&mut doc, id, |table| {
        let cell = &mut table.rows[3].cells[0];
        cell.contents = vec![acadrust::entities::CellContent::block(
            acadrust::Handle::new(0x1f),
        )];
        cell.cell_type = acadrust::entities::CellType::Block;
    });
    edit(&mut doc, id, over([3, 0, 3, 1], Over::Row));
    assert_eq!(Flow::of(&table(&doc, id).rows[3].cells[0]), Flow::default());
}

#[test]
fn a_text_is_justified() {
    let (mut doc, id) = drawing();
    let text = "one two three four five six\nseven";
    write(&mut doc, id, 2, 0, text);
    let tall = heights(&doc, id);
    for flow in [CellFormat::Fitting(Fitting::Line), CellFormat::Stack(true)] {
        format(&mut doc, id, A3, flow);
    }
    format(
        &mut doc,
        id,
        [2, 0, 2, 1],
        CellFormat::Over(Some(Over::Row)),
    );
    format(&mut doc, id, A3, CellFormat::Justify(true));
    let now = cell(&doc, id, 2, 0);
    assert!(now.emphasis.justified && now.hold.is_none());
    assert_eq!((now.text.as_str(), now.flow), (text, Flow::default()));
    assert_eq!(heights(&doc, id), tall);
    let drawn_ = drawn(&doc, id, "one two");
    assert!(drawn_.value.starts_with("\\pxqj;one"), "{}", drawn_.value);
    assert_eq!(drawn_.rectangle_width, 47.0);
    // With bold, and written again.
    let bold = CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    };
    format(&mut doc, id, A3, bold);
    write(&mut doc, id, 2, 0, "other");
    let now = cell(&doc, id, 2, 0);
    assert!(now.emphasis.justified && now.emphasis.bold);
    assert_eq!(now.text, "other");
    // Any side takes it off, and the other one stays.
    let right = TableEdit::Align {
        cells: A3,
        across: Some(CellSide::End),
        up: None,
    };
    edit(&mut doc, id, right);
    let now = cell(&doc, id, 2, 0);
    assert!(!now.emphasis.justified && now.emphasis.bold);
    format(&mut doc, id, A3, CellFormat::Justify(true));
    format(
        &mut doc,
        id,
        [2, 0, 2, 1],
        CellFormat::Over(Some(Over::Row)),
    );
    assert!(!cell(&doc, id, 2, 0).emphasis.justified);
}

#[test]
fn it_goes_with_the_cell_s_format() {
    let (mut doc, id) = drawing();
    format(&mut doc, id, A3, CellFormat::Fitting(Fitting::Shrink));
    format(&mut doc, id, A3, CellFormat::Stack(true));
    let flow = cell(&doc, id, 2, 0).flow;
    assert_eq!(
        flow,
        Flow {
            indent: 0,
            fitting: Fitting::Shrink,
            stacked: true,
            over: None
        }
    );
    let clip = Box::new(doc.copy_table_cells(id, A3).unwrap());
    edit(&mut doc, id, TableEdit::Paint([3, 0, 3, 0], clip.clone()));
    edit(&mut doc, id, TableEdit::Paste([3, 1, 3, 1], clip));
    assert_eq!(cell(&doc, id, 3, 0).flow, flow);
    assert_eq!(cell(&doc, id, 3, 1).flow, flow);
    assert_eq!(says(&doc, id)[3], "4 1 6");
    write(&mut doc, id, 3, 0, "");
    write(&mut doc, id, 3, 0, "new");
    assert_eq!(cell(&doc, id, 3, 0).flow, flow, "kept while it is empty");
    format(&mut doc, id, [2, 0, 3, 2], CellFormat::Clear);
    assert_eq!(cell(&doc, id, 3, 0).flow, Flow::default());
}

#[test]
fn files_keep_it() {
    let make = || {
        let (mut doc, id) = drawing();
        write(&mut doc, id, 2, 0, LONG);
        write(&mut doc, id, 2, 1, "");
        format(
            &mut doc,
            id,
            [2, 0, 2, 1],
            CellFormat::Fitting(Fitting::Line),
        );
        format(
            &mut doc,
            id,
            [2, 0, 2, 1],
            CellFormat::Over(Some(Over::Row)),
        );
        format(&mut doc, id, [3, 0, 3, 0], CellFormat::Stack(true));
        format(&mut doc, id, [3, 1, 3, 1], CellFormat::Justify(true));
        (doc, id)
    };
    let (before, id) = make();
    let flows = |doc: &Document| {
        [(2, 0), (2, 1), (3, 0), (3, 1)].map(|(r, c)| doc.table_cell(id, r, c).unwrap().flow)
    };
    let seen = drawn(&before, id, "long").value;
    read_back(make, |doc, id, how| {
        // The text says itself whether it is justified, and the block is
        // stored in every version.
        assert!(cell(doc, id, 3, 1).emphasis.justified, "{how}");
        assert_eq!(drawn(doc, id, "long").value, seen, "{how}");
        // DWG 2010 and DXF 2007, and later, have a place for the rest.
        let (version, kind) = how.split_once(" table.").unwrap();
        if version > if kind == "dwg" { "AC1021" } else { "AC1018" } {
            assert_eq!(flows(doc), flows(&before), "{how}");
        }
    });
}
