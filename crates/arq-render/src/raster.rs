//! The CPU rasterizer: a scene seen through a camera, painted into an RGBA
//! image: fills and dashes with tiny-skia, solid strokes as tiny-skia's own
//! antialiased hairlines written straight into the pixels (`hairline`), the
//! same pixels at a fraction of the time (ADR 0013, D5.3). It needs no GPU and no Qt, and is
//! the guaranteed fallback of every renderer to come.
//!
//! Shapes outside the view are skipped by their boxes; segments are clipped
//! to the view in `f64` before becoming `f32` pixels, so far-away geometry
//! never reaches the painter with huge coordinates. Consecutive shapes of
//! one color are filled, or dashed, as one path.
//!
//! What is drawn ([`trace`]) is kept apart from who paints it (a [`Sink`]),
//! so the GPU renderer draws the very same segments.

use arq_core::{Color, DrawItem, GradientFill, Shape, Transparency};
use arq_geometry::{PatternStroke, Tolerance};
use tiny_skia::{FillRule, Paint, PathBuilder, Pixmap, Stroke, StrokeDash, Transform};

use crate::aci::aci_rgb_on;
use crate::camera::Camera;
use crate::hairline::{Hairlines, Opaque, Plot, Stamps, Translucent};
use crate::lineweights::stroke_pixels;
use crate::overlay::OverlayItem;
use crate::patterns;
use crate::scene::{Entry, Scene, shape_bounds};
use crate::shading::{Ink, Shaded, Shading, mix};
use crate::sheet::{SheetFrame, SheetLayer};

/// How far a flattened arc may stray from the true curve, in pixels.
pub(crate) const ARC_TOLERANCE_PX: f64 = 0.25;
/// Half the size of a point's cross, in pixels.
pub(crate) const POINT_PX: f64 = 2.0;
/// An entity not drawn yet is outlined dashed: on, off, in pixels.
pub(crate) const DASH_PX: [f32; 2] = [4.0, 3.0];
/// Beyond the view, segments are clipped this far out, in pixels.
const PAD_PX: f64 = 4.0;
/// The CPU's canvas reaches this far beyond the view, past the pad and a
/// stroke's antialiasing, so tiny-skia never clips.
const MARGIN_PX: f32 = 8.0;

/// How the view looks.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Style {
    /// Background color.
    pub background: [u8; 3],
    /// How lineweights are shown, or `None` when they are not (LWDISPLAY
    /// off): every stroke one pixel wide (ADR 0047).
    pub lineweights: Option<crate::LineweightDisplay>,
    /// Whether transparency is shown (TRANSPARENCYDISPLAY, ADR 0048): when
    /// not, every entity is drawn opaque.
    pub transparency: bool,
    /// How much longer the linetypes' dashes are drawn than the drawing
    /// says: 1, but through a viewport on a sheet, where they are as long
    /// on the paper at every scale (PSLTSCALE, ADR 0072 D3).
    pub linetypes: f64,
}

impl Default for Style {
    /// AutoCAD's dark model-space background, lineweights not shown,
    /// transparency shown (as TRANSPARENCYDISPLAY is at first).
    fn default() -> Self {
        Self {
            background: [33, 40, 48],
            lineweights: None,
            transparency: true,
            linetypes: 1.0,
        }
    }
}

/// A rendered view: `width` × `height` pixels, RGBA, premultiplied alpha
/// (Qt's `Format_RGBA8888_Premultiplied`), rows top to bottom.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Image {
    /// Width in pixels.
    pub width: u32,
    /// Height in pixels.
    pub height: u32,
    /// `width * height * 4` bytes.
    pub pixels: Vec<u8>,
}

/// Paints `scene` as `camera` sees it.
pub fn render(scene: &Scene, camera: &Camera, style: Style) -> Image {
    render_over(scene, camera, style, &[], 1.0)
}

/// Paints `scene` as `camera` sees it over `under`, strokes in logical
/// pixels (`ratio` physical ones each) painted on the background first:
/// the grid (milestone 02.18), as the GPU draws it before its scene.
pub fn render_over(
    scene: &Scene,
    camera: &Camera,
    style: Style,
    under: &[OverlayItem],
    ratio: f32,
) -> Image {
    let [r, g, b] = style.background;
    paint(
        scene,
        camera,
        style,
        tiny_skia::Color::from_rgba8(r, g, b, 255),
        (under, ratio),
        None,
    )
}

/// `items`, a hatch still to be made, as `camera` would see it in `scene`:
/// over its fills and under its lines, which are painted again over it. All
/// on a transparent background, to be laid on the view.
pub fn render_hatch(items: Vec<DrawItem>, scene: &Scene, camera: &Camera, style: Style) -> Image {
    paint(
        &Scene::from_items(items),
        camera,
        style,
        tiny_skia::Color::TRANSPARENT,
        (&[], 1.0),
        Some(scene).filter(|scene| scene.shade().is_none()),
    )
}

/// A picture of `items` fitted to a `size` × `size` square on a transparent
/// background: a block's preview in the Blocks palette (ADR 0025 D3). Each
/// shape keeps its own color, as the viewport draws it over `background`
/// (ACI 7 white on dark, black on light), unless `ink` paints them all.
pub fn preview(items: &[DrawItem], size: u32, background: [u8; 3], ink: Option<[u8; 3]>) -> Image {
    let shown = items
        .iter()
        .map(|item| DrawItem {
            shape: match &item.shape {
                Shape::Gradient(fill) if ink.is_some() => Shape::Fill(fill.gradient.area().clone()),
                shape => shape.clone(),
            },
            color: ink.map_or(item.color, |[r, g, b]| Color::Rgb { r, g, b }),
            linetype: None,
            run: None,
        })
        .collect();
    let scene = Scene::from_items(shown);
    let size = size.max(1);
    let mut camera = Camera::new(size, size);
    if let Some(bounds) = scene.bounds() {
        camera.fit(bounds);
    }
    paint(
        &scene,
        &camera,
        Style {
            background,
            lineweights: None,
            transparency: false,
            linetypes: 1.0,
        },
        tiny_skia::Color::TRANSPARENT,
        (&[], 1.0),
        None,
    )
}

/// Paints `scene` as `camera` sees it over `fill`, and over the strokes
/// `under` holds; then the strokes of `over`, without its fills.
fn paint(
    scene: &Scene,
    camera: &Camera,
    style: Style,
    fill: tiny_skia::Color,
    (under, ratio): (&[OverlayItem], f32),
    over: Option<&Scene>,
) -> Image {
    let mut pixmap = canvas(camera.size());
    pixmap.fill(fill);
    paint_under(&mut pixmap, under, ratio, MARGIN_PX);
    let pixmap = paint_onto(pixmap, scene, camera, style, over);
    cut_out(&pixmap, camera.size())
}

/// Where a picture of this size is painted: with a margin all round, wider
/// than the trace's clipping pad, to be cut out after: tiny-skia never
/// clips a hairline itself, which shifted lines entering at the top edge by
/// a pixel (found against the GPU).
fn canvas((width, height): (u32, u32)) -> Pixmap {
    let margin = MARGIN_PX as u32;
    Pixmap::new(width + 2 * margin, height + 2 * margin).expect("a camera is at least 1x1")
}

/// Paints `scene` as `camera` sees it over what `pixmap`, a [`canvas`] of
/// its size, holds; then the strokes of `over`, without its fills.
fn paint_onto(
    pixmap: Pixmap,
    scene: &Scene,
    camera: &Camera,
    style: Style,
    over: Option<&Scene>,
) -> Pixmap {
    let mut sink = PixmapSink {
        pixmap,
        path: PathBuilder::new(),
        fill: PathBuilder::new(),
        rgba: None,
        dashed: false,
        run: 0,
        stamps: None,
        shading: None,
    };
    match scene.shade() {
        Some(shade) => crate::shade_cpu::paint(shade, camera, style, &mut sink.pixmap, MARGIN_PX),
        None => {
            trace(scene, camera, style, &mut sink);
            sink.flush();
        }
    }
    if let Some(over) = over {
        trace_strokes(over, camera, style, &mut sink);
        sink.flush();
    }
    sink.pixmap
}

/// The picture a [`canvas`] was painted for.
fn cut_out(pixmap: &Pixmap, (width, height): (u32, u32)) -> Image {
    let margin = MARGIN_PX as u32;
    let full = pixmap.data();
    let (row, stride) = (width as usize * 4, (width + 2 * margin) as usize * 4);
    let mut pixels = Vec::with_capacity(row * height as usize);
    for y in 0..height as usize {
        let start = (y + margin as usize) * stride + margin as usize * 4;
        pixels.extend_from_slice(&full[start..start + row]);
    }
    Image {
        width,
        height,
        pixels,
    }
}

/// Paints a sheet (ADR 0072): what is under it, what each of its viewports
/// shows, in its own part of the picture, and the paper's objects.
pub(crate) fn paint_sheet(frame: &SheetFrame<'_>) -> Image {
    let size = frame.paper.camera.size();
    let mut sheet = canvas(size);
    let [r, g, b] = frame.background;
    sheet.fill(tiny_skia::Color::from_rgba8(r, g, b, 255));
    paint_under(&mut sheet, &frame.under, frame.ratio, MARGIN_PX);
    for run in frame.runs_apart() {
        paint_windows(&mut sheet, run);
    }
    let paper = &frame.paper;
    let sheet = paint_onto(sheet, paper.scene, &paper.camera, paper.style, None);
    cut_out(&sheet, size)
}

/// Paints viewports none of which is over another onto `sheet`, as many at
/// once as the machine has threads: four of a large drawing in one thread
/// took three times what the model alone does (reference machine,
/// 2026-12-27).
fn paint_windows(sheet: &mut Pixmap, layers: &[SheetLayer<'_>]) {
    let painted = {
        let (under, next) = (&*sheet, std::sync::atomic::AtomicUsize::new(0));
        let paint_some = || {
            let mut painted = Vec::new();
            while let Some(layer) =
                layers.get(next.fetch_add(1, std::sync::atomic::Ordering::Relaxed))
            {
                painted.push((layer, paint_window(under, layer)));
            }
            painted
        };
        let threads = std::thread::available_parallelism().map_or(1, usize::from);
        std::thread::scope(|scope| {
            // This thread paints too: without any other, it does it all.
            let others: Vec<_> = (1..threads.min(layers.len()))
                .map_while(|_| {
                    std::thread::Builder::new()
                        .spawn_scoped(scope, paint_some)
                        .ok()
                })
                .collect();
            let mut painted = paint_some();
            for other in others {
                match other.join() {
                    Ok(more) => painted.extend(more),
                    Err(panic) => std::panic::resume_unwind(panic),
                }
            }
            painted
        })
    };
    for (layer, (own, mask)) in &painted {
        put_back(sheet, layer, own, mask.as_ref());
    }
}

/// What a viewport shows, with its margin: over a copy of what is in its
/// part of `sheet`, so lines blend with what is under them; and how much of
/// each pixel its outline holds, if it has one.
fn paint_window(sheet: &Pixmap, layer: &SheetLayer<'_>) -> (Pixmap, Option<tiny_skia::Mask>) {
    let (width, height) = layer.camera.size();
    let mut own = canvas((width, height));
    let row = own.width() as usize * 4;
    let stride = sheet.width() as usize * 4;
    let from = part_start(sheet, layer);
    for (y, line) in own.data_mut().chunks_exact_mut(row).enumerate() {
        let start = from + y * stride;
        line.copy_from_slice(&sheet.data()[start..start + row]);
    }
    let own = paint_onto(own, layer.scene, &layer.camera, layer.style, None);
    let mask = layer.cut.as_ref().map(|cut| {
        let mut mask =
            tiny_skia::Mask::new(width, height).expect("a viewport's part is at least 1x1");
        let mut path = PathBuilder::new();
        for outline in &cut.outlines {
            let mut points = outline
                .iter()
                .map(|p| (p[0] - layer.at.0 as f32, p[1] - layer.at.1 as f32));
            let Some(first) = points.next() else { continue };
            path.move_to(first.0, first.1);
            points.for_each(|p| path.line_to(p.0, p.1));
            path.close();
        }
        if let Some(path) = path.finish() {
            mask.fill_path(&path, FillRule::EvenOdd, true, Transform::identity());
        }
        mask
    });
    (own, mask)
}

/// Where the part of `layer` starts in the bytes of `sheet`: both have the
/// margin, so they start alike.
fn part_start(sheet: &Pixmap, layer: &SheetLayer<'_>) -> usize {
    (layer.at.1 as usize * sheet.width() as usize + layer.at.0 as usize) * 4
}

/// Puts what a viewport shows in its part of `sheet`, without its margin, or
/// only what its outline holds of it.
fn put_back(
    sheet: &mut Pixmap,
    layer: &SheetLayer<'_>,
    own: &Pixmap,
    mask: Option<&tiny_skia::Mask>,
) {
    let (width, height) = layer.camera.size();
    let row = own.width() as usize * 4;
    let stride = sheet.width() as usize * 4;
    let from = part_start(sheet, layer);
    let margin = MARGIN_PX as usize;
    let inner = width as usize * 4;
    for y in 0..height as usize {
        let there = from + (y + margin) * stride + margin * 4;
        let here = (y + margin) * row + margin * 4;
        let new = &own.data()[here..here + inner];
        let old = &mut sheet.data_mut()[there..there + inner];
        let Some(mask) = mask else {
            old.copy_from_slice(new);
            continue;
        };
        let covered = &mask.data()[y * width as usize..(y + 1) * width as usize];
        let old = old.as_chunks_mut::<4>().0.iter_mut();
        for ((old, new), &part) in old.zip(new.as_chunks::<4>().0).zip(covered) {
            let part = u32::from(part);
            for (old, new) in old.iter_mut().zip(new) {
                let mixed = u32::from(*new) * part + u32::from(*old) * (255 - part);
                *old = ((mixed + 127) / 255) as u8;
            }
        }
    }
}

/// Paints the fills and the strokes of `under`, in logical pixels, onto
/// `pixmap` whose view starts `margin` pixels in, as the GPU's overlay
/// painter draws them:
/// a crisp one over whole pixels, through their middles and covering its
/// end pixels; any other antialiased. Other items are not drawn under.
///
/// An antialiased one opaque and a pixel wide, the grid's slanted lines, is
/// a [`Hairlines`] line, as the drawing's: through tiny-skia, an isometric
/// grid's long lines cost over twice the drawing's own time.
fn paint_under(pixmap: &mut Pixmap, under: &[OverlayItem], ratio: f32, margin: f32) {
    let (w, h) = (pixmap.width(), pixmap.height());
    for item in under {
        if let OverlayItem::Fill { min, max, rgba } = item {
            let [r, g, b, alpha] = *rgba;
            let mut paint = Paint::default();
            paint.set_color_rgba8(r, g, b, alpha);
            // Whole pixels, those whose middle it covers.
            paint.anti_alias = false;
            let at = |v: f32| (v * ratio + margin).round();
            let rect = tiny_skia::Rect::from_ltrb(at(min[0]), at(min[1]), at(max[0]), at(max[1]));
            if let Some(rect) = rect {
                pixmap.fill_rect(rect, &paint, Transform::identity(), None);
            }
            continue;
        }
        let OverlayItem::Stroke {
            points,
            rgba,
            width,
            crisp,
            ..
        } = item
        else {
            continue;
        };
        let width = (width * ratio).max(1.0);
        let at = |p: [f32; 2]| {
            let (x, y) = (p[0] * ratio, p[1] * ratio);
            if *crisp {
                (x.floor() + 0.5 + margin, y.floor() + 0.5 + margin)
            } else {
                (x + margin, y + margin)
            }
        };
        let [r, g, b, alpha] = *rgba;
        let mut paint = Paint::default();
        paint.set_color_rgba8(r, g, b, alpha);
        let half = width / 2.0;
        for pair in points.windows(2) {
            let (from, to) = (at(pair[0]), at(pair[1]));
            if *crisp && (from.0 == to.0 || from.1 == to.1) {
                paint.anti_alias = false;
                let rect = tiny_skia::Rect::from_ltrb(
                    from.0.min(to.0) - half,
                    from.1.min(to.1) - half,
                    from.0.max(to.0) + half,
                    from.1.max(to.1) + half,
                );
                if let Some(rect) = rect {
                    pixmap.fill_rect(rect, &paint, Transform::identity(), None);
                }
            } else if alpha == 255 && width <= 1.0 {
                Hairlines::new(pixmap.data_mut(), w, h, [r, g, b]).line(from, to);
            } else {
                paint.anti_alias = true;
                let mut path = PathBuilder::new();
                path.move_to(from.0, from.1);
                path.line_to(to.0, to.1);
                if let Some(path) = path.finish() {
                    let stroke = Stroke {
                        width,
                        ..Stroke::default()
                    };
                    pixmap.stroke_path(&path, &paint, &stroke, Transform::identity(), None);
                }
            }
        }
    }
}

/// Where traced segments go: tiny-skia here, the GPU renderer's vertices
/// there, so every renderer draws the very same segments (ADR 0013 D5.8).
pub(crate) trait Sink {
    /// What follows is drawn in `rgba` (its alpha the opacity), dashed or
    /// not, by run `run`: the entity's, when translucent, each pixel
    /// blended once by a run in one color (ADR 0048 D3); 0 for an opaque
    /// color. Called only when any changes.
    fn style(&mut self, rgba: [u8; 4], dashed: bool, run: u32);
    /// A segment in screen pixels, already clipped to near the view.
    fn segment(&mut self, a: (f32, f32), b: (f32, f32));
    /// A filled triangle in screen pixels, already clipped to near the view
    /// (ADR 0038). Every fill comes before every segment.
    fn triangle(&mut self, a: (f32, f32), b: (f32, f32), c: (f32, f32));
    /// A segment drawn `width` pixels wide, its ends square (ADR 0047 D4),
    /// already clipped to near the view: after every fill, before every
    /// one-pixel segment.
    fn wide(&mut self, a: (f32, f32), b: (f32, f32), width: f32);
    /// What follows is painted as this says, in place of its color, until
    /// told `None`: triangles and segments of a gradient (ADR 0070 D3).
    fn shade(&mut self, shading: Option<PartShading>);
}

/// A gradient's colors on screen, and which part of its entity it is: a run
/// blends each pixel once for each of its parts.
#[derive(Clone, Copy, Debug)]
pub(crate) struct PartShading {
    pub(crate) shading: Shading,
    pub(crate) part: u32,
}

/// What the strokes of one pass of the trace become (ADR 0047 D4).
#[derive(Clone, Copy, Debug, PartialEq)]
enum Emit {
    /// Every part, one pixel wide.
    All,
    /// The dashes and lines, `width` pixels wide; no linetype shapes.
    Wide(f32),
    /// Only a complex linetype's shapes, one pixel wide: what a wide
    /// stroke leaves to the one-pixel pass.
    Shapes,
}

/// The passes of a trace: fills, then wide strokes, then one-pixel ones.
#[derive(Clone, Copy, Debug, PartialEq, PartialOrd)]
enum Pass {
    Fills,
    Wide,
    Thin,
}

/// Walks what `scene` shows through `camera` into `sink`, as segments in
/// screen pixels: shapes outside the view skipped by their boxes, arcs
/// flattened for their size on screen, segments clipped in `f64`. The
/// fills come first, under every stroke (ADR 0038), so a wide polyline
/// never hides the lines crossing it.
pub(crate) fn trace(scene: &Scene, camera: &Camera, style: Style, sink: &mut impl Sink) {
    trace_from(Pass::Fills, scene, camera, style, sink);
}

/// As [`trace`], without the fills and the hatches.
fn trace_strokes(scene: &Scene, camera: &Camera, style: Style, sink: &mut impl Sink) {
    trace_from(Pass::Wide, scene, camera, style, sink);
}

/// The passes from `first` on.
fn trace_from(first: Pass, scene: &Scene, camera: &Camera, style: Style, sink: &mut impl Sink) {
    let Some(view) = camera.visible() else {
        return;
    };
    // A little beyond the edges, so strokes touching them are drawn.
    let margin = 2.0 / camera.scale();
    let view = view.expanded(margin).unwrap_or(view);
    let tol = Tolerance::default();
    let (width, height) = camera.size();
    let mut tracer = Tracer {
        style,
        sink,
        current: None,
        linetype: Vec::new(),
        linetype_scale: 1.0,
        complex_glyphs: Vec::new(),
        marker_indices: Vec::new(),
        fit: None,
        run_at: 0.0,
        legacy_dashed: false,
        emit: Emit::All,
        width: f64::from(width),
        height: f64::from(height),
        // Transparency shown, and something to show it on: otherwise every
        // color opaque, the very trace drawn without it.
        translucent: scene.translucent(style.transparency),
        transparency: style.transparency,
        run: 0,
        inked: None,
    };
    // Lineweights not shown, or none wider than a pixel: no pass for them,
    // the very trace drawn without them.
    let widths = style.lineweights.filter(|_| any_wide(scene, style));
    let passes: &[Pass] = if widths.is_some() {
        &[Pass::Fills, Pass::Wide, Pass::Thin]
    } else {
        &[Pass::Fills, Pass::Thin]
    };
    // Pixels a unit of a linetype's pattern takes.
    let dashes = camera.scale() * style.linetypes;
    // An entry style's width, worked out once for each style in a row.
    let mut entry_width: Option<(*const crate::scene::EntryStyle, u32)> = None;
    // The hatches seen, found by the first pass and drawn after it.
    let mut hatched: Vec<&Entry> = Vec::new();
    for &pass in passes.iter().filter(|&&pass| pass >= first) {
        if pass != Pass::Fills && !hatched.is_empty() {
            tracer.hatches(scene, camera, view, widths, &std::mem::take(&mut hatched));
        }
        let fills = pass == Pass::Fills;
        // Each pass starts with the sink told its color again, which also
        // paints what the pass before left pending.
        tracer.current = None;
        // The entry style the tracer holds: the next entity drawn alike
        // only starts its pattern again.
        let mut holding: Option<*const crate::scene::EntryStyle> = None;
        let entries = scene.entries();
        for entry in entries {
            if fills && !entry.fills {
                continue;
            }
            if !entry.bounds().is_some_and(|b| b.intersects(view, tol)) {
                continue;
            }
            // An entry seen whole, or of one shape whose box is its own, has
            // every shape in view: none is boxed again. Boxing each arc again
            // in every pass cost an eighth of a frame of 100,000 arcs on the
            // reference machine (2026-12-04).
            // Worked out past the cull, which stays as it was: it is the
            // loop a view seen close spends its time in.
            let whole = entry.items.len() == 1 || entry.bounds().is_some_and(|b| contains(view, b));
            // Each entity blends on its own, in a run of its own, the same
            // in every pass: its strokes over its fills blend no more. Never
            // 0, which is opaque.
            if tracer.translucent {
                // Its place in the scene, worked out only here: counting
                // every entry cost the opaque trace (2026-12-01).
                tracer.run = run_of(entries, entry);
            }
            // Widths only where some stroke is wide: otherwise the trace
            // does not look at them at all, and draws as it always has.
            let entry_px = if widths.is_some() && !fills {
                let own_style = std::sync::Arc::as_ptr(&entry.style);
                match entry_width {
                    Some((style, px)) if style == own_style => px,
                    _ => {
                        let px = stroke_pixels(widths, entry.style.lineweight);
                        entry_width = Some((own_style, px));
                        px
                    }
                }
            } else {
                1
            };
            // An entry all drawn in its own style: wide or not decides the
            // pass it is drawn in, before any of its items is looked at.
            if widths.is_some() && !fills && !entry.style.items_vary {
                let wide = entry_px > 1;
                let left_to_thin = entry.style.complex_glyphs.is_empty();
                if (pass == Pass::Wide && !wide) || (pass == Pass::Thin && wide && left_to_thin) {
                    continue;
                }
            }
            if !fills {
                let style = std::sync::Arc::as_ptr(&entry.style);
                if holding != Some(style) {
                    tracer.set_linetype(
                        &entry.style.pattern,
                        entry.style.scale * dashes,
                        &entry.style.complex_glyphs,
                    );
                    holding = Some(style);
                }
            }
            // The linetype a block's content carries, while it lasts: one
            // switch per run of items of one style, which keeps its phase.
            let mut current: Option<&arq_core::LineStyle> = None;
            for item in &entry.items {
                let is_fill = match item.shape {
                    Shape::Triangle(_) => true,
                    // Its fill now; its outline or its strokes, after every
                    // fill and under every other stroke.
                    Shape::Fill(_) | Shape::Gradient(_) | Shape::Pattern(_) => {
                        if fills && !hatched.last().is_some_and(|&e| std::ptr::eq(e, entry)) {
                            hatched.push(entry);
                        }
                        if matches!(item.shape, Shape::Pattern(_)) {
                            continue;
                        }
                        true
                    }
                    // Picked and snapped to, never drawn.
                    Shape::Edge(_) => continue,
                    _ => false,
                };
                if is_fill != fills || !(whole || shape_bounds(&item.shape).intersects(view, tol)) {
                    continue;
                }
                if widths.is_some() && !fills {
                    // A placeholder's dashes and a point's cross stay one
                    // pixel wide; a block's content has its own width.
                    let px = match (&item.shape, item.linetype.as_deref()) {
                        (Shape::Placeholder(_) | Shape::Point(_) | Shape::Marker(_), _) => 1,
                        (_, Some(own)) => stroke_pixels(widths, own.lineweight),
                        (_, None) => entry_px,
                    };
                    tracer.emit = match (pass, px > 1) {
                        (Pass::Wide, true) => Emit::Wide(px as f32),
                        (Pass::Wide, false) => continue,
                        (_, true) => Emit::Shapes,
                        (_, false) => Emit::All,
                    };
                }
                if !fills && item.linetype.as_deref() != current {
                    current = item.linetype.as_deref();
                    match current {
                        Some(style) => {
                            let (pattern, scale, glyphs) = scene.item_linetype(style);
                            tracer.set_linetype(pattern, scale * dashes, &glyphs);
                            holding = None;
                        }
                        None => {
                            tracer.set_linetype(
                                &entry.style.pattern,
                                entry.style.scale * dashes,
                                &entry.style.complex_glyphs,
                            );
                            holding = Some(std::sync::Arc::as_ptr(&entry.style));
                        }
                    }
                }
                // A wide stroke without a complex linetype's shapes leaves
                // nothing to the one-pixel pass.
                if widths.is_some()
                    && tracer.emit == Emit::Shapes
                    && tracer.complex_glyphs.is_empty()
                {
                    continue;
                }
                let dashed = matches!(item.shape, Shape::Placeholder(_));
                if tracer.translucent {
                    let transparency = item
                        .linetype
                        .as_deref()
                        .map_or(entry.style.transparency, |l| l.transparency);
                    tracer.set_translucent_color(item.color, dashed, transparency);
                } else {
                    tracer.set_color(item.color, dashed);
                }
                if let Shape::Gradient(fill) = &item.shape {
                    tracer.gradient(camera, fill, place_of(&entry.items, item));
                } else {
                    tracer.add(camera, &item.shape, item.run.as_deref());
                }
            }
        }
    }
}

/// The run of `entry`, one of `entries`: its place among them, from 1, as 0
/// is opaque.
fn run_of(entries: &[Entry], entry: &Entry) -> u32 {
    let index =
        (std::ptr::from_ref(entry).addr() - entries.as_ptr().addr()) / std::mem::size_of::<Entry>();
    (index % u32::MAX as usize) as u32 + 1
}

/// The place of `item` among those of its entity.
fn place_of(items: &[DrawItem], item: &DrawItem) -> u32 {
    let from = items.as_ptr().addr();
    ((std::ptr::from_ref(item).addr() - from) / std::mem::size_of::<DrawItem>()) as u32
}

/// What of the hatches is drawn, in this order: the solids' outlines, the
/// patterns too fine to be told apart, then their strokes, the wide ones
/// first (ADR 0070 D3).
#[derive(Clone, Copy, Debug, PartialEq)]
enum HatchStep {
    Outlines,
    Tones,
    Wide,
    Thin,
}

/// Whether `style` draws some stroke of `scene` wider than a pixel. Stops
/// at the first; entries drawn alike share their style, so a scene with
/// none is gone through by its styles, not its items.
fn any_wide(scene: &Scene, style: Style) -> bool {
    let Some(display) = style.lineweights else {
        return false;
    };
    let wide = |lineweight| display.pixels(lineweight) > 1;
    let mut last: Option<*const crate::scene::EntryStyle> = None;
    scene.entries().iter().any(|entry| {
        let own = std::sync::Arc::as_ptr(&entry.style);
        let style_wide = last != Some(own) && {
            last = Some(own);
            wide(entry.style.lineweight)
        };
        style_wide
            || (entry.style.items_vary
                && entry
                    .items
                    .iter()
                    .any(|i| i.linetype.as_ref().is_some_and(|l| wide(l.lineweight))))
    })
}

/// Whether `inner` lies within `outer`, edges included.
pub(crate) fn contains(outer: arq_geometry::Bounds2, inner: arq_geometry::Bounds2) -> bool {
    outer.min().x() <= inner.min().x()
        && outer.min().y() <= inner.min().y()
        && outer.max().x() >= inner.max().x()
        && outer.max().y() >= inner.max().y()
}

/// The opacity a transparency is drawn with, 0 to 255 (ADR 0048 D3).
pub(crate) fn alpha(transparency: Transparency) -> u8 {
    (transparency.opacity() * 255.0).round() as u8
}

/// The trace in progress: the current color and the view's size.
struct Tracer<'a, S: Sink> {
    style: Style,
    sink: &'a mut S,
    /// The color, dashed or not, and run told the sink last.
    current: Option<([u8; 4], bool, u32)>,
    linetype: Vec<f64>,
    linetype_scale: f64,
    complex_glyphs: Vec<std::sync::Arc<super::linetype::ComplexGlyph>>,
    marker_indices: Vec<usize>,
    /// The pattern's fit on the curve being drawn, and how far along it the
    /// next segment starts, in pixels; None: drawn solid.
    fit: Option<super::linetype::Fit>,
    run_at: f64,
    legacy_dashed: bool,
    /// What this pass's strokes become.
    emit: Emit,
    width: f64,
    height: f64,
    /// Whether colors are drawn at their opacity: transparency shown and
    /// some entity translucent, or some dimmed.
    translucent: bool,
    /// Whether transparency is shown: what is dimmed is, either way.
    transparency: bool,
    /// The entity's run; 0 is never one.
    run: u32,
    /// The color last inked, and its ink: entities drawn alike in a row
    /// are not looked up again (about 5 % of a frame of 100,000 arcs on
    /// the reference machine, 2026-12-11).
    inked: Option<(Color, [u8; 3])>,
}

impl<S: Sink> Tracer<'_, S> {
    fn set_linetype(
        &mut self,
        pattern: &[f64],
        scale: f64,
        complex_glyphs: &[std::sync::Arc<super::linetype::ComplexGlyph>],
    ) {
        self.linetype.clear();
        self.complex_glyphs.clear();
        // Too fine to show: continuous, its shapes too small to see.
        if !pattern.is_empty() && !super::linetype::too_fine(pattern, scale) {
            self.linetype.extend_from_slice(pattern);
            self.complex_glyphs.extend_from_slice(complex_glyphs);
        }
        self.linetype_scale = scale;
        self.marker_indices = self
            .complex_glyphs
            .iter()
            .map(|glyph| glyph.segment_index)
            .collect();
        self.fit = None;
    }

    /// Lays the pattern held on a curve `length` pixels long, the next
    /// segment `from` pixels along it: each curve's pattern its own,
    /// fitted to its ends.
    /// The length is only measured for a pattern: most lines have none.
    fn begin_run(&mut self, length: impl FnOnce() -> f64, from: f64) {
        self.fit = (!self.linetype.is_empty() && !self.legacy_dashed)
            .then(|| super::linetype::fit(&self.linetype, self.linetype_scale, length()));
        self.run_at = from;
    }

    /// [`ink`] on this trace's background, the last color's kept.
    fn ink(&mut self, color: Color) -> [u8; 3] {
        match self.inked {
            Some((last, rgb)) if last == color => rgb,
            _ => {
                let rgb = ink(color, self.style.background);
                self.inked = Some((color, rgb));
                rgb
            }
        }
    }

    /// Tells the sink when the color or the dash changes: every color
    /// opaque, as the trace drew before transparency.
    fn set_color(&mut self, color: Color, dashed: bool) {
        self.legacy_dashed = dashed;
        let [r, g, b] = self.ink(color);
        let current = ([r, g, b, 255], dashed, 0);
        if self.current != Some(current) {
            self.current = Some(current);
            self.sink.style(current.0, dashed, 0);
        }
    }

    /// As [`set_color`](Self::set_color), the color at its opacity: a
    /// translucent one is the entity's run (ADR 0048 D3).
    fn set_translucent_color(&mut self, color: Color, dashed: bool, transparency: Transparency) {
        self.legacy_dashed = dashed;
        let [r, g, b] = self.ink(color);
        let opacity = alpha(transparency.seen(self.transparency));
        let run = if opacity == 255 { 0 } else { self.run };
        let current = ([r, g, b, opacity], dashed, run);
        if self.current != Some(current) {
            self.current = Some(current);
            self.sink.style(current.0, dashed, run);
        }
    }

    /// The hatches of `entries`, their fills painted, under what follows.
    fn hatches(
        &mut self,
        scene: &Scene,
        camera: &Camera,
        view: arq_geometry::Bounds2,
        widths: Option<crate::LineweightDisplay>,
        entries: &[&Entry],
    ) {
        let level = patterns::level(camera.scale());
        let error = ARC_TOLERANCE_PX / camera.scale();
        let tol = Tolerance::default();
        let screen = |p: arq_geometry::Point2| camera.to_screen(p.x(), p.y());
        self.legacy_dashed = false;
        self.fit = None;
        // What each pattern in view draws, in order.
        let mut made: Vec<Vec<PatternStroke>> = Vec::new();
        // Each tone and each pattern's strokes blend on their own, one over
        // the other: runs of their own, no entity's.
        let mut own_run = u32::MAX;
        for step in [
            HatchStep::Outlines,
            HatchStep::Tones,
            HatchStep::Wide,
            HatchStep::Thin,
        ] {
            if step == HatchStep::Wide && widths.is_none() {
                continue;
            }
            self.current = None;
            let mut patterns = made.iter();
            let mut fresh = Vec::new();
            for entry in entries {
                for item in &entry.items {
                    if !shape_bounds(&item.shape).intersects(view, tol) {
                        continue;
                    }
                    let line = item.linetype.as_deref();
                    let opacity = if self.translucent {
                        let own = line.map_or(entry.style.transparency, |l| l.transparency);
                        alpha(own.seen(self.transparency))
                    } else {
                        255
                    };
                    match (&item.shape, step) {
                        (Shape::Fill(area), HatchStep::Outlines) => {
                            // The same run as its triangles.
                            self.run = run_of(scene.entries(), entry);
                            self.set_opacity(item.color, opacity);
                            self.emit = Emit::All;
                            for outline in &area.filled(error).outlines {
                                let segments = patterns::contour(outline, 1.0 / camera.scale());
                                for (a, b) in segments {
                                    self.segment(screen(a), screen(b));
                                }
                            }
                        }
                        (Shape::Gradient(fill), HatchStep::Outlines) => {
                            self.run = run_of(scene.entries(), entry);
                            self.set_opacity(item.color, opacity);
                            self.emit = Emit::All;
                            let part = place_of(&entry.items, item);
                            self.gradient_outline(camera, fill, part);
                        }
                        (Shape::Pattern(pattern), HatchStep::Tones) => {
                            let (strokes, tone) = patterns::drawn(pattern, level, view);
                            fresh.push(strokes);
                            own_run -= 1;
                            self.run = own_run;
                            // Translucent whatever the drawing is.
                            let tone = patterns::tone_alpha(opacity, tone);
                            if tone > 0 {
                                self.set_opacity(item.color, tone);
                                for &t in &pattern.area.filled(error).triangles {
                                    self.triangle(t.map(screen));
                                }
                            }
                        }
                        (Shape::Pattern(_), HatchStep::Wide | HatchStep::Thin) => {
                            let Some(strokes) = patterns.next() else {
                                continue;
                            };
                            let lineweight = line.map_or(entry.style.lineweight, |l| l.lineweight);
                            let px = stroke_pixels(widths, lineweight);
                            if (px > 1) != (step == HatchStep::Wide) {
                                continue;
                            }
                            self.emit = if px > 1 {
                                Emit::Wide(px as f32)
                            } else {
                                Emit::All
                            };
                            own_run -= 1;
                            self.run = own_run;
                            self.set_opacity(item.color, opacity);
                            for &stroke in strokes {
                                match stroke {
                                    PatternStroke::Dash(a, b) => {
                                        self.segment(screen(a), screen(b));
                                    }
                                    PatternStroke::Dot(p) => {
                                        let (x, y) = screen(p);
                                        self.segment((x - 0.5, y), (x + 0.5, y));
                                    }
                                }
                            }
                        }
                        _ => {}
                    }
                }
            }
            if step == HatchStep::Tones {
                made = fresh;
            }
        }
        self.emit = Emit::All;
        self.current = None;
    }

    /// The color at `opacity`, 0 to 255, in the entity's run.
    fn set_opacity(&mut self, color: Color, opacity: u8) {
        let [r, g, b] = self.ink(color);
        let run = if opacity == 255 { 0 } else { self.run };
        let current = ([r, g, b, opacity], false, run);
        if self.current != Some(current) {
            self.current = Some(current);
            self.sink.style(current.0, false, run);
        }
    }

    /// A filled triangle in screen pixels, clipped to the view first.
    fn triangle(&mut self, corners: [(f64, f64); 3]) {
        let pad = PAD_PX;
        let (x1, y1) = (self.width + pad, self.height + pad);
        let f = |p: (f64, f64)| (p.0 as f32, p.1 as f32);
        if corners
            .iter()
            .all(|p| p.0 >= -pad && p.1 >= -pad && p.0 <= x1 && p.1 <= y1)
        {
            let [a, b, c] = corners.map(f);
            self.sink.triangle(a, b, c);
            return;
        }
        let kept = clip_polygon(&corners, -pad, -pad, x1, y1);
        for i in 1..kept.len().saturating_sub(1) {
            self.sink.triangle(f(kept[0]), f(kept[i]), f(kept[i + 1]));
        }
    }

    /// What a gradient fills, its triangles in the colors of its corners.
    fn gradient(&mut self, camera: &Camera, fill: &GradientFill, part: u32) {
        let ends = fill.colors.map(|c| self.ink(c));
        let error = ARC_TOLERANCE_PX / camera.scale();
        for t in &fill.gradient.shaded(error).triangles {
            let corners = t.corners.map(|p| camera.to_screen(p.x(), p.y()));
            self.sink.shade(Some(PartShading {
                shading: Shading::across(corners, t.shades.map(|s| mix(ends, s))),
                part,
            }));
            self.triangle(corners);
        }
        self.sink.shade(None);
    }

    /// Its outline, a pixel wide, as a solid's.
    fn gradient_outline(&mut self, camera: &Camera, fill: &GradientFill, part: u32) {
        let ends = fill.colors.map(|c| self.ink(c));
        let error = ARC_TOLERANCE_PX / camera.scale();
        for outline in &fill.gradient.shaded(error).outlines {
            for (a, b) in patterns::contour_of(outline, |corner| corner.0, 1.0 / camera.scale()) {
                let [from, to] = [a, b].map(|(p, _)| camera.to_screen(p.x(), p.y()));
                let colors = [a, b].map(|(_, shade)| mix(ends, shade));
                self.sink.shade(Some(PartShading {
                    shading: Shading::along(from, to, colors),
                    part,
                }));
                self.segment(from, to);
            }
        }
        self.sink.shade(None);
    }

    fn add(&mut self, camera: &Camera, shape: &Shape, run: Option<&arq_core::RunPart>) {
        let screen = |p: arq_geometry::Point2| camera.to_screen(p.x(), p.y());
        // A point's cross, a placeholder's box: solid.
        self.fit = None;
        match *shape {
            Shape::Line(l) => {
                let (a, b) = (screen(l.start()), screen(l.end()));
                match run {
                    Some(part) => {
                        let scale = camera.scale();
                        self.begin_run(|| part.length * scale, part.from * scale);
                    }
                    None => self.begin_run(|| (b.0 - a.0).hypot(b.1 - a.1), 0.0),
                }
                self.segment(a, b);
            }
            Shape::Circle(c) => {
                self.arc(
                    camera,
                    c.center(),
                    c.radius(),
                    0.0,
                    std::f64::consts::TAU,
                    None,
                );
            }
            Shape::Arc(a) => {
                self.arc(
                    camera,
                    a.center(),
                    a.radius(),
                    a.start_angle(),
                    a.sweep(),
                    run.copied(),
                );
            }
            Shape::Point(p) => {
                let (x, y) = screen(p);
                self.segment((x - POINT_PX, y), (x + POINT_PX, y));
                self.segment((x, y - POINT_PX), (x, y + POINT_PX));
            }
            // Solid, as a point's cross (ADR 0066 D1).
            Shape::Marker(ref m) => {
                crate::markers::screen_segments(m, camera, |_, a, b| self.segment(a, b));
            }
            // A text's letters come as lines; its box only picks it.
            Shape::Text(_) => {}
            Shape::Placeholder(b) => {
                let [p0, p1, p2, p3] = b.corners().map(screen);
                self.segment(p0, p1);
                self.segment(p1, p2);
                self.segment(p2, p3);
                self.segment(p3, p0);
            }
            // Chord by chord, as ellipses have always been drawn (ADR 0040).
            Shape::Ellipse(e) => self.chords(e.flatten().into_iter().map(screen).collect()),
            // And splines, by the codec's own points (ADR 0042).
            Shape::Spline(ref s) => self.chords(s.flatten().iter().map(|&p| screen(p)).collect()),
            Shape::Triangle(t) => self.triangle(t.map(screen)),
            Shape::Fill(ref area) => {
                for &t in &area.filled(ARC_TOLERANCE_PX / camera.scale()).triangles {
                    self.triangle(t.map(screen));
                }
            }
            // Never drawn; and drawn by `gradient` and by `hatches`.
            Shape::Edge(_) | Shape::Gradient(_) | Shape::Pattern(_) => {}
        }
    }

    /// A curve by its points on screen, its pattern fitted to it whole.
    fn chords(&mut self, points: Vec<(f64, f64)>) {
        let length = || {
            points
                .windows(2)
                .map(|w| (w[1].0 - w[0].0).hypot(w[1].1 - w[0].1))
                .sum()
        };
        self.begin_run(length, 0.0);
        for w in points.windows(2) {
            if w[0] != w[1] {
                self.segment(w[0], w[1]);
            }
        }
    }

    /// An arc as a polyline fine enough for its size on screen; its
    /// pattern fitted to it, or to the polyline `run` says it is part of.
    fn arc(
        &mut self,
        camera: &Camera,
        center: arq_geometry::Point2,
        radius: f64,
        start: f64,
        sweep: f64,
        run: Option<arq_core::RunPart>,
    ) {
        let r_px = radius * camera.scale();
        let (cx, cy) = (center.x(), center.y());
        if r_px < 0.5 {
            let p = camera.to_screen(cx, cy);
            return self.segment(p, (p.0 + 0.5, p.1));
        }
        // Largest angle step whose chord stays within the tolerance.
        let step = 2.0 * (1.0 - (ARC_TOLERANCE_PX / r_px).min(1.0)).acos();
        let n = ((sweep / step).ceil() as usize).clamp(2, 4096);
        let point = |i: usize| {
            let a = start + sweep * (i as f64) / (n as f64);
            camera.to_screen(cx + radius * a.cos(), cy + radius * a.sin())
        };
        // Its chords' length, which the pattern is fitted to.
        match run {
            Some(part) => {
                let scale = camera.scale();
                self.begin_run(|| part.length * scale, part.from * scale);
            }
            None => {
                let chords = n as f64;
                self.begin_run(
                    || chords * 2.0 * r_px * (sweep.abs() / (2.0 * chords)).sin(),
                    0.0,
                );
            }
        }
        let mut previous = point(0);
        for i in 1..=n {
            let next = point(i);
            self.segment(previous, next);
            previous = next;
        }
    }

    /// A segment in screen pixels, clipped to the view first.
    fn segment(&mut self, a: (f64, f64), b: (f64, f64)) {
        let pad = PAD_PX;
        let visible = clip(a, b, -pad, -pad, self.width + pad, self.height + pad);
        if let Some(fit) = self
            .fit
            .filter(|_| !self.linetype.is_empty() && !self.legacy_dashed)
        {
            let mut parts = Vec::new();
            super::linetype::split_fitted(
                a,
                b,
                self.run_at,
                &fit,
                &self.linetype,
                self.linetype_scale,
                visible,
                &self.marker_indices,
                |part| parts.push(part),
            );
            self.run_at += (b.0 - a.0).hypot(b.1 - a.1);
            for part in parts {
                match part {
                    super::linetype::PatternPart::Dash(start, end) => self.stroke(
                        (start.0 as f32, start.1 as f32),
                        (end.0 as f32, end.1 as f32),
                    ),
                    super::linetype::PatternPart::Dot(point) => {
                        let (x, y) = (point.0 as f32, point.1 as f32);
                        self.stroke((x - 0.5, y), (x + 0.5, y));
                    }
                    super::linetype::PatternPart::Marker(..)
                        if matches!(self.emit, Emit::Wide(_)) => {}
                    super::linetype::PatternPart::Marker(index, point, tangent) => {
                        if let Some(glyph) = self
                            .complex_glyphs
                            .iter()
                            .find(|glyph| glyph.segment_index == index)
                        {
                            for (start, end) in super::linetype::glyph_segments(
                                glyph,
                                point,
                                tangent,
                                self.linetype_scale,
                                true,
                            ) {
                                if let Some((start, end)) = clip(
                                    start,
                                    end,
                                    -pad,
                                    -pad,
                                    self.width + pad,
                                    self.height + pad,
                                ) {
                                    self.sink.segment(
                                        (start.0 as f32, start.1 as f32),
                                        (end.0 as f32, end.1 as f32),
                                    );
                                }
                            }
                        }
                    }
                }
            }
        } else if let Some((a, b)) = visible {
            self.stroke((a.0 as f32, a.1 as f32), (b.0 as f32, b.1 as f32));
        }
    }

    /// A dash or a line, as this pass draws it: one pixel wide, wide, or
    /// not at all where only a linetype's shapes are left to draw.
    fn stroke(&mut self, a: (f32, f32), b: (f32, f32)) {
        match self.emit {
            Emit::All => self.sink.segment(a, b),
            Emit::Wide(width) => self.sink.wide(a, b, width),
            Emit::Shapes => {}
        }
    }
}

/// The color a shape is drawn in on `background`: ACI 7 is white on dark
/// and black on light, as the rest of the ACI table adapts.
pub(crate) fn ink(color: Color, background: [u8; 3]) -> [u8; 3] {
    match color {
        Color::Rgb { r, g, b } => [r, g, b],
        Color::Index(i) => aci_rgb_on(i, background),
        _ => aci_rgb_on(7, background),
    }
}

/// Solid segments painted as they come; dashed ones collected into one
/// tiny-skia path, and opaque triangles of one color into another, filled.
/// A translucent color paints each pixel once a run in that color, through
/// [`Stamps`].
struct PixmapSink {
    pixmap: Pixmap,
    path: PathBuilder,
    fill: PathBuilder,
    rgba: Option<[u8; 4]>,
    dashed: bool,
    /// The translucent run painting, 0 when the color is opaque.
    run: u32,
    /// What translucent runs have painted, made at the first one.
    stamps: Option<Stamps>,
    /// The gradient painting, if any.
    shading: Option<PartShading>,
}

impl Sink for PixmapSink {
    fn style(&mut self, rgba: [u8; 4], dashed: bool, run: u32) {
        self.flush();
        self.rgba = Some(rgba);
        self.dashed = dashed;
        self.run = run;
    }

    fn segment(&mut self, a: (f32, f32), b: (f32, f32)) {
        if self.dashed {
            self.path.move_to(a.0, a.1);
            self.path.line_to(b.0, b.1);
            return;
        }
        let Some([r, g, b_, alpha]) = self.rgba else {
            return;
        };
        // A fill still pending is of this very color, so painting it over
        // these pixels later changes none of them.
        let (width, height) = (self.pixmap.width(), self.pixmap.height());
        let shift = |p: (f32, f32)| (p.0 + MARGIN_PX, p.1 + MARGIN_PX);
        if let Some(shaded) = self.shading {
            Hairlines::with(self.shaded(shaded.shading), width, height).line(shift(a), shift(b));
        } else if alpha == 255 {
            Hairlines::new(self.pixmap.data_mut(), width, height, [r, g, b_])
                .line(shift(a), shift(b));
        } else {
            Hairlines::with(self.translucent(), width, height).line(shift(a), shift(b));
        }
    }

    fn triangle(&mut self, a: (f32, f32), b: (f32, f32), c: (f32, f32)) {
        if let Some(shading) = self.shading {
            let shift = |p: (f32, f32)| (p.0 + MARGIN_PX, p.1 + MARGIN_PX);
            let (w, h) = (self.pixmap.width(), self.pixmap.height());
            let mut plot = self.shaded(shading.shading);
            fill_convex(&mut plot, w, h, &[shift(a), shift(b), shift(c)]);
            return;
        }
        if self.rgba.is_some_and(|rgba| rgba[3] < 255) {
            // Painted at once, as the wide strokes, each pixel once a run.
            let shift = |p: (f32, f32)| (p.0 + MARGIN_PX, p.1 + MARGIN_PX);
            let (w, h) = (self.pixmap.width(), self.pixmap.height());
            fill_convex(
                &mut self.translucent(),
                w,
                h,
                &[shift(a), shift(b), shift(c)],
            );
            return;
        }
        self.fill.move_to(a.0, a.1);
        self.fill.line_to(b.0, b.1);
        self.fill.line_to(c.0, c.1);
        self.fill.close();
    }

    fn wide(&mut self, a: (f32, f32), b: (f32, f32), width: f32) {
        // Painted at once, pixel centers deciding as for the triangles: the
        // fills were painted when this pass began. Straight into the pixels,
        // not as a tiny-skia path: a drawing of 100,000 wide lines made one
        // path too long to fill in a frame.
        let Some([r, g, b_, alpha]) = self.rgba else {
            return;
        };
        let direction = (f64::from(b.0 - a.0), f64::from(b.1 - a.1));
        let [s0, s1, e0, e1] = crate::lineweights::corner_offsets(direction, width);
        let (ax, ay) = (a.0 + MARGIN_PX, a.1 + MARGIN_PX);
        let (bx, by) = (b.0 + MARGIN_PX, b.1 + MARGIN_PX);
        let corners = [
            (ax + s0[0], ay + s0[1]),
            (ax + s1[0], ay + s1[1]),
            (bx + e0[0], by + e0[1]),
            (bx + e1[0], by + e1[1]),
        ];
        let (w, h) = (self.pixmap.width(), self.pixmap.height());
        if alpha == 255 {
            let mut plot = Opaque::new(self.pixmap.data_mut(), [r, g, b_]);
            fill_convex(&mut plot, w, h, &corners);
        } else {
            fill_convex(&mut self.translucent(), w, h, &corners);
        }
    }

    fn shade(&mut self, shading: Option<PartShading>) {
        if self.shading.is_none() {
            // What was drawn before it stays under it.
            self.flush();
        }
        self.shading = shading;
    }
}

impl PixmapSink {
    /// The translucent color painting, through the stamps, made the first
    /// time.
    fn translucent(&mut self) -> Translucent<'_> {
        let [r, g, b, alpha] = self.rgba.unwrap_or([0, 0, 0, 255]);
        let pixels = (self.pixmap.width() * self.pixmap.height()) as usize;
        Translucent {
            stamps: self.stamps.get_or_insert_with(|| Stamps::sized(pixels)),
            pixels: self.pixmap.data_mut(),
            rgba: [r, g, b, alpha],
            run: self.run,
            // A color is never seen at an opacity of 0, the high byte of
            // the few parts there are.
            part: self
                .shading
                .map_or([r, g, b, alpha], |s| s.part.to_le_bytes()),
        }
    }

    /// The colors `shading` has, at the opacity and in the run of the color
    /// painting.
    fn shaded(&mut self, shading: Shading) -> Shaded<'_> {
        let width = self.pixmap.width() as usize;
        let ink = if self.rgba.is_some_and(|rgba| rgba[3] < 255) {
            Ink::Translucent(self.translucent())
        } else {
            Ink::Opaque(Opaque::new(self.pixmap.data_mut(), [0; 3]))
        };
        Shaded {
            ink,
            shading,
            width,
            margin: f64::from(MARGIN_PX),
        }
    }

    fn flush(&mut self) {
        self.flush_fill();
        self.flush_dashes();
    }

    fn flush_fill(&mut self) {
        let fill = std::mem::replace(&mut self.fill, PathBuilder::new());
        if let (Some(path), Some([r, g, b, _])) = (fill.finish(), self.rgba) {
            // Only opaque triangles wait here.
            let mut paint = Paint::default();
            paint.set_color_rgba8(r, g, b, 255);
            // Pixel centers decide, as the GPU's triangles: both the same.
            paint.anti_alias = false;
            self.pixmap.fill_path(
                &path,
                &paint,
                FillRule::Winding,
                Transform::from_translate(MARGIN_PX, MARGIN_PX),
                None,
            );
        }
    }

    /// Dashed outlines, the one stroke still left to tiny-skia: few, and
    /// its dashing is what the GPU's matches (`DASH_PX`). A translucent
    /// one at its opacity, blended as tiny-skia blends.
    fn flush_dashes(&mut self) {
        let builder = std::mem::replace(&mut self.path, PathBuilder::new());
        let (Some(path), Some([r, g, b, alpha])) = (builder.finish(), self.rgba) else {
            return;
        };
        let mut paint = Paint::default();
        paint.set_color_rgba8(r, g, b, alpha);
        paint.anti_alias = true;
        let stroke = Stroke {
            width: 0.0, // a hairline, as `Hairlines` draws the solid ones
            dash: StrokeDash::new(DASH_PX.to_vec(), 0.0),
            ..Stroke::default()
        };
        self.pixmap.stroke_path(
            &path,
            &paint,
            &stroke,
            Transform::from_translate(MARGIN_PX, MARGIN_PX),
            None,
        );
    }
}

/// Fills a convex polygon given in pixels (y down) through `plot`, over
/// `width` × `height` pixels: every pixel whose center is inside, as a
/// triangle is rasterized without antialiasing. A row's span holds the
/// centers from its left edge up to, not on, its right one.
pub(crate) fn fill_convex(plot: &mut impl Plot, width: u32, height: u32, corners: &[(f32, f32)]) {
    if corners
        .iter()
        .any(|c| !(c.0.is_finite() && c.1.is_finite()))
    {
        return;
    }
    let (min_y, max_y) = corners
        .iter()
        .fold((f32::INFINITY, f32::NEG_INFINITY), |(lo, hi), c| {
            (lo.min(c.1), hi.max(c.1))
        });
    // Rows whose centers y + 0.5 lie in [min_y, max_y).
    let first = (min_y - 0.5).ceil().max(0.0);
    let last = ((max_y - 0.5).ceil() - 1.0).min(height as f32 - 1.0);
    // The corners are finite, so these are: a row with no center inside
    // gives first > last, and an edge-less row infinities that compare so.
    if first > last {
        return;
    }
    let row_pixels = width as usize;
    for y in first as u32..=last as u32 {
        let yc = y as f32 + 0.5;
        let (mut left, mut right) = (f32::INFINITY, f32::NEG_INFINITY);
        for i in 0..corners.len() {
            let (p, q) = (corners[i], corners[(i + 1) % corners.len()]);
            // Each edge holds its upper end, not its lower one.
            let (top, bottom) = if p.1 <= q.1 { (p, q) } else { (q, p) };
            if !(top.1 <= yc && yc < bottom.1) {
                continue;
            }
            let x = top.0 + (yc - top.1) * (bottom.0 - top.0) / (bottom.1 - top.1);
            left = left.min(x);
            right = right.max(x);
        }
        // Columns whose centers x + 0.5 lie in [left, right).
        let x0 = (left - 0.5).ceil().max(0.0);
        let x1 = ((right - 0.5).ceil() - 1.0).min(width as f32 - 1.0);
        if x0 > x1 {
            continue;
        }
        let row = y as usize * row_pixels;
        plot.span(row + x0 as usize, row + x1 as usize + 1);
    }
}

/// Sutherland–Hodgman: the part of a convex polygon inside the rectangle,
/// in `f64`, its corners in order; fewer than three when nothing is left.
pub(crate) fn clip_polygon(
    polygon: &[(f64, f64)],
    x0: f64,
    y0: f64,
    x1: f64,
    y1: f64,
) -> Vec<(f64, f64)> {
    type Inside = fn((f64, f64), f64) -> bool;
    type Cross = fn((f64, f64), (f64, f64), f64) -> (f64, f64);
    let at_x: Cross = |a, b, x| (x, a.1 + (b.1 - a.1) * (x - a.0) / (b.0 - a.0));
    let at_y: Cross = |a, b, y| (a.0 + (b.0 - a.0) * (y - a.1) / (b.1 - a.1), y);
    let edges: [(Inside, Cross, f64); 4] = [
        (|p, x| p.0 >= x, at_x, x0),
        (|p, x| p.0 <= x, at_x, x1),
        (|p, y| p.1 >= y, at_y, y0),
        (|p, y| p.1 <= y, at_y, y1),
    ];
    let mut out = polygon.to_vec();
    for (inside, cross, limit) in edges {
        let input = std::mem::take(&mut out);
        let Some(&last) = input.last() else {
            break;
        };
        let mut previous = last;
        for &p in &input {
            match (inside(p, limit), inside(previous, limit)) {
                (true, true) => out.push(p),
                (true, false) => {
                    out.push(cross(previous, p, limit));
                    out.push(p);
                }
                (false, true) => out.push(cross(previous, p, limit)),
                (false, false) => {}
            }
            previous = p;
        }
    }
    out
}

/// Liang–Barsky: the part of segment `a`–`b` inside the rectangle, if any.
pub(crate) fn clip(
    a: (f64, f64),
    b: (f64, f64),
    x0: f64,
    y0: f64,
    x1: f64,
    y1: f64,
) -> Option<((f64, f64), (f64, f64))> {
    if !(a.0.is_finite() && a.1.is_finite() && b.0.is_finite() && b.1.is_finite()) {
        return None;
    }
    let (dx, dy) = (b.0 - a.0, b.1 - a.1);
    let inside = |p: (f64, f64)| x0 <= p.0 && p.0 <= x1 && y0 <= p.1 && p.1 <= y1;
    if inside(a) && inside(b) {
        // The whole of it, as the arithmetic below gives it to the last bit.
        return Some((a, (a.0 + dx, a.1 + dy)));
    }
    let (mut t0, mut t1) = (0.0_f64, 1.0_f64);
    for (p, q) in [
        (-dx, a.0 - x0),
        (dx, x1 - a.0),
        (-dy, a.1 - y0),
        (dy, y1 - a.1),
    ] {
        if p == 0.0 {
            if q < 0.0 {
                return None;
            }
        } else {
            let t = q / p;
            if p < 0.0 {
                t0 = t0.max(t);
            } else {
                t1 = t1.min(t);
            }
            if t0 > t1 {
                return None;
            }
        }
    }
    Some((
        (a.0 + t0 * dx, a.1 + t0 * dy),
        (a.0 + t1 * dx, a.1 + t1 * dy),
    ))
}

#[cfg(test)]
#[path = "raster_tests.rs"]
pub(crate) mod tests;

#[cfg(test)]
#[path = "transparency_tests.rs"]
pub(crate) mod transparency_tests;

#[cfg(test)]
#[path = "hatch_tests.rs"]
pub(crate) mod hatch_tests;
