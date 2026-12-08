"""Polar tracking (milestone 02.17, PR 1): the paths at the multiples of the
increment from the last point, the point they take, what a typed distance
follows, F10 and its exclusion with ORTHO, the status bar's angles and the
user's settings."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings
from pytestqt.qtbot import QtBot
from test_point_input import from_origin, history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command
from arqstudiocad.drafting import (
    DEFAULT_POLAR_INCREMENT,
    Drafting,
    polar_increment_from_text,
    polar_increment_text,
)
from arqstudiocad.events import EventBus
from arqstudiocad.i18n import set_language
from arqstudiocad.tracking import AcquiredPoint, LineExtension, LinePath, Tracked, Tracker
from arqstudiocad.ui.main_window import POLAR_INCREMENT_SETTING, POLAR_SETTING, MainWindow
from arqstudiocad.ui.viewport import tracking_label

QUARTER = math.pi / 2


def track(
    cursor: tuple[float, float],
    increment: float | None = QUARTER,
    base: tuple[float, float] | None = (0.0, 0.0),
    tracker: Tracker | None = None,
    aperture: float = 5.0,
) -> Tracked | None:
    return (tracker or Tracker()).track(
        cursor, aperture, otrack=True, ext=True, par=True, base=base, polar=increment
    )


# The tracker


def test_a_path_near_the_cursor_takes_the_point_onto_it() -> None:
    tracked = track((100.0, 3.0))
    assert tracked is not None
    assert tracked.point == (100.0, 0.0), "exact along the axis"
    assert tracked.paths == (LinePath("POLAR", (0.0, 0.0), (1.0, 0.0)),)
    assert tracked.labels == (("POLAR", 100.0, 0.0),)
    up = track((-2.0, 50.0), base=(3.0, 7.0))
    assert up is not None and up.point == (3.0, 50.0), "x kept exactly"
    assert up.labels == (("POLAR", 43.0, 90.0),)


def test_no_path_without_polar_a_last_point_or_room() -> None:
    assert track((100.0, 3.0), increment=None) is None, "polar tracking off"
    assert track((100.0, 3.0), base=None) is None, "no last point"
    assert track((100.0, 9.0)) is None, "farther than the aperture"
    assert track((4.0, 1.0)) is None, "within the aperture of the last point"
    assert track((60.0, 60.0)) is None, "45° is no multiple of 90°"


def test_the_paths_go_at_the_multiples_of_the_increment() -> None:
    eighth = math.radians(45.0)
    tracked = track((70.0, 72.0), eighth)
    assert tracked is not None and tracked.labels[0][2] == 45.0
    assert tracked.point == pytest.approx((71.0, 71.0))
    behind = track((-70.0, -72.0), eighth)
    assert behind is not None and behind.labels[0][2] == 225.0
    fine = track((100.0, 41.5), math.radians(22.5))
    assert fine is not None and fine.labels[0][2] == 22.5, "not 22.499999999999996"


def test_past_the_last_multiple_comes_nought_not_another() -> None:
    """With 7°, 357° is the last multiple: just below 360° the path is 0°
    or 357°, never 353° (-7°)."""
    seven = math.radians(7.0)
    near_nought = track((100.0, -1.0), seven)
    assert near_nought is not None and near_nought.labels[0][2] == 0.0
    near_last = track((100.0, -5.0), seven)
    assert near_last is not None and near_last.labels[0][2] == 357.0


def test_a_polar_path_crosses_an_acquired_points() -> None:
    tracker = Tracker()
    tracker.toggle(AcquiredPoint("END", (50.0, 80.0)))
    tracked = track((51.0, 2.0), tracker=tracker)
    assert tracked is not None and tracked.point == (50.0, 0.0)
    assert {path.kind for path in tracked.paths if isinstance(path, LinePath)} == {"END", "POLAR"}
    assert tracked.labels == (("END", None, 270.0), ("POLAR", None, 0.0))


def test_an_acquired_points_path_along_the_polar_one_is_named_instead() -> None:
    tracker = Tracker()
    tracker.toggle(AcquiredPoint("END", (100.0, 0.0), LineExtension((0.0, 0.0), (100.0, 0.0))))
    tracked = track((130.0, 1.0), tracker=tracker)
    assert tracked is not None and tracked.labels == (("END", 30.0, 0.0),), "OTRACK's path"
    alone = tracker.track(
        (130.0, 1.0), 5.0, otrack=False, ext=True, par=False, base=(0.0, 0.0), polar=QUARTER
    )
    assert alone is not None and alone.labels == (("EXT", 30.0, 0.0),)


def test_the_tooltip_names_polar_in_spanish() -> None:
    tracked = track((100.0, 3.0))
    assert tracked is not None and tracking_label(tracked) == "Polar: 100 < 0°"
    try:
        set_language("es")
        assert tracking_label(tracked) == "Polar: 100 < 0°"
    finally:
        set_language("en")


# The drafting settings


def test_polar_and_ortho_turn_each_other_off() -> None:
    d = Drafting(EventBus())
    assert d.polar and not d.ortho, "polar tracking on at first, as AutoCAD's"
    assert d.polar_increment == DEFAULT_POLAR_INCREMENT == QUARTER
    d.set_ortho(True)
    assert d.ortho and not d.polar
    d.set_polar(True)
    assert d.polar and not d.ortho
    d.set_polar(False)
    assert not d.polar and not d.ortho, "off leaves ORTHO off"


@pytest.mark.parametrize("bad", [0.0, -1.0, math.tau, math.inf, math.nan])
def test_an_increment_out_of_range_is_refused(bad: float) -> None:
    d = Drafting(EventBus())
    with pytest.raises(ValueError, match="polar increment"):
        d.set_polar_increment(bad)
    assert d.polar_increment == QUARTER, "unchanged"


def test_the_increment_is_kept_in_degrees() -> None:
    assert polar_increment_text(math.radians(22.5)) == "22.5"
    assert polar_increment_from_text("22.5") == math.radians(22.5)
    for unreadable in (None, 30, "", "ninety", "0", "-15", "360", "nan", "inf"):
        assert polar_increment_from_text(unreadable) is None, unreadable


# The viewport and the status bar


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


def test_the_click_takes_the_polar_point(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0), a circle at (50,40)
    window.session.drafting.set_osnap(False)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (0.4, 70.0))
    assert viewport.target == (0.0, 70.0)
    tracked = viewport.tracked
    assert tracked is not None and tracking_label(tracked) == "Polar: 70 < 90°"
    mouse(viewport, QEvent.Type.MouseButtonPress, (0.4, 70.0))
    assert history(window)[-1] == "got 0,70"


def test_f10_turns_it_off_and_the_cursor_is_free(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_osnap(False)
    ask(window)
    window.drafting_bar.polar_action.trigger()  # F10
    assert not window.session.drafting.polar
    mouse(viewport, QEvent.Type.MouseMove, (0.4, 70.0))
    assert viewport.tracked is None
    assert viewport.target == pytest.approx((0.4, 70.0))


def test_a_snap_point_wins_over_the_polar_path(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 0.5))
    assert viewport.snap is not None and viewport.snap.kind == "END"
    assert viewport.tracked is None


def test_a_typed_distance_follows_the_polar_path(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_osnap(False)
    window.session.drafting.set_polar_increment(math.radians(30.0))
    ask(window)
    # The cursor is a little off 30°; the distance goes along 30° itself.
    mouse(viewport, QEvent.Type.MouseMove, (60.0, 35.5))
    tracked = viewport.tracked
    assert tracked is not None and tracked.labels[0][2] == 30.0
    window.runner.execute("10")
    x, y = (float(v) for v in history(window)[-1].removeprefix("got ").split(","))
    assert math.degrees(math.atan2(y, x)) == pytest.approx(30.0, abs=1e-4)
    assert math.hypot(x, y) == pytest.approx(10.0, abs=1e-4)


def test_off_the_path_a_typed_distance_follows_the_cursor(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_osnap(False)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (30.0, 40.0))  # 53°: no path
    assert viewport.tracked is None
    window.runner.execute("10")
    assert history(window)[-1] == "got 6,8"


def test_the_status_bar_switch_and_its_angles(window: MainWindow) -> None:
    bar = window.drafting_bar
    drafting = window.session.drafting
    assert bar.polar_action.isChecked() and bar.polar_action.shortcut().toString() == "F10"
    assert [a.text() for a in bar.polar_menu.actions()] == [
        "90°",
        "45°",
        "30°",
        "22.5°",
        "18°",
        "15°",
        "10°",
        "5°",
    ]
    assert bar.increment_actions[90.0].isChecked()
    bar.increment_actions[45.0].trigger()
    assert drafting.polar_increment == math.radians(45.0)
    assert [d for d, a in bar.increment_actions.items() if a.isChecked()] == [45.0]
    bar.increment_actions[45.0].trigger()  # chosen again: stays checked
    assert [d for d, a in bar.increment_actions.items() if a.isChecked()] == [45.0]
    bar.ortho_action.trigger()  # F8: ORTHO on turns POLAR off
    assert bar.ortho_action.isChecked() and not bar.polar_action.isChecked()
    bar.polar_action.trigger()
    assert bar.polar_action.isChecked() and not bar.ortho_action.isChecked()


def test_the_users_settings_keep_it(qtbot: QtBot, tmp_path: Path) -> None:
    def settings() -> QSettings:
        return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    first = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(first)
    first.drafting_bar.increment_actions[22.5].trigger()
    first.drafting_bar.polar_action.trigger()
    assert settings().value(POLAR_SETTING) in (False, "false")
    assert settings().value(POLAR_INCREMENT_SETTING) == "22.5"
    second = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(second)
    assert not second.session.drafting.polar
    assert second.session.drafting.polar_increment == math.radians(22.5)
    assert second.drafting_bar.increment_actions[22.5].isChecked()
