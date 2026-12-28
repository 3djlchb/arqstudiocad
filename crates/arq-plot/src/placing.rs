//! Where a sheet goes on the paper it is plotted on (ADR 0074 D6): what of
//! it, at what scale and how far from the corner.

use arq_geometry::{Bounds2, Point2};
use arq_render::{POINTS_PER_MM, PlotPlace, SheetScene};

use crate::PlotProblem;

/// The largest side of a page every reader opens, in millimetres (200
/// inches).
const LARGEST: f64 = 5080.0;
/// How many millimetres may be missing for something to fit: rounding.
const SLACK: f64 = 0.01;

/// What of a sheet is plotted.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum PlotArea {
    /// The sheet, its margins too, as it is: paper onto paper.
    Layout,
    /// What is drawn on it, wherever it is.
    Extents,
    /// What is inside this box of the sheet, and nothing else.
    Window(Bounds2),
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

/// How a sheet is plotted.
#[derive(Clone, Debug, PartialEq)]
pub struct PlotSetup {
    /// The paper's width and height in millimetres; the sheet's own when
    /// `None`.
    pub paper: Option<(f64, f64)>,
    /// What of the paper is kept free, in millimetres: left, bottom, right
    /// and top. The sheet's own when `None`.
    pub margins: Option<[f64; 4]>,
    /// What of the sheet is plotted.
    pub area: PlotArea,
    /// How large.
    pub scale: PlotScale,
    /// Where on the paper.
    pub offset: PlotOffset,
    /// Whether the page is turned half around.
    pub upside_down: bool,
    /// Whether each line is as wide as its lineweight; else as thin as can
    /// be.
    pub lineweights: bool,
    /// Whether the lineweights are scaled with the sheet.
    pub scale_lineweights: bool,
    /// Whether what is translucent is plotted so.
    pub transparency: bool,
    /// Whether the PDF has the drawing's layers.
    pub layers: bool,
    /// Whether the paper's own objects go over what the viewports show.
    pub paper_on_top: bool,
    /// How wide a line of the default lineweight is, in millimetres.
    pub default_mm: f64,
    /// The PDF's title.
    pub title: String,
    /// The program that makes it.
    pub creator: String,
}

impl Default for PlotSetup {
    /// The sheet as it is.
    fn default() -> Self {
        Self {
            paper: None,
            margins: None,
            area: PlotArea::Layout,
            scale: PlotScale::Ratio(1.0),
            offset: PlotOffset::At(0.0, 0.0),
            upside_down: false,
            lineweights: true,
            scale_lineweights: false,
            transparency: true,
            layers: true,
            paper_on_top: true,
            default_mm: 0.25,
            title: String::new(),
            creator: String::new(),
        }
    }
}

/// Where a sheet went.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Placed {
    /// The paper's width and height in millimetres.
    pub paper: (f64, f64),
    /// Millimetres of paper for each millimetre of the sheet.
    pub scale: f64,
    /// Whether all that was asked for is on the paper.
    pub fits: bool,
    pub(crate) place: PlotPlace,
    /// What nothing is plotted out of, in points.
    pub(crate) only: Option<[f64; 4]>,
}

pub(crate) fn place(sheet: &SheetScene, setup: &PlotSetup) -> Result<Placed, PlotProblem> {
    let page = sheet.page();
    let paper = setup.paper.or(page.size).ok_or(PlotProblem::Nothing)?;
    if ![paper.0, paper.1]
        .iter()
        .all(|side| *side > 0.0 && *side <= LARGEST)
    {
        return Err(PlotProblem::Size);
    }
    let whole = setup.area == PlotArea::Layout;
    let area = match setup.area {
        PlotArea::Layout => page.paper.ok_or(PlotProblem::Nothing)?,
        PlotArea::Extents => drawn(sheet).ok_or(PlotProblem::Nothing)?,
        PlotArea::Window(area) => area,
    };
    // The sheet's paper onto the paper, corner on corner; anything else in
    // what the printer reaches.
    let [left, bottom, right, top] = if whole {
        [0.0; 4]
    } else {
        setup.margins.unwrap_or(page.margins)
    };
    let room = (paper.0 - left - right, paper.1 - bottom - top);
    // The area in the sheet's own millimetres.
    let size = (area.width() * page.unit, area.height() * page.unit);
    let scale = match setup.scale {
        PlotScale::Ratio(ratio) => ratio,
        PlotScale::Fit => {
            // A line alone has no height: only its length has to fit.
            let of = |room: f64, size: f64| {
                if size > 0.0 {
                    room / size
                } else {
                    f64::INFINITY
                }
            };
            of(room.0, size.0).min(of(room.1, size.1))
        }
    };
    let possible = scale.is_finite() && scale > 0.0 && room.0 > 0.0 && room.1 > 0.0;
    if !possible {
        return Err(PlotProblem::Size);
    }
    let takes = (size.0 * scale, size.1 * scale);
    let at = match setup.offset {
        PlotOffset::Centred => (
            left + (room.0 - takes.0) / 2.0,
            bottom + (room.1 - takes.1) / 2.0,
        ),
        PlotOffset::At(x, y) => (left + x, bottom + y),
    };
    if !(at.0.is_finite() && at.1.is_finite()) {
        return Err(PlotProblem::Size);
    }
    let fits = at.0 >= -SLACK
        && at.1 >= -SLACK
        && at.0 + takes.0 <= paper.0 + SLACK
        && at.1 + takes.1 <= paper.1 + SLACK;
    let unit = page.unit * scale;
    let points = |mm: f64| mm * POINTS_PER_MM;
    let seen = [0.0, 0.0, points(paper.0), points(paper.1)];
    let only = matches!(setup.area, PlotArea::Window(_)).then(|| {
        [
            points(at.0),
            points(at.1),
            points(at.0 + takes.0),
            points(at.1 + takes.1),
        ]
    });
    Ok(Placed {
        paper,
        scale,
        fits,
        place: PlotPlace {
            origin: (area.min().x() - at.0 / unit, area.min().y() - at.1 / unit),
            scale: points(unit),
            seen,
        },
        only,
    })
}

/// The box around what is drawn on `sheet`: its own objects, and the
/// viewports that show something.
fn drawn(sheet: &SheetScene) -> Option<Bounds2> {
    let windows = sheet.windows().iter().filter(|w| w.shows());
    let windows = windows.filter_map(|w| {
        let ((x, y), (wide, high)) = (w.viewport.center, (w.viewport.width, w.viewport.height));
        Some(Bounds2::new(
            Point2::new(x - wide / 2.0, y - high / 2.0).ok()?,
            Point2::new(x + wide / 2.0, y + high / 2.0).ok()?,
        ))
    });
    let all = sheet.paper().bounds().into_iter().chain(windows);
    all.reduce(Bounds2::union)
}

#[cfg(test)]
#[path = "placing_tests.rs"]
mod tests;
