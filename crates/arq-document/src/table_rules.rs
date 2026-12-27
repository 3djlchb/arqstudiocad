//! The rules that give a table's cells a format by what they hold (ADR 0069
//! D13): what each asks and gives, how a table keeps them, and how they follow
//! its rows and columns. What they give is worked out in [`given`], and drawn
//! with the table's block; the cells' own format stays as it is.
//!
//! [`given`]: crate::table_rules_given::given

use acadrust::objects::ObjectType;
use acadrust::{CadDocument, Handle};

use crate::block_data::{read_pairs, write_pairs};
use crate::cell_text::{NumberFormat, NumberKind};
use crate::document::Document;
use crate::entity::EntityId;
use crate::error::DocumentResult;
use crate::formula::{Formula, MOST_LETTERS, Place, after_equals};
use crate::table_edit::{CellBox, refused};
use crate::table_formulas::{Way, followed};
use crate::translate::handle;

/// The record of a table with its rules.
const RULES_KEY: &str = "ARQSTUDIOCAD_TABLERULES";
/// The most rules of a table, and the most boxes of cells of a rule.
const MOST_RULES: usize = 256;
/// The most cells asked for by their place in order.
const MOST_ASKED: u32 = 1000;

/// An enum each of whose values has a stable name.
macro_rules! named {
    ($(#[$meta:meta])* $name:ident { $($(#[$doc:meta])* $value:ident = $text:literal,)* }) => {
        $(#[$meta])*
        #[derive(Clone, Copy, Debug, PartialEq, Eq)]
        pub enum $name { $($(#[$doc])* $value,)* }

        impl $name {
            /// All of them.
            pub const ALL: &'static [Self] = &[$(Self::$value,)*];

            /// Its stable name.
            pub fn name(self) -> &'static str {
                match self { $(Self::$value => $text,)* }
            }

            fn named(name: &str) -> Option<Self> {
                Self::ALL.iter().copied().find(|each| each.name() == name)
            }
        }
    };
}

named!(
    /// How a cell's value is to compare with those of a rule.
    Comparison {
        /// Greater.
        Above = "above",
        /// Less.
        Below = "below",
        /// From one to the other.
        Between = "between",
        /// Out of there.
        Outside = "outside",
        /// The same.
        Equal = "equal",
        /// Another.
        Other = "other",
        /// Greater, or the same.
        Least = "least",
        /// Less, or the same.
        Most = "most",
    }
);

named!(
    /// Where a cell is to have a text.
    TextTest {
        /// Anywhere.
        Has = "has",
        /// Nowhere.
        Not = "not",
        /// First.
        Begins = "begins",
        /// Last.
        Ends = "ends",
    }
);

named!(
    /// When a cell's date is to be.
    Period {
        /// The day before today.
        Yesterday = "yesterday",
        /// Today.
        Today = "today",
        /// The day after.
        Tomorrow = "tomorrow",
        /// Today or one of the six days before.
        LastDays = "last 7 days",
        /// The week before this one; they begin on Monday.
        LastWeek = "last week",
        /// This week.
        ThisWeek = "this week",
        /// The next one.
        NextWeek = "next week",
        /// The month before this one.
        LastMonth = "last month",
        /// This month.
        ThisMonth = "this month",
        /// The next one.
        NextMonth = "next month",
    }
);

named!(
    /// How a number is to compare with the average.
    AverageTest {
        /// Greater.
        Above = "above",
        /// Less.
        Below = "below",
        /// Greater, or the same.
        Least = "least",
        /// Less, or the same.
        Most = "most",
        /// More than a standard deviation greater.
        OneAbove = "1 above",
        /// More than a standard deviation less.
        OneBelow = "1 below",
        /// More than two standard deviations greater.
        TwoAbove = "2 above",
        /// More than two standard deviations less.
        TwoBelow = "2 below",
    }
);

named!(
    /// What the limit of a bar, a scale or an icon is.
    LimitKind {
        /// The least number or the greatest one, or 0 beyond them.
        Automatic = "automatic",
        /// The least number.
        Least = "least",
        /// The greatest one.
        Greatest = "greatest",
        /// A number, or what a formula gives.
        Number = "number",
        /// So many hundredths of the way from the least to the greatest.
        Percent = "percent",
        /// The number so many hundredths of the others are under.
        Percentile = "percentile",
    }
);

named!(
    /// Some icons, one for each part of the values.
    IconSet {
        /// Three arrows.
        Arrows3 = "3 arrows",
        /// Three traffic lights.
        Lights = "3 lights",
        /// A tick, an exclamation mark and a cross.
        Symbols = "3 symbols",
        /// Three flags.
        Flags = "3 flags",
        /// Four arrows.
        Arrows4 = "4 arrows",
        /// Five arrows.
        Arrows5 = "5 arrows",
        /// Five charts, from full to empty.
        Ratings = "5 ratings",
    }
);

impl IconSet {
    /// How many icons it has.
    pub fn count(self) -> usize {
        match self {
            Self::Arrows3 | Self::Lights | Self::Symbols | Self::Flags => 3,
            Self::Arrows4 => 4,
            Self::Arrows5 | Self::Ratings => 5,
        }
    }
}

/// A limit of a bar, a scale or an icon.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct RuleLimit {
    /// What it is.
    pub kind: LimitKind,
    /// The number, or the formula that gives it with its `=`; empty when the
    /// kind says all.
    pub value: String,
}

/// What a rule asks, or how it shows the values.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum RuleTest {
    /// A bar in each cell, as long as its number.
    Bar {
        /// Its color.
        color: [u8; 3],
        /// Whether it is all of that color, or it fades.
        solid: bool,
        /// Whether the numbers are not shown.
        only: bool,
        /// The least number and the greatest one of the bars.
        limits: [RuleLimit; 2],
    },
    /// A fill for each number, between those of two or three limits.
    Scale(Vec<(RuleLimit, [u8; 3])>),
    /// An icon for each number.
    Icons {
        /// Which ones.
        set: IconSet,
        /// Whether the least numbers have the first ones.
        reversed: bool,
        /// Whether the numbers are not shown.
        only: bool,
        /// From where up each icon is, but the last one.
        limits: Vec<RuleLimit>,
    },
    /// How a cell's value compares with one or two: typed, or a formula with
    /// its `=`.
    Value(Comparison, String, String),
    /// Whether it has a text.
    Text(TextTest, String),
    /// When its date is.
    Date(Period),
    /// It says nothing.
    Blank,
    /// It says something.
    Filled,
    /// Its formula gives an error.
    Error,
    /// It has none.
    Sound,
    /// It has one of the greatest numbers, or of the least ones.
    Top {
        /// Whether the least ones.
        low: bool,
        /// How many.
        count: u32,
        /// Whether those are hundredths of them all.
        percent: bool,
    },
    /// How its number compares with the average.
    Average(AverageTest),
    /// Others say the same; or with true, none does.
    Repeated(bool),
    /// A formula, with its `=`, written for the first cell.
    Formula(String),
}

/// The format a rule gives; what is None, or false, stays.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct RuleFormat {
    /// The color of the text.
    pub text: Option<[u8; 3]>,
    /// The fill.
    pub fill: Option<[u8; 3]>,
    /// The color of a line round the cell.
    pub outline: Option<[u8; 3]>,
    /// With thick letters.
    pub bold: bool,
    /// With letters that lean.
    pub italic: bool,
    /// With a line under them.
    pub underline: bool,
    /// With a line through them.
    pub strike: bool,
    /// How numbers are shown.
    pub number: Option<NumberFormat>,
}

/// A rule of a table.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CellRule {
    /// The cells it looks at, one box at least. Its formulas are written for
    /// the first cell of the first box.
    pub cells: Vec<CellBox>,
    /// Whether the rules after it do not look at the cells it holds for.
    pub stop: bool,
    /// What it asks.
    pub test: RuleTest,
    /// What it gives; bars, scales and icons give their own.
    pub format: RuleFormat,
}

/// Why a rule cannot be made.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RuleProblem {
    /// Its cells are not of the table.
    Cells,
    /// A value to compare with is missing.
    Value,
    /// It has no formula.
    NoFormula,
    /// A formula is none, or numbers its row or names blocks.
    Formula,
    /// So many cells cannot be asked for.
    Count,
    /// So many hundredths cannot.
    Percent,
    /// A limit has no number.
    Limit,
    /// It gives no format.
    Format,
}

impl RuleProblem {
    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Cells => "cells",
            Self::Value => "value",
            Self::NoFormula => "no formula",
            Self::Formula => "formula",
            Self::Count => "count",
            Self::Percent => "percent",
            Self::Limit => "limit",
            Self::Format => "format",
        }
    }
}

/// A change to the rules of a table.
#[derive(Clone, Debug, PartialEq)]
pub enum RuleChange {
    /// These, in this order, and no others.
    Set(Vec<CellRule>),
    /// One more before the others; with true, in the place of those of its
    /// kind on the same cells.
    Add(CellRule, bool),
    /// Those cells have none; with None, no cell has.
    Clear(Option<CellBox>),
}

/// The boxes of cells `text` names, as `C3:C8; E3`; None when it names none.
fn read_cells(text: &str) -> Option<Vec<CellBox>> {
    let plain: String = text
        .chars()
        .filter(|c| !c.is_whitespace() && *c != '=')
        .collect();
    let boxes: Option<Vec<CellBox>> = plain
        .split([';', ','])
        .filter(|part| !part.is_empty())
        .map(|part| {
            let (from, to) = part.split_once(':').unwrap_or((part, part));
            let (a, b) = (Place::read(from)?, Place::read(to)?);
            Some([
                a.row.min(b.row),
                a.column.min(b.column),
                a.row.max(b.row),
                a.column.max(b.column),
            ])
        })
        .collect();
    boxes.filter(|boxes| !boxes.is_empty())
}

/// `boxes` as [`read_cells`] reads them.
fn cells_said(boxes: &[CellBox]) -> String {
    let said = |[top, left, bottom, right]: &CellBox| {
        let (first, last) = (Place::new(*top, *left), Place::new(*bottom, *right));
        if first == last {
            first.to_string()
        } else {
            format!("{first}:{last}")
        }
    };
    boxes.iter().map(said).collect::<Vec<_>>().join(";")
}

fn color_said([r, g, b]: [u8; 3]) -> String {
    format!("#{r:02X}{g:02X}{b:02X}")
}

fn read_color(text: &str) -> Option<[u8; 3]> {
    let hex = text.strip_prefix('#').filter(|h| h.len() == 6)?;
    let [_, r, g, b] = u32::from_str_radix(hex, 16).ok()?.to_be_bytes();
    Some([r, g, b])
}

fn limit_said(limit: &RuleLimit) -> String {
    format!("{} {}", limit.kind.name(), limit.value)
}

fn read_limit(text: &str) -> Option<RuleLimit> {
    let (kind, value) = text.split_once(' ').unwrap_or((text, ""));
    Some(RuleLimit {
        kind: LimitKind::named(kind)?,
        value: value.to_owned(),
    })
}

/// Whether boxes `a` and `b` share a cell.
fn share(a: CellBox, b: CellBox) -> bool {
    a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1]
}

/// `boxes` with those that make one together as one.
fn gathered(mut boxes: Vec<CellBox>) -> Vec<CellBox> {
    // Whether they have the same columns, or rows, and none between them.
    let along = |a: CellBox, b: CellBox, low: usize| {
        let (high, across) = (low + 2, 1 - low);
        (a[across], a[across + 2]) == (b[across], b[across + 2])
            && a[low] <= b[high] + 1
            && b[low] <= a[high] + 1
    };
    let mut at = 0;
    while at < boxes.len() {
        let own = boxes[at];
        let same = |other: &CellBox| along(own, *other, 0) || along(own, *other, 1);
        let Some(found) = boxes[at + 1..].iter().position(same) else {
            at += 1;
            continue;
        };
        let other = boxes.remove(at + 1 + found);
        boxes[at] = [
            own[0].min(other[0]),
            own[1].min(other[1]),
            own[2].max(other[2]),
            own[3].max(other[3]),
        ];
        at = 0;
    }
    boxes
}

/// What `a` has out of `b`, in up to four boxes.
fn without(a: CellBox, b: CellBox) -> Vec<CellBox> {
    if !share(a, b) {
        return vec![a];
    }
    let [top, left, bottom, right] = a;
    let (first, last) = (top.max(b[0]), bottom.min(b[2]));
    let mut left_over = Vec::new();
    if top < b[0] {
        left_over.push([top, left, b[0] - 1, right]);
    }
    if left < b[1] {
        left_over.push([first, left, last, b[1] - 1]);
    }
    if right > b[3] {
        left_over.push([first, b[3] + 1, last, right]);
    }
    if bottom > b[2] {
        left_over.push([b[2] + 1, left, bottom, right]);
    }
    left_over
}

impl CellRule {
    /// Its pairs of a name and a value, which say all of it: the first one,
    /// `rule`, its kind.
    pub fn pairs(&self) -> Vec<(String, String)> {
        let mut pairs: Vec<(String, String)> = Vec::new();
        let mut say = |name: &str, value: String| pairs.push((name.to_owned(), value));
        let yes = |on: bool| if on { "1" } else { "0" }.to_owned();
        say("rule", self.kind().to_owned());
        say("cells", cells_said(&self.cells));
        if self.stop {
            say("stop", yes(true));
        }
        match &self.test {
            RuleTest::Bar {
                color,
                solid,
                only,
                limits,
            } => {
                say("color", color_said(*color));
                say("solid", yes(*solid));
                say("only", yes(*only));
                limits
                    .iter()
                    .for_each(|limit| say("limit", limit_said(limit)));
            }
            RuleTest::Scale(points) => {
                for (limit, color) in points {
                    say("limit", limit_said(limit));
                    say("color", color_said(*color));
                }
            }
            RuleTest::Icons {
                set,
                reversed,
                only,
                limits,
            } => {
                say("set", set.name().to_owned());
                say("reversed", yes(*reversed));
                say("only", yes(*only));
                limits
                    .iter()
                    .for_each(|limit| say("limit", limit_said(limit)));
            }
            RuleTest::Value(how, a, b) => {
                say("is", how.name().to_owned());
                say("value", a.clone());
                if matches!(how, Comparison::Between | Comparison::Outside) {
                    say("value", b.clone());
                }
            }
            RuleTest::Text(how, text) => {
                say("is", how.name().to_owned());
                say("value", text.clone());
            }
            RuleTest::Date(period) => say("is", period.name().to_owned()),
            RuleTest::Top {
                low,
                count,
                percent,
            } => {
                say("low", yes(*low));
                say("count", count.to_string());
                say("percent", yes(*percent));
            }
            RuleTest::Average(how) => say("is", how.name().to_owned()),
            RuleTest::Repeated(unique) => say("unique", yes(*unique)),
            RuleTest::Formula(formula) => say("value", formula.clone()),
            RuleTest::Blank | RuleTest::Filled | RuleTest::Error | RuleTest::Sound => {}
        }
        let format = &self.format;
        for (name, color) in [
            ("text", format.text),
            ("fill", format.fill),
            ("outline", format.outline),
        ] {
            if let Some(color) = color {
                say(name, color_said(color));
            }
        }
        for (name, on) in [
            ("bold", format.bold),
            ("italic", format.italic),
            ("underline", format.underline),
            ("strike", format.strike),
        ] {
            if on {
                say(name, yes(true));
            }
        }
        if let Some(number) = &format.number {
            say("number", number.picture());
            say("counts", number.kind.name().to_owned());
        }
        pairs
    }

    /// The rule `pairs` say, as [`pairs`](Self::pairs) writes one; None when
    /// they say none.
    pub fn read(pairs: &[(String, String)]) -> Option<Self> {
        let all = |name: &'static str| {
            let own = pairs.iter().filter(move |(own, _)| own == name);
            own.map(|(_, value)| value.as_str())
        };
        let said = |name: &'static str| all(name).next();
        let on = |name: &'static str| said(name) == Some("1");
        let color = |name: &'static str| said(name).and_then(read_color);
        let limits = || all("limit").map(read_limit).collect::<Option<Vec<_>>>();
        let test = match said("rule")? {
            "bar" => RuleTest::Bar {
                color: color("color")?,
                solid: on("solid"),
                only: on("only"),
                limits: limits()?.try_into().ok()?,
            },
            "scale" => {
                let colors: Option<Vec<[u8; 3]>> = all("color").map(read_color).collect();
                let (limits, colors) = (limits()?, colors?);
                if limits.len() != colors.len() || !(2..=3).contains(&limits.len()) {
                    return None;
                }
                RuleTest::Scale(limits.into_iter().zip(colors).collect())
            }
            "icons" => {
                let set = IconSet::named(said("set")?)?;
                RuleTest::Icons {
                    set,
                    reversed: on("reversed"),
                    only: on("only"),
                    limits: limits().filter(|limits| limits.len() + 1 == set.count())?,
                }
            }
            "value" => {
                let mut values = all("value").map(str::to_owned);
                RuleTest::Value(
                    Comparison::named(said("is")?)?,
                    values.next().unwrap_or_default(),
                    values.next().unwrap_or_default(),
                )
            }
            "text" => RuleTest::Text(
                TextTest::named(said("is")?)?,
                said("value").unwrap_or_default().to_owned(),
            ),
            "date" => RuleTest::Date(Period::named(said("is")?)?),
            "blank" => RuleTest::Blank,
            "filled" => RuleTest::Filled,
            "error" => RuleTest::Error,
            "sound" => RuleTest::Sound,
            "top" => RuleTest::Top {
                low: on("low"),
                // One that is no number is none that can be asked for.
                count: said("count")?.trim().parse().unwrap_or(0),
                percent: on("percent"),
            },
            "average" => RuleTest::Average(AverageTest::named(said("is")?)?),
            "repeated" => RuleTest::Repeated(on("unique")),
            "formula" => RuleTest::Formula(said("value").unwrap_or_default().to_owned()),
            _ => return None,
        };
        let number = || {
            let mut kinds = NumberKind::ALL.into_iter();
            let kind = kinds.find(|kind| Some(kind.name()) == said("counts"))?;
            NumberFormat::read(said("number")?, kind.unit())
        };
        Some(Self {
            // With none, it is of no cell of any table.
            cells: read_cells(said("cells")?).unwrap_or_default(),
            stop: on("stop"),
            test,
            format: RuleFormat {
                text: color("text"),
                fill: color("fill"),
                outline: color("outline"),
                bold: on("bold"),
                italic: on("italic"),
                underline: on("underline"),
                strike: on("strike"),
                number: number(),
            },
        })
    }

    /// The name of what it asks.
    pub fn kind(&self) -> &'static str {
        match self.test {
            RuleTest::Bar { .. } => "bar",
            RuleTest::Scale(_) => "scale",
            RuleTest::Icons { .. } => "icons",
            RuleTest::Value(..) => "value",
            RuleTest::Text(..) => "text",
            RuleTest::Date(_) => "date",
            RuleTest::Blank => "blank",
            RuleTest::Filled => "filled",
            RuleTest::Error => "error",
            RuleTest::Sound => "sound",
            RuleTest::Top { .. } => "top",
            RuleTest::Average(_) => "average",
            RuleTest::Repeated(_) => "repeated",
            RuleTest::Formula(_) => "formula",
        }
    }

    /// Whether it shows the values and gives no format.
    fn is_of_values(&self) -> bool {
        matches!(
            self.test,
            RuleTest::Bar { .. } | RuleTest::Scale(_) | RuleTest::Icons { .. }
        )
    }

    /// The first cell of its first box, which its formulas are written for.
    pub(crate) fn first(&self) -> (usize, usize) {
        self.cells
            .first()
            .map_or((0, 0), |[top, left, ..]| (*top, *left))
    }

    /// Whether some cell of `cells` is one of its own.
    pub(crate) fn touches(&self, cells: CellBox) -> bool {
        self.cells.iter().any(|own| share(*own, cells))
    }

    /// What it compares with and what its limits are.
    fn written(&mut self) -> Vec<&mut String> {
        match &mut self.test {
            RuleTest::Value(_, a, b) => vec![a, b],
            RuleTest::Text(_, a) | RuleTest::Formula(a) => vec![a],
            RuleTest::Bar { limits, .. } => limits.iter_mut().map(|l| &mut l.value).collect(),
            RuleTest::Icons { limits, .. } => limits.iter_mut().map(|l| &mut l.value).collect(),
            RuleTest::Scale(points) => points.iter_mut().map(|(l, _)| &mut l.value).collect(),
            _ => Vec::new(),
        }
    }

    /// Changes each of its formulas as `to` says.
    fn change(&mut self, to: impl Fn(&Formula) -> Formula) {
        for text in self.written() {
            if let Some(formula) = after_equals(text).and_then(Formula::read) {
                *text = format!("={}", to(&formula).text());
            }
        }
    }

    /// Makes its formulas, written for the cell at `from`, be for the one at
    /// `to`.
    pub(crate) fn rebase(&mut self, from: (usize, usize), to: (usize, usize)) {
        let by = |from: usize, to: usize| to as isize - from as isize;
        let (rows, columns) = (by(from.0, to.0), by(from.1, to.1));
        // The limits are the same for every cell.
        if (rows, columns) == (0, 0) || self.is_of_values() {
            return;
        }
        let moved = |place: Place| place.shifted(rows, columns);
        self.change(|formula| formula.moved(moved, |a, b| Some((moved(a)?, moved(b)?))));
    }

    /// Takes the cells of `cells` from it; whether it has any left.
    pub(crate) fn leave(&mut self, cells: CellBox) -> bool {
        let first = self.first();
        self.cells = self
            .cells
            .iter()
            .flat_map(|own| without(*own, cells))
            .collect();
        if !self.cells.is_empty() {
            self.rebase(first, self.first());
        }
        !self.cells.is_empty()
    }

    /// Its formulas as they are kept: with their functions as they are
    /// written, whatever the user's language.
    fn tidy(&mut self) {
        if let RuleTest::Formula(formula) = &mut self.test
            && !formula.trim().is_empty()
            && after_equals(formula).is_none()
        {
            *formula = format!("={}", formula.trim());
        }
        self.change(Formula::clone);
    }

    /// Why a table of so many `rows` and `columns` cannot have it.
    pub fn problem(&self, rows: usize, columns: usize) -> Option<RuleProblem> {
        let inside = |[top, left, bottom, right]: &CellBox| {
            top <= bottom && left <= right && *bottom < rows && *right < columns
        };
        if self.cells.is_empty() || self.cells.len() > MOST_RULES || !self.cells.iter().all(inside)
        {
            return Some(RuleProblem::Cells);
        }
        let empty = |text: &str| text.trim().is_empty();
        let formula = |text: &str| -> Option<bool> {
            let read = |formula| {
                Formula::read(formula)
                    .is_some_and(|formula| !formula.is_numbered() && !formula.is_of_blocks())
            };
            after_equals(text).map(|formula| text.len() <= MOST_LETTERS && read(formula))
        };
        let wrong = |text: &str| text.len() > MOST_LETTERS || formula(text) == Some(false);
        match &self.test {
            RuleTest::Value(how, a, b) => {
                let two = matches!(how, Comparison::Between | Comparison::Outside);
                if empty(a) || two && empty(b) {
                    return Some(RuleProblem::Value);
                }
                if wrong(a) || two && wrong(b) {
                    return Some(RuleProblem::Formula);
                }
            }
            RuleTest::Text(_, a) if empty(a) => return Some(RuleProblem::Value),
            RuleTest::Text(_, a) if wrong(a) => return Some(RuleProblem::Formula),
            RuleTest::Formula(a) if empty(a.trim().trim_start_matches('=')) => {
                return Some(RuleProblem::NoFormula);
            }
            RuleTest::Formula(a) => {
                let whole = after_equals(a).map_or_else(|| format!("={a}"), |_| a.clone());
                if formula(&whole) != Some(true) {
                    return Some(RuleProblem::Formula);
                }
            }
            RuleTest::Top { count, percent, .. } => {
                let most = if *percent { 100 } else { MOST_ASKED };
                if !(1..=most).contains(count) {
                    return Some(if *percent {
                        RuleProblem::Percent
                    } else {
                        RuleProblem::Count
                    });
                }
            }
            _ => {}
        }
        let limits: Vec<&RuleLimit> = match &self.test {
            RuleTest::Bar { limits, .. } => limits.iter().collect(),
            RuleTest::Icons { limits, .. } => limits.iter().collect(),
            RuleTest::Scale(points) => points.iter().map(|(limit, _)| limit).collect(),
            _ => Vec::new(),
        };
        for limit in limits {
            let hundredths = match limit.kind {
                LimitKind::Number => false,
                LimitKind::Percent | LimitKind::Percentile => true,
                _ => continue,
            };
            match formula(&limit.value) {
                Some(true) => {}
                Some(false) => return Some(RuleProblem::Formula),
                None => {
                    let number = NumberFormat::default().number(&limit.value);
                    let within = |n: f64| !hundredths || (0.0..=100.0).contains(&n);
                    if !number.is_some_and(within) {
                        return Some(RuleProblem::Limit);
                    }
                }
            }
        }
        let format = &self.format;
        if !self.is_of_values()
            && (*format == RuleFormat::default()
                || format.number.as_ref().is_some_and(|n| !n.is_valid()))
        {
            return Some(RuleProblem::Format);
        }
        None
    }

    /// Follows `count` rows or columns put at `at`: a box has those put in it,
    /// and with `grows`, those put just after it too.
    fn put(&mut self, way: Way, at: usize, count: usize, grows: bool) {
        let (low, high) = sides(way);
        for own in &mut self.cells {
            if at <= own[low] {
                own[low] += count;
                own[high] += count;
            } else if at <= own[high] || grows && at == own[high] + 1 {
                own[high] += count;
            }
        }
        self.change(|formula| {
            followed(formula, way, &|slot| {
                Some(if slot >= at { slot + count } else { slot })
            })
        });
    }

    /// Follows the rows or the columns that go where `slot` says, None for one
    /// that is gone; whether some cell of its own is left.
    fn follow(&mut self, way: Way, slot: &dyn Fn(usize) -> Option<usize>) -> bool {
        let (low, high) = sides(way);
        let was = self.first();
        let kept: Vec<(CellBox, usize)> = self
            .cells
            .iter()
            .filter_map(|own| {
                let all = own[low]..=own[high];
                let first = all.clone().find_map(|at| Some((slot(at)?, at)))?;
                let last = all.rev().find_map(|at| Some((slot(at)?, at)))?;
                let mut new = *own;
                // The columns can be in another order.
                let (from, to) = (first.min(last), first.max(last));
                (new[low], new[high]) = (from.0, to.0);
                Some((new, from.1))
            })
            .collect();
        let Some(([top, left, ..], first)) = kept.first().copied() else {
            return false;
        };
        // They are for the first cell left, where it was.
        let base = match way {
            Way::Rows => (first, left),
            Way::Columns => (top, first),
        };
        self.rebase(was, base);
        self.cells = kept.into_iter().map(|(own, _)| own).collect();
        self.change(|formula| followed(formula, way, slot));
        true
    }
}

/// Where a box has its first and its last row, or column.
fn sides(way: Way) -> (usize, usize) {
    match way {
        Way::Rows => (0, 2),
        Way::Columns => (1, 3),
    }
}

/// The rules of a table while it is changed.
#[derive(Clone, Debug, Default, PartialEq)]
pub(crate) struct Rules(pub(crate) Vec<CellRule>);

impl Rules {
    /// Those kept for table `h`.
    pub(crate) fn of(cad: &CadDocument, h: Handle) -> Self {
        let pairs = cad.xrecord(h, RULES_KEY).and_then(read_pairs);
        let Some((_, pairs)) = pairs else {
            return Self::default();
        };
        let starts: Vec<usize> = (0..pairs.len())
            .filter(|at| pairs[*at].0 == "rule")
            .chain([pairs.len()])
            .take(MOST_RULES + 1)
            .collect();
        let each = starts.windows(2);
        Self(
            each.filter_map(|ends| CellRule::read(&pairs[ends[0]..ends[1]]))
                .filter(|rule| !rule.cells.is_empty())
                .collect(),
        )
    }

    /// Follows `count` rows or columns put at `at`; with `grows`, those put
    /// just after a rule's own are its own too.
    pub(crate) fn put(&mut self, way: Way, at: usize, count: usize, grows: bool) {
        for rule in &mut self.0 {
            rule.put(way, at, count, grows);
        }
    }

    /// Follows the rows or the columns taken out, from `first` to `last`.
    pub(crate) fn take(&mut self, way: Way, first: usize, last: usize) {
        self.follow(way, &|at| {
            if at < first {
                Some(at)
            } else {
                (at > last).then(|| at - (last - first + 1))
            }
        });
    }

    /// Follows the rows or the columns that go where `slot` says.
    pub(crate) fn follow(&mut self, way: Way, slot: &dyn Fn(usize) -> Option<usize>) {
        self.0.retain_mut(|rule| rule.follow(way, slot));
    }

    /// Makes the rows of each box those `to` gives for its first and last ones,
    /// some more of them.
    pub(crate) fn stretch(&mut self, to: &dyn Fn(usize, usize) -> (usize, usize)) {
        for rule in &mut self.0 {
            let was = rule.first();
            for own in &mut rule.cells {
                (own[0], own[2]) = to(own[0], own[2]);
            }
            rule.rebase(was, rule.first());
        }
    }

    /// Those of the cell at `at`, with their formulas written for it, to be
    /// given to others.
    pub(crate) fn at(&self, (row, column): (usize, usize)) -> Vec<CellRule> {
        let here = [row, column, row, column];
        let mine = self.0.iter().filter(|rule| rule.touches(here));
        mine.map(|rule| {
            let mut rule = rule.clone();
            rule.rebase(rule.first(), (row, column));
            rule.cells = vec![here];
            rule
        })
        .collect()
    }

    /// Gives `cells` the rules `like`, as [`at`](Self::at) gives them, and no
    /// others: more cells of a rule that is here already, or a rule like it.
    pub(crate) fn paint(&mut self, like: &[CellRule], cells: CellBox) {
        let mut found: Vec<Option<usize>> = Vec::new();
        for new in like {
            let (row, column) = new.first();
            let same = |rule: &CellRule| {
                let mut own = rule.clone();
                own.rebase(own.first(), (row, column));
                own.cells.clone_from(&new.cells);
                own == *new
            };
            found.push(self.0.iter().position(same));
        }
        let mut more = Vec::new();
        for (new, found) in like.iter().zip(&found) {
            if let Some(at) = found {
                let own = &mut self.0[*at];
                // Its first cell stays first: its formulas are written for it.
                let mut rest: Vec<CellBox> = own
                    .cells
                    .iter()
                    .flat_map(|own| without(*own, cells))
                    .collect();
                let was = own.first();
                rest.push(cells);
                own.cells = gathered(rest);
                own.rebase(was, own.first());
            } else {
                let mut new = new.clone();
                new.rebase(new.first(), (cells[0], cells[1]));
                new.cells = vec![cells];
                more.push(new);
            }
        }
        let mut at = 0;
        self.0.retain_mut(|rule| {
            let painted = found.contains(&Some(at));
            at += 1;
            painted || rule.leave(cells)
        });
        more.append(&mut self.0);
        more.truncate(MOST_RULES);
        self.0 = more;
    }
}

impl Document {
    /// The rules of table `id`, the first one first.
    pub fn table_rules(&self, id: EntityId) -> DocumentResult<Vec<CellRule>> {
        self.table_of_cells(id)?;
        Ok(Rules::of(self.cad(), handle(id)).0)
    }

    /// Why table `id` cannot have `rule`.
    pub fn table_rule_problem(
        &self,
        id: EntityId,
        rule: &CellRule,
    ) -> DocumentResult<Option<RuleProblem>> {
        let table = self.table_of_cells(id)?;
        Ok(rule.problem(table.rows.len(), table.columns.len()))
    }

    /// Makes table `h` keep `rules`; none is kept for none.
    pub(crate) fn put_rules(&mut self, h: Handle, rules: &Rules) {
        if *rules == Rules::of(self.cad(), h) {
            return;
        }
        self.touch_structure();
        let cad = self.cad_mut();
        if rules.0.is_empty() {
            forget_record(cad, h, RULES_KEY);
            return;
        }
        let record = cad.ensure_xrecord(h, RULES_KEY);
        if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&record) {
            write_pairs(xrecord, rules.0.iter().flat_map(CellRule::pairs));
        }
    }

    /// Changes the rules of table `id`, and its block with them. Returns
    /// whether anything changed.
    pub(crate) fn change_rules(
        &mut self,
        id: EntityId,
        change: &RuleChange,
    ) -> DocumentResult<bool> {
        let table = self.table_of_cells(id)?;
        let (rows, columns) = (table.rows.len(), table.columns.len());
        let old = Rules::of(self.cad(), handle(id));
        let sound = |rule: &CellRule| {
            if rule.problem(rows, columns).is_some() {
                return Err(refused("the table cannot have that rule"));
            }
            let mut rule = rule.clone();
            rule.tidy();
            Ok(rule)
        };
        let mut new = old.clone();
        match change {
            RuleChange::Set(rules) => {
                new.0 = rules.iter().map(sound).collect::<DocumentResult<_>>()?;
            }
            RuleChange::Add(rule, instead) => {
                let rule = sound(rule)?;
                if *instead {
                    let same = |own: &CellRule| {
                        std::mem::discriminant(&own.test) == std::mem::discriminant(&rule.test)
                            && own.cells == rule.cells
                    };
                    new.0.retain(|own| !same(own));
                }
                new.0.insert(0, rule);
            }
            RuleChange::Clear(None) => new.0.clear(),
            RuleChange::Clear(Some(cells)) => {
                new.0.retain_mut(|rule| rule.leave(*cells));
            }
        }
        if new.0.len() > MOST_RULES {
            return Err(refused(format!("a table has at most {MOST_RULES} rules")));
        }
        if new == old {
            return Ok(false);
        }
        self.put_rules(handle(id), &new);
        self.write_table_block(handle(id))?;
        self.sync_entity(id);
        Ok(true)
    }
}

/// Takes from table `h` its record `key`.
pub(crate) fn forget_record(cad: &mut CadDocument, h: Handle, key: &str) {
    let Some(ObjectType::Dictionary(entries)) = cad
        .extension_dictionary_handle(h)
        .and_then(|dictionary| cad.objects.get_mut(&dictionary))
    else {
        return;
    };
    if let Some(record) = entries.get(key) {
        entries.entries.retain(|(name, _)| name != key);
        cad.objects.remove(&record);
    }
}

#[cfg(test)]
#[path = "table_rules_tests.rs"]
pub(crate) mod tests;
