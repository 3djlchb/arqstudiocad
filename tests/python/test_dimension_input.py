"""Dynamic Input's dimensional input (ADR 0062 delivery 2): the length and
angle fields on the rubber band, AutoCAD's angle 0 to 180 on the cursor's
side, the values Tab locks holding the cursor, the prompts that take a
length or an angle alone, grips, and leaving for pointer input."""

import math
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent
from pytestqt.qtbot import QtBot
from test_dynamic_input import from_ten, got, keys
from test_point_input import history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.commands.grips import grip_edit
from arqstudiocad.core import CadUnits
from arqstudiocad.dynamic_input import (
    DynamicInput,
    PointerInput,
    angle_sweep,
    exact_values,
    held_point,
    live_values,
)
from arqstudiocad.events import Drag
from arqstudiocad.points import parse_point
from arqstudiocad.ui.dimension_fields import CURSOR_ROOM, MIN_BAND, dimension_layout
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.viewport import Viewport

BASE = (10.0, 10.0)
UNITS = CadUnits()


def fields(keys_typed: str = "", settings: DynamicInput | None = None, **kw: Any) -> PointerInput:
    pointer = PointerInput(settings or DynamicInput(), first=False, band=True, **kw)
    for key in keys_typed:
        if key == "\t":
            assert pointer.tab(1)
        else:
            assert pointer.type(key), key
    return pointer


def at(distance: float, degrees: float) -> tuple[float, float]:
    turn = math.radians(degrees)
    return BASE[0] + distance * math.cos(turn), BASE[1] + distance * math.sin(turn)


def answered(pointer: PointerInput, cursor: tuple[float, float], units: CadUnits = UNITS) -> str:
    return pointer.answer(exact_values(pointer, cursor, BASE, units))


# The fields


def test_where_dimensional_input_has_a_place() -> None:
    assert fields().kinds == ("distance", "angle") and fields().dimension
    assert fields(measures="distance").kinds == ("distance",)
    assert fields(measures="angle").kinds == ("angle",)
    cartesian = DynamicInput(coords=1, format=1)
    assert fields(settings=cartesian).kinds == ("distance", "angle"), "whatever the format"
    assert fields(settings=cartesian).relative, "always from the last point"
    assert not fields(settings=DynamicInput(mode=1)).dimension
    assert not PointerInput(DynamicInput(), first=True, band=True).dimension
    assert not PointerInput(DynamicInput(), first=False, band=False).dimension


@pytest.mark.parametrize(
    ("cursor", "typed", "direction"),
    [
        (20.0, "30", 30.0),
        (-20.0, "30", -30.0),
        (170.0, "150", 150.0),
        (-170.0, "150", -150.0),
        (-20.0, "180", 180.0),
        (-20.0, "0", 0.0),
        (20.0, "-30", -30.0),
        (-20.0, "-30", -30.0),
        (20.0, "330", 330.0),
        (-20.0, "330", 330.0),
    ],
)
def test_an_angle_to_180_is_on_the_cursor_s_side(
    cursor: float, typed: str, direction: float
) -> None:
    for clockwise, base in ((False, 0.0), (True, 0.0), (False, 90.0), (True, 90.0)):
        units = CadUnits(clockwise=clockwise, angle_base=math.radians(base))
        turned = -direction if clockwise and not 0 <= float(typed) <= 180 else direction
        pointer = fields(f"5\t{typed}")
        text = answered(pointer, at(20.0, base + cursor), units)
        assert parse_point(text, BASE, units=units) == pytest.approx(at(5.0, base + turned)), text


def test_the_answer_is_as_typed_when_it_says_it_all() -> None:
    assert answered(fields("5\t30"), at(20, 20)) == "@5<30"
    assert answered(fields("5\t30"), at(20, -20)) == "@5<330d"
    assert answered(fields("5"), at(20, -20)) == "5", "alone: toward the cursor"
    assert answered(fields("5\t"), at(20, 90)) == "@5<90d"
    assert answered(fields("5\tx"), at(20, 90)) == "@5<x", "refused by the command line"
    assert answered(fields("7\t", measures="distance"), at(20, 90)) == "7"
    assert answered(fields("30\t", measures="angle"), at(20, 90)) == "30"


def test_the_fields_show_the_length_and_the_angle_without_its_side() -> None:
    units = CadUnits(length_precision=1)
    for degrees, shown in ((37.0, "37"), (-37.0, "37"), (180.0, "180"), (-143.0, "143")):
        assert live_values(fields(), at(20, degrees), BASE, units) == ("20.0", shown)
    turned = CadUnits(angle_base=math.pi / 2, clockwise=True)
    assert live_values(fields(), at(20, 90), BASE, turned)[1] == "0"
    assert live_values(fields(), at(20, 0), BASE, turned)[1] == "90"
    assert live_values(fields(measures="distance"), at(20, -37), BASE, units) == ("20.0",)
    assert live_values(fields(measures="angle"), at(20, -37), BASE, units) == ("323",)
    arc = fields(measures="angle", turn=math.radians(20))
    assert live_values(arc, at(20, 50), BASE, units) == ("30",), "from the prompt's own zero"


def test_a_locked_value_holds_the_cursor() -> None:
    assert held_point(fields("5"), at(20, 30), BASE, UNITS) == at(20, 30), "not locked yet"
    assert held_point(fields("5\t"), at(20, 30), BASE, UNITS) == pytest.approx(at(5, 30))
    typing = fields("5\t30")
    assert held_point(typing, at(20, 80), BASE, UNITS) == pytest.approx(at(5, 80)), "30 not yet"
    angle = fields("5\t30\t")
    assert held_point(angle, at(20, -70), BASE, UNITS) == pytest.approx(at(5, -30))
    only = PointerInput(DynamicInput(), first=False, band=True)
    only.move(1)
    only.type("30")
    only.tab(1)
    assert held_point(only, at(20, 90), BASE, UNITS) == pytest.approx(at(10, 30)), "square to it"
    free, straight = at(20, 45), (24.0, 10.0)
    held = held_point(only, straight, BASE, UNITS, free)
    assert held == pytest.approx(at(20 * math.cos(math.radians(15)), 30)), "not ORTHO's point"
    radius = fields("7\t", measures="distance")
    assert held_point(radius, at(20, 70), BASE, UNITS) == pytest.approx(at(7, 70))
    far = (1.5e308, 0.0)
    past = held_point(fields("1.5e308\t"), (1.6e308, 0.0), far, UNITS)
    assert past == (1.6e308, 0.0), "never a point that is not finite"


def test_a_comma_a_less_than_or_a_prefix_leaves_for_pointer_input() -> None:
    comma = fields("3,4")
    assert not comma.dimension and comma.kinds == ("x", "y")
    assert answered(comma, at(20, 20)) == "@3,4"
    less = fields("3<330")
    assert not less.dimension and less.kinds == ("distance", "angle")
    assert answered(less, at(20, 20)) == "@3<330"
    assert answered(fields("3<30"), at(20, -20)) == "@3<30", "the full direction again"
    assert answered(fields("#3,4"), at(20, 20)) == "#3,4"
    absolute = fields("3,4", settings=DynamicInput(coords=1))
    assert answered(absolute, at(20, 20)) == "3,4", "as DYNPICOORDS says"
    single = fields("3,4", measures="distance")
    assert answered(single, at(20, 20)) == "@3,4"
    for measures in ("point", "distance"):
        back = fields("3,", measures=measures)
        assert back.backspace() and back.backspace()
        assert back.dimension and not back.typing and back.index == 0, "nothing left: back"
        assert len(back.texts) == len(back.kinds)


def test_the_arc_the_angle_measures() -> None:
    def sweep(pointer: PointerInput, degrees: float, units: CadUnits = UNITS) -> Any:
        found = angle_sweep(pointer, math.radians(degrees), units)
        return pytest.approx(tuple(map(math.degrees, found)))

    assert sweep(fields(), 60) == (0, 60) and sweep(fields(), 300) == (0, -60)
    rotate = fields(measures="angle")
    assert sweep(rotate, 300) == (0, 300)
    clockwise = CadUnits(clockwise=True, angle_base=math.pi / 2)
    assert sweep(rotate, 120, clockwise) == (90, -330)


# Where they go

SIZES = {"distance": (56.0, 20.0), "angle": (56.0, 20.0)}
VIEW = (1000.0, 800.0)


@pytest.mark.parametrize("degrees", range(-175, 180, 10))
def test_the_fields_go_each_to_its_side_clear_of_the_cursor(degrees: int) -> None:
    turn = math.radians(degrees)
    base = (500.0, 400.0)
    to = (500.0 + 300 * math.cos(turn), 400.0 - 300 * math.sin(turn))
    layout = dimension_layout(base, to, SIZES, (0.0, turn), VIEW)
    if layout is None:
        assert abs(degrees) <= 5 or abs(degrees) >= 175, "only a band along the axis"
        return
    (lx, ly, lw, lh), (ax, ay, aw, ah) = layout.boxes
    ends = layout.lines[0]
    assert math.dist(*ends) == pytest.approx(300.0), "the dimension line, as long as the band"

    def side(x: float, y: float) -> float:
        """Which side of the band: positive on its left as seen."""
        return math.cos(turn) * (400.0 - y) - math.sin(turn) * (x - 500.0)

    assert side(lx + lw / 2, ly + lh / 2) * degrees > 0, "the length away from the arc"
    assert side(ax + aw / 2, ay + ah / 2) * degrees < 0, "the angle inside it"
    for x, y, w, h in layout.boxes:
        assert 0 <= x <= VIEW[0] - w and 0 <= y <= VIEW[1] - h
        clear = abs(x + w / 2 - to[0]) >= CURSOR_ROOM or abs(y + h / 2 - to[1]) >= CURSOR_ROOM
        assert clear, "clear of the cursor"


def test_too_short_a_band_or_no_room_sends_them_beside_the_cursor() -> None:
    base = (500.0, 400.0)
    short = (500.0 + MIN_BAND - 1, 400.0)
    assert dimension_layout(base, short, SIZES, (0.0, 0.0), VIEW) is None
    length = {"distance": SIZES["distance"]}
    assert dimension_layout(base, short, length, (0.0, 0.0), VIEW) is None, "too short"
    assert dimension_layout(base, (short[0] + 1, 400.0), length, (0.0, 0.0), VIEW) is not None
    corner = dimension_layout((0.0, 0.0), (80.0, 0.0), SIZES, (0.0, 0.0), (100.0, 30.0))
    assert corner is None, "one over the other"


# In the window


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    w.resize(1100, 900)
    w.show()
    qtbot.waitExposed(w)
    return w


def asking(window: MainWindow, tmp_path: Path, script: Any = from_ten) -> Viewport:
    viewport = plan(window, tmp_path)
    window.drafting_bar.osnap_action.trigger()  # off: the cursor is the point
    window.drafting_bar.polar_action.setChecked(False)
    window.runner.registry.register(Command("ASK", script))
    window.runner.execute("ASK")
    return viewport


def test_a_locked_length_holds_the_band_and_a_click_takes_it(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = asking(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseMove, (40.0, 50.0))
    keys(viewport, "5")
    assert viewport.target != pytest.approx((13.0, 14.0)), "typed, not locked"
    keys(viewport, "\t")
    assert viewport.target == pytest.approx((13.0, 14.0), abs=0.05), "held without a move"
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 60.0))
    assert viewport.target == pytest.approx((10.0, 15.0), abs=0.05)
    keys(viewport, "\t\x08")  # back to the length, one character less: free again
    assert viewport.target == pytest.approx((10.0, 60.0), abs=0.5)
    keys(viewport, "5\t")
    mouse(viewport, QEvent.Type.MouseButtonPress, (40.0, 10.0))
    assert got(window) == pytest.approx((15.0, 10.0), abs=0.05)


def test_the_angle_goes_to_the_cursor_s_side(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseMove, (60.0, 2.0))
    keys(viewport, "10\t30\n")
    assert got(window) == pytest.approx(at(10, -30), abs=1e-4)
    assert history(window)[-2].endswith("@10<330d")


def test_tab_without_snaps_reaches_the_angle_alone(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 50.0))
    keys(viewport, "\t30\t")
    assert viewport.target == pytest.approx(at(20, 30), abs=0.3), "the cursor square to it"
    keys(viewport, "\n")
    assert got(window) == pytest.approx(at(20, 30), abs=0.3)


def test_a_locked_angle_is_over_ortho(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    window.drafting_bar.ortho_action.setChecked(True)
    mouse(viewport, QEvent.Type.MouseMove, (40.0, 30.0))
    assert viewport.target == pytest.approx((40.0, 10.0), abs=0.3)
    keys(viewport, "\t45\t")
    assert viewport.target == pytest.approx((35.0, 35.0), abs=0.3), "the cursor's own reach"


def test_a_negative_length_goes_away_from_the_cursor(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 50.0))
    keys(viewport, "-5\t")
    assert viewport.target == pytest.approx((10.0, 5.0), abs=0.05)
    keys(viewport, "\n")
    assert got(window) == pytest.approx((10.0, 5.0), abs=0.05), "as it was held"


def test_held_off_a_snap_the_point_is_not_the_snap_s(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)
    window.drafting_bar.osnap_action.trigger()  # on again
    mouse(viewport, QEvent.Type.MouseMove, (99.7, 0.3))
    assert viewport.snap is not None and viewport.target == (100.0, 0.0)
    keys(viewport, "5\t")
    assert viewport.snap is None, "an association to it would be wrong"
    along = math.atan2(-10.0, 90.0)
    assert viewport.target == pytest.approx((10 + 5 * math.cos(along), 10 + 5 * math.sin(along)))


def test_a_radius_asks_its_length_and_a_rotation_its_angle(
    window: MainWindow, tmp_path: Path
) -> None:
    def radius(ctx: CommandContext) -> CommandScript:
        value = yield ctx.distance("Radius", BASE)
        ctx.message(f"radius {value:.6g}")
        value = yield ctx.angle("Turn", BASE, amount=True, angle_base=math.radians(20))
        ctx.message(f"turn {math.degrees(value):.6g}")

    viewport = asking(window, tmp_path, radius)
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 50.0))
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.kinds == ("distance",)
    keys(viewport, "7\t")
    assert viewport.target == pytest.approx((10.0, 17.0), abs=0.05)
    keys(viewport, "\n")
    assert history(window)[-1] == "radius 7"
    mouse(viewport, QEvent.Type.MouseMove, (10.0, 50.0))
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.kinds == ("angle",)
    shown = live_values(pointer, (10.0, 50.0), BASE, CadUnits())
    assert shown == ("70",), "from the prompt's zero, as it is typed"
    keys(viewport, "30\t")
    assert viewport.target == pytest.approx(at(math.cos(math.radians(40)) * 40, 50), abs=0.5)
    mouse(viewport, QEvent.Type.MouseButtonPress, (10.0, 50.0))
    assert history(window)[-1] == "turn 30", "a click as held gives the angle typed"


def test_on_a_grip_the_fields_measure_from_it(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.drafting_bar.osnap_action.trigger()
    document = window.session.active
    assert document is not None
    line = next(e.id for e in document.get_entities() if e.kind == "LINE")
    window.session.select(document, (line,))
    grip = next(g for g in document.grips([line]) if g.point == (100.0, 0.0))
    window.runner.start(grip_edit(grip))
    mouse(viewport, QEvent.Type.MouseMove, (90.0, 40.0))
    pointer = viewport.pointer_input
    assert pointer is not None and pointer.dimension
    keys(viewport, "20\t90\n")
    moved = [g.point for g in document.grips([line])]
    assert any(p == pytest.approx((100.0, 20.0)) for p in moved)


def test_a_corner_without_a_band_takes_x_and_y(window: MainWindow, tmp_path: Path) -> None:
    def corner(ctx: CommandContext) -> CommandScript:
        yield ctx.point("Corner", base=BASE, drag=Drag("rectangle", band=False))

    viewport = asking(window, tmp_path, corner)
    pointer = viewport.pointer_input
    assert pointer is not None and not pointer.dimension
    window.session.drafting.set_dynamic_input(DynamicInput(mode=2))
    assert viewport.pointer_input is None, "dimensional input alone has no place there"


def test_dimensional_input_alone(window: MainWindow, tmp_path: Path) -> None:
    window.session.drafting.set_dynamic_input(DynamicInput(mode=2))
    viewport = asking(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseMove, (40.0, 50.0))
    keys(viewport, "3,4\n")
    assert got(window) == pytest.approx((13.0, 14.0)), "a comma still leaves for pointer input"


def test_the_dotted_lines_are_drawn_with_the_fields(window: MainWindow, tmp_path: Path) -> None:
    viewport = asking(window, tmp_path)

    def dashed() -> int:
        return sum(isinstance(i, Stroke) and i.dashed for i in viewport.overlay().items)

    mouse(viewport, QEvent.Type.MouseMove, (60.0, 50.0))
    assert dashed() == 6, "the band; the dimension line and its two; the axis and the arc"
    window.session.drafting.set_dynamic_input(DynamicInput(mode=1))
    assert dashed() == 1, "the band alone"
