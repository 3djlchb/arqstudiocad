"""How HATCH fills an area (ADR 0070 D4): what its prompts set, kept for the
next hatch of the same drawing, and the scale a pattern is seen well at.
Nothing here is a window."""

import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from arqstudiocad.core import CadColor, CadDocument, CadHatchArea, CadHatchLook, Point
from arqstudiocad.hatch_patterns import MM_PER_INCH, HatchPattern, has_strokes, ink, pictured_span

type HatchKind = Literal["solid", "gradient", "pattern", "lines"]
type Islands = Literal["normal", "outer", "ignore"]
#: Where a pattern starts in the box around what it fills: a corner, by the
#: letters of its sides, or its center.
type Corner = Literal["bl", "br", "tl", "tr", "c"]

#: The gradients there are, by the names AutoCAD's files give them, which are
#: typed too.
GRADIENTS = (
    "LINEAR",
    "CYLINDER",
    "INVCYLINDER",
    "SPHERICAL",
    "INVSPHERICAL",
    "HEMISPHERICAL",
    "INVHEMISPHERICAL",
    "CURVED",
    "INVCURVED",
)
#: The most transparent a hatch is, in percent, as AutoCAD.
MOST_TRANSPARENCY = 90

#: A pattern over this part of the area, seen whole on a screen, is a smudge;
#: the scale offered leaves it this much.
_SMUDGE, _CLEAR = 0.4, 0.1
#: How many pixels the area is seen in, at its longest.
_PIXELS = 1000
#: The height of a dimension's text on paper that the sizes of our patterns
#: go with: the usual ones of a metric and of an imperial style.
_TEXT_MM, _TEXT_INCH = 2.5, 0.18


@dataclass(frozen=True)
class SolidFill:
    """A color to fill with, under a name."""

    name: str
    color: CadColor


@dataclass(frozen=True)
class GradientFill:
    """A gradient to fill with, under a name: its figure, by the name the
    files give it, its colors and how it is turned, in radians."""

    name: str
    figure: str
    colors: tuple[CadColor, CadColor]
    angle: float = 0.0
    centered: bool = True


#: What the hatch manager gives to fill with.
type Filling = HatchPattern | SolidFill | GradientFill


@dataclass
class HatchSettings:
    """What a hatch is made with. None is the current color, layer or
    transparency, no background, and the scale that suits the pattern."""

    kind: HatchKind = "pattern"
    pattern: HatchPattern | None = None
    scale: float | None = None
    #: Radians, of the pattern, the lines or the gradient.
    angle: float = 0.0
    spacing: float = 1.0
    double: bool = False
    gradient: str = "LINEAR"
    colors: tuple[CadColor, CadColor] = field(
        default_factory=lambda: (CadColor.from_rgb(63, 110, 140), CadColor.from_rgb(255, 255, 255))
    )
    centered: bool = True
    color: CadColor | None = None
    layer: str | None = None
    transparency: int | None = None
    background: CadColor | None = None
    #: None: the same as the lines over it.
    background_transparency: int | None = None
    origin: Point | Corner = (0.0, 0.0)
    islands: Islands = "normal"
    texts: bool = True
    gap: float = 0.0
    separate: bool = False
    #: Whether it follows the objects of its boundary (HPASSOC).
    associative: bool = True

    def choose(self, pattern: HatchPattern) -> None:
        """Fills with ``pattern``. The scale typed is kept, as AutoCAD's,
        unless its sizes are of another sort: a brick's own, or a symbol's
        on paper."""
        if self.pattern is not None and self.pattern.real is not pattern.real:
            self.scale = None
        self.kind, self.pattern = "pattern", pattern

    def fill_with(self, filling: Filling) -> None:
        """Fills with ``filling``, whatever its kind."""
        if isinstance(filling, HatchPattern):
            self.choose(filling)
        elif isinstance(filling, SolidFill):
            self.kind, self.color = "solid", filling.color
        else:
            self.kind, self.gradient, self.colors = "gradient", filling.figure, filling.colors
            self.angle, self.centered = filling.angle, filling.centered

    def is_with(self, filling: SolidFill | GradientFill) -> bool:
        """Whether what it has for a hatch of that kind is ``filling``."""
        if isinstance(filling, SolidFill):
            return self.color == filling.color
        return (self.gradient, self.colors, self.centered) == (
            filling.figure,
            filling.colors,
            filling.centered,
        ) and abs(math.remainder(self.angle - filling.angle, math.tau)) < 1e-9

    def scale_in(self, document: CadDocument) -> float:
        """The pattern's scale: the one typed, or the one it starts with."""
        if self.scale is not None:
            return self.scale
        real = self.pattern is not None and self.pattern.real is True
        return starting_scale(document, real=real)

    def origin_in(self, areas: Sequence[CadHatchArea]) -> Point:
        """Where the pattern starts when ``areas`` are filled with it."""
        if not isinstance(self.origin, str):
            return self.origin
        return self._origin_over([area.bounds for area in areas])

    def _origin_over(self, boxes: Sequence[tuple[Point, Point]]) -> Point:
        """Where the pattern starts over ``boxes``, from one corner to the
        opposite one."""
        if not isinstance(self.origin, str):
            return self.origin
        if not boxes:
            return (0.0, 0.0)
        left, bottom = (min(low[n] for low, _high in boxes) for n in (0, 1))
        right, top = (max(high[n] for _low, high in boxes) for n in (0, 1))
        if self.origin == "c":
            return (left + right) / 2, (bottom + top) / 2
        up, side = self.origin
        return (left if side == "l" else right), (bottom if up == "b" else top)

    def match(self, look: CadHatchLook, patterns: Mapping[str, HatchPattern]) -> bool:
        """Takes how another hatch is made, with the one of ``patterns`` of its
        name; False if there is none. Not where its pattern starts, nor
        whether it follows its boundary."""
        if look.pattern is not None:
            pattern = patterns.get(look.pattern[0].upper())
            if pattern is None:
                return False
            self.pattern, self.scale = pattern, look.scale
        elif look.gradient is not None:
            self.gradient, first, second, self.centered = look.gradient
            self.colors = first, second
        elif look.spacing is not None:
            self.spacing, self.double = look.spacing, look.double
        self.kind = look.kind
        if self.kind != "solid":
            self.angle = look.angle
        self.background, self.background_transparency = look.background or (None, None)
        self.color, self.layer, self.transparency = look.color, look.layer, look.transparency
        self.islands = look.islands
        return True

    def look(self, document: CadDocument, areas: Sequence[CadHatchArea]) -> CadHatchLook:
        """What ``CadDocument.add_hatches`` makes ``areas`` with."""
        return self.look_over(document, [area.bounds for area in areas])

    def look_over(
        self, document: CadDocument, boxes: Sequence[tuple[Point, Point]]
    ) -> CadHatchLook:
        """The same, for the areas in ``boxes``."""
        return CadHatchLook(**self._arguments(document, boxes))

    def _arguments(
        self, document: CadDocument, boxes: Sequence[tuple[Point, Point]]
    ) -> dict[str, Any]:
        given: dict[str, Any] = {
            "islands": self.islands,
            "color": self.color,
            "layer": self.layer,
            "transparency": self.transparency,
            "associative": self.associative,
        }
        if self.kind == "solid":
            return given
        given["angle"] = self.angle
        if self.kind == "gradient":
            return given | {"gradient": (self.gradient, *self.colors, self.centered)}
        given["origin"] = self._origin_over(boxes)
        if self.background is not None:
            given["background"] = (self.background, self.background_transparency)
        if self.kind == "lines":
            return given | {"spacing": self.spacing, "double": self.double}
        assert self.pattern is not None
        return given | {
            "pattern": in_document(self.pattern, document).raw(),
            "scale": self.scale_in(document),
        }


def in_document(pattern: HatchPattern, document: CadDocument) -> HatchPattern:
    """``pattern``, in millimetres, as a hatch of ``document`` has it at
    scale 1: in inches when the drawing is imperial, as AutoCAD's."""
    return pattern if document.is_metric() else pattern.scaled(1 / MM_PER_INCH)


def starting_scale(document: CadDocument, *, real: bool) -> float:
    """The scale a pattern starts with: the one that gives a ``real`` one the
    size of the thing itself, or a symbol the size it has on paper at the
    scale the drawing's dimensions are for."""
    metric, unit = document.is_metric(), document.millimetres_per_unit()
    one = (1.0 if metric else MM_PER_INCH) / unit
    if real:
        return one
    style = document.dimension_style_settings(document.current_dimension_style())
    text, overall = style["DIMTXT"], style["DIMSCALE"]
    assert isinstance(text, float) and isinstance(overall, float)
    # 0 is for a style whose size each viewport gives.
    ratio = overall if overall > 0 else 1.0
    # A text of the imperial style, which every drawing has as it came, says
    # nothing of this one.
    if text > 0 and not math.isclose(text, _TEXT_INCH):
        ratio *= text * unit / (_TEXT_MM if metric else _TEXT_INCH * MM_PER_INCH)
    return one * ratio


def fitting_scale(
    settings: HatchSettings, areas: Sequence[CadHatchArea], document: CadDocument
) -> float | None:
    """A scale at which the pattern is told in the largest of ``areas``, when
    at its own it is a smudge or none of its lines falls in it; None when it
    is right as it is. A brick is the size it is, so one of real size is
    only offered that one."""
    pattern = settings.pattern
    if settings.kind != "pattern" or pattern is None or not areas:
        return None
    area = max(areas, key=lambda each: each.size)
    lines = in_document(pattern, document).lines
    (left, bottom), (right, top) = area.bounds
    side, scale = max(right - left, top - bottom), settings.scale_in(document)
    covered = ink(lines) * side / _PIXELS

    def drawn(scale: float) -> bool:
        loops = [vertices for _kind, vertices in area.loops]
        return has_strokes(
            lines, loops, scale=scale, rotation=settings.angle, origin=settings.origin_in(areas)
        )

    if pattern.real:
        own = starting_scale(document, real=True)
        told = covered / scale <= _SMUDGE and drawn(scale)
        return None if told or math.isclose(own, scale) else own
    if covered / scale > _SMUDGE:
        return next(nice for nice in _nice_scales(scale) if covered / nice <= _CLEAR)
    if drawn(scale):
        return None
    span = pictured_span(lines)
    for nice in _nice_scales(scale, down=True):
        if nice * span <= side and drawn(nice):
            return nice
        if nice < scale * 1e-9:
            break
    return None


def _nice_scales(scale: float, *, down: bool = False) -> Iterator[float]:
    """1, 2, 2.5, 5, 10, 20…, as scales are written: those past ``scale``,
    going up or ``down``, without end."""
    steps = (5.0, 2.5, 2.0, 1.0) if down else (1.0, 2.0, 2.5, 5.0)
    power = math.floor(math.log10(scale))
    while True:
        for step in steps:
            # Written and read back: 0.1 and not 0.1 and a hair.
            nice = float(f"{step}e{power}")
            if nice < scale * (1 - 1e-9) if down else nice > scale * (1 + 1e-9):
                yield nice
        power += -1 if down else 1
