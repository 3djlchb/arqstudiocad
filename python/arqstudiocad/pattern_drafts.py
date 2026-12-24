"""A hatch pattern made from a drawing (ADR 0070 D2): the objects picked and
the tile they are repeated in, and the families of lines they become. Nothing
here is a window.

Everything the pattern has is in millimetres, from the tile's lower left
corner; the corner itself is where it is in the drawing, in its units."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Literal

from arqstudiocad.core import CadDocument, Point
from arqstudiocad.hatch_patterns import PatternLine, tiled

type Stroke = tuple[Point, Point, bool]
"""A line of an object, a dot when both ends are one, and whether it is a
piece of a curve."""

#: A pattern of more families than this is not made: every program that draws
#: it goes through them all for each hatch.
MOST_LINES = 2000
#: A straight line turned less than this, in radians, is not told.
UNSEEN_TURN = 1e-4


@dataclass(frozen=True)
class PatternDraft:
    """What the dialog that makes a pattern from a drawing holds, kept while
    it closes to ``pick`` something in the drawing and opens again."""

    name: str = ""
    description: str = ""
    #: The objects picked, and those of them left out.
    ids: tuple[int, ...] = ()
    out: frozenset[int] = frozenset()
    #: The tile: its lower left corner in the drawing, and its size in
    #: millimetres. None takes the objects' own.
    corner: Point | None = None
    size: tuple[float, float] | None = None
    #: How many lines a whole circle becomes.
    pieces: int = 16
    #: Whether the picture shows the tile.
    tile_shown: bool = True
    pick: Literal["objects", "tile"] | None = None

    def with_tile(self, a: Point, b: Point, millimetres: float) -> "PatternDraft":
        """With the tile between two opposite corners of the drawing, whose
        unit is so many ``millimetres``; itself when they leave none."""
        wide, high = abs(a[0] - b[0]) * millimetres, abs(a[1] - b[1]) * millimetres
        if not (wide > 0 and high > 0):
            return self
        corner = (min(a[0], b[0]), min(a[1], b[1]))
        return replace(self, corner=corner, size=(wide, high))


def strokes_of(
    document: CadDocument, ids: Sequence[int], pieces: int, corner: Point
) -> dict[int, list[Stroke]]:
    """Each object of ``document`` a pattern can be made of, as strokes in
    millimetres from ``corner``; the others are left out."""
    unit, (x, y) = document.millimetres_per_unit(), corner
    return {
        entity: [
            (((ax - x) * unit, (ay - y) * unit), ((bx - x) * unit, (by - y) * unit), curved)
            for (ax, ay), (bx, by), curved in chords
        ]
        for entity, chords in document.chords(ids, pieces)
    }


def box_of(strokes: Iterable[Stroke]) -> tuple[Point, Point] | None:
    """The corners around ``strokes``; None without any."""
    points = [p for a, b, _curved in strokes for p in (a, b)]
    if not points:
        return None
    xs, ys = [x for x, _y in points], [y for _x, y in points]
    return (min(xs), min(ys)), (max(xs), max(ys))


@dataclass(frozen=True)
class Tiling:
    """The families a tile's strokes become; how many straight lines had to
    be turned to repeat in it, and the most any was, in radians."""

    lines: tuple[PatternLine, ...] = ()
    turned: int = 0
    most: float = 0.0
    #: There were too many strokes: none was made.
    too_many: bool = False


def tiling(objects: Mapping[int, Sequence[Stroke]], width: float, height: float) -> Tiling:
    """``objects`` repeated in a ``width`` by ``height`` tile. What is the
    same once repeated, as the two opposite sides of the tile, is there once."""
    if not (width > 0 and height > 0):
        return Tiling()
    seen: dict[tuple[float, ...], tuple[Point, Point, bool]] = {}
    for strokes in objects.values():
        for a, b, curved in strokes:
            seen.setdefault(_place(a, b, width, height), (a, b, curved))
    if len(seen) > MOST_LINES:
        return Tiling(too_many=True)
    lines: list[PatternLine] = []
    turned, most = 0, 0.0
    for a, b, curved in seen.values():
        line, by = _tiled(a, b, width, height)
        lines.append(line)
        if by > UNSEEN_TURN and not curved:
            turned, most = turned + 1, max(most, by)
    return Tiling(tuple(lines), turned, most)


#: Asked again for every stroke each time one thing changes in the dialog.
_tiled = lru_cache(maxsize=4 * MOST_LINES)(tiled)


def _place(a: Point, b: Point, width: float, height: float) -> tuple[float, ...]:
    """The same for the strokes that are one once repeated."""
    small = 1e-6 * min(width, height)
    if (b[0] - a[0], b[1] - a[1]) < (-small, 0) or (abs(b[0] - a[0]) <= small and b[1] < a[1]):
        a, b = b, a
    whole = (round(width / small), round(height / small))
    return (
        round(a[0] / small) % whole[0],
        round(a[1] / small) % whole[1],
        round((b[0] - a[0]) / small),
        round((b[1] - a[1]) / small),
    )
