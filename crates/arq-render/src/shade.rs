//! What the shaded visual styles draw (ADR 0057 D4, D5, D6): each
//! entity's faces and the lines of what has none, projected onto the
//! view's plane with a depth, the faces lit at their vertices; with edges
//! (Shaded with Edges), the faced entities' own lines too, their edges and
//! isolines as the wireframe draws them, over their faces; hidden
//! (Hidden), the faces in the background's color, unlit, and the curved
//! faces' silhouettes drawn too: where a face turns away from the viewer.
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
use std::sync::{Arc, OnceLock};

use arq_core::{Color, EntityId, FaceItem, Lineweight, SpaceItem, Transparency};
use arq_geometry::{Bounds2, Point2, Point3};

use crate::parts::{each_part, parts_for};
use crate::pens::Pens;
use crate::scene::Entry;
use crate::{View, VisualStyle};

/// The share of the depth's range, from 0 nearest, the scene's own depths
/// take: the rest is headroom for [`FACE_SLOPE_BIAS`], so no face is ever
/// pushed past the far end, where a GPU clamps it onto its cleared depth
/// and drops it while the CPU draws it (X-Ray, ADR 0057 delivery 4).
pub(crate) const DEPTH_SPAN: f64 = 0.5;
/// The most a face is pushed back by its slope: under the headroom.
pub(crate) const MAX_SLOPE_BIAS: f32 = 0.49;
/// How far behind the faces a line may lie and still be drawn, in the
/// depth's range: a line on a face is drawn over it, on the CPU and the
/// GPU alike. A ten-thousandth of the scene's depth.
pub(crate) const LINE_DEPTH_BIAS: f32 = 1e-4;
/// [`LINE_DEPTH_BIAS`] as the GPU's shader writes it.
pub(crate) const LINE_DEPTH_BIAS_TEXT: &str = "0.0001";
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
    /// A silhouette's side away from its surface, a unit direction across
    /// the view: the renderers draw it that far out of the outline it
    /// follows ([`silhouette_shift`]), where its own faces, seen edge-on
    /// there, cannot hide it whatever way a rasterizer rounds.
    pub(crate) outward: Option<(f64, f64)>,
    /// Its entity's layer, said only of what is seen to be plotted.
    pub(crate) layer: Option<Arc<str>>,
}

/// How many pixels a silhouette `px` pixels wide is drawn out of the
/// outline: its whole width outside it, and half a pixel more.
pub(crate) fn silhouette_shift(px: u32) -> f64 {
    f64::from(px) / 2.0 + 0.5
}

/// What a shaded scene draws from its view: faces, then lines over them
/// where nothing nearer hides them.
#[derive(Clone, Debug, Default)]
pub(crate) struct Shade {
    pub(crate) faces: Vec<FaceRun>,
    pub(crate) lines: Vec<LineRun>,
    /// The faces drawn in the background's color, unlit and opaque
    /// (Hidden): the renderers, who know the background, color them.
    pub(crate) hidden: bool,
}

/// Two triangles of a mesh that share a smooth edge: the edge's ends, by
/// index into the mesh's points, and the two triangles.
pub(crate) type Adjacent = [u32; 4];

/// The smooth edges of `faces` (`adjacent`, by [`adjacency`]) between a
/// triangle that faces `toward` and one that does not: its silhouettes
/// from there.
pub(crate) fn silhouette_edges(
    faces: &arq_core::Faces,
    adjacent: &[Adjacent],
    toward: [f64; 3],
) -> Vec<Adjacent> {
    let facing: Vec<bool> = faces
        .triangles
        .iter()
        .map(|t| faces_toward(faces, t, toward))
        .collect();
    adjacent
        .iter()
        .copied()
        .filter(|&[_, _, s, t]| facing[s as usize] != facing[t as usize])
        .collect()
}

/// Whether `triangle` of `faces` faces `toward`. It faces as its own
/// plane does, turned to the side its corners' normals point to (a smooth
/// surface's, whichever side that is): so the two halves of a flat quad
/// always face alike. A triangle of no area (its corners in a line, as a
/// mesh makes at a pole) has no plane to face with: its corners' normals
/// say.
pub(crate) fn faces_toward(faces: &arq_core::Faces, triangle: &[u32; 3], toward: [f64; 3]) -> bool {
    let n = triangle.map(|i| faces.normals[i as usize]);
    let sum = [
        n[0].x() + n[1].x() + n[2].x(),
        n[0].y() + n[1].y() + n[2].y(),
        n[0].z() + n[1].z() + n[2].z(),
    ];
    let [p, q, r] = triangle.map(|i| faces.points[i as usize]);
    let (u, v) = (
        [q.x() - p.x(), q.y() - p.y(), q.z() - p.z()],
        [r.x() - p.x(), r.y() - p.y(), r.z() - p.z()],
    );
    let plane = [
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    ];
    // Its sine squared: a true triangle's is far over 1e-6; a line's is
    // round-off, which differs from one system's sine and cosine to
    // another's.
    let (area, sides) = (dot(plane, plane), dot(u, u) * dot(v, v));
    if area <= 1e-12 * sides {
        return dot(sum, toward) > 0.0;
    }
    dot(plane, sum).signum() * dot(plane, toward) > 0.0
}

/// A silhouette found: its edge's ends, the third corners of the two
/// triangles that meet there (inside the outline), and whose face it is.
struct Silhouette<'a> {
    ends: [Point3; 2],
    inside: [Option<Point3>; 2],
    item: &'a FaceItem,
    entry: &'a Entry,
}

/// Two unit normals closer than this, in their dot product (about 0.8°),
/// are one surface's at a point: the edge between them is smooth.
const SMOOTH: f64 = 0.9999;

/// An entity's faces, and which of its lines they stand for.
#[derive(Clone, Debug, Default)]
pub(crate) struct EntityFaces {
    /// For each of the entity's lines in space, whether it is the edge of
    /// something with faces: not drawn in Shaded, drawn over its faces in
    /// Shaded with Edges and Hidden.
    pub(crate) faced: Vec<bool>,
    pub(crate) faces: Vec<FaceItem>,
    /// For each of `faces`, its triangles that share an edge: worked out
    /// the first time its silhouettes are asked for (Hidden), then kept
    /// for every view.
    adjacency: Vec<OnceLock<Arc<[Adjacent]>>>,
}

impl EntityFaces {
    pub(crate) fn new(faced: Vec<bool>, faces: Vec<FaceItem>) -> Self {
        let adjacency = faces.iter().map(|_| OnceLock::new()).collect();
        EntityFaces {
            faced,
            faces,
            adjacency,
        }
    }

    /// The triangles of `faces[i]` that share an edge.
    pub(crate) fn adjacent(&self, i: usize) -> Arc<[Adjacent]> {
        match self.adjacency.get(i) {
            Some(kept) => kept.get_or_init(|| adjacency(&self.faces[i].faces)).clone(),
            None => adjacency(&self.faces[i].faces),
        }
    }
}

/// The triangles of `faces` that share a smooth edge, which a silhouette
/// may cross. Two triangles share one when their ends lie at the same
/// points, welded ([`welded`]) whether or not by the same index: a mesh
/// repeats a point along its seams, and works the copies out apart, a few
/// last bits off, which bits differing with each system's sine and cosine.
/// A triangle two of whose corners weld into one has no area (a mesh
/// stitches its seams with them) and shares nothing: the triangles beside
/// it meet across it. An edge is smooth when both carry the same normal
/// at its ends, either way round: a crease, such as a box's edge, is the
/// edge of two faces, drawn as one already.
pub(crate) fn adjacency(faces: &arq_core::Faces) -> Arc<[Adjacent]> {
    let welded = welded(&faces.points);
    let key = |i: u32| welded[i as usize];
    let alike = |i: u32, j: u32| {
        let (m, n) = (faces.normals[i as usize], faces.normals[j as usize]);
        (m.x() * n.x() + m.y() * n.y() + m.z() * n.z()).abs() > SMOOTH
    };
    // Each edge seen once so far, by its ends' welded points: its triangle
    // and its ends by index.
    let mut open: HashMap<(u32, u32), (u32, u32, u32)> = HashMap::new();
    let mut found = Vec::new();
    for (t, triangle) in faces.triangles.iter().enumerate() {
        let t = t as u32;
        let [p, q, r] = triangle.map(key);
        if p == q || q == r || r == p {
            continue;
        }
        for k in 0..3 {
            let (a, b) = (triangle[k], triangle[(k + 1) % 3]);
            let (ka, kb) = (key(a), key(b));
            let edge = (ka.min(kb), ka.max(kb));
            match open.remove(&edge) {
                Some((other, from, to)) => {
                    // The same two points: `from` and `to` are `a` and `b`
                    // either way round.
                    let (same_a, same_b) = if key(from) == ka {
                        (from, to)
                    } else {
                        (to, from)
                    };
                    if alike(same_a, a) && alike(same_b, b) {
                        found.push([from, to, other, t]);
                    }
                }
                None => {
                    open.insert(edge, (t, a, b));
                }
            }
        }
    }
    found.into()
}

/// Two points of a mesh closer than this share of its size, along every
/// axis, are one: far over the round-off between two copies of a point,
/// far under any edge of the mesh.
const WELD: f64 = 1e-9;

/// For each of `points`, the first of them that lies within [`WELD`] of
/// it: itself, or the copy it is of.
fn welded(points: &[Point3]) -> Vec<u32> {
    let coords = |p: &Point3| [p.x(), p.y(), p.z()];
    let (mut low, mut high) = ([f64::INFINITY; 3], [f64::NEG_INFINITY; 3]);
    for p in points {
        for (k, c) in coords(p).into_iter().enumerate() {
            low[k] = low[k].min(c);
            high[k] = high[k].max(c);
        }
    }
    let size = (0..3).map(|k| high[k] - low[k]).fold(0.0, f64::max);
    let near = size * WELD;
    // Cells far wider than `near`: a copy lies in its point's cell, or in
    // the one beside it when that point lies within `near` of its side.
    let cell = near * 1024.0;
    if !(cell > 0.0 && cell.is_finite()) {
        return (0..points.len() as u32).collect();
    }
    let mut cells: HashMap<[i64; 3], Vec<u32>> = HashMap::with_capacity(points.len());
    let mut first = Vec::with_capacity(points.len());
    for (i, p) in points.iter().enumerate() {
        let c = coords(p);
        let place = |k: usize| (c[k] - low[k]) / cell;
        let at = [0, 1, 2].map(|k| place(k).floor() as i64);
        let beside = |k: usize| {
            let within = (place(k) - at[k] as f64) * cell;
            let below = if within < near { -1 } else { 0 };
            let above = if cell - within < near { 1 } else { 0 };
            below..=above
        };
        let close = |j: u32| {
            let o = coords(&points[j as usize]);
            (0..3).all(|k| (o[k] - c[k]).abs() <= near)
        };
        let copy = beside(0).find_map(|dx| {
            beside(1).find_map(|dy| {
                beside(2).find_map(|dz| {
                    cells
                        .get(&[at[0] + dx, at[1] + dy, at[2] + dz])?
                        .iter()
                        .copied()
                        .find(|&j| close(j))
                })
            })
        });
        first.push(copy.unwrap_or_else(|| {
            cells.entry(at).or_default().push(i as u32);
            i as u32
        }));
    }
    first
}

/// A line drawn shaded: the item, its points (a conic's worked out) and
/// its entity.
type LineItem<'a> = (&'a SpaceItem, std::borrow::Cow<'a, [Point3]>, &'a Entry);

/// Every entity's faces, by its id.
pub(crate) type FaceDrawings = HashMap<EntityId, Arc<EntityFaces>>;

impl Shade {
    /// What `entries` show from `view`, their lines in space in `space`
    /// and their faces in `faces`, as the visual style draws them (ADR 0057
    /// D6), in the colors and widths of a plot style table, if any.
    pub(crate) fn new(
        entries: &[Entry],
        space: &HashMap<EntityId, Arc<[SpaceItem]>>,
        faces: &FaceDrawings,
        view: View,
        look: (VisualStyle, Option<&Pens>),
    ) -> Shade {
        Shade::in_parts(entries, space, faces, view, look, parts_for)
    }

    /// [`Shade::new`], split into as many parts as `parts` says for its
    /// work, in vertices.
    pub(crate) fn in_parts(
        entries: &[Entry],
        space: &HashMap<EntityId, Arc<[SpaceItem]>>,
        faces: &FaceDrawings,
        view: View,
        (style, pens): (VisualStyle, Option<&Pens>),
        parts: impl Fn(usize) -> usize,
    ) -> Shade {
        let (edges, hidden, xray) = (style.edges(), style.hidden(), style.xray());
        // X-Ray: faces at least this see-through, or as their object.
        let xray_floor = Transparency::from_percent(crate::visual_style::XRAY_TRANSPARENCY);
        // The color of a face or a line, and how wide its lines are.
        let plotted = |color| pens.map_or(color, |pens| pens.color(color));
        let width = |color, entry: &Entry| {
            let own = entry.style.unplotted.unwrap_or(entry.style.lineweight);
            pens.and_then(|pens| pens.width(color)).unwrap_or(own)
        };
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
        // Hidden: each mesh, for its silhouettes; its triangles that share
        // a smooth edge are found, the first time, across the cores below.
        let mut turning: Vec<(&FaceItem, &Entry, &EntityFaces, usize)> = Vec::new();
        for entry in entries {
            let own = faces.get(&entry.id);
            for (i, item) in own.iter().flat_map(|f| f.faces.iter().enumerate()) {
                face_items.push((item, entry));
                if hidden && let Some(own) = own {
                    turning.push((item, entry, own, i));
                }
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
        // A silhouette is where a curved face turns away: an edge between a
        // triangle that faces the viewer and one that does not, each
        // facing as `faces_toward` says, so the turn falls on the mesh's
        // edges along the surface, not across a quad's diagonal. Planar
        // faces have none: the edges between two faces are not smooth, and
        // are drawn already.
        let turning_work =
            |(item, _, _, _): &(&FaceItem, &Entry, &EntityFaces, usize)| item.faces.triangles.len();
        let turning_parts = parts(turning.iter().map(turning_work).sum());
        let silhouettes = each_part(&turning, turning_parts, turning_work, |part| {
            let mut found: Vec<Silhouette> = Vec::new();
            for &(item, entry, own, i) in part {
                let adjacent = own.adjacent(i);
                let f = &item.faces;
                for [a, b, s, t] in silhouette_edges(f, &adjacent, toward) {
                    // Both triangles fold to one side of their edge: their
                    // third corners, the farthest from it, lie inside the
                    // outline.
                    let (pa, pb) = (f.points[a as usize], f.points[b as usize]);
                    let edge = [pb.x() - pa.x(), pb.y() - pa.y(), pb.z() - pa.z()];
                    let off = |q: &Point3| {
                        let w = [q.x() - pa.x(), q.y() - pa.y(), q.z() - pa.z()];
                        let c = [
                            w[1] * edge[2] - w[2] * edge[1],
                            w[2] * edge[0] - w[0] * edge[2],
                            w[0] * edge[1] - w[1] * edge[0],
                        ];
                        dot(c, c)
                    };
                    let third = |k: u32| {
                        f.triangles[k as usize]
                            .map(|i| f.points[i as usize])
                            .into_iter()
                            .max_by(|m, n| off(m).total_cmp(&off(n)))
                    };
                    found.push(Silhouette {
                        ends: [pa, pb],
                        inside: [third(s), third(t)],
                        item,
                        entry,
                    });
                }
            }
            found
        })
        .into_iter()
        .flatten()
        .collect::<Vec<_>>();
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
                ((near - along(p)) * scale).clamp(0.0, 1.0) as f32 * DEPTH_SPAN as f32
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
                        // Hidden, unlit: the background's own color.
                        light: if hidden {
                            1.0
                        } else {
                            AMBIENT + DIFFUSE * facing
                        },
                    }
                })
                .collect();
            FaceRun {
                color: plotted(item.color),
                transparency: if hidden {
                    Transparency::OPAQUE
                } else if xray && entry.style.transparency.percent() < xray_floor.percent() {
                    if entry.style.transparency.is_dimmed() {
                        xray_floor.dimmed()
                    } else {
                        xray_floor
                    }
                } else {
                    entry.style.transparency
                },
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
                color: plotted(item.color),
                transparency: entry.style.transparency,
                lineweight: width(item.color, entry),
                points,
                bounds: bounds.bounds(),
                outward: None,
                layer: entry.style.layer.clone(),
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
        let mut lines: Vec<LineRun> = each_part(&line_items, line_parts, line_work, |part| {
            part.iter().map(line_run).collect::<Vec<_>>()
        })
        // Moved, not cloned as `concat` would: a run's vertices are
        // written once.
        .into_iter()
        .flatten()
        .collect();
        // Each silhouette's segment, in its face's color, as its entity's
        // lines are drawn.
        let mut middles: HashMap<*const FaceItem, Option<(f64, f64)>> = HashMap::new();
        lines.extend(silhouettes.into_iter().map(|found| {
            let Silhouette {
                ends,
                inside,
                item,
                entry,
            } = found;
            let (a, b) = (across(&ends[0]), across(&ends[1]));
            let (dx, dy) = (b.0 - a.0, b.1 - a.1);
            let length = dx.hypot(dy);
            // Across the edge, away from the corner that lies farther in;
            // where both lie on its line (at a pole), away from the middle
            // of its mesh, worked out then and kept.
            let side_of = |q: (f64, f64)| (q.0 - a.0) * -dy + (q.1 - a.1) * dx;
            let outward = inside
                .iter()
                .flatten()
                .map(|q| side_of(across(q)))
                .max_by(|m, n| m.abs().total_cmp(&n.abs()))
                .filter(|side| *side != 0.0)
                .or_else(|| {
                    let middle = *middles.entry(std::ptr::from_ref(item)).or_insert_with(|| {
                        let mut reach = Reach::default();
                        for p in &item.faces.points {
                            reach.add(across(p));
                        }
                        reach.middle()
                    });
                    middle.map(side_of).filter(|side| *side != 0.0)
                })
                .filter(|_| length > 0.0)
                .map(|side| {
                    let away = -side.signum() / length;
                    (-dy * away, dx * away)
                });
            let mut bounds = Reach::default();
            let points = ends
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
                color: plotted(item.color),
                transparency: entry.style.transparency,
                lineweight: width(item.color, entry),
                points,
                bounds: bounds.bounds(),
                outward,
                layer: entry.style.layer.clone(),
            }
        }));
        Shade {
            faces,
            lines,
            hidden,
        }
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

    /// The middle of the box, if a point was added.
    fn middle(&self) -> Option<(f64, f64)> {
        (self.min.0 <= self.max.0).then(|| {
            (
                (self.min.0 + self.max.0) / 2.0,
                (self.min.1 + self.max.1) / 2.0,
            )
        })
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
