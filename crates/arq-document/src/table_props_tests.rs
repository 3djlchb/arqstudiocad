use super::*;
use crate::table_block::quarters;
use acadrust::EntityType;
use acadrust::entities::AttachmentPoint;

use crate::table_edit::tests::{
    change, drawing, edit, fails, heights, read_back, says, table, write,
};
use crate::table_edit::{CellSide, MergeHow};
use crate::table_format::CellFormat;
use crate::{GripKind, TableHold};

const A3: CellBox = [2, 0, 2, 0];

fn format(doc: &mut Document, id: EntityId, cells: CellBox, format: CellFormat) {
    edit(doc, id, TableEdit::Format(cells, format));
}

fn look(doc: &Document, id: EntityId, cells: CellBox) -> CellsLook {
    doc.table_cells_look(id, cells).unwrap()
}

fn widths(doc: &Document, id: EntityId) -> Vec<f64> {
    table(doc, id).columns.iter().map(|c| c.width).collect()
}

fn near(a: &[f64], b: &[f64]) {
    let same = a.len() == b.len() && a.iter().zip(b).all(|(a, b)| (a - b).abs() < 1e-9);
    assert!(same, "{a:?} is not {b:?}");
}

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// Where the grips of the table are, but its insertion point.
fn grips(doc: &Document, id: EntityId) -> Vec<(f64, f64)> {
    let all = doc.grips(&[id]);
    assert_eq!(
        (all[0].kind, all[0].vertex_index),
        (GripKind::Insertion, None)
    );
    for (index, grip) in all[1..].iter().enumerate() {
        assert_eq!(
            (grip.kind, grip.vertex_index),
            (GripKind::Table, Some(index))
        );
    }
    let at = |g: &crate::Grip| (g.point.x(), g.point.y());
    all[1..].iter().map(at).collect()
}

/// The text the cell at `row` and `column` draws.
fn drawn(doc: &Document, id: EntityId, text: &str) -> acadrust::MText {
    let parts = crate::table_block::generate(doc.cad(), table(doc, id), &|_| None).unwrap();
    let is = |part: EntityType| match part {
        EntityType::MText(t) if t.value == text => Some(*t),
        _ => None,
    };
    parts.into_iter().find_map(is).unwrap()
}

#[test]
fn a_table_has_grips_at_the_ends_of_its_columns_and_rows_and_at_its_corner() {
    let (doc, id) = drawing();
    // At (100, 200), three columns of 50, rows of 11, 9, 9 and 9.
    let columns = [(150.0, 200.0), (200.0, 200.0), (250.0, 200.0)];
    let rows = [
        (100.0, 189.0),
        (100.0, 180.0),
        (100.0, 171.0),
        (100.0, 162.0),
    ];
    let corner = [(250.0, 162.0)];
    assert_eq!(grips(&doc, id), [&columns[..], &rows, &corner].concat());
}

#[test]
fn a_grip_changes_its_column_its_row_or_all_the_table() {
    let (mut doc, id) = drawing();
    // Only how far along the row counts.
    assert!(doc.set_table_grip(id, 1, p(230.0, 500.0)).unwrap());
    near(&widths(&doc, id), &[50.0, 80.0, 50.0]);
    assert!(doc.set_table_grip(id, 5, p(0.0, 160.0)).unwrap());
    near(&heights(&doc, id), &[11.0, 9.0, 20.0, 9.0]);
    // One that nobody gave a height stays as high as its text.
    assert!(!doc.set_table_grip(id, 6, p(0.0, 159.0)).unwrap());
    // Twice as wide and as high.
    assert!(doc.set_table_grip(id, 7, p(460.0, 102.0)).unwrap());
    near(&widths(&doc, id), &[100.0, 160.0, 100.0]);
    near(&heights(&doc, id), &[22.0, 18.0, 40.0, 18.0]);
    // Past the other edge, or not there.
    for (index, at) in [(1, p(199.0, 0.0)), (3, p(0.0, 200.0)), (7, p(90.0, 90.0))] {
        let why = doc.set_table_grip(id, index, at).unwrap_err().to_string();
        assert!(why.contains("have a size"), "{why}");
        assert!(doc.table_grip_lines(id, index, at).is_err());
    }
    let why = doc.set_table_grip(id, 8, p(0.0, 0.0)).unwrap_err();
    assert!(why.to_string().contains("no such grip"));
}

#[test]
fn a_grip_follows_a_table_that_is_turned_or_goes_up() {
    let (mut doc, id) = drawing();
    let quarter = std::f64::consts::FRAC_PI_2;
    let turn = arq_geometry::Transform2::rotation(p(100.0, 200.0), quarter).unwrap();
    doc.transform_entity(id, turn).unwrap();
    let all = grips(&doc, id);
    assert!((all[0].0 - 100.0).abs() < 1e-9 && (all[0].1 - 250.0).abs() < 1e-9);
    doc.set_table_grip(id, 0, p(0.0, 270.0)).unwrap();
    near(&widths(&doc, id), &[70.0, 50.0, 50.0]);

    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        let own = t.legacy_style_override.get_or_insert_default();
        own.flow_direction = Some(1);
    });
    assert_eq!(grips(&doc, id)[3], (100.0, 211.0));
    doc.set_table_grip(id, 3, p(0.0, 230.0)).unwrap();
    near(&heights(&doc, id), &[30.0, 9.0, 9.0, 9.0]);
}

#[test]
fn a_grip_s_preview_is_the_table_s_lines_where_it_leaves_them() {
    let (doc, id) = drawing();
    let lines = |index: usize, at: Point2| -> Vec<[f64; 4]> {
        let lines = doc.table_grip_lines(id, index, at).unwrap();
        let flat = |[a, b]: &[Point2; 2]| [a.x(), a.y(), b.x(), b.y()];
        lines.iter().map(flat).collect()
    };
    let wider = lines(0, p(170.0, 0.0));
    assert_eq!(wider.len(), 4 + 5);
    assert_eq!(wider[1], [170.0, 200.0, 170.0, 162.0]);
    assert_eq!(wider[3], [270.0, 200.0, 270.0, 162.0]);
    assert_eq!(wider[8], [100.0, 162.0, 270.0, 162.0]);
    let whole = lines(7, p(400.0, 124.0));
    assert_eq!(whole[1], [200.0, 200.0, 200.0, 124.0]);
    assert_eq!(whole[5], [100.0, 178.0, 400.0, 178.0]);
}

#[test]
fn a_table_ours_does_not_draw_has_only_its_insertion_point() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| t.rows[2].cells[0].rotation = 0.5);
    assert_eq!(doc.table_grid(id).unwrap().hold, Some(TableHold::Turned));
    assert!(grips(&doc, id).is_empty());
}

#[test]
fn a_table_is_made_so_wide_and_so_high() {
    let (mut doc, id) = drawing();
    let whole = |width, height| TableEdit::Whole { width, height };
    edit(&mut doc, id, whole(Some(300.0), None));
    near(&widths(&doc, id), &[100.0; 3]);
    near(&heights(&doc, id), &[11.0, 9.0, 9.0, 9.0]);
    edit(&mut doc, id, whole(None, Some(76.0)));
    near(&heights(&doc, id), &[22.0, 18.0, 18.0, 18.0]);
    // As low as its texts let it be.
    edit(&mut doc, id, whole(None, Some(1.0)));
    near(&heights(&doc, id), &[11.0, 9.0, 9.0, 9.0]);
    for bad in [0.0, -1.0, f64::NAN] {
        assert!(fails(&mut doc, id, whole(Some(bad), None)).contains("have a size"));
    }
}

#[test]
fn a_table_takes_another_table_style() {
    let (mut doc, id) = drawing();
    let mut other = style_of(doc.cad(), table(&doc, id)).unwrap().clone();
    let handle = doc.cad_mut().allocate_handle();
    (other.handle, other.name) = (handle, "Large".to_owned());
    other.data_row_style.text_height = 9.0;
    for (_, named) in &mut other.modern_overrides {
        if named.id == 3 {
            named.cell_style.content_format.text_height = 9.0;
        }
    }
    let object = acadrust::objects::ObjectType::TableStyle(Box::new(other));
    doc.cad_mut().objects.insert(handle, object);
    assert_eq!(doc.table_style_of(id).unwrap().as_deref(), Some("Standard"));
    format(&mut doc, id, A3, CellFormat::Height(3.0));
    assert!(edit(&mut doc, id, TableEdit::Style("large".to_owned())));
    assert_eq!(doc.table_style_of(id).unwrap().as_deref(), Some("Large"));
    assert_eq!(look(&doc, id, [3, 0, 3, 2]).height, Some(9.0));
    // What is a cell's own stays, and the rows are as high as they need.
    assert_eq!(look(&doc, id, A3).height, Some(3.0));
    near(&heights(&doc, id), &[11.0, 9.0, 15.0, 15.0]);
    assert!(!edit(&mut doc, id, TableEdit::Style("Large".to_owned())));
    let missing = doc.edit_table(id, &TableEdit::Style("none".to_owned()));
    assert!(matches!(missing, Err(DocumentError::TableStyleNotFound(_))));
}

/// A cell with every property Properties gives.
fn dressed() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    doc.create_text_style("Notes", None).unwrap();
    for how in [
        CellFormat::TextStyle(Some("notes".to_owned())),
        CellFormat::Turn(1),
        CellFormat::Margins {
            across: Some(4.0),
            up: Some(2.5),
        },
        CellFormat::Kind(2),
        CellFormat::Locks(CellLocks {
            content: true,
            format: true,
        }),
    ] {
        format(&mut doc, id, A3, how);
    }
    (doc, id)
}

#[test]
fn a_cell_keeps_what_properties_gives_it() {
    let (doc, id) = dressed();
    let now = look(&doc, id, A3);
    assert_eq!(now.text_style.as_deref(), Some("Notes"));
    assert_eq!((now.turn, now.kind), (Some(1), Some(2)));
    assert_eq!((now.across, now.up), (Some(4.0), Some(2.5)));
    let both = CellLocks {
        content: true,
        format: true,
    };
    assert_eq!(now.locks, Some(both));
    read_back(dressed, |doc, id, how| {
        let read = look(doc, id, A3);
        // Older versions have no place for the rest: DWG until 2007, DXF
        // until 2004. No DXF keeps the margins: the codec does not read them
        // from where they are.
        let (version, kind) = how.split_once(" table.").unwrap();
        let old = match kind {
            "dwg" => version <= "AC1021",
            _ => version <= "AC1018",
        };
        if !old {
            assert_eq!((read.locks, read.kind), (now.locks, now.kind), "{how}");
        }
        if !old && kind == "dwg" {
            assert_eq!(read, now, "{how}");
        }
    });
}

#[test]
fn cells_that_differ_have_no_common_value() {
    let (mut doc, id) = drawing();
    let all = [2, 0, 3, 2];
    let plain = look(&doc, id, all);
    assert_eq!((plain.kind, plain.turn), (Some(0), Some(0)));
    assert_eq!((plain.fill, plain.tied), (Some(None), false));
    assert_eq!((plain.across, plain.up), (Some(1.5), Some(1.5)));
    assert_eq!(plain.text_style.as_deref(), Some("Standard"));
    format(&mut doc, id, A3, CellFormat::Turn(2));
    format(&mut doc, id, A3, CellFormat::Height(3.0));
    let now = look(&doc, id, all);
    assert_eq!((now.turn, now.height), (None, None));
    assert_eq!(now.color, plain.color);
    // A merged range speaks by its first; the title is not of a column.
    edit(&mut doc, id, TableEdit::Merge([2, 0, 2, 1], MergeHow::All));
    assert_eq!(look(&doc, id, [2, 0, 2, 1]).turn, Some(2));
    assert_eq!(look(&doc, id, [0, 2, 3, 2]).turn, Some(0));
    // One that begins out of the box does not speak for it.
    assert_eq!(look(&doc, id, [2, 1, 3, 1]).turn, Some(0));
    edit(&mut doc, id, TableEdit::Unmerge([2, 0, 2, 1]));
    edit(&mut doc, id, TableEdit::Merge([2, 1, 2, 2], MergeHow::All));
    format(&mut doc, id, [2, 1, 2, 2], CellFormat::Turn(1));
    assert_eq!(look(&doc, id, [2, 1, 3, 1]).turn, Some(0), "it goes out");
    assert_eq!(look(&doc, id, [2, 1, 3, 2]).turn, None);
    assert!(doc.table_cells_look(id, [0, 0, 4, 0]).is_err());
}

#[test]
fn a_block_in_a_cell_is_not_turned() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |table| {
        let cell = &mut table.rows[2].cells[0];
        cell.contents = vec![acadrust::entities::CellContent::block(Handle::new(0x1f))];
        cell.cell_type = acadrust::entities::CellType::Block;
    });
    format(&mut doc, id, [2, 0, 2, 1], CellFormat::Turn(1));
    let turns = [0, 1].map(|c| quarters(&table(&doc, id).rows[2].cells[c]));
    assert_eq!(turns, [Some(0), Some(1)]);
    assert_eq!(look(&doc, id, [2, 0, 2, 1]).turn, Some(1), "the text's");
}

#[test]
fn margins_are_given_one_way_and_the_others_stay() {
    let (mut doc, id) = drawing();
    let margins = |across, up| CellFormat::Margins { across, up };
    format(&mut doc, id, A3, margins(None, Some(4.0)));
    let now = look(&doc, id, A3);
    assert_eq!((now.across, now.up), (Some(1.5), Some(4.0)));
    near(&heights(&doc, id), &[11.0, 9.0, 14.0, 9.0]);
    format(&mut doc, id, A3, margins(Some(0.0), None));
    let now = look(&doc, id, A3);
    assert_eq!((now.across, now.up), (Some(0.0), Some(4.0)));
    let bad = TableEdit::Format(A3, margins(Some(-1.0), None));
    assert!(fails(&mut doc, id, bad).contains("no cell can have"));
    // They are written all together: the others, as they were seen.
    let (doc, id) = drawing();
    let cell = |doc: &Document| table(doc, id).rows[2].cells[0].clone();
    let mut doc = doc;
    format(&mut doc, id, A3, margins(Some(4.0), None));
    let own = cell(&doc).style.unwrap();
    assert_eq!((own.margin_left, own.margin_right), (4.0, 4.0));
    assert_eq!((own.margin_top, own.margin_bottom), (1.5, 1.5));
}

#[test]
fn a_turned_text_goes_where_its_cell_says_and_its_row_grows_to_it() {
    use AttachmentPoint as A;
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "a long line of text");
    let flat = heights(&doc, id)[2];
    format(&mut doc, id, A3, CellFormat::Turn(1));
    let tall = heights(&doc, id)[2];
    assert!(tall > 3.0 * flat, "{tall}");
    let to = |across, up| TableEdit::Align {
        cells: A3,
        across: Some(across),
        up: Some(up),
    };
    edit(&mut doc, id, to(CellSide::Start, CellSide::Start));
    // At the top left of the cell is what it ends by, on its upper side.
    let corners = [
        (1, A::TopRight),
        (2, A::BottomRight),
        (3, A::BottomLeft),
        (0, A::TopLeft),
    ];
    for (turn, corner) in corners {
        format(&mut doc, id, A3, CellFormat::Turn(turn));
        let text = drawn(&doc, id, "a long line of text");
        assert_eq!(text.attachment_point, corner, "{turn}");
        let angle = f64::from(turn) * std::f64::consts::FRAC_PI_2;
        assert!((text.rotation - angle).abs() < 1e-12);
        assert_eq!(
            (text.insertion_point.x, text.insertion_point.y),
            (1.5, -21.5)
        );
        assert_eq!(text.rectangle_width == 0.0, turn % 2 == 1);
        assert_eq!(heights(&doc, id)[2] > flat, turn % 2 == 1, "{turn}");
    }
    // Along the other side of the cell.
    edit(&mut doc, id, to(CellSide::End, CellSide::Start));
    format(&mut doc, id, A3, CellFormat::Turn(1));
    assert_eq!(
        drawn(&doc, id, "a long line of text").attachment_point,
        A::BottomRight
    );
    // A column is made as wide as the turned text is high.
    edit(
        &mut doc,
        id,
        TableEdit::Fit {
            cells: [2, 0, 2, 0],
            columns: true,
            rows: false,
        },
    );
    write(&mut doc, id, 1, 0, "");
    write(&mut doc, id, 3, 0, "");
    edit(
        &mut doc,
        id,
        TableEdit::Fit {
            cells: [2, 0, 2, 0],
            columns: true,
            rows: false,
        },
    );
    assert!(widths(&doc, id)[0] < 12.0);
    // Clear Formats sets it straight.
    format(&mut doc, id, A3, CellFormat::Clear);
    assert_eq!(look(&doc, id, A3).turn, Some(0));
    assert_eq!(drawn(&doc, id, "a long line of text").rotation, 0.0);
    assert!(fails(&mut doc, id, TableEdit::Format(A3, CellFormat::Turn(4))).contains("no cell"));
}

#[test]
fn a_cell_takes_a_cell_style_of_its_table_style() {
    let (mut doc, id) = drawing();
    let names: Vec<String> = doc
        .table_cell_kinds(id)
        .unwrap()
        .into_iter()
        .map(|(id, name)| format!("{id} {name}"))
        .collect();
    assert_eq!(names, ["1 _TITLE", "2 _HEADER", "3 _DATA"]);
    let title = look(&doc, id, [0, 0, 0, 2]).height;
    format(&mut doc, id, A3, CellFormat::Kind(1));
    assert_eq!(look(&doc, id, A3).height, title);
    format(&mut doc, id, A3, CellFormat::Kind(0));
    assert_ne!(look(&doc, id, A3).height, title);
    let none = TableEdit::Format(A3, CellFormat::Kind(7));
    assert!(fails(&mut doc, id, none).contains("no such cell style"));
    let none = TableEdit::Format(A3, CellFormat::TextStyle(Some("none".to_owned())));
    assert!(fails(&mut doc, id, none).contains("no text style"));
}

#[test]
fn what_is_locked_in_a_cell_does_not_change() {
    let (mut doc, id) = drawing();
    let locks = |content, format| CellFormat::Locks(CellLocks { content, format });
    format(&mut doc, id, A3, locks(true, false));
    let texts = [(2, 0, "x".to_owned())];
    assert!(doc.set_table_cells(id, &texts, false).is_err());
    format(&mut doc, id, A3, CellFormat::Turn(2));

    format(&mut doc, id, A3, locks(false, true));
    write(&mut doc, id, 2, 0, "x");
    let row = [2, 0, 2, 2];
    let clip = Box::new(doc.copy_table_cells(id, [3, 0, 3, 0]).unwrap());
    for refused in [
        TableEdit::Format(row, CellFormat::Turn(0)),
        TableEdit::Align {
            cells: row,
            across: Some(CellSide::End),
            up: None,
        },
        TableEdit::Paint(row, clip.clone()),
        TableEdit::Paste(A3, clip),
        TableEdit::Fill([3, 0, 3, 0], A3),
    ] {
        let why = fails(&mut doc, id, refused);
        assert!(why.contains("format of a cell is locked"), "{why}");
    }
    assert_eq!(look(&doc, id, A3).turn, Some(2));
    // It is always unlocked.
    format(&mut doc, id, row, locks(false, false));
    format(&mut doc, id, row, CellFormat::Turn(0));
    assert_eq!(says(&doc, id)[2], "x 2 3");
}

#[test]
fn a_turned_text_s_format_is_painted_and_painted_over() {
    let (mut doc, id) = drawing();
    format(&mut doc, id, A3, CellFormat::Turn(3));
    let copy = |doc: &Document, cells| Box::new(doc.copy_table_cells(id, cells).unwrap());
    let (turned, flat) = (copy(&doc, A3), copy(&doc, [3, 0, 3, 0]));
    edit(&mut doc, id, TableEdit::Paint([3, 1, 3, 1], turned));
    assert_eq!(look(&doc, id, [3, 1, 3, 1]).turn, Some(3));
    edit(&mut doc, id, TableEdit::Paint([2, 0, 3, 2], flat));
    assert_eq!(look(&doc, id, [2, 0, 3, 2]).turn, Some(0));
}
