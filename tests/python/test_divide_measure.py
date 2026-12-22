"""DIVIDE and MEASURE (ADR 0066 D2, delivery 3): AutoCAD's prompts, marks
by true length as points or a block's references, one undo step, the
Previous selection, and the ways in: Draw > Point and the slide-out panel
of Home's Draw group."""

import pytest
from test_trim import Harness

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language

Spot = tuple[float, float]


def points(h: Harness) -> list[Spot]:
    found = []
    for entity in h.document.get_entities():
        if entity.kind == "POINT":
            bounds = entity.bounds
            assert bounds is not None
            found.append((round(bounds.min[0], 9), round(bounds.min[1], 9)))
    return found


def kinds(h: Harness) -> list[str]:
    return [e.kind for e in h.document.get_entities()]


def steps(h: Harness) -> list[str]:
    return list(h.document.undo_history)


def test_divide_asks_as_autocad_and_marks_n_minus_one_points() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (12.0, 0.0))
    h.run("DIVIDE")
    assert h.prompt().text == "Select object to divide:"
    h.runner.answer_entity(line, (3.0, 0.0))
    assert h.prompt().text == "Enter the number of segments [Block(B)]:"
    h.run("4")
    assert points(h) == [(3.0, 0.0), (6.0, 0.0), (9.0, 0.0)]
    assert steps(h)[-1] == "DIVIDE" and h.runner.active is None
    h.document.undo()
    assert points(h) == [], "one undo step"


@pytest.mark.parametrize("typed", ["1", "2.5", "32768"])
def test_divide_takes_a_whole_number_from_2_to_32767(typed: str) -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (12.0, 0.0))
    h.run("DIV")
    h.runner.answer_entity(line, (3.0, 0.0))
    h.run(typed)
    assert h.messages()[-1] == "Requires an integer between 2 and 32767."
    assert h.prompt().text.startswith("Enter the number of segments"), "asked again"


def test_only_curves_are_marked() -> None:
    h = Harness()
    text, _ = h.document.add_text("A", (0.0, 0.0), 1.0, 0.0)
    line = h.line((0.0, 0.0), (2.0, 0.0))
    h.run("DIVIDE")
    h.runner.answer_entity(text, (0.0, 0.0))
    assert h.messages()[-1].startswith("Cannot mark that object")
    assert h.prompt().text == "Select object to divide:"
    h.runner.answer_entity(line, (0.0, 0.0))
    h.run("2")
    assert points(h) == [(1.0, 0.0)]


def test_measure_marks_from_the_end_nearer_the_pick() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (10.0, 0.0))
    h.run("ME")
    assert h.prompt().text == "Select object to measure:"
    h.runner.answer_entity(line, (9.0, 0.0))
    assert h.prompt().text == "Specify length of segment [Block(B)]:"
    h.run("3")
    assert points(h) == [(7.0, 0.0), (4.0, 0.0), (1.0, 0.0)]
    assert steps(h)[-1] == "MEASURE"


def test_measure_s_length_can_be_shown_by_two_points() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (10.0, 0.0))
    h.run("MEASURE")
    h.runner.answer_entity(line, (0.0, 0.0))
    h.run("0,5")
    assert h.prompt().text.startswith("Specify second point")
    h.run("0,9")
    assert points(h) == [(4.0, 0.0), (8.0, 0.0)]


def test_block_inserts_a_drawing_s_block_aligned_or_not() -> None:
    h = Harness()
    part = h.line((0.0, 0.0), (0.5, 0.0))
    h.document.create_block("TICK", (0.0, 0.0), [part])
    line = h.line((0.0, 0.0), (0.0, 9.0))
    h.run("DIVIDE")
    h.runner.answer_entity(line, (0.0, 1.0))
    h.run("B")
    assert h.prompt().text == "Enter name of block to insert:"
    h.run("NOSUCH")
    assert h.messages()[-1] == 'Block "NOSUCH" does not exist in the drawing.'
    h.run("tick")
    assert h.prompt().text == "Align block with object? [Yes(Y)/No(N)] <Y>:"
    h.run("")
    assert h.prompt().text == "Enter the number of segments:", "Block asked once"
    h.run("3")
    inserts = [e for e in h.document.get_entities() if e.kind == "INSERT"]
    assert len(inserts) == 1 + 2, "BLOCK's own reference, then the marks"
    assert steps(h)[-1] == "DIVIDE"


def test_measure_s_block_is_asked_before_the_length() -> None:
    h = Harness()
    part = h.line((0.0, 0.0), (0.5, 0.0))
    h.document.create_block("TICK", (0.0, 0.0), [part])
    line = h.line((0.0, 0.0), (10.0, 0.0))
    h.run("MEASURE")
    h.runner.answer_entity(line, (0.0, 0.0))
    h.run("B", "TICK", "N")
    assert h.prompt().text == "Specify length of segment:"
    h.run("4")
    inserts = [e for e in h.document.get_entities() if e.kind == "INSERT"]
    assert len(inserts) == 1 + 2 and steps(h)[-1] == "MEASURE"


def test_the_marks_become_the_previous_selection() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (6.0, 0.0))
    h.run("DIVIDE")
    h.runner.answer_entity(line, (0.0, 0.0))
    h.run("3")
    h.run("ERASE", "P", "")
    assert kinds(h) == ["LINE"], "ERASE P took the two points"


def test_measure_refuses_a_length_making_too_many_marks() -> None:
    h = Harness()
    line = h.line((0.0, 0.0), (10.0, 0.0))
    h.run("MEASURE")
    h.runner.answer_entity(line, (0.0, 0.0))
    h.run("0.0001")
    assert any(isinstance(e, CommandCancelled) for e in h.events)
    assert points(h) == [] and h.runner.active is None


def test_the_commands_have_spanish_names() -> None:
    h = Harness()
    set_language("es")
    try:
        found = {n: h.runner.registry.find(n) for n in ("DIVIDE", "GRADUA")}
        assert {n: c.name if c else None for n, c in found.items()} == {
            "DIVIDE": "DIVIDE",
            "GRADUA": "MEASURE",
        }
    finally:
        set_language("en")
