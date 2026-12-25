"""The ribbon (ADR 0015): tabs holding groups of tool buttons.

Qt has no ribbon, so this is a tab widget whose pages are rows of groups,
each group its buttons with its title underneath. As Open CAD Studio's
ribbon (maintainer, 2026-12-07), a group's large buttons are three rows
high, a :data:`LARGE_ICON` icon over the name, and its small ones stand
three to a column, :data:`ROW_HEIGHT` high, a :data:`SMALL_ICON` icon
alone, its name in its popup (ADR 0067 D1); a command without artwork
shows its name alone. The layer tools stand side by side under their list
(ADR 0060 D3). A control (the current layer's list, ADR 0049 D6) takes a small button's
place, one row high, built by a factory the window gives. A large
button's name of two words or more is set on two lines under its icon,
as AutoCAD's, so the button is as wide as its longer line, not its whole
name (maintainer, 2026-12-10). A tab wider than the
window scrolls sideways rather than widen the window. Double-clicking a tab
folds the ribbon to its tab bar, and again unfolds it.
"""

from collections.abc import Callable, Iterable, Mapping

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QActionEvent,
    QEnterEvent,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPaintEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyleOption,
    QStyleOptionToolButton,
    QStylePainter,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import (
    GEAR_ICON,
    LARGE_ICON,
    SMALL_ICON,
    control_icon,
    control_icon_files,
    group_settings_icon,
)
from arqstudiocad.ui.help_popup import explain
from arqstudiocad.ui.interface_font import (
    dress,
    fix_height,
    fix_width,
    follow,
    line_height,
    section,
)
from arqstudiocad.ui.panel_style import toggle_focus_style
from arqstudiocad.workspaces import (
    CONTROL_PREFIX,
    HATCHING,
    MENU_PREFIX,
    PANEL_PREFIX,
    TABLE_EDITOR,
    TOOL_PREFIXES,
    Arrangement,
    Discipline,
    DropDown,
    Panel,
    RibbonGroup,
    RibbonTab,
    Title,
    arranged_tab,
    ordered_tabs,
)

#: Small buttons stacked in one column of a group, and the rows a large
#: button spans.
ROWS = 3
#: A small button's height, and the gap between rows (Open CAD Studio's
#: ``ROW_H`` and ``GAP``); a large button spans the three rows.
ROW_HEIGHT = 22
ROW_GAP = 2
LARGE_HEIGHT = ROWS * ROW_HEIGHT + (ROWS - 1) * ROW_GAP
#: The gap between a tab's groups.
GROUP_GAP = 2
#: The contexts whose tab gives way to the one it came after.
PASSING = (TABLE_EDITOR, HATCHING)


def two_lines(name: str, metrics: QFontMetrics) -> str:
    """``name`` on two lines, broken at the space that makes the longer
    line shortest (the first line the shorter on a tie, as AutoCAD sets
    "Insert / Block"); a name of one word stays whole."""
    words = name.split()
    if len(words) < 2:
        return name

    def longer(at: int) -> int:
        first, second = " ".join(words[:at]), " ".join(words[at:])
        return max(metrics.horizontalAdvance(first), metrics.horizontalAdvance(second))

    at = min(range(1, len(words)), key=lambda at: (longer(at), at))
    return " ".join(words[:at]) + "\n" + " ".join(words[at:])


#: A large button's margin around its icon and name, and the gap between
#: them: the icon at the same height in every large button, one line of
#: name or two (:class:`LargeButton`).
LARGE_MARGIN = 3
LARGE_GAP = 1


def large_height(metrics: QFontMetrics) -> int:
    """A large button's height: :data:`LARGE_HEIGHT`, or what its icon and
    two lines of name, or the three rows beside it, need with a larger font
    (ADR 0068 D4)."""
    rows = ROWS * line_height(metrics, ROW_HEIGHT) + (ROWS - 1) * ROW_GAP
    return max(LARGE_HEIGHT, rows, LARGE_MARGIN + LARGE_ICON + LARGE_GAP + 2 * metrics.height())


#: The arrow after a large button's name when it has a list, as AutoCAD
#: draws it, and its gap from the name.
LARGE_ARROW = 7
LARGE_ARROW_GAP = 3


class LargeButton(QToolButton):
    """A large button: its name on two lines under its icon when it has
    two words or more (:func:`two_lines`). The name is its action's, or
    the one :meth:`set_name` gives a list-only button, and stays whole as
    its accessible name; the action, its tooltip and the catalogs never
    hold the break. The style draws its frame and its arrow; the icon is
    drawn at the top, as in every large button, and the name's lines
    close under it, so two fit in :data:`LARGE_HEIGHT`. With a list, an
    arrow follows the name, as AutoCAD's; a split button runs its command
    from its icon and opens its list from its name, each part lit on its
    own (maintainer, 2026-12-10)."""

    def __init__(self) -> None:
        super().__init__()
        self._name: str | None = None
        #: The commands whose names its width leaves room for, besides the
        #: one it shows.
        self._room: tuple[QAction, ...] = ()
        #: The part under the mouse, and whether the list is open.
        self._hover: str | None = None
        self._open = False
        self.setMouseTracking(True)

    def name(self) -> str:
        """Its name, whole."""
        if self._name is not None:
            return self._name
        action = self.defaultAction()
        return action.iconText() if action is not None else self.text().replace("\n", " ")

    def set_name(self, name: str) -> None:
        """Names a button without an action of its own."""
        self._name = name
        self._wrap()

    def keep_room(self, actions: Iterable[QAction]) -> None:
        """Keeps it as wide as the longest of the names of ``actions``, its
        list's, needs: showing another one does not move what follows it."""
        self._room = tuple(actions)
        self.updateGeometry()

    def _wrap(self) -> None:
        name = self.name()
        self.setText(two_lines(name, self.fontMetrics()))
        self.setAccessibleName(name)

    def setDefaultAction(self, action: QAction) -> None:  # noqa: N802 (Qt API)
        super().setDefaultAction(action)
        self._wrap()

    def actionEvent(self, event: QActionEvent) -> None:  # noqa: N802 (Qt API)
        # Qt sets the action's text again on every change of it (a new
        # language): broken again after it.
        super().actionEvent(event)
        if event.type() == QEvent.Type.ActionChanged and event.action() is self.defaultAction():
            self._wrap()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._wrap()

    def _split(self) -> int | None:
        """Where a split button's parts meet, as AutoCAD's: its icon above
        runs the command, its name and arrow below open the list. None for
        a button that is not split."""
        if self.popupMode() != QToolButton.ToolButtonPopupMode.MenuButtonPopup or not self.menu():
            return None
        return LARGE_MARGIN + self.iconSize().height() + LARGE_GAP

    def _part(self, y: float) -> str:
        split = self._split()
        return "upper" if split is None or y < split else "lower"

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        metrics = self.fontMetrics()
        widths: list[int] = []
        for text in (self.text(), *(two_lines(a.iconText(), metrics) for a in self._room)):
            widths += [metrics.horizontalAdvance(line) for line in text.split("\n")]
            if self.menu():
                # Its arrow after the name's last line.
                widths[-1] += LARGE_ARROW_GAP + LARGE_ARROW
        width = max(self.iconSize().width(), *widths) + 2 * LARGE_MARGIN + 4
        return QSize(width, large_height(metrics))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.sizeHint()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self._split() is None:
            super().mousePressEvent(event)
            return
        below = self._part(event.position().y()) == "lower"
        if event.button() == Qt.MouseButton.LeftButton and below:
            self._open = True
            self.update()
            try:
                self.showMenu()
            finally:
                self._open = False
                self.update()
            return
        # The icon: a button, not Qt's arrow at its side.
        QAbstractButton.mousePressEvent(self, event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        super().mouseMoveEvent(event)
        part = self._part(event.position().y())
        if part != self._hover:
            self._hover = part
            self.update()

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._hover = None
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        icon, text = QIcon(option.icon), option.text
        # The frame and the hover as the style draws them; the icon, the
        # name and the arrow after it drawn here.
        option.icon, option.text = QIcon(), ""
        option.features &= ~(
            QStyleOptionToolButton.ToolButtonFeature.HasMenu
            | QStyleOptionToolButton.ToolButtonFeature.MenuButtonPopup
        )
        option.subControls = QStyle.SubControl.SC_ToolButton
        painter = QStylePainter(self)
        split = self._split()
        if split is None:
            painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        else:
            # Each part lit on its own, as AutoCAD's.
            lit = QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Raised
            pressed = QStyle.StateFlag.State_Sunken
            plain = option.state & ~(lit | pressed)
            parts = (
                ("upper", QRect(0, 0, self.width(), split), self.isDown()),
                ("lower", QRect(0, split, self.width(), self.height() - split), self._open),
            )
            for name, rect, down in parts:
                one = QStyleOptionToolButton(option)
                one.rect = rect
                one.state = plain
                if self._hover == name and self.isEnabled():
                    one.state |= lit
                if down:
                    one.state |= pressed | lit
                painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, one)
        area = self.rect()
        size = self.iconSize()
        top = area.top() + LARGE_MARGIN
        if not icon.isNull():
            mode = (
                QIcon.Mode.Disabled
                if not self.isEnabled()
                else QIcon.Mode.Active
                if self.underMouse() and self.autoRaise()
                else QIcon.Mode.Normal
            )
            state = QIcon.State.On if self.isChecked() else QIcon.State.Off
            pixmap = icon.pixmap(size, self.devicePixelRatioF(), mode, state)
            left = area.left() + (area.width() - size.width()) // 2
            painter.drawPixmap(left, top, pixmap)
            top += size.height() + LARGE_GAP
        metrics = self.fontMetrics()
        line = metrics.height()
        lines = text.split("\n")
        for index, words in enumerate(lines):
            width = metrics.horizontalAdvance(words)
            arrow = bool(self.menu()) and index == len(lines) - 1
            whole = width + (LARGE_ARROW_GAP + LARGE_ARROW if arrow else 0)
            left = area.left() + (area.width() - whole) // 2
            painter.drawItemText(
                QRect(left, top, width + 1, line),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                self.palette(),
                self.isEnabled(),
                words,
                self.foregroundRole(),
            )
            if arrow:
                # AutoCAD's arrow, after the name: the list is there.
                mark = QStyleOption()
                mark.initFrom(self)
                mark.rect = QRect(left + width + LARGE_ARROW_GAP, top, LARGE_ARROW, line)
                painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, mark)
            top += line


#: A small button's width, its icon alone, and what its arrow adds
#: (ADR 0067 D1).
SMALL_WIDTH = 26
SMALL_ARROW = 12


class SmallButton(QToolButton):
    """A small button: its icon alone, and an arrow at its right when it
    has a list (ADR 0067 D1); its name alone without an icon. Qt draws a
    split button's arrow; one that only opens its list has the same here,
    where Qt's is a mark over the icon."""

    def _alone(self) -> bool:
        return self.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        if not self._alone():
            return super().sizeHint()
        width = SMALL_WIDTH + (SMALL_ARROW if self.menu() else 0)
        return QSize(width, line_height(self.fontMetrics(), ROW_HEIGHT))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        instant = self.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
        if not (self._alone() and instant and self.menu()):
            super().paintEvent(event)
            return
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        icon, option.icon, option.text = QIcon(option.icon), QIcon(), ""
        option.features = QStyleOptionToolButton.ToolButtonFeature.None_
        option.subControls = QStyle.SubControl.SC_ToolButton
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        size, left = self.iconSize(), self.width() - SMALL_ARROW
        mode = QIcon.Mode.Normal if self.isEnabled() else QIcon.Mode.Disabled
        pixmap = icon.pixmap(size, self.devicePixelRatioF(), mode)
        at = QPoint((left - size.width()) // 2, (self.height() - size.height()) // 2)
        painter.drawPixmap(at, pixmap)
        mark = QStyleOption()
        mark.initFrom(self)
        mark.rect = QRect(left, 0, SMALL_ARROW, self.height()).adjusted(2, 0, -2, 0)
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, mark)


#: Builds a ribbon control (a ``CONTROL_PREFIX`` name) for the window.
ControlFactory = Callable[[], QWidget]
#: Builds a ribbon panel (a ``PANEL_PREFIX`` name), the button its parent:
#: a menu the window fills before it shows (ADR 0052 D5).
PanelFactory = Callable[[QWidget], QMenu]


#: A command button dragged out of the ribbon: the button and its command;
#: True when a drag started (onto a custom palette, ADR 0058 D14).
CommandDragged = Callable[[QToolButton, str], bool]


class CommandDrag(QObject):
    """Watches a command button: pressed and dragged past the drag
    distance, it hands the command over (``dragged``) instead of clicking;
    when nothing takes it, the button behaves as before. ``command`` may be
    asked for at the drag: a button that remembers hands over what it
    shows (ADR 0061 D1)."""

    def __init__(
        self, button: QToolButton, command: str | Callable[[], str], dragged: CommandDragged
    ) -> None:
        super().__init__(button)
        self._button = button
        self._command = command
        self._dragged = dragged
        self._pressed: QPointF | None = None
        button.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if not isinstance(event, QMouseEvent):
            return False
        if event.type() == QEvent.Type.MouseButtonPress:
            left = event.button() == Qt.MouseButton.LeftButton
            self._pressed = event.position() if left else None
        elif event.type() == QEvent.Type.MouseButtonRelease:
            self._pressed = None
        elif (
            event.type() == QEvent.Type.MouseMove
            and self._pressed is not None
            and event.buttons() & Qt.MouseButton.LeftButton
            and (event.position() - self._pressed).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            self._pressed = None
            command = self._command if isinstance(self._command, str) else self._command()
            if self._dragged(self._button, command):
                self._button.setDown(False)
                return True
        return False


class RibbonMemory(QObject):
    """What the split buttons that remember last showed (ADR 0061 D1), by
    their list's :attr:`DropDown.memory_key`: buttons with the same list
    share it. ``remembered`` is what it starts with, ``store`` keeps each
    change (the workspace's settings)."""

    changed = Signal(str, str)

    def __init__(
        self,
        remembered: Mapping[str, str] | None = None,
        store: Callable[[dict[str, str]], None] | None = None,
    ) -> None:
        super().__init__()
        self._remembered = dict(remembered or {})
        self._store = store

    def get(self, key: str) -> str | None:
        return self._remembered.get(key)

    def set(self, key: str, item: str) -> None:
        """Remembers ``item`` for the buttons of list ``key``, which show it."""
        if self._remembered.get(key) == item:
            return
        self._remembered[key] = item
        if self._store is not None:
            self._store(dict(self._remembered))
        self.changed.emit(key, item)


class _Listener(QObject):
    """``slot`` as a receiver owned by ``owner``: connected to a signal, the
    connection ends when ``owner`` or the signal's sender is deleted."""

    def __init__(self, owner: QObject, slot: Callable[[str, str], None]) -> None:
        super().__init__(owner)
        self._slot = slot

    @Slot(str, str)
    def heard(self, key: str, item: str) -> None:
        self._slot(key, item)


class _Follower(QObject):
    """``shown`` as a receiver owned by ``owner``, as :class:`_Listener`'s:
    a list outlived by the action it shows hears no more of it."""

    def __init__(self, owner: QObject, shown: Callable[[], None]) -> None:
        super().__init__(owner)
        self._shown = shown

    @Slot()
    def changed(self) -> None:
        self._shown()


class GearButton(QToolButton):
    """The small gear at the right of a group's name: it runs ``action``,
    the group's settings dialog's command, and shows its name as a tip. Its
    drawing follows the theme, read from the palette: a theme is a palette
    (``theme.apply_theme``)."""

    def __init__(self, action: QAction) -> None:
        super().__init__()
        self._action = action
        self.setAutoRaise(True)
        self.setIconSize(QSize(GEAR_ICON, GEAR_ICON))
        self.setFixedSize(GEAR_ICON + 4, GEAR_ICON + 4)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clicked.connect(action.trigger)
        action.changed.connect(self.retranslate)
        self._themed()

    def _themed(self) -> None:
        dark = self.palette().window().color().lightness() < 128
        self.setIcon(group_settings_icon("dark" if dark else "light"))

    def retranslate(self) -> None:
        """Its tip and name: the dialog's, without the menu's ``&``."""
        name = self._action.text().replace("&", "").rstrip("…").rstrip(".")
        self.setToolTip(name)
        self.setAccessibleName(name)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt's name)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._themed()
        super().changeEvent(event)


class ControlIcon(QLabel):
    """The picture beside a control that has one, following the theme as
    the gear does."""

    def __init__(self, control: str) -> None:
        super().__init__()
        self._control = control
        self.setFixedSize(SMALL_ICON, SMALL_ICON)
        self._themed()

    def _themed(self) -> None:
        dark = self.palette().window().color().lightness() < 128
        icon = control_icon(self._control, "dark" if dark else "light")
        self.setPixmap(icon.pixmap(QSize(SMALL_ICON, SMALL_ICON), self.devicePixelRatioF()))

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt's name)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ApplicationPaletteChange):
            self._themed()
        super().changeEvent(event)


class NameButton(QToolButton):
    """The name of a group with a panel (ADR 0061 D7) and the arrow after
    it, one button: a click opens the panel, another closes it."""

    def __init__(self) -> None:
        super().__init__()
        self.setAutoRaise(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        metrics = self.fontMetrics()
        width = metrics.horizontalAdvance(self.text()) + LARGE_ARROW_GAP + LARGE_ARROW + 4
        return QSize(width, metrics.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return self.sizeHint()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        text, option.text = option.text, ""
        option.features = QStyleOptionToolButton.ToolButtonFeature.None_
        option.subControls = QStyle.SubControl.SC_ToolButton
        painter = QStylePainter(self)
        painter.drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option)
        width = self.fontMetrics().horizontalAdvance(text)
        left = (self.width() - width - LARGE_ARROW_GAP - LARGE_ARROW) // 2
        painter.drawItemText(
            QRect(left, 0, width + 1, self.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.palette(),
            self.isEnabled(),
            text,
            self.foregroundRole(),
        )
        mark = QStyleOption()
        mark.initFrom(self)
        mark.rect = QRect(left + width + LARGE_ARROW_GAP, 0, LARGE_ARROW, self.height())
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, mark)


#: The panel's top edge, the house orange.
PANEL_EDGE = "#FF8A1F"
#: The width of a control in a group's panel.
PANEL_CONTROL_WIDTH = 150
#: An icon in a list or a panel, a named row of a large button's list, and
#: the space around them, as on the approved mockup (ADR 0067 D1).
LIST_WIDTH = 30
LIST_HEIGHT = 28
LARGE_LIST_HEIGHT = 42
LIST_MARGIN = 4
#: What sets a name apart from the small icon beside it: Qt puts them
#: together.
NAMED_GAP = "\N{NO-BREAK SPACE}"
#: The keys that go from one button of a menu to the next, or back, and
#: those that run the one reached.
STEPS: Mapping[int, int] = {
    Qt.Key.Key_Down: 1,
    Qt.Key.Key_Right: 1,
    Qt.Key.Key_Up: -1,
    Qt.Key.Key_Left: -1,
}
RUNS = frozenset({Qt.Key.Key_Return, Qt.Key.Key_Enter})


class _MenuIcon(QToolButton):
    """A button of an :class:`IconMenu`, which hears its arrow keys and
    Enter: Qt would step out of the buttons."""

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() in STEPS or event.key() in RUNS:
            event.ignore()
            return
        super().keyPressEvent(event)


class IconMenu(QMenu):
    """A menu of icon buttons, made when it first opens (:meth:`fill`).
    Running a command from it closes it first. The arrow keys go from one
    button to the next, Enter runs it, and Esc closes the menu."""

    #: The command run from it, just before it runs.
    picked = Signal(QAction)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        section(self, "ribbon")
        #: Its commands' buttons, once made, in order.
        self.buttons: list[QToolButton] = []
        self._made = False
        self.aboutToShow.connect(self._make)

    def fill(self) -> QWidget:
        """What it holds."""
        raise NotImplementedError

    def _make(self) -> None:
        if self._made:
            return
        self._made = True
        holder = QWidgetAction(self)
        holder.setDefaultWidget(self.fill())
        self.addAction(holder)
        dress(self)

    def shut(self) -> None:
        """Closes it, as a command runs."""
        self.close()

    def command_button(
        self, action: QAction, large: bool = False, named: bool = False
    ) -> QToolButton:
        """A button showing ``action``, which closes the menu and then
        runs it: a dialog the command opens is not under the menu. A
        ``large`` one is its icon and its name; a small one its icon alone,
        or its name without one (ADR 0067 D1), or both if ``named``. The
        action is not the button's own: the menu bar shows it too."""
        button = _MenuIcon()
        button.setAutoRaise(True)
        side = LARGE_ICON if large else SMALL_ICON
        button.setIconSize(QSize(side, side))

        def shown() -> None:
            name, icon = action.text().replace("&", ""), action.icon()
            button.setText(NAMED_GAP + name if named and not large else name)
            button.setAccessibleName(name)
            button.setIcon(icon)
            button.setEnabled(action.isEnabled())
            button.setToolTip(action.toolTip())
            button.setCheckable(action.isCheckable())
            button.setChecked(action.isChecked())

        def run() -> None:
            self.shut()
            self.picked.emit(action)
            action.trigger()

        action.changed.connect(_Follower(button, shown).changed)
        button.clicked.connect(run)
        shown()
        if action.icon().isNull():
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        elif large or named:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        else:
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            button.setFixedWidth(LIST_WIDTH)
        if large or named:
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        fix_height(button, LARGE_LIST_HEIGHT if large else LIST_HEIGHT)
        self.buttons.append(button)
        return button

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        key, at = event.key(), self.focusWidget()
        ready = [button for button in self.buttons if button.isEnabled()]
        if at in ready:
            assert isinstance(at, QToolButton)
            if key in RUNS:
                at.click()
                return
            if key in STEPS:
                step = ready[(ready.index(at) + STEPS[key]) % len(ready)]
                step.setFocus(Qt.FocusReason.TabFocusReason)
                return
        elif ready and at in (None, self) and (key in STEPS or key == Qt.Key.Key_Tab):
            ready[0 if STEPS.get(key, 1) > 0 else -1].setFocus(Qt.FocusReason.TabFocusReason)
            return
        super().keyPressEvent(event)


class IconList(IconMenu):
    """The list of a button with a drop-down: a large button's, one item
    to a row, each its large icon and its name; a small one's, a row of
    icons alone (ADR 0067 D1), or, if ``listed`` says so, one item to a row
    with its small icon and its name (:attr:`DropDown.named`)."""

    def __init__(
        self,
        items: Mapping[str, QAction],
        large: bool,
        parent: QWidget,
        listed: DropDown | None = None,
    ) -> None:
        super().__init__(parent)
        self._items = dict(items)
        self._large = large
        self._listed = listed if listed is not None and listed.named else None
        #: The buttons that open a list beside this one, once made.
        self.branches: list[_Branch] = []

    @property
    def items(self) -> list[QAction]:
        """The commands it lists, in order."""
        return list(self._items.values())

    def in_a_row(self) -> bool:
        """Whether its popups go under it, not beside it."""
        return not self._large and self._listed is None

    def fill(self) -> QWidget:
        body = QWidget()
        direction = QBoxLayout.Direction
        way = direction.LeftToRight if self.in_a_row() else direction.TopToBottom
        column = QBoxLayout(way, body)
        column.setContentsMargins(LIST_MARGIN, LIST_MARGIN, LIST_MARGIN, LIST_MARGIN)
        column.setSpacing(0)
        listed = self._listed
        lists = {} if listed is None else {branch.name: branch for branch in listed.branches}
        for name in self._items if listed is None else listed.items:
            if listed is not None and name in listed.lines:
                column.addWidget(_line())
            if name in lists:
                button: QToolButton = self._branch(lists[name])
            else:
                button = self.command_button(self._items[name], self._large, listed is not None)
            explain(button, name)
            column.addWidget(button)
        return body

    def _branch(self, dropdown: DropDown) -> "_Branch":
        actions = {item: self._items[item] for item in dropdown.items}
        button = _Branch(self, dropdown, actions)
        button.menu_beside.picked.connect(self.picked)
        self.branches.append(button)
        self.buttons.append(button)
        return button


def _line() -> QWidget:
    """A line between two parts of a list."""
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    line.setFixedHeight(2 * LIST_MARGIN)
    return line


class _Beside(IconList):
    """The list an item of another opens beside it. Left, Esc and a click
    out of it close it, back to the other; so does the pointer once on
    another item of that one. A command run from it closes both."""

    def __init__(self, opener: "_Branch", dropdown: DropDown, items: Mapping[str, QAction]) -> None:
        super().__init__(items, False, opener, dropdown)
        self._opener = opener

    def shut(self) -> None:
        self.close()
        self._opener.owner.shut()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Left:
            self.close()
            return
        super().keyPressEvent(event)

    def _under(self, event: QMouseEvent) -> QToolButton | None:
        """The other list's button under the pointer: this one, open, hears
        it everywhere."""
        at = event.globalPosition().toPoint()
        found = [
            button
            for button in self._opener.owner.buttons
            if button.rect().contains(button.mapFromGlobal(at))
        ]
        return found[0] if found else None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self._under(event) not in (None, self._opener):
            self.close()
            return
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self.rect().contains(event.position().toPoint()):
            super().mousePressEvent(event)
            return
        owner, under = self._opener.owner, self._under(event)
        self.close()
        if under is not None and under is not self._opener and under.isEnabled():
            under.click()
        elif not owner.rect().contains(owner.mapFromGlobal(event.globalPosition().toPoint())):
            owner.close()


class _Branch(_MenuIcon):
    """An item of a list that opens another beside it: a click, Right,
    Enter, or the pointer resting on it."""

    def __init__(self, owner: IconMenu, dropdown: DropDown, items: Mapping[str, QAction]) -> None:
        super().__init__()
        #: The list it is in, or the panel.
        self.owner = owner
        self._title = dropdown.title
        self._actions = list(items.values())
        #: The list it opens.
        self.menu_beside = _Beside(self, dropdown, items)
        self.setAutoRaise(True)
        self.setCheckable(True)
        self.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        fix_height(self, LIST_HEIGHT)
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.timeout.connect(self.open_beside)
        for action in self._actions:
            action.changed.connect(_Follower(self, self._refresh).changed)
        self.clicked.connect(self.open_beside)
        self._refresh()

    def _refresh(self) -> None:
        """Its name in the interface language, the first one's icon, and
        pressed while one of its list is."""
        assert self._title is not None
        self.setText(NAMED_GAP + self._title())
        self.setAccessibleName(self._title())
        self.setIcon(self._actions[0].icon())
        self.setChecked(any(action.isChecked() for action in self._actions))

    def open_beside(self) -> None:
        self._rest.stop()
        self._refresh()  # a click on it pressed it, or not
        if not self.menu_beside.isVisible() and self.isVisible():
            inside = QPoint(self.width(), -LIST_MARGIN)
            self.menu_beside.popup(self.mapToGlobal(inside))

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (Qt API)
        super().enterEvent(event)
        style = self.style()
        self._rest.start(style.styleHint(QStyle.StyleHint.SH_Menu_SubMenuPopupDelay))

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._rest.stop()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Right:
            self.open_beside()
            return
        super().keyPressEvent(event)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return super().sizeHint() + QSize(SMALL_ARROW, 0)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        painter = QStylePainter(self)
        mark = QStyleOption()
        mark.initFrom(self)
        side = LARGE_ARROW
        mark.rect = QRect(self.width() - side - 4, (self.height() - side) // 2, side, side)
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowRight, mark)


class _PanelArrow(_Branch):
    """The arrow beside a button of a :class:`NamePanel`: a click opens the
    button's list under it."""

    def __init__(
        self,
        owner: "NamePanel",
        button: QToolButton,
        dropdown: DropDown,
        items: Mapping[str, QAction],
    ) -> None:
        self._button = button
        super().__init__(owner, dropdown, items)
        self.setCheckable(False)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFixedWidth(SMALL_ARROW + 2)

    def _refresh(self) -> None:
        self.setAccessibleName(tr("More of {name}", name=self._button.accessibleName()))

    def open_beside(self) -> None:
        self._refresh()
        if not self.menu_beside.isVisible() and self.isVisible():
            under = self._button.mapToGlobal(QPoint(0, self._button.height()))
            self.menu_beside.popup(under)

    def enterEvent(self, event: QEnterEvent) -> None:  # noqa: N802 (Qt API)
        QToolButton.enterEvent(self, event)  # only a click opens it

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        _MenuIcon.keyPressEvent(self, event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        QToolButton.paintEvent(self, event)
        painter = QStylePainter(self)
        mark = QStyleOption()
        mark.initFrom(self)
        mark.rect = self.rect().adjusted(2, 0, -2, 0)
        painter.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorArrowDown, mark)


class NamePanel(IconMenu):
    """The panel under a group's name (ADR 0061 D7), under an orange edge:
    its controls, one to a row after its title, and its commands, a row of
    small icons (ADR 0067 D1), as AutoCAD's slide-out panel (ADR 0066 D1).
    Another click on the name, Esc or a click outside closes it, as does
    running a command from it (a control's ``ran``, a command's button)."""

    def __init__(
        self,
        entries: Mapping[str, ControlFactory | QAction],
        parent: QWidget,
        lists: Mapping[str, tuple[DropDown, Mapping[str, QAction]]] | None = None,
    ) -> None:
        """``lists``: the drop-downs of its commands, by name, with what
        they list."""
        super().__init__(parent)
        self._entries = entries
        self._lists = lists or {}
        #: The arrows of the commands with a list, by name, once made.
        self.arrows: dict[str, _PanelArrow] = {}
        #: Its controls by name, once made.
        self.controls: dict[str, QWidget] = {}
        #: Its commands' buttons by name, once made.
        self.commands: dict[str, QToolButton] = {}
        self._labels: dict[str, QLabel] = {}

    def in_a_row(self) -> bool:
        """Whether its popups go under it: with icons alone in it."""
        return not self.controls

    def fill(self) -> QWidget:
        body = QFrame()
        body.setObjectName("ribbon_name_panel")
        # The ribbon's own color, not a menu's.
        body.setStyleSheet(
            "#ribbon_name_panel { background: palette(button);"
            f" border-top: 2px solid {PANEL_EDGE}; }}"
        )
        grid = QGridLayout(body)
        margin = 8 if any(not isinstance(e, QAction) for e in self._entries.values()) else 4
        grid.setContentsMargins(margin, margin, margin, margin)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        icons = QHBoxLayout()
        icons.setSpacing(0)
        for row, (name, entry) in enumerate(self._entries.items()):
            if isinstance(entry, QAction):
                button = self.command_button(entry)
                button.setObjectName(f"ribbon_panel_{name.lower().replace(' ', '_')}")
                icons.addWidget(button)
                explain(button, name)
                self.commands[name] = button
                if name in self._lists:
                    arrow = _PanelArrow(self, button, *self._lists[name])
                    arrow.setObjectName(f"{button.objectName()}_more")
                    explain(arrow, f"more:{name}")
                    icons.addWidget(arrow)
                    self.buttons.append(arrow)
                    self.arrows[name] = arrow
                continue
            control = entry()
            if getattr(control, "whole", False):  # with names of its own
                grid.addWidget(control, row, 0, 1, 2)
                self.controls[name] = control
                continue
            pressed = isinstance(control, QToolButton)
            if not pressed:  # an icon that stays pressed keeps its own width
                fix_width(control, PANEL_CONTROL_WIDTH, "ribbon")
            fix_height(control, ROW_HEIGHT)
            label = QLabel()
            label.setBuddy(control)
            ran = getattr(control, "ran", None)
            if ran is not None:
                ran.connect(self.close)
            grid.addWidget(label, row, 0)
            left = Qt.AlignmentFlag.AlignLeft if pressed else Qt.AlignmentFlag(0)
            grid.addWidget(control, row, 1, left)
            explain(control, name)
            self.controls[name], self._labels[name] = control, label
        if self.commands:
            icons.addStretch(1)
            grid.addLayout(icons, len(self._entries), 0, 1, 2)
        self.retranslate()
        return body

    def retranslate(self) -> None:
        for name, control in self.controls.items():
            retranslate = getattr(control, "retranslate", None)
            if callable(retranslate):
                retranslate()
            if name not in self._labels:
                continue
            title = getattr(control, "title", None)
            self._labels[name].setText(title() if callable(title) else control.accessibleName())


class ButtonRow(QWidget):
    """Small buttons side by side, ``spread`` over the row's width in as many
    ``places``, so that those of two rows stand in columns (ADR 0060 D3), or
    one after another at its left."""

    def __init__(self, places: int, spread: bool = True) -> None:
        super().__init__()
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(0)
        self._filled = 0
        for place in range(places):
            self._grid.setColumnMinimumWidth(2 * place, SMALL_WIDTH)
            if place and spread:
                self._grid.setColumnStretch(2 * place - 1, 1)
        if not spread:
            self._grid.setColumnStretch(2 * places, 1)

    def add(self, widget: QWidget) -> None:
        """A button, or a control, which takes the room that is left."""
        self._grid.addWidget(widget, 0, 2 * self._filled)
        if not isinstance(widget, QToolButton):
            self._grid.setColumnStretch(2 * self._filled, 100)
        self._filled += 1


class RibbonGroupWidget(QFrame):
    def __init__(
        self,
        group: RibbonGroup,
        actions: Mapping[str, QAction],
        controls: Mapping[str, ControlFactory] | None = None,
        panels: Mapping[str, PanelFactory] | None = None,
        dragged: CommandDragged | None = None,
        memory: RibbonMemory | None = None,
    ) -> None:
        """``controls`` builds the group's controls and ``panels`` its
        panels; one they do not name is left out (a ribbon without a
        drawing session, in a test). ``dragged``: a command button dragged
        out (D14). ``memory``: what the buttons that remember share; one of
        the group's own without it."""
        super().__init__()
        self.group = group
        self._memory = memory if memory is not None else RibbonMemory()
        self.setObjectName(f"ribbon_group_{group.name}")
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.buttons: list[QToolButton] = []
        #: The group's controls by name, as built.
        self.controls: dict[str, QWidget] = {}
        grid = QGridLayout()
        grid.setSpacing(ROW_GAP)
        #: The drop-down-only buttons and their titles, named again on a
        #: language change.
        self._titled: list[tuple[QToolButton, DropDown | Panel]] = []
        #: The panel buttons: their menus offer no actions.
        self._panel_buttons: list[QToolButton] = []
        #: What each button that remembers shows (ADR 0061 D1).
        self._shown: dict[QToolButton, str] = {}
        #: The command buttons with a name of their own on the ribbon.
        self._named: list[tuple[QToolButton, Title]] = []
        col, row = 0, 0
        #: The places of each row of buttons side by side, by its first one,
        #: and the row being filled.
        rows = {names[0]: places for names, places in group.rows()}
        strip = ButtonRow(0)
        for name in group.commands:
            if row and name in group.column_starts:
                col, row = col + 1, 0
            if name in rows:
                strip = ButtonRow(rows[name], spread=not group.row_starts)
                fix_height(strip, ROW_HEIGHT)
                grid.addWidget(strip, row, col)
                row += 1
                if row == ROWS:
                    col, row = col + 1, 0
            if name.startswith(CONTROL_PREFIX):
                factory = (controls or {}).get(name)
                if factory is None:
                    continue
                control = factory()
                if name in group.large:
                    if row:
                        col, row = col + 1, 0
                    follow(control, lambda c: c.setFixedHeight(large_height(c.fontMetrics())))
                    grid.addWidget(control, 0, col, ROWS, 1)
                    self.controls[name] = control
                    # What it shows names the group (the Hatch tab's fill).
                    titled = getattr(control, "titled", None)
                    if titled is not None:
                        titled.connect(self._entitle)
                    col += 1
                    continue
                fix_height(control, ROW_HEIGHT)
                width = group.control_width(name)
                if width is not None:
                    fix_width(control, width, "ribbon")
                explain(control, name)
                self.controls[name] = control
                if name in group.in_row:
                    strip.add(control)
                    continue
                grid.addWidget(self._with_icon(name, control), row, col, Qt.AlignmentFlag.AlignLeft)
                row += 1
                if row == ROWS:
                    col, row = col + 1, 0
                continue
            if name.startswith(PANEL_PREFIX):
                panel_factory = (panels or {}).get(name)
                spec = group.panel(name)
                if panel_factory is None or spec is None:
                    continue
                button = self._panel_button(spec, panel_factory, actions, name in group.large)
            else:
                button = self._button(name, group.dropdown(name), actions, name in group.large)
                if dragged is not None and not name.startswith((MENU_PREFIX, *TOOL_PREFIXES)):
                    CommandDrag(button, self._command_shown(button, name), dragged)
                own = group.button_title(name)
                if own is not None:
                    self._named.append((button, own))
            has_icon = not button.icon().isNull()
            if name in group.large:
                if row:  # a large button starts a column of its own
                    col, row = col + 1, 0
                style = Qt.ToolButtonStyle.ToolButtonTextUnderIcon
                button.setIconSize(QSize(LARGE_ICON, LARGE_ICON))
                follow(button, lambda b: b.setFixedHeight(large_height(b.fontMetrics())))
                grid.addWidget(button, 0, col, ROWS, 1)
                col += 1
            else:
                style = Qt.ToolButtonStyle.ToolButtonIconOnly
                button.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
                fix_height(button, ROW_HEIGHT)
                if name in group.in_row:
                    strip.add(button)
                else:
                    grid.addWidget(button, row, col, Qt.AlignmentFlag.AlignLeft)
                    row += 1
                    if row == ROWS:
                        col, row = col + 1, 0
            button.setToolButtonStyle(style if has_icon else Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setAutoRaise(True)
            if name in actions and actions[name].isCheckable():
                # Pressed while what it toggles is open (ADR 0025 D2).
                button.setStyleSheet(toggle_focus_style())
            self.buttons.append(button)
        #: The panel under the group's name (ADR 0061 D7); None without
        #: one, or in a ribbon that builds none of its controls.
        self.name_panel: NamePanel | None = None
        #: The group's name: a button when it opens a panel.
        self.title: QLabel | NameButton
        offered: dict[str, ControlFactory | QAction] = {}
        for name in group.name_panel:
            if name.startswith(CONTROL_PREFIX):
                if name in (controls or {}):
                    offered[name] = (controls or {})[name]
            elif name in actions:
                offered[name] = actions[name]
        if offered:
            name_button = NameButton()
            name_button.setObjectName(f"ribbon_name_{group.name}")
            lists = {
                name: (found, {item: actions[item] for item in found.commands})
                for name in offered
                if (found := group.dropdown(name)) is not None
            }
            self.name_panel = NamePanel(offered, name_button, lists)
            name_button.setMenu(self.name_panel)
            self.title = name_button
        else:
            self.title = QLabel()
            self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        #: The gear that opens the group's settings, at the right of its
        #: name (ADR 0061 D4); None for a group without settings or whose
        #: command this ribbon lacks.
        self.gear: GearButton | None = None
        name_strip = QHBoxLayout()
        name_strip.setContentsMargins(0, 0, 0, 0)
        name_strip.setSpacing(2)
        name_strip.addWidget(self.title, 1)
        settings = actions.get(group.settings) if group.settings else None
        if settings is not None and group.settings is not None:
            self.gear = GearButton(settings)
            self.gear.setObjectName(f"ribbon_gear_{group.name}")
            explain(self.gear, group.settings)
            name_strip.addWidget(self.gear, 0, Qt.AlignmentFlag.AlignVCenter)
        column = QVBoxLayout(self)
        column.setContentsMargins(4, 2, 4, 2)
        column.setSpacing(0)
        column.addLayout(grid, 1)
        column.addLayout(name_strip)
        self.retranslate()

    def _with_icon(self, name: str, control: QWidget) -> QWidget:
        """``control`` after its picture, if it has one."""
        if not control_icon_files(name, "dark"):
            return control
        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(2, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(ControlIcon(name))
        row.addWidget(control)
        return holder

    def _button(
        self,
        name: str,
        dropdown: DropDown | None,
        actions: Mapping[str, QAction],
        large: bool,
    ) -> QToolButton:
        """A command's button; with a drop-down, AutoCAD's split button (a
        click runs the command, the arrow opens the list) or, for a
        drop-down-only name, a button that opens the list. The list is the
        button's own, never the shared action's: the menu bar shows that
        action too, and would turn it into a submenu."""
        button = LargeButton() if large else SmallButton()
        button.setObjectName(f"ribbon_button_{name.lower().replace(':', '_')}")
        if not name.startswith(MENU_PREFIX):
            button.setDefaultAction(actions[name])
        explain(button, lambda: self._shown.get(button, name))
        if dropdown is None:
            return button
        listed = {item: actions[item] for item in dropdown.commands}
        button.setMenu(IconList(listed, large, button, dropdown))
        if dropdown.remember:
            self._remember(button, dropdown, actions)
        if dropdown.steady and isinstance(button, LargeButton):
            button.keep_room(actions[item] for item in dropdown.items)
        if name.startswith(MENU_PREFIX):
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            # Its icon follows the theme with the action it is taken from.
            shown = actions[dropdown.icon or dropdown.items[0]]
            button.setIcon(shown.icon())
            shown.changed.connect(lambda: button.setIcon(shown.icon()))
            self._titled.append((button, dropdown))
        else:
            button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        return button

    def _command_shown(self, button: QToolButton, name: str) -> Callable[[], str]:
        """The command ``button`` runs now: what it remembers, or its own."""
        return lambda: self._shown.get(button, name).split(" ", 1)[0]

    def _remember(
        self, button: QToolButton, dropdown: DropDown, actions: Mapping[str, QAction]
    ) -> None:
        """Makes ``button`` show the item last picked from its list, here
        or on any button with the same list (ADR 0061 D1). Running a
        command elsewhere (the command line, the menu bar) changes
        nothing: only a pick from the list does."""
        key = dropdown.memory_key
        items = {actions[item]: item for item in dropdown.items}

        def show(item: str | None) -> None:
            if item in dropdown.items and actions[item] is not button.defaultAction():
                button.setDefaultAction(actions[item])
                self._shown[button] = item

        def changed(changed_key: str, item: str) -> None:
            if changed_key == key:
                show(item)

        show(self._memory.get(key))
        menu = button.menu()
        assert isinstance(menu, IconList)
        menu.picked.connect(lambda action: self._memory.set(key, items[action]))
        # Heard through a child of the button: Qt ends the connection when
        # either goes, the button (a tab rebuilt by Interface Settings) or
        # the memory (first, as the application closes).
        self._memory.changed.connect(_Listener(button, changed).heard)

    def _panel_button(
        self,
        spec: Panel,
        factory: PanelFactory,
        actions: Mapping[str, QAction],
        large: bool,
    ) -> QToolButton:
        """A button that opens a panel, as a drop-down-only one opens its
        list: ``spec``'s title and its command's icon, following the theme."""
        button = LargeButton() if large else SmallButton()
        button.setObjectName(f"ribbon_button_{spec.name.lower().replace(':', '_')}")
        button.setMenu(factory(button))
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        source = actions[spec.icon]
        button.setIcon(source.icon())
        source.changed.connect(lambda: button.setIcon(source.icon()))
        self._titled.append((button, spec))
        self._panel_buttons.append(button)
        explain(button, spec.icon)
        return button

    def actions_shown(self) -> list[QAction]:
        """Every action the group offers: its buttons' and their drop-down
        lists', in order; a panel offers none."""
        found: list[QAction] = []
        for button in self.buttons:
            if button in self._panel_buttons:
                continue
            action = button.defaultAction()
            if action is not None and action not in found:
                found.append(action)
            menu = button.menu()
            if isinstance(menu, IconList):
                found += [a for a in menu.items if a not in found]
        return found

    def _entitle(self, title: str) -> None:
        """One of its controls names it; again after each change of language."""
        self.title.setText(title)

    def retranslate(self) -> None:
        self.title.setText(self.group.title())
        if self.name_panel is not None:
            self.name_panel.retranslate()
        if self.gear is not None:
            self.gear.retranslate()
        for control in self.controls.values():
            retranslate = getattr(control, "retranslate", None)
            if callable(retranslate):
                retranslate()
        for button, title in self._named:
            if isinstance(button, LargeButton):
                button.set_name(title())
            else:
                button.setText(title())
                button.setAccessibleName(title())
        for button, dropdown in self._titled:
            assert dropdown.title is not None
            if isinstance(button, LargeButton):
                button.set_name(dropdown.title())
            else:
                button.setText(dropdown.title())
                button.setAccessibleName(dropdown.title())
            button.setToolTip(dropdown.title())


class RibbonPage(QScrollArea):
    """A tab's groups, scrolled sideways when the window is narrower than
    they are, so the ribbon never sets the window's width (small screens,
    ADR 0013 D5.8)."""

    def __init__(self, page: QWidget | None = None) -> None:
        """``page``: its groups, or ``None`` until the tab is first shown."""
        super().__init__()
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        if page is not None:
            self.setWidget(page)

    def _height(self) -> int:
        """The groups' height, and the scroll bar's while it shows."""
        page = self.widget()
        height = page.sizeHint().height() if page is not None else 0
        if page is not None and page.sizeHint().width() > self.viewport().width():
            height += self.horizontalScrollBar().sizeHint().height()
        return height

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        page = self.widget()
        return QSize(page.sizeHint().width() if page is not None else 0, self._height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(0, self._height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        # The scroll bar comes or goes: the ribbon's height follows.
        self.updateGeometry()


class Ribbon(QTabWidget):
    """The ribbon of one discipline."""

    folded_changed = Signal(bool)

    def __init__(
        self,
        discipline: Discipline,
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
        order: tuple[str, ...] = (),
        controls: Mapping[str, ControlFactory] | None = None,
        panels: Mapping[str, PanelFactory] | None = None,
        arrangements: Mapping[str, Arrangement] | None = None,
        dragged: CommandDragged | None = None,
        memory: RibbonMemory | None = None,
    ) -> None:
        """``arrangements``: the user's placing of a tab's buttons, by tab
        name (ADR 0055 D3); a tab without one shows the discipline's.
        ``dragged``: a command button dragged out (ADR 0058 D14).
        ``memory``: what its split buttons remember (ADR 0061 D1), shared
        by every tab; one of its own without it."""
        super().__init__(parent)
        self.discipline = discipline
        self.setObjectName(f"ribbon_{discipline.name}")
        section(self, "ribbon")
        self.setDocumentMode(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._actions = actions
        self._controls = controls
        self._panels = panels
        self._dragged = dragged
        self.memory = memory if memory is not None else RibbonMemory()
        self._tab_groups: dict[str, list[RibbonGroupWidget]] = {}
        self._pages: dict[str, RibbonPage] = {}
        self._arrangements: dict[str, Arrangement | None] = {}
        # A tab's groups are made when it first comes to the front, or
        # when they are asked for: most tabs are not opened at start-up,
        # and making them all was most of the ribbon's cost then.
        for tab in discipline.ribbon:
            self._arrangements[tab.name] = (arrangements or {}).get(tab.name)
            self._pages[tab.name] = RibbonPage()
        #: The tabs as shown, in the user's order.
        self.tabs: tuple[RibbonTab, ...] = ()
        self._context: str | None = None
        self._context_name: Title | None = None
        #: The tab in front before one of :data:`PASSING`.
        self._before = ""
        self._folded = False
        self.tabBar().tabBarDoubleClicked.connect(self._on_double_click)
        self.currentChanged.connect(self._fill_current)
        self.set_order(order)

    @property
    def groups(self) -> list[RibbonGroupWidget]:
        """Every tab's groups as shown, tab by tab in the discipline's
        order."""
        return [group for tab in self.discipline.ribbon for group in self._filled(tab.name)]

    def tab_groups(self, name: str) -> list[RibbonGroupWidget]:
        """Tab ``name``'s groups as shown."""
        return list(self._filled(name))

    def is_filled(self, name: str) -> bool:
        """Whether tab ``name``'s groups have been made."""
        return name in self._tab_groups

    def _filled(self, name: str) -> list[RibbonGroupWidget]:
        """Tab ``name``'s groups, made now if they were not yet."""
        if name not in self._tab_groups:
            tab = next(tab for tab in self.discipline.ribbon if tab.name == name)
            page = self._pages[name]
            # Each group translates itself as it is made.
            page.setWidget(self._contents(tab, self._arrangements[name]))
            dress(page)
        return self._tab_groups[name]

    def _fill_current(self, _index: int = -1) -> None:
        """The tab in front made, if it was not yet."""
        if 0 <= self.currentIndex() < len(self.tabs):
            self._filled(self.tabs[self.currentIndex()].name)

    def set_arrangement(self, name: str, arrangement: Arrangement | None) -> None:
        """Shows tab ``name``'s buttons as ``arrangement`` places them
        (ADR 0055 D3), or as the discipline does for ``None``; the tab in
        front stays in front."""
        old = self._pages[name]
        self._arrangements[name] = arrangement
        self._tab_groups.pop(name, None)
        page = RibbonPage()
        self._pages[name] = page
        index = self.indexOf(old)
        if index >= 0:
            current = self.currentIndex()
            self.blockSignals(True)
            self.removeTab(index)
            self.insertTab(index, page, "")
            self.setCurrentIndex(current)
            self.blockSignals(False)
            self.retranslate()
            self.set_context(self._context, self._context_name)
        self._fill_current()
        old.deleteLater()

    def _contents(self, tab: RibbonTab, arrangement: Arrangement | None) -> QWidget:
        """Tab ``tab``'s groups side by side."""
        shown = tab if arrangement is None else arranged_tab(tab, arrangement)
        page = QWidget()
        page.setObjectName(f"ribbon_tab_{tab.name}")
        row = QHBoxLayout(page)
        row.setContentsMargins(2, 2, 2, 2)
        # Groups side by side, as the mockup's (ADR 0049): the Home tab
        # fits 1366 px in English and Spanish (brief §8).
        row.setSpacing(GROUP_GAP)
        widgets = []
        for group in shown.groups:
            widget = RibbonGroupWidget(
                group, self._actions, self._controls, self._panels, self._dragged, self.memory
            )
            row.addWidget(widget)
            widgets.append(widget)
        row.addStretch(1)
        self._tab_groups[tab.name] = widgets
        return page

    def set_order(self, names: tuple[str, ...]) -> None:
        """Shows the tabs in the user's order (:func:`ordered_tabs`),
        keeping the one in front."""
        current = self.tabs[self.currentIndex()].name if self.count() else None
        self.tabs = ordered_tabs(self.discipline, names)
        self.blockSignals(True)
        while self.count():
            self.removeTab(0)
        for tab in self.tabs:
            self.addTab(self._pages[tab.name], "")
        self.blockSignals(False)
        self.retranslate()
        self.set_context(self._context, self._context_name)
        names_shown = [tab.name for tab in self.tabs]
        if current in names_shown:
            self.setCurrentIndex(names_shown.index(current))
        self._fill_current()

    def retranslate(self) -> None:
        self._name_tabs()
        # The tabs made so far: the others are translated as they are made.
        for groups in self._tab_groups.values():
            for group in groups:
                group.retranslate()

    def _name_tabs(self) -> None:
        for index, tab in enumerate(self.tabs):
            named = self._context_name if tab.context == self._context else None
            title = (named if tab.context is not None and named else tab.title)()
            if title != self.tabText(index):
                self.setTabText(index, title)

    def set_context(self, context: str | None, named: Title | None = None) -> None:
        """Shows the contextual tabs of ``context`` only, ``named`` so when
        they have another name now, and brings the
        first of them forward when it starts; leaving it, the first tab.
        The Table Editor's and the Hatch tab give way to the tab they came
        after, for they are entered and left often (ADR 0069 D5, 0070 D4)."""
        left, self._context = self._context, context
        self._context_name = named
        self._name_tabs()
        current = self.tabs[self.currentIndex()] if self.count() else None
        names = [tab.name for tab in self.tabs]
        if context in PASSING and left not in PASSING and current is not None:
            self._before = current.name
        entering = None
        for index, tab in enumerate(self.tabs):
            shown = tab.context is None or tab.context == context
            self.setTabVisible(index, shown)
            if tab.context is not None and shown and entering is None:
                entering = index
        if left in PASSING and context not in PASSING:
            if current is not None and current.context == left:
                before = self._before
                back = names.index(before) if before in names else 0
                self.setCurrentIndex(back if self.isTabVisible(back) else 0)
        elif entering is not None and current is not None and current.context != context:
            self.setCurrentIndex(entering)
        elif current is not None and current.context not in (None, context):
            self.setCurrentIndex(0)

    @property
    def folded(self) -> bool:
        return self._folded

    def set_folded(self, folded: bool) -> None:
        """Folded, only the tab bar shows; unfolded, the current tab's tools."""
        if folded == self._folded:
            return
        self._folded = folded
        stack = self.findChild(QStackedWidget)
        if stack is not None:
            stack.setVisible(not folded)
        self.setMaximumHeight(self.tabBar().sizeHint().height() if folded else 16_777_215)
        self.folded_changed.emit(folded)

    def _on_double_click(self, index: int) -> None:
        if index >= 0:
            self.set_folded(not self._folded)
