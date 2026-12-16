"""Tiled viewports' commands and ribbon (ADR 0052, delivery 3): -VPORTS
divides the current viewport, keeps it alone or joins two; the View tab's
3D Views opens the current viewport's view panel and Model Viewports the
twelve layouts and Join (the View tab approved on the canvas, 2026-12-11);
a tiled viewport too short for the navigation bar under the cube shows it
beside the cube."""

import pytest
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QToolButton, QWidget
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import harness
from test_view_cube import TOP_AXES
from test_viewports_window import click, opened

from arqstudiocad.core import CadDocument
from arqstudiocad.ui.ribbon import RibbonGroupWidget
from arqstudiocad.ui.view_cube import (
    BAR_HEIGHT,
    BAR_TOP,
    CUBE_BOX,
    CUBE_RIGHT,
    CUBE_TOP,
    State,
    bar_corner,
    controls,
)
from arqstudiocad.ui.viewport_menus import LayoutsPanel, ViewPanel, layout_of

Tile = tuple[float, float, float, float]


def tiles(document: CadDocument) -> list[Tile]:
    return sorted((*low, *high) for _, low, high in document.viewports)


# -VPORTS


def test_vports_asks_autocad_s_options_three_right_by_default() -> None:
    h = harness()
    document = h.session.new_document()
    h.run("-VPORTS")
    assert h.prompts()[-1] == "Enter an option [Join(J)/SIngle(SI)/2/3/4] <3>:"
    h.run("")
    assert h.prompts()[-1] == (
        "Enter a configuration option [Horizontal(H)/Vertical(V)/Above(A)/Below(B)/"
        "Left(L)/Right(R)] <R>:"
    )
    h.run("")
    assert layout_of(tiles(document)) == "three-right"
    assert h.runner.active is None
    assert document.is_modified, "no undo step, but modified, as AutoCAD"


def test_two_three_and_four_divide_the_current_viewport() -> None:
    h = harness()
    document = h.session.new_document()
    h.run("-VPORTS", "2", "")
    assert tiles(document) == [(0.0, 0.0, 0.5, 1.0), (0.5, 0.0, 1.0, 1.0)], "vertical"
    current = document.current_viewport
    (low, high) = next((lo, hi) for v, lo, hi in document.viewports if v == current)
    h.run("-VPORTS", "4")
    assert len(document.viewports) == 5, "the other half kept"
    inside = [
        (lo, hi)
        for _, lo, hi in document.viewports
        if low[0] <= lo[0] and hi[0] <= high[0] and low[1] <= lo[1] and hi[1] <= high[1]
    ]
    assert len(inside) == 4, "the current one divided in four"
    h.run("-VPORTS", "SI")
    assert tiles(document) == [(0.0, 0.0, 1.0, 1.0)]
    h.run("-VPORTS", "2", "H")
    assert tiles(document) == [(0.0, 0.0, 1.0, 0.5), (0.0, 0.5, 1.0, 1.0)]


@pytest.mark.parametrize(
    ("key", "layout"),
    [
        ("H", "three-horizontal"),
        ("V", "three-vertical"),
        ("A", "three-above"),
        ("B", "three-below"),
        ("L", "three-left"),
        ("R", "three-right"),
    ],
)
def test_each_three_option_is_its_layout(key: str, layout: str) -> None:
    h = harness()
    document = h.session.new_document()
    h.run("-VPORTS", "3", key)
    assert layout_of(tiles(document)) == layout


def test_join_merges_the_dominant_and_another() -> None:
    h = harness()
    document = h.session.new_document()
    h.session.apply_viewport_layout(document, "two-vertical")
    dominant = document.current_viewport
    other = next(v for v, _, _ in document.viewports if v != dominant)
    h.run("-VPORTS", "J")
    assert h.prompts()[-1] == "Select dominant viewport <current viewport>:"
    h.run("")  # Enter: the current one
    assert h.prompts()[-1] == "Select viewport to join:"
    h.session.set_current_viewport(document, other)  # a click in it
    h.run("10,10")
    assert tiles(document) == [(0.0, 0.0, 1.0, 1.0)]
    assert document.current_viewport == dominant, "the dominant one stays"


def test_join_refuses_the_same_one_and_one_not_beside_it() -> None:
    h = harness()
    document = h.session.new_document()
    h.session.apply_viewport_layout(document, "four-equal")
    h.run("-VPORTS", "J", "", "10,10")
    assert h.messages()[-1] == "Select another viewport to join."
    assert len(document.viewports) == 4 and h.runner.active is None
    first = document.current_viewport
    low = next(lo for v, lo, _ in document.viewports if v == first)
    # The one across the corner: it shares no side with the current one.
    corner = next(v for v, lo, _ in document.viewports if lo[0] != low[0] and lo[1] != low[1])
    h.run("-VPORTS", "J", "")
    h.session.set_current_viewport(document, corner)
    h.run("10,10")
    assert h.messages()[-1] == ("The viewports do not share a whole side: they cannot be joined.")
    assert len(document.viewports) == 4, "nothing changed"


# The ribbon


def groups(window: QWidget) -> dict[str, RibbonGroupWidget]:
    return {g.group.name: g for g in ribbon_groups(window)}


def test_the_view_tab_has_model_viewports_with_the_layouts_and_join(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    group = groups(window)["viewports"]
    assert group.title.text() == "Viewports", "named Viewports (maintainer, 2026-12-14)"
    layouts, join = group.buttons
    assert layouts.toolTip() == "Viewports"
    assert not layouts.icon().isNull() and not join.icon().isNull()
    assert layouts.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup
    panel = layouts.menu()
    assert isinstance(panel, LayoutsPanel)
    panel.aboutToShow.emit()
    assert panel.buttons["single"].isChecked()
    panel.buttons["three-left"].click()
    assert layout_of(tiles(document)) == "three-left", "replaces every viewport"
    assert len(space.pane_list()) == 3
    panel.aboutToShow.emit()
    checked = [name for name, b in panel.buttons.items() if b.isChecked()]
    assert checked == ["three-left"], "the layout shown, checked again"
    assert join.defaultAction() is window.command_actions["-VPORTS J"]
    assert group.actions_shown() == [window.command_actions["-VPORTS J"]]


def test_join_from_the_ribbon_picks_viewports_with_a_click(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "two-vertical")
    first, second = space.pane_list()
    groups(window)["viewports"].buttons[1].click()
    assert window.runner.active == "-VPORTS"
    window.command_window.enter()  # the current one, dominant
    click(second, (40, 40))  # not current: the click picks it
    assert space.pane_list() == [first], "joined, the dominant kept"
    assert window.runner.active is None


def test_3d_views_opens_the_current_viewport_s_view_panel(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "two-vertical")
    first, second = space.pane_list()
    (button,) = groups(window)["views"].buttons
    assert button.toolTip() == "3D Views" and not button.icon().isNull()
    panel = button.menu()
    assert isinstance(panel, ViewPanel)
    click(second, (40, 40))
    second.set_view("front")
    panel.aboutToShow.emit()
    assert panel.buttons["front"].isChecked() and not panel.buttons["top"].isChecked()
    panel.buttons["swiso"].click()
    assert second.view_name == "swiso", "the current viewport's view"
    assert first.view_name == "top", "the other keeps its own"
    panel.aboutToShow.emit()
    assert panel.buttons["swiso"].isChecked(), "built again for it"
    click(first, (40, 40))
    panel.aboutToShow.emit()
    assert panel.buttons["top"].isChecked(), "the one made current now"
    panel.buttons["neiso"].click()
    assert (first.view_name, second.view_name) == ("neiso", "swiso")


def test_the_ribbon_panels_wait_for_a_drawing(qtbot: QtBot) -> None:
    window, document, _ = opened(qtbot)
    window.session.close(document)
    for name in ("views", "viewports"):
        panel = groups(window)[name].buttons[0].menu()
        assert panel is not None
        panel.aboutToShow.emit()
        assert not panel.isEnabled(), name


# The navigation bar in a short tiled viewport


def test_the_bar_goes_beside_the_cube_when_it_does_not_fit_under() -> None:
    width = 800
    under = bar_corner(width, 0)
    assert under[1] == BAR_TOP
    assert bar_corner(width, int(BAR_TOP + BAR_HEIGHT + 8)) == under, "just fits"
    left, top = bar_corner(width, int(BAR_TOP + BAR_HEIGHT))
    assert top == CUBE_TOP
    assert left + 34 + 8 == pytest.approx(width - CUBE_RIGHT - CUBE_BOX), "left of the cube"
    state = State(800, TOP_AXES, "top", "dark", 1.0, (33, 33, 33), height=200)
    home = next(h for h in controls(state, QFont()).hits if h.target == ("home", None))
    assert min(y for _, y in home.polygon) == pytest.approx(CUBE_TOP + 2, abs=0.5)
    assert max(x for x, _ in home.polygon) < width - CUBE_RIGHT - CUBE_BOX


def test_a_short_tiled_viewport_shows_the_bar_beside_the_cube(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.resize(1100, 560)
    window.session.apply_viewport_layout(document, "three-horizontal")
    current = space.current
    assert current.height() < BAR_TOP + BAR_HEIGHT + 8
    state = current._navigation()
    home = next(h for h in state.hits if h.target == ("home", None))
    assert min(y for _, y in home.polygon) < BAR_TOP, "beside the cube, not under"
    window.session.apply_viewport_layout(document, "single")
    (alone,) = space.pane_list()
    home = next(h for h in alone._navigation().hits if h.target == ("home", None))
    assert min(y for _, y in home.polygon) == pytest.approx(BAR_TOP + 2, abs=0.5)
