use acadrust::entities::{Dimension, DimensionAligned, DimensionLinear};
use acadrust::objects::{AssociativeObject, ObjectType};
use acadrust::tables::DimStyle;
use acadrust::types::Vector3;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};
use acadrust::{CadDocument, EntityType, Handle};

use super::{generate, is_constraint};
use crate::Document;

fn v(x: f64, y: f64) -> Vector3 {
    Vector3::new(x, y, 0.0)
}

fn near(a: Vector3, b: (f64, f64)) -> bool {
    (a.x - b.0).abs() < 2e-4 && (a.y - b.1).abs() < 2e-4
}

fn linear(p1: Vector3, p2: Vector3, at: Vector3, rotation: f64) -> Dimension {
    let mut d = DimensionLinear::rotated(p1, p2, rotation);
    d.definition_point = at;
    d.base.definition_point = at;
    d.base.style_name = "ISO-25".into();
    Dimension::Linear(d)
}

fn lines(parts: &[EntityType]) -> Vec<(Vector3, Vector3)> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Line(l) => Some((l.start, l.end)),
            _ => None,
        })
        .collect()
}

fn texts(parts: &[EntityType]) -> Vec<&acadrust::MText> {
    parts
        .iter()
        .filter_map(|e| match e {
            EntityType::MText(m) => Some(m.as_ref()),
            _ => None,
        })
        .collect()
}

fn has_line(parts: &[EntityType], a: (f64, f64), b: (f64, f64)) -> bool {
    lines(parts)
        .iter()
        .any(|&(s, e)| (near(s, a) && near(e, b)) || (near(s, b) && near(e, a)))
}

#[test]
fn a_linear_iso25_dimension_is_the_block_autocad_stored() {
    // example_2000.dwg's *D9, AutoCAD's own block for this dimension.
    let doc = Document::new();
    let dim = linear(
        v(-1069.0587, 4152.2772),
        v(-791.1912, 3229.0201),
        v(-791.1912, 2783.2802),
        0.0,
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(has_line(
        &parts,
        (-1069.0587, 4151.6522),
        (-1069.0587, 2782.0302)
    ));
    assert!(has_line(
        &parts,
        (-791.1912, 3228.3951),
        (-791.1912, 2782.0302)
    ));
    assert!(has_line(
        &parts,
        (-1066.5587, 2783.2802),
        (-793.6912, 2783.2802)
    ));
    assert_eq!(lines(&parts).len(), 3);
    let solids: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Solid(s) => Some(s),
            _ => None,
        })
        .collect();
    assert_eq!(solids.len(), 2);
    assert!(near(solids[0].first_corner, (-1066.5587, 2783.6968)));
    assert!(near(solids[0].second_corner, (-1066.5587, 2782.8635)));
    assert!(near(solids[0].third_corner, (-1069.0587, 2783.2802)));
    assert!(near(solids[1].first_corner, (-793.6912, 2783.6968)));
    assert!(near(solids[1].third_corner, (-791.1912, 2783.2802)));
    let text = texts(&parts);
    assert_eq!(text.len(), 1);
    assert_eq!(text[0].value, "277,87");
    assert!(near(text[0].insertion_point, (-930.1250, 2785.3635)));
    assert!((text[0].height - 2.5).abs() < 1e-12);
    assert!(text[0].rotation.abs() < 1e-12);
    let points: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Point(p) => Some(p),
            _ => None,
        })
        .collect();
    assert_eq!(points.len(), 3);
    assert!(points.iter().all(|p| p.common.layer == "Defpoints"));
}

#[test]
fn an_aligned_iso25_dimension_is_the_block_autocad_stored() {
    // example_2000.dwg's *D3.
    let doc = Document::new();
    let mut d = DimensionAligned::new(v(-473.7588, 10344.6893), v(-54.0547, 11789.6491));
    d.definition_point = v(1042.2689, 11471.2102);
    d.base.style_name = "ISO-25".into();
    let parts = generate(doc.cad(), &Dimension::Aligned(d), "0").unwrap();
    assert!(has_line(
        &parts,
        (-473.1586, 10344.5149),
        (623.7653, 10025.9017)
    ));
    assert!(has_line(
        &parts,
        (-53.4546, 11789.4748),
        (1043.4693, 11470.8615)
    ));
    assert!(has_line(
        &parts,
        (623.2623, 10028.6511),
        (1041.5716, 11468.8094)
    ));
    let text = texts(&parts);
    assert_eq!(text[0].value, "1504,68");
    assert!(near(text[0].insertion_point, (830.4163, 10749.3114)));
    assert!((text[0].rotation - 1.2881).abs() < 1e-4);
}

#[test]
fn a_vertical_dimension_reads_upwards() {
    let doc = Document::new();
    let dim = linear(
        v(0.0, 100.0),
        v(0.0, 0.0),
        v(-20.0, 0.0),
        std::f64::consts::FRAC_PI_2,
    );
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let text = texts(&parts)[0];
    assert!((text.rotation - std::f64::consts::FRAC_PI_2).abs() < 1e-12);
    // Above the line is to its left when it reads upwards.
    assert!(text.insertion_point.x < -20.0);
    assert_eq!(text.value, "100");
}

#[test]
fn a_short_dimension_puts_its_arrows_outside() {
    let doc = Document::new();
    // 4 units: room for the text (about 2.5 wide plus gaps) but not for
    // two arrows of 2.5 and the text.
    let dim = linear(v(0.0, 0.0), v(4.0, 0.0), v(4.0, 10.0), 0.0);
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let solids: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Solid(s) => Some(s),
            _ => None,
        })
        .collect();
    // Each arrow's tail lies outside the extension lines.
    assert!(solids[0].first_corner.x < 0.0);
    assert!(solids[1].first_corner.x > 4.0);
    // ISO-25 keeps the line between the extension lines (DIMTOFL).
    assert!(has_line(&parts, (0.0, 10.0), (4.0, 10.0)));
    // The text still fits between them, above the line.
    let text = texts(&parts)[0];
    assert!(near(
        text.insertion_point,
        (2.0, 10.0 + 0.625 + 2.5 * 7.0 / 12.0)
    ));
}

/// Where DIMATFIT `fit` puts a centred text's arrows and text on a
/// dimension 6 long: room for the arrows (5) or the text alone, not both.
fn fitted(fit: i16) -> (bool, bool) {
    let doc = Document::new();
    let mut dim = linear(v(0.0, 0.0), v(6.0, 0.0), v(6.0, 10.0), 0.0);
    let mut record = ExtendedDataRecord::new("ACAD");
    for value in [
        XDataValue::String("DSTYLE".into()),
        XDataValue::ControlString("{".into()),
        XDataValue::Integer16(77),
        XDataValue::Integer16(0),
        XDataValue::Integer16(289),
        XDataValue::Integer16(fit),
        XDataValue::ControlString("}".into()),
    ] {
        record.add_value(value);
    }
    dim.base_mut().common.extended_data.add_record(record);
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let arrows_in = parts
        .iter()
        .any(|e| matches!(e, EntityType::Solid(s) if (0.0..=6.0).contains(&s.first_corner.x)));
    let x = texts(&parts)[0].insertion_point.x;
    (arrows_in, (0.0..=6.0).contains(&x))
}

#[test]
fn dimatfit_chooses_what_leaves_the_extension_lines_first() {
    // (arrows inside, text inside)
    assert_eq!(fitted(0), (false, false), "both out");
    assert_eq!(fitted(1), (false, true), "the arrows first");
    assert_eq!(fitted(2), (true, false), "the text first");
    assert_eq!(fitted(3), (false, true), "best fit: a length's text stays");
    // An angle's best fit keeps its arrows; DIMTIX keeps the text in with
    // the arrows whatever DIMATFIT says.
    let fit = super::fitted;
    assert_eq!(
        fit(3, 6.0, 8.0, 5.0, 3.0, false, false, true),
        (true, false)
    );
    assert_eq!(fit(0, 6.0, 8.0, 5.0, 3.0, true, false, false), (true, true));
    assert_eq!(
        fit(1, 4.0, 8.0, 5.0, 3.0, true, false, false),
        (false, true)
    );
}

#[test]
fn a_text_outside_goes_past_the_second_arrow_its_line_one_piece() {
    // ProgeCAD's "Cotas iso-25 y mas.dwg", *D23 and *D24: the text two
    // arrow sizes past the second extension line with the arrows outside,
    // one with them inside, then the gap; the line on under the text to a
    // gap past it, one line with the arrow's own.
    let doc = Document::new();
    let width = crate::text_layout::mtext_width("1", 2.5, 1.0);
    let dim = linear(v(0.0, 0.0), v(1.0, 0.0), v(1.0, 10.0), 0.0);
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let middle = 1.0 + 2.0 * 2.5 + 0.625 + width / 2.0;
    assert!(near(
        texts(&parts)[0].insertion_point,
        (middle, 10.0 + 0.625 + 2.5 * 7.0 / 12.0)
    ));
    assert!(has_line(
        &parts,
        (1.0 + 2.5, 10.0),
        (middle + width / 2.0 + 0.625, 10.0)
    ));
    assert!(has_line(&parts, (-5.0, 10.0), (-2.5, 10.0)));
    assert_eq!(
        lines(&parts).len(),
        5,
        "two extension lines and three pieces"
    );

    // Room for the arrows but not the text: one arrow size past it.
    let mut dim = linear(v(0.0, 0.0), v(6.0, 0.0), v(6.0, 10.0), 0.0);
    dim.base_mut().set_text_override(Some("WWWW".into()));
    let width = crate::text_layout::mtext_width("WWWW", 2.5, 1.0);
    assert!(width + 2.0 * 0.625 > 6.0, "the text does not fit");
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let solids = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Solid(s) => Some(s.first_corner.x),
            _ => None,
        })
        .collect::<Vec<_>>();
    assert!(solids[0] > 0.0 && solids[1] < 6.0, "the arrows inside");
    let middle = 6.0 + 2.5 + 0.625 + width / 2.0;
    assert!(near(
        texts(&parts)[0].insertion_point,
        (middle, 10.0 + 0.625 + 2.5 * 7.0 / 12.0)
    ));
    assert!(has_line(
        &parts,
        (6.0, 10.0),
        (middle + width / 2.0 + 0.625, 10.0)
    ));
}

#[test]
fn a_centred_text_breaks_the_dimension_line() {
    let mut cad = Document::new().cad().clone();
    cad.dim_styles.get_mut("ISO-25").unwrap().dimtad = 0;
    let dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    let parts = generate(&cad, &dim, "0").unwrap();
    let on_line: Vec<_> = lines(&parts)
        .into_iter()
        .filter(|(a, b)| (a.y - 10.0).abs() < 1e-9 && (b.y - 10.0).abs() < 1e-9)
        .collect();
    assert_eq!(on_line.len(), 2);
    let text = texts(&parts)[0];
    assert!(near(text.insertion_point, (50.0, 10.0)));
    // Neither piece crosses the text's middle.
    assert!(
        on_line
            .iter()
            .all(|(a, b)| a.x.max(b.x) < 50.0 || a.x.min(b.x) > 50.0)
    );
}

#[test]
fn ticks_run_the_line_through_and_insert_the_drawings_own_block() {
    let mut cad = Document::new().cad().clone();
    let style = cad.dim_styles.get_mut("ISO-25").unwrap();
    style.dimblk_name = "_ArchTick".into();
    style.dimdle = 1.0;
    let dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    // Without the block in the drawing, AutoCAD's tick is drawn.
    let parts = generate(&cad, &dim, "0").unwrap();
    assert!(has_line(&parts, (-1.0, 10.0), (101.0, 10.0)));
    let ticks = parts
        .iter()
        .filter(|e| matches!(e, EntityType::LwPolyline(_)))
        .count();
    assert_eq!(ticks, 2);
    // With it, the block is inserted, scaled by the arrow size.
    cad.block_records
        .add(acadrust::tables::BlockRecord::new("_ArchTick"))
        .unwrap();
    let parts = generate(&cad, &dim, "0").unwrap();
    let inserts: Vec<_> = parts
        .iter()
        .filter_map(|e| match e {
            EntityType::Insert(i) => Some(i),
            _ => None,
        })
        .collect();
    assert_eq!(inserts.len(), 2);
    assert!((inserts[0].x_scale() - 2.5).abs() < 1e-12);
    assert!((inserts[0].rotation - std::f64::consts::PI).abs() < 1e-12);
    assert!(inserts[1].rotation.abs() < 1e-12);
}

#[test]
fn a_dimensions_own_overrides_change_its_style() {
    let doc = Document::new();
    let mut dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    let mut record = ExtendedDataRecord::new("ACAD");
    for value in [
        XDataValue::String("DSTYLE".into()),
        XDataValue::ControlString("{".into()),
        XDataValue::Integer16(40),
        XDataValue::Real(2.0),
        XDataValue::Integer16(271),
        XDataValue::Integer16(1),
        XDataValue::Integer16(3),
        XDataValue::String("<> mm".into()),
        XDataValue::ControlString("}".into()),
    ] {
        record.add_value(value);
    }
    dim.base_mut().common.extended_data.add_record(record);
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    let text = texts(&parts)[0];
    assert_eq!(text.value, "100 mm");
    // DIMSCALE 2 doubles the text.
    assert!((text.height - 5.0).abs() < 1e-12);
}

#[test]
fn a_user_text_stands_for_the_measurement_or_hides_it() {
    let doc = Document::new();
    let mut dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    dim.base_mut().set_text_override(Some("L = <>".into()));
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert_eq!(texts(&parts)[0].value, "L = 100");
    dim.base_mut().set_text_override(Some(" ".into()));
    let parts = generate(doc.cad(), &dim, "0").unwrap();
    assert!(texts(&parts).is_empty());
}

#[test]
fn what_it_does_not_draw_yet_keeps_what_it_had() {
    let mut cad = Document::new().cad().clone();
    let dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    cad.dim_styles.get_mut("ISO-25").unwrap().dimtol = true;
    assert!(generate(&cad, &dim, "0").is_none());
    let cad = Document::new().cad().clone();
    let ordinate = acadrust::entities::DimensionOrdinate {
        feature_location: v(10.0, 20.0),
        leader_endpoint: v(30.0, 40.0),
        ..acadrust::entities::DimensionOrdinate::default()
    };
    assert!(generate(&cad, &Dimension::Ordinate(ordinate), "0").is_none());
    // An angle of nothing.
    let angular = Dimension::Angular3Pt(acadrust::entities::DimensionAngular3Pt::default());
    assert!(generate(&cad, &angular, "0").is_none());
    // A radius of nothing.
    let radius = Dimension::Radius(acadrust::entities::DimensionRadius::default());
    assert!(generate(&cad, &radius, "0").is_none());
    // Out of the XY plane.
    let mut tilted = dim.clone();
    tilted.base_mut().normal = Vector3::new(0.0, 1.0, 0.0);
    assert!(generate(&cad, &tilted, "0").is_none());
}

#[test]
fn a_dimensional_constraint_is_known_by_its_dependency() {
    let mut cad = CadDocument::new();
    let mut dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    let entity = EntityType::Dimension(Box::new(dim.clone()));
    assert!(!is_constraint(&cad, &entity));
    let handle = Handle::new(0x5000);
    let object = AssociativeObject {
        handle,
        dxf_name: "ACDBASSOCDEPENDENCY".into(),
        ..AssociativeObject::default()
    };
    cad.objects.insert(handle, ObjectType::Associative(object));
    dim.base_mut().common.reactors.push(handle);
    let entity = EntityType::Dimension(Box::new(dim));
    assert!(is_constraint(&cad, &entity));
}

#[test]
fn a_new_drawing_dimensions_in_iso25() {
    let doc = Document::new();
    let cad = doc.cad();
    assert_eq!(cad.header.current_dimstyle_name, "ISO-25");
    let style = cad.dim_styles.get("ISO-25").unwrap();
    assert_eq!(cad.header.current_dimstyle_handle, style.handle);
    assert!(!style.handle.is_null());
    assert!(cad.dim_styles.get("Standard").is_some());
    assert_eq!(cad.header.dim_decimal_separator, ',');
    assert!((cad.header.dim_text_height - 2.5).abs() < 1e-12);
    // Saved and read back, as DWG and as DXF, it is still current.
    let dir = tempfile::tempdir().unwrap();
    for name in ["new.dwg", "new.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        let back = Document::open(&path).unwrap();
        let cad = back.cad();
        assert_eq!(cad.header.current_dimstyle_name, "ISO-25", "{name}");
        let style: &DimStyle = cad.dim_styles.get("ISO-25").unwrap();
        assert!((style.dimtxt - 2.5).abs() < 1e-12, "{name}");
        assert_eq!(style.dimdsep, i16::from(b','), "{name}");
        assert!(style.dimtofl, "{name}");
    }
}

#[test]
#[ignore = "needs tools/fetch_codec_samples.py"]
fn every_linear_and_aligned_dimension_of_example_2000_is_its_stored_block() {
    // AutoCAD made these blocks: ours must make the same lines, arrows,
    // text and points from the same dimension.
    let source = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../target/corpus/libredwg/example_2000.dwg");
    let doc = Document::open(&source).unwrap();
    let cad = doc.cad();
    let mut compared = 0;
    for e in cad.entities() {
        let EntityType::Dimension(dim) = e else {
            continue;
        };
        if !matches!(dim.as_ref(), Dimension::Linear(_) | Dimension::Aligned(_)) {
            continue;
        }
        let stored: Vec<&EntityType> = cad.entities_in_block(&dim.base().block_name).collect();
        let made = generate(cad, dim, &e.as_entity().common().layer).unwrap();
        let key = |e: &EntityType| -> Vec<String> {
            let p = |v: Vector3| format!("{:.3},{:.3}", v.x, v.y);
            match e {
                EntityType::Line(l) => {
                    let mut ends = [p(l.start), p(l.end)];
                    ends.sort();
                    vec![format!("LINE {} {}", ends[0], ends[1])]
                }
                EntityType::Solid(s) => vec![format!(
                    "SOLID {} {} {}",
                    p(s.first_corner),
                    p(s.second_corner),
                    p(s.third_corner)
                )],
                EntityType::MText(m) => vec![format!(
                    "MTEXT {} {} {:.3} {:.4}",
                    m.value,
                    p(m.insertion_point),
                    m.height,
                    m.rotation
                )],
                EntityType::Point(pt) => vec![format!("POINT {}", p(pt.location))],
                other => vec![other.as_entity().entity_type().to_string()],
            }
        };
        let mut want: Vec<String> = stored.iter().flat_map(|e| key(e)).collect();
        let mut got: Vec<String> = made.iter().flat_map(key).collect();
        want.sort();
        got.sort();
        assert_eq!(got, want, "{}", dim.base().block_name);
        compared += 1;
    }
    assert!(compared >= 5, "{compared} dimensions compared");
}

/// Every line the whole drawing draws, its ends rounded.
fn drawn_lines(doc: &Document) -> Vec<((f64, f64), (f64, f64))> {
    let r = |v: f64| (v * 1e4).round() / 1e4 + 0.0;
    doc.drawing_all()
        .into_iter()
        .flat_map(|(_, items)| items)
        .filter_map(|i| match i.shape {
            crate::Shape::Line(l) => Some((
                (r(l.start().x()), r(l.start().y())),
                (r(l.end().x()), r(l.end().y())),
            )),
            _ => None,
        })
        .collect()
}

#[test]
fn a_dimension_stored_without_its_block_is_drawn_by_the_generator() {
    let mut doc = Document::new();
    let dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    let handle = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(handle.value());
    let drawn = drawn_lines(&doc);
    // The extension lines, from DIMEXO off the points to DIMEXE past the
    // line, and the line between the arrows.
    assert!(drawn.contains(&((0.0, 0.625), (0.0, 11.25))), "{drawn:?}");
    assert!(drawn.contains(&((100.0, 0.625), (100.0, 11.25))));
    assert!(drawn.contains(&((2.5, 10.0), (97.5, 10.0))));
    // Nothing is written to the drawing.
    let EntityType::Dimension(kept) = doc.cad().get_entity(handle).unwrap() else {
        panic!("a dimension");
    };
    assert!(kept.base().block_name.is_empty());
}

#[test]
fn a_dimensional_constraint_is_still_decomposed_as_before() {
    let mut doc = Document::new();
    let mut dim = linear(v(0.0, 0.0), v(100.0, 0.0), v(100.0, 10.0), 0.0);
    let reactor = doc.cad_mut().allocate_handle();
    let object = AssociativeObject {
        handle: reactor,
        dxf_name: "ACDBASSOCDEPENDENCY".into(),
        ..AssociativeObject::default()
    };
    doc.cad_mut()
        .objects
        .insert(reactor, ObjectType::Associative(object));
    dim.base_mut().common.reactors.push(reactor);
    let handle = doc
        .cad_mut()
        .add_entity(EntityType::Dimension(Box::new(dim)))
        .unwrap();
    doc.sync_entity(handle.value());
    let drawn = drawn_lines(&doc);
    // Not the generator's line between the arrows.
    assert!(!drawn.contains(&((2.5, 10.0), (97.5, 10.0))), "{drawn:?}");
    assert!(!drawn.is_empty());
}
