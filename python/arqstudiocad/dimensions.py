"""DIMLINEAR's, DIMALIGNED's, DIMRADIUS's, DIMDIAMETER's and DIMANGULAR's dimension from
what their prompts gave, one computation shared by the commands and the
viewport's preview (ADR 0059). The dimension itself, its block and its
text, is the core's."""

import math
from dataclasses import dataclass

type Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class DimensionShape:
    """A dimension being placed: its two points and its options so far;
    the cursor gives where its line goes."""

    first: Point
    second: Point
    #: Aligned with its two points (DIMALIGNED), else linear.
    aligned: bool = False
    #: A linear dimension's line direction, radians, when the user fixed
    #: it (Horizontal, Vertical, Rotated); None: horizontal or vertical as
    #: the cursor lies (AutoCAD's).
    rotation: float | None = None
    #: The text instead of the measurement (``<>`` stands for it).
    text: str | None = None
    #: The text's angle, radians, when the user gave one.
    text_angle: float | None = None


@dataclass(frozen=True, slots=True)
class RadialShape:
    """A radius or diameter being placed (ADR 0059 delivery 5b): the arc
    or circle measured and its options so far; the cursor gives where its
    text goes, its arrow where the line from the center toward it meets
    the circle."""

    center: Point
    radius: float
    #: A diameter (DIMDIAMETER), else a radius.
    diameter: bool = False
    #: The text instead of the measurement (``<>`` stands for it).
    text: str | None = None
    #: The text's angle, radians, when the user gave one.
    text_angle: float | None = None


@dataclass(frozen=True, slots=True)
class AngularShape:
    """An angular dimension being placed (ADR 0059 delivery 6b): what it
    measures and its options so far; the cursor gives where its arc goes,
    over the sector that holds it unless the quadrant is fixed."""

    #: Two lines' starts and ends when ``lines``, else the vertex and a
    #: point on each side.
    points: tuple[Point, ...]
    #: By two lines, else by a vertex and two points.
    lines: bool = False
    #: A point in the sector measured, when the user fixed it (Quadrant).
    quadrant: Point | None = None
    #: The text instead of the measurement (``<>`` stands for it).
    text: str | None = None
    #: The text's angle, radians, when the user gave one.
    text_angle: float | None = None


@dataclass(frozen=True, slots=True)
class ChainShape:
    """A baseline or continued dimension being placed (ADR 0059 delivery
    7a): the dimension it comes from and which of its points it shares;
    the cursor gives its new point."""

    base: int
    #: The base's point it shares: 0 its first, 1 its second.
    from_point: int
    #: Continued (DIMCONTINUE), else baseline (DIMBASELINE).
    continued: bool


def rotation(shape: DimensionShape, at: Point) -> float:
    """The direction of ``shape``'s line with its line through ``at``:
    the one fixed, or, for a linear dimension left free, horizontal when
    ``at`` lies more above or below the two points than beside them,
    vertical otherwise (AutoCAD's DIMLINEAR)."""
    if shape.aligned:
        (x1, y1), (x2, y2) = shape.first, shape.second
        return math.atan2(y2 - y1, x2 - x1)
    if shape.rotation is not None:
        return shape.rotation
    (x1, y1), (x2, y2) = shape.first, shape.second
    beside = _outside(at[0], x1, x2)
    above = _outside(at[1], y1, y2)
    if above > beside:
        return 0.0
    if beside > above:
        return math.pi / 2.0
    return 0.0 if abs(x2 - x1) >= abs(y2 - y1) else math.pi / 2.0


def _outside(value: float, a: float, b: float) -> float:
    """How far ``value`` lies outside the range from ``a`` to ``b``."""
    low, high = min(a, b), max(a, b)
    return max(low - value, value - high, 0.0)
