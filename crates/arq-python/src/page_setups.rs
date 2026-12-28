//! `CadPage`: a paper and how it is plotted, to give to a layout or to keep
//! with a name (ADR 0074 D11).

use arq_core::{GivenSetup, PlotOptions, PlotPlacing};
use pyo3::prelude::*;

use crate::plotting::{PyArea, placed_as};

/// A paper, as it is seen, and how it is plotted: the settings of
/// `CadDocument.set_plot_setup`.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadPage(pub(crate) GivenSetup);

#[pymethods]
impl CadPage {
    /// Its width and height, and its margins, left, bottom, right and top,
    /// in millimeters. `plot_styles_shown`, whether the sheet is seen with
    /// the table while it is worked on, is left as it is with `None`.
    /// Whether it can be is asked where it is given.
    #[new]
    #[pyo3(signature = (size, margins = (0.0, 0.0, 0.0, 0.0), *, plot_styles="",
        uses_plot_styles=true, lineweights=true, scale_lineweights=false, transparency=None,
        paper_on_top=true, area=PyArea::Named("layout".to_owned()), scale=Some(1.0),
        offset=Some((0.0, 0.0)), upside_down=false, plot_styles_shown=None))]
    #[allow(clippy::too_many_arguments, clippy::fn_params_excessive_bools)]
    fn new(
        size: (f64, f64),
        margins: (f64, f64, f64, f64),
        plot_styles: &str,
        uses_plot_styles: bool,
        lineweights: bool,
        scale_lineweights: bool,
        transparency: Option<bool>,
        paper_on_top: bool,
        area: PyArea,
        scale: Option<f64>,
        offset: Option<(f64, f64)>,
        upside_down: bool,
        plot_styles_shown: Option<bool>,
    ) -> PyResult<Self> {
        let placed = placed_as(area, scale, offset)?;
        Ok(Self(GivenSetup {
            page: arq_core::PageSetup {
                size,
                margins: margins.into(),
            },
            plot_styles: plot_styles.to_owned(),
            options: PlotOptions {
                lineweights,
                scale_lineweights,
                transparency,
                plot_styles: uses_plot_styles,
                paper_on_top,
            },
            placing: PlotPlacing {
                area: placed.area,
                other_area: false,
                scale: placed.scale,
                offset: placed.offset,
                upside_down,
            },
            shown: plot_styles_shown,
        }))
    }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadPage>()
}
