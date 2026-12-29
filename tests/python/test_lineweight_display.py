"""Lineweights in the application (ADR 0047 delivery 3): LWDISPLAY set by
the session, the LWDISPLAY command and the status bar's switch; LWDEFAULT
and the display scale from Options; the viewports drawing them."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot
from test_trim import Harness

from arqstudiocad.core import CadApplication
from arqstudiocad.events import LineweightDisplayChanged
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import (
    STORED,
    Options,
    OptionsDialog,
    changed_keys,
    saved_options,
)


def test_the_session_shows_lineweights_as_no_edit_and_says_so_once() -> None:
    h = Harness()
    assert h.document.lineweight_display is False, "off in a new drawing"
    h.session.set_lineweight_display(h.document, True)
    h.session.set_lineweight_display(h.document, True)
    assert h.document.lineweight_display is True
    said = [e for e in h.events if isinstance(e, LineweightDisplayChanged)]
    assert said == [LineweightDisplayChanged(h.document.id, True)], "once, as it changed"
    assert h.document.is_modified is False and h.document.undo_history == []


def test_the_lwdisplay_command_takes_0_or_1() -> None:
    h = Harness()
    h.run("LWDISPLAY", "1")
    assert h.document.lineweight_display is True
    h.run("LWDISPLAY")
    assert h.prompt().text == "Enter new value for LWDISPLAY <1>:", "the drawing's, by default"
    h.run("2")
    assert h.messages()[-1] == "LWDISPLAY is 0 (lineweights hidden) or 1 (shown)."
    assert h.runner.active is not None, "asked again"
    h.run("0")
    assert h.document.lineweight_display is False and h.runner.active is None
    assert h.document.undo_history == [], "no edit"


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_switch_shows_the_active_drawing_and_the_viewport_follows(
    window: MainWindow,
) -> None:
    window.session.new_document()
    document = window.session.active
    assert document is not None
    viewport = window.viewports[document.id]
    switch = window.lineweight_switch
    assert switch.action.isEnabled() and not switch.action.isChecked()
    assert viewport.view.lineweights is None
    switch.action.trigger()
    ratio = viewport.devicePixelRatioF()
    assert document.lineweight_display is True
    assert viewport.view.lineweights == (0.25, 1.0, ratio), "LWDEFAULT 0.25 mm, 100 %"
    # Typed, the command turns it off, and the switch shows it.
    window.runner.execute("LWDISPLAY")
    window.runner.execute("0")
    assert not switch.action.isChecked() and viewport.view.lineweights is None
    # Another drawing: the switch shows that one's.
    other = window.session.new_document()
    window.session.set_lineweight_display(other, True)
    assert switch.action.isChecked()
    window.session.activate(document)
    assert not switch.action.isChecked()


def test_a_drawing_saved_with_its_lineweights_shown_opens(
    window: MainWindow, tmp_path: Path
) -> None:
    application = CadApplication()
    drawing = application.create_document("thick")
    drawing.add_line((0.0, 0.0), (10.0, 0.0))
    drawing.lineweight_display = True
    for kind in ("dwg", "dxf"):
        path = tmp_path / f"thick.{kind}"
        application.save_document(drawing.id, path)
        document = window.session.open_document(path)
        viewport = window.viewports[document.id]
        assert viewport.view.lineweights == (0.25, 1.0, viewport.devicePixelRatioF())
        assert window.lineweight_switch.action.isChecked()


def test_options_set_lwdefault_and_the_display_scale(window: MainWindow) -> None:
    document = window.session.new_document()
    viewport = window.viewports[document.id]
    window.session.set_lineweight_display(document, True)
    ratio = viewport.devicePixelRatioF()
    values = Options(lineweight_default=0.5, lineweight_scale=200)
    assert changed_keys(Options(), values) == ("lineweight_default", "lineweight_scale")
    window.apply_options(values)
    assert viewport.view.lineweights == (0.5, 2.0, ratio)
    settings = window._settings
    assert settings is not None
    again = saved_options(settings)
    assert (again.lineweight_default, again.lineweight_scale) == (0.5, 200), "kept"
    window.apply_options(Options())


def test_saved_lineweight_settings_are_checked(tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    settings.setValue(STORED["lineweight_default"], "0.53")
    settings.setValue(STORED["lineweight_scale"], "150")
    values = saved_options(settings)
    assert (values.lineweight_default, values.lineweight_scale) == (0.53, 150)
    # Not one of AutoCAD's lineweights, or out of range: the default.
    for default, scale in [("0.27", "10"), ("thick", "500"), ("-1", "x")]:
        settings.setValue(STORED["lineweight_default"], default)
        settings.setValue(STORED["lineweight_scale"], scale)
        values = saved_options(settings)
        assert (values.lineweight_default, values.lineweight_scale) == (0.25, 100)


def test_the_dialog_edits_the_lineweight_settings(qtbot: QtBot) -> None:
    applied: list[Options] = []
    d = OptionsDialog(Options(), applied.append, None)
    qtbot.addWidget(d)
    assert d.lineweight_default.currentData() == 0.25
    assert d.lineweight_scale.value() == 100
    d.lineweight_default.setCurrentIndex(d.lineweight_default.findData(1.0))
    d.lineweight_scale.setValue(50)
    assert (d.pending.lineweight_default, d.pending.lineweight_scale) == (1.0, 50)
    assert d.lineweight_default.currentText() == "1.00 mm"
