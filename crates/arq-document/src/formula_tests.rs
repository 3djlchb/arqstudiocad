use super::*;

/// What `text` gives over cells whose number is ten times their row plus
/// their column, counted from 1; the fifth column is empty and the sixth has
/// an error.
fn worked(text: &str) -> Value {
    let holds = |row: usize, column: usize| match column {
        4 => Value::Nothing,
        5 => Value::Error,
        _ => Value::Number((10 * (row + 1) + column + 1) as f64),
    };
    Formula::read(text).map_or(Value::Error, |f| f.value(holds))
}

fn number(text: &str) -> f64 {
    match worked(text) {
        Value::Number(number) => number,
        other => panic!("{text}: {other:?}"),
    }
}

#[test]
fn numbers_and_cells_are_worked_out_in_their_order() {
    for (text, expected) in [
        ("1+2*3", 7.0),
        ("(1+2)*3", 9.0),
        ("10-4-3", 3.0),
        ("100/10/5", 2.0),
        ("2^3^2", 64.0),
        ("-2^2", 4.0),
        ("2^-1", 0.5),
        ("--3", 3.0),
        ("+3", 3.0),
        ("-(1+2)", -3.0),
        ("5 \u{2212} 2", 3.0),
        (".5+1.25", 1.75),
        ("1.5e3+2E-1", 1500.2),
        ("A1", 11.0),
        ("b2 * $C$3", 22.0 * 33.0),
        ("A$1+$A1", 22.0),
    ] {
        assert_eq!(number(text), expected, "{text}");
    }
}

#[test]
fn functions_take_ranges_cells_and_values() {
    for (text, expected) in [
        ("SUM(A1:A3)", 63.0),
        ("sum(A3:A1)", 63.0),
        ("Sum(B2:A1)", 11.0 + 12.0 + 21.0 + 22.0),
        ("AVERAGE(A1:A3)", 21.0),
        ("COUNT(A1:B3)", 6.0),
        ("SUM(A1:A2,C1;5)", 11.0 + 21.0 + 13.0 + 5.0),
        ("SUM(A1:A2)/COUNT(A1:A2)+1", 17.0),
        ("SUM(SUM(A1,A2),1)", 33.0),
        // What is empty or a text is not counted.
        ("SUM(D1:E3)", 14.0 + 24.0 + 34.0),
        ("COUNT(D1:E3)", 3.0),
        ("SUM(E1,A1)", 11.0),
        ("SUM(E1:E3)", 0.0),
        ("COUNT(E1:E3)", 0.0),
    ] {
        assert_eq!(number(text), expected, "{text}");
    }
}

#[test]
fn what_cannot_be_worked_out_is_an_error() {
    for text in [
        "1/0",
        "0/0",
        "10^400",
        "(0-8)^0.5",
        "AVERAGE(E1:E3)",
        // As AutoCAD's: only functions leave empty cells out.
        "E1+1",
        "E1",
        "A1:A3",
        "A1:A3+1",
        "-A1:A2",
        "F1",
        "SUM(A1:F1)",
        "COUNT(F1:F2)",
        "#REF!+1",
        "SUM(#REF!)",
    ] {
        assert!(Formula::read(text).is_some(), "{text} is a formula");
        assert_eq!(worked(text), Value::Error, "{text}");
    }
}

#[test]
fn what_is_no_formula_is_not_read() {
    for text in [
        "",
        "+",
        "1+",
        "*2",
        "(1",
        "1)",
        "1 2",
        "A1 B1",
        "SUM()",
        "SUM(A1",
        "SUM(A1,)",
        "SUM A1",
        "FOO(1)",
        "A0",
        "A",
        "$1",
        "A$",
        "A1$",
        "ABCD1",
        "A12345678",
        "A1:",
        "A1:B",
        "\"a\"",
        "%<\\AcVar Date>%",
        "1..2",
        "1e999",
        "1,2",
        "ñ1",
    ] {
        assert_eq!(Formula::read(text), None, "{text}");
    }
    assert_eq!(after_equals(" = A1 "), Some("A1"));
    for text in ["=", " = ", "A1", "", "a=1"] {
        assert_eq!(after_equals(text), None, "{text}");
    }
}

#[test]
fn it_has_limits() {
    let nested = |deep: usize| format!("{}1{}", "(".repeat(deep), ")".repeat(deep));
    assert!(Formula::read(&nested(DEEPEST)).is_some());
    assert!(Formula::read(&nested(DEEPEST + 1)).is_none());
    // One after another they are not deep.
    let many = "(1)+".repeat(MOST_LETTERS / 4 - 1) + "1";
    assert_eq!(number(&many), (MOST_LETTERS / 4) as f64);
    assert!(Formula::read(&"1+".repeat(MOST_LETTERS)).is_none());
    // Its signs either.
    let signs = "-".repeat(MOST_LETTERS - 2) + "1";
    assert_eq!(number(&signs), 1.0);
}

#[test]
fn it_is_written_as_it_was_read() {
    for (text, kept, autocad) in [
        ("sum( a1 : b2 ; 3 )", "SUM(A1:B2,3)", "Sum(A1:B2,3)"),
        ("$a$1*b$2+$aa3", "$A$1*B$2+$AA3", "$A$1*B$2+$AA3"),
        ("average(A1)-1.50", "AVERAGE(A1)-1.50", "Average(A1)-1.50"),
        (
            "iv10+Z1+AZ1+BA1+ZZ1",
            "IV10+Z1+AZ1+BA1+ZZ1",
            "IV10+Z1+AZ1+BA1+ZZ1",
        ),
        ("#REF!*2", "#REF!*2", "#REF!*2"),
        ("(COUNT(A1:A2))", "(COUNT(A1:A2))", "(Count(A1:A2))"),
    ] {
        let formula = Formula::read(text).unwrap();
        assert_eq!(formula.text(), kept);
        assert_eq!(formula.autocad(), autocad);
        assert_eq!(Formula::read(kept), Some(formula));
    }
    let place = Place::read("AB12").unwrap();
    assert_eq!((place.row, place.column), (11, 27));
}

#[test]
fn a_copy_names_the_cells_beside_it() {
    let shifted = |text: &str, rows: isize, columns: isize| {
        let cell = |place: Place| place.shifted(rows, columns);
        Formula::read(text)
            .unwrap()
            .moved(cell, |a, b| Some((cell(a)?, cell(b)?)))
            .text()
    };
    assert_eq!(shifted("A1+$A1+A$1+$A$1", 2, 1), "B3+$A3+B$1+$A$1");
    assert_eq!(shifted("SUM(B2:$C3)", 1, -1), "SUM(A3:$C4)");
    assert_eq!(shifted("B2*A1", 0, -1), "A2*#REF!");
    assert_eq!(shifted("SUM(B1:B2)+1", -1, 0), "SUM(#REF!)+1");
}

#[test]
fn it_says_which_cells_it_needs() {
    let formula = Formula::read("A1+SUM(C4:B2,D1)*2").unwrap();
    let needs: Vec<[usize; 4]> = formula.needs().collect();
    assert_eq!(needs, [[0, 0, 0, 0], [1, 1, 3, 2], [0, 3, 0, 3]]);
}

#[test]
fn a_total_is_given_another_function_and_nothing_else_is() {
    let with = |text: &str| {
        let formula = Formula::read(text).unwrap();
        let new = formula.with_function(CellFunction::Average)?;
        Some(new.text())
    };
    assert_eq!(with("SUM(A1:A5)").as_deref(), Some("AVERAGE(A1:A5)"));
    assert_eq!(
        with("count(A1,B2:B3)").as_deref(),
        Some("AVERAGE(A1,B2:B3)")
    );
    for other in [
        "SUM(A1)*2",
        "2*SUM(A1)",
        "SUM(A1)+SUM(A2)",
        "(SUM(A1))",
        "A1",
    ] {
        assert_eq!(with(other), None, "{other}");
    }
}
