"""A drawing's model space as its tiled viewports (ADR 0052): one
:class:`~arqstudiocad.ui.viewport.Viewport` for each viewport the drawing
keeps, placed where the drawing says on the widget, the current one with
the controls.

The drawing is the truth: :meth:`ModelSpace.arrange` reads its viewports
again after a layout is chosen, two are joined or another becomes
current, keeps the views of those still there and makes the new ones
with the window's factory, which connects them as the window connects
every viewport.

At its foot, the strip of the drawing's layouts (ADR 0072 D2). While one is
in front, its sheet takes the place of the tiled viewports: one more
:class:`Viewport`, made the first time it is shown and kept afterwards.
"""

from collections.abc import Callable

from PySide6.QtCore import QRect
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadDocument
from arqstudiocad.ui.layout_tabs import LayoutTabs
from arqstudiocad.ui.viewport import Viewport

#: A tiled viewport as the core gives it: its identity, its lower left and
#: upper right corners on the unit square, Y up.
type Tile = tuple[int, tuple[float, float], tuple[float, float]]


class ModelSpace(QWidget):
    """The tab of a drawing: its tiled viewports side by side, or the sheet
    of the layout in front, over the strip of its layouts."""

    def __init__(
        self,
        document: CadDocument,
        make_pane: Callable[[int | None], Viewport],
        parent: QWidget | None = None,
        make_sheet: Callable[[int], Viewport] | None = None,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self._make_pane = make_pane
        #: Makes a layout's sheet; ``None`` for a drawing shown without its
        #: layouts, as a block's in the block editor.
        self._make_sheet = make_sheet
        #: The sheets shown so far, by their layout.
        self.sheets: dict[int, Viewport] = {}
        self._front: int | None = None
        #: The layout last in front, still there or not.
        self.last_layout: int | None = None
        #: What was in front before: a layout, still there or not, or
        #: ``None``, Model.
        self.previous: int | None = None
        #: The strip of the layouts, or ``None`` without them.
        self.layout_tabs = LayoutTabs(self) if make_sheet is not None else None
        #: The viewports shown, by the drawing's identity of each; ``None``
        #: for a drawing that keeps none.
        self.panes: dict[int | None, Viewport] = {}
        self._tiles: list[Tile] = []
        self.arrange()

    @property
    def current(self) -> Viewport:
        """The view commands use: the sheet in front, or the current tiled
        viewport's."""
        return self.model_current if self._front is None else self.sheets[self._front]

    @property
    def front(self) -> int | None:
        """The layout in front; ``None`` for Model."""
        return self._front

    @property
    def model_current(self) -> Viewport:
        """The current tiled viewport's view, in front or not."""
        first = self._tiles[0][0] if self._tiles else None
        return self.panes[first]

    def pane_list(self) -> list[Viewport]:
        """Every view made for the drawing, the current one first."""
        front = [] if self._front is None else [self.sheets[self._front]]
        behind = [sheet for key, sheet in self.sheets.items() if key != self._front]
        if not self._tiles:
            return [*front, self.panes[None], *behind]
        return [*front, *(self.panes[tile[0]] for tile in self._tiles), *behind]

    def _arrange_sheets(self) -> list[Viewport]:
        """The strip and the sheet in front as the drawing says; returns the
        sheet if it was made now."""
        if self.layout_tabs is None or self._make_sheet is None or not self.document.is_open:
            return []
        layouts = [(layout.id, layout.name) for layout in self.document.layouts]
        kept = {layout for layout, _ in layouts}
        front = self.document.front_layout
        front = front if front in kept else None
        if front != self._front:
            self.previous = self._front
        self._front = front
        if self._front is not None:
            self.last_layout = self._front
        for gone in [key for key in self.sheets if key not in kept]:
            self._drop_sheet(gone)
        made = []
        if self._front is not None and self._front not in self.sheets:
            sheet = self._make_sheet(self._front)
            sheet.setParent(self)
            self.sheets[self._front] = sheet
            made.append(sheet)
        self.layout_tabs.show_layouts(layouts, self._front)
        return made

    def _drop_sheet(self, layout: int) -> None:
        sheet = self.sheets.pop(layout)
        sheet.hide()
        sheet.deleteLater()

    def renew_sheets(self) -> list[Viewport]:
        """Makes the sheets again, their paper being another (Options)."""
        for layout in list(self.sheets):
            self._drop_sheet(layout)
        return self.arrange()

    def arrange(self) -> list[Viewport]:
        """Shows the drawing's viewports, or the sheet in front, as it keeps
        them now; returns the views made for those new to it."""
        sheets = self._arrange_sheets()
        self._tiles = list(self.document.viewports) if self.document.is_open else []
        wanted: list[int | None] = [tile[0] for tile in self._tiles] or [None]
        made = []
        for gone in [key for key in self.panes if key not in wanted]:
            pane = self.panes.pop(gone)
            pane.hide()
            pane.deleteLater()
        for key in wanted:
            if key not in self.panes:
                pane = self._make_pane(key)
                pane.setParent(self)
                self.panes[key] = pane
                made.append(pane)
        framed = len(wanted) > 1
        for index, key in enumerate(wanted):
            pane = self.panes[key]
            pane.set_tiled(index == 0, framed)
        # What goes is hidden before what comes is shown.
        views = [(self._front is None, pane) for pane in self.panes.values()]
        views += [(key == self._front, sheet) for key, sheet in self.sheets.items()]
        for shown, view in sorted(views, key=lambda each: each[0]):
            if view.on_sheet:
                view.set_in_front(shown)
                view.follow_space()
            view.setVisible(shown)
        self._place()
        return [*sheets, *made]

    @property
    def area(self) -> QRect:
        """Where the drawing is shown: all but the strip of its layouts."""
        strip = 0
        if self.layout_tabs is not None:
            strip = min(self.layout_tabs.sizeHint().height(), self.height())
        return QRect(0, 0, self.width(), self.height() - strip)

    def _place(self) -> None:
        area = self.area
        width, height = area.width(), area.height()
        if self.layout_tabs is not None:
            self.layout_tabs.setGeometry(0, height, width, self.height() - height)
        for sheet in self.sheets.values():
            sheet.setGeometry(area)
        if not self._tiles:
            self.panes[None].setGeometry(0, 0, width, height)
            return
        for key, low, high in self._tiles:
            # Edges rounded once, so neighbours meet without a gap.
            left, right = round(low[0] * width), round(high[0] * width)
            top, bottom = round((1 - high[1]) * height), round((1 - low[1]) * height)
            self.panes[key].setGeometry(left, top, right - left, bottom - top)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._place()
