//! A dimension style's settings (ADR 0059 delivery 8b) as Python sees
//! them: a dict by AutoCAD's variable names (`"DIMTXT": 2.5`, `"DIMCLRD":
//! CadColor`, ...), read with `CadDocument.dimension_style_settings` and
//! set, a few keys or all, with `set_dimension_style`. `"arrow_color"`
//! is not AutoCAD's, which has none: the arrowheads' own color, or None as
//! the dimension line.

use arq_core::{Color, DimensionStyleSettings};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyDictMethods};

use crate::values::CadColor;

/// `s` as a dict by variable name.
pub fn to_dict<'py>(py: Python<'py>, s: &DimensionStyleSettings) -> PyResult<Bound<'py, PyDict>> {
    let d = PyDict::new(py);
    let color = |c: Color| CadColor(c);
    d.set_item("DIMCLRD", color(s.line_color))?;
    d.set_item("DIMLTYPE", &s.line_linetype)?;
    d.set_item("DIMLWD", s.line_weight)?;
    d.set_item("DIMDLE", s.line_extension)?;
    d.set_item("DIMDLI", s.line_increment)?;
    d.set_item("DIMSD1", s.suppress_line[0])?;
    d.set_item("DIMSD2", s.suppress_line[1])?;
    d.set_item("DIMCLRE", color(s.ext_color))?;
    d.set_item("DIMLTEX1", &s.ext_linetypes[0])?;
    d.set_item("DIMLTEX2", &s.ext_linetypes[1])?;
    d.set_item("DIMLWE", s.ext_weight)?;
    d.set_item("DIMSE1", s.suppress_ext[0])?;
    d.set_item("DIMSE2", s.suppress_ext[1])?;
    d.set_item("DIMEXE", s.ext_extension)?;
    d.set_item("DIMEXO", s.ext_offset)?;
    d.set_item("DIMBLK1", &s.arrows[0])?;
    d.set_item("DIMBLK2", &s.arrows[1])?;
    d.set_item("arrow_color", s.arrow_color.map(color))?;
    d.set_item("DIMASZ", s.arrow_size)?;
    d.set_item("DIMCEN", s.center_mark)?;
    d.set_item("DIMTXSTY", &s.text_style)?;
    d.set_item("DIMCLRT", color(s.text_color))?;
    d.set_item("DIMTXT", s.text_height)?;
    d.set_item("DIMTAD", s.text_above)?;
    d.set_item("DIMJUST", s.justification)?;
    d.set_item("DIMGAP", s.gap)?;
    d.set_item("DIMTIH", s.inside_horizontal)?;
    d.set_item("DIMTOH", s.outside_horizontal)?;
    d.set_item("DIMATFIT", s.fit)?;
    d.set_item("DIMTIX", s.text_inside)?;
    d.set_item("DIMTMOVE", s.text_movement)?;
    d.set_item("DIMTOFL", s.line_inside)?;
    d.set_item("DIMSCALE", s.scale)?;
    d.set_item("DIMLUNIT", s.unit_format)?;
    d.set_item("DIMDEC", s.decimals)?;
    d.set_item("DIMDSEP", s.separator.to_string())?;
    d.set_item("DIMRND", s.rounding)?;
    d.set_item("DIMPOST", &s.postfix)?;
    d.set_item("DIMLFAC", s.length_factor)?;
    d.set_item("DIMZIN", s.zeros)?;
    d.set_item("DIMAUNIT", s.angle_format)?;
    d.set_item("DIMADEC", s.angle_decimals)?;
    Ok(d)
}

/// `base` with the values `changes` gives; a key that is no variable of
/// the dialog, or a value of the wrong kind, is refused.
pub fn with_changes(
    mut s: DimensionStyleSettings,
    changes: &Bound<'_, PyDict>,
) -> PyResult<DimensionStyleSettings> {
    for (key, value) in changes.iter() {
        let key: String = key.extract()?;
        let wrong = |e: PyErr| PyValueError::new_err(format!("{key}: {e}"));
        let color = || {
            value
                .extract::<CadColor>()
                .map(|c| c.0)
                .map_err(|e| wrong(e.into()))
        };
        let real = || value.extract::<f64>().map_err(wrong);
        let int = || value.extract::<i16>().map_err(wrong);
        let flag = || value.extract::<bool>().map_err(wrong);
        let text = || value.extract::<String>().map_err(wrong);
        match key.as_str() {
            "DIMCLRD" => s.line_color = color()?,
            "DIMLTYPE" => s.line_linetype = text()?,
            "DIMLWD" => s.line_weight = int()?,
            "DIMDLE" => s.line_extension = real()?,
            "DIMDLI" => s.line_increment = real()?,
            "DIMSD1" => s.suppress_line[0] = flag()?,
            "DIMSD2" => s.suppress_line[1] = flag()?,
            "DIMCLRE" => s.ext_color = color()?,
            "DIMLTEX1" => s.ext_linetypes[0] = text()?,
            "DIMLTEX2" => s.ext_linetypes[1] = text()?,
            "DIMLWE" => s.ext_weight = int()?,
            "DIMSE1" => s.suppress_ext[0] = flag()?,
            "DIMSE2" => s.suppress_ext[1] = flag()?,
            "DIMEXE" => s.ext_extension = real()?,
            "DIMEXO" => s.ext_offset = real()?,
            "DIMBLK1" => s.arrows[0] = text()?,
            "DIMBLK2" => s.arrows[1] = text()?,
            "arrow_color" if value.is_none() => s.arrow_color = None,
            "arrow_color" => s.arrow_color = Some(color()?),
            "DIMASZ" => s.arrow_size = real()?,
            "DIMCEN" => s.center_mark = real()?,
            "DIMTXSTY" => s.text_style = text()?,
            "DIMCLRT" => s.text_color = color()?,
            "DIMTXT" => s.text_height = real()?,
            "DIMTAD" => s.text_above = int()?,
            "DIMJUST" => s.justification = int()?,
            "DIMGAP" => s.gap = real()?,
            "DIMTIH" => s.inside_horizontal = flag()?,
            "DIMTOH" => s.outside_horizontal = flag()?,
            "DIMATFIT" => s.fit = int()?,
            "DIMTIX" => s.text_inside = flag()?,
            "DIMTMOVE" => s.text_movement = int()?,
            "DIMTOFL" => s.line_inside = flag()?,
            "DIMSCALE" => s.scale = real()?,
            "DIMLUNIT" => s.unit_format = int()?,
            "DIMDEC" => s.decimals = int()?,
            "DIMDSEP" => {
                let t = text()?;
                let mut chars = t.chars();
                match (chars.next(), chars.next()) {
                    (Some(c), None) => s.separator = c,
                    _ => {
                        return Err(PyValueError::new_err(
                            "DIMDSEP: one character, '.', ',' or ' '",
                        ));
                    }
                }
            }
            "DIMRND" => s.rounding = real()?,
            "DIMPOST" => s.postfix = text()?,
            "DIMLFAC" => s.length_factor = real()?,
            "DIMZIN" => s.zeros = int()?,
            "DIMAUNIT" => s.angle_format = int()?,
            "DIMADEC" => s.angle_decimals = int()?,
            _ => {
                return Err(PyValueError::new_err(format!(
                    "{key} is not a variable the Modify Dimension Style dialog sets"
                )));
            }
        }
    }
    Ok(s)
}
