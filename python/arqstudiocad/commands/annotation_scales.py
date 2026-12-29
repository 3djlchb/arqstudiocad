"""CANNOSCALE, ANNOALLVISIBLE and MSLTSCALE (ADR 0073 D5, D8): the model's
current annotation scale, whether the annotations without it show, and
whether its linetypes go by it. AutoCAD's system variables; saved with the
drawing, but no edit of it."""

from collections.abc import Callable
from functools import partial

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.commands import Command, CommandCancelledError, CommandContext, CommandScript
from arqstudiocad.commands.viewports import ask_unit
from arqstudiocad.core import CadAnnotations, CadError
from arqstudiocad.i18n import tr


def cannoscale(ctx: CommandContext) -> CommandScript:
    """CANNOSCALE: the scale, by its name in the drawing's list or as 1:35;
    asked again until it is one."""
    document = ctx.document()
    if document.model_unit is None:
        yield from ask_unit(ctx, document)
    if document.model_unit is None:
        raise CommandCancelledError(tr("A scale needs the unit the model is drawn in."))
    now = document.annotations.current.name
    while True:
        text = yield ctx.ask(tr("Enter new value for CANNOSCALE"), default=now)
        if text == now:
            return
        try:
            change_annotations(ctx.session, document, partial(_set_current, scale=text))
        except CadError:
            ctx.message(tr("{text} is not a scale.", text=text))
            continue
        break
    ctx.message(tr("Annotation scale: {scale}.", scale=document.annotations.current.name))


def _set_current(annotations: CadAnnotations, scale: str) -> None:
    annotations.set_current(scale)


def _zero_or_one(
    ctx: CommandContext,
    prompt: str,
    wrong: str,
    now: Callable[[CadAnnotations], bool],
    change: Callable[[CadAnnotations, bool], None],
) -> CommandScript:
    """Asks for a variable that is 0 or 1, and sets it."""
    document = ctx.document()
    while True:
        value = yield ctx.number(prompt, default=int(now(document.annotations)), zero=True)
        if value in (0, 1):
            break
        ctx.message(wrong)
    change_annotations(ctx.session, document, lambda a: change(a, value == 1))


def annoallvisible(ctx: CommandContext) -> CommandScript:
    """ANNOALLVISIBLE: the model shows the annotations without the current
    scale, dimmed (1), or not (0)."""
    yield from _zero_or_one(
        ctx,
        tr("Enter new value for ANNOALLVISIBLE"),
        tr("ANNOALLVISIBLE is 0 (only those with the current scale) or 1 (all of them)."),
        lambda annotations: annotations.all_visible,
        lambda annotations, on: annotations.set_all_visible(on),
    )


def msltscale(ctx: CommandContext) -> CommandScript:
    """MSLTSCALE: the model's linetypes are drawn for the current annotation
    scale (1), or not (0)."""
    yield from _zero_or_one(
        ctx,
        tr("Enter new value for MSLTSCALE"),
        tr("MSLTSCALE is 0 (linetypes as they are) or 1 (for the annotation scale)."),
        lambda annotations: annotations.scales_linetypes,
        lambda annotations, on: annotations.set_scales_linetypes(on),
    )


ANNOTATION_SCALE_COMMANDS = (
    Command("CANNOSCALE", cannoscale),
    Command("ANNOALLVISIBLE", annoallvisible),
    Command("MSLTSCALE", msltscale),
)
