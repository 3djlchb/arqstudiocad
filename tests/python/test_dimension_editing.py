"""Dimensions edited by their points (ADR 0059 D5, delivery 3b): their
grips, as AutoCAD's, and STRETCH of the points inside its window."""

from collections import Counter
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot
from test_grips import Harness as GripHarness
from test_modify_commands import Harness as CommandHarness
from test_point_input import mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands.grips import grip_edit
from arqstudiocad.core import CadDocument, CadGrip
from arqstudiocad.events import CommandPrompt, Drag
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke

#: How far above its line ISO-25 puts a horizontal text's middle.
LIFT = 0.625 + 2.5 * 7.0 / 12.0


def add_dimension(document: CadDocument) -> int:
    """From (0, 0) to (100, 30), its line at y = 60."""
    (dim,), _ = document.add_dimension((0.0, 0.0), (100.0, 30.0), (50.0, 60.0))
    return dim


def top(document: CadDocument, entity_id: int) -> float:
    """Its text's top, past its line."""
    bounds = document.get_entity(entity_id).bounds
    assert bounds is not None
    return bounds.max[1]


def dimensions(document: CadDocument) -> list[int]:
    return [e.id for e in document.get_entities() if e.kind.startswith("DIMENSION")]


class Harness(GripHarness):
    """test_grips's, with a dimension selected alone."""

    def __init__(self) -> None:
        super().__init__()
        self.dim = add_dimension(self.document)
        self.session.clear_selection(self.document)
        self.session.select(self.document, [self.dim])
        self.steps = len(self.document.undo_history)

    def dim_grip(self, index: int) -> CadGrip:
        (grip,) = (g for g in self.document.grips([self.dim]) if g.vertex_index == index)
        return grip


def test_a_dimension_shows_its_origins_line_ends_and_text_as_grips() -> None:
    h = Harness()
    grips = h.document.grips([h.dim])
    assert [g.kind for g in grips] == ["DIM"] * 5
    assert [g.vertex_index for g in grips] == [0, 1, 2, 3, 4]
    points = [g.point for g in grips]
    assert points[:4] == [
        pytest.approx((0.0, 0.0)),
        pytest.approx((100.0, 30.0)),
        pytest.approx((0.0, 60.0)),
        pytest.approx((100.0, 60.0)),
    ]
    assert points[4] == pytest.approx((50.0, 60.0 + LIFT))


def test_a_line_grip_moves_the_dimension_line_in_one_step() -> None:
    h = Harness()
    grip = h.dim_grip(3)
    h.runner.start(grip_edit(grip))
    assert h.runner.active == "GRIP"
    # Its preview: the dimension as the grip would leave it.
    drags = [e.drag for e in h.events if isinstance(e, CommandPrompt) and e.drag is not None]
    assert drags[-1] == Drag("dimension_grip", (h.dim,), grip=(3, grip.point))
    h.runner.execute("100,80")
    assert h.dim_grip(3).point == pytest.approx((100.0, 80.0))
    assert top(h.document, h.dim) > 80.0
    assert h.new_steps() == ["GRIP"]
    h.document.undo()
    assert h.dim_grip(3).point == pytest.approx((100.0, 60.0))


def test_an_origin_grip_with_copy_leaves_the_original() -> None:
    h = Harness()
    h.edit(h.dim_grip(1), "C", "120,30", "")
    assert len(dimensions(h.document)) == 2
    copy = next(i for i in dimensions(h.document) if i != h.dim)
    assert [g.point for g in h.document.grips([h.dim])][1] == pytest.approx((100.0, 30.0))
    assert [g.point for g in h.document.grips([copy])][1] == pytest.approx((120.0, 30.0))
    assert h.new_steps() == ["GRIP"]


def test_a_grip_that_measures_nothing_is_refused() -> None:
    h = Harness()
    h.edit(h.dim_grip(1), "0,50")
    assert h.messages()[-1] == "The object cannot take that shape."
    h.runner.cancel()
    h.edit(h.dim_grip(1), "C", "0,50")
    assert h.messages()[-1] == "The object cannot take that shape."
    h.runner.cancel()
    assert dimensions(h.document) == [h.dim], "no copy made"
    assert h.dim_grip(1).point == pytest.approx((100.0, 30.0))
    assert h.new_steps() == []


def test_the_text_grip_moves_the_line_with_it() -> None:
    h = Harness()
    h.edit(h.dim_grip(4), "70,90")
    assert h.dim_grip(4).point == pytest.approx((70.0, 90.0))
    assert h.dim_grip(3).point == pytest.approx((100.0, 90.0 - LIFT))


def test_stretch_moves_the_dimension_points_inside_the_window() -> None:
    h = CommandHarness()
    dim = add_dimension(h.document)
    h.run("STRETCH", "C", "90,-10", "110,70", "", "0,0", "20,0")
    assert h.runner.active is None
    assert h.document.undo_history[-1] == "STRETCH"
    grips = [g.point for g in h.document.grips([dim])]
    assert grips[1] == pytest.approx((120.0, 30.0))
    assert grips[3] == pytest.approx((120.0, 60.0))
    assert grips[0] == pytest.approx((0.0, 0.0))
    h.run("UNDO")
    assert [g.point for g in h.document.grips([dim])][1] == pytest.approx((100.0, 30.0))


def test_the_viewport_draws_the_dimension_as_its_grip_leaves_it(
    qtbot: QtBot, tmp_path: Path
) -> None:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0), a circle at (50,40)
    document = window.session.active
    assert document is not None
    (dim,), changes = document.add_dimension((0.0, 0.0), (100.0, 0.0), (50.0, 20.0))
    window.session.report(document, changes)
    window.session.drafting.set_osnap(False)
    window.session.select(document, [dim])
    grip = next(g for g in viewport.grips if g.vertex_index == 3)
    window.runner.start(grip_edit(grip))
    assert window.runner.active == "GRIP"
    # The cursor in the middle of the viewport, clear of its controls,
    # whatever size the window has where the tests run.
    ratio = viewport.devicePixelRatioF()
    middle = viewport.view.to_world(viewport.width() * ratio / 2, viewport.height() * ratio / 2)
    mouse(viewport, QEvent.Type.MouseMove, middle)
    dragged = viewport._dragged
    assert dragged is not None and dragged.kind == "dimension_grip"
    target = viewport.target
    assert target is not None
    paths = viewport.view.dimension_grip_outlines(dim, 3, target)
    assert len(paths) > 5
    # Each of its strokes drawn, where the grip would leave it.
    expected = Counter(tuple((x / ratio, y / ratio) for x, y in p) for p in paths)
    shown = Counter(i.points for i in viewport.overlay().items if isinstance(i, Stroke))
    assert not expected - shown
    mouse(viewport, QEvent.Type.MouseButtonPress, middle)
    assert document.undo_history[-1] == "GRIP"
    # The line through the point picked, its end on the second extension line.
    moved = next(g for g in viewport.grips if g.vertex_index == 3).point
    assert moved == pytest.approx((100.0, target[1]), abs=1e-6)
