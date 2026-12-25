"""HATCH, AutoCAD's (Spanish SOMBREA), ADR 0070 D4: points picked inside
closed areas and closed objects selected are filled at Enter with a pattern,
lines, a gradient or a solid color, in one undo step.

HATCH and GRADIENT are shown on a tab of the ribbon and in the drawing while
they are made (delivery 4b), and answer their prompts as well; -HATCH, by the
command line alone. What a click is for changes with an option (:data:`Mode`),
and any of them leaves another. What is set stays for the next hatch of the
drawing, until it is closed.
"""

import re
from collections.abc import Callable, Generator, Sequence
from typing import Any, Literal

from arqstudiocad.commands import (
    Background,
    Command,
    CommandCancelledError,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.hatch_making import HatchMaking, Mode
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import CadColor, CadDocument, Point
from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns, drawing_patterns
from arqstudiocad.hatch_settings import GRADIENTS, MOST_TRANSPARENCY, Corner, Filling, HatchSettings
from arqstudiocad.i18n import tr
from arqstudiocad.tool_palettes import Tool

type Asking[T] = Generator[Prompt | Background, Any, T]

#: The pattern of the first hatch, as in the approved mockup.
FIRST_PATTERN = "PARQUET-HERRINGBONE"

#: AutoCAD's color names, typed in English whatever the language, as in it.
COLOR_NAMES = {"RED": 1, "YELLOW": 2, "GREEN": 3, "CYAN": 4, "BLUE": 5, "MAGENTA": 6, "WHITE": 7}

#: The options that change what a click is for.
MODES: dict[str, Mode] = {"K": "points", "R": "remove", "IS": "island", "O": "origin", "M": "match"}
CORNERS: dict[str, Corner] = {"BL": "bl", "BR": "br", "TL": "tl", "TR": "tr", "CE": "c"}


def hatch(ctx: CommandContext) -> CommandScript:
    """HATCH: points and objects until Enter, then the hatches."""
    yield from hatch_with(ctx, None)


def hatch_prompts(ctx: CommandContext) -> CommandScript:
    """-HATCH: the same, by the command line alone."""
    yield from _hatched(ctx, settings_of(ctx, ctx.document()), shown=False)


def gradient(ctx: CommandContext) -> CommandScript:
    """GRADIENT: HATCH, with the last gradient."""
    settings = settings_of(ctx, ctx.document())
    settings.kind = "gradient"
    yield from _hatched(ctx, settings, shown=True)


def hatch_with(ctx: CommandContext, filling: Filling | None) -> CommandScript:
    """HATCH, with ``filling`` when one is given."""
    settings = settings_of(ctx, ctx.document())
    if filling is not None:
        settings.fill_with(filling)
    yield from _hatched(ctx, settings, shown=True)


def hatch_tool(tool: Tool) -> Command:
    """HATCH set as a palette's ``tool`` says (ADR 0070 D5). The next hatch
    is made as the last one by hand."""

    def run(ctx: CommandContext) -> CommandScript:
        # It needs what is above, and this only what it gives.
        from arqstudiocad.tool_hatches import settings_of_tool

        document = ctx.document()
        patterns = {pattern.name.upper(): pattern for pattern in all_patterns(ctx, document)}
        settings = settings_of_tool(tool, patterns, settings_of(ctx, document))
        if settings is None:
            raise CommandCancelledError(
                tr("There is no pattern called {name}.", name=tool.pattern or "?")
            )
        if settings.layer is not None and document.get_layer_by_name(settings.layer) is None:
            ctx.message(tr("There is no layer called {name}.", name=settings.layer))
            settings.layer = None
        yield from _hatched(ctx, settings, shown=True)

    return Command("HATCH", run, repeat=False)


def _hatched(ctx: CommandContext, settings: HatchSettings, *, shown: bool) -> CommandScript:
    making = HatchMaking(ctx, settings)
    ui = ctx.ui if shown else None
    seen = ui is not None and ui.show_hatching(making)
    try:
        yield from _picked(ctx, making)
        areas = making.areas()
        if not areas:
            return
        if not seen:  # else it is said, and offered, over the drawing
            yield from _check_scale(ctx, making)
        look = making.look(areas)
        made, changes = making.document.add_hatches(areas, look, settings.separate)
    finally:
        if ui is not None:
            ui.show_hatching(None)
    ctx.session.report(making.document, changes)
    if len(made) == 1:
        ctx.message(tr("HATCH created 1 hatch"))
    else:
        ctx.message(tr("HATCH created {count} hatches", count=len(made)))


def _picked(ctx: CommandContext, making: HatchMaking) -> Asking[None]:
    """Clicks and options until Enter."""
    settings, document = making.settings, making.document
    ctx.message(current_hatch(settings, document))
    while True:
        answer = yield _prompt(ctx, making)
        if answer is None:
            if making.mode == "points":
                return
            making.go("points")
        elif isinstance(answer, tuple):
            if clicked(ctx, making, answer):
                tell_totals(ctx, making)
            making.changed()
        elif answer in MODES:
            making.go(MODES[answer])
        elif answer in CORNERS or answer == "D":
            settings.origin = CORNERS.get(answer, (0.0, 0.0))
            making.go("points")
        elif answer == "S":
            yield from _select(ctx, making)
        elif answer == "U":
            making.undo()
            making.changed()
            tell_totals(ctx, making)
        else:
            making.asking = True
            try:
                yield from SETTERS[answer](ctx, settings)
            finally:
                making.asking = False
            making.changed()
            if answer == "P":
                ctx.message(current_hatch(settings, document))
            elif answer in ("I", "G") and making.picks:
                tell_totals(ctx, making)


def _prompt(ctx: CommandContext, making: HatchMaking) -> Prompt:
    """Asks for the next click, by what it is for."""
    options = [option for option in _options() if MODES.get(option.key) != making.mode]
    if not making.picks:
        options = [option for option in options if option.key not in ("R", "IS")]
    if making.undoable:
        options.append(Option("U", tr("Undo")))
    if making.mode == "origin":
        return origin_prompt(ctx, options)
    return ctx.point(message_of(making.mode), options=options, optional=True)


def message_of(mode: Mode) -> str:
    """What the next click is asked with."""
    return {
        "remove": tr("Click the area or the island to take out"),
        "island": tr("Click the island to fill, or to leave empty again"),
        "match": tr("Click the hatch to make this one like"),
    }.get(mode, tr("Pick internal point"))


def origin_prompt(ctx: CommandContext, options: Sequence[Option] = ()) -> Prompt:
    """Asks where the pattern starts: a point, or one of the corners."""
    corners = [
        Option("D", tr("Drawing's origin")),
        Option("BL", tr("Bottom left")),
        Option("BR", tr("Bottom right")),
        Option("TL", tr("Top left")),
        Option("TR", tr("Top right")),
        Option("CE", tr("Center")),
    ]
    message = tr("Specify the point where the pattern starts")
    return ctx.point(message, options=[*corners, *options], default="D")


def _options() -> list[Option]:
    return [
        Option("K", tr("Pick points")),
        Option("S", tr("Select objects")),
        Option("R", tr("Remove")),
        Option("P", tr("Properties")),
        Option("I", tr("Islands")),
        Option("IS", tr("One island")),
        Option("O", tr("Origin")),
        Option("CO", tr("Color")),
        Option("B", tr("Background")),
        Option("LA", tr("Layer")),
        Option("T", tr("Transparency")),
        Option("G", tr("Gap tolerance")),
        Option("SE", tr("Separate hatches")),
        Option("A", tr("Associative hatch")),
        Option("M", tr("Match")),
    ]


# What a click does, and whether that changes what is to be filled.


def clicked(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    """A click at ``point``, for what the mode says."""
    return _CLICKS[making.mode](ctx, making, point)


def _pick(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    ctx.message(tr("Analyzing the selected data..."))
    refused = making.pick(point)
    if refused == "nothing":
        ctx.message(tr("No closed boundary was found around that point."))
    elif refused == "filled":
        ctx.message(tr("That area is filled already."))
    return not refused


def _remove(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    if making.remove(point):
        return True
    ctx.message(tr("There is nothing to take out there."))
    return False


def _one_island(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    if making.island(point):
        return True
    ctx.message(tr("There is no island there."))
    return False


def _set_origin(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    making.settings.origin = point
    making.go("points")
    return False


def _match(ctx: CommandContext, making: HatchMaking, point: Point) -> bool:
    look = making.hatch_at(point)
    if look is None:
        ctx.message(tr("There is no hatch there."))
        return False
    document = making.document
    patterns = {pattern.name.upper(): pattern for pattern in all_patterns(ctx, document)}
    if not making.settings.match(look, patterns):
        ctx.message(tr("The pattern of that hatch cannot be used here."))
        return False
    making.go("points")
    ctx.message(current_hatch(making.settings, document))
    return False


_CLICKS: dict[Mode, Callable[[CommandContext, HatchMaking, Point], bool]] = {
    "points": _pick,
    "remove": _remove,
    "island": _one_island,
    "origin": _set_origin,
    "match": _match,
}


def _select(ctx: CommandContext, making: HatchMaking) -> Asking[None]:
    """The closed objects selected, filled too; the others are reported."""
    document = making.document
    making.go("objects")
    making.asking = True
    ctx.session.clear_selection(document)
    try:
        ids = yield from select_objects(ctx, document, edits=False)
    finally:
        making.asking = False
    ctx.session.clear_selection(document)
    selected = fill_objects(ctx, making, ids)
    making.go("points")
    if selected:
        tell_totals(ctx, making)


def fill_objects(ctx: CommandContext, making: HatchMaking, ids: Sequence[int]) -> bool:
    """Fills those of ``ids`` that are closed, and says how many are not;
    whether there is any."""
    before = making.picks
    rejected = making.select(ids) if ids else []
    if count := len(rejected):
        if count == 1:
            ctx.message(tr("1 open or unsupported object rejected."))
        else:
            ctx.message(tr("{count} open or unsupported objects rejected.", count=count))
    return making.picks != before


def tell_totals(ctx: CommandContext, making: HatchMaking) -> None:
    """How much is to be filled."""
    areas, islands, size, unit = making.totals()
    ctx.message(
        tr(
            "Areas: {areas}. Islands: {islands}. Filled: {size} {unit}.",
            areas=areas,
            islands=islands,
            size=f"{size:.2f}",
            unit=unit,
        )
    )


def current_hatch(settings: HatchSettings, document: CadDocument) -> str:
    """What the hatch is made with, as AutoCAD's first line."""
    angle = document.units.angle_text(settings.angle, direction=False)
    if settings.kind == "solid":
        return tr("Current hatch: solid")
    if settings.kind == "gradient":
        return tr(
            "Current hatch: gradient {name}, angle {angle}", name=settings.gradient, angle=angle
        )
    if settings.kind == "lines":
        return tr(
            "Current hatch: lines {spacing} apart, angle {angle}",
            spacing=document.units.length_text(settings.spacing),
            angle=angle,
        )
    assert settings.pattern is not None
    return tr(
        "Current hatch: pattern {name}, scale {scale}, angle {angle}",
        name=settings.pattern.name,
        scale=f"{settings.scale_in(document):.10g}",
        angle=angle,
    )


def _check_scale(ctx: CommandContext, making: HatchMaking) -> Asking[None]:
    """Offers a scale the pattern is told at, when at its own it is not."""
    trouble = making.trouble()
    if trouble is None:
        return
    why, scale = trouble
    if why == "smudge":
        ctx.message(tr("At this scale the lines are so close that the hatch looks solid."))
    else:
        ctx.message(tr("At this scale no line of the pattern falls in the area."))
    answer = yield ctx.choose(
        tr("Use scale {scale}?", scale=f"{scale:.10g}"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="Y",
    )
    if answer == "Y":
        making.settings.scale = scale


# What each option asks.


def _properties(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    """The pattern by its name, or one of the other kinds."""
    document = ctx.document()
    options = (
        Option("?", tr("List them")),
        Option("S", tr("Solid")),
        Option("U", tr("User defined")),
        Option("G", tr("Gradient")),
    )
    patterns = {pattern.name.upper(): pattern for pattern in all_patterns(ctx, document)}
    default = None if settings.pattern is None else settings.pattern.name
    while True:
        typed = yield Prompt(tr("Enter a pattern name"), "text", options, default)
        answer = _option(options, typed)
        if answer == "?":
            for pattern in sorted(patterns.values(), key=lambda each: each.name):
                ctx.message(f"{pattern.name}  {pattern.description}".rstrip())
        elif answer == "S":
            settings.kind = "solid"
            return
        elif answer == "U":
            yield from _lines(ctx, settings)
            return
        elif answer == "G":
            yield from _gradient(ctx, settings)
            return
        elif (chosen := patterns.get(typed.strip().upper())) is not None:
            settings.choose(chosen)
            break
        else:
            ctx.message(tr("There is no pattern called {name}.", name=typed.strip()))
    scale = settings.scale_in(document)
    answer = yield ctx.number(tr("Specify a scale for the pattern"), scale)
    if answer != scale:
        settings.scale = answer
    yield from _angle(ctx, settings, tr("Specify an angle for the pattern"))


def _lines(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    yield from _angle(ctx, settings, tr("Specify an angle for the lines"))
    settings.spacing = yield ctx.number(
        tr("Specify the spacing between the lines"), settings.spacing, measure="length"
    )
    settings.double = yield from _yes(
        ctx, tr("Cross them with others at a right angle?"), settings.double
    )
    settings.kind = "lines"


def _gradient(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    options = [Option(name, name) for name in GRADIENTS]
    settings.gradient = yield ctx.choose(tr("Enter a gradient"), options, settings.gradient)
    first = yield from _color(ctx, tr("First color"), settings.colors[0])
    second = yield from _color(ctx, tr("Second color"), settings.colors[1])
    settings.colors = (first, second)
    yield from _angle(ctx, settings, tr("Specify an angle for the gradient"))
    settings.centered = yield from _yes(ctx, tr("Center it in the area?"), settings.centered)
    settings.kind = "gradient"


def _angle(ctx: CommandContext, settings: HatchSettings, message: str) -> Asking[None]:
    settings.angle = yield ctx.number(message, settings.angle, signed=True, measure="angle")


def _yes(ctx: CommandContext, message: str, default: bool) -> Asking[bool]:
    options = [Option("Y", tr("Yes")), Option("N", tr("No"))]
    answer = yield ctx.choose(message, options, default="Y" if default else "N")
    return bool(answer == "Y")


def _islands(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    """AutoCAD's island detection, and whether texts are left clear."""
    styles: dict[str, Literal["normal", "outer", "ignore"]] = {
        "N": "normal",
        "O": "outer",
        "I": "ignore",
    }
    answer = yield ctx.choose(
        tr("Enter how islands are filled"),
        [Option("N", tr("Normal")), Option("O", tr("Outer")), Option("I", tr("Ignore"))],
        default=next(key for key, style in styles.items() if style == settings.islands),
    )
    settings.islands = styles[answer]
    if settings.islands != "ignore":
        settings.texts = yield from _yes(ctx, tr("Leave texts clear?"), settings.texts)


def _hatch_color(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    current = Option("C", tr("Current color"))
    settings.color = yield from _color(ctx, tr("Color of the hatch"), settings.color, current)


def _background(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    """The color behind the pattern, and its own transparency."""
    none = Option("N", tr("None"))
    settings.background = yield from _color(
        ctx, tr("Color behind the pattern"), settings.background, none
    )
    if settings.background is not None:
        settings.background_transparency = yield from _percent(
            ctx,
            tr("Transparency of the background"),
            settings.background_transparency,
            Option("H", tr("The hatch's")),
        )


def _layer(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    options = (Option("C", tr("Current layer")),)
    names = {layer.name.upper(): layer.name for layer in ctx.document().get_layers()}
    default = settings.layer or "C"
    while True:
        typed = yield Prompt(tr("Enter the layer of the hatch"), "text", options, default)
        if (name := names.get(typed.strip().upper())) is not None:
            settings.layer = name
            return
        if _option(options, typed) == "C":
            settings.layer = None
            return
        ctx.message(tr("There is no layer called {name}.", name=typed.strip()))


def _transparency(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    settings.transparency = yield from _percent(
        ctx,
        tr("Transparency of the hatch"),
        settings.transparency,
        Option("L", tr("The layer's")),
    )


def _gap(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    settings.gap = yield ctx.number(
        tr("Widest gap closed between the ends of the objects"),
        settings.gap,
        zero=True,
        measure="length",
    )


def _separate(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    settings.separate = yield from _yes(ctx, tr("A hatch for each area?"), settings.separate)


def _associative(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    settings.associative = yield from _yes(
        ctx, tr("Follow the objects of the boundary?"), settings.associative
    )


SETTERS = {
    "P": _properties,
    "I": _islands,
    "CO": _hatch_color,
    "B": _background,
    "LA": _layer,
    "T": _transparency,
    "G": _gap,
    "SE": _separate,
    "A": _associative,
}


def _percent(
    ctx: CommandContext, message: str, now: int | None, other: Option
) -> Asking[int | None]:
    """A transparency, 0 to 90, or None for the ``other`` one."""
    while True:
        answer = yield ctx.number(
            message, other.key if now is None else now, zero=True, options=[other]
        )
        if answer == other.key:
            return None
        if answer <= MOST_TRANSPARENCY and answer == int(answer):
            return int(answer)
        ctx.message(tr("Type a whole number from 0 to {most}.", most=MOST_TRANSPARENCY))


def _color(
    ctx: CommandContext, message: str, now: CadColor | None, other: Option | None = None
) -> Asking[Any]:
    """A color typed: its name, its number or its red, green and blue; None
    for the ``other`` option, if there is one."""
    options = () if other is None else (other,)
    default = other.key if now is None and other is not None else now and typed_color(now)
    while True:
        typed = yield Prompt(message, "text", options, default)
        if other is not None and _option(options, typed) == other.key:
            return None
        color = parse_color(typed)
        if color is not None:
            return color
        ctx.message(tr("Type a color's name, its number from 1 to 255, or red,green,blue."))


def parse_color(typed: str) -> CadColor | None:
    """The color ``typed`` is: ByLayer, ByBlock, a name, an index from 1 to
    255 or R,G,B; None if it is none of them."""
    text = typed.strip().upper()
    if text in ("BYLAYER", tr("ByLayer").upper()):
        return CadColor.by_layer()
    if text in ("BYBLOCK", tr("ByBlock").upper()):
        return CadColor.by_block()
    if text in COLOR_NAMES:
        return CadColor.from_index(COLOR_NAMES[text])
    if re.fullmatch(r"[0-9]{1,3}", text) and 1 <= int(text) <= 255:
        return CadColor.from_index(int(text))
    parts = re.fullmatch(r"([0-9]{1,3}),\s*([0-9]{1,3}),\s*([0-9]{1,3})", text)
    if parts and all(int(part) <= 255 for part in parts.groups()):
        red, green, blue = map(int, parts.groups())
        return CadColor.from_rgb(red, green, blue)
    return None


def typed_color(color: CadColor) -> str:
    """``color`` as it would be typed."""
    if color.rgb is not None:
        return "{},{},{}".format(*color.rgb)
    if color.index is not None:
        return str(color.index)
    return "ByBlock" if color.kind == "byblock" else "ByLayer"


def _option(options: Sequence[Option], typed: str) -> str | None:
    """The key of the option typed at a prompt that takes any text."""
    wanted = typed.strip().upper()
    return next((o.key for o in options if wanted in (o.key, o.label.upper())), None)


def all_patterns(ctx: CommandContext, document: CadDocument) -> list[HatchPattern]:
    """Every pattern a hatch can have: those of the drawing, the bundled ones
    and the user's; of two with one name, the user's or the bundled one."""
    own = [] if ctx.ui is None else ctx.ui.own_hatch_patterns()
    drawn = [pattern for pattern, _uses in drawing_patterns(document) if pattern.lines]
    return [*drawn, *bundled_patterns(), *own]


def settings_of(ctx: CommandContext, document: CadDocument) -> HatchSettings:
    """What the last hatch of ``document`` was made with."""
    key = f"HATCH_SETTINGS:{document.id}"
    found = ctx.remembered.get(key)
    if not isinstance(found, HatchSettings):
        first = next(p for p in bundled_patterns() if p.name == FIRST_PATTERN)
        found = ctx.remembered[key] = HatchSettings(pattern=first)
    return found


__all__ = [
    "CORNERS",
    "SETTERS",
    "all_patterns",
    "current_hatch",
    "gradient",
    "hatch",
    "hatch_prompts",
    "hatch_tool",
    "hatch_with",
    "origin_prompt",
    "settings_of",
]
