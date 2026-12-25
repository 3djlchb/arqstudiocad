//! The functions only ours has in the cells of a table (ADR 0069 7c).

use super::*;
use crate::Calculation;
use crate::cell_text::{NumberFormat, NumberKind};
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{change, drawing, edit, read_back, says, write};
use crate::table_format::CellFormat;

fn typed(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn fields(doc: &Document) -> usize {
    let objects = doc.cad().objects.values();
    objects
        .filter(|object| matches!(object, ObjectType::Field(_)))
        .count()
}

/// The table of `table_edit_tests`, `1 2 3` and `4 5 6`, with these texts.
fn with(texts: &[(usize, usize, &str)]) -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    for (row, column, text) in texts {
        write(&mut doc, id, *row, *column, text);
    }
    (doc, id)
}

#[test]
fn what_they_give_is_shown_and_kept_beside_it() {
    let (mut doc, id) = with(&[
        (2, 0, "15/03/2027"),
        (2, 1, "=A3+30"),
        (2, 2, "=IF(C4>5;\"Large\";\"Normal\")"),
        (3, 0, "=C4>5"),
    ]);
    let shown = |doc: &Document| says(doc, id)[2..].to_vec();
    assert_eq!(shown(&doc), ["15/03/2027 14/04/2027 Large", "TRUE 5 6"]);
    assert_eq!(typed(&doc, id, 2, 1), "=A3+30");
    assert_eq!(typed(&doc, id, 2, 2), "=IF(C4>5,\"Large\",\"Normal\")");
    assert_eq!(fields(&doc), 0, "AutoCAD would say otherwise");
    write(&mut doc, id, 3, 2, "=B4-1");
    assert_eq!(shown(&doc), ["15/03/2027 14/04/2027 Normal", "FALSE 5 4"]);
    assert_eq!(fields(&doc), 2, "one inside the other");
    // Now it is one of AutoCAD's: a number and no date.
    write(&mut doc, id, 2, 0, "10");
    assert_eq!(shown(&doc)[0], "10 40 Normal");
    assert_eq!(fields(&doc), 4);
    write(&mut doc, id, 2, 0, "2027-01-01");
    assert_eq!(shown(&doc)[0], "2027-01-01 31/01/2027 Normal");
    assert_eq!(fields(&doc), 2);
    // Nothing is a text too.
    write(&mut doc, id, 2, 2, "=IF(C4>5;\"Large\";\"\")");
    assert_eq!(shown(&doc)[0], "2027-01-01 31/01/2027 .");
    assert_eq!(typed(&doc, id, 2, 2), "=IF(C4>5,\"Large\",\"\")");
    write(&mut doc, id, 3, 2, "=UPPER(A3;1)");
    assert_eq!(shown(&doc)[1], "#### 5 ####", "it takes one value");
}

#[test]
fn a_cell_s_own_format_goes_before_their_look() {
    let (mut doc, id) = with(&[(2, 0, "=PMT(1%;12;-10000)"), (2, 1, "=A3*12")]);
    assert_eq!(says(&doc, id)[2], "888.49 10661.85 3");
    let money = NumberFormat {
        kind: NumberKind::Currency,
        decimals: 1,
        thousands: true,
        before: "S/ ".to_owned(),
        after: String::new(),
    };
    let format = CellFormat::Number(Some(money));
    edit(&mut doc, id, TableEdit::Format([2, 0, 2, 1], format));
    assert_eq!(says(&doc, id)[2], "S/ 888.5 S/ 10,661.9 3");
    let cell = doc.table_cell(id, 2, 1).unwrap();
    assert_eq!(cell.text, "=A3*12");
}

#[test]
fn true_and_false_are_said_in_the_user_s_language() {
    let (mut doc, id) = drawing();
    doc.set_calculation(Calculation {
        yes: "VERDADERO".to_owned(),
        no: "FALSO".to_owned(),
        ahead: 0,
        ..Calculation::default()
    });
    assert_eq!(doc.snapshot().calculation(), doc.calculation());
    let texts = [
        (2, 0, "=B3=2".to_owned()),
        (2, 2, "=IF(A3,\"yes\",\"no\")".to_owned()),
        (3, 0, "falso".to_owned()),
        (3, 1, "=OR(A3:A4)".to_owned()),
        (3, 2, "=NOT(A4)&\"\"".to_owned()),
    ];
    doc.set_table_cells(id, &texts, false).unwrap();
    assert_eq!(
        says(&doc, id)[2..],
        ["VERDADERO 2 yes", "falso VERDADERO VERDADERO"]
    );
}

#[test]
fn rows_number_themselves_again() {
    let (mut doc, id) = with(&[
        (2, 0, "=SERIAL()"),
        (3, 0, "=SERIAL()"),
        (2, 2, "=\"P-\"&A3"),
    ]);
    assert_eq!(says(&doc, id)[2..], ["1 2 P-1", "2 5 6"]);
    // The largest first.
    edit(
        &mut doc,
        id,
        TableEdit::Sort {
            cells: [2, 1, 3, 1],
            descending: true,
        },
    );
    assert_eq!(says(&doc, id)[2..], ["1 5 6", "2 2 P-2"]);
    edit(
        &mut doc,
        id,
        TableEdit::InsertRows {
            row: 3,
            count: 1,
            after: false,
        },
    );
    assert_eq!(says(&doc, id)[2..], ["1 5 6", "2 . .", "3 2 P-3"]);
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(says(&doc, id)[2..], ["1 . .", "2 2 P-2"]);
    // It is no amount: what AutoSum adds up, and the sums of the status bar.
    assert_eq!(doc.table_numbers_beside(id, 3, 1).unwrap(), None);
    let sums = doc.table_sums(id, [3, 0, 3, 1]).unwrap();
    assert_eq!((sums.count, sums.numbers, sums.sum.as_str()), (2, 1, "2"));
}

#[test]
fn dates_and_what_formulas_give_are_sorted_as_what_they_are() {
    let sorted = |texts: &[(usize, usize, &str)], column: usize| {
        let (mut doc, id) = with(texts);
        edit(
            &mut doc,
            id,
            TableEdit::Sort {
                cells: [2, column, 3, column],
                descending: false,
            },
        );
        says(&doc, id)[2..].to_vec()
    };
    let dates = [(2, 0, "02/01/2028"), (3, 0, "15/03/2027")];
    assert_eq!(sorted(&dates, 0), ["15/03/2027 5 6", "02/01/2028 2 3"]);
    // As texts, 10.5 would go before 10.25.
    let given = [(2, 0, "=21/2"), (3, 0, "=41/4")];
    assert_eq!(sorted(&given, 0), ["10.25 5 6", "10.5 2 3"]);
}

#[test]
fn they_are_read_back_in_the_versions_with_a_place_for_them() {
    let make = || {
        with(&[
            (2, 0, "15/03/2027"),
            (2, 1, "=EDATE(A3;1)"),
            (
                2,
                2,
                "=\"\u{e1}rea \"\"\"&B4&\"\"\" m\u{b2}\"&IF(B4<>5;\"!\";\"\")",
            ),
            (3, 0, "=IF(B4>9;1;\"\")"),
            (3, 2, "=A3+1"),
        ])
    };
    read_back(make, |doc, id, what| {
        assert_eq!(doc.table_grid(id).unwrap().hold, None, "{what}");
        let shown = [
            "15/03/2027 15/04/2027 \u{e1}rea \"5\" m\u{b2}",
            ". 5 16/03/2027",
        ];
        assert_eq!(says(doc, id)[2..], shown, "{what}");
        assert_eq!(fields(doc), 0, "{what}");
        let (version, kind) = what.split_once(" table.").unwrap();
        if version <= if kind == "dwg" { "AC1021" } else { "AC1018" } {
            assert_eq!(typed(doc, id, 2, 1), "15/04/2027", "{what}");
            return;
        }
        assert_eq!(typed(doc, id, 2, 1), "=EDATE(A3,1)", "{what}");
        assert_eq!(typed(doc, id, 3, 0), "=IF(B4>9,1,\"\")", "{what}");
        assert_eq!(typed(doc, id, 3, 2), "=A3+1", "{what}");
        write(doc, id, 3, 1, "10");
        let shown = [
            "15/03/2027 15/04/2027 \u{e1}rea \"10\" m\u{b2}!",
            "1 10 16/03/2027",
        ];
        assert_eq!(says(doc, id)[2..], shown, "{what}");
        // Another program changed what it shows: that is what counts.
        change(doc, id, |t| t.rows[2].cells[1].set_text("x"));
        assert_eq!(typed(doc, id, 2, 1), "x", "{what}");
    });
}

#[test]
fn a_copy_keeps_those_autocad_would_work_out_otherwise() {
    let (mut doc, id) = with(&[(2, 0, "15/03/2027"), (2, 1, "=A3+30"), (2, 2, "=B4+1")]);
    let copy = doc.copy_entity(id).unwrap();
    assert_eq!(says(&doc, copy)[2], "15/03/2027 14/04/2027 6");
    assert_eq!(typed(&doc, copy, 2, 1), "=A3+30");
    assert_eq!(fields(&doc), 4, "of the third cell alone, in each table");
    write(&mut doc, copy, 2, 0, "01/01/2027");
    assert_eq!(says(&doc, copy)[2], "01/01/2027 31/01/2027 6");
    assert_eq!(says(&doc, id)[2], "15/03/2027 14/04/2027 6");
}
