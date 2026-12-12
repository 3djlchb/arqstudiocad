"""Lengths and angles written and read in a drawing's units by the core
(milestone 04.2, ADR 0053 D3 and D5), from Python: the keywords that ask
for a size rather than a direction, or for every digit, and what is not a
length or an angle."""

import math

import pytest

from arqstudiocad.core import CadApplication, CadUnits

ARCHITECTURAL = CadUnits(length_type="architectural", length_precision=4)
NORTH_CLOCKWISE = CadUnits(angle_base=math.pi / 2, clockwise=True, angle_precision=2)


def test_a_new_drawing_writes_as_acadiso() -> None:
    units = CadApplication().create_document("unidades").units
    assert units.length_text(15.5) == "15.5000"
    assert units.length_text(math.sqrt(8), full=True) == "2.828427125", "an inquiry"
    assert units.angle_text(math.radians(45)) == "45"
    assert units.angle_text(math.radians(30.123456789123), full=True) == "30.12345679"


def test_architectural_lengths_written_and_read() -> None:
    assert ARCHITECTURAL.length_text(15.5) == "1'-3 1/2\""
    assert ARCHITECTURAL.length_text(1 / 3, full=True) == "0'-0 85/256\""
    assert ARCHITECTURAL.replace(unit_mode=1).length_text(15.5) == "1'3-1/2\""
    assert ARCHITECTURAL.parse_length("3'4-1/2\"") == pytest.approx(40.5)
    assert ARCHITECTURAL.parse_length("15.5") == pytest.approx(15.5)
    assert CadUnits().parse_length("3'") is None, "feet only with feet and inches"


def test_a_direction_follows_angbase_and_angdir_a_size_does_not() -> None:
    east = 0.0
    assert NORTH_CLOCKWISE.angle_text(east) == "90.00"
    assert NORTH_CLOCKWISE.angle_text(math.pi / 4, direction=False) == "45.00"
    assert NORTH_CLOCKWISE.parse_angle("90") == pytest.approx(east)
    assert NORTH_CLOCKWISE.parse_angle("90", direction=False) == pytest.approx(math.pi / 2)


def test_every_angle_type_is_read() -> None:
    units = CadUnits(angle_type="surveyor", angle_precision=4)
    assert units.angle_text(math.radians(45)) == "N 45d0'0\" E"
    assert units.parse_angle("N45d0'0\"E") == pytest.approx(math.radians(45))
    assert units.parse_angle("50g") == pytest.approx(math.radians(45))
    assert units.parse_angle("1r") == pytest.approx(1.0)
    assert units.parse_angle("45d30'") == pytest.approx(math.radians(45.5))


@pytest.mark.parametrize("text", ["", "abc", "1,5", "inf", "nan", "1 2", "3'x"])
def test_what_is_not_a_length_or_an_angle_is_none(text: str) -> None:
    assert ARCHITECTURAL.parse_length(text) is None
    assert ARCHITECTURAL.parse_angle(text) is None
