"""Interface Settings' Toolbars page (ADR 0055 D5), as AutoCAD's TOOLBAR in
the CUI: the quick access toolbar and the Classic toolbars get the buttons
the user chooses, from the commands listed by ribbon tab and group; kept
per workspace, shown at once; no toolbar is created."""

from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QSettings
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QDialog, QToolBar
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_workspaces import BIM, make_window, toolbars, with_bim

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import tr
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.interface_settings_dialog import (
    TOOLBARS_PAGE,
    Choices,
    InterfaceSettingsDialog,
    ToolbarsPage,
    ask_interface_settings,
)
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.workspace_switcher import read_toolbar, toolbar_setting
from arqstudiocad.workspaces import (
    QUICK_ACCESS,
    QUICK_ACCESS_TOOLBAR,
    DropDown,
    RibbonGroup,
    builtin_workspaces,
    default_toolbars,
    group_commands,
    kept_items,
)

CAD = next(d for d in builtin_workspaces() if d.name == "cad")


def shown(bar: QToolBar) -> list[str | None]:
    """A toolbar's buttons as it shows them: each command, None a
    separator, the quick access toolbar's drop-down left out."""
    names: list[str | None] = []
    for action in bar.actions():
        if action.isSeparator():
            names.append(None)
        elif action.objectName().startswith("action_"):
            names.append(action.objectName().removeprefix("action_").upper().replace("_", " "))
    return names


def classic(window: MainWindow, name: str) -> QToolBar:
    return next(t for t in toolbars(window) if t.objectName() == f"toolbar_cad_{name}")


# The data


def test_the_toolbars_that_come_and_what_is_kept_of_one() -> None:
    bars = default_toolbars(CAD)
    assert list(bars) == [QUICK_ACCESS_TOOLBAR, "standard", "draw", "modify", "layers"]
    assert bars[QUICK_ACCESS_TOOLBAR] == QUICK_ACCESS
    assert list(default_toolbars(BIM)) == [QUICK_ACCESS_TOOLBAR], "no Classic toolbars"
    known = {"LINE", "ARC"}
    assert kept_items(["LINE", None, "ARC", "LINE", "GONE", 3, None], known) == (
        "LINE",
        None,
        "ARC",
        None,
    ), "a separator, a known command once"
    assert read_toolbar('["LINE", null]', known) == ("LINE", None)
    for damaged in (None, "", "{", '{"a": 1}', "3"):
        assert read_toolbar(damaged, known) is None, damaged


def test_a_group_offers_its_commands_and_drop_downs_in_order() -> None:
    group = RibbonGroup(
        "g",
        lambda: "G",
        ("LINE", "menu:arrays", "control:x", "CIRCLE"),
        dropdowns=(
            DropDown("menu:arrays", ("ARRAYRECT", "ARRAYPOLAR"), lambda: "Array"),
            DropDown("CIRCLE", ("CIRCLE", "CIRCLE 2P")),
        ),
    )
    assert group_commands(group) == ("LINE", "ARRAYRECT", "ARRAYPOLAR", "CIRCLE", "CIRCLE 2P")
    panels = [g for tab in CAD.ribbon for g in tab.groups if g.panels]
    assert panels, "a group with a panel to look at"
    for g in panels:
        assert not any(n.startswith(("panel:", "control:", "menu:")) for n in group_commands(g))


def test_toolbar_asks_the_ui_or_says_it_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("TOOLBAR")
    h.run("TO")
    assert ui.asked == ["interface settings toolbars"] * 2
    h = harness()
    h.run("TOOLBAR")
    assert h.of(CommandCancelled) == [
        CommandCancelled("TOOLBAR", "Interface Settings is not available here.")
    ]


# The page


def make_dialog(qtbot: QtBot, window: MainWindow) -> InterfaceSettingsDialog:
    dialog = InterfaceSettingsDialog(
        CAD,
        (),
        {},
        window.command_actions.by_command,
        TOOLBARS_PAGE,
        None,
        None,
        default_toolbars(CAD),
    )
    qtbot.addWidget(dialog)
    assert dialog.toolbars is not None
    assert dialog.pages.currentWidget() is dialog.toolbars, "opened at its page"
    assert dialog.pages.tabText(dialog.pages.currentIndex()) == tr("Toolbars")
    return dialog


def test_the_page_lists_commands_by_tab_and_group(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = make_dialog(qtbot, window)
    page = dialog.toolbars
    assert page is not None
    assert [page.tab_box.itemData(i) for i in range(page.tab_box.count())] == [
        tab.name for tab in CAD.ribbon if tab.context is None
    ], "the ribbon's tabs, not the contextual ones"
    groups = dict(page.shown_commands())
    assert groups["Draw"][:2] == ["LINE", "PLINE"]
    assert "CIRCLE 2P" in groups["Draw"], "a drop-down's items too"
    actions = window.command_actions.by_command
    assert all(name in actions for names in groups.values() for name in names)
    page.choose_tab("view")
    assert dict(page.shown_commands()) != groups
    assert [page.bar_box.itemData(i) for i in range(page.bar_box.count())] == list(
        default_toolbars(CAD)
    )
    assert page.bar_box.currentText() == tr("Quick Access Toolbar"), "first"
    assert "More Commands" in page.note.text()
    page.choose_bar("draw")
    assert page.note.text() == "In the Classic layout."
    assert page.preview_items() == list(default_toolbars(CAD)["draw"])


def test_the_page_adds_removes_moves_and_resets(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = make_dialog(qtbot, window)
    page = dialog.toolbars
    assert page is not None
    assert not page.reset_button.isEnabled(), "as it comes"
    page.choose_command("CIRCLE")
    page.add()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR] == (*QUICK_ACCESS, "CIRCLE"), "last"
    assert page.bar_list.currentRow() == len(QUICK_ACCESS), "the new one chosen"
    page.bar_list.setCurrentRow(0)
    page.choose_command("LINE")
    page.add()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR][:3] == ("NEW", "LINE", "OPEN"), "after the chosen"
    page.add_separator()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR][:4] == ("NEW", "LINE", None, "OPEN")
    page.choose_command("LINE")
    page.add()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR].count("LINE") == 1, "once"
    assert page.note.text() == "Line is already on this toolbar."
    assert "highlight" in page.note.styleSheet()
    assert page.bar_list.currentRow() == 1, "the one there chosen"
    page._move(-1)
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR][:2] == ("LINE", "NEW")
    assert not page.up_button.isEnabled(), "first"
    page.down_button.click()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR][:2] == ("NEW", "LINE")
    page.remove()
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR][:2] == ("NEW", None)
    assert page.preview_items() == list(page.toolbars()[QUICK_ACCESS_TOOLBAR])
    page.choose_bar("layers")
    page.choose_command("ARC")
    page.add()
    assert page.toolbars()["layers"] == ("LAYER", "MATCHPROP", "ARC")
    assert page.reset_button.isEnabled()
    page.reset()
    assert page.toolbars()["layers"] == default_toolbars(CAD)["layers"]
    assert page.toolbars()[QUICK_ACCESS_TOOLBAR] != QUICK_ACCESS, "the others kept"
    page.choose_bar(QUICK_ACCESS_TOOLBAR)
    page.reset()
    assert page.toolbars() == default_toolbars(CAD)


def test_without_toolbars_the_page_is_not_shown(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = InterfaceSettingsDialog(CAD, (), {}, window.command_actions.by_command, TOOLBARS_PAGE)
    qtbot.addWidget(dialog)
    assert dialog.toolbars is None and dialog.choices().toolbars is None


def test_ok_gives_the_toolbars_and_cancel_none(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    window = make_window(qtbot)
    actions = window.command_actions.by_command

    def accept(self: InterfaceSettingsDialog) -> QDialog.DialogCode:
        page = self.toolbars
        assert isinstance(page, ToolbarsPage)
        page.choose_command("ARC")
        page.add()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(InterfaceSettingsDialog, "exec", accept)
    bars = default_toolbars(CAD)
    chosen = ask_interface_settings(None, CAD, (), {}, actions, TOOLBARS_PAGE, None, bars)
    assert chosen is not None and chosen.toolbars is not None
    assert chosen.toolbars[QUICK_ACCESS_TOOLBAR] == (*QUICK_ACCESS, "ARC")
    monkeypatch.setattr(InterfaceSettingsDialog, "exec", lambda self: QDialog.DialogCode.Rejected)
    assert ask_interface_settings(None, CAD, (), {}, actions, TOOLBARS_PAGE, None, bars) is None


# The window


def test_more_commands_opens_the_page(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[object] = []
    monkeypatch.setattr(
        main_window_module, "ask_interface_settings", lambda *args: asked.append(args[5])
    )
    window = MainWindow()
    qtbot.addWidget(window)
    window.quick_access.more_action.trigger()
    window.runner.execute("TOOLBAR")
    assert asked == [TOOLBARS_PAGE, TOOLBARS_PAGE]


def test_the_window_shows_keeps_and_forgets_the_toolbars(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "settings.ini")
    window = make_window(qtbot, QSettings(path, QSettings.Format.IniFormat))
    assert shown(window.quick_access) == list(QUICK_ACCESS)
    given: list[object] = []
    mine = dict(default_toolbars(CAD))
    mine[QUICK_ACCESS_TOOLBAR] = ("SAVE", None, "LINE")
    mine["draw"] = ("CIRCLE", "LINE")

    def ask(*args: object) -> Choices:
        given.append(args[-1])
        return Choices((), {}, None, mine)

    monkeypatch.setattr(main_window_module, "ask_interface_settings", ask)
    window.show_interface_settings(TOOLBARS_PAGE)
    assert given == [default_toolbars(CAD)], "the toolbars as they are"
    assert shown(window.quick_access) == ["SAVE", None, "LINE"], "at once"
    assert shown(classic(window, "draw")) == ["CIRCLE", "LINE"]
    assert shown(classic(window, "modify")) == list(default_toolbars(CAD)["modify"])
    settings = QSettings(path, QSettings.Format.IniFormat)
    assert not settings.contains(toolbar_setting("cad", "modify")), "as it comes: no setting"
    again = make_window(qtbot, QSettings(path, QSettings.Format.IniFormat))
    assert shown(again.quick_access) == ["SAVE", None, "LINE"], "kept"
    assert shown(classic(again, "draw")) == ["CIRCLE", "LINE"]
    given.clear()
    again.show_interface_settings(TOOLBARS_PAGE)
    assert given == [mine], "the dialog starts from the user's"
    monkeypatch.setattr(main_window_module, "ask_interface_settings", lambda *_: None)
    again.show_interface_settings(TOOLBARS_PAGE)
    assert shown(again.quick_access) == ["SAVE", None, "LINE"], "Cancel changes nothing"
    monkeypatch.setattr(
        main_window_module,
        "ask_interface_settings",
        lambda *_: Choices((), {}, None, default_toolbars(CAD)),
    )
    again.show_interface_settings(TOOLBARS_PAGE)
    assert shown(again.quick_access) == list(QUICK_ACCESS)
    assert shown(classic(again, "draw")) == list(default_toolbars(CAD)["draw"])
    settings = QSettings(path, QSettings.Format.IniFormat)
    assert not settings.contains(toolbar_setting("cad", QUICK_ACCESS_TOOLBAR))
    assert not settings.contains(toolbar_setting("cad", "draw"))


def test_a_damaged_or_stale_setting(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue(toolbar_setting("cad", QUICK_ACCESS_TOOLBAR), "{oops")
    settings.setValue(toolbar_setting("cad", "draw"), '["LINE", "NO_SUCH", "LINE", null, "ARC"]')
    window = make_window(qtbot, settings)
    assert shown(window.quick_access) == list(QUICK_ACCESS)
    assert shown(classic(window, "draw")) == ["LINE", None, "ARC"]


def test_each_workspace_has_its_own_quick_access_toolbar(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings, with_bim())
    window.workspaces.set_toolbar_items("cad", QUICK_ACCESS_TOOLBAR, ("LINE",))
    assert shown(window.quick_access) == ["LINE"]
    window.workspaces.show("bim", None)
    assert shown(window.quick_access) == list(QUICK_ACCESS), "BIM's own"
    window.workspaces.show("cad", None)
    assert shown(window.quick_access) == ["LINE"]


def test_new_buttons_leave_no_old_separators_behind(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    quick = window.quick_access

    def separators() -> int:
        return sum(1 for a in quick.findChildren(QAction) if a.isSeparator())

    before = separators()
    for _ in range(3):
        quick.set_items(("SAVE", None, "LINE", None))
        quick.set_items(QUICK_ACCESS)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert separators() == before
