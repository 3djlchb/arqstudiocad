"""The orbit (ADR 0050 D7, delivery 5b): 3DORBIT and the navigation bar's
Orbit turn the view with the left button about the screen's center, Z up,
the model following the hand, the cursor the Orbit sign; dragging the
view cube orbits as well, a click on it still sets its view; where an
orbit ends is kept in the drawing."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from test_view_cube import (
    NONE,
    WIDTH,
    button_center,
    point,
    shown,
)

from arqstudiocad.core import CadView
from arqstudiocad.ui.command_icons import orbit_cursor
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.view_cube import CUBE_HALF, LETTER_RADIUS, cube_center
from arqstudiocad.ui.view_turn import ORBIT_HEIGHT, ORBIT_STEP, orbited, unit
from arqstudiocad.ui.viewport import Viewport

LEFT = Qt.MouseButton.LeftButton


def azimuth_and_height(d: tuple[float, float, float]) -> tuple[float, float]:
    return math.atan2(d[1], d[0]), math.asin(d[2])


# The geometry


def test_across_it_turns_about_z_and_the_model_follows_the_hand() -> None:
    start = unit((-1.0, -1.0, 1.0))
    azimuth, height = azimuth_and_height(start)
    end = orbited(start, (0.0, 0.0, 1.0), 90.0, 0.0)
    turned_azimuth, turned_height = azimuth_and_height(end)
    assert turned_height == pytest.approx(height), "Z up: only about Z"
    # To the right the model turns counterclockwise seen from above: the
    # viewer goes clockwise.
    assert turned_azimuth == pytest.approx(azimuth - 90 * ORBIT_STEP)
    assert math.degrees(90 * ORBIT_STEP) == pytest.approx(45.0), "half a degree a pixel"
    assert sum(c * c for c in end) == pytest.approx(1.0)


def test_down_it_is_seen_from_higher_never_past_the_limit() -> None:
    front = (0.0, -1.0, 0.0)
    _, height = azimuth_and_height(orbited(front, (0.0, 0.0, 1.0), 0.0, 60.0))
    assert height == pytest.approx(math.radians(30))
    _, height = azimuth_and_height(orbited(front, (0.0, 0.0, 1.0), 0.0, -60.0))
    assert height == pytest.approx(math.radians(-30)), "up: from lower"
    _, height = azimuth_and_height(orbited(front, (0.0, 0.0, 1.0), 0.0, 1e4))
    assert height == pytest.approx(ORBIT_HEIGHT), "never straight above"
    _, height = azimuth_and_height(orbited(front, (0.0, 0.0, 1.0), 0.0, -1e4))
    assert height == pytest.approx(-ORBIT_HEIGHT), "nor straight below"
    assert math.degrees(ORBIT_HEIGHT) == pytest.approx(87.0)


def test_from_straight_above_or_below_it_leaves_on_the_side_of_the_screens_up() -> None:
    low, high = math.cos(ORBIT_HEIGHT), math.sin(ORBIT_HEIGHT)
    plan = orbited((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), 0.0, 0.0)
    assert plan == pytest.approx((0.0, -low, high), abs=1e-12), "from the south"
    turned = orbited((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), 0.0, 0.0)
    assert turned == pytest.approx((-low, 0.0, high), abs=1e-12), "opposite the screen's up"
    below = orbited((0.0, 0.0, -1.0), (0.0, 1.0, 0.0), 0.0, 0.0)
    assert below == pytest.approx((0.0, low, -high), abs=1e-12), "below: on its side"


def screen_up_of_y(viewport: Viewport) -> tuple[float, float]:
    """Where the world's Y points on the screen, of length one."""
    _, axes = viewport.view.world_axes
    x, y = axes[1]
    length = math.hypot(x, y)
    return (x / length, y / length)


@pytest.mark.parametrize(("view", "dy"), [("top", 10), ("bottom", -10)])
def test_leaving_the_plan_the_picture_does_not_spin(qtbot: QtBot, view: str, dy: int) -> None:
    viewport = shown(qtbot)
    viewport.set_view(view)
    before = screen_up_of_y(viewport)
    viewport.set_orbiting(True)
    drag(viewport, (300, 300), (300, 300 + dy))
    assert viewport.view_name == "custom"
    assert screen_up_of_y(viewport) == pytest.approx(before, abs=1e-6), "Y still up"


# The viewport


def drag(viewport: Viewport, start: tuple[int, int], end: tuple[int, int]) -> None:
    QTest.mousePress(viewport, LEFT, NONE, QPoint(*start))
    QTest.mouseMove(viewport, QPoint((start[0] + end[0]) // 2, (start[1] + end[1]) // 2))
    QTest.mouseMove(viewport, QPoint(*end))
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(*end))


def kept_direction(viewport: Viewport) -> tuple[float, float, float]:
    """The direction the drawing keeps, as a new view of it opens on."""
    return CadView(viewport.document, 400, 300).view_direction


def is_orbit_cursor(viewport: Viewport) -> bool:
    cursor = viewport.cursor()
    sign = orbit_cursor(viewport.devicePixelRatioF())
    return (
        cursor.shape() == Qt.CursorShape.BitmapCursor
        and cursor.pixmap().toImage() == sign.pixmap().toImage()
        and cursor.hotSpot() == sign.hotSpot()
    )


def test_orbiting_drags_with_the_left_button_and_keeps_the_view(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.set_view("swiso")
    asked: list[object] = []
    viewport.select_requested.connect(asked.append)
    changed: list[str] = []
    viewport.view_changed.connect(changed.append)
    start = viewport.view.view_direction
    scale = viewport.view.scale
    steps = list(viewport.document.undo_history)
    viewport.set_orbiting(True)
    assert viewport.orbiting
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(260, 300))
    moved = viewport.view.view_direction
    assert moved == pytest.approx(orbited(start, (0.0, 0.0, 1.0), 60, 0)), "as it is dragged"
    assert kept_direction(viewport) == pytest.approx(start), "kept when let go"
    assert changed == []
    QTest.mouseMove(viewport, QPoint(260, 340))
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(260, 340))
    end = viewport.view.view_direction
    assert end == pytest.approx(orbited(moved, (0.0, 0.0, 1.0), 0, 40))
    assert viewport.view_name == "custom" and viewport.view.scale == pytest.approx(scale)
    assert kept_direction(viewport) == pytest.approx(end), "kept in the drawing"
    assert changed == ["custom"] and asked == [], "said once; nothing selected"
    assert viewport.document.undo_history == steps, "not an edit"
    viewport.set_orbiting(False)
    drag(viewport, (200, 300), (260, 340))
    assert viewport.view.view_direction == end, "the left button selects again"


def test_the_cursor_is_the_orbit_sign_never_the_pan_arrows(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    QTest.mouseMove(viewport, QPoint(200, 300))
    viewport.set_orbiting(True)
    assert is_orbit_cursor(viewport)
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(230, 300))
    assert is_orbit_cursor(viewport), "while it is dragged"
    assert viewport.crosshair_at is None, "the sign alone"
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(230, 300))
    assert is_orbit_cursor(viewport)
    sign = viewport.cursor().pixmap()
    assert sign.width() == sign.height() == round(32 * viewport.devicePixelRatioF())
    assert viewport.cursor().hotSpot() == QPoint(16, 16), "its middle"
    viewport.set_orbiting(False)
    assert viewport.cursor().shape() == Qt.CursorShape.BlankCursor, "the crosshair again"


def test_turning_orbiting_off_mid_drag_keeps_where_it_was(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.set_view("swiso")
    viewport.set_orbiting(True)
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(250, 300))
    viewport.set_orbiting(False)  # Esc
    assert kept_direction(viewport) == pytest.approx(viewport.view.view_direction)
    seen = viewport.view.view_direction
    QTest.mouseMove(viewport, QPoint(300, 300))
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(300, 300))
    assert viewport.view.view_direction == seen, "the orbit ended"


def test_dragging_the_cube_orbits_and_a_click_on_it_sets_its_view(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.set_view("swiso")
    start = viewport.view.view_direction
    cx, cy = cube_center(WIDTH)
    at = (round(cx), round(cy))
    QTest.mousePress(viewport, LEFT, NONE, QPoint(*at))
    QTest.mouseMove(viewport, QPoint(at[0] + 3, at[1]))
    assert viewport.view.view_direction == start, "not yet a drag"
    QTest.mouseMove(viewport, QPoint(at[0] + 40, at[1]))
    assert is_orbit_cursor(viewport), "the Orbit sign while the cube is dragged"
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(at[0] + 40, at[1]))
    assert viewport.view.view_direction == pytest.approx(orbited(start, (0.0, 0.0, 1.0), 40, 0)), (
        "from where it was pressed, not its face's view"
    )
    assert kept_direction(viewport) == pytest.approx(viewport.view.view_direction)
    assert not viewport.orbiting, "no 3DORBIT"
    # A click, even one that moves a little, sets the view.
    viewport.set_view("top")
    south = point((cx, cy + LETTER_RADIUS * CUBE_HALF))
    QTest.mousePress(viewport, LEFT, NONE, south)
    QTest.mouseMove(viewport, south + QPoint(2, 1))
    QTest.mouseRelease(viewport, LEFT, NONE, south + QPoint(2, 1))
    assert viewport.view_name == "front"
    QTest.mouseMove(viewport, point((cx, cy)))
    assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor, "over the cube again"


def test_an_orbit_stops_a_turn_under_way(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.animate_turns = True
    viewport.turn_to((-1.0, -1.0, 1.0))
    assert viewport.turning
    viewport.set_orbiting(True)
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 300))
    assert not viewport.turning
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(200, 300))


def test_the_bars_orbit_asks_for_3dorbit(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    with qtbot.waitSignal(viewport.orbit_requested):
        QTest.mouseClick(viewport, LEFT, NONE, point(button_center(3)))
    assert not viewport.orbiting, "the window runs the command"


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def test_3dorbit_runs_until_enter_or_esc(qtbot: QtBot, settings: QSettings) -> None:
    window = MainWindow(settings)
    qtbot.addWidget(window)
    viewport = window.viewports[window.session.new_document().id]
    window.runner.execute("3DORBIT")
    assert viewport.orbiting and window.runner.active == "3DORBIT"
    assert window.runner.prompt is not None
    assert window.runner.prompt.message == "Press Esc or Enter to exit"
    window.runner.execute("")
    assert not viewport.orbiting and window.runner.active is None, "Enter"
    window.runner.execute("3DO")
    assert viewport.orbiting, "its alias"
    window.runner.cancel()
    assert not viewport.orbiting, "Esc"
    # The bar's Orbit starts it, and ends it while it runs.
    viewport.orbit_requested.emit()
    assert window.runner.active == "3DORBIT" and viewport.orbiting
    viewport.orbit_requested.emit()
    assert window.runner.active is None and not viewport.orbiting
    assert "3DORBIT" in window.command_actions
