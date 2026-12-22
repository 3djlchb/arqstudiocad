"""Point objects and the drawing's point style (ADR 0066 D1): POINT, PTYPE
(the Point Style dialog, alias DDPTYPE), the system variables PDMODE and
PDSIZE, and MULTIPLE, which repeats a command until Esc, as the ribbon's
Multiple Points does with POINT. Setting the style is an edit, one undo
step; every point in the drawing takes it.

DIVIDE and MEASURE (ADR 0066 D2) mark an object by true length with
points, or with references to a block of the drawing; the marks are one
undo step and become the Previous selection."""

from collections.abc import Callable, Generator
from typing import Any

from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandRegistry,
    CommandScript,
    Option,
    Picked,
    Prompt,
)
from arqstudiocad.commands.modify import remember_previous
from arqstudiocad.core import CadDocument, CadError
from arqstudiocad.i18n import tr

#: PDMODE's figures: a dot, nothing, a cross, an X and a tick, each alone
#: or inside a circle (+32), a square (+64) or both (+96).
POINT_MODES = tuple(base + frame for frame in (0, 32, 64, 96) for base in range(5))


def point(ctx: CommandContext) -> CommandScript:
    """POINT: one point object at the point given, as AutoCAD's, which
    first shows the style points are drawn in."""
    document = ctx.document()
    mode, size = document.point_style()
    ctx.message(
        tr("Current point modes:  PDMODE={mode}  PDSIZE={size}", mode=mode, size=f"{size:g}")
    )
    at = yield ctx.point(tr("Specify a point"))
    _, changes = document.add_point((at[0], at[1], 0.0))
    ctx.session.report(document, changes)


def point_style(ctx: CommandContext) -> CommandScript:
    """PTYPE: the Point Style dialog, AutoCAD's; without an interface,
    PDMODE's and PDSIZE's prompts."""
    document = ctx.document()
    if ctx.ui is None:
        yield from pdmode(ctx)
        yield from pdsize(ctx)
        return
    chosen = ctx.ui.edit_point_style(*document.point_style())
    if chosen is None:
        raise CommandCancelledError()
    set_point_style(ctx, document, *chosen)


def pdmode(ctx: CommandContext) -> CommandScript:
    """PDMODE, as AutoCAD's system variable: the figure points are drawn
    as."""
    document = ctx.document()
    mode, size = document.point_style()
    while True:
        value = yield ctx.number(tr("Enter new value for PDMODE"), default=mode, zero=True)
        if value in POINT_MODES:
            break
        ctx.message(tr("PDMODE is 0 to 4, plus 32, 64 or 96."))
    set_point_style(ctx, document, int(value), size)


def pdsize(ctx: CommandContext) -> CommandScript:
    """PDSIZE, as AutoCAD's system variable: a point's size in drawing
    units if positive; a percentage of the view's height if negative; 5 %
    of it if zero."""
    document = ctx.document()
    mode, size = document.point_style()
    value = yield ctx.number(tr("Enter new value for PDSIZE"), default=f"{size:g}", signed=True)
    set_point_style(ctx, document, mode, value)


def set_point_style(ctx: CommandContext, document: CadDocument, mode: int, size: float) -> None:
    """Gives ``document`` the point style ``mode`` and ``size``: one undo
    step, none when it is its own already."""
    try:
        ctx.session.edit(document, lambda doc: doc.set_point_style(mode, size))
    except CadError as error:
        raise CommandCancelledError(str(error)) from error


def multiple_command(registry: CommandRegistry) -> Command:
    """MULTIPLE, AutoCAD's: asks for a command, then runs it again each
    time it ends until Esc (or Enter where the command takes none)."""

    def multiple(ctx: CommandContext) -> CommandScript:
        name = yield ctx.ask(tr("Enter command name to repeat"))
        command = registry.find(name)
        if command is None or command.name == "MULTIPLE":
            raise CommandCancelledError(tr('Unknown command "{name}".', name=name.upper()))
        yield from repeated(ctx, command.run)

    return Command("MULTIPLE", multiple, repeat=False)


def repeated(ctx: CommandContext, run: Callable[[CommandContext], CommandScript]) -> CommandScript:
    """``run`` again and again; a run that asks nothing ends it, which would
    otherwise never stop."""
    while True:
        script = run(ctx)
        try:
            step = next(script)
        except StopIteration:
            return
        # What ``yield from`` does, after the first step taken: answers,
        # errors and Esc go to the command run.
        try:
            while True:
                try:
                    answer = yield step
                except GeneratorExit:
                    script.close()
                    raise
                except BaseException as error:  # thrown into the command
                    step = script.throw(error)
                else:
                    step = script.send(answer)
        except StopIteration:
            pass


#: The objects DIVIDE and MEASURE mark.
MARKABLE = frozenset({"LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "LWPOLYLINE"})
#: DIVIDE's most segments, AutoCAD's.
MOST_SEGMENTS = 32767

type Marks = tuple[str | None, bool]


def divide(ctx: CommandContext) -> CommandScript:
    """DIVIDE: marks cutting an object into parts of equal length, as
    AutoCAD's: points, or a block's references with Block."""
    document = ctx.document()
    picked = yield from _markable(ctx, document, tr("Select object to divide"))
    block: str | None = None
    align = True
    message = tr("Enter the number of segments")
    options = [Option("B", tr("Block"))]
    while True:
        answer = yield ctx.number(message, options=options)
        if answer == "B":
            block, align = yield from _block(ctx, document)
            options = []
            continue
        if float(answer).is_integer() and 2 <= answer <= MOST_SEGMENTS:
            break
        ctx.message(tr("Requires an integer between 2 and 32767."))
    _mark(ctx, document, lambda: document.divide(picked.entity_id, int(answer), block, align))


def measure(ctx: CommandContext) -> CommandScript:
    """MEASURE: a mark every length along an object from the end nearer
    where it was picked, as AutoCAD's: points, or a block's references with
    Block. The length is typed or shown by two points."""
    document = ctx.document()
    picked = yield from _markable(ctx, document, tr("Select object to measure"))
    block: str | None = None
    align = True
    message = tr("Specify length of segment")
    answer = yield ctx.distance(message, base=None, options=[Option("B", tr("Block"))])
    if answer == "B":
        block, align = yield from _block(ctx, document)
        answer = yield ctx.distance(message, base=None)
    if isinstance(answer, tuple):
        answer = yield ctx.distance(tr("Specify second point"), base=answer)
    length: float = answer
    _mark(
        ctx,
        document,
        lambda: document.measure(picked.entity_id, length, picked.point, block, align),
    )


def _markable(
    ctx: CommandContext, document: CadDocument, message: str
) -> Generator[Prompt, Any, Picked]:
    """The object picked to mark, asked again until it is one DIVIDE and
    MEASURE take."""
    while True:
        picked = yield ctx.entity(message)
        assert isinstance(picked, Picked)
        if document.get_entity(picked.entity_id).kind in MARKABLE:
            return picked
        ctx.message(
            tr("Cannot mark that object: pick a line, arc, circle, ellipse, polyline or spline.")
        )


def _block(ctx: CommandContext, document: CadDocument) -> Generator[Prompt, Any, Marks]:
    """Block's prompts: a block of the drawing, and whether it is turned
    to the object's direction."""
    while True:
        name = (yield ctx.ask(tr("Enter name of block to insert"))).strip()
        if any(b.casefold() == name.casefold() for b in document.block_names):
            break
        ctx.message(tr('Block "{name}" does not exist in the drawing.', name=name))
    aligned = yield ctx.choose(
        tr("Align block with object?"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="Y",
    )
    return name, aligned == "Y"


def _mark(
    ctx: CommandContext,
    document: CadDocument,
    marking: Callable[[], tuple[list[int], Any]],
) -> None:
    """Makes the marks, one undo step, and remembers them as the Previous
    selection."""
    try:
        marks, changes = marking()
    except CadError as error:
        raise CommandCancelledError(str(error)) from error
    ctx.session.report(document, changes)
    remember_previous(ctx, document, tuple(marks))


#: POINT, PTYPE and the point style's system variables, DIVIDE and
#: MEASURE, with AutoCAD's aliases.
POINT_COMMANDS = (
    Command("POINT", point, ("PO",)),
    Command("PTYPE", point_style, ("DDPTYPE",)),
    Command("PDMODE", pdmode),
    Command("PDSIZE", pdsize),
    Command("DIVIDE", divide, ("DIV",)),
    Command("MEASURE", measure, ("ME",)),
)
