use super::*;
use crate::formula_blocks::Blocks;
use crate::formula_value::Calculation;

/// What `text` gives over cells whose number is ten times their row plus
/// their column, counted from 1; the fifth column is empty and the sixth has
/// an error. AutoCAD works it out to the same.
fn worked(text: &str) -> Value {
    let holds = |row: usize, column: usize| match column {
        4 => Value::Nothing,
        5 => Value::Error,
        _ => Value::from((10 * (row + 1) + column + 1) as f64),
    };
    let Some(formula) = Formula::read(text) else {
        return Value::Error;
    };
    let outcome = formula.outcome(&Context {
        blocks: &Blocks::only(&crate::Document::new(), &[]),
        cell: &holds,
        here: (0, 0),
        serial: &|| 0,
        now: 0.0,
        says: &Calculation::default(),
    });
    assert!(!outcome.ours, "{text}");
    outcome.value
}

fn number(text: &str) -> f64 {
    match worked(text) {
        Value::Number(number, Look::Plain) => number,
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
        "\"a",
        "\"a\nb\"",
        "1<>",
        "%",
        "IF()",
        "IF(1)",
        "IF(1,2,3,4)",
        "PI(1)",
        "{}",
        "{A1}",
        "{1,{2}}",
        "{1",
        "1E(2)",
        "TRUE1",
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
        assert_eq!(formula.autocad().as_deref(), Some(autocad));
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
    assert_eq!(formula.needs(), [[0, 0, 0, 0], [1, 1, 3, 2], [0, 3, 0, 3]]);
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

#[test]
fn those_only_excel_has_are_written_as_they_were_read() {
    for (text, kept) in [
        (
            "if( a1 >= 2 ; \"a \"\"b\"\"\" ; true )",
            "IF(A1\u{2265}2,\"a \"\"b\"\"\",TRUE)",
        ),
        ("a1<=2", "A1\u{2264}2"),
        ("a1<>\"\"&b2", "A1\u{2260}\"\"&B2"),
        ("a1 < b1 > 2 = False", "A1<B1>2=FALSE"),
        ("-50%%*2", "-50%%*2"),
        ("rank.eq(a1,a1:b2)", "RANK.EQ(A1,A1:B2)"),
        ("irr({-10;+5,\"x\";true})", "IRR({-10,+5,\"x\",TRUE})"),
        ("if(a1,,2)", "IF(A1,,2)"),
        ("true()", "TRUE()"),
        ("pi()", "PI()"),
        ("Log10(5)+LOG10", ""),
        ("log10(5)+log1", "LOG10(5)+LOG1"),
    ] {
        if kept.is_empty() {
            // `LOG10` alone is a cell.
            assert!(Formula::read(text).is_some());
            continue;
        }
        let kept: String = SIGNS
            .iter()
            .fold(kept.to_owned(), |kept, (two, one)| kept.replace(*one, two));
        let formula = Formula::read(text).unwrap_or_else(|| panic!("{text}"));
        assert_eq!(formula.text(), kept);
        assert_eq!(formula.autocad(), None, "{text}");
        assert_eq!(Formula::read(&kept), Some(formula));
    }
    // Every function, its names in capitals or not.
    for (name, least, _) in crate::formula_functions::table_functions() {
        let values = vec!["A1"; least].join(",");
        let text = format!("{name}({values})");
        assert_eq!(Formula::read(&text.to_lowercase()).unwrap().text(), text);
    }
}

#[test]
fn a_range_that_only_says_where_it_is_is_not_needed() {
    let needs = |text: &str| Formula::read(text).unwrap().needs();
    assert_eq!(
        needs("ROWS(A1:B9)+COLUMN(C3)+ROW(A1)+COLUMNS(A1)"),
        [[0; 4]; 0]
    );
    assert_eq!(
        needs("IF(A1>2,-B1%,SUM({1,2},C1:C2)&\"A9\")"),
        [[0, 0, 0, 0], [0, 1, 0, 1], [0, 2, 1, 2]]
    );
}

/// What `text` gives over a text, a date, a percentage, what is true and
/// nothing, in the cells from A1 to E1, and 5 in F1; and whether it is ours.
fn odd(text: &str) -> (Value, bool) {
    let cells = [
        Value::Text("12 m".into()),
        Value::Number(46_000.0, Look::Date),
        Value::Number(0.5, Look::Percent),
        Value::Truth(true),
        Value::Nothing,
        Value::from(5.0),
    ];
    let outcome = Formula::read(text).unwrap().outcome(&Context {
        blocks: &Blocks::only(&crate::Document::new(), &[]),
        cell: &|_, column| cells[column].clone(),
        here: (0, 0),
        serial: &|| 0,
        now: 0.0,
        says: &Calculation::default(),
    });
    (outcome.value, outcome.ours)
}

#[test]
fn what_autocad_does_not_know_is_worked_out_as_excel_does() {
    let number = |number, look| Value::Number(number, look);
    for (text, value, ours) in [
        ("A1", Value::Text("12 m".into()), true),
        ("B1+1", number(46_001.0, Look::Date), true),
        ("B1-B1", number(0.0, Look::Plain), false),
        ("C1*F1", number(2.5, Look::Plain), false),
        ("C1", number(0.5, Look::Percent), true),
        ("SUM(C1,C1)", number(1.0, Look::Percent), true),
        ("SUM(A1:F1)", number(46_005.5, Look::Date), true),
        ("COUNT(A1:F1)", number(3.0, Look::Plain), false),
        ("D1", Value::Truth(true), true),
        ("D1+F1", number(6.0, Look::Plain), true),
        // What is empty is nothing only beside one of those.
        ("E1+F1", Value::Error, false),
        ("E1+B1", number(46_000.0, Look::Date), true),
        ("B1+E1", number(46_000.0, Look::Date), true),
        // A text that is no number is an error for both.
        ("A1*F1", Value::Error, false),
        ("F1*2", number(10.0, Look::Plain), false),
        ("F1*200%", number(10.0, Look::Plain), true),
    ] {
        assert_eq!(odd(text), (value, ours), "{text}");
    }
}

#[test]
fn a_file_of_excel_has_it_as_excel_does() {
    for (text, expected) in [
        ("sum(a1:$B$2) + 5%", Some("SUM(A1:$B$2)+5%")),
        (
            "if(a1<=2, \"a \"\"b\"\"\", TRUE)",
            Some("IF(A1<=2,\"a \"\"b\"\"\",TRUE)"),
        ),
        ("round(#REF!, 2)", Some("ROUND(#REF!,2)")),
        (
            "ifs(A1=1, stdev.s(B1:B3), TRUE, days(B1, B2))",
            Some("_xlfn.IFS(A1=1,_xlfn.STDEV.S(B1:B3),TRUE,_xlfn.DAYS(B1,B2))"),
        ),
        // Its own function is Excel's sign.
        ("ne(C3, C4)", Some("C3<>C4")),
        (
            "if(ne(A1, max(B1, 2)), 1, 0)",
            Some("IF((A1<>MAX(B1,2)),1,0)"),
        ),
        ("NE(A1,B1)&\"x\"", Some("(A1<>B1)&\"x\"")),
        ("2*NE(A1,B1)", Some("2*(A1<>B1)")),
        ("ne(A1=1, B1)", Some("(A1=1)<>B1")),
        ("ne(A1, B1>2)", Some("A1<>(B1>2)")),
        ("ne(ne(A1, B1), (C1=2))", Some("(A1<>B1)<>(C1=2)")),
        ("ne(ne(A1, B1), sum({1,2}))", Some("(A1<>B1)<>SUM({1,2})")),
        ("ne(, B1)", None),
        ("ne(A1, )", None),
        // What Excel does not have.
        ("serial()", None),
        ("1+SERIAL()", None),
        ("block.count(\"Door\")*2", None),
        ("XFD1048576", Some("XFD1048576")),
        ("XFE1", None),
        ("SUM(A1:A1048577)", None),
        ("SUM(A1048577:A1)", None),
    ] {
        let formula = Formula::read(text).expect(text);
        assert_eq!(formula.excel().as_deref(), expected, "{text}");
    }
    // The marks can make one too long.
    let long = format!("XOR({})", ["XOR(A1)"; 1000].join(","));
    assert!(Formula::read(&long).expect("it is one").excel().is_none());
}
