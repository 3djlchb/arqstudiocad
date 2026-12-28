"""SCALELISTEDIT and -SCALELISTEDIT (ADR 0073 D2): the drawing's list of
scales, edited in its dialog or asked at the command line. Either way it is
one undo step."""

from arqstudiocad.commands import (
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
)
from arqstudiocad.core import CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.scale_lists import ScaleListEdit, ScaleListError, exact_number, used_text


def scale_list_edit(ctx: CommandContext) -> CommandScript:
    """SCALELISTEDIT: the dialog; without an interface, the prompts."""
    if ctx.ui is None:
        yield from scale_list_prompts(ctx)
        return
    document = ctx.document()
    edited = ctx.ui.edit_scale_list(document)
    if edited is None:
        raise CommandCancelledError()
    if edited.changed:
        _write(ctx, document, edited)
        ctx.message(tr("The list of scales is kept in the drawing."))


def scale_list_prompts(ctx: CommandContext) -> CommandScript:
    """-SCALELISTEDIT: lists the scales, adds one, takes one away or goes
    back to the usual ones, until it is left. Cancelled, nothing changes."""
    document = ctx.document()
    edited = ScaleListEdit(document)
    options = [
        Option("?", "?"),
        Option("A", tr("Add")),
        Option("D", tr("Delete")),
        Option("R", tr("Reset")),
        Option("E", tr("Exit")),
    ]
    default = "A"
    while True:
        answer = yield ctx.choose(tr("Enter scale list option"), options, default=default)
        if answer == "E":
            break
        default = "E"
        if answer == "?":
            for row in edited.rows:
                numbers = f"{exact_number(row.paper)} = {exact_number(row.drawing)}"
                ctx.message(f"  {row.name:<16}{numbers:<16}{used_text(row)}")
        elif answer == "A":
            yield from _add(ctx, document, edited)
        elif answer == "D":
            name = yield ctx.ask(tr("Enter name of the scale to delete"))
            found = edited.find(name)
            if found is None:
                ctx.message(tr("There is no scale {name}.", name=name))
                continue
            try:
                edited.remove(found)
            except ScaleListError as error:
                ctx.message(str(error))
        else:
            sure = yield ctx.choose(
                tr("Go back to the usual scales? Those in use stay."),
                [Option("Y", tr("Yes")), Option("N", tr("No"))],
                default="N",
            )
            if sure == "Y":
                edited.reset()
    if edited.changed:
        _write(ctx, document, edited)


def _add(ctx: CommandContext, document: CadDocument, edited: ScaleListEdit) -> CommandScript:
    name = yield ctx.ask(tr("Enter name of the new scale"))
    said = document.configure_scale(name)
    usual = None if said is None else f"{exact_number(said[0])}={exact_number(said[1])}"
    while True:
        typed = yield ctx.ask(tr("Enter units of paper = units of the drawing"), default=usual)
        numbers = said if typed == usual and said is not None else _numbers(typed)
        if numbers is not None:
            break
        ctx.message(tr("Enter two numbers, such as 1000=50."))
    try:
        row = edited.add(name, *numbers)
    except ScaleListError as error:
        ctx.message(str(error))
        return
    scale = document.scale_name(row.reduction)
    ctx.message(tr("Added {name}: it is {scale}.", name=row.name, scale=scale))


def _numbers(text: str) -> tuple[float, float] | None:
    """The two numbers of ``1000=50`` or ``1000:50``."""
    parts = text.replace(":", "=").split("=")
    try:
        paper, drawing = (float(part) for part in parts)
    except ValueError:
        return None
    return paper, drawing


def _write(ctx: CommandContext, document: CadDocument, edited: ScaleListEdit) -> None:
    try:
        ctx.session.edit(document, lambda _document: edited.write())
    except CadError as error:
        raise CommandCancelledError(str(error)) from error


SCALE_COMMANDS = (
    Command("SCALELISTEDIT", scale_list_edit),
    Command("-SCALELISTEDIT", scale_list_prompts),
)
