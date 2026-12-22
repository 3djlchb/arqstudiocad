"""DYNMODE, DYNPICOORDS, DYNPIFORMAT, DYNPROMPT, DYNTOOLTIPS, TOOLTIPSIZE
and TOOLTIPTRANSPARENCY (ADR 0062 D1): Dynamic Input's settings, as
AutoCAD's system variables, typed. The user's settings, the same for every
drawing, as F12, the status bar's DYN and Drafting Settings' Dynamic Input
tab; no drawing is edited."""

from dataclasses import replace

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.dynamic_input import DYNMODE_RANGE, TOOLTIP_SIZES, TOOLTIP_TRANSPARENCIES
from arqstudiocad.i18n import tr


def _whole(
    ctx: CommandContext, field: str, limits: tuple[int, int], message: str, refusal: str
) -> CommandScript:
    """Asks for ``field``'s value, a whole number within ``limits``, until
    it is one, and sets it."""
    drafting = ctx.session.drafting
    low, high = limits
    while True:
        value = yield ctx.number(
            message,
            default=getattr(drafting.dynamic_input, field),
            zero=True,
            signed=low < 0,
        )
        if value == int(value) and low <= value <= high:
            break
        ctx.message(refusal)
    drafting.set_dynamic_input(replace(drafting.dynamic_input, **{field: int(value)}))


def dynmode(ctx: CommandContext) -> CommandScript:
    """DYNMODE: 0 off; 1 pointer input; 2 dimensional input; 3 both; a
    negative value off, keeping which parts were on."""
    refusal = tr("DYNMODE is a whole number from -3 to 3.")
    yield from _whole(ctx, "mode", DYNMODE_RANGE, tr("Enter new value for DYNMODE"), refusal)


def dynpicoords(ctx: CommandContext) -> CommandScript:
    """DYNPICOORDS: next points typed beside the cursor relative (0) or
    absolute (1)."""
    refusal = tr("DYNPICOORDS is 0 (relative coordinates) or 1 (absolute).")
    yield from _whole(ctx, "coords", (0, 1), tr("Enter new value for DYNPICOORDS"), refusal)


def dynpiformat(ctx: CommandContext) -> CommandScript:
    """DYNPIFORMAT: next points typed beside the cursor polar (0) or
    Cartesian (1)."""
    refusal = tr("DYNPIFORMAT is 0 (polar) or 1 (Cartesian).")
    yield from _whole(ctx, "format", (0, 1), tr("Enter new value for DYNPIFORMAT"), refusal)


def dynprompt(ctx: CommandContext) -> CommandScript:
    """DYNPROMPT: the command's prompt beside the cursor (1) or not (0),
    while Dynamic Input is on."""
    refusal = tr("DYNPROMPT is 0 (no prompts beside the cursor) or 1 (shown).")
    yield from _whole(ctx, "prompt", (0, 1), tr("Enter new value for DYNPROMPT"), refusal)


def dyntooltips(ctx: CommandContext) -> CommandScript:
    """DYNTOOLTIPS: the tooltips' size and transparency for Dynamic Input's
    alone (0) or for every drafting tooltip (1)."""
    refusal = tr("DYNTOOLTIPS is 0 (Dynamic Input's tooltips) or 1 (all drafting tooltips).")
    yield from _whole(ctx, "tooltips", (0, 1), tr("Enter new value for DYNTOOLTIPS"), refusal)


def tooltipsize(ctx: CommandContext) -> CommandScript:
    """TOOLTIPSIZE: the drafting tooltips' text, -3 to 6 points larger than
    the interface's."""
    refusal = tr("TOOLTIPSIZE is a whole number from -3 to 6.")
    yield from _whole(ctx, "size", TOOLTIP_SIZES, tr("Enter new value for TOOLTIPSIZE"), refusal)


def tooltiptransparency(ctx: CommandContext) -> CommandScript:
    """TOOLTIPTRANSPARENCY: the drafting tooltips' background, 0 opaque to
    100 transparent."""
    refusal = tr("TOOLTIPTRANSPARENCY is a whole number from 0 (opaque) to 100.")
    message = tr("Enter new value for TOOLTIPTRANSPARENCY")
    yield from _whole(ctx, "transparency", TOOLTIP_TRANSPARENCIES, message, refusal)


DYNAMIC_INPUT_COMMANDS = (
    Command("DYNMODE", dynmode),
    Command("DYNPICOORDS", dynpicoords),
    Command("DYNPIFORMAT", dynpiformat),
    Command("DYNPROMPT", dynprompt),
    Command("DYNTOOLTIPS", dyntooltips),
    Command("TOOLTIPSIZE", tooltipsize),
    Command("TOOLTIPTRANSPARENCY", tooltiptransparency),
)
