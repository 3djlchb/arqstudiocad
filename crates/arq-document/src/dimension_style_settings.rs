//! A dimension style's settings as the Modify and New Dimension Style
//! dialogs edit them (ADR 0059 delivery 8b): AutoCAD's Lines, Symbols and
//! Arrows, Text, Fit and Primary Units tabs, only what the generator
//! draws. Each field is one DIMxxx variable; the rest of the style is kept
//! as it is.
//!
//! Set with OK, as AutoCAD's: the style changes, the header too when it is
//! current, and every dimension that names it is made again, one undo
//! step. The dialog's preview draws the values before they are set.

use acadrust::tables::normalize_name;
use acadrust::{EntityType, Handle};
use arq_geometry::{Bounds2, Point2};

use crate::dimension_arrows::{arrows_and_color, own_color, takes_color};
use crate::dimension_block::generate_with;
use crate::dimension_properties::{DIMENSION_ARROWS, arrow_block_name};
use crate::dimension_style::DimensionStyle;
use crate::dimension_styles::external;
use crate::document::Document;
use crate::drawing::Shape;
use crate::entity::Color;
use crate::error::{DocumentError, DocumentResult};
use crate::translate::{color_from_codec, color_to_codec};

/// The linetype a style's lines take when it names none.
const BY_BLOCK: &str = "ByBlock";

/// What the Modify Dimension Style dialog sets, by AutoCAD's variable.
#[derive(Clone, Debug, PartialEq)]
pub struct DimensionStyleSettings {
    // Lines: the dimension lines.
    /// DIMCLRD.
    pub line_color: Color,
    /// DIMLTYPE's name: "ByBlock", "ByLayer" or a loaded linetype.
    pub line_linetype: String,
    /// DIMLWD: −2 ByBlock, −1 ByLayer, −3 default, else hundredths of mm.
    pub line_weight: i16,
    /// DIMDLE: how far the line goes past ticks.
    pub line_extension: f64,
    /// DIMDLI: baseline spacing.
    pub line_increment: f64,
    /// DIMSD1, DIMSD2.
    pub suppress_line: [bool; 2],
    // Lines: the extension lines.
    /// DIMCLRE.
    pub ext_color: Color,
    /// DIMLTEX1, DIMLTEX2.
    pub ext_linetypes: [String; 2],
    /// DIMLWE.
    pub ext_weight: i16,
    /// DIMSE1, DIMSE2.
    pub suppress_ext: [bool; 2],
    /// DIMEXE: how far past the dimension line.
    pub ext_extension: f64,
    /// DIMEXO: the offset from the origin.
    pub ext_offset: f64,
    // Symbols and arrows.
    /// DIMBLK1, DIMBLK2: one of [`DIMENSION_ARROWS`] or a block's name.
    pub arrows: [String; 2],
    /// The arrows' own color, kept in their blocks; `None` as the
    /// dimension line, AutoCAD's only one, and ByBlock the same.
    pub arrow_color: Option<Color>,
    /// DIMASZ.
    pub arrow_size: f64,
    /// DIMCEN: 0 none, positive a mark, negative a mark and lines.
    pub center_mark: f64,
    // Text.
    /// DIMTXSTY's name.
    pub text_style: String,
    /// DIMCLRT.
    pub text_color: Color,
    /// DIMTXT.
    pub text_height: f64,
    /// DIMTAD: 0 centred, 1 above, 2 outside, 3 JIS, 4 below.
    pub text_above: i16,
    /// DIMJUST: 0 centred, 1 and 2 by an extension line, 3 and 4 over it.
    pub justification: i16,
    /// DIMGAP: the offset from the dimension line.
    pub gap: f64,
    /// DIMTIH: a text inside kept horizontal.
    pub inside_horizontal: bool,
    /// DIMTOH: a text outside kept horizontal.
    pub outside_horizontal: bool,
    // Fit.
    /// DIMATFIT: 0 both out, 1 the arrows first, 2 the text first, 3 best.
    pub fit: i16,
    /// DIMTIX: the text always between the extension lines.
    pub text_inside: bool,
    /// DIMTMOVE: 0 beside the line, 1 over it with a leader, 2 without.
    pub text_movement: i16,
    /// DIMTOFL: the line drawn between the extension lines.
    pub line_inside: bool,
    /// DIMSCALE: the overall scale.
    pub scale: f64,
    // Primary units.
    /// DIMLUNIT: 1 scientific, 2 decimal, 3 engineering, 4 architectural,
    /// 5 fractional, 6 Windows desktop.
    pub unit_format: i16,
    /// DIMDEC.
    pub decimals: i16,
    /// DIMDSEP: '.', ',' or ' '.
    pub separator: char,
    /// DIMRND.
    pub rounding: f64,
    /// DIMPOST: the prefix and suffix around `<>`.
    pub postfix: String,
    /// DIMLFAC: the measurement scale factor.
    pub length_factor: f64,
    /// DIMZIN: 1, 2, 3 feet and inches; 4 leading zeros, 8 trailing ones.
    pub zeros: i16,
    /// DIMAUNIT: 0 decimal degrees, 1 degrees/minutes/seconds, 2 grads,
    /// 3 radians.
    pub angle_format: i16,
    /// DIMADEC: −1 DIMDEC's.
    pub angle_decimals: i16,
}

impl DimensionStyleSettings {
    /// What AutoCAD's dialog accepts; a reason in English when not.
    fn check(&self) -> DocumentResult<()> {
        let refuse = |what: &str| Err(DocumentError::UnsupportedOperation(what.to_owned()));
        let sizes = [
            ("the extension beyond ticks", self.line_extension),
            ("the baseline spacing", self.line_increment),
            ("the extension beyond dimension lines", self.ext_extension),
            ("the offset from origin", self.ext_offset),
            ("the arrow size", self.arrow_size),
            ("the text height", self.text_height),
            ("the offset from the dimension line", self.gap),
            ("the overall scale", self.scale),
            ("the round off", self.rounding),
        ];
        for (what, v) in sizes {
            if !(v.is_finite() && v >= 0.0) {
                return refuse(&format!("{what} must be 0 or more"));
            }
        }
        if !self.center_mark.is_finite() {
            return refuse("the center mark must be a number");
        }
        if !(self.length_factor.is_finite() && self.length_factor != 0.0) {
            return refuse("the scale factor must not be 0");
        }
        let ranges = [
            ("the vertical text position", self.text_above, 0, 4),
            ("the horizontal text position", self.justification, 0, 4),
            ("the fit option", self.fit, 0, 3),
            ("the text placement", self.text_movement, 0, 2),
            ("the unit format", self.unit_format, 1, 6),
            ("the precision", self.decimals, 0, 8),
            ("the zero suppression", self.zeros, 0, 15),
            ("the angle format", self.angle_format, 0, 3),
            ("the angle precision", self.angle_decimals, -1, 8),
            ("the dimension lineweight", self.line_weight, -3, 211),
            ("the extension lineweight", self.ext_weight, -3, 211),
        ];
        for (what, v, low, high) in ranges {
            if !(low..=high).contains(&v) {
                return refuse(&format!("{what} goes from {low} to {high}"));
            }
        }
        if !matches!(self.separator, '.' | ',' | ' ') {
            return refuse("the decimal separator is a period, a comma or a space");
        }
        Ok(())
    }

    /// These as a style keeps them: ByBlock arrows are the line's color,
    /// and arrows that take none leave it out.
    fn settled(&self) -> Self {
        Self {
            arrow_color: own_color(self.arrow_color)
                .filter(|_| self.arrows.iter().any(|a| takes_color(a))),
            ..self.clone()
        }
    }

    /// `style` with these values: what the generator draws with them.
    fn styled(&self, mut style: DimensionStyle) -> DimensionStyle {
        let aci = |c: Color| color_to_codec(c).approximate_index();
        let linetype = |name: &str| {
            if name.eq_ignore_ascii_case(BY_BLOCK) {
                String::new()
            } else {
                name.to_owned()
            }
        };
        style.line_color = aci(self.line_color);
        style.line_linetype = linetype(&self.line_linetype);
        style.line_weight = self.line_weight;
        style.line_extension = self.line_extension;
        style.line_increment = self.line_increment;
        style.suppress_line = self.suppress_line;
        style.ext_color = aci(self.ext_color);
        style.ext_linetypes = [
            linetype(&self.ext_linetypes[0]),
            linetype(&self.ext_linetypes[1]),
        ];
        style.ext_weight = self.ext_weight;
        style.suppress_ext = self.suppress_ext;
        style.ext_extension = self.ext_extension;
        style.ext_offset = self.ext_offset;
        style.arrows = self.arrows.clone();
        style.arrow_size = self.arrow_size;
        style.center_mark = self.center_mark;
        style.text_style = self.text_style.clone();
        style.text_color = aci(self.text_color);
        style.text_height = self.text_height;
        style.text_above = self.text_above;
        style.justification = self.justification;
        style.gap = self.gap;
        style.inside_horizontal = self.inside_horizontal;
        style.outside_horizontal = self.outside_horizontal;
        style.fit = self.fit;
        style.text_inside = self.text_inside;
        style.text_movement = self.text_movement;
        style.line_inside = self.line_inside;
        style.scale = self.scale;
        style.unit_format = self.unit_format;
        style.decimals = self.decimals;
        style.separator = self.separator;
        style.rounding = self.rounding;
        style.postfix = self.postfix.clone();
        style.length_factor = self.length_factor;
        style.zeros = self.zeros;
        style.angle_format = self.angle_format;
        style.angle_decimals = self.angle_decimals;
        style
    }
}

/// A style's color by its index and, perhaps, its true color.
fn color(index: i16, true_color: Option<acadrust::Color>) -> Color {
    color_from_codec(true_color.unwrap_or_else(|| acadrust::Color::from_index(index)))
}

/// The index and true color a style keeps for `c`.
fn codec_color(c: Color) -> (i16, Option<acadrust::Color>) {
    let codec = color_to_codec(c);
    let true_color = matches!(c, Color::Rgb { .. }).then_some(codec);
    (codec.approximate_index(), true_color)
}

impl Document {
    /// Dimension style `name`'s settings, as the Modify dialog shows them.
    pub fn dimension_style_settings(&self, name: &str) -> DocumentResult<DimensionStyleSettings> {
        let codec = self.listed_style(name)?;
        let s = DimensionStyle::resolve(self.cad(), &codec.name, &[]);
        let linetype = |name: &str| {
            if name.is_empty() {
                BY_BLOCK.to_owned()
            } else {
                name.to_owned()
            }
        };
        let (arrows, arrow_color) = arrows_and_color(self.cad(), &s.arrows);
        Ok(DimensionStyleSettings {
            line_color: color(codec.dimclrd, codec.dimclrd_true_color),
            line_linetype: linetype(&s.line_linetype),
            line_weight: s.line_weight,
            line_extension: s.line_extension,
            line_increment: s.line_increment,
            suppress_line: s.suppress_line,
            ext_color: color(codec.dimclre, codec.dimclre_true_color),
            ext_linetypes: [linetype(&s.ext_linetypes[0]), linetype(&s.ext_linetypes[1])],
            ext_weight: s.ext_weight,
            suppress_ext: s.suppress_ext,
            ext_extension: s.ext_extension,
            ext_offset: s.ext_offset,
            arrows,
            arrow_color,
            arrow_size: s.arrow_size,
            center_mark: s.center_mark,
            text_style: s.text_style.clone(),
            text_color: color(codec.dimclrt, codec.dimclrt_true_color),
            text_height: s.text_height,
            text_above: s.text_above,
            justification: s.justification,
            gap: s.gap,
            inside_horizontal: s.inside_horizontal,
            outside_horizontal: s.outside_horizontal,
            fit: s.fit,
            text_inside: s.text_inside,
            text_movement: s.text_movement,
            line_inside: s.line_inside,
            scale: s.scale,
            unit_format: s.unit_format,
            decimals: s.decimals,
            separator: s.separator,
            rounding: s.rounding,
            postfix: s.postfix,
            length_factor: s.length_factor,
            zeros: s.zeros,
            angle_format: s.angle_format,
            angle_decimals: s.angle_decimals,
        })
    }

    /// The handle of linetype `name` for a style, the null handle for
    /// ByBlock when the drawing has no such entry.
    fn style_linetype(&self, name: &str) -> DocumentResult<Handle> {
        match self.cad().line_types.get(name) {
            Some(l) => Ok(l.handle),
            None if name.eq_ignore_ascii_case(BY_BLOCK) => Ok(Handle::NULL),
            None => Err(DocumentError::UnsupportedOperation(format!(
                "no linetype named {name:?} is loaded"
            ))),
        }
    }

    /// Checks `settings` against the drawing: its text style, linetypes and
    /// arrows are there (or are AutoCAD's arrows).
    fn check_settings(&self, settings: &DimensionStyleSettings) -> DocumentResult<()> {
        settings.check()?;
        if self.cad().text_styles.get(&settings.text_style).is_none() {
            return Err(DocumentError::TextStyleNotFound(
                settings.text_style.clone(),
            ));
        }
        for name in [
            &settings.line_linetype,
            &settings.ext_linetypes[0],
            &settings.ext_linetypes[1],
        ] {
            self.style_linetype(name)?;
        }
        for name in &settings.arrows {
            let known = DIMENSION_ARROWS
                .iter()
                .any(|a| a.eq_ignore_ascii_case(name))
                || self.cad().block_records.get(name).is_some();
            if !known {
                return Err(DocumentError::UnsupportedOperation(format!(
                    "no arrow or block named {name:?}"
                )));
            }
            self.check_arrow_color(name, settings.arrow_color)?;
        }
        Ok(())
    }

    /// Sets dimension style `name` as `settings` say, as the Modify
    /// dialog's OK: the header takes them when it is current, and every
    /// dimension that names it is made again. An edit; an external style
    /// is refused.
    pub fn set_dimension_style(
        &mut self,
        name: &str,
        settings: &DimensionStyleSettings,
    ) -> DocumentResult<()> {
        let now = self.dimension_style_settings(name)?;
        let style = self.listed_style(name)?;
        let style_name = style.name.clone();
        if external(style) {
            return Err(DocumentError::ProtectedDimensionStyle(style_name));
        }
        self.check_settings(settings)?;
        let settings = &settings.settled();
        if *settings == now {
            return Ok(());
        }
        self.touch_structure();
        // Worked out before the style is borrowed: the arrows' blocks are
        // made as AutoCAD makes them.
        let arrows = [
            self.arrow_block(&settings.arrows[0], settings.arrow_color)?,
            self.arrow_block(&settings.arrows[1], settings.arrow_color)?,
        ];
        let text_style = self
            .cad()
            .text_styles
            .get(&settings.text_style)
            .map(|t| (t.name.clone(), t.handle))
            .unwrap_or_default();
        let linetypes = [
            self.style_linetype(&settings.line_linetype)?,
            self.style_linetype(&settings.ext_linetypes[0])?,
            self.style_linetype(&settings.ext_linetypes[1])?,
        ];
        let s = settings;
        let Some(d) = self.cad_mut().dim_styles.get_mut(&style_name) else {
            return Err(DocumentError::DimensionStyleNotFound(style_name));
        };
        (d.dimclrd, d.dimclrd_true_color) = codec_color(s.line_color);
        (d.dimclre, d.dimclre_true_color) = codec_color(s.ext_color);
        (d.dimclrt, d.dimclrt_true_color) = codec_color(s.text_color);
        [d.dimltex_handle, d.dimltex1_handle, d.dimltex2_handle] = linetypes;
        d.dimlwd = s.line_weight;
        d.dimdle = s.line_extension;
        d.dimdli = s.line_increment;
        [d.dimsd1, d.dimsd2] = s.suppress_line;
        d.dimlwe = s.ext_weight;
        [d.dimse1, d.dimse2] = s.suppress_ext;
        d.dimexe = s.ext_extension;
        d.dimexo = s.ext_offset;
        let [(first, first_name), (second, second_name)] = arrows;
        d.dimsah = first != second || first_name != second_name;
        (d.dimblk, d.dimblk_name) = (first, first_name.clone());
        (d.dimblk1, d.dimblk1_name) = (first, first_name);
        (d.dimblk2, d.dimblk2_name) = (second, second_name);
        d.dimasz = s.arrow_size;
        d.dimcen = s.center_mark;
        (d.dimtxsty, d.dimtxsty_handle) = text_style;
        d.dimtxt = s.text_height;
        d.dimtad = s.text_above;
        d.dimjust = s.justification;
        d.dimgap = s.gap;
        d.dimtih = s.inside_horizontal;
        d.dimtoh = s.outside_horizontal;
        d.dimatfit = s.fit;
        d.dimtix = s.text_inside;
        d.dimtmove = s.text_movement;
        d.dimtofl = s.line_inside;
        d.dimscale = s.scale;
        d.dimlunit = s.unit_format;
        d.dimdec = s.decimals;
        d.dimdsep = s.separator as i16;
        d.dimrnd = s.rounding;
        d.dimpost = s.postfix.clone();
        d.dimlfac = s.length_factor;
        d.dimzin = s.zeros;
        d.dimaunit = s.angle_format;
        d.dimadec = s.angle_decimals;
        let style = d.clone();
        if normalize_name(&self.cad().header.current_dimstyle_name) == normalize_name(&style.name) {
            self.cad_mut().header = crate::dimension_styles::header_with(self.cad(), &style);
        }
        let key = normalize_name(&style.name);
        let named: Vec<Handle> = self
            .cad()
            .entities()
            .filter(|e| {
                matches!(e, EntityType::Dimension(d) if normalize_name(&d.base().style_name) == key)
            })
            .map(|e| e.common().handle)
            .collect();
        for h in named {
            self.refresh_dimension(h.value())?;
        }
        self.note_document();
        Ok(())
    }

    /// The block and its name an arrow takes in a style: AutoCAD's arrow's
    /// block, made when missing, or the drawing's own block; none for
    /// closed filled.
    fn arrow_block(
        &mut self,
        name: &str,
        color: Option<Color>,
    ) -> DocumentResult<(Handle, String)> {
        if let Some(block) = self.colored_arrow_block(name, color)? {
            return Ok(block);
        }
        if name.is_empty() {
            return Ok((Handle::NULL, String::new()));
        }
        if arrow_block_name(name).is_some() {
            let handle = self.arrow_block_handle(name)?;
            let block = arrow_block_name(name).unwrap_or_default();
            return Ok((handle, block.to_owned()));
        }
        let record = self.cad().block_records.get(name).ok_or_else(|| {
            DocumentError::UnsupportedOperation(format!("no block named {name:?}"))
        })?;
        Ok((record.handle, record.name.clone()))
    }

    /// The generator's style for `name`, with `settings` when given: what
    /// the preview draws.
    pub(crate) fn previewed_style(
        &self,
        name: &str,
        settings: Option<&DimensionStyleSettings>,
    ) -> DimensionStyle {
        let style = DimensionStyle::resolve(self.cad(), name, &[]);
        match settings {
            Some(s) => s.styled(style),
            None => style,
        }
    }

    /// Adds to `sample` what `dim` draws with `style`: its block's lines,
    /// areas and letters, each told whose they are, and its texts.
    pub(crate) fn add_styled(
        &self,
        sample: &mut DimensionStyleSample,
        dim: &acadrust::entities::Dimension,
        style: &DimensionStyle,
    ) {
        // Each part made in a color of its own, which tells it afterwards:
        // the generator gives a part's color to all of it, and to it alone.
        let parts = [
            SamplePart::Line,
            SamplePart::Extension,
            SamplePart::Text,
            SamplePart::Arrow,
        ];
        let mut told = style.clone();
        (told.line_color, told.ext_color, told.text_color) = (1, 2, 3);
        told.arrow_ink = Some(acadrust::Color::from_index(4));
        (told.arrows, _) = arrows_and_color(self.cad(), &told.arrows);
        for entity in generate_with(self.cad(), dim, "0", &told).unwrap_or_default() {
            let common = entity.common();
            let Some(part) = (1..)
                .zip(parts)
                .find(|&(index, _)| common.color == acadrust::Color::from_index(index))
                .map(|(_, part)| part)
            else {
                continue; // the definition points
            };
            if let EntityType::MText(text) = &entity {
                sample.texts.push(SampleText {
                    text: text.value.clone(),
                    middle: (text.insertion_point.x, text.insertion_point.y),
                    height: text.height,
                    angle: text.rotation,
                });
            }
            let linetype = common.linetype.clone();
            // A closed filled arrowhead, filled, though the drawing's
            // wireframe draws a SOLID by its sides.
            if let EntityType::Solid(solid) = &entity {
                let corner = |v: acadrust::types::Vector3| Point2::new(v.x, v.y);
                let corners = [solid.first_corner, solid.second_corner, solid.third_corner];
                if let [Ok(a), Ok(b), Ok(c)] = corners.map(corner) {
                    sample.pieces.push(SamplePiece {
                        part,
                        linetype,
                        shape: Shape::Triangle([a, b, c]),
                    });
                }
                continue;
            }
            sample.pieces.extend(
                self.entity_drawing(&entity)
                    .into_iter()
                    .map(|item| item.shape)
                    .filter(|s| !matches!(s, Shape::Point(_) | Shape::Marker(_) | Shape::Text(_)))
                    .map(|shape| SamplePiece {
                        part,
                        linetype: linetype.clone(),
                        shape,
                    }),
            );
        }
    }
}

/// Which of a style's colors and lineweights a piece of its sample takes.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SamplePart {
    /// The object dimensioned: none of them.
    Object,
    /// Dimension lines and center marks: DIMCLRD and DIMLWD.
    Line,
    /// Arrowheads: the dimension line's, or a color of their own.
    Arrow,
    /// Extension lines: DIMCLRE and DIMLWE.
    Extension,
    /// The text's letters: DIMCLRT.
    Text,
}

/// A line, a curve or a filled triangle of a style's sample.
#[derive(Clone, Debug, PartialEq)]
pub struct SamplePiece {
    /// Whose it is.
    pub part: SamplePart,
    /// Its linetype's name; empty when it has none to show.
    pub linetype: String,
    /// What it draws.
    pub shape: Shape,
}

/// A text of a style's sample, for who draws it in its style's own font.
#[derive(Clone, Debug, PartialEq)]
pub struct SampleText {
    /// What it says, as a multiline text writes it.
    pub text: String,
    /// Its middle.
    pub middle: (f64, f64),
    /// Its capitals' height.
    pub height: f64,
    /// Its direction, in radians.
    pub angle: f64,
}

/// What a dimension style's preview shows.
#[derive(Clone, Debug, Default, PartialEq)]
pub struct DimensionStyleSample {
    /// The object's lines first, then its dimensions'.
    pub pieces: Vec<SamplePiece>,
    /// The dimensions' texts, whose letters are among the pieces too.
    pub texts: Vec<SampleText>,
}

impl DimensionStyleSample {
    /// The box around it all.
    pub fn bounds(&self) -> Option<Bounds2> {
        let boxes = self.pieces.iter().map(|piece| piece.shape.bounds());
        boxes.reduce(|a, b| a.union(b))
    }
}

#[cfg(test)]
#[path = "dimension_style_settings_tests.rs"]
mod tests;
