//! Translation between the engine's (AcadRust) entities and our types. The only place
//! that reads or writes codec geometry fields.

use acadrust::types::{Matrix4, Transform, Vector3};
use acadrust::{EntityType, Handle};
use arq_geometry::{Arc, Bounds2, Circle, Geometry2, Line, Point2, Transform2};

use crate::cell_text::emphasis_of;
use crate::entity::{Color, Entity, EntityId, PlanGeometry, TextData};
use crate::error::{DocumentError, DocumentResult};
use crate::ocs::{PlanNormal, plan_normal};
use crate::owned_polyline::OwnedPolyline;
use crate::text_layout::{HAlign, Layout, TextFrame, VAlign, layout, mtext_paragraphs};

/// How far the letters of a text written in italic lean, in radians: the
/// built-in font has none of its own.
const LEAN: f64 = 15.0 * std::f64::consts::PI / 180.0;

/// Our view of a codec entity.
pub(crate) fn read_entity(e: &EntityType) -> Entity {
    read_entity_with(e, plan_of(e))
}

/// [`read_entity`] with its plan geometry already known, as the own model
/// keeps it: not read again (a spline's is made from its codec record).
pub(crate) fn read_entity_with(e: &EntityType, plan: Option<PlanGeometry>) -> Entity {
    let bounds = bounds_with(e, plan.clone());
    let transformable = plan.is_some() || is_whole_transformable(e);
    Entity {
        plan,
        transformable,
        text: text_data(e),
        ..read_common(e, bounds, details(e))
    }
}

/// Our view of the lightweight polyline `e`, which the own model keeps as
/// `polyline`: its box and its details are the model's.
pub(crate) fn read_polyline(e: &EntityType, polyline: &OwnedPolyline) -> Entity {
    let bounds = polyline.bounds().or_else(|| codec_bounds(e));
    Entity {
        transformable: true,
        ..read_common(
            e,
            bounds,
            polyline_details(
                polyline.vertices().len(),
                polyline.is_closed(),
                polyline.elevation(),
                polyline.constant_width(),
                polyline.thickness(),
            ),
        )
    }
}

/// What every entity has, with the box and the details given.
fn read_common(e: &EntityType, bounds: Option<Bounds2>, details: Vec<(String, String)>) -> Entity {
    let common = e.common();
    Entity {
        id: e.as_entity().handle().value(),
        kind: e.as_entity().entity_type(),
        layer: e.as_entity().layer().to_owned(),
        color: color_from_codec(e.as_entity().color()),
        linetype: if common.linetype.is_empty() {
            "ByLayer".to_owned()
        } else {
            common.linetype.clone()
        },
        linetype_scale: common.linetype_scale,
        lineweight: lineweight_text(common.line_weight),
        details,
        bounds,
        transformable: false,
        plan: None,
        text: None,
    }
}

fn lineweight_text(weight: acadrust::types::LineWeight) -> String {
    match weight {
        acadrust::types::LineWeight::ByLayer => "ByLayer".to_owned(),
        acadrust::types::LineWeight::ByBlock => "ByBlock".to_owned(),
        acadrust::types::LineWeight::Default => "Default".to_owned(),
        acadrust::types::LineWeight::Value(value) => {
            format!("{:.2} mm", f64::from(value) / 100.0)
        }
    }
}

fn details(e: &EntityType) -> Vec<(String, String)> {
    match e {
        EntityType::Insert(insert) => vec![
            ("Block name".to_owned(), insert.block_name.clone()),
            (
                "Insertion point".to_owned(),
                format!(
                    "{:.6}, {:.6}, {:.6}",
                    insert.insert_point.x, insert.insert_point.y, insert.insert_point.z
                ),
            ),
            (
                "Scale".to_owned(),
                format!(
                    "{:.6}, {:.6}, {:.6}",
                    insert.x_scale(),
                    insert.y_scale(),
                    insert.z_scale()
                ),
            ),
            (
                "Rotation".to_owned(),
                format!("{:.6}", insert.rotation.to_degrees()),
            ),
            ("Attributes".to_owned(), insert.attributes.len().to_string()),
            ("Columns".to_owned(), insert.column_count.to_string()),
            ("Rows".to_owned(), insert.row_count.to_string()),
        ],
        EntityType::Table(table) => {
            let (at, along) = (table.insertion_point, table.horizontal_direction);
            vec![
                (
                    "Insertion point".to_owned(),
                    format!("{:.6}, {:.6}, {:.6}", at.x, at.y, at.z),
                ),
                (
                    "Rotation".to_owned(),
                    format!("{:.6}", along.y.atan2(along.x).to_degrees()),
                ),
                ("Columns".to_owned(), table.columns.len().to_string()),
                ("Rows".to_owned(), table.rows.len().to_string()),
            ]
        }
        EntityType::LwPolyline(p) => polyline_details(
            p.vertices.len(),
            p.is_closed,
            p.elevation,
            p.constant_width,
            p.thickness,
        ),
        _ => Vec::new(),
    }
}

/// A lightweight polyline's details, as Properties lists them.
fn polyline_details(
    vertices: usize,
    closed: bool,
    elevation: f64,
    constant_width: f64,
    thickness: f64,
) -> Vec<(String, String)> {
    vec![
        ("Vertices".to_owned(), vertices.to_string()),
        ("Closed".to_owned(), closed.to_string()),
        ("Elevation".to_owned(), format!("{elevation:.6}")),
        ("Constant width".to_owned(), format!("{constant_width:.6}")),
        ("Thickness".to_owned(), format!("{thickness:.6}")),
    ]
}

/// Blocks, lightweight polylines and the simple kinds below, which move, rotate,
/// scale, mirror and copy as a whole (ADR 0016, D1). A block array
/// (MINSERT) too: its spacing follows the transformation
/// ([`transform_whole`]).
pub(crate) fn is_whole_transformable(e: &EntityType) -> bool {
    match e {
        EntityType::Insert(i) => plan_normal(i.normal.x, i.normal.y, i.normal.z).is_some(),
        EntityType::LwPolyline(p) => plan_normal(p.normal.x, p.normal.y, p.normal.z).is_some(),
        EntityType::Text(t) => plan_normal(t.normal.x, t.normal.y, t.normal.z).is_some(),
        EntityType::MText(t) => plan_normal(t.normal.x, t.normal.y, t.normal.z).is_some(),
        // A spline lying in the plan, by our geometry (ADR 0042).
        EntityType::Spline(sp) => crate::drawing::spline_in_plan(sp),
        // ACIS bodies whose data reads: their placement takes the change
        // (maintainer, 2026-11-05).
        EntityType::Solid3D(_)
        | EntityType::Region(_)
        | EntityType::Body(_)
        | EntityType::Surface(_) => crate::acis::parsed(e).is_some(),
        // Simple kinds the codec carries whole (maintainer, 2026-12-10):
        // hatches with their boundaries, seeds and pattern, points, 2D
        // solids (and traces) and 2D polylines in the plan; 3D polylines,
        // 3D faces, rays and construction lines, in world coordinates,
        // wherever they lie.
        EntityType::Hatch(h) => plan_normal(h.normal.x, h.normal.y, h.normal.z).is_some(),
        EntityType::Point(pt) => plan_normal(pt.normal.x, pt.normal.y, pt.normal.z).is_some(),
        EntityType::Solid(s) => plan_normal(s.normal.x, s.normal.y, s.normal.z).is_some(),
        EntityType::Polyline2D(p) => plan_normal(p.normal.x, p.normal.y, p.normal.z).is_some(),
        // Dimensions in the plan, their blocks made again or carried
        // (ADR 0059 D5).
        EntityType::Dimension(d) => {
            let n = d.base().normal;
            plan_normal(n.x, n.y, n.z).is_some()
        }
        // Tables in the plan, with their blocks (ADR 0069 D1).
        EntityType::Table(t) => plan_normal(t.normal.x, t.normal.y, t.normal.z).is_some(),
        // A layout's, on its paper (ADR 0072 D4).
        EntityType::Viewport(_)
        | EntityType::Polyline(_)
        | EntityType::Polyline3D(_)
        | EntityType::Face3D(_)
        | EntityType::Ray(_)
        | EntityType::XLine(_) => true,
        _ => false,
    }
}

/// A TEXT or MTEXT drawn in plan, as the editor sees it (ADR 0022).
pub(crate) fn text_data(e: &EntityType) -> Option<TextData> {
    use acadrust::entities::TextHorizontalAlignment as H;
    match e {
        EntityType::Text(t) => {
            let normal = plan_normal(t.normal.x, t.normal.y, t.normal.z)?;
            let (x, y) = text_anchor_ocs(t);
            let (x, y, _) = normal.map_point(x, y, 0.0);
            Some(TextData {
                content: t.value.clone(),
                anchor: point(x, y)?,
                height: t.height,
                rotation: normal.map_angle(t.rotation),
                style: t.style.clone(),
                justification: text_justification(t),
                width_factor: t.width_factor,
                oblique: t.oblique_angle,
                width: 0.0,
                multiline: false,
                sizes_editable: !matches!(t.horizontal_alignment, H::Aligned | H::Fit),
                content_editable: true,
            })
        }
        EntityType::MText(t) => {
            plan_normal(t.normal.x, t.normal.y, t.normal.z)?;
            Some(TextData {
                // Plain paragraphs read as lines; formatted content as stored.
                content: if has_formatting(&t.value) {
                    t.value.clone()
                } else {
                    plain_paragraphs(&t.value)
                },
                anchor: point(t.insertion_point.x, t.insertion_point.y)?,
                height: t.height,
                rotation: t.rotation,
                style: t.style.clone(),
                justification: attachment_name(t.attachment_point),
                width_factor: 1.0,
                oblique: 0.0,
                width: t.rectangle_width,
                multiline: true,
                sizes_editable: true,
                content_editable: !has_formatting(&t.value),
            })
        }
        _ => None,
    }
}

/// A TEXT anchors at its insertion point when left-justified on the
/// baseline, else at its alignment point (ADR 0022 D3); in its OCS.
pub(crate) fn text_anchor_ocs(t: &acadrust::Text) -> (f64, f64) {
    use acadrust::entities::{TextHorizontalAlignment as H, TextVerticalAlignment as V};
    let first = (t.insertion_point.x, t.insertion_point.y);
    if matches!(t.horizontal_alignment, H::Left | H::Aligned | H::Fit)
        && matches!(t.vertical_alignment, V::Baseline)
    {
        return first;
    }
    t.alignment_point.map_or(first, |a| (a.x, a.y))
}

fn text_justification(t: &acadrust::Text) -> &'static str {
    use acadrust::entities::{TextHorizontalAlignment as H, TextVerticalAlignment as V};
    match (t.horizontal_alignment, t.vertical_alignment) {
        (H::Aligned, _) => "Aligned",
        (H::Fit, _) => "Fit",
        (H::Middle, _) => "Middle",
        (H::Left, V::Baseline) => "Left",
        (H::Center, V::Baseline) => "Center",
        (H::Right, V::Baseline) => "Right",
        (H::Left, V::Bottom) => "BottomLeft",
        (H::Center, V::Bottom) => "BottomCenter",
        (H::Right, V::Bottom) => "BottomRight",
        (H::Left, V::Middle) => "MiddleLeft",
        (H::Center, V::Middle) => "MiddleCenter",
        (H::Right, V::Middle) => "MiddleRight",
        (H::Left, V::Top) => "TopLeft",
        (H::Center, V::Top) => "TopCenter",
        (H::Right, V::Top) => "TopRight",
    }
}

fn attachment_name(a: acadrust::entities::AttachmentPoint) -> &'static str {
    use acadrust::entities::AttachmentPoint as A;
    match a {
        A::TopLeft => "TopLeft",
        A::TopCenter => "TopCenter",
        A::TopRight => "TopRight",
        A::MiddleLeft => "MiddleLeft",
        A::MiddleCenter => "MiddleCenter",
        A::MiddleRight => "MiddleRight",
        A::BottomLeft => "BottomLeft",
        A::BottomCenter => "BottomCenter",
        A::BottomRight => "BottomRight",
    }
}

/// Whether MTEXT content holds formatting codes: a backslash code or a
/// brace group (ADR 0022 D4).
pub(crate) fn has_formatting(value: &str) -> bool {
    let mut chars = value.chars();
    while let Some(c) = chars.next() {
        match c {
            // Paragraphs and escaped characters are not formatting (D6).
            '\\' => {
                if !matches!(chars.next(), Some('P' | '\\' | '{' | '}')) {
                    return true;
                }
            }
            '{' | '}' => return true,
            _ => {}
        }
    }
    false
}

/// MTEXT content without formatting as plain text: paragraphs become line
/// breaks and escaped characters themselves.
pub(crate) fn plain_paragraphs(value: &str) -> String {
    let mut plain = String::with_capacity(value.len());
    let mut chars = value.chars();
    while let Some(c) = chars.next() {
        match (c, c == '\\') {
            (_, true) => match chars.next() {
                Some('P') => plain.push('\n'),
                Some(other) => plain.push(other),
                None => {}
            },
            (c, false) => plain.push(c),
        }
    }
    plain
}

/// Plain text as MTEXT content: line breaks become paragraphs, and the
/// characters MTEXT reads as codes are escaped.
pub(crate) fn mtext_content(plain: &str) -> String {
    let mut value = String::with_capacity(plain.len());
    for c in plain.chars() {
        match c {
            '\\' | '{' | '}' => {
                value.push('\\');
                value.push(c);
            }
            '\n' => value.push_str("\\P"),
            '\r' => {}
            c => value.push(c),
        }
    }
    value
}

/// After a transformation that reflects, a text stays readable (ADR 0022
/// D2, AutoCAD's `MIRRTEXT = 0`): of the two upright frames that fit the
/// mirrored text, the one whose up direction is closer to the original's is
/// kept; when it reverses the reading direction, the horizontal
/// justification is mirrored too. `before` is the reading direction
/// (world radians) before `t`.
fn keep_text_readable(e: &mut EntityType, t: Transform2, before: f64) {
    let [[a, b, _], [c, d, _]] = t.affine();
    let (dx, dy) = (
        a * before.cos() + b * before.sin(),
        c * before.cos() + d * before.sin(),
    );
    let (ux, uy) = (-before.sin(), before.cos());
    let mirrored_up = (a * ux + b * uy, c * ux + d * uy);
    let mut world = dy.atan2(dx);
    // A text drawn along the mirrored direction has up = −(mirrored up);
    // turning it half round gives up = +(mirrored up), reading backwards.
    let turn = mirrored_up.0 * ux + mirrored_up.1 * uy > 0.0;
    if turn {
        world += std::f64::consts::PI;
    }
    match e {
        EntityType::Text(text) => {
            let Some(normal) = plan_normal(text.normal.x, text.normal.y, text.normal.z) else {
                return;
            };
            text.rotation = normal.map_angle(world);
            if turn {
                mirror_text_justification(text);
            }
        }
        EntityType::MText(text) => {
            text.rotation = world;
            text.dwg_x_direction = None;
            if turn {
                text.attachment_point = mirrored_attachment(text.attachment_point);
            }
        }
        _ => {}
    }
}

/// Left ↔ right for a TEXT whose reading direction was reversed: its
/// anchor stays where the mirror put it. Aligned and Fit texts swap their
/// two points instead.
fn mirror_text_justification(t: &mut acadrust::Text) {
    use acadrust::entities::{TextHorizontalAlignment as H, TextVerticalAlignment as V};
    let anchor = t.alignment_point.unwrap_or(t.insertion_point);
    match t.horizontal_alignment {
        H::Aligned | H::Fit => {
            if let Some(second) = t.alignment_point {
                t.alignment_point = Some(t.insertion_point);
                t.insertion_point = second;
            }
        }
        H::Left => {
            let on_baseline = matches!(t.vertical_alignment, V::Baseline);
            let at = if on_baseline {
                t.insertion_point
            } else {
                anchor
            };
            t.horizontal_alignment = H::Right;
            t.alignment_point = Some(at);
            t.insertion_point = at;
        }
        H::Right => {
            t.horizontal_alignment = H::Left;
            if matches!(t.vertical_alignment, V::Baseline) {
                t.insertion_point = anchor;
                t.alignment_point = None;
            }
        }
        H::Center | H::Middle => {}
    }
}

fn mirrored_attachment(
    a: acadrust::entities::AttachmentPoint,
) -> acadrust::entities::AttachmentPoint {
    use acadrust::entities::AttachmentPoint as A;
    match a {
        A::TopLeft => A::TopRight,
        A::TopRight => A::TopLeft,
        A::MiddleLeft => A::MiddleRight,
        A::MiddleRight => A::MiddleLeft,
        A::BottomLeft => A::BottomRight,
        A::BottomRight => A::BottomLeft,
        other => other,
    }
}

/// A new single-line TEXT, left-justified on the baseline at `anchor`
/// (world), on `layer` with `style` (ADR 0022 D1).
pub(crate) fn new_text(
    content: &str,
    anchor: Point2,
    height: f64,
    rotation: f64,
    layer: &str,
    style: &str,
) -> EntityType {
    let mut t = acadrust::Text::with_value(content, Vector3::new(anchor.x(), anchor.y(), 0.0));
    t.height = height;
    t.rotation = rotation;
    t.style = style.to_owned();
    t.common.layer = layer.to_owned();
    EntityType::Text(t)
}

/// A new MTEXT at `anchor` (world), hanging from it as `attachment` says,
/// its paragraphs wrapping to `width` (0: no wrapping), on `layer` with
/// `style` (ADR 0022 D6). `content` is plain text: line breaks are
/// paragraphs.
#[allow(clippy::too_many_arguments)]
pub(crate) fn new_mtext(
    content: &str,
    anchor: Point2,
    height: f64,
    rotation: f64,
    width: f64,
    attachment: acadrust::entities::AttachmentPoint,
    layer: &str,
    style: &str,
) -> EntityType {
    let mut t = acadrust::MText::new();
    t.value = mtext_content(content);
    t.insertion_point = Vector3::new(anchor.x(), anchor.y(), 0.0);
    t.height = height;
    t.rotation = rotation;
    t.rectangle_width = width;
    t.attachment_point = attachment;
    t.style = style.to_owned();
    t.common.layer = layer.to_owned();
    EntityType::MText(Box::new(t))
}

/// The attachment point AutoCAD names `name` (`"TopLeft"`…).
pub(crate) fn attachment_named(name: &str) -> Option<acadrust::entities::AttachmentPoint> {
    use acadrust::entities::AttachmentPoint as A;
    [
        A::TopLeft,
        A::TopCenter,
        A::TopRight,
        A::MiddleLeft,
        A::MiddleCenter,
        A::MiddleRight,
        A::BottomLeft,
        A::BottomCenter,
        A::BottomRight,
    ]
    .into_iter()
    .find(|a| attachment_name(*a) == name)
}

/// Sets what is given of a text's content, height and rotation (world
/// radians); the caller has checked the values and that they apply.
pub(crate) fn edit_text(
    e: &mut EntityType,
    content: Option<&str>,
    height: Option<f64>,
    rotation: Option<f64>,
) {
    match e {
        EntityType::Text(t) => {
            if let Some(content) = content {
                t.value = content.to_owned();
            }
            if let Some(height) = height {
                t.height = height;
            }
            if let (Some(rotation), Some(normal)) =
                (rotation, plan_normal(t.normal.x, t.normal.y, t.normal.z))
            {
                t.rotation = normal.map_angle(rotation);
            }
        }
        EntityType::MText(t) => {
            if let Some(content) = content {
                t.value = mtext_content(content);
            }
            if let Some(height) = height {
                t.height = height;
            }
            if let Some(rotation) = rotation {
                t.rotation = rotation;
                t.dwg_x_direction = None;
            }
        }
        _ => {}
    }
}

/// The grip of a block, a table or a lightweight polyline drawn in plan (ADR
/// 0016 D7): `(true, insertion point)` for a block or a table, `(false, first vertex)` for
/// a polyline, in world coordinates.
pub(crate) fn whole_grip(e: &EntityType) -> Option<(bool, Point2)> {
    let world = |normal: &Vector3, x: f64, y: f64| {
        let (x, y, _) = plan_normal(normal.x, normal.y, normal.z)?.map_point(x, y, 0.0);
        point(x, y)
    };
    match e {
        EntityType::Insert(i) => {
            Some((true, world(&i.normal, i.insert_point.x, i.insert_point.y)?))
        }
        EntityType::LwPolyline(p) => {
            let first = p.vertices.first()?.location;
            Some((false, world(&p.normal, first.x, first.y)?))
        }
        EntityType::Table(t) => Some((
            true,
            world(&t.normal, t.insertion_point.x, t.insertion_point.y)?,
        )),
        EntityType::Text(_) | EntityType::MText(_) => Some((true, text_data(e)?.anchor())),
        _ => None,
    }
}

/// Applies a plan transformation to a block or a lightweight polyline as a
/// whole, through the codec: a block's attributes follow it, a polyline's
/// bulges flip under a mirror (the codec's mirror path does the same for
/// these two kinds). Elevations are kept. An ACIS body's placement takes
/// it, with the wires and silhouettes the drawing keeps for it (ADR 0024
/// step 5a).
pub(crate) fn transform_whole(e: &mut EntityType, t: Transform2) {
    // A spline in the plan: its points and tangents carried by our
    // geometry, each at its height; its knots and weights kept (ADR 0042).
    if let EntityType::Spline(sp) = e
        && crate::drawing::spline_in_plan(sp)
    {
        let carry = |v: &mut Vector3| {
            if let Ok(q) = Point2::new(v.x, v.y) {
                let q = t.apply_point(q);
                (v.x, v.y) = (q.x(), q.y());
            }
        };
        sp.control_points.iter_mut().for_each(carry);
        sp.fit_points.iter_mut().for_each(carry);
        for tangent in [&mut sp.begin_tangent, &mut sp.end_tangent] {
            if let Ok(d) = arq_geometry::Vector2::new(tangent.x, tangent.y) {
                let d = t.apply_vector(d);
                (tangent.x, tangent.y) = (d.x(), d.y());
            }
        }
        return;
    }
    let reading = text_data(e).map(|text| text.rotation());
    // A block array's spacing is not the codec's to carry (below).
    let array = match e {
        EntityType::Insert(i) if i.column_count > 1 || i.row_count > 1 => Some(i.clone()),
        _ => None,
    };
    let [[a, b, tx], [c, d, ty]] = t.affine();
    // A solid scales in height too, as AutoCAD's SCALE does, about the
    // base point on the XY plane.
    let height = if crate::acis::is_body(e) {
        t.scale_factor()
    } else {
        1.0
    };
    let codec = Transform::from_matrix(Matrix4 {
        m: [
            [a, b, 0.0, tx],
            [c, d, 0.0, ty],
            [0.0, 0.0, height, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
    });
    if let EntityType::Hatch(hatch) = &mut *e {
        crate::hatch_shapes::keep_upright(hatch, &codec);
    }
    e.apply_transform(&codec);
    if let (Some(before), EntityType::Insert(after)) = (array, &mut *e) {
        carry_array_spacing(&before, after, &codec);
    }
    crate::acis::tidy_placement(e);
    if let Some(before) = reading {
        // The codec turns a TEXT's stored angle as a world angle, wrong in a
        // mirrored OCS, and reflects texts: we set the reading direction.
        if t.is_reflection() {
            keep_text_readable(e, t, before);
        } else {
            let [[a, b, _], [c, d, _]] = t.affine();
            let world =
                (c * before.cos() + d * before.sin()).atan2(a * before.cos() + b * before.sin());
            edit_text(e, None, None, Some(world));
        }
    }
}

/// A block array's (MINSERT's) spacings after `t` took it from `before` to
/// `after`. The codec moves, turns and scales the reference but not the
/// distances between its rows and columns, which are in the reference's
/// own axes, not scaled by it. Each step between copies is taken where `t`
/// takes it, and measured along the transformed reference's axes: so the
/// copies land where `t` takes them, under a scale, a mirror and a plane
/// facing down alike.
fn carry_array_spacing(
    before: &acadrust::entities::Insert,
    after: &mut acadrust::entities::Insert,
    t: &Transform,
) {
    // The world steps to the next column and the next row, by a reference
    // with these spacings.
    let steps = |ins: &acadrust::entities::Insert, column: f64, row: f64| {
        let mut probe = ins.clone();
        (probe.column_count, probe.row_count) = (2, 2);
        (probe.column_spacing, probe.row_spacing) = (column, row);
        let at = crate::drawing::insert_copies(&probe, Vector3::ZERO)
            .iter()
            .map(|copy| copy.apply(Vector3::ZERO))
            .collect::<Vec<_>>();
        (at[0], at[1], at[2])
    };
    let (origin, next_column, next_row) = steps(before, before.column_spacing, before.row_spacing);
    let (o, c, r) = (t.apply(origin), t.apply(next_column), t.apply(next_row));
    let (wanted_column, wanted_row) = (c - o, r - o);
    let (o, c, r) = steps(after, 1.0, 1.0);
    let along = |wanted: Vector3, unit: Vector3| wanted.dot(&unit) / unit.dot(&unit);
    after.column_spacing = along(wanted_column, c - o);
    after.row_spacing = along(wanted_row, r - o);
}

/// Plan bounds of an entity: from our geometry when it has plan geometry,
/// else the codec's box.
pub(crate) fn bounds_of(e: &EntityType) -> Option<Bounds2> {
    bounds_with(e, plan_of(e))
}

fn bounds_with(e: &EntityType, plan: Option<PlanGeometry>) -> Option<Bounds2> {
    match plan {
        Some(p) => Some(plan_bounds(&p)),
        // A text's box is where its letters are drawn (text_layout.rs).
        None => text_layout(e).map(|l| l.bounds).or_else(|| codec_bounds(e)),
    }
}

/// The box of plan geometry as the entity's: exact, an ellipse's too (ADR
/// 0041); a spline's its control points', which holds the curve and costs
/// nothing; its drawn shape's box is exact (ADR 0042 D4, maintainer,
/// 2026-11-22: reading and saving stay as fast).
pub(crate) fn plan_bounds(plan: &PlanGeometry) -> Bounds2 {
    match plan.geometry() {
        Geometry2::Spline(s) => {
            Bounds2::from_points(s.points().iter().copied()).expect("a spline has points")
        }
        g => g.bounds(),
    }
}

/// A TEXT, MTEXT or attribute drawn in plan, laid out in strokes.
pub(crate) fn text_layout(e: &EntityType) -> Option<Layout> {
    layout(&text_frame(e)?)
}

/// How far around its letters a text is left clear by a hatch, for its
/// height.
const TEXT_MARGIN: f64 = 0.25;

/// The corners of the box around the letters of a text drawn in plan,
/// turned as it is and with a little room around them.
pub(crate) fn text_box(e: &EntityType) -> Option<[Point2; 4]> {
    let frame = text_frame(e)?;
    let room = TEXT_MARGIN * frame.height;
    let (sin, cos) = frame.normal.map_angle(frame.rotation).sin_cos();
    let strokes = layout(&frame)?.strokes;
    let turned = strokes
        .iter()
        .flat_map(|&(a, b)| [a, b])
        .map(|p| Point2::new(p.x() * cos + p.y() * sin, p.y() * cos - p.x() * sin));
    let own = Bounds2::from_points(turned.filter_map(Result::ok))?;
    let around = own.expanded(room).ok()?;
    let (a, b) = (around.min(), around.max());
    let back = |x: f64, y: f64| Point2::new(x * cos - y * sin, x * sin + y * cos).ok();
    Some([
        back(a.x(), a.y())?,
        back(b.x(), a.y())?,
        back(b.x(), b.y())?,
        back(a.x(), b.y())?,
    ])
}

/// What laying a text out needs, read from the codec: TEXT, MTEXT,
/// attributes and attribute definitions (which show their tag), in plan.
fn text_frame(e: &EntityType) -> Option<TextFrame> {
    use acadrust::entities::{TextHorizontalAlignment as TH, TextVerticalAlignment as TV};
    let h_of = |h: TH| match h {
        TH::Left => HAlign::Left,
        TH::Center => HAlign::Center,
        TH::Right => HAlign::Right,
        TH::Aligned => HAlign::Aligned,
        TH::Middle => HAlign::Middle,
        TH::Fit => HAlign::Fit,
    };
    let v_of = |v: TV| match v {
        TV::Baseline => VAlign::Baseline,
        TV::Bottom => VAlign::Bottom,
        TV::Middle => VAlign::Middle,
        TV::Top => VAlign::Top,
    };
    let xy = |p: Vector3| (p.x, p.y);
    match e {
        EntityType::Text(t) => Some(TextFrame {
            lines: vec![t.value.clone()],
            indents: Vec::new(),
            first: xy(t.insertion_point),
            second: t.alignment_point.map(xy),
            height: t.height,
            rotation: t.rotation,
            width_factor: t.width_factor,
            oblique: t.oblique_angle,
            h: h_of(t.horizontal_alignment),
            v: v_of(t.vertical_alignment),
            backward: t.generation_flags & 2 != 0,
            upside_down: t.generation_flags & 4 != 0,
            normal: plan_normal(t.normal.x, t.normal.y, t.normal.z)?,
            wrap: None,
            bold: false,
            underline: false,
            strike: false,
            justified: false,
        }),
        EntityType::MText(t) => {
            use acadrust::entities::AttachmentPoint as A;
            let normal = plan_normal(t.normal.x, t.normal.y, t.normal.z)?;
            let (h, v) = match t.attachment_point {
                A::TopLeft => (HAlign::Left, VAlign::Top),
                A::TopCenter => (HAlign::Center, VAlign::Top),
                A::TopRight => (HAlign::Right, VAlign::Top),
                A::MiddleLeft => (HAlign::Left, VAlign::Middle),
                A::MiddleCenter => (HAlign::Center, VAlign::Middle),
                A::MiddleRight => (HAlign::Right, VAlign::Middle),
                A::BottomLeft => (HAlign::Left, VAlign::Bottom),
                A::BottomCenter => (HAlign::Center, VAlign::Bottom),
                A::BottomRight => (HAlign::Right, VAlign::Bottom),
            };
            // MTEXT keeps world coordinates and a world angle; back to the
            // OCS for the layout, which maps its result to the world.
            let (x, y, _) = normal.map_point(t.insertion_point.x, t.insertion_point.y, 0.0);
            let emphasis = emphasis_of(&t.value);
            let (lines, indents) = mtext_paragraphs(&t.value);
            Some(TextFrame {
                lines,
                indents,
                first: (x, y),
                second: None,
                height: t.height,
                rotation: normal.map_angle(t.rotation),
                width_factor: 1.0,
                oblique: if emphasis.italic { LEAN } else { 0.0 },
                h,
                v,
                backward: false,
                upside_down: false,
                normal,
                wrap: (t.rectangle_width > 0.0).then_some(t.rectangle_width),
                bold: emphasis.bold,
                underline: emphasis.underline,
                strike: emphasis.strike,
                justified: emphasis.justified,
            })
        }
        EntityType::AttributeEntity(a) => {
            if a.flags.invisible {
                return None;
            }
            attribute_frame(
                &a.value,
                a.insertion_point,
                a.alignment_point,
                a.height,
                a.rotation,
                a.width_factor,
                a.oblique_angle,
                a.text_generation_flags,
                a.horizontal_alignment as i16,
                a.vertical_alignment as i16,
                a.normal,
            )
        }
        EntityType::AttributeDefinition(a) => attribute_frame(
            &a.tag,
            a.insertion_point,
            a.alignment_point,
            a.height,
            a.rotation,
            a.width_factor,
            a.oblique_angle,
            a.text_generation_flags,
            a.horizontal_alignment as i16,
            a.vertical_alignment as i16,
            a.normal,
        ),
        _ => None,
    }
}

/// A visible attribute as the single-line TEXT it shows, where and as it is
/// drawn, with its layer and color (EXPLODE, ADR 0023 D1); `None` for an
/// invisible one.
pub(crate) fn attribute_as_text(e: &EntityType) -> Option<EntityType> {
    use acadrust::entities::attribute_definition::{
        HorizontalAlignment as AH, VerticalAlignment as AV,
    };
    use acadrust::entities::{TextHorizontalAlignment as TH, TextVerticalAlignment as TV};
    let h = |a: AH| match a {
        AH::Left => TH::Left,
        AH::Center => TH::Center,
        AH::Right => TH::Right,
        AH::Aligned => TH::Aligned,
        AH::Middle => TH::Middle,
        AH::Fit => TH::Fit,
    };
    let v = |a: AV| match a {
        AV::Baseline => TV::Baseline,
        AV::Bottom => TV::Bottom,
        AV::Middle => TV::Middle,
        AV::Top => TV::Top,
    };
    #[allow(clippy::type_complexity)]
    let (
        common,
        value,
        first,
        second,
        height,
        rotation,
        width,
        oblique,
        style,
        flags,
        ha,
        va,
        normal,
    ): (
        &acadrust::entities::EntityCommon,
        &str,
        Vector3,
        Vector3,
        f64,
        f64,
        f64,
        f64,
        &str,
        i16,
        AH,
        AV,
        Vector3,
    ) = match e {
        EntityType::AttributeEntity(a) if !a.flags.invisible => (
            &a.common,
            &a.value,
            a.insertion_point,
            a.alignment_point,
            a.height,
            a.rotation,
            a.width_factor,
            a.oblique_angle,
            &a.text_style,
            a.text_generation_flags,
            a.horizontal_alignment,
            a.vertical_alignment,
            a.normal,
        ),
        // A constant attribute shows its definition's value.
        EntityType::AttributeDefinition(d) if d.flags.constant && !d.flags.invisible => (
            &d.common,
            &d.default_value,
            d.insertion_point,
            d.alignment_point,
            d.height,
            d.rotation,
            d.width_factor,
            d.oblique_angle,
            &d.text_style,
            d.text_generation_flags,
            d.horizontal_alignment,
            d.vertical_alignment,
            d.normal,
        ),
        _ => return None,
    };
    let mut text = acadrust::Text::with_value(value, first);
    text.common = common.clone();
    text.height = height;
    text.rotation = rotation;
    text.width_factor = width;
    text.oblique_angle = oblique;
    text.style = style.to_owned();
    text.generation_flags = flags;
    text.horizontal_alignment = h(ha);
    text.vertical_alignment = v(va);
    text.normal = normal;
    let left = matches!(ha, AH::Left) && matches!(va, AV::Baseline);
    text.alignment_point = (!left).then_some(second);
    Some(EntityType::Text(text))
}

/// An attribute's frame: its DXF justification codes (72 and 74).
#[allow(clippy::too_many_arguments)]
fn attribute_frame(
    content: &str,
    first: Vector3,
    second: Vector3,
    height: f64,
    rotation: f64,
    width_factor: f64,
    oblique: f64,
    flags: i16,
    horizontal: i16,
    vertical: i16,
    normal: Vector3,
) -> Option<TextFrame> {
    let h = match horizontal {
        1 => HAlign::Center,
        2 => HAlign::Right,
        3 => HAlign::Aligned,
        4 => HAlign::Middle,
        5 => HAlign::Fit,
        _ => HAlign::Left,
    };
    let v = match vertical {
        1 => VAlign::Bottom,
        2 => VAlign::Middle,
        3 => VAlign::Top,
        _ => VAlign::Baseline,
    };
    let left = h == HAlign::Left && v == VAlign::Baseline;
    Some(TextFrame {
        lines: vec![content.to_owned()],
        indents: Vec::new(),
        first: (first.x, first.y),
        second: (!left).then_some((second.x, second.y)),
        height,
        rotation,
        width_factor,
        oblique,
        h,
        v,
        backward: flags & 2 != 0,
        upside_down: flags & 4 != 0,
        normal: plan_normal(normal.x, normal.y, normal.z)?,
        wrap: None,
        bold: false,
        underline: false,
        strike: false,
        justified: false,
    })
}

/// Editable plan geometry of LINE, CIRCLE and ARC drawn in plan.
pub(crate) fn plan_of(e: &EntityType) -> Option<PlanGeometry> {
    match e {
        EntityType::Line(l) => {
            let z = l.start.z;
            if (l.end.z - z).abs() > 1e-9 * (1.0 + z.abs()) {
                return None; // a sloped line is not in plan
            }
            let line = Line::new(point(l.start.x, l.start.y)?, point(l.end.x, l.end.y)?).ok()?;
            PlanGeometry::at_elevation(line.into(), z).ok()
        }
        EntityType::Circle(c) => {
            let n = plan_normal(c.normal.x, c.normal.y, c.normal.z)?;
            let (x, y, z) = n.map_point(c.center.x, c.center.y, c.center.z);
            let circle = Circle::new(point(x, y)?, c.radius).ok()?;
            PlanGeometry::at_elevation(circle.into(), z).ok()
        }
        EntityType::Arc(a) => {
            let n = plan_normal(a.normal.x, a.normal.y, a.normal.z)?;
            let (x, y, z) = n.map_point(a.center.x, a.center.y, a.center.z);
            let (start, end) = n.map_arc(a.start_angle, a.end_angle);
            let arc = Arc::new(point(x, y)?, a.radius, start, end).ok()?;
            PlanGeometry::at_elevation(arc.into(), z).ok()
        }
        // An ellipse lying in the plan, in the world's sense (ADR 0041 D4).
        EntityType::Ellipse(el) => {
            let ellipse = crate::drawing::plan_ellipse(el)?;
            PlanGeometry::at_elevation(ellipse.into(), el.center.z).ok()
        }
        // A spline lying in the plan (ADR 0043 D4).
        EntityType::Spline(sp) => {
            let spline = crate::drawing::plan_spline(sp)?;
            PlanGeometry::at_elevation(spline.into(), crate::drawing::spline_height(sp)).ok()
        }
        _ => None,
    }
}

fn point(x: f64, y: f64) -> Option<Point2> {
    Point2::new(x, y).ok()
}

/// Plan extent from the codec, for entities we cannot edit yet. An ACIS
/// body without a wireframe cache (as read from DXF) is boxed from its
/// vertices instead of the codec's empty box (`acis.rs`).
pub(crate) fn codec_bounds(e: &EntityType) -> Option<Bounds2> {
    let b = e.as_entity().bounding_box();
    let empty = [b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z]
        .iter()
        .all(|c| *c == 0.0);
    if empty
        && crate::acis::is_body(e)
        && let Some(bounds) = crate::acis::bounds(e)
    {
        return Some(bounds);
    }
    // An entity the codec does not know has no geometry of its own: its box
    // is nothing at the origin, which says nothing of where it is. Counted,
    // it would stretch a block reference's box, and the drawing's, to the
    // origin.
    if empty && matches!(e, EntityType::Unknown(_)) {
        return None;
    }
    let min = Point2::new(b.min.x, b.min.y).ok()?;
    let max = Point2::new(b.max.x, b.max.y).ok()?;
    (min.x() <= max.x() && min.y() <= max.y()).then(|| Bounds2::new(min, max))
}

/// Writes plan geometry into an existing codec entity of the same kind,
/// keeping everything else: handle, layer, color, thickness, the direction of
/// its normal, XDATA.
pub(crate) fn write_plan(e: &mut EntityType, plan: PlanGeometry) -> DocumentResult<()> {
    let id = e.as_entity().handle().value();
    let kind = e.as_entity().entity_type();
    let z = plan.elevation();
    match (e, plan.geometry()) {
        (EntityType::Line(l), Geometry2::Line(g)) => {
            l.start = Vector3::new(g.start().x(), g.start().y(), z);
            l.end = Vector3::new(g.end().x(), g.end().y(), z);
        }
        (EntityType::Circle(c), Geometry2::Circle(g)) => {
            let n = editable_normal(id, kind, c.normal)?;
            let (x, y, oz) = n.map_point(g.center().x(), g.center().y(), z);
            c.center = Vector3::new(x, y, oz);
            c.radius = g.radius();
        }
        (EntityType::Arc(a), Geometry2::Arc(g)) => {
            let n = editable_normal(id, kind, a.normal)?;
            let (x, y, oz) = n.map_point(g.center().x(), g.center().y(), z);
            let (start, end) = n.map_arc(g.start_angle(), g.end_angle());
            a.center = Vector3::new(x, y, oz);
            a.radius = g.radius();
            a.start_angle = start;
            a.end_angle = end;
        }
        (EntityType::Ellipse(el), Geometry2::Ellipse(g)) => {
            editable_normal(id, kind, el.normal)?;
            crate::drawing::write_plan_ellipse(el, g);
            el.center.z = z;
        }
        // By its vertices (ADR 0043 D4).
        (EntityType::Spline(sp), Geometry2::Spline(g)) => {
            crate::drawing::write_plan_spline(sp, &g, z);
        }
        (
            EntityType::Line(_)
            | EntityType::Circle(_)
            | EntityType::Arc(_)
            | EntityType::Ellipse(_)
            | EntityType::Spline(_),
            _,
        ) => {
            return Err(DocumentError::KindMismatch { id, kind });
        }
        _ => return Err(DocumentError::NotEditable { id, kind }),
    }
    Ok(())
}

fn editable_normal(id: EntityId, kind: &'static str, n: Vector3) -> DocumentResult<PlanNormal> {
    plan_normal(n.x, n.y, n.z).ok_or(DocumentError::NotEditable { id, kind })
}

/// A new codec entity for plan geometry: normal `(0, 0, 1)`, no thickness,
/// on `layer`. The document assigns its handle.
pub(crate) fn new_entity(plan: PlanGeometry, layer: &str) -> EntityType {
    let z = plan.elevation();
    let mut e = match plan.geometry() {
        Geometry2::Line(g) => EntityType::Line(acadrust::Line::from_coords(
            g.start().x(),
            g.start().y(),
            z,
            g.end().x(),
            g.end().y(),
            z,
        )),
        Geometry2::Circle(g) => {
            let mut c = acadrust::Circle::new();
            c.center = Vector3::new(g.center().x(), g.center().y(), z);
            c.radius = g.radius();
            EntityType::Circle(c)
        }
        Geometry2::Arc(g) => {
            let mut a = acadrust::Arc::new();
            a.center = Vector3::new(g.center().x(), g.center().y(), z);
            a.radius = g.radius();
            a.start_angle = g.start_angle();
            a.end_angle = g.end_angle();
            EntityType::Arc(a)
        }
        Geometry2::Ellipse(g) => {
            let mut el = acadrust::entities::Ellipse::new();
            el.normal = Vector3::new(0.0, 0.0, 1.0);
            el.center = Vector3::new(0.0, 0.0, z);
            crate::drawing::write_plan_ellipse(&mut el, g);
            EntityType::Ellipse(el)
        }
        Geometry2::Spline(g) => {
            let mut sp =
                crate::entities::new_spline(&g, z).expect("a plan geometry's elevation is finite");
            // By its vertices; DWG's closed bit as AutoCAD sets it.
            sp.dwg_flags1 = if g.is_closed() { 4 } else { 0 };
            EntityType::Spline(sp)
        }
    };
    e.common_mut().layer = layer.to_owned();
    e
}

pub(crate) fn handle(id: EntityId) -> Handle {
    Handle::new(id)
}

pub(crate) fn color_from_codec(c: acadrust::Color) -> Color {
    match c {
        acadrust::Color::ByLayer => Color::ByLayer,
        acadrust::Color::ByBlock => Color::ByBlock,
        acadrust::Color::Index(i) => Color::Index(i),
        acadrust::Color::Rgb { r, g, b } => Color::Rgb { r, g, b },
        acadrust::Color::None => Color::None,
    }
}

pub(crate) fn color_to_codec(c: Color) -> acadrust::Color {
    match c {
        Color::ByLayer => acadrust::Color::ByLayer,
        Color::ByBlock => acadrust::Color::ByBlock,
        Color::Index(i) => acadrust::Color::Index(i),
        Color::Rgb { r, g, b } => acadrust::Color::Rgb { r, g, b },
        Color::None => acadrust::Color::None,
    }
}

#[cfg(test)]
mod details_tests {
    use acadrust::EntityType;
    use acadrust::entities::{Insert, LwPolyline};
    use acadrust::types::{LineWeight, Vector3};

    use super::{details, lineweight_text};

    #[test]
    fn block_reference_details_are_read_only_values() {
        let insert = Insert::new("DOOR", Vector3::new(1.0, 2.0, 0.0))
            .with_scale(2.0, 3.0, 1.0)
            .with_rotation(std::f64::consts::FRAC_PI_2);
        let details = details(&EntityType::Insert(insert));

        assert!(details.contains(&("Block name".to_owned(), "DOOR".to_owned())));
        assert!(details.contains(&(
            "Insertion point".to_owned(),
            "1.000000, 2.000000, 0.000000".to_owned()
        )));
        assert!(details.contains(&(
            "Scale".to_owned(),
            "2.000000, 3.000000, 1.000000".to_owned()
        )));
        assert!(details.contains(&("Rotation".to_owned(), "90.000000".to_owned())));
    }

    #[test]
    fn lightweight_polyline_details_include_shape_data() {
        let mut polyline = LwPolyline::new();
        polyline.close();
        polyline.elevation = 2.5;
        polyline.constant_width = 0.25;
        let details = details(&EntityType::LwPolyline(polyline));

        assert!(details.contains(&("Vertices".to_owned(), "0".to_owned())));
        assert!(details.contains(&("Closed".to_owned(), "true".to_owned())));
        assert!(details.contains(&("Elevation".to_owned(), "2.500000".to_owned())));
        assert!(details.contains(&("Constant width".to_owned(), "0.250000".to_owned())));
    }

    #[test]
    fn lineweight_values_are_displayed_in_millimeters() {
        assert_eq!(lineweight_text(LineWeight::ByLayer), "ByLayer");
        assert_eq!(lineweight_text(LineWeight::Value(25)), "0.25 mm");
    }
}
