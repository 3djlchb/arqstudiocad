use super::*;

fn list(text: &str) -> TextList {
    TextList::read(text)
}

fn set(text: &str, at: &[usize], mark: &str) -> String {
    let mut list = list(text);
    list.set(at, Some(mark).filter(|mark| !mark.is_empty()));
    list.text()
}

fn relevel(text: &str, at: &[usize], deeper: bool) -> String {
    let mut list = list(text);
    list.relevel(at, deeper);
    list.text()
}

fn renumber(text: &str, start: Option<u32>) -> String {
    let mut list = list(text);
    list.renumber(start);
    list.text()
}

#[test]
fn a_paragraph_is_read_by_its_level_and_its_mark() {
    let read = |text: &str| {
        let list = list(text);
        assert_eq!(list.text(), text);
        let item = &list.items()[0];
        (item.level, item.mark.clone(), item.body.clone())
    };
    let is = |level: usize, mark: &str, body: &str| (level, mark.to_owned(), body.to_owned());
    assert_eq!(read("•\tone"), is(0, "•", "one"));
    assert_eq!(read("\t\tiv)\tone"), is(2, "iv)", "one"));
    assert_eq!(read("12.\t"), is(0, "12.", ""));
    assert_eq!(read("AB.\tx\ty"), is(0, "AB.", "x\ty"));
    assert_eq!(read("\tplain"), is(1, "", "plain"));
    for none in [
        "1. one",
        "one",
        "abc.\tone",
        "aB.\tone",
        ".\tone",
        "1\tone",
        "••\tone",
        "é.\tx",
    ] {
        assert_eq!(read(none), is(0, "", none));
    }
    for (mark, next) in [
        ("1.", Some("2.")),
        ("99)", Some("100)")),
        ("a)", Some("b)")),
        ("z.", Some("aa.")),
        ("AZ.", Some("BA.")),
        ("zz.", Some("a.")),
        ("i.", Some("ii.")),
        ("XIV)", Some("XV)")),
        ("•", None),
        ("x", None),
    ] {
        assert_eq!(TextList::after(mark).as_deref(), next, "{mark}");
    }
    assert!(TextList::is_mark("–") && TextList::is_mark("C.") && !TextList::is_mark("-"));
}

#[test]
fn numbers_follow_one_another_at_each_level() {
    let text = "1.\ta\n1.\tb\n\t3)\tc\n\t9)\td\n7.\te\n\t5)\tf";
    let right = "1.\ta\n2.\tb\n\t1)\tc\n\t2)\td\n3.\te\n\t1)\tf";
    assert_eq!(renumber(text, None), right);
    assert_eq!(renumber("5.\ta\n1.\tb", None), "5.\ta\n6.\tb");
    assert_eq!(renumber("5.\ta\n1.\tb", Some(9)), "9.\ta\n10.\tb");
    // A paragraph between them does not begin again, but a 1 after it does.
    assert_eq!(renumber("1.\ta\nb\n7.\tc", None), "1.\ta\nb\n2.\tc");
    assert_eq!(renumber("1.\ta\nb\n1.\tc", Some(4)), "4.\ta\nb\n1.\tc");
    // Letters that are roman figures too, as the one before them.
    assert_eq!(renumber("h.\ta\ni.\tb\nj.\tc", None), "h.\ta\ni.\tb\nj.\tc");
    let apart = "h.\ta\n\ni.\tb\nj.\tc";
    assert_eq!(renumber(apart, None), apart);
    assert_eq!(
        renumber("i.\ta\nv.\tb\nc.\tc", None),
        "i.\ta\nii.\tb\niii.\tc"
    );
    assert_eq!(renumber("•\ta\n4.\tb", None), "•\ta\n4.\tb");
    assert_eq!(list("•\ta\n\t2.\tb\n4.\tb").start(), Some(4));
    assert_eq!(list("3.\ta\n\t2.\tb").last_number(), Some("3."));
}

#[test]
fn a_list_is_put_on_paragraphs_and_taken_off() {
    assert_eq!(set("a\nb\nc", &[0, 2], "•"), "•\ta\nb\n•\tc");
    assert_eq!(set("a\nb", &[0, 1], "1."), "1.\ta\n2.\tb");
    assert_eq!(set("a\nb", &[1, 7], "A."), "a\nA.\tb");
    assert_eq!(set("•\ta\n•\tb", &[0, 1], "1)"), "1)\ta\n2)\tb");
    assert_eq!(set("3.\ta\n4.\tb", &[0, 1], "a)"), "c)\ta\nd)\tb");
    // The others of the same list change with one of them.
    assert_eq!(set("•\ta\n•\tb\nc\n•\td", &[1], "–"), "–\ta\n–\tb\nc\n•\td");
    assert_eq!(set("•\ta\n1.\tb", &[1], "a)"), "•\ta\na)\tb");
    assert_eq!(set("•\ta\nb", &[1], "–"), "•\ta\n–\tb", "a new item alone");
    // What is under them takes the mark of its level.
    let deep = "1.\ta\n\ta)\tb\n\t\ti)\tc\n2.\td";
    assert_eq!(
        set(deep, &[0], "•"),
        "•\ta\n\ta)\tb\n\t\ti)\tc\n1.\td",
        "one of another kind"
    );
    assert_eq!(
        set(deep, &[0, 1, 2, 3], "•"),
        "•\ta\n\t◦\tb\n\t\t▪\tc\n•\td"
    );
    assert_eq!(set("•\ta\n\t◦\tb", &[0, 1], "A."), "A.\ta\n\t1.\tb");
    assert_eq!(set("1.\ta\n2.\tb\n3.\tc", &[1], ""), "1.\ta\nb\n2.\tc");
    assert_eq!(set("3.\ta\n4.\tb", &[0], ""), "a\n3.\tb");
    assert_eq!(set("\t•\ta", &[0], "✓"), "\t✓\ta");
}

#[test]
fn what_is_numbered_together_goes_on_past_an_empty_paragraph() {
    assert_eq!(set("a\nb\n\nc", &[0, 1, 3], "1."), "1.\ta\n2.\tb\n\n3.\tc");
    assert_eq!(
        set("•\ta\n\n•\tb\n\t•\tc", &[0, 2, 3], "1."),
        "1.\ta\n\n2.\tb\n\ta.\tc"
    );
    assert_eq!(set("\ta\nb", &[0, 1], "1."), "\ta.\ta\n1.\tb");
    // Two lists stay two, and one after another begins at 1.
    assert_eq!(set("1.\ta\n\n1.\tb", &[0, 2], "a)"), "a)\ta\n\na)\tb");
    assert_eq!(set("1.\ta\n\nb", &[2], "1."), "1.\ta\n\n1.\tb");
}

#[test]
fn an_item_changes_level_and_takes_its_mark() {
    // Beside another kind, its own.
    let both = "•\ta\n1.\tb\n\t▪\tc";
    assert_eq!(relevel(both, &[2], false), "•\ta\n1.\tb\n•\tc");
    assert_eq!(
        relevel("1.\ta\n2.\tb\n3.\tc", &[1], true),
        "1.\ta\n\ta.\tb\n2.\tc"
    );
    assert_eq!(
        relevel("1.\ta\n\ta.\tb\n2.\tc", &[1], false),
        "1.\ta\n2.\tb\n3.\tc"
    );
    assert_eq!(relevel("•\ta\n•\tb", &[1], true), "•\ta\n\t◦\tb");
    // As those beside it, over what its level would have.
    assert_eq!(
        relevel("–\ta\n\t✓\tb\n–\tc", &[2], true),
        "–\ta\n\t✓\tb\n\t✓\tc"
    );
    assert_eq!(relevel("–\ta\n\t✓\tb", &[1], false), "–\ta\n–\tb");
    assert_eq!(relevel("a", &[0], true), "\ta");
    assert_eq!(relevel("a", &[0, 4], false), "a");
    assert_eq!(relevel("\t\t\t\t\t•\ta", &[0], true), "\t\t\t\t\t•\ta");
    assert_eq!(relevel("5.\ta\n6.\tb", &[1], true), "5.\ta\n\ta.\tb");
}

#[test]
fn only_the_tabs_of_lists_are_kept() {
    assert_eq!(clean("a b\nc"), "a b\nc");
    assert_eq!(clean("\t•\ta\tb\r\nc\td\re\u{7}"), "\t•\ta b\nc d\ne ");
    assert_eq!(clean("\t\t\t\t\t\t\t\ta"), "\t\t\t\t\ta");
}

#[test]
fn codes_hang_the_items_as_wide_as_their_marks_need() {
    let around = |text: &str| hung(text, 4.0, 1.0);
    // Two figures and a point, and room after them: two heights.
    assert_eq!(
        around("1.\tone\\P2.\ttwo\\Pthree"),
        "\\pi-8,l8,t8;1.\tone\\P2.\ttwo\\P\\pi0,l0,tz;three"
    );
    assert_eq!(
        around("•\ta\\P\t◦\tb"),
        "\\pi-6,l6,t6;•\ta\\P\\pi-12,l12,t6,12;\t◦\tb"
    );
    assert_eq!(around("a\\P\tb"), "a\\P\\pi-6,l6,t6;\tb");
    assert_eq!(around("a\\\\Pb"), "a\\\\Pb", "an escaped backslash");
    let long = around("LXXXVIII.\ta");
    assert!(!long.starts_with("\\pi-8,"), "{long}");
    assert_eq!(unhung(&long).as_deref(), Some("LXXXVIII.\ta"));
}

#[test]
fn the_codes_of_lists_are_read_and_others_are_not() {
    for text in ["1.\ta\\P\tb\\P\\Pc", "\t•\ta\\Pb \\\\ \\{", "\t\ti)\ta"] {
        assert_eq!(unhung(&hung(text, 2.5, 0.8)).as_deref(), Some(text));
    }
    let read = |text: &str| unhung(text);
    // As AutoCAD writes them, a level in the codes alone.
    let one = "\\pi-12,l12,t12;1.\ta\\P2.\tb";
    assert_eq!(read(one).as_deref(), Some("1.\ta\\P2.\tb"));
    let deep = "\\pxi-3,l3,t3;1.\ta\\P\\pi-3,l6,t6;a.\tb";
    assert_eq!(read(deep).as_deref(), Some("1.\ta\\P\ta.\tb"));
    assert_eq!(read("\\pq*,i0;a").as_deref(), Some("a"));
    for other in [
        "\\pi3,l3;a",
        "\\pi-3,l3,t3;a",
        "\\pi3,l3,t3;1.\ta",
        "\\pi-3,l0,t3;1.\ta",
        "\\pi-3,l3,qc,t3;1.\ta",
        "\\pi-3,l3,r2,t3;1.\ta",
        "\\pi-3,lx,t3;1.\ta",
        "\\pi-3,l3,t3;1.\t{\\H2x;a}",
        "\\pi-3,l3,t3",
    ] {
        assert_eq!(read(other), None, "{other}");
    }
}

#[test]
fn a_backslash_before_a_p_is_not_a_new_paragraph() {
    assert_eq!(paragraphs(r"C:\\Plans\Pb"), [r"C:\\Plans", "b"]);
}
