//! How a table's cells look (ADR 0069 D5): the height, the color and the
//! emphasis of their texts, their fill, their borders and how they show
//! numbers. A cell keeps only what differs from its table style.

use acadrust::entities::table::{
    BorderPropertyFlags as B, CellBorder, CellEdgeFlags as E, CellRange, CellStateFlags,
    CellStylePropertyFlags as P, CellStyleType,
};
use acadrust::entities::{CellContent, CellStyle, Table, TableCell};
use acadrust::{CadDocument, types::Color as CodecColor};

use crate::cell_text::{
    Face, MOST_DECIMALS, NumberFormat, decimals_typed, emphasize, keep_plain, number_format,
    set_number_format,
};
use crate::entity::Color;
use crate::error::DocumentResult;
use crate::table_block::{Look, applied, looks, own_turn, quarters_in, shows_block};
use crate::table_clip::whole;
use crate::table_dress::Formats;
use crate::table_edit::{CellBox, cut, refused, touches};
use crate::table_flow::{Fitting, Flow, Over};
use crate::table_lists::indent_cells;
use crate::table_props::{CellLocks, kinds, text_style};
use crate::table_scale::{row_style_id, style_of};
use crate::translate::color_to_codec;

/// The borders of a box of cells.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CellBorders {
    /// All, seen.
    All,
    /// Those round the box, seen.
    Outer,
    /// Those between its cells, seen.
    Inner,
    /// The one over it, seen.
    Top,
    /// The one under it, seen.
    Bottom,
    /// None is seen.
    Hidden,
    /// All as the table style has them.
    Style,
}

impl CellBorders {
    /// All of them.
    pub const ALL: [Self; 7] = [
        Self::All,
        Self::Outer,
        Self::Inner,
        Self::Top,
        Self::Bottom,
        Self::Hidden,
        Self::Style,
    ];

    /// Its stable name.
    pub fn name(self) -> &'static str {
        match self {
            Self::All => "all",
            Self::Outer => "outer",
            Self::Inner => "inner",
            Self::Top => "top",
            Self::Bottom => "bottom",
            Self::Hidden => "none",
            Self::Style => "style",
        }
    }
}

/// A change to how cells look.
#[derive(Clone, Debug, PartialEq)]
pub enum CellFormat {
    /// The height of their texts.
    Height(f64),
    /// Their texts a step higher, or lower.
    Grow(bool),
    /// The color of their texts; None, the table style's.
    Color(Option<Color>),
    /// Their fill, [`Color::None`] for none; None, the table style's.
    Fill(Option<Color>),
    /// Their texts written so; what is None stays as each has it.
    Emphasis {
        /// With thick letters.
        bold: Option<bool>,
        /// With letters that lean.
        italic: Option<bool>,
        /// With a line under them.
        underline: Option<bool>,
    },
    /// Their lines from side to side, but the last of each paragraph: in as
    /// many as they need, and not centered over other cells; or no longer so.
    Justify(bool),
    /// How those longer than their cell are set.
    Fitting(Fitting),
    /// Their letters one under another, or no longer so.
    Stack(bool),
    /// Centered over the empty cells after theirs in the box, which stay
    /// apart; with None, no longer so. Titles and merged cells are left as
    /// they are.
    Over(Option<Over>),
    /// Their borders.
    Borders(CellBorders),
    /// How they show numbers; None, as they were typed.
    Number(Option<NumberFormat>),
    /// Their numbers with so many decimals more, or fewer.
    Decimals(i8),
    /// Their numbers with a comma every three figures, or without; one with
    /// no format takes two decimals too.
    Thousands(bool),
    /// Their texts a step farther from the side of their cell, or nearer.
    Indent(bool),
    /// The text style of their texts, by its name; None, the table style's.
    TextStyle(Option<String>),
    /// Their texts turned so many quarters, 0 to 3.
    Turn(u8),
    /// The margins at their sides, and over and under their texts; what is
    /// None stays as each has it.
    Margins {
        /// At their left and their right.
        across: Option<f64>,
        /// Over and under.
        up: Option<f64>,
    },
    /// Their cell style, by its number in the table style; 0, that of their
    /// row or column.
    Kind(i32),
    /// What of them is locked.
    Locks(CellLocks),
    /// All as the table style says; what they hold stays.
    Clear,
}

impl CellFormat {
    /// Whether cells can have it.
    pub(crate) fn check(&self) -> DocumentResult<()> {
        let sound = match self {
            Self::Height(height) => height.is_finite() && *height > 0.0,
            Self::Color(color) => *color != Some(Color::None),
            Self::Number(Some(format)) => format.is_valid(),
            Self::Turn(quarters) => *quarters < 4,
            Self::Margins { across, up } => across
                .iter()
                .chain(up)
                .all(|margin| margin.is_finite() && *margin >= 0.0),
            _ => true,
        };
        sound
            .then_some(())
            .ok_or_else(|| refused("no cell can have that format"))
    }

    /// Whether it changes how numbers are shown.
    pub(crate) fn is_of_numbers(&self) -> bool {
        matches!(
            self,
            Self::Number(_) | Self::Decimals(_) | Self::Thousands(_)
        )
    }
}

/// The step from a height to the next one: about its tenth, 1, 2 or 5 of
/// some unit, so 4.5 goes to 5 and 0.18 to 0.2.
fn step(height: f64) -> f64 {
    let tenth = height / 10.0;
    let unit = 10_f64.powf(tenth.log10().floor());
    let far = |s: &f64| (s / tenth).ln().abs();
    [1.0, 2.0, 5.0, 10.0]
        .map(|times| times * unit)
        .into_iter()
        .min_by(|a, b| far(a).total_cmp(&far(b)))
        .unwrap_or(unit)
}

/// The next height over `height`, or under it.
fn grown(height: f64, up: bool) -> f64 {
    let step = step(height);
    let steps = height / step;
    let next = if up {
        (steps + 1e-6).floor() + 1.0
    } else {
        (steps - 1e-6).ceil() - 1.0
    };
    // With no more figures than the step has.
    format!("{:.12e}", next * step)
        .parse()
        .ok()
        .filter(|h| *h > 0.0)
        .unwrap_or(height)
}

/// The style of `cell`, in the form R2010 brought, for changing it.
pub(crate) fn own_style(cell: &mut TableCell) -> &mut CellStyle {
    if cell.style.as_ref().is_some_and(|s| s.legacy_override_bits) {
        *cell = cell.binary_layout().into_owned();
    }
    cell.style.get_or_insert_with(|| CellStyle {
        style_type: CellStyleType::Cell,
        ..CellStyle::new()
    })
}

/// Makes `property` of `cell` its own, or its table style's: what `style`
/// and `content` write is kept in both, as AutoCAD reads it from the content
/// and one with nothing yet has it in the cell.
fn own(
    cell: &mut TableCell,
    property: P,
    keep: bool,
    style: impl FnOnce(&mut CellStyle),
    content: impl Fn(&mut CellContent),
) {
    let bit = property.bits() as i32;
    let of_cell = own_style(cell);
    of_cell.property_flags.remove(property);
    if keep {
        of_cell.override_flags |= bit;
        style(of_cell);
    } else {
        of_cell.override_flags &= !bit;
    }
    for each in &mut cell.contents {
        each.format_property_flags &= !bit;
        if keep && P::from_bits_retain(OF_CONTENT).contains(property) {
            each.format_override_flags |= bit;
            content(each);
        } else {
            each.format_override_flags &= !bit;
        }
    }
}

/// Gives the text of `cell` the color `color`, or its table style's.
pub(crate) fn set_color(cell: &mut TableCell, color: Option<CodecColor>) {
    let new = color.unwrap_or(CodecColor::ByBlock);
    own(
        cell,
        P::CONTENT_COLOR,
        color.is_some(),
        |s| s.content_color = new,
        |c| c.color = new,
    );
}

/// Fills `cell` with `color`, or as its table style says; with a None inside,
/// with nothing.
pub(crate) fn set_fill(cell: &mut TableCell, color: Option<Option<CodecColor>>) {
    let some = color.flatten();
    let fill = |s: &mut CellStyle| {
        s.fill_enabled = some.is_some();
        s.background_color = some.unwrap_or(CodecColor::ByBlock);
    };
    own(cell, P::BACKGROUND_COLOR, color.is_some(), fill, |_| {});
}

/// The properties a cell's contents can have of their own.
const OF_CONTENT: u32 = 0x1ff;

/// Turns the text of `cell`, which looks as `now` says, so many quarters.
pub(crate) fn turn(cell: &mut TableCell, now: &Look, quarters: u8) {
    if now.quarters() != Some(quarters) {
        let given = quarters_in(now.given_turn) == Some(quarters);
        set_turn(cell, (!given).then_some(quarters));
    }
}

/// Turns the text of `cell` so many quarters, or as its cell style says.
pub(crate) fn set_turn(cell: &mut TableCell, quarters: Option<u8>) {
    if quarters.is_none() && own_turn(cell).is_none() {
        return;
    }
    let angle = f64::from(quarters.unwrap_or(0)) * std::f64::consts::FRAC_PI_2;
    own(
        cell,
        P::ROTATION,
        quarters.is_some(),
        |s| s.rotation = angle,
        |c| c.rotation = angle,
    );
    // What says nothing keeps no angle: older tables have it apart.
    if quarters.is_none() {
        if let Some(style) = &mut cell.style {
            style.rotation = 0.0;
        }
        cell.contents.iter_mut().for_each(|c| c.rotation = 0.0);
    }
    cell.rotation = angle;
}

fn set_height(cell: &mut TableCell, height: f64) {
    own(
        cell,
        P::TEXT_HEIGHT,
        true,
        |s| s.text_height = height,
        |c| c.text_height = height,
    );
}

/// Takes from `cell` all the format of its own but where its block goes in
/// it, and, with `keep_side`, its alignment.
fn clear(cell: &mut TableCell, keep_side: bool) {
    emphasize(cell, &Face::default(), |emphasis| {
        *emphasis = Default::default()
    });
    if cell.style.is_some() {
        let mut kept = P::ROTATION | P::BLOCK_SCALE | P::AUTO_SCALE;
        if keep_side {
            kept |= P::ALIGNMENT;
        }
        let style = own_style(cell);
        let plain = CellStyle::new();
        *style = CellStyle {
            style_type: style.style_type,
            property_flags: style.property_flags & kept,
            override_flags: style.override_flags & kept.bits() as i32,
            content_property_flags: style.content_property_flags & kept.bits() as i32,
            content_format_override_flags: style.content_format_override_flags & kept.bits() as i32,
            rotation: style.rotation,
            scale: style.scale,
            alignment: style.alignment,
            ..plain
        };
        if style.property_flags.is_empty()
            && style.override_flags | style.content_property_flags == 0
        {
            cell.style = None;
        }
    }
    let kept = (P::DATA_TYPE | P::DATA_FORMAT | P::ROTATION | P::BLOCK_SCALE | P::AUTO_SCALE).bits()
        as i32;
    for content in &mut cell.contents {
        content.format_override_flags &= kept;
        content.format_property_flags &= kept;
    }
}

/// Shows or hides the border of `cell` at `edge`, or leaves it to its table
/// style with None.
pub(crate) fn set_border(cell: &mut TableCell, edge: E, seen: Option<bool>) {
    if seen.is_none() && cell.style.is_none() {
        return;
    }
    // A shared edge would leave it to the cell beside it.
    cell.virtual_edge &= !(edge.bits() as i16);
    let style = own_style(cell);
    let border = match edge {
        E::TOP => &mut style.top_border,
        E::RIGHT => &mut style.right_border,
        E::BOTTOM => &mut style.bottom_border,
        _ => &mut style.left_border,
    };
    if let Some(seen) = seen {
        border.invisible = !seen;
        border.override_flags |= B::INVISIBILITY;
        style.applied_border_edges |= edge;
    } else {
        *border = CellBorder::new();
        style.applied_border_edges -= edge;
    }
}

/// The four lines round a cell, each with how the cell beyond it calls it.
pub(crate) const EDGES: [(E, E); 4] = [
    (E::TOP, E::BOTTOM),
    (E::BOTTOM, E::TOP),
    (E::LEFT, E::RIGHT),
    (E::RIGHT, E::LEFT),
];

/// What `cell` sets of its line at `edge`, if it sets something.
pub(crate) fn border_of(cell: &TableCell, edge: E) -> Option<CellBorder> {
    applied(cell.binary_layout().style.as_ref()?, edge).cloned()
}

/// The cells beyond the line at `edge` of the cells `own`, one or those of a
/// merged range, in a table of `size` rows and columns with the merged
/// `ranges`, and how they call that line. One that goes on past `own` keeps
/// its border: the cell's own is enough.
pub(crate) fn facing(
    ranges: &[CellRange],
    size: (usize, usize),
    own: CellBox,
    edge: E,
) -> (E, Vec<(usize, usize)>) {
    let other = EDGES
        .iter()
        .find(|(each, _)| *each == edge)
        .map_or(edge, |(_, other)| *other);
    let across = matches!(edge, E::TOP | E::BOTTOM);
    let beside = match edge {
        E::TOP => own[0].checked_sub(1),
        E::BOTTOM => Some(own[2] + 1).filter(|row| *row < size.0),
        E::LEFT => own[1].checked_sub(1),
        _ => Some(own[3] + 1).filter(|column| *column < size.1),
    };
    let (from, to) = if across {
        (own[1], own[3])
    } else {
        (own[0], own[2])
    };
    let mut found = Vec::new();
    for at in beside.map(|_| from..=to).into_iter().flatten() {
        let beside = beside.unwrap_or_default();
        let next = whole(ranges, if across { (beside, at) } else { (at, beside) });
        let (first, end) = if across {
            (next[1], next[3])
        } else {
            (next[0], next[2])
        };
        let anchor = (next[0], next[1]);
        if first >= from && end <= to && !found.contains(&anchor) {
            found.push(anchor);
        }
    }
    (other, found)
}

/// Changes the borders of the box `cells` of `table`; of a line between two
/// cells, on both, so neither says otherwise.
fn set_borders(table: &mut Table, cells: CellBox, which: CellBorders) {
    let [top, left, bottom, right] = cells;
    let ranges = table.canonical_merged_ranges();
    let size = (table.rows.len(), table.columns.len());
    for row in top..=bottom {
        for column in left..=right {
            let own = whole(&ranges, (row, column));
            let inside = own[0] >= top && own[1] >= left && own[2] <= bottom && own[3] <= right;
            if !inside || (own[0], own[1]) != (row, column) {
                continue;
            }
            let rims = [
                own[0] == top,
                own[2] == bottom,
                own[1] == left,
                own[3] == right,
            ];
            for ((edge, _), rim) in EDGES.into_iter().zip(rims) {
                let seen = match which {
                    CellBorders::All => Some(true),
                    CellBorders::Hidden => Some(false),
                    CellBorders::Style => None,
                    CellBorders::Outer if rim => Some(true),
                    CellBorders::Inner if !rim => Some(true),
                    CellBorders::Top if rim && edge == E::TOP => Some(true),
                    CellBorders::Bottom if rim && edge == E::BOTTOM => Some(true),
                    _ => continue,
                };
                set_border(&mut table.rows[row].cells[column], edge, seen);
                let (other, beside) = facing(&ranges, size, own, edge);
                for (row, column) in beside {
                    set_border(&mut table.rows[row].cells[column], other, seen);
                }
            }
        }
    }
}

/// Changes how the cells `cells` of `table` look; what they hold stays. In a
/// table made from the drawing's blocks, `tied` tells the cells that follow
/// them. The merged cells the box has a part of only are left as they are.
pub(crate) fn format_cells(
    cad: &CadDocument,
    table: &mut Table,
    cells: CellBox,
    format: &CellFormat,
    tied: &dyn Fn(usize, usize) -> bool,
) -> DocumentResult<()> {
    if let CellFormat::Borders(which) = format {
        set_borders(table, cells, *which);
        return Ok(());
    }
    if let CellFormat::Indent(deeper) = format {
        return indent_cells(cad, table, cells, *deeper, tied);
    }
    if *format == CellFormat::Clear {
        set_borders(table, cells, CellBorders::Style);
    }
    if let CellFormat::Kind(kind) = format
        && *kind != 0
        && kinds(cad, table).iter().all(|(id, _)| id != kind)
    {
        return Err(refused("the table style has no such cell style"));
    }
    let old = table.clone();
    let looks = looks(cad, &old);
    let cut = cut(&old, cells);
    let ranges = old.canonical_merged_ranges();
    let style = style_of(cad, &old);
    let formats = Formats::of(style);
    // Whether some cell can be centered over others.
    let mut found = false;
    let [top, left, bottom, right] = cells;
    if let CellFormat::Over(Some(over)) = format {
        let one = match over {
            Over::Row => left == right,
            Over::Column => top == bottom,
        };
        if one {
            return Err(refused("a text is centered over several cells"));
        }
    }
    for row in top..=bottom {
        for column in left..=right {
            if cut.iter().any(|c| touches(c, [row, column, row, column])) {
                continue;
            }
            let look = looks(row, column);
            let given = formats.at(&old, row, column);
            let cell = &mut table.rows[row].cells[column];
            match format {
                CellFormat::Height(_) | CellFormat::Grow(_) if look.fixed => {
                    return Err(refused("the text style of these cells has a fixed height"));
                }
                CellFormat::Height(height) => set_height(cell, *height),
                CellFormat::Grow(up) => set_height(cell, grown(look.height, *up)),
                CellFormat::Color(color) => set_color(cell, color.map(color_to_codec)),
                CellFormat::Fill(color) => {
                    let new = |color: Color| (color != Color::None).then(|| color_to_codec(color));
                    set_fill(cell, color.map(new));
                }
                CellFormat::Emphasis {
                    bold,
                    italic,
                    underline,
                } => {
                    let face = look.face(cad);
                    emphasize(cell, &face, |emphasis| {
                        emphasis.bold = bold.unwrap_or(emphasis.bold);
                        emphasis.italic = italic.unwrap_or(emphasis.italic);
                        emphasis.underline = underline.unwrap_or(emphasis.underline);
                    });
                }
                CellFormat::Justify(justified) => {
                    let face = look.face(cad);
                    emphasize(cell, &face, |emphasis| {
                        emphasis.justified = *justified;
                    });
                    if *justified && !shows_block(cell) {
                        Flow::change(cell, |flow| {
                            flow.fitting = Fitting::Wrap;
                            flow.stacked = false;
                            flow.over = flow.over.filter(|over| *over != Over::Row);
                        });
                    }
                }
                // They are of texts alone.
                CellFormat::Fitting(_) | CellFormat::Stack(_) | CellFormat::Over(_)
                    if shows_block(cell) => {}
                CellFormat::Fitting(fitting) => {
                    Flow::change(cell, |flow| flow.fitting = *fitting);
                }
                CellFormat::Stack(stacked) => {
                    Flow::change(cell, |flow| flow.stacked = *stacked);
                    if *stacked {
                        turn(cell, &look, 0);
                    }
                }
                CellFormat::Over(over) => {
                    let apart = !ranges.iter().any(|r| r.contains(row, column))
                        && row_style_id(style, &old, row) != 1;
                    if apart {
                        found = true;
                        Flow::change(cell, |flow| flow.over = *over);
                        if *over == Some(Over::Row) {
                            let face = look.face(cad);
                            emphasize(cell, &face, |each| each.justified = false);
                        }
                    }
                }
                CellFormat::TextStyle(name) => {
                    let new = name.as_deref().map(|n| text_style(cad, n)).transpose()?;
                    let (style, name) = new.clone().unzip();
                    let name = name.unwrap_or_default();
                    own(
                        cell,
                        P::TEXT_STYLE,
                        new.is_some(),
                        |s| (s.text_style_handle, s.text_style_name) = (style, name.clone()),
                        |c| {
                            (c.text_style_handle, c.text_style_name) = (style, name.clone());
                        },
                    );
                }
                // A block is turned by who put it there.
                CellFormat::Turn(_) if shows_block(cell) => {}
                CellFormat::Turn(quarters) => {
                    turn(cell, &look, *quarters);
                    Flow::change(cell, |flow| flow.stacked = false);
                }
                CellFormat::Margins { across, up } => {
                    type Set = fn(&mut CellStyle, f64);
                    let sides: [(P, Option<f64>, Set); 4] = [
                        (P::MARGIN_LEFT, *across, |s, m| s.margin_left = m),
                        (P::MARGIN_RIGHT, *across, |s, m| s.margin_right = m),
                        (P::MARGIN_TOP, *up, |s, m| s.margin_top = m),
                        (P::MARGIN_BOTTOM, *up, |s, m| s.margin_bottom = m),
                    ];
                    // They are written all together: the others as they are.
                    let now = own_style(cell);
                    now.margin_override_flags |= 1;
                    for (property, margin, of) in [
                        (P::MARGIN_LEFT, look.left, sides[0].2),
                        (P::MARGIN_RIGHT, look.right, sides[1].2),
                        (P::MARGIN_TOP, look.top, sides[2].2),
                        (P::MARGIN_BOTTOM, look.bottom, sides[3].2),
                    ] {
                        if !now.sets(property) {
                            of(now, margin);
                        }
                    }
                    for (property, margin, set) in sides {
                        if let Some(margin) = margin {
                            own(cell, property, true, |s| set(s, margin), |_| {});
                        }
                    }
                }
                CellFormat::Kind(kind) => cell.style_id = *kind,
                CellFormat::Locks(locks) => {
                    let bits = [
                        (CellStateFlags::CONTENT_LOCKED, locks.content),
                        (CellStateFlags::FORMAT_LOCKED, locks.format),
                    ];
                    for (bit, set) in bits {
                        cell.state.set(bit, set);
                    }
                }
                CellFormat::Number(None) if given.is_some() && !shows_block(cell) => {
                    keep_plain(cell);
                }
                CellFormat::Number(new) => show_numbers(cell, new.as_ref()),
                CellFormat::Decimals(more) => {
                    let mut new = match number_format(cell) {
                        Some(format) => format,
                        None => match decimals_typed(cell) {
                            Some(decimals) => NumberFormat {
                                decimals,
                                ..NumberFormat::default()
                            },
                            None => continue,
                        },
                    };
                    new.decimals = new.decimals.saturating_add_signed(*more).min(MOST_DECIMALS);
                    show_numbers(cell, Some(&new));
                }
                CellFormat::Thousands(thousands) => {
                    let format = number_format(cell).unwrap_or(NumberFormat {
                        decimals: 2,
                        ..NumberFormat::default()
                    });
                    let thousands = *thousands;
                    show_numbers(
                        cell,
                        Some(&NumberFormat {
                            thousands,
                            ..format
                        }),
                    );
                }
                CellFormat::Clear => {
                    let tied = tied(row, column);
                    if !tied {
                        show_numbers(cell, None);
                    }
                    clear(cell, tied);
                    if !shows_block(cell) {
                        set_turn(cell, None);
                    }
                    Flow::default().put(cell);
                }
                CellFormat::Borders(_) | CellFormat::Indent(_) => {}
            }
        }
    }
    if matches!(format, CellFormat::Over(_)) && !found {
        return Err(refused(
            "titles and merged cells are not centered over others",
        ));
    }
    Ok(())
}

/// [`set_number_format`], in a cell that may hold nothing or a block.
pub(crate) fn show_numbers(cell: &mut TableCell, format: Option<&NumberFormat>) {
    if crate::table_block::shows_block(cell) {
        return;
    }
    if cell.contents.is_empty() {
        if format.is_none() {
            return;
        }
        cell.set_text("");
    }
    if number_format(cell).as_ref() != format || format.is_none() {
        set_number_format(cell, format);
    }
}

#[cfg(test)]
#[path = "table_format_tests.rs"]
mod tests;
