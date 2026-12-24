use std::path::Path;

use acadrust::entities::table::TableBreakRange;

use super::*;
use crate::Document;
use crate::tables::drawn_block;

fn round(v: f64) -> f64 {
    (v * 1e4).round() / 1e4 + 0.0
}

/// A block's texts: what each says, where, how high and wide, how it is
/// attached, its style and its color.
fn texts(parts: &[EntityType]) -> Vec<String> {
    let mut texts: Vec<String> = parts
        .iter()
        .filter_map(|part| match part {
            EntityType::MText(m) => Some(format!(
                "{} at {} {} h {} w {} {:?} {} {:?}",
                m.value,
                round(m.insertion_point.x),
                round(m.insertion_point.y),
                round(m.height),
                round(m.rectangle_width),
                m.attachment_point,
                m.style.to_uppercase(),
                m.common.color,
            )),
            _ => None,
        })
        .collect();
    texts.sort();
    texts
}

/// A block's lines cut at every row and column of `table`, so that a grid
/// line drawn whole and one drawn side by side compare the same.
fn grid(parts: &[EntityType], table: &Table) -> Vec<String> {
    let sums = |sizes: Vec<f64>| {
        let mut at = vec![0.0];
        sizes.iter().for_each(|s| at.push(at[at.len() - 1] + s));
        at
    };
    let xs = sums(table.columns.iter().map(|c| c.width).collect());
    let ys = sums(table.rows.iter().map(|r| -r.height).collect());
    let mut cut = Vec::new();
    for part in parts {
        let EntityType::Line(l) = part else {
            continue;
        };
        let level = (l.start.y - l.end.y).abs() < 1e-9;
        let (stops, a, b, fixed) = if level {
            (&xs, l.start.x, l.end.x, l.start.y)
        } else {
            (&ys, l.start.y, l.end.y, l.start.x)
        };
        let (low, high) = (a.min(b), a.max(b));
        let mut inside: Vec<f64> = stops
            .iter()
            .copied()
            .filter(|s| (low - 1e-6..=high + 1e-6).contains(s))
            .collect();
        inside.sort_by(f64::total_cmp);
        for pair in inside.windows(2) {
            cut.push(format!(
                "{level} {} from {} to {} {:?} {:?}",
                round(fixed),
                round(pair[0]),
                round(pair[1]),
                l.common.color,
                l.common.line_weight,
            ));
        }
    }
    cut.sort();
    cut.dedup();
    cut
}

/// Ours against the block each table of `doc` was stored with: how many are
/// the same, how each other one differs, and why ours leaves some alone.
#[derive(Debug, Default, PartialEq)]
struct Compared {
    same: usize,
    differ: Vec<String>,
    left: Vec<&'static str>,
}

fn compare(doc: &Document) -> Compared {
    let cad = doc.cad();
    let mut all = Compared::default();
    for e in cad.entities() {
        let EntityType::Table(table) = e else {
            continue;
        };
        let Some(record) = drawn_block(cad, table) else {
            continue;
        };
        if let Some(why) = undrawable(cad, table) {
            all.left.push(why.why());
            continue;
        }
        let stored: Vec<EntityType> = cad.entities_in_block(&record.name).cloned().collect();
        let ours = generate(cad, table, &|_| None).unwrap();
        assert!(ours.iter().all(|p| p.common().layer == table.common.layer));
        let mut lines = Vec::new();
        for (a, b) in [
            (texts(&ours), texts(&stored)),
            (grid(&ours, table), grid(&stored, table)),
        ] {
            lines.extend(
                a.iter()
                    .filter(|x| !b.contains(x))
                    .map(|x| format!("  ours   {x}")),
            );
            lines.extend(
                b.iter()
                    .filter(|x| !a.contains(x))
                    .map(|x| format!("  stored {x}")),
            );
        }
        if lines.is_empty() {
            all.same += 1;
        } else {
            all.differ
                .push(format!("{}\n{}", record.name, lines.join("\n")));
        }
    }
    all
}

/// A table of 2 columns, 40 and 20 wide, and `rows` rows, all 9 high, in a
/// new drawing's metric Standard style, all of them data.
fn plain(rows: usize) -> (Document, Table) {
    let doc = Document::new();
    let mut table = Table::new(Vector3::new(500.0, 700.0, 0.0), rows, 2);
    table.table_style_handle = doc.cad().objects.iter().find_map(|(h, object)| {
        matches!(object, acadrust::objects::ObjectType::TableStyle(_)).then_some(*h)
    });
    (table.columns[0].width, table.columns[1].width) = (40.0, 20.0);
    for row in &mut table.rows {
        (row.height, row.style_id) = (9.0, 3);
    }
    (doc, table)
}

fn made(doc: &Document, table: &Table) -> Vec<EntityType> {
    generate(doc.cad(), table, &|_| None).unwrap()
}

fn cell_style(change: impl FnOnce(&mut CellStyle)) -> CellStyle {
    let mut style = CellStyle::new();
    change(&mut style);
    style
}

/// The lines as `x0 y0 x1 y1`, with their color and weight.
fn lines(parts: &[EntityType]) -> Vec<([f64; 4], Color, LineWeight)> {
    parts
        .iter()
        .filter_map(|part| match part {
            EntityType::Line(l) => Some((
                [l.start.x, l.start.y, l.end.x, l.end.y].map(round),
                l.common.color,
                l.common.line_weight,
            )),
            _ => None,
        })
        .collect()
}

fn ends(parts: &[EntityType]) -> Vec<[f64; 4]> {
    lines(parts).into_iter().map(|(ends, ..)| ends).collect()
}

fn mtexts(parts: &[EntityType]) -> Vec<&acadrust::entities::MText> {
    parts
        .iter()
        .filter_map(|part| match part {
            EntityType::MText(m) => Some(&**m),
            _ => None,
        })
        .collect()
}

#[test]
fn a_plain_grid_is_drawn_by_whole_lines_from_the_insertion_point() {
    let (doc, table) = plain(2);
    let parts = made(&doc, &table);
    assert_eq!(
        ends(&parts),
        [
            [0.0, 0.0, 60.0, 0.0],
            [0.0, -9.0, 60.0, -9.0],
            [0.0, -18.0, 60.0, -18.0],
            [0.0, 0.0, 0.0, -18.0],
            [40.0, 0.0, 40.0, -18.0],
            [60.0, 0.0, 60.0, -18.0],
        ]
    );
    for (_, color, weight) in lines(&parts) {
        assert_eq!((color, weight), (Color::ByBlock, LineWeight::ByBlock));
    }
    assert_eq!(parts.len(), 6, "an empty cell draws no text");
}

#[test]
fn a_text_is_attached_where_its_alignment_says_within_the_margins() {
    let (doc, mut table) = plain(1);
    table.rows[0].cells[1].set_text("Oak");
    // Cell from 40 to 60, from 0 down to -9, margins of 1.5.
    for (alignment, x, y) in [
        (1, 41.5, -1.5),
        (2, 50.0, -1.5),
        (3, 58.5, -1.5),
        (4, 41.5, -4.5),
        (5, 50.0, -4.5),
        (6, 58.5, -4.5),
        (7, 41.5, -7.5),
        (8, 50.0, -7.5),
        (9, 58.5, -7.5),
    ] {
        table.rows[0].cells[1].style = Some(cell_style(|s| {
            s.property_flags = P::ALIGNMENT;
            s.alignment = alignment;
        }));
        let parts = made(&doc, &table);
        let text = mtexts(&parts)[0];
        let at = text.insertion_point;
        assert_eq!((round(at.x), round(at.y)), (x, y), "{alignment}");
        assert_eq!(text.attachment_point as i32, alignment);
        assert_eq!((text.height, text.rectangle_width), (4.5, 17.0));
        assert_eq!(text.value, "Oak");
    }
}

#[test]
fn a_value_is_the_cell_s_then_the_row_s_the_column_s_and_the_table_s() {
    let (doc, mut table) = plain(1);
    table.rows[0].cells[0].set_text("Oak");
    let high = |height: f64| {
        Some(cell_style(|s| {
            s.property_flags = P::TEXT_HEIGHT;
            s.text_height = height;
        }))
    };
    let height = |table: &Table| mtexts(&made(&doc, table))[0].height;
    assert_eq!(height(&table), 4.5, "the table style's");
    table.base_style = high(1.0);
    assert_eq!(height(&table), 1.0);
    table.columns[0].style = high(2.0);
    assert_eq!(height(&table), 2.0);
    table.rows[0].style = high(3.0);
    assert_eq!(height(&table), 3.0);
    table.rows[0].cells[0].style = high(5.0);
    assert_eq!(height(&table), 5.0);
    // What a level does not set is left to the next.
    table.rows[0].cells[0].style = Some(CellStyle::new());
    assert_eq!(height(&table), 3.0);
}

#[test]
fn a_text_has_the_color_its_cell_gives_it() {
    let (doc, mut table) = plain(1);
    table.rows[0].cells[0].set_text("Oak");
    assert_eq!(mtexts(&made(&doc, &table))[0].common.color, Color::ByBlock);
    table.rows[0].cells[0].style = Some(cell_style(|s| {
        s.property_flags = P::CONTENT_COLOR;
        s.content_color = Color::Index(5);
    }));
    assert_eq!(mtexts(&made(&doc, &table))[0].common.color, Color::Index(5));
}

#[test]
fn a_merged_range_has_one_text_and_no_lines_inside() {
    let (doc, mut table) = plain(2);
    table.merge_cells(acadrust::entities::table::CellRange::new(0, 0, 0, 1));
    table.rows[0].cells[0].set_text("Doors");
    table.rows[0].cells[1].set_text("hidden");
    let parts = made(&doc, &table);
    let texts = mtexts(&parts);
    assert_eq!(texts.len(), 1);
    assert_eq!(
        (texts[0].insertion_point.x, texts[0].rectangle_width),
        (30.0, 57.0)
    );
    let ends = ends(&parts);
    assert!(ends.contains(&[40.0, -9.0, 40.0, -18.0]), "{ends:?}");
    assert!(
        !ends.iter().any(|e| e[0] == 40.0 && e[1] > -9.0),
        "{ends:?}"
    );
}

fn red_right(edge: E, border: CellBorder) -> CellStyle {
    cell_style(|s| {
        s.applied_border_edges = edge;
        s.right_border = border;
    })
}

#[test]
fn a_border_given_by_a_cell_is_drawn_apart_and_wins_over_its_neighbor_s_style() {
    let (doc, mut table) = plain(3);
    let mut border = CellBorder::with_color(Color::Index(1));
    border.line_weight = LineWeight::Value(50);
    border.override_flags |= B::LINE_WEIGHT;
    table.rows[1].cells[0].style = Some(red_right(E::RIGHT, border));
    let lines = lines(&made(&doc, &table));
    let middle: Vec<_> = lines
        .iter()
        .filter(|(e, ..)| e[0] == 40.0 && e[2] == 40.0)
        .collect();
    let by_block = (Color::ByBlock, LineWeight::ByBlock);
    assert_eq!(
        middle,
        [
            &([40.0, 0.0, 40.0, -9.0], by_block.0, by_block.1),
            &(
                [40.0, -9.0, 40.0, -18.0],
                Color::Index(1),
                LineWeight::Value(50)
            ),
            &([40.0, -18.0, 40.0, -27.0], by_block.0, by_block.1),
        ]
    );
}

#[test]
fn a_hidden_border_is_not_drawn_and_a_double_one_is_two_lines() {
    let (doc, mut table) = plain(1);
    let mut hidden = CellBorder::invisible();
    hidden.override_flags = B::INVISIBILITY;
    table.rows[0].cells[1].style = Some(red_right(E::RIGHT, hidden));
    let ends_of = |table: &Table| ends(&made(&doc, table));
    assert!(!ends_of(&table).contains(&[60.0, 0.0, 60.0, -9.0]));

    let mut double = CellBorder::new();
    double.border_type = BorderType::Double;
    double.double_spacing = 2.0;
    double.override_flags = B::BORDER_TYPE | B::DOUBLE_LINE_SPACING;
    table.rows[0].cells[1].style = Some(red_right(E::RIGHT, double));
    let ends = ends_of(&table);
    assert!(ends.contains(&[61.0, 0.0, 61.0, -9.0]), "{ends:?}");
    assert!(ends.contains(&[59.0, 0.0, 59.0, -9.0]), "{ends:?}");
}

#[test]
fn a_filled_cell_is_a_solid_under_the_rest() {
    let (doc, mut table) = plain(1);
    table.rows[0].cells[0].set_text("Oak");
    table.rows[0].cells[0].style = Some(cell_style(|s| {
        s.property_flags = P::BACKGROUND_COLOR;
        s.fill_enabled = true;
        s.background_color = Color::Index(3);
    }));
    let parts = made(&doc, &table);
    let EntityType::Solid(solid) = &parts[0] else {
        panic!("the fill goes first");
    };
    assert_eq!(solid.common.color, Color::Index(3));
    let corner = |v: Vector3| (v.x, v.y);
    assert_eq!(corner(solid.first_corner), (0.0, 0.0));
    assert_eq!(corner(solid.second_corner), (40.0, 0.0));
    assert_eq!(corner(solid.third_corner), (0.0, -9.0));
    assert_eq!(corner(solid.fourth_corner), (40.0, -9.0));
    assert!(matches!(parts[1], EntityType::MText(_)));
}

#[test]
fn a_style_whose_rows_go_up_draws_them_up() {
    let (mut doc, mut table) = plain(2);
    for object in doc.cad_mut().objects.values_mut() {
        if let acadrust::objects::ObjectType::TableStyle(style) = object {
            style.flow_direction = TableFlowDirection::Up;
        }
    }
    table.rows[1].height = 20.0;
    table.rows[1].cells[0].set_text("top");
    let parts = made(&doc, &table);
    assert!(ends(&parts).contains(&[0.0, 29.0, 60.0, 29.0]));
    // Top aligned, below its own top line.
    assert_eq!(mtexts(&parts)[0].insertion_point.y, 27.5);
}

#[test]
fn rows_grow_to_their_texts_and_never_shrink() {
    let (doc, mut table) = plain(3);
    table.rows[0].height = 30.0;
    table.rows[1].cells[0].set_text("one\\Ptwo\\Pthree");
    table.rows[2].cells[1].set_text("wider than its column by far, so it wraps");
    fit_rows(doc.cad(), &mut table);
    let rows: Vec<f64> = table.rows.iter().map(|r| round(r.height)).collect();
    assert_eq!(rows[0], 30.0);
    // 4.5 high: 6 for the first line, 7.5 for each other, and the margins.
    assert_eq!(rows[1], 6.0 + 2.0 * 7.5 + 3.0);
    assert!(rows[2] > 9.0 && (rows[2] - 9.0) % 7.5 == 0.0, "{rows:?}");
}

#[test]
fn a_text_over_merged_rows_raises_the_last_one() {
    let (doc, mut table) = plain(2);
    table.merge_cells(acadrust::entities::table::CellRange::new(0, 0, 1, 0));
    table.rows[0].cells[0].set_text("one\\Ptwo\\Pthree");
    fit_rows(doc.cad(), &mut table);
    let rows: Vec<f64> = table.rows.iter().map(|r| r.height).collect();
    assert_eq!(rows, [9.0, 15.0]);
}

#[test]
fn what_ours_does_not_draw_yet_is_left_alone() {
    type Change = fn(&mut Table);
    let changes: [(Change, &str); 8] = [
        (|t| t.rows.clear(), "it has no cells"),
        (
            |t| {
                t.rows[0].cells.pop();
            },
            "its rows have different numbers of cells",
        ),
        (
            |t| {
                t.break_ranges = vec![
                    TableBreakRange {
                        position: Vector3::ZERO,
                        start_row: 0,
                        end_row: 0,
                    };
                    2
                ];
            },
            "it is broken into parts",
        ),
        (
            |t| t.table_style_handle = Some(Handle::new(0xFFFF)),
            "its table style is not in the drawing",
        ),
        (
            |t| t.rows[0].cells[0].data_link_handle = Some(Handle::new(9)),
            "it is linked to other data",
        ),
        (
            |t| t.rows[0].cells[0].contents = vec![CellContent::text("a"), CellContent::text("b")],
            "a cell holds more than one thing",
        ),
        (
            |t| t.rows[0].cells[0].contents = vec![CellContent::block(Handle::NULL)],
            "a cell holds a block with attributes",
        ),
        (
            |t| t.rows[0].cells[0].rotation = 1.0,
            "a cell's text is turned, not by quarters",
        ),
    ];
    for (change, why) in changes {
        let (doc, mut table) = plain(2);
        assert_eq!(undrawable(doc.cad(), &table), None);
        change(&mut table);
        assert_eq!(undrawable(doc.cad(), &table).map(TableHold::why), Some(why));
        assert!(generate(doc.cad(), &table, &|_| None).is_none(), "{why}");
    }
    let (doc, mut table) = plain(1);
    table.rows[0].cells[0].set_text("");
    table.rows[0].cells[0].contents[0].field_handle = Some(Handle::new(9));
    assert_eq!(undrawable(doc.cad(), &table), Some(TableHold::Field));
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn ours_is_the_block_a_sample_was_stored_with() {
    let samples = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../target/corpus/libredwg");
    for name in ["example_2000.dwg", "example_2007.dwg", "example_2013.dwg"] {
        let doc = Document::open(samples.join(name)).unwrap();
        let one = Compared {
            same: 1,
            ..Compared::default()
        };
        assert_eq!(compare(&doc), one, "{name}");
    }
}

/// The same with the tables of any drawings, their differences told rather
/// than refused, for a program may keep a block older than its table:
/// `ARQ_TABLES` holds their paths, separated by `|`. They are read where
/// they are.
#[test]
#[ignore = "needs ARQ_TABLES"]
fn ours_against_the_blocks_of_local_drawings() {
    let paths = std::env::var("ARQ_TABLES").expect("ARQ_TABLES");
    let mut compared = 0;
    for path in paths.split('|') {
        let all = compare(&Document::open(path).unwrap());
        eprintln!("{path}: {} the same, left alone {:?}", all.same, all.left);
        all.differ.iter().for_each(|table| eprintln!("{table}"));
        compared += all.same + all.differ.len();
    }
    assert!(compared > 0, "no table was compared");
}
