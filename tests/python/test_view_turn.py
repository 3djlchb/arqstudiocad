"""Views from any direction and the animated change of view (ADR 0050
delivery 5a): the core sees the model from a free direction, Z up, kept in
the drawing and opened on; turning only projects what the scene keeps in
space; the cube's edges and bottom corners turn to theirs; a view none of
the presets shows the custom view tag and "Custom" with the custom mark in
the view bracket; a click on the cube or Home turns the view over a third
of a second, or at once when a step is too slow."""

import dataclasses
import math
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from arqstudiocad.core import CadApplication, CadView
from arqstudiocad.i18n import SOURCE_LANGUAGE, set_language
from arqstudiocad.ui import viewport as viewport_module
from arqstudiocad.ui.overlay import Picture, Polygon, Stroke
from arqstudiocad.ui.view_cube import (
    CUBE_HALF,
    EDGE_ZONE,
    HOVER_ALPHA,
    ORANGE,
    TAG_TOP,
    State,
    controls,
    cube_center,
    hit,
)
from arqstudiocad.ui.view_turn import ease, same, turned, unit
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.ui.viewport_menus import bracket_words, view_title

WIDTH = 800
NONE = Qt.KeyboardModifier.NoModifier
H = 0.5**0.5


def close(a: tuple[float, ...], b: tuple[float, ...], tolerance: float = 1e-9) -> bool:
    return all(abs(x - y) < tolerance for x, y in zip(a, b, strict=True))


# The turn's geometry


def test_a_turn_follows_the_great_circle_at_an_even_pace() -> None:
    top, front = (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)
    assert turned(top, front, 0.0, (0, 1, 0)) == top
    assert turned(top, front, 1.0, (0, 1, 0)) == front
    assert close(turned(top, front, 0.5, (0, 1, 0)), (0.0, -H, H)), "half way: 45°"
    third = turned(top, front, 1 / 3, (0, 1, 0))
    assert close(third, (0.0, -math.sin(math.pi / 6), math.cos(math.pi / 6)))
    assert math.isclose(sum(c * c for c in third), 1.0), "always of length one"


def test_between_opposite_directions_it_turns_about_the_screens_up() -> None:
    front, back = (0.0, -1.0, 0.0), (0.0, 1.0, 0.0)
    middle = turned(front, back, 0.5, (0.0, 0.0, 1.0))
    assert close(tuple(abs(c) for c in middle), (1.0, 0.0, 0.0)), "round Z, by a side"
    # An axis not square to the start is made so.
    middle = turned(front, back, 0.5, (0.0, -0.5, 1.0))
    assert abs(middle[2]) < 1e-9 and abs(middle[1]) < 1e-9


def test_ease_same_and_unit() -> None:
    assert (ease(0), ease(0.5), ease(1), ease(2)) == (0, 0.5, 1, 1)
    assert ease(0.1) < 0.1 and ease(0.9) > 0.9, "slow at both ends"
    assert same((0, 0, 1), (0, 0, 1)) and not same((0, 0, 1), (0, H, H))
    assert close(unit((0, 3, 4)), (0, 0.6, 0.8))
    with pytest.raises(ValueError, match="no direction"):
        unit((0, 0, 0))


# The core's views from any direction


def drawing() -> Any:
    document = CadApplication().create_document("libre")
    document.add_line((0, 0), (100, 0))
    document.add_line((0, 0), (0, 60))
    document.add_circle((50, 30), 20)
    return document


def test_a_view_from_any_direction_is_custom_and_kept(tmp_path: Path) -> None:
    document = drawing()
    view = CadView(document, 400, 300)
    steps = list(document.undo_history)
    assert view.view_direction == (0.0, 0.0, 1.0) and not view.keeps_space
    view.see_from((0, -2, 2))
    assert view.view == "custom" and close(view.view_direction, (0, -H, H))
    assert view.keeps_space, "the polylines in space, for the next turn"
    view.see_from((1, 1, 1))
    assert view.view == "neiso", "a preset's direction is the preset"
    with pytest.raises(ValueError, match="no view direction"):
        view.see_from((0, 0, 0))
    with pytest.raises(ValueError, match="unknown view"):
        view.view = "custom"
    view.see_from((0.3, -0.8, 0.5))
    assert list(document.undo_history) == steps, "no edit"
    path = tmp_path / "libre.dwg"
    document.save(path)
    reopened = CadView(CadApplication().open_document(path), 400, 300)
    assert reopened.view == "custom", "opened on it, as AutoCAD keeps it"
    assert close(reopened.view_direction, unit((0.3, -0.8, 0.5)))


def test_a_turn_keeps_the_point_at_the_screens_center_and_the_zoom() -> None:
    view = CadView(drawing(), 400, 300)
    view.see_from((-1, -1, 1))
    view.zoom_at(300, 100, 3.0)
    middle = view.to_world(200, 150)
    right, up = _axes(view)
    point = tuple(middle[0] * r + middle[1] * u for r, u in zip(right, up, strict=True))
    scale = view.scale
    view.turn((0.2, -0.9, 0.4))
    assert view.view == "custom" and view.scale == pytest.approx(scale)
    right, up = _axes(view)
    seen = view.to_world(200, 150)
    along = (
        sum(p * r for p, r in zip(point, right, strict=True)),
        sum(p * u for p, u in zip(point, up, strict=True)),
    )
    assert close(seen, along, 1e-6), "the same point of space at the center"


def _axes(view: CadView) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """The screen's right and up in the world, from the projected axes."""
    _, axes = view.world_axes
    right = tuple(x for x, _ in axes)
    up = tuple(-y for _, y in axes)
    return right, up


def test_a_turn_keeps_nothing_until_keep_view(tmp_path: Path) -> None:
    document = drawing()
    view = CadView(document, 400, 300)
    view.see_from((-1, -1, 1))
    path = tmp_path / "giro.dxf"
    view.turn((0.2, -0.9, 0.4))
    document.save(path)
    assert CadView(CadApplication().open_document(path), 400, 300).view == "swiso"
    view.keep_view()
    document.save(path)
    assert CadView(CadApplication().open_document(path), 400, 300).view == "custom"


# The cube


TOP_AXES = ((1.0, 0.0), (0.0, -1.0), (0.0, 0.0))


def state(**changes: Any) -> State:
    base = State(
        width=WIDTH,
        axes=TOP_AXES,
        view="top",
        theme="dark",
        ratio=1.0,
        background=(33, 40, 48),
        bar=False,
    )
    return dataclasses.replace(base, **changes)


def on_top(a: float, b: float) -> tuple[float, float]:
    """A point of the top face seen in plan, in half sides from its
    middle: ``a`` east, ``b`` north."""
    cx, cy = cube_center(WIDTH)
    return (cx + a * CUBE_HALF, cy - b * CUBE_HALF)


def test_a_faces_sides_and_corners_turn_to_their_edges_and_corners(qtbot: QtBot) -> None:
    drawn = controls(state(), QFont())
    inside = 1 - EDGE_ZONE / 2
    for at, target in [
        ((0, 0), ("view", "top")),
        ((0, -inside), ("look", (0, -1, 1))),
        ((inside, 0), ("look", (1, 0, 1))),
        ((0, inside), ("look", (0, 1, 1))),
        ((-inside, inside), ("view", "nwiso")),
        ((inside, -inside), ("view", "seiso")),
    ]:
        found = hit(drawn.hits, on_top(*at))
        assert found is not None and found.target == target, (at, found)
    # Inside the middle zone, by a little: still the face.
    found = hit(drawn.hits, on_top(0, -(1 - EDGE_ZONE) + 0.05))
    assert found is not None and found.target == ("view", "top")


def test_from_below_the_bottom_corners_turn_to_theirs(qtbot: QtBot) -> None:
    viewport = Viewport(CadApplication().create_document("abajo"))
    viewport.view.see_from((1, 1, -1))
    axes = tuple((x, y) for x, y in viewport.view.world_axes[1])
    drawn = controls(state(axes=axes, view="custom"), QFont())
    cx, cy = cube_center(WIDTH)
    found = hit(drawn.hits, (cx, cy))
    assert found is not None and found.target == ("look", (1, 1, -1)), "its own corner"


def test_a_hovered_edge_lights_its_zone_on_both_faces(qtbot: QtBot) -> None:
    viewport = Viewport(CadApplication().create_document("arista"))
    viewport.view.see_from((-1, -1, 1))
    axes = tuple((x, y) for x, y in viewport.view.world_axes[1])
    lit = [
        i
        for i in controls(state(axes=axes, view="swiso", hover=("look", (0, -1, 1))), QFont()).items
        if isinstance(i, Polygon) and i.color == (*ORANGE, HOVER_ALPHA)
    ]
    assert len(lit) == 2, "on the top face and on the front"


def tag(drawn: Any) -> list[Stroke]:
    return [
        i
        for i in drawn.items
        if isinstance(i, Stroke)
        and i.color == (*ORANGE, 255)
        and min(y for _, y in i.points) > TAG_TOP
    ]


def test_a_custom_view_shows_its_tag_and_mark(qtbot: QtBot) -> None:
    assert tag(controls(state(), QFont())) == [], "a preset: no tag"
    custom = controls(state(view="custom"), QFont())
    (pill,) = tag(custom)
    assert min(y for _, y in pill.points) < TAG_TOP + 24, "in the row kept for it"
    pictures = [i for i in custom.items if isinstance(i, Picture) and i.at[1] > TAG_TOP]
    assert len(pictures) >= 2, "the mark and the words"
    words = bracket_words("custom", "2dwireframe")
    assert words[1] == "[Custom · Parallel]" and view_title("custom") == "Custom"
    brackets = state(view="custom", cube=False, brackets=words)
    marks = [
        i for i in controls(brackets, QFont()).items if isinstance(i, Picture) and i.across[0] == 16
    ]
    assert len(marks) == 1, "the mark before Custom"
    preset = state(cube=False, brackets=bracket_words("top", "2dwireframe"))
    assert not [
        i for i in controls(preset, QFont()).items if isinstance(i, Picture) and i.across[0] == 16
    ]
    set_language("es")
    try:
        assert bracket_words("custom", "2dwireframe")[1] == "[Personalizada · Paralela]"
    finally:
        set_language(SOURCE_LANGUAGE)


# The animated turn


def shown(qtbot: QtBot) -> Viewport:
    viewport = Viewport(drawing())
    qtbot.addWidget(viewport)
    viewport.resize(WIDTH, 500)
    viewport.show()
    qtbot.waitExposed(viewport)
    return viewport


def test_a_click_on_an_edge_turns_there_over_a_third_of_a_second(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    changed: list[str] = []
    viewport.view_changed.connect(changed.append)
    seen: list[tuple[float, float, float]] = []
    QTest.mouseClick(
        viewport,
        Qt.MouseButton.LeftButton,
        NONE,
        QPointF(*on_top(0, -(1 - EDGE_ZONE / 2))).toPoint(),
    )
    assert viewport.turning and changed == [], "under way"

    def ended() -> bool:
        seen.append(viewport.view.view_direction)
        return not viewport.turning

    qtbot.waitUntil(ended)
    assert viewport.view_name == "custom" and close(viewport.view.view_direction, (0, -H, H))
    between = [d for d in seen if not close(d, (0, 0, 1)) and not close(d, (0, -H, H))]
    assert between, "seen on the way"
    assert changed == ["custom"], "said once, at the end"


def test_a_click_on_a_compass_letter_turns_to_its_view(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    cx, cy = cube_center(WIDTH)
    south = QPointF(cx, cy + 2.2 * CUBE_HALF).toPoint()
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, NONE, south)
    assert viewport.turning, "animated, not at once"
    qtbot.waitUntil(lambda: not viewport.turning)
    assert viewport.view_name == "front"


def test_a_step_too_slow_ends_the_turn_at_once(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    viewport = shown(qtbot)
    monkeypatch.setattr(viewport_module, "SLOW_STEP", -1.0)
    viewport.turn_to((1, -1, 1))
    assert viewport.turning
    viewport._turn_step()
    assert not viewport.turning, "ended at the first step"
    assert viewport.view_name == "seiso"


def test_a_command_or_a_new_turn_stops_the_one_under_way(qtbot: QtBot) -> None:
    viewport = shown(qtbot)
    viewport.turn_to((1, -1, 1))
    viewport.set_view("front")
    assert not viewport.turning and viewport.view_name == "front"
    viewport.turn_to((-1, -1, 1))
    viewport.turn_to((0, 0, 1))
    qtbot.waitUntil(lambda: not viewport.turning)
    assert viewport.view_name == "top", "the last asked"
    viewport.animate_turns = False
    viewport.turn_to((0, -1, 1))
    assert not viewport.turning and viewport.view_name == "custom", "at once"
