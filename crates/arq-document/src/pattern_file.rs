//! Hatch pattern files, AutoCAD's `.pat` (ADR 0070 D1, D2): read, with what
//! is wrong in them told line by line, and written.
//!
//! ```text
//! ; a comment
//! *NAME, description
//! ; a comment of this pattern
//! angle, base x, base y, along, across, dash, dash…
//! ```
//!
//! Angles are degrees in the file and radians here (ADR 0010).

use std::collections::HashSet;
use std::fmt::Write as _;

use arq_geometry::{PatternLine, Point2};

/// A hatch pattern of a `.pat` file.
#[derive(Clone, Debug, PartialEq)]
pub struct PatternDefinition {
    /// Its name, as a hatch keeps it.
    pub name: String,
    /// What the file says of it, possibly nothing.
    pub description: String,
    /// The comments between its name and its lines, without the `;`: who
    /// drew it, or what its sizes are. Kept, so that no credit is lost.
    pub comments: Vec<String>,
    /// Its families of lines, at least one.
    pub lines: Vec<PatternLine>,
}

/// What a `.pat` file holds: its patterns, and what is wrong in it. A
/// pattern with something wrong is left out whole, since without a line it
/// would be another pattern.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct PatternFile {
    /// The patterns that could be read, in the file's order.
    pub patterns: Vec<PatternDefinition>,
    /// What could not, in the file's order.
    pub problems: Vec<PatternProblem>,
}

/// Something wrong in a `.pat` file.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PatternProblem {
    /// Its line in the file, from 1.
    pub line: usize,
    /// What it is.
    pub kind: PatternProblemKind,
}

/// The kinds of [`PatternProblem`].
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum PatternProblemKind {
    /// A pattern with no name, or one that a hatch cannot keep.
    Name,
    /// A name an earlier pattern of the file has.
    Repeated,
    /// A pattern with no lines.
    Empty,
    /// A line before any pattern.
    Loose,
    /// A line with fewer than five numbers.
    Short,
    /// A value that is not a number.
    Number,
    /// A line whose next one falls on it.
    Spacing,
}

impl PatternProblemKind {
    /// Its name in the Python API.
    pub fn name(self) -> &'static str {
        match self {
            Self::Name => "name",
            Self::Repeated => "repeated",
            Self::Empty => "empty",
            Self::Loose => "loose",
            Self::Short => "short",
            Self::Number => "number",
            Self::Spacing => "spacing",
        }
    }
}

/// A pattern being read: where it starts, and whether it is still good.
struct Reading {
    at: usize,
    good: bool,
    definition: PatternDefinition,
}

/// Reads the text of a `.pat` file. SOLID, which AutoCAD's own files give as
/// a pattern of lines so close that they fill, is left out: a solid fill is
/// not a pattern.
pub fn parse_pattern_file(contents: &str) -> PatternFile {
    let mut file = PatternFile::default();
    let mut names = HashSet::new();
    let mut reading: Option<Reading> = None;
    for (index, raw) in contents.trim_start_matches('\u{feff}').lines().enumerate() {
        let at = index + 1;
        let trimmed = raw.trim();
        if let Some(header) = trimmed.strip_prefix('*') {
            finish(&mut file, reading.take());
            let (name, description) = header.split_once(',').unwrap_or((header, ""));
            let name = name.trim();
            let mut good = true;
            if name.is_empty() || name.chars().any(|c| c.is_control() || c.is_whitespace()) {
                problem(&mut file, at, PatternProblemKind::Name);
                good = false;
            } else if !names.insert(name.to_uppercase()) {
                problem(&mut file, at, PatternProblemKind::Repeated);
                good = false;
            }
            reading = Some(Reading {
                at,
                good,
                definition: PatternDefinition {
                    name: name.to_owned(),
                    description: description.trim().to_owned(),
                    comments: Vec::new(),
                    lines: Vec::new(),
                },
            });
            continue;
        }
        let values = trimmed.split(';').next().unwrap_or("").trim();
        if values.is_empty() {
            if let (Some(comment), Some(pattern)) = (trimmed.strip_prefix(';'), &mut reading)
                && pattern.definition.lines.is_empty()
                && !comment.trim().is_empty()
            {
                pattern.definition.comments.push(comment.trim().to_owned());
            }
            continue;
        }
        let Some(pattern) = &mut reading else {
            problem(&mut file, at, PatternProblemKind::Loose);
            continue;
        };
        match family(values) {
            Ok(line) => pattern.definition.lines.push(line),
            Err(kind) => {
                pattern.good = false;
                problem(&mut file, at, kind);
            }
        }
    }
    finish(&mut file, reading);
    file
}

fn problem(file: &mut PatternFile, line: usize, kind: PatternProblemKind) {
    file.problems.push(PatternProblem { line, kind });
}

/// Keeps the pattern just read, if it is good.
fn finish(file: &mut PatternFile, reading: Option<Reading>) {
    let Some(reading) = reading.filter(|r| r.good) else {
        return;
    };
    if reading.definition.lines.is_empty() {
        problem(file, reading.at, PatternProblemKind::Empty);
    } else if !reading.definition.name.eq_ignore_ascii_case("SOLID") {
        file.patterns.push(reading.definition);
    }
}

/// A line of numbers: `angle, x, y, along, across, dashes…`. AutoCAD's own
/// files end some of them with a comma.
fn family(values: &str) -> Result<PatternLine, PatternProblemKind> {
    let values = values
        .trim_end_matches(',')
        .split(',')
        .map(|v| v.trim().parse::<f64>().ok())
        .collect::<Option<Vec<f64>>>()
        .ok_or(PatternProblemKind::Number)?;
    let [angle, x, y, along, across, dashes @ ..] = values.as_slice() else {
        return Err(PatternProblemKind::Short);
    };
    if *across == 0.0 {
        return Err(PatternProblemKind::Spacing);
    }
    Point2::new(*x, *y)
        .and_then(|base| {
            PatternLine::new(angle.to_radians(), base, *along, *across, dashes.to_vec())
        })
        .map_err(|_| PatternProblemKind::Number)
}

/// `patterns` as the text of a `.pat` file, as AutoCAD writes its own: one
/// line for each family. What reads it back gives the same patterns, to
/// ten decimals.
pub fn pattern_file_text(patterns: &[PatternDefinition]) -> String {
    let mut text = String::new();
    for (i, pattern) in patterns.iter().enumerate() {
        if i > 0 {
            text.push('\n');
        }
        // A description on two lines would be read as lines of the pattern.
        let description = pattern.description.replace(char::is_control, " ");
        let _ = write!(text, "*{}", pattern.name);
        if !description.is_empty() {
            let _ = write!(text, ", {description}");
        }
        text.push('\n');
        for comment in &pattern.comments {
            let _ = writeln!(text, ";{}", comment.replace(char::is_control, " "));
        }
        for line in &pattern.lines {
            let base = line.base();
            let head = [
                line.angle().to_degrees(),
                base.x(),
                base.y(),
                line.along(),
                line.across(),
            ];
            let values: Vec<String> = head
                .iter()
                .chain(line.dashes())
                .map(|&v| number(v))
                .collect();
            let _ = writeln!(text, "{}", values.join(", "));
        }
    }
    text
}

/// A number with up to ten decimals, and none it does not need.
fn number(value: f64) -> String {
    let text = format!("{value:.10}");
    let text = text.trim_end_matches('0').trim_end_matches('.');
    if text == "-0" {
        "0".to_owned()
    } else {
        text.to_owned()
    }
}

#[cfg(test)]
#[path = "pattern_file_tests.rs"]
mod tests;
