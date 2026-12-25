//! What a table made from the drawing's blocks shows (ADR 0069 D9): its
//! configuration, kept with the table, and the lines it gives for the blocks
//! as they are now. The Budget panel's groups, order, numbers and amounts
//! (ADR 0028) are the same ones. `block_table_live` lays the lines in the
//! table and keeps them up to date.

use std::collections::BTreeMap;

use acadrust::objects::XRecord;

use crate::block_data::{BlockData, Currencies, keep_unknown, read_pairs, write_pairs};
use crate::document::Document;

/// A column of the table: a datum of the block, or one of the table's own.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum BlockField {
    /// 1, 2, 3… over every block.
    Number,
    /// Its place in the budget: 1.1.1.
    Item,
    /// The block itself, drawn.
    Picture,
    /// Its code.
    Code,
    /// Its type, or its name when it has none.
    Type,
    /// Its name.
    Name,
    /// Its category.
    Category,
    /// Its subcategory.
    Subcategory,
    /// Its model.
    Model,
    /// Its material.
    Material,
    /// Its supplier.
    Supplier,
    /// What it is counted by.
    Unit,
    /// How many there are.
    Quantity,
    /// What one costs.
    Cost,
    /// What all cost.
    Amount,
    /// A column the user writes in, by its number.
    Text(u32),
}

/// The fields but the free ones, by the names they are kept by, in the order
/// they are proposed.
const FIELDS: [(BlockField, &str); 15] = [
    (BlockField::Number, "number"),
    (BlockField::Item, "item"),
    (BlockField::Picture, "picture"),
    (BlockField::Code, "code"),
    (BlockField::Type, "type"),
    (BlockField::Name, "name"),
    (BlockField::Category, "category"),
    (BlockField::Subcategory, "subcategory"),
    (BlockField::Model, "model"),
    (BlockField::Material, "material"),
    (BlockField::Supplier, "supplier"),
    (BlockField::Unit, "unit"),
    (BlockField::Quantity, "quantity"),
    (BlockField::Cost, "cost"),
    (BlockField::Amount, "amount"),
];

impl BlockField {
    /// Its stable name.
    pub fn name(self) -> String {
        if let Self::Text(number) = self {
            return format!("text{number}");
        }
        FIELDS
            .iter()
            .find(|(field, _)| *field == self)
            .map_or_else(String::new, |(_, name)| (*name).to_owned())
    }

    /// The one with that name.
    pub fn named(name: &str) -> Option<Self> {
        if let Some(number) = name.strip_prefix("text") {
            return number.parse().ok().map(Self::Text);
        }
        FIELDS
            .iter()
            .find(|(_, known)| *known == name)
            .map(|(field, _)| *field)
    }

    /// Where its cells have what they hold, in the middle: 4 at the left, 5,
    /// or 6 at the right, as MTEXT's.
    pub(crate) fn alignment(self) -> i32 {
        match self {
            Self::Number | Self::Picture | Self::Code | Self::Unit | Self::Quantity => 5,
            Self::Cost | Self::Amount => 6,
            _ => 4,
        }
    }
}

/// A set of names something is kept by.
macro_rules! kept_by_name {
    ($type:ident { $($variant:ident = $name:literal),+ $(,)? }) => {
        impl $type {
            /// Its stable name.
            pub fn name(self) -> &'static str {
                match self { $(Self::$variant => $name),+ }
            }

            /// The one with that name.
            pub fn named(name: &str) -> Option<Self> {
                match name { $($name => Some(Self::$variant),)+ _ => None }
            }
        }
    };
}

/// What the rows are grouped by.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum BlockGrouping {
    /// By category, and within it by subcategory, as the budget.
    #[default]
    Subcategories,
    /// By category.
    Category,
    /// By subcategory.
    Subcategory,
    /// By material.
    Material,
    /// By supplier.
    Supplier,
    /// In no groups.
    None,
}
kept_by_name!(BlockGrouping {
    Subcategories = "subcategories",
    Category = "category",
    Subcategory = "subcategory",
    Material = "material",
    Supplier = "supplier",
    None = "none",
});

/// What the rows of a group are in order of.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum BlockOrder {
    /// Type, then code and name, as the budget.
    #[default]
    Type,
    /// Code.
    Code,
    /// Quantity, the most first.
    Quantity,
    /// Cost, the most first.
    Cost,
    /// The user's own.
    Hand,
}
kept_by_name!(BlockOrder {
    Type = "type",
    Code = "code",
    Quantity = "quantity",
    Cost = "cost",
    Hand = "hand",
});

/// Where the blocks without a cost go.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum Costless {
    /// Together at the end, as the budget.
    #[default]
    Apart,
    /// With the others.
    With,
    /// Nowhere.
    Out,
}
kept_by_name!(Costless {
    Apart = "apart",
    With = "with",
    Out = "out",
});

/// A column of the table: its field, its heading, and its width in heights
/// of the table's text.
#[derive(Clone, Debug, PartialEq)]
pub struct BlockColumn {
    /// What it shows.
    pub field: BlockField,
    /// What its heading says.
    pub heading: String,
    /// How wide it is.
    pub width: f64,
}

impl BlockColumn {
    /// A column for `field`.
    pub fn new(field: BlockField, heading: &str, width: f64) -> Self {
        Self {
            field,
            heading: heading.to_owned(),
            width,
        }
    }
}

/// How a table made from the drawing's blocks is made.
#[derive(Clone, Debug, PartialEq)]
pub struct BlockTable {
    /// What its title says.
    pub title: String,
    /// Its columns.
    pub columns: Vec<BlockColumn>,
    /// What its rows are grouped by.
    pub grouping: BlockGrouping,
    /// What they are in order of within a group.
    pub order: BlockOrder,
    /// The blocks in the user's order.
    pub blocks: Vec<String>,
    /// The groups in the user's order: each its name in lower case, one
    /// within another after that one's and a slash (`doors/wooden`).
    pub groups: Vec<String>,
    /// Whether each group has a heading.
    pub headings: bool,
    /// Whether each group has its subtotal.
    pub subtotals: bool,
    /// Whether it has a total.
    pub total: bool,
    /// Where the blocks without a cost go.
    pub costless: Costless,
    /// Blocks taken out.
    pub hidden: Vec<String>,
    /// Blocks shown though the drawing places none.
    pub added: Vec<String>,
    /// Categories taken out.
    pub skipped: Vec<String>,
    /// How high its pictures' rows are, in heights of its text.
    pub picture: f64,
    /// How many quarters of a turn its pictures are turned.
    pub turn: u8,
    /// The words it writes, by what they are for ([`LABELS`]), in the
    /// language it was made in.
    pub labels: BTreeMap<String, String>,
}

impl Default for BlockTable {
    fn default() -> Self {
        Self {
            title: String::new(),
            columns: Vec::new(),
            grouping: BlockGrouping::default(),
            order: BlockOrder::default(),
            blocks: Vec::new(),
            groups: Vec::new(),
            headings: true,
            subtotals: true,
            total: true,
            costless: Costless::default(),
            hidden: Vec::new(),
            added: Vec::new(),
            skipped: Vec::new(),
            picture: 3.0,
            turn: 0,
            labels: BTreeMap::new(),
        }
    }
}

/// The words a table writes, by what they are for, and what they say when
/// it was given none.
pub const LABELS: [(&str, &str); 8] = [
    ("subtotal", "Subtotal"),
    ("total", "Total"),
    ("each", "each"),
    ("no_cost", "Without cost"),
    ("no_category", "No category"),
    ("no_subcategory", "No subcategory"),
    ("no_material", "No material"),
    ("no_supplier", "No supplier"),
];

/// A table's configuration with its rows and its text's height as they were
/// last laid.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Laid {
    pub(crate) config: BlockTable,
    /// What each row is, by its [`Line::key`]; empty for one the user added.
    pub(crate) rows: Vec<String>,
    /// The height of its data rows' text.
    pub(crate) text: f64,
}

/// The names of its pairs, for keeping the others.
const NAMES: [&str; 18] = [
    "title",
    "column",
    "heading",
    "width",
    "grouping",
    "order",
    "block",
    "group",
    "headings",
    "subtotals",
    "total",
    "costless",
    "hidden",
    "added",
    "skipped",
    "picture",
    "turn",
    "row",
];
const TEXT_NAME: &str = "text";
const LABEL_NAME: &str = "label.";

impl Laid {
    /// What `xrecord` says; None when it is no such configuration.
    pub(crate) fn read(xrecord: &XRecord) -> Option<Self> {
        let (_, pairs) = read_pairs(xrecord)?;
        let mut config = BlockTable::default();
        let (mut rows, mut text) = (Vec::new(), None);
        let size = |v: &str| v.parse::<f64>().ok().filter(|v| v.is_finite() && *v > 0.0);
        for (name, value) in pairs {
            match name.as_str() {
                "title" => config.title = value,
                "column" => config.columns.push(BlockColumn {
                    field: BlockField::named(&value)?,
                    heading: String::new(),
                    width: 1.0,
                }),
                "heading" => config.columns.last_mut()?.heading = value,
                "width" => config.columns.last_mut()?.width = size(&value)?,
                "grouping" => config.grouping = BlockGrouping::named(&value)?,
                "order" => config.order = BlockOrder::named(&value)?,
                "block" => config.blocks.push(value),
                "group" => config.groups.push(value),
                "headings" => config.headings = value == "1",
                "subtotals" => config.subtotals = value == "1",
                "total" => config.total = value == "1",
                "costless" => config.costless = Costless::named(&value)?,
                "hidden" => config.hidden.push(value),
                "added" => config.added.push(value),
                "skipped" => config.skipped.push(value),
                "picture" => config.picture = size(&value)?,
                "turn" => config.turn = value.parse::<u8>().ok()? % 4,
                "row" => rows.push(value),
                TEXT_NAME => text = size(&value),
                other => {
                    if let Some(label) = other.strip_prefix(LABEL_NAME) {
                        config.labels.insert(label.to_owned(), value);
                    }
                }
            }
        }
        (!config.columns.is_empty()).then_some(Self {
            config,
            rows,
            text: text?,
        })
    }

    /// Writes it in `xrecord`, whose pairs of a later version are kept.
    pub(crate) fn write(&self, xrecord: &mut XRecord) {
        let kept: Vec<_> = keep_unknown(xrecord, &NAMES)
            .into_iter()
            .filter(|(name, _)| name != TEXT_NAME && !name.starts_with(LABEL_NAME))
            .collect();
        let config = &self.config;
        let mut pairs: Vec<(String, String)> = Vec::new();
        let mut put = |name: &str, value: String| pairs.push((name.to_owned(), value));
        let on = |v: bool| if v { "1" } else { "0" }.to_owned();
        put("title", config.title.clone());
        for column in &config.columns {
            put("column", column.field.name());
            put("heading", column.heading.clone());
            put("width", column.width.to_string());
        }
        put("grouping", config.grouping.name().to_owned());
        put("order", config.order.name().to_owned());
        put("headings", on(config.headings));
        put("subtotals", on(config.subtotals));
        put("total", on(config.total));
        put("costless", config.costless.name().to_owned());
        put("picture", config.picture.to_string());
        put("turn", config.turn.to_string());
        put(TEXT_NAME, self.text.to_string());
        for (name, values) in [
            ("block", &config.blocks),
            ("group", &config.groups),
            ("hidden", &config.hidden),
            ("added", &config.added),
            ("skipped", &config.skipped),
            ("row", &self.rows),
        ] {
            for value in values {
                put(name, value.clone());
            }
        }
        for (name, value) in &config.labels {
            put(&format!("{LABEL_NAME}{name}"), value.clone());
        }
        write_pairs(xrecord, pairs.into_iter().chain(kept));
    }

    /// Follows block `old`, now called `new`; whether anything was its.
    pub(crate) fn rename_block(&mut self, old: &str, new: &str) -> bool {
        let mut changed = false;
        let config = &mut self.config;
        for names in [&mut config.blocks, &mut config.hidden, &mut config.added] {
            for name in names.iter_mut().filter(|n| n.eq_ignore_ascii_case(old)) {
                new.clone_into(name);
                changed = true;
            }
        }
        let was = block_key(old);
        for row in self
            .rows
            .iter_mut()
            .filter(|r| r.eq_ignore_ascii_case(&was))
        {
            *row = block_key(new);
            changed = true;
        }
        changed
    }
}

fn block_key(name: &str) -> String {
    format!("block:{name}")
}

/// A block as a line shows it.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct BlockLine {
    /// Its name.
    pub(crate) name: String,
    pub(crate) data: BlockData,
    pub(crate) quantity: u64,
    /// Its place among all of them, from 1.
    pub(crate) number: usize,
    /// Its place in the budget; empty for one apart for having no cost.
    pub(crate) item: String,
}

/// What a line of the table is.
#[derive(Clone, Debug, PartialEq)]
pub(crate) enum LineKind {
    Title,
    Header,
    /// A group's heading: its item number and its name.
    Heading {
        item: String,
        name: String,
    },
    Block(Box<BlockLine>),
    /// A subtotal or a total: what it says, and its amount.
    Sum {
        says: String,
        amount: String,
    },
}

/// A line of the table, and what tells it from the others from one time to
/// the next.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct Line {
    pub(crate) key: String,
    /// The group it is in, as [`BlockTable::groups`] names them, a
    /// heading's the one around its own; empty in none, `?` in that of the
    /// blocks without a cost.
    pub(crate) group: String,
    pub(crate) kind: LineKind,
}

/// What a row of a table made from the blocks is, for the window that
/// configures it.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SampleRowKind {
    /// The title.
    Title,
    /// The columns' headings.
    Header,
    /// A group's heading.
    Heading,
    /// A block.
    Block,
    /// A subtotal or a total.
    Sum,
    /// One the user added.
    Own,
}
kept_by_name!(SampleRowKind {
    Title = "title",
    Header = "header",
    Heading = "heading",
    Block = "block",
    Sum = "sum",
    Own = "own",
});

impl Line {
    /// What it is, and which: a block's name, a group as
    /// [`BlockTable::groups`] names it.
    pub(crate) fn which(&self) -> (SampleRowKind, &str) {
        match &self.kind {
            LineKind::Title => (SampleRowKind::Title, ""),
            LineKind::Header => (SampleRowKind::Header, ""),
            LineKind::Heading { .. } => {
                let name = self.key.strip_prefix(HEADING).unwrap_or_default();
                (SampleRowKind::Heading, name)
            }
            LineKind::Block(block) => (SampleRowKind::Block, &block.name),
            LineKind::Sum { .. } => (SampleRowKind::Sum, ""),
        }
    }
}

/// How the key of a group's heading starts.
pub(crate) const HEADING: &str = "heading:";

/// A name as names are compared: without the spaces around it, ignoring case.
fn folded(name: &str) -> String {
    name.trim().to_lowercase()
}

/// A Latin letter without its accent.
pub(crate) fn unaccented(c: char) -> char {
    match c {
        'à' | 'á' | 'â' | 'ã' | 'ä' | 'å' => 'a',
        'ç' => 'c',
        'è' | 'é' | 'ê' | 'ë' => 'e',
        'ì' | 'í' | 'î' | 'ï' => 'i',
        'ñ' => 'n',
        'ò' | 'ó' | 'ô' | 'õ' | 'ö' => 'o',
        'ù' | 'ú' | 'û' | 'ü' => 'u',
        'ý' | 'ÿ' => 'y',
        other => other,
    }
}

/// A part of a code: a number, before any word, or a word.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub(crate) enum Part {
    /// How many digits it has without its leading zeros, and those digits.
    Number(usize, String),
    Word(String),
}

/// `code` as its words and numbers, so that P2 goes before P10.
pub(crate) fn natural(code: &str) -> Vec<Part> {
    let mut parts = Vec::new();
    let mut run = String::new();
    let mut digits = false;
    let mut close = |run: &mut String, digits: bool| {
        if run.is_empty() {
            return;
        }
        let part = std::mem::take(run);
        parts.push(if digits {
            let plain = part.trim_start_matches('0').to_owned();
            Part::Number(plain.len(), plain)
        } else {
            Part::Word(part)
        });
    };
    for c in folded(code).chars().map(unaccented) {
        if c.is_ascii_digit() != digits {
            close(&mut run, digits);
            digits = c.is_ascii_digit();
        }
        run.push(c);
    }
    close(&mut run, digits);
    parts
}

/// Sums of money, by currency.
#[derive(Default)]
struct Sums(BTreeMap<String, (i128, u8)>);

impl Sums {
    fn add(&mut self, block: &BlockLine) {
        let Some(cost) = &block.data.cost else {
            return;
        };
        let units = i128::from(cost.units) * i128::from(block.quantity);
        let (sum, decimals) = self.0.entry(cost.currency.clone()).or_default();
        let raise = |from: u8, to: u8| 10_i128.pow(u32::from(to - from));
        let most = (*decimals).max(cost.decimals);
        *sum = sum.saturating_mul(raise(*decimals, most));
        *sum = sum.saturating_add(units.saturating_mul(raise(cost.decimals, most)));
        *decimals = most;
    }

    /// Each as the user reads it, the principal currency first.
    fn texts(&self, currencies: &Currencies) -> Vec<(String, String)> {
        let mut codes: Vec<&String> = self.0.keys().collect();
        codes.sort_by_key(|code| (**code != currencies.principal, *code));
        codes
            .into_iter()
            .map(|code| {
                let (units, decimals) = self.0[code];
                (code.clone(), money(currencies, units, decimals, code))
            })
            .collect()
    }
}

/// An amount as the user reads it: its currency's symbol, or its code, then
/// its digits with that currency's separators (`S/ 1,250.50`).
fn money(currencies: &Currencies, units: i128, decimals: u8, code: &str) -> String {
    let digits = format!("{units:0>width$}", width = usize::from(decimals) + 1);
    let (whole, fraction) = digits.split_at(digits.len() - usize::from(decimals));
    let (thousands, decimal) = currencies.format_of(code);
    let mut text = String::new();
    for (at, digit) in whole.chars().enumerate() {
        if at > 0 && (whole.len() - at) % 3 == 0 {
            text.push(thousands);
        }
        text.push(digit);
    }
    if !fraction.is_empty() {
        text.push(decimal);
        text.push_str(fraction);
    }
    let sign = currencies
        .get(code)
        .map(|c| c.symbol.as_str())
        .filter(|symbol| !symbol.is_empty())
        .unwrap_or(code);
    format!("{sign} {text}")
}

impl BlockLine {
    /// What its cell under `field` says; None for the picture and for the
    /// user's own text.
    pub(crate) fn says(
        &self,
        field: BlockField,
        config: &BlockTable,
        currencies: &Currencies,
    ) -> Option<String> {
        let data = &self.data;
        let trimmed = |text: &str| text.trim().to_owned();
        let cost = |times: u64| {
            data.cost.as_ref().map_or_else(String::new, |cost| {
                let units = i128::from(cost.units) * i128::from(times);
                money(currencies, units, cost.decimals, &cost.currency)
            })
        };
        Some(match field {
            BlockField::Picture | BlockField::Text(_) => return None,
            BlockField::Number => self.number.to_string(),
            BlockField::Item => self.item.clone(),
            BlockField::Code => trimmed(&data.code),
            BlockField::Type => self.kind().to_owned(),
            BlockField::Name => self.name.clone(),
            BlockField::Category => trimmed(&data.category),
            BlockField::Subcategory => trimmed(&data.subcategory),
            BlockField::Model => trimmed(&data.model),
            BlockField::Material => trimmed(&data.material),
            BlockField::Supplier => trimmed(&data.supplier),
            BlockField::Unit => config.label("each").to_owned(),
            BlockField::Quantity => self.quantity.to_string(),
            BlockField::Cost => cost(1),
            BlockField::Amount => cost(self.quantity),
        })
    }

    /// Its type, or its name when it has none.
    fn kind(&self) -> &str {
        let kind = self.data.kind.trim();
        if kind.is_empty() { &self.name } else { kind }
    }

    /// The datum `grouping` groups it by, at the first level or the second.
    fn group(&self, grouping: BlockGrouping, second: bool) -> &str {
        let data = &self.data;
        match grouping {
            BlockGrouping::Subcategories if !second => &data.category,
            BlockGrouping::Subcategories | BlockGrouping::Subcategory => &data.subcategory,
            BlockGrouping::Category => &data.category,
            BlockGrouping::Material => &data.material,
            BlockGrouping::Supplier => &data.supplier,
            BlockGrouping::None => "",
        }
        .trim()
    }
}

/// A group in order: the named ones, the one without a name, the one without
/// a cost; then as the user placed them; then by name.
type GroupKey = (u8, usize, String);

impl BlockTable {
    /// The word it writes for `what`.
    pub(crate) fn label(&self, what: &str) -> &str {
        let given = self.labels.get(what).filter(|text| !text.trim().is_empty());
        given.map_or_else(
            || {
                LABELS
                    .iter()
                    .find(|(name, _)| *name == what)
                    .map_or("", |(_, text)| text)
            },
            String::as_str,
        )
    }

    /// Whether it has a column for `field`.
    pub(crate) fn has(&self, field: BlockField) -> bool {
        self.columns.iter().any(|column| column.field == field)
    }

    /// `rows` in its order.
    fn sorted(&self, mut rows: Vec<BlockLine>, currencies: &Currencies) -> Vec<BlockLine> {
        let place = |block: &BlockLine| {
            let mut named = self.blocks.iter();
            named
                .position(|name| name.eq_ignore_ascii_case(&block.name))
                .unwrap_or(usize::MAX)
        };
        let code = |b: &BlockLine| (b.data.code.trim().is_empty(), natural(&b.data.code));
        rows.sort_by_cached_key(|b| (folded(b.kind()), code(b), folded(&b.name)));
        match self.order {
            BlockOrder::Type => {}
            BlockOrder::Code => rows.sort_by_cached_key(code),
            BlockOrder::Quantity => rows.sort_by_key(|b| std::cmp::Reverse(b.quantity)),
            BlockOrder::Hand => rows.sort_by_key(place),
            BlockOrder::Cost => rows.sort_by_cached_key(|b| {
                b.data.cost.as_ref().map_or_else(
                    || (2, String::new(), 0),
                    |cost| {
                        // Never compared across currencies.
                        let other = u8::from(cost.currency != currencies.principal);
                        let raise = 10_i128.pow(4 - u32::from(cost.decimals.min(4)));
                        let units = i128::from(cost.units) * raise;
                        (other, cost.currency.clone(), -units)
                    },
                )
            }),
        }
        rows
    }

    /// `rows` by the group each is in, at the first level or, within group
    /// `above`, the second, in order.
    fn grouped(
        &self,
        rows: Vec<BlockLine>,
        above: Option<&str>,
    ) -> BTreeMap<GroupKey, Vec<BlockLine>> {
        let mut groups: BTreeMap<GroupKey, Vec<BlockLine>> = BTreeMap::new();
        for block in rows {
            let apart = self.costless == Costless::Apart && block.data.cost.is_none();
            let name = folded(block.group(self.grouping, above.is_some()));
            let (rank, name) = match (apart, name.is_empty()) {
                (true, _) => (2, String::new()),
                (false, true) => (1, name),
                (false, false) => (0, name),
            };
            let full = above.map_or_else(|| name.clone(), |above| format!("{above}/{name}"));
            let place = self.groups.iter().position(|group| *group == full);
            let key = (rank, place.unwrap_or(usize::MAX), name);
            groups.entry(key).or_default().push(block);
        }
        groups
    }

    /// The name of a group, as its first block by name spells it.
    fn group_name(&self, key: &GroupKey, rows: &[BlockLine], second: bool) -> String {
        if key.0 == 2 {
            return self.label("no_cost").to_owned();
        }
        let first = rows.iter().min_by_key(|block| folded(&block.name));
        let name = first.map_or("", |block| block.group(self.grouping, second));
        if !name.is_empty() {
            return name.to_owned();
        }
        let none = match self.grouping {
            BlockGrouping::Subcategories if !second => "no_category",
            BlockGrouping::Subcategories | BlockGrouping::Subcategory => "no_subcategory",
            BlockGrouping::Category => "no_category",
            BlockGrouping::Material => "no_material",
            BlockGrouping::Supplier => "no_supplier",
            BlockGrouping::None => return String::new(),
        };
        self.label(none).to_owned()
    }

    /// The table's lines for `blocks`, in order.
    pub(crate) fn lines(&self, blocks: Vec<BlockLine>, currencies: &Currencies) -> Vec<Line> {
        let line = |key: String, group: &str, kind: LineKind| Line {
            key,
            group: group.to_owned(),
            kind,
        };
        let mut lines = vec![
            line("title".to_owned(), "", LineKind::Title),
            line("header".to_owned(), "", LineKind::Header),
        ];
        let sums_shown = self.has(BlockField::Amount);
        let mut number = 0;
        let mut total = Sums::default();
        for (at, (key, rows)) in self.grouped(blocks, None).into_iter().enumerate() {
            let apart = key.0 == 2;
            let grouped = apart || self.grouping != BlockGrouping::None;
            let group = if apart { "?" } else { key.2.as_str() };
            let name = self.group_name(&key, &rows, false);
            let item = if apart || !grouped {
                String::new()
            } else {
                (at + 1).to_string()
            };
            if grouped && self.headings {
                let kind = LineKind::Heading {
                    item: item.clone(),
                    name: name.clone(),
                };
                lines.push(line(format!("{HEADING}{group}"), "", kind));
            }
            let two = self.grouping == BlockGrouping::Subcategories
                && !apart
                && rows.iter().any(|b| !b.data.subcategory.trim().is_empty());
            let parts = if two {
                self.grouped(rows, Some(group))
            } else {
                BTreeMap::from([(key.clone(), rows)])
            };
            let mut subtotal = Sums::default();
            for (part_at, (part, rows)) in parts.into_iter().enumerate() {
                let within = format!("{group}/{}", part.2);
                let part_name = self.group_name(&part, &rows, two);
                let part_item = if two {
                    format!("{item}.{}", part_at + 1)
                } else {
                    item.clone()
                };
                if two && self.headings {
                    let kind = LineKind::Heading {
                        item: part_item.clone(),
                        name: part_name.clone(),
                    };
                    lines.push(line(format!("{HEADING}{within}"), group, kind));
                }
                let mut sums = Sums::default();
                for (row_at, mut block) in self.sorted(rows, currencies).into_iter().enumerate() {
                    number += 1;
                    block.number = number;
                    block.item = match (apart, part_item.is_empty()) {
                        (true, _) => String::new(),
                        (false, true) => (row_at + 1).to_string(),
                        (false, false) => format!("{part_item}.{}", row_at + 1),
                    };
                    for sum in [&mut sums, &mut subtotal, &mut total] {
                        sum.add(&block);
                    }
                    let own = if two { &within } else { group };
                    let key = block_key(&block.name);
                    lines.push(line(key, own, LineKind::Block(block.into())));
                }
                if two && self.subtotals && sums_shown {
                    for (code, amount) in sums.texts(currencies) {
                        let says = format!("{} {part_name}", self.label("subtotal"));
                        let key = format!("subtotal:{within}:{code}");
                        lines.push(line(key, &within, LineKind::Sum { says, amount }));
                    }
                }
            }
            if grouped && !apart && self.subtotals && sums_shown {
                for (code, amount) in subtotal.texts(currencies) {
                    let says = format!("{} {name}", self.label("subtotal"));
                    let key = format!("subtotal:{group}:{code}");
                    lines.push(line(key, group, LineKind::Sum { says, amount }));
                }
            }
        }
        if self.total && sums_shown {
            for (code, amount) in total.texts(currencies) {
                let says = self.label("total").to_owned();
                let key = format!("total:{code}");
                lines.push(line(key, "", LineKind::Sum { says, amount }));
            }
        }
        lines
    }
}

impl Document {
    /// The blocks `config` shows, as they are now, in no order.
    pub(crate) fn blocks_shown(&self, config: &BlockTable) -> Vec<BlockLine> {
        let within = |names: &[String], name: &str| {
            names.iter().any(|known| known.eq_ignore_ascii_case(name))
        };
        let mut quantities = self.block_quantities();
        if !config.added.is_empty() {
            for name in self.block_names() {
                if within(&config.added, &name) {
                    quantities.entry(name).or_insert(0);
                }
            }
        }
        let skipped: Vec<String> = config.skipped.iter().map(|c| folded(c)).collect();
        let mut data = self.blocks_data();
        quantities
            .into_iter()
            .filter(|(name, _)| !within(&config.hidden, name))
            .map(|(name, quantity)| BlockLine {
                data: data.remove(&name).unwrap_or_default(),
                name,
                quantity,
                number: 0,
                item: String::new(),
            })
            .filter(|block| !skipped.contains(&folded(&block.data.category)))
            .filter(|block| config.costless != Costless::Out || block.data.cost.is_some())
            .collect()
    }
}
