"""DIMRADIUS, DIMDIAMETER and DIMCENTER (ADR 0059 delivery 5b): the
prompts and options as AutoCAD's, the measurement said before the text is
placed, the dimension associative to its arc or circle, the preview
following the cursor, the center mark, and the commands in the Annotate
tab, the Dimension menu and by AutoCAD's Spanish names."""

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

from arqstudiocad.core import CadArc, CadLine
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke

LOCATION = "Specify dimension line location [Text(T)/Angle(A)]:"


def dimensions(h: Harness) -> list[int]:
    return [e.id for e in h.document.get_entities() if e.kind.startswith("DIMENSION")]


def associative(h: Harness, dim: int) -> bool:
    found = h.document.dimension(dim)
    assert found is not None
    return found.associative


def lines(h: Harness) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    found = []
    for e in h.document.get_entities():
        if isinstance(e.geometry, CadLine):
            (ax, ay), (bx, by) = e.geometry.start, e.geometry.end
            found.append(((round(ax, 6), round(ay, 6)), (round(bx, 6), round(by, 6))))
    return found


def test_dimradius_asks_as_autocad_and_says_the_measurement_first() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((10.0, 10.0), 12.5)
    h.run("DIMRADIUS")
    assert h.prompt().text == "Select arc or circle:"
    h.runner.answer_entity(circle, (22.5, 10.0))
    # As AutoCAD, before the text is placed.
    assert h.messages()[-1] == "Dimension text = R12,5"
    assert h.prompt().text == LOCATION
    h.run("40,10")
    assert h.runner.active is None
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_RADIUS"
    assert h.document.undo_history[-1] == "DIMRADIUS"
    assert associative(h, dim), "to its circle, from the start"
    h.run("UNDO")
    assert dimensions(h) == []


def test_dimdiameter_of_an_arc_with_its_text_and_angle() -> None:
    h = Harness()
    arc, _ = h.document.add_geometry(CadArc((0.0, 0.0), 4.0, 0.0, math.pi))
    h.run("DDI")
    h.runner.answer_entity(arc, (0.0, 4.0))
    assert h.messages()[-1] == "Dimension text = \u22058"
    h.run("T")
    assert h.prompt().text == "Enter dimension text:"
    h.run("<> mm", "A")
    assert h.prompt().text == "Specify angle of dimension text:"
    h.run("30", "0,9")
    assert h.prompt() is None or h.runner.active is None
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_DIAMETER"
    assert h.document.undo_history[-1] == "DIMDIAMETER"
    # It follows its arc made larger: its far end with it.
    assert associative(h, dim)
    before = h.document.get_entity(dim).bounds
    h.document.set_entity_geometry(arc, CadArc((0.0, 0.0), 5.0, 0.0, math.pi))
    after = h.document.get_entity(dim).bounds
    assert before is not None and after is not None
    assert after.min[1] < before.min[1]


def test_what_is_not_an_arc_or_a_circle_is_asked_again() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (40.0, 0.0))
    circle, _ = h.document.add_circle((100.0, 0.0), 5.0)
    h.run("DIMRADIUS")
    h.runner.answer_entity(line, (20.0, 0.0))
    assert h.messages()[-1] == "Select an arc or a circle."
    assert h.prompt().text == "Select arc or circle:"
    h.runner.answer_entity(circle, (105.0, 0.0))
    # Its text at the center: refused by the core, nothing made.
    h.run("100,0")
    assert h.messages()[-1].startswith("That dimension cannot be made:")
    assert dimensions(h) == []


def test_dimassoc_one_makes_it_free() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((0.0, 0.0), 5.0)
    h.run("DIMASSOC", "1", "DIMRADIUS")
    h.runner.answer_entity(circle, (5.0, 0.0))
    h.run("10,0")
    (dim,) = dimensions(h)
    assert not associative(h, dim)


def test_dimcenter_marks_the_center_with_dimcen() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((10.0, 10.0), 20.0)
    before = len(h.document.get_entities())
    h.run("DIMCENTER")
    assert h.prompt().text == "Select arc or circle:"
    h.runner.answer_entity(circle, (30.0, 10.0))
    assert h.runner.active is None
    assert h.document.undo_history[-1] == "DIMCENTER"
    # ISO-25's DIMCEN, 2.5: a cross of lines, one undo step.
    assert sorted(lines(h)) == [((7.5, 10.0), (12.5, 10.0)), ((10.0, 7.5), (10.0, 12.5))]
    h.run("UNDO")
    assert len(h.document.get_entities()) == before


def test_the_viewport_draws_the_radius_following_the_cursor(qtbot: QtBot, tmp_path: Path) -> None:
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
    circle, _ = document.add_circle((0.0, 0.0), 40.0)
    menus = {m.title(): m for m in window.menuBar().findChildren(QMenu)}
    groups = {g.group.name: g for g in ribbon_groups(window)}
    buttons = [button.defaultAction() for button in groups["dimensions"].buttons]
    for name in ("DIMRADIUS", "DIMDIAMETER", "DIMCENTER"):
        assert window.command_actions[name] in menus["Dime&nsion"].actions(), name
    for name in ("DIMRADIUS", "DIMDIAMETER"):
        assert window.command_actions[name] in buttons, name
    window.command_actions["DIMRADIUS"].trigger()
    window.runner.answer_entity(circle, (40.0, 0.0))
    mouse(viewport, QEvent.Type.MouseMove, (600.0, 150.0))
    drag, target = viewport._dragged, viewport._target
    assert drag is not None and drag.kind == "radial_dimension" and target is not None
    assert drag.radial is not None and drag.radial.radius == 40.0
    paths = viewport.view.radial_dimension_outlines((0.0, 0.0), 40.0, target)
    # Its line, its arrowhead and its text's letters, each a stroke.
    assert len(paths) > 3
    shown = Counter(len(i.points) for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not Counter(len(p) for p in paths) - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, (600.0, 150.0))
    assert document.undo_history[-1] == "DIMRADIUS"
    window.change_language("es")
    assert window.command_actions["DIMRADIUS"].text() == "&Radio"
    assert window.command_actions["DIMDIAMETER"].text() == "&Diámetro"
    assert window.command_actions["DIMCENTER"].text() == "&Marca de centro"


def test_the_commands_take_autocads_spanish_names() -> None:
    # As Autodesk's Spanish help names them.
    h = Harness()
    set_language("es")
    for typed, name in (
        ("ACORADIO", "DIMRADIUS"),
        ("ACODIAMETRO", "DIMDIAMETER"),
        ("ACOCENTRO", "DIMCENTER"),
    ):
        found = h.runner.registry.find(typed)
        assert found is not None and found.name == name
