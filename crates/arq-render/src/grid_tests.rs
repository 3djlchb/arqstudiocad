//! Tests of the grid's lines (a submodule of `grid`).

use super::*;
use arq_core::IsoPlane;

const MINOR: [u8; 4] = [10, 20, 30, 255];
const MAJOR: [u8; 4] = [40, 50, 60, 255];

/// A 400 × 400 pixel view centred on `center`, `pixels` per unit.
fn camera(center: (f64, f64), pixels: f64) -> Camera {
    let mut camera = Camera::new(400, 400);
    camera.show(center, 400.0 / pixels);
    camera
}

fn grid(settings: GridSnap) -> Grid {
    Grid {
        settings,
        limits: ((0.0, 0.0), (12.0, 9.0)),
        look: GridLook {
            minor: MINOR,
            major: MAJOR,
        },
    }
}

/// One unit apart, a major every five, everywhere, not adaptive.
fn plain() -> GridSnap {
    GridSnap {
        grid_spacing: (1.0, 1.0),
        adaptive: false,
        beyond_limits: true,
        ..GridSnap::default()
    }
}

struct Line {
    a: [f32; 2],
    b: [f32; 2],
    major: bool,
    crisp: bool,
}

fn lines(items: &[OverlayItem]) -> Vec<Line> {
    items
        .iter()
        .map(|item| match item {
            OverlayItem::Stroke {
                points,
                rgba,
                width,
                dashed,
                closed,
                crisp,
            } => {
                assert_eq!(points.len(), 2);
                assert_eq!((*width, *dashed, *closed), (1.0, false, false));
                assert!(*rgba == MINOR || *rgba == MAJOR);
                Line {
                    a: points[0],
                    b: points[1],
                    major: *rgba == MAJOR,
                    crisp: *crisp,
                }
            }
            other => panic!("not a stroke: {other:?}"),
        })
        .collect()
}

fn vertical(line: &Line) -> bool {
    (line.a[0] - line.b[0]).abs() < 1e-3
}

/// The x of each vertical line, in order.
fn columns(lines: &[Line]) -> Vec<f32> {
    let mut xs: Vec<f32> = lines
        .iter()
        .filter(|l| vertical(l))
        .map(|l| l.a[0])
        .collect();
    xs.sort_by(f32::total_cmp);
    xs
}

/// The screen angle of a line, 0 to 180 degrees, y up.
fn angle(line: &Line) -> f64 {
    let (dx, dy) = (
        f64::from(line.b[0] - line.a[0]),
        -f64::from(line.b[1] - line.a[1]),
    );
    dy.atan2(dx).to_degrees().rem_euclid(180.0)
}

#[test]
fn off_draws_nothing() {
    let off = GridSnap {
        grid: false,
        ..plain()
    };
    assert!(
        grid(off)
            .strokes(View::Top, &camera((0.0, 0.0), 40.0), 1.0)
            .is_empty()
    );
}

#[test]
fn in_plan_lines_fall_on_the_spacing_crisp_with_a_major_every_five() {
    let found = lines(&grid(plain()).strokes(View::Top, &camera((0.0, 0.0), 40.0), 1.0));
    // 400 pixels at 40 a unit: x from -5 to 5, eleven columns.
    let xs = columns(&found);
    let expected: Vec<f32> = (-5..=5).map(|i| 200.0 + 40.0 * i as f32).collect();
    assert_eq!(xs, expected);
    assert_eq!(found.len(), 22, "as many rows");
    assert!(found.iter().all(|l| l.crisp), "axis-aligned: crisp");
    let majors: Vec<f32> = found
        .iter()
        .filter(|l| vertical(l) && l.major)
        .map(|l| l.a[0])
        .collect();
    assert_eq!(majors.len(), 3, "x = -5, 0, 5: {majors:?}");
    assert!(majors.contains(&200.0), "the base's line is major");
    // Minor lines first, majors over them.
    let first_major = found.iter().position(|l| l.major).unwrap();
    assert!(found[first_major..].iter().all(|l| l.major));
}

#[test]
fn the_ratio_gives_logical_pixels() {
    let found = lines(&grid(plain()).strokes(View::Top, &camera((0.0, 0.0), 40.0), 2.0));
    assert_eq!(columns(&found)[5], 100.0, "x = 0 at 200 physical pixels");
}

#[test]
fn the_base_and_the_angle_move_and_turn_the_lines() {
    let moved = GridSnap {
        snap_base: (0.25, 0.0),
        ..plain()
    };
    let xs = columns(&lines(&grid(moved).strokes(
        View::Top,
        &camera((0.0, 0.0), 40.0),
        1.0,
    )));
    assert!(xs.contains(&210.0), "{xs:?}");
    let turned = GridSnap {
        snap_angle: 30f64.to_radians(),
        ..plain()
    };
    let found = lines(&grid(turned).strokes(View::Top, &camera((0.0, 0.0), 40.0), 1.0));
    assert!(!found.is_empty() && found.iter().all(|l| !l.crisp));
    for line in &found {
        let a = angle(line);
        assert!((a - 30.0).abs() < 1e-3 || (a - 120.0).abs() < 1e-3, "{a}");
    }
}

#[test]
fn a_zero_grid_spacing_takes_the_snap_s() {
    let follows = GridSnap {
        grid_spacing: (0.0, 0.0),
        snap_spacing: (2.0, 2.0),
        ..plain()
    };
    let xs = columns(&lines(&grid(follows).strokes(
        View::Top,
        &camera((0.0, 0.0), 40.0),
        1.0,
    )));
    assert_eq!(xs[1] - xs[0], 80.0);
}

#[test]
fn too_dense_is_not_drawn_unless_adaptive() {
    // A unit is 2 pixels: lines would be 2 apart.
    let dense = camera((0.0, 0.0), 2.0);
    assert!(grid(plain()).strokes(View::Top, &dense, 1.0).is_empty());
    let adaptive = GridSnap {
        adaptive: true,
        ..plain()
    };
    let found = lines(&grid(adaptive).strokes(View::Top, &dense, 1.0));
    let xs = columns(&found);
    // Every fifth line is kept, 10 pixels apart; every fifth of those major.
    assert!(
        xs.windows(2).all(|w| (w[1] - w[0] - 10.0).abs() < 1e-3),
        "{xs:?}"
    );
    let majors = found.iter().filter(|l| vertical(l) && l.major).count();
    assert!(majors > 0 && majors * 5 <= xs.len() + 5);
    // Zoomed out further, every twenty-fifth.
    let far = lines(&grid(adaptive).strokes(View::Top, &camera((0.0, 0.0), 0.4), 1.0));
    let xs = columns(&far);
    assert!(
        xs.windows(2).all(|w| (w[1] - w[0] - 10.0).abs() < 1e-3),
        "{xs:?}"
    );
}

#[test]
fn subdivision_adds_lines_when_zoomed_in() {
    let near = camera((0.0, 0.0), 200.0);
    let adaptive = GridSnap {
        adaptive: true,
        ..plain()
    };
    let whole = columns(&lines(&grid(adaptive).strokes(View::Top, &near, 1.0)));
    assert_eq!(whole[1] - whole[0], 200.0, "adaptive alone adds none");
    let subdivided = GridSnap {
        subdivide: true,
        ..adaptive
    };
    let xs = columns(&lines(&grid(subdivided).strokes(View::Top, &near, 1.0)));
    assert_eq!(xs[1] - xs[0], 40.0, "a fifth of a unit");
    let ignored = GridSnap {
        adaptive: false,
        subdivide: true,
        ..plain()
    };
    let xs = columns(&lines(&grid(ignored).strokes(View::Top, &near, 1.0)));
    assert_eq!(xs[1] - xs[0], 200.0, "subdivision needs the adaptive grid");
}

#[test]
fn within_the_limits_unless_beyond() {
    let within = GridSnap {
        beyond_limits: false,
        ..plain()
    };
    // Centred on the limits' (0,0)-(12,9), 20 pixels a unit.
    let view = camera((6.0, 4.5), 20.0);
    let found = lines(&grid(within).strokes(View::Top, &view, 1.0));
    let (left, right) = (200.0 - 6.0 * 20.0, 200.0 + 6.0 * 20.0);
    let (top, bottom) = (200.0 - 4.5 * 20.0, 200.0 + 4.5 * 20.0);
    for line in &found {
        for p in [line.a, line.b] {
            assert!(p[0] >= left - 1e-3 && p[0] <= right + 1e-3, "{p:?}");
            assert!(p[1] >= top - 1e-3 && p[1] <= bottom + 1e-3, "{p:?}");
        }
    }
    assert_eq!(columns(&found).len(), 13, "x = 0 to 12");
    let beyond = lines(&grid(plain()).strokes(View::Top, &view, 1.0));
    assert!(columns(&beyond).len() > 13);
}

#[test]
fn seen_edge_on_there_is_no_grid_and_in_3d_it_lies_on_the_plane() {
    let view = camera((0.0, 0.0), 40.0);
    for edge_on in [View::Front, View::Back, View::Left, View::Right] {
        assert!(
            grid(plain()).strokes(edge_on, &view, 1.0).is_empty(),
            "{edge_on:?}"
        );
    }
    let found = lines(&grid(plain()).strokes(View::SwIso, &view, 1.0));
    assert!(!found.is_empty());
    assert!(found.iter().all(|l| !l.crisp), "slanted: antialiased");
    // The plane's X and Y axes as the SW isometric shows them.
    let angles: Vec<f64> = found.iter().map(angle).collect();
    let near = |target: f64| angles.iter().any(|a| (a - target).abs() < 0.5);
    assert!(near(30.0) && near(150.0), "{angles:?}");
}

#[test]
fn isometric_draws_the_two_axes_of_its_plane() {
    let view = camera((0.0, 0.0), 40.0);
    for (plane, expected) in [
        (IsoPlane::Left, [90.0, 150.0]),
        (IsoPlane::Top, [30.0, 150.0]),
        (IsoPlane::Right, [30.0, 90.0]),
    ] {
        let iso = GridSnap {
            isometric: true,
            isoplane: plane,
            ..plain()
        };
        let found = lines(&grid(iso).strokes(View::Top, &view, 1.0));
        assert!(!found.is_empty(), "{plane:?}");
        for line in &found {
            let a = angle(line);
            assert!(
                expected.iter().any(|e| (a - e).abs() < 1e-3),
                "{plane:?}: {a}"
            );
        }
        for e in expected {
            assert!(
                found.iter().any(|l| (angle(l) - e).abs() < 1e-3),
                "{plane:?} {e}"
            );
        }
    }
}

#[test]
fn far_from_the_origin_the_lines_stay_on_the_spacing() {
    // Survey coordinates: the lattice is counted from the base in f64.
    let view = camera((1_000_000.0, 2_000_000.0), 40.0);
    let xs = columns(&lines(&grid(plain()).strokes(View::Top, &view, 1.0)));
    assert!(
        xs.windows(2).all(|w| (w[1] - w[0] - 40.0).abs() < 1e-2),
        "{xs:?}"
    );
}

/// Ten units apart on a 100 × 100 view of a unit a pixel, or two and a
/// half pixels but in plan, a line from `view`: the grid's lines and what
/// they are drawn under.
pub(crate) fn under_a_line(view: View) -> (crate::Scene, Camera, Vec<OverlayItem>) {
    let mut cad = arq_core::CadDocument::new();
    let p = |x, y| arq_geometry::Point2::new(x, y).unwrap();
    cad.add_line(p(-30.0, -0.5), p(30.0, -0.5)).unwrap();
    let scene = crate::Scene::build_in(cad.document(), view);
    let mut camera = Camera::new(100, 100);
    if view != View::Top {
        camera.show((0.0, 0.0), 40.0);
    }
    let tens = GridSnap {
        grid_spacing: (10.0, 10.0),
        ..plain()
    };
    let under = grid(tens).strokes(scene.view(), &camera, 1.0);
    (scene, camera, under)
}

#[test]
fn the_cpu_paints_the_grid_under_the_drawing() {
    let style = crate::Style {
        background: [33, 40, 48],
        lineweights: None,
        transparency: true,
        linetypes: 1.0,
    };
    let (scene, camera, under) = under_a_line(View::Top);
    let img = crate::render_over(&scene, &camera, style, &under, 1.0);
    let at = |x: u32, y: u32| {
        let i = ((y * img.width + x) * 4) as usize;
        [img.pixels[i], img.pixels[i + 1], img.pixels[i + 2]]
    };
    let rgb = |c: [u8; 4]| [c[0], c[1], c[2]];
    assert_eq!(at(60, 25), rgb(MINOR), "a minor column, x = 10");
    assert_eq!(at(20, 30), rgb(MINOR), "a minor row, y = 20");
    assert_eq!(at(50, 25), rgb(MAJOR), "the major column, x = 0");
    assert_eq!(at(55, 25), style.background, "between lines");
    assert_eq!(at(61, 25), style.background, "one pixel wide");
    assert_eq!(at(60, 50), [255, 255, 255], "the drawing over the grid");
    // Without it, the background alone.
    let bare = crate::render(&scene, &camera, style);
    let i = ((25 * bare.width + 60) * 4) as usize;
    assert_eq!(bare.pixels[i..i + 3], style.background);
}
