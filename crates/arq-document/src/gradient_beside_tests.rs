use acadrust::DwgReader;

use arq_geometry::GradientFigure::{self, *};
use arq_geometry::Islands;

use super::*;
use crate::Color as Own;
use crate::entity::EntityId;
use crate::format::FileFormat;
use crate::hatch_areas::tests::{drawing, p, search, square};
use crate::hatch_made::{HatchFill, HatchLook};
use crate::layouts::Space;
use crate::translate::handle;

const FIGURES: [(GradientFigure, bool); 9] = [
    (Linear, false),
    (Cylinder, false),
    (Cylinder, true),
    (Spherical, false),
    (Spherical, true),
    (Hemispherical, false),
    (Hemispherical, true),
    (Curved, false),
    (Curved, true),
];
const FIRST: Own = Own::Rgb {
    r: 220,
    g: 30,
    b: 30,
};
const LAST: Own = Own::Rgb {
    r: 30,
    g: 60,
    b: 230,
};

/// A drawing of `version` with a gradient of each figure, turned and centered
/// in as many ways, and of a color of its own in half of them.
fn gradients_in(version: DxfVersion) -> (Document, Vec<EntityId>) {
    let squares = (0..9).map(|k| square(f64::from(k) * 30.0, 0.0, 10.0));
    let (mut doc, ids) = drawing(squares.collect());
    doc.cad_mut().version = version;
    let mut made = Vec::new();
    for (k, (&(figure, inverted), &id)) in FIGURES.iter().zip(&ids).enumerate() {
        let finder = doc.area_finder(&[id], search(Islands::Normal)).unwrap();
        let x = 30.0 * f64::from(u8::try_from(k).unwrap());
        let area = finder.at(p(x, 0.0)).unwrap();
        let mut look = HatchLook::new(HatchFill::Gradient {
            figure,
            inverted,
            colors: [FIRST, LAST],
            angle: x / 100.0,
            centered: k % 2 == 0,
        });
        look.color = (k % 2 == 0).then_some(LAST);
        made.push(doc.add_hatches(&[area], &look, false).unwrap()[0]);
    }
    (doc, made)
}

fn hatch(cad: &CadDocument, id: EntityId) -> &Hatch {
    match cad.get_entity(handle(id)) {
        Some(EntityType::Hatch(hatch)) => hatch,
        other => panic!("not a hatch: {other:?}"),
    }
}

/// `doc`'s DWG as another program reads it.
fn elsewhere(doc: &Document) -> CadDocument {
    let dir = tempfile::tempdir().unwrap();
    let path = dir.path().join("a.dwg");
    doc.save(&path).unwrap();
    DwgReader::from_file(&path).unwrap().read().unwrap()
}

fn looks(doc: &Document, ids: &[EntityId]) -> Vec<Option<HatchLook>> {
    ids.iter().map(|&id| doc.hatch_look(id)).collect()
}

#[test]
fn every_gradient_comes_back_from_an_old_dwg() {
    for version in [DxfVersion::AC1014, DxfVersion::AC1015] {
        let (doc, ids) = gradients_in(version);
        let before = looks(&doc, &ids);
        assert!(before.iter().all(Option::is_some));
        assert_eq!(doc.gradients_saved_solid(), 9);

        let read = Document::from_engine(elsewhere(&doc));
        assert_eq!(read.version_code(), doc.version_code());
        assert_eq!(looks(&read, &ids), before, "{version:?}");
        // Saving changed nothing here, and the record is only for the file.
        assert_eq!(looks(&doc, &ids), before);
        for cad in [doc.cad(), read.cad()] {
            assert!(ids.iter().all(|&id| cad.xrecord(handle(id), KEY).is_none()));
        }
        // And again, from what was read.
        let again = Document::from_engine(elsewhere(&read));
        assert_eq!(looks(&again, &ids), before, "{version:?}, again");
    }
}

#[test]
fn they_come_back_with_a_layout_in_front() {
    let (mut doc, ids) = gradients_in(DxfVersion::AC1015);
    let sheet = doc.sample_sheet("A-01", (420.0, 297.0));
    doc.bring_to_front(Space::Layout(sheet)).unwrap();
    let read = Document::from_engine(elsewhere(&doc));
    assert_eq!(read.space_in_front(), Space::Layout(sheet));
    assert_eq!(looks(&read, &ids), looks(&doc, &ids));
}

#[test]
fn other_programs_see_a_solid_of_the_first_color() {
    let (doc, ids) = gradients_in(DxfVersion::AC1015);
    let cad = elsewhere(&doc);
    let first = color_to_codec(FIRST).approximate_index();
    for &id in &ids {
        let hatch = hatch(&cad, id);
        assert!(hatch.is_solid && !hatch.gradient_color.enabled);
        assert_eq!(hatch.common.color, Color::from_index(first));
        assert!(cad.xrecord(handle(id), KEY).is_some());
    }
}

#[test]
fn what_another_program_changed_stays_as_it_left_it() {
    let (doc, ids) = gradients_in(DxfVersion::AC1015);
    let mut cad = elsewhere(&doc);
    for (&id, change) in ids.iter().zip([0, 1]) {
        let Some(EntityType::Hatch(hatch)) = cad.get_entity_mut(handle(id)) else {
            unreachable!()
        };
        match change {
            0 => hatch.common.color = Color::from_index(3),
            _ => hatch.is_solid = false,
        }
    }
    let read = Document::from_engine(cad);
    for &id in &ids[..2] {
        assert!(!hatch(read.cad(), id).gradient_color.enabled);
        assert!(read.cad().xrecord(handle(id), KEY).is_none());
    }
    assert_eq!(hatch(read.cad(), ids[0]).common.color, Color::from_index(3));
    assert_eq!(looks(&read, &ids[2..]), looks(&doc, &ids[2..]));
}

#[test]
fn one_saved_by_another_program_as_a_newer_dwg_comes_back() {
    let (doc, ids) = gradients_in(DxfVersion::AC1015);
    let mut cad = elsewhere(&doc);
    cad.version = DxfVersion::AC1032;
    // A gradient given to one of them there is the one that counts.
    if let Some(EntityType::Hatch(hatch)) = cad.get_entity_mut(handle(ids[0])) {
        let own = &mut hatch.gradient_color;
        own.enabled = true;
        own.name = "SPHERICAL".to_owned();
        for at in [0.0, 1.0] {
            own.add_color(at, color_to_codec(LAST));
        }
    }
    let read = Document::from_engine(cad);
    assert_eq!(hatch(read.cad(), ids[0]).gradient_color.name, "SPHERICAL");
    assert_eq!(looks(&read, &ids[1..]), looks(&doc, &ids[1..]));
}

#[test]
fn a_gradient_of_a_single_color_and_one_in_a_block_come_back() {
    let (mut doc, ids) = gradients_in(DxfVersion::AC1015);
    if let Some(EntityType::Hatch(hatch)) = doc.cad_mut().get_entity_mut(handle(ids[0])) {
        hatch.gradient_color.is_single_color = true;
        hatch.gradient_color.color_tint = 0.35;
    }
    doc.create_block("B", p(0.0, 0.0), &ids[1..2]).unwrap();
    let kept = |cad: &CadDocument| -> Vec<HatchGradientPattern> {
        let mut all: Vec<_> = gradients(cad).map(|h| h.gradient_color.clone()).collect();
        all.sort_by_key(|own| own.name.clone());
        all
    };
    let read = Document::from_engine(elsewhere(&doc));
    assert_eq!(kept(doc.cad()).len(), doc.gradients_saved_solid());
    assert_eq!(kept(read.cad()), kept(doc.cad()));
}

#[test]
fn newer_dwgs_and_every_dxf_keep_the_gradient_itself() {
    for version in [DxfVersion::AC1018, DxfVersion::AC1032] {
        let (doc, ids) = gradients_in(version);
        assert_eq!(doc.gradients_saved_solid(), 0);
        let cad = elsewhere(&doc);
        assert!(
            ids.iter().all(|&id| hatch(&cad, id).gradient_color.enabled
                && cad.xrecord(handle(id), KEY).is_none())
        );
    }
    let (doc, ids) = gradients_in(DxfVersion::AC1015);
    let text = String::from_utf8_lossy(&doc.to_dxf_bytes().unwrap()).into_owned();
    assert_eq!(text.matches("INVCURVED").count(), 1);
    assert!(!text.contains(KEY));
    assert_eq!(ids.len(), 9);
}

#[test]
fn a_gradient_lost_in_a_save_is_told() {
    let (doc, _) = gradients_in(DxfVersion::AC1015);
    let mut cad = elsewhere(&doc);
    let hatches: Vec<_> = cad.entities().map(|e| e.common().handle).collect();
    for h in hatches {
        forget_record(&mut cad, h, KEY);
    }
    let losses = doc.save_losses(&Document::from_engine(cad), FileFormat::Dwg);
    let told: Vec<_> = losses.iter().map(ToString::to_string).collect();
    assert_eq!(told, ["gradients: 9 → 0"]);
}
