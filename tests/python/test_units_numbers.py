"""Prompts that only take a number but ask for a length or an angle, in
the drawing's units (ADR 0053, 04.2 PR 4c): FILLET's and CHAMFER's
settings, RECTANG's modes, OFFSET's distance, GRID's and SNAP's spacing,
an array's spacing, a block's rotation, REVOLVE's angle and a solid's
height and top radius. Their default is shown with the drawing's precision
and taken exactly on Enter; a plain number (an area) stays one."""

import math

import pytest
from test_corners import Harness as CornerHarness
from test_modify_commands import Harness

from arqstudiocad.core import CadUnits

ARCHITECTURAL = CadUnits(length_type="architectural", length_precision=4)
GRADS = CadUnits(angle_type="grads")
COMPASS = CadUnits(angle_base=math.pi / 2, clockwise=True)


def harness(units: CadUnits) -> Harness:
    h = Harness()
    h.session.set_units(h.document, units)
    return h


def test_a_fillet_radius_in_feet_and_inches() -> None:
    h = CornerHarness()
    h.session.set_units(h.document, ARCHITECTURAL)
    h.run("FILLET", "R", '6"')
    h.corner()
    [arc] = h.arcs()
    assert arc.radius == pytest.approx(6.0)
    h.run("FILLET")
    assert h.messages()[-1] == "Current settings: Mode=Trim, Radius=0'-6\""
    h.run("R")
    assert h.prompt().text == "Specify fillet radius <0'-6\">:"


def test_enter_takes_a_number_prompts_default_exactly() -> None:
    h = CornerHarness()
    h.session.set_units(h.document, CadUnits(length_precision=2))
    h.run("FILLET", "R", "1.23456")
    h.runner.cancel()
    h.run("FILLET", "R")
    assert h.prompt().text == "Specify fillet radius <1.23>:", "shown rounded"
    h.run("")
    h.corner()
    [arc] = h.arcs()
    assert arc.radius == pytest.approx(1.23456, abs=1e-12), "taken as it was"


def test_a_chamfer_angle_in_grads() -> None:
    h = CornerHarness()
    h.session.set_units(h.document, GRADS)
    h.run("CHAMFER", "A", "2", "50")
    h.runner.cancel()
    h.run("CHAMFER")
    assert h.messages()[-1] == "Current settings: Mode=Trim, Length=2.0000, Angle=50g"
    h.run("A", "")
    assert h.prompt().text == "Specify chamfer angle from the first line <50g>:"
    h.run("")
    h.corner()
    first, second = h.ends(h.a), h.ends(h.b)
    # 2 along the first line, 45° (50 grads) from it: 2 along the second too.
    assert first[0] == pytest.approx((2.0, 0.0)) and second[0] == pytest.approx((0.0, 2.0))


def test_rectangs_modes_in_feet_and_inches() -> None:
    h = harness(ARCHITECTURAL)
    h.run("RECTANG", "F", '6"', "W", "1/2", "E", "-1'", "0,0", "24,24")
    details = dict(h.document.get_entities()[-1].details)
    assert (details["Elevation"], details["Constant width"]) == ("-12.000000", "0.500000")
    h.run("RECTANG")
    assert h.messages()[-1] == (
        "Current rectangle modes: Fillet=0'-6\"  Elevation=-1'-0\"  Line width=0'-0 1/2\""
    )


def test_a_rectangles_area_stays_a_plain_number() -> None:
    h = harness(ARCHITECTURAL)
    h.run("RECTANG", "0,0", "A", "1'")
    assert h.messages()[-1] == "Type a number greater than zero."


def test_an_offset_distance_and_an_array_spacing_in_feet() -> None:
    h = harness(ARCHITECTURAL)
    h.run("OFFSET", "2'")
    h.runner.answer_entity(h.a, (5.0, 0.0))
    h.run("5,-1", "")
    assert h.flat(h.ids()[-1]) == pytest.approx((0.0, -24.0, 10.0, -24.0))
    h.run("OFFSET")
    assert h.prompt().text.endswith("<2'-0\">:")
    h.runner.cancel()
    h.select(h.a)
    h.run("ARRAYRECT", "2", "1")
    assert h.prompt().text == "Specify distance between rows <0'-1\">:"
    h.run("-1'", "0")
    assert h.flat(h.ids()[-1]) == pytest.approx((0.0, -12.0, 10.0, -12.0))


def test_grid_and_snap_spacing_in_feet() -> None:
    h = harness(ARCHITECTURAL)
    h.run("GRID", "1'")
    h.run("SNAP", '3"')
    settings = h.document.grid_snap
    assert settings.grid_spacing == (12.0, 12.0) and settings.snap_spacing == (3.0, 3.0)
    h.run("SNAP")
    assert h.prompt().text.endswith("<0'-3\">:")
    h.run("A", "1'", '6"')
    assert h.document.grid_snap.snap_spacing == (12.0, 6.0), "Aspect, in feet and inches too"


def test_a_blocks_rotation_is_a_direction_from_angbase() -> None:
    h = harness(COMPASS)
    h.document.create_block("MARCO", (10, 10), [h.a, h.b])
    h.run("INSERT", "MARCO", "R")
    assert h.prompt().text == "Specify rotation angle <90>:", "East, from North clockwise"
    h.run("0", "0,0")  # North: a quarter turn counterclockwise
    reference = h.document.get_entities()[-1]
    assert reference.kind == "INSERT" and reference.bounds is not None
    assert reference.bounds.min == pytest.approx((5.0, -10.0))
    assert reference.bounds.max == pytest.approx((10.0, 0.0))


@pytest.mark.parametrize("units", [GRADS, COMPASS.replace(angle_type="grads")])
def test_revolves_angle_is_a_size_in_grads(units: CadUnits) -> None:
    """As far as typed, whatever ANGBASE and ANGDIR are."""
    h = harness(units)
    square, _ = h.document.add_polyline(
        [((1, 0), 0), ((2, 0), 0), ((2, 1), 0), ((1, 1), 0)], closed=True
    )
    h.select(square)
    h.run("REVOLVE", "0,0", "0,1")
    assert h.prompt().text == "Specify angle of revolution <400g>:"
    h.run("100")
    solid = h.document.get_entities()[-1]
    total = h.document.measure_solids([solid.id]).total
    assert total is not None and total.volume == pytest.approx(3 * math.pi / 4)


def test_a_solids_height_and_top_radius_in_feet() -> None:
    h = harness(ARCHITECTURAL)
    h.run("BOX", "0,0", "12,12", "-1'")
    box = h.document.get_entities()[-1]
    total = h.document.measure_solids([box.id]).total
    assert total is not None and total.volume == pytest.approx(1728.0)
    h.run("BOX", "0,0", "12,12")
    assert h.prompt().text == "Specify height [2Point(2P)] <-1'-0\">:", "remembered"
    h.runner.cancel()
    h.run("CONE", "0,0", "6", "T", '3"', "1'")
    cone = h.document.get_entities()[-1]
    total = h.document.measure_solids([cone.id]).total
    # A frustum 1' high, radii 6" and 3".
    assert total is not None and total.volume == pytest.approx(math.pi * 12 / 3 * (36 + 18 + 9))
