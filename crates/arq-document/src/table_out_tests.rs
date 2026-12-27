use super::*;
use crate::cell_text::{NumberFormat, NumberKind};
use crate::table_edit::tests::{change, drawing, edit, read_back};
use crate::table_edit::{MergeHow, TableEdit};
use crate::table_format::CellFormat;

/// What each cell of a table that says `text` gives: what it holds and the
/// format to show it in.
fn out(text: &str) -> (Held, String) {
    let (mut doc, id) = drawing();
    doc.set_table_cells(id, &[(2, 0, text.to_owned())], false)
        .unwrap();
    let cell = doc.table_out(id).unwrap()[2][0].clone();
    (cell.held, cell.format)
}

fn number(number: f64, format: &str) -> (Held, String) {
    (Held::Number(number), format.to_owned())
}

#[test]
fn a_cell_is_what_a_spreadsheet_would_make_of_it() {
    for (text, expected) in [
        ("24", number(24.0, "")),
        ("-2.5", number(-2.5, "")),
        ("2.50", number(2.5, "0.00")),
        ("1,234,567", number(1_234_567.0, "#,##0")),
        ("-1,234.50", number(-1234.5, "#,##0.00")),
        ("8.25%", number(0.0825, "0.00%")),
        ("-8%", number(-0.08, "0%")),
        ("15/03/2027", number(46461.0, "dd/mm/yyyy")),
        ("15/03/2027 06:00", number(46461.25, "dd/mm/yyyy hh:mm")),
        ("TRUE", (Held::Truth(true), String::new())),
        ("false", (Held::Truth(false), String::new())),
    ] {
        assert_eq!(out(text), expected, "{text}");
    }
    for text in [
        "Hall",
        "",
        "1:50",
        "001",
        "007.5",
        "1234567890123456",
        "12 3",
        // Excel counts a day more before March 1900.
        "28/02/1900",
        "=",
    ] {
        assert_eq!(out(text), (Held::Text, String::new()), "{text}");
    }
    assert_eq!(out("0.5"), number(0.5, ""));
    assert_eq!(out("$ 1,234.50"), number(1234.5, "\"$ \"#,##0.00"));
    // One that a formula gives is no code for being long.
    assert_eq!(out("=10^16"), number(1e16, ""));
    assert_eq!(out("=TEXT(7,\"000\")"), (Held::Text, String::new()));
    assert_eq!(out("123456789012345"), number(123_456_789_012_345.0, "0"));
}

#[test]
fn a_number_is_shown_as_its_cell_shows_it() {
    let (mut doc, id) = drawing();
    let mut shown = |kind, decimals, thousands, before: &str, after: &str| {
        let format = NumberFormat {
            kind,
            decimals,
            thousands,
            before: before.to_owned(),
            after: after.to_owned(),
        };
        let format = CellFormat::Number(Some(format));
        edit(&mut doc, id, TableEdit::Format([2, 0, 2, 0], format));
        let cell = doc.table_out(id).unwrap()[2][0].clone();
        assert_eq!(cell.held, Held::Number(1.0));
        cell.format
    };
    use NumberKind::*;
    assert_eq!(shown(Plain, 0, false, "", ""), "0");
    assert_eq!(shown(Currency, 2, true, "S/ ", ""), "\"S/ \"#,##0.00");
    assert_eq!(shown(Area, 1, false, "", " m\u{b2}"), "0.0\" m\u{b2}\"");
    assert_eq!(shown(Percent, 1, false, "", " % of"), "0.0\" \"%\" of\"");
    assert_eq!(shown(Percent, 0, false, "", ""), "0%");
    assert_eq!(shown(Distance, 0, false, "", " 5\""), "0\" 5\"\\\"");
}

#[test]
fn a_code_with_a_format_for_numbers_is_one() {
    let (mut doc, id) = drawing();
    doc.set_table_cells(id, &[(2, 0, "001".to_owned())], false)
        .unwrap();
    let format = CellFormat::Number(Some(NumberFormat::default()));
    edit(&mut doc, id, TableEdit::Format([2, 0, 2, 0], format));
    assert_eq!(doc.table_out(id).unwrap()[2][0].held, Held::Number(1.0));
    // Nor is one for its decimals.
    doc.set_table_cells(id, &[(2, 0, "12345678901234".to_owned())], false)
        .unwrap();
    let format = NumberFormat {
        decimals: 2,
        ..NumberFormat::default()
    };
    let format = CellFormat::Number(Some(format));
    edit(&mut doc, id, TableEdit::Format([2, 0, 2, 0], format));
    let cell = doc.table_out(id).unwrap()[2][0].clone();
    assert_eq!(cell.text.trim(), "12345678901234.00");
    assert_eq!(cell.held, Held::Number(12_345_678_901_234.0));
}

#[test]
fn a_moment_has_the_seconds_its_formula_gives() {
    let (mut doc, id) = drawing();
    let texts = [
        (2, 0, "15/03/2027 06:00".to_owned()),
        (2, 1, "=A3+0.0001".to_owned()),
    ];
    doc.set_table_cells(id, &texts, false).unwrap();
    let held = |doc: &Document| doc.table_out(id).unwrap()[2][1].held;
    let Held::Number(moment) = held(&doc) else {
        panic!("a moment");
    };
    assert!((moment - 46461.2501).abs() < 1e-9, "{moment}");
    // Not when the cell shows another, as a file may say it.
    change(&mut doc, id, |table| {
        let content = &mut table.rows[2].cells[1].contents[0];
        content.value.text = content.value.text.replace("06:00", "07:00");
        content.value.formatted_value = content.value.formatted_value.replace("06:00", "07:00");
    });
    assert_eq!(doc.table_out(id).unwrap()[2][1].text, "15/03/2027 07:00");
    assert_eq!(held(&doc), Held::Number(46461.0 + 7.0 / 24.0));
}

#[test]
fn an_amount_takes_the_format_it_is_written_in() {
    for (text, number, expected) in [
        ("S/ 1,234.50", 1234.5, Some("\"S/ \"#,##0.00")),
        ("\u{20ac} 1.234,50", 1234.5, Some("\"\u{20ac} \"#,##0.00")),
        ("$ 1.234", 1234.0, Some("\"$ \"#,##0")),
        ("-$ 3.0", -3.0, Some("\"$ \"0.0")),
        ("$ -3.0", -3.0, Some("\"$ \"0.0")),
        ("0.333", 1.0 / 3.0, Some("0.000")),
        ("33.3 %", 1.0 / 3.0, Some("0.0\" \"%")),
        // A fraction and feet are no figures.
        ("2 1/2", 2.5, None),
        ("5'-6\"", 5.5, None),
        ("Hall", 2.0, None),
        ("24.5", 24.7, None),
        ("0.3333333333", 1.0 / 3.0, Some("")),
    ] {
        let expected = expected.map(str::to_owned);
        assert_eq!(code_like(text, number), expected, "{text}");
    }
}

#[test]
fn a_formula_goes_with_what_it_gives() {
    let make = || {
        let (mut doc, id) = drawing();
        let texts = [
            (1, 2, "=2027".to_owned()),
            (2, 2, "=A3*B3".to_owned()),
            (3, 2, "=AVERAGE(A3:C3)/7".to_owned()),
            (4, 0, "Total".to_owned()),
            (4, 2, "=SUM(C3:C4)".to_owned()),
        ];
        doc.set_table_cells(id, &texts, true).unwrap();
        (doc, id)
    };
    read_back(make, |doc, id, name| {
        let rows = doc.table_out(id).unwrap();
        let cell = |row: usize| (rows[row][2].held, rows[row][2].formula.as_deref());
        assert_eq!(cell(2), (Held::Number(2.0), Some("A3*B3")), "{name}");
        assert_eq!(rows[3][2].formula.as_deref(), Some("AVERAGE(A3:C3)/7"));
        let Held::Number(number) = rows[3][2].held else {
            panic!("{name}: a number");
        };
        assert!((number - 5.0 / 21.0).abs() < 1e-9, "{name}");
        assert_eq!(rows[3][2].format, "", "{name}");
        assert_eq!(rows[4][0].text, "Total", "{name}");
    });
    let (mut doc, id) = make();
    let texts = [
        (2, 0, "=SERIAL()".to_owned()),
        (2, 1, "=DATE(2027,3,15)".to_owned()),
        (3, 0, "=NE(A3,B3)".to_owned()),
        (3, 1, "=A3+".to_owned()),
        (2, 2, "=TEXT(12,\"0\")".to_owned()),
        (4, 1, "=NOW()".to_owned()),
        (4, 2, "=PMT(1%,12,-1000)".to_owned()),
    ];
    doc.set_table_cells(id, &texts, false).unwrap();
    let rows = doc.table_out(id).unwrap();
    let held = |row: usize, column: usize| {
        let cell = &rows[row][column];
        (cell.held, cell.format.as_str(), cell.formula.as_deref())
    };
    assert_eq!(held(2, 0), (Held::Number(1.0), "", None));
    let day = (Held::Number(46461.0), "dd/mm/yyyy", Some("DATE(2027,3,15)"));
    assert_eq!(held(2, 1), day);
    assert_eq!(held(3, 0), (Held::Truth(true), "", Some("A3<>B3")));
    // One that is none shows what is wrong with it.
    assert_eq!(
        (held(3, 1), &*rows[3][1].text),
        ((Held::Text, "", None), "####")
    );
    assert_eq!(
        (held(4, 1).1, held(4, 1).2),
        ("dd/mm/yyyy hh:mm", Some("NOW()"))
    );
    let Held::Number(paid) = rows[4][2].held else {
        panic!("a number");
    };
    // With the figures it does not show, for the spreadsheet to add up.
    assert!((paid - 88.848_788_678).abs() < 1e-9, "{paid}");
    assert_eq!(held(4, 2).1, "0.00");
    assert_eq!(held(2, 2), (Held::Number(12.0), "", Some("TEXT(12,\"0\")")));
}

#[test]
fn merged_cells_and_blocks_leave_their_place_empty() {
    let (mut doc, id) = drawing();
    edit(&mut doc, id, TableEdit::Merge([2, 0, 3, 1], MergeHow::All));
    // What is under a merged range, as other programs may leave there.
    change(&mut doc, id, |table| table.rows[3].cells[1].set_text("5"));
    let rows = doc.table_out(id).unwrap();
    assert_eq!((rows.len(), rows[0].len()), (4, 3));
    assert_eq!(rows[0][0].text, "T");
    assert_eq!(rows[2][0].held, Held::Number(1.0));
    for (row, column) in [(0, 1), (0, 2), (2, 1), (3, 0), (3, 1)] {
        assert_eq!(rows[row][column], CellOut::default(), "{row} {column}");
    }
    assert_eq!(rows[3][2].held, Held::Number(6.0));
    // Nor does one that shows a block say what a file leaves beside it.
    change(&mut doc, id, |table| {
        table.rows[3].cells[2].contents[0].content_type =
            acadrust::entities::TableCellContentType::Block;
    });
    assert_eq!(doc.table_out(id).unwrap()[3][2], CellOut::default());
    assert!(doc.table_out(id + 1000).is_err());
}

#[test]
fn as_many_figures_fit_as_its_letters_are_wide() {
    let (mut doc, id) = drawing();
    let columns = vec![(0, 100.0), (2, 1.0)];
    let rows = Vec::new();
    edit(&mut doc, id, TableEdit::Sizes { columns, rows });
    let look = looks(doc.cad(), doc.table_of_cells(id).unwrap())(3, 1);
    let fits = |width: f64| (width - look.left - look.right) / (0.8 * look.height);
    let [first, second, third] = doc.table_figures(id).unwrap()[..] else {
        panic!("one for each column");
    };
    assert!((first - fits(100.0)).abs() < 1e-9, "{first}");
    assert!((second - fits(50.0)).abs() < 1e-9, "{second}");
    assert_eq!(third, 0.0, "no less than none");
    // Its last cell that is alone tells it: a merged one is of others too.
    edit(
        &mut doc,
        id,
        TableEdit::Format([2, 0, 2, 0], CellFormat::Height(2.0 * look.height)),
    );
    assert_eq!(doc.table_figures(id).unwrap()[0], first);
    edit(&mut doc, id, TableEdit::Merge([3, 0, 3, 1], MergeHow::All));
    let halved = doc.table_figures(id).unwrap()[0];
    assert!((halved - first / 2.0).abs() < 1e-9, "{halved}");
}

#[test]
fn every_cell_is_told_at_once_as_one_by_one() {
    let (mut doc, id) = drawing();
    doc.set_table_cells(id, &[(2, 1, "=A3*2".to_owned())], false)
        .unwrap();
    edit(
        &mut doc,
        id,
        TableEdit::Format([3, 2, 3, 2], CellFormat::Height(9.0)),
    );
    let all = doc.table_texts(id).unwrap();
    assert_eq!((all.len(), all[0].len()), (4, 3));
    for (row, cells) in all.iter().enumerate() {
        for (column, cell) in cells.iter().enumerate() {
            if row > 0 {
                assert_eq!(*cell, doc.table_cell(id, row, column).unwrap());
            }
        }
    }
    assert_eq!((all[2][1].shown.as_str(), all[3][2].height), ("2", 9.0));
    assert!(doc.table_texts(id + 1000).is_err());
}
