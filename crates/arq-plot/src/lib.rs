//! Plotting (ADR 0074): a sheet as a PDF, its lines as lines, its layers as
//! layers and its measures true to the scale.
//!
//! | What | Where |
//! |---|---|
//! | What is plotted, on which paper and at what scale | [`PlotSetup`] |
//! | A sheet as a PDF of one page | [`plot_sheet`] |
//! | A PDF of several pages, one after another | [`PdfFile`] |
//! | How a sheet will come out, on the screen | [`preview`] |
//!
//! What a sheet draws comes from [`arq_render::SheetScene::plot`]; here it is
//! placed on paper and written. Bytes come out: writing the file is the
//! caller's.

mod content;
mod pdf;
mod placing;
mod preview;

pub use pdf::{PdfFile, PdfPage};
pub use placing::{Placed, PlotSetup, drawn};
pub use preview::{Preview, PreviewView, preview};

pub use arq_core::{PlotArea, PlotOffset, PlotScale};

use arq_render::{PICTURE_DOTS, PlotLook, PlotSink, SheetScene};

/// A plotted sheet.
#[derive(Clone, Debug)]
pub struct Plotted {
    /// The PDF.
    pub pdf: Vec<u8>,
    /// Where the sheet went.
    pub placed: Placed,
    /// The layers one can turn off in the PDF, by name.
    pub layers: Vec<String>,
    /// How many objects have a dashed box in their place, as they are not
    /// drawn yet.
    pub missing: usize,
}

/// Why a sheet cannot be plotted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum PlotProblem {
    /// It has nothing: no paper, or nothing drawn in what was asked for.
    Nothing,
    /// The paper, the area or the scale has no size, or an impossible one.
    Size,
}

impl std::fmt::Display for PlotProblem {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Self::Nothing => "there is nothing to plot",
            Self::Size => "the paper, the area or the scale is not a possible one",
        })
    }
}

impl std::error::Error for PlotProblem {}

/// Plots `sheet`, made by [`SheetScene::build_to_plot`], as `setup` says.
pub fn plot_sheet(sheet: &SheetScene, setup: &PlotSetup) -> Result<Plotted, PlotProblem> {
    let mut file = PdfFile::new(&setup.title, &setup.creator);
    let (placed, missing) = plot_page(&mut file, sheet, setup)?;
    let (pdf, layers) = file.finish();
    Ok(Plotted {
        pdf,
        placed,
        layers,
        missing,
    })
}

/// Adds `sheet` to `file` as a page of its own: where it went, and how many
/// objects have a box in their place. Nothing is added when it cannot be.
pub fn plot_page(
    file: &mut PdfFile,
    sheet: &SheetScene,
    setup: &PlotSetup,
) -> Result<(Placed, usize), PlotProblem> {
    let placed = placing::place(sheet, setup)?;
    let mut page = file.page(placed.paper, setup.upside_down, setup.layers);
    let missing = draw(sheet, setup, &placed, PICTURE_DOTS, &mut page);
    page.finish();
    Ok((placed, missing))
}

/// Gives `sink` what of `sheet` is plotted where it was placed, its pictures
/// `dots` to a point.
fn draw(
    sheet: &SheetScene,
    setup: &PlotSetup,
    placed: &Placed,
    dots: f64,
    sink: &mut dyn PlotSink,
) -> usize {
    let look = PlotLook {
        default_mm: setup.default_mm,
        lineweights: setup.lineweights,
        widths: if setup.scale_lineweights {
            placed.scale
        } else {
            1.0
        },
        transparency: setup.transparency,
        paper_on_top: setup.paper_on_top,
        dots,
    };
    let only = placed
        .only
        .map(|[x0, y0, x1, y1]| [vec![[x0, y0], [x1, y0], [x1, y1], [x0, y1]]]);
    if let Some(edge) = &only {
        sink.enter(edge);
    }
    let missing = sheet.plot(&placed.place, &look, sink);
    if only.is_some() {
        sink.leave();
    }
    missing
}

#[cfg(test)]
#[path = "plot_tests.rs"]
mod tests;
