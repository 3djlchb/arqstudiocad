"""Changing how a hatch is filled (ADR 0070 D5, delivery 5a): HATCHEDIT and
-HATCHEDIT, and the ribbon's Hatch tab as the Hatch Editor of those selected.
What they fill is in ``test_hatch_boundary.py``."""

import math
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot
from test_commands import Harness, harness
from test_hatch import FLOOR, SYMBOL, PatternsUi, drawing, hatches
from test_hatch_tab import COLUMN, ROOM, YARD, Plan, key
from test_workspaces import ribbon

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.commands.hatch_editing import PARTS, HatchEditing
from arqstudiocad.core import CadColor, CadDocument, CadHatchLook
from arqstudiocad.events import CommandFinished
from arqstudiocad.hatch_patterns import (
    HatchPattern,
    PatternLine,
    bundled_patterns,
    drawing_patterns,
    same_lines,
)
from arqstudiocad.hatch_settings import HatchSettings, SolidFill
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.hatch_tab import AngleField, ColorField, GapField, PercentField, ScaleField
from arqstudiocad.workspaces import HATCHING


def look(document: CadDocument, n: int = 0) -> CadHatchLook:
    found = document.hatch_look(hatches(document)[n])
    assert found is not None
    return found


def types(field: QWidget, text: str) -> None:
    """Types ``text``, key by key, in place of what the field has."""
    box = field.field.lineEdit()  # type: ignore[attr-defined]
    box.selectAll()
    QTest.keyClicks(box, text)


def steps(document: CadDocument) -> int:
    return len(document.undo_history)


# By the command line


@pytest.fixture
def room() -> tuple[Harness, CadDocument]:
    """The room filled with lines 3 apart, starting at 7,8, and its column
    with a color."""
    h, document = drawing()
    h.run("HATCH", "P", "RAYAS", "20", "30", "O", "7,8", "100,100", "")
    h.run("HATCH", "P", "S", "O", "D", "2000,1500", "")
    return h, document


def test_it_asks_for_the_hatch_and_what_to_change(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    before = steps(document)
    h.run("HATCHEDIT", "7000,7000")
    assert h.messages()[-1] == "There is no hatch there."
    h.run("100,100")
    assert h.messages()[-1] == "Current hatch: pattern RAYAS, scale 20, angle 30"
    assert h.prompts()[-1] == (
        "Enter what to change of the hatch [Pick points(K)/Select objects(S)/Remove(R)/"
        "One island(IS)/Gap tolerance(G)/Properties(P)/Islands(I)/Origin(O)/Color(CO)/"
        "Background(B)/Layer(LA)/Transparency(T)/Separate hatches(SE)/Associative hatch(A)/"
        "Recreate boundary(RB)/Match(M)/Exit(X)] <X>:"
    )
    assert h.session.selection(document) == (hatches(document)[0],)
    h.run("CO", "1", "T", "40", "B", "3", "10", "I", "O", "Y")
    now = look(document)
    assert (now.color, now.transparency) == (CadColor.from_index(1), 40)
    assert now.background == (CadColor.from_index(3), 10) and now.islands == "outer"
    # The rest is as it was; each change is a step, whether it is seen or not.
    assert (now.scale, now.origin) == (20.0, (7.0, 8.0))
    assert now.angle == pytest.approx(math.radians(30))
    assert steps(document) == before + 4
    assert document.undo_history[-4:] == ["HATCHEDIT"] * 4
    h.run("")
    assert h.of(CommandFinished)[-1].name == "HATCHEDIT"
    assert look(document, 1).color == CadColor.by_layer(), "the other one is untouched"
    h.run("UNDO", "UNDO", "UNDO", "UNDO")
    assert look(document).color == CadColor.by_layer() and look(document).islands == "normal"


def test_its_fill_changes_and_starts_where_it_did(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.session.select(document, hatches(document)[:1])
    h.run("-HATCHEDIT", "P", "PISO")
    assert "<1>" in h.prompts()[-1], "its sizes are real: the scale is not the symbols'"
    h.run("", "0")
    now = look(document)
    assert now.pattern is not None and now.pattern[0] == "PISO"
    assert (now.scale, now.angle, now.origin) == (1.0, 0.0, (7.0, 8.0))
    assert h.messages()[-1] == "Current hatch: pattern PISO, scale 1, angle 0"
    h.run("P", "U", "45", "150", "Y")
    now = look(document)
    assert (now.kind, now.spacing, now.double) == ("lines", 150.0, True)
    h.run("P", "G", "SPHERICAL", "1", "2", "0", "N")
    assert look(document).gradient == (
        "SPHERICAL",
        CadColor.from_index(1),
        CadColor.from_index(2),
        False,
    )
    h.run("P", "S")
    assert look(document).kind == "solid"
    h.run("O", "50,60", "X")
    # A color starts nowhere, and a pattern in its place starts where told.
    h.run("-HATCHEDIT", "P", "RAYAS", "10", "0", "O", "CE", "X")
    now = look(document)
    assert now.pattern is not None and now.pattern[0] == "RAYAS"
    assert now.origin == pytest.approx((2000.0, 1500.0))


def test_it_is_made_like_another_but_for_its_origin(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.session.select(document, hatches(document)[1:])
    h.run("-HATCHEDIT", "M", "-50,-50", "100,100", "")
    assert "There is no hatch there." in h.messages()
    first, second = look(document), look(document, 1)
    assert second.pattern is not None and first.pattern is not None
    assert second.pattern[0] == "RAYAS" and (second.scale, second.angle) == (20.0, first.angle)
    assert second.origin == (0.0, 0.0)


def test_what_is_refused_is_said_and_changes_nothing(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    layer = document.current_layer.id
    h.session.edit(document, lambda d: d.set_layer_locked(layer, True))
    before = steps(document)
    h.session.select(document, hatches(document)[:1])
    h.run("-HATCHEDIT", "CO", "1")
    assert h.messages()[-1].startswith("Error: ")
    assert look(document).color == CadColor.by_layer() and steps(document) == before
    h.run("CO")
    assert "<ByLayer>" in h.prompts()[-1], "it is shown as it is"


# Without prompts


def test_every_setting_is_of_a_part_or_of_the_boundary() -> None:
    names = set(HatchSettings.__dataclass_fields__)
    assert names - set(PARTS) == {"texts", "gap", "separate"} and set(PARTS) <= names


def test_a_pattern_of_ours_is_told_from_another_of_its_name(
    room: tuple[Harness, CadDocument],
) -> None:
    h, document = room
    ids = hatches(document)
    editing = HatchEditing(h.runner.context, document, ids[:1])
    assert editing.settings.pattern is SYMBOL and editing.settings.origin == (7.0, 8.0)
    # Turned, scaled and moved, each of ours is told all the same.
    for pattern in bundled_patterns():
        editing.settings.choose(pattern)
        editing.settings.scale, editing.settings.angle = 3.7, 0.7
        editing.changed()
        assert editing.settings.pattern == pattern, pattern.name
    # Somebody else's, called as one of ours, stays theirs.
    raw = FLOOR.raw()
    theirs = CadHatchLook(pattern=("RAYAS", "", [], raw[3]))
    document.change_hatches([(ids[0], theirs)], ["fill"])
    editing.again()
    found = editing.settings.pattern
    assert found is not None and found is not SYMBOL and same_lines(found, FLOOR)
    editing.settings.angle = 1.0
    editing.changed()
    ((drawn, _uses),) = drawing_patterns(document)
    assert drawn.name == "RAYAS" and same_lines(drawn, FLOOR)


def test_several_take_what_changes_and_keep_the_rest(room: tuple[Harness, CadDocument]) -> None:
    h, document = room
    h.run("HATCH", "P", "PISO", "1", "0", "100,100", "")
    lines, solid, floor = hatches(document)
    editing = HatchEditing(h.runner.context, document, (lines, solid, floor))
    before = steps(document)
    editing.settings.angle = 1.0
    editing.settings.origin = "bl"
    editing.changed()
    first, second, third = (look(document, n) for n in range(3))
    assert first.pattern is not None and third.pattern is not None
    assert (first.pattern[0], second.kind, third.pattern[0]) == ("RAYAS", "solid", "PISO")
    assert (first.scale, third.scale) == (20.0, 1.0)
    assert first.angle == third.angle == pytest.approx(1.0)
    assert first.origin == third.origin == (0.0, 0.0)
    assert editing.settings.origin == "bl", "its button stays pressed"
    assert steps(document) == before + 1
    editing.settings.color = CadColor.from_index(3)
    editing.changed()
    assert editing.settings.origin == "bl" and steps(document) == before + 2
    h.run("UNDO")
    # Nothing new: nothing done.
    editing.changed()
    assert steps(document) == before + 1


def test_a_value_refused_while_typing_undoes_only_what_was_typed(
    room: tuple[Harness, CadDocument],
) -> None:
    h, document = room
    editing = HatchEditing(h.runner.context, document, hatches(document)[:1])
    editing.settings.islands = "outer"
    editing.changed()
    before = steps(document)
    editing.begin_typing()
    for scale, kept in ((5.0, 5.0), (-1.0, 20.0), (7.0, 7.0)):
        editing.settings.scale = scale
        editing.changed()
        assert (look(document).scale, editing.settings.scale) == (kept, kept)
        assert look(document).islands == "outer"
    assert steps(document) == before + 1


def test_the_next_hatch_is_not_made_as_the_one_changed(
    room: tuple[Harness, CadDocument],
) -> None:
    h, document = room
    editing = HatchEditing(h.runner.context, document, hatches(document)[:1])
    editing.settings.kind, editing.settings.color = "gradient", CadColor.from_index(1)
    editing.changed()
    h.run("HATCH")
    assert h.messages()[-1] == "Current hatch: solid"


def test_two_patterns_draw_the_same_when_all_their_lines_do() -> None:
    line = PatternLine(0.5, (100.0, 0.0), 10.0, 30.0, (5.0, -5.0))
    one = HatchPattern("UNO", "", (line, line))

    def other(**changed: object) -> HatchPattern:
        return HatchPattern("DOS", "", (line, replace(line, **changed)))  # type: ignore[arg-type]

    assert same_lines(one, other(base=(100.00001, 0.00001), angle=0.5 + math.tau))
    for differs in (
        other(angle=0.51),
        other(base=(101.0, 0.0)),
        other(along=11.0),
        other(across=31.0),
        other(dashes=(5.0, -6.0)),
        other(dashes=(5.0,)),
        replace(one, lines=(line,)),
    ):
        assert not same_lines(one, differs) and not same_lines(differs, one)


def test_an_imperial_one_is_told_too(tmp_path: Path) -> None:
    path = tmp_path / "imperial.dxf"
    tags = [(0, "SECTION"), (2, "HEADER"), (9, "$ACADVER"), (1, "AC1032")]
    tags += [(9, "$MEASUREMENT"), (70, 0), (0, "ENDSEC"), (0, "EOF")]  # type: ignore[list-item]
    path.write_text("".join(f"{code}\n{value}\n" for code, value in tags), encoding="utf-8")
    h = harness(PatternsUi())
    document = h.session.open_document(path)
    assert not document.is_metric()
    circle, _changes = document.add_circle((0.0, 0.0), 90.0)
    areas, _open = document.hatch_areas_of([circle], "normal", True, 0.0)
    document.add_hatches(areas, HatchSettings(pattern=SYMBOL, scale=2.0).look(document, areas))
    editing = HatchEditing(h.runner.context, document, hatches(document))
    assert editing.settings.pattern is SYMBOL and editing.settings.scale == 2.0


# On the ribbon


@pytest.fixture
def plan(qtbot: QtBot, previews_at_once: None) -> Plan:
    """The room with lines and the yard with a color, not selected."""
    plan = Plan(qtbot)
    plan.ui.own_hatch_patterns = lambda: [SYMBOL, FLOOR]  # type: ignore[method-assign]
    plan.run("HATCH", "P", "RAYAS", "20", "0", "600,600", "")
    plan.run("HATCH", "P", "S", "CO", "4", "5000,1000", "")
    return plan


def select(plan: Plan, *which: int) -> None:
    session = plan.window.session
    session.clear_selection(plan.document)
    session.select(plan.document, [plan.hatches()[n] for n in which])


def tab_name(plan: Plan) -> str:
    shown = ribbon(plan.window)
    return shown.tabText(shown.currentIndex())


def test_selecting_a_hatch_opens_its_editor(plan: Plan) -> None:
    ribbon(plan.window).setCurrentIndex(2)
    select(plan, 0)
    assert plan.tab == HATCHING and tab_name(plan) == "Hatch Editor"
    assert plan.pressed("pattern", "normal", "origin_drawing", "texts", "points") == [
        True,
        True,
        True,
        True,
        False,
    ]
    assert plan.gallery.panel is None and plan.view.hatching is None
    assert plan.window.cell_sums.isHidden()
    ribbon(plan.window).set_order(("view", "home"))
    assert tab_name(plan) == "Hatch Editor"
    ribbon(plan.window).set_order(())
    set_language("es")
    plan.window.retranslate()
    assert tab_name(plan) == "Editor de sombreado"
    set_language("en")
    plan.window.retranslate()
    # With something else it is not only hatches.
    line = next(e.id for e in plan.document.get_entities() if e.kind != "HATCH")
    plan.window.session.select(plan.document, [line])
    assert plan.tab == "annotate" and plan.tools.making is None
    select(plan, 1)
    assert plan.pressed("solid", "pattern") == [True, False]
    plan.press("close")
    assert plan.tab == "annotate" and not plan.window.session.selection(plan.document)
    # A hatch being made has its own name.
    plan.run("HATCH")
    assert tab_name(plan) == "Hatch" and plan.tools.actions["hatch:points"].isEnabled()
    plan.window.runner.cancel()


def test_what_is_of_one_area_is_for_one_hatch(plan: Plan) -> None:
    bounding = ("points", "objects", "remove", "island", "texts", "marks")

    def usable(*names: str) -> list[bool]:
        return [plan.tools.actions[f"hatch:{name}"].isEnabled() for name in names]

    plan.run("HATCH")
    plan.press("separate")
    assert plan.pressed("separate") == [True] and usable("recreate") == [False]
    plan.window.runner.cancel()
    select(plan, 0)
    assert plan.pressed("separate") == [False], "there it splits those there are"
    assert usable(*bounding, "recreate", "separate") == [True] * 8
    assert plan.field(GapField).field.isEnabled()
    select(plan, 0, 1)
    assert usable(*bounding) == [False] * 6 and plan.pressed("texts") == [False]
    assert not plan.field(GapField).field.isEnabled()
    others = ("solid", "gradient", "origin", "origin_c", "outer", "match", "recreate", "separate")
    assert usable(*others, "close") == [True] * 9


def test_its_buttons_and_fields_change_it_at_once(plan: Plan) -> None:
    select(plan, 0)
    document = plan.document
    before = steps(document)
    plan.press("outer")
    plan.press("origin_c")
    now = look(document)
    assert now.islands == "outer" and now.origin == pytest.approx((2000.0, 1500.0))
    assert plan.pressed("outer", "origin_c") == [True, True]
    color = plan.field(ColorField, "hatch_color")
    color.choose(CadColor.from_index(5))
    assert look(document).color == CadColor.from_index(5)
    plan.press("solid")
    assert look(document).kind == "solid" and steps(document) == before + 4
    # Undone by hand, the tab shows it.
    plan.run("UNDO")
    assert plan.pressed("pattern") == [True] and plan.tab == HATCHING
    plan.tools.manage = lambda: SolidFill("Mío", CadColor.from_rgb(9, 8, 7))
    plan.tools.actions["hatch:manager"].trigger()
    assert (look(document).kind, look(document).color) == ("solid", CadColor.from_rgb(9, 8, 7))
    plan.gallery.turn(-99)
    plan.gallery.cards[0].click()
    assert look(document).color == document.current_color


def test_what_is_typed_in_a_field_is_one_step(plan: Plan) -> None:
    select(plan, 0)
    document, field = plan.document, plan.field(ScaleField)
    before = steps(document)
    types(field, "150")
    assert look(document).scale == 150.0 and steps(document) == before + 1
    key(field.field, Qt.Key.Key_Return)
    types(field, "80")
    assert look(document).scale == 80.0 and steps(document) == before + 2
    key(field.field, Qt.Key.Key_Escape)
    assert look(document).scale == 150.0 and steps(document) == before + 1
    # Two fields, two steps; a letter of a third is not one.
    types(plan.field(AngleField), "45")
    key(plan.field(AngleField).field, Qt.Key.Key_Return)
    clear = plan.field(PercentField, "hatch_transparency")
    types(clear, "4x")
    key(clear.field, Qt.Key.Key_Return)
    now = look(document)
    assert (now.scale, now.transparency) == (150.0, 4)
    assert now.angle == pytest.approx(math.radians(45)) and steps(document) == before + 3
    # Behind the pattern: only its own.
    plan.field(ColorField, "second").choose(CadColor.from_index(2))
    behind = plan.field(PercentField, "background_transparency")
    types(behind, "25")
    assert look(document).background == (CadColor.from_index(2), 25)
    assert steps(document) == before + 5


def test_typing_undoes_only_what_was_typed(plan: Plan) -> None:
    select(plan, 0)
    document, field = plan.document, plan.field(ScaleField)
    plan.press("outer")
    before = steps(document)
    # 2, 20 as it was, 200: nothing was done at the second.
    types(field, "200")
    assert (look(document).scale, look(document).islands) == (200.0, "outer")
    assert steps(document) == before + 1
    # Undone while it is typed in: what comes next is another step.
    plan.run("UNDO")
    types(field, "7")
    assert (look(document).scale, look(document).islands) == (7.0, "outer")
    assert steps(document) == before + 1


def test_what_is_typed_does_not_undo_what_another_did(plan: Plan) -> None:
    select(plan, 0)
    document, field = plan.document, plan.field(ScaleField)
    types(field, "5")
    plan.window.session.edit(document, lambda d: d.add_circle((0.0, 0.0), 9.0)[1])
    before = steps(document)
    types(field, "50")
    assert look(document).scale == 50.0 and steps(document) == before + 1


def test_the_origin_and_another_hatch_are_clicked(plan: Plan) -> None:
    select(plan, 0)
    plan.press("origin")
    assert plan.pressed("origin") == [True] and plan.tab == HATCHING
    plan.click(YARD)
    assert look(plan.document).origin == pytest.approx(YARD, abs=30)
    assert plan.window.runner.active is None and tab_name(plan) == "Hatch Editor"
    plan.press("match")
    assert plan.pressed("match") == [True]
    plan.press("match")  # again: no longer
    assert plan.window.runner.active is None and plan.pressed("match") == [False]
    plan.press("match")
    plan.window.runner.cancel()
    assert plan.pressed("match") == [False]
    plan.press("origin")
    plan.press("close")
    assert plan.window.runner.active is None and plan.tools.making is None
    select(plan, 0)
    plan.press("match")
    plan.press("outer")
    assert look(plan.document).islands == "outer" and plan.pressed("match") == [True]
    plan.click((1000.0, 9000.0))
    assert plan.window.runner.active == "HATCHEDIT", "nothing there: it goes on asking"
    plan.click(YARD)
    now = look(plan.document)
    assert (now.kind, now.color) == ("solid", CadColor.from_index(4))
    assert plan.window.session.selection(plan.document) == (plan.hatches()[0],)


def test_a_command_neither_opens_it_nor_changes_under_it(plan: Plan) -> None:
    plan.run("MOVE")
    select(plan, 0)
    assert plan.tab != HATCHING, "it is selected to be moved"
    plan.window.runner.cancel()
    assert plan.window.session.selection(plan.document) and plan.tab == HATCHING, "it ended"
    making = plan.making
    plan.run("LINE", "0,0")
    assert plan.tab == HATCHING and plan.making is making
    plan.press("outer")
    assert plan.window.runner.active is None, "the command ends first"
    assert plan.making is making
    assert look(plan.document).islands == "outer"
    plan.run("ERASE")
    assert plan.tab != HATCHING and plan.tools.making is None and len(plan.hatches()) == 1


def test_what_a_command_leaves_selected_is_shown_when_it_ends(plan: Plan) -> None:
    def chooses(ctx: CommandContext) -> CommandScript:
        select(plan, 1)
        assert plan.tools.making is None
        return
        yield

    plan.window.runner.start(Command("CHOOSES", chooses, repeat=False))
    assert plan.tab == HATCHING and plan.pressed("solid") == [True]


def test_each_drawing_has_its_own(plan: Plan) -> None:
    select(plan, 0)
    session = plan.window.session
    other = session.new_document()
    assert plan.tab != HATCHING and plan.tools.making is None
    session.activate(plan.document)
    assert plan.tab == HATCHING
    session.activate(other)
    session.close(plan.document)
    assert plan.tools.making is None


def test_a_double_click_and_hatchedit_open_it(plan: Plan) -> None:
    plan.window._edit_double_clicked(plan.document, plan.hatches()[1])
    assert plan.tab == HATCHING and plan.window.runner.active is None
    assert plan.making.ids == (plan.hatches()[1],)
    plan.press("close")
    plan.run("HATCHEDIT")
    plan.click(ROOM)
    assert plan.window.runner.active is None and plan.making.ids == (plan.hatches()[0],)
    assert plan.tab == HATCHING
    plan.press("close")
    # With no ribbon, by the command line.
    plan.window.workspaces.show(None, "classic")
    select(plan, 0)
    assert plan.tools.making is None
    plan.window._edit_double_clicked(plan.document, plan.hatches()[0])
    prompt = plan.window.runner.prompt
    assert prompt is not None and "what to change" in prompt.message
    assert plan.tools.making is None
    plan.run("CO", "3", "")
    assert look(plan.document).color == CadColor.from_index(3)


def test_a_locked_hatch_says_why(plan: Plan) -> None:
    layer = plan.document.current_layer.id
    select(plan, 0)
    session = plan.window.session
    session.edit(plan.document, lambda d: d.set_layer_locked(layer, True))
    plan.press("ignore")
    assert plan.said.startswith("Error: ") and plan.pressed("normal", "ignore") == [True, False]
    plan.press("origin_c")
    assert plan.pressed("origin_drawing", "origin_c") == [True, False]
    assert COLUMN and look(plan.document).islands == "normal"
