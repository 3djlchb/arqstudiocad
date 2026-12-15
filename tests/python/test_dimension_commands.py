"""DIMLINEAR and DIMALIGNED (ADR 0059, delivery 3a): the prompts and
options as AutoCAD's, horizontal or vertical as the cursor lies, the text
and its angle, a line or an arc picked for the two points, the preview
following the cursor, the dimensions moved, copied and exploded, and the
commands in the Annotate tab and the Dimension menu."""

import math
from collections import Counter
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QMenu
from pytestqt.qtbot import QtBot
from test_point_input import mouse, plan
from test_trim import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadArc
from arqstudiocad.dimensions import DimensionShape, rotation
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.ribbon import RibbonGroupWidget

LOCATION = (
    "Specify dimension line location [Text(T)/Angle(A)/Horizontal(H)/Vertical(V)/Rotated(R)]:"
)


def dimensions(h: Harness) -> list[int]:
    return [e.id for e in h.document.get_entities() if e.kind.startswith("DIMENSION")]


def box(h: Harness, entity_id: int) -> tuple[tuple[float, float], tuple[float, float]]:
    bounds = h.document.get_entity(entity_id).bounds
    assert bounds is not None
    r = round
    return (r(bounds.min[0], 6), r(bounds.min[1], 6)), (r(bounds.max[0], 6), r(bounds.max[1], 6))


def test_dimlinear_asks_as_autocad_and_says_the_measurement() -> None:
    h = Harness()
    h.run("DIMLINEAR")
    assert h.prompt().text == "Specify first extension line origin or <select object>:"
    h.run("0,0")
    assert h.prompt().text == "Specify second extension line origin:"
    h.run("100,30")
    assert h.prompt().text == LOCATION
    h.run("50,60")
    assert h.runner.active is None
    assert h.messages()[-1] == "Dimension text = 100"
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_LINEAR"
    assert h.document.undo_history[-1] == "DIMLINEAR"
    # Its extension lines from the points up past its line at y = 60.
    assert box(h, dim)[0] == (0.0, 0.0)
    h.run("UNDO")
    assert dimensions(h) == []


def test_beside_the_points_the_dimension_is_vertical() -> None:
    h = Harness()
    h.run("DLI", "0,0", "100,30", "150,10")
    assert h.messages()[-1] == "Dimension text = 30"
    h.run("DIMLINEAR", "0,0", "100,30", "V", "50,60")
    assert h.messages()[-1] == "Dimension text = 30", "Vertical, wherever the cursor"
    h.run("DIMLINEAR", "0,0", "100,30", "H", "150,10")
    assert h.messages()[-1] == "Dimension text = 100"


def test_rotated_text_and_angle() -> None:
    h = Harness()
    h.run("DIMLINEAR", "0,0", "30,40", "R")
    assert h.prompt().text == "Specify angle of dimension line <0>:"
    h.run("45")
    assert h.prompt().text == LOCATION, "back to the location"
    h.run("T")
    assert h.prompt().text == "Enter dimension text:"
    h.run("<> mm", "A")
    assert h.prompt().text == "Specify angle of dimension text:"
    h.run("30", "0,60")
    # (30 + 40) / √2 = 49.497…, as ISO-25 writes it.
    assert h.messages()[-1] == "Dimension text = 49,5 mm"


def test_dimaligned_measures_along_the_points() -> None:
    h = Harness()
    h.run("DIMALIGNED", "0,0", "30,40")
    assert h.prompt().text == "Specify dimension line location [Text(T)/Angle(A)]:"
    h.run("-10,20")
    assert h.messages()[-1] == "Dimension text = 50"
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_ALIGNED"
    assert h.document.undo_history[-1] == "DIMALIGNED"


def test_enter_picks_a_line_or_an_arc() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((200.0, 0.0), 5.0)
    line = h.line((0.0, 0.0), (40.0, 0.0))
    arc, _ = h.document.add_geometry(CadArc((100.0, 0.0), 10.0, 0.0, math.pi))
    h.run("DIMLINEAR", "")
    assert h.prompt().text == "Select object to dimension:"
    h.runner.answer_entity(circle, (205.0, 0.0))
    assert h.messages()[-1] == "Select a line or an arc."
    h.runner.answer_entity(line, (20.0, 0.0))
    h.run("20,10")
    assert h.messages()[-1] == "Dimension text = 40"
    h.run("DIMLINEAR", "")
    h.runner.answer_entity(arc, (100.0, 10.0))
    h.run("100,-15")
    assert h.messages()[-1] == "Dimension text = 20"


def test_the_same_point_twice_makes_nothing() -> None:
    h = Harness()
    h.run("DIMLINEAR", "5,5", "5,5")
    assert h.messages()[-1] == "The two points must differ."
    # Across the direction asked for: no measurement, refused by the core.
    h.run("DIMLINEAR", "0,0", "0,10", "H", "5,5")
    assert h.messages()[-1].startswith("That dimension cannot be made:")
    assert dimensions(h) == []


def test_dimensions_refuse_other_views_before_asking() -> None:
    from test_commands import FakeUi, FakeView

    h = Harness()
    h.runner.context.ui = FakeUi(the_view=FakeView(in_plan=False))
    h.run("DIMALIGNED")
    assert h.runner.active is None
    assert h.messages()[-1] == "Use PLAN to switch to the Top view before using DIMALIGNED."


@pytest.mark.parametrize(
    ("at", "expected"),
    [
        ((50.0, 60.0), 0.0),  # above the points
        ((50.0, -20.0), 0.0),  # below
        ((150.0, 10.0), math.pi / 2.0),  # beside
        ((-30.0, 15.0), math.pi / 2.0),
        ((120.0, 80.0), 0.0),  # more above than beside
        ((150.0, 40.0), math.pi / 2.0),  # more beside than above
        ((50.0, 15.0), 0.0),  # between them: the longer side
    ],
)
def test_horizontal_or_vertical_as_the_cursor_lies(
    at: tuple[float, float], expected: float
) -> None:
    shape = DimensionShape((0.0, 0.0), (100.0, 30.0))
    assert rotation(shape, at) == expected
    fixed = DimensionShape((0.0, 0.0), (100.0, 30.0), rotation=0.5)
    assert rotation(fixed, at) == 0.5
    tall = DimensionShape((0.0, 0.0), (30.0, 100.0))
    assert rotation(tall, (15.0, 50.0)) == math.pi / 2.0, "between them: the longer side"
    aligned = DimensionShape((0.0, 0.0), (100.0, 30.0), aligned=True)
    assert rotation(aligned, at) == pytest.approx(math.atan2(30.0, 100.0))


def test_dimensions_move_copy_and_explode() -> None:
    h = Harness()
    h.run("DIMLINEAR", "0,0", "100,30", "50,60")
    (dim,) = dimensions(h)
    before = box(h, dim)
    h.run("MOVE", "L", "", "0,0", "10,5")
    assert h.document.undo_history[-1] == "MOVE"
    moved = box(h, dim)
    shifted = [before[0][0] + 10.0, before[0][1] + 5.0, before[1][0] + 10.0, before[1][1] + 5.0]
    assert [*moved[0], *moved[1]] == pytest.approx(shifted)
    h.run("COPY", "L", "", "0,0", "0,100", "")
    assert len(dimensions(h)) == 2
    h.run("EXPLODE", "L", "")
    assert h.document.undo_history[-1] == "EXPLODE"
    assert len(dimensions(h)) == 1
    kinds = {e.kind for e in h.document.get_entities()}
    assert {"LINE", "MTEXT", "SOLID", "POINT"} <= kinds


def test_the_viewport_draws_the_dimension_following_the_cursor(
    qtbot: QtBot, tmp_path: Path
) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)
    action = window.command_actions["DIMLINEAR"]
    groups = {g.group.name: g for g in window.findChildren(RibbonGroupWidget)}
    menus = {m.title(): m for m in window.menuBar().findChildren(QMenu)}
    assert action in menus["Dime&nsion"].actions()
    assert window.command_actions["DIMALIGNED"] in menus["Dime&nsion"].actions()
    assert action in [button.defaultAction() for button in groups["dimensions"].buttons]
    action.trigger()
    mouse(viewport, QEvent.Type.MouseButtonPress, (20.0, 200.0))
    mouse(viewport, QEvent.Type.MouseButtonPress, (300.0, 220.0))
    mouse(viewport, QEvent.Type.MouseMove, (150.0, 100.0))
    drag = viewport._dragged
    target = viewport._target
    assert drag is not None and drag.dimension is not None and target is not None
    shape = drag.dimension
    paths = viewport.view.dimension_outlines(
        shape.first, shape.second, target, rotation=rotation(shape, target)
    )
    # Its extension lines, its line, its arrowheads and its text's letters,
    # each drawn as a stroke.
    assert len(paths) > 5
    shown = Counter(len(i.points) for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not Counter(len(p) for p in paths) - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, (150.0, 100.0))
    document = window.session.active
    assert document is not None and document.undo_history[-1] == "DIMLINEAR"
    window.change_language("es")
    assert action.text() == "&Lineal"
    assert menus["Dime&nsion"].title() == "A&cotar"
    assert groups["dimensions"].title.text() == "Cotas"


def test_the_commands_take_autocads_spanish_names() -> None:
    # As Autodesk's Spanish help names them (maintainer, 2026-12-15).
    h = Harness()
    set_language("es")
    for typed, name in (("ACOLINEAL", "DIMLINEAR"), ("ACOALINEADA", "DIMALIGNED")):
        found = h.runner.registry.find(typed)
        assert found is not None and found.name == name
    h.run("ACOLINEAL", "0,0", "100,0", "50,10")
    assert h.document.undo_history[-1] == "DIMLINEAR"
