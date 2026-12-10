//! `CadGridSnap`: the grid and the snap a drawing keeps (milestone 02.18),
//! a value made in Python to be kept with `CadDocument.set_grid_snap`.

use arq_core::{GridSnap, IsoPlane};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

/// The isometric planes by their Python names, in SNAPISOPAIR's order.
const PLANES: [(&str, IsoPlane); 3] = [
    ("left", IsoPlane::Left),
    ("top", IsoPlane::Top),
    ("right", IsoPlane::Right),
];

fn plane_named(name: &str) -> PyResult<IsoPlane> {
    PLANES
        .iter()
        .find(|(n, _)| *n == name)
        .map(|&(_, plane)| plane)
        .ok_or_else(|| {
            PyValueError::new_err(format!(
                "isoplane must be 'left', 'top' or 'right', not {name:?}"
            ))
        })
}

fn plane_name(plane: IsoPlane) -> &'static str {
    PLANES
        .iter()
        .find(|&&(_, p)| p == plane)
        .map_or("left", |&(n, _)| n)
}

/// The grid and the snap (GRIDMODE, GRIDUNIT, GRIDMAJOR, GRIDDISPLAY,
/// SNAPMODE, SNAPUNIT, SNAPBASE, SNAPANG, SNAPSTYL, SNAPISOPAIR). Made
/// with AutoCAD's template's values for whatever is not given; the
/// drawing refuses, when kept, what it cannot keep. The angle is in
/// radians (ADR 0010).
#[pyclass(frozen, eq, from_py_object, module = "arqstudiocad._core")]
#[derive(Clone, PartialEq)]
pub struct CadGridSnap(pub GridSnap);

#[pymethods]
impl CadGridSnap {
    #[new]
    #[pyo3(signature = (
        *,
        grid = true,
        snap = false,
        grid_spacing = (0.5, 0.5),
        snap_spacing = (0.5, 0.5),
        snap_base = (0.0, 0.0),
        snap_angle = 0.0,
        isometric = false,
        isoplane = "left",
        grid_major = 5,
        adaptive = true,
        subdivide = false,
        beyond_limits = true,
        follow_ucs = false,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        grid: bool,
        snap: bool,
        grid_spacing: (f64, f64),
        snap_spacing: (f64, f64),
        snap_base: (f64, f64),
        snap_angle: f64,
        isometric: bool,
        isoplane: &str,
        grid_major: u16,
        adaptive: bool,
        subdivide: bool,
        beyond_limits: bool,
        follow_ucs: bool,
    ) -> PyResult<Self> {
        Ok(Self(GridSnap {
            grid,
            snap,
            grid_spacing,
            snap_spacing,
            snap_base,
            snap_angle,
            isometric,
            isoplane: plane_named(isoplane)?,
            grid_major,
            adaptive,
            subdivide,
            beyond_limits,
            follow_ucs,
        }))
    }

    /// A copy with the values given changed.
    #[pyo3(signature = (
        *,
        grid = None,
        snap = None,
        grid_spacing = None,
        snap_spacing = None,
        snap_base = None,
        snap_angle = None,
        isometric = None,
        isoplane = None,
        grid_major = None,
        adaptive = None,
        subdivide = None,
        beyond_limits = None,
        follow_ucs = None,
    ))]
    #[allow(clippy::too_many_arguments)]
    fn replace(
        &self,
        grid: Option<bool>,
        snap: Option<bool>,
        grid_spacing: Option<(f64, f64)>,
        snap_spacing: Option<(f64, f64)>,
        snap_base: Option<(f64, f64)>,
        snap_angle: Option<f64>,
        isometric: Option<bool>,
        isoplane: Option<&str>,
        grid_major: Option<u16>,
        adaptive: Option<bool>,
        subdivide: Option<bool>,
        beyond_limits: Option<bool>,
        follow_ucs: Option<bool>,
    ) -> PyResult<Self> {
        let s = self.0;
        Ok(Self(GridSnap {
            grid: grid.unwrap_or(s.grid),
            snap: snap.unwrap_or(s.snap),
            grid_spacing: grid_spacing.unwrap_or(s.grid_spacing),
            snap_spacing: snap_spacing.unwrap_or(s.snap_spacing),
            snap_base: snap_base.unwrap_or(s.snap_base),
            snap_angle: snap_angle.unwrap_or(s.snap_angle),
            isometric: isometric.unwrap_or(s.isometric),
            isoplane: isoplane.map_or(Ok(s.isoplane), plane_named)?,
            grid_major: grid_major.unwrap_or(s.grid_major),
            adaptive: adaptive.unwrap_or(s.adaptive),
            subdivide: subdivide.unwrap_or(s.subdivide),
            beyond_limits: beyond_limits.unwrap_or(s.beyond_limits),
            follow_ucs: follow_ucs.unwrap_or(s.follow_ucs),
        }))
    }

    /// Whether the grid is shown (GRIDMODE, F7).
    #[getter]
    fn grid(&self) -> bool {
        self.0.grid
    }

    /// Whether the cursor snaps (SNAPMODE, F9).
    #[getter]
    fn snap(&self) -> bool {
        self.0.snap
    }

    /// The grid's spacing in X and Y (GRIDUNIT); zero takes the snap's.
    #[getter]
    fn grid_spacing(&self) -> (f64, f64) {
        self.0.grid_spacing
    }

    /// The snap's spacing in X and Y (SNAPUNIT).
    #[getter]
    fn snap_spacing(&self) -> (f64, f64) {
        self.0.snap_spacing
    }

    /// Where the snap and the grid start from (SNAPBASE).
    #[getter]
    fn snap_base(&self) -> (f64, f64) {
        self.0.snap_base
    }

    /// The snap's and the grid's turn, in radians (SNAPANG).
    #[getter]
    fn snap_angle(&self) -> f64 {
        self.0.snap_angle
    }

    /// Isometric rather than rectangular (SNAPSTYL).
    #[getter]
    fn isometric(&self) -> bool {
        self.0.isometric
    }

    /// The isometric plane: ``"left"``, ``"top"`` or ``"right"``
    /// (SNAPISOPAIR).
    #[getter]
    fn isoplane(&self) -> &'static str {
        plane_name(self.0.isoplane)
    }

    /// A major line every this many (GRIDMAJOR), 1 to 100.
    #[getter]
    fn grid_major(&self) -> u16 {
        self.0.grid_major
    }

    /// Fewer lines when zoomed out (GRIDDISPLAY 2).
    #[getter]
    fn adaptive(&self) -> bool {
        self.0.adaptive
    }

    /// More lines when zoomed in, a GRIDMAJOR-th apart each time; only
    /// when adaptive (GRIDDISPLAY 4).
    #[getter]
    fn subdivide(&self) -> bool {
        self.0.subdivide
    }

    /// The grid beyond the limits (GRIDDISPLAY 1).
    #[getter]
    fn beyond_limits(&self) -> bool {
        self.0.beyond_limits
    }

    /// The grid following the dynamic UCS (GRIDDISPLAY 8).
    #[getter]
    fn follow_ucs(&self) -> bool {
        self.0.follow_ucs
    }

    fn __repr__(&self) -> String {
        let s = self.0;
        format!(
            "CadGridSnap(grid={}, snap={}, grid_spacing={:?}, snap_spacing={:?}, isometric={}, isoplane={:?})",
            py_bool(s.grid),
            py_bool(s.snap),
            s.grid_spacing,
            s.snap_spacing,
            py_bool(s.isometric),
            plane_name(s.isoplane),
        )
    }
}

fn py_bool(value: bool) -> &'static str {
    if value { "True" } else { "False" }
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<CadGridSnap>()
}
