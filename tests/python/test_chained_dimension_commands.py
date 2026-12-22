"""DIMBASELINE and DIMCONTINUE (ADR 0059 deliveries 7a and 7b): AutoCAD's
prompts and options, the last linear, aligned or angular dimension made as
the base, Select taking the
extension line nearer the pick, Undo taking back the last one, the shared
point following what the base's follows, the measurement said for each,
the preview following the cursor, and the commands in the Annotate tab, the
Dimension menu and by AutoCAD's Spanish names."""

import math
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QMenu
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_point_input import mouse, plan
from test_trim import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadLine
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke

NEXT = "Specify a second extension line origin [Undo(U)/Select(S)] <S>:"


def dimensions(h: Harness) -> list[int]:
    return [e.id for e in h.document.get_entities() if e.kind.startswith("DIMENSION")]


def points(h: Harness, dim: int) -> dict[int, tuple[float, float]]:
    """Its extension line origins (0, 1) and its line's ends (2, 3)."""
    return {
        g.vertex_index: (round(g.point[0], 6), round(g.point[1], 6))
        for g in h.document.grips([dim])
        if g.vertex_index is not None and g.vertex_index < 4
    }


def linear(h: Harness, first: tuple[float, float], second: tuple[float, float], at: str) -> int:
    """A DIMLINEAR by the two points, snapped to their ends."""
    h.run("DIMLINEAR")
    h.runner.answer_point(first, "END")
    h.runner.answer_point(second, "END")
    h.run(at)
    return dimensions(h)[-1]


def test_continue_goes_on_from_the_last_dimension_on_its_line() -> None:
    h = Harness()
    wall = h.line((0.0, 0.0), (10.0, 0.0))
    other = h.line((12.0, 0.0), (30.0, 0.0))
    base = linear(h, (0.0, 0.0), (10.0, 0.0), "5,5")
    h.run("DCO")
    assert h.prompt().text == NEXT, "from the last dimension made, not asked for"
    h.run("25,0")
    assert h.messages()[-1] == "Dimension text = 15"
    assert h.prompt().text == NEXT, "until Enter"
    h.runner.answer_point((30.0, 0.0), "END")
    assert h.messages()[-1] == "Dimension text = 5", "from the one just made"
    h.run("")
    assert h.prompt().text == "Select continued dimension:"
    h.run("")
    assert h.runner.active is None
    _, first, second = dimensions(h)
    assert points(h, first) == {0: (10.0, 0.0), 1: (25.0, 0.0), 2: (10.0, 5.0), 3: (25.0, 5.0)}
    assert points(h, second)[0] == (25.0, 0.0) and points(h, second)[3] == (30.0, 5.0)
    assert h.document.undo_history[-2:] == ["DIMCONTINUE", "DIMCONTINUE"]
    # The shared point follows the base's: the wall longer moves both.
    h.document.set_entity_geometry(wall, CadLine((0.0, 0.0), (11.0, 0.0)))
    assert points(h, base)[1] == (11.0, 0.0)
    assert points(h, first)[0] == (11.0, 0.0), "the base's reference, copied"
    assert points(h, first)[1] == (25.0, 0.0), "a point typed stays"
    # The last one's second point, by its snap.
    h.document.set_entity_geometry(other, CadLine((12.0, 0.0), (35.0, 0.0)))
    assert points(h, second)[1] == (35.0, 0.0)


def test_baseline_steps_out_by_dimdli_from_the_first_point() -> None:
    h = Harness()
    h.line((0.0, 0.0), (30.0, 0.0))
    linear(h, (0.0, 0.0), (10.0, 0.0), "5,5")
    h.run("DIMBASELINE")
    h.runner.answer_point((20.0, 0.0), "END")
    h.runner.answer_point((30.0, 0.0), "END")
    h.run("", "")
    _, first, second = dimensions(h)
    assert h.document.undo_history[-1] == "DIMBASELINE"
    # DIMDLI of the metric default style, 3.75, each one further out.
    assert points(h, first) == {0: (0.0, 0.0), 1: (20.0, 0.0), 2: (0.0, 8.75), 3: (20.0, 8.75)}
    assert points(h, second)[2] == (0.0, 12.5)


def test_select_takes_the_extension_line_nearer_the_pick() -> None:
    h = Harness()
    h.line((0.0, 0.0), (30.0, 0.0))
    base = linear(h, (0.0, 0.0), (10.0, 0.0), "5,5")
    h.line((0.0, 20.0), (5.0, 20.0))  # not a dimension
    h.run("DIMCONTINUE", "S")
    assert h.prompt().text == "Select continued dimension:"
    lines = [e.id for e in h.document.get_entities() if e.kind == "LINE"]
    h.runner.answer_entity(lines[-1], (2.0, 20.0))
    assert h.messages()[-1] == "Select a linear, aligned or angular dimension."
    h.runner.answer_entity(base, (1.0, 5.0))  # nearer its first point
    assert h.prompt().text == NEXT
    h.runner.answer_point((-8.0, 0.0), None)
    h.run("", "")
    made = dimensions(h)[-1]
    assert points(h, made)[0] == (0.0, 0.0) and points(h, made)[1] == (-8.0, 0.0)
    found = h.document.dimension(made)
    assert found is not None and round(found.measurement, 6) == 8.0


def test_without_a_last_dimension_it_asks_for_one() -> None:
    h = Harness()
    h.run("DIMBASELINE")
    assert h.prompt().text == "Select base dimension:"
    h.run("")
    assert h.runner.active is None
    assert dimensions(h) == []


def test_undo_takes_back_the_last_one_and_goes_on_from_its_base() -> None:
    h = Harness()
    h.line((0.0, 0.0), (30.0, 0.0))
    linear(h, (0.0, 0.0), (10.0, 0.0), "5,5")
    h.run("DIMCONTINUE", "U")
    assert h.messages()[-1] == "Nothing to undo."
    h.runner.answer_point((20.0, 0.0), "NEA")
    h.run("U")
    assert len(dimensions(h)) == 1
    assert h.prompt().text == NEXT
    h.runner.answer_point((30.0, 0.0), "END")
    h.run("", "")
    made = dimensions(h)[-1]
    assert points(h, made)[0] == (10.0, 0.0), "from the base again"
    assert h.document.undo_history[-2:] == ["DIMLINEAR", "DIMCONTINUE"]


def test_an_aligned_base_and_dimassoc_one() -> None:
    h = Harness()
    h.run("DIMASSOC", "1", "DIMALIGNED", "0,0", "6,8", "-4,3")  # its line 5 off
    h.run("DIMCONTINUE", "12,16", "", "")
    _, made = dimensions(h)
    assert h.document.get_entity(made).kind == "DIMENSION_ALIGNED"
    assert points(h, made)[2] == (2.0, 11.0), "on the base's line"
    found = h.document.dimension(made)
    assert found is not None and not found.associative
    assert round(found.measurement, 6) == 10.0


def test_dimassoc_zero_makes_one_and_ends() -> None:
    h = Harness()
    linear(h, (0.0, 0.0), (10.0, 0.0), "5,5")
    before = len(h.document.get_entities())
    h.run("DIMASSOC", "0", "DIMCONTINUE", "20,0")
    assert h.runner.active is None, "its parts have nothing to go on from"
    assert len(h.document.get_entities()) > before
    assert len(dimensions(h)) == 1


def test_the_viewport_draws_the_next_one_following_the_cursor(qtbot: QtBot, tmp_path: Path) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)
    document = window.session.active
    assert document is not None
    menus = {m.title(): m for m in window.menuBar().findChildren(QMenu)}
    groups = {g.group.name: g for g in ribbon_groups(window)}
    buttons = [button.defaultAction() for button in groups["dimensions"].buttons]
    for name in ("DIMBASELINE", "DIMCONTINUE"):
        assert window.command_actions[name] in menus["Dime&nsion"].actions()
        assert window.command_actions[name] in buttons
    window.command_actions["DIMLINEAR"].trigger()
    for point in ("0,0", "40,0", "20,20"):
        window.runner.execute(point)
    window.command_actions["DIMCONTINUE"].trigger()
    mouse(viewport, QEvent.Type.MouseMove, (700.0, 300.0))
    drag, target = viewport._dragged, viewport._target
    assert drag is not None and drag.kind == "chained_dimension" and target is not None
    assert drag.chain is not None and drag.chain.continued and drag.chain.from_point == 1
    paths = viewport.view.chained_dimension_outlines(drag.chain.base, target, True, 1)
    # Its line, its extension lines, its arrowheads and its text's letters.
    assert len(paths) > 3
    shown = Counter(len(i.points) for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not Counter(len(p) for p in paths) - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, (700.0, 300.0))
    assert document.undo_history[-1] == "DIMCONTINUE"
    window.change_language("es")
    assert window.command_actions["DIMBASELINE"].text() == "Línea &base"
    assert window.command_actions["DIMCONTINUE"].text() == "C&ontinua"


def test_the_commands_take_autocads_spanish_names() -> None:
    h = Harness()
    set_language("es")
    for spanish, name in (("ACOLINEABASE", "DIMBASELINE"), ("ACOCONTINUA", "DIMCONTINUE")):
        found = h.runner.registry.find(spanish)
        assert found is not None and found.name == name


def angle(h: Harness, dim: int) -> float:
    """Its angle, degrees."""
    found = h.document.dimension(dim)
    assert found is not None
    return round(math.degrees(found.measurement), 6)


def test_continue_from_the_last_angle_goes_on_round_its_vertex() -> None:
    h = Harness()
    wall = h.line((0.0, 0.0), (10.0, 0.0))
    post = h.line((0.0, 0.0), (0.0, 10.0))
    h.run("DIMANGULAR")
    h.runner.answer_entity(wall, (5.0, 0.0))
    h.runner.answer_entity(post, (0.0, 5.0))
    h.run("4,4")
    h.run("DIMCONTINUE")
    assert h.prompt().text == NEXT, "from the angle just made"
    h.run("-10,10")
    assert h.messages()[-1] == "Dimension text = 45°"
    h.run("-10,0", "", "")
    _, first, second = dimensions(h)
    assert h.document.get_entity(first).kind == "DIMENSION_ANGULAR_3POINT"
    assert (angle(h, first), angle(h, second)) == (45.0, 45.0)
    found = h.document.dimension(first)
    assert found is not None and found.associative, "its vertex where the lines meet"
    assert h.document.undo_history[-2:] == ["DIMCONTINUE", "DIMCONTINUE"]
    # The post leant: the angle continued from it follows.
    h.document.set_entity_geometry(post, CadLine((0.0, 0.0), (-5.0, 10.0)))
    leant = math.degrees(math.atan2(10.0, -10.0) - math.atan2(10.0, -5.0))
    assert angle(h, first) == round(leant, 6), "from the post's end, as the base"


def test_baseline_from_a_selected_angle_by_its_nearer_side() -> None:
    h = Harness()
    h.run("DIMANGULAR", "", "0,0", "10,0", "0,10", "4,4")
    (base,) = dimensions(h)
    h.run("DIMBASELINE", "S")
    h.runner.answer_entity(base, (1.0, 7.0))  # nearer its second side
    h.run("10,-10", "", "")
    made = dimensions(h)[-1]
    assert angle(h, made) == 135.0, "from the second side, across the base"
    h.run("DIMBASELINE", "S")
    h.runner.answer_entity(base, (7.0, 1.0))  # nearer its first side
    h.run("-10,0", "", "")
    assert angle(h, dimensions(h)[-1]) == 180.0
