"""The quick access toolbar and the menu bar toggle (ADR 0049 D3 to D5; the
ribbon brief §3, §8): a row of its own above the ribbon in the Ribbon layout,
New, Open, Save, Save As, Undo and Redo there instead of the ribbon's File
and History groups, and Hide/Show Menu Bar, the user's MENUBAR, which the
Classic layout ignores."""

import itertools
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, QSize, Qt
from PySide6.QtWidgets import QFrame, QMenuBar, QToolBar, QToolButton, QWidget
from pytestqt.qtbot import QtBot
from test_commands import harness
from test_workspaces import make_window, ribbon, switcher
from ui_fakes import QuietUi

from arqstudiocad.events import CommandMessage, MenuBarChanged
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui.main_window import MENU_BAR_SETTING, MainWindow
from arqstudiocad.ui.ribbon import RibbonPage
from arqstudiocad.workspaces import QUICK_ACCESS, RECENT_FILES_BUTTON, builtin_workspaces

COMMANDS = ["NEW", "OPEN", "SAVE", "SAVEAS", "UNDO", "REDO"]


def settings_at(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "q.ini"), QSettings.Format.IniFormat)


def top(widget: QWidget, window: MainWindow) -> int:
    return widget.mapTo(window, QPoint(0, 0)).y()


def bottom(widget: QWidget, window: MainWindow) -> int:
    return top(widget, window) + widget.height() - 1


def rows_are_right(window: MainWindow) -> None:
    """The quick access toolbar shows on a row of its own, the first at the
    top, then the menu bar unless hidden, then the ribbon (ADR 0049 D3, the
    brief §2): no arrangement of the toolbars moves them."""
    quick = window.quick_access
    bar = window.workspaces.ribbon_bar()
    assert bar is not None and quick.isVisible() and bar.isVisible()
    assert window.menuWidget() is window.top_rows, "out of the toolbars' arrangement"
    assert window.toolBarArea(quick) == Qt.ToolBarArea.NoToolBarArea
    assert top(quick, window) == 0, "the first row"
    last = bottom(quick, window)
    menu = window.menuBar()
    if menu.isVisible():
        assert top(menu, window) > last, "the menu bar under the quick access toolbar"
        last = bottom(menu, window)
    assert top(bar, window) > last, "the ribbon under both"
    for toolbar in window.findChildren(QToolBar):
        if toolbar is not quick and toolbar.isVisible():
            area = window.toolBarArea(toolbar)
            if area == Qt.ToolBarArea.TopToolBarArea:
                assert top(toolbar, window) > last, toolbar.objectName()


# The toolbar


def test_it_holds_the_menus_actions_icon_only(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    quick = window.quick_access
    assert QUICK_ACCESS == (
        "NEW",
        "OPEN",
        RECENT_FILES_BUTTON,
        "SAVE",
        "SAVEAS",
        None,
        "UNDO",
        "REDO",
    )
    actions = [a for a in quick.actions() if not a.isSeparator()]
    shown = [window.command_actions[name] for name in COMMANDS]
    assert actions[:2] + actions[3 : len(COMMANDS) + 1] == shown, "the menus' own, in order"
    assert actions[2] is window.recent_button, "Recent Files after Open (ADR 0065 D1)"
    separators = [i for i, a in enumerate(quick.actions()) if a.isSeparator()]
    assert separators == [5], "between Save As and Undo"
    assert quick.iconSize() == QSize(16, 16)
    assert not quick.isMovable() and not quick.isFloatable()
    for action in shown:
        button = quick.widgetForAction(action)
        assert isinstance(button, QToolButton), action.objectName()
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
        assert not button.icon().isNull(), action.objectName()
        # Qt's own tooltip: the command's text, without its "&" and "…".
        name = action.text().replace("&", "").removesuffix("…")
        assert button.toolTip() == name, "the command's text"
    customize = quick.customize_button
    title = "Customize Quick Access Toolbar"
    assert customize.toolTip() == customize.accessibleName() == title
    assert quick.customize_menu.actions()[0].text() == title
    assert not quick.customize_menu.actions()[0].isEnabled(), "a muted title"
    assert quick.customize_menu.actions()[1].isSeparator()
    assert quick.customize_menu.actions()[2] is quick.more_action
    assert quick.more_action.text() == "More Commands…" and quick.more_action.isVisible()
    assert quick.customize_menu.actions()[3] is quick.menu_bar_action
    assert quick.actions()[-1] is not None and quick.widgetForAction(quick.actions()[-1]) is (
        customize
    ), "the drop-down last"


def test_its_buttons_run_their_commands(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    button = window.quick_access.widgetForAction(window.command_actions["NEW"])
    assert isinstance(button, QToolButton)
    button.click()
    assert window.session.active is not None


def test_it_is_the_first_row_in_ribbon_only(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    window = make_window(qtbot, settings)
    window.runner.execute("NEW")  # the drawings' tab strip shows too
    rows_are_right(window)
    switcher(window).show(None, "classic")
    assert not window.quick_access.isVisible(), "Classic has its Standard toolbar"
    switcher(window).show(None, "ribbon")
    rows_are_right(window)
    switcher(window).reset()
    rows_are_right(window)
    switcher(window).save_state()
    # A restored arrangement keeps it first.
    again = make_window(qtbot, settings_at(tmp_path))
    rows_are_right(again)


def test_the_menu_bar_is_under_it_and_each_row_closed_by_a_line(qtbot: QtBot) -> None:
    """The approved mockup's rows: the quick access toolbar, a line, the
    menu bar, a line; a hidden menu bar takes its line with it."""
    window = make_window(qtbot)
    rows_are_right(window)
    menu = window.menuBar()
    assert menu.isVisible() and isinstance(menu, QMenuBar)
    assert menu.actions()[0].menu() is window._file_menu, "the window's own menus"
    lines = [
        w for w in window.top_rows.findChildren(QFrame) if w.frameShape() == QFrame.Shape.HLine
    ]
    assert len(lines) == 2
    assert all(line.isVisible() for line in lines)
    assert top(lines[0], window) == bottom(window.quick_access, window) + 1
    assert top(lines[1], window) == bottom(menu, window) + 1
    window.quick_access.menu_bar_action.trigger()
    assert not menu.isVisible()
    assert lines[0].isVisible() and not lines[1].isVisible()
    rows_are_right(window)
    switcher(window).show(None, "classic")
    assert menu.isVisible() and not window.quick_access.isVisible()
    assert not lines[0].isVisible() and lines[1].isVisible()
    qtbot.waitUntil(lambda: top(menu, window) == 0)  # Classic: the menu bar first


def test_the_rows_are_destroyed_before_the_actions_they_show(qtbot: QtBot) -> None:
    """A window destroys its children in the order they were made. The top
    rows, with the quick access toolbar and the menu bar, come before the
    commands' actions: an action destroyed first took itself out of a
    toolbar being torn down, and crashed (CI, 2026-12-21)."""
    window = make_window(qtbot)
    children = window.children()
    rows = children.index(window.top_rows)
    assert window.quick_access.parent() is window.top_rows
    assert window.menuBar().parent() is window.top_rows
    for action in window.command_actions.by_command.values():
        assert action.parent() is window
        assert children.index(action) > rows, action.objectName()


def test_a_window_being_built_is_not_laid_out_before_it_shows(qtbot: QtBot, tmp_path: Path) -> None:
    """Showing the rows lays the window out at once only when it shows: one
    still being built would fit its restored palettes to a size it does not
    keep (CI: a side kept at 380 px came back at 373)."""
    window = MainWindow(settings_at(tmp_path), ui=QuietUi())
    qtbot.addWidget(window)
    assert not window.isVisible()
    assert window.top_rows.width() != window.width(), "not laid out yet"
    window.show()
    qtbot.waitExposed(window)
    assert window.top_rows.width() == window.width()
    rows_are_right(window)


def test_an_arrangement_saved_with_it_among_the_toolbars_does_not_move_it(
    qtbot: QtBot, tmp_path: Path
) -> None:
    """Before 2026-12-21 the quick access toolbar was a toolbar of the
    window's, saved in its arrangement: restoring one leaves it on top."""
    window = make_window(qtbot)
    old = QToolBar(window)
    old.setObjectName("quick_access_toolbar")
    window.addToolBar(Qt.ToolBarArea.BottomToolBarArea, old)
    saved = window.saveState()
    window.removeToolBar(old)
    old.deleteLater()
    window.restoreState(saved)
    qtbot.wait(10)
    rows_are_right(window)


def test_the_ribbon_has_no_file_or_history_group() -> None:
    for discipline in builtin_workspaces():
        for tab in discipline.ribbon:
            for group in tab.groups:
                assert group.name not in ("file", "history"), group.name
                assert not set(COMMANDS) & group.items(), group.name


def test_close_and_the_quick_access_commands_stay_in_the_menus(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    in_menus = {
        action
        for menu in window.menuBar().findChildren(type(window._file_menu))
        for action in menu.actions()
    }
    for name in [*COMMANDS, "CLOSE"]:
        assert window.command_actions[name] in in_menus, name


def groups_touch(qtbot: QtBot, language: str) -> None:
    window = make_window(qtbot)
    window.resize(1366, 768)
    page = ribbon(window).currentWidget()
    assert isinstance(page, RibbonPage)
    qtbot.waitUntil(lambda: window.width() == 1366 and page.viewport().width() > 1300)
    shown = [g for g in ribbon(window).groups if g.isVisible()]
    assert len(shown) > 1, language
    for before, after in itertools.pairwise(shown):
        gap = after.geometry().left() - before.geometry().right() - 1
        assert 0 <= gap <= 2, (language, before.group.name, after.group.name, gap)


def test_a_tab_s_groups_touch_as_the_mockup_s(qtbot: QtBot) -> None:
    """2 px apart whatever the language, so the Home tab fits 1366 px with
    the application's fonts (brief §8, checked by hand: Spanish, the
    longest, needs 1347 of 1358 px on Linux). Its width depends on each
    system's fonts, so no test measures it: CI's fonts differ."""
    for language in ("en", "es"):
        assert set_language(language)
        try:
            groups_touch(qtbot, language)
        finally:
            set_language("en")


# The menu bar


def test_the_drop_down_hides_and_shows_the_menu_bar(qtbot: QtBot, tmp_path: Path) -> None:
    settings = settings_at(tmp_path)
    window = make_window(qtbot, settings)
    item = window.quick_access.menu_bar_action
    assert window.menuBar().isVisible() and item.text() == "Hide Menu Bar"
    tall = window.workspaces.ribbon_bar()
    assert tall is not None
    top = tall.geometry().top()
    item.trigger()
    assert not window.menuBar().isVisible() and item.text() == "Show Menu Bar"
    assert window.session.menu_bar is False
    qtbot.waitUntil(lambda: tall.geometry().top() < top)
    assert settings.value(MENU_BAR_SETTING) in (False, "false"), "the user's"
    rows_are_right(window)
    # Classic always shows it, and has no drop-down to show it again.
    switcher(window).show(None, "classic")
    assert window.menuBar().isVisible()
    switcher(window).show(None, "ribbon")
    assert not window.menuBar().isVisible()
    # Remembered between sessions.
    again = make_window(qtbot, settings_at(tmp_path))
    assert not again.menuBar().isVisible()
    assert again.quick_access.menu_bar_action.text() == "Show Menu Bar"
    again.quick_access.menu_bar_action.trigger()
    assert again.menuBar().isVisible() and again.session.menu_bar is True
    assert again.quick_access.menu_bar_action.text() == "Hide Menu Bar"


def test_shortcuts_work_with_the_menu_bar_hidden(qtbot: QtBot) -> None:
    """A shortcut acts only through a shown widget holding its action: the
    window holds every command's."""
    window = make_window(qtbot)
    window.quick_access.menu_bar_action.trigger()
    assert not window.menuBar().isVisible()
    for name, action in window.command_actions.by_command.items():
        if action.shortcut().isEmpty():
            continue
        holders = [w for w in action.associatedObjects() if isinstance(w, QWidget)]
        assert any(w.isVisible() for w in holders), name


def test_the_texts_follow_the_language(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    try:
        window.change_language("es")
        quick = window.quick_access
        assert quick.customize_button.toolTip() == tr("Customize Quick Access Toolbar")
        assert quick.customize_button.toolTip() == "Personalizar barra de acceso rápido"
        assert quick.menu_bar_action.text() == "Ocultar barra de menús"
        quick.menu_bar_action.trigger()
        assert quick.menu_bar_action.text() == "Mostrar barra de menús"
        assert quick.windowTitle() == "Barra de acceso rápido"
    finally:
        set_language("en")


def test_the_drop_down_s_drawing_follows_the_theme(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    seen = []
    for theme in ("light", "dark"):
        window.change_theme(theme)
        icon = window.quick_access.customize_button.icon()
        assert not icon.isNull(), theme
        seen.append(icon.pixmap(16, 16).toImage())
    assert seen[0] != seen[1], "each theme's colors"


# MENUBAR


def test_menubar_sets_the_menu_bar_as_autocad_s_variable() -> None:
    h = harness()
    assert h.session.menu_bar is True
    h.run("MENUBAR")
    assert h.prompts()[-1] == "Enter new value for MENUBAR <1>:"
    h.run("2")
    assert h.messages()[-1] == "MENUBAR is 0 (menu bar hidden) or 1 (shown)."
    h.run("0")
    assert h.session.menu_bar is False and h.runner.active is None
    assert h.of(MenuBarChanged) == [MenuBarChanged(False)]
    h.run("MENUBAR", "0")
    assert h.of(MenuBarChanged) == [MenuBarChanged(False)], "announced only on a change"
    h.run("MENUBAR", "")
    assert h.session.menu_bar is False, "Enter keeps it"
    h.run("MENUBAR", "1")
    assert h.session.menu_bar is True
    assert not [m for m in h.of(CommandMessage) if "Unknown" in m.text]


@pytest.mark.parametrize("value", ["0", "1"])
def test_menubar_moves_the_window_s_menu_bar(qtbot: QtBot, value: str) -> None:
    window = make_window(qtbot)
    window.runner.execute("MENUBAR")
    window.runner.execute(value)
    assert window.menuBar().isVisible() is (value == "1")
    shown = "Hide Menu Bar" if value == "1" else "Show Menu Bar"
    assert window.quick_access.menu_bar_action.text() == shown
