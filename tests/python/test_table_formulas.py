"""Formulas in a table's cells (ADR 0069 D7), in the drawing: writing them in
the user's language, naming the cells they need with the pointer, and
AutoSum."""

from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QToolButton
from pytestqt.qtbot import QtBot
from test_table_editor import A2, A3, B2, B3, C4, NONE, SHIFT, Key
from test_table_tools import LETTER_A, OUTSIDE, Editor
from test_workspaces import ribbon

from arqstudiocad._core import table_functions
from arqstudiocad.core import CadApplication
from arqstudiocad.events import EventBus, LanguageChanged
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.session import Session
from arqstudiocad.ui.cell_formulas import (
    function_names,
    in_english,
    in_language,
    is_total,
    named_cells,
    takes_cell,
)
from arqstudiocad.ui.overlay import Overlay, Stroke
from arqstudiocad.ui.ribbon import IconList
from arqstudiocad.ui.table_editor import NAMED, CellEditor
from arqstudiocad.ui.table_properties import edit_cells
from arqstudiocad.ui.table_tools import refusal

A4, B4, C3 = (25, -33), (75, -33), (125, -24)


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    QApplication.clipboard().clear()  # left there, it outlives Python
    set_language("en")


def shows(table: Editor, row: int, column: int) -> str:
    return table.document.table_cell(table.table, row, column).shown


def selected(editor: CellEditor) -> str:
    return editor.textCursor().selectedText()


def put(table: Editor, row: int, column: int, text: str) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [(row, column, text)]))


def bar(table: Editor) -> CellEditor:
    return table.window.formula_bar.field


# The language


def test_functions_have_the_names_of_the_user_s_language() -> None:
    set_language("es")
    try:
        assert in_language("=SUM(A1:A3)+average (B1)") == "=SUMA(A1:A3)+PROMEDIO (B1)"
        assert in_english("=suma(A1:A3)*Contar(B1)") == "=SUM(A1:A3)*COUNT(B1)"
        assert in_english("=SUM(A1)") == "=SUM(A1)", "a drawing's name is taken too"
        assert in_english("=SUMA((A1+A2") == "=SUM((A1+A2))", "what was left open is closed"
        assert in_english("SUMA(A1)") == "SUMA(A1)", "a text"
        assert in_english("=SUMA+1") == "=SUMA+1"
    finally:
        set_language("en")
    assert in_language("=SUM(A1:A3)") == "=SUM(A1:A3)"


def test_every_function_has_a_name_and_no_two_the_same() -> None:
    known = [name for name, _, _ in table_functions()]
    for language in ("en", "es"):
        set_language(language)
        names = function_names()
        assert sorted(names) == known
        assert len(set(names.values())) == len(names)
        # A drawing's name is taken in any language: it is no other's.
        assert all(names[name] == name for name in names if name in names.values())
        for name in names:
            formula = f'={name}(A1)&"{name}(A1)"'
            assert in_english(in_language(formula)) == formula
            assert in_english(in_language(formula).lower()).startswith(f"={name}(a1)")
    set_language("en")


def test_texts_and_cells_stay_as_they_are_written() -> None:
    set_language("es")
    try:
        said = '=SI(Y(A1=VERDADERO;B1<>falso());"SI(Y(""VERDADERO";$SI$1)'
        kept = '=IF(AND(A1=TRUE;B1<>FALSE());"SI(Y(""VERDADERO";$SI$1)'
        assert in_english(said) == kept
        assert in_language('=IF(TRUE,"TRUE","IF(")') == '=SI(VERDADERO,"TRUE","IF(")'
        assert in_english('=mayusc("(";k.esimo.mayor(A1:A3;1') == '=UPPER("(";LARGE(A1:A3;1))'
        assert in_english("=true") == "=true", "the core reads it"
    finally:
        set_language("en")


def test_the_formulas_speak_the_user_s_language_and_time() -> None:
    bus = EventBus()
    set_language("es")
    try:
        session = Session(bus)
        document = session.new_document()
        table = document.add_table((0, 0), 2, 10.0, 2, 1)[0]
        texts = [(2, 0, "=2>1"), (2, 1, '=TEXT(NOW(),"dd/mm/yyyy hh")')]
        document.set_table_cells(table, texts)
        shown = document.table_cell(table, 2, 1).shown
        before = datetime.now() - timedelta(minutes=2)
        assert shown in {f"{moment:%d/%m/%Y %H}" for moment in (before, datetime.now())}
        assert document.table_cell(table, 2, 0).shown == "VERDADERO"
        set_language("en")
        bus.publish(LanguageChanged("en"))
        document.set_table_cells(table, [(3, 0, "=A3")])
        assert document.table_cell(table, 3, 0).shown == "TRUE"
    finally:
        set_language("en")
    # Alone, without a session, it is in English.
    alone = CadApplication().create_document("")
    table = alone.add_table((0, 0), 2, 10.0, 2, 1)[0]
    alone.set_table_cells(table, [(2, 0, "=1>2")])
    assert alone.table_cell(table, 2, 0).shown == tr("FALSE") == "FALSE"


def test_a_cell_goes_after_a_sign() -> None:
    for text in ("=", "=A1+", "=SUM(", "=SUM(A1,", "=SUM(A1:", " = "):
        assert takes_cell(text, len(text)), text
    for text in ("", "A1+", "=A1", "=2", "=SUM(A1)", "+"):
        assert not takes_cell(text, len(text)), text
    assert takes_cell("=SUM()", 5)
    assert not takes_cell("=+A1", 2), "it would run into the next one"
    for text in ("=A1&", "=A1<", "=A1<>", "=A1>=", '="a("&'):
        assert takes_cell(text, len(text)), text
    assert not takes_cell('="a+', 4), "a text"


def test_the_cells_a_formula_names_are_found() -> None:
    assert named_cells("=A1+$B$3*SUM(c2:a4, AB12)") == [
        (0, 0, 0, 0),
        (2, 1, 2, 1),
        (1, 0, 3, 2),
        (11, 27, 11, 27),
    ]
    assert named_cells('=IF(A1>2,"B1 and ""C1""",D4)') == [(0, 0, 0, 0), (3, 3, 3, 3)]
    assert named_cells("A1") == [] == named_cells("=LOG10(2)+A0")
    assert is_total("=SUM(A1:A3,B2)")
    assert not any(map(is_total, ("=SUM(A1)+SUM(A2)", "=A1", "=SUM(A1)*2", "x")))


# Writing them


def test_a_formula_is_written_and_shown_in_the_user_s_language(table: Editor) -> None:
    set_language("es")
    table.click(C4)
    table.type("=")
    editor = table.cells.editor
    assert editor is not None
    editor.setPlainText("=suma(A3:B3")
    assert bar(table).toPlainText() == "=suma(A3:B3"
    table.key(Key.Key_Return)
    assert (table.text(3, 2), shows(table, 3, 2)) == ("=SUM(A3:B3)", "3")
    table.click(C4)
    assert bar(table).toPlainText() == "=SUMA(A3:B3)"
    table.key(Key.Key_F2)
    assert table.written() == "=SUMA(A3:B3)"
    done = len(table.steps)
    table.key(Key.Key_Return)
    assert len(table.steps) == done, "nothing changed"
    # In Properties too.
    table.click(C4)
    rows = [row for _, found in table.window.properties_panel.grid.sections() for row in found]
    assert "=SUMA(A3:B3)" in [str(row[1]) for row in rows]
    edit_cells(table.document, table.window.table_tools, "cell.contents", "=PROMEDIO(A3:B3)")
    assert (table.text(3, 2), shows(table, 3, 2)) == ("=AVERAGE(A3:B3)", "1.5")


def test_an_arrow_stays_in_a_formula(table: Editor) -> None:
    table.click(C4)
    table.type("=")
    for key in (Key.Key_Right, Key.Key_Left, Key.Key_Up, Key.Key_Down):
        table.key(key)
        assert table.written() == "="
    table.key(Key.Key_Escape)
    assert table.text(3, 2) == "6"


def test_clicks_name_cells_while_a_formula_is_written(table: Editor) -> None:
    table.click(C4)
    table.type("=")
    table.click(A4)
    assert table.written() == "=A4"
    table.click(B3)
    assert table.written() == "=B3", "the last click counts"
    table.type("*")
    table.click(A4)
    assert table.written() == "=B3*A4"
    table.click(B4, SHIFT)
    assert table.written() == "=B3*A4:B4"
    table.click(A4)
    table.key(Key.Key_Return)
    assert (table.text(3, 2), shows(table, 3, 2)) == ("=B3*A4", "8")
    assert len(table.steps) == table.done + 1


def test_a_drag_names_a_range_and_its_frame_is_seen(table: Editor) -> None:
    table.click(C4)
    table.type("=")
    editor = table.cells.editor
    assert editor is not None
    editor.setPlainText("=SUM(")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    table.drag(A3, B3, B4)
    assert table.written() == "=SUM(A3:B4"
    out = Overlay()
    table.cells.draw(out)
    frames = [each for each in out.items if isinstance(each, Stroke) and each.color == NAMED]
    assert len(frames) == 1
    # Dragged back, and from the last to the first.
    table.drag(B4, A3, B3)
    assert table.written() == "=SUM(B3:B4"
    table.key(Key.Key_Return)
    assert (table.text(3, 2), shows(table, 3, 2)) == ("=SUM(B3:B4)", "7")
    out = Overlay()
    table.cells.draw(out)
    assert not [each for each in out.items if isinstance(each, Stroke) and each.color == NAMED]


def test_a_merged_cell_is_named_by_its_first_one(table: Editor) -> None:
    put(table, 0, 0, "9")
    table.click(C4)
    table.type("=")
    table.click((125, -5.5))
    assert table.written() == "=A1"
    table.key(Key.Key_Return)
    assert shows(table, 3, 2) == "9"


def test_a_click_that_names_nothing_ends_the_formula(table: Editor) -> None:
    for text in ("=A3", "=A3+1"):
        table.click(C4)
        table.type(text[0])
        editor = table.cells.editor
        assert editor is not None
        editor.setPlainText(text)
        editor.moveCursor(QTextCursor.MoveOperation.End)
        table.click(B3)
        assert table.cells.cell == (2, 1) and not table.cells.writing
        assert table.text(3, 2) == text
    # Out of the table, and on a column's letter, too.
    for place in (OUTSIDE, LETTER_A):
        put(table, 3, 2, "")
        table.click(C4)
        table.type("=")
        if place is OUTSIDE:
            table.click(OUTSIDE)
        else:
            table.click(LETTER_A[0], shift=LETTER_A[1])
        assert not table.cells.writing
        assert table.text(3, 2) == "=", "alone it is a text"


def test_a_cell_of_another_table_is_not_named(table: Editor) -> None:
    table.edit(lambda d: d.add_table((0, -60), 3, 50.0, 2)[1])
    table.click(C4)
    table.type("=")
    table.click((25, -84))
    assert not table.cells.writing
    assert table.text(3, 2) == "="


def test_once_named_the_pointer_selects_again(table: Editor) -> None:
    table.click(C4)
    table.type("=SUM(")
    table.drag(A3, B3)
    assert table.written() == "=SUM(A3:B3"
    table.cells.finish()
    table.click(A3)
    table.drag(A3, B4)
    assert table.cells.cells == (2, 0, 3, 1)


def test_cells_out_of_the_table_have_no_frame(table: Editor) -> None:
    table.click(C4)
    table.type("=")
    editor = table.cells.editor
    assert editor is not None
    for text, frames in (("=A9+Z3", 0), ("=SUM(A3:Z99)", 1)):
        editor.setPlainText(text)
        out = Overlay()
        table.cells.draw(out)
        named = [i for i in out.items if isinstance(i, Stroke) and i.color == NAMED]
        assert len(named) == frames, text


def test_a_double_click_names_the_cell_once(table: Editor) -> None:
    table.click(C4)
    table.type("=")
    table.double_click(A4)
    assert table.written() == "=A4"


def test_the_pointer_takes_the_keyboard_and_gives_it_back(table: Editor) -> None:
    pointer = Qt.FocusReason.MouseFocusReason
    table.click(C4)
    table.type("=")
    editor = table.cells.editor
    table.view.setFocus(pointer)
    assert table.cells.editor is editor, "a click may name a cell"
    # What is typed over the drawing goes on in the formula.
    event = QKeyEvent(QEvent.Type.KeyPress, Key.Key_5, NONE, "5")
    assert table.cells.wants(event) and table.cells.key(event)
    assert table.written() == "=5"
    assert QApplication.focusWidget() is editor
    # Where no cell goes, it ends as any text.
    table.view.setFocus(pointer)
    assert table.cells.editor is None
    assert table.text(3, 2) == "=5"
    # And so it does when the keyboard goes elsewhere.
    table.click(C4)
    table.type("=")
    table.window.command_window.setFocus(pointer)
    table.view.setFocus()
    assert table.cells.editor is None


def test_cells_are_named_in_the_formula_bar_too(table: Editor) -> None:
    table.click(C4)
    field = bar(table)
    QApplication.sendEvent(field, QFocusEvent(QEvent.Type.FocusIn))
    assert table.cells.writing
    field.setPlainText("=2*")
    field.moveCursor(QTextCursor.MoveOperation.End)
    table.click(A4)
    assert field.toPlainText() == "=2*A4" == table.written()
    table.window.formula_bar.accept_button.click()
    assert (table.text(3, 2), shows(table, 3, 2)) == ("=2*A4", "8")
    # Begun over the cell, it goes on where the bar's cursor is.
    table.click(C4)
    table.type("=+2")
    QApplication.sendEvent(field, QFocusEvent(QEvent.Type.FocusIn))
    cursor = field.textCursor()
    cursor.setPosition(1)
    field.setTextCursor(cursor)
    table.click(B4)
    assert table.written() == "=B4+2"


# AutoSum


def test_autosum_proposes_the_numbers_over_the_cell(table: Editor) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [], add_row=True))
    table.click((25, -42))
    table.run("autosum")
    editor = table.cells.editor
    assert editor is not None
    assert (table.written(), selected(editor)) == ("=SUM(A3:A4)", "A3:A4")
    # Others are named in their place.
    table.drag(B3, C4)
    assert table.written() == "=SUM(B3:C4)"
    table.key(Key.Key_Return)
    assert (table.text(4, 0), shows(table, 4, 0)) == ("=SUM(B3:C4)", "16")
    # It takes another function at once.
    table.click((25, -42))
    table.run("average")
    assert not table.cells.writing
    assert (table.text(4, 0), shows(table, 4, 0)) == ("=AVERAGE(B3:C4)", "4")


def test_autosum_with_no_numbers_waits_for_them(table: Editor) -> None:
    set_language("es")
    table.click(A2)
    table.run("count")
    assert table.written() == "=CONTAR()"
    table.click(A3)
    assert table.written() == "=CONTAR(A3)"
    table.key(Key.Key_Return)
    assert (table.text(1, 0), shows(table, 1, 0)) == ("=COUNT(A3)", "1")


def test_several_rows_are_added_up_under_them(table: Editor) -> None:
    table.click(A3)
    table.drag(A3, C4)
    table.run("autosum")
    assert table.rows == 5
    assert [shows(table, 4, column) for column in range(3)] == ["5", "7", "9"]
    assert len(table.steps) == table.done + 1
    table.click(B2)
    table.drag(A2, B2)
    table.run("autosum")
    assert table.said == "There are no numbers here to add up."


def test_autosum_has_its_group_its_list_and_its_key(table: Editor) -> None:
    groups = ribbon(table.window).tab_groups("table_editor")
    [group] = [group for group in groups if group.title.text() == "Formulas"]
    [button] = [each for each in group.buttons if each.objectName().endswith("_autosum")]
    menu = button.menu()
    assert isinstance(menu, IconList)
    menu.aboutToShow.emit()
    texts = [each.text() for each in menu.findChildren(QToolButton)]
    assert texts == [
        "Sum",
        "Average",
        "Count Numbers",
        "Maximum",
        "Minimum",
        "Number Rows (1, 2, 3…)",
        "More Functions…",
    ]
    action = table.window.table_tools.actions["table:autosum"]
    assert action.shortcut().toString() == "Alt+="
    assert not action.isEnabled()
    table.click(A3)
    assert action.isEnabled()


# Moving them


def test_cut_formulas_name_the_same_cells_and_copied_ones_do_not(table: Editor) -> None:
    put(table, 2, 2, "=A3+B3")
    table.click(C3)
    table.run("copy")
    assert QApplication.clipboard().text() == "3"
    table.click(C4)
    table.run("paste")
    assert table.text(3, 2) == "=A4+B4"
    table.click(C3)
    table.run("cut")
    table.click(C4)
    table.run("paste")
    assert table.text(3, 2) == "=A3+B3"
    assert table.text(2, 2) == ""


def test_a_formula_takes_no_bullets(table: Editor) -> None:
    put(table, 2, 2, "=A3+B3")
    table.click(C3)
    table.run("bullets")
    assert table.text(2, 2) == "=A3+B3"
    # Nor does it keep those of the others from being taken away.
    put(table, 3, 2, "door")
    table.click(C3)
    table.click(C4, SHIFT)
    table.run("bullets")
    assert table.text(3, 2) != "door"
    table.run("bullets")
    assert (table.text(2, 2), table.text(3, 2)) == ("=A3+B3", "door")


def test_a_table_that_names_too_many_cells_is_said() -> None:
    said = refusal("the table's formulas name too many cells")
    assert said == "The formulas of this table name too many cells."
