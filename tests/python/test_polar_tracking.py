"""Polar tracking (milestone 02.17): the paths at the multiples of the
increment from the last point, the point they take, what a typed distance
follows, F10 and its exclusion with ORTHO, the status bar's angles and the
user's settings (PR 1); additional angles, angles relative to the last
segment, object snap tracking along the polar angles and the Drafting
Settings window's Polar Tracking tab (PR 2)."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from test_point_input import from_origin, history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command
from arqstudiocad.core import CadLine
from arqstudiocad.drafting import (
    DEFAULT_POLAR_INCREMENT,
    Drafting,
    additional_angles_from_text,
    additional_angles_text,
    polar_increment_from_text,
    polar_increment_text,
)
from arqstudiocad.events import EventBus
from arqstudiocad.i18n import set_language
from arqstudiocad.tracking import (
    AcquiredPoint,
    LineExtension,
    LinePath,
    PolarSettings,
    Tracked,
    Tracker,
)
from arqstudiocad.ui import main_window as main_window_module
from arqstudiocad.ui.drafting_settings_dialog import (
    OBJECT_SNAP_TAB,
    POLAR_TAB,
    DraftingSettingsDialog,
)
from arqstudiocad.ui.main_window import (
    POLAR_ADDITIONAL_SETTING,
    POLAR_INCREMENT_SETTING,
    POLAR_SETTING,
    MainWindow,
)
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
        cursor,
        aperture,
        otrack=True,
        ext=True,
        par=True,
        base=base,
        polar=None if increment is None else PolarSettings(increment),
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
        (130.0, 1.0),
        5.0,
        otrack=False,
        ext=True,
        par=False,
        base=(0.0, 0.0),
        polar=PolarSettings(QUARTER),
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
    assert [a.text() for a in bar.polar_menu.actions()][:8] == [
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


# The Polar Tracking tab's settings (PR 2)

EIGHTH = math.radians(45.0)


def polar_track(
    cursor: tuple[float, float],
    polar: PolarSettings,
    base: tuple[float, float] | None = (0.0, 0.0),
    segment: tuple[tuple[float, float], tuple[float, float]] | None = None,
    tracker: Tracker | None = None,
) -> Tracked | None:
    return (tracker or Tracker()).track(
        cursor,
        5.0,
        otrack=True,
        ext=False,
        par=False,
        base=base,
        polar=polar,
        segment=segment,
    )


def test_an_additional_angle_is_tracked_alone_when_used() -> None:
    at_33 = (100.0 * math.cos(math.radians(33.0)), 100.0 * math.sin(math.radians(33.0)) + 1.0)
    settings = PolarSettings(QUARTER, (math.radians(33.0),), use_additional=True)
    tracked = polar_track(at_33, settings)
    assert tracked is not None and tracked.labels[0][0::2] == ("POLAR", 33.0)
    assert polar_track(at_33, PolarSettings(QUARTER, (math.radians(33.0),))) is None, "not used"
    # Not its multiples: 66° is no path.
    at_66 = (100.0 * math.cos(math.radians(66.0)), 100.0 * math.sin(math.radians(66.0)))
    assert polar_track(at_66, settings) is None
    # A multiple nearer the cursor than the additional angle wins.
    near_axis = polar_track((100.0, 2.0), settings)
    assert near_axis is not None and near_axis.labels[0][2] == 0.0


def test_relative_angles_are_measured_from_the_last_segment() -> None:
    settings = PolarSettings(QUARTER, relative=True)
    segment = ((0.0, 0.0), (10.0, 10.0))  # 45°
    # At 90° to the segment: 135° from the X axis.
    tracked = polar_track((-40.0, 61.0), settings, base=(10.0, 10.0), segment=segment)
    assert tracked is not None
    kind, distance, angle = tracked.labels[0]
    assert (kind, angle) == ("RELPOLAR", 90.0)
    assert tracked.point == pytest.approx((-40.5, 60.5))
    assert distance == pytest.approx(math.dist((10.0, 10.0), (-40.5, 60.5)))
    across_axis = polar_track((60.0, 11.0), settings, base=(10.0, 10.0), segment=segment)
    assert across_axis is None, "0° from the X axis is no path relative to 45°"
    first = polar_track((100.0, 1.0), settings)
    assert first is not None and first.labels[0][0::2] == ("POLAR", 0.0), "no segment yet"


def test_object_snap_tracking_follows_every_polar_angle_when_set() -> None:
    tracker = Tracker()
    tracker.toggle(AcquiredPoint("END", (50.0, 80.0)))
    askew = (110.0, 141.0)  # 45° from the acquired point
    orthogonal = PolarSettings(EIGHTH)
    assert polar_track(askew, orthogonal, base=None, tracker=tracker) is None
    every = PolarSettings(EIGHTH, track_all=True)
    tracked = polar_track(askew, every, base=None, tracker=tracker)
    assert tracked is not None and tracked.labels[0][0::2] == ("END", 45.0)
    assert tracked.point == pytest.approx((110.5, 140.5))
    fine = PolarSettings(math.radians(22.5), track_all=True)
    along = (
        50.0 + 100.0 * math.cos(math.radians(22.5)),
        81.0 + 100.0 * math.sin(math.radians(22.5)),
    )
    tracked = polar_track(along, fine, base=None, tracker=tracker)
    assert tracked is not None and tracked.labels[0][2] == 22.5


def test_the_additional_angles_are_kept_within_a_turn_once_each() -> None:
    d = Drafting(EventBus())
    d.set_polar_settings(PolarSettings(QUARTER, (math.radians(-30.0), math.radians(330.0), 1.0)))
    assert d.polar_settings.additional == pytest.approx((math.radians(330.0), 1.0))
    with pytest.raises(ValueError, match="not finite"):
        d.set_polar_settings(PolarSettings(QUARTER, (math.nan,)))
    with pytest.raises(ValueError, match="more than 10"):
        d.set_polar_settings(PolarSettings(QUARTER, tuple(float(a) for a in range(11))))
    assert len(d.polar_settings.additional) == 2, "unchanged"


def test_the_additional_angles_are_kept_in_degrees() -> None:
    angles = (math.radians(33.0), math.radians(127.5))
    assert additional_angles_text(angles) == "33.0,127.5"
    assert additional_angles_from_text("33.0,127.5") == angles
    assert additional_angles_from_text("") == ()
    assert additional_angles_from_text(None) is None
    assert additional_angles_from_text("33,x,-30,nan,33") == (
        math.radians(33.0),
        math.radians(330.0),
    )
    many = ",".join(str(a) for a in range(12))
    assert len(additional_angles_from_text(many) or ()) == 10


@pytest.fixture
def drafting() -> Drafting:
    return Drafting(EventBus())


def test_the_tab_shows_the_settings_and_ok_gives_them(qtbot: QtBot, drafting: Drafting) -> None:
    drafting.set_polar_settings(PolarSettings(EIGHTH, (math.radians(33.0),), relative=True))
    dialog = DraftingSettingsDialog(drafting, tab=POLAR_TAB)
    qtbot.addWidget(dialog)
    assert dialog.tabs.currentIndex() == 0 and dialog.tabs.tabText(0) == "Polar Tracking"
    assert dialog.polar_box.isChecked()
    assert dialog.increment_box.currentText() == "45"
    assert [dialog.increment_box.itemText(i) for i in range(8)] == [
        "90",
        "45",
        "30",
        "22.5",
        "18",
        "15",
        "10",
        "5",
    ]
    assert [dialog.additional_list.item(0).text()] == ["33"]
    assert not dialog.additional_box.isChecked()
    assert dialog.relative.isChecked() and dialog.orthogonal_only.isChecked()
    dialog.increment_box.setCurrentText("7.5")
    dialog.additional_box.setChecked(True)
    dialog.new_angle.click()
    dialog.additional_list.item(1).setText("-10")
    dialog.new_angle.click()  # left empty: left out
    dialog.all_polar.setChecked(True)
    dialog.absolute.setChecked(True)
    dialog.polar_box.setChecked(False)
    dialog.accept()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert drafting.polar_settings == PolarSettings(
        math.radians(7.5),
        (math.radians(33.0), math.radians(350.0)),
        use_additional=True,
        relative=False,
        track_all=True,
    )
    assert not drafting.polar


@pytest.mark.parametrize("increment", ["0", "360", "abc", "", "-5", "1,5"])
def test_an_increment_that_is_none_keeps_the_window_open(
    qtbot: QtBot, drafting: Drafting, increment: str
) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    dialog.increment_box.setCurrentText(increment)
    dialog.polar_box.setChecked(False)
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert "increment angle" in dialog.problem.text()
    assert dialog.tabs.currentIndex() == 0, "the tab that says why"
    assert drafting.polar and drafting.polar_increment == QUARTER, "nothing given"


def test_an_additional_angle_that_is_none_keeps_it_open(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    dialog.new_angle.click()
    dialog.additional_list.item(0).setText("north")
    dialog.accept()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog.problem.text() == "Not an angle: north"
    assert dialog.additional_list.currentRow() == 0
    assert drafting.polar_settings.additional == ()


def test_new_stops_at_ten_and_delete_removes(qtbot: QtBot, drafting: Drafting) -> None:
    dialog = DraftingSettingsDialog(drafting)
    qtbot.addWidget(dialog)
    assert not dialog.delete_angle.isEnabled()
    for _ in range(10):
        dialog.new_angle.click()
    assert dialog.additional_list.count() == 10 and not dialog.new_angle.isEnabled()
    dialog.additional_list.setCurrentRow(3)
    dialog.delete_angle.click()
    assert dialog.additional_list.count() == 9 and dialog.new_angle.isEnabled()


def test_the_tab_in_spanish(qtbot: QtBot, drafting: Drafting) -> None:
    try:
        set_language("es")
        dialog = DraftingSettingsDialog(drafting)
        qtbot.addWidget(dialog)
        assert dialog.tabs.tabText(0) == "Rastreo polar"
        assert dialog.polar_box.text() == "Rastreo polar activado (F10)"
        assert dialog.relative.text() == "Relativo al último segmento"
    finally:
        set_language("en")


def test_the_polar_menu_opens_the_tab(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []

    def ask(_parent: object, _drafting: Drafting, tab: str = OBJECT_SNAP_TAB) -> bool:
        opened.append(tab)
        return True

    monkeypatch.setattr(main_window_module, "ask_drafting_settings", ask)
    bar = window.drafting_bar
    assert bar.polar_menu.actions()[-1] is bar.polar_settings_action
    bar.polar_settings_action.trigger()
    bar.settings_action.trigger()
    assert opened == [POLAR_TAB, OBJECT_SNAP_TAB]


def test_relative_polar_in_a_line(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    drafting = window.session.drafting
    drafting.set_osnap(False)
    drafting.set_polar_settings(PolarSettings(QUARTER, relative=True))
    window.runner.execute("LINE")
    window.runner.execute("0,200")
    mouse(viewport, QEvent.Type.MouseMove, (100.0, 201.0))
    tracked = viewport.tracked
    assert tracked is not None and tracking_label(tracked) == "Polar: 100 < 0°", "no segment yet"
    window.runner.execute("@30,30")  # a segment at 45°
    mouse(viewport, QEvent.Type.MouseMove, (0.0, 261.0))  # 135° from (30,230)
    tracked = viewport.tracked
    assert tracked is not None and tracked.labels[0][0::2] == ("RELPOLAR", 90.0)
    assert tracking_label(tracked).startswith("Relative Polar: ")
    window.runner.execute("10")  # along the path, at 90° to the segment
    window.runner.execute("")
    document = window.session.active
    assert document is not None
    line = document.get_entities()[-1].geometry
    assert isinstance(line, CadLine)
    assert line.end == pytest.approx((30.0 - 10.0 / math.sqrt(2), 230.0 + 10.0 / math.sqrt(2)))


def test_the_tabs_settings_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    def settings() -> QSettings:
        return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)

    chosen = PolarSettings(
        math.radians(15.0),
        (math.radians(33.0), math.radians(127.5)),
        use_additional=True,
        relative=True,
        track_all=True,
    )
    first = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(first)
    first.session.drafting.set_polar_settings(chosen)
    assert settings().value(POLAR_ADDITIONAL_SETTING) == "33.0,127.5"
    second = MainWindow(ui=QuietUi(), settings=settings())
    qtbot.addWidget(second)
    assert second.session.drafting.polar_settings == chosen
