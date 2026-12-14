//! What the shaded visual styles draw (ADR 0057 D4, D5): each entity's
//! faces and the lines of what has none, projected onto the view's plane
//! with a depth, the faces lit at their vertices.
//!
//! The depth runs from 0, nearest the viewer, to 1, farthest, across the
//! scene's own range along the line of sight: worked out in `f64` from the
//! model's coordinates, so survey coordinates keep their precision (ADR
//! 0013 D5.3) before it becomes an `f32`.
//!
//! The light is AutoCAD's default: one following the viewpoint, from the
//! viewer's upper left, and an ambient term, so no face is black. A face is
//! lit from the side seen, so a surface or an open mesh has two lit sides.
//! The light is worked out here, once a vertex, for both renderers: the
//! same formula, the same colors (ADR 0057 D5, as amended on 2026-12-14),
//! each interpolating them across its triangles (Gouraud).

use std::collections::HashMap;
use std::sync::Arc;

use arq_core::{Color, EntityId, FaceItem, Lineweight, SpaceItem, Transparency};
use arq_geometry::{Bounds2, Point2, Point3};

use crate::View;
use crate::scene::Entry;

/// How far behind the faces a line may lie and still be drawn, in the
/// depth's range: a line on a face is drawn over it, on the CPU and the
/// GPU alike.
pub(crate) const LINE_DEPTH_BIAS: f32 = 2e-4;
/// [`LINE_DEPTH_BIAS`] as the GPU's shader writes it.
pub(crate) const LINE_DEPTH_BIAS_TEXT: &str = "0.0002";

/// The share of a face's color it shows unlit.
pub(crate) const AMBIENT: f32 = 0.3;
/// The share the light adds, facing it squarely.
pub(crate) const DIFFUSE: f32 = 0.7;

/// A point drawn shaded: where it falls on the view's plane, its depth and
/// how lit it is.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) struct Vertex {
    /// Across and up on the view's plane, as the scene's shapes.
    pub(crate) at: (f64, f64),
    /// From 0, nearest, to 1, farthest.
    pub(crate) depth: f32,
    /// From [`AMBIENT`] to 1; 1 for a line's points.
    pub(crate) light: f32,
}

/// One entity's faces of one color, seen from the view.
#[derive(Clone, Debug)]
pub(crate) struct FaceRun {
    pub(crate) color: Color,
    pub(crate) transparency: Transparency,
    pub(crate) vertices: Vec<Vertex>,
    /// Indices into `vertices`, shared with the document's faces.
    pub(crate) faces: Arc<arq_core::Faces>,
    pub(crate) bounds: Option<Bounds2>,
}

/// One polyline of an entity without faces, seen from the view.
#[derive(Clone, Debug)]
pub(crate) struct LineRun {
    pub(crate) color: Color,
    pub(crate) transparency: Transparency,
    pub(crate) lineweight: Lineweight,
    pub(crate) points: Vec<Vertex>,
    pub(crate) bounds: Option<Bounds2>,
}

/// What a shaded scene draws from its view: faces, then lines over them
/// where nothing nearer hides them.
#[derive(Clone, Debug, Default)]
pub(crate) struct Shade {
    pub(crate) faces: Vec<FaceRun>,
    pub(crate) lines: Vec<LineRun>,
}

/// An entity's faces, and which of its lines they stand for.
#[derive(Clone, Debug, Default)]
pub(crate) struct EntityFaces {
    /// For each of the entity's lines in space, whether it is the edge of
    /// something with faces: not drawn in Shaded.
    pub(crate) faced: Vec<bool>,
    pub(crate) faces: Vec<FaceItem>,
}

/// Every entity's faces, by its id.
pub(crate) type FaceDrawings = HashMap<EntityId, Arc<EntityFaces>>;

impl Shade {
    /// What `entries` show from `view`, their lines in space in `space`
    /// and their faces in `faces`.
    pub(crate) fn new(
        entries: &[Entry],
        space: &HashMap<EntityId, Arc<[SpaceItem]>>,
        faces: &FaceDrawings,
        view: View,
    ) -> Shade {
        let (right, up) = view.axes();
        let toward = unit(view.direction());
        let light = unit([
            toward[0] + 0.5 * (up[0] - right[0]),
            toward[1] + 0.5 * (up[1] - right[1]),
            toward[2] + 0.5 * (up[2] - right[2]),
        ]);
        let place = |p: Point3| {
            let q = [p.x(), p.y(), p.z()];
            ((dot(q, right), dot(q, up)), dot(q, toward))
        };
        // Depths along the line of sight, toward the viewer, in f64 until
        // the scene's range is known.
        let mut near = f64::NEG_INFINITY;
        let mut far = f64::INFINITY;
        let mut reach = |d: f64| {
            near = near.max(d);
            far = far.min(d);
        };
        let mut face_runs = Vec::new();
        let mut line_runs = Vec::new();
        for entry in entries {
            let own = faces.get(&entry.id);
            for item in own.iter().flat_map(|f| &f.faces) {
                let f = &item.faces;
                let vertices: Vec<(Vertex, f64)> = f
                    .points
                    .iter()
                    .zip(&f.normals)
                    .map(|(&p, n)| {
                        let (at, d) = place(p);
                        reach(d);
                        let facing = dot([n.x(), n.y(), n.z()], light).abs() as f32;
                        let vertex = Vertex {
                            at,
                            depth: 0.0,
                            light: AMBIENT + DIFFUSE * facing,
                        };
                        (vertex, d)
                    })
                    .collect();
                face_runs.push((
                    FaceRun {
                        color: item.color,
                        transparency: entry.style.transparency,
                        vertices: Vec::new(),
                        faces: Arc::clone(&item.faces),
                        bounds: bounds_of(vertices.iter().map(|(v, _)| v.at)),
                    },
                    vertices,
                ));
            }
            let Some(lines) = space.get(&entry.id) else {
                continue;
            };
            let faced = own.map_or(&[][..], |f| f.faced.as_slice());
            for (i, item) in lines.iter().enumerate() {
                if item.text_box || faced.get(i).copied().unwrap_or(false) {
                    continue;
                }
                let points: Vec<(Vertex, f64)> = item
                    .points()
                    .iter()
                    .map(|&p| {
                        let (at, d) = place(p);
                        reach(d);
                        let vertex = Vertex {
                            at,
                            depth: 0.0,
                            light: 1.0,
                        };
                        (vertex, d)
                    })
                    .collect();
                line_runs.push((
                    LineRun {
                        color: item.color,
                        transparency: entry.style.transparency,
                        lineweight: entry.style.lineweight,
                        points: Vec::new(),
                        bounds: bounds_of(points.iter().map(|(v, _)| v.at)),
                    },
                    points,
                ));
            }
        }
        let range = near - far;
        let depth = |d: f64| {
            if range > 0.0 && range.is_finite() {
                ((near - d) / range).clamp(0.0, 1.0) as f32
            } else {
                0.0
            }
        };
        let settle = |points: Vec<(Vertex, f64)>| {
            points
                .into_iter()
                .map(|(v, d)| Vertex {
                    depth: depth(d),
                    ..v
                })
                .collect()
        };
        Shade {
            faces: face_runs
                .into_iter()
                .map(|(run, vertices)| FaceRun {
                    vertices: settle(vertices),
                    ..run
                })
                .collect(),
            lines: line_runs
                .into_iter()
                .map(|(run, points)| LineRun {
                    points: settle(points),
                    ..run
                })
                .collect(),
        }
    }
}

/// `rgb` lit by `light`, rounded: the color a shaded vertex has, on the
/// CPU and on the GPU alike.
pub(crate) fn lit(rgb: [u8; 3], light: f32) -> [f32; 3] {
    rgb.map(|c| f32::from(c) * light.clamp(0.0, 1.0))
}

fn bounds_of(points: impl Iterator<Item = (f64, f64)>) -> Option<Bounds2> {
    points
        .filter_map(|(x, y)| Point2::new(x, y).ok())
        .map(Bounds2::from_point)
        .reduce(Bounds2::union)
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn unit(v: [f64; 3]) -> [f64; 3] {
    let length = dot(v, v).sqrt();
    [v[0] / length, v[1] / length, v[2] / length]
}
