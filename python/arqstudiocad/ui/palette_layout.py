"""Where the palettes go (Palette Settings; maintainer, 2026-12-14; ADR
0058): each in one of three modes, as tabs that share a place, stacked
one after another along its side, or floating, and on one side of the
viewport, right, left, top or bottom; the command line docked at the top
or the bottom, or floating. One order, the user's, sets the tabs from left
to right and the stacked palettes along their side, each within its own
mode. A floating palette keeps the side it docks on again.

Docked palettes change only their side's thickness: the separators
between them along their side do not move, and they share its length
equally (ADR 0058 D3).

The window reads them back as they are, so that a palette the user drags
elsewhere with the mouse shows where it went."""

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QMouseEvent, QSinglePointEvent
from PySide6.QtWidgets import QDockWidget, QMainWindow, QTabBar, QWidget

#: The modes of a palette, and those of the command line.
TAB, STACK, FLOAT, DOCKED = "tab", "stack", "float", "docked"
PANEL_MODES = (TAB, STACK, FLOAT)
COMMAND_LINE_MODES = (DOCKED, FLOAT)
#: The sides of the viewport a palette goes on, and the command line's.
RIGHT, LEFT, TOP, BOTTOM = "right", "left", "top", "bottom"
LOCATIONS = (RIGHT, LEFT, TOP, BOTTOM)
COMMAND_LINE_LOCATIONS = (TOP, BOTTOM)
#: Each side's dock area.
AREAS: Mapping[str, Qt.DockWidgetArea] = {
    RIGHT: Qt.DockWidgetArea.RightDockWidgetArea,
    LEFT: Qt.DockWidgetArea.LeftDockWidgetArea,
    TOP: Qt.DockWidgetArea.TopDockWidgetArea,
    BOTTOM: Qt.DockWidgetArea.BottomDockWidgetArea,
}
#: The modes the user chose last, by palette, as ``name:mode`` items.
MODES_SETTING = "panels/palette_modes"
#: The user's order of the palettes, by name.
ORDER_SETTING = "panels/palette_order"
#: The sides chosen last, by palette, as ``name:side`` items.
LOCATIONS_SETTING = "panels/palette_locations"


@dataclass(frozen=True)
class Palette:
    """A palette as Palette Settings lists it: its name (``layers``), its dock, its
    icon for the current theme and the modes it may take."""

    name: str
    dock: QDockWidget
    icon: Callable[[], QIcon]
    modes: tuple[str, ...] = PANEL_MODES
    locations: tuple[str, ...] = LOCATIONS


def location_of(area: Qt.DockWidgetArea) -> str | None:
    """The side a dock area is, None for no area."""
    return next((side for side, each in AREAS.items() if each == area), None)


def along(location: str) -> Qt.Orientation:
    """The direction of a side's length: down the left and the right,
    across the top and the bottom."""
    return Qt.Orientation.Vertical if location in (RIGHT, LEFT) else Qt.Orientation.Horizontal


def across(location: str) -> Qt.Orientation:
    """The direction of a side's thickness."""
    return Qt.Orientation.Horizontal if location in (RIGHT, LEFT) else Qt.Orientation.Vertical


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


def in_front(window: QMainWindow, group: Sequence[QDockWidget]) -> QDockWidget:
    """Of a group of tabs, the one in front: its tab current in the
    window's tab bar; else the one in sight (those behind are kept beyond
    the window)."""
    titles = {dock.windowTitle(): dock for dock in group}
    for bar in window.findChildren(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
        if bar.isVisibleTo(window) and bar.currentIndex() >= 0:
            dock = titles.get(bar.tabText(bar.currentIndex()))
            if dock is not None:
                return dock
    inside = window.rect()
    return next((d for d in group if d.isVisible() and inside.contains(d.geometry())), group[0])


def docked_at(window: QMainWindow, location: str) -> list[QDockWidget]:
    """The docks shown on ``location``'s side, one for each place: of a
    group of tabs, the one in front; along the side, in order."""
    found: list[QDockWidget] = []
    for dock in window.findChildren(QDockWidget):
        if (
            dock.parentWidget() is not window
            or dock.isHidden()
            or dock.isFloating()
            or window.dockWidgetArea(dock) != AREAS[location]
        ):
            continue
        group = [dock, *(d for d in window.tabifiedDockWidgets(dock) if not d.isHidden())]
        if any(d in found for d in group):
            continue
        found.append(in_front(window, group))
    vertical = along(location) == Qt.Orientation.Vertical
    return sorted(found, key=lambda d: d.geometry().y() if vertical else d.geometry().x())


def thickness(window: QMainWindow, location: str) -> int | None:
    """How thick ``location``'s side is, in pixels; None when nothing is
    shown there."""
    docks = docked_at(window, location)
    if not docks:
        return None
    if across(location) == Qt.Orientation.Horizontal:
        return max(d.width() for d in docks)
    return max(d.height() for d in docks)


def set_thickness(window: QMainWindow, location: str, size: int) -> None:
    """Makes ``location``'s side ``size`` pixels thick."""
    docks = docked_at(window, location)
    if docks:
        window.resizeDocks(docks, [max(1, size)] * len(docks), across(location))


def share_length(window: QMainWindow, location: str) -> None:
    """The places along ``location``'s side, of one length each."""
    docks = docked_at(window, location)
    if len(docks) > 1:
        length = window.height() if along(location) == Qt.Orientation.Vertical else window.width()
        window.resizeDocks(docks, [length] * len(docks), along(location))


def separator_at(window: QMainWindow, point: QPoint) -> str | None:
    """The side whose separator between two places lies at ``point``, a
    point of the window: the separators that do not move."""
    for location in LOCATIONS:
        docks = docked_at(window, location)
        for first, second in pairwise(docks):
            a, b = first.geometry(), second.geometry()
            if along(location) == Qt.Orientation.Vertical:
                gap = QRect(
                    min(a.left(), b.left()),
                    a.bottom() + 1,
                    max(a.width(), b.width()),
                    max(1, b.top() - a.bottom() - 1),
                )
            else:
                gap = QRect(
                    a.right() + 1,
                    min(a.top(), b.top()),
                    max(1, b.left() - a.right() - 1),
                    max(a.height(), b.height()),
                )
            if gap.adjusted(-2, -2, 2, 2).contains(point):
                return location
    return None


class FixedSeparators(QObject):
    """Keeps the separators between palettes along a side from moving:
    pressing one, or passing over it, reaches no further than here, so the
    window neither drags it nor shows the cursor that would."""

    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)
        self._window = window
        window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if watched is self._window and event.type() in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseMove,
            QEvent.Type.HoverMove,
        ):
            # A separator being dragged elsewhere may pass over one.
            dragging = isinstance(event, QMouseEvent) and (
                event.type() == QEvent.Type.MouseMove and event.buttons() != Qt.MouseButton.NoButton
            )
            if (
                not dragging
                and isinstance(event, QSinglePointEvent)
                and separator_at(self._window, event.position().toPoint()) is not None
            ):
                return True
        return super().eventFilter(watched, event)


#: How long the palettes stay still before their arrangement is kept.
KEEP_DELAY_MS = 500


class ArrangementWatcher(QObject):
    """Calls ``changed`` once the palettes watched stop moving, resizing,
    opening or closing: what the user leaves is kept at once, not only
    when the program quits (maintainer, 2026-12-14)."""

    def __init__(self, parent: QObject, changed: Callable[[], None]) -> None:
        super().__init__(parent)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(KEEP_DELAY_MS)
        self.timer.timeout.connect(changed)

    def watch(self, dock: QDockWidget) -> None:
        dock.installEventFilter(self)

    def poke(self) -> None:
        """Something changed: kept once all is still."""
        self.timer.start()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Move,
            QEvent.Type.Show,
            QEvent.Type.Hide,
        ):
            self.timer.start()
        return super().eventFilter(watched, event)


#: How far inside the viewport the first floating palette starts.
FLOATING_MARGIN = 40


def place_floating(window: QMainWindow, dock: QDockWidget, index: int = 0) -> None:
    """Puts a palette just made floating over the viewport, each one a
    little lower and to the right of the one before."""
    central = window.centralWidget()
    area = central.geometry() if central is not None else window.rect()
    margin = FLOATING_MARGIN + 30 * index
    # Inside the viewport, with the margin it starts at on every side.
    width = max(dock.minimumSizeHint().width(), min(320, area.width() - 2 * margin))
    height = max(dock.minimumSizeHint().height(), min(420, area.height() - 2 * margin))
    corner = window.mapToGlobal(area.topLeft()) + QPoint(margin, margin)
    dock.setGeometry(QRect(corner, QSize(width, height)))


def clear_of(window: QMainWindow, band: QWidget, docks: Iterable[QDockWidget]) -> None:
    """Moves down, by ``band``'s height, each floating palette of ``docks``
    whose top is now under ``band``, a strip just shown at the viewport's
    top, or closer to it than the room a palette is given: it keeps its
    distance from the viewport and is not over the strip."""
    top = band.mapToGlobal(QPoint(0, 0)).y()
    bottom = top + band.height() + FLOATING_MARGIN
    for dock in docks:
        if dock.isFloating() and dock.isVisible() and top <= dock.geometry().top() < bottom:
            dock.move(dock.x(), dock.y() + band.height())


def arrange(
    window: QMainWindow,
    placed: Sequence[tuple[QDockWidget, str, str]],
) -> None:
    """Puts each dock of ``placed``, ``(dock, mode, side)`` in order, as
    its mode and side say: on each side the tabs together, then the
    stacked and docked ones after them along it; the floating ones
    floating. Each stays shown or hidden as it was, and the places along a
    side share its length."""
    shown = {dock: not dock.isHidden() for dock, _, _ in placed}
    for dock, mode, _side in placed:
        if mode != FLOAT:
            if dock.isFloating():
                dock.setFloating(False)
            window.removeDockWidget(dock)
    newly = 0
    for dock, mode, _side in placed:
        if mode == FLOAT and not dock.isFloating():
            dock.setFloating(True)
            # Over the viewport, where it is seen: a tab behind the one in
            # front was kept beyond the window.
            place_floating(window, dock, newly)
            newly += 1
    for location in LOCATIONS:
        area = AREAS[location]
        tabs = [d for d, mode, side in placed if mode == TAB and side == location]
        stacks = [d for d, mode, side in placed if mode in (STACK, DOCKED) and side == location]
        # Split before tabifying: splitting a tabified dock adds a tab.
        anchor: QDockWidget | None = None
        if tabs:
            window.addDockWidget(area, tabs[0], along(location))
            anchor = tabs[0]
        for dock in stacks:
            if anchor is None:
                window.addDockWidget(area, dock, along(location))
            else:
                window.splitDockWidget(anchor, dock, along(location))
            anchor = dock
        for dock in tabs[1:]:
            window.tabifyDockWidget(tabs[0], dock)
    for dock, _mode, _side in placed:
        dock.setVisible(shown[dock])
