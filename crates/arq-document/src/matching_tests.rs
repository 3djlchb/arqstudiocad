//! MATCHPROP gives a source's properties to a target: the basic ones, the
//! thickness, a polyline's uniform width and linetype generation; only the
//! settings chosen, and nothing when the target already matches.
use acadrust::entities::Hatch;
use acadrust::types::{LineWeight, Transparency, Vector2};
use arq_geometry::{Circle, Line, Point2};

use super::*;
use crate::entity::{Color, PlanGeometry};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

fn line(doc: &mut Document) -> EntityId {
    let layer = doc.current_layer().id();
    let plan = PlanGeometry::new(Line::new(p(0.0, 0.0), p(1.0, 0.0)).unwrap().into());
    doc.add_entity(plan, layer).unwrap()
}

fn circle(doc: &mut Document) -> EntityId {
    let layer = doc.current_layer().id();
    let plan = PlanGeometry::new(Circle::new(p(5.0, 5.0), 1.0).unwrap().into());
    doc.add_entity(plan, layer).unwrap()
}

fn raw(doc: &Document, id: EntityId) -> &EntityType {
    doc.cad().get_entity(handle(id)).unwrap()
}

fn polyline(doc: &mut Document, constant: f64, widths: &[(f64, f64)]) -> EntityId {
    let mut poly = LwPolyline::new();
    for (k, x) in [0.0, 1.0, 2.0].into_iter().enumerate() {
        poly.add_point_with_bulge(Vector2::new(x, 0.0), 0.0);
        if let Some(&(a, b)) = widths.get(k) {
            poly.vertices[k].start_width = a;
            poly.vertices[k].end_width = b;
        }
    }
    poly.constant_width = constant;
    doc.cad_mut()
        .add_entity(EntityType::LwPolyline(poly))
        .unwrap()
        .value()
}

/// A source line on its own layer, with every basic property set.
fn styled_source(doc: &mut Document) -> EntityId {
    let walls = doc.create_layer("A-WALLS").unwrap();
    let source = line(doc);
    doc.set_entity_layer(source, walls).unwrap();
    doc.set_entity_color(source, Color::Index(3)).unwrap();
    let EntityType::Line(l) = doc.cad_mut().get_entity_mut(handle(source)).unwrap() else {
        unreachable!()
    };
    l.common.linetype_scale = 2.5;
    l.common.line_weight = LineWeight::Value(50);
    l.common.transparency = Transparency::from_percent(40.0);
    l.thickness = 4.0;
    source
}

#[test]
fn every_basic_property_and_the_thickness_go_to_the_target() {
    let mut doc = Document::new();
    let source = styled_source(&mut doc);
    let target = circle(&mut doc);
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let (from, to) = (raw(&doc, source).common(), raw(&doc, target).common());
    assert_eq!(to.layer, "A-WALLS");
    assert_eq!(to.layer_handle, from.layer_handle);
    assert_eq!(to.color, from.color);
    assert_eq!(to.linetype_scale, 2.5);
    assert_eq!(to.line_weight, LineWeight::Value(50));
    assert_eq!(to.transparency, from.transparency);
    let EntityType::Circle(c) = raw(&doc, target) else {
        unreachable!()
    };
    assert_eq!(c.thickness, 4.0);
    assert_eq!(doc.entity(target).unwrap().color(), Color::Index(3));
    assert!(doc.check_model().is_empty());
    assert!(
        !doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap(),
        "already matching: nothing changes"
    );
}

#[test]
fn only_the_properties_chosen_go() {
    let mut doc = Document::new();
    let source = styled_source(&mut doc);
    let target = line(&mut doc);
    let only_color = MatchSettings {
        color: true,
        ..MatchSettings::NONE
    };
    assert!(doc.match_properties(source, target, only_color).unwrap());
    let to = raw(&doc, target).common();
    assert_eq!(doc.entity(target).unwrap().color(), Color::Index(3));
    assert_ne!(to.layer, "A-WALLS");
    assert_eq!(to.linetype_scale, 1.0);
    let EntityType::Line(l) = raw(&doc, target) else {
        unreachable!()
    };
    assert_eq!(l.thickness, 0.0);
    assert!(
        !doc.match_properties(source, target, MatchSettings::NONE)
            .unwrap()
    );
}

#[test]
fn a_polyline_gives_a_uniform_width_and_its_linetype_generation() {
    let mut doc = Document::new();
    let source = polyline(&mut doc, 0.5, &[]);
    let EntityType::LwPolyline(s) = doc.cad_mut().get_entity_mut(handle(source)).unwrap() else {
        unreachable!()
    };
    s.plinegen = true;
    let target = polyline(&mut doc, 0.0, &[(0.1, 0.2), (0.3, 0.4)]);
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let EntityType::LwPolyline(t) = raw(&doc, target) else {
        unreachable!()
    };
    assert!(t.plinegen);
    assert_eq!(t.constant_width, 0.5);
    assert!(
        t.vertices
            .iter()
            .all(|v| v.start_width == 0.0 && v.end_width == 0.0)
    );
}

#[test]
fn a_varying_width_is_not_given_as_in_autocad() {
    let mut doc = Document::new();
    let source = polyline(&mut doc, 0.0, &[(0.1, 0.9), (0.9, 0.1)]);
    let target = polyline(&mut doc, 0.25, &[]);
    doc.match_properties(source, target, MatchSettings::ALL)
        .unwrap();
    let EntityType::LwPolyline(t) = raw(&doc, target) else {
        unreachable!()
    };
    assert_eq!(t.constant_width, 0.25, "its own width kept");
}

#[test]
fn matched_properties_survive_dwg_and_dxf() {
    let mut doc = Document::new();
    let source = styled_source(&mut doc);
    let target = circle(&mut doc);
    doc.match_properties(source, target, MatchSettings::ALL)
        .unwrap();
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    let dwg = Document::read(
        doc.to_dwg_bytes().unwrap(),
        crate::format::FileFormat::Dwg,
        std::path::Path::new("matchprop.dwg"),
    )
    .unwrap();
    for back in [dxf, dwg] {
        let circles: Vec<_> = back
            .cad()
            .entities()
            .filter_map(|e| match e {
                EntityType::Circle(c) => Some(c.clone()),
                _ => None,
            })
            .collect();
        let [c] = &circles[..] else {
            panic!("{} circles", circles.len())
        };
        assert_eq!(c.common.layer, "A-WALLS");
        assert_eq!(c.common.linetype_scale, 2.5);
        assert_eq!(c.common.line_weight, LineWeight::Value(50));
        assert_eq!(c.common.transparency, Transparency::from_percent(40.0));
        assert_eq!(c.thickness, 4.0);
        let id = c.common.handle.value();
        assert_eq!(back.entity(id).unwrap().color(), Color::Index(3));
    }
}

/// A text in a style of its own, `ROTULO`, height 2.5, narrowed and slanted.
fn styled_text(doc: &mut Document) -> EntityId {
    let mut style = acadrust::tables::TextStyle::new("ROTULO");
    style.handle = doc.cad_mut().allocate_handle();
    doc.cad_mut().text_styles.add(style).unwrap();
    let id = doc.add_text("A-101", p(0.0, 0.0), 2.5, 0.3).unwrap();
    let EntityType::Text(t) = doc.cad_mut().get_entity_mut(handle(id)).unwrap() else {
        unreachable!()
    };
    t.style = "ROTULO".to_owned();
    t.width_factor = 0.8;
    t.oblique_angle = 0.25;
    id
}

#[test]
fn a_text_gives_its_style_height_width_and_slant_but_not_its_rotation() {
    let mut doc = Document::new();
    let source = styled_text(&mut doc);
    let target = doc.add_text("B-202", p(9.0, 9.0), 1.0, 0.0).unwrap();
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let EntityType::Text(t) = raw(&doc, target) else {
        unreachable!()
    };
    assert_eq!(
        (t.style.as_str(), t.height, t.width_factor, t.oblique_angle),
        ("ROTULO", 2.5, 0.8, 0.25)
    );
    assert_eq!(t.rotation, 0.0, "its own rotation");
    assert_eq!(t.value, "B-202", "its own words");
    assert!(doc.check_model().is_empty());
}

#[test]
fn an_mtext_takes_and_gives_only_the_style_and_height() {
    let mut doc = Document::new();
    let source = styled_text(&mut doc);
    let mtext = doc
        .add_mtext("Notes", p(0.0, 5.0), 1.0, 0.0, 10.0, "TopLeft")
        .unwrap();
    assert!(
        doc.match_properties(source, mtext, MatchSettings::ALL)
            .unwrap()
    );
    let EntityType::MText(m) = raw(&doc, mtext) else {
        unreachable!()
    };
    assert_eq!((m.style.as_str(), m.height), ("ROTULO", 2.5));
    // Back to a text: its width factor and slant stay its own.
    let text = doc.add_text("C", p(0.0, 8.0), 1.0, 0.0).unwrap();
    let EntityType::Text(t) = doc.cad_mut().get_entity_mut(handle(text)).unwrap() else {
        unreachable!()
    };
    (t.width_factor, t.oblique_angle) = (0.6, 0.1);
    doc.match_properties(mtext, text, MatchSettings::ALL)
        .unwrap();
    let EntityType::Text(t) = raw(&doc, text) else {
        unreachable!()
    };
    assert_eq!((t.style.as_str(), t.height), ("ROTULO", 2.5));
    assert_eq!(
        (t.width_factor, t.oblique_angle),
        (0.6, 0.1),
        "its own kept"
    );
}

#[test]
fn the_text_setting_off_leaves_texts_alone() {
    let mut doc = Document::new();
    let source = styled_text(&mut doc);
    let target = doc.add_text("D", p(0.0, 3.0), 1.0, 0.0).unwrap();
    let without_text = MatchSettings {
        text: false,
        ..MatchSettings::ALL
    };
    doc.match_properties(source, target, without_text).unwrap();
    let EntityType::Text(t) = raw(&doc, target) else {
        unreachable!()
    };
    assert_eq!(t.height, 1.0);
    assert_ne!(t.style, "ROTULO");
}

#[test]
fn a_texts_look_survives_dwg_and_dxf() {
    let mut doc = Document::new();
    let source = styled_text(&mut doc);
    let target = doc.add_text("E", p(0.0, 4.0), 1.0, 0.0).unwrap();
    doc.match_properties(source, target, MatchSettings::ALL)
        .unwrap();
    let dxf = Document::from_dxf_bytes(doc.to_dxf_bytes().unwrap()).unwrap();
    let dwg = Document::read(
        doc.to_dwg_bytes().unwrap(),
        crate::format::FileFormat::Dwg,
        std::path::Path::new("text.dwg"),
    )
    .unwrap();
    for back in [dxf, dwg] {
        let found: Vec<_> = back
            .cad()
            .entities()
            .filter_map(|e| match e {
                EntityType::Text(t) if t.value == "E" => Some(t.clone()),
                _ => None,
            })
            .collect();
        let [t] = &found[..] else {
            panic!("{} texts", found.len())
        };
        assert_eq!(t.style, "ROTULO");
        assert_eq!(t.height, 2.5);
        assert!((t.width_factor - 0.8).abs() < 1e-12);
        assert!((t.oblique_angle - 0.25).abs() < 1e-12);
    }
}

#[test]
fn a_target_read_from_dwg_is_saved_with_what_it_was_given() {
    // A drawing read from DWG keeps each entity's bytes, to write it again
    // as it came while untouched; MATCHPROP worked on a copy holding them,
    // so the target was written as it was, its layer and scale lost, and
    // the safe save refused the file (maintainer, 2026-12-02).
    let mut doc = Document::new();
    let source = styled_source(&mut doc);
    let target = circle(&mut doc);
    let folder = tempfile::tempdir().unwrap();
    let first = folder.path().join("first.dwg");
    doc.save(&first).unwrap();
    let mut doc = Document::open(&first).unwrap();
    assert!(
        raw(&doc, target).common().raw_record.is_some(),
        "read as it came"
    );
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let second = folder.path().join("second.dwg");
    doc.save(&second)
        .expect("the safe save reads back what was given");
    let reopened = Document::open(&second).unwrap();
    let to = raw(&reopened, target).common();
    assert_eq!(to.layer, "A-WALLS");
    assert_eq!(to.linetype_scale, 2.5);
    assert_eq!(to.line_weight, LineWeight::Value(50));
}

/// A hatch with a pattern of two lines, the first starting at `origin`.
fn hatch(doc: &mut Document, name: &str, origin: Vector2, scale: f64) -> EntityId {
    use acadrust::entities::{
        BoundaryEdge, BoundaryPath, HatchPattern, HatchPatternLine, PolylineEdge,
    };
    let mut pattern = HatchPattern::new(name);
    for (k, angle) in [0.0, 0.5].into_iter().enumerate() {
        pattern.add_line(HatchPatternLine {
            angle,
            base_point: Vector2::new(origin.x, origin.y + k as f64),
            offset: Vector2::new(0.0, 3.0 * scale),
            dash_lengths: vec![2.0 * scale, -scale],
        });
    }
    let mut h = Hatch::with_pattern(pattern);
    h.pattern_scale = scale;
    let square = vec![
        Vector2::new(0.0, 0.0),
        Vector2::new(10.0, 0.0),
        Vector2::new(10.0, 10.0),
        Vector2::new(0.0, 10.0),
    ];
    let mut path = BoundaryPath::new();
    path.add_edge(BoundaryEdge::Polyline(PolylineEdge::new(square, true)));
    h.add_path(path);
    doc.cad_mut()
        .add_entity(EntityType::Hatch(Box::new(h)))
        .unwrap()
        .value()
}

fn as_hatch(doc: &Document, id: EntityId) -> &Hatch {
    let EntityType::Hatch(h) = raw(doc, id) else {
        unreachable!()
    };
    h
}

#[test]
fn a_hatch_gives_its_pattern_keeping_the_targets_origin() {
    // AutoCAD gives the pattern, its angle and scale, but the target's
    // pattern stays where it started, as HATCHORIGIN set it.
    let mut doc = Document::new();
    let source = hatch(&mut doc, "BRICK", Vector2::new(10.0, 20.0), 2.0);
    let target = hatch(&mut doc, "NET", Vector2::new(3.0, 4.0), 1.0);
    assert!(
        doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap()
    );
    let (from, to) = (as_hatch(&doc, source), as_hatch(&doc, target));
    assert_eq!(to.pattern.name, "BRICK");
    assert_eq!(to.pattern_scale, 2.0);
    assert_eq!(to.paths, hatch_paths(), "the boundary is the target's");
    let origins: Vec<_> = to.pattern.lines.iter().map(|l| l.base_point).collect();
    assert_eq!(origins, [Vector2::new(3.0, 4.0), Vector2::new(3.0, 5.0)]);
    let dashes: Vec<_> = to.pattern.lines.iter().map(|l| &l.dash_lengths).collect();
    assert_eq!(
        dashes,
        from.pattern
            .lines
            .iter()
            .map(|l| &l.dash_lengths)
            .collect::<Vec<_>>()
    );
    assert!(
        !doc.match_properties(source, target, MatchSettings::ALL)
            .unwrap(),
        "already matching: nothing"
    );
}

#[test]
fn a_hatch_gives_the_color_behind_its_pattern() {
    use acadrust::xdata::{ExtendedDataRecord, XDataValue};
    let mut doc = Document::new();
    let source = hatch(&mut doc, "NET", Vector2::new(0.0, 0.0), 1.0);
    let target = hatch(&mut doc, "NET", Vector2::new(0.0, 0.0), 1.0);
    let mut record = ExtendedDataRecord::new("HATCHBACKGROUNDCOLOR");
    record.add_value(XDataValue::Integer32(0xC300_0003_u32 as i32));
    let data = &mut doc
        .cad_mut()
        .get_entity_mut(handle(source))
        .unwrap()
        .common_mut()
        .extended_data;
    data.add_record(record);
    let color = |doc: &Document| crate::hatch_shapes::background_of(as_hatch(doc, target));
    let mut give = |from, to| doc.match_properties(from, to, MatchSettings::ALL).unwrap();
    assert!(give(source, target));
    assert!(!give(source, target), "already matching: nothing");
    assert_eq!(color(&doc), Some(crate::Color::Index(3)));
    // And none, when the source has none.
    let bare = hatch(&mut doc, "NET", Vector2::new(0.0, 0.0), 1.0);
    assert!(
        doc.match_properties(bare, target, MatchSettings::ALL)
            .unwrap()
    );
    assert_eq!(color(&doc), None);
}

fn hatch_paths() -> Vec<acadrust::entities::BoundaryPath> {
    let mut doc = Document::new();
    let id = hatch(&mut doc, "ANY", Vector2::new(0.0, 0.0), 1.0);
    as_hatch(&doc, id).paths.clone()
}

#[test]
fn the_hatch_setting_off_leaves_a_hatch_alone() {
    let mut doc = Document::new();
    let source = hatch(&mut doc, "BRICK", Vector2::new(10.0, 20.0), 2.0);
    let target = hatch(&mut doc, "NET", Vector2::new(3.0, 4.0), 1.0);
    let settings = MatchSettings {
        hatch: false,
        ..MatchSettings::ALL
    };
    assert!(!doc.match_properties(source, target, settings).unwrap());
    assert_eq!(as_hatch(&doc, target).pattern.name, "NET");
}

#[test]
fn a_matched_hatch_survives_dwg() {
    let mut doc = Document::new();
    let source = hatch(&mut doc, "BRICK", Vector2::new(10.0, 20.0), 2.0);
    let target = hatch(&mut doc, "NET", Vector2::new(3.0, 4.0), 1.0);
    doc.match_properties(source, target, MatchSettings::ALL)
        .unwrap();
    let back = Document::read(
        doc.to_dwg_bytes().unwrap(),
        crate::format::FileFormat::Dwg,
        std::path::Path::new("hatch.dwg"),
    )
    .unwrap();
    let to = as_hatch(&back, target);
    assert_eq!((to.pattern.name.as_str(), to.pattern_scale), ("BRICK", 2.0));
    assert_eq!(to.pattern.lines[0].base_point, Vector2::new(3.0, 4.0));
}

#[test]
fn a_table_and_a_multileader_give_their_style() {
    use acadrust::entities::{MultiLeader, Table};
    use acadrust::types::{Handle, Vector3};
    let mut doc = Document::new();
    let mut add = |e: EntityType| doc.cad_mut().add_entity(e).unwrap().value();
    let mut table = Table::new(Vector3::new(0.0, 0.0, 0.0), 2, 2);
    table.table_style_handle = Some(Handle::new(0x7A));
    let (table_source, table_target) = (
        add(EntityType::Table(Box::new(table))),
        add(EntityType::Table(Box::new(Table::new(
            Vector3::new(9.0, 0.0, 0.0),
            2,
            2,
        )))),
    );
    let mut leader = MultiLeader::new();
    leader.style_handle = Some(Handle::new(0x7B));
    let (leader_source, leader_target) = (
        add(EntityType::MultiLeader(Box::new(leader))),
        add(EntityType::MultiLeader(Box::new(MultiLeader::new()))),
    );
    let only = |table, multileader| MatchSettings {
        table,
        multileader,
        ..MatchSettings::NONE
    };
    assert!(
        !doc.match_properties(table_source, table_target, only(false, true))
            .unwrap()
    );
    assert!(
        doc.match_properties(table_source, table_target, only(true, false))
            .unwrap()
    );
    assert!(
        !doc.match_properties(leader_source, leader_target, only(true, false))
            .unwrap()
    );
    assert!(
        doc.match_properties(leader_source, leader_target, only(false, true))
            .unwrap()
    );
    let EntityType::Table(t) = raw(&doc, table_target) else {
        unreachable!()
    };
    assert_eq!(t.table_style_handle, Some(Handle::new(0x7A)));
    let EntityType::MultiLeader(m) = raw(&doc, leader_target) else {
        unreachable!()
    };
    assert_eq!(m.style_handle, Some(Handle::new(0x7B)));
}

#[test]
fn plot_style_material_and_shadow_go_each_by_its_setting() {
    let mut doc = Document::new();
    let source = line(&mut doc);
    let target = circle(&mut doc);
    let EntityType::Line(l) = doc.cad_mut().get_entity_mut(handle(source)).unwrap() else {
        unreachable!()
    };
    // ByBlock plot style and material; casts shadows but does not receive.
    l.common.plotstyle_flags = 0b01;
    l.common.material_flags = 0b01;
    l.common.shadow_flags = 2;
    let before = raw(&doc, target).common().clone();
    for (setting, check) in [
        (
            MatchSettings {
                plot_style: true,
                ..MatchSettings::NONE
            },
            (|c: &acadrust::entities::EntityCommon| c.plotstyle_flags) as fn(&_) -> u8,
        ),
        (
            MatchSettings {
                material: true,
                ..MatchSettings::NONE
            },
            |c| c.material_flags,
        ),
        (
            MatchSettings {
                shadow: true,
                ..MatchSettings::NONE
            },
            |c| c.shadow_flags,
        ),
    ] {
        assert!(doc.match_properties(source, target, setting).unwrap());
        let to = raw(&doc, target).common();
        assert_eq!(check(to), check(raw(&doc, source).common()));
        assert_ne!(check(&before), check(to));
    }
    let to = raw(&doc, target).common().clone();
    let folder = tempfile::tempdir().unwrap();
    let path = folder.path().join("styles.dwg");
    doc.save(&path).unwrap();
    let back = Document::open(&path).unwrap();
    let saved = raw(&back, target).common();
    assert_eq!(
        (
            saved.plotstyle_flags,
            saved.material_flags,
            saved.shadow_flags
        ),
        (to.plotstyle_flags, to.material_flags, to.shadow_flags)
    );
}
