use acadrust::Handle;
use acadrust::types::Vector3;

use super::*;
use crate::table_made::TableSpec;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A table at (100, 200): three columns 50 wide, a title of 11, a header and
/// two data rows of 9.
fn drawing() -> (Document, EntityId) {
    let mut doc = Document::new();
    let id = doc
        .add_table(&TableSpec {
            insertion: p(100.0, 200.0),
            columns: 3,
            column_width: 50.0,
            data_rows: 2,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    (doc, id)
}

fn table(doc: &Document, id: EntityId) -> &Table {
    doc.table_of_cells(id).unwrap()
}

fn change(doc: &mut Document, id: EntityId, change: impl FnOnce(&mut Table)) {
    match doc.cad_mut().get_entity_mut(handle(id)) {
        Some(EntityType::Table(table)) => change(table),
        other => panic!("{other:?}"),
    }
}

fn write(doc: &mut Document, id: EntityId, row: usize, column: usize, text: &str) -> bool {
    doc.set_table_cells(id, &[(row, column, text.to_owned())], false)
        .unwrap()
}

fn text(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn heights(doc: &Document, id: EntityId) -> Vec<f64> {
    table(doc, id)
        .rows
        .iter()
        .map(|r| (r.height * 1e6).round() / 1e6)
        .collect()
}

/// The texts of the block `id` is drawn by.
fn drawn(doc: &Document, id: EntityId) -> Vec<String> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    doc.cad()
        .entities_in_block(&record.name)
        .filter_map(|e| match e {
            EntityType::MText(t) => Some(t.value.clone()),
            _ => None,
        })
        .collect()
}

#[test]
fn the_grid_says_where_the_rows_and_columns_are() {
    let (doc, id) = drawing();
    let grid = doc.table_grid(id).unwrap();
    assert_eq!(grid.origin, p(100.0, 200.0));
    assert_eq!((grid.across, grid.up), ((1.0, 0.0), (0.0, 1.0)));
    assert_eq!(grid.columns, [0.0, 50.0, 100.0, 150.0]);
    assert_eq!(grid.rows, [0.0, -11.0, -20.0, -29.0, -38.0]);
    assert_eq!(grid.merged, [[0, 0, 0, 2]]);
    assert_eq!(grid.hold, None);
}

#[test]
fn the_cell_at_a_point_is_the_one_round_it() {
    let (doc, id) = drawing();
    let at = |x, y| doc.table_cell_at(p(x, y), &[id]);
    assert_eq!(at(101.0, 180.0), Some((id, 2, 0)));
    assert_eq!(at(151.0, 188.0), Some((id, 1, 1)));
    assert_eq!(at(249.0, 162.5), Some((id, 3, 2)));
    assert_eq!(at(249.0, 199.0), Some((id, 0, 0)), "the merged title");
    for (x, y) in [
        (99.0, 180.0),
        (251.0, 180.0),
        (120.0, 201.0),
        (120.0, 161.0),
    ] {
        assert_eq!(at(x, y), None, "{x}, {y}");
    }
}

#[test]
fn the_cells_of_a_turned_table_and_of_one_that_goes_up() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        t.horizontal_direction = Vector3::new(0.0, 1.0, 0.0);
    });
    // Its columns go up and its rows to the right.
    assert_eq!(doc.table_cell_at(p(101.0, 249.0), &[id]), Some((id, 0, 0)));
    assert_eq!(doc.table_cell_at(p(122.0, 301.0), &[id]), Some((id, 2, 2)));

    let (mut doc, id) = drawing();
    for object in doc.cad_mut().objects.values_mut() {
        if let acadrust::objects::ObjectType::TableStyle(style) = object {
            style.flow_direction = acadrust::objects::TableFlowDirection::Up;
        }
    }
    assert_eq!(
        doc.table_grid(id).unwrap().rows,
        [0.0, 11.0, 20.0, 29.0, 38.0]
    );
    assert_eq!(doc.table_cell_at(p(160.0, 212.0), &[id]), Some((id, 1, 1)));
    assert_eq!(doc.table_cell_at(p(160.0, 199.0), &[id]), None);
}

#[test]
fn the_last_table_drawn_is_on_top_and_a_hidden_one_is_not_there() {
    let (mut doc, id) = drawing();
    let other = doc
        .add_table(&TableSpec {
            insertion: p(100.0, 200.0),
            columns: 1,
            column_width: 200.0,
            data_rows: 1,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    let at = p(160.0, 185.0);
    assert_eq!(doc.table_cell_at(at, &[id, other]), Some((other, 1, 0)));
    change(&mut doc, other, |t| t.common.invisible = true);
    assert_eq!(doc.table_cell_at(at, &[id, other]), Some((id, 1, 1)));
    let layer = doc.create_layer("Schedules").unwrap();
    doc.set_entity_layer(id, layer).unwrap();
    doc.set_layer_visible(layer, false).unwrap();
    assert_eq!(doc.table_cell_at(at, &[id, other]), None, "off");
    doc.set_layer_visible(layer, true).unwrap();
    assert_eq!(doc.table_cell_at(at, &[id, other]), Some((id, 1, 1)));
    doc.set_layer_frozen(layer, true).unwrap();
    assert_eq!(doc.table_cell_at(at, &[id, other]), None, "frozen");
}

#[test]
fn a_text_is_written_plain_and_drawn() {
    let (mut doc, id) = drawing();
    assert!(write(&mut doc, id, 2, 1, "{P1}\r\n2\\3\tm"));
    assert_eq!(text(&doc, id, 2, 1), "{P1}\n2\\3 m");
    assert_eq!(
        table(&doc, id).rows[2].cells[1].text_value(),
        "\\{P1\\}\\P2\\\\3 m"
    );
    assert_eq!(drawn(&doc, id), ["\\{P1\\}\\P2\\\\3 m"]);
    assert!(write(&mut doc, id, 0, 2, "Doors"), "the merged title");
    assert_eq!(text(&doc, id, 0, 0), "Doors");
    assert_eq!(text(&doc, id, 0, 1), "Doors");
    assert!(!write(&mut doc, id, 0, 0, "Doors"), "it says that already");
    assert!(write(&mut doc, id, 0, 0, ""));
    assert!(table(&doc, id).rows[0].cells[0].contents.is_empty());
    assert_eq!(drawn(&doc, id).len(), 1);
}

#[test]
fn a_row_follows_its_texts_and_one_made_higher_only_grows() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| t.rows[3].height = 20.0);
    write(&mut doc, id, 2, 0, "one\ntwo");
    write(&mut doc, id, 3, 0, "one\ntwo");
    assert_eq!(heights(&doc, id), [11.0, 9.0, 16.5, 20.0]);
    write(&mut doc, id, 2, 0, "one");
    write(&mut doc, id, 3, 0, "one\ntwo\nthree");
    assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0, 24.0]);
    // The highest of the row's cells decides.
    write(&mut doc, id, 2, 0, "one\ntwo");
    write(&mut doc, id, 2, 1, "one\ntwo\nthree");
    write(&mut doc, id, 2, 1, "");
    assert_eq!(heights(&doc, id)[2], 16.5);
    // A long text goes on in more lines.
    write(&mut doc, id, 1, 0, "a text much longer than the column");
    assert!(heights(&doc, id)[1] > 9.0);
}

#[test]
fn a_row_added_is_like_the_last_one() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        t.rows[3].height = 12.0;
        t.rows[3].cells[1].style_id = 7;
    });
    let last = [(4, 0, "last".to_owned())];
    assert!(doc.set_table_cells(id, &last, true).unwrap());
    assert_eq!(heights(&doc, id), [11.0, 9.0, 9.0, 12.0, 12.0]);
    assert_eq!(text(&doc, id, 4, 0), "last");
    assert_eq!(table(&doc, id).rows[4].cells[1].style_id, 7);
    assert_eq!(table(&doc, id).rows[4].cells.len(), 3);
    assert_eq!(table(&doc, id).canonical_merged_ranges().len(), 1);

    // After a header, a data row, as high as a data row.
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        t.rows.truncate(1);
    });
    assert!(doc.set_table_cells(id, &[], true).unwrap());
    assert_eq!(heights(&doc, id), [11.0, 9.0]);
    assert_eq!(doc.table_cell(id, 1, 0).unwrap().height, 4.5);
    assert_eq!(doc.table_grid(id).unwrap().merged, [[0, 0, 0, 2]]);
}

#[test]
fn a_cell_keeps_its_format() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "red");
    change(&mut doc, id, |t| {
        let mut style = acadrust::entities::table::CellStyle::new();
        style.property_flags = acadrust::entities::table::CellStylePropertyFlags::ALIGNMENT;
        style.alignment = 9;
        t.rows[2].cells[0].style = Some(style);
    });
    write(&mut doc, id, 2, 0, "still so");
    let cell = doc.table_cell(id, 2, 0).unwrap();
    assert_eq!((cell.alignment, cell.height, cell.hold), (9, 4.5, None));
    assert_eq!(doc.table_cell(id, 0, 0).unwrap().height, 6.0);
}

#[test]
fn what_a_cell_holds_beyond_plain_text_is_not_written_over() {
    type Change = fn(&mut TableCell);
    let holds: [(Change, CellHold); 5] = [
        (|c| c.set_text("a {\\fArial;x}"), CellHold::Formatted),
        (
            |c| {
                c.set_text("4.5");
                c.contents[0].field_handle = Some(Handle::new(9));
            },
            CellHold::Field,
        ),
        (
            |c| c.state |= CellStateFlags::CONTENT_LOCKED,
            CellHold::Locked,
        ),
        (
            |c| c.state |= CellStateFlags::CONTENT_READ_ONLY,
            CellHold::Locked,
        ),
        (|c| c.state |= CellStateFlags::LINKED, CellHold::Locked),
    ];
    for (make, hold) in holds {
        let (mut doc, id) = drawing();
        change(&mut doc, id, |t| make(&mut t.rows[2].cells[0]));
        let before = table(&doc, id).clone();
        assert_eq!(doc.table_cell(id, 2, 0).unwrap().hold, Some(hold));
        // Neither does the one before it stay written.
        let texts = [(1, 0, "a".to_owned()), (2, 0, "b".to_owned())];
        let error = doc.set_table_cells(id, &texts, true).unwrap_err();
        assert!(error.to_string().contains(hold.why()), "{error}");
        assert_eq!(*table(&doc, id), before);
        assert!(write(&mut doc, id, 2, 1, "beside it"));
    }
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        t.rows[2].cells[0].set_text("a {\\fArial;x}");
    });
    assert_eq!(text(&doc, id, 2, 0), "a {\\fArial;x}", "as stored");
}

#[test]
fn a_table_that_is_not_drawn_here_is_not_written_in() {
    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| t.rows[2].cells[0].rotation = 1.0);
    assert_eq!(doc.table_grid(id).unwrap().hold, Some(TableHold::Turned));
    assert_eq!(doc.table_cell_at(p(101.0, 180.0), &[id]), None);
    let texts = [(1, 0, "a".to_owned())];
    let error = doc.set_table_cells(id, &texts, false).unwrap_err();
    assert!(
        error.to_string().contains("cells cannot be written in"),
        "{error}"
    );

    let (mut doc, id) = drawing();
    change(&mut doc, id, |t| {
        t.normal = Vector3::new(0.0, -1.0, 0.0);
    });
    assert_eq!(doc.table_grid(id).unwrap().hold, Some(TableHold::Tilted));
}

#[test]
fn a_cell_that_is_not_there_is_refused() {
    let (mut doc, id) = drawing();
    for (row, column) in [(4, 0), (0, 3)] {
        assert!(doc.table_cell(id, row, column).is_err());
        let texts = [(row, column, "a".to_owned())];
        assert!(doc.set_table_cells(id, &texts, false).is_err());
    }
    assert!(matches!(
        doc.table_grid(id + 1000),
        Err(DocumentError::EntityNotFound(_))
    ));
    let line = arq_geometry::Line::new(p(0.0, 0.0), p(1.0, 1.0)).unwrap();
    let line = doc
        .add_entity(
            crate::entity::PlanGeometry::new(arq_geometry::Geometry2::Line(line)),
            doc.current_layer().id(),
        )
        .unwrap();
    assert!(matches!(
        doc.table_grid(line),
        Err(DocumentError::NotEditable { .. })
    ));
    assert_eq!(doc.table_cell_at(p(0.5, 0.5), &[line]), None);
}

#[test]
fn a_table_has_no_more_cells_than_the_most() {
    let mut doc = Document::new();
    let id = doc
        .add_table(&TableSpec {
            insertion: p(0.0, 0.0),
            columns: 1,
            column_width: 50.0,
            data_rows: 1,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    change(&mut doc, id, |t| {
        let row = t.rows[2].clone();
        t.rows.resize(MOST_CELLS, row);
    });
    let error = doc.set_table_cells(id, &[], true).unwrap_err();
    assert!(error.to_string().contains("at most"), "{error}");
}
