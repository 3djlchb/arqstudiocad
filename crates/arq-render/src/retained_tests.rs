//! Tests of the retained geometry (a submodule of `retained`), on the CPU.

use arq_core::{CadDocument, Color, DrawItem, Shape};
use arq_geometry::{Bounds2, Point2};

use super::*;

const DARK: Style = Style {
    background: [33, 40, 48],
    lineweights: None,
    transparency: true,
    linetypes: 1.0,
};

fn p(x: f64, y: f64) -> Point2 {
    Point2::new(x, y).unwrap()
}

/// A 100 × 100 view of the origin at one pixel per unit.
fn camera() -> Camera {
    Camera::new(100, 100)
}

fn world(r: &Retained, v: &Vertex) -> (f64, f64) {
    (
        r.origin.0 + f64::from(v.at[0]),
        r.origin.1 + f64::from(v.at[1]),
    )
}

#[test]
fn a_line_is_two_vertices_in_its_color() {
    let mut cad = CadDocument::new();
    let (id, _) = cad.add_line(p(-30.0, 10.0), p(30.0, 10.0)).unwrap();
    cad.set_entity_color(&[id], Color::Index(1)).unwrap();
    let scene = Scene::build(cad.document());
    let r = Retained::build(&scene, &camera(), DARK).unwrap();
    assert_eq!(r.vertices.len(), 2);
    assert_eq!(world(&r, &r.vertices[0]), (-30.0, 10.0));
    assert_eq!(world(&r, &r.vertices[1]), (30.0, 10.0));
    assert!(r.vertices.iter().all(|v| v.rgba == [255, 0, 0, 255]));
    assert!(
        r.vertices
            .iter()
            .all(|v| v.along == SOLID && v.offset == [0.0, 0.0])
    );
}

#[test]
fn bylayer_pattern_is_retained_as_world_space_dashes() {
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![5.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (layer, _) = cad.create_layer("Dashed layer").unwrap();
    cad.set_layer_linetype(layer, "DASHED").unwrap();
    let (id, _) = cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    cad.set_entity_layer(&[id], layer).unwrap();

    let r = Retained::build(&Scene::build(cad.document()), &camera(), DARK).unwrap();
    let dashes: Vec<_> = r
        .vertices
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| (world(&r, &pair[0]).0, world(&r, &pair[1]).0))
        .collect();
    assert_eq!(
        dashes,
        // Fitted to its ends, as AutoCAD's: the 5 units left over are
        // shared by the first and the last dash, both reaching the ends.
        [
            (-30.0, -22.5),
            (-17.5, -12.5),
            (-7.5, -2.5),
            (2.5, 7.5),
            (12.5, 17.5),
            (22.5, 30.0)
        ]
    );
}

#[test]
fn survey_coordinates_stay_small_and_exact() {
    let (x0, y0) = (500_000.123, 9_977_000.456);
    let mut cad = CadDocument::new();
    cad.add_line(p(x0 - 0.001, y0), p(x0 + 0.001, y0)).unwrap();
    let scene = Scene::build(cad.document());
    let mut cam = camera();
    cam.fit(Bounds2::new(
        p(x0 - 0.002, y0 - 0.002),
        p(x0 + 0.002, y0 + 0.002),
    ));
    let r = Retained::build(&scene, &cam, DARK).unwrap();
    assert_eq!(r.vertices.len(), 2);
    for (v, x) in r.vertices.iter().zip([x0 - 0.001, x0 + 0.001]) {
        assert!(v.at[0].abs() < 0.1 && v.at[1].abs() < 0.1, "{v:?} is small");
        let (wx, wy) = world(&r, v);
        // A ten-millionth of a millimetre on a coordinate of ten million.
        assert!((wx - x).abs() < 1e-9 && (wy - y0).abs() < 1e-9, "{wx} {wy}");
    }
}

#[test]
fn far_geometry_is_clipped_to_the_region() {
    let mut cad = CadDocument::new();
    cad.add_line(p(-1000.0, -1000.0), p(1000.0, 1000.0))
        .unwrap();
    cad.add_circle(p(10_000.0, 10_000.0), 1.0).unwrap();
    let scene = Scene::build(cad.document());
    let mut cam = camera();
    cam.zoom_at(50.0, 50.0, 1e6);
    let r = Retained::build(&scene, &cam, DARK).unwrap();
    assert_eq!(r.vertices.len(), 2, "the diagonal only, clipped");
    // The view is 1e-4 wide; the region nine views, so 9e-4.
    for v in &r.vertices {
        assert!(v.at[0].abs() <= 4.6e-4 && v.at[1].abs() <= 4.6e-4, "{v:?}");
    }
}

#[test]
fn points_dots_and_dashes() {
    let items = vec![
        DrawItem {
            shape: Shape::Point(p(10.0, 10.0)),
            color: Color::Index(2),
            linetype: None,
            run: None,
        },
        DrawItem {
            shape: Shape::Placeholder(Bounds2::new(p(-20.0, -20.0), p(0.0, -10.0))),
            color: Color::Index(4),
            linetype: None,
            run: None,
        },
    ];
    let scene = Scene::from_items(items);
    let r = Retained::build(&scene, &camera(), DARK).unwrap();
    let (point, dashed) = r.vertices.split_at(4);
    let offsets: Vec<_> = point.iter().map(|v| v.offset).collect();
    assert_eq!(
        offsets,
        [[-2.0, 0.0], [2.0, 0.0], [0.0, -2.0], [0.0, 2.0]],
        "a cross two pixels each way"
    );
    assert_eq!(dashed.len(), 8, "four dashed sides");
    for side in dashed.chunks(2) {
        assert_eq!(side[0].along, 0.0, "dashes start at each side's start");
        assert!(
            side[1].along == 10.0 || side[1].along == 20.0,
            "{:?}",
            side[1]
        );
    }

    assert!(r.dots.is_empty(), "nothing that small");

    // A circle far smaller than a pixel is a dot at its center, and so is
    // a segment that can be shorter than a pixel within the band (half the
    // scale: under two units here), at its middle.
    let mut cad = CadDocument::new();
    cad.add_circle(p(0.0, 0.0), 0.01).unwrap();
    cad.add_line(p(10.0, 10.0), p(11.5, 10.0)).unwrap();
    cad.add_line(p(20.0, 20.0), p(22.5, 20.0)).unwrap();
    // Exactly two units, a pixel at the band's coarse end: not a dot.
    cad.add_line(p(-20.0, 20.0), p(-20.0, 22.0)).unwrap();
    let r = Retained::build(&Scene::build(cad.document()), &camera(), DARK).unwrap();
    assert_eq!(r.vertices.len(), 6, "the lines, not the circle");
    let dots: Vec<_> = r.dots.iter().map(|v| world(&r, v)).collect();
    assert_eq!(dots, [(0.0, 0.0), (10.75, 10.0)], "the long line has none");
}

#[test]
fn arcs_are_fine_enough_for_the_whole_band() {
    let mut cad = CadDocument::new();
    cad.add_circle(p(0.0, 0.0), 40.0).unwrap();
    let scene = Scene::build(cad.document());
    let r = Retained::build(&scene, &camera(), DARK).unwrap();
    // At twice the scale, each chord strays at most a quarter pixel.
    let scale = 2.0;
    for seg in r.vertices.chunks(2) {
        let (a, b) = (world(&r, &seg[0]), world(&r, &seg[1]));
        let mid = ((a.0 + b.0) / 2.0, (a.1 + b.1) / 2.0);
        let sagitta = 40.0 - mid.0.hypot(mid.1);
        assert!(sagitta * scale <= ARC_TOLERANCE_PX + 1e-9, "{sagitta}");
    }
}

#[test]
fn it_serves_until_the_scene_the_zoom_or_the_view_moves_on() {
    let mut cad = CadDocument::new();
    cad.add_line(p(-30.0, 0.0), p(30.0, 0.0)).unwrap();
    let mut scene = Scene::build(cad.document());
    let cam = camera();
    let r = Retained::build(&scene, &cam, DARK).unwrap();
    assert!(r.serves(&scene, &cam, DARK));

    let mut panned = cam;
    panned.pan(300.0, 0.0); // three views: still in the region
    assert!(r.serves(&scene, &panned, DARK));
    panned.pan(200.0, 0.0); // five views: out of it
    assert!(!r.serves(&scene, &panned, DARK));

    let mut zoomed = cam;
    zoomed.zoom_at(50.0, 50.0, 1.9);
    assert!(r.serves(&scene, &zoomed, DARK));
    zoomed.zoom_at(50.0, 50.0, 1.2);
    assert!(!r.serves(&scene, &zoomed, DARK), "past the band");
    let mut out = cam;
    out.zoom_at(50.0, 50.0, 1.0 / 2.1);
    assert!(!r.serves(&scene, &out, DARK));

    let light = Style {
        background: [250, 250, 250],
        lineweights: None,
        transparency: true,
        linetypes: 1.0,
    };
    assert!(
        !r.serves(&scene, &cam, light),
        "colors depend on the background"
    );

    let (_, changes) = cad.add_circle(p(0.0, 0.0), 5.0).unwrap();
    assert!(scene.update(cad.document(), &changes));
    assert!(!r.serves(&scene, &cam, DARK), "the scene changed");
    let rebuilt = Scene::build(cad.document());
    assert!(!r.serves(&rebuilt, &cam, DARK), "another scene");
}

#[test]
fn only_the_real_ends_are_kept() {
    // A line's two ends and an arc's first and last points; a circle has
    // none, and the joints between chords are not ends.
    let mut cad = CadDocument::new();
    cad.add_line(p(-40.0, 0.0), p(-20.0, 0.0)).unwrap();
    cad.add_circle(p(0.0, 0.0), 10.0).unwrap();
    cad.add_arc(p(20.0, 0.0), 10.0, 0.0, std::f64::consts::FRAC_PI_2)
        .unwrap();
    let r = Retained::build(&Scene::build(cad.document()), &camera(), DARK).unwrap();
    let ends: Vec<_> = r
        .ends
        .iter()
        .map(|v| world(&r, v))
        .map(|(x, y)| ((x * 1e6).round() / 1e6, (y * 1e6).round() / 1e6))
        .collect();
    assert_eq!(
        ends,
        [(-40.0, 0.0), (-20.0, 0.0), (30.0, 0.0), (20.0, 10.0)]
    );
    assert!(r.vertices.len() > 20, "the chords themselves");
}

#[test]
fn a_band_is_kept_as_triangles_clipped_to_the_region() {
    let mut cad = CadDocument::new();
    let style = arq_core::PolylineStyle {
        width: 4.0,
        ..Default::default()
    };
    let (id, _) = cad
        .add_polyline_with(
            &[(p(-1000.0, 0.0), 0.0), (p(1000.0, 0.0), 0.0)],
            false,
            style,
        )
        .unwrap();
    cad.set_entity_color(&[id], Color::Index(1)).unwrap();
    let scene = Scene::build(cad.document());
    let r = Retained::build(&scene, &camera(), DARK).unwrap();
    assert!(!r.triangles.is_empty() && r.triangles.len().is_multiple_of(3));
    assert!(
        r.triangles
            .iter()
            .all(|v| v.rgba == [255, 0, 0, 255] && v.along == SOLID)
    );
    // The region is nine views of 100: nothing beyond ±450.
    for v in &r.triangles {
        let (x, y) = world(&r, v);
        assert!(
            x.abs() <= 450.0 + 1e-3 && y.abs() <= 2.0 + 1e-3,
            "({x}, {y})"
        );
    }
    assert_eq!(r.vertices.len(), 2, "its centerline is a line too");
}

#[test]
fn an_ellipse_keeps_the_vertices_its_chords_kept() {
    // ADR 0040: the GPU gets the very lines, dots and ends of the chords.
    let e = arq_geometry::Ellipse::new(
        p(10.0, -5.0),
        arq_geometry::Vector2::new(30.0, 12.0).unwrap(),
        0.45,
        0.3,
        4.9,
    )
    .unwrap();
    let mut exact = CadDocument::new();
    exact.add_ellipse(e).unwrap();
    let mut chords = CadDocument::new();
    for w in e.flatten().windows(2) {
        chords.add_line(w[0], w[1]).unwrap();
    }
    let a = Retained::build(&Scene::build(exact.document()), &camera(), DARK).unwrap();
    let b = Retained::build(&Scene::build(chords.document()), &camera(), DARK).unwrap();
    assert_eq!(a.vertices, b.vertices);
    assert_eq!(a.dots, b.dots);
    assert_eq!(a.ends, b.ends);
    assert!(!a.vertices.is_empty());
}

#[test]
fn a_spline_keeps_the_vertices_its_chords_kept() {
    // ADR 0042: the GPU gets the very lines, dots and ends of the chords.
    let p = |x: f64, y: f64| Point2::new(x, y).unwrap();
    let points = vec![
        p(-30.0, -10.0),
        p(-10.0, 25.0),
        p(5.0, -20.0),
        p(20.0, 18.0),
        p(35.0, 0.0),
    ];
    let knots = vec![0.0, 0.0, 0.0, 0.0, 0.35, 1.0, 1.0, 1.0, 1.0];
    let s = arq_geometry::Spline::new(3, points, vec![], knots, false).unwrap();
    let color = Color::Index(2);
    let chords: Vec<DrawItem> = s
        .flatten()
        .windows(2)
        .filter_map(|w| arq_geometry::Line::new(w[0], w[1]).ok())
        .map(|l| DrawItem {
            shape: Shape::Line(l),
            color,
            linetype: None,
            run: None,
        })
        .collect();
    let exact = vec![DrawItem {
        shape: Shape::Spline(std::sync::Arc::new(s)),
        color,
        linetype: None,
        run: None,
    }];
    let a = Retained::build(&Scene::from_items(exact), &camera(), DARK).unwrap();
    let b = Retained::build(&Scene::from_items(chords), &camera(), DARK).unwrap();
    assert_eq!(a.vertices, b.vertices);
    assert_eq!(a.dots, b.dots);
    assert_eq!(a.ends, b.ends);
    assert!(!a.vertices.is_empty());
}

#[test]
fn a_dashed_circle_keeps_its_pattern_along_its_chords() {
    // As the CPU: the pattern runs on across the circle's chords, its
    // dashes about half its length, not the whole circle.
    let mut cad = CadDocument::new();
    cad.load_linetypes(&[arq_core::LinetypeDefinition {
        name: "DASHED".to_owned(),
        description: "Dashed".to_owned(),
        pattern: vec![5.0, -5.0],
        complex: Vec::new(),
    }])
    .unwrap();
    let (circle, _) = cad.add_circle(p(0.0, 0.0), 30.0).unwrap();
    cad.set_entity_linetype(&[circle], "DASHED").unwrap();
    let r = Retained::build(&Scene::build(cad.document()), &camera(), DARK).unwrap();
    let drawn: f64 = r
        .vertices
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| {
            let (a, b) = (world(&r, &pair[0]), world(&r, &pair[1]));
            (b.0 - a.0).hypot(b.1 - a.1)
        })
        .sum();
    let around = std::f64::consts::TAU * 30.0;
    assert!(
        (0.4 * around..0.6 * around).contains(&drawn),
        "{drawn} of {around}"
    );
}

fn marker(mode: i16, size: arq_core::MarkerSize) -> Scene {
    Scene::from_items(vec![DrawItem {
        shape: Shape::Marker(arq_core::Marker {
            at: p(10.0, 10.0),
            mode,
            size,
        }),
        color: Color::Index(2),
        linetype: None,
        run: None,
    }])
}

#[test]
fn a_point_by_the_view_is_built_for_its_height_one_in_units_in_the_world() {
    let by_view = marker(2, arq_core::MarkerSize::View(0.1));
    let r = Retained::build(&by_view, &camera(), DARK).unwrap();
    let offsets: Vec<_> = r.vertices.iter().map(|v| v.offset).collect();
    assert_eq!(
        offsets,
        [[-5.0, 0.0], [5.0, 0.0], [0.0, 5.0], [0.0, -5.0]],
        "10 % of 100 pixels, half each side"
    );
    assert!(r.vertices.iter().all(|v| world(&r, v) == (10.0, 10.0)));
    let mut zoomed = camera();
    zoomed.zoom_at(50.0, 50.0, 1.5);
    assert!(
        r.serves(&by_view, &zoomed, DARK),
        "the zoom keeps its pixels"
    );
    let mut taller = camera();
    taller.resize(100, 120);
    assert!(
        !r.serves(&by_view, &taller, DARK),
        "another height, other pixels"
    );

    let in_units = marker(2, arq_core::MarkerSize::Units(4.0));
    let r = Retained::build(&in_units, &camera(), DARK).unwrap();
    let ends: Vec<_> = r.vertices.iter().map(|v| world(&r, v)).collect();
    assert_eq!(ends, [(8.0, 10.0), (12.0, 10.0), (10.0, 8.0), (10.0, 12.0)]);
    assert!(r.vertices.iter().all(|v| v.offset == [0.0, 0.0]));
    assert!(r.serves(&in_units, &taller, DARK), "the drawing's own size");
}
