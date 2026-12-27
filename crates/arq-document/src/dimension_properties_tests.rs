use acadrust::entities::Dimension;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use acadrust::{EntityType, Handle};
use arq_geometry::Point2;

use super::DimensionProperty;
use crate::dimension_style::overrides;
use crate::dimensions::DimensionSpec;
use crate::entity::EntityId;
use crate::{Document, DocumentError, MatchSettings};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A horizontal dimension from (0, 0) to (`length`, 30), its line at
/// y = 60, with ISO-25.
fn dimension_of(doc: &mut Document, length: f64) -> EntityId {
    doc.add_dimension(&DimensionSpec {
        aligned: false,
        first: p(0.0, 0.0),
        second: p(length, 30.0),
        location: p(50.0, 60.0),
        rotation: 0.0,
        text: None,
        text_angle: None,
    })
    .unwrap()[0]
}

fn usual(doc: &mut Document) -> EntityId {
    dimension_of(doc, 100.0)
}

fn dimension(doc: &Document, id: EntityId) -> &Dimension {
    match doc.cad().get_entity(Handle::new(id)) {
        Some(EntityType::Dimension(d)) => d,
        other => panic!("not a dimension: {other:?}"),
    }
}

fn block(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let name = dimension(doc, id).base().block_name.clone();
    doc.cad().entities_in_block(&name).cloned().collect()
}

fn text(parts: &[EntityType]) -> &acadrust::MText {
    parts
        .iter()
        .find_map(|e| match e {
            EntityType::MText(m) => Some(m.as_ref()),
            _ => None,
        })
        .expect("a text")
}

fn near(a: (f64, f64), b: (f64, f64)) -> bool {
    (a.0 - b.0).abs() < 1e-6 && (a.1 - b.1).abs() < 1e-6
}

fn has_line(parts: &[EntityType], a: (f64, f64), b: (f64, f64)) -> bool {
    parts.iter().any(|e| match e {
        EntityType::Line(l) => {
            let (s, t) = ((l.start.x, l.start.y), (l.end.x, l.end.y));
            (near(s, a) && near(t, b)) || (near(s, b) && near(t, a))
        }
        _ => false,
    })
}

fn set(doc: &mut Document, id: EntityId, property: DimensionProperty) {
    doc.set_dimension_property(id, &property)
        .unwrap_or_else(|e| panic!("{property:?}: {e}"));
}

/// What dimension `id` draws, its block's arrows included, rounded.
fn drawn(doc: &Document, id: EntityId) -> Vec<String> {
    let shapes = doc.drawing(id).unwrap().into_iter().map(|item| item.shape);
    let mut out: Vec<String> = crate::dimension_arrows::tests::uncovered(shapes.collect())
        .iter()
        .map(|shape| format!("{shape:.6?}"))
        .collect();
    out.sort();
    out
}

fn add_style(doc: &mut Document, style: acadrust::tables::DimStyle) {
    doc.cad_mut().dim_styles.add(style).unwrap();
}

fn iso25(doc: &Document) -> acadrust::tables::DimStyle {
    doc.cad().dim_styles.get("ISO-25").unwrap().clone()
}

#[test]
fn a_dimension_shows_its_style_text_measurement_and_main_variables() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!(props.style, "ISO-25");
    assert_eq!(props.text, None);
    assert!((props.measurement - 100.0).abs() < 1e-9);
    assert!(props.editable);
    assert!((props.scale - 1.0).abs() < 1e-12);
    assert!((props.text_height - 2.5).abs() < 1e-12);
    assert!((props.arrow_size - 2.5).abs() < 1e-12);
    assert_eq!(props.decimals, 2);
    assert_eq!(props.text_above, 1);
    assert_eq!(props.text_movement, 0);
    assert_eq!(props.arrows, [String::new(), String::new()]);
    assert_eq!(props.extension_lines, [true, true]);
    let middle = dimension(&doc, id).base().text_middle_point;
    assert!(near(
        (props.text_position.x(), props.text_position.y()),
        (middle.x, middle.y)
    ));
    assert_eq!(doc.dimension_styles(), vec!["ISO-25", "Standard"]);
    assert!(doc.dimension_properties(9_999_999).is_none());
}

#[test]
fn each_override_is_kept_as_autocad_keeps_it_and_drawn() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    set(&mut doc, id, DimensionProperty::TextHeight(5.0));
    assert!((text(&block(&doc, id)).height - 5.0).abs() < 1e-12);
    set(&mut doc, id, DimensionProperty::ArrowSize(4.0));
    assert!(has_line(&block(&doc, id), (4.0, 60.0), (96.0, 60.0)));
    set(&mut doc, id, DimensionProperty::Scale(2.0));
    assert!(has_line(&block(&doc, id), (8.0, 60.0), (92.0, 60.0)));
    set(&mut doc, id, DimensionProperty::TextAbove(0));
    assert!((text(&block(&doc, id)).insertion_point.y - 60.0).abs() < 1e-9);
    set(&mut doc, id, DimensionProperty::TextMovement(2));
    let ext = |doc: &Document| has_line(&block(doc, id), (0.0, 1.25), (0.0, 62.5));
    assert!(ext(&doc));
    set(&mut doc, id, DimensionProperty::ExtensionLine(0, false));
    assert!(!ext(&doc));
    let props = doc.dimension_properties(id).unwrap();
    assert!((props.text_height - 5.0).abs() < 1e-12);
    assert!((props.arrow_size - 4.0).abs() < 1e-12);
    assert!((props.scale - 2.0).abs() < 1e-12);
    assert_eq!(props.text_above, 0);
    assert_eq!(props.text_movement, 2);
    assert_eq!(props.extension_lines, [false, true]);
    // In the dimension's ACAD extended data, each code once.
    let codes = |doc: &Document| -> Vec<i16> {
        overrides(&dimension(doc, id).base().common.extended_data)
            .iter()
            .step_by(2)
            .map(|v| match v {
                XDataValue::Integer16(c) => *c,
                other => panic!("{other:?}"),
            })
            .collect()
    };
    assert_eq!(codes(&doc), vec![140, 41, 40, 77, 279, 75]);
    let values = overrides(&dimension(&doc, id).base().common.extended_data);
    assert_eq!(values[1], XDataValue::Real(5.0));
    set(&mut doc, id, DimensionProperty::TextHeight(3.0));
    assert_eq!(codes(&doc), vec![140, 41, 40, 77, 279, 75]);
    let values = overrides(&dimension(&doc, id).base().common.extended_data);
    assert_eq!(values[1], XDataValue::Real(3.0));
}

#[test]
fn decimals_and_the_user_text_change_what_it_says() {
    let mut doc = Document::new();
    let id = dimension_of(&mut doc, 100.126);
    assert_eq!(text(&block(&doc, id)).value, "100,13");
    set(&mut doc, id, DimensionProperty::Decimals(1));
    assert_eq!(text(&block(&doc, id)).value, "100,1");
    set(
        &mut doc,
        id,
        DimensionProperty::Text(Some("<> mm".to_owned())),
    );
    assert_eq!(text(&block(&doc, id)).value, "100,1 mm");
    assert_eq!(
        doc.dimension_properties(id).unwrap().text.as_deref(),
        Some("<> mm")
    );
    set(&mut doc, id, DimensionProperty::Text(None));
    assert_eq!(text(&block(&doc, id)).value, "100,1");
}

#[test]
fn an_arrow_gets_its_block_as_autocad_gives_it() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    assert!(doc.cad().block_records.get("_ArchTick").is_none());
    set(
        &mut doc,
        id,
        DimensionProperty::Arrow(1, "_ARCHTICK".to_owned()),
    );
    let record = doc.cad().block_records.get("_ArchTick").expect("made");
    let handle = record.handle;
    let contents: Vec<_> = doc.cad().entities_in_block("_ArchTick").collect();
    assert!(matches!(contents.as_slice(), [EntityType::LwPolyline(_)]));
    let props = doc.dimension_properties(id).unwrap();
    assert_eq!(props.arrows, [String::new(), "_ARCHTICK".to_owned()]);
    let values = overrides(&dimension(&doc, id).base().common.extended_data).to_vec();
    assert_eq!(
        values,
        vec![
            XDataValue::Integer16(173),
            XDataValue::Integer16(1),
            XDataValue::Integer16(344),
            XDataValue::Handle(handle),
        ]
    );
    // The tick inserted at the second end, the line running to it.
    let parts = block(&doc, id);
    assert!(parts.iter().any(|e| matches!(e, EntityType::Insert(i)
        if i.block_name == "_ArchTick"
            && near((i.insert_point.x, i.insert_point.y), (100.0, 60.0)))));
    assert!(has_line(&parts, (2.5, 60.0), (100.0, 60.0)));
    // A second dimension uses the same block.
    let other = usual(&mut doc);
    set(
        &mut doc,
        other,
        DimensionProperty::Arrow(0, "_archtick".to_owned()),
    );
    let ticks = doc
        .cad()
        .block_records
        .iter()
        .filter(|r| r.name.eq_ignore_ascii_case("_ArchTick"))
        .count();
    assert_eq!(ticks, 1);
    // Back to closed filled.
    set(&mut doc, id, DimensionProperty::Arrow(1, String::new()));
    assert_eq!(doc.dimension_properties(id).unwrap().arrows[1], "");
    assert!(has_line(&block(&doc, id), (2.5, 60.0), (97.5, 60.0)));
}

#[test]
fn an_arrow_block_draws_as_the_arrow_it_names() {
    // The same dimension, its second arrow the block made for it, or,
    // in a drawing without that block, the generator's own: the same.
    for name in ["_ARCHTICK", "_OBLIQUE", "_CLOSED", "_OPEN", "_DOT", "_NONE"] {
        let mut with_block = Document::new();
        let a = usual(&mut with_block);
        set(
            &mut with_block,
            a,
            DimensionProperty::Arrow(1, name.to_owned()),
        );
        let mut own = Document::new();
        let b = usual(&mut own);
        let style = acadrust::tables::DimStyle {
            name: "Own".to_owned(),
            dimsah: true,
            dimblk2_name: name.to_owned(),
            ..iso25(&own)
        };
        add_style(&mut own, style);
        set(&mut own, b, DimensionProperty::Style("Own".to_owned()));
        assert!(
            own.cad()
                .block_records
                .iter()
                .all(|r| !r.name.eq_ignore_ascii_case(name))
        );
        assert_eq!(drawn(&with_block, a), drawn(&own, b), "{name}");
    }
}

#[test]
fn a_style_of_the_drawing_is_chosen_and_others_refused() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let big = acadrust::tables::DimStyle {
        name: "Big".to_owned(),
        dimtxt: 5.0,
        ..iso25(&doc)
    };
    add_style(&mut doc, big);
    set(&mut doc, id, DimensionProperty::Style("big".to_owned()));
    assert_eq!(dimension(&doc, id).base().style_name, "Big");
    assert!((text(&block(&doc, id)).height - 5.0).abs() < 1e-12);
    let before = dimension(&doc, id).clone();
    let blocks = doc.cad().block_records.len();
    for refused in [
        DimensionProperty::Style("None such".to_owned()),
        DimensionProperty::Scale(0.0),
        DimensionProperty::TextHeight(f64::NAN),
        DimensionProperty::ArrowSize(-1.0),
        DimensionProperty::Decimals(9),
        DimensionProperty::TextAbove(5),
        DimensionProperty::TextMovement(3),
        DimensionProperty::Arrow(2, String::new()),
        DimensionProperty::Arrow(0, "MyBlock".to_owned()),
        DimensionProperty::ExtensionLine(2, true),
    ] {
        assert!(
            doc.set_dimension_property(id, &refused).is_err(),
            "{refused:?}"
        );
        assert_eq!(dimension(&doc, id), &before, "{refused:?}");
        assert_eq!(doc.cad().block_records.len(), blocks, "{refused:?}");
    }
}

#[test]
fn a_dimension_not_made_again_is_not_changed() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let Some(EntityType::Dimension(d)) = doc.cad_mut().get_entity_mut(Handle::new(id)) else {
        panic!("not a dimension")
    };
    let mut record = ExtendedDataRecord::new("AcadAnnotative");
    record.values.push(XDataValue::Integer16(1));
    d.base_mut().common.extended_data.add_record(record);
    assert!(!doc.dimension_properties(id).unwrap().editable);
    assert!(matches!(
        doc.set_dimension_property(id, &DimensionProperty::TextHeight(5.0)),
        Err(DocumentError::NotEditable { .. })
    ));
}

#[test]
fn matchprop_gives_the_style_and_its_overrides() {
    let mut doc = Document::new();
    let source = usual(&mut doc);
    set(&mut doc, source, DimensionProperty::TextHeight(5.0));
    set(
        &mut doc,
        source,
        DimensionProperty::Arrow(0, "_DOT".to_owned()),
    );
    let target = usual(&mut doc);
    set(&mut doc, target, DimensionProperty::Decimals(0));
    let without = MatchSettings {
        dimension: false,
        ..MatchSettings::ALL
    };
    assert!(!doc.match_properties(source, target, without).unwrap());
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let (from, to) = (
        doc.dimension_properties(source).unwrap(),
        doc.dimension_properties(target).unwrap(),
    );
    assert_eq!(to.decimals, from.decimals, "its own override gone");
    assert!((to.text_height - 5.0).abs() < 1e-12);
    assert_eq!(to.arrows[0], "_DOT");
    assert!((text(&block(&doc, target)).height - 5.0).abs() < 1e-12);
    assert!(
        !doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap(),
        "already the same"
    );
    // From a dimension with none, none.
    let plain = usual(&mut doc);
    assert!(
        doc.match_properties(plain, target, MatchSettings::ALL)
            .unwrap()
    );
    assert!(overrides(&dimension(&doc, target).base().common.extended_data).is_empty());
    assert!((text(&block(&doc, target)).height - 2.5).abs() < 1e-12);
}

#[test]
fn a_dimension_moved_to_another_layer_draws_there() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    let layer = doc.create_layer("A-DIMS").unwrap();
    doc.set_entity_layer(id, layer).unwrap();
    let parts = block(&doc, id);
    assert!(
        parts
            .iter()
            .filter(|e| !matches!(e, EntityType::Point(_)))
            .all(|e| e.as_entity().common().layer == "A-DIMS")
    );
}

#[test]
fn overrides_and_arrow_blocks_are_saved_and_read_back() {
    let mut doc = Document::new();
    let id = usual(&mut doc);
    set(&mut doc, id, DimensionProperty::TextHeight(5.0));
    set(
        &mut doc,
        id,
        DimensionProperty::Arrow(1, "_ARCHTICK".to_owned()),
    );
    set(&mut doc, id, DimensionProperty::ExtensionLine(1, false));
    let expected = doc.dimension_properties(id).unwrap();
    let folder = tempfile::tempdir().unwrap();
    for name in ["saved.dwg", "saved.dxf"] {
        let path = folder.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        let props = back.dimension_properties(id).unwrap();
        assert_eq!(props.arrows, expected.arrows, "{name}");
        assert_eq!(props.extension_lines, expected.extension_lines, "{name}");
        assert!((props.text_height - 5.0).abs() < 1e-12, "{name}");
    }
}
