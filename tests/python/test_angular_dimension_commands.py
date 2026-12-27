"""DIMANGULAR (ADR 0059 delivery 6b): AutoCAD's prompts and options, an
arc, a circle, two lines or three points measured, the sector the cursor
is in unless Quadrant fixed it, the dimension associative to what was
picked, the measurement said when it is made, the preview following the
cursor, and the command in the Annotate tab, the Dimension menu and by
AutoCAD's Spanish name."""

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

from arqstudiocad.core import CadArc, CadCircle, CadEllipse, CadLine
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke

SELECT = "Select arc, circle, line, or <specify vertex>:"
LOCATION = "Specify dimension arc line location [Text(T)/Angle(A)/Quadrant(Q)]:"


def dimensions(h: Harness) -> list[int]:
    return [e.id for e in h.document.get_entities() if e.kind.startswith("DIMENSION")]


def measured(h: Harness, dim: int) -> tuple[float, bool]:
    """Its angle, degrees, and whether it is associative."""
    found = h.document.dimension(dim)
    assert found is not None
    return round(math.degrees(found.measurement), 6), found.associative


def test_two_lines_measure_the_sector_pointed_at_and_follow_them() -> None:
    h = Harness()
    first = h.line((0.0, 0.0), (10.0, 0.0))
    second = h.line((0.0, 0.0), (10.0, 10.0))
    h.run("DIMANGULAR")
    assert h.prompt().text == SELECT
    h.runner.answer_entity(first, (5.0, 0.0))
    assert h.prompt().text == "Select second line:"
    h.runner.answer_entity(first, (6.0, 0.0))
    assert h.messages()[-1] == "Select another line."
    h.runner.answer_entity(second, (5.0, 5.0))
    assert h.prompt().text == LOCATION
    h.run("-8,3")  # beside the angle: its supplement
    assert h.runner.active is None
    assert h.messages()[-1] == "Dimension text = 135°"
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_ANGULAR_2LINE"
    assert h.document.undo_history[-1] == "DIMANGULAR"
    assert measured(h, dim) == (135.0, True), "to its lines, from the start"
    h.document.set_entity_geometry(second, CadLine((0.0, 0.0), (0.0, 10.0)))
    assert measured(h, dim) == (90.0, True)
    h.run("UNDO", "UNDO")
    assert dimensions(h) == []


def test_an_arc_by_its_center_and_ends_with_text_and_angle() -> None:
    h = Harness()
    arc, _ = h.document.add_geometry(CadArc((0.0, 0.0), 10.0, 0.0, math.pi / 2.0))
    h.run("DAN")
    h.runner.answer_entity(arc, (7.0, 7.0))
    h.run("T")
    assert h.prompt().text == "Enter dimension text:"
    h.run("<> deg", "A")
    assert h.prompt().text == "Specify angle of dimension text:"
    h.run("30", "12,12")
    assert h.runner.active is None
    (dim,) = dimensions(h)
    assert h.document.get_entity(dim).kind == "DIMENSION_ANGULAR_3POINT"
    found = h.document.dimension(dim)
    assert found is not None and found.text == "<> deg"
    assert measured(h, dim) == (90.0, True)
    h.document.set_entity_geometry(arc, CadArc((0.0, 0.0), 10.0, 0.0, math.pi))
    assert measured(h, dim) == (180.0, True), "its ends followed"


def test_a_circle_by_its_center_the_point_picked_and_a_second() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((0.0, 0.0), 10.0)
    h.run("DIMANGULAR")
    h.runner.answer_entity(circle, (10.0, 0.0))
    assert h.prompt().text == "Specify second angle endpoint:"
    h.run("0,10", "20,20")
    (dim,) = dimensions(h)
    assert measured(h, dim) == (90.0, True), "by its center"
    # Moved and made larger: the points on it with it, the angle the same.
    h.document.set_entity_geometry(circle, CadCircle((7.0, 3.0), 25.0))
    assert measured(h, dim) == (90.0, True), "the points on it followed"


def test_a_circle_picked_beside_its_line_and_a_second_point_off_it() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((0.0, 0.0), 10.0)
    h.run("DIMANGULAR")
    h.runner.answer_entity(circle, (10.4, 0.0))  # as near as the pick box is
    h.run("0,15", "20,20")  # off the circle: free
    (dim,) = dimensions(h)
    grips = [g.point for g in h.document.grips([dim])]
    ends = {(round(x, 6), round(y, 6)) for x, y in grips}
    assert (10.0, 0.0) in ends, "on the circle, not where it was picked"
    h.document.set_entity_geometry(circle, CadCircle((5.0, 0.0), 10.0))
    turned = round(math.degrees(math.atan2(15.0, -5.0)), 6)
    assert measured(h, dim) == (turned, True), "the second point where it was typed"


def test_a_circle_and_the_end_of_a_line_on_it() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((0.0, 0.0), 10.0)
    line = h.line((0.0, 10.0), (0.0, 30.0))
    h.run("DIMANGULAR")
    h.runner.answer_entity(circle, (10.0, 0.0))
    h.runner.answer_point((0.0, 10.0), "END")
    h.run("20,20")
    (dim,) = dimensions(h)
    h.document.set_entity_geometry(line, CadLine((10.0, 10.0), (10.0, 30.0)))
    assert measured(h, dim) == (45.0, True), "it follows the line it was picked by"


def test_a_quadrant_of_the_circle_follows_the_circle() -> None:
    h = Harness()
    circle, _ = h.document.add_circle((0.0, 0.0), 10.0)
    h.run("DIMANGULAR")
    h.runner.answer_entity(circle, (10.0, 0.0))
    h.runner.answer_point((-10.0, 0.0), "QUA")
    h.run("0,20")
    (dim,) = dimensions(h)
    h.document.set_entity_geometry(circle, CadCircle((0.0, 50.0), 10.0))
    assert measured(h, dim) == (180.0, True)


def test_three_points_each_by_its_snap_and_the_quadrant() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (10.0, 0.0))
    h.run("DIMANGULAR", "")
    assert h.prompt().text == "Specify angle vertex:"
    h.runner.answer_point((0.0, 0.0), "END")
    assert h.prompt().text == "Specify first angle endpoint:"
    h.runner.answer_point((10.0, 0.0), "END")
    assert h.prompt().text == "Specify second angle endpoint:"
    h.run("0,10")  # typed: on no object
    h.run("Q")
    assert h.prompt().text == "Specify quadrant:"
    h.run("1,1")
    assert h.prompt().text == LOCATION
    h.run("-8,0")  # outside: the text there, the quarter still measured
    (dim,) = dimensions(h)
    assert measured(h, dim) == (90.0, True)
    found = h.document.dimension(dim)
    assert found is not None and found.text_position == (-8.0, 0.0)
    # The line moved along: the vertex with it, the second point typed
    # where it was.
    h.document.set_entity_geometry(line, CadLine((2.0, 0.0), (12.0, 0.0)))
    turned = round(math.degrees(math.atan2(10.0, -2.0)), 6)
    assert measured(h, dim) == (turned, True), "its vertex and first point followed"


def test_what_makes_no_angle_is_refused_and_others_asked_again() -> None:
    h = Harness()
    first = h.line((0.0, 0.0), (10.0, 0.0))
    second = h.line((0.0, 5.0), (10.0, 5.0))
    other, _ = h.document.add_geometry(CadEllipse((50.0, 50.0), (4.0, 0.0), 0.5, 0.0, math.tau))
    h.run("DIMANGULAR")
    h.runner.answer_entity(other, (54.0, 50.0))
    assert h.messages()[-1] == "Select an arc, a circle or a line."
    assert h.prompt().text == SELECT
    h.runner.answer_entity(first, (5.0, 0.0))
    h.runner.answer_entity(second, (5.0, 5.0))
    h.run("5,2")
    assert h.messages()[-1].startswith("That dimension cannot be made:")
    assert dimensions(h) == []


def test_dimassoc_one_makes_it_free() -> None:
    h = Harness()
    first = h.line((0.0, 0.0), (10.0, 0.0))
    second = h.line((0.0, 0.0), (0.0, 10.0))
    h.run("DIMASSOC", "1", "DIMANGULAR")
    h.runner.answer_entity(first, (5.0, 0.0))
    h.runner.answer_entity(second, (0.0, 5.0))
    h.run("5,5")
    (dim,) = dimensions(h)
    assert measured(h, dim) == (90.0, False)


def test_the_viewport_draws_the_angle_following_the_cursor(qtbot: QtBot, tmp_path: Path) -> None:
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
    arc, _ = document.add_geometry(CadArc((0.0, 0.0), 40.0, 0.0, math.pi / 2.0))
    menus = {m.title(): m for m in window.menuBar().findChildren(QMenu)}
    groups = {g.group.name: g for g in ribbon_groups(window)}
    buttons = groups["dimensions"].actions_shown()
    assert window.command_actions["DIMANGULAR"] in menus["Dime&nsion"].actions()
    assert window.command_actions["DIMANGULAR"] in buttons
    window.command_actions["DIMANGULAR"].trigger()
    window.runner.answer_entity(arc, (28.0, 28.0))
    mouse(viewport, QEvent.Type.MouseMove, (600.0, 150.0))
    drag, target = viewport._dragged, viewport._target
    assert drag is not None and drag.kind == "angular_dimension" and target is not None
    assert drag.angular is not None and not drag.angular.lines
    paths = viewport.view.angular_dimension_outlines(drag.angular.points, target)
    # Its arc, its extension lines, its arrowheads and its text's letters.
    assert len(paths) > 3
    shown = Counter(len(i.points) for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not Counter(len(p) for p in paths) - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, (600.0, 150.0))
    assert document.undo_history[-1] == "DIMANGULAR"
    window.change_language("es")
    assert window.command_actions["DIMANGULAR"].text() == "A&ngular"


def test_the_command_takes_autocads_spanish_name() -> None:
    h = Harness()
    set_language("es")
    found = h.runner.registry.find("ACOANGULO")
    assert found is not None and found.name == "DIMANGULAR"
