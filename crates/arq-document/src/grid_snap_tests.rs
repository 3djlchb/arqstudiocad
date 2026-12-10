//! Tests of the grid and the snap a drawing keeps (a submodule of
//! `grid_snap`).

use super::*;

/// Every setting changed from the template's, each to its own value.
fn changed() -> GridSnap {
    GridSnap {
        grid: false,
        snap: true,
        grid_spacing: (2.5, 4.0),
        snap_spacing: (0.25, 0.75),
        snap_base: (1.5, -2.0),
        snap_angle: 0.3,
        isometric: true,
        isoplane: IsoPlane::Right,
        grid_major: 7,
        adaptive: false,
        subdivide: true,
        // Each flag apart from the others, so none can stand for another.
        beyond_limits: false,
        follow_ucs: true,
    }
}

#[test]
fn a_new_drawing_has_autocad_s_template_grid_and_snap() {
    let settings = Document::new().grid_snap();
    assert_eq!(settings, GridSnap::default());
    assert!(settings.grid && !settings.snap);
    assert_eq!(
        (settings.grid_spacing, settings.snap_spacing),
        ((0.5, 0.5), (0.5, 0.5))
    );
    assert_eq!((settings.grid_major, settings.adaptive), (5, true));
    assert!(
        settings.beyond_limits && !settings.subdivide,
        "GRIDDISPLAY 3"
    );
}

#[test]
fn the_grid_and_snap_are_saved_and_read_back() {
    let mut doc = Document::new();
    doc.set_grid_snap(changed()).unwrap();
    assert_eq!(doc.grid_snap(), changed());
    let dir = tempfile::tempdir().unwrap();
    for name in ["rejilla.dwg", "rejilla.dxf"] {
        let path = dir.path().join(name);
        doc.save(&path).unwrap();
        assert_eq!(
            Document::open(&path).unwrap().grid_snap(),
            changed(),
            "{name}"
        );
    }
}

#[test]
fn each_isometric_plane_is_kept() {
    let dir = tempfile::tempdir().unwrap();
    for plane in [IsoPlane::Left, IsoPlane::Top, IsoPlane::Right] {
        assert_eq!(IsoPlane::of_code(plane.code()), plane);
        let mut doc = Document::new();
        let settings = GridSnap {
            isometric: true,
            isoplane: plane,
            ..GridSnap::default()
        };
        doc.set_grid_snap(settings).unwrap();
        let path = dir.path().join("iso.dwg");
        doc.save(&path).unwrap();
        assert_eq!(Document::open(&path).unwrap().grid_snap().isoplane, plane);
    }
    assert_eq!(IsoPlane::of_code(9), IsoPlane::Left, "an unknown code");
}

#[test]
fn values_it_cannot_keep_are_refused_and_nothing_changes() {
    let mut doc = Document::new();
    let base = GridSnap::default();
    let refused = [
        GridSnap {
            snap_spacing: (0.0, 1.0),
            ..base
        },
        GridSnap {
            snap_spacing: (1.0, -1.0),
            ..base
        },
        GridSnap {
            grid_spacing: (-0.5, 1.0),
            ..base
        },
        GridSnap {
            grid_spacing: (1.0, -0.5),
            ..base
        },
        GridSnap {
            grid_spacing: (f64::NAN, 1.0),
            ..base
        },
        GridSnap {
            snap_base: (0.0, f64::INFINITY),
            ..base
        },
        GridSnap {
            snap_angle: f64::NAN,
            ..base
        },
        GridSnap {
            grid_major: 0,
            ..base
        },
        GridSnap {
            grid_major: MOST_GRID_MAJOR + 1,
            ..base
        },
    ];
    for settings in refused {
        assert!(doc.set_grid_snap(settings).is_err(), "{settings:?}");
        assert_eq!(doc.grid_snap(), base, "{settings:?}");
    }
    // A zero grid spacing takes the snap's, as AutoCAD's.
    let follows = GridSnap {
        grid_spacing: (0.0, 0.0),
        grid_major: MOST_GRID_MAJOR,
        ..base
    };
    doc.set_grid_snap(follows).unwrap();
    assert_eq!(doc.grid_snap(), follows);
}

#[test]
fn a_major_interval_autocad_would_not_take_is_read_within_its_range() {
    let mut doc = Document::new();
    for (held, read) in [(0, 1), (-3, 1), (500, MOST_GRID_MAJOR)] {
        doc.cad_mut().vports.get_mut(ACTIVE).unwrap().grid_major = held;
        assert_eq!(doc.grid_snap().grid_major, read, "{held}");
    }
}

#[test]
fn setting_the_grid_and_snap_records_no_change() {
    let mut doc = Document::new();
    doc.begin_change().unwrap();
    doc.set_grid_snap(changed()).unwrap();
    assert!(doc.commit_change().unwrap().summary().is_empty());
}

#[test]
fn the_limits_are_read_from_the_header() {
    let mut doc = Document::new();
    let header = &mut doc.cad_mut().header;
    header.model_space_limits_min = acadrust::types::Vector2::new(-1.0, 2.0);
    header.model_space_limits_max = acadrust::types::Vector2::new(12.0, 9.0);
    assert_eq!(doc.limits(), ((-1.0, 2.0), (12.0, 9.0)));
}
