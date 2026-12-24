"""Bullets, numbers and indents in the texts of a table's cells, from the
panel of the Alignment group and while writing (ADR 0069 D5, delivery 5f)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QKeyEvent, QPainter, QTextCursor
from PySide6.QtWidgets import QApplication, QToolButton
from pytestqt.qtbot import QtBot
from test_help_popup import explained
from test_table_editor import A3, B3, C4, TITLE, Key
from test_table_tools import Editor
from test_workspaces import ribbon

from arqstudiocad.core import CadApplication, CadTableCell, CadTextList
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.cell_lists import BULLETS, NUMBERS, first_mark, is_numbered
from arqstudiocad.ui.command_icons import list_mark_icon
from arqstudiocad.ui.ribbon import NamePanel
from arqstudiocad.ui.table_editor import CellEditor
from arqstudiocad.ui.table_tools import mark_labels, refusal
from arqstudiocad.workspaces import DropDown, RibbonGroup

ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CTRL = Qt.KeyboardModifier.ControlModifier
Move = QTextCursor.MoveOperation


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    set_language("en")


def cell(table: Editor, row: int, column: int) -> CadTableCell:
    return table.document.table_cell(table.table, row, column)


def write(table: Editor, *texts: tuple[int, int, str]) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [*texts]))


def editor(table: Editor) -> CellEditor:
    found = table.cells.editor
    assert found is not None
    return found


def put_cursor(where: CellEditor, block: int, at: int, to: tuple[int, int] | None = None) -> None:
    """The cursor in a paragraph, or what is selected from there."""
    cursor = where.textCursor()
    for (line, letter), mode in (
        ((block, at), QTextCursor.MoveMode.MoveAnchor),
        (to or (block, at), QTextCursor.MoveMode.KeepAnchor),
    ):
        cursor.setPosition(where.document().findBlockByNumber(line).position() + letter, mode)
    where.setTextCursor(cursor)


def spot(where: CellEditor) -> tuple[int, int]:
    cursor = where.textCursor()
    return cursor.blockNumber(), cursor.positionInBlock()


def key(where: CellEditor, key: Key, held: Qt.KeyboardModifier, text: str = "") -> None:
    where.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, key, held, text))


def panel(table: Editor) -> NamePanel:
    group = next(g for g in ribbon(table.window).groups if g.group.name == "table_alignment")
    assert group.name_panel is not None
    group.name_panel.aboutToShow.emit()
    return group.name_panel


def test_numbers_go_on_down_the_column(table: Editor) -> None:
    write(table, (2, 0, "one\ntwo"), (3, 0, "three"))
    table.click(A3)
    table.cells.select_box((2, 0, 3, 2))
    steps = len(table.steps)
    table.run("numbering")
    assert len(table.steps) == steps + 1
    assert (table.text(2, 0), table.text(3, 0)) == ("1.\tone\n2.\ttwo", "3.\tthree")
    assert table.text(2, 1) == "2" and "stay as they were" in table.said, "a number"
    assert {"numbering", "number_figures", "left"} <= table.all_pressed()
    table.run("number_letters")
    assert table.text(3, 0) == "c)\tthree"
    ways = {f"{tool}" for tool in NUMBERS}
    assert table.all_pressed() & ways == {"number_letters"}
    # All but the number have it: off.
    table.run("numbering")
    assert (table.text(2, 0), table.text(3, 0)) == ("one\ntwo", "three")
    table.run("numbering")
    table.run("number_from_one")
    assert table.text(3, 0) == "a)\tthree"
    table.cells.select_box((3, 0, 3, 0))
    table.run("number_go_on")
    assert table.text(3, 0) == "c)\tthree"
    # While it is written too.
    table.run("number_from_one")
    table.key(Key.Key_F2)
    table.run("number_go_on")
    assert table.written() == "c)\tthree"
    table.cells.finish()
    # The button gives the last one chosen, and takes it off when all have it.
    table.run("numbering")
    assert table.text(3, 0) == "three"
    table.run("numbering")
    assert table.text(3, 0) == "a)\tthree"
    table.run("bullets")
    assert table.text(3, 0) == "•\tthree"
    assert {"bullets", "bullet_dot"} <= table.all_pressed()
    assert "numbering" not in table.all_pressed()
    table.run("bullet_check")
    table.run("numbers_off")
    table.run("bullets")
    assert table.text(3, 0) == "✓\tthree"


def test_what_has_no_list_is_said(table: Editor) -> None:
    table.click(A3)
    steps = len(table.steps)
    for tool, said in (
        ("bullets", "Lists are for texts"),
        ("bullets_off", "There are no bullets or numbers here."),
        ("number_from_one", "There are no numbers here."),
        ("number_go_on", "There are no numbers in the cells above."),
        ("indent_less", "The text is already at the side of the cell."),
    ):
        table.run(tool)
        assert said in table.said, tool
    assert len(table.steps) == steps and not table.pressed() & {"bullets", "numbering"}
    for _ in range(8):
        table.run("indent_more")
    assert cell(table, 2, 0).indent == 8 and len(table.steps) == steps + 8
    table.run("indent_more")
    assert table.said.endswith("The indent is the largest one.")
    table.drag(A3, B3)
    table.run("across_row")
    table.run("indent_more")
    assert "align it left first" in table.said
    assert refusal('"-" is not a list\'s mark').startswith("Error")


def test_several_empty_cells_do_not_open(table: Editor) -> None:
    write(table, (2, 0, ""), (3, 0, ""))
    table.click(A3)
    table.cells.select_box((2, 0, 3, 0))
    table.run("bullets")
    assert not table.cells.writing and "Lists are for texts" in table.said


def test_an_indent_moves_the_text_and_the_middle_takes_it_off(table: Editor) -> None:
    table.click(A3)
    table.run("indent_more")
    assert (cell(table, 2, 0).indent, table.pressed()) == (1, {"top", "left"})
    table.run("right")
    assert cell(table, 2, 0).indent == 1
    table.run("center")
    assert cell(table, 2, 0).indent == 0
    keys = {
        t: table.window.table_tools.actions[f"table:{t}"] for t in ("indent_less", "indent_more")
    }
    assert [a.shortcut().toString() for a in keys.values()] == ["Alt+Shift+Left", "Alt+Shift+Right"]


def test_an_empty_cell_opens_with_the_list_begun(table: Editor) -> None:
    write(table, (1, 0, "4.\tfour"), (2, 0, "between"), (3, 0, ""))
    table.click((25, -33))
    table.run("number_go_on")
    assert table.written() == "5.\t" and spot(editor(table)) == (0, 3)
    editor(table).insertPlainText("five")
    table.cells.finish()
    assert table.text(3, 0) == "5.\tfive"
    write(table, (3, 0, ""))
    table.run("bullets")
    assert table.written() == "•\t"
    steps = len(table.steps)
    table.cells.finish()  # with nothing said
    assert table.text(3, 0) == "" and len(table.steps) == steps


def test_a_list_begins_as_it_is_typed(table: Editor) -> None:
    for typed, mark in (("-", "–"), ("*", "•"), ("1.", "1."), ("1)", "1)"), ("a)", "a)")):  # noqa: RUF001
        table.click(A3)
        table.key(Key.Key_Delete)
        table.type(typed + " x")
        assert table.written() == f"{mark}\tx"
        # From the left, as the cell will have it.
        side = editor(table).document().defaultTextOption().alignment()
        assert side == Qt.AlignmentFlag.AlignLeft
        table.key(Key.Key_Return, ALT)
        assert table.written() == f"{mark}\tx\n{CadTextList.next_mark(mark) or mark}\t"
        table.cells.drop()
    write(table, (2, 0, ""))
    for plain in ("x - y", "-5", "2. x", "=1. x"):
        table.click(A3)
        table.type(plain)
        assert table.written() == plain
        table.cells.drop()


def test_the_keys_of_a_list_while_writing(table: Editor) -> None:
    write(table, (2, 0, "1.\tone\n2.\ttwo\n3.\tthree"))
    table.click(A3)
    table.key(Key.Key_F2)
    at = editor(table)
    # In the middle of an item it is cut, and the rest are counted again.
    put_cursor(at, 0, 5)
    key(at, Key.Key_Return, ALT)
    assert table.written() == "1.\ton\n2.\te\n3.\ttwo\n4.\tthree"
    assert spot(at) == (1, 3)
    # At its start, Tab and Shift+Tab change its level.
    key(at, Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    assert table.written() == "1.\ton\n\ta.\te\n2.\ttwo\n3.\tthree" and spot(at) == (1, 4)
    key(at, Key.Key_Backtab, SHIFT)
    assert table.written() == "1.\ton\n2.\te\n3.\ttwo\n4.\tthree"
    key(at, Key.Key_Right, ALT | SHIFT)
    assert table.written().splitlines()[1] == "\ta.\te"
    key(at, Key.Key_Left, ALT | SHIFT)
    # Backspace takes its mark off, and joins it once it has none.
    key(at, Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
    assert table.written() == "1.\ton\ne\n2.\ttwo\n3.\tthree"
    table.key(Key.Key_Backspace)
    assert table.written() == "1.\tone\n2.\ttwo\n3.\tthree"
    # Delete at the end of an item brings the next one without its mark.
    put_cursor(at, 0, 6)
    key(at, Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
    assert table.written() == "1.\tonetwo\n2.\tthree" and spot(at) == (0, 6)
    # An empty item ends the list.
    put_cursor(at, 1, 8)
    key(at, Key.Key_Return, ALT)
    assert table.written().endswith("\n3.\t")
    key(at, Key.Key_Return, ALT)
    assert table.written().endswith("\n") and spot(at) == (2, 0)
    # A letter typed on the mark goes after it.
    put_cursor(at, 0, 0)
    key(at, Key.Key_X, Qt.KeyboardModifier.NoModifier, "x")
    assert table.written().startswith("1.\txonetwo")
    # An empty one of a deeper level goes a level back first.
    put_cursor(at, 1, 0)
    key(at, Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    put_cursor(at, 1, 9)
    key(at, Key.Key_Return, ALT)
    assert table.written() == "1.\txonetwo\n\ta.\tthree\n\tb.\t\n"
    key(at, Key.Key_Return, ALT)
    assert table.written() == "1.\txonetwo\n\ta.\tthree\n2.\t\n"
    key(at, Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
    table.key(Key.Key_Backspace)
    put_cursor(at, 1, 4)
    key(at, Key.Key_Tab, SHIFT)
    # Several selected change level together, and Tab goes on from other text.
    put_cursor(at, 0, 3, (1, 5))
    key(at, Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    assert table.written() == "\ta.\txonetwo\n\tb.\tthree\n"
    put_cursor(at, 2, 0)
    key(at, Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    assert not table.cells.writing and table.cells.cell == (2, 1)
    assert table.text(2, 0) == "\ta.\txonetwo\n\tb.\tthree\n"


def test_what_is_taken_out_leaves_the_numbers_one_after_another(table: Editor) -> None:
    write(table, (2, 0, "3.\tone\n4.\ttwo\n5.\tthree"))
    table.click(A3)
    table.key(Key.Key_F2)
    at = editor(table)
    put_cursor(at, 0, 0, (1, 0))
    at.textCursor().removeSelectedText()
    assert table.written() == "3.\ttwo\n4.\tthree", "from the same number"
    at.undo()
    assert table.written() == "3.\tone\n4.\ttwo\n5.\tthree", "one step"
    at.redo()
    assert table.written() == "3.\ttwo\n4.\tthree"


def test_the_tools_act_on_the_paragraphs_being_written(table: Editor) -> None:
    write(table, (2, 0, "one\ntwo\n\nthree"))
    table.click(A3)
    table.key(Key.Key_F2)
    at = editor(table)
    steps = len(table.steps)
    put_cursor(at, 1, 1)
    table.run("bullets")
    assert table.written() == "one\n•\ttwo\n\nthree" and spot(at) == (1, 3)
    assert table.cells.writing and len(table.steps) == steps
    table.run("bullets")
    assert table.written() == "one\ntwo\n\nthree"
    put_cursor(at, 0, 0, (3, 2))
    table.run("numbering")
    assert table.written() == "1.\tone\n2.\ttwo\n\n3.\tthree", "not the empty one"
    assert "numbering" in table.all_pressed()
    cursor = at.textCursor()
    assert cursor.selectedText().replace("\u2029", "\n") == "one\n2.\ttwo\n\n3.\tth"
    put_cursor(at, 1, 4)
    table.run("indent_more")
    assert table.written() == "1.\tone\n\ta.\ttwo\n\n2.\tthree"
    table.run("indent_less")
    table.run("numbers_off")
    assert table.written() == "1.\tone\ntwo\n\n2.\tthree"
    table.cells.finish()
    assert table.text(2, 0) == "1.\tone\ntwo\n\n2.\tthree"


def test_the_formula_bar_writes_lists_too(table: Editor) -> None:
    write(table, (2, 0, "2.\tone"), (3, 0, "one"))
    table.click(A3)
    table.click((25, -33))
    field = table.window.formula_bar.field
    field.setFocus()
    put_cursor(field, 0, 1)
    assert table.cells.writing and table.window.focusWidget() is field
    table.run("number_go_on")
    assert field.toPlainText() == table.written() == "3.\tone"
    assert spot(field) == (0, 4) and field.hasFocus()
    key(field, Key.Key_Return, ALT)
    assert table.written() == "3.\to\n4.\tne"
    # A cell with other numbers comes as it is.
    table.cells.finish()
    table.click(A3)
    assert field.toPlainText() == "2.\tone"
    table.cells.select_box((3, 0, 3, 0))
    assert field.toPlainText() == "3.\to\n4.\tne"


def test_the_panel_has_them_under_the_name(table: Editor, qtbot: QtBot) -> None:
    write(table, (2, 0, "one"))
    table.click(A3)
    shown = panel(table)
    assert [*shown.commands] == [
        "table:bullets",
        "table:numbering",
        "table:indent_less",
        "table:indent_more",
    ]
    assert [*shown.arrows] == ["table:bullets", "table:numbering"] and shown.in_a_row()
    set_language("es")
    table.window.table_tools.retranslate()
    name = shown.parentWidget()
    assert name is not None
    shown.popup(name.mapToGlobal(name.rect().bottomLeft()))
    arrow = shown.arrows["table:numbering"]
    arrow.click()
    beside = arrow.menu_beside
    assert beside.isVisible() and arrow.accessibleName() == "Más de Numeración"
    names = [button.accessibleName() for button in beside.buttons]
    assert names[:2] == ["1. 2. 3.", "1) 2) 3)"] and names[6] == "Empezar en 1"
    assert all(not button.icon().isNull() for button in beside.buttons)
    widgets: list[QToolButton] = [*shown.buttons, *beside.buttons]
    widgets += shown.arrows["table:bullets"].menu_beside.buttons
    for widget in widgets:
        found = explained(widget)
        assert len(found) == 1 and found[0].source() is not None, widget.accessibleName()
    beside.buttons[4].click()
    assert not beside.isVisible() and not shown.isVisible()
    assert table.text(2, 0) == "I.\tone"
    table.drag(A3, C4)
    each = table.window.table_tools.actions["table:number_from_one"]
    assert each.text() == "Empezar en 1 en cada celda"


def test_a_panel_takes_only_lists_of_names() -> None:
    def group(named: bool) -> RibbonGroup:
        down = DropDown("LINE", ("LINE", "ARC"), named=named)
        return RibbonGroup("x", lambda: "X", ("ARC",), dropdowns=(down,), name_panel=("LINE",))

    assert group(True).dropdown("LINE") is not None
    with pytest.raises(ValueError, match="needs names"):
        group(False)


def test_the_marks_are_the_core_s() -> None:
    assert {f"table:{name}" for name in (*BULLETS, *NUMBERS)} == set(mark_labels())
    for mark in (*BULLETS.values(), *NUMBERS.values()):
        assert CadTextList("x").marked([0], mark).text == f"{mark}\tx"
        assert first_mark(f"a\n\t{mark}\tx") == mark
        assert is_numbered(mark) == (mark in NUMBERS.values())
    assert first_mark("=a\n•\tx") == first_mark("• x") == ""
    with pytest.raises(ValueError, match="not a list's mark"):
        CadTextList("x").marked([0], "-")
    texts = CadTextList("1.\ta\n\t•\tb")
    assert texts.items == [(0, "1.", "a"), (1, "•", "b")] and texts.last_number == "1."
    assert repr(texts) == 'CadTextList("1.\\ta\\n\\t•\\tb")'


def test_they_are_kept_in_the_file(table: Editor, tmp_path: Path) -> None:
    write(table, (2, 0, "one\ntwo"))
    table.click(A3)
    table.run("numbering")
    table.run("indent_more")
    path = tmp_path / "lists.dwg"
    table.document.save(str(path))
    back = CadApplication().open_document(str(path))
    held = back.table_cell(table.table, 2, 0)
    assert (held.text, held.indent, held.hold) == ("1.\tone\n2.\ttwo", 1, None)


def test_a_title_takes_a_list(table: Editor) -> None:
    table.click(TITLE)
    table.run("bullets")
    assert table.text(0, 0) == "•\tT"


def test_tab_inside_an_item_goes_to_the_next_cell(table: Editor) -> None:
    write(table, (2, 0, "1.\tone"))
    table.click(A3)
    table.key(Key.Key_F2)
    put_cursor(editor(table), 0, 4)
    key(editor(table), Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    assert table.cells.cell == (2, 1) and table.text(2, 0) == "1.\tone"


def test_a_formula_being_written_takes_no_list(table: Editor) -> None:
    table.click(A3)
    table.type("=a")
    table.run("bullets")
    assert table.written() == "=a"
    table.cells.drop()


def test_the_marks_icons_are_drawn_when_they_are_seen(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn: list[str] = []
    write = QPainter.drawText

    def noted(painter: QPainter, *said: object) -> object:
        drawn.append(str(said[-1]))
        return write(painter, *said)  # type: ignore[call-overload]

    monkeypatch.setattr(QPainter, "drawText", noted)
    icons = [list_mark_icon("▪", theme) for theme in ("dark", "light")]
    assert not drawn, "none as the program starts"
    images = [icon.pixmap(QSize(16, 16)).toImage() for icon in icons]
    assert drawn == ["▪", "▪"]
    icons[0].pixmap(QSize(16, 16))
    assert len(drawn) == 2, "kept"
    assert images[0].size() == QSize(16, 16) and images[0] != images[1], "each theme's ink"
    assert QIcon(icons[0]).pixmap(QSize(32, 32)).size() == QSize(32, 32)
