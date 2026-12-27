//! Tests of laying texts out in strokes (a submodule of `text_layout`).

use std::f64::consts::FRAC_PI_2;

use super::*;

/// A left, baseline text at (0, 0), 9 units high (one font unit each).
fn frame(text: &str) -> TextFrame {
    TextFrame {
        lines: vec![text.to_owned()],
        indents: Vec::new(),
        first: (0.0, 0.0),
        second: None,
        height: CAP,
        rotation: 0.0,
        width_factor: 1.0,
        oblique: 0.0,
        h: HAlign::Left,
        v: VAlign::Baseline,
        backward: false,
        upside_down: false,
        normal: PlanNormal::Up,
        wrap: None,
        bold: false,
        underline: false,
        strike: false,
        justified: false,
    }
}

fn bounds(f: &TextFrame) -> Bounds2 {
    layout(f).expect("laid out").bounds
}

fn close(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

#[test]
fn the_font_reads_letters_accents_and_spacing() {
    let font = font();
    assert!(font.glyphs.len() > 200);
    assert!(close(font.glyphs[&'A'].width, 6.0));
    // An accented letter includes its base letter and adds the accent.
    let a = font.glyphs[&'a'].strokes.len();
    assert!(font.glyphs[&'á'].strokes.len() > a);
    assert!(font.glyphs.contains_key(&'ñ') && font.glyphs.contains_key(&'°'));
    assert_eq!((font.letter_spacing, font.word_spacing), (3.0, 6.75));
    let (_, ab) = line_strokes("AB");
    let (_, a_space_b) = line_strokes("A B");
    let width_b = font.glyphs[&'B'].width;
    assert!(close(ab, 6.0 + 3.0 + width_b));
    assert!(close(a_space_b, 6.0 + 3.0 + 6.75 + width_b));
    let (strokes, _) = line_strokes("\u{4e2d}"); // not in the font
    assert!(!strokes.is_empty(), "drawn as the replacement glyph");
}

#[test]
fn arcs_are_flattened_on_their_circle() {
    // 'O' is drawn with arcs: every point lies within its box, many of them.
    let (strokes, width) = line_strokes("O");
    assert!(strokes.len() > 8);
    for (a, b) in strokes {
        for (x, y) in [a, b] {
            assert!((-0.01..=width + 0.01).contains(&x) && (-0.01..=9.01).contains(&y));
        }
    }
}

#[test]
fn justification_places_the_text_around_its_anchor() {
    let width = line_strokes("AH").1;
    let left = bounds(&frame("AH"));
    assert!(close(left.min().x(), 0.0) && close(left.min().y(), 0.0));
    assert!(close(left.max().x(), width) && close(left.max().y(), 9.0));

    let at = |h, v| {
        let mut f = frame("AH");
        f.h = h;
        f.v = v;
        f.second = Some((100.0, 50.0));
        bounds(&f)
    };
    let right = at(HAlign::Right, VAlign::Baseline);
    assert!(close(right.max().x(), 100.0) && close(right.min().y(), 50.0));
    let center = at(HAlign::Center, VAlign::Top);
    assert!(close(center.min().x() + center.max().x(), 200.0));
    assert!(
        close(center.max().y(), 50.0),
        "Top: the cap line on the anchor"
    );
    let middle = at(HAlign::Middle, VAlign::Baseline);
    assert!(close(middle.min().y() + middle.max().y(), 100.0));
    let bottom = at(HAlign::Left, VAlign::Bottom);
    assert!(
        close(bottom.min().y(), 50.0 + DESCENDER),
        "Bottom: below the descenders"
    );
}

#[test]
fn rotation_scale_width_and_oblique() {
    let mut f = frame("AH");
    f.rotation = FRAC_PI_2;
    let up = bounds(&f);
    assert!(
        close(up.max().x(), 0.0) && close(up.min().x(), -9.0),
        "reads upwards"
    );
    let mut f = frame("AH");
    f.height = 18.0;
    f.width_factor = 0.5;
    let narrow = bounds(&f);
    assert!(close(narrow.max().y(), 18.0));
    assert!(close(narrow.max().x(), line_strokes("AH").1));
    let mut f = frame("H");
    f.oblique = std::f64::consts::FRAC_PI_4;
    let slanted = bounds(&f);
    let width = line_strokes("H").1;
    assert!(
        close(slanted.max().x(), width + 9.0),
        "the top leans 9 units right"
    );
}

#[test]
fn aligned_and_fit_fill_the_span_between_their_points() {
    let width = line_strokes("AH").1;
    let mut f = frame("AH");
    f.h = HAlign::Aligned;
    f.second = Some((2.0 * width, 0.0));
    let aligned = bounds(&f);
    assert!(close(aligned.max().x(), 2.0 * width) && close(aligned.max().y(), 18.0));
    f.h = HAlign::Fit;
    let fit = bounds(&f);
    assert!(close(fit.max().x(), 2.0 * width) && close(fit.max().y(), 9.0));
}

#[test]
fn mirrored_ocs_and_generation_flags_mirror_the_letters() {
    let mut f = frame("AH");
    f.normal = PlanNormal::Down;
    let down = bounds(&f);
    assert!(
        close(down.max().x(), 0.0) && down.min().x() < -5.0,
        "drawn to the west"
    );
    let mut f = frame("AH");
    f.backward = true;
    assert_eq!(bounds(&f), down);
    let mut f = frame("AH");
    f.upside_down = true;
    let flipped = bounds(&f);
    assert!(close(flipped.max().y(), 0.0) && close(flipped.min().y(), -9.0));
}

#[test]
fn multiline_text_stacks_its_lines() {
    let mut f = frame("A");
    f.lines = vec!["A".to_owned(), "A".to_owned()];
    f.v = VAlign::Top;
    let two = bounds(&f);
    assert!(
        close(two.max().y(), 0.0),
        "Top: the first cap line on the anchor"
    );
    assert!(close(two.min().y(), -9.0 - LINE_SPACING * 9.0));
}

#[test]
fn mtext_codes_leave_plain_lines() {
    assert_eq!(
        mtext_paragraphs("{\\fArial|b0|i0;Hola}\\Pmundo \\S1^2;\\~\\H2.5x;fin").0,
        ["Hola", "mundo 1/2 fin"]
    );
    assert_eq!(
        mtext_paragraphs("a\\\\b \\{c\\} \\Lsub\\l").0,
        ["a\\b {c} sub"]
    );
}

#[test]
fn texts_that_cannot_be_placed_are_refused() {
    for height in [0.0, -1.0, f64::NAN] {
        let mut f = frame("A");
        f.height = height;
        assert!(layout(&f).is_none());
    }
    let mut f = frame("   ");
    f.first = (4.0, 5.0);
    let empty = layout(&f).unwrap();
    assert!(empty.strokes.is_empty());
    assert!(close(empty.bounds.min().x(), 4.0) && close(empty.bounds.max().y(), 5.0));
}

#[test]
fn a_bulge_of_one_is_a_half_circle_turning_counterclockwise() {
    // From (0, 0) to (2, 0) counterclockwise: below the chord, round (1, 0).
    let mut segments = Vec::new();
    push_stroke(&[(0.0, 0.0, 0.0), (2.0, 0.0, 1.0)], 0.0, &mut segments);
    assert!(segments.len() >= 4);
    for (a, _) in &segments {
        assert!(
            close(((a.0 - 1.0).powi(2) + a.1.powi(2)).sqrt(), 1.0),
            "{a:?}"
        );
    }
    assert!(
        segments.iter().any(|(a, _)| a.1 < -0.9),
        "it passes by (1, -1)"
    );
    assert_eq!(segments.last().unwrap().1, (2.0, 0.0));
}

#[test]
fn a_smaller_bulge_bends_round_a_center_off_the_chord() {
    // Bulge 0.5 from (0, 0) to (2, 0): sagitta 0.5 below the chord, so the
    // center is (1, 0.75) and the radius 1.25.
    let mut segments = Vec::new();
    push_stroke(&[(0.0, 0.0, 0.0), (2.0, 0.0, 0.5)], 0.0, &mut segments);
    for (a, b) in &segments {
        for q in [a, b] {
            assert!(
                close(((q.0 - 1.0).powi(2) + (q.1 - 0.75).powi(2)).sqrt(), 1.25),
                "{q:?}"
            );
        }
    }
    let lowest = segments.iter().map(|(a, _)| a.1).fold(f64::MAX, f64::min);
    assert!(lowest < -0.45, "it bends down to (1, -0.5): {lowest}");
}

#[test]
fn paragraphs_wrap_at_spaces_to_the_width() {
    let word = line_strokes("AAA").1;
    let two = line_strokes("AAA AAA").1;
    assert_eq!(wrap_line("AAA AAA AAA", two), ["AAA AAA", "AAA"]);
    assert_eq!(wrap_line("AAA AAA", word), ["AAA", "AAA"]);
    assert_eq!(
        wrap_line("AAAAAAAAAA B", word),
        ["AAAAAAAAAA", "B"],
        "a long word stays whole"
    );
    assert_eq!(
        wrap_line("", word),
        [""],
        "an empty paragraph is an empty line"
    );

    let mut f = frame("AAA AAA AAA");
    f.v = VAlign::Top;
    let single = bounds(&f);
    f.wrap = Some(two);
    let wrapped = bounds(&f);
    assert!(
        close(single.min().y(), -9.0) && wrapped.min().y() < -9.0,
        "more lines"
    );
    assert!(wrapped.max().x() <= two + 1e-6);
}

#[test]
fn the_wrapping_width_is_in_drawing_units_whatever_the_height() {
    // Twice the height: the same words need twice the width per line.
    let two = line_strokes("AAA AAA").1;
    let mut f = frame("AAA AAA AAA");
    f.height = 2.0 * CAP;
    f.v = VAlign::Top;
    f.wrap = Some(2.0 * two);
    let wrapped = bounds(&f);
    assert!(
        close(wrapped.max().x(), 2.0 * two),
        "two words on the first line"
    );
    assert!(wrapped.min().y() < -2.0 * CAP, "the third word below");
}

#[test]
fn justified_lines_fill_the_width_but_the_last_of_each_paragraph() {
    let room = line_strokes("AAA AAA").1 + 4.0;
    let mut f = frame("AAA AAA A A");
    f.lines.push("A AAA".to_owned());
    f.v = VAlign::Top;
    f.wrap = Some(room);
    let rows = |f: &TextFrame| -> Vec<[f64; 2]> {
        let mut rows = std::collections::BTreeMap::new();
        for stroke in layout(f).unwrap().strokes {
            for (x, y) in [stroke.0, stroke.1].map(|p| (p.x(), p.y())) {
                // The row, by its middle; each is 9 high and 15 apart.
                let row = rows.entry((-y / 15.0).floor() as i32).or_insert([x, x]);
                *row = [row[0].min(x), row[1].max(x)];
            }
        }
        rows.into_values().collect()
    };
    let plain = rows(&f);
    f.justified = true;
    let full = rows(&f);
    assert_eq!((plain.len(), full.len()), (3, 3));
    assert!(close(plain[0][1], room - 4.0) && close(full[0][1], room));
    assert_eq!(plain[1..], full[1..], "the last ones as they were");
    // Whatever side it is on, all begin at the left of the same width.
    f.h = HAlign::Right;
    let right = rows(&f);
    assert!(close(right[0][0], full[0][0] - room) && close(right[2][0], full[2][0] - room));
    // With no width there is nothing to fill.
    f.wrap = None;
    let free = rows(&f);
    f.justified = false;
    assert_eq!(rows(&f), free);
}

#[test]
fn a_line_is_cut_where_its_letters_go_out() {
    let cut = |from, to| cut_line("AB CD", CAP, 1.0, [from, to]);
    let whole = line_strokes("AB CD").1;
    assert_eq!(cut(0.0, whole), ("AB CD".to_owned(), 0.0));
    assert_eq!(cut(0.0, whole - 0.1).0, "AB C");
    assert_eq!(cut(0.0, line_strokes("AB").1).0, "AB");
    let (rest, begins) = cut(0.1, whole);
    assert_eq!((rest.as_str(), begins), ("B CD", 9.0));
    assert_eq!(cut(0.0, 0.1), ("A".to_owned(), 0.0), "a letter at least");
    // Twice as high and half as wide: the same width.
    let same = cut_line("AB CD", 2.0 * CAP, 0.5, [0.1, whole]);
    assert_eq!(same, ("B CD".to_owned(), 9.0));
}

/// Where the line at `at` from the top begins and ends, for a text whose
/// first line is on the axis.
fn line_of(f: &TextFrame, at: usize) -> (f64, f64) {
    let low = -(at as f64) * LINE_SPACING * CAP;
    let xs: Vec<f64> = layout(f)
        .unwrap()
        .strokes
        .iter()
        .flat_map(|(a, b)| [a, b])
        .filter(|p| (low - 3.0..low + CAP + 3.0).contains(&p.y()))
        .map(|p| p.x())
        .collect();
    let least = xs.iter().copied().fold(f64::MAX, f64::min);
    (least, xs.iter().copied().fold(f64::MIN, f64::max))
}

/// MTEXT `value` as it is drawn.
fn mtext(value: &str, wrap: Option<f64>) -> TextFrame {
    let (lines, indents) = mtext_paragraphs(value);
    TextFrame {
        lines,
        indents,
        wrap,
        ..frame("")
    }
}

#[test]
fn the_marks_of_lists_are_in_the_font() {
    for mark in "•◦▪–✓".chars() {
        assert!(font().glyphs.contains_key(&mark), "{mark}");
    }
}

#[test]
fn paragraph_codes_hang_an_item_from_its_mark() {
    // H is 5 wide; a word of four, 29.
    let item = "\\pi-20,l20,t20;H\tHHHH HHHH\\PH\tH\\P\\pi0,l0,tz;H";
    let f = mtext(item, Some(60.0));
    assert_eq!(line_of(&f, 0), (0.0, 49.0), "mark, and the first word");
    assert_eq!(line_of(&f, 1), (20.0, 49.0), "under it");
    assert_eq!(line_of(&f, 2), (0.0, 25.0), "the codes go on");
    assert_eq!(line_of(&f, 3), (0.0, 5.0), "until they say other thing");
    assert_eq!(mtext_lines(item, CAP, 1.0, 60.0), 4);
    let (lines, indents) = mtext_paragraphs("H\\P\\pi5,l0;H\\PH");
    assert_eq!((lines.len(), indents.len()), (3, 3));
    assert_eq!(indents[0], Indents::default());
    assert_eq!(indents[2], indents[1]);
    assert_eq!(mtext_lines(item, CAP, 1.0, 100.0), 3);
    let words = line_strokes("HHHH HHHH").1;
    assert!(close(mtext_width(item, CAP, 1.0), 20.0 + words));
    // Wider letters stay where the codes say.
    let wide = TextFrame {
        width_factor: 2.0,
        ..f.clone()
    };
    assert_eq!(line_of(&wide, 0).0, 0.0);
    assert_eq!(line_of(&wide, 1).0, 20.0);
    assert!(close(mtext_width(item, CAP, 2.0), 20.0 + 2.0 * words));
    // Underlined, only what it says is.
    let under = TextFrame {
        underline: true,
        ..mtext("\\pi5,l10;H", None)
    };
    assert_eq!(line_of(&under, 0), (15.0, 20.0));
    // Struck through, at half its capitals.
    let last = |underline, strike| {
        let laid = layout(&TextFrame {
            underline,
            strike,
            ..mtext("H", None)
        })
        .unwrap();
        (laid.strokes.len(), laid.strokes.last().unwrap().0.y())
    };
    let (through, below) = (last(true, true), last(true, false));
    assert_eq!(through.0, below.0 + 1);
    assert!(close(through.1 - below.1, CAP / 2.0 - UNDER));
    // Justified, only what is after its last tab spreads.
    let full = TextFrame {
        justified: true,
        ..mtext("\\pi-20,l20,t20;H\tH H HHHH", Some(60.0))
    };
    assert_eq!(line_of(&full, 0), (0.0, 60.0));
    assert_eq!(line_of(&full, 1), (20.0, 49.0));
}

#[test]
fn a_text_struck_through_in_a_drawing_has_one_more_stroke() {
    let strokes = |value: &str| {
        let mut text = acadrust::entities::MText {
            value: value.to_owned(),
            ..Default::default()
        };
        text.height = 9.0;
        let text = acadrust::EntityType::MText(Box::new(text));
        crate::translate::text_layout(&text).unwrap().strokes.len()
    };
    assert_eq!(strokes("{\\KH}"), strokes("H") + 1);
    assert_eq!(strokes("{\\L\\KH}"), strokes("H") + 2);
}

#[test]
fn a_tab_goes_to_its_stop_or_to_the_next_of_its_own() {
    let ends = |value: &str| line_of(&mtext(value, None), 0).1;
    assert!(close(ends("H\tH"), 36.0 + 5.0), "every four heights");
    assert!(close(ends("H\t\tH"), 72.0 + 5.0));
    assert!(close(ends("\\pt10,25;H\tH\tH"), 30.0));
    assert!(close(ends("\\pt25,10;H\tH"), 15.0), "in any order");
    assert!(close(ends("\\pt10;H\tH\tH"), 41.0), "past the last one");
    assert!(close(ends("\\pt10;\\ptz;H\tH"), 41.0));
    assert!(close(ends("\\pi-15,l15;H\tH"), 20.0), "where it hangs");
    assert!(close(ends("\\pi-15,l15;\\pi*,l*;H\tH"), 41.0));
    // One after a paragraph with no codes is its own.
    assert_eq!(line_of(&mtext("H\\P\\pl9;H", None), 0).0, 0.0);
    assert_eq!(line_of(&mtext("H\\P\\pl9;H", None), 1).0, 9.0);
}
