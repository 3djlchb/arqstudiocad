"""How a table's cells look, in the Table Editor tab (ADR 0069 D5): the
panel of colors for their texts or their fill, and the list of formats for
their numbers. What changes the cells is in
:mod:`arqstudiocad.ui.table_tools`.
"""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPixmap
from PySide6.QtWidgets import QGridLayout, QPushButton, QToolButton, QVBoxLayout, QWidget

from arqstudiocad.core import CadColor, CadDocument, CadNumberFormat
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_picker import ColorPickerDialog, color_name, remember_color
from arqstudiocad.ui.panel_style import steady_icon
from arqstudiocad.ui.ribbon import IconMenu

#: Commas in thousands, as the $ and the other currencies are written.
CURRENCY = CadNumberFormat("currency", 2, True, "$ ")
PERCENT = CadNumberFormat("percent", 0, False, "", "%")


def number_formats() -> tuple[tuple[str, CadNumberFormat | None], ...]:
    """The formats the list offers, by name; None: as each is typed."""
    return (
        (tr("General"), None),
        (tr("Number"), CadNumberFormat()),
        (tr("Number with commas"), CadNumberFormat(thousands=True)),
        (tr("Percent"), PERCENT),
        (tr("Currency, {sign}", sign="$"), CURRENCY),
        (tr("Currency, {sign}", sign="€"), CadNumberFormat("currency", 2, True, "", " €")),
        (tr("Currency, {sign}", sign="S/"), CadNumberFormat("currency", 2, True, "S/ ")),
        (tr("Length, {unit}", unit="m"), CadNumberFormat("distance", after=" m")),
        (tr("Area, {unit}", unit="m²"), CadNumberFormat("area", after=" m²")),
        (tr("Volume, {unit}", unit="m³"), CadNumberFormat("volume", after=" m³")),
    )


def format_at(number: CadNumberFormat | None) -> int:
    """Where the list has ``number``, whatever its decimals; one with no
    more than its commas changed is still what it was. -1: nowhere."""
    offered = [each for _name, each in number_formats()]
    if number is None:
        return offered.index(None)

    def like(each: CadNumberFormat | None, commas: bool) -> bool:
        return (
            each is not None
            and (each.kind, each.before, each.after) == (number.kind, number.before, number.after)
            and (each.thousands == number.thousands or not commas)
        )

    for commas in (True, False):
        found = next((at for at, each in enumerate(offered) if like(each, commas)), None)
        if found is not None:
            return found
    return -1


class NumberFormatList(Dropdown):
    """The formats for the numbers of the cells selected, that of the first
    one shown; Custom for one of none of these."""

    KEY = "ribbon.number_format"

    #: One was chosen: a :class:`CadNumberFormat`, or None for General.
    chosen = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(self.KEY, parent)
        self._number: CadNumberFormat | None = None
        self.activated.connect(self._pick)
        self.retranslate()

    def retranslate(self) -> None:
        self.setAccessibleName(tr("Number format"))
        self.setPlaceholderText(tr("Custom format"))
        self.clear()
        for name, _format in number_formats():
            self.addItem(name)
        self.show_format(self._number)

    def show_format(self, number: CadNumberFormat | None) -> None:
        self._number = number
        self.setCurrentIndex(format_at(number))

    def _pick(self, index: int) -> None:
        self.chosen.emit(number_formats()[index][1])


#: The panel's colors (the mockup's, 2026-12-23): seven hues, each lighter
#: and darker, and a row of plain ones.
_HUES = ("#595959", "#4A90D0", "#E8762C", "#9A9A9A", "#F0B400", "#3F67BE", "#69A644")
_PLAIN = ("#000000", "#FFFFFF", "#C00000", "#FF0000", "#FFFF00", "#00B0F0", "#7030A0")
#: How much white, or black, goes into each row of them.
_SHADES = ((255, 0.8), (255, 0.6), (255, 0.3), (0, 0.0), (0, 0.3), (0, 0.55))
COLUMNS = len(_HUES)
SWATCH = QSize(22, 16)


def palette() -> tuple[CadColor, ...]:
    """The panel's colors, row by row."""

    def channels(name: str) -> tuple[int, int, int]:
        color = QColor(name)
        return color.red(), color.green(), color.blue()

    shades = [
        CadColor.from_rgb(*(round(c + (end - c) * part) for c in channels(hue)))
        for end, part in _SHADES
        for hue in _HUES
    ]
    return (*shades, *(CadColor.from_rgb(*channels(name)) for name in _PLAIN))


class _Swatch(QToolButton):
    """A color of the panel: its arrows and Enter are the panel's."""

    def __init__(self, color: CadColor) -> None:
        super().__init__()
        self.color = color
        self.setAutoRaise(True)
        self.setIconSize(SWATCH)
        self.setFixedSize(SWATCH.width() + 6, SWATCH.height() + 6)
        picture = QPixmap(SWATCH)
        picture.fill(QColor(*color.display_rgb()))
        painter = QPainter(picture)
        painter.setPen(QColor("#7A818B"))
        painter.drawRect(0, 0, SWATCH.width() - 1, SWATCH.height() - 1)
        painter.end()
        self.setIcon(steady_icon(picture))
        self.setToolTip(color_name(color))
        self.setAccessibleName(tr("Color {name}", name=color_name(color)))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        event.ignore()


class ColorPanel(IconMenu):
    """The colors for the cells' texts, or for their fill: what their table
    style says first, the colors in a grid, and any other. ``pick`` hears the
    one chosen, None the table style's, which is not offered without
    ``any_way``; ``current`` says the one they have, and ``drawing`` the
    drawing, whose colors the selector shows."""

    def __init__(
        self,
        parent: QWidget,
        fill: bool,
        pick: Callable[[CadColor | None], object],
        current: Callable[[], CadColor | None],
        drawing: Callable[[], CadDocument | None] = lambda: None,
        any_way: bool = True,
    ) -> None:
        super().__init__(parent)
        self._drawing, self._any_way = drawing, any_way
        self._fill, self._pick, self._current = fill, pick, current
        self.aboutToShow.connect(self.retranslate)

    def fill(self) -> QWidget:
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(6, 6, 6, 6)
        column.setSpacing(4)
        #: The buttons with a name, by what they do.
        self.named: dict[str, QPushButton] = {}

        def add(key: str, run: Callable[[], None]) -> None:
            button = self.named[key] = QPushButton()
            button.setObjectName(f"color_{key}")
            button.setAutoDefault(False)
            button.clicked.connect(run)
            column.addWidget(button)

        if self._any_way:
            add("style", partial(self._take, None))
        if self._fill:
            add("none", partial(self._take, CadColor.none()))
        grid = QGridLayout()
        grid.setSpacing(0)
        for at, color in enumerate(palette()):
            swatch = _Swatch(color)
            swatch.clicked.connect(partial(self._take, color))
            grid.addWidget(swatch, at // COLUMNS, at % COLUMNS)
            self.buttons.append(swatch)
        column.addLayout(grid)
        add("more", self._more)
        return body

    def retranslate(self) -> None:
        names = {
            "style": tr("Fill of the table style") if self._fill else tr("Automatic"),
            "none": tr("No fill"),
            "more": tr("More colors…"),
        }
        for key, button in self.named.items():
            button.setText(names[key])

    def _take(self, color: CadColor | None) -> None:
        self.close()
        self._pick(color)

    def _more(self) -> None:
        self.close()
        now = self._current()
        given = now if now is not None and now.kind in ("index", "rgb") else None
        picker = ColorPickerDialog(
            given, allow_special=False, document=self._drawing(), parent=self.window()
        )
        if picker.exec() == ColorPickerDialog.DialogCode.Accepted:
            color = picker.selected_color()
            remember_color(color)
            self._pick(color)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        """Up and down go along a column of the grid; from its ends, to the
        buttons over it and under it."""
        at = self.focusWidget()
        step = {Qt.Key.Key_Up: -COLUMNS, Qt.Key.Key_Down: COLUMNS}.get(Qt.Key(event.key()))
        if step is None or not isinstance(at, _Swatch):
            super().keyPressEvent(event)
            return
        to = self.buttons.index(at) + step
        if to < 0:
            over = next(iter(self.named.values()))
            if self._fill:
                over = self.named["none"]
            over.setFocus(Qt.FocusReason.TabFocusReason)
        elif to >= len(self.buttons):
            self.named["more"].setFocus(Qt.FocusReason.TabFocusReason)
        else:
            self.buttons[to].setFocus(Qt.FocusReason.TabFocusReason)
