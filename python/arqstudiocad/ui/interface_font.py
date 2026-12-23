"""The interface's font (ADR 0068): the system's on a monitor larger than
Full HD, 15 % smaller on one of Full HD or less, or the family and size the
user chose in Options > Font, for all of it or for each of its sections.

:class:`InterfaceFont` alone sets it, on the application, and Qt hands it to
every widget. What Qt cannot follow, a size relative to it or a height fixed
in pixels, asks this module: :func:`follow` and what is built on it do it
again after each change. A drawing's own texts have nothing to do with it.

The application's own font is the dialogs', so that every dialog has it,
Qt's included. Each other section is set on the widget it is built in,
:func:`section`, and only while it differs: with none customized the whole
interface is the application's, as without sections."""

import math
from collections.abc import Callable
from typing import Any, NamedTuple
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
#: The sections with a font of their own (ADR 0068 D3), in Options' order.
FONT_SECTIONS = (
    "ribbon",
    "popups",
    "command_line",
    "menus",
    "tabs",
    "palettes",
    "model_space",
    "status_bar",
    "dialogs",
    "start_page",
)
#: The section whose font is the application's.
DIALOGS = "dialogs"
#: What is in no section: the general font.
GENERAL = ""
#: The section some of :data:`CLASSES` belong to; the others, the dialogs'.
CLASS_SECTIONS = {
    "QMenuBar": "menus",
    "QMenu": "menus",
    "QMenuItem": "menus",
    "QComboMenuItem": "menus",
    "QTipLabel": "popups",
    "QStatusBar": "status_bar",
    "QDockWidgetTitle": "palettes",
}
#: Windows of their own, which inherit no font: always set by class.
WINDOW_CLASSES = ("QMenu", "QTipLabel")
#: How long the window rests on another monitor before taking its size, in
#: milliseconds: once dropped there, not while it is dragged.
SETTLED = 400


class SectionFont(NamedTuple):
    """What the user chose for a section: ``family`` empty and ``size`` 0
    follow the general font (the command line's family, the system's
    monospaced one)."""

    section: str
    family: str = ""
    size: float = 0.0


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
#: The general font, and the sections' own; None before
#: :class:`InterfaceFont` sets them.
_general: QFont | None = None
_chosen: dict[str, SectionFont] = {}
#: Whether the general font is the system's as it is.
_as_system = True
#: The properties that keep, on the widget itself, the section it holds, and
#: that it was given a family and size here, to be taken back. Python forgets
#: the widgets Qt makes by itself.
SECTION = "arq_font_section"
WORN = "arq_font_worn"
#: What to do again for each widget after the font changes.
_followers: "WeakKeyDictionary[QWidget, list[Callable[[Any], None]]]" = WeakKeyDictionary()


def section_font(name: str = GENERAL) -> QFont:
    """Section ``name``'s font."""
    if _general is None:
        return QFont(QApplication.font())
    font = QFont(_general)
    chosen = _chosen.get(name)
    if chosen is not None:
        # The command line's family is of its own (:func:`section_family`).
        if chosen.family and name != "command_line":
            font.setFamily(chosen.family)
        if chosen.size:
            font.setPointSizeF(chosen.size)
    return font


def section_family(name: str) -> str:
    """The family chosen for section ``name``; empty for none."""
    chosen = _chosen.get(name)
    return chosen.family if chosen is not None else ""


def differs(name: str) -> bool:
    """Whether section ``name``'s font is not the application's, which its
    widgets have by themselves."""
    return bool(_chosen) and section_font(name) != QApplication.font()


def _wear(widget: QWidget, name: str) -> None:
    """Gives ``widget`` section ``name``'s family and size, or takes them
    back when they are the application's. Its weight and the rest stay."""
    if differs(name):
        shown, font = section_font(name), QFont(widget.font())
        font.setFamily(shown.family())
        font.setPointSizeF(points(shown))
        widget.setProperty(WORN, True)
    elif widget.property(WORN):
        widget.setProperty(WORN, False)
        taken, font = QFont(), QFont(widget.font())
        taken.setFamily("")
        taken.setPointSizeF(1)
        kept = font.resolveMask() & ~taken.resolveMask()
        font.setResolveMask(kept)
        # A style sheet keeps the values too, not only which are set.
        font = font.resolve(QApplication.font(widget))
        font.setResolveMask(kept)
    else:
        return
    widget.setFont(font)


def section(widget: QWidget, name: str) -> None:
    """``widget`` and what is in it are section ``name``'s, now and after
    each change. What is in a section inside it is that one's."""
    widget.setProperty(SECTION, name)
    _wear(widget, name)
    dress(widget)


def section_of(widget: QWidget) -> str | None:
    """The section ``widget`` is in; None in a window that is in none."""
    at: QWidget | None = widget
    while at is not None:
        name = at.property(SECTION)
        if name is not None:
            return str(name)
        at = None if at.isWindow() else at.parentWidget()
    return None


def dress(top: QWidget) -> None:
    """The widgets under a style sheet in ``top`` take their section's
    font: Qt hands them the application's only. To be called after a style
    sheet is set on what is already in its section, or what has one is put
    there; a change of the font does it by itself."""
    if not _chosen:
        return
    inside = (top, *top.findChildren(QWidget))
    for widget in sorted(filter(_styled, inside), key=_depth):
        _dress(widget)
    for widget in inside:
        # A size of its own, taken from the section's.
        for fit in _followers.get(widget, ()):
            fit(widget)


def _styled(widget: QWidget) -> bool:
    """Whether Qt gives ``widget`` the application's font, not its parent's:
    under a style sheet, or in one that is."""
    parent = widget.parentWidget()
    sheet = Qt.WidgetAttribute.WA_StyleSheet
    return widget.testAttribute(sheet) or (parent is not None and parent.testAttribute(sheet))


def _depth(widget: QWidget) -> int:
    """How deep ``widget`` is in its window: what holds others goes first,
    as its font reaches them."""
    parent = widget.parentWidget()
    return 0 if parent is None else 1 + _depth(parent)


def _dress(widget: QWidget) -> None:
    name = section_of(widget)
    if name is not None:
        _wear(widget, name)


def scale(font: QFont | None = None) -> float:
    """How large the interface's font (or ``font``, taken from it) is
    against the system's: 1 for today's."""
    if _system_size is None:
        return 1.0
    return points(font if font is not None else section_font()) / _system_size


def as_system(name: str = GENERAL) -> bool:
    """Whether section ``name`` shows the system's font, neither another
    family nor another size."""
    chosen = _chosen.get(name)
    if chosen is None or not (chosen.family or chosen.size):
        return _as_system and not differs(name)
    return False


def follow[W: QWidget](widget: W, fit: Callable[[W], None]) -> None:
    """Calls ``fit(widget)`` now and after each change of the font, while
    ``widget`` lives. ``fit`` must not hold ``widget`` itself."""
    _followers.setdefault(widget, []).append(fit)
    fit(widget)


def relative(
    widget: QWidget, times: float = 1.0, plus: float = 0.0, least: float = 1.0, name: str = DIALOGS
) -> None:
    """Gives ``widget`` section ``name``'s size ``times`` over and ``plus``
    points, at least ``least``; its family and weight stay as they are."""

    def fit(one: QWidget) -> None:
        font = one.font()
        base = section_font(name) if differs(name) else QApplication.font(one)
        font.setPointSizeF(max(least, points(base) * times + plus))
        one.setFont(font)

    follow(widget, fit)


def line_height(metrics: QFontMetrics, least: int, room: int = 4) -> int:
    """A row's height: ``least``, today's, or a line and ``room`` round it
    when that is taller."""
    return max(least, metrics.height() + room)


def grown(size: float, name: str = DIALOGS) -> int:
    """A width of today's, ``size`` pixels, for section ``name``'s font now:
    larger with a larger font, never smaller."""
    return round(size * max(1.0, scale(section_font(name))))


def fix_height(widget: QWidget, least: int, room: int = 4) -> None:
    """Fixes ``widget``'s height as :func:`line_height`, whatever the font."""
    follow(widget, lambda one: one.setFixedHeight(line_height(one.fontMetrics(), least, room)))


def fix_width(widget: QWidget, width: int, name: str = DIALOGS) -> None:
    """Fixes ``widget``'s width as :func:`grown`, whatever the font."""
    follow(widget, lambda one: one.setFixedWidth(grown(width, name)))


def _hand_out() -> None:
    """The application's font reaches every widget now. Qt hands it out
    with the next events, too late to measure by it, and never to a widget
    under a style sheet, which keeps the font it was styled with until it
    is styled again. Then each section takes its own."""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.ApplicationFontChange)
    every = QApplication.allWidgets()
    for widget in every:
        name = widget.property(SECTION)
        if name is not None and not _styled(widget):
            _wear(widget, str(name))
    styled = [widget for widget in every if _styled(widget)]
    for widget in styled:
        style = widget.style()
        style.unpolish(widget)
        style.polish(widget)
    # Once all are styled: styling one gives what is in it its font again.
    for widget in sorted(styled, key=_depth):
        _dress(widget)


class InterfaceFont(QObject):
    """Sets the interface's font. ``family``: empty for the system's;
    ``size``: 0 for automatic, by the monitor (ADR 0068 D1); ``sections``:
    those with a font of their own (D3)."""

    def __init__(
        self,
        family: str = "",
        size: float = 0.0,
        parent: QObject | None = None,
        sections: tuple[SectionFont, ...] = (),
    ) -> None:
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
        self._shown: tuple[QFont, tuple[SectionFont, ...]] = (self._system, ())
        self.family, self.size, self.sections = family, size, sections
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

    @property
    def general_size(self) -> float:
        """The general font's size as shown."""
        return self.size or self.automatic_size

    def choose(self, family: str, size: float, sections: tuple[SectionFont, ...] = ()) -> None:
        """What the user chose: shown at once."""
        self.family, self.size, self.sections = family, size, sections
        self._show()

    def use_screen(self, screen: QScreen | None) -> None:
        """The monitor the window is on."""
        self.small = screen_is_small(screen)
        self._show()

    def _show(self) -> None:
        size = self.general_size
        font = QFont(self._system)
        if self.family:
            font.setFamily(self.family)
        if size != self.system_size:
            font.setPointSizeF(size)
        if (font, self.sections) == self._shown:
            return
        global _as_system, _general, _chosen
        self._shown = (font, self.sections)
        _general, _as_system = font, font == self._system
        _chosen = {one.section: one for one in self.sections if one.family or one.size}
        # The dialogs' first: the others are set where they differ from it.
        # Setting the application's font forgets the classes' own.
        QApplication.setFont(section_font(DIALOGS))
        self.set_classes()
        _hand_out()
        for widget, fits in list(_followers.items()):
            if isValid(widget):
                for fit in fits:
                    fit(widget)

    def set_classes(self) -> None:
        """The fonts of Qt's own kinds of widget. Setting the application's
        style, as each theme does, makes Qt forget them."""
        for name, own in self._classes.items():
            shown = section_font(CLASS_SECTIONS.get(name, DIALOGS))
            one = QFont(own)
            if shown.family() != self._system.family():
                one.setFamily(shown.family())
            one.setPointSizeF(max(1.0, points(own) * points(shown) / self.system_size))
            # PySide6 takes a class's name as text only, as above.
            QApplication.setFont(one, name)  # type: ignore[arg-type]
        for name in WINDOW_CLASSES:
            if name not in self._classes and differs(CLASS_SECTIONS[name]):
                QApplication.setFont(section_font(CLASS_SECTIONS[name]), name)  # type: ignore[arg-type]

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
