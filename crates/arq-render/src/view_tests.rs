//! Tests of the preset views (a submodule of `view`): each one's screen
//! axes, worked out by hand from AutoCAD's view directions.

use super::*;

fn close(a: [f64; 3], b: [f64; 3]) -> bool {
    (0..3).all(|i| (a[i] - b[i]).abs() < 1e-12)
}

fn p(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

#[test]
fn orthographic_views_keep_their_axes_square() {
    let (x, y, z) = ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]);
    let minus = |v: [f64; 3]| [-v[0], -v[1], -v[2]];
    for (view, right, up) in [
        (View::Top, x, y),
        // Turned over about Y: X runs to the left.
        (View::Bottom, minus(x), y),
        (View::Front, x, z),
        (View::Back, minus(x), z),
        (View::Left, minus(y), z),
        (View::Right, y, z),
    ] {
        let (r, u) = view.axes();
        assert!(close(r, right) && close(u, up), "{view:?}: {r:?} {u:?}");
    }
}

#[test]
fn the_plan_projects_onto_x_and_y() {
    assert_eq!(View::Top.project(p(3.0, 4.0, 50.0)), (3.0, 4.0));
    assert_eq!(View::Front.project(p(3.0, 4.0, 50.0)), (3.0, 50.0));
}

#[test]
fn isometric_views_show_the_three_axes_alike() {
    // From the southwest: X runs right and up, Y left and up, Z straight
    // up; each axis keeps √(2/3) of its length.
    let (right, up) = View::SwIso.axes();
    let s = 2.0f64.sqrt();
    let t = 6.0f64.sqrt();
    assert!(close(right, [1.0 / s, -1.0 / s, 0.0]), "{right:?}");
    assert!(close(up, [1.0 / t, 1.0 / t, 2.0 / t]), "{up:?}");
    for view in [View::SwIso, View::SeIso, View::NeIso, View::NwIso] {
        for axis in [p(1.0, 0.0, 0.0), p(0.0, 1.0, 0.0), p(0.0, 0.0, 1.0)] {
            let (a, b) = view.project(axis);
            assert!(((a * a + b * b) - 2.0 / 3.0).abs() < 1e-12, "{view:?}");
        }
        let (a, b) = view.project(p(0.0, 0.0, 1.0));
        assert!(a.abs() < 1e-12 && b > 0.0, "{view:?}: Z points up");
    }
    // From the northeast X runs left and down.
    let (a, b) = View::NeIso.project(p(1.0, 0.0, 0.0));
    assert!(a < 0.0 && b < 0.0, "{a} {b}");
}

#[test]
fn views_by_name() {
    assert_eq!(View::from_name("SWiso"), Some(View::SwIso));
    assert_eq!(View::from_name("plan"), None);
    for view in View::ALL {
        assert_eq!(View::from_name(view.name()), Some(view));
    }
    assert_eq!(View::default(), View::Top);
}

#[test]
fn a_picked_point_falls_on_the_xy_plane() {
    assert_eq!(View::Top.plane_point(3.0, 4.0), Some((3.0, 4.0)));
    // Every view that sees the plane gives back the ground point it shows.
    for view in [
        View::Top,
        View::Bottom,
        View::SwIso,
        View::SeIso,
        View::NeIso,
        View::NwIso,
    ] {
        let (across, up) = view.project(p(5.0, -7.0, 0.0));
        let (x, y) = view.plane_point(across, up).unwrap();
        assert!(
            (x - 5.0).abs() < 1e-12 && (y + 7.0).abs() < 1e-12,
            "{view:?}: {x} {y}"
        );
    }
    // A point high up is seen where the plane lies farther along the line
    // of sight: from the southwest, toward the northeast.
    let (across, up) = View::SwIso.project(p(0.0, 0.0, 3.0));
    let (x, y) = View::SwIso.plane_point(across, up).unwrap();
    assert!(
        (x - 3.0).abs() < 1e-12 && (y - 3.0).abs() < 1e-12,
        "{x} {y}"
    );
    for view in [View::Front, View::Back, View::Left, View::Right] {
        assert_eq!(view.plane_point(1.0, 2.0), None, "{view:?}: seen edge on");
    }
}

#[test]
fn a_kept_direction_names_its_view() {
    assert_eq!(
        View::from_direction([2.0, 2.0, 2.0]),
        Some(View::NeIso),
        "any length"
    );
    assert_eq!(View::from_direction([0.0, -3.0, 0.0]), Some(View::Front));
    assert_eq!(View::from_direction([1.0, 2.0, 3.0]), None);
    assert_eq!(View::from_direction([0.0, 0.0, 0.0]), None);
    assert_eq!(View::from_direction([f64::NAN, 0.0, 1.0]), None);
    let mut doc = arq_core::Document::new();
    assert_eq!(View::kept_in(&doc), View::Top);
    doc.keep_view([-1.0, -1.0, 1.0], (0.0, 0.0), 10.0).unwrap();
    assert_eq!(View::kept_in(&doc), View::SwIso);
    // A free direction, as AutoCAD's orbit leaves: shown from there
    // (ADR 0050 D7).
    doc.keep_view([1.0, 2.0, 3.0], (0.0, 0.0), 10.0).unwrap();
    assert_eq!(View::kept_in(&doc), View::looking([1.0, 2.0, 3.0]).unwrap());
    assert_eq!(View::kept_in(&doc).name(), "custom");
    let turned = arq_core::KeptView {
        direction: [-1.0, -1.0, 1.0],
        target: [0.0; 3],
        twist: 0.5,
        center: (0.0, 0.0),
        height: 1.0,
    };
    assert_eq!(View::of_kept(turned), View::Top, "turned: in plan");
    assert_eq!(
        View::of_kept(KeptView {
            twist: 0.0,
            ..turned
        }),
        View::SwIso
    );
}

#[test]
fn a_kept_frame_is_its_center_from_the_target_and_its_height() {
    let plan = KeptView {
        direction: [0.0, 0.0, 1.0],
        target: [100.0, 200.0, 7.0],
        twist: 0.0,
        center: (5.0, -3.0),
        height: 40.0,
    };
    // In plan the view's across and up are X and Y: the target adds.
    assert_eq!(View::kept_frame(plan), Some(((105.0, 197.0), 40.0)));
    // From the front, across is X and up is Z.
    let front = KeptView {
        direction: [0.0, -1.0, 0.0],
        ..plan
    };
    assert_eq!(View::kept_frame(front), Some(((105.0, 4.0), 40.0)));
    // A free direction: across and up are its own.
    let free = KeptView {
        direction: [1.0, -2.0, 2.0],
        ..plan
    };
    let (right, up) = View::looking(free.direction).unwrap().axes();
    let ((x, y), height) = View::kept_frame(free).unwrap();
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    assert!((x - (5.0 + dot(plan.target, right))).abs() < 1e-9, "{x}");
    assert!((y - (-3.0 + dot(plan.target, up))).abs() < 1e-9, "{y}");
    assert_eq!(height, 40.0);
    // Turned, or no height: none.
    for kept in [
        KeptView { twist: 0.3, ..plan },
        KeptView { twist: 0.3, ..free },
        KeptView {
            height: 0.0,
            ..plan
        },
        // The codec's default viewport, no one's choice.
        KeptView {
            target: [0.0; 3],
            center: (0.0, 0.0),
            height: 10.0,
            ..plan
        },
        KeptView {
            height: f64::NAN,
            ..plan
        },
    ] {
        assert_eq!(View::kept_frame(kept), None, "{kept:?}");
    }
}

#[test]
fn any_direction_is_a_view_a_presets_is_the_preset() {
    assert_eq!(
        View::looking([0.0, 0.0, 5.0]),
        Some(View::Top),
        "any length"
    );
    assert_eq!(View::looking([-2.0, -2.0, 2.0]), Some(View::SwIso));
    let free = View::looking([0.0, -2.0, 2.0]).unwrap();
    assert!(!free.is_preset() && View::SwIso.is_preset());
    assert_eq!(free.name(), "custom");
    let h = 0.5f64.sqrt();
    assert!(close(free.direction(), [0.0, -h, h]), "of length one");
    assert_eq!(View::looking([0.0; 3]), None);
    assert_eq!(View::looking([f64::INFINITY, 0.0, 1.0]), None);
    assert_eq!(View::from_name("custom"), None, "-VIEW takes presets only");
    // From the front and above, X runs right and Z leans up.
    let (right, up) = free.axes();
    assert!(close(right, [1.0, 0.0, 0.0]), "{right:?}");
    assert!(close(up, [0.0, h, h]), "{up:?}");
}

#[test]
fn near_the_vertical_y_is_up_as_autocads_arbitrary_axis() {
    // Within 1/64 of the vertical AutoCAD takes Y as up; beyond, Z.
    let near = View::looking([0.01, -0.01, 1.0]).unwrap();
    let (right, up) = near.axes();
    assert!(up[1] > 0.99 && right[0] > 0.99, "{right:?} {up:?}");
    let farther = View::looking([0.02, 0.0, 1.0]).unwrap();
    let (right, up) = farther.axes();
    // Z turned square to a direction leaning east: up points west, and
    // north is to the right.
    assert!(up[0] < -0.99 && right[1] > 0.99, "{right:?} {up:?}");
}

#[test]
fn a_named_view_s_frame_may_be_the_plan_about_the_origin() {
    // ADR 0051: a view saved there under a name is someone's choice.
    let plan = KeptView {
        direction: [0.0, 0.0, 1.0],
        target: [0.0; 3],
        twist: 0.0,
        center: (0.0, 0.0),
        height: 10.0,
    };
    assert_eq!(View::kept_frame(plan), None);
    assert_eq!(View::frame(plan), Some(((0.0, 0.0), 10.0)));
    assert_eq!(View::frame(KeptView { twist: 0.3, ..plan }), None);
}

#[test]
fn a_projection_projects_as_its_view() {
    // Its axes are worked out once; each point lands where the view puts it,
    // to the bit.
    let free = View::looking([0.3, -2.0, 1.1]).unwrap();
    let near_vertical = View::looking([0.001, 0.001, 1.0]).unwrap();
    let points = [p(0.0, 0.0, 0.0), p(1.0, -2.0, 3.5), p(-4e6, 7e5, -12.25)];
    for view in [
        View::Top,
        View::Front,
        View::Left,
        View::SwIso,
        View::NeIso,
        free,
        near_vertical,
    ] {
        let projection = view.projection();
        for &point in &points {
            let (right, up) = view.axes();
            let q = [point.x(), point.y(), point.z()];
            let by_axes = (dot(q, right), dot(q, up));
            assert_eq!(projection.project(point), by_axes, "{view:?} {point:?}");
            assert_eq!(view.project(point), by_axes, "{view:?} {point:?}");
        }
    }
}
