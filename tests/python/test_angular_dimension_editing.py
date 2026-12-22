"""Angular dimensions edited (ADR 0059 delivery 6c), as AutoCAD's (the
maintainer's choice, 2026-12-21): a grip on each measured point, on the
arc and on the text, a point moving alone with the arc's point kept,
STRETCH moving the points inside its window, and the Properties panel
showing the angle in degrees with its angle format and precision."""

import math
from collections import Counter
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot
from test_dimension_properties import choose, rows
from test_dimension_properties import window as window
from test_grips import Harness as GripHarness
from test_modify_commands import Harness as CommandHarness
from test_point_input import mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands.grips import grip_edit
from arqstudiocad.core import CadDocument, CadGrip
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke

#: The grips' indices, as the core numbers them.
TEXT, ARC, FIRST, SECOND, VERTEX = 4, 8, 9, 10, 11


def add_angle(document: CadDocument) -> int:
    """The right angle at the origin from (10, 0) to (0, 10), its arc
    through (5, 5)."""
    (dim,), _ = document.add_angular_dimension([(0.0, 0.0), (10.0, 0.0), (0.0, 10.0)], (5.0, 5.0))
    return dim


def degrees(document: CadDocument, dim: int) -> float:
    found = document.dimension(dim)
    assert found is not None and found.angular
    return math.degrees(found.measurement)


class Harness(GripHarness):
    """test_grips's, with an angle selected alone."""

    def __init__(self) -> None:
        super().__init__()
        self.dim = add_angle(self.document)
        self.session.clear_selection(self.document)
        self.session.select(self.document, [self.dim])

    def dim_grip(self, index: int) -> CadGrip:
        (grip,) = (g for g in self.document.grips([self.dim]) if g.vertex_index == index)
        return grip


def test_an_angle_shows_its_points_arc_and_text() -> None:
    h = Harness()
    grips = h.document.grips([h.dim])
    assert [(g.kind, g.vertex_index) for g in grips] == [
        ("DIM", FIRST),
        ("DIM", SECOND),
        ("DIM", VERTEX),
        ("DIM", ARC),
        ("DIM", TEXT),
    ]
    assert [g.point for g in grips[:4]] == [
        pytest.approx((10.0, 0.0)),
        pytest.approx((0.0, 10.0)),
        pytest.approx((0.0, 0.0)),
        pytest.approx((5.0, 5.0)),
    ]


def test_a_point_moves_alone_in_one_step_and_the_arc_stays() -> None:
    h = Harness()
    steps = len(h.document.undo_history)
    h.edit(h.dim_grip(SECOND), "-10,0")
    assert degrees(h.document, h.dim) == pytest.approx(180.0)
    assert h.dim_grip(ARC).point == pytest.approx((5.0, 5.0))
    assert h.document.undo_history[steps:] == ["GRIP"]
    h.document.undo()
    assert degrees(h.document, h.dim) == pytest.approx(90.0)


def test_the_arc_grip_chooses_the_sector() -> None:
    h = Harness()
    h.edit(h.dim_grip(ARC), "-6,-6")
    assert degrees(h.document, h.dim) == pytest.approx(270.0)


def test_a_grip_that_makes_no_angle_is_refused() -> None:
    h = Harness()
    h.edit(h.dim_grip(FIRST), "0,0")
    assert h.messages()[-1] == "The object cannot take that shape."
    h.runner.cancel()
    assert h.dim_grip(FIRST).point == pytest.approx((10.0, 0.0))


def test_stretch_moves_the_point_inside_its_window() -> None:
    h = CommandHarness()
    dim = add_angle(h.document)
    h.run("STRETCH", "C", "8,-1", "12,1", "", "10,0", "10,-10")
    assert h.document.undo_history[-1] == "STRETCH"
    assert degrees(h.document, dim) == pytest.approx(135.0)


def angle_selected(window: MainWindow) -> tuple[CadDocument, int]:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    dim = add_angle(document)
    window.session.select(document, [dim])
    return document, dim


def test_its_properties_show_degrees_and_edit_its_angle_format(window: MainWindow) -> None:
    document, dim = angle_selected(window)
    shown = rows(window)
    assert shown["Measurement"] == "90°"
    assert shown["Angle format"] == "Decimal Degrees"
    for kept in ("Arrow 1", "Arrow 2", "Ext line 1", "Ext line 2"):
        assert kept in shown, kept
    steps = len(document.undo_history)
    choose(window, "Angle format", "Gradians")
    choose(window, "Precision", "0.00")
    found = document.dimension(dim)
    assert found is not None
    assert (found.angle_format, found.angle_decimals) == (2, 2)
    assert document.undo_history[steps:] == ["PROPERTIES"] * 2
    assert rows(window)["Measurement"] == "90°", "the measurement stays in degrees"
    # With a linear one: no measurement or precision they could share.
    (linear,), _ = document.add_dimension((0.0, 50.0), (40.0, 50.0), (20.0, 60.0))
    window.session.select(document, [dim, linear])
    shown = rows(window)
    assert shown["Measurement"] == "*Varies*"
    assert "Precision" not in shown and "Angle format" not in shown


def test_the_viewport_draws_the_angle_as_its_grip_leaves_it(qtbot: QtBot, tmp_path: Path) -> None:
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
    (dim,), changes = document.add_angular_dimension(
        [(0.0, 0.0), (40.0, 0.0), (0.0, 40.0)], (20.0, 20.0)
    )
    window.session.report(document, changes)
    window.session.drafting.set_osnap(False)
    window.session.select(document, [dim])
    grip = next(g for g in viewport.grips if g.vertex_index == ARC)
    window.runner.start(grip_edit(grip))
    ratio = viewport.devicePixelRatioF()
    middle = viewport.view.to_world(viewport.width() * ratio / 2, viewport.height() * ratio / 2)
    mouse(viewport, QEvent.Type.MouseMove, middle)
    dragged = viewport._dragged
    assert dragged is not None and dragged.kind == "dimension_grip"
    target = viewport.target
    assert target is not None
    paths = viewport.view.dimension_grip_outlines(dim, ARC, target)
    assert len(paths) > 3
    expected = Counter(tuple((x / ratio, y / ratio) for x, y in p) for p in paths)
    shown = Counter(i.points for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not expected - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, middle)
    assert document.undo_history[-1] == "GRIP"
