"""The Clipboard and Data groups of the Table Editor tab (ADR 0069 D5): cells
copied, cut and pasted, with other programs too, the Format Painter, the fill
handle, sorting, and what the status bar says of the cells selected."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QMimeData
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_table_editor import A2, A3, B2, B3, C4, SHIFT, Key
from test_table_tools import LETTER_A, LETTER_C, OUTSIDE, Editor, names
from test_workspaces import ribbon

from arqstudiocad.block_tables import template_table
from arqstudiocad.core import CadBlockData, CadCellClip, CadColor, CadError
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.table_editor import CHOSEN, CellBox
from arqstudiocad.ui.table_tools import CELLS_TYPE

A4, B4, C3 = (25, -33), (75, -33), (125, -24)
#: The last corner of B3.
CORNER = (100, -29)


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    QApplication.clipboard().clear()
    yield Editor(qtbot)
    QApplication.clipboard().clear()
    set_language("en")


def given(text: str) -> None:
    """Another program's text in the clipboard."""
    QApplication.clipboard().setText(text)


def taken() -> str:
    return QApplication.clipboard().text()


def box(table: Editor) -> CellBox | None:
    return table.cells.cells


def test_cells_are_copied_and_pasted_with_how_they_look(table: Editor) -> None:
    table.click(B3)
    table.run("bold")
    table.drag(B3, C3)
    table.run("copy")
    assert taken() == "2\t3"
    table.click(A4)
    done = len(table.steps)
    table.run("paste")
    assert table.says() == ["T . .", "A B C", "1 2 3", "2 3 6"]
    assert table.document.table_cell(table.table, 3, 0).bold
    assert box(table) == (3, 0, 3, 1), "what was pasted is selected"
    assert len(table.steps) == done + 1
    # Once more, elsewhere: the copy stays.
    table.click(B3)
    table.run("paste")
    assert table.says()[2] == "1 2 3"


def test_the_keys_are_the_usual_ones_while_a_cell_is_selected(table: Editor) -> None:
    actions = table.window.table_tools.actions
    keys = {
        name: actions[f"table:{name}"].shortcut().toString()
        for name in ("copy", "cut", "paste", "fill_down")
    }
    assert keys == {"copy": "Ctrl+C", "cut": "Ctrl+X", "paste": "Ctrl+V", "fill_down": "Ctrl+D"}
    assert not any(actions[f"table:{name}"].isEnabled() for name in keys)
    table.click(B3)
    assert all(actions[f"table:{name}"].isEnabled() for name in keys)


def test_a_spreadsheet_s_text_is_pasted_and_adds_the_rows_it_needs(table: Editor) -> None:
    table.click(B4)
    given('7\t"two\nlines"\r\n8\t9\r\n')
    table.run("paste")
    assert table.rows == 5
    assert table.text(3, 1) == "7" and table.text(3, 2) == "two\nlines"
    assert table.says()[4] == ". 8 9"
    assert box(table) == (3, 1, 4, 2)
    # And what is copied after it is the clipboard's, not the cells copied
    # before.
    table.click(A3)
    table.run("copy")
    given("x")
    table.click(B3)
    table.run("paste")
    assert table.text(2, 1) == "x"


def test_a_copy_of_another_window_is_only_its_text(table: Editor) -> None:
    data = QMimeData()
    data.setText("8")
    data.setData(CELLS_TYPE, b"another one")
    table.click(A3)
    table.run("copy")
    QApplication.clipboard().setMimeData(data)
    table.click(B3)
    table.run("paste")
    assert table.text(2, 1) == "8"


def test_what_cannot_be_pasted_is_said(table: Editor) -> None:
    table.click(B3)
    table.run("paste")
    assert table.said == "There are no cells and no text to paste."
    given("1\t2\t3")
    table.run("paste")
    assert table.said.startswith("The copied cells are wider than the table from here")
    given("1\t2")
    table.click((75, -5.5))
    table.run("paste")
    assert table.said.startswith("The copied cells do not fit the merged ones")
    table.click(B3)
    given("x\n" * 60_000)
    table.run("paste")
    assert table.said == "A table cannot have so many cells."
    assert len(table.steps) == table.done


def test_cutting_empties_the_cells_or_does_nothing(table: Editor) -> None:
    table.click(B3)
    table.drag(B3, C4)
    table.run("cut")
    assert taken() == "2\t3\n5\t6"
    assert table.says()[2:] == ["1 . .", "4 . ."]
    assert len(table.steps) == table.done + 1
    table.click(A3)
    table.run("paste")
    assert table.says()[2:] == ["2 3 .", "5 6 ."]

    done, kept = len(table.steps), taken()
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    table.run("cut")
    assert table.said == "This table is on a locked layer."
    assert taken() == kept and table.says()[2] == "2 3 ."
    table.run("copy")
    assert taken() == "2\t3\n5\t6"
    assert len(table.steps) == done + 1


def test_a_cell_of_the_blocks_is_copied_but_not_cut(table: Editor) -> None:
    document = table.document
    line, _ = document.add_line((0, 200), (1, 200))
    document.create_block("CHAIR", (0, 200), [line])
    document.set_block_data("CHAIR", CadBlockData(category="Seats", cost="12.5", currency="USD"))
    table.edit(lambda d: d.insert_block("CHAIR", (300, 300))[1])
    made, changes = document.add_block_table((0, 100), template_table("budget"))
    table.window.session.report(document, changes)
    grid = document.table_grid(made)
    [(row, column), *_] = [
        (row, column)
        for row in range(len(grid.rows) - 1)
        for column in range(len(grid.columns) - 1)
        if document.table_cell(made, row, column).hold == "tied"
        and document.table_cell(made, row, column).text
    ]
    text = document.table_cell(made, row, column).text
    assert table.cells.select(made, row, column)
    table.run("cut")
    assert "comes from the drawing's blocks" in table.said and taken() == ""
    table.run("copy")
    assert taken() == text
    for tool in ("paste", "sort_up"):
        table.window.command_window.history.clear()
        if tool == "paste":
            given("other")
        table.run(tool)
        assert "Configure Block Table" in table.said, tool
    table.click(B3)
    given(text)
    table.run("paste")
    assert table.text(2, 1) == text


def test_what_is_being_written_is_copied_and_pasted_as_text(table: Editor) -> None:
    table.double_click(B3)
    editor = table.cells.editor
    assert editor is not None
    editor.setFocus()
    editor.selectAll()
    table.run("copy")
    assert taken() == "2" and table.cells.writing
    given("99")
    table.run("paste")
    assert table.cells.writing and editor.toPlainText() == "99"
    editor.selectAll()
    table.run("cut")
    assert editor.toPlainText() == "" and taken() == "99"


def test_the_format_painter_gives_the_next_cells_the_format_once(table: Editor) -> None:
    table.click(B3)
    table.run("currency")
    table.run("format_painter")
    assert table.said.startswith("Format Painter: click a cell")
    assert "format_painter" in table.pressed()
    table.drag(A3, A4)
    shown = [table.document.table_cell(table.table, row, 0).shown for row in (2, 3)]
    assert shown == ["$ 1.00", "$ 4.00"]
    assert "format_painter" not in table.pressed() and table.cells.brush is None
    table.click(C3)
    assert table.document.table_cell(table.table, 2, 2).shown == "3"
    # With a click, and over a column by its letter: not its title.
    table.click(B3)
    table.run("format_painter")
    table.click(C3)
    assert table.document.table_cell(table.table, 2, 2).shown == "$ 3.00"
    table.run("format_painter")
    table.click(LETTER_C[0], shift=LETTER_C[1])
    assert table.document.table_cell(table.table, 3, 2).shown == "$ 6.00"
    assert table.document.table_cell(table.table, 0, 0).number is None


def test_the_format_painter_is_given_up(table: Editor) -> None:
    table.click(B3)
    table.run("bold")
    done = len(table.steps)
    table.run("format_painter")
    table.key(Key.Key_Escape)
    assert table.cells.brush is None and "format_painter" not in table.pressed()
    assert box(table) == (2, 1, 2, 1), "Esc gives up only that"
    table.run("format_painter")
    table.run("format_painter")
    assert table.cells.brush is None
    table.run("format_painter")
    table.click(OUTSIDE)
    table.click(A3)
    assert len(table.steps) == done


def test_the_fill_handle_copies_the_cells_the_way_it_is_dragged(table: Editor) -> None:
    table.click(B3)
    table.run("bold")
    table.drag(CORNER, B4)
    assert table.says()[3] == "4 2 6"
    assert table.document.table_cell(table.table, 3, 1).bold
    assert box(table) == (2, 1, 3, 1)
    # Both rows, at their left, in one step.
    done = len(table.steps)
    table.drag((100, -38), A3)
    assert table.says()[2:] == ["2 2 3", "2 2 6"]
    assert len(table.steps) == done + 1
    # Further across than down: only across.
    table.click(A3)
    table.drag((50, -29), C4)
    assert table.says()[2:] == ["2 2 2", "2 2 6"]
    assert box(table) == (2, 0, 2, 2) and len(table.steps) == done + 2
    # Further up than across: only up.
    table.click(B4)
    table.drag((100, -38), A2)
    assert table.says()[1:] == ["A 2 C", "2 2 2", "2 2 6"]
    # Back to where it was, or only pressed: nothing.
    table.click(C4)
    table.drag((150, -38), C4)
    table.click((150, -38))
    assert box(table) == (3, 2, 3, 2) and len(table.steps) == done + 3


def test_the_handle_is_seen_and_where_it_goes(table: Editor) -> None:
    from arqstudiocad.ui.overlay import Overlay, Polygon, Stroke

    def drawn() -> tuple[int, int]:
        out = Overlay()
        table.cells.draw(out)
        squares = [i for i in out.items if isinstance(i, Polygon) and i.color == CHOSEN]
        frames = [i for i in out.items if isinstance(i, Stroke) and i.color == CHOSEN]
        return len(squares), len(frames)

    table.click(B3)
    selected = drawn()
    assert table.cells.press(table.view.screen_point(CORNER), None)
    table.cells.drag(table.view.screen_point(B4))
    assert drawn() == (selected[0], selected[1] + 1)
    table.cells.release()
    table.double_click(B3)
    assert drawn()[0] == selected[0] - 1, "not while it is written"


def test_fill_down_copies_the_first_row_selected(table: Editor) -> None:
    table.click(A3)
    table.run("fill_down")
    assert table.said == "Select the cell and those below it."
    table.drag(A3, C4)
    table.run("fill_down")
    assert table.says()[2:] == ["1 2 3", "1 2 3"]
    table.click(LETTER_A[0], shift=LETTER_A[1])
    table.run("fill_down")
    assert table.says() == ["T . .", "A B C", "A 2 3", "A 2 3"], "under the title"


def test_the_rows_are_sorted_by_the_column_selected(table: Editor) -> None:
    table.click(C3)
    table.run("sort_down")
    assert table.says() == ["T . .", "A B C", "4 5 6", "1 2 3"]
    table.run("sort_up")
    assert table.says()[2:] == ["1 2 3", "4 5 6"]
    done = len(table.steps)
    table.run("sort_up")
    assert len(table.steps) == done
    table.drag(A3, A4)
    table.run("merge_all")
    table.click(B3)
    table.run("sort_down")
    assert table.said.startswith("Rows with cells merged down cannot be sorted")


def test_the_status_bar_adds_up_what_is_selected(table: Editor) -> None:
    said = table.window.cell_sums
    table.click(B3)
    assert said.isHidden()
    table.drag(B3, C4)
    assert not said.isHidden()
    assert said.text() == "Sum: 16   Average: 4   Count: 4"
    table.window.change_language("es")
    table.click(A3)
    table.click(B3, SHIFT)
    assert said.text() == "Suma: 3   Promedio: 1.5   Recuento: 2"
    table.drag((25, -15), B2)
    assert said.text() == "Recuento: 2"
    table.key(Key.Key_Escape)
    assert said.isHidden()


def test_the_menu_and_the_groups_have_them(table: Editor) -> None:
    table.click(B3)
    menu = table.menu(B3)
    assert names(menu)[:3] == ["cut", "copy", "paste"]
    assert names(menu)[-4:] == ["sort_up", "sort_down", "clear", "block_in_cell"]
    assert menu is not None and menu.actions()[1].text() == "Copy\tCtrl+C"
    menu.actions()[1].trigger()
    assert taken() == "2"
    groups = {g.group.name: g for g in ribbon(table.window).tab_groups("table_editor")}
    buttons = {
        name: [b.objectName().removeprefix("ribbon_button_table_") for b in groups[name].buttons]
        for name in ("table_clipboard", "table_data")
    }
    assert buttons == {
        "table_clipboard": ["paste", "cut", "copy", "format_painter"],
        "table_data": ["subtotals", "total_row", "sort_up", "sort_down", "fill_down"],
    }


def test_a_copy_goes_to_another_drawing(table: Editor) -> None:
    table.click(B3)
    table.run("bold")
    table.window.table_tools.set_fill(CadColor.from_rgb(1, 2, 3))
    table.run("copy")
    table.show(table.window.session.new_document())
    table.table, changes = table.document.add_table((0, 0), 3, 50.0, 2)
    table.window.session.report(table.document, changes)
    assert table.cells.select(table.table, 2, 0)
    table.run("paste")
    cell = table.document.table_cell(table.table, 2, 0)
    assert cell.text == "2" and cell.bold and cell.fill == CadColor.from_rgb(1, 2, 3)


def test_the_core_s_copies(table: Editor) -> None:
    clip = CadCellClip.from_text("a\tb\nc")
    assert clip is not None and clip.size == (2, 2)
    assert clip.text == "a\tb\nc\t" and clip == CadCellClip.from_text("a\tb\nc")
    assert clip.over((0, 0, 3, 0)) == (0, 0, 3, 1)
    assert CadCellClip.from_text("") is None
    assert repr(clip) == "CadCellClip(rows=2, columns=2)"
    sums = table.document.table_sums(table.table, (2, 0, 3, 0))
    assert (sums.count, sums.numbers, sums.sum, sums.average) == (2, 2, "5", "2.5")
    assert repr(sums) == 'CadCellSums(count=2, numbers=2, sum="5", average="2.5")'
    with pytest.raises(CadError):
        table.document.copy_table_cells(table.table, (2, 0, 9, 0))
