"""TABLE, AutoCAD's (Spanish TABLA) (ADR 0069 D3): a table of so many
columns and data rows, under the title and the header its table style gives
it, at a point or filling a window, on the current layer, in one undo step.

-TABLE asks AutoCAD's questions (delivery 3a); the Insert Table dialog
comes with TABLE (delivery 3b). The columns, their width, the rows and
their lines are remembered from one table to the next.
"""

from collections.abc import Generator
from dataclasses import replace
from functools import partial
from typing import Any

from arqstudiocad.commands import (
    Background,
    Command,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import CadChangeSet, CadDocument
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.tables import TableShape

#: The most columns a table has, and the most data rows asked for: the core
#: refuses a table of too many cells.
MOST_COLUMNS = 256
MOST_ROWS = 100_000

COLUMNS = "TABLE_COLUMNS"
ROWS = "TABLE_ROWS"
LINES = "TABLE_LINES"


def table_prompts(ctx: CommandContext) -> CommandScript:
    """-TABLE: the columns, the data rows, and where, with the Style, Width
    and Height options; with Auto, a window decides what was left to it."""
    document = ctx.document()
    remembered = ctx.remembered
    # A drawing in inches and a metric one each keep their own width.
    usual = document.table_column_width()
    width_key = f"TABLE_WIDTH_{usual:g}"
    shape = TableShape(
        None, remembered.get(width_key, usual), None, remembered.get(LINES, 1), corner=None
    )
    _describe(ctx, document, shape)
    shape = replace(
        shape,
        columns=(
            yield from _count(
                ctx, tr("Enter number of columns"), remembered.get(COLUMNS, 5), MOST_COLUMNS
            )
        ),
    )
    shape = replace(
        shape,
        data_rows=(
            yield from _count(
                ctx, tr("Enter number of data rows"), remembered.get(ROWS, 1), MOST_ROWS
            )
        ),
    )
    window = shape.columns is None or shape.data_rows is None
    message = tr("Specify first corner") if window else tr("Specify insertion point")
    options = [
        Option("S", tr("Style")),
        Option("W", tr("Width")),
        Option("H", tr("Height")),
    ]
    while True:
        drag = None if window else Drag("table", band=False, table=shape)
        answer = yield ctx.point(message, options=options, drag=drag)
        if answer == "S":
            yield from _style(ctx, document)
        elif answer == "W":
            width = yield ctx.number(
                tr("Specify column width"), default=shape.column_width, measure="length"
            )
            shape = replace(shape, column_width=width)
        elif answer == "H":
            lines = yield from _whole(
                ctx, tr("Specify row height in lines"), shape.row_lines, MOST_ROWS, []
            )
            assert isinstance(lines, int)
            shape = replace(shape, row_lines=lines)
        else:
            break
    if window:
        other = yield ctx.point(
            tr("Specify second corner"),
            base=answer,
            drag=Drag("table", band=False, table=replace(shape, corner=answer)),
        )
        place = document.table_in_window(
            answer, other, shape.columns, shape.column_width, shape.data_rows, shape.row_lines
        )
    else:
        assert shape.columns is not None and shape.data_rows is not None
        place = (answer, shape.columns, shape.column_width, shape.data_rows, shape.row_lines)
    _, changes = document.add_table(*place)
    ctx.session.report(document, changes)
    # What the user gave, not what a window made of it.
    remembered[width_key] = shape.column_width
    remembered[LINES] = shape.row_lines
    if shape.columns is not None:
        remembered[COLUMNS] = shape.columns
    if shape.data_rows is not None:
        remembered[ROWS] = shape.data_rows


def _describe(ctx: CommandContext, document: CadDocument, shape: TableShape) -> None:
    """AutoCAD's first line: the settings a table takes."""
    ctx.message(
        tr(
            'Current table style: "{style}"  Cell width: {width}  Cell height: {lines} line(s)',
            style=document.current_table_style(),
            width=ctx.units().length_text(shape.column_width),
            lines=shape.row_lines,
        )
    )


def _whole(
    ctx: CommandContext, message: str, default: int, most: int, options: list[Option]
) -> Generator[Prompt | Background, Any, int | str]:
    """A whole number from 1 to ``most``, or the key of one of ``options``."""
    while True:
        value = yield ctx.number(message, default=default, options=options)
        if isinstance(value, str):
            return value
        if value.is_integer() and 1 <= value <= most:
            return int(value)
        ctx.message(tr("Enter a whole number from 1 to {most}.", most=most))


def _count(
    ctx: CommandContext, message: str, default: int, most: int
) -> Generator[Prompt | Background, Any, int | None]:
    """How many, or None for Auto: as many as the window holds."""
    value = yield from _whole(ctx, message, default, most, [Option("A", tr("Auto"))])
    return value if isinstance(value, int) else None


def _style(ctx: CommandContext, document: CadDocument) -> Generator[Prompt | Background, Any, None]:
    """The Style option: a table style made current, as TEXT's; ? lists
    them."""
    while True:
        current = document.current_table_style()
        typed = yield ctx.ask(tr("Enter table style name or [?]"), default=current)
        name = typed.strip()
        if name == "?":
            names = ", ".join(document.table_styles()) or tr("none")
            ctx.message(tr("Table styles: {names}", names=names))
            continue
        known = {style.casefold(): style for style in document.table_styles()}
        if name.casefold() == current.casefold():
            return
        if name.casefold() not in known:
            ctx.message(tr('Cannot find table style "{name}".', name=name))
            continue
        style = known[name.casefold()]
        ctx.session.edit(document, partial(_make_current, name=style))
        return


def _make_current(document: CadDocument, name: str) -> CadChangeSet:
    return document.set_current_table_style(name)


#: The table commands, with AutoCAD's aliases.
TABLE_COMMANDS = (Command("-TABLE", table_prompts),)

__all__ = ["TABLE_COMMANDS"]
