"""The Table Editor tab's tools (ADR 0069 D5): what the ribbon and the
right-click menu do to the cells selected in a table, and the formula bar.

They are actions, not commands: the cells are selected already, so nothing is
asked. Each is one undo step. :class:`TableTools` holds them for the window
and acts on the :class:`~arqstudiocad.ui.table_editor.TableCells` it is shown
(:meth:`TableTools.show`), those of the viewport with a cell selected.
"""

import math
from collections.abc import Callable, Mapping
from functools import partial
from typing import Literal

from PySide6.QtCore import QEvent, QObject, Qt, Signal, Slot
from PySide6.QtGui import QAction, QColor, QFocusEvent, QKeyEvent, QKeySequence, QWheelEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadColor, CadDocument, CadNumberFormat
from arqstudiocad.i18n import tr
from arqstudiocad.ui.command_icons import barred_table_icon, table_icon
from arqstudiocad.ui.help_popup import explain
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.table_editor import CellBox, CellEditor, TableCells, box_name
from arqstudiocad.ui.table_format import CURRENCY, PERCENT, ColorPanel, NumberFormatList
from arqstudiocad.ui.theme import Theme

#: One change to a drawing's table.
type TableEdit = Callable[[CadDocument, int], CadChangeSet]
#: Makes a change to a drawing, one undo step: the window's, for a viewport.
#: Why it was not made, or None.
type Editor = Callable[[Callable[[CadDocument], CadChangeSet]], str | None]

#: The borders of a box of cells, as the core names them.
type CellBorders = Literal["all", "outer", "inner", "top", "bottom", "none", "style"]

#: The formula bar's cell name, and what it holds at least, in pixels.
NAME_WIDTH, FIELD_WIDTH = 84, 160
BAR_HEIGHT = 23


def tool_labels() -> dict[str, str]:
    """The tools' names, by key."""
    return {
        "table:insert": tr("Insert"),
        "table:row_above": tr("Row Above"),
        "table:row_below": tr("Row Below"),
        "table:column_left": tr("Column to the Left"),
        "table:column_right": tr("Column to the Right"),
        "table:delete_rows": tr("Delete Rows"),
        "table:delete_columns": tr("Delete Columns"),
        "table:even_columns": tr("Even Column Widths"),
        "table:even_rows": tr("Even Row Heights"),
        "table:fit": tr("Fit to Text"),
        "table:top": tr("Align Top"),
        "table:middle": tr("Align Middle"),
        "table:bottom": tr("Align Bottom"),
        "table:left": tr("Align Left"),
        "table:center": tr("Align Center"),
        "table:right": tr("Align Right"),
        "table:merge_all": tr("Merge All"),
        "table:merge_rows": tr("Merge by Rows"),
        "table:merge_columns": tr("Merge by Columns"),
        "table:unmerge": tr("Unmerge Cells"),
        "table:grow_text": tr("Increase Text Height"),
        "table:shrink_text": tr("Decrease Text Height"),
        "table:text_color": tr("Text Color"),
        "table:fill": tr("Fill Color"),
        "table:borders_all": tr("All Borders"),
        "table:borders_outer": tr("Outside Borders"),
        "table:borders_inner": tr("Inside Borders"),
        "table:borders_top": tr("Top Border"),
        "table:borders_bottom": tr("Bottom Border"),
        "table:borders_none": tr("No Borders"),
        "table:borders_style": tr("Borders of the Table Style"),
        "table:clear_format": tr("Clear Formats"),
        "table:bold": tr("Bold"),
        "table:italic": tr("Italic"),
        "table:underline": tr("Underline"),
        "table:currency": tr("Currency"),
        "table:percent": tr("Percent"),
        "table:thousands": tr("Thousands Separator"),
        "table:more_decimals": tr("Increase Decimals"),
        "table:fewer_decimals": tr("Decrease Decimals"),
        "table:close": tr("Close"),
    }


#: The keys of the tools that have them, while a cell is selected.
TOOL_KEYS = {"table:bold": "Ctrl+B", "table:italic": "Ctrl+I", "table:underline": "Ctrl+U"}
#: The tools whose icon has a bar of the color the cells have.
COLOR_TOOLS = ("table:text_color", "table:fill")
#: How a cell's text is written, as :class:`CadTableCell` names it.
type Emphasis = Literal["bold", "italic", "underline"]
#: What a field of the tab gives the cells.
type SizeOf = Literal["rows", "columns", "text"]


def refusal(reason: str) -> str:
    """Why the core did not change a table, in the user's words."""
    for part, said in {
        "at least one row": tr("The table needs at least one row."),
        "at least one column": tr("The table needs at least one column."),
        "come from the blocks": tr(
            "These cells come from the drawing's blocks: Configure Block Table changes them."
        ),
        "locked cell": tr("A locked cell would lose what it says."),
        "a fixed height": tr("The text style of these cells has a fixed height."),
        "cuts through": tr("The selection cuts through merged cells: select them whole."),
    }.items():
        if part in reason:
            return said
    return tr("Error: {message}", message=reason)


class TableTools(QObject):
    """The tools, each an action (``actions``, by its key), and their menu.
    What they show follows the cells selected: which way the first one's text
    goes, the columns' width and the rows' height (:attr:`refreshed`)."""

    refreshed = Signal()
    #: How the table (its id) is made from the drawing's blocks is asked for.
    configure = Signal(int)

    _ACROSS: tuple[Literal["left", "center", "right"], ...] = ("left", "center", "right")
    _UP: tuple[Literal["top", "middle", "bottom"], ...] = ("top", "middle", "bottom")
    _EMPHASIS: tuple[Emphasis, ...] = ("bold", "italic", "underline")
    _BORDERS: tuple[CellBorders, ...] = (
        "all",
        "outer",
        "inner",
        "top",
        "bottom",
        "none",
        "style",
    )

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._window = parent
        self._cells: TableCells | None = None
        self._edit: Editor = lambda change: None
        self._text_height: float | None = None
        #: How the first cell selected shows numbers.
        self.number: CadNumberFormat | None = None
        self.actions: dict[str, QAction] = {key: QAction(self) for key in tool_labels()}
        for key, action in self.actions.items():
            action.setObjectName(f"action_{key.replace(':', '_')}")
        for name in (*self._ACROSS, *self._UP, *self._EMPHASIS, "thousands"):
            self.actions[f"table:{name}"].setCheckable(True)
        for key, keys in TOOL_KEYS.items():
            action = self.actions[key]
            action.setShortcut(QKeySequence(keys))
            action.setEnabled(False)  # until a cell is selected: its keys too
            parent.addAction(action)
        self._theme: Theme = "dark"
        #: The colors the icons' bars show.
        self._bars: dict[str, CadColor | None] = dict.fromkeys(COLOR_TOOLS)
        runs: dict[str, Callable[[], None]] = {
            "row_above": partial(self._insert, "rows", False),
            "row_below": partial(self._insert, "rows", True),
            "column_left": partial(self._insert, "columns", False),
            "column_right": partial(self._insert, "columns", True),
            "delete_rows": partial(self._delete, "rows"),
            "delete_columns": partial(self._delete, "columns"),
            "even_columns": partial(self._even, False),
            "even_rows": partial(self._even, True),
            "fit": self._fit,
            "merge_all": partial(self._merge, "all"),
            "merge_rows": partial(self._merge, "rows"),
            "merge_columns": partial(self._merge, "columns"),
            "unmerge": self._unmerge,
            "grow_text": partial(self._grow, True),
            "shrink_text": partial(self._grow, False),
            "clear_format": self._clear_format,
            "currency": partial(self.set_number, CURRENCY),
            "percent": partial(self.set_number, PERCENT),
            "thousands": self._thousands,
            "more_decimals": partial(self._decimals, 1),
            "fewer_decimals": partial(self._decimals, -1),
            "close": self._close,
        }
        for which in self._BORDERS:
            runs[f"borders_{which}"] = partial(self._borders, which)
        for how in self._EMPHASIS:
            runs[how] = partial(self._emphasize, how)
        for across in self._ACROSS:
            runs[across] = partial(self._align, across, None)
        for up in self._UP:
            runs[up] = partial(self._align, None, up)
        for name, run in runs.items():
            # Its "checked" is dropped: what is pressed follows the cells.
            self.actions[f"table:{name}"].triggered.connect(lambda _=False, run=run: run())
        self.retranslate()

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        for key, action in self.actions.items():
            if key in COLOR_TOOLS:
                self._bar(key)
            else:
                action.setIcon(table_icon(key, theme))

    def _bar(self, tool: str) -> None:
        """The icon of a tool that gives a color, over that of the cells."""
        color = self._bars[tool]
        seen = color is not None and color.kind != "none"
        shown = QColor(*color.display_rgb()) if color is not None and seen else None
        self.actions[tool].setIcon(barred_table_icon(tool, self._theme, shown))

    def retranslate(self) -> None:
        for key, label in tool_labels().items():
            self.actions[key].setText(label)

    # What they act on

    @property
    def cells(self) -> TableCells | None:
        """The viewport's cells they act on; None while none is selected."""
        return self._cells

    def show(self, cells: TableCells | None, edit: Editor | None = None) -> None:
        """Acts on ``cells``, changed by ``edit``, and shows how they are;
        None once the table is left."""
        self._cells = cells if cells is not None and cells.table is not None else None
        if edit is not None:
            self._edit = edit
        held = self._cells.held() if self._cells is not None else None
        up, across = (None, None) if held is None else divmod(held.alignment - 1, 3)
        for sides, at in ((self._UP, up), (self._ACROSS, across)):
            for index, side in enumerate(sides):
                self.actions[f"table:{side}"].setChecked(index == at)
        for key in TOOL_KEYS:
            self.actions[key].setEnabled(self._cells is not None)
        for how in self._EMPHASIS:
            self.actions[f"table:{how}"].setChecked(held is not None and getattr(held, how))
        self.number = None if held is None else held.number
        commas = self.number is not None and self.number.thousands
        self.actions["table:thousands"].setChecked(commas)
        self._text_height = None if held is None else held.height
        if held is not None:
            for tool, color in zip(COLOR_TOOLS, (held.color, held.fill), strict=True):
                if color != self._bars[tool]:
                    self._bars[tool] = color
                    self._bar(tool)
        self.refreshed.emit()

    def size(self, side: SizeOf) -> float | None:
        """How high the selected rows are, or how wide the columns, None when
        they are not alike, or none is; or the first cell's text height."""
        if side == "text":
            return self._text_height
        cells = self._cells
        grid, box = (None, None) if cells is None else (cells.grid, cells.cells)
        if grid is None or box is None:
            return None
        edges = grid.rows if side == "rows" else grid.columns
        first, last = (box[0], box[2]) if side == "rows" else (box[1], box[3])
        sizes = [abs(edges[at + 1] - edges[at]) for at in range(first, last + 1)]
        alike = all(math.isclose(size, sizes[0], rel_tol=1e-9) for size in sizes)
        return sizes[0] if alike else None

    def _change(self, edit: TableEdit) -> bool:
        """Makes ``edit`` to the table, what is being written written first;
        whether it was made. Why not is said."""
        cells = self._cells
        if cells is None or not cells.available():
            self.show(cells)
            return False
        cells.finish()
        table = cells.table
        if table is None:
            return False
        if cells.locked():
            cells.say(tr("This table is on a locked layer."))
            self.show(cells)
            return False
        reason = self._edit(lambda document: edit(document, table))
        if reason is not None:
            cells.say(refusal(reason))
        # An action that shows how the cells are was toggled by its click.
        self.show(cells)
        return reason is None

    def _box(self) -> CellBox | None:
        return None if self._cells is None else self._cells.cells

    def _insert(self, side: Literal["rows", "columns"], after: bool) -> None:
        """As many rows or columns as are selected, beside them; one, when
        those of the other way are selected whole."""
        box = self._box()
        if box is None or self._cells is None:
            return
        first, last = (box[0], box[2]) if side == "rows" else (box[1], box[3])
        count = 1 if self._cells.whole not in (None, side) else last - first + 1
        at = last if after else first
        if side == "rows":
            self._change(lambda d, table: d.insert_table_rows(table, at, count, after))
        else:
            self._change(lambda d, table: d.insert_table_columns(table, at, count, after))

    def _delete(self, side: Literal["rows", "columns"]) -> None:
        box = self._box()
        if box is None or self._cells is None:
            return
        cells = self._cells
        top, left, bottom, right = box
        if side == "rows":
            done = self._change(lambda d, table: d.delete_table_rows(table, top, bottom))
        else:
            done = self._change(lambda d, table: d.delete_table_columns(table, left, right))
        if done:
            cells.select_box((top, left, top, left))

    def _even(self, rows: bool) -> None:
        box = self._box()
        if box is not None:
            self._change(lambda d, table: d.even_table(table, box, rows))

    def _fit(self) -> None:
        box = self._box()
        if box is not None:
            self._change(lambda d, table: d.fit_table(table, box))

    def _merge(self, how: Literal["all", "rows", "columns"]) -> None:
        box = self._box()
        if box is None or self._cells is None:
            return
        top, left, bottom, right = box
        several = {
            "all": (top, left) != (bottom, right),
            "rows": left != right,
            "columns": top != bottom,
        }[how]
        if not several:
            self._cells.say(tr("Select the cells to merge."))
            return
        if self._change(lambda d, table: d.merge_table_cells(table, box, how)):
            self._cells.say(tr("Cells merged: only the first text of each group is kept."))

    def _merged(self) -> bool:
        """Whether a cell selected is merged with others."""
        box, grid = self._box(), None if self._cells is None else self._cells.grid
        if box is None or grid is None:
            return False
        top, left, bottom, right = box
        return any(
            t <= bottom and b >= top and le <= right and ri >= left for t, le, b, ri in grid.merged
        )

    def _unmerge(self) -> None:
        box = self._box()
        if box is None or self._cells is None:
            return
        if not self._merged():
            self._cells.say(tr("There are no merged cells in the selection."))
            return
        self._change(lambda d, table: d.unmerge_table_cells(table, box))

    def _align(
        self,
        across: Literal["left", "center", "right"] | None,
        up: Literal["top", "middle", "bottom"] | None,
    ) -> None:
        box = self._box()
        if box is not None:
            self._change(lambda d, table: d.align_table_cells(table, box, across, up))

    # How the cells look

    def _format(self, edit: Callable[[CadDocument, int, CellBox], CadChangeSet]) -> None:
        box = self._box()
        if box is not None:
            self._change(lambda d, table: edit(d, table, box))

    def _grow(self, up: bool) -> None:
        self._format(lambda d, table, box: d.grow_table_text(table, box, up))

    def set_text_color(self, color: CadColor | None) -> None:
        """Gives the cells' texts a color; None, their table style's."""
        self._format(lambda d, table, box: d.set_table_text_color(table, box, color))

    def set_fill(self, color: CadColor | None) -> None:
        """Fills the cells; None, as their table style does."""
        self._format(lambda d, table, box: d.set_table_fill(table, box, color))

    def color(self, tool: str) -> CadColor | None:
        """The color the first cell has, by the tool that gives it."""
        return self._bars[tool]

    def _borders(self, which: CellBorders) -> None:
        self._format(lambda d, table, box: d.set_table_borders(table, box, which))

    def _clear_format(self) -> None:
        self._format(lambda d, table, box: d.clear_table_format(table, box))

    def _emphasize(self, how: Emphasis) -> None:
        """Bold, italic or underline, on all of the cells or off, as the
        first one that says something is not. It is kept in the texts: an
        empty cell has none."""
        cells = self._cells
        if cells is None:
            return
        if cells.available():
            cells.finish()
        held = cells.held()
        if held is None:
            return
        said = next((cell for cell in cells.those() if cell.text), None)
        if said is None:
            cells.say(tr("Write the cell first: an empty one has no bold, italic or underline."))
            self.show(cells)
            return
        change = {how: not getattr(said, how)}
        self._format(lambda d, table, box: d.set_table_emphasis(table, box, **change))

    def set_number(self, number: CadNumberFormat | None) -> None:
        """Shows the cells' numbers so; None, as they were typed."""
        self._format(lambda d, table, box: d.set_table_number_format(table, box, number))

    def _thousands(self) -> None:
        commas = self.number is None or not self.number.thousands
        self._format(lambda d, table, box: d.set_table_thousands(table, box, commas))

    def _decimals(self, more: int) -> None:
        self._format(lambda d, table, box: d.change_table_decimals(table, box, more))

    def set_size(self, side: SizeOf, size: float) -> None:
        """Gives the selected rows a height, or the columns a width, or the
        cells' texts a height."""
        if side == "text":
            self._format(lambda d, table, box: d.set_table_text_height(table, box, size))
            return
        box = self._box()
        if box is None:
            return
        first, last = (box[0], box[2]) if side == "rows" else (box[1], box[3])
        sizes = [(at, size) for at in range(first, last + 1)]
        if side == "rows":
            self._change(lambda d, table: d.set_table_sizes(table, rows=sizes))
        else:
            self._change(lambda d, table: d.set_table_sizes(table, columns=sizes))

    def _close(self) -> None:
        if self._cells is not None:
            self._cells.leave()

    # The right-click menu

    def menu(self) -> QMenu:
        """What a right-click on the cells offers."""
        menu = QMenu(self._window)
        menu.setObjectName("table_menu")

        def add(key: str, text: str) -> None:
            own = self.actions[f"table:{key}"]
            item = menu.addAction(own.icon(), text)
            item.setObjectName(key)
            item.triggered.connect(lambda: own.trigger())

        add("row_above", tr("Insert Row Above"))
        add("row_below", tr("Insert Row Below"))
        add("column_left", tr("Insert Column to the Left"))
        add("column_right", tr("Insert Column to the Right"))
        menu.addSeparator()
        add("delete_rows", tr("Delete Rows"))
        add("delete_columns", tr("Delete Columns"))
        box = self._box()
        if self._merged():
            menu.addSeparator()
            add("unmerge", tr("Unmerge Cells"))
        elif box is not None and box[:2] != box[2:]:
            menu.addSeparator()
            add("merge_all", tr("Merge Cells"))
        menu.addSeparator()
        # After a tab, Qt aligns the text right, as a shortcut's.
        clear = menu.addAction(f"{tr('Clear Contents')}\t{tr('Del')}")
        clear.setObjectName("clear")
        if self._cells is not None:
            clear.triggered.connect(self._cells.clear)
            table = self._cells.table
            if table is not None and self._cells.from_blocks():
                menu.addSeparator()
                setup = menu.addAction(tr("Configure Block Table…"))
                setup.setObjectName("configure")
                setup.triggered.connect(lambda: self.configure.emit(table))
        return menu


class SizeField(QWidget):
    """The ribbon's field with the selected columns' width, the rows'
    height or that of the cells' texts, in drawing units: Enter gives them
    the one typed, Esc gives it up. Empty when they are not alike."""

    def __init__(
        self,
        tools: TableTools,
        side: SizeOf,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tools, self._side = tools, side
        self.setObjectName(f"table_{side}_size")
        self.label = QLabel()
        self.field = _NumberField()
        self.field.setMinimumWidth(40)
        self.label.setBuddy(self.field)
        self.setFocusProxy(self.field)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 0, 0, 0)
        row.setSpacing(4)
        row.addWidget(self.label)
        row.addWidget(self.field, 1)
        self.field.editingFinished.connect(self._typed)
        self.field.returnPressed.connect(self._back)
        self.field.given_up.connect(self._given_up)
        tools.refreshed.connect(self.refresh)
        self.retranslate()

    def retranslate(self) -> None:
        label, name = {
            "columns": (tr("Width"), tr("Column width")),
            "rows": (tr("Height"), tr("Row height")),
            "text": (tr("Ht."), tr("Text height")),
        }[self._side]
        self.label.setText(label)
        # As wide for the rows and the columns, one field under the other.
        pair = (label,) if self._side == "text" else (tr("Width"), tr("Height"))
        measure = self.label.fontMetrics()
        self.label.setFixedWidth(max(map(measure.horizontalAdvance, pair)) + 2)
        self.setAccessibleName(name)
        self.field.setAccessibleName(name)
        self.refresh()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.retranslate()

    def refresh(self) -> None:
        if self.field.hasFocus() and self.field.isModified():
            return  # being typed
        size = self._tools.size(self._side)
        self.field.setText("" if size is None else format_number(size))
        self.setEnabled(self._tools.cells is not None)

    def _typed(self) -> None:
        if not self.field.isModified():
            return
        self.field.setModified(False)
        text = self.field.text().strip()
        size, cells = parse_number(text), self._tools.cells
        if size is not None and math.isfinite(size) and size > 0:
            self._tools.set_size(self._side, size)
        elif text and cells is not None:
            cells.say(tr("{text} is not a size: a number above 0.", text=text))
        self.refresh()

    def _given_up(self) -> None:
        self.field.setModified(False)
        self.refresh()
        self._back()

    def _back(self) -> None:
        """The keyboard goes back to the cells."""
        cells = self._tools.cells
        if cells is not None:
            cells.focus()


class _NumberField(QLineEdit):
    given_up = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Escape:
            self.given_up.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def table_controls(tools: TableTools) -> Mapping[str, Callable[[], QWidget]]:
    """The tab's fields, by the name the ribbon gives them."""
    return {
        "control:column_width": lambda: SizeField(tools, "columns"),
        "control:row_height": lambda: SizeField(tools, "rows"),
        "control:table_text_height": lambda: SizeField(tools, "text"),
        "control:table_number_format": lambda: _number_list(tools),
    }


def _number_list(tools: TableTools) -> QWidget:
    """The list of number formats, following the cells."""
    box = NumberFormatList()
    box.setObjectName("table_number_format")

    def chosen(number: CadNumberFormat | None) -> None:
        tools.set_number(number)
        box.show_format(tools.number)
        if tools.cells is not None:
            tools.cells.focus()

    box.chosen.connect(chosen)
    follower = _Follower(box, lambda: box.show_format(tools.number))
    tools.refreshed.connect(follower.changed)
    return box


class _Follower(QObject):
    """Hears the tools while the widget it is for lives."""

    def __init__(self, owner: QWidget, shown: Callable[[], None]) -> None:
        super().__init__(owner)
        self._shown = shown

    @Slot()
    def changed(self) -> None:
        self._shown()


def table_panels(tools: TableTools) -> Mapping[str, Callable[[QWidget], QMenu]]:
    """The tab's panels of colors, by the name the ribbon gives them."""
    return {
        "panel:table_text_color": lambda parent: ColorPanel(
            parent, False, tools.set_text_color, lambda: tools.color("table:text_color")
        ),
        "panel:table_fill": lambda parent: ColorPanel(
            parent, True, tools.set_fill, lambda: tools.color("table:fill")
        ),
    }


class _BarField(CellEditor):
    """The formula bar's text: one line high, its keys the cell's."""

    entered = Signal()

    def _at_edge(self, key: int) -> bool:
        return False  # the arrows stay in the text

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt API)
        super().focusInEvent(event)
        self.entered.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt API)
        event.accept()  # one line, that of the cursor

    def _for_the_view(self, event: object) -> bool:
        return False


class FormulaBar(QFrame):
    """The selected cell's name and what it holds, to be written there too
    (ADR 0069 D5): what is written shows in the cell meanwhile. It shares the
    row of the drawings' tabs, under the ribbon: a row of its own would move
    the drawing down under the click that selects the cell."""

    def __init__(self, tools: TableTools, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("formula_bar")
        self._tools = tools
        self.name = QLabel()
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name.setFixedWidth(NAME_WIDTH)
        self.drop_button, self.accept_button = QToolButton(), QToolButton()
        for button, mark, key in (
            (self.drop_button, "✕", "table:drop_text"),
            (self.accept_button, "✓", "table:accept_text"),
        ):
            button.setText(mark)
            button.setAutoRaise(True)
            button.setFixedSize(BAR_HEIGHT, BAR_HEIGHT)
            # The text keeps the keyboard until they are heard.
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            explain(button, key)
        self.field = _BarField(self)
        self.field.setObjectName("formula_bar_text")
        self.field.document().setDocumentMargin(1)
        self.field.setLineWrapMode(CellEditor.LineWrapMode.NoWrap)
        self.field.setMinimumWidth(FIELD_WIDTH)
        # The colors of the theme's fields, on the strip of the tabs.
        self.setStyleSheet(
            "#formula_bar { border: none; }"
            "#formula_bar QLabel, #formula_bar_text { border: 1px solid palette(mid);"
            " background: palette(base); color: palette(text); }"
        )
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 0, 4, 0)
        row.setSpacing(2)
        row.addWidget(self.name)
        row.addWidget(self.drop_button)
        row.addWidget(self.accept_button)
        row.addWidget(self.field, 1)
        self._showing = False
        self.field.entered.connect(self._entered)
        self.field.textChanged.connect(self._typed)
        self.field.finished.connect(self._finished)
        self.field.dropped.connect(self._dropped)
        self.drop_button.clicked.connect(self._dropped)
        self.accept_button.clicked.connect(lambda: self._finished(""))
        tools.refreshed.connect(self.refresh)
        self._fit()
        self.retranslate()

    def _fit(self) -> None:
        """One line high, whatever the interface's font."""
        height = max(BAR_HEIGHT, self.fontMetrics().height() + 6)
        self.name.setFixedHeight(height)
        self.field.setFixedHeight(height)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "field"):
            self._fit()

    def retranslate(self) -> None:
        self.name.setAccessibleName(tr("Selected cell"))
        self.field.setAccessibleName(tr("Contents of the cell"))
        self.drop_button.setAccessibleName(tr("Discard Text"))
        self.accept_button.setAccessibleName(tr("Accept Text"))

    def refresh(self) -> None:
        """The cell selected, and its text, or that being written in it."""
        cells = self._tools.cells
        box = None if cells is None else cells.cells
        held = None if cells is None else cells.held()
        if cells is None or box is None or held is None:
            return
        self.name.setText(box_name(box))
        editor = cells.editor
        for button in (self.drop_button, self.accept_button):
            button.setEnabled(editor is not None)
        text = held.text if editor is None else editor.toPlainText()
        self.field.setReadOnly(held.hold is not None)
        if editor is not None:
            editor.mate = self.field
        if self.field.toPlainText() != text:
            self._showing = True
            self.field.setPlainText(text)
            self._showing = False

    def _entered(self) -> None:
        """The keyboard comes to the bar: the cell opens under it."""
        cells = self._tools.cells
        if cells is not None and not self.field.isReadOnly():
            cells.open(mate=self.field)
            self.field.mate = cells.editor
            if cells.editor is None and not cells.writing:
                cells.focus()  # it cannot be written in, and that is said

    def _typed(self) -> None:
        cells = self._tools.cells
        if self._showing or cells is None or cells.editor is None:
            return
        text = self.field.toPlainText()
        if cells.editor.toPlainText() != text:
            cells.editor.setPlainText(text)

    def _finished(self, how: object) -> None:
        cells = self._tools.cells
        if cells is None or not cells.writing:
            return
        assert isinstance(how, str)
        if how or not self.field.hasFocus():
            cells.done(how)
        else:
            cells.finish()

    def _dropped(self) -> None:
        cells = self._tools.cells
        if cells is not None:
            cells.drop()
