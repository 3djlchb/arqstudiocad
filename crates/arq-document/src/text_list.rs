//! Lists in a text (ADR 0069 D5): bullets and numbers as MTEXT keeps them, a
//! tab for each level, the mark, a tab and what the item says. In a table's
//! cell each paragraph also has the codes that hang it from its mark, which
//! AutoCAD reads; what is typed has none.

use std::borrow::Cow;
use std::collections::HashSet;

use acadrust::CadDocument;
use acadrust::entities::Table;

use crate::cell_text::{shortest, spoken};
use crate::error::{DocumentError, DocumentResult};
use crate::table_block::looks;
use crate::text_layout::{Indents, mtext_width};
use crate::translate::has_formatting;

/// The bullets, by level from the fourth on again.
const BULLETS: [char; 5] = ['•', '◦', '▪', '–', '✓'];
/// The deepest level, the first being 0.
const DEEPEST: usize = 5;
/// How far a level is from the one before it, in text heights.
pub(crate) const LEVEL: f64 = 1.5;
/// The room after a mark at least, and the steps its width goes by, in text
/// heights.
const GAP: f64 = 0.6;
const STEP: f64 = 0.5;
/// The highest number written with letters, and with roman figures.
const MOST_LETTERS: u32 = 26 * 27;
const MOST_ROMAN: u32 = 399;
/// The highest one with figures.
const MOST_FIGURES: u32 = 99_999;
const ROMAN: [(u32, &str); 9] = [
    (100, "c"),
    (90, "xc"),
    (50, "l"),
    (40, "xl"),
    (10, "x"),
    (9, "ix"),
    (5, "v"),
    (4, "iv"),
    (1, "i"),
];

/// How a number is written.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind {
    Figures,
    Letters { capital: bool },
    Roman { capital: bool },
}

/// A mark that counts: `1.`, `b)`, `IV.`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Count {
    kind: Kind,
    end: char,
    value: u32,
}

fn roman(mut value: u32) -> String {
    let mut said = String::new();
    for (worth, letters) in ROMAN {
        while value >= worth {
            said.push_str(letters);
            value -= worth;
        }
    }
    said
}

fn letters(mut value: u32) -> String {
    let mut said = Vec::new();
    while value > 0 {
        value -= 1;
        said.push(char::from(b'a' + (value % 26) as u8));
        value /= 26;
    }
    said.iter().rev().collect()
}

impl Count {
    /// `mark` read as a number; one that can be a letter or a roman figure
    /// (`i.`), as the item before it, `was`.
    fn read(mark: &str, was: Option<Self>) -> Option<Self> {
        let end = mark.chars().last().filter(|c| matches!(c, '.' | ')'))?;
        let said = &mark[..mark.len() - 1];
        let count = |kind, value| Some(Self { kind, end, value });
        if !said.is_empty() && said.bytes().all(|b| b.is_ascii_digit()) {
            let value: u32 = said.parse().ok().filter(|v| *v <= MOST_FIGURES)?;
            return count(Kind::Figures, value);
        }
        let capital = said.bytes().all(|b| b.is_ascii_uppercase());
        if said.is_empty() || !(capital || said.bytes().all(|b| b.is_ascii_lowercase())) {
            return None;
        }
        let low = said.to_lowercase();
        let after = |roman: bool| match was.map(|was| was.kind) {
            Some(Kind::Letters { .. }) => !roman,
            Some(Kind::Roman { .. }) => roman,
            _ => false,
        };
        let likely = low.len() > 1 || matches!(low.as_str(), "i" | "v" | "x") || after(true);
        if likely
            && !(after(false) && low.len() < 3)
            && let Some(value) = (1..=MOST_ROMAN).find(|v| roman(*v) == low)
        {
            return count(Kind::Roman { capital }, value);
        }
        if low.len() > 2 {
            return None;
        }
        let value = low
            .bytes()
            .fold(0, |sum, b| sum * 26 + u32::from(b - b'a') + 1);
        count(Kind::Letters { capital }, value)
    }

    fn write(self) -> String {
        let around = |most: u32| self.value.saturating_sub(1) % most + 1;
        let (said, capital) = match self.kind {
            Kind::Figures => (self.value.min(MOST_FIGURES).to_string(), false),
            Kind::Letters { capital } => (letters(around(MOST_LETTERS)), capital),
            Kind::Roman { capital } => (roman(around(MOST_ROMAN)), capital),
        };
        let said = if capital { said.to_uppercase() } else { said };
        format!("{said}{}", self.end)
    }

    fn at(self, value: u32) -> Self {
        Self { value, ..self }
    }
}

/// Whether `mark` is one of a list.
fn is_bullet(mark: &str) -> bool {
    let mut chars = mark.chars();
    chars.next().is_some_and(|c| BULLETS.contains(&c)) && chars.next().is_none()
}

/// A paragraph of a text, an item of a list if it has a mark.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct ListItem {
    /// How deep it is, from 0.
    pub level: usize,
    /// Its mark; empty with none.
    pub mark: String,
    /// What it says.
    pub body: String,
}

impl ListItem {
    fn read(paragraph: &str) -> Self {
        let rest = paragraph.trim_start_matches('\t');
        let level = paragraph.len() - rest.len();
        let (mark, body) = rest
            .split_once('\t')
            .filter(|(mark, _)| is_bullet(mark) || Count::read(mark, None).is_some())
            .unwrap_or(("", rest));
        Self {
            level,
            mark: mark.to_owned(),
            body: body.to_owned(),
        }
    }

    /// What goes before what it says.
    fn lead(&self) -> String {
        let tab = if self.mark.is_empty() { "" } else { "\t" };
        format!("{}{}{tab}", "\t".repeat(self.level), self.mark)
    }

    fn is_numbered(&self) -> bool {
        !self.mark.is_empty() && !is_bullet(&self.mark)
    }

    fn is_empty(&self) -> bool {
        self.mark.is_empty() && self.body.is_empty()
    }
}

/// A text by its paragraphs, plain: what is typed.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct TextList {
    items: Vec<ListItem>,
}

/// The mark `style` gives an item `up` levels under the first ones: bullets
/// go round, and so do figures, letters and roman figures.
fn mark_at(style: &str, up: usize) -> String {
    if up == 0 {
        return style.to_owned();
    }
    if is_bullet(style) {
        let first = BULLETS
            .iter()
            .position(|b| style.starts_with(*b))
            .map_or(0, |at| at % 3);
        return BULLETS[(first + up) % 3].to_string();
    }
    let Some(count) = Count::read(style, None) else {
        return style.to_owned();
    };
    let first = match count.kind {
        Kind::Figures => 0,
        Kind::Letters { capital: false } => 1,
        Kind::Roman { capital: false } => 2,
        // Under capitals, figures.
        _ => 2,
    };
    let kinds = [
        Kind::Figures,
        Kind::Letters { capital: false },
        Kind::Roman { capital: false },
    ];
    let kind = kinds[(first + up) % 3];
    Count {
        kind,
        value: 1,
        ..count
    }
    .write()
}

impl TextList {
    /// `text` by its lines.
    pub fn read(text: &str) -> Self {
        Self {
            items: text.split('\n').map(ListItem::read).collect(),
        }
    }

    /// The text again.
    pub fn text(&self) -> String {
        let lines: Vec<String> = self
            .items
            .iter()
            .map(|item| item.lead() + &item.body)
            .collect();
        lines.join("\n")
    }

    /// Its paragraphs.
    pub fn items(&self) -> &[ListItem] {
        &self.items
    }

    /// The mark of its last item with a number of the first level.
    pub fn last_number(&self) -> Option<&str> {
        let mut numbered = self.items.iter().rev();
        numbered
            .find(|item| item.is_numbered() && item.level == 0)
            .map(|item| item.mark.as_str())
    }

    /// The number its first item of the first level has.
    pub fn start(&self) -> Option<u32> {
        let mut numbered = self.items.iter();
        let first = numbered.find(|item| item.is_numbered() && item.level == 0)?;
        Some(Count::read(&first.mark, None)?.value)
    }

    /// Which of its paragraphs a list takes: all but the empty ones, or the
    /// first when they all are.
    pub(crate) fn filled(&self) -> Vec<usize> {
        let filled: Vec<usize> = (0..self.items.len())
            .filter(|at| !self.items[*at].is_empty())
            .collect();
        if filled.is_empty() { vec![0] } else { filled }
    }

    /// Numbers its items one after another, each level by itself, the first
    /// one `start` if given. A paragraph between them does not begin again;
    /// a 1 after it does.
    pub fn renumber(&mut self, start: Option<u32>) {
        let mut runs: Vec<Option<(Count, bool)>> = Vec::new();
        for item in &mut self.items {
            if item.mark.is_empty() {
                runs.iter_mut().flatten().for_each(|(_, gap)| *gap = true);
                continue;
            }
            runs.resize(item.level + 1, None);
            let was = runs[item.level];
            let Some(own) = Count::read(&item.mark, was.map(|(count, _)| count)) else {
                continue; // a bullet
            };
            let count = match was {
                None if item.level > 0 => own.at(1),
                None => own.at(start.unwrap_or(own.value)),
                Some((_, true)) if own.value == 1 => own,
                Some((was, _)) => was.at(was.value.saturating_add(1)),
            };
            item.mark = count.write();
            runs[item.level] = Some((count, false));
        }
    }

    /// Makes the paragraphs `at` items marked as `mark`, and those of the
    /// same list with them; with None, no more items.
    pub fn set(&mut self, at: &[usize], mark: Option<&str>) {
        let at: Vec<usize> = at
            .iter()
            .copied()
            .filter(|at| *at < self.items.len())
            .collect();
        let start = self.start();
        let Some(mark) = mark else {
            for at in at {
                self.items[at].mark.clear();
            }
            self.renumber(start);
            return;
        };
        let Some(low) = at.iter().map(|at| self.items[*at].level).min() else {
            return;
        };
        let bullet = is_bullet(mark);
        let same = |item: &ListItem| !item.mark.is_empty() && is_bullet(&item.mark) == bullet;
        let mut all = HashSet::new();
        for &one in &at {
            all.insert(one);
            if !same(&self.items[one]) {
                continue;
            }
            let part = |item: &ListItem| !item.mark.is_empty() && item.level >= low;
            let before = (0..one).rev().take_while(|at| part(&self.items[*at]));
            let after = (one + 1..self.items.len()).take_while(|at| part(&self.items[*at]));
            all.extend(before.chain(after).filter(|at| same(&self.items[*at])));
        }
        // Those numbered now go on one after another, also past an empty one.
        let goes_on = |one: usize, items: &[ListItem]| {
            let level = items[one].level;
            at.iter().any(|at| *at < one && items[*at].level == level)
        };
        for one in all {
            let next = goes_on(one, &self.items).then_some(2);
            let item = &mut self.items[one];
            let new = mark_at(mark, item.level - low);
            let value = Count::read(&item.mark, None).map(|count| count.value);
            let value = value.or(next);
            item.mark = match (Count::read(&new, None), value) {
                (Some(count), Some(value)) => count.at(value).write(),
                _ => new,
            };
        }
        self.renumber(start);
    }

    /// Takes the paragraphs `at` a level deeper, or back: an item takes the
    /// mark of its new level.
    pub fn relevel(&mut self, at: &[usize], deeper: bool) {
        let start = self.start();
        for &one in at {
            let Some(item) = self.items.get(one) else {
                continue;
            };
            let level = if deeper {
                (item.level + 1).min(DEEPEST)
            } else {
                item.level.saturating_sub(1)
            };
            if level == item.level {
                continue;
            }
            let mark = if item.mark.is_empty() {
                String::new()
            } else {
                self.mark_near(one, level)
            };
            let item = &mut self.items[one];
            (item.level, item.mark) = (level, mark);
        }
        self.renumber(start);
    }

    /// The mark of the items of `level` beside the one at `one`, or the one
    /// such a level takes.
    fn mark_near(&self, one: usize, level: usize) -> String {
        let own = &self.items[one];
        let numbered = own.is_numbered();
        let before = (0..one).rev().collect::<Vec<_>>();
        let after = (one + 1..self.items.len()).collect();
        for way in [before, after] {
            let near = way
                .into_iter()
                .map(|at| &self.items[at])
                .take_while(|item| !item.mark.is_empty() && item.level >= level)
                .find(|item| item.level == level && item.is_numbered() == numbered);
            if let Some(near) = near {
                return near.mark.clone();
            }
        }
        if numbered {
            let end = own.mark.chars().last().unwrap_or('.');
            mark_at(&format!("1{end}"), level)
        } else {
            BULLETS[level % 3].to_string()
        }
    }

    /// The mark after `mark`; None for one that does not count.
    pub fn after(mark: &str) -> Option<String> {
        let count = Count::read(mark, None)?;
        Some(count.at(count.value.saturating_add(1)).write())
    }

    /// Whether `mark` is one of a list: a bullet, or a number.
    pub fn is_mark(mark: &str) -> bool {
        is_bullet(mark) || Count::read(mark, None).is_some()
    }
}

/// `text`, typed, with no tabs but those of its lists; other characters that
/// are not written, and other tabs, are spaces.
pub(crate) fn clean(text: &str) -> Cow<'_, str> {
    if !text.contains(|c: char| c.is_control() && c != '\n') {
        return Cow::Borrowed(text);
    }
    let text = text.replace("\r\n", "\n").replace('\r', "\n");
    let mut list = TextList::read(&text);
    for item in &mut list.items {
        item.level = item.level.min(DEEPEST);
        item.body = item.body.replace(|c: char| c.is_control(), " ");
    }
    Cow::Owned(list.text())
}

/// `content`, MTEXT content, without the codes that hang the items of its
/// lists from their marks; None when it has others.
pub(crate) fn unhung(content: &str) -> Option<String> {
    let mut plain = String::with_capacity(content.len());
    let mut hung = Indents::default();
    for (index, mut paragraph) in paragraphs(content).into_iter().enumerate() {
        if index > 0 {
            plain.push_str("\\P");
        }
        while let Some(rest) = paragraph.strip_prefix("\\p") {
            let (codes, rest) = rest.split_once(';')?;
            let sides = codes.contains('q') && !codes.contains("q*") && !codes.contains("ql");
            if sides || !hung.read(codes) {
                return None;
            }
            paragraph = rest;
        }
        if has_formatting(paragraph) {
            return None;
        }
        let item = ListItem::read(paragraph);
        if (hung.left, hung.first) != (0.0, 0.0) && !paragraph.is_empty() {
            // As ours hangs it, or a program that keeps the level there.
            if hung.first >= 0.0 || hung.left <= 0.0 || item.lead().is_empty() {
                return None;
            }
            let from = (hung.left + hung.first) / -hung.first;
            if item.level == 0 && from > 1e-6 {
                let level = (from.round().max(1.0) as usize).min(DEEPEST);
                plain.push_str(&"\t".repeat(level));
            }
        }
        plain.push_str(paragraph);
    }
    Some(plain)
}

/// The paragraphs of MTEXT `content`.
fn paragraphs(content: &str) -> Vec<&str> {
    let mut found = Vec::new();
    let (mut from, mut escaped) = (0, false);
    for (at, c) in content.char_indices() {
        if escaped && c == 'P' {
            found.push(&content[from..at - 1]);
            from = at + 1;
        }
        escaped = c == '\\' && !escaped;
    }
    found.push(&content[from..]);
    found
}

/// `content`, MTEXT content with no codes, its items hung from their marks,
/// for letters `height` high and `factor` wide.
fn hung(content: &str, height: f64, factor: f64) -> String {
    let paragraphs = paragraphs(content);
    let items: Vec<ListItem> = paragraphs.iter().map(|p| ListItem::read(p)).collect();
    // All of a level begin at the same place.
    let mut wide = [LEVEL; DEEPEST + 1];
    for item in items.iter().filter(|item| !item.mark.is_empty()) {
        // Up to 99, as wide: a list goes on from cell to cell.
        let two = Count::read(&item.mark, None)
            .filter(|count| count.kind == Kind::Figures && count.value < 10);
        let mark = two.map_or_else(|| item.mark.clone(), |two| two.at(10).write());
        let need = mtext_width(&mark, height, factor) / height + GAP;
        let own = &mut wide[item.level.min(DEEPEST)];
        *own = own.max((need / STEP - 1e-9).ceil() * STEP);
    }
    let mut said = String::with_capacity(content.len());
    let mut now = String::new();
    for (index, (paragraph, item)) in paragraphs.iter().zip(&items).enumerate() {
        if index > 0 {
            said.push_str("\\P");
        }
        let codes = if item.lead().is_empty() {
            "i0,l0,tz".to_owned()
        } else {
            let deep = item.level as f64 * LEVEL;
            let mark = if item.mark.is_empty() {
                0.0
            } else {
                wide[item.level.min(DEEPEST)]
            };
            let long = |heights: f64| shortest((heights * height * 1e6).round() / 1e6);
            let mut stops: Vec<String> = (1..=item.level)
                .map(|level| long(level as f64 * LEVEL))
                .collect();
            if mark > 0.0 {
                stops.push(long(deep + mark));
            }
            let left = long(deep + mark);
            format!("i-{left},l{left},t{}", stops.join(","))
        };
        if codes != now && !(now.is_empty() && item.lead().is_empty()) {
            said.push_str(&format!("\\p{codes};"));
            now = codes;
        }
        said.push_str(paragraph);
    }
    said
}

/// Hangs the items of the lists in the cells of `table` from their marks, as
/// large as their letters are now. Those as they were in `old` stay as
/// another program may have hung them.
pub(crate) fn hang(cad: &CadDocument, old: Option<&Table>, table: &mut Table) {
    let listed = |table: &Table| -> Vec<(usize, usize)> {
        let rows = table.rows.iter().enumerate();
        rows.flat_map(|(row, line)| {
            let cells = line.cells.iter().enumerate();
            cells
                .filter(|(_, cell)| cell.text_value().contains('\t'))
                .map(move |(column, _)| (row, column))
        })
        .collect()
    };
    let cells = listed(table);
    if cells.is_empty() {
        return;
    }
    let sizes = |table: &Table, cells: &[(usize, usize)]| -> Vec<(f64, f64)> {
        let looks = looks(cad, table);
        let look = |(row, column): &(usize, usize)| {
            let look = looks(*row, *column);
            (look.height, look.width_factor(cad))
        };
        cells.iter().map(look).collect()
    };
    let key = |table: &Table, (row, column): (usize, usize), (height, factor): (f64, f64)| {
        let text = table.rows[row].cells[column].text_value().to_owned();
        (text, height.to_bits(), factor.to_bits())
    };
    let kept: HashSet<_> = old
        .map(|old| {
            let cells = listed(old);
            let sizes = sizes(old, &cells);
            let both = cells.into_iter().zip(sizes);
            both.map(|(at, size)| key(old, at, size)).collect()
        })
        .unwrap_or_default();
    let sizes = sizes(table, &cells);
    for (at, size) in cells.into_iter().zip(sizes) {
        if !(size.0 > 0.0 && size.0.is_finite()) || kept.contains(&key(table, at, size)) {
            continue;
        }
        let cell = &mut table.rows[at.0].cells[at.1];
        let Some(value) = spoken(cell.text_value())
            .map(|said| said.around(&hung(&said.text, size.0, size.1)))
            .filter(|value| value != cell.text_value())
        else {
            continue;
        };
        let Some(content) = cell.contents.first_mut() else {
            continue;
        };
        if !content.value.text.is_empty() {
            content.value.text.clone_from(&value);
        }
        content.value.formatted_value = value;
        content.geometry = None;
    }
}

/// Refuses a mark that is none.
pub(crate) fn check_mark(mark: &str) -> DocumentResult<()> {
    TextList::is_mark(mark).then_some(()).ok_or_else(|| {
        DocumentError::UnsupportedOperation(format!("{mark:?} is not a list's mark"))
    })
}

#[cfg(test)]
#[path = "text_list_tests.rs"]
mod tests;
