"""The kinds of plan and the numbers of their sheets (ADR 0074 D12, P3)."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, harness
from test_own_templates import answers, drafting, edits, group_of, office, pick
from test_page_setups import World
from test_plot_window import choose, of

from arqstudiocad.commands.layouts import duplicate_layout
from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.layout_making import DEFAULT_PAPER
from arqstudiocad.plan_kinds import (
    KINDS_FILE,
    KindsFile,
    PlanKind,
    copy_name,
    kind_of,
    kinds_for,
    kinds_problem,
    name_with,
    next_sheet,
    renumbered,
    title_of,
    usual_kinds,
)
from arqstudiocad.sheet_templates import SheetTemplate, SheetTemplates, opened
from arqstudiocad.template_draft import TemplateDraft
from arqstudiocad.ui.dialog_look import Choice
from arqstudiocad.ui.plan_kinds_dialog import PlanKindsDialog, choose_kind, fill_kinds
from arqstudiocad.ui.sheet_template_editor import SheetTemplateEditor

ARCHITECTURE = PlanKind("Architecture", "A-")
STRUCTURES = PlanKind("Structures", "S-")


#: A list that cannot be, as a file says it.
TWICE = json.dumps({"kinds": [{"name": "x", "prefix": "A-", "digits": 2}] * 2})


def drawing(*sheets: tuple[str, PlanKind | None]) -> CadDocument:
    document = CadApplication().create_document("x")
    first = document.layouts[0].id
    for name, kind in sheets:
        made, _ = document.add_layout(name, *DEFAULT_PAPER)
        if kind is not None:
            document.set_sheet_kind(made, kind.core())
    document.delete_layout(first)
    return document


def at(choice: Choice, row: int) -> None:
    choice.setCurrentIndex(row)
    choice.activated.emit(row)


def names(document: CadDocument) -> list[str]:
    return [each.name for each in document.layouts]


def ids(document: CadDocument) -> list[int]:
    return [each.id for each in document.layouts]


def test_a_number_and_its_title() -> None:
    assert ARCHITECTURE.number(7) == "A-07" and PlanKind("x", "", 3).number(7) == "007"
    assert ARCHITECTURE.number(123) == "A-123"
    split = ARCHITECTURE.split
    assert split("A-02 Ground floor") == (2, "Ground floor") and split("a-002") == (2, "")
    for other in ("Ground floor", "A-", "A-x", "A-02b", "S-02", "A-02.1 Stairs"):
        assert split(other) == (0, other)


def test_the_users_list_is_kept(tmp_path: Path) -> None:
    kept = KindsFile(tmp_path / "templates")
    usual = kept.load()
    assert (
        [each.prefix for each in usual]
        == ["A-", "S-", "P-", "E-"]
        == [each.prefix for each in KindsFile().load()]
    )
    mine = [PlanKind("Fire safety", "PCI-", 3), ARCHITECTURE]
    kept.save(mine)
    assert kept.load() == mine
    kept.save([])
    assert kept.load() == [], "none is one's list too"
    path = tmp_path / "templates" / KINDS_FILE
    for wrong in ("{", "{}", '{"kinds": 3}', '{"kinds": [{"name": "x"}]}', '{"kinds": [3]}', TWICE):
        path.write_text(wrong, encoding="utf-8")
        assert kept.load() == usual, wrong
    kept.save(mine)
    assert kept.load() == mine
    assert len(list(path.parent.glob("*.unreadable*"))) == 1, "it is not lost"
    with pytest.raises(OSError):
        KindsFile().save(mine)


def test_the_usual_ones_are_said_in_each_language() -> None:
    set_language("es")
    try:
        kinds = usual_kinds()
    finally:
        set_language("en")
    assert [each.prefix for each in kinds] == ["A-", "E-", "IS-", "IE-"]
    assert kinds[1].name == "Estructuras" and not kinds_problem(kinds)


@pytest.mark.parametrize(
    ("second", "said"),
    [
        (PlanKind(" ", "S-"), "no name"),
        (PlanKind("ARCHITECTURE", "S-"), "alike"),
        (PlanKind("x", "a-"), "start alike"),
        (PlanKind("x", "a/"), "cannot have"),
        (PlanKind("x", "A1"), "figure"),
        (PlanKind("x", "S-", 4), "1 to 3"),
        (STRUCTURES, ""),
    ],
)
def test_what_a_list_cannot_be(second: PlanKind, said: str) -> None:
    problem = kinds_problem([ARCHITECTURE, second])
    assert said in problem and bool(problem) == bool(said)


def test_a_new_one_takes_the_next_number() -> None:
    document = drawing(
        ("A-01 Ground floor", ARCHITECTURE),
        ("A-05", ARCHITECTURE),
        ("S-09", STRUCTURES),
        ("A-06 Not one of them", None),
        ("Layout7", None),
        ("Sections", None),
    )
    first, _, _, _, new, sections = ids(document)
    assert next_sheet(document, ARCHITECTURE) == "A-06"
    assert next_sheet(document, ARCHITECTURE, "Not one of them") == "A-07 Not one of them"
    assert next_sheet(document, PlanKind("New", "N-", 1)) == "N-1"
    assert next_sheet(document, STRUCTURES, "Slabs") == "S-10 Slabs"
    assert title_of(document, first) == "Ground floor" and title_of(document, new) == ""
    assert name_with(document, new, STRUCTURES) == "S-10"
    assert name_with(document, sections, ARCHITECTURE) == "A-06 Sections"
    assert name_with(document, first, STRUCTURES) == "S-10 Ground floor"
    assert name_with(document, first, None) == "Ground floor"
    # One numbered by hand keeps its number, unless it is of another kind.
    by_hand = ids(document)[3]
    assert name_with(document, by_hand, ARCHITECTURE) == "A-06 Not one of them"
    assert name_with(document, by_hand, STRUCTURES) == "S-10 A-06 Not one of them"
    known = [ARCHITECTURE, STRUCTURES]
    assert name_with(document, by_hand, STRUCTURES, known) == "S-10 Not one of them"
    assert name_with(document, first, replace(ARCHITECTURE, digits=3)) == "A-01 Ground floor"
    assert name_with(document, ids(document)[1], None) == "Layout1"
    assert copy_name(document, first, "x") == "A-06 Ground floor"
    assert copy_name(document, sections, "x") == "x"
    document.set_sheet_kind(sections, ARCHITECTURE.core())
    assert copy_name(document, sections, "x") == "x", "it has no number"
    document.set_sheet_kind(sections, None)
    # The last one stays the last when it is only written again.
    assert next_sheet(document, STRUCTURES, "", ids(document)[2]) == "S-01"
    # What nobody else has is known by the sheets that say it.
    assert kinds_for(document, [ARCHITECTURE]) == [ARCHITECTURE, STRUCTURES]


def test_a_name_that_is_taken_is_not_given() -> None:
    document = drawing(("A-01 Sections", ARCHITECTURE), ("Sections", None))
    assert name_with(document, ids(document)[0], None) == "Layout1"


def test_they_change_with_their_kind() -> None:
    document = drawing(
        ("A-03 Roof", ARCHITECTURE),
        ("Plain", None),
        ("A-01 Ground floor", ARCHITECTURE),
        ("Layout4", ARCHITECTURE),
        ("S-01", STRUCTURES),
    )
    longer = PlanKind("Drawings", "D-", 3)
    done = renumbered(document, {"architecture": longer})
    steps = document.undo_history
    document.begin_group("PAGESETUP")
    done.give(document)
    document.end_group()
    assert names(document) == ["D-003 Roof", "Plain", "D-001 Ground floor", "D-004", "S-01"]
    assert kind_of(document, ids(document)[0]) == longer
    assert kind_of(document, ids(document)[4]) == STRUCTURES
    assert len(document.undo_history) == len(steps) + 1
    document.undo()
    assert names(document)[0] == "A-03 Roof"
    # Again, in the order of the tabs: each takes a number another one had.
    again = renumbered(document, {"architecture": ARCHITECTURE}, again=True)
    assert not again.kinds
    again.give(document)
    assert names(document) == ["A-01 Roof", "Plain", "A-02 Ground floor", "A-03", "S-01"]


def test_a_number_somebody_else_has_is_left() -> None:
    document = drawing(("A-01", None), ("Layout8", ARCHITECTURE), ("x", ARCHITECTURE))
    renumbered(document, {"architecture": ARCHITECTURE}, again=True).give(document)
    assert names(document) == ["A-01", "A-02", "A-03 x"]
    # The names they leave are free.
    document = drawing(("A-02", ARCHITECTURE), ("A-01", ARCHITECTURE))
    renumbered(document, {"architecture": ARCHITECTURE}, again=True).give(document)
    assert names(document) == ["A-01", "A-02"]


# The window of the kinds


def test_the_window_changes_them(qtbot: QtBot) -> None:
    dialog = PlanKindsDialog([ARCHITECTURE, STRUCTURES], ["ARCHITECTURE"])
    qtbot.addWidget(dialog)
    dialog.show()
    first, second = dialog._rows
    assert not first.remove.isEnabled() and second.remove.isEnabled()
    assert first.seen.text() == "A-01, A-02…" and dialog.ok.isEnabled()
    choose(first.digits, 3)
    first.name.setText("Plans ")
    first.name.textEdited.emit("Plans ")
    assert first.seen.text() == "A-001, A-002…"
    dialog.add.click()
    assert not dialog.ok.isEnabled() and dialog.said.text() == "A kind has no name."
    new = dialog._rows[-1]
    assert new.remove.isEnabled()
    for field, text in ((new.name, "Fire"), (new.prefix, "F-")):
        field.setText(text)
        field.textEdited.emit(text)
    second.remove.click()
    assert dialog.ok.isEnabled() and not dialog.said.text()
    plans = PlanKind("Plans", "A-", 3)
    assert dialog.kinds == [plans, PlanKind("Fire", "F-")]
    assert dialog.become == {"architecture": plans}


# In the page setups' window


def kinds_done(
    monkeypatch: pytest.MonkeyPatch, does: Callable[[PlanKindsDialog], None]
) -> list[PlanKindsDialog]:
    seen = []

    def run(dialog: PlanKindsDialog) -> int:
        seen.append(dialog)
        does(dialog)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(PlanKindsDialog, "exec", run)
    return seen


def test_a_sheet_is_given_its_kind(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    document = world.document
    document.rename_layout(world.first, "A-02 Plan")
    dialog = group_of(world, qtbot)
    kinds = [dialog.kinds.itemText(row) for row in range(dialog.kinds.count())]
    assert kinds == ["No kind", "Architecture", "Structures", "Plumbing", "Electrical"]
    assert dialog.kinds.currentIndex() == 0
    before = document.undo_history
    at(dialog.kinds, 2)
    sheet = of(document, world.first)
    assert sheet.name == "S-01 Plan" and kind_of(document, sheet.id) == STRUCTURES
    assert dialog.notice.text() == "The sheet is now called S-01 Plan."
    assert dialog.layouts.currentText() == "S-01 Plan" and dialog.kinds.currentIndex() == 2
    assert len(document.undo_history) == len(before) + 1
    at(dialog.kinds, 0)
    assert of(document, world.first).name == "Plan" and kind_of(document, sheet.id) is None


def test_the_kinds_are_changed_from_there(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    document, templates = world.document, world.templates
    draft = TemplateDraft(drafting(world.application), "Office", DEFAULT_PAPER)
    draft.set_kind(ARCHITECTURE)
    templates.save(draft.document, "Office")
    draft.close()
    document.set_sheet_kind(world.first, STRUCTURES.core())
    document.rename_layout(world.first, "S-01 Slabs")
    dialog = group_of(world, qtbot)

    def change(asked: PlanKindsDialog) -> None:
        enabled = [row.remove.isEnabled() for row in asked._rows]
        assert enabled == [False, False, True, True], "a template's, a sheet's"
        for row, prefix in zip(asked._rows, ("ARQ-", "EST-"), strict=False):
            row.prefix.setText(prefix)
        asked._rows[3].remove.click()

    document.rename_layout(world.second, "S-07 Beams")
    document.set_sheet_kind(world.second, STRUCTURES.core())
    kinds_done(monkeypatch, change)
    dialog.edit_kinds.click()
    assert of(document, world.first).name == "EST-01 Slabs"
    assert [each.prefix for each in KindsFile(templates.folder).load()] == ["ARQ-", "EST-", "P-"]
    found = templates.find("Office")
    assert found is not None
    with opened(world.application, found) as (source, sheet):
        assert kind_of(source, sheet.id) == PlanKind("Architecture", "ARQ-")
    assert dialog.kinds.count() == 4 and dialog.notice.text() == "The kinds of plan are changed."
    assert of(document, world.second).name == "EST-07 Beams"
    # Nothing to do in the drawing is no step of it.
    before = document.undo_history
    kinds_done(monkeypatch, lambda _asked: None)
    dialog.edit_kinds.click()
    assert document.undo_history == before
    kinds_done(monkeypatch, lambda asked: asked.again.setChecked(True))
    dialog.edit_kinds.click()
    assert of(document, world.second).name == "EST-02 Beams"


def test_a_kind_nobody_else_has_is_shown(qtbot: QtBot) -> None:
    choice = Choice("page.kind")
    qtbot.addWidget(choice)
    fill_kinds(choice, [ARCHITECTURE])
    choose_kind(choice, PlanKind("ARCHITECTURE", "X-"))
    assert choice.currentText() == "Architecture" and choice.count() == 2
    choose_kind(choice, STRUCTURES)
    assert choice.currentData() == STRUCTURES and choice.count() == 3
    choose_kind(choice, None)
    assert choice.currentData() is None


# In the templates


def test_a_template_has_a_kind(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(tmp_path)
    document = world.document
    document.rename_layout(world.first, "A-02 Plan")
    dialog = group_of(world, qtbot)

    def change(editor: SheetTemplateEditor) -> None:
        assert editor.next.text() == "Its sheets are not numbered."
        at(editor.kinds, 1)
        assert editor.next.text() == "The next sheet will be A-01."
        editor.name.setText("Office")

    def other(editor: SheetTemplateEditor) -> None:
        assert editor.kinds.currentText() == "Architecture"
        at(editor.kinds, 2)

    edits(monkeypatch, change, other)
    dialog.templates.new.click()
    pick(dialog, "Office")
    dialog.templates.use.click()
    assert of(document, world.first).name == "A-02 Plan"
    assert dialog.notice.text() == "A-02 Plan uses Office."
    # A number of another kind, written by hand, goes.
    document.rename_layout(world.first, "S-05 Plan")
    document.set_sheet_kind(world.first, None)
    dialog.templates.use.click()
    assert of(document, world.first).name == "A-01 Plan"
    assert dialog.notice.text() == "A-01 Plan uses Office."
    # Those made with it follow it.
    answers(monkeypatch, "Change the Sheets")
    dialog.templates.modify.click()
    assert of(document, world.first).name == "S-01 Plan"


def test_one_without_a_kind_leaves_the_sheets_name(qtbot: QtBot, tmp_path: Path) -> None:
    world = World(tmp_path)
    office(world)
    world.document.set_sheet_kind(world.first, STRUCTURES.core())
    dialog = group_of(world, qtbot)
    pick(dialog, "Office")
    dialog.templates.use.click()
    assert of(world.document, world.first).name == "A-02"
    assert kind_of(world.document, world.first) == STRUCTURES


def test_new_sheets_and_copies_are_numbered(tmp_path: Path) -> None:
    ui = FakeUi()
    h = harness(ui)
    folder = tmp_path / "mine"
    h.runner.context.sheet_templates = folder
    document = h.session.new_document()
    document.set_scale_unit(6)
    draft = TemplateDraft(drafting(h.session.app), "Office", DEFAULT_PAPER)
    draft.set_kind(ARCHITECTURE)
    template: SheetTemplate = SheetTemplates(folder).save(draft.document, "Office")
    draft.close()
    ui.layouts_answer = lambda _source, _draw: [template.path, template.path]
    h.run("LAYOUT", "Template")
    assert names(document) == ["Layout1", "A-01", "A-02"]
    second = document.layouts[2]
    document.rename_layout(second.id, "A-02 Roof")
    h.run("LAYOUT", "Copy", "A-02 Roof", "")
    assert names(document) == ["Layout1", "A-01", "A-02 Roof", "A-03 Roof"]
    assert kind_of(document, document.layouts[3].id) == ARCHITECTURE
    # And from the menu of its tab.
    context, chosen = h.runner.context, document.layouts[3].id
    for _ in duplicate_layout(context, document, chosen):
        pass
    assert names(document)[4] == "A-04 Roof"
