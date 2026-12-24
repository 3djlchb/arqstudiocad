//! Tests of a drawing's hatch patterns (a submodule of `drawing_patterns`).

use super::*;
use acadrust::entities::HatchPattern;
use acadrust::types::Vector2;

/// A hatch of a pattern with a line at 30° and one of dashes and dots.
fn hatch(name: &str) -> Hatch {
    let line = |angle: f64, x, y, along: f64, across: f64, dashes: &[f64]| {
        let (sin, cos) = angle.to_radians().sin_cos();
        HatchPatternLine {
            angle: angle.to_radians(),
            base_point: Vector2::new(x, y),
            offset: Vector2::new(along * cos - across * sin, along * sin + across * cos),
            dash_lengths: dashes.to_vec(),
        }
    };
    let mut hatch = Hatch::new();
    hatch.is_solid = false;
    hatch.pattern = HatchPattern::new(name);
    hatch.pattern.lines = vec![
        line(30.0, 1.0, 2.0, 0.0, 3.0, &[]),
        line(120.0, 0.0, 0.5, 4.0, -5.0, &[6.0, -1.0, 0.0, -1.0]),
    ];
    hatch
}

fn drawing(hatches: impl IntoIterator<Item = Hatch>) -> Document {
    let mut doc = Document::new();
    for hatch in hatches {
        doc.cad_mut()
            .add_entity(EntityType::Hatch(Box::new(hatch)))
            .unwrap();
    }
    doc
}

fn close(a: &PatternLine, b: &PatternLine) {
    let values = |l: &PatternLine| {
        let head = [l.angle(), l.base().x(), l.base().y(), l.along(), l.across()];
        [&head[..], l.dashes()].concat()
    };
    let (a, b) = (values(a), values(b));
    assert_eq!(a.len(), b.len());
    for (a, b) in a.iter().zip(&b) {
        assert!((a - b).abs() < 1e-9, "{a} is not {b}");
    }
}

#[test]
fn a_hatchs_scale_angle_and_origin_are_undone() {
    let plain_one = drawing([hatch("OURS")]).hatch_patterns();
    let lines = &plain_one[0].definition.lines;
    close(
        &lines[1],
        &PatternLine::new(
            120f64.to_radians(),
            Point2::new(0.0, 0.5).unwrap(),
            4.0,
            -5.0,
            vec![6.0, -1.0, 0.0, -1.0],
        )
        .unwrap(),
    );
    let mut placed = hatch("OURS");
    placed.scale_pattern_about_origin(2.5);
    placed.pattern_scale = 2.5;
    placed.rotate_pattern_about_origin(-1.1);
    placed.pattern_angle = -1.1;
    assert!(placed.set_pattern_origin(Vector2::new(1000.0, -40.0)));
    let found = drawing([placed]).hatch_patterns();
    assert_eq!(found[0].definition.name, "OURS");
    for (a, b) in found[0].definition.lines.iter().zip(lines) {
        close(a, b);
    }
}

#[test]
fn a_pattern_is_listed_once_by_name_and_counted() {
    let mut solid = hatch("SOLID");
    solid.is_solid = true;
    let mut gradient = hatch("LINEAR");
    gradient.gradient_color.enabled = true;
    let mut typed = hatch("_USER");
    typed.pattern_type = HatchPatternType::UserDefined;
    let mut empty = hatch("EMPTY");
    empty.pattern.lines.clear();
    let mut flat = hatch("FLAT");
    flat.pattern.lines[0].offset = Vector2::new(0.0, 0.0);
    let doc = drawing([
        hatch("Wall"),
        solid,
        gradient,
        typed,
        empty,
        flat,
        hatch("bricks"),
        hatch("WALL "),
    ]);
    let listed: Vec<_> = doc
        .hatch_patterns()
        .into_iter()
        .map(|p| (p.definition.name, p.uses))
        .collect();
    assert_eq!(listed, [("bricks".to_owned(), 1), ("Wall".to_owned(), 2)]);
}

#[test]
fn a_new_drawing_is_metric_and_has_no_patterns() {
    let mut doc = Document::new();
    assert!(doc.is_metric() && doc.hatch_patterns().is_empty());
    doc.cad_mut().header.measurement = 0;
    assert!(!doc.is_metric());
}
