"""The ribbon's drop-down buttons and the user's order of its tabs
(maintainer, 2026-12-07): AutoCAD's split buttons (Circle, Arc, Trim,
Fillet, Insert), buttons that only open a list (Array, Text, the Manage
tab's Configuration), the variants they start (CIRCLE 2P), and RIBBONTABS,
which orders the tabs and remembers the order."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog, QToolButton
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_workspaces import make_window, ribbon

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import RibbonGroupWidget
from arqstudiocad.ui.ribbon_tab_order_dialog import RibbonTabOrderDialog, default_order
from arqstudiocad.ui.workspace_switcher import tab_order_setting
from arqstudiocad.workspaces import (
    BLOCK_EDITOR,
    DropDown,
    RibbonGroup,
    builtin_workspaces,
    command_of,
    ordered_tabs,
)

CAD = next(d for d in builtin_workspaces() if d.name == "cad")
DEFAULT = ("home", "insert", "annotate", "3d", "view", "manage")

# The data


def test_a_drop_down_needs_items_and_a_list_only_button_a_title() -> None:
    with pytest.raises(ValueError, match="no items"):
        DropDown("CIRCLE", ())
    with pytest.raises(ValueError, match="needs a title"):
        DropDown("menu:array", ("ARRAYRECT",))
    DropDown("menu:array", ("ARRAYRECT",), title=lambda: "Array")


def test_a_group_s_drop_downs_belong_to_its_buttons() -> None:
    with pytest.raises(ValueError, match="is not a button"):
        RibbonGroup("g", lambda: "G", ("LINE",), dropdowns=(DropDown("CIRCLE", ("CIRCLE",)),))
    with pytest.raises(ValueError, match="has no drop-down"):
        RibbonGroup("g", lambda: "G", ("menu:array",))
    group = RibbonGroup(
        "g",
        lambda: "G",
        ("CIRCLE", "menu:array"),
        dropdowns=(
            DropDown("CIRCLE", ("CIRCLE", "CIRCLE 2P")),
            DropDown("menu:array", ("ARRAYRECT", "ARRAYPOLAR"), title=lambda: "Array"),
        ),
    )
    assert group.items() == {"CIRCLE", "CIRCLE 2P", "ARRAYRECT", "ARRAYPOLAR"}
    assert command_of("CIRCLE 2P") == "CIRCLE" and command_of("LINE") == "LINE"


def test_the_tabs_follow_the_order_given_then_the_rest() -> None:
    names = [tab.name for tab in ordered_tabs(CAD)]
    assert names == [*DEFAULT, BLOCK_EDITOR], "the default, the contextual tab last"
    names = [tab.name for tab in ordered_tabs(CAD, ("view", "home", "nonsense", "view"))]
    assert names == ["view", "home", "insert", "annotate", "3d", "manage", BLOCK_EDITOR]
    names = [tab.name for tab in ordered_tabs(CAD, (BLOCK_EDITOR, "manage"))]
    assert names[0] == "manage" and names[-1] == BLOCK_EDITOR, "contextual tabs stay last"
    assert default_order(CAD) == DEFAULT


# The buttons


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    return make_window(qtbot)


def group(window: MainWindow, name: str) -> RibbonGroupWidget:
    (found,) = [g for g in ribbon(window).groups if g.group.name == name]
    return found


def button(found: RibbonGroupWidget, name: str) -> QToolButton:
    return found.buttons[found.group.commands.index(name)]


@pytest.mark.parametrize(
    ("group_name", "name", "items"),
    [
        ("draw", "CIRCLE", ["CIRCLE", "CIRCLE 2P", "CIRCLE 3P"]),
        ("draw", "ARC", ["ARC", "ARC C"]),
        ("modify", "TRIM", ["TRIM", "EXTEND"]),
        ("modify", "FILLET", ["FILLET", "CHAMFER"]),
        ("home_block", "INSERT", ["INSERT", "BLOCKSPALETTE"]),
    ],
)
def test_a_split_button_runs_its_command_and_lists_the_others(
    window: MainWindow, group_name: str, name: str, items: list[str]
) -> None:
    shown = button(group(window, group_name), name)
    action = window.command_actions[name]
    assert shown.defaultAction() is action
    assert shown.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    menu = shown.menu()
    assert menu is not None
    assert menu.actions() == [window.command_actions[item] for item in items]
    assert action.menu() is None, "the menu bar's item stays a command, not a submenu"


@pytest.mark.parametrize(
    ("group_name", "name", "title", "items"),
    [
        ("modify", "menu:array", "Array", ["ARRAYRECT", "ARRAYPOLAR", "ARRAYPATH"]),
        ("home_text", "menu:text", "Text", ["MTEXT", "TEXT"]),
        ("interface", "menu:settings", "Configuration", ["RIBBONTABS"]),
    ],
)
def test_a_list_only_button_opens_its_list_under_its_title(
    window: MainWindow, group_name: str, name: str, title: str, items: list[str]
) -> None:
    shown = button(group(window, group_name), name)
    assert shown.defaultAction() is None
    assert shown.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    menu = shown.menu()
    assert menu is not None
    assert menu.actions() == [window.command_actions[item] for item in items]
    assert shown.text() == shown.toolTip() == shown.accessibleName() == title
    first = window.command_actions[items[0]]
    assert shown.icon().cacheKey() == first.icon().cacheKey(), "its first item's icon"
    window.change_theme("dark" if window.theme == "light" else "light")
    assert shown.icon().cacheKey() == first.icon().cacheKey(), "and it follows the theme"
    assert set_language("es")
    try:
        window.retranslate()
        assert shown.text() == tr(title) != title
    finally:
        set_language("en")
        window.retranslate()


@pytest.mark.parametrize(
    ("variant", "prompt"),
    [
        ("CIRCLE 2P", "Specify first end point of circle's diameter"),
        ("CIRCLE 3P", "Specify first point on circle"),
        ("ARC C", "Specify center point of arc"),
    ],
)
def test_a_variant_starts_its_command_with_its_option(
    window: MainWindow, variant: str, prompt: str
) -> None:
    window.runner.execute("NEW")
    window.command_actions[variant].trigger()
    assert window.runner.active == command_of(variant)
    shown = window.runner.prompt
    assert shown is not None and shown.message == prompt
    window.runner.cancel()


def test_the_manage_tab_comes_last_with_the_tab_order(window: MainWindow) -> None:
    shown = ribbon(window)
    visible = [shown.tabs[i].name for i in range(shown.count()) if shown.isTabVisible(i)]
    assert visible == list(DEFAULT)
    assert window.command_actions["RIBBONTABS"].text() == tr("Ribbon &Tab Order…")


# The order of the tabs


def test_ribbontabs_asks_the_ui_or_says_it_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("RIBBONTABS")
    assert ui.asked == ["ribbon tab order"] and h.of(CommandCancelled) == []
    h = harness()
    h.run("RIBBONTABS")
    assert h.of(CommandCancelled)[-1] == CommandCancelled(
        "RIBBONTABS", "The ribbon's tab order is not available here."
    )


def test_the_dialog_moves_tabs_and_puts_back_the_default(qtbot: QtBot) -> None:
    dialog = RibbonTabOrderDialog(CAD, ("view", "home"))
    qtbot.addWidget(dialog)
    assert dialog.names() == ("view", "home", "insert", "annotate", "3d", "manage")
    assert not dialog.up_button.isEnabled() and dialog.down_button.isEnabled()
    dialog.down_button.click()
    assert dialog.names()[:2] == ("home", "view")
    assert dialog.tab_list.currentRow() == 1, "the moved tab stays chosen"
    dialog.tab_list.setCurrentRow(5)
    assert dialog.up_button.isEnabled() and not dialog.down_button.isEnabled()
    dialog.up_button.click()
    assert dialog.names()[-2:] == ("manage", "3d")
    dialog.default_button.click()
    assert dialog.names() == DEFAULT


def test_the_order_chosen_is_shown_remembered_and_reset(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    chosen = ("manage", "view", "home", "insert", "annotate", "3d")
    monkeypatch.setattr(main_window_module, "ask_ribbon_tab_order", lambda *_: chosen)
    ribbon(window).setCurrentIndex(1)  # Insert in front
    assert window.show_ribbon_tab_order()
    shown = ribbon(window)
    assert tuple(shown.tabs[i].name for i in range(shown.count()) if shown.isTabVisible(i)) == (
        chosen
    )
    assert shown.tabText(0) == "Manage"
    assert shown.tabs[shown.currentIndex()].name == "insert", "the tab in front stays"
    assert settings.value(tab_order_setting("cad")) == ",".join(chosen)
    # Opened again, the ribbon has the user's order.
    again = make_window(qtbot, QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat))
    assert ribbon(again).tabs[0].name == "manage"
    # The block editor's tab still comes in its context, after the others.
    ribbon(again).set_context(BLOCK_EDITOR)
    assert ribbon(again).tabs[-1].name == BLOCK_EDITOR
    assert ribbon(again).isTabVisible(len(chosen))
    # The default order chosen leaves no setting behind.
    monkeypatch.setattr(main_window_module, "ask_ribbon_tab_order", lambda *_: DEFAULT)
    assert window.show_ribbon_tab_order()
    assert settings.value(tab_order_setting("cad")) is None
    assert ribbon(window).tabs[0].name == "home"
    # Cancel changes nothing.
    monkeypatch.setattr(main_window_module, "ask_ribbon_tab_order", lambda *_: None)
    assert window.show_ribbon_tab_order()
    assert ribbon(window).tabs[0].name == "home"


def test_ok_gives_the_order_and_cancel_none(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    from arqstudiocad.ui import ribbon_tab_order_dialog as module

    monkeypatch.setattr(RibbonTabOrderDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    assert module.ask_ribbon_tab_order(None, CAD, ("3d",))[:2] == ("3d", "home")  # type: ignore[index]
    monkeypatch.setattr(RibbonTabOrderDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert module.ask_ribbon_tab_order(None, CAD, ()) is None


def test_the_window_s_own_ui_opens_it(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[tuple[str, ...]] = []

    def ask(_parent: object, _discipline: object, order: tuple[str, ...]) -> None:
        asked.append(order)

    monkeypatch.setattr(main_window_module, "ask_ribbon_tab_order", ask)
    window = MainWindow()
    qtbot.addWidget(window)
    window.runner.execute("RIBBONTABS")
    assert asked == [()], "the default order, nothing saved"
