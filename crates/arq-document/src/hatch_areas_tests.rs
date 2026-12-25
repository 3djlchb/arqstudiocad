//! Tests of the areas HATCH finds (a submodule of `hatch_areas`). Their
//! sizes are worked out by hand in the comments.

use std::f64::consts::{FRAC_PI_2, PI};

use acadrust::entities::{Circle, Ellipse as CodecEllipse, Line as CodecLine, LwPolyline, Text};
use acadrust::types::{Vector2, Vector3};

use super::*;

pub(crate) fn drawing(entities: Vec<EntityType>) -> (Document, Vec<EntityId>) {
    let mut cad = acadrust::CadDocument::new();
    let ids = entities
        .into_iter()
        .map(|e| cad.add_entity(e).unwrap().value())
        .collect();
    (Document::from_engine(cad), ids)
}

pub(crate) fn line(a: (f64, f64), b: (f64, f64)) -> EntityType {
    let at = |(x, y)| Vector3::new(x, y, 0.0);
    EntityType::Line(CodecLine::from_points(at(a), at(b)))
}

pub(crate) fn circle(x: f64, y: f64, r: f64) -> EntityType {
    let mut c = Circle::new();
    c.center = Vector3::new(x, y, 0.0);
    c.radius = r;
    EntityType::Circle(c)
}

/// A square around (x, y).
pub(crate) fn square(x: f64, y: f64, half: f64) -> EntityType {
    let mut p = LwPolyline::new();
    for (dx, dy) in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)] {
        p.add_point(Vector2::new(x + dx * half, y + dy * half));
    }
    p.is_closed = true;
    EntityType::LwPolyline(p)
}

pub(crate) fn text(x: f64, y: f64, height: f64, turned: f64) -> EntityType {
    let mut text = Text::with_value("SALA", Vector3::new(x, y, 0.0));
    text.height = height;
    text.rotation = turned;
    EntityType::Text(text)
}

pub(crate) fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

pub(crate) fn search(islands: Islands) -> AreaSearch {
    AreaSearch {
        islands,
        texts: true,
        gap: 0.0,
    }
}

fn kinds(area: &FoundArea) -> Vec<LoopKind> {
    area.loops.iter().map(|l| l.kind).collect()
}

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

#[test]
fn islands_are_those_the_style_takes() {
    // Squares of 20, 16 and 4 with a disc of radius 1 in the last.
    let (doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        square(0.0, 0.0, 8.0),
        square(0.0, 0.0, 2.0),
        circle(0.0, 0.0, 1.0),
    ]);
    let at = |islands, x| {
        let finder = doc.area_finder(&ids, search(islands)).unwrap();
        finder.at(p(x, 0.0)).unwrap()
    };
    let normal = at(Islands::Normal, 9.0);
    assert_eq!(
        kinds(&normal),
        [
            LoopKind::Outer,
            LoopKind::Island,
            LoopKind::Deeper,
            LoopKind::Deeper
        ]
    );
    assert_eq!(normal.islands(), 1);
    // 400 − 256, and the ring inside the island again: 16 − π.
    assert!(near(normal.size(), 144.0 + 16.0 - PI), "{}", normal.size());
    let outer = at(Islands::Outer, 9.0);
    assert_eq!(kinds(&outer), [LoopKind::Outer, LoopKind::Island]);
    assert!(near(outer.size(), 144.0));
    let ignore = at(Islands::Ignore, 9.0);
    assert_eq!(kinds(&ignore), [LoopKind::Outer]);
    assert!(near(ignore.size(), 400.0));
    // From further in, only what is inside counts.
    assert!(near(at(Islands::Normal, 5.0).size(), 256.0 - 16.0 + PI));
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    assert!(finder.at(p(11.0, 0.0)).is_none());
}

#[test]
fn a_size_is_exact_far_from_the_origin() {
    // A disc of radius 0.5 in a square of 2, at the coordinates of a survey.
    let (x, y) = (500_000.0, 8_000_000.0);
    let (doc, ids) = drawing(vec![square(x, y, 1.0), circle(x, y, 0.5)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let size = finder.at(p(x + 0.9, y)).unwrap().size();
    assert!(near(size, 4.0 - PI / 4.0), "{size}");
    let area = finder.at(p(x, y)).unwrap();
    assert!(near(area.size(), PI / 4.0));
    let bounds = area.bounds();
    assert!(near(bounds.width(), 1.0) && near(bounds.height(), 1.0));
}

#[test]
fn an_ellipse_is_whole_until_something_cuts_it() {
    let mut e = CodecEllipse::new();
    e.center = Vector3::new(1.0, 2.0, 0.0);
    e.major_axis = Vector3::new(4.0, 0.0, 0.0);
    e.minor_axis_ratio = 0.5;
    let ellipse = EntityType::Ellipse(e);
    let (doc, ids) = drawing(vec![ellipse.clone(), square(1.0, 2.0, 5.0)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let inside = finder.at(p(1.0, 2.0)).unwrap();
    let own = inside.loops[0].ellipse.expect("an ellipse");
    assert!(near(own.major_axis().length(), 4.0));
    assert!(near(inside.size(), 8.0 * PI), "exact, not its chords'");
    let around = finder.at(p(5.5, 6.5)).unwrap();
    assert!(around.loops[1].ellipse.is_some());
    assert!(near(around.size(), 100.0 - 8.0 * PI));
    let (doc, ids) = drawing(vec![ellipse, line((1.0, -5.0), (1.0, 9.0))]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let half = finder.at(p(2.0, 2.0)).unwrap();
    assert!(half.loops[0].ellipse.is_none());
    // Half of it, by its chords: within a thousandth.
    assert!((half.size() / (4.0 * PI) - 1.0).abs() < 1e-3);
}

#[test]
fn texts_are_left_clear_where_they_are_filled_over() {
    // One in the area, one turned a quarter, one across its edge and one in
    // the island, which is empty.
    let (doc, ids) = drawing(vec![
        square(0.0, 0.0, 20.0),
        square(10.0, 10.0, 6.0),
        text(-15.0, -15.0, 2.0, 0.0),
        text(-10.0, 0.0, 2.0, FRAC_PI_2),
        text(18.0, -10.0, 2.0, 0.0),
        text(8.0, 9.0, 1.0, 0.0),
    ]);
    let find = |search| {
        let finder = doc.area_finder(&ids, search).unwrap();
        finder.at(p(-19.0, 19.0)).unwrap()
    };
    let area = find(search(Islands::Normal));
    let boxes: Vec<&AreaLoop> = area
        .loops
        .iter()
        .filter(|l| l.kind == LoopKind::Text)
        .collect();
    assert_eq!(boxes.len(), 2);
    let size = |l: &AreaLoop| {
        let b = Bounds2::from_points(l.vertices.iter().map(|v| v.0)).unwrap();
        (b.width(), b.height())
    };
    let (level, turned) = (size(boxes[0]), size(boxes[1]));
    // Capitals 2 high, and half as much again of room.
    assert!((level.1 - 3.0).abs() < 0.2 && level.0 > 5.0, "{level:?}");
    assert!(near(level.0, turned.1) && near(level.1, turned.0));
    let clear = level.0 * level.1 * 2.0;
    assert!(near(area.size(), 1600.0 - 144.0 - clear));
    assert_eq!(area.islands(), 1);
    let without = AreaSearch {
        texts: false,
        ..search(Islands::Normal)
    };
    assert!(near(find(without).size(), 1600.0 - 144.0));
    assert!(near(find(search(Islands::Ignore)).size(), 1600.0));
}

#[test]
fn what_is_in_the_box_of_a_text_is_left_clear_with_it() {
    let level = |extra: Vec<EntityType>| {
        let mut objects = vec![square(0.0, 0.0, 20.0), text(0.0, 0.0, 2.0, 0.0)];
        objects.extend(extra);
        let (doc, ids) = drawing(objects);
        let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
        finder.at(p(-19.0, 19.0)).unwrap()
    };
    let alone = level(Vec::new());
    // A small disc among the letters is not filled inside their box…
    let holding = level(vec![circle(2.0, 1.0, 0.2)]);
    assert_eq!(kinds(&holding), [LoopKind::Outer, LoopKind::Text]);
    assert!(near(holding.size(), alone.size()));
    // …and one across it is an island, without the box.
    let across = level(vec![circle(2.0, 1.0, 1.8)]);
    assert_eq!(kinds(&across), [LoopKind::Outer, LoopKind::Island]);
    assert!(near(across.size(), 1600.0 - 3.24 * PI));
}

#[test]
fn texts_over_one_another_are_one_box() {
    let (doc, ids) = drawing(vec![
        square(0.0, 0.0, 20.0),
        text(0.0, 0.0, 2.0, 0.0),
        text(1.0, 1.0, 2.0, 0.0),
    ]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let area = finder.at(p(-19.0, 19.0)).unwrap();
    assert_eq!(kinds(&area), [LoopKind::Outer, LoopKind::Text]);
    // Selected too, each apart from the other.
    let (areas, rejected) = doc.areas_of(&ids, search(Islands::Normal)).unwrap();
    assert!(areas.len() == 1 && rejected.is_empty());
    assert_eq!(areas[0].loops, area.loops);
}

#[test]
fn a_gap_is_closed_when_allowed() {
    let (doc, ids) = drawing(vec![
        line((0.0, 0.0), (4.0, 0.0)),
        line((4.0, 0.0), (4.0, 3.9)),
        line((4.0, 4.0), (0.0, 4.0)),
        line((0.0, 4.0), (0.0, 0.0)),
    ]);
    let find = |gap| {
        let search = AreaSearch {
            gap,
            ..search(Islands::Normal)
        };
        doc.area_finder(&ids, search).map(|f| f.at(p(1.0, 1.0)))
    };
    assert!(find(0.0).unwrap().is_none());
    assert!(near(find(0.1001).unwrap().unwrap().size(), 16.0));
    for bad in [-1.0, f64::NAN, f64::INFINITY] {
        assert!(find(bad).is_err());
    }
}

#[test]
fn the_objects_selected_are_grouped_by_what_is_inside() {
    let open = [
        line((30.0, 0.0), (34.0, 0.0)),
        line((34.0, 0.0), (34.0, 3.0)),
        line((34.0, 3.0), (30.0, 0.0)),
    ];
    let mut objects = vec![
        circle(0.0, 0.0, 1.0),
        square(0.0, 0.0, 5.0),
        square(20.0, 0.0, 2.0),
        line((50.0, 0.0), (60.0, 0.0)),
    ];
    objects.extend(open);
    let (doc, ids) = drawing(objects);
    let (areas, rejected) = doc.areas_of(&ids, search(Islands::Normal)).unwrap();
    let mut sizes: Vec<f64> = areas.iter().map(FoundArea::size).collect();
    sizes.sort_by(f64::total_cmp);
    // A triangle of 4 by 3, a square of 4, and one of 10 less its disc.
    for (size, wanted) in sizes.iter().zip([6.0, 16.0, 100.0 - PI]) {
        assert!(near(*size, wanted), "{sizes:?}");
    }
    assert_eq!((sizes.len(), rejected), (3, vec![ids[3]]));
    for area in &areas {
        assert!(area.filled().unwrap().contains(area.seed));
    }
    // Selected, the islands go as the style says too.
    let (doc, ids) = drawing([10.0, 8.0, 2.0].map(|half| square(0.0, 0.0, half)).into());
    for (islands, size) in [
        (Islands::Normal, 160.0),
        (Islands::Outer, 144.0),
        (Islands::Ignore, 400.0),
    ] {
        let (areas, _) = doc.areas_of(&ids, search(islands)).unwrap();
        assert!(
            areas.len() == 1 && near(areas[0].size(), size),
            "{islands:?}"
        );
    }
    assert!(matches!(
        doc.areas_of(&[999_999], search(Islands::Normal)),
        Err(DocumentError::EntityNotFound(_))
    ));
}

#[test]
fn what_is_filled_twice_counts_once() {
    let (doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        square(0.0, 0.0, 8.0),
        square(0.0, 0.0, 2.0),
        square(40.0, 0.0, 2.0),
    ]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let at = |x| finder.at(p(x, 0.0)).unwrap();
    let total = |points: &[f64]| {
        let areas = distinct_areas(points.iter().map(|&x| at(x)).collect());
        (areas.len(), areas.iter().map(FoundArea::size).sum::<f64>())
    };
    // The outer ring fills the innermost square already, whichever is first.
    assert_eq!(total(&[9.0]), (1, 160.0));
    assert_eq!(total(&[9.0, 9.5, 0.0]), (1, 160.0));
    assert_eq!(total(&[0.0, 9.0]), (1, 160.0));
    // The ring between is empty in it, and another square is another area.
    assert_eq!(total(&[9.0, 5.0]), (2, 400.0));
    assert_eq!(total(&[9.0, 40.0]), (2, 176.0));
}

#[test]
fn a_block_bounds_by_what_it_draws() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 3.0), square(0.0, 0.0, 10.0)]);
    doc.create_block("COLUMNA", p(0.0, 0.0), &ids[..1]).unwrap();
    let all: Vec<EntityId> = doc.entities().iter().map(crate::Entity::id).collect();
    let finder = doc.area_finder(&all, search(Islands::Normal)).unwrap();
    assert!(near(finder.at(p(9.0, 0.0)).unwrap().size(), 400.0 - 36.0));
    assert!(near(finder.at(p(0.0, 0.0)).unwrap().size(), 36.0));
}

#[test]
fn objects_at_different_heights_do_not_meet() {
    let mut high = LwPolyline::new();
    for (x, y) in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)] {
        high.add_point(Vector2::new(x, y));
    }
    high.is_closed = true;
    high.elevation = 3.0;
    let (doc, ids) = drawing(vec![square(0.0, 0.0, 5.0), EntityType::LwPolyline(high)]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let low = finder.at(p(4.0, 0.0)).unwrap();
    assert!(near(low.size(), 100.0) && low.height == 0.0);
    let high = finder.at(p(0.0, 0.0)).unwrap();
    assert!(near(high.size(), 4.0) && high.height == 3.0);
    let (areas, rejected) = doc.areas_of(&ids, search(Islands::Normal)).unwrap();
    assert!(areas.len() == 2 && rejected.is_empty());
}

#[test]
fn an_island_taken_out_is_filled_with_all_there_is_in_it() {
    let (doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        square(-5.0, 0.0, 3.0),
        square(-5.0, 0.0, 1.0),
        square(5.0, 0.0, 3.0),
    ]);
    let finder = doc.area_finder(&ids, search(Islands::Normal)).unwrap();
    let area = finder.at(p(0.0, 9.0)).unwrap();
    assert!(near(area.size(), 400.0 - 36.0 + 4.0 - 36.0));
    // By a point of the island, or of what is inside it.
    for x in [-7.0, -5.0] {
        let whole = area.without_islands(&[p(x, 0.0)]);
        assert!(near(whole.size(), 400.0 - 36.0));
        assert!(whole.fills(p(-7.0, 0.0)) && whole.fills(p(-5.0, 0.0)));
        assert!(!whole.fills(p(5.0, 0.0)) && !whole.fills(p(20.0, 0.0)));
        assert_eq!(whole.islands(), 1);
    }
    let all = area.without_islands(&[p(-7.0, 0.0), p(5.0, 0.0), p(5.5, 0.0)]);
    assert!(near(all.size(), 400.0));
    // A point in none of them, or out of the area, changes nothing.
    assert_eq!(area.without_islands(&[p(0.0, 9.0), p(50.0, 0.0)]), area);
}
