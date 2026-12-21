"""Radius and diameter dimensions edited (ADR 0059 delivery 5c): their
grips keep them on their circle (the maintainer's choice, 2026-12-21),
STRETCH moves their points the same way, and the Properties panel shows
their arrow, center mark and line inside instead of extension lines."""

import pytest
from pytestqt.qtbot import QtBot
from test_dimension_properties import choose, rows, sections
from test_dimension_properties import window as window
from test_grips import Harness as GripHarness
from test_modify_commands import Harness as CommandHarness
from test_panels import property_item

from arqstudiocad.core import CadDocument, CadGrip
from arqstudiocad.ui.main_window import MainWindow

#: The grips' indices, as the core numbers them.
TEXT, CENTER, ARROW, FAR = 4, 5, 6, 7


def add_radius(document: CadDocument, diameter: bool = False) -> int:
    """Of a circle at the origin of radius 10, its text at (20, 0)."""
    (dim,), _ = document.add_radial_dimension((0.0, 0.0), 10.0, (20.0, 0.0), diameter=diameter)
    return dim


class Harness(GripHarness):
    """test_grips's, with a radius selected alone."""

    def __init__(self, diameter: bool = False) -> None:
        super().__init__()
        self.dim = add_radius(self.document, diameter)
        self.session.clear_selection(self.document)
        self.session.select(self.document, [self.dim])

    def dim_grip(self, index: int) -> CadGrip:
        (grip,) = (g for g in self.document.grips([self.dim]) if g.vertex_index == index)
        return grip


def test_a_radius_shows_its_center_arrow_and_text_a_diameter_its_arrows() -> None:
    h = Harness()
    grips = h.document.grips([h.dim])
    assert [(g.kind, g.vertex_index) for g in grips] == [
        ("DIM", CENTER),
        ("DIM", ARROW),
        ("DIM", TEXT),
    ]
    assert [g.point for g in grips] == [
        pytest.approx((0.0, 0.0)),
        pytest.approx((10.0, 0.0)),
        pytest.approx((20.0, 0.0)),
    ]
    d = Harness(diameter=True)
    assert [g.vertex_index for g in d.document.grips([d.dim])] == [ARROW, FAR, TEXT]


def test_the_text_grip_takes_the_arrow_round_the_circle_in_one_step() -> None:
    h = Harness()
    steps = len(h.document.undo_history)
    h.edit(h.dim_grip(TEXT), "0,30")
    assert h.dim_grip(TEXT).point == pytest.approx((0.0, 30.0))
    assert h.dim_grip(ARROW).point == pytest.approx((0.0, 10.0))
    assert h.document.undo_history[steps:] == ["GRIP"]
    h.document.undo()
    assert h.dim_grip(ARROW).point == pytest.approx((10.0, 0.0))


def test_the_arrow_slides_and_the_center_moves_it_whole() -> None:
    h = Harness()
    h.edit(h.dim_grip(ARROW), "0,-50")
    assert h.dim_grip(ARROW).point == pytest.approx((0.0, -10.0))
    assert h.dim_grip(TEXT).point == pytest.approx((0.0, -20.0)), "the text turned with it"
    h.edit(h.dim_grip(CENTER), "5,5")
    assert h.dim_grip(ARROW).point == pytest.approx((5.0, -5.0))


def test_a_grip_at_the_center_is_refused() -> None:
    h = Harness()
    h.edit(h.dim_grip(TEXT), "0,0")
    assert h.messages()[-1] == "The object cannot take that shape."
    h.runner.cancel()
    assert h.dim_grip(TEXT).point == pytest.approx((20.0, 0.0))


def test_stretch_moves_its_text_and_the_arrow_follows() -> None:
    h = CommandHarness()
    dim = add_radius(h.document)
    h.run("STRETCH", "C", "18,-2", "22,2", "", "20,0", "0,20")
    assert h.document.undo_history[-1] == "STRETCH"
    at = {g.vertex_index: g.point for g in h.document.grips([dim])}
    assert at[TEXT] == pytest.approx((0.0, 20.0))
    assert at[ARROW] == pytest.approx((0.0, 10.0))


def radius_selected(window: MainWindow) -> tuple[CadDocument, int]:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    dim = add_radius(document)
    window.session.select(document, [dim])
    return document, dim


def test_its_lines_and_arrows_are_its_arrow_center_mark_and_line_inside(
    window: MainWindow, qtbot: QtBot
) -> None:
    document, dim = radius_selected(window)
    assert "Lines & Arrows" in sections(window)
    shown = rows(window)
    for gone in ("Arrow 1", "Arrow 2", "Ext line 1", "Ext line 2"):
        assert gone not in shown, gone
    # ISO-25: DIMCEN 2.5, its line inside (DIMTOFL on).
    assert shown["Arrow"] == "Closed filled"
    assert (shown["Center mark"], shown["Center mark size"]) == ("Mark", "2.5000")
    assert shown["Dim line inside"] == "On"
    steps = len(document.undo_history)
    choose(window, "Center mark", "Line")
    found = document.dimension(dim)
    assert found is not None and found.center_mark == -2.5
    property_item(window, "Center mark size").setText(1, "4")
    found = document.dimension(dim)
    assert found is not None and found.center_mark == -4.0, "its kind kept"
    choose(window, "Center mark", "No mark")
    choose(window, "Center mark", "Mark")
    found = document.dimension(dim)
    assert found is not None and found.center_mark == 2.5, "back from none: the arrow's size"
    choose(window, "Dim line inside", "Off")
    found = document.dimension(dim)
    assert found is not None and not found.line_inside
    assert document.undo_history[steps:] == ["PROPERTIES"] * 5
    # With a linear one: only what both have.
    (linear,), _ = document.add_dimension((0.0, 50.0), (40.0, 50.0), (20.0, 60.0))
    window.session.select(document, [dim, linear])
    shown = rows(window)
    assert "Arrow size" in shown
    assert "Center mark" not in shown and "Ext line 1" not in shown


def test_a_center_mark_size_typed_wrong_changes_nothing(window: MainWindow) -> None:
    document, dim = radius_selected(window)
    steps = len(document.undo_history)
    property_item(window, "Center mark size").setText(1, "-3")
    property_item(window, "Center mark size").setText(1, "big")
    assert len(document.undo_history) == steps
    found = document.dimension(dim)
    assert found is not None and found.center_mark == 2.5
