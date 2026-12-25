use super::*;

fn cell(text: &str) -> TableCell {
    let mut cell = TableCell::new();
    cell.set_text(text);
    cell
}

fn format(kind: NumberKind, decimals: u8, thousands: bool, texts: [&str; 2]) -> NumberFormat {
    NumberFormat {
        kind,
        decimals,
        thousands,
        before: texts[0].to_owned(),
        after: texts[1].to_owned(),
    }
}

fn plain(decimals: u8) -> NumberFormat {
    format(NumberKind::Plain, decimals, false, ["", ""])
}

fn all(bold: bool, italic: bool, underline: bool) -> Emphasis {
    Emphasis {
        bold,
        italic,
        underline,
        strike: false,
        justified: false,
    }
}

fn struck(underline: bool) -> Emphasis {
    Emphasis {
        strike: true,
        ..all(false, false, underline)
    }
}

fn justified(underline: bool) -> Emphasis {
    Emphasis {
        justified: true,
        ..all(false, false, underline)
    }
}

#[test]
fn a_text_is_told_from_the_codes_round_all_of_it() {
    for (value, text, emphasis) in [
        ("one\\Ptwo", "one\\Ptwo", all(false, false, false)),
        (
            "{\\fArial|b1|i0|c0|p34;one}",
            "one",
            all(true, false, false),
        ),
        ("\\fArial|b1|i1|c0|p34;one", "one", all(true, true, false)),
        ("{\\Lone}", "one", all(false, false, true)),
        ("\\Lone\\l", "one", all(false, false, true)),
        (
            "{\\fArial|b0|i0;\\Q15;\\Lone\\\\l}",
            "one\\\\l",
            all(false, true, true),
        ),
        ("{\\Q0;one}", "one", all(false, false, false)),
        ("", "", all(false, false, false)),
        ("\\pxqj;one\\Ptwo", "one\\Ptwo", justified(false)),
        ("{\\Kone}", "one", struck(false)),
        ("{\\L\\Kone\\k\\l}", "one", struck(true)),
        ("\\K\\Lone\\k", "one", struck(true)),
        ("\\Lone\\\\k", "one\\\\k", all(false, false, true)),
        ("{\\pqj;\\Lone}", "one", justified(true)),
        ("\\pxqj;{\\Lone}", "one", justified(true)),
        ("\\pq*;one", "one", all(false, false, false)),
    ] {
        let said = spoken(value).unwrap();
        assert_eq!((&*said.text, said.emphasis), (text, emphasis), "{value}");
        assert_eq!(format!("{}{}{}", said.before, text, said.after), value);
        assert_eq!(emphasis_of(value), emphasis);
    }
    for value in [
        "one {\\Ltwo}",
        "{\\Lone} two",
        "{\\Lone}{\\Ltwo}",
        "{\\H2x;one}",
        "\\Lone\\l two",
        "{\\Lone\\}",
        "{one",
        "\\fArial",
        "\\C1;one",
        "\\pxqc;one",
        "\\pi1,l2;one",
        "\\pxqj",
        "one\\P\\pxqj;two",
        "{\\L{one}}",
    ] {
        assert!(spoken(value).is_none(), "{value}");
        assert_eq!(emphasis_of(value), Emphasis::default());
    }
}

#[test]
fn a_text_is_written_bold_in_its_font_or_in_arial() {
    let mut bold = cell("one");
    emphasize(&mut bold, &Face::default(), |e| e.bold = true);
    assert_eq!(bold.text_value(), "{\\fArial|b1|i0|c0|p0;one}");
    emphasize(&mut bold, &Face::default(), |e| e.italic = true);
    assert_eq!(bold.text_value(), "{\\fArial|b1|i1|c0|p0;one}");
    // An SHX font leans by itself.
    emphasize(&mut bold, &Face::default(), |e| e.bold = false);
    assert_eq!(bold.text_value(), "{\\Q15;one}");
    emphasize(&mut bold, &Face::default(), |e| e.underline = true);
    assert_eq!(bold.text_value(), "{\\Q15;\\Lone}");
    emphasize(&mut bold, &Face::default(), |e| e.strike = true);
    assert_eq!(bold.text_value(), "{\\Q15;\\L\\Kone}");
    emphasize(&mut bold, &Face::default(), |e| {
        (e.italic, e.underline) = (false, false);
    });
    assert_eq!(bold.text_value(), "{\\Kone}");
    emphasize(&mut bold, &Face::default(), |e| *e = Emphasis::default());
    assert_eq!(bold.text_value(), "one");
    assert_eq!(bold.contents[0].value.text, "one");

    // Justified, inside of the others' codes.
    emphasize(&mut bold, &Face::default(), |e| e.justified = true);
    assert_eq!(bold.text_value(), "\\pxqj;one");
    emphasize(&mut bold, &Face::default(), |e| e.underline = true);
    assert_eq!(bold.text_value(), "{\\L\\pxqj;one}");
    put_text(&mut bold, "a\nb");
    assert_eq!(bold.text_value(), "{\\L\\pxqj;a\\Pb}");

    let calibri = Face {
        family: Some("Calibri".to_owned()),
        bold: false,
    };
    let mut own = cell("one");
    emphasize(&mut own, &calibri, |e| e.italic = true);
    assert_eq!(own.text_value(), "{\\fCalibri|b0|i1|c0|p0;one}");
    emphasize(&mut own, &calibri, |e| *e = Emphasis::default());
    assert_eq!(own.text_value(), "one");

    // A font it was given elsewhere stays.
    let mut given = cell("{\\fTimes New Roman|b0|i0|c0|p18;one}");
    emphasize(&mut given, &Face::default(), |e| e.underline = true);
    let now = "{\\fTimes New Roman|b0|i0|c0|p0;\\Lone}";
    assert_eq!(given.text_value(), now);

    // Not one with codes in part of it, nor one with nothing.
    for text in ["one {\\Ltwo}", ""] {
        let mut other = cell(text);
        emphasize(&mut other, &Face::default(), |e| e.bold = true);
        assert_eq!(other.text_value(), text);
    }
}

#[test]
fn what_is_written_keeps_the_codes_round_it() {
    let mut cell = cell("{\\Lone}");
    put_text(&mut cell, "a\n{b}");
    assert_eq!(cell.text_value(), "{\\La\\P\\{b\\}}");
    assert_eq!(typed(&cell).unwrap(), "a\n{b}");
    put_text(&mut cell, "");
    assert_eq!(cell.text_value(), "");
}

#[test]
fn a_number_is_shown_as_its_format_says() {
    let money = format(NumberKind::Currency, 2, true, ["$ ", ""]);
    let area = format(NumberKind::Area, 1, false, ["", " m²"]);
    let percent = format(NumberKind::Percent, 0, false, ["", "%"]);
    for (format, number, shown) in [
        (&money, 1234567.891, "$ 1,234,567.89"),
        (&money, -12.0, "$ -12.00"),
        (&money, 999.995, "$ 1,000.00"),
        (&money, -0.001, "$ 0.00"),
        (&area, 12.25, "12.3 m²"),
        (&percent, 0.125, "13%"),
        (&plain(0), 100000.0, "100000"),
        (&plain(3), 1.0005, "1.001"),
        (&plain(2), 1e300, &format!("{:.2}", 1e300)),
    ] {
        assert_eq!(format.shows(number), shown);
    }
}

#[test]
fn a_format_is_kept_as_autocad_s_field_formats() {
    for (format, picture) in [
        (plain(2), "%lu2%pr2"),
        (
            format(NumberKind::Plain, 0, true, ["", ""]),
            "%lu2%pr0%th44",
        ),
        (
            format(NumberKind::Currency, 2, true, ["$ ", ""]),
            "%lu2%pr2%th44%ps[$ ,]",
        ),
        (
            format(NumberKind::Percent, 1, false, ["", "%"]),
            "%lu2%pr1%ps[,%]%ct8[100]",
        ),
        (
            format(NumberKind::Volume, 3, false, ["", " m³"]),
            "%lu2%pr3%ps[, m³]",
        ),
    ] {
        assert_eq!(format.picture(), picture);
        assert_eq!(
            NumberFormat::read(picture, format.kind.unit()),
            Some(format)
        );
    }
    // Those ours does not have are nobody's.
    let none = ValueUnitType::NoUnits;
    for picture in [
        "",
        "%lu1%pr2",
        "%lu2%pr2%zs8",
        "%lu2%pr99",
        "%lu2%pr2%ct8[100]",
    ] {
        assert_eq!(NumberFormat::read(picture, none), None, "{picture}");
    }
    assert_eq!(NumberFormat::read("%lu2%pr2", ValueUnitType::Angle), None);
    assert_eq!(
        NumberFormat::read("%lu2%pr2", ValueUnitType::Percentage),
        None
    );
    for text in ["a,b", "a]", "\\L", "{", "\n", &"x".repeat(33)] {
        assert!(!format(NumberKind::Plain, 0, false, [text, ""]).is_valid());
    }
    assert!(!plain(9).is_valid());
}

#[test]
fn a_number_is_read_with_or_without_its_format() {
    let money = format(NumberKind::Currency, 2, true, ["S/ ", ""]);
    for (text, number) in [
        ("12", Some(12.0)),
        (" 1,234.5 ", Some(1234.5)),
        ("S/ 12", Some(12.0)),
        ("S/-12", Some(-12.0)),
        ("-S/ 12", Some(-12.0)),
        ("+.5", Some(0.5)),
        ("5.", Some(5.0)),
        ("--5", None),
        ("1,23", None),
        ("1234,567", None),
        (",123", None),
        ("1.2.3", None),
        ("1e5", None),
        (".", None),
        ("", None),
        ("inf", None),
        ("12 m", None),
        (&"9".repeat(400), None),
    ] {
        assert_eq!(money.number(text), number, "{text:?}");
    }
    let percent = format(NumberKind::Percent, 0, false, ["", "%"]);
    assert_eq!(percent.number("12"), Some(0.12));
    assert_eq!(percent.number("12.5 %"), Some(0.125));
}

#[test]
fn a_cell_with_a_format_holds_the_number_typed() {
    let mut cell = cell("1234.5");
    let money = format(NumberKind::Currency, 2, true, ["$ ", ""]);
    set_number_format(&mut cell, Some(&money));
    let value = &cell.contents[0].value;
    assert_eq!(
        (value.value_type, value.numeric_value),
        (CellValueType::Double, 1234.5)
    );
    assert_eq!(value.unit_type, ValueUnitType::Currency);
    assert_eq!(cell.text_value(), "$ 1,234.50");
    assert_eq!(typed(&cell).unwrap(), "1234.5");
    put_text(&mut cell, "7");
    assert_eq!(cell.text_value(), "$ 7.00");
    // A text is a text, and the format waits for a number.
    put_text(&mut cell, "none");
    assert_eq!((cell.text_value(), number_in(&cell)), ("none", None));
    assert_eq!(cell.contents[0].value.value_type, CellValueType::String);
    put_text(&mut cell, "$ 8.126");
    assert_eq!(cell.text_value(), "$ 8.13");
    assert_eq!(typed(&cell).unwrap(), "8.126");
    // Bold goes on round it.
    emphasize(&mut cell, &Face::default(), |e| e.bold = true);
    assert_eq!(cell.text_value(), "{\\fArial|b1|i0|c0|p0;$ 8.13}");
    assert_eq!(number_in(&cell), Some(8.126));
    put_text(&mut cell, "9");
    assert_eq!(cell.text_value(), "{\\fArial|b1|i0|c0|p0;$ 9.00}");
    set_number_format(&mut cell, None);
    assert_eq!(cell.text_value(), "{\\fArial|b1|i0|c0|p0;9}");
    assert_eq!((number_in(&cell), number_format(&cell)), (None, None));
}

#[test]
fn a_percentage_is_of_what_the_cell_had() {
    let percent = format(NumberKind::Percent, 0, false, ["", "%"]);
    for (text, shown, now, back) in [
        ("0.07", "7%", "7%", "0.07"),
        ("12", "1200%", "1200%", "12"),
        ("12%", "12%", "12%", "0.12"),
        ("0.29", "29%", "29%", "0.29"),
    ] {
        let mut cell = cell(text);
        set_number_format(&mut cell, Some(&percent));
        assert_eq!(cell.text_value(), shown);
        assert_eq!(typed(&cell).unwrap(), now);
        // Typed again as it says, it is the same.
        put_text(&mut cell, now);
        set_number_format(&mut cell, Some(&plain(2)));
        assert_eq!(typed(&cell).unwrap(), back);
    }
}

#[test]
fn decimals_are_those_typed() {
    for (text, decimals) in [
        ("1.250", Some(3)),
        ("7", Some(0)),
        ("one", None),
        ("", None),
    ] {
        assert_eq!(decimals_typed(&cell(text)), decimals, "{text}");
    }
}

#[test]
fn a_text_style_with_thick_letters_says_so() {
    let bold = Face {
        family: Some("Arial".to_owned()),
        bold: true,
    };
    let mut cell = TableCell::new();
    cell.set_text("A");
    emphasize(&mut cell, &bold, |e| e.bold = true);
    assert_eq!(cell.text_value(), "A", "they are already");
    emphasize(&mut cell, &bold, |e| e.underline = true);
    assert_eq!(cell.text_value(), "{\\LA}");
    assert!(spoken("{\\LA}").unwrap().emphasis_in(true).bold);
    emphasize(&mut cell, &bold, |e| *e = Emphasis::default());
    assert_eq!(cell.text_value(), "{\\fArial|b0|i0|c0|p0;A}");
    assert!(!spoken(cell.text_value()).unwrap().emphasis_in(true).bold);
    emphasize(&mut cell, &bold, |e| e.bold = true);
    assert_eq!(cell.text_value(), "A");
    emphasize(&mut cell, &bold, |e| e.italic = true);
    assert_eq!(cell.text_value(), "{\\fArial|b1|i1|c0|p0;A}");
}

#[test]
fn a_text_is_written_thick_but_for_its_own_font() {
    let codes = "\\fCalibri|b1|i0|c0|p0;";
    for (value, thicker) in [
        ("A", format!("{{{codes}A}}")),
        ("{\\LA}", format!("{{{codes}\\LA}}")),
        ("\\pxqj;A", format!("{{{codes}\\pxqj;A}}")),
        ("{\\C1;A} B", format!("{{{codes}{{\\C1;A}} B}}")),
        ("{\\fArial|b0|i0;A}", "{\\fArial|b0|i0;A}".to_owned()),
    ] {
        assert_eq!(thick(value, Some("Calibri")), thicker, "{value}");
    }
    assert_eq!(thick("A", None), "{\\fArial|b1|i0|c0|p0;A}");
    assert!(spoken(&thick("{\\LA}", None)).unwrap().emphasis.bold);
}
