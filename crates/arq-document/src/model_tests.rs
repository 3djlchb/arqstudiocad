//! Tests of the own internal model (a submodule of `model`).

use acadrust::EntityType;
use arq_geometry::{Arc, Circle, Geometry2, Line, Point2, Tolerance, Transform2, Vector2};

use crate::document::Document;
use crate::entity::{Color, EntityId, PlanGeometry};
use crate::layers::LayerId;
use crate::model::{OwnedEntity, OwnedShape};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn plan(g: impl Into<Geometry2>, z: f64) -> PlanGeometry {
    PlanGeometry::at_elevation(g.into(), z).unwrap()
}

/// The plan geometry of an entity the model owns by it.
fn plan_in(owned: &OwnedEntity) -> &PlanGeometry {
    match &owned.shape {
        OwnedShape::Plan(plan) => plan,
        OwnedShape::Polyline(_) => panic!("a polyline"),
    }
}

/// A drawing built through the API: two extra layers, one of them current,
/// colored, locked and not plotted; a line, a circle and an arc on them.
fn sample() -> (Document, LayerId, Vec<EntityId>) {
    let mut doc = Document::new();
    let walls = doc.create_layer("A-MUROS").unwrap();
    let doors = doc.create_layer("A-PUERTAS").unwrap();
    doc.set_layer_color(walls, Color::Index(1)).unwrap();
    doc.set_layer_plottable(doors, false).unwrap();
    doc.set_layer_locked(doors, true).unwrap();
    doc.set_current_layer(walls).unwrap();
    let ids = vec![
        doc.add_entity(
            plan(Line::new(p(0.0, 0.0), p(10.0, 2.5)).unwrap(), 3.0),
            walls,
        )
        .unwrap(),
        doc.add_entity(
            plan(Circle::new(p(500_000.5, 9_977_000.25), 1.75).unwrap(), 0.0),
            doors,
        )
        .unwrap(),
        doc.add_entity(
            plan(Arc::new(p(4.0, 4.0), 2.0, 0.5, 2.5).unwrap(), 0.0),
            walls,
        )
        .unwrap(),
    ];
    doc.set_entity_color(
        ids[1],
        Color::Rgb {
            r: 200,
            g: 120,
            b: 40,
        },
    )
    .unwrap();
    (doc, walls, ids)
}

#[test]
fn the_model_owns_layers_and_editable_entities() {
    let (doc, walls, ids) = sample();
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
    assert_eq!(doc.model.current, walls);
    assert_eq!(doc.model.layers.len(), 3);
    assert_eq!(doc.model.entities.len(), 3);
    let line = doc.model.entities[&ids[0]].clone();
    assert_eq!((line.layer, line.color), (walls, Color::ByLayer));
    assert_eq!(plan_in(&line).elevation(), 3.0);
    assert_eq!(
        doc.model.entities[&ids[1]].color,
        Color::Rgb {
            r: 200,
            g: 120,
            b: 40
        }
    );
}

#[test]
fn reads_come_from_the_model() {
    let (mut doc, _, ids) = sample();
    // Change the engine's record behind the model's back.
    if let Some(EntityType::Line(l)) = doc.cad_mut().get_entity_mut(acadrust::Handle::new(ids[0])) {
        l.end.x = 99.0;
    }
    let seen = doc.entity(ids[0]).unwrap().plan().unwrap().geometry();
    assert_eq!(
        seen.end_point(),
        Some(p(10.0, 2.5)),
        "the model's line, not the engine's"
    );
    assert_eq!(
        doc.check_model(),
        [format!("entity {}: not as the engine has it", ids[0])]
    );
}

#[test]
fn layer_reads_come_from_the_model() {
    let (mut doc, walls, _) = sample();
    if let Some(layer) = doc
        .cad_mut()
        .layers
        .iter_mut()
        .find(|l| l.handle.value() == walls)
    {
        layer.flags.off = true;
    }
    doc.cad_mut().header.current_layer_name = "0".to_owned();
    assert!(doc.layer(walls).unwrap().is_visible(), "the model's layer");
    assert!(doc.layer_by_name("a-muros").unwrap().is_visible());
    assert!(
        doc.layers()
            .iter()
            .any(|l| l.id() == walls && l.is_visible())
    );
    assert_eq!(doc.current_layer().id(), walls, "the model's current layer");
    let problems = doc.check_model();
    assert!(
        problems.iter().any(|p| p.starts_with("current layer")),
        "{problems:?}"
    );
    assert!(
        problems
            .iter()
            .any(|p| p == &format!("layer {walls}: not as the engine has it"))
    );
}

#[test]
fn copies_join_the_model() {
    let (mut doc, walls, ids) = sample();
    let copy = doc.copy_entity(ids[2]).unwrap();
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
    let (a, b) = (
        doc.model.entities[&ids[2]].clone(),
        doc.model.entities[&copy].clone(),
    );
    assert_eq!((b.layer, b.shape), (walls, a.shape));
}

#[test]
fn renaming_a_layer_renames_it_for_its_entities() {
    let (mut doc, walls, ids) = sample();
    doc.rename_layer(walls, "A-MUROS-EXT").unwrap();
    assert_eq!(doc.entity(ids[0]).unwrap().layer(), "A-MUROS-EXT");
    assert_eq!(doc.current_layer().name(), "A-MUROS-EXT");
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
}

#[test]
fn undo_and_redo_keep_the_model_in_step() {
    let (mut doc, walls, ids) = sample();
    let moved = Transform2::translation(Vector2::new(1.0, 1.0).unwrap());
    doc.begin_change().unwrap();
    doc.transform_entity(ids[0], moved).unwrap();
    doc.delete_entity(ids[2]).unwrap();
    doc.set_layer_color(walls, Color::Index(5)).unwrap();
    let extra = doc.create_layer("EXTRA").unwrap();
    doc.set_current_layer(extra).unwrap();
    let mut change = doc.commit_change().unwrap();
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());

    doc.undo_change(&mut change).unwrap();
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
    let (fresh, _, _) = sample();
    assert_eq!(doc.model, fresh.model, "undo restores the model exactly");

    doc.redo_change(&mut change).unwrap();
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
    assert!(!doc.model.entities.contains_key(&ids[2]));
    assert_eq!(doc.model.current, extra);
    assert_eq!(doc.model.layers[&walls].color(), Color::Index(5));
}

#[test]
fn what_the_model_does_not_own_stays_in_the_engine() {
    let (mut doc, _, ids) = sample();
    // Linetype and thickness are not owned: they survive an edit untouched.
    if let Some(EntityType::Line(l)) = doc.cad_mut().get_entity_mut(acadrust::Handle::new(ids[0])) {
        l.common.linetype = "DASHED".to_owned();
        l.thickness = 0.25;
    }
    let shifted = Line::new(p(1.0, 1.0), p(11.0, 3.5)).unwrap();
    doc.set_plan_geometry(ids[0], plan(shifted, 3.0)).unwrap();
    let Some(EntityType::Line(l)) = doc.cad().get_entity(acadrust::Handle::new(ids[0])) else {
        panic!("not a line")
    };
    assert_eq!((l.common.linetype.as_str(), l.thickness), ("DASHED", 0.25));
    assert!(doc.check_model().is_empty(), "{:?}", doc.check_model());
}

/// The technical MVP's "save and recover the working document from the own
/// model" (master plan §15, ADR 0018).
#[test]
fn the_working_document_is_saved_and_recovered_from_the_own_model() {
    let (doc, _, ids) = sample();
    let dir = tempfile::tempdir().unwrap();
    let tol = Tolerance::new(1e-9, 1e-9).unwrap();
    for name in ["casa.dwg", "casa.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        assert!(
            back.check_model().is_empty(),
            "{name}: {:?}",
            back.check_model()
        );
        assert_eq!(back.model.current, doc.model.current, "{name}");
        assert_eq!(back.model.layers, doc.model.layers, "{name}");
        for id in &ids {
            let (a, b) = (
                doc.model.entities[id].clone(),
                back.model.entities[id].clone(),
            );
            assert_eq!(
                (a.layer, a.color),
                (b.layer, b.color),
                "{name}: entity {id}"
            );
            assert!(
                (plan_in(&a).elevation() - plan_in(&b).elevation()).abs() < 1e-9,
                "{name}"
            );
            for t in [0.0, 0.5, 1.0] {
                let (pa, pb) = (
                    plan_in(&a).geometry().point_at(t),
                    plan_in(&b).geometry().point_at(t),
                );
                assert!(pa.approx_eq(pb, tol), "{name}: entity {id} at {t}");
            }
        }
        assert_eq!(
            back.model.entities.len(),
            doc.model.entities.len(),
            "{name}"
        );
    }
}

#[test]
fn a_new_drawing_saved_before_r2010_says_its_multileader_style_version() {
    // ProgeCAD refuses a DWG 2004 whose MLEADERSTYLE lacks the version EED
    // AutoCAD writes before R2010 (ACAD_MLEADERVER, 1070 2): the codec pin
    // must write it, in 2004 and 2007 alike.
    use acadrust::objects::ObjectType;
    use acadrust::types::DxfVersion;
    use acadrust::xdata::XDataValue;
    let dir = tempfile::tempdir().unwrap();
    for (version, name) in [
        (DxfVersion::AC1018, "nuevo-2004.dwg"),
        (DxfVersion::AC1021, "nuevo-2007.dwg"),
    ] {
        let mut doc = Document::new();
        doc.cad_mut().version = version;
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        let cad = back.cad();
        assert!(cad.app_ids.get("ACAD_MLEADERVER").is_some(), "{name}");
        let styles: Vec<_> = cad
            .objects
            .iter()
            .filter(|(_, o)| matches!(o, ObjectType::MultiLeaderStyle(_)))
            .map(|(h, _)| *h)
            .collect();
        assert!(!styles.is_empty(), "{name}");
        for h in styles {
            let values = cad
                .object_xdata(h)
                .and_then(|x| {
                    x.records()
                        .iter()
                        .find(|r| r.application_name == "ACAD_MLEADERVER")
                })
                .map(|r| r.values.clone());
            assert_eq!(values, Some(vec![XDataValue::Integer16(2)]), "{name} {h:?}");
        }
    }
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn every_dimension_style_of_example_2000_names_a_text_style() {
    // example_2000.dwg holds only ISO-25; the default "Standard" its reading
    // gains must name the drawing's text style, not the new-document handle
    // that there is the ByBlock linetype (ProgeCAD's AUDIT reported two
    // errors on the saved drawing). Saved and reopened, it still does.
    let source = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../target/corpus/libredwg/example_2000.dwg");
    let dir = tempfile::tempdir().unwrap();
    let saved = dir.path().join("example_2000.dwg");
    Document::open(&source).unwrap().save(&saved).unwrap();
    for path in [source, saved] {
        let doc = Document::open(&path).unwrap();
        let cad = doc.cad();
        for style in cad.dim_styles.iter() {
            let named = cad
                .text_styles
                .iter()
                .find(|t| t.handle == style.dimtxsty_handle)
                .map(|t| t.name.clone());
            assert!(
                named.is_some(),
                "{}: {} DIMTXSTY {:X}",
                path.display(),
                style.name,
                style.dimtxsty_handle.value()
            );
        }
    }
}
