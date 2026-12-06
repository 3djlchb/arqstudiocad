"""Transparency in the application (ADR 0048 delivery 3): TRANSPARENCYDISPLAY
set by the session, the user's and kept with the settings; the
TRANSPARENCYDISPLAY command and the status bar's switch; every viewport
following it."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot
from test_trim import Harness

from arqstudiocad.events import TransparencyDisplayChanged
from arqstudiocad.ui.main_window import TRANSPARENCY_SETTING, MainWindow


def test_the_session_shows_transparency_at_first_and_says_a_change_once() -> None:
    h = Harness()
    assert h.session.transparency_display is True, "on at first, as AutoCAD's"
    h.session.set_transparency_display(False)
    h.session.set_transparency_display(False)
    said = [e for e in h.events if isinstance(e, TransparencyDisplayChanged)]
    assert said == [TransparencyDisplayChanged(False)], "once, as it changed"
    assert h.session.transparency_display is False
    assert h.document.is_modified is False and h.document.undo_history == [], "no edit"


def test_the_transparencydisplay_command_takes_0_or_1() -> None:
    h = Harness()
    h.run("TRANSPARENCYDISPLAY", "0")
    assert h.session.transparency_display is False
    h.run("TRANSPARENCYDISPLAY")
    assert h.prompt().text == "Enter new value for TRANSPARENCYDISPLAY <0>:", "the setting's"
    h.run("2")
    assert h.messages()[-1] == "TRANSPARENCYDISPLAY is 0 (transparency hidden) or 1 (shown)."
    assert h.runner.active is not None, "asked again"
    h.run("1")
    assert h.session.transparency_display is True and h.runner.active is None
    assert h.document.undo_history == [], "no edit"


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def window_with(qtbot: QtBot, settings: QSettings) -> MainWindow:
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_switch_shows_the_setting_and_every_viewport_follows(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = window_with(qtbot, settings)
    first = window.session.new_document()
    second = window.session.new_document()
    viewports = [window.viewports[first.id], window.viewports[second.id]]
    switch = window.transparency_switch
    assert switch.action.isChecked(), "on at first"
    assert all(v.view.transparency for v in viewports)
    switch.action.trigger()
    assert window.session.transparency_display is False
    assert not any(v.view.transparency for v in viewports), "every drawing's"
    # Typed, the command turns it on again, and the switch shows it.
    window.runner.execute("TRANSPARENCYDISPLAY")
    window.runner.execute("1")
    assert switch.action.isChecked() and all(v.view.transparency for v in viewports)
    # A drawing opened while it is off is drawn opaque from the start.
    window.session.set_transparency_display(False)
    third = window.session.new_document()
    assert window.viewports[third.id].view.transparency is False


def test_the_setting_is_kept_for_the_next_session(qtbot: QtBot, settings: QSettings) -> None:
    window = window_with(qtbot, settings)
    window.transparency_switch.action.trigger()
    assert window.session.transparency_display is False
    settings.sync()
    again = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert again.session.transparency_display is False
    assert not again.transparency_switch.action.isChecked()
    document = again.session.new_document()
    assert again.viewports[document.id].view.transparency is False
    # A value this version does not know: on, as at first.
    settings.setValue(TRANSPARENCY_SETTING, "maybe")
    settings.sync()
    third = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert third.session.transparency_display is True
