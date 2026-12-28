"""TABLE, AutoCAD's (Spanish TABLA) (ADR 0069 D3): a table of so many
columns and data rows, under the title and the header its table style gives
it, at a point or filling a window, on the current layer, in one undo step.
At a point, TABLE then asks its scale and its rotation, as INSERT's.

TABLE opens the Insert Table dialog (delivery 3b) and then asks where; so
does -TABLE after AutoCAD's questions (delivery 3a), which TABLE asks too
without an interface. The columns, their width, the rows and their lines
are remembered from one table to the next, whichever made it.

TABLEDIT (Spanish EDITATABLA) writes in a cell of a table (ADR 0069 D4), in
the drawing itself; TABLE opens the first one that way.

BLOCKTABLE (Spanish TABLABLOQUES) configures a table made from the drawing's
blocks (ADR 0069 D9).

TABLEEXPORT (Spanish EXPORTATABLA) writes a table to an Excel or a CSV file
(ADR 0069 D8).
"""

from collections.abc import Callable, Generator
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any

from arqstudiocad.block_tables import PICTURE, TEMPLATES, TEXT, template_table
from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import CadBlockData, CadChangeSet, CadDocument, CadError
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.points import NO_SNAP
from arqstudiocad.table_designs import USUAL
from arqstudiocad.tables import MOST_COLUMNS, MOST_ROWS, Point, TableDialogState, TableShape

COLUMNS = "TABLE_COLUMNS"
ROWS = "TABLE_ROWS"
LINES = "TABLE_LINES"
#: What the dialog alone has: whether by a window, what is given then, and
#: whether its preview is shown.
WINDOW = "TABLE_WINDOW"
#: Whether the last table was made from the blocks, its template, what was
#: configured of it, and for which drawing.
BLOCKS = "TABLE_BLOCKS"
#: Which parts of its design the last table showed, and whether it had
#: numbered rows and a total.
LOOK = "TABLE_LOOK"
#: Where the last file a table was made from is.
FOLDER = "TABLE_FOLDER"


def table(ctx: CommandContext) -> CommandScript:
    """TABLE: the Insert Table dialog, then where; without an interface,
    -TABLE's prompts."""
    if ctx.ui is None:
        yield from table_prompts(ctx)
        return
    document = ctx.document()
    remembered = ctx.remembered
    width_key, usual = _width(document)
    current = document.current_table_style()
    window, fix_columns, fix_rows, preview = remembered.get(WINDOW, (False, True, False, True))
    from_blocks, template, config, own = remembered.get(BLOCKS, (False, "budget", None, 0))
    look, number, total = remembered.get(LOOK, (USUAL, False, False))
    if own != document.id:
        config = None  # it names another drawing's blocks
    state = ctx.ui.insert_table(
        document,
        TableDialogState(
            style=current,
            row_kinds=document.table_row_kinds(current),
            column_width=remembered.get(width_key, usual),
            columns=remembered.get(COLUMNS, 5),
            data_rows=remembered.get(ROWS, 1),
            row_lines=remembered.get(LINES, 1),
            window=window,
            fix_columns=fix_columns,
            fix_rows=fix_rows,
            preview=preview,
            from_blocks=from_blocks,
            template=template,
            config=config,
            look=look,
            number=number,
            total=total,
            folder=remembered.get(FOLDER, ""),
        ),
        partial(ctx.session.report, document),
    )
    if state is None:
        raise CommandCancelledError()
    remembered[WINDOW] = (state.window, state.fix_columns, state.fix_rows, state.preview)
    remembered[BLOCKS] = (state.from_blocks, state.template, state.config, document.id)
    remembered[LOOK] = (state.look, state.number, state.total)
    if state.design is not None:
        ctx.session.edit(document, partial(_use_design, state=state))
        state = replace(state, style=document.current_table_style(), design=None)
    shape = state.shape()
    if state.file is None:
        _remember(ctx, document, shape)
    else:
        remembered[FOLDER] = str(state.file.path.parent)
    if state.style != document.current_table_style():
        # As -TABLE's Style option.
        ctx.session.edit(document, partial(_make_current, name=state.style))
    if state.from_blocks:
        yield from _from_blocks(ctx, document, shape, state)
    elif state.window:
        first = yield ctx.point(tr("Specify first corner"))
        yield from _fill(ctx, document, shape, first)
    else:
        at = yield ctx.point(
            tr("Specify insertion point"), drag=Drag("table", band=False, table=shape)
        )
        made = yield from _sized(ctx, document, at, lambda: _made(document, shape, at))
        if state.file is None:
            _write_title(ctx, document, made)


def _sized(
    ctx: CommandContext,
    document: CadDocument,
    at: Point,
    add: Callable[[], tuple[int, CadChangeSet]],
) -> Generator[Prompt | Background, Any, int]:
    """The table ``add`` makes ``at`` a point, then scaled and turned about
    it as the user says, seen as it goes: one undo step, and no table if it
    is cancelled."""
    document.begin_group("TABLE")
    try:
        made, changes = add()
        ctx.session.report(document, changes)
        scale = yield ctx.distance(
            tr("Specify scale factor"), base=at, default=1.0, drag=Drag("scale", (made,))
        )
        if scale != 1.0:
            ctx.session.report(document, document.scale_entities([made], at, scale))
        angle = yield ctx.angle(
            tr("Specify rotation angle"),
            base=at,
            default=0.0,
            drag=Drag("rotate", (made,), reference=document.units.angle_base),
            amount=True,
        )
        if angle:
            ctx.session.report(document, document.rotate_entities([made], at, angle))
    except BaseException:
        ctx.session.report(document, document.cancel_group())
        raise
    document.end_group()
    return made


def _from_blocks(
    ctx: CommandContext, document: CadDocument, shape: TableShape, state: TableDialogState
) -> Generator[Prompt | Background, Any, None]:
    """The table made from the drawing's blocks (ADR 0069 D9), at a point.
    From then on it follows them."""
    config = state.config
    if config is None:
        # An own template comes made; the application's is in its language.
        known = [each for each in TEMPLATES if each == state.template]
        config = template_table(known[0] if known else TEMPLATES[0])
    borders = document.block_table_sample(config, style=state.style, look=state.look)[2]
    if not document.block_quantities:
        ctx.message(
            tr("No block is placed in model space yet: the table takes each one as it is placed.")
        )
    at = yield ctx.point(
        tr("Specify insertion point"),
        drag=Drag(
            "table",
            band=False,
            table=replace(shape, lines=tuple(ends for ends, _color, _weight in borders)),
        ),
    )
    yield from _sized(
        ctx,
        document,
        at,
        lambda: document.add_block_table(at, config, style=state.style, look=state.look),
    )


def table_prompts(ctx: CommandContext) -> CommandScript:
    """-TABLE: the columns, the data rows, and where, with the Style, Width
    and Height options; with Auto, a window decides what was left to it."""
    document = ctx.document()
    remembered = ctx.remembered
    width_key, usual = _width(document)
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
        yield from _fill(ctx, document, shape, answer)
    else:
        _add(ctx, document, shape, answer)
    _remember(ctx, document, shape)


def _fill(
    ctx: CommandContext, document: CadDocument, shape: TableShape, first: Point
) -> Generator[Prompt | Background, Any, None]:
    """The table that fills the window from ``first`` to a second corner."""
    second = yield ctx.point(
        tr("Specify second corner"),
        base=first,
        drag=Drag("table", band=False, table=replace(shape, corner=first)),
    )
    at, columns, width, rows, lines = document.table_in_window(
        first,
        second,
        shape.columns,
        shape.column_width,
        shape.data_rows,
        shape.row_lines,
        style=shape.style,
        row_kinds=shape.row_kinds,
        extras=shape.extras,
    )
    found = replace(shape, columns=columns, column_width=width, data_rows=rows, row_lines=lines)
    _add(ctx, document, found, at)


def _add(ctx: CommandContext, document: CadDocument, shape: TableShape, at: Point) -> None:
    """The table ``shape`` says ``at`` a point, its title open for writing."""
    made, changes = _made(document, shape, at)
    ctx.session.report(document, changes)
    if shape.extras is None or shape.extras["sheet"] is None:
        _write_title(ctx, document, made)


def _made(document: CadDocument, shape: TableShape, at: Point) -> tuple[int, CadChangeSet]:
    """The table ``shape`` says, its columns and rows known, ``at`` a point."""
    assert shape.columns is not None and shape.data_rows is not None
    return document.add_table(
        at,
        shape.columns,
        shape.column_width,
        shape.data_rows,
        shape.row_lines,
        style=shape.style,
        row_kinds=shape.row_kinds,
        extras=shape.extras,
    )


def _write_title(ctx: CommandContext, document: CadDocument, made: int) -> None:
    if ctx.ui is not None:
        ctx.ui.write_table_cell(document, made, 0, 0)


def table_edit(ctx: CommandContext) -> CommandScript:
    """TABLEDIT: the cell under a point, opened for writing in the drawing;
    without an interface, its text is asked for."""
    document = ctx.document()
    while True:
        # The cell under the cursor itself: a snap to its corner is as much
        # another cell's.
        ctx.session.drafting.override = NO_SNAP
        at = yield ctx.point(tr("Pick a table cell"))
        found = document.table_cell_at(at)
        if found is not None:
            break
        ctx.message(tr("There is no table cell to write in at that point."))
    table, row, column = found
    if ctx.ui is not None:
        ctx.ui.write_table_cell(document, table, row, column)
        return
    text = yield ctx.ask(tr("Enter the text of the cell"), optional=True)
    ctx.session.edit(document, lambda d: d.set_table_cells(table, [(row, column, text)]))


def block_table(ctx: CommandContext) -> CommandScript:
    """BLOCKTABLE: how a table made from the drawing's blocks is made (ADR
    0069 D9), the one selected or one picked, in the Configure Block Table
    window; one undo step."""
    document = ctx.document()
    if ctx.ui is None:
        raise CommandCancelledError(tr("BLOCKTABLE needs its window."))
    chosen = [each for each in ctx.session.selection(document) if document.block_table(each)]
    if len(chosen) == 1:
        [table] = chosen
    else:
        while True:
            ctx.session.drafting.override = NO_SNAP
            at = yield ctx.point(tr("Pick a table made from the blocks"))
            found = document.table_cell_at(at)
            if found is not None and document.block_table(found[0]) is not None:
                table = found[0]
                break
            ctx.message(tr("There is no table made from the blocks at that point."))
    _configure(ctx, table)


def block_table_of(table: int) -> Command:
    """BLOCKTABLE for ``table``, as the menu of its cells starts it."""

    def run(ctx: CommandContext) -> CommandScript:
        yield from ()
        _configure(ctx, table)

    return Command("BLOCKTABLE", run, repeat=False)


def _configure(ctx: CommandContext, table: int) -> None:
    document = ctx.document()
    config = document.block_table(table)
    if ctx.ui is None or config is None:
        raise CommandCancelledError()
    made = ctx.ui.configure_block_table(document, table, config)
    if made is None:
        raise CommandCancelledError()
    if made == config:
        return
    ctx.session.edit(document, lambda d: d.set_block_table(table, made))
    ctx.message(tr("Block table configured."))


def table_export(ctx: CommandContext) -> CommandScript:
    """TABLEEXPORT: the table selected, or one picked, written to an Excel or
    a CSV file chosen in the Save dialog, or typed without an interface."""
    document = ctx.document()
    chosen = [each for each in ctx.session.selection(document) if _is_table(document, each)]
    if len(chosen) == 1:
        [table] = chosen
    else:
        while True:
            ctx.session.drafting.override = NO_SNAP
            at = yield ctx.point(tr("Pick the table to export"))
            found = document.table_cell_at(at)
            if found is not None:
                table = found[0]
                break
            ctx.message(tr("There is no table at that point."))
    yield from _export(ctx, table)


def export_of(table: int) -> Command:
    """TABLEEXPORT for ``table``, as the menu of its cells starts it."""
    return Command("TABLEEXPORT", partial(_export, table=table), repeat=False)


def _is_table(document: CadDocument, entity: int) -> bool:
    try:
        document.table_grid(entity)
    except CadError:
        return False
    return True


def _export(ctx: CommandContext, table: int) -> CommandScript:
    from arqstudiocad.budget_export import ExcelUnavailableError
    from arqstudiocad.table_export import SUFFIXES, export_table, table_name

    document = ctx.document()
    suggested = f"{Path(document.name).stem} - {table_name(document, table)}.xlsx"
    if ctx.ui is not None:
        path = ctx.ui.choose_table_export_path(suggested)
        if path is None:
            raise CommandCancelledError()
    else:
        path = Path((yield ctx.ask(tr("File to export to (.xlsx or .csv)"))))
    if path.suffix.lower() not in SUFFIXES:
        raise CommandCancelledError(
            tr("A table is exported to .xlsx or .csv, not {suffix}.", suffix=path.suffix)
        )
    try:
        export_table(document, table, path)
    except ExcelUnavailableError as error:
        raise CommandCancelledError(str(error)) from error
    except OSError as error:
        raise CommandCancelledError(
            tr("{file} could not be written: {reason}", file=path.name, reason=error.strerror)
        ) from error
    ctx.message(tr("Table exported to {file}.", file=str(path)))


def block_of_row(table: int, block: str) -> Command:
    """BLOCKTABLE choosing another block for the row of ``block``, as a
    double click on its picture starts it. The table shows each one picked;
    the choice is one undo step, and none if it is cancelled."""
    from arqstudiocad.block_table_setup import blocks_in, swapped, table_rows

    def run(ctx: CommandContext) -> CommandScript:
        yield from ()
        document = ctx.document()
        config = document.block_table(table)
        if ctx.ui is None or config is None:
            raise CommandCancelledError()
        rows = table_rows(document.block_table_sample(config, table=table))

        def pick(name: str) -> str:
            data = document.block_data(name) or CadBlockData()
            new = swapped(config, rows, block, name, data)
            if new is None:
                return tr("{name} has its row in this table already.", name=name)
            # From what there was, not from the one tried before.
            ctx.session.report(document, document.cancel_group())
            document.begin_group("BLOCKTABLE")
            if new != config:
                ctx.session.edit(document, lambda d: d.set_block_table(table, new))
            return ""

        document.begin_group("BLOCKTABLE")
        try:
            kept = ctx.ui.choose_row_block(document, block, blocks_in(rows), pick)
        except BaseException:
            ctx.session.report(document, document.cancel_group())
            raise
        if not kept:
            ctx.session.report(document, document.cancel_group())
            raise CommandCancelledError()
        document.end_group()

    return Command("BLOCKTABLE", run, repeat=False)


def block_in_cell(table: int, row: int, column: int) -> Command:
    """TABLEDIT putting a block in a cell, as the ribbon's Block in Cell
    starts it (ADR 0069 D10): the formula that draws it. The table shows each
    one picked; the choice is one undo step, and none if it is cancelled."""

    def run(ctx: CommandContext) -> CommandScript:
        yield from ()
        document = ctx.document()
        if ctx.ui is None:
            raise CommandCancelledError()
        was = document.table_cell(table, row, column)
        grid = document.table_grid(table)
        high = abs(grid.rows[row + 1] - grid.rows[row])
        # As high as the rows of the pictures of a table made from the
        # blocks; one merged down has the room of its rows.
        alone = all(
            top == bottom or (top, left) != (row, column) for top, left, bottom, _ in grid.merged
        )
        enough = was.height * PICTURE / TEXT if alone else 0.0
        last = ""

        def pick(name: str) -> str:
            nonlocal last
            text = f'=BLOCK("{name}")'
            # From what there was, not from the one tried before.
            ctx.session.report(document, document.cancel_group())
            document.begin_group("TABLEDIT")
            last = ""
            if text != was.text:
                try:
                    ctx.session.edit(
                        document, lambda d: d.set_table_cells(table, [(row, column, text)])
                    )
                except CadError as error:
                    return tr("Error: {message}", message=str(error))
                if high < enough:
                    ctx.session.edit(
                        document, lambda d: d.set_table_sizes(table, rows=[(row, enough)])
                    )
                last = name
            return ""

        document.begin_group("TABLEDIT")
        try:
            kept = ctx.ui.choose_row_block(document, was.block, (), pick, cell=True)
        except BaseException:
            ctx.session.report(document, document.cancel_group())
            raise
        if not kept:
            ctx.session.report(document, document.cancel_group())
            raise CommandCancelledError()
        document.end_group()
        if last:
            ctx.message(
                tr(
                    "Block {name} in the cell. Data from the Block writes its data beside it.",
                    name=last,
                )
            )

    return Command("TABLEDIT", run, repeat=False)


def _width(document: CadDocument) -> tuple[str, float]:
    """Where the last column width is remembered, and what it starts from: a
    drawing in inches and a metric one each keep their own."""
    usual = document.table_column_width()
    return f"TABLE_WIDTH_{usual:g}", usual


def _remember(ctx: CommandContext, document: CadDocument, shape: TableShape) -> None:
    """Keeps what the user gave, not what a window makes of it."""
    remembered = ctx.remembered
    remembered[_width(document)[0]] = shape.column_width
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


def _use_design(document: CadDocument, state: TableDialogState) -> CadChangeSet:
    assert state.design is not None
    return document.use_table_design(state.style, state.design, state.design_name)


def _make_current(document: CadDocument, name: str) -> CadChangeSet:
    return document.set_current_table_style(name)


#: The table commands, with AutoCAD's aliases.
TABLE_COMMANDS = (
    Command("TABLE", table, ("TB",)),
    Command("-TABLE", table_prompts),
    Command("TABLEDIT", table_edit),
    Command("BLOCKTABLE", block_table),
    Command("TABLEEXPORT", table_export),
)

__all__ = ["TABLE_COMMANDS", "block_of_row", "export_of"]
