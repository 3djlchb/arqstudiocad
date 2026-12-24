"""Writing in a table's cells, in the drawing (ADR 0069 D4): the cell a click
selects, what the keys do while one is selected and while one is written, the
undo steps, what is not written in, the commands and the view meanwhile, and
the letters and numbers round the table."""

import math
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QFocusEvent, QInputMethodEvent, QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadDocument, CadError
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Overlay, Polygon, Stroke
from arqstudiocad.ui.table_editor import (
    CHOSEN,
    SMALLEST,
    cell_hold_message,
    column_name,
    hold_message,
)
from arqstudiocad.ui.viewport import Viewport

NONE = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
Key = Qt.Key


class Sheet:
    """A window over a drawing with one table at (0, 0): three columns 50
    wide, a title of 11, and a header and two data rows of 9."""

    def __init__(self, qtbot: QtBot) -> None:
        self.ui = QuietUi()
        self.window = MainWindow(ui=self.ui)
        self.ui.view_for = self.window.viewport_for
        qtbot.addWidget(self.window)
        self.window.resize(1000, 700)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.show(self.window.session.new_document())
        self.table, changes = self.document.add_table((0, 0), 3, 50.0, 2)
        self.window.session.report(self.document, changes)
        self.view.zoom_extents()
        self.view.zoom(0.7)

    def show(self, document: CadDocument) -> None:
        self.document = document
        self.view: Viewport = self.window.viewports[document.id]
        # Clicks near the corner are for the table, not for the cube.
        self.view.show_navigation(cube=False, bar=False, controls=False, axes=False)
        self.cells = self.view.cells

    def text(self, row: int, column: int) -> str:
        return self.document.table_cell(self.table, row, column).text

    @property
    def rows(self) -> int:
        return len(self.document.table_grid(self.table).rows) - 1

    @property
    def steps(self) -> list[str]:
        return list(self.document.undo_history)

    @property
    def said(self) -> str:
        return self.window.command_window.history.toPlainText().splitlines()[-1]

    def mouse(
        self,
        kind: QEvent.Type,
        world: tuple[float, float],
        held: Qt.KeyboardModifier = NONE,
        shift: tuple[float, float] = (0, 0),
    ) -> None:
        at = self.view.screen_point(world) + QPointF(*shift)
        event = QMouseEvent(
            kind,
            at,
            self.view.mapToGlobal(at),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            held,
        )
        QApplication.sendEvent(self.view, event)

    def click(
        self,
        world: tuple[float, float],
        held: Qt.KeyboardModifier = NONE,
        shift: tuple[float, float] = (0, 0),
    ) -> None:
        self.mouse(QEvent.Type.MouseButtonPress, world, held, shift)
        self.mouse(QEvent.Type.MouseButtonRelease, world, held, shift)

    def double_click(self, world: tuple[float, float]) -> None:
        self.click(world)
        self.mouse(QEvent.Type.MouseButtonDblClick, world)
        self.mouse(QEvent.Type.MouseButtonRelease, world)

    @property
    def focused(self) -> QWidget:
        """What has the keyboard: the text written, or the drawing."""
        return self.cells.editor or self.view

    def key(self, key: Qt.Key, held: Qt.KeyboardModifier = NONE, text: str = "") -> None:
        """A key as Qt gives it: first to the shortcuts, unless what has the
        keyboard wants it."""
        ahead = QKeyEvent(QEvent.Type.ShortcutOverride, key, held, text)
        ahead.ignore()
        QApplication.sendEvent(self.focused, ahead)
        if key == Key.Key_Delete and not ahead.isAccepted():
            self.window.runner.execute("ERASE")
            return
        QApplication.sendEvent(self.focused, QKeyEvent(QEvent.Type.KeyPress, key, held, text))

    def type(self, text: str) -> None:
        for letter in text:
            self.key(Key(ord(letter.upper())), text=letter)

    def written(self) -> str:
        assert self.cells.editor is not None
        return self.cells.editor.toPlainText()


@pytest.fixture
def sheet(qtbot: QtBot) -> Sheet:
    return Sheet(qtbot)


# The middle of some cells.
TITLE, A2, B2, A3, B3, C4 = (75, -5.5), (25, -15), (75, -15), (25, -24), (75, -24), (125, -33)


def test_a_click_in_a_cell_selects_it_and_typing_replaces_what_it_holds(sheet: Sheet) -> None:
    sheet.click(A3)
    assert (sheet.cells.cell, sheet.cells.writing) == ((2, 0), False)
    sheet.type("P1")
    assert sheet.written() == "P1"
    assert sheet.text(2, 0) == "", "not yet"
    sheet.key(Key.Key_Return)
    assert sheet.text(2, 0) == "P1"
    assert (sheet.cells.cell, sheet.cells.writing) == ((3, 0), False)
    sheet.click(A3)
    sheet.type("Q")
    assert sheet.written() == "Q", "in place of what it held"


def test_f2_and_a_double_click_open_the_cell_as_it_is(sheet: Sheet) -> None:
    sheet.click(TITLE)
    sheet.type("Doors")
    sheet.key(Key.Key_Return)
    sheet.click((140, -5.5))
    assert sheet.cells.cell == (0, 0), "the title, whole"
    sheet.key(Key.Key_F2)
    sheet.type("!")
    assert sheet.written() == "Doors!"
    sheet.key(Key.Key_Escape)
    sheet.key(Key.Key_Escape)
    assert sheet.cells.cell is None
    sheet.double_click((140, -5.5))
    assert sheet.written() == "Doors"


def test_each_cell_written_is_one_undo_step_and_esc_makes_none(sheet: Sheet) -> None:
    before = len(sheet.steps)
    sheet.click(A3)
    sheet.type("one")
    sheet.key(Key.Key_Tab)
    sheet.type("two")
    sheet.key(Key.Key_Escape)
    assert (sheet.text(2, 0), sheet.text(2, 1)) == ("one", ""), "as it was"
    assert sheet.cells.cell == (2, 1), "still selected"
    sheet.key(Key.Key_F2)
    sheet.key(Key.Key_Return)
    assert sheet.steps[before:] == ["TABLEDIT"], "one for the one that changed"
    sheet.window.runner.execute("UNDO")
    assert sheet.text(2, 0) == ""
    assert sheet.cells.cell == (3, 0), "an undo leaves the cell selected"


def test_tab_goes_on_and_enter_back_to_where_it_set_off(sheet: Sheet) -> None:
    sheet.click(B2)
    for text, key, then in (
        ("a", Key.Key_Tab, (1, 2)),
        ("b", Key.Key_Return, (2, 1)),
        ("c", Key.Key_Return, (3, 1)),
        ("d", Key.Key_Return, (3, 1)),  # the last row: it stays
    ):
        sheet.type(text)
        sheet.key(key)
        assert sheet.cells.cell == then, text
    assert [sheet.text(*at) for at in ((1, 1), (1, 2), (2, 1), (3, 1))] == list("abcd")
    sheet.click(A2)
    sheet.key(Key.Key_Tab, SHIFT)
    assert sheet.cells.cell == (0, 0), "the title is one cell"
    sheet.key(Key.Key_Backtab, SHIFT)
    assert sheet.cells.cell == (0, 0), "nothing before it"
    sheet.key(Key.Key_Tab)
    assert sheet.cells.cell == (1, 0)
    sheet.key(Key.Key_F2)
    sheet.key(Key.Key_Backtab, SHIFT)
    assert (sheet.cells.cell, sheet.cells.writing) == ((0, 0), False)


def test_tab_in_the_last_cell_adds_a_row(sheet: Sheet) -> None:
    sheet.click(C4)
    sheet.type("last")
    sheet.key(Key.Key_Tab)
    assert (sheet.rows, sheet.cells.cell) == (5, (4, 0))
    sheet.key(Key.Key_Return)
    assert sheet.cells.cell == (4, 0)
    sheet.window.runner.execute("UNDO")
    assert (sheet.rows, sheet.text(3, 2)) == (4, "last"), "the row, not the text"
    assert sheet.cells.cell == (3, 0), "in the table still"


def test_a_new_line_in_the_cell_makes_its_row_higher(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    before = sheet.cells.editor.height() if sheet.cells.editor else 0
    sheet.key(Key.Key_Return, ALT)
    sheet.type("b")
    sheet.key(Key.Key_Enter, SHIFT)
    sheet.type("c")
    assert sheet.written() == "a\nb\nc"
    assert sheet.cells.editor is not None and sheet.cells.editor.height() > before
    sheet.key(Key.Key_Return)
    assert sheet.text(2, 0) == "a\nb\nc"
    grid = sheet.document.table_grid(sheet.table)
    assert grid.rows == [0, -11, -20, -44, -53]


def test_the_arrows_move_in_the_text_and_past_its_ends(sheet: Sheet) -> None:
    sheet.click(B3)
    for key, then in (
        (Key.Key_Left, (2, 0)),
        (Key.Key_Left, (2, 0)),
        (Key.Key_Up, (1, 0)),
        (Key.Key_Up, (0, 0)),
        (Key.Key_Down, (1, 0)),
        (Key.Key_Right, (1, 1)),
        (Key.Key_Down, (2, 1)),
    ):
        sheet.key(key)
        assert sheet.cells.cell == then, key
    sheet.type("ab")
    sheet.key(Key.Key_Left)
    assert sheet.cells.writing, "between the letters"
    sheet.key(Key.Key_Right)
    assert sheet.cells.writing
    sheet.key(Key.Key_Right)
    assert (sheet.cells.cell, sheet.text(2, 1)) == ((2, 2), "ab")
    sheet.type("x")
    sheet.key(Key.Key_Return, ALT)
    sheet.type("y")
    sheet.key(Key.Key_Up)
    assert sheet.cells.writing, "to the line above"
    sheet.key(Key.Key_Up)
    assert (sheet.cells.cell, sheet.text(2, 2)) == ((1, 2), "x\ny")
    sheet.click(B3)
    sheet.type("c")
    sheet.key(Key.Key_Home)
    sheet.key(Key.Key_Left)
    assert not sheet.cells.writing, "before the first letter"
    # An arrow with Shift selects letters, and leaves nothing.
    sheet.type("z")
    sheet.key(Key.Key_Right, SHIFT)
    assert sheet.cells.writing


def test_shift_extends_the_selection_and_delete_empties_it_at_once(sheet: Sheet) -> None:
    for at in ((1, 0), (1, 1), (2, 0), (2, 1), (2, 2)):
        sheet.document.set_table_cells(sheet.table, [(*at, "x")])
    before = len(sheet.steps)
    sheet.click(A2)
    sheet.key(Key.Key_Right, SHIFT)
    sheet.key(Key.Key_Down, SHIFT)
    assert sheet.cells.cells == (1, 0, 2, 1)
    sheet.key(Key.Key_Delete)
    assert [sheet.text(r, c) for r in (1, 2) for c in (0, 1, 2)] == ["", "", "", "", "", "x"]
    assert len(sheet.steps) == before + 1
    assert [e.kind for e in sheet.document.get_entities()] == ["ACAD_TABLE"], "not ERASE"
    # Up into the title takes all of it, and back.
    sheet.key(Key.Key_Up, SHIFT)
    sheet.key(Key.Key_Up, SHIFT)
    assert sheet.cells.cells == (0, 0, 1, 2)
    sheet.key(Key.Key_Down)
    assert sheet.cells.cells == (2, 0, 2, 0), "an arrow alone selects one"
    sheet.click(C4, SHIFT)
    assert sheet.cells.cells == (2, 0, 3, 2), "a click with Shift too"


def test_a_click_on_a_line_is_for_the_table_and_one_outside_leaves(sheet: Sheet) -> None:
    sheet.click((50, -24))
    assert sheet.cells.cell is None
    assert sheet.window.session.selection(sheet.document) == (sheet.table,)
    assert sheet.view.grips
    sheet.click(A3)
    assert sheet.cells.cell == (2, 0)
    assert sheet.window.session.selection(sheet.document) == (), "the cell alone"
    sheet.type("kept")
    sheet.click((170, -24))
    assert (sheet.cells.cell, sheet.text(2, 0)) == (None, "kept")
    assert sheet.view._window_anchor is None, "a click that only leaves"
    sheet.click((170, -24))
    assert sheet.view._window_anchor is not None, "a window's corner, as ever"


def test_a_text_in_the_cell_is_the_cell_and_another_object_is_itself(sheet: Sheet) -> None:
    sheet.document.set_table_cells(sheet.table, [(2, 0, "HHHHH")])
    line, changes = sheet.document.add_line((60, -24), (90, -24))
    sheet.window.session.report(sheet.document, changes)
    sheet.view.apply(changes)
    picked = [sheet.view.pick_at(sheet.view.screen_point((25 + x / 4, -23.5))) for x in range(20)]
    x = picked.index(sheet.table) / 4
    sheet.click((25 + x, -23.5))
    assert sheet.cells.cell == (2, 0)
    sheet.click(B3)
    assert sheet.cells.cell is None
    assert sheet.window.session.selection(sheet.document) == (line,)


def test_a_letter_of_several_keys_opens_the_cell(sheet: Sheet) -> None:
    accent = Qt.WidgetAttribute.WA_InputMethodEnabled
    assert not sheet.view.testAttribute(accent)
    sheet.click(A3)
    assert sheet.view.testAttribute(accent)
    event = QInputMethodEvent()
    event.setCommitString("Á")
    QApplication.sendEvent(sheet.view, event)
    assert sheet.written() == "Á"
    sheet.key(Key.Key_Escape)
    sheet.key(Key.Key_Escape)
    assert not sheet.view.testAttribute(accent)


def test_what_is_written_is_kept_when_the_keyboard_goes_elsewhere(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    editor = sheet.cells.editor
    assert editor is not None
    for reason in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
        QApplication.sendEvent(editor, QFocusEvent(QEvent.Type.FocusOut, reason))
        assert sheet.cells.writing, "another program, or a menu"
    QApplication.sendEvent(
        editor, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason)
    )
    assert (sheet.cells.writing, sheet.cells.cell, sheet.text(2, 0)) == (False, (2, 0), "a")


def test_a_command_writes_the_text_first_and_one_that_asks_leaves(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    sheet.window.runner.execute("UNDO")
    assert (sheet.text(2, 0), sheet.cells.cell) == ("", (2, 0))
    assert not sheet.cells.writing
    sheet.type("b")
    sheet.window.runner.execute("LINE")
    assert (sheet.text(2, 0), sheet.cells.cell) == ("b", None)
    sheet.mouse(QEvent.Type.MouseButtonDblClick, A3)
    assert sheet.cells.cell is None, "the command's click"
    sheet.window.runner.cancel()
    # The command line asks for something, which a click does not answer.
    sheet.window.runner.execute("-TABLE")
    sheet.click(A3)
    assert sheet.cells.cell is None
    sheet.window.runner.cancel()


def test_the_table_erased_is_left_and_one_selected_leaves_the_cells(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    written: list[int] = []
    write = sheet.cells.write

    def record(table: int, texts: object, add_row: bool) -> bool:
        written.append(table)
        return True

    sheet.cells.write = record
    sheet.window.session.edit(sheet.document, lambda d: d.delete_entities([sheet.table]))
    assert (sheet.cells.cell, sheet.cells.writing) == (None, False)
    assert written == [], "nothing is written in a table that is gone"
    sheet.cells.write = write
    sheet.window.runner.execute("UNDO")
    sheet.click(A3)
    sheet.window.session.select(sheet.document, [sheet.table])
    assert sheet.cells.cell is None


def test_closing_the_window_writes_the_text(sheet: Sheet) -> None:
    sheet.ui.save_changes = "no"
    sheet.click(A3)
    sheet.type("a")
    sheet.window.close()
    assert sheet.text(2, 0) == "a"


def test_the_text_follows_the_view_and_is_never_too_small(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    editor = sheet.cells.editor
    assert editor is not None

    def box() -> tuple[float, float, float]:
        at = sheet.view.screen_point((0, -20))
        return at.x(), at.y(), sheet.view.screen_point((50, -20)).x() - at.x()

    for factor in (1.0, 1.3, 0.8):
        sheet.view.zoom(factor)
        x, y, width = box()
        got = editor.geometry()
        assert abs(got.x() - x) <= 1 and abs(got.y() - y) <= 1 and abs(got.width() - width) <= 2
    large = editor.font().pixelSize()
    sheet.view.zoom(0.02)
    assert editor.font().pixelSize() == SMALLEST < large
    assert editor.width() >= 5 * SMALLEST, "room to write in"
    # The wheel over the text is the view's.
    at = QPointF(editor.rect().center())
    wheel = QWheelEvent(
        at,
        editor.mapToGlobal(at),
        QPointF(0, 0).toPoint(),
        QPointF(0, 120).toPoint(),
        Qt.MouseButton.NoButton,
        NONE,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    scale = sheet.view.view.scale
    QApplication.sendEvent(editor.viewport(), wheel)
    assert sheet.view.view.scale > scale
    # So does the middle button, dragged.
    before = sheet.view.screen_point((0, 0))
    middle, none = Qt.MouseButton.MiddleButton, Qt.MouseButton.NoButton
    for kind, by, button, held in (
        (QEvent.Type.MouseButtonPress, 0, middle, middle),
        (QEvent.Type.MouseMove, 30, none, middle),
        (QEvent.Type.MouseButtonRelease, 30, middle, none),
    ):
        # Where it is on the screen moves with the text, not with the hand.
        on_screen = QPointF(500 + by, 400)
        here = QPointF(editor.viewport().mapFromGlobal(on_screen))
        event = QMouseEvent(kind, here, on_screen, button, held, NONE)
        QApplication.sendEvent(editor.viewport(), event)
    after = sheet.view.screen_point((0, 0))
    assert abs(after.x() - before.x() - 30) < 1 and abs(after.y() - before.y()) < 1
    assert sheet.written() == "a", "and pastes nothing"


def test_a_cell_out_of_sight_is_brought_into_it(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.view.zoom(6)
    sheet.cells.select(sheet.table, 1, 0)
    frame = sheet.view.rect()
    for _ in range(5):
        sheet.key(Key.Key_Tab)
        assert sheet.cells.cell is not None
        row, column = sheet.cells.cell
        grid = sheet.document.table_grid(sheet.table)
        middle = (grid.columns[column] + 25, (grid.rows[row] + grid.rows[row + 1]) / 2)
        assert frame.contains(sheet.view.screen_point(middle).toPoint()), (row, column)


def test_a_cell_with_codes_or_on_a_locked_layer_is_not_written(
    sheet: Sheet, tmp_path: Path
) -> None:
    sheet.document.set_table_cells(sheet.table, [(2, 0, "coded"), (2, 1, "plain")])
    path = tmp_path / "table.dxf"
    sheet.document.save(path)
    text = path.read_text(encoding="utf-8").replace("\ncoded\n", "\na{\\fArial;coded}\n")
    path.write_text(text, encoding="utf-8")
    sheet.show(sheet.window.session.open_document(path))
    [entity] = sheet.document.get_entities()
    sheet.table = entity.id
    sheet.click(A3)
    sheet.type("x")
    assert not sheet.cells.writing
    assert sheet.said == cell_hold_message("formatted")
    sheet.key(Key.Key_F2)
    editor = sheet.cells.editor
    assert editor is not None and editor.isReadOnly()
    assert sheet.written() == "a{\\fArial;coded}", "shown as it is stored"
    sheet.key(Key.Key_Return, ALT)
    sheet.type("x")
    sheet.key(Key.Key_Return)
    # Delete empties those beside it, and says it.
    sheet.click(A3)
    sheet.key(Key.Key_Right, SHIFT)
    sheet.key(Key.Key_Delete)
    assert (sheet.text(2, 0), sheet.text(2, 1)) == ("a{\\fArial;coded}", "")
    assert sheet.said == cell_hold_message("formatted")

    layer = sheet.document.current_layer.id
    sheet.document.set_layer_locked(layer, True)
    sheet.click(B3)
    sheet.type("x")
    assert not sheet.cells.writing
    assert sheet.said == "This table is on a locked layer."


def test_a_table_not_written_in_yet_says_why(sheet: Sheet, tmp_path: Path) -> None:
    path = tmp_path / "turned.dxf"
    sheet.document.save(path)
    lines = path.read_text(encoding="utf-8").split("\n")
    start = lines.index("AcDbTable")
    turned = 0
    for at in range(start + 1, len(lines) - 1, 2):
        if lines[at].strip() == "145":
            lines[at + 1] = "1.0"
            turned += 1
    assert turned
    path.write_text("\n".join(lines), encoding="utf-8")
    sheet.show(sheet.window.session.open_document(path))
    [entity] = sheet.document.get_entities()
    assert sheet.document.table_grid(entity.id).hold == "turned"
    sheet.double_click(A3)
    assert sheet.cells.cell is None
    sheet.double_click((50, -24))
    assert sheet.said == hold_message("turned")
    assert "a cell's text is turned" in sheet.said


def test_every_reason_has_its_words() -> None:
    names = ("empty", "uneven", "broken", "own_rows", "linked", "several", "block", "turned")
    said = {hold_message(name) for name in (*names, "field", "tilted", "styleless")}
    assert len(said) == 11
    cells = ("formatted", "field", "locked", "tied")
    assert len({cell_hold_message(name) for name in cells}) == 4
    set_language("es")
    assert hold_message("block") not in said


def test_the_viewport_that_is_current_no_more_leaves_its_cell(sheet: Sheet) -> None:
    sheet.click(A3)
    sheet.type("a")
    sheet.window.session.apply_viewport_layout(sheet.document, "two-vertical")
    was = sheet.window.viewports[sheet.document.id]
    was.cells.select(sheet.table, 2, 0)
    other = sheet.window.model_spaces[sheet.document.id].pane_list()[1]
    other.activate_requested.emit()
    assert sheet.window.viewports[sheet.document.id] is other
    assert was.cells.cell is None


def test_the_cells_are_found_in_another_view_too(sheet: Sheet) -> None:
    sheet.view.animate_turns = False
    sheet.view.set_view("swiso")
    sheet.click(B3)
    assert sheet.cells.cell == (2, 1)
    sheet.type("iso")
    sheet.key(Key.Key_Return)
    assert sheet.text(2, 1) == "iso"


def strips(overlay: Overlay) -> tuple[list[str], int]:
    """The names round the table, and how much is drawn."""
    return [label.text for label in overlay.labels], len(overlay.items)


def test_the_letters_and_the_numbers_are_round_the_table(sheet: Sheet) -> None:
    before, _ = strips(sheet.view.overlay())
    sheet.click(B3)
    out = sheet.view.overlay()
    names, _ = strips(out)
    assert names[len(before) :] == ["A", "B", "C", "1", "2", "3", "4"]
    # Each beside its own: the letters over the first row, the numbers left.
    top, left = sheet.view.screen_point((0, 0)).y(), sheet.view.screen_point((0, 0)).x()
    labels = {label.text: label.at for label in out.labels[len(before) :]}
    middle = sheet.view.screen_point(B3)
    assert abs(labels["B"][0] - middle.x()) < 8 and labels["B"][1] < top
    assert abs(labels["3"][1] - middle.y()) < 8 and labels["3"][0] < left
    # The cell framed, its letter and its number lit.
    lit = [item for item in out.items if isinstance(item, Polygon) and item.color == CHOSEN]
    assert len(lit) == 3, "its letter, its number and the fill handle"
    [frame] = [i for i in out.items if isinstance(i, Stroke) and i.color == CHOSEN]
    corners = [sheet.view.screen_point(at) for at in ((50, -20), (100, -20), (100, -29), (50, -29))]
    for got, want in zip(frame.points, corners, strict=True):
        assert math.dist(got, (want.x(), want.y())) < 1e-6
    sheet.key(Key.Key_Escape)
    assert strips(sheet.view.overlay())[0] == before


def test_a_table_of_very_many_rows_costs_no_more_to_draw(sheet: Sheet) -> None:
    table, changes = sheet.document.add_table((1000, 0), 3, 50.0, 20_000)
    sheet.window.session.report(sheet.document, changes)
    sheet.view.zoom_extents()
    assert sheet.cells.select(table, 5_000, 1)
    names, items = strips(sheet.view.overlay())
    assert items < 60 and not any(name.isdigit() for name in names), "none can be read"
    # Close by, those in sight alone.
    sheet.view.view.zoom_at(*sheet.view._physical(sheet.view.screen_point((1000, -45_020))), 2_000)
    names, items = strips(sheet.view.overlay())
    assert "5002" in names and items < 200, "their numbers"
    started = time.perf_counter()
    for _ in range(20):
        sheet.view.overlay()
    assert (time.perf_counter() - started) / 20 < 0.05


def test_the_columns_letters_go_on_after_z() -> None:
    names = [column_name(at) for at in (0, 25, 26, 51, 52, 255, 701, 702)]
    assert names == ["A", "Z", "AA", "AZ", "BA", "IV", "ZZ", "AAA"]


def test_the_text_has_a_window_of_its_own_only_over_the_gpu_s(sheet: Sheet) -> None:
    native = Qt.WidgetAttribute.WA_NativeWindow
    sheet.click(A3)
    sheet.key(Key.Key_F2)
    assert sheet.cells.editor is not None and not sheet.cells.editor.testAttribute(native)
    sheet.key(Key.Key_Escape)
    sheet.view.setAttribute(native)
    sheet.key(Key.Key_F2)
    assert sheet.cells.editor is not None and sheet.cells.editor.testAttribute(native)


def test_table_and_tabledit_open_a_cell_once_they_end(sheet: Sheet) -> None:
    run = sheet.window.runner.execute
    sheet.ui.write_table_cell = sheet.window.write_table_cell  # type: ignore[method-assign]
    for typed in ("-TABLE", "2", "1", "300,0"):
        run(typed)
    placed = sheet.document.get_entities()[-1].id
    assert (sheet.cells.table, sheet.cells.cell, sheet.cells.writing) == (placed, (0, 0), True)
    sheet.type("Doors")
    run("TABLEDIT")
    assert sheet.document.table_cell(placed, 0, 0).text == "Doors"
    run("500,500")
    assert sheet.said == "There is no table cell to write in at that point."
    run("75,-24")
    assert (sheet.cells.table, sheet.cells.cell, sheet.cells.writing) == (sheet.table, (2, 1), True)
    sheet.key(Key.Key_Escape)
    # Cancelled, it opens nothing.
    run("TABLEDIT")
    sheet.window.runner.cancel()
    assert sheet.cells.cell is None


def test_the_core_says_where_the_cells_are_and_what_they_say() -> None:
    document = CadApplication().create_document("Doors")
    table, _ = document.add_table((10, 20), 2, 30.0, 1, texts=[["Doors"], ["Code", "Width"]])
    grid = document.table_grid(table)
    assert (grid.origin, grid.elevation) == ((10, 20), 0)
    assert (grid.across, grid.up) == ((1, 0), (0, 1))
    assert (grid.columns, grid.rows) == ([0, 30, 60], [0, -11, -20, -29])
    assert (grid.merged, grid.hold) == ([(0, 0, 0, 1)], None)
    cell = document.table_cell(table, 1, 1)
    assert (cell.text, cell.height, cell.alignment, cell.hold) == ("Width", 4.5, 5, None)
    assert document.table_cell_at((50, 5)) == (table, 1, 1)
    assert document.table_cell_at((0, 0)) is None
    changes = document.set_table_cells(table, [(1, 1, "a\nb")])
    assert changes.modified == (table,)
    assert document.table_cell(table, 1, 1).text == "a\nb"
    assert document.set_table_cells(table, [(1, 1, "a\nb")]).is_empty
    with pytest.raises(CadError, match="no cell at row 9"):
        document.set_table_cells(table, [(8, 0, "x")])
