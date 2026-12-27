use std::f64::consts::{FRAC_PI_2, PI};

use super::*;
use crate::entity::EntityId;
use crate::table_edit::TableEdit;
use crate::table_edit::tests::{edit, read_back, table, write};
use crate::table_format::CellFormat;
use crate::table_rules::tests::{give, rule, schedule};
use crate::table_rules::{IconSet, RuleChange};
use crate::translate::handle;

/// What the block of table `id` is made of.
fn parts(doc: &Document, id: EntityId) -> Vec<EntityType> {
    let record = crate::tables::block_record(doc.cad(), table(doc, id)).unwrap();
    doc.cad().entities_in_block(&record.name).cloned().collect()
}

fn text(doc: &Document, id: EntityId, says: &str) -> acadrust::entities::MText {
    let mut texts = parts(doc, id).into_iter().filter_map(|part| match part {
        EntityType::MText(text) if text.value.contains(says) => Some(*text),
        _ => None,
    });
    texts.next().unwrap_or_else(|| panic!("{says}"))
}

fn hatches(doc: &Document, id: EntityId) -> Vec<Hatch> {
    let hatch = |part| match part {
        EntityType::Hatch(hatch) => Some(*hatch),
        _ => None,
    };
    parts(doc, id).into_iter().filter_map(hatch).collect()
}

fn solids(doc: &Document, id: EntityId) -> Vec<(Color, [f64; 4])> {
    let solid = |part| match part {
        EntityType::Solid(s) => {
            let (a, b) = (s.first_corner, s.fourth_corner);
            Some((
                s.common.color,
                [a.x, b.x, a.y, b.y].map(|v| (v * 1e6).round() / 1e6),
            ))
        }
        _ => None,
    };
    parts(doc, id).into_iter().filter_map(solid).collect()
}

/// The points of the outer edge of `hatch`.
fn points(hatch: &Hatch) -> Vec<[f64; 3]> {
    let BoundaryEdge::Polyline(edge) = &hatch.paths[0].edges[0] else {
        panic!("{:?}", hatch.paths);
    };
    let point = |p: &Vector3| [p.x, p.y, p.z];
    edge.vertices.iter().map(point).collect()
}

const RED: Color = Color::Rgb {
    r: 0xC0,
    g: 0,
    b: 0,
};

#[test]
fn a_rule_changes_what_is_drawn_and_not_the_cells() {
    let (mut doc, id) = schedule(["5", "20", "7", "8", "9", "10"]);
    let before = (table(&doc, id).rows.clone(), parts(&doc, id).len());
    let format = "fill=#FFC7CE|text=#9C0006|bold=1|italic=1|underline=1|strike=1";
    give(
        &mut doc,
        id,
        &[&format!("value|cells=C3:C8|is=above|value=10|{format}")],
    );
    assert_eq!(table(&doc, id).rows, before.0);
    assert_eq!(parts(&doc, id).len(), before.1 + 1);
    // C4: from 100 to 150, under the title, the header and a row.
    let pink = Color::Rgb {
        r: 0xFF,
        g: 0xC7,
        b: 0xCE,
    };
    assert_eq!(solids(&doc, id), [(pink, [100.0, 150.0, -29.0, -38.0])]);
    let shown = text(&doc, id, "20");
    assert_eq!(shown.value, "{\\fArial|b1|i1|c0|p0;\\L\\K20}");
    assert_eq!(
        shown.common.color,
        Color::Rgb {
            r: 0x9C,
            g: 0,
            b: 6
        }
    );
    assert_eq!(text(&doc, id, "7").common.color, Color::ByBlock);

    // As its number changes, or its rules go.
    write(&mut doc, id, 3, 2, "2");
    assert_eq!(solids(&doc, id), []);
    write(&mut doc, id, 3, 2, "20");
    assert_eq!(solids(&doc, id).len(), 1);
    edit(&mut doc, id, TableEdit::Rules(RuleChange::Clear(None)));
    assert_eq!(solids(&doc, id), []);
    assert_eq!(text(&doc, id, "20").value, "20");
}

#[test]
fn a_text_with_codes_of_its_own_is_struck_through() {
    let (mut doc, id) = schedule(["5", "", "", "", "", ""]);
    let Some(EntityType::Table(table)) = doc.cad_mut().get_entity_mut(handle(id)) else {
        panic!("a table");
    };
    table.rows[2].cells[2].set_text("a {\\Lb}");
    give(&mut doc, id, &["filled|cells=C3|strike=1"]);
    assert_eq!(text(&doc, id, "a").value, "{\\Ka {\\Lb}}");
}

#[test]
fn a_text_over_a_fill_is_read() {
    let (mut doc, id) = schedule(["5", "", "", "", "", ""]);
    let color = |doc: &mut Document, format: &str| {
        give(doc, id, &[&format!("filled|cells=C3:C8|{format}")]);
        text(doc, id, "5").common.color
    };
    let white = Color::Rgb {
        r: 255,
        g: 255,
        b: 255,
    };
    let over_dark = color(&mut doc, "fill=#202020");
    assert_eq!(over_dark, white);
    let over_light = color(&mut doc, "fill=#FFFFC0");
    assert!(over_light != white && over_light != Color::ByBlock);
    assert_eq!(color(&mut doc, "text=#C00000|fill=#FFFFC0"), RED);
}

#[test]
fn what_the_user_gave_a_cell_stays_under_a_rule() {
    let (mut doc, id) = schedule(["5", "6", "", "", "", ""]);
    let bold = CellFormat::Emphasis {
        bold: Some(true),
        italic: None,
        underline: None,
    };
    edit(&mut doc, id, TableEdit::Format([2, 2, 2, 2], bold));
    give(&mut doc, id, &["filled|cells=C3:C8|italic=1"]);
    assert_eq!(text(&doc, id, "5").value, "{\\fArial|b1|i1|c0|p0;5}");
    assert_eq!(text(&doc, id, "6").value, "{\\Q15;6}");
}

#[test]
fn a_rule_shows_numbers_its_way() {
    let (mut doc, id) = schedule(["1234.5", "=1000*2", "50%", "=DATE(2027,1,5)", "x", ""]);
    let number = "number=%lu2%pr1%th44%ps[,  m]|counts=distance";
    give(&mut doc, id, &[&format!("filled|cells=C3:C8|{number}")]);
    for shown in ["1,234.5  m", "2,000.0  m", "0.5  m", "05/01/2027", "x"] {
        assert_eq!(text(&doc, id, shown).value, shown);
    }
    assert_eq!(doc.table_cell(id, 2, 2).unwrap().text, "1234.5");
}

#[test]
fn a_line_goes_round_a_cell() {
    let (mut doc, id) = schedule(["5", "", "", "", "", ""]);
    give(&mut doc, id, &["filled|cells=C3|outline=#C00000"]);
    let parts = parts(&doc, id);
    // Over the others.
    let ends = |part: &EntityType| match part {
        EntityType::Line(l) => (l.common.color, [l.start.x, l.start.y, l.end.x, l.end.y]),
        other => panic!("{other:?}"),
    };
    let last: Vec<_> = parts[parts.len() - 4..].iter().map(ends).collect();
    let sides = [
        [100.0, -20.0, 150.0, -20.0],
        [150.0, -20.0, 150.0, -29.0],
        [150.0, -29.0, 100.0, -29.0],
        [100.0, -29.0, 100.0, -20.0],
    ];
    assert_eq!(last, sides.map(|ends| (RED, ends)));
}

#[test]
fn a_bar_fades_from_the_axis_or_is_all_of_a_color() {
    let (mut doc, id) = schedule(["-10", "30", "", "", "", ""]);
    let bar = |more: &str| {
        format!("bar|cells=C3:C8|color=#4A90D0|limit=automatic |limit=automatic {more}")
    };
    give(&mut doc, id, &[&bar("")]);
    let found = hatches(&doc, id);
    assert_eq!(found.len(), 2);
    let own = &found[0].gradient_color;
    assert!(own.enabled && own.name == "LINEAR" && own.colors.len() == 2);
    assert_eq!((own.angle, found[1].gradient_color.angle), (PI, 0.0));
    let blue = Color::Rgb {
        r: 0x4A,
        g: 0x90,
        b: 0xD0,
    };
    assert_eq!(found[1].gradient_color.colors[0].color, blue);
    assert_eq!(
        found[0].common.color,
        Color::Rgb {
            r: 0xE0,
            g: 0x52,
            b: 0x5A
        }
    );
    // Texts of 4.5: 0.9 from the lines; the axis a quarter of the way.
    let xs = |hatch: &Hatch| {
        let xs: Vec<f64> = points(hatch).iter().map(|p| p[0]).collect();
        [
            xs.iter().copied().fold(f64::MAX, f64::min),
            xs.iter().copied().fold(f64::MIN, f64::max),
        ]
        .map(|x| (x * 1e6).round() / 1e6)
    };
    assert_eq!(xs(&found[0]), [100.9, 112.95]);
    assert_eq!(xs(&found[1]), [112.95, 149.1]);
    let axes = parts(&doc, id).into_iter().filter(|part| match part {
        EntityType::Line(l) => (l.start.x - 112.95).abs() < 1e-6 && l.start.x == l.end.x,
        _ => false,
    });
    assert_eq!(axes.count(), 2);

    give(&mut doc, id, &[&bar("|solid=1")]);
    let found = solids(&doc, id);
    assert_eq!(found[1], (blue, [112.95, 149.1, -29.9, -37.1]));
    assert_eq!(hatches(&doc, id).len(), 0);
    assert_eq!(text(&doc, id, "30").value, "30");
    // Without their numbers, and with none for 0.
    write(&mut doc, id, 2, 2, "0");
    give(&mut doc, id, &[&bar("|only=1")]);
    assert_eq!(hatches(&doc, id).len(), 1);
    let shown = parts(&doc, id)
        .into_iter()
        .any(|p| matches!(p, EntityType::MText(t) if t.value == "30"));
    assert!(!shown);
}

#[test]
fn an_icon_is_at_the_left_and_moves_a_text_that_begins_there() {
    let (mut doc, id) = schedule(["71", "72", "73", "", "", ""]);
    let set = "icons|cells=C3:C8|set=3 lights|limit=number 73|limit=number 72";
    let middle = text(&doc, id, "71").insertion_point;
    give(&mut doc, id, &[set]);
    assert_eq!(text(&doc, id, "71").insertion_point, middle);
    let found = hatches(&doc, id);
    let colors: Vec<_> = found.iter().map(|h| h.common.color).collect();
    assert_eq!(colors, [BAD, FAIR, GOOD].map(rgb));
    // A circle, 13 of 16 of an icon as high as 1.2 letters of 4.5.
    let size = 5.4;
    let round = points(&found[0]);
    let near = |a: f64, b: f64| assert!((a - b).abs() < 1e-9, "{a} {b}");
    near(round[0][0], 100.9 + size * 14.5 / 16.0);
    near(round[1][0], 100.9 + size * 1.5 / 16.0);
    near(round[0][1], -24.5);
    assert_eq!(round.iter().map(|p| p[2]).collect::<Vec<_>>(), [1.0, 1.0]);

    let across = Some(crate::table_edit::CellSide::Start);
    let align = TableEdit::Align {
        cells: [2, 2, 2, 2],
        across,
        up: None,
    };
    edit(&mut doc, id, align);
    near(
        text(&doc, id, "71").insertion_point.x,
        100.0 + 0.9 + size + 0.9,
    );
    give(&mut doc, id, &[&format!("{set}|only=1")]);
    let some = parts(&doc, id)
        .iter()
        .any(|p| matches!(p, EntityType::MText(t) if t.value == "71"));
    assert!(!some);
}

#[test]
fn every_icon_is_drawn_in_its_box() {
    for set in IconSet::ALL {
        let mut all = std::collections::HashSet::new();
        for at in 0..set.count() {
            let mut parts = Vec::new();
            draw_icon("0", (*set, at), [100.0, 200.0], 16.0, &mut parts);
            assert!(!parts.is_empty());
            for part in &parts {
                let inside = |x: f64, y: f64| {
                    let near = 1e-9;
                    assert!((100.0 - near..=116.0 + near).contains(&x), "{set:?} {at}");
                    assert!((200.0 - near..=216.0 + near).contains(&y), "{set:?} {at}");
                };
                match part {
                    EntityType::Hatch(h) => points(h).iter().for_each(|p| inside(p[0], p[1])),
                    EntityType::Solid(s) => {
                        inside(s.first_corner.x, s.first_corner.y);
                        inside(s.fourth_corner.x, s.fourth_corner.y);
                    }
                    EntityType::LwPolyline(l) => {
                        assert_eq!(l.constant_width, 1.5);
                        l.vertices
                            .iter()
                            .for_each(|v| inside(v.location.x, v.location.y));
                    }
                    other => panic!("{other:?}"),
                }
            }
            assert!(
                all.insert(format!("{parts:?}")),
                "{set:?} {at} is as another"
            );
        }
    }
    // An arrow turns to the right, and then down.
    let tip = |set, at| {
        let mut parts = Vec::new();
        draw_icon("0", (set, at), [0.0, 0.0], 16.0, &mut parts);
        let EntityType::Hatch(hatch) = &parts[0] else {
            panic!()
        };
        let [x, y, _] = points(hatch)[0];
        let angle = (y - 8.0).atan2(x - 8.0) / FRAC_PI_2;
        (angle * 1e6).round() / 1e6
    };
    assert_eq!(
        [0, 1, 2].map(|at| tip(IconSet::Arrows3, at)),
        [1.0, 0.0, -1.0]
    );
    assert_eq!(
        [0, 1, 2, 3].map(|at| tip(IconSet::Arrows4, at)),
        [1.0, 0.5, -0.5, -1.0]
    );
    assert_eq!(
        [0, 1, 2, 3, 4].map(|at| tip(IconSet::Arrows5, at)),
        [1.0, 0.5, 0.0, -0.5, -1.0]
    );
}

#[test]
fn what_the_rules_draw_is_kept_in_every_version() {
    let make = || {
        let (mut doc, id) = schedule(["-1", "2", "=1+2", "4", "5", "6"]);
        let rules = [
            "bar|cells=C3:C8|color=#4A90D0|limit=automatic |limit=automatic ",
            "icons|cells=C3:C8|set=3 symbols|limit=percent 67|limit=percent 33",
            "value|cells=C3:C8|is=above|value=3|fill=#FFC7CE|strike=1|outline=#C00000",
        ];
        give(&mut doc, id, &rules);
        (doc, id)
    };
    let (doc, id) = make();
    let kinds = |doc: &Document, id| {
        let kind = |part: EntityType| part.as_entity().entity_type().to_owned();
        parts(doc, id).into_iter().map(kind).collect::<Vec<_>>()
    };
    let was = kinds(&doc, id);
    read_back(make, |read, id, case| {
        assert_eq!(kinds(read, id), was, "{case}");
        // And made again as it was.
        write(read, id, 2, 0, "x");
        write(read, id, 2, 0, "1");
        assert_eq!(kinds(read, id), was, "{case} again");
    });
}

#[test]
fn a_table_with_no_block_is_drawn_with_its_rules() {
    let (mut doc, id) = schedule(["5", "", "", "", "", ""]);
    give(&mut doc, id, &["filled|cells=C3:C8|fill=#FFC7CE"]);
    let (made, _) = crate::tables::made_parts(&doc, table(&doc, id)).unwrap();
    assert_eq!(made.len(), parts(&doc, id).len());
    let rules = doc.table_rules(id).unwrap();
    assert_eq!(rules, [rule("filled|cells=C3:C8|fill=#FFC7CE")]);
}
