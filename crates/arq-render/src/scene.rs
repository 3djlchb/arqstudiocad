//! `Scene`: what to draw, derived from the document and kept up to date
//! from change sets (contract §8). Never the source of truth.
//!
//! A scene is seen from one view (ADR 0030). In plan it holds the plan
//! shapes; from any other direction, each entity's polylines in space
//! projected onto the view's plane as segments, so the camera and the
//! rasterizer draw every view alike.

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use arq_core::{
    CadChangeSet, Document, DrawItem, EntityId, Shape, SpaceItem, pick_among, select_among,
};
use arq_geometry::{Bounds2, Line, Point2};

use crate::View;
use crate::linetype::ComplexGlyph;

/// One entity's shapes and their box.
#[derive(Clone, Debug)]
pub(crate) struct Entry {
    pub(crate) id: EntityId,
    pub(crate) items: Vec<DrawItem>,
    pub(crate) bounds: Option<Bounds2>,
    pub(crate) linetype_name: String,
    pub(crate) linetype: Vec<f64>,
    pub(crate) linetype_scale: f64,
    pub(crate) complex_glyphs: Vec<Arc<ComplexGlyph>>,
}

/// The drawable content of a document, in drawing order.
#[derive(Clone, Debug, Default)]
pub struct Scene {
    entries: Vec<Entry>,
    index: HashMap<EntityId, usize>,
    glyphs: HashMap<(String, usize), Arc<ComplexGlyph>>,
    /// Every linetype of the drawing by its name in capitals: what a block's
    /// contents, each by its own linetype, are drawn with.
    patterns: HashMap<String, Vec<f64>>,
    /// The drawing's LTSCALE.
    global_scale: f64,
    view: View,
    revision: u64,
}

/// Revisions are unique across scenes, so a renderer that kept one scene's
/// geometry never takes another scene for it.
static REVISIONS: AtomicU64 = AtomicU64::new(1);

fn next_revision() -> u64 {
    REVISIONS.fetch_add(1, Ordering::Relaxed)
}

impl Scene {
    /// The scene of every model-space entity of `doc`, in plan.
    pub fn build(doc: &Document) -> Self {
        Self::build_in(doc, View::Top)
    }

    /// The scene of every model-space entity of `doc`, seen from `view`.
    pub fn build_in(doc: &Document, view: View) -> Self {
        let line_styles = linetype_styles(doc);
        let drawn = match view {
            View::Top => doc.drawing_all(),
            _ => doc
                .space_drawing_all()
                .into_iter()
                .map(|(id, items)| (id, projected(&items, view)))
                .collect(),
        };
        let mut scene = Self {
            entries: drawn
                .into_iter()
                .map(|(id, items)| {
                    let (name, pattern, scale) = line_styles
                        .get(&id)
                        .cloned()
                        .unwrap_or_else(|| ("CONTINUOUS".to_owned(), Vec::new(), 1.0));
                    entry(id, items, name, pattern, scale, Vec::new())
                })
                .collect(),
            index: HashMap::new(),
            glyphs: HashMap::new(),
            patterns: doc
                .linetype_definitions()
                .into_iter()
                .map(|definition| (definition.name.to_uppercase(), definition.pattern))
                .collect(),
            global_scale: doc.global_linetype_scale(),
            view,
            revision: next_revision(),
        };
        scene.reindex();
        scene
    }

    /// The pattern, its scale (the drawing's LTSCALE times the item's) and
    /// the shapes of a linetype an item carries: a block's contents.
    pub(crate) fn item_linetype(
        &self,
        style: &arq_core::LineStyle,
    ) -> (&[f64], f64, Vec<Arc<ComplexGlyph>>) {
        let pattern = self
            .patterns
            .get(&style.name.to_uppercase())
            .map_or(&[][..], Vec::as_slice);
        (
            pattern,
            pattern_scale(style.scale, self.global_scale),
            glyphs_for(&self.glyphs, &style.name),
        )
    }

    /// Pick only among an already selected broad phase, in caller order.
    pub fn pick_candidates(&self, ids: &[EntityId], at: Point2, aperture: f64) -> Option<EntityId> {
        pick_among(
            ids.iter().filter_map(|id| {
                self.index
                    .get(id)
                    .map(|&i| (*id, self.entries[i].items.as_slice()))
            }),
            at,
            aperture,
        )
    }

    /// The view it is seen from.
    pub fn view(&self) -> View {
        self.view
    }

    /// Changes whenever what the scene draws may have changed; never the
    /// same for two scenes. A renderer that keeps geometry checks it.
    pub fn revision(&self) -> u64 {
        self.revision
    }

    /// Supplies SHX shape vectors resolved by the application layer. The
    /// render scene keeps only copied geometry and never accesses font files.
    pub fn set_complex_glyphs(&mut self, glyphs: Vec<ComplexGlyph>) -> bool {
        let resolved: HashMap<_, _> = glyphs
            .into_iter()
            .map(|glyph| {
                (
                    (glyph.linetype.to_uppercase(), glyph.segment_index),
                    Arc::new(glyph),
                )
            })
            .collect();
        if self.glyphs == resolved {
            return false;
        }
        self.glyphs = resolved;
        for entry in &mut self.entries {
            entry.complex_glyphs = glyphs_for(&self.glyphs, &entry.linetype_name);
        }
        self.revision = next_revision();
        true
    }

    /// The copied SHX vectors supplied by the application, for rebuilding
    /// the scene in another view without resolving the files again.
    pub fn complex_glyphs(&self) -> Vec<ComplexGlyph> {
        self.glyphs
            .values()
            .map(|glyph| glyph.as_ref().clone())
            .collect()
    }

    /// A scene of loose shapes, not of a document's entities: a preview's.
    pub(crate) fn from_items(items: Vec<DrawItem>) -> Self {
        let mut scene = Self {
            entries: vec![entry_without_style(0, items)],
            index: HashMap::new(),
            glyphs: HashMap::new(),
            patterns: HashMap::new(),
            global_scale: 1.0,
            view: View::Top,
            revision: next_revision(),
        };
        scene.reindex();
        scene
    }

    /// Brings the scene up to date after `changes`. Entities are redrawn
    /// one by one; a layer or document change (colors, visibility) redraws
    /// everything. Returns whether anything changed.
    pub fn update(&mut self, doc: &Document, changes: &CadChangeSet) -> bool {
        if changes.is_empty() {
            return false;
        }
        self.revision = next_revision();
        let tables = !changes.layers_created().is_empty()
            || !changes.layers_modified().is_empty()
            || !changes.layers_deleted().is_empty()
            || changes.document_changed();
        if tables {
            let glyphs = self.glyphs.clone();
            *self = Self::build_in(doc, self.view);
            self.glyphs = glyphs;
            for entry in &mut self.entries {
                entry.complex_glyphs = glyphs_for(&self.glyphs, &entry.linetype_name);
            }
            return true;
        }
        if !changes.deleted().is_empty() {
            let gone: std::collections::HashSet<_> = changes.deleted().iter().collect();
            self.entries.retain(|e| !gone.contains(&e.id));
            self.reindex();
        }
        for &id in changes.modified() {
            let items = self.drawing(doc, id).unwrap_or_default();
            let entry = entry_for_document(doc, id, items, &self.glyphs);
            match self.index.get(&id) {
                Some(&i) => self.entries[i] = entry,
                None => self.push(entry),
            }
        }
        for &id in changes.created() {
            if let Some(items) = self.drawing(doc, id) {
                let entry = entry_for_document(doc, id, items, &self.glyphs);
                match self.index.get(&id) {
                    Some(&i) => self.entries[i] = entry,
                    None => self.push(entry),
                }
            }
        }
        true
    }

    /// The box around everything drawn; `None` when nothing is.
    pub fn bounds(&self) -> Option<Bounds2> {
        self.entries
            .iter()
            .filter_map(|e| e.bounds)
            .reduce(Bounds2::union)
    }

    /// How many shapes the scene holds.
    pub fn shape_count(&self) -> usize {
        self.entries.iter().map(|e| e.items.len()).sum()
    }

    /// The shapes of one entity, if it is in the scene.
    pub fn items(&self, id: EntityId) -> Option<&[DrawItem]> {
        self.index
            .get(&id)
            .map(|&i| self.entries[i].items.as_slice())
    }

    /// The entity drawn closest to `at`, within `aperture`, in the scene's
    /// coordinates (the plan's, or its view's plane), by the document's
    /// rules: picking in a view (ADR 0030).
    pub fn pick(&self, at: Point2, aperture: f64) -> Option<EntityId> {
        pick_among(self.drawings(), at, aperture)
    }

    /// What a window (or, with `crossing`, a crossing) over `area`
    /// selects, in the scene's coordinates, by the document's rules.
    pub fn select_window(&self, area: Bounds2, crossing: bool) -> Vec<EntityId> {
        select_among(self.drawings(), area, crossing)
    }

    fn drawings(&self) -> impl Iterator<Item = (EntityId, &[DrawItem])> {
        self.entries.iter().map(|e| (e.id, e.items.as_slice()))
    }

    /// What entity `id` draws in this scene's view.
    fn drawing(&self, doc: &Document, id: EntityId) -> Option<Vec<DrawItem>> {
        match self.view {
            View::Top => doc.drawing(id),
            view => doc.space_drawing(id).map(|items| projected(&items, view)),
        }
    }

    pub(crate) fn entries(&self) -> &[Entry] {
        &self.entries
    }

    fn push(&mut self, e: Entry) {
        self.index.insert(e.id, self.entries.len());
        self.entries.push(e);
    }

    fn reindex(&mut self) {
        self.index = self
            .entries
            .iter()
            .enumerate()
            .map(|(i, e)| (e.id, i))
            .collect();
    }
}

/// Polylines in space as segments on `view`'s plane, in their colors; a
/// polyline of one point, or one seen end on, as a point; a text's box as
/// the box around its projection, which picks it.
fn projected(items: &[SpaceItem], view: View) -> Vec<DrawItem> {
    let mut out = Vec::new();
    for item in items {
        let points: Vec<Point2> = item
            .points
            .iter()
            .filter_map(|&p| {
                let (x, y) = view.project(p);
                Point2::new(x, y).ok()
            })
            .collect();
        let mut push = |shape| {
            out.push(DrawItem {
                shape,
                color: item.color,
                linetype: None,
            })
        };
        if item.text_box {
            let around = points
                .iter()
                .map(|&p| Bounds2::from_point(p))
                .reduce(Bounds2::union);
            if let Some(b) = around {
                push(Shape::Text(b));
            }
            continue;
        }
        let segments: Vec<Line> = points
            .windows(2)
            .filter_map(|pair| Line::new(pair[0], pair[1]).ok())
            .collect();
        match (segments.is_empty(), points.first()) {
            (false, _) => segments.into_iter().for_each(|l| push(Shape::Line(l))),
            (true, Some(&p)) => push(Shape::Point(p)),
            (true, None) => {}
        }
    }
    out
}

fn linetype_styles(doc: &Document) -> HashMap<EntityId, (String, Vec<f64>, f64)> {
    let global = doc.global_linetype_scale();
    let definitions: HashMap<_, _> = doc
        .linetype_definitions()
        .into_iter()
        .map(|definition| (definition.name.to_uppercase(), definition.pattern))
        .collect();
    let layers: HashMap<_, _> = doc
        .layers()
        .into_iter()
        .map(|layer| (layer.name().to_uppercase(), layer.linetype().to_uppercase()))
        .collect();
    doc.entities()
        .into_iter()
        .map(|entity| {
            let name = if entity.linetype().eq_ignore_ascii_case("ByLayer") {
                layers
                    .get(&entity.layer().to_uppercase())
                    .map(String::as_str)
                    .unwrap_or("CONTINUOUS")
            } else {
                entity.linetype()
            };
            let name = name.to_owned();
            let pattern = definitions
                .get(&name.to_uppercase())
                .filter(|pattern| !pattern.is_empty())
                .cloned()
                .unwrap_or_default();
            let scale = pattern_scale(entity.linetype_scale(), global);
            (entity.id(), (name, pattern, scale))
        })
        .collect()
}

/// The scale a pattern is drawn at: the drawing's LTSCALE times the
/// entity's own, as AutoCAD multiplies them; an unusable entity scale
/// counts as 1.
fn pattern_scale(entity: f64, global: f64) -> f64 {
    let entity = if entity.is_finite() && entity > 0.0 {
        entity
    } else {
        1.0
    };
    entity * global
}

fn entry_for_document(
    doc: &Document,
    id: EntityId,
    items: Vec<DrawItem>,
    glyphs: &HashMap<(String, usize), Arc<ComplexGlyph>>,
) -> Entry {
    let style = doc.entity(id).and_then(|entity| {
        let name = if entity.linetype().eq_ignore_ascii_case("ByLayer") {
            doc.layer_by_name(entity.layer())?.linetype().to_owned()
        } else {
            entity.linetype().to_owned()
        };
        let pattern = doc
            .linetype_definitions()
            .into_iter()
            .find(|definition| definition.name.eq_ignore_ascii_case(&name))?
            .pattern;
        let scale = pattern_scale(entity.linetype_scale(), doc.global_linetype_scale());
        Some((name, pattern, scale))
    });
    let (name, pattern, scale) =
        style.unwrap_or_else(|| ("CONTINUOUS".to_owned(), Vec::new(), 1.0));
    entry(
        id,
        items,
        name.clone(),
        pattern,
        scale,
        glyphs_for(glyphs, &name),
    )
}

fn entry_without_style(id: EntityId, items: Vec<DrawItem>) -> Entry {
    entry(
        id,
        items,
        "CONTINUOUS".to_owned(),
        Vec::new(),
        1.0,
        Vec::new(),
    )
}

fn entry(
    id: EntityId,
    items: Vec<DrawItem>,
    linetype_name: String,
    linetype: Vec<f64>,
    linetype_scale: f64,
    complex_glyphs: Vec<Arc<ComplexGlyph>>,
) -> Entry {
    let bounds = items
        .iter()
        .map(|i| shape_bounds(&i.shape))
        .reduce(Bounds2::union);
    Entry {
        id,
        items,
        bounds,
        linetype_name,
        linetype,
        linetype_scale,
        complex_glyphs,
    }
}

fn glyphs_for(
    glyphs: &HashMap<(String, usize), Arc<ComplexGlyph>>,
    name: &str,
) -> Vec<Arc<ComplexGlyph>> {
    let mut result: Vec<_> = glyphs
        .values()
        .filter(|glyph| glyph.linetype.eq_ignore_ascii_case(name))
        .cloned()
        .collect();
    result.sort_by_key(|glyph| glyph.segment_index);
    result
}

pub(crate) fn shape_bounds(shape: &Shape) -> Bounds2 {
    match *shape {
        Shape::Line(l) => l.bounds(),
        Shape::Circle(c) => c.bounds(),
        Shape::Arc(a) => a.bounds(),
        Shape::Point(p) => Bounds2::from_point(p),
        Shape::Text(b) | Shape::Placeholder(b) => b,
        Shape::Triangle(_) | Shape::Ellipse(_) | Shape::Spline(_) => shape.bounds(),
    }
}

#[cfg(test)]
#[path = "scene_tests.rs"]
mod tests;
