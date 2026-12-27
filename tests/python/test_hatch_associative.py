"""Hatches that follow their boundary (ADR 0070 D6): with the commands that
change it, in files, and their button and their row."""

import math
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_commands import Harness
from test_hatch import FLOOR, SYMBOL, drawing, hatches
from test_hatch_editor import look, select
from test_hatch_tab import Plan

from arqstudiocad.core import CadApplication, CadColor, CadDocument, CadHatchLook

COLUMN = math.pi * 0.3**2
LOST = "Objects no longer associative: 1."


@pytest.fixture
def room() -> tuple[Harness, CadDocument]:
    """A room of 4 x 3 metres with a round column, filled with a color."""
    h, document = drawing()
    h.run("HATCH", "P", "S", "100,100", "")
    return h, document


def size(document: CadDocument, n: int = 0) -> float:
    """What a hatch fills, in square metres."""
    return sum(area.size for area in document.areas_of_hatch(hatches(document)[n])) / 1e6


def left(document: CadDocument, n: int = 0) -> float:
    return document.areas_of_hatch(hatches(document)[n])[0].bounds[0][0]


def of_kind(document: CadDocument, kind: str) -> list[int]:
    return [each.id for each in document.get_entities() if each.kind == kind]


def choose(h: Harness, document: CadDocument, *ids: int) -> None:
    h.session.clear_selection(document)
    h.session.select(document, ids)


def test_it_follows_what_the_commands_do(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    (walls,), (column,) = of_kind(document, "LWPOLYLINE"), of_kind(document, "CIRCLE")
    steps = len(document.undo_history)
    choose(h, document, walls, column)
    h.run("MOVE", "0,0", "1000,0")
    assert left(document) == 1000 and size(document) == pytest.approx(12 - COLUMN)
    assert len(document.undo_history) == steps + 1
    choose(h, document, column)
    h.run("ERASE")
    assert h.messages()[-1] == LOST and not look(document).associative
    assert size(document) == pytest.approx(12 - COLUMN), "it stays as it was"
    h.run("UNDO")
    assert look(document).associative
    choose(h, document, walls, column)
    h.run("SCALE", "1000,0", "2")
    assert size(document) == pytest.approx(4 * (12 - COLUMN))
    choose(h, document, walls, column)
    h.run("ROTATE", "1000,0", "90")
    assert left(document) == pytest.approx(-5000)
    h.run("UNDO", "UNDO", "UNDO")
    assert left(document) == 0 and size(document) == pytest.approx(12 - COLUMN)
    assert look(document).associative


def test_copies_follow_their_own_boundary(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    everything = [each.id for each in document.get_entities()]
    choose(h, document, *everything)
    h.run("MIRROR", "5000,0", "5000,1000", "N")
    assert len(hatches(document)) == 2 and left(document, 1) == pytest.approx(6000)
    assert look(document, 1).associative
    walls = of_kind(document, "LWPOLYLINE")
    column = of_kind(document, "CIRCLE")
    choose(h, document, walls[1], column[1])
    h.run("MOVE", "0,0", "500,0")
    assert left(document) == 0 and left(document, 1) == pytest.approx(6500)


def test_its_option_makes_one_that_does_not_follow() -> None:
    h, document = drawing()
    h.run("HATCH", "A")
    assert h.prompts()[-1] == "Follow the objects of the boundary? [Yes(Y)/No(N)] <Y>:"
    h.run("N", "100,100", "")
    assert not look(document).associative
    choose(h, document, *of_kind(document, "LWPOLYLINE"))
    h.run("MOVE", "0,0", "1000,0")
    assert left(document) == 0 and LOST not in h.messages()
    # The next one is made as the last.
    h.run("HATCH", "2000,1500", "")
    assert not look(document, 1).associative
    h.run("HATCH", "A")
    assert h.prompts()[-1].endswith("<N>:")
    h.run("Y", "2000,1500", "")
    assert look(document, 2).associative


def test_it_can_only_be_left_without_its_boundary(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    choose(h, document, *hatches(document))
    h.run("-HATCHEDIT", "CO", "1")
    assert look(document).associative, "another change leaves it"
    assert "/Associative hatch(A)/" in h.prompts()[-1]
    h.run("A", "N")
    assert not look(document).associative and document.undo_name == "HATCHEDIT"
    assert "Associative" not in h.prompts()[-1]
    h.run("CO", "2", "")
    assert not look(document).associative
    changes = document.change_hatches(
        [(hatches(document)[0], CadHatchLook(associative=True))], ["associative"]
    )
    assert changes.is_empty


def test_a_boundary_drawn_again_is_followed_unless_it_is_not_wanted(
    room: tuple[Harness, CadDocument],
) -> None:
    h, document = room
    for answer, follows_new in (("N", False), ("", True)):
        choose(h, document, hatches(document)[0])
        h.run("-HATCHEDIT", "RB", "P")
        assert h.prompts()[-1].startswith("Associate the hatch with the new boundary?")
        known = set(of_kind(document, "LWPOLYLINE"))
        h.run(answer, "")
        new = set(of_kind(document, "LWPOLYLINE")) - known
        document.move_entities(sorted(new), (100, 0))
        assert (left(document) == 100) is follows_new


def test_the_look_of_another_does_not_say_what_it_follows() -> None:
    h, document = drawing()
    h.run("HATCH", "P", "S", "A", "N", "CO", "3", "100,100", "")
    h.run("HATCH", "A", "Y", "CO", "4", "2000,1500", "")
    choose(h, document, hatches(document)[1])
    h.run("-HATCHEDIT", "M", "100,100", "")
    assert look(document, 1).color == CadColor.from_index(3)
    assert look(document, 1).associative


@pytest.mark.parametrize("name", ["room.dwg", "room.dxf"])
def test_it_still_follows_in_the_file(
    room: tuple[Harness, CadDocument], tmp_path: Path, name: str
) -> None:
    _h, document = room
    document.save(tmp_path / name)
    back = CadApplication().open_document(tmp_path / name)
    assert look(back).associative
    back.move_entities([*of_kind(back, "LWPOLYLINE"), *of_kind(back, "CIRCLE")], (1000, 0))
    assert left(back) == 1000 and size(back) == pytest.approx(12 - COLUMN)


# The window


@pytest.fixture
def plan(qtbot: QtBot) -> Plan:
    plan = Plan(qtbot)
    plan.ui.own_hatch_patterns = lambda: [SYMBOL, FLOOR]  # type: ignore[method-assign]
    return plan


def test_its_button_is_pressed_while_it_follows(plan: Plan) -> None:
    usable = plan.tools.actions["hatch:associative"].isEnabled
    plan.run("HATCH")
    assert plan.pressed("associative") == [True] and usable()
    plan.press("associative")
    assert plan.pressed("associative") == [False] and usable()
    plan.run("5000,1000", "")
    plan.run("HATCH")
    plan.press("associative")
    plan.run("600,600", "")
    select(plan, 1)
    assert plan.pressed("associative") == [True] and usable()
    plan.press("associative")
    assert plan.pressed("associative") == [False] and not usable()
    assert not look(plan.document, 1).associative
    plan.run("UNDO")
    assert plan.pressed("associative") == [True] and usable()
    select(plan, 0)
    assert plan.pressed("associative") == [False] and not usable()


def test_the_palette_says_whether_it_follows(plan: Plan) -> None:
    def says() -> str:
        sections = dict(plan.window.properties_panel.grid.sections())
        return dict(sections["Hatch"])["Follows boundary"]

    plan.run("HATCH", "600,600", "", "HATCH", "A", "N", "5000,1000", "")
    select(plan, 0)
    assert says() == "Yes"
    select(plan, 1)
    assert says() == "No"
    select(plan, 0, 1)
    assert says() == "*Varies*"
    walls = of_kind(plan.document, "LWPOLYLINE")
    select(plan, 0)
    plan.window.session.edit(plan.document, lambda d: d.delete_entities(walls[:1]))
    assert says() == "No"
