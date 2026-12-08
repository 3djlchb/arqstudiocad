"""The quick access toolbar (ADR 0049 D3): a row of its own under the
operating system's title bar, in the Ribbon layout only. Its buttons are the
menus' own actions, icon only at 16 px: New, Open, Save, Save As, Undo and
Redo. Last, the Customize Quick Access Toolbar drop-down, whose muted title
heads one item, Hide Menu Bar or Show Menu Bar (D5)."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.paths import icons_dir
from arqstudiocad.ui.command_icons import SMALL_ICON
from arqstudiocad.ui.theme import Theme

#: The toolbar's commands in order; None is a separator.
QUICK_ACCESS = ("NEW", "OPEN", "SAVE", "SAVEAS", None, "UNDO", "REDO")


class QuickAccessToolbar(QToolBar):
    """The quick access toolbar of the window ``parent``; ``toggle_menu_bar``
    runs when its drop-down's item is chosen."""

    def __init__(
        self,
        actions: Mapping[str, QAction],
        toggle_menu_bar: Callable[[], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("quick_access_toolbar")
        self.setMovable(False)
        self.setFloatable(False)
        self.toggleViewAction().setVisible(False)
        self.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        for name in QUICK_ACCESS:
            if name is None:
                self.addSeparator()
            else:
                self.addAction(actions[name])
        #: The drop-down's muted title, and its one item.
        self.customize_menu = QMenu(self)
        self.customize_menu.setObjectName("quick_access_menu")
        self.title_action = self.customize_menu.addAction("")
        self.title_action.setEnabled(False)
        self.customize_menu.addSeparator()
        self.menu_bar_action = self.customize_menu.addAction("")
        self.menu_bar_action.setObjectName("action_toggle_menu_bar")
        self.menu_bar_action.triggered.connect(lambda _checked=False: toggle_menu_bar())
        # The menu opens under the button, which shows the mockup's bar over
        # a chevron rather than Qt's menu arrow beside an icon.
        self.customize_button = QToolButton(self)
        self.customize_button.setObjectName("quick_access_customize")
        self.customize_button.setAutoRaise(True)
        self.customize_button.clicked.connect(self._open_menu)
        self.addWidget(self.customize_button)
        self._menu_bar_shown = True
        self.retranslate()

    def _open_menu(self) -> None:
        button = self.customize_button
        self.customize_menu.exec(button.mapToGlobal(QPoint(0, button.height())))

    def show_menu_bar_state(self, shown: bool) -> None:
        """The item reads Hide Menu Bar while the menu bar shows, Show Menu
        Bar while it is hidden."""
        self._menu_bar_shown = shown
        self.retranslate()

    def set_theme(self, theme: Theme) -> None:
        theme_directory = "dark-themes" if theme == "dark" else "clear-themes"
        path = icons_dir() / "icons_actions" / theme_directory / "customize-quick-access.svg"
        self.customize_button.setIcon(QIcon(str(path)))

    def retranslate(self) -> None:
        title = tr("Customize Quick Access Toolbar")
        self.setWindowTitle(tr("Quick Access Toolbar"))
        self.title_action.setText(title)
        self.customize_button.setToolTip(title)
        self.customize_button.setAccessibleName(title)
        self.menu_bar_action.setText(
            tr("Hide Menu Bar") if self._menu_bar_shown else tr("Show Menu Bar")
        )
