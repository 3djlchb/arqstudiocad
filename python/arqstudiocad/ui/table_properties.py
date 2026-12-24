"""A table's rows in the Properties palette (ADR 0069 D5, delivery 5d): the
table's own (its style, how many rows and columns, how wide and how high),
while it is selected, and those of its cells, while some are: the cell, as
AutoCAD groups them, and what it holds. Each change is one undo step."""

import math
from collections.abc import Callable, Sequence
from functools import partial
from typing import Literal

from arqstudiocad.core import CadColor, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.session import Session
from arqstudiocad.ui.cell_formulas import in_english, in_language
from arqstudiocad.ui.property_grid import EDIT_IN_DIALOG, Choice, Property, Section
from arqstudiocad.ui.table_editor import CellBox, box_name
from arqstudiocad.ui.table_tools import TableTools, refusal

VARIES = "__varies__"
#: As the table style has it: what the cells have of their own is taken off.
OF_STYLE = "__of_style__"

_SIDES: tuple[Literal["rows", "columns"], ...] = ("rows", "columns")
_ACROSS: tuple[Literal["left", "center", "right"], ...] = ("left", "center", "right")
_UP: tuple[Literal["top", "middle", "bottom"], ...] = ("top", "middle", "bottom")


def alignment_name(alignment: int) -> str:
    """Where in its cell a text is, 1 to 9 along each row."""
    return (
        tr("Top left"),
        tr("Top center"),
        tr("Top right"),
        tr("Middle left"),
        tr("Middle center"),
        tr("Middle right"),
        tr("Bottom left"),
        tr("Bottom center"),
        tr("Bottom right"),
    )[alignment - 1]


def kind_name(name: str) -> str:
    """A cell style as AutoCAD names it, translated."""
    own = {"_TITLE": tr("Title"), "_HEADER": tr("Header"), "_DATA": tr("Data")}
    return own.get(name.upper(), name)


def locks_name(locks: tuple[bool, bool]) -> str:
    """What of a cell is locked: what it holds, how it looks."""
    names = {
        (False, False): tr("Unlocked"),
        (True, False): tr("Content locked"),
        (False, True): tr("Format locked"),
        (True, True): tr("Content and format locked"),
    }
    return names[locks]


def _choices(
    key: str,
    name: str,
    value: object,
    options: Sequence[Choice],
    of_style: bool = False,
    accent: bool = False,
) -> Property:
    """A row with a list; None is a value that varies. ``of_style`` offers
    the table style's first."""
    choices = list(options)
    if of_style:
        choices.insert(0, Choice(tr("As the table style"), OF_STYLE))
    if value is None:
        choices.insert(0, Choice(tr("*Varies*"), VARIES))
        value = VARIES
    shown = next((c.label for c in choices if c.value == value), str(value))
    return Property(
        key, name, shown, choices=choices, choice_value=value, accent=accent, searchable=accent
    )


def table_section(document: CadDocument, tables: Sequence[int]) -> Section:
    """The rows of the selected tables."""
    grids = [document.table_grid(table) for table in tables]
    units = document.units
    held = any(grid.hold is not None for grid in grids)
    # How many rows a table made from the blocks has is theirs to say.
    counted = not held and all(document.block_table(table) is None for table in tables)

    def common[T](values: Sequence[T]) -> T | None:
        return values[0] if all(value == values[0] for value in values) else None

    def length(values: Sequence[float]) -> str:
        alike = all(math.isclose(value, values[0], rel_tol=1e-9) for value in values)
        return units.length_text(values[0]) if alike else tr("*Varies*")

    def count(values: Sequence[int]) -> str:
        value = common(values)
        return tr("*Varies*") if value is None else str(value)

    style = common([document.table_style_of(table) or "" for table in tables])
    styles = [Choice(name, name) for name in document.table_styles()]
    rows: list[tuple[str, str] | Property] = [
        (tr("Table style"), style if style is not None else tr("*Varies*"))
        if held
        else _choices("table.style", tr("Table style"), style, styles),
        Property(
            "table.rows",
            tr("Rows"),
            count([len(grid.rows) - 1 for grid in grids]),
            editable=counted,
        ),
        Property(
            "table.columns",
            tr("Columns"),
            count([len(grid.columns) - 1 for grid in grids]),
            editable=counted,
        ),
        Property(
            "table.width",
            tr("Table width"),
            length([abs(grid.columns[-1]) for grid in grids]),
            editable=not held,
        ),
        Property(
            "table.height",
            tr("Table height"),
            length([abs(grid.rows[-1]) for grid in grids]),
            editable=not held,
        ),
    ]
    return Section("table", tr("Table"), rows)


def edit_tables(
    session: Session, document: CadDocument, tables: Sequence[int], key: str, value: object
) -> str | None:
    """One row of :func:`table_section` changed for every selected table, one
    undo step. Why it was not, or None; a value typed wrong raises
    ValueError."""
    name = key.removeprefix("table.")
    edit: Callable[[int], object]
    side: Literal["rows", "columns"] = "columns" if name == "columns" else "rows"
    if name == "style":
        if value == VARIES:
            return None
        style = str(value)
        edit = partial(document.set_table_style, name=style)
    elif name in _SIDES:
        try:
            count = int(str(value).strip())
        except ValueError:
            raise ValueError(value) from None
        if any(not _can_have(document, table, side, count) for table in tables):
            return (
                tr("The last rows are not empty: delete them with Delete Rows.")
                if side == "rows"
                else tr("The last columns are not empty: delete them with Delete Columns.")
            )
        edit = partial(_set_count, document, side=side, count=count)
    else:
        size = _length(document, value)
        width, height = (size, None) if name == "width" else (None, size)
        edit = partial(document.set_table_size, width=width, height=height)

    try:
        with document.group("PROPERTIES") as group:
            for table in tables:
                edit(table)
    except CadError as error:
        return refusal(str(error))
    if group.changes is not None:
        session.report(document, group.changes)
    return None


def _counts(document: CadDocument, table: int) -> tuple[int, int]:
    grid = document.table_grid(table)
    return len(grid.rows) - 1, len(grid.columns) - 1


def _can_have(document: CadDocument, table: int, side: str, count: int) -> bool:
    """Whether what a table would lose to have ``count`` rows, or columns,
    is empty."""
    rows, columns = _counts(document, table)
    now = rows if side == "rows" else columns
    if not 0 < count < now:
        return True
    gone = (
        (count, 0, rows - 1, columns - 1) if side == "rows" else (0, count, rows - 1, columns - 1)
    )
    return document.table_sums(table, gone).count == 0


def _set_count(
    document: CadDocument, table: int, side: Literal["rows", "columns"], count: int
) -> None:
    now = _counts(document, table)[_SIDES.index(side)]
    if count > now:
        more = count - now
        if side == "rows":
            document.insert_table_rows(table, now - 1, more)
        else:
            document.insert_table_columns(table, now - 1, more)
    elif count < now:
        if side == "rows":
            document.delete_table_rows(table, count, now - 1)
        else:
            document.delete_table_columns(table, count, now - 1)


def _length(document: CadDocument, value: object) -> float:
    size = document.units.parse_length(str(value))
    if size is None or not math.isfinite(size):
        raise ValueError(value)
    return size


def cells_caption(box: CellBox) -> str:
    """What the palette says is selected."""
    name = box_name(box)
    return tr("Cells {name}", name=name) if ":" in name else tr("Cell {name}", name=name)


def cell_sections(
    document: CadDocument,
    tools: TableTools,
    colors: Callable[[CadColor | str], list[Choice]],
) -> list[Section]:
    """The rows of the cells selected; ``colors`` gives a color's list."""
    cells = tools.cells
    if cells is None or cells.table is None or cells.cells is None:
        return []
    table, box, units = cells.table, cells.cells, document.units
    look = document.table_cells_look(table, box)

    def length(value: float | None) -> str:
        return tr("*Varies*") if value is None else units.length_text(value)

    def text(key: str, name: str, value: float | None) -> Property:
        return Property(key, name, length(value), editable=True)

    def color(key: str, name: str, value: CadColor | None, more: Sequence[Choice]) -> Property:
        options = [c for c in colors(VARIES if value is None else value) if c.value != VARIES]
        return _choices(key, name, value, [*more, *options], of_style=True, accent=True)

    kinds = [Choice(tr("By row/column"), 0)]
    kinds += [Choice(kind_name(name), kind) for kind, name in document.table_cell_kinds(table)]
    locks = [(False, False), (True, False), (False, True), (True, True)]
    no_fill = CadColor.none()
    cell: list[tuple[str, str] | Property] = [
        _choices("cell.kind", tr("Cell style"), look.kind, kinds),
        text("cell.width", tr("Cell width"), tools.size("columns")),
        text("cell.height", tr("Cell height"), tools.size("rows")),
        _choices(
            "cell.alignment",
            tr("Alignment"),
            look.alignment,
            [Choice(alignment_name(at), at) for at in range(1, 10)],
        ),
        color("cell.fill", tr("Background fill"), look.fill, [Choice(tr("No fill"), no_fill)]),
        text("cell.margin_across", tr("Horizontal cell margin"), look.margins[0]),
        text("cell.margin_up", tr("Vertical cell margin"), look.margins[1]),
        _choices(
            "cell.locks",
            tr("Cell locking"),
            look.locks,
            [Choice(locks_name(lock), lock) for lock in locks],
        ),
    ]
    content: list[tuple[str, str] | Property] = [
        _choices(
            "cell.text_style",
            tr("Text style"),
            look.text_style,
            [Choice(name, name) for name in document.text_styles()],
            of_style=True,
        ),
        text("cell.text_height", tr("Text height"), look.height),
        color("cell.text_color", tr("Text color"), look.color, []),
    ]
    if look.quarters is not None or _several(tools):
        turns = [Choice(f"{90 * turn}\u00b0", turn) for turn in range(4)]
        content.append(_choices("cell.rotation", tr("Text rotation"), look.quarters, turns))
    if not _several(tools):
        held = cells.held()
        if held is not None:
            says = in_language(held.text)
            multiline = "\n" in held.text
            free = held.hold is None
            contents = Property(
                "cell.contents",
                tr("Contents"),
                says.replace("\n", " \u00b6 "),
                editable=free,
                dialog=free and multiline,
            )
            content.insert(0, contents)
    return [
        Section("table_cell", tr("Cell"), cell),
        Section("table_content", tr("Content"), content),
    ]


def _several(tools: TableTools) -> bool:
    """Whether more than one cell is selected, a merged one being one."""
    cells = tools.cells
    each = cells.each() if cells is not None else iter(())
    return next(each, None) is not None and next(each, None) is not None


def edit_cells(document: CadDocument, tools: TableTools, key: str, value: object) -> None:
    """One row of :func:`cell_sections` changed for all the cells selected,
    one undo step; why it was not is said. A value typed wrong raises
    ValueError."""
    cells = tools.cells
    if value in (VARIES, EDIT_IN_DIALOG) or cells is None or cells.table is None:
        return
    name = key.removeprefix("cell.")
    given = None if value == OF_STYLE else value
    if name == "contents":
        cell = cells.cell
        if cell is not None and not cells.locked():
            cells.write(cells.table, [(*cell, in_english(str(value)))], False)
        elif cell is not None:
            cells.say(tr("This table is on a locked layer."))
    elif name in ("width", "height", "text_height"):
        size = _length(document, value)
        side: Literal["rows", "columns", "text"] = (
            "columns" if name == "width" else "rows" if name == "height" else "text"
        )
        tools.set_size(side, size)
    elif name in ("margin_across", "margin_up"):
        size = _length(document, value)
        across, up = (size, None) if name == "margin_across" else (None, size)
        tools.format(lambda d, table, box: d.set_table_margins(table, box, across, up))
    elif name == "fill" and (given is None or isinstance(given, CadColor)):
        tools.set_fill(given)
    elif name == "text_color" and (given is None or isinstance(given, CadColor)):
        tools.set_text_color(given)
    elif name == "text_style" and (given is None or isinstance(given, str)):
        tools.format(lambda d, table, box: d.set_table_text_style(table, box, given))
    elif isinstance(value, tuple):
        content, look = bool(value[0]), bool(value[1])
        tools.format(lambda d, table, box: d.lock_table_cells(table, box, content, look))
    elif isinstance(value, int):
        number = value
        if name == "kind":
            tools.format(lambda d, table, box: d.set_table_cell_kind(table, box, number))
        elif name == "rotation":
            tools.format(lambda d, table, box: d.turn_table_text(table, box, number))
        elif name == "alignment":
            up_side, across_side = divmod(number - 1, 3)
            tools.format(
                lambda d, table, box: d.align_table_cells(
                    table, box, _ACROSS[across_side], _UP[up_side]
                )
            )
