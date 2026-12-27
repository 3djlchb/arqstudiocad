"""The list of colors of the style dialogs: none, or ByBlock and ByLayer, the
usual ones, those used lately, and Select Color…"""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadColor
from arqstudiocad.i18n import tr
from arqstudiocad.ui.color_picker import color_name, remember_color
from arqstudiocad.ui.dialog_look import Choice
from arqstudiocad.ui.layers_panel import quick_color_choices, swatch

#: "Select Color…" in the list.
MORE_COLORS = "more"


class ColorChoice(Choice):
    """A list of colors. With ``without``, its first entry is that text, for
    no color (None), in place of ByBlock. ``pick`` asks for any other, from
    the one shown; None if cancelled."""

    #: One was chosen: a :class:`CadColor`, or None.
    chosen = Signal(object)

    def __init__(
        self,
        key: str,
        pick: Callable[[CadColor], CadColor | None],
        without: str = "",
        by_layer: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(key, parent)
        self._pick = pick
        self._without = without
        self._by_layer = by_layer
        self._color: CadColor | None = None if without else CadColor.by_block()
        self.activated.connect(self._activated)
        self.show_color(self._color)

    def color(self) -> CadColor | None:
        """The one shown."""
        return self._color

    def show_color(self, color: CadColor | None) -> None:
        """Shows ``color``, adding it when the list has not got it."""
        self._color = color
        first = [None if self._without else CadColor.by_block()]
        colors = [*first, *([CadColor.by_layer()] if self._by_layer else [])]
        colors += quick_color_choices()
        if color is not None and color not in colors:
            colors.append(color)
        self.blockSignals(True)
        self.clear()
        for each in colors:
            if each is None:
                self.addItem(self._without)
            else:
                self.addItem(swatch(each), color_name(each), each)
        self.addItem(tr("Select Color…"), MORE_COLORS)
        # By equality: Qt's findData compares Python objects by identity.
        self.setCurrentIndex(next(i for i, c in enumerate(colors) if c == color))
        self.blockSignals(False)

    def _activated(self, index: int) -> None:
        color = self.itemData(index)
        if color == MORE_COLORS:
            color = self._pick(self._color or CadColor.by_block())
            if color is None:  # cancelled
                self.show_color(self._color)
                return
        if self._without and color == CadColor.by_block():
            color = None
        if isinstance(color, CadColor):
            remember_color(color)
        self.show_color(color)
        self.chosen.emit(color)


__all__ = ["ColorChoice"]
