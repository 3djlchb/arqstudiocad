//! What a table draws, made by ours (ADR 0069 D2): its cells' fills, their
//! borders, their texts and their blocks (D10), in the form AutoCAD's and ProgeCAD's own blocks
//! hold, in the table's coordinates: from its insertion point, along X and
//! up Y. The same table and style always give the same parts.
//!
//! A value comes from the cell, then its row, its column, the table, and
//! last the table style's cell style.

use std::borrow::Cow;

use acadrust::entities::table::{
    BorderPropertyFlags as B, BorderType, CellBorder, CellEdgeFlags as E,
    CellStylePropertyFlags as P, CellValueType, TableCellContentType,
};
use acadrust::entities::{
    AttachmentPoint, CellContent, CellStyle, CellType, Insert, Line, MText, Table, TableCell,
};
use acadrust::objects::{
    NamedTableCellStyle, RowCellStyle, TableBorderType, TableCellBorder, TableFlowDirection,
    TableStyle,
};
use acadrust::types::{Color, LineWeight, Vector3};
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::Bounds2;

use crate::cell_text::{Face, emphasis_of, thick};
use crate::table_designs::is_bold;
use crate::table_flow::{Room, Setting, rise, setting};
use crate::table_formulas::{has_formula, said_by_fields};
use crate::table_rules_draw::{filled, make_room, outline, under};
use crate::table_rules_given::AllGiven;
use crate::table_scale::{row_style_id, style_of};

/// The height a cell's one line of text takes, in text heights, and each
/// line after it: AutoCAD's metric Standard rows, 9 and 11 high for texts of
/// 4.5 and 6 with margins of 1.5, and ProgeCAD's of three lines.
const FIRST_LINE: f64 = 4.0 / 3.0;
const NEXT_LINE: f64 = 5.0 / 3.0;

/// The room a row or a column made as large as its texts leaves them, in text
/// heights: other programs draw them a little wider or narrower.
pub(crate) const SPARE: f64 = 0.4;

/// The box around what the block of a record draws, from its base point.
pub(crate) type BlockBox<'a> = &'a dyn Fn(Handle) -> Option<Bounds2>;

/// How high `lines` lines of text `height` high are in a cell, without its
/// margins.
pub(crate) fn text_rise(height: f64, lines: usize) -> f64 {
    height * (FIRST_LINE + NEXT_LINE * (lines.max(1) - 1) as f64)
}

/// How near its cell a border the cell itself gives is ([`Sheet::border`]).
const OF_CELL: u8 = 4;

/// A side of a cell.
#[derive(Clone, Copy, PartialEq)]
enum Side {
    Top,
    Right,
    Bottom,
    Left,
}

/// How a border is drawn.
#[derive(Clone, PartialEq)]
struct Border {
    hidden: bool,
    color: Color,
    weight: LineWeight,
    linetype: Option<Handle>,
    /// Between the two lines of a double border.
    double: Option<f64>,
}

/// How a cell's text and background are.
pub(crate) struct Look {
    pub(crate) alignment: i32,
    pub(crate) color: Color,
    pub(crate) text_style: Option<Handle>,
    pub(crate) height: f64,
    /// Whether its text style gives the height.
    pub(crate) fixed: bool,
    /// Whether the letters of its text style are thick.
    pub(crate) bold: bool,
    pub(crate) fill: Option<Color>,
    pub(crate) left: f64,
    pub(crate) right: f64,
    pub(crate) top: f64,
    pub(crate) bottom: f64,
    /// How far its text is turned, in radians.
    pub(crate) turn: f64,
    /// How far its cell style turns it.
    pub(crate) given_turn: f64,
}

impl Look {
    /// How many quarters of a turn its text has, 0 to 3; None when it is
    /// turned otherwise.
    pub(crate) fn quarters(&self) -> Option<u8> {
        quarters_in(self.turn)
    }

    /// How wide its text style makes the letters.
    pub(crate) fn width_factor(&self, cad: &CadDocument) -> f64 {
        self.text_style
            .and_then(|h| cad.text_styles.iter().find(|s| s.handle == h))
            .map_or(1.0, |s| s.width_factor)
    }

    /// The letters its text style gives.
    pub(crate) fn face(&self, cad: &CadDocument) -> Face {
        let family = self
            .text_style
            .and_then(|h| cad.text_styles.iter().find(|s| s.handle == h))
            .map(|s| s.true_type_font.clone())
            .filter(|family| !family.is_empty());
        Face {
            family,
            bold: self.bold,
        }
    }
}

/// A table read to be drawn.
pub(crate) struct Sheet<'a> {
    pub(crate) cad: &'a CadDocument,
    pub(crate) table: &'a Table,
    style: Option<&'a TableStyle>,
    /// The cell style of each row, by its number in the table style.
    row_ids: Vec<i32>,
    /// The merged range each cell is in, by row and column.
    ranges: Vec<Option<usize>>,
    pub(crate) merged: Vec<acadrust::entities::table::CellRange>,
    pub(crate) columns: usize,
}

impl<'a> Sheet<'a> {
    pub(crate) fn of(cad: &'a CadDocument, table: &'a Table) -> Self {
        let style = style_of(cad, table);
        let columns = table.columns.len();
        let merged = table.canonical_merged_ranges();
        let mut ranges = vec![None; table.rows.len() * columns];
        // Ranges apart from one another visit each cell once; a damaged
        // file's that overlap again and again are left out past this.
        let mut budget = 4 * ranges.len() + (1 << 16);
        for (index, range) in merged.iter().enumerate() {
            let cells = range.cell_count();
            if cells > budget {
                continue;
            }
            budget -= cells;
            for row in range.top_row..=range.bottom_row {
                for slot in &mut ranges[row * columns..][range.left_col..=range.right_col] {
                    slot.get_or_insert(index);
                }
            }
        }
        Self {
            cad,
            table,
            style,
            row_ids: (0..table.rows.len())
                .map(|row| row_style_id(style, table, row))
                .collect(),
            ranges,
            merged,
            columns,
        }
    }

    /// The merged range the cell is in, if any.
    pub(crate) fn range(&self, row: usize, column: usize) -> Option<usize> {
        self.ranges[row * self.columns + column]
    }

    /// Whether row `row` is a title.
    pub(crate) fn is_title(&self, row: usize) -> bool {
        self.row_ids[row] == 1
    }

    /// The cell that speaks for the one at `row` and `column`: a merged
    /// range's first.
    fn anchor(&self, row: usize, column: usize) -> (usize, usize) {
        self.range(row, column).map_or((row, column), |i| {
            (self.merged[i].top_row, self.merged[i].left_col)
        })
    }

    /// The cell, its overrides in the form R2010 brought.
    fn cell(&self, row: usize, column: usize) -> Cow<'a, TableCell> {
        self.table.rows[row].cells[column].binary_layout()
    }

    /// The number of the cell's cell style.
    fn style_id(&self, row: usize, cell: &TableCell, column: usize) -> i32 {
        let own = [
            cell.style_id,
            self.table.rows[row].style_id,
            self.table.columns[column].style_id,
        ];
        own.into_iter()
            .find(|id| *id != 0)
            .unwrap_or(self.row_ids[row])
    }

    fn named(&self, id: i32) -> Option<&'a NamedTableCellStyle> {
        self.style?.cell_style_by_id(id)
    }

    /// The style's row for `id` in the form below R2010.
    fn plain(&self, id: i32) -> Option<&'a RowCellStyle> {
        let style = self.style?;
        Some(match id {
            1 => &style.title_row_style,
            2 => &style.header_row_style,
            _ => &style.data_row_style,
        })
    }

    fn look(&self, row: usize, column: usize, cell: &TableCell) -> Look {
        let id = self.style_id(row, cell, column);
        let (named, plain) = (self.named(id), self.plain(id));
        let format = named.map(|n| &n.cell_style.content_format);
        let table = self.table;
        let styles = [
            cell.style.as_ref(),
            table.rows[row].style.as_ref(),
            table.columns[column].style.as_ref(),
            table.base_style.as_ref(),
        ];
        let own = |property: P| styles.into_iter().flatten().find(|s| s.sets(property));
        let content = |property: P| cell.contents.first().filter(|c| c.sets(property));

        let alignment = content(P::ALIGNMENT)
            .map(|c| c.alignment)
            .or_else(|| own(P::ALIGNMENT).map(|s| s.alignment))
            .or_else(|| format.map(|f| f.cell_alignment))
            .or_else(|| plain.map(|r| r.alignment as i32))
            .unwrap_or(5);
        let color = content(P::CONTENT_COLOR)
            .map(|c| c.color)
            .or_else(|| own(P::CONTENT_COLOR).map(|s| s.content_color))
            .or_else(|| format.map(|f| f.content_color))
            .or_else(|| plain.map(|r| r.text_color))
            .unwrap_or(Color::ByBlock);
        let some = |h: Handle| (!h.is_null()).then_some(h);
        let text_style = content(P::TEXT_STYLE)
            .and_then(|c| self.text_style(c.text_style_handle, &c.text_style_name))
            .or_else(|| {
                own(P::TEXT_STYLE)
                    .and_then(|s| self.text_style(s.text_style_handle, &s.text_style_name))
            })
            .or_else(|| format.and_then(|f| some(f.text_style)))
            .or_else(|| {
                plain.and_then(|r| self.text_style(r.text_style_handle, &r.text_style_name))
            });
        let positive = |h: f64| (h.is_finite() && h > 0.0).then_some(h);
        // A text style of a fixed height gives it, as to any text.
        let letters = text_style.and_then(|h| self.cad.text_styles.iter().find(|s| s.handle == h));
        let fixed = letters.and_then(|s| positive(s.height));
        let height = fixed
            .or_else(|| content(P::TEXT_HEIGHT).and_then(|c| positive(c.text_height)))
            .or_else(|| own(P::TEXT_HEIGHT).and_then(|s| positive(s.text_height)))
            .or_else(|| format.and_then(|f| positive(f.text_height)))
            .or_else(|| plain.and_then(|r| positive(r.text_height)))
            .unwrap_or(0.18);
        let fill = match own(P::BACKGROUND_COLOR) {
            Some(s) => s.fill_enabled.then_some(s.background_color),
            None => match (named, plain) {
                (Some(n), _) => Some(n.cell_style.background_color),
                (None, Some(r)) => r.fill_enabled.then_some(r.fill_color),
                _ => None,
            },
        }
        .filter(|c| *c != Color::None);

        // The style's margins, each side's own where the cell style has
        // them, then the overrides nearest the cell.
        let style = named.map(|n| &n.cell_style);
        let mut margins = match (style, self.style) {
            (Some(s), _) if s.margin_override_flags != 0 => [
                s.horizontal_margin,
                s.right_margin,
                s.vertical_margin,
                s.bottom_margin,
            ],
            (_, Some(s)) => [
                s.horizontal_margin,
                s.horizontal_margin,
                s.vertical_margin,
                s.vertical_margin,
            ],
            _ => [0.06; 4],
        };
        if let Some(own) = &table.legacy_style_override {
            if let Some(h) = own.horizontal_cell_margin {
                (margins[0], margins[1]) = (h, h);
            }
            if let Some(v) = own.vertical_cell_margin {
                (margins[2], margins[3]) = (v, v);
            }
        }
        type Of = fn(&CellStyle) -> f64;
        let sides: [(P, Of); 4] = [
            (P::MARGIN_LEFT, |s| s.margin_left),
            (P::MARGIN_RIGHT, |s| s.margin_right),
            (P::MARGIN_TOP, |s| s.margin_top),
            (P::MARGIN_BOTTOM, |s| s.margin_bottom),
        ];
        for (margin, (property, of)) in margins.iter_mut().zip(sides) {
            if let Some(s) = own(property) {
                *margin = of(s);
            }
            if !(margin.is_finite() && *margin >= 0.0) {
                *margin = 0.0;
            }
        }
        let [left, right, top, bottom] = margins;
        let given_turn = format.map_or(0.0, |f| f.rotation);
        Look {
            alignment,
            color,
            text_style,
            height,
            fixed: fixed.is_some(),
            bold: letters.is_some_and(is_bold),
            fill,
            left,
            right,
            top,
            bottom,
            turn: own_turn(cell).unwrap_or(given_turn),
            given_turn,
        }
    }

    /// Whether the cell style of some cell with no angle of its own turns its
    /// text, and not by quarters.
    fn leans(&self) -> bool {
        let leaning =
            |n: &NamedTableCellStyle| quarters_in(n.cell_style.content_format.rotation).is_none();
        if !self
            .style
            .is_some_and(|style| style.cell_styles().any(leaning))
        {
            return false;
        }
        self.table.rows.iter().enumerate().any(|(row, line)| {
            line.cells.iter().enumerate().any(|(column, cell)| {
                !shows_block(cell)
                    && own_turn(cell).is_none()
                    && self
                        .named(self.style_id(row, cell, column))
                        .is_some_and(leaning)
            })
        })
    }

    /// A text style by its handle, or its name, as old DXF files give it.
    fn text_style(&self, handle: Option<Handle>, name: &str) -> Option<Handle> {
        handle
            .filter(|h| self.cad.text_styles.iter().any(|s| s.handle == *h))
            .or_else(|| self.cad.text_styles.get(name).map(|s| s.handle))
    }

    /// The border at `side` of the cell, and how near the cell it was given:
    /// [`OF_CELL`] by the cell itself, 0 by the table style.
    fn border(&self, row: usize, column: usize, side: Side) -> (Border, u8) {
        let (r, c) = self.anchor(row, column);
        let cell = self.cell(r, c);
        let id = self.style_id(row, &cell, column);
        // A cell style's edges are those of the rows it is given to: between
        // two of them, its inside ones (AutoCAD's Outside and Inside).
        let same = |other: usize| self.row_ids_at(other, column) == self.row_ids_at(row, column);
        let last = self.table.rows.len() - 1;
        let (outer, within) = match side {
            Side::Top => (E::TOP, row > 0 && same(row - 1)),
            Side::Bottom => (E::BOTTOM, row < last && same(row + 1)),
            Side::Left => (E::LEFT, column > 0),
            Side::Right => (E::RIGHT, column + 1 < self.columns),
        };
        let across = matches!(side, Side::Top | Side::Bottom);
        let inner = if across {
            E::INSIDE_HORIZONTAL
        } else {
            E::INSIDE_VERTICAL
        };
        let edge = if within { inner } else { outer };
        let mut border = self.style_border(id, edge);
        let mut level = 0;

        // What the table, the column, the row and the cell say over it.
        let table = self.table;
        let inside_table = match side {
            Side::Top => row > 0,
            Side::Bottom => row < last,
            Side::Left | Side::Right => within,
        };
        let of_table = if inside_table { inner } else { outer };
        let given = [
            (table.base_style.as_ref(), of_table),
            (
                table.columns[column].style.as_ref(),
                if across { of_table } else { outer },
            ),
            (
                table.rows[row].style.as_ref(),
                if across { outer } else { of_table },
            ),
            // The cell beside it holds a shared edge: what this one says of
            // it is nothing.
            (
                cell.style
                    .as_ref()
                    .filter(|_| cell.virtual_edge as u32 & outer.bits() == 0),
                outer,
            ),
        ];
        for (depth, (style, edge)) in (1u8..).zip(given) {
            if let Some(over) = style.and_then(|s| applied(s, edge)) {
                overlay(&mut border, over);
                level = depth;
            }
        }
        (border, level)
    }

    /// The row's cell style as its cells take it, for telling where one
    /// ends and another begins.
    fn row_ids_at(&self, row: usize, column: usize) -> i32 {
        let (r, c) = self.anchor(row, column);
        self.style_id(row, &self.table.rows[r].cells[c], column)
    }

    fn style_border(&self, id: i32, edge: E) -> Border {
        let of = |b: &TableCellBorder, hidden: bool, linetype: Handle| Border {
            hidden,
            color: b.color,
            weight: b.line_weight,
            linetype: (!linetype.is_null()).then_some(linetype),
            double: (b.border_type == TableBorderType::Double).then_some(b.double_line_spacing),
        };
        if let Some(grid) = self
            .named(id)
            .and_then(|n| n.cell_style.grid(edge.grid_line_type() as i32))
        {
            // The record's flag is the reverse of what its name says.
            return of(&grid.border, !grid.border.is_invisible, grid.line_type);
        }
        let Some(row) = self.plain(id) else {
            return of(&TableCellBorder::new(), false, Handle::NULL);
        };
        let border = match edge {
            E::TOP => &row.top_border,
            E::BOTTOM => &row.bottom_border,
            E::LEFT => &row.left_border,
            E::RIGHT => &row.right_border,
            E::INSIDE_HORIZONTAL => &row.horizontal_inside_border,
            _ => &row.vertical_inside_border,
        };
        of(border, border.is_invisible, Handle::NULL)
    }

    /// The border between two cells, or a cell and the outside: the one
    /// given nearer its cell; of two given alike, one that shows, and the
    /// second. None inside a merged range, nor where a text crosses it, as
    /// `crossed` says, but one the cells have of their own.
    fn between(
        &self,
        crossed: bool,
        first: Option<(usize, usize, Side)>,
        second: Option<(usize, usize, Side)>,
    ) -> Option<Border> {
        if let (Some((r1, c1, _)), Some((r2, c2, _))) = (first, second)
            && let Some(range) = self.range(r1, c1)
            && self.range(r2, c2) == Some(range)
        {
            return None;
        }
        let of = |at: Option<(usize, usize, Side)>| at.map(|(r, c, s)| self.border(r, c, s));
        let border = match (of(first), of(second)) {
            (Some(a), Some(b)) if crossed && a.1.max(b.1) < OF_CELL => return None,
            (Some(a), Some(b)) => {
                let first_wins = a.1 > b.1 || (a.1 == b.1 && b.0.hidden && !a.0.hidden);
                if first_wins { a.0 } else { b.0 }
            }
            (Some(a), None) => a.0,
            (None, Some(b)) => b.0,
            (None, None) => return None,
        };
        (!border.hidden).then_some(border)
    }
}

/// The border `style` gives at `edge`.
pub(crate) fn applied(style: &CellStyle, edge: E) -> Option<&CellBorder> {
    let border = match edge {
        E::TOP => &style.top_border,
        E::RIGHT => &style.right_border,
        E::BOTTOM => &style.bottom_border,
        E::LEFT => &style.left_border,
        _ => {
            return style
                .additional_borders
                .iter()
                .find(|(bits, _)| *bits == edge.grid_line_type())
                .map(|(_, border)| border);
        }
    };
    style.applied_border_edges.contains(edge).then_some(border)
}

/// Writes what `over` sets on `border`.
fn overlay(border: &mut Border, over: &CellBorder) {
    let sets = |property: B| over.override_flags.contains(property);
    if sets(B::COLOR) {
        border.color = over.color;
    }
    if sets(B::LINE_WEIGHT) {
        border.weight = over.line_weight;
    }
    if sets(B::INVISIBILITY) {
        border.hidden = over.invisible;
    }
    if sets(B::LINE_TYPE) {
        border.linetype = over.line_type_handle;
    }
    if sets(B::BORDER_TYPE) || sets(B::DOUBLE_LINE_SPACING) {
        border.double = (over.border_type == BorderType::Double).then_some(over.double_spacing);
    }
}

/// What a table holds that ours does not draw yet (ADR 0069 D2), so its
/// cells are not written in.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TableHold {
    /// It has no cells.
    Empty,
    /// Its rows have different numbers of cells.
    Uneven,
    /// Its table style is not in the drawing: a DWG 2000 is saved without
    /// them.
    Styleless,
    /// It is broken into parts.
    Broken,
    /// It changes its table style's rows, in the form below R2010.
    OwnRows,
    /// It is linked to other data.
    Linked,
    /// A cell holds more than one thing.
    Several,
    /// A cell holds a block ours does not draw: one with attributes, or none
    /// of the drawing's.
    Block,
    /// A cell's text is turned, and not by quarters.
    Turned,
    /// A cell holds a field with no value stored.
    Field,
    /// It does not lie level, facing up or down; ours draws it, but its cells
    /// are not written in.
    Tilted,
}

impl TableHold {
    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::Empty => "empty",
            Self::Uneven => "uneven",
            Self::Styleless => "styleless",
            Self::Broken => "broken",
            Self::OwnRows => "own_rows",
            Self::Linked => "linked",
            Self::Several => "several",
            Self::Block => "block",
            Self::Turned => "turned",
            Self::Field => "field",
            Self::Tilted => "tilted",
        }
    }

    pub(crate) fn why(self) -> &'static str {
        match self {
            Self::Empty => "it has no cells",
            Self::Uneven => "its rows have different numbers of cells",
            Self::Styleless => "its table style is not in the drawing",
            Self::Broken => "it is broken into parts",
            Self::OwnRows => "it changes its table style's rows",
            Self::Linked => "it is linked to other data",
            Self::Several => "a cell holds more than one thing",
            Self::Block => "a cell holds a block with attributes",
            Self::Turned => "a cell's text is turned, not by quarters",
            Self::Field => "a cell holds a field with no value",
            Self::Tilted => "it does not lie level",
        }
    }
}

/// Why ours cannot draw `table`: something it holds that is not made yet
/// (ADR 0069 D2), so the block it has is kept.
pub(crate) fn undrawable(cad: &CadDocument, table: &Table) -> Option<TableHold> {
    let columns = table.columns.len();
    if table.rows.is_empty() || columns == 0 {
        return Some(TableHold::Empty);
    }
    if table.rows.iter().any(|row| row.cells.len() != columns) {
        return Some(TableHold::Uneven);
    }
    if table.table_style_handle.is_some_and(|h| !h.is_null()) && style_of(cad, table).is_none() {
        return Some(TableHold::Styleless);
    }
    if table.break_ranges.len() > 1 {
        return Some(TableHold::Broken);
    }
    let borders = [
        table.legacy_border_colors.as_ref().map(|o| o.flags),
        table.legacy_border_line_weights.as_ref().map(|o| o.flags),
        table.legacy_border_visibility.as_ref().map(|o| o.flags),
    ];
    let rows = table.legacy_style_override.as_ref().is_some_and(|o| {
        !(o.row_colors.is_empty()
            && o.row_fill_none.is_empty()
            && o.row_fill_colors.is_empty()
            && o.row_alignments.is_empty()
            && o.text_style_names.is_empty()
            && o.text_style_handles.is_empty()
            && o.row_heights.is_empty())
    });
    if rows || borders.into_iter().flatten().any(|flags| flags != 0) {
        return Some(TableHold::OwnRows);
    }
    let cells = || table.rows.iter().flat_map(|row| &row.cells);
    if cells().any(|c| c.data_link_handle.is_some()) {
        return Some(TableHold::Linked);
    }
    if cells().any(holds_several) {
        return Some(TableHold::Several);
    }
    let held = |c: &TableCell| {
        shows_block(c)
            && c.contents.first().is_none_or(|k| {
                !k.attributes.is_empty() || k.block_handle.is_none_or(|h| h.is_null())
            })
    };
    if cells().any(held) {
        return Some(TableHold::Block);
    }
    let turned = |c: &TableCell| !shows_block(c) && quarters(c).is_none();
    if cells().any(turned) || Sheet::of(cad, table).leans() {
        return Some(TableHold::Turned);
    }
    // A field keeps its value in the text; without it there is nothing to
    // show in its place.
    let blank_field = |c: &TableCell| {
        let field = c.contents.iter().any(|k| k.field_handle.is_some());
        !shows_block(c)
            && (field || c.value_handle.is_some())
            && c.text_value().is_empty()
            && !has_formula(cad, c)
    };
    if cells().any(blank_field) {
        return Some(TableHold::Field);
    }
    None
}

/// Whether `cell` holds a block, not a text.
pub(crate) fn shows_block(cell: &TableCell) -> bool {
    let holds = |k: &CellContent| k.content_type == TableCellContentType::Block;
    cell.cell_type == CellType::Block || cell.contents.iter().any(holds)
}

/// Whether `cell` holds more than one thing. The form of R2007 has an empty
/// value beside each block.
fn holds_several(cell: &TableCell) -> bool {
    let empty = |k: &CellContent| {
        k.content_type == TableCellContentType::Value
            && k.value.text.is_empty()
            && k.value.formatted_value.is_empty()
            && k.value.value_type == CellValueType::Unknown
    };
    match cell.contents.as_slice() {
        [first, rest @ ..] if first.content_type == TableCellContentType::Block => {
            !rest.iter().all(empty)
        }
        all => all.len() > 1,
    }
}

/// How far `cell`'s content is turned, in radians.
fn turn_of(c: &TableCell) -> f64 {
    let own = c.style.as_ref().filter(|s| s.sets(P::ROTATION));
    [
        c.contents.first().map_or(0.0, |k| k.rotation),
        c.rotation,
        own.map_or(0.0, |s| s.rotation),
    ]
    .into_iter()
    .find(|angle| *angle != 0.0)
    .unwrap_or(0.0)
}

/// How far `cell` itself turns its content, in radians; None when it leaves it
/// to its cell style.
pub(crate) fn own_turn(cell: &TableCell) -> Option<f64> {
    let turn = turn_of(cell);
    let says = turn != 0.0
        || cell.style.as_ref().is_some_and(|s| s.sets(P::ROTATION))
        || cell.contents.first().is_some_and(|c| c.sets(P::ROTATION));
    says.then_some(turn)
}

/// How many quarters of a turn `cell` itself gives its content, 0 to 3; None
/// when it is turned otherwise.
pub(crate) fn quarters(cell: &TableCell) -> Option<u8> {
    quarters_in(turn_of(cell))
}

/// How many quarters of a turn `angle` is, 0 to 3, if it is so many.
pub(crate) fn quarters_in(angle: f64) -> Option<u8> {
    let turns = angle / std::f64::consts::FRAC_PI_2;
    let whole = turns.round();
    let near = turns.is_finite() && (turns - whole).abs() < 1e-6;
    near.then(|| whole.rem_euclid(4.0) as u8)
}

/// Whether the rows of `table` go up from its insertion point.
pub(crate) fn flows_up(cad: &CadDocument, table: &Table) -> bool {
    let own = table
        .legacy_style_override
        .as_ref()
        .and_then(|o| o.flow_direction);
    match own {
        Some(direction) => direction == 1,
        None => style_of(cad, table).is_some_and(|s| s.flow_direction == TableFlowDirection::Up),
    }
}

/// How the cell at `row` and `column` looks.
pub(crate) fn look(cad: &CadDocument, table: &Table, row: usize, column: usize) -> Look {
    looks(cad, table)(row, column)
}

/// How each cell looks, by its row and column.
pub(crate) fn looks<'a>(
    cad: &'a CadDocument,
    table: &'a Table,
) -> impl Fn(usize, usize) -> Look + 'a {
    let sheet = Sheet::of(cad, table);
    move |row, column| sheet.look(row, column, &sheet.cell(row, column))
}

/// How high each cell's text and margins need its rows to be, from the first
/// row it is in to the last.
pub(crate) fn row_needs(cad: &CadDocument, table: &Table) -> Vec<(usize, usize, f64)> {
    let mut needs = Vec::new();
    let sheet = Sheet::of(cad, table);
    let room = Room::of(&sheet);
    for (row, line) in table.rows.iter().enumerate() {
        for column in 0..line.cells.len().min(sheet.columns) {
            if sheet.anchor(row, column) != (row, column) {
                continue;
            }
            let cell = sheet.cell(row, column);
            let look = sheet.look(row, column, &cell).inset(&cell);
            let (bottom, right) = room.end(&sheet, row, column);
            let width: f64 = table.columns[column..=right].iter().map(|c| c.width).sum();
            let wide = width - look.left - look.right;
            let need = rise(&cell, &look, look.width_factor(cad), wide) + look.top + look.bottom;
            needs.push((row, bottom, need));
        }
    }
    needs
}

/// Raises the rows of `table` where they are lower than `needs` says
/// ([`row_needs`]), never lowers one. A text over merged rows raises the last
/// of them.
pub(crate) fn raise_rows(table: &mut Table, mut needs: Vec<(usize, usize, f64)>) {
    // Cells of one row first, so a merged one adds only what they lack.
    needs.sort_by_key(|(top, bottom, _)| bottom - top);
    for (top, bottom, need) in needs {
        let have: f64 = table.rows[top..=bottom].iter().map(|r| r.height).sum();
        if need > have + 1e-9 * need {
            table.rows[bottom].height += need - have;
        }
    }
}

/// Raises the rows of `table` to what their texts need, never lowers one.
pub(crate) fn fit_rows(cad: &CadDocument, table: &mut Table) {
    let needs = row_needs(cad, table);
    raise_rows(table, needs);
}

/// The parts `table` is drawn by, on its layer, the blocks in its cells as
/// large as `boxes` says; None when it holds what ours does not draw yet
/// ([`undrawable`]).
pub(crate) fn generate(
    cad: &CadDocument,
    table: &Table,
    boxes: BlockBox<'_>,
) -> Option<Vec<EntityType>> {
    generate_with(cad, table, boxes, &AllGiven::new())
}

/// [`generate`], with the bars, the icons and the lines round cells `given`
/// by the rules of the table; the rest they give is in `table`.
pub(crate) fn generate_with(
    cad: &CadDocument,
    table: &Table,
    boxes: BlockBox<'_>,
    given: &AllGiven,
) -> Option<Vec<EntityType>> {
    if undrawable(cad, table).is_some() {
        return None;
    }
    let table = &*said_by_fields(cad, table);
    let sheet = Sheet::of(cad, table);
    let sign = if flows_up(cad, table) { 1.0 } else { -1.0 };
    let mut xs = vec![0.0];
    for column in &table.columns {
        xs.push(xs.last().copied().unwrap_or(0.0) + column.width);
    }
    let mut ys = vec![0.0];
    for row in &table.rows {
        ys.push(ys.last().copied().unwrap_or(0.0) + sign * row.height);
    }
    if !xs.iter().chain(&ys).all(|v| v.is_finite()) {
        return None;
    }
    let layer = &table.common.layer;
    let mut fills = Vec::new();
    let mut texts = Vec::new();
    let mut outlines = Vec::new();
    let mut room = Room::of(&sheet);
    for row in 0..table.rows.len() {
        for column in 0..sheet.columns {
            if sheet.anchor(row, column) != (row, column) {
                continue;
            }
            let (last_row, last_column) = sheet.range(row, column).map_or((row, column), |i| {
                (sheet.merged[i].bottom_row, sheet.merged[i].right_col)
            });
            let cell = sheet.cell(row, column);
            let mut look = sheet.look(row, column, &cell).inset(&cell);
            let within = |last_row: usize, last_column: usize| {
                let (a, b) = (ys[row], ys[last_row + 1]);
                [xs[column], xs[last_column + 1], a.max(b), a.min(b)]
            };
            let [x0, x1, top, bottom] = within(last_row, last_column);
            if let Some(color) = look.fill {
                fills.push(filled(layer, [x0, x1, top, bottom], color));
            }
            let given = given.get(&(row, column));
            if let Some(given) = given {
                fills.extend(under(layer, given, &look, [x0, x1, top, bottom]));
                make_room(given, &mut look, top - bottom);
                let color = given.outline.into_iter();
                outlines.extend(color.flat_map(|c| outline(layer, c, [x0, x1, top, bottom])));
            }
            if given.is_some_and(|given| given.only == Some(true)) {
                continue;
            }
            let value = cell.text_value();
            if shows_block(&cell) {
                texts.extend(picture(
                    cad,
                    layer,
                    &look,
                    &cell,
                    [x0, x1, top, bottom],
                    boxes,
                ));
            } else if !value.is_empty() {
                let (last_row, last_column) = room.end(&sheet, row, column);
                let within = within(last_row, last_column);
                let tall = within[2] - within[3] - look.top - look.bottom;
                let at = (row, column);
                let mut set = setting(&sheet, &mut room, at, &cell, &look, (&xs, tall));
                // One with codes of its own takes no others inside of it.
                if given.is_some_and(|given| given.strike) && !emphasis_of(&set.value).strike {
                    set.value = Cow::Owned(format!("{{\\K{}}}", set.value));
                }
                let turn = look.quarters().unwrap_or_default();
                texts.push(text(cad, layer, &look, &set, turn, within));
            }
        }
    }
    let mut lines = Vec::new();
    let rows = table.rows.len();
    for (line, y) in ys.iter().enumerate() {
        let borders = (0..sheet.columns).map(|column| {
            let above = (line > 0).then(|| (line - 1, column, Side::Bottom));
            let below = (line < rows).then_some((line, column, Side::Top));
            let crossed = line < rows && room.crosses(true, line, column);
            sheet.between(crossed, above, below)
        });
        for (from, to, border) in runs(borders) {
            draw(
                cad,
                layer,
                &border,
                [xs[from], *y],
                [xs[to], *y],
                &mut lines,
            );
        }
    }
    for (line, x) in xs.iter().enumerate() {
        let borders = (0..rows).map(|row| {
            let before = (line > 0).then(|| (row, line - 1, Side::Right));
            let after = (line < sheet.columns).then_some((row, line, Side::Left));
            let crossed = line < sheet.columns && room.crosses(false, row, line);
            sheet.between(crossed, before, after)
        });
        for (from, to, border) in runs(borders) {
            draw(
                cad,
                layer,
                &border,
                [*x, ys[from]],
                [*x, ys[to]],
                &mut lines,
            );
        }
    }
    fills.append(&mut texts);
    fills.append(&mut lines);
    fills.append(&mut outlines);
    Some(fills)
}

/// Neighboring equal borders as one, from which place to which: AutoCAD and
/// ProgeCAD draw a grid line whole where it does not change.
fn runs(borders: impl Iterator<Item = Option<Border>>) -> Vec<(usize, usize, Border)> {
    let mut runs: Vec<(usize, usize, Border)> = Vec::new();
    for (at, border) in borders.enumerate() {
        let Some(border) = border else {
            continue;
        };
        match runs.last_mut() {
            Some((_, to, last)) if *to == at && *last == border => *to = at + 1,
            _ => runs.push((at, at + 1, border)),
        }
    }
    runs
}

/// A border's line, or two when it is double.
fn draw(
    cad: &CadDocument,
    layer: &str,
    border: &Border,
    from: [f64; 2],
    to: [f64; 2],
    out: &mut Vec<EntityType>,
) {
    let gap = border.double.filter(|gap| gap.is_finite() && *gap > 0.0);
    let offsets: &[f64] = if gap.is_some() { &[0.5, -0.5] } else { &[0.0] };
    let level = from[1] == to[1];
    let linetype = border
        .linetype
        .and_then(|h| cad.line_types.iter().find(|l| l.handle == h));
    for offset in offsets {
        let d = offset * gap.unwrap_or(0.0);
        let (dx, dy) = if level { (0.0, d) } else { (d, 0.0) };
        let at = |p: [f64; 2]| Vector3::new(p[0] + dx, p[1] + dy, 0.0);
        let mut line = Line::from_points(at(from), at(to));
        let common = &mut line.common;
        common.layer = layer.to_owned();
        common.color = border.color;
        common.line_weight = border.weight;
        common.linetype = linetype.map_or_else(|| "ByBlock".to_owned(), |l| l.name.clone());
        common.linetype_handle = border.linetype.filter(|_| linetype.is_some());
        out.push(EntityType::Line(line));
    }
}

/// Whether `cell`'s block is as large as fits in it (AutoCAD's AutoFit): as
/// tables below R2010 say it, or as later ones do.
fn fits(cell: &TableCell) -> bool {
    let auto = P::AUTO_SCALE.bits() as i32;
    let own = cell.style.as_ref();
    cell.auto_fit
        || cell
            .contents
            .first()
            .is_some_and(|k| k.format_property_flags & auto != 0)
        || own.is_some_and(|s| s.content_property_flags & auto != 0)
}

/// A cell's block in its box (`x0`, `x1`, `top`, `bottom`), within its
/// margins: a reference where its alignment says, as large as fits or at its
/// scale. None for one that draws nothing.
fn picture(
    cad: &CadDocument,
    layer: &str,
    look: &Look,
    cell: &TableCell,
    within: [f64; 4],
    boxes: BlockBox<'_>,
) -> Option<EntityType> {
    let content = cell.contents.first()?;
    let handle = content.block_handle?;
    let record = cad.block_records.iter().find(|r| r.handle == handle)?;
    let drawn = boxes(handle)?;
    let turn = turn_of(cell);
    let (sin, cos) = turn.sin_cos();
    let (low, high) = (drawn.min(), drawn.max());
    let corners = [
        (low.x(), low.y()),
        (high.x(), low.y()),
        (high.x(), high.y()),
        (low.x(), high.y()),
    ]
    .map(|(x, y)| (x * cos - y * sin, x * sin + y * cos));
    let least = |of: fn(&(f64, f64)) -> f64| corners.iter().map(of).fold(f64::MAX, f64::min);
    let most = |of: fn(&(f64, f64)) -> f64| corners.iter().map(of).fold(f64::MIN, f64::max);
    let (left, foot) = (least(|p| p.0), least(|p| p.1));
    let (width, height) = (most(|p| p.0) - left, most(|p| p.1) - foot);
    let [x0, x1, top, bottom] = within;
    let (x0, x1) = (x0 + look.left, x1 - look.right);
    let (y0, y1) = (bottom + look.bottom, top - look.top);
    let scale = if fits(cell) {
        let of = |room: f64, size: f64| if size > 0.0 { room / size } else { f64::MAX };
        of(x1 - x0, width).min(of(y1 - y0, height))
    } else {
        // Later tables keep it with the content, those below R2010 apart.
        [content.scale, cell.block_scale]
            .into_iter()
            .find(|s| *s != 1.0)
            .unwrap_or(1.0)
    };
    // A block that is a point, or a cell with no room.
    if !(scale.is_finite() && scale > 0.0 && scale < f64::MAX) {
        return None;
    }
    let place = usize::try_from(look.alignment)
        .ok()
        .filter(|a| (1..=9).contains(a))
        .unwrap_or(5)
        - 1;
    let at = |low: f64, high: f64, size: f64, along: usize| {
        low + (high - low - size) * along as f64 / 2.0
    };
    let x = at(x0, x1, width * scale, place % 3);
    let y = at(y0, y1, height * scale, 2 - place / 3);
    let corner = Vector3::new(x - left * scale, y - foot * scale, 0.0);
    let mut insert = Insert::new(record.name.clone(), corner);
    insert.set_x_scale(scale);
    insert.set_y_scale(scale);
    insert.set_z_scale(scale);
    insert.rotation = turn;
    insert.common.layer = layer.to_owned();
    insert.common.color = look.color;
    Some(EntityType::Insert(insert))
}

/// A cell's text in its box (`x0`, `x1`, `top`, `bottom`), within its
/// margins: an MTEXT set as `set` says and turned `turn` quarters.
fn text(
    cad: &CadDocument,
    layer: &str,
    look: &Look,
    set: &Setting<'_>,
    turn: u8,
    cell: [f64; 4],
) -> EntityType {
    let [x0, x1, top, bottom] = cell;
    let (x0, x1) = (x0 + look.left, x1 - look.right);
    let place = set.alignment - 1;
    // One that begins somewhere else goes on from there.
    let across = set.begins.map_or(place % 3, |_| 0);
    let down = place / 3;
    // Which corner, side or middle of the text, as it is read, is there.
    let (along, under) = match turn {
        1 => (2 - down, across),
        2 => (2 - across, 2 - down),
        3 => (down, 2 - across),
        _ => (across, down),
    };
    let attachment = [
        AttachmentPoint::TopLeft,
        AttachmentPoint::TopCenter,
        AttachmentPoint::TopRight,
        AttachmentPoint::MiddleLeft,
        AttachmentPoint::MiddleCenter,
        AttachmentPoint::MiddleRight,
        AttachmentPoint::BottomLeft,
        AttachmentPoint::BottomCenter,
        AttachmentPoint::BottomRight,
    ][3 * under + along];
    let x = set.begins.unwrap_or([x0, (x0 + x1) / 2.0, x1][across]);
    let (high, low) = (top - look.top, bottom + look.bottom);
    let y = [high, (high + low) / 2.0, low][down];
    let value = if look.bold {
        thick(&set.value, look.face(cad).family.as_deref())
    } else {
        Cow::Borrowed(&*set.value)
    };
    let mut text = MText::with_value(&*value, Vector3::new(x, y, 0.0));
    text.height = set.height;
    text.rectangle_width = if set.wraps { (x1 - x0).max(0.0) } else { 0.0 };
    text.rotation = f64::from(turn) * std::f64::consts::FRAC_PI_2;
    text.attachment_point = attachment;
    if let Some(style) = look
        .text_style
        .and_then(|h| cad.text_styles.iter().find(|s| s.handle == h))
    {
        text.style.clone_from(&style.name);
    }
    text.common.layer = layer.to_owned();
    text.common.color = look.color;
    EntityType::MText(Box::new(text))
}

#[cfg(test)]
#[path = "table_block_tests.rs"]
mod tests;
