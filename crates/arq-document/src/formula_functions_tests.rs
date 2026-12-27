use super::*;
use crate::formula::Formula;
use crate::formula_value::date_of;

/// A table of rooms:
///
/// ```text
///   A             B            C     D    E           F
/// 1 Level         Room         Area  Height Date      Done
/// 2 Ground floor  Living room  24.5  2.7  15/03/2027  TRUE
/// 3 Ground floor  Kitchen      12    2.7  01/01/2027  FALSE
/// 4 First floor   Bathroom     4.25  2.4  31/12/2026  TRUE
/// 5 First floor   Bedroom      12    2.7  29/02/2028  FALSE
/// 6 Roof          Terrace      40
/// 7                                  n/a  (an error)
/// ```
fn rooms(row: usize, column: usize) -> Value {
    let says = |text: &str| match text {
        "" => Value::Nothing,
        text => Value::Text(text.into()),
    };
    let day = |(y, m, d)| Value::Number(date_of(y, m, d).unwrap(), Look::Date);
    let texts = |all: [&str; 7]| all.get(row).map_or(Value::Nothing, |text| says(text));
    match (column, row) {
        (0, _) => texts([
            "Level",
            "Ground floor",
            "Ground floor",
            "First floor",
            "First floor",
            "Roof",
            "",
        ]),
        (1, _) => texts([
            "Room",
            "Living room",
            "Kitchen",
            "Bathroom",
            "Bedroom",
            "Terrace",
            "",
        ]),
        (2, 1..=5) => Value::from([24.5, 12.0, 4.25, 12.0, 40.0][row - 1]),
        (3, 1..=4) => Value::from([2.7, 2.7, 2.4, 2.7][row - 1]),
        (4, 1..=4) => day([(2027, 3, 15), (2027, 1, 1), (2026, 12, 31), (2028, 2, 29)][row - 1]),
        (5, 1..=4) => Value::Truth(row % 2 == 1),
        (2, 0) => says("Area"),
        (3, 0) => says("Height"),
        (4, 0) => says("Date"),
        (5, 0) => says("Done"),
        (3, 6) => says("n/a"),
        (4, 6) => Value::Error,
        _ => Value::Nothing,
    }
}

fn in_words(text: &str, says: &Calculation) -> Value {
    let formula = Formula::read(text).unwrap_or_else(|| panic!("{text} is no formula"));
    let outcome = formula.outcome(&Context {
        blocks: &Blocks::only(&crate::Document::new(), &[]),
        cell: &rooms,
        here: (3, 2),
        serial: &|| 4,
        now: 46_000.75,
        says,
    });
    outcome.value
}

fn given(text: &str) -> Value {
    in_words(text, &Calculation::default())
}

/// `value` as `formula_reference.tsv` has it.
fn told(value: &Value) -> String {
    match value {
        Value::Nothing => "nothing".to_owned(),
        Value::Number(number, _) => number.to_string(),
        Value::Text(text) => format!("\"{text}\""),
        Value::Truth(true) => "TRUE".to_owned(),
        Value::Truth(false) => "FALSE".to_owned(),
        Value::Block(name) => format!("block {name}"),
        Value::Error => "error".to_owned(),
    }
}

fn is_alike(value: &Value, expected: &str) -> bool {
    match (value, expected.parse::<f64>()) {
        (Value::Number(number, _), Ok(0.0)) => *number == 0.0,
        (Value::Number(number, _), Ok(expected)) => {
            (number - expected).abs() <= 1e-9 * expected.abs()
        }
        _ => told(value) == expected,
    }
}

/// What LibreOffice 26.8 gives over the same table, but where Excel's own
/// documents say otherwise: those are in the test after this one.
#[test]
fn each_function_gives_what_a_spreadsheet_does() {
    let reference = include_str!("formula_reference.tsv");
    let mut wrong = Vec::new();
    let mut used = std::collections::BTreeSet::new();
    for line in reference.lines() {
        let (text, expected) = line.split_once('\t').unwrap();
        let value = given(text);
        if !is_alike(&value, expected) {
            wrong.push(format!("{text}: {} and not {expected}", told(&value)));
        }
        for (name, ..) in table_functions() {
            if text.contains(&format!("{name}(")) {
                used.insert(name);
            }
        }
    }
    assert!(wrong.is_empty(), "{}", wrong.join("\n"));
    let unused: Vec<_> = table_functions()
        .map(|(name, ..)| name)
        .filter(|name| !used.contains(name))
        .collect();
    // Ours, and those of now.
    let ours = [
        "BLOCK",
        "BLOCK.COUNT",
        "BLOCK.DATA",
        "NE",
        "NOW",
        "SERIAL",
        "TODAY",
    ];
    assert_eq!(unused, ours);
}

/// Where LibreOffice and Excel differ, as Excel's documents have it.
#[test]
fn where_spreadsheets_differ_it_is_as_excel() {
    for (text, expected) in [
        ("RATE(10,-100,1000)", "0"),
        // The interest nearest to 10 %, where Excel begins.
        ("IRR({-70000,12000,15000})", "-0.443506941334740"),
        ("EFFECT(0,12)", "error"),
        ("TEXT(12,\"#.##\")", "\"12.\""),
        ("FIND(\"\",A2)", "1"),
        // What is true or not in a cell is no number to add up nor to count.
        ("SUM(F2:F5)", "0"),
        ("SUM(F2:F5,TRUE)", "1"),
        ("COUNT(A2:F6)", "13"),
        ("SUM(C2:C6,A2:A6,\"3\",TRUE)", "96.75"),
        ("SUM(C2:C6,\"x\")", "error"),
        ("MROUND(7,-2)", "error"),
        ("POWER(-8,1/3)", "error"),
        ("POWER(0,0)", "error"),
        ("0^0&\"\"", "error"),
        ("\"a\"<TRUE", "TRUE"),
        ("9<\"a\"", "TRUE"),
        ("CONVERT(10,\"lbm\",\"kg\")", "4.5359237"),
    ] {
        let value = given(text);
        assert!(is_alike(&value, expected), "{text}: {}", told(&value));
    }
}

fn shown(text: &str) -> String {
    let says = Calculation::default();
    says.written(&given(text)).unwrap_or("error".to_owned())
}

#[test]
fn what_it_gives_is_shown_as_what_it_is() {
    for (text, expected) in [
        ("PMT(1%,12,-10000)", "888.49"),
        ("PMT(1%,12,-10000)*12", "10661.85"),
        ("-PMT(1%,12,-10000)+0.5", "-887.99"),
        ("SUM(PMT(1%,12,-10000),1)", "889.49"),
        // How many times one is the other is no money.
        ("PV(0,3,-100)/PV(0,1,-100)", "3"),
        ("RATE(12,-888.49,10000)", "1.00%"),
        ("EFFECT(12%,12)", "12.68%"),
        ("10%+2.5%", "12.5%"),
        ("EFFECT(10%,1)", "10.00%"),
        ("EFFECT(10%,1)+10.125%", "20.125%"),
        ("100/PMT(0,1,-100)", "1"),
        ("SUMPRODUCT(C2,E2)", "1138294.5"),
        ("AVERAGE(10%,20%)", "15%"),
        ("10%*200", "20"),
        ("E2", "15/03/2027"),
        ("E2+30", "14/04/2027"),
        ("30+E2", "14/04/2027"),
        ("E2-E3", "73"),
        ("E2-1.5", "13/03/2027"),
        ("MAX(E2:E5)", "29/02/2028"),
        ("MIN(E2:E5)", "31/12/2026"),
        ("IF(C2>20,E2,E3)", "15/03/2027"),
        ("INDEX(A2:E6,2,5)", "01/01/2027"),
        ("TODAY()", "09/12/2025"),
        ("NOW()", "09/12/2025 18:00"),
        ("NOW()-TODAY()", "0.75"),
        ("\"Due \"&E2", "Due 15/03/2027"),
        ("A2&\": \"&C2*2&\" m\"", "Ground floor: 49 m"),
        ("C3>10", "TRUE"),
        ("1/3", "0.3333333333"),
        ("-A7&\"\"", "0"),
        // Nothing is shown as Excel does, a zero.
        ("IF(TRUE,A7)", "0"),
    ] {
        assert_eq!(shown(text), expected, "{text}");
    }
    let spanish = Calculation {
        yes: "VERDADERO".to_owned(),
        no: "FALSO".to_owned(),
        ahead: -300,
        ..Calculation::default()
    };
    let says = |text: &str| spanish.written(&in_words(text, &spanish)).unwrap();
    assert_eq!(says("C3>10"), "VERDADERO");
    assert_eq!(says("\"\"&(C3>20)"), "FALSO");
    assert_eq!(says("IF(\"verdadero\",1,2)"), "1");
    assert_eq!(says("IF(\"False\",1,2)"), "2");
    assert_eq!(says("IF(\"True\",1,2)"), "1");
}

#[test]
fn those_of_ours_say_where_they_are_and_what_differs() {
    for (text, expected) in [
        ("SERIAL()", "4"),
        ("\"P-\"&TEXT(SERIAL(),\"00\")", "\"P-04\""),
        ("ROW()", "4"),
        ("COLUMN()", "3"),
        ("NE(C2,C3)", "TRUE"),
        ("NE(A2,\"GROUND FLOOR\")", "FALSE"),
        ("NE(C2,\"24.5\")", "TRUE"),
        ("NE(A7,0)", "FALSE"),
        // An error is only seen by who asks for it.
        ("COUNT(E1:E7)", "error"),
        ("MAX(E1:E7)", "error"),
        ("COUNTIF(E1:E7,\">1\")", "4"),
        ("COUNTIF(E1:E7,\"<>1\")", "7"),
        ("COUNTA(E1:E7)", "6"),
        ("IFERROR(SUM(E1:E7),\"no\")", "\"no\""),
        ("IF(TRUE,1,E7)", "1"),
        ("IFERROR(#REF!,2)", "2"),
        ("ROW(#REF!)", "error"),
        ("COUNTIFS(A2:A6,\"Roof\",C2:C5,40)", "error"),
        ("COUNTIF(A7:B7,\">=\")", "0"),
        ("COUNTIF({\"5\",\"x\",5},5)", "2"),
        ("COUNTIF({\"a*b\",\"axb\"},\"a~*b\")", "1"),
        ("SEARCH(\"~?\",\"a?\")", "2"),
        ("MATCH(\"a\",{1,2,\"b\"})", "error"),
        ("MATCH(12,{40,12,12,4},-1)", "2"),
        ("MATCH(12,C2:D6,0)", "error"),
        ("XLOOKUP(\"Kitchen\",B2:B6,C2:C3)", "error"),
        ("AND(A2:F2)", "TRUE"),
        ("IFS(TRUE,1,FALSE)", "error"),
        ("IRR({0,0})", "error"),
        ("BIN2DEC(\"-1\")", "error"),
        ("HEX2DEC(\"+F\")", "error"),
        ("50%%", "0.005"),
        ("SIN(PI())", "0"),
        ("ROUND(0,1E9)", "0"),
        ("ROUND(24.5,1E9)", "24.5"),
        ("ROUND(24.5,-1E9)", "0"),
        // A holiday on a Saturday, and one said twice.
        ("NETWORKDAYS(46447,46477,{46466,46462,46462})", "22"),
        ("SUBSTITUTE(\"a-b\",\"-\",\"+\",0)", "error"),
        ("TEXT(0.5104,\"mm:ss\")", "\"14:58\""),
        ("TEXT(E2,\"dd mmm\")", "error"),
        ("TEXT(E2,\"dddd\")", "error"),
        ("TEXT(E2,\"d \"\"of\"\" m\")", "\"15 of 3\""),
        // A range is no value alone, nor a list.
        ("A2:A3&\"\"", "error"),
        ("{1,2}+1", "error"),
        ("SUM({1,-2,3})", "2"),
    ] {
        let value = given(text);
        assert!(is_alike(&value, expected), "{text}: {}", told(&value));
    }
}

#[test]
fn what_would_never_end_is_an_error_at_once() {
    let ask = "REPT(\"a\",32767)";
    assert_eq!(given(&format!("LEN({ask})")), Value::from(32_767.0));
    for text in [
        "REPT(\"a\",32768)".to_owned(),
        "REPT(\"a\",1E15)".to_owned(),
        format!("{ask}&\"a\""),
        format!("CONCAT({ask},{ask},{ask},{ask},{ask})"),
        format!("SUBSTITUTE({ask},\"a\",\"aa\")"),
        "WORKDAY(DATE(2027,1,1),1E15)".to_owned(),
        "EDATE(DATE(2027,1,1),1E15)".to_owned(),
        "DATE(2027,1E15,1)".to_owned(),
        "TEXT(1,REPT(\"0\",32767)&\".\"&REPT(\"0\",300))".to_owned(),
    ] {
        let value = given(&text);
        assert_eq!(value, Value::Error, "{}", &text[..20.min(text.len())]);
    }
    // Any letters a hundred times, none of them there.
    let pattern = "*a".repeat(100) + "b";
    let text = format!("COUNTIF({{\"x\"}},\"{pattern}\")+IFERROR(SEARCH(\"{pattern}\",{ask}),7)");
    assert_eq!(given(&text), Value::from(7.0));
}

#[test]
fn the_list_is_in_order_and_has_no_other() {
    let names: Vec<_> = table_functions().map(|(name, ..)| name).collect();
    assert!(names.is_sorted());
    assert_eq!(names.len(), 125);
    for (name, least, most) in table_functions() {
        let function = Function::read(&name.to_lowercase()).unwrap();
        assert_eq!(function.name, name);
        assert!(function.takes(least) && most.is_none_or(|most| most >= least));
        assert!(!function.takes(least.wrapping_sub(1)));
        assert!(!most.is_some_and(|most| function.takes(most + 1)));
    }
}
