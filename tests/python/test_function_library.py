"""The functions of a table's formulas explained (ADR 0069 7c2): the window
that lists them, the line that helps while a formula is written, Show
Formulas, and the greatest, the least and the running numbers of AutoSum."""

from collections.abc import Callable, Iterator, Sequence
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from test_table_editor import A3, B3, C4
from test_table_tools import Editor
from test_workspaces import ribbon
from ui_fakes import QuietUi

from arqstudiocad._core import table_functions
from arqstudiocad.core import CadApplication, CadColor, CadDocument
from arqstudiocad.i18n import set_language, tr
from arqstudiocad.ui import function_dialog
from arqstudiocad.ui import function_library as words
from arqstudiocad.ui.cell_formulas import (
    FUNCTIONS,
    function_names,
    functions_of,
    in_english,
    takes_function,
)
from arqstudiocad.ui.function_dialog import FunctionDialog, ask_function
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Overlay, Polygon
from arqstudiocad.ui.table_tools import FUNCTION_GROUPS, refusal

LANGUAGES = ("en", "es")
A4, C3 = (25, -33), (125, -24)


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    set_language("en")


@pytest.fixture
def drawing() -> Iterator[CadDocument]:
    application = CadApplication()
    yield application.create_document("examples")
    set_language("en")


type Opened = list[tuple[list[str], str]]


def answer_to(opened: Opened) -> Callable[..., str | None]:
    """Answers the window with ROUND, and with PI from the group of the recent
    ones; what it was opened with goes to ``opened``."""

    def answer(
        document: CadDocument, recent: Sequence[str], group: str, parent: QWidget | None
    ) -> str | None:
        opened.append(([*recent], group))
        return {"recent": "PI", "financial": None}.get(group, "ROUND")

    return answer


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> Opened:
    """What the window was opened with."""
    opened: Opened = []
    monkeypatch.setattr(function_dialog, "ask_function", answer_to(opened))
    return opened


def put(table: Editor, row: int, column: int, text: str) -> None:
    table.edit(lambda d: d.set_table_cells(table.table, [(row, column, text)]))


def hint(table: Editor) -> str:
    label = table.window.formula_hint
    return label.text() if label.isVisibleTo(table.window) else ""


# The words


def test_every_function_the_core_has_is_explained() -> None:
    explained = [each for group in words.library().values() for each in group]
    known = {name: (least, most) for name, least, most in table_functions()}
    assert sorted(each.name for each in explained) == sorted(known)
    assert list(words.library()) == list(words.group_titles()) == list(FUNCTION_GROUPS)
    for each in explained:
        least, most = known[each.name]
        asks = [value for value in each.values if value != words.MORE]
        needed = [value for value in asks if not value.startswith("[")]
        assert len(needed) >= least, each.name
        if words.MORE in each.values:
            assert each.values[-1] == words.MORE, each.name
            assert most is None or most > len(asks), each.name
        else:
            assert (len(needed), len(asks)) == (least, most), each.name
        # Those that may be left out go at the end.
        assert asks == needed + asks[len(needed) :], each.name


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_example_gives_something(drawing: CadDocument, language: str) -> None:
    set_language(language)
    cells, blocks = words.example_cells(), words.example_blocks()
    assert {len(row) for row in cells} == {4}
    for each in words.all_functions():
        written = words.example(each)
        assert function_names()[each.name] + "(" in written, each.name
        gives = drawing.work_out(in_english(written), cells, blocks)
        assert gives and "#" not in gives, f"{written} = {gives}"
        assert all(map(words.value_meaning, each.values)), each.name
    by_name = words.by_name()
    # The text of the one with a list is the language's.
    choose = drawing.work_out(in_english(words.example(by_name["CHOOSE"])), cells)
    assert choose == {"en": "Medium", "es": "Medio"}[language]
    assert drawing.work_out(by_name["SUM"].example.join(["=", ""]), cells) == "75.8"
    assert drawing.work_out("=C99", cells) == "####"


def test_they_are_found_by_either_name_or_by_what_they_do() -> None:
    def names(said: str) -> list[str]:
        return [each.name for each in words.found(said)]

    set_language("es")
    try:
        assert names("promedio")[:2] == ["AVERAGE", "AVERAGEIF"]
        assert names("vlook") == ["VLOOKUP"]
        assert names("si")[0] == "IF", "the whole name goes first"
        assert names("préstamo") == names("PRESTAMO") != []
        assert names("año")[0] == "YEAR"
        assert names("nothing like it") == []
        assert words.syntax(words.by_name()["IF"]) == "SI(prueba, si_verdadero, [si_falso])"
        first = [each.name for each in words.all_functions()[:3]]
        assert first == ["ABS", "ACOS", "NOW"], "in the order of the language"
    finally:
        set_language("en")


def test_the_line_says_what_the_open_function_asks_for() -> None:
    known = words.by_name()
    for text, name, at in (
        ("=ROUND(", "ROUND", 0),
        ("=ROUND(SUM(A1:A2),", "ROUND", 1),
        ("=ROUND(SUM(A1;A2", "SUM", 1),
        ('=IF(A1="a;(b",', "IF", 1),
        ('=IF(A1="a;(b;', "IF", 0),
        ('=IF(A1="a (', "IF", 0),
        ("=NPV({1,2},", "NPV", 1),
        ("=round ((A1+2", "ROUND", 0),
    ):
        assert words.open_function(text) == (known[name], at), text
    for text in ("=", "=A1+2", "=ROUND(A1,2)", '="ROUND(', "=NOTHING("):
        assert words.open_function(text) is None, text
    assert words.hint("=IF(A1,") == (
        "IF(test, if_true, [if_false]). Now if_true: what it gives if it holds."
    )
    assert words.hint("=IF(A1,1,").endswith(
        "Now if_false: what it gives if it does not hold (optional)."
    )
    assert words.hint("=IF(A1,1,2,").endswith("It takes no more values.")
    assert words.hint("=SUM(1,").endswith("More can be added, or ) ends it.")
    assert words.hint("=PI(").endswith("It takes no values.")
    assert words.hint("=A1+su") == "Functions: SUBSTITUTE · SUM · SUMIF · SUMIFS · SUMPRODUCT"
    assert len(words.hint("=co").split(" · ")) == words.OFFERED
    for text in ("=", "=A1+", '="su'):
        assert words.hint(text).startswith("Formula: "), text


def test_a_function_goes_where_the_formula_asks_for_it() -> None:
    for text, start, end, asks, goes in (
        ("=", 1, 1, True, ("SUM(", 0)),
        ("=A1+ ", 5, 5, True, ("SUM(", 0)),
        ("=A1", 3, 3, True, ("+SUM(", 0)),
        ("=A1+B2", 4, 6, True, ("SUM(", 0)),
        ("=IF(,1)", 4, 4, True, ("SUM()", 1)),
        ("=", 1, 1, False, ("SUM()", 0)),
        ("=A1", 0, 0, True, (None, 0)),
        ('="a"', 3, 3, True, (None, 0)),
    ):
        assert takes_function(text, start, end, "SUM", asks) == goes, text
    assert functions_of('=IF(SUM(A1)>2,"MAX(1)",pi(GONE(1)))') == ["IF", "SUM", "PI"]
    assert functions_of("IF(A1)") == functions_of("=A1+2") == []


# The window


@pytest.fixture
def dialog(qtbot: QtBot, drawing: CadDocument) -> FunctionDialog:
    made = FunctionDialog(drawing, ["MAX", "IF", "GONE"])
    qtbot.addWidget(made)
    made.show()
    return made


def listed(dialog: FunctionDialog) -> list[str]:
    return [dialog.names.item(row).text() for row in range(dialog.names.count())]


def test_the_window_lists_the_groups_and_explains_a_function(dialog: FunctionDialog) -> None:
    rows = [dialog.groups.topLevelItem(at) for at in range(dialog.groups.topLevelItemCount())]
    counts = {row.text(0): int(row.text(1)) for row in rows if row is not None}
    assert counts["All functions"] == 125 and counts["Recent"] == 2
    assert sum(counts.values()) == 2 * 125 + 2
    assert (len(listed(dialog)), dialog.names_box.title()) == (125, "125 functions")
    dialog.show_group("recent")
    assert listed(dialog) == ["MAX", "IF"]
    dialog.show_group("information")
    assert listed(dialog)[0] == "ISBLANK"
    dialog.search.setText("round")
    assert listed(dialog)[0] == "ROUND"
    assert not dialog.groups.selectedItems(), "in every group"
    said = dialog.about.toPlainText()
    for part in ("ROUND(number, decimals)", "how many decimals", "Result: 24.6"):
        assert part in said, part
    assert "in English" not in said
    assert "does not calculate it" in said
    dialog.search.setText("sum")
    assert "calculates it again" in dialog.about.toPlainText()
    # Its group again.
    dialog.search.clear()
    assert listed(dialog)[0] == "ISBLANK" and dialog.groups.selectedItems()
    dialog.search.setText("zzz")
    assert dialog.nothing.isVisible() and not dialog.names.isVisible()
    assert (dialog.about.toPlainText(), dialog.use_button.isEnabled()) == ("", False)
    dialog._use()
    assert dialog.isVisible(), "there is none to put in"
    item = dialog.groups.currentItem()
    assert item is not None
    dialog.groups.itemClicked.emit(item, 0)
    assert dialog.search.text() == "" and listed(dialog)[0] == "ISBLANK"


def test_what_is_searched_is_chosen_with_the_keys(dialog: FunctionDialog) -> None:
    def key(which: Qt.Key) -> None:
        event = QKeyEvent(QEvent.Type.KeyPress, which, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(dialog.search, event)

    dialog.search.setText("round")
    key(Qt.Key.Key_Down)
    assert dialog.current == "ROUNDDOWN"
    assert dialog.use_button.isDefault()
    key(Qt.Key.Key_Return)
    assert (dialog.chosen, dialog.isVisible()) == ("ROUNDDOWN", False)


def test_the_window_speaks_the_user_s_language(qtbot: QtBot, drawing: CadDocument) -> None:
    set_language("es")
    dialog = FunctionDialog(drawing, [], "logical")
    qtbot.addWidget(dialog)
    assert listed(dialog)[:2] == ["SI", "SI.CONJUNTO"]
    said = dialog.about.toPlainText()
    assert "en inglés, IF" in said
    assert '=SI(C3>20,"Grande","Normal")' in said and "Resultado: Grande" in said


def test_the_window_gives_the_function_double_clicked(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, drawing: CadDocument
) -> None:
    def pick(dialog: FunctionDialog) -> int:
        qtbot.addWidget(dialog)
        item = dialog.names.item(1)
        dialog.names.setCurrentItem(item)
        dialog.names.itemDoubleClicked.emit(item)
        return dialog.result()

    monkeypatch.setattr(FunctionDialog, "exec", pick)
    assert ask_function(drawing, ["MAX", "IF"], "recent") == "IF"
    monkeypatch.setattr(FunctionDialog, "exec", lambda dialog: dialog.DialogCode.Rejected)
    assert ask_function(drawing, []) is None


# From the ribbon


def test_the_group_has_its_tools_and_the_groups_of_functions(table: Editor) -> None:
    groups = ribbon(table.window).tab_groups("table_editor")
    [group] = [group for group in groups if group.title.text() == "Formulas"]
    assert group.group.commands == (
        "table:function",
        "table:autosum",
        "table:recent",
        "table:show_formulas",
    )
    assert group.group.name_panel == tuple(f"table:{name}" for name in FUNCTION_GROUPS)
    actions = table.window.table_tools.actions
    titles = [actions[f"table:{name}"].text() for name in FUNCTION_GROUPS]
    assert titles == list(words.group_titles().values())
    action = actions["table:function"]
    assert action.shortcut().toString() == "Shift+F3"
    assert not action.isEnabled()
    table.click(A3)
    assert action.isEnabled()


def test_a_function_chosen_begins_a_formula_or_goes_on_with_one(
    table: Editor, asked: Opened, monkeypatch: pytest.MonkeyPatch
) -> None:
    table.run("function")
    assert asked == [], "there is no cell"
    table.click(C3)
    monkeypatch.setattr(table.cells, "available", lambda: False)
    table.run("function")
    assert asked == [], "a command is running"
    monkeypatch.undo()
    monkeypatch.setattr(function_dialog, "ask_function", answer_to(asked))
    table.run("function")
    assert table.written() == "=ROUND("
    assert asked == [([*words.FIRST_USED], "all")]
    assert hint(table).startswith("ROUND(number, decimals). Now number")
    # The text goes on being written while the window is open.
    table.type("A3*2")
    table.run("recent")
    assert table.written() == "=ROUND(A3*2+PI()"
    given: list[bool] = []
    editor = table.cells.editor
    assert editor is not None
    monkeypatch.setattr(editor, "setFocus", lambda: given.append(True))
    table.run("financial")
    assert table.written() == "=ROUND(A3*2+PI()", "closed with none chosen"
    assert given == [True], "and the text goes on having the keyboard"
    table.type(",1")
    assert "Now decimals" in hint(table)
    table.key(Qt.Key.Key_Return)
    assert (table.text(2, 2), hint(table)) == ("=ROUND(A3*2+PI(),1)", "")
    # What is written and is no formula gives way.
    table.click(C3)
    table.cells.open("door")
    assert hint(table) == ""
    table.run("logical")
    assert table.written() == "=ROUND("
    table.key(Qt.Key.Key_Escape)
    assert (table.text(2, 2), hint(table)) == ("=ROUND(A3*2+PI(),1)", "")


def test_a_function_goes_in_the_middle_of_a_formula(table: Editor, asked: Opened) -> None:
    set_language("es")
    table.click(C3)
    table.cells.open("=1++2")
    editor = table.cells.editor
    assert editor is not None
    cursor = editor.textCursor()
    cursor.setPosition(3)
    editor.setTextCursor(cursor)
    table.run("math")
    assert table.written() == "=1+REDONDEAR()+2"
    assert editor.textCursor().position() == len("=1+REDONDEAR(")
    # In the formula bar too, where it is being written.
    table.key(Qt.Key.Key_Escape)
    bar = table.window.formula_bar.field
    bar.entered.emit()
    bar.setPlainText("=2*")
    bar.moveCursor(bar.textCursor().MoveOperation.End)
    table.run("math")
    assert bar.toPlainText() == table.written() == "=2*REDONDEAR("
    assert hint(table).startswith("REDONDEAR(número, decimales). Ahora número")


def test_the_line_follows_the_cursor_in_the_cell_and_in_the_bar(table: Editor) -> None:
    table.window.statusBar().showMessage("Drawing saved")
    table.click(C3)
    table.cells.open("=ROUND(A3,1)")
    assert table.window.statusBar().currentMessage() == "", "it is in its place"
    assert hint(table).startswith("Formula: ")
    editor = table.cells.editor
    assert editor is not None
    cursor = editor.textCursor()
    cursor.setPosition(len("=ROUND(A3"))
    editor.setTextCursor(cursor)
    assert "Now number" in hint(table)
    bar = table.window.formula_bar.field
    bar.setFocus()
    bar.entered.emit()
    for at, said in ((len("=ROUND(A3,"), "Now decimals"), (len("=ROUND("), "Now number")):
        cursor = bar.textCursor()
        cursor.setPosition(at)
        bar.setTextCursor(cursor)
        assert said in hint(table)
    # What is no longer a formula needs none.
    editor.setPlainText("door")
    assert hint(table) == ""


def test_the_one_chosen_is_recent_though_its_formula_is_given_up(
    qtbot: QtBot, tmp_path: Path, asked: Opened
) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(ui=QuietUi(), settings=settings)
    qtbot.addWidget(window)
    document = window.session.new_document()
    table, changes = document.add_table((0, 0), 3, 50.0, 2)
    window.session.report(document, changes)
    cells = window.viewports[document.id].cells
    assert cells.select(table, 2, 0)
    window.table_tools.actions["table:function"].trigger()
    assert window.table_tools.recent[0] == "ROUND"


def test_a_locked_cell_takes_no_function(table: Editor, asked: Opened) -> None:
    table.edit(lambda d: d.lock_table_cells(table.table, (2, 2, 2, 2), True, False))
    table.click(C3)
    table.run("function")
    assert table.cells.editor is None and table.text(2, 2) == "3"
    # A formula there is shown, and nothing helps to write it.
    table.edit(lambda d: d.lock_table_cells(table.table, (2, 2, 2, 2), False, False))
    put(table, 2, 2, "=A3+B3")
    table.edit(lambda d: d.lock_table_cells(table.table, (2, 2, 2, 2), True, False))
    table.key(Qt.Key.Key_F2)
    table.run("function")
    assert (table.written(), hint(table)) == ("=A3+B3", "")


def test_the_functions_used_last_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(ui=QuietUi(), settings=settings)
    qtbot.addWidget(window)
    tools = window.table_tools
    assert tools.recent == [*words.FIRST_USED]
    document = window.session.new_document()
    table, changes = document.add_table((0, 0), 3, 50.0, 2)
    window.session.report(document, changes)
    write = window.viewports[document.id].cells.write
    assert write(table, [(2, 0, "=MAX(1,MIN(2,3))"), (2, 1, "PMT(1)")], False)
    assert tools.recent[:3] == ["MIN", "MAX", "SUM"]
    tools.remember(["SUM"])
    assert tools.recent[:3] == ["SUM", "MIN", "MAX"]
    tools.remember([name for name, *_ in table_functions()])
    assert len(tools.recent) == words.MOST_USED
    settings.setValue("recent_functions", "GONE,ABS")
    assert tools.recent == ["ABS"]


def test_formulas_are_shown_in_their_cells(table: Editor) -> None:
    def shown() -> list[str]:
        out = Overlay()
        table.cells.draw(out)
        return [label.text for label in out.labels if label.text.startswith("=")]

    def labels() -> int:
        out = Overlay()
        table.cells.draw(out)
        return len(out.labels)

    set_language("es")
    put(table, 2, 2, "=SUM(A3:B3)")
    put(table, 3, 2, "=A4+1")
    steps = len(table.steps)
    table.click(A3)
    assert shown() == []
    table.view.zoom(0.05)
    before = labels()
    table.view.zoom(20)
    table.run("show_formulas")
    assert "show_formulas" in table.all_pressed()
    assert shown() == ["=SUMA(A3:B3)", "=A4+1"]
    assert len(table.steps) == steps, "the drawing stays as it is"
    # It follows what is written, and the color under it.
    put(table, 3, 2, "=B4")
    table.edit(
        lambda d: d.set_table_fill(table.table, (3, 2, 3, 2), CadColor.from_rgb(250, 250, 200))
    )
    assert shown() == ["=SUMA(A3:B3)", "=B4"]
    out = Overlay()
    table.cells.draw(out)
    fills = [item.color for item in out.items if isinstance(item, Polygon)]
    assert (250, 250, 200, 255) in fills
    [ink] = [label.color for label in out.labels if label.text == "=B4"]
    assert ink == (0, 0, 0, 255)
    # A cell with no room for the letters shows none.
    table.view.zoom(0.05)
    assert labels() == before
    table.view.zoom(20)
    # Away from the table, and back.
    table.leave_by_click()
    assert shown() == []
    table.click(A3)
    assert len(shown()) == 2
    # The switch is for every table: one of another drawing too.
    first = table.document
    second = table.window.session.new_document()
    other, changes = second.add_table((0, 0), 3, 50.0, 2)
    table.window.session.report(second, changes)
    table.window.session.edit(second, lambda d: d.set_table_cells(other, [(2, 0, "=1+1")]))
    table.show(second)
    table.view.zoom_extents()
    table.click(A3)
    assert shown() == ["=1+1"]
    table.window.session.activate(first)
    table.show(first)
    table.click(A3)
    assert len(shown()) == 2
    table.run("show_formulas")
    assert shown() == []


# AutoSum's others


def test_autosum_gives_the_greatest_and_the_least(table: Editor) -> None:
    assert FUNCTIONS == ("SUM", "AVERAGE", "COUNT", "MAX", "MIN")
    table.click(A3)
    table.drag(A3, C4)
    table.run("max")
    assert [table.text(4, column) for column in range(3)] == [
        "=MAX(A3:A4)",
        "=MAX(B3:B4)",
        "=MAX(C3:C4)",
    ]
    table.click((25, -42))
    table.run("min")
    assert not table.cells.writing, "it takes the other function at once"
    assert table.document.table_cell(table.table, 4, 0).shown == "1"


def test_rows_are_numbered_from_the_cell_down(table: Editor) -> None:
    set_language("es")
    table.edit(lambda d: d.insert_table_columns(table.table, 0, 1, False))
    put(table, 1, 0, "")
    steps = len(table.steps)
    table.click(A3)
    table.run("number_rows")
    assert [table.document.table_cell(table.table, row, 0).shown for row in (1, 2, 3)] == [
        "N.º",
        "1",
        "2",
    ]
    assert len(table.steps) == steps + 1
    table.click(B3)
    table.run("number_rows")
    assert "Esa columna ya tiene datos" in table.said
    # One more takes its number, with Tab too.
    table.click(A4)
    table.run("row_below")
    assert table.document.table_cell(table.table, 4, 0).shown == "3"


def test_why_rows_are_not_numbered_is_said() -> None:
    assert refusal("there are no data rows to number") == "Select cells of the data rows."
    assert refusal("the column to number says something already").startswith("That column")
    assert tr("Configure Block Table") in refusal("a table of blocks numbers its rows itself")
