use acadrust::types::DxfVersion;

use super::*;
use crate::table_edit::tests::drawing;
use crate::{Document, TableStyleSettings};

/// Standard with a cell style of its own, and what its record below R2010
/// does not say.
fn own(doc: &mut Document) -> TableStyleSettings {
    let mut settings = doc.table_style_settings("Standard").unwrap();
    let mut total = settings.cells[1].clone();
    (total.id, total.name) = (0, "Total".into());
    total.turn = std::f64::consts::FRAC_PI_2;
    total.borders[0].double = Some(0.5);
    settings.cells.push(total);
    settings.cells[2].across = 4.0;
    doc.change_table_style("Standard", &settings).unwrap();
    doc.table_style_settings("Standard").unwrap()
}

fn saved(doc: &Document, name: &str) -> Document {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join(name);
    doc.save(&path).unwrap();
    Document::open(&path).unwrap()
}

#[test]
fn cell_styles_of_one_s_own_are_saved_in_every_version() {
    for version in [
        DxfVersion::AC1015,
        DxfVersion::AC1018,
        DxfVersion::AC1021,
        DxfVersion::AC1024,
        DxfVersion::AC1032,
    ] {
        for name in ["a.dwg", "a.dxf"] {
            if (version, name) == (DxfVersion::AC1015, "a.dwg") {
                continue; // without its table styles
            }
            let (mut doc, _) = drawing();
            doc.cad_mut().version = version;
            let said = own(&mut doc);
            assert_eq!(said.cells[3].id, 101);
            let back = saved(&doc, name);
            let what = format!("{version:?} {name}");
            assert_eq!(
                back.table_style_settings("Standard").unwrap(),
                said,
                "{what}"
            );
            // And once more, from what was read.
            let again = saved(&back, name);
            assert_eq!(
                again.table_style_settings("Standard").unwrap(),
                said,
                "{what}"
            );
        }
    }
}

#[test]
fn a_record_changed_by_a_program_that_ignores_the_map_stands() {
    let (mut doc, _) = drawing();
    own(&mut doc);
    let taken = |doc: &Document, change: &dyn Fn(&mut TableStyle)| {
        let mut cad = doc.cad().clone();
        for object in cad.objects.values_mut() {
            if let ObjectType::TableStyle(style) = object {
                style.modern_overrides.clear();
                change(style);
            }
        }
        take_maps(&mut cad);
        let mut found = cad.objects.values().filter_map(|object| match object {
            ObjectType::TableStyle(style) => Some(style.modern_overrides.len()),
            _ => None,
        });
        found.next().unwrap()
    };
    assert_eq!(taken(&doc, &|_| {}), 4);
    assert_eq!(taken(&doc, &|s| s.data_row_style.text_height = 9.0), 0);
    assert_eq!(
        taken(&doc, &|s| s.title_row_style.left_border.is_invisible = true),
        0
    );
    assert_eq!(
        taken(&doc, &|s| {
            s.header_row_style.text_color = acadrust::Color::Index(1);
        }),
        0
    );
}

#[test]
fn a_style_has_one_map_however_often_it_changes() {
    let (mut doc, _) = drawing();
    let mut settings = own(&mut doc);
    settings.cells[3].height = 9.0;
    doc.change_table_style("Standard", &settings).unwrap();
    let maps: Vec<usize> = doc
        .cad()
        .objects
        .values()
        .filter_map(|object| match object {
            ObjectType::DataObject(object) => match &object.data {
                DataObjectData::CellStyleMap(map) => Some(map.cells.len()),
                _ => None,
            },
            _ => None,
        })
        .collect();
    assert_eq!(maps, [4]);
}
