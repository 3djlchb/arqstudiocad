use acadrust::types::DxfVersion;
use arq_geometry::{Line as Segment, Transform2, Vector2};

use super::*;
use crate::block_data::{BlockData, Currency, Money};
use crate::block_table::{BlockColumn, BlockGrouping, BlockOrder, Costless};
use crate::cell_text::NumberFormat;
use crate::change::Change;
use crate::entity::{Color, PlanGeometry};
use crate::table_edit::{MergeHow, TableEdit};
use crate::table_format::CellFormat;
use crate::table_lists::CellList;

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// Block `name`, `width` by `height` from its base point, with its data; not
/// placed.
fn block(doc: &mut Document, name: &str, size: (f64, f64), data: BlockData) {
    let layer = doc.current_layer().id();
    let mut side = |a: Point2, b: Point2| {
        let line = Segment::new(a, b).unwrap();
        doc.add_entity(PlanGeometry::new(line.into()), layer)
            .unwrap()
    };
    let ids = [
        side(p(0.0, 0.0), p(size.0, 0.0)),
        side(p(size.0, 0.0), p(size.0, size.1)),
    ];
    let placed = doc.create_block(name, p(0.0, 0.0), &ids).unwrap();
    doc.delete_entity(placed).unwrap();
    doc.set_block_data(name, &data).unwrap();
}

fn data(code: &str, category: &str, subcategory: &str, kind: &str, cost: &str) -> BlockData {
    BlockData {
        code: code.to_owned(),
        category: category.to_owned(),
        subcategory: subcategory.to_owned(),
        kind: kind.to_owned(),
        cost: (!cost.is_empty()).then(|| Money::parse(cost, 2, "USD").unwrap()),
        ..BlockData::default()
    }
}

fn place(doc: &mut Document, name: &str, times: usize) -> Vec<EntityId> {
    (0..times)
        .map(|i| {
            doc.insert_block(name, p(1000.0 + i as f64, 0.0), 1.0, 0.0)
                .unwrap()
        })
        .collect()
}

/// Two doors, a window, a lamp without a subcategory and a tree without a
/// cost.
fn drawing() -> Document {
    let mut doc = Document::new();
    let joinery = "Joinery";
    block(
        &mut doc,
        "Door-100",
        (100.0, 50.0),
        data("P10", joinery, "Doors", "Door", "850"),
    );
    block(
        &mut doc,
        "Door-80",
        (80.0, 80.0),
        data("P2", "joinery", "doors", "Door", "320.50"),
    );
    block(
        &mut doc,
        "Window",
        (150.0, 15.0),
        data("V1", joinery, "Windows", "", "480"),
    );
    block(
        &mut doc,
        "Lamp",
        (45.0, 45.0),
        data("L1", "", "", "Ceiling lamp", "65"),
    );
    block(&mut doc, "Tree", (160.0, 160.0), BlockData::default());
    for (name, times) in [
        ("Door-100", 1),
        ("Door-80", 3),
        ("Window", 2),
        ("Lamp", 4),
        ("Tree", 2),
    ] {
        place(&mut doc, name, times);
    }
    doc
}

fn budget() -> BlockTable {
    use BlockField::*;
    BlockTable {
        title: "Budget".to_owned(),
        columns: [
            (Number, 4.0),
            (Item, 5.0),
            (Picture, 7.0),
            (Code, 6.0),
            (Type, 16.0),
            (Unit, 5.0),
            (Quantity, 5.0),
            (Cost, 9.0),
            (Amount, 11.0),
        ]
        .map(|(field, width)| BlockColumn::new(field, &field.name(), width))
        .to_vec(),
        ..BlockTable::default()
    }
}

fn add(doc: &mut Document, config: BlockTable) -> EntityId {
    doc.add_block_table(&BlockTableSpec {
        insertion: p(0.0, 0.0),
        style: None,
        config,
        look: Default::default(),
    })
    .unwrap()
}

/// What each row says, its cells apart; a cell with a block, its name.
fn says(doc: &Document, id: EntityId) -> Vec<String> {
    let name = |h: Handle| {
        let mut records = doc.cad().block_records.iter();
        records.find(|r| r.handle == h).unwrap().name.clone()
    };
    doc.table(id)
        .unwrap()
        .rows
        .iter()
        .map(|row| {
            let cells = row.cells.iter().map(|cell| {
                cell.contents
                    .first()
                    .and_then(|c| c.block_handle)
                    .map_or_else(
                        || cell.text_value().to_owned(),
                        |h| format!("<{}>", name(h)),
                    )
            });
            cells.collect::<Vec<_>>().join("|")
        })
        .collect()
}

/// One change, what depends on it made again in it.
fn change(doc: &mut Document, f: impl FnOnce(&mut Document)) -> Change {
    doc.begin_change().unwrap();
    f(doc);
    doc.regenerate_dependents().unwrap();
    doc.commit_change().unwrap()
}

/// The references the block of table `id` holds: name, corner, and size.
fn pictures(doc: &Document, id: EntityId) -> Vec<(String, [f64; 4])> {
    let table = doc.table(id).unwrap();
    let record = crate::tables::block_record(doc.cad(), table).unwrap();
    doc.cad()
        .entities_in_block(&record.name)
        .filter_map(|e| match e {
            EntityType::Insert(i) => {
                let b = doc.drawn_extent(e).unwrap();
                let round = |v: f64| (v * 1e4).round() / 1e4;
                Some((
                    i.block_name.clone(),
                    [b.min().x(), b.min().y(), b.max().x(), b.max().y()].map(round),
                ))
            }
            _ => None,
        })
        .collect()
}

#[test]
fn a_budget_has_its_groups_numbers_amounts_and_totals() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    assert_eq!(
        says(&doc, id),
        [
            "Budget||||||||",
            "number|item|picture|code|type|unit|quantity|cost|amount",
            "|1|Joinery||||||",
            "|1.1|doors||||||",
            "1|1.1.1|<Door-80>|P2|Door|each|3|$ 320.50|$ 961.50",
            "2|1.1.2|<Door-100>|P10|Door|each|1|$ 850.00|$ 850.00",
            "Subtotal doors||||||||$ 1,811.50",
            "|1.2|Windows||||||",
            "3|1.2.1|<Window>|V1|Window|each|2|$ 480.00|$ 960.00",
            "Subtotal Windows||||||||$ 960.00",
            "Subtotal Joinery||||||||$ 2,771.50",
            "|2|No category||||||",
            "4|2.1|<Lamp>|L1|Ceiling lamp|each|4|$ 65.00|$ 260.00",
            "Subtotal No category||||||||$ 260.00",
            "||Without cost||||||",
            "5||<Tree>||Tree|each|2||",
            "Total||||||||$ 3,031.50",
        ]
        // The spelling of the first block by name.
        .map(|row| row.replace("doors", "Doors"))
    );
}

#[test]
fn headings_and_sums_are_merged_and_each_datum_aligned() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let table = doc.table(id).unwrap();
    let mut merged: Vec<[usize; 3]> = table
        .canonical_merged_ranges()
        .iter()
        .map(|r| [r.top_row, r.left_col, r.right_col])
        .collect();
    merged.sort_unstable();
    assert_eq!(merged[..4], [[0, 0, 8], [2, 2, 8], [3, 2, 8], [6, 0, 7]]);
    let at = |row, column| look(doc.cad(), table, row, column).alignment;
    assert_eq!([at(4, 0), at(4, 1), at(4, 4), at(4, 7)], [5, 4, 4, 6]);
    assert_eq!([at(2, 2), at(6, 0), at(6, 8)], [4, 6, 6]);
}

#[test]
fn a_picture_fills_its_cell_and_a_row_is_as_high_as_it_was_asked() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let table = doc.table(id).unwrap();
    // Widths and pictures are in heights of the text, 4.5.
    assert_eq!(table.columns[2].width, 31.5);
    assert_eq!(table.rows[4].height, 13.5);
    let top: f64 = table.rows[..4].iter().map(|r| r.height).sum();
    let (left, margin) = (4.5 * 9.0, 1.5);
    // 80 by 80: as high as the row lets it, and in the middle.
    let side = 13.5 - 2.0 * margin;
    let x = left + (31.5 - side) / 2.0;
    let found = pictures(&doc, id);
    assert_eq!(found.len(), 5);
    assert_eq!(
        found[0],
        (
            "Door-80".to_owned(),
            [x, -top - margin - side, x + side, -top - margin]
        )
    );
    // 150 by 15: as wide as the column lets it.
    let window = &found[2].1;
    assert_eq!(window[2] - window[0], 31.5 - 2.0 * margin);
}

#[test]
fn a_turned_picture_still_fits() {
    let mut doc = drawing();
    let id = add(
        &mut doc,
        BlockTable {
            turn: 1,
            ..budget()
        },
    );
    // Said both ways: R2010's form keeps the content's, the older the cell's.
    let cell = &doc.table(id).unwrap().rows[4].cells[2];
    let turned = std::f64::consts::FRAC_PI_2;
    assert_eq!((cell.rotation, cell.contents[0].rotation), (turned, turned));
    assert!(cell.auto_fit);
    assert!(cell.contents[0].sets(P::AUTO_SCALE) && cell.contents[0].sets(P::ROTATION));
    let [x0, y0, x1, y1] = pictures(&doc, id)[2].1;
    assert!((y1 - y0 - 10.5).abs() < 1e-3, "150 high now");
    assert!((x1 - x0 - 1.05).abs() < 1e-3);
}

#[test]
fn the_table_follows_what_is_placed_and_undo_brings_all_back() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let before = says(&doc, id);
    let mut done = change(&mut doc, |doc| {
        place(doc, "Window", 1);
    });
    assert!(done.summary().modified().contains(&id));
    assert!(says(&doc, id)[8].starts_with("3|1.2.1|<Window>|V1|Window|each|3|"));
    assert_eq!(*says(&doc, id).last().unwrap(), "Total||||||||$ 3,511.50");
    doc.undo_change(&mut done).unwrap();
    assert_eq!(says(&doc, id), before);
    assert_eq!(pictures(&doc, id).len(), 5);
    doc.redo_change(&mut done).unwrap();
    assert_eq!(*says(&doc, id).last().unwrap(), "Total||||||||$ 3,511.50");
}

#[test]
fn a_block_with_no_references_left_goes_out_and_a_new_one_enters() {
    let mut doc = Document::new();
    block(&mut doc, "A", (10.0, 10.0), data("1", "X", "", "", "1"));
    block(&mut doc, "B", (10.0, 10.0), data("2", "X", "", "", "2"));
    let placed = place(&mut doc, "A", 1);
    let id = add(&mut doc, budget());
    change(&mut doc, |doc| {
        doc.delete_entity(placed[0]).unwrap();
        place(doc, "B", 1);
    });
    assert_eq!(
        says(&doc, id)[2..],
        [
            "|1|X||||||",
            "1|1.1|<B>|2|B|each|1|$ 2.00|$ 2.00",
            "Subtotal X||||||||$ 2.00",
            "Total||||||||$ 2.00",
        ]
    );
}

#[test]
fn an_empty_drawing_s_table_waits_for_its_blocks() {
    let mut doc = Document::new();
    block(&mut doc, "A", (10.0, 10.0), data("", "", "", "", "1"));
    let id = add(&mut doc, budget());
    assert_eq!(doc.table(id).unwrap().rows.len(), 2);
    change(&mut doc, |doc| {
        place(doc, "A", 2);
    });
    assert_eq!(says(&doc, id).len(), 6);
}

#[test]
fn the_table_follows_the_data_the_name_and_the_drawing_of_a_block() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    change(&mut doc, |doc| {
        let mut new = doc.block_data("Lamp").unwrap().unwrap();
        new.cost = Some(Money::parse("70", 2, "USD").unwrap());
        doc.set_block_data("Lamp", &new).unwrap();
    });
    assert!(says(&doc, id)[12].ends_with("|$ 70.00|$ 280.00"));

    if let Some(EntityType::Table(own)) = doc.cad_mut().get_entity_mut(handle(id)) {
        own.rows[12].height = 40.0;
    }
    let before = doc.table(id).unwrap().rows[12].cells[2].clone();
    change(&mut doc, |doc| {
        doc.rename_block("Lamp", "Light").unwrap();
    });
    assert!(says(&doc, id)[12].contains("<Light>"));
    assert_eq!(doc.table(id).unwrap().rows[12].cells[2], before);
    assert_eq!(doc.table(id).unwrap().rows[12].height, 40.0);

    let was = pictures(&doc, id);
    let done = change(&mut doc, |doc| {
        let mut editor = doc.block_editor("Window").unwrap();
        let layer = editor.current_layer().id();
        let line = Segment::new(p(0.0, 0.0), p(0.0, 150.0)).unwrap();
        editor
            .add_entity(PlanGeometry::new(line.into()), layer)
            .unwrap();
        doc.replace_block_contents("Window", &editor).unwrap();
    });
    assert!(done.summary().modified().contains(&id));
    let now = pictures(&doc, id);
    assert_ne!(now[2], was[2], "as high as wide now");
    assert_eq!(now[2].1[3] - now[2].1[1], 10.5);
}

#[test]
fn moving_a_block_or_drawing_a_line_leaves_the_table_alone() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let placed = place(&mut doc, "Tree", 1);
    for f in [
        (&|doc: &mut Document| {
            let by = Transform2::translation(Vector2::new(5.0, 5.0).unwrap());
            doc.transform_entity(placed[0], by).unwrap();
        }) as &dyn Fn(&mut Document),
        &|doc| {
            let layer = doc.current_layer().id();
            let line = Segment::new(p(0.0, 0.0), p(1.0, 1.0)).unwrap();
            doc.add_entity(PlanGeometry::new(line.into()), layer)
                .unwrap();
        },
    ] {
        doc.begin_change().unwrap();
        f(&mut doc);
        assert!(!doc.blocks_touched().any());
        doc.commit_change().unwrap();
    }
    // What a table draws is not a block placed.
    doc.begin_change().unwrap();
    let copy = doc.copy_entity(id).unwrap();
    assert!(!doc.blocks_touched().any());
    doc.delete_entity(copy).unwrap();
    assert!(!doc.blocks_touched().any());
    doc.commit_change().unwrap();
}

#[test]
fn a_copy_follows_the_blocks_too() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let mut copy = 0;
    change(&mut doc, |doc| copy = doc.copy_entity(id).unwrap());
    change(&mut doc, |doc| {
        place(doc, "Lamp", 1);
    });
    assert_eq!(says(&doc, copy), says(&doc, id));
    assert!(says(&doc, copy)[12].contains("|5|"));
    let block = |id| doc.table(id).unwrap().block_name.clone();
    assert_ne!(block(copy), block(id));
}

#[test]
fn what_the_user_changed_in_the_table_stays() {
    let mut doc = drawing();
    let mut config = budget();
    config
        .columns
        .push(BlockColumn::new(BlockField::Text(1), "Notes", 10.0));
    let id = add(&mut doc, config);
    let write = |doc: &mut Document, texts: &[(usize, usize, &str)], add_row| {
        let texts: Vec<_> = texts
            .iter()
            .map(|(r, c, t)| (*r, *c, (*t).to_owned()))
            .collect();
        doc.set_table_cells(id, &texts, add_row)
    };
    write(
        &mut doc,
        &[(0, 0, "My budget"), (1, 4, "What"), (8, 9, "By June")],
        false,
    )
    .unwrap();
    write(&mut doc, &[(17, 4, "Transport")], true).unwrap();
    let table = doc.table(id).unwrap().clone();
    if let Some(EntityType::Table(own)) = doc.cad_mut().get_entity_mut(handle(id)) {
        own.columns[4].width = 99.0;
        own.rows[8].height = 40.0;
    }
    assert!(table.rows.len() == 18);
    change(&mut doc, |doc| {
        place(doc, "Door-100", 1);
        block(doc, "Bath", (1.0, 1.0), data("", "Baths", "", "", "5"));
        place(doc, "Bath", 1);
    });
    let now = says(&doc, id);
    assert_eq!(now[0], "My budget|||||||||");
    assert!(now[1].contains("|What|"));
    let window = now.iter().position(|row| row.contains("<Window>")).unwrap();
    assert_eq!(window, 11, "after the new category's three rows");
    assert!(now[window].ends_with("|By June"));
    assert_eq!(now.last().unwrap(), "||||Transport|||||");
    let table = doc.table(id).unwrap();
    assert_eq!(table.columns[4].width, 99.0);
    assert_eq!(table.rows[window].height, 40.0);
    let config = doc.block_table(id).unwrap();
    assert_eq!(config.title, "My budget");
    assert_eq!(config.columns[4].heading, "What");
    assert_eq!(config.columns[4].width, 22.0);
}

#[test]
fn a_cell_from_a_block_is_not_written_in() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let tied = |row, column| doc.tied_cell(id, row, column);
    assert_eq!(tied(0, 0), None);
    assert_eq!(tied(1, 3), None);
    assert_eq!(
        tied(4, 7),
        Some(TiedCell {
            block: Some("Door-80".to_owned()),
            field: BlockField::Cost,
        })
    );
    assert_eq!(tied(6, 0).unwrap().block, None);
    let cell = doc.table_cell(id, 4, 7).unwrap();
    assert_eq!(cell.hold, Some(crate::CellHold::Tied));
    assert_eq!(doc.table_cell(id, 0, 0).unwrap().hold, None);
    // Nor does it take a list; the headings do.
    let was = says(&doc, id);
    let dot = CellList::Mark("•".to_owned());
    let list = TableEdit::List([1, 0, 4, 7], dot);
    change(&mut doc, |d| assert!(d.edit_table(id, &list).unwrap()));
    let now = says(&doc, id);
    assert!(now[1].contains("•\tcost") && now[4] == was[4], "{now:?}");
    let error = doc.set_table_cells(id, &[(4, 7, "1".to_owned())], false);
    assert!(
        error
            .unwrap_err()
            .to_string()
            .contains("comes from the blocks of the drawing")
    );
}

#[test]
fn a_scaled_table_keeps_its_size_as_it_follows() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let empty = {
        let config = BlockTable {
            skipped: vec!["Joinery".into(), String::new()],
            ..budget()
        };
        add(&mut doc, config)
    };
    let half = Transform2::scaling(p(0.0, 0.0), 0.5).unwrap();
    change(&mut doc, |doc| {
        doc.transform_entity(id, half).unwrap();
        doc.transform_entity(empty, half).unwrap();
    });
    let sizes = |doc: &Document, id| {
        let table = doc.table(id).unwrap();
        let widths: Vec<f64> = table.columns.iter().map(|c| c.width).collect();
        (widths, table.rows[4].height)
    };
    let before = sizes(&doc, id);
    assert_eq!(before.1, 6.75);
    change(&mut doc, |doc| {
        block(doc, "Bath", (1.0, 1.0), data("", "Baths", "", "", "5"));
        place(doc, "Bath", 1);
    });
    let table = doc.table(id).unwrap();
    let row = says(&doc, id)
        .iter()
        .position(|row| row.contains("<Bath>"))
        .unwrap();
    assert_eq!(sizes(&doc, id).0, before.0);
    assert_eq!(table.rows[row].height, 6.75);
    assert_eq!(look(doc.cad(), table, row, 4).height, 2.25);
    let table = doc.table(empty).unwrap();
    assert_eq!(table.rows.len(), 6);
    assert_eq!(look(doc.cad(), table, 3, 4).height, 2.25);
    assert_eq!(table.rows[3].height, 6.75);
}

#[test]
fn a_table_inside_a_block_does_not_follow() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    change(&mut doc, |doc| {
        doc.create_block("Sheet", p(0.0, 0.0), &[id]).unwrap();
    });
    let held = doc
        .cad()
        .entities_in_block("Sheet")
        .find(|e| matches!(e, EntityType::Table(_)))
        .unwrap()
        .as_entity()
        .handle();
    let before = says(&doc, held.value());
    // Not even when its configuration came along.
    let laid = Laid {
        config: budget(),
        rows: doc
            .table(held.value())
            .unwrap()
            .rows
            .iter()
            .enumerate()
            .map(|(i, _)| ["title", "header", "x"][i.min(2)].to_owned())
            .collect(),
        text: 4.5,
    };
    doc.write_laid(held, &laid);
    doc.block_tables.insert(held);
    change(&mut doc, |doc| {
        place(doc, "Lamp", 1);
    });
    assert_eq!(says(&doc, held.value()), before);
}

#[test]
fn one_changed_by_another_program_stays_as_it_is() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    if let Some(EntityType::Table(own)) = doc.cad_mut().get_entity_mut(handle(id)) {
        own.remove_row(5);
    }
    let before = says(&doc, id);
    change(&mut doc, |doc| {
        place(doc, "Lamp", 1);
    });
    assert_eq!(says(&doc, id), before);
    assert_eq!(doc.block_table(id), None);
    assert_eq!(doc.tied_cell(id, 4, 7), None);
}

#[test]
fn a_legend_and_the_other_ways_of_grouping_and_ordering() {
    let mut doc = drawing();
    let legend = BlockTable {
        columns: vec![
            BlockColumn::new(BlockField::Picture, "Symbol", 9.0),
            BlockColumn::new(BlockField::Type, "Description", 22.0),
        ],
        grouping: BlockGrouping::None,
        headings: false,
        costless: Costless::With,
        title: "Legend".to_owned(),
        ..BlockTable::default()
    };
    let id = add(&mut doc, legend.clone());
    assert_eq!(
        says(&doc, id)[2..],
        [
            "<Lamp>|Ceiling lamp",
            "<Door-80>|Door",
            "<Door-100>|Door",
            "<Tree>|Tree",
            "<Window>|Window",
        ]
    );
    let mut names = |config: BlockTable| -> Vec<String> {
        doc.set_block_table(id, &config).unwrap();
        says(&doc, id)[2..]
            .iter()
            .map(|row| row.split('|').next().unwrap().replace(['<', '>'], ""))
            .collect()
    };
    let with = |order| BlockTable {
        order,
        ..legend.clone()
    };
    assert_eq!(
        names(with(BlockOrder::Code)),
        ["Lamp", "Door-80", "Door-100", "Window", "Tree"]
    );
    assert_eq!(
        names(with(BlockOrder::Quantity)),
        ["Lamp", "Door-80", "Tree", "Window", "Door-100"]
    );
    assert_eq!(
        names(with(BlockOrder::Cost)),
        ["Door-100", "Window", "Door-80", "Lamp", "Tree"]
    );
    assert_eq!(
        names(BlockTable {
            blocks: vec!["Tree".into(), "door-100".into()],
            ..with(BlockOrder::Hand)
        }),
        ["Tree", "Door-100", "Lamp", "Door-80", "Window"]
    );
    assert_eq!(
        names(BlockTable {
            costless: Costless::Out,
            hidden: vec!["LAMP".into()],
            ..legend.clone()
        }),
        ["Door-80", "Door-100", "Window"]
    );
    assert_eq!(
        names(BlockTable {
            grouping: BlockGrouping::Category,
            groups: vec![String::new(), "joinery".into()],
            headings: true,
            costless: Costless::Apart,
            skipped: vec![],
            ..legend.clone()
        }),
        [
            "Joinery",
            "Door-80",
            "Door-100",
            "Window",
            "No category",
            "Lamp",
            "Without cost",
            "Tree"
        ],
        "the nameless group is last whatever the user's order"
    );
}

#[test]
fn a_block_not_placed_may_be_added_and_counts_none() {
    let mut doc = drawing();
    block(&mut doc, "Sink", (6.0, 4.0), data("S", "", "", "", "9"));
    let config = BlockTable {
        added: vec!["sink".into(), "gone".into()],
        ..budget()
    };
    let id = add(&mut doc, config);
    let rows = says(&doc, id);
    assert!(rows.contains(&"5|2.2|<Sink>|S|Sink|each|0|$ 9.00|$ 0.00".to_owned()));
    assert!(!doc.unused_blocks().contains(&"Sink".to_owned()));
}

#[test]
fn sums_are_never_added_across_currencies() {
    let mut doc = drawing();
    let mut currencies = doc.currencies().unwrap();
    currencies.list.push(Currency {
        code: "PEN".to_owned(),
        name: "Peruvian sol".to_owned(),
        symbol: String::new(),
        decimals: 3,
        active: true,
        format: Some(('.', ',')),
    });
    doc.set_currencies(&currencies).unwrap();
    let mut lamp = doc.block_data("Lamp").unwrap().unwrap();
    lamp.cost = Some(Money::parse("1234567.5", 3, "PEN").unwrap());
    doc.set_block_data("Lamp", &lamp).unwrap();
    let id = add(&mut doc, budget());
    let rows = says(&doc, id);
    assert_eq!(
        rows[rows.len() - 2..],
        ["Total||||||||$ 2,771.50", "Total||||||||PEN 4.938.270,000"]
    );
    assert!(rows.contains(&"Subtotal No category||||||||PEN 4.938.270,000".to_owned()));
}

#[test]
fn the_configuration_changes_the_columns_and_undo_brings_them_back() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let before = says(&doc, id);
    let mut done = change(&mut doc, |doc| {
        let mut config = doc.block_table(id).unwrap();
        config
            .columns
            .retain(|c| !matches!(c.field, BlockField::Item | BlockField::Code));
        config
            .columns
            .insert(0, BlockColumn::new(BlockField::Name, "Name", 12.0));
        config.subtotals = false;
        config.picture = 5.0;
        doc.set_block_table(id, &config).unwrap();
    });
    let rows = says(&doc, id);
    assert_eq!(
        rows[1],
        "Name|number|picture|type|unit|quantity|cost|amount"
    );
    assert_eq!(rows[2], "Joinery|||||||");
    assert_eq!(rows[4], "Door-80|1|<Door-80>|Door|each|3|$ 320.50|$ 961.50");
    let table = doc.table(id).unwrap();
    assert_eq!(table.columns[0].width, 54.0);
    assert_eq!(table.rows[4].height, 22.5, "the pictures are higher now");
    assert!(!rows.iter().any(|row| row.starts_with("Subtotal")));
    doc.undo_change(&mut done).unwrap();
    assert_eq!(says(&doc, id), before);
    assert_eq!(doc.block_table(id).unwrap().picture, 3.0);

    let twice = BlockTable {
        columns: vec![BlockColumn::new(BlockField::Name, "", 1.0); 2],
        ..budget()
    };
    let wrong = [
        twice,
        BlockTable::default(),
        BlockTable {
            picture: 0.0,
            ..budget()
        },
    ];
    for config in wrong {
        assert!(doc.set_block_table(id, &config).is_err());
    }
}

#[test]
fn it_is_read_back_live_in_every_version() {
    for version in [
        DxfVersion::AC1015,
        DxfVersion::AC1018,
        DxfVersion::AC1021,
        DxfVersion::AC1024,
        DxfVersion::AC1027,
        DxfVersion::AC1032,
    ] {
        let mut doc = drawing();
        doc.cad_mut().version = version;
        let config = BlockTable {
            turn: 1,
            labels: BTreeMap::from([("total".to_owned(), "Total general".to_owned())]),
            ..budget()
        };
        let id = add(&mut doc, config);
        let dir = tempfile::tempdir().unwrap();
        for name in ["table.dwg", "table.dxf"] {
            let path = dir.path().join(name);
            doc.save(&path).unwrap();
            let mut read = Document::open(&path).unwrap();
            let what = format!("{version:?} {name}");
            assert_eq!(says(&read, id), says(&doc, id), "{what}");
            if (version, name) == (DxfVersion::AC1015, "table.dwg") {
                // Its table style is not saved: it stays as it is.
                let before = says(&read, id);
                change(&mut read, |doc| {
                    place(doc, "Window", 1);
                });
                assert_eq!(says(&read, id), before);
                assert_eq!(pictures(&read, id), pictures(&doc, id));
                continue;
            }
            assert_eq!(read.block_table(id), doc.block_table(id), "{what}");
            assert_eq!(pictures(&read, id), pictures(&doc, id), "{what}");
            let table = read.table(id).unwrap();
            for (row, column, asked) in [(4, 7, 6), (2, 2, 4), (6, 8, 6), (4, 3, 5)] {
                let found = look(read.cad(), table, row, column).alignment;
                assert_eq!(found, asked, "{what} {row} {column}");
            }
            // It is still live, and drawn as before.
            change(&mut read, |doc| {
                place(doc, "Window", 1);
            });
            let last = says(&read, id).last().unwrap().clone();
            assert_eq!(last, "Total general||||||||$ 3,511.50", "{what}");
            let shapes = |doc: &Document| {
                let all = pictures(doc, id);
                all.into_iter().map(|(_, at)| at).collect::<Vec<_>>()
            };
            assert_eq!(shapes(&read), shapes(&doc), "{what}");
            read.save(&path).unwrap();
            let again = Document::open(&path).unwrap();
            assert_eq!(says(&again, id), says(&read, id), "{what}");
        }
    }
}

#[test]
fn a_block_holding_its_own_table_does_not_hang() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let tree = doc.cad().block_records.get("Tree").unwrap().handle;
    let mut table = doc.table(id).unwrap().clone();
    table.block_name.clear();
    table.block_record_handle = None;
    doc.add_copy(EntityType::Table(Box::new(table)), tree)
        .unwrap();
    assert!(doc.block_box(tree).is_some());
}

#[test]
fn a_sample_shows_the_texts_and_the_blocks_and_changes_nothing() {
    let doc = drawing();
    let spec = BlockTableSpec {
        insertion: p(5.0, 5.0),
        style: None,
        config: budget(),
        look: Default::default(),
    };
    let sample = doc.block_table_sample(&spec).unwrap();
    assert!(doc.block_tables.is_empty());
    let texts: Vec<&str> = sample.texts.iter().map(|t| t.says.as_str()).collect();
    assert_eq!(texts[0], "Budget");
    assert!(texts.contains(&"$ 3,031.50"));
    assert_eq!(sample.pictures.len(), 10, "two lines for each block");
    let inside = |v: &[f64; 4]| {
        v[0] > 40.5 && v[2] < 72.0 && v[1] > 0.0 && v[3] < sample.height && v[1] < sample.height
    };
    assert!(sample.pictures.iter().all(|(at, _)| inside(at)));
}

#[test]
fn a_sample_says_where_its_columns_and_rows_are_and_what_each_is() {
    let doc = drawing();
    let mut spec = BlockTableSpec {
        insertion: p(5.0, 5.0),
        style: None,
        config: budget(),
        look: Default::default(),
    };
    let sample = doc.block_table_sample(&spec).unwrap();
    let mut right = 0.0;
    for (column, own) in sample.columns.iter().zip(&spec.config.columns) {
        assert!((column.0 - right).abs() < 1e-9);
        assert!((column.1 - column.0 - own.width * 4.5).abs() < 1e-9);
        right = column.1;
    }
    assert_eq!(sample.columns.len(), spec.config.columns.len());
    assert!((right - sample.width).abs() < 1e-9);
    let mut bottom = 0.0;
    for row in &sample.rows {
        assert!((row.top - bottom).abs() < 1e-9 && row.bottom > row.top);
        bottom = row.bottom;
    }
    assert!((bottom - sample.height).abs() < 1e-9);
    let what = |sample: &TableSample| -> Vec<String> {
        let rows = sample.rows.iter();
        rows.map(|r| format!("{} {} in {}", r.kind.name(), r.name, r.group))
            .collect()
    };
    assert_eq!(
        what(&sample)[..9],
        [
            "title  in ",
            "header  in ",
            "heading joinery in ",
            "heading joinery/doors in joinery",
            "block Door-80 in joinery/doors",
            "block Door-100 in joinery/doors",
            "sum  in joinery/doors",
            "heading joinery/windows in joinery",
            "block Window in joinery/windows",
        ]
    );
    let end = ["heading ? in ", "block Tree in ?", "sum  in "];
    assert_eq!(what(&sample)[14..], end);
    spec.config.grouping = BlockGrouping::None;
    spec.config.costless = Costless::With;
    let rows = what(&doc.block_table_sample(&spec).unwrap());
    assert!(
        rows.iter()
            .filter(|r| r.starts_with("block"))
            .all(|r| r.ends_with(" in "))
    );
}

#[test]
fn a_table_there_is_shows_as_it_would_be_with_the_user_s_rows() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let double = Transform2::scaling(p(0.0, 0.0), 2.0).unwrap();
    doc.transform_entity(id, double).unwrap();
    let last = doc.table(id).unwrap().rows.len();
    doc.set_table_cells(id, &[(last, 0, "By hand".to_owned())], true)
        .unwrap();
    let before = says(&doc, id);
    let mut config = doc.block_table(id).unwrap();
    config.columns.retain(|c| c.field != BlockField::Picture);
    let sample = doc.block_table_resampled(id, &config).unwrap();
    assert_eq!(says(&doc, id), before);
    let row = sample.rows.last().unwrap();
    assert_eq!((row.kind, row.name.as_str()), (SampleRowKind::Own, ""));
    assert!(sample.texts.iter().any(|t| t.says == "By hand"));
    doc.set_block_table(id, &config).unwrap();
    let table = doc.table(id).unwrap();
    assert!((sample.width - table.total_width()).abs() < 1e-9);
    assert!((sample.height - table.total_height()).abs() < 1e-9);
    doc.delete_entity(id).unwrap();
    assert!(doc.block_table_resampled(id, &config).is_err());
}

/// The rows of a table of the budget that say `text`.
fn row_of(doc: &Document, id: EntityId, text: &str) -> usize {
    let found = says(doc, id).iter().position(|row| row.contains(text));
    found.unwrap_or_else(|| panic!("no row says {text}"))
}

#[test]
fn rows_of_the_user_s_go_in_anywhere_and_stay_where_they_are() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let after = |row| TableEdit::InsertRows {
        row,
        count: 1,
        after: true,
    };
    let row = row_of(&doc, id, "<Door-80>");
    let high = doc.table(id).unwrap().rows[row].height;
    change(&mut doc, |doc| {
        doc.edit_table(id, &after(row)).unwrap();
        let texts = [(row + 1, 4, "Mine".to_owned())];
        doc.set_table_cells(id, &texts, false).unwrap();
    });
    let table = doc.table(id).unwrap();
    assert!(table.rows[row + 1].height < high, "as high as its text");
    assert_eq!(table.rows[row].height, high);
    change(&mut doc, |doc| {
        place(doc, "Window", 1);
        place(doc, "Door-100", 1);
    });
    assert_eq!(row_of(&doc, id, "Mine"), row_of(&doc, id, "<Door-80>") + 1);
    // Under the title it goes under the headings.
    change(&mut doc, |doc| {
        doc.edit_table(id, &after(0)).unwrap();
    });
    assert_eq!(says(&doc, id)[2], "||||||||");
    assert!(doc.block_table(id).is_some());
}

#[test]
fn a_block_s_row_taken_out_stays_out_and_the_sums_follow() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let before = says(&doc, id);
    let row = row_of(&doc, id, "<Door-80>");
    let mut done = change(&mut doc, |doc| {
        let own = TableEdit::InsertRows {
            row: row + 1,
            count: 2,
            after: false,
        };
        doc.edit_table(id, &own).unwrap();
        doc.edit_table(id, &TableEdit::RemoveRows(row, row + 1))
            .unwrap();
    });
    let now = says(&doc, id);
    assert_eq!(now.len(), before.len(), "one of its two rows stays");
    assert_eq!(now[row], "||||||||");
    assert_eq!(
        now[row + 1],
        "1|1.1.1|<Door-100>|P10|Door|each|1|$ 850.00|$ 850.00"
    );
    assert!(now.contains(&"Subtotal Doors||||||||$ 850.00".to_owned()));
    assert_eq!(doc.block_table(id).unwrap().hidden, ["Door-80"]);
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    assert_eq!(says(&doc, id), now);
    doc.undo_change(&mut done).unwrap();
    assert_eq!(says(&doc, id), before);

    for text in ["Budget", "number", "Doors", "Subtotal", "Total"] {
        let row = row_of(&doc, id, text);
        let error = doc.edit_table(id, &TableEdit::RemoveRows(row, row));
        let error = error.unwrap_err().to_string();
        assert!(error.contains("come from the blocks"), "{error}");
    }
    assert_eq!(says(&doc, id), before);
}

#[test]
fn a_table_of_blocks_gains_and_loses_columns() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let widths = |doc: &Document| -> Vec<f64> {
        let table = doc.table(id).unwrap();
        table.columns.iter().map(|c| c.width).collect()
    };
    let before = widths(&doc);
    let code = TableEdit::InsertColumns {
        column: 3,
        count: 2,
        after: true,
    };
    change(&mut doc, |doc| {
        doc.edit_table(id, &code).unwrap();
        let texts = [(1, 4, "Notes".to_owned()), (4, 4, "Oak".to_owned())];
        doc.set_table_cells(id, &texts, false).unwrap();
        doc.edit_table(id, &TableEdit::RemoveColumns(0, 1)).unwrap();
    });
    let config = doc.block_table(id).unwrap();
    let fields: Vec<_> = config.columns.iter().map(|c| c.field).collect();
    assert_eq!(
        fields[..5],
        [
            BlockField::Picture,
            BlockField::Code,
            BlockField::Text(1),
            BlockField::Text(2),
            BlockField::Type,
        ]
    );
    assert_eq!(widths(&doc)[1..4], [before[3]; 3]);
    assert_eq!(widths(&doc)[4..], before[4..]);
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    let now = says(&doc, id);
    assert!(now[1].starts_with("picture|code|Notes||type"), "{}", now[1]);
    let row = row_of(&doc, id, "<Door-80>");
    assert!(now[row].starts_with("<Door-80>|P2|Oak||Door|each|4"));
}

#[test]
fn only_the_user_s_rows_of_a_table_of_blocks_are_merged() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let row = row_of(&doc, id, "<Window>");
    let own = TableEdit::InsertRows {
        row,
        count: 2,
        after: true,
    };
    change(&mut doc, |doc| {
        doc.edit_table(id, &own).unwrap();
    });
    let cells = [row + 1, 3, row + 2, 6];
    for (cells, how) in [
        ([row, 3, row, 6], MergeHow::All),
        ([row, 3, row + 1, 6], MergeHow::Rows),
        (cells, MergeHow::All),
        (cells, MergeHow::Columns),
    ] {
        let error = doc.edit_table(id, &TableEdit::Merge(cells, how));
        let error = error.unwrap_err().to_string();
        assert!(error.contains("come from the blocks"), "{error}");
    }
    let headings = TableEdit::Unmerge([0, 0, 0, 1]);
    assert!(doc.edit_table(id, &headings).is_err());
    let end = TableEdit::Align {
        cells: [row, 3, row, 3],
        across: Some(crate::CellSide::End),
        up: None,
    };
    change(&mut doc, |doc| {
        doc.edit_table(id, &TableEdit::Merge(cells, MergeHow::Rows))
            .unwrap();
        doc.edit_table(id, &end).unwrap();
        place(doc, "Window", 1);
    });
    let row = row_of(&doc, id, "<Window>");
    let merged = doc.table_grid(id).unwrap().merged;
    for own in [row + 1, row + 2] {
        assert!(merged.contains(&[own, 3, own, 6]));
    }
    assert_eq!(doc.table_cell(id, row, 3).unwrap().alignment, 6);
    let apart = TableEdit::Unmerge([row + 1, 3, row + 1, 3]);
    assert!(doc.edit_table(id, &apart).unwrap());
    let merged = doc.table_grid(id).unwrap().merged;
    assert!(!merged.contains(&[row + 1, 3, row + 1, 6]));
}

#[test]
fn how_cells_look_stays_as_the_table_follows_its_blocks() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let height = doc.table_cell(id, 4, 4).unwrap().height;
    let format = |doc: &mut Document, cells, format| {
        change(doc, |doc| {
            doc.edit_table(id, &TableEdit::Format(cells, format))
                .unwrap();
        });
    };
    let row = row_of(&doc, id, "<Door-80>");
    let amount = [row, 8, row, 8];
    let bold = CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    };
    // The first of the blocks' rows, whose height was once the table's.
    format(&mut doc, [row, 0, row, 8], CellFormat::Height(2.0 * height));
    format(&mut doc, amount, bold);
    format(&mut doc, amount, CellFormat::Fill(Some(Color::Index(2))));
    let before = doc.table_cell(id, row, 8).unwrap();
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    let cell = doc.table_cell(id, row, 8).unwrap();
    assert_ne!(cell.text, before.text);
    assert_eq!(cell.height, 2.0 * height);
    assert!(cell.emphasis.bold);
    assert_eq!(cell.fill, Some(Color::Index(2)));
    let window = row_of(&doc, id, "<Window>");
    assert_eq!(doc.table_cell(id, window, 4).unwrap().height, height);

    // Clear leaves each datum where its column has it.
    let alignment = cell.alignment;
    assert_ne!(alignment, doc.table_cell(id, 1, 8).unwrap().alignment);
    format(&mut doc, amount, CellFormat::Clear);
    let cell = doc.table_cell(id, row, 8).unwrap();
    assert_eq!((cell.alignment, cell.fill), (alignment, None));
    assert!(!cell.emphasis.bold);

    // Their look goes to others and comes from them, but for where each datum
    // goes; what they say is only copied from them.
    let title = Box::new(doc.copy_table_cells(id, [0, 0, 0, 8]).unwrap());
    change(&mut doc, |doc| {
        doc.edit_table(id, &TableEdit::Paint(amount, title))
            .unwrap();
    });
    assert_eq!(doc.table_cell(id, row, 8).unwrap().alignment, alignment);
    let clip = doc.copy_table_cells(id, amount).unwrap();
    assert_eq!(clip.text(), cell.text);
    let on = |cells| TableEdit::Paste(cells, Box::new(clip.clone()));
    let sort = TableEdit::Sort {
        cells: amount,
        descending: false,
    };
    for each in [
        on([window, 8, window, 8]),
        TableEdit::Fill(amount, [window, 8, window, 8]),
        sort,
    ] {
        let error = doc.edit_table(id, &each).unwrap_err().to_string();
        assert!(error.contains("come from the blocks"), "{error}");
    }
    // Under them it is a row of the user's own, and stays as they change.
    let last = doc.table_grid(id).unwrap().rows.len() - 1;
    let below = |doc: &Document| {
        let rows = doc.table_grid(id).unwrap().rows.len() - 1;
        (rows, doc.table_cell(id, rows - 1, 0).unwrap().text)
    };
    let own = format!("{}\nnote", doc.table_cell(id, last - 1, 0).unwrap().text);
    let own = Box::new(crate::CellClip::from_text(&own).unwrap());
    change(&mut doc, |doc| {
        doc.edit_table(id, &TableEdit::Paste([last - 1, 0, last - 1, 0], own))
            .unwrap();
    });
    assert_eq!(below(&doc), (last + 1, "note".to_owned()));

    // Their numbers are written as the blocks' money is.
    let numbers = CellFormat::Number(Some(NumberFormat::default()));
    for each in [numbers.clone(), CellFormat::Decimals(1)] {
        let error = doc
            .edit_table(id, &TableEdit::Format([0, 0, row, 8], each))
            .unwrap_err();
        assert!(
            error
                .to_string()
                .contains("come from the blocks of the drawing"),
            "{error}"
        );
    }
    let last = doc.table(id).unwrap().rows.len();
    let add_row = TableEdit::InsertRows {
        row: last - 1,
        count: 1,
        after: true,
    };
    doc.edit_table(id, &add_row).unwrap();
    doc.edit_table(id, &TableEdit::Format([last, 0, last, 8], numbers))
        .unwrap();
    assert!(doc.table_cell(id, last, 8).unwrap().number.is_some());
}

#[test]
fn formulas_of_the_user_follow_the_rows_and_the_amounts_of_the_blocks() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let last = doc.table(id).unwrap().rows.len();
    let row = row_of(&doc, id, "<Door-80>");
    let door = |row: usize| format!("I{}", row + 1);
    change(&mut doc, |doc| {
        let texts = [
            (last, 4, "Tax".to_owned()),
            (last, 8, format!("=I{last}*0.18")),
        ];
        doc.set_table_cells(id, &texts, true).unwrap();
        let own = TableEdit::InsertRows {
            row,
            count: 1,
            after: true,
        };
        doc.edit_table(id, &own).unwrap();
        let texts = [(row + 1, 8, format!("={}*2", door(row)))];
        doc.set_table_cells(id, &texts, false).unwrap();
    });
    let shown = |doc: &Document, text: &str| {
        let row = row_of(doc, id, text);
        doc.table_cell(id, row, 8).unwrap()
    };
    let typed = |doc: &Document, row: usize| doc.table_cell(id, row, 8).unwrap().text;
    let total: f64 = shown(&doc, "Total").text[2..]
        .replace(',', "")
        .parse()
        .unwrap();
    let tax: f64 = shown(&doc, "Tax").shown.parse().unwrap();
    assert!((tax - total * 0.18).abs() < 1e-6, "{tax} of {total}");
    assert_eq!(typed(&doc, last + 1), format!("=I{}*0.18", last + 1));

    // A new block's row goes in over them, in the same change.
    let mut done = change(&mut doc, |doc| {
        place(doc, "Door-80", 3);
        doc.set_block_data("Tree", &data("A1", "Joinery", "Doors", "", "10"))
            .unwrap();
    });
    let row = row_of(&doc, id, "<Door-80>");
    assert_eq!(typed(&doc, row + 1), format!("={}*2", door(row)));
    let now: f64 = shown(&doc, "Total").text[2..]
        .replace(',', "")
        .parse()
        .unwrap();
    assert!(now > total);
    let tax: f64 = shown(&doc, "Tax").shown.parse().unwrap();
    assert!((tax - now * 0.18).abs() < 1e-6, "{tax} of {now}");
    // Undone, all as it was.
    doc.undo_change(&mut done).unwrap();
    let tax: f64 = shown(&doc, "Tax").shown.parse().unwrap();
    assert!((tax - total * 0.18).abs() < 1e-6);

    // One in its title stays while the table is laid again.
    let write = |doc: &mut Document, text: &str| {
        change(doc, |doc| {
            let texts = [(0, 0, text.to_owned())];
            doc.set_table_cells(id, &texts, false).unwrap();
        });
    };
    write(&mut doc, "=1+1");
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    assert_eq!(doc.table_cell(id, 0, 0).unwrap().text, "=1+1");
    assert_eq!(doc.block_table(id).unwrap().title, "2");
    let mut config = doc.block_table(id).unwrap();
    config.title = "Mine".to_owned();
    doc.set_block_table(id, &config).unwrap();
    assert_eq!(doc.table_cell(id, 0, 0).unwrap().text, "Mine");
    // So does one in a heading.
    let heading = |doc: &Document| doc.table_cell(id, 1, 1).unwrap().text;
    config.columns[1].heading = "2".to_owned();
    doc.set_block_table(id, &config).unwrap();
    doc.set_table_cells(id, &[(1, 1, "=4/2".to_owned())], false)
        .unwrap();
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    assert_eq!(heading(&doc), "=4/2");
    // Nothing is added up where the blocks write, and a total under them is
    // the user's row.
    let sum = |row: usize, last: usize| {
        TableEdit::Total([row, 8, last, 8], crate::formula::CellFunction::Sum)
    };
    let end = doc.table(id).unwrap().rows.len() - 1;
    change(&mut doc, |doc| {
        doc.set_block_data("Door-80", &data("P1", "Joinery", "Doors", "", ""))
            .unwrap();
    });
    let row = row_of(&doc, id, "<Door-80>");
    let empty = (0..9).find(|column| {
        let cell = doc.table_cell(id, row, *column).unwrap();
        let beside = doc.table_numbers_beside(id, row, *column).unwrap();
        *column != 2 && cell.shown.is_empty() && beside.is_some()
    });
    let at = empty.expect("a door with no price");
    let total = TableEdit::Total([row, at, row, at], crate::formula::CellFunction::Sum);
    let error = doc.edit_table(id, &total).unwrap_err().to_string();
    assert!(error.contains("blocks"), "{error}");
    doc.edit_table(id, &sum(row, end)).unwrap();
    assert_eq!(
        typed(&doc, end + 1),
        format!("=SUM(I{}:I{})", row + 1, end + 1)
    );
    change(&mut doc, |doc| {
        place(doc, "Door-80", 1);
    });
    assert!(typed(&doc, end + 1).starts_with("=SUM("));
    // Its columns moved, each formula names its own.
    config.columns.rotate_right(1);
    doc.set_block_table(id, &config).unwrap();
    let row = row_of(&doc, id, "Tax");
    let cell = doc.table_cell(id, row, 0).unwrap();
    assert!(cell.text.starts_with("=A"), "{}", cell.text);
}

#[test]
fn its_own_rows_are_not_numbered_by_hand() {
    let mut doc = drawing();
    let mut config = budget();
    config
        .columns
        .push(BlockColumn::new(BlockField::Text(1), "Mine", 5.0));
    let id = add(&mut doc, config);
    let number = |cells| TableEdit::Number {
        cells,
        heading: "No.".to_owned(),
    };
    let row = row_of(&doc, id, "Door-80");
    let error = doc.edit_table(id, &number([row, 9, row, 9])).unwrap_err();
    assert!(
        error.to_string().contains("numbers its rows itself"),
        "{error}"
    );
    // What comes from the blocks is left as it is.
    let error = doc
        .edit_table(id, &number([row, 3, row + 1, 3]))
        .unwrap_err();
    assert!(error.to_string().contains("no data rows"), "{error}");
}

#[test]
fn its_total_is_put_in_and_taken_out_by_its_configuration() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let totals = doc.table_totals(id).unwrap();
    assert_eq!(totals.total, Some(row_of(&doc, id, "Total")));
    assert!(!totals.subtotals.is_empty());
    let label = || TableEdit::TotalRow(Some("Mine".to_owned()));
    assert!(!doc.edit_table(id, &label()).unwrap());
    let rows = doc.table(id).unwrap().rows.len();
    assert!(doc.edit_table(id, &TableEdit::TotalRow(None)).unwrap());
    assert!(!doc.block_table(id).unwrap().total);
    assert_eq!(doc.table_totals(id).unwrap().total, None);
    assert!(doc.edit_table(id, &label()).unwrap());
    assert_eq!(doc.table(id).unwrap().rows.len(), rows);
    assert_eq!(doc.table_totals(id).unwrap(), totals, "in its own words");
    let sub = TableEdit::Subtotals(None);
    let error = doc.edit_table(id, &sub).unwrap_err().to_string();
    assert!(error.contains("blocks"), "{error}");
    // With no amounts there is nothing to add up.
    let mut config = doc.block_table(id).unwrap();
    config.columns.retain(|c| c.field != BlockField::Amount);
    doc.set_block_table(id, &config).unwrap();
    let error = doc.edit_table(id, &label()).unwrap_err().to_string();
    assert!(error.contains("no numbers"), "{error}");
}

#[test]
fn a_change_of_its_table_style_is_seen_and_kept() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let (said, high) = (says(&doc, id), row_heights(&doc, id));
    let mut wanted = doc.table_style_settings("Standard").unwrap();
    wanted.cells[2].height *= 2.0;
    wanted.cells[2].turn = 0.0;
    doc.change_table_style("Standard", &wanted).unwrap();
    assert_eq!(says(&doc, id), said);
    let now = row_heights(&doc, id);
    assert_eq!(now[..2], high[..2]);
    assert!(now[2..].iter().zip(&high[2..]).all(|(now, was)| now > was));
    // The rows of new blocks are as those there are.
    change(&mut doc, |doc| {
        block(doc, "Chair", (40.0, 40.0), BlockData::default());
        place(doc, "Chair", 1);
    });
    assert_eq!(row_heights(&doc, id).len(), now.len() + 1);
    let height = |row| doc.table_cell(id, row, 1).unwrap().height;
    let last = now.len() - 1;
    assert_eq!((height(2), height(last)), (9.0, 9.0));
}

fn row_heights(doc: &Document, id: EntityId) -> Vec<f64> {
    let table = doc.table_of_cells(id).unwrap();
    table.rows.iter().map(|row| row.height).collect()
}

#[test]
fn for_a_spreadsheet_a_picture_is_an_empty_cell() {
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let (out, texts) = (doc.table_out(id).unwrap(), doc.table_texts(id).unwrap());
    let mut pictures = 0;
    for (row, cells) in texts.iter().enumerate() {
        for (column, cell) in cells.iter().enumerate() {
            let alone = doc.table_cell(id, row, column).unwrap();
            assert_eq!(cell.hold, alone.hold, "{row} {column}");
            if cell.block.is_some() {
                pictures += 1;
                assert_eq!(out[row][column].text, "", "{row} {column}");
            }
        }
    }
    assert!(pictures > 0 && texts.iter().flatten().any(|cell| cell.hold.is_some()));
}

#[test]
fn rules_follow_the_blocks() {
    use crate::table_rules::tests::{give, says};
    let mut doc = drawing();
    let id = add(&mut doc, budget());
    let laid = doc.laid_now(id).unwrap();
    let of = |laid: &Laid, name: &str| {
        let key = format!("block:{name}");
        let found = laid.rows.iter().position(|row| *row == key);
        found.unwrap_or_else(|| panic!("{:?}", laid.rows)) + 1
    };
    let (first, last) = (of(&laid, "Door-80"), of(&laid, "Window"));
    let all = format!("filled|cells=I{}:I{}|bold=1", 3, laid.rows.len());
    let one = format!("formula|cells=I{last}|value==G{last}>1|bold=1");
    let doors = format!(
        "formula|cells=A{first}:A{}|value==G{first}>1|bold=1",
        of(&laid, "Door-100")
    );
    give(&mut doc, id, &[&all, &one, &doors]);

    // One more door, the first of them: the rows under it go down.
    block(
        &mut doc,
        "Door-070",
        (70.0, 80.0),
        data("P00", "Joinery", "Doors", "Door", "99"),
    );
    change(&mut doc, |doc| {
        place(doc, "Door-070", 1);
    });
    let laid = doc.laid_now(id).unwrap();
    let now = says(&doc, id);
    let last = of(&laid, "Window");
    assert_eq!(now[1], format!("I{last} =G{last}>1"));
    assert_eq!(now[0], format!("I3:I{}", laid.rows.len()));
    let doors = ["Door-100", "Door-80", "Door-070"].map(|name| of(&laid, name));
    assert!(doors[2] < doors[1]);
    let (top, bottom) = (doors.iter().min().unwrap(), doors.iter().max().unwrap());
    assert_eq!(now[2], format!("A{top}:A{bottom} =G{top}>1"));

    // A column of its own put before, and a row taken out.
    let count = 1;
    let put = TableEdit::InsertColumns {
        column: 0,
        count,
        after: false,
    };
    doc.edit_table(id, &put).unwrap();
    assert_eq!(says(&doc, id)[1], format!("J{last} =H{last}>1"));
    let last = last - 1;
    doc.edit_table(id, &TableEdit::RemoveRows(last, last))
        .unwrap();
    assert_eq!(says(&doc, id).len(), 2);

    // A row of its own, under the header.
    let put = TableEdit::InsertRows {
        row: 1,
        count: 1,
        after: true,
    };
    doc.edit_table(id, &put).unwrap();
    give(
        &mut doc,
        id,
        &["filled|cells=B3|bold=1", "filled|cells=B5|bold=1"],
    );
    doc.edit_table(id, &TableEdit::RemoveRows(2, 2)).unwrap();
    assert_eq!(says(&doc, id), ["B4"]);
}

#[test]
fn a_rule_reaches_the_blocks_that_come_at_its_ends() {
    let old = ["title", "header", "block:b", "block:c", "total:all"].map(str::to_owned);
    let line = |key: &str| Line {
        key: key.to_owned(),
        group: String::new(),
        kind: LineKind::Title,
    };
    let lines: Vec<Line> = [
        "title",
        "header",
        "block:a",
        "block:b",
        "block:c",
        "block:d",
        "total:all",
    ]
    .map(line)
    .into();
    let row = |old: Option<usize>, line: usize| (old, Some(line));
    let rows = [
        row(Some(0), 0),
        row(Some(1), 1),
        row(None, 2),
        row(Some(2), 3),
        row(Some(3), 4),
        row(None, 5),
        row(Some(4), 6),
    ];
    let to = |first, last| reach(&old, &lines, &rows, (first, last));
    assert_eq!(to(3, 4), (2, 5));
    // Of the first ones alone, or the last ones; and of no block.
    assert_eq!((to(3, 3), to(4, 4)), ((2, 3), (4, 5)));
    assert_eq!((to(1, 1), to(6, 6)), ((1, 1), (6, 6)));
    // The last one went, and another came.
    let rows = [
        row(Some(0), 0),
        row(Some(1), 1),
        row(Some(2), 3),
        row(None, 5),
    ];
    assert_eq!(reach(&old, &lines, &rows, (2, 2)), (2, 3));
    // Nothing under them.
    let rows = [
        row(Some(0), 0),
        row(Some(1), 1),
        row(Some(2), 3),
        row(Some(3), 4),
        row(None, 5),
    ];
    assert_eq!(reach(&old[..4], &lines, &rows, (3, 3)), (3, 4));
}
