"""DYNMODE, DYNPICOORDS and DYNPIFORMAT (ADR 0062 D1): Dynamic Input's
settings, as AutoCAD's system variables, typed. The user's settings, the
same for every drawing, as F12, the status bar's DYN and Drafting
Settings' Dynamic Input tab; no drawing is edited."""

from dataclasses import replace

from arqstudiocad.commands import Command, CommandContext, CommandScript
from arqstudiocad.dynamic_input import DYNMODE_RANGE
from arqstudiocad.i18n import tr


def dynmode(ctx: CommandContext) -> CommandScript:
    """DYNMODE: 0 off; 1 pointer input; 2 dimensional input; 3 both; a
    negative value off, keeping which parts were on."""
    drafting = ctx.session.drafting
    low, high = DYNMODE_RANGE
    while True:
        value = yield ctx.number(
            tr("Enter new value for DYNMODE"),
            default=drafting.dynamic_input.mode,
            signed=True,
        )
        if value == int(value) and low <= value <= high:
            break
        ctx.message(tr("DYNMODE is a whole number from -3 to 3."))
    _set(ctx, "mode", int(value))


def _set(ctx: CommandContext, field: str, value: int) -> None:
    drafting = ctx.session.drafting
    drafting.set_dynamic_input(replace(drafting.dynamic_input, **{field: value}))


def dynpicoords(ctx: CommandContext) -> CommandScript:
    """DYNPICOORDS: next points typed beside the cursor relative (0) or
    absolute (1)."""
    while True:
        value = yield ctx.number(
            tr("Enter new value for DYNPICOORDS"),
            default=ctx.session.drafting.dynamic_input.coords,
            zero=True,
        )
        if value in (0, 1):
            break
        ctx.message(tr("DYNPICOORDS is 0 (relative coordinates) or 1 (absolute)."))
    _set(ctx, "coords", int(value))


def dynpiformat(ctx: CommandContext) -> CommandScript:
    """DYNPIFORMAT: next points typed beside the cursor polar (0) or
    Cartesian (1)."""
    while True:
        value = yield ctx.number(
            tr("Enter new value for DYNPIFORMAT"),
            default=ctx.session.drafting.dynamic_input.format,
            zero=True,
        )
        if value in (0, 1):
            break
        ctx.message(tr("DYNPIFORMAT is 0 (polar) or 1 (Cartesian)."))
    _set(ctx, "format", int(value))


DYNAMIC_INPUT_COMMANDS = (
    Command("DYNMODE", dynmode),
    Command("DYNPICOORDS", dynpicoords),
    Command("DYNPIFORMAT", dynpiformat),
)
