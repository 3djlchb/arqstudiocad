//! Dimension styles (ADR 0059 delivery 8): the drawing's DIMSTYLE table,
//! managed as AutoCAD's Dimension Style Manager manages it: listed, made,
//! renamed, deleted and made current. Each is an edit, one undo step.
//!
//! A dimension, a leader and a tolerance name their style, so a rename
//! reaches them. The header keeps a copy of the current style's
//! variables (DIMASZ, DIMTXT, ...), which AutoCAD compares with the style
//! to show `<style overrides>`: making a style current copies them all.
//!
//! A style's sub-styles, `Parent$0` to `Parent$7`, hold what differs for
//! one kind of dimension (AutoCAD's "Linear", "Angular", ... families):
//! they are not listed, and are renamed and deleted with their parent.

use acadrust::document::HeaderVariables;
use acadrust::tables::{DimStyle, normalize_name};
use acadrust::types::Color;
use acadrust::{CadDocument, EntityType, Handle};
use arq_geometry::{Arc, Line, Point2};

use crate::dimension_style::{DimensionStyle, block_name, linetype_name, separator};
use crate::dimension_style_settings::{
    DimensionStyleSample, DimensionStyleSettings, SamplePart, SamplePiece,
};
use crate::dimensions::{
    AngularDimensionSpec, AngularMeasured, DimensionSpec, RadialDimensionSpec,
};
use crate::document::Document;
use crate::drawing::Shape;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::validate_name;
use crate::text_styles::STANDARD;

/// The sample shape's unit, in texts: large enough for an arrow at each
/// side of a text, small enough for both to be read in a small picture.
const SAMPLE_UNIT: f64 = 2.4;

/// A dimension style as the manager lists it.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DimensionStyleSummary {
    /// Its name, as the drawing spells it.
    pub name: String,
    /// How many dimensions, leaders and tolerances name it, blocks
    /// included.
    pub uses: usize,
    /// Kept from an external reference: shown, never changed.
    pub external: bool,
}

/// Whether `name` is one of `parent`'s sub-styles: `parent$` and a digit.
fn child_of(name: &str, parent: &str) -> bool {
    name.len() > parent.len() + 1
        && name.is_char_boundary(parent.len())
        && normalize_name(&name[..parent.len()]) == normalize_name(parent)
        && name[parent.len()..]
            .strip_prefix('$')
            .is_some_and(|rest| !rest.is_empty() && rest.bytes().all(|b| b.is_ascii_digit()))
}

/// Whether a table entry is a style the manager lists, not a sub-style.
fn listed(style: &DimStyle) -> bool {
    !style.name.is_empty() && !is_child(&style.name)
}

fn is_child(name: &str) -> bool {
    name.rfind('$')
        .is_some_and(|at| at > 0 && child_of(name, &name[..at]))
}

/// A name a style may take: a table name, not one a sub-style has.
fn check_name(name: &str) -> DocumentResult<()> {
    validate_name(name)?;
    if is_child(name) {
        return Err(DocumentError::InvalidName(name.to_owned()));
    }
    Ok(())
}

pub(crate) fn external(style: &DimStyle) -> bool {
    style.xref_dependent || style.name.contains('|')
}

/// The style name an entity holds, if it holds one.
fn style_of(e: &EntityType) -> Option<&str> {
    match e {
        EntityType::Dimension(d) => Some(&d.base().style_name),
        EntityType::Leader(l) => Some(&l.dimension_style),
        EntityType::Tolerance(t) => Some(&t.dimension_style_name),
        _ => None,
    }
}

/// A color the style keeps as an index and, maybe, a true color.
fn color(index: i16, true_color: Option<Color>) -> Color {
    true_color.unwrap_or_else(|| Color::from_index(index))
}

/// `cad`'s header with every variable of `style` copied into it, as
/// AutoCAD keeps the current style's there, and `style` current.
pub(crate) fn header_with(cad: &CadDocument, style: &DimStyle) -> HeaderVariables {
    let arrow =
        |handle: Handle, name: &str| block_name(cad, handle).unwrap_or_else(|| name.to_owned());
    let arrows = [
        arrow(style.dimblk, &style.dimblk_name),
        arrow(style.dimblk1, &style.dimblk1_name),
        arrow(style.dimblk2, &style.dimblk2_name),
        arrow(style.dimldrblk, ""),
    ];
    let text_style = cad
        .text_styles
        .iter()
        .find(|s| !style.dimtxsty_handle.is_null() && s.handle == style.dimtxsty_handle)
        .map_or_else(|| style.dimtxsty.clone(), |s| s.name.clone());
    let linetypes = [
        linetype_name(cad, style.dimltex_handle),
        linetype_name(cad, style.dimltex1_handle),
        linetype_name(cad, style.dimltex2_handle),
    ];
    let [block, block1, block2, leader] = arrows;
    let [linetype, linetype1, linetype2] = linetypes;
    let mut header = cad.header.clone();
    let h = &mut header;
    h.current_dimstyle_name = style.name.clone();
    h.current_dimstyle_handle = style.handle;
    // Lines.
    h.dim_line_color = color(style.dimclrd, style.dimclrd_true_color);
    h.dim_line_extension = style.dimdle;
    h.dim_line_increment = style.dimdli;
    h.dim_line_gap = style.dimgap;
    h.dim_line_weight = style.dimlwd;
    h.dim_suppress_line1 = style.dimsd1;
    h.dim_suppress_line2 = style.dimsd2;
    h.dim_ext_line_color = color(style.dimclre, style.dimclre_true_color);
    h.dim_ext_line_extension = style.dimexe;
    h.dim_ext_line_offset = style.dimexo;
    h.dim_ext_line_weight = style.dimlwe;
    h.dim_suppress_ext1 = style.dimse1;
    h.dim_suppress_ext2 = style.dimse2;
    h.dim_fixed_ext_line_length = style.dimfxl;
    h.dim_fixed_ext_line_on = style.dimfxlon;
    h.dim_linetype_handle = style.dimltex_handle;
    h.dim_linetype1_handle = style.dimltex1_handle;
    h.dim_linetype2_handle = style.dimltex2_handle;
    h.dim_linetype_name = linetype;
    h.dim_linetype1_name = linetype1;
    h.dim_linetype2_name = linetype2;
    // Symbols and arrows.
    h.dim_arrow_size = style.dimasz;
    h.dim_arrow_block = block;
    h.dim_arrow_block1 = block1;
    h.dim_arrow_block2 = block2;
    h.dim_leader_arrow_block = leader;
    h.dim_arrow_block_handle = style.dimblk;
    h.dim_arrow_block1_handle = style.dimblk1;
    h.dim_arrow_block2_handle = style.dimblk2;
    h.dim_leader_arrow_block_handle = style.dimldrblk;
    h.dim_separate_arrows = style.dimsah;
    h.dim_center_mark = style.dimcen;
    h.dim_tick_size = style.dimtsz;
    h.dim_arc_symbol = style.dimarcsym;
    h.dim_jog_angle = style.dimjogang;
    // Text.
    h.dim_text_color = color(style.dimclrt, style.dimclrt_true_color);
    h.dim_text_height = style.dimtxt;
    h.dim_horizontal_justification = style.dimjust;
    h.dim_text_above = style.dimtad;
    h.dim_text_vertical_pos = style.dimtvp;
    h.dim_text_inside_horizontal = style.dimtih;
    h.dim_text_outside_horizontal = style.dimtoh;
    h.dim_text_fill = style.dimtfill;
    h.dim_text_fill_color = color(style.dimtfillclr, style.dimtfillclr_true_color);
    h.dim_text_movement = style.dimtmove;
    h.dim_text_direction = style.dimtxtdirection;
    h.dim_text_style_handle = style.dimtxsty_handle;
    h.dim_text_style_name = text_style;
    // Fit.
    h.dim_force_text_inside = style.dimtix;
    h.dim_suppress_outside_ext = style.dimsoxd;
    h.dim_fit = style.dimatfit;
    h.dim_fit_r13 = style.dimfit;
    h.dim_force_line_inside = style.dimtofl;
    h.dim_user_positioned_text = style.dimupt;
    h.dim_scale = style.dimscale;
    // Primary units.
    h.dim_linear_scale = style.dimlfac;
    h.dim_linear_unit_format = style.dimlunit;
    h.dim_decimal_places = style.dimdec;
    h.dim_rounding = style.dimrnd;
    h.dim_decimal_separator = separator(style.dimdsep);
    h.dim_zero_suppression = style.dimzin;
    h.dim_angular_units = style.dimaunit;
    h.dim_angular_decimal_places = style.dimadec;
    h.dim_fraction_format = style.dimfrac;
    h.dim_post = style.dimpost.clone();
    h.dim_mzf = style.dimmzf;
    h.dim_mzs = style.dimmzs.clone();
    h.dim_unit = style.dimunit;
    // Alternate units.
    h.dim_alternate_units = style.dimalt;
    h.dim_alt_scale = style.dimaltf;
    h.dim_alt_decimal_places = style.dimaltd;
    h.dim_alt_units_format = style.dimaltu;
    h.dim_alt_tolerance_decimal_places = style.dimalttd;
    h.dim_alt_rounding = style.dimaltrnd;
    h.dim_alt_post = style.dimapost.clone();
    h.dim_alt_zero_suppression = style.dimaltz;
    h.dim_alt_tolerance_zero_suppression = style.dimalttz;
    h.dim_alt_mzf = style.dimaltmzf;
    h.dim_alt_mzs = style.dimaltmzs.clone();
    // Tolerances.
    h.dim_tolerance = style.dimtol;
    h.dim_limits = style.dimlim;
    h.dim_tolerance_plus = style.dimtp;
    h.dim_tolerance_minus = style.dimtm;
    h.dim_tolerance_decimal_places = style.dimtdec;
    h.dim_tolerance_scale = style.dimtfac;
    h.dim_tolerance_justification = style.dimtolj;
    h.dim_tolerance_zero_suppression = style.dimtzin;
    header
}

impl Document {
    /// The drawing's dimension styles, by name ignoring case, without
    /// their sub-styles: what the manager and the ribbon list.
    pub fn dimension_styles(&self) -> Vec<String> {
        let mut names: Vec<String> = self
            .cad()
            .dim_styles
            .iter()
            .filter(|s| listed(s))
            .map(|s| s.name.clone())
            .collect();
        names.sort_by_key(|n| n.to_lowercase());
        names
    }

    /// [`Self::dimension_styles`], each with its uses and whether it is
    /// external, in one walk of the drawing.
    pub fn dimension_style_summaries(&self) -> Vec<DimensionStyleSummary> {
        let mut uses = std::collections::HashMap::<String, usize>::new();
        for e in self.cad().entities() {
            if let Some(name) = style_of(e) {
                *uses.entry(normalize_name(name)).or_default() += 1;
            }
        }
        self.dimension_styles()
            .into_iter()
            .filter_map(|name| self.cad().dim_styles.get(&name))
            .map(|s| DimensionStyleSummary {
                name: s.name.clone(),
                uses: uses.get(&normalize_name(&s.name)).copied().unwrap_or(0),
                external: external(s),
            })
            .collect()
    }

    /// How many dimensions, leaders and tolerances name style `name`,
    /// blocks included.
    pub fn dimension_style_uses(&self, name: &str) -> usize {
        let key = normalize_name(name);
        self.cad()
            .entities()
            .filter(|e| style_of(e).is_some_and(|n| normalize_name(n) == key))
            .count()
    }

    /// The listed style called `name`, ignoring case: its name and handle.
    pub(crate) fn listed_style(&self, name: &str) -> DocumentResult<&DimStyle> {
        self.cad()
            .dim_styles
            .get(name)
            .filter(|s| listed(s))
            .ok_or_else(|| DocumentError::DimensionStyleNotFound(name.to_owned()))
    }

    /// The current dimension style (DIMSTYLE), as the table spells it, or
    /// "Standard" when the drawing lacks it.
    pub fn current_dimension_style(&self) -> String {
        let wanted = &self.cad().header.current_dimstyle_name;
        self.listed_style(wanted)
            .map_or_else(|_| STANDARD.to_owned(), |s| s.name.clone())
    }

    /// Makes `name` the current dimension style: new dimensions take it,
    /// and the header takes its variables, as AutoCAD keeps them. An edit.
    pub fn set_current_dimension_style(&mut self, name: &str) -> DocumentResult<()> {
        let header = header_with(self.cad(), self.listed_style(name)?);
        if header == self.cad().header {
            return Ok(());
        }
        self.touch_structure();
        self.cad_mut().header = header;
        self.note_document();
        Ok(())
    }

    /// Makes dimension style `name`, a copy of style `like`'s variables
    /// (AutoCAD's Start With), or of Standard's without one. An edit.
    pub fn create_dimension_style(&mut self, name: &str, like: Option<&str>) -> DocumentResult<()> {
        check_name(name)?;
        if self.cad().dim_styles.contains(name) {
            return Err(DocumentError::DimensionStyleExists(name.to_owned()));
        }
        let mut style = match like {
            Some(source) => self.listed_style(source)?.clone(),
            None => self
                .cad()
                .dim_styles
                .get(STANDARD)
                .cloned()
                .unwrap_or_else(DimStyle::standard),
        };
        style.name = name.to_owned();
        style.xref_dependent = false;
        style.xref_reference = false;
        style.xref_resolved = false;
        style.xref_handle = Handle::NULL;
        self.touch_structure();
        style.handle = self.cad_mut().allocate_handle();
        self.cad_mut()
            .dim_styles
            .add(style)
            .map_err(|e| DocumentError::Codec(e.to_string()))?;
        self.note_document();
        Ok(())
    }

    /// Renames dimension style `old` to `new`, its sub-styles, and the
    /// dimensions, leaders and tolerances that name it with it; only the
    /// case may change, too. "Standard" and external styles are refused.
    /// An edit.
    pub fn rename_dimension_style(&mut self, old: &str, new: &str) -> DocumentResult<()> {
        let style = self.listed_style(old)?;
        let (name, protected) = (
            style.name.clone(),
            external(style) || style.name.eq_ignore_ascii_case(STANDARD),
        );
        check_name(new)?;
        if name == new {
            return Ok(());
        }
        if protected {
            return Err(DocumentError::ProtectedDimensionStyle(name));
        }
        let key = normalize_name(&name);
        if normalize_name(new) != key && self.cad().dim_styles.contains(new) {
            return Err(DocumentError::DimensionStyleExists(new.to_owned()));
        }
        let children: Vec<String> = self
            .cad()
            .dim_styles
            .iter()
            .filter(|s| child_of(&s.name, &name))
            .map(|s| s.name.clone())
            .collect();
        self.touch_structure();
        let named = |n: &str| normalize_name(n) == key;
        let affected: Vec<Handle> = self
            .cad()
            .entities()
            .filter(|e| style_of(e).is_some_and(named))
            .map(|e| e.common().handle)
            .collect();
        for h in &affected {
            match self.cad_mut().get_entity_mut(*h) {
                Some(EntityType::Dimension(d)) => d.base_mut().style_name = new.to_owned(),
                Some(EntityType::Leader(l)) => l.dimension_style = new.to_owned(),
                Some(EntityType::Tolerance(t)) => t.dimension_style_name = new.to_owned(),
                _ => {}
            }
        }
        let rename = |cad: &mut CadDocument, from: &str, to: &str| {
            cad.dim_styles
                .rename(from, to)
                .map_err(|e| DocumentError::Codec(e.to_string()))
        };
        rename(self.cad_mut(), &name, new)?;
        for child in children {
            let to = format!("{new}{}", &child[name.len()..]);
            rename(self.cad_mut(), &child, &to)?;
        }
        if named(&self.cad().header.current_dimstyle_name) {
            self.cad_mut().header.current_dimstyle_name = new.to_owned();
        }
        for h in affected {
            self.sync_entity(h.value());
        }
        self.note_document();
        Ok(())
    }

    /// Deletes dimension style `name` and its sub-styles, as the manager's
    /// Delete: "Standard", the current style, a style in use
    /// ([`Self::dimension_style_uses`]) and an external one are refused.
    /// An edit.
    pub fn delete_dimension_style(&mut self, name: &str) -> DocumentResult<()> {
        let style = self.listed_style(name)?;
        let name = style.name.clone();
        if external(style)
            || name.eq_ignore_ascii_case(STANDARD)
            || name == self.current_dimension_style()
        {
            return Err(DocumentError::ProtectedDimensionStyle(name));
        }
        if self.dimension_style_uses(&name) > 0 {
            return Err(DocumentError::DimensionStyleInUse(name));
        }
        let children: Vec<String> = self
            .cad()
            .dim_styles
            .iter()
            .filter(|s| child_of(&s.name, &name))
            .map(|s| s.name.clone())
            .collect();
        self.touch_structure();
        for child in children {
            self.cad_mut().dim_styles.remove(&child);
        }
        self.cad_mut().dim_styles.remove(&name);
        self.note_document();
        Ok(())
    }

    /// What style `name` draws on its samples, as the manager's preview
    /// shows it, with `settings` when given (the Modify dialog's values,
    /// not set yet): a shape with a horizontal, a vertical and an aligned
    /// dimension, an angle and a radius, drawn by the generator, the
    /// shape's own lines first. Sized to the style's text, so every
    /// style's preview is read alike.
    pub fn dimension_style_sample(
        &self,
        name: &str,
        settings: Option<&DimensionStyleSettings>,
    ) -> DocumentResult<DimensionStyleSample> {
        let style_name = self.listed_style(name)?.name.clone();
        // Sized by the style as set, so a value changed in the dialog shows.
        let set = DimensionStyle::resolve(self.cad(), &style_name, &[]);
        let text = set.text_height * set.factor();
        let style = self.previewed_style(&style_name, settings);
        let u = if text.is_finite() && text > 0.0 {
            text * SAMPLE_UNIT
        } else {
            10.0
        };
        let p = |x: f64, y: f64| Point2::new(x * u, y * u);
        let (a, b, c, d) = (p(0.0, 0.0)?, p(0.0, 3.0)?, p(3.0, 3.0)?, p(5.0, 0.0)?);
        let (center, radius) = (p(8.0, 1.5)?, 1.5 * u);
        let object = [
            Shape::Line(Line::new(a, b)?),
            Shape::Line(Line::new(b, c)?),
            Shape::Line(Line::new(c, d)?),
            Shape::Line(Line::new(d, a)?),
            Shape::Arc(Arc::new(center, radius, 0.0, std::f64::consts::PI)?),
        ];
        let mut sample = DimensionStyleSample::default();
        sample.pieces.extend(object.map(|shape| SamplePiece {
            part: SamplePart::Object,
            linetype: String::new(),
            shape,
        }));
        let linear = |first, second, location, aligned| DimensionSpec {
            aligned,
            first,
            second,
            location,
            rotation: 0.0,
            text: None,
            text_angle: None,
        };
        let mut dims = vec![
            self.dimension_of(&linear(b, c, p(1.5, 4.2)?, false))?,
            self.dimension_of(&DimensionSpec {
                rotation: std::f64::consts::FRAC_PI_2,
                ..linear(a, b, p(-1.2, 1.5)?, false)
            })?,
            self.dimension_of(&linear(c, d, p(5.2, 2.6)?, true))?,
            self.angular_dimension_of(&AngularDimensionSpec {
                measured: AngularMeasured::Points {
                    vertex: d,
                    first: c,
                    second: a,
                },
                location: p(3.1, 1.0)?,
                quadrant: None,
                text: None,
                text_angle: None,
            })?,
            self.radial_dimension_of(&RadialDimensionSpec {
                diameter: false,
                center,
                radius,
                location: p(9.6, 3.2)?,
                text: None,
                text_angle: None,
            })?,
        ];
        for dim in &mut dims {
            let base = dim.base_mut();
            base.style_name = style_name.clone();
            base.common.layer = "0".to_owned();
        }
        for dim in &dims {
            self.add_styled(&mut sample, dim, &style);
        }
        Ok(sample)
    }
}

#[cfg(test)]
#[path = "dimension_styles_tests.rs"]
mod tests;
