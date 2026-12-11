"""A drawing's model space as its tiled viewports (ADR 0052): one
:class:`~arqstudiocad.ui.viewport.Viewport` for each viewport the drawing
keeps, placed where the drawing says on the widget, the current one with
the controls.

The drawing is the truth: :meth:`ModelSpace.arrange` reads its viewports
again after a layout is chosen, two are joined or another becomes
current, keeps the views of those still there and makes the new ones
with the window's factory, which connects them as the window connects
every viewport.
"""

from collections.abc import Callable

from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadDocument
from arqstudiocad.ui.viewport import Viewport

#: A tiled viewport as the core gives it: its identity, its lower left and
#: upper right corners on the unit square, Y up.
type Tile = tuple[int, tuple[float, float], tuple[float, float]]


class ModelSpace(QWidget):
    """The tab of a drawing: its tiled viewports side by side."""

    def __init__(
        self,
        document: CadDocument,
        make_pane: Callable[[int | None], Viewport],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.document = document
        self._make_pane = make_pane
        #: The viewports shown, by the drawing's identity of each; ``None``
        #: for a drawing that keeps none.
        self.panes: dict[int | None, Viewport] = {}
        self._tiles: list[Tile] = []
        self.arrange()

    @property
    def current(self) -> Viewport:
        """The current viewport's view, the one commands use."""
        first = self._tiles[0][0] if self._tiles else None
        return self.panes[first]

    def pane_list(self) -> list[Viewport]:
        """Every viewport's view, the current one first."""
        if not self._tiles:
            return [self.panes[None]]
        return [self.panes[tile[0]] for tile in self._tiles]

    def arrange(self) -> list[Viewport]:
        """Shows the drawing's viewports as it keeps them now; returns the
        views made for viewports new to it."""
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
            pane.show()
        self._place()
        return made

    def _place(self) -> None:
        width, height = self.width(), self.height()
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
