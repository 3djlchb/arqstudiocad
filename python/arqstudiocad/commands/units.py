"""UNITS and -UNITS (ADR 0053 D6): the drawing's length and angle units,
set in AutoCAD's Drawing Units dialog or asked at the command line with
AutoCAD's prompts. Setting them is an edit, one undo step (D1)."""

import math
from collections.abc import Generator, Sequence
from typing import Any, get_args

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.core import AngleType, CadDocument, CadError, CadUnits, LengthType
from arqstudiocad.i18n import tr

#: LUNITS's types, by their code less one: -UNITS's choices 1 to 5.
LENGTH_TYPES: tuple[LengthType, ...] = get_args(LengthType.__value__)
#: AUNITS's types, by their code: -UNITS's choices 1 to 5 less one.
ANGLE_TYPES: tuple[AngleType, ...] = get_args(AngleType.__value__)
#: The denominators a fraction is written to, by LUPREC.
DENOMINATORS = tuple(2**p for p in range(9))
#: The most digits LUPREC and AUPREC keep.
MOST_DIGITS = 8


def units(ctx: CommandContext) -> CommandScript:
    """UNITS: the Drawing Units dialog, AutoCAD's (ADR 0053 D6); without an
    interface, -UNITS's prompts. Direction Control's Pick an Angle closes
    the dialog while two points are picked, then opens it again with the
    angle they show."""
    if ctx.ui is None:
        yield from units_prompts(ctx)
        return
    document = ctx.document()
    chosen = document.units
    direction = False
    while True:
        answer = ctx.ui.edit_units(chosen, direction)
        if answer is None:
            raise CommandCancelledError()
        action, chosen = answer
        if action == "ok":
            break
        first = yield ctx.point(tr("Pick angle"))
        angle = yield ctx.angle(tr("Specify second point"), first)
        chosen = chosen.replace(angle_base=angle % math.tau)
        direction = True
    _set(ctx, document, chosen)


def units_prompts(ctx: CommandContext) -> CommandScript:
    """-UNITS: AutoCAD's prompts at the command line, each with its
    examples: the report format, its digits or smallest fraction, the
    system of angle measure, its precision, the direction of angle 0 and
    whether angles are measured clockwise."""
    document = ctx.document()
    current = document.units
    ctx.message(tr("Report formats:   (Examples)"))
    for line in length_examples():
        ctx.message(line)
    code = yield from _whole(
        ctx, tr("Enter choice, 1 to 5"), 1, 5, LENGTH_TYPES.index(current.length_type) + 1
    )
    length_type = LENGTH_TYPES[code - 1]
    if length_type in ("architectural", "fractional"):
        denominator = yield from _denominator(ctx, DENOMINATORS[current.length_precision])
        length_precision = DENOMINATORS.index(denominator)
    else:
        length_precision = yield from _whole(
            ctx,
            tr("Enter number of digits to right of decimal point (0 to 8)"),
            0,
            MOST_DIGITS,
            current.length_precision,
        )
    ctx.message(tr("Systems of angle measure:   (Examples)"))
    for line in angle_examples():
        ctx.message(line)
    code = yield from _whole(
        ctx, tr("Enter choice, 1 to 5"), 1, 5, ANGLE_TYPES.index(current.angle_type) + 1
    )
    angle_type = ANGLE_TYPES[code - 1]
    angle_precision = yield from _whole(
        ctx,
        tr("Enter number of fractional places for display of angles (0 to 8)"),
        0,
        MOST_DIGITS,
        current.angle_precision,
    )
    chosen = current.replace(
        length_type=length_type,
        length_precision=length_precision,
        angle_type=angle_type,
        angle_precision=angle_precision,
    )
    absolute = east_counterclockwise(chosen)
    zero = absolute.angle_text(0.0)
    ctx.message(tr("Direction for angle {zero}:", zero=zero))
    for line in direction_lines(absolute):
        ctx.message(line)
    while True:
        typed = yield ctx.ask(
            tr("Enter direction for angle {zero}", zero=zero),
            default=absolute.angle_text(current.angle_base),
        )
        base = absolute.parse_angle(typed)
        if base is not None:
            break
        ctx.message(tr("{text} is not an angle.", text=typed))
    clockwise = yield ctx.choose(
        tr("Measure angles clockwise?"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="Y" if current.clockwise else "N",
    )
    _set(ctx, document, chosen.replace(angle_base=base % math.tau, clockwise=clockwise == "Y"))


def east_counterclockwise(units: CadUnits) -> CadUnits:
    """``units`` measuring directions from East, counterclockwise: as the
    base angle itself is given, whatever ANGBASE and ANGDIR are."""
    return units.replace(angle_base=0.0, clockwise=False)


def length_examples() -> list[str]:
    """-UNITS's report formats, each with 15.5 written in it, AutoCAD's."""
    names = (
        tr("Scientific"),
        tr("Decimal"),
        tr("Engineering"),
        tr("Architectural"),
        tr("Fractional"),
    )
    lines = []
    for code, (kind, name) in enumerate(zip(LENGTH_TYPES, names, strict=True), 1):
        sample = CadUnits(length_type=kind, length_precision=2).length_text(15.5)
        lines.append(f"  {code}. {name:<16}{sample}")
    return lines


def angle_examples() -> list[str]:
    """-UNITS's systems of angle measure, each with 45° written in it."""
    names = (
        tr("Decimal degrees"),
        tr("Degrees/minutes/seconds"),
        tr("Grads"),
        tr("Radians"),
        tr("Surveyor's units"),
    )
    lines = []
    for code, (kind, name) in enumerate(zip(ANGLE_TYPES, names, strict=True), 1):
        sample = CadUnits(angle_type=kind, angle_precision=4).angle_text(math.pi / 4)
        lines.append(f"  {code}. {name:<26}{sample}")
    return lines


def direction_lines(absolute: CadUnits) -> list[str]:
    """The four compass points and their angles, written in ``absolute``."""
    points: Sequence[tuple[str, float]] = (
        (tr("East"), 0.0),
        (tr("North"), math.pi / 2),
        (tr("West"), math.pi),
        (tr("South"), 1.5 * math.pi),
    )
    clock = (tr("3 o'clock"), tr("12 o'clock"), tr("9 o'clock"), tr("6 o'clock"))
    return [
        f"  {name:<8}{hour:<14}= {absolute.angle_text(angle)}"
        for (name, angle), hour in zip(points, clock, strict=True)
    ]


def _whole(
    ctx: CommandContext, message: str, low: int, high: int, default: int
) -> Generator[Prompt | Background, Any, int]:
    """A whole number from ``low`` to ``high``, ``default`` on Enter."""
    while True:
        value = yield ctx.number(message, default=float(default), zero=True)
        if float(value).is_integer() and low <= value <= high:
            return int(value)
        ctx.message(tr("Enter a whole number from {low} to {high}.", low=low, high=high))


def _denominator(ctx: CommandContext, default: int) -> Generator[Prompt | Background, Any, int]:
    """The smallest fraction's denominator: 1, 2, 4 … 256."""
    while True:
        value = yield ctx.number(
            tr(
                "Enter denominator of smallest fraction to display"
                " (1, 2, 4, 8, 16, 32, 64, 128, or 256)"
            ),
            default=float(default),
        )
        if value in DENOMINATORS:
            return int(value)
        ctx.message(tr("The denominator is 1, 2, 4, 8, 16, 32, 64, 128 or 256."))


def _set(ctx: CommandContext, document: CadDocument, chosen: CadUnits) -> None:
    """Gives ``document`` the units ``chosen``: one undo step, none when they
    are its own already."""
    try:
        ctx.session.set_units(document, chosen)
    except CadError as error:
        raise CommandCancelledError(str(error)) from error


#: UNITS and -UNITS, with AutoCAD's aliases.
UNITS_COMMANDS = (
    Command("UNITS", units, ("UN", "DDUNITS")),
    Command("-UNITS", units_prompts, ("-UN",)),
)
