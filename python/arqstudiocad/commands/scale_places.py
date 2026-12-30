"""ANNORESET (ADR 0073 D6): the selected annotations, at each of their scales,
where they are at the current one. One undo step."""

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.commands.object_scales import annotations_selected, check_scale_there
from arqstudiocad.scale_places import reset_places, reset_text


def reset(ctx: CommandContext) -> CommandScript:
    """ANNORESET: undoes what their grips moved at one scale alone."""
    document = ctx.document()
    check_scale_there(document)
    held = yield from annotations_selected(ctx, document)
    if held is not None:
        ctx.message(reset_text(reset_places(ctx.session, document, held.annotative)))


SCALE_PLACE_COMMANDS = (Command("ANNORESET", reset),)
