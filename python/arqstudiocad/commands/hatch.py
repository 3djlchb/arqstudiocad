"""HATCH, AutoCAD's (Spanish SOMBREA), by the command line (ADR 0070 D4,
delivery 4a): points picked inside closed areas and closed objects selected
are filled at Enter with a pattern, lines, a gradient or a solid color, in
one undo step.

-HATCH is the same: HATCH gets a tab of its own on the ribbon in delivery
4b. What is set stays for the next hatch of the drawing, until it is closed.
"""

import math
import re
from collections.abc import Generator, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from arqstudiocad.commands import (
    Background,
    CommandContext,
    CommandScript,
    Option,
    Prompt,
)
from arqstudiocad.commands.boundary import objects_in_view
from arqstudiocad.commands.modify import select_objects
from arqstudiocad.core import (
    CadAreaFinder,
    CadBounds2,
    CadColor,
    CadDocument,
    CadHatchArea,
    Point,
    distinct_hatch_areas,
)
from arqstudiocad.hatch_patterns import HatchPattern, bundled_patterns, drawing_patterns
from arqstudiocad.hatch_settings import (
    GRADIENTS,
    MOST_TRANSPARENCY,
    HatchSettings,
    fitting_scale,
)
from arqstudiocad.i18n import tr

type Asking[T] = Generator[Prompt | Background, Any, T]

#: How many objects out of the view an area is looked for among.
MOST_OBJECTS = 20_000

#: The pattern of the first hatch, as in the approved mockup.
FIRST_PATTERN = "PARQUET-HERRINGBONE"

#: AutoCAD's color names, typed in English whatever the language, as in it.
COLOR_NAMES = {"RED": 1, "YELLOW": 2, "GREEN": 3, "CYAN": 4, "BLUE": 5, "MAGENTA": 6, "WHITE": 7}


@dataclass
class _Picks:
    """What is to be filled: each a point with the objects seen when it was
    picked, or the objects selected; and the areas they give."""

    document: CadDocument
    picks: list[tuple[Point | None, tuple[int, ...]]] = field(default_factory=list)
    _finders: dict[tuple[object, ...], CadAreaFinder] = field(default_factory=dict)

    def found(
        self, pick: tuple[Point | None, tuple[int, ...]], settings: HatchSettings
    ) -> tuple[list[CadHatchArea], list[int]]:
        """The areas of a pick, and the objects of it that close none."""
        point, ids = pick
        how = (settings.islands, settings.texts, settings.gap)
        if point is None:
            return self.document.hatch_areas_of(ids, *how)
        finder = self._finders.get((ids, *how))
        if finder is None:
            finder = self._finders[ids, *how] = self.document.hatch_area_finder(ids, *how)
        area = finder.at(point)
        return ([] if area is None else [area]), []

    def areas(self, settings: HatchSettings) -> list[CadHatchArea]:
        """All of them, what two picks fill counted once."""
        found = [area for pick in self.picks for area in self.found(pick, settings)[0]]
        return distinct_hatch_areas(found)


def hatch(ctx: CommandContext) -> CommandScript:
    """HATCH and -HATCH: points and objects until Enter, then the hatches."""
    yield from hatch_with(ctx, None)


def hatch_with(ctx: CommandContext, pattern: HatchPattern | None) -> CommandScript:
    """HATCH, with ``pattern`` when one is given."""
    document = ctx.document()
    settings = _settings(ctx, document)
    if pattern is not None:
        settings.choose(pattern)
    picks = _Picks(document)
    ctx.message(_current(settings, document))
    while True:
        answer = yield ctx.point(
            tr("Pick internal point"), options=_options(bool(picks.picks)), optional=True
        )
        if answer is None:
            break
        if isinstance(answer, tuple):
            _pick(ctx, settings, picks, answer)
        elif answer == "S":
            yield from _select(ctx, settings, picks)
        elif answer == "U":
            if picks.picks:
                picks.picks.pop()
            _tell(ctx, picks.areas(settings), document)
        else:
            yield from _SETTERS[answer](ctx, settings)
            if answer in ("P", "O"):
                ctx.message(_current(settings, document))
            elif answer in ("I", "G") and picks.picks:
                _tell(ctx, picks.areas(settings), document)
    areas = picks.areas(settings)
    if not areas:
        return
    yield from _check_scale(ctx, settings, areas)
    made, changes = document.add_hatches(areas, **settings.arguments(document))
    ctx.session.report(document, changes)
    if len(made) == 1:
        ctx.message(tr("HATCH created 1 hatch"))
    else:
        ctx.message(tr("HATCH created {count} hatches", count=len(made)))


def _options(undo: bool) -> list[Option]:
    options = [
        Option("S", tr("Select objects")),
        Option("P", tr("Properties")),
        Option("I", tr("Islands")),
        Option("O", tr("Origin")),
        Option("CO", tr("Color")),
        Option("B", tr("Background")),
        Option("LA", tr("Layer")),
        Option("T", tr("Transparency")),
        Option("G", tr("Gap tolerance")),
        Option("SE", tr("Separate hatches")),
    ]
    return [*options, Option("U", tr("Undo"))] if undo else options


def _pick(ctx: CommandContext, settings: HatchSettings, picks: _Picks, point: Point) -> None:
    ctx.message(tr("Analyzing the selected data..."))
    pick = _around(ctx, settings, picks, point)
    if pick is None:
        ctx.message(tr("No closed boundary was found around that point."))
        return
    before = sum(area.size for area in picks.areas(settings))
    picks.picks.append(pick)
    areas = picks.areas(settings)
    if math.isclose(sum(area.size for area in areas), before):
        picks.picks.pop()
        ctx.message(tr("That area is filled already."))
        return
    _tell(ctx, areas, picks.document)


def _around(
    ctx: CommandContext, settings: HatchSettings, picks: _Picks, point: Point
) -> tuple[Point, tuple[int, ...]] | None:
    """``point`` with the objects its area is made of; None when nothing
    closed goes round it. They are looked for in the view, as AutoCAD does;
    then farther, as the walls of a room seen from near may all be out of it.
    What the area holds counts whether it is seen or not: a column out of the
    view is an island too."""
    document = picks.document
    looked: tuple[int, ...] | None = None
    for ids in _farther(ctx, document, point):
        if ids == looked:
            continue
        looked = ids
        found, _none = picks.found((point, ids), settings)
        if not found:
            continue
        bounds = CadBounds2(*found[0].bounds)
        inside = document.select_window(bounds, crossing=True)
        if set(inside) <= set(ids):
            return point, ids
        # More objects can only cut it smaller: once is enough.
        ids = tuple(sorted({*ids, *inside}))
        return (point, ids) if picks.found((point, ids), settings)[0] else None
    return None


def _farther(ctx: CommandContext, document: CadDocument, point: Point) -> Iterator[tuple[int, ...]]:
    """The objects in the view; then those around it, a few times as far;
    then all of them, unless they are too many to look in while a click
    waits."""
    seen = objects_in_view(ctx, document)
    yield seen
    view = None if ctx.ui is None else ctx.ui.view(document)
    everything = document.get_bounds()
    if view is None or not view.in_plan or everything is None:
        return
    *_seen_from, height, width = view.frame()
    reach = max(height, width)
    (x, y), whole = point, len(document.select_window(everything, crossing=True))
    while len(seen) < whole:
        reach *= 4
        around = CadBounds2((x - reach, y - reach), (x + reach, y + reach))
        seen = tuple(document.select_window(around, crossing=True))
        if len(seen) > MOST_OBJECTS:
            return
        yield seen


def _select(ctx: CommandContext, settings: HatchSettings, picks: _Picks) -> Asking[None]:
    """The closed objects selected, filled too; the others are reported."""
    document = picks.document
    ctx.session.clear_selection(document)
    ids = yield from select_objects(ctx, document, edits=False)
    ctx.session.clear_selection(document)
    if not ids:
        return
    pick = (None, tuple(ids))
    found, rejected = picks.found(pick, settings)
    if count := len(rejected):
        if count == 1:
            ctx.message(tr("1 open or unsupported object rejected."))
        else:
            ctx.message(tr("{count} open or unsupported objects rejected.", count=count))
    if found:
        picks.picks.append(pick)
        _tell(ctx, picks.areas(settings), document)


def _tell(ctx: CommandContext, areas: Sequence[CadHatchArea], document: CadDocument) -> None:
    """How much is to be filled."""
    metric = document.is_metric()
    # A square metre, or a square foot, in drawing units.
    side = (1000.0 if metric else 304.8) / document.millimetres_per_unit()
    ctx.message(
        tr(
            "Areas: {areas}. Islands: {islands}. Filled: {size} {unit}.",
            areas=len(areas),
            islands=sum(area.islands for area in areas),
            size=f"{sum(area.size for area in areas) / side**2:.2f}",
            unit="m²" if metric else "ft²",
        )
    )


def _current(settings: HatchSettings, document: CadDocument) -> str:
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


def _check_scale(
    ctx: CommandContext, settings: HatchSettings, areas: Sequence[CadHatchArea]
) -> Asking[None]:
    """Offers a scale the pattern is told at, when at its own it is not."""
    document = ctx.document()
    scale = fitting_scale(settings, areas, document)
    if scale is None:
        return
    if scale > settings.scale_in(document):
        ctx.message(tr("At this scale the lines are so close that the hatch looks solid."))
    else:
        ctx.message(tr("At this scale no line of the pattern falls in the area."))
    answer = yield ctx.choose(
        tr("Use scale {scale}?", scale=f"{scale:.10g}"),
        [Option("Y", tr("Yes")), Option("N", tr("No"))],
        default="Y",
    )
    if answer == "Y":
        settings.scale = scale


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
    patterns = {pattern.name.upper(): pattern for pattern in _patterns(ctx, document)}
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


def _origin(ctx: CommandContext, settings: HatchSettings) -> Asking[None]:
    answer = yield ctx.point(
        tr("Specify the point where the pattern starts"),
        options=[Option("D", tr("Drawing's origin"))],
        default="D",
    )
    settings.origin = (0.0, 0.0) if answer == "D" else answer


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


_SETTERS = {
    "P": _properties,
    "I": _islands,
    "O": _origin,
    "CO": _hatch_color,
    "B": _background,
    "LA": _layer,
    "T": _transparency,
    "G": _gap,
    "SE": _separate,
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


def _patterns(ctx: CommandContext, document: CadDocument) -> list[HatchPattern]:
    """Every pattern a hatch can have: those of the drawing, the bundled ones
    and the user's; of two with one name, the user's or the bundled one."""
    own = [] if ctx.ui is None else ctx.ui.own_hatch_patterns()
    drawn = [pattern for pattern, _uses in drawing_patterns(document) if pattern.lines]
    return [*drawn, *bundled_patterns(), *own]


def _settings(ctx: CommandContext, document: CadDocument) -> HatchSettings:
    """What the last hatch of ``document`` was made with."""
    key = f"HATCH_SETTINGS:{document.id}"
    found = ctx.remembered.get(key)
    if not isinstance(found, HatchSettings):
        first = next(p for p in bundled_patterns() if p.name == FIRST_PATTERN)
        found = ctx.remembered[key] = HatchSettings(pattern=first)
    return found


__all__ = ["hatch", "hatch_with"]
