//! The predefined designs of a table (ADR 0069 D6): eight families, each in
//! any color. A design is a table style like the others, made from the one
//! the table had, so its sizes stay: every program draws it. Its rows in
//! bands, its totals and its side columns are cell styles of its own, and each
//! cell is given the one of its place, again after each change. Any table
//! style with those cell styles gives them so.

use acadrust::entities::table::{
    BorderPropertyFlags as B, BorderType, CellBorder, CellEdgeFlags as E, CellStyleType,
};
use acadrust::entities::{CellStyle, Table};
use acadrust::objects::{ObjectType, TABLE_GRID_EDGES, TableBorderType, TableStyle};
use acadrust::tables::TextStyle;
use acadrust::{CadDocument, EntityType, Handle};

use crate::block_data::{keep_unknown, read_pairs, write_pairs};
use crate::block_table::{HEADING, Laid};
use crate::cell_text::FACE;
use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};
use crate::layers::validate_name;
use crate::table_block::{Sheet, applied};
use crate::table_edit::{TableEdit, refused};
use crate::table_flow::Room;
use crate::table_formulas::lifted;
use crate::table_scale::{row_style_id, style_of};
use crate::table_style_map::{keep_map, whole};
use crate::table_style_settings::{
    CellStyleSettings, FIXED, StyleBorder, TableStyleSettings, styled,
};
use crate::table_totals::TotalRows;
use crate::translate::handle;

/// Where a table style says which design it is.
const DESIGN_KEY: &str = "ARQSTUDIOCAD_DESIGN";
/// Where a table says which parts of its design it shows.
const OPTIONS_KEY: &str = "ARQSTUDIOCAD_TABLELOOK";

/// The bit of a text style's font that says its letters are thick.
pub(crate) const BOLD: i32 = 0x0200_0000;

type Rgb = [u8; 3];
const BLACK: Rgb = [0; 3];
const WHITE: Rgb = [255; 3];
/// The text over a light color.
const INK: Rgb = [0x16; 3];
/// The black of the designs: their lines and texts of it are drawn as the
/// table's, which is seen on any background.
const DESIGN_BLACK: Rgb = [0x26; 3];
const BAND_GRAY: Rgb = [0xD9; 3];

/// How a design uses its color.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum DesignFamily {
    /// Pale bands between two lines.
    Light1,
    /// The header filled, a line under each row.
    Light2,
    /// Pale bands within a grid.
    Light3,
    /// The header filled, pale bands and thin lines.
    Medium1,
    /// The header and the side columns filled, white lines.
    Medium2,
    /// The header and the side columns filled, gray bands.
    Medium3,
    /// Everything filled, the header black.
    Dark1,
    /// The header dark, no lines.
    Dark2,
}

impl DesignFamily {
    /// All of them.
    pub const ALL: [Self; 8] = [
        Self::Light1,
        Self::Light2,
        Self::Light3,
        Self::Medium1,
        Self::Medium2,
        Self::Medium3,
        Self::Dark1,
        Self::Dark2,
    ];

    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Light1 => "light1",
            Self::Light2 => "light2",
            Self::Light3 => "light3",
            Self::Medium1 => "medium1",
            Self::Medium2 => "medium2",
            Self::Medium3 => "medium3",
            Self::Dark1 => "dark1",
            Self::Dark2 => "dark2",
        }
    }

    /// The one with that name.
    pub fn named(name: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|family| family.name() == name)
    }
}

/// A design: a family in a color.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub struct TableDesign {
    /// How it uses its color.
    pub family: DesignFamily,
    /// Its color: red, green and blue.
    pub color: [u8; 3],
}

/// Which parts of its design a table shows.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DesignOptions {
    /// Its header apart from the data.
    pub header: bool,
    /// Its rows in bands.
    pub bands: bool,
    /// Its columns in bands.
    pub columns: bool,
    /// Its first column apart.
    pub first: bool,
    /// Its last column apart.
    pub last: bool,
}

impl Default for DesignOptions {
    fn default() -> Self {
        Self {
            header: true,
            bands: true,
            columns: false,
            first: false,
            last: false,
        }
    }
}

impl DesignOptions {
    const NAMES: [&str; 5] = ["header", "bands", "columns", "first", "last"];

    fn values(&mut self) -> [&mut bool; 5] {
        [
            &mut self.header,
            &mut self.bands,
            &mut self.columns,
            &mut self.first,
            &mut self.last,
        ]
    }
}

/// The design of a table, as the Table Editor shows it.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct TableLook {
    /// Its design, when its table style is one.
    pub design: Option<TableDesign>,
    /// The table style it had before it, which it goes back to.
    pub base: Option<String>,
    /// Which parts it shows; None when its table style has no such cell
    /// styles.
    pub options: Option<DesignOptions>,
}

/// A row of a design drawn small.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DesignRow {
    /// Its fill.
    pub fill: Option<Color>,
    /// The color of its text.
    pub ink: Color,
    /// The line over it.
    pub line: Option<Color>,
}

/// A design drawn small, for its gallery: a header and four rows.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DesignThumb {
    /// Its rows.
    pub rows: Vec<DesignRow>,
    /// The lines between its columns.
    pub grid: Option<Color>,
}

/// The place of a cell in a design.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Role {
    Title,
    Header,
    /// Data in no band.
    Data,
    Band1,
    Band2,
    /// The first or the last column, in no band and in each.
    Side,
    Side1,
    Side2,
    Subtotal,
    Total,
}

impl Role {
    /// Those that are cell styles of their own.
    const OWN: [Self; 7] = [
        Self::Band1,
        Self::Band2,
        Self::Side,
        Self::Side1,
        Self::Side2,
        Self::Subtotal,
        Self::Total,
    ];

    /// The name of its cell style.
    fn name(self) -> &'static str {
        match self {
            Self::Title => "_TITLE",
            Self::Header => "_HEADER",
            Self::Data => "_DATA",
            Self::Band1 => "Band 1",
            Self::Band2 => "Band 2",
            Self::Side => "Side Column",
            Self::Side1 => "Side Column Band 1",
            Self::Side2 => "Side Column Band 2",
            Self::Subtotal => "Subtotal",
            Self::Total => "Total",
        }
    }
}

/// How the cells of a role are painted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Paint {
    fill: Option<Rgb>,
    /// The color of their texts; the table's with None.
    ink: Option<Rgb>,
    bold: bool,
}

/// The lines of a design; None for one that is not drawn.
struct Rules {
    /// Between two rows of data.
    rows: Option<Color>,
    /// Between two columns.
    columns: Option<Color>,
    /// Round the table.
    outline: Option<Color>,
    /// Under the header and over the total.
    header: Option<Color>,
    /// At the top and the foot, when there is no outline.
    ends: Option<Color>,
}

/// `from` as much on its way to `to` as `part` says.
pub(crate) fn mix(from: Rgb, to: Rgb, part: f64) -> Rgb {
    std::array::from_fn(|i| {
        let (a, b) = (f64::from(from[i]), f64::from(to[i]));
        (a + (b - a) * part).round() as u8
    })
}

pub(crate) fn tint(color: Rgb, part: f64) -> Rgb {
    mix(color, WHITE, part)
}

fn shade(color: Rgb, part: f64) -> Rgb {
    mix(color, BLACK, part)
}

/// The color a text over `fill` is read best in.
pub(crate) fn over(fill: Rgb) -> Rgb {
    let [r, g, b] = fill.map(f64::from);
    if 0.299 * r + 0.587 * g + 0.114 * b > 140.0 {
        INK
    } else {
        WHITE
    }
}

fn rgb([r, g, b]: Rgb) -> Color {
    Color::Rgb { r, g, b }
}

impl TableDesign {
    /// How its cells of `role` are; None when it has none.
    fn paint(self, role: Role) -> Option<Paint> {
        use DesignFamily as F;
        let (family, color) = (self.family, self.color);
        let light = matches!(family, F::Light1 | F::Light2 | F::Light3);
        // The bands: the first one, and those between.
        let band = |first: bool| match (family, first) {
            (F::Light1 | F::Light3 | F::Medium1, true) => Some(tint(color, 0.8)),
            (F::Light1 | F::Light3 | F::Medium1 | F::Medium3, false) => Some(WHITE),
            (F::Light2, true) => Some(tint(color, 0.85)),
            (F::Light2, false) => None,
            (F::Medium2 | F::Dark2, true) => Some(tint(color, 0.6)),
            (F::Medium2 | F::Dark2, false) => Some(tint(color, 0.8)),
            (F::Medium3, true) => Some(BAND_GRAY),
            (F::Dark1, true) => Some(shade(color, 0.5)),
            (F::Dark1, false) => Some(shade(color, 0.25)),
        };
        // Those whose side columns are alike in every band.
        let side = match family {
            F::Medium2 | F::Medium3 => Some(color),
            F::Dark1 => Some(shade(color, 0.65)),
            _ => None,
        };
        let plain = band(false).filter(|_| !light);
        let fill = match role {
            Role::Title => match family {
                F::Dark1 => Some(BLACK),
                F::Dark2 => Some(shade(color, 0.45)),
                _ => None,
            },
            Role::Header => match family {
                F::Light1 | F::Light3 => None,
                F::Dark1 => Some(BLACK),
                F::Dark2 => Some(shade(color, 0.45)),
                _ => Some(color),
            },
            Role::Data => plain,
            Role::Band1 => band(true),
            Role::Band2 => Some(band(false)?),
            Role::Side => side.or(plain),
            Role::Side1 | Role::Side2 if side.is_some() => return None,
            Role::Side1 => band(true),
            Role::Side2 => Some(band(false)?),
            Role::Subtotal => Some(match family {
                F::Dark1 => shade(color, 0.65),
                F::Dark2 => tint(color, 0.4),
                _ if light => tint(color, 0.6),
                _ => tint(color, 0.45),
            }),
            Role::Total => match family {
                F::Dark1 => Some(BLACK),
                F::Dark2 => Some(shade(color, 0.45)),
                _ => (!light).then_some(color),
            },
        };
        let colored = role == Role::Header && fill.is_none() && color != DESIGN_BLACK;
        Some(Paint {
            fill,
            ink: fill.map(over).or(colored.then_some(color)),
            bold: !matches!(role, Role::Data | Role::Band1 | Role::Band2),
        })
    }

    fn rules(self) -> Rules {
        use DesignFamily as F;
        let own = Some(if self.color == DESIGN_BLACK {
            Color::ByBlock
        } else {
            rgb(self.color)
        });
        let none = Rules {
            rows: None,
            columns: None,
            outline: None,
            header: None,
            ends: None,
        };
        let white = Some(rgb(WHITE));
        match self.family {
            F::Light1 => Rules {
                header: own,
                ends: own,
                ..none
            },
            F::Light2 => Rules {
                rows: own,
                outline: own,
                header: own,
                ..none
            },
            F::Light3 => Rules {
                rows: own,
                columns: own,
                outline: own,
                header: own,
                ..none
            },
            F::Medium1 => Rules {
                rows: Some(rgb(tint(self.color, 0.35))),
                outline: own,
                header: own,
                ..none
            },
            F::Medium2 => Rules {
                rows: white,
                columns: white,
                outline: white,
                header: white,
                ..none
            },
            F::Medium3 => Rules {
                header: Some(Color::ByBlock),
                ends: Some(Color::ByBlock),
                ..none
            },
            F::Dark1 => Rules {
                header: white,
                ..none
            },
            F::Dark2 => none,
        }
    }

    /// The borders of the cells of `role`, as a cell style has them. The line
    /// between two rows is the upper one's, but over the total.
    fn borders(self, role: Role) -> [StyleBorder; 6] {
        let rules = self.rules();
        let under = rules.outline.or(rules.rows);
        let ends = rules.ends.or(under);
        let (top, bottom) = match role {
            Role::Title => (rules.outline, ends),
            Role::Header => (ends, rules.header.or(rules.rows)),
            Role::Total => (rules.header.or(rules.rows), rules.outline.or(rules.ends)),
            _ => (None, rules.rows),
        };
        let sides = rules.outline;
        [top, rules.rows, bottom, sides, rules.columns, sides].map(|line| StyleBorder {
            shown: line.is_some(),
            weight: -2,
            linetype: "ByBlock".to_owned(),
            color: line.unwrap_or(Color::ByBlock),
            double: None,
        })
    }

    /// `base`, what a table style says, with this design: its sizes, where
    /// its texts go and how it shows numbers stay. `bold` gives the name of
    /// the bold text style of another.
    fn settings(
        self,
        base: &TableStyleSettings,
        bold: impl Fn(&str) -> String,
    ) -> TableStyleSettings {
        let given = |like: &CellStyleSettings, role: Role| {
            let paint = self.paint(role)?;
            let mut cell = like.clone();
            cell.fill = paint.fill.map(rgb);
            cell.color = paint.ink.map_or(Color::ByBlock, rgb);
            if paint.bold {
                cell.text_style = bold(&like.text_style);
            }
            cell.borders = self.borders(role);
            Some(cell)
        };
        let mut new = TableStyleSettings {
            up: base.up,
            cells: Vec::new(),
        };
        for cell in &base.cells {
            let role = match cell.id {
                1 => Role::Title,
                2 => Role::Header,
                3 => Role::Data,
                _ if is_role(&cell.name) => continue,
                _ => {
                    new.cells.push(cell.clone());
                    continue;
                }
            };
            new.cells.extend(given(cell, role));
        }
        let data = base.cells.iter().find(|cell| cell.id == 3);
        for role in Role::OWN {
            let Some(cell) = data.and_then(|data| given(data, role)) else {
                continue;
            };
            new.cells.push(CellStyleSettings {
                id: 0,
                name: role.name().to_owned(),
                ..cell
            });
        }
        new
    }

    /// It drawn small.
    pub fn thumb(self) -> DesignThumb {
        let rules = self.rules();
        let bands = self.family != DesignFamily::Light2;
        let rows = (0..5).map(|row| {
            let role = match row {
                0 => Role::Header,
                _ if !bands => Role::Data,
                _ if row % 2 == 1 => Role::Band1,
                _ => Role::Band2,
            };
            let paint = self.paint(role);
            DesignRow {
                fill: paint.and_then(|p| p.fill).map(rgb),
                ink: paint.and_then(|p| p.ink).map_or(Color::ByBlock, rgb),
                line: match row {
                    0 => rules.outline.or(rules.ends),
                    1 => rules.header,
                    _ => rules.rows,
                },
            }
        });
        DesignThumb {
            rows: rows.collect(),
            grid: rules.columns,
        }
    }
}

/// Whether `name` is that of the cell style of a role.
fn is_role(name: &str) -> bool {
    Role::OWN
        .iter()
        .any(|role| role.name().eq_ignore_ascii_case(name))
}

/// The cell styles of the roles a table style has, by their number.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Roles {
    /// The band that is filled first, and those between: the data's when it
    /// has none.
    bands: (i32, Option<i32>),
    side: i32,
    side_bands: (Option<i32>, Option<i32>),
    subtotal: i32,
    total: i32,
}

impl Roles {
    /// Those of `style`; None when it lacks one a design needs.
    pub(crate) fn of(style: Option<&TableStyle>) -> Option<Self> {
        let style = style?;
        let id = |role: Role| {
            let mut own = style.cell_styles();
            own.find(|named| named.name.eq_ignore_ascii_case(role.name()))
                .map(|named| named.id)
        };
        Some(Self {
            bands: (id(Role::Band1)?, id(Role::Band2)),
            side: id(Role::Side)?,
            side_bands: (id(Role::Side1), id(Role::Side2)),
            subtotal: id(Role::Subtotal)?,
            total: id(Role::Total)?,
        })
    }

    /// Whether `id` is one of them.
    pub(crate) fn has(&self, id: i32) -> bool {
        let sides = [self.side_bands.0, self.side_bands.1, self.bands.1];
        id != 0
            && ([self.bands.0, self.side, self.subtotal, self.total].contains(&id)
                || sides.contains(&Some(id)))
    }

    /// The one of the data cell at place `row` among the data rows and in
    /// `column`; 0 for the data's.
    fn data(&self, options: DesignOptions, row: usize, column: usize, wide: usize) -> i32 {
        let banded = options.bands || options.columns;
        let mut on = (options.bands && row.is_multiple_of(2))
            != (options.columns && column.is_multiple_of(2));
        // One whose rows are told apart by their lines alone.
        on &= options.columns || self.bands.1.is_some();
        let side = options.first && column == 0 || options.last && column + 1 == wide;
        match (side, banded, on) {
            (true, true, true) => self.side_bands.0.unwrap_or(self.side),
            (true, true, false) => self.side_bands.1.unwrap_or(self.side),
            (true, false, _) => self.side,
            (false, true, true) => self.bands.0,
            (false, true, false) => self.bands.1.unwrap_or(0),
            (false, false, _) => 0,
        }
    }
}

/// What a row of a table is in its design.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Line {
    /// One that shows its row's cell style: the title, the header, or one the
    /// user gave another.
    Own,
    /// The header, shown as data: its place among them.
    Header(usize),
    Data(usize),
    Subtotal,
    Total,
}

/// Sets the line `edge` of `base`, what a whole table says over its style, as
/// `border` of its style is.
fn put_end(base: &mut CellStyle, edge: E, border: CellBorder) -> bool {
    if applied(base, edge) == Some(&border) {
        return false;
    }
    *(if edge == E::TOP {
        &mut base.top_border
    } else {
        &mut base.bottom_border
    }) = border;
    base.applied_border_edges |= edge;
    true
}

/// Takes the line `edge` out of `base` if it is `border`.
fn take_end(base: &mut CellStyle, edge: E, border: &CellBorder) -> bool {
    if applied(base, edge) != Some(border) {
        return false;
    }
    *(if edge == E::TOP {
        &mut base.top_border
    } else {
        &mut base.bottom_border
    }) = CellBorder::new();
    base.applied_border_edges -= edge;
    true
}

/// The lines at the top and at the foot of a table in `style`, whatever its
/// first and last rows are: the header's and the total's.
fn ends(style: &TableStyle, roles: &Roles) -> [CellBorder; 2] {
    // The top and the bottom ones among a cell style's.
    [(2, 0), (roles.total, 2)].map(|(id, at)| {
        let mut line = CellBorder::new();
        line.override_flags = B::COLOR
            | B::LINE_WEIGHT
            | B::INVISIBILITY
            | B::LINE_TYPE
            | B::BORDER_TYPE
            | B::DOUBLE_LINE_SPACING;
        let named = style.cell_style_by_id(id);
        if let Some(grid) = named.and_then(|n| n.cell_style.grid(TABLE_GRID_EDGES[at])) {
            line.color = grid.border.color;
            line.line_weight = grid.border.line_weight;
            // The record's flag is the reverse of what its name says.
            line.invisible = !grid.border.is_invisible;
            line.line_type_handle = Some(grid.line_type).filter(|h| !h.is_null());
            if grid.border.border_type == TableBorderType::Double {
                line.border_type = BorderType::Double;
                line.double_spacing = grid.border.double_line_spacing;
            }
        }
        line
    })
}

/// Takes from `table` what its style `style` gave its cells for their place.
/// Whether it had any.
pub(crate) fn undress(table: &mut Table, style: Option<&TableStyle>) -> bool {
    let (Some(style), Some(roles)) = (style, Roles::of(style)) else {
        return false;
    };
    let mut changed = false;
    for index in 0..table.rows.len() {
        let header = row_style_id(Some(style), table, index) == 2;
        let row = &mut table.rows[index];
        let as_data = header
            && row
                .cells
                .iter()
                .all(|c| c.style_id == 3 || roles.has(c.style_id));
        for cell in &mut row.cells {
            if roles.has(cell.style_id) || as_data {
                (cell.style_id, changed) = (0, true);
            }
        }
    }
    if let Some(base) = &mut table.base_style {
        let [top, bottom] = ends(style, &roles);
        changed |= take_end(base, E::TOP, &top);
        changed |= take_end(base, E::BOTTOM, &bottom);
    }
    changed
}

/// The options an XRECORD of a table says.
fn read_options(cad: &CadDocument, h: Handle) -> Option<DesignOptions> {
    let (_, pairs) = read_pairs(cad.xrecord(h, OPTIONS_KEY)?)?;
    let mut options = DesignOptions::default();
    for (name, value) in DesignOptions::NAMES.into_iter().zip(options.values()) {
        if let Some((_, said)) = pairs.iter().find(|(own, _)| own == name) {
            *value = said == "1";
        }
    }
    Some(options)
}

/// What the design a table style is, its XRECORD says: the design and the
/// name of the table style it was made from.
fn read_design(cad: &CadDocument, h: Handle) -> Option<(TableDesign, String)> {
    let (_, pairs) = read_pairs(cad.xrecord(h, DESIGN_KEY)?)?;
    let said = |name: &str| pairs.iter().find(|(own, _)| own == name).map(|(_, v)| v);
    let family = DesignFamily::named(said("family")?)?;
    let hex = said("color")?.strip_prefix('#').filter(|h| h.len() == 6)?;
    let whole = u32::from_str_radix(hex, 16).ok()?;
    let [_, r, g, b] = whole.to_be_bytes();
    let color = [r, g, b];
    let base = said("base").cloned().unwrap_or_default();
    Some((TableDesign { family, color }, base))
}

fn write_record(cad: &mut CadDocument, owner: Handle, key: &str, pairs: Vec<(String, String)>) {
    let record = cad.ensure_xrecord(owner, key);
    if let Some(ObjectType::XRecord(xrecord)) = cad.objects.get_mut(&record) {
        let names: Vec<&str> = pairs.iter().map(|(name, _)| name.as_str()).collect();
        let kept = keep_unknown(xrecord, &names);
        write_pairs(xrecord, pairs.into_iter().chain(kept));
    }
}

fn write_design(cad: &mut CadDocument, h: Handle, design: TableDesign, base: &str) {
    let [r, g, b] = design.color;
    let pairs = [
        ("family", design.family.name().to_owned()),
        ("color", format!("#{r:02X}{g:02X}{b:02X}")),
        ("base", base.to_owned()),
    ];
    let pairs = pairs.map(|(name, value)| (name.to_owned(), value));
    write_record(cad, h, DESIGN_KEY, pairs.into());
}

/// Takes from table style `h` what says it is a design: it was changed.
pub(crate) fn forget_design(cad: &mut CadDocument, h: Handle) {
    let Some(ObjectType::Dictionary(entries)) = cad
        .extension_dictionary_handle(h)
        .and_then(|dictionary| cad.objects.get_mut(&dictionary))
    else {
        return;
    };
    if let Some(record) = entries.get(DESIGN_KEY) {
        entries.entries.retain(|(name, _)| name != DESIGN_KEY);
        cad.objects.remove(&record);
    }
}

/// After table style `old` was named `new`: the designs made from it say so.
pub(crate) fn rename_base(cad: &mut CadDocument, old: &str, new: &str) {
    let styles: Vec<Handle> = table_styles(cad).map(|style| style.handle).collect();
    for h in styles {
        if let Some((design, base)) = read_design(cad, h)
            && base == old
        {
            write_design(cad, h, design, new);
        }
    }
}

fn table_styles(cad: &CadDocument) -> impl Iterator<Item = &TableStyle> {
    cad.objects.values().filter_map(|object| match object {
        ObjectType::TableStyle(style) => Some(&**style),
        _ => None,
    })
}

/// Whether the letters of `style` are thick.
pub(crate) fn is_bold(style: &TextStyle) -> bool {
    !style.true_type_font.is_empty() && style.true_type_font_flags & BOLD != 0
}

impl Document {
    /// The design of table `id`.
    pub fn table_look(&self, id: EntityId) -> DocumentResult<TableLook> {
        let table = self.table_of_cells(id)?;
        let cad = self.cad();
        let Some(style) = style_of(cad, table) else {
            return Ok(TableLook::default());
        };
        let (design, base) = read_design(cad, style.handle).unzip();
        Ok(TableLook {
            design,
            base: base.and_then(|name| self.table_style(&name).map(|s| s.name.clone())),
            options: Roles::of(Some(style)).map(|_| self.design_options(handle(id))),
        })
    }

    /// Which parts of its design table `h` shows.
    pub(crate) fn design_options(&self, h: Handle) -> DesignOptions {
        read_options(self.cad(), h).unwrap_or_default()
    }

    /// Makes table `h` say it shows `options`.
    pub(crate) fn put_design_options(&mut self, h: Handle, mut options: DesignOptions) {
        self.touch_structure();
        let values = options.values().map(|on| if *on { "1" } else { "0" });
        let pairs = DesignOptions::NAMES.into_iter().zip(values);
        let pairs = pairs.map(|(name, value)| (name.to_owned(), value.to_owned()));
        write_record(self.cad_mut(), h, OPTIONS_KEY, pairs.collect());
    }

    /// Makes `copy`, a copy of table `h` of `source`, or of this drawing,
    /// show the same parts of its design and have the same rules.
    pub(crate) fn copy_table_records(
        &mut self,
        source: Option<&Document>,
        h: Handle,
        copy: Handle,
    ) {
        if let Some(options) = read_options(source.unwrap_or(self).cad(), h) {
            self.put_design_options(copy, options);
        }
        let rules = crate::table_rules::Rules::of(source.unwrap_or(self).cad(), h);
        self.put_rules(copy, &rules);
    }

    /// What each row of `table` is in its design.
    pub(crate) fn design_lines(
        &self,
        table: &Table,
        laid: Option<&Laid>,
        options: DesignOptions,
    ) -> Vec<Line> {
        let style = style_of(self.cad(), table);
        let laid = laid.filter(|laid| laid.rows.len() == table.rows.len());
        let totals = match laid {
            Some(_) => TotalRows::default(),
            None => TotalRows::of(self, table),
        };
        let mut data = 0;
        let mut next = || {
            data += 1;
            data - 1
        };
        (0..table.rows.len())
            .map(|row| {
                let key = laid.map_or("", |laid| laid.rows[row].as_str());
                match row_style_id(style, table, row) {
                    2 if !options.header => Line::Header(next()),
                    3 if key.starts_with("total:") || totals.total == Some(row) => Line::Total,
                    3 if key.starts_with("subtotal:")
                        || key.starts_with(HEADING)
                        || totals.has(row) =>
                    {
                        Line::Subtotal
                    }
                    3 => Line::Data(next()),
                    _ => Line::Own,
                }
            })
            .collect()
    }

    /// Gives each cell of `table`, made from the blocks if `laid` says so, the
    /// cell style of its place in its design, as `options` say. The cells the
    /// user gave another keep it. `table` has its formulas in its cells.
    /// Whether anything changed.
    pub(crate) fn dress_design(
        &self,
        table: &mut Table,
        laid: Option<&Laid>,
        options: DesignOptions,
    ) -> bool {
        let cad = self.cad();
        let Some(style) = style_of(cad, table) else {
            return false;
        };
        let Some(roles) = Roles::of(Some(style)) else {
            return false;
        };
        let lines = self.design_lines(table, laid, options);
        let wide = table.columns.len();
        let mut changed = false;
        let mut put = |cell: &mut i32, new: i32| {
            if *cell != new {
                (*cell, changed) = (new, true);
            }
        };
        for (row, line) in table.rows.iter_mut().zip(&lines) {
            // A header that was shown as data, and is one again.
            let was_data = row
                .cells
                .iter()
                .all(|c| c.style_id == 3 || roles.has(c.style_id));
            let free = |id: i32| id == 0 || roles.has(id);
            let id = match *line {
                Line::Own => {
                    let header = row.style_id == 2 || row.style_id == 0;
                    for cell in &mut row.cells {
                        if roles.has(cell.style_id) || was_data && header && cell.style_id == 3 {
                            put(&mut cell.style_id, 0);
                        }
                    }
                    continue;
                }
                Line::Subtotal => Some(roles.subtotal),
                Line::Total => Some(roles.total),
                Line::Header(_) | Line::Data(_) => None,
            };
            for (column, cell) in row.cells.iter_mut().enumerate() {
                let (at, least) = match *line {
                    Line::Header(at) => (at, 3),
                    Line::Data(at) => (at, 0),
                    _ => (0, 0),
                };
                if free(cell.style_id) || least == 3 && was_data {
                    let new = id.unwrap_or_else(|| roles.data(options, at, column, wide));
                    put(&mut cell.style_id, new.max(least));
                }
            }
        }
        // The empty cells under a text centered over them are in its band.
        let held = |table: &Table| {
            table
                .rows
                .iter()
                .any(|r| r.cells.iter().any(|c| !c.custom_data_items.is_empty()))
        };
        if held(table) {
            let spans = Room::of(&Sheet::of(cad, table)).columns_under();
            for (row, column, last) in spans {
                let id = table.rows[row].cells[column].style_id;
                for under in &mut table.rows[row + 1..=last] {
                    let cell = &mut under.cells[column].style_id;
                    if *cell == 0 || roles.has(*cell) {
                        put(cell, id);
                    }
                }
            }
        }
        let title = row_style_id(Some(style), table, 0) == 1;
        let [top, bottom] = ends(style, &roles);
        let base = table.base_style.get_or_insert_with(|| CellStyle {
            style_type: CellStyleType::Table,
            ..CellStyle::new()
        });
        changed |= if title {
            take_end(base, E::TOP, &top)
        } else {
            put_end(base, E::TOP, top)
        };
        changed | put_end(base, E::BOTTOM, bottom)
    }

    /// Makes table `id` show the parts `options` say of its design.
    pub(crate) fn show_design(
        &mut self,
        id: EntityId,
        options: DesignOptions,
    ) -> DocumentResult<bool> {
        let h = handle(id);
        if Roles::of(style_of(self.cad(), self.table_of_cells(id)?)).is_none() {
            return Err(refused("the table's style has no bands"));
        }
        if self.design_options(h) == options {
            return Ok(false);
        }
        self.put_design_options(h, options);
        let mut table = lifted(self.cad(), self.table_of_cells(id)?).into_owned();
        let laid = self.laid_now(id);
        let free = self.free_rows(&table, laid.as_ref());
        self.dress_design(&mut table, laid.as_ref(), options);
        self.settle_rows(&mut table, laid.as_ref(), &free);
        self.put_table(id, table, None)?;
        Ok(true)
    }

    /// Gives table `id` `design`, its table style then called `name` if there
    /// is none like it yet, or with None, the table style it had before. A
    /// design no table is in any more goes.
    pub(crate) fn design_table(
        &mut self,
        id: EntityId,
        design: Option<TableDesign>,
        name: &str,
    ) -> DocumentResult<bool> {
        let was = self
            .table_style_of(id)?
            .unwrap_or_else(|| TableStyle::STANDARD.to_owned());
        let base = self.design_base(&was)?;
        let new = match design {
            Some(design) => self.design_style(&base, design, name)?,
            None => {
                if base.handle.is_null() {
                    self.add_table_style(base.clone())?;
                }
                base.name
            }
        };
        let changed = self.edit_table(id, &TableEdit::Style(new))?;
        if changed {
            self.drop_unused_design(&was)?;
        }
        Ok(changed)
    }

    /// The table style the designs of a table in style `name` are made from:
    /// the one its own design was, or itself.
    fn design_base(&self, name: &str) -> DocumentResult<TableStyle> {
        let style = self.style_for(Some(name))?;
        match read_design(self.cad(), style.handle) {
            Some((_, base)) => self
                .style_for(Some(&base))
                .or_else(|_| self.style_for(Some(TableStyle::STANDARD)))
                .or(Ok(style)),
            None => Ok(style),
        }
    }

    /// The name of the table style that is `design` made from `base`: one of
    /// the drawing's, still as it was made, or a new one called `name`, or
    /// like it.
    pub(crate) fn design_style(
        &mut self,
        base: &TableStyle,
        design: TableDesign,
        name: &str,
    ) -> DocumentResult<String> {
        validate_name(name)?;
        let base_whole = whole(self.cad(), base);
        let settings = TableStyleSettings::of(self.cad(), &base_whole);
        let mut bold: Vec<(String, String)> = Vec::new();
        for cell in settings.cells.iter().filter(|c| FIXED.contains(&c.id)) {
            if bold.iter().all(|(plain, _)| *plain != cell.text_style) {
                let thick = self.bold_text_style(&cell.text_style)?;
                bold.push((cell.text_style.clone(), thick));
            }
        }
        let settings = design.settings(&settings, |plain| {
            let own = bold.iter().find(|(own, _)| own == plain);
            own.map_or_else(|| plain.to_owned(), |(_, thick)| thick.clone())
        });
        let cad = self.cad();
        let mut style = styled(cad, &base_whole, &settings)?;
        let wanted = TableStyleSettings::of(cad, &style);
        let rows = |style: &TableStyle| (style.title_suppressed, style.header_suppressed);
        let known = table_styles(cad).find(|own| {
            read_design(cad, own.handle)
                .is_some_and(|(its, from)| its == design && from == base.name)
                && rows(own) == rows(&style)
                && TableStyleSettings::of(cad, &whole(cad, own)) == wanted
        });
        if let Some(known) = known {
            return Ok(known.name.clone());
        }
        let name = (1..)
            .map(|n| {
                if n == 1 {
                    name.to_owned()
                } else {
                    format!("{name} ({n})")
                }
            })
            .find(|name| self.free_table_style_name(name).is_ok())
            .ok_or_else(|| DocumentError::TableStyleExists(name.to_owned()))?;
        name.clone_into(&mut style.name);
        name.clone_into(&mut style.description);
        // A starting table is its own style's.
        style.modern_cell_style_handle = Handle::NULL;
        if base.handle.is_null() {
            // The drawing's first: Standard comes with it.
            self.add_table_style(base.clone())?;
        }
        let h = self.add_table_style(style)?;
        let cad = self.cad_mut();
        keep_map(cad, h);
        write_design(cad, h, design, &base.name);
        self.note_document();
        Ok(name)
    }

    /// Gives table `id`, just copied from drawing `source`, the table style it
    /// has there: this drawing's of that name, or a copy of it.
    pub(crate) fn bring_table_style(
        &mut self,
        id: EntityId,
        source: &Document,
    ) -> DocumentResult<()> {
        let Some(name) = style_of(source.cad(), self.table_of_cells(id)?).map(|s| s.name.clone())
        else {
            return Ok(());
        };
        self.copy_table_style(&name, source)?;
        let own = self.table_style(&name).map(|style| style.handle);
        if let Some(EntityType::Table(table)) = self.cad_mut().get_entity_mut(handle(id)) {
            table.table_style_handle = own;
        }
        Ok(())
    }

    /// Copies table style `name` of drawing `source`, with the text styles and
    /// the linetypes it needs, unless there is one of that name.
    fn copy_table_style(&mut self, name: &str, source: &Document) -> DocumentResult<()> {
        let (None, Some(style)) = (self.table_style(name), source.table_style(name)) else {
            return Ok(());
        };
        let there = whole(source.cad(), style);
        let settings = TableStyleSettings::of(source.cad(), &there);
        for cell in &settings.cells {
            let known = self.cad().text_styles.contains(&cell.text_style);
            if let Some(text) = source.cad().text_styles.get(&cell.text_style)
                && !known
            {
                self.add_text_style(text.clone())?;
            }
        }
        let mut lines = source.linetype_definitions();
        lines.retain(|line| {
            let needed = |b: &StyleBorder| b.linetype.eq_ignore_ascii_case(&line.name);
            settings.cells.iter().any(|c| c.borders.iter().any(needed))
                && !self.cad().line_types.contains(&line.name)
        });
        if !lines.is_empty() {
            self.load_linetypes(&lines)?;
        }
        let mut copy = styled(self.cad(), &there, &settings)?;
        copy.modern_cell_style_handle = Handle::NULL;
        let h = self.add_table_style(copy)?;
        keep_map(self.cad_mut(), h);
        self.note_document();
        if let Some((design, base)) = read_design(source.cad(), style.handle) {
            write_design(self.cad_mut(), h, design, &base);
            self.copy_table_style(&base, source)?;
        }
        Ok(())
    }

    /// Adds `style` to the text styles.
    fn add_text_style(&mut self, mut style: TextStyle) -> DocumentResult<()> {
        self.touch_structure();
        style.handle = self.cad_mut().allocate_handle();
        self.cad_mut()
            .text_styles
            .add(style)
            .map_err(|e| DocumentError::Codec(e.to_string()))?;
        self.note_document();
        Ok(())
    }

    /// Which design table style `name` is, or the current one, and what a new
    /// table in it shows.
    pub fn table_style_look(&self, name: Option<&str>) -> DocumentResult<TableLook> {
        let style = self.style_for(name)?;
        let (design, base) = read_design(self.cad(), style.handle).unzip();
        Ok(TableLook {
            design,
            base: base.and_then(|name| self.table_style(&name).map(|s| s.name.clone())),
            options: Roles::of(Some(&style)).map(|_| DesignOptions::default()),
        })
    }

    /// A copy of this drawing with `design` made from table style `style`, or
    /// the current one, and what it is called there: to show a table in it.
    pub fn with_design(
        &self,
        style: Option<&str>,
        design: TableDesign,
    ) -> DocumentResult<(Self, String)> {
        let mut trial = self.snapshot();
        let style = self.style_for(style)?;
        let base = self.design_base(&style.name)?;
        let name = trial.design_style(&base, design, design.family.name())?;
        Ok((trial, name))
    }

    /// Makes current the table style that is `design` made from `style`, or
    /// from the one it was made from: one there is already, or a new one
    /// called `name`. Returns what it is called.
    pub fn use_table_design(
        &mut self,
        style: &str,
        design: TableDesign,
        name: &str,
    ) -> DocumentResult<String> {
        let base = self.design_base(style)?;
        let made = self.design_style(&base, design, name)?;
        self.set_current_table_style(&made)?;
        Ok(made)
    }

    /// Deletes table style `name` if it is a design no table is in.
    fn drop_unused_design(&mut self, name: &str) -> DocumentResult<()> {
        let design = self
            .table_style(name)
            .is_some_and(|style| read_design(self.cad(), style.handle).is_some());
        if !design {
            return Ok(());
        }
        match self.delete_table_style(name) {
            Err(DocumentError::ProtectedTableStyle(_) | DocumentError::TableStyleInUse(_)) => {
                Ok(())
            }
            done => done,
        }
    }

    /// The name of the text style like `name` with thick letters: one of the
    /// drawing's, or a new one. An SHX font has none: Arial's then, as bold
    /// texts are in MTEXT.
    fn bold_text_style(&mut self, name: &str) -> DocumentResult<String> {
        let cad = self.cad();
        let plain = cad
            .text_styles
            .get(name)
            .ok_or_else(|| DocumentError::TextStyleNotFound(name.to_owned()))?;
        if is_bold(plain) {
            return Ok(plain.name.clone());
        }
        let mut bold = plain.clone();
        bold.true_type_font_flags |= BOLD;
        if bold.true_type_font.is_empty() {
            FACE.clone_into(&mut bold.true_type_font);
            bold.big_font_file.clear();
        }
        if bold.true_type_font.eq_ignore_ascii_case(FACE) {
            "arialbd.ttf".clone_into(&mut bold.font_file);
        }
        bold.xref_dependent = false;
        bold.xref_block_record_handle = Handle::NULL;
        let alike = |own: &TextStyle| {
            let same = TextStyle {
                handle: own.handle,
                name: own.name.clone(),
                last_height: own.last_height,
                ..bold.clone()
            };
            *own == same
        };
        if let Some(own) = cad.text_styles.iter().find(|own| alike(own)) {
            return Ok(own.name.clone());
        }
        // One of an external reference has a bar in its name.
        let plain = format!("{} Bold", plain.name.replace('|', "_"));
        let new = (1..)
            .map(|n| {
                if n == 1 {
                    plain.clone()
                } else {
                    format!("{plain} ({n})")
                }
            })
            .find(|name| !cad.text_styles.contains(name))
            .unwrap_or(plain);
        validate_name(&new)?;
        new.clone_into(&mut bold.name);
        self.add_text_style(bold)?;
        Ok(new)
    }

    /// Gives the cells of the tables of a drawing just read the cell styles
    /// of their designs, where the file has no place for them: below R2010.
    /// Their blocks are drawn so already.
    pub(crate) fn dress_read_tables(&mut self) {
        let cad = self.cad();
        let roles: Vec<(Handle, Roles)> = table_styles(cad)
            .filter_map(|style| Some((style.handle, Roles::of(Some(style))?)))
            .collect();
        if roles.is_empty() {
            return;
        }
        let bare = |table: &Table| {
            let style = roles
                .iter()
                .find(|(h, _)| table.table_style_handle == Some(*h));
            style.is_some_and(|(_, roles)| {
                let mut cells = table.rows.iter().flat_map(|row| &row.cells);
                !cells.any(|cell| roles.has(cell.style_id))
            })
        };
        let tables: Vec<Handle> = cad
            .entities()
            .filter_map(|e| match e {
                EntityType::Table(table) if bare(table) => Some(table.common.handle),
                _ => None,
            })
            .collect();
        for h in tables {
            let Ok(table) = self.table_of_cells(h.value()) else {
                continue;
            };
            let mut dressed = lifted(self.cad(), table).into_owned();
            let laid = self.laid_now(h.value());
            if !self.dress_design(&mut dressed, laid.as_ref(), self.design_options(h)) {
                continue;
            }
            let ids: Vec<i32> = dressed
                .rows
                .iter()
                .flat_map(|row| row.cells.iter().map(|cell| cell.style_id))
                .collect();
            if let Some(EntityType::Table(own)) = self.cad_mut().get_entity_mut(h) {
                let cells = own.rows.iter_mut().flat_map(|row| &mut row.cells);
                cells.zip(ids).for_each(|(cell, id)| cell.style_id = id);
                own.base_style = dressed.base_style;
            }
        }
    }
}

#[cfg(test)]
#[path = "table_designs_tests.rs"]
mod tests;
