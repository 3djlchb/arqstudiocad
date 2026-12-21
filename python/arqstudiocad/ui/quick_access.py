"""The quick access toolbar (ADR 0049 D3): a row of its own under the
operating system's title bar, in the Ribbon layout only. Its buttons are the
menus' own actions, icon only at 16 px: New, Open, Save, Save As, Undo and
Redo, or those the user chose in Interface Settings (ADR 0055 D5). Last,
the Customize Quick Access Toolbar drop-down, whose muted title heads its
items: More Commands…, which opens Interface Settings at its Toolbars page,
and Hide Menu Bar or Show Menu Bar (D5)."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QPoint, QSize
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QToolBar, QToolButton, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.paths import icons_dir
from arqstudiocad.ui.command_icons import SMALL_ICON
from arqstudiocad.ui.theme import Theme
from arqstudiocad.workspaces import QUICK_ACCESS, ToolbarItems


class QuickAccessToolbar(QToolBar):
    """The quick access toolbar of the window ``parent``; ``toggle_menu_bar``
    runs when its drop-down's menu bar item is chosen, ``more_commands`` when
    More Commands… is."""

    def __init__(
        self,
        actions: Mapping[str, QAction],
        toggle_menu_bar: Callable[[], None],
        parent: QWidget | None = None,
        more_commands: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        # Not the name it had while it was one of the window's toolbars
        # (until 2026-12-21): restoring an arrangement saved then would take
        # it out of the window's top rows.
        self.setObjectName("quick_access_row")
        self.setMovable(False)
        self.setFloatable(False)
        self.toggleViewAction().setVisible(False)
        self.setIconSize(QSize(SMALL_ICON, SMALL_ICON))
        self._actions = actions
        #: The buttons and separators shown before the drop-down.
        self._shown: list[QAction] = []
        self.items: ToolbarItems = ()
        #: The drop-down's muted title, and its items.
        self.customize_menu = QMenu(self)
        self.customize_menu.setObjectName("quick_access_menu")
        self.title_action = self.customize_menu.addAction("")
        self.title_action.setEnabled(False)
        self.customize_menu.addSeparator()
        self.more_action = self.customize_menu.addAction("")
        self.more_action.setObjectName("action_quick_access_more")
        self.more_action.setVisible(more_commands is not None)
        if more_commands is not None:
            self.more_action.triggered.connect(lambda _checked=False: more_commands())
        self.menu_bar_action = self.customize_menu.addAction("")
        self.menu_bar_action.setObjectName("action_toggle_menu_bar")
        self.menu_bar_action.triggered.connect(lambda _checked=False: toggle_menu_bar())
        # The menu opens under the button, which shows the mockup's bar over
        # a chevron rather than Qt's menu arrow beside an icon.
        self.customize_button = QToolButton(self)
        self.customize_button.setObjectName("quick_access_customize")
        self.customize_button.setAutoRaise(True)
        self.customize_button.clicked.connect(self._open_menu)
        self._customize = self.addWidget(self.customize_button)
        self.set_items(QUICK_ACCESS)
        self._menu_bar_shown = True
        self.retranslate()

    def set_items(self, items: ToolbarItems) -> None:
        """Shows ``items`` before the drop-down: the commands' own actions,
        None a separator; a command without an action is left out."""
        for action in self._shown:
            self.removeAction(action)
            if action.isSeparator():
                action.deleteLater()
        self._shown = []
        for name in items:
            if name is None:
                self._shown.append(self.insertSeparator(self._customize))
            elif name in self._actions:
                self.insertAction(self._customize, self._actions[name])
                self._shown.append(self._actions[name])
        self.items = tuple(items)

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
        self.more_action.setText(tr("More Commands…"))
        self.customize_button.setToolTip(title)
        self.customize_button.setAccessibleName(title)
        self.menu_bar_action.setText(
            tr("Hide Menu Bar") if self._menu_bar_shown else tr("Show Menu Bar")
        )
