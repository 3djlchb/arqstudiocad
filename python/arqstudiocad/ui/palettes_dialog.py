"""Palette Settings (PALETTES; maintainer, 2026-12-14, proposal A of the
canvas board with modes and order; ADR 0058): two pages. On the first,
Palette Layout, every palette of the window in one list. Each row has a
box that opens or closes its palette, its mode: a tab sharing a place with
others, stacked along its side, or floating (the command line: docked or
floating), and its side of the viewport: right, left, top or bottom (the
command line: top or bottom), where a floating one docks again. Dragging a
row sets the order, the tabs' from left to right and the stacked
palettes' along their side. Beside the list, the window in small
(``palette_preview``), which edits the sizes too. The second page, Custom
Palettes, makes the user's own palettes (``custom_palettes_page``).

A palette marked opens in front, the cursor in it, its row tagged "In
front"; a double click on a row brings its palette to the front, opening
it if it was closed. Closing the one in front passes the front to another
open one. Changes apply at once; the dialog is not modal, so it may stay
open while drawing, and it follows the palettes as they change
elsewhere, the front one too: the palette holding the focus in the window.

As the approved boards draw it (2026-12-14): a grip, the box, the icon and
the name, "In front" in the accent color, the modes, under the headers
Palette and Mode; an open palette's row framed in the selection color, the
front one ringed twice; the chosen mode filled, the modes of a closed
palette faint; an orange line where a dragged row will land."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QFont,
    QIcon,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTabWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from arqstudiocad.i18n import tr
from arqstudiocad.ui.palette_layout import (
    BOTTOM,
    DOCKED,
    FLOAT,
    LEFT,
    LOCATIONS,
    PANEL_MODES,
    RIGHT,
    STACK,
    TAB,
    TOP,
)
from arqstudiocad.ui.palette_preview import PalettePreview

#: The list's columns: the grip, the box with the icon and name, "In
#: front", the modes, the sides.
GRIP, NAME, TAG, MODE, LOCATION = range(5)
#: The line where a dragged row lands, as the boards draw it.
DROP_COLOR = QColor("#FF8A1F")
#: How faint a closed palette's modes are.
FAINT = 0.55


def mode_titles() -> dict[str, str]:
    return {
        TAB: tr("Tab"),
        STACK: tr("Stacked"),
        FLOAT: tr("Floating"),
        DOCKED: tr("Docked"),
    }


def location_titles() -> dict[str, str]:
    """The sides, short, as the location buttons show them."""
    return {RIGHT: tr("R"), LEFT: tr("L"), TOP: tr("T"), BOTTOM: tr("B")}


def location_names() -> dict[str, str]:
    """The sides in full, as the buttons' tips and the sizes name them."""
    return {RIGHT: tr("Right"), LEFT: tr("Left"), TOP: tr("Top"), BOTTOM: tr("Bottom")}


@dataclass(frozen=True)
class Palette:
    """A palette the dialog lists: its name (``layers``), its dock, its
    icon for the current theme and the modes it may take."""

    name: str
    dock: QDockWidget
    icon: Callable[[], QIcon]
    modes: tuple[str, ...] = PANEL_MODES
    locations: tuple[str, ...] = LOCATIONS


@dataclass(frozen=True)
class PaletteHooks:
    """What the window does for the dialog."""

    #: Whether the palette is open: shown, folded, or collapsed to its side tab.
    is_open: Callable[[QDockWidget], bool]
    #: Opens the palette; in front, with the cursor in it, when asked.
    open: Callable[[QDockWidget, bool], None]
    #: Closes it.
    close: Callable[[QDockWidget], None]
    #: Its mode as the window shows it.
    mode: Callable[[QDockWidget], str]
    #: Puts it in another mode.
    set_mode: Callable[[QDockWidget, str], None]
    #: The palettes' order, by name, as the window shows it.
    order: Callable[[], list[str]]
    #: Places them in this order.
    set_order: Callable[[list[str]], None]
    #: Its side as the window shows it; a floating one's, where it docks.
    location: Callable[[QDockWidget], str]
    #: Puts it on another side.
    set_location: Callable[[QDockWidget, str], None]
    #: How thick a side is, None when nothing is docked there.
    side_size: Callable[[str], int | None]
    #: Makes a side so thick.
    set_side_size: Callable[[str, int], None]
    #: Puts every palette back where it was at first.
    reset: Callable[[], None]
    #: The window, drawn in the preview.
    window: QMainWindow


class UnselectedDelegate(QStyledItemDelegate):
    """Draws a cell as if never selected: the boards frame and ring the
    rows instead of filling the current one."""

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        plain = QStyleOptionViewItem(option)
        plain.state &= ~QStyle.StateFlag.State_Selected
        plain.state &= ~QStyle.StateFlag.State_HasFocus
        super().paint(painter, plain, index)


class PaletteList(QTreeWidget):
    """The rows, dragged by the mouse to change their order; dropped
    between rows only, never into one. An open palette's row is framed, the
    front one's ringed; Qt's own selection is not drawn."""

    def __init__(self, dropped: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dropped = dropped
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(False)
        self.setItemDelegate(UnselectedDelegate(self))
        #: The rows of the open palettes, and the front one's.
        self.open_rows: set[int] = set()
        self.front_row: int | None = None
        #: Where the dragged row will land, in the viewport; none outside a drag.
        self.drop_line: int | None = None

    def drawRow(  # noqa: N802 (Qt API)
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        plain = QStyleOptionViewItem(option)
        plain.state &= ~QStyle.StateFlag.State_Selected
        plain.state &= ~QStyle.StateFlag.State_HasFocus
        super().drawRow(painter, plain, index)
        row = index.row()
        if row not in self.open_rows:
            return
        color = self.palette().highlight().color()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 1))
        painter.drawRoundedRect(option.rect.adjusted(3, 3, -4, -4), 3, 3)
        if row == self.front_row:
            painter.drawRoundedRect(option.rect.adjusted(1, 1, -2, -2), 4, 4)
        painter.restore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802 (Qt API)
        super().dragMoveEvent(event)
        index = self.indexAt(event.position().toPoint())
        line = None
        if index.isValid():
            rect = self.visualRect(index)
            below = event.position().y() > rect.center().y()
            line = rect.bottom() if below else rect.top()
        if line != self.drop_line:
            self.drop_line = line
            self.viewport().update()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802 (Qt API)
        super().dragLeaveEvent(event)
        self.drop_line = None
        self.viewport().update()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        self.drop_line = None
        super().dropEvent(event)
        # After Qt has moved the row: its widgets are rebuilt from the order.
        QTimer.singleShot(0, self._dropped)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        if self.drop_line is None:
            return
        painter = QPainter(self.viewport())
        painter.setPen(QPen(DROP_COLOR, 3))
        painter.drawLine(0, self.drop_line, self.viewport().width(), self.drop_line)


class PaletteSettingsDialog(QDialog):
    """The list of palettes (see the module)."""

    def __init__(
        self,
        palettes: Sequence[Palette],
        hooks: PaletteHooks,
        parent: QWidget | None = None,
        custom: QWidget | None = None,
    ) -> None:
        """``custom``: the second page, Custom Palettes (ADR 0058 D5)."""
        super().__init__(parent)
        self.setObjectName("palette-settings")
        self.setModal(False)
        self.palettes = list(palettes)
        self._hooks = hooks
        #: The palette last brought to the front from here, while open.
        self.front: str | None = None
        self._syncing = False
        #: While the window rearranges its palettes for the dialog.
        self._rearranging = False
        self.list = PaletteList(self._dropped, self)
        self.list.setColumnCount(5)
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.setStyleSheet("QTreeWidget::item { padding: 5px 2px; }")
        header = self.list.header()
        header.setSectionsClickable(False)
        header.setStretchLastSection(False)
        for column, mode in (
            (GRIP, QHeaderView.ResizeMode.ResizeToContents),
            (NAME, QHeaderView.ResizeMode.ResizeToContents),
            (TAG, QHeaderView.ResizeMode.Stretch),
            (MODE, QHeaderView.ResizeMode.ResizeToContents),
            (LOCATION, QHeaderView.ResizeMode.ResizeToContents),
        ):
            header.setSectionResizeMode(column, mode)
        self.items: dict[str, QTreeWidgetItem] = {}
        #: Each row's mode buttons, by mode, and their faintness.
        self.mode_buttons: dict[str, dict[str, QToolButton]] = {}
        self.mode_faint: dict[str, QGraphicsOpacityEffect] = {}
        #: Each row's side buttons, by side, and their faintness.
        self.location_buttons: dict[str, dict[str, QToolButton]] = {}
        self.location_faint: dict[str, QGraphicsOpacityEffect] = {}
        self.list.itemChanged.connect(self._changed)
        self.list.itemDoubleClicked.connect(self._double_clicked)
        self.all_on = QPushButton(self)
        self.all_on.clicked.connect(lambda: self.set_all(True))
        self.all_off = QPushButton(self)
        self.all_off.clicked.connect(lambda: self.set_all(False))
        self.reset = QPushButton(self)
        self.reset.clicked.connect(self.reset_layout)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.buttons.rejected.connect(self.close)
        self.preview = PalettePreview(
            hooks.window,
            lambda: [p.dock for p in self.palettes],
            hooks.side_size,
            self._set_side_size,
        )
        #: Each side's thickness, under the preview.
        self.sizes = QLabel()
        layout_page = QWidget()
        beside = QHBoxLayout()
        beside.addWidget(self.list, 3)
        drawn = QVBoxLayout()
        drawn.addWidget(self.preview, 1)
        drawn.addWidget(self.sizes)
        beside.addLayout(drawn, 2)
        row = QHBoxLayout()
        row.addWidget(self.all_on)
        row.addWidget(self.all_off)
        row.addWidget(self.reset)
        row.addStretch(1)
        page = QVBoxLayout(layout_page)
        page.addLayout(beside)
        page.addLayout(row)
        #: Custom Palettes (ADR 0058 D5 to D7).
        self.custom = custom if custom is not None else QWidget()
        self.pages = QTabWidget(self)
        self.pages.addTab(layout_page, "")
        self.pages.addTab(self.custom, "")
        self.pages.currentChanged.connect(lambda _index: self._page_shown())
        layout = QVBoxLayout(self)
        layout.addWidget(self.pages)
        layout.addWidget(self.buttons)
        for button in self.findChildren(QPushButton):
            # Enter takes what was typed in a field, and presses nothing.
            button.setAutoDefault(False)
        self._followed: set[QDockWidget] = set()
        self._follow()
        self._rebuild()
        self.retranslate()
        self.resize(1180, 560)

    def _follow(self) -> None:
        """The rows follow their palettes' changes made elsewhere."""
        for palette in self.palettes:
            dock = palette.dock
            if dock in self._followed:
                continue
            self._followed.add(dock)
            dock.toggleViewAction().toggled.connect(lambda _on: self.refresh())
            dock.topLevelChanged.connect(lambda _on: self.refresh())
            dock.dockLocationChanged.connect(lambda _area: self.refresh())
            dock.destroyed.connect(lambda _obj=None, d=dock: self._followed.discard(d))

    def set_palettes(self, palettes: Sequence[Palette]) -> None:
        """The palettes listed now: a custom palette made or deleted."""
        self.palettes = list(palettes)
        known = {p.name for p in self.palettes}
        if self.front is not None and self.front not in known:
            self.front = None
        self._follow()
        self._rebuild()
        refresh = getattr(self.custom, "refresh", None)
        if callable(refresh):
            refresh()

    def show_page(self, index: int) -> None:
        """Palette Layout (0) or Custom Palettes (1)."""
        self.pages.setCurrentIndex(index)

    def _page_shown(self) -> None:
        refresh = getattr(self.custom, "refresh", None)
        if self.pages.currentIndex() == 1 and callable(refresh):
            refresh()

    # The rows

    def _palette(self, name: str) -> Palette:
        return next(p for p in self.palettes if p.name == name)

    def order(self) -> list[str]:
        """The rows' order, by name."""
        names: list[str] = []
        for index in range(self.list.topLevelItemCount()):
            item = self.list.topLevelItem(index)
            if item is not None:
                names.append(item.data(NAME, Qt.ItemDataRole.UserRole))
        return names

    def _window_order(self) -> list[str]:
        known = {p.name for p in self.palettes}
        order = [name for name in self._hooks.order() if name in known]
        return order + [p.name for p in self.palettes if p.name not in order]

    def _rebuild(self) -> None:
        """The rows anew, in the window's order."""
        self._syncing = True
        try:
            self.list.clear()
            self.items.clear()
            self.mode_buttons.clear()
            self.mode_faint.clear()
            self.location_buttons.clear()
            self.location_faint.clear()
            muted = self.palette().placeholderText()
            small = QFont(self.font())
            small.setPointSizeF(max(1.0, small.pointSizeF() * 0.9))
            for name in self._window_order():
                item = QTreeWidgetItem(self.list)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsDragEnabled
                )
                item.setData(NAME, Qt.ItemDataRole.UserRole, name)
                # The grip a row is dragged by, as the boards draw it.
                item.setText(GRIP, "\u283f")
                item.setForeground(GRIP, muted)
                item.setFont(TAG, small)
                item.setForeground(TAG, self.palette().highlight())
                self.items[name] = item
                self.list.setItemWidget(item, MODE, self._mode_widget(self._palette(name)))
                self.list.setItemWidget(item, LOCATION, self._location_widget(self._palette(name)))
        finally:
            self._syncing = False
        self.refresh()

    def _mode_widget(self, palette: Palette) -> QWidget:
        """A row's modes, one pressed at a time."""
        widget = QWidget()
        widget.setStyleSheet(self._mode_style())
        faint = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(faint)
        self.mode_faint[palette.name] = faint
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(0)
        group = QButtonGroup(widget)
        buttons: dict[str, QToolButton] = {}
        titles = mode_titles()
        for mode in palette.modes:
            button = QToolButton(widget)
            button.setCheckable(True)
            button.setText(titles[mode])
            button.clicked.connect(
                lambda _checked=False, d=palette.dock, m=mode: self._set_mode(d, m)
            )
            group.addButton(button)
            row.addWidget(button)
            buttons[mode] = button
        row.addStretch(1)
        self.mode_buttons[palette.name] = buttons
        return widget

    def _location_widget(self, palette: Palette) -> QWidget:
        """A row's sides, one pressed at a time."""
        widget = QWidget()
        widget.setStyleSheet(self._mode_style())
        faint = QGraphicsOpacityEffect(widget)
        widget.setGraphicsEffect(faint)
        self.location_faint[palette.name] = faint
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 4, 0)
        row.setSpacing(0)
        group = QButtonGroup(widget)
        buttons: dict[str, QToolButton] = {}
        for side in palette.locations:
            button = QToolButton(widget)
            button.setCheckable(True)
            button.clicked.connect(
                lambda _checked=False, d=palette.dock, s=side: self._set_location(d, s)
            )
            group.addButton(button)
            row.addWidget(button)
            buttons[side] = button
        row.addStretch(1)
        self.location_buttons[palette.name] = buttons
        self._name_locations(buttons)
        return widget

    @staticmethod
    def _name_locations(buttons: dict[str, QToolButton]) -> None:
        titles, names = location_titles(), location_names()
        for side, button in buttons.items():
            button.setText(titles[side])
            button.setToolTip(names[side])

    def _mode_style(self) -> str:
        """The modes' look in the theme as it is now: the chosen one filled
        with the selection color, as the boards draw it."""
        # The application's: the theme as it is, even before this dialog
        # takes it.
        colors = QApplication.palette(self)
        return (
            f"QToolButton {{ border: 1px solid {colors.mid().color().name()}; padding: 2px 6px;"
            f" background: {colors.base().color().name()};"
            f" color: {colors.text().color().name()}; }}"
            f"QToolButton:checked {{ background: {colors.highlight().color().name()};"
            f" color: {colors.highlightedText().color().name()};"
            f" border-color: {colors.highlight().color().name()}; }}"
        )

    def retranslate(self) -> None:
        self.setWindowTitle(tr("Palette Settings"))
        self.all_on.setText(tr("Activate &All"))
        self.all_off.setText(tr("&Deactivate All"))
        self.reset.setText(tr("&Reset"))
        self.pages.setTabText(0, tr("Palette Layout"))
        self.pages.setTabText(1, tr("Custom Palettes"))
        retranslate = getattr(self.custom, "retranslate", None)
        if callable(retranslate):
            retranslate()
        self.list.setHeaderLabels(["", tr("Palette"), "", tr("Mode"), tr("Location")])
        for buttons in self.location_buttons.values():
            self._name_locations(buttons)
        titles = mode_titles()
        for buttons in self.mode_buttons.values():
            for mode, button in buttons.items():
                button.setText(titles[mode])
        self.refresh()

    def is_open(self, name: str) -> bool:
        return self._hooks.is_open(self._palette(name).dock)

    def refresh(self) -> None:
        """Each row as its palette is: checked and tinted while open, its
        mode pressed, the front one tagged, in the window's order; the front
        passed on when its palette closed."""
        if self._syncing or self._rearranging or not isValid(self._hooks.window):
            # The window going, its palettes hidden as it goes.
            return
        if self._window_order() != self.order():
            self._rebuild()
            return
        if self.front is not None and not self.is_open(self.front):
            self.front = next((n for n in self.order() if self.is_open(n)), None)
        self._syncing = True
        try:
            on = QColor(self.palette().highlight().color())
            on.setAlpha(36)
            style = self._mode_style()
            for faint in (*self.mode_faint.values(), *self.location_faint.values()):
                widget = faint.parent()
                if isinstance(widget, QWidget) and widget.styleSheet() != style:
                    widget.setStyleSheet(style)
            self.list.open_rows = set()
            self.list.front_row = None
            for row, name in enumerate(self.order()):
                palette = self._palette(name)
                item = self.items[name]
                shown = self.is_open(name)
                item.setText(NAME, palette.dock.windowTitle())
                item.setIcon(NAME, palette.icon())
                item.setCheckState(
                    NAME, Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked
                )
                item.setText(TAG, tr("In front") if name == self.front else "")
                brush = QBrush(on) if shown else QBrush()
                for column in (GRIP, NAME, TAG, MODE):
                    item.setBackground(column, brush)
                if shown:
                    self.list.open_rows.add(row)
                if name == self.front:
                    self.list.front_row = row
                self.mode_faint[name].setOpacity(1.0 if shown else FAINT)
                mode = self._hooks.mode(palette.dock)
                for key, button in self.mode_buttons[name].items():
                    button.setChecked(key == mode)
                # Faint while floating: where it docks again.
                self.location_faint[name].setOpacity(1.0 if shown and mode != FLOAT else FAINT)
                side = self._hooks.location(palette.dock)
                for key, button in self.location_buttons[name].items():
                    button.setChecked(key == side)
            if self.front is not None:
                self.list.setCurrentItem(self.items[self.front])
            self.list.viewport().update()
            self.show_sizes()
            self.preview.update()
        finally:
            self._syncing = False

    def follow_active(self, dock: QDockWidget | None) -> None:
        """The palette holding the focus in the window comes to the front
        here too, as the boards show it; leaving the palettes changes
        nothing."""
        name = next((p.name for p in self.palettes if p.dock is dock), None)
        if name is not None and name != self.front:
            self.front = name
            self.refresh()

    # What the rows do

    def set_open(self, name: str, shown: bool) -> None:
        """Opens ``name`` in front with the cursor, or closes it."""
        palette = self._palette(name)
        if shown:
            self.front = name
            self._hooks.open(palette.dock, True)
        elif self.is_open(name):
            self._hooks.close(palette.dock)
        self.refresh()

    def bring_to_front(self, name: str) -> None:
        """``name`` in front with the cursor, opened if it was closed."""
        self.set_open(name, True)

    def set_all(self, shown: bool) -> None:
        """Opens every palette (the front kept, else the first) or closes
        them all."""
        for palette in self.palettes:
            if shown and not self.is_open(palette.name):
                self._hooks.open(palette.dock, False)
            elif not shown and self.is_open(palette.name):
                self._hooks.close(palette.dock)
        if shown and self.palettes:
            self.set_open(self.front or self.order()[0], True)
            return
        self.refresh()

    def _rearrange(self, change: Callable[[], None]) -> None:
        """``change`` made to the window, the rows shown after it only: on
        the way, the palettes leave their places and come back, and the
        front must not pass to another as if they had closed."""
        self._rearranging = True
        try:
            change()
        finally:
            self._rearranging = False

    def _set_mode(self, dock: QDockWidget, mode: str) -> None:
        self._rearrange(lambda: self._hooks.set_mode(dock, mode))
        self.refresh()

    def _set_location(self, dock: QDockWidget, side: str) -> None:
        self._rearrange(lambda: self._hooks.set_location(dock, side))
        self.refresh()

    def set_location(self, name: str, side: str) -> None:
        """Puts ``name`` on ``side``, as its button does."""
        self._set_location(self._palette(name).dock, side)

    def _set_side_size(self, side: str, size: int) -> None:
        self._hooks.set_side_size(side, size)
        self.show_sizes()

    def show_sizes(self) -> None:
        """Each side's thickness under the preview, a dash for an empty one."""
        names = location_names()
        parts = []
        for side in LOCATIONS:
            size = self._hooks.side_size(side)
            shown = tr("{size} px", size=size) if size is not None else "\u2014"
            parts.append(f"{names[side]}: {shown}")
        self.sizes.setText("  \u00b7  ".join(parts))

    def reset_layout(self) -> None:
        """Every palette back where it was at first."""
        self._rearrange(self._hooks.reset)
        self.refresh()

    def set_mode(self, name: str, mode: str) -> None:
        """Puts ``name`` in ``mode``, as its button does."""
        self._set_mode(self._palette(name).dock, mode)

    def move_palette(self, name: str, index: int) -> None:
        """Moves ``name`` to place ``index`` of the order, as dragging its
        row there does."""
        order = [n for n in self.order() if n != name]
        order.insert(max(0, min(index, len(order))), name)
        self._rearrange(lambda: self._hooks.set_order(order))
        self._rebuild()

    def _dropped(self) -> None:
        """A row dragged elsewhere: the window takes the new order."""
        order = self.order()
        self._rearrange(lambda: self._hooks.set_order(order))
        self._rebuild()

    def _changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing or column != NAME:
            return
        name = item.data(NAME, Qt.ItemDataRole.UserRole)
        self.set_open(name, item.checkState(NAME) == Qt.CheckState.Checked)

    def _double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        self.bring_to_front(item.data(NAME, Qt.ItemDataRole.UserRole))


def focus_into(dock: QDockWidget) -> None:
    """The cursor into ``dock``'s contents: its first widget that takes the
    keyboard, else the contents themselves."""
    contents = dock.widget()
    if contents is None:
        return
    target = contents.focusProxy() or contents
    if target.focusPolicy() == Qt.FocusPolicy.NoFocus:
        target = next(
            (
                w
                for w in contents.findChildren(QWidget)
                if w.focusPolicy() != Qt.FocusPolicy.NoFocus and w.isEnabled()
            ),
            contents,
        )
    target.setFocus(Qt.FocusReason.OtherFocusReason)
