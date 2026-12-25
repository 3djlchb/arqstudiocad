//! A table's sizes scaled with it (SCALE, ADR 0069 D1): its columns, rows,
//! texts and margins, as AutoCAD's SCALE leaves a table. What it takes from
//! its table style, which is not scaled, becomes its own.

use acadrust::CadDocument;
use acadrust::entities::table::{CellContentGeometry, TableCellContentType};
use acadrust::entities::table::{CellStyle, CellStylePropertyFlags as P, CellStyleType};
use acadrust::entities::{LegacyTableStyleOverride, Table};
use acadrust::objects::{ObjectType, TableStyle};

/// The text height bit of a cell's overrides in the form below R2010.
const LEGACY_TEXT_HEIGHT: i32 = 0x20;

/// The table style of `table`, if the drawing has it.
pub(crate) fn style_of<'a>(cad: &'a CadDocument, table: &Table) -> Option<&'a TableStyle> {
    match cad.objects.get(&table.table_style_handle?) {
        Some(ObjectType::TableStyle(style)) => Some(style),
        _ => None,
    }
}

/// The number of the cell style row `index` of `table` takes from its table
/// style: the one the row names, else that of its place: 1 title, 2 header,
/// 3 data.
pub(crate) fn row_style_id(style: Option<&TableStyle>, table: &Table, index: usize) -> i32 {
    let named = table.rows[index].style_id;
    let own = table.legacy_style_override.as_ref();
    let title = !own
        .and_then(|o| o.title_suppressed)
        .unwrap_or(style.is_some_and(|s| s.title_suppressed));
    let header = !own
        .and_then(|o| o.header_suppressed)
        .unwrap_or(style.is_some_and(|s| s.header_suppressed));
    if named != 0 {
        named
    } else if title && index == 0 {
        1
    } else if header && index == usize::from(title) {
        2
    } else {
        3
    }
}

/// Whether the rows in cell style `id` of `style` are merged as they are made.
pub(crate) fn merges(style: Option<&TableStyle>, id: i32) -> bool {
    style
        .and_then(|style| style.cell_style_by_id(id))
        .map_or(id == 1, |named| named.cell_style.merge_all())
}

/// The number of the cell style the cell of `table` at `row` and `column` has:
/// its own, its row's, its column's, or that of its place.
pub(crate) fn cell_style_id(
    style: Option<&TableStyle>,
    table: &Table,
    row: usize,
    column: usize,
) -> i32 {
    let line = &table.rows[row];
    let columns = table.columns.get(column);
    [line.cells[column].style_id, line.style_id]
        .into_iter()
        .chain(columns.map(|own| own.style_id))
        .find(|id| *id != 0)
        .unwrap_or_else(|| row_style_id(style, table, row))
}

/// The text height `style` gives row `index` of `table`.
fn style_text_height(style: &TableStyle, table: &Table, index: usize) -> f64 {
    let id = row_style_id(Some(style), table, index);
    let modern = style.modern_overrides.iter().map(|(_, n)| n);
    let height = modern
        .filter(|n| n.id == id)
        .map(|n| n.cell_style.content_format.text_height)
        .find(|h| *h > 0.0);
    height.unwrap_or(match id {
        1 => style.title_row_style.text_height,
        2 => style.header_row_style.text_height,
        _ => style.data_row_style.text_height,
    })
}

/// Scales every size `table` keeps by `factor`.
pub(crate) fn scale(cad: &CadDocument, table: &mut Table, factor: f64) {
    keep_style_sizes(cad, table);
    for column in &mut table.columns {
        column.width *= factor;
        scale_style(column.style.as_mut(), factor);
    }
    for row in &mut table.rows {
        row.height *= factor;
        scale_style(row.style.as_mut(), factor);
        for cell in &mut row.cells {
            scale_style(cell.style.as_mut(), factor);
            cell.block_scale *= factor;
            cell.geometry_width_with_gap *= factor;
            cell.geometry_height_with_gap *= factor;
            let cached = cell.geometry.iter_mut().chain(&mut cell.geometries);
            cached.for_each(|g| scale_geometry(g, factor));
            for content in &mut cell.contents {
                content.text_height *= factor;
                if content.content_type == TableCellContentType::Block {
                    content.scale *= factor;
                }
                if let Some(g) = content.geometry.as_mut() {
                    scale_geometry(g, factor);
                }
            }
        }
    }
    scale_style(table.base_style.as_mut(), factor);
    table.break_spacing *= factor;
    for data in &mut table.break_data {
        data.position = data.position * factor;
        data.height *= factor;
    }
    for range in &mut table.break_ranges {
        range.position = range.position * factor;
    }
    if let Some(own) = table.legacy_style_override.as_mut() {
        let margins = [
            own.horizontal_cell_margin.as_mut(),
            own.vertical_cell_margin.as_mut(),
        ];
        for size in margins.into_iter().flatten().chain(&mut own.row_heights) {
            *size *= factor;
        }
    }
    crate::text_list::hang(cad, None, table);
}

fn scale_geometry(g: &mut CellContentGeometry, factor: f64) {
    g.distance_to_top_left = g.distance_to_top_left * factor;
    g.distance_to_center = g.distance_to_center * factor;
    for size in [
        &mut g.width,
        &mut g.height,
        &mut g.outer_width,
        &mut g.outer_height,
    ] {
        *size *= factor;
    }
}

fn scale_style(style: Option<&mut CellStyle>, factor: f64) {
    let Some(style) = style else {
        return;
    };
    if style.sets(P::BLOCK_SCALE) {
        style.scale *= factor;
    }
    for size in [
        &mut style.text_height,
        &mut style.margin_left,
        &mut style.margin_top,
        &mut style.margin_right,
        &mut style.margin_bottom,
        &mut style.horizontal_spacing,
        &mut style.vertical_spacing,
        &mut style.top_border.double_spacing,
        &mut style.right_border.double_spacing,
        &mut style.bottom_border.double_spacing,
        &mut style.left_border.double_spacing,
    ] {
        *size *= factor;
    }
    for (_, border) in &mut style.additional_borders {
        border.double_spacing *= factor;
    }
}

/// Writes into `table` the text heights and margins it takes from its
/// style, which stay as they are when only the table is scaled.
fn keep_style_sizes(cad: &CadDocument, table: &mut Table) {
    let Some(style) = style_of(cad, table) else {
        return;
    };
    let heights: Vec<f64> = (0..table.rows.len())
        .map(|row| style_text_height(style, table, row))
        .collect();
    let margins = (style.horizontal_margin, style.vertical_margin);
    // Tables of the form below R2010 say it cell by cell; the later form,
    // row by row. A row's style on the first would hide what the drawing
    // keeps of the second for it (`ACAD_XREC_ROUNDTRIP`).
    let modern = table.base_style.is_some()
        || table
            .rows
            .iter()
            .any(|row| row.style.is_some() || row.style_id != 0);
    for (row, height) in table.rows.iter_mut().zip(heights) {
        if !(height.is_finite() && height > 0.0) {
            continue;
        }
        if modern {
            let own = row.style.get_or_insert_with(|| CellStyle {
                style_type: CellStyleType::Row,
                ..CellStyle::new()
            });
            if !own.sets(P::TEXT_HEIGHT) {
                own.text_height = height;
                own.override_flags |= P::TEXT_HEIGHT.bits() as i32;
                own.content_format_override_flags |= P::TEXT_HEIGHT.bits() as i32;
            }
        }
        for cell in &mut row.cells {
            let below = cell.style.as_ref().is_some_and(|s| s.legacy_override_bits);
            if modern && !below {
                continue;
            }
            let own = cell.style.get_or_insert_with(|| CellStyle {
                legacy_override_bits: true,
                ..CellStyle::new()
            });
            if !own.legacy_override_bits {
                continue;
            }
            if !own.sets(P::TEXT_HEIGHT) {
                own.text_height = height;
                own.override_flags |= LEGACY_TEXT_HEIGHT;
                own.property_flags |= P::TEXT_HEIGHT;
            }
        }
    }
    if modern {
        let base = table.base_style.get_or_insert_with(|| CellStyle {
            style_type: CellStyleType::Table,
            ..CellStyle::new()
        });
        if base.margin_override_flags & 1 == 0 {
            (base.margin_left, base.margin_right) = (margins.0, margins.0);
            (base.margin_top, base.margin_bottom) = (margins.1, margins.1);
            base.margin_override_flags |= 1;
            let sides = P::MARGIN_LEFT | P::MARGIN_RIGHT | P::MARGIN_TOP | P::MARGIN_BOTTOM;
            base.override_flags |= sides.bits() as i32;
        }
    } else {
        let own = table
            .legacy_style_override
            .get_or_insert_with(LegacyTableStyleOverride::default);
        own.horizontal_cell_margin.get_or_insert(margins.0);
        own.vertical_cell_margin.get_or_insert(margins.1);
        own.flags |= 0x8 | 0x10;
        table.override_flag = true;
    }
}
