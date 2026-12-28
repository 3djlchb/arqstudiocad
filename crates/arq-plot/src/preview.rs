//! How a sheet will come out, seen on the screen before it is plotted (ADR
//! 0074 D1): the same marks the PDF gets, painted. So the two cannot differ.

use arq_render::{
    PICTURE_DOTS, POINTS_PER_MM, PlotInk, PlotInside, PlotSink, PlotStep, PlotStroke, PlotTriangle,
    SheetScene,
};
use tiny_skia::{
    Color, FillRule, FilterQuality, LineCap, LineJoin, Mask, Paint, Path, PathBuilder, Pixmap,
    PixmapPaint, PremultipliedColorU8, Rect, Shader, Stroke, Transform,
};

use arq_core::{PlotEnd, PlotJoin};

use crate::pdf::MITER;
use crate::placing::{Placed, PlotSetup, place};
use crate::{PlotProblem, draw};

/// The thinnest a line is seen, in dots of the screen: thinner, a sheet seen
/// from afar would fade out.
const THINNEST: f64 = 0.7;
/// The largest view there is.
const LARGEST: u32 = 16_384;

/// What of the paper a view shows.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PreviewView {
    /// How large it is, in dots.
    pub width: u32,
    /// How large it is, in dots.
    pub height: u32,
    /// Dots to a millimetre of paper.
    pub scale: f64,
    /// Where the paper's upper left corner is, in dots from the view's.
    pub left: f64,
    /// Where the paper's upper left corner is, in dots from the view's.
    pub top: f64,
}

/// A sheet as it will come out.
#[derive(Clone, Debug)]
pub struct Preview {
    /// Where the sheet went.
    pub placed: Placed,
    /// How many objects have a dashed box in their place.
    pub missing: usize,
    /// Red, green, blue and how opaque, of each dot, from the top; the first
    /// three multiplied by the last. Out of the paper there is nothing.
    pub pixels: Vec<u8>,
}

/// Paints `sheet`, made by [`SheetScene::build_to_plot`], as `setup` plots
/// it, in `view`.
pub fn preview(
    sheet: &SheetScene,
    setup: &PlotSetup,
    view: &PreviewView,
) -> Result<Preview, PlotProblem> {
    let mut placed = place(sheet, setup)?;
    let possible = view.scale.is_finite()
        && view.scale > 0.0
        && view.left.is_finite()
        && view.top.is_finite()
        && view.width <= LARGEST
        && view.height <= LARGEST;
    let size = Pixmap::new(view.width, view.height).filter(|_| possible);
    let mut pixels = size.ok_or(PlotProblem::Size)?;
    let (wide, high) = (
        placed.paper.0 * POINTS_PER_MM,
        placed.paper.1 * POINTS_PER_MM,
    );
    let scale = view.scale / POINTS_PER_MM;
    let to_dots = if setup.upside_down {
        Placing {
            x: view.left + wide * scale,
            y: view.top,
            across: -scale,
            up: scale,
        }
    } else {
        Placing {
            x: view.left,
            y: view.top + high * scale,
            across: scale,
            up: -scale,
        }
    };
    let paper = [0.0, 0.0, wide, high];
    // What of the paper is in the view, in points.
    let corners = [
        to_dots.back(0.0, 0.0),
        to_dots.back(f64::from(view.width), f64::from(view.height)),
    ];
    let seen = [
        corners[0].0.min(corners[1].0).max(paper[0]),
        corners[0].1.min(corners[1].1).max(paper[1]),
        corners[0].0.max(corners[1].0).min(paper[2]),
        corners[0].1.max(corners[1].1).min(paper[3]),
    ];
    let mut missing = 0;
    if seen[0] < seen[2] && seen[1] < seen[3] {
        placed.place.seen = seen;
        let mut painter = Painter {
            pixels: &mut pixels,
            to_dots,
            scale,
            inside: None,
            kept: Vec::new(),
            picture: None,
        };
        painter.paper(paper);
        // No finer than the PDF's, which is what comes out.
        missing = draw(sheet, setup, &placed, scale.min(PICTURE_DOTS), &mut painter);
    }
    Ok(Preview {
        placed,
        missing,
        pixels: pixels.take(),
    })
}

/// How the paper's points go onto the view's dots.
#[derive(Clone, Copy)]
struct Placing {
    x: f64,
    y: f64,
    across: f64,
    up: f64,
}

impl Placing {
    fn at(&self, [x, y]: [f64; 2]) -> (f32, f32) {
        (
            (self.x + x * self.across) as f32,
            (self.y + y * self.up) as f32,
        )
    }

    fn back(&self, x: f64, y: f64) -> (f64, f64) {
        ((x - self.x) / self.across, (y - self.y) / self.up)
    }
}

/// A picture whose rows are coming.
struct Picture {
    from: [f64; 2],
    to: [f64; 2],
    bare: bool,
    dots: Pixmap,
    /// How many of its dots came.
    came: usize,
}

/// Paints the marks of a sheet.
struct Painter<'a> {
    pixels: &'a mut Pixmap,
    to_dots: Placing,
    scale: f64,
    /// What is inside of what was entered, and what was before each.
    inside: Option<Mask>,
    kept: Vec<Option<Mask>>,
    picture: Option<Picture>,
}

impl Painter<'_> {
    /// The blank paper.
    fn paper(&mut self, [x0, y0, x1, y1]: [f64; 4]) {
        let (a, b) = (self.to_dots.at([x0, y0]), self.to_dots.at([x1, y1]));
        let rect = Rect::from_ltrb(a.0.min(b.0), a.1.min(b.1), a.0.max(b.0), a.1.max(b.1));
        if let Some(rect) = rect {
            let white = plain(PlotInk {
                rgb: [255; 3],
                opacity: 255,
            });
            self.pixels
                .fill_rect(rect, &white, Transform::identity(), None);
        }
    }

    fn path(&self, steps: &[PlotStep]) -> Option<Path> {
        let mut path = PathBuilder::new();
        for step in steps {
            match *step {
                PlotStep::Move(p) => {
                    let (x, y) = self.to_dots.at(p);
                    path.move_to(x, y);
                }
                PlotStep::Line(p) => {
                    let (x, y) = self.to_dots.at(p);
                    path.line_to(x, y);
                }
                PlotStep::Curve(p, q, to) => {
                    let [p, q, to] = [p, q, to].map(|p| self.to_dots.at(p));
                    path.cubic_to(p.0, p.1, q.0, q.1, to.0, to.1);
                }
                PlotStep::Close => path.close(),
            }
        }
        path.finish()
    }

    /// Paints the picture, once all its rows came.
    fn end_picture(&mut self) {
        let Some(picture) = self.picture.take() else {
            return;
        };
        let (from, to) = (self.to_dots.at(picture.from), self.to_dots.at(picture.to));
        let (columns, rows) = (picture.dots.width() as f32, picture.dots.height() as f32);
        // Its first row is its top.
        let place = Transform::from_row(
            (to.0 - from.0) / columns,
            0.0,
            0.0,
            (from.1 - to.1) / rows,
            from.0,
            to.1,
        );
        let paint = PixmapPaint {
            quality: if (place.sx.abs() - 1.0).abs() < 0.05 {
                FilterQuality::Nearest
            } else {
                FilterQuality::Bilinear
            },
            ..PixmapPaint::default()
        };
        self.pixels.draw_pixmap(
            0,
            0,
            picture.dots.as_ref(),
            &paint,
            place,
            self.inside.as_ref(),
        );
    }
}

fn plain(ink: PlotInk) -> Paint<'static> {
    let [r, g, b] = ink.rgb;
    Paint {
        shader: Shader::SolidColor(Color::from_rgba8(r, g, b, ink.opacity)),
        ..Paint::default()
    }
}

impl PlotSink for Painter<'_> {
    fn enter(&mut self, outlines: &[Vec<[f64; 2]>]) {
        self.kept.push(self.inside.clone());
        let steps: Vec<PlotStep> = outlines
            .iter()
            .filter(|outline| !outline.is_empty())
            .flat_map(|outline| {
                let steps = outline.iter().enumerate().map(|(i, &p)| {
                    if i == 0 {
                        PlotStep::Move(p)
                    } else {
                        PlotStep::Line(p)
                    }
                });
                steps.chain([PlotStep::Close])
            })
            .collect();
        let Some(mut inside) = Mask::new(self.pixels.width(), self.pixels.height()) else {
            return;
        };
        // Nothing is inside no outline.
        if let Some(path) = self.path(&steps) {
            inside.fill_path(&path, FillRule::EvenOdd, true, Transform::identity());
            if let Some(before) = &self.inside {
                for (now, before) in inside.data_mut().iter_mut().zip(before.data()) {
                    *now = (u16::from(*now) * u16::from(*before) / 255) as u8;
                }
            }
        }
        self.inside = Some(inside);
    }

    fn leave(&mut self) {
        self.end_picture();
        if let Some(before) = self.kept.pop() {
            self.inside = before;
        }
    }

    fn layer(&mut self, _name: Option<&str>) {}

    fn fill(&mut self, ink: PlotInk, path: &[PlotStep], inside: PlotInside) {
        let Some(path) = self.path(path) else {
            return;
        };
        let rule = match inside {
            PlotInside::Odd => FillRule::EvenOdd,
            PlotInside::Any => FillRule::Winding,
        };
        self.pixels.fill_path(
            &path,
            &plain(ink),
            rule,
            Transform::identity(),
            self.inside.as_ref(),
        );
    }

    fn stroke(&mut self, ink: PlotInk, stroke: PlotStroke, path: &[PlotStep]) {
        let Some(path) = self.path(path) else {
            return;
        };
        let stroke = Stroke {
            width: (stroke.width * self.scale).max(THINNEST) as f32,
            miter_limit: f32::from(MITER),
            line_cap: match stroke.end {
                PlotEnd::Butt => LineCap::Butt,
                PlotEnd::Round => LineCap::Round,
                PlotEnd::Square | PlotEnd::Diamond => LineCap::Square,
            },
            line_join: match stroke.join {
                PlotJoin::Miter => LineJoin::Miter,
                PlotJoin::Round => LineJoin::Round,
                PlotJoin::Bevel | PlotJoin::Diamond => LineJoin::Bevel,
            },
            dash: None,
        };
        self.pixels.stroke_path(
            &path,
            &plain(ink),
            &stroke,
            Transform::identity(),
            self.inside.as_ref(),
        );
    }

    fn shade(&mut self, opacity: u8, triangles: &[PlotTriangle]) {
        let (columns, rows) = (self.pixels.width() as usize, self.pixels.height() as usize);
        let inside = self.inside.as_ref().map(Mask::data);
        for t in triangles {
            let [a, b, c] = t.corners.map(|p| self.to_dots.at(p));
            let area = (b.0 - a.0) * (c.1 - a.1) - (b.1 - a.1) * (c.0 - a.0);
            if area == 0.0 || !area.is_finite() {
                continue;
            }
            // Of the dots whose middle may be in it.
            let span = |a: f32, b: f32, c: f32, most: usize| {
                let from = (a.min(b).min(c) - 0.5).ceil().max(0.0) as usize;
                let to = (a.max(b).max(c) + 0.5).floor().max(0.0) as usize;
                from..to.min(most)
            };
            for row in span(a.1, b.1, c.1, rows) {
                for column in span(a.0, b.0, c.0, columns) {
                    let (x, y) = (column as f32 + 0.5, row as f32 + 0.5);
                    let v = ((x - a.0) * (c.1 - a.1) - (y - a.1) * (c.0 - a.0)) / area;
                    let w = ((b.0 - a.0) * (y - a.1) - (b.1 - a.1) * (x - a.0)) / area;
                    let u = 1.0 - v - w;
                    if u < 0.0 || v < 0.0 || w < 0.0 {
                        continue;
                    }
                    let at = row * columns + column;
                    let seen = inside.map_or(255, |inside| inside[at]);
                    let alpha = f32::from(opacity) * f32::from(seen) / 255.0;
                    let part = |i: usize| {
                        let [p, q, r] = t.colors.map(|color| f32::from(color[i]));
                        p * u + q * v + r * w
                    };
                    let below = self.pixels.pixels()[at];
                    let over = |new: f32, below: u8| {
                        let mixed = (new * alpha + f32::from(below) * (255.0 - alpha)) / 255.0;
                        mixed.round() as u8
                    };
                    let whole = over(255.0, below.alpha());
                    let mixed = PremultipliedColorU8::from_rgba(
                        over(part(0), below.red()).min(whole),
                        over(part(1), below.green()).min(whole),
                        over(part(2), below.blue()).min(whole),
                        whole,
                    );
                    if let Some(mixed) = mixed {
                        self.pixels.pixels_mut()[at] = mixed;
                    }
                }
            }
        }
    }

    fn picture(&mut self, from: [f64; 2], to: [f64; 2], columns: u32, rows: u32, bare: bool) {
        self.end_picture();
        self.picture = Pixmap::new(columns, rows).map(|dots| Picture {
            from,
            to,
            bare,
            dots,
            came: 0,
        });
    }

    fn picture_rows(&mut self, rgb: &[u8]) {
        let Some(picture) = &mut self.picture else {
            return;
        };
        let from = picture.came.min(picture.dots.pixels().len());
        let dots = &mut picture.dots.pixels_mut()[from..];
        for (dot, &[r, g, b]) in dots.iter_mut().zip(rgb.as_chunks::<3>().0) {
            let nothing = picture.bare && [r, g, b] == [255; 3];
            if let Some(color) = PremultipliedColorU8::from_rgba(r, g, b, 255).filter(|_| !nothing)
            {
                *dot = color;
            }
        }
        picture.came = from + rgb.len() / 3;
    }
}

#[cfg(test)]
#[path = "preview_tests.rs"]
mod tests;
