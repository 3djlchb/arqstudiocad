"""GRID, SNAP, ISODRAFT and ISOPLANE (milestone 02.18), AutoCAD's: the
drawing's grid and snap, kept in it but no edit of it, as the status bar's
GRID (F7), SNAP (F9) and ISODRAFT (F5) switches. The snap's type, grid or
PolarSnap, is the user's (SNAPTYPE).

``Specify grid spacing(X) or [ON/OFF/Snap/Major/aDaptive/Limits/Follow/
Aspect]``: a spacing turns the grid on at it, the same across and up; zero
follows the snap's. Each option does one thing and ends the command, as
AutoCAD's. Typing a spacing as a multiple of the snap's (``2X``) is not
taken yet.

``Specify snap spacing or [ON/OFF/Aspect/Style/Type]``: a spacing turns
the snap on at it; Style chooses rectangular (Standard) or Isometric,
Type grid or PolarSnap. AutoCAD's Legacy option is left out: the snap
holds the crosshair only while a point is asked for.
"""

from collections.abc import Generator
from typing import Any

from arqstudiocad.commands import Command, CommandContext, CommandScript, Option, Prompt
from arqstudiocad.core import CadGridSnap
from arqstudiocad.i18n import tr
from arqstudiocad.snapping import ISOPLANES, Isoplane, next_isoplane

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
    answer = yield ctx.number(
        tr("Specify grid spacing(X) or"), spacing, zero=True, options=options, measure="length"
    )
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
        across = yield ctx.number(
            tr("Specify the horizontal spacing(X)"), across, zero=True, measure="length"
        )
        up = yield ctx.number(
            tr("Specify the vertical spacing(Y)"), up, zero=True, measure="length"
        )
        assert isinstance(across, float) and isinstance(up, float)
        changed = settings.replace(grid=True, grid_spacing=(across, up))
    if changed is not None:
        ctx.session.set_grid_snap(document, changed)


def _spacing(ctx: CommandContext, message: str, now: float) -> Generator[Prompt, Any, float]:
    """A spacing above zero."""
    value = yield ctx.number(message, now, measure="length")
    assert isinstance(value, float)
    return value


def snap(ctx: CommandContext) -> CommandScript:
    """SNAP: turns the drawing's snap on or off, or sets its spacing, its
    style (rectangular or isometric) and the user's snap type."""
    document = ctx.document()
    settings: CadGridSnap = document.grid_snap
    options = [
        Option("ON", tr("ON")),
        Option("OFF", tr("OFF")),
        Option("A", tr("Aspect")),
        Option("S", tr("Style")),
        Option("T", tr("Type")),
    ]
    across, up = settings.snap_spacing
    now = up if settings.isometric else across
    answer = yield ctx.number(tr("Specify snap spacing or"), now, options=options, measure="length")
    changed: CadGridSnap | None = None
    if isinstance(answer, float):
        changed = settings.replace(snap=True, snap_spacing=(answer, answer))
    elif answer in ("ON", "OFF"):
        changed = settings.replace(snap=answer == "ON")
    elif answer == "A":
        if settings.isometric:
            ctx.message(tr("The Aspect option is not available while the snap is isometric."))
            return
        across = yield from _spacing(ctx, tr("Specify horizontal spacing"), across)
        up = yield from _spacing(ctx, tr("Specify vertical spacing"), up)
        changed = settings.replace(snap_spacing=(across, up))
    elif answer == "S":
        style = yield ctx.choose(
            tr("Enter snap grid style"),
            [Option("S", tr("Standard")), Option("I", tr("Isometric"))],
            "I" if settings.isometric else "S",
        )
        if style == "I":
            up = yield from _spacing(ctx, tr("Specify vertical spacing"), up)
            changed = settings.replace(isometric=True, snap_spacing=(across, up))
        else:
            spacing = yield ctx.number(
                tr("Specify snap spacing or"),
                across,
                options=[Option("A", tr("Aspect"))],
                measure="length",
            )
            if spacing == "A":
                across = yield from _spacing(ctx, tr("Specify horizontal spacing"), across)
                up = yield from _spacing(ctx, tr("Specify vertical spacing"), up)
            else:
                assert isinstance(spacing, float)
                across = up = spacing
            changed = settings.replace(isometric=False, snap_spacing=(across, up))
    elif answer == "T":
        drafting = ctx.session.drafting
        kind = yield ctx.choose(
            tr("Enter snap type"),
            [Option("P", tr("Polar")), Option("G", tr("Grid"))],
            "P" if drafting.snap_type == "polar" else "G",
        )
        drafting.set_snap_type("polar" if kind == "P" else "grid")
    if changed is not None:
        ctx.session.set_grid_snap(document, changed)


def _plane_title(plane: str) -> str:
    return {"left": tr("Left"), "top": tr("Top"), "right": tr("Right")}[plane]


def isodraft(ctx: CommandContext) -> CommandScript:
    """ISODRAFT: isometric drafting on one of its planes, or orthographic
    drafting again."""
    document = ctx.document()
    settings: CadGridSnap = document.grid_snap
    keys: dict[Isoplane, str] = {"left": "L", "top": "T", "right": "R"}
    options = [Option("O", tr("Orthographic"))] + [
        Option(keys[plane], _plane_title(plane)) for plane in ISOPLANES
    ]
    default = keys[settings.isoplane] if settings.isometric else "O"
    choice = yield ctx.choose(tr("Enter option"), options, default)
    if choice == "O":
        changed = settings.replace(isometric=False)
    else:
        plane = next(p for p, k in keys.items() if k == choice)
        changed = settings.replace(isometric=True, isoplane=plane)
    ctx.session.set_grid_snap(document, changed)


def isoplane(ctx: CommandContext) -> CommandScript:
    """ISOPLANE: the isometric plane; Enter takes the next one, as F5."""
    document = ctx.document()
    settings: CadGridSnap = document.grid_snap
    ctx.message(tr("Current isometric plane is: {plane}", plane=_plane_title(settings.isoplane)))
    keys: dict[Isoplane, str] = {"left": "L", "top": "T", "right": "R"}
    options = [Option(keys[plane], _plane_title(plane)) for plane in ISOPLANES]
    following = next_isoplane(settings.isoplane)
    choice = yield ctx.choose(tr("Enter isometric plane setting"), options, keys[following])
    plane = next(p for p, k in keys.items() if k == choice)
    ctx.session.set_grid_snap(document, settings.replace(isoplane=plane))
    ctx.message(tr("Current isometric plane is: {plane}", plane=_plane_title(plane)))


GRID_COMMANDS = (
    Command("GRID", grid),
    Command("SNAP", snap, ("SN",)),
    Command("ISODRAFT", isodraft),
    Command("ISOPLANE", isoplane),
)

__all__ = ["GRID_COMMANDS", "MAJOR_RANGE"]
