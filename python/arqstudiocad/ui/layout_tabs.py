"""The strip at the foot of a drawing (ADR 0072 D2): Model and the drawing's
layouts, one of them in front. A button at the left lists them all, for when
they do not fit.

The strip only says what was chosen: the session brings it to the front, and
:meth:`LayoutTabs.show_layouts` shows what the drawing then says. So do the +
that makes a layout, a double click that renames one where its name is,
dragging one among the others, and the menu of a right click (D6).
"""

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QContextMenuEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
)
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QTabBar,
    QToolButton,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import start_icon
from arqstudiocad.ui.custom_mark import palette_theme
from arqstudiocad.ui.document_tabs import MARK, strip_role
from arqstudiocad.ui.help_popup import Side, explain
from arqstudiocad.ui.interface_font import dress, follow, line_height, section
from arqstudiocad.ui.popup import popup
from arqstudiocad.ui.theme import Theme

#: A tab's height without its border, with the system's font.
TAB_HEIGHT = 23


def tabs_style(height: int = TAB_HEIGHT) -> str:
    """The tabs, the one in front marked under it."""
    return f"""
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: palette(window-text);
    border: none; border-bottom: 2px solid transparent;
    height: {height}px; padding: 0 13px; margin: 0;
}}
QTabBar::tab:hover:!selected {{ background: palette(button); }}
QTabBar::tab:selected {{
    background: palette(button); border-bottom: 2px solid {MARK};
}}
"""


class LayoutBar(QTabBar):
    """The tabs. Model stays the first: it is not dragged, and what is
    dropped before it goes after it."""

    #: A tab was dropped elsewhere: its index before and now.
    dropped = Signal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pressed: int | None = None
        self._now: int | None = None
        #: Whether a tab is held: what is current changes its place alone.
        self.held = False
        self.tabMoved.connect(self._moved)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        self.held = False
        index = self.tabAt(event.position().toPoint())
        self._pressed = self._now = index if index > 0 else None
        self.setMovable(index > 0)
        super().mousePressEvent(event)
        self.held = self._pressed is not None

    def _moved(self, before: int, after: int) -> None:
        # The one dragged jumps over each of those in its way.
        if self._now == before:
            self._now = after
        elif self._now == after:
            self._now = before

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        super().mouseReleaseEvent(event)
        self.held = False
        was, now = self._pressed, self._now
        self._pressed = self._now = None
        if was is not None and now is not None and was != now:
            self.dropped.emit(was, now)


class NameField(QLineEdit):
    """A layout's name, over its tab, while it is written: Enter or leaving
    it keeps it, Esc does not."""

    #: It was written: the name, or None to leave it as it was.
    ended = Signal(object)

    def __init__(self, name: str, parent: QWidget) -> None:
        super().__init__(name, parent)
        self.setObjectName("layout_name")
        self.setAccessibleName(tr("Name of the layout"))
        # The tab is behind: its own name is not to show through.
        self.setStyleSheet("QLineEdit { background: palette(base); }")
        self._over = False
        self.editingFinished.connect(lambda: self._end(self.text()))

    def _end(self, name: str | None) -> None:
        if not self._over:
            self._over = True
            self.ended.emit(name)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self._end(None)
            event.accept()
            return
        super().keyPressEvent(event)


class LayoutTabs(QWidget):
    """Model and the layouts, by name; ``None`` stands for Model."""

    #: A tab was chosen: its layout, or ``None`` for Model.
    chosen = Signal(object)
    #: One more layout is wanted: the +.
    new_wanted = Signal()
    #: A layout, and the name written for it.
    renamed = Signal(object, str)
    #: A layout, and its new place among the layouts, 0 the first.
    moved = Signal(object, int)
    #: The menu of a tab is wanted, ``None`` for Model's or beside them, and
    #: where on the screen.
    menu_wanted = Signal(object, QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("layout_tabs")
        self.list_button = QToolButton()
        self.list_button.setObjectName("layout_list")
        self.list_button.setAutoRaise(True)
        self.list_button.setIconSize(QSize(16, 16))
        self.list_button.setFixedWidth(28)
        self.list_button.clicked.connect(self.open_list)
        self.list_button.setAccessibleName(tr("List of layouts"))
        explain(self.list_button, "layout:list", Side.ABOVE)
        self.bar = LayoutBar()
        self.bar.setObjectName("layout_tab_bar")
        self.bar.setDrawBase(False)
        self.bar.setExpanding(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideNone)
        self.bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.bar.currentChanged.connect(self._bar_changed)
        self.bar.tabBarDoubleClicked.connect(self._double_clicked)
        self.bar.dropped.connect(self._dropped)
        self.new_button = QToolButton()
        self.new_button.setObjectName("layout_new")
        self.new_button.setAutoRaise(True)
        self.new_button.setIconSize(QSize(16, 16))
        self.new_button.setFixedWidth(28)
        self.new_button.clicked.connect(lambda _on=False: self.new_wanted.emit())
        self.new_button.setAccessibleName(tr("New layout"))
        explain(self.new_button, "LAYOUTNEW", Side.ABOVE)
        #: Where a name is being written, if any.
        self.field: NameField | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.list_button)
        row.addWidget(self.bar)
        row.addWidget(self.new_button)
        row.addStretch(1)
        #: What each tab brings to the front.
        self._ids: list[int | None] = []
        self._names: list[str] = []
        #: What the list has after the tabs.
        self.more: list[QAction] = []
        #: The list open now, if any.
        self.menu: QMenu | None = None
        self._theme: Theme = palette_theme(self.palette())
        section(self, "tabs")
        follow(self, LayoutTabs._style)

    def set_theme(self, theme: Theme) -> None:
        """The strip in ``theme``'s colors."""
        self._theme = theme
        self._style()
        # Qt passes over what holds a widget under a style sheet when the
        # application's palette changes: it is taken again here.
        self.setPalette(QPalette())

    def _style(self) -> None:
        self.bar.setStyleSheet(tabs_style(line_height(self.bar.fontMetrics(), TAB_HEIGHT)))
        self.list_button.setIcon(start_icon("list", self._theme))
        self.new_button.setIcon(start_icon("plus", self._theme))
        dress(self.bar)

    @property
    def ids(self) -> list[int | None]:
        """The layouts in the order of their tabs, ``None``, Model, first."""
        return list(self._ids)

    @property
    def front(self) -> int | None:
        """The layout whose tab is in front; ``None`` for Model."""
        index = self.bar.currentIndex()
        return self._ids[index] if 0 <= index < len(self._ids) else None

    def show_layouts(self, layouts: list[tuple[int, str]], front: int | None) -> None:
        """Model and ``layouts``, each its identity and its name, ``front``
        in front."""
        ids: list[int | None] = [None, *(layout for layout, _ in layouts)]
        names = [tr("Model"), *(name for _, name in layouts)]
        if (ids, names) != (self._ids, self._names):
            self._stop_naming()
        self.bar.blockSignals(True)
        try:
            if (ids, names) != (self._ids, self._names):
                while self.bar.count() > len(ids):
                    self.bar.removeTab(self.bar.count() - 1)
                for index, name in enumerate(names):
                    # An & would be the key of a shortcut.
                    shown = name.replace("&", "&&")
                    if index < self.bar.count():
                        self.bar.setTabText(index, shown)
                    else:
                        self.bar.addTab(shown)
                self._ids, self._names = ids, names
            self.bar.setCurrentIndex(ids.index(front) if front in ids else 0)
        finally:
            self.bar.blockSignals(False)

    def beside(self, step: int) -> int | None:
        """The layout ``step`` tabs from the one in front, no further than
        the first or the last."""
        index = self.bar.currentIndex() + step
        return self._ids[max(0, min(index, len(self._ids) - 1))]

    def open_list(self) -> None:
        """Every tab in a menu, the one in front checked."""
        menu = QMenu(self)
        menu.setObjectName("layout_list_menu")
        for layout, name in zip(self._ids, self._names, strict=True):
            action = menu.addAction(name.replace("&", "&&"))
            action.setCheckable(True)
            action.setChecked(layout == self.front)
            action.triggered.connect(lambda _checked=False, layout=layout: self._choose(layout))
        menu.addSeparator()
        menu.addActions(self.more)
        menu.aboutToHide.connect(menu.deleteLater)
        self.menu = menu
        size = menu.sizeHint()
        popup(menu, self.list_button.mapToGlobal(QPoint(0, -size.height())))

    def _bar_changed(self, index: int) -> None:
        if 0 <= index < len(self._ids) and not self.bar.held:
            self.chosen.emit(self._ids[index])

    # Renaming, dragging and the menu

    def _double_clicked(self, index: int) -> None:
        if index > 0:
            self.name(self._ids[index])

    def name(self, layout: int | None) -> None:
        """Has the name of ``layout`` written over its tab."""
        if layout is None or layout not in self._ids:
            return
        self._stop_naming()
        index = self._ids.index(layout)
        field = NameField(self._names[index], self.bar)
        field.setFont(self.bar.font())
        field.setGeometry(self.bar.tabRect(index))
        field.ended.connect(lambda name: self._named(layout, name))
        self.field = field
        field.show()
        field.setFocus()
        field.selectAll()

    def _named(self, layout: int, name: str | None) -> None:
        self._stop_naming()
        written = None if name is None else name.strip()
        if written and layout in self._ids and written != self._names[self._ids.index(layout)]:
            self.renamed.emit(layout, written)

    def _stop_naming(self) -> None:
        field, self.field = self.field, None
        if field is not None:
            field.blockSignals(True)
            field.hide()
            field.deleteLater()

    def _dropped(self, was: int, now: int) -> None:
        """The tabs as the drawing has them until it says otherwise."""
        layout, ids = self._ids[was], self._ids
        shown = [
            (each, name) for each, name in zip(ids, self._names, strict=True) if each is not None
        ]
        self._ids, self._names = [], []
        self.show_layouts(shown, layout)  # the press brought it to the front
        self.moved.emit(layout, max(now, 1) - 1)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt API)
        index = self.bar.tabAt(self.bar.mapFromGlobal(event.globalPos()))
        layout = self._ids[index] if 0 <= index < len(self._ids) else None
        self.menu_wanted.emit(layout, event.globalPos())
        event.accept()

    def _choose(self, layout: int | None) -> None:
        if layout in self._ids:
            self.bar.setCurrentIndex(self._ids.index(layout))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        # The strip a step darker than the window, as the approved mockup. A
        # style sheet here would hand its tabs the application's font.
        dark = strip_role(self._theme) == "dark"
        role = QPalette.ColorRole.Dark if dark else QPalette.ColorRole.Midlight
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().color(role))
        painter.end()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.LanguageChange and self._names:
            self._names[0] = tr("Model")
            self.bar.setTabText(0, self._names[0])
            self.list_button.setAccessibleName(tr("List of layouts"))
            self.new_button.setAccessibleName(tr("New layout"))
        super().changeEvent(event)
