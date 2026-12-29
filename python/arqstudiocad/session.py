"""The working session: open documents, the active one, and the events that
tell everyone what happened to them (contract §5 and §7, ADR 0013).

This is the application layer between commands and the core: commands and
the interface go through it, never around it, so every change becomes an
event. It has no Qt.
"""

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from arqstudiocad.annotation_autoscale import AutoScale
from arqstudiocad.block_tables import datum_words
from arqstudiocad.core import (
    CadApplication,
    CadBounds2,
    CadChangeSet,
    CadDocument,
    CadGridSnap,
    CadUnits,
)
from arqstudiocad.drafting import Drafting
from arqstudiocad.events import (
    ActiveDocumentChanged,
    ActiveLayerChanged,
    BlockRenamed,
    BlockSaved,
    BlockUsed,
    CommandMessage,
    DocumentChanged,
    DocumentClosed,
    DocumentOpened,
    DocumentSaved,
    EventBus,
    GridSnapChanged,
    LanguageChanged,
    LineweightDisplayChanged,
    MenuBarChanged,
    NavigationDisplayChanged,
    SelectionChanged,
    TransparencyDisplayChanged,
    UnitsChanged,
    ViewportsChanged,
)
from arqstudiocad.i18n import tr
from arqstudiocad.points import Point

#: A selection with its crossing windows and polygons, for Undo.
type _Snapshot = tuple[
    tuple[int, ...],
    dict[int, tuple[CadBounds2, ...]],
    dict[int, tuple[tuple[Point, ...], ...]],
]

#: How a saved drawing's preview is drawn (ADR 0063 D5): its background
#: (RGB), its view's name and its visual style's name.
type PreviewLook = tuple[tuple[int, int, int], str, str]
#: Without a window: AutoCAD's dark model-space background, the plan, in
#: wireframe.
DEFAULT_PREVIEW_LOOK: PreviewLook = ((33, 40, 48), "top", "2dwireframe")


class NavigationDisplay(NamedTuple):
    """What shows over model space, each the user's (ADR 0050 D1): all of
    it at first, as AutoCAD."""

    view_cube: bool = True
    navigation_bar: bool = True
    viewport_controls: bool = True
    world_axes: bool = True


def _layouts_of(document: CadDocument) -> tuple[int | None, list[tuple[int, str]]]:
    return document.front_layout, [(layout.id, layout.name) for layout in document.layouts]


class Session:
    """The documents open in one application window."""

    def __init__(self, bus: EventBus, app: CadApplication | None = None) -> None:
        self.bus = bus
        self.app = app if app is not None else CadApplication()
        #: How each drawing's preview is drawn when it is saved: the window
        #: gives its current viewport's look (ADR 0063 D5).
        self.preview_look: Callable[[CadDocument], PreviewLook] = lambda _document: (
            DEFAULT_PREVIEW_LOOK
        )
        self._documents: list[CadDocument] = []
        self._active: CadDocument | None = None
        self._new_count = 0
        # The selected entities of each document, in the order selected
        # (ADR 0016 D3).
        self._selection: dict[int, tuple[int, ...]] = {}
        # Crossing windows per selected entity; absent means selected whole.
        self._crossing: dict[int, dict[int, list[CadBounds2]]] = {}
        self._polygons: dict[int, dict[int, list[tuple[Point, ...]]]] = {}
        # While a command's "Select objects" is open: the selection before
        # each operation, for its Undo.
        self._history: dict[int, list[_Snapshot]] = {}
        # Each document's units as last announced (ADR 0053), to tell when
        # an edit, its undo or its redo changed them.
        self._units: dict[int, CadUnits] = {}
        # Each document's layouts as last announced: the one in front, and
        # the identity and the name of each (ADR 0072 D6).
        self._layouts: dict[int, tuple[int | None, list[tuple[int, str]]]] = {}
        # The viewport last entered in each layout, by document and layout
        # (ADR 0072 D4), for MSPACE.
        self._last_entered: dict[tuple[int, int | None], int] = {}
        #: How points are picked: running snaps, ORTHO, the cursor.
        self.drafting = Drafting(bus)
        #: Whether a scale chosen is given to all the annotations.
        self.auto_scale = AutoScale(bus)
        # Whether transparency is shown (TRANSPARENCYDISPLAY, ADR 0048 D1):
        # the user's, on at first, the same for every drawing.
        self._transparency_display = True
        # Whether the menu bar shows in the Ribbon layout (MENUBAR, ADR 0049
        # D5): the user's, shown at first.
        self._menu_bar = True
        # Whether the view cube, the navigation bar, the viewport controls
        # and the world axes show over model space (NAVVCUBE, NAVBAR,
        # VPCONTROL, UCSICON, ADR 0050 D1): the user's, shown at first.
        self._navigation = NavigationDisplay()
        # Block editors (ADR 0023 D3): each edits a block of a document.
        self._editors: dict[int, tuple[CadDocument, str]] = {}
        #: The template the Blocks palette shows (ADR 0025 D7): read-only,
        #: never in a tab; BLOCK warns of a name it already uses.
        self.template: CadDocument | None = None
        self._tell_calculation()
        bus.subscribe(LanguageChanged, lambda _event: self._tell_calculation())

    def _tell_calculation(self) -> None:
        """Gives the formulas of the tables the user's language and time
        (ADR 0069 D7), and what a block's data are called in it (D10)."""
        ahead = datetime.now().astimezone().utcoffset() or timedelta()
        data = [(said, word.lower()) for word, said in datum_words().items()]
        self.app.set_calculation(tr("TRUE"), tr("FALSE"), round(ahead.total_seconds() / 60), data)

    @property
    def documents(self) -> list[CadDocument]:
        """The open documents, in opening order."""
        return list(self._documents)

    @property
    def active(self) -> CadDocument | None:
        """The document commands act on."""
        return self._active

    def activate(self, document: CadDocument | None) -> None:
        """Make ``document`` the one commands act on."""
        if document is not None and document not in self._documents:
            raise ValueError("not a document of this session")
        if document != self._active:
            self._active = document
            self.bus.publish(ActiveDocumentChanged(None if document is None else document.id))

    def new_document(self) -> CadDocument:
        """An empty drawing, named Drawing1, Drawing2… in the interface
        language, made active."""
        self._new_count += 1
        document = self.app.create_document(tr("Drawing{number}", number=self._new_count))
        return self._adopt(document)

    def open_document(self, path: Path) -> CadDocument:
        """Opens a DWG or DXF file and makes it active. Raises the core's
        errors (``CadIoError``, ``UnsupportedFormatError``) unchanged."""
        return self._adopt(self.app.open_document(path))

    def adopt(self, document: CadDocument) -> CadDocument:
        """Takes in a document opened elsewhere (e.g. on a worker thread)."""
        return self._adopt(document)

    # Block editors (ADR 0023 D3): a block's definition, alone, as a
    # document of its own, saved back into the drawing, never to a file.

    def open_block_editor(self, document: CadDocument, name: str) -> CadDocument:
        """Opens block ``name`` of ``document`` in a block editor and makes
        it active; the one already open for it, if any."""
        for editor_id, (parent, block) in self._editors.items():
            if parent == document and block.lower() == name.lower():
                editor = next(d for d in self._documents if d.id == editor_id)
                self.activate(editor)
                return editor
        title = tr("{block} in {drawing}", block=name, drawing=document.name)
        editor = document.open_block_editor(name, title)
        self._editors[editor.id] = (document, name)
        return self._adopt(editor)

    def block_editor_of(self, document: CadDocument) -> tuple[CadDocument, str] | None:
        """The document and block ``document`` edits, if it is a block
        editor."""
        return self._editors.get(document.id)

    def block_editors(self, document: CadDocument) -> list[CadDocument]:
        """The block editors open on blocks of ``document``."""
        return [d for d in self._documents if self._editors.get(d.id, (None,))[0] == document]

    def save_block(self, editor: CadDocument) -> CadChangeSet:
        """Puts what block editor ``editor`` holds into its block: one undo
        step of its document, published there."""
        document, name = self._editors[editor.id]
        changes = self.report(document, document.save_block(name, editor))
        self.bus.publish(BlockSaved(editor.id, document.id, name))
        return changes

    def rename_block(self, document: CadDocument, old: str, new: str) -> CadChangeSet:
        """Renames block ``old`` of ``document`` to ``new``: one undo step,
        published, then ``BlockRenamed``."""
        changes = self.report(document, document.rename_block(old, new))
        self.bus.publish(BlockRenamed(document.id, old, new))
        return changes

    def set_grid_snap(self, document: CadDocument, settings: CadGridSnap) -> None:
        """Keeps ``settings``, the grid and the snap, in ``document``
        (02.18): saved with it but no edit, as LWDISPLAY. Announced only
        when they change. A value the drawing cannot keep raises
        the core's ``InvalidGeometryError`` and keeps nothing."""
        if document.grid_snap == settings:
            return
        document.set_grid_snap(settings)
        self.bus.publish(GridSnapChanged(document.id, settings))

    def apply_viewport_layout(
        self, document: CadDocument, layout: str, within: int | None = None
    ) -> None:
        """Applies the viewport layout ``layout`` to ``document``'s model
        space, or within its viewport ``within`` (ADR 0052 D3): kept in
        the drawing, but no edit. Announced, with the grid of the viewport
        now current."""
        document.apply_viewport_layout(layout, within)
        self._viewports_changed(document)

    def join_viewports(self, document: CadDocument, dominant: int, other: int) -> None:
        """Joins ``other`` to ``dominant`` (ADR 0052 D3); raises, and
        changes nothing, unless they share a whole side."""
        document.join_viewports(dominant, other)
        self._viewports_changed(document)

    def set_current_viewport(self, document: CadDocument, viewport: int) -> None:
        """Makes ``viewport`` ``document``'s current viewport (ADR 0052
        D4): the status bar's grid and snap become its own. Announced only
        when it changes."""
        if document.current_viewport == viewport:
            return
        document.set_current_viewport(viewport)
        self._viewports_changed(document)

    def show_layout(self, document: CadDocument, layout: int | None) -> None:
        """Brings the tab of ``layout`` to the front, or Model's with
        ``None`` (ADR 0072): not an edit, saved with the drawing. What is
        selected in one space is not in another."""
        if document.front_layout == layout:
            return
        document.bring_to_front(layout)
        self._layouts[document.id] = _layouts_of(document)
        self.clear_selection(document)
        self._viewports_changed(document)

    def enter_viewport(self, document: CadDocument, viewport: int | None) -> None:
        """Enters ``viewport`` of the layout in front, to work on the model
        through it, or comes back to its paper with ``None`` (ADR 0072 D4):
        not an edit. Raises the core's error for one that shows nothing."""
        if document.entered_viewport == viewport:
            return
        document.enter_viewport(viewport)
        if viewport is not None:
            self._last_entered[document.id, document.front_layout] = viewport
        self.clear_selection(document)
        self._viewports_changed(document)

    def viewport_to_enter(self, document: CadDocument) -> int | None:
        """The viewport MSPACE enters in the layout in front: the one
        selected, the last one entered, or the first; ``None`` when none
        shows the model."""
        layout = document.front_layout
        if layout is None:
            return None
        shown = [
            viewport.id
            for viewport in document.layout_viewports(layout)
            if viewport.on and not viewport.perspective and viewport.factor is not None
        ]
        wanted = (*self.selection(document), self._last_entered.get((document.id, layout)))
        return next((v for v in wanted if v in shown), shown[0] if shown else None)

    def _viewports_changed(self, document: CadDocument) -> None:
        self.bus.publish(ViewportsChanged(document.id))
        # The current viewport's grid and snap are the drawing's now.
        self.bus.publish(GridSnapChanged(document.id, document.grid_snap))

    def set_units(self, document: CadDocument, units: CadUnits) -> CadChangeSet:
        """Sets ``document``'s units, as UNITS (ADR 0053 D1): an edit, one
        undo step, announced as ``DocumentChanged`` and ``UnitsChanged``.
        Units equal to the drawing's change nothing. A value the drawing
        cannot keep raises the core's error and changes nothing."""
        return self.edit(document, lambda d: d.set_units(units))

    def set_lineweight_display(self, document: CadDocument, shown: bool) -> None:
        """Shows or hides ``document``'s lineweights (LWDISPLAY, ADR 0047
        D1), saved with it but no edit: no undo step, and the drawing as
        modified as it was. Announced only when it changes."""
        if document.lineweight_display == shown:
            return
        document.lineweight_display = shown
        self.bus.publish(LineweightDisplayChanged(document.id, shown))

    @property
    def transparency_display(self) -> bool:
        """Whether transparency is shown (TRANSPARENCYDISPLAY, ADR 0048 D1)."""
        return self._transparency_display

    def set_transparency_display(self, shown: bool) -> None:
        """Shows or hides transparency in every drawing (TRANSPARENCYDISPLAY,
        ADR 0048 D1): the user's setting, no edit of any drawing. Announced
        only when it changes."""
        if self._transparency_display == shown:
            return
        self._transparency_display = shown
        self.bus.publish(TransparencyDisplayChanged(shown))

    @property
    def menu_bar(self) -> bool:
        """Whether the menu bar shows in the Ribbon layout (MENUBAR, ADR 0049
        D5)."""
        return self._menu_bar

    def set_menu_bar(self, shown: bool) -> None:
        """Shows or hides the menu bar in the Ribbon layout (MENUBAR, ADR
        0049 D5): the user's setting, no edit of any drawing. Announced only
        when it changes."""
        if self._menu_bar == shown:
            return
        self._menu_bar = shown
        self.bus.publish(MenuBarChanged(shown))

    @property
    def navigation_display(self) -> NavigationDisplay:
        """What shows over model space (NAVVCUBE, NAVBAR, VPCONTROL,
        UCSICON, ADR 0050 D1)."""
        return self._navigation

    def set_navigation_display(
        self,
        view_cube: bool | None = None,
        navigation_bar: bool | None = None,
        viewport_controls: bool | None = None,
        world_axes: bool | None = None,
    ) -> None:
        """Shows or hides the view cube, the navigation bar, the viewport
        controls or the world axes, in every viewport: the user's settings,
        no edit of any drawing. What is not given stays. Announced only when
        it changes."""
        now = self._navigation
        shown = NavigationDisplay(
            now.view_cube if view_cube is None else view_cube,
            now.navigation_bar if navigation_bar is None else navigation_bar,
            now.viewport_controls if viewport_controls is None else viewport_controls,
            now.world_axes if world_axes is None else world_axes,
        )
        if shown == now:
            return
        self._navigation = shown
        self.bus.publish(NavigationDisplayChanged(*shown))

    def block_used(self, source: CadDocument, name: str, how: str) -> None:
        """Tells everyone block ``name`` of ``source`` was created or
        inserted, as ``how`` says (``BlockUsed``)."""
        self.bus.publish(BlockUsed(source.id, name, source.path, how))

    def save(self, document: CadDocument, path: Path) -> None:
        """Saves as DWG or DXF, by the extension, and says so."""
        self.write(document, path)
        self.saved(document, path)

    def write(self, document: CadDocument, path: Path, look: PreviewLook | None = None) -> None:
        """Writes ``document`` to ``path``, a DWG with a preview drawn as
        ``look`` says, or as :attr:`preview_look` gives it (ADR 0063 D5).
        Safe in a worker thread when ``look`` is given."""
        document.save(path, look if look is not None else self.preview_look(document))

    def saved(self, document: CadDocument, path: Path) -> None:
        """Tells everyone ``document`` was saved to ``path`` (by work done
        elsewhere, e.g. on a worker thread)."""
        self.bus.publish(DocumentSaved(document.id, path))

    def close(self, document: CadDocument) -> None:
        """Closes it, discarding unsaved changes (ask first), with its block
        editors; the previous document becomes active, or for a block
        editor its drawing."""
        for editor in self.block_editors(document):
            self.close(editor)
        index = self._documents.index(document)
        parent = self._editors.pop(document.id, (None,))[0]
        document.close()
        self._documents.remove(document)
        self._selection.pop(document.id, None)
        self._crossing.pop(document.id, None)
        self._polygons.pop(document.id, None)
        self._history.pop(document.id, None)
        self._units.pop(document.id, None)
        self._layouts.pop(document.id, None)
        for key in [key for key in self._last_entered if key[0] == document.id]:
            del self._last_entered[key]
        self.bus.publish(DocumentClosed(document.id))
        if self._active == document:
            self._active = None
            following = self._documents[max(0, index - 1)] if self._documents else None
            self.activate(parent if parent is not None else following)
            if following is None:
                self.bus.publish(ActiveDocumentChanged(None))

    # Selection (ADR 0016 D3): per document, published as SelectionChanged.

    def selection(self, document: CadDocument) -> tuple[int, ...]:
        """The selected entities of ``document``, in the order selected."""
        return self._selection.get(document.id, ())

    def crossing_selection(self, document: CadDocument) -> list[tuple[int, CadBounds2]]:
        """The crossing windows that selected each still-selected entity."""
        return [
            (i, area) for i, areas in self._crossing.get(document.id, {}).items() for area in areas
        ]

    def crossing_polygons(self, document: CadDocument) -> list[tuple[int, tuple[Point, ...]]]:
        """Validated polygon provenance for every still-selected entity."""
        return [
            (entity_id, polygon)
            for entity_id, polygons in self._polygons.get(document.id, {}).items()
            for polygon in polygons
        ]

    def select(
        self,
        document: CadDocument,
        entity_ids: Iterable[int],
        crossing: CadBounds2 | None = None,
        *,
        polygon: tuple[Point, ...] | None = None,
    ) -> None:
        """Adds entities to the selection of ``document`` (a click, a window)."""
        with self._recorded(document.id):
            self._select(document, entity_ids, crossing, polygon)

    def _select(
        self,
        document: CadDocument,
        entity_ids: Iterable[int],
        crossing: CadBounds2 | None,
        polygon: tuple[Point, ...] | None,
    ) -> None:
        current = self.selection(document)
        if (
            crossing is None
            and polygon is None
            and isinstance(entity_ids, tuple)
            and entity_ids == current
            and not self._crossing.get(document.id)
            and not self._polygons.get(document.id)
        ):
            return
        ids = self._with_edges(document, entity_ids)
        current_ids = set(current)
        windows = self._crossing.setdefault(document.id, {})
        polygons = self._polygons.setdefault(document.id, {})
        for entity_id in ids:
            if crossing is None and polygon is None:
                windows.pop(entity_id, None)
                polygons.pop(entity_id, None)
            elif entity_id not in current_ids or entity_id in windows or entity_id in polygons:
                if crossing is not None:
                    windows.setdefault(entity_id, []).append(crossing)
                if polygon is not None:
                    polygons.setdefault(entity_id, []).append(polygon)
        added = tuple(dict.fromkeys(i for i in ids if i not in current_ids))
        self._set_selection(document.id, current + added)

    @staticmethod
    def _with_edges(document: CadDocument, entity_ids: Iterable[int]) -> tuple[int, ...]:
        """``entity_ids``, and with a viewport clipped to an object that
        object, or the viewport with it: they are one thing (ADR 0072 D4)."""
        ids = tuple(entity_ids)
        others = dict[int, int]()
        for viewport, edge in document.clipped_viewports() if document.is_open else ():
            others[viewport], others[edge] = edge, viewport
        if not others:
            return ids
        return tuple(dict.fromkeys(each for i in ids for each in (i, others.get(i, i))))

    def deselect(self, document: CadDocument, entity_ids: Iterable[int]) -> None:
        """Removes entities from the selection of ``document`` (Shift+click)."""
        with self._recorded(document.id):
            self._deselect(document, entity_ids)

    def _deselect(self, document: CadDocument, entity_ids: Iterable[int]) -> None:
        removed = set(self._with_edges(document, entity_ids))
        for i in removed:
            self._crossing.get(document.id, {}).pop(i, None)
            self._polygons.get(document.id, {}).pop(i, None)
        self._set_selection(
            document.id, tuple(i for i in self.selection(document) if i not in removed)
        )

    def clear_selection(self, document: CadDocument) -> None:
        """Empties the selection of ``document`` (Esc, the end of an editing
        command)."""
        self._crossing.pop(document.id, None)
        self._polygons.pop(document.id, None)
        self._set_selection(document.id, ())

    def begin_selection_history(self, document: CadDocument) -> None:
        """A command's "Select objects" opens: each selection operation from
        now on can be undone, as AutoCAD's Undo option."""
        self._history[document.id] = []

    def end_selection_history(self, document: CadDocument) -> None:
        """The prompt closed: no more undoing."""
        self._history.pop(document.id, None)

    def undo_selection(self, document: CadDocument) -> bool:
        """The selection as it was before its last operation since
        :meth:`begin_selection_history`; ``False`` if there was none."""
        steps = self._history.get(document.id)
        if not steps:
            return False
        selection, crossing, polygons = steps.pop()
        self._crossing[document.id] = {i: list(a) for i, a in crossing.items()}
        self._polygons[document.id] = {i: list(p) for i, p in polygons.items()}
        self._set_selection(document.id, selection)
        return True

    def _snapshot(self, document_id: int) -> _Snapshot:
        return (
            self._selection.get(document_id, ()),
            {i: tuple(a) for i, a in self._crossing.get(document_id, {}).items()},
            {i: tuple(p) for i, p in self._polygons.get(document_id, {}).items()},
        )

    @contextmanager
    def _recorded(self, document_id: int) -> Iterator[None]:
        """Runs a selection operation; while a history is open, remembers
        the state before it if it changed anything."""
        steps = self._history.get(document_id)
        before = self._snapshot(document_id) if steps is not None else None
        yield
        if steps is not None and before is not None and before != self._snapshot(document_id):
            steps.append(before)

    def _set_selection(self, document_id: int, entity_ids: tuple[int, ...]) -> None:
        provenances = (self._crossing.get(document_id), self._polygons.get(document_id))
        if any(provenances):
            kept = set(entity_ids)
            for provenance in provenances:
                if provenance:
                    for entity_id in tuple(provenance):
                        if entity_id not in kept:
                            del provenance[entity_id]
        if entity_ids != self._selection.get(document_id, ()):
            self._selection[document_id] = entity_ids
            self.bus.publish(SelectionChanged(document_id, entity_ids))

    def edit(
        self, document: CadDocument, operation: Callable[[CadDocument], CadChangeSet]
    ) -> CadChangeSet:
        """Runs one core operation on ``document`` and publishes what it did.
        The operation is one undo step; if it raises (a core error), nothing
        changed and nothing is published."""
        return self.report(document, operation(document))

    def report(self, document: CadDocument, changes: CadChangeSet) -> CadChangeSet:
        """Publishes what an operation on ``document`` did; returns it."""
        if not changes.is_empty:
            self.bus.publish(DocumentChanged(document.id, changes))
            if changes.document_changed:
                self.bus.publish(ActiveLayerChanged(document.id, document.current_layer.id))
                units = document.units
                if self._units.get(document.id) != units:
                    self._units[document.id] = units
                    self.bus.publish(UnitsChanged(document.id, units))
                self.follow_layouts(document)
            if changes.deleted:
                # What no longer exists is no longer selected (an erase, an
                # undo of a creation).
                self.deselect(document, changes.deleted)
            if changes.dissociated:
                # What they depended on is gone (ADR 0056 D3), as AutoCAD
                # says when it dissociates.
                count = len(changes.dissociated)
                self.bus.publish(
                    CommandMessage(tr("Objects no longer associative: {count}.", count=count))
                )
        return changes

    def follow_layouts(self, document: CadDocument) -> None:
        """Announces that the layouts, or the one in front, are others: made,
        renamed, deleted, or any of it undone (ADR 0072 D6)."""
        shown = self._layouts.get(document.id)
        now = _layouts_of(document)
        if shown == now:
            return
        self._layouts[document.id] = now
        if shown is not None and shown[0] != now[0]:
            self.clear_selection(document)
        self._viewports_changed(document)

    def _adopt(self, document: CadDocument) -> CadDocument:
        # The clocks may have gone forward or back since the last one.
        self._tell_calculation()
        self._documents.append(document)
        self._units[document.id] = document.units
        self._layouts[document.id] = _layouts_of(document)
        self.bus.publish(DocumentOpened(document.id, document.name, document.path))
        self.activate(document)
        return document
