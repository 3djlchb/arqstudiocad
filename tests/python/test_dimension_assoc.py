"""Associative dimensions (ADR 0059 D4, deliveries 4a and 4b): DIMASSOC
as AutoCAD's system variable, one undo step, a drawing's associative
dimensions following their objects, shown as such in Properties, and
DIMLINEAR and DIMALIGNED making them from the points picked on object
snaps."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot
from test_commands import regression_drawing
from test_point_input import mouse, plan
from test_trim import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, InvalidOperationError
from arqstudiocad.ui.main_window import MainWindow

EXAMPLE = Path(__file__).resolve().parents[2] / "target/corpus/libredwg/example_2000.dwg"
#: Its linear dimensions associative to its closed polyline (0x419).
FOLLOWED = (0x467, 0x47F, 0x497, 0x4AF)
POLYLINE = 0x419


def test_dimassoc_is_asked_as_autocad_and_one_undo_step() -> None:
    h = Harness()
    assert h.document.dimension_associativity == 2, "a new drawing's"
    h.run("DIMASSOC")
    assert h.prompt().text == "Enter new value for DIMASSOC <2>:"
    h.run("1")
    assert h.document.dimension_associativity == 1
    assert h.document.undo_history[-1] == "DIMASSOC"
    h.run("DIMASSOC", "3")
    assert h.messages()[-1] == ("DIMASSOC is 0 (exploded), 1 (non-associative) or 2 (associative).")
    h.run("0")
    assert h.document.dimension_associativity == 0
    h.run("UNDO", "1")
    assert h.document.dimension_associativity == 1
    with pytest.raises(InvalidOperationError):
        h.document.set_dimension_associativity(5)
    assert h.document.dimension_associativity == 1


def test_a_drawings_associative_dimensions_follow_their_polyline() -> None:
    document = CadApplication().open_document(regression_drawing(EXAMPLE))
    for dim in FOLLOWED:
        found = document.dimension(dim)
        assert found is not None and found.associative, hex(dim)
    before = {dim: document.get_entity(dim).bounds for dim in FOLLOWED}
    document.move_entities([POLYLINE], (10.0, 20.0))
    for dim in FOLLOWED:
        was, now = before[dim], document.get_entity(dim).bounds
        assert was is not None and now is not None
        assert now.min == pytest.approx((was.min[0] + 10.0, was.min[1] + 20.0)), hex(dim)
    # Moved alone, a dimension is no longer associative, as AutoCAD's.
    document.move_entities([FOLLOWED[0]], (0.0, 50.0))
    found = document.dimension(FOLLOWED[0])
    assert found is not None and not found.associative


def test_properties_say_whether_a_dimension_is_associative(qtbot: QtBot) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.panel_for = window.show_panel
    qtbot.addWidget(window)
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    (dim,), _ = document.add_dimension((0.0, 0.0), (100.0, 0.0), (50.0, 20.0))
    window.session.select(document, [dim])
    assert dict(window.properties_panel.rows())["Associative"] == "No"


def made(h: Harness) -> int:
    (dim,) = [e.id for e in h.document.get_entities() if e.kind.startswith("DIMENSION")]
    return dim


def associative(h: Harness, dim: int) -> bool:
    found = h.document.dimension(dim)
    assert found is not None
    return found.associative


def test_points_picked_on_snaps_make_a_dimension_that_follows() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (40.0, 0.0))
    h.run("DIMALIGNED")
    h.runner.answer_point((0.0, 0.0), "END")
    h.runner.answer_point((40.0, 0.0), "END")
    h.run("20,10")
    dim = made(h)
    assert associative(h, dim)
    assert h.document.undo_history[-1] == "DIMALIGNED"
    h.document.move_entities([line], (5.0, 7.0))
    bounds = h.document.get_entity(dim).bounds
    assert bounds is not None and bounds.min == pytest.approx((5.0, 7.0))
    # Undone, the dimension and its association go together.
    h.run("UNDO", "UNDO")
    assert [e.id for e in h.document.get_entities()] == [line]


def test_typed_points_and_dimassoc_1_make_free_dimensions() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (40.0, 0.0))
    # On the line's ends, but typed: no object is named.
    h.run("DIMLINEAR", "0,0", "40,0", "20,10")
    assert not associative(h, made(h))
    h.run("ERASE", "L", "")
    # A snap typed for the next point, the point then typed: free too.
    h.run("DIMLINEAR", "END", "0,0", "END", "40,0", "20,10")
    assert not associative(h, made(h))
    h.run("ERASE", "L", "", "DIMASSOC", "1", "DIMLINEAR")
    h.runner.answer_point((0.0, 0.0), "END")
    h.runner.answer_point((40.0, 0.0), "END")
    h.run("20,10")
    assert not associative(h, made(h))
    assert h.document.get_entity(line) is not None
    # A point picked on a snap, the next typed: only the first follows.
    h.run("ERASE", "L", "", "DIMASSOC", "2", "DIMLINEAR")
    h.runner.answer_point((0.0, 0.0), "END")
    h.run("40,0", "20,10")
    dim = made(h)
    h.document.move_entities([line], (-10.0, 0.0))
    found = h.document.dimension(dim)
    assert found is not None and found.measurement == pytest.approx(50.0)


def test_a_point_on_no_object_frees_only_that_end() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (40.0, 0.0))
    h.run("DIMLINEAR")
    h.runner.answer_point((40.0, 0.0), "END")
    h.runner.answer_point((90.0, 0.0), "END")  # a snap, but no object there
    h.run("60,10")
    dim = made(h)
    assert associative(h, dim)
    h.document.move_entities([line], (-10.0, 0.0))
    found = h.document.dimension(dim)
    assert found is not None and found.measurement == pytest.approx(60.0)


def test_select_object_makes_a_dimension_of_its_ends() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (40.0, 0.0))
    h.run("DIMLINEAR", "")
    h.runner.answer_entity(line, (20.0, 0.0))
    h.run("20,10")
    dim = made(h)
    assert associative(h, dim)
    h.document.move_entities([line], (0.0, 30.0))
    bounds = h.document.get_entity(dim).bounds
    assert bounds is not None and bounds.min[1] == pytest.approx(30.0)


def test_clicks_on_snaps_in_the_viewport_make_an_associative_dimension(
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
    window.command_actions["DIMLINEAR"].trigger()
    mouse(viewport, QEvent.Type.MouseMove, (0.4, 0.3))
    assert viewport.snap_key == "END"
    mouse(viewport, QEvent.Type.MouseButtonPress, (0.4, 0.3))
    mouse(viewport, QEvent.Type.MouseMove, (99.7, 0.2))
    mouse(viewport, QEvent.Type.MouseButtonPress, (99.7, 0.2))
    mouse(viewport, QEvent.Type.MouseMove, (50.0, -20.0))
    mouse(viewport, QEvent.Type.MouseButtonPress, (50.0, -20.0))
    document = window.session.active
    assert document is not None and document.undo_history[-1] == "DIMLINEAR"
    (dim,) = [e.id for e in document.get_entities() if e.kind.startswith("DIMENSION")]
    found = document.dimension(dim)
    assert found is not None and found.associative
