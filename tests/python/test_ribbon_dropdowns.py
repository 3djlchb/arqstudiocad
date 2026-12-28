"""The ribbon's drop-down buttons (maintainer, 2026-12-07): AutoCAD's
split buttons (Circle, Arc, Trim, Fillet, Insert), buttons that only open a
list (Array, Text) and the variants they start (CIRCLE 2P). The order of
the tabs is Interface Settings' (test_interface_settings)."""

import pytest
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui.interface_settings_dialog import default_order
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import IconList, RibbonGroupWidget
from arqstudiocad.workspaces import (
    BLOCK_EDITOR,
    HATCHING,
    LAYOUT_SHEET,
    TABLE_EDITOR,
    DropDown,
    RibbonGroup,
    builtin_workspaces,
    command_of,
    ordered_tabs,
)

CAD = next(d for d in builtin_workspaces() if d.name == "cad")
CONTEXTUAL = (BLOCK_EDITOR, TABLE_EDITOR, HATCHING, LAYOUT_SHEET)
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
    assert names == [*DEFAULT, *CONTEXTUAL], "the default, the contextual tabs last"
    names = [tab.name for tab in ordered_tabs(CAD, ("view", "home", "nonsense", "view"))]
    assert names == ["view", "home", "insert", "annotate", "3d", "manage", *CONTEXTUAL]
    names = [tab.name for tab in ordered_tabs(CAD, (BLOCK_EDITOR, "manage"))]
    assert names[0] == "manage" and tuple(names[-4:]) == CONTEXTUAL, "contextual tabs stay last"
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
    assert isinstance(menu, IconList)
    assert menu.items == [window.command_actions[item] for item in items]
    assert action.menu() is None, "the menu bar's item stays a command, not a submenu"


@pytest.mark.parametrize(
    ("group_name", "name", "title", "items"),
    [
        ("modify", "menu:array", "Array", ["ARRAYRECT", "ARRAYPOLAR", "ARRAYPATH"]),
    ],
)
def test_a_list_only_button_opens_its_list_under_its_title(
    window: MainWindow, group_name: str, name: str, title: str, items: list[str]
) -> None:
    shown = button(group(window, group_name), name)
    assert shown.defaultAction() is None
    assert shown.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    menu = shown.menu()
    assert isinstance(menu, IconList)
    assert menu.items == [window.command_actions[item] for item in items]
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


def test_the_manage_tab_comes_last(window: MainWindow) -> None:
    shown = ribbon(window)
    visible = [shown.tabs[i].name for i in range(shown.count()) if shown.isTabVisible(i)]
    assert visible == list(DEFAULT)
