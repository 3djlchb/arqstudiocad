//! `Scene`: what to draw, derived from the document and kept up to date
//! from change sets (contract §8). Never the source of truth.
//!
//! A scene is seen from one view (ADR 0030). In plan it holds the plan
//! shapes; from any other direction, each entity's polylines in space
//! projected onto the view's plane as segments, so the camera and the
//! rasterizer draw every view alike.
//!
//! Outside the plan the scene keeps each entity's polylines in space once
//! worked out, and kept up to date with the entities: turning to another
//! direction ([`Scene::turned`]) only projects them again, fast enough to
//! orbit and to animate a change of view (ADR 0050 delivery 5).

use std::collections::HashMap;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};

use arq_core::{
    CadChangeSet, Document, DrawItem, EntityId, EntityStyle, Lineweight, LineweightSetting,
    PlotLine, Shape, Sight, SpaceConic, SpaceItem, SpacePath, Transparency, TransparencySetting,
    pick_among, select_among,
};
use arq_geometry::{Bounds2, Line, Point2};

use crate::linetype::ComplexGlyph;
use crate::pens::{Pens, Plotted};
use crate::shade::{EntityFaces, FaceDrawings, Shade};
use crate::view::Projection;
use crate::{View, VisualStyle};

/// One entity's shapes and their box.
#[derive(Clone, Debug)]
pub(crate) struct Entry {
    pub(crate) id: EntityId,
    pub(crate) items: Vec<DrawItem>,
    /// Its box, when `boxed`: kept apart from the flag, not as an
    /// `Option`, so the flags below fit where the option's tag was and an
    /// entry stays 80 bytes (see [`Entry::bounds`]).
    boxes: Bounds2,
    boxed: bool,
    /// Whether some item is a fill, or a hatch's pattern: the CPU's pass for
    /// the fills passes by the others without reading their items, each a
    /// read from memory of its own (a fifth of a frame of 100,000 arcs on
    /// the reference machine, 2026-12-11).
    pub(crate) fills: bool,
    /// The linetype it is drawn in, shared by every entity drawn alike: an
    /// entry stays small, as the renderers walk every one each frame.
    pub(crate) style: Arc<EntryStyle>,
}

impl Entry {
    /// The box around its shapes; `None` when it has none.
    pub(crate) fn bounds(&self) -> Option<Bounds2> {
        self.boxed.then_some(self.boxes)
    }
}

/// A linetype as an entity is drawn in it.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct EntryStyle {
    /// Its name; `CONTINUOUS` when drawn without a pattern.
    pub(crate) name: Arc<str>,
    /// Dashes and gaps in drawing units; empty: continuous.
    pub(crate) pattern: Arc<[f64]>,
    /// The drawing's LTSCALE times the entity's own.
    pub(crate) scale: f64,
    /// The shapes of a complex linetype, once the application gave them.
    pub(crate) complex_glyphs: Vec<Arc<ComplexGlyph>>,
    /// The lineweight it is drawn with (ADR 0047 D2).
    pub(crate) lineweight: Lineweight,
    /// The lineweight of its own, when a plot style table gives it that one
    /// (ADR 0074).
    pub(crate) unplotted: Option<Lineweight>,
    /// The transparency it is drawn with (ADR 0048 D2).
    pub(crate) transparency: Transparency,
    /// Whether some of the entity's items are drawn otherwise than this
    /// says: a block's contents, each in its own, or a point's cross and a
    /// placeholder, always one pixel wide. Kept here, not in the entry, so
    /// an entry stays as small as the renderers' walk wants it.
    pub(crate) items_vary: bool,
    /// The layer it is on, said only of what is seen to be plotted
    /// ([`Sight::plotted`]).
    pub(crate) layer: Option<Arc<str>>,
    /// How a plot style table draws its lines on paper; `None`: as it says.
    pub(crate) plotted: Option<Arc<PlotLine>>,
}

impl EntryStyle {
    /// Without a pattern, at scale 1.
    fn continuous() -> Arc<Self> {
        Arc::new(Self {
            name: "CONTINUOUS".into(),
            pattern: Arc::from([]),
            scale: 1.0,
            complex_glyphs: Vec::new(),
            lineweight: Lineweight::Default,
            unplotted: None,
            transparency: Transparency::OPAQUE,
            items_vary: false,
            layer: None,
            plotted: None,
        })
    }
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
    /// Whether some entry is drawn translucent (ADR 0048): worked out when
    /// the entries change, not each frame.
    translucent: bool,
    /// Whether some is dimmed (ADR 0073 D5), transparency shown or not.
    dimmed: bool,
    /// Each entity's polylines in space, once a view other than the plan
    /// worked them out; shared by the scenes turned from this one.
    space: Option<Arc<SpaceDrawings>>,
    /// Drawn in a shaded visual style (ADR 0057): each entity's faces kept
    /// beside its polylines in space, and what they show from the view.
    shading: Option<Shading>,
    /// The visual style drawn (ADR 0057): `shading` is kept in a shaded
    /// one.
    style: VisualStyle,
    /// The space it shows and how its layers look (ADR 0072): model
    /// space, but on a sheet.
    sight: Sight,
    /// The plot style table of `sight`, as it is drawn.
    pens: Option<Arc<Pens>>,
}

/// What a shaded scene keeps.
#[derive(Clone, Debug, Default)]
struct Shading {
    /// Each entity's faces, from any view.
    faces: Arc<FaceDrawings>,
    /// The faces and lines seen from the scene's view, with depth.
    shade: Arc<Shade>,
}

/// Each entity's polylines in space, by its id.
type SpaceDrawings = HashMap<EntityId, Arc<[SpaceItem]>>;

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
        Self::build_styled(doc, view, false)
    }

    /// The scene of every model-space entity of `doc`, seen from `view`,
    /// shaded or in wireframe. Shaded, every view is projected from space,
    /// the plan included (ADR 0057 D4).
    pub fn build_styled(doc: &Document, view: View, shaded: bool) -> Self {
        let style = if shaded {
            VisualStyle::Shaded
        } else {
            VisualStyle::Wireframe
        };
        Self::build_in_style(doc, view, style)
    }

    /// The scene of every model-space entity of `doc`, seen from `view`,
    /// drawn in `style` (ADR 0057), as its tab shows it.
    pub fn build_in_style(doc: &Document, view: View, style: VisualStyle) -> Self {
        Self::build_seen(doc, view, style, doc.model_sight())
    }

    /// The scene of what `sight` shows of `doc`, a sheet's paper or the
    /// model as a viewport of it sees the layers (ADR 0072), seen from
    /// `view` and drawn in `style`.
    pub fn build_seen(doc: &Document, view: View, style: VisualStyle, sight: Sight) -> Self {
        let shaded = style.shaded();
        let mut styles = LineStyles::new(doc, &sight);
        let pens = sight.plot_styles.as_ref().map(|t| Arc::new(Pens::new(t)));
        let global_scale = doc.global_linetype_scale() * sight.linetypes;
        let mut plotted = Plotted::default();
        let turn = view.plan_turn().filter(|_| !shaded);
        let mut space = turn.is_none().then(SpaceDrawings::new);
        let mut faces = FaceDrawings::new();
        // Each entity with its own linetype, in drawing order.
        let drawn: Vec<_> = match &mut space {
            Some(space) if shaded => {
                let projection = view.projection();
                doc.shaded_all(&sight)
                    .into_iter()
                    .zip(doc.styles_in(sight.space))
                    .map(|((id, drawn), own)| {
                        let own = if own.id == id {
                            Some(own)
                        } else {
                            doc.entity_style(id)
                        };
                        let shown = projected(&drawn.lines, &projection);
                        keep_shaded(space, &mut faces, id, drawn);
                        (id, own, shown)
                    })
                    .collect()
            }
            None => doc
                .drawing_all_with_styles(&sight)
                .into_iter()
                .map(|(own, items)| (own.id, Some(own), turn_plan(items, turn)))
                .collect(),
            Some(space) => {
                let projection = view.projection();
                doc.space_drawing_all(&sight)
                    .into_iter()
                    .zip(doc.styles_in(sight.space))
                    .map(|((id, items), own)| {
                        let own = if own.id == id {
                            Some(own)
                        } else {
                            doc.entity_style(id)
                        };
                        let shown = projected(&items, &projection);
                        space.insert(id, items.into());
                        (id, own, shown)
                    })
                    .collect()
            }
        };
        // Entities come in runs on one layer and linetype: one like the one
        // before takes its style, without a lookup.
        let mut previous: Option<(EntityStyle<'_>, Arc<EntryStyle>)> = None;
        let mut scene = Self {
            entries: drawn
                .into_iter()
                .map(|(id, own, mut items)| {
                    // Alike but for its id: the same layer, linetype, scale,
                    // lineweight and transparency.
                    let alike = |a: &EntityStyle<'_>, b: &EntityStyle<'_>| {
                        a.layer == b.layer
                            && a.linetype == b.linetype
                            && a.linetype_scale == b.linetype_scale
                            && a.lineweight == b.lineweight
                            && a.transparency == b.transparency
                            && !(a.annotative || b.annotative)
                    };
                    let style = match (own, &previous) {
                        (Some(own), Some((before, style))) if alike(&own, before) => style.clone(),
                        _ => {
                            let style = styles.of(own);
                            previous = own.map(|o| (o, style.clone()));
                            style
                        }
                    };
                    let style = match &pens {
                        Some(pens) => plotted.apply(pens, &mut items, style, global_scale),
                        None => style,
                    };
                    entry(id, items, style)
                })
                .collect(),
            index: HashMap::new(),
            glyphs: HashMap::new(),
            patterns: doc
                .linetype_definitions()
                .into_iter()
                .map(|definition| (definition.name.to_uppercase(), definition.pattern))
                .collect(),
            global_scale,
            view,
            revision: next_revision(),
            translucent: false,
            dimmed: false,
            space: space.map(Arc::new),
            shading: shaded.then(|| Shading {
                faces: Arc::new(faces),
                shade: Arc::default(),
            }),
            style,
            sight,
            pens,
        };
        scene.reindex();
        scene.entries_changed();
        scene
    }

    /// This scene seen from `view`: its entities' polylines in space
    /// projected again when it keeps them, without reading the document;
    /// else built from `doc`, which must be the one it shows, up to date.
    /// The complex linetypes' shapes are kept. The plan is always built
    /// from `doc`, keeping the polylines in space for the next turn.
    pub fn turned(&self, doc: &Document, view: View) -> Scene {
        let shaded = self.shading.is_some();
        let mut scene = match (&self.space, view) {
            (Some(space), view) if view.plan_turn().is_none() || shaded => {
                let projection = view.projection();
                let mut plotted = Plotted::default();
                Self {
                    entries: self
                        .entries
                        .iter()
                        .map(|e| {
                            let mut items = space
                                .get(&e.id)
                                .map_or_else(Vec::new, |items| projected(items, &projection));
                            let mut style = e.style.clone();
                            if let Some(pens) = &self.pens {
                                style = plotted.apply(pens, &mut items, style, self.global_scale);
                            }
                            entry(e.id, items, style)
                        })
                        .collect(),
                    index: self.index.clone(),
                    glyphs: self.glyphs.clone(),
                    patterns: self.patterns.clone(),
                    global_scale: self.global_scale,
                    view,
                    revision: next_revision(),
                    translucent: false,
                    dimmed: false,
                    space: Some(space.clone()),
                    shading: self.shading.as_ref().map(|s| Shading {
                        faces: s.faces.clone(),
                        shade: Arc::default(),
                    }),
                    style: self.style,
                    sight: self.sight.clone(),
                    pens: self.pens.clone(),
                }
            }
            _ => {
                let mut scene = Self::build_seen(doc, view, self.style, self.sight.clone());
                if scene.space.is_none() {
                    scene.space.clone_from(&self.space);
                }
                scene.glyphs = self.glyphs.clone();
                attach_glyphs(&mut scene.entries, &scene.glyphs);
                scene
            }
        };
        scene.entries_changed();
        scene
    }

    /// Whether the scene keeps its entities' polylines in space, so
    /// [`Scene::turned`] only projects them.
    pub fn keeps_space(&self) -> bool {
        self.space.is_some()
    }

    /// Whether some entity is drawn translucent, transparency being `shown`
    /// or not: without one, both draw the very same picture.
    pub(crate) fn translucent(&self, shown: bool) -> bool {
        self.dimmed || (shown && self.translucent)
    }

    /// Shows `doc` as `sight` says, another than the one it was shown by;
    /// whether that changed the scene. `doc` must be the one it shows, up to
    /// date.
    pub fn look(&mut self, doc: &Document, sight: Sight) -> bool {
        if sight == self.sight {
            return false;
        }
        // Another scale changes nothing where nothing is annotative.
        let but_scale = Sight {
            annotations: self.sight.annotations,
            ..sight.clone()
        };
        if but_scale == self.sight && !doc.has_annotations() {
            self.sight = sight;
            return false;
        }
        let glyphs = std::mem::take(&mut self.glyphs);
        *self = Self::build_seen(doc, self.view, self.style, sight);
        self.glyphs = glyphs;
        attach_glyphs(&mut self.entries, &self.glyphs);
        true
    }

    /// Whether it is drawn in a shaded visual style (ADR 0057).
    pub fn shaded(&self) -> bool {
        self.shading.is_some()
    }

    /// This scene drawn shaded or in wireframe, built from `doc`, which
    /// must be the one it shows, up to date: Shaded, unless it is shaded
    /// already, in whichever style. The complex linetypes' shapes are kept.
    pub fn styled(&self, doc: &Document, shaded: bool) -> Scene {
        let style = match (shaded, self.style.shaded()) {
            (true, true) => self.style,
            (true, false) => VisualStyle::Shaded,
            (false, _) => VisualStyle::Wireframe,
        };
        self.in_style(doc, style)
    }

    /// The visual style it is drawn in (ADR 0057).
    pub fn visual_style(&self) -> VisualStyle {
        self.style
    }

    /// This scene drawn in `style`; `doc` must be the one it shows, up to
    /// date. Between two shaded styles what it shows is worked out again
    /// from what it keeps, without reading `doc`; between a shaded style
    /// and the wireframe it is built again from `doc`. Itself, unchanged,
    /// when it is drawn so already. The complex linetypes' shapes are kept.
    pub fn in_style(&self, doc: &Document, style: VisualStyle) -> Scene {
        if style == self.style {
            return self.clone();
        }
        if style.shaded() == self.style.shaded() {
            let mut scene = self.clone();
            scene.style = style;
            scene.revision = next_revision();
            scene.entries_changed();
            return scene;
        }
        let mut scene = Self::build_seen(doc, self.view, style, self.sight.clone());
        scene.glyphs = self.glyphs.clone();
        attach_glyphs(&mut scene.entries, &scene.glyphs);
        scene
    }

    /// What a shaded scene draws from its view; `None` in wireframe.
    pub(crate) fn shade(&self) -> Option<&Shade> {
        self.shading.as_ref().map(|s| s.shade.as_ref())
    }

    /// The shade of a shaded scene worked out again, split into `parts`.
    #[cfg(test)]
    pub(crate) fn shade_in_parts(&self, parts: usize) -> Option<Shade> {
        let (shading, space) = (self.shading.as_ref()?, self.space.as_ref()?);
        Some(Shade::in_parts(
            &self.entries,
            space,
            &shading.faces,
            self.view,
            (self.style, self.pens.as_deref()),
            |_| parts,
        ))
    }

    /// Works out what depends on every entry, once they changed.
    fn entries_changed(&mut self) {
        (self.translucent, self.dimmed) = translucency(&self.entries);
        if let (Some(shading), Some(space)) = (&mut self.shading, &self.space) {
            shading.shade = Arc::new(Shade::new(
                &self.entries,
                space,
                &shading.faces,
                self.view,
                (self.style, self.pens.as_deref()),
            ));
        }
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

    /// What it shows of its document.
    pub fn sight(&self) -> &Sight {
        &self.sight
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
        attach_glyphs(&mut self.entries, &self.glyphs);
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
            translucent: false,
            dimmed: false,
            space: None,
            shading: None,
            style: VisualStyle::Wireframe,
            sight: Sight::default(),
            pens: None,
        };
        scene.reindex();
        scene.entries_changed();
        scene
    }

    /// Brings the scene up to date after `changes`. Entities are redrawn
    /// one by one; a layer or document change (colors, visibility) redraws
    /// everything. Returns whether anything changed: what is done in
    /// another space leaves it, and what the GPU keeps of it, as they were.
    pub fn update(&mut self, doc: &Document, changes: &CadChangeSet) -> bool {
        if changes.is_empty() {
            return false;
        }
        let tables = !changes.layers_created().is_empty()
            || !changes.layers_modified().is_empty()
            || !changes.layers_deleted().is_empty()
            || changes.document_changed();
        if tables {
            let glyphs = self.glyphs.clone();
            *self = Self::build_seen(doc, self.view, self.style, self.sight.clone());
            self.glyphs = glyphs;
            attach_glyphs(&mut self.entries, &self.glyphs);
            return true;
        }
        let modified = doc.among_space(changes.modified(), self.sight.space);
        let created = doc.among_space(changes.created(), self.sight.space);
        let kept = |id: &EntityId| self.index.contains_key(id);
        if modified.is_empty() && created.is_empty() && !changes.deleted().iter().any(kept) {
            return false;
        }
        self.revision = next_revision();
        if !changes.deleted().is_empty() {
            let gone: std::collections::HashSet<_> = changes.deleted().iter().collect();
            self.entries.retain(|e| !gone.contains(&e.id));
            self.reindex();
            if let Some(space) = &mut self.space {
                let space = Arc::make_mut(space);
                space.retain(|id, _| !gone.contains(id));
            }
            if let Some(shading) = &mut self.shading {
                Arc::make_mut(&mut shading.faces).retain(|id, _| !gone.contains(id));
            }
        }
        let sight = self.sight.clone();
        let mut styles = LineStyles::new(doc, &sight);
        for id in modified {
            let items = self.drawing(doc, id).unwrap_or_default();
            let entry = self.entry_of(doc, id, items, &mut styles);
            match self.index.get(&id) {
                Some(&i) => self.entries[i] = entry,
                None => self.push(entry),
            }
        }
        for id in created {
            if let Some(items) = self.drawing(doc, id) {
                let entry = self.entry_of(doc, id, items, &mut styles);
                match self.index.get(&id) {
                    Some(&i) => self.entries[i] = entry,
                    None => self.push(entry),
                }
            }
        }
        self.entries_changed();
        true
    }

    /// What entity `id`, which draws `items`, is in the scene.
    fn entry_of(
        &self,
        doc: &Document,
        id: EntityId,
        mut items: Vec<DrawItem>,
        styles: &mut LineStyles<'_>,
    ) -> Entry {
        let mut style = styles.of(doc.entity_style(id));
        let complex_glyphs = glyphs_for(&self.glyphs, &style.name);
        if !complex_glyphs.is_empty() {
            style = Arc::new(EntryStyle {
                complex_glyphs,
                ..(*style).clone()
            });
        }
        if let Some(pens) = &self.pens {
            style = Plotted::default().apply(pens, &mut items, style, self.global_scale);
        }
        entry(id, items, style)
    }

    /// The box around everything drawn; `None` when nothing is.
    pub fn bounds(&self) -> Option<Bounds2> {
        self.entries
            .iter()
            .filter_map(Entry::bounds)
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
        // No shape lies nearer than its entity's box: an entity whose box is
        // beyond the aperture is passed over unmeasured, so the cursor's
        // hover in a view no longer measures every shape of the drawing
        // (found on the reference machine, 2026-12-04). The reach is wider
        // than the aperture, so rounding never passes over one that counts.
        let reach = aperture * 1.5 + 1e-9 * (1.0 + at.x().abs().max(at.y().abs()));
        let near = |b: &Bounds2| {
            let (min, max) = (b.min(), b.max());
            let dx = (min.x() - at.x()).max(at.x() - max.x());
            let dy = (min.y() - at.y()).max(at.y() - max.y());
            dx <= reach && dy <= reach
        };
        pick_among(
            self.entries
                .iter()
                .filter(|e| e.bounds().as_ref().is_some_and(near))
                .map(|e| (e.id, e.items.as_slice())),
            at,
            aperture,
        )
    }

    /// What a window (or, with `crossing`, a crossing) over `area`
    /// selects, in the scene's coordinates, by the document's rules.
    pub fn select_window(&self, area: Bounds2, crossing: bool) -> Vec<EntityId> {
        select_among(self.drawings(), area, crossing)
    }

    fn drawings(&self) -> impl Iterator<Item = (EntityId, &[DrawItem])> {
        self.entries.iter().map(|e| (e.id, e.items.as_slice()))
    }

    /// What entity `id` draws in this scene's view, keeping its polylines
    /// in space up to date when the scene keeps them.
    fn drawing(&mut self, doc: &Document, id: EntityId) -> Option<Vec<DrawItem>> {
        if let (Some(space), Some(shading)) = (&mut self.space, &mut self.shading) {
            let space = Arc::make_mut(space);
            let faces = Arc::make_mut(&mut shading.faces);
            match doc.shaded_seen(id, &self.sight) {
                Some(drawn) => keep_shaded(space, faces, id, drawn),
                None => {
                    space.remove(&id);
                    faces.remove(&id);
                }
            }
            let items = space.get(&id)?;
            return Some(projected(items, &self.view.projection()));
        }
        if let Some(space) = &mut self.space {
            let space = Arc::make_mut(space);
            match doc.space_drawing_seen(id, &self.sight) {
                Some(items) => {
                    space.insert(id, items.into());
                }
                None => {
                    space.remove(&id);
                }
            }
        }
        match self.view.plan_turn() {
            Some(turn) => doc
                .drawing_seen(id, &self.sight)
                .map(|items| turn_plan(items, Some(turn))),
            None => self
                .space
                .as_ref()
                .and_then(|space| space.get(&id))
                .map(|items| projected(items, &self.view.projection())),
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

/// The plan's shapes as a view that turns it shows them.
fn turn_plan(items: Vec<DrawItem>, turn: Option<f64>) -> Vec<DrawItem> {
    crate::turned::turn(items, turn.unwrap_or(0.0))
}

/// Keeps what entity `id` shows shaded: its lines in `space`, its faces,
/// when it has any, in `faces`.
fn keep_shaded(
    space: &mut SpaceDrawings,
    faces: &mut FaceDrawings,
    id: EntityId,
    drawn: arq_core::Shaded,
) {
    space.insert(id, drawn.lines.into());
    if drawn.faces.is_empty() {
        faces.remove(&id);
    } else {
        faces.insert(id, Arc::new(EntityFaces::new(drawn.faced, drawn.faces)));
    }
}

/// Polylines in space as segments on `view`'s plane, in their colors; a
/// polyline of one point, or one seen end on, as a point; a circle, an
/// ellipse or an arc of one as the ellipse it projects to, exactly, or as
/// segments when seen edge on; a text's box as the box around its
/// projection, which picks it.
fn projected(items: &[SpaceItem], projection: &Projection) -> Vec<DrawItem> {
    let mut out = Vec::new();
    for item in items {
        if let SpacePath::Conic(conic) = &item.path
            && let Some(ellipse) = projected_conic(conic, projection)
        {
            out.push(DrawItem {
                shape: Shape::Ellipse(ellipse),
                color: item.color,
                linetype: None,
                run: None,
            });
            continue;
        }
        let pieces = out.len();
        let mut push = |shape| {
            out.push(DrawItem {
                shape,
                color: item.color,
                linetype: None,
                run: None,
            })
        };
        // Point by point, without collecting them: an orbit projects every
        // point of the drawing at each step.
        let space_points = item.points();
        let points = space_points.iter().filter_map(|&p| {
            let (x, y) = projection.project(p);
            Point2::new(x, y).ok()
        });
        if item.text_box {
            let around = points.map(Bounds2::from_point).reduce(Bounds2::union);
            if let Some(b) = around {
                push(Shape::Text(b));
            }
            continue;
        }
        let mut first = None;
        let mut previous: Option<Point2> = None;
        let mut any_segment = false;
        for p in points {
            first.get_or_insert(p);
            if let Some(q) = previous
                && let Ok(l) = Line::new(q, p)
            {
                push(Shape::Line(l));
                any_segment = true;
            }
            previous = Some(p);
        }
        if let (false, Some(p)) = (any_segment, first) {
            push(Shape::Point(p));
        }
        // A polyline cut in segments: its linetype fitted to it whole.
        arq_core::join_run(&mut out[pieces..]);
    }
    out
}

/// The ellipse `conic` projects to on the view's plane; `None` seen edge
/// on.
fn projected_conic(conic: &SpaceConic, projection: &Projection) -> Option<arq_geometry::Ellipse> {
    let (cx, cy) = projection.project(conic.center);
    let center = Point2::new(cx, cy).ok()?;
    // A projection is linear: the semi-diameters project to conjugate ones.
    let flat = |v: arq_geometry::Vector3| {
        let (x1, y1) = projection.project(conic.center + v);
        arq_geometry::Vector2::new(x1 - cx, y1 - cy).ok()
    };
    arq_geometry::Ellipse::from_conjugate(
        center,
        flat(conic.u)?,
        flat(conic.v)?,
        conic.start,
        conic.sweep,
    )
    .ok()
}

/// What entities drawn alike have in common ([`LineStyles::styles`]).
type StyleKey = (Arc<str>, u64, Lineweight, Transparency, Option<Arc<str>>);

/// The linetypes a scene draws its entities in, each name and pattern
/// shared by every entity drawn in it: resolved once a layer and a name,
/// not once an entity.
struct LineStyles<'a> {
    doc: &'a Document,
    /// How the layers and the annotations look where it is drawn.
    sight: &'a Sight,
    global: f64,
    /// Patterns by linetype name in capitals.
    definitions: HashMap<String, Arc<[f64]>>,
    /// Each layer's linetype, lineweight and transparency by the layer's
    /// name in capitals, read when an entity first draws ByLayer.
    layers: Option<HashMap<String, (String, Lineweight, Transparency)>>,
    /// The linetype, lineweight and transparency a layer named so, as
    /// entities name it, gives what is drawn ByLayer on it.
    by_layer: HashMap<String, (Arc<str>, Lineweight, Transparency)>,
    /// A resolved name and its pattern, by that name as written.
    named: HashMap<String, (Arc<str>, Arc<[f64]>)>,
    /// One style for every entity drawn alike: by name, scale, lineweight
    /// transparency and, when it is said, layer.
    styles: HashMap<StyleKey, Arc<EntryStyle>>,
    continuous: Arc<EntryStyle>,
}

impl<'a> LineStyles<'a> {
    fn new(doc: &'a Document, sight: &'a Sight) -> Self {
        Self {
            doc,
            sight,
            global: doc.global_linetype_scale() * sight.linetypes,
            definitions: doc
                .linetype_definitions()
                .into_iter()
                .map(|definition| (definition.name.to_uppercase(), definition.pattern.into()))
                .collect(),
            layers: None,
            by_layer: HashMap::new(),
            named: HashMap::new(),
            styles: HashMap::new(),
            continuous: EntryStyle::continuous(),
        }
    }

    /// The name, pattern and scale an entity is drawn in, from its layer,
    /// own linetype and own scale (`Document::styles_in`): its
    /// layer's when ByLayer; no pattern, continuous, when the drawing has
    /// none by that name. An entity not found is drawn continuous.
    fn of(&mut self, own: Option<arq_core::EntityStyle<'_>>) -> Arc<EntryStyle> {
        let Some(arq_core::EntityStyle {
            layer,
            linetype,
            linetype_scale: scale,
            lineweight,
            transparency,
            id,
            annotative,
        }) = own
        else {
            return self.continuous.clone();
        };
        // What the layer gives, looked up once, when either names it.
        let by_layer = linetype.eq_ignore_ascii_case("ByLayer");
        let on_layer = (by_layer
            || lineweight == LineweightSetting::ByLayer
            || transparency == TransparencySetting::ByLayer)
            .then(|| self.layer(layer));
        let name: Arc<str> = match &on_layer {
            Some((name, _, _)) if by_layer => name.clone(),
            _ => linetype.into(),
        };
        let (name, pattern) = self.pattern(name);
        let scale = pattern_scale(scale, self.global);
        // At the top level: ByBlock is the default (ADR 0047 D2), and
        // opaque (ADR 0048 D2).
        let layer_weight = on_layer
            .as_ref()
            .map_or(Lineweight::Default, |(_, weight, _)| *weight);
        let lineweight = lineweight.resolve(layer_weight, None);
        let layer_transparency = on_layer.map_or(Transparency::OPAQUE, |(_, _, t)| t);
        let mut transparency = transparency.resolve(layer_transparency, None);
        let annotations = self.sight.annotations.filter(|_| annotative);
        if annotations.is_some_and(|sight| self.doc.is_annotation_dimmed(id, &sight)) {
            transparency = transparency.dimmed();
        }
        let layer: Option<Arc<str>> = self.sight.plotted.then(|| layer.into());
        let alike = (
            name.clone(),
            scale.to_bits(),
            lineweight,
            transparency,
            layer.clone(),
        );
        self.styles
            .entry(alike)
            .or_insert_with(|| {
                Arc::new(EntryStyle {
                    name,
                    pattern,
                    scale,
                    complex_glyphs: Vec::new(),
                    lineweight,
                    unplotted: None,
                    transparency,
                    items_vary: false,
                    layer,
                    plotted: None,
                })
            })
            .clone()
    }

    /// What `layer` gives what is drawn ByLayer on it: its linetype's name,
    /// its lineweight and its transparency.
    fn layer(&mut self, layer: &str) -> (Arc<str>, Lineweight, Transparency) {
        if let Some(found) = self.by_layer.get(layer) {
            return found.clone();
        }
        let (doc, looks) = (self.doc, &self.sight.layers);
        let layers = self.layers.get_or_insert_with(|| {
            doc.layers_seen(looks)
                .into_iter()
                .map(|l| {
                    let style = (
                        l.linetype().to_uppercase(),
                        l.drawn_lineweight(),
                        l.drawn_transparency(),
                    );
                    (l.name().to_uppercase(), style)
                })
                .collect()
        });
        let found = layers.get(&layer.to_uppercase()).map_or_else(
            || {
                (
                    "CONTINUOUS".into(),
                    Lineweight::Default,
                    Transparency::OPAQUE,
                )
            },
            |(name, lineweight, transparency)| {
                (Arc::from(name.as_str()), *lineweight, *transparency)
            },
        );
        self.by_layer.insert(layer.to_owned(), found.clone());
        found
    }

    /// The linetype named so, shared, and its pattern: none, continuous,
    /// when the drawing has no such linetype.
    fn pattern(&mut self, name: Arc<str>) -> (Arc<str>, Arc<[f64]>) {
        if let Some(found) = self.named.get(&*name) {
            found.clone()
        } else {
            let pattern = self
                .definitions
                .get(&name.to_uppercase())
                .filter(|pattern| !pattern.is_empty())
                .cloned()
                .unwrap_or_else(|| Arc::from([]));
            self.named
                .insert(name.to_string(), (name.clone(), pattern.clone()));
            (name, pattern)
        }
    }
}

/// Whether some entry is drawn translucent, and whether some is dimmed: its
/// style says so, or an item of a block's contents. Entries drawn alike
/// share their style, so most are passed by a pointer.
fn translucency(entries: &[Entry]) -> (bool, bool) {
    let mut found = (false, false);
    let mut last: Option<*const EntryStyle> = None;
    let mut look = |transparency: Transparency| {
        found.0 |= !transparency.is_opaque();
        found.1 |= transparency.is_dimmed();
        found == (true, true)
    };
    for entry in entries {
        let own = Arc::as_ptr(&entry.style);
        if last != Some(own) {
            last = Some(own);
            if look(entry.style.transparency) {
                break;
            }
        }
        let varied = entry.style.items_vary.then_some(&entry.items);
        let mut styles = varied
            .into_iter()
            .flatten()
            .filter_map(|i| i.linetype.as_ref());
        if styles.any(|l| look(l.transparency)) {
            break;
        }
    }
    found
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

fn entry_without_style(id: EntityId, items: Vec<DrawItem>) -> Entry {
    entry(id, items, EntryStyle::continuous())
}

fn entry(id: EntityId, items: Vec<DrawItem>, style: Arc<EntryStyle>) -> Entry {
    let bounds = items
        .iter()
        .map(|i| shape_bounds(&i.shape))
        .reduce(Bounds2::union);
    let varies = items.iter().any(|i| {
        i.linetype.is_some()
            || matches!(
                i.shape,
                Shape::Point(_) | Shape::Marker(_) | Shape::Placeholder(_)
            )
    });
    // A style of its own for such an entity: the others share theirs.
    let style = if varies && !style.items_vary {
        Arc::new(EntryStyle {
            items_vary: true,
            ..(*style).clone()
        })
    } else {
        style
    };
    let fills = items.iter().any(|i| {
        matches!(
            i.shape,
            Shape::Triangle(_) | Shape::Fill(_) | Shape::Gradient(_) | Shape::Pattern(_)
        )
    });
    let nowhere = Bounds2::from_point(Point2::new(0.0, 0.0).expect("the origin"));
    Entry {
        id,
        items,
        boxes: bounds.unwrap_or(nowhere),
        boxed: bounds.is_some(),
        fills,
        style,
    }
}

/// Gives every entry the shapes its linetype carries: one new style for
/// each style shared, so entries drawn alike still share one.
fn attach_glyphs(entries: &mut [Entry], glyphs: &HashMap<(String, usize), Arc<ComplexGlyph>>) {
    let mut done: HashMap<*const EntryStyle, Arc<EntryStyle>> = HashMap::new();
    for entry in entries {
        let style = done
            .entry(Arc::as_ptr(&entry.style))
            .or_insert_with(|| {
                Arc::new(EntryStyle {
                    complex_glyphs: glyphs_for(glyphs, &entry.style.name),
                    ..(*entry.style).clone()
                })
            })
            .clone();
        entry.style = style;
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
        Shape::Marker(m) => Bounds2::from_point(m.at),
        Shape::Text(b) | Shape::Placeholder(b) => b,
        Shape::Triangle(_)
        | Shape::Ellipse(_)
        | Shape::Spline(_)
        | Shape::Edge(_)
        | Shape::Fill(_)
        | Shape::Gradient(_)
        | Shape::Pattern(_) => shape.bounds(),
    }
}

#[cfg(test)]
#[path = "scene_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "annotation_tests.rs"]
mod annotation_tests;
