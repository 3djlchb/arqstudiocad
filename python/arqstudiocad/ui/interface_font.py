"""The interface's font (ADR 0068): the system's on a monitor larger than
Full HD, 15 % smaller on one of Full HD or less, or the family and size the
user chose in Options > Font.

:class:`InterfaceFont` alone sets it, on the application, and Qt hands it to
every widget. What Qt cannot follow, a size relative to it or a height fixed
in pixels, asks this module: :func:`follow` and what is built on it do it
again after each change. A drawing's own texts have nothing to do with it."""

import math
from collections.abc import Callable
from typing import Any
from weakref import WeakKeyDictionary

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QFont, QFontInfo, QFontMetrics, QScreen
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import isValid

#: The largest monitor that takes the smaller font, in its own pixels.
FULL_HD = (1920, 1080)
#: How much of the system's size it takes: 15 % less.
SMALLER = 0.85
#: The sizes offered, in points, and the step between them.
FONT_SIZES = (6.0, 20.0)
FONT_STEP = 0.5
#: Qt's own fonts for some kinds of widget (a smaller one for macOS's tool
#: buttons, say), kept in proportion.
CLASSES = (
    "QMenuBar",
    "QMenu",
    "QMenuItem",
    "QMessageBox",
    "QMessageBoxLabel",
    "QTipLabel",
    "QLabel",
    "QTitleBar",
    "QStatusBar",
    "QMdiSubWindowTitleBar",
    "QDockWidgetTitle",
    "QPushButton",
    "QCheckBox",
    "QRadioButton",
    "QToolButton",
    "QAbstractItemView",
    "QListView",
    "QHeaderView",
    "QListBox",
    "QComboMenuItem",
    "QComboLineEdit",
    "QSmallFont",
    "QMiniFont",
)
#: How long the window rests on another monitor before taking its size, in
#: milliseconds: once dropped there, not while it is dragged.
SETTLED = 400


def points(font: QFont) -> float:
    """``font``'s size in points, one given in pixels too."""
    size = font.pointSizeF()
    return size if size > 0 else QFontInfo(font).pointSizeF()


def is_small(width: float, height: float) -> bool:
    """Whether a monitor of these pixels is Full HD or less: both ways, so
    1920 x 1200 is larger."""
    return width <= FULL_HD[0] and height <= FULL_HD[1]


def screen_is_small(screen: QScreen | None) -> bool:
    """:func:`is_small` of ``screen``, in its own pixels: what the system's
    scaling divided them by is undone (within a pixel, as it rounds)."""
    if screen is None:
        return False
    size, ratio = screen.geometry().size(), screen.devicePixelRatio()
    slack = 0.0 if ratio == int(ratio) else ratio
    return is_small(size.width() * ratio - slack, size.height() * ratio - slack)


def smaller(size: float) -> float:
    """``size`` 15 % smaller, to the nearest half point."""
    steps = math.floor(size * SMALLER / FONT_STEP + 0.5)
    return max(FONT_SIZES[0], steps * FONT_STEP)


#: The size the system gives, in points, once :class:`InterfaceFont` has
#: seen it; None before, when the font is the system's.
_system_size: float | None = None
#: Whether the interface shows the system's font as it is.
_as_system = True
#: What to do again for each widget after the font changes.
_followers: "WeakKeyDictionary[QWidget, list[Callable[[Any], None]]]" = WeakKeyDictionary()


def scale(font: QFont | None = None) -> float:
    """How large the interface's font (or ``font``, taken from it) is
    against the system's: 1 for today's."""
    if _system_size is None:
        return 1.0
    return points(font if font is not None else QApplication.font()) / _system_size


def as_system() -> bool:
    """Whether the interface shows the system's font, neither another
    family nor another size."""
    return _as_system


def follow[W: QWidget](widget: W, fit: Callable[[W], None]) -> None:
    """Calls ``fit(widget)`` now and after each change of the font, while
    ``widget`` lives. ``fit`` must not hold ``widget`` itself."""
    _followers.setdefault(widget, []).append(fit)
    fit(widget)


def relative(widget: QWidget, times: float = 1.0, plus: float = 0.0, least: float = 1.0) -> None:
    """Gives ``widget`` the interface's size ``times`` over and ``plus``
    points, at least ``least``; its family and weight stay as they are."""

    def fit(one: QWidget) -> None:
        font = one.font()
        font.setPointSizeF(max(least, points(QApplication.font(one)) * times + plus))
        one.setFont(font)

    follow(widget, fit)


def line_height(metrics: QFontMetrics, least: int, room: int = 4) -> int:
    """A row's height: ``least``, today's, or a line and ``room`` round it
    when that is taller."""
    return max(least, metrics.height() + room)


def grown(size: float) -> int:
    """A width of today's, ``size`` pixels, for the font now: larger with a
    larger font, never smaller."""
    return round(size * max(1.0, scale()))


def fix_height(widget: QWidget, least: int, room: int = 4) -> None:
    """Fixes ``widget``'s height as :func:`line_height`, whatever the font."""
    follow(widget, lambda one: one.setFixedHeight(line_height(one.fontMetrics(), least, room)))


def fix_width(widget: QWidget, width: int) -> None:
    """Fixes ``widget``'s width as :func:`grown`, whatever the font."""
    follow(widget, lambda one: one.setFixedWidth(grown(width)))


def _hand_out() -> None:
    """The application's font reaches every widget now. Qt hands it out
    with the next events, too late to measure by it, and never to a widget
    under a style sheet, which keeps the font it was styled with until it
    is styled again."""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.ApplicationFontChange)
    for widget in QApplication.allWidgets():
        if widget.testAttribute(Qt.WidgetAttribute.WA_StyleSheet):
            style = widget.style()
            style.unpolish(widget)
            style.polish(widget)


class InterfaceFont(QObject):
    """Sets the interface's font. ``family``: empty for the system's;
    ``size``: 0 for automatic, by the monitor (ADR 0068 D1)."""

    def __init__(self, family: str = "", size: float = 0.0, parent: QObject | None = None) -> None:
        super().__init__(parent)
        global _system_size
        self._system = QFont(QApplication.font())
        # PySide6 takes a class's name as text only, whatever its stub says.
        self._classes = {
            name: QFont(font)
            for name in CLASSES
            if (font := QApplication.font(name)) != self._system  # type: ignore[call-overload]
        }
        _system_size = points(self._system)
        self._shown = self._system
        self.family, self.size = family, size
        #: Whether the monitor the window is on takes the smaller size.
        self.small = False
        self._window: QWidget | None = None
        self._at = QPoint()
        #: The monitors whose resolution is listened to, by name.
        self._watched: set[str] = set()
        self._settle = QTimer(self, interval=SETTLED, singleShot=True)
        self._settle.timeout.connect(self._settled)
        self.use_screen(QApplication.primaryScreen())

    # The size

    @property
    def system_size(self) -> float:
        return points(self._system)

    @property
    def automatic_size(self) -> float:
        """The size by the monitor, whatever the user chose."""
        return smaller(self.system_size) if self.small else self.system_size

    def choose(self, family: str, size: float) -> None:
        """What the user chose: shown at once."""
        self.family, self.size = family, size
        self._show()

    def use_screen(self, screen: QScreen | None) -> None:
        """The monitor the window is on."""
        self.small = screen_is_small(screen)
        self._show()

    def _show(self) -> None:
        size = self.size or self.automatic_size
        font = QFont(self._system)
        if self.family:
            font.setFamily(self.family)
        if size != self.system_size:
            font.setPointSizeF(size)
        if font == self._shown:
            return
        global _as_system
        self._shown = font
        _as_system = font == self._system
        QApplication.setFont(font)
        times = size / self.system_size
        for name, own in self._classes.items():
            # Setting the application's font forgets these.
            one = QFont(own)
            if self.family:
                one.setFamily(self.family)
            one.setPointSizeF(max(1.0, points(own) * times))
            QApplication.setFont(one, name)  # type: ignore[arg-type]
        _hand_out()
        for widget, fits in list(_followers.items()):
            if isValid(widget):
                for fit in fits:
                    fit(widget)

    # The window's monitor

    def watch(self, window: QWidget) -> None:
        """Follows ``window``, shown, from monitor to monitor, and a change
        of its monitor's resolution."""
        self._window = window
        handle = window.windowHandle()
        if handle is not None:
            handle.screenChanged.connect(self._screen_changed)
        self._screen_changed(window.screen())

    def _screen_changed(self, screen: QScreen | None) -> None:
        if screen is not None and screen.name() not in self._watched:
            self._watched.add(screen.name())
            screen.geometryChanged.connect(lambda _size: self._settle.start())
        if self._window is not None:
            self._at = self._window.pos()
        self._settle.start()

    def _settled(self) -> None:
        window = self._window
        if window is None or not isValid(window):
            return
        if window.pos() != self._at:
            # Still being dragged.
            self._at = window.pos()
            self._settle.start()
            return
        self.use_screen(window.screen())
