//! Tests of the user's lists of values (a submodule of `value_lists`).

use acadrust::objects::{ObjectType, XRecordValue};
use arq_geometry::{Line, Point2};

use super::{LISTS_KEY, ListValue, ValueChange, ValueList};
use crate::block_data::BlockData;
use crate::document::Document;
use crate::entity::PlanGeometry;
use crate::error::{DocumentError, DocumentResult};

/// A drawing with blocks MESA, SILLA and SOFA, of these materials.
fn drawing() -> Document {
    let mut doc = Document::new();
    for (x, (name, material)) in [("MESA", "mdf"), ("SILLA", "Cedro"), ("SOFA", "Tela")]
        .into_iter()
        .enumerate()
    {
        let p = |y: f64| Point2::new(x as f64, y).unwrap();
        let layer = doc.current_layer().id();
        let line = PlanGeometry::new(Line::new(p(0.0), p(1.0)).unwrap().into());
        let id = doc.add_entity(line, layer).unwrap();
        doc.create_block(name, p(0.0), &[id]).unwrap();
        doc.set_block_data(name, &of(material)).unwrap();
    }
    doc
}

fn of(material: &str) -> BlockData {
    BlockData {
        material: material.to_owned(),
        ..BlockData::default()
    }
}

fn values(texts: &[&str]) -> Vec<ListValue> {
    let value = |t: &&str| ListValue {
        text: (*t).to_owned(),
        ..ListValue::default()
    };
    texts.iter().map(value).collect()
}

/// The materials' list, closed.
fn materials() -> ValueList {
    ValueList {
        name: "Materiales".to_owned(),
        fields: vec!["material".to_owned()],
        values: values(&["MDF", "Cedro"]),
        ..ValueList::default()
    }
}

fn full() -> ValueList {
    ValueList {
        name: "acabados".to_owned(),
        fields: vec!["model".to_owned(), "supplier".to_owned()],
        others: true,
        alphabetical: true,
        required: true,
        values: vec![
            ListValue {
                text: "Látex".to_owned(),
                code: "PL".to_owned(),
                description: "Pintura, 2 manos".to_owned(),
                ..ListValue::default()
            },
            ListValue {
                text: "Piedra".to_owned(),
                description: "Enchape".to_owned(),
                ..ListValue::default()
            },
        ],
        ..ValueList::default()
    }
}

fn change(block: &str, to: &str) -> ValueChange {
    ValueChange {
        block: block.to_owned(),
        field: "material".to_owned(),
        to: to.to_owned(),
    }
}

fn material(doc: &Document, block: &str) -> String {
    doc.block_data(block).unwrap().unwrap_or_default().material
}

fn why<T: std::fmt::Debug>(result: DocumentResult<T>) -> String {
    match result {
        Err(DocumentError::InvalidBlockData(why)) => why,
        other => panic!("{other:?}"),
    }
}

#[test]
fn a_drawing_keeps_its_lists_by_name_with_an_id_each() {
    let mut doc = drawing();
    assert!(doc.value_lists().is_empty());
    doc.set_value_lists(&[materials(), full()], &[]).unwrap();
    let lists = doc.value_lists();
    let names: Vec<_> = lists.iter().map(|l| (&*l.name, &*l.id)).collect();
    assert_eq!(names, [("acabados", "2"), ("Materiales", "1")]);
    let mut given = full();
    given.id = "2".to_owned();
    assert_eq!(lists[0], given);
    assert_eq!(doc.list_of_field("supplier"), Some(given));
    assert_eq!(doc.list_of_field("category"), None);
    // Renamed it is the same list; one removed is gone, and its id not taken
    // in the same step.
    let mut renamed = lists[0].clone();
    renamed.name = "Terminados".to_owned();
    let new = ValueList {
        name: "Nueva".to_owned(),
        ..ValueList::default()
    };
    doc.set_value_lists(&[renamed.clone(), new], &[]).unwrap();
    let lists = doc.value_lists();
    assert_eq!((&*lists[0].name, &*lists[0].id), ("Nueva", "3"));
    assert_eq!(lists[1], renamed);
    let kept: Vec<_> = doc.list_records().into_iter().map(|(id, _)| id).collect();
    assert_eq!(kept, ["2", "3"], "nothing left of the one removed");
}

#[test]
fn lists_are_saved_and_read_back_and_a_loss_is_caught() {
    let dir = tempfile::tempdir().unwrap();
    let mut doc = drawing();
    doc.set_value_lists(&[materials(), full()], &[]).unwrap();
    for name in ["lists.dwg", "lists.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert_eq!(back.value_lists(), doc.value_lists(), "{name}");
        assert!(doc.validate_roundtrip(&back).is_empty(), "{name}");
    }
    let mut lost = doc.snapshot();
    lost.write_value_lists(&[]);
    assert_eq!(
        doc.validate_roundtrip(&lost),
        ["the lists of values changed"]
    );
}

#[test]
fn blocks_change_their_values_with_the_lists_all_at_once() {
    let mut doc = drawing();
    doc.set_value_lists(&[materials()], &[]).unwrap();
    assert_eq!(material(&doc, "MESA"), "mdf", "nothing else changes");
    assert_eq!(material(&doc, "SOFA"), "Tela", "one out of the list stays");
    // Two names exchanged; another block's, or field's, is not touched.
    let mut other = of("Tela");
    other.model = "MDF".to_owned();
    doc.set_block_data("SOFA", &other).unwrap();
    let lists = doc.value_lists();
    doc.set_value_lists(&lists, &[change("mesa", "Cedro"), change("SILLA", " MDF ")])
        .unwrap();
    assert_eq!(material(&doc, "MESA"), "Cedro");
    assert_eq!(material(&doc, "SILLA"), "MDF");
    assert_eq!(doc.block_data("SOFA").unwrap(), Some(other));
}

#[test]
fn a_field_takes_only_the_values_of_its_list() {
    let mut doc = drawing();
    doc.set_value_lists(&[materials()], &[]).unwrap();
    let refused = why(doc.set_block_data("MESA", &of("Pino")));
    assert_eq!(refused, "Pino is not in list Materiales");
    assert_eq!(material(&doc, "MESA"), "mdf", "unchanged");
    doc.set_block_data("SILLA", &of(" MDF")).unwrap();
    assert_eq!(material(&doc, "SILLA"), "MDF");
    doc.set_block_data("SILLA", &of("cedro")).unwrap();
    assert_eq!(material(&doc, "SILLA"), "Cedro", "as the list spells it");
    // What it already had, out of the list, stays as the rest is edited.
    let mut more = of("Tela");
    more.model = "Kivik".to_owned();
    doc.set_block_data("SOFA", &more).unwrap();
    assert_eq!(doc.block_data("SOFA").unwrap(), Some(more));
    doc.set_block_data("SOFA", &BlockData::default()).unwrap();
    // With others allowed, any.
    let mut open = doc.value_lists();
    open[0].others = true;
    doc.set_value_lists(&open, &[]).unwrap();
    doc.set_block_data("MESA", &of("Pino")).unwrap();
    assert_eq!(material(&doc, "MESA"), "Pino");
}

#[test]
fn a_required_field_is_emptied_only_with_all_the_data() {
    let mut doc = drawing();
    let mut list = materials();
    list.required = true;
    doc.set_value_lists(&[list], &[]).unwrap();
    let mut without = BlockData {
        model: "N-180".to_owned(),
        ..BlockData::default()
    };
    let refused = why(doc.set_block_data("MESA", &without));
    assert_eq!(refused, "the material is required by list Materiales");
    let code = BlockData {
        code: "M1".to_owned(),
        ..BlockData::default()
    };
    doc.set_block_data("MESA", &code).unwrap();
    assert_eq!(doc.block_data("MESA").unwrap(), Some(code), "all cleared");
    // Never given: its other fields may be filled one by one.
    without.code = "M1".to_owned();
    doc.set_block_data("MESA", &without).unwrap();
}

#[test]
fn what_is_no_list_is_refused_and_changes_nothing() {
    let mut doc = drawing();
    doc.set_value_lists(&[materials()], &[]).unwrap();
    let kept = doc.value_lists();
    let with = |edit: &dyn Fn(&mut ValueList)| {
        let mut list = full();
        edit(&mut list);
        list
    };
    let cases: Vec<(ValueList, &str)> = vec![
        (with(&|l| l.name.clear()), "a list's name is 1 to 255"),
        (with(&|l| l.name.push(' ')), "a list's name is 1 to 255"),
        (with(&|l| l.name = "a\nb".to_owned()), "one line"),
        (
            with(&|l| l.values[0].text.clear()),
            "a list's value is 1 to",
        ),
        (
            with(&|l| l.values[1].text = "LÁTEX".to_owned()),
            "acabados has LÁTEX twice",
        ),
        (with(&|l| l.values[0].code = "x\ty".to_owned()), "the code"),
        (
            with(&|l| l.values[0].description = "x\ny".to_owned()),
            "the description",
        ),
        (
            with(&|l| l.fields = vec!["cost".to_owned()]),
            "no field \"cost\" for a list",
        ),
        (
            with(&|l| l.fields.push("model".to_owned())),
            "has the model twice",
        ),
        (
            with(&|l| l.name = "MATERIALES".to_owned()),
            "two lists named MATERIALES",
        ),
        (
            with(&|l| l.fields.push("material".to_owned())),
            "the material uses two lists: Materiales and acabados",
        ),
        (with(&|l| l.id = "1".to_owned()), "are one"),
        (with(&|l| l.id = "7".to_owned()), "not in the drawing"),
    ];
    for (list, expected) in cases {
        let refused = why(doc.set_value_lists(&[kept[0].clone(), list], &[change("MESA", "X")]));
        assert!(refused.contains(expected), "{refused}");
        assert_eq!(doc.value_lists(), kept);
        assert_eq!(material(&doc, "MESA"), "mdf");
    }
    let mut elsewhere = change("MESA", "b");
    elsewhere.field = "code".to_owned();
    assert!(why(doc.set_value_lists(&kept, &[elsewhere])).contains("no field \"code\""));
    let refused = why(doc.set_value_lists(&kept, &[change("MESA", "a\nb")]));
    assert!(refused.contains("the material is one line"), "{refused}");
    let refused = why(doc.set_value_lists(&kept, &[change("BANCO", "MDF")]));
    assert!(refused.contains("block BANCO has no data"), "{refused}");
}

#[test]
fn a_list_that_does_not_read_stays_and_what_is_unknown_is_kept() {
    let mut doc = drawing();
    doc.set_value_lists(&[materials(), full()], &[]).unwrap();
    let records = doc.list_records();
    let edit = |doc: &mut Document, id: &str, edit: &dyn Fn(&mut acadrust::objects::XRecord)| {
        let handle = records.iter().find(|(k, _)| k == id).unwrap().1;
        let Some(ObjectType::XRecord(x)) = doc.cad_mut().objects.get_mut(&handle) else {
            panic!("no list {id}");
        };
        edit(x);
    };
    // The materials' damaged; the finishes' by a later version.
    edit(&mut doc, "1", &|x| x.entries.truncate(2));
    edit(&mut doc, "2", &|x| {
        x.add_string(1, "color");
        x.add_string(300, "red");
    });
    let mut lists = doc.value_lists();
    assert_eq!(lists.len(), 1, "left out");
    // Read, but no list: a value twice.
    let mut twice = doc.snapshot();
    edit(&mut twice, "2", &|x| {
        x.add_string(1, "value");
        x.add_string(300, "PIEDRA");
    });
    assert!(twice.value_lists().is_empty());
    lists[0].name = "Terminados".to_owned();
    let another = ValueList {
        name: "Otra".to_owned(),
        ..ValueList::default()
    };
    lists.push(another);
    doc.set_value_lists(&lists, &[]).unwrap();
    let ids: Vec<_> = doc.value_lists().into_iter().map(|l| l.id).collect();
    assert_eq!(ids, ["3", "2"], "the damaged one's is not taken");
    assert!(doc.list_records().iter().any(|(id, _)| id == "1"));
    let handle = records.iter().find(|(k, _)| k == "2").unwrap().1;
    let kept = doc.list_record(handle).unwrap();
    let has = |text: &str| {
        kept.entries
            .iter()
            .any(|e| matches!(&e.value, XRecordValue::String(s) if s == text))
    };
    assert!(has("color") && has("red") && has("Terminados"));
    assert_eq!(doc.value_lists()[1].values, full().values);
}

#[test]
fn equal_lists_write_nothing() {
    let mut doc = drawing();
    doc.set_value_lists(&[], &[]).unwrap();
    let root = doc.cad().header.named_objects_dict_handle;
    let Some(ObjectType::Dictionary(d)) = doc.cad().objects.get(&root) else {
        panic!("no root");
    };
    assert!(d.get(LISTS_KEY).is_none());
}

fn under(parent: &str, texts: &[&str]) -> Vec<ListValue> {
    let mut found = values(texts);
    for value in &mut found {
        value.parent = parent.to_owned();
    }
    found
}

/// Types under subcategories under categories, as the user gave them. The
/// types come before what they depend on, by name and as they are given.
fn chain() -> Vec<ValueList> {
    let list = |name: &str, field: &str, parent: &str, values: Vec<Vec<ListValue>>| ValueList {
        name: name.to_owned(),
        fields: vec![field.to_owned()],
        parent: parent.to_owned(),
        values: values.concat(),
        ..ValueList::default()
    };
    vec![
        list(
            "Clases",
            "type",
            "subcategorías",
            vec![
                under("Interiores", &["Batiente", "Corrediza"]),
                under("Exteriores", &["Batiente"]),
            ],
        ),
        list(
            "Subcategorías",
            "subcategory",
            "Familias",
            vec![
                under("Puertas", &["Interiores", "Exteriores"]),
                under("Ventanas", &["Fijas"]),
                values(&["Otras"]),
            ],
        ),
        list(
            "Familias",
            "category",
            "",
            vec![values(&["Puertas", "Ventanas"])],
        ),
    ]
}

fn placed(category: &str, subcategory: &str, kind: &str) -> BlockData {
    BlockData {
        category: category.to_owned(),
        subcategory: subcategory.to_owned(),
        kind: kind.to_owned(),
        ..BlockData::default()
    }
}

#[test]
fn a_list_depends_on_another_whatever_its_name() {
    let dir = tempfile::tempdir().unwrap();
    let mut doc = drawing();
    doc.set_value_lists(&chain(), &[]).unwrap();
    let mut lists = doc.value_lists();
    let above: Vec<_> = lists.iter().map(|l| (&*l.name, &*l.parent)).collect();
    assert_eq!(
        above,
        [
            ("Clases", "Subcategorías"),
            ("Familias", ""),
            ("Subcategorías", "Familias"),
        ]
    );
    assert_eq!(lists[0].values, chain()[0].values);
    // The file has its id, so another name is only said once.
    lists[1].name = "Rubros".to_owned();
    lists[2].parent = "RUBROS".to_owned();
    lists[2].library = "abc".to_owned();
    doc.set_value_lists(&lists, &[]).unwrap();
    assert_eq!(doc.value_lists()[2].parent, "Rubros");
    for name in ["chain.dwg", "chain.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert_eq!(back.value_lists(), doc.value_lists(), "{name}");
        assert_eq!(back.list_of_field("subcategory").unwrap().library, "abc");
    }
}

#[test]
fn a_field_takes_what_belongs_to_the_one_above() {
    let mut doc = drawing();
    doc.set_value_lists(&chain(), &[]).unwrap();
    let mut set = |data: BlockData| doc.set_block_data("MESA", &data);
    let refused = why(set(placed("Puertas", "Fijas", "")));
    assert_eq!(
        refused,
        "Fijas of list Subcategorías does not belong to Puertas"
    );
    let refused = why(set(placed("", "Fijas", "")));
    assert!(refused.contains("belongs to a value that is not given"));
    assert_eq!(
        why(set(placed("Puertas", "Batiente", ""))),
        "Batiente is not in list Subcategorías"
    );
    set(placed("puertas", "interiores", "corrediza")).unwrap();
    // One left with what is not the new one's is refused, on any level.
    assert!(why(set(placed("Ventanas", "Interiores", ""))).contains("belong to Ventanas"));
    assert!(why(set(placed("Puertas", "Exteriores", "Corrediza"))).contains("to Exteriores"));
    // The same text under another is one of its own; one of none, of all.
    set(placed("Puertas", "Interiores", "Batiente")).unwrap();
    set(placed("Puertas", "Exteriores", "Batiente")).unwrap();
    set(placed("Ventanas", "Otras", "")).unwrap();
    set(placed("", "Otras", "")).unwrap();
    assert_eq!(
        doc.block_data("MESA").unwrap(),
        Some(placed("", "Otras", ""))
    );
}

#[test]
fn what_no_list_has_stays_as_the_one_above_changes() {
    let mut doc = drawing();
    doc.set_block_data("MESA", &placed("Puertas", "Rara", "Batiente"))
        .unwrap();
    doc.set_value_lists(&chain(), &[]).unwrap();
    let both = placed("Ventanas", "Rara", "Batiente");
    doc.set_block_data("MESA", &both).unwrap();
    assert_eq!(doc.block_data("MESA").unwrap(), Some(both));
    // A list that takes others takes them under any value.
    let mut open = doc.value_lists();
    open[2].others = true;
    doc.set_value_lists(&open, &[]).unwrap();
    doc.set_block_data("SILLA", &placed("Ventanas", "Interiores", ""))
        .unwrap();
}

#[test]
fn the_field_above_is_the_nearest_that_uses_the_list() {
    let mut lists = chain();
    lists[2].fields = ["supplier", "category", "model"]
        .map(str::to_owned)
        .to_vec();
    assert_eq!(super::field_above(&lists, "type"), Some("subcategory"));
    assert_eq!(super::field_above(&lists, "subcategory"), Some("category"));
    assert_eq!(super::field_above(&lists, "category"), None);
    assert_eq!(super::field_above(&lists, "material"), None);
    lists[2].fields = ["supplier", "model"].map(str::to_owned).to_vec();
    assert_eq!(super::field_above(&lists, "subcategory"), Some("model"));
    // Two before it: the nearer.
    let mut two = lists.clone();
    two[0].fields.clear();
    two[1].fields = vec!["model".to_owned()];
    two[2].fields = ["type", "category"].map(str::to_owned).to_vec();
    assert_eq!(super::field_above(&two, "model"), Some("type"));
    // In no field, it says nothing: any value of the list is taken.
    lists[2].fields.clear();
    assert_eq!(super::field_above(&lists, "subcategory"), None);
    let mut doc = drawing();
    doc.set_value_lists(&lists, &[]).unwrap();
    doc.set_block_data("MESA", &placed("Lo que sea", "Fijas", ""))
        .unwrap();
}

#[test]
fn what_depends_on_nothing_that_is_there_is_refused() {
    let mut doc = drawing();
    doc.set_value_lists(&chain(), &[]).unwrap();
    let kept = doc.value_lists();
    type Edit<'a> = &'a dyn Fn(&mut Vec<ValueList>);
    let cases: Vec<(Edit, &str)> = vec![
        (
            &|l| drop(l.remove(1)),
            "depends on Familias, which is not there",
        ),
        (&|l| l[1].parent = "Clases".to_owned(), "depends on itself"),
        (
            &|l| l[1].parent = "familias".to_owned(),
            "depends on itself",
        ),
        (
            &|l| drop(l[1].values.remove(0)),
            "belongs to Puertas, which list Familias lacks",
        ),
        (
            &|l| l[1].values[0].parent = "Fijas".to_owned(),
            "belongs to Fijas, but list Familias depends on none",
        ),
        (
            &|l| l[2].values.extend(values(&["fijas"])),
            "Subcategorías has fijas twice",
        ),
        (
            &|l| l[2].values.extend(under("Ventanas", &["otras"])),
            "Subcategorías has otras twice",
        ),
        (
            &|l| l[2].values.extend(under("ventanas", &["Fijas"])),
            "Subcategorías has Fijas twice",
        ),
        (&|l| l[2].library = "a\nb".to_owned(), "the library"),
    ];
    for (edit, expected) in cases {
        let mut lists = kept.clone();
        edit(&mut lists);
        let refused = why(doc.set_value_lists(&lists, &[]));
        assert!(refused.contains(expected), "{refused}");
        assert_eq!(doc.value_lists(), kept);
    }
}

#[test]
fn what_depends_on_a_damaged_list_is_left_out_and_stays() {
    let mut doc = drawing();
    let mut given = chain();
    given.push(materials());
    doc.set_value_lists(&given, &[]).unwrap();
    let whole = doc.snapshot();
    let families = doc.list_of_field("category").unwrap().id;
    let handle = |doc: &Document| {
        let found = doc.list_records().into_iter().find(|(k, _)| *k == families);
        found.unwrap().1
    };
    // One of its values gone, as another program would leave it.
    for cut in ["Puertas", "name"] {
        let mut doc = whole.snapshot();
        let at = handle(&doc);
        let Some(ObjectType::XRecord(x)) = doc.cad_mut().objects.get_mut(&at) else {
            panic!("no list");
        };
        for entry in &mut x.entries {
            if matches!(&entry.value, XRecordValue::String(s) if s == cut) {
                entry.value = XRecordValue::String("otra".to_owned());
            }
        }
        let names: Vec<_> = doc.value_lists().into_iter().map(|l| l.name).collect();
        assert!(!names.iter().any(|n| n == "Subcategorías" || n == "Clases"));
        assert!(names.iter().any(|n| n == "Materiales"));
        let lists = doc.value_lists();
        doc.set_value_lists(&lists[..0], &[]).unwrap();
        let left = doc.list_records().len();
        assert_eq!(left, 4 - lists.len(), "those that do not read stay");
    }
}
