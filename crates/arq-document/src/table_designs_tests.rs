use super::*;
use crate::block_table::{BlockField, BlockTable};
use crate::block_table_live::BlockTableSpec;
use crate::matching::MatchSettings;
use crate::table_edit::tests::{drawing, edit, fails, heights, read_back, table, write};
use crate::table_format::CellFormat;
use crate::table_made::{RowKind, TableSpec};
use arq_geometry::Point2;

const BLUE: Rgb = [0x4A, 0x90, 0xD0];

fn design(family: DesignFamily) -> TableDesign {
    TableDesign {
        family,
        color: BLUE,
    }
}

fn give(doc: &mut Document, id: EntityId, family: DesignFamily) -> bool {
    let wanted = TableEdit::Design {
        design: Some(design(family)),
        name: format!("{} blue", family.name()),
    };
    edit(doc, id, wanted)
}

fn take(doc: &mut Document, id: EntityId) -> bool {
    let wanted = TableEdit::Design {
        design: None,
        name: String::new(),
    };
    edit(doc, id, wanted)
}

/// The cell styles of the cells, a letter each: its place's in its design,
/// `.` for its row's, and a figure for any other.
fn places(doc: &Document, id: EntityId) -> Vec<String> {
    let table = table(doc, id);
    let style = style_of(doc.cad(), table).unwrap();
    let letter = |id: i32| {
        if id == 0 {
            return '.';
        }
        let named = style.cell_style_by_id(id).unwrap();
        let place = Role::OWN.iter().position(|r| r.name() == named.name);
        match place {
            Some(at) => ['a', 'b', 's', 'A', 'B', '+', '='][at],
            None => char::from_digit(id.unsigned_abs() % 10, 10).unwrap(),
        }
    };
    let row =
        |row: &acadrust::entities::TableRow| row.cells.iter().map(|c| letter(c.style_id)).collect();
    table.rows.iter().map(row).collect()
}

fn show(doc: &mut Document, id: EntityId, change: impl FnOnce(&mut DesignOptions)) -> Vec<String> {
    let mut options = doc.table_look(id).unwrap().options.unwrap();
    change(&mut options);
    edit(doc, id, TableEdit::Look(options));
    assert_eq!(doc.table_look(id).unwrap().options, Some(options));
    places(doc, id)
}

/// The colors of the fills of the table's block, and those of its lines, each
/// with its ends.
fn drawn(doc: &Document, id: EntityId) -> (Vec<Color>, Vec<(Color, [f64; 4])>) {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    let mut found = (Vec::new(), Vec::new());
    for part in doc.cad().entities_in_block(&record.name) {
        let color = crate::translate::color_from_codec(part.common().color);
        match part {
            EntityType::Solid(_) => found.0.push(color),
            EntityType::Line(l) => {
                let ends = [l.start.x, l.start.y, l.end.x, l.end.y];
                found.1.push((color, ends.map(|v| v.round())));
            }
            _ => {}
        }
    }
    found
}

fn texts(doc: &Document, id: EntityId) -> Vec<(String, String)> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    let parts = doc.cad().entities_in_block(&record.name);
    parts
        .filter_map(|part| match part {
            EntityType::MText(t) => Some((t.value.clone(), t.style.clone())),
            _ => None,
        })
        .collect()
}

#[test]
fn a_design_is_a_table_style_with_the_sizes_of_the_other() {
    let (mut doc, id) = drawing();
    let before = heights(&doc, id);
    let plain = doc.table_style_settings("Standard").unwrap();
    assert_eq!(doc.table_look(id).unwrap(), TableLook::default());
    assert!(give(&mut doc, id, DesignFamily::Medium1));
    assert_eq!(heights(&doc, id), before);
    let look = doc.table_look(id).unwrap();
    assert_eq!(look.design, Some(design(DesignFamily::Medium1)));
    assert_eq!(look.base.as_deref(), Some("Standard"));
    assert_eq!(look.options, Some(DesignOptions::default()));
    assert_eq!(doc.table_style_of(id).unwrap().unwrap(), "medium1 blue");
    let own = doc.table_style_settings("medium1 blue").unwrap();
    assert_eq!(own.cells.len(), 3 + 7);
    for cell in &own.cells {
        let like = &plain.cells[cell.id.clamp(1, 3) as usize - 1];
        assert_eq!(
            (
                cell.height,
                cell.across,
                cell.up,
                cell.alignment,
                cell.merge
            ),
            (
                like.height,
                like.across,
                like.up,
                like.alignment,
                like.merge
            ),
            "{}",
            cell.name
        );
    }
    assert_eq!(places(&doc, id), ["...", "...", "aaa", "bbb"]);
    let pale = rgb(tint(BLUE, 0.8));
    let (fills, lines) = drawn(&doc, id);
    assert_eq!(fills[..3], [rgb(BLUE); 3]);
    assert_eq!(fills[3..6], [pale; 3]);
    assert_eq!(fills[6..], [rgb(WHITE); 3]);
    // The outline all round, and the thin line between the two rows.
    let colors: Vec<Color> = lines.iter().map(|(color, _)| *color).collect();
    let thin = rgb(tint(BLUE, 0.35));
    assert_eq!(colors.iter().filter(|c| **c == thin).count(), 1);
    assert_eq!(colors.iter().filter(|c| **c == rgb(BLUE)).count(), 6);
    // Its letters are thick where the design says, for any program.
    let said = texts(&doc, id);
    let thicker = |t: &str| {
        (
            format!("{{\\fArial|b1|i0|c0|p0;{t}}}"),
            "Standard Bold".into(),
        )
    };
    assert_eq!(said[0], thicker("T"));
    assert_eq!(said[1], thicker("A"));
    assert_eq!(said[4], ("1".to_owned(), "Standard".to_owned()));
    assert!(doc.table_cell(id, 1, 0).unwrap().emphasis.bold);
    assert!(!doc.table_cell(id, 2, 0).unwrap().emphasis.bold);
}

#[test]
fn each_option_shows_a_part() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    assert_eq!(
        show(&mut doc, id, |o| o.first = true),
        ["...", "...", "Aaa", "Bbb"]
    );
    assert_eq!(
        show(&mut doc, id, |o| o.last = true),
        ["...", "...", "AaA", "BbB"]
    );
    assert_eq!(
        show(&mut doc, id, |o| o.columns = true),
        ["...", "...", "BaB", "AbA"]
    );
    assert_eq!(
        show(&mut doc, id, |o| o.bands = false),
        ["...", "...", "AbA", "AbA"]
    );
    assert_eq!(
        show(&mut doc, id, |o| o.columns = false),
        ["...", "...", "s.s", "s.s"]
    );
    let no_header = show(&mut doc, id, |o| o.header = false);
    assert_eq!(no_header, ["...", "s3s", "s.s", "s.s"]);
    let bands = show(&mut doc, id, |o| {
        (o.bands, o.first, o.last) = (true, false, false)
    });
    assert_eq!(bands, ["...", "aaa", "bbb", "aaa"]);
    assert_eq!(
        show(&mut doc, id, |o| o.bands = false),
        ["...", "333", "...", "..."]
    );
    let all = show(&mut doc, id, |o| (o.header, o.bands) = (true, true));
    assert_eq!(all, ["...", "...", "aaa", "bbb"]);
    let same = doc.table_look(id).unwrap().options.unwrap();
    assert!(!edit(&mut doc, id, TableEdit::Look(same)), "as it is");
    // Side columns of one color have no bands.
    give(&mut doc, id, DesignFamily::Medium2);
    assert_eq!(
        show(&mut doc, id, |o| o.first = true),
        ["...", "...", "saa", "sbb"]
    );
    // One whose rows are told apart by lines has bands of columns alone.
    give(&mut doc, id, DesignFamily::Light2);
    assert_eq!(places(&doc, id), ["...", "...", "s..", "s.."]);
    assert_eq!(
        show(&mut doc, id, |o| o.columns = true),
        ["...", "...", "sa.", "A.a"]
    );
    // A header shown as data is one again without the design.
    show(&mut doc, id, |o| {
        (o.header, o.columns, o.bands) = (false, false, false)
    });
    assert_eq!(places(&doc, id), ["...", "s33", "s..", "s.."]);
    take(&mut doc, id);
    assert_eq!(places(&doc, id), ["..."; 4]);
}

#[test]
fn an_edit_keeps_each_cell_in_its_place() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    // The user's stays.
    edit(
        &mut doc,
        id,
        TableEdit::Format([2, 1, 2, 1], CellFormat::Kind(2)),
    );
    let more = |row| TableEdit::InsertRows {
        row,
        count: 1,
        after: true,
    };
    edit(&mut doc, id, more(3));
    assert_eq!(places(&doc, id), ["...", "...", "a2a", "bbb", "aaa"]);
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(places(&doc, id), ["...", "...", "aaa", "bbb"]);
    doc.set_table_cells(id, &[(4, 0, "9".into())], true)
        .unwrap();
    assert_eq!(places(&doc, id), ["...", "...", "aaa", "bbb", "aaa"]);
    edit(&mut doc, id, TableEdit::TotalRow(Some("All".into())));
    assert_eq!(places(&doc, id), ["...", "...", "aaa", "bbb", "aaa", "==="]);
    edit(&mut doc, id, TableEdit::TotalRow(None));
    assert_eq!(places(&doc, id)[4], "aaa");
    // They are not asked for: it is its row's.
    let kinds = doc.table_cell_kinds(id).unwrap();
    assert_eq!(kinds.len(), 3);
    let look = doc.table_cells_look(id, [2, 0, 3, 2]).unwrap();
    assert_eq!(look.kind, Some(0));
    // Under a text centered over them, they are in its band.
    let over = CellFormat::Over(Some(crate::table_flow::Over::Column));
    write(&mut doc, id, 3, 1, "");
    edit(&mut doc, id, TableEdit::Format([2, 1, 3, 1], over));
    assert_eq!(places(&doc, id)[2..4], ["aaa", "bab"]);
    let mine = CellFormat::Kind(1);
    edit(&mut doc, id, TableEdit::Format([3, 1, 3, 1], mine));
    assert_eq!(places(&doc, id)[2..4], ["aaa", "b1b"]);
}

#[test]
fn the_totals_and_the_groups_have_theirs() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    edit(
        &mut doc,
        id,
        TableEdit::Subtotals(Some(crate::Subtotals {
            by: 0,
            function: crate::CellFunction::Sum,
            columns: vec![2],
            sort: false,
            label: "Total {name}".into(),
            total: Some("All".into()),
        })),
    );
    let shown = ["...", "...", "aaa", "+++", "bbb", "+++", "==="];
    assert_eq!(places(&doc, id), shown);
}

#[test]
fn a_table_made_from_the_blocks_has_its_groups_and_totals_apart() {
    let mut doc = Document::new();
    let at = |x: f64| Point2::new(x, 0.0).unwrap();
    for (name, category) in [("Door", "Joinery"), ("Lamp", "Lighting")] {
        let layer = doc.current_layer().id();
        let line = arq_geometry::Line::new(at(0.0), at(9.0)).unwrap();
        let line = crate::PlanGeometry::new(line.into());
        let side = doc.add_entity(line, layer).unwrap();
        doc.create_block(name, at(0.0), &[side]).unwrap();
        let data = crate::BlockData {
            category: category.into(),
            cost: Some(crate::Money::parse("5", 2, "USD").unwrap()),
            ..Default::default()
        };
        doc.set_block_data(name, &data).unwrap();
    }
    // In a new table, the current table style's.
    let base = doc.style_for(None).unwrap();
    let name = doc
        .design_style(&base, design(DesignFamily::Dark2), "D")
        .unwrap();
    doc.set_current_table_style(&name).unwrap();
    let columns = [BlockField::Name, BlockField::Quantity, BlockField::Amount];
    let config = BlockTable {
        title: "Budget".into(),
        columns: columns
            .map(|field| crate::BlockColumn::new(field, "x", 9.0))
            .to_vec(),
        ..BlockTable::default()
    };
    let spec = BlockTableSpec {
        insertion: at(0.0),
        style: None,
        config: config.clone(),
        look: Default::default(),
    };
    let sample = doc.block_table_sample(&spec).unwrap();
    assert_eq!(sample.texts[0].says, "Budget", "with no codes");
    let id = doc.add_block_table(&spec).unwrap();
    let shown = [
        "...", "...", "+++", "aaa", "+++", "+++", "bbb", "+++", "===",
    ];
    assert_eq!(places(&doc, id), shown);
    // Laid again, too.
    let less = BlockTable {
        subtotals: false,
        ..config
    };
    doc.set_block_table(id, &less).unwrap();
    let shown = ["...", "...", "+++", "aaa", "+++", "bbb", "==="];
    assert_eq!(places(&doc, id), shown);
    // And edited, with a row of the user's.
    let mine = TableEdit::InsertRows {
        row: 3,
        count: 1,
        after: true,
    };
    edit(&mut doc, id, mine);
    let shown = ["...", "...", "+++", "aaa", "bbb", "+++", "aaa", "==="];
    assert_eq!(places(&doc, id), shown);
    let plain = show(&mut doc, id, |o| o.bands = false);
    let shown = ["...", "...", "+++", "...", "...", "+++", "...", "==="];
    assert_eq!(plain, shown);
}

#[test]
fn the_foot_and_the_top_have_the_lines_of_the_design() {
    let (mut doc, id) = drawing();
    let blue = rgb(BLUE);
    let across = |doc: &Document| {
        let (_, lines) = drawn(doc, id);
        let level = lines.into_iter().filter(|(_, [_, y, _, to])| y == to);
        let mut ys: Vec<f64> = level
            .map(|(color, [_, y, ..])| {
                assert_eq!(color, blue);
                y
            })
            .collect();
        ys.sort_by(|a, b| b.total_cmp(a));
        ys
    };
    give(&mut doc, id, DesignFamily::Light1);
    let edges = |doc: &Document, rows: &[usize]| -> Vec<f64> {
        let grid = doc.table_grid(id).unwrap();
        rows.iter().map(|row| grid.rows[*row].round()).collect()
    };
    assert_eq!(across(&doc), edges(&doc, &[1, 2, 4]));
    edit(&mut doc, id, TableEdit::RemoveRows(0, 0));
    assert_eq!(across(&doc), edges(&doc, &[0, 1, 3]), "with no title");
    // It takes them with it.
    let own = |doc: &Document| {
        table(doc, id)
            .base_style
            .clone()
            .unwrap()
            .applied_border_edges
    };
    assert_eq!(own(&doc), E::TOP | E::BOTTOM);
    take(&mut doc, id);
    assert_eq!(own(&doc), E::empty());
    assert_eq!(places(&doc, id), ["...", "...", "..."]);
}

#[test]
fn a_design_goes_with_its_last_table() {
    let (mut doc, id) = drawing();
    let names = |doc: &Document| doc.table_styles();
    give(&mut doc, id, DesignFamily::Medium1);
    let copy = doc.copy_entity(id).unwrap();
    give(&mut doc, id, DesignFamily::Dark1);
    assert_eq!(names(&doc), ["dark1 blue", "medium1 blue", "Standard"]);
    // One there is already is used, whatever it is called by now.
    doc.rename_table_style("dark1 blue", "Mine").unwrap();
    give(&mut doc, copy, DesignFamily::Dark1);
    assert_eq!(names(&doc), ["Mine", "Standard"]);
    assert_eq!(
        doc.table_look(copy).unwrap().base.as_deref(),
        Some("Standard")
    );
    // One changed is a table style as any other.
    let mut settings = doc.table_style_settings("Mine").unwrap();
    settings.cells[2].fill = None;
    doc.change_table_style("Mine", &settings).unwrap();
    let look = doc.table_look(id).unwrap();
    assert_eq!((look.design, look.base), (None, None));
    assert!(look.options.is_some(), "with its bands");
    give(&mut doc, id, DesignFamily::Dark1);
    give(&mut doc, copy, DesignFamily::Dark1);
    assert_eq!(names(&doc), ["dark1 blue", "Mine", "Standard"]);
    assert_eq!(doc.table_look(id).unwrap().base.as_deref(), Some("Mine"));
    doc.rename_table_style("Mine", "Ours").unwrap();
    assert_eq!(doc.table_look(id).unwrap().base.as_deref(), Some("Ours"));
    // The current one stays.
    doc.set_current_table_style("dark1 blue").unwrap();
    take(&mut doc, id);
    take(&mut doc, copy);
    assert_eq!(doc.table_style_of(id).unwrap().unwrap(), "Ours");
    assert!(!take(&mut doc, id), "it has none");
    assert_eq!(names(&doc), ["dark1 blue", "Ours", "Standard"]);
}

#[test]
fn a_name_that_is_taken_is_numbered() {
    let (mut doc, id) = drawing();
    doc.create_table_style("medium1 blue", None, None).unwrap();
    give(&mut doc, id, DesignFamily::Medium1);
    assert_eq!(doc.table_style_of(id).unwrap().unwrap(), "medium1 blue (2)");
    let bad = TableEdit::Design {
        design: Some(design(DesignFamily::Dark1)),
        name: "a*b".into(),
    };
    assert!(fails(&mut doc, id, bad).contains("not a valid"));
    take(&mut doc, id);
    let options = DesignOptions::default();
    let no = fails(&mut doc, id, TableEdit::Look(options));
    assert!(no.contains("no bands"), "{no}");
    // Those of the user's cell styles stay, with their numbers.
    let mut settings = doc.table_style_settings("Standard").unwrap();
    let own = CellStyleSettings {
        id: 0,
        name: "Notes".into(),
        ..settings.cells[2].clone()
    };
    settings.cells.push(own);
    doc.change_table_style("Standard", &settings).unwrap();
    edit(
        &mut doc,
        id,
        TableEdit::Format([3, 0, 3, 0], CellFormat::Kind(101)),
    );
    give(&mut doc, id, DesignFamily::Medium3);
    assert_eq!(places(&doc, id)[3], "1bb");
    take(&mut doc, id);
    assert_eq!(places(&doc, id)[3], "1..");
}

#[test]
fn a_copy_and_a_match_show_the_same_parts() {
    let (mut doc, id) = drawing();
    let other = doc.copy_entity(id).unwrap();
    give(&mut doc, id, DesignFamily::Medium1);
    show(&mut doc, id, |o| (o.first, o.bands) = (true, false));
    let shown = places(&doc, id);
    let copy = doc.copy_entity(id).unwrap();
    write(&mut doc, copy, 2, 0, "x");
    assert_eq!(places(&doc, copy), shown);
    let settings = MatchSettings {
        table: true,
        ..MatchSettings::NONE
    };
    assert!(doc.match_properties(id, other, settings).unwrap());
    assert_eq!(places(&doc, other), shown);
    assert_eq!(drawn(&doc, other).0, drawn(&doc, id).0);
    assert!(!doc.match_properties(id, other, settings).unwrap());
    // Its cells pasted elsewhere are of the place they go to.
    let clip = crate::CellClip::of(doc.cad(), table(&doc, id), [3, 0, 3, 2]);
    take(&mut doc, copy);
    edit(
        &mut doc,
        copy,
        TableEdit::Paste([2, 0, 2, 0], Box::new(clip)),
    );
    assert_eq!(places(&doc, copy), ["..."; 4]);
}

#[test]
fn a_new_table_in_a_design_is_dressed() {
    let mut doc = Document::new();
    // One with no table styles, as those older than tables.
    let own: Vec<Handle> = table_styles(doc.cad()).map(|s| s.handle).collect();
    for h in own {
        doc.cad_mut().objects.remove(&h);
    }
    let base = doc.style_for(None).unwrap();
    assert!(base.handle.is_null());
    let name = doc
        .design_style(&base, design(DesignFamily::Medium2), "M")
        .unwrap();
    let spec = TableSpec {
        insertion: Point2::new(0.0, 0.0).unwrap(),
        columns: 2,
        column_width: 50.0,
        data_rows: 3,
        row_lines: 1,
        style: Some(name),
        row_kinds: Some([RowKind::Header, RowKind::Data, RowKind::Data]),
        texts: Vec::new(),
        extras: Default::default(),
    };
    assert_eq!(table_styles(doc.cad()).count(), 2);
    assert_eq!(doc.table_styles(), ["M", "Standard"]);
    let id = doc.add_table(&spec).unwrap();
    assert_eq!(places(&doc, id), ["..", "aa", "bb", "aa", "bb"]);
    let sample = doc.table_sample(&spec).unwrap();
    assert_eq!(sample.fills.len(), 10);
    let kinds: Vec<RowKind> = sample.texts.iter().map(|text| text.kind).collect();
    assert_eq!(
        kinds[..3],
        [RowKind::Header, RowKind::Header, RowKind::Data]
    );
}

#[test]
fn the_design_is_there_when_the_file_is_opened_again() {
    let make = || {
        let (mut doc, id) = drawing();
        give(&mut doc, id, DesignFamily::Medium1);
        show(&mut doc, id, |o| (o.first, o.header) = (true, false));
        (doc, id)
    };
    let (doc, id) = make();
    let (shown, looks) = (places(&doc, id), doc.table_look(id).unwrap());
    let (fills, lines) = drawn(&doc, id);
    read_back(make, |read, id, what| {
        assert_eq!(read.table_look(id).unwrap(), looks, "{what}");
        assert_eq!(places(read, id), shown, "{what}");
        let base = table(read, id).base_style.as_ref().unwrap();
        assert!(applied(base, E::BOTTOM).is_some(), "{what}");
        write(read, id, 2, 1, "x");
        assert_eq!(places(read, id), shown, "{what}");
        assert_eq!(drawn(read, id).0, fills, "{what}");
        assert_eq!(drawn(read, id).1, lines, "{what}");
        take(read, id);
        assert_eq!(read.table_styles(), ["Standard"], "{what}");
        assert_eq!(places(read, id), ["..."; 4], "{what}");
    });
}

#[test]
fn each_family_is_as_it_was_drawn() {
    use DesignFamily as F;
    let of = |family, role| design(family).paint(role);
    for family in F::ALL {
        assert_eq!(F::named(family.name()), Some(family));
        for role in [
            Role::Title,
            Role::Header,
            Role::Side,
            Role::Subtotal,
            Role::Total,
        ] {
            assert!(of(family, role).unwrap().bold, "{family:?} {role:?}");
        }
        assert!(!of(family, Role::Data).unwrap().bold);
        // Light ink on a dark fill, and dark on a light one.
        for role in Role::OWN {
            if let Some(Paint {
                fill: Some(fill),
                ink,
                ..
            }) = of(family, role)
            {
                assert_eq!(ink, Some(over(fill)));
            }
        }
    }
    assert_eq!(over([255, 255, 0]), INK);
    assert_eq!(over([0, 0, 255]), WHITE);
    assert_eq!(tint(BLUE, 0.8), [0xDB, 0xE9, 0xF6]);
    assert_eq!(shade(BLUE, 0.5), [37, 72, 104]);
    assert_eq!(of(F::Light1, Role::Header).unwrap().ink, Some(BLUE));
    let black = TableDesign {
        family: F::Light1,
        color: DESIGN_BLACK,
    };
    assert_eq!(black.paint(Role::Header).unwrap().ink, None);
    assert_eq!(black.thumb().rows[0].line, Some(Color::ByBlock));
    assert_eq!(of(F::Light2, Role::Band2), None);
    assert_eq!(of(F::Medium2, Role::Side1), None);
    assert_eq!(of(F::Medium3, Role::Side).unwrap().fill, Some(BLUE));
    assert_eq!(of(F::Dark1, Role::Total).unwrap().fill, Some(BLACK));
    // Told apart by its lines alone.
    let thumb = design(F::Light2).thumb();
    let fills: Vec<_> = thumb.rows.iter().map(|row| row.fill).collect();
    assert_eq!(fills, [Some(rgb(BLUE)), None, None, None, None]);
    let thumb = design(F::Medium2).thumb();
    let fills: Vec<_> = thumb.rows.iter().map(|row| row.fill.unwrap()).collect();
    let (first, second) = (rgb(tint(BLUE, 0.6)), rgb(tint(BLUE, 0.8)));
    assert_eq!(fills, [rgb(BLUE), first, second, first, second]);
    assert_eq!(thumb.grid, Some(rgb(WHITE)));
    assert_eq!(thumb.rows[1].line, Some(rgb(WHITE)));
}

#[test]
fn thick_letters_are_one_text_style() {
    let (mut doc, _) = drawing();
    let bold = doc.bold_text_style("Standard").unwrap();
    assert_eq!(bold, "Standard Bold");
    assert_eq!(doc.bold_text_style("standard").unwrap(), bold);
    assert_eq!(doc.bold_text_style(&bold).unwrap(), bold);
    let own = doc.cad().text_styles.get(&bold).unwrap();
    assert!(is_bold(own));
    assert_eq!(
        (&*own.true_type_font, &*own.font_file),
        (FACE, "arialbd.ttf")
    );
    // One that only has the name is not it.
    doc.create_text_style("Narrow", None).unwrap();
    doc.create_text_style("Narrow Bold", None).unwrap();
    let narrow = crate::TextStyle {
        width_factor: 0.8,
        font_family: "Calibri".into(),
        font_file: "calibri.ttf".into(),
        ..doc.text_style("Narrow").unwrap()
    };
    doc.set_text_style("Narrow", &narrow).unwrap();
    let bold = doc.bold_text_style("Narrow").unwrap();
    assert_eq!(bold, "Narrow Bold (2)");
    let own = doc.text_style(&bold).unwrap();
    assert_eq!((own.width_factor, &*own.font_file), (0.8, "calibri.ttf"));
    // An SHX font has no thick letters, whatever its flags say; and one of
    // an external reference has a name of its own.
    let mut far = doc.cad().text_styles.get("Standard").unwrap().clone();
    far.name = "x|y".into();
    far.true_type_font_flags = BOLD;
    far.big_font_file = "big.shx".into();
    assert!(far.true_type_font.is_empty() && !is_bold(&far));
    doc.add_text_style(far).unwrap();
    let bold = doc.bold_text_style("x|y").unwrap();
    assert_eq!(bold, "x_y Bold");
    assert_eq!(doc.cad().text_styles.get(&bold).unwrap().big_font_file, "");
}

#[test]
fn a_design_goes_through_the_block_editor() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    show(&mut doc, id, |o| o.first = true);
    let at = Point2::new(0.0, 0.0).unwrap();
    doc.create_block("SHEET", at, &[id]).unwrap();
    let inside = |doc: &Document, block: &str| -> EntityId {
        let mut all = doc.cad().entities_in_block(block);
        let one = all.find(|e| matches!(e, EntityType::Table(_)));
        one.unwrap().common().handle.value()
    };
    let mut editor = doc.block_editor("SHEET").unwrap();
    let own = inside(&editor, "*Model_Space");
    assert!(editor.table_look(own).unwrap().options.unwrap().first);
    show(&mut editor, own, |o| o.last = true);
    // As it is, and as one the drawing does not have.
    doc.replace_block_contents("SHEET", &editor).unwrap();
    let saved = inside(&doc, "SHEET");
    assert_eq!(doc.table_look(saved), editor.table_look(own));
    assert_eq!(places(&doc, saved), ["...", "...", "AaA", "BbB"]);
    give(&mut editor, own, DesignFamily::Light3);
    let mut settings = editor.table_style_settings("light3 blue").unwrap();
    editor
        .load_linetypes(
            &Document::parse_linetype_file("*THIN, Thin\nA,1,-1\n*LOST, Lost\nA,1,-2\n").unwrap(),
        )
        .unwrap();
    editor.create_text_style("Apart", None).unwrap();
    settings.cells[2].borders[0].linetype = "THIN".into();
    settings.cells[2].text_style = "Apart".into();
    editor.change_table_style("light3 blue", &settings).unwrap();
    give(&mut editor, own, DesignFamily::Dark1);
    doc.replace_block_contents("SHEET", &editor).unwrap();
    let saved = inside(&doc, "SHEET");
    let look = doc.table_look(saved).unwrap();
    assert_eq!(look, editor.table_look(own).unwrap());
    // The one it was made from came with it, and what that one needs.
    assert_eq!(look.base.as_deref(), Some("light3 blue"));
    assert_eq!(
        doc.table_style_settings("light3 blue").unwrap(),
        editor.table_style_settings("light3 blue").unwrap()
    );
    assert!(doc.cad().line_types.contains("THIN"));
    assert!(!doc.cad().line_types.contains("LOST"));
    // Another with that line.
    editor
        .create_table_style("Other", Some("light3 blue"), None)
        .unwrap();
    edit(&mut editor, own, TableEdit::Style("Other".into()));
    doc.replace_block_contents("SHEET", &editor).unwrap();
    let last = inside(&doc, "SHEET");
    assert_eq!(doc.table_style_of(last).unwrap().unwrap(), "Other");
    edit(&mut editor, own, TableEdit::Style("dark1 blue".into()));
    doc.replace_block_contents("SHEET", &editor).unwrap();
    let saved = inside(&doc, "SHEET");
    let named = doc.table_style("dark1 blue").unwrap().handle;
    assert_eq!(table(&doc, saved).table_style_handle, Some(named));
    assert!(doc.table_cell(saved, 1, 0).unwrap().emphasis.bold);
}

#[test]
fn the_style_a_design_is_made_from_can_go() {
    let (mut doc, id) = drawing();
    doc.create_table_style("Mine", None, None).unwrap();
    edit(&mut doc, id, TableEdit::Style("Mine".into()));
    give(&mut doc, id, DesignFamily::Medium1);
    let copy = doc.copy_entity(id).unwrap();
    edit(&mut doc, copy, TableEdit::Style("Standard".into()));
    give(&mut doc, copy, DesignFamily::Medium1);
    // Alike, but each goes back to its own.
    let own = |doc: &Document, id| doc.table_style_of(id).unwrap().unwrap();
    assert_eq!(own(&doc, id), "medium1 blue");
    assert_eq!(own(&doc, copy), "medium1 blue (2)");
    doc.delete_table_style("Mine").unwrap();
    assert_eq!(doc.table_look(id).unwrap().base, None);
    take(&mut doc, id);
    assert_eq!(own(&doc, id), "Standard");
    // Made again from one that has changed, it is another.
    let mut settings = doc.table_style_settings("Standard").unwrap();
    settings.cells[2].height = 7.0;
    doc.change_table_style("Standard", &settings).unwrap();
    give(&mut doc, id, DesignFamily::Medium1);
    let again = doc.table_style_settings(&own(&doc, id)).unwrap();
    assert_ne!(own(&doc, id), own(&doc, copy));
    assert_eq!(again.cells[2].height, 7.0);
    let base = doc.style_for(Some("Standard")).unwrap();
    let headless = TableStyle {
        header_suppressed: true,
        modern_cell_style_handle: base.handle,
        ..base
    };
    let wanted = design(DesignFamily::Medium1);
    let name = doc.design_style(&headless, wanted, "Low").unwrap();
    assert_eq!(name, "Low");
    let low = doc.table_style("Low").unwrap();
    assert!(low.modern_cell_style_handle.is_null());
    // The programs that know no cell styles find them beside it.
    let extra = doc.cad().extension_dictionary_handle(low.handle).unwrap();
    let Some(ObjectType::Dictionary(entries)) = doc.cad().objects.get(&extra) else {
        panic!("it has none");
    };
    let map = "ACAD_ROUNDTRIP_2008_TABLESTYLE_CELLSTYLEMAP";
    assert!(entries.get(map).is_some());
}

#[test]
fn the_rows_fit_the_cell_styles_of_their_places() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    let mut settings = doc.table_style_settings("medium1 blue").unwrap();
    let band = settings.cells.iter_mut().find(|c| c.name == "Band 1");
    band.unwrap().height = 20.0;
    doc.change_table_style("medium1 blue", &settings).unwrap();
    let now = heights(&doc, id);
    let (high, low) = (now[2], now[3]);
    assert!(high > 20.0 && low < 10.0, "{now:?}");
    // One written under the last.
    doc.set_table_cells(id, &[(4, 0, "9".into())], true)
        .unwrap();
    assert_eq!(heights(&doc, id)[2..], [high, low, high]);
    // Each is another when one goes.
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(heights(&doc, id)[2..], [high, low]);
    show(&mut doc, id, |o| o.bands = false);
    assert_eq!(heights(&doc, id)[2..], [low, low]);
}

#[test]
fn the_lines_of_the_user_stay() {
    let (mut doc, id) = drawing();
    let mut red = CellBorder::new();
    (red.override_flags, red.color) = (B::COLOR, acadrust::Color::from_rgb(255, 0, 0));
    let h = handle(id);
    if let Some(EntityType::Table(own)) = doc.cad_mut().get_entity_mut(h) {
        let base = own.base_style.get_or_insert_with(|| CellStyle {
            style_type: CellStyleType::Table,
            ..CellStyle::new()
        });
        assert!(put_end(base, E::TOP, red.clone()));
    }
    give(&mut doc, id, DesignFamily::Medium1);
    take(&mut doc, id);
    let base = table(&doc, id).base_style.as_ref().unwrap();
    assert_eq!(applied(base, E::TOP), Some(&red));
    // The foot is that of the design's total, as its style says now.
    give(&mut doc, id, DesignFamily::Medium1);
    let mut settings = doc.table_style_settings("medium1 blue").unwrap();
    let total = settings.cells.iter_mut().find(|c| c.name == "Total");
    total.unwrap().borders[2].double = Some(1.25);
    doc.change_table_style("medium1 blue", &settings).unwrap();
    let base = table(&doc, id).base_style.as_ref().unwrap();
    let foot = applied(base, E::BOTTOM).unwrap();
    assert_eq!(foot.border_type, BorderType::Double);
    assert_eq!(foot.double_spacing, 1.25);
}

#[test]
fn a_table_style_with_no_places_left_takes_them_out() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    show(&mut doc, id, |o| (o.header, o.first) = (false, true));
    let mut settings = doc.table_style_settings("medium1 blue").unwrap();
    let xrecords = |doc: &Document| {
        let all = doc.cad().objects.values();
        all.filter(|o| matches!(o, ObjectType::XRecord(_))).count()
    };
    let before = xrecords(&doc);
    settings.cells.retain(|cell| cell.name != "Total");
    doc.change_table_style("medium1 blue", &settings).unwrap();
    assert_eq!(xrecords(&doc), before - 1, "what said it is a design");
    assert_eq!(places(&doc, id), ["..."; 4]);
    assert_eq!(doc.table_look(id).unwrap(), TableLook::default());
}

#[test]
fn what_another_version_says_of_the_look_stays() {
    let (mut doc, id) = drawing();
    give(&mut doc, id, DesignFamily::Medium1);
    show(&mut doc, id, |o| o.first = true);
    let record = doc.cad().xrecord(handle(id), OPTIONS_KEY).unwrap();
    let mut pairs = read_pairs(record).unwrap().1;
    pairs.push(("shadow".into(), "2".into()));
    write_record(doc.cad_mut(), handle(id), OPTIONS_KEY, pairs);
    show(&mut doc, id, |o| o.last = true);
    let record = doc.cad().xrecord(handle(id), OPTIONS_KEY).unwrap();
    let pairs = read_pairs(record).unwrap().1;
    assert!(pairs.contains(&("shadow".into(), "2".into())));
    assert_eq!(pairs.len(), 6);
}

#[test]
fn a_table_ours_does_not_draw_only_takes_the_style() {
    let (mut doc, id) = drawing();
    let turned = doc.copy_entity(id).unwrap();
    if let Some(EntityType::Table(own)) = doc.cad_mut().get_entity_mut(handle(turned)) {
        own.rows[2].cells[0].rotation = 0.5;
    }
    give(&mut doc, id, DesignFamily::Medium1);
    let settings = MatchSettings {
        table: true,
        ..MatchSettings::NONE
    };
    let before = drawn(&doc, turned);
    assert!(doc.match_properties(id, turned, settings).unwrap());
    let own = |id| table(&doc, id).table_style_handle;
    assert_eq!(own(turned), own(id));
    assert_eq!(drawn(&doc, turned), before);
    assert_eq!(places(&doc, turned), ["..."; 4]);
    assert!(!doc.match_properties(id, turned, settings).unwrap());
}

#[test]
fn a_new_table_is_made_in_a_design_with_its_parts() {
    let mut doc = Document::new();
    let of = |doc: &Document, name: Option<&str>| doc.table_style_look(name).unwrap();
    assert_eq!(of(&doc, None), TableLook::default());
    let medium = design(DesignFamily::Medium1);
    let (trial, name) = doc.with_design(None, medium).unwrap();
    assert_eq!(of(&trial, Some(&name)).design, Some(medium));
    assert_eq!(doc.table_styles(), ["Standard"], "it is not touched");
    let made = doc.use_table_design("Standard", medium, "Blue").unwrap();
    assert_eq!(
        (made.as_str(), doc.current_table_style()),
        ("Blue", "Blue".into())
    );
    let look = of(&doc, None);
    assert_eq!(
        (look.design, look.base.as_deref()),
        (Some(medium), Some("Standard"))
    );
    assert_eq!(look.options, Some(DesignOptions::default()));
    // One made from a design is made from what that one was.
    let dark = design(DesignFamily::Dark1);
    let (trial, name) = doc.with_design(Some("Blue"), dark).unwrap();
    assert_eq!(of(&trial, Some(&name)).base.as_deref(), Some("Standard"));
    let made = doc.use_table_design("Blue", dark, "Dark").unwrap();
    assert_eq!(of(&doc, Some(&made)).base.as_deref(), Some("Standard"));
    assert_eq!(
        doc.use_table_design("Dark", medium, "Other").unwrap(),
        "Blue"
    );
    let extras = crate::TableExtras {
        look: DesignOptions {
            first: true,
            ..DesignOptions::default()
        },
        number: None,
        total: Some("Total".into()),
        sheet: None,
    };
    let spec = TableSpec {
        insertion: Point2::new(0.0, 0.0).unwrap(),
        columns: 3,
        column_width: 50.0,
        data_rows: 2,
        row_lines: 1,
        style: None,
        row_kinds: None,
        texts: Vec::new(),
        extras,
    };
    let id = doc.add_table(&spec).unwrap();
    assert_eq!(places(&doc, id), ["...", "...", "Aaa", "Bbb", "==="]);
    assert!(doc.table_look(id).unwrap().options.unwrap().first);
    let sample = doc.table_sample(&spec).unwrap();
    assert_eq!(sample.fills.len(), drawn(&doc, id).0.len());
    let mut bare = spec.clone();
    bare.extras.look.bands = false;
    let bare = doc.table_sample(&bare).unwrap();
    assert_ne!(bare.fills, sample.fills);
    let kinds: Vec<RowKind> = sample.texts.iter().map(|t| t.kind).collect();
    assert_eq!(
        kinds[..3],
        [RowKind::Title, RowKind::Header, RowKind::Header]
    );
    // What any table shows is not kept, and in a table style with no parts,
    // nothing is kept of them.
    let plain = TableSpec {
        style: Some("Standard".into()),
        ..spec.clone()
    };
    let mut usual = spec.clone();
    usual.extras.look = DesignOptions::default();
    for spec in [&plain, &usual] {
        let id = doc.add_table(spec).unwrap();
        assert!(doc.cad().xrecord(handle(id), OPTIONS_KEY).is_none());
    }
}
