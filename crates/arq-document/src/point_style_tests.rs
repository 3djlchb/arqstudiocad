//! Tests of points and the point style (a submodule of `point_style`).

use super::*;
use crate::drawing::Shape;

fn p3(x: f64, y: f64, z: f64) -> Point3 {
    Point3::new(x, y, z).unwrap()
}

/// The markers the drawing has for entity `id`.
fn markers(doc: &Document, id: EntityId) -> Vec<Marker> {
    doc.drawing(id)
        .unwrap_or_default()
        .into_iter()
        .filter_map(|item| match item.shape {
            Shape::Marker(m) => Some(m),
            _ => None,
        })
        .collect()
}

#[test]
fn autocad_s_figures_are_the_only_modes() {
    let valid: Vec<i16> = (-5..=130).filter(|&m| valid_mode(m)).collect();
    let expected: Vec<i16> = [0, 32, 64, 96]
        .iter()
        .flat_map(|&ring| (0..=4).map(move |base| ring + base))
        .collect();
    assert_eq!(valid, expected);
}

#[test]
fn each_figure_is_autocad_s() {
    let dot = figure(0);
    assert_eq!(dot.strokes, [([0.0, 0.0], [0.0, 0.0])]);
    assert!(figure(1).strokes.is_empty());
    assert_eq!(figure(2).strokes.len(), 2, "a cross");
    assert_eq!(
        figure(3).strokes,
        [([-1.0, -1.0], [1.0, 1.0]), ([-1.0, 1.0], [1.0, -1.0])],
        "an X corner to corner"
    );
    assert_eq!(
        figure(4).strokes,
        [([0.0, 0.0], [0.0, 1.0])],
        "a tick up, half the size"
    );
    let ringed = figure(33);
    assert!(ringed.circle && !ringed.square && ringed.strokes.is_empty());
    let boxed = figure(66);
    assert!(boxed.square && !boxed.circle);
    assert_eq!(
        boxed.strokes.len(),
        2 + 4,
        "the cross and the square's sides"
    );
    let both = figure(99);
    assert!(both.circle && both.square);
}

#[test]
fn pdsize_s_sign_says_by_what_a_point_is_sized() {
    assert_eq!(marker_size(2.5), MarkerSize::Units(2.5));
    assert_eq!(marker_size(0.0), MarkerSize::View(0.05), "5 % of the view");
    assert_eq!(marker_size(-10.0), MarkerSize::View(0.1));
}

#[test]
fn a_point_is_drawn_on_the_current_layer_with_the_drawing_s_style() {
    let mut doc = Document::new();
    let id = doc.add_point(p3(3.0, 4.0, 2.0)).unwrap();
    assert_eq!(doc.entity(id).unwrap().kind(), "POINT");
    let Some(EntityType::Point(point)) = doc.cad().get_entity(acadrust::Handle::new(id)) else {
        panic!("a POINT");
    };
    assert_eq!(
        point.location,
        Vector3::new(3.0, 4.0, 2.0),
        "at its elevation"
    );
    assert_eq!(point.common.layer, doc.current_layer_uncounted().name());
    let at = Point2::new(3.0, 4.0).unwrap();
    assert_eq!(
        markers(&doc, id),
        [Marker {
            at,
            mode: 0,
            size: MarkerSize::View(0.05)
        }],
        "a new drawing: a dot, 5 % of the view"
    );
    doc.set_point_style(35, 1.5).unwrap();
    assert_eq!(doc.point_style(), (35, 1.5));
    assert_eq!(
        markers(&doc, id),
        [Marker {
            at,
            mode: 35,
            size: MarkerSize::Units(1.5)
        }],
        "drawn again with the new style"
    );
}

#[test]
fn a_mode_autocad_lacks_or_a_size_that_is_no_number_changes_nothing() {
    let mut doc = Document::new();
    doc.set_point_style(3, 2.0).unwrap();
    for (mode, size) in [
        (5, 1.0),
        (31, 1.0),
        (128, 1.0),
        (-1, 1.0),
        (3, f64::NAN),
        (3, f64::INFINITY),
    ] {
        assert!(doc.set_point_style(mode, size).is_err(), "{mode} {size}");
    }
    assert_eq!(doc.point_style(), (3, 2.0));
}

#[test]
fn a_header_s_unknown_mode_reads_as_a_dot() {
    let mut doc = Document::new();
    doc.cad_mut().header.point_display_mode = 7;
    doc.cad_mut().header.point_display_size = f64::NAN;
    assert_eq!(doc.point_style(), (0, 0.0));
}

#[test]
fn the_style_and_the_points_are_kept_in_dwg_and_dxf() {
    use acadrust::types::DxfVersion;
    let dir = tempfile::tempdir().unwrap();
    for version in [DxfVersion::AC1015, DxfVersion::AC1032] {
        let mut doc = Document::new();
        doc.cad_mut().version = version;
        doc.add_point(p3(1.0, -2.0, 0.5)).unwrap();
        doc.set_point_style(98, -7.5).unwrap();
        for ext in ["dwg", "dxf"] {
            let path = dir.path().join(format!("puntos-{version:?}.{ext}"));
            doc.save(&path)
                .unwrap_or_else(|e| panic!("{version:?} {ext}: {e}"));
            let back = Document::open(&path).unwrap();
            assert_eq!(back.point_style(), (98, -7.5), "{version:?} {ext}");
            let points: Vec<_> = back
                .entities()
                .into_iter()
                .filter(|e| e.kind() == "POINT")
                .collect();
            assert_eq!(points.len(), 1, "{version:?} {ext}");
            assert_eq!(
                markers(&back, points[0].id()),
                [Marker {
                    at: Point2::new(1.0, -2.0).unwrap(),
                    mode: 98,
                    size: MarkerSize::View(0.075)
                }]
            );
        }
    }
}
