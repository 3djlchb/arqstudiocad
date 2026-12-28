//! Plot style tables, AutoCAD's `.ctb` (ADR 0074 D2): what each of the 255
//! index colors is plotted as, read and written.
//!
//! The file is a heading of 60 bytes (what it is, a checksum and two
//! lengths) and a text compressed with zlib:
//!
//! ```text
//! description="
//! …
//! aci_table{
//!  0="Color_1
//! }
//! plot_style{
//!  0{
//!   name="Color_1
//!   color=-1
//!   …
//!  }
//! }
//! custom_lineweight_table{
//!  0=0
//!  1=0.05
//! }
//! ```
//!
//! What a style says is kept as the file writes it, in its order, so that a
//! table read and written again still says what we do not use.

use std::io::{Read as _, Write as _};

use flate2::Compression;
use flate2::read::ZlibDecoder;
use flate2::write::ZlibEncoder;

use crate::lineweights::Lineweight;
use crate::plot_style_lines::{PlotLine, PlotStyleValue};

/// How a `.ctb` starts: what it is, and that it is compressed with zlib.
const HEADING: &[u8; 48] = b"PIAFILEVERSION_2.0,CTBVER1,compress\r\npmzlibcodec";
/// The same of a table by names, `.stb`.
const BY_NAME: &[u8; 26] = b"PIAFILEVERSION_2.0,STBVER1";
/// The heading, the checksum and the two lengths.
const HEADING_SIZE: usize = 60;
/// The longest text read: hundreds of times what a table is.
const LONGEST: u64 = 16 << 20;
/// How many index colors there are, from 1.
const COLORS: usize = 255;

/// The object's own color, and how else some programs write it.
const OBJECT_COLOR: i32 = -1;
const OBJECT_COLOR_ALSO: i32 = -1_006_632_961;
/// What gives a color, in the byte over its red, green and blue.
const INDEX_COLOR: u32 = 0xC3;
/// The bits of `color_policy`.
const DITHERING: i32 = 1;
const GRAYSCALE: i32 = 2;
const OWN_COLOR: i32 = 4;

/// The widths every table offers, in hundredths of a millimetre.
const WIDTHS: [u16; 27] = [
    0, 5, 9, 10, 13, 15, 18, 20, 25, 30, 35, 40, 45, 50, 53, 60, 65, 70, 80, 90, 100, 106, 120,
    140, 158, 200, 211,
];
/// What a style that changes nothing says, but for its names, in the order of
/// the files AutoCAD and ProgeCAD bring.
const PLAIN: [(&str, &str); 13] = [
    ("description", "\""),
    ("color", "-1"),
    ("color_policy", "1"),
    ("physical_pen_number", "0"),
    ("virtual_pen_number", "0"),
    ("screen", "100"),
    ("linepattern_size", "0.5"),
    ("linetype", "31"),
    ("adaptive_linetype", "TRUE"),
    ("lineweight", "0"),
    ("fill_style", "73"),
    ("end_style", "4"),
    ("join_style", "5"),
];

/// Why a file is not a plot style table we can use.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum PlotStyleProblem {
    /// It is not a plot style table.
    NotATable,
    /// It is a table by names (`.stb`), not by colors.
    ByName,
    /// It is one, and what it holds cannot be read.
    Damaged,
}

/// What each index color is plotted as.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PlotStyleTable {
    /// What it says of itself: its description and how its widths are shown.
    heading: Vec<(String, String)>,
    /// Color 1 first.
    styles: Vec<PlotStyle>,
    /// In millimetres, as the file writes them.
    widths: Vec<String>,
}

/// What one color says, as the file writes it.
#[derive(Clone, Debug, PartialEq, Eq)]
struct PlotStyle(Vec<(String, String)>);

/// How an index color is plotted.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotPen {
    /// Its red, green and blue; `None`: the object's own color.
    pub color: Option<[u8; 3]>,
    /// Whether it is turned to gray.
    pub grayscale: bool,
    /// How much ink is used, in percent: less is nearer the paper's white.
    pub screening: u8,
    /// Its width; `None`: the object's own.
    pub lineweight: Option<Lineweight>,
    /// How its lines are drawn.
    pub line: PlotLine,
}

impl PlotPen {
    /// The color an object of color `own` is plotted in, on white paper.
    pub fn ink(&self, own: [u8; 3]) -> [u8; 3] {
        let mut ink = self.color.unwrap_or(own);
        if self.grayscale {
            let [r, g, b] = ink.map(f64::from);
            ink = [(0.299 * r + 0.587 * g + 0.114 * b).round() as u8; 3];
        }
        let used = f64::from(self.screening.min(100)) / 100.0;
        ink.map(|c| (255.0 - (255.0 - f64::from(c)) * used).round() as u8)
    }
}

impl PlotStyle {
    fn plain(name: &str) -> Self {
        let name = format!("\"{name}");
        let mut said = vec![
            ("name".to_owned(), name.clone()),
            ("localized_name".to_owned(), name),
        ];
        said.extend(PLAIN.map(|(key, value)| (key.to_owned(), value.to_owned())));
        Self(said)
    }

    fn says(&self, key: &str) -> Option<&str> {
        let said = self.0.iter().find(|(k, _)| k == key);
        said.map(|(_, value)| value.as_str())
    }

    fn number(&self, key: &str) -> Option<i32> {
        self.says(key)?.trim().parse().ok()
    }

    /// Makes it say `value` of `key`, in its place or after `after`.
    fn say(&mut self, key: &str, value: String, after: &str) {
        if let Some((_, said)) = self.0.iter_mut().find(|(k, _)| k == key) {
            *said = value;
            return;
        }
        let at = self.0.iter().position(|(k, _)| k == after);
        let at = at.map_or(self.0.len(), |at| at + 1);
        self.0.insert(at, (key.to_owned(), value));
    }

    fn color(&self) -> Option<[u8; 3]> {
        let code = self.number("color")?;
        let [b, g, r, _] = code.to_le_bytes();
        (![OBJECT_COLOR, OBJECT_COLOR_ALSO].contains(&code)).then_some([r, g, b])
    }

    fn policy(&self) -> i32 {
        self.number("color_policy").unwrap_or(DITHERING)
    }

    fn set_policy(&mut self, bit: i32, on: bool) {
        let kept = self.policy() & !bit;
        let policy = if on { kept | bit } else { kept };
        self.say("color_policy", policy.to_string(), "color");
    }
}

impl Default for PlotStyleTable {
    fn default() -> Self {
        Self::plain()
    }
}

impl PlotStyleTable {
    /// The table that changes nothing: every color as the object says.
    pub fn plain() -> Self {
        let heading = [
            ("description", "\""),
            ("aci_table_available", "TRUE"),
            ("scale_factor", "1.0"),
            ("apply_factor", "FALSE"),
            ("custom_lineweight_display_units", "0"),
        ];
        Self {
            heading: heading
                .map(|(key, value)| (key.to_owned(), value.to_owned()))
                .to_vec(),
            styles: (1..=COLORS)
                .map(|n| PlotStyle::plain(&format!("Color_{n}")))
                .collect(),
            widths: WIDTHS.map(millimetres).to_vec(),
        }
    }

    /// Every color plotted in black.
    pub fn monochrome() -> Self {
        Self::plain().each(|table, color| table.set_color(color, Some([0; 3])))
    }

    /// Every color plotted in its gray.
    pub fn grayscale() -> Self {
        Self::plain().each(|table, color| table.set_grayscale(color, true))
    }

    /// Every color in its own, with `percent` of its ink.
    pub fn screened(percent: u8) -> Self {
        Self::plain().each(|table, color| table.set_screening(color, percent))
    }

    /// As offices plot: 1 to 249 in black, and the last six, which are
    /// grays, in their own color.
    pub fn office() -> Self {
        let mut table = Self::plain();
        (1..250).for_each(|color| table.set_color(color, Some([0; 3])));
        table
    }

    fn each(mut self, change: impl Fn(&mut Self, u8)) -> Self {
        (1..=255).for_each(|color| change(&mut self, color));
        self
    }

    /// What it says of itself.
    pub fn description(&self) -> &str {
        let said = self.heading.iter().find(|(key, _)| key == "description");
        said.map_or("", |(_, value)| value.strip_prefix('"').unwrap_or(value))
    }

    /// Makes it say `text` of itself, in one line.
    pub fn set_description(&mut self, text: &str) {
        let value = format!("\"{}", text.replace(['\r', '\n'], " "));
        match self.heading.iter_mut().find(|(k, _)| k == "description") {
            Some((_, said)) => *said = value,
            None => self.heading.insert(0, ("description".to_owned(), value)),
        }
    }

    /// The widths a style may have, in hundredths of a millimetre.
    pub fn widths(&self) -> Vec<u16> {
        let widths = self.widths.iter();
        widths.map(|said| hundredths(said).unwrap_or(0)).collect()
    }

    /// How the index color `color` is plotted; 0, which is none, as the
    /// object says.
    pub fn pen(&self, color: u8) -> PlotPen {
        let style = usize::from(color).checked_sub(1);
        let Some(style) = style.and_then(|at| self.styles.get(at)) else {
            return PlotPen {
                color: None,
                grayscale: false,
                screening: 100,
                lineweight: None,
                line: PlotLine::default(),
            };
        };
        // 0 is the object's width; what follows, the table's from its first.
        let width = style.number("lineweight").unwrap_or(0) - 1;
        let width = usize::try_from(width)
            .ok()
            .and_then(|at| self.widths.get(at));
        PlotPen {
            color: style.color(),
            grayscale: style.policy() & GRAYSCALE != 0,
            screening: style.number("screen").unwrap_or(100).clamp(0, 100) as u8,
            lineweight: width
                .and_then(|said| hundredths(said))
                .map(Lineweight::Hundredths),
            line: PlotLine::said(
                style.number("linetype").unwrap_or(-1),
                style.number("end_style").unwrap_or(-1),
                style.number("join_style").unwrap_or(-1),
                self.linetype_scale().unwrap_or(1.0),
            ),
        }
    }

    /// What it says of `color`; what it does not say, as one that changes
    /// nothing. A pen the file says is not one is the first there is.
    pub fn value(&self, color: u8, value: PlotStyleValue) -> i32 {
        let style = usize::from(color).checked_sub(1);
        let style = style.and_then(|at| self.styles.get(at));
        let plain = || {
            let said = PLAIN.iter().find(|(key, _)| *key == value.key());
            said.map_or("", |(_, value)| value)
        };
        let said = style.and_then(|style| style.says(value.key()));
        let read = |said: &str| match said.trim() {
            "TRUE" => Some(1),
            "FALSE" => Some(0),
            number => number.parse::<i32>().ok(),
        };
        let number = said.and_then(read).or_else(|| read(plain())).unwrap_or(0);
        let number = match value {
            PlotStyleValue::Grayscale => i32::from(number & GRAYSCALE != 0),
            PlotStyleValue::Dithering => i32::from(number & DITHERING != 0),
            _ => number,
        };
        if value.holds(number) {
            number
        } else {
            read(plain()).unwrap_or(0)
        }
    }

    /// Makes it say `number` of `color`; whether it can be.
    #[must_use]
    pub fn set_value(&mut self, color: u8, value: PlotStyleValue, number: i32) -> bool {
        if !value.holds(number) {
            return false;
        }
        let Some(style) = self.style_mut(color) else {
            return false;
        };
        match value {
            PlotStyleValue::Grayscale => style.set_policy(GRAYSCALE, number != 0),
            PlotStyleValue::Dithering => style.set_policy(DITHERING, number != 0),
            PlotStyleValue::Adaptive => {
                let said = if number == 0 { "FALSE" } else { "TRUE" };
                style.say(value.key(), said.to_owned(), "linetype");
            }
            _ => {
                let at = PLAIN.iter().position(|(key, _)| *key == value.key());
                let after = at.map_or("description", |at| PLAIN[at.saturating_sub(1)].0);
                style.say(value.key(), number.to_string(), after);
            }
        }
        true
    }

    /// Plots `color` as the object says in everything.
    pub fn reset(&mut self, color: u8) {
        let Some(style) = self.style_mut(color) else {
            return;
        };
        for (key, value) in &PLAIN[1..] {
            style.say(key, (*value).to_owned(), "description");
        }
        style.0.retain(|(key, _)| key != "mode_color");
    }

    /// How many times as long it makes the linetypes that are not ISO's;
    /// `None`: it leaves them.
    pub fn linetype_scale(&self) -> Option<f64> {
        let said = |wanted: &str| {
            let said = self.heading.iter().find(|(key, _)| key == wanted);
            said.map(|(_, value)| value.trim())
        };
        if said("apply_factor")? != "TRUE" {
            return None;
        }
        let factor = said("scale_factor")?.parse::<f64>().ok()?;
        (factor.is_finite() && factor > 0.0).then_some(factor)
    }

    /// Makes those linetypes `factor` times as long, or leaves them.
    pub fn set_linetype_scale(&mut self, factor: Option<f64>) {
        let apply = if factor.is_some() { "TRUE" } else { "FALSE" };
        if let Some(factor) = factor {
            self.set_heading("scale_factor", factor.to_string());
        }
        self.set_heading("apply_factor", apply.to_owned());
    }

    fn set_heading(&mut self, key: &str, value: String) {
        match self.heading.iter_mut().find(|(k, _)| k == key) {
            Some((_, said)) => *said = value,
            None => self.heading.push((key.to_owned(), value)),
        }
    }

    fn style_mut(&mut self, color: u8) -> Option<&mut PlotStyle> {
        self.styles.get_mut(usize::from(color).checked_sub(1)?)
    }

    /// Plots `color` in `rgb`, or in the object's own.
    pub fn set_color(&mut self, color: u8, rgb: Option<[u8; 3]>) {
        let Some(style) = self.style_mut(color) else {
            return;
        };
        let code = rgb.map_or(OBJECT_COLOR, |[r, g, b]| {
            u32::from_be_bytes([INDEX_COLOR as u8, r, g, b]).cast_signed()
        });
        // White says "the object's" in that way; as a true color it is white.
        let code = if code == OBJECT_COLOR_ALSO {
            0xC2FF_FFFF_u32.cast_signed()
        } else {
            code
        };
        style.say("color", code.to_string(), "description");
        match rgb {
            Some(_) => style.say("mode_color", code.to_string(), "color"),
            None => style.0.retain(|(key, _)| key != "mode_color"),
        }
        style.set_policy(OWN_COLOR, rgb.is_some());
    }

    /// Makes `widths`, in hundredths of a millimetre, those it offers, and
    /// leaves each color the one it has; whether it can: none that a color
    /// has may be missing.
    #[must_use]
    pub fn set_widths(&mut self, widths: &[u16]) -> bool {
        let mut widths = widths.to_vec();
        widths.sort_unstable();
        widths.dedup();
        let used: Vec<Option<u16>> = (1..=255)
            .map(|color| match self.pen(color).lineweight {
                Some(Lineweight::Hundredths(width)) => Some(width),
                _ => None,
            })
            .collect();
        if used.iter().flatten().any(|width| !widths.contains(width)) {
            return false;
        }
        self.widths = widths.into_iter().map(millimetres).collect();
        for (color, width) in (1..=255).zip(used) {
            self.set_width(color, width);
        }
        true
    }

    /// Plots `color` in gray, or not.
    pub fn set_grayscale(&mut self, color: u8, gray: bool) {
        if let Some(style) = self.style_mut(color) {
            style.set_policy(GRAYSCALE, gray);
        }
    }

    /// Plots `color` with `percent` of its ink.
    pub fn set_screening(&mut self, color: u8, percent: u8) {
        if let Some(style) = self.style_mut(color) {
            style.say("screen", percent.min(100).to_string(), "color_policy");
        }
    }

    /// Plots `color` as wide as `width` hundredths of a millimetre, or as
    /// the object says. A width the table does not have is added to it.
    pub fn set_width(&mut self, color: u8, width: Option<u16>) {
        let at = width.map_or(0, |width| {
            let same = |said: &String| hundredths(said) == Some(width);
            1 + self.widths.iter().position(same).unwrap_or_else(|| {
                self.widths.push(millimetres(width));
                self.widths.len() - 1
            })
        });
        if let Some(style) = self.style_mut(color) {
            style.say("lineweight", at.to_string(), "adaptive_linetype");
        }
    }

    /// The table `file`, the bytes of a `.ctb`, holds. A color it says
    /// nothing of is plotted as the object says.
    pub fn read(file: &[u8]) -> Result<Self, PlotStyleProblem> {
        if file.starts_with(BY_NAME) {
            return Err(PlotStyleProblem::ByName);
        }
        if !file.starts_with(HEADING) {
            return Err(PlotStyleProblem::NotATable);
        }
        // The checksum is not looked at: one in four of the tables read,
        // which their own programs take, has it wrong.
        let packed = file.get(HEADING_SIZE..).ok_or(PlotStyleProblem::Damaged)?;
        let mut text = Vec::new();
        let read = ZlibDecoder::new(packed)
            .take(LONGEST)
            .read_to_end(&mut text);
        if read.is_err() || text.len() as u64 == LONGEST {
            return Err(PlotStyleProblem::Damaged);
        }
        Self::parse(&decoded(text)).ok_or(PlotStyleProblem::Damaged)
    }

    /// The table a text says; `None` when it says no style.
    fn parse(text: &str) -> Option<Self> {
        let mut table = Self::plain();
        table.heading.clear();
        let mut widths = Vec::new();
        let mut any = false;
        // Where a line is: the sections open around it.
        let mut within: Vec<&str> = Vec::new();
        for line in text.lines() {
            let line = line.trim_start().trim_end_matches(['\0', '\r']);
            if line == "}" {
                within.pop();
                continue;
            }
            // A text starts with a quote, and nothing closes it.
            let Some((key, value)) = line.split_once('=') else {
                if let Some(name) = line.strip_suffix('{') {
                    within.push(name);
                    if let ["plot_style", at] = within[..]
                        && let Some(style) = table.style_at(at)
                    {
                        style.0.clear();
                        any = true;
                    }
                }
                continue;
            };
            let said = (key.to_owned(), value.to_owned());
            match within[..] {
                [] => table.heading.push(said),
                ["plot_style", at] => {
                    if let Some(style) = table.style_at(at) {
                        style.0.push(said);
                    }
                }
                ["custom_lineweight_table"] => {
                    hundredths(value)?;
                    widths.push(said.1);
                }
                _ => {}
            }
        }
        if !widths.is_empty() {
            table.widths = widths;
        }
        any.then_some(table)
    }

    fn style_at(&mut self, at: &str) -> Option<&mut PlotStyle> {
        self.styles.get_mut(at.parse::<usize>().ok()?)
    }

    /// The bytes of its `.ctb`.
    pub fn file(&self) -> Vec<u8> {
        let text = encoded(&self.text());
        let mut packer = ZlibEncoder::new(Vec::new(), Compression::default());
        packer
            .write_all(&text)
            .expect("writing to memory cannot fail");
        let packed = packer.finish().expect("writing to memory cannot fail");
        let mut file = Vec::with_capacity(HEADING_SIZE + packed.len());
        file.extend_from_slice(HEADING);
        for number in [adler32(&packed), text.len() as u32, packed.len() as u32] {
            file.extend_from_slice(&number.to_le_bytes());
        }
        file.extend_from_slice(&packed);
        file
    }

    fn text(&self) -> String {
        let mut text = String::new();
        let mut line = |depth: usize, parts: &[&str]| {
            text.extend(std::iter::repeat_n(' ', depth));
            text.extend(parts.iter().copied());
            text.push('\n');
        };
        for (key, value) in &self.heading {
            line(0, &[key, "=", value]);
        }
        line(0, &["aci_table{"]);
        for (at, style) in self.styles.iter().enumerate() {
            let name = style.says("name").unwrap_or("\"");
            line(1, &[&at.to_string(), "=", name]);
        }
        line(0, &["}"]);
        line(0, &["plot_style{"]);
        for (at, style) in self.styles.iter().enumerate() {
            line(1, &[&at.to_string(), "{"]);
            for (key, value) in &style.0 {
                line(2, &[key, "=", value]);
            }
            line(1, &["}"]);
        }
        line(0, &["}"]);
        line(0, &["custom_lineweight_table{"]);
        for (at, width) in self.widths.iter().enumerate() {
            line(1, &[&at.to_string(), "=", width]);
        }
        line(0, &["}"]);
        // The text ends as a program in C ends one.
        text.push('\0');
        text
    }
}

/// A width of a table's list, in hundredths of a millimetre; `None` when it
/// is not one.
fn hundredths(said: &str) -> Option<u16> {
    let width: f64 = said.trim().parse().ok()?;
    (0.0..=600.0)
        .contains(&width)
        .then_some((width * 100.0).round() as u16)
}

/// A width as a table's list says it.
fn millimetres(hundredths: u16) -> String {
    (f64::from(hundredths) / 100.0).to_string()
}

/// The text of a file: UTF-8, or a byte a letter in an older one.
fn decoded(bytes: Vec<u8>) -> String {
    match String::from_utf8(bytes) {
        Ok(text) => text,
        Err(other) => other.into_bytes().into_iter().map(char::from).collect(),
    }
}

/// The bytes of `text`: a byte a letter, as the programs write it, when each
/// fits in one; else UTF-8.
fn encoded(text: &str) -> Vec<u8> {
    let bytes: Result<Vec<u8>, _> = text.chars().map(u8::try_from).collect();
    bytes.unwrap_or_else(|_| text.as_bytes().to_vec())
}

/// The checksum of the heading, zlib's own.
fn adler32(bytes: &[u8]) -> u32 {
    let (mut a, mut b) = (1_u32, 0_u32);
    for byte in bytes {
        a = (a + u32::from(*byte)) % 65_521;
        b = (b + a) % 65_521;
    }
    b << 16 | a
}

#[cfg(test)]
#[path = "plot_styles_tests.rs"]
mod tests;
