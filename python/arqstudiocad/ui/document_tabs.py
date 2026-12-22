"""The open drawings: a tab bar across the whole window and their views.

As in AutoCAD, the drawings' tabs run the full width of the window, under
the ribbon or the toolbars, and the panels start below them. So the tab bar
is not part of the central widget: the window puts :attr:`DocumentTabs.bar`
in a strip of its own above the dock areas, and this stack shows the view of
the chosen tab. Tabs and views keep the same order when tabs are dragged.

The look is the approved start page board's (ADR 0063 D6): compact tabs on
a darker strip, the current one on the window's color with an orange mark
over it, the only accent besides the application's icon.
"""

from PySide6.QtCore import Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QStackedWidget, QTabBar, QWidget

from arqstudiocad.ui.command_icons import start_icon_file
from arqstudiocad.ui.interface_font import follow, line_height
from arqstudiocad.ui.theme import THEMES, Theme

#: The mark over the current tab, the house orange.
MARK = "#FF8A1F"


def strip_role(theme: Theme) -> str:
    """The strip's color: a step darker than the window in both themes."""
    return "dark" if theme == "dark" else "midlight"


def strip_style(theme: Theme) -> str:
    """The style sheet of the toolbar the tabs are in."""
    return (
        "QToolBar#document_tabs { border: none; border-bottom: 1px solid palette(mid);"
        f" background: palette({strip_role(theme)}); padding: 2px 4px 0 4px; spacing: 0; }}"
    )


#: A tab's height without its border, with the system's font.
TAB_HEIGHT = 21


def tabs_style(theme: Theme, height: int = TAB_HEIGHT) -> str:
    close = start_icon_file("close-tab", theme).as_posix()
    return f"""
QTabBar {{ background: transparent; }}
QTabBar::tab {{
    background: transparent; color: palette(window-text);
    border: 1px solid transparent; border-top: 2px solid transparent; border-bottom: none;
    height: {height}px; padding: 0 6px 0 10px; margin: 0 1px 0 0;
}}
QTabBar::tab:hover:!selected {{ background: palette(button); }}
QTabBar::tab:selected {{
    background: palette(window);
    border-left: 1px solid palette(mid); border-right: 1px solid palette(mid);
    border-top: 2px solid {MARK};
}}
QTabBar::close-button {{ image: url("{close}"); width: 14px; height: 14px; }}
QTabBar::close-button:hover {{ background: palette(mid); border-radius: 2px; }}
"""


class DocumentTabs(QStackedWidget):
    """The views of the open drawings, chosen by :attr:`bar`."""

    tabCloseRequested = Signal(int)  # noqa: N815 (as QTabWidget's)
    #: A tab was chosen on the bar, before its view shows (its index).
    changing = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.bar = QTabBar()
        self.bar.setObjectName("document_tab_bar")
        self.bar.setDocumentMode(True)
        self.bar.setDrawBase(False)
        self.bar.setTabsClosable(True)
        self.bar.setMovable(True)
        self.bar.setExpanding(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.currentChanged.connect(self._bar_changed)
        self.bar.tabMoved.connect(self._on_tab_moved)
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.currentChanged.connect(self.bar.setCurrentIndex)
        self._theme: Theme = THEMES[0]
        follow(self, DocumentTabs._style)

    def set_theme(self, theme: Theme) -> None:
        """The tabs in ``theme``'s colors."""
        self._theme = theme
        self._style()

    def _style(self) -> None:
        # The font it will have: its own comes with its style.
        metrics = QFontMetrics(QApplication.font(self.bar))
        self.bar.setStyleSheet(tabs_style(self._theme, line_height(metrics, TAB_HEIGHT)))

    def addTab(self, widget: QWidget, text: str) -> int:  # noqa: N802 (as QTabWidget's)
        self.addWidget(widget)
        return self.bar.addTab(text)

    def insertTab(self, index: int, widget: QWidget, text: str) -> int:  # noqa: N802 (as QTabWidget's)
        """A tab at ``index``: the view goes to the same place in the stack."""
        self.blockSignals(True)
        try:
            self.insertWidget(index, widget)
        finally:
            self.blockSignals(False)
        return self.bar.insertTab(index, text)

    def removeTab(self, index: int) -> None:  # noqa: N802 (as QTabWidget's)
        widget = self.widget(index)
        if widget is not None:
            self.bar.removeTab(index)
            self.removeWidget(widget)

    def tabText(self, index: int) -> str:  # noqa: N802 (as QTabWidget's)
        return self.bar.tabText(index)

    def setTabText(self, index: int, text: str) -> None:  # noqa: N802 (as QTabWidget's)
        self.bar.setTabText(index, text)

    def tabToolTip(self, index: int) -> str:  # noqa: N802 (as QTabWidget's)
        return self.bar.tabToolTip(index)

    def setTabToolTip(self, index: int, tip: str) -> None:  # noqa: N802 (as QTabWidget's)
        self.bar.setTabToolTip(index, tip)

    def _bar_changed(self, index: int) -> None:
        self.changing.emit(index)
        self.setCurrentIndex(index)

    def _on_tab_moved(self, origin: int, target: int) -> None:
        widget = self.widget(origin)
        if widget is None:
            return
        # Moving the shown view makes the stack show another for a moment:
        # it must not tell the bar, which picks the view itself.
        self.blockSignals(True)
        try:
            self.removeWidget(widget)
            self.insertWidget(target, widget)
        finally:
            self.blockSignals(False)
