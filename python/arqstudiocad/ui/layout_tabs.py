"""The strip at the foot of a drawing (ADR 0072 D2): Model and the drawing's
layouts, one of them in front. A button at the left lists them all, for when
they do not fit.

The strip only says what was chosen: the session brings it to the front, and
:meth:`LayoutTabs.show_layouts` shows what the drawing then says.
"""

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QPalette
from PySide6.QtWidgets import QHBoxLayout, QMenu, QTabBar, QToolButton, QWidget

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


class LayoutTabs(QWidget):
    """Model and the layouts, by name; ``None`` stands for Model."""

    #: A tab was chosen: its layout, or ``None`` for Model.
    chosen = Signal(object)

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
        self.bar = QTabBar()
        self.bar.setObjectName("layout_tab_bar")
        self.bar.setDrawBase(False)
        self.bar.setExpanding(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideNone)
        self.bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.bar.currentChanged.connect(self._bar_changed)
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.list_button)
        row.addWidget(self.bar, 1)
        #: What each tab brings to the front.
        self._ids: list[int | None] = []
        self._names: list[str] = []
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
        menu.aboutToHide.connect(menu.deleteLater)
        self.menu = menu
        size = menu.sizeHint()
        popup(menu, self.list_button.mapToGlobal(QPoint(0, -size.height())))

    def _bar_changed(self, index: int) -> None:
        if 0 <= index < len(self._ids):
            self.chosen.emit(self._ids[index])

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
        super().changeEvent(event)
