//! What a table's cell says under its format (ADR 0069 D5): bold, italic and
//! underline, which AutoCAD keeps as codes round the text, and a number shown
//! as its format says.

use std::borrow::Cow;

use acadrust::entities::table::{CellValueType, TableCellContentType, ValueUnitType};
use acadrust::entities::{CellValue, TableCell};

use crate::table_formulas::{WRONG, formula_of};
use crate::text_list::unhung;
use crate::translate::{has_formatting, mtext_content, plain_paragraphs};

/// The font bold and italic letters take where the text style's is an SHX
/// one, which has neither: as AutoCAD's MTEXT, that of another font.
pub(crate) const FACE: &str = "Arial";

/// How far italic letters of an SHX font lean, in degrees.
const LEAN: &str = "15";

/// The most decimals a number is shown with.
pub const MOST_DECIMALS: u8 = 8;

/// How a whole text is written.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Emphasis {
    /// With thick letters.
    pub bold: bool,
    /// With letters that lean.
    pub italic: bool,
    /// With a line under it.
    pub underline: bool,
    /// With a line through it.
    pub strike: bool,
    /// Each line but its paragraph's last from side to side.
    pub justified: bool,
}

/// The letters the text style of a cell gives.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub(crate) struct Face {
    /// Their font's family; None for an SHX one.
    pub(crate) family: Option<String>,
    /// Whether they are thick.
    pub(crate) bold: bool,
}

/// A text apart from the codes round all of it.
pub(crate) struct Spoken<'a> {
    before: &'a str,
    /// The text, with no more codes than those of its paragraphs, and
    /// without those that hang the items of a list.
    pub(crate) text: Cow<'a, str>,
    after: &'a str,
    /// The font its codes name.
    family: Option<&'a str>,
    pub(crate) emphasis: Emphasis,
}

/// Whether `text` ends in the code `\` and `code`, not in an escaped
/// backslash and a letter.
fn ends_in_code(text: &str, code: char) -> bool {
    text.strip_suffix(code).is_some_and(|rest| {
        let slashes = rest.chars().rev().take_while(|c| *c == '\\').count();
        slashes % 2 == 1
    })
}

/// Whether the paragraph code `codes`, between its `\p` and its `;`, says no
/// more than that lines go from side to side, or as they would without it.
fn justifies(codes: &str) -> Option<bool> {
    match codes.strip_prefix('x').unwrap_or(codes) {
        "qj" => Some(true),
        "" | "q*" => Some(false),
        _ => None,
    }
}

impl Spoken<'_> {
    /// `text`, MTEXT content, with its codes round it.
    pub(crate) fn around(&self, text: &str) -> String {
        format!("{}{text}{}", self.before, self.after)
    }

    /// How it is written, in a text style whose letters are thick if `bold`.
    pub(crate) fn emphasis_in(&self, bold: bool) -> Emphasis {
        Emphasis {
            bold: match self.family {
                Some(_) => self.emphasis.bold,
                None => bold,
            },
            ..self.emphasis
        }
    }
}

/// `value` apart from the codes round all of it: its font, bold or italic,
/// its lean, its lines under and through it and whether it is justified; None when it has any
/// others, or some in part of it.
pub(crate) fn spoken(value: &str) -> Option<Spoken<'_>> {
    let mut found = Spoken {
        before: "",
        text: Cow::Borrowed(value),
        after: "",
        family: None,
        emphasis: Emphasis::default(),
    };
    if !has_formatting(value) {
        return Some(found);
    }
    let mut end = value.len();
    let mut start = 0;
    let mut braced = false;
    loop {
        let rest = &value[start..end];
        if rest.starts_with('{') && !braced {
            if !rest.ends_with('}') || ends_in_code(rest, '}') {
                return None;
            }
            braced = true;
            start += 1;
            end -= 1;
        } else if let Some(code) = rest.strip_prefix("\\p") {
            let (codes, _) = code.split_once(';')?;
            let Some(justified) = justifies(codes) else {
                break; // a list's
            };
            found.emphasis.justified = justified;
            start += 2 + codes.len() + 1;
        } else if rest.starts_with("\\L") {
            found.emphasis.underline = true;
            start += 2;
        } else if rest.starts_with("\\K") {
            found.emphasis.strike = true;
            start += 2;
        } else if let Some(code) = rest.strip_prefix("\\f") {
            let (font, _) = code.split_once(';')?;
            let mut parts = font.split('|');
            found.family = parts.next().filter(|name| !name.is_empty());
            for part in parts {
                match part {
                    "b1" => found.emphasis.bold = true,
                    "b0" => found.emphasis.bold = false,
                    "i1" => found.emphasis.italic = true,
                    "i0" => found.emphasis.italic = false,
                    _ => {}
                }
            }
            start += 2 + font.len() + 1;
        } else if let Some(code) = rest.strip_prefix("\\Q") {
            let (lean, _) = code.split_once(';')?;
            found.emphasis.italic = lean.trim().parse::<f64>().ok()? > 0.0;
            start += 2 + lean.len() + 1;
        } else {
            break;
        }
    }
    let mut stop = end;
    let Emphasis {
        underline, strike, ..
    } = found.emphasis;
    let mut open = [(underline, 'l'), (strike, 'k')];
    while let Some(at) =
        (open.iter()).position(|(is, code)| *is && ends_in_code(&value[start..stop], *code))
    {
        open[at].0 = false;
        stop -= 2;
    }
    let text = &value[start..stop];
    found.text = if has_formatting(text) {
        Cow::Owned(unhung(text)?)
    } else {
        Cow::Borrowed(text)
    };
    found.before = &value[..start];
    found.after = &value[stop..];
    Some(found)
}

/// How all of `value` is written, for drawing it; what only part of it is
/// goes unseen.
pub(crate) fn emphasis_of(value: &str) -> Emphasis {
    spoken(value).map(|s| s.emphasis).unwrap_or_default()
}

/// `value`, MTEXT content in a text style with thick letters of the family
/// `family`, with the codes that say so, for a program that does not read it in
/// the style; as it is, when it names its own font.
pub(crate) fn thick<'a>(value: &'a str, family: Option<&str>) -> Cow<'a, str> {
    let said = spoken(value);
    if said.as_ref().is_some_and(|said| said.family.is_some()) {
        return Cow::Borrowed(value);
    }
    let codes = format!("{{\\f{}|b1|i0|c0|p0;", family.unwrap_or(FACE));
    Cow::Owned(match value.strip_prefix('{') {
        Some(rest) if said.is_some() => format!("{codes}{rest}"),
        _ => format!("{codes}{value}}}"),
    })
}

/// `text`, MTEXT content with no codes, written as `emphasis` says: in the
/// font `own`, or in `face`, the letters of its text style.
fn emphasized(text: &str, emphasis: Emphasis, own: Option<&str>, face: &Face) -> String {
    let Emphasis {
        bold,
        italic,
        underline,
        strike,
        justified,
    } = emphasis;
    let text = &if justified && !text.is_empty() {
        format!("\\pxqj;{text}")
    } else {
        text.to_owned()
    };
    let turned = bold != face.bold;
    if text.is_empty() || !(turned || italic || underline || strike || own.is_some()) {
        return text.to_owned();
    }
    let mut codes = String::new();
    let family = own.or(face.family.as_deref());
    match family.or(bold.then_some(FACE)) {
        Some(family) if turned || italic || own.is_some() => {
            let (bold, italic) = (u8::from(bold), u8::from(italic));
            codes = format!("\\f{family}|b{bold}|i{italic}|c0|p0;");
        }
        None if italic => codes = format!("\\Q{LEAN};"),
        _ => {}
    }
    if underline {
        codes.push_str("\\L");
    }
    if strike {
        codes.push_str("\\K");
    }
    format!("{{{codes}{text}}}")
}

/// What a number counts.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum NumberKind {
    /// Nothing.
    #[default]
    Plain,
    /// Money.
    Currency,
    /// Hundredths: 0.5 is 50 %.
    Percent,
    /// A length.
    Distance,
    /// An area.
    Area,
    /// A volume.
    Volume,
}

impl NumberKind {
    /// All of them.
    pub const ALL: [Self; 6] = [
        Self::Plain,
        Self::Currency,
        Self::Percent,
        Self::Distance,
        Self::Area,
        Self::Volume,
    ];

    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Plain => "number",
            Self::Currency => "currency",
            Self::Percent => "percent",
            Self::Distance => "distance",
            Self::Area => "area",
            Self::Volume => "volume",
        }
    }

    pub(crate) fn unit(self) -> ValueUnitType {
        match self {
            Self::Plain => ValueUnitType::NoUnits,
            Self::Currency => ValueUnitType::Currency,
            Self::Percent => ValueUnitType::Percentage,
            Self::Distance => ValueUnitType::Distance,
            Self::Area => ValueUnitType::Area,
            Self::Volume => ValueUnitType::Volume,
        }
    }
}

/// How a cell shows a number.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct NumberFormat {
    /// What it counts.
    pub kind: NumberKind,
    /// How many decimals.
    pub decimals: u8,
    /// Whether a comma goes every three figures.
    pub thousands: bool,
    /// What goes before it, as `$ `.
    pub before: String,
    /// What goes after it, as ` m²`; `%` after a percentage.
    pub after: String,
}

impl NumberFormat {
    /// Whether it can be kept: no text has what AutoCAD's formats read as
    /// their own.
    pub(crate) fn is_valid(&self) -> bool {
        let plain = |text: &str| {
            text.chars().count() <= 32
                && !text
                    .chars()
                    .any(|c| c.is_control() || matches!(c, ',' | '[' | ']' | '\\' | '{' | '}'))
        };
        self.decimals <= MOST_DECIMALS && plain(&self.before) && plain(&self.after)
    }

    /// It as AutoCAD's field formats say it.
    pub(crate) fn picture(&self) -> String {
        let mut picture = format!("%lu2%pr{}", self.decimals);
        if self.thousands {
            picture.push_str("%th44");
        }
        if !(self.before.is_empty() && self.after.is_empty()) {
            picture.push_str(&format!("%ps[{},{}]", self.before, self.after));
        }
        if self.kind == NumberKind::Percent {
            picture.push_str("%ct8[100]");
        }
        picture
    }

    /// The format AutoCAD's `picture` and `unit` say, when ours has it.
    pub(crate) fn read(picture: &str, unit: ValueUnitType) -> Option<Self> {
        let mut format = Self {
            kind: NumberKind::ALL
                .into_iter()
                .find(|kind| kind.unit() == unit)?,
            ..Self::default()
        };
        let mut hundred = false;
        let mut rest = picture.strip_prefix("%lu2")?;
        while !rest.is_empty() {
            let figures = |text: &str| text.find(|c: char| !c.is_ascii_digit());
            if let Some(tail) = rest.strip_prefix("%pr") {
                let end = figures(tail).unwrap_or(tail.len());
                format.decimals = tail[..end].parse().ok()?;
                rest = &tail[end..];
            } else if let Some(tail) = rest.strip_prefix("%th44") {
                format.thousands = true;
                rest = tail;
            } else if let Some(tail) = rest.strip_prefix("%ps[") {
                let (texts, tail) = tail.split_once(']')?;
                let (before, after) = texts.split_once(',')?;
                (format.before, format.after) = (before.to_owned(), after.to_owned());
                rest = tail;
            } else {
                rest = rest.strip_prefix("%ct8[100]")?;
                hundred = true;
            }
        }
        (hundred == (format.kind == NumberKind::Percent) && format.is_valid()).then_some(format)
    }

    /// How `number` is shown.
    pub(crate) fn shows(&self, number: f64) -> String {
        let percent = self.kind == NumberKind::Percent;
        let number = if percent { number * 100.0 } else { number };
        let decimals = usize::from(self.decimals);
        let step = 10_f64.powi(i32::from(self.decimals));
        let stepped = (number.abs() * step).round() / step;
        // A number past what a step can tell is shown as it is.
        let stepped = if stepped.is_finite() {
            stepped
        } else {
            number.abs()
        };
        let figures = format!("{stepped:.decimals$}");
        let (whole, part) = figures.split_at(figures.find('.').unwrap_or(figures.len()));
        let mut shown = String::from(&self.before);
        if number < 0.0 && stepped != 0.0 {
            shown.push('-');
        }
        for (at, figure) in whole.chars().enumerate() {
            if self.thousands && at > 0 && (whole.len() - at) % 3 == 0 {
                shown.push(',');
            }
            shown.push(figure);
        }
        shown + part + &self.after
    }

    /// The number `text` writes, with or without what the format puts round
    /// it; None when it is no number.
    pub(crate) fn number(&self, text: &str) -> Option<f64> {
        if text.contains('\t') {
            return None; // an item of a list
        }
        let text = text.trim();
        let (before, after) = (self.before.trim(), self.after.trim());
        let text = text.strip_suffix(after).unwrap_or(text).trim_end();
        let (sign, text) = match text.strip_prefix('-') {
            Some(rest) => (-1.0, rest),
            None => (1.0, text),
        };
        let text = text.strip_prefix(before).unwrap_or(text).trim_start();
        let (sign, text) = match text.strip_prefix('-') {
            Some(rest) if sign > 0.0 => (-1.0, rest),
            _ => (sign, text.strip_prefix('+').unwrap_or(text)),
        };
        let number = sign * figures(text)?;
        Some(if self.kind == NumberKind::Percent {
            number / 100.0
        } else {
            number
        })
    }
}

/// The number `text` writes with figures, a point and commas every three.
fn figures(text: &str) -> Option<f64> {
    let (whole, part) = text.split_once('.').unwrap_or((text, ""));
    let all = |text: &str| text.chars().all(|c| c.is_ascii_digit());
    let mut groups = whole.split(',');
    let first = groups.next()?;
    let mut rest = groups.peekable();
    let grouped = rest.peek().is_some();
    let sound = all(first)
        && (!grouped || (1..=3).contains(&first.len()))
        && rest.all(|group| group.len() == 3 && all(group));
    if !sound || !all(part) || (whole.is_empty() && part.is_empty()) {
        return None;
    }
    let number: f64 = format!("0{}.{part}0", whole.replace(',', ""))
        .parse()
        .ok()?;
    number.is_finite().then_some(number)
}

/// `number` with the figures that tell it from any other, but for the noise
/// a product leaves in the last ones.
pub(crate) fn shortest(number: f64) -> String {
    let short = format!("{number:.14e}").parse().unwrap_or(number);
    format!("{short}")
}

/// `number` with ten figures at most, as the application shows the others.
pub(crate) fn ten_figures(number: f64) -> String {
    shortest(format!("{number:.9e}").parse().unwrap_or(number))
}

/// The content a cell's text is in, if it has one.
fn value_of(cell: &TableCell) -> Option<&CellValue> {
    let content = cell.contents.first()?;
    (content.content_type != TableCellContentType::Block && content.field_handle.is_none())
        .then_some(&content.value)
}

/// The number `cell` holds, if it holds one.
pub(crate) fn number_in(cell: &TableCell) -> Option<f64> {
    let value = value_of(cell)?;
    let number = matches!(
        value.value_type,
        CellValueType::Double | CellValueType::Long
    );
    // An empty cell of a file can be a whole number with nothing shown.
    (number
        && value.flags & 1 == 0
        && !value.display().is_empty()
        && value.numeric_value.is_finite())
    .then_some(value.numeric_value)
}

/// The format `cell` shows numbers in; None for one with none, or with one
/// ours does not have.
pub(crate) fn number_format(cell: &TableCell) -> Option<NumberFormat> {
    let content = cell.contents.first()?;
    if content.value_format.is_empty() {
        // Version 2007 keeps the format in the value alone.
        return NumberFormat::read(&content.value.format, content.value.unit_type);
    }
    let unit = ValueUnitType::from(u32::try_from(content.format_value_unit_type).ok()?);
    NumberFormat::read(&content.value_format, unit)
}

/// The picture of the format `cell` shows numbers in, ours or not.
pub(crate) fn picture_of(cell: &TableCell) -> Option<&str> {
    let content = cell.contents.first()?;
    [&content.value_format, &content.value.format]
        .into_iter()
        .find(|picture| !picture.is_empty())
        .map(String::as_str)
}

/// What was typed in `cell`: its formula, or [`held_text`].
pub(crate) fn typed(cell: &TableCell) -> Option<String> {
    formula_of(cell)
        .map(str::to_owned)
        .or_else(|| held_text(cell))
}

/// What `cell` holds: its text with no codes, or its number with no format
/// but the sign of a percentage; one in a format ours does not have, as it is
/// shown. None when it has codes of its own.
pub(crate) fn held_text(cell: &TableCell) -> Option<String> {
    let said = spoken(cell.text_value())?;
    if let (Some(number), Some(format)) = (number_in(cell), number_format(cell)) {
        return Some(if format.kind == NumberKind::Percent {
            format!("{}%", shortest(number * 100.0))
        } else {
            shortest(number)
        });
    }
    Some(plain_paragraphs(&said.text))
}

/// Puts `text`, with no codes, in the content of `cell`, as the number it is
/// when the cell has a format for them; the codes round what it said go
/// round it too. `cell` has a content.
pub(crate) fn put_text(cell: &mut TableCell, text: &str) {
    let format = number_format(cell);
    let number = format
        .as_ref()
        .and_then(|format| Some((format, format.number(text)?)));
    let value = match &number {
        Some((format, number)) => format.shows(*number),
        None => mtext_content(text),
    };
    put_value(cell, value, number.map(|(_, number)| number));
}

/// Makes `cell` show the `number` its formula gave, as `shown` says or in its
/// own format, or the text `shown` alone; with neither, it could not be
/// worked out.
pub(crate) fn put_result(cell: &mut TableCell, number: Option<f64>, shown: Option<&str>) {
    let format = number_format(cell);
    let value = match (number, shown, &format) {
        (_, Some(shown), _) => mtext_content(shown),
        (None, ..) => WRONG.to_owned(),
        (Some(number), _, Some(format)) => format.shows(number),
        (Some(number), ..) => ten_figures(number),
    };
    let same = spoken(cell.text_value()).is_some_and(|said| said.text == value);
    // As it is held: a number only under a format.
    let number = number.filter(|_| format.is_some());
    if !same || number_in(cell) != number {
        put_value(cell, value, number);
        if let Some(content) = cell.contents.first_mut() {
            content.geometry = None;
        }
    }
}

/// Puts `value`, how `number` is shown if it is one, in the content of
/// `cell`, with the codes round what it said.
fn put_value(cell: &mut TableCell, value: String, number: Option<f64>) {
    let format = number_format(cell);
    let old = cell.text_value();
    let value = match spoken(old).filter(|_| !value.is_empty()) {
        Some(said) => said.around(&value),
        None => value,
    };
    cell.set_text(&value);
    let Some(content) = cell.contents.first_mut() else {
        return;
    };
    content.format_override_flags |= 1;
    let unit = format.as_ref().map(|format| format.kind.unit());
    if let Some(number) = number {
        content.value = CellValue::number(number);
        content.value.formatted_value = value;
        // As typed text's.
        content.value.flags = 6;
        content.format_value_data_type = CellValueType::Double as i32;
    } else {
        content.format_value_data_type = CellValueType::String as i32;
    }
    if let (Some(format), Some(unit)) = (format, unit) {
        content.value.format = format.picture();
        content.value.unit_type = unit;
        content.value.raw_unit_type_code = unit as i32;
    }
}

/// Shows the numbers of `cell` as `format` says, and what it holds with it;
/// with None, as they were typed. `cell` has a content.
pub(crate) fn set_number_format(cell: &mut TableCell, format: Option<&NumberFormat>) {
    give_format(cell, format, true);
}

/// [`set_number_format`], the format not the cell's but its cell style's.
pub(crate) fn inherit_format(cell: &mut TableCell, format: Option<&NumberFormat>) {
    give_format(cell, format, false);
}

/// Whether the format `cell` shows numbers in is its own, or it has none
/// because it says so.
pub(crate) fn has_own_format(cell: &TableCell) -> bool {
    cell.contents.first().is_some_and(|content| {
        let flags = content.format_override_flags | content.format_property_flags;
        !content.value_format.is_empty() || flags & FORMAT != 0
    })
}

/// Makes `cell` show its numbers as they are typed whatever its cell style
/// says.
pub(crate) fn keep_plain(cell: &mut TableCell) {
    if cell.contents.is_empty() {
        cell.set_text("");
    }
    set_number_format(cell, None);
    if let Some(content) = cell.contents.first_mut() {
        content.format_override_flags |= FORMAT;
    }
}

/// The bit of a content that says it has a format of its own.
const FORMAT: i32 = 2;

fn give_format(cell: &mut TableCell, format: Option<&NumberFormat>, own: bool) {
    // A percentage is a number like the others under another format.
    let text = number_in(cell).map(shortest).or_else(|| held_text(cell));
    let Some(content) = cell.contents.first_mut() else {
        return;
    };
    if let Some(format) = format.filter(|_| own) {
        content.value_format = format.picture();
        content.format_value_unit_type = format.kind.unit() as i32;
        content.format_override_flags |= FORMAT;
    } else {
        let unit = format.map_or(ValueUnitType::NoUnits, |format| format.kind.unit());
        content.value_format.clear();
        content.value.format = format.map_or_else(String::new, NumberFormat::picture);
        content.value.unit_type = unit;
        content.value.raw_unit_type_code = unit as i32;
        content.format_value_unit_type = 0;
        content.format_override_flags &= !FORMAT;
        content.format_property_flags &= !FORMAT;
    }
    let Some(text) = text else { return };
    let percent = format.is_some_and(|f| f.kind == NumberKind::Percent);
    let hundred = percent
        .then(|| NumberFormat::default().number(&text))
        .flatten();
    let text = hundred.map_or(text, |number| shortest(number * 100.0));
    put_text(cell, &text);
}

/// How many decimals `cell`'s number was typed with; None when it says none.
pub(crate) fn decimals_typed(cell: &TableCell) -> Option<u8> {
    let text = held_text(cell)?;
    NumberFormat::default().number(&text)?;
    let part = text.split_once('.').map_or("", |(_, part)| part);
    Some(u8::try_from(part.len()).map_or(MOST_DECIMALS, |n| n.min(MOST_DECIMALS)))
}

/// Writes what `cell` says as `change` makes its emphasis, in `face`, the
/// letters of its text style. Nothing for a cell with nothing in it, or with
/// codes of its own.
pub(crate) fn emphasize(cell: &mut TableCell, face: &Face, change: impl FnOnce(&mut Emphasis)) {
    let Some(said) = spoken(cell.text_value()).filter(|said| !said.text.is_empty()) else {
        return;
    };
    let now = said.emphasis_in(face.bold);
    let mut emphasis = now;
    change(&mut emphasis);
    if emphasis == now {
        return;
    }
    // A font its codes named stays, but its style's and the one bold brought.
    let own = said.family.filter(|name| match &face.family {
        Some(family) => *name != family,
        None => *name != FACE || !said.emphasis.bold,
    });
    let value = emphasized(&said.text, emphasis, own, face);
    let Some(content) = cell.contents.first_mut() else {
        return;
    };
    if !content.value.text.is_empty() {
        content.value.text.clone_from(&value);
    }
    content.value.formatted_value = value;
    content.geometry = None;
}

#[cfg(test)]
#[path = "cell_text_tests.rs"]
mod tests;
