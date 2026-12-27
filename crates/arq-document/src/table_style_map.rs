//! The cell styles of a table style where its own record has no room for them
//! (ADR 0069 D6): below R2010, and in every DXF, the record holds the title's,
//! the header's and the data's, without all they say. AutoCAD keeps them whole
//! beside it, in a CELLSTYLEMAP of its extension dictionary; so do we.

use acadrust::objects::{
    CellStyleMap, DataObject, DataObjectData, NamedTableCellStyle, ObjectType, RowCellStyle,
    TableStyle,
};
use acadrust::{CadDocument, Handle};

/// The name AutoCAD gives it in the table style's extension dictionary.
pub(crate) const KEY: &str = "ACAD_ROUNDTRIP_2008_TABLESTYLE_CELLSTYLEMAP";

/// The map kept beside table style `style`, and its handle.
fn map_of(cad: &CadDocument, style: Handle) -> Option<(Handle, &CellStyleMap)> {
    let dictionary = cad.extension_dictionary_handle(style)?;
    let ObjectType::Dictionary(entries) = cad.objects.get(&dictionary)? else {
        return None;
    };
    let handle = entries.get(KEY)?;
    let ObjectType::DataObject(object) = cad.objects.get(&handle)? else {
        return None;
    };
    match &object.data {
        DataObjectData::CellStyleMap(map) => Some((handle, map)),
        _ => None,
    }
}

/// Whether `named` says what `row`, its form in the style's own record, does.
fn agrees(cad: &CadDocument, named: &NamedTableCellStyle, row: &RowCellStyle) -> bool {
    let text_style = |row: &RowCellStyle| {
        row.text_style_handle
            .filter(|h| !h.is_null())
            .or_else(|| cad.text_styles.get(&row.text_style_name).map(|s| s.handle))
    };
    let own = named.cell_style.to_row_style();
    let borders = |row: &RowCellStyle| {
        [
            &row.top_border,
            &row.horizontal_inside_border,
            &row.bottom_border,
            &row.left_border,
            &row.vertical_inside_border,
            &row.right_border,
        ]
        .map(|b| (b.line_weight, b.color, b.is_invisible))
    };
    own.text_height == row.text_height
        && own.alignment == row.alignment
        && own.text_color == row.text_color
        && own.fill_enabled == row.fill_enabled
        && (!row.fill_enabled || own.fill_color == row.fill_color)
        && borders(&own) == borders(row)
        && text_style(&own).is_none_or(|own| text_style(row) == Some(own))
}

/// Gives the table styles of a drawing just read the cell styles kept beside
/// them. One whose own record says otherwise was changed by a program that
/// does not know them: its record stands.
pub(crate) fn take_maps(cad: &mut CadDocument) {
    let bare = |object: &ObjectType| match object {
        ObjectType::TableStyle(style) if style.modern_overrides.is_empty() => Some(style.handle),
        _ => None,
    };
    let styles: Vec<Handle> = cad.objects.values().filter_map(bare).collect();
    for h in styles {
        let Some((_, map)) = map_of(cad, h) else {
            continue;
        };
        let Some(ObjectType::TableStyle(style)) = cad.objects.get(&h) else {
            continue;
        };
        let rows = [
            (1, &style.title_row_style),
            (2, &style.header_row_style),
            (3, &style.data_row_style),
        ];
        let sound = rows.into_iter().all(|(id, row)| {
            let mut own = map.cells.iter().filter(|named| named.id == id);
            own.next().is_some_and(|named| agrees(cad, named, row)) && own.next().is_none()
        });
        if !sound {
            continue;
        }
        let cells: Vec<_> = map.cells.iter().map(|c| (c.id, c.clone())).collect();
        if let Some(ObjectType::TableStyle(style)) = cad.objects.get_mut(&h) {
            style.modern_overrides = cells;
        }
    }
}

/// Keeps beside table style `h` the cell styles it has now. The codec leaves
/// the map out where the record holds them itself.
pub(crate) fn keep_map(cad: &mut CadDocument, h: Handle) {
    let Some(ObjectType::TableStyle(style)) = cad.objects.get(&h) else {
        return;
    };
    let cells: Vec<_> = style.cell_styles().cloned().collect();
    let data = DataObjectData::CellStyleMap(CellStyleMap { cells });
    if let Some((known, _)) = map_of(cad, h) {
        if let Some(ObjectType::DataObject(object)) = cad.objects.get_mut(&known) {
            object.data = data;
        }
        return;
    }
    let dictionary = cad.ensure_extension_dictionary(h);
    let handle = cad.allocate_handle();
    let mut object = DataObject::new(data);
    object.handle = handle;
    object.owner = dictionary;
    object.reactors = vec![dictionary];
    cad.objects.insert(handle, ObjectType::DataObject(object));
    if let Some(ObjectType::Dictionary(entries)) = cad.objects.get_mut(&dictionary) {
        entries.entries.retain(|(name, _)| name != KEY);
        entries.add_entry(KEY, handle);
    }
}

/// Table style `style` with its cell styles, as a drawing below R2010 with no
/// map does not have them.
pub(crate) fn whole(cad: &CadDocument, style: &TableStyle) -> TableStyle {
    let mut style = style.clone();
    style.ensure_cell_styles(|row| {
        row.text_style_handle
            .filter(|h| cad.text_styles.iter().any(|s| s.handle == *h))
            .or_else(|| cad.text_styles.get(&row.text_style_name).map(|s| s.handle))
            .unwrap_or(Handle::NULL)
    });
    style
}

#[cfg(test)]
#[path = "table_style_map_tests.rs"]
mod tests;
