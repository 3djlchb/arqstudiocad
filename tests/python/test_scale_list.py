"""The drawing's list of scales (ADR 0073 D2, delivery 3): what the core
gives of it, SCALELISTEDIT and -SCALELISTEDIT, and its place among the
scales of a viewport."""

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from test_blocks import Harness
from test_layout_viewports import last, viewports
from test_layout_viewports import on_sheet as sheet_harness
from test_layout_viewports_window import first
from test_layouts_work import UNLOCKED, on_sheet
from ui_fakes import QuietUi

from arqstudiocad.core import (
    CadApplication,
    CadDocument,
    InvalidOperationError,
    usual_scales_in,
)
from arqstudiocad.scale_lists import (
    ScaleListEdit,
    ScaleListError,
    exact_number,
    short_number,
    used_text,
)

type Numbers = tuple[float, float]


def in_unit(document: CadDocument, unit: int) -> None:
    document.set_units(document.units.replace(insertion_units=unit))


def numbers(document: CadDocument) -> dict[str, Numbers]:
    return {scale.name: (scale.paper, scale.drawing) for scale in document.scale_list().scales}


# What the core gives


@pytest.mark.parametrize(
    ("unit", "ten", "hundred"),
    [(4, (1, 10), (1, 100)), (5, (10, 10), (10, 100)), (6, (1000, 10), (1000, 100))],
)
def test_the_list_is_configured_by_the_unit(unit: int, ten: Numbers, hundred: Numbers) -> None:
    document = CadApplication().create_document("Plan")
    in_unit(document, unit)
    listed = document.scale_list()
    assert listed.configured and listed.measure == {4: 1, 5: 10, 6: 1000}[unit]
    assert numbers(document)["1:10"] == ten and numbers(document)["1:100"] == hundred
    assert document.usual_scale_rows() == usual_scales_in(unit)
    assert document.configure_scale("1:30") == (listed.measure, 30.0)
    assert document.configure_scale("Detail") is None
    assert [name for name, _ in document.usual_scales()] == [s.name for s in listed.scales]


def test_it_is_written_whole_and_undone_at_once() -> None:
    document = CadApplication().create_document("Plan")
    in_unit(document, 5)
    before = document.scale_list()
    document.set_scale_list([(None, "1:50", 10, 50), (None, "Detail", 10, 3)])
    after = document.scale_list()
    assert numbers(document) == {"Detail": (10, 3), "1:50": (10, 50)}
    assert [scale.reduction for scale in after.scales] == [3, 50]
    assert all(s.id is not None and not s.in_use for s in after.scales)
    assert document.undo_name == "SCALELISTEDIT"
    document.undo()
    assert document.scale_list() == before != after
    document.redo()
    assert document.scale_list() == after
    for wrong in ([(None, "", 1, 1)], [(None, "a", 0, 1)], [(7, "a", 1, 1)]):
        with pytest.raises(InvalidOperationError):
            document.set_scale_list(wrong)
    assert document.scale_list() == after


@pytest.mark.parametrize("suffix", ["dwg", "dxf"])
def test_it_is_saved_with_the_drawing(tmp_path: Path, suffix: str) -> None:
    app = CadApplication()
    document = app.create_document("Plan")
    in_unit(document, 5)
    document.set_scale_list([(None, "1:10", 10, 10)])
    path = tmp_path / f"plan.{suffix}"
    document.save(path)
    assert app.open_document(path).scale_list() == document.scale_list()


# Edited


def edit_of(unit: int = 6) -> tuple[CadDocument, ScaleListEdit]:
    document = CadApplication().create_document("Plan")
    in_unit(document, unit)
    return document, ScaleListEdit(document)


def test_one_is_added_changed_and_taken_away_and_then_written() -> None:
    document, edited = edit_of()
    assert not edited.changed
    row = edited.add(" 1:15 ", 1000, 15)
    assert (row.name, row.reduction) == ("1:15", 15) and edited.changed
    at = edited.rows.index(row)
    assert edited.rows[at - 1].name == "1:10" and edited.rows[at + 1].name == "1:16", "in order"
    row = edited.change(row, "Joint", 1000, 3)
    assert edited.find("joint") is row and edited.find("1:15") is None
    edited.remove(row)
    assert not edited.changed, "as it was"
    edited.remove(edited.rows[0])
    assert "100:1" in numbers(document), "nothing is written yet"
    edited.write()
    assert "100:1" not in numbers(document)


def test_what_cannot_be_is_said_and_changes_nothing() -> None:
    _, edited = edit_of()
    before = list(edited.rows)
    for name, paper, drawing, why in (
        ("", 1000.0, 15.0, "needs its name"),
        ("1:15", 0.0, 15.0, "needs its name"),
        ("1:15", 1000.0, float("nan"), "needs its name"),
        ("1:50", 1000.0, 51.0, "There is a scale 1:50 already"),
        ("Plan", 1000.0, 50.0, "It is there already, called 1:50"),
    ):
        with pytest.raises(ScaleListError, match=why):
            edited.add(name, paper, drawing)
    with pytest.raises(ScaleListError, match="already"):
        edited.change(edited.rows[0], "1:50", 1000, 7)
    assert edited.rows == before


def test_one_in_use_stays_even_going_back_to_the_usual(tmp_path: Path) -> None:
    h, document = sheet_harness(tmp_path)
    h.run("MVIEW", "10,10", "210,130")
    edited = ScaleListEdit(document)
    used = edited.find("1:50")
    assert used is not None and used.in_use and used_text(used) == "2 viewports"
    with pytest.raises(ScaleListError, match="1:50 is in use, by 2 viewports"):
        edited.remove(used)
    with pytest.raises(ScaleListError, match="in use"):
        edited.change(used, "Plan", 1000, 50)
    edited.add("1:15", 1000, 15)
    for row in [row for row in edited.rows if not row.in_use]:
        edited.remove(row)
    edited.reset()
    assert [r.name for r in edited.rows] == [name for name, _, _ in document.usual_scale_rows()]
    assert edited.find("1:50") is used and edited.find("1:15") is None


def test_going_back_the_scales_there_are_the_same_objects() -> None:
    document, edited = edit_of()
    edited.remove(edited.rows[0])
    edited.write()
    edited = ScaleListEdit(document)
    fifty = edited.find("1:50")
    assert fifty is not None and fifty.id is not None
    edited.reset()
    again = edited.find("1:50")
    assert again is not None and again.id == fifty.id
    assert edited.rows[0].id is None and edited.rows[0].name == "100:1"


def test_a_number_is_read_at_a_glance() -> None:
    shown = [short_number(n) for n in (1000.0, 33.33333, 0.25, 0.0833333, 100000.0, 12.0, 0.00125)]
    assert shown == ["1000", "33.33", "0.25", "0.0833", "100000", "12", "0.00125"]
    kept = [exact_number(n) for n in (0.1875, 0.0078125, 1000.0, 1e7, 1.125, 0.02083333333333)]
    assert kept == ["0.1875", "0.0078125", "1000", "10000000", "1.125", "0.020833333"]


# The commands


def test_the_dialog_s_list_is_one_step() -> None:
    def answer(document: CadDocument) -> ScaleListEdit:
        edited = ScaleListEdit(document)
        edited.add("1:15", edited.measure, 15)
        return edited

    ui = QuietUi(scale_list_answer=ScaleListEdit)
    h = Harness(ui)
    h.run("SCALELISTEDIT")
    ui.scale_list_answer = lambda _document: None
    h.run("SCALELISTEDIT")
    assert h.new_steps() == [], "untouched or cancelled, nothing is written"
    assert all(scale.id is None for scale in h.document.scale_list().scales)
    ui.scale_list_answer = answer
    h.run("SCALELISTEDIT")
    assert ui.asked == ["scale list"] * 3 and h.new_steps() == ["SCALELISTEDIT"]
    assert "1:15" in numbers(h.document) and h.runner.active is None


def test_the_prompts_add_delete_list_and_reset() -> None:
    h = Harness(None)
    in_unit(h.document, 6)
    steps = len(h.document.undo_history)
    h.run("-SCALELISTEDIT", "A", "1:15", "", "A", "Joint", "x", "1000=3", "E")
    assert numbers(h.document)["1:15"] == (1000, 15) and numbers(h.document)["Joint"] == (1000, 3)
    assert h.document.undo_history[steps:] == ["SCALELISTEDIT"], "one step for all"
    h.run("-SCALELISTEDIT", "D", "joint", "D", "Nobody", "R", "N", "E")
    assert "Joint" not in numbers(h.document) and "1:15" in numbers(h.document)
    h.run("-SCALELISTEDIT", "R", "Y", "?", "E")
    assert list(numbers(h.document)) == [name for name, _, _ in usual_scales_in(6)]
    now = len(h.document.undo_history)
    h.run("-SCALELISTEDIT", "?", "")
    assert len(h.document.undo_history) == now and h.runner.active is None


def test_cancelled_at_the_prompts_nothing_changes() -> None:
    h = Harness(None)
    before = h.document.scale_list()
    h.run("-SCALELISTEDIT", "A", "1:15", "")
    h.runner.cancel()
    assert h.document.scale_list() == before


# Where the viewports take it


def test_a_scale_of_the_list_is_the_viewports_too(tmp_path: Path) -> None:
    h, document = sheet_harness(tmp_path)
    document.set_scale_list([*rows_of(document), (None, "1:33", 1000, 33)])
    assert ("1:33", 33.0) in document.usual_scales()
    h.session.select(document, [viewports(document)[0].id])
    h.run("VPSCALE", "1:37")
    assert last(document).reduction == pytest.approx(37)
    listed = {s.name: s for s in document.scale_list().scales}
    assert listed["1:37"].viewports == 1 and listed["1:37"].paper == 1000, "it is in the list"
    h.run("U")
    assert "1:37" not in numbers(document), "undone with the viewport"


def rows_of(document: CadDocument) -> list[tuple[int | None, str, float, float]]:
    return [(s.id, s.name, s.paper, s.drawing) for s in document.scale_list().scales]


def test_a_metre_at_1_10_in_centimetres_is_a_tenth_on_the_paper(tmp_path: Path) -> None:
    h, document = sheet_harness(tmp_path)
    in_unit(document, 5)
    assert numbers(document)["1:10"] == (10, 10)
    h.session.select(document, [viewports(document)[0].id])
    h.run("VPSCALE", "1:10")
    factor = last(document).factor
    assert factor is not None and 100 * factor == pytest.approx(100)


def test_the_menu_of_a_viewport_ends_with_the_list_and_the_units(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, [viewport])
    tools = window.viewport_tools
    names = [a.objectName() for a in tools.scale_menu(window).actions() if a.objectName()]
    assert names[-3:] == ["scale:other", "scale:list", "scale:units"]
    ran: list[str] = []
    tools.run = ran.append
    for action in tools.scale_menu(window).actions():
        if action.objectName() in ("scale:other", "scale:list", "scale:units"):
            action.trigger()
    assert ran == ["VPSCALE", "SCALELISTEDIT", "UNITS"]
    tools.idle = lambda: False
    tools.scale_menu(window).actions()[-1].trigger()
    assert len(ran) == 3, "not while a command runs"
    tools.idle = lambda: True
    tools.scale_to(33.0)
    assert first(document).reduction == pytest.approx(33)
    checked = [a.text() for a in tools.scale_menu(window).actions() if a.isChecked()]
    assert checked == ["1:33"], "the one chosen is offered from now on"


def test_it_is_in_the_format_menu(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    assert window.command_actions["SCALELISTEDIT"] in window._format_menu.actions()
