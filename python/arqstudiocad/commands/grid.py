"""GRID (milestone 02.18), AutoCAD's: the drawing's grid, kept in it but no
edit of it, as the status bar's GRID switch (F7).

``Specify grid spacing(X) or [ON/OFF/Snap/Major/aDaptive/Limits/Follow/
Aspect]``: a spacing turns the grid on at it, the same across and up; zero
follows the snap's. Each option does one thing and ends the command, as
AutoCAD's. Typing a spacing as a multiple of the snap's (``2X``) is not
taken yet.
"""

from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import Command, CommandContext, CommandScript, Option, Prompt
from arqstudiocad.core import CadGridSnap
from arqstudiocad.i18n import tr

#: GRIDMAJOR's range, AutoCAD's.
MAJOR_RANGE = (1, 100)


def _yes_no(ctx: CommandContext, message: str, yes: bool) -> Generator[Prompt, Any, bool]:
    """Asks yes or no, ``yes`` the default; returns whether yes."""
    choice = yield ctx.choose(
        message, [Option("Y", tr("Yes")), Option("N", tr("No"))], "Y" if yes else "N"
    )
    return bool(choice == "Y")


def _major(ctx: CommandContext, now: int) -> Generator[Prompt, Any, int]:
    """GRIDMAJOR: a whole number of minor lines between majors, 1 to 100."""
    low, high = MAJOR_RANGE
    while True:
        value = yield ctx.number(tr("Enter number of grid divisions per major grid line"), now)
        assert isinstance(value, float)
        if value.is_integer() and low <= value <= high:
            return int(value)
        ctx.message(tr("Type a whole number from 1 to 100."))


def grid(ctx: CommandContext) -> CommandScript:
    """GRID: turns the drawing's grid on or off, or sets its spacing, its
    major lines, how it adapts to the zoom, whether it shows beyond the
    limits, and whether it follows the dynamic UCS."""
    document = ctx.document()
    settings: CadGridSnap = document.grid_snap
    options = [
        Option("ON", tr("ON")),
        Option("OFF", tr("OFF")),
        Option("S", tr("Snap")),
        Option("M", tr("Major")),
        Option("D", tr("aDaptive")),
        Option("L", tr("Limits")),
        Option("F", tr("Follow")),
        Option("A", tr("Aspect")),
    ]
    spacing = settings.grid_spacing[0]
    answer = yield ctx.number(tr("Specify grid spacing(X) or"), spacing, zero=True, options=options)
    changed: CadGridSnap | None = None
    if isinstance(answer, float):
        changed = settings.replace(grid=True, grid_spacing=(answer, answer))
    elif answer in ("ON", "OFF"):
        changed = settings.replace(grid=answer == "ON")
    elif answer == "S":
        # Zero: the snap's spacing, and it follows the snap (GRIDUNIT 0).
        changed = settings.replace(grid=True, grid_spacing=(0.0, 0.0))
    elif answer == "M":
        major = yield from _major(ctx, settings.grid_major)
        changed = settings.replace(grid_major=major)
    elif answer == "D":
        adaptive = yield from _yes_no(ctx, tr("Turn adaptive behavior on"), settings.adaptive)
        subdivide = False
        if adaptive:
            subdivide = yield from _yes_no(
                ctx, tr("Allow subdivision below grid spacing"), settings.subdivide
            )
        changed = settings.replace(adaptive=adaptive, subdivide=subdivide)
    elif answer == "L":
        beyond = yield from _yes_no(ctx, tr("Display grid beyond Limits"), settings.beyond_limits)
        changed = settings.replace(beyond_limits=beyond)
    elif answer == "F":
        follow = yield from _yes_no(ctx, tr("Turn on Follow Dynamic UCS"), settings.follow_ucs)
        changed = settings.replace(follow_ucs=follow)
    elif answer == "A":
        if settings.isometric:
            ctx.message(tr("The Aspect option is not available while the snap is isometric."))
            return
        across, up = settings.grid_spacing
        across = yield ctx.number(tr("Specify the horizontal spacing(X)"), across, zero=True)
        up = yield ctx.number(tr("Specify the vertical spacing(Y)"), up, zero=True)
        assert isinstance(across, float) and isinstance(up, float)
        changed = settings.replace(grid=True, grid_spacing=(across, up))
    if changed is not None:
        ctx.session.set_grid_snap(document, changed)


GRID_COMMANDS = (Command("GRID", grid),)

__all__ = ["GRID_COMMANDS", "MAJOR_RANGE"]
