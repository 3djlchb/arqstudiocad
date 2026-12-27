use super::*;
use crate::formula::CellFunction;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{drawing, edit, fails, read_back, write};
use crate::table_totals::Subtotals;

/// The rule `said` says: its kind and its pairs, one after another.
pub(crate) fn rule(said: &str) -> CellRule {
    let mut parts = said.split('|');
    let kind = parts.next().unwrap();
    let mut pairs = vec![("rule".to_owned(), kind.to_owned())];
    pairs.extend(parts.map(|part| {
        let (name, value) = part.split_once('=').unwrap();
        (name.to_owned(), value.to_owned())
    }));
    CellRule::read(&pairs).unwrap_or_else(|| panic!("{said}"))
}

/// The cells and the first value of each rule of table `id`.
pub(crate) fn says(doc: &Document, id: EntityId) -> Vec<String> {
    let each = |rule: CellRule| {
        let pairs = rule.pairs();
        let of = |name: &'static str| pairs.iter().filter(move |(own, _)| own == name);
        let values: Vec<_> = of("cells").chain(of("value")).chain(of("limit")).collect();
        let values: Vec<_> = values.into_iter().map(|(_, value)| value.trim()).collect();
        values.join(" ")
    };
    let rules = doc.table_rules(id).unwrap();
    rules.into_iter().map(each).collect()
}

pub(crate) fn give(doc: &mut Document, id: EntityId, rules: &[&str]) {
    let rules = rules.iter().map(|said| rule(said)).collect();
    edit(doc, id, TableEdit::Rules(RuleChange::Set(rules)));
}

/// A table of a title, a header and six data rows with a number in the last
/// column.
pub(crate) fn schedule(numbers: [&str; 6]) -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    rows(&mut doc, id, 3, 4, true);
    let texts: Vec<_> = numbers
        .iter()
        .enumerate()
        .map(|(row, text)| (row + 2, 2, (*text).to_owned()))
        .collect();
    doc.set_table_cells(id, &texts, false).unwrap();
    (doc, id)
}

fn rows(doc: &mut Document, id: EntityId, row: usize, count: usize, after: bool) {
    edit(doc, id, TableEdit::InsertRows { row, count, after });
}

fn columns(doc: &mut Document, id: EntityId, column: usize, after: bool) {
    let count = 1;
    let put = TableEdit::InsertColumns {
        column,
        count,
        after,
    };
    edit(doc, id, put);
}

const EVERY: [&str; 17] = [
    "bar|cells=C3:C8|color=#4A90D0|solid=0|only=1|limit=automatic |limit=number =C3",
    "scale|cells=C3|limit=least |color=#F8696B|limit=greatest |color=#63BE7B",
    "scale|cells=C3|limit=least |color=#F8696B|limit=percentile 50|color=#FFEB84|limit=greatest |color=#63BE7B",
    "icons|cells=C3:C8|set=4 arrows|reversed=1|only=0|limit=percent 75|limit=percent 50|limit=number 25",
    "value|cells=A3:B4;C8|stop=1|is=between|value=1|value==$C$3*2|text=#9C0006|fill=#FFC7CE",
    "value|cells=A3|is=above|value=10|outline=#C00000|bold=1|italic=1|underline=1|strike=1",
    "text|cells=A3|is=begins|value=wall|fill=#FFFFFF",
    "date|cells=A3|is=last 7 days|fill=#FFFFFF",
    "blank|cells=A3|fill=#FFFFFF",
    "filled|cells=A3|fill=#FFFFFF",
    "error|cells=A3|fill=#FFFFFF",
    "sound|cells=A3|fill=#FFFFFF",
    "top|cells=A3|low=1|count=10|percent=1|fill=#FFFFFF",
    "average|cells=A3|is=2 below|fill=#FFFFFF",
    "repeated|cells=A3|unique=1|fill=#FFFFFF",
    "formula|cells=A3|value==MOD(ROW(),2)=0|fill=#FFFFFF",
    "filled|cells=A3|number=%lu2%pr1%ct8[100]|counts=percent",
];

#[test]
fn rules_are_kept_with_their_table_in_every_version() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(&mut doc, id, &EVERY);
    let rules = doc.table_rules(id).unwrap();
    assert_eq!(rules.len(), EVERY.len());
    for (rule, said) in rules.iter().zip(EVERY) {
        let pairs = rule.pairs();
        let joined: Vec<_> = pairs[1..].iter().map(|(n, v)| format!("{n}={v}")).collect();
        assert_eq!(format!("{}|{}", rule.kind(), joined.join("|")), said);
    }
    let made = || {
        let (mut doc, id) = schedule(["1"; 6]);
        give(&mut doc, id, &EVERY);
        (doc, id)
    };
    read_back(made, |read, id, case| {
        assert_eq!(read.table_rules(id).unwrap(), rules, "{case}");
    });
    // Every name says its value, and only that.
    assert!(
        IconSet::ALL
            .iter()
            .all(|set| IconSet::named(set.name()) == Some(*set))
    );
    let counts: Vec<_> = IconSet::ALL.iter().map(|set| set.count()).collect();
    assert_eq!(counts, [3, 3, 3, 3, 4, 5, 5]);
}

#[test]
fn a_rule_that_says_nothing_known_is_none() {
    let read = |pairs: &[(&str, &str)]| {
        let pairs = pairs
            .iter()
            .map(|(n, v)| ((*n).to_owned(), (*v).to_owned()));
        CellRule::read(&pairs.collect::<Vec<_>>())
    };
    assert_eq!(read(&[]), None);
    assert_eq!(read(&[("rule", "other"), ("cells", "A1")]), None);
    assert_eq!(read(&[("rule", "blank")]), None);
    assert_eq!(
        read(&[("rule", "date"), ("cells", "A1"), ("is", "soon")]),
        None
    );
    // As many limits as its colors, or its icons.
    let scale = [
        ("rule", "scale"),
        ("cells", "A1"),
        ("limit", "least "),
        ("color", "#FFFFFF"),
    ];
    assert_eq!(read(&scale), None);
    let more = [&scale[..], &[("limit", "greatest ")]].concat();
    assert_eq!(read(&more), None);
    let icons = [
        ("rule", "icons"),
        ("cells", "A1"),
        ("set", "3 flags"),
        ("limit", "least "),
    ];
    assert_eq!(read(&icons), None);
    let bar = [
        ("rule", "bar"),
        ("cells", "A1"),
        ("color", "#FFFFFF"),
        ("limit", "least "),
    ];
    assert_eq!(read(&bar), None);
}

#[test]
fn cells_are_read_as_they_are_typed() {
    let read = |text: &str| read_cells(text).map(|boxes| cells_said(&boxes));
    assert_eq!(
        read(" =$c$3 : C8, e3;;aa10:Z9").as_deref(),
        Some("C3:C8;E3;Z9:AA10")
    );
    for wrong in ["", ";", "C", "3", "C3:", "C3:C4:C5", "C0", "C3 to C8"] {
        assert_eq!(read(wrong), None, "{wrong}");
    }
}

#[test]
fn why_a_rule_cannot_be_is_said() {
    use RuleProblem as W;
    let problem = |said: &str| rule(said).problem(8, 3);
    let format = "fill=#FFFFFF";
    for (said, why) in [
        ("blank|cells=A1:C8", None),
        ("blank|cells=A1:C9", Some(W::Cells)),
        ("blank|cells=D1", Some(W::Cells)),
        ("blank|cells=what", Some(W::Cells)),
        ("value|cells=A1|is=above|value= ", Some(W::Value)),
        ("value|cells=A1|is=above|value=1", None),
        ("value|cells=A1|is=between|value=1", Some(W::Value)),
        ("value|cells=A1|is=above|value==SUM(", Some(W::Formula)),
        (
            "value|cells=A1|is=outside|value=1|value==)",
            Some(W::Formula),
        ),
        ("value|cells=A1|is=above|value==SERIAL()", Some(W::Formula)),
        (
            "value|cells=A1|is=above|value==BLOCK.COUNT(\"a\")",
            Some(W::Formula),
        ),
        ("text|cells=A1|is=has|value=", Some(W::Value)),
        ("text|cells=A1|is=has|value==(", Some(W::Formula)),
        ("formula|cells=A1|value= = ", Some(W::NoFormula)),
        ("formula|cells=A1|value=A1>", Some(W::Formula)),
        ("formula|cells=A1|value=A1>2", None),
        ("top|cells=A1|count=1000", None),
        ("top|cells=A1|count=1001", Some(W::Count)),
        ("top|cells=A1|count=0", Some(W::Count)),
        ("top|cells=A1|count=ten", Some(W::Count)),
        ("top|cells=A1|count=100|percent=1", None),
        ("top|cells=A1|count=101|percent=1", Some(W::Percent)),
    ] {
        assert_eq!(problem(&format!("{said}|{format}")), why, "{said}");
    }
    assert_eq!(problem("blank|cells=A1"), Some(W::Format));
    assert_eq!(problem("blank|cells=A1|stop=1"), Some(W::Format));
    let bar = |limit: &str| {
        problem(&format!(
            "bar|cells=A1|color=#FFFFFF|limit={limit}|limit=greatest "
        ))
    };
    for (limit, why) in [
        ("least ", None),
        ("number -5", None),
        ("number =A1", None),
        ("number x", Some(W::Limit)),
        ("percent ", Some(W::Limit)),
        ("percent 101", Some(W::Limit)),
        ("percentile -1", Some(W::Limit)),
        ("percentile 100", None),
        ("number =(", Some(W::Formula)),
    ] {
        assert_eq!(bar(limit), why, "{limit}");
    }
    let names = [
        W::Cells,
        W::Value,
        W::NoFormula,
        W::Formula,
        W::Count,
        W::Percent,
        W::Limit,
        W::Format,
    ];
    let names = names.map(W::name);
    assert_eq!(
        names.iter().collect::<std::collections::HashSet<_>>().len(),
        8
    );
}

#[test]
fn a_rule_that_cannot_be_changes_nothing() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(&mut doc, id, &["blank|cells=C3|fill=#FFFFFF"]);
    let wrong = rule("blank|cells=C9|fill=#FFFFFF");
    let good = rule("filled|cells=C3|fill=#FFFFFF");
    for change in [
        RuleChange::Set(vec![good.clone(), wrong.clone()]),
        RuleChange::Add(wrong.clone(), true),
        RuleChange::Set(vec![good; MOST_RULES + 1]),
    ] {
        let said = fails(&mut doc, id, TableEdit::Rules(change));
        assert!(said.contains("rule"), "{said}");
    }
    assert_eq!(says(&doc, id), ["C3"]);
    let why = doc.table_rule_problem(id, &wrong).unwrap();
    assert_eq!(why, Some(RuleProblem::Cells));
    assert!(doc.table_rules(999).is_err());
}

#[test]
fn rules_are_added_first_and_taken_away() {
    let (mut doc, id) = schedule(["1"; 6]);
    let mut add = |said: &str, instead: bool| {
        let change = RuleChange::Add(rule(said), instead);
        assert!(edit(&mut doc, id, TableEdit::Rules(change)));
        says(&doc, id)
    };
    add("blank|cells=C3:C8|fill=#FFFFFF", false);
    let bar = "bar|cells=C3:C8|color=#4A90D0|limit=automatic |limit=automatic ";
    assert_eq!(add(bar, true), ["C3:C8 automatic automatic", "C3:C8"]);
    // One of its kind there goes, not another, nor one of other cells.
    let other = "bar|cells=C3:C8|color=#69A644|limit=least |limit=automatic ";
    assert_eq!(add(other, true), ["C3:C8 least automatic", "C3:C8"]);
    let beside = "bar|cells=B3:B8|color=#69A644|limit=least |limit=automatic ";
    assert_eq!(add(beside, true).len(), 3);
    assert_eq!(add(beside, false).len(), 4);

    let clear = |cells| TableEdit::Rules(RuleChange::Clear(cells));
    edit(&mut doc, id, clear(Some([2, 1, 7, 1])));
    assert_eq!(says(&doc, id), ["C3:C8 least automatic", "C3:C8"]);
    edit(&mut doc, id, clear(Some([4, 2, 4, 2])));
    assert_eq!(
        says(&doc, id),
        ["C3:C4;C6:C8 least automatic", "C3:C4;C6:C8"]
    );
    assert!(edit(&mut doc, id, clear(None)));
    assert_eq!(says(&doc, id), [""; 0]);
    assert!(!edit(&mut doc, id, clear(None)));
    assert!(doc.cad().xrecord(handle(id), RULES_KEY).is_none());
}

#[test]
fn a_formula_goes_on_with_its_cells_when_its_first_one_leaves() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(
        &mut doc,
        id,
        &["formula|cells=C3:C8|value=b3>$A$3|fill=#FFFFFF"],
    );
    assert_eq!(says(&doc, id), ["C3:C8 =B3>$A$3"]);
    let clear = TableEdit::Rules(RuleChange::Clear(Some([2, 0, 3, 2])));
    edit(&mut doc, id, clear);
    assert_eq!(says(&doc, id), ["C5:C8 =B5>$A$3"]);
    // The limits are the same for all.
    let limited = "bar|cells=C3:C8|color=#4A90D0|limit=number =B8|limit=automatic ";
    give(&mut doc, id, &[limited]);
    let clear = TableEdit::Rules(RuleChange::Clear(Some([2, 0, 3, 2])));
    edit(&mut doc, id, clear);
    assert_eq!(says(&doc, id), ["C5:C8 number =B8 automatic"]);
    // A hole leaves four boxes at most.
    assert_eq!(without([0, 0, 4, 4], [1, 2, 3, 3]).len(), 4);
    assert_eq!(without([0, 0, 1, 1], [2, 0, 3, 3]), [[0, 0, 1, 1]]);
    assert_eq!(without([1, 1, 2, 2], [0, 0, 5, 5]), [[0; 4]; 0]);
}

#[test]
fn rules_follow_the_rows_and_columns() {
    let (mut doc, id) = schedule(["1"; 6]);
    let limited = "bar|cells=C4:C6|color=#4A90D0|limit=number =$C$8|limit=automatic ";
    give(
        &mut doc,
        id,
        &[
            "value|cells=C4:C6|is=above|value==B4+$B$8|fill=#FFFFFF",
            limited,
        ],
    );
    let is = |doc: &Document, cells: &str, value: &str, limit: &str| {
        let bar = format!("{cells} number ={limit} automatic");
        assert_eq!(says(doc, id), [format!("{cells} ={value}"), bar]);
    };
    // Over them, among them, just after them and further down.
    rows(&mut doc, id, 2, 1, true);
    is(&doc, "C5:C7", "B5+$B$9", "$C$9");
    rows(&mut doc, id, 5, 2, false);
    is(&doc, "C5:C9", "B5+$B$11", "$C$11");
    rows(&mut doc, id, 8, 1, true);
    is(&doc, "C5:C9", "B5+$B$12", "$C$12");
    columns(&mut doc, id, 0, true);
    is(&doc, "D5:D9", "C5+$C$12", "$D$12");
    columns(&mut doc, id, 3, true);
    is(&doc, "D5:D9", "C5+$C$12", "$D$12");
    // Taken out: over them, the first one, and the last ones.
    edit(&mut doc, id, TableEdit::RemoveColumns(0, 1));
    is(&doc, "B5:B9", "A5+$A$12", "$B$12");
    edit(&mut doc, id, TableEdit::RemoveRows(3, 4));
    is(&doc, "B4:B7", "A4+$A$10", "$B$10");
    edit(&mut doc, id, TableEdit::RemoveRows(6, 7));
    is(&doc, "B4:B6", "A4+$A$8", "$B$8");
    edit(&mut doc, id, TableEdit::RemoveRows(3, 5));
    assert_eq!(says(&doc, id), [""; 0]);
}

#[test]
fn a_formula_that_names_what_is_gone_says_so() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(
        &mut doc,
        id,
        &["value|cells=C3:C4|is=above|value==$B$8|fill=#FFFFFF"],
    );
    edit(&mut doc, id, TableEdit::RemoveRows(7, 7));
    assert_eq!(says(&doc, id), ["C3:C4 =#REF!"]);
}

#[test]
fn rows_added_at_the_end_are_of_the_rule_that_got_there() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(
        &mut doc,
        id,
        &[
            "blank|cells=C3:C8|fill=#FFFFFF",
            "blank|cells=A3:A7|fill=#FFFFFF",
        ],
    );
    rows(&mut doc, id, 7, 1, true);
    assert_eq!(says(&doc, id), ["C3:C9", "A3:A7"]);
    // As Tab does past the last cell, and what is pasted there.
    doc.set_table_cells(id, &[], true).unwrap();
    assert_eq!(says(&doc, id), ["C3:C10", "A3:A7"]);
    let clip = crate::table_clip::CellClip::from_text("1\n2").unwrap();
    edit(&mut doc, id, TableEdit::Paste([9, 0, 9, 0], Box::new(clip)));
    assert_eq!(says(&doc, id), ["C3:C11", "A3:A7"]);

    // A total is not, but the rows put over it are.
    edit(&mut doc, id, TableEdit::TotalRow(Some("Total".to_owned())));
    assert_eq!(says(&doc, id), ["C3:C11", "A3:A7"]);
    rows(&mut doc, id, 11, 1, false);
    assert_eq!(says(&doc, id), ["C3:C12", "A3:A7"]);
    edit(&mut doc, id, TableEdit::TotalRow(None));
    assert_eq!(says(&doc, id), ["C3:C12", "A3:A7"]);
    write(&mut doc, id, 11, 2, "4");
    edit(
        &mut doc,
        id,
        TableEdit::Total([2, 2, 11, 2], CellFunction::Sum),
    );
    assert_eq!(says(&doc, id), ["C3:C12", "A3:A7"]);
}

#[test]
fn subtotals_go_among_the_cells_of_a_rule() {
    let (mut doc, id) = schedule(["1", "2", "3", "4", "5", "6"]);
    let names = ["a", "a", "b", "b", "c", "c"];
    for (row, name) in names.iter().enumerate() {
        write(&mut doc, id, row + 2, 0, name);
    }
    give(&mut doc, id, &["blank|cells=C3:C8|fill=#FFFFFF"]);
    let new = Subtotals {
        by: 0,
        function: CellFunction::Sum,
        columns: vec![2],
        sort: false,
        label: "Total {name}".to_owned(),
        total: Some("All".to_owned()),
    };
    edit(&mut doc, id, TableEdit::Subtotals(Some(new)));
    assert_eq!(says(&doc, id), ["C3:C10"]);
    edit(&mut doc, id, TableEdit::Subtotals(None));
    assert_eq!(says(&doc, id), ["C3:C8"]);
    // Sorted, the cells of the rule are those there were.
    let cells = [2, 2, 2, 2];
    edit(
        &mut doc,
        id,
        TableEdit::Sort {
            cells,
            descending: true,
        },
    );
    assert_eq!(says(&doc, id), ["C3:C8"]);
}

#[test]
fn the_look_of_a_cell_is_copied_with_its_rules() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(
        &mut doc,
        id,
        &[
            "value|cells=C3:C5|is=above|value==B3|fill=#FFFFFF",
            "blank|cells=C3:C8;A3|fill=#FFFFFF",
            "filled|cells=B3:C8|fill=#FFFFFF",
        ],
    );
    let paint = |doc: &mut Document, from: CellBox, to: CellBox| {
        let clip = doc.copy_table_cells(id, from).unwrap();
        edit(doc, id, TableEdit::Paint(to, Box::new(clip)))
    };
    // More cells of the same rules; those the copied one is not of are left.
    assert!(paint(&mut doc, [3, 2, 3, 2], [6, 2, 6, 2]));
    assert_eq!(says(&doc, id), ["C3:C5;C7 =B3", "C3:C8;A3", "B3:C8"]);
    assert!(!paint(&mut doc, [3, 2, 3, 2], [6, 2, 6, 2]));
    // Over its first cell, its formula is as if it were still there.
    paint(&mut doc, [4, 2, 4, 2], [2, 2, 2, 2]);
    assert_eq!(says(&doc, id)[0], "C3:C5;C7 =B3");
    // With its first cell gone to the end, it is for the one after it.
    paint(&mut doc, [4, 2, 4, 2], [2, 1, 2, 2]);
    assert_eq!(says(&doc, id)[0], "C4:C5;C7;B3:C3 =B4");
    // One with none takes away those there are.
    paint(&mut doc, [7, 0, 7, 0], [2, 0, 7, 2]);
    assert_eq!(says(&doc, id), [""; 0]);
}

#[test]
fn rules_go_to_another_table_with_the_look() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(
        &mut doc,
        id,
        &["value|cells=C3:C5|is=above|value==B3|stop=1|fill=#FFFFFF"],
    );
    let clip = doc.copy_table_cells(id, [3, 2, 4, 2]).unwrap();
    let (mut other, own) = schedule(["1"; 6]);
    give(&mut other, own, &["blank|cells=A3:B4|fill=#FFFFFF"]);
    edit(
        &mut other,
        own,
        TableEdit::Paint([3, 1, 5, 1], Box::new(clip)),
    );
    assert_eq!(says(&other, own), ["B4:B6 =A4", "A3:B3;A4"]);
    assert!(other.table_rules(own).unwrap()[0].stop);
}

#[test]
fn a_copy_of_a_table_has_its_rules() {
    let (mut doc, id) = schedule(["1"; 6]);
    give(&mut doc, id, &["blank|cells=C3:C8|fill=#FFFFFF"]);
    let copy = doc.clone_entity(id, Handle::NULL).unwrap();
    assert_eq!(says(&doc, copy), ["C3:C8"]);
    let clear = TableEdit::Rules(RuleChange::Clear(None));
    edit(&mut doc, copy, clear);
    assert_eq!((says(&doc, id).len(), says(&doc, copy).len()), (1, 0));
}

#[test]
fn boxes_that_make_one_are_one() {
    let boxes = vec![
        [2, 2, 2, 2],
        [4, 2, 5, 2],
        [3, 2, 3, 2],
        [2, 3, 5, 3],
        [9, 9, 9, 9],
    ];
    assert_eq!(gathered(boxes), [[2, 2, 5, 3], [9, 9, 9, 9]]);
    // At a corner, they do not.
    let apart = vec![[2, 2, 2, 2], [3, 3, 3, 3]];
    assert_eq!(gathered(apart.clone()), apart);
}
