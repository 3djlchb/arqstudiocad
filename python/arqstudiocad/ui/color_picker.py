"""The color selector (ADR 0071), one for layers, properties, tables and
dimensions, and what the rest of the interface calls a color."""

from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QItemSelectionModel, QRect, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.i18n import fold_name, tr
from arqstudiocad.ui.color_books import OWN, book_colors, book_names
from arqstudiocad.ui.color_fields import HueBar, Swatch, SwatchGrid, ToneField
from arqstudiocad.ui.command_icons import start_icon
from arqstudiocad.ui.custom_mark import palette_theme
from arqstudiocad.ui.dialog_look import Choice, dialog_sheet
from arqstudiocad.ui.panel_style import steady_icon

_MID, _BASE = QPalette.ColorRole.Mid, QPalette.ColorRole.Base
_RECENT_LIMIT = 8
_recent_colors: list[CadColor] = []


def color_name(color: CadColor) -> str:
    """Return a concise CAD label for an indexed or true color."""
    names = {
        1: tr("Red"),
        2: tr("Yellow"),
        3: tr("Green"),
        4: tr("Cyan"),
        5: tr("Blue"),
        6: tr("Magenta"),
        7: tr("White"),
        8: tr("Dark gray"),
        9: tr("Light gray"),
    }
    if color.index is not None:
        return names.get(color.index, str(color.index))
    if color.rgb is not None:
        return "{},{},{}".format(*color.rgb)
    if color.kind == "bylayer":
        return tr("ByLayer")
    if color.kind == "byblock":
        return tr("ByBlock")
    if color.kind == "none":
        return tr("None")
    return ""


def remember_color(color: CadColor) -> None:
    """Keep recently selected explicit colors for this application session."""
    if color.index is None and color.rgb is None:
        return
    if color in _recent_colors:
        _recent_colors.remove(color)
    _recent_colors.insert(0, color)
    del _recent_colors[_RECENT_LIMIT:]


def recent_colors() -> tuple[CadColor, ...]:
    """The most recently selected explicit colors, newest first."""
    return tuple(_recent_colors)


def matches_color(query: str, name: str, color: CadColor) -> bool:
    """Whether ``query`` finds ``color``, called ``name``: by its number
    alone when it is one, or by a part of the name or of its RGB."""
    needle = fold_name(query.strip())
    if not needle:
        return True
    if needle.isdecimal() and color.index is not None:
        return color.index == int(needle)
    rgb = color.display_rgb()
    texts = (fold_name(name), ",".join(map(str, rgb)), "#{:02x}{:02x}{:02x}".format(*rgb))
    # "255, 127, 0" finds what "255,127,0" does.
    return any(each in text for each in (needle, needle.replace(" ", "")) for text in texts)


def matching_index_colors(query: str) -> tuple[int, ...]:
    """ACI indices matching a name, index, or displayed RGB value."""
    colors = ((index, CadColor.from_index(index)) for index in range(1, 256))
    return tuple(index for index, c in colors if matches_color(query, color_name(c), c))


def _background_rgb(widget: QWidget) -> tuple[int, int, int]:
    rgba = cast(
        tuple[int, int, int, int],
        widget.palette().color(QPalette.ColorRole.Window).getRgb(),
    )
    return rgba[:3]


def color_details(color: CadColor) -> str:
    """The number and the RGB of a color, or its name when it has neither."""
    if color.index is None and color.rgb is None:
        return color_name(color)
    rgb = ", ".join(str(channel) for channel in color.display_rgb())
    if color.index is not None:
        return tr("ACI {index} · RGB: {rgb}", index=color.index, rgb=rgb)
    return tr("RGB: {rgb}", rgb=rgb)


class _Card(QPushButton):
    """The color there was, or the new one: painted with it, its name over."""

    def __init__(self, title: str) -> None:
        super().__init__()
        self._title = title
        self.setAutoDefault(False)
        self.setMinimumHeight(56)

    def show_color(self, color: CadColor, rgb: tuple[int, int, int]) -> None:
        light = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2] > 140
        self.setText(f"{self._title}\n{color_details(color)}")
        self.setStyleSheet(
            "QPushButton, QPushButton:disabled {{ background: rgb({},{},{}); color: {};"
            " text-align: left; padding: 6px 10px; }}".format(*rgb, "#111" if light else "#fff")
        )


#: What the drawing's colors are ordered by.
RECENT_FIRST, MOST_USED, BY_NUMBER = "recent", "used", "number"
#: The tabs, in their order.
DRAWING, INDEX, RGB, BOOKS = range(4)


def drawing_orders() -> dict[str, str]:
    """The orders of the drawing's colors, and what each is called."""
    return {
        RECENT_FIRST: tr("Recent"),
        MOST_USED: tr("Most used"),
        BY_NUMBER: tr("By number"),
    }


class ColorPickerDialog(QDialog):
    """Chooses a color among the drawing's, the 255 of the index, any RGB
    and the books' (ADR 0071). ``document`` is where the first tab's come
    from; without one it has the last ones chosen."""

    def __init__(
        self,
        current: CadColor | None = None,
        *,
        allow_special: bool = True,
        document: CadDocument | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("color_picker_dialog")
        self.setWindowTitle(tr("Select color"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._allow_special = allow_special
        self._first = current or CadColor.from_index(7)
        self._selected = self._first
        #: The hue the RGB tab is on: a gray has none, and keeps it.
        self._hue = 0.0
        self._used = [] if document is None else document.used_colors()
        self._ground = _background_rgb(self)
        self._filling = False
        #: The field of the RGB tab being typed in: it is left as it is.
        self._typed: QLineEdit | None = None

        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(True)
        for name in (tr("Drawing"), tr("Index (ACI)"), tr("RGB"), tr("Books")):
            self.tabs.addTab(name)
        self.before, self.after = _Card(tr("Current color")), _Card(tr("New color"))
        self.before.setToolTip(tr("Go back to this color"))
        self.before.clicked.connect(lambda: self._select(self._first))
        self.after.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        cards = QHBoxLayout()
        cards.setSpacing(0)
        cards.addWidget(self.before, 1)
        cards.addWidget(self.after, 1)

        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText(tr("Search colors…"))
        self.search.textChanged.connect(lambda _text: self._refill())
        self.order = Choice("color.order")
        for key, name in drawing_orders().items():
            self.order.addItem(name, key)
        self.order.setAccessibleName(tr("Order"))
        self.order.currentIndexChanged.connect(lambda _at: self._refill())
        self.book = Choice("color.book")
        for key, name in book_names().items():
            self.book.addItem(name, key)
        self.book.setAccessibleName(tr("Books"))
        self.book.currentIndexChanged.connect(lambda _at: self._refill())
        self.as_grid = self._view_button("thumbnails", tr("Thumbnails"))
        self.as_list = self._view_button("list", tr("List"))
        self.as_grid.setChecked(True)
        views = QButtonGroup(self)
        views.addButton(self.as_grid)
        views.addButton(self.as_list)
        views.buttonToggled.connect(lambda _button, on: self._refill() if on else None)
        self.tools = QWidget()
        tools = QHBoxLayout(self.tools)
        tools.setContentsMargins(0, 0, 0, 0)
        tools.addWidget(self.search, 1)
        tools.addWidget(self.order)
        tools.addWidget(self.book)
        tools.addWidget(self.as_grid)
        tools.addWidget(self.as_list)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._named_page())
        self.pages.addWidget(self._index_page())
        self.pages.addWidget(self._rgb_page())

        box = QFrame()
        box.setObjectName("color_box")
        line, base = (self.palette().color(role).name() for role in (_MID, _BASE))
        box.setStyleSheet(f"#color_box {{ background: {base}; border: 1px solid {line}; }}")
        inside = QVBoxLayout(box)
        inside.addWidget(self.tools)
        inside.addWidget(self.pages, 1)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addLayout(cards)
        layout.addWidget(box, 1)
        layout.addWidget(buttons)
        self.tabs.currentChanged.connect(self._turn_to)
        self._select(self._first)
        self._turn_to(DRAWING)
        self._fit_to_screen(parent)

    def selected_color(self) -> CadColor:
        """The color the user chose, available after the dialog is accepted."""
        return self._selected

    def accept(self) -> None:
        remember_color(self._selected)
        super().accept()

    # The pages.

    def _view_button(self, icon: str, name: str) -> QToolButton:
        button = QToolButton()
        button.setCheckable(True)
        button.setAutoRaise(True)
        button.setIcon(start_icon(icon, palette_theme(self.palette())))
        button.setToolTip(name)
        button.setAccessibleName(name)
        return button

    def _grid(self, columns: int, cell: QSize, gap: int, name: str) -> SwatchGrid:
        grid = SwatchGrid(columns, cell, gap, self)
        grid.setAccessibleName(name)
        grid.picked.connect(self._select)
        grid.taken.connect(self.accept)
        return grid

    def _named_page(self) -> QWidget:
        """The drawing's colors, or a book's, as a grid or a list."""
        self.grid = self._grid(8, QSize(40, 28), 8, tr("Colors"))
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid)
        # Its frame's base, not the window's color.
        scroll.viewport().setBackgroundRole(_BASE)
        self.grid.setBackgroundRole(_BASE)
        self.grid_page = scroll
        self.list = QListWidget()
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setIconSize(QSize(32, 16))
        self.list.setAccessibleName(tr("Colors"))
        self.list.currentItemChanged.connect(self._row_chosen)
        self.list.itemDoubleClicked.connect(lambda _item: self.accept())
        self._nothing = QLabel()
        self._nothing.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._nothing.setWordWrap(True)
        self.named = QStackedWidget()
        for widget in (self.grid_page, self.list, self._nothing):
            self.named.addWidget(widget)
        return self.named

    def _index_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        first = QHBoxLayout()
        square = QSize(27, 26)
        self.standard = self._grid(9, square, 4, tr("Standard colors"))
        first.addWidget(self.standard)
        first.addStretch(1)
        self.special: dict[CadColor, QPushButton] = {}
        if self._allow_special:
            for color in (CadColor.by_layer(), CadColor.by_block()):
                button = QPushButton(color_name(color))
                button.setCheckable(True)
                button.setAutoDefault(False)
                # Narrower than a dialog's: two beside the nine colors.
                button.setStyleSheet("QPushButton { padding: 4px 7px; min-width: 0; }")
                button.clicked.connect(lambda _on=False, c=color: self._select(c))
                self.special[color] = button
        self.families = self._grid(24, QSize(15, 20), 1, tr("Index colors"))
        self.grays = self._grid(6, square, 4, tr("Grayscale colors"))
        last = QHBoxLayout()
        last.addWidget(self.grays)
        last.addStretch(1)
        for button in self.special.values():
            last.addWidget(button)
        column.addLayout(first)
        column.addWidget(self.families)
        column.addLayout(last)
        column.addStretch(1)
        self.standard.show_swatches([self._indexed(index) for index in range(1, 10)])
        # A column for each family, its ten shades down.
        shades = [10 + family * 10 + shade for shade in range(10) for family in range(24)]
        self.families.show_swatches([self._indexed(index) for index in shades])
        self.grays.show_swatches([self._indexed(index) for index in range(250, 256)])
        return page

    def _rgb_page(self) -> QWidget:
        page = QWidget()
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        self.tone, self.hue = ToneField(), HueBar()
        self.tone.setAccessibleName(tr("Saturation and brightness"))
        self.hue.setAccessibleName(tr("Hue"))
        self.tone.changed.connect(self._toned)
        self.hue.changed.connect(self._hued)
        column.addWidget(self.tone, 1)
        column.addWidget(self.hue)
        fields = QGridLayout()
        self.channels: list[QLineEdit] = []
        for at, name in enumerate((tr("Red"), tr("Green"), tr("Blue"))):
            box = QLineEdit()
            box.setMaxLength(3)
            box.setAccessibleName(name)
            box.textEdited.connect(lambda _text, b=box: self._typed_channels(b))
            box.editingFinished.connect(self._show_numbers)
            self.channels.append(box)
            fields.addWidget(QLabel(name), 0, at)
            fields.addWidget(box, 1, at)
        self.code = QLineEdit()
        self.code.setMaxLength(7)
        self.code.setAccessibleName(tr("Code"))
        self.code.textEdited.connect(self._typed_code)
        self.code.editingFinished.connect(self._show_numbers)
        fields.addWidget(QLabel(tr("Code")), 0, 3)
        fields.addWidget(self.code, 1, 3)
        for at, field in enumerate((*self.channels, self.code)):
            # As wide as their share of the page, not as they would like.
            field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            fields.setColumnStretch(at, 1)
        column.addLayout(fields)
        return page

    def _turn_to(self, tab: int) -> None:
        self.pages.setCurrentIndex({DRAWING: 0, INDEX: 1, RGB: 2, BOOKS: 0}[tab])
        self.tools.setVisible(tab != RGB)
        self.order.setVisible(tab == DRAWING)
        self.book.setVisible(tab == BOOKS)
        self.as_grid.setVisible(tab in (DRAWING, BOOKS))
        self.as_list.setVisible(tab in (DRAWING, BOOKS))
        if self.search.text():
            self.search.clear()
        else:
            self._refill()

    # The colors of a page.

    def _rgb_of(self, color: CadColor) -> tuple[int, int, int]:
        return color.display_rgb(self._ground)

    def _swatch(self, color: CadColor, name: str, note: str = "") -> Swatch:
        details = color_details(color)
        tip = "\n".join(dict.fromkeys(each for each in (name, details, note) if each))
        return Swatch(color, name, self._rgb_of(color), tip, note)

    def _indexed(self, index: int) -> Swatch:
        color = CadColor.from_index(index)
        return self._swatch(color, color_name(color) if index < 10 else "")

    def _drawing_swatches(self) -> list[Swatch]:
        recent = recent_colors()
        rows = [*self._used]
        there = {color for color, _layers, _objects in rows}
        rows += [(color, 0, 0) for color in recent if color not in there]
        keys: dict[str, Callable[[tuple[CadColor, int, int]], tuple[int, ...]]] = {
            RECENT_FIRST: lambda r: (
                recent.index(r[0]) if r[0] in recent else len(recent),
                -r[1] - r[2],
            ),
            MOST_USED: lambda r: (-r[1] - r[2],),
            BY_NUMBER: lambda r: (256 if r[0].index is None else r[0].index, *(r[0].rgb or ())),
        }
        rows.sort(key=keys[self.order.currentData()])

        def swatch(color: CadColor, layers: int, objects: int) -> Swatch:
            name = color_name(color)
            if color.index is not None and color.index > 9:
                name = tr("Color {name}", name=name)
            elif color.rgb is not None:
                name = color_details(color)
            note = tr("Layers: {layers} · Objects: {objects}", layers=layers, objects=objects)
            return self._swatch(color, name, note if layers + objects else tr("Not in use"))

        return [swatch(*row) for row in rows]

    def _refill(self) -> None:
        """The colors of the tab in front that the search finds."""
        query, tab = self.search.text(), self.tabs.currentIndex()
        if tab == RGB:
            return
        if tab == INDEX:
            found = set(matching_index_colors(query))
            for grid in (self.standard, self.families, self.grays):
                places = enumerate(grid.swatches)
                grid.dim(frozenset(at for at, each in places if each.color.index not in found))
            return
        if tab == DRAWING:
            all_of_them = self._drawing_swatches()
        else:
            named = book_colors(self.book.currentData())
            all_of_them = [self._swatch(color, name) for name, color in named]
        shown = [each for each in all_of_them if matches_color(query, each.name, each.color)]
        self.grid.show_swatches(shown)
        self.grid.choose(self._selected)
        self._filling = True
        self.list.clear()
        for each in shown:
            text = f"{each.name}    {each.note}" if each.note else each.name
            item = QListWidgetItem(self._sample(each.rgb), text)
            item.setData(Qt.ItemDataRole.UserRole, each.color)
            item.setToolTip(each.tip)
            self.list.addItem(item)
        self._filling = False
        self._mark_row()
        self._nothing.setText(
            tr("No colors match your search.")
            if all_of_them
            else tr("Yours are here once you save them in the Hatch Manager.")
            if tab != DRAWING and self.book.currentData() == OWN
            else tr("No recent colors")
        )
        page: QWidget = self.list if self.as_list.isChecked() else self.grid_page
        self.named.setCurrentWidget(page if shown else self._nothing)

    def _sample(self, rgb: tuple[int, int, int]) -> QIcon:
        picture = QPixmap(32, 16)
        picture.fill(self.palette().color(_MID))
        inside = QPixmap(30, 14)
        inside.fill(QColor(*rgb))
        painter = QPainter(picture)
        painter.drawPixmap(QRect(1, 1, 30, 14), inside)
        painter.end()
        return steady_icon(picture)

    # The color chosen.

    def _select(self, color: CadColor) -> None:
        self._selected = color
        self.before.show_color(self._first, self._rgb_of(self._first))
        self.after.show_color(color, self._rgb_of(color))
        for grid in (self.grid, self.standard, self.families, self.grays):
            grid.choose(color)
        for special, button in self.special.items():
            button.setChecked(special == color)
        self._mark_row()
        self._show_rgb(QColor(*self._rgb_of(color)))

    def _mark_row(self) -> None:
        self._filling = True
        rows = (self.list.item(at) for at in range(self.list.count()))
        row = next((r for r in rows if r.data(Qt.ItemDataRole.UserRole) == self._selected), None)
        if row is None:
            self.list.setCurrentRow(-1, QItemSelectionModel.SelectionFlag.Clear)
        else:
            self.list.setCurrentItem(row)
        self._filling = False

    def _row_chosen(self, item: QListWidgetItem | None, _before: QListWidgetItem | None) -> None:
        if not self._filling and item is not None:
            self._select(item.data(Qt.ItemDataRole.UserRole))

    def _show_rgb(self, shown: QColor) -> None:
        """The RGB tab's fields as ``shown``, none of them heard."""
        if shown.hsvHueF() >= 0:
            self._hue = shown.hsvHueF()
        self.tone.show_tone(self._hue, shown.hsvSaturationF(), shown.valueF())
        self.hue.show_hue(self._hue)
        self._show_numbers()

    def _show_numbers(self) -> None:
        """The three numbers and the code, but for the one being typed."""
        rgb = self._rgb_of(self._selected)
        fields = [*zip(self.channels, map(str, rgb), strict=True)]
        fields.append((self.code, "#{:02X}{:02X}{:02X}".format(*rgb)))
        for field, text in fields:
            if field is not self._typed:
                field.setText(text)

    def _take_rgb(self, color: QColor) -> None:
        self._select(CadColor.from_rgb(color.red(), color.green(), color.blue()))

    def _toned(self, saturation: float, light: float) -> None:
        hue = self._hue
        self._take_rgb(QColor.fromHsvF(hue, saturation, light))
        # The color rounds what the mouse says: it stays where it was put.
        self._hue = hue
        self.tone.show_tone(hue, saturation, light)
        self.hue.show_hue(hue)

    def _hued(self, hue: float) -> None:
        shown = QColor(*self._rgb_of(self._selected))
        saturation, light = shown.hsvSaturationF(), shown.valueF()
        self._hue = hue
        self._toned(saturation, light)

    def _typed_channels(self, box: QLineEdit) -> None:
        texts = [each.text() for each in self.channels]
        if all(text.isdecimal() and int(text) <= 255 for text in texts):
            red, green, blue = map(int, texts)
            self._typed_rgb(box, QColor(red, green, blue))

    def _typed_code(self, text: str) -> None:
        digits = text.strip().removeprefix("#")
        if len(digits) == 6 and all(each in "0123456789abcdefABCDEF" for each in digits):
            self._typed_rgb(self.code, QColor(f"#{digits}"))

    def _typed_rgb(self, field: QLineEdit, color: QColor) -> None:
        self._typed = field
        self._take_rgb(color)
        self._typed = None

    def _fit_to_screen(self, parent: QWidget | None) -> None:
        """No larger than the screen it opens on, and over its window."""
        anchor = parent.window() if parent is not None else None
        screen = anchor.screen() if anchor is not None else QApplication.primaryScreen()
        size = self.sizeHint().expandedTo(QSize(440, 560))
        if screen is not None:
            free = screen.availableGeometry()
            size = size.boundedTo(QSize(free.width() - 32, free.height() - 48))
        self.resize(size)
        if screen is None or anchor is None:
            return
        at = QRect(self.pos(), size)
        at.moveCenter(anchor.frameGeometry().center())
        at.moveLeft(min(max(at.left(), free.left()), free.right() - size.width() + 1))
        at.moveTop(min(max(at.top(), free.top()), free.bottom() - size.height() + 1))
        self.move(at.topLeft())
