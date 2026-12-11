"""The real-time zoom (ADR 0050 D4): RTZOOM and the navigation bar's Zoom
zoom with the left button, up in and down out, about the middle of the
view, the cursor a magnifier of its own, never Pan's hand; not an edit."""

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from test_view_cube import NONE, button_center, shown

from arqstudiocad.ui.command_icons import navigation_icon_files, orbit_cursor, zoom_cursor
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.view_cube import button_tips
from arqstudiocad.ui.viewport import Viewport

LEFT = Qt.MouseButton.LeftButton


def is_cursor(viewport: Viewport, sign: object) -> bool:
    cursor = viewport.cursor()
    return (
        cursor.shape() == Qt.CursorShape.BitmapCursor
        and cursor.pixmap().toImage() == sign.pixmap().toImage()  # type: ignore[attr-defined]
        and cursor.hotSpot() == sign.hotSpot()  # type: ignore[attr-defined]
    )


def middle(viewport: Viewport) -> tuple[float, float]:
    """The model point at the middle of the view."""
    view = viewport.view
    point = view.plane_point(view.width / 2, view.height / 2)
    assert point is not None
    return point[0], point[1]


def test_dragging_up_zooms_in_and_down_out_about_the_middle(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    asked: list[object] = []
    viewport.select_requested.connect(asked.append)
    steps = list(viewport.document.undo_history)
    scale, centre = viewport.view.scale, middle(viewport)
    viewport.set_zooming(True)
    assert viewport.zooming
    half = viewport.height() / 2
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 400))
    QTest.mouseMove(viewport, QPoint(260, round(400 - half)))
    assert viewport.view.scale == pytest.approx(scale * 2, rel=1e-3), "up half the height: twice"
    assert middle(viewport) == pytest.approx(centre), "about the middle, not the cursor"
    QTest.mouseMove(viewport, QPoint(260, round(400 + half)))
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(260, round(400 + half)))
    assert viewport.view.scale == pytest.approx(scale / 2, rel=1e-3), "down: out"
    assert asked == [], "nothing selected"
    assert viewport.document.undo_history == steps, "not an edit"
    zoomed = viewport.view.scale
    QTest.mouseMove(viewport, QPoint(260, 100))
    assert viewport.view.scale == zoomed, "only while the button is down"
    viewport.set_zooming(False)
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 400))
    QTest.mouseMove(viewport, QPoint(200, 100))
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(200, 100))
    assert viewport.view.scale == zoomed, "the left button selects again"


def test_the_cursor_is_a_magnifier_never_the_hand(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    QTest.mouseMove(viewport, QPoint(200, 300))
    viewport.set_zooming(True)
    sign = zoom_cursor(viewport.devicePixelRatioF())
    assert is_cursor(viewport, sign)
    assert not is_cursor(viewport, orbit_cursor(viewport.devicePixelRatioF()))
    assert viewport.cursor().hotSpot() == QPoint(13, 13), "the lens's middle, not the handle's"
    QTest.mousePress(viewport, LEFT, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(200, 280))
    assert is_cursor(viewport, sign), "while it is dragged"
    assert viewport.crosshair_at is None, "the magnifier alone"
    QTest.mouseRelease(viewport, LEFT, NONE, QPoint(200, 280))
    assert is_cursor(viewport, sign)
    viewport.set_zooming(False)
    assert viewport.cursor().shape() == Qt.CursorShape.BlankCursor, "the crosshair again"
    # Leaves the mouse where the next test's first move is an event: the
    # offscreen platform drops a move that does not seem to move it.
    QTest.mouseMove(viewport, QPoint(20, 450))


def test_the_bar_s_zoom_is_rtzoom_s_with_its_icon(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    asked: list[str] = []
    viewport.zoom_requested.connect(lambda: asked.append("zoom"))
    scale = viewport.view.scale
    x, y = button_center(2)
    QTest.mouseClick(viewport, LEFT, NONE, QPoint(round(x), round(y)))
    assert asked == ["zoom"] and viewport.view.scale == scale, "asks; no zoom of its own"
    assert all("zoom-" in path.name for path in navigation_icon_files("zoom", "dark").values())
    assert button_tips()["zoom"] == "Zoom Realtime"


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def test_rtzoom_runs_until_enter_or_esc_and_pan_gives_way(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = MainWindow(settings)
    qtbot.addWidget(window)
    viewport = window.viewports[window.session.new_document().id]
    window.runner.execute("RTZOOM")
    assert viewport.zooming and window.runner.active == "RTZOOM"
    assert window.runner.prompt is not None
    assert window.runner.prompt.message == "Press Esc or Enter to exit"
    window.runner.execute("")
    assert not viewport.zooming and window.runner.active is None, "Enter"
    window.runner.execute("RTZOOM")
    window.runner.cancel()
    assert not viewport.zooming, "Esc"
    # The bar's Zoom while Pan runs: Pan ends, its hand with it.
    viewport.pan_requested.emit()
    assert viewport.panning
    viewport.zoom_requested.emit()
    assert window.runner.active == "RTZOOM" and viewport.zooming and not viewport.panning
    assert is_cursor(viewport, zoom_cursor(viewport.devicePixelRatioF()))
    viewport.zoom_requested.emit()
    assert window.runner.active is None and not viewport.zooming, "a second click ends it"
