//! The grid and the snap a drawing keeps (milestone 02.18), as AutoCAD
//! keeps them: in its `*Active` viewport (GRIDMODE, GRIDUNIT, GRIDMAJOR,
//! GRIDDISPLAY, SNAPMODE, SNAPUNIT, SNAPBASE, SNAPANG, SNAPSTYL,
//! SNAPISOPAIR), so they open here as AutoCAD left them and the other way
//! round.
//!
//! Setting them is not an edit, as the kept view (ADR 0030 D2) and
//! LWDISPLAY (ADR 0047 D1): no change is recorded, so it makes no undo
//! step and leaves the drawing as modified as it was.

use acadrust::tables::VPort;
use arq_geometry::GeometryError;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The name of the model's current viewport in the VPORT table.
const ACTIVE: &str = "*Active";

/// The most major lines' interval AutoCAD takes (GRIDMAJOR).
pub const MOST_GRID_MAJOR: u16 = 100;

/// The isometric plane the snap and the crosshair follow (SNAPISOPAIR,
/// cycled by F5 and ISODRAFT).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum IsoPlane {
    /// The left plane: the 90° and 150° axes.
    #[default]
    Left,
    /// The top plane: the 30° and 150° axes.
    Top,
    /// The right plane: the 30° and 90° axes.
    Right,
}

impl IsoPlane {
    /// AutoCAD's SNAPISOPAIR code: 0 left, 1 top, 2 right.
    pub fn code(self) -> i16 {
        match self {
            Self::Left => 0,
            Self::Top => 1,
            Self::Right => 2,
        }
    }

    /// The plane of a SNAPISOPAIR code; an unknown code is the left one.
    pub fn of_code(code: i16) -> Self {
        match code {
            1 => Self::Top,
            2 => Self::Right,
            _ => Self::Left,
        }
    }
}

/// The grid and the snap, as the drawing keeps them.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct GridSnap {
    /// Whether the grid is shown (GRIDMODE, F7).
    pub grid: bool,
    /// Whether the cursor snaps to the snap's points (SNAPMODE, F9).
    pub snap: bool,
    /// The grid's spacing in X and Y (GRIDUNIT); zero takes the snap's.
    pub grid_spacing: (f64, f64),
    /// The snap's spacing in X and Y (SNAPUNIT), greater than zero.
    pub snap_spacing: (f64, f64),
    /// Where the snap and the grid start from (SNAPBASE).
    pub snap_base: (f64, f64),
    /// The snap's and the grid's turn, in radians (SNAPANG).
    pub snap_angle: f64,
    /// Isometric rather than rectangular (SNAPSTYL).
    pub isometric: bool,
    /// The isometric plane (SNAPISOPAIR).
    pub isoplane: IsoPlane,
    /// A major line every this many minor ones (GRIDMAJOR), 1 to 100.
    pub grid_major: u16,
    /// Fewer lines when zoomed out (GRIDDISPLAY 2).
    pub adaptive: bool,
    /// More lines when zoomed in, a GRIDMAJOR-th apart each time; only
    /// when adaptive (GRIDDISPLAY 4).
    pub subdivide: bool,
    /// The grid beyond the limits (GRIDDISPLAY 1).
    pub beyond_limits: bool,
    /// The grid following the dynamic UCS (GRIDDISPLAY 8).
    pub follow_ucs: bool,
}

impl Default for GridSnap {
    /// AutoCAD's template, `acad.dwt`: the grid on, the snap off, both
    /// half a unit, adaptive and beyond the limits (GRIDDISPLAY 3, since
    /// AutoCAD 2018), a major line every five.
    fn default() -> Self {
        Self {
            grid: true,
            snap: false,
            grid_spacing: (0.5, 0.5),
            snap_spacing: (0.5, 0.5),
            snap_base: (0.0, 0.0),
            snap_angle: 0.0,
            isometric: false,
            isoplane: IsoPlane::Left,
            grid_major: 5,
            adaptive: true,
            subdivide: false,
            beyond_limits: true,
            follow_ucs: false,
        }
    }
}

impl GridSnap {
    /// Whether every value is one the drawing can keep: finite, the snap's
    /// spacing greater than zero, the grid's not negative, the major lines'
    /// interval 1 to 100.
    pub fn check(&self) -> DocumentResult<()> {
        let finite = [
            self.grid_spacing.0,
            self.grid_spacing.1,
            self.snap_spacing.0,
            self.snap_spacing.1,
            self.snap_base.0,
            self.snap_base.1,
            self.snap_angle,
        ];
        if finite.iter().any(|v| !v.is_finite()) {
            return Err(GeometryError::NonFinite {
                what: "grid and snap setting",
            }
            .into());
        }
        if self.snap_spacing.0 <= 0.0 || self.snap_spacing.1 <= 0.0 {
            return Err(GeometryError::NegativeOrNonFinite {
                what: "snap spacing",
            }
            .into());
        }
        if self.grid_spacing.0 < 0.0 || self.grid_spacing.1 < 0.0 {
            return Err(GeometryError::NegativeOrNonFinite {
                what: "grid spacing",
            }
            .into());
        }
        if !(1..=MOST_GRID_MAJOR).contains(&self.grid_major) {
            return Err(DocumentError::UnsupportedOperation(format!(
                "a major grid line every {} lines: it must be 1 to {MOST_GRID_MAJOR}",
                self.grid_major
            )));
        }
        Ok(())
    }
}

impl Document {
    /// The grid and the snap the drawing keeps; AutoCAD's template's when
    /// it has no `*Active` viewport.
    pub fn grid_snap(&self) -> GridSnap {
        self.cad()
            .vports
            .get(ACTIVE)
            .map_or_else(GridSnap::default, read_grid_snap)
    }

    /// The grid and the snap of the tiled viewport `viewport` (ADR 0052
    /// D2); `None` when the drawing has no such viewport.
    pub fn grid_snap_of(&self, viewport: u64) -> Option<GridSnap> {
        self.tiled_entry(viewport).map(read_grid_snap)
    }

    /// Keeps the grid and the snap of the tiled viewport `viewport` (ADR
    /// 0052 D2). Not an edit; refused as [`Document::set_grid_snap`], or
    /// when there is no such viewport.
    pub fn set_grid_snap_of(&mut self, viewport: u64, settings: GridSnap) -> DocumentResult<()> {
        settings.check()?;
        let vport = self
            .tiled_entry_mut(viewport)
            .ok_or(DocumentError::ViewportNotFound(viewport))?;
        write_grid_snap(vport, settings);
        Ok(())
    }

    /// Keeps the grid and the snap in the drawing. Not an edit (see the
    /// module); refused, and nothing kept, when a value is not one it can
    /// keep ([`GridSnap::check`]). A drawing without a `*Active` viewport
    /// keeps nothing.
    pub fn set_grid_snap(&mut self, settings: GridSnap) -> DocumentResult<()> {
        settings.check()?;
        if let Some(vport) = self.cad_mut().vports.get_mut(ACTIVE) {
            write_grid_snap(vport, settings);
        }
        Ok(())
    }

    /// The model's limits (LIMMIN, LIMMAX), lower left and upper right: the
    /// grid stops at them unless [`GridSnap::beyond_limits`].
    pub fn limits(&self) -> ((f64, f64), (f64, f64)) {
        let header = &self.cad().header;
        let (low, high) = (header.model_space_limits_min, header.model_space_limits_max);
        ((low.x, low.y), (high.x, high.y))
    }
}

/// A viewport's grid and snap.
fn read_grid_snap(vport: &VPort) -> GridSnap {
    let flags = &vport.grid_flags;
    GridSnap {
        grid: vport.grid_on,
        snap: vport.snap_on,
        grid_spacing: (vport.grid_spacing.x, vport.grid_spacing.y),
        snap_spacing: (vport.snap_spacing.x, vport.snap_spacing.y),
        snap_base: (vport.snap_base.x, vport.snap_base.y),
        snap_angle: vport.snap_rotation,
        isometric: vport.snap_style,
        isoplane: IsoPlane::of_code(vport.snap_isopair),
        // A drawing may hold what AutoCAD would not take.
        grid_major: u16::try_from(vport.grid_major)
            .unwrap_or(1)
            .clamp(1, MOST_GRID_MAJOR),
        adaptive: flags.adaptive,
        subdivide: flags.subdivision,
        beyond_limits: flags.beyond_limits,
        follow_ucs: flags.follow_dynamic,
    }
}

/// Keeps a viewport's grid and snap.
fn write_grid_snap(vport: &mut VPort, settings: GridSnap) {
    use acadrust::types::Vector2;
    vport.grid_on = settings.grid;
    vport.snap_on = settings.snap;
    vport.grid_spacing = Vector2::new(settings.grid_spacing.0, settings.grid_spacing.1);
    vport.snap_spacing = Vector2::new(settings.snap_spacing.0, settings.snap_spacing.1);
    vport.snap_base = Vector2::new(settings.snap_base.0, settings.snap_base.1);
    vport.snap_rotation = settings.snap_angle;
    vport.snap_style = settings.isometric;
    vport.snap_isopair = settings.isoplane.code();
    vport.grid_major = settings.grid_major as i16;
    vport.grid_flags.adaptive = settings.adaptive;
    vport.grid_flags.subdivision = settings.subdivide;
    vport.grid_flags.beyond_limits = settings.beyond_limits;
    vport.grid_flags.follow_dynamic = settings.follow_ucs;
}

#[cfg(test)]
#[path = "grid_snap_tests.rs"]
mod tests;
