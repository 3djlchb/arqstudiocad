//! MATCHPROP, as AutoCAD's: one entity's properties given to others
//! (milestone 02.14, `docs/design/matchprop-command.md`). The basic
//! properties every entity has (color, layer, linetype, linetype scale,
//! lineweight, transparency) and its thickness; a polyline's width and
//! linetype generation; a text's style, height, width factor and oblique
//! angle; the plot style, material and shadow display; a hatch's pattern;
//! a table's and a multileader's style (maintainer, 2026-12-02); a
//! dimension's style and its overrides (ADR 0059 D5), the dimension drawn
//! again from them.

use acadrust::EntityType;
use acadrust::entities::LwPolyline;

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::hatch_made::OWN_DATA;
use crate::hatch_shapes::BACKGROUND;
use crate::translate::handle;

/// Which properties MATCHPROP gives (AutoCAD's Property Settings).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MatchSettings {
    /// The color, a color book's included.
    pub color: bool,
    /// The layer.
    pub layer: bool,
    /// The linetype.
    pub linetype: bool,
    /// The linetype scale.
    pub linetype_scale: bool,
    /// The lineweight.
    pub lineweight: bool,
    /// The transparency.
    pub transparency: bool,
    /// The thickness, between entities that have one (lines, arcs,
    /// circles, polylines, texts).
    pub thickness: bool,
    /// Between polylines, the width (only a uniform one, as AutoCAD) and
    /// the linetype generation.
    pub polyline: bool,
    /// Between texts (TEXT, MTEXT, attribute definitions and attributes),
    /// the text style and height, and, where both have them, the width
    /// factor and oblique angle; never the justification or the rotation.
    pub text: bool,
    /// The plot style, in a drawing that names its plot styles.
    pub plot_style: bool,
    /// The material a 3D object is rendered with.
    pub material: bool,
    /// Whether an object casts and receives shadows.
    pub shadow: bool,
    /// Between hatches, everything but the origin, as AutoCAD: the
    /// pattern and its kind, angle, scale and double lines, a solid fill
    /// or a gradient.
    pub hatch: bool,
    /// Between tables, the table style.
    pub table: bool,
    /// Between multileaders, the multileader style.
    pub multileader: bool,
    /// Between dimensions, the dimension style and its overrides.
    pub dimension: bool,
}

impl MatchSettings {
    /// No property.
    pub const NONE: Self = Self {
        color: false,
        layer: false,
        linetype: false,
        linetype_scale: false,
        lineweight: false,
        transparency: false,
        thickness: false,
        polyline: false,
        text: false,
        plot_style: false,
        material: false,
        shadow: false,
        hatch: false,
        table: false,
        multileader: false,
        dimension: false,
    };

    /// Every property, as AutoCAD starts.
    pub const ALL: Self = Self {
        color: true,
        layer: true,
        linetype: true,
        linetype_scale: true,
        lineweight: true,
        transparency: true,
        thickness: true,
        polyline: true,
        text: true,
        plot_style: true,
        material: true,
        shadow: true,
        hatch: true,
        table: true,
        multileader: true,
        dimension: true,
    };
}

impl Default for MatchSettings {
    fn default() -> Self {
        Self::ALL
    }
}

/// Sets `*field` to `value`; true when that changed it.
fn put<T: PartialEq>(field: &mut T, value: T) -> bool {
    if *field == value {
        return false;
    }
    *field = value;
    true
}

/// The thickness of the entities that have one.
fn thickness(e: &EntityType) -> Option<f64> {
    match e {
        EntityType::Line(x) => Some(x.thickness),
        EntityType::Arc(x) => Some(x.thickness),
        EntityType::Circle(x) => Some(x.thickness),
        EntityType::LwPolyline(x) => Some(x.thickness),
        EntityType::Text(x) => Some(x.thickness),
        _ => None,
    }
}

fn thickness_mut(e: &mut EntityType) -> Option<&mut f64> {
    match e {
        EntityType::Line(x) => Some(&mut x.thickness),
        EntityType::Arc(x) => Some(&mut x.thickness),
        EntityType::Circle(x) => Some(&mut x.thickness),
        EntityType::LwPolyline(x) => Some(&mut x.thickness),
        EntityType::Text(x) => Some(&mut x.thickness),
        _ => None,
    }
}

/// A polyline's width when every segment has the same one, a constant
/// width or the same at every vertex; None when it varies.
fn uniform_width(p: &LwPolyline) -> Option<f64> {
    if p.constant_width > 0.0 {
        return Some(p.constant_width);
    }
    let segments = if p.is_closed {
        p.vertices.len()
    } else {
        p.vertices.len().saturating_sub(1)
    };
    let first = p.vertices.first().map_or(0.0, |v| v.start_width);
    p.vertices[..segments]
        .iter()
        .all(|v| v.start_width == first && v.end_width == first)
        .then_some(first)
}

/// How a text's characters look: its style and height, and its width
/// factor and oblique angle where it has them (an MTEXT does not).
struct TextLook {
    style: String,
    height: f64,
    width_factor: Option<f64>,
    oblique_angle: Option<f64>,
}

fn text_look(e: &EntityType) -> Option<TextLook> {
    let (style, height, width_factor, oblique_angle) = match e {
        EntityType::Text(t) => (
            &t.style,
            t.height,
            Some(t.width_factor),
            Some(t.oblique_angle),
        ),
        EntityType::MText(t) => (&t.style, t.height, None, None),
        EntityType::AttributeDefinition(t) => (
            &t.text_style,
            t.height,
            Some(t.width_factor),
            Some(t.oblique_angle),
        ),
        EntityType::AttributeEntity(t) => (
            &t.text_style,
            t.height,
            Some(t.width_factor),
            Some(t.oblique_angle),
        ),
        _ => return None,
    };
    Some(TextLook {
        style: style.clone(),
        height,
        width_factor,
        oblique_angle,
    })
}

/// Gives `to` the look `look`; true when that changed it.
fn give_look(to: &mut EntityType, look: &TextLook) -> bool {
    let (style, height, width_factor, oblique_angle) = match to {
        EntityType::Text(t) => (
            &mut t.style,
            &mut t.height,
            Some(&mut t.width_factor),
            Some(&mut t.oblique_angle),
        ),
        EntityType::MText(t) => (&mut t.style, &mut t.height, None, None),
        EntityType::AttributeDefinition(t) => (
            &mut t.text_style,
            &mut t.height,
            Some(&mut t.width_factor),
            Some(&mut t.oblique_angle),
        ),
        EntityType::AttributeEntity(t) => (
            &mut t.text_style,
            &mut t.height,
            Some(&mut t.width_factor),
            Some(&mut t.oblique_angle),
        ),
        _ => return false,
    };
    let mut changed = put(style, look.style.clone());
    changed |= put(height, look.height);
    if let (Some(field), Some(value)) = (width_factor, look.width_factor) {
        changed |= put(field, value);
    }
    if let (Some(field), Some(value)) = (oblique_angle, look.oblique_angle) {
        changed |= put(field, value);
    }
    changed
}

/// Where a hatch's pattern starts: its first line's base point, at which
/// AutoCAD's patterns begin their first line (0,0 in their definition),
/// so the hatch's origin.
fn pattern_origin(hatch: &acadrust::entities::Hatch) -> Option<acadrust::types::Vector2> {
    hatch.pattern.lines.first().map(|line| line.base_point)
}

/// Gives hatch `to` the look of hatch `from`, all but its origin, as
/// AutoCAD: the pattern's lines moved to start where `to`'s did. True when
/// that changed it.
fn give_hatch(from: &acadrust::entities::Hatch, to: &mut acadrust::entities::Hatch) -> bool {
    let mut pattern = from.pattern.clone();
    if let (Some(source), Some(target)) = (pattern_origin(from), pattern_origin(to)) {
        let shift = target - source;
        for line in &mut pattern.lines {
            line.base_point = line.base_point + shift;
        }
    }
    let mut changed = put(&mut to.pattern, pattern);
    changed |= put(&mut to.pattern_type, from.pattern_type);
    changed |= put(&mut to.pattern_angle, from.pattern_angle);
    changed |= put(&mut to.pattern_scale, from.pattern_scale);
    changed |= put(&mut to.is_double, from.is_double);
    changed |= put(&mut to.is_solid, from.is_solid);
    changed |= put(&mut to.gradient_color, from.gradient_color.clone());
    // The color behind the pattern, kept beside it,
    // and its own transparency.
    for app in [BACKGROUND, OWN_DATA] {
        let behind = |hatch: &acadrust::entities::Hatch| {
            let kept = hatch.common.extended_data.get_record(app);
            kept.map(|record| record.values.clone())
        };
        if behind(from) != behind(to) {
            match from.common.extended_data.get_record(app) {
                Some(record) => to.common.extended_data.upsert_record(record.clone()),
                None => drop(to.common.extended_data.remove_record(app)),
            }
            changed = true;
        }
    }
    changed
}

impl Document {
    /// Gives entity `target` the properties of entity `source` that
    /// `settings` names (MATCHPROP): those of every entity, the thickness
    /// when both have one, and, between two lightweight polylines, the
    /// width when the source's is uniform (a varying one is not given, as
    /// in AutoCAD) and the linetype generation, and between texts their
    /// look (`MatchSettings::text`). Returns whether anything
    /// changed; a target that already matches is left untouched.
    pub fn match_properties(
        &mut self,
        source: EntityId,
        target: EntityId,
        settings: MatchSettings,
    ) -> DocumentResult<bool> {
        let from = self
            .cad()
            .get_entity(handle(source))
            .ok_or(DocumentError::EntityNotFound(source))?
            .clone();
        let common = from.common().clone();
        // Worked on a copy: the entity is written only when something
        // changed, as reaching it to write records a change.
        let mut copy = self
            .cad()
            .get_entity(handle(target))
            .ok_or(DocumentError::EntityNotFound(target))?
            .clone();
        let table_layer = matches!(copy, EntityType::Table(_)).then(|| copy.common().layer.clone());
        let to = &mut copy;
        let mut changed = false;
        {
            let c = to.common_mut();
            if settings.color {
                changed |= put(&mut c.color, common.color);
                changed |= put(&mut c.color_name, common.color_name.clone());
                changed |= put(&mut c.color_book_handle, common.color_book_handle);
            }
            if settings.layer {
                changed |= put(&mut c.layer, common.layer.clone());
                changed |= put(&mut c.layer_handle, common.layer_handle);
            }
            if settings.linetype {
                changed |= put(&mut c.linetype, common.linetype.clone());
                changed |= put(&mut c.linetype_handle, common.linetype_handle);
            }
            if settings.linetype_scale {
                changed |= put(&mut c.linetype_scale, common.linetype_scale);
            }
            if settings.lineweight {
                changed |= put(&mut c.line_weight, common.line_weight);
            }
            if settings.transparency {
                changed |= put(&mut c.transparency, common.transparency);
            }
            if settings.plot_style {
                changed |= put(&mut c.plotstyle_flags, common.plotstyle_flags);
                changed |= put(&mut c.plotstyle_handle, common.plotstyle_handle);
            }
            if settings.material {
                changed |= put(&mut c.material_flags, common.material_flags);
                changed |= put(&mut c.material_handle, common.material_handle);
            }
            if settings.shadow {
                changed |= put(&mut c.shadow_flags, common.shadow_flags);
            }
        }
        if settings.thickness
            && let (Some(value), Some(field)) = (thickness(&from), thickness_mut(to))
        {
            changed |= put(field, value);
        }
        if settings.polyline
            && let (EntityType::LwPolyline(from), EntityType::LwPolyline(to)) = (&from, &mut *to)
        {
            changed |= put(&mut to.plinegen, from.plinegen);
            if let Some(width) = uniform_width(from) {
                changed |= put(&mut to.constant_width, width);
                for vertex in &mut to.vertices {
                    changed |= put(&mut vertex.start_width, 0.0);
                    changed |= put(&mut vertex.end_width, 0.0);
                }
            }
        }
        if settings.text
            && let Some(look) = text_look(&from)
        {
            changed |= give_look(to, &look);
        }
        if settings.hatch
            && let (EntityType::Hatch(from), EntityType::Hatch(to)) = (&from, &mut *to)
        {
            changed |= give_hatch(from, to);
        }
        if settings.table
            && let (EntityType::Table(from), EntityType::Table(to)) = (&from, &mut *to)
        {
            changed |= put(&mut to.table_style_handle, from.table_style_handle);
        }
        if settings.multileader
            && let (EntityType::MultiLeader(from), EntityType::MultiLeader(to)) = (&from, &mut *to)
        {
            changed |= put(&mut to.style_handle, from.style_handle);
        }
        if changed {
            // The copy still holds the bytes the target was read from, which
            // the DWG writer would write again as they were: what it was
            // given would be lost. Changed, it is written from its fields.
            copy.common_mut().raw_record = None;
            let entity = self
                .cad_mut()
                .get_entity_mut(handle(target))
                .expect("read above");
            *entity = copy;
            self.sync_entity(target);
            if let Some(before) = table_layer {
                self.relayer_table(target, &before)?;
            }
        }
        let matched = settings.dimension && self.match_dimension(source, target)?;
        if changed && !matched {
            // Its block's parts are on its layer.
            self.refresh_dimension(target)?;
        }
        Ok(changed || matched)
    }
}

#[cfg(test)]
#[path = "matching_tests.rs"]
mod tests;
