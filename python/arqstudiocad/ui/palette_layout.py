"""Where the palettes go (Palette Settings; maintainer, 2026-12-14): each in
one of three modes, as tabs that share a place, stacked one under another
in the column, or floating, and the command line at the bottom or
floating. One order, the user's, sets the tabs from left to right and the
stacked palettes from top to bottom, each within its own mode.

The window reads them back as they are, so that a palette the user drags
elsewhere with the mouse shows where it went."""

from collections.abc import Iterable, Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QMainWindow, QTabBar

#: The modes of a palette, and those of the command line.
TAB, STACK, FLOAT, BOTTOM = "tab", "stack", "float", "bottom"
PANEL_MODES = (TAB, STACK, FLOAT)
COMMAND_LINE_MODES = (BOTTOM, FLOAT)
#: The modes the user chose last, by palette, as ``name:mode`` items.
MODES_SETTING = "panels/palette_modes"
#: The user's order of the palettes, by name.
ORDER_SETTING = "panels/palette_order"


def tab_order(window: QMainWindow, docks: Iterable[QDockWidget]) -> list[QDockWidget]:
    """The docks shown as tabs, in the order of their tab bars, left to
    right: a tab names its dock by its title."""
    by_title = {dock.windowTitle(): dock for dock in docks}
    found: list[QDockWidget] = []
    for bar in window.findChildren(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
        if not bar.isVisibleTo(window):
            continue
        for index in range(bar.count()):
            dock = by_title.get(bar.tabText(index))
            if dock is not None and dock not in found:
                found.append(dock)
    return found


def merged(order: Sequence[str], actual: Sequence[str]) -> list[str]:
    """``order`` with the names of ``actual``, a part of it, in the places
    they hold there but in ``actual``'s order: what the window shows wins
    within its own group, the rest stays where the user left it."""
    places = [index for index, name in enumerate(order) if name in actual]
    result = list(order)
    for index, name in zip(places, actual, strict=True):
        result[index] = name
    return result


def arrange(
    window: QMainWindow,
    placed: Sequence[tuple[QDockWidget, str]],
    area: Qt.DockWidgetArea = Qt.DockWidgetArea.RightDockWidgetArea,
) -> None:
    """Puts each dock of ``placed``, in order, as its mode says: the tabs
    together in ``area``, the stacked ones under them, the floating ones
    floating, ``bottom`` across the bottom. Each stays shown or hidden as
    it was."""
    shown = {dock: not dock.isHidden() for dock, _ in placed}
    tabs = [dock for dock, mode in placed if mode == TAB]
    stacks = [dock for dock, mode in placed if mode == STACK]
    bottom = [dock for dock, mode in placed if mode == BOTTOM]
    for dock in (*tabs, *stacks, *bottom):
        if dock.isFloating():
            dock.setFloating(False)
        window.removeDockWidget(dock)
    for dock, mode in placed:
        if mode == FLOAT and not dock.isFloating():
            dock.setFloating(True)
    # Split before tabifying: splitting a tabified dock adds a tab.
    anchor: QDockWidget | None = None
    if tabs:
        window.addDockWidget(area, tabs[0])
        anchor = tabs[0]
    for dock in stacks:
        if anchor is None:
            window.addDockWidget(area, dock)
        else:
            window.splitDockWidget(anchor, dock, Qt.Orientation.Vertical)
        anchor = dock
    for dock in tabs[1:]:
        window.tabifyDockWidget(tabs[0], dock)
    for dock in bottom:
        window.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
    for dock, _mode in placed:
        dock.setVisible(shown[dock])
