use acadrust::types::DxfVersion;

use super::*;
use crate::drawing::Shape;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A table of `columns` by `rows` at (100, 200), its columns 63.5 wide.
fn spec(columns: usize, rows: usize) -> TableSpec {
    TableSpec {
        insertion: p(100.0, 200.0),
        columns,
        column_width: 63.5,
        data_rows: rows,
        row_lines: 1,
        style: None,
        row_kinds: None,
        texts: Vec::new(),
        extras: Default::default(),
    }
}

fn table(doc: &Document, id: EntityId) -> &Table {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Table(table)) => table,
        other => panic!("{other:?}"),
    }
}

fn heights(table: &Table) -> Vec<f64> {
    table
        .rows
        .iter()
        .map(|r| (r.height * 1e6).round() / 1e6)
        .collect()
}

fn block_len(doc: &Document, id: EntityId) -> usize {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    doc.cad().entities_in_block(&record.name).count()
}

/// The lines table `id`, with no texts, draws.
fn drawn(doc: &Document, id: EntityId) -> Vec<[Point2; 2]> {
    let items = doc.drawing(id).unwrap();
    items
        .iter()
        .map(|item| match &item.shape {
            Shape::Line(l) => [l.start(), l.end()],
            other => panic!("not a line: {other:?}"),
        })
        .collect()
}

/// The least and the most x and y of `lines`.
fn bounds(lines: &[[Point2; 2]]) -> [f64; 4] {
    let start = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
    lines.iter().flatten().fold(start, |b, q| {
        [
            b[0].min(q.x()),
            b[1].min(q.y()),
            b[2].max(q.x()),
            b[3].max(q.y()),
        ]
    })
}

/// Changes every table style of the drawing.
fn change_style(doc: &mut Document, change: impl Fn(&mut TableStyle)) {
    for object in doc.cad_mut().objects.values_mut() {
        if let ObjectType::TableStyle(style) = object {
            change(style);
        }
    }
}

#[test]
fn a_new_drawing_has_acadiso_s_table_style() {
    let doc = Document::new();
    assert_eq!(doc.table_styles(), ["Standard"]);
    assert_eq!(doc.current_table_style(), "Standard");
    let style = doc.table_style("STANDARD").unwrap();
    assert_eq!((style.horizontal_margin, style.vertical_margin), (1.5, 1.5));
    assert_eq!(style.title_row_style.text_height, 6.0);
    assert_eq!(style.header_row_style.text_height, 4.5);
    assert_eq!(style.data_row_style.text_height, 4.5);
    assert_eq!(style.data_row_style.alignment, CellAlignment::TopCenter);
    assert!(!style.handle.is_null() && !style.owner_handle.is_null());
}

#[test]
fn a_table_has_its_title_its_header_and_its_data_rows() {
    let mut doc = Document::new();
    let id = doc.add_table(&spec(5, 2)).unwrap();
    let made = table(&doc, id);
    assert_eq!((made.rows.len(), made.columns.len()), (4, 5));
    assert_eq!(heights(made), [11.0, 9.0, 9.0, 9.0]);
    assert!(made.columns.iter().all(|c| c.width == 63.5));
    assert_eq!(made.canonical_merged_ranges().len(), 1, "the title");
    assert_eq!(made.insertion_point, Vector3::new(100.0, 200.0, 0.0));
    assert!(made.block_name.to_uppercase().starts_with("*T"));
    // As the programs that write R2010 and later leave it: its block by its
    // handle too, and one part from its first row to its last.
    let record = doc.cad().block_records.get(&made.block_name).unwrap();
    assert_eq!(made.block_record_handle, Some(record.handle));
    let parts: Vec<_> = made
        .break_ranges
        .iter()
        .map(|r| (r.start_row, r.end_row))
        .collect();
    assert_eq!(parts, [(0, 3)]);
    // Five lines across; two edges and four lines below the title down.
    assert_eq!(block_len(&doc, id), 5 + 6);
    assert_eq!(bounds(&drawn(&doc, id)), [100.0, 162.0, 417.5, 200.0]);
}

#[test]
fn the_lines_given_are_the_data_rows_and_texts_raise_theirs() {
    let mut doc = Document::new();
    let mut spec = spec(2, 2);
    spec.row_lines = 3;
    spec.texts = vec![
        vec!["Doors".into()],
        vec!["Code".into(), "Width\nin m".into()],
        vec!["{P1}".into(), String::new()],
    ];
    let id = doc.add_table(&spec).unwrap();
    let made = table(&doc, id);
    assert_eq!(heights(made), [11.0, 16.5, 24.0, 24.0]);
    assert_eq!(made.rows[1].cells[1].text_value(), "Width\\Pin m");
    assert_eq!(made.rows[2].cells[0].text_value(), "\\{P1\\}");
    assert!(made.rows[2].cells[1].contents.is_empty());
}

#[test]
fn a_style_without_title_or_header_has_only_data() {
    let mut doc = Document::new();
    change_style(&mut doc, |style| {
        style.flags |= acadrust::objects::TableStyleFlags::TITLE_SUPPRESSED;
        style.flags |= acadrust::objects::TableStyleFlags::HEADER_SUPPRESSED;
    });
    let id = doc.add_table(&spec(2, 2)).unwrap();
    assert_eq!(heights(table(&doc, id)), [9.0, 9.0]);
    assert!(table(&doc, id).canonical_merged_ranges().is_empty());
}

#[test]
fn what_makes_no_table_is_refused_and_leaves_the_drawing_as_it_was() {
    let mut doc = Document::new();
    let before = doc.cad().entities().count();
    let mut tried: Vec<TableSpec> = Vec::new();
    for (columns, rows) in [(0, 1), (257, 1), (1, 0), (200, 1000)] {
        tried.push(spec(columns, rows));
    }
    for width in [0.0, -1.0, f64::NAN, f64::INFINITY] {
        tried.push(TableSpec {
            column_width: width,
            ..spec(1, 1)
        });
    }
    tried.push(TableSpec {
        row_lines: 0,
        ..spec(1, 1)
    });
    tried.push(TableSpec {
        style: Some("Missing".into()),
        ..spec(1, 1)
    });
    for spec in tried {
        assert!(doc.add_table(&spec).is_err(), "{spec:?}");
        assert!(doc.table_preview(&spec).is_err(), "{spec:?}");
    }
    assert_eq!(doc.cad().entities().count(), before);
}

#[test]
fn the_preview_is_the_grid_the_table_will_have() {
    let mut doc = Document::new();
    let spec = spec(3, 4);
    let sorted = |mut lines: Vec<[Point2; 2]>| {
        let key = |l: &[Point2; 2]| format!("{l:?}");
        lines.sort_by_key(key);
        lines
    };
    let preview = sorted(doc.table_preview(&spec).unwrap());
    let id = doc.add_table(&spec).unwrap();
    assert_eq!(preview, sorted(drawn(&doc, id)));
}

#[test]
fn a_style_with_no_borders_still_shows_its_outline() {
    let mut doc = Document::new();
    change_style(&mut doc, |style| {
        for name in ["_TITLE", "_HEADER", "_DATA"] {
            let named = style.cell_style_mut(name).unwrap();
            for edge in [1, 2, 4, 8, 16, 32] {
                named.cell_style.grid_mut(edge).border.is_invisible = false;
            }
        }
    });
    let lines = doc.table_preview(&spec(2, 1)).unwrap();
    assert_eq!(lines.len(), 4);
    assert_eq!(lines[2], [p(227.0, 171.0), p(100.0, 171.0)]);
}

#[test]
fn a_table_of_very_many_cells_shows_only_its_outline() {
    let mut doc = Document::new();
    let spec = spec(100, 50);
    let preview = doc.table_preview(&spec).unwrap();
    assert_eq!(preview.len(), 4);
    let id = doc.add_table(&spec).unwrap();
    assert_eq!(bounds(&preview), bounds(&drawn(&doc, id)));
}

#[test]
fn the_columns_start_as_wide_as_autocad_s() {
    let mut doc = Document::new();
    assert_eq!(doc.table_column_width(), 63.5);
    doc.cad_mut().header.measurement = 0;
    assert_eq!(doc.table_column_width(), 2.5);
}

fn window(width: f64, height: f64) -> TableWindow {
    TableWindow {
        first: p(0.0, 0.0),
        second: p(width, height),
        columns: None,
        column_width: 50.0,
        data_rows: None,
        row_lines: 1,
        style: None,
        row_kinds: None,
        extras: Default::default(),
    }
}

#[test]
fn a_window_decides_what_is_left_to_it() {
    let doc = Document::new();
    // 20 for the title and the header, then rows of 9.
    let spec = doc
        .table_in_window(&window(210.0, 20.0 + 9.0 * 3.0))
        .unwrap();
    assert_eq!((spec.columns, spec.column_width), (4, 50.0));
    assert_eq!((spec.data_rows, spec.row_lines), (3, 1));
    assert_eq!(spec.insertion, p(0.0, 47.0), "its upper left corner");

    let given = TableWindow {
        columns: Some(3),
        data_rows: Some(2),
        ..window(210.0, -(20.0 + 16.5 * 2.0 + 1.0))
    };
    let spec = doc.table_in_window(&given).unwrap();
    assert_eq!((spec.columns, spec.column_width), (3, 70.0));
    assert_eq!((spec.data_rows, spec.row_lines), (2, 2));
    assert_eq!(spec.insertion, p(0.0, 0.0));
}

#[test]
fn a_window_starts_at_its_lower_corner_where_rows_go_up() {
    let mut doc = Document::new();
    change_style(&mut doc, |style| {
        style.flow_direction = acadrust::objects::TableFlowDirection::Up;
    });
    let spec = doc.table_in_window(&window(210.0, -47.0)).unwrap();
    assert_eq!(spec.insertion, p(0.0, -47.0));
    let grid = bounds(&doc.table_preview(&spec).unwrap());
    assert_eq!(grid, [0.0, -47.0, 200.0, 0.0]);
}

#[test]
fn a_window_too_small_has_one_of_each_and_one_of_no_size_is_refused() {
    let doc = Document::new();
    let spec = doc.table_in_window(&window(1.0, 1.0)).unwrap();
    assert_eq!((spec.columns, spec.data_rows, spec.row_lines), (1, 1, 1));
    let given = TableWindow {
        data_rows: Some(8),
        ..window(1.0, 1.0)
    };
    let spec = doc.table_in_window(&given).unwrap();
    assert_eq!((spec.data_rows, spec.row_lines), (8, 1));
    assert!(doc.table_in_window(&window(0.0, 5.0)).is_err());
    assert!(doc.table_in_window(&window(5.0, 0.0)).is_err());
    for wrong in [Some(0), Some(300)] {
        let given = TableWindow {
            columns: wrong,
            ..window(5.0, 5.0)
        };
        assert_eq!(doc.table_in_window(&given).is_err(), wrong == Some(0));
    }
}

#[test]
fn a_huge_window_makes_no_more_cells_than_a_table_has() {
    let doc = Document::new();
    let spec = doc.table_in_window(&window(1e9, 1e9)).unwrap();
    assert_eq!(spec.columns, 256);
    assert!((spec.data_rows + 2) * 256 <= MOST_CELLS);
    assert!(doc.table_preview(&spec).is_ok());
}

#[test]
fn the_current_table_style_is_kept_and_a_missing_one_refused() {
    let mut doc = Document::new();
    let mut other = standard(doc.cad(), true);
    "Doors".clone_into(&mut other.name);
    doc.add_table_style(other).unwrap();
    assert_eq!(doc.table_styles(), ["Doors", "Standard"]);
    doc.set_current_table_style("doors").unwrap();
    assert_eq!(doc.current_table_style(), "Doors");
    assert!(matches!(
        doc.set_current_table_style("Missing"),
        Err(DocumentError::TableStyleNotFound(name)) if name == "Missing"
    ));
    let id = doc.add_table(&spec(1, 1)).unwrap();
    let handle = doc.table_style("Doors").unwrap().handle;
    assert_eq!(table(&doc, id).table_style_handle, Some(handle));
}

/// A drawing without table styles, as those older than tables.
fn without_styles() -> Document {
    let mut doc = Document::new();
    doc.cad_mut()
        .objects
        .retain(|_, object| !matches!(object, ObjectType::TableStyle(_)));
    doc
}

#[test]
fn standard_is_asked_for_by_its_name_in_a_drawing_with_no_table_styles() {
    let mut doc = without_styles();
    assert!(doc.table_styles().is_empty());
    let named = TableSpec {
        style: Some(doc.current_table_style()),
        ..spec(2, 1)
    };
    let kinds = doc.table_row_kinds(named.style.as_deref()).unwrap();
    assert_eq!(kinds, [RowKind::Title, RowKind::Header, RowKind::Data]);
    assert_eq!(
        doc.table_sample(&named).unwrap(),
        doc.table_sample(&spec(2, 1)).unwrap()
    );
    doc.add_table(&named).unwrap();
    assert_eq!(doc.table_styles(), ["Standard"], "made with the table");
    let missing = Some("Doors".to_owned());
    let spec = TableSpec {
        style: missing,
        ..spec(2, 1)
    };
    assert!(without_styles().table_sample(&spec).is_err());
}

#[test]
fn a_drawing_with_no_table_styles_gets_one_with_its_first_table() {
    let mut doc = Document::new();
    let cad = doc.cad_mut();
    cad.objects
        .retain(|_, object| !matches!(object, ObjectType::TableStyle(_)));
    let root = cad.header.named_objects_dict_handle;
    if let Some(ObjectType::Dictionary(root)) = cad.objects.get_mut(&root) {
        root.entries.retain(|(name, _)| name != STYLES);
    }
    assert!(doc.table_styles().is_empty());
    assert_eq!(doc.table_preview(&spec(2, 1)).unwrap().len(), 4 + 3);
    assert!(doc.table_styles().is_empty(), "a preview changes nothing");
    let id = doc.add_table(&spec(2, 1)).unwrap();
    assert_eq!(doc.table_styles(), ["Standard"]);
    let style = doc.table_style("Standard").unwrap();
    assert_eq!(table(&doc, id).table_style_handle, Some(style.handle));
    assert!(doc.cad().objects.contains_key(&style.owner_handle));
}

/// The cell styles of the rows of `table`, by their numbers.
fn kinds(table: &Table) -> Vec<i32> {
    table.rows.iter().map(|row| row.style_id).collect()
}

use RowKind::{Data, Header, Title};

#[test]
fn the_rows_take_the_cell_styles_asked_for() {
    let mut doc = Document::new();
    let asked = |row_kinds: [RowKind; 3], columns: usize| TableSpec {
        row_kinds: Some(row_kinds),
        row_lines: 2,
        ..spec(columns, 2)
    };
    let id = doc.add_table(&asked([Header, Title, Data], 3)).unwrap();
    let made = table(&doc, id);
    assert_eq!(kinds(made), [2, 1, 3, 3]);
    assert_eq!(heights(made), [9.0, 11.0, 16.5, 16.5]);
    let merged = made.canonical_merged_ranges();
    assert_eq!(merged, [CellRange::new(1, 0, 1, 2)], "the title alone");

    // All of them titles, the lines asked for only in the data rows.
    let id = doc.add_table(&asked([Title; 3], 3)).unwrap();
    let made = table(&doc, id);
    assert_eq!(heights(made), [11.0, 11.0, 21.0, 21.0]);
    assert_eq!(made.canonical_merged_ranges().len(), 4);
    assert_eq!(block_len(&doc, id), 5 + 2, "no lines between columns");

    let id = doc.add_table(&asked([Data; 3], 3)).unwrap();
    let made = table(&doc, id);
    assert_eq!(kinds(made), [3, 3, 3, 3]);
    assert!(made.canonical_merged_ranges().is_empty());

    let id = doc.add_table(&asked([Title; 3], 1)).unwrap();
    assert!(table(&doc, id).canonical_merged_ranges().is_empty());
}

#[test]
fn a_style_says_the_cell_styles_its_rows_start_with() {
    use acadrust::objects::TableStyleFlags as F;
    for (flags, expected) in [
        (F::empty(), [Title, Header, Data]),
        (F::HEADER_SUPPRESSED, [Title, Data, Data]),
        (F::TITLE_SUPPRESSED, [Header, Data, Data]),
        (F::TITLE_SUPPRESSED | F::HEADER_SUPPRESSED, [Data; 3]),
    ] {
        let mut doc = Document::new();
        change_style(&mut doc, |style| style.flags |= flags);
        assert_eq!(doc.table_row_kinds(None).unwrap(), expected);
        assert_eq!(doc.table_row_kinds(Some("standard")).unwrap(), expected);
    }
    assert!(Document::new().table_row_kinds(Some("Missing")).is_err());
}

#[test]
fn a_window_counts_the_two_rows_the_cell_styles_give() {
    let mut doc = Document::new();
    change_style(&mut doc, |style| {
        style.flags |= acadrust::objects::TableStyleFlags::TITLE_SUPPRESSED;
        style.flags |= acadrust::objects::TableStyleFlags::HEADER_SUPPRESSED;
    });
    let asked = TableWindow {
        row_kinds: Some([Title, Header, Data]),
        ..window(210.0, 20.0 + 9.0 * 3.0)
    };
    let spec = doc.table_in_window(&asked).unwrap();
    assert_eq!((spec.data_rows, spec.row_kinds), (3, asked.row_kinds));
    let huge = TableWindow {
        row_kinds: Some([Data; 3]),
        ..window(1e9, 1e9)
    };
    let spec = doc.table_in_window(&huge).unwrap();
    assert!(
        doc.table_preview(&spec).is_ok(),
        "no more cells than allowed"
    );
}

#[test]
fn the_sample_is_the_table_from_its_upper_left_corner_down() {
    let mut doc = Document::new();
    let spec = TableSpec {
        row_kinds: Some([Title, Header, Data]),
        // Too narrow for what the sample's cells say: no row grows by it.
        column_width: 4.0,
        ..spec(2, 1)
    };
    let sample = doc.table_sample(&spec).unwrap();
    assert_eq!((sample.width, sample.height), (8.0, 29.0));
    let ends: Vec<[Point2; 2]> = sample
        .lines
        .iter()
        .map(|([a, b, c, d], _, _)| [p(*a, *b), p(*c, *d)])
        .collect();
    assert_eq!(bounds(&ends), [0.0, 0.0, 8.0, 29.0]);
    assert_eq!(ends.len(), 4 + 3);
    assert!(sample.fills.is_empty());
    let texts: Vec<_> = sample
        .texts
        .iter()
        .map(|t| (t.kind, t.attachment, t.height))
        .collect();
    assert_eq!(
        texts,
        [
            (Title, 5, 6.0),
            (Header, 5, 4.5),
            (Header, 5, 4.5),
            (Data, 2, 4.5),
            (Data, 2, 4.5)
        ]
    );
    assert_eq!(sample.texts[0].at, (4.0, 5.5));
    assert_eq!(sample.texts[0].width, 5.0, "both columns, less the margins");

    // Rows that go up are shown as they will be: the title below.
    change_style(&mut doc, |style| {
        style.flow_direction = acadrust::objects::TableFlowDirection::Up;
        let title = style.cell_style_mut("_TITLE").unwrap();
        title.cell_style.background_color = acadrust::Color::from_index(2);
    });
    let sample = doc.table_sample(&spec).unwrap();
    assert_eq!(sample.texts[0].at, (4.0, 23.5));
    let fill = ([0.0, 18.0, 8.0, 29.0], Color::Index(2));
    assert_eq!(sample.fills, [fill]);
}

#[test]
fn the_sample_of_very_many_cells_is_its_outline() {
    let doc = Document::new();
    let sample = doc.table_sample(&spec(100, 50)).unwrap();
    assert_eq!((sample.width, sample.height), (6350.0, 20.0 + 50.0 * 9.0));
    assert_eq!(sample.lines.len(), 4);
    assert_eq!(sample.lines[2].0, [6350.0, 470.0, 0.0, 470.0]);
    assert!(sample.texts.is_empty());
    assert!(doc.table_sample(&spec(0, 1)).is_err());
}

#[test]
fn a_table_made_here_is_saved_in_every_version_and_reads_back() {
    for version in [
        DxfVersion::AC1015,
        DxfVersion::AC1018,
        DxfVersion::AC1021,
        DxfVersion::AC1024,
        DxfVersion::AC1027,
        DxfVersion::AC1032,
    ] {
        let mut doc = Document::new();
        doc.cad_mut().version = version;
        let mut spec = spec(3, 2);
        spec.texts = vec![vec!["Doors".into()], vec!["Code".into(), "Width".into()]];
        let id = doc.add_table(&spec).unwrap();
        let dir = tempfile::tempdir().unwrap();
        for name in ["table.dwg", "table.dxf"] {
            let path = dir.path().join(name);
            doc.save(&path)
                .unwrap_or_else(|e| panic!("{version:?} {name}: {e}"));
            let read = Document::open(&path).unwrap();
            let (a, b) = (table(&doc, id), table(&read, id));
            let what = format!("{version:?} {name}");
            assert_eq!(heights(a), heights(b), "{what}");
            assert_eq!(
                a.canonical_merged_ranges(),
                b.canonical_merged_ranges(),
                "{what}"
            );
            for (row, other) in a.rows.iter().zip(&b.rows) {
                for (cell, other) in row.cells.iter().zip(&other.cells) {
                    assert_eq!(cell.text_value(), other.text_value(), "{what}");
                }
            }
            // Made again from what was read, the block is the same.
            if (version, name) == (DxfVersion::AC1015, "table.dwg") {
                // The codec saves no table styles in a DWG 2000: its block
                // stays as it is.
                let hold = undrawable(read.cad(), b);
                assert_eq!(hold, Some(TableHold::Styleless));
                assert_eq!(block_len(&doc, id), block_len(&read, id), "{what}");
                continue;
            }
            assert_eq!(undrawable(read.cad(), b), None, "{what}");
            let count = generate(read.cad(), b, &|_| None).unwrap().len();
            assert_eq!(count, block_len(&read, id), "{what}");
            assert_eq!(block_len(&doc, id), block_len(&read, id), "{what}");
        }
    }
}

#[test]
fn the_cell_styles_asked_for_are_read_back() {
    // What a version below R2010 has no way to say is left to its block.
    let every = [
        [Title, Header, Data],
        [Title, Data, Data],
        [Header, Data, Data],
        [Data; 3],
    ];
    let newer = [[Header, Title, Data], [Title; 3], [Data, Data, Header]];
    let mut wrong = Vec::new();
    for (version, asked) in [
        (DxfVersion::AC1015, &every[..]),
        (DxfVersion::AC1018, &every),
        (DxfVersion::AC1021, &every),
        (DxfVersion::AC1024, &every),
        (DxfVersion::AC1032, &every),
        (DxfVersion::AC1024, &newer),
        (DxfVersion::AC1032, &newer),
    ] {
        for row_kinds in asked {
            let mut doc = Document::new();
            doc.cad_mut().version = version;
            let id = doc
                .add_table(&TableSpec {
                    row_kinds: Some(*row_kinds),
                    ..spec(3, 2)
                })
                .unwrap();
            let dir = tempfile::tempdir().unwrap();
            for name in ["table.dwg", "table.dxf"] {
                let path = dir.path().join(name);
                doc.save(&path).unwrap();
                let read = Document::open(&path).unwrap();
                let made = table(&read, id);
                let style = crate::table_scale::style_of(read.cad(), made);
                let ids: Vec<i32> = (0..made.rows.len())
                    .map(|row| crate::table_scale::row_style_id(style, made, row))
                    .collect();
                if ids != kinds(table(&doc, id)) {
                    wrong.push(format!("{version:?} {name} {row_kinds:?}: {ids:?}"));
                }
            }
        }
    }
    assert!(wrong.is_empty(), "{wrong:#?}");
}

#[test]
fn an_old_table_whose_style_has_no_title_may_have_one() {
    let mut doc = Document::new();
    doc.cad_mut().version = DxfVersion::AC1015;
    change_style(&mut doc, |style| style.set_title_visible(false));
    let id = doc
        .add_table(&TableSpec {
            row_kinds: Some([Title, Header, Data]),
            ..spec(3, 1)
        })
        .unwrap();
    let own = |doc: &Document| table(doc, id).legacy_style_override.clone().unwrap();
    assert_eq!(own(&doc).title_suppressed, Some(false));
    let dir = tempfile::tempdir().unwrap();
    for name in ["table.dwg", "table.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let read = Document::open(&path).unwrap();
        assert_eq!(own(&read).title_suppressed, Some(false), "{name}");
        // What was read is what is saved again.
        read.save(&path).unwrap();
        let again = Document::open(&path).unwrap();
        assert_eq!(own(&again), own(&read), "{name}");
    }
}

#[test]
fn a_hatch_in_a_preview_is_what_it_draws() {
    let p = |x: f64, y: f64| Point2::new(x, y).unwrap();
    let square = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)];
    let area = |side: f64| {
        let corners = square.map(|(x, y)| (p(x * side, y * side), 0.0));
        arq_geometry::HatchArea::new(vec![corners.into()], arq_geometry::Islands::Normal).unwrap()
    };
    let lines = |apart: f64| {
        let line = arq_geometry::PatternLine::new(0.0, p(0.0, 0.5), 0.0, apart, vec![]).unwrap();
        vec![line]
    };
    let pattern = |side: f64, apart: f64| {
        let (area, lines) = (area(side), lines(apart));
        Shape::Pattern(std::sync::Arc::new(arq_geometry::HatchPattern {
            area: area.into(),
            lines,
        }))
    };
    let solid = strokes(&Shape::Fill(std::sync::Arc::new(area(1.0))));
    assert_eq!(solid.len(), 4);
    assert_eq!(solid[3], [p(0.0, 4.0), p(0.0, 0.0)]);
    let shaded = arq_geometry::HatchGradient::new(
        area(1.0).into(),
        arq_geometry::Gradient {
            figure: arq_geometry::GradientFigure::Curved,
            inverted: false,
            angle: 0.0,
            mirrored: false,
            shift: 0.0,
        },
    );
    let shaded = Shape::Gradient(std::sync::Arc::new(crate::drawing::GradientFill {
        gradient: shaded.unwrap(),
        colors: [crate::Color::Index(1), crate::Color::Index(2)],
    }));
    assert_eq!(strokes(&shaded), solid);
    // Lines at 0.5, 1.5, 2.5 and 3.5.
    let found = strokes(&pattern(1.0, 1.0));
    assert_eq!(found.len(), 4);
    assert_eq!(found[0], [p(0.0, 0.5), p(4.0, 0.5)]);
    // Too many for a picture that small, and its boundary: nothing.
    assert!(strokes(&pattern(1.0, 1e-4)).is_empty());
    let edge = arq_geometry::Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap();
    assert!(strokes(&Shape::Edge(edge.into())).is_empty());
}

/// What each cell says, or the formula it has.
fn written(doc: &Document, id: EntityId) -> Vec<Vec<String>> {
    let table = crate::table_formulas::lifted(doc.cad(), doc.table(id).unwrap()).into_owned();
    let row = |row: &acadrust::entities::TableRow| {
        let cells = row.cells.iter();
        let says = |cell| crate::table_formulas::formula_of(cell).map(str::to_owned);
        cells
            .map(|cell| says(cell).unwrap_or_else(|| cell.text_value().to_owned()))
            .collect()
    };
    table.rows.iter().map(row).collect()
}

fn full() -> TableExtras {
    TableExtras {
        look: DesignOptions::default(),
        number: Some("No.".into()),
        total: Some("Total".into()),
        sheet: None,
    }
}

#[test]
fn a_table_numbers_its_rows_and_adds_them_up() {
    let mut doc = Document::new();
    let asked = TableSpec {
        extras: full(),
        ..spec(3, 2)
    };
    let id = doc.add_table(&asked).unwrap();
    assert_eq!(
        written(&doc, id),
        [
            ["", "", ""],
            ["No.", "", ""],
            ["=SERIAL()", "", ""],
            ["=SERIAL()", "", ""],
            ["Total", "=SUM(B3:B4)", "=SUM(C3:C4)"],
        ]
    );
    let shown = |doc: &Document, row, column| doc.table_cell(id, row, column).unwrap().shown;
    assert_eq!([shown(&doc, 2, 0), shown(&doc, 3, 0)], ["1", "2"]);
    let table = doc.table(id).unwrap();
    let widths: Vec<f64> = table.columns.iter().map(|c| c.width).collect();
    assert_eq!(widths, [18.0, asked.column_width, asked.column_width]);
    assert_eq!(table.rows[4].height, table.rows[3].height);
    assert_eq!(doc.table_cell(id, 2, 0).unwrap().alignment % 3, 2);
    assert_eq!(
        doc.table(id).unwrap().field_handles.len(),
        2,
        "the sums are fields, as AutoCAD's"
    );
    doc.set_table_cells(id, &[(2, 1, "4".into()), (3, 1, "5".into())], false)
        .unwrap();
    assert_eq!(shown(&doc, 4, 1), "9");
    // As it is drawn while it is asked where.
    let lines = doc.table_preview(&asked).unwrap();
    let ends = lines.iter().flatten().map(|end| end.y());
    let foot = ends.fold(f64::INFINITY, f64::min);
    let grid = doc.table_grid(id).unwrap();
    assert!((foot - 200.0 - grid.rows[5]).abs() < 1e-9);
    let sample = doc.table_sample(&asked).unwrap();
    let (width, height) = (table_width(&doc, id), grid.rows[0] - grid.rows[5]);
    assert!((sample.width - width).abs() < 1e-9 && (sample.height - height).abs() < 1e-9);
    let says: Vec<&str> = sample.texts.iter().map(|t| t.says.as_str()).collect();
    let expected = [
        "", "No.", "", "", "1", "", "", "2", "", "", "Total", "0", "0",
    ];
    assert_eq!(says, expected);
    // A narrow one has no more than its width, and one alone is not numbered.
    let narrow = TableSpec {
        column_width: 9.0,
        ..asked.clone()
    };
    let id = doc.add_table(&narrow).unwrap();
    assert!((table_width(&doc, id) - 27.0).abs() < 1e-9);
    let one = TableSpec {
        columns: 1,
        ..asked.clone()
    };
    let id = doc.add_table(&one).unwrap();
    assert_eq!(written(&doc, id), [[""], [""], [""], [""], ["=SUM(A3:A4)"]]);
    assert!((table_width(&doc, id) - asked.column_width).abs() < 1e-9);
    // Its data rows have their lines, and only they.
    let tall = TableSpec {
        data_rows: 1,
        row_lines: 3,
        ..asked.clone()
    };
    let id = doc.add_table(&tall).unwrap();
    let rows = &doc.table(id).unwrap().rows;
    assert_eq!(rows[1].height, 9.0);
    assert!(rows[2].height > 20.0, "{}", rows[2].height);
    // In inches, a column of theirs.
    let mut inches = Document::new();
    inches.cad_mut().header.measurement = 0;
    let id = inches.add_table(&asked).unwrap();
    assert_eq!(inches.table(id).unwrap().columns[0].width, 0.7);
    // Its row counts.
    let most = TableSpec {
        columns: 1,
        data_rows: MOST_CELLS - 2,
        ..asked
    };
    assert!(doc.table_preview(&most).is_err());
}

fn table_width(doc: &Document, id: EntityId) -> f64 {
    doc.table(id).unwrap().total_width()
}

#[test]
fn a_very_big_table_is_shown_as_high_and_wide_as_it_is() {
    let mut doc = Document::new();
    let asked = TableSpec {
        extras: full(),
        ..spec(4, 600)
    };
    let id = doc.add_table(&asked).unwrap();
    let sample = doc.table_sample(&asked).unwrap();
    assert_eq!(sample.texts.len(), 0);
    let table = doc.table(id).unwrap();
    assert!((sample.width - table.total_width()).abs() < 1e-9);
    assert!((sample.height - table.total_height()).abs() < 1e-6);
}

#[test]
fn a_window_holds_the_numbers_and_the_total_too() {
    let doc = Document::new();
    let numbered = |columns: Option<usize>, data_rows: Option<usize>| TableWindow {
        columns,
        data_rows,
        extras: full(),
        ..window(200.0, 100.0)
    };
    let fits = |window: &TableWindow| {
        let spec = doc.table_in_window(window).unwrap();
        assert_eq!(spec.extras, window.extras);
        let sample = doc.table_sample(&spec).unwrap();
        (spec, sample.width, sample.height)
    };
    let (spec, width, height) = fits(&numbered(Some(5), None));
    assert!((width - 200.0).abs() < 1e-9 && height <= 100.0 + 1e-9);
    assert!((spec.column_width - 45.5).abs() < 1e-9);
    // One more would go past it.
    let more = TableSpec {
        data_rows: spec.data_rows + 1,
        ..spec.clone()
    };
    assert!(doc.table_sample(&more).unwrap().height > 100.0);
    let plain = TableWindow {
        extras: TableExtras::default(),
        ..numbered(Some(5), None)
    };
    assert_eq!(fits(&plain).0.data_rows, spec.data_rows + 1);
    // So narrow that all are alike.
    let (spec, width, _) = fits(&numbered(Some(20), Some(2)));
    assert!((width - 200.0).abs() < 1e-9 && (spec.column_width - 10.0).abs() < 1e-9);
    // As many as fit beside the numbers, and as high as they fit.
    let given = TableWindow {
        column_width: 45.0,
        ..numbered(None, Some(2))
    };
    let (spec, width, height) = fits(&given);
    assert_eq!((spec.columns, width), (5, 198.0));
    assert!(spec.row_lines > 1 && height <= 100.0 + 1e-9);
    let given = TableWindow {
        column_width: 190.0,
        ..given
    };
    assert_eq!(fits(&given).0.columns, 1);
    // Narrower than the numbers would be, or only one.
    let given = TableWindow {
        column_width: 9.0,
        ..given
    };
    assert_eq!(fits(&given).0.columns, 22);
    assert_eq!(fits(&numbered(Some(1), None)).1, 200.0);
}
