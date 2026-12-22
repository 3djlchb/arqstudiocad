"""The command window and the command menus (ADR 0013, D5.1 and D5.4)."""

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.commands import CommandContext, CommandRunner
from arqstudiocad.commands.builtin import builtin_registry
from arqstudiocad.events import EventBus
from arqstudiocad.product import APP_NAME
from arqstudiocad.session import Session
from arqstudiocad.ui.command_window import INPUT_CHARACTERS, CommandWindow
from arqstudiocad.ui.event_bridge import QtEventBridge
from arqstudiocad.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    return w


def type_line(
    qtbot: QtBot, window: CommandWindow, text: str, key: Qt.Key = Qt.Key.Key_Return
) -> None:
    QTest.keyClicks(window.input, text)
    QTest.keyClick(window.input, key)


def history(window: CommandWindow) -> list[str]:
    return window.history.toPlainText().splitlines()


def test_typing_a_command(qtbot: QtBot, window: MainWindow) -> None:
    cw = window.command_window
    assert cw.prompt.text() == "Command:"
    type_line(qtbot, cw, "new")
    assert len(window.session.documents) == 1
    assert history(cw) == ["Command: new", "New drawing: Drawing1"]
    assert window.windowTitle() == f"Drawing1 — {APP_NAME}"
    assert cw.input.text() == ""


def test_space_is_enter_and_up_recalls(qtbot: QtBot, window: MainWindow) -> None:
    cw = window.command_window
    type_line(qtbot, cw, "new", Qt.Key.Key_Space)
    assert len(window.session.documents) == 1
    QTest.keyClick(cw.input, Qt.Key.Key_Up)
    assert cw.input.text() == "new"
    QTest.keyClick(cw.input, Qt.Key.Key_Return)
    assert len(window.session.documents) == 2
    QTest.keyClick(cw.input, Qt.Key.Key_Return)  # empty: repeats NEW
    assert len(window.session.documents) == 3


def test_prompts_and_esc(qtbot: QtBot, window: MainWindow) -> None:
    cw = window.command_window
    type_line(qtbot, cw, "new")
    type_line(qtbot, cw, "z")
    assert cw.prompt.text() == "Zoom [Extents(E)/In(I)/Out(O)] <E>:"
    assert cw.input.completer() is None, "answers are not completed as commands"
    QTest.keyClick(cw.input, Qt.Key.Key_Escape)
    assert cw.prompt.text() == "Command:"
    assert history(cw)[-2:] == ["Command: z", "*Cancel*"]
    assert cw.input.completer() is not None
    type_line(qtbot, cw, "z")
    type_line(qtbot, cw, "")  # the default, Extents
    assert window.runner.active is None
    assert history(cw)[-1] == "Zoom [Extents(E)/In(I)/Out(O)] <E>:"


def test_space_is_a_character_while_typing_text(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without an interface, SAVEAS asks for the file name on the line. Work
    # in a temporary folder: if Space ever sent the line, "my" would be saved.
    monkeypatch.chdir(tmp_path)
    bus = EventBus()
    bridge = QtEventBridge(bus)
    session = Session(bus)
    runner = CommandRunner(builtin_registry(), CommandContext(session, None))
    cw = CommandWindow(runner, bridge)
    qtbot.addWidget(cw)
    type_line(qtbot, cw, "new")
    type_line(qtbot, cw, "saveas")
    assert cw.prompt.text() == "Save as <Drawing1.dxf>:"
    QTest.keyClicks(cw.input, "my plan")
    assert cw.input.text() == "my plan", "the space stayed in the name"
    QTest.keyClick(cw.input, Qt.Key.Key_Escape)
    assert runner.active is None


def test_menu_actions_start_commands(qtbot: QtBot, window: MainWindow) -> None:
    window.command_actions["NEW"].trigger()
    document = window.session.active
    assert document is not None
    _, changes = document.add_line((0, 0), (1, 1))
    window.session.report(document, changes)
    assert window.windowTitle() == f"Drawing1* — {APP_NAME}", "starred while modified"
    window.command_actions["UNDO"].trigger()
    assert document.get_entities() == []
    assert history(window.command_window)[-1] == "Undone: LINE"
    assert window.windowTitle() == f"Drawing1 — {APP_NAME}"
    window.command_actions["CLOSE"].trigger()
    assert window.session.documents == [] and window.windowTitle() == APP_NAME


def test_a_menu_action_cancels_the_running_command(qtbot: QtBot, window: MainWindow) -> None:
    cw = window.command_window
    type_line(qtbot, cw, "new")
    type_line(qtbot, cw, "zoom")
    assert window.runner.active == "ZOOM"
    window.command_actions["NEW"].trigger()
    assert window.runner.active is None
    assert "*Cancel*" in history(cw) and len(window.session.documents) == 2


LONG = "Select objects [" + "/".join(f"Option{i}(O{i})" for i in range(60)) + "] <E>:"


def test_a_long_prompt_never_widens_the_window(qtbot: QtBot, window: MainWindow) -> None:
    window.resize(1000, 800)
    window.show()
    qtbot.waitExposed(window)
    line = window.command_window
    before, least = window.size(), window.minimumSizeHint().width()
    line.prompt.setText(LONG)
    qtbot.wait(20)
    assert window.size() == before and window.minimumSizeHint().width() == least
    room = INPUT_CHARACTERS * line.input.fontMetrics().averageCharWidth()
    assert line.input.width() >= room, "still room to type"
    assert line.prompt.text() == LONG, "whole for the history"
    assert line.prompt.toolTip() == LONG.replace("<", "&lt;").replace(">", "&gt;")


def test_a_prompt_that_fits_is_shown_whole(qtbot: QtBot, window: MainWindow) -> None:
    window.resize(1000, 800)
    window.show()
    qtbot.waitExposed(window)
    line = window.command_window
    line.prompt.setText(LONG)
    qtbot.wait(20)
    line.prompt.setText("Zoom <E>:")
    qtbot.wait(20)
    assert line.prompt.width() == line.prompt.sizeHint().width()
    assert line.prompt.toolTip() == ""
    # Longer, it is given the room it needs: not cut, so nothing to tell.
    line.prompt.setText("Specify next point [Close(C)/Undo(U)]:")
    qtbot.wait(20)
    assert line.prompt.width() == line.prompt.sizeHint().width()
    assert line.prompt.toolTip() == ""


def test_a_cut_prompt_ends_in_an_ellipsis_in_the_chosen_color(
    qtbot: QtBot, window: MainWindow
) -> None:
    window.resize(1000, 800)
    window.show()
    qtbot.waitExposed(window)
    line = window.command_window
    line.set_text_color("#ff0000")

    def inked(text: str) -> set[int]:
        """The columns with red ink, the prompt showing ``text``."""
        line.prompt.setText(text)
        qtbot.wait(20)
        image = line.prompt.grab().toImage()
        red = QColor("#ff0000").hue()
        found = set()
        for x in range(image.width()):
            for y in range(image.height()):
                color = image.pixelColor(x, y)
                if color.hue() == red and color.saturation() > 200 and color.value() > 200:
                    found.add(x)
        return found

    cut = inked(LONG)
    assert cut and max(cut) > line.prompt.width() - 30, "to its end"
    label, metrics = line.prompt, line.prompt.fontMetrics()
    shown = metrics.elidedText(LONG, Qt.TextElideMode.ElideRight, label.width())
    assert shown.endswith("…")
    whole = label.grab().toImage()
    label.setMinimumWidth(label.width())
    label.setText(shown)
    qtbot.wait(20)
    assert label.grab().toImage() == whole, "as the cut text itself is painted"
