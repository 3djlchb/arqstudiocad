"""CANNOSCALE, ANNOALLVISIBLE, MSLTSCALE and ANNOAUTOSCALE (ADR 0073 D4, D5,
D8): the model's current annotation scale, whether the annotations without it
show, whether its linetypes go by it, and whether a scale chosen is given to
all the annotations. AutoCAD's system variables; the first three are saved
with the drawing, but no edit of it, and the last is the user's."""

from collections.abc import Callable

from arqstudiocad.annotation_scales import change_annotations
from arqstudiocad.commands import Command, CommandCancelledError, CommandContext, CommandScript
from arqstudiocad.commands.viewports import ask_unit
from arqstudiocad.core import CadAnnotations, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.missing_scales import auto_scale_text, choose_current_scale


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
            said = choose_current_scale(ctx.session, document, text)
        except CadError:
            ctx.message(tr("{text} is not a scale.", text=text))
            continue
        break
    ctx.message(said or tr("Annotation scale: {scale}.", scale=now))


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


def annoautoscale(ctx: CommandContext) -> CommandScript:
    """ANNOAUTOSCALE: a scale chosen is given to all the annotations. Above
    zero it is on, else off, as AutoCAD's: there the number also says which
    layers are left out, and here those off, frozen or locked always are."""
    auto_scale = ctx.session.auto_scale
    now = int(auto_scale.on)
    while True:
        value = yield ctx.number(tr("Enter new value for ANNOAUTOSCALE"), default=now, signed=True)
        if value in range(-4, 5):
            break
        ctx.message(tr("ANNOAUTOSCALE is 0 (off) or 1 (on)."))
    auto_scale.set_on(value > 0)
    ctx.message(auto_scale_text(value > 0))


ANNOTATION_SCALE_COMMANDS = (
    Command("CANNOSCALE", cannoscale),
    Command("ANNOALLVISIBLE", annoallvisible),
    Command("ANNOAUTOSCALE", annoautoscale),
    Command("MSLTSCALE", msltscale),
)
