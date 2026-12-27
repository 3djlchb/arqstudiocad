//! A dimension's properties, read and changed (ADR 0059 D5, delivery 3c):
//! what the Properties palette shows and MATCHPROP gives.
//!
//! The style is one the drawing has; the user text replaces the
//! measurement (`<>` standing for it); the overrides are kept as AutoCAD
//! keeps them, in the dimension's `ACAD` extended data after `DSTYLE`, as
//! pairs of a DIMxxx variable's group code and its value. An arrow other
//! than closed filled is a block, which the drawing gets, as AutoCAD gives
//! it, the first time a dimension uses it. Each change makes the
//! dimension's block again; a dimension the generator does not make is
//! not changed.

use acadrust::xdata::{ExtendedData, ExtendedDataRecord, XDataValue};
use acadrust::{EntityType, Handle};
use arq_geometry::Point2;

use crate::dimension_arrows::{color_at, plain_arrow};
use crate::dimension_block::{arrow_block, arrow_tail};
use crate::dimension_style::{DimensionStyle, overrides};
use crate::document::Document;
use crate::entity::{Color, EntityId};
use crate::error::{DocumentError, DocumentResult};

/// AutoCAD's arrows the generator draws, as a style names them: `""` is
/// closed filled, which needs no block.
pub const DIMENSION_ARROWS: [&str; 7] = [
    "",
    "_CLOSED",
    "_OPEN",
    "_ARCHTICK",
    "_OBLIQUE",
    "_DOT",
    "_NONE",
];

/// The block AutoCAD makes for arrow `name`, by its own spelling.
pub(crate) fn arrow_block_name(name: &str) -> Option<&'static str> {
    Some(match name.to_ascii_uppercase().as_str() {
        "_CLOSED" => "_Closed",
        "_OPEN" => "_Open",
        "_ARCHTICK" => "_ArchTick",
        "_OBLIQUE" => "_Oblique",
        "_DOT" => "_Dot",
        "_NONE" => "_None",
        _ => return None,
    })
}

/// An arrow's name as [`DIMENSION_ARROWS`] spells it, when it is one of
/// them; any other block's name as it is.
pub(crate) fn arrow_name(name: &str) -> String {
    DIMENSION_ARROWS
        .iter()
        .find(|a| a.eq_ignore_ascii_case(name))
        .map_or_else(|| name.to_owned(), |a| (*a).to_owned())
}

/// A dimension's properties, its style's values with its overrides.
#[derive(Clone, Debug, PartialEq)]
pub struct DimensionProperties {
    /// The dimension style's name.
    pub style: String,
    /// The text instead of the measurement, if any.
    pub text: Option<String>,
    /// Where its text's middle is.
    pub text_position: Point2,
    /// What it measures, in drawing units, before DIMLFAC; an angle in
    /// radians.
    pub measurement: f64,
    /// Whether the program makes it again, so that it can be changed.
    pub editable: bool,
    /// DIMSCALE.
    pub scale: f64,
    /// DIMTXT.
    pub text_height: f64,
    /// DIMASZ.
    pub arrow_size: f64,
    /// DIMDEC.
    pub decimals: i16,
    /// DIMTAD.
    pub text_above: i16,
    /// DIMTMOVE.
    pub text_movement: i16,
    /// The first and second arrows (DIMBLK1, DIMBLK2), as
    /// [`DIMENSION_ARROWS`] names them, or another block's name.
    pub arrows: [String; 2],
    /// Whether the first and second extension lines are drawn (DIMSE1,
    /// DIMSE2 off).
    pub extension_lines: [bool; 2],
    /// Whether it follows the objects it measures (ADR 0059 D4).
    pub associative: bool,
    /// A radius or diameter (delivery 5c): its Lines & Arrows are its
    /// center mark and line inside, not extension lines and two arrows.
    pub radial: bool,
    /// DIMCEN: the center mark's size; negative with center lines, zero
    /// for none.
    pub center_mark: f64,
    /// DIMTOFL: a line inside when the text is outside.
    pub line_inside: bool,
    /// An angular dimension (delivery 6c): it measures an angle, written
    /// by DIMAUNIT with DIMADEC's decimals.
    pub angular: bool,
    /// DIMAUNIT: 0 decimal degrees, 1 degrees, minutes and seconds, 2
    /// grads, 3 radians.
    pub angle_format: i16,
    /// DIMADEC as an angle is written: DIMDEC's when −1.
    pub angle_decimals: i16,
}

/// One property of a dimension to change.
#[derive(Clone, Debug, PartialEq)]
pub enum DimensionProperty {
    /// Its dimension style, one the drawing has.
    Style(String),
    /// The text instead of the measurement; `None` shows the measurement.
    Text(Option<String>),
    /// DIMSCALE, greater than 0.
    Scale(f64),
    /// DIMTXT, greater than 0.
    TextHeight(f64),
    /// DIMASZ, 0 or more.
    ArrowSize(f64),
    /// DIMDEC, 0 to 8.
    Decimals(i16),
    /// DIMTAD, 0 to 4.
    TextAbove(i16),
    /// DIMTMOVE, 0 to 2.
    TextMovement(i16),
    /// The first (0) or second (1) arrow, one of [`DIMENSION_ARROWS`].
    Arrow(usize, String),
    /// Whether the first (0) or second (1) extension line is drawn.
    ExtensionLine(usize, bool),
    /// DIMCEN, any size: negative with center lines, zero for none.
    CenterMark(f64),
    /// DIMTOFL.
    LineInside(bool),
    /// DIMAUNIT, 0 to 3.
    AngleFormat(i16),
    /// DIMADEC, 0 to 8.
    AngleDecimals(i16),
}

/// Sets override `code` to `value` in `data`'s `DSTYLE` group, made if it
/// has none.
pub(crate) fn set_override(data: &mut ExtendedData, code: i16, value: XDataValue) {
    let mut record = data
        .get_record("ACAD")
        .cloned()
        .unwrap_or_else(|| ExtendedDataRecord::new("ACAD"));
    let values = &mut record.values;
    let keyword =
        |v: &XDataValue| matches!(v, XDataValue::String(s) if s.eq_ignore_ascii_case("DSTYLE"));
    let open = match values.iter().position(keyword) {
        Some(at) => {
            if !matches!(values.get(at + 1), Some(XDataValue::ControlString(s)) if s == "{") {
                values.insert(at + 1, XDataValue::ControlString("{".to_owned()));
            }
            at + 1
        }
        None => {
            values.push(XDataValue::String("DSTYLE".to_owned()));
            values.push(XDataValue::ControlString("{".to_owned()));
            values.push(XDataValue::ControlString("}".to_owned()));
            values.len() - 2
        }
    };
    let end = values[open + 1..]
        .iter()
        .position(|v| matches!(v, XDataValue::ControlString(s) if s == "}"))
        .map_or_else(
            || {
                values.push(XDataValue::ControlString("}".to_owned()));
                values.len() - 1
            },
            |at| open + 1 + at,
        );
    let mut at = open + 1;
    while at + 1 < end {
        if values[at] == XDataValue::Integer16(code) {
            values[at + 1] = value;
            data.upsert_record(record);
            return;
        }
        at += 2;
    }
    values.insert(end, value);
    values.insert(end, XDataValue::Integer16(code));
    data.upsert_record(record);
}

/// `to`'s `DSTYLE` group made `from`'s: the same overrides, or none.
pub(crate) fn copy_overrides(from: &ExtendedData, to: &mut ExtendedData) {
    let given = overrides(from).to_vec();
    let mut record = to
        .get_record("ACAD")
        .cloned()
        .unwrap_or_else(|| ExtendedDataRecord::new("ACAD"));
    // Its own group taken out, keyword and braces with it.
    let values = &mut record.values;
    if let Some(at) = values
        .iter()
        .position(|v| matches!(v, XDataValue::String(s) if s.eq_ignore_ascii_case("DSTYLE")))
    {
        let end = values[at..]
            .iter()
            .position(|v| matches!(v, XDataValue::ControlString(s) if s == "}"))
            .map_or(values.len(), |e| at + e + 1);
        values.drain(at..end);
    }
    if !given.is_empty() {
        values.push(XDataValue::String("DSTYLE".to_owned()));
        values.push(XDataValue::ControlString("{".to_owned()));
        values.extend(given);
        values.push(XDataValue::ControlString("}".to_owned()));
    }
    if values.is_empty() {
        to.remove_record("ACAD");
    } else {
        to.upsert_record(record);
    }
}

impl Document {
    /// The properties of dimension `id`, or `None` when it is not a
    /// dimension.
    pub fn dimension_properties(&self, id: EntityId) -> Option<DimensionProperties> {
        let Some(EntityType::Dimension(dim)) = self.cad().get_entity(Handle::new(id)) else {
            return None;
        };
        let base = dim.base();
        let style = DimensionStyle::resolve(
            self.cad(),
            &base.style_name,
            overrides(&base.common.extended_data),
        );
        let middle = base.text_middle_point;
        let measurement = if base.actual_measurement > 0.0 {
            base.actual_measurement
        } else {
            dim.stored_measurement()
        };
        Some(DimensionProperties {
            style: base.style_name.clone(),
            text: base.text_override().map(str::to_owned),
            text_position: Point2::new(middle.x, middle.y).ok()?,
            measurement,
            editable: self.dimension_grip_points(id).is_some(),
            scale: style.scale,
            text_height: style.text_height,
            arrow_size: style.arrow_size,
            decimals: style.decimals,
            text_above: style.text_above,
            text_movement: style.text_movement,
            arrows: [0, 1].map(|i| plain_arrow(self.cad(), &style.arrows[i])),
            extension_lines: [!style.suppress_ext[0], !style.suppress_ext[1]],
            associative: self.is_associative(id),
            radial: matches!(
                dim.as_ref(),
                acadrust::entities::Dimension::Radius(_)
                    | acadrust::entities::Dimension::Diameter(_)
            ),
            center_mark: style.center_mark,
            line_inside: style.line_inside,
            angular: matches!(
                dim.as_ref(),
                acadrust::entities::Dimension::Angular2Ln(_)
                    | acadrust::entities::Dimension::Angular3Pt(_)
            ),
            angle_format: style.angle_format,
            angle_decimals: if style.angle_decimals < 0 {
                style.decimals
            } else {
                style.angle_decimals
            },
        })
    }

    /// Changes `property` of dimension `id` and makes its block again;
    /// refused for a dimension the program does not make again, a style
    /// the drawing lacks or a value out of range, nothing changed.
    pub fn set_dimension_property(
        &mut self,
        id: EntityId,
        property: &DimensionProperty,
    ) -> DocumentResult<()> {
        if self.dimension_grip_points(id).is_none() {
            let kind = self
                .entity(id)
                .ok_or(DocumentError::EntityNotFound(id))?
                .kind();
            return Err(DocumentError::NotEditable { id, kind });
        }
        let refused = |what: &str| DocumentError::UnsupportedOperation(what.to_owned());
        let positive = |v: f64, what: &str| {
            if v.is_finite() && v > 0.0 {
                Ok(XDataValue::Real(v))
            } else {
                Err(refused(what))
            }
        };
        let within = |v: i16, top: i16, what: &str| {
            if (0..=top).contains(&v) {
                Ok(XDataValue::Integer16(v))
            } else {
                Err(refused(what))
            }
        };
        // Worked out before anything changes.
        let change: Vec<(i16, XDataValue)> = match property {
            DimensionProperty::Scale(v) => vec![(40, positive(*v, "the scale must be above 0")?)],
            DimensionProperty::TextHeight(v) => {
                vec![(140, positive(*v, "the text height must be above 0")?)]
            }
            DimensionProperty::ArrowSize(v) => {
                if !(v.is_finite() && *v >= 0.0) {
                    return Err(refused("the arrow size must be 0 or more"));
                }
                vec![(41, XDataValue::Real(*v))]
            }
            DimensionProperty::Decimals(v) => {
                vec![(271, within(*v, 8, "decimals go from 0 to 8")?)]
            }
            DimensionProperty::TextAbove(v) => {
                vec![(77, within(*v, 4, "the text position goes from 0 to 4")?)]
            }
            DimensionProperty::TextMovement(v) => {
                vec![(279, within(*v, 2, "the text movement goes from 0 to 2")?)]
            }
            DimensionProperty::ExtensionLine(i, shown) if *i < 2 => {
                vec![(75 + *i as i16, XDataValue::Integer16(i16::from(!shown)))]
            }
            DimensionProperty::Arrow(i, name) if *i < 2 => {
                if !DIMENSION_ARROWS
                    .iter()
                    .any(|a| a.eq_ignore_ascii_case(name))
                {
                    return Err(refused("not an arrow the program draws"));
                }
                // An arrow in a color of its own keeps it, whichever it is.
                let color = self.arrow_color(id, *i);
                self.check_arrow_color(name, color)?;
                let block = match self.colored_arrow_block(name, color)? {
                    Some((block, _)) => block,
                    None => self.arrow_block_handle(name)?,
                };
                vec![
                    (173, XDataValue::Integer16(1)),
                    (343 + *i as i16, XDataValue::Handle(block)),
                ]
            }
            DimensionProperty::CenterMark(v) => {
                if !v.is_finite() {
                    return Err(refused("the center mark must be a number"));
                }
                vec![(141, XDataValue::Real(*v))]
            }
            DimensionProperty::LineInside(on) => {
                vec![(172, XDataValue::Integer16(i16::from(*on)))]
            }
            DimensionProperty::AngleFormat(v) => {
                vec![(275, within(*v, 3, "the angle format goes from 0 to 3")?)]
            }
            DimensionProperty::AngleDecimals(v) => {
                vec![(179, within(*v, 8, "decimals go from 0 to 8")?)]
            }
            DimensionProperty::ExtensionLine(..) | DimensionProperty::Arrow(..) => {
                return Err(refused("a dimension has a first and a second end"));
            }
            DimensionProperty::Style(_) | DimensionProperty::Text(_) => Vec::new(),
        };
        let style = match property {
            DimensionProperty::Style(name) => Some(
                self.cad()
                    .dim_styles
                    .iter()
                    .find(|s| s.name.eq_ignore_ascii_case(name))
                    .map(|s| s.name.clone())
                    .ok_or_else(|| refused("the drawing has no dimension style of that name"))?,
            ),
            _ => None,
        };
        let mut entity = self
            .cad()
            .get_entity(Handle::new(id))
            .ok_or(DocumentError::EntityNotFound(id))?
            .clone();
        let EntityType::Dimension(dim) = &mut entity else {
            unreachable!("a dimension with grips");
        };
        let base = dim.base_mut();
        if let Some(style) = style {
            base.style_name = style;
        }
        if let DimensionProperty::Text(text) = property {
            base.set_text_override(text.clone());
        }
        for (code, value) in change {
            set_override(&mut base.common.extended_data, code, value);
        }
        self.put_dimension(id, entity)
    }

    /// Gives dimension `target` the style and overrides of dimension
    /// `source` (MATCHPROP); true when that changed it. Refused for a
    /// target the program does not make again.
    pub(crate) fn match_dimension(
        &mut self,
        source: EntityId,
        target: EntityId,
    ) -> DocumentResult<bool> {
        let (Some(EntityType::Dimension(from)), Some(EntityType::Dimension(to))) = (
            self.cad().get_entity(Handle::new(source)),
            self.cad().get_entity(Handle::new(target)),
        ) else {
            return Ok(false);
        };
        let (from, to) = (from.base(), to.base());
        if from.style_name == to.style_name
            && overrides(&from.common.extended_data) == overrides(&to.common.extended_data)
        {
            return Ok(false);
        }
        if self.dimension_grip_points(target).is_none() {
            return Ok(false);
        }
        let style = from.style_name.clone();
        let data = from.common.extended_data.clone();
        let mut entity = self
            .cad()
            .get_entity(Handle::new(target))
            .ok_or(DocumentError::EntityNotFound(target))?
            .clone();
        let EntityType::Dimension(dim) = &mut entity else {
            unreachable!("a dimension");
        };
        let base = dim.base_mut();
        base.style_name = style;
        copy_overrides(&data, &mut base.common.extended_data);
        self.put_dimension(target, entity)?;
        Ok(true)
    }

    /// Makes dimension `id`'s block again after a change of its own
    /// properties (its layer…), when the program makes it.
    pub(crate) fn refresh_dimension(&mut self, id: EntityId) -> DocumentResult<()> {
        if self.dimension_grip_points(id).is_some() {
            self.write_dimension_block(Handle::new(id))?;
            self.sync_entity(id);
        }
        Ok(())
    }

    /// The color of dimension `id`'s arrow `end` when it is its own.
    fn arrow_color(&self, id: EntityId, end: usize) -> Option<Color> {
        let EntityType::Dimension(dim) = self.cad().get_entity(Handle::new(id))? else {
            return None;
        };
        let base = dim.base();
        let style = DimensionStyle::resolve(
            self.cad(),
            &base.style_name,
            overrides(&base.common.extended_data),
        );
        color_at(self.cad(), &style.arrows, end)
    }

    /// The block of arrow `name`, made as AutoCAD makes it when the drawing
    /// has none; the null handle for closed filled.
    pub(crate) fn arrow_block_handle(&mut self, name: &str) -> DocumentResult<Handle> {
        let Some(block) = arrow_block_name(name) else {
            return Ok(Handle::NULL);
        };
        if let Some(record) = self.cad().block_records.get(block) {
            return Ok(record.handle);
        }
        let mut parts = arrow_block(self.cad(), name).unwrap_or_default();
        parts.extend(arrow_tail(name, false));
        let owner = self.add_block_record(block, acadrust::types::Vector3::new(0.0, 0.0, 0.0))?;
        for part in parts {
            self.add_copy(part, owner)?;
        }
        Ok(owner)
    }
}

#[cfg(test)]
#[path = "dimension_properties_tests.rs"]
mod tests;
