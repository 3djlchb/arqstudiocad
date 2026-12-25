//! What a table style says (ADR 0069 D6), as its Modify dialog shows and sets
//! it: which way its rows go, and, for each of its cell styles, what its
//! General, Text and Borders tabs have. What a style holds besides, as a
//! starting table, stays as it was read.

use acadrust::entities::Table;
use acadrust::entities::table::{CellRange, ValueUnitType};
use acadrust::objects::{
    CELL_CLASS_DATA, CELL_CLASS_LABEL, ObjectType, TABLE_GRID_EDGES, TableBorderType,
    TableCellStyleData, TableFlowDirection, TableStyle,
};
use acadrust::types::{LineWeight, Vector3};
use acadrust::{CadDocument, Handle};

use crate::block_table::SampleRowKind;
use crate::cell_text::NumberFormat;
use crate::document::Document;
use crate::entity::Color;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::validate_name;
use crate::table_block::{fit_rows, flows_up, look};
use crate::table_cells::write_cell;
use crate::table_dress::{Formats, dress_cell};
use crate::table_edit::refused;
use crate::table_made::{SampleRow, TableSample, sample_of};
use crate::table_scale::merges;
use crate::table_style_map::whole;
use crate::translate::{color_from_codec, color_to_codec};

/// The linetype of a border with none of its own.
const BY_BLOCK: &str = "ByBlock";
/// The cell styles every table style has: the title's, the header's and the
/// data's, whose names do not change.
pub(crate) const FIXED: std::ops::RangeInclusive<i32> = 1..=3;
/// The first number of a cell style of one's own.
const FIRST_OWN: i32 = 101;
/// The most cell styles a style has: those the codec reads.
const MOST_CELL_STYLES: usize = 64;
/// The most cells a preview has.
const MOST_SAMPLE: usize = 400;

/// A border of a cell style.
#[derive(Clone, Debug, PartialEq)]
pub struct StyleBorder {
    /// Whether it is drawn.
    pub shown: bool,
    /// Its lineweight, in hundredths of a millimetre; -1 ByLayer, -2 ByBlock,
    /// -3 the default one.
    pub weight: i16,
    /// Its linetype's name; ByBlock when it has none of its own.
    pub linetype: String,
    /// Its color.
    pub color: Color,
    /// How far apart its two lines are, when it is double.
    pub double: Option<f64>,
}

/// What a cell style says.
#[derive(Clone, Debug, PartialEq)]
pub struct CellStyleSettings {
    /// Its number: 1 the title's, 2 the header's, 3 the data's; 0 for one not
    /// made yet, which is given its own.
    pub id: i32,
    /// Its name; the fixed ones' as every program writes them, `_TITLE`,
    /// `_HEADER` and `_DATA`.
    pub name: String,
    /// Whether its cells hold data, and not a label.
    pub data: bool,
    /// The color of its cells, if they are filled.
    pub fill: Option<Color>,
    /// Where what its cells hold goes: 1 to 9, along each row from the top.
    pub alignment: u8,
    /// How its cells show numbers; None as they are typed.
    pub format: Option<NumberFormat>,
    /// Whether it has a format ours does not, which stays while `format` is
    /// None.
    pub foreign_format: bool,
    /// The margins at the left and right of its cells.
    pub across: f64,
    /// The margins over and under what its cells hold.
    pub up: f64,
    /// Whether its rows are merged as they are made.
    pub merge: bool,
    /// Its text style's name.
    pub text_style: String,
    /// The height of its texts, where their text style has none of its own.
    pub height: f64,
    /// The color of its texts.
    pub color: Color,
    /// How far its texts are turned, in radians.
    pub turn: f64,
    /// Its borders: the top one, the inside horizontal ones, the bottom one,
    /// the left one, the inside vertical ones and the right one.
    pub borders: [StyleBorder; 6],
}

/// What a table style says.
#[derive(Clone, Debug, PartialEq)]
pub struct TableStyleSettings {
    /// Whether its rows go up from the table's insertion point.
    pub up: bool,
    /// Its cell styles: the title's, the header's, the data's and its own.
    pub cells: Vec<CellStyleSettings>,
}

impl TableStyleSettings {
    /// What `style`, a [`whole`] one, says.
    pub(crate) fn of(cad: &CadDocument, style: &TableStyle) -> Self {
        let mut cells: Vec<CellStyleSettings> = style
            .cell_styles()
            .map(|named| {
                let own = &named.cell_style;
                let format = &own.content_format;
                let unit = u32::try_from(format.value_unit_type).map(ValueUnitType::from);
                let read = unit
                    .ok()
                    .and_then(|unit| NumberFormat::read(&format.value_format_string, unit));
                let text_style = cad
                    .text_styles
                    .iter()
                    .find(|s| s.handle == format.text_style);
                let (across, up) = own
                    .margins()
                    .unwrap_or((style.horizontal_margin, style.vertical_margin));
                CellStyleSettings {
                    id: named.id,
                    name: named.name.clone(),
                    data: named.style_type != CELL_CLASS_LABEL,
                    fill: Some(color_from_codec(own.background_color))
                        .filter(|color| *color != Color::None),
                    alignment: u8::try_from(format.cell_alignment)
                        .ok()
                        .filter(|a| (1..=9).contains(a))
                        .unwrap_or(5),
                    foreign_format: read.is_none() && !format.value_format_string.is_empty(),
                    format: read,
                    across,
                    up,
                    merge: own.merge_all(),
                    text_style: text_style
                        .map_or_else(|| crate::STANDARD.into(), |s| s.name.clone()),
                    height: format.text_height,
                    color: color_from_codec(format.content_color),
                    turn: format.rotation,
                    borders: TABLE_GRID_EDGES.map(|edge| {
                        let grid = own.grid(edge).cloned().unwrap_or_else(|| {
                            // As one just added: drawn, and by block.
                            TableCellStyleData::default().grid_mut(edge).clone()
                        });
                        let double = grid.border.border_type == TableBorderType::Double;
                        StyleBorder {
                            shown: grid.border.is_invisible,
                            weight: grid.border.line_weight.value(),
                            linetype: linetype_name(cad, grid.line_type),
                            color: color_from_codec(grid.border.color),
                            double: double.then_some(grid.border.double_line_spacing),
                        }
                    }),
                }
            })
            .collect();
        cells.sort_by_key(|cell| cell.id);
        Self {
            up: style.flow_direction == TableFlowDirection::Up,
            cells,
        }
    }

    /// Whether it can be kept in the drawing.
    fn check(&self, cad: &CadDocument) -> DocumentResult<()> {
        let fixed: Vec<i32> = self.cells.iter().map(|c| c.id).collect();
        if FIXED.into_iter().any(|id| !fixed.contains(&id)) {
            return Err(refused(
                "a table style has cell styles for its title, header and data",
            ));
        }
        if self.cells.len() > MOST_CELL_STYLES {
            return Err(refused(format!(
                "a table style has at most {MOST_CELL_STYLES} cell styles"
            )));
        }
        for (at, cell) in self.cells.iter().enumerate() {
            let before = &self.cells[..at];
            let same = |other: &CellStyleSettings| {
                other.name.to_lowercase() == cell.name.to_lowercase()
                    || cell.id != 0 && other.id == cell.id
            };
            if before.iter().any(same) {
                return Err(refused(format!(
                    "a cell style named {:?} already exists",
                    cell.name
                )));
            }
            cell.check(cad)?;
        }
        Ok(())
    }
}

impl CellStyleSettings {
    fn check(&self, cad: &CadDocument) -> DocumentResult<()> {
        if !FIXED.contains(&self.id) {
            validate_name(&self.name)?;
        }
        if !(1..=9).contains(&self.alignment) {
            return Err(refused("a cell's text goes in one of nine places"));
        }
        let sized = |size: f64| size.is_finite() && size > 0.0;
        if !sized(self.height) {
            return Err(refused("a cell style's text has a height"));
        }
        if ![self.across, self.up]
            .iter()
            .all(|m| m.is_finite() && *m >= 0.0)
        {
            return Err(refused("a cell's margins are zero or more"));
        }
        if !self.turn.is_finite() {
            return Err(refused("a text's angle is a number"));
        }
        if self.color == Color::None {
            return Err(refused("a text has a color"));
        }
        if self.format.as_ref().is_some_and(|f| !f.is_valid()) {
            return Err(refused("the number format cannot be kept"));
        }
        if cad.text_styles.get(&self.text_style).is_none() {
            return Err(DocumentError::TextStyleNotFound(self.text_style.clone()));
        }
        for border in &self.borders {
            linetype_handle(cad, &border.linetype)?;
            if border.color == Color::None {
                return Err(refused("a border has a color"));
            }
            if border.double.is_some_and(|gap| !sized(gap)) {
                return Err(refused("the lines of a double border are apart"));
            }
            if !(-3..=211).contains(&border.weight) {
                return Err(DocumentError::InvalidLineWeight(border.weight.to_string()));
            }
        }
        Ok(())
    }
}

fn linetype_name(cad: &CadDocument, handle: Handle) -> String {
    let found = cad.line_types.iter().find(|l| l.handle == handle);
    found
        .filter(|_| !handle.is_null())
        .map_or_else(|| BY_BLOCK.to_owned(), |l| l.name.clone())
}

fn linetype_handle(cad: &CadDocument, name: &str) -> DocumentResult<Handle> {
    if name.eq_ignore_ascii_case(BY_BLOCK) {
        return Ok(Handle::NULL);
    }
    cad.line_types
        .get(name)
        .map(|l| l.handle)
        .ok_or_else(|| refused(format!("no linetype named {name:?} is loaded")))
}

/// `style`, a [`whole`] one, as `settings` says. What it holds that they do
/// not say stays.
pub(crate) fn styled(
    cad: &CadDocument,
    style: &TableStyle,
    settings: &TableStyleSettings,
) -> DocumentResult<TableStyle> {
    settings.check(cad)?;
    let now = TableStyleSettings::of(cad, style);
    let mut new = style.clone();
    new.flow_direction = if settings.up {
        TableFlowDirection::Up
    } else {
        TableFlowDirection::Down
    };
    let ids = settings.cells.iter().map(|c| c.id);
    let mut next = ids.clone().chain([FIRST_OWN - 1]).max().unwrap_or(0) + 1;
    let stays: Vec<i32> = ids.collect();
    new.modern_overrides.retain(|(_, n)| stays.contains(&n.id));
    for cell in &settings.cells {
        let known = now.cells.iter().find(|own| own.id == cell.id);
        if known == Some(cell) {
            continue;
        }
        let slot = new
            .modern_overrides
            .iter()
            .position(|(_, n)| n.id == cell.id);
        let slot = match slot {
            Some(slot) => slot,
            None => {
                let mut data = new.cell_style_by_id(3).cloned().unwrap_or_default();
                data.id = if cell.id == 0 { next } else { cell.id };
                next = next.max(data.id) + 1;
                new.modern_overrides.push((data.id, data));
                new.modern_overrides.len() - 1
            }
        };
        let named = &mut new.modern_overrides[slot].1;
        if !FIXED.contains(&named.id) {
            named.name.clone_from(&cell.name);
        }
        named.style_type = if cell.data {
            CELL_CLASS_DATA
        } else {
            CELL_CLASS_LABEL
        };
        let own = &mut named.cell_style;
        own.data_flags = 1;
        own.background_color = cell.fill.map_or(acadrust::Color::None, color_to_codec);
        own.set_merge_all(cell.merge);
        let format = &mut own.content_format;
        format.cell_alignment = cell.alignment.into();
        if let Some(number) = &cell.format {
            format.value_format_string = number.picture();
            format.value_unit_type = number.kind.unit() as i32;
        } else if !cell.foreign_format {
            format.value_format_string.clear();
            format.value_unit_type = 0;
        }
        format.text_height = cell.height;
        format.content_color = color_to_codec(cell.color);
        format.rotation = cell.turn;
        let text_style = cad.text_styles.get(&cell.text_style);
        format.text_style = text_style.map_or(Handle::NULL, |s| s.handle);
        if own.margins() != Some((cell.across, cell.up)) {
            own.set_margins(cell.across, cell.up);
        }
        for (edge, border) in TABLE_GRID_EDGES.into_iter().zip(&cell.borders) {
            let grid = own.grid_mut(edge);
            // The record's flag is the reverse of what its name says.
            grid.border.is_invisible = border.shown;
            grid.border.line_weight = LineWeight::from_value(border.weight);
            grid.border.color = color_to_codec(border.color);
            grid.border.border_type = match border.double {
                Some(gap) => {
                    grid.border.double_line_spacing = gap;
                    TableBorderType::Double
                }
                None => TableBorderType::Single,
            };
            grid.line_type = linetype_handle(cad, &border.linetype)?;
        }
    }
    settle(cad, &mut new);
    Ok(new)
}

/// Writes what the cell styles of `style` say where its other forms do.
fn settle(cad: &CadDocument, style: &mut TableStyle) {
    // The table's own margins become the data's: the cell styles with none
    // keep those they had.
    let margins = (style.horizontal_margin, style.vertical_margin);
    let data = style
        .cell_style_by_id(3)
        .and_then(|n| n.cell_style.margins());
    if data.is_some_and(|data| data != margins) {
        for (_, named) in &mut style.modern_overrides {
            if named.cell_style.margins().is_none() {
                named.cell_style.set_margins(margins.0, margins.1);
            }
        }
    }
    style.sync_rows_from_cell_styles();
    let (across, up) = (style.horizontal_margin, style.vertical_margin);
    if let Some(base) = &mut style.modern_style {
        let own = &mut base.cell_style;
        (own.horizontal_margin, own.right_margin) = (across, across);
        (own.vertical_margin, own.bottom_margin) = (up, up);
    }
    for row in [
        &mut style.title_row_style,
        &mut style.header_row_style,
        &mut style.data_row_style,
    ] {
        let known = cad.text_styles.iter();
        let own = known
            .into_iter()
            .find(|s| Some(s.handle) == row.text_style_handle);
        if let Some(own) = own {
            row.text_style_name.clone_from(&own.name);
        }
    }
}

impl Document {
    /// What table style `name` says.
    pub fn table_style_settings(&self, name: &str) -> DocumentResult<TableStyleSettings> {
        let style = whole(self.cad(), &self.style_for(Some(name))?);
        Ok(TableStyleSettings::of(self.cad(), &style))
    }

    /// What table style `name` draws, with `settings` when given (the Modify
    /// dialog's values, not set yet): a table whose columns are `columns`
    /// heights of the data's text wide, each of its `rows` in the cell style
    /// at that place of its settings, saying those texts. Changes nothing.
    pub fn table_style_sample(
        &self,
        name: &str,
        settings: Option<&TableStyleSettings>,
        columns: &[f64],
        rows: &[(usize, Vec<String>)],
    ) -> DocumentResult<TableSample> {
        let cells = rows.len().saturating_mul(columns.len());
        if cells == 0 || cells > MOST_SAMPLE {
            return Err(refused(format!(
                "a table style's sample has from 1 to {MOST_SAMPLE} cells"
            )));
        }
        let cad = self.cad();
        let mut style = whole(cad, &self.style_for(Some(name))?);
        if let Some(settings) = settings {
            style = styled(cad, &style, settings)?;
        }
        let ids: Vec<i32> = TableStyleSettings::of(cad, &style)
            .cells
            .iter()
            .map(|cell| cell.id)
            .collect();
        // A drawing with what the style needs, and the style alone.
        let mut lent = CadDocument::new();
        lent.text_styles = cad.text_styles.clone();
        lent.line_types = cad.line_types.clone();
        if style.handle.is_null() {
            style.handle = lent.allocate_handle();
        }
        let handle = style.handle;
        let held = ObjectType::TableStyle(Box::new(style.clone()));
        lent.objects.insert(handle, held);

        let mut table = Table::new(Vector3::ZERO, rows.len(), columns.len());
        table.table_style_handle = Some(handle);
        let formats = Formats::of(Some(&style));
        for (row, (cell, texts)) in rows.iter().enumerate() {
            let id = ids.get(*cell).copied();
            table.rows[row].style_id = id.ok_or_else(|| refused("no such cell style"))?;
            table.rows[row].height = 0.0;
            for (column, text) in texts.iter().enumerate().take(columns.len()) {
                if !text.is_empty() {
                    dress_cell(&formats, &mut table, row, column);
                    write_cell(&mut table.rows[row].cells[column], text);
                }
            }
        }
        let merged = |row: &usize| merges(Some(&style), table.rows[*row].style_id);
        let merged: Vec<usize> = (0..rows.len()).filter(merged).collect();
        if columns.len() > 1 {
            for row in merged {
                table.merge_cells(CellRange::new(row, 0, row, columns.len() - 1));
            }
        }
        let mut probe = table.clone();
        probe.rows[0].style_id = 3;
        let unit = look(&lent, &probe, 0, 0).height;
        for (column, wide) in table.columns.iter_mut().zip(columns) {
            if !(wide.is_finite() && *wide > 0.0) {
                return Err(refused("a table's columns have a width"));
            }
            column.width = wide * unit;
        }
        fit_rows(&lent, &mut table);
        let mut sample = sample_of(&lent, &table, &|_| None, |_| Vec::new());
        let up = flows_up(&lent, &table);
        let mut above = 0.0;
        for row in &table.rows {
            let (from, to) = (above, above + row.height);
            above = to;
            let edges = if up {
                (sample.height - to, sample.height - from)
            } else {
                (from, to)
            };
            sample.rows.push(SampleRow {
                top: edges.0,
                bottom: edges.1,
                kind: SampleRowKind::Own,
                name: String::new(),
                group: String::new(),
            });
        }
        Ok(sample)
    }
}

#[cfg(test)]
#[path = "table_style_settings_tests.rs"]
mod tests;
