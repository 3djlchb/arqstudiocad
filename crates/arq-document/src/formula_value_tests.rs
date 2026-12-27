use super::*;

#[test]
fn every_day_there_is_comes_back_from_its_number() {
    let day = |number: i64| {
        let day = Day::of(number as f64).unwrap();
        (day.year, day.month, day.day)
    };
    assert_eq!(day(0), (1899, 12, 30));
    assert_eq!(day(61), (1900, 3, 1));
    assert_eq!(day(25_569), (1970, 1, 1));
    assert_eq!(day(46_461), (2027, 3, 15));
    assert_eq!(day(2_958_465), (9999, 12, 31));
    let mut last = day(1);
    for number in 2..=2_958_465 {
        let (year, month, of_month) = day(number);
        let next = (last.0, last.1, last.2 + 1);
        let of_next = (last.0, last.1 + 1, 1);
        let sound = (year, month, of_month) == next
            || last.2 >= 28 && (year, month, of_month) == of_next
            || last == (year - 1, 12, 31) && (month, of_month) == (1, 1);
        assert!(
            sound,
            "{number}: {last:?} and {:?}",
            (year, month, of_month)
        );
        assert_eq!(date_of(year, month, of_month), Some(number as f64));
        last = (year, month, of_month);
    }
    for number in [-0.1, 2_958_466.0, f64::NAN, f64::INFINITY] {
        assert_eq!(Day::of(number), None);
    }
    for (year, month, of_month) in [(10_000, 1, 1), (-1, 1, 1), (9_999, 13, 1), (1_900, 1, -40)] {
        assert_eq!(date_of(year, month, of_month), None);
    }
    // As Excel, a year of two figures is of the first century it knows.
    assert_eq!(date_of(27, 1, 1), date_of(1_927, 1, 1));
}

#[test]
fn a_moment_says_the_second_that_began() {
    let clock = |number: f64| {
        let day = Day::of(number).unwrap();
        (day.hour, day.minute, day.second)
    };
    assert_eq!(clock(46_000.75), (18, 0, 0));
    // The noise of a number takes nothing away.
    for minute in 0..1_440 {
        let (hour, of_hour) = (minute / 60, minute % 60);
        let number = 46_000.0 + minute as f64 / 1_440.0;
        assert_eq!(clock(number), (hour, of_hour, 0));
    }
    assert_eq!(clock(0.999_999), (23, 59, 59));
}

#[test]
fn what_is_typed_in_a_cell_is_read_as_it_is_said() {
    let says = Calculation {
        yes: "VERDADERO".to_owned(),
        no: "FALSO".to_owned(),
        ahead: 0,
        ..Calculation::default()
    };
    let date = |y, m, d| date_of(y, m, d).unwrap();
    for (text, expected) in [
        ("", Value::Nothing),
        ("  ", Value::Nothing),
        ("12.5%", Value::Number(0.125, Look::Percent)),
        (" 15/03/2027 ", Value::Number(date(2027, 3, 15), Look::Date)),
        ("5/3/2027", Value::Number(date(2027, 3, 5), Look::Date)),
        ("2027-03-15", Value::Number(date(2027, 3, 15), Look::Date)),
        (
            "15/03/2027 18:00",
            Value::Number(date(2027, 3, 15) + 0.75, Look::Moment),
        ),
        ("verdadero", Value::Truth(true)),
        ("False", Value::Truth(false)),
    ] {
        assert_eq!(says.typed(text), expected, "{text}");
    }
    for text in [
        "Room",
        "31/02/2027",
        "15/13/2027",
        "15/03/27",
        "2027/03/15",
        "1/50",
        "1:50",
        "15-03-2027",
        "15/03/2027 25:00",
        "15/03/2027 1",
        "1/2/3/2027",
        "+1/03/2027",
        "%",
        "a%",
        "T",
        "15/03/2027x",
        "2027-3",
        "1/1/99999",
    ] {
        assert_eq!(says.typed(text), Value::Text(text.into()), "{text}");
    }
    // Where a number is asked for, a time is one too.
    let number = |text: &str| Value::Text(text.into()).number();
    assert_eq!(number("6:00"), Ok(0.25));
    assert_eq!(number("0:00:30"), Ok(30.0 / 86_400.0));
    assert_eq!(number(" 1,234.5 "), Ok(1_234.5));
    for text in ["", "6", "24:00", "1:60", "1:5:5:5", "1:", "a"] {
        assert_eq!(
            number(text),
            if text == "6" { Ok(6.0) } else { Err(Wrong) },
            "{text}"
        );
    }
}

#[test]
fn values_are_in_the_order_excel_has_them() {
    use Ordering::{Equal, Greater, Less};
    let text = |text: &str| Value::Text(text.into());
    for (a, b, expected) in [
        (Value::from(2.0), Value::from(10.0), Less),
        (Value::from(1e9), text(""), Less),
        (text("z"), Value::Truth(false), Less),
        (text("ñandú"), text("OSO"), Less),
        (text("ñ"), text("n"), Greater),
        (text("Árbol"), text("árbol"), Equal),
        (text("arbol"), text("árbol"), Less),
        (Value::Nothing, text(""), Equal),
        (Value::Nothing, Value::from(0.0), Equal),
        (Value::Nothing, Value::Truth(false), Equal),
        (Value::from(-1.0), Value::Nothing, Less),
        (text("a"), Value::Nothing, Greater),
        (Value::from(0.1 + 0.2), Value::from(0.3), Equal),
        (Value::from(1.0), Value::from(1.000_000_000_000_1), Less),
    ] {
        assert_eq!(a.against(&b), Ok(expected), "{a:?} {b:?}");
        assert_eq!(b.against(&a), Ok(expected.reverse()), "{b:?} {a:?}");
    }
    assert_eq!(Value::Error.against(&Value::from(1.0)), Err(Wrong));
}

#[test]
fn it_knows_what_time_it_is() {
    let at = |ahead| {
        Calculation {
            ahead,
            ..Calculation::default()
        }
        .now()
    };
    // After this was written, and before its century ends.
    assert!((46_000.0..73_000.0).contains(&at(0)));
    let hours = (at(-300) - at(0)) * 24.0;
    assert!((hours + 5.0).abs() < 0.01, "{hours}");
}
