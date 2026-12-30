"""Changing what a hatch fills (ADR 0070 D5, delivery 5b): its areas and
islands by clicks, a hatch for each area, its boundary drawn again, and
EXPLODE."""

import math
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_commands import Harness, harness
from test_hatch import FLOOR, SYMBOL, drawing, hatches
from test_hatch_pattern_manager import a_drawing
from test_hatch_tab import COLUMN, HOLE, ROOM, YARD, Plan

from arqstudiocad.core import CadColor, CadDocument, InvalidOperationError
from arqstudiocad.events import CommandFinished
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.workspaces import HATCHING


def size(document: CadDocument, n: int = 0) -> float:
    """What a hatch fills, in square metres."""
    areas = document.areas_of_hatch(hatches(document)[n])
    return sum(area.size for area in areas) / 1e6


def steps(document: CadDocument) -> int:
    return len(document.undo_history)


#: The room, its column and the yard of the two drawings, in square metres.
WHOLE, PILLAR, PATIO = 12.0, math.pi * 0.3**2, 4.0


@pytest.fixture
def room() -> tuple[Harness, CadDocument]:
    """The room with its column, filled with lines; and a yard of 2 x 2."""
    h, document = drawing()
    corners = [((5000, 0), 0), ((7000, 0), 0), ((7000, 2000), 0), ((5000, 2000), 0)]
    document.add_polyline(corners, True)
    h.run("HATCH", "P", "RAYAS", "20", "0", "100,100", "")
    h.session.select(document, hatches(document))
    return h, document


# By the command line


def test_areas_are_added_and_taken_out_one_step_each(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    before, heard = steps(document), len(h.session.bus._handlers)
    h.run("-HATCHEDIT", "K")
    assert h.prompts()[-1] == "Pick internal point:"
    h.run("200,200")
    assert h.messages()[-1] == "That area is filled already."
    h.run("8000,8000")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    assert steps(document) == before
    h.run("6000,1000")
    assert h.messages()[-1] == "Areas: 2. Islands: 1. Filled: 15.72 m²."
    assert size(document) == pytest.approx(WHOLE - PILLAR + PATIO)
    assert steps(document) == before + 1 and len(hatches(document)) == 1
    h.run("", "R", "6000,1000")
    assert h.messages()[-1] == "Areas: 1. Islands: 1. Filled: 11.72 m²."
    h.run("100,100")
    assert h.messages()[-1] == "A hatch needs at least one area."
    assert size(document) == pytest.approx(WHOLE - PILLAR), "it stays"
    h.run("8000,8000")
    assert h.messages()[-1] == "There is nothing to take out there."
    h.run("2000,1500")  # the column, filled too
    assert size(document) == pytest.approx(WHOLE) and steps(document) == before + 3
    h.run("", "X")
    assert h.of(CommandFinished)[-1].name == "-HATCHEDIT"
    assert len(h.session.bus._handlers) == heard, "it hears no more of the drawing"
    h.run("UNDO", "UNDO", "UNDO")
    assert size(document) == pytest.approx(WHOLE - PILLAR)


def test_a_click_is_undone_and_an_island_given_back(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    before = steps(document)
    h.run("-HATCHEDIT", "IS", "100,100")
    assert h.messages()[-1] == "There is no island there."
    assert "Undo" not in h.prompts()[-1]
    h.run("2000,1500")
    assert size(document) == pytest.approx(WHOLE)
    h.run("2000,1500")
    assert size(document) == pytest.approx(WHOLE - PILLAR)
    assert "[Undo(U)]" in h.prompts()[-1] and steps(document) == before + 2
    h.run("U")
    assert size(document) == pytest.approx(WHOLE)
    assert h.messages()[-1] == "Areas: 1. Islands: 0. Filled: 12.00 m²."
    h.run("U")
    assert size(document) == pytest.approx(WHOLE - PILLAR) and steps(document) == before
    assert "Undo" not in h.prompts()[-1]
    # Another change since: what is undone is a click, not that.
    h.run("2000,1500", "", "CO", "1", "IS")
    assert "Undo" not in h.prompts()[-1]
    # Nor when it takes the place of the click, undone in some other way.
    h.run("2000,1500")
    h.session.edit(document, lambda d: d.undo())
    h.session.edit(document, lambda d: d.add_line((0, 0), (1, 1))[1])
    h.run("U")
    assert h.messages()[-1] == "Nothing to undo."
    assert [e.kind for e in document.get_entities()].count("LINE") == 2


def test_closed_objects_are_added(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    (hatch,) = hatches(document)
    line = next(e.id for e in document.get_entities() if e.kind == "LINE")
    yard = [e.id for e in document.get_entities() if e.kind == "LWPOLYLINE"][-1]
    h.run("-HATCHEDIT", "S")
    assert not h.session.selection(document), "what is there is not what is added"
    h.session.select(document, [line, yard])
    h.run("")
    assert "1 open or unsupported object rejected." in h.messages()
    assert size(document) == pytest.approx(WHOLE - PILLAR + PATIO)
    assert h.session.selection(document) == (hatch,)
    before = steps(document)
    h.run("S")
    h.session.select(document, [line])
    h.run("")
    assert h.messages()[-1] == "1 open or unsupported object rejected.", "nothing more"
    h.run("S", "")
    assert steps(document) == before and h.session.selection(document) == (hatch,)


def test_how_areas_are_found_is_of_the_next_ones(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    for a, b in (((0, 5000), (1000, 5000)), ((1000, 5010), (1000, 6000)), ((990, 6000), (0, 5000))):
        document.add_line(a, b)
    before = steps(document)
    h.run("-HATCHEDIT", "K", "900,5200")
    assert h.messages()[-1] == "No closed boundary was found around that point."
    h.run("", "G", "20")
    assert steps(document) == before, "nothing of the hatch changes with it"
    h.run("K", "900,5200")
    assert h.messages()[-1].startswith("Areas: 2.") and steps(document) == before + 1
    # Nor with it back: those it has are not looked for again.
    h.run("", "G", "0", "K", "6000,1000")
    assert h.messages()[-1].startswith("Areas: 3.")


def test_the_style_of_the_islands_counts_others(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.run("-HATCHEDIT", "IS", "2000,1500", "2000,1500", "", "I", "I", "Y", "R", "6000,1000")
    assert document.hatch_look(hatches(document)[0]).islands == "ignore"  # type: ignore[union-attr]
    assert size(document) == pytest.approx(WHOLE)
    h.run("", "K", "6000,1000")
    assert h.messages()[-1] == "Areas: 2. Islands: 0. Filled: 16.00 m²."


def test_what_it_fills_is_known_without_its_objects(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    bounds = [e.id for e in document.get_entities() if e.kind != "HATCH"]
    h.session.edit(document, lambda d: d.delete_entities(bounds))
    h.run("-HATCHEDIT", "K", "200,200")
    assert h.messages()[-1] == "That area is filled already."


def test_one_that_is_not_in_the_plan_stays(tmp_path: Path) -> None:
    h = harness()
    path = a_drawing(tmp_path, True)
    tilted = "210\n0.6\n220\n0.0\n230\n0.8\n"
    text = path.read_text().replace("210\n0.0\n220\n0.0\n230\n1.0\n", tilted)
    assert tilted in text
    path.write_text(text)
    document = h.session.open_document(path)
    h.session.select(document, hatches(document))
    for option in ("K", "S", "R", "IS"):
        h.run("-HATCHEDIT", option)
        assert h.messages()[-1] == "What this hatch fills cannot be changed."
        assert "[Pick points(K)/" in h.prompts()[-1], "it asks for something else"
        h.run("X")
    assert h.session.selection(document) == tuple(hatches(document))


def test_an_area_at_another_height_is_not_taken(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.run("RECTANG", "E", "50", "0,8000", "1000,9000")
    before = steps(document)
    h.session.select(document, hatches(document))
    h.run("-HATCHEDIT", "K", "500,8500")
    assert h.messages()[-1] == "That area is at another height than the hatch."
    assert steps(document) == before and size(document) == pytest.approx(WHOLE - PILLAR)
    h.run("6000,1000")
    assert size(document) == pytest.approx(WHOLE - PILLAR + PATIO), "the next one is"


def test_one_on_a_locked_layer_says_why(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    layer = document.current_layer.id
    h.session.edit(document, lambda d: d.set_layer_locked(layer, True))
    before = steps(document)
    h.run("-HATCHEDIT", "K", "6000,1000")
    assert h.messages()[-1].startswith("Error: ") and steps(document) == before
    h.run("", "SE")
    assert h.messages()[-1].startswith("Error: ") and len(hatches(document)) == 1


def test_a_hatch_for_each_area(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.run("-HATCHEDIT", "SE")
    assert h.messages()[-1] == "There is only one area in each hatch."
    h.run("K", "6000,1000", "")
    before = steps(document)
    h.run("SE")
    assert h.messages()[-1] == "Hatches now: 2." and steps(document) == before + 1
    first, second = hatches(document)
    assert sorted((size(document), size(document, 1))) == pytest.approx([PATIO, WHOLE - PILLAR])
    assert h.session.selection(document) == (first, second)
    assert "Pick points" not in h.prompts()[-1], "which of them?"
    h.run("CO", "1", "X")
    for hatch in (first, second):
        look = document.hatch_look(hatch)
        assert look is not None and look.color == CadColor.from_index(1)


def test_its_boundary_is_drawn_again(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    bounds = [e.id for e in document.get_entities() if e.kind != "HATCH"]
    h.session.edit(document, lambda d: d.delete_entities(bounds))
    h.session.edit(document, lambda d: d.create_layer("CONTORNO")[1])
    layer = next(layer for layer in document.get_layers() if layer.name == "CONTORNO")
    h.session.edit(document, lambda d: d.set_current_layer(layer.id))
    before = steps(document)
    h.run("-HATCHEDIT", "RB")
    assert h.prompts()[-1] == "Enter type of boundary object [Region(R)/Polyline(P)] <P>:"
    h.run("")
    assert h.prompts()[-1] == ("Associate the hatch with the new boundary? [Yes(Y)/No(N)] <Y>:")
    h.run("")
    assert h.messages()[-1] == "Objects made: 2." and steps(document) == before + 1
    drawn = [e for e in document.get_entities() if e.kind == "LWPOLYLINE"]
    assert [e.layer for e in drawn] == ["CONTORNO"] * 2
    now = document.hatch_look(hatches(document)[0])
    assert now is not None and now.associative
    h.run("RB", "R", "N")
    assert [e.kind for e in document.get_entities()].count("REGION") == 2


# EXPLODE


def test_a_pattern_explodes_and_a_color_does_not(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.run("HATCH", "P", "S", "6000,1000", "")
    lined, solid = hatches(document)
    lines = [e.kind for e in document.get_entities()].count("LINE")
    h.session.select(document, [lined, solid])
    h.run("EXPLODE")
    assert "Hatches with no lines to explode, left as they are: 1." in h.messages()
    assert hatches(document) == [solid] and document.undo_name == "EXPLODE"
    # A line each 60 in 3000, whole or in two past the column.
    assert [e.kind for e in document.get_entities()].count("LINE") - lines in range(49, 65)
    before = steps(document)
    h.session.clear_selection(document)
    h.session.select(document, [solid])
    h.run("EXPLODE")
    assert steps(document) == before and hatches(document) == [solid]


def test_a_pattern_too_dense_does_not_explode(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    (hatch,) = hatches(document)
    look = document.hatch_look(hatch)
    assert look is not None and look.pattern is not None
    h.run("-HATCHEDIT", "P", "RAYAS", "0.001", "0", "X")
    before = steps(document)
    with pytest.raises(InvalidOperationError):
        document.explode_entities([hatch])
    h.run("EXPLODE")
    assert h.messages()[-1] == "A hatch has no line in its area, or too many to explode."
    assert steps(document) == before and hatches(document) == [hatch]


# On the ribbon


@pytest.fixture
def plan(qtbot: QtBot, previews_at_once: None) -> Plan:
    """The room, whose column has a hole that is filled too, selected."""
    plan = Plan(qtbot)
    plan.ui.own_hatch_patterns = lambda: [SYMBOL, FLOOR]  # type: ignore[method-assign]
    plan.run("HATCH", "P", "RAYAS", "20", "0", "600,600", "")
    choose(plan)
    return plan


def choose(plan: Plan) -> None:
    plan.window.session.select(plan.document, plan.hatches())


RING = math.pi * (0.5**2 - 0.2**2)
GARDEN = 2.8 * 3.0


def test_the_area_under_the_cursor_is_seen_before_the_click(plan: Plan) -> None:
    assert plan.view.hatching is None and plan.window.cell_sums.isHidden()
    plan.press("points")
    assert plan.pressed("points") == [True] and plan.tab == HATCHING
    # Its outlines, and nothing painted over it: it is there already.
    assert plan.outlines() == [False] * 3 and plan.picture() is None
    assert plan.window.cell_sums.text() == "Areas: 1. Islands: 1. Filled: 11.34 m²."
    plan.move(YARD)
    seen, preview = plan.picture(), plan.view.hatching
    assert plan.outlines() == [False] * 3 + [True] and seen is not None
    plan.tools.change(color=CadColor.from_index(1))
    assert plan.picture() is not None and plan.picture() != seen, "as it is now"
    assert plan.view.hatching is preview
    plan.click(YARD)
    assert size(plan.document) == pytest.approx(WHOLE - RING + GARDEN)
    assert plan.outlines() == [False] * 4 and plan.picture() is None
    assert plan.window.cell_sums.text() == "Areas: 2. Islands: 1. Filled: 19.74 m²."
    plan.run("")
    assert plan.view.hatching is None and plan.pressed("points") == [False]
    assert plan.window.cell_sums.isHidden() and plan.tab == HATCHING
    assert plan.window.session.selection(plan.document) == tuple(plan.hatches())


def test_the_buttons_leave_one_another(plan: Plan) -> None:
    plan.press("island")
    plan.click(COLUMN)
    assert size(plan.document) == pytest.approx(WHOLE)
    plan.press("remove")
    assert plan.pressed("island", "remove") == [False, True]
    plan.press("remove")
    assert plan.window.runner.active is None and plan.pressed("remove") == [False]
    plan.press("points")
    plan.click(YARD)
    plan.press("outer")  # while it asks for points
    look = plan.document.hatch_look(plan.hatches()[0])
    assert look is not None and look.islands == "outer"
    assert plan.pressed("points", "outer") == [True, True]
    plan.press("origin")
    plan.window.runner.cancel()
    assert plan.view.hatching is None
    plan.press("texts")
    assert plan.pressed("texts") == [False]


def test_undone_meanwhile_it_goes_on_with_what_there_is(plan: Plan) -> None:
    plan.press("points")
    plan.click(YARD)
    plan.window.session.edit(plan.document, lambda d: d.undo())
    assert plan.outlines() == [False] * 3
    before = steps(plan.document)
    plan.run("U")
    assert plan.said == "Nothing to undo." and steps(plan.document) == before
    plan.move(YARD)
    assert plan.outlines() == [False] * 3 + [True]
    plan.click(YARD)
    assert size(plan.document) == pytest.approx(WHOLE - RING + GARDEN)


def test_objects_are_selected_with_the_editor_open(plan: Plan) -> None:
    making = plan.making
    yard = [e.id for e in plan.document.get_entities() if e.kind == "LWPOLYLINE"][-1]
    plan.press("objects")
    assert plan.tab == HATCHING and plan.making is making
    assert plan.pressed("objects") == [True]
    plan.window.session.select(plan.document, [yard])
    assert plan.tab == HATCHING and plan.making is making
    plan.run("")
    assert size(plan.document) == pytest.approx(WHOLE - RING + GARDEN)
    assert plan.making is making and plan.pressed("objects") == [False]
    plan.press("objects")
    plan.window.runner.cancel()
    assert plan.window.session.selection(plan.document) == tuple(plan.hatches())
    assert plan.tab == HATCHING


def test_the_islands_are_marked_and_a_snap_is_free(plan: Plan) -> None:
    plan.press("marks")
    picture = plan.picture()
    assert plan.pressed("marks") == [True] and picture is not None
    ratio = plan.view.devicePixelRatioF()

    def seen(at: tuple[float, float]) -> int:
        place = plan.view.screen_point(at)
        return picture.pixelColor(int(place.x() * ratio), int(place.y() * ratio)).alpha()

    assert seen(COLUMN) > 0 and seen(ROOM) == seen(HOLE) == 0
    plan.move(YARD)
    assert plan.outlines() == [False] * 3, "no click is asked for"
    assert plan.view.hatching is not None and not plan.view.hatching.free
    plan.run("LINE")
    assert not plan.view.hatching.free
    plan.window.runner.cancel()
    choose(plan)
    plan.press("points")
    assert plan.view.hatching is not None and plan.view.hatching.free
    plan.run("")
    plan.press("marks")
    assert plan.view.hatching is None
    assert not [s for s in plan.drawn().items if isinstance(s, Stroke) and s.dashed]


def test_the_islands_of_several_are_not_marked(plan: Plan) -> None:
    plan.press("marks")
    plan.press("points")
    plan.click(YARD)
    plan.run("")
    plan.press("separate")
    assert len(plan.making.ids) == 2
    assert plan.view.hatching is None and plan.pressed("marks") == [False]


def test_it_is_split_and_all_stay_in_the_editor(plan: Plan) -> None:
    plan.press("points")
    plan.click(YARD)
    plan.run("")
    plan.press("separate")
    assert plan.window.runner.active is None and len(plan.hatches()) == 2
    assert plan.tab == HATCHING and set(plan.making.ids) == set(plan.hatches())
    assert plan.pressed("separate") == [False]
    plan.press("recreate")
    assert plan.pressed("recreate") == [False], "it is no mode"
    plan.run("P", "")
    assert plan.said == "Objects made: 4." and plan.window.runner.active is None
    assert set(plan.making.ids) == set(plan.hatches())
