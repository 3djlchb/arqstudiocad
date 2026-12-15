"""Typing points as AutoCAD reads them, and ORTHO (ADR 0016 D6, D5)."""

import pytest
from test_trim import Harness

from arqstudiocad.points import (
    PointSyntaxError,
    dropped_z,
    ortho,
    parse_point,
    parse_point3,
    snap_key,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3,4", (3.0, 4.0)),
        (" -1.5 , 2e3 ", (-1.5, 2000.0)),
        ("3,4,7", (3.0, 4.0)),  # Z is dropped: this is the plan
        ("@2,-1", (12.0, 4.0)),
        ("@", (10.0, 5.0)),
        ("@5<90", (10.0, 10.0)),
        ("@2<180", (8.0, 5.0)),
        ("10<0", (10.0, 0.0)),
        ("2<90", (0.0, 2.0)),
        # AutoCAD's prefixes: # absolute, * world (the only system here).
        ("#3,4", (3.0, 4.0)),
        ("# 3 , 4", (3.0, 4.0)),
        ("#2<90", (0.0, 2.0)),
        ("*3,4", (3.0, 4.0)),
        ("#*3,4", (3.0, 4.0)),
        ("@*2,-1", (12.0, 4.0)),
        ("@*5<90", (10.0, 10.0)),
    ],
)
def test_absolute_relative_and_polar_points(text: str, expected: tuple[float, float]) -> None:
    assert parse_point(text, last=(10.0, 5.0)) == pytest.approx(expected)


def test_a_lone_distance_goes_toward_the_cursor() -> None:
    assert parse_point("5", last=(0, 0), toward=(3, 4)) == pytest.approx((3.0, 4.0))
    assert parse_point("10", last=(1, 1), toward=(1, -100)) == pytest.approx((1.0, -9.0))


@pytest.mark.parametrize(
    ("text", "last", "toward", "message"),
    [
        ("", None, None, "Enter a point."),
        ("@1,1", None, None, "There is no last point."),
        ("@abc", (0, 0), None, "After @, type dx,dy or distance<angle."),
        ("a,b", None, None, "a is not a number."),
        ("1,2,3,4", None, None, "A point is x,y."),
        ("#5", (0, 0), (1, 0), "After # or *, type x,y or distance<angle."),
        ("*5", (0, 0), (1, 0), "After # or *, type x,y or distance<angle."),
        ("#", None, None, "After # or *, type x,y or distance<angle."),
        ("#@1,1", (0, 0), None, "@1 is not a number."),
        ("nan,1", None, None, "nan is not a number."),
        ("@1e308<0", (1e308, 0), None, "That point is out of range."),
        ("5", None, (1, 1), "A distance alone needs a last point."),
        ("5", (0, 0), None, "Move the cursor to show the direction."),
        ("5", (0, 0), (0, 0), "Move the cursor to show the direction."),
    ],
)
def test_what_is_not_a_point_says_why(
    text: str,
    last: tuple[float, float] | None,
    toward: tuple[float, float] | None,
    message: str | None,
) -> None:
    with pytest.raises(PointSyntaxError) as raised:
        parse_point(text, last=last, toward=toward)
    if message is not None:
        assert str(raised.value) == message


def test_ortho_keeps_the_point_horizontal_or_vertical() -> None:
    assert ortho((0, 0), (10, 3)) == (10, 0)
    assert ortho((0, 0), (2, -9)) == (0, -9)
    assert ortho((5, 5), (8, 8)) == (8, 5), "a tie goes horizontal"


def test_snap_keys_ignore_case() -> None:
    assert snap_key(" end ") == "END"
    assert snap_key("Int") == "INT"
    assert snap_key("ENDP") is None


def test_a_typed_z_is_said_when_dropped() -> None:
    assert dropped_z("3,4,7") == 7.0
    assert dropped_z("#3,4,-2") == -2.0
    assert dropped_z("@1,1,1") == 1.0
    assert dropped_z("3,4,0") is None
    assert dropped_z("3,4") is None
    assert dropped_z("5<90") is None
    # ID keeps it, with the prefixes too.
    assert parse_point3("#3,4,7") == (3.0, 4.0, 7.0)
    assert parse_point3("*3,4,7") == (3.0, 4.0, 7.0)


def test_line_takes_prefixed_points_and_says_a_dropped_z() -> None:
    h = Harness()
    h.run("LINE", "#10,15", "#40,15,5")
    assert h.messages()[-1] == "Z is ignored: this point is on the XY plane."
    h.run("@*0,10", "")
    assert h.lines() == [((10.0, 15.0), (40.0, 15.0)), ((40.0, 15.0), (40.0, 25.0))]
    h.run("LINE", "#5")
    assert h.messages()[-1] == "After # or *, type x,y or distance<angle."
