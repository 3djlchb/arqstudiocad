"""The Table Editor tab's tools (ADR 0069 D5): what the ribbon and the
right-click menu do to the cells selected in a table, and the formula bar.

They are actions, not commands: the cells are selected already, so nothing is
asked. Each is one undo step. :class:`TableTools` holds them for the window
and acts on the :class:`~arqstudiocad.ui.table_editor.TableCells` it is shown
(:meth:`TableTools.show`), those of the viewport with a cell selected.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from itertools import islice
from typing import Literal
from uuid import uuid4

from PySide6.QtCore import QEvent, QMimeData, QObject, QSettings, Qt, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QColor,
    QFocusEvent,
    QKeyEvent,
    QKeySequence,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from arqstudiocad.block_tables import datum_words
from arqstudiocad.core import (
    CadCellClip,
    CadChangeSet,
    CadColor,
    CadDocument,
    CadNumberFormat,
    CadTableCell,
    CadTextList,
)
from arqstudiocad.i18n import tr
from arqstudiocad.table_designs import (
    FIRST,
    Design,
    Kept,
    TableLook,
    design_name,
    next_name,
    read_kept,
    write_kept,
)
from arqstudiocad.ui.cell_formulas import function_names, in_language, is_formula, is_total
from arqstudiocad.ui.cell_lists import (
    BULLETS,
    NUMBERS,
    ListChange,
    filled,
    first_mark,
    is_numbered,
)
from arqstudiocad.ui.command_icons import barred_table_icon, list_mark_icon, table_icon
from arqstudiocad.ui.help_popup import explain
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.recent_files_panel import ElidedLabel
from arqstudiocad.ui.table_design import DESIGNS_SETTING, DesignPanel, DesignParts
from arqstudiocad.ui.table_editor import (
    CellBox,
    CellEditor,
    Side,
    TableCells,
    box_name,
    cell_hold_message,
)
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
        "table:paste": tr("Paste"),
        "table:cut": tr("Cut"),
        "table:copy": tr("Copy"),
        "table:format_painter": tr("Format Painter"),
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
        "table:wrap": tr("Wrap Text"),
        "table:stack": tr("Vertical"),
        "table:flat": tr("Horizontal"),
        "table:turn_up": tr("Rotate Text Up"),
        "table:turn_down": tr("Rotate Text Down"),
        "table:across_row": tr("Horizontal, cells of a row"),
        "table:across_column": tr("Vertical, cells of a column"),
        "table:shrink": tr("Shrink to Fit"),
        "table:fit_rows": tr("Fit Row Height"),
        "table:justify": tr("Justify"),
        "table:bullets": tr("Bullets"),
        "table:bullets_off": tr("No Bullets"),
        "table:numbering": tr("Numbering"),
        "table:numbers_off": tr("No Numbers"),
        "table:number_from_one": tr("Start at 1"),
        "table:number_go_on": tr("Go On from the Cell Above"),
        "table:indent_less": tr("Decrease Indent"),
        "table:indent_more": tr("Increase Indent"),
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
        "table:subtotals": tr("Subtotals"),
        "table:total_row": tr("Total Row"),
        "table:sort_up": tr("Sort Smallest to Largest"),
        "table:sort_down": tr("Sort Largest to Smallest"),
        "table:fill_down": tr("Fill Down"),
        "table:autosum": tr("AutoSum"),
        "table:sum": tr("Sum"),
        "table:average": tr("Average"),
        "table:count": tr("Count Numbers"),
        "table:max": tr("Maximum"),
        "table:min": tr("Minimum"),
        "table:number_rows": tr("Number Rows (1, 2, 3…)"),
        "table:more_functions": tr("More Functions…"),
        "table:function": tr("Insert Function"),
        "table:recent": tr("Recent"),
        "table:show_formulas": tr("Show Formulas"),
        "table:financial": tr("Financial"),
        "table:logical": tr("Logical"),
        "table:text": tr("Text"),
        "table:date": tr("Date and Time"),
        "table:lookup": tr("Lookup and Reference"),
        "table:math": tr("Math and Trigonometry"),
        "table:statistical": tr("Statistical"),
        "table:engineering": tr("Engineering"),
        "table:information": tr("Information"),
        "table:block_in_cell": tr("Block in Cell"),
        "table:block_data": tr("Data from the Block"),
        **{f"table:data_{word.lower()}": said for word, said in datum_words().items()},
        "table:data_quantity": tr("Quantity"),
        "table:configure": tr("Configure Block Table"),
        "table:blocks": tr("Blocks"),
        "table:designs": tr("Designs"),
        "table:design_color": tr("Design Color"),
        "table:save_design": tr("Save Design"),
        "table:remove_design": tr("Remove Design"),
        "table:group_order": tr("Group Order"),
        "table:close": tr("Close"),
    }


def mark_labels() -> dict[str, str]:
    """The names of the tools that mark a list, by key."""
    bullets = {
        "table:bullet_dot": tr("Dot"),
        "table:bullet_circle": tr("Circle"),
        "table:bullet_square": tr("Square"),
        "table:bullet_dash": tr("Dash"),
        "table:bullet_check": tr("Check Mark"),
    }

    def counted(mark: str) -> str:
        second = CadTextList.next_mark(mark) or ""
        return f"{mark} {second} {CadTextList.next_mark(second)}"

    return bullets | {f"table:{name}": counted(mark) for name, mark in NUMBERS.items()}


#: The keys of the tools that have them, while a cell is selected.
TOOL_KEYS = {
    "table:paste": "Ctrl+V",
    "table:cut": "Ctrl+X",
    "table:copy": "Ctrl+C",
    "table:bold": "Ctrl+B",
    "table:italic": "Ctrl+I",
    "table:underline": "Ctrl+U",
    "table:fill_down": "Ctrl+D",
    "table:autosum": "Alt+=",
    "table:function": "Shift+F3",
    "table:indent_less": "Alt+Shift+Left",
    "table:indent_more": "Alt+Shift+Right",
}
#: The groups of functions, each a tool that opens the library at it.
FUNCTION_GROUPS = (
    "financial",
    "logical",
    "text",
    "date",
    "lookup",
    "math",
    "statistical",
    "engineering",
    "information",
    "blocks",
)
#: Where the functions used last are kept, by their English names.
RECENT_FUNCTIONS_SETTING = "recent_functions"
#: Tells the application's own cells in the clipboard, by the copy they are:
#: other programs, and another window of the application, take their text.
CELLS_TYPE = "application/x-table-cells"
#: The tools whose icon has a bar of the color the cells have.
COLOR_TOOLS = ("table:text_color", "table:fill")
#: The one with a bar of the color of the table's design.
DESIGN_COLOR = "table:design_color"
#: How a cell's text is written, as :class:`CadTableCell` names it.
type Emphasis = Literal["bold", "italic", "underline"]
#: What the tools that press give the core, pressed or not.
_WRAP: Mapping[bool, Literal["wrap", "line"]] = {True: "wrap", False: "line"}
_SHRINK: Mapping[bool, Literal["shrink", "wrap"]] = {True: "shrink", False: "wrap"}
_ROW: Mapping[bool, Literal["row"] | None] = {True: "row", False: None}
_COLUMN: Mapping[bool, Literal["column"] | None] = {True: "column", False: None}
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
        "wider than the table": tr(
            "The copied cells are wider than the table from here: insert columns first."
        ),
        "fit the merged ones": tr(
            "The copied cells do not fit the merged ones: unmerge those first."
        ),
        "merged down cannot be sorted": tr(
            "Rows with cells merged down cannot be sorted: unmerge them first."
        ),
        "no numbers to add up": tr("There are no numbers here to add up."),
        "no data rows to number": tr("Select cells of the data rows."),
        "to number says something": tr(
            "That column already says something: choose an empty one, or insert a new one."
        ),
        "numbers its rows itself": tr(
            "The Serial field of Configure Block Table numbers the rows of this table."
        ),
        "no column was chosen": tr("Choose at least one column to add up."),
        "too many groups": tr("There are too many groups to add them all up."),
        "merged down cannot be grouped": tr(
            "Rows with cells merged down cannot have subtotals: unmerge them first."
        ),
        "rows with subtotals": tr("Remove the subtotals to sort these rows."),
        "name too many cells": tr("The formulas of this table name too many cells."),
        "rows with fields": tr("Rows with a field cannot be sorted."),
        "format of a cell is locked": tr("The format of one of the cells is locked."),
        "have a size": tr("Rows and columns need a size greater than 0."),
        "it is locked": tr("One of the cells is locked."),
        "it holds a field": tr("One of the cells holds a field."),
        "has formatting codes": tr("One of the cells has formatting codes of its own."),
        "only texts take a list": tr(
            "Lists are for texts: select cells with text, or an empty one to start writing."
        ),
        "no bullets nor numbers": tr("There are no bullets or numbers here."),
        "no numbers in the cells above": tr("There are no numbers in the cells above."),
        "no numbers in the cells": tr("There are no numbers here."),
        "has no indent": tr("A text centered across cells has no indent: align it left first."),
        "the indent is the largest": tr("The indent is the largest one."),
        "at the side of its cell": tr("The text is already at the side of the cell."),
        "titles and merged cells are not centered": tr(
            "Titles and merged cells are not centered across others."
        ),
        "a table has at most": tr("A table cannot have so many cells."),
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
    #: To write a table to a file.
    export = Signal(int)
    #: The block of a cell is asked for: the table, the row and the column.
    choose_block = Signal(int, int, int)
    #: The order of the tab's groups is asked for.
    order_groups = Signal()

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

    #: How a cell's text is set, the tools that say so.
    _FLOWS = ("wrap", "justify", "stack", "flat", "turn_up", "turn_down", "shrink")
    _OVER: tuple[Literal["row", "column"], ...] = ("row", "column")

    def __init__(self, parent: QWidget, settings: QSettings | None = None) -> None:
        """``settings``: where the functions used last are kept."""
        super().__init__(parent)
        self._window, self._settings = parent, settings
        self._cells: TableCells | None = None
        self._edit: Editor = lambda change: None
        self._text_height: float | None = None
        #: The cells copied last, and what tells them in the clipboard.
        self._copied: tuple[str, CadCellClip] | None = None
        #: How the first cell selected shows numbers.
        self.number: CadNumberFormat | None = None
        #: The tools of how its text is set that it has.
        self._pressed: frozenset[str] = frozenset()
        #: The marks the Bullets and Numbering buttons put: the last chosen.
        self._bullet, self._number = BULLETS["bullet_dot"], NUMBERS["number_figures"]
        #: The mark of the first item of the first cell's text.
        self._mark = ""
        self.actions: dict[str, QAction] = {
            key: QAction(self) for key in (*tool_labels(), *mark_labels())
        }
        for key, action in self.actions.items():
            action.setObjectName(f"action_{key.replace(':', '_')}")
        for name in (
            *self._ACROSS,
            *self._UP,
            *self._EMPHASIS,
            *self._FLOWS,
            *(f"across_{over}" for over in self._OVER),
            "thousands",
            "total_row",
            "show_formulas",
            "block_in_cell",
            "format_painter",
            "bullets",
            "numbering",
            *BULLETS,
            *NUMBERS,
        ):
            self.actions[f"table:{name}"].setCheckable(True)
        for key, keys in TOOL_KEYS.items():
            action = self.actions[key]
            action.setShortcut(QKeySequence(keys))
            action.setEnabled(False)  # until a cell is selected: its keys too
            parent.addAction(action)
        self._theme: Theme = "dark"
        #: The colors the icons' bars show.
        self._bars: dict[str, CadColor | None] = dict.fromkeys((*COLOR_TOOLS, DESIGN_COLOR))
        #: The design of the table; None while no cell is selected.
        self.look: TableLook | None = None
        #: Whether the table has a row of totals at its end.
        self.has_total = False
        #: Whether the table shows a design that is only pointed at.
        self._trying = False
        runs: dict[str, Callable[[], None]] = {
            "paste": self._paste,
            "cut": self._cut,
            "copy": self._copy,
            "format_painter": self._format_painter,
            "subtotals": self._subtotals,
            "total_row": self._total_row,
            "sort_up": partial(self._sort, False),
            "sort_down": partial(self._sort, True),
            "fill_down": self._fill_down,
            "autosum": partial(self._total, "sum"),
            "sum": partial(self._total, "sum"),
            "average": partial(self._total, "average"),
            "count": partial(self._total, "count"),
            "max": partial(self._total, "max"),
            "min": partial(self._total, "min"),
            "number_rows": self._number_rows,
            "more_functions": self._function,
            "function": self._function,
            "recent": partial(self._function, "recent"),
            "show_formulas": self._show_formulas,
            **{name: partial(self._function, name) for name in FUNCTION_GROUPS},
            "row_above": partial(self._insert, "rows", False),
            "row_below": partial(self._insert, "rows", True),
            "column_left": partial(self._insert, "columns", False),
            "column_right": partial(self._insert, "columns", True),
            "delete_rows": partial(self._delete, "rows"),
            "delete_columns": partial(self._delete, "columns"),
            "even_columns": partial(self._even, False),
            "even_rows": partial(self._even, True),
            "fit": self._fit,
            "wrap": partial(self._press, "wrap"),
            "shrink": partial(self._press, "shrink"),
            "justify": partial(self._press, "justify"),
            "across_row": partial(self._press, "across_row"),
            "across_column": partial(self._press, "across_column"),
            "stack": self._stack,
            "flat": partial(self._turn, 0),
            "turn_up": partial(self._turn, 1),
            "turn_down": partial(self._turn, 3),
            "fit_rows": partial(self._fit_side, "rows"),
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
            "block_in_cell": self._block_in_cell,
            **{f"data_{word.lower()}": partial(self._datum, word) for word in datum_words()},
            "data_quantity": partial(self._datum, None),
            "configure": self._configure,
            "save_design": self._save_design,
            "remove_design": partial(self.set_design, None),
            "group_order": self._order_groups,
            "close": self._close,
            "bullets": partial(self._flip, False),
            "numbering": partial(self._flip, True),
            "bullets_off": self._no_list,
            "numbers_off": self._no_list,
            "number_from_one": self._from_one,
            "number_go_on": self._go_on,
            "indent_less": partial(self._indent, False),
            "indent_more": partial(self._indent, True),
        }
        for name, mark in (BULLETS | NUMBERS).items():
            runs[name] = partial(self._choose, mark)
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
        marks = {f"table:{name}": mark for name, mark in (BULLETS | NUMBERS).items()}
        for key, action in self.actions.items():
            if key in marks:
                action.setIcon(list_mark_icon(marks[key], theme))
            elif key in self._bars:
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
        for key, label in (tool_labels() | mark_labels()).items():
            self.actions[key].setText(label)
        self._show_lists(None if self._cells is None else self._cells.held())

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
        if self._cells is not None:
            self._cells.fill = self._fill
            self._cells.resize, self._cells.fit = self._resize, self._fit_side
            self._cells.show_formulas(self.actions["table:show_formulas"].isChecked())
        held = self._cells.held() if self._cells is not None else None
        up, across = (None, None) if held is None else divmod(held.alignment - 1, 3)
        # The one that says where the text goes: these replace the sides.
        if held is not None and (held.justified or held.over == "row"):
            across = None
        if held is not None and held.over == "column":
            up = None
        self._show_flow(held)
        self._show_lists(held)
        for sides, at in ((self._UP, up), (self._ACROSS, across)):
            for index, side in enumerate(sides):
                self.actions[f"table:{side}"].setChecked(index == at)
        for key in TOOL_KEYS:
            self.actions[key].setEnabled(self._cells is not None)
        for how in self._EMPHASIS:
            self.actions[f"table:{how}"].setChecked(held is not None and getattr(held, how))
        brushing = self._cells is not None and self._cells.brush is not None
        self.actions["table:format_painter"].setChecked(brushing)
        self.number = None if held is None else held.number
        commas = self.number is not None and self.number.thousands
        self.actions["table:thousands"].setChecked(commas)
        self.has_total = self._has_total()
        self.actions["table:total_row"].setChecked(self.has_total)
        self._show_design()
        drawn = held is not None and held.block is not None
        self.actions["table:block_in_cell"].setChecked(drawn)
        live = self._cells is not None and self._cells.from_blocks()
        self.actions["table:configure"].setEnabled(live)
        self._text_height = None if held is None else held.height
        if held is not None:
            for tool, color in zip(COLOR_TOOLS, (held.color, held.fill), strict=True):
                if color != self._bars[tool]:
                    self._bars[tool] = color
                    self._bar(tool)
        self.refreshed.emit()

    def _show_design(self) -> None:
        """Reads the design of the table, for its group of the tab."""
        cells = self._cells
        gone = cells is None or cells.table is None or cells.held() is None
        if cells is None or cells.table is None or gone:
            self.look = None
        else:
            self.look = cells.document.table_look(cells.table)
        design = None if self.look is None else self.look["design"]
        for name in ("save_design", "remove_design"):
            self.actions[f"table:{name}"].setEnabled(design is not None)
        color = None if design is None else CadColor.from_rgb(*design[1])
        if color != self._bars[DESIGN_COLOR]:
            self._bars[DESIGN_COLOR] = color
            self._bar(DESIGN_COLOR)

    def _show_flow(self, held: CadTableCell | None) -> None:
        """Presses the tools that say how the first cell's text is set."""
        pressed: set[str] = set()
        if held is not None:
            pressed = {
                name
                for name, on in {
                    "wrap": held.fitting == "wrap",
                    "shrink": held.fitting == "shrink",
                    "justify": held.justified,
                    "stack": held.stacked,
                    "flat": not held.stacked and held.quarters == 0,
                    "turn_up": held.quarters == 1,
                    "turn_down": held.quarters == 3,
                    "across_row": held.over == "row",
                    "across_column": held.over == "column",
                }.items()
                if on
            }
        for name in (*self._FLOWS, *(f"across_{over}" for over in self._OVER)):
            self.actions[f"table:{name}"].setChecked(name in pressed)
        self._pressed = frozenset(pressed)
        top, left, bottom, right = self._box() or (0, 0, 0, 0)
        for over, several in (("row", left != right), ("column", top != bottom)):
            # It takes several; one that has it can leave it alone.
            can = held is not None and (several or held.over == over)
            self.actions[f"table:across_{over}"].setEnabled(can)

    def _show_lists(self, held: CadTableCell | None) -> None:
        """Presses the tools of the list the first cell has, or the one being
        written in it."""
        cells = self._cells
        editor = None if cells is None else cells.editor
        text = "" if held is None else held.text if editor is None else editor.toPlainText()
        self._mark = mark = first_mark(text)
        numbered = is_numbered(mark)
        self.actions["table:bullets"].setChecked(bool(mark) and not numbered)
        self.actions["table:numbering"].setChecked(numbered)
        # A number by the way it counts, whichever it is.
        for name, each in (BULLETS | NUMBERS).items():
            same = bool(mark) and (_counts_as(mark, each) if numbered else mark == each)
            self.actions[f"table:{name}"].setChecked(same)
        box = self._box()
        several = box is not None and box[:2] != box[2:]
        self.actions["table:number_from_one"].setText(
            tr("Start at 1 in Each Cell") if several else tr("Start at 1")
        )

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

    def sums(self, document: CadDocument) -> str:
        """What the cells selected add up to, for the status bar; nothing
        for one alone, or none that says something."""
        cells = self._cells
        if cells is None or cells.table is None or cells.cells is None:
            return ""
        if len([*islice(cells.each(), 2)]) < 2:
            return ""
        sums = document.table_sums(cells.table, cells.cells)
        if not sums.count:
            return ""
        count = tr("Count: {count}", count=sums.count)
        if not sums.numbers:
            return count
        return "   ".join(
            (
                tr("Sum: {sum}", sum=sums.sum),
                tr("Average: {average}", average=sums.average),
                count,
            )
        )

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

    def _fit_side(self, side: Side) -> None:
        """Makes the selected columns as wide as their texts, or the rows as
        high."""
        self.format(
            lambda d, table, box: d.fit_table(
                table, box, columns=side == "columns", rows=side == "rows"
            )
        )

    def _resize(self, side: Side, whole: float) -> None:
        """Makes the selected columns so wide all together, or the rows so
        high, in the proportion they have."""
        cells = self._cells
        grid, box = (None, None) if cells is None else (cells.grid, cells.cells)
        if grid is None or box is None:
            return
        edges = grid.rows if side == "rows" else grid.columns
        first, last = (box[0], box[2]) if side == "rows" else (box[1], box[3])
        factor = whole / abs(edges[last + 1] - edges[first])
        sizes = [(at, factor * abs(edges[at + 1] - edges[at])) for at in range(first, last + 1)]
        if side == "rows":
            self._change(lambda d, table: d.set_table_sizes(table, rows=sizes))
        else:
            self._change(lambda d, table: d.set_table_sizes(table, columns=sizes))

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

    # How their texts are set

    def _press(self, name: str) -> None:
        """Sets the cells' texts as tool ``name`` says, or as without it
        when the first one has it already."""
        on = name not in self._pressed
        match name:
            case "wrap":
                self.format(lambda d, table, box: d.fit_table_text(table, box, _WRAP[on]))
            case "shrink":
                self.format(lambda d, table, box: d.fit_table_text(table, box, _SHRINK[on]))
            case "justify":
                self.format(lambda d, table, box: d.justify_table_text(table, box, on))
            case "across_row":
                self.format(lambda d, table, box: d.center_table_text(table, box, _ROW[on]))
            case "across_column":
                self.format(lambda d, table, box: d.center_table_text(table, box, _COLUMN[on]))

    def _stack(self) -> None:
        self.format(lambda d, table, box: d.stack_table_text(table, box))

    def _turn(self, quarters: int) -> None:
        self.format(lambda d, table, box: d.turn_table_text(table, box, quarters))

    # Their lists

    def _writer(self) -> CellEditor | None:
        """Where the text of a cell is being written: over it, or in the
        formula bar."""
        editor = None if self._cells is None else self._cells.editor
        if editor is None or editor.isReadOnly():
            return None
        at = self._window.focusWidget()
        return at if isinstance(at, CellEditor) else editor

    def _written(self, change: ListChange) -> bool:
        """Changes the paragraphs being written; whether any are."""
        writer = self._writer()
        if writer is None:
            return False
        writer.lists.change(change)
        self.show(self._cells)
        writer.setFocus()
        return True

    def _begins(self, mark: str) -> bool:
        """Opens the cell selected, alone and empty, with a list begun;
        whether it was."""
        cells, box = self._cells, self._box()
        held = None if cells is None else cells.held()
        if cells is None or box is None or held is None:
            return False
        if held.text or held.hold is not None or len([*islice(cells.each(), 2)]) > 1:
            return False
        cells.open(f"{mark}\t")
        return True

    def _listed(self, edit: Callable[[CadDocument, int, CellBox], CadChangeSet]) -> None:
        """Makes lists of the texts of the cells, and says when some stay as
        they were: numbers, and what is centered over others."""
        box, cells = self._box(), self._cells
        if box is None or cells is None:
            return
        if self._change(lambda d, table: edit(d, table, box)) and any(
            cell.text and not first_mark(cell.text) for cell in cells.those()
        ):
            cells.say(tr("Numbers and texts centered across the selection stay as they were."))

    def _choose(self, mark: str) -> None:
        """Marks the paragraphs so, and the next ones the button does."""
        if is_numbered(mark):
            self._number = mark
        else:
            self._bullet = mark
        self._put_list(mark)

    def _put_list(self, mark: str) -> None:
        if not self._written(lambda texts, at: texts.marked(at, mark)) and not self._begins(mark):
            self._listed(lambda d, table, box: d.list_table_text(table, box, mark))

    def _flip(self, numbered: bool) -> None:
        """Bullets, or numbers, on the paragraphs; off when all have them."""

        def has(texts: CadTextList, at: Sequence[int]) -> bool:
            marks = [texts.items[each][1] for each in at]
            return all(mark and is_numbered(mark) == numbered for mark in marks)

        mark = self._number if numbered else self._bullet
        if self._written(lambda texts, at: texts.marked(at, None if has(texts, at) else mark)):
            return
        cells = self._cells
        if cells is None:
            return
        lists = [
            CadTextList(cell.text)
            for cell in cells.those()
            if cell.text
            and cell.over != "row"
            and not is_formula(cell.text)
            and parse_number(cell.text) is None
        ]
        if lists and all(has(texts, filled(texts)) for texts in lists):
            self._no_list()
        else:
            self._put_list(mark)

    def _no_list(self) -> None:
        if not self._written(lambda texts, at: texts.marked(at, None)):
            self.format(lambda d, table, box: d.list_table_text(table, box, None))

    def _from_one(self) -> None:
        if not self._written(lambda texts, at: texts.numbered(1)):
            self.format(lambda d, table, box: d.number_table_text(table, box))

    def _go_on(self) -> None:
        """The numbers of the cells after those of the cell above that has
        some, or new ones like them."""
        cells, box = self._cells, self._box()
        if cells is None or box is None:
            return
        last = cells.number_above()
        if last is None:
            cells.say(tr("There are no numbers in the cells above."))
            self.show(cells)
            return
        mark = CadTextList.next_mark(last) or last
        start = CadTextList(f"{mark}\t").start

        def after(texts: CadTextList, at: Sequence[int]) -> CadTextList:
            numbered = texts if texts.start is not None else texts.marked(filled(texts), mark)
            return numbered.numbered(start)

        if not self._written(after) and not self._begins(mark):
            self._listed(lambda d, table, box: d.number_table_text(table, box, go_on=True))

    def _indent(self, deeper: bool) -> None:
        """The cells' texts farther from the side, or nearer; those being
        written, a level deeper, or back."""
        if not self._written(lambda texts, at: texts.moved(at, deeper)):
            self.format(lambda d, table, box: d.indent_table_text(table, box, deeper))

    # How the cells look

    def format(self, edit: Callable[[CadDocument, int, CellBox], CadChangeSet]) -> None:
        """Changes the cells selected: ``edit`` is given the drawing, the
        table and them."""
        box = self._box()
        if box is not None:
            self._change(lambda d, table: edit(d, table, box))

    def _grow(self, up: bool) -> None:
        self.format(lambda d, table, box: d.grow_table_text(table, box, up))

    def set_text_color(self, color: CadColor | None) -> None:
        """Gives the cells' texts a color; None, their table style's."""
        self.format(lambda d, table, box: d.set_table_text_color(table, box, color))

    def set_fill(self, color: CadColor | None) -> None:
        """Fills the cells; None, as their table style does."""
        self.format(lambda d, table, box: d.set_table_fill(table, box, color))

    def drawing(self) -> CadDocument | None:
        """The drawing of the cells selected."""
        return None if self._cells is None else self._cells.document

    def color(self, tool: str) -> CadColor | None:
        """The color the first cell has, by the tool that gives it."""
        return self._bars[tool]

    def _borders(self, which: CellBorders) -> None:
        self.format(lambda d, table, box: d.set_table_borders(table, box, which))

    def _clear_format(self) -> None:
        self.format(lambda d, table, box: d.clear_table_format(table, box))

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
        self.format(lambda d, table, box: d.set_table_emphasis(table, box, **change))

    def set_number(self, number: CadNumberFormat | None) -> None:
        """Shows the cells' numbers so; None, as they were typed."""
        self.format(lambda d, table, box: d.set_table_number_format(table, box, number))

    def _thousands(self) -> None:
        commas = self.number is None or not self.number.thousands
        self.format(lambda d, table, box: d.set_table_thousands(table, box, commas))

    def _decimals(self, more: int) -> None:
        self.format(lambda d, table, box: d.change_table_decimals(table, box, more))

    # The clipboard

    def _text_field(self) -> CellEditor | None:
        """The text being written, when it has the keyboard: what is copied
        and pasted is then part of it."""
        at = QApplication.focusWidget()
        writing = self._cells is not None and self._cells.writing
        return at if writing and isinstance(at, CellEditor) else None

    def _copy(self) -> None:
        field = self._text_field()
        if field is not None:
            field.copy()
        else:
            self._take()

    def _take(self) -> bool:
        """Puts the cells selected in the clipboard; whether there are."""
        cells = self._cells
        if cells is None:
            return False
        cells.finish()
        clip = cells.copied()
        if clip is None:
            return False
        name = uuid4().hex
        self._copied = (name, clip)
        data = QMimeData()
        data.setText(clip.text)
        data.setData(CELLS_TYPE, name.encode())
        QApplication.clipboard().setMimeData(data)
        return True

    def _cut(self) -> None:
        """Copies the cells and empties them; none, when one keeps what it
        says."""
        field = self._text_field()
        if field is not None:
            field.cut()
            return
        cells = self._cells
        if cells is None or not cells.available():
            return
        cells.finish()
        if cells.locked():
            cells.say(tr("This table is on a locked layer."))
            return
        held = next((cell.hold for cell in cells.those() if cell.hold is not None), None)
        if held is not None:
            cells.say(cell_hold_message(held))
        elif self._take():
            if self._copied is not None:
                # Moved, its formulas name the cells they did.
                self._copied = (self._copied[0], self._copied[1].cut())
            cells.clear()

    def _paste(self) -> None:
        field = self._text_field()
        if field is not None:
            field.paste()
            return
        cells = self._cells
        if cells is None:
            return
        cells.finish()
        # An empty clipboard may have none.
        box, data = cells.cells, QApplication.clipboard().mimeData() or QMimeData()
        if box is None:
            return
        name = bytes(data.data(CELLS_TYPE).data()).decode(errors="replace")
        if self._copied is not None and self._copied[0] == name:
            clip: CadCellClip | None = self._copied[1]
        else:
            clip = CadCellClip.from_text(data.text())
        if clip is None:
            cells.say(tr("There are no cells and no text to paste."))
            return
        given, onto = clip, box
        if self._change(lambda d, table: d.paste_table_cells(table, onto, given)):
            taken = clip.over(box)
            if taken != box:
                cells.select_box(taken)

    def _format_painter(self) -> None:
        """Takes the first cell's format for the next ones selected with the
        pointer; once more gives it up."""
        cells = self._cells
        if cells is None:
            return
        cells.finish()
        clip = cells.copied() if cells.brush is None else None
        cells.brush = None if clip is None else partial(self._paint, clip)
        if clip is not None:
            cells.say(
                tr(
                    "Format Painter: click a cell, or drag over several, to give them "
                    "this format. Esc cancels."
                )
            )
        self.show(cells)

    def _paint(self, clip: CadCellClip) -> None:
        self.format(lambda d, table, box: d.paint_table_cells(table, box, clip))

    # The rows

    def _fill(self, source: CellBox, target: CellBox) -> None:
        """Copies cells over others beside them, all selected then."""
        cells = self._cells
        if cells is not None and self._change(
            lambda d, table: d.fill_table_cells(table, source, target)
        ):
            both = tuple(zip(source, target, strict=True))
            cells.select_box((min(both[0]), min(both[1]), max(both[2]), max(both[3])))

    def _fill_down(self) -> None:
        cells = self._cells
        if cells is None or cells.cells is None:
            return
        _top, left, bottom, right = cells.cells
        # Under a title that goes out of a column selected by its letter.
        first = min((row for row, _column in cells.each()), default=bottom)
        if first >= bottom:
            cells.say(tr("Select the cell and those below it."))
            return
        source, target = (first, left, first, right), (first + 1, left, bottom, right)
        self._change(lambda d, table: d.fill_table_cells(table, source, target))

    def _total(self, function: Literal["sum", "average", "count", "max", "min"]) -> None:
        """AutoSum (ADR 0069 D7): with a cell alone, opens it with the numbers
        over it, or at its left, proposed; with several, writes the totals.
        One that has such a formula already is given the function."""
        cells = self._cells
        if cells is None or not cells.available():
            return
        cells.finish()
        table, box, held = cells.table, cells.cells, cells.held()
        if table is None or box is None or held is None:
            return
        several = len([*islice(cells.each(), 2)]) > 1
        if several or (is_total(held.text) and held.hold is None):
            self.format(lambda d, table, box: d.total_table_cells(table, box, function))
            return
        proposed = cells.document.table_numbers_beside(table, *box[:2])
        name = function_names()[function.upper()]
        cells.propose(f"={name}(", proposed)

    def _number_rows(self) -> None:
        """Numbers the rows selected one after another, or those from the cell
        down to the last."""
        self.format(
            lambda d, table, box: d.number_table_rows(table, box, tr("Serial")),
        )

    @property
    def recent(self) -> list[str]:
        """The functions used last, by their English names, the last one
        first."""
        from arqstudiocad.ui.function_library import FIRST_USED

        saved = None if self._settings is None else self._settings.value(RECENT_FUNCTIONS_SETTING)
        names = [name for name in str(saved or "").split(",") if name in function_names()]
        return names or [*FIRST_USED]

    def remember(self, names: Sequence[str]) -> None:
        """Keeps the functions just used."""
        if names and self._settings is not None:
            from arqstudiocad.ui.function_library import used

            self._settings.setValue(RECENT_FUNCTIONS_SETTING, ",".join(used(names, self.recent)))

    def _function(self, group: str = "all") -> None:
        """The library of functions, at one of its groups: the one chosen
        goes in the formula being written, or begins one."""
        cells = self._cells
        if cells is None or cells.table is None or not cells.available():
            return
        # Its modules are read when it is first opened, not at start-up.
        from arqstudiocad.ui import function_dialog
        from arqstudiocad.ui.function_library import by_name

        name = function_dialog.ask_function(cells.document, self.recent, group, self._window)
        if name is None:
            cells.back()
            return
        self.remember([name])
        cells.put_function(function_names()[name], bool(by_name()[name].values))

    def _show_formulas(self) -> None:
        if self._cells is not None:
            self._cells.show_formulas(self.actions["table:show_formulas"].isChecked())

    def _has_total(self) -> bool:
        cells = self._cells
        # None is held once the table is erased.
        if cells is None or cells.table is None or cells.held() is None:
            return False
        return cells.document.table_totals(cells.table)[1] is not None

    def _total_row(self) -> None:
        """The table's last row, its totals: put in, or taken out."""
        cells = self._cells
        if cells is None or cells.table is None:
            return
        label = None
        if not self._has_total():
            groups = cells.document.table_totals(cells.table)[0]
            label = tr("Grand Total") if groups else tr("Total")
        self._change(lambda d, table: d.set_table_total(table, label))

    # Its design

    def kept_designs(self) -> list[Kept]:
        """The user's designs, for every drawing."""
        kept = None if self._settings is None else self._settings.value(DESIGNS_SETTING)
        return read_kept(kept)

    def _keep(self, kept: Sequence[Kept]) -> None:
        if self._settings is not None:
            self._settings.setValue(DESIGNS_SETTING, write_kept(kept))

    def forget_design(self, kept: Kept) -> None:
        """Takes a design out of the user's."""
        self._keep([each for each in self.kept_designs() if each != kept])

    def _save_design(self) -> None:
        """Keeps the table's design among the user's."""
        cells, look = self._cells, self.look
        if cells is None or look is None or look["design"] is None:
            return
        kept = self.kept_designs()
        same = next((each for each in kept if each.design == look["design"]), None)
        if same is not None:
            cells.say(tr("This design is already among yours: {name}.", name=same.name))
            return
        name = next_name(kept)
        self._keep([*kept, Kept(name, look["design"])])
        cells.say(tr("Design kept as {name}.", name=name))

    def set_design(self, design: Design | None, name: str = "") -> None:
        """Gives the table a design, called ``name``; None, the table style it
        had before."""
        self.stop_trying()
        self._change(lambda d, table: d.set_table_design(table, design, name))

    def set_design_color(self, color: CadColor | None) -> None:
        """Gives the table's design another color; a table with none takes the
        first one."""
        if color is None:
            return
        now = None if self.look is None else self.look["design"]
        design = ((now or FIRST)[0], color.display_rgb())
        self.set_design(design, design_name(design))

    def show_part(self, part: str, on: bool) -> None:
        """Shows a part of the table's design, or not."""
        if part == "total":
            self._total_row()
            return
        look = self.look
        if look is None or look["options"] is None:
            return
        options = look["options"].copy()
        match part:
            case "header" | "bands" | "columns" | "first" | "last":
                options[part] = on
        self._change(lambda d, table: d.set_table_look(table, options))

    def try_design(self, design: Design | None, name: str) -> None:
        """Shows a design on the table, until another one or
        :meth:`stop_trying`; nothing is changed."""
        cells = self._cells
        if cells is None or not cells.available() or cells.locked():
            return
        cells.finish()
        table = cells.table
        if table is None:
            return
        self.stop_trying()

        def trial(document: CadDocument) -> CadChangeSet:
            document.begin_group("TABLEDIT")
            self._trying = True
            return document.set_table_design(table, design, name)

        self._edit(trial)

    def stop_trying(self) -> None:
        """The table is again as it was."""
        if self._trying:
            self._trying = False
            self._edit(lambda document: document.cancel_group())

    def _subtotals(self) -> None:
        """Asks for the table's subtotals; those of one made from the blocks
        are of its configuration."""
        cells, box = self._cells, self._box()
        if cells is None or box is None or not cells.available():
            return
        cells.finish()
        table = cells.table
        if table is None:
            return
        if cells.from_blocks():
            self.configure.emit(table)
            return
        # Its module is read when it is first opened, not at start-up.
        from arqstudiocad.ui import subtotals_dialog

        choice = subtotals_dialog.ask_subtotals(cells.document, table, box[1], self._window)
        if choice == "remove":
            self._change(lambda d, table: d.remove_table_subtotals(table))
        elif choice is not None:
            # Each group's name takes the place of the braces.
            label = tr("Total {name}")
            total = tr("Grand Total") if choice.total else None
            self._change(
                lambda d, table: d.set_table_subtotals(
                    table,
                    choice.by,
                    choice.function,
                    choice.columns,
                    label,
                    sort=choice.sort,
                    total=total,
                )
            )
        cells.focus()

    # The drawing's blocks in it (ADR 0069 D10)

    def _block_in_cell(self) -> None:
        """Asks for the block the first cell draws."""
        cells = self._cells
        if cells is None or not cells.available():
            return
        table, box, held = cells.table, cells.cells, cells.held()
        if table is None or box is None or held is None:
            return
        if cells.locked():
            cells.say(tr("This table is on a locked layer."))
        elif held.hold not in (None, "tied"):
            cells.say(cell_hold_message(held.hold))
        else:
            self.choose_block.emit(table, *box[:2])
        # Its click pressed the button.
        self.show(cells)

    def _datum(self, word: str | None) -> None:
        """Writes in the first column selected, for each row, that datum of
        the block nearest in its row; without ``word``, how many the drawing
        has."""
        cells = self._cells
        if cells is None:
            return
        table, box = cells.table, cells.cells
        if table is None or box is None:
            return
        top, column, bottom, _ = box
        texts, tied = [], False
        for row in range(top, bottom + 1):
            if cells.first(row, column) != (row, column):
                continue  # what is merged is its first cell's
            if cells.document.tied_cell(table, row, column) is not None:
                tied = True
                continue
            block = cells.block_beside(row, column)
            if block is not None:
                name = box_name((*block, *block))
                asked = f"BLOCK.COUNT({name})" if word is None else f'BLOCK.DATA({name},"{word}")'
                texts.append((row, column, f"={asked}"))
        if texts:
            self._change(lambda d, table: d.set_table_cells(table, texts))
        elif tied:
            cells.say(cell_hold_message("tied"))
        else:
            cells.say(tr("Put a block in this row first, with Block in Cell."))

    def _configure(self) -> None:
        cells = self._cells
        if cells is not None and cells.table is not None:
            self.configure.emit(cells.table)

    def _sort(self, descending: bool) -> None:
        self.format(lambda d, table, box: d.sort_table_rows(table, box, descending))

    def set_size(self, side: SizeOf, size: float) -> None:
        """Gives the selected rows a height, or the columns a width, or the
        cells' texts a height."""
        if side == "text":
            self.format(lambda d, table, box: d.set_table_text_height(table, box, size))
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

    def _order_groups(self) -> None:
        if self._cells is not None:
            self._cells.finish()
            self.order_groups.emit()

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
            # After a tab, Qt aligns the text right, as a shortcut's.
            keys = own.shortcut().toString()
            item = menu.addAction(own.icon(), f"{text}\t{keys}" if keys else text)
            item.setObjectName(key)
            item.triggered.connect(lambda: own.trigger())

        for key in ("cut", "copy", "paste"):
            add(key, self.actions[f"table:{key}"].text())
        menu.addSeparator()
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
        for key in ("sort_up", "sort_down"):
            add(key, self.actions[f"table:{key}"].text())
        menu.addSeparator()
        clear = menu.addAction(f"{tr('Clear Contents')}\t{tr('Del')}")
        clear.setObjectName("clear")
        if self._cells is not None:
            clear.triggered.connect(self._cells.clear)
        if self._cells is not None and (table := self._cells.table) is not None:
            menu.addSeparator()
            export = menu.addAction(tr("Export Table…"))
            export.setObjectName("export")
            export.triggered.connect(lambda: self.export.emit(table))
        menu.addSeparator()
        add("block_in_cell", tr("Block in the Cell…"))
        if self._cells is not None and table is not None and self._cells.from_blocks():
            add("configure", tr("Configure Block Table…"))
        return menu


def _counts_as(mark: str, first: str) -> bool:
    """Whether ``mark`` is a number of the list that begins with ``first``."""
    start = CadTextList(f"{mark}\t").start
    texts = CadTextList(f"{first}\t").numbered(start)
    return bool(texts.items[0][1] == mark)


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
        "control:table_design": lambda: DesignParts(tools),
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
            parent,
            False,
            tools.set_text_color,
            lambda: tools.color("table:text_color"),
            tools.drawing,
        ),
        "panel:table_fill": lambda parent: ColorPanel(
            parent,
            True,
            tools.set_fill,
            lambda: tools.color("table:fill"),
            tools.drawing,
        ),
        "panel:table_designs": lambda parent: DesignPanel(parent, tools),
        "panel:table_design_color": lambda parent: ColorPanel(
            parent,
            False,
            tools.set_design_color,
            lambda: tools.color(DESIGN_COLOR),
            tools.drawing,
            any_way=False,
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


class FormulaHint(ElidedLabel):
    """The line of the status bar that helps while a formula is written."""

    def __init__(self) -> None:
        super().__init__("")
        self.setObjectName("formula_hint")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.hide()

    def say(self, text: str) -> None:
        self.setText(text)
        self.setToolTip(text)
        self.setVisible(bool(text))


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
        self.field.cursorPositionChanged.connect(self._moved)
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
        text = in_language(held.text) if editor is None else editor.toPlainText()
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
            cells.writes_from(self.field)
            if cells.editor is None and not cells.writing:
                cells.focus()  # it cannot be written in, and that is said

    def _typed(self) -> None:
        cells = self._tools.cells
        if self._showing or cells is None or cells.editor is None:
            return
        text = self.field.toPlainText()
        if cells.editor.toPlainText() != text:
            cells.editor.setPlainText(text)

    def _moved(self) -> None:
        cells = self._tools.cells
        if not self._showing and cells is not None and self.field.hasFocus():
            cells.hint()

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
