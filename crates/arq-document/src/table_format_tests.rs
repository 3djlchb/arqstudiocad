use super::*;
use crate::cell_text::{Emphasis, NumberKind};
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::EntityId;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{
    alignment, change, drawing, edit, fails, heights, read_back, says, table, write,
};
use crate::translate::handle;
use acadrust::EntityType;

fn format(doc: &mut Document, id: EntityId, cells: CellBox, format: CellFormat) -> bool {
    edit(doc, id, TableEdit::Format(cells, format))
}

fn emphasis(bold: Option<bool>, italic: Option<bool>, underline: Option<bool>) -> CellFormat {
    CellFormat::Emphasis {
        bold,
        italic,
        underline,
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

/// The lines the table's block draws, as rounded ends, in order.
fn lines(doc: &Document, id: EntityId) -> Vec<[f64; 4]> {
    let block = table(doc, id).block_record_handle.unwrap();
    let record = doc.cad().block_records.iter().find(|r| r.handle == block);
    let mut lines: Vec<[f64; 4]> = record
        .unwrap()
        .entity_handles
        .iter()
        .filter_map(|h| match doc.cad().get_entity(*h) {
            Some(EntityType::Line(l)) => Some([l.start.x, l.start.y, l.end.x, l.end.y]),
            _ => None,
        })
        .collect();
    lines.sort_by(|a, b| a.partial_cmp(b).unwrap());
    lines
}

/// Whether a line is drawn at `x` and `y`, in its middle.
fn drawn(lines: &[[f64; 4]], x: f64, y: f64) -> bool {
    lines.iter().any(|[x0, y0, x1, y1]| {
        let on = |a: f64, b: f64, v: f64| a.min(b) - 1e-9 <= v && v <= a.max(b) + 1e-9;
        on(*x0, *x1, x) && on(*y0, *y1, y)
    })
}

#[test]
fn texts_take_a_height_and_a_color_and_their_rows_follow() {
    let (mut doc, id) = drawing();
    let cells = [2, 0, 2, 1];
    assert!(format(&mut doc, id, cells, CellFormat::Height(9.0)));
    let red = Color::Index(1);
    assert!(format(&mut doc, id, cells, CellFormat::Color(Some(red))));
    let cell = |doc: &Document, column| doc.table_cell(id, 2, column).unwrap();
    assert_eq!((cell(&doc, 1).height, cell(&doc, 1).color), (9.0, red));
    assert_eq!(
        (cell(&doc, 2).height, cell(&doc, 2).color),
        (4.5, Color::ByBlock)
    );
    assert_eq!(heights(&doc, id), [11.0, 9.0, 15.0, 9.0]);
    assert!(!format(&mut doc, id, cells, CellFormat::Height(9.0)));
    // What is written later has them too, and so has an empty cell.
    write(&mut doc, id, 2, 0, "");
    write(&mut doc, id, 2, 0, "new");
    assert_eq!((cell(&doc, 0).height, cell(&doc, 0).color), (9.0, red));
    assert!(format(&mut doc, id, cells, CellFormat::Color(None)));
    assert_eq!(cell(&doc, 0).color, Color::ByBlock);
    assert_eq!(cell(&doc, 0).height, 9.0);
}

#[test]
fn texts_grow_and_shrink_by_steps() {
    for (height, up, down) in [
        (4.5, 5.0, 4.0),
        (6.0, 6.5, 5.5),
        (4.7, 5.0, 4.5),
        (0.18, 0.2, 0.16),
        (2.5, 2.6, 2.4),
        (100.0, 110.0, 90.0),
        (1.0, 1.1, 0.9),
    ] {
        assert_eq!((grown(height, true), grown(height, false)), (up, down));
    }
    let (mut doc, id) = drawing();
    format(&mut doc, id, [0, 0, 2, 2], CellFormat::Grow(true));
    let height = |row| doc.table_cell(id, row, 0).unwrap().height;
    assert_eq!(
        [height(0), height(1), height(2), height(3)],
        [6.5, 5.0, 5.0, 4.5]
    );
}

#[test]
fn a_text_style_with_a_height_keeps_it() {
    let (mut doc, id) = drawing();
    let style = doc.cad_mut().text_styles.iter_mut().next().unwrap();
    style.height = 3.0;
    for change in [CellFormat::Height(9.0), CellFormat::Grow(true)] {
        let error = fails(&mut doc, id, TableEdit::Format([2, 0, 2, 0], change));
        assert!(error.contains("fixed height"), "{error}");
    }
}

#[test]
fn cells_are_filled_or_not() {
    let (mut doc, id) = drawing();
    let fill = |doc: &Document, row, column| doc.table_cell(id, row, column).unwrap().fill;
    assert_eq!(fill(&doc, 2, 1), None);
    let green = Color::Rgb { r: 1, g: 200, b: 3 };
    format(&mut doc, id, [2, 1, 3, 1], CellFormat::Fill(Some(green)));
    assert_eq!(
        [fill(&doc, 2, 1), fill(&doc, 3, 1), fill(&doc, 2, 0)],
        [Some(green), Some(green), None]
    );
    format(
        &mut doc,
        id,
        [2, 1, 2, 1],
        CellFormat::Fill(Some(Color::None)),
    );
    assert_eq!(fill(&doc, 2, 1), None);
    assert!(
        table(&doc, id).rows[2].cells[1]
            .style
            .as_ref()
            .unwrap()
            .sets(P::BACKGROUND_COLOR)
    );
    format(&mut doc, id, [2, 1, 3, 1], CellFormat::Fill(None));
    assert_eq!(fill(&doc, 3, 1), None);
    assert!(
        !table(&doc, id).rows[3].cells[1]
            .style
            .as_ref()
            .unwrap()
            .sets(P::BACKGROUND_COLOR)
    );
}

#[test]
fn texts_are_written_bold_italic_and_underlined() {
    let (mut doc, id) = drawing();
    let cells = [2, 0, 3, 0];
    format(&mut doc, id, cells, emphasis(Some(true), None, None));
    format(&mut doc, id, [2, 0, 2, 0], emphasis(None, None, Some(true)));
    let how = |doc: &Document, row| doc.table_cell(id, row, 0).unwrap();
    let both = Emphasis {
        bold: true,
        underline: true,
        ..Emphasis::default()
    };
    assert_eq!(how(&doc, 2).emphasis, both);
    assert_eq!((how(&doc, 2).text.as_str(), how(&doc, 2).hold), ("1", None));
    // It is still written in.
    write(&mut doc, id, 2, 0, "one");
    assert_eq!(
        (how(&doc, 2).text.as_str(), how(&doc, 2).emphasis),
        ("one", both)
    );
    format(
        &mut doc,
        id,
        cells,
        emphasis(Some(false), Some(true), Some(false)),
    );
    let italic = Emphasis {
        italic: true,
        ..Emphasis::default()
    };
    assert_eq!([how(&doc, 2).emphasis, how(&doc, 3).emphasis], [italic; 2]);
}

#[test]
fn borders_are_shown_and_hidden_round_and_between_cells() {
    // Columns at 0, 50, 100 and 150; rows at 0, -11, -20, -29 and -38.
    let cells = [2, 0, 3, 1];
    let see = |which: CellBorders| {
        let (mut doc, id) = drawing();
        format(
            &mut doc,
            id,
            [0, 0, 3, 2],
            CellFormat::Borders(CellBorders::Hidden),
        );
        assert!(lines(&doc, id).is_empty());
        format(&mut doc, id, cells, CellFormat::Borders(which));
        let lines = lines(&doc, id);
        // Over, under, left and right of the box, between its rows and its
        // columns, and beyond it.
        [
            (25., -20.),
            (75., -38.),
            (0., -25.),
            (100., -35.),
            (75., -29.),
            (50., -25.),
            (125., -29.),
        ]
        .map(|(x, y)| drawn(&lines, x, y))
    };
    let (yes, no) = (true, false);
    assert_eq!(see(CellBorders::All), [yes, yes, yes, yes, yes, yes, no]);
    assert_eq!(see(CellBorders::Outer), [yes, yes, yes, yes, no, no, no]);
    assert_eq!(see(CellBorders::Inner), [no, no, no, no, yes, yes, no]);
    assert_eq!(see(CellBorders::Top), [yes, no, no, no, no, no, no]);
    assert_eq!(see(CellBorders::Bottom), [no, yes, no, no, no, no, no]);
    assert_eq!(see(CellBorders::Style), [yes, yes, yes, yes, yes, yes, no]);
}

#[test]
fn the_border_of_a_merged_cell_goes_no_further_than_the_box() {
    // Under the title, over one column only.
    let (mut doc, id) = drawing();
    let before = lines(&doc, id);
    assert!(drawn(&before, 75., -11.));
    format(
        &mut doc,
        id,
        [1, 1, 1, 1],
        CellFormat::Borders(CellBorders::Hidden),
    );
    let now = lines(&doc, id);
    assert!(!drawn(&now, 75., -11.));
    assert!(drawn(&now, 25., -11.) && drawn(&now, 125., -11.));
    // The title's own, over them all.
    let (mut doc, id) = drawing();
    format(
        &mut doc,
        id,
        [0, 0, 0, 2],
        CellFormat::Borders(CellBorders::Hidden),
    );
    let now = lines(&doc, id);
    for x in [25., 75., 125.] {
        assert!(!drawn(&now, x, 0.) && !drawn(&now, x, -11.));
    }
    format(
        &mut doc,
        id,
        [0, 0, 0, 2],
        CellFormat::Borders(CellBorders::Style),
    );
    assert_eq!(lines(&doc, id), before);
}

#[test]
fn numbers_are_shown_with_their_format() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 3, 1, "1234.5");
    // Over an empty cell and a text too.
    write(&mut doc, id, 3, 2, "");
    let cells = [2, 0, 3, 2];
    write(&mut doc, id, 2, 2, "none");
    format(&mut doc, id, cells, CellFormat::Number(Some(money())));
    assert_eq!(
        says(&doc, id)[2..],
        ["$ 1.00 $ 2.00 none", "$ 4.00 $ 1,234.50 ."]
    );
    write(&mut doc, id, 3, 2, "8");
    write(&mut doc, id, 2, 2, "9");
    assert_eq!(
        says(&doc, id)[2..],
        ["$ 1.00 $ 2.00 $ 9.00", "$ 4.00 $ 1,234.50 $ 8.00"]
    );
    let cell = doc.table_cell(id, 3, 1).unwrap();
    assert_eq!(
        (cell.text.as_str(), cell.shown.as_str()),
        ("1234.5", "$ 1,234.50")
    );
    assert_eq!(cell.number, Some(money()));
    // Written as it says, nothing changes.
    let same = [(3, 1, "1234.5".to_owned())];
    assert!(!doc.set_table_cells(id, &same, false).unwrap());
    format(&mut doc, id, [3, 1, 3, 1], CellFormat::Number(None));
    assert_eq!(says(&doc, id)[3], "$ 4.00 1234.5 $ 8.00");
    // The rows put in beside them have it.
    edit(
        &mut doc,
        id,
        TableEdit::InsertRows {
            row: 3,
            count: 1,
            after: true,
        },
    );
    write(&mut doc, id, 4, 0, "5");
    write(&mut doc, id, 4, 1, "5");
    assert_eq!(says(&doc, id)[4], "$ 5.00 5 .");
}

#[test]
fn decimals_go_up_and_down_from_those_typed() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 1, "2.25");
    write(&mut doc, id, 2, 2, "none");
    let cells = [2, 0, 2, 2];
    format(&mut doc, id, cells, CellFormat::Decimals(1));
    assert_eq!(says(&doc, id)[2], "1.0 2.250 none");
    for _ in 0..4 {
        edit(
            &mut doc,
            id,
            TableEdit::Format(cells, CellFormat::Decimals(-1)),
        );
    }
    assert_eq!(says(&doc, id)[2], "1 2 none");
    assert_eq!(doc.table_cell(id, 2, 1).unwrap().text, "2.25");
    for _ in 0..12 {
        edit(
            &mut doc,
            id,
            TableEdit::Format(cells, CellFormat::Decimals(1)),
        );
    }
    assert_eq!(says(&doc, id)[2], "1.00000000 2.25000000 none");
}

#[test]
fn commas_come_and_go_and_each_number_keeps_the_rest_of_its_format() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "1234.5");
    write(&mut doc, id, 2, 1, "1234.5");
    let cells = [2, 0, 2, 1];
    format(
        &mut doc,
        id,
        [2, 1, 2, 1],
        CellFormat::Number(Some(money())),
    );
    format(&mut doc, id, cells, CellFormat::Thousands(false));
    assert_eq!(says(&doc, id)[2], "1234.50 $ 1234.50 3");
    format(&mut doc, id, cells, CellFormat::Thousands(true));
    assert_eq!(says(&doc, id)[2], "1,234.50 $ 1,234.50 3");
}

#[test]
fn a_fill_is_seen_as_large_as_its_cell() {
    let (mut doc, id) = drawing();
    let green = Color::Index(3);
    format(&mut doc, id, [2, 1, 2, 1], CellFormat::Fill(Some(green)));
    let mut corners: Vec<(f64, f64)> = doc
        .drawing(id)
        .unwrap()
        .into_iter()
        .filter(|item| item.color == green)
        .filter_map(|item| match item.shape {
            Shape::Triangle(t) => Some(t.map(|p| (p.x(), p.y()))),
            _ => None,
        })
        .flatten()
        .collect();
    corners.sort_by(|a, b| a.partial_cmp(b).unwrap());
    corners.dedup();
    assert_eq!(
        corners,
        [
            (150.0, 171.0),
            (150.0, 180.0),
            (200.0, 171.0),
            (200.0, 180.0)
        ]
    );
}

#[test]
fn a_cell_goes_back_to_its_style_and_keeps_what_it_says() {
    let (mut doc, id) = drawing();
    let before = (table(&doc, id).clone(), lines(&doc, id));
    let cells = [2, 0, 3, 1];
    for each in all_of_them() {
        format(&mut doc, id, cells, each);
    }
    assert_eq!(
        says(&doc, id)[2],
        "{\\fArial|b1|i0|c0|p0;$ 1.00} {\\fArial|b1|i0|c0|p0;$ 2.00} 3"
    );
    format(&mut doc, id, cells, CellFormat::Clear);
    assert_eq!(says(&doc, id)[2..], ["1 2 3", "4 5 6"]);
    assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0, 9.0]);
    assert_eq!(lines(&doc, id), before.1);
    let looks = |table: &Table| {
        let look = looks(doc.cad(), table);
        (
            look(2, 0).height,
            look(2, 0).color,
            look(2, 0).fill,
            look(2, 0).alignment,
        )
    };
    assert_eq!(looks(table(&doc, id)), looks(&before.0));
    assert!(table(&doc, id).rows[2].cells[0].style.is_none());
    // The title, over the column, is no part of it.
    format(&mut doc, id, [0, 0, 0, 2], CellFormat::Height(9.0));
    format(&mut doc, id, [0, 0, 3, 0], CellFormat::Clear);
    assert_eq!(doc.table_cell(id, 0, 0).unwrap().height, 9.0);
}

/// One change of each kind.
fn all_of_them() -> [CellFormat; 6] {
    [
        CellFormat::Height(9.0),
        CellFormat::Color(Some(Color::Index(1))),
        CellFormat::Fill(Some(Color::Rgb {
            r: 10,
            g: 20,
            b: 30,
        })),
        CellFormat::Number(Some(money())),
        emphasis(Some(true), None, None),
        CellFormat::Borders(CellBorders::Hidden),
    ]
}

#[test]
fn a_formatted_table_is_read_back_in_every_version() {
    let make = || {
        let (mut doc, id) = drawing();
        for each in all_of_them() {
            format(&mut doc, id, [2, 0, 2, 1], each);
        }
        format(
            &mut doc,
            id,
            [3, 0, 3, 2],
            CellFormat::Fill(Some(Color::Index(3))),
        );
        format(
            &mut doc,
            id,
            [3, 1, 3, 1],
            CellFormat::Fill(Some(Color::None)),
        );
        write(&mut doc, id, 3, 2, "");
        format(
            &mut doc,
            id,
            [3, 2, 3, 2],
            CellFormat::Number(Some(money())),
        );
        format(&mut doc, id, [3, 2, 3, 2], CellFormat::Height(9.0));
        (doc, id)
    };
    let (own, id) = make();
    let drawn = lines(&own, id);
    read_back(make, |doc, id, what| {
        let numbers = !(what.starts_with("AC1015") || what.starts_with("AC1018"));
        let cell = doc.table_cell(id, 2, 1).unwrap();
        assert_eq!((cell.height, cell.color), (9.0, Color::Index(1)), "{what}");
        assert_eq!(
            cell.fill,
            Some(Color::Rgb {
                r: 10,
                g: 20,
                b: 30
            }),
            "{what}"
        );
        assert!(cell.emphasis.bold, "{what}");
        assert_eq!(cell.shown, "$ 2.00", "{what}");
        // Older versions keep what is shown, not the number.
        assert_eq!(cell.text, if numbers { "2" } else { "$ 2.00" }, "{what}");
        assert_eq!(cell.number, numbers.then(money), "{what}");
        let fills = [0, 1, 2].map(|column| doc.table_cell(id, 3, column).unwrap().fill);
        let green = Some(Color::Index(3));
        assert_eq!(fills, [green, None, green], "{what}");
        let empty = doc.table_cell(id, 3, 2).unwrap();
        assert_eq!((empty.text.as_str(), empty.height), ("", 9.0), "{what}");
        assert_eq!(empty.number, numbers.then(money), "{what}");
        assert_eq!(alignment(doc, id, 2, 1), 2, "{what}");
        assert_eq!(lines(doc, id), drawn, "{what}");
        // Edited, its block is made again from what was read.
        write(doc, id, 1, 0, "again");
        assert_eq!(lines(doc, id), drawn, "{what}, made again");
    });
}

#[test]
fn what_no_cell_can_have_is_refused() {
    let (mut doc, id) = drawing();
    let long = NumberFormat {
        decimals: 9,
        ..money()
    };
    for each in [
        CellFormat::Height(0.0),
        CellFormat::Height(f64::NAN),
        CellFormat::Color(Some(Color::None)),
        CellFormat::Number(Some(long)),
    ] {
        let error = fails(&mut doc, id, TableEdit::Format([2, 0, 2, 0], each));
        assert!(error.contains("that format"), "{error}");
    }
    let out = TableEdit::Format([2, 0, 2, 3], CellFormat::Clear);
    assert!(fails(&mut doc, id, out).contains("no such cells"));
    change(&mut doc, id, |_| {});
    assert!(doc.cad().get_entity(handle(id)).is_some());
}
