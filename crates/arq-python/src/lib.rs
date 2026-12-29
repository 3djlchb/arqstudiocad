//! Python bindings for ArqStudioCAD, exposed as `arqstudiocad._core`.
//!
//! This is the only crate that knows about Python. It converts types and
//! errors; it contains no CAD logic of its own. Decisions are in ADR 0012;
//! Python code imports from `arqstudiocad.core`, typed by `_core.pyi`.
//!
//! | Module | Python names |
//! |---|---|
//! | `errors` | `CadError` and one subclass per core error, each with a `code` |
//! | `values` | `CadColor`, `CadBounds2`, `CadLine`, `CadCircle`, `CadArc`; points as tuples |
//! | `documents` | `CadApplication`, `CadDocument` (queries, operations, history) |
//! | `block_tables` | `CadBlockTable` |
//! | `info` | `CadEntityInfo`, `CadLayerInfo` |
//! | `changes` | `CadChangeSet`, `CadGroup` |
//! | `scales` | `CadScaleList`, `CadScale` |
//! | `annotation` | `CadAnnotations`, `CadAnnotationScale`: at which scale annotations are seen |
//! | `object_scales` | `CadObjectScales`, `CadScalesChange`: the scales of the objects themselves |
//! | `scale_places` | `CadPlacesReset`, `CadOtherPlaces`: where the objects are at each of their scales |
//! | `hatching` | hatch patterns: `.pat` files, tiles, the strokes inside a boundary |
//! | `plot_styles` | `CadPlotStyles`: a plot style table, `.ctb` |
//! | `view` | `CadView`: the document rendered on the CPU for the viewport |
//!
//! Two rules keep it safe across threads: never run Python code while a
//! document is locked (build Python objects after the lock is released), and
//! release the GIL only to open and save.

use pyo3::prelude::*;

mod annotation;
mod block_tables;
mod changes;
mod dimension_styles;
mod documents;
mod errors;
mod gpu;
mod grid_snap;
mod hatching;
mod info;
mod layouts;
mod missing_scales;
mod object_scales;
mod page_setups;
mod plot_preview;
mod plot_styles;
mod plotting;
mod scale_places;
mod scales;
mod table_styles;
mod text_styles;
mod units;
mod values;
mod view;

/// Names this program, `name` at `version`, in every DWG saved from now on,
/// so a drawing saved here is known as ours when read again (ADR 0045). The
/// application calls it once, with its product name.
#[pyfunction]
fn set_writer(name: &str, version: &str) {
    arq_core::set_writer(name, version);
}

/// The functions of a table's formulas, by their names in English: the fewest
/// values each takes, and the most, None for any number of them.
#[pyfunction]
fn table_functions() -> Vec<(&'static str, usize, Option<usize>)> {
    arq_core::table_functions().collect()
}

/// How many millimetres the unit INSUNITS numbers `code` is; None for 0, no
/// unit, and for a number it does not have.
#[pyfunction]
fn unit_millimetres(code: i16) -> Option<f64> {
    arq_core::unit_millimetres(code)
}

/// A usual scale as a drawing in the unit INSUNITS numbers `code` has it: its
/// name, and how many units of the paper, in millimetres or inches, are how
/// many of the drawing. None as `unit_millimetres`.
#[pyfunction]
fn sample_scale(code: i16) -> Option<(&'static str, f64, f64)> {
    arq_core::sample_scale(code)
}

/// The usual scales as a drawing in the unit INSUNITS numbers `code` has
/// them, as `sample_scale`; none for a code that is no unit.
#[pyfunction]
fn usual_scales_in(code: i16) -> Vec<(String, f64, f64)> {
    let usual = arq_core::usual_scales_in(code);
    let row = |r: arq_core::ScaleRow| (r.name, r.paper, r.drawing);
    usual.into_iter().map(row).collect()
}

/// `text` in the built-in font, as segments `((x0, y0), (x1, y1))` whose
/// capital letters are 1 high, starting at the origin on the baseline:
/// what draws a complex linetype's text.
#[pyfunction]
fn text_strokes(text: &str) -> Vec<((f64, f64), (f64, f64))> {
    arq_core::text_strokes(text)
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("__version__", arq_core::version())?;
    m.add_function(wrap_pyfunction!(set_writer, m)?)?;
    m.add_function(wrap_pyfunction!(table_functions, m)?)?;
    m.add_function(wrap_pyfunction!(text_strokes, m)?)?;
    m.add_function(wrap_pyfunction!(unit_millimetres, m)?)?;
    m.add_function(wrap_pyfunction!(sample_scale, m)?)?;
    m.add_function(wrap_pyfunction!(usual_scales_in, m)?)?;
    errors::register(m)?;
    gpu::register(m)?;
    hatching::register(m)?;
    documents::register(m)?;
    info::register(m)?;
    layouts::register(m)?;
    plot_styles::register(m)?;
    page_setups::register(m)?;
    plotting::register(m)?;
    plot_preview::register(m)?;
    scales::register(m)?;
    annotation::register(m)?;
    missing_scales::register(m)?;
    object_scales::register(m)?;
    scale_places::register(m)?;
    grid_snap::register(m)?;
    units::register(m)?;
    text_styles::register(m)?;
    block_tables::register(m)?;
    changes::register(m)?;
    values::register(m)?;
    view::register(m)?;
    Ok(())
}
