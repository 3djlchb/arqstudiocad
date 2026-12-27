use crate::cell_text::{NumberFormat, NumberKind, number_format};
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{drawing, edit, read_back, says, table, write};
use crate::table_format::CellFormat;
use crate::{Document, EntityId};

fn two() -> NumberFormat {
    NumberFormat {
        decimals: 2,
        ..NumberFormat::default()
    }
}

fn hundredths() -> NumberFormat {
    NumberFormat {
        kind: NumberKind::Percent,
        after: "%".into(),
        ..NumberFormat::default()
    }
}

/// Gives the data's cell style of Standard `format`.
fn give(doc: &mut Document, format: Option<NumberFormat>) {
    let mut settings = doc.table_style_settings("Standard").unwrap();
    settings.cells[2].format = format;
    doc.change_table_style("Standard", &settings).unwrap();
}

fn number(doc: &mut Document, id: EntityId, row: usize, format: Option<NumberFormat>) {
    let cells = [row, 0, row, 0];
    edit(
        doc,
        id,
        TableEdit::Format(cells, CellFormat::Number(format)),
    );
}

#[test]
fn a_cell_shows_its_number_as_its_cell_style_says() {
    let (mut doc, id) = drawing();
    give(&mut doc, Some(two()));
    assert_eq!(
        says(&doc, id)[1..],
        ["A B C", "1.00 2.00 3.00", "4.00 5.00 6.00"]
    );
    // It is not the cell's own, so it goes with the style's.
    assert!(
        table(&doc, id).rows[2].cells[0].contents[0]
            .value_format
            .is_empty()
    );
    give(&mut doc, None);
    assert_eq!(says(&doc, id)[2..], ["1 2 3", "4 5 6"]);
    assert_eq!(number_format(&table(&doc, id).rows[2].cells[0]), None);
}

#[test]
fn a_style_with_no_more_than_its_rows_has_formats_too() {
    let (mut doc, id) = drawing();
    give(&mut doc, Some(two()));
    for object in doc.cad_mut().objects.values_mut() {
        if let acadrust::objects::ObjectType::TableStyle(own) = object {
            own.modern_overrides.clear();
        }
    }
    let new = TableEdit::InsertRows {
        row: 2,
        count: 1,
        after: true,
    };
    edit(&mut doc, id, new);
    write(&mut doc, id, 3, 0, "7");
    assert_eq!(says(&doc, id)[3], "7.00 . .");
}

#[test]
fn a_formula_s_own_format_stays_though_the_style_s_is_the_same() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 3, 0, "=A3+1");
    number(&mut doc, id, 3, Some(two()));
    give(&mut doc, Some(two()));
    give(&mut doc, None);
    assert_eq!(says(&doc, id)[2..], ["1 2 3", "2.00 5 6"]);
}

#[test]
fn a_format_of_its_own_stays_over_the_style_s() {
    let (mut doc, id) = drawing();
    let one = NumberFormat {
        decimals: 1,
        ..NumberFormat::default()
    };
    number(&mut doc, id, 2, Some(one));
    give(&mut doc, Some(two()));
    assert_eq!(says(&doc, id)[2], "1.0 2.00 3.00");
    // As typed, though the style says otherwise; and the style's again.
    number(&mut doc, id, 3, None);
    assert_eq!(says(&doc, id)[3], "4 5.00 6.00");
    write(&mut doc, id, 3, 0, "7.125");
    give(&mut doc, Some(hundredths()));
    assert_eq!(says(&doc, id)[3], "7.125 500% 600%");
    edit(
        &mut doc,
        id,
        TableEdit::Format([3, 0, 3, 0], CellFormat::Clear),
    );
    assert_eq!(says(&doc, id)[3], "713% 500% 600%");
}

#[test]
fn what_is_typed_takes_the_style_s_format() {
    let (mut doc, id) = drawing();
    give(&mut doc, Some(hundredths()));
    write(&mut doc, id, 2, 0, "5%");
    write(&mut doc, id, 2, 1, "words");
    write(&mut doc, id, 1, 0, "8");
    assert_eq!(says(&doc, id)[1..3], ["8 B C", "5% words 300%"]);
    write(&mut doc, id, 2, 1, "=A3*2");
    assert_eq!(says(&doc, id)[2], "5% 10% 300%");
    let row = TableEdit::InsertRows {
        row: 3,
        count: 1,
        after: true,
    };
    edit(&mut doc, id, row);
    write(&mut doc, id, 4, 2, "25");
    assert_eq!(says(&doc, id)[4], ". . 25%");
    // And a cell given another cell style, that one's.
    edit(
        &mut doc,
        id,
        TableEdit::Format([2, 2, 2, 2], CellFormat::Kind(2)),
    );
    assert_eq!(says(&doc, id)[2], "5% 10% 3");
}

#[test]
fn a_new_table_is_made_in_its_style_s_formats() {
    let (mut doc, _) = drawing();
    give(&mut doc, Some(two()));
    let id = doc
        .add_table(&crate::TableSpec {
            insertion: arq_geometry::Point2::ORIGIN,
            columns: 1,
            column_width: 50.0,
            data_rows: 1,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: vec![vec!["1".into()], vec!["2".into()], vec!["3".into()]],
            extras: Default::default(),
        })
        .unwrap();
    assert_eq!(says(&doc, id), ["1", "2", "3.00"]);
}

#[test]
fn it_is_still_the_style_s_after_saving() {
    let make = || {
        let (mut doc, id) = drawing();
        give(&mut doc, Some(two()));
        write(&mut doc, id, 3, 0, "=A3+1");
        number(&mut doc, id, 2, Some(hundredths()));
        (doc, id)
    };
    read_back(make, |doc, id, what| {
        // What a formula gives may be in its field alone.
        let sum = doc.table_cell(id, 3, 0).unwrap().shown;
        assert_eq!(
            (&*sum, &*says(doc, id)[2]),
            ("2.00", "100% 2.00 3.00"),
            "{what}"
        );
        // R2004 keeps no formats of either.
        if what.contains("AC1018") || what.contains("AC1015") {
            return;
        }
        give(doc, None);
        assert_eq!(says(doc, id)[2..], ["100% 2 3", "2 5 6"], "{what}");
    });
}
