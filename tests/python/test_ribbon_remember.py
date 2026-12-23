"""Split buttons that remember (ADR 0061 D1): the Text button of Home and
Annotate shows the item last picked from its list, both share it, running
a command elsewhere changes nothing, and it is kept between sessions."""

from pathlib import Path

import pytest
import shiboken6
from PySide6.QtCore import SIGNAL, QPoint, QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot
from test_workspaces import make_window, ribbon

from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.ribbon import IconList, LargeButton, RibbonGroupWidget, RibbonMemory
from arqstudiocad.ui.workspace_switcher import read_remembered, ribbon_memory_setting
from arqstudiocad.workspaces import TEXT_DROPDOWN, DropDown, RibbonGroup

TEXT_GROUPS = ("home_text", "text")


def text_buttons(window: MainWindow) -> list[QToolButton]:
    """Home's and Annotate's Text buttons."""
    found = [g for g in ribbon(window).groups if g.group.name in TEXT_GROUPS]
    assert sorted(g.group.name for g in found) == sorted(TEXT_GROUPS)
    return [g.buttons[g.group.commands.index("MTEXT")] for g in found]


def pick(qtbot: QtBot, button: QToolButton, item: str, window: MainWindow) -> None:
    """Picks ``item`` from ``button``'s open list, with the keyboard."""
    menu = button.menu()
    assert isinstance(menu, IconList)
    menu.popup(button.mapToGlobal(QPoint(0, button.height())))
    qtbot.waitUntil(menu.isVisible)
    for _ in range(menu.items.index(window.command_actions[item]) + 1):
        QTest.keyClick(menu.focusWidget() or menu, Qt.Key.Key_Down)
    QTest.keyClick(menu.focusWidget(), Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: not menu.isVisible())
    qtbot.wait(10)


def shown(button: QToolButton) -> str:
    action = button.defaultAction()
    assert action is not None
    return action.objectName()


def test_a_button_that_remembers_lists_itself() -> None:
    with pytest.raises(ValueError, match="lists itself"):
        DropDown("MTEXT", ("TEXT",), remember=True)
    assert TEXT_DROPDOWN.memory_key == "MTEXT,TEXT"


def test_home_and_annotate_show_one_large_split_text_button(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    for button in text_buttons(window):
        assert isinstance(button, LargeButton)
        assert button.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
        menu = button.menu()
        assert isinstance(menu, IconList)
        assert menu.items == [window.command_actions[c] for c in ("MTEXT", "TEXT")]
        assert button.defaultAction() is window.command_actions["MTEXT"], "Multiline first"
        assert button.name() == window.command_actions["MTEXT"].iconText()


def test_a_pick_shows_on_both_buttons_and_runs(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    home, annotate = text_buttons(window)
    ran: list[bool] = []
    window.command_actions["TEXT"].triggered.connect(lambda: ran.append(True))
    pick(qtbot, home, "TEXT", window)
    assert ran, "the pick runs it"
    assert shown(home) == shown(annotate) == window.command_actions["TEXT"].objectName()
    assert isinstance(home, LargeButton)
    assert home.name() == window.command_actions["TEXT"].iconText(), "its name follows"
    pick(qtbot, annotate, "MTEXT", window)
    assert shown(home) == shown(annotate) == window.command_actions["MTEXT"].objectName()


def test_running_it_elsewhere_changes_nothing(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    window.command_actions["TEXT"].trigger()  # the command line, the menu bar
    for button in text_buttons(window):
        assert button.defaultAction() is window.command_actions["MTEXT"]


def test_it_is_kept_between_sessions(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    pick(qtbot, text_buttons(window)[0], "TEXT", window)
    assert read_remembered(settings.value(ribbon_memory_setting("cad"))) == {"MTEXT,TEXT": "TEXT"}
    again = make_window(qtbot, settings)
    for button in text_buttons(again):
        assert button.defaultAction() is again.command_actions["TEXT"]


def test_what_cannot_be_read_back_is_forgotten() -> None:
    assert read_remembered(None) == read_remembered("not json") == read_remembered("[1]") == {}
    assert read_remembered('{"MTEXT,TEXT": "TEXT", "x": 3}') == {"MTEXT,TEXT": "TEXT"}


def test_an_item_no_longer_listed_shows_the_button_s_own(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "t.ini"), QSettings.Format.IniFormat)
    settings.setValue(ribbon_memory_setting("cad"), '{"MTEXT,TEXT": "LINE"}')
    window = make_window(qtbot, settings)
    for button in text_buttons(window):
        assert button.defaultAction() is window.command_actions["MTEXT"]


def test_the_memory_tells_its_buttons_and_stores_once_per_change() -> None:
    stored: list[dict[str, str]] = []
    memory = RibbonMemory({"a": "X"}, stored.append)
    heard: list[tuple[str, str]] = []
    memory.changed.connect(lambda key, item: heard.append((key, item)))
    memory.set("a", "X")
    memory.set("a", "Y")
    assert memory.get("a") == "Y" and heard == [("a", "Y")] and stored == [{"a": "Y"}]


def test_dragged_out_it_hands_over_what_it_shows(qtbot: QtBot) -> None:
    actions = {name: QAction(name) for name in ("MTEXT", "TEXT")}
    handed: list[str] = []

    def dragged(_button: QToolButton, command: str) -> bool:
        handed.append(command)
        return True

    group = RibbonGroup(
        "text", lambda: "Text", ("MTEXT",), large=frozenset({"MTEXT"}), dropdowns=(TEXT_DROPDOWN,)
    )
    memory = RibbonMemory({TEXT_DROPDOWN.memory_key: "TEXT"})
    widget = RibbonGroupWidget(group, actions, dragged=dragged, memory=memory)
    qtbot.addWidget(widget)
    widget.show()
    (button,) = widget.buttons
    QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    QTest.mouseMove(button, QPoint(40, 5))
    memory.set(TEXT_DROPDOWN.memory_key, "MTEXT")
    QTest.mousePress(button, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    QTest.mouseMove(button, QPoint(40, 5))
    assert handed == ["TEXT", "MTEXT"]


def _group_remembering(memory: RibbonMemory) -> tuple[RibbonGroupWidget, QToolButton]:
    actions = {name: QAction(name) for name in ("MTEXT", "TEXT")}
    group = RibbonGroup(
        "text", lambda: "Text", ("MTEXT",), large=frozenset({"MTEXT"}), dropdowns=(TEXT_DROPDOWN,)
    )
    widget = RibbonGroupWidget(group, actions, memory=memory)
    (button,) = widget.buttons
    return widget, button


def test_the_memory_gone_first_leaves_its_buttons_quiet(qtbot: QtBot) -> None:
    # As the application closes: Qt may delete the memory before the
    # buttons; a button deleted after it has nothing to let go of.
    memory = RibbonMemory()
    widget, _ = _group_remembering(memory)
    shiboken6.delete(memory)
    shiboken6.delete(widget)  # pytest-qt fails the test on an error raised here


def test_a_button_gone_stops_hearing_the_memory(qtbot: QtBot) -> None:
    # A rebuilt tab (Interface Settings) drops its buttons; the memory
    # outlives them and no longer tells them.
    memory = RibbonMemory({TEXT_DROPDOWN.memory_key: "TEXT"})
    widget, _ = _group_remembering(memory)
    shiboken6.delete(widget)
    assert memory.receivers(SIGNAL("changed(QString,QString)")) == 0
    memory.set(TEXT_DROPDOWN.memory_key, "MTEXT")
