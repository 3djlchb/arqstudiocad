"""How the texts of a table's cells are set, from the Table Editor tab: in
lines or in one, turned, smaller, justified, centered over others (ADR 0069
D5, delivery 5e)."""

import itertools
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot
from test_table_editor import A2, A3, B3, C4, TITLE, Key
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.core import CadApplication, CadTableCell
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.ribbon import IconList
from arqstudiocad.ui.table_tools import refusal

LONG = "a long line of text for one cell"


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    set_language("en")


def cell(table: Editor, row: int, column: int) -> CadTableCell:
    found = table.document.table_cell(table.table, row, column)
    assert found is not None
    return found


def heights(table: Editor) -> list[float]:
    rows = table.document.table_grid(table.table).rows
    return [round(abs(b - a), 6) for a, b in itertools.pairwise(rows)]


def enabled(table: Editor, tool: str) -> bool:
    return table.window.table_tools.actions[f"table:{tool}"].isEnabled()


def button(table: Editor, name: str) -> QToolButton:
    group = next(g for g in ribbon(table.window).groups if g.group.name == "table_alignment")
    return next(b for b in group.buttons if b.objectName() == f"ribbon_button_{name}")


def test_a_long_text_goes_in_lines_or_in_one(table: Editor) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [(2, 0, LONG)]))
    assert heights(table)[2] > 9
    table.click(A3)
    assert table.all_pressed() == {"top", "center", "wrap", "flat"}
    steps = len(table.steps)
    wrap = button(table, "table_wrap")
    assert wrap.isChecked()
    wrap.click()
    assert len(table.steps) == steps + 1
    assert heights(table)[2] == 9 and cell(table, 2, 0).fitting == "line"
    assert not wrap.isChecked() and "wrap" not in table.all_pressed()
    wrap.click()
    assert heights(table)[2] > 9 and cell(table, 2, 0).fitting == "wrap"
    assert wrap.isChecked()


def test_a_text_shrinks_until_it_fits_or_goes_back_to_its_lines(table: Editor) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [(2, 0, LONG)]))
    table.click(A3)
    table.run("shrink")
    assert cell(table, 2, 0).fitting == "shrink" and heights(table)[2] == 9
    assert table.all_pressed() == {"top", "center", "shrink", "flat"}
    table.run("wrap")
    assert cell(table, 2, 0).fitting == "wrap", "the one takes off the other"
    table.run("shrink")
    table.run("shrink")
    assert cell(table, 2, 0).fitting == "wrap"


def test_a_text_is_turned_or_its_letters_go_one_under_another(table: Editor) -> None:
    table.click(A3)
    for tool, quarters, stacked in (
        ("turn_up", 1, False),
        ("stack", 0, True),
        ("turn_down", 3, False),
        ("flat", 0, False),
    ):
        table.run(tool)
        now = cell(table, 2, 0)
        assert (now.quarters, now.stacked) == (quarters, stacked), tool
        ways = {"turn_up", "turn_down", "stack", "flat"}
        assert table.all_pressed() & ways == {tool}
    # Pressed again it stays: there is always one of them.
    steps = len(table.steps)
    table.run("flat")
    assert "flat" in table.all_pressed() and len(table.steps) == steps


def test_a_text_is_justified_and_a_side_takes_it_off(table: Editor) -> None:
    table.click(A3)
    table.run("left")
    table.run("stack")
    justify = button(table, "table_justify")
    justify.click()
    now = cell(table, 2, 0)
    assert now.justified and not now.stacked and now.text == "1"
    assert justify.isChecked()
    assert table.all_pressed() == {"top", "justify", "wrap", "flat"}, "no side is"
    justify.click()
    assert not cell(table, 2, 0).justified and table.pressed() == {"top", "left"}
    justify.click()
    table.run("right")
    assert not cell(table, 2, 0).justified and table.pressed() == {"top", "right"}


def test_a_text_is_centered_over_cells_of_its_row_or_its_column(table: Editor) -> None:
    table.click(A3)
    assert not enabled(table, "across_row") and not enabled(table, "across_column")
    table.drag(A3, B3)
    assert enabled(table, "across_row") and not enabled(table, "across_column")
    table.run("across_row")
    assert [cell(table, 2, c).over for c in range(3)] == ["row", "row", None]
    assert table.pressed() == {"top", "across_row"}, "no side is"
    # One of them can leave it.
    table.click(A3)
    assert enabled(table, "across_row") and not enabled(table, "across_column")
    table.run("across_row")
    assert [cell(table, 2, c).over for c in range(2)] == [None, "row"]
    assert table.pressed() == {"top", "center"} and not enabled(table, "across_row")
    # Both ways can be chosen; one at a time is had.
    table.drag(A3, C4)
    assert enabled(table, "across_row") and enabled(table, "across_column")
    table.run("across_column")
    assert {cell(table, r, c).over for r in (2, 3) for c in range(3)} == {"column"}
    assert table.pressed() == {"center", "across_column"}
    table.run("bottom")
    assert cell(table, 2, 0).over is None and table.pressed() == {"bottom", "center"}
    table.run("across_row")
    table.run("left")
    assert cell(table, 2, 0).over is None and table.pressed() == {"bottom", "left"}


def test_a_title_is_not_centered_over_others(table: Editor) -> None:
    table.drag(TITLE, TITLE)
    said = "Titles and merged cells are not centered across others."
    assert refusal("titles and merged cells are not centered over others") == said
    assert enabled(table, "across_row"), "it is over its three columns"
    table.run("across_row")
    assert said in table.said


def test_a_row_is_made_as_high_as_its_texts(table: Editor) -> None:
    table.edit(lambda d: d.set_table_sizes(table.table, rows=[(2, 30)], columns=[(0, 80)]))
    table.click(A3)
    table.run("fit_rows")
    assert heights(table) == pytest.approx([11, 9, 9, 9])
    grid = table.document.table_grid(table.table)
    assert grid.columns[1] - grid.columns[0] == pytest.approx(80), "the columns stay"


def test_nothing_is_pressed_without_a_cell(table: Editor) -> None:
    table.click(A3)
    table.key(Key.Key_Escape)
    assert table.all_pressed() == set()
    assert not enabled(table, "across_row") and not enabled(table, "across_column")


def test_the_button_lists_them_by_name(table: Editor) -> None:
    table.click(A3)
    wrap = button(table, "table_wrap")
    assert wrap.popupMode() == QToolButton.ToolButtonPopupMode.MenuButtonPopup
    menu = wrap.menu()
    assert isinstance(menu, IconList) and len(menu.items) == 9
    for language, named in (
        ("en", ("Vertical", "Center Across Selection", "Fit Row Height")),
        ("es", ("Vertical", "Centrar en la selección", "Ajustar alto de fila")),
    ):
        table.window.change_language(language)
        menu.aboutToShow.emit()
        (branch,) = menu.branches
        branch.open_beside()
        texts = [one.accessibleName() for one in menu.buttons]
        assert (texts[0], texts[4], texts[-1]) == named
        assert all(not one.icon().isNull() for one in menu.buttons)
    table.window.change_language("en")


def test_it_is_kept_in_the_file(table: Editor, tmp_path: Path) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [(2, 0, LONG), (2, 1, "")]))
    table.click(A3)
    table.run("wrap")
    table.click(A2)
    table.run("stack")
    path = tmp_path / "table.dwg"
    table.document.save(str(path))
    again = CadApplication().open_document(str(path))
    first, second = (again.table_cell(table.table, row, 0) for row in (2, 1))
    assert first is not None and second is not None
    assert (first.fitting, second.stacked) == ("line", True)


@pytest.mark.parametrize("wrong", ["lines", ""])
def test_a_name_that_is_none_is_refused(table: Editor, wrong: str) -> None:
    box = (2, 0, 2, 1)
    with pytest.raises(ValueError, match="no fitting"):
        table.document.fit_table_text(table.table, box, wrong)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="no way"):
        table.document.center_table_text(table.table, box, wrong)  # type: ignore[arg-type]
