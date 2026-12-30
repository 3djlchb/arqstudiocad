//! The page model space is plotted on (ADR 0074 D5, delivery 7), kept as
//! AutoCAD keeps it: the page setup of the layout called Model.
//!
//! It is read and written apart from a sheet's. The paper of a sheet is the
//! sheet, so its page says how large it is and where; model space has no
//! paper on it, its limits are the drawing's own, and its scale is how much
//! of a real thing a millimetre of paper is.

use acadrust::objects::{Layout as CodecLayout, ObjectType, PlotSettings};
use arq_geometry::Bounds2;

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{Layout, base_unit, read_layout, turned_page};
use crate::page_setups::{GivenSetup, as_layout, check_given, check_setup_name, same};
use crate::plot_options::PlotOptions;
use crate::plot_placing::{
    CUSTOM, EXTENTS, ONE_TO_ONE, PlotArea, PlotOffset, PlotPlacing, PlotScale, TO_FIT, WINDOW,
    put_options, stored_margins, window_of,
};
use crate::sheets::{give_first_page, paper_name_of};

/// What the screen shows is plotted (code 74).
const DISPLAY: i16 = 0;
/// What the layout of model space is called, in every language.
const MODEL: &str = "Model";

impl Document {
    /// Model space as a layout: what its page says of how it is plotted,
    /// its unit as long as the drawing's, and no paper on it. One without a
    /// page yet is plotted whole, as large as fits, in the middle.
    pub fn model_layout(&self) -> Layout {
        let unit = self.millimetres_per_unit();
        match self.codec_model() {
            Some(layout) => read_model(layout, self.plot_options(layout), unit),
            None => read_model(&CodecLayout::new(MODEL), PlotOptions::default(), unit),
        }
    }

    fn codec_model(&self) -> Option<&CodecLayout> {
        let block = self.cad().block_records.get("*Model_Space")?.handle;
        self.cad().objects.values().find_map(|object| match object {
            ObjectType::Layout(l) if l.block_record == block || l.name == MODEL => Some(&**l),
            _ => None,
        })
    }

    /// Gives model space a page: its paper, its table, its options and what
    /// of it is plotted. Its window is measured as the file does. Refused
    /// for one that cannot be.
    pub fn set_model_page(&mut self, given: &GivenSetup) -> DocumentResult<()> {
        check_given(given)?;
        let (unit, inches) = (self.millimetres_per_unit(), self.imperial());
        let model = self.codec_model().ok_or_else(|| {
            DocumentError::UnsupportedOperation("the drawing says no page of model space".into())
        })?;
        let handle = model.handle;
        let before = read_model(model, self.plot_options(model), unit).page;
        self.touch_structure();
        self.note_document();
        if let Some(layout) = self.codec_layout_mut(handle.value()) {
            put_model(layout, given, unit, inches);
        }
        self.put_plot_transparency(handle, given.options.transparency)?;
        // One with a name is what its name says, or has none.
        if self.model_layout().page != before
            && let Some(layout) = self.codec_layout_mut(handle.value())
        {
            layout.plot_page_name.clear();
        }
        Ok(())
    }

    /// The drawing's page setups for model space, by their names.
    pub fn model_page_setups(&self) -> Vec<Layout> {
        let unit = self.millimetres_per_unit();
        let mut found: Vec<Layout> = self
            .codec_setups()
            .filter(|(_, setup)| setup.flags.model_type)
            .map(|(name, setup)| {
                let mut layout = as_layout(setup);
                name.clone_into(&mut layout.name);
                read_model(&layout, self.plot_options(&layout), unit)
            })
            .collect();
        found.sort_by_cached_key(|setup| setup.name.to_lowercase());
        found
    }

    /// Keeps a page setup for model space called `name`, in the place of
    /// the one there is by it. Refused for a name that is a sheet's or
    /// cannot be, and for a page that is not one.
    pub fn put_model_page_setup(&mut self, name: &str, given: &GivenSetup) -> DocumentResult<()> {
        let name = name.trim();
        check_setup_name(name)?;
        check_given(given)?;
        let kept: Option<PlotSettings> = self.codec_setup(name).cloned();
        if kept.as_ref().is_some_and(|kept| !kept.flags.model_type) {
            return Err(DocumentError::UnsupportedOperation(format!(
                "{name:?} is the name of a page setup for sheets"
            )));
        }
        let (unit, inches) = (self.millimetres_per_unit(), self.imperial());
        self.touch_structure();
        self.note_document();
        let mut layout = kept
            .as_ref()
            .map_or_else(|| CodecLayout::new(name), as_layout);
        put_model(&mut layout, given, unit, inches);
        layout.plot_flags.model_type = true;
        name.clone_into(&mut layout.plot_page_name);
        layout.handle = match &kept {
            Some(kept) => kept.handle,
            None => self.cad_mut().allocate_handle(),
        };
        let handle = layout.handle;
        self.put_codec_setup(name, &layout, kept.as_ref().map(|_| name));
        self.put_plot_transparency(handle, given.options.transparency)
    }

    /// Whether `name` is a page setup's, of a sheet or of model space.
    pub fn has_page_setup(&self, name: &str) -> bool {
        self.codec_setups().any(|(each, _)| same(each, name))
    }
}

/// The page of model space, a unit of it being `unit` millimetres.
fn read_model(layout: &CodecLayout, options: PlotOptions, unit: f64) -> Layout {
    let mut read = read_layout(layout, options);
    // Its limits are the drawing's: they say nothing of the paper.
    let (size, margins) = turned_page(layout, layout.plot_rotation);
    read.model = true;
    let page = &mut read.page;
    page.size = page.size.map(|_| size);
    page.margins = margins;
    page.paper = None;
    page.unit = unit;
    page.placing = if page.size.is_some() {
        read_model_placing(layout, unit)
    } else {
        // Nobody said how: with its lineweights and its styles.
        page.options = PlotOptions::default();
        PlotPlacing {
            area: PlotArea::Extents,
            scale: PlotScale::Fit,
            offset: PlotOffset::Centred,
            ..PlotPlacing::default()
        }
    };
    read
}

fn read_model_placing(layout: &CodecLayout, unit: f64) -> PlotPlacing {
    let flags = &layout.plot_flags;
    let ratio = layout.plot_scale_numerator / layout.plot_scale_denominator;
    let ratio = ratio * base_unit(layout) / unit;
    let fits = flags.use_standard_scale && layout.plot_scale_type == TO_FIT;
    let window: Option<Bounds2> = window_of(layout).filter(|_| layout.plot_type == WINDOW);
    let area = match (layout.plot_type, window) {
        (_, Some(window)) => PlotArea::Window(window),
        (DISPLAY, _) => PlotArea::Display,
        _ => PlotArea::Extents,
    };
    PlotPlacing {
        area,
        other_area: area == PlotArea::Extents && layout.plot_type != EXTENTS,
        scale: if fits || !(ratio.is_finite() && ratio > 0.0) {
            PlotScale::Fit
        } else {
            PlotScale::Ratio(ratio)
        },
        offset: if flags.plot_centered {
            PlotOffset::Centred
        } else {
            PlotOffset::At(layout.plot_origin_x, layout.plot_origin_y)
        },
        upside_down: matches!(layout.plot_rotation, 2 | 3),
    }
}

/// Writes `given` in the page of model space, whose limits stay.
fn put_model(layout: &mut CodecLayout, given: &GivenSetup, unit: f64, inches: bool) {
    layout.raw_plot_settings_codes = None;
    let first = !(layout.paper_width > 0.0 && layout.paper_height > 0.0);
    if first {
        give_first_page(layout, inches);
        layout.plot_flags.model_type = true;
    }
    let (width, height) = given.page.size;
    let turned = width > height;
    let upright = (width.min(height), width.max(height));
    (layout.paper_width, layout.paper_height) = upright;
    layout.plot_rotation = i16::from(turned) + 2 * i16::from(given.placing.upside_down);
    [
        layout.plot_margin_left,
        layout.plot_margin_bottom,
        layout.plot_margin_right,
        layout.plot_margin_top,
    ] = stored_margins(layout.plot_rotation, given.page.margins);
    layout.paper_size = paper_name_of(given.page.size);
    given
        .plot_styles
        .trim()
        .clone_into(&mut layout.plot_style_sheet);
    put_options(layout, given.options);
    if let Some(shown) = given.shown {
        layout.plot_flags.show_plot_styles = shown;
    }
    put_model_placing(layout, &given.placing, unit, first);
}

fn put_model_placing(layout: &mut CodecLayout, placing: &PlotPlacing, unit: f64, first: bool) {
    match placing.scale {
        PlotScale::Fit => layout.plot_scale_type = TO_FIT,
        PlotScale::Ratio(ratio) => {
            // One of the two is 1, as people write scales.
            let ratio = ratio * unit / base_unit(layout);
            let (paper, drawing) = if ratio >= 1.0 {
                (ratio, 1.0)
            } else {
                (1.0, 1.0 / ratio)
            };
            (layout.plot_scale_numerator, layout.plot_scale_denominator) = (paper, drawing);
            layout.plot_scale_factor = ratio;
            layout.plot_scale_type = if ratio == 1.0 { ONE_TO_ONE } else { CUSTOM };
        }
    }
    layout.plot_flags.use_standard_scale = layout.plot_scale_type != CUSTOM;
    let other = !matches!(layout.plot_type, EXTENTS | DISPLAY | WINDOW);
    match placing.area {
        PlotArea::Window(window) => {
            layout.plot_type = WINDOW;
            (layout.plot_window_min_x, layout.plot_window_min_y) =
                (window.min().x(), window.min().y());
            (layout.plot_window_max_x, layout.plot_window_max_y) =
                (window.max().x(), window.max().y());
        }
        PlotArea::Display => layout.plot_type = DISPLAY,
        // One we do not offer, said as the extents, stays what it was.
        PlotArea::Extents if other && !first => {}
        PlotArea::Extents | PlotArea::Layout => layout.plot_type = EXTENTS,
    }
    (layout.plot_origin_x, layout.plot_origin_y) = match placing.offset {
        PlotOffset::Centred => (0.0, 0.0),
        PlotOffset::At(x, y) => (x, y),
    };
    layout.plot_flags.plot_centered = placing.offset == PlotOffset::Centred;
}

#[cfg(test)]
#[path = "model_page_tests.rs"]
mod tests;
