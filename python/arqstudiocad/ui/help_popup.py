"""The help popup every icon shows (ADR 0067 D2): its name and shortcut,
what it does and its command, after the pointer rests on it or the keyboard
focus reaches it.

:func:`explain` gives an icon's button its popup, :func:`explain_menu` the
rows of an icon's list, and :func:`help_popups` offers one for a place drawn
in the viewport. One popup serves them all. It takes no focus and no click,
and stands clear of the icons: under the ribbon, above the status bar,
beside a list or the navigation bar.
"""

import time
from collections.abc import Callable
from enum import Enum

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QFocusEvent,
    QFontDatabase,
    QGuiApplication,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPalette,
)
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMenu,
    QTabWidget,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from arqstudiocad.ui.command_help import Help, help_for, help_key
from arqstudiocad.ui.interface_font import relative, section

#: How long the pointer rests on an icon before its popup shows, in ms.
REST = 450
#: The same while a popup shows, or just after: the next icon's comes at once.
REST_WARM = 60
#: How long after a popup goes the next still comes at once, in seconds.
WARM_FOR = 0.4
#: The popup's width, in characters of its font, and at least in pixels.
WIDTH_CHARACTERS = 42
WIDTH = 270
#: Between the popup and what it stands clear of.
GAP = 6

#: What an icon's popup says now; None for no popup.
HelpSource = Callable[[], Help | None]


class Side(Enum):
    """Where the popup stands from what it explains."""

    BELOW = "below"
    ABOVE = "above"
    LEFT = "left"
    RIGHT = "right"


def place(size: QRect, anchor: QRect, side: Side, screen: QRect) -> QPoint:
    """Where a popup of ``size`` goes, beside ``anchor`` on its ``side``,
    or on the opposite one where the screen ends, and never off the
    screen."""
    width, height = size.width(), size.height()
    x, y = anchor.left(), anchor.top()
    if side in (Side.BELOW, Side.ABOVE):
        below, above = anchor.bottom() + 1 + GAP, anchor.top() - GAP - height
        y = below if side is Side.BELOW else above
        if y + height > screen.bottom() + 1:
            y = above
        elif y < screen.top():
            y = below
    else:
        right, left = anchor.right() + 1 + GAP, anchor.left() - GAP - width
        x = right if side is Side.RIGHT else left
        if x + width > screen.right() + 1:
            x = left
        elif x < screen.left():
            x = right
    x = max(screen.left(), min(x, screen.right() + 1 - width))
    y = max(screen.top(), min(y, screen.bottom() + 1 - height))
    return QPoint(x, y)


class _Rule(QWidget):
    """The thin line over the command's name."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(1)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        QPainter(self).fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Mid))


class HelpPopup(QFrame):
    """The popup itself, in the theme's field colors: they stand out from
    the ribbon's in both themes."""

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.ToolTip | Qt.WindowType.WindowTransparentForInput)
        self.setObjectName("help_popup")
        section(self, "popups")
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.name = QLabel()
        bold = self.name.font()
        bold.setBold(True)
        self.name.setFont(bold)
        self.text = QLabel()
        self.note = QLabel()
        self.line = _Rule()
        self.command = QLabel()
        self.command.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        relative(self.command, plus=-1, least=6, name="popups")
        column = QVBoxLayout(self)
        column.setContentsMargins(11, 8, 11, 8)
        column.setSpacing(4)
        for label in (self.name, self.text, self.note, self.command):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setForegroundRole(QPalette.ColorRole.Text)
            label.setWordWrap(label is not self.command)
        for widget in (self.name, self.text, self.note, self.line, self.command):
            column.addWidget(widget)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.Shadow))
        painter.setBrush(self.palette().color(QPalette.ColorRole.Base))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def say(self, shown: Help) -> None:
        """Says ``shown``, at the size it takes."""
        name = f"{shown.name} ({shown.shortcut})" if shown.shortcut else shown.name
        self.name.setText(name)
        self.text.setText(shown.text)
        self.note.setText(shown.note)
        self.note.setVisible(bool(shown.note))
        self.command.setText(shown.command)
        self.command.setVisible(bool(shown.command))
        self.line.setVisible(bool(shown.command))
        width = max(WIDTH, self.fontMetrics().averageCharWidth() * WIDTH_CHARACTERS)
        self.setFixedWidth(width)
        layout = self.layout()
        assert layout is not None
        layout.activate()
        self.setFixedHeight(layout.totalHeightForWidth(width))


class HelpPopups(QObject):
    """When the popup shows. An icon is offered as the pointer or the focus
    reaches it; the popup comes after a pause, and goes when either leaves,
    on a press, the wheel or Esc."""

    def __init__(self, parent: QCoreApplication) -> None:
        super().__init__(parent)
        self._popup: HelpPopup | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._show)
        #: What is offered: its owner, what it says and where it stands.
        self._offer: tuple[QWidget, HelpSource, Callable[[], tuple[QRect, Side]]] | None = None
        self._gone_at = 0.0
        # The popup is a window of its own: it goes before the application.
        parent.aboutToQuit.connect(self._close)

    @property
    def popup(self) -> HelpPopup | None:
        """The popup, while it shows. Whoever closes the application's
        windows may have deleted it: another is made then."""
        if self._popup is not None and not isValid(self._popup):
            self._popup = None
        shown = self._popup
        return shown if shown is not None and shown.isVisible() else None

    @property
    def owner(self) -> QWidget | None:
        """What the popup shown, or to come, is on."""
        return self._offer[0] if self._offer is not None else None

    def offer(
        self, owner: QWidget, source: HelpSource, where: Callable[[], tuple[QRect, Side]]
    ) -> None:
        """Shows ``source``'s popup after the pause, beside the rectangle
        of the screen ``where`` gives then. ``owner``: the widget it is
        on."""
        warm = self.popup is not None or time.monotonic() - self._gone_at < WARM_FOR
        self._hide()
        self._offer = (owner, source, where)
        self._timer.start(REST_WARM if warm else REST)

    def withdraw(self, owner: QWidget | None = None) -> None:
        """No popup, neither the one shown nor the one to come; only
        ``owner``'s, if given."""
        if self._offer is None or (owner is not None and self._offer[0] is not owner):
            return
        self._timer.stop()
        self._offer = None
        self._hide()

    def _hide(self) -> None:
        popup = self.popup
        if popup is not None:
            popup.hide()
            self._gone_at = time.monotonic()
            app = QCoreApplication.instance()
            if app is not None:
                app.removeEventFilter(self)

    def _close(self) -> None:
        self.withdraw()
        if self._popup is not None and isValid(self._popup):
            self._popup.deleteLater()
            self._popup = None

    def _show(self) -> None:
        if self._offer is None:
            return
        owner, source, where = self._offer
        if not isValid(owner) or not owner.isVisible() or (shown := source()) is None:
            self.withdraw()
            return
        if self._popup is None or not isValid(self._popup):
            self._popup = HelpPopup()
        popup = self._popup
        popup.say(shown)
        anchor, side = where()
        screen = QGuiApplication.screenAt(anchor.center()) or owner.screen()
        popup.move(place(popup.rect(), anchor, side, screen.availableGeometry()))
        # It belongs to the window it explains, or to the open list, so the
        # window system keeps it above it.
        popup.winId()
        handle, window = popup.windowHandle(), owner.window().windowHandle()
        if handle is not None and window is not None:
            handle.setTransientParent(window)
        popup.show()
        # What ends it wherever it happens: a key goes to the widget with
        # the focus, not to the one under the pointer. Only while it shows:
        # every event of the application passes here meanwhile.
        app = QCoreApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        if kind in ENDS or (
            kind == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Escape
        ):
            self.withdraw()
        return False


def _anchor(widget: QWidget, side: Side) -> tuple[QRect, Side]:
    """What the popup of ``widget`` stands clear of: the panel it is in,
    beside it; the whole ribbon, under it; a toolbar at the side of the
    window, beside it."""
    at = QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())
    above = widget.parentWidget()
    while above is not None:
        if isinstance(above, QMenu):
            left = above.mapToGlobal(QPoint(0, 0)).x()
            return QRect(left, at.top(), above.width(), at.height()), Side.RIGHT
        if isinstance(above, QTabWidget):
            foot = above.mapToGlobal(QPoint(0, above.height())).y()
            return QRect(at.left(), at.top(), at.width(), foot - at.top()), side
        if isinstance(above, QToolBar) and above.orientation() == Qt.Orientation.Vertical:
            return at, Side.RIGHT
        if above.isWindow():
            break
        above = above.parentWidget()
    return at, side


class Explained(QObject):
    """Offers a widget's popup as the pointer or the keyboard focus reaches
    it, and gives the widget its text as its accessible description. A
    child of the widget: it goes with it."""

    def __init__(self, widget: QWidget, source: HelpSource, side: Side) -> None:
        super().__init__(widget)
        self._widget = widget
        self.source = source
        self._side = side
        widget.installEventFilter(self)
        self.describe()

    def describe(self) -> None:
        """The accessible description, in the interface language."""
        shown = self.source()
        self._widget.setAccessibleDescription(shown.text if shown is not None else "")

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        kind = event.type()
        # Every event of every icon passes here, most of them at start-up.
        if kind not in HEARD:
            return False
        if kind == QEvent.Type.Enter or (
            kind == QEvent.Type.FocusIn
            and isinstance(event, QFocusEvent)
            and event.reason() in KEYBOARD_FOCUS
        ):
            self.describe()  # a button that remembers may show another
            help_popups().offer(
                self._widget, self.source, lambda: _anchor(self._widget, self._side)
            )
        elif kind in LEAVES:
            help_popups().withdraw(self._widget)
        elif kind == QEvent.Type.ToolTip:
            # The popup says it, and more.
            return self.source() is not None
        return False


#: What ends the popup shown, wherever it happens.
ENDS = frozenset(
    {QEvent.Type.MouseButtonPress, QEvent.Type.Wheel, QEvent.Type.ApplicationDeactivate}
)
#: What ends a widget's, shown or to come.
LEAVES = frozenset(
    {
        QEvent.Type.Leave,
        QEvent.Type.FocusOut,
        QEvent.Type.Hide,
        QEvent.Type.MouseButtonPress,
    }
)
#: All that an icon's :class:`Explained` looks at.
HEARD = LEAVES | {QEvent.Type.Enter, QEvent.Type.FocusIn, QEvent.Type.ToolTip}
KEYBOARD_FOCUS = (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)

_popups: list[HelpPopups] = []


def help_popups() -> HelpPopups:
    """The application's popups, made when first asked for."""
    app = QCoreApplication.instance()
    assert app is not None
    if not _popups or not isValid(_popups[0]):
        _popups[:] = [HelpPopups(app)]
    return _popups[0]


def explain(widget: QWidget, key: str | Callable[[], str], side: Side = Side.BELOW) -> None:
    """Gives ``widget`` the popup of ``key``, or of the key a callable
    gives then: a button that remembers explains what it shows. The popup
    adds the widget's ``help_note()``, if it has one."""
    note = getattr(widget, "help_note", None)

    def source() -> Help | None:
        action = widget.defaultAction() if isinstance(widget, QToolButton) else None
        return help_for(
            key if isinstance(key, str) else key(),
            action,
            note() if callable(note) else "",
            widget.accessibleName(),
        )

    Explained(widget, source, side)


def explain_action(widget: QWidget | None, action: QAction, side: Side = Side.BELOW) -> None:
    """Gives ``widget``, which shows ``action``, that action's popup."""
    if widget is not None:
        Explained(widget, lambda: help_for(help_key(action), action), side)


def describe_all(window: QWidget) -> None:
    """Every accessible description in ``window`` again, for a new
    language."""
    for explained in window.findChildren(Explained):
        explained.describe()


class _MenuLeft(QObject):
    """Ends a list's popup as the pointer leaves the list."""

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Leave and isinstance(watched, QWidget):
            help_popups().withdraw(watched)
        return False


def explain_menu(menu: QMenu) -> None:
    """Gives each row of ``menu`` with a key its popup, beside the list."""

    def hovered(action: QAction) -> None:
        def where() -> tuple[QRect, Side]:
            row = menu.actionGeometry(action)
            return QRect(menu.mapToGlobal(QPoint(0, row.top())), row.size()), Side.RIGHT

        if help_popups().owner is menu and last[0] is action:
            return  # still on the same row
        last[0] = action
        if help_key(action):
            help_popups().offer(menu, lambda: help_for(help_key(action), action), where)
        else:
            help_popups().withdraw()

    last: list[QAction | None] = [None]
    menu.hovered.connect(hovered)
    menu.aboutToHide.connect(lambda: help_popups().withdraw(menu))
    menu.installEventFilter(_MenuLeft(menu))
