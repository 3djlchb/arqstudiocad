//! `CadDocument`: one open drawing with its transactions and undo history
//! (contract §6, ADR 0011 D3.5 and D3.9).
//!
//! Every operation runs in [`CadDocument::transact`]: it is recorded as one
//! change and becomes one undo step, or is rolled back completely when it
//! fails. A group ([`CadDocument::begin_group`]) gathers the operations of a
//! command into a single undo step; a failure inside it rolls back the whole
//! group.

use std::path::Path;

use arq_document::{
    Brought, Change, ChangeSet, Document, DocumentResult, EntityId, GivenSetup, GridSnap, LayerId,
    LayoutId, NewViewport, PageSetup, PlotOptions, PlotPlacing, ScaleRow, SheetKind, Space,
    TiledViewport, ViewportChange, ViewportLayout,
};
use arq_geometry::Bounds2;

use crate::error::{CadError, CadResult};
use crate::spatial_index::SpatialIndex;

/// One undo step: the changes it made, in order.
struct Step {
    /// Unique within the document, never reused: the state after this step.
    serial: u64,
    name: String,
    changes: Vec<Change>,
    summary: ChangeSet,
    /// The viewport of a sheet it only zoomed or panned in, if that is all
    /// it did: the next time joins it.
    sees: Option<EntityId>,
}

/// The step being built by an open group.
struct Group {
    step: Step,
    /// How many `begin_group` calls are nested inside the outermost one.
    depth: usize,
}

/// One open drawing: the document plus its history.
pub struct CadDocument {
    doc: Document,
    /// Where the entities of model space are.
    spatial_index: SpatialIndex,
    /// Where those of the sheet in front are, when one is.
    paper_index: Option<SpatialIndex>,
    undo: Vec<Step>,
    redo: Vec<Step>,
    group: Option<Group>,
    /// Serial of the next step.
    next_serial: u64,
    /// State last saved or opened (see [`CadDocument::state`]).
    saved: u64,
    /// LWDISPLAY as last set (ADR 0047 D1): undoing or redoing a change
    /// brings back the header as it was, so it is set again after. The
    /// viewports, their views, grids and snaps are left as they are by
    /// undo and redo themselves (ADR 0052).
    lineweight_display: Option<bool>,
    /// Changes of what is seen, saved with the drawing though not edits:
    /// views, visual styles, viewport layouts (maintainer, 2026-12-13, as
    /// AutoCAD). Each makes the drawing modified, and undo leaves them.
    views: u64,
    /// `views` when last saved or opened.
    saved_views: u64,
}

impl CadDocument {
    /// A new, empty drawing.
    pub fn new() -> Self {
        Self::from_document(Document::new())
    }

    /// Opens a DWG or DXF file.
    pub fn open(path: impl AsRef<Path>) -> CadResult<Self> {
        Ok(Self::from_document(Document::open(path)?))
    }

    /// Wraps a loaded document, with an empty history.
    pub fn from_document(doc: Document) -> Self {
        let spatial_index = SpatialIndex::from_document(&doc, Space::Model);
        let mut cad = Self {
            doc,
            spatial_index,
            paper_index: None,
            undo: Vec::new(),
            redo: Vec::new(),
            group: None,
            next_serial: 1,
            saved: 0,
            lineweight_display: None,
            views: 0,
            saved_views: 0,
        };
        cad.index_sheet();
        cad
    }

    /// Where the entities of the current space are.
    pub(crate) fn index(&self) -> &SpatialIndex {
        match (&self.paper_index, self.doc.current_space()) {
            (Some(paper), space @ Space::Layout(_)) if paper.space() == space => paper,
            _ => &self.spatial_index,
        }
    }

    /// Indexes the sheet in front, when it is another than the one that is.
    fn index_sheet(&mut self) {
        let front = self.doc.space_in_front();
        if self.paper_index.as_ref().map(SpatialIndex::space) == Some(front) {
            return;
        }
        self.paper_index =
            (front != Space::Model).then(|| SpatialIndex::from_document(&self.doc, front));
    }

    /// Brings the indexes up to date after `change`.
    fn index_change(&mut self, change: &ChangeSet) {
        self.spatial_index.apply_change(&self.doc, change);
        if let Some(paper) = &mut self.paper_index {
            paper.apply_change(&self.doc, change);
        }
        self.index_sheet();
    }

    /// How the formulas of its tables say what is true, and what time it is
    /// ([`Document::set_calculation`]): the user's, and no change of the
    /// drawing.
    pub(crate) fn set_calculation(&mut self, calculation: arq_document::Calculation) {
        self.doc.set_calculation(calculation);
    }

    /// Saves as DWG or DXF, by the file extension, and marks the drawing
    /// unmodified. The history is kept.
    pub fn save(&mut self, path: impl AsRef<Path>) -> CadResult<()> {
        self.doc.save(path)?;
        self.saved = self.state();
        self.saved_views = self.views;
        Ok(())
    }

    /// A copy of the drawing as it is now, to read or save away from this
    /// document and its lock (ADR 0011, D3.10).
    pub fn snapshot(&self) -> Snapshot {
        Snapshot {
            doc: self.doc.snapshot(),
            state: self.state(),
            views: self.views,
        }
    }

    /// Records that `snapshot` was saved: the drawing is unmodified while it
    /// stays in the state the snapshot was taken from.
    pub fn mark_saved(&mut self, snapshot: &Snapshot) {
        self.saved = snapshot.state;
        self.saved_views = snapshot.views;
    }

    /// Whether the drawing differs from the last saved or opened state.
    /// Undoing back to that state makes it unmodified again, unless what
    /// is seen changed meanwhile (a view, a visual style, the viewports).
    pub fn is_modified(&self) -> bool {
        self.group
            .as_ref()
            .is_some_and(|g| !g.step.changes.is_empty())
            || self.state() != self.saved
            || self.views != self.saved_views
    }

    /// Records a change of what is seen, when there was one.
    fn seen(&mut self, changed: bool) {
        if changed {
            self.views += 1;
        }
    }

    /// Has `change` alter how the drawing is seen, which is kept in it but
    /// is no edit; it says whether anything changed.
    pub(crate) fn keep_seen(
        &mut self,
        change: impl FnOnce(&mut Document) -> CadResult<bool>,
    ) -> CadResult<()> {
        let changed = change(&mut self.doc)?;
        self.seen(changed);
        Ok(())
    }

    /// The state the history is in: the serial of the last applied step, or
    /// 0 for the state the document was created or opened in.
    fn state(&self) -> u64 {
        self.undo.last().map_or(0, |s| s.serial)
    }

    /// Read access to the drawing. Changes go through this type's operations.
    pub fn document(&self) -> &Document {
        &self.doc
    }

    /// Keeps the view the drawing is seen from, saved with it (ADR 0030
    /// D2; see `Document::keep_view`). Not an edit: no undo step; a view
    /// other than the one kept makes the drawing modified, as AutoCAD.
    pub fn keep_view(
        &mut self,
        direction: [f64; 3],
        center: (f64, f64),
        height: f64,
    ) -> CadResult<()> {
        let before = self.doc.kept_view();
        self.doc.keep_view(direction, center, height)?;
        let changed = self.doc.kept_view() != before;
        self.seen(changed);
        Ok(())
    }

    /// Shows or hides lineweights (LWDISPLAY, ADR 0047 D1), saved with the
    /// drawing. Not an edit: no undo step, and the drawing stays as
    /// modified as it was.
    pub fn set_lineweight_display(&mut self, shown: bool) {
        self.doc.set_lineweight_display(shown);
        self.lineweight_display = Some(shown);
    }

    /// Keeps the grid and the snap in the drawing (02.18; see
    /// `Document::set_grid_snap`). Not an edit: no undo step, and the
    /// drawing stays as modified as it was.
    pub fn set_grid_snap(&mut self, settings: GridSnap) -> CadResult<()> {
        Ok(self.doc.set_grid_snap(settings)?)
    }

    /// Keeps a view in the tiled viewport `viewport` (ADR 0052; see
    /// `Document::keep_view_in`). Not an edit; a view other than the one
    /// kept makes the drawing modified.
    pub fn keep_view_in(
        &mut self,
        viewport: u64,
        direction: [f64; 3],
        center: (f64, f64),
        height: f64,
    ) -> CadResult<()> {
        let before = self.doc.kept_view_of(viewport);
        self.doc.keep_view_in(viewport, direction, center, height)?;
        let changed = self.doc.kept_view_of(viewport) != before;
        self.seen(changed);
        Ok(())
    }

    /// Keeps the visual style of the tiled viewport `viewport` (see
    /// `Document::set_visual_style_of`). Not an edit; another style makes
    /// the drawing modified.
    pub fn set_visual_style_of(&mut self, viewport: u64, style: &str) -> CadResult<()> {
        let changed = self.doc.set_visual_style_of(viewport, style)?;
        self.seen(changed);
        Ok(())
    }

    /// Keeps the grid and the snap of the tiled viewport `viewport` (ADR
    /// 0052 D2). Not an edit.
    pub fn set_grid_snap_of(&mut self, viewport: u64, settings: GridSnap) -> CadResult<()> {
        Ok(self.doc.set_grid_snap_of(viewport, settings)?)
    }

    /// Brings the tab of `space` to the front (ADR 0072 D1; see
    /// `Document::bring_to_front`). Not an edit; another tab makes the
    /// drawing modified, as AutoCAD.
    pub fn bring_to_front(&mut self, space: Space) -> CadResult<()> {
        let before = self.doc.space_in_front();
        self.doc.bring_to_front(space)?;
        self.index_sheet();
        self.seen(space != before);
        Ok(())
    }

    /// Keeps how the sheet of the layout `id` is seen (see
    /// `Document::keep_sheet_view`). Not an edit; a view other than the one
    /// kept makes the drawing modified.
    pub fn keep_sheet_view(
        &mut self,
        id: LayoutId,
        center: (f64, f64),
        width: f64,
        height: f64,
    ) -> CadResult<()> {
        let before = self.doc.sheet_view(id);
        self.doc.keep_sheet_view(id, center, width, height)?;
        self.seen(self.doc.sheet_view(id) != before);
        Ok(())
    }

    /// Enters a viewport of the sheet in front, or goes back to its paper
    /// (ADR 0072 D4; see `Document::enter_viewport`). Not an edit.
    pub fn enter_viewport(&mut self, id: Option<EntityId>) -> CadResult<()> {
        Ok(self.doc.enter_viewport(id)?)
    }

    /// Has a viewport of a layout show another part of the model, or at
    /// another scale, by zooming or panning in it (see
    /// `Document::set_viewport_view`). It changes what is plotted, so it is
    /// an edit; one after another are one undo step, as AutoCAD joins them.
    ///
    /// Seen while a command's group is open, it is a step of its own before
    /// the group's: cancelling the command leaves it.
    pub fn see_through(
        &mut self,
        id: EntityId,
        center: (f64, f64),
        height: f64,
    ) -> CadResult<ChangeSet> {
        self.doc.begin_change()?;
        if let Err(e) = self.doc.set_viewport_view(id, center, height) {
            self.doc.rollback_change()?;
            return Err(e.into());
        }
        let change = self.doc.commit_change()?;
        let summary = change.summary().clone();
        if summary.is_empty() {
            return Ok(summary);
        }
        self.index_change(&summary);
        let serial = self.take_serial();
        let joins = self.redo.is_empty();
        self.redo.clear();
        match self.undo.last_mut() {
            Some(step) if joins && step.sees == Some(id) => {
                step.serial = serial;
                step.summary = step.summary.then(&summary);
                step.changes.push(change);
            }
            _ => self.undo.push(Step {
                serial,
                name: "ZOOM".to_owned(),
                changes: vec![change],
                summary: summary.clone(),
                sees: Some(id),
            }),
        }
        Ok(summary)
    }

    /// Puts viewports on the paper of the layout in front (ADR 0072 D4), one
    /// undo step for all; returns their ids.
    pub fn add_viewports(&mut self, new: &[NewViewport]) -> CadResult<(Vec<EntityId>, ChangeSet)> {
        self.transact("MVIEW", |doc| {
            let made = new.iter().map(|one| doc.add_viewport(one));
            Ok(made.collect::<Result<_, _>>()?)
        })
    }

    /// Changes viewports of a layout (`Document::change_viewport`), one undo
    /// step for all.
    pub fn change_viewports(
        &mut self,
        ids: &[EntityId],
        change: &ViewportChange,
    ) -> CadResult<ChangeSet> {
        self.edit_entities("MVIEW", ids, |doc, viewport| {
            Ok(doc.change_viewport(viewport.id(), change)?)
        })
    }

    /// Freezes or thaws layers in viewports, or leaves them there as in a
    /// new one (`Document::freeze_layers_in`): VPLAYER, one undo step.
    pub fn freeze_layers_in(
        &mut self,
        viewports: &[EntityId],
        layers: &[LayerId],
        frozen: Option<bool>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("VPLAYER", |doc| {
            Ok(doc.freeze_layers_in(viewports, layers, frozen)?)
        })?;
        Ok(summary)
    }

    /// Whether layers are frozen in the viewports made from now on
    /// (`Document::set_layer_frozen_in_new_viewports`): one undo step.
    pub fn freeze_layers_in_new_viewports(
        &mut self,
        layers: &[LayerId],
        frozen: bool,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("VPLAYER", |doc| {
            for id in layers {
                doc.set_layer_frozen_in_new_viewports(*id, frozen)?;
            }
            Ok(())
        })?;
        Ok(summary)
    }

    /// Makes layers frozen in every viewport, those there are and those to
    /// come (VPLAYER's Newfrz): one undo step.
    pub fn create_frozen_layers(
        &mut self,
        names: &[String],
    ) -> CadResult<(Vec<LayerId>, ChangeSet)> {
        self.transact("VPLAYER", |doc| {
            let mut made = Vec::with_capacity(names.len());
            for name in names {
                let id = doc.create_layer(name)?;
                doc.set_layer_frozen_in_new_viewports(id, true)?;
                made.push(id);
            }
            let layouts = doc.layouts().into_iter();
            let viewports: Vec<EntityId> = layouts
                .filter_map(|layout| doc.layout_viewports(layout.id))
                .flatten()
                .map(|viewport| viewport.id)
                .collect();
            doc.freeze_layers_in(&viewports, &made, Some(true))?;
            Ok(made)
        })
    }

    /// Drops what viewports give the layers of their own
    /// (`Document::drop_layer_looks`): one undo step.
    pub fn drop_layer_looks(&mut self, viewports: &[EntityId]) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("MVIEW", |doc| Ok(doc.drop_layer_looks(viewports)?))?;
        Ok(summary)
    }

    /// Adds a layout after the others (`Document::add_layout`), one undo
    /// step; returns its id.
    pub fn add_layout(
        &mut self,
        name: &str,
        page: Option<PageSetup>,
    ) -> CadResult<(LayoutId, ChangeSet)> {
        self.transact("LAYOUT", |doc| Ok(doc.add_layout(name, page)?))
    }

    /// Copies the layout `id` (`Document::copy_layout`), one undo step.
    pub fn copy_layout(&mut self, id: LayoutId, name: &str) -> CadResult<(Brought, ChangeSet)> {
        self.transact("LAYOUT", |doc| Ok(doc.copy_layout(id, name)?))
    }

    /// Brings a layout of another drawing (`Document::bring_layout`), one
    /// undo step.
    pub fn bring_layout(
        &mut self,
        source: &Document,
        id: LayoutId,
        name: &str,
    ) -> CadResult<(Brought, ChangeSet)> {
        self.transact("LAYOUT", |doc| Ok(doc.bring_layout(source, id, name)?))
    }

    /// Deletes the layout `id` and what is on it (`Document::delete_layout`),
    /// one undo step.
    pub fn delete_layout(&mut self, id: LayoutId) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| Ok(doc.delete_layout(id)?))?;
        Ok(summary)
    }

    /// Renames the layout `id` (`Document::rename_layout`), one undo step.
    pub fn rename_layout(&mut self, id: LayoutId, name: &str) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| Ok(doc.rename_layout(id, name)?))?;
        Ok(summary)
    }

    /// Puts the layout `id` elsewhere among the tabs
    /// (`Document::move_layout`), one undo step.
    pub fn move_layout(&mut self, id: LayoutId, position: usize) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| Ok(doc.move_layout(id, position)?))?;
        Ok(summary)
    }

    /// Gives the layout `id` a page (`Document::set_page`), one undo step.
    pub fn set_page(&mut self, id: LayoutId, page: PageSetup) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("PAGESETUP", |doc| Ok(doc.set_page(id, page)?))?;
        Ok(summary)
    }

    /// Gives `layouts` a plot style table (`Document::set_plot_styles`), one
    /// undo step.
    pub fn set_plot_styles(&mut self, layouts: &[LayoutId], name: &str) -> CadResult<ChangeSet> {
        let ((), summary) =
            self.transact("PAGESETUP", |doc| Ok(doc.set_plot_styles(layouts, name)?))?;
        Ok(summary)
    }

    /// Has what names the plot style table `old` name `new`
    /// (`Document::rename_plot_styles`), one undo step.
    pub fn rename_plot_styles(&mut self, old: &str, new: &str) -> CadResult<ChangeSet> {
        let ((), summary) =
            self.transact("STYLESMANAGER", |doc| Ok(doc.rename_plot_styles(old, new)?))?;
        Ok(summary)
    }

    /// Keeps in the page of the layout `id` how it is plotted
    /// (`Document::set_plot_setup`), one undo step.
    pub fn set_plot_setup(
        &mut self,
        id: LayoutId,
        plot_styles: &str,
        options: PlotOptions,
        placing: Option<&PlotPlacing>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("PAGESETUP", |doc| {
            Ok(doc.set_plot_setup(id, plot_styles, options, placing)?)
        })?;
        Ok(summary)
    }

    /// Gives `layouts` a page of their own and how it is plotted
    /// (`Document::change_setup`), one undo step.
    pub fn change_setup(
        &mut self,
        layouts: &[LayoutId],
        given: &GivenSetup,
    ) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.change_setup(layouts, given))
    }

    /// Keeps a page setup with a name, or changes one and the sheets that
    /// use it (`Document::put_page_setup`), one undo step.
    pub fn put_page_setup(
        &mut self,
        name: &str,
        given: &GivenSetup,
        instead_of: Option<&str>,
    ) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.put_page_setup(name, given, instead_of))
    }

    /// Gives `layouts` a page setup with a name (`Document::use_page_setup`),
    /// one undo step.
    pub fn use_page_setup(&mut self, layouts: &[LayoutId], name: &str) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.use_page_setup(layouts, name))
    }

    /// Gives model space a page (`Document::set_model_page`), one undo step.
    pub fn set_model_page(&mut self, given: &GivenSetup) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.set_model_page(given))
    }

    /// Keeps a page setup with a name for model space
    /// (`Document::put_model_page_setup`), one undo step.
    pub fn put_model_page_setup(&mut self, name: &str, given: &GivenSetup) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.put_model_page_setup(name, given))
    }

    /// Removes a page setup with a name (`Document::remove_page_setup`), one
    /// undo step.
    pub fn remove_page_setup(&mut self, name: &str) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.remove_page_setup(name))
    }

    /// Puts the viewports of the layout `id` on its paper as they were on
    /// another (`Document::fit_viewports`), one undo step.
    pub fn fit_viewports(
        &mut self,
        id: LayoutId,
        before: Bounds2,
        into: Option<Bounds2>,
    ) -> CadResult<ChangeSet> {
        self.page_setup(|doc| doc.fit_viewports(id, before, into))
    }

    fn page_setup(
        &mut self,
        change: impl FnOnce(&mut Document) -> DocumentResult<()>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("PAGESETUP", |doc| Ok(change(doc)?))?;
        Ok(summary)
    }

    /// Brings page setups of another drawing (`Document::bring_page_setups`),
    /// one undo step; what each is called here.
    pub fn bring_page_setups(
        &mut self,
        source: &Document,
        names: &[&str],
    ) -> CadResult<(Vec<String>, ChangeSet)> {
        self.transact("PAGESETUP", |doc| Ok(doc.bring_page_setups(source, names)?))
    }

    /// Shows the layout `id` as it will be plotted, or as it is drawn
    /// (`Document::show_plot_styles`), one undo step.
    pub fn show_plot_styles(&mut self, id: LayoutId, shown: bool) -> CadResult<ChangeSet> {
        let ((), summary) =
            self.transact("PAGESETUP", |doc| Ok(doc.show_plot_styles(id, shown)?))?;
        Ok(summary)
    }

    /// Keeps in the drawing what a model unit is, whatever INSUNITS says
    /// (`Document::set_scale_unit`): one undo step.
    pub fn set_scale_unit(&mut self, unit: Option<i16>) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("UNITS", |doc| Ok(doc.set_scale_unit(unit)?))?;
        Ok(summary)
    }

    /// Says which template each sheet of `layouts` was made with, or none
    /// (`Document::set_sheet_template`): one undo step.
    pub fn set_sheet_template(
        &mut self,
        layouts: &[LayoutId],
        name: Option<&str>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| {
            for &id in layouts {
                doc.set_sheet_template(id, name)?;
            }
            Ok(())
        })?;
        Ok(summary)
    }

    /// Says `said` of the title block of the sheet `layout`, or nothing
    /// (`Document::set_sheet_title`): one undo step.
    pub fn set_sheet_title(
        &mut self,
        layout: LayoutId,
        said: Option<&str>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) =
            self.transact("LAYOUT", |doc| Ok(doc.set_sheet_title(layout, said)?))?;
        Ok(summary)
    }

    /// Says which kind of plan each sheet of `layouts` is, or that it is none
    /// (`Document::set_sheet_kind`): one undo step.
    pub fn set_sheet_kind(
        &mut self,
        layouts: &[LayoutId],
        kind: Option<&SheetKind>,
    ) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| {
            for &id in layouts {
                doc.set_sheet_kind(id, kind)?;
            }
            Ok(())
        })?;
        Ok(summary)
    }

    /// Renames several layouts at once (`Document::rename_layouts`): one undo
    /// step.
    pub fn rename_layouts(&mut self, names: &[(LayoutId, String)]) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("LAYOUT", |doc| Ok(doc.rename_layouts(names)?))?;
        Ok(summary)
    }

    /// Leaves the drawing's list of scales as `rows` say
    /// (`Document::set_scale_list`): one undo step.
    pub fn set_scale_list(&mut self, rows: &[ScaleRow]) -> CadResult<ChangeSet> {
        let ((), summary) = self.transact("SCALELISTEDIT", |doc| Ok(doc.set_scale_list(rows)?))?;
        Ok(summary)
    }

    /// Makes `viewport` the current one (ADR 0052 D4). Not an edit.
    pub fn set_current_viewport(&mut self, viewport: u64) -> CadResult<()> {
        Ok(self.doc.set_current_viewport(viewport)?)
    }

    /// Applies a viewport layout to model space or within one viewport
    /// (ADR 0052 D3; see `Document::apply_viewport_layout`). Not an edit;
    /// the drawing is modified.
    pub fn apply_viewport_layout(
        &mut self,
        layout: ViewportLayout,
        within: Option<u64>,
    ) -> CadResult<Vec<TiledViewport>> {
        let made = self.doc.apply_viewport_layout(layout, within)?;
        self.seen(true);
        Ok(made)
    }

    /// Joins two viewports that share a whole side (ADR 0052 D3). Not an
    /// edit; the drawing is modified.
    pub fn join_viewports(&mut self, dominant: u64, other: u64) -> CadResult<()> {
        self.doc.join_viewports(dominant, other)?;
        self.seen(true);
        Ok(())
    }

    /// LWDISPLAY as last set, again: undone or redone changes may have
    /// brought back the header as it was before them.
    fn keep_view_again(&mut self) -> CadResult<()> {
        if let Some(shown) = self.lineweight_display {
            self.doc.set_lineweight_display(shown);
        }
        Ok(())
    }

    /// Runs `f` as one transaction named `name` (the undo step's name, an
    /// English command name such as `MOVE`).
    ///
    /// The dependents of what `f` changed are regenerated before the change
    /// is committed (ADR 0056 D2), in the same undo step.
    ///
    /// On success the change is committed: outside a group it becomes one
    /// undo step and clears redo; inside a group it joins the group's step.
    /// Returns `f`'s value and what this change did. On failure everything
    /// `f` did is rolled back and, inside a group, the whole group too.
    pub(crate) fn transact<T>(
        &mut self,
        name: &str,
        f: impl FnOnce(&mut Document) -> CadResult<T>,
    ) -> CadResult<(T, ChangeSet)> {
        self.doc.begin_change()?;
        // What depends on what `f` changed is regenerated in the same
        // change, before it is committed (ADR 0056 D2).
        let done = f(&mut self.doc).and_then(|value| {
            self.doc.regenerate_dependents()?;
            Ok(value)
        });
        let value = match done {
            Ok(value) => value,
            Err(e) => {
                self.doc.rollback_change()?;
                if self.group.is_some() {
                    self.abort_group()?;
                }
                return Err(e);
            }
        };
        let change = self.doc.commit_change()?;
        check_model(&self.doc);
        let summary = change.summary().clone();
        self.index_change(&summary);
        if summary.is_empty() {
            return Ok((value, summary));
        }
        match self.group.as_mut() {
            Some(group) => {
                group.step.summary = group.step.summary.then(&summary);
                group.step.changes.push(change);
            }
            None => {
                self.redo.clear();
                let serial = self.take_serial();
                self.undo.push(Step {
                    serial,
                    name: name.to_owned(),
                    changes: vec![change],
                    summary: summary.clone(),
                    sees: None,
                });
            }
        }
        Ok((value, summary))
    }

    /// Starts a group: the operations until the matching
    /// [`end_group`](Self::end_group) are undone as one step named `name`.
    /// Groups nest; only the outermost one makes a step, with its name.
    pub fn begin_group(&mut self, name: &str) {
        match self.group.as_mut() {
            Some(group) => group.depth += 1,
            None => {
                self.group = Some(Group {
                    step: Step {
                        serial: 0, // assigned when the group ends
                        name: name.to_owned(),
                        changes: Vec::new(),
                        summary: ChangeSet::default(),
                        sees: None,
                    },
                    depth: 0,
                });
            }
        }
    }

    /// Ends the innermost group. Ending the outermost one records its step
    /// (if it changed anything) and returns what the whole group did; ending
    /// a nested one returns an empty change set.
    pub fn end_group(&mut self) -> CadResult<ChangeSet> {
        let group = self.group.as_mut().ok_or_else(no_group)?;
        if group.depth > 0 {
            group.depth -= 1;
            return Ok(ChangeSet::default());
        }
        let mut step = self.group.take().map(|g| g.step).ok_or_else(no_group)?;
        let summary = step.summary.clone();
        if !step.changes.is_empty() {
            step.serial = self.take_serial();
            self.redo.clear();
            self.undo.push(step);
        }
        Ok(summary)
    }

    /// Cancels the open group at every nesting level, putting the drawing
    /// back as it was before it began; returns what that did.
    pub fn cancel_group(&mut self) -> CadResult<ChangeSet> {
        if self.group.is_none() {
            return Err(no_group());
        }
        self.abort_group()
    }

    /// Whether a group is open.
    pub fn in_group(&self) -> bool {
        self.group.is_some()
    }

    fn abort_group(&mut self) -> CadResult<ChangeSet> {
        let Some(mut group) = self.group.take() else {
            return Ok(ChangeSet::default());
        };
        for change in group.step.changes.iter_mut().rev() {
            self.doc.undo_change(change)?;
        }
        self.keep_view_again()?;
        let summary = group.step.summary.inverted();
        self.index_change(&summary);
        Ok(summary)
    }

    /// Undoes the last step; returns what that did.
    pub fn undo(&mut self) -> CadResult<ChangeSet> {
        self.check_no_group()?;
        let mut step = self
            .undo
            .pop()
            .ok_or_else(|| CadError::InvalidOperation("nothing to undo".to_owned()))?;
        for change in step.changes.iter_mut().rev() {
            self.doc.undo_change(change)?;
        }
        self.keep_view_again()?;
        check_model(&self.doc);
        let summary = step.summary.inverted();
        self.index_change(&summary);
        self.redo.push(step);
        Ok(summary)
    }

    /// Redoes the last undone step; returns what that did.
    pub fn redo(&mut self) -> CadResult<ChangeSet> {
        self.check_no_group()?;
        let mut step = self
            .redo
            .pop()
            .ok_or_else(|| CadError::InvalidOperation("nothing to redo".to_owned()))?;
        for change in &mut step.changes {
            self.doc.redo_change(change)?;
        }
        self.keep_view_again()?;
        check_model(&self.doc);
        let summary = step.summary.clone();
        self.index_change(&summary);
        self.undo.push(step);
        Ok(summary)
    }

    /// Whether there is a step to undo.
    pub fn can_undo(&self) -> bool {
        !self.undo.is_empty()
    }

    /// Whether there is a step to redo.
    pub fn can_redo(&self) -> bool {
        !self.redo.is_empty()
    }

    /// Name of the step [`undo`](Self::undo) would revert.
    pub fn undo_name(&self) -> Option<&str> {
        self.undo.last().map(|s| s.name.as_str())
    }

    /// Name of the step [`redo`](Self::redo) would apply.
    pub fn redo_name(&self) -> Option<&str> {
        self.redo.last().map(|s| s.name.as_str())
    }

    /// Names of every step that can be undone, oldest first; the last one is
    /// what [`undo`](Self::undo) reverts.
    pub fn undo_names(&self) -> Vec<&str> {
        self.undo.iter().map(|s| s.name.as_str()).collect()
    }

    /// Names of every step that can be redone, next first: the first one is
    /// what [`redo`](Self::redo) applies.
    pub fn redo_names(&self) -> Vec<&str> {
        self.redo.iter().rev().map(|s| s.name.as_str()).collect()
    }

    fn take_serial(&mut self) -> u64 {
        let serial = self.next_serial;
        self.next_serial += 1;
        serial
    }

    fn check_no_group(&self) -> CadResult<()> {
        if self.group.is_some() {
            return Err(CadError::InvalidOperation(
                "cannot undo or redo while a group is open".to_owned(),
            ));
        }
        Ok(())
    }
}

/// An independent copy of a drawing at one moment ([`CadDocument::snapshot`]):
/// readable and savable from any thread while the live document goes on.
pub struct Snapshot {
    doc: Document,
    state: u64,
    views: u64,
}

impl Snapshot {
    /// The drawing as it was when the snapshot was taken.
    pub fn document(&self) -> &Document {
        &self.doc
    }

    /// Saves as DWG or DXF, by the file extension. Afterwards, pass the
    /// snapshot to [`CadDocument::mark_saved`].
    pub fn save(&self, path: impl AsRef<Path>) -> CadResult<()> {
        Ok(self.doc.save(path)?)
    }

    /// Like [`save`](Self::save), but losses whose kind `accepted` says
    /// yes to do not stop it (ADR 0017 D5.3).
    pub fn save_accepting(
        &self,
        path: impl AsRef<Path>,
        accepted: impl Fn(&arq_document::Loss) -> bool,
    ) -> CadResult<()> {
        Ok(self.doc.save_accepting(path, accepted)?)
    }

    /// Like [`save_accepting`](Self::save_accepting), a DWG keeping
    /// `thumbnail` as its preview (ADR 0063 D5).
    pub fn save_with_thumbnail(
        &self,
        path: impl AsRef<Path>,
        accepted: impl Fn(&arq_document::Loss) -> bool,
        thumbnail: Option<&arq_document::Thumbnail>,
    ) -> CadResult<()> {
        Ok(self.doc.save_with_thumbnail(path, accepted, thumbnail)?)
    }
}

impl Default for CadDocument {
    fn default() -> Self {
        Self::new()
    }
}

fn no_group() -> CadError {
    CadError::InvalidOperation("no group is open".to_owned())
}

/// Debug builds (tests, the corpus) check after every transaction, undo and
/// redo that the own model and the engine still describe the same drawing
/// (ADR 0018 D2); release builds skip the cost.
fn check_model(doc: &Document) {
    if cfg!(debug_assertions) {
        let problems = doc.check_model();
        assert!(problems.is_empty(), "own model out of step: {problems:?}");
    }
}

#[cfg(test)]
#[path = "history_tests.rs"]
mod tests;

#[cfg(test)]
#[path = "viewport_layers_tests.rs"]
mod viewport_layers_tests;
