//! Hatch patterns (ADR 0070): reading and writing `.pat` files, a drawing
//! turned into a pattern, and the strokes of a pattern inside a boundary.
//! `arqstudiocad.hatch_patterns` gives them their Python types.

use arq_core::{
    AreaFinder, FoundArea, LoopKind, PatternDefinition, distinct_areas,
    parse_pattern_file as parse, pattern_file_text as text_of,
};
use arq_geometry::{
    Bounds2, GeometryResult, Islands, PatternLine, PatternStroke, Point2,
    pattern_strokes as strokes_of,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::errors::IntoPy;
use crate::values::PyPoint;

/// A family of lines: its angle in radians, base point, the way along and
/// across to the next line, and its dashes.
type PyPatternLine = (f64, (f64, f64), f64, f64, Vec<f64>);
/// A pattern: its name, its description, its comments and its lines.
pub(crate) type PyPattern = (String, String, Vec<String>, Vec<PyPatternLine>);
type PySegment = ((f64, f64), (f64, f64));
/// A loop of an area: what it is, and its vertices with their bulges.
type PyLoop = (&'static str, Vec<(f64, f64, f64)>);

fn line_from_py(
    (angle, (x, y), along, across, dashes): PyPatternLine,
) -> GeometryResult<PatternLine> {
    PatternLine::new(angle, Point2::new(x, y)?, along, across, dashes)
}

fn line_to_py(line: &PatternLine) -> PyPatternLine {
    (
        line.angle(),
        (line.base().x(), line.base().y()),
        line.along(),
        line.across(),
        line.dashes().to_vec(),
    )
}

pub(crate) fn pattern_to_py(pattern: PatternDefinition) -> PyPattern {
    let lines = pattern.lines.iter().map(line_to_py).collect();
    (pattern.name, pattern.description, pattern.comments, lines)
}

pub(crate) fn pattern_from_py(
    (name, description, comments, lines): PyPattern,
) -> GeometryResult<PatternDefinition> {
    let lines = lines.into_iter().map(line_from_py);
    Ok(PatternDefinition {
        name,
        description,
        comments,
        lines: lines.collect::<GeometryResult<_>>()?,
    })
}

/// The patterns of a `.pat` file's text, and what is wrong in it, as its
/// line and what it is. A pattern with something wrong is left out.
#[pyfunction]
fn parse_pattern_file(contents: &str) -> (Vec<PyPattern>, Vec<(usize, &'static str)>) {
    let file = parse(contents);
    (
        file.patterns.into_iter().map(pattern_to_py).collect(),
        file.problems
            .iter()
            .map(|p| (p.line, p.kind.name()))
            .collect(),
    )
}

/// Patterns as the text of a `.pat` file.
#[pyfunction]
fn pattern_file_text(patterns: Vec<PyPattern>) -> PyResult<String> {
    let patterns = patterns
        .into_iter()
        .map(pattern_from_py)
        .collect::<GeometryResult<Vec<_>>>()
        .py()?;
    Ok(text_of(&patterns))
}

/// The family that draws a dash from `start` to `end` in every tile of a
/// grid, and the angle it had to be turned by to repeat in it (radians).
#[pyfunction]
fn tiled_pattern_line(
    start: (f64, f64),
    end: (f64, f64),
    width: f64,
    height: f64,
) -> PyResult<(PyPatternLine, f64)> {
    Point2::new(start.0, start.1)
        .and_then(|a| PatternLine::tiled(a, Point2::new(end.0, end.1)?, width, height))
        .map(|(line, turned)| (line_to_py(&line), turned))
        .py()
}

pub(crate) fn islands_from_py(islands: &str) -> PyResult<Islands> {
    match islands {
        "normal" => Ok(Islands::Normal),
        "outer" => Ok(Islands::Outer),
        "ignore" => Ok(Islands::Ignore),
        _ => Err(PyValueError::new_err("islands: normal, outer or ignore")),
    }
}

/// An area HATCH fills (ADR 0070 D4), with its islands and the texts left
/// clear in it.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadHatchArea(pub(crate) FoundArea);

#[pymethods]
impl CadHatchArea {
    /// How much of it is filled, in square drawing units.
    #[getter]
    fn size(&self) -> f64 {
        self.0.size()
    }

    /// How many islands it has, without its texts.
    #[getter]
    fn islands(&self) -> usize {
        self.0.islands()
    }

    /// The corners of the box around it, the lowest first.
    #[getter]
    fn bounds(&self) -> PySegment {
        let bounds = self.0.bounds();
        let (a, b) = (bounds.min(), bounds.max());
        ((a.x(), a.y()), (b.x(), b.y()))
    }

    /// Its loops, the one around it first, each what it is ("outer",
    /// "island", "deeper" or "text") and its vertices as `(x, y, bulge)`.
    #[getter]
    fn loops(&self) -> Vec<PyLoop> {
        let kind = |kind| match kind {
            LoopKind::Outer => "outer",
            LoopKind::Island => "island",
            LoopKind::Deeper => "deeper",
            LoopKind::Text => "text",
        };
        self.0
            .loops
            .iter()
            .map(|l| {
                let vertices = l.vertices.iter().map(|&(p, bulge)| (p.x(), p.y(), bulge));
                (kind(l.kind), vertices.collect())
            })
            .collect()
    }
}

/// What finds the area around a point among some objects, as they were
/// when it was made.
#[pyclass(frozen, module = "arqstudiocad._core")]
pub struct CadAreaFinder(pub(crate) AreaFinder);

#[pymethods]
impl CadAreaFinder {
    /// The area around `point`; `None` when nothing closed goes round it.
    fn at(&self, point: PyPoint) -> Option<CadHatchArea> {
        self.0.at(point.0).map(CadHatchArea)
    }
}

/// `areas` without those another of them fills already.
#[pyfunction]
fn distinct_hatch_areas(areas: Vec<PyRef<'_, CadHatchArea>>) -> Vec<CadHatchArea> {
    let areas = areas.iter().map(|area| area.0.clone()).collect();
    distinct_areas(areas)
        .into_iter()
        .map(CadHatchArea)
        .collect()
}

/// The strokes of a pattern's lines inside `loops`, each its vertices as
/// `(x, y, bulge)`, as segments; a dot has both ends on one point. The
/// pattern is `scale` times as large, turned by `rotation` (radians), from
/// `origin` (0,0 when not given). `region` is the corners of the rectangle wanted. `None` when
/// there are more than `limit`.
#[pyfunction]
#[pyo3(signature = (
    lines, loops, *, scale = 1.0, rotation = 0.0, origin = None,
    islands = "normal", region = None, limit = 100_000
))]
#[allow(clippy::too_many_arguments, clippy::needless_pass_by_value)]
fn pattern_strokes(
    lines: Vec<PyPatternLine>,
    loops: Vec<Vec<(f64, f64, f64)>>,
    scale: f64,
    rotation: f64,
    origin: Option<(f64, f64)>,
    islands: &str,
    region: Option<PySegment>,
    limit: usize,
) -> PyResult<Option<Vec<PySegment>>> {
    let islands = islands_from_py(islands)?;
    let found = (|| {
        let origin = origin.map_or(Ok(Point2::ORIGIN), |(x, y)| Point2::new(x, y))?;
        let lines = lines
            .into_iter()
            .map(|line| line_from_py(line)?.placed(scale, rotation, origin))
            .collect::<GeometryResult<Vec<_>>>()?;
        let loops = loops
            .into_iter()
            .map(|vertices| {
                vertices
                    .into_iter()
                    .map(|(x, y, bulge)| Ok((Point2::new(x, y)?, bulge)))
                    .collect()
            })
            .collect::<GeometryResult<Vec<_>>>()?;
        let region = region
            .map(|(a, b)| Ok(Bounds2::new(Point2::new(a.0, a.1)?, Point2::new(b.0, b.1)?)))
            .transpose()?;
        GeometryResult::Ok(strokes_of(&loops, islands, &lines, region, limit))
    })()
    .py()?;
    Ok(found.map(|strokes| {
        strokes
            .iter()
            .map(|stroke| match *stroke {
                PatternStroke::Dash(a, b) => ((a.x(), a.y()), (b.x(), b.y())),
                PatternStroke::Dot(p) => ((p.x(), p.y()), (p.x(), p.y())),
            })
            .collect()
    }))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadHatchArea>()?;
    m.add_class::<CadAreaFinder>()?;
    m.add_function(wrap_pyfunction!(distinct_hatch_areas, m)?)?;
    m.add_function(wrap_pyfunction!(parse_pattern_file, m)?)?;
    m.add_function(wrap_pyfunction!(pattern_file_text, m)?)?;
    m.add_function(wrap_pyfunction!(tiled_pattern_line, m)?)?;
    m.add_function(wrap_pyfunction!(pattern_strokes, m)?)
}
