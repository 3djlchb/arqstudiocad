//! `View`: which way the model is seen (ADR 0030), AutoCAD's preset views
//! or any other direction (ADR 0050 D7, delivery 5).
//!
//! A view projects in parallel onto the plane facing its direction, with
//! Z up on screen except from above and below. The projected coordinates
//! play the part the plan's X and Y play in plan, so the camera, zoom and
//! pan work alike in every view.
//!
//! Model space's own views keep Z up on screen (Y from straight above or
//! below): each is its direction alone. A viewport on a sheet may also be
//! turned about its line of sight ([`View::Turned`], ADR 0072), as a site
//! plan laid square on its paper is; AutoCAD's free orbit, which makes one
//! in model space, comes with Free Geometry (phase 05).

use arq_core::{Document, KeptView};
use arq_geometry::Point3;

/// A direction toward the viewer that is none of the preset views: of
/// length one, finite. Only [`View::looking`] makes one.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Direction([f64; 3]);

impl Direction {
    /// Its components.
    pub fn get(self) -> [f64; 3] {
        self.0
    }
}

/// A direction and a turn about it: how a viewport on a sheet may see the
/// model. Only [`View::through`] makes one.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Turned {
    direction: Direction,
    /// Counterclockwise on the screen, in radians; never 0.
    twist: f64,
}

/// One of AutoCAD's preset views, or any other direction. `Top` is the
/// plan.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum View {
    /// The plan, seen from above.
    #[default]
    Top,
    /// Seen from below.
    Bottom,
    /// Seen from the front, looking north (+Y).
    Front,
    /// Seen from the back, looking south.
    Back,
    /// Seen from the left, looking east (+X).
    Left,
    /// Seen from the right, looking west.
    Right,
    /// From the southwest, above: AutoCAD's SW Isometric.
    SwIso,
    /// From the southeast, above.
    SeIso,
    /// From the northeast, above.
    NeIso,
    /// From the northwest, above.
    NwIso,
    /// From any other direction, as orbiting leaves it: AutoCAD's custom
    /// view.
    Custom(Direction),
    /// From any direction, turned about it.
    Turned(Turned),
}

/// A turn smaller than this is none, in radians.
const NO_TURN: f64 = 1e-9;

impl View {
    /// Every preset view, in AutoCAD's order.
    pub const ALL: [View; 10] = [
        View::Top,
        View::Bottom,
        View::Front,
        View::Back,
        View::Left,
        View::Right,
        View::SwIso,
        View::SeIso,
        View::NeIso,
        View::NwIso,
    ];

    /// Its name, as `-VIEW` takes it, in lowercase; `custom` for any other
    /// direction, which `-VIEW` does not take.
    pub fn name(self) -> &'static str {
        match self {
            View::Top => "top",
            View::Bottom => "bottom",
            View::Front => "front",
            View::Back => "back",
            View::Left => "left",
            View::Right => "right",
            View::SwIso => "swiso",
            View::SeIso => "seiso",
            View::NeIso => "neiso",
            View::NwIso => "nwiso",
            View::Custom(_) | View::Turned(_) => "custom",
        }
    }

    /// Whether it is one of the ten preset views.
    pub fn is_preset(self) -> bool {
        !matches!(self, View::Custom(_) | View::Turned(_))
    }

    /// How a viewport on a sheet sees the model, with its turn; `None`
    /// when its direction is not one.
    pub fn through(kept: KeptView) -> Option<View> {
        let straight = View::looking(kept.direction)?;
        let twist = kept.twist.rem_euclid(std::f64::consts::TAU);
        if !twist.is_finite() {
            return None;
        }
        if twist < NO_TURN || std::f64::consts::TAU - twist < NO_TURN {
            return Some(straight);
        }
        Some(View::Turned(Turned {
            direction: Direction(unit(straight.direction())),
            twist,
        }))
    }

    /// The middle of what a viewport on a sheet shows, on this view's plane
    /// through the origin: the kept center is from its target.
    pub fn middle_of(self, kept: KeptView) -> (f64, f64) {
        let (right, up) = self.axes();
        (
            kept.center.0 + dot(kept.target, right),
            kept.center.1 + dot(kept.target, up),
        )
    }

    /// Where the target of a kept view is on this view's plane through the
    /// origin: files measure from there what of the plane is plotted.
    pub fn target_of(self, kept: KeptView) -> (f64, f64) {
        self.middle_of(KeptView {
            center: (0.0, 0.0),
            ..kept
        })
    }

    /// How far the plan is turned, when this is the plan seen from above:
    /// 0 for the plan itself. `None` for any other direction.
    pub fn plan_turn(self) -> Option<f64> {
        match self {
            View::Top => Some(0.0),
            View::Turned(t) if t.direction.0 == [0.0, 0.0, 1.0] => Some(t.twist),
            _ => None,
        }
    }

    /// The view seen from `direction` (toward the viewer, of any length):
    /// the preset one when it is a preset's, a custom one otherwise. `None`
    /// for a direction of no length or not finite.
    pub fn looking(direction: [f64; 3]) -> Option<View> {
        let length = dot(direction, direction).sqrt();
        if !(length.is_finite() && length > 0.0) {
            return None;
        }
        let d = direction.map(|c| c / length);
        Some(View::from_direction(d).unwrap_or(View::Custom(Direction(d))))
    }

    /// The preset view of `name`, ignoring case.
    pub fn from_name(name: &str) -> Option<View> {
        View::ALL
            .into_iter()
            .find(|v| v.name().eq_ignore_ascii_case(name))
    }

    /// The preset view seen from `direction` (toward the viewer, of any
    /// length); `None` for any other direction.
    pub fn from_direction(direction: [f64; 3]) -> Option<View> {
        let length = dot(direction, direction).sqrt();
        if !(length.is_finite() && length > 0.0) {
            return None;
        }
        let d = direction.map(|c| c / length);
        View::ALL.into_iter().find(|view| {
            let u = unit(view.direction());
            (0..3).all(|i| (u[i] - d[i]).abs() < 1e-9)
        })
    }

    /// The view `doc` keeps (ADR 0030 D2), as [`View::of_kept`]; the plan
    /// when it keeps none.
    pub fn kept_in(doc: &Document) -> View {
        doc.kept_view().map_or_else(View::default, View::of_kept)
    }

    /// A kept view when it is not turned, preset or not; else the plan,
    /// the drawing's own view left as it is.
    pub fn of_kept(kept: KeptView) -> View {
        if kept.twist.abs() >= 1e-9 {
            return View::Top;
        }
        View::looking(kept.direction).unwrap_or_default()
    }

    /// Where a kept view looks and how much it shows, as a camera takes
    /// them: its center on the view's plane through the origin (the kept
    /// center is from its target) and its height. `None` when the view is
    /// not one this one draws (turned), its height is
    /// not a positive number, or it is the codec's own default viewport (a
    /// new drawing's, or one a file lacked: the plan about the origin, 10
    /// high), which no one chose: the caller shows all instead.
    pub fn kept_frame(kept: KeptView) -> Option<((f64, f64), f64)> {
        let untouched = kept.direction == [0.0, 0.0, 1.0]
            && kept.target == [0.0; 3]
            && kept.center == (0.0, 0.0)
            && kept.height == 10.0;
        if untouched {
            return None;
        }
        View::frame(kept)
    }

    /// Where a view kept by the drawing, its own or a named one (ADR
    /// 0051), looks and how much it shows high, as a camera takes them;
    /// `None` when it is turned or its height is not a positive number.
    pub fn frame(kept: KeptView) -> Option<((f64, f64), f64)> {
        let view = View::of_kept(kept);
        let matches = kept.twist.abs() < 1e-9 && View::looking(kept.direction) == Some(view);
        let height = kept.height;
        if !matches || !(height.is_finite() && height > 0.0) {
            return None;
        }
        let (right, up) = view.axes();
        let center = (
            kept.center.0 + dot(kept.target, right),
            kept.center.1 + dot(kept.target, up),
        );
        (center.0.is_finite() && center.1.is_finite()).then_some((center, height))
    }

    /// From the model toward the viewer, as AutoCAD's VIEWDIR.
    pub fn direction(self) -> [f64; 3] {
        match self {
            View::Top => [0.0, 0.0, 1.0],
            View::Bottom => [0.0, 0.0, -1.0],
            View::Front => [0.0, -1.0, 0.0],
            View::Back => [0.0, 1.0, 0.0],
            View::Left => [-1.0, 0.0, 0.0],
            View::Right => [1.0, 0.0, 0.0],
            View::SwIso => [-1.0, -1.0, 1.0],
            View::SeIso => [1.0, -1.0, 1.0],
            View::NeIso => [1.0, 1.0, 1.0],
            View::NwIso => [-1.0, 1.0, 1.0],
            View::Custom(direction) => direction.get(),
            View::Turned(t) => t.direction.get(),
        }
    }

    /// The world directions of the screen's right and up: up is Z (Y
    /// from above and below) turned square to the line of sight, right is
    /// up crossed with the direction toward the viewer. They are AutoCAD's
    /// display coordinates, by its arbitrary axis algorithm: Y counts as
    /// "from above or below" within 1/64 of the vertical, so a kept center
    /// means the same here and there.
    pub fn axes(self) -> ([f64; 3], [f64; 3]) {
        let d = unit(self.direction());
        let hint = if d[0].abs() < ARBITRARY_AXIS && d[1].abs() < ARBITRARY_AXIS {
            [0.0, 1.0, 0.0]
        } else {
            [0.0, 0.0, 1.0]
        };
        let along = dot(hint, d);
        let up = unit([
            hint[0] - along * d[0],
            hint[1] - along * d[1],
            hint[2] - along * d[2],
        ]);
        let right = [
            up[1] * d[2] - up[2] * d[1],
            up[2] * d[0] - up[0] * d[2],
            up[0] * d[1] - up[1] * d[0],
        ];
        let View::Turned(Turned { twist, .. }) = self else {
            return (right, up);
        };
        // The view turns what is seen counterclockwise: its own axes turn
        // the other way.
        let (sin, cos) = twist.sin_cos();
        let mix = |a: f64, b: f64| [0, 1, 2].map(|i| a * right[i] + b * up[i]);
        (mix(cos, -sin), mix(sin, cos))
    }

    /// The point of the XY plane (z = 0) seen at `(across, up)` on the
    /// view's plane, along the line of sight: where a point picked in the
    /// view falls (ADR 0030 D4). `None` where the plane is seen edge on
    /// (Front, Back, Left, Right).
    pub fn plane_point(self, across: f64, up: f64) -> Option<(f64, f64)> {
        let d = unit(self.direction());
        if d[2].abs() < 1e-9 {
            return None;
        }
        let (right, top) = self.axes();
        let at = |i: usize| across * right[i] + up * top[i];
        let t = -at(2) / d[2];
        Some((at(0) + t * d[0], at(1) + t * d[1]))
    }

    /// Where a point falls on the view's plane: across, and up.
    pub fn project(self, p: Point3) -> (f64, f64) {
        self.projection().project(p)
    }

    /// The view's axes taken once, to project many points: what
    /// [`Self::project`] gives, without working the axes out again for
    /// each point.
    pub fn projection(self) -> Projection {
        let (right, up) = self.axes();
        Projection { right, up }
    }
}

/// Points onto a view's plane, its axes worked out once
/// ([`View::projection`]).
#[derive(Clone, Copy, Debug)]
pub struct Projection {
    right: [f64; 3],
    up: [f64; 3],
}

impl Projection {
    /// Where a point falls on the view's plane: across, and up.
    pub fn project(&self, p: Point3) -> (f64, f64) {
        let p = [p.x(), p.y(), p.z()];
        (dot(p, self.right), dot(p, self.up))
    }
}

/// How near the vertical a direction is taken as from above or below by
/// AutoCAD's arbitrary axis algorithm.
const ARBITRARY_AXIS: f64 = 1.0 / 64.0;

fn dot(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

fn unit(v: [f64; 3]) -> [f64; 3] {
    let length = dot(v, v).sqrt();
    [v[0] / length, v[1] / length, v[2] / length]
}

#[cfg(test)]
#[path = "view_tests.rs"]
mod tests;
