//! The view a drawing keeps (ADR 0030 D2): its `*Active` viewport's
//! direction, center and height, as AutoCAD keeps them, so a drawing saved
//! in an isometric view opens in it, here and in AutoCAD.
//!
//! Keeping a view is not an edit: no change is recorded, so it makes no
//! undo step and leaves the drawing unmodified. A view never chosen here
//! leaves the viewport as the file had it.

use acadrust::tables::VPort;
use arq_geometry::{GeometryError, Vector3};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};

/// The name of the model's current viewport in the VPORT table.
const ACTIVE: &str = "*Active";

/// How the drawing is seen, as its `*Active` viewport keeps it.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct KeptView {
    /// From the target toward the viewer (AutoCAD's VIEWDIR), not
    /// normalized.
    pub direction: [f64; 3],
    /// The point looked at; the center is measured from it.
    pub target: [f64; 3],
    /// The view's turn about its direction, in radians (VIEWTWIST).
    pub twist: f64,
    /// The view's middle on its plane (across and up, from the target).
    pub center: (f64, f64),
    /// How many model units the view shows, top to bottom.
    pub height: f64,
}

/// How near the vertical a direction is taken as from above or below by
/// AutoCAD's arbitrary axis algorithm.
const ARBITRARY_AXIS: f64 = 1.0 / 64.0;

/// Which way of the model is right and which is up for who looks from
/// `direction`, toward the viewer and of any length, with the view turned
/// `twist` about it; `None` for a direction of no length or not finite.
pub fn view_axes(direction: [f64; 3], twist: f64) -> Option<([f64; 3], [f64; 3])> {
    let dot = |a: [f64; 3], b: [f64; 3]| a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    let unit = |v: [f64; 3]| {
        let length = dot(v, v).sqrt();
        (length.is_finite() && length > 0.0).then(|| v.map(|c| c / length))
    };
    let d = unit(direction)?;
    let hint = if d[0].abs() < ARBITRARY_AXIS && d[1].abs() < ARBITRARY_AXIS {
        [0.0, 1.0, 0.0]
    } else {
        [0.0, 0.0, 1.0]
    };
    let along = dot(hint, d);
    let up = unit([0, 1, 2].map(|i| hint[i] - along * d[i]))?;
    let right = [
        up[1] * d[2] - up[2] * d[1],
        up[2] * d[0] - up[0] * d[2],
        up[0] * d[1] - up[1] * d[0],
    ];
    if twist == 0.0 {
        return Some((right, up));
    }
    // The view turns what is seen counterclockwise: its own axes turn the
    // other way.
    let (sin, cos) = twist.sin_cos();
    let mix = |a: f64, b: f64| [0, 1, 2].map(|i| a * right[i] + b * up[i]);
    Some((mix(cos, -sin), mix(sin, cos)))
}

impl Document {
    /// The view the drawing keeps; `None` when it has no `*Active`
    /// viewport.
    pub fn kept_view(&self) -> Option<KeptView> {
        self.cad().vports.get(ACTIVE).map(read_kept)
    }

    /// The view the tiled viewport `viewport` keeps (ADR 0052); `None`
    /// when there is no such viewport.
    pub fn kept_view_of(&self, viewport: u64) -> Option<KeptView> {
        self.tiled_entry(viewport).map(read_kept)
    }

    /// Keeps a parallel view in the tiled viewport `viewport`, as
    /// [`Document::keep_view`] keeps the current one's (ADR 0052). Not an
    /// edit; refused when there is no such viewport.
    pub fn keep_view_in(
        &mut self,
        viewport: u64,
        direction: [f64; 3],
        center: (f64, f64),
        height: f64,
    ) -> DocumentResult<()> {
        check_view(direction, center, height)?;
        let vport = self
            .tiled_entry_mut(viewport)
            .ok_or(DocumentError::ViewportNotFound(viewport))?;
        write_kept(vport, direction, center, height);
        Ok(())
    }

    /// How many times as wide as high what the drawing's view shows is, as
    /// its file says it; `None` when it does not.
    pub fn shown_aspect(&self) -> Option<f64> {
        let aspect = self.cad().vports.get(ACTIVE)?.aspect_ratio;
        (aspect.is_finite() && aspect > 0.0).then_some(aspect)
    }

    /// Keeps a parallel view in the drawing: seen from `direction`, without
    /// a turn, its middle at `center` on the view's plane (across and up,
    /// from the origin) and `height` model units high. Not an edit (see the
    /// module). A drawing without a `*Active` viewport keeps nothing.
    pub fn keep_view(
        &mut self,
        direction: [f64; 3],
        center: (f64, f64),
        height: f64,
    ) -> DocumentResult<()> {
        check_view(direction, center, height)?;
        if let Some(vport) = self.cad_mut().vports.get_mut(ACTIVE) {
            write_kept(vport, direction, center, height);
        }
        Ok(())
    }
}

/// A viewport's view.
fn read_kept(vport: &VPort) -> KeptView {
    let (d, t) = (vport.view_direction, vport.view_target);
    KeptView {
        direction: [d.x, d.y, d.z],
        target: [t.x, t.y, t.z],
        twist: vport.view_twist,
        center: (vport.view_center.x, vport.view_center.y),
        height: vport.view_height,
    }
}

pub(crate) fn check_view(
    direction: [f64; 3],
    center: (f64, f64),
    height: f64,
) -> DocumentResult<()> {
    let [x, y, z] = direction;
    Vector3::new(x, y, z)?.normalized()?;
    if !(center.0.is_finite() && center.1.is_finite()) {
        return Err(GeometryError::NonFinite {
            what: "view center",
        }
        .into());
    }
    if !(height.is_finite() && height > 0.0) {
        return Err(GeometryError::NegativeOrNonFinite {
            what: "view height",
        }
        .into());
    }
    Ok(())
}

fn write_kept(vport: &mut VPort, direction: [f64; 3], center: (f64, f64), height: f64) {
    let [x, y, z] = direction;
    vport.view_direction = acadrust::types::Vector3::new(x, y, z);
    // The view's plane through the origin: its center is then the view's
    // own across and up.
    vport.view_target = acadrust::types::Vector3::new(0.0, 0.0, 0.0);
    vport.view_twist = 0.0;
    vport.view_center = acadrust::types::Vector2::new(center.0, center.1);
    vport.view_height = height;
}

#[cfg(test)]
#[path = "kept_view_tests.rs"]
mod tests;
