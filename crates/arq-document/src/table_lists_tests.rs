use super::*;
use crate::table_edit::tests::{
    alignment, change, drawing, edit, fails, heights, read_back, table, write,
};
use crate::table_edit::{MergeHow, TableEdit};
use crate::table_format::CellFormat;
use crate::{Document, EntityId, NumberFormat};

const FIRST: CellBox = [2, 0, 2, 0];
const DOWN: CellBox = [2, 0, 3, 0];
const ALL: CellBox = [2, 0, 3, 2];

fn put(doc: &mut Document, id: EntityId, cells: CellBox, change: CellList) -> bool {
    edit(doc, id, TableEdit::List(cells, change))
}

fn mark(mark: &str) -> CellList {
    CellList::Mark(mark.to_owned())
}

fn text(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn kept(doc: &Document, id: EntityId, row: usize, column: usize) -> &str {
    table(doc, id).rows[row].cells[column].text_value()
}

fn indent(doc: &mut Document, id: EntityId, cells: CellBox, deeper: bool) -> bool {
    edit(
        doc,
        id,
        TableEdit::Format(cells, CellFormat::Indent(deeper)),
    )
}

fn words(doc: &mut Document, id: EntityId) {
    for (row, column, text) in [
        (2, 0, "one\ntwo"),
        (3, 0, "three"),
        (2, 1, "four"),
        (3, 1, ""),
    ] {
        write(doc, id, row, column, text);
    }
}

#[test]
fn numbers_go_on_down_the_column() {
    let (mut doc, id) = drawing();
    words(&mut doc, id);
    assert_eq!(alignment(&doc, id, 2, 0) % 3, 2, "centered");
    let tall = heights(&doc, id)[2];
    assert!(put(&mut doc, id, ALL, mark("1.")));
    assert_eq!(text(&doc, id, 2, 0), "1.\tone\n2.\ttwo");
    assert_eq!(text(&doc, id, 3, 0), "3.\tthree");
    assert_eq!(text(&doc, id, 2, 1), "1.\tfour", "each column by itself");
    assert_eq!(text(&doc, id, 3, 1), "", "an empty one stays so");
    assert_eq!(text(&doc, id, 2, 2), "3", "and a number");
    assert_eq!(alignment(&doc, id, 2, 0) % 3, 1, "at the left");
    assert_eq!(alignment(&doc, id, 2, 2) % 3, 2);
    assert_eq!(heights(&doc, id)[2], tall, "in the same lines");
    // Hung from their marks, as high as the letters are: 4.5.
    assert_eq!(kept(&doc, id, 3, 0), "\\pi-9,l9,t9;3.\tthree");
    assert!(!put(&mut doc, id, ALL, mark("1.")), "nothing changes");
    assert!(put(&mut doc, id, DOWN, mark("A)")));
    assert_eq!(text(&doc, id, 3, 0), "C)\tthree");
    assert!(put(&mut doc, id, [3, 0, 3, 0], CellList::FromOne));
    assert_eq!(text(&doc, id, 3, 0), "A)\tthree");
    assert!(put(&mut doc, id, [3, 0, 3, 0], CellList::GoOn));
    assert_eq!(text(&doc, id, 3, 0), "C)\tthree");
    write(&mut doc, id, 3, 1, "five");
    assert!(put(&mut doc, id, [3, 0, 3, 2], CellList::GoOn));
    assert_eq!(text(&doc, id, 3, 1), "B)\tfive", "as the first column's");
    assert!(put(&mut doc, id, ALL, CellList::Clear));
    assert_eq!(text(&doc, id, 2, 0), "one\ntwo");
    assert_eq!(kept(&doc, id, 2, 0), "one\\Ptwo");
    assert!(put(&mut doc, id, DOWN, mark("•")));
    assert_eq!(text(&doc, id, 2, 0), "•\tone\n•\ttwo");
}

#[test]
fn what_takes_no_list_says_so() {
    let (mut doc, id) = drawing();
    for (change, why) in [
        (mark("•"), "only texts take a list"),
        (mark("-"), "not a list's mark"),
        (CellList::Clear, "no bullets nor numbers in the cells"),
        (CellList::FromOne, "no numbers in the cells"),
        (CellList::GoOn, "no numbers in the cells above"),
    ] {
        let said = fails(&mut doc, id, TableEdit::List(DOWN, change));
        assert!(said.contains(why), "{said}");
    }
    words(&mut doc, id);
    let over = |over| TableEdit::Format([3, 0, 3, 1], CellFormat::Over(over));
    edit(&mut doc, id, over(Some(Over::Row)));
    let said = fails(&mut doc, id, TableEdit::List([3, 0, 3, 0], mark("•")));
    assert!(said.contains("only texts"), "{said}");
    let was = doc.table_cell(id, 3, 0).unwrap();
    write(&mut doc, id, 3, 0, "•\tthree");
    let now = doc.table_cell(id, 3, 0).unwrap();
    assert_eq!((now.flow, now.alignment), (was.flow, was.alignment));
    change(&mut doc, id, |table| {
        table.rows[2].cells[0].set_text("{\\H2x;one} two");
    });
    let said = fails(&mut doc, id, TableEdit::List(FIRST, mark("•")));
    assert!(said.contains("formatting codes"), "{said}");
    assert!(fails(&mut doc, id, TableEdit::List([9, 0, 9, 0], mark("•"))).contains("no such"));
}

#[test]
fn a_list_written_in_a_cell_goes_in_lines_from_the_left() {
    let (mut doc, id) = drawing();
    edit(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Fitting(Fitting::Line)),
    );
    edit(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Stack(true)),
    );
    write(&mut doc, id, 2, 0, "•\tone\n\t◦\ttwo\tthree");
    let cell = doc.table_cell(id, 2, 0).unwrap();
    assert_eq!(cell.text, "•\tone\n\t◦\ttwo three");
    assert!(kept(&doc, id, 2, 0).starts_with("\\pi-"), "hung");
    assert_eq!(cell.hold, None);
    assert_eq!((cell.flow, cell.alignment % 3), (Flow::default(), 1));
    // One centered afterwards stays so when it is written again.
    let middle = TableEdit::Align {
        cells: FIRST,
        across: Some(CellSide::Middle),
        up: None,
    };
    edit(&mut doc, id, middle);
    write(&mut doc, id, 2, 0, "•\tone");
    assert_eq!(alignment(&doc, id, 2, 0) % 3, 2);
    // A number with a mark is a text.
    let money = CellFormat::Number(Some(NumberFormat::default()));
    edit(&mut doc, id, TableEdit::Format([3, 0, 3, 0], money));
    write(&mut doc, id, 3, 0, "1.\t5");
    assert_eq!(text(&doc, id, 3, 0), "1.\t5");
    write(&mut doc, id, 3, 0, "1.\t");
    assert_eq!(text(&doc, id, 3, 0), "1.\t");
}

#[test]
fn the_codes_follow_the_size_of_the_letters() {
    let (mut doc, id) = drawing();
    words(&mut doc, id);
    put(&mut doc, id, FIRST, mark("•"));
    assert_eq!(
        kept(&doc, id, 2, 0),
        "\\pi-6.75,l6.75,t6.75;•\tone\\P•\ttwo"
    );
    edit(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Height(3.0)),
    );
    assert_eq!(kept(&doc, id, 2, 0), "\\pi-4.5,l4.5,t4.5;•\tone\\P•\ttwo");
    let bold = CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    };
    edit(&mut doc, id, TableEdit::Format(FIRST, bold));
    edit(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Justify(true)),
    );
    let value = kept(&doc, id, 2, 0).to_owned();
    assert!(value.contains("|b1"), "{value}");
    assert!(
        value.contains("\\pxqj;\\pi-4.5,l4.5,t4.5;•\tone"),
        "{value}"
    );
    assert_eq!(text(&doc, id, 2, 0), "•\tone\n•\ttwo");
    let mut big = table(&doc, id).clone();
    big.rows[2].cells[0].contents[0].geometry = Some(acadrust::entities::CellContentGeometry {
        distance_to_top_left: acadrust::types::Vector3::ZERO,
        distance_to_center: acadrust::types::Vector3::ZERO,
        width: 1.0,
        height: 1.0,
        outer_width: 1.0,
        outer_height: 1.0,
        flags: 0,
    });
    crate::table_scale::scale(doc.cad(), &mut big, 2.0);
    assert!(big.rows[2].cells[0].contents[0].geometry.is_none());
    let value = big.rows[2].cells[0].text_value();
    assert!(value.contains("\\pi-9,l9,t9;"), "{value}");
    // As another program hung it, until its letters change.
    let theirs = "\\pi-12,l12,t12;•\tone\\P•\ttwo";
    change(&mut doc, id, |table| {
        table.rows[2].cells[0].set_text(theirs)
    });
    write(&mut doc, id, 3, 1, "other");
    edit(
        &mut doc,
        id,
        TableEdit::InsertRows {
            row: 2,
            count: 1,
            after: false,
        },
    );
    assert_eq!(kept(&doc, id, 3, 0), theirs);
    edit(
        &mut doc,
        id,
        TableEdit::Format([3, 0, 3, 0], CellFormat::Height(4.0)),
    );
    assert_eq!(kept(&doc, id, 3, 0), "\\pi-6,l6,t6;•\tone\\P•\ttwo");
}

#[test]
fn a_text_goes_from_the_side_of_its_cell() {
    let (mut doc, id) = drawing();
    words(&mut doc, id);
    let said = fails(
        &mut doc,
        id,
        TableEdit::Format(ALL, CellFormat::Indent(false)),
    );
    assert!(said.contains("at the side"), "{said}");
    assert!(indent(&mut doc, id, ALL, true));
    for (row, column) in [(2, 0), (3, 1), (2, 2)] {
        let cell = doc.table_cell(id, row, column).unwrap();
        assert_eq!(
            (cell.flow.indent, cell.alignment % 3),
            (1, 1),
            "{row} {column}"
        );
    }
    for _ in 0..7 {
        indent(&mut doc, id, FIRST, true);
    }
    let said = fails(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Indent(true)),
    );
    assert!(said.contains("largest"), "{said}");
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().flow.indent, 8);
    // In the middle it is far from both sides.
    let to = |across| TableEdit::Align {
        cells: ALL,
        across: Some(across),
        up: None,
    };
    edit(&mut doc, id, to(CellSide::End));
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().flow.indent, 8);
    edit(&mut doc, id, to(CellSide::Middle));
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().flow.indent, 0);
    // One all of it deeper comes back by its levels, once at the side.
    write(&mut doc, id, 2, 0, "\t•\tone\n\t\t◦\ttwo");
    indent(&mut doc, id, FIRST, true);
    assert!(indent(&mut doc, id, FIRST, false));
    assert_eq!(text(&doc, id, 2, 0), "\t•\tone\n\t\t◦\ttwo");
    assert!(indent(&mut doc, id, FIRST, false));
    assert_eq!(text(&doc, id, 2, 0), "•\tone\n\t◦\ttwo");
    let said = fails(
        &mut doc,
        id,
        TableEdit::Format(FIRST, CellFormat::Indent(false)),
    );
    assert!(said.contains("at the side"), "{said}");
    let over = CellFormat::Over(Some(Over::Row));
    edit(&mut doc, id, TableEdit::Format([3, 0, 3, 1], over));
    let said = fails(
        &mut doc,
        id,
        TableEdit::Format([3, 0, 3, 1], CellFormat::Indent(true)),
    );
    assert!(said.contains("centered over"), "{said}");
}

#[test]
fn an_indent_takes_room_from_the_text() {
    use acadrust::EntityType;
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "four words in lines");
    let place = |doc: &Document| {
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
            .find_map(|h| match cad.get_entity(*h) {
                Some(EntityType::MText(t)) if t.value.contains("four") => {
                    Some((t.insertion_point.x, t.rectangle_width))
                }
                _ => None,
            })
            .unwrap()
    };
    let to = |across| TableEdit::Align {
        cells: FIRST,
        across: Some(across),
        up: None,
    };
    edit(&mut doc, id, to(CellSide::Start));
    let (x, wide) = place(&doc);
    let tall = heights(&doc, id)[2];
    for _ in 0..4 {
        indent(&mut doc, id, FIRST, true);
    }
    // Four steps of a height and a half, of 4.5.
    let (inner, narrow) = place(&doc);
    assert!((inner - x - 27.0).abs() < 1e-9 && (wide - narrow - 27.0).abs() < 1e-9);
    assert!(heights(&doc, id)[2] > tall, "in more lines");
    edit(&mut doc, id, to(CellSide::End));
    let (inner, narrow) = place(&doc);
    assert!((x + wide - inner - 27.0).abs() < 1e-9 && (wide - narrow - 27.0).abs() < 1e-9);
    // As wide as it needs, the indent counted.
    let fit = |cells| TableEdit::Fit {
        cells,
        columns: true,
        rows: false,
    };
    edit(&mut doc, id, fit(FIRST));
    let with = table(&doc, id).columns[0].width;
    for _ in 0..4 {
        indent(&mut doc, id, FIRST, false);
    }
    edit(&mut doc, id, fit(FIRST));
    let without = table(&doc, id).columns[0].width;
    assert!((with - without - 27.0).abs() < 1e-6, "{with} {without}");
}

#[test]
fn lists_and_indents_are_kept_in_every_version_that_can() {
    let make = || {
        let (mut doc, id) = drawing();
        words(&mut doc, id);
        put(&mut doc, id, DOWN, mark("a)"));
        write(&mut doc, id, 3, 1, "–\tone\n\t•\ttwo");
        indent(&mut doc, id, FIRST, true);
        (doc, id)
    };
    read_back(make, |doc, id, how| {
        assert_eq!(text(doc, id, 2, 0), "a)\tone\nb)\ttwo", "{how}");
        assert_eq!(text(doc, id, 3, 1), "–\tone\n\t•\ttwo", "{how}");
        // DWG 2010 and DXF 2007, and later, have a place for the indent.
        let (version, kind) = how.split_once(" table.").unwrap();
        if version > if kind == "dwg" { "AC1021" } else { "AC1018" } {
            assert_eq!(doc.table_cell(id, 2, 0).unwrap().flow.indent, 1, "{how}");
        }
        // What is read can be changed.
        assert!(put(doc, id, DOWN, mark("•")), "{how}");
        assert_eq!(text(doc, id, 3, 0), "•\tthree", "{how}");
    });
}

#[test]
fn a_table_made_with_lists_hangs_them() {
    let (mut doc, _) = drawing();
    let texts = vec![vec![], vec!["•\tone".to_owned()]];
    let spec = crate::TableSpec {
        insertion: arq_geometry::Point2::new(0.0, 0.0).unwrap(),
        columns: 1,
        column_width: 50.0,
        data_rows: 1,
        row_lines: 1,
        style: None,
        row_kinds: None,
        texts,
        extras: Default::default(),
    };
    let id = doc.add_table(&spec).unwrap();
    assert!(kept(&doc, id, 1, 0).starts_with("\\pi-"));
}

#[test]
fn a_list_in_one_line_is_drawn_with_no_tabs() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "•\tone\n\t◦\ttwo");
    let line = CellFormat::Fitting(Fitting::Line);
    edit(&mut doc, id, TableEdit::Format(FIRST, line));
    let said = doc
        .cad()
        .entities()
        .any(|e| matches!(e, acadrust::EntityType::MText(t) if t.value.ends_with("• one ◦ two")));
    assert!(said);
    assert_eq!(text(&doc, id, 2, 0), "•\tone\n\t◦\ttwo");
}

#[test]
fn a_merged_cell_cut_by_the_box_and_a_block_stay_as_they_were() {
    let (mut doc, id) = drawing();
    words(&mut doc, id);
    write(&mut doc, id, 3, 1, "five");
    let first = [2, 0, 2, 1];
    edit(&mut doc, id, TableEdit::Merge(first, MergeHow::All));
    change(&mut doc, id, |table| {
        table.rows[2].cells[1].set_text("hidden");
        let cell = &mut table.rows[3].cells[2];
        let door = acadrust::Handle::new(0x1f);
        cell.contents = vec![acadrust::entities::CellContent::block(door)];
        cell.cell_type = acadrust::entities::CellType::Block;
    });
    assert!(put(&mut doc, id, [2, 1, 3, 1], mark("•")));
    assert_eq!(kept(&doc, id, 2, 1), "hidden");
    assert_eq!(text(&doc, id, 3, 1), "•\tfive");
    assert!(indent(&mut doc, id, [3, 1, 3, 2], true));
    let flow = |doc: &Document, column: usize| Flow::of(&table(doc, id).rows[3].cells[column]);
    assert_eq!((flow(&doc, 1).indent, flow(&doc, 2).indent), (1, 0));
}

#[test]
fn an_indent_is_of_texts_from_a_side() {
    let (mut doc, id) = drawing();
    words(&mut doc, id);
    indent(&mut doc, id, FIRST, true);
    let cell = table(&doc, id).rows[2].cells[0].clone();
    let left = |cell: &TableCell| {
        let table = table(&doc, id);
        looks(doc.cad(), table)(2, 0).inset(cell).left
    };
    let none = {
        let mut cell = cell.clone();
        Flow::change(&mut cell, |flow| flow.indent = 0);
        left(&cell)
    };
    assert!((left(&cell) - none - 6.75).abs() < 1e-9);
    let mut block = cell.clone();
    block.cell_type = acadrust::entities::CellType::Block;
    let mut over = cell.clone();
    Flow::change(&mut over, |flow| flow.over = Some(Over::Row));
    let mut far = cell;
    Flow::change(&mut far, |flow| flow.indent = 99);
    assert_eq!([left(&block), left(&over)], [none, none]);
    assert_eq!(Flow::of(&far).indent, MOST_INDENT);
}
