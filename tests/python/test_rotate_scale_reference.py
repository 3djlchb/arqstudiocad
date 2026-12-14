"""ROTATE and SCALE as AutoCAD's: Copy, Reference (typed or by two points)
and its Points, the remembered defaults, the drag preview turning from the
reference, and Reference in the Rotate and Scale grip modes."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF
from PySide6.QtGui import QTransform
from pytestqt.qtbot import QtBot
from test_modify_commands import Harness
from test_point_input import mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands.grips import grip_edit
from arqstudiocad.events import Drag
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.viewport import _world_transform

# ROTATE


def test_rotate_says_how_angles_go_and_offers_copy_and_reference() -> None:
    h = Harness()
    h.select(h.a)
    h.run("ROTATE")
    assert h.messages()[-1] == ("Current positive angle in UCS: ANGDIR=counterclockwise ANGBASE=0")
    h.run("0,0")
    assert h.prompt().text == "Specify rotation angle [Copy(C)/Reference(R)] <0>:"


def test_rotate_copy_keeps_the_source_and_turns_a_copy() -> None:
    h = Harness()
    h.select(h.a)
    h.run("RO", "0,0", "C")
    assert h.messages()[-1] == "Rotating a copy of the selected objects."
    assert h.prompt().text == "Specify rotation angle [Copy(C)/Reference(R)] <0>:"
    h.run("90")
    assert h.line(h.a) == ((0.0, 0.0), (10.0, 0.0)), "the source stays"
    copy = h.ids()[-1]
    assert h.flat(copy) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)
    assert h.document.undo_history[-1] == "ROTATE"
    h.run("UNDO")
    assert h.ids() == [h.a, h.b], "the copy and its turn are one step"


def test_copy_typed_again_turns_the_source_itself() -> None:
    h = Harness()
    h.select(h.a)
    h.run("RO", "0,0", "C", "C")
    assert h.messages()[-1] == "Rotating the selected objects."
    h.run("90")
    assert h.ids() == [h.a, h.b]
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)


def test_rotate_by_reference_typed() -> None:
    """From 30° to 120°: a turn of 90°."""
    h = Harness()
    h.select(h.a)
    h.run("RO", "0,0", "R")
    assert h.prompt().text == "Specify the reference angle <0>:"
    h.run("30")
    assert h.prompt().text == "Specify the new angle [Points(P)] <0>:"
    assert h.prompt().drag == Drag("rotate", (h.a,), reference=math.radians(30.0))
    h.run("120")
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)
    h.select(h.a)
    h.run("RO", "0,0")
    assert h.prompt().text == "Specify rotation angle [Copy(C)/Reference(R)] <90>:"
    h.run("R")
    assert h.prompt().text == "Specify the reference angle <30>:", "remembered"
    h.run("")
    assert h.prompt().text == "Specify the new angle [Points(P)] <120>:"


def test_rotate_by_reference_shown_by_points() -> None:
    """The line at 0° made to lie along a picked direction: the reference
    by its two ends, the new angle by a point from the base point."""
    h = Harness()
    h.select(h.a)
    h.run("RO", "0,0", "R")
    h.runner.answer_point((0.0, 0.0))
    assert h.prompt().text == "Specify second point:"
    h.runner.answer_point((10.0, 0.0))  # reference 0°
    h.runner.answer_point((3.0, 3.0))  # new angle 45°, from the base point
    s = math.sqrt(50.0)
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, s, s))


def test_rotate_new_angle_by_points() -> None:
    """Reference 0°, the new angle by two points anywhere: 90°."""
    h = Harness()
    h.select(h.a)
    h.run("RO", "0,0", "R", "0", "P")
    assert h.prompt().text == "Specify first point:"
    h.runner.answer_point((50.0, 50.0))
    assert h.prompt().text == "Specify second point:"
    h.runner.answer_point((50.0, 80.0))
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)


# SCALE


def test_scale_offers_copy_and_reference_and_remembers_the_factor() -> None:
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0")
    assert h.prompt().text == "Specify scale factor [Copy(C)/Reference(R)] <1.0000>:"
    h.run("2")
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 20.0, 0.0))
    h.select(h.a)
    h.run("SC", "0,0")
    assert h.prompt().text == "Specify scale factor [Copy(C)/Reference(R)] <2.0000>:"


def test_scale_copy_keeps_the_source() -> None:
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0", "C")
    assert h.messages()[-1] == "Scaling a copy of the selected objects."
    h.run("3")
    assert h.line(h.a) == ((0.0, 0.0), (10.0, 0.0))
    assert h.flat(h.ids()[-1]) == pytest.approx((0.0, 0.0, 30.0, 0.0))
    assert h.document.undo_history[-1] == "SCALE"
    h.select(h.a)
    h.run("SC", "0,0", "C", "C")
    assert h.messages()[-1] == "Scaling the selected objects."


def test_scale_by_reference_typed() -> None:
    """A 10 long line made 25 long: reference 10, new length 25."""
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0", "R")
    assert h.prompt().text == "Specify reference length <1.0000>:"
    h.run("10")
    assert h.prompt().text == "Specify new length [Points(P)] <1.0000>:"
    assert h.prompt().drag == Drag("scale", (h.a,), reference=10.0)
    h.run("25")
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 25.0, 0.0))
    h.select(h.a)
    h.run("SC", "0,0", "R")
    assert h.prompt().text == "Specify reference length <10.0000>:"
    h.run("")
    assert h.prompt().text == "Specify new length [Points(P)] <25.0000>:"


def test_scale_by_reference_shown_by_points() -> None:
    """The reference by the line's ends (10), the new length by a point 40
    from the base point: four times."""
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0", "R")
    h.runner.answer_point((0.0, 0.0))
    assert h.prompt().text == "Specify second point:"
    h.runner.answer_point((10.0, 0.0))
    h.runner.answer_point((0.0, 40.0))
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 40.0, 0.0))


def test_scale_new_length_by_points() -> None:
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0", "R", "10", "P")
    assert h.prompt().text == "Specify first point:"
    h.runner.answer_point((100.0, 100.0))
    h.runner.answer_point((100.0, 105.0))  # 5 long: half
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 5.0, 0.0))


def test_a_zero_reference_or_new_length_is_refused() -> None:
    h = Harness()
    h.select(h.a)
    h.run("SC", "0,0", "R", "0")
    assert h.messages()[-1] == "The distance must be greater than zero."
    assert h.prompt().text == "Specify reference length <1.0000>:", "asked again"
    h.runner.answer_point((5.0, 5.0))
    h.runner.answer_point((5.0, 5.0))  # the same point: no length
    assert h.messages()[-1] == "The distance must be greater than zero."
    h.runner.answer_point((5.0, 7.0))
    h.run("0")
    assert h.messages()[-1] == "The distance must be greater than zero."
    h.run("4")  # 2 to 4: twice
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 20.0, 0.0))


# The drag preview


def test_the_preview_turns_from_the_reference_and_divides_by_it() -> None:
    def mapped(t: QTransform | None, x: float, y: float) -> tuple[float, float]:
        assert t is not None
        q = t.map(QPointF(x, y))
        return (q.x(), q.y())

    turn = _world_transform("rotate", (0.0, 0.0), (0.0, 5.0), math.radians(30.0))
    assert mapped(turn, 10.0, 0.0) == pytest.approx(
        (10.0 * math.cos(math.radians(60.0)), 10.0 * math.sin(math.radians(60.0)))
    )
    grow = _world_transform("scale", (0.0, 0.0), (0.0, 25.0), 10.0)
    assert mapped(grow, 10.0, 0.0) == pytest.approx((25.0, 0.0))
    plain = _world_transform("scale", (0.0, 0.0), (0.0, 2.0))
    assert mapped(plain, 10.0, 0.0) == pytest.approx((20.0, 0.0)), "no reference: as before"


# Grips


def grip_harness() -> Harness:
    h = Harness()
    h.select(h.a)
    return h


def start_grip(h: Harness, *answers: str) -> None:
    grip = next(g for g in h.document.grips([h.a]) if g.kind == "END" and g.point == (0.0, 0.0))
    h.runner.start(grip_edit(grip))
    for answer in answers:
        h.runner.execute(answer)


def test_the_rotate_grip_mode_by_reference() -> None:
    h = grip_harness()
    start_grip(h, "", "")  # STRETCH → MOVE → ROTATE
    assert h.prompt().text == (
        "** ROTATE ** Specify rotation angle [Base point(B)/Copy(C)/Undo(U)/Reference(R)/Exit(X)]:"
    )
    h.run("R")
    assert h.prompt().text == "Specify the reference angle <0>:"
    h.run("90")
    assert h.prompt().text.startswith("** ROTATE ** Specify new angle [")
    assert h.prompt().drag == Drag("rotate", (h.a,), reference=math.radians(90.0))
    h.run("180")  # from 90° to 180°: a quarter turn
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)


def test_the_scale_grip_mode_by_reference_by_two_points() -> None:
    h = grip_harness()
    start_grip(h, "", "", "")  # … → SCALE
    assert "Reference(R)" in h.prompt().text
    h.run("R")
    assert h.prompt().text == "Specify reference length <1.0000>:"
    h.runner.answer_point((0.0, 0.0))
    h.runner.answer_point((10.0, 0.0))
    assert h.prompt().text.startswith("** SCALE ** Specify new length [")
    h.run("15")
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 15.0, 0.0))


def test_the_reference_goes_with_the_mode() -> None:
    h = grip_harness()
    start_grip(h, "", "", "R", "45", "")  # ROTATE by reference, then Enter: SCALE
    assert h.prompt().text.startswith("** SCALE ** Specify scale factor [")
    assert h.prompt().drag == Drag("scale", (h.a,))
    h.run("2")
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 20.0, 0.0))


def test_the_other_grip_modes_offer_no_reference() -> None:
    h = grip_harness()
    start_grip(h, "")
    assert h.prompt().text.startswith("** MOVE **")
    assert "Reference" not in h.prompt().text


def test_the_viewport_preview_follows_the_reference(qtbot: QtBot, tmp_path: Path) -> None:
    """Reference 90°, the cursor straight up from the base point: no turn
    yet, so the line is previewed where it is."""
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(900, 600)
    window.show()
    qtbot.waitExposed(window)
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0), a circle at (50,40)
    window.session.drafting.set_osnap(False)
    document = window.session.active
    assert document is not None
    window.session.select(document, (document.get_entities()[0].id,))
    window.runner.execute("ROTATE")
    window.runner.execute("0,0")
    window.runner.execute("R")
    window.runner.execute("90")
    mouse(viewport, QEvent.Type.MouseMove, (0.0, 60.0))
    preview = viewport.preview
    assert preview is not None
    end = QPointF(*viewport.view.to_screen(100.0, 0.0))
    moved = preview.map(end)
    assert (moved.x(), moved.y()) == pytest.approx((end.x(), end.y()), abs=1e-6)
