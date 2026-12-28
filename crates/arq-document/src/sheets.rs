//! Making and changing layouts (ADR 0072 D6): a new sheet of paper, its
//! page, its name, its place among the tabs, a copy of it or one brought
//! from another drawing, and deleting it.

use std::collections::{BTreeMap, HashMap};

use acadrust::entities::EntityType;
use acadrust::objects::{Layout as CodecLayout, ObjectType, PlotFlags};
use acadrust::{CadDocument, Handle};
use arq_geometry::Point2;

use crate::document::Document;
use crate::entity::EntityId;
use crate::error::{DocumentError, DocumentResult};
use crate::layouts::{Layout, LayoutId, Page, Space};
use crate::plot_placing::{self, stored_margins};

/// The block a drawing always has, of the layout last used.
const ACTIVE: &str = "*Paper_Space";
/// The characters a layout's name cannot have, as AutoCAD.
const FORBIDDEN: [char; 14] = [
    '<', '>', '/', '\\', '"', ':', ';', '?', '*', '|', ',', '=', '`', '\n',
];
/// The characters a file's name cannot have, and how long a table's may be.
const FORBIDDEN_IN_FILES: [char; 9] = ['<', '>', '/', '\\', '"', ':', '?', '*', '|'];
const LONGEST_TABLE_NAME: usize = 255;
/// The printer of a page no printer was chosen for, as AutoCAD names it.
const NO_PRINTER: &str = "none_device";
/// How AutoCAD plots a new layout: its own objects first, with lineweights
/// and plot styles, at one of the usual scales (group code 70).
const PLOT_FLAGS: i32 = 688;
/// Linetypes as long on the paper through every viewport (PSLTSCALE).
const PAPER_LINETYPES: i16 = 1;
/// The widest or highest a paper may be, in millimetres.
const LARGEST_PAPER: f64 = 20_000.0;
/// How far two corners of a paper may be and be the same, in millimetres.
const SAME: f64 = 0.5;

/// A paper printers name: its size upright, in millimetres.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Paper {
    /// How it is called: `A3`, `ANSI B`, `ARCH D`.
    pub name: &'static str,
    /// Its width and height, the first the shorter.
    pub size: (f64, f64),
    /// Its name in a page setup, as AutoCAD's printers give it.
    pub paper_name: &'static str,
}

const fn paper(name: &'static str, size: (f64, f64), paper_name: &'static str) -> Paper {
    Paper {
        name,
        size,
        paper_name,
    }
}

/// The papers a page may be given by name.
pub const PAPERS: [Paper; 15] = [
    paper("A4", (210.0, 297.0), "ISO_A4_(210.00_x_297.00_MM)"),
    paper("A3", (297.0, 420.0), "ISO_A3_(297.00_x_420.00_MM)"),
    paper("A2", (420.0, 594.0), "ISO_A2_(420.00_x_594.00_MM)"),
    paper("A1", (594.0, 841.0), "ISO_A1_(594.00_x_841.00_MM)"),
    paper("A0", (841.0, 1189.0), "ISO_A0_(841.00_x_1189.00_MM)"),
    paper("ANSI A", (215.9, 279.4), "ANSI_A_(8.50_x_11.00_Inches)"),
    paper("ANSI B", (279.4, 431.8), "ANSI_B_(11.00_x_17.00_Inches)"),
    paper("ANSI C", (431.8, 558.8), "ANSI_C_(17.00_x_22.00_Inches)"),
    paper("ANSI D", (558.8, 863.6), "ANSI_D_(22.00_x_34.00_Inches)"),
    paper("ANSI E", (863.6, 1117.6), "ANSI_E_(34.00_x_44.00_Inches)"),
    paper("ARCH A", (228.6, 304.8), "ARCH_A_(9.00_x_12.00_Inches)"),
    paper("ARCH B", (304.8, 457.2), "ARCH_B_(12.00_x_18.00_Inches)"),
    paper("ARCH C", (457.2, 609.6), "ARCH_C_(18.00_x_24.00_Inches)"),
    paper("ARCH D", (609.6, 914.4), "ARCH_D_(24.00_x_36.00_Inches)"),
    paper("ARCH E", (914.4, 1219.2), "ARCH_E_(36.00_x_48.00_Inches)"),
];

/// The page a layout is given, as it is seen: already turned.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct PageSetup {
    /// Its width and height in millimetres.
    pub size: (f64, f64),
    /// What the printer cannot reach, in millimetres: left, bottom, right
    /// and top.
    pub margins: [f64; 4],
}

/// A layout copied or brought, and what could not come with it.
#[derive(Clone, Debug, PartialEq)]
pub struct Brought {
    /// The layout made.
    pub id: LayoutId,
    /// The kinds of the objects left out (`"OLE2FRAME"`), each once, and
    /// how many of each.
    pub left_out: BTreeMap<String, usize>,
}

/// The paper of [`PAPERS`] of this size, whichever way it lies.
pub fn paper_of(size: (f64, f64)) -> Option<&'static Paper> {
    let (short, long) = (size.0.min(size.1), size.0.max(size.1));
    PAPERS
        .iter()
        .find(|p| (p.size.0 - short).abs() < SAME && (p.size.1 - long).abs() < SAME)
}

impl Document {
    /// Adds a layout after the others, without objects nor viewports, on a
    /// page: `page`, or none yet. Refused for a name that is taken or
    /// cannot be. An imperial drawing's is in inches, any other's in
    /// millimetres.
    pub fn add_layout(&mut self, name: &str, page: Option<PageSetup>) -> DocumentResult<LayoutId> {
        self.check_layout_name(name, None)?;
        if let Some(page) = page {
            check_page(page)?;
        }
        self.touch_structure();
        self.note_document();
        let id = self.cad_mut().add_layout(name)?.value();
        if let Some(layout) = self.codec_layout_mut(id) {
            layout.flags = PAPER_LINETYPES;
        }
        if let Some(page) = page {
            self.set_page(id, page)?;
        }
        Ok(id)
    }

    /// Gives the layout `id` a page. Its paper keeps its lower left corner
    /// when it was not where its margins put it; a printer it named, and
    /// everything else of its page setup, stays.
    pub fn set_page(&mut self, id: LayoutId, page: PageSetup) -> DocumentResult<()> {
        check_page(page)?;
        let kept = self.layout(id).ok_or(DocumentError::LayoutNotFound(id))?;
        let inches = self.imperial();
        self.touch_structure();
        self.note_document();
        let Some(layout) = self.codec_layout_mut(id) else {
            return Err(DocumentError::LayoutNotFound(id));
        };
        // What the file said of its page, as it was written there.
        layout.raw_plot_settings_codes = None;
        if kept.page.size.is_none() {
            give_first_page(layout, inches);
        }
        put_page(layout, &kept, page);
        self.leave_setup(id, &kept.page)
    }

    /// Gives `layouts` the plot style table `name`, a file's name without
    /// its folder; empty, none. Whether there is such a file is not asked:
    /// a drawing names tables other machines have (ADR 0074 D2).
    pub fn set_plot_styles(&mut self, layouts: &[LayoutId], name: &str) -> DocumentResult<()> {
        let name = name.trim();
        check_table_name(name)?;
        let before: Vec<Layout> = layouts.iter().filter_map(|id| self.layout(*id)).collect();
        self.change_plotting(layouts, |layout| {
            name.clone_into(&mut layout.plot_style_sheet)
        })?;
        for kept in before {
            self.leave_setup(kept.id, &kept.page)?;
        }
        Ok(())
    }

    /// Has the layout `id` use no page setup with a name when its page is
    /// not what it was, which was `before`: it is not that one any more.
    pub(crate) fn leave_setup(&mut self, id: LayoutId, before: &Page) -> DocumentResult<()> {
        if before.setup.is_empty() || self.layout(id).is_none_or(|now| now.page == *before) {
            return Ok(());
        }
        self.change_plotting(&[id], |layout| layout.plot_page_name.clear())
    }

    /// Shows the layout `id` with the plot styles it names, as it will be
    /// plotted, or with the drawing's own colors (ADR 0074 D4).
    pub fn show_plot_styles(&mut self, id: LayoutId, shown: bool) -> DocumentResult<()> {
        self.change_plotting(&[id], |layout| layout.plot_flags.show_plot_styles = shown)
    }

    /// Changes how `layouts` are plotted, all of them or none.
    pub(crate) fn change_plotting(
        &mut self,
        layouts: &[LayoutId],
        change: impl Fn(&mut CodecLayout),
    ) -> DocumentResult<()> {
        for id in layouts {
            self.layout(*id).ok_or(DocumentError::LayoutNotFound(*id))?;
        }
        self.touch_structure();
        self.note_document();
        for id in layouts {
            if let Some(layout) = self.codec_layout_mut(*id) {
                // What the file said of its page, as it was written there.
                layout.raw_plot_settings_codes = None;
                change(layout);
            }
        }
        Ok(())
    }

    /// Renames the layout `id`. Refused for a name that is taken or cannot
    /// be; only its capitals may change.
    pub fn rename_layout(&mut self, id: LayoutId, name: &str) -> DocumentResult<()> {
        let kept = self.layout(id).ok_or(DocumentError::LayoutNotFound(id))?;
        self.check_layout_name(name, Some(id))?;
        if kept.name == name {
            return Ok(());
        }
        self.touch_structure();
        self.note_document();
        if let Some(layout) = self.codec_layout_mut(id) {
            name.clone_into(&mut layout.name);
        }
        for (key, _) in entries_of(self.cad_mut(), id) {
            name.clone_into(key);
        }
        Ok(())
    }

    /// Puts the layout `id` at `position` among the layouts, 0 the first;
    /// past the last one, at the end.
    pub fn move_layout(&mut self, id: LayoutId, position: usize) -> DocumentResult<()> {
        let was: Vec<LayoutId> = self.layouts().iter().map(|l| l.id).collect();
        let mut order: Vec<LayoutId> = was.iter().copied().filter(|l| *l != id).collect();
        if order.len() == was.len() {
            return Err(DocumentError::LayoutNotFound(id));
        }
        order.insert(position.min(order.len()), id);
        if order == was {
            return Ok(());
        }
        self.touch_structure();
        self.note_document();
        for (at, id) in (1i16..).zip(order) {
            if let Some(layout) = self.codec_layout_mut(id) {
                layout.tab_order = at;
            }
        }
        Ok(())
    }

    /// Deletes the layout `id` with everything on its paper. Refused for
    /// the only one: AutoCAD's drawings have one at least.
    pub fn delete_layout(&mut self, id: LayoutId) -> DocumentResult<()> {
        let others: Vec<LayoutId> = self
            .layouts()
            .iter()
            .map(|l| l.id)
            .filter(|l| *l != id)
            .collect();
        let block = self
            .space_block(Space::Layout(id))
            .ok_or(DocumentError::LayoutNotFound(id))?;
        let Some(heir) = others.first().copied() else {
            return Err(DocumentError::UnsupportedOperation(
                "a drawing has one layout at least".to_owned(),
            ));
        };
        let (name, own) = (block.name.clone(), block.handle);
        // Its block still lists what was erased from it, for undo.
        let there = |h: &Handle| self.cad().get_entity(*h).is_some();
        let kept = block.entity_handles.iter().copied().filter(there).collect();
        self.touch_structure();
        self.note_document();
        if let Some(record) = self.cad_mut().block_records.get_mut(&name) {
            record.entity_handles = kept;
        }
        self.remove_block(&name)?;
        let cad = self.cad_mut();
        // What the layout itself owns: its dictionary, and what is in it.
        let mut gone = vec![Handle::new(id)];
        while let Some(owner) = gone.pop() {
            let owned = cad.objects.keys().copied();
            let owned: Vec<_> = owned
                .filter(|h| cad.object_owner(*h) == Some(owner))
                .collect();
            gone.extend(owned);
            cad.objects.remove(&owner);
        }
        forget_entry(cad, id);
        if name.eq_ignore_ascii_case(ACTIVE) || cad.header.paper_space_block_handle == own {
            self.make_active(heir);
        }
        Ok(())
    }

    /// Has the block of the layout `id` be the one every drawing has.
    fn make_active(&mut self, id: LayoutId) {
        let Some(block) = self.space_block(Space::Layout(id)) else {
            return;
        };
        let (name, handle) = (block.name.clone(), block.handle);
        let cad = self.cad_mut();
        if cad.block_records.get(ACTIVE).is_none() {
            let renamed = cad.block_records.rename(&name, ACTIVE);
            debug_assert!(renamed.is_ok(), "the block is there, and no other");
        }
        cad.header.paper_space_block_handle = handle;
    }

    /// A copy of the layout `id` after the others: its page, its viewports
    /// and what is drawn on it.
    pub fn copy_layout(&mut self, id: LayoutId, name: &str) -> DocumentResult<Brought> {
        let kept = self
            .codec_layout(id)
            .cloned()
            .filter(|_| self.layout(id).is_some())
            .ok_or(DocumentError::LayoutNotFound(id))?;
        let made = self.add_layout(name, None)?;
        self.take_setup(made, &kept);
        let ids: Vec<EntityId> = self
            .entities_in(Space::Layout(id))
            .map(|e| e.common().handle.value())
            .collect();
        // Copies go where one works: the tab in front is given back.
        let (front, entered) = (self.space_in_front(), self.viewport_entered());
        self.bring_to_front(Space::Layout(made))?;
        let done = self.copy_onto(&ids);
        self.bring_to_front(front)?;
        self.enter_viewport(entered)?;
        let template = self.sheet_template(id);
        self.set_sheet_template(made, template.as_deref())?;
        let kind = self.sheet_kind(id);
        self.set_sheet_kind(made, kind.as_ref())?;
        let title = self.sheet_title(id);
        self.set_sheet_title(made, title.as_deref())?;
        Ok(Brought {
            id: made,
            left_out: done?,
        })
    }

    fn copy_onto(&mut self, ids: &[EntityId]) -> DocumentResult<BTreeMap<String, usize>> {
        let mut left_out = BTreeMap::new();
        let mut copies: Vec<(EntityId, EntityId)> = Vec::new();
        for &id in ids {
            match self.copy_entity(id) {
                Ok(copy) => copies.push((id, copy)),
                Err(DocumentError::NotEditable { kind, .. }) => {
                    *left_out.entry(kind.to_owned()).or_insert(0) += 1;
                }
                Err(error) => return Err(error),
            }
        }
        self.associate_copies(&copies);
        Ok(left_out)
    }

    /// Brings the layout `id` of `source`, another drawing, after the ones
    /// here, called `name`: its page, its viewports, which show this
    /// drawing's model where they showed that one's, and what is drawn on
    /// it, with the blocks, layers, linetypes and text styles that it uses
    /// and this drawing lacks. A block this drawing has by that name is
    /// used as it is here.
    pub fn bring_layout(
        &mut self,
        source: &Document,
        id: LayoutId,
        name: &str,
    ) -> DocumentResult<Brought> {
        let kept = source
            .codec_layout(id)
            .cloned()
            .filter(|_| source.layout(id).is_some())
            .ok_or(DocumentError::LayoutNotFound(id))?;
        let made = self.add_layout(name, None)?;
        self.take_setup(made, &kept);
        let owner = self
            .space_block(Space::Layout(made))
            .map(|b| b.handle)
            .ok_or(DocumentError::LayoutNotFound(made))?;
        let objects: Vec<EntityType> = source.entities_in(Space::Layout(id)).cloned().collect();
        let (moved, left_out) = self.bring_objects(source, objects, owner)?;
        let layers = self.same_layers(source);
        for (from, to) in &moved {
            let Some(EntityType::Viewport(v)) = self.cad().get_entity(*to) else {
                continue;
            };
            let style = source.visual_style_among(v.visual_style_handle, v.render_mode);
            let frozen = v.frozen_layers.iter();
            let frozen = frozen.filter_map(|h| layers.get(h).copied()).collect();
            let (style, mode) = self.style_to_keep(style)?;
            if let Some(EntityType::Viewport(v)) = self.cad_mut().get_entity_mut(*to) {
                (v.visual_style_handle, v.render_mode) = (style, mode);
                v.frozen_layers = frozen;
                // The other drawing's coordinate systems, light and
                // background.
                for link in [
                    &mut v.ucs_handle,
                    &mut v.base_ucs_handle,
                    &mut v.background_handle,
                    &mut v.shade_plot_handle,
                    &mut v.sun_handle,
                ] {
                    *link = Handle::NULL;
                }
            }
            self.enlist_viewport(to.value(), made);
            self.bring_annotation_scale(source, from.value(), to.value());
        }
        self.set_sheet_template(made, source.sheet_template(id).as_deref())?;
        self.set_sheet_kind(made, source.sheet_kind(id).as_ref())?;
        self.set_sheet_title(made, source.sheet_title(id).as_deref())?;
        Ok(Brought { id: made, left_out })
    }

    /// The layers of `source` this drawing has by the same name.
    fn same_layers(&self, source: &Document) -> HashMap<Handle, Handle> {
        let here = &self.cad().layers;
        source
            .cad()
            .layers
            .iter()
            .filter_map(|layer| Some((layer.handle, here.get(&layer.name)?.handle)))
            .collect()
    }

    /// Gives the layout `id` the page setup of `kept`, of this drawing or
    /// another, and how it takes the linetypes.
    fn take_setup(&mut self, id: LayoutId, kept: &CodecLayout) {
        let Some(layout) = self.codec_layout_mut(id) else {
            return;
        };
        let mut taken = kept.clone();
        taken.handle = layout.handle;
        taken.owner = layout.owner;
        taken.name.clone_from(&layout.name);
        taken.tab_order = layout.tab_order;
        taken.block_record = layout.block_record;
        taken.viewport = layout.viewport;
        taken.viewports.clone_from(&layout.viewports);
        taken.reactors.clone_from(&layout.reactors);
        taken.xdictionary_handle = None;
        taken.raw_plot_settings_codes = None;
        // What it names in its own drawing.
        taken.plot_view_handle = Handle::NULL;
        taken.visual_style_handle = Handle::NULL;
        taken.base_ucs = Handle::NULL;
        taken.named_ucs = Handle::NULL;
        *layout = taken;
    }

    fn check_layout_name(&self, name: &str, but: Option<LayoutId>) -> DocumentResult<()> {
        check_name(name)?;
        let same = |other: &str| other.to_lowercase() == name.to_lowercase();
        let others = self.layouts();
        if others.iter().any(|l| Some(l.id) != but && same(&l.name)) {
            return Err(taken(name));
        }
        Ok(())
    }
}

/// Refuses a `name` no layout may have.
pub(crate) fn check_name(name: &str) -> DocumentResult<()> {
    if name.to_lowercase() == "model" {
        return Err(taken(name));
    }
    if name.trim().is_empty()
        || name.trim() != name
        || name.chars().count() > 255
        || name.contains(FORBIDDEN)
    {
        let why = format!("{name:?} cannot be the name of a layout");
        return Err(DocumentError::UnsupportedOperation(why));
    }
    Ok(())
}

/// What is said when another layout has `name`.
pub(crate) fn taken(name: &str) -> DocumentError {
    DocumentError::UnsupportedOperation(format!("{name:?} is the name of another layout"))
}

/// Refuses a page that is not one: with no size, or whose margins leave
/// nothing to print on.
pub(crate) fn check_page(page: PageSetup) -> DocumentResult<()> {
    let (width, height) = page.size;
    let [left, bottom, right, top] = page.margins;
    let side = |s: f64| s.is_finite() && s > 0.0 && s <= LARGEST_PAPER;
    let margin = |m: f64| m.is_finite() && m >= 0.0;
    if side(width)
        && side(height)
        && page.margins.into_iter().all(margin)
        && left + right < width
        && bottom + top < height
    {
        Ok(())
    } else {
        Err(arq_geometry::GeometryError::OutOfRange {
            what: "paper size and margins",
        }
        .into())
    }
}

/// Refuses what cannot be the name of a plot style table's file.
pub(crate) fn check_table_name(name: &str) -> DocumentResult<()> {
    if name.chars().count() > LONGEST_TABLE_NAME
        || name.contains(|c: char| c.is_control() || FORBIDDEN_IN_FILES.contains(&c))
    {
        return Err(DocumentError::InvalidTableName(name.to_owned()));
    }
    Ok(())
}

/// What AutoCAD's new layouts say of how they are plotted.
pub(crate) fn give_first_page(layout: &mut CodecLayout, inches: bool) {
    layout.plot_flags = PlotFlags {
        show_plot_styles: layout.plot_flags.show_plot_styles,
        ..PlotFlags::from_bits(PLOT_FLAGS)
    };
    layout.plot_type = plot_placing::LAYOUT;
    layout.plot_scale_type = plot_placing::ONE_TO_ONE;
    (layout.plot_scale_numerator, layout.plot_scale_denominator) = (1.0, 1.0);
    layout.plot_scale_factor = 1.0;
    layout.plot_paper_units = i16::from(!inches);
    (layout.plot_origin_x, layout.plot_origin_y) = (0.0, 0.0);
    if layout.plot_printer_name.is_empty() || layout.plot_printer_name == "None" {
        NO_PRINTER.clone_into(&mut layout.plot_printer_name);
    }
}

/// What a page setup calls a paper of this size.
pub(crate) fn paper_name_of(size: (f64, f64)) -> String {
    let (short, long) = (size.0.min(size.1), size.0.max(size.1));
    match paper_of(size) {
        Some(paper) => paper.paper_name.to_owned(),
        None => format!("UserDefinedMetric_({short:.2}_x_{long:.2}MM)"),
    }
}

/// Writes `page` as a page setup says it: the paper upright, and the
/// drawing turned on it when it lies down.
pub(crate) fn put_page(layout: &mut CodecLayout, kept: &Layout, page: PageSetup) {
    // As it is before its paper is another, which tells it.
    let unit = crate::layouts::sheet_unit(layout);
    let (width, height) = page.size;
    let turned = width > height;
    let upright = if turned {
        (height, width)
    } else {
        (width, height)
    };
    (layout.paper_width, layout.paper_height) = upright;
    layout.plot_rotation = i16::from(turned) + 2 * i16::from(kept.page.placing.upside_down);
    [
        layout.plot_margin_left,
        layout.plot_margin_bottom,
        layout.plot_margin_right,
        layout.plot_margin_top,
    ] = stored_margins(layout.plot_rotation, page.margins);
    layout.paper_size = paper_name_of(page.size);
    // The paper on the sheet, as the drawing's limits say it.
    let (origin_x, origin_y) = (layout.plot_origin_x, layout.plot_origin_y);
    let by_margins = |m: [f64; 4]| ((-m[0] - origin_x) / unit, (-m[1] - origin_y) / unit);
    let near = |a: Point2, (x, y): (f64, f64)| {
        (a.x() - x).abs() * unit < SAME && (a.y() - y).abs() * unit < SAME
    };
    let elsewhere = kept
        .page
        .paper
        .map(|paper| paper.min())
        .filter(|corner| !near(*corner, by_margins(kept.page.margins)));
    let corner = elsewhere.map_or_else(|| by_margins(page.margins), |p| (p.x(), p.y()));
    layout.min_limits = corner;
    layout.max_limits = (corner.0 + width / unit, corner.1 + height / unit);
}

/// The entries of the dictionary of layouts that name the layout `id`.
fn entries_of(cad: &mut CadDocument, id: LayoutId) -> impl Iterator<Item = &mut (String, Handle)> {
    let at = cad.header.acad_layout_dict_handle;
    let entries = match cad.objects.get_mut(&at) {
        Some(ObjectType::Dictionary(d)) => Some(&mut d.entries),
        _ => None,
    };
    entries
        .into_iter()
        .flatten()
        .filter(move |(_, handle)| handle.value() == id)
}

fn forget_entry(cad: &mut CadDocument, id: LayoutId) {
    let at = cad.header.acad_layout_dict_handle;
    if let Some(ObjectType::Dictionary(d)) = cad.objects.get_mut(&at) {
        d.entries.retain(|(_, handle)| handle.value() != id);
    }
}

#[cfg(test)]
#[path = "sheets_tests.rs"]
mod tests;
