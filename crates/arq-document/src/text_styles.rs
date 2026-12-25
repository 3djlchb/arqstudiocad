//! Text styles (ADR 0061 D4): the drawing's STYLE table, managed as
//! AutoCAD's Text Style dialog manages it: listed, made, changed, renamed,
//! deleted and made current. Each is an edit, one undo step.
//!
//! What a change reaches is AutoCAD's (maintainer, 2026-12-21): a text
//! names its style, so a new font reaches every text of the style; the
//! height, width factor and oblique angle are copied into a single-line
//! text when it is made, so a change to them reaches only the texts made
//! after it. A text drawn today is drawn in the built-in stroke font
//! (ADR 0022); the font is kept for the drawing's own fonts (04.7).
//!
//! The table's unnamed entries, the shape files that complex linetypes
//! load, are not styles and are not listed.

use acadrust::EntityType;
use acadrust::objects::ObjectType;
use acadrust::tables::{TextStyle as CodecStyle, normalize_name};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layers::validate_name;

/// The style every drawing has, which cannot be renamed or deleted.
pub const STANDARD: &str = "Standard";

/// The narrowest and widest width factor a style may have, as AutoCAD's.
pub const WIDTH_FACTOR_RANGE: (f64, f64) = (0.01, 100.0);

/// The steepest oblique angle a style may have, either way: 85°, as
/// AutoCAD's.
pub const MAX_OBLIQUE: f64 = 85.0 * std::f64::consts::PI / 180.0;

/// A text style, as the drawing keeps it.
#[derive(Clone, Debug, PartialEq)]
pub struct TextStyle {
    /// Its name, as the drawing spells it.
    pub name: String,
    /// Its font's file: a TrueType file (`arial.ttf`) or an SHX font
    /// (`romans.shx`, or `txt` without extension).
    pub font_file: String,
    /// A TrueType font's family name (`Arial`); empty for an SHX font.
    pub font_family: String,
    /// The SHX big font for Asian languages; empty for none.
    pub big_font_file: String,
    /// The fixed text height; 0 asks for one each time, as AutoCAD.
    pub height: f64,
    /// How wide its letters are drawn: 1 as designed.
    pub width_factor: f64,
    /// How far its letters lean, in radians; positive to the right.
    pub oblique: f64,
    /// Annotative: its texts are drawn at paper size for each scale.
    pub annotative: bool,
    /// Drawn backwards: kept as the file holds it, not changed here yet.
    pub backwards: bool,
    /// Drawn upside down: kept, not changed here yet.
    pub upside_down: bool,
    /// Drawn vertically: kept, not changed here yet.
    pub vertical: bool,
    /// Kept from an external reference: shown, never changed.
    pub external: bool,
}

impl TextStyle {
    /// What STYLE may set is within AutoCAD's limits: a font, a height of
    /// 0 or more, a width factor in [`WIDTH_FACTOR_RANGE`], an oblique
    /// angle within [`MAX_OBLIQUE`].
    fn check(&self) -> DocumentResult<()> {
        if self.font_file.trim().is_empty() {
            return Err(DocumentError::InvalidText("a text style needs a font"));
        }
        if !(self.height.is_finite() && self.height >= 0.0) {
            return Err(DocumentError::InvalidText(
                "a text style's height is 0 or more",
            ));
        }
        let (low, high) = WIDTH_FACTOR_RANGE;
        if !(self.width_factor.is_finite() && (low..=high).contains(&self.width_factor)) {
            return Err(DocumentError::InvalidText(
                "a text style's width factor is from 0.01 to 100",
            ));
        }
        if !(self.oblique.is_finite() && self.oblique.abs() <= MAX_OBLIQUE + 1e-12) {
            return Err(DocumentError::InvalidText(
                "a text style's oblique angle is from -85° to 85°",
            ));
        }
        Ok(())
    }
}

fn read(style: &CodecStyle) -> TextStyle {
    TextStyle {
        name: style.name.clone(),
        font_file: style.font_file.clone(),
        font_family: style.true_type_font.clone(),
        big_font_file: style.big_font_file.clone(),
        height: style.height,
        width_factor: style.width_factor,
        oblique: style.oblique_angle,
        annotative: style.annotative,
        backwards: style.flags.backward,
        upside_down: style.flags.upside_down,
        vertical: style.is_vertical,
        external: style.xref_dependent || style.name.contains('|'),
    }
}

/// Whether a table entry is a style, not a shape file a linetype loads.
fn listed(style: &CodecStyle) -> bool {
    !style.is_shape_file && !style.name.is_empty()
}

/// The style name a text-like entity holds, if it holds one.
fn style_of(e: &EntityType) -> Option<&str> {
    match e {
        EntityType::Text(t) => Some(&t.style),
        EntityType::MText(t) => Some(&t.style),
        EntityType::AttributeDefinition(d) => Some(&d.text_style),
        _ => None,
    }
}

impl Document {
    /// The drawing's text styles, by name, ignoring case.
    pub fn text_styles(&self) -> Vec<TextStyle> {
        let mut styles: Vec<TextStyle> = self
            .cad()
            .text_styles
            .iter()
            .filter(|s| listed(s))
            .map(read)
            .collect();
        styles.sort_by_key(|s| s.name.to_lowercase());
        styles
    }

    /// The text style called `name`, ignoring case.
    pub fn text_style(&self, name: &str) -> Option<TextStyle> {
        self.cad()
            .text_styles
            .get(name)
            .filter(|s| listed(s))
            .map(read)
    }

    /// The current text style (TEXTSTYLE), as the table spells it, or
    /// "Standard" when the drawing lacks it.
    pub fn current_text_style(&self) -> String {
        let wanted = &self.cad().header.current_text_style_name;
        self.text_style(wanted)
            .map_or_else(|| STANDARD.to_owned(), |s| s.name)
    }

    /// Makes `name` the current text style (TEXTSTYLE): new texts take
    /// it. An edit.
    pub fn set_current_text_style(&mut self, name: &str) -> DocumentResult<()> {
        let (name, handle) = self
            .cad()
            .text_styles
            .get(name)
            .filter(|s| listed(s))
            .map(|s| (s.name.clone(), s.handle))
            .ok_or_else(|| DocumentError::TextStyleNotFound(name.to_owned()))?;
        let header = &self.cad().header;
        if header.current_text_style_name == name && header.current_text_style_handle == handle {
            return Ok(());
        }
        self.touch_structure();
        let header = &mut self.cad_mut().header;
        // DWG keeps it by its table entry, DXF by its name: both.
        header.current_text_style_name = name;
        header.current_text_style_handle = handle;
        self.note_document();
        Ok(())
    }

    /// Makes text style `name`, a copy of style `like`'s settings, or
    /// AutoCAD's defaults (`txt`, variable height, width 1, upright)
    /// without one, as the dialog's New does. An edit.
    pub fn create_text_style(&mut self, name: &str, like: Option<&str>) -> DocumentResult<()> {
        validate_name(name)?;
        if self.cad().text_styles.contains(name) {
            return Err(DocumentError::TextStyleExists(name.to_owned()));
        }
        let mut style = match like {
            Some(source) => self
                .cad()
                .text_styles
                .get(source)
                .filter(|s| listed(s))
                .cloned()
                .ok_or_else(|| DocumentError::TextStyleNotFound(source.to_owned()))?,
            None => CodecStyle::new(name),
        };
        style.name = name.to_owned();
        style.xref_dependent = false;
        style.xref_block_record_handle = acadrust::Handle::NULL;
        self.touch_structure();
        style.handle = self.cad_mut().allocate_handle();
        self.cad_mut()
            .text_styles
            .add(style)
            .map_err(|e| DocumentError::Codec(e.to_string()))?;
        self.note_document();
        Ok(())
    }

    /// Sets text style `name`'s font, height, width factor, oblique angle
    /// and Annotative from `settings` (its name, orientation and origin
    /// are not read), as the dialog's Apply does. An edit; a style from an
    /// external reference is refused.
    pub fn set_text_style(&mut self, name: &str, settings: &TextStyle) -> DocumentResult<()> {
        let now = self
            .text_style(name)
            .ok_or_else(|| DocumentError::TextStyleNotFound(name.to_owned()))?;
        if now.external {
            return Err(DocumentError::ProtectedTextStyle(now.name));
        }
        settings.check()?;
        let wanted = TextStyle {
            name: now.name.clone(),
            backwards: now.backwards,
            upside_down: now.upside_down,
            vertical: now.vertical,
            external: now.external,
            font_file: settings.font_file.trim().to_owned(),
            font_family: settings.font_family.trim().to_owned(),
            ..settings.clone()
        };
        if wanted == now {
            return Ok(());
        }
        self.touch_structure();
        if let Some(style) = self.cad_mut().text_styles.get_mut(&now.name) {
            style.font_file = wanted.font_file;
            style.true_type_font = wanted.font_family;
            style.big_font_file = wanted.big_font_file;
            style.height = wanted.height;
            style.width_factor = wanted.width_factor;
            style.oblique_angle = wanted.oblique;
            style.annotative = wanted.annotative;
            if wanted.height > 0.0 {
                style.last_height = wanted.height;
            }
        }
        self.note_document();
        Ok(())
    }

    /// Renames text style `old` to `new`, and the texts, multiline texts
    /// and attributes that name it with it; only the case may change, too.
    /// "Standard" and external styles are refused. An edit.
    pub fn rename_text_style(&mut self, old: &str, new: &str) -> DocumentResult<()> {
        let style = self
            .text_style(old)
            .ok_or_else(|| DocumentError::TextStyleNotFound(old.to_owned()))?;
        validate_name(new)?;
        if style.name == new {
            return Ok(());
        }
        if style.external || style.name.eq_ignore_ascii_case(STANDARD) {
            return Err(DocumentError::ProtectedTextStyle(style.name));
        }
        let key = normalize_name(&style.name);
        if normalize_name(new) != key && self.cad().text_styles.contains(new) {
            return Err(DocumentError::TextStyleExists(new.to_owned()));
        }
        self.touch_structure();
        let named = |n: &str| normalize_name(n) == key;
        let affected: Vec<acadrust::Handle> = self
            .cad()
            .entities()
            .filter(|e| {
                style_of(e).is_some_and(named)
                    || matches!(e, EntityType::Insert(i)
                        if i.attributes.iter().any(|a| named(&a.text_style)))
            })
            .map(|e| e.common().handle)
            .collect();
        for h in &affected {
            if let Some(e) = self.cad_mut().get_entity_mut(*h) {
                match e {
                    EntityType::Text(t) => t.style = new.to_owned(),
                    EntityType::MText(t) => t.style = new.to_owned(),
                    EntityType::AttributeDefinition(d) => d.text_style = new.to_owned(),
                    EntityType::Insert(i) => {
                        for a in i.attributes.iter_mut().filter(|a| named(&a.text_style)) {
                            a.text_style = new.to_owned();
                        }
                    }
                    _ => {}
                }
            }
        }
        self.cad_mut()
            .text_styles
            .rename(&style.name, new)
            .map_err(|e| DocumentError::Codec(e.to_string()))?;
        // The table styles below R2010, and every DXF, name it too.
        for object in self.cad_mut().objects.values_mut() {
            let ObjectType::TableStyle(own) = object else {
                continue;
            };
            let mut found = false;
            for row in [
                &mut own.title_row_style,
                &mut own.header_row_style,
                &mut own.data_row_style,
            ] {
                if named(&row.text_style_name) {
                    new.clone_into(&mut row.text_style_name);
                    found = true;
                }
            }
            if found {
                own.raw_dxf_codes = None;
            }
        }
        if named(&self.cad().header.current_text_style_name) {
            self.cad_mut().header.current_text_style_name = new.to_owned();
        }
        for h in affected {
            self.sync_entity(h.value());
        }
        self.note_document();
        Ok(())
    }

    /// Whether text style `name` is used: by a text, multiline text or
    /// attribute anywhere in the drawing, blocks included, or by a
    /// dimension style or a table style.
    pub fn text_style_in_use(&self, name: &str) -> bool {
        let Some(style) = self.cad().text_styles.get(name) else {
            return false;
        };
        let key = normalize_name(&style.name);
        let handle = style.handle;
        let named = |n: &str| normalize_name(n) == key;
        self.cad().entities().any(|e| {
            style_of(e).is_some_and(named)
                || matches!(e, EntityType::Insert(i)
                    if i.attributes.iter().any(|a| named(&a.text_style)))
        }) || (handle.is_valid()
            && self
                .cad()
                .dim_styles
                .iter()
                .any(|d| d.dimtxsty_handle == handle))
            || self.in_table_styles(handle)
    }

    /// Deletes text style `name`, as the dialog's Delete: "Standard", the
    /// current style, a style in use ([`Self::text_style_in_use`]) and an
    /// external one are refused. An edit.
    pub fn delete_text_style(&mut self, name: &str) -> DocumentResult<()> {
        let style = self
            .text_style(name)
            .ok_or_else(|| DocumentError::TextStyleNotFound(name.to_owned()))?;
        if style.external
            || style.name.eq_ignore_ascii_case(STANDARD)
            || style.name == self.current_text_style()
        {
            return Err(DocumentError::ProtectedTextStyle(style.name));
        }
        if self.text_style_in_use(&style.name) {
            return Err(DocumentError::TextStyleInUse(style.name));
        }
        self.touch_structure();
        self.cad_mut().text_styles.remove(&style.name);
        self.note_document();
        Ok(())
    }

    /// Gives a new single-line text the current style's width factor and
    /// oblique angle, as AutoCAD copies them into it when it is made.
    pub(crate) fn styled_text(&self, mut e: EntityType) -> EntityType {
        if let EntityType::Text(t) = &mut e
            && let Some(style) = self.text_style(&t.style)
        {
            t.width_factor = style.width_factor;
            t.oblique_angle = style.oblique;
        }
        e
    }
}

#[cfg(test)]
#[path = "text_styles_tests.rs"]
mod tests;
