//! Drawing primitives: what to draw for each entity, seen in plan
//! (ADR 0013, D5.2).
//!
//! Every model-space entity becomes neutral shapes in world coordinates with
//! a resolved color, so codec types never leave this crate: blocks are
//! expanded (nested, guarded against cycles), compound entities are broken
//! down with the codec's `explode` or, for what AutoCAD keeps whole, its
//! `flatten` (hatches are outlined and ellipses drawn here), and layer
//! visibility and ByLayer/ByBlock
//! colors are resolved against the current layer table. Z is dropped: this is
//! the plan view. What cannot be drawn yet becomes its bounding box, marked
//! as a placeholder.
//!
//! The same painter places what it draws in space, for views from other
//! directions than the plan (ADR 0030): lines, circles, arcs, ellipses and
//! solids by their own 3D points, everything else by its plan shapes raised
//! to the height of its plane.

use std::cell::RefCell;
use std::collections::HashMap;
use std::f64::consts::TAU;
use std::panic::resume_unwind;
use std::sync::{Arc as Shared, OnceLock};
use std::thread::{self, ScopedJoinHandle};

use acadrust::EntityType;
use acadrust::entities::{BoundaryEdge, BoundaryPath, Ellipse, Hatch, Insert, LwPolyline, Spline};
use acadrust::types::{Matrix4, Transform, Vector2, Vector3};
use arq_geometry::{
    Arc, BandVertex, Bounds2, Circle, Geometry2, HatchArea, HatchGradient, HatchPattern, Line,
    Point2, Point3, Tolerance, band,
};
use arq_kernel::Wireframe;

use crate::annotation::{AnnotationSight, Seen};
use crate::document::Document;
use crate::entities::EntityStyle;
use crate::entity::{Color, EntityId};
use crate::hatch_made::background_transparency_of;
use crate::hatch_shapes::{
    background_of, colors_of, families_of, gradient_of, islands_of, keep_upright, loops_of,
};
use crate::lineweights::{Lineweight, LineweightSetting};
use crate::ocs::{PlanNormal, plan_normal};
use crate::plot_style_lines::PlotLine;
use crate::seen::Sight;
use crate::translate::{codec_bounds, color_from_codec, handle, plan_of, text_layout};
use crate::transparency::{Transparency, TransparencySetting};

/// How deep blocks may nest before expansion stops (AutoCAD drawings rarely
/// pass 5; this only guards against pathological files).
const MAX_DEPTH: usize = 32;

/// The color of top-level ByBlock entities and of anything without a color:
/// ACI 7, drawn white on dark backgrounds and black on light ones.
const DEFAULT_COLOR: Color = Color::Index(7);

/// One shape to draw, in world coordinates seen in plan. Not `Copy`: a
/// spline is shared, cloned by a count (ADR 0042).
#[derive(Clone, Debug, PartialEq)]
pub enum Shape {
    /// A straight segment.
    Line(Line),
    /// A full circle.
    Circle(Circle),
    /// A circular arc.
    Arc(Arc),
    /// A point.
    Point(Point2),
    /// A POINT entity drawn with the drawing's point style, PDMODE and
    /// PDSIZE (ADR 0066 D1): picked and snapped at its point.
    Marker(crate::point_style::Marker),
    /// A text's box, which picks and selects it: its letters come as
    /// [`Shape::Line`]s drawn in the built-in font (`text_layout.rs`), so
    /// the box itself is not drawn.
    Text(Bounds2),
    /// An entity not drawn yet, as its bounding box.
    Placeholder(Bounds2),
    /// A filled triangle, part of an area the entity covers: a wide
    /// polyline's band (ADR 0038). Drawn under the strokes; the entity's
    /// curves still come as their own shapes, which snap and highlight.
    Triangle([Point2; 3]),
    /// An ellipse or elliptical arc lying in the plan (ADR 0040): picked
    /// and snapped to exactly; drawn by [`arq_geometry::Ellipse::flatten`]'s
    /// points, as ellipses have always been.
    Ellipse(arq_geometry::Ellipse),
    /// A spline lying in the plan (ADR 0042): picked and snapped to
    /// exactly; drawn by [`arq_geometry::Spline::flatten`]'s points, the
    /// codec's own, as splines have always been.
    Spline(Shared<arq_geometry::Spline>),
    /// A curve of a hatch's boundary (ADR 0070 D3): picked, snapped to and
    /// highlighted, never drawn. What shows is what fills the boundary.
    Edge(Geometry2),
    /// The area a solid hatch fills (ADR 0070 D3), its outline a pixel wide
    /// so that it shows however narrow: drawn under the strokes. Shared.
    Fill(Shared<HatchArea>),
    /// The area a hatch fills from one color to another (ADR 0070 D3), its
    /// outline a pixel wide as a solid's: drawn under the strokes, and in
    /// these colors, not its item's. Shared.
    Gradient(Shared<GradientFill>),
    /// The area a hatch fills with a pattern (ADR 0070 D3): its boundary and
    /// line families, not its strokes, which whoever draws it asks for
    /// where they are seen. Drawn under the other strokes. Shared.
    Pattern(Shared<HatchPattern>),
}

/// A gradient and its two colors: ACI indices or RGB, never ByLayer or
/// ByBlock.
#[derive(Clone, Debug, PartialEq)]
pub struct GradientFill {
    /// Where it is and how it goes from one color to the other.
    pub gradient: HatchGradient,
    /// The first color and the second.
    pub colors: [Color; 2],
}

impl From<Geometry2> for Shape {
    fn from(curve: Geometry2) -> Self {
        match curve {
            Geometry2::Line(l) => Self::Line(l),
            Geometry2::Circle(c) => Self::Circle(c),
            Geometry2::Arc(a) => Self::Arc(a),
            Geometry2::Ellipse(e) => Self::Ellipse(e),
            Geometry2::Spline(s) => Self::Spline(s),
        }
    }
}

impl Shape {
    /// The curve it is; `None` for a point, a box or an area. A spline's is
    /// shared, not copied (ADR 0043 D3).
    pub fn curve(&self) -> Option<Geometry2> {
        match *self {
            Self::Line(l) => Some(l.into()),
            Self::Circle(c) => Some(c.into()),
            Self::Arc(a) => Some(a.into()),
            Self::Ellipse(e) => Some(e.into()),
            Self::Spline(ref s) => Some(Geometry2::Spline(s.clone())),
            Self::Edge(ref curve) => Some(curve.clone()),
            Self::Point(_)
            | Self::Marker(_)
            | Self::Text(_)
            | Self::Placeholder(_)
            | Self::Triangle(_)
            | Self::Fill(_)
            | Self::Gradient(_)
            | Self::Pattern(_) => None,
        }
    }

    /// Whether it lies under what other objects draw, so that they are
    /// picked before it: a hatch's boundary, fill or pattern.
    pub fn is_hatch(&self) -> bool {
        matches!(
            self,
            Self::Edge(_) | Self::Fill(_) | Self::Gradient(_) | Self::Pattern(_)
        )
    }

    /// The box around the shape.
    pub fn bounds(&self) -> Bounds2 {
        match *self {
            Shape::Line(l) => l.bounds(),
            Shape::Circle(c) => c.bounds(),
            Shape::Arc(a) => a.bounds(),
            Shape::Point(p) => Bounds2::from_point(p),
            Shape::Marker(m) => Bounds2::from_point(m.at),
            Shape::Text(b) | Shape::Placeholder(b) => b,
            Shape::Triangle([a, b, c]) => Bounds2::new(a, b).including(c),
            Shape::Ellipse(e) => e.bounds(),
            Shape::Spline(ref s) => s.bounds(),
            Shape::Edge(ref curve) => curve.bounds(),
            Shape::Fill(ref area) => area.bounds(),
            Shape::Gradient(ref fill) => fill.gradient.area().bounds(),
            Shape::Pattern(ref pattern) => pattern.area.bounds(),
        }
    }
}

/// A shape and the color to draw it in: an ACI index or RGB, never
/// ByLayer or ByBlock.
#[derive(Clone, Debug, PartialEq)]
pub struct DrawItem {
    /// What to draw.
    pub shape: Shape,
    /// Its resolved color.
    pub color: Color,
    /// The linetype it is drawn with, when it is not its entity's: a block's
    /// contents, each by its own (its layer's when ByLayer, the insert's
    /// when ByBlock). None: the entity's own, which the renderer resolves.
    pub linetype: Option<Shared<LineStyle>>,
    /// Where it lies on a longer curve drawn in pieces, whose linetype is
    /// fitted to the whole curve: a polyline with PLINEGEN, or one in
    /// space seen from a view. None: the shape is a curve of its own, its
    /// linetype fitted to it alone. Shared: most items have none, and an
    /// item stays small.
    pub run: Option<Shared<RunPart>>,
}

/// Marks `items`, the segments of one curve, as one run, so its linetype
/// is fitted to the whole curve, not to each segment.
pub fn join_run(items: &mut [DrawItem]) {
    if items.len() < 2 {
        return;
    }
    let length_of = |item: &DrawItem| match item.shape {
        Shape::Line(l) => l.length(),
        Shape::Arc(a) => a.radius() * a.sweep().abs(),
        _ => 0.0,
    };
    let length: f64 = items.iter().map(length_of).sum();
    let mut from = 0.0;
    for item in items {
        let piece = length_of(item);
        item.run = Some(Shared::new(RunPart { from, length }));
        from += piece;
    }
}

/// A piece's place on the curve it was cut from, in drawing units: how far
/// along the curve it starts, and the curve's whole length.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RunPart {
    /// The curve's length before this piece.
    pub from: f64,
    /// The whole curve's length.
    pub length: f64,
}

/// A linetype, lineweight and transparency as resolved for drawing: the
/// linetype's name in the drawing, the entity's own scale (CELTSCALE when
/// drawn), the lineweight (ADR 0047 D2) and the transparency (ADR 0048
/// D2), never ByLayer or ByBlock.
#[derive(Clone, Debug, PartialEq)]
pub struct LineStyle {
    /// The linetype's name, as the drawing's table has it.
    pub name: Shared<str>,
    /// The entity's linetype scale, a positive number.
    pub scale: f64,
    /// The lineweight it is drawn with.
    pub lineweight: Lineweight,
    /// The transparency it is drawn with.
    pub transparency: Transparency,
    /// The layer it is on, a block's contents on layer 0 on its reference's.
    /// Said only of what is seen to be plotted ([`Sight::plotted`]).
    pub layer: Option<Shared<str>>,
    /// How a plot style table draws its lines; `None`: as the object says.
    pub plotted: Option<Shared<PlotLine>>,
}

/// One polyline or curve to draw in space, in world coordinates: what a
/// view from another direction than the plan projects (ADR 0030).
#[derive(Clone, Debug, PartialEq)]
pub struct SpaceItem {
    /// What it draws.
    pub path: SpacePath,
    /// Its resolved color.
    pub color: Color,
    /// A text's box, as [`Shape::Text`]: not drawn, it picks the text and
    /// counts in the drawing's extent.
    pub text_box: bool,
}

impl SpaceItem {
    /// Its points, a curve's along it as [`SpaceConic::flatten`] gives
    /// them: for what needs points, not for drawing.
    pub fn points(&self) -> std::borrow::Cow<'_, [Point3]> {
        match &self.path {
            SpacePath::Points(points) => std::borrow::Cow::Borrowed(points),
            SpacePath::Conic(conic) => std::borrow::Cow::Owned(conic.flatten()),
        }
    }
}

/// What a [`SpaceItem`] draws.
#[derive(Clone, Debug, PartialEq)]
pub enum SpacePath {
    /// Points joined in order; a single one is a point.
    Points(Vec<Point3>),
    /// A circle, an ellipse or an arc of one, kept exactly: a view projects
    /// it to one ellipse, not to the segments of a polyline.
    Conic(Box<SpaceConic>),
}

impl SpacePath {
    /// The same moved by `by`.
    fn moved(&self, by: arq_geometry::Vector3) -> Self {
        match self {
            Self::Points(points) => Self::Points(points.iter().map(|&p| p + by).collect()),
            Self::Conic(conic) => Self::Conic(Box::new(SpaceConic {
                center: conic.center + by,
                ..**conic
            })),
        }
    }

    /// Whether it draws nothing.
    fn is_empty(&self) -> bool {
        matches!(self, Self::Points(points) if points.is_empty())
    }
}

/// A circle, an ellipse or an arc of one in space: the points
/// `center + u·cos t + v·sin t` for `t` from `start` through `sweep`
/// (radians, counterclockwise about `u × v`), `u` and `v` two conjugate
/// semi-diameters (for a circle, two radii square to each other). A sweep
/// of a whole turn is the whole curve.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SpaceConic {
    /// The center.
    pub center: Point3,
    /// The semi-diameter at parameter 0.
    pub u: arq_geometry::Vector3,
    /// The semi-diameter a quarter turn on.
    pub v: arq_geometry::Vector3,
    /// The parameter it starts at.
    pub start: f64,
    /// How far it runs, positive.
    pub sweep: f64,
}

impl SpaceConic {
    /// The point at parameter `t`.
    pub fn point_at(&self, t: f64) -> Point3 {
        let (sin, cos) = t.sin_cos();
        self.center + self.u * cos + self.v * sin
    }

    /// Points along it, its ends included, as a circle in space has always
    /// been drawn: [`CIRCLE_SEGMENTS`] a whole turn, four at least.
    pub fn flatten(&self) -> Vec<Point3> {
        let steps = ((self.sweep / TAU * CIRCLE_SEGMENTS).ceil() as usize).max(4);
        (0..=steps)
            .map(|i| self.point_at(self.start + self.sweep * i as f64 / steps as f64))
            .collect()
    }
}

/// Segments a full circle is flattened to in space, where points are
/// needed ([`SpaceConic::flatten`]).
pub const CIRCLE_SEGMENTS: f64 = 128.0;

/// What the layer table says about drawing one layer.
#[derive(Clone, Copy)]
struct LayerStyle {
    shown: bool,
    frozen: bool,
    color: Color,
}

/// Everything resolved once per drawing call.
struct Painter<'a> {
    doc: &'a Document,
    /// At which scale annotations are drawn (ADR 0073 D5).
    annotations: Option<AnnotationSight>,
    layers: HashMap<String, LayerStyle>,
    /// Each layer's linetype, lineweight and transparency by its name in
    /// capitals, for a block's contents drawn ByLayer: looked up once, as a
    /// layer's own lookup counts its objects.
    layer_linetypes: HashMap<String, (Shared<str>, Lineweight, Transparency)>,
    /// The layer last looked up and its style, as named: entities come in
    /// runs on one layer, so most lookups need no hashing.
    last_layer: RefCell<Option<(String, LayerStyle)>>,
    /// Whether it draws what is plotted ([`Sight::plotted`]).
    plotted: bool,
    /// Draw what off and frozen layers hide too (an extent, not a picture).
    every_layer: bool,
    /// Where what is drawn goes placed in space, when it is wanted there.
    space: Option<RefCell<Vec<SpaceItem>>>,
    /// Where the faces go, in the shaded visual styles (ADR 0057). The
    /// entity's lines are placed in space too, as ever: they pick it.
    faces: Option<RefCell<Vec<crate::faces::FaceItem>>>,
    /// Inside an entity that gave its faces: what it draws in parts gives
    /// none again.
    faces_given: std::cell::Cell<bool>,
    /// Which of the lines placed in space are an entity's that gave faces.
    faced: RefCell<Vec<std::ops::Range<usize>>>,
    references: Option<RefCell<Vec<(arq_geometry::snap::SnapKind, Point3)>>>,
    /// Whether only the box around all it draws is wanted: what a block
    /// holds is given as one. A table of 20,000 cells is over a million
    /// strokes, slower to keep than to draw.
    box_only: bool,
    /// Whether it draws a part of a block while others draw the rest: it
    /// splits nothing more.
    part: bool,
}

/// How many of a block's entities are drawn before thinking of a split, and
/// at least by each part of it: about what a thread draws while another
/// starts.
const LEAST_PART: usize = 1_000;

/// The stack of each thread that draws a part: the main thread's on Linux,
/// so blocks nested to [`MAX_DEPTH`] fit in both.
const PART_STACK: usize = 8 << 20;

/// The threads the machine runs at once, as the system reports them; 1 if
/// it does not.
fn threads() -> usize {
    static THREADS: OnceLock<usize> = OnceLock::new();
    *THREADS.get_or_init(|| thread::available_parallelism().map_or(1, |n| n.get()))
}

/// Where an entity sits: inside which inserts.
#[derive(Clone)]
struct Context {
    /// The effective layer of the innermost insert: entities on layer "0"
    /// inside a block take it.
    insert_layer: Option<String>,
    /// The resolved color of the innermost insert, for ByBlock.
    insert_color: Option<Color>,
    /// The resolved linetype of the innermost insert, for ByBlock.
    insert_linetype: Option<LineStyle>,
    /// Block names being expanded, outermost first, to stop cycles.
    blocks: Vec<String>,
    /// Where the innermost block places its contents, when not where they
    /// are: an ACIS body inside it is drawn from its own data, its points
    /// moved, rather than its ACIS rewritten.
    placement: Option<Transform>,
    /// Whether what is drawn is part of an annotation, which its scale has
    /// placed already.
    annotated: bool,
}

impl Document {
    /// Exact visible XYZ reference points of candidate entities, in caller order.
    /// Blocks use their full placements and effective layers; unsupported
    /// entities contribute no invented or tessellated reference points.
    pub fn reference_points3(
        &self,
        ids: &[EntityId],
    ) -> Vec<(arq_geometry::snap::SnapKind, Point3)> {
        let painter = Painter {
            references: Some(RefCell::default()),
            ..Painter::new(self)
        };
        for &id in ids {
            if let Some(entity) = self.cad().get_entity(handle(id)) {
                painter.emit(entity, &Context::top(), &mut Vec::new());
            }
        }
        painter.references.unwrap().into_inner()
    }

    /// The object snaps entity `id` gives as a whole, in world coordinates:
    /// Insertion and Geometric center (milestone 02.16). Empty for an
    /// unknown id.
    pub fn object_points3(&self, id: EntityId) -> Vec<(arq_geometry::snap::SnapKind, Point3)> {
        self.cad()
            .get_entity(handle(id))
            .map(crate::references::object_points)
            .unwrap_or_default()
    }

    /// What to draw for one entity, visible parts only; `None` if no entity
    /// has this id. Empty when it is hidden (off or frozen layer, invisible
    /// flag) or has nothing to draw (a viewport, an infinite line).
    pub fn drawing(&self, id: EntityId) -> Option<Vec<DrawItem>> {
        let entity = self.cad().get_entity(handle(id))?;
        Some(self.drawing_as(entity))
    }

    /// What `entity` draws, in the drawing or as it was in it.
    pub(crate) fn drawing_as(&self, entity: &EntityType) -> Vec<DrawItem> {
        let mut out = Vec::new();
        Painter::new(self).emit(entity, &Context::top(), &mut out);
        out
    }

    /// The box around everything a block reference, a dimension or a
    /// polyline draws, as if every layer were on and thawed: the codec
    /// knows only the insertion point or the vertices. `None` when it draws
    /// nothing.
    pub(crate) fn drawn_extent(&self, entity: &EntityType) -> Option<Bounds2> {
        let painter = Painter {
            every_layer: true,
            box_only: true,
            ..Painter::seeing(self, &Sight::default())
        };
        let mut out = Vec::new();
        painter.emit(entity, &Context::top(), &mut out);
        out.into_iter()
            .map(|item| item.shape.bounds())
            .reduce(|a, b| a.union(b))
    }

    /// What block `name` draws, as a reference at the origin would draw
    /// it, every layer shown: the picture of its preview in the Blocks
    /// palette (ADR 0025 D3). `None` unless INSERT can place it.
    pub fn block_drawing(&self, name: &str) -> Option<Vec<DrawItem>> {
        let info = self.block_info(name)?;
        Some(self.contents_drawing(&info.name))
    }

    /// What block record `name` draws, anonymous ones included, as a
    /// reference at the origin would draw it, every layer shown.
    pub(crate) fn contents_drawing(&self, name: &str) -> Vec<DrawItem> {
        let reference = EntityType::Insert(Insert::new(name, Vector3::new(0.0, 0.0, 0.0)));
        let painter = Painter {
            every_layer: true,
            ..Painter::seeing(self, &Sight::default())
        };
        let mut out = Vec::new();
        painter.emit(&reference, &Context::top(), &mut out);
        out
    }

    /// What `entity` draws, though it is not in the drawing (a preview).
    pub(crate) fn entity_drawing(&self, entity: &EntityType) -> Vec<DrawItem> {
        let mut out = Vec::new();
        Painter::new(self).emit(entity, &Context::top(), &mut out);
        out
    }

    /// As [`Self::entity_drawing`], each item with the style the entity is
    /// drawn in, its lineweight and transparency resolved: the entity's own
    /// says nothing of them outside the drawing.
    pub(crate) fn styled_drawing(&self, entity: &EntityType) -> Vec<DrawItem> {
        let (painter, ctx) = (Painter::new(self), Context::top());
        let mut out = Vec::new();
        painter.emit(entity, &ctx, &mut out);
        let layer = painter.effective_layer(entity, &ctx);
        let style = Shared::new(painter.resolve_linetype(entity, layer, &ctx));
        for item in &mut out {
            item.linetype.get_or_insert_with(|| style.clone());
        }
        out
    }

    /// What to draw for every entity in the current space, in drawing order.
    pub fn drawing_all(&self) -> Vec<(EntityId, Vec<DrawItem>)> {
        let painter = Painter::new(self);
        self.entities_in(self.current_space())
            .map(|e| {
                let mut out = Vec::new();
                painter.emit(e, &Context::top(), &mut out);
                (e.as_entity().handle().value(), out)
            })
            .collect()
    }

    /// What every entity of the space `sight` is of draws, in drawing
    /// order, each with its own style ([`Self::styles_in`]): in one walk,
    /// for a viewport's scene.
    pub fn drawing_all_with_styles(&self, sight: &Sight) -> Vec<(EntityStyle<'_>, Vec<DrawItem>)> {
        let painter = Painter::seeing(self, sight);
        self.entities_in(sight.space)
            .map(|e| {
                let mut out = Vec::new();
                painter.emit(e, &Context::top(), &mut out);
                (crate::entities::entity_style(e), out)
            })
            .collect()
    }

    /// [`Self::drawing`], as `sight` shows it (ADR 0072 D8).
    pub fn drawing_seen(&self, id: EntityId, sight: &Sight) -> Option<Vec<DrawItem>> {
        let entity = self.cad().get_entity(handle(id))?;
        let mut out = Vec::new();
        Painter::seeing(self, sight).emit(entity, &Context::top(), &mut out);
        Some(out)
    }

    /// [`Self::space_drawing`], as `sight` shows it.
    pub fn space_drawing_seen(&self, id: EntityId, sight: &Sight) -> Option<Vec<SpaceItem>> {
        let entity = self.cad().get_entity(handle(id))?;
        Some(Painter::seeing(self, sight).in_space().space_of(entity))
    }

    /// [`Self::shaded`], as `sight` shows it.
    pub fn shaded_seen(&self, id: EntityId, sight: &Sight) -> Option<crate::faces::Shaded> {
        let entity = self.cad().get_entity(handle(id))?;
        Some(Painter::seeing(self, sight).shaded().shaded_of(entity))
    }

    /// What one entity draws placed in space (ADR 0030), visible parts
    /// only; `None` if no entity has this id.
    pub fn space_drawing(&self, id: EntityId) -> Option<Vec<SpaceItem>> {
        let entity = self.cad().get_entity(handle(id))?;
        Some(Painter::new(self).in_space().space_of(entity))
    }

    /// What the entities `ids` draw placed in space, each visible part,
    /// in the order of `ids`; an unknown id draws nothing. One painter for
    /// all: the layer table is read once (Apparent intersection's
    /// candidates, milestone 02.16).
    pub fn space_drawing_of(&self, ids: &[EntityId]) -> Vec<SpaceItem> {
        let painter = Painter::new(self).in_space();
        ids.iter()
            .filter_map(|&id| self.cad().get_entity(handle(id)))
            .flat_map(|entity| painter.space_of(entity))
            .collect()
    }

    /// What every entity of the space `sight` is of draws placed in space,
    /// in drawing order.
    pub fn space_drawing_all(&self, sight: &Sight) -> Vec<(EntityId, Vec<SpaceItem>)> {
        let painter = Painter::seeing(self, sight).in_space();
        self.entities_in(sight.space)
            .map(|e| (e.as_entity().handle().value(), painter.space_of(e)))
            .collect()
    }

    /// What every entity of the space `sight` is of draws placed in space
    /// and the faces it shows, in drawing order, for the shaded visual
    /// styles (ADR 0057).
    pub fn shaded_all(&self, sight: &Sight) -> Vec<(EntityId, crate::faces::Shaded)> {
        let painter = Painter::seeing(self, sight).shaded();
        self.entities_in(sight.space)
            .map(|e| (e.as_entity().handle().value(), painter.shaded_of(e)))
            .collect()
    }

    /// What one entity draws placed in space and the faces it shows, as
    /// [`Document::shaded_all`]; `None` if no entity has this id.
    pub fn shaded(&self, id: EntityId) -> Option<crate::faces::Shaded> {
        let entity = self.cad().get_entity(handle(id))?;
        Some(Painter::new(self).shaded().shaded_of(entity))
    }

    /// What to draw for model-space entities selected by a caller's broad
    /// phase, preserving the order of `ids`.
    pub(crate) fn drawing_entities(&self, ids: &[EntityId]) -> Vec<(EntityId, Vec<DrawItem>)> {
        let painter = Painter::new(self);
        ids.iter()
            .filter_map(|&id| {
                let entity = self.cad().get_entity(handle(id))?;
                let mut out = Vec::new();
                painter.emit(entity, &Context::top(), &mut out);
                Some((id, out))
            })
            .collect()
    }
}

impl Context {
    fn top() -> Self {
        Self {
            insert_layer: None,
            insert_color: None,
            insert_linetype: None,
            blocks: Vec::new(),
            placement: None,
            annotated: false,
        }
    }
}

impl<'a> Painter<'a> {
    /// One that sees the drawing as the current space does. What is not
    /// seen there is not picked nor snapped to.
    fn new(doc: &'a Document) -> Self {
        Self::seeing(doc, &doc.current_sight())
    }

    /// A painter to which the layers look, and the annotations are, as
    /// `sight` says.
    fn seeing(doc: &'a Document, sight: &Sight) -> Self {
        let all = doc.layers_seen(&sight.layers);
        let layer_linetypes = all
            .iter()
            .map(|l| {
                let style = (
                    Shared::from(l.linetype()),
                    l.drawn_lineweight(),
                    l.drawn_transparency(),
                );
                (l.name().to_uppercase(), style)
            })
            .collect();
        let layers = all
            .into_iter()
            .map(|l| {
                let style = LayerStyle {
                    // Not plotted is as off: a block's contents on other
                    // layers are.
                    shown: l.is_visible() && (!sight.plotted || l.reaches_paper()),
                    frozen: l.is_frozen(),
                    color: l.color(),
                };
                (l.name().to_uppercase(), style)
            })
            .collect();
        Self {
            doc,
            annotations: sight.annotations,
            layers,
            layer_linetypes,
            last_layer: RefCell::default(),
            plotted: sight.plotted,
            every_layer: false,
            space: None,
            faces: None,
            faces_given: std::cell::Cell::new(false),
            faced: RefCell::default(),
            references: None,
            box_only: false,
            part: false,
        }
    }

    /// Another that draws in plan as this one does, for a part of a block.
    fn for_part(&self) -> Self {
        Self {
            doc: self.doc,
            annotations: self.annotations,
            layers: self.layers.clone(),
            layer_linetypes: self.layer_linetypes.clone(),
            last_layer: RefCell::default(),
            plotted: self.plotted,
            every_layer: self.every_layer,
            space: None,
            faces: None,
            faces_given: std::cell::Cell::new(false),
            faced: RefCell::default(),
            references: None,
            box_only: self.box_only,
            part: true,
        }
    }

    /// This painter placing what it draws in space.
    fn in_space(self) -> Self {
        Self {
            space: Some(RefCell::default()),
            ..self
        }
    }

    /// This painter placing what it draws in space, and gathering faces
    /// for the shaded visual styles.
    fn shaded(self) -> Self {
        Self {
            faces: Some(RefCell::default()),
            ..self.in_space()
        }
    }

    /// What `e` draws placed in space and the faces it shows; its lines
    /// alone unless gathering faces.
    fn shaded_of(&self, e: &EntityType) -> crate::faces::Shaded {
        let lines = self.space_of(e);
        let faces = self.faces.as_ref().map(RefCell::take).unwrap_or_default();
        let mut faced = vec![false; lines.len()];
        for range in self.faced.take() {
            faced[range].fill(true);
        }
        crate::faces::Shaded {
            lines,
            faced,
            faces,
        }
    }

    /// The faces `e` shows in the shaded styles, placed where its block
    /// puts it; `None` for what is drawn by its lines.
    fn faces_of(&self, e: &EntityType, ctx: &Context) -> Option<Shared<crate::faces::Faces>> {
        let faces = if crate::acis::is_body(e) {
            self.doc.meshes.get(e)?
        } else {
            Shared::new(crate::faces::faces_of(e)?)
        };
        Some(match &ctx.placement {
            Some(t) if crate::acis::is_body(e) => Shared::new(faces.placed(t)),
            _ => faces,
        })
    }

    /// What `e` draws placed in space; nothing unless painting in space.
    fn space_of(&self, e: &EntityType) -> Vec<SpaceItem> {
        let mut plan = Vec::new();
        self.emit(e, &Context::top(), &mut plan);
        self.space.as_ref().map(RefCell::take).unwrap_or_default()
    }

    fn style(&self, layer: &str) -> LayerStyle {
        let cached = match &*self.last_layer.borrow() {
            Some((name, style)) if name == layer => Some(*style),
            _ => None,
        };
        let style = cached.unwrap_or_else(|| {
            let style = self.layer_style(layer);
            *self.last_layer.borrow_mut() = Some((layer.to_owned(), style));
            style
        });
        if self.every_layer {
            LayerStyle {
                shown: true,
                frozen: false,
                ..style
            }
        } else {
            style
        }
    }

    /// The style of `layer`, matched in upper case; a layer not in the
    /// table is shown, thawed and in color 7.
    fn layer_style(&self, layer: &str) -> LayerStyle {
        // Most names are ASCII with no lower-case letter, already their own
        // key: no copy for those.
        let found = if layer
            .bytes()
            .all(|b| b.is_ascii() && !b.is_ascii_lowercase())
        {
            self.layers.get(layer)
        } else {
            self.layers.get(&layer.to_uppercase())
        };
        found.copied().unwrap_or(LayerStyle {
            shown: true,
            frozen: false,
            color: DEFAULT_COLOR,
        })
    }

    /// The layer an entity is drawn on: inside a block, layer "0" means the
    /// insert's layer.
    fn effective_layer<'e>(&self, e: &'e EntityType, ctx: &'e Context) -> &'e str {
        let own = e.as_entity().layer();
        match &ctx.insert_layer {
            Some(outer) if own == "0" => outer,
            _ => own,
        }
    }

    /// The concrete color of an entity on `layer`.
    fn resolve_color(&self, raw: Color, layer: &str, ctx: &Context) -> Color {
        match raw {
            Color::ByLayer => self.style(layer).color,
            Color::ByBlock => ctx.insert_color.unwrap_or(DEFAULT_COLOR),
            Color::None => DEFAULT_COLOR,
            concrete => concrete,
        }
    }

    /// The linetype, lineweight and transparency `e` is drawn with, as seen
    /// on `layer` inside `ctx`: each its own, its layer's when ByLayer, the
    /// insert's when ByBlock (ADR 0047 D2 for the lineweight, ADR 0048 D2
    /// for the transparency).
    fn resolve_linetype(&self, e: &EntityType, layer: &str, ctx: &Context) -> LineStyle {
        let common = e.as_entity().common();
        let own = common.linetype.as_str();
        // As in `layer_style`: an upper-case ASCII name is its own key.
        let on_layer = if layer
            .bytes()
            .all(|b| b.is_ascii() && !b.is_ascii_lowercase())
        {
            self.layer_linetypes.get(layer)
        } else {
            self.layer_linetypes.get(&layer.to_uppercase())
        };
        let lineweight = LineweightSetting::from_codec(common.line_weight).resolve(
            on_layer.map_or(Lineweight::Default, |(_, lineweight, _)| *lineweight),
            ctx.insert_linetype.as_ref().map(|l| l.lineweight),
        );
        let transparency = TransparencySetting::from_codec(common.transparency).resolve(
            on_layer.map_or(Transparency::OPAQUE, |(_, _, transparency)| *transparency),
            ctx.insert_linetype.as_ref().map(|l| l.transparency),
        );
        let name: Shared<str> = if own.is_empty() || own.eq_ignore_ascii_case("ByLayer") {
            on_layer.map_or_else(|| "Continuous".into(), |(name, _, _)| name.clone())
        } else if own.eq_ignore_ascii_case("ByBlock") {
            ctx.insert_linetype
                .as_ref()
                .map_or_else(|| "Continuous".into(), |l| l.name.clone())
        } else {
            own.into()
        };
        let scale = common.linetype_scale;
        LineStyle {
            name,
            scale: if scale.is_finite() && scale > 0.0 {
                scale
            } else {
                1.0
            },
            lineweight,
            transparency,
            layer: self.plotted.then(|| layer.into()),
            plotted: None,
        }
    }

    /// Adds what to draw for `e`, at the scale annotations are seen at.
    fn emit(&self, e: &EntityType, ctx: &Context, out: &mut Vec<DrawItem>) {
        self.emit_annotation(e, ctx, out, |e, ctx, out| self.emit_seen(e, ctx, out));
    }

    /// Has `draw` draw `e` as it is seen at its scale, dimmed if it lacks
    /// it, or not at all.
    fn emit_annotation(
        &self,
        e: &EntityType,
        ctx: &Context,
        out: &mut Vec<DrawItem>,
        draw: impl Fn(&EntityType, &Context, &mut Vec<DrawItem>),
    ) {
        let sight = self.annotations.as_ref().filter(|_| {
            // Most objects have no such dictionary: no more is asked.
            !ctx.annotated && e.common().xdictionary_handle.is_some()
        });
        let Some(seen) = sight.and_then(|sight| self.doc.annotation_seen(e, sight)) else {
            return draw(e, ctx, out);
        };
        let Seen::There(there, dimmed) = seen else {
            return;
        };
        let start = out.len();
        let ctx = Context {
            annotated: true,
            ..ctx.clone()
        };
        draw(there.as_deref().unwrap_or(e), &ctx, out);
        if dimmed {
            dim(&mut out[start..]);
        }
    }

    /// Adds what to draw for `e` by its own data.
    fn emit_seen(&self, e: &EntityType, ctx: &Context, out: &mut Vec<DrawItem>) {
        if e.as_entity().is_invisible() || ctx.blocks.len() > MAX_DEPTH {
            return;
        }
        let layer = self.effective_layer(e, ctx);
        let style = self.style(layer);
        // A frozen layer hides everything on it, a block's contents included.
        // An off layer hides only what is drawn on it: inside a block on an
        // off layer, entities on layer "0" take that layer and hide, the rest
        // stay visible (as AutoCAD does).
        let block_reference = matches!(
            e,
            EntityType::Insert(_) | EntityType::Dimension(_) | EntityType::Table(_)
        );
        if style.frozen || (!style.shown && !block_reference) {
            return;
        }
        if let Some(references) = &self.references
            && !matches!(e, EntityType::Insert(_) | EntityType::Table(_))
        {
            let points = crate::references::points(e)
                .into_iter()
                .filter_map(|(kind, p)| {
                    let v = Vector3::new(p.x(), p.y(), p.z());
                    let q = ctx.placement.map_or(v, |t| t.apply(v));
                    point3(q).map(|p| (kind, p))
                });
            references.borrow_mut().extend(points);
            return;
        }
        let color = self.resolve_color(color_from_codec(e.as_entity().color()), layer, ctx);
        if let Some(faces) = &self.faces
            && !self.faces_given.get()
            && let Some(found) = self.faces_of(e, ctx)
        {
            faces.borrow_mut().push(crate::faces::FaceItem {
                faces: found,
                color,
            });
            let placed = || self.space.as_ref().map_or(0, |s| s.borrow().len());
            let from = placed();
            self.faces_given.set(true);
            self.emit_lines(e, ctx, out, layer, color);
            self.faces_given.set(false);
            self.faced.borrow_mut().push(from..placed());
            return;
        }
        self.emit_lines(e, ctx, out, layer, color);
    }

    /// What `e` draws as lines, on `layer` in `color`: in plan into `out`,
    /// or placed in space.
    fn emit_lines(
        &self,
        e: &EntityType,
        ctx: &Context,
        out: &mut Vec<DrawItem>,
        layer: &str,
        color: Color,
    ) {
        if let Some(space) = &self.space
            && let Some(paths) = self.own_points(e, ctx)
        {
            let items = paths.into_iter().map(|path| SpaceItem {
                path,
                color,
                text_box: false,
            });
            space.borrow_mut().extend(items);
            return;
        }
        // In space, what this entity itself draws in plan is raised to its
        // plane; what it holds (a block, its parts) was placed already.
        let start = out.len();
        let space_start = self.space.as_ref().map_or(0, |s| s.borrow().len());
        let mut push = |shape| {
            out.push(DrawItem {
                shape,
                color,
                linetype: None,
                run: None,
            })
        };

        match e {
            EntityType::Line(l) => {
                let (a, b) = ((l.start.x, l.start.y), (l.end.x, l.end.y));
                if let Some(shape) = segment(a, b) {
                    push(shape);
                }
            }
            EntityType::Circle(_) | EntityType::Arc(_) => match plan_of(e) {
                Some(plan) => push(match plan.geometry() {
                    arq_geometry::Geometry2::Circle(c) => Shape::Circle(c),
                    arq_geometry::Geometry2::Arc(a) => Shape::Arc(a),
                    arq_geometry::Geometry2::Line(l) => Shape::Line(l),
                    arq_geometry::Geometry2::Ellipse(e) => Shape::Ellipse(e),
                    arq_geometry::Geometry2::Spline(s) => Shape::Spline(s),
                }),
                // On a tilted plane: as it is seen from above, its points
                // projected, edge-on a line when the plane stands upright.
                None => outline_tilted(e, color, out),
            },
            EntityType::Point(p) => {
                if let Ok(at) = Point2::new(p.location.x, p.location.y) {
                    let (mode, size) = self.doc.point_style();
                    push(Shape::Marker(crate::point_style::Marker {
                        at,
                        mode,
                        size: crate::point_style::marker_size(size),
                    }));
                }
            }
            EntityType::Text(_)
            | EntityType::MText(_)
            | EntityType::AttributeEntity(_)
            | EntityType::AttributeDefinition(_) => match text_layout(e) {
                Some(laid) => {
                    push(Shape::Text(laid.bounds));
                    for (a, b) in laid.strokes {
                        push(match Line::new(a, b) {
                            Ok(line) => Shape::Line(line),
                            Err(_) => Shape::Point(a),
                        });
                    }
                }
                // On a tilted plane, or with no usable height: its box.
                None => {
                    if let Some(b) = codec_bounds(e) {
                        push(Shape::Text(b));
                    }
                }
            },
            EntityType::LwPolyline(p) => {
                // Its curves, as the codec breaks it down; then the band its
                // width covers (ADR 0038). With PLINEGEN its linetype runs
                // on through the vertices, fitted to the whole polyline; else
                // each segment's starts and ends on a dash, as AutoCAD's.
                let parts = out.len();
                self.emit_parts(e, ctx, out, color);
                if p.plinegen {
                    join_run(&mut out[parts..]);
                }
                out.extend(polyline_band(p).into_iter().map(|t| DrawItem {
                    shape: Shape::Triangle(t),
                    color,
                    linetype: None,
                    run: None,
                }));
            }
            // Its sides, and what they enclose (ADR 0038).
            EntityType::Solid(s) => {
                self.emit_parts(e, ctx, out, color);
                out.extend(solid_fill(s).into_iter().map(|t| DrawItem {
                    shape: Shape::Triangle(t),
                    color,
                    linetype: None,
                    run: None,
                }));
            }
            EntityType::Ellipse(el) => outline_ellipse(el, color, out),
            EntityType::Spline(sp) => match plan_spline(sp) {
                Some(spline) => out.push(DrawItem {
                    shape: Shape::Spline(Shared::new(spline)),
                    color,
                    linetype: None,
                    run: None,
                }),
                // Out of the plan, or not one we read: as the codec draws it.
                None => self.emit_parts(e, ctx, out, color),
            },
            EntityType::Hatch(h) => self.outline_hatch(h, e, ctx, color, out),
            EntityType::Solid3D(_)
            | EntityType::Region(_)
            | EntityType::Body(_)
            | EntityType::Surface(_) => match self.doc.wireframes.get(e, self.isolines()) {
                Some(wire) => outline_body(&wire, ctx.placement.as_ref(), color, out),
                // Not translated yet: as the engine breaks it down.
                _ => match &ctx.placement {
                    None => self.emit_parts(e, ctx, out, color),
                    Some(t) => {
                        let mut moved = e.clone();
                        moved.apply_transform(t);
                        self.emit_parts(&moved, ctx, out, color);
                    }
                },
            },
            EntityType::Insert(ins) => self.expand_insert(ins, layer, color, ctx, out),
            // Its glyph, seen from above.
            EntityType::Light(light) => {
                use crate::light_glyph::PlanPiece;
                let pieces = self.light_glyph(light).map(|g| g.plan());
                for piece in pieces.into_iter().flatten() {
                    match piece {
                        PlanPiece::Circle { center, radius } => {
                            let circle = Point2::new(center.x, center.y)
                                .and_then(|c| Circle::new(c, radius));
                            if let Ok(circle) = circle {
                                push(Shape::Circle(circle));
                            }
                        }
                        PlanPiece::Path(path) => {
                            for pair in path.windows(2) {
                                let (a, b) = ((pair[0].x, pair[0].y), (pair[1].x, pair[1].y));
                                if let Some(shape @ Shape::Line(_)) = segment(a, b) {
                                    push(shape);
                                }
                            }
                        }
                    }
                }
            }
            EntityType::Dimension(dim) => {
                // AutoCAD stores what it drew in an anonymous block, in
                // world coordinates; draw that, or decompose without one.
                let name = &dim.base().block_name;
                if !name.is_empty() && self.doc.cad().block_records.get(name).is_some() {
                    let linetype = self.resolve_linetype(e, layer, ctx);
                    self.expand_block(
                        name,
                        &Transform::identity(),
                        layer,
                        color,
                        &linetype,
                        ctx,
                        out,
                    );
                } else if crate::dimension_block::is_constraint(self.doc.cad(), e) {
                    // A dimensional constraint: decomposed as before, until
                    // 2D constraints are made (ADR 0059, 2026-12-14).
                    self.emit_parts(e, ctx, out, color);
                } else if let Some(parts) = crate::dimension_block::generate(
                    self.doc.cad(),
                    dim,
                    &e.as_entity().common().layer,
                ) {
                    // None stored: drawn as our generator makes its block
                    // (ADR 0059 D2), nothing written.
                    let linetype = self.resolve_linetype(e, layer, ctx);
                    let name = format!("*D:{}", e.as_entity().handle().value());
                    self.expand_entities(
                        &name,
                        parts.iter(),
                        &Transform::identity(),
                        layer,
                        color,
                        &linetype,
                        ctx,
                        out,
                    );
                } else {
                    self.emit_parts(e, ctx, out, color);
                }
            }
            // AutoCAD stores what it drew of a table in an anonymous block
            // too, in the table's own coordinates (ADR 0069 D1). One stored
            // with none is drawn as ours makes it (D2), nothing written; what
            // ours cannot make is decomposed.
            EntityType::Table(table) => {
                let cad = self.doc.cad();
                if let Some(record) = crate::tables::drawn_block(cad, table) {
                    let placed = crate::tables::placement(cad, table, record);
                    let t = ctx.placement.map_or(placed, |outer| placed.then(&outer));
                    let linetype = self.resolve_linetype(e, layer, ctx);
                    self.expand_block(&record.name, &t, layer, color, &linetype, ctx, out);
                } else if let Some((parts, placed)) = crate::tables::made_parts(self.doc, table) {
                    let t = ctx.placement.map_or(placed, |outer| placed.then(&outer));
                    let linetype = self.resolve_linetype(e, layer, ctx);
                    let name = format!("*T:{}", e.as_entity().handle().value());
                    self.expand_entities(
                        &name,
                        parts.iter(),
                        &t,
                        layer,
                        color,
                        &linetype,
                        ctx,
                        out,
                    );
                } else if self.references.is_none() {
                    match &ctx.placement {
                        Some(outer) => {
                            let mut moved = e.clone();
                            moved.apply_transform(outer);
                            self.emit_parts(&moved, ctx, out, color);
                        }
                        None => self.emit_parts(e, ctx, out, color),
                    }
                }
            }
            // A window's edge on the paper; one clipped to a shape has that
            // object for its edge (ADR 0072 D4).
            EntityType::Viewport(v) => {
                if v.clip_boundary_handle.is_null() && self.doc.is_window(v) {
                    for shape in frame(v) {
                        push(shape);
                    }
                }
            }
            // Nothing to draw in plan.
            EntityType::XLine(_)
            | EntityType::Ray(_)
            | EntityType::Block(_)
            | EntityType::BlockEnd(_)
            | EntityType::Seqend(_) => {}
            _ => self.emit_parts(e, ctx, out, color),
        }
        // Inside a block, what this entity drew keeps its own linetype; what
        // its contents drew has theirs already.
        if !ctx.blocks.is_empty() && out.len() > start {
            // One for all its items, as small to keep as a pointer.
            let linetype = Shared::new(self.resolve_linetype(e, layer, ctx));
            for item in &mut out[start..] {
                if item.linetype.is_none() {
                    item.linetype = Some(Shared::clone(&linetype));
                }
            }
        }
        if let Some(space) = &self.space {
            let z = plane_z(e);
            let items = out.drain(start..).filter_map(|item| raised(item, z));
            let mut space = space.borrow_mut();
            space.extend(items);
            // Its parts reached space their own way; the walls follow all.
            if let EntityType::LwPolyline(p) = e {
                let walls = polyline_walls(p, &space[space_start..], color);
                space.extend(walls);
            }
            if let EntityType::Text(t) = e {
                let walls = text_walls(t, &space[space_start..], color);
                space.extend(walls);
            }
        }
    }

    /// The polylines of `e` in space from its own 3D points, when it has
    /// them: a line may slope, a circle, arc or ellipse may lie on any
    /// plane, a solid is drawn by its edges and isolines (ADR 0024 step 2).
    /// `None` for what is drawn by its plan shapes.
    fn own_points(&self, e: &EntityType, ctx: &Context) -> Option<Vec<SpacePath>> {
        let paths: Vec<SpacePath> = match e {
            // With a thickness, each drawn again that far along its normal,
            // an edge up from its ends (ADR 0030 D1, as ADR 0038 D4 draws a
            // polyline's).
            EntityType::Line(l) => {
                let path: Vec<Point3> = [l.start, l.end].into_iter().filter_map(point3).collect();
                let posts = path.clone();
                thickened(vec![SpacePath::Points(path)], l.normal, l.thickness, &posts)
            }
            EntityType::Point(p) => {
                let at: Vec<Point3> = point3(p.location).into_iter().collect();
                // A point with a thickness is a line up from it.
                thickened(
                    vec![SpacePath::Points(at.clone())],
                    p.normal,
                    p.thickness,
                    &at,
                )
                .into_iter()
                .filter(|path| {
                    p.thickness == 0.0 || matches!(path, SpacePath::Points(q) if q.len() == 2)
                })
                .collect()
            }
            EntityType::Circle(c) => {
                let Some(conic) = ocs_conic(c.normal, c.center, c.radius, 0.0, TAU) else {
                    return Some(Vec::new());
                };
                // Edges up as many as the drawing's ISOLINES, as a solid
                // cylinder's (at least four).
                let n = self.isolines().max(4);
                let posts: Vec<Point3> = (0..n)
                    .map(|k| conic.point_at(TAU * k as f64 / n as f64))
                    .collect();
                thickened(vec![conic_path(conic)], c.normal, c.thickness, &posts)
            }
            EntityType::Arc(a) => {
                let mut end = a.end_angle;
                while end <= a.start_angle {
                    end += TAU;
                }
                let Some(conic) = ocs_conic(a.normal, a.center, a.radius, a.start_angle, end)
                else {
                    return Some(Vec::new());
                };
                let posts = [
                    conic.point_at(conic.start),
                    conic.point_at(conic.start + conic.sweep),
                ];
                thickened(vec![conic_path(conic)], a.normal, a.thickness, &posts)
            }
            EntityType::Ellipse(el) => ellipse_conic(el).map(conic_path).into_iter().collect(),
            EntityType::Solid3D(_)
            | EntityType::Region(_)
            | EntityType::Body(_)
            | EntityType::Surface(_) => {
                let wire = self.doc.wireframes.get(e, self.isolines())?;
                let place = |p: &Point3| {
                    let v = Vector3::new(p.x(), p.y(), p.z());
                    point3(ctx.placement.map_or(v, |t| t.apply(v)))
                };
                wire.edges
                    .iter()
                    .chain(&wire.isolines)
                    .map(|line| SpacePath::Points(line.iter().filter_map(place).collect()))
                    .collect()
            }
            EntityType::Light(light) => self
                .light_glyph(light)
                .map(|g| g.paths())
                .unwrap_or_default()
                .into_iter()
                .map(|path| SpacePath::Points(path.into_iter().filter_map(point3).collect()))
                .collect(),
            _ => return None,
        };
        Some(paths.into_iter().filter(|p| !p.is_empty()).collect())
    }

    /// A light's glyph (`light_glyph.rs`), as the drawing's
    /// LIGHTGLYPHDISPLAY and units say.
    fn light_glyph(&self, light: &acadrust::entities::Light) -> Option<crate::light_glyph::Glyph> {
        let size = crate::light_glyph::glyph_size(self.doc.millimetres_per_unit());
        let shown = self.doc.cad().header.light_glyph_display != 0;
        crate::light_glyph::glyph(light, shown, size)
    }

    /// The drawing's ISOLINES, the lines drawn on each curved face of a
    /// solid (0 to 64).
    fn isolines(&self) -> usize {
        usize::try_from(self.doc.cad().header.isolines.clamp(0, 64)).unwrap_or(4)
    }

    /// A hatch: in plan, the area it fills, solid or with its pattern, and
    /// the curves of its boundary, which are not drawn but picked and
    /// snapped to (ADR 0070 D3). A gradient (delivery 3b), an MPOLYGON, one
    /// with no pattern to draw, and any of them in space, by its boundary.
    /// Each edge becomes a codec curve in world coordinates (a polyline
    /// edge keeps the hatch's OCS), drawn like the hatch itself.
    fn outline_hatch(
        &self,
        h: &Hatch,
        e: &EntityType,
        ctx: &Context,
        color: Color,
        out: &mut Vec<DrawItem>,
    ) {
        let Some(n) = plan_normal(h.normal.x, h.normal.y, h.normal.z) else {
            return self.placeholder(e, color, out);
        };
        let paths = boundary_parts(h, n);
        if paths.iter().all(Vec::is_empty) {
            return self.placeholder(e, color, out);
        }
        let shaded = h.gradient_color.enabled && !h.is_mpolygon;
        let lines = if h.is_solid || h.is_mpolygon || shaded {
            Vec::new()
        } else {
            families_of(h, n)
        };
        let solid = h.is_solid && !h.is_mpolygon && !shaded;
        let layer = self.effective_layer(e, ctx);
        let resolved = |raw| self.resolve_color(raw, layer, ctx);
        let whole = self.space.is_none() && (solid || shaded || !lines.is_empty());
        let start = out.len();
        let mut loops = Vec::new();
        for parts in &paths {
            let drawn = out.len();
            for part in parts {
                self.emit(part, ctx, out);
            }
            if whole {
                let curves: Vec<Geometry2> = out[drawn..]
                    .iter()
                    .filter_map(|i| i.shape.curve())
                    .collect();
                loops.extend(loops_of(&curves));
            }
        }
        let Some(area) = HatchArea::new(loops, islands_of(h)) else {
            return;
        };
        for item in &mut out[start..] {
            if let Some(curve) = item.shape.curve() {
                item.shape = Shape::Edge(curve);
            }
        }
        let area = Shared::new(area);
        let item = |shape, color| DrawItem {
            shape,
            color,
            linetype: None,
            run: None,
        };
        if !shaded && !solid {
            // Under its pattern, in a color of its own.
            if let Some(background) = background_of(h) {
                let mut fill = item(Shape::Fill(area.clone()), resolved(background));
                // As transparent as it says, when it is apart from the lines.
                fill.linetype = background_transparency_of(h).map(|transparency| {
                    Shared::new(LineStyle {
                        transparency,
                        ..self.resolve_linetype(e, layer, ctx)
                    })
                });
                out.push(fill);
            }
            out.push(item(
                Shape::Pattern(Shared::new(HatchPattern { area, lines })),
                color,
            ));
            return;
        }
        let colors = colors_of(h).filter(|_| shaded);
        let gradient = colors.and_then(|colors| {
            Some(GradientFill {
                gradient: HatchGradient::new(area.clone(), gradient_of(h, n))?,
                colors: colors.map(resolved),
            })
        });
        let shape = match gradient {
            Some(fill) => Shape::Gradient(Shared::new(fill)),
            None => Shape::Fill(area),
        };
        out.push(item(shape, color));
    }

    /// Draws the pieces the codec breaks `e` into, or its box if none.
    fn emit_parts(&self, e: &EntityType, ctx: &Context, out: &mut Vec<DrawItem>, color: Color) {
        // The codec explodes as AutoCAD does, keeping whole what AutoCAD
        // keeps whole (ELLIPSE, SPLINE, 3DFACE…); its `flatten` still breaks
        // those into primitives.
        let mut parts = e.explode();
        if parts.is_empty() {
            parts = e.flatten();
        }
        // A polyline's pieces take its thickness; its walls are drawn once,
        // for the whole polyline (ADR 0038 D4), not again for each piece.
        if matches!(e, EntityType::LwPolyline(_)) {
            for part in &mut parts {
                match part {
                    EntityType::Line(l) => l.thickness = 0.0,
                    EntityType::Arc(a) => a.thickness = 0.0,
                    _ => {}
                }
            }
        }
        if parts.is_empty() {
            return self.placeholder(e, color, out);
        }
        let deeper = Context {
            blocks: {
                // Exploding counts toward the depth guard as well.
                let mut b = ctx.blocks.clone();
                b.push(String::new());
                b
            },
            ..ctx.clone()
        };
        for part in &parts {
            self.emit(part, &deeper, out);
        }
    }

    fn placeholder(&self, e: &EntityType, color: Color, out: &mut Vec<DrawItem>) {
        if let Some(b) = codec_bounds(e) {
            out.push(DrawItem {
                shape: Shape::Placeholder(b),
                color,
                linetype: None,
                run: None,
            });
        }
    }

    /// Draws a block reference: its block at each array position, then its
    /// attributes.
    fn expand_insert(
        &self,
        ins: &Insert,
        layer: &str,
        color: Color,
        ctx: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        let linetype = self.resolve_linetype(&EntityType::Insert(ins.clone()), layer, ctx);
        let Some(record) = self.doc.cad().block_records.get(&ins.block_name) else {
            return;
        };
        let base = record.base_point;
        for t in insert_copies(ins, base) {
            let t = if self.references.is_some() {
                ctx.placement.map_or(t, |outer| t.then(&outer))
            } else {
                t
            };
            if is_xref(record) {
                if self.style(layer).shown {
                    let label = record
                        .xref_path
                        .rsplit(['/', '\\'])
                        .find(|part| !part.is_empty())
                        .unwrap_or(&record.name);
                    xref_marker(label, base, &t, color, out);
                }
            } else {
                self.expand_block(&ins.block_name, &t, layer, color, &linetype, ctx, out);
            }
        }
        // Attribute values already sit in world coordinates.
        let inner = Context {
            insert_layer: Some(layer.to_owned()),
            insert_color: Some(color),
            insert_linetype: Some(linetype.clone()),
            ..ctx.clone()
        };
        for attribute in &ins.attributes {
            self.emit(&EntityType::AttributeEntity(attribute.clone()), &inner, out);
        }
    }

    /// Draws the entities of block `name` moved by `t`, as seen from an
    /// insert on `layer` with `color`.
    #[allow(clippy::too_many_arguments)]
    fn expand_block(
        &self,
        name: &str,
        t: &Transform,
        layer: &str,
        color: Color,
        linetype: &LineStyle,
        ctx: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        self.expand_entities(
            name,
            self.doc.cad().entities_in_block(name),
            t,
            layer,
            color,
            linetype,
            ctx,
            out,
        );
    }

    /// Draws `entities` as the contents of a block `name` placed by `t`.
    #[allow(clippy::too_many_arguments)]
    fn expand_entities<'e>(
        &self,
        name: &str,
        entities: impl IntoIterator<Item = &'e EntityType>,
        t: &Transform,
        layer: &str,
        color: Color,
        linetype: &LineStyle,
        ctx: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        if ctx.blocks.iter().any(|b| b.eq_ignore_ascii_case(name)) {
            return; // a block inside itself: stop
        }
        let mut blocks = ctx.blocks.clone();
        blocks.push(name.to_owned());
        let identity = is_identity(t);
        let inner = Context {
            insert_layer: Some(layer.to_owned()),
            insert_color: Some(color),
            insert_linetype: Some(linetype.clone()),
            blocks,
            placement: (!identity).then_some(*t),
            annotated: ctx.annotated,
        };
        let mut entities = entities.into_iter();
        self.expand_each(entities.by_ref().take(LEAST_PART), t, &inner, out);
        let rest: Vec<&EntityType> = entities.collect();
        let in_plan = self.space.is_none() && self.faces.is_none() && self.references.is_none();
        let parts = if in_plan && !self.part {
            (rest.len() / LEAST_PART).clamp(1, threads())
        } else {
            1
        };
        if parts == 1 {
            return self.expand_each(rest, t, &inner, out);
        }
        // Each thread is joined before this returns, and what they draw is
        // put in order: the same as drawn by one.
        let inner = &inner;
        let drawn = thread::scope(|scope| {
            let parts: Vec<_> = rest
                .chunks(rest.len().div_ceil(parts))
                .map(|part| {
                    let painter = self.for_part();
                    let draw = move || {
                        let mut out = Vec::new();
                        painter.expand_each(part.iter().copied(), t, inner, &mut out);
                        out
                    };
                    let thread = thread::Builder::new().stack_size(PART_STACK);
                    thread.spawn_scoped(scope, draw).expect("a thread")
                })
                .collect();
            let joined = parts.into_iter().map(ScopedJoinHandle::join);
            joined
                .map(|part| part.unwrap_or_else(|e| resume_unwind(e)))
                .collect::<Vec<_>>()
        });
        out.extend(drawn.into_iter().flatten());
    }

    /// Draws `children`, some of a block's contents, placed by `t`.
    fn expand_each<'e>(
        &self,
        children: impl IntoIterator<Item = &'e EntityType>,
        t: &Transform,
        inner: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        let from = out.len();
        for child in children {
            self.expand_entity(child, t, inner, out);
            if self.box_only && out.len() > from + 1 {
                let around = out.drain(from + 1..).map(|item| item.shape.bounds());
                let around = around.reduce(Bounds2::union).expect("one at least");
                let around = around.union(out[from].shape.bounds());
                out[from].shape = Shape::Placeholder(around);
            }
        }
    }

    /// Draws `child`, one of a block's contents, placed by `t`.
    fn expand_entity(
        &self,
        child: &EntityType,
        t: &Transform,
        inner: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        if matches!(child, EntityType::AttributeDefinition(_)) {
            return; // definitions are drawn through the insert's values
        }
        // As it is at its scale, and then placed.
        self.emit_annotation(child, inner, out, |child, inner, out| {
            self.place_entity(child, t, inner, out);
        });
    }

    fn place_entity(
        &self,
        child: &EntityType,
        t: &Transform,
        inner: &Context,
        out: &mut Vec<DrawItem>,
    ) {
        // What takes `placement` itself is not moved: a table's block
        // would not follow its rows and columns.
        let places_itself = matches!(child, EntityType::Table(_))
            || crate::acis::is_body(child)
            || self.references.is_some();
        if inner.placement.is_none() || places_itself {
            self.emit_seen(child, inner, out);
            return;
        }
        let mut moved = child.clone();
        if let EntityType::Hatch(hatch) = &mut moved {
            keep_upright(hatch, t);
        }
        moved.apply_transform(t);
        if let (EntityType::Hatch(own), EntityType::Hatch(placed)) = (child, &mut moved) {
            stretch_dashes(own, placed, t);
        }
        self.emit_seen(&moved, inner, out);
    }
}

/// Dims those of `items` that say how they are drawn; the others are as
/// their entity is.
fn dim(items: &mut [DrawItem]) {
    // As many share one: made once.
    let mut last: Option<(Shared<LineStyle>, Shared<LineStyle>)> = None;
    for style in items.iter_mut().filter_map(|i| i.linetype.as_mut()) {
        let dimmed = match &last {
            Some((own, dimmed)) if Shared::ptr_eq(own, style) => Shared::clone(dimmed),
            _ => {
                let mut dimmed = LineStyle::clone(style);
                dimmed.transparency = dimmed.transparency.dimmed();
                Shared::new(dimmed)
            }
        };
        last = Some((std::mem::replace(style, Shared::clone(&dimmed)), dimmed));
    }
}

/// Where a block reference places its block: from the block's `base`
/// point, one transform per copy (a MINSERT's rows times columns), each
/// scaled, offset in the array, turned, moved to the insertion point and
/// set in the reference's coordinate system.
pub(crate) fn insert_copies(ins: &Insert, base: Vector3) -> Vec<Transform> {
    let ocs = ocs_to_world(ins.normal);
    let mut copies = Vec::new();
    for row in 0..ins.row_count.max(1) {
        for column in 0..ins.column_count.max(1) {
            let offset = Vector3::new(
                f64::from(column) * ins.column_spacing,
                f64::from(row) * ins.row_spacing,
                0.0,
            );
            copies.push(
                Transform::from_translation(Vector3::new(-base.x, -base.y, -base.z))
                    .then(&Transform::from_scaling(Vector3::new(
                        ins.x_scale(),
                        ins.y_scale(),
                        ins.z_scale(),
                    )))
                    .then(&Transform::from_translation(offset))
                    .then(&Transform::from_rotation(
                        Vector3::new(0.0, 0.0, 1.0),
                        ins.rotation,
                    ))
                    .then(&Transform::from_translation(ins.insert_point))
                    .then(&ocs),
            );
        }
    }
    copies
}

/// Whether a block record is an external reference's: by its flags, as
/// AutoCAD tells. A plain block can still carry a path, the file it was
/// once made from (Autodesk's DesignCenter blocks keep one), and is drawn
/// as the block it is, never as a reference to that file.
pub(crate) fn is_xref(record: &acadrust::tables::BlockRecord) -> bool {
    record.flags.is_xref || record.flags.is_xref_overlay || record.flags.is_xref_unloaded
}

/// A derived filename label, never inserted into the persistent document.
/// Transform the strokes themselves so mirrored and nonuniform scales survive.
fn xref_marker(label: &str, base: Vector3, t: &Transform, color: Color, out: &mut Vec<DrawItem>) {
    use crate::text_layout::{HAlign, TextFrame, VAlign, layout};
    let frame = TextFrame {
        lines: vec![label.to_owned()],
        indents: Vec::new(),
        first: (0.0, 0.0),
        second: None,
        height: 1.0,
        rotation: 0.0,
        width_factor: 1.0,
        oblique: 0.0,
        h: HAlign::Left,
        v: VAlign::Baseline,
        backward: false,
        upside_down: false,
        normal: crate::ocs::PlanNormal::Up,
        wrap: None,
        bold: false,
        underline: false,
        strike: false,
        justified: false,
    };
    let Some(laid) = layout(&frame) else { return };
    let map = |p: Point2| {
        let q = t.apply(Vector3::new(base.x + p.x(), base.y + p.y(), base.z));
        (q.x, q.y)
    };
    let start = out.len();
    for (a, b) in laid.strokes {
        if let Some(shape) = segment(map(a), map(b)) {
            out.push(DrawItem {
                shape,
                color,
                linetype: None,
                run: None,
            });
        }
    }
    if let Some(bounds) = out[start..]
        .iter()
        .map(|i| i.shape.bounds())
        .reduce(Bounds2::union)
    {
        out.insert(
            start,
            DrawItem {
                shape: Shape::Text(bounds),
                color,
                linetype: None,
                run: None,
            },
        );
    }
}

/// The four sides of a viewport on its sheet.
fn frame(v: &acadrust::entities::Viewport) -> Vec<Shape> {
    let (x, y) = (v.width.abs() / 2.0, v.height.abs() / 2.0);
    let corners = [(-x, -y), (x, -y), (x, y), (-x, y)].map(|(dx, dy)| {
        // Each on its own, so the sides meet to the last bit.
        (v.center.x + dx, v.center.y + dy)
    });
    (0..4)
        .filter_map(|i| segment(corners[i], corners[(i + 1) % 4]))
        .collect()
}

/// A segment, or a point when both ends coincide.
fn segment(a: (f64, f64), b: (f64, f64)) -> Option<Shape> {
    let a = Point2::new(a.0, a.1).ok()?;
    let b = Point2::new(b.0, b.1).ok()?;
    Some(match Line::new(a, b) {
        Ok(line) => Shape::Line(line),
        Err(_) => Shape::Point(a),
    })
}

/// A spline lying in the plan, as the codec reads it to draw it: its
/// control points all at one height, its degree clamped below their count,
/// its knots when usable (else clamped uniform ones), its weights when it
/// is rational. One of fit points alone, as DWG keeps a spline made through
/// them, is the cubic through them that SPLINE makes, its fit points and
/// tangents in the plan. None for one out of the plan or that our geometry
/// refuses, drawn as before (ADR 0042).
pub(crate) fn plan_spline(sp: &Spline) -> Option<arq_geometry::Spline> {
    let (degree, points, weights, knots) = plan_spline_parts(sp)?;
    arq_geometry::Spline::new(degree, points, weights, knots, sp.flags.closed).ok()
}

/// Whether [`plan_spline`] reads `sp`, without drawing it.
pub(crate) fn spline_in_plan(sp: &Spline) -> bool {
    plan_spline_parts(sp).is_some_and(|(degree, points, weights, knots)| {
        arq_geometry::Spline::check(degree, &points, &weights, &knots).is_ok()
    })
}

/// The height a spline in the plan lies at: its control points', or its
/// fit points' when it keeps no control points.
pub(crate) fn spline_height(sp: &Spline) -> f64 {
    sp.control_points
        .first()
        .or(sp.fit_points.first())
        .map_or(0.0, |c| c.z)
}

/// Writes `g` into `sp` at height `z`, by its vertices: its control points,
/// knots, weights and flags. Its fit points, their knots method and its
/// tangents are dropped, as they no longer describe it (ADR 0043 D4); its
/// layer, color, normal and the rest are kept.
pub(crate) fn write_plan_spline(sp: &mut Spline, g: &arq_geometry::Spline, z: f64) {
    sp.degree = i32::try_from(g.degree()).expect("a spline's degree is at most 25");
    sp.knots = g.knots().to_vec();
    sp.control_points = g
        .points()
        .iter()
        .map(|p| Vector3::new(p.x(), p.y(), z))
        .collect();
    sp.weights = g.weights().to_vec();
    sp.flags.closed = g.is_closed();
    sp.flags.periodic = g.is_periodic();
    sp.flags.rational = !g.weights().is_empty();
    sp.flags.planar = true;
    sp.flags.linear = g.degree() == 1;
    sp.fit_points.clear();
    sp.begin_tangent = Vector3::ZERO;
    sp.end_tangent = Vector3::ZERO;
    sp.knot_parameterization = 0;
    sp.fit_tolerance = 0.0;
    // By its vertices now; DWG's closed bit as AutoCAD sets it.
    sp.dwg_flags1 &= !(1 | 4 | 8);
    if sp.flags.closed {
        sp.dwg_flags1 |= 4;
    }
    sp.dwg_scenario = None;
}

/// A spline's degree, control points in the plan, weights and knots.
type SplineParts = (usize, Vec<Point2>, Vec<f64>, Vec<f64>);

/// Whether `points` all lie at one height.
fn level(points: &[Vector3]) -> bool {
    let z = points.first().map_or(0.0, |c| c.z);
    points
        .iter()
        .all(|c| (c.z - z).abs() <= 1e-9 * (1.0 + z.abs()))
}

fn plan_spline_parts(sp: &Spline) -> Option<SplineParts> {
    let n = sp.control_points.len();
    if n < 2 {
        return fit_spline_parts(sp);
    }
    if !level(&sp.control_points) {
        return None;
    }
    let degree = usize::try_from(sp.degree)
        .unwrap_or(3)
        .max(1)
        .clamp(1, n - 1);
    let usable = sp.knots.len() == n + degree + 1 && sp.knots.windows(2).all(|w| w[1] >= w[0]);
    let knots = if usable {
        sp.knots.clone()
    } else {
        arq_geometry::Spline::clamped_knots(degree, n)
    };
    let points = sp
        .control_points
        .iter()
        .map(|c| Point2::new(c.x, c.y).ok())
        .collect::<Option<Vec<_>>>()?;
    let weights = if sp.weights.len() == n {
        sp.weights.clone()
    } else {
        Vec::new()
    };
    Some((degree, points, weights, knots))
}

/// What a spline of fit points alone is drawn by (ADR 0042 D4): its fit
/// points at one height, its tangents, zero when not given, in the plan.
fn fit_spline_parts(sp: &Spline) -> Option<SplineParts> {
    let fit = spline_fit(sp)?;
    let (points, knots) = fit.control().ok()?;
    Some((3, points, Vec::new(), knots))
}

/// The fit a spline keeps, when its fit points and tangents lie in the
/// plan; none for one without fit points.
pub(crate) fn spline_fit(sp: &Spline) -> Option<arq_geometry::SplineFit> {
    if sp.fit_points.len() < 2 || !level(&sp.fit_points) {
        return None;
    }
    let tangent = |t: Vector3| -> Option<Option<arq_geometry::Vector2>> {
        if t.x == 0.0 && t.y == 0.0 && t.z == 0.0 {
            return Some(None);
        }
        if t.z.abs() > 1e-9 * (t.x.hypot(t.y) + t.z.abs()) {
            return None;
        }
        arq_geometry::Vector2::new(t.x, t.y).ok().map(Some)
    };
    // A closed one runs on smoothly where it closes: tangents it may
    // keep are not used.
    let closed = sp.flags.closed;
    let (start, end) = if closed {
        (None, None)
    } else {
        (tangent(sp.begin_tangent)?, tangent(sp.end_tangent)?)
    };
    let points = sp
        .fit_points
        .iter()
        .map(|c| Point2::new(c.x, c.y).ok())
        .collect::<Option<Vec<_>>>()?;
    arq_geometry::SplineFit::new(
        points,
        arq_geometry::SplineKnots::from_code(sp.knot_parameterization),
        start,
        end,
        closed,
    )
    .ok()
}

/// An ellipse seen in plan: itself when it lies in the plan, else segments
/// between points on it.
/// A circle or arc on a tilted plane, seen from above: its points, those
/// it is drawn by in space, projected onto the plan.
fn outline_tilted(e: &EntityType, color: Color, out: &mut Vec<DrawItem>) {
    let points = match e {
        EntityType::Circle(c) => ocs_arc(c.normal, c.center, c.radius, 0.0, TAU),
        EntityType::Arc(a) => {
            let mut end = a.end_angle;
            while end <= a.start_angle {
                end += TAU;
            }
            ocs_arc(a.normal, a.center, a.radius, a.start_angle, end)
        }
        _ => return,
    };
    for pair in points.windows(2) {
        let (a, b) = (pair[0], pair[1]);
        if let Some(shape) = segment((a.x(), a.y()), (b.x(), b.y())) {
            out.push(DrawItem {
                shape,
                color,
                linetype: None,
                run: None,
            });
        }
    }
}

fn outline_ellipse(el: &Ellipse, color: Color, out: &mut Vec<DrawItem>) {
    if let Some(ellipse) = plan_ellipse(el) {
        out.push(DrawItem {
            shape: Shape::Ellipse(ellipse),
            color,
            linetype: None,
            run: None,
        });
        return;
    }
    for pair in ellipse_points(el).windows(2) {
        if let Some(shape) = segment((pair[0].x, pair[0].y), (pair[1].x, pair[1].y)) {
            out.push(DrawItem {
                shape,
                color,
                linetype: None,
                run: None,
            });
        }
    }
}

/// An ellipse whose normal is along ±Z, in world plan coordinates (DWG
/// keeps its center and major axis in the world); counterclockwise seen from
/// above, so one seen from below has its parameters' signs changed. None
/// when it is tilted or not finite.
pub(crate) fn plan_ellipse(el: &Ellipse) -> Option<arq_geometry::Ellipse> {
    let normal = plan_normal(el.normal.x, el.normal.y, el.normal.z)?;
    let center = Point2::new(el.center.x, el.center.y).ok()?;
    let major = arq_geometry::Vector2::new(el.major_axis.x, el.major_axis.y).ok()?;
    let (start, end) = if el.is_full() {
        (0.0, TAU)
    } else {
        (el.start_parameter, el.end_parameter)
    };
    let (start, end) = match normal {
        crate::ocs::PlanNormal::Up => (start, end),
        crate::ocs::PlanNormal::Down => (-end, -start),
    };
    arq_geometry::Ellipse::new(center, major, el.minor_axis_ratio, start, end).ok()
}

/// Writes `g`, an ellipse in world plan coordinates, into ellipse `el`
/// lying in the plan, in its own sense (seen from below, parameters change
/// sign): center (its height kept), major axis, ratio and parameters, a
/// whole one as DWG's 0 to 2π.
pub(crate) fn write_plan_ellipse(el: &mut Ellipse, g: arq_geometry::Ellipse) {
    let down = el.normal.z < 0.0;
    el.center = Vector3::new(g.center().x(), g.center().y(), el.center.z);
    el.major_axis = Vector3::new(g.major_axis().x(), g.major_axis().y(), 0.0);
    el.minor_axis_ratio = g.ratio();
    let (start, end) = if g.is_full() {
        (0.0, TAU)
    } else if down {
        (-g.end_param(), -g.start_param())
    } else {
        (g.start_param(), g.end_param())
    };
    let wrap = |a: f64| a.rem_euclid(TAU);
    (el.start_parameter, el.end_parameter) = if g.is_full() {
        (start, end)
    } else {
        (wrap(start), wrap(end))
    };
}

/// Points along an ellipse, in world coordinates (the codec would
/// approximate it with a spline through points near it).
fn ellipse_points(el: &Ellipse) -> Vec<Vector3> {
    let major = el.major_axis;
    let minor = el.normal.cross(&major).normalize() * (major.length() * el.minor_axis_ratio);
    let (start, mut end) = if el.is_full() {
        (0.0, TAU)
    } else {
        (el.start_parameter, el.end_parameter)
    };
    while end <= start {
        end += TAU;
    }
    let sweep = end - start;
    let steps = ((sweep * 16.0).ceil() as usize).clamp(8, 128);
    (0..=steps)
        .map(|i| {
            let t = start + sweep * i as f64 / steps as f64;
            el.center + major * t.cos() + minor * t.sin()
        })
        .collect()
}

/// A point in space, `None` if not finite.
pub(crate) fn point3(v: Vector3) -> Option<Point3> {
    Point3::new(v.x, v.y, v.z).ok()
}

/// Points along an arc of a circle in the OCS of `normal`, from `start` to
/// `end` (radians, counterclockwise), in world coordinates.
pub(crate) fn ocs_arc(
    normal: Vector3,
    center: Vector3,
    radius: f64,
    start: f64,
    end: f64,
) -> Vec<Point3> {
    let ocs = ocs_to_world(normal);
    let sweep = end - start;
    let steps = ((sweep / TAU * CIRCLE_SEGMENTS).ceil() as usize).max(4);
    (0..=steps)
        .filter_map(|i| {
            let t = start + sweep * i as f64 / steps as f64;
            let p = Vector3::new(
                center.x + radius * t.cos(),
                center.y + radius * t.sin(),
                center.z,
            );
            point3(ocs.apply(p))
        })
        .collect()
}

/// The world height of the plane `e` draws in, for an entity in plan
/// (normal up or down); 0 when it has none or lies on a tilted plane.
pub(crate) fn plane_z(e: &EntityType) -> f64 {
    let (normal, z) = match e {
        EntityType::Text(t) => (t.normal, t.insertion_point.z),
        EntityType::AttributeEntity(a) => (a.normal, a.insertion_point.z),
        EntityType::AttributeDefinition(a) => (a.normal, a.insertion_point.z),
        EntityType::Insert(i) => (i.normal, i.insert_point.z),
        EntityType::LwPolyline(p) => (p.normal, p.elevation),
        EntityType::Hatch(h) => (h.normal, h.elevation),
        // In world coordinates already.
        EntityType::MText(m) => return m.insertion_point.z,
        _ => return 0.0,
    };
    plan_normal(normal.x, normal.y, normal.z).map_or(0.0, |n| n.map_point(0.0, 0.0, z).2)
}

/// The triangles a lightweight polyline's width covers, in world plan
/// coordinates (ADR 0038): its constant width when it has one, else each
/// vertex's start and end widths. None on a tilted plane, which is drawn
/// by its curves only.
pub(crate) fn polyline_band(p: &LwPolyline) -> Vec<[Point2; 3]> {
    let constant = p.constant_width;
    let wide = constant > 0.0
        || p.vertices
            .iter()
            .any(|v| v.start_width > 0.0 || v.end_width > 0.0);
    let Some(normal) = plan_normal(p.normal.x, p.normal.y, p.normal.z) else {
        return Vec::new();
    };
    if !wide {
        return Vec::new();
    }
    let world = |x: f64, y: f64| {
        let (x, y, _) = normal.map_point(x, y, p.elevation);
        Point2::new(x, y).ok()
    };
    // A mirrored plane turns the arcs the other way.
    let turn = if world(1.0, 0.0).zip(world(0.0, 1.0)).is_some_and(|(a, b)| {
        let o = world(0.0, 0.0).unwrap_or(Point2::ORIGIN);
        (a - o).cross(b - o) < 0.0
    }) {
        -1.0
    } else {
        1.0
    };
    let vertices: Option<Vec<BandVertex>> = p
        .vertices
        .iter()
        .map(|v| {
            let (start_width, end_width) = if constant > 0.0 {
                (constant, constant)
            } else {
                (v.start_width, v.end_width)
            };
            Some(BandVertex {
                point: world(v.location.x, v.location.y)?,
                bulge: v.bulge * turn,
                start_width,
                end_width,
            })
        })
        .collect();
    vertices.map_or_else(Vec::new, |vs| band(&vs, p.is_closed, Tolerance::DEFAULT))
}

/// The triangles a 2D SOLID fills, in world plan coordinates. Its outline
/// runs through corners 1, 2, 4 and 3; one whose sides cross is a bow tie.
/// None on a tilted plane.
fn solid_fill(s: &acadrust::entities::Solid) -> Vec<[Point2; 3]> {
    let Some(normal) = plan_normal(s.normal.x, s.normal.y, s.normal.z) else {
        return Vec::new();
    };
    let world = |v: Vector3| {
        let (x, y, _) = normal.map_point(v.x, v.y, v.z);
        Point2::new(x, y).ok()
    };
    let corners = [
        s.first_corner,
        s.second_corner,
        s.fourth_corner,
        s.third_corner,
    ];
    let [Some(a), Some(b), Some(c), Some(d)] = corners.map(world) else {
        return Vec::new();
    };
    let area = |[p, q, r]: [Point2; 3]| (q - p).cross(r - p);
    let halves = [[[a, b, c], [a, c, d]], [[b, c, d], [b, d, a]]];
    let whole = halves
        .into_iter()
        .find(|[one, other]| area(*one) * area(*other) >= 0.0);
    let parts = whole.or_else(|| {
        // Where two opposite sides cross.
        let cross = |p: Point2, q: Point2, r: Point2, t: Point2| {
            let (along, other) = (q - p, t - r);
            let at = (r - p).cross(other) / along.cross(other);
            ((0.0..=1.0).contains(&at)).then(|| p + along * at)
        };
        cross(a, b, c, d)
            .map(|x| [[b, c, x], [d, a, x]])
            .or_else(|| cross(b, c, d, a).map(|x| [[a, b, x], [c, d, x]]))
    });
    let mut parts: Vec<[Point2; 3]> = parts.into_iter().flatten().collect();
    parts.retain(|part| area(*part) != 0.0);
    parts
}

/// The walls a polyline's thickness raises in space, as AutoCAD draws them
/// in wireframe (ADR 0030 D1): its curves again, `thickness` along its
/// normal, and an edge up from each vertex. Nothing without thickness.
fn polyline_walls(p: &LwPolyline, raised: &[SpaceItem], color: Color) -> Vec<SpaceItem> {
    let Some(normal) = plan_normal(p.normal.x, p.normal.y, p.normal.z) else {
        return Vec::new();
    };
    if p.thickness == 0.0 || !p.thickness.is_finite() {
        return Vec::new();
    }
    // Along the normal, in world Z: down for a mirrored plane.
    let rise = normal.map_point(0.0, 0.0, p.thickness).2;
    let Ok(up) = arq_geometry::Vector3::new(0.0, 0.0, rise) else {
        return Vec::new();
    };
    let mut out: Vec<SpaceItem> = raised
        .iter()
        .filter(|item| !item.text_box)
        .map(|item| SpaceItem {
            path: item.path.moved(up),
            color,
            text_box: false,
        })
        .collect();
    for v in &p.vertices {
        let (x, y, z) = normal.map_point(v.location.x, v.location.y, p.elevation);
        if let (Ok(low), Ok(high)) = (Point3::new(x, y, z), Point3::new(x, y, z + rise)) {
            out.push(SpaceItem {
                path: SpacePath::Points(vec![low, high]),
                color,
                text_box: false,
            });
        }
    }
    out
}

/// `paths` and, with a `thickness`, the same again moved that far along
/// `normal` and an edge between each of `posts` and its moved copy; a
/// negative thickness goes the other way. Without one, `paths` alone.
fn thickened(
    mut paths: Vec<SpacePath>,
    normal: Vector3,
    thickness: f64,
    posts: &[Point3],
) -> Vec<SpacePath> {
    let length = (normal.x * normal.x + normal.y * normal.y + normal.z * normal.z).sqrt();
    if thickness == 0.0 || !thickness.is_finite() || !(length.is_finite() && length > 0.0) {
        return paths;
    }
    let f = thickness / length;
    let Ok(by) = arq_geometry::Vector3::new(normal.x * f, normal.y * f, normal.z * f) else {
        return paths;
    };
    let tops: Vec<SpacePath> = paths.iter().map(|path| path.moved(by)).collect();
    paths.extend(tops);
    paths.extend(posts.iter().map(|&q| SpacePath::Points(vec![q, q + by])));
    paths
}

/// A conic as a path to draw.
fn conic_path(conic: SpaceConic) -> SpacePath {
    SpacePath::Conic(Box::new(conic))
}

/// An arc of a circle in the OCS of `normal`, from `start` to `end`
/// (radians, counterclockwise), in world coordinates; `None` if not finite.
fn ocs_conic(
    normal: Vector3,
    center: Vector3,
    radius: f64,
    start: f64,
    end: f64,
) -> Option<SpaceConic> {
    let ocs = ocs_to_world(normal);
    let at = |x: f64, y: f64| point3(ocs.apply(Vector3::new(center.x + x, center.y + y, center.z)));
    let middle = at(0.0, 0.0)?;
    let u = at(radius, 0.0)? - middle;
    let v = at(0.0, radius)? - middle;
    let sweep = end - start;
    (start.is_finite() && sweep.is_finite() && sweep > 0.0).then_some(SpaceConic {
        center: middle,
        u,
        v,
        start,
        sweep: sweep.min(TAU),
    })
}

/// An ellipse entity in world coordinates; `None` if not finite.
fn ellipse_conic(el: &Ellipse) -> Option<SpaceConic> {
    let major = el.major_axis;
    let minor = el.normal.cross(&major).normalize() * (major.length() * el.minor_axis_ratio);
    let (start, mut end) = if el.is_full() {
        (0.0, TAU)
    } else {
        (el.start_parameter, el.end_parameter)
    };
    while end <= start {
        end += TAU;
    }
    let vector = |v: Vector3| arq_geometry::Vector3::new(v.x, v.y, v.z).ok();
    let sweep = end - start;
    (start.is_finite() && sweep.is_finite()).then_some(())?;
    Some(SpaceConic {
        center: point3(el.center)?,
        u: vector(major)?,
        v: vector(minor)?,
        start,
        sweep: sweep.min(TAU),
    })
}

/// A text's letters again `thickness` along its normal, and an edge up
/// from each end of their strokes, each point once: AutoCAD's wireframe
/// of a text with a thickness (ADR 0030 D1). Its box, for picking, does
/// not rise. Nothing for a text on a tilted plane, drawn by its box.
fn text_walls(t: &acadrust::entities::Text, raised: &[SpaceItem], color: Color) -> Vec<SpaceItem> {
    let Some(normal) = plan_normal(t.normal.x, t.normal.y, t.normal.z) else {
        return Vec::new();
    };
    if t.thickness == 0.0 || !t.thickness.is_finite() {
        return Vec::new();
    }
    let rise = normal.map_point(0.0, 0.0, t.thickness).2;
    let Ok(up) = arq_geometry::Vector3::new(0.0, 0.0, rise) else {
        return Vec::new();
    };
    let lift = |q: &Point3| Some(*q + up);
    let strokes: Vec<&SpaceItem> = raised.iter().filter(|item| !item.text_box).collect();
    let mut out: Vec<SpaceItem> = strokes
        .iter()
        .map(|item| SpaceItem {
            path: item.path.moved(up),
            color,
            text_box: false,
        })
        .collect();
    let mut seen = std::collections::HashSet::new();
    for item in &strokes {
        let points = item.points();
        let ends = points.first().into_iter().chain(points.last());
        for &low in ends {
            let key = (low.x().to_bits(), low.y().to_bits(), low.z().to_bits());
            if !seen.insert(key) {
                continue;
            }
            if let Some(high) = lift(&low) {
                out.push(SpaceItem {
                    path: SpacePath::Points(vec![low, high]),
                    color,
                    text_box: false,
                });
            }
        }
    }
    out
}

/// A plan shape raised to the height `z`.
fn raised(item: DrawItem, z: f64) -> Option<SpaceItem> {
    let at = |x: f64, y: f64| Point3::new(x, y, z).ok();
    let flat = |x: f64, y: f64| arq_geometry::Vector3::new(x, y, 0.0).ok();
    let conic = |center: Point2, u: (f64, f64), v: (f64, f64), start: f64, sweep: f64| {
        Some(SpaceItem {
            path: conic_path(SpaceConic {
                center: at(center.x(), center.y())?,
                u: flat(u.0, u.1)?,
                v: flat(v.0, v.1)?,
                start,
                sweep,
            }),
            color: item.color,
            text_box: false,
        })
    };
    let points: Vec<Point3> = match &item.shape {
        // A fill is drawn in plan only; in space the curves stand for it.
        Shape::Triangle(_) | Shape::Fill(_) | Shape::Gradient(_) | Shape::Pattern(_) => {
            return None;
        }
        Shape::Edge(curve) => {
            let shape = curve.clone().into();
            return raised(DrawItem { shape, ..item }, z);
        }
        Shape::Line(l) => [l.start(), l.end()]
            .into_iter()
            .filter_map(|p| at(p.x(), p.y()))
            .collect(),
        Shape::Point(p) => at(p.x(), p.y()).into_iter().collect(),
        Shape::Marker(m) => at(m.at.x(), m.at.y()).into_iter().collect(),
        Shape::Ellipse(e) => {
            let (major, minor) = (e.major_axis(), e.minor_axis());
            return conic(
                e.center(),
                (major.x(), major.y()),
                (minor.x(), minor.y()),
                e.start_param(),
                e.sweep(),
            );
        }
        Shape::Spline(s) => s
            .flatten()
            .iter()
            .filter_map(|p| at(p.x(), p.y()))
            .collect(),
        Shape::Circle(c) => {
            let r = c.radius();
            return conic(c.center(), (r, 0.0), (0.0, r), 0.0, TAU);
        }
        Shape::Arc(a) => {
            let r = a.radius();
            return conic(a.center(), (r, 0.0), (0.0, r), a.start_angle(), a.sweep());
        }
        Shape::Placeholder(b) | Shape::Text(b) => {
            let (lo, hi) = (b.min(), b.max());
            [
                (lo.x(), lo.y()),
                (hi.x(), lo.y()),
                (hi.x(), hi.y()),
                (lo.x(), hi.y()),
                (lo.x(), lo.y()),
            ]
            .into_iter()
            .filter_map(|(x, y)| at(x, y))
            .collect()
        }
    };
    (!points.is_empty()).then_some(SpaceItem {
        path: SpacePath::Points(points),
        color: item.color,
        text_box: matches!(item.shape, Shape::Text(_)),
    })
}

/// An ACIS body's wireframe in plan (ADR 0024 D4, step 2): its edges and
/// isolines, moved by `placement` when it sits in a block placed elsewhere.
fn outline_body(
    wire: &Wireframe,
    placement: Option<&Transform>,
    color: Color,
    out: &mut Vec<DrawItem>,
) {
    let plan = |p: Point3| {
        let p = Vector3::new(p.x(), p.y(), p.z());
        let q = placement.map_or(p, |t| t.apply(p));
        (q.x, q.y)
    };
    for line in wire.edges.iter().chain(&wire.isolines) {
        for pair in line.windows(2) {
            if let Some(shape) = segment(plan(pair[0]), plan(pair[1])) {
                out.push(DrawItem {
                    shape,
                    color,
                    linetype: None,
                    run: None,
                });
            }
        }
    }
}

/// A hatch edge's angle (or parameter) range, counterclockwise. A
/// clockwise edge stores its angles mirrored: it runs clockwise from
/// `-start` to `-end`, so counterclockwise from `-end` to `-start` (as each
/// clockwise arc of the maintainer's drawings meets its neighbors).
fn ccw_range(start: f64, end: f64, counter_clockwise: bool) -> (f64, f64) {
    if counter_clockwise {
        (start, end)
    } else {
        (-end, -start)
    }
}

/// The curves of each path of `h`'s boundary, as entities like it in world
/// coordinates; a polyline keeps the hatch's plane.
pub(crate) fn boundary_parts(h: &Hatch, n: PlanNormal) -> Vec<Vec<EntityType>> {
    h.paths.iter().map(|path| path_parts(path, h, n)).collect()
}

/// The curves of `path`, one of those of `h`, as [`boundary_parts`] gives
/// them.
pub(crate) fn path_parts(path: &BoundaryPath, h: &Hatch, n: PlanNormal) -> Vec<EntityType> {
    let world = |p: Vector2| {
        let (x, y, z) = n.map_point(p.x, p.y, h.elevation);
        Vector3::new(x, y, z)
    };
    let mut parts = Vec::with_capacity(path.edges.len());
    for edge in &path.edges {
        match edge {
            BoundaryEdge::Line(l) => {
                let mut line = acadrust::entities::Line::from_points(world(l.start), world(l.end));
                line.common = h.common.clone();
                parts.push(EntityType::Line(line));
            }
            // A whole turn, as AutoCAD stores a circular boundary (0° to
            // 360°): a circle, which an arc cannot be.
            BoundaryEdge::CircularArc(a) if (a.end_angle - a.start_angle).abs() >= TAU - 1e-9 => {
                let mut circle = acadrust::entities::Circle::new();
                circle.common = h.common.clone();
                circle.center = world(a.center);
                circle.radius = a.radius;
                parts.push(EntityType::Circle(circle));
            }
            BoundaryEdge::CircularArc(a) => {
                let (start, end) = ccw_range(a.start_angle, a.end_angle, a.counter_clockwise);
                let (start, end) = n.map_arc(start, end);
                let mut arc = acadrust::entities::Arc::new();
                arc.common = h.common.clone();
                arc.center = world(a.center);
                arc.radius = a.radius;
                arc.start_angle = start;
                arc.end_angle = end;
                parts.push(EntityType::Arc(arc));
            }
            BoundaryEdge::EllipticArc(a) => {
                // Mirroring the center and the axis and keeping the
                // normal draws the same points (the minor axis is the
                // normal crossed with the major one).
                let (start, end) = ccw_range(a.start_angle, a.end_angle, a.counter_clockwise);
                let axis = world(a.major_axis_endpoint) - world(Vector2::new(0.0, 0.0));
                let mut ellipse = Ellipse::new();
                ellipse.common = h.common.clone();
                ellipse.center = world(a.center);
                ellipse.major_axis = axis;
                ellipse.minor_axis_ratio = a.minor_axis_ratio;
                ellipse.start_parameter = start;
                ellipse.end_parameter = end;
                ellipse.normal = h.normal;
                parts.push(EntityType::Ellipse(ellipse));
            }
            BoundaryEdge::Spline(s) if s.control_points.len() >= 2 => {
                // A boundary control point holds its weight in z.
                let points = s
                    .control_points
                    .iter()
                    .map(|p| world(Vector2::new(p.x, p.y)))
                    .collect();
                let mut spline = Spline::from_control_points(s.degree, points);
                spline.common = h.common.clone();
                spline.knots = s.knots.clone();
                spline.flags.periodic = s.periodic;
                if s.rational {
                    spline.flags.rational = true;
                    spline.weights = s.control_points.iter().map(|p| p.z).collect();
                }
                parts.push(EntityType::Spline(spline));
            }
            BoundaryEdge::Spline(_) => {}
            BoundaryEdge::Polyline(p) => {
                let mut polyline = LwPolyline::new();
                polyline.common = h.common.clone();
                for v in &p.vertices {
                    polyline.add_point_with_bulge(Vector2::new(v.x, v.y), v.z);
                }
                polyline.is_closed = p.is_closed;
                polyline.elevation = h.elevation;
                polyline.normal = h.normal;
                parts.push(EntityType::LwPolyline(polyline));
            }
        }
    }
    parts
}

/// The OCS of `normal` to world: AutoCAD's arbitrary axis algorithm.
pub(crate) fn ocs_to_world(normal: Vector3) -> Transform {
    let len = (normal.x * normal.x + normal.y * normal.y + normal.z * normal.z).sqrt();
    if !(len.is_finite() && len > 0.0) {
        return Transform::identity();
    }
    let n = [normal.x / len, normal.y / len, normal.z / len];
    let cross = |a: [f64; 3], b: [f64; 3]| {
        [
            a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0],
        ]
    };
    let unit = |v: [f64; 3]| {
        let l = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
        [v[0] / l, v[1] / l, v[2] / l]
    };
    let ax = if n[0].abs() < 1.0 / 64.0 && n[1].abs() < 1.0 / 64.0 {
        unit(cross([0.0, 1.0, 0.0], n))
    } else {
        unit(cross([0.0, 0.0, 1.0], n))
    };
    let ay = unit(cross(n, ax));
    let mut m = Matrix4::identity();
    for row in 0..3 {
        m.m[row][0] = ax[row];
        m.m[row][1] = ay[row];
        m.m[row][2] = n[row];
    }
    Transform::from_matrix(m)
}

/// Makes the dashes of `placed`'s pattern as long as `t` makes those of
/// `own`, the hatch it was: the codec scales them all by what the block is
/// scaled along X, right only when it is scaled alike both ways.
fn stretch_dashes(own: &Hatch, placed: &mut Hatch, t: &Transform) {
    let ocs = ocs_to_world(own.normal);
    for (line, moved) in own.pattern.lines.iter().zip(&mut placed.pattern.lines) {
        let along = Vector3::new(line.angle.cos(), line.angle.sin(), 0.0);
        let factor = t.apply_rotation(ocs.apply(along)).length();
        moved.dash_lengths = line.dash_lengths.iter().map(|d| d * factor).collect();
    }
}

fn is_identity(t: &Transform) -> bool {
    let id = Matrix4::identity();
    (0..4).all(|r| (0..4).all(|c| t.matrix.m[r][c] == id.m[r][c]))
}

#[cfg(test)]
#[path = "drawing_tests.rs"]
mod tests;
