"""Writing in a table's cells, in the drawing (ADR 0069 D4).

A click in a cell selects it, a drag several, and one on the column letters
or the row numbers round the table whole columns or rows. Typing then
replaces what the cell holds; F2 or a double click opens it as it is. The
text is written in a widget over the cell, which the viewport's zoom and pan
take along. The core says where the cells are and changes them; the window
writes (``write``), one undo step for each cell.

:class:`TableCells` holds which cell of which table is selected, for one
viewport, and :class:`CellEditor` is the widget.
"""

import math
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator, Sequence
from typing import Literal

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QFocusEvent,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QTextCursor,
    QTextOption,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QFrame, QPlainTextEdit, QWidget

from arqstudiocad.core import (
    CadCellClip,
    CadDocument,
    CadError,
    CadTableCell,
    CadTableGrid,
    CadTextList,
    CadView,
)
from arqstudiocad.i18n import tr
from arqstudiocad.ui.cell_formulas import (
    in_english,
    in_language,
    is_formula,
    named_cells,
    takes_cell,
    takes_function,
)
from arqstudiocad.ui.cell_lists import ListWriter, first_mark, says_nothing
from arqstudiocad.ui.overlay import RGBA, XY, Fill, Label, Overlay, Polygon, Stroke, rectangle

type Cell = tuple[int, int]
#: Cells: first row and column, last row and column.
type CellBox = tuple[int, int, int, int]
#: Which of a table's names are selected: its rows' numbers, or its columns'
#: letters.
type Side = Literal["rows", "columns"]
#: What the window writes in a table: its id, the texts with their row and
#: column, and whether a row is added first. Whether it was done.
type Writer = Callable[[int, Sequence[tuple[int, int, str]], bool], bool]

#: How far out of the table its letters and its numbers go, in logical
#: pixels, at least: a wider number takes more.
STRIP = 18.0
#: A row or a column narrower than this has no name of its own shown.
NARROW = 9.0
#: The text being written is never smaller than this, nor larger, in pixels.
SMALLEST, LARGEST = 12, 120
#: The height of a font for capitals of height 1, about.
CAPITALS = 1.4
#: The editor's border, and the room between it and the text.
BORDER, ROOM = 2, 2
#: The room at the sides of a formula shown in its cell.
FORMULA_ROOM = 4
#: The frame of the selected cells, and what is selected of the strips.
CHOSEN: RGBA = (232, 118, 44, 255)
CHOSEN_TEXT: RGBA = (20, 20, 20, 255)
#: The fill handle, at the last corner of the cells selected: its size, and
#: how far from its middle it is still taken, in pixels.
HANDLE, HANDLE_REACH = 7.0, 6.0
#: The grips in the middle of the right and the lower side of the cells
#: selected (ADR 0069 D5): half their size, their color, and how long in
#: pixels a side is to have one.
GRIP: float = 4.0
GRIP_COLOR: RGBA = (30, 144, 255, 255)
GRIP_ROOM = 24.0
#: The frame of the cells named by the formula being written.
NAMED: RGBA = (30, 144, 255, 255)

_ENTER = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_ARROWS = {
    Qt.Key.Key_Left: (0, -1),
    Qt.Key.Key_Right: (0, 1),
    Qt.Key.Key_Up: (-1, 0),
    Qt.Key.Key_Down: (1, 0),
}
_COMMANDING = (
    Qt.KeyboardModifier.ControlModifier
    | Qt.KeyboardModifier.AltModifier
    | Qt.KeyboardModifier.MetaModifier
)


def column_name(column: int) -> str:
    """A column's letters, the first ``A``, after ``Z`` ``AA``."""
    name = ""
    column += 1
    while column:
        column, rest = divmod(column - 1, 26)
        name = chr(ord("A") + rest) + name
    return name


def box_name(box: CellBox) -> str:
    """Cells by their names: ``B3``, or ``B3:C5``."""
    top, left, bottom, right = box
    first, last = f"{column_name(left)}{top + 1}", f"{column_name(right)}{bottom + 1}"
    return first if first == last else f"{first}:{last}"


def hold_message(hold: str) -> str:
    """Why a table's cells are not written in (``CadTableGrid.hold``)."""
    why = {
        "empty": tr("it has no cells"),
        "uneven": tr("its rows have different numbers of cells"),
        "broken": tr("it is broken into parts"),
        "own_rows": tr("it changes its table style's rows"),
        "linked": tr("it is linked to other data"),
        "several": tr("a cell holds more than one thing"),
        "block": tr("a cell holds a block with attributes"),
        "styleless": tr("its table style is not in the drawing"),
        "turned": tr("a cell's text is turned"),
        "field": tr("a cell holds a field with no value"),
        "tilted": tr("it does not lie level"),
    }[hold]
    return tr("The cells of this table cannot be written in yet: {why}.", why=why)


def cell_hold_message(hold: str) -> str:
    """Why one cell is not written in (``CadTableCell.hold``)."""
    return {
        "formatted": tr(
            "The text of this cell has formatting codes: it is shown as it is "
            "stored and cannot be edited yet."
        ),
        "field": tr("This cell holds a field: it cannot be edited yet."),
        "locked": tr("This cell is locked."),
        "tied": tr("This cell comes from the drawing's blocks: a double click says how."),
    }[hold]


class CellEditor(QPlainTextEdit):
    """The text of a cell being written, over it. Enter, Tab and the arrows
    past the text's ends finish it and go on (``finished``, with how many
    rows and columns, or a key's name); Esc drops it."""

    #: The text is done: ``"enter"``, ``"tab"``, ``"backtab"``, or ``""`` to
    #: stay; or an arrow's rows and columns.
    finished = Signal(object)
    dropped = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._under = parent
        self.setObjectName("table_cell")
        #: Where the same text is written too: the keyboard going there ends
        #: nothing.
        self.mate: QWidget | None = None
        #: Whether the pointer, which took the keyboard, may give this text a
        #: cell of the drawing: that ends nothing either.
        self.points: Callable[[CellEditor], bool] = lambda writer: False
        # Over a window the GPU presents to, only another window shows.
        if parent.testAttribute(Qt.WidgetAttribute.WA_NativeWindow):
            self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(ROOM)
        self.setAccessibleName(tr("Table cell"))
        #: The lists of its text.
        self.lists = ListWriter(self)
        self.textChanged.connect(self.lists.typed)

    def setPlainText(self, text: str) -> None:  # noqa: N802 (Qt API)
        self.lists.fresh()
        super().setPlainText(text)

    def height_needed(self) -> int:
        """What its lines take, wrapped as they are, with its border."""
        lines, block = 0.0, self.document().firstBlock()
        while block.isValid():
            lines += self.blockBoundingRect(block).height()
            block = block.next()
        return math.ceil(lines) + 2 * (BORDER + ROOM)

    def _at_edge(self, key: int) -> bool:
        """Whether an arrow has nowhere to go in the text. In a formula it
        stays: half written, it is none."""
        if is_formula(self.toPlainText()):
            return False
        cursor = self.textCursor()
        if cursor.hasSelection():
            return False
        if key == Qt.Key.Key_Left:
            return cursor.atStart()
        if key == Qt.Key.Key_Right:
            return cursor.atEnd()
        way = (
            QTextCursor.MoveOperation.Up if key == Qt.Key.Key_Up else QTextCursor.MoveOperation.Down
        )
        return not cursor.movePosition(way)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        key, held = event.key(), event.modifiers()
        if key == Qt.Key.Key_Escape:
            self.dropped.emit()
        elif self.lists.key(event):
            pass
        elif key in _ENTER and held & (
            Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier
        ):
            if not self.isReadOnly():
                self.insertPlainText("\n")
        elif key in _ENTER:
            self.finished.emit("enter")
        elif key == Qt.Key.Key_Tab and not held & _COMMANDING:
            self.finished.emit("tab")
        elif key == Qt.Key.Key_Backtab:
            self.finished.emit("backtab")
        elif (
            key in _ARROWS and not held & ~Qt.KeyboardModifier.KeypadModifier and self._at_edge(key)
        ):
            self.finished.emit(_ARROWS[Qt.Key(key)])
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt API)
        super().focusOutEvent(event)
        if self.mate is not None and QApplication.focusWidget() is self.mate:
            return
        if event.reason() == Qt.FocusReason.MouseFocusReason and self.points(self):
            return
        # Another program in front, or the text's own menu, end nothing.
        if event.reason() not in (
            Qt.FocusReason.ActiveWindowFocusReason,
            Qt.FocusReason.PopupFocusReason,
        ):
            self.finished.emit("")

    # The view zooms and pans under the text as anywhere else.

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt API)
        under = self._under
        given = QWheelEvent(
            under.mapFromGlobal(event.globalPosition()),
            event.globalPosition(),
            event.pixelDelta(),
            event.angleDelta(),
            event.buttons(),
            event.modifiers(),
            event.phase(),
            event.inverted(),
        )
        QApplication.sendEvent(under, given)
        event.accept()

    def _for_the_view(self, event: QMouseEvent) -> bool:
        """Gives the view what the middle button does; whether it was it."""
        middle = Qt.MouseButton.MiddleButton
        if event.button() != middle and not event.buttons() & middle:
            return False
        under = self._under
        given = QMouseEvent(
            event.type(),
            under.mapFromGlobal(event.globalPosition()),
            event.globalPosition(),
            event.button(),
            event.buttons(),
            event.modifiers(),
        )
        QApplication.sendEvent(under, given)
        event.accept()
        return True

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._for_the_view(event):
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._for_the_view(event):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._for_the_view(event):
            super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if not self._for_the_view(event):
            super().mouseDoubleClickEvent(event)


class TableCells:
    """The cells of a table selected in a viewport, and the one being
    written. ``view`` and ``document`` are the viewport's; ``widget`` is the
    viewport itself, which draws :meth:`draw` and gives the keys and the
    clicks first to :meth:`key` and :meth:`click`."""

    def __init__(self, widget: QWidget, document: CadDocument, view: CadView) -> None:
        self._widget = widget
        self._document = document
        self._view = view
        #: Writes in a table; the window's, which makes the undo step and
        #: says what went wrong.
        self.write: Writer = lambda table, texts, add_row: False
        #: Says a line to the user.
        self.say: Callable[[str], None] = lambda text: None
        #: Whether cells can be selected now: no command asks for anything.
        self.available: Callable[[], bool] = lambda: True
        #: A cell was selected: nothing else is.
        self.entered: Callable[[], None] = lambda: None
        #: A cell made from the drawing's blocks was opened (ADR 0069 D9):
        #: its table, row and column.
        self.tied: Callable[[int, int, int], None] = lambda table, row, column: None
        #: What is selected, or being written, or what it says, changed.
        self.changed: Callable[[], None] = lambda: None
        #: Moves the view, in logical pixels, to show a cell.
        self.pan: Callable[[float, float], None] = lambda dx, dy: None
        #: Copies cells over others beside them: the fill handle was let go.
        self.fill: Callable[[CellBox, CellBox], None] = lambda source, target: None
        #: Gives the columns selected a width all together, or the rows a
        #: height: one of their grips was let go.
        self.resize: Callable[[Side, float], None] = lambda side, whole: None
        #: Makes the columns selected as wide as their texts, or the rows as
        #: high: a double click on their grip.
        self.fit: Callable[[Side], None] = lambda side: None
        #: Tells what helps to go on with the formula being written, as far as
        #: its cursor; nothing once it is not.
        self.hinted: Callable[[str], None] = lambda text: None
        #: Whether the cells show their formulas in place of what they give
        #: (:meth:`show_formulas`).
        self.formulas_shown = False
        # The table's formulas, each with its cells, what it says and the
        # color under it, once they are shown.
        self._formulas: list[tuple[CellBox, str, tuple[int, int, int]]] | None = None
        #: What the next cells selected with the pointer are given, by the
        #: Format Painter; None when it is not in use.
        self.brush: Callable[[], None] | None = None
        self.table: int | None = None
        self._grid: CadTableGrid | None = None
        self._cell: Cell = (0, 0)
        # The other corner of the cells selected, moved by Shift.
        self._other: Cell = (0, 0)
        # Whether whole rows or columns are selected, by their names.
        self._whole: Side | None = None
        # The names the pointer is being dragged over, or None over cells.
        self._dragging: Side | None = None
        # Whether the fill handle is being dragged, and over which cells.
        self._filling = False
        self._filled: CellBox | None = None
        # The grip being dragged, and how wide, or high, it makes them.
        self._sizing: Side | None = None
        self._sized: float | None = None
        # The column Tab set off from: Enter goes back to it.
        self._tab_from: int | None = None
        self.editor: CellEditor | None = None
        self._was = ""
        # Where the text is being written, over its cell or in the formula
        # bar, and the cells the pointer named last in it: where from and to,
        # the two corners, and the text it left.
        self._writer: CellEditor | None = None
        self._named: tuple[int, int, Cell, Cell, str] | None = None
        # Whether the pointer is being dragged over the cells named.
        self._naming = False
        # Where its text goes, and whether a list in it stays centered.
        self._side, self._centers = Qt.AlignmentFlag.AlignLeft, False

    # What is selected

    @property
    def cell(self) -> Cell | None:
        """The selected cell, or the first one selected; None, none is."""
        return self._cell if self.table is not None else None

    @property
    def document(self) -> CadDocument:
        """The drawing they are in."""
        return self._document

    @property
    def writing(self) -> bool:
        """Whether a cell is open for writing."""
        return self.editor is not None

    @property
    def grid(self) -> CadTableGrid | None:
        """The table's rows and columns, while a cell is selected."""
        return self._grid

    @property
    def whole(self) -> Side | None:
        """Whether whole rows or columns are selected, by their names."""
        return self._whole

    @property
    def cells(self) -> CellBox | None:
        """The cells selected: first row and column, last row and column,
        with the whole of every merged one. Rows and columns selected by
        their names are no more than those, whatever is merged over them: a
        title does not take every column with it."""
        grid = self._grid
        if grid is None:
            return None
        top, bottom = sorted((self._cell[0], self._other[0]))
        left, right = sorted((self._cell[1], self._other[1]))
        if self._whole == "rows":
            return top, 0, bottom, len(grid.columns) - 2
        if self._whole == "columns":
            return 0, left, len(grid.rows) - 2, right
        return self._between(grid, self._cell, self._other)

    def _between(self, grid: CadTableGrid, one: Cell, other: Cell) -> CellBox:
        """The cells from one to another, with the whole of every merged one
        they touch."""
        (r0, c0), (r1, c1) = one, other
        top, bottom = min(r0, r1), max(r0, r1)
        left, right = min(c0, c1), max(c0, c1)
        grew = True
        while grew:
            grew = False
            for t, le, b, ri in grid.merged:
                if t > bottom or b < top or le > right or ri < left:
                    continue
                wide = (min(top, t), min(left, le), max(bottom, b), max(right, ri))
                if wide != (top, left, bottom, right):
                    top, left, bottom, right = wide
                    grew = True
        return top, left, bottom, right

    def each(self) -> Iterator[Cell]:
        """The cells selected, a merged range's first for it all; not one
        that goes out of them, over a column selected by its letter."""
        grid, box = self._grid, self.cells
        if grid is None or box is None:
            return
        top, left, bottom, right = box
        ranges = {}
        for t, le, b, ri in grid.merged:
            for row in range(max(t, top), min(b, bottom) + 1):
                for column in range(max(le, left), min(ri, right) + 1):
                    ranges[row, column] = (t, le, b, ri)
        for row in range(top, bottom + 1):
            for column in range(left, right + 1):
                whole = ranges.get((row, column), (row, column, row, column))
                first = whole[:2] == (row, column)
                if first and whole[2] <= bottom and whole[3] <= right:
                    yield row, column

    def copied(self) -> CadCellClip | None:
        """A copy of the cells selected; None when none is."""
        if self.table is None or self.cells is None:
            return None
        return self._document.copy_table_cells(self.table, self.cells)

    def _said(self) -> None:
        """What is selected, or written, changed: it is drawn, and told."""
        self._widget.update()
        self.changed()

    def select_box(self, box: CellBox) -> None:
        """Selects cells of the table there is one selected in, as far as it
        has them."""
        grid = self._grid
        if grid is None:
            return
        self.finish()
        rows, columns = len(grid.rows) - 1, len(grid.columns) - 1
        top, left, bottom, right = box
        self._cell = self.first(min(top, rows - 1), min(left, columns - 1))
        self._other = (min(bottom, rows - 1), min(right, columns - 1))
        self._whole = self._tab_from = None
        self._said()

    def select(self, table: int, row: int, column: int) -> bool:
        """Selects a cell; False if there is none, or its table's are not
        written in."""
        self.finish()
        try:
            grid = self._document.table_grid(table)
        except CadError:
            return False
        if grid.hold is not None or row >= len(grid.rows) - 1 or column >= len(grid.columns) - 1:
            return False
        entered = self.table is None
        self.table, self._grid = table, grid
        self._formulas = None
        self._cell = self._other = self.first(row, column)
        self._whole = self._tab_from = None
        if entered:
            self.entered()
        self._widget.setFocus()
        self._widget.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, True)
        self._said()
        return True

    def leave(self) -> None:
        """The table is left; what is being written is written."""
        self.finish()
        if self.table is None:
            return
        self.table = self._grid = self._formulas = None
        self._whole = self._dragging = self.brush = None
        self._filling, self._filled = False, None
        self._sizing = self._sized = None
        self._widget.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled, False)
        self._said()

    def follow(self) -> None:
        """The drawing changed: the table is where it is now, or left if it
        went, with the text being written dropped with it."""
        if self.table is None:
            return
        try:
            grid = self._document.table_grid(self.table)
        except CadError:
            grid = None
        if grid is None or grid.hold is not None:
            self._close()
            self.leave()
            return
        rows, columns = len(grid.rows) - 1, len(grid.columns) - 1
        if self.writing and (self._cell[0] >= rows or self._cell[1] >= columns):
            self._close()
        self._grid, self._formulas = grid, None
        self._cell = self.first(min(self._cell[0], rows - 1), min(self._cell[1], columns - 1))
        self._other = (min(self._other[0], rows - 1), min(self._other[1], columns - 1))
        self.place()
        self._said()

    def first(self, row: int, column: int) -> Cell:
        """The cell that speaks for the one at ``row`` and ``column``."""
        assert self._grid is not None
        for top, left, bottom, right in self._grid.merged:
            if top <= row <= bottom and left <= column <= right:
                return top, left
        return row, column

    def moved(self) -> None:
        """The view changed: what is over the drawing goes with it."""
        if self._grid is not None and not self._seen_flat(self._grid):
            self.leave()
        self.place()

    # The cells a formula names

    def writes_from(self, writer: CellEditor | None) -> None:
        """Where the text being written is: over its cell, or in the formula
        bar."""
        self._writer = writer
        if writer is not None:
            writer.points = self._takes

    def _takes(self, writer: CellEditor) -> bool:
        """Whether the pointer, now over the drawing, may name a cell in the
        formula being written."""
        self._writer = writer
        return QApplication.focusWidget() is self._widget and self._spot() is not None

    def _spot(self) -> tuple[CellEditor, int, int] | None:
        """Where the formula being written takes the name of a cell: in
        place of what is selected, or of the cells named last."""
        writer = self._writer or self.editor
        if self.editor is None or writer is None or writer.isReadOnly():
            return None
        text, cursor = writer.toPlainText(), writer.textCursor()
        if self._named is not None:
            start, end, _, _, left = self._named
            if text == left and cursor.position() == end:
                return writer, start, end
        start, end = cursor.selectionStart(), cursor.selectionEnd()
        whole = text[:start] + text[end:]
        return (writer, start, end) if takes_cell(whole, start) else None

    def _pointed(self, position: QPointF) -> Cell | None:
        """The cell at ``position`` the formula being written may name."""
        found = self._at(position) if self._spot() is not None else None
        return None if found is None or found[0] != self.table else found[1:]

    def _name(self, one: Cell, other: Cell) -> None:
        """Writes in the formula the cells from one to another."""
        spot, grid = self._spot(), self._grid
        if spot is None or grid is None:
            return
        writer, start, end = spot
        box = self._between(grid, one, other)
        # A merged one is named by the cell that speaks for it.
        name = box_name((*box[:2], *box[:2]) if box in grid.merged else box)
        cursor = writer.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self._named = None
        cursor.insertText(name)
        writer.setTextCursor(cursor)
        self._named = (start, start + len(name), one, other, writer.toPlainText())
        writer.setFocus()

    # Clicks

    def _at(self, position: QPointF) -> tuple[int, int, int] | None:
        """The table and cell under ``position``, seen from above or, in
        another view, of a table on the XY plane."""
        ratio = self._widget.devicePixelRatioF()
        x, y = position.x() * ratio, position.y() * ratio
        point = self._view.plane_point(x, y) if self._view.shows_at(x, y) else None
        found = None if point is None else self._document.table_cell_at(point)
        if found is None:
            return None
        return found if self._seen_flat(self._document.table_grid(found[0])) else None

    def _seen_flat(self, grid: CadTableGrid) -> bool:
        """Whether a table is seen where the XY plane under it is."""
        return self._view.view == "top" or grid.elevation == 0.0

    def click(self, position: QPointF, picked: int | None, reach: float, extend: bool) -> bool:
        """A click at ``position``, over the object ``picked``: whether it
        was for the cells. One on a line of the table, within ``reach``
        pixels, is for the table, and one on another object for it. Outside,
        it leaves the table, and is for nothing else but an object. One on
        the rows' numbers or the columns' letters selects them whole."""
        if self.available() and (self._on_handle(position) or self._grip_at(position)):
            return True
        cell = self._pointed(position) if self.available() else None
        if cell is not None:
            one = cell if self._named is None or not extend else self._named[2]
            self._name(one, cell)
            return True
        name = self._name_at(position) if self.available() else None
        if name is not None:
            self._pick_name(*name, extend)
            self._painted()
            return True
        found = self._at(position) if self.available() else None
        if found is not None and picked not in (None, found[0]):
            found = None
        if found is not None and picked is not None and self._near_line(found, position, reach):
            found = None
        if found is None:
            inside = self.table is not None
            self.leave()
            return inside and picked is None
        table, row, column = found
        if extend and self.table == table:
            self.finish()
            self._other, self._whole = (row, column), None
            self._widget.setFocus()
            self._said()
            self._painted()
            return True
        done = self.select(table, row, column)
        self._painted()
        return done

    def _painted(self) -> None:
        """Cells were selected with the pointer: the Format Painter's, if it
        is in use, take their format."""
        brush, self.brush = self.brush, None
        if brush is not None:
            brush()

    def _pick_name(self, side: Side, index: int, extend: bool) -> None:
        """Selects a whole row or column, or all from the one selected."""
        self.finish()
        here = (index, 0) if side == "rows" else (0, index)
        if not extend:
            self._cell = here
        self._other, self._whole, self._tab_from = here, side, None
        self._widget.setFocus()
        self._said()

    def _steps(self, position: QPointF) -> tuple[float, float, float, float] | None:
        """Where ``position`` is from the table's first corner: along its
        columns and down its rows, as parts of the whole, and in pixels."""
        grid = self._grid
        if grid is None:
            return None
        seen = _Seen(self._view, grid, self._widget.devicePixelRatioF())
        x0, y0 = seen(0.0, 0.0)
        ax, ay = _plus(seen(grid.columns[-1], 0.0), (-x0, -y0))
        dx, dy = _plus(seen(0.0, grid.rows[-1]), (-x0, -y0))
        x, y = position.x() - x0, position.y() - y0
        size = ax * dy - ay * dx
        if abs(size) < 1e-9:
            return None
        along, down = (x * dy - y * dx) / size, (ax * y - ay * x) / size
        return along, down, along * math.hypot(ax, ay), down * math.hypot(dx, dy)

    def _slot(self, side: Side, part: float) -> int:
        """The row or the column at ``part`` of all of them, or the nearest."""
        assert self._grid is not None
        edges = self._grid.rows if side == "rows" else self._grid.columns
        at = bisect_right(edges, part * abs(edges[-1]), key=abs) - 1
        return min(max(at, 0), len(edges) - 2)

    def _name_at(self, position: QPointF) -> tuple[Side, int] | None:
        """The row whose number is at ``position``, or the column whose
        letters are."""
        steps = self._steps(position)
        if steps is None:
            return None
        along, down, right, below = steps
        tall, wide = self._strips()
        if 0 <= along < 1 and -tall <= below < 0:
            return "columns", self._slot("columns", along)
        if 0 <= down < 1 and -wide <= right < 0:
            return "rows", self._slot("rows", down)
        return None

    # Drags

    def press(self, position: QPointF, picked: int | None) -> bool:
        """A drag starts at ``position``, over the object ``picked``: whether
        it is for the cells, which :meth:`drag` then takes."""
        if not self.available():
            return False
        if self._on_handle(position):
            self.finish()
            self._filling, self._filled = True, None
            return True
        grip = self._grip_at(position)
        if grip is not None:
            self.finish()
            self._sizing, self._sized = grip, None
            return True
        cell = self._pointed(position)
        if cell is not None:
            self._naming = True
            self._name(cell, cell)
            return True
        name = self._name_at(position)
        if name is not None:
            self._pick_name(*name, extend=False)
            self._dragging = name[0]
            return True
        found = self._at(position)
        if found is None or picked not in (None, found[0]) or not self.select(*found):
            return False
        self._dragging = None
        return True

    def drag(self, position: QPointF) -> None:
        """The pointer goes over the cells, or the names, to select: past
        the table's edge, to the last ones."""
        steps = self._steps(position)
        if steps is None:
            return
        if self._sizing is not None:
            self._sized = self._pulled(self._sizing, steps)
            self._widget.update()
            return
        here = (self._slot("rows", steps[1]), self._slot("columns", steps[0]))
        if self._naming:
            if self._named is not None and here != self._named[3]:
                self._name(self._named[2], here)
        elif self._filling:
            beside = self._beside(here)
            if beside != self._filled:
                self._filled = beside
                self._widget.update()
        elif here != self._other:
            self._other, self._whole = here, self._dragging
            self._said()

    def release(self) -> None:
        """The drag :meth:`press` began ends: the cells it went over from
        the fill handle are filled, or the Format Painter's painted; the
        columns or the rows of a grip have the size it was taken to."""
        if self._sizing is not None:
            side, whole = self._sizing, self._sized
            self._sizing = self._sized = None
            self._widget.update()
            if whole is not None:
                self.resize(side, whole)
            return
        if self._naming:
            self._naming = False
            return
        if not self._filling:
            self._painted()
            return
        source, target = self.cells, self._filled
        self._filling, self._filled = False, None
        self._widget.update()
        if source is not None and target is not None:
            self.fill(source, target)

    def _on_handle(self, position: QPointF) -> bool:
        """Whether ``position`` is on the fill handle."""
        grid, box = self._grid, self.cells
        if grid is None or box is None or self.writing:
            return False
        at = self._corners(grid, box)[2]
        return math.dist(at, (position.x(), position.y())) <= HANDLE_REACH

    def _grips(self) -> list[tuple[Side, XY]]:
        """The grips of the cells selected: in the middle of their right
        side, for their columns, and of the lower one, for their rows; none
        on a side too short for it and the fill handle."""
        grid, box = self._grid, self.cells
        if grid is None or box is None or self.writing:
            return []
        _, high, end, low = self._corners(grid, box)
        sides: tuple[tuple[Side, XY, XY], ...] = (("columns", high, end), ("rows", end, low))
        return [
            (side, _times(_plus(a, b), 0.5)) for side, a, b in sides if math.dist(a, b) >= GRIP_ROOM
        ]

    def _grip_at(self, position: QPointF) -> Side | None:
        """The grip at ``position``: what it changes."""
        for side, (x, y) in self._grips():
            if max(abs(x - position.x()), abs(y - position.y())) <= GRIP + 1:
                return side
        return None

    def _pulled(self, side: Side, steps: tuple[float, float, float, float]) -> float | None:
        """How wide the columns selected are together with their grip there,
        or how high the rows; never under a pixel."""
        grid, box = self._grid, self.cells
        if grid is None or box is None:
            return None
        edges = grid.columns if side == "columns" else grid.rows
        part, pixels = (steps[0], steps[2]) if side == "columns" else (steps[1], steps[3])
        first = abs(edges[box[1] if side == "columns" else box[0]])
        whole = abs(edges[-1])
        pixel = whole * part / pixels if pixels else 0.0
        return max(part * whole - first, pixel, 1e-9 * whole)

    def _beside(self, here: Cell) -> CellBox | None:
        """The cells between those selected and ``here``, the way it is
        further; None when it is one of them."""
        box = self.cells
        assert box is not None
        top, left, bottom, right = box
        down = max(here[0] - bottom, 0) - max(top - here[0], 0)
        across = max(here[1] - right, 0) - max(left - here[1], 0)
        if abs(down) >= abs(across):
            if not down:
                return None
            rows = (bottom + 1, here[0]) if down > 0 else (here[0], top - 1)
            return rows[0], left, rows[1], right
        columns = (right + 1, here[1]) if across > 0 else (here[1], left - 1)
        return top, columns[0], bottom, columns[1]

    def menu_at(self, position: QPointF) -> bool:
        """A right-click at ``position``: whether it is for the table's
        cells. One out of those selected selects what is there first."""
        if self.table is None or not self.available():
            return False
        name, box = self._name_at(position), self.cells
        assert box is not None
        if name is not None:
            side, index = name
            first, last = (box[0], box[2]) if side == "rows" else (box[1], box[3])
            if self._whole != side or not first <= index <= last:
                self._pick_name(side, index, extend=False)
            return True
        found = self._at(position)
        if found is None or found[0] != self.table:
            return False
        table, row, column = found
        if not (box[0] <= row <= box[2] and box[1] <= column <= box[3]):
            self.select(table, row, column)
        return True

    def double_click(self, position: QPointF, picked: int | None) -> bool:
        """A double click: opens the cell there; whether it did. One on a
        row's number or a column's letters is one more click on it, and one
        on a grip fits its columns or rows to their texts."""
        grip = self._grip_at(position) if self.available() else None
        if grip is not None:
            self.fit(grip)
            return True
        if self.available() and self._name_at(position) is not None:
            return True
        if self.available() and self._pointed(position) is not None:
            return True  # the first of its clicks named it
        found = self._at(position) if self.available() else None
        if found is None or picked not in (None, found[0]):
            return False
        return self.open_at(*found)

    def _near_line(self, found: tuple[int, int, int], position: QPointF, reach: float) -> bool:
        """Whether ``position`` is on an edge of the cell ``found``."""
        table, row, column = found
        grid = self._document.table_grid(table)
        box = next(
            (m for m in grid.merged if m[0] <= row <= m[2] and m[1] <= column <= m[3]),
            (row, column, row, column),
        )
        corners = self._corners(grid, box)
        at = (position.x(), position.y())
        return any(
            _to_segment(at, a, b) <= reach
            for a, b in zip(corners, corners[1:] + corners[:1], strict=True)
        )

    # Keys

    def wants(self, event: QKeyEvent) -> bool:
        """Whether a key is for the selected cell, and not for a shortcut
        nor the command line."""
        if self.table is None:
            return False
        if self.writing:
            # The pointer took the keyboard from the text, which takes it back.
            return self._widget.hasFocus()
        key, held = event.key(), event.modifiers()
        if held & _COMMANDING:
            # AltGr writes a character: Ctrl and Alt together, on Windows.
            both = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
            return held & _COMMANDING == both and _typed(event)
        return (
            key in _ARROWS
            or key in _ENTER
            or key
            in (
                Qt.Key.Key_Escape,
                Qt.Key.Key_Tab,
                Qt.Key.Key_Backtab,
                Qt.Key.Key_F2,
                Qt.Key.Key_Delete,
                Qt.Key.Key_Backspace,
            )
            or _typed(event)
        )

    def key(self, event: QKeyEvent) -> bool:
        """A key while a cell is selected; whether it was for it."""
        if not self.wants(event):
            return False
        writer = self._writer or self.editor
        if self.editor is not None and writer is not None:
            writer.setFocus()
            QApplication.sendEvent(writer, event)
            return True
        key = event.key()
        if key == Qt.Key.Key_Escape and self.brush is not None:
            self.brush = None
            self._said()
        elif key == Qt.Key.Key_Escape:
            self.leave()
        elif key in _ENTER:
            self._go("enter")
        elif key == Qt.Key.Key_Backtab or (
            key == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self._go("backtab")
        elif key == Qt.Key.Key_Tab:
            self._go("tab")
        elif key in _ARROWS:
            step = _ARROWS[Qt.Key(key)]
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._extend(step)
            else:
                self._go(step)
        elif key == Qt.Key.Key_F2:
            self.open()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.clear()
        else:
            self.open(event.text())
        return True

    def _extend(self, step: Cell) -> None:
        """Shift and an arrow: the cells selected end one further."""
        assert self._grid is not None
        rows, columns = len(self._grid.rows) - 1, len(self._grid.columns) - 1
        if self._whole is not None and not step[0 if self._whole == "rows" else 1]:
            return  # across what is whole already
        before, other = self.cells, self._other
        while True:
            row, column = other[0] + step[0], other[1] + step[1]
            if not (0 <= row < rows and 0 <= column < columns):
                break
            other = self._other = (row, column)
            if self.cells != before:
                break  # not only across a merged cell, all of it selected
        self._show(self.first(*self._other))
        self._said()

    def _go(self, how: str | Cell) -> None:
        """To the next cell, as a key says."""
        grid = self._grid
        if grid is None:
            return
        rows, columns = len(grid.rows) - 1, len(grid.columns) - 1
        row, column = self._cell
        top, left, bottom, right = next(
            (m for m in grid.merged if m[:2] == (row, column)), (row, column, row, column)
        )
        tab_from = self._tab_from
        if how == "enter":
            back = column if tab_from is None else tab_from
            to = self.first(bottom + 1, back) if bottom + 1 < rows else (row, column)
            tab_from = None
        elif how == "tab":
            tab_from = column if tab_from is None else tab_from
            to = (top, right + 1) if right + 1 < columns else (top + 1, 0)
            # Over what is merged from a row above, already passed.
            while to[0] < rows and self.first(*to) != to:
                to = (to[0], to[1] + 1) if to[1] + 1 < columns else (to[0] + 1, 0)
            if to[0] >= rows:
                if not self._add_row():
                    return
                to = (rows, 0)
        elif how == "backtab":
            to = (top, left - 1) if left > 0 else (top - 1, columns - 1)
            while to[0] >= 0 and self.first(*to) != to:
                to = (to[0], to[1] - 1) if to[1] > 0 else (to[0] - 1, columns - 1)
            if to[0] < 0:
                to = (row, column)
        else:
            assert not isinstance(how, str)
            tab_from = None
            down, across = how
            next_row = bottom + 1 if down > 0 else top + down
            next_column = right + 1 if across > 0 else left + across
            inside = 0 <= next_row < rows and 0 <= next_column < columns
            to = self.first(next_row, next_column) if inside else (row, column)
        self._cell = self._other = to
        self._tab_from, self._whole = tab_from, None
        self._show(to)
        self._said()

    def _add_row(self) -> bool:
        assert self.table is not None
        return self.write(self.table, [], True)

    def clear(self) -> None:
        """Empties the cells selected, in one undo step; what a cell not
        written in yet holds stays, and is said."""
        if self.table is None or not self.available():
            return
        texts, held = [], None
        for row, column in self.each():
            cell = self._document.table_cell(self.table, row, column)
            if cell.hold is not None:
                held = held or cell.hold
            elif cell.text or cell.block is not None:
                texts.append((row, column, ""))
        if texts:
            self.write(self.table, texts, False)
        if held is not None:
            self.say(cell_hold_message(held))

    # Writing

    def open_at(self, table: int, row: int, column: int) -> bool:
        """Selects a cell and opens it for writing."""
        if not self.select(table, row, column):
            return False
        self._show(self._cell)
        self.open()
        return True

    def locked(self) -> bool:
        """Whether the table is on a locked layer."""
        if self.table is None:
            return False
        layer = self._document.get_entity(self.table).layer
        return any(
            each.name == layer and each.is_locked
            for each in self._document.get_layers(count_objects=False)
        )

    def from_blocks(self) -> bool:
        """Whether the table is made from the drawing's blocks."""
        return self.table is not None and self._document.block_table(self.table) is not None

    def held(self) -> CadTableCell | None:
        """What the selected cell says, and how; None when none is."""
        if self.table is None:
            return None
        try:
            return self._document.table_cell(self.table, *self._cell)
        except CadError:
            return None

    def block_beside(self, row: int, column: int) -> Cell | None:
        """The nearest cell of that row, other than that of ``column``, that
        draws a block; None when none does."""
        grid = self._grid
        if self.table is None or grid is None:
            return None
        own = self.first(row, column)
        for each in sorted(range(len(grid.columns) - 1), key=lambda at: abs(at - column)):
            cell = self.first(row, each)
            if cell != own and self._document.table_cell(self.table, *cell).block is not None:
                return cell
        return None

    def those(self) -> Iterator[CadTableCell]:
        """What each of the cells selected says, and how."""
        if self.table is not None:
            for row, column in self.each():
                yield self._document.table_cell(self.table, row, column)

    def number_above(self) -> str | None:
        """The last number of the nearest cell over the selected one whose
        text has some; None without one."""
        if self.table is None:
            return None
        row, column = self._cell
        for above in range(row - 1, -1, -1):
            cell = self._document.table_cell(self.table, above, column)
            if cell.hold is None and first_mark(cell.text):
                last = CadTextList(cell.text).last_number
                if last is not None:
                    return last
        return None

    def open(self, typed: str | None = None, mate: QWidget | None = None) -> None:
        """Opens the selected cell: as it is, or with ``typed`` in place of
        what it holds. One not written in yet is only shown, and said.
        ``mate``: where it is being written from, which keeps the keyboard."""
        cell = self.held()
        if cell is None or self.table is None or self.writing or not self.available():
            return
        self._other, self._whole = self._cell, None
        if self.locked():
            self.say(tr("This table is on a locked layer."))
            return
        if cell.hold == "tied" and typed is None:
            self.tied(self.table, *self._cell)
            return
        if cell.hold is not None:
            self.say(cell_hold_message(cell.hold))
            if typed is not None:
                return
        editor = CellEditor(self._widget)
        self._was = in_language(cell.text)
        self.editor = editor
        self._dress(editor, cell)
        editor.setPlainText(self._was if typed is None else typed)
        editor.setReadOnly(cell.hold is not None)
        editor.moveCursor(QTextCursor.MoveOperation.End)
        editor.finished.connect(self._finished)
        editor.dropped.connect(self._dropped)
        editor.textChanged.connect(self.place)
        editor.textChanged.connect(self.changed)
        editor.cursorPositionChanged.connect(self.hint)
        self._named = None
        self.writes_from(mate if isinstance(mate, CellEditor) else editor)
        editor.points = self._takes
        self.place()
        editor.show()
        self.place()  # its lines are laid out once it is shown
        editor.raise_()
        if mate is None:
            editor.setFocus()
        self._said()
        self.hint()

    def _dress(self, editor: CellEditor, cell: CadTableCell) -> None:
        """The text's side and color, on the drawing's background."""
        option = editor.document().defaultTextOption()
        self._side = (
            Qt.AlignmentFlag.AlignLeft,
            Qt.AlignmentFlag.AlignHCenter,
            Qt.AlignmentFlag.AlignRight,
        )[(cell.alignment - 1) % 3]
        # One that has a list already stays where it is.
        self._centers = cell.over == "row" or bool(first_mark(cell.text))
        option.setAlignment(self._side)
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        editor.document().setDefaultTextOption(option)
        self._capitals = cell.height
        back = self._view.background
        if cell.fill is not None and cell.fill.kind != "none":
            back = cell.fill.display_rgb(back)
        color = cell.color.display_rgb(back)
        if abs(_light(color) - _light(back)) < 60:
            # What is written can always be read.
            color = (0, 0, 0) if _light(back) > 127 else (255, 255, 255)
        self._colors = (back, color)
        self._emphasis = "".join(
            rule
            for has, rule in (
                (cell.bold, " font-weight: bold;"),
                (cell.italic, " font-style: italic;"),
                (cell.underline, " text-decoration: underline;"),
            )
            if has
        )

    def finish(self) -> bool:
        """Writes the text being written, if it changed; whether there was
        one. The cell stays selected."""
        editor = self.editor
        if editor is None:
            return False
        text = editor.toPlainText()
        if first_mark(text) and says_nothing(text):
            text = ""  # a list begun, and nothing said
        changed = not editor.isReadOnly() and text != self._was
        self._close()
        if changed and self.table is not None:
            self.write(self.table, [(*self._cell, in_english(text))], False)
        return True

    def propose(self, text: str, box: CellBox | None) -> None:
        """Opens the selected cell with the formula ``text`` in place of what
        it holds, and the cells ``box`` it proposes at its end, before its
        last parenthesis, selected: what is typed, or the cells the pointer
        names, go in their place."""
        name = "" if box is None else box_name(box)
        self.open(f"{text}{name})")
        editor = self.editor
        if editor is not None:
            cursor = editor.textCursor()
            cursor.setPosition(len(text))
            cursor.setPosition(len(text) + len(name), QTextCursor.MoveMode.KeepAnchor)
            editor.setTextCursor(cursor)

    def hint(self) -> None:
        """Tells what helps to go on with the text being written, when it is
        a formula, as far as the cursor is in it."""
        writer = self._writer or self.editor
        if self.editor is None or writer is None:
            return
        text = writer.toPlainText()
        if not is_formula(text) or writer.isReadOnly():
            self.hinted("")
            return
        # Its words are read when the first formula is written.
        from arqstudiocad.ui.function_library import hint

        self.hinted(hint(text[: writer.textCursor().position()]))

    def put_function(self, name: str, asks: bool) -> None:
        """Writes function ``name`` where the formula being written has its
        cursor, or begins one with it in the selected cell; ``asks`` is
        whether it is given anything."""
        if self.editor is None:
            self.open("=")
        writer = self._writer or self.editor
        if self.editor is None or writer is None or writer.isReadOnly():
            return
        if not is_formula(writer.toPlainText()):
            writer.setPlainText("=")
        cursor = writer.textCursor()
        written, back = takes_function(
            writer.toPlainText(), cursor.selectionStart(), cursor.selectionEnd(), name, asks
        )
        if written is None:
            cursor.movePosition(QTextCursor.MoveOperation.End)
            written, back = takes_function(
                writer.toPlainText(), cursor.position(), cursor.position(), name, asks
            )
        if written is not None:
            cursor.insertText(written)
            cursor.setPosition(cursor.position() - back)
            writer.setTextCursor(cursor)
        writer.setFocus()

    def _close(self) -> None:
        editor, self.editor = self.editor, None
        self._writer = self._named = None
        self._naming = False
        if editor is not None:
            self.hinted("")
            focused = editor.hasFocus()
            editor.hide()
            editor.deleteLater()
            if focused:
                self._widget.setFocus()
            self._said()

    def _finished(self, how: str | Cell) -> None:
        if self.finish() and how:
            self._go(how)

    def _dropped(self) -> None:
        self._close()

    def done(self, how: str | Cell = "") -> None:
        """Ends the text being written, as a key would: ``"enter"`` goes on
        to the cell below, ``""`` stays."""
        self._finished(how)
        self.focus()

    def drop(self) -> None:
        """Gives up the text being written."""
        self._dropped()
        self.focus()

    def back(self) -> None:
        """Gives the keyboard back to the text being written, or the cells."""
        (self._widget if self.editor is None else self._writer or self.editor).setFocus()

    def focus(self) -> None:
        """Gives the cells the keyboard."""
        self._widget.setFocus()

    def place(self) -> None:
        """Puts the editor over its cell, as the view shows it now, and as
        high as its lines need."""
        editor, box = self.editor, self._box(self._cell)
        if editor is None or box is None:
            return
        scale = self._view.scale / self._widget.devicePixelRatioF()
        size = round(self._capitals * scale * CAPITALS)
        size = min(max(size, SMALLEST), LARGEST)
        back, color = self._colors
        style = (
            f"QPlainTextEdit#table_cell {{ background: rgb{back}; color: rgb{color};"
            f" border: {BORDER}px solid rgb{CHOSEN[:3]}; padding: 0px; font-size: {size}px;"
            f"{self._emphasis} }}"
        )
        # A list's text as far from its mark as the drawing has it.
        editor.setTabStopDistance(2 * size / CAPITALS)
        self._from_the_left(editor)
        if style != editor.styleSheet():
            editor.setStyleSheet(style)
            editor.ensurePolished()
        width = max(round(box.width()) + 1, 5 * size)
        editor.resize(width, max(round(box.height()) + 1, editor.height()))
        height = max(round(box.height()) + 1, editor.height_needed())
        # A cell turned, or smaller than its editor: over its middle.
        x = round(box.left()) if width <= box.width() + 1 else round(box.center().x() - width / 2)
        editor.setGeometry(QRect(x, round(box.top()), width, height))
        # Now that every line fits, none is scrolled off.
        editor.verticalScrollBar().setValue(0)

    # Where the cells are seen

    def _from_the_left(self, editor: CellEditor) -> None:
        """A list begun in a centered cell goes at the left, as the cell will
        have it."""
        listed = bool(first_mark(editor.toPlainText())) and not self._centers
        left, middle = Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignHCenter
        side = left if listed and self._side == middle else self._side
        option = editor.document().defaultTextOption()
        if option.alignment() != side:
            option.setAlignment(side)
            editor.document().setDefaultTextOption(option)

    def _corners(self, grid: CadTableGrid, box: CellBox) -> list[XY]:
        """The corners of the cells of ``box``, in logical pixels: along
        the first row, then back along the last."""
        top, left, bottom, right = box
        x0, x1 = grid.columns[left], grid.columns[right + 1]
        y0, y1 = grid.rows[top], grid.rows[bottom + 1]
        seen = _Seen(self._view, grid, self._widget.devicePixelRatioF())
        return [seen(x0, y0), seen(x1, y0), seen(x1, y1), seen(x0, y1)]

    def _box(self, cell: Cell) -> QRectF | None:
        """The box round a cell, with all it is merged with."""
        grid = self._grid
        if grid is None:
            return None
        whole = next((m for m in grid.merged if m[:2] == cell), (*cell, *cell))
        corners = self._corners(grid, whole)
        xs, ys = [x for x, _ in corners], [y for _, y in corners]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def _show(self, cell: Cell) -> None:
        """Moves the view as little as needed for ``cell`` to be in it, one
        that fits; with its table's strips, one at its edge."""
        box, seen = self._box(cell), QRectF(self._widget.rect())
        if box is None:
            return
        room = seen.adjusted(STRIP * 2, STRIP * 2, -STRIP, -STRIP)

        def shift(low: float, high: float, start: float, end: float) -> float:
            if high - low > end - start:
                return 0.0 if high > start and low < end else (start + end - low - high) / 2
            return max(start - low, 0.0) or min(end - high, 0.0)

        dx = shift(box.left(), box.right(), room.left(), room.right())
        dy = shift(box.top(), box.bottom(), room.top(), room.bottom())
        if dx or dy:
            self.pan(dx, dy)

    def _strips(self) -> tuple[float, float]:
        """How high the columns' letters are and how wide the rows' numbers,
        in pixels."""
        assert self._grid is not None
        metrics = QFontMetricsF(self._widget.font())
        wide = metrics.horizontalAdvance(str(len(self._grid.rows) - 1)) + 8
        return max(STRIP, metrics.height() + 4), max(STRIP, wide)

    def _edge(self, grid: CadTableGrid, box: CellBox) -> tuple[XY, XY]:
        """The line the grip being dragged leaves its columns or rows at."""
        seen = _Seen(self._view, grid, self._widget.devicePixelRatioF())
        whole = self._sized or 0.0
        if self._sizing == "columns":
            x = grid.columns[box[1]] + whole
            return seen(x, 0.0), seen(x, grid.rows[-1])
        y = grid.rows[box[0]] + math.copysign(whole, grid.rows[-1])
        return seen(0.0, y), seen(grid.columns[-1], y)

    def _named_cells(self, grid: CadTableGrid) -> Iterator[CellBox]:
        """The cells the formula being written names, those there are."""
        rows, columns = len(grid.rows) - 1, len(grid.columns) - 1
        text = "" if self.editor is None else self.editor.toPlainText()
        for top, left, bottom, right in named_cells(text):
            if top < rows and left < columns:
                last = (min(bottom, rows - 1), min(right, columns - 1))
                yield self._between(grid, (top, left), last)

    def show_formulas(self, shown: bool) -> None:
        """Shows the formulas of the table selected in its cells, or what
        they give again. The drawing stays as it is."""
        if self.formulas_shown != shown:
            self.formulas_shown = shown
            self._widget.update()

    def _told(self, grid: CadTableGrid) -> list[tuple[CellBox, str, tuple[int, int, int]]]:
        """The table's formulas to be shown, read once for each change."""
        if self._formulas is None and self.table is not None:
            table, back, self._formulas = self.table, self._view.background, []
            for row, column, text in self._document.table_formulas(table):
                fill = self._document.table_cell(table, row, column).fill
                under = back if fill is None or fill.kind == "none" else fill.display_rgb(back)
                whole = next(
                    (m for m in grid.merged if m[:2] == (row, column)), (row, column, row, column)
                )
                self._formulas.append((whole, in_language(text), under))
        return self._formulas or []

    def _draw_formulas(self, out: Overlay, grid: CadTableGrid, frame: QRectF) -> None:
        """Each formula in its cell, over what it gives, in the letters of
        the interface: in a cell too small for them, only its beginning."""
        metrics = QFontMetricsF(self._widget.font())
        tall = metrics.capHeight()
        for whole, text, under in self._told(grid):
            corners = self._corners(grid, whole)
            xs, ys = [x for x, _ in corners], [y for _, y in corners]
            box = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
            if not box.intersects(frame):
                continue
            (cx, cy), inside = box.center().toTuple(), []
            for x, y in corners:
                # Its lines stay in sight.
                away = max(math.dist((x, y), (cx, cy)), 1.0)
                part = max(0.0, 1.0 - 2.0 / away)
                inside.append((cx + (x - cx) * part, cy + (y - cy) * part))
            out.items.append(Polygon(tuple(inside), (*under, 255)))
            sides = math.dist(corners[0], corners[1]), math.dist(corners[1], corners[2])
            level = abs(corners[0][1] - corners[1][1]) < 1.0
            room = (sides[0] if level else min(sides)) - 2 * FORMULA_ROOM
            if box.height() < tall + 2 or room < NARROW:
                continue
            says = metrics.elidedText(text, Qt.TextElideMode.ElideRight, room)
            left = cx - (room if level else metrics.horizontalAdvance(says)) / 2
            ink = (0, 0, 0, 255) if _light(under) > 127 else (255, 255, 255, 255)
            out.labels.append(Label((left, cy + tall / 2), says, ink))

    def draw(self, out: Overlay) -> None:
        """The column letters and the row numbers round the table, those of
        the cells selected lit, and their frame."""
        grid, box = self._grid, self.cells
        if grid is None or box is None:
            return
        seen = _Seen(self._view, grid, self._widget.devicePixelRatioF())
        rows, columns = grid.rows, grid.columns
        metrics = QFontMetricsF(self._widget.font())
        across = _unit(seen(0.0, 0.0), seen(columns[-1], 0.0))
        down = _unit(seen(0.0, 0.0), seen(0.0, rows[-1]))
        frame = QRectF(self._widget.rect())
        look = (
            ((58, 60, 66, 255), (96, 99, 107, 255), (214, 216, 220, 255))
            if _light(self._view.background) < 128
            else ((226, 229, 233, 255), (170, 175, 182, 255), (40, 44, 50, 255))
        )
        if self.formulas_shown:
            self._draw_formulas(out, grid, frame)
        tall, wide = self._strips()
        for edges, at, away, chosen, name in (
            (columns, lambda v: seen(v, 0.0), _times(down, -tall), (box[1], box[3]), column_name),
            (rows, lambda v: seen(0.0, v), _times(across, -wide), (box[0], box[2]), _row_name),
        ):
            _strip(out, edges, at, away, chosen, name, frame, metrics, look)
        corners = self._corners(grid, box)
        for named in self._named_cells(grid):
            line = tuple(self._corners(grid, named))
            out.items.append(Stroke(line, NAMED, 1.5, closed=True))
        out.items.append(Stroke(tuple(corners), CHOSEN, 2.0, closed=True))
        if self._filled is not None:
            filled = tuple(self._corners(grid, self._filled))
            out.items.append(Stroke(filled, CHOSEN, 1.0, closed=True))
        if self._sizing is not None and self._sized is not None:
            out.items.append(Stroke(self._edge(grid, box), GRIP_COLOR, 1.0))
        for _, (x, y) in self._grips():
            near, far = (x - GRIP, y - GRIP), (x + GRIP, y + GRIP)
            out.items.append(Fill(near, far, GRIP_COLOR))
            base = (*self._view.background, 255)
            out.items.append(Stroke(rectangle(near, far), base, 1.0, closed=True))
        if not self.writing:
            (x, y), half = corners[2], HANDLE / 2
            for size, color in ((half + 1, (*self._view.background, 255)), (half, CHOSEN)):
                square = (
                    (x - size, y - size),
                    (x + size, y - size),
                    (x + size, y + size),
                    (x - size, y + size),
                )
                out.items.append(Polygon(square, color))


class _Seen:
    """Where a point of a table is seen, in logical pixels."""

    def __init__(self, view: CadView, grid: CadTableGrid, ratio: float) -> None:
        self._view, self._grid, self._ratio = view, grid, ratio

    def __call__(self, along: float, up: float) -> XY:
        (x, y), (ax, ay), (ux, uy) = self._grid.origin, self._grid.across, self._grid.up
        px, py = self._view.plane_to_screen(x + along * ax + up * ux, y + along * ay + up * uy)
        return px / self._ratio, py / self._ratio


def _row_name(row: int) -> str:
    return str(row + 1)


def _strip(
    out: Overlay,
    edges: Sequence[float],
    at: Callable[[float], XY],
    away: XY,
    chosen: tuple[int, int],
    name: Callable[[int], str],
    frame: QRectF,
    metrics: QFontMetricsF,
    look: tuple[RGBA, RGBA, RGBA],
) -> None:
    """The names of the rows, or of the columns, between ``edges`` along a
    side of the table, as wide as ``away``; only those in ``frame``, and none
    for those too narrow, so a table of very many costs no more."""
    fill, line, text = look
    start, end = at(edges[0]), at(edges[-1])
    part = _inside(start, end, frame.adjusted(-60, -60, 60, 60))
    if part is None or edges[-1] == edges[0]:
        return
    sign = 1.0 if edges[-1] > 0 else -1.0
    span = abs(edges[-1])

    def far(edge: float) -> float:
        return edge * sign

    first = max(0, bisect_right(edges, part[0] * span, key=far) - 1)
    last = min(len(edges) - 1, bisect_left(edges, part[1] * span, key=far))

    def cell(low: int, high: int, color: RGBA) -> None:
        a, b = at(edges[low]), at(edges[high])
        out.items.append(Polygon((a, b, _plus(b, away), _plus(a, away)), color))

    cell(first, last, fill)
    low, high = max(chosen[0], first), min(chosen[1] + 1, last)
    if low < high:
        cell(low, high, CHOSEN)
    seen = math.dist(at(edges[first]), at(edges[last]))
    if seen >= NARROW * (last - first) / 2:
        for edge in edges[first : last + 1]:
            a = at(edge)
            out.items.append(Stroke((a, _plus(a, away)), line, 1.0))
        for index in range(first, last):
            a, b = at(edges[index]), at(edges[index + 1])
            says = name(index)
            width = metrics.horizontalAdvance(says)
            room = abs(b[0] - a[0]) + abs(away[0]), abs(b[1] - a[1]) + abs(away[1])
            if math.dist(a, b) < NARROW or width > room[0] or metrics.capHeight() > room[1]:
                continue
            x = (a[0] + b[0] + away[0]) / 2 - width / 2
            y = (a[1] + b[1] + away[1]) / 2 + metrics.capHeight() / 2
            lit = chosen[0] <= index <= chosen[1]
            out.labels.append(Label((x, y), says, CHOSEN_TEXT if lit else text))


def _typed(event: QKeyEvent) -> bool:
    """Whether a key writes something."""
    return bool(event.text()) and event.text().isprintable()


def _plus(a: XY, b: XY) -> XY:
    return a[0] + b[0], a[1] + b[1]


def _times(a: XY, factor: float) -> XY:
    return a[0] * factor, a[1] * factor


def _unit(a: XY, b: XY) -> XY:
    """From ``a`` to ``b``, one pixel long."""
    long = math.dist(a, b)
    return (0.0, 0.0) if long == 0 else ((b[0] - a[0]) / long, (b[1] - a[1]) / long)


def _light(rgb: tuple[int, int, int]) -> float:
    """How light a color is, 0 to 255."""
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _to_segment(p: XY, a: XY, b: XY) -> float:
    """How far ``p`` is from the segment ``a`` to ``b``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    long = dx * dx + dy * dy
    t = 0.0 if long == 0 else ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / long
    t = min(max(t, 0.0), 1.0)
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _inside(a: XY, b: XY, frame: QRectF) -> tuple[float, float] | None:
    """The part of the segment ``a`` to ``b`` in ``frame``, as two numbers
    from 0 to 1; None if none is."""
    low, high = 0.0, 1.0
    for start, way, least, most in (
        (a[0], b[0] - a[0], frame.left(), frame.right()),
        (a[1], b[1] - a[1], frame.top(), frame.bottom()),
    ):
        if abs(way) < 1e-9:
            if not least <= start <= most:
                return None
            continue
        t0, t1 = sorted(((least - start) / way, (most - start) / way))
        low, high = max(low, t0), min(high, t1)
    return (low, high) if low < high else None


__all__ = [
    "CellBox",
    "CellEditor",
    "TableCells",
    "box_name",
    "cell_hold_message",
    "column_name",
    "hold_message",
]
