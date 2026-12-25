use std::sync::Arc;

use super::*;
use crate::cell_text::NumberKind;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{edit, read_back, table};
use crate::table_made::{TableExtras, TableWindow};
use arq_geometry::Point2;

fn text(says: &str) -> SheetCell {
    SheetCell {
        text: says.into(),
        ..SheetCell::default()
    }
}

fn number(says: &str) -> SheetCell {
    SheetCell {
        number: true,
        ..text(says)
    }
}

fn money(says: &str) -> SheetCell {
    SheetCell {
        format: Some(NumberFormat {
            kind: NumberKind::Currency,
            decimals: 2,
            thousands: true,
            before: "$ ".into(),
            after: String::new(),
        }),
        ..number(says)
    }
}

/// A title, a header, and three rows of a code, a name and an amount; the
/// first name is that of two rows.
fn areas() -> TableSheet {
    let row = |code: &str, name: &str, cost: SheetCell| vec![text(code), text(name), cost];
    let rows = vec![
        vec![text(""), text("Rooms")],
        row("Code", "Room", text("Cost")),
        row("001", "Hall", money("1234.5")),
        row("1.10", "", number("7.25")),
        row("=A1", "Bath\nEn suite {1}", number("3")),
    ];
    TableSheet::new(
        rows,
        vec![[0, 0, 0, 1], [2, 1, 3, 1], [4, 0, 4, 0]],
        vec![5.0, 20.0, 11.0],
    )
    .unwrap()
}

const USUAL: [RowKind; 3] = [RowKind::Title, RowKind::Header, RowKind::Data];

fn spec(sheet: TableSheet) -> TableSpec {
    TableSpec {
        insertion: Point2::new(0.0, 0.0).unwrap(),
        columns: 1,
        column_width: 40.0,
        data_rows: 1,
        row_lines: 1,
        style: None,
        row_kinds: Some(USUAL),
        texts: Vec::new(),
        extras: TableExtras {
            sheet: Some(Arc::new(sheet)),
            ..TableExtras::default()
        },
    }
}

/// What each cell shows.
fn shown(doc: &Document, id: u64) -> Vec<Vec<String>> {
    let (rows, columns) = {
        let table = doc.table(id).unwrap();
        (table.rows.len(), table.columns.len())
    };
    let cell = |row, column| doc.table_cell(id, row, column).unwrap().shown;
    (0..rows)
        .map(|row| (0..columns).map(|column| cell(row, column)).collect())
        .collect()
}

#[test]
fn a_sheet_makes_a_table_with_what_it_says() {
    let make = || {
        let mut doc = Document::new();
        let id = doc.add_table(&spec(areas())).unwrap();
        (doc, id)
    };
    let check = |doc: &mut Document, id: u64, name: &str| {
        assert_eq!(
            shown(doc, id),
            [
                ["Rooms", "Rooms", "Rooms"],
                ["Code", "Room", "Cost"],
                ["001", "Hall", "$ 1,234.50"],
                ["1.10", "Hall", "7.25"],
                ["=A1", "Bath\nEn suite {1}", "3"],
            ],
            "{name}"
        );
        let widths: Vec<f64> = table(doc, id).columns.iter().map(|c| c.width).collect();
        let sum: f64 = widths.iter().sum();
        assert!((sum - 120.0).abs() < 1e-9, "40 each on average");
        assert!((widths[1] / widths[0] - 4.0).abs() < 1e-9);
        let grid = doc.table_grid(id).unwrap();
        assert_eq!(grid.merged, [[0, 0, 0, 2], [2, 1, 3, 1]]);
        assert!(doc.table_formulas(id).unwrap().is_empty(), "none is made");
    };
    let (mut doc, id) = make();
    check(&mut doc, id, "made");
    read_back(make, check);
    // The drawing says it too.
    let sample = doc.table_sample(&spec(areas())).unwrap();
    let says: Vec<&str> = sample.texts.iter().map(|t| t.says.as_str()).collect();
    assert_eq!(says[..5], ["Rooms", "Code", "Room", "Cost", "001"]);
    assert!(says.contains(&"Bath\nEn suite {1}"), "{says:?}");
    assert!((sample.width - 120.0).abs() < 1e-9);
    assert!((sample.height - table(&doc, id).total_height()).abs() < 1e-9);
}

#[test]
fn its_rows_are_numbered_and_its_numbers_added_up() {
    let mut doc = Document::new();
    let mut asked = spec(areas());
    asked.extras.number = Some("#".into());
    asked.extras.total = Some("Total".into());
    let id = doc.add_table(&asked).unwrap();
    let rows = shown(&doc, id);
    assert_eq!(rows[0][0], "Rooms");
    assert_eq!(rows[1], ["#", "Code", "Room", "Cost"]);
    assert_eq!(rows[2], ["1", "001", "Hall", "$ 1,234.50"]);
    assert_eq!(rows[5][..3], ["Total", "", ""], "codes are not added up");
    assert_eq!(rows[5][3], "$ 1,244.75", "as the first of them");
    let table = table(&doc, id);
    assert_eq!(table.columns[0].width, 18.0);
    assert!((table.total_width() - 138.0).abs() < 1e-9);
    let grid = doc.table_grid(id).unwrap();
    assert_eq!(grid.merged, [[0, 0, 0, 3], [2, 2, 3, 2]]);
    let sample = doc.table_sample(&asked).unwrap();
    assert!((sample.width - 138.0).abs() < 1e-9);
}

#[test]
fn its_first_rows_are_what_they_are_said_to_be() {
    let mut doc = Document::new();
    let sheet = areas();
    let data = [RowKind::Data; 3];
    let header = [RowKind::Header, RowKind::Data, RowKind::Data];
    assert_eq!(
        [USUAL, header, data].map(|kinds| sheet.labels(kinds)),
        [2, 1, 0]
    );
    let under = [RowKind::Data, RowKind::Header, RowKind::Data];
    assert_eq!(
        sheet.labels(under),
        0,
        "one under a data row is not over them"
    );
    let mut asked = spec(sheet);
    asked.row_kinds = Some(header);
    asked.extras.number = Some("#".into());
    let id = doc.add_table(&asked).unwrap();
    let first: Vec<String> = shown(&doc, id).into_iter().map(|r| r[0].clone()).collect();
    assert_eq!(first, ["#", "1", "2", "3", "4"]);
    // Two texts in a title are both kept.
    asked.row_kinds = Some([RowKind::Title, RowKind::Title, RowKind::Data]);
    let id = doc.add_table(&asked).unwrap();
    assert_eq!(shown(&doc, id)[1][0], "Code Room Cost");
    // One row alone is of data, whatever it is said to be.
    let one = TableSheet::new(vec![vec![number("5")]], Vec::new(), vec![4.0]).unwrap();
    assert_eq!(one.labels(USUAL), 0);
    let mut asked = spec(one);
    asked.extras.total = Some("Total".into());
    let id = doc.add_table(&asked).unwrap();
    assert_eq!(shown(&doc, id), [["5"], ["5"]]);
}

#[test]
fn only_the_numbers_of_its_data_are_added_up() {
    let mut doc = Document::new();
    let mut total = |rows: Vec<Vec<SheetCell>>, widths: Vec<f64>| {
        let mut asked = spec(TableSheet::new(rows, Vec::new(), widths).unwrap());
        asked.row_kinds = Some([RowKind::Header, RowKind::Data, RowKind::Data]);
        asked.extras.total = Some("Total".into());
        let id = doc.add_table(&asked).unwrap();
        shown(&doc, id).pop().unwrap()
    };
    // A year heads a column of texts, and the row that ends first has fewer.
    let years = vec![
        vec![text("Room"), number("2027"), number("2028")],
        vec![number("1"), text("Hall"), number("4")],
        vec![number("2")],
    ];
    assert_eq!(total(years, vec![4.0; 3]), ["Total", "", "4"]);
    let texts = vec![vec![text("Room")], vec![text("Hall")]];
    assert_eq!(total(texts, vec![4.0]), [""], "nothing to add up");
}

#[test]
fn cells_merged_in_its_only_column_stay_so() {
    let mut doc = Document::new();
    let rows = vec![vec![text("Rooms")], Vec::new(), vec![text("Hall")]];
    let sheet = TableSheet::new(rows, vec![[0, 0, 1, 0]], vec![9.0]).unwrap();
    let id = doc.add_table(&spec(sheet)).unwrap();
    assert_eq!(doc.table_grid(id).unwrap().merged, [[0, 0, 1, 0]]);
}

#[test]
fn it_is_followed_with_all_its_columns_and_rows() {
    let doc = Document::new();
    let mut whole = spec(areas());
    let lines = doc.table_preview(&whole).unwrap();
    (whole.columns, whole.data_rows) = (3, 3);
    assert_eq!(lines, doc.table_preview(&whole).unwrap());
    let x = lines.iter().flatten().map(|p| p.x()).fold(0.0, f64::max);
    assert!((x - 120.0).abs() < 1e-9, "{x}");
}

#[test]
fn a_header_numbers_the_rows_under_it_in_an_empty_table_too() {
    let mut doc = Document::new();
    let mut asked = spec(areas());
    asked.row_kinds = Some([RowKind::Header, RowKind::Data, RowKind::Data]);
    asked.columns = 2;
    asked.extras = TableExtras {
        number: Some("#".into()),
        total: Some("Total".into()),
        ..TableExtras::default()
    };
    let id = doc.add_table(&asked).unwrap();
    let first: Vec<String> = shown(&doc, id).into_iter().map(|r| r[0].clone()).collect();
    assert_eq!(first, ["#", "1", "2", "Total"]);
    let formulas = doc.table_formulas(id).unwrap();
    assert_eq!(formulas.last().unwrap().2, "=SUM(B2:B3)");
}

#[test]
fn a_code_stays_as_it_is_in_a_style_that_shows_numbers() {
    let mut doc = Document::new();
    let mut settings = doc.table_style_settings("Standard").unwrap();
    let data = settings.cells.iter_mut().find(|cell| cell.id == 3);
    data.expect("it has one").format = Some(NumberFormat {
        decimals: 1,
        ..NumberFormat::default()
    });
    doc.create_table_style("Tenths", None, Some(&settings))
        .unwrap();
    let mut asked = spec(areas());
    asked.style = Some("Tenths".into());
    let id = doc.add_table(&asked).unwrap();
    let rows = shown(&doc, id);
    assert_eq!(rows[2][0], "001");
    assert_eq!(rows[3], ["1.10", "Hall", "7.3"]);
    assert_eq!(rows[2][2], "$ 1,234.50", "its own goes first");
    // Changed of style, it still does.
    edit(&mut doc, id, TableEdit::Style("Standard".into()));
    edit(&mut doc, id, TableEdit::Style("Tenths".into()));
    assert_eq!(shown(&doc, id), rows);
}

#[test]
fn a_window_is_filled_with_all_the_sheet_has() {
    let doc = Document::new();
    let of = |number: Option<String>, given: Option<usize>| {
        let mut extras = spec(areas()).extras;
        extras.number = number;
        doc.table_in_window(&TableWindow {
            first: Point2::new(0.0, 0.0).unwrap(),
            second: Point2::new(198.0, -200.0).unwrap(),
            columns: given,
            column_width: 1.0,
            data_rows: given,
            row_lines: 1,
            style: None,
            row_kinds: Some(USUAL),
            extras,
        })
        .unwrap()
    };
    let plain = of(None, None);
    assert_eq!(plain, of(None, Some(1)), "it has its own");
    assert_eq!((plain.columns, plain.data_rows), (3, 3));
    assert_eq!(plain.column_width, 66.0);
    assert!(plain.row_lines > 1);
    let numbered = of(Some("#".into()), None);
    assert_eq!((numbered.columns, numbered.column_width), (4, 60.0));
    for spec in [plain, numbered] {
        assert!((doc.table_sample(&spec).unwrap().width - 198.0).abs() < 1e-9);
    }
}

#[test]
fn as_many_characters_fit_as_in_the_sheet() {
    let doc = Document::new();
    let width = doc.table_sheet_width(&spec(areas())).unwrap();
    assert!((width - (12.0 * 0.8 * 4.5 + 3.0)).abs() < 1e-9, "{width}");
    let mut empty = spec(areas());
    empty.extras.sheet = None;
    assert_eq!(doc.table_sheet_width(&empty).unwrap(), 63.5);
}

#[test]
fn a_very_big_sheet_shows_its_outline() {
    let mut doc = Document::new();
    let rows = (0..1_100).map(|row| vec![number(&row.to_string()), text("x")]);
    let mut big = spec(TableSheet::new(rows.collect(), Vec::new(), vec![4.0, 12.0]).unwrap());
    big.extras.number = Some("#".into());
    big.row_kinds = Some([RowKind::Data; 3]);
    let sample = doc.table_sample(&big).unwrap();
    assert!(sample.texts.is_empty());
    let id = doc.add_table(&big).unwrap();
    let table = table(&doc, id);
    assert!((sample.width - table.total_width()).abs() < 1e-9);
    assert!((sample.height - table.total_height()).abs() < 1e-6);
}

#[test]
fn a_sheet_that_is_none_is_refused() {
    let row = || vec![vec![text("a"), text("b")]];
    for (rows, merged, widths) in [
        (Vec::new(), Vec::new(), vec![1.0]),
        (row(), Vec::new(), Vec::new()),
        (vec![Vec::new()], Vec::new(), Vec::new()),
        (row(), Vec::new(), vec![1.0]),
        (row(), Vec::new(), vec![1.0, 0.0]),
        (row(), Vec::new(), vec![1.0, f64::NAN]),
        (row(), vec![[0, 0, 1, 0]], vec![1.0, 1.0]),
        (row(), vec![[0, 0, 0, 2]], vec![1.0, 1.0]),
        (row(), vec![[0, 1, 0, 0]], vec![1.0, 1.0]),
    ] {
        assert!(TableSheet::new(rows, merged, widths).is_err());
    }
    let wide = vec![1.0; 257];
    let sheet = TableSheet::new(row(), Vec::new(), wide).unwrap();
    assert!(Document::new().add_table(&spec(sheet)).is_err());
}
