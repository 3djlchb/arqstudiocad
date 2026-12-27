"""The Table Editor tab (ADR 0069 D5): when it is there, what its tools do to
the cells selected, the ways of selecting them, the right-click menu and the
formula bar."""

import itertools
from collections.abc import Iterator

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QMenu, QToolButton, QWidget
from pytestqt.qtbot import QtBot
from test_table_editor import A3, ALT, B2, B3, C4, NONE, SHIFT, TITLE, Key, Sheet
from test_workspaces import ribbon

from arqstudiocad.core import CadBlockTable, CadDocument
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.ribbon import IconList
from arqstudiocad.ui.table_editor import CellBox, box_name
from arqstudiocad.ui.table_tools import SizeField
from arqstudiocad.workspaces import COLUMN_WIDTH, ROW_HEIGHT, TABLE_EDITOR

TOP, SIDE = (0.0, -9.0), (-9.0, 0.0)
#: The letters over the columns and the numbers beside the rows.
LETTER_A, LETTER_B, LETTER_C = ((25, 0), TOP), ((75, 0), TOP), ((125, 0), TOP)
NUMBER_2, NUMBER_3 = ((0, -15.5), SIDE), ((0, -24.5), SIDE)
OUTSIDE = (75, 40)


class Editor(Sheet):
    """The sheet of the cell tests, filled::

    T
    A B C
    1 2 3
    4 5 6
    """

    def __init__(self, qtbot: QtBot) -> None:
        super().__init__(qtbot)
        texts = [(0, 0, "T")]
        texts += [(1 + i // 3, i % 3, text) for i, text in enumerate("ABC123456")]
        self.edit(lambda d: d.set_table_cells(self.table, texts))
        self.done = len(self.steps)

    def edit(self, change: object) -> None:
        self.window.session.edit(self.document, change)  # type: ignore[arg-type]

    @property
    def tab(self) -> str:
        shown = ribbon(self.window)
        return shown.tabs[shown.currentIndex()].name

    @property
    def tabs(self) -> list[str]:
        shown = ribbon(self.window)
        return [tab.name for i, tab in enumerate(shown.tabs) if shown.isTabVisible(i)]

    def go_to(self, name: str) -> None:
        shown = ribbon(self.window)
        shown.setCurrentIndex([tab.name for tab in shown.tabs].index(name))

    def run(self, tool: str) -> None:
        self.window.table_tools.actions[f"table:{tool}"].trigger()

    @property
    def whole(self) -> str | None:
        return self.cells.whole

    def leave_by_click(self) -> None:
        self.click(OUTSIDE)

    def leave_by_button(self) -> None:
        self.run("close")

    def pressed(self) -> set[str]:
        """The tools that show pressed, but those of a text set as any is."""
        return self.all_pressed() - {"wrap", "flat"}

    def all_pressed(self) -> set[str]:
        actions = self.window.table_tools.actions
        return {key.split(":")[1] for key, action in actions.items() if action.isChecked()}

    def says(self) -> list[str]:
        grid = self.document.table_grid(self.table)
        return [
            " ".join(
                "." if self.covered(row, column) else self.text(row, column) or "."
                for column in range(len(grid.columns) - 1)
            )
            for row in range(len(grid.rows) - 1)
        ]

    def covered(self, row: int, column: int) -> bool:
        """Whether a merged cell hides this one."""
        return any(
            top <= row <= bottom and left <= column <= right and (row, column) != (top, left)
            for top, left, bottom, right in self.document.table_grid(self.table).merged
        )

    def drag(self, start: tuple[float, float], *to: tuple[float, float]) -> None:
        self.mouse(QEvent.Type.MouseButtonPress, start)
        for world in to:
            at = self.view.screen_point(world)
            move = QMouseEvent(
                QEvent.Type.MouseMove,
                at,
                self.view.mapToGlobal(at),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                NONE,
            )
            QApplication.sendEvent(self.view, move)
        self.mouse(QEvent.Type.MouseButtonRelease, to[-1])

    def menu(self, world: tuple[float, float], shift: tuple[float, float] = (0, 0)) -> QMenu | None:
        self.window.context_menu = None
        at = self.view.screen_point(world) + QPointF(*shift)
        self.view.context_requested.emit(self.view.mapToGlobal(at).toPoint(), False)
        menu = self.window.context_menu
        if menu is not None:
            menu.close()
        return menu

    def field(self, name: str) -> SizeField:
        for group in ribbon(self.window).tab_groups("table_editor"):
            found = group.controls.get(name)
            if isinstance(found, SizeField):
                return found
        raise AssertionError(name)

    def bar_key(self, key: Qt.Key, held: Qt.KeyboardModifier = NONE, text: str = "") -> None:
        field = self.window.formula_bar.field
        QApplication.sendEvent(field, QKeyEvent(QEvent.Type.KeyPress, key, held, text))


@pytest.fixture
def table(qtbot: QtBot) -> Iterator[Editor]:
    yield Editor(qtbot)
    set_language("en")


# The tab


def test_the_tab_is_there_while_a_cell_is_selected_and_gives_way_to_the_one_before(
    table: Editor,
) -> None:
    table.go_to("annotate")
    assert "table_editor" not in table.tabs
    bar = table.window.formula_bar
    assert not bar.isVisible()
    table.click(B3)
    QApplication.processEvents()
    assert table.tab == "table_editor" and bar.isVisible()
    table.click(C4)
    table.key(Key.Key_Escape)
    assert table.tab == "annotate" and "table_editor" not in table.tabs
    QApplication.processEvents()
    assert not bar.isVisible()
    for leave in (table.leave_by_click, table.leave_by_button):
        table.click(B3)
        assert table.tab == "table_editor"
        leave()
        assert table.cells.cell is None and table.tab == "annotate"
    # The user's own choice of a tab stays, here and after.
    table.click(B3)
    table.go_to("view")
    table.click(C4)
    table.key(Key.Key_Left)
    assert table.tab == "view" and "table_editor" in table.tabs
    table.key(Key.Key_Escape)
    assert table.tab == "view"


def test_selecting_a_cell_does_not_move_the_drawing(table: Editor, qtbot: QtBot) -> None:
    window = table.window
    parts = {
        "strip": window.tabs_strip,
        "view": table.view,
        "command window": window.command_window,
        "status bar": window.statusBar(),
    }

    def places() -> dict[str, tuple[int, int, int]]:
        """Each part's top, width and height: what moved is said by name."""
        origin = QPoint(0, 0)
        return {
            name: (part.mapTo(window, origin).y(), part.width(), part.height())
            for name, part in parts.items()
        }

    # The window just opened may still be laying itself out.
    before = places()
    for _ in range(20):
        qtbot.wait(50)
        last, before = before, places()
        if last == before:
            break
    corner = table.view.mapToGlobal(QPoint(0, 0))
    table.double_click(B3)
    QApplication.processEvents()
    assert places() == before
    assert table.view.mapToGlobal(QPoint(0, 0)) == corner
    assert table.cells.cell == (2, 1) and table.cells.writing


def test_another_drawing_or_the_table_s_closed_leaves_it(table: Editor) -> None:
    table.click(B3)
    first = table.document
    table.window.session.new_document()
    assert "table_editor" not in table.tabs and table.window.table_tools.cells is None
    table.window.session.activate(first)
    assert table.cells.cell is None and "table_editor" not in table.tabs
    table.click(B3)
    assert table.tab == "table_editor"
    table.ui.unsaved = "discard"  # type: ignore[attr-defined]
    table.window.session.close(first)
    assert "table_editor" not in table.tabs and not table.window.formula_bar.isVisible()


def test_in_the_block_editor_its_own_tab_comes_back(table: Editor) -> None:
    table.window.workspaces.set_context("block_editor")
    assert table.tab == "block_editor"
    table.window.workspaces.set_context(TABLE_EDITOR)
    assert table.tab == "table_editor"
    table.window.workspaces.set_context("block_editor")
    assert table.tab == "block_editor"


def test_the_tools_are_no_commands_and_no_toolbar_takes_them(table: Editor) -> None:
    discipline = table.window.workspaces.discipline
    assert discipline is not None
    assert not any(name.startswith("table:") for name in discipline.items())
    assert not any(name.startswith("table:") for name in table.window.toolbar_actions)


# Selecting


def test_a_drag_selects_cells_and_goes_no_further_than_the_table(table: Editor) -> None:
    table.drag(B2, C4)
    assert table.cells.cells == (1, 1, 3, 2) and table.cells.cell == (1, 1)
    table.drag(C4, A3)
    assert table.cells.cells == (2, 0, 3, 2) and table.cells.cell == (3, 2)
    table.drag(B3, C4, (400, -200))
    assert table.cells.cells == (2, 1, 3, 2)
    table.drag(B3, (75, 60))
    assert table.cells.cells == (0, 0, 2, 2), "over the title, all of it"
    # One that starts outside is a window, as anywhere else.
    table.key(Key.Key_Escape)
    table.drag((-20, 20), (170, -60))
    assert table.cells.cell is None
    assert table.window.session.selection(table.document) == (table.table,)


def test_a_drag_whose_end_is_not_heard_does_not_take_the_next_click(table: Editor) -> None:
    table.mouse(QEvent.Type.MouseButtonPress, B2)
    table.view.cells.press(table.view.screen_point(B2), None)
    table.view._cell_drag = True
    table.click(C4)
    assert table.cells.cells == (3, 2, 3, 2)


def test_a_drag_that_starts_on_another_object_is_not_for_the_cells(table: Editor) -> None:
    _line, changes = table.document.add_line((60, -24), (90, -24))
    table.window.session.report(table.document, changes)
    table.drag((75, -24), (125, -33))
    assert table.cells.cell is None


def test_the_letters_and_the_numbers_select_whole_columns_and_rows(table: Editor) -> None:
    table.click(B3)
    table.click(*_at(LETTER_B))
    assert table.cells.cells == (0, 1, 3, 1), "the title takes no more columns"
    assert table.whole == "columns"
    assert list(table.cells.each()) == [(1, 1), (2, 1), (3, 1)]
    table.click(LETTER_C[0], SHIFT, LETTER_C[1])
    assert table.cells.cells == (0, 1, 3, 2)
    table.click(*_at(NUMBER_3))
    assert table.cells.cells == (2, 0, 2, 2) and table.whole == "rows"
    table.key(Key.Key_Up, SHIFT)
    assert table.cells.cells == (1, 0, 2, 2)
    table.key(Key.Key_Left, SHIFT)
    assert table.cells.cells == (1, 0, 2, 2), "they are whole already"
    # An arrow, and Shift and a click in a cell, are of cells again.
    table.key(Key.Key_Down)
    assert table.whole is None and table.cells.cells == (3, 0, 3, 0)
    table.click(*_at(LETTER_A))
    table.click(B3, SHIFT)
    assert table.whole is None and table.cells.cells == (0, 0, 2, 2)


def _at(
    name: tuple[tuple[float, float], tuple[float, float]],
) -> tuple[tuple[float, float], Qt.KeyboardModifier, tuple[float, float]]:
    return name[0], NONE, name[1]


def test_a_drag_over_the_letters_selects_columns(table: Editor) -> None:
    table.click(B3)
    start = table.view.screen_point(LETTER_A[0]) + QPointF(*TOP)
    end = table.view.screen_point(LETTER_B[0]) + QPointF(*TOP)
    assert table.cells.press(start, None)
    table.cells.drag(end)
    assert table.cells.cells == (0, 0, 3, 1) and table.cells.whole == "columns"


def test_delete_empties_a_column_but_not_the_title_over_it(table: Editor) -> None:
    table.click(B3)
    table.click(*_at(LETTER_A))
    table.key(Key.Key_Delete)
    assert table.says() == ["T . .", ". B C", ". 2 3", ". 5 6"]


# Rows and columns


def test_rows_go_in_beside_the_selected_ones_as_many_as_they_are(table: Editor) -> None:
    table.drag(A3, C4)
    table.run("row_below")
    assert table.says() == ["T . .", "A B C", "1 2 3", "4 5 6", ". . .", ". . ."]
    assert table.cells.cells == (2, 0, 3, 2), "the cells selected stay"
    assert len(table.steps) == table.done + 1
    table.window.runner.execute("U")
    table.click(B3)
    table.run("row_above")
    assert table.says() == ["T . .", "A B C", ". . .", "1 2 3", "4 5 6"]
    table.click(*_at(LETTER_B))
    table.run("row_below")
    assert table.rows == 6, "a whole column selected puts in one row, not five"


def test_columns_go_in_and_out(table: Editor) -> None:
    table.click(B3)
    table.run("column_right")
    assert table.says()[1:] == ["A B . C", "1 2 . 3", "4 5 . 6"]
    table.run("column_left")
    assert table.says()[1] == "A . B . C"
    table.click(*_at(LETTER_A))
    table.run("delete_columns")
    assert table.says() == ["T . . .", ". B . C", ". 2 . 3", ". 5 . 6"]
    assert table.cells.cells == (0, 0, 0, 3), "the title, whole"
    table.click(*_at(NUMBER_2))
    table.run("delete_rows")
    assert table.says() == ["T . . .", ". 2 . 3", ". 5 . 6"]
    assert table.cells.cells == (1, 0, 1, 0)


def test_the_last_rows_and_columns_stay_and_it_is_said(table: Editor) -> None:
    table.click(B3)
    table.click(*_at(LETTER_A))
    table.run("delete_rows")
    assert table.said == "The table needs at least one row."
    table.click(*_at(NUMBER_2))
    table.run("delete_columns")
    assert table.said == "The table needs at least one column."
    assert len(table.steps) == table.done


def test_the_fields_show_and_give_the_sizes(table: Editor) -> None:
    table.click(B3)
    width, height = table.field(COLUMN_WIDTH), table.field(ROW_HEIGHT)
    assert (width.field.text(), height.field.text()) == ("50", "9")

    def give(field: SizeField, text: str) -> None:
        field.field.setFocus()
        field.field.selectAll()
        field.field.insert(text)
        field.field.returnPressed.emit()
        field.field.editingFinished.emit()

    give(width, "80")
    assert table.document.table_grid(table.table).columns == [0, 50, 130, 180]
    table.click(B3)
    table.key(Key.Key_Right, SHIFT)
    table.key(Key.Key_Down, SHIFT)
    assert (width.field.text(), height.field.text()) == ("", "9"), "not alike"
    give(height, "20")
    grid = table.document.table_grid(table.table)
    assert [round(y, 6) for y in grid.rows] == [0, -11, -20, -40, -60]
    # Lower than its text: as high as it needs.
    give(height, "1")
    assert height.field.text() == "9"
    steps = len(table.steps)
    give(width, "wide")
    assert table.said == "wide is not a size: a number above 0."
    give(width, "-5")
    assert width.field.text() == "" and len(table.steps) == steps
    # Esc gives up what is typed.
    width.field.setFocus()
    width.field.insert("7")
    QApplication.sendEvent(width.field, QKeyEvent(QEvent.Type.KeyPress, Key.Key_Escape, NONE))
    assert width.field.text() == "" and len(table.steps) == steps
    assert table.cells.cells == (2, 1, 3, 2)


def test_sizes_are_made_alike_and_fitted(table: Editor) -> None:
    sizes = {"columns": [(0, 20.0), (1, 100.0)], "rows": [(2, 30.0)]}
    table.edit(lambda d: d.set_table_sizes(table.table, **sizes))
    assert table.cells.select(table.table, 2, 0)
    table.key(Key.Key_Right, SHIFT)
    table.run("even_columns")
    grid = table.document.table_grid(table.table)
    assert grid.columns == [0, 60, 120, 170]
    table.click(B3)
    table.run("even_rows")
    rows = table.document.table_grid(table.table).rows
    assert [round(a - b, 6) for a, b in itertools.pairwise(rows)] == [11, 9, 30, 30]
    table.click(B3)
    table.run("fit")
    grid = table.document.table_grid(table.table)
    assert grid.columns[2] - grid.columns[1] < 20 and grid.columns[1] == 60
    assert round(grid.rows[2] - grid.rows[3], 6) == 9


# Merging and aligning


def test_cells_are_merged_and_set_apart(table: Editor) -> None:
    table.click(B3)
    table.run("merge_all")
    assert table.said == "Select the cells to merge." and len(table.steps) == table.done
    table.run("unmerge")
    assert table.said == "There are no merged cells in the selection."
    table.drag(A3, C4)
    table.run("merge_rows")
    assert table.says()[2:] == ["1 . .", "4 . ."]
    assert "only the first text" in table.said
    table.run("unmerge")
    table.window.runner.execute("U")
    table.window.runner.execute("U")
    table.drag(A3, C4)
    table.run("merge_columns")
    assert table.says()[2:] == ["1 2 3", ". . ."]
    table.run("merge_all")
    assert table.says()[2:] == ["1 . .", ". . ."]
    assert [2, 0, 3, 2] in [list(box) for box in table.document.table_grid(table.table).merged]
    table.click(*_at(LETTER_B))
    table.run("merge_columns")
    assert table.said == "The selection cuts through merged cells: select them whole."
    # By rows, a column alone has nothing to merge.
    table.window.runner.execute("U")
    table.window.runner.execute("U")
    table.click(B3)
    table.drag(A3, (25, -33))
    table.run("merge_rows")
    assert table.said == "Select the cells to merge."


def test_the_text_goes_where_it_is_sent_and_the_buttons_show_it(table: Editor) -> None:
    table.click(B3)
    assert table.pressed() == {"top", "center"}
    table.run("right")
    assert table.pressed() == {"top", "right"}
    table.run("bottom")
    assert table.pressed() == {"bottom", "right"}
    assert table.document.table_cell(table.table, 2, 1).alignment == 9
    # Pressed again it stays pressed, with nothing done.
    steps = len(table.steps)
    table.run("right")
    assert table.pressed() == {"bottom", "right"} and len(table.steps) == steps
    table.click(C4)
    assert table.pressed() == {"top", "center"}
    # A column's do not move the title over it.
    table.click(*_at(LETTER_A))
    table.run("left")
    alignments = [table.document.table_cell(table.table, row, 0).alignment for row in range(4)]
    assert alignments == [5, 4, 1, 1]
    table.key(Key.Key_Escape)
    assert table.pressed() == set()


# With a text being written


def test_what_is_being_written_is_written_first(table: Editor) -> None:
    table.click(B3)
    table.type("new")
    table.run("row_above")
    assert table.says()[2:4] == [". . .", "1 new 3"]
    assert not table.cells.writing
    assert len(table.steps) == table.done + 2


def test_a_locked_layer_and_a_running_command_change_nothing(table: Editor) -> None:
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    steps = len(table.steps)
    table.click(B3)
    table.run("right")
    assert table.said == "This table is on a locked layer."
    assert table.pressed() == {"top", "center"} and len(table.steps) == steps


def test_a_table_of_blocks_says_where_its_cells_come_from(table: Editor) -> None:
    from arqstudiocad.block_tables import template_table

    made, changes = table.document.add_block_table((0, 100), template_table("budget"))
    table.window.session.report(table.document, changes)
    assert table.cells.select(made, 0, 0)
    table.run("delete_rows")
    assert "Configure Block Table" in table.said
    menu = table.window.table_tools.menu()
    assert names(menu)[-1] == "configure"
    asked = []

    def configure(document: CadDocument, table: int, config: CadBlockTable) -> None:
        asked.append((document, table, config.title))

    table.ui.configure_block_table = configure  # type: ignore[method-assign]
    menu.actions()[-1].trigger()
    assert asked == [(table.document, made, template_table("budget").title)]
    assert len(table.steps) == table.done + 1


# The menu


def names(menu: QMenu | None) -> list[str]:
    assert menu is not None
    return [action.objectName() for action in menu.actions() if not action.isSeparator()]


def test_a_right_click_offers_the_tools_for_the_cells(table: Editor) -> None:
    inserts = ["row_above", "row_below", "column_left", "column_right"]
    usual = ["cut", "copy", "paste", *inserts, "delete_rows", "delete_columns"]
    ending = ["sort_up", "sort_down", "clear", "export", "block_in_cell"]
    table.click(B3)
    assert names(table.menu(B3)) == [*usual, *ending]
    table.drag(A3, B3)
    menu = table.menu(B3)
    assert names(menu) == [*usual, "merge_all", *ending]
    assert table.cells.cells == (2, 0, 2, 1), "inside, what is selected stays"
    assert menu is not None
    next(a for a in menu.actions() if a.objectName() == "merge_all").trigger()
    assert table.says()[2] == "1 . 3"
    assert names(table.menu(B3)) == [*usual, "unmerge", *ending]
    menu = table.menu(C4)
    assert table.cells.cells == (3, 2, 3, 2), "outside, the cell there is selected"
    assert menu is not None
    next(a for a in menu.actions() if a.objectName() == "clear").trigger()
    assert table.says()[3] == "4 5 ."
    table.menu(*LETTER_B)
    assert table.cells.cells == (0, 1, 3, 1)
    assert table.menu(*LETTER_B) is not None and table.cells.cells == (0, 1, 3, 1)
    menu = table.menu(OUTSIDE)
    assert menu is not None and "repeat" in names(menu), "the drawing's own"


def test_the_menu_key_opens_it_too(table: Editor) -> None:
    table.click(B3)
    table.view.context_requested.emit(table.view.mapToGlobal(QPoint(1, 1)), True)
    menu = table.window.context_menu
    assert menu is not None and menu.objectName() == "table_menu"
    menu.close()


# The formula bar


def test_the_bar_names_the_cells_and_shows_what_they_hold(table: Editor) -> None:
    bar = table.window.formula_bar
    table.click(B3)
    assert (bar.name.text(), bar.field.toPlainText()) == ("B3", "2")
    table.drag(B3, C4)
    assert (bar.name.text(), bar.field.toPlainText()) == ("B3:C4", "2")
    table.click(TITLE)
    assert (bar.name.text(), bar.field.toPlainText()) == ("A1:C1", "T")
    assert not bar.accept_button.isEnabled()
    table.type("ab")
    assert bar.field.toPlainText() == "ab" and bar.accept_button.isEnabled()
    bar.drop_button.click()
    assert not table.cells.writing and bar.field.toPlainText() == "T"
    table.type("ab")
    bar.accept_button.click()
    assert table.text(0, 0) == "ab" and table.cells.cell == (0, 0)


def test_a_text_is_written_in_the_bar(table: Editor) -> None:
    bar = table.window.formula_bar
    table.click(B3)
    bar.field.setFocus()
    assert table.cells.writing and QApplication.focusWidget() is bar.field
    bar.field.selectAll()
    bar.field.insertPlainText("long")
    assert table.written() == "long", "it shows in the cell meanwhile"
    table.bar_key(Key.Key_Return, ALT)
    bar.field.insertPlainText("text")
    table.bar_key(Key.Key_Left)
    assert table.cells.writing, "the arrows stay in it"
    table.bar_key(Key.Key_Return)
    assert table.text(2, 1) == "long\ntext" and table.cells.cell == (3, 1)
    assert QApplication.focusWidget() is table.view
    assert len(table.steps) == table.done + 1

    bar.field.setFocus()
    bar.field.insertPlainText("x")
    table.bar_key(Key.Key_Escape)
    assert not table.cells.writing and bar.field.toPlainText() == "5"
    assert len(table.steps) == table.done + 1
    # The keyboard elsewhere writes it, as the cell's own does.
    bar.field.setFocus()
    bar.field.selectAll()
    bar.field.insertPlainText("y")
    table.window.command_window.input.setFocus()
    assert table.text(3, 1) == "y" and not table.cells.writing


def test_from_the_cell_to_the_bar_goes_on_with_the_same_text(table: Editor) -> None:
    bar = table.window.formula_bar
    table.click(B3)
    table.type("ab")
    editor = table.cells.editor
    assert editor is not None
    bar.field.setFocus()
    assert table.cells.editor is editor and bar.field.toPlainText() == "ab"
    editor.setFocus()
    assert table.cells.editor is editor
    assert len(table.steps) == table.done
    table.cells.done("enter")
    assert table.text(2, 1) == "ab"


def test_the_bar_does_not_write_in_a_cell_that_is_held(table: Editor) -> None:
    bar = table.window.formula_bar
    layer = table.document.current_layer.id
    table.edit(lambda d: d.set_layer_locked(layer, True))
    table.click(B3)
    bar.field.setFocus()
    assert not table.cells.writing
    assert table.said == "This table is on a locked layer."
    assert QApplication.focusWidget() is table.view


def test_cells_have_the_names_of_a_spreadsheet_s() -> None:
    boxes: dict[CellBox, str] = {(0, 0, 0, 0): "A1", (2, 1, 4, 27): "B3:AB5"}
    assert {box: box_name(box) for box in boxes} == boxes


# In every language and layout


def test_it_follows_the_language_and_the_theme(table: Editor) -> None:
    table.window.change_language("es")
    table.click(B3)
    shown = ribbon(table.window)
    assert shown.tabText(shown.currentIndex()) == "Editor de tabla"
    groups = shown.tab_groups("table_editor")
    titles = [group.title.text() for group in groups]
    assert titles == [
        "Portapapeles",
        "Formato",
        "Alineación",
        "Número",
        "Fórmulas",
        "Bloques",
        "Filas y columnas",
        "Datos",
        "Diseño",
        "Configuración",
        "Cerrar",
    ]
    assert table.field(COLUMN_WIDTH).label.text() == "Anchura"
    menu = table.menu(B3)
    assert menu is not None and menu.actions()[0].text() == "Cortar\tCtrl+X"
    icons = {key: a.icon().cacheKey() for key, a in table.window.table_tools.actions.items()}
    table.window.change_theme("light" if table.window.theme == "dark" else "dark")
    after = {key: a.icon().cacheKey() for key, a in table.window.table_tools.actions.items()}
    assert all(after[key] != icons[key] for key in icons)


def test_every_button_works_on_the_cells_without_taking_the_keyboard(table: Editor) -> None:
    table.click(B3)
    groups = ribbon(table.window).tab_groups("table_editor")
    buttons = {button.objectName(): button for group in groups for button in group.buttons}
    insert = buttons["ribbon_button_menu_table_insert"]
    assert insert.icon().cacheKey() != 0 and isinstance(insert.menu(), IconList)
    buttons["ribbon_button_table_left"].click()
    assert table.pressed() == {"top", "left"}
    assert QApplication.focusWidget() is table.view
    menu = insert.menu()
    menu.aboutToShow.emit()
    row_below = next(b for b in menu.findChildren(QToolButton) if b.text() == "Row Below")
    row_below.click()
    assert table.says()[3] == ". . ."
    widest = max(groups, key=QWidget.width)
    assert widest.isVisible()


def test_the_classic_layout_has_the_menu_and_the_bar(table: Editor) -> None:
    table.window.workspaces.show(None, "classic")
    table.click(B3)
    QApplication.processEvents()
    assert table.window.formula_bar.isVisible()
    assert names(table.menu(B3))[0] == "cut"
