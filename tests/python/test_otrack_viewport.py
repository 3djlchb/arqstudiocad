"""Object snap tracking in the viewport (milestone 02.16): a point acquired
by resting on it, the paths it gives, the click that takes the tracked
point, F11, Drafting Settings and the user's settings."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings
from pytestqt.qtbot import QtBot
from test_point_input import from_origin, history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command
from arqstudiocad.core import CadUnits
from arqstudiocad.i18n import set_language
from arqstudiocad.tracking import AcquiredParallel, AcquiredPoint, LineExtension, Tracked
from arqstudiocad.ui.drafting_settings_dialog import DraftingSettingsDialog
from arqstudiocad.ui.main_window import OTRACK_SETTING, MainWindow
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.viewport import ACQUIRE_MS, Viewport, tracking_label


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    w.resize(900, 600)
    w.show()
    qtbot.waitExposed(w)
    return w


def ask(window: MainWindow) -> None:
    """A point prompt in the plan, from (0,0): it says the point it got."""
    window.runner.registry.register(Command("FROMORIGIN", from_origin))
    window.runner.execute("FROMORIGIN")


def rest(qtbot: QtBot, viewport: Viewport, world: tuple[float, float]) -> None:
    """The cursor moves to ``world`` and stays until acquiring would."""
    mouse(viewport, QEvent.Type.MouseMove, world)
    qtbot.wait(ACQUIRE_MS + 150)


def test_resting_on_a_snap_point_acquires_it(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0), a circle at (50,40)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    assert not viewport.acquired, "not before it rests there"
    rest(qtbot, viewport, (99.0, 1.0))
    (point,) = viewport.acquired
    assert isinstance(point, AcquiredPoint) and point.point == (100.0, 0.0)
    assert point.extension is None, "Extension is not a running snap"


def test_the_tracked_point_is_where_a_click_puts_it(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    rest(qtbot, viewport, (99.0, 1.0))  # the line's end, (100,0)
    mouse(viewport, QEvent.Type.MouseMove, (100.3, 25.0))  # above it
    tracked = viewport.tracked
    assert tracked is not None and viewport.target == (100.0, 25.0)
    assert tracking_label(tracked, CadUnits()) == "Endpoint: 25.0000 < 90°"
    dashed = [i for i in viewport.overlay().items if isinstance(i, Stroke) and i.dashed]
    assert dashed, "the alignment path is drawn dotted"
    mouse(viewport, QEvent.Type.MouseButtonPress, (100.3, 25.0))
    assert history(window)[-1] == "got 100,25"


def test_two_acquired_points_cross(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    rest(qtbot, viewport, (99.0, 1.0))  # (100,0)
    rest(qtbot, viewport, (60.5, 40.0))  # on the circle: its center, (50,40)
    assert len(viewport.acquired) == 2
    mouse(viewport, QEvent.Type.MouseMove, (100.4, 39.6))
    assert viewport.target == (100.0, 40.0)
    tracked = viewport.tracked
    assert (
        tracked is not None
        and tracking_label(tracked, CadUnits()) == "Endpoint: < 90°, Center: < 0°"
    )


def test_resting_again_lets_it_go_and_the_command_end_clears_all(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    window.runner.execute("LINE")
    rest(qtbot, viewport, (99.0, 1.0))
    rest(qtbot, viewport, (60.5, 40.0))
    mouse(viewport, QEvent.Type.MouseMove, (70.0, 70.0))  # away
    rest(qtbot, viewport, (99.0, 1.0))  # back on (100,0): let go
    assert [a.point for a in viewport.acquired if isinstance(a, AcquiredPoint)] == [(50.0, 40.0)]
    window.runner.cancel()
    assert viewport.acquired == ()


def test_extension_is_acquired_at_a_lines_end(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_snaps({"END", "EXT"})
    ask(window)
    rest(qtbot, viewport, (99.0, 0.5))
    (point,) = viewport.acquired
    assert isinstance(point, AcquiredPoint)
    assert point.extension == LineExtension((0.0, 0.0), (100.0, 0.0))
    window.drafting_bar.otrack_action.trigger()  # F11: off, Extension still on
    mouse(viewport, QEvent.Type.MouseMove, (130.0, 0.6))
    assert viewport.target == (130.0, 0.0)
    tracked = viewport.tracked
    assert tracked is not None and tracking_label(tracked, CadUnits()) == "Extension: 30.0000 < 0°"


def test_parallel_is_acquired_on_a_line_once_there_is_a_last_point(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_snaps({"END", "PAR"})
    window.drafting_bar.otrack_action.trigger()  # F11: off, to see Parallel alone
    window.runner.execute("LINE")
    window.runner.execute("20,60")
    rest(qtbot, viewport, (30.0, 0.3))  # on the line, no snap point there
    (line,) = viewport.acquired
    assert isinstance(line, AcquiredParallel)
    mouse(viewport, QEvent.Type.MouseMove, (45.0, 60.5))
    assert viewport.target == pytest.approx((45.0, 60.0))
    tracked = viewport.tracked
    assert tracked is not None and tracking_label(tracked, CadUnits()) == "Parallel: 25.0000 < 0°"


def test_a_snap_point_wins_over_tracking(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    rest(qtbot, viewport, (60.5, 40.0))  # the circle: its center, (50,40)
    mouse(viewport, QEvent.Type.MouseMove, (50.3, 0.4))  # the line's midpoint, below it
    assert viewport.snap is not None and viewport.snap.kind == "MID"
    assert viewport.tracked is None


# The switch


def test_f11_switches_tracking_and_drafting_settings_shows_it(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    drafting = window.session.drafting
    assert drafting.otrack and window.drafting_bar.otrack_action.isChecked()
    assert window.drafting_bar.otrack_action.shortcut().toString() == "F11"
    window.drafting_bar.otrack_action.trigger()
    assert not drafting.otrack
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    assert not dialog.otrack_box.isChecked()
    dialog.otrack_box.setChecked(True)
    dialog.accept()
    assert drafting.otrack and window.drafting_bar.otrack_action.isChecked()


def test_tracking_off_acquires_nothing(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.drafting_bar.otrack_action.trigger()
    ask(window)
    rest(qtbot, viewport, (99.0, 1.0))
    assert viewport.acquired == ()


def test_f11_is_kept_for_the_next_session(qtbot: QtBot, tmp_path: Path) -> None:
    def settings() -> QSettings:
        return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    first = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(first)
    first.drafting_bar.otrack_action.trigger()
    assert settings().value(OTRACK_SETTING) in (False, "false")
    second = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(second)
    assert not second.session.drafting.otrack


def test_the_tooltip_in_spanish() -> None:
    tracked = Tracked((0.0, 0.0), (), (("EXT", 12.5, 30.0),))
    try:
        set_language("es")
        assert tracking_label(tracked, CadUnits()) == "Extensión: 12.5000 < 30°"
    finally:
        set_language("en")
