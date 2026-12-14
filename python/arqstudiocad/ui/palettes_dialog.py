"""Palette Settings (PALETTES; maintainer, 2026-12-14, proposal A of the
canvas board with modes and order): every palette of the window in one
list. Each row has a box that opens or closes its palette and its mode:
a tab sharing a place with others, stacked in the column, or floating
(the command line: at the bottom or floating). Dragging a row sets the
order, the tabs' from left to right and the stacked palettes' from top
to bottom.

A palette marked opens in front, the cursor in it, its row tagged "In
front"; a double click on a row brings its palette to the front, opening
it if it was closed. Closing the one in front passes the front to another
open one. Changes apply at once; the dialog is not modal, so it may stay
open while drawing, and it follows the palettes as they change
elsewhere."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QDropEvent, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.palette_layout import BOTTOM, FLOAT, PANEL_MODES, STACK, TAB


def mode_titles() -> dict[str, str]:
    return {
        TAB: tr("Tab"),
        STACK: tr("Stacked"),
        FLOAT: tr("Floating"),
        BOTTOM: tr("At the Bottom"),
    }


@dataclass(frozen=True)
class Palette:
    """A palette the dialog lists: its name (``layers``), its dock, its
    icon for the current theme and the modes it may take."""

    name: str
    dock: QDockWidget
    icon: Callable[[], QIcon]
    modes: tuple[str, ...] = PANEL_MODES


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


class PaletteList(QTreeWidget):
    """The rows, dragged by the mouse to change their order; dropped
    between rows only, never into one."""

    def __init__(self, dropped: Callable[[], None], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._dropped = dropped
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        super().dropEvent(event)
        # After Qt has moved the row: its widgets are rebuilt from the order.
        QTimer.singleShot(0, self._dropped)


class PaletteSettingsDialog(QDialog):
    """The list of palettes (see the module)."""

    def __init__(
        self,
        palettes: Sequence[Palette],
        hooks: PaletteHooks,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("palette-settings")
        self.setModal(False)
        self.palettes = list(palettes)
        self._hooks = hooks
        #: The palette last brought to the front from here, while open.
        self.front: str | None = None
        self._syncing = False
        self.list = PaletteList(self._dropped, self)
        self.list.setColumnCount(2)
        self.list.setHeaderHidden(True)
        self.list.setRootIsDecorated(False)
        self.list.setUniformRowHeights(True)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.list.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.items: dict[str, QTreeWidgetItem] = {}
        #: Each row's mode buttons, by mode.
        self.mode_buttons: dict[str, dict[str, QToolButton]] = {}
        self.list.itemChanged.connect(self._changed)
        self.list.itemDoubleClicked.connect(self._double_clicked)
        self.all_on = QPushButton(self)
        self.all_on.clicked.connect(lambda: self.set_all(True))
        self.all_off = QPushButton(self)
        self.all_off.clicked.connect(lambda: self.set_all(False))
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        self.buttons.rejected.connect(self.close)
        row = QHBoxLayout()
        row.addWidget(self.all_on)
        row.addWidget(self.all_off)
        row.addStretch(1)
        row.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.addWidget(self.list)
        layout.addLayout(row)
        for palette in self.palettes:
            palette.dock.toggleViewAction().toggled.connect(lambda _on: self.refresh())
            palette.dock.topLevelChanged.connect(lambda _on: self.refresh())
            palette.dock.dockLocationChanged.connect(lambda _area: self.refresh())
        self._rebuild()
        self.retranslate()
        self.resize(460, 320)

    # The rows

    def _palette(self, name: str) -> Palette:
        return next(p for p in self.palettes if p.name == name)

    def order(self) -> list[str]:
        """The rows' order, by name."""
        names: list[str] = []
        for index in range(self.list.topLevelItemCount()):
            item = self.list.topLevelItem(index)
            if item is not None:
                names.append(item.data(0, Qt.ItemDataRole.UserRole))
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
            for name in self._window_order():
                item = QTreeWidgetItem(self.list)
                item.setFlags(
                    Qt.ItemFlag.ItemIsEnabled
                    | Qt.ItemFlag.ItemIsSelectable
                    | Qt.ItemFlag.ItemIsUserCheckable
                    | Qt.ItemFlag.ItemIsDragEnabled
                )
                item.setData(0, Qt.ItemDataRole.UserRole, name)
                self.items[name] = item
                self.list.setItemWidget(item, 1, self._mode_widget(self._palette(name)))
        finally:
            self._syncing = False
        self.refresh()

    def _mode_widget(self, palette: Palette) -> QWidget:
        """A row's modes, one pressed at a time."""
        widget = QWidget()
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

    def retranslate(self) -> None:
        self.setWindowTitle(tr("Palette Settings"))
        self.all_on.setText(tr("Activate &All"))
        self.all_off.setText(tr("&Deactivate All"))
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
        if self._syncing:
            return
        if self._window_order() != self.order():
            self._rebuild()
            return
        if self.front is not None and not self.is_open(self.front):
            self.front = next((n for n in self.order() if self.is_open(n)), None)
        self._syncing = True
        try:
            on = QColor(self.palette().highlight().color())
            on.setAlpha(48)
            for palette in self.palettes:
                item = self.items[palette.name]
                shown = self.is_open(palette.name)
                title = palette.dock.windowTitle()
                if palette.name == self.front:
                    title = f"{title}  · {tr('In front')}"
                item.setText(0, title)
                item.setIcon(0, palette.icon())
                item.setCheckState(0, Qt.CheckState.Checked if shown else Qt.CheckState.Unchecked)
                brush = QBrush(on) if shown else QBrush()
                item.setBackground(0, brush)
                item.setBackground(1, brush)
                mode = self._hooks.mode(palette.dock)
                for name, button in self.mode_buttons[palette.name].items():
                    button.setChecked(name == mode)
            if self.front is not None:
                self.list.setCurrentItem(self.items[self.front])
        finally:
            self._syncing = False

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

    def _set_mode(self, dock: QDockWidget, mode: str) -> None:
        self._hooks.set_mode(dock, mode)
        self.refresh()

    def set_mode(self, name: str, mode: str) -> None:
        """Puts ``name`` in ``mode``, as its button does."""
        self._set_mode(self._palette(name).dock, mode)

    def move_palette(self, name: str, index: int) -> None:
        """Moves ``name`` to place ``index`` of the order, as dragging its
        row there does."""
        order = [n for n in self.order() if n != name]
        order.insert(max(0, min(index, len(order))), name)
        self._hooks.set_order(order)
        self._rebuild()

    def _dropped(self) -> None:
        """A row dragged elsewhere: the window takes the new order."""
        self._hooks.set_order(self.order())
        self._rebuild()

    def _changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._syncing or column != 0:
            return
        name = item.data(0, Qt.ItemDataRole.UserRole)
        self.set_open(name, item.checkState(0) == Qt.CheckState.Checked)

    def _double_clicked(self, item: QTreeWidgetItem, _column: int) -> None:
        self.bring_to_front(item.data(0, Qt.ItemDataRole.UserRole))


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
