use acadrust::EntityType;

use super::*;
use crate::cell_text::{NumberFormat, NumberKind};
use crate::error::DocumentResult;
use crate::table_edit::tests::{change, drawing, edit, fails, read_back, says, table, write};
use crate::table_edit::{CellBox, MergeHow, TableEdit};
use crate::table_format::CellFormat;
use crate::table_lists::CellList;

/// The table of `table_edit_tests` with the products of its first two
/// columns in the third one, and their sum in a row of its own.
///
/// ```text
/// T
/// A B C
/// 1 2 2     =A3*B3
/// 4 5 20    =A4*B4
/// . . 22    =SUM(C3:C4)
/// ```
fn products() -> (Document, EntityId) {
    let (mut doc, id) = drawing();
    let texts = [
        (2, 2, "=a3 * b3".to_owned()),
        (3, 2, "=A4*B4".to_owned()),
        (4, 2, "=sum(C3:C4)".to_owned()),
    ];
    doc.set_table_cells(id, &texts, true).unwrap();
    (doc, id)
}

fn typed(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    doc.table_cell(id, row, column).unwrap().text
}

fn shows(doc: &Document, id: EntityId, row: usize, column: usize) -> String {
    let shown = doc.table_cell(id, row, column).unwrap().shown;
    let own = lifted(doc.cad(), table(doc, id)).rows[row].cells[column]
        .text_value()
        .to_owned();
    assert_eq!(own, shown);
    shown
}

fn fields(doc: &Document) -> Vec<&Field> {
    let mut fields: Vec<&Field> = doc
        .cad()
        .objects
        .values()
        .filter_map(|object| match object {
            ObjectType::Field(field) => Some(&**field),
            _ => None,
        })
        .collect();
    fields.sort_by_key(|field| field.handle);
    fields
}

/// How many fields the drawing lists.
fn listed(doc: &Document) -> usize {
    let lists = doc.cad().objects.values().map(|object| match object {
        ObjectType::FieldList(list) => list.fields.len(),
        _ => 0,
    });
    lists.sum()
}

fn money() -> NumberFormat {
    NumberFormat {
        kind: NumberKind::Currency,
        decimals: 2,
        thousands: true,
        before: "$ ".to_owned(),
        after: String::new(),
    }
}

fn format(doc: &mut Document, id: EntityId, cells: CellBox, format: NumberFormat) {
    let format = CellFormat::Number(Some(format));
    edit(doc, id, TableEdit::Format(cells, format));
}

#[test]
fn a_cell_shows_what_its_formula_gives_and_follows_what_it_names() {
    let (mut doc, id) = products();
    assert_eq!(says(&doc, id)[2..], ["1 2 2", "4 5 20", ". . 22"]);
    assert_eq!(typed(&doc, id, 2, 2), "=A3*B3");
    assert_eq!(typed(&doc, id, 4, 2), "=SUM(C3:C4)");
    assert_eq!(doc.table_cell(id, 2, 2).unwrap().hold, None);
    write(&mut doc, id, 2, 0, "10");
    assert_eq!(says(&doc, id)[2..], ["10 2 20", "4 5 20", ". . 40"]);
    // The same formula, written otherwise, changes nothing.
    let same = [(2, 2, " = A3*B3".to_owned())];
    assert!(!doc.set_table_cells(id, &same, false).unwrap());
    // What it says is no longer one.
    write(&mut doc, id, 2, 2, "7");
    assert_eq!(says(&doc, id)[2..], ["10 2 7", "4 5 20", ". . 27"]);
    write(&mut doc, id, 2, 2, "");
    assert_eq!(says(&doc, id)[2..], ["10 2 .", "4 5 20", ". . 20"]);
    write(&mut doc, id, 2, 0, "x");
    write(&mut doc, id, 2, 2, "=A3*B3");
    assert_eq!(says(&doc, id)[2..], ["x 2 ####", "4 5 20", ". . ####"]);
}

#[test]
fn a_formula_is_worked_out_after_those_it_needs_and_never_needs_itself() {
    let (mut doc, id) = drawing();
    let texts = [
        (2, 0, "=B3+1".to_owned()),
        (2, 1, "=C3+1".to_owned()),
        (2, 2, "=A4+1".to_owned()),
    ];
    doc.set_table_cells(id, &texts, false).unwrap();
    assert_eq!(says(&doc, id)[2], "7 6 5");
    write(&mut doc, id, 3, 0, "=A3");
    assert_eq!(says(&doc, id)[2..], ["#### #### ####", "#### 5 6"]);
    write(&mut doc, id, 3, 0, "=COUNT(A3:C3)");
    assert_eq!(says(&doc, id)[3], "#### 5 6");
    write(&mut doc, id, 3, 0, "2");
    assert_eq!(says(&doc, id)[2..], ["5 4 3", "2 5 6"]);
    write(&mut doc, id, 3, 0, "=A4");
    assert_eq!(says(&doc, id)[3], "#### 5 6");
    // Past its end there is nothing to name.
    write(&mut doc, id, 3, 0, "=A9");
    write(&mut doc, id, 3, 1, "=SUM(C3:C9)");
    assert_eq!(says(&doc, id)[3], "#### #### 6");
}

#[test]
fn what_is_no_formula_is_kept_to_be_put_right() {
    let (mut doc, id) = drawing();
    write(&mut doc, id, 2, 0, "=ROOF(B3\n)");
    assert_eq!(shows(&doc, id, 2, 0), "####");
    assert_eq!(typed(&doc, id, 2, 0), "=ROOF(B3 )");
    assert!(fields(&doc).is_empty(), "AutoCAD could not work it out");
    // It is no text a list takes.
    let list = TableEdit::List([2, 0, 2, 0], CellList::Mark("1.".to_owned()));
    assert!(fails(&mut doc, id, list).contains("only texts"));
    // Alone it is a text.
    write(&mut doc, id, 2, 1, "=");
    assert_eq!(shows(&doc, id, 2, 1), "=");
    let long = format!("=1{}", "+1".repeat(MOST_LETTERS));
    write(&mut doc, id, 2, 1, &long);
    assert_eq!(shows(&doc, id, 2, 1), long);
    // Changed by another program, it is that program's.
    change(&mut doc, id, |t| t.rows[2].cells[0].set_text("8"));
    assert_eq!(typed(&doc, id, 2, 0), "8");
    write(&mut doc, id, 2, 2, "=A3");
    assert_eq!(shows(&doc, id, 2, 2), "8");
}

#[test]
fn what_it_gives_has_ten_figures_or_the_cell_s_format() {
    let (mut doc, id) = products();
    write(&mut doc, id, 2, 2, "=2/3");
    assert_eq!(shows(&doc, id, 2, 2), "0.6666666667");
    format(&mut doc, id, [2, 2, 4, 2], money());
    assert_eq!(shows(&doc, id, 2, 2), "$ 0.67");
    assert_eq!(shows(&doc, id, 4, 2), "$ 20.67");
    assert_eq!(typed(&doc, id, 4, 2), "=SUM(C3:C4)");
    // It is worked out with all of its figures.
    write(&mut doc, id, 3, 2, "=C3*3000000");
    assert_eq!(shows(&doc, id, 3, 2), "$ 2,000,000.00");
    let percent = NumberFormat {
        kind: NumberKind::Percent,
        after: "%".to_owned(),
        ..NumberFormat::default()
    };
    write(&mut doc, id, 3, 2, "=1/4");
    format(&mut doc, id, [3, 2, 3, 2], percent);
    assert_eq!(shows(&doc, id, 3, 2), "25%");
    assert_eq!(typed(&doc, id, 3, 2), "=1/4");
    let more = CellFormat::Decimals(1);
    edit(&mut doc, id, TableEdit::Format([3, 2, 3, 2], more));
    assert_eq!(shows(&doc, id, 3, 2), "25.0%");
    let sums = doc.table_sums(id, [2, 2, 3, 2]).unwrap();
    assert_eq!((sums.numbers, sums.sum.as_str()), (2, "$ 0.92"));
    // With none, as at first.
    edit(
        &mut doc,
        id,
        TableEdit::Format([2, 2, 4, 2], CellFormat::Number(None)),
    );
    assert_eq!(shows(&doc, id, 2, 2), "0.6666666667");
    assert_eq!(shows(&doc, id, 3, 2), "0.25");
    let bold = CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    };
    edit(&mut doc, id, TableEdit::Format([3, 2, 3, 2], bold));
    write(&mut doc, id, 3, 2, "=1/8");
    let cell = doc.table_cell(id, 3, 2).unwrap();
    assert_eq!((cell.shown.as_str(), cell.emphasis.bold), ("0.125", true));
    assert_eq!(cell.text, "=1/8");
}

#[test]
fn rows_and_columns_put_in_or_taken_out_leave_formulas_on_their_cells() {
    let (mut doc, id) = products();
    let rows = |row: usize, count: usize, after: bool| TableEdit::InsertRows { row, count, after };
    edit(&mut doc, id, rows(2, 2, true));
    assert_eq!(typed(&doc, id, 2, 2), "=A3*B3");
    assert_eq!(typed(&doc, id, 5, 2), "=A6*B6");
    assert_eq!(typed(&doc, id, 6, 2), "=SUM(C3:C6)");
    write(&mut doc, id, 3, 2, "100");
    assert_eq!(shows(&doc, id, 6, 2), "122");
    let columns = TableEdit::InsertColumns {
        column: 0,
        count: 1,
        after: false,
    };
    edit(&mut doc, id, columns);
    assert_eq!(typed(&doc, id, 2, 3), "=B3*C3");
    assert_eq!(typed(&doc, id, 6, 3), "=SUM(D3:D6)");
    edit(&mut doc, id, TableEdit::RemoveColumns(0, 0));
    edit(&mut doc, id, TableEdit::RemoveRows(3, 5));
    assert_eq!(typed(&doc, id, 3, 2), "=SUM(C3:C3)");
    assert_eq!(shows(&doc, id, 3, 2), "2");
    edit(&mut doc, id, TableEdit::RemoveColumns(1, 1));
    assert_eq!(typed(&doc, id, 2, 1), "=A3*#REF!");
    assert_eq!(says(&doc, id)[2..], ["1 ####", ". ####"]);
    // A total with nothing left goes; another formula stays, and says it.
    write(&mut doc, id, 3, 0, "=A3+1");
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(typed(&doc, id, 2, 0), "=#REF!+1");
    write(&mut doc, id, 2, 0, "");
}

#[test]
fn what_merged_cells_say_is_followed_where_it_goes() {
    let (mut doc, id) = products();
    // What the first cell of a merged range says goes to the next one left.
    edit(&mut doc, id, TableEdit::Merge([2, 0, 3, 0], MergeHow::All));
    write(&mut doc, id, 3, 2, "=A3*B4");
    assert_eq!(shows(&doc, id, 3, 2), "5");
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!(typed(&doc, id, 2, 2), "=A3*B3");
    assert_eq!(says(&doc, id)[2..], ["1 5 5", ". . 5"]);
    // One gathered from a cell that was not the first.
    write(&mut doc, id, 2, 0, "");
    write(&mut doc, id, 3, 2, "=B3");
    edit(&mut doc, id, TableEdit::Merge([2, 0, 2, 1], MergeHow::All));
    assert_eq!(typed(&doc, id, 3, 2), "=A3");
    assert_eq!(shows(&doc, id, 3, 2), "5");
}

#[test]
fn sorted_rows_take_their_formulas_with_them() {
    let (mut doc, id) = products();
    let sort = |cells: CellBox, descending: bool| TableEdit::Sort { cells, descending };
    edit(&mut doc, id, sort([2, 2, 3, 2], true));
    assert_eq!(says(&doc, id)[2..], ["4 5 20", "1 2 2", ". . 22"]);
    assert_eq!(typed(&doc, id, 2, 2), "=A3*B3");
    assert_eq!(typed(&doc, id, 3, 2), "=A4*B4");
    assert_eq!(typed(&doc, id, 4, 2), "=SUM(C3:C4)");
    // One of a cell elsewhere goes on naming it; a range of one row, too.
    write(&mut doc, id, 4, 0, "=A3");
    write(&mut doc, id, 4, 1, "=SUM(A3:B3)");
    edit(&mut doc, id, sort([2, 0, 3, 0], false));
    assert_eq!(says(&doc, id)[2..], ["1 2 2", "4 5 20", "4 9 22"]);
    assert_eq!(typed(&doc, id, 4, 1), "=SUM(A4:B4)");
}

#[test]
fn copied_formulas_name_the_cells_as_far_from_them() {
    let (mut doc, id) = products();
    write(&mut doc, id, 3, 2, "9");
    edit(&mut doc, id, TableEdit::Fill([2, 2, 2, 2], [2, 2, 3, 2]));
    assert_eq!(typed(&doc, id, 3, 2), "=A4*B4");
    assert_eq!(shows(&doc, id, 3, 2), "20");
    write(&mut doc, id, 2, 2, "=$A$3+$A4+A$4+A4");
    let clip = Box::new(doc.copy_table_cells(id, [2, 2, 2, 2]).unwrap());
    assert_eq!(clip.text(), "13", "other programs are given what it gives");
    edit(&mut doc, id, TableEdit::Paste([3, 1, 3, 1], clip.clone()));
    assert_eq!(typed(&doc, id, 3, 1), "=$A$3+$A5+#REF!+#REF!");
    // Cut, it goes on naming the same ones.
    edit(
        &mut doc,
        id,
        TableEdit::Paste([3, 0, 3, 0], Box::new(clip.cut())),
    );
    assert_eq!(typed(&doc, id, 3, 0), "=$A$3+$A4+A$4+A4");
    // In another drawing it is one too, of that table.
    let (mut other, there) = drawing();
    edit(&mut other, there, TableEdit::Paste([2, 2, 2, 2], clip));
    assert_eq!(typed(&other, there, 2, 2), "=$A$3+$A4+A$4+A4");
    assert_eq!(shows(&other, there, 2, 2), "13");
    assert_eq!(fields(&other).len(), 2);
    // Typed in another program, a text may be one.
    let text = Box::new(crate::table_clip::CellClip::from_text("2\t=A3+1").unwrap());
    edit(&mut other, there, TableEdit::Paste([2, 0, 2, 0], text));
    assert_eq!(says(&other, there)[2], "2 3 14");
}

#[test]
fn it_is_a_field_as_autocad_s_and_only_what_changes_does() {
    let (mut doc, id) = products();
    let first = fields(&doc);
    assert_eq!((first.len(), listed(&doc)), (6, 6));
    let (outer, inner) = (first[0], first[1]);
    assert_eq!(outer.owner, handle(id));
    assert_eq!(outer.child_fields, [inner.handle]);
    assert_eq!(
        (outer.evaluator_id.as_str(), outer.code.as_str()),
        ("_text", MARK)
    );
    assert_eq!(inner.owner, outer.handle);
    assert_eq!(inner.evaluator_id, "AcExpr");
    assert_eq!(inner.code, "\\AcExpr (A3*B3)");
    assert_eq!(
        (inner.value.numeric_value, inner.value_string.as_str()),
        (2.0, "2")
    );
    assert_eq!(first[5].code, "\\AcExpr (Sum(C3:C4))");
    let cell = &table(&doc, id).rows[2].cells[2];
    assert_eq!(cell.contents[0].field_handle, Some(outer.handle));
    assert_eq!(cell.contents[0].content_type, TableCellContentType::Field);
    assert!(cell.custom_data_items.is_empty());
    assert_eq!(table(&doc, id).field_handles.len(), 3);
    assert!(doc.cad().classes.contains("FIELD") && doc.cad().classes.contains("FIELDLIST"));

    // They are the same ones while they say the same.
    let handles: Vec<Handle> = first.iter().map(|field| field.handle).collect();
    write(&mut doc, id, 2, 0, "3");
    let now = fields(&doc);
    assert_eq!(now.iter().map(|f| f.handle).collect::<Vec<_>>(), handles);
    assert_eq!(
        (now[1].value.numeric_value, now[1].value_string.as_str()),
        (6.0, "6")
    );
    format(&mut doc, id, [2, 2, 2, 2], money());
    let now = fields(&doc);
    assert_eq!((now.len(), listed(&doc)), (6, 6));
    assert!(
        now.iter()
            .all(|f| f.handle != handles[0] && f.handle != handles[1])
    );
    assert_eq!(
        now[5].code,
        "\\AcExpr (A3*B3) \\f \"%lu2%pr2%th44%ps[$ ,]\""
    );
    assert_eq!(now[5].value.formatted_value, "$ 6.00");
    // They go with what they are of.
    write(&mut doc, id, 2, 2, "6");
    assert_eq!((fields(&doc).len(), listed(&doc)), (4, 4));
    assert_eq!(table(&doc, id).field_handles.len(), 2);
    assert_eq!(table(&doc, id).rows[2].cells[2].value_handle, None);
    edit(&mut doc, id, TableEdit::RemoveRows(3, 3));
    assert_eq!((fields(&doc).len(), listed(&doc)), (2, 2));
    doc.delete_entity(id).unwrap();
    assert_eq!((fields(&doc).len(), listed(&doc)), (0, 0));
}

#[test]
fn undo_brings_back_the_formulas_and_their_fields() {
    let (mut doc, id) = products();
    let before = (table(&doc, id).clone(), fields(&doc).len());
    let mut done = Vec::new();
    let mut step = |doc: &mut Document, f: &dyn Fn(&mut Document) -> DocumentResult<()>| {
        doc.begin_change().unwrap();
        f(doc).unwrap();
        done.push(doc.commit_change().unwrap());
    };
    step(&mut doc, &|doc| {
        let text = [(2, 2, "=1/0".to_owned()), (3, 2, String::new())];
        doc.set_table_cells(id, &text, false).map(|_| ())
    });
    step(&mut doc, &|doc| {
        doc.edit_table(id, &TableEdit::RemoveColumns(0, 0))
            .map(|_| ())
    });
    step(&mut doc, &|doc| doc.delete_entity(id));
    assert!(fields(&doc).is_empty());
    for mut each in done.into_iter().rev() {
        doc.undo_change(&mut each).unwrap();
    }
    assert_eq!(*table(&doc, id), before.0);
    assert_eq!((fields(&doc).len(), listed(&doc)), (before.1, before.1));
    assert_eq!(typed(&doc, id, 2, 2), "=A3*B3");
    write(&mut doc, id, 2, 0, "5");
    assert_eq!(shows(&doc, id, 4, 2), "30");
}

#[test]
fn a_copy_of_a_table_has_fields_of_its_own() {
    let (mut doc, id) = products();
    let copy = doc.copy_entity(id).unwrap();
    assert_eq!((fields(&doc).len(), listed(&doc)), (12, 12));
    write(&mut doc, copy, 2, 0, "100");
    assert_eq!(shows(&doc, copy, 4, 2), "220");
    assert_eq!(shows(&doc, id, 4, 2), "22");
    doc.delete_entity(id).unwrap();
    assert_eq!(fields(&doc).len(), 6);
    assert_eq!(typed(&doc, copy, 4, 2), "=SUM(C3:C4)");
    let own: Vec<Handle> = fields(&doc)
        .iter()
        .filter(|f| f.owner == handle(copy))
        .map(|f| f.handle)
        .collect();
    let mut listed = table(&doc, copy).field_handles.clone();
    listed.sort();
    assert_eq!((listed.len(), &listed), (3, &own));
}

#[test]
fn one_brought_from_the_block_editor_has_its_fields_here() {
    let (mut doc, _) = products();
    let contents: Vec<EntityId> = doc
        .cad()
        .model_space_entities()
        .map(|e| e.as_entity().handle().value())
        .collect();
    let origin = arq_geometry::Point2::new(0.0, 0.0).unwrap();
    doc.create_block("Notes", origin, &contents).unwrap();
    let mut editor = doc.block_editor("Notes").unwrap();
    let id = editor
        .cad()
        .model_space_entities()
        .find(|e| matches!(e, EntityType::Table(_)))
        .map(|e| e.as_entity().handle().value())
        .unwrap();
    let copy = editor.copy_entity(id).unwrap();
    editor.create_block("Inner", origin, &[copy]).unwrap();
    write(&mut editor, id, 2, 0, "7");
    doc.replace_block_contents("Notes", &editor).unwrap();
    for (block, sum) in [("Notes", "34"), ("Inner", "22")] {
        let id = doc
            .cad()
            .entities_in_block(block)
            .find(|e| matches!(e, EntityType::Table(_)))
            .map(|e| e.as_entity().handle().value())
            .unwrap();
        assert_eq!(typed(&doc, id, 4, 2), "=SUM(C3:C4)", "{block}");
        assert_eq!(shows(&doc, id, 4, 2), sum, "{block}");
        for field in fields_of(doc.cad(), table(&doc, id)) {
            let Some(ObjectType::Field(field)) = doc.cad().objects.get(&field) else {
                panic!("{block}: a field of the editor's");
            };
            assert_eq!(field.owner, handle(id));
        }
    }
}

#[test]
fn a_field_two_cells_name_is_of_one_of_them() {
    let (mut doc, id) = products();
    change(&mut doc, id, |t| {
        t.rows[3].cells[2] = t.rows[2].cells[2].clone();
    });
    write(&mut doc, id, 3, 0, "9");
    let of = |doc: &Document, row: usize| table(doc, id).rows[row].cells[2].value_handle;
    assert_eq!(typed(&doc, id, 2, 2), typed(&doc, id, 3, 2));
    assert!(of(&doc, 2).is_some() && of(&doc, 3).is_some());
    assert_ne!(of(&doc, 2), of(&doc, 3));
}

#[test]
fn they_are_read_back_in_every_version() {
    let make = || {
        let (mut doc, id) = products();
        format(&mut doc, id, [4, 2, 4, 2], money());
        write(&mut doc, id, 2, 1, "=ROOF(B3)");
        write(&mut doc, id, 2, 2, "=A3/0");
        write(&mut doc, id, 3, 1, "=2/3");
        (doc, id)
    };
    read_back(make, |doc, id, what| {
        assert_eq!(doc.table_grid(id).unwrap().hold, None, "{what}");
        let cells = [
            (2, 1, "=ROOF(B3)", "####"),
            (2, 2, "=A3/0", "####"),
            (3, 1, "=2/3", "0.6666666667"),
            (3, 2, "=A4*B4", "2.666666667"),
            (4, 2, "=SUM(C3:C4)", "####"),
        ];
        // DWG 2010 and DXF 2007, and later, have a place for what is no
        // formula of AutoCAD's.
        let (version, kind) = what.split_once(" table.").unwrap();
        let whole = version > if kind == "dwg" { "AC1021" } else { "AC1018" };
        for (row, column, text, shown) in cells {
            let text = if whole || row != 2 || column != 1 {
                text
            } else {
                shown
            };
            assert_eq!(typed(doc, id, row, column), text, "{what}");
            assert_eq!(shows(doc, id, row, column), shown, "{what}");
        }
        assert_eq!(fields(doc).len(), 8, "{what}");
        write(doc, id, 2, 2, "=A3/8");
        assert_eq!(shows(doc, id, 4, 2), "$ 2.79", "{what}");
        assert_eq!((fields(doc).len(), listed(doc)), (8, 8), "{what}");
        let cell = doc.table_cell(id, 4, 2).unwrap();
        let after = cell.number.expect(what);
        assert_eq!((after.decimals, after.thousands), (2, true), "{what}");
    });
}

fn totals(doc: &mut Document, id: EntityId, cells: CellBox, function: CellFunction) {
    edit(doc, id, TableEdit::Total(cells, function));
}

#[test]
fn numbers_are_added_up_under_them_or_beside_them() {
    use CellFunction::{Average, Count, Sum};
    let (mut doc, id) = drawing();
    let beside = |doc: &Document, row: usize, column: usize| {
        doc.table_numbers_beside(id, row, column).unwrap()
    };
    // Under several rows, in a new one, below the header it had with them.
    totals(&mut doc, id, [1, 1, 3, 2], Sum);
    assert_eq!(says(&doc, id)[2..], ["1 2 3", "4 5 6", ". 7 9"]);
    assert_eq!(typed(&doc, id, 4, 2), "=SUM(C2:C4)");
    // In the empty one there is, wherever the selection ends.
    totals(&mut doc, id, [2, 0, 3, 0], Average);
    assert_eq!(says(&doc, id)[4], "2.5 7 9");
    assert_eq!(typed(&doc, id, 4, 0), "=AVERAGE(A3:A4)");
    // They are given another function, and nothing else is written.
    totals(&mut doc, id, [4, 0, 4, 2], Count);
    assert_eq!(says(&doc, id)[4], "2 2 2");
    assert_eq!(says(&doc, id).len(), 5);
    edit(&mut doc, id, TableEdit::RemoveRows(4, 4));

    // One row takes what is over each cell, or at its left.
    doc.set_table_cells(id, &[], true).unwrap();
    assert_eq!(beside(&doc, 4, 1), Some([2, 1, 3, 1]));
    totals(&mut doc, id, [4, 0, 4, 2], Sum);
    assert_eq!(typed(&doc, id, 4, 0), "=SUM(A3:A4)");
    assert_eq!(says(&doc, id)[4], "5 7 9");
    write(&mut doc, id, 2, 2, "");
    assert_eq!(beside(&doc, 2, 2), Some([2, 0, 2, 1]));
    assert_eq!(beside(&doc, 2, 1), Some([2, 0, 2, 0]));
    assert_eq!(beside(&doc, 2, 0), None);
    totals(&mut doc, id, [2, 2, 2, 2], Sum);
    assert_eq!(typed(&doc, id, 2, 2), "=SUM(A3:B3)");
    write(&mut doc, id, 4, 2, "=C3*2+SUM(A3:A3)");
    let none = fails(&mut doc, id, TableEdit::Total([4, 2, 4, 2], Sum));
    assert!(
        none.contains("no numbers"),
        "it is more than a total: {none}"
    );
    assert!(doc.table_numbers_beside(id, 9, 0).is_err());

    // A selection that ends in an empty row is written there.
    let rows = TableEdit::InsertRows {
        row: 3,
        count: 1,
        after: true,
    };
    edit(&mut doc, id, rows);
    totals(&mut doc, id, [2, 1, 4, 1], Sum);
    assert_eq!(typed(&doc, id, 4, 1), "=SUM(B3:B4)");
    assert_eq!(says(&doc, id).len(), 6);
    // Under it another row has something: they go between, and a column with
    // no numbers has none.
    write(&mut doc, id, 2, 0, "x");
    write(&mut doc, id, 3, 0, "y");
    totals(&mut doc, id, [2, 0, 3, 1], Sum);
    assert_eq!(says(&doc, id).len(), 7);
    assert_eq!(typed(&doc, id, 4, 0), "");
    assert_eq!(typed(&doc, id, 4, 1), "=SUM(B3:B4)");
    assert_eq!(typed(&doc, id, 5, 1), "=SUM(B3:B4)");
}

#[test]
fn formulas_that_name_far_too_many_cells_are_refused() {
    let mut doc = Document::new();
    let id = doc
        .add_table(&crate::table_made::TableSpec {
            insertion: arq_geometry::Point2::new(0.0, 0.0).unwrap(),
            columns: 50,
            column_width: 50.0,
            data_rows: 200,
            row_lines: 1,
            style: None,
            row_kinds: None,
            texts: Vec::new(),
            extras: Default::default(),
        })
        .unwrap();
    let many = format!("=SUM({})", vec!["A1:AX199"; 900].join(","));
    let texts: Vec<_> = (0..12).map(|at| (200, at, many.clone())).collect();
    let error = doc.set_table_cells(id, &texts, false).unwrap_err();
    assert!(error.to_string().contains("too many cells"), "{error}");
    assert!(fields(&doc).is_empty());
}

/// Makes the formula of a cell of table `id` a field as version 2007 keeps
/// AutoCAD's: the cell names it and says nothing.
fn as_autocad(doc: &mut Document, id: EntityId, (row, column): (usize, usize), code: &str) {
    let (outer, inner) = (
        doc.cad_mut().allocate_handle(),
        doc.cad_mut().allocate_handle(),
    );
    let mut value = CellValue::number(378.0);
    value.formatted_value = "$378.00".to_owned();
    let all = vec![
        Field {
            handle: outer,
            owner: handle(id),
            evaluator_id: "_text".to_owned(),
            code: MARK.to_owned(),
            child_fields: vec![inner],
            ..Field::default()
        },
        Field {
            handle: inner,
            owner: outer,
            evaluator_id: "AcExpr".to_owned(),
            code: code.to_owned(),
            value,
            value_string: "$378.00".to_owned(),
            ..Field::default()
        },
    ];
    doc.cad_mut().register_fields(all);
    change(doc, id, |t| {
        let cell = &mut t.rows[row].cells[column];
        cell.contents.clear();
        cell.value_handle = Some(outer);
    });
}

#[test]
fn those_of_autocad_are_read_drawn_and_changed() {
    let (mut doc, id) = drawing();
    as_autocad(&mut doc, id, (2, 2), "\\AcExpr (A3*B3) \\f \"%lu2%ps[$,]\"");
    assert_eq!(doc.table_grid(id).unwrap().hold, None);
    let cell = doc.table_cell(id, 2, 2).unwrap();
    assert_eq!(
        (cell.text.as_str(), cell.shown.as_str()),
        ("=A3*B3", "$378.00")
    );
    // The decimals it leaves to the drawing are said.
    assert_eq!(cell.number.unwrap().decimals, 4);
    let drawn = crate::tables::made_parts(&doc, table(&doc, id)).unwrap().0;
    assert!(drawn.iter().any(|part| match part {
        EntityType::MText(text) => text.value.contains("$378.00"),
        _ => false,
    }));
    let sums = doc.table_sums(id, [2, 2, 2, 2]).unwrap();
    assert_eq!(sums.numbers, 1);
    // Looking at it changes nothing; the first change works it out.
    let same = TableEdit::Merge([2, 0, 2, 1], MergeHow::Columns);
    assert!(doc.edit_table(id, &same).is_err());
    write(&mut doc, id, 2, 0, "100");
    assert_eq!(shows(&doc, id, 2, 2), "$200.0000");
    assert_eq!(fields(&doc).len(), 2);
    // A text that says it twice is not one of ours.
    as_autocad(&mut doc, id, (3, 2), "\\AcExpr (A4*B4)");
    assert_eq!(doc.table_cell(id, 3, 2).unwrap().hold, None);
    let outer = table(&doc, id).rows[3].cells[2].value_handle.unwrap();
    if let Some(ObjectType::Field(field)) = doc.cad_mut().objects.get_mut(&outer) {
        field.code = format!("{MARK} {MARK}");
    }
    let hold = doc.table_cell(id, 3, 2).unwrap().hold;
    assert_eq!(hold, Some(crate::table_cells::CellHold::Field));
}

#[test]
fn a_field_of_another_kind_stays_as_it_is() {
    let (mut doc, id) = products();
    as_autocad(&mut doc, id, (2, 0), "\\AcVar CustomDP.Rooms");
    change(&mut doc, id, |t| {
        t.rows[2].cells[0].contents = vec![acadrust::entities::CellContent::text("12")];
    });
    // Another's formula with what ours does not have.
    as_autocad(&mut doc, id, (3, 0), "\\AcExpr (%<\\_FldIdx 0>%*2)");
    change(&mut doc, id, |t| {
        t.rows[3].cells[0].contents = vec![acadrust::entities::CellContent::text("5")];
    });
    for row in [2, 3] {
        let hold = doc.table_cell(id, row, 0).unwrap().hold;
        assert_eq!(hold, Some(crate::table_cells::CellHold::Field));
    }
    let error = doc.set_table_cells(id, &[(2, 0, "1".to_owned())], false);
    assert!(error.unwrap_err().to_string().contains("it holds a field"));
    // It counts for the others.
    write(&mut doc, id, 2, 1, "3");
    assert_eq!(says(&doc, id)[2..], ["12 3 36", "5 5 25", ". . 61"]);
    let sort = TableEdit::Sort {
        cells: [2, 0, 3, 0],
        descending: false,
    };
    assert!(fails(&mut doc, id, sort).contains("rows with fields"));
    assert_eq!((fields(&doc).len(), listed(&doc)), (10, 10));
    // Its row taken out, it goes.
    edit(&mut doc, id, TableEdit::RemoveRows(2, 2));
    assert_eq!((fields(&doc).len(), listed(&doc)), (6, 6));
}

#[test]
fn one_of_autocad_s_with_more_than_its_table_functions_stays_as_it_is() {
    // Its calculator's are not Excel's: its angles are degrees.
    for code in ["(sin(A3))", "(A3&B3)", "(TRUE)"] {
        let (mut doc, id) = drawing();
        as_autocad(&mut doc, id, (2, 2), &format!("\\AcExpr {code}"));
        let hold = doc.table_cell(id, 2, 2).unwrap().hold;
        assert_eq!(hold, Some(crate::table_cells::CellHold::Field), "{code}");
    }
}

/// The formulas of Autodesk's own drawings: `ARQ_TABLES` holds their paths,
/// separated by `|`. They are read where they are.
#[test]
#[ignore = "needs ARQ_TABLES"]
fn those_of_local_drawings_give_what_autocad_worked_out() {
    let paths = std::env::var("ARQ_TABLES").expect("ARQ_TABLES");
    let mut found = 0;
    for path in paths.split('|') {
        let mut doc = Document::open(path).unwrap();
        let tables: Vec<EntityId> = doc
            .cad()
            .entities()
            .filter(|e| matches!(e, EntityType::Table(_)))
            .map(|e| e.common().handle.value())
            .collect();
        for id in tables {
            let before = lifted(doc.cad(), table(&doc, id)).into_owned();
            let hold = doc.table_grid(id).unwrap().hold;
            let of_table: Vec<(usize, usize)> = (0..before.rows.len())
                .flat_map(|row| (0..before.columns.len()).map(move |column| (row, column)))
                .filter(|(row, column)| formula_of(&before.rows[*row].cells[*column]).is_some())
                .collect();
            if of_table.is_empty() {
                continue;
            }
            let mut after = before.clone();
            calculate(&doc, &mut after).unwrap();
            for (row, column) in &of_table {
                let (a, b) = (
                    &before.rows[*row].cells[*column],
                    &after.rows[*row].cells[*column],
                );
                eprintln!(
                    "{path} {id:X} {hold:?} {} {} -> {}",
                    formula_of(a).unwrap(),
                    a.text_value(),
                    b.text_value()
                );
                assert_eq!(a.text_value(), b.text_value());
                found += 1;
            }
            if hold.is_none() {
                doc.set_table_cells(id, &[(0, 0, "=1".to_owned())], false)
                    .unwrap();
            }
        }
    }
    assert!(found > 0, "no formula was read");
}
