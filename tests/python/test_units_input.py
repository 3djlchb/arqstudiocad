"""Lengths and angles typed in the drawing's units (ADR 0053 D5, 04.2 PR
4a): points, distances and angles at the command line read as AutoCAD
reads them. An orientation is a direction from ANGBASE in ANGDIR's sense
(AutoLISP's getorient); a rotation amount turns as far as typed, in
ANGDIR's sense, and a point shows it from ANGBASE (getangle). The ``<<``
and ``<<<`` overrides wait to be checked against AutoCAD (maintainer,
2026-12-13)."""

import math

import pytest
from test_array_polar import chosen
from test_ellipse import drawn
from test_modify_commands import Harness
from test_rotate_scale_reference import grip_harness, start_grip
from test_trim import Harness as EllipseHarness

from arqstudiocad.core import CadUnits
from arqstudiocad.points import PointSyntaxError, parse_point, parse_point3

ARCHITECTURAL = CadUnits(length_type="architectural", length_precision=4)
NORTH = CadUnits(angle_base=math.pi / 2)
CLOCKWISE = CadUnits(clockwise=True)

# Points


def test_a_point_reads_feet_and_inches_in_an_imperial_drawing() -> None:
    assert parse_point("3'4-1/2\",2'", units=ARCHITECTURAL) == pytest.approx((40.5, 24.0))
    assert parse_point("@1'<0", last=(1.0, 1.0), units=ARCHITECTURAL) == pytest.approx((13, 1))
    assert parse_point("15-1/2,0", units=ARCHITECTURAL) == pytest.approx((15.5, 0.0))
    assert parse_point3("1',2',3'", ARCHITECTURAL) == pytest.approx((12.0, 24.0, 36.0))
    with pytest.raises(PointSyntaxError, match="3' is not a number"):
        parse_point("3',0", units=CadUnits())


def test_a_lone_distance_is_read_in_the_drawings_units() -> None:
    point = parse_point("2'", last=(0.0, 0.0), toward=(0.0, 5.0), units=ARCHITECTURAL)
    assert point == pytest.approx((0.0, 24.0))


def test_the_angle_after_less_than_is_a_direction_from_angbase() -> None:
    assert parse_point("10<90", units=NORTH) == pytest.approx((-10.0, 0.0), abs=1e-9)
    assert parse_point("10<90", units=CLOCKWISE) == pytest.approx((0.0, -10.0), abs=1e-9)
    assert parse_point("10<N", units=NORTH) == pytest.approx((0.0, 10.0), abs=1e-9), "a bearing"
    grads = CadUnits(angle_type="grads")
    assert parse_point("10<100", units=grads) == pytest.approx((0.0, 10.0), abs=1e-9)
    assert parse_point("@10<45d", last=(1.0, 0.0)) == pytest.approx(
        (1 + 10 * math.sqrt(0.5), 10 * math.sqrt(0.5))
    )
    assert parse_point("10<90") == pytest.approx((0.0, 10.0), abs=1e-9), "AutoCAD's defaults"


def test_a_wrong_angle_and_the_overrides_are_said() -> None:
    with pytest.raises(PointSyntaxError, match="abc is not an angle"):
        parse_point("10<abc")
    for typed in ("10<<45", "@10<<<45"):
        with pytest.raises(PointSyntaxError, match="<< and <<< are not available yet"):
            parse_point(typed, last=(0.0, 0.0))


# Prompts


def harness(units: CadUnits) -> Harness:
    h = Harness()
    h.session.set_units(h.document, units)
    return h


def test_a_distance_prompt_reads_feet_and_inches() -> None:
    h = harness(ARCHITECTURAL)
    h.run("CIRCLE", "0,0", "2'")
    (circle,) = [e for e in h.document.get_entities() if e.kind == "CIRCLE"]
    assert circle.geometry.radius == pytest.approx(24.0)  # type: ignore[union-attr]


def test_a_rotation_amount_turns_as_typed_whatever_angbase() -> None:
    h = harness(NORTH.replace(angle_precision=0))
    h.select(h.a)
    h.run("ROTATE", "0,0")
    assert "ANGDIR=counterclockwise ANGBASE=90" in h.messages()[-1]
    h.run("90")
    assert h.line(h.a)[1] == pytest.approx((0.0, 10.0), abs=1e-9), "90, not 180"


def test_a_rotation_amount_shown_by_a_point_is_measured_from_angbase() -> None:
    h = harness(NORTH)
    h.select(h.a)
    h.run("ROTATE", "0,0")
    drag = h.prompt().drag
    assert drag is not None and drag.reference == math.pi / 2
    h.runner.answer_point((-3.0, 0.0))  # West: 90 from North
    assert h.line(h.a)[1] == pytest.approx((0.0, 10.0), abs=1e-9)


def test_a_rotation_amount_turns_clockwise_when_angles_do() -> None:
    h = harness(CLOCKWISE.replace(angle_type="deg_min_sec", angle_base=math.pi / 2))
    h.select(h.a)
    h.run("ROTATE", "0,0")
    assert h.messages()[-1] == "Current positive angle in UCS: ANGDIR=clockwise ANGBASE=90d"
    h.run("90d0'0\"")
    assert h.line(h.a)[1] == pytest.approx((0.0, -10.0), abs=1e-9)


def test_an_orientation_is_a_direction_from_angbase() -> None:
    h = harness(CLOCKWISE)
    h.select(h.a)
    # Reference 0 (East) to new angle 90, clockwise: South, -90.
    h.run("ROTATE", "0,0", "R", "0", "90")
    assert h.line(h.a)[1] == pytest.approx((0.0, -10.0), abs=1e-9)


def test_an_angle_is_read_in_the_drawings_angle_units() -> None:
    h = harness(CadUnits(angle_type="grads"))
    h.select(h.a)
    h.run("ROTATE", "0,0", "100")
    assert h.line(h.a)[1] == pytest.approx((0.0, 10.0), abs=1e-9)
    h.select(h.a)
    h.run("ROTATE", "0,0", "<<100")
    assert h.messages()[-1] == "The angle overrides << and <<< are not available yet."
    assert h.runner.active == "ROTATE", "asked again"


def test_enter_takes_the_default_exactly() -> None:
    h = harness(CadUnits())
    h.select(h.a)
    h.run("ROTATE", "0,0", "1r")
    h.select(h.a)
    h.run("ROTATE", "0,0")
    assert h.prompt().text.endswith("<57.29577951>:"), "shown rounded"
    h.run("")
    (x, y) = h.line(h.a)[1]
    assert math.atan2(y, x) == pytest.approx(2.0, abs=1e-14), "sent as it was"


def test_a_text_s_rotation_is_an_orientation_from_angbase() -> None:
    h = harness(NORTH)
    h.run("TEXT", "0,0", "2.5", "0", "Norte", "")
    (text,) = [e.text for e in h.document.get_entities() if e.kind == "TEXT"]
    assert text is not None and text.rotation == pytest.approx(math.pi / 2), "0 points North"


def test_a_point_typed_at_a_point_prompt_is_read_in_feet() -> None:
    h = harness(ARCHITECTURAL)
    h.run("LINE", "0,0", "1',0", "")
    line = h.document.get_entities()[-1].geometry
    assert line.end == pytest.approx((12.0, 0.0))  # type: ignore[union-attr]


def test_a_point_typed_to_pick_an_object_is_read_in_feet() -> None:
    h = harness(ARCHITECTURAL)
    h.run("BREAK", '5",0')
    assert not h.prompt().text.startswith("Select object to break"), "on the line, 5 inches in"


# Every rotation amount is one, whatever ANGBASE: these turn as typed.


def test_a_polar_array_fills_the_angle_typed() -> None:
    h = chosen()
    h.session.set_units(h.document, NORTH)
    h.run("ARRAYPOLAR", "0,0", "3", "180", "Y")
    assert any(end == (-12, 0) for _, end in h.lines()), "180, not 270"


def test_an_elliptical_arc_s_angles_are_amounts_from_its_axis() -> None:
    h = EllipseHarness()
    h.session.set_units(h.document, NORTH)
    h.run("ELLIPSE", "A", "0,0", "10,0", "3", "0", "I", "180")
    assert drawn(h) == ((0.0, -3.0), (10.0, 0.0))
    h = EllipseHarness()
    h.session.set_units(h.document, NORTH)
    h.run("ELLIPSE", "0,0", "10,0", "R", "60")
    assert drawn(h) == ((0.0, -2.5), (10.0, 2.5)), "cos 60° of 5"


def test_the_rotate_grip_turns_as_typed() -> None:
    h = grip_harness()
    h.session.set_units(h.document, NORTH)
    start_grip(h, "", "", "90")  # STRETCH → MOVE → ROTATE
    assert h.flat(h.a) == pytest.approx((0.0, 0.0, 0.0, 10.0), abs=1e-9)
