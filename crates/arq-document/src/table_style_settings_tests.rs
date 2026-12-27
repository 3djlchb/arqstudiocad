use std::f64::consts::FRAC_PI_2;

use acadrust::EntityType;

use super::*;
use crate::table_edit::tests::{drawing, table};
use crate::{EntityId, TextStyle};

fn settings(doc: &Document) -> TableStyleSettings {
    doc.table_style_settings("Standard").unwrap()
}

/// Sets Standard as `change` leaves its settings.
fn set(doc: &mut Document, change: impl FnOnce(&mut TableStyleSettings)) {
    let mut settings = settings(doc);
    change(&mut settings);
    doc.change_table_style("Standard", &settings).unwrap();
}

fn parts(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    let parts = doc.cad().entities_in_block(&record.name);
    parts.cloned().collect()
}

fn text(doc: &Document, id: EntityId, says: &str) -> acadrust::MText {
    let is = |part| match part {
        EntityType::MText(t) if t.value == says => Some(*t),
        _ => None,
    };
    parts(doc, id).into_iter().find_map(is).unwrap()
}

#[test]
fn a_new_drawing_s_standard_says_what_acadiso_s_does() {
    let said = settings(&Document::new());
    assert!(!said.up);
    let names: Vec<_> = said.cells.iter().map(|c| (c.id, c.name.as_str())).collect();
    assert_eq!(names, [(1, "_TITLE"), (2, "_HEADER"), (3, "_DATA")]);
    let [title, header, data] = &said.cells[..] else {
        panic!()
    };
    assert_eq!((title.data, header.data, data.data), (false, false, true));
    assert_eq!(
        (title.merge, header.merge, data.merge),
        (true, false, false)
    );
    assert_eq!((title.height, header.height, data.height), (6.0, 4.5, 4.5));
    assert_eq!((title.alignment, data.alignment), (5, 2));
    assert_eq!((data.across, data.up, data.turn), (1.5, 1.5, 0.0));
    assert_eq!((data.fill, data.color), (None, Color::ByBlock));
    assert_eq!((&*data.text_style, &data.format), ("Standard", &None));
    let plain = StyleBorder {
        shown: true,
        weight: -2,
        linetype: "ByBlock".into(),
        color: Color::ByBlock,
        double: None,
    };
    for cell in &said.cells {
        assert!(cell.borders.iter().all(|border| *border == plain));
    }
}

#[test]
fn what_is_set_is_what_it_says_and_draws() {
    let (mut doc, id) = drawing();
    let fancy = TextStyle {
        name: String::new(),
        ..doc.text_style("Standard").unwrap()
    };
    doc.create_text_style("Fancy", None).unwrap();
    doc.set_text_style("Fancy", &fancy).unwrap();
    let mut wanted = settings(&doc);
    let red = StyleBorder {
        shown: true,
        weight: 50,
        linetype: "Continuous".into(),
        color: Color::Index(1),
        double: Some(0.5),
    };
    let data = &mut wanted.cells[2];
    data.fill = Some(Color::Rgb { r: 1, g: 2, b: 3 });
    data.alignment = 9;
    data.data = false;
    (data.across, data.up) = (3.0, 2.0);
    (data.height, data.color) = (5.0, Color::Index(5));
    data.text_style = "Fancy".into();
    data.borders[2] = red.clone();
    data.borders[3].shown = false;
    // The fixed ones' names are every program's.
    let mut named = wanted.clone();
    named.cells[2].name = "Datos".into();
    doc.change_table_style("standard", &named).unwrap();
    assert_eq!(settings(&doc), wanted);

    let four = text(&doc, id, "4");
    assert_eq!((four.height, &*four.style), (5.0, "Fancy"));
    assert_eq!(four.common.color, acadrust::Color::Index(5));
    assert_eq!(four.attachment_point as u8, 9);
    // The title and the header are as they were.
    assert_eq!(text(&doc, id, "T").height, 6.0);
    assert_eq!(text(&doc, id, "A").common.color, acadrust::Color::ByBlock);
    let all = parts(&doc, id);
    let fills = all.iter().filter(|p| matches!(p, EntityType::Solid(_)));
    assert_eq!(fills.count(), 6);
    let lines = || {
        all.iter().filter_map(|p| match p {
            EntityType::Line(l) => Some(l),
            _ => None,
        })
    };
    let bottom = lines().filter(|l| l.common.color == acadrust::Color::Index(1));
    let bottom: Vec<_> = bottom.collect();
    assert_eq!(bottom.len(), 2);
    assert_eq!((bottom[0].start.y - bottom[1].start.y).abs(), 0.5);
    assert_eq!(bottom[0].common.line_weight, LineWeight::Value(50));
    // At the left, beside the data, there is none.
    let left = lines().filter(|l| l.start.x == 0.0 && l.end.x == 0.0);
    let low = left.map(|l| l.start.y.min(l.end.y)).fold(0.0, f64::min);
    let above: f64 = table(&doc, id).rows[..2].iter().map(|r| r.height).sum();
    assert_eq!(low, -above);
}

#[test]
fn a_cell_style_turns_its_texts_but_where_a_cell_does() {
    use crate::table_edit::TableEdit;
    use crate::table_edit::tests::{edit, read_back};
    use crate::table_format::CellFormat;

    let make = || {
        let (mut doc, id) = drawing();
        set(&mut doc, |s| s.cells[2].turn = FRAC_PI_2);
        let level = CellFormat::Turn(0);
        edit(&mut doc, id, TableEdit::Format([3, 0, 3, 0], level));
        (doc, id)
    };
    let (doc, id) = make();
    assert_eq!(text(&doc, id, "1").rotation, FRAC_PI_2);
    assert_eq!(text(&doc, id, "4").rotation, 0.0);
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().turn, 1);
    assert_eq!(
        doc.table_cells_look(id, [2, 0, 2, 2]).unwrap().turn,
        Some(1)
    );
    read_back(make, |doc, id, what| {
        // Older files do not say a cell is level where its style is not.
        let says_level = !["AC1015", "AC1018", "AC1021 table.dwg"]
            .iter()
            .any(|v| what.contains(v));
        let turns = |doc: &Document| [2, 3].map(|row| doc.table_cell(id, row, 0).unwrap().turn);
        assert_eq!(turns(doc), [1, u8::from(!says_level)], "{what}");
        // Its own angle, taken from it, is the style's.
        edit(doc, id, TableEdit::Format([3, 0, 3, 0], CellFormat::Clear));
        assert_eq!(turns(doc), [1, 1], "{what}");
        edit(
            doc,
            id,
            TableEdit::Format([2, 0, 2, 0], CellFormat::Turn(2)),
        );
        edit(
            doc,
            id,
            TableEdit::Format([2, 0, 2, 0], CellFormat::Turn(1)),
        );
        set(doc, |s| s.cells[2].turn = 0.0);
        assert_eq!(turns(doc), [0, 0], "{what}");
    });
}

#[test]
fn a_table_whose_style_leans_its_texts_keeps_its_block() {
    let (mut doc, id) = drawing();
    let block = table(&doc, id).block_name.clone();
    set(&mut doc, |s| s.cells[2].turn = 0.3);
    assert_eq!(table(&doc, id).block_name, block);
    assert_eq!(text(&doc, id, "1").rotation, 0.0);
    let hold = doc.table_grid(id).unwrap().hold;
    assert_eq!(hold, Some(crate::TableHold::Turned));
    // Straight again, it is drawn again.
    set(&mut doc, |s| {
        (s.cells[2].turn, s.cells[2].height) = (0.0, 9.0)
    });
    assert_eq!(doc.table_grid(id).unwrap().hold, None);
    assert_eq!(text(&doc, id, "1").height, 9.0);
    // The header alone has none of it.
    let (mut doc, id) = drawing();
    set(&mut doc, |s| {
        let mut own = s.cells[1].clone();
        (own.id, own.name, own.turn) = (0, "Lean".into(), 0.3);
        s.cells.push(own);
    });
    assert_eq!(doc.table_grid(id).unwrap().hold, None);
}

#[test]
fn cell_styles_made_at_once_have_each_its_number() {
    let (mut doc, _) = drawing();
    set(&mut doc, |s| {
        for name in ["One", "Two", "Three"] {
            let mut own = s.cells[2].clone();
            (own.id, own.name) = (0, name.into());
            s.cells.push(own);
        }
    });
    let ids: Vec<i32> = settings(&doc).cells.iter().map(|c| c.id).collect();
    assert_eq!(ids, [1, 2, 3, 101, 102, 103]);
}

#[test]
fn rows_of_a_merged_cell_style_are_made_merged() {
    use crate::table_edit::TableEdit;
    use crate::table_edit::tests::edit;

    let (mut doc, id) = drawing();
    set(&mut doc, |s| s.cells[2].merge = true);
    // Those there are stay as they are.
    assert_eq!(doc.table_grid(id).unwrap().merged, [[0, 0, 0, 2]]);
    let row = |row| TableEdit::InsertRows {
        row,
        count: 2,
        after: true,
    };
    edit(&mut doc, id, row(2));
    let mut merged = doc.table_grid(id).unwrap().merged;
    merged.sort_unstable();
    assert_eq!(merged, [[0, 0, 0, 2], [3, 0, 3, 2], [4, 0, 4, 2]]);
}

#[test]
fn margins_of_the_table_are_the_data_s_and_no_one_else_s() {
    let (mut doc, _) = drawing();
    let ids: Vec<Handle> = doc.cad().objects.keys().copied().collect();
    for h in ids {
        if let Some(ObjectType::TableStyle(style)) = doc.cad_mut().objects.get_mut(&h) {
            for (_, named) in &mut style.modern_overrides {
                named.cell_style.margin_override_flags = 0;
            }
        }
    }
    set(&mut doc, |s| s.cells[2].across = 7.0);
    let said = settings(&doc);
    let across: Vec<f64> = said.cells.iter().map(|c| c.across).collect();
    assert_eq!(across, [1.5, 1.5, 7.0]);
    let style = doc.table_style("Standard").unwrap();
    assert_eq!((style.horizontal_margin, style.vertical_margin), (7.0, 1.5));
}

#[test]
fn a_format_ours_does_not_have_stays() {
    let (mut doc, _) = drawing();
    let set_picture = |doc: &mut Document, picture: &str| {
        let ids: Vec<Handle> = doc.cad().objects.keys().copied().collect();
        for h in ids {
            if let Some(ObjectType::TableStyle(style)) = doc.cad_mut().objects.get_mut(&h) {
                let data = style.cell_style_mut("_DATA").unwrap();
                data.cell_style.content_format.value_format_string = picture.into();
            }
        }
    };
    let picture = |doc: &Document| {
        let style = doc.table_style("Standard").unwrap();
        let data = style.cell_style_by_id(3).unwrap();
        data.cell_style.content_format.value_format_string.clone()
    };
    set_picture(&mut doc, "%dMMM d, yyyy");
    let said = settings(&doc);
    assert!(said.cells[2].foreign_format && said.cells[2].format.is_none());
    set(&mut doc, |s| s.cells[2].height = 3.0);
    assert_eq!(picture(&doc), "%dMMM d, yyyy");
    set(&mut doc, |s| s.cells[2].foreign_format = false);
    assert_eq!(picture(&doc), "");
}

#[test]
fn what_cannot_be_is_refused_and_changes_nothing() {
    let (mut doc, _) = drawing();
    let said = settings(&doc);
    type Change = fn(&mut TableStyleSettings);
    let wrong: [(&str, Change); 16] = [
        ("title", |s| {
            s.cells.remove(0);
        }),
        ("twice", |s| {
            let mut own = s.cells[2].clone();
            (own.id, own.name) = (0, "_data".into());
            s.cells.push(own);
        }),
        ("name", |s| {
            let mut own = s.cells[2].clone();
            (own.id, own.name) = (0, "a/b".into());
            s.cells.push(own);
        }),
        ("many", |s| {
            for n in 0..62 {
                let mut own = s.cells[2].clone();
                (own.id, own.name) = (0, format!("n{n}"));
                s.cells.push(own);
            }
        }),
        ("place", |s| s.cells[2].alignment = 0),
        ("height", |s| s.cells[2].height = 0.0),
        ("margin", |s| s.cells[2].up = -1.0),
        ("margin", |s| s.cells[2].across = f64::NAN),
        ("turn", |s| s.cells[2].turn = f64::INFINITY),
        ("color", |s| s.cells[2].color = Color::None),
        ("text style", |s| s.cells[2].text_style = "None".into()),
        ("linetype", |s| {
            s.cells[2].borders[0].linetype = "Nothing".into();
        }),
        ("border's color", |s| {
            s.cells[2].borders[0].color = Color::None;
        }),
        ("gap", |s| s.cells[2].borders[0].double = Some(0.0)),
        ("weight", |s| s.cells[2].borders[0].weight = 300),
        ("format", |s| {
            s.cells[2].format = Some(NumberFormat {
                before: "a,b".into(),
                ..NumberFormat::default()
            });
        }),
    ];
    for (what, change) in wrong {
        let mut settings = said.clone();
        change(&mut settings);
        assert!(
            doc.change_table_style("Standard", &settings).is_err(),
            "{what}"
        );
        assert_eq!(self::settings(&doc), said, "{what}");
        let rows = [(0, vec!["T".to_owned()])];
        let sample = doc.table_style_sample("Standard", Some(&settings), &[1.0], &rows);
        assert!(sample.is_err(), "{what}");
    }
}

fn sample(doc: &Document, settings: &TableStyleSettings) -> TableSample {
    let said = |texts: &[&str]| texts.iter().map(|t| (*t).to_owned()).collect();
    let rows = [
        (0, said(&["Areas"])),
        (1, said(&["Room", "Area"])),
        (2, said(&["Hall", "12.5"])),
        (3, said(&["Total", "12.5"])),
    ];
    doc.table_style_sample("Standard", Some(settings), &[10.0, 5.0], &rows)
        .unwrap()
}

#[test]
fn a_sample_shows_settings_not_set_yet() {
    let (doc, _) = drawing();
    let before = settings(&doc);
    let mut wanted = before.clone();
    let mut total = wanted.cells[2].clone();
    (total.id, total.name) = (0, "Total".into());
    total.fill = Some(Color::Index(2));
    total.height = 9.0;
    wanted.cells.push(total);
    wanted.cells[2].format = Some(NumberFormat {
        decimals: 2,
        ..NumberFormat::default()
    });
    let shown = sample(&doc, &wanted);
    // As wide as so many heights of the data's text, not of the first row's.
    assert_eq!(shown.width, 15.0 * 4.5);
    let says: Vec<(&str, f64)> = shown.texts.iter().map(|t| (&*t.says, t.height)).collect();
    let all = [
        ("Areas", 6.0),
        ("Room", 4.5),
        ("Area", 4.5),
        ("Hall", 4.5),
        ("12.50", 4.5),
        ("Total", 9.0),
        ("12.5", 9.0),
    ];
    assert_eq!(says, all);
    assert_eq!(shown.fills.len(), 2);
    assert_eq!(shown.fills[0].1, Color::Index(2));
    // The title over both columns: in the middle of them.
    assert_eq!(shown.texts[0].at.0, shown.width / 2.0);
    let edges: Vec<(f64, f64)> = shown.rows.iter().map(|r| (r.top, r.bottom)).collect();
    assert_eq!((edges[0].0, edges[3].1), (0.0, shown.height));
    assert!(edges.windows(2).all(|two| two[0].1 == two[1].0));
    assert_eq!(settings(&doc), before);

    // How each text is turned, and each border's linetype.
    wanted.cells[1].turn = FRAC_PI_2;
    wanted.cells[1].borders[3].linetype = "Continuous".into();
    let turned = sample(&doc, &wanted);
    let turns: Vec<f64> = turned.texts.iter().map(|t| t.turn).collect();
    assert_eq!(turns[..4], [0.0, FRAC_PI_2, FRAC_PI_2, 0.0]);
    assert_eq!(turned.linetypes.len(), turned.lines.len());
    let own = turned.linetypes.iter().filter(|name| *name == "Continuous");
    assert_eq!(own.count(), 1);
    wanted.cells[1].turn = 0.0;

    wanted.up = true;
    let up = sample(&doc, &wanted);
    assert_eq!((up.rows[0].bottom, up.rows[3].top), (up.height, 0.0));
    assert!(up.texts[0].at.1 > up.texts[6].at.1);
}

#[test]
fn a_sample_that_cannot_be_is_refused() {
    let (doc, _) = drawing();
    let one = || vec![(0, vec!["T".to_owned()])];
    let ask = |columns: &[f64], rows: &[(usize, Vec<String>)]| {
        doc.table_style_sample("Standard", None, columns, rows)
            .is_ok()
    };
    assert!(ask(&[3.0], &one()));
    assert!(!ask(&[], &one()));
    assert!(!ask(&[3.0], &[]));
    assert!(!ask(&[0.0], &one()));
    assert!(!ask(&[3.0], &[(3, vec![])]));
    assert!(!ask(&[3.0; 401], &one()));
    let rows = one();
    assert!(doc.table_style_sample("None", None, &[3.0], &rows).is_err());
}
