use super::*;
use crate::entity::EntityId;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{edit, table, write};
use crate::table_formulas::lifted;
use crate::table_rules::tests::{rule, schedule};

fn all(doc: &Document, id: EntityId, rules: &[&str]) -> AllGiven {
    let rules: Vec<_> = rules.iter().map(|said| rule(said)).collect();
    let table = lifted(doc.cad(), table(doc, id));
    let laid = doc.laid_now(id);
    given(doc, &table, laid.as_ref(), &rules).unwrap().0
}

/// The rows, as the user counts them, of the cells of column C some of `rules`
/// gives something.
fn held(doc: &Document, id: EntityId, rules: &[&str]) -> Vec<usize> {
    let all = all(doc, id, rules);
    assert!(all.keys().all(|(_, column)| *column == 2), "{rules:?}");
    let mut rows: Vec<usize> = all.keys().map(|(row, _)| row + 1).collect();
    rows.sort_unstable();
    rows
}

fn holds(doc: &Document, id: EntityId, said: &str) -> Vec<usize> {
    let (kind, rest) = said.split_once('|').unwrap_or((said, ""));
    let rest = if rest.is_empty() {
        String::new()
    } else {
        format!("|{rest}")
    };
    held(doc, id, &[&format!("{kind}|cells=C3:C8{rest}|bold=1")])
}

const NONE: [usize; 0] = [];

#[test]
fn a_value_is_compared_with_one_or_two() {
    let (doc, id) = schedule(["5", "10", "15%", "wall", "", "=1/0"]);
    let is = |said: &str| holds(&doc, id, &format!("value|{said}"));
    assert_eq!(is("is=above|value=5"), [4]);
    assert_eq!(is("is=least|value=5"), [3, 4]);
    assert_eq!(is("is=below|value=5"), [5]);
    assert_eq!(is("is=most|value=5"), [3, 5]);
    assert_eq!(is("is=equal|value=15%"), [5]);
    assert_eq!(is("is=equal|value=5.00"), [3]);
    assert_eq!(is("is=equal|value=$ 5.00"), [3]);
    // A text is never a number, nor what is empty or an error anything.
    assert_eq!(is("is=other|value=5"), [4, 5, 6]);
    assert_eq!(is("is=equal|value=WALL"), [6]);
    assert_eq!(is("is=above|value=roof"), [6]);
    // The two in any order, both of them in.
    assert_eq!(is("is=between|value=10|value=5"), [3, 4]);
    assert_eq!(is("is=between|value=5|value=10"), [3, 4]);
    assert_eq!(is("is=outside|value=5|value=9"), [4, 5]);
    // Formulas, of what they name and as the first cell is to the others.
    assert_eq!(is("is=equal|value==5+0"), [3]);
    assert_eq!(is("is=equal|value==C3"), [3, 4, 5, 6]);
    assert_eq!(is("is=equal|value==$C$3"), [3]);
    assert_eq!(is("is=above|value==C2"), [4]);
    assert_eq!(is("is=above|value==1/0"), NONE);
    assert_eq!(is("is=other|value==1/0"), NONE);
}

#[test]
fn numbers_that_differ_in_nothing_are_the_same() {
    let (doc, id) = schedule(["=0.1+0.2", "0.3", "0.30001", "", "", ""]);
    let is = |said: &str| holds(&doc, id, said);
    assert_eq!(is("value|is=equal|value=0.3"), [3, 4]);
    assert_eq!(is("value|is=above|value=0.3"), [5]);
    // A length worked out from a drawing is not exact.
    let (doc, id) = schedule(["=12+0.0000000001", "12", "12.00001", "", "", ""]);
    assert_eq!(holds(&doc, id, "value|is=equal|value=12"), [3, 4]);
    let (doc, id) = schedule(["0.1", "0.1", "0.1", "", "", ""]);
    assert_eq!(holds(&doc, id, "average|is=below"), NONE);
    assert_eq!(holds(&doc, id, "average|is=above"), NONE);
}

#[test]
fn a_text_is_looked_for_whatever_its_capitals_and_accents() {
    let (doc, id) = schedule(["Baño 1", "BANO", "Sala", "21", "", "=1/0"]);
    let is = |said: &str| holds(&doc, id, &format!("text|{said}"));
    assert_eq!(is("is=has|value=bañ"), [3, 4]);
    assert_eq!(is("is=not|value=ban"), [5, 6, 7]);
    assert_eq!(is("is=begins|value=sa"), [5]);
    assert_eq!(is("is=begins|value=al"), NONE);
    assert_eq!(is("is=ends|value=1"), [3, 6]);
    assert_eq!(is("is=has|value==LEFT(C3,2)"), [3, 4, 5, 6, 7]);
    assert_eq!(is("is=has|value==LEFT($C$5,2)"), [5]);
}

#[test]
fn a_date_falls_in_a_period() {
    let (doc, id) = schedule([
        "=TODAY()",
        "=TODAY()-1",
        "=TODAY()+1",
        "=TODAY()-7",
        "46000",
        "=NOW()",
    ]);
    let is = |said: &str| holds(&doc, id, &format!("date|is={said}"));
    assert_eq!(is("today"), [3, 8]);
    assert_eq!(is("yesterday"), [4]);
    assert_eq!(is("tomorrow"), [5]);
    assert_eq!(is("last 7 days"), [3, 4, 8]);

    // Thursday, 2027-01-14.
    let today = 46_401.6;
    let day = crate::formula_value::date_of;
    let monday = day(2027, 1, 11).unwrap();
    assert_eq!(monday, 46_398.0);
    let weeks = [Period::LastWeek, Period::ThisWeek, Period::NextWeek];
    for (at, week) in weeks.into_iter().enumerate() {
        let first = monday - 7.0 + 7.0 * at as f64;
        let falls = |day: f64| falls(day, week, today);
        assert_eq!(
            [-0.1, 0.0, 6.9, 7.0].map(|far| falls(first + far)),
            [false, true, true, false]
        );
    }
    let months = [
        (Period::LastMonth, (2026, 12)),
        (Period::ThisMonth, (2027, 1)),
        (Period::NextMonth, (2027, 2)),
    ];
    for (period, (year, month)) in months {
        let first = day(year, month, 1).unwrap();
        let next = day(year, month + 1, 1).unwrap();
        let falls = |day: f64| falls(day, period, today);
        assert_eq!(
            [first - 1.0, first, next - 1.0, next].map(falls),
            [false, true, true, false]
        );
    }
}

#[test]
fn blanks_and_errors_are_told() {
    let (doc, id) = schedule(["1", "", "=\"\"", "=1/0", "x", ""]);
    assert_eq!(holds(&doc, id, "blank"), [4, 5, 8]);
    assert_eq!(holds(&doc, id, "filled"), [3, 6, 7]);
    assert_eq!(holds(&doc, id, "error"), [6]);
    assert_eq!(holds(&doc, id, "sound"), [3, 4, 5, 7, 8]);
}

#[test]
fn the_first_and_the_last_ones_are_found() {
    let (doc, id) = schedule(["5", "1", "9", "9", "x", "3"]);
    let is = |said: &str| holds(&doc, id, &format!("top|{said}"));
    assert_eq!(is("count=1"), [5, 6]);
    assert_eq!(is("count=3"), [3, 5, 6]);
    assert_eq!(is("count=2|low=1"), [4, 8]);
    assert_eq!(is("count=50"), [3, 4, 5, 6, 8]);
    // Of five, 59 % are two; and one at least.
    assert_eq!(is("count=59|percent=1|low=1"), [4, 8]);
    assert_eq!(is("count=1|percent=1|low=1"), [4]);
    let (doc, id) = schedule([""; 6]);
    assert_eq!(holds(&doc, id, "top|count=10"), NONE);
    assert_eq!(holds(&doc, id, "average|is=least"), NONE);
}

#[test]
fn the_average_parts_the_numbers() {
    // Their average is 5, and their deviation 2.
    let (doc, id) = schedule(["2", "4", "4", "=4+0", "5", "5"]);
    let mut doc = doc;
    let more = TableEdit::InsertRows {
        row: 7,
        count: 2,
        after: true,
    };
    edit(&mut doc, id, more);
    write(&mut doc, id, 8, 2, "7");
    write(&mut doc, id, 9, 2, "9");
    let is = |how: &str| {
        held(
            &doc,
            id,
            &[&format!("average|cells=C3:C10|is={how}|bold=1")],
        )
    };
    assert_eq!(is("above"), [9, 10]);
    assert_eq!(is("below"), [3, 4, 5, 6]);
    assert_eq!(is("least"), [7, 8, 9, 10]);
    assert_eq!(is("most"), [3, 4, 5, 6, 7, 8]);
    assert_eq!(is("1 above"), [10]);
    assert_eq!(is("1 below"), [3]);
    assert_eq!(is("2 above"), NONE);
    write(&mut doc, id, 9, 2, "90");
    let is = |how: &str| {
        held(
            &doc,
            id,
            &[&format!("average|cells=C3:C10|is={how}|bold=1")],
        )
    };
    assert_eq!(is("2 above"), [10]);
    write(&mut doc, id, 9, 2, "-90");
    let is = |how: &str| {
        held(
            &doc,
            id,
            &[&format!("average|cells=C3:C10|is={how}|bold=1")],
        )
    };
    assert_eq!(is("2 below"), [10]);
}

#[test]
fn what_is_repeated_is_told_from_what_is_not() {
    let (doc, id) = schedule(["Door", "door", "1", "=2-1", "2", ""]);
    assert_eq!(holds(&doc, id, "repeated|unique=0"), [3, 4, 5, 6]);
    assert_eq!(holds(&doc, id, "repeated|unique=1"), [7]);
    // One named twice is one.
    let twice = "repeated|cells=C3:C7;C6:C8|unique=0|bold=1";
    assert_eq!(held(&doc, id, &[twice]), [3, 4, 5, 6]);
    let (doc, id) = schedule(["=1/0", "=1/0", "", "", "", ""]);
    assert_eq!(holds(&doc, id, "repeated|unique=0"), NONE);
}

#[test]
fn a_formula_is_asked_of_each_cell() {
    let (doc, id) = schedule(["1", "2", "3", "4", "5", "6"]);
    let is = |said: &str| holds(&doc, id, &format!("formula|value={said}"));
    assert_eq!(is("=MOD(ROW(),2)=0"), [4, 6, 8]);
    assert_eq!(is("=C3>3"), [6, 7, 8]);
    assert_eq!(is("=C3-1"), [4, 5, 6, 7, 8]);
    assert_eq!(is("=SUM(C$3:C3)>9"), [6, 7, 8]);
    assert_eq!(is("=\"yes\""), NONE);
    // Past the table there is nothing to ask.
    assert_eq!(is("=C8>0"), [3]);
}

#[test]
fn rows_of_totals_stay_out_of_a_rule_of_data() {
    let (mut doc, id) = schedule(["1", "2", "3", "4", "5", "6"]);
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    assert_eq!(
        held(&doc, id, &["filled|cells=C3:C9|bold=1"]),
        [3, 4, 5, 6, 7, 8]
    );
    assert_eq!(held(&doc, id, &["filled|cells=C9|bold=1"]), [9]);
    // Nor does a header make one of data; cells out of the table are none.
    let total = held(&doc, id, &["filled|cells=C2;C9;C20;J4|bold=1"]);
    assert_eq!(total, [2, 9]);
}

#[test]
fn merged_cells_are_one() {
    let (doc, id) = schedule(["1", "1", "1", "1", "1", "1"]);
    let all = all(
        &doc,
        id,
        &["filled|cells=A1:C1|bold=1", "blank|cells=A1:C1|bold=1"],
    );
    assert_eq!(all.keys().copied().collect::<Vec<_>>(), [(0, 0)]);
}

#[test]
fn the_first_rule_to_set_something_wins() {
    let (doc, id) = schedule(["1", "5", "10", "", "", ""]);
    let first = "value|cells=C3:C8|is=above|value=4|fill=#FFC7CE|bold=1";
    let second = "filled|cells=C3:C8|fill=#C6EFCE|text=#006100|strike=1";
    let at = |rules: &[&str], row: usize| all(&doc, id, rules).remove(&(row, 2));
    let both = at(&[first, second], 3).unwrap();
    let wanted = Given {
        fill: Some([0xFF, 0xC7, 0xCE]),
        text: Some([0, 0x61, 0]),
        bold: true,
        strike: true,
        ..Given::default()
    };
    assert_eq!(both, wanted);
    let other = at(&[second, first], 3).unwrap();
    assert_eq!((other.fill, other.bold), (Some([0xC6, 0xEF, 0xCE]), true));
    // One that stops the others, where it holds alone.
    let stops = format!("{first}|stop=1");
    let both = [&*stops, second];
    assert_eq!(at(&both, 3).unwrap().text, None);
    assert_eq!(at(&both, 2).unwrap().fill, Some([0xC6, 0xEF, 0xCE]));
    assert_eq!(at(&both, 5), None);
}

#[test]
fn bars_are_as_long_as_their_numbers() {
    let bar = |limits: &str, numbers: [&str; 6]| {
        let (doc, id) = schedule(numbers);
        let said = format!("bar|cells=C3:C8|color=#4A90D0|{limits}");
        let all = all(&doc, id, &[&said]);
        let one = |row: usize| {
            let bar = all.get(&(row, 2))?.bar.clone()?;
            Some((bar.from, bar.to, bar.negative, bar.axis))
        };
        [2, 3, 4, 5].map(one)
    };
    let automatic = "limit=automatic |limit=automatic ";
    let some = |from: f64, to: f64| Some((from, to, false, None));
    let ends = bar(automatic, ["5", "10", "0", "x", "", ""]);
    assert_eq!(ends, [some(0.0, 0.5), some(0.0, 1.0), some(0.0, 0.0), None]);
    // From 0, though none is.
    let ends = bar(automatic, ["5", "10", "", "", "", ""]);
    assert_eq!(ends[0], some(0.0, 0.5));
    // With some less than 0, they go from it.
    let ends = bar(automatic, ["-10", "30", "", "", "", ""]);
    let axis = Some(0.25);
    assert_eq!(ends[0], Some((0.0, 0.25, true, axis)));
    assert_eq!(ends[1], Some((0.25, 1.0, false, axis)));
    let ends = bar(automatic, ["-10", "-5", "", "", "", ""]);
    assert_eq!(ends[1], Some((0.5, 1.0, true, Some(1.0))));
    // From the least one, or between two numbers.
    let ends = bar(
        "limit=least |limit=greatest ",
        ["5", "10", "7.5", "", "", ""],
    );
    assert_eq!(ends[..3], [some(0.0, 0.0), some(0.0, 1.0), some(0.0, 0.5)]);
    let ends = bar(
        "limit=number 20|limit=number =5+5",
        ["5", "15", "40", "", "", ""],
    );
    assert_eq!(ends[..3], [some(0.0, 0.0), some(0.0, 0.5), some(0.0, 1.0)]);
    let ends = bar(
        "limit=percent 50|limit=percentile 75",
        ["0", "10", "20", "40", "100", ""],
    );
    // 50 % of the way is 50, and 40 has three quarters of the others under it.
    assert_eq!(ends[3], some(0.0, 0.0));
    // One alone, and a limit that is no number.
    let ends = bar("limit=least |limit=greatest ", ["5", "5", "", "", "", ""]);
    assert_eq!(ends[0], some(0.0, 0.0));
    assert_eq!(
        bar("limit=number =1/0|limit=greatest ", ["5"; 6]),
        [None; 4]
    );

    let (doc, id) = schedule(["-1", "2", "", "", "", ""]);
    let all = all(
        &doc,
        id,
        &["bar|cells=C3:C8|color=#4A90D0|solid=1|only=1|limit=least |limit=greatest "],
    );
    let bar = |row: usize| all[&(row, 2)].bar.clone().unwrap();
    assert_eq!((bar(2).color, bar(3).color), (NEGATIVE, [0x4A, 0x90, 0xD0]));
    assert!(bar(2).solid && all[&(2, 2)].only == Some(true));
}

#[test]
fn percentiles_are_among_the_numbers() {
    let (doc, id) = schedule(["10", "20", "30", "40", "50", ""]);
    let set = |limit: &str| {
        let said = format!("icons|cells=C3:C8|set=3 flags|limit={limit}|limit=least ");
        let all = all(&doc, id, &[&said]);
        let first = |row: usize| all.get(&(row, 2)).is_some_and(|g| g.icon.unwrap().1 == 0);
        (2..8).filter(|row| first(*row)).count()
    };
    assert_eq!(set("percentile 50"), 3);
    assert_eq!(set("percentile 60"), 2);
    assert_eq!(set("percentile 100"), 1);
    assert_eq!(set("percent 49"), 3);
    assert_eq!(set("percent 51"), 2);
    assert_eq!(set("number 11"), 4);
}

#[test]
fn a_scale_goes_from_color_to_color() {
    let (doc, id) = schedule(["0", "10", "20", "40", "x", ""]);
    let fills = |points: &str| {
        let all = all(&doc, id, &[&format!("scale|cells=C3:C8|{points}")]);
        [2, 3, 4, 5].map(|row| all[&(row, 2)].fill.unwrap()[0])
    };
    let two = "limit=least |color=#000000|limit=greatest |color=#C80000";
    assert_eq!(fills(two), [0, 50, 100, 200]);
    let three =
        "limit=least |color=#000000|limit=number 10|color=#C80000|limit=greatest |color=#640000";
    assert_eq!(fills(three), [0, 200, 167, 100]);
    let within = "limit=number 10|color=#0A0000|limit=number 20|color=#C80000";
    assert_eq!(fills(within), [10, 10, 200, 200]);
    let same = "limit=number 10|color=#0A0000|limit=number 10|color=#C80000";
    assert_eq!(fills(same), [10; 4]);
}

#[test]
fn icons_go_by_the_limits() {
    let (doc, id) = schedule(["0", "33", "67", "100", "x", ""]);
    let icons = |more: &str| {
        let said =
            format!("icons|cells=C3:C8|set=3 arrows|limit=percent 67|limit=percent 33{more}");
        let all = all(&doc, id, &[&said]);
        [2, 3, 4, 5, 6].map(|row| Some(all.get(&(row, 2))?.icon?.1))
    };
    assert_eq!(icons(""), [Some(2), Some(1), Some(0), Some(0), None]);
    assert_eq!(
        icons("|reversed=1"),
        [Some(0), Some(1), Some(2), Some(2), None]
    );
}

#[test]
fn a_rule_that_would_read_too_much_gives_nothing() {
    let (doc, id) = schedule(["1", "2", "3", "4", "5", "6"]);
    let table = lifted(doc.cad(), table(&doc, id));
    let seen = Seen {
        doc: &doc,
        values: values(&doc, &table).unwrap(),
        tall: 8,
        wide: 3,
        hidden: HashSet::new(),
        lines: doc.design_lines(&table, None, DesignOptions::default()),
        currencies: Currencies::default(),
        blocks: Blocks::of(&doc),
        now: 0.0,
    };
    let rule = rule("formula|cells=C3:C8|value==SUM(C$3:C$8)>0|bold=1");
    let mut left = 100;
    assert_eq!(seen.gives(&rule, &mut left).len(), 6);
    assert!(left < 100 - 6 * 6);
    assert_eq!(seen.gives(&rule, &mut 10).len(), 0);
}
