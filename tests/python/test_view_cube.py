"""The view cube and the navigation bar (ADR 0050 delivery 3): drawn over
model space from the view's own direction, the current preset marked in
orange; a face, a top corner or a compass letter sets its view; Home, Pan
and Zoom Extents; PAN, NAVVCUBE and NAVBAR; the user's settings to show
or hide them, kept and shown in the View menu. The GPU's drawing of them
is compared with the CPU's in ``test_viewport_gpu``."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QFont, QImage, QPainter
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot
from test_trim import Harness

from arqstudiocad.core import CadApplication
from arqstudiocad.events import NavigationDisplayChanged
from arqstudiocad.i18n import SOURCE_LANGUAGE, set_language
from arqstudiocad.ui.command_icons import navigation_icon_files
from arqstudiocad.ui.main_window import (
    NAVIGATION_BAR_SETTING,
    VIEW_CUBE_SETTING,
    MainWindow,
)
from arqstudiocad.ui.overlay import Overlay, Picture, Polygon, Stroke, paint, text_picture
from arqstudiocad.ui.theme import THEMES
from arqstudiocad.ui.view_cube import (
    BAR_PADDING,
    BAR_TOP,
    BUTTON,
    CUBE_HALF,
    CURRENT_ALPHA,
    LETTER_RADIUS,
    ORANGE,
    Basis,
    Controls,
    State,
    controls,
    cube_center,
    face_names,
    hit,
)
from arqstudiocad.ui.viewport import Viewport

#: The core's projected axes (CadView.world_axes) in plan and in the SW
#: isometric.
TOP_AXES = ((1.0, 0.0), (0.0, -1.0), (0.0, 0.0))
WIDTH = 800
NONE = Qt.KeyboardModifier.NoModifier


def state(view: str = "top", **changes: Any) -> State:
    base = State(
        width=WIDTH,
        axes=TOP_AXES if view in ("top", "bottom") else _axes_of(view),
        view=view,
        theme="dark",
        ratio=1.0,
        background=(33, 40, 48),
    )
    return dataclasses.replace(base, **changes)


def _axes_of(view: str) -> tuple[tuple[float, float], ...]:
    viewport = Viewport(CadApplication().create_document("axes"))
    viewport.view.view = view
    return tuple((x, y) for x, y in viewport.view.world_axes[1])


def hit_center(polygon: Polygon) -> tuple[float, float]:
    """The middle of a polygon's box."""
    xs = [x for x, _ in polygon.points]
    ys = [y for _, y in polygon.points]
    return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)


def button_center(index: int) -> tuple[float, float]:
    x = cube_center(WIDTH)[0]
    return (x, BAR_TOP + BAR_PADDING + index * (BUTTON + 2.0) + BUTTON / 2)


def test_the_basis_comes_from_the_projected_axes(qtbot: QtBot) -> None:
    top = Basis.from_axes(TOP_AXES)
    assert top.toward == pytest.approx((0, 0, 1)), "the plan is seen from above"
    front = Basis.from_axes(_axes_of("front"))
    assert front.toward == pytest.approx((0, -1, 0)), "Front looks from -Y"
    sw = Basis.from_axes(_axes_of("swiso"))
    assert sw.toward == pytest.approx((-(3**-0.5), -(3**-0.5), 3**-0.5))


def test_in_plan_only_the_top_face_shows_filled_orange(qtbot: QtBot) -> None:
    drawn = controls(state(), QFont())
    faces = [i for i in drawn.items if isinstance(i, Polygon) and len(i.points) == 4]
    assert len(faces) == 1, "one face seen from above"
    (face,) = faces
    assert face.color == (*ORANGE, CURRENT_ALPHA), "the current face, 65 % opaque"
    cx, cy = cube_center(WIDTH)
    xs = sorted({round(x) for x, _ in face.points})
    ys = sorted({round(y) for _, y in face.points})
    assert xs == [round(cx - CUBE_HALF), round(cx + CUBE_HALF)]
    assert ys == [round(cy - CUBE_HALF), round(cy + CUBE_HALF)], "a side of 42"
    # Not current: the theme's color.
    bottom = controls(state(view="bottom"), QFont())
    assert all(
        i.color[:3] != ORANGE for i in bottom.items if isinstance(i, Polygon) and len(i.points) == 4
    ), "the top face, seen but not the view"


def test_the_current_faces_name_is_white_with_a_black_outline(qtbot: QtBot) -> None:
    drawn = controls(state(), QFont())
    cx, cy = cube_center(WIDTH)
    names = [
        p
        for p in drawn.items
        if isinstance(p, Picture)
        and abs(p.at[0] + p.across[0] / 2 + p.down[0] / 2 - cx) < 1
        and abs(p.at[1] + p.across[1] / 2 + p.down[1] / 2 - cy) < 1
    ]
    assert len(names) == 1, "the face's name, centred on it"
    image = names[0].image
    colors = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    white = [c for c in colors if c.alpha() > 200 and min(c.red(), c.green(), c.blue()) > 240]
    black = [c for c in colors if c.alpha() > 150 and max(c.red(), c.green(), c.blue()) < 90]
    assert white and black, "white letters, ringed in black"
    plain = controls(state("bottom"), QFont())
    pictures = [p.image for p in plain.items if isinstance(p, Picture)]
    assert not any(dark_ink(image) for image in pictures), "no outline on other faces"


def dark_ink(image: QImage) -> bool:
    """Whether ``image`` has opaque pixels near black."""
    return any(
        c.alpha() > 150 and max(c.red(), c.green(), c.blue()) < 90
        for c in (
            image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())
        )
    )


def test_an_isometric_view_shows_three_faces_and_its_corner_in_orange(qtbot: QtBot) -> None:
    drawn = controls(state("swiso"), QFont())
    faces = [i for i in drawn.items if isinstance(i, Polygon) and len(i.points) == 4]
    assert len(faces) == 3, "top, front and left"
    assert all(f.color[:3] != ORANGE for f in faces), "no face is the view"
    dots = [i for i in drawn.items if isinstance(i, Polygon) and i.color == (*ORANGE, 255)]
    assert len(dots) == 1, "the corner at the cube's center"
    (x, y) = cube_center(WIDTH)
    xs = [p[0] for p in dots[0].points]
    ys = [p[1] for p in dots[0].points]
    assert min(xs) < x < max(xs) and min(ys) < y < max(ys)


def test_the_faces_are_named_in_the_interface_language(qtbot: QtBot) -> None:
    assert face_names()["front"] == "FRONT"
    set_language("es")
    try:
        names = face_names()
        assert (names["top"], names["front"], names["left"]) == (
            "SUPERIOR",
            "FRONTAL",
            "IZQUIERDA",
        )
    finally:
        set_language(SOURCE_LANGUAGE)


def name_height(drawn: Controls) -> int:
    """The height of the picture of the name on the face seen straight on."""
    cx, cy = cube_center(WIDTH)
    for p in drawn.items:
        if not isinstance(p, Picture):
            continue
        middle = (p.at[0] + (p.across[0] + p.down[0]) / 2, p.at[1] + (p.across[1] + p.down[1]) / 2)
        if abs(middle[0] - cx) < 1 and abs(middle[1] - cy) < 1:
            return p.image.height()
    raise AssertionError("no name on the face")


def test_a_longer_name_is_drawn_smaller(qtbot: QtBot) -> None:
    set_language("es")
    try:
        left = controls(state("left"), QFont())
        front = controls(state("front"), QFont())
    finally:
        set_language(SOURCE_LANGUAGE)
    assert name_height(left) < name_height(front), "IZQUIERDA smaller than FRONTAL"


def test_only_the_top_corners_on_the_viewers_side_show(qtbot: QtBot) -> None:
    def dots(view: str) -> int:
        return sum(
            1
            for i in controls(state(view), QFont()).items
            if isinstance(i, Polygon) and len(i.points) == 24
        )

    assert dots("top") == 4, "all four seen from above"
    assert dots("front") == 2, "the back two are behind"
    assert dots("swiso") == 3, "the far one, NE, is behind"


def test_clicks_find_faces_corners_letters_and_buttons(qtbot: QtBot) -> None:
    drawn = controls(state(), QFont())
    cx, cy = cube_center(WIDTH)
    at = hit(drawn.hits, (cx, cy))
    assert at is not None and at.target == ("view", "top")
    at = hit(drawn.hits, (cx - CUBE_HALF + 1, cy - CUBE_HALF + 1))
    assert at is not None and at.target == ("view", "nwiso"), "a top corner, before its face"
    south = (cx, cy + LETTER_RADIUS * CUBE_HALF)
    at = hit(drawn.hits, south)
    assert at is not None and at.target == ("view", "front"), "S looks from the south"
    north = (cx, cy - LETTER_RADIUS * CUBE_HALF)
    at = hit(drawn.hits, north)
    assert at is not None and at.target == ("view", "back")
    for index, button in enumerate(("home", "pan", "zoom")):
        at = hit(drawn.hits, button_center(index))
        assert at is not None and at.target == (button, None) and at.tip, button
    assert hit(drawn.hits, (100, 300)) is None, "the drawing"


def test_hidden_controls_draw_and_catch_nothing(qtbot: QtBot) -> None:
    only_bar = controls(state(cube=False), QFont())
    cx, cy = cube_center(WIDTH)
    assert hit(only_bar.hits, (cx, cy)) is None
    assert hit(only_bar.hits, button_center(0)) is not None
    only_cube = controls(state(bar=False), QFont())
    assert hit(only_cube.hits, button_center(0)) is None
    none = controls(state(cube=False, bar=False), QFont())
    assert not none.items and not none.hits


def test_the_bars_icons_follow_the_theme_and_pan_lights_while_panning(qtbot: QtBot) -> None:
    for theme in THEMES:
        for button in ("home", "pan", "zoom", "orbit"):
            files = navigation_icon_files(button, theme)
            assert sorted(files) == [16, 32] and all(p.is_file() for p in files.values())
    icons = [
        p for p in controls(state(), QFont()).items if isinstance(p, Picture) and p.across[0] == 16
    ]
    assert len(icons) == 4
    dark = icons[0].image
    light_icons = [
        p
        for p in controls(state(theme="light"), QFont()).items
        if isinstance(p, Picture) and p.across[0] == 16
    ]
    assert dark != light_icons[0].image, "each theme's drawing"
    lit = [
        i
        for i in controls(state("bottom", panning=True), QFont()).items
        if isinstance(i, Polygon) and i.color[:3] == ORANGE and i.color[3] < 255
    ]
    assert len(lit) == 1, "Pan pressed while PAN runs"
    assert hit_center(lit[0]) == pytest.approx(button_center(1), abs=0.5)
    lit = [
        i
        for i in controls(state("bottom", zooming=True), QFont()).items
        if isinstance(i, Polygon) and i.color[:3] == ORANGE and i.color[3] < 255
    ]
    assert len(lit) == 1, "Zoom pressed while RTZOOM runs"
    assert hit_center(lit[0]) == pytest.approx(button_center(2), abs=0.5)
    lit = [
        i
        for i in controls(state("bottom", orbiting=True), QFont()).items
        if isinstance(i, Polygon) and i.color[:3] == ORANGE and i.color[3] < 255
    ]
    assert len(lit) == 1, "Orbit pressed while 3DORBIT runs"
    assert hit_center(lit[0]) == pytest.approx(button_center(3), abs=0.5)


def test_an_outlined_text_rings_each_letter() -> None:
    font = QFont()
    font.setPixelSize(20)
    font.setBold(True)
    plain = text_picture("TOP", (255, 255, 255, 255), font, 1.0, (50, 50))
    ringed = text_picture("TOP", (255, 255, 255, 255), font, 1.0, (50, 50), outline=(0, 0, 0, 255))
    assert plain is not None and ringed is not None

    def darkened(picture: Picture) -> int:
        out = QImage(100, 100, QImage.Format.Format_RGB32)
        out.fill(Qt.GlobalColor.red)
        painter = QPainter(out)
        paint(painter, Overlay([picture]))
        painter.end()
        return sum(1 for x in range(100) for y in range(100) if out.pixelColor(x, y).red() < 200)

    # White over red keeps the red; only an outline darkens it.
    assert darkened(plain) == 0 and darkened(ringed) > 20


# In the viewport


def shown(qtbot: QtBot) -> Viewport:
    document = CadApplication().create_document("cube")
    document.add_line((0, 0), (100, 50))
    viewport = Viewport(document)
    # What a click does, not how it turns there (test_view_turn's).
    viewport.animate_turns = False
    qtbot.addWidget(viewport)
    viewport.resize(WIDTH, 500)
    viewport.show()
    qtbot.waitExposed(viewport)
    return viewport


def point(at: tuple[float, float]) -> QPoint:
    return QPointF(*at).toPoint()


def test_a_click_on_the_cube_sets_its_view_and_selects_nothing(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    asked: list[object] = []
    viewport.select_requested.connect(asked.append)
    viewport.point_picked.connect(asked.append)
    cx, cy = cube_center(WIDTH)
    south = point((cx, cy + LETTER_RADIUS * CUBE_HALF))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, south)
    assert viewport.view_name == "front"
    viewport.set_view("top")
    corner = point((cx + CUBE_HALF - 1, cy + CUBE_HALF - 1))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, corner)
    assert viewport.view_name == "seiso", "the bottom right corner in plan is SE"
    viewport.ask_point(None)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, point((cx, cy)))
    assert viewport.view_name == "seiso", "its current corner"
    assert asked == [], "neither a selection nor a picked point"


def test_the_cursor_is_an_arrow_over_the_controls(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    cx, cy = cube_center(WIDTH)
    QTest.mouseMove(viewport, QPoint(200, 300))
    assert viewport.crosshair_at is not None
    QTest.mouseMove(viewport, point((cx, cy)))
    assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor
    assert viewport.crosshair_at is None, "no crosshair over the cube"
    QTest.mouseMove(viewport, QPoint(200, 300))
    assert viewport.cursor().shape() == Qt.CursorShape.BlankCursor, "the crosshair again"
    assert viewport.crosshair_at is not None


def test_home_zoom_and_pan_buttons(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.zoom(8.0)
    with qtbot.waitSignal(viewport.zoom_requested):
        QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, point(button_center(2)))
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, point(button_center(0)))
    assert viewport.view_name == "swiso", "Home: the SW isometric"
    home = viewport.view.scale
    viewport.zoom(8.0)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, point(button_center(0)))
    assert viewport.view.scale == pytest.approx(home), "all of it, already in SW"
    with qtbot.waitSignal(viewport.pan_requested):
        QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, point(button_center(1)))


def test_panning_drags_with_the_left_button_and_selects_nothing(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    asked: list[object] = []
    viewport.select_requested.connect(asked.append)
    viewport.set_panning(True)
    assert viewport.cursor().shape() == Qt.CursorShape.OpenHandCursor
    before = viewport.view.center
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(260, 320))
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, NONE, QPoint(260, 320))
    assert viewport.view.center != before and asked == []
    viewport.set_panning(False)
    middle = viewport.view.center
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, NONE, QPoint(200, 300))
    QTest.mouseMove(viewport, QPoint(260, 320))
    QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, NONE, QPoint(260, 320))
    assert viewport.view.center == middle, "the left button selects again"


# The commands and the settings


def test_navvcube_and_navbar_set_the_users_settings() -> None:
    h = Harness()
    assert h.session.navigation_display == (True,) * 4, "shown at first, as AutoCAD's"
    h.run("NAVVCUBE")
    assert h.prompt().text == "Enter an option [ON/OFF] <ON>:", "the setting's default"
    h.run("OFF")
    assert h.session.navigation_display[:2] == (False, True)
    h.run("NAVBAR", "OFF", "NAVBAR", "OFF")
    assert h.session.navigation_display[:2] == (False, False)
    said = [e for e in h.events if isinstance(e, NavigationDisplayChanged)]
    assert said == [
        NavigationDisplayChanged(False, True, True, True),
        NavigationDisplayChanged(False, False, True, True),
    ], "once for each change"
    h.run("NAVVCUBE")
    assert h.prompt().text == "Enter an option [ON/OFF] <OFF>:", "off now"
    h.run("ON")
    assert h.session.navigation_display[:2] == (True, False)
    assert h.document.undo_history == [] and not h.document.is_modified, "no edit"


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def window_with(qtbot: QtBot, settings: QSettings) -> MainWindow:
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_pan_runs_until_enter_or_esc(qtbot: QtBot, settings: QSettings) -> None:
    window = window_with(qtbot, settings)
    viewport = window.viewports[window.session.new_document().id]
    window.runner.execute("PAN")
    assert viewport.panning and window.runner.active == "PAN"
    window.runner.execute("")
    assert not viewport.panning and window.runner.active is None, "Enter"
    window.runner.execute("PAN")
    window.runner.cancel()
    assert not viewport.panning, "Esc"
    # The bar's Pan starts it, and ends it while it runs.
    viewport.pan_requested.emit()
    assert window.runner.active == "PAN" and viewport.panning
    viewport.pan_requested.emit()
    assert window.runner.active is None and not viewport.panning
    assert "PAN" in window.command_actions


def test_every_viewport_and_the_view_menu_follow_the_settings(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = window_with(qtbot, settings)
    first = window.viewports[window.session.new_document().id]
    assert first.navigation_shown == (True,) * 4
    assert (
        window.display_actions["view_cube"].isChecked()
        and window.display_actions["navigation_bar"].isChecked()
    )
    window.display_actions["view_cube"].trigger()
    assert window.session.navigation_display[:2] == (False, True)
    assert first.navigation_shown[:2] == (False, True)
    window.runner.execute("NAVBAR")
    window.runner.execute("OFF")
    assert not window.display_actions["navigation_bar"].isChecked(), "the menu shows the command's"
    second = window.viewports[window.session.new_document().id]
    assert second.navigation_shown[:2] == (False, False), "a drawing opened later"
    settings.sync()
    again = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert again.session.navigation_display[:2] == (False, False), "kept"
    assert not again.display_actions["view_cube"].isChecked()
    settings.setValue(VIEW_CUBE_SETTING, "maybe")
    settings.setValue(NAVIGATION_BAR_SETTING, "maybe")
    settings.sync()
    third = window_with(qtbot, QSettings(settings.fileName(), QSettings.Format.IniFormat))
    assert third.session.navigation_display == (True,) * 4, "unknown: shown, as at first"


def test_the_cube_is_small_and_right_the_bar_under_it(qtbot: QtBot) -> None:
    """Mockup C as revised (maintainer, 2026-12-11): the cube and its
    compass 30% smaller than at first, close to the right edge without
    touching it; the navigation bar on the right, as mockup A's, centred
    under the cube and below the custom view tag's row."""
    assert pytest.approx(0.7 * 60) == 2 * CUBE_HALF, "30% smaller than its first side of 60"
    cx, cy = cube_center(WIDTH)
    assert WIDTH - 30 < cx + LETTER_RADIUS * CUBE_HALF < WIDTH - 8, "E close to the edge"
    # Nothing drawn reaches the edge: not the ring, nor a long view name.
    drawn = controls(state("swiso", named="A view with a rather long name"), QFont())
    xs = [x for i in drawn.items if isinstance(i, Polygon | Stroke) for x, _ in i.points]
    xs += [i.at[0] + i.across[0] for i in drawn.items if isinstance(i, Picture)]
    assert max(xs) <= WIDTH - 6 + 0.5
    home = next(h for h in drawn.hits if h.target == ("home", None))
    left = min(x for x, _ in home.polygon)
    right = max(x for x, _ in home.polygon)
    assert (left + right) / 2 == pytest.approx(cx, abs=0.5), "centred under the cube"
    assert min(y for _, y in home.polygon) == pytest.approx(BAR_TOP + BAR_PADDING, abs=0.5)
    assert cy + LETTER_RADIUS * CUBE_HALF + 40 <= BAR_TOP, "under the selector and the tag"
