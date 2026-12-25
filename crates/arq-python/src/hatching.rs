//! Hatch patterns (ADR 0070): reading and writing `.pat` files, a drawing
//! turned into a pattern, and the strokes of a pattern inside a boundary.
//! `arqstudiocad.hatch_patterns` gives them their Python types.

use arq_core::{
    AreaFinder, Color, FoundArea, HatchFill, HatchLook, HatchParts, LoopKind, PatternDefinition,
    distinct_areas, parse_pattern_file as parse, pattern_file_text as text_of,
};
use arq_geometry::{
    Bounds2, GeometryResult, Gradient, HatchArea, HatchGradient, Islands, PatternLine,
    PatternStroke, Point2, pattern_strokes as strokes_of,
};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use crate::errors::IntoPy;
use crate::values::{CadColor, PyPoint};

/// A family of lines: its angle in radians, base point, the way along and
/// across to the next line, and its dashes.
type PyPatternLine = (f64, (f64, f64), f64, f64, Vec<f64>);
/// A pattern: its name, its description, its comments and its lines.
pub(crate) type PyPattern = (String, String, Vec<String>, Vec<PyPatternLine>);
/// A gradient: its name, its two colors and whether it is centered.
type PyGradient = (String, CadColor, CadColor, bool);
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

/// The parts of a hatch's look that `names` says.
pub fn hatch_parts_from_py(names: &[String]) -> PyResult<HatchParts> {
    let mut parts = HatchParts::default();
    for name in names {
        let part = match name.as_str() {
            "fill" => &mut parts.fill,
            "islands" => &mut parts.islands,
            "origin" => &mut parts.origin,
            "background" => &mut parts.background,
            "color" => &mut parts.color,
            "layer" => &mut parts.layer,
            "transparency" => &mut parts.transparency,
            "associative" => &mut parts.associative,
            other => {
                return Err(PyValueError::new_err(format!(
                    "no part of a hatch: {other}"
                )));
            }
        };
        *part = true;
    }
    Ok(parts)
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

    /// The height of its objects.
    #[getter]
    fn height(&self) -> f64 {
        self.0.height
    }

    /// How many islands it has, without its texts.
    #[getter]
    fn islands(&self) -> usize {
        self.0.islands()
    }

    /// Whether what it fills has `point` in it.
    fn fills(&self, point: PyPoint) -> bool {
        self.0.fills(point.0)
    }

    /// The area with the islands and texts any of `points` is in filled
    /// too, with all there is inside them.
    #[allow(clippy::needless_pass_by_value)]
    fn without_islands(&self, points: Vec<PyPoint>) -> Self {
        let points: Vec<Point2> = points.iter().map(|p| p.0).collect();
        Self(self.0.without_islands(&points))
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

/// How a hatch is made (ADR 0070 D4).
#[pyclass(frozen, eq, module = "arqstudiocad._core")]
#[derive(PartialEq)]
pub struct CadHatchLook(pub(crate) HatchLook);

#[pymethods]
impl CadHatchLook {
    /// A `pattern`, `scale` times as large and turned by `angle` (radians);
    /// lines `spacing` apart, crossed when `double`; or a `gradient` (its
    /// name, its two colors and whether it is centered); without any, a
    /// solid. The pattern starts at `origin`, over `background`, a color and
    /// its own transparency. The color, layer and transparency are the
    /// current ones unless given. An `associative` one follows the objects
    /// of its boundary.
    #[new]
    #[pyo3(signature = (
        *, pattern = None, spacing = None, double = false, gradient = None,
        angle = 0.0, scale = 1.0, islands = "normal", origin = None, background = None,
        color = None, layer = None, transparency = None, associative = true
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        pattern: Option<PyPattern>,
        spacing: Option<f64>,
        double: bool,
        gradient: Option<PyGradient>,
        angle: f64,
        scale: f64,
        islands: &str,
        origin: Option<PyPoint>,
        background: Option<(CadColor, Option<u8>)>,
        color: Option<CadColor>,
        layer: Option<String>,
        transparency: Option<u8>,
        associative: bool,
    ) -> PyResult<Self> {
        let fill = match (pattern, spacing, gradient) {
            (None, None, None) => HatchFill::Solid,
            (Some(pattern), None, None) => HatchFill::Pattern {
                definition: pattern_from_py(pattern).py()?,
                angle,
                scale,
            },
            (None, Some(spacing), None) => HatchFill::Lines {
                angle,
                spacing,
                double,
            },
            (None, None, Some((name, first, second, centered))) => {
                HatchFill::gradient(&name, [first.0, second.0], angle, centered)
                    .ok_or_else(|| PyValueError::new_err(format!("no gradient {name:?}")))?
            }
            _ => {
                return Err(PyValueError::new_err(
                    "a pattern, a spacing or a gradient: only one of them",
                ));
            }
        };
        Ok(Self(HatchLook {
            fill,
            islands: islands_from_py(islands)?,
            origin: origin.map_or(Point2::ORIGIN, |p| p.0),
            background: background.map(|(color, own)| (color.0, own)),
            color: color.map(|c| c.0),
            layer,
            transparency,
            associative,
        }))
    }

    /// What it fills with: "solid", "pattern", "lines" or "gradient".
    #[getter]
    fn kind(&self) -> &'static str {
        match self.0.fill {
            HatchFill::Solid => "solid",
            HatchFill::Pattern { .. } => "pattern",
            HatchFill::Lines { .. } => "lines",
            HatchFill::Gradient { .. } => "gradient",
        }
    }

    #[getter]
    fn pattern(&self) -> Option<PyPattern> {
        match &self.0.fill {
            HatchFill::Pattern { definition, .. } => Some(pattern_to_py(definition.clone())),
            _ => None,
        }
    }

    #[getter]
    fn spacing(&self) -> Option<f64> {
        match self.0.fill {
            HatchFill::Lines { spacing, .. } => Some(spacing),
            _ => None,
        }
    }

    #[getter]
    fn double(&self) -> bool {
        matches!(self.0.fill, HatchFill::Lines { double: true, .. })
    }

    #[getter]
    fn gradient(&self) -> Option<PyGradient> {
        match self.0.fill {
            HatchFill::Gradient {
                figure,
                inverted,
                colors: [first, second],
                centered,
                ..
            } => Some((
                HatchFill::gradient_name(figure, inverted),
                CadColor(first),
                CadColor(second),
                centered,
            )),
            _ => None,
        }
    }

    #[getter]
    fn angle(&self) -> f64 {
        match self.0.fill {
            HatchFill::Solid => 0.0,
            HatchFill::Pattern { angle, .. }
            | HatchFill::Lines { angle, .. }
            | HatchFill::Gradient { angle, .. } => angle,
        }
    }

    #[getter]
    fn scale(&self) -> f64 {
        match self.0.fill {
            HatchFill::Pattern { scale, .. } => scale,
            _ => 1.0,
        }
    }

    #[getter]
    fn islands(&self) -> &'static str {
        match self.0.islands {
            Islands::Normal => "normal",
            Islands::Outer => "outer",
            Islands::Ignore => "ignore",
        }
    }

    #[getter]
    fn origin(&self) -> (f64, f64) {
        (self.0.origin.x(), self.0.origin.y())
    }

    #[getter]
    fn background(&self) -> Option<(CadColor, Option<u8>)> {
        self.0.background.map(|(color, own)| (CadColor(color), own))
    }

    #[getter]
    fn color(&self) -> Option<CadColor> {
        self.0.color.map(CadColor)
    }

    #[getter]
    fn layer(&self) -> Option<&str> {
        self.0.layer.as_deref()
    }

    #[getter]
    fn transparency(&self) -> Option<u8> {
        self.0.transparency
    }

    /// Whether it follows the objects of its boundary (ADR 0070 D6).
    #[getter]
    fn associative(&self) -> bool {
        self.0.associative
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

/// How far from its first color, 0, to its second, 255, gradient `name` is
/// in each pixel of a rectangle, row by row from its top: for a picture of
/// it (ADR 0070 D4). `None` when there is no gradient called so.
#[pyfunction]
fn gradient_shades(
    name: &str,
    angle: f64,
    centered: bool,
    width: u16,
    height: u16,
) -> PyResult<Option<Vec<u8>>> {
    let colors = [Color::ByLayer; 2];
    let Some(HatchFill::Gradient {
        figure, inverted, ..
    }) = HatchFill::gradient(name, colors, angle, centered)
    else {
        return Ok(None);
    };
    let (wide, high) = (f64::from(width), f64::from(height));
    let corners = [(0.0, 0.0), (wide, 0.0), (wide, high), (0.0, high)]
        .into_iter()
        .map(|(x, y)| Ok((Point2::new(x, y)?, 0.0)))
        .collect::<GeometryResult<Vec<_>>>()
        .py()?;
    let gradient = Gradient {
        figure,
        inverted,
        angle,
        mirrored: false,
        shift: if centered { 0.0 } else { 1.0 },
    };
    let Some(shaded) = HatchArea::new(vec![corners], Islands::Normal)
        .and_then(|area| HatchGradient::new(area.into(), gradient))
    else {
        return Err(PyValueError::new_err("the picture needs a size"));
    };
    let mut shades = Vec::with_capacity(usize::from(width) * usize::from(height));
    for row in 0..height {
        for column in 0..width {
            let (x, y) = (f64::from(column) + 0.5, high - f64::from(row) - 0.5);
            let shade = shaded.shade(Point2::new(x, y).py()?);
            #[allow(clippy::cast_possible_truncation, clippy::cast_sign_loss)]
            shades.push((shade * 255.0).round() as u8);
        }
    }
    Ok(Some(shades))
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
    m.add_class::<CadHatchLook>()?;
    m.add_class::<CadAreaFinder>()?;
    m.add_function(wrap_pyfunction!(distinct_hatch_areas, m)?)?;
    m.add_function(wrap_pyfunction!(gradient_shades, m)?)?;
    m.add_function(wrap_pyfunction!(parse_pattern_file, m)?)?;
    m.add_function(wrap_pyfunction!(pattern_file_text, m)?)?;
    m.add_function(wrap_pyfunction!(tiled_pattern_line, m)?)?;
    m.add_function(wrap_pyfunction!(pattern_strokes, m)?)
}
