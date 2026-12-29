//! What of a sheet its page setup plots, how large and where on the paper
//! (ADR 0074 D5, D6), read and written as AutoCAD keeps it.
//!
//! The scale a page is plotted at is also what tells how large its paper is
//! on the sheet, so a page is written so that its sheet stays as it was: a
//! whole sheet that is not at its own size and place is written as a window
//! of its size, which every program reads.

use acadrust::Handle;
use acadrust::objects::Layout as CodecLayout;
use arq_geometry::{Bounds2, Point2};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{LayoutId, Page, base_unit, sheet_unit, turn_of};
use crate::plot_options::PlotOptions;

/// What is plotted (code 74).
pub(crate) const EXTENTS: i16 = 1;
pub(crate) const WINDOW: i16 = 4;
pub(crate) const LAYOUT: i16 = 5;
/// The scales with a number of their own (code 75): to fit, none, 1:1.
pub(crate) const TO_FIT: i16 = 0;
pub(crate) const CUSTOM: i16 = 1;
pub(crate) const ONE_TO_ONE: i16 = 16;
/// How many millimetres two places may differ by and be the same.
const SAME: f64 = 0.01;

/// What of a sheet is plotted.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlotArea {
    /// The sheet, its margins too, as it is: paper onto paper.
    Layout,
    /// What is drawn on it, wherever it is.
    Extents,
    /// What is inside this box of the sheet, and nothing else.
    Window(Bounds2),
    /// What the screen shows of model space; of a sheet, its extents.
    Display,
}

/// How large it is plotted.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlotScale {
    /// As large as fits on the paper.
    Fit,
    /// Millimetres of paper for each millimetre of the sheet.
    Ratio(f64),
}

/// Where on the paper it goes.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlotOffset {
    /// In the middle.
    Centred,
    /// This far, in millimetres to the right and up, from the paper's lower
    /// left corner when the whole sheet is plotted, else from its printable
    /// area's.
    At(f64, f64),
}

/// What of a sheet is plotted, how large and where.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PlotPlacing {
    /// What of it.
    pub area: PlotArea,
    /// Whether its page says another area than [`area`](Self::area), one we
    /// do not offer: the limits, what the screen shows or a named view.
    pub other_area: bool,
    /// How large.
    pub scale: PlotScale,
    /// Where on the paper.
    pub offset: PlotOffset,
    /// Whether the page is turned half around.
    pub upside_down: bool,
}

impl Default for PlotPlacing {
    /// The sheet as it is.
    fn default() -> Self {
        Self {
            area: PlotArea::Layout,
            other_area: false,
            scale: PlotScale::Ratio(1.0),
            offset: PlotOffset::At(0.0, 0.0),
            upside_down: false,
        }
    }
}

impl PlotPlacing {
    /// Whether it is the whole sheet at its size and place. On its own paper
    /// fitting it, or centring it, changes nothing.
    fn is_the_sheet(&self) -> bool {
        self.area == PlotArea::Layout
            && match self.scale {
                PlotScale::Fit => true,
                PlotScale::Ratio(ratio) => {
                    ratio == 1.0
                        && matches!(self.offset, PlotOffset::Centred | PlotOffset::At(0.0, 0.0))
                }
            }
    }

    /// Refuses one with a number that is none.
    pub(crate) fn check(&self) -> DocumentResult<()> {
        if self.is_possible() {
            return Ok(());
        }
        Err(arq_geometry::GeometryError::OutOfRange {
            what: "plot area, scale and offset",
        }
        .into())
    }

    fn is_possible(&self) -> bool {
        let scale = match self.scale {
            PlotScale::Fit => true,
            PlotScale::Ratio(ratio) => ratio.is_finite() && ratio > 0.0,
        };
        let offset = match self.offset {
            PlotOffset::Centred => true,
            PlotOffset::At(x, y) => x.is_finite() && y.is_finite(),
        };
        let area = match self.area {
            PlotArea::Window(window) => window.width() > 0.0 && window.height() > 0.0,
            _ => true,
        };
        scale && offset && area
    }
}

/// What the page setup of `layout` plots, whose sheet is `unit` millimetres
/// a unit and has this paper on it.
pub(crate) fn read_placing(
    layout: &CodecLayout,
    unit: f64,
    margins: [f64; 4],
    paper: Option<Bounds2>,
    turn: i16,
) -> PlotPlacing {
    let upside_down = matches!(turn, 2 | 3);
    if layout.plot_type == LAYOUT {
        return PlotPlacing {
            upside_down,
            ..PlotPlacing::default()
        };
    }
    let flags = &layout.plot_flags;
    let scale = if flags.use_standard_scale && layout.plot_scale_type == TO_FIT {
        PlotScale::Fit
    } else {
        let ratio = layout.plot_scale_numerator / layout.plot_scale_denominator;
        let ratio = ratio * base_unit(layout) / unit;
        PlotScale::Ratio(if ratio.is_finite() && ratio > 0.0 {
            ratio
        } else {
            1.0
        })
    };
    let offset = |left: f64, bottom: f64| {
        if flags.plot_centered {
            PlotOffset::Centred
        } else {
            PlotOffset::At(layout.plot_origin_x + left, layout.plot_origin_y + bottom)
        }
    };
    let window = window_of(layout).filter(|_| layout.plot_type == WINDOW);
    let near = |a: Point2, b: Point2| {
        ((a.x() - b.x()) * unit).abs() < SAME && ((a.y() - b.y()) * unit).abs() < SAME
    };
    let whole = window.zip(paper).is_some_and(|(window, paper)| {
        near(window.min(), paper.min()) && near(window.max(), paper.max())
    });
    if whole && scale != PlotScale::Fit {
        return PlotPlacing {
            scale,
            offset: offset(margins[0], margins[1]),
            upside_down,
            ..PlotPlacing::default()
        };
    }
    PlotPlacing {
        area: window.map_or(PlotArea::Extents, PlotArea::Window),
        other_area: layout.plot_type != EXTENTS && window.is_none(),
        scale,
        offset: offset(0.0, 0.0),
        upside_down,
    }
}

/// The window a page setup plots, when it has a size.
pub(crate) fn window_of(layout: &CodecLayout) -> Option<Bounds2> {
    let from = Point2::new(layout.plot_window_min_x, layout.plot_window_min_y).ok()?;
    let to = Point2::new(layout.plot_window_max_x, layout.plot_window_max_y).ok()?;
    let window = Bounds2::new(from, to);
    (window.width() > 0.0 && window.height() > 0.0).then_some(window)
}

impl Document {
    /// Keeps in the page of the layout `id` how it is plotted: its plot
    /// style table as [`set_plot_styles`](Self::set_plot_styles) does, its
    /// options, and with `placing` what of it is plotted, how large and
    /// where. The sheet stays as it is seen.
    ///
    /// A sheet whose page was already plotted at a scale cannot say another
    /// without changing: then the placing it had is kept, and reading it
    /// tells.
    pub fn set_plot_setup(
        &mut self,
        id: LayoutId,
        plot_styles: &str,
        options: PlotOptions,
        placing: Option<&PlotPlacing>,
    ) -> DocumentResult<()> {
        let page = self
            .layout(id)
            .ok_or(DocumentError::LayoutNotFound(id))?
            .page;
        if let Some(placing) = placing {
            placing.check()?;
        }
        self.set_plot_styles(&[id], plot_styles)?;
        if options.transparency != page.options.transparency {
            self.put_plot_transparency(Handle::new(id), options.transparency)?;
        }
        self.change_plotting(&[id], |layout| {
            put_options(layout, options);
            if let Some(placing) = placing.filter(|placing| **placing != page.placing) {
                put_placing(layout, &page, placing);
            }
        })?;
        self.leave_setup(id, &page)
    }
}

pub(crate) fn put_options(layout: &mut CodecLayout, options: PlotOptions) {
    let flags = &mut layout.plot_flags;
    flags.print_lineweights = options.lineweights;
    flags.scale_lineweights = options.scale_lineweights;
    flags.plot_plot_styles = options.plot_styles;
    flags.draw_viewports_first = options.paper_on_top;
}

/// Writes `placing` in the page setup of `layout`, whose page is `page`.
pub(crate) fn put_placing(layout: &mut CodecLayout, page: &Page, placing: &PlotPlacing) {
    let before = layout.clone();
    put_area(layout, page, placing);
    // Its sheet is the same, or it is not written.
    let same = |a: f64, b: f64| (a - b).abs() <= 1e-9 * b.abs();
    if !same(sheet_unit(layout), page.unit) {
        *layout = before;
    }
    if placing.upside_down != page.placing.upside_down {
        let turn = turn_of(layout, sheet_unit(layout));
        let sideways = i16::from(matches!(turn, 1 | 3));
        layout.plot_rotation = sideways + 2 * i16::from(placing.upside_down);
        let margins = stored_margins(layout.plot_rotation, page.margins);
        [
            layout.plot_margin_left,
            layout.plot_margin_bottom,
            layout.plot_margin_right,
            layout.plot_margin_top,
        ] = margins;
    }
}

fn put_area(layout: &mut CodecLayout, page: &Page, placing: &PlotPlacing) {
    let as_it_is = page.unit / base_unit(layout);
    let mut put_scale = |ratio: f64, standard: i16| {
        // One of the two is 1, as people write scales.
        let (paper, drawing) = if ratio >= 1.0 {
            (ratio, 1.0)
        } else {
            (1.0, 1.0 / ratio)
        };
        (layout.plot_scale_numerator, layout.plot_scale_denominator) = (paper, drawing);
        layout.plot_scale_factor = ratio;
        layout.plot_scale_type = if ratio == 1.0 && standard == CUSTOM {
            ONE_TO_ONE
        } else {
            standard
        };
        layout.plot_flags.use_standard_scale = layout.plot_scale_type != CUSTOM;
    };
    if placing.is_the_sheet() {
        if layout.plot_type != LAYOUT {
            put_scale(as_it_is, CUSTOM);
            layout.plot_type = LAYOUT;
            layout.plot_flags.plot_centered = false;
            // Where its paper is, for who places it by its margins.
            let corner = page.paper.map_or((0.0, 0.0), |paper| {
                (paper.min().x() * page.unit, paper.min().y() * page.unit)
            });
            layout.plot_origin_x = -(page.margins[0] + corner.0);
            layout.plot_origin_y = -(page.margins[1] + corner.1);
        }
    } else {
        match placing.scale {
            // Fitted, its numbers say nothing but how large the paper is.
            PlotScale::Fit => put_scale(as_it_is, TO_FIT),
            PlotScale::Ratio(ratio) => put_scale(ratio * as_it_is, CUSTOM),
        }
        let whole = placing.area == PlotArea::Layout;
        let window = match placing.area {
            PlotArea::Extents | PlotArea::Display => None,
            PlotArea::Window(window) => Some(window),
            PlotArea::Layout => page.paper,
        };
        layout.plot_type = if window.is_some() { WINDOW } else { EXTENTS };
        if let Some(window) = window {
            (layout.plot_window_min_x, layout.plot_window_min_y) =
                (window.min().x(), window.min().y());
            (layout.plot_window_max_x, layout.plot_window_max_y) =
                (window.max().x(), window.max().y());
        }
        let (x, y) = match placing.offset {
            PlotOffset::Centred => (0.0, 0.0),
            PlotOffset::At(x, y) if whole => (x - page.margins[0], y - page.margins[1]),
            PlotOffset::At(x, y) => (x, y),
        };
        (layout.plot_origin_x, layout.plot_origin_y) = (x, y);
        layout.plot_flags.plot_centered = placing.offset == PlotOffset::Centred;
    }
    if let Some(paper) = page.paper {
        layout.min_limits = (paper.min().x(), paper.min().y());
        layout.max_limits = (paper.max().x(), paper.max().y());
    }
}

/// The margins of the paper upright, as a page setup keeps them, of a sheet
/// turned `rotation` quarters that has these: left, bottom, right and top.
pub(crate) fn stored_margins(rotation: i16, seen: [f64; 4]) -> [f64; 4] {
    let [left, bottom, right, top] = seen;
    match rotation {
        1 => [top, left, bottom, right],
        2 => [right, top, left, bottom],
        3 => [bottom, right, top, left],
        _ => seen,
    }
}

#[cfg(test)]
#[path = "plot_placing_tests.rs"]
mod tests;
