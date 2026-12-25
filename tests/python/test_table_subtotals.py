"""Subtotals and the total row of a table (ADR 0069 D7), from the Table Editor
tab: the dialog, what the tools ask for and what they show."""

from collections.abc import Iterator
from typing import Literal

import pytest
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QToolButton, QWidget
from pytestqt.qtbot import QtBot
from test_table_editor import A3
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import subtotals_dialog
from arqstudiocad.ui.subtotals_dialog import (
    Subtotals,
    SubtotalsDialog,
    ask_subtotals,
    column_names,
    proposed,
)

type Answer = Subtotals | Literal["remove"] | None

ROWS = ["door 2 10", "window 1 30", "door 3 20"]
GROUPED = [
    "T T T",
    "A B C",
    "door 2 10",
    "door 3 20",
    "Total door 5 30",
    "window 1 30",
    "Total window 1 30",
    "Grand Total 6 60",
]


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    """The sheet of the other tests, its data rows those of ``ROWS``."""
    made = Editor(qtbot)
    made.edit(lambda d: d.insert_table_rows(made.table, 3, 1, True))
    texts = [
        (row + 2, column, text)
        for row, said in enumerate(ROWS)
        for column, text in enumerate(said.split())
    ]
    made.edit(lambda d: d.set_table_cells(made.table, texts))
    yield made
    set_language("en")


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[Answer]:
    """What the dialog is answered, one after another; the column it was
    opened with is kept in place of each."""
    given: list[Answer] = []

    def ask(
        document: CadDocument, table: int, column: int, parent: QWidget | None = None
    ) -> Answer:
        return given.pop(0)

    monkeypatch.setattr(subtotals_dialog, "ask_subtotals", ask)
    return given


def says(table: Editor) -> list[str]:
    """What the rows show: a formula, what it gives."""
    grid = table.document.table_grid(table.table)
    shown = [
        [table.document.table_cell(table.table, row, column).shown or "." for column in range(3)]
        for row in range(len(grid.rows) - 1)
    ]
    return [" ".join(row) for row in shown]


def dialog(table: Editor, column: int = 0, has: bool = False) -> SubtotalsDialog:
    document = table.document
    numbers = [i for i, (_, has_any) in enumerate(document.table_columns(table.table)) if has_any]
    start = proposed(document, table.table, column)
    return SubtotalsDialog(column_names(document, table.table), numbers, start, has)


def ok(shown: SubtotalsDialog) -> bool:
    return shown.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


# The tools


def test_subtotals_group_the_rows_in_one_step(table: Editor, answers: list[Answer]) -> None:
    answers.append(Subtotals(0, "sum", (1, 2)))
    table.click(A3)
    done = len(table.steps)
    table.run("subtotals")
    assert says(table) == GROUPED
    assert len(table.steps) == done + 1
    assert table.cells.cell == (2, 0), "the table is still being edited"
    assert "total_row" in table.pressed()
    answers.append(None)
    table.run("subtotals")
    assert len(table.steps) == done + 1, "cancelled"
    # Taken out from a row there no longer is, the last one is selected.
    table.cells.select_box((7, 1, 7, 1))
    answers.append("remove")
    table.run("subtotals")
    assert says(table)[2:] == ["door 2 10", "door 3 20", "window 1 30"]
    assert table.cells.cell == (4, 1)
    assert "total_row" not in table.pressed()


def test_the_cells_have_the_keyboard_after_the_dialog(
    table: Editor, monkeypatch: pytest.MonkeyPatch
) -> None:
    table.click(A3)
    given: list[bool] = []
    monkeypatch.setattr(subtotals_dialog, "ask_subtotals", lambda *_: None)
    monkeypatch.setattr(table.cells, "focus", lambda: given.append(True))
    table.run("subtotals")
    assert given == [True]


def test_they_are_named_in_the_user_s_language(table: Editor, answers: list[Answer]) -> None:
    set_language("es")
    table.click(A3)
    answers.append(Subtotals(0, "average", (2,), sort=False, total=False))
    table.run("subtotals")
    assert says(table)[3:5] == ["Total door . 10", "window 1 30"]
    table.run("total_row")
    assert says(table)[-1] == "Total general 6 60"


def test_subtotals_changed_by_hand_to_the_greatest_are_offered_as_sums(
    table: Editor, answers: list[Answer]
) -> None:
    table.click(A3)
    answers.append(Subtotals(0, "average", (1, 2)))
    table.run("subtotals")
    assert proposed(table.document, table.table, 0).function == "average"
    table.cells.select_box((4, 1, 4, 2))
    table.run("max")
    assert says(table)[4] == "Total door 3 20"
    assert proposed(table.document, table.table, 0) == Subtotals(0, "sum", (1, 2))


def test_the_total_row_is_put_in_and_taken_out(table: Editor) -> None:
    table.click(A3)
    assert "total_row" not in table.pressed()
    table.run("total_row")
    assert says(table)[-1] == "Total 6 60"
    assert "total_row" in table.pressed()
    table.cells.select_box((5, 1, 5, 1))
    table.run("average")
    assert says(table)[-1] == "Total 2 60"
    table.run("total_row")
    assert says(table)[2:] == ROWS
    assert table.cells.cell == (4, 1)
    assert "total_row" not in table.pressed()


def test_a_table_with_no_numbers_says_so(table: Editor) -> None:
    texts = [(row, column, "x") for row in range(2, 5) for column in range(3)]
    table.edit(lambda d: d.set_table_cells(table.table, texts))
    table.click(A3)
    table.run("total_row")
    assert table.said == "There are no numbers here to add up."
    assert "total_row" not in table.pressed(), "its click pressed it"


def test_what_is_not_grouped_or_sorted_is_said(table: Editor, answers: list[Answer]) -> None:
    table.click(A3)
    answers.append(Subtotals(0, "sum", (1, 2)))
    table.run("subtotals")
    table.click(A3)
    table.run("sort_down")
    assert table.said == "Remove the subtotals to sort these rows."
    answers.append("remove")
    table.run("subtotals")
    table.edit(lambda d: d.merge_table_cells(table.table, (2, 0, 3, 0), "all"))
    answers.append(Subtotals(0, "sum", (1, 2)))
    table.run("subtotals")
    assert table.said == ("Rows with cells merged down cannot have subtotals: unmerge them first.")


def test_a_table_made_from_the_blocks_is_configured(
    table: Editor, answers: list[Answer], monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[int] = []
    tools = table.window.table_tools
    tools.configure.disconnect()
    tools.configure.connect(asked.append)
    table.click(A3)
    monkeypatch.setattr(type(table.cells), "from_blocks", lambda cells: True)
    table.run("subtotals")
    assert asked == [table.table] and not answers


def test_they_are_large_in_the_data_group(table: Editor) -> None:
    table.click(A3)
    group = next(
        g for g in ribbon(table.window).tab_groups("table_editor") if g.group.name == "table_data"
    )
    large = [
        button.objectName()
        for button in group.findChildren(QToolButton)
        if button.objectName() in ("ribbon_button_table_subtotals", "ribbon_button_table_total_row")
    ]
    assert len(large) == 2
    assert group.group.large == {"table:subtotals", "table:total_row"}


# The dialog


def test_it_begins_with_the_last_columns_of_numbers(table: Editor) -> None:
    document = table.document
    table.edit(lambda d: d.set_table_cells(table.table, [(1, 0, "Kind"), (1, 2, "")]))
    assert column_names(document, table.table) == ["Kind", "B", "Column C"]
    assert proposed(document, table.table, 0) == Subtotals(0, "sum", (1, 2))
    # A column of numbers groups nothing: the first one that is none does.
    assert proposed(document, table.table, 2) == Subtotals(0, "sum", (1, 2))
    set_language("es")
    assert column_names(document, table.table)[2] == "Columna C"
    # With numbers in all of them, the selected one groups.
    table.edit(lambda d: d.set_table_cells(table.table, [(2, 0, "4")]))
    assert proposed(document, table.table, 2) == Subtotals(2, "sum", (0, 1))


def test_it_begins_with_those_there_are(table: Editor) -> None:
    document, own = table.document, table.table
    table.edit(lambda d: d.set_table_subtotals(own, 0, "count", [2], "Total {name}", total=None))
    assert proposed(document, own, 1) == Subtotals(0, "count", (2,), total=False)
    table.edit(lambda d: d.set_table_subtotals(own, 0, "average", [1, 2], "x", total="All"))
    assert proposed(document, own, 1) == Subtotals(0, "average", (1, 2))


def test_a_column_that_groups_or_has_no_numbers_is_not_added_up(
    qtbot: QtBot, table: Editor
) -> None:
    shown = dialog(table)
    qtbot.addWidget(shown)
    boxes = shown.column_boxes
    assert [box.isEnabled() for box in boxes] == [False, True, True]
    assert [box.isChecked() for box in boxes] == [False, True, True]
    shown.by_box.setCurrentIndex(1)
    assert [box.isChecked() for box in boxes] == [False, False, True]
    assert [box.isEnabled() for box in boxes] == [False, False, True], "words are not added up"
    assert shown.choice() == Subtotals(1, "sum", (2,))
    # What was chosen comes back with it.
    shown.by_box.setCurrentIndex(0)
    assert [box.isChecked() for box in boxes] == [False, True, True]
    assert ok(shown)
    for box in boxes[1:]:
        box.click()
    assert not ok(shown), "there is nothing to add up"
    boxes[2].click()
    shown.function_box.setCurrentIndex(2)
    shown.sort_box.click()
    shown.total_box.click()
    assert shown.choice() == Subtotals(0, "count", (2,), sort=False, total=False)


def test_it_answers_what_is_asked(table: Editor, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[bool] = []

    def run(shown: SubtotalsDialog) -> int:
        seen.append(shown.remove_button.isEnabled())
        if len(seen) == 1:
            shown.accept()
        elif len(seen) == 2:
            shown.reject()
        else:
            shown.remove_button.click()
        return shown.result()

    monkeypatch.setattr(QDialog, "exec", run)
    document, own = table.document, table.table
    assert ask_subtotals(document, own, 0) == Subtotals(0, "sum", (1, 2))
    assert ask_subtotals(document, own, 0) is None
    table.edit(lambda d: d.set_table_total(own, "Total"))
    assert ask_subtotals(document, own, 0) == "remove"
    assert seen == [False, False, True]


def test_the_core_s_errors(table: Editor) -> None:
    document, own = table.document, table.table
    assert document.table_totals(own) == ([], None)
    with pytest.raises(ValueError, match="adds up nothing"):
        document.set_table_subtotals(own, 0, "most", [1], "x")  # type: ignore[arg-type]
