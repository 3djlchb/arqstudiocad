//! Page setups with a name (ADR 0074 D11): a paper and how it is plotted,
//! kept in the drawing for any of its sheets, as AutoCAD keeps them: a
//! PLOTSETTINGS object each, in a dictionary of their own.
//!
//! A sheet that uses one has a copy of it, and its name: a program that
//! knows nothing of names plots the sheet the same. Changing the one with
//! the name changes the sheets that use it; changing a sheet of its own
//! has it use none.

use acadrust::Handle;
use acadrust::objects::{
    Dictionary, Layout as CodecLayout, ObjectType, PaperMargin, PlotPaperUnits, PlotRotation,
    PlotSettings, PlotType, PlotWindow, ScaledType, ShadePlotMode, ShadePlotResolutionLevel,
};

use crate::document::Document;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{Layout, LayoutId, base_unit, read_layout, turned_page};
use crate::plot_options::PlotOptions;
use crate::plot_placing::{PlotPlacing, WINDOW, put_options, put_placing};
use crate::sheets::{PageSetup, check_page, check_table_name, give_first_page, put_page};

/// Their dictionary, among the drawing's.
const LIST: &str = "ACAD_PLOTSETTINGS";
/// The characters one's name cannot have, as any of the drawing's names.
const FORBIDDEN: [char; 13] = [
    '<', '>', '/', '\\', '"', ':', ';', '?', '*', '|', ',', '=', '`',
];
const LONGEST_NAME: usize = 255;
/// How far from the size of the paper, in millimetres, a window is as large.
const WHOLE: f64 = 0.5;

/// A paper and how it is plotted.
#[derive(Clone, Debug, PartialEq)]
pub struct GivenSetup {
    /// The paper, as it is seen.
    pub page: PageSetup,
    /// The plot style table, by its file's name; empty, none.
    pub plot_styles: String,
    /// The boxes of its options.
    pub options: PlotOptions,
    /// What of the sheet, how large and where.
    pub placing: PlotPlacing,
    /// Whether the sheet is seen with the table while it is worked on; left
    /// as it is without an answer.
    pub shown: Option<bool>,
}

impl Document {
    /// The drawing's page setups for sheets, by their names, each as a
    /// layout with its page and nothing on it. Those for model space are
    /// apart ([`model_page_setups`](Self::model_page_setups)).
    pub fn page_setups(&self) -> Vec<Layout> {
        let mut found: Vec<Layout> = self
            .codec_setups()
            .filter(|(_, setup)| !setup.flags.model_type)
            .map(|(name, setup)| self.read_setup(name, setup))
            .collect();
        found.sort_by_cached_key(|setup| setup.name.to_lowercase());
        found
    }

    fn read_setup(&self, name: &str, setup: &PlotSettings) -> Layout {
        let mut layout = as_layout(setup);
        name.clone_into(&mut layout.name);
        read_layout(&layout, self.plot_options(&layout))
    }

    pub(crate) fn codec_setups(&self) -> impl Iterator<Item = (&str, &PlotSettings)> {
        let cad = self.cad();
        let list = self
            .setups_dictionary()
            .and_then(|list| match cad.objects.get(&list) {
                Some(ObjectType::Dictionary(list)) => Some(&list.entries),
                _ => None,
            });
        list.into_iter()
            .flatten()
            .filter_map(|(name, handle)| match cad.objects.get(handle) {
                Some(ObjectType::PlotSettings(setup)) => Some((name.as_str(), &**setup)),
                _ => None,
            })
    }

    pub(crate) fn codec_setup(&self, name: &str) -> Option<&PlotSettings> {
        self.codec_setups()
            .find(|(each, _)| same(each, name))
            .map(|(_, setup)| setup)
    }

    fn setups_dictionary(&self) -> Option<Handle> {
        let cad = self.cad();
        match cad.objects.get(&cad.header.named_objects_dict_handle) {
            Some(ObjectType::Dictionary(root)) => root.get(LIST),
            _ => None,
        }
    }

    /// Keeps a page setup called `name`; `instead_of` another, it changes
    /// that one, whatever else it says staying, and the sheets that use it.
    /// Refused for a name that is another's or cannot be, and for a page
    /// that is not one.
    pub fn put_page_setup(
        &mut self,
        name: &str,
        given: &GivenSetup,
        instead_of: Option<&str>,
    ) -> DocumentResult<()> {
        let name = name.trim();
        check_setup_name(name)?;
        check_given(given)?;
        let kept = match instead_of {
            Some(old) => Some(self.codec_setup(old).ok_or_else(|| no_setup(old))?.clone()),
            None => None,
        };
        let another = instead_of.is_none_or(|old| !same(old, name));
        if another && self.codec_setup(name).is_some() {
            return Err(DocumentError::UnsupportedOperation(format!(
                "{name:?} is the name of another page setup"
            )));
        }
        self.touch_structure();
        self.note_document();
        let mut layout = kept.as_ref().map_or_else(
            || {
                let mut made = CodecLayout::new(name);
                give_first_page(&mut made, self.imperial());
                made
            },
            as_layout,
        );
        put_given(&mut layout, given);
        name.clone_into(&mut layout.plot_page_name);
        let handle = match kept {
            Some(kept) => kept.handle,
            None => self.cad_mut().allocate_handle(),
        };
        layout.handle = handle;
        self.put_codec_setup(name, &layout, instead_of);
        self.put_plot_transparency(handle, given.options.transparency)?;
        if let Some(old) = instead_of {
            let users = self.sheets_with_setup(old);
            self.use_page_setup(&users, name)?;
        }
        Ok(())
    }

    /// Writes `layout`'s page setup in the list as `name`, in the place of
    /// `instead_of`.
    pub(crate) fn put_codec_setup(
        &mut self,
        name: &str,
        layout: &CodecLayout,
        instead_of: Option<&str>,
    ) {
        let list = self.ensure_setups_dictionary();
        let cad = self.cad_mut();
        let mut setup = match cad.objects.get(&layout.handle) {
            Some(ObjectType::PlotSettings(kept)) => PlotSettings::clone(kept),
            _ => PlotSettings::new(name),
        };
        put_in(layout, &mut setup);
        setup.owner = list;
        if !setup.reactors.contains(&list) {
            setup.reactors.push(list);
        }
        cad.objects
            .insert(layout.handle, ObjectType::PlotSettings(Box::new(setup)));
        if let Some(ObjectType::Dictionary(list)) = cad.objects.get_mut(&list) {
            list.entries
                .retain(|(each, _)| !instead_of.is_some_and(|old| same(each, old)));
            list.add_entry(name, layout.handle);
        }
    }

    fn ensure_setups_dictionary(&mut self) -> Handle {
        let found = self.setups_dictionary();
        let cad = self.cad_mut();
        if let Some(found) = found
            && matches!(cad.objects.get(&found), Some(ObjectType::Dictionary(_)))
        {
            return found;
        }
        let root = cad.header.named_objects_dict_handle;
        let handle = cad.allocate_handle();
        let mut list = Dictionary::new();
        (list.handle, list.owner) = (handle, root);
        cad.objects.insert(handle, ObjectType::Dictionary(list));
        if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&root) {
            d.entries.retain(|(k, _)| !k.eq_ignore_ascii_case(LIST));
            d.add_entry(LIST, handle);
        }
        cad.header.acad_plotsettings_dict_handle = handle;
        handle
    }

    /// The sheets that use the page setup `name`.
    pub fn sheets_with_setup(&self, name: &str) -> Vec<LayoutId> {
        self.layouts()
            .into_iter()
            .filter(|layout| same(&layout.page.setup, name))
            .map(|layout| layout.id)
            .collect()
    }

    /// Gives `layouts` the page setup `name`: its paper, its table, its
    /// options and what it plots. Without a name they stay as they are, using
    /// none. Refused when there is none called so.
    pub fn use_page_setup(&mut self, layouts: &[LayoutId], name: &str) -> DocumentResult<()> {
        if name.trim().is_empty() {
            return self.change_plotting(layouts, |layout| layout.plot_page_name.clear());
        }
        let setup = self.codec_setup(name).ok_or_else(|| no_setup(name))?;
        let (setup, name) = (setup.clone(), setup.page_name.clone());
        let page = self.read_setup(&name, &setup).page;
        let Some(size) = page.size else {
            return Err(DocumentError::UnsupportedOperation(format!(
                "the page setup {name:?} says no paper"
            )));
        };
        let given = GivenSetup {
            page: PageSetup {
                size,
                margins: page.margins,
            },
            plot_styles: page.plot_styles,
            options: page.options,
            placing: page.placing,
            shown: Some(page.plot_styles_shown),
        };
        self.change_setup(layouts, &given)?;
        // What we do not offer goes with it as it is, and its name.
        self.change_plotting(layouts, |layout| {
            name.clone_into(&mut layout.plot_page_name);
            layout.plot_printer_name.clone_from(&setup.printer_name);
            layout.paper_size.clone_from(&setup.paper_size);
            layout.shade_plot_mode = setup.shade_plot_mode as i16;
            layout.shade_plot_resolution = setup.shade_plot_resolution as i16;
            layout.shade_plot_dpi = setup.shade_plot_dpi;
            layout.visual_style_handle = setup.visual_style_handle;
        })
    }

    /// Gives `layouts` a page of their own, all of them or none.
    pub fn change_setup(&mut self, layouts: &[LayoutId], given: &GivenSetup) -> DocumentResult<()> {
        check_given(given)?;
        for id in layouts {
            self.layout(*id).ok_or(DocumentError::LayoutNotFound(*id))?;
        }
        for id in layouts {
            self.set_page(*id, given.page)?;
            self.set_plot_setup(*id, &given.plot_styles, given.options, Some(&given.placing))?;
            if let Some(shown) = given.shown {
                self.show_plot_styles(*id, shown)?;
            }
        }
        Ok(())
    }

    /// The layout `id` as [`change_setup`](Self::change_setup) would leave
    /// it, which changes nothing: to see it before.
    pub fn layout_with(&self, id: LayoutId, given: &GivenSetup) -> DocumentResult<Layout> {
        check_given(given)?;
        let Some(ObjectType::Layout(layout)) = self.cad().objects.get(&Handle::new(id)) else {
            return Err(DocumentError::LayoutNotFound(id));
        };
        let mut layout = CodecLayout::clone(layout);
        if self
            .layout(id)
            .ok_or(DocumentError::LayoutNotFound(id))?
            .page
            .size
            .is_none()
        {
            give_first_page(&mut layout, self.imperial());
        }
        put_given(&mut layout, given);
        Ok(read_layout(&layout, given.options))
    }

    /// Removes the page setup `name`. The sheets that use it stay as they
    /// are, using none.
    pub fn remove_page_setup(&mut self, name: &str) -> DocumentResult<()> {
        let handle = self.codec_setup(name).ok_or_else(|| no_setup(name))?.handle;
        let users = self.sheets_with_setup(name);
        // That notes the change, whoever uses it.
        self.change_plotting(&users, |layout| layout.plot_page_name.clear())?;
        let list = self.setups_dictionary();
        let cad = self.cad_mut();
        if let Some(ObjectType::Dictionary(list)) = list.and_then(|h| cad.objects.get_mut(&h)) {
            list.entries.retain(|(_, each)| *each != handle);
        }
        cad.objects.remove(&handle);
        Ok(())
    }

    /// Brings the page setups `names` of `source`, one whose name is taken
    /// with a number after it; what each is called here.
    pub fn bring_page_setups(
        &mut self,
        source: &Document,
        names: &[&str],
    ) -> DocumentResult<Vec<String>> {
        let found = names
            .iter()
            .map(|name| {
                let setup = source.codec_setup(name).ok_or_else(|| no_setup(name))?;
                let said = source.plot_options(&as_layout(setup)).transparency;
                Ok((setup.clone(), said))
            })
            .collect::<DocumentResult<Vec<_>>>()?;
        self.touch_structure();
        self.note_document();
        let mut brought = Vec::with_capacity(found.len());
        for (mut setup, transparency) in found {
            let name = self.free_setup_name(&setup.page_name);
            let handle = self.cad_mut().allocate_handle();
            (setup.handle, setup.reactors) = (handle, Vec::new());
            // What it names in its own drawing.
            setup.xdictionary_handle = None;
            setup.plot_view_handle = Handle::NULL;
            setup.visual_style_handle = Handle::NULL;
            let mut layout = as_layout(&setup);
            name.clone_into(&mut layout.plot_page_name);
            self.put_codec_setup(&name, &layout, None);
            self.put_plot_transparency(handle, transparency)?;
            brought.push(name);
        }
        Ok(brought)
    }

    /// `name`, with a number after it when it is another's.
    pub fn free_setup_name(&self, name: &str) -> String {
        let mut names = std::iter::once(name.to_owned())
            .chain((2u32..).map(|number| format!("{name} ({number})")));
        names
            .find(|each| self.codec_setup(each).is_none())
            .unwrap_or_else(|| name.to_owned())
    }
}

/// Whether two names are the same one, as the drawing compares them.
pub(crate) fn same(a: &str, b: &str) -> bool {
    a.to_lowercase() == b.to_lowercase()
}

fn no_setup(name: &str) -> DocumentError {
    DocumentError::UnsupportedOperation(format!("there is no page setup {name:?}"))
}

pub(crate) fn check_setup_name(name: &str) -> DocumentResult<()> {
    if name.is_empty()
        || name.chars().count() > LONGEST_NAME
        || name.contains(|c: char| c.is_control() || FORBIDDEN.contains(&c))
    {
        return Err(DocumentError::UnsupportedOperation(format!(
            "{name:?} cannot be the name of a page setup"
        )));
    }
    Ok(())
}

pub(crate) fn check_given(given: &GivenSetup) -> DocumentResult<()> {
    check_page(given.page)?;
    check_table_name(given.plot_styles.trim())?;
    given.placing.check()
}

/// Writes `given` in the page of `layout`.
fn put_given(layout: &mut CodecLayout, given: &GivenSetup) {
    let before = read_layout(layout, given.options);
    put_page(layout, &before, given.page);
    given
        .plot_styles
        .trim()
        .clone_into(&mut layout.plot_style_sheet);
    put_options(layout, given.options);
    if let Some(shown) = given.shown {
        layout.plot_flags.show_plot_styles = shown;
    }
    let page = read_layout(layout, given.options).page;
    if given.placing != page.placing {
        put_placing(layout, &page, &given.placing);
    }
}

/// The page setup `setup` as that of a layout, which is read and written
/// the same.
pub(crate) fn as_layout(setup: &PlotSettings) -> CodecLayout {
    let mut layout = CodecLayout::new(setup.page_name.as_str());
    layout.handle = setup.handle;
    layout.plot_page_name.clone_from(&setup.page_name);
    layout.plot_printer_name.clone_from(&setup.printer_name);
    layout.paper_size.clone_from(&setup.paper_size);
    layout.plot_view_name.clone_from(&setup.plot_view_name);
    layout
        .plot_style_sheet
        .clone_from(&setup.current_style_sheet);
    (layout.paper_width, layout.paper_height) = (setup.paper_width, setup.paper_height);
    layout.plot_margin_left = setup.margins.left;
    layout.plot_margin_bottom = setup.margins.bottom;
    layout.plot_margin_right = setup.margins.right;
    layout.plot_margin_top = setup.margins.top;
    (layout.plot_origin_x, layout.plot_origin_y) = (setup.origin_x, setup.origin_y);
    let window = &setup.plot_window;
    (layout.plot_window_min_x, layout.plot_window_min_y) =
        (window.lower_left_x, window.lower_left_y);
    (layout.plot_window_max_x, layout.plot_window_max_y) =
        (window.upper_right_x, window.upper_right_y);
    layout.plot_scale_numerator = setup.scale_numerator;
    layout.plot_scale_denominator = setup.scale_denominator;
    layout.plot_scale_type = setup.scale_type as i16;
    layout.plot_scale_factor = setup.standard_scale_factor;
    layout.plot_paper_units = setup.paper_units as i16;
    layout.plot_rotation = setup.rotation as i16;
    layout.plot_type = setup.plot_type as i16;
    layout.plot_flags = setup.flags;
    layout.shade_plot_mode = setup.shade_plot_mode as i16;
    layout.shade_plot_resolution = setup.shade_plot_resolution as i16;
    layout.shade_plot_dpi = setup.shade_plot_dpi;
    layout.paper_image_origin_x = setup.paper_image_origin_x;
    layout.paper_image_origin_y = setup.paper_image_origin_y;
    layout.plot_view_handle = setup.plot_view_handle;
    layout.visual_style_handle = setup.visual_style_handle;
    put_paper(&mut layout);
    layout
}

/// Says where the paper of `layout` is, that of a page setup, which has no
/// sheet to say it: by its margins; but a window as large as the paper is
/// the whole of a sheet, wherever it is.
fn put_paper(layout: &mut CodecLayout) {
    let unit = base_unit(layout);
    let ((width, height), margins) = turned_page(layout, layout.plot_rotation);
    let (width, height) = (width / unit, height / unit);
    let window = (
        layout.plot_window_max_x - layout.plot_window_min_x,
        layout.plot_window_max_y - layout.plot_window_min_y,
    );
    let near = |a: f64, b: f64| (a - b).abs() * unit < WHOLE;
    let whole = layout.plot_type == WINDOW && near(window.0, width) && near(window.1, height);
    layout.min_limits = if whole {
        (layout.plot_window_min_x, layout.plot_window_min_y)
    } else {
        (-margins[0] / unit, -margins[1] / unit)
    };
    layout.max_limits = (layout.min_limits.0 + width, layout.min_limits.1 + height);
}

/// Writes the page setup of `layout` in `setup`.
fn put_in(layout: &CodecLayout, setup: &mut PlotSettings) {
    setup.handle = layout.handle;
    setup.page_name.clone_from(&layout.plot_page_name);
    setup.printer_name.clone_from(&layout.plot_printer_name);
    setup.paper_size.clone_from(&layout.paper_size);
    setup.plot_view_name.clone_from(&layout.plot_view_name);
    setup
        .current_style_sheet
        .clone_from(&layout.plot_style_sheet);
    (setup.paper_width, setup.paper_height) = (layout.paper_width, layout.paper_height);
    setup.margins = PaperMargin::new(
        layout.plot_margin_left,
        layout.plot_margin_bottom,
        layout.plot_margin_right,
        layout.plot_margin_top,
    );
    (setup.origin_x, setup.origin_y) = (layout.plot_origin_x, layout.plot_origin_y);
    setup.plot_window = PlotWindow::new(
        layout.plot_window_min_x,
        layout.plot_window_min_y,
        layout.plot_window_max_x,
        layout.plot_window_max_y,
    );
    setup.scale_numerator = layout.plot_scale_numerator;
    setup.scale_denominator = layout.plot_scale_denominator;
    setup.scale_type = ScaledType::from_code(layout.plot_scale_type);
    setup.standard_scale_factor = layout.plot_scale_factor;
    setup.paper_units = PlotPaperUnits::from_code(layout.plot_paper_units);
    setup.rotation = PlotRotation::from_code(layout.plot_rotation);
    setup.plot_type = PlotType::from_code(layout.plot_type);
    setup.flags = layout.plot_flags;
    setup.shade_plot_mode = ShadePlotMode::from_code(layout.shade_plot_mode);
    setup.shade_plot_resolution = ShadePlotResolutionLevel::from_code(layout.shade_plot_resolution);
    setup.shade_plot_dpi = layout.shade_plot_dpi;
    setup.paper_image_origin_x = layout.paper_image_origin_x;
    setup.paper_image_origin_y = layout.paper_image_origin_y;
    setup.plot_view_handle = layout.plot_view_handle;
    setup.visual_style_handle = layout.visual_style_handle;
}

#[cfg(test)]
#[path = "page_setups_tests.rs"]
mod tests;
