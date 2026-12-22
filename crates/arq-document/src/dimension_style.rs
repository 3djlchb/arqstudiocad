//! A dimension's style as its generator reads it (ADR 0059 D3): the
//! drawing's dimension style the dimension names, with the overrides
//! AutoCAD keeps in the dimension's own `ACAD` extended data, after the
//! `DSTYLE` keyword (`{`, then each DIMxxx variable's DXF group code and
//! its value, then `}`).
//!
//! Only the variables the generator honours are read; the rest stay in the
//! drawing as they are. A dimension that uses what the generator does not
//! draw yet (tolerances, limits, alternate units) says so, and keeps its
//! stored block.

use acadrust::tables::DimStyle;
use acadrust::xdata::XDataValue;
use acadrust::{CadDocument, Handle};

/// The variables the generator honours, resolved for one dimension.
#[derive(Clone, Debug, PartialEq)]
pub(crate) struct DimensionStyle {
    /// DIMSCALE: every size below is multiplied by it (0 counts as 1, as
    /// in model space).
    pub(crate) scale: f64,
    /// DIMASZ.
    pub(crate) arrow_size: f64,
    /// DIMTXT.
    pub(crate) text_height: f64,
    /// DIMEXO.
    pub(crate) ext_offset: f64,
    /// DIMEXE.
    pub(crate) ext_extension: f64,
    /// DIMGAP.
    pub(crate) gap: f64,
    /// DIMDLE.
    pub(crate) line_extension: f64,
    /// DIMDLI: how far apart DIMBASELINE puts dimension lines.
    pub(crate) line_increment: f64,
    /// DIMTSZ: ticks of this size instead of arrows, when positive.
    pub(crate) tick_size: f64,
    /// DIMTAD: 0 centred on the dimension line, otherwise above it.
    pub(crate) text_above: i16,
    /// DIMJUST: 0 centred, 1 by the first extension line, 2 by the second.
    pub(crate) justification: i16,
    /// DIMTIH: text inside the extension lines kept horizontal.
    pub(crate) inside_horizontal: bool,
    /// DIMTOH: text outside them kept horizontal.
    pub(crate) outside_horizontal: bool,
    /// DIMTIX: the text always inside.
    pub(crate) text_inside: bool,
    /// DIMTMOVE: how a text the user moved is placed. 0 moves the
    /// dimension line with it, 1 joins it to the line with a leader, 2
    /// leaves it where it was put.
    pub(crate) text_movement: i16,
    /// DIMTOFL: the dimension line drawn between the extension lines even
    /// when the arrows are outside; a radius or diameter's line drawn
    /// inside the circle when its text is outside.
    pub(crate) line_inside: bool,
    /// DIMCEN: a radius or diameter's center mark, this size, when its
    /// line is outside; negative for center lines too, zero for none.
    pub(crate) center_mark: f64,
    /// DIMLUNIT.
    pub(crate) unit_format: i16,
    /// DIMDEC.
    pub(crate) decimals: i16,
    /// DIMRND.
    pub(crate) rounding: f64,
    /// DIMZIN.
    pub(crate) zeros: i16,
    /// DIMDSEP, as a character.
    pub(crate) separator: char,
    /// DIMPOST.
    pub(crate) postfix: String,
    /// DIMLFAC.
    pub(crate) length_factor: f64,
    /// DIMAUNIT: an angular dimension's units, 0 decimal degrees, 1
    /// degrees, minutes and seconds, 2 grads, 3 radians.
    pub(crate) angle_format: i16,
    /// DIMADEC: an angular dimension's decimals; −1 for DIMDEC's.
    pub(crate) angle_decimals: i16,
    /// DIMAZIN: 1 leaves out an angle's leading zero, 2 its trailing ones.
    pub(crate) angle_zeros: i16,
    /// DIMSE1, DIMSE2.
    pub(crate) suppress_ext: [bool; 2],
    /// DIMSD1, DIMSD2.
    pub(crate) suppress_line: [bool; 2],
    /// The arrows' block names at each end, `""` for closed filled.
    pub(crate) arrows: [String; 2],
    /// DIMTXSTY's name.
    pub(crate) text_style: String,
    /// DIMCLRD, DIMCLRE, DIMCLRT as ACI codes (0 ByBlock, 256 ByLayer).
    pub(crate) line_color: i16,
    pub(crate) ext_color: i16,
    pub(crate) text_color: i16,
    /// DIMLWD, DIMLWE (−2 ByBlock, −1 ByLayer, −3 default).
    pub(crate) line_weight: i16,
    pub(crate) ext_weight: i16,
    /// DIMLTYPE, DIMLTEX1, DIMLTEX2 names, `""` for ByBlock.
    pub(crate) line_linetype: String,
    pub(crate) ext_linetypes: [String; 2],
    /// Tolerances, limits or alternate units are asked for: not drawn by
    /// the generator yet.
    pub(crate) unsupported: bool,
}

impl DimensionStyle {
    /// The style `name` of `cad` (Standard, or the built-in values, when
    /// the drawing has none of that name), with `overrides`.
    pub(crate) fn resolve(cad: &CadDocument, name: &str, overrides: &[XDataValue]) -> Self {
        let fallback;
        let style = match cad
            .dim_styles
            .get(name)
            .or_else(|| cad.dim_styles.get("Standard"))
        {
            Some(style) => style,
            None => {
                fallback = DimStyle::standard();
                &fallback
            }
        };
        let mut s = Self::from_style(cad, style);
        s.apply(cad, overrides);
        s
    }

    fn from_style(cad: &CadDocument, d: &DimStyle) -> Self {
        let arrow = |handle: Handle, name: &str| block_name(cad, handle).unwrap_or(name.to_owned());
        let general = arrow(d.dimblk, &d.dimblk_name);
        let arrows = if d.dimsah {
            [
                arrow(d.dimblk1, &d.dimblk1_name),
                arrow(d.dimblk2, &d.dimblk2_name),
            ]
        } else {
            [general.clone(), general]
        };
        Self {
            scale: d.dimscale,
            arrow_size: d.dimasz,
            text_height: d.dimtxt,
            ext_offset: d.dimexo,
            ext_extension: d.dimexe,
            gap: d.dimgap,
            line_extension: d.dimdle,
            line_increment: d.dimdli,
            tick_size: d.dimtsz,
            text_above: d.dimtad,
            justification: d.dimjust,
            inside_horizontal: d.dimtih,
            outside_horizontal: d.dimtoh,
            text_inside: d.dimtix,
            text_movement: d.dimtmove,
            line_inside: d.dimtofl,
            center_mark: d.dimcen,
            unit_format: d.dimlunit,
            decimals: d.dimdec,
            rounding: d.dimrnd,
            zeros: d.dimzin,
            separator: separator(d.dimdsep),
            postfix: d.dimpost.clone(),
            length_factor: d.dimlfac,
            angle_format: d.dimaunit,
            angle_decimals: d.dimadec,
            angle_zeros: d.dimazin,
            suppress_ext: [d.dimse1, d.dimse2],
            suppress_line: [d.dimsd1, d.dimsd2],
            arrows,
            text_style: text_style_name(cad, d.dimtxsty_handle)
                .unwrap_or_else(|| d.dimtxsty.clone()),
            line_color: d.dimclrd,
            ext_color: d.dimclre,
            text_color: d.dimclrt,
            line_weight: d.dimlwd,
            ext_weight: d.dimlwe,
            line_linetype: linetype_name(cad, d.dimltex_handle),
            ext_linetypes: [
                linetype_name(cad, d.dimltex1_handle),
                linetype_name(cad, d.dimltex2_handle),
            ],
            unsupported: d.dimtol || d.dimlim || d.dimalt,
        }
    }

    /// Applies the `DSTYLE` overrides: pairs of a DXF group code and its
    /// value. A code the generator does not honour is skipped with its
    /// value.
    fn apply(&mut self, cad: &CadDocument, overrides: &[XDataValue]) {
        let mut separate = None;
        let mut blocks: [Option<String>; 3] = [None, None, None];
        let mut values = overrides.iter();
        while let Some(value) = values.next() {
            let XDataValue::Integer16(code) = value else {
                continue;
            };
            let Some(value) = values.next() else {
                break;
            };
            let real = match value {
                XDataValue::Real(v) | XDataValue::Distance(v) | XDataValue::ScaleFactor(v) => *v,
                XDataValue::Integer16(v) => f64::from(*v),
                XDataValue::Integer32(v) => f64::from(*v),
                _ => f64::NAN,
            };
            let int = if real.is_finite() { real as i16 } else { 0 };
            let flag = int != 0;
            match code {
                40 => self.scale = real,
                41 => self.arrow_size = real,
                140 => self.text_height = real,
                42 => self.ext_offset = real,
                44 => self.ext_extension = real,
                147 => self.gap = real,
                46 => self.line_extension = real,
                43 => self.line_increment = real,
                142 => self.tick_size = real,
                77 => self.text_above = int,
                280 => self.justification = int,
                73 => self.inside_horizontal = flag,
                74 => self.outside_horizontal = flag,
                174 => self.text_inside = flag,
                279 => self.text_movement = int,
                172 => self.line_inside = flag,
                141 => self.center_mark = real,
                277 => self.unit_format = int,
                271 => self.decimals = int,
                45 => self.rounding = real,
                78 => self.zeros = int,
                278 => self.separator = separator(int),
                144 => self.length_factor = real,
                275 => self.angle_format = int,
                179 => self.angle_decimals = int,
                79 => self.angle_zeros = int,
                75 => self.suppress_ext[0] = flag,
                76 => self.suppress_ext[1] = flag,
                281 => self.suppress_line[0] = flag,
                282 => self.suppress_line[1] = flag,
                173 => separate = Some(flag),
                176 => self.line_color = int,
                177 => self.ext_color = int,
                178 => self.text_color = int,
                371 => self.line_weight = int,
                372 => self.ext_weight = int,
                3 => {
                    if let XDataValue::String(text) = value {
                        self.postfix = text.clone();
                    }
                }
                340 => {
                    if let XDataValue::Handle(h) = value
                        && let Some(name) = text_style_name(cad, *h)
                    {
                        self.text_style = name;
                    }
                }
                342..=344 => {
                    if let XDataValue::Handle(h) = value {
                        let name = block_name(cad, *h).unwrap_or_default();
                        blocks[usize::try_from(code - 342).unwrap_or(0)] = Some(name);
                    }
                }
                345 => {
                    if let XDataValue::Handle(h) = value {
                        self.line_linetype = linetype_name(cad, *h);
                    }
                }
                346 | 347 => {
                    if let XDataValue::Handle(h) = value {
                        self.ext_linetypes[usize::from(*code == 347)] = linetype_name(cad, *h);
                    }
                }
                71 | 72 | 170 => self.unsupported |= flag,
                _ => {}
            }
        }
        let [general, first, second] = blocks;
        match separate {
            Some(true) => {
                if let Some(first) = first {
                    self.arrows[0] = first;
                }
                if let Some(second) = second {
                    self.arrows[1] = second;
                }
            }
            Some(false) => {
                if let Some(general) = general {
                    self.arrows = [general.clone(), general];
                }
            }
            None => {
                if let Some(general) = general {
                    self.arrows = [general.clone(), general];
                }
                if let Some(first) = first {
                    self.arrows[0] = first;
                }
                if let Some(second) = second {
                    self.arrows[1] = second;
                }
            }
        }
    }

    /// DIMSCALE as sizes use it: 0, or no number, counts as 1.
    pub(crate) fn factor(&self) -> f64 {
        if self.scale.is_finite() && self.scale > 0.0 {
            self.scale
        } else {
            1.0
        }
    }
}

/// The `DSTYLE` overrides of a dimension's `ACAD` extended data, between
/// its braces.
pub(crate) fn overrides(data: &acadrust::xdata::ExtendedData) -> &[XDataValue] {
    let Some(record) = data.get_record("ACAD") else {
        return &[];
    };
    let values = &record.values;
    let Some(start) = values
        .iter()
        .position(|v| matches!(v, XDataValue::String(s) if s.eq_ignore_ascii_case("DSTYLE")))
    else {
        return &[];
    };
    let rest = &values[start + 1..];
    let open = match rest.first() {
        Some(XDataValue::ControlString(s)) if s == "{" => 1,
        _ => 0,
    };
    let rest = &rest[open..];
    let end = rest
        .iter()
        .position(|v| matches!(v, XDataValue::ControlString(s) if s == "}"))
        .unwrap_or(rest.len());
    &rest[..end]
}

fn separator(code: i16) -> char {
    u8::try_from(code)
        .ok()
        .filter(|c| c.is_ascii_graphic())
        .map_or('.', char::from)
}

fn block_name(cad: &CadDocument, handle: Handle) -> Option<String> {
    if handle.is_null() {
        return None;
    }
    cad.block_records
        .iter()
        .find(|b| b.handle == handle)
        .map(|b| b.name.clone())
}

fn text_style_name(cad: &CadDocument, handle: Handle) -> Option<String> {
    if handle.is_null() {
        return None;
    }
    cad.text_styles
        .iter()
        .find(|s| s.handle == handle)
        .map(|s| s.name.clone())
}

fn linetype_name(cad: &CadDocument, handle: Handle) -> String {
    if handle.is_null() {
        return String::new();
    }
    cad.line_types
        .iter()
        .find(|l| l.handle == handle)
        .map(|l| l.name.clone())
        .unwrap_or_default()
}

/// AutoCAD's metric template's dimension style, `acadiso.dwt`'s ISO-25:
/// sizes in millimetres, text above an aligned dimension line, two
/// decimals with a comma and no trailing zeros, the line kept between the
/// extension lines.
pub(crate) fn iso25() -> DimStyle {
    DimStyle {
        dimasz: 2.5,
        dimcen: 2.5,
        dimdli: 3.75,
        dimexe: 1.25,
        dimexo: 0.625,
        dimgap: 0.625,
        dimtxt: 2.5,
        dimtad: 1,
        dimtih: false,
        dimtoh: false,
        dimdec: 2,
        dimtdec: 2,
        dimdsep: i16::from(b','),
        dimzin: 8,
        dimtzin: 8,
        dimtofl: true,
        dimsah: false,
        dimatfit: 3,
        dimtmove: 0,
        dimlunit: 2,
        dimpost: String::new(),
        dimaltf: 0.039_370_078_740_157_48,
        ..DimStyle::new("ISO-25")
    }
}

impl crate::Document {
    /// Gives a new drawing `acadiso.dwt`'s dimension styles (ADR 0059 D3):
    /// ISO-25, current, beside Standard; the header's dimension variables
    /// are ISO-25's, so no override is shown.
    pub(crate) fn start_dimension_styles(&mut self) {
        let cad = self.cad_mut();
        let mut style = iso25();
        style.handle = cad.allocate_handle();
        style.dimtxsty_handle = cad.header.current_text_style_handle;
        let handle = style.handle;
        let h = &mut cad.header;
        h.current_dimstyle_name = style.name.clone();
        h.current_dimstyle_handle = handle;
        h.dim_arrow_size = style.dimasz;
        h.dim_center_mark = style.dimcen;
        h.dim_line_increment = style.dimdli;
        h.dim_ext_line_extension = style.dimexe;
        h.dim_ext_line_offset = style.dimexo;
        h.dim_line_gap = style.dimgap;
        h.dim_text_height = style.dimtxt;
        h.dim_text_above = style.dimtad;
        h.dim_text_inside_horizontal = style.dimtih;
        h.dim_text_outside_horizontal = style.dimtoh;
        h.dim_decimal_places = style.dimdec;
        h.dim_tolerance_decimal_places = style.dimtdec;
        h.dim_decimal_separator = ',';
        h.dim_zero_suppression = style.dimzin;
        h.dim_tolerance_zero_suppression = style.dimtzin;
        h.dim_force_line_inside = style.dimtofl;
        h.dim_separate_arrows = style.dimsah;
        h.dim_linear_unit_format = style.dimlunit;
        h.dim_text_movement = style.dimtmove;
        h.dim_post = style.dimpost.clone();
        h.dim_alt_scale = style.dimaltf;
        h.dim_scale = style.dimscale;
        h.dim_linear_scale = style.dimlfac;
        cad.dim_styles.add_or_replace(style);
    }
}
