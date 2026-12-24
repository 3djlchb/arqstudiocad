use super::*;
use PatternProblemKind as Kind;

fn problems(text: &str) -> Vec<(usize, Kind)> {
    parse_pattern_file(text)
        .problems
        .iter()
        .map(|p| (p.line, p.kind))
        .collect()
}

#[test]
fn a_file_is_read_with_its_comments_and_loose_spaces() {
    let file = parse_pattern_file(
        "\u{feff}; ours\r\n*ONE, First one, plain\r\n45, 0,0, 0,3.175 ; whole\r\n\r\n\
         *TWO\r\n 0, 1,-.5, 2,4, 3,-1,0,-1,\r\n90,0,0,0,1\r\n",
    );
    assert_eq!(file.problems, []);
    let [one, two] = &file.patterns[..] else {
        panic!("{file:?}")
    };
    assert_eq!((&*one.name, &*one.description), ("ONE", "First one, plain"));
    assert_eq!(one.lines[0].angle(), 45f64.to_radians());
    assert_eq!(one.lines[0].across(), 3.175);
    assert!(one.lines[0].dashes().is_empty());
    assert_eq!((&*two.name, &*two.description), ("TWO", ""));
    assert_eq!(two.lines.len(), 2);
    let line = &two.lines[0];
    assert_eq!((line.base().x(), line.base().y()), (1.0, -0.5));
    assert_eq!((line.along(), line.across()), (2.0, 4.0));
    assert_eq!(line.dashes(), [3.0, -1.0, 0.0, -1.0]);
}

#[test]
fn what_is_wrong_is_told_and_its_pattern_left_out() {
    let text = "0,0,0,0,1\n*,none\n0,0,0,0,1\n*A\n0,0,0,0\n0,0,x,0,1\n0,0,0,1,0\n\
                *B\n*GOOD\n0,0,0,0,1\n*good\n0,0,0,0,1\n*TWO WORDS\n0,0,0,0,1\n*C\n0,0,0,0,1,inf\n*D";
    assert_eq!(
        problems(text),
        [
            (1, Kind::Loose),
            (2, Kind::Name),
            (5, Kind::Short),
            (6, Kind::Number),
            (7, Kind::Spacing),
            (8, Kind::Empty),
            (11, Kind::Repeated),
            (13, Kind::Name),
            (16, Kind::Number),
            (17, Kind::Empty),
        ]
    );
    let names: Vec<_> = parse_pattern_file(text)
        .patterns
        .into_iter()
        .map(|p| p.name)
        .collect();
    assert_eq!(names, ["GOOD"]);
}

#[test]
fn the_comments_of_a_pattern_stay_with_it() {
    let text = "*ONE, First\n;By Somebody\n;%TYPE=MODEL\n0, 0, 0, 0, 1\n\n*TWO\n0, 0, 0, 0, 2\n";
    let read = parse_pattern_file(text).patterns;
    assert_eq!(read[0].comments, ["By Somebody", "%TYPE=MODEL"]);
    assert_eq!(pattern_file_text(&read), text);
    // Those of the file, of a line and of what comes next are not its own.
    let read = parse_pattern_file(
        "; file\n*A\n;\n ; mine \n0,0,0,0,1 ; whole\n; --- next group\n*B\n0,0,0,0,1\n",
    );
    assert_eq!(read.patterns[0].comments, ["mine"]);
    assert!(read.patterns[1].comments.is_empty());
}

#[test]
fn solid_is_not_a_pattern() {
    let file = parse_pattern_file("*Solid, Solid fill\n45,0,0,0,.125\n*A\n0,0,0,0,1\n");
    assert_eq!(file.problems, []);
    assert_eq!(file.patterns.len(), 1);
    assert_eq!(file.patterns[0].name, "A");
}

#[test]
fn what_is_written_reads_back_the_same() {
    let text = "*ONE, First\n45, 0, 0, 0, 3.175\n100.4514, 0.5, -2, 1.25, -0.0625, 3, -1, 0, -1\n\n\
                *TWO\n0, 0, 0, 0, 1\n";
    let read = parse_pattern_file(text).patterns;
    assert_eq!(pattern_file_text(&read), text);
    assert_eq!(pattern_file_text(&[]), "");
}

#[test]
fn a_number_is_written_plainly() {
    let read = parse_pattern_file("*A\n-0,1e-12,-1e-12,2.50,100\n").patterns;
    assert_eq!(pattern_file_text(&read), "*A\n0, 0, 0, 2.5, 100\n");
}

#[test]
fn a_description_stays_on_its_line() {
    let mut read = parse_pattern_file("*A\n0,0,0,0,1\n").patterns;
    read[0].description = "one\n*two".to_owned();
    assert_eq!(pattern_file_text(&read), "*A, one *two\n0, 0, 0, 0, 1\n");
}
