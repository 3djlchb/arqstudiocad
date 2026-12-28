//! Sheets made for the tests of the crates that draw them (`test-support`):
//! a paper, and viewports on it seen as a file may keep them.

use acadrust::Handle;
use acadrust::entities::{Circle, EntityType, Line, Viewport, ViewportRenderMode};
use acadrust::objects::ObjectType;
use acadrust::types::Vector3;

use crate::document::Document;
use crate::entity::EntityId;
use crate::layers::LayerId;
use crate::layouts::LayoutId;

/// A viewport to be put on a sheet.
#[derive(Clone, Debug)]
pub struct SampleWindow {
    /// Its middle on the sheet.
    pub center: (f64, f64),
    /// Its width and height there.
    pub size: (f64, f64),
    /// The middle of what it shows, on its view's plane.
    pub middle: (f64, f64),
    /// The model units it shows high.
    pub shows: f64,
    /// Toward the viewer.
    pub direction: [f64; 3],
    /// Its turn, in radians.
    pub twist: f64,
    /// Whether it is on.
    pub on: bool,
    /// Whether it hides what is behind.
    pub hidden: bool,
    /// The layers frozen in it.
    pub frozen: Vec<LayerId>,
    /// What it is clipped to.
    pub boundary: Option<EntityId>,
}

impl Default for SampleWindow {
    /// The plan at 1:1, 100 by 50 around the origin of both spaces.
    fn default() -> Self {
        Self {
            center: (0.0, 0.0),
            size: (100.0, 50.0),
            middle: (0.0, 0.0),
            shows: 50.0,
            direction: [0.0, 0.0, 1.0],
            twist: 0.0,
            on: true,
            hidden: false,
            frozen: Vec::new(),
            boundary: None,
        }
    }
}

impl Document {
    /// A new sheet of `width` by `height` millimetres without margins, its
    /// corner at the origin.
    pub fn sample_sheet(&mut self, name: &str, (width, height): (f64, f64)) -> LayoutId {
        let cad = self.cad_mut();
        let id = cad.add_layout(name).expect("a new layout");
        let Some(ObjectType::Layout(layout)) = cad.objects.get_mut(&id) else {
            panic!("no layout {name}")
        };
        (layout.paper_width, layout.paper_height) = (width, height);
        layout.plot_paper_units = 1;
        id.value()
    }

    /// `window` put on the sheet of `layout`.
    pub fn sample_window(&mut self, layout: LayoutId, window: SampleWindow) -> EntityId {
        let (x, y) = window.center;
        let mut view = Viewport::with_size(Vector3::new(x, y, 0.0), window.size.0, window.size.1);
        view.id = 2;
        view.view_height = window.shows;
        view.view_center = Vector3::new(window.middle.0, window.middle.1, 0.0);
        let [dx, dy, dz] = window.direction;
        view.view_direction = Vector3::new(dx, dy, dz);
        view.twist_angle = window.twist;
        view.status.is_off = !window.on;
        if window.hidden {
            view.render_mode = ViewportRenderMode::HiddenLine;
        }
        view.frozen_layers = window.frozen.iter().map(|id| Handle::new(*id)).collect();
        if let Some(id) = window.boundary {
            view.clip_boundary_handle = Handle::new(id);
            view.status.non_rectangular_clipping = true;
        }
        self.sample_on(layout, EntityType::Viewport(Box::new(view)))
    }

    /// A circle drawn on the paper of `layout`.
    pub fn sample_circle_on(
        &mut self,
        layout: LayoutId,
        (x, y): (f64, f64),
        radius: f64,
    ) -> EntityId {
        let circle = Circle::from_center_radius(Vector3::new(x, y, 0.0), radius);
        self.sample_on(layout, EntityType::Circle(circle))
    }

    /// A line drawn on the paper of `layout`.
    pub fn sample_line_on(&mut self, layout: LayoutId, a: (f64, f64), b: (f64, f64)) -> EntityId {
        let line = Line::from_coords(a.0, a.1, 0.0, b.0, b.1, 0.0);
        self.sample_on(layout, EntityType::Line(line))
    }

    /// Whether the linetypes are as long on the paper of `layout` through
    /// all its viewports (PSLTSCALE).
    pub fn sample_paper_linetypes(&mut self, layout: LayoutId, on: bool) {
        if let Some(ObjectType::Layout(layout)) =
            self.cad_mut().objects.get_mut(&Handle::new(layout))
        {
            layout.flags = i16::from(on);
        }
    }

    fn sample_on(&mut self, layout: LayoutId, entity: EntityType) -> EntityId {
        let name = self.layout(layout).expect("a layout").name;
        let id = self
            .cad_mut()
            .add_entity_to_layout(entity, &name)
            .expect("drawn on the paper")
            .value();
        self.sync_entity(id);
        id
    }
}
