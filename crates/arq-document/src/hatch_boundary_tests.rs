//! Tests of the boundary of a hatch changed, split, made again and exploded
//! (a submodule of `hatch_boundary`). Sizes are worked out by hand.

use std::f64::consts::{FRAC_PI_2, PI};

use acadrust::entities::{
    CircularArcEdge, EllipticArcEdge, HatchPatternLine, LineEdge, PolylineEdge, SplineEdge,
};
use acadrust::types::Vector2;
use acadrust::xdata::{ExtendedDataRecord, XDataValue};

use super::*;
use crate::entity::Color;
use crate::hatch_areas::tests::{circle, drawing, p, search, square};
use crate::hatch_made::{HatchFill, HatchLook};

fn near(a: f64, b: f64) -> bool {
    (a - b).abs() < 1e-6
}

fn sizes(doc: &Document, id: EntityId) -> Vec<f64> {
    let areas = doc.areas_of_hatch(id);
    areas.iter().map(FoundArea::size).collect()
}

fn at(doc: &Document, ids: &[EntityId], points: &[(f64, f64)]) -> Vec<FoundArea> {
    let finder = doc.area_finder(ids, search(Islands::Normal)).unwrap();
    let found = points.iter().map(|&(x, y)| finder.at(p(x, y)).unwrap());
    found.collect()
}

fn read(doc: &Document, id: EntityId) -> Hatch {
    doc.hatch(id).unwrap().clone()
}

/// `hatch` in a drawing of its own.
fn alone(hatch: Hatch) -> (Document, EntityId) {
    let (doc, ids) = drawing(vec![EntityType::Hatch(Box::new(hatch))]);
    (doc, ids[0])
}

/// A path of the edges given, in the plane of its hatch.
fn path(edges: Vec<BoundaryEdge>) -> BoundaryPath {
    let mut path = BoundaryPath::external();
    edges.into_iter().for_each(|edge| path.add_edge(edge));
    path
}

fn box_path(x: f64, y: f64, half: f64) -> BoundaryPath {
    let corners = [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)];
    let corners = corners.map(|(dx, dy)| Vector2::new(x + dx * half, y + dy * half));
    path(vec![BoundaryEdge::Polyline(PolylineEdge::new(
        corners.to_vec(),
        true,
    ))])
}

fn ellipse_path(x: f64) -> BoundaryPath {
    path(vec![BoundaryEdge::EllipticArc(EllipticArcEdge {
        center: Vector2::new(x, 0.0),
        major_axis_endpoint: Vector2::new(2.0, 0.0),
        minor_axis_ratio: 0.5,
        start_angle: 0.0,
        end_angle: TAU,
        counter_clockwise: true,
    })])
}

fn solid(paths: Vec<BoundaryPath>) -> Hatch {
    let mut hatch = Hatch::new();
    hatch.is_solid = true;
    hatch.paths = paths;
    hatch
}

#[test]
fn an_area_is_added_and_another_taken_out() {
    // Two squares of 20 with a disc in the first.
    let (mut doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        circle(0.0, 0.0, 1.0),
        square(50.0, 0.0, 10.0),
    ]);
    let both = at(&doc, &ids, &[(9.0, 0.0), (50.0, 0.0)]);
    let look = HatchLook::new(HatchFill::Solid);
    let id = doc.add_hatches(&both[..1], &look, false).unwrap()[0];
    assert!(near(sizes(&doc, id)[0], 400.0 - PI));
    let first = read(&doc, id);

    // The same area, found again, is the one it has.
    let own = doc.areas_of_hatch(id);
    let again = [own[0].clone(), both[0].clone()];
    assert!(!doc.change_hatch_area(id, &again).unwrap());
    assert_eq!(read(&doc, id), first);

    let more = [own[0].clone(), both[1].clone()];
    assert!(doc.change_hatch_area(id, &more).unwrap());
    let now = read(&doc, id);
    assert_eq!(now.paths[..2], first.paths[..]);
    assert_eq!((now.paths.len(), now.seed_points.len()), (3, 2));
    assert!(near(sizes(&doc, id).iter().sum(), 800.0 - PI));

    // Without its island, and without the first.
    let mut areas = doc.areas_of_hatch(id);
    areas[0] = areas[0].without_islands(&[p(0.0, 0.0)]);
    doc.change_hatch_area(id, &areas).unwrap();
    assert!(near(sizes(&doc, id).iter().sum(), 800.0));
    let last = doc.areas_of_hatch(id).pop().unwrap();
    doc.change_hatch_area(id, &[last]).unwrap();
    assert_eq!(read(&doc, id).paths.len(), 1);
    assert!(doc.areas_of_hatch(id)[0].fills(p(50.0, 0.0)));

    let before = read(&doc, id);
    assert!(doc.change_hatch_area(id, &[]).is_err());
    let mut above = both[0].clone();
    above.height = 3.0;
    assert!(doc.change_hatch_area(id, &[above]).is_err());
    assert!(doc.change_hatch_area(ids[0], &both).is_err());
    assert_eq!(read(&doc, id), before);
    assert!(doc.areas_of_hatch(ids[0]).is_empty());
}

#[test]
fn what_stays_is_kept_as_the_file_had_it() {
    let dir = tempfile::tempdir().unwrap();
    let (mut doc, id) = alone(solid(vec![
        ellipse_path(0.0),
        box_path(20.0, 0.0, 2.0),
        box_path(20.0, 0.0, 1.0),
    ]));
    let areas = doc.areas_of_hatch(id);
    assert_eq!(areas.len(), 2);
    let ellipse = areas.iter().find(|a| a.fills(p(0.0, 0.0))).unwrap();
    assert!(near(ellipse.size(), PI * 2.0));
    let before = read(&doc, id);
    doc.change_hatch_area(id, std::slice::from_ref(ellipse))
        .unwrap();
    assert_eq!(read(&doc, id).paths, before.paths[..1]);
    for name in ["a.dwg", "a.dxf"] {
        let file = dir.path().join(name);
        doc.save(&file).unwrap();
        let back = Document::open(&file).unwrap();
        assert!(near(sizes(&back, id)[0], PI * 2.0), "{name}");
        assert_eq!(back.areas_of_hatch(id).len(), 1);
    }
}

#[test]
fn a_boundary_split_at_other_points_is_the_same() {
    // The square the finder gives has a corner more, and the half disc of a
    // file is one arc or two.
    let four = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)].map(|(x, y)| (p(x, y), 0.0));
    let mut five = four.to_vec();
    five.insert(1, (p(1.0, 0.0), 0.0));
    assert!(same_shape(&four, &five) && same_shape(&five, &four));
    let quarter = (PI / 8.0).tan();
    let whole = [(p(-1.0, 0.0), -1.0), (p(1.0, 0.0), 0.0)];
    let halves = [
        (p(1.0, 0.0), quarter),
        (p(0.0, 1.0), quarter),
        (p(-1.0, 0.0), 0.0),
    ];
    assert!(same_shape(&whole, &halves));
    assert_eq!(whole_arcs(halves.to_vec()).len(), 2);
    // As large and in the same box, but another.
    let one = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (1.0, 4.0), (0.0, 3.0)];
    let other = [(0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (3.0, 4.0), (0.0, 4.0)];
    let [one, other] = [one, other].map(|c| c.map(|(x, y)| (p(x, y), 0.0)));
    assert!(!same_shape(&one, &other));
    // Nor with an edge that waves about the other's, through its middle.
    let corner = [
        (0.0, 0.0),
        (8.0, 0.0),
        (8.0, 4.0),
        (4.0, 4.0),
        (4.0, 8.0),
        (0.0, 8.0),
    ];
    let straight = corner.map(|(x, y)| (p(x, y), 0.0));
    let mut waves = straight.to_vec();
    let turns = [(7.0, 4.5), (6.0, 4.0), (5.0, 3.5)].map(|(x, y)| (p(x, y), 0.0));
    waves.splice(3..3, turns);
    assert!(!same_shape(&straight, &waves) && !same_shape(&waves, &straight));
    // Nor with the same corners and another side bent; nor gone round twice.
    let bent = |side: usize| {
        let mut own = four.to_vec();
        own[side].1 = -0.5;
        own
    };
    assert!(!same_shape(&bent(0), &bent(2)) && same_shape(&bent(0), &bent(0)));
    assert!(!same_shape(&four, &[four, four].concat()));
    // Two arcs that are not one stay two.
    let wave = vec![(p(0.0, 0.0), 0.5), (p(1.0, 0.0), 0.5), (p(2.0, 0.0), 0.0)];
    assert_eq!(whole_arcs(wave.clone()), wave);
}

#[test]
fn what_the_style_passes_over_stays_while_its_place_does() {
    // Outermost only: the inner square is there, and is not filled.
    let mut hatch = solid(vec![
        box_path(0.0, 0.0, 9.0),
        box_path(0.0, 0.0, 6.0),
        box_path(0.0, 0.0, 3.0),
        box_path(40.0, 0.0, 2.0),
    ]);
    hatch.style = HatchStyleType::Outer;
    let (mut doc, id) = alone(hatch);
    let areas = doc.areas_of_hatch(id);
    let mut sizes = sizes(&doc, id);
    sizes.sort_by(f64::total_cmp);
    assert_eq!(sizes, [16.0, 324.0 - 144.0]);
    let first = areas.iter().find(|a| a.fills(p(8.0, 0.0))).unwrap();
    doc.change_hatch_area(id, std::slice::from_ref(first))
        .unwrap();
    assert_eq!(read(&doc, id).paths.len(), 3);
    // The island filled, so is what is in it.
    let whole = first.without_islands(&[p(5.0, 0.0)]);
    doc.change_hatch_area(id, &[whole]).unwrap();
    assert_eq!(read(&doc, id).paths.len(), 1);
}

#[test]
fn a_loop_that_is_there_twice_fills_nothing_and_stays() {
    // As in drawings of other programs: a box that is its own island, two
    // boxes on each other, and a path of two loops.
    let twice = [box_path(-5.0, 0.0, 1.0), box_path(-5.0, 0.0, 1.0)];
    let side = |x: f64, to: f64| {
        BoundaryEdge::Line(LineEdge {
            start: Vector2::new(x, 0.0),
            end: Vector2::new(x + 1.0, to),
        })
    };
    let triangle = |x: f64| {
        let back = |a: (f64, f64), b: (f64, f64)| {
            BoundaryEdge::Line(LineEdge {
                start: Vector2::new(a.0, a.1),
                end: Vector2::new(b.0, b.1),
            })
        };
        [
            side(x, 0.0),
            back((x + 1.0, 0.0), (x, 1.0)),
            back((x, 1.0), (x, 0.0)),
        ]
    };
    let double = path([triangle(60.0), triangle(70.0)].concat());
    let [one, other] = twice;
    let paths = vec![box_path(0.0, 0.0, 9.0), one, other, double];
    let mut hatch = solid(paths.clone());
    hatch.seed_points = vec![Vector2::new(7.0, 8.0)];
    let (mut doc, id) = alone(hatch);
    let mut own = sizes(&doc, id);
    own.sort_by(f64::total_cmp);
    assert!(near(own[0], 0.5) && near(own[1], 0.5) && near(own[2], 324.0));
    let areas = doc.areas_of_hatch(id);
    assert!(!doc.change_hatch_area(id, &areas).unwrap());
    assert_eq!(read(&doc, id).paths, paths);
    // Without the triangles, the twice there stay; without the box, not.
    let big = areas.iter().find(|a| a.size() > 100.0).unwrap();
    doc.change_hatch_area(id, std::slice::from_ref(big))
        .unwrap();
    assert_eq!(read(&doc, id).paths, paths[..3]);
    let seeds = read(&doc, id).seed_points;
    assert_eq!(seeds, [Vector2::new(7.0, 8.0)], "where it was picked");
    let small = areas.iter().find(|a| a.size() < 1.0).unwrap();
    doc.change_hatch_area(id, std::slice::from_ref(small))
        .unwrap();
    assert_eq!(read(&doc, id).paths.len(), 1);
    let (doc, id) = alone(solid(paths[1..3].to_vec()));
    assert!(doc.areas_of_hatch(id).is_empty());
}

#[test]
fn an_area_added_inside_an_island_is_seen() {
    // The third, inside it too, is passed over, and would not be any more.
    let boxes = [9.0, 6.0, 0.5].map(|half| box_path(0.0, 0.0, half));
    let mut hatch = solid(boxes.to_vec());
    hatch.style = HatchStyleType::Outer;
    let (mut doc, id) = alone(hatch);
    let mut areas = doc.areas_of_hatch(id);
    let (other, ids) = drawing(vec![square(0.0, 0.0, 2.0)]);
    areas.extend(at(&other, &ids, &[(0.0, 0.0)]));
    doc.change_hatch_area(id, &areas).unwrap();
    assert_eq!(read(&doc, id).style, HatchStyleType::Normal);
    assert!(near(sizes(&doc, id).iter().sum(), 324.0 - 144.0 + 16.0));
}

#[test]
fn the_box_of_a_text_is_one_and_not_an_island() {
    let mut text = box_path(0.0, 0.0, 1.0);
    text.flags =
        BoundaryPathFlags::from_bits(text.flags.bits() | BoundaryPathFlags::TEXTBOX.bits());
    let mut whole = solid(vec![box_path(0.0, 0.0, 9.0), text.clone()]);
    whole.style = HatchStyleType::Ignore;
    let (doc, id) = alone(whole);
    assert!(near(sizes(&doc, id)[0], 324.0), "not where all is filled");
    // Its box twice, as some drawings have it, is still one text.
    let paths = vec![box_path(0.0, 0.0, 9.0), text.clone(), text];
    let (mut doc, id) = alone(solid(paths.clone()));
    let mut areas = doc.areas_of_hatch(id);
    assert_eq!((areas.len(), areas[0].islands()), (1, 0));
    assert!(near(areas[0].size(), 324.0 - 4.0));
    assert!(!doc.change_hatch_area(id, &areas).unwrap());
    let (mut other, own) = alone(solid(paths.clone()));
    areas[0].loops.truncate(1);
    assert!(other.change_hatch_area(own, &areas).unwrap());
    assert_eq!(read(&other, own).paths, paths[..1], "both boxes go");
    // Made again, it is left out: the text is there.
    let made = doc
        .make_hatch_boundary(id, BoundaryKind::Polyline, false)
        .unwrap();
    assert_eq!(made.len(), 1);
}

#[test]
fn an_arc_of_a_file_is_one_and_a_region_goes_round_it() {
    // Half a disc of radius 1, over its diameter, gone round clockwise.
    let half = BoundaryEdge::CircularArc(CircularArcEdge {
        center: Vector2::new(0.0, 0.0),
        radius: 1.0,
        start_angle: -PI,
        end_angle: 0.0,
        counter_clockwise: false,
    });
    let base = BoundaryEdge::Line(LineEdge {
        start: Vector2::new(1.0, 0.0),
        end: Vector2::new(-1.0, 0.0),
    });
    let (mut doc, id) = alone(solid(vec![path(vec![half, base])]));
    let area = doc.areas_of_hatch(id).remove(0);
    assert!(near(area.size(), PI / 2.0) && area.fills(p(0.0, 0.5)));
    assert_eq!(area.loops[0].vertices.len(), 2, "{:?}", area.loops[0]);
    for way in [area.loops[0].vertices.clone(), {
        let (a, b) = (area.loops[0].vertices[0], area.loops[0].vertices[1]);
        vec![(a.0, -b.1), (b.0, -a.1)]
    }] {
        let body = Body::region(&pieces(&way), 0.0).unwrap();
        let area = body.mesh(1e-5).area();
        assert!((area - PI / 2.0).abs() < 1e-3, "{area}");
    }
    let made = doc
        .make_hatch_boundary(id, BoundaryKind::Region, false)
        .unwrap();
    assert_eq!(doc.entity(made[0]).unwrap().kind(), "REGION");
}

#[test]
fn a_mirrored_hatch_is_read_and_changed_in_the_drawing() {
    // Its plane looks down: its x is the other way, its height too.
    let bulge = (PI / 8.0).tan();
    let mut edge = PolylineEdge::new(Vec::new(), true);
    for (x, y, b) in [(0.0, 0.0, 0.0), (1.0, 0.0, bulge), (0.0, 1.0, 0.0)] {
        edge.add_vertex(Vector2::new(x, y), b);
    }
    let mut hatch = solid(vec![path(vec![BoundaryEdge::Polyline(edge)])]);
    hatch.normal = Vector3::new(0.0, 0.0, -1.0);
    hatch.elevation = 5.0;
    let (mut doc, id) = alone(hatch);
    let mut area = doc.areas_of_hatch(id).remove(0);
    area.loops[0].kept = None;
    assert_eq!(area.height, -5.0);
    assert!(near(area.size(), PI / 4.0) && area.fills(p(-0.5, 0.5)));

    let (other, ids) = drawing(vec![circle(-20.0, 3.0, 1.0)]);
    let mut disc = at(&other, &ids, &[(-20.0, 3.0)]).remove(0);
    disc.height = -5.0;
    // It leans to the right as it goes up.
    let leaning = path(vec![BoundaryEdge::EllipticArc(EllipticArcEdge {
        center: Vector2::new(-40.0, 0.0),
        major_axis_endpoint: Vector2::new(1.6, 1.2),
        minor_axis_ratio: 0.5,
        start_angle: 0.0,
        end_angle: TAU,
        counter_clockwise: true,
    })]);
    let (turned, there) = alone(solid(vec![leaning]));
    let mut oval = turned.areas_of_hatch(there).remove(0);
    oval.height = -5.0;
    oval.loops[0].kept = None;
    doc.change_hatch_area(id, &[area, disc, oval]).unwrap();
    let hatch = read(&doc, id);
    assert!(
        hatch
            .seed_points
            .iter()
            .any(|s| near(s.x, 20.0) && near(s.y, 3.0))
    );
    let filled = |x, y| doc.areas_of_hatch(id).iter().any(|a| a.fills(p(x, y)));
    assert!(filled(-0.5, 0.5) && filled(-20.0, 3.5) && filled(-41.2, -0.9));
    assert!(!filled(-41.2, 0.9));
    assert!(near(sizes(&doc, id).iter().sum(), PI / 4.0 + PI + PI * 2.0));

    let made = doc
        .make_hatch_boundary(id, BoundaryKind::Polyline, false)
        .unwrap();
    let (again, _) = doc.areas_of(&made[..1], search(Islands::Normal)).unwrap();
    assert_eq!(again[0].height, -5.0);
    assert!(near(again[0].bounds().min().x(), -1.0) && near(again[0].size(), PI / 4.0));
}

#[test]
fn it_follows_the_objects_of_another_boundary_and_not_its_own() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0), square(50.0, 0.0, 10.0)]);
    let areas = at(&doc, &ids, &[(0.0, 0.0), (50.0, 0.0)]);
    let look = HatchLook::new(HatchFill::Solid);
    let id = doc.add_hatches(&areas[..1], &look, false).unwrap()[0];
    let other = Handle::new(0xABCD);
    let cad = doc.cad_mut();
    let Some(EntityType::Hatch(hatch)) = cad.get_entity_mut(handle(id)) else {
        panic!("a hatch");
    };
    assert_eq!(hatch.paths[0].boundary_handles, [handle(ids[0])]);
    let bound = cad.get_entity_mut(handle(ids[0])).unwrap();
    bound.common_mut().reactors = vec![other, handle(id)];

    let own = doc.areas_of_hatch(id);
    assert!(!doc.change_hatch_area(id, &own).unwrap());
    assert!(read(&doc, id).is_associative);
    let both = [own[0].clone(), areas[1].clone()];
    doc.change_hatch_area(id, &both).unwrap();
    let named = |doc: &Document| -> Vec<Handle> {
        let paths = read(doc, id).paths;
        paths
            .iter()
            .flat_map(|p| p.boundary_handles.clone())
            .collect()
    };
    assert_eq!(named(&doc), [handle(ids[0]), handle(ids[1])]);
    doc.change_hatch_area(id, &areas[1..]).unwrap();
    assert!(read(&doc, id).is_associative);
    assert_eq!(named(&doc), [handle(ids[1])]);
    let bound = doc.cad().get_entity(handle(ids[0])).unwrap();
    assert_eq!(bound.common().reactors, [other]);
}

#[test]
fn each_area_becomes_a_hatch_like_it() {
    let (mut doc, ids) = drawing(vec![
        square(0.0, 0.0, 10.0),
        circle(0.0, 0.0, 1.0),
        square(50.0, 0.0, 5.0),
        square(90.0, 0.0, 5.0),
    ]);
    let areas = at(&doc, &ids, &[(9.0, 0.0), (50.0, 0.0), (90.0, 0.0)]);
    let look = HatchLook {
        color: Some(Color::Index(3)),
        background: Some((Color::Index(2), Some(40))),
        ..HatchLook::new(HatchFill::Lines {
            angle: 0.0,
            spacing: 1.0,
            double: false,
        })
    };
    let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
    let made = doc.separate_hatch(id).unwrap();
    assert_eq!(made.len(), 2);
    let mut all: Vec<f64> = Vec::new();
    for one in [id, made[0], made[1]] {
        assert_eq!(doc.hatch_look(one).unwrap(), doc.hatch_look(id).unwrap());
        let own = sizes(&doc, one);
        assert_eq!(own.len(), 1);
        all.extend(own);
    }
    all.sort_by(f64::total_cmp);
    assert!(near(all[0], 100.0) && near(all[1], 100.0) && near(all[2], 400.0 - PI));
    assert!(doc.separate_hatch(id).unwrap().is_empty());
}

#[test]
fn a_boundary_is_made_again_as_objects() {
    let (mut doc, ids) = drawing(vec![square(0.0, 0.0, 10.0), circle(0.0, 0.0, 1.0)]);
    let areas = at(&doc, &ids, &[(9.0, 0.0)]);
    let look = HatchLook::new(HatchFill::Solid);
    let id = doc.add_hatches(&areas, &look, false).unwrap()[0];
    for &old in &ids {
        doc.delete_entity(old).unwrap();
    }
    let layer = doc.create_layer("CONTORNOS").unwrap();
    doc.set_current_layer(layer).unwrap();
    let made = doc
        .make_hatch_boundary(id, BoundaryKind::Polyline, false)
        .unwrap();
    assert_eq!(made.len(), 2);
    for &one in &made {
        let entity = doc.entity(one).unwrap();
        assert_eq!((entity.kind(), entity.layer()), ("LWPOLYLINE", "CONTORNOS"));
    }
    // They bound what it fills.
    let (again, open) = doc.areas_of(&made, search(Islands::Normal)).unwrap();
    assert!(open.is_empty() && near(again[0].size(), 400.0 - PI));
    let regions = doc
        .make_hatch_boundary(id, BoundaryKind::Region, false)
        .unwrap();
    assert!(
        regions
            .iter()
            .all(|&r| doc.entity(r).unwrap().kind() == "REGION")
    );
    assert_eq!(regions.len(), 2);
    assert!(
        doc.make_hatch_boundary(made[0], BoundaryKind::Polyline, false)
            .is_err()
    );
}

#[test]
fn ellipses_and_splines_are_made_again_as_they_are() {
    let half = BoundaryEdge::EllipticArc(EllipticArcEdge {
        center: Vector2::new(20.0, 0.0),
        major_axis_endpoint: Vector2::new(2.0, 0.0),
        minor_axis_ratio: 0.5,
        start_angle: 0.0,
        end_angle: PI,
        counter_clockwise: true,
    });
    let base = BoundaryEdge::Spline(SplineEdge {
        degree: 2,
        rational: false,
        periodic: false,
        knots: vec![0.0, 0.0, 0.0, 1.0, 1.0, 1.0],
        control_points: [(18.0, 0.0), (20.0, -2.0), (22.0, 0.0)]
            .map(|(x, y)| Vector3::new(x, y, 1.0))
            .to_vec(),
        fit_points: Vec::new(),
        start_tangent: Vector2::new(0.0, 0.0),
        end_tangent: Vector2::new(0.0, 0.0),
    });
    let (mut doc, id) = alone(solid(vec![ellipse_path(0.0), path(vec![half, base])]));
    // Half an ellipse, and under a parabola 1 deep.
    let mut own = sizes(&doc, id);
    own.sort_by(f64::total_cmp);
    assert!((own[0] - (PI + 8.0 / 3.0)).abs() < 1e-2, "{own:?}");
    let made = doc
        .make_hatch_boundary(id, BoundaryKind::Polyline, false)
        .unwrap();
    let kinds: Vec<String> = made
        .iter()
        .map(|&one| doc.entity(one).unwrap().kind().to_owned())
        .collect();
    assert_eq!(kinds, ["ELLIPSE", "ELLIPSE", "SPLINE"]);
    let refused = doc.make_hatch_boundary(id, BoundaryKind::Region, false);
    assert!(refused.unwrap_err().to_string().contains("ellipses"));
}

#[test]
fn a_pattern_explodes_into_its_lines_and_points() {
    let line = |dashes: Vec<f64>, y: f64| HatchPatternLine {
        angle: 0.0,
        base_point: Vector2::new(0.0, y),
        offset: Vector2::new(0.0, 2.0),
        dash_lengths: dashes,
    };
    let mut hatch = solid(vec![box_path(5.0, 5.0, 5.0)]);
    hatch.is_solid = false;
    hatch.elevation = 3.0;
    hatch.pattern.name = "PRUEBA".to_owned();
    // Lines at 1, 3, 5, 7 and 9, and points each 4 at 2, 6 and 10 apart.
    hatch.pattern.add_line(line(Vec::new(), 1.0));
    hatch.pattern.add_line(line(vec![0.0, -4.0], 0.5));
    hatch.common.color = acadrust::types::Color::Index(4);
    hatch.common.transparency = acadrust::types::Transparency::from_percent(0.5);
    let mut data = ExtendedDataRecord::new("ACAD");
    data.add_value(XDataValue::String("its origin".to_owned()));
    hatch.common.extended_data.add_record(data);
    let (mut doc, id) = alone(hatch);
    let color = doc.cad().get_entity(handle(id)).unwrap().common().color;
    let made = doc.explode_hatch(id).unwrap();
    assert!(doc.entity(id).is_none());
    let (mut lines, mut points) = (Vec::new(), 0);
    for &one in &made {
        let entity = doc.cad().get_entity(handle(one)).unwrap();
        assert_eq!(entity.common().color, color);
        assert!(
            entity.common().extended_data.is_empty(),
            "it is the hatch's"
        );
        assert!((entity.common().transparency.as_percent() - 0.5).abs() < 0.01);
        match entity {
            EntityType::Line(l) => {
                assert_eq!((l.start.z, l.end.z), (3.0, 3.0));
                assert!(near((l.end.x - l.start.x).abs(), 10.0));
                lines.push(l.start.y);
            }
            EntityType::Point(at) => {
                assert_eq!(at.location.z, 3.0);
                points += 1;
            }
            other => panic!("neither: {other:?}"),
        }
    }
    lines.sort_by(f64::total_cmp);
    assert_eq!(lines, [1.0, 3.0, 5.0, 7.0, 9.0]);
    // At 0, 4 and 8, on five rows.
    assert_eq!(points, 15);
}

#[test]
fn what_has_no_lines_does_not_explode() {
    let (mut doc, id) = alone(solid(vec![box_path(0.0, 0.0, 1.0)]));
    assert!(doc.explode_hatch(id).is_err());
    let (mut far, other) = alone({
        let mut hatch = solid(vec![box_path(0.0, 0.0, 1.0)]);
        hatch.is_solid = false;
        hatch.pattern.add_line(HatchPatternLine {
            angle: FRAC_PI_2,
            base_point: Vector2::new(0.0, 0.0),
            offset: Vector2::new(1e-6, 0.0),
            dash_lengths: Vec::new(),
        });
        hatch
    });
    assert!(far.explode_hatch(other).is_err(), "too many");
    let mut mpolygon = solid(vec![box_path(0.0, 0.0, 1.0)]);
    mpolygon.is_mpolygon = true;
    let (mut own, polygon) = alone(mpolygon);
    assert!(own.explode_hatch(polygon).is_err());
    assert!(own.areas_of_hatch(polygon).is_empty());
    assert!(doc.entity(id).is_some() && far.entity(other).is_some());
}

#[test]
fn a_tilted_hatch_is_left_as_it_is() {
    let mut hatch = solid(vec![box_path(0.0, 0.0, 1.0)]);
    hatch.normal = Vector3::new(1.0, 0.0, 0.0);
    let (mut doc, id) = alone(hatch);
    assert!(doc.areas_of_hatch(id).is_empty());
    assert!(doc.separate_hatch(id).is_err());
    assert!(
        doc.make_hatch_boundary(id, BoundaryKind::Polyline, false)
            .is_err()
    );
    assert!(doc.explode_hatch(id).is_err());
    let edge = BoundaryEdge::Line(LineEdge {
        start: Vector2::new(0.0, 0.0),
        end: Vector2::new(1.0, 0.0),
    });
    let (mut open, bare) = alone(solid(vec![path(vec![edge])]));
    assert!(
        open.make_hatch_boundary(bare, BoundaryKind::Region, false)
            .is_err()
    );
}
