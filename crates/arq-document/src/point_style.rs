//! Points and the drawing's point style (ADR 0066 D1), as AutoCAD's:
//! PDMODE, the figure every point is drawn as, and PDSIZE, its size.
//!
//! PDMODE's figure is 0 a dot, 1 nothing, 2 a cross, 3 an X or 4 a tick
//! up from the point, plus 32 a circle around it, 64 a square or 96 both.
//! PDSIZE above 0 is the figure's size in drawing units; 0 is 5 % of the
//! view's height and below 0 that percentage of it, so those points are
//! drawn by the view, as [`Shape::Marker`]s, and follow the zoom at once.

use acadrust::EntityType;
use acadrust::entities::Point;
use acadrust::types::Vector3;
use arq_geometry::{Point2, Point3};

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};

/// The part of the view's height a point is drawn by when PDSIZE is 0.
pub const DEFAULT_VIEW_FRACTION: f64 = 0.05;

/// How big a point's figure is drawn.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum MarkerSize {
    /// Its size in drawing units (PDSIZE above 0).
    Units(f64),
    /// A part of the view's height, 0.05 for 5 % (PDSIZE 0 or below).
    View(f64),
}

/// A point drawn with the drawing's point style: its figure, PDMODE, at
/// `at`, `size` tall and wide. The figure is centred on the point, the
/// tick of 4 going up half the size.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Marker {
    /// Where the point is, in plan.
    pub at: Point2,
    /// PDMODE: the figure, 0 to 4, plus 32, 64 or 96.
    pub mode: i16,
    /// The figure's size.
    pub size: MarkerSize,
}

/// The figure's parts, in halves of its size around the point: segments
/// as pairs of ends, then whether a circle and a square go round it. A
/// dot is a segment of no length.
#[derive(Clone, Debug, PartialEq)]
pub struct Figure {
    /// Straight strokes, from and to, in halves of the size.
    pub strokes: Vec<([f64; 2], [f64; 2])>,
    /// A circle of the half size around the point (32).
    pub circle: bool,
    /// A square of the size around the point (64).
    pub square: bool,
}

impl Marker {
    /// What this marker draws.
    pub fn figure(&self) -> Figure {
        figure(self.mode)
    }
}

/// The figure of PDMODE `mode`.
pub fn figure(mode: i16) -> Figure {
    let strokes = match mode & 31 {
        0 => vec![([0.0, 0.0], [0.0, 0.0])],
        2 => vec![([-1.0, 0.0], [1.0, 0.0]), ([0.0, -1.0], [0.0, 1.0])],
        3 => vec![([-1.0, -1.0], [1.0, 1.0]), ([-1.0, 1.0], [1.0, -1.0])],
        4 => vec![([0.0, 0.0], [0.0, 1.0])],
        _ => Vec::new(),
    };
    let mut strokes = strokes;
    let square = mode & 64 != 0;
    if square {
        for (a, b) in [
            ([-1.0, -1.0], [1.0, -1.0]),
            ([1.0, -1.0], [1.0, 1.0]),
            ([1.0, 1.0], [-1.0, 1.0]),
            ([-1.0, 1.0], [-1.0, -1.0]),
        ] {
            strokes.push((a, b));
        }
    }
    Figure {
        strokes,
        circle: mode & 32 != 0,
        square,
    }
}

/// Whether `mode` is a PDMODE AutoCAD knows.
pub fn valid_mode(mode: i16) -> bool {
    (0..=100).contains(&mode) && matches!(mode & 31, 0..=4) && mode & !(31 | 96) == 0
}

/// How a point is drawn for PDSIZE `size`.
pub fn marker_size(size: f64) -> MarkerSize {
    if size > 0.0 {
        MarkerSize::Units(size)
    } else if size < 0.0 {
        MarkerSize::View(-size / 100.0)
    } else {
        MarkerSize::View(DEFAULT_VIEW_FRACTION)
    }
}

impl Document {
    /// The drawing's point style: PDMODE and PDSIZE, as its header keeps
    /// them; a mode AutoCAD does not know reads as 0, a size that is not a
    /// number as 0.
    pub fn point_style(&self) -> (i16, f64) {
        let h = &self.cad().header;
        let mode = if valid_mode(h.point_display_mode) {
            h.point_display_mode
        } else {
            0
        };
        let size = if h.point_display_size.is_finite() {
            h.point_display_size
        } else {
            0.0
        };
        (mode, size)
    }

    /// Sets PDMODE and PDSIZE (PTYPE's OK): every point is drawn again
    /// with them. A mode AutoCAD does not know or a size that is not a
    /// number changes nothing.
    pub fn set_point_style(&mut self, mode: i16, size: f64) -> DocumentResult<()> {
        if !valid_mode(mode) {
            return Err(DocumentError::InvalidPointMode(mode));
        }
        if !size.is_finite() {
            return Err(DocumentError::InvalidPointSize(size));
        }
        if self.point_style() != (mode, size) {
            // The header is structure: undo brings it back from a snapshot.
            self.touch_structure();
            let h = &mut self.cad_mut().header;
            h.point_display_mode = mode;
            h.point_display_size = size;
            self.note_document();
        }
        Ok(())
    }

    /// Draws a POINT at `at` on the current layer (POINT, ADR 0066 D1);
    /// returns its id.
    pub fn add_point(&mut self, at: Point3) -> DocumentResult<EntityId> {
        let mut point = Point::new();
        point.location = Vector3::new(at.x(), at.y(), at.z());
        point.common.layer = self.current_layer_uncounted().name().to_owned();
        let drawn = self.drawn(EntityType::Point(point));
        let h = self.cad_mut().add_entity(drawn)?;
        self.sync_entity(h.value());
        Ok(h.value())
    }
}

#[cfg(test)]
#[path = "point_style_tests.rs"]
mod tests;
