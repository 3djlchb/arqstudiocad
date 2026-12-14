"""Interface Settings (CUI, ADR 0055), its Ribbon Tabs page: the tabs'
order above, as RIBBONTABS gave it (ADR 0049 D6), and below the chosen
tab's buttons, each moved only within its own tab; both remembered per
workspace and shown at once."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_workspaces import make_window, ribbon

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import tr
from arqstudiocad.ui import interface_settings_dialog as dialog_module
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.interface_settings_dialog import (
    RIBBON_TABS_PAGE,
    Choices,
    InterfaceSettingsDialog,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import LargeButton
from arqstudiocad.ui.workspace_switcher import (
    read_arrangement,
    tab_arrangement_setting,
    tab_order_setting,
)
from arqstudiocad.workspaces import (
    BLOCK_EDITOR,
    RibbonGroup,
    RibbonTab,
    arranged_tab,
    builtin_workspaces,
    placed_buttons,
    tab_arrangement,
)

CAD = next(d for d in builtin_workspaces() if d.name == "cad")
DEFAULT = ("home", "insert", "annotate", "3d", "view", "manage")
HOME = next(tab for tab in CAD.ribbon if tab.name == "home")
VIEW = next(tab for tab in CAD.ribbon if tab.name == "view")


def group_of(tab: RibbonTab, name: str) -> RibbonGroup:
    return next(group for group in tab.groups if group.name == name)


# The data


def test_no_tab_has_a_button_twice() -> None:
    """A button's place within its tab is then well defined."""
    for tab in CAD.ribbon:
        names = [name for group in tab.groups for name in group.commands]
        assert len(names) == len(set(names)), tab.name


def test_an_arrangement_moves_buttons_within_the_tab_only() -> None:
    draw = group_of(HOME, "draw").commands
    modify = group_of(HOME, "modify").commands
    arrangement = (
        ("draw", (draw[1], draw[0], *draw[2:], "menu:array")),
        ("modify", tuple(n for n in modify if n != "menu:array")),
        ("palettes", ("BUDGET",)),  # another tab's group: ignored
        ("layers", ("PROPERTIES", "LAYER")),  # PROPERTIES is the View tab's
    )
    shown = arranged_tab(HOME, arrangement)
    moved = group_of(shown, "draw")
    assert moved.commands[:2] == (draw[1], draw[0])
    assert moved.commands[-1] == "menu:array"
    # The button keeps its drop-down list in its new group.
    assert moved.dropdown("menu:array") == group_of(HOME, "modify").dropdown("menu:array")
    assert group_of(shown, "modify").dropdown("menu:array") is None
    assert "PROPERTIES" not in group_of(shown, "layers").commands
    assert group_of(shown, "layers").commands == group_of(HOME, "layers").commands
    # Buttons left out come last in their own group, as the discipline's.
    assert [g.name for g in shown.groups] == [g.name for g in HOME.groups]


def test_a_moved_button_keeps_its_size_panel_title_and_width() -> None:
    arrangement = (("navigate", ("PAN", "ZOOM", "panel:views")), ("views", ()))
    shown = arranged_tab(VIEW, arrangement)
    navigate = group_of(shown, "navigate")
    assert "panel:views" in navigate.large and navigate.panel("panel:views") is not None
    assert "views" not in [g.name for g in shown.groups], "an emptied group is not shown"
    placed = dict(placed_buttons(VIEW, arrangement))
    assert placed["views"] == (), "the dialog still lists it, empty"
    home = arranged_tab(HOME, (("modify", ("control:current_layer",)),))
    assert group_of(home, "modify").control_width("control:current_layer") == (
        group_of(HOME, "layers").control_width("control:current_layer")
    )
    manage = next(tab for tab in CAD.ribbon if tab.name == "manage")
    interface = group_of(manage, "interface")
    assert interface.commands == ("CUI",) and interface.large == {"CUI"}
    title = interface.button_title("CUI")
    assert title is not None and title() == "Configuration"
    with pytest.raises(ValueError, match="not a command button"):
        RibbonGroup("g", lambda: "G", ("control:x",), titles=(("control:x", lambda: "X"),))


def test_the_discipline_s_arrangement_changes_nothing() -> None:
    for tab in CAD.ribbon:
        assert arranged_tab(tab, tab_arrangement(tab)) == tab
        assert arranged_tab(tab, ()) == tab


def test_an_arrangement_is_read_back_or_refused() -> None:
    assert read_arrangement('[["draw", ["LINE", "ARC"]], ["modify", []]]') == (
        ("draw", ("LINE", "ARC")),
        ("modify", ()),
    )
    for bad in (None, 3, "not json", "{}", '[["draw"]]', '[["draw", [1]]]', '[[2, ["LINE"]]]'):
        assert read_arrangement(bad) is None, bad


# The commands


def test_cui_and_ribbontabs_ask_the_ui_or_say_they_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("CUI")
    h.run("RIBBONTABS")
    assert ui.asked == ["interface settings", "interface settings ribbon_tabs"]
    assert h.of(CommandCancelled) == []
    h = harness()
    h.run("CUI")
    h.run("RIBBONTABS")
    assert h.of(CommandCancelled) == [
        CommandCancelled("CUI", "Interface Settings is not available here."),
        CommandCancelled("RIBBONTABS", "The ribbon's tab order is not available here."),
    ]


# The dialog


def make_dialog(
    qtbot: QtBot, window: MainWindow, order: tuple[str, ...] = (), **arranged: object
) -> InterfaceSettingsDialog:
    dialog = InterfaceSettingsDialog(
        CAD,
        order,
        arranged,  # type: ignore[arg-type]
        window.command_actions.by_command,
        RIBBON_TABS_PAGE,
    )
    qtbot.addWidget(dialog)
    return dialog


def test_the_dialog_orders_tabs_and_shows_the_chosen_one_s_buttons(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = make_dialog(qtbot, window, ("view", "home"))
    page = dialog.ribbon_tabs
    assert dialog.windowTitle() == "Interface Settings"
    assert dialog.pages.tabText(0) == "Ribbon Tabs"
    assert page.choices().order == ("view", "home", "insert", "annotate", "3d", "manage")
    assert page.current_tab == "view" and page.place_box.title() == "Buttons of the View tab"
    assert not page.up_button.isEnabled() and page.down_button.isEnabled()
    page.down_button.click()
    assert page.choices().order[:2] == ("home", "view")
    assert page.current_tab == "view", "the moved tab stays chosen"
    page.default_button.click()
    assert page.choices().order == DEFAULT
    assert page.current_tab == "home"
    # The tree lists the tab's groups and their buttons, with their names.
    tree = page.button_tree
    titles = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]  # type: ignore[union-attr]
    assert titles == [group.title() for group in HOME.groups]
    modify = tree.topLevelItem(1)
    assert modify is not None
    names = [modify.child(i).text(0) for i in range(modify.childCount())]  # type: ignore[union-attr]
    assert "Array" in names and "Move" in names
    assert page.preview_buttons() == [list(group.commands) for group in HOME.groups]


def test_buttons_move_within_their_group_and_to_its_neighbours(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = make_dialog(qtbot, window)
    page = dialog.ribbon_tabs
    draw = list(group_of(HOME, "draw").commands)
    assert not page.left_button.isEnabled(), "nothing chosen"
    page.choose_button(draw[0])
    assert page.current_button == draw[0]
    assert page.preview_chosen() == draw[0], "lit in the preview"
    assert not page.left_button.isEnabled() and not page.previous_button.isEnabled()
    page.right_button.click()
    placed = dict(page.choices().arrangements["home"])
    assert placed["draw"][:2] == (draw[1], draw[0])
    assert page.current_button == draw[0], "the moved button stays chosen"
    page.next_button.click()
    placed = dict(page.choices().arrangements["home"])
    assert draw[0] not in placed["draw"]
    assert placed["modify"][0] == draw[0], "first in the group after"
    page.previous_button.click()
    placed = dict(page.choices().arrangements["home"])
    assert placed["draw"][-1] == draw[0], "last in the group before"
    assert page.preview_buttons()[0][-1] == draw[0]
    # The last group's last button goes no further.
    page.choose_button(group_of(HOME, "properties").commands[-1])
    assert not page.right_button.isEnabled() and not page.next_button.isEnabled()
    # Another tab keeps its own buttons; this one's changes stay.
    page.tab_list.setCurrentRow(4)
    assert page.current_tab == "view"
    page.tab_list.setCurrentRow(0)
    assert dict(page.choices().arrangements["home"])["draw"][-1] == draw[0]
    page.reset_button.click()
    assert page.choices().arrangements["home"] == tab_arrangement(HOME)


def test_ok_gives_the_choices_and_cancel_none(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make_window(qtbot)
    monkeypatch.setattr(InterfaceSettingsDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    chosen = dialog_module.ask_interface_settings(
        None, CAD, ("3d",), {}, window.command_actions.by_command
    )
    assert chosen is not None and chosen.order[:2] == ("3d", "home")
    assert chosen.arrangements["home"] == tab_arrangement(HOME)
    assert BLOCK_EDITOR not in chosen.arrangements, "contextual tabs are not listed"
    monkeypatch.setattr(InterfaceSettingsDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert (
        dialog_module.ask_interface_settings(None, CAD, (), {}, window.command_actions.by_command)
        is None
    )


# The window


def test_configuration_and_tools_open_it(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def ask(*args: object) -> None:
        asked.append(str(args[-1]))

    monkeypatch.setattr(main_window_module, "ask_interface_settings", ask)
    window = MainWindow()
    qtbot.addWidget(window)
    shown = ribbon(window)
    manage = next(i for i in range(shown.count()) if shown.tabs[i].name == "manage")
    shown.setCurrentIndex(manage)
    button = shown.tab_groups("manage")[-1].buttons[0]
    assert isinstance(button, LargeButton) and button.name() == "Configuration"
    assert button.defaultAction() is window.command_actions["CUI"]
    cui = window.command_actions["CUI"]
    assert cui.text() == tr("&Interface Settings…")
    tools = window._tools_menu.actions()
    at = tools.index(cui)
    assert tools[at - 1] is window.command_actions["DSETTINGS"]
    assert tools[at + 1] is window.command_actions["OPTIONS"]
    button.click()
    window.runner.execute("RIBBONTABS")
    assert asked == [RIBBON_TABS_PAGE, RIBBON_TABS_PAGE]


def test_the_choices_are_shown_remembered_and_reset(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "t.ini")
    settings = QSettings(path, QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    order = ("manage", "view", "home", "insert", "annotate", "3d")
    draw = group_of(HOME, "draw").commands
    home = (("draw", (draw[1], draw[0], *draw[2:])),)
    arrangements = {tab.name: tab_arrangement(tab) for tab in CAD.ribbon if tab.context is None}
    arrangements["home"] = placed_buttons(HOME, home)
    choices = Choices(order, arrangements)
    monkeypatch.setattr(main_window_module, "ask_interface_settings", lambda *_: choices)
    ribbon(window).setCurrentIndex(1)  # Insert in front
    assert window.show_interface_settings()
    shown = ribbon(window)
    visible = tuple(shown.tabs[i].name for i in range(shown.count()) if shown.isTabVisible(i))
    assert visible == order
    assert shown.tabs[shown.currentIndex()].name == "insert", "the tab in front stays"
    buttons = shown.tab_groups("home")[0].buttons
    assert [b.defaultAction() for b in buttons[:2]] == [
        window.command_actions[draw[1]],
        window.command_actions[draw[0]],
    ]
    assert settings.value(tab_order_setting("cad")) == ",".join(order)
    assert (
        read_arrangement(settings.value(tab_arrangement_setting("cad", "home")))
        == (arrangements["home"])
    )
    assert settings.value(tab_arrangement_setting("cad", "view")) is None, "as the discipline's"
    # Opened again, the ribbon is the user's.
    again = make_window(qtbot, QSettings(path, QSettings.Format.IniFormat))
    assert ribbon(again).tabs[0].name == "manage"
    first = ribbon(again).tab_groups("home")[0].buttons[0]
    assert first.defaultAction() is again.command_actions[draw[1]]
    ribbon(again).set_context(BLOCK_EDITOR)
    assert ribbon(again).tabs[-1].name == BLOCK_EDITOR
    # The discipline's own choices leave no setting behind.
    default = Choices(
        DEFAULT, {tab.name: tab_arrangement(tab) for tab in CAD.ribbon if tab.context is None}
    )
    monkeypatch.setattr(main_window_module, "ask_interface_settings", lambda *_: default)
    assert window.show_interface_settings()
    assert settings.value(tab_order_setting("cad")) is None
    assert settings.value(tab_arrangement_setting("cad", "home")) is None
    assert ribbon(window).tabs[0].name == "home"
    first = ribbon(window).tab_groups("home")[0].buttons[0]
    assert first.defaultAction() is window.command_actions[draw[0]]
    # Cancel changes nothing.
    monkeypatch.setattr(main_window_module, "ask_interface_settings", lambda *_: None)
    assert window.show_interface_settings()
    assert ribbon(window).tabs[0].name == "home"


def test_each_workspace_keeps_its_own(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    switcher = window.workspaces
    switcher.set_tab_arrangement("cad", "home", (("draw", ("ARC",)),))
    assert switcher.tab_arrangement("cad", "home") == (("draw", ("ARC",)),)
    assert switcher.tab_arrangement("bim", "home") is None
    assert (
        ribbon(window).tab_groups("home")[0].buttons[0].defaultAction()
        is (window.command_actions["ARC"])
    )
