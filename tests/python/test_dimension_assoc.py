"""Associative dimensions (ADR 0059 D4, delivery 4a): DIMASSOC as AutoCAD's
system variable, one undo step, and a drawing's associative dimensions
following their objects, shown as such in Properties."""

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_commands import regression_drawing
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
