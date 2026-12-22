//! What the shaded visual styles draw (ADR 0057 D4, D5, D6): each
//! entity's faces and the lines of what has none, projected onto the
//! view's plane with a depth, the faces lit at their vertices; with edges
//! (Shaded with Edges), the faced entities' own lines too, their edges and
//! isolines as the wireframe draws them, over their faces.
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
use crate::parts::{each_part, parts_for};
use crate::scene::Entry;

/// How far behind the faces a line may lie and still be drawn, in the
/// depth's range: a line on a face is drawn over it, on the CPU and the
/// GPU alike.
pub(crate) const LINE_DEPTH_BIAS: f32 = 2e-4;
/// [`LINE_DEPTH_BIAS`] as the GPU's shader writes it.
pub(crate) const LINE_DEPTH_BIAS_TEXT: &str = "0.0002";
/// How far back an opaque face is pushed for each unit its depth runs
/// across a pixel, as `glPolygonOffset`'s factor: a face seen at a grazing
/// angle changes depth fast from pixel to pixel, and the edges and
/// isolines lying on it (Shaded with Edges, ADR 0057 D6), drawn half a
/// pixel either side of their exact place, would fall behind it and break
/// up. The GPU's depth bias (`slope_scale`) and the CPU's raster alike.
pub(crate) const FACE_SLOPE_BIAS: f32 = 1.0;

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
    /// something with faces: not drawn in Shaded, drawn over its faces in
    /// Shaded with Edges.
    pub(crate) faced: Vec<bool>,
    pub(crate) faces: Vec<FaceItem>,
}

/// A line drawn shaded: the item, its points (a conic's worked out) and
/// its entity.
type LineItem<'a> = (&'a SpaceItem, std::borrow::Cow<'a, [Point3]>, &'a Entry);

/// Every entity's faces, by its id.
pub(crate) type FaceDrawings = HashMap<EntityId, Arc<EntityFaces>>;

impl Shade {
    /// What `entries` show from `view`, their lines in space in `space`
    /// and their faces in `faces`; with `edges`, the faced entities' lines
    /// too (ADR 0057 D6).
    pub(crate) fn new(
        entries: &[Entry],
        space: &HashMap<EntityId, Arc<[SpaceItem]>>,
        faces: &FaceDrawings,
        view: View,
        edges: bool,
    ) -> Shade {
        Shade::in_parts(entries, space, faces, view, edges, parts_for)
    }

    /// [`Shade::new`], split into as many parts as `parts` says for its
    /// work, in vertices.
    pub(crate) fn in_parts(
        entries: &[Entry],
        space: &HashMap<EntityId, Arc<[SpaceItem]>>,
        faces: &FaceDrawings,
        view: View,
        edges: bool,
        parts: impl Fn(usize) -> usize,
    ) -> Shade {
        let (right, up) = view.axes();
        let toward = unit(view.direction());
        let light = unit([
            toward[0] + 0.5 * (up[0] - right[0]),
            toward[1] + 0.5 * (up[1] - right[1]),
            toward[2] + 0.5 * (up[2] - right[2]),
        ]);
        let along = |p: &Point3| dot([p.x(), p.y(), p.z()], toward);
        let across = |p: &Point3| {
            let q = [p.x(), p.y(), p.z()];
            (dot(q, right), dot(q, up))
        };
        // What is drawn: each entity's faces, then the lines of what has
        // none; with edges, every line.
        let mut face_items: Vec<(&FaceItem, &Entry)> = Vec::new();
        let mut line_items: Vec<LineItem> = Vec::new();
        for entry in entries {
            let own = faces.get(&entry.id);
            for item in own.iter().flat_map(|f| &f.faces) {
                face_items.push((item, entry));
            }
            let Some(lines) = space.get(&entry.id) else {
                continue;
            };
            let faced = if edges {
                &[][..]
            } else {
                own.map_or(&[][..], |f| f.faced.as_slice())
            };
            for (i, item) in lines.iter().enumerate() {
                if !item.text_box && !faced.get(i).copied().unwrap_or(false) {
                    // A conic's points are worked out: once, for both passes.
                    line_items.push((item, item.points(), entry));
                }
            }
        }
        // A turn of a shaded orbit works all this out again: split across
        // the cores when there is enough of it.
        let face_work = |(item, _): &(&FaceItem, &Entry)| item.faces.points.len();
        let line_work = |(_, points, _): &LineItem| points.len();
        let face_parts = parts(face_items.iter().map(face_work).sum());
        let line_parts = parts(line_items.iter().map(line_work).sum());
        // The scene's range along the line of sight, toward the viewer, in
        // f64: a pass that only reads, so each vertex is then written once,
        // its depth known.
        let range_of = |points: &mut dyn Iterator<Item = &Point3>| {
            let (mut near, mut far) = (f64::NEG_INFINITY, f64::INFINITY);
            // Plain comparisons, a vertex at a time: `f64::max` minds NaN,
            // and a point is never one.
            for p in points {
                let d = along(p);
                if d > near {
                    near = d;
                }
                if d < far {
                    far = d;
                }
            }
            (near, far)
        };
        let ranges = each_part(&face_items, face_parts, face_work, |part| {
            range_of(&mut part.iter().flat_map(|(item, _)| &item.faces.points))
        })
        .into_iter()
        .chain(each_part(&line_items, line_parts, line_work, |part| {
            range_of(&mut part.iter().flat_map(|(_, points, _)| points.iter()))
        }));
        let (mut near, mut far) = (f64::NEG_INFINITY, f64::INFINITY);
        for (n, f) in ranges {
            if n > near {
                near = n;
            }
            if f < far {
                far = f;
            }
        }
        let range = near - far;
        // A multiplication a vertex, not a division.
        let scale = if range > 0.0 && range.is_finite() {
            1.0 / range
        } else {
            0.0
        };
        let depth = |p: &Point3| {
            if scale > 0.0 {
                ((near - along(p)) * scale).clamp(0.0, 1.0) as f32
            } else {
                0.0
            }
        };
        let face_run = |&(item, entry): &(&FaceItem, &Entry)| {
            let f = &item.faces;
            let mut bounds = Reach::default();
            let vertices = f
                .points
                .iter()
                .zip(&f.normals)
                .map(|(p, n)| {
                    let at = across(p);
                    bounds.add(at);
                    let facing = dot([n.x(), n.y(), n.z()], light).abs() as f32;
                    Vertex {
                        at,
                        depth: depth(p),
                        light: AMBIENT + DIFFUSE * facing,
                    }
                })
                .collect();
            FaceRun {
                color: item.color,
                transparency: entry.style.transparency,
                vertices,
                faces: Arc::clone(&item.faces),
                bounds: bounds.bounds(),
            }
        };
        let line_run = |(item, points, entry): &LineItem| {
            let mut bounds = Reach::default();
            let points = points
                .iter()
                .map(|p| {
                    let at = across(p);
                    bounds.add(at);
                    Vertex {
                        at,
                        depth: depth(p),
                        light: 1.0,
                    }
                })
                .collect();
            LineRun {
                color: item.color,
                transparency: entry.style.transparency,
                lineweight: entry.style.lineweight,
                points,
                bounds: bounds.bounds(),
            }
        };
        let faces = each_part(&face_items, face_parts, face_work, |part| {
            part.iter().map(face_run).collect::<Vec<_>>()
        })
        // Moved, not cloned as `concat` would: a run's vertices are
        // written once.
        .into_iter()
        .flatten()
        .collect();
        let lines = each_part(&line_items, line_parts, line_work, |part| {
            part.iter().map(line_run).collect::<Vec<_>>()
        })
        // Moved, not cloned as `concat` would: a run's vertices are
        // written once.
        .into_iter()
        .flatten()
        .collect();
        Shade { faces, lines }
    }
}

/// The box of the finite points added to it, kept as plain numbers until
/// asked for: as [`Bounds2`] of each point and their union, a vertex at a
/// time, it cost a shaded orbit's turn more than the vertex itself.
struct Reach {
    min: (f64, f64),
    max: (f64, f64),
}

impl Default for Reach {
    fn default() -> Self {
        Reach {
            min: (f64::INFINITY, f64::INFINITY),
            max: (f64::NEG_INFINITY, f64::NEG_INFINITY),
        }
    }
}

impl Reach {
    fn add(&mut self, (x, y): (f64, f64)) {
        if !(x.is_finite() && y.is_finite()) {
            return;
        }
        // Plain comparisons: `f64::min` minds NaN, a branch each.
        if x < self.min.0 {
            self.min.0 = x;
        }
        if x > self.max.0 {
            self.max.0 = x;
        }
        if y < self.min.1 {
            self.min.1 = y;
        }
        if y > self.max.1 {
            self.max.1 = y;
        }
    }

    fn bounds(&self) -> Option<Bounds2> {
        let min = Point2::new(self.min.0, self.min.1).ok()?;
        let max = Point2::new(self.max.0, self.max.1).ok()?;
        Some(Bounds2::new(min, max))
    }
}

/// `rgb` lit by `light`, rounded: the color a shaded vertex has, on the
/// CPU and on the GPU alike.
pub(crate) fn lit(rgb: [u8; 3], light: f32) -> [f32; 3] {
    rgb.map(|c| f32::from(c) * light.clamp(0.0, 1.0))
}

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn unit(v: [f64; 3]) -> [f64; 3] {
    let length = dot(v, v).sqrt();
    [v[0] / length, v[1] / length, v[2] / length]
}
