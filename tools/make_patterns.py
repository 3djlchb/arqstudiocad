"""Draws the hatch patterns shipped with the application (ADR 0070 D1).

    uv run python tools/make_patterns.py [output.pat]

Writes `resources/patterns/patterns.pat` by default. Every pattern is drawn
here, from the size of the thing it stands for or from a plain figure; none
is copied or adapted from another program's file, and none has the name of
another program's pattern (maintainer, 2026-12-23). To add one, draw it
below and run this again.

Sizes are millimetres. Brickwork, floors, roofs and the like are at their
real size; the plain ones and the materials of a section are at the size
they have on paper, to be scaled as the drawing is.

A pattern that repeats a drawing is drawn on a `Tile`: a rectangle whose
points lie on a grid of `STEPS` by `STEPS`, so that every line of it repeats
exactly.
"""

from __future__ import annotations

import math
import random
import sys
from collections.abc import Callable, Iterable
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

from arqstudiocad.hatch_patterns import (
    DRAFTING,
    MILLIMETRES,
    MODEL,
    HatchPattern,
    PatternLine,
    patterns_text,
    tiled,
)
from arqstudiocad.paths import patterns_dir
from arqstudiocad.product import APP_NAME

HEADER = f"""\
; Hatch patterns by {APP_NAME}, in millimetres. All of them are our own
; drawings, made by tools/make_patterns.py: change them there, not here.
; SPDX-License-Identifier: GPL-3.0-or-later
;{MILLIMETRES}

"""

#: The grid of a tile's points; `PatternLine.tiled` repeats what goes up to
#: 48 of them, so any two points of a tile make a line that fits.
STEPS = 48
#: The most values of a line: AutoCAD reads no more dashes than these.
MOST_DASHES = 6

Point = tuple[float, float]


class Tile:
    """A drawing repeated side by side and one above another."""

    def __init__(self, width: float, height: float) -> None:
        self.width, self.height = width, height
        self._segments: list[tuple[Point, Point]] = []

    def snapped(self, p: Point, steps: int = STEPS) -> Point:
        """``p`` on the nearest point of the grid."""

        def near(value: float, size: float) -> float:
            # A hair up, so that halfway goes the same way on every machine.
            return round(value / size * steps + 1e-7) * size / steps

        return near(p[0], self.width), near(p[1], self.height)

    def line(self, *points: Point) -> Tile:
        """Segments from each point to the next. They repeat as they are, or
        this is refused: a drawing that must be turned to fit is wrong."""
        self._segments += pairwise(points)
        return self

    def loose(self, *points: Point, steps: int = STEPS) -> Tile:
        """The same, each point moved to the grid first: for curves and for
        what is drawn by chance. A grid of more ``steps`` is for pieces no
        longer than `STEPS` of them."""
        on_grid = [self.snapped(p, steps) for p in points]
        self._segments += [(a, b) for a, b in pairwise(on_grid) if a != b]
        return self

    def box(self, x: float, y: float, width: float, height: float) -> Tile:
        return self.line((x, y), (x + width, y), (x + width, y + height), (x, y + height), (x, y))

    def dots(self, points: Iterable[Point]) -> Tile:
        self._segments += [(p, p) for p in points]
        return self

    def arc(
        self,
        center: Point,
        radius: float,
        start: float,
        end: float,
        pieces: int = 8,
        steps: int = STEPS,
    ) -> Tile:
        """An arc between two angles in degrees, as short strokes."""
        turn = [math.radians(start + (end - start) * i / pieces) for i in range(pieces + 1)]
        return self.loose(
            *((center[0] + radius * math.cos(a), center[1] + radius * math.sin(a)) for a in turn),
            steps=steps,
        )

    def lines(self) -> list[PatternLine]:
        """The families that draw the tile, those on the same lines as one."""
        found: list[_Family] = []
        for a, b in self._segments:
            line, turned = tiled(a, b, self.width, self.height)
            if turned:
                raise ValueError(f"{a} to {b} does not repeat on {self.width} by {self.height}")
            if not any(family.take(line) for family in found):
                found.append(_Family(line))
        return [line for family in found for line in family.lines()]


class _Family:
    """The dashes that fall on the lines of one family, as where each starts
    and ends along them."""

    def __init__(self, line: PatternLine) -> None:
        self._line = line
        self._period = sum(map(abs, line.dashes))
        self._spans = [(0.0, line.dashes[0] if line.dashes else 0.0)]

    def take(self, other: PatternLine) -> bool:
        """Adds a family that lies on the same lines; False if it does not."""
        ours, period = self._line, self._period
        near = 1e-6 * abs(ours.across)
        turn = (other.angle - ours.angle) / math.pi
        if (
            abs(turn - round(turn)) > 1e-9
            or abs(abs(other.across) - abs(ours.across)) > near
            or (abs(sum(map(abs, other.dashes)) - period) > near)
        ):
            return False
        cos, sin = math.cos(ours.angle), math.sin(ours.angle)
        x, y = other.base[0] - ours.base[0], other.base[1] - ours.base[1]
        along, up = x * cos + y * sin, y * cos - x * sin
        row = round(up / ours.across)
        if abs(up - row * ours.across) > near:
            return False
        if not period:
            return True
        start = along - row * ours.along
        length = other.dashes[0]
        if round(turn) % 2:
            start -= length
        start %= period
        if period - start < near:
            start = 0.0
        self._spans += [(start, start + length)]
        return True

    def lines(self) -> list[PatternLine]:
        line, period = self._line, self._period
        if not period:
            return [line]
        near = 1e-6 * abs(line.across)
        # Spans that touch or lie on one another are one dash.
        joined: list[tuple[float, float]] = []
        for start, end in sorted(self._spans):
            if joined and start <= joined[-1][1] + near:
                joined[-1] = (joined[-1][0], max(joined[-1][1], end))
            else:
                joined.append((start, end))
        while len(joined) > 1 and joined[-1][1] >= joined[0][0] + period - near:
            first = joined.pop(0)
            joined[-1] = (joined[-1][0], max(joined[-1][1], first[1] + period))
        if joined[0][1] - joined[0][0] >= period - near:
            return [PatternLine(line.angle, line.base, line.along, line.across)]
        made = []
        for i in range(0, len(joined), MOST_DASHES // 2):
            part = joined[i : i + MOST_DASHES // 2]
            origin = part[0][0]
            dashes: list[float] = []
            for (start, end), after in zip(
                part, [*(s for s, _ in part[1:]), origin + period], strict=True
            ):
                dashes += [end - start, end - after]
            base = (
                line.base[0] + origin * math.cos(line.angle),
                line.base[1] + origin * math.sin(line.angle),
            )
            made.append(PatternLine(line.angle, base, line.along, line.across, tuple(dashes)))
        return made


def rows(
    angle: float, spacing: float, *dashes: float, at: Point = (0, 0), along: float = 0
) -> PatternLine:
    """Plain parallel lines, ``angle`` in degrees."""
    return PatternLine(math.radians(angle), at, along, spacing, dashes)


def turned(tile: Tile, angle: float) -> list[PatternLine]:
    """The tile turned by ``angle`` degrees."""
    a = math.radians(angle)
    cos, sin = math.cos(a), math.sin(a)
    return [
        PatternLine(
            line.angle + a,
            (line.base[0] * cos - line.base[1] * sin, line.base[0] * sin + line.base[1] * cos),
            line.along,
            line.across,
            line.dashes,
        )
        for line in tile.lines()
    ]


def scattered(tile: Tile, count: int, apart: float, seed: int) -> list[Point]:
    """``count`` points by chance, always the same, no two closer than
    ``apart``, nor to those of the tiles around."""
    chance = random.Random(seed)
    found: list[Point] = []
    for _ in range(20_000):
        p = tile.snapped((chance.random() * tile.width, chance.random() * tile.height))
        if all(
            math.hypot(
                (p[0] - q[0] + tile.width / 2) % tile.width - tile.width / 2,
                (p[1] - q[1] + tile.height / 2) % tile.height - tile.height / 2,
            )
            >= apart
            for q in found
        ):
            found.append(p)
            if len(found) == count:
                return found
    raise ValueError(f"{count} points {apart} apart do not fit")


# --- Plain figures -------------------------------------------------------


def lines_dots_grid() -> Iterable[tuple[str, str, list[PatternLine]]]:
    yield "LINES-45", "Slanted lines, any section", [rows(45, 3)]
    yield "LINES-135", "Slanted lines, the other way", [rows(135, 3)]
    yield "LINES-HORIZONTAL", "Horizontal lines", [rows(0, 3)]
    yield "LINES-VERTICAL", "Vertical lines", [rows(90, 3)]
    yield "LINES-45-PAIRS", "Slanted lines in pairs", [rows(45, 5), rows(45, 5, at=(0, 1.4))]
    yield (
        "LINES-45-DASHED",
        "Slanted dashes, each row between those of the next",
        [rows(45, 2.5, 5, -2, along=3.5)],
    )
    yield (
        "LINES-45-MIXED",
        "Slanted lines, whole and dashed in turn",
        [rows(45, 5), rows(45, 5, 4, -2, at=(0, 2.5 * math.sqrt(2)))],
    )
    yield (
        "LINES-45-DASH-DOT",
        "Slanted lines of dashes and dots",
        [rows(45, 3, 6, -1.5, 0, -1.5, along=4.5)],
    )
    yield "GRID-SQUARE", "Square grid", [rows(0, 4), rows(90, 4)]
    yield "GRID-45", "Square grid on its corner", [rows(45, 4), rows(135, 4)]
    yield "GRID-TRIANGLES", "Triangles", [rows(0, 4), rows(60, 4), rows(120, 4)]
    yield "DOTS-SQUARE", "Dots in rows", [rows(0, 2.5, 0, -2.5)]
    yield (
        "DOTS-STAGGERED",
        "Dots, each row between those of the next",
        [rows(0, 1.5, 0, -3, along=1.5)],
    )
    yield "DASHES", "Dashes, each row between those of the next", [rows(0, 2, 4, -2, along=3)]
    crosses = Tile(8, 8)
    for x, y in ((2, 2), (6, 6)):
        crosses.line((x - 1, y), (x + 1, y)).line((x, y - 1), (x, y + 1))
    yield "CROSSES", "Small crosses", crosses.lines()
    yield "SQUARES", "Separate squares", Tile(6, 6).box(1, 1, 4, 4).lines()
    yield "ZIGZAG-LINES", "Zigzag", Tile(6, 3).line((0, 0), (3, 3), (6, 0)).lines()
    yield (
        "CHEVRONS",
        "Pointed bands",
        [
            *Tile(12, 4).line((0, 0), (6, 6), (12, 0)).lines(),
            rows(90, 6),
        ],
    )
    waves = Tile(12, 4).loose(*((i, math.sin(math.tau * i / 12)) for i in range(13)))
    yield "WAVES", "Waves", waves.lines()
    circles = Tile(8, 8).arc((4, 4), 3, 0, 360, 16)
    yield "CIRCLES-ROWS", "Circles", circles.lines()
    yield (
        "DIAMONDS",
        "Diamonds, taller than wide",
        Tile(4, 8).line((0, 4), (2, 8), (4, 4), (2, 0), (0, 4)).lines(),
    )


# --- Brickwork, blocks and stone: real sizes -----------------------------


def coursed(length: float, height: float, shift: float, courses: int, joint: float = 0) -> Tile:
    """Pieces ``length`` by ``height``, joint included, each course moved
    ``shift`` from the one below. With ``joint`` its two sides are drawn."""
    tile = Tile(length, height * courses)
    for i in range(courses):
        x, y = i * shift % length, i * height
        if joint:
            tile.box(x, y, length - joint, height - joint)
        else:
            tile.line((0, y), (length, y)).line((x, y), (x, y + height))
    return tile


def uneven_courses(
    tile: Tile, columns: int, courses: int, by: float, seed: int
) -> list[list[Point]]:
    """The outlines of stones laid in courses, no two alike: the corners of
    even ones moved by chance, up to ``by`` of their size."""
    chance = random.Random(seed)
    w, h = tile.width / columns, tile.height / courses
    # Along each bed joint, the corners of the stones above and below it.
    joints = [
        [
            (
                (i / 2 + (chance.random() - 0.5) * by) * w,
                (j + (chance.random() - 0.5) * by) * h,
            )
            for i in range(2 * columns)
        ]
        for j in range(courses)
    ]

    def corner(i: int, j: int) -> Point:
        x, y = joints[j % courses][i % (2 * columns)]
        return (
            x + i // (2 * columns) * tile.width,
            y + j // courses * tile.height,
        )

    stones = []
    for j in range(courses):
        for i in range(columns):
            first = 2 * i + j % 2
            stones.append(
                [corner(first + k, j) for k in (0, 1, 2)]
                + [corner(first + k, j + 1) for k in (2, 1, 0)]
            )
    return stones


def smaller(outline: list[Point], by: float) -> list[Point]:
    """``outline``, closed, drawn in towards its middle."""
    x = sum(p[0] for p in outline) / len(outline)
    y = sum(p[1] for p in outline) / len(outline)
    points = [(x + (p[0] - x) * by, y + (p[1] - y) * by) for p in outline]
    return [*points, points[0]]


def hull(points: list[Point]) -> list[Point]:
    """The outline of ``points`` without its hollows."""

    def half(ordered: list[Point]) -> list[Point]:
        found: list[Point] = []
        for p in ordered:
            while len(found) > 1:
                (ax, ay), (bx, by) = found[-2:]
                if (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) > 0:
                    break
                found.pop()
            found.append(p)
        return found[:-1]

    ordered = sorted(points)
    return half(ordered) + half(ordered[::-1])


def pebble(chance: random.Random, center: Point, radius: float, corners: int) -> list[Point]:
    """A closed outline about ``center``, no side like another."""
    start = chance.random() * 360
    points = []
    for k in range(corners):
        a = math.radians(start + 360 * (k + 0.5 * chance.random()) / corners)
        reach = radius * (0.75 + 0.35 * chance.random())
        points.append((center[0] + reach * math.cos(a), center[1] + reach * math.sin(a)))
    points = hull(points)
    return [*points, points[0]]


class Knot(NamedTuple):
    """A knot in wood, twice ``length`` by twice ``height``."""

    x: float
    y: float
    length: float
    height: float

    def out(self, x: float, y: float) -> float:
        """How far from the center, squared: 1 on its edge."""
        return ((x - self.x) / self.length) ** 2 + ((y - self.y) / self.height) ** 2


class Grain:
    """The grain of wood along a tile: lines that wave and go around the
    knots, each of these with its rings. ``low`` and ``height`` are those of
    the board; ``endless`` wood goes on above and below itself."""

    #: The points a line is traced through, before those that say nothing go.
    PIECES = 96

    def __init__(
        self,
        tile: Tile,
        knots: list[Knot],
        wave: float,
        phase: float,
        low: float,
        height: float,
        *,
        endless: bool,
    ) -> None:
        self._tile, self._wave, self._phase = tile, wave, phase
        self._low, self._height = low, height
        above = (-1, 0, 1) if endless else (0,)
        #: The knots and those of the tiles around.
        self._knots = [
            Knot(k.x + i * tile.width, k.y + j * height, k.length, k.height)
            for k in knots
            for i in (-1, 0, 1)
            for j in above
        ]
        for knot in knots:
            for size, sides in ((0.87, 16), (0.54, 12), (0.23, 8)):
                # The rings lean to one end, as a branch does.
                x = knot.x + knot.length * 0.1 * (1 - size)
                turn = [math.tau * (i % sides) / sides for i in range(sides + 1)]
                tile.loose(
                    *(
                        (
                            x + knot.length * size * math.cos(a),
                            knot.y + knot.height * size * math.sin(a),
                        )
                        for a in turn
                    ),
                    steps=6 * STEPS,
                )

    def _level(self, x: float, y: float) -> float:
        """The same all along a line of the grain; more, the higher."""
        turn = math.tau * x / self._tile.width
        level = y + self._wave * math.sin(turn + self._phase)
        up = math.cos(math.tau * (y - self._low) / self._height)
        level += self._wave / 2 * math.sin(2 * turn + 2.1 * self._phase) * up
        for knot in self._knots:
            out = knot.out(x, y)
            level -= (y - knot.y) / max(out, 1) * math.exp(-0.06 * max(0, out - 1))
        return level

    def trace(self, level: float, start: float = 0) -> list[Point]:
        """The line of ``level``, a tile long from ``start``."""
        found = []
        for i in range(self.PIECES + 1):
            x = start + self._tile.width * i / self.PIECES
            low, high = level - self._height / 2, level + self._height / 2
            for _ in range(45):
                middle = (low + high) / 2
                if self._level(x, middle) < level:
                    low = middle
                else:
                    high = middle
            found.append((x, (low + high) / 2))
        return found

    def draw(self, line: list[Point]) -> None:
        """A traced line, stopped at the knots it meets."""
        run: list[Point] = []
        for p in [*line, None]:
            if p and all(knot.out(*p) >= 0.93 for knot in self._knots):
                run.append(p)
                continue
            if len(run) > 4:
                self._put(run)
            run = []

    def _put(self, line: list[Point]) -> None:
        kept = straightened(line, 1.9)
        drawn = kept[:1]
        for a, b in pairwise(kept):
            if b[0] - a[0] > 0.42 * self._tile.width:
                between = [p for p in line if a[0] < p[0] < b[0]]
                drawn.append(between[len(between) // 2])
            drawn.append(b)
        self._tile.loose(*drawn, steps=2 * STEPS)


def straightened(line: list[Point], off: float) -> list[Point]:
    """``line`` without the points it can do without, never more than
    ``off`` from where it was."""
    if len(line) < 3:
        return line
    (ax, ay), (bx, by) = line[0], line[-1]
    away = [
        abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / math.dist(line[0], line[-1])
        for x, y in line[1:-1]
    ]
    worst = away.index(max(away)) + 1
    if away[worst - 1] <= off:
        return [line[0], line[-1]]
    return straightened(line[: worst + 1], off)[:-1] + straightened(line[worst:], off)


def broken(
    chance: random.Random, line: list[Point], first: tuple[int, int], gap: tuple[int, int]
) -> tuple[list[Point], ...]:
    """``line`` in two, apart by some of its points."""
    end = chance.randrange(*first)
    return line[: end + 1], line[end + chance.randrange(*gap) :]


def wood() -> Tile:
    """Wood with its knots, with no joints."""
    tile = Tile(800, 320)
    chance = random.Random(21)
    knots = [Knot(200, 90, 58, 27), Knot(585, 245, 40, 19)]
    grain = Grain(tile, knots, 12, 0.6, 0, 320, endless=True)
    levels = [6]
    while levels[-1] < 316:
        levels.append(levels[-1] + chance.choice((10, 13, 17, 21)))
    for level in levels[:-1]:
        line = grain.trace(level)
        parts = broken(chance, line, (8, 70), (6, 16)) if chance.random() < 0.4 else (line,)
        for part in parts:
            grain.draw(part)
    return tile


def boards() -> Tile:
    """Two rows of boards, 1200 by 150, each with its grain and a knot."""
    tile = Tile(1200, 300)
    chance = random.Random(4)
    for y, knot, phase, x in (
        (0, Knot(420, 82, 60, 22), 0.4, 0),
        (150, Knot(980, 222, 48, 18), 2.4, 600),
    ):
        tile.line((0, y), (1200, y)).line((x, y), (x, y + 150))
        grain = Grain(tile, [knot], 7, phase, y, 150, endless=False)
        for level in (14, 31, 47, 64, 86, 103, 119, 136):
            # Clear of the board's ends and sides.
            line = [p for p in grain.trace(y + level, x)[1:-1] if y + 5 < p[1] < y + 145]
            if chance.random() < 0.55:
                parts = broken(chance, line, (12, 68), (8, 20))
            else:
                parts = (line[chance.randrange(6) : -chance.randrange(1, 8)],)
            for part in parts:
                grain.draw(part)
    return tile


def loose_earth() -> Tile:
    """Short strokes every way, stones and grains."""
    tile = Tile(30, 30)
    chance = random.Random(11)
    places = scattered(tile, 64, 3, 8)
    for center in places[:9]:
        tile.loose(*pebble(chance, center, 1.15, 5), steps=2 * STEPS)
    for x, y in places[9:34]:
        way = math.radians(chance.choice((0, 30, 60, 90, 120, 150)) + chance.uniform(-8, 8))
        along, up = 1.25 * math.cos(way), 1.25 * math.sin(way)
        tile.loose((x - along, y - up), (x + along, y + up), steps=2 * STEPS)
    return tile.dots(tile.snapped(p) for p in places[34:])


def beam_end() -> Tile:
    """The end of a square beam with the heart of its log, rings and cracks."""
    tile = Tile(40, 40)
    tile.line((0, 0), (40, 0)).line((0, 0), (0, 40))
    chance = random.Random(3)
    x, y = 18.5, 21
    radius = 1.2
    while radius < 29:
        sides = int(max(10, min(56, 3.4 * radius)))
        run: list[Point] = []
        for i in range(sides + 2):
            # The last one is outside: it ends the run.
            turn = math.tau * (i % sides) / sides
            wave = 1 + 0.022 * math.sin(2 * turn + 0.8) + 0.0132 * math.sin(3 * turn + 1.6)
            p = (x + radius * wave * math.cos(turn), y + 0.95 * radius * wave * math.sin(turn))
            if i <= sides and 0.4 < p[0] < 39.6 and 0.4 < p[1] < 39.6:
                run.append(p)
                continue
            half = len(run) // 2
            for part in (run[: half + 1], run[half:]):
                if len(part) > 1:
                    tile.loose(*straightened(part, 0.1), steps=6 * STEPS)
            run = []
        radius += chance.choice((2, 2.5, 3.1, 3.6))
    for degrees, start, end in (
        (20, 3, 15),
        (105, 4, 13),
        (165, 2.5, 11),
        (238, 3, 16),
        (310, 5, 12),
    ):
        way = math.radians(degrees)
        tile.loose(
            *(
                (x + out * math.cos(a), y + out * math.sin(a))
                for out, a in ((start, way), ((start + end) / 2, way + 0.05), (end, way))
            ),
            steps=2 * STEPS,
        )
    return tile


class WireLine(NamedTuple):
    """A line along a wire of a chain-link fence, at the hook of a wire with
    the one on its right, which is at (36, 0). Straight on, its two strands
    would meet at ``corner``; the other wire hides it between ``hidden``
    below the hook."""

    corner: float
    radius: float
    pieces: int
    hidden: tuple[float, float]


#: The two sides of the wire, 3.5 thick, and the line along its middle.
WIRE_SIDES = (
    WireLine(43, 3.5 + 1.25 * math.sqrt(2), 6, (4.5, 7)),
    WireLine(38, 3.5 - 1.25 * math.sqrt(2), 4, (2, 4.5)),
)
WIRE_MIDDLE = (WireLine(40.5, 3.5, 6, (3, 6)),)


def chain_link(wire: tuple[WireLine, ...]) -> Tile:
    """Wires that zigzag at 45 degrees, 50 apart, each hooked to the next: in
    front of it above the hook, behind it below. The wire on the right of a
    hook is the one on the left, half a turn around it."""
    tile = Tile(72, 90)

    def near(value: float) -> float:
        return round(4 * value) / 4

    hooks = ((36, 0), (0, 45))
    for side in wire:
        # The side of the wire outside a bend is the one inside the next.
        [other] = [line for line in wire if line.corner == 81 - side.corner]
        bend, far_bend = (near(line.radius / math.sqrt(2)) for line in (side, other))
        middle = 40.5 - 3.5 * math.sqrt(2)
        hook = [(side.corner - bend, bend)]
        for i in range(1, side.pieces):
            turn = math.pi / 4 - math.pi / 2 * i / side.pieces
            hook.append(
                (near(middle + side.radius * math.cos(turn)), near(side.radius * math.sin(turn)))
            )
        hook += [
            (side.corner - bend, -bend),
            (side.corner - side.hidden[0], -side.hidden[0]),
        ]
        for x, y in hooks:
            for way in (1, -1):
                tile.line(*((x + way * (a - 36), y + way * b) for a, b in hook))
            # The strand in front, whole, to the hook above on the left; and
            # the one behind, to the hook below, hidden at both ends.
            left = x - other.corner
            tile.line((x + side.corner - 36 - bend, y + bend), (left + far_bend, y + 45 - far_bend))
            tile.line(
                (x + side.corner - 36 - side.hidden[1], y - side.hidden[1]),
                (left + other.hidden[1], y - 45 + other.hidden[1]),
            )
    return tile


def masonry() -> Iterable[tuple[str, str, list[PatternLine]]]:
    # A brick of 240 by 60 with joints of 10.
    yield "BRICK-RUNNING", "Brick, half bond, 240x60", coursed(250, 70, 125, 2).lines()
    yield (
        "BRICK-RUNNING-JOINTS",
        "Brick, half bond, with its joints",
        coursed(250, 70, 125, 2, 10).lines(),
    )
    yield "BRICK-THIRD", "Brick, third bond", coursed(252, 70, 84, 3).lines()
    yield "BRICK-STACK", "Brick, stack bond", coursed(250, 70, 0, 1).lines()
    english = Tile(250, 140)
    english.line((0, 0), (250, 0)).line((0, 70), (250, 70))
    english.line((0, 0), (0, 70))
    english.line((62.5, 70), (62.5, 140)).line((187.5, 70), (187.5, 140))
    yield "BRICK-ENGLISH", "Brick, English bond", english.lines()
    flemish = Tile(375, 140)
    flemish.line((0, 0), (375, 0)).line((0, 70), (375, 70))
    flemish.line((0, 0), (0, 70)).line((250, 0), (250, 70))
    flemish.line((62.5, 70), (62.5, 140)).line((187.5, 70), (187.5, 140))
    yield "BRICK-FLEMISH", "Brick, Flemish bond", flemish.lines()
    hollow = Tile(320, 160)
    hollow.box(0, 0, 310, 150)
    for x in (10, 110, 210):
        for y in (10, 80):
            hollow.box(x, y, 90, 60)
    yield "BRICK-HOLLOW", "Hollow brick in section", hollow.lines()
    yield "BLOCK-RUNNING", "Block, half bond, 400x200", coursed(400, 200, 200, 2).lines()
    yield (
        "BLOCK-RUNNING-JOINTS",
        "Block, half bond, with its joints",
        coursed(400, 200, 200, 2, 10).lines(),
    )
    yield "BLOCK-STACK", "Block, stack bond", coursed(400, 200, 0, 1).lines()
    ashlar = Tile(900, 600)
    for x, y, w, h in (
        (0, 0, 450, 200), (450, 0, 300, 300), (750, 0, 150, 200), (0, 200, 300, 400),
        (300, 200, 150, 200), (450, 300, 300, 150), (750, 200, 150, 250),
        (300, 400, 150, 200), (450, 450, 450, 150),
    ):  # fmt: skip
        ashlar.box(x, y, w, h)
    yield "STONE-ASHLAR", "Cut stone of several sizes", ashlar.lines()
    tile = Tile(1200, 900)
    for stone in uneven_courses(tile, 3, 4, 0.35, 11):
        tile.loose(*stone, stone[0])
    yield "STONE-RUBBLE", "Rough stone", tile.lines()
    tile = Tile(1200, 900)
    for stone in uneven_courses(tile, 3, 4, 0.28, 5):
        tile.loose(*smaller(stone, 0.9))
    yield "STONE-RUBBLE-JOINTS", "Rough stone with its joints", tile.lines()


# --- Floors and paving: real sizes ---------------------------------------


def herringbone(long: int, side: float) -> Tile:
    """Pieces ``side`` wide and ``long`` times as long, at right angles."""
    tile = Tile(2 * long * side, 2 * long * side)
    for n in range(2 * long):
        tile.box(n * side, n * side, long * side, side)
        tile.box((n + long) * side, (n + 1 - long) * side, side, long * side)
    return tile


def basket(pieces: int, side: float) -> Tile:
    """Squares of ``pieces`` boards, laid one way and the other in turn."""
    size = pieces * side
    tile = Tile(2 * size, 2 * size)
    for i in range(2):
        for j in range(2):
            x, y = i * size, j * size
            tile.box(x, y, size, size)
            for k in range(1, pieces):
                if (i + j) % 2:
                    tile.line((x + k * side, y), (x + k * side, y + size))
                else:
                    tile.line((x, y + k * side), (x + size, y + k * side))
    return tile


def floors() -> Iterable[tuple[str, str, list[PatternLine]]]:
    yield "TILE-300", "Square tile, 300x300", [rows(0, 300), rows(90, 300)]
    yield "TILE-600", "Square tile, 600x600", [rows(0, 600), rows(90, 600)]
    yield (
        "TILE-300-DIAGONAL",
        "Square tile on its corner, 300x300",
        [
            rows(45, 300),
            rows(135, 300),
        ],
    )
    yield "TILE-300-RUNNING", "Square tile, half bond, 300x300", coursed(300, 300, 150, 2).lines()
    yield "TILE-600X300", "Tile, 600x300", [rows(0, 300), rows(90, 600)]
    yield "TILE-600X300-RUNNING", "Tile, third bond, 600x300", coursed(600, 300, 200, 3).lines()
    # A hexagon 200 from side to side: its points lie on rows a quarter of
    # its own height apart.
    side = 200 / math.sqrt(3)
    hexagons = Tile(200, 3 * side)
    hexagons.line((100, 0), (200, side / 2), (200, 1.5 * side), (100, 2 * side))
    hexagons.line((100, 0), (0, side / 2), (0, 1.5 * side), (100, 2 * side))
    hexagons.line((100, 2 * side), (100, 3 * side))
    yield "TILE-HEXAGONS", "Six-sided tile, 200 wide", hexagons.lines()
    octagons = Tile(300, 300)
    octagons.line((90, 0), (210, 0)).line((0, 90), (0, 210))
    octagons.line((210, 0), (300, 90)).line((300, 210), (210, 300))
    octagons.line((90, 300), (0, 210)).line((0, 90), (90, 0))
    yield "TILE-OCTAGONS", "Eight-sided tile with small squares", octagons.lines()
    yield "MOSAIC", "Small square tile, 25x25", [rows(0, 25), rows(90, 25)]
    yield "PARQUET-HERRINGBONE", "Parquet, herringbone, 350x70", turned(herringbone(5, 70), 45)
    yield "PARQUET-BASKET", "Parquet in squares, 350x70", basket(5, 70).lines()
    chevron = Tile(600, 100)
    chevron.line((0, 0), (300, 300), (600, 0)).line((0, 0), (0, 100)).line((300, 0), (300, 100))
    yield "PARQUET-CHEVRON", "Parquet, chevron", chevron.lines()
    yield "PLANKS", "Floorboards, 1200x150", coursed(1200, 150, 400, 3).lines()
    yield "PLANKS-GRAIN", "Floorboards with their grain, 1200x150", boards().lines()
    yield "DECKING", "Open boards, 140 with gaps of 10", [rows(0, 150), rows(0, 150, at=(0, 140))]
    yield "PAVERS-HERRINGBONE", "Paving brick, herringbone, 200x100", herringbone(2, 100).lines()
    yield "PAVERS-BASKET", "Paving brick in squares, 200x100", basket(2, 100).lines()
    tile = Tile(480, 480)
    for stone in uneven_courses(tile, 4, 4, 0.25, 3):
        tile.loose(*smaller(stone, 0.86))
    yield "COBBLES", "Cobblestones", tile.lines()
    lawn = Tile(400, 400)
    for x, y in ((0, 0), (200, 200)):
        lawn.box(x, y, 200, 200).box(x + 50, y + 50, 100, 100)
    for x, y in ((200, 0), (0, 200)):
        lawn.box(x, y, 200, 200)
        lawn.line((x + 50, y + 100), (x + 100, y + 150), (x + 150, y + 100))
        lawn.line((x + 50, y + 100), (x + 100, y + 50), (x + 150, y + 100))
    yield "PAVERS-GRASS", "Open pavers with grass", lawn.lines()
    warning = Tile(50, 50).arc((25, 25), 12, 0, 360, 12)
    yield "TACTILE-DOTS", "Tactile paving that warns", warning.lines()
    guide = Tile(75, 300)
    for bar in (12.5, 37.5):
        guide.line((bar, 12.5), (bar, 287.5))
    yield "TACTILE-BARS", "Tactile paving that guides", guide.lines()
    tile = Tile(200, 200)
    chance = random.Random(8)
    for p in scattered(tile, 14, 38, 8):
        tile.loose(*pebble(chance, p, 9 + 8 * chance.random(), 4))
    yield "TERRAZZO", "Terrazzo", tile.lines()


# --- Roofs and walls: real sizes -----------------------------------------


def roofs() -> Iterable[tuple[str, str, list[PatternLine]]]:
    barrel = Tile(240, 400)
    barrel.line((0, 0), (0, 400)).line((160, 0), (160, 400))
    barrel.arc((80, 0), 80, 180, 360).arc((200, 0), 40, 0, 180)
    yield "ROOF-BARREL", "Curved roof tile", barrel.lines()
    yield "ROOF-PLAIN", "Flat roof tile, half bond, 180x120", coursed(180, 120, 90, 2).lines()
    scales = Tile(200, 200)
    scales.arc((100, 100), 100, 180, 360, 12).arc((0, 200), 100, 180, 360, 12)
    yield "ROOF-SCALES", "Roof tile with a round end", scales.lines()
    shingles = Tile(900, 280)
    shingles.line((0, 0), (900, 0)).line((0, 140), (900, 140))
    for x in (0, 300, 600):
        shingles.line((x, 0), (x, 100)).line((x + 150, 140), (x + 150, 240))
    yield "ROOF-SHINGLES", "Shingles", shingles.lines()
    yield "ROOF-CORRUGATED", "Corrugated sheet", [rows(90, 180), rows(90, 180, at=(60, 0))]
    yield "ROOF-SEAM", "Metal roof with standing seams", [rows(90, 500), rows(90, 500, at=(30, 0))]
    yield "SIDING", "Overlapped boards on a wall", [rows(0, 180), rows(0, 180, at=(0, 15))]
    yield "WOOD-KNOTS", "Wood with its grain and knots", wood().lines()
    yield "FENCE-MESH", "Wire fence", [rows(45, 50), rows(135, 50)]
    yield "FENCE-CHAIN", "Chain-link fence, 50 mesh", chain_link(WIRE_SIDES).lines()
    yield (
        "FENCE-CHAIN-LIGHT",
        "Chain-link fence, 50 mesh, each wire a line",
        (chain_link(WIRE_MIDDLE).lines()),
    )
    thatch = Tile(240, 180)
    chance = random.Random(12)
    for top in scattered(thatch, 34, 20, 12):
        lean, fall = 24 * (chance.random() - 0.5), 45 + 25 * chance.random()
        thatch.loose(top, (top[0] + lean, top[1] - fall))
    yield "ROOF-THATCH", "Thatch", thatch.lines()
    bamboo = Tile(160, 480)
    for i, knots in enumerate(((60, 300), (180, 420))):
        x = 80 * i
        bamboo.line((x, 0), (x, 480))
        for y in knots:
            bamboo.line((x, y), (x + 80, y)).line((x, y + 10), (x + 80, y + 10))
    yield "BAMBOO", "Bamboo canes side by side", bamboo.lines()
    breeze = Tile(200, 200)
    breeze.box(0, 0, 200, 200).box(12.5, 12.5, 175, 175)
    breeze.arc((100, 100), 62.5, 0, 360, 16)
    yield "BREEZE-BLOCK", "Openwork block with a round hole", breeze.lines()


# --- Materials of a section and of the ground: sizes on paper ------------


def materials() -> Iterable[tuple[str, str, list[PatternLine]]]:
    def concrete(seed: int) -> Tile:
        tile = Tile(30, 30)
        chance = random.Random(seed)
        places = scattered(tile, 26, 4, seed)
        for p in places[:7]:
            tile.loose(*pebble(chance, p, 1.6, 3))
        return tile.dots(places[7:])

    yield "CONCRETE", "Concrete", concrete(21).lines()
    yield (
        "CONCRETE-REINFORCED",
        "Reinforced concrete",
        [
            *concrete(21).lines(),
            rows(45, 10),
            rows(45, 10, at=(0, 2)),
        ],
    )
    tile = Tile(12, 12)
    yield "SAND", "Sand", tile.dots(scattered(tile, 26, 1.6, 4)).lines()
    tile = Tile(8, 8)
    yield "MORTAR", "Mortar and plaster", tile.dots(scattered(tile, 30, 0.9, 2)).lines()
    tile = Tile(20, 20)
    chance = random.Random(31)
    for n, p in enumerate(scattered(tile, 17, 4.1, 31)):
        tile.loose(*pebble(chance, p, 1.85 if n < 9 else 1.35, 6))
    yield "PEBBLES", "Gravel", tile.lines()
    earth = Tile(10, 10)
    for i in range(2):
        for j in range(2):
            x, y = 5 * i, 5 * j
            for k in (1, 2.5, 4):
                if (i + j) % 2:
                    earth.line((x + k, y + 0.25), (x + k, y + 4.75))
                else:
                    earth.line((x + 0.25, y + k), (x + 4.75, y + k))
    yield "GROUND", "Natural ground", earth.lines()
    yield "GROUND-FILL", "Filled ground", loose_earth().lines()
    tile = Tile(36, 27)
    for stone in uneven_courses(tile, 3, 3, 0.75, 9):
        tile.loose(*stone, stone[0])
    yield "GROUND-ROCK", "Rock", tile.lines()
    grain = Tile(60, 12)
    for i, (y, by) in enumerate(((1, 0.4), (3, 0.9), (5, 0.5), (7, 1.0), (9, 0.6), (11, 0.3))):
        grain.loose(
            *(
                (x, y + by * math.sin(math.tau * x / 60 + i) + by / 2 * math.sin(math.tau * x / 20))
                for x in range(0, 61, 5)
            )
        )
    yield "WOOD-GRAIN", "Wood, along the grain", grain.lines()
    yield "WOOD-END", "Wood, across the grain", beam_end().lines()
    plywood = Tile(6, 6)
    plywood.line((0, 0), (6, 0)).line((0, 3), (6, 3))
    plywood.line((0, 0), (3, 3)).line((3, 0), (6, 3))
    yield "PLYWOOD", "Plywood", plywood.lines()
    batt = Tile(12, 30)
    batt.line((0, 0), (12, 0)).line((0, 4), (0, 26)).line((6, 4), (6, 26))
    # On this grid the curves start just where the straight pieces end.
    batt.arc((3, 26), 3, 180, 0, 12, steps=5 * STEPS).arc((9, 4), 3, 180, 360, 12, steps=5 * STEPS)
    yield "INSULATION-SOFT", "Soft insulation", batt.lines()
    rigid = Tile(12, 6)
    rigid.line((0, 0), (12, 0)).line((0, 0), (6, 6), (12, 0))
    yield "INSULATION-RIGID", "Rigid insulation", rigid.lines()
    glass = Tile(24, 24)
    for x, y, n in ((3, 5, 7), (6, 5, 4), (15, 16, 6), (12, 16, 3)):
        glass.line((x, y), (x + n, y + n))
    yield "GLASS", "Glass seen from the front", glass.lines()
    tile = Tile(48, 36)
    # Two veins, each going on in the other in the next tile.
    tile.loose((0, 6), (7, 10), (15, 8), (23, 16), (31, 18), (40, 26), (48, 28))
    tile.loose((0, 28), (6, 31), (13, 36), (20, 38), (30, 36), (40, 40), (48, 42))
    for branch in (
        ((23, 16), (26, 11), (35, 7), (42, 6)),
        ((15, 8), (13, 3), (6, 0), (0, -3)),
        ((31, 18), (36, 15), (46, 14)),
        ((13, 36), (12, 30), (17, 24), (16, 20)),
    ):
        tile.loose(*branch)
    yield "MARBLE", "Marble", tile.lines()
    tile = Tile(16, 16)
    chance = random.Random(14)
    for p in scattered(tile, 12, 3.4, 14):
        tile.loose(*pebble(chance, p, 0.6, 3))
    yield "ASPHALT", "Asphalt", tile.dots(scattered(tile, 24, 1.7, 15)).lines()
    clay = Tile(24, 12)
    for x, y, n in (
        (0, 1, 9),
        (12, 1, 6),
        (5, 4, 12),
        (0, 7, 5),
        (9, 7, 11),
        (3, 10, 7),
        (14, 10, 8),
    ):
        clay.line((x, y), (x + n, y)).line((x + n / 2, y), (x + n / 2 + 1, y + 1.5))
    yield "GROUND-CLAY", "Clay", clay.lines()
    plate = Tile(12, 12)
    for x, y in ((3, 3), (9, 9)):
        plate.line((x - 2, y - 2), (x + 2, y + 2))
    for x, y in ((9, 3), (3, 9)):
        plate.line((x - 2, y + 2), (x + 2, y - 2))
    yield "STEEL-CHECKERED", "Checkered steel plate", plate.lines()
    grass = Tile(30, 24)
    for x, y in ((6, 4), (21, 9), (12, 17)):
        for dx, dy in ((-2.5, 2), (-1.25, 3.5), (0, 4), (1.25, 3.5), (2.5, 2)):
            grass.line((x, y), (x + dx, y + dy))
    yield "LAWN", "Grass", grass.lines()
    marsh = Tile(30, 20)
    for x, y in ((8, 4), (23, 14)):
        marsh.line((x - 5, y), (x + 5, y))
        for dx, dy in ((-2.5, 2.5), (0, 3.75), (2.5, 2.5)):
            marsh.line((x, y), (x + dx, y + dy))
    yield "GROUND-WET", "Wet ground", marsh.lines()
    water = Tile(40, 16)
    for x, y, n in (
        (0, 1, 22),
        (26, 1, 8),
        (8, 5, 14),
        (28, 5, 8),
        (18, 9, 20),
        (3, 13, 9),
        (18, 13, 12),
    ):
        water.line((x, y), (x + n, y))
    yield "WATER", "Water", water.lines()
    carpet = Tile(8, 8)
    for x, y in ((1, 1), (5, 5)):
        carpet.line((x, y + 1.5), (x + 1, y), (x + 2, y + 1.5))
    yield "CARPET", "Carpet", carpet.lines()
    weave = Tile(8, 8)
    for i in range(2):
        for j in range(2):
            for strand in (0.5, 1.5, 2.5, 3.5):
                x, y = 4 * i, 4 * j
                if (i + j) % 2:
                    weave.line((x + strand, y + 0.5), (x + strand, y + 3.5))
                else:
                    weave.line((x + 0.5, y + strand), (x + 3.5, y + strand))
    yield "WEAVE", "Woven fibre", weave.lines()


GROUPS: tuple[tuple[str, Callable[[], Iterable[tuple[str, str, list[PatternLine]]]]], ...] = (
    ("Plain figures, sizes on paper", lines_dots_grid),
    ("Brickwork, blocks and stone, real sizes", masonry),
    ("Floors and paving, real sizes", floors),
    ("Roofs and walls, real sizes", roofs),
    ("Materials and ground, sizes on paper", materials),
)


def pattern_text() -> str:
    """The whole file."""
    text = HEADER
    for title, group in GROUPS:
        sizes = (DRAFTING if title.endswith("sizes on paper") else MODEL,)
        patterns = [
            HatchPattern(name, about, tuple(lines), comments=sizes)
            for name, about, lines in group()
        ]
        text += f"; --- {title}\n\n{patterns_text(patterns)}\n"
    return text.rstrip("\n") + "\n"


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else patterns_dir() / "patterns.pat"
    output.write_text(pattern_text(), encoding="utf-8", newline="\n")
    print(f"{output}: {pattern_text().count(chr(10) + '*')} patterns")


if __name__ == "__main__":
    main()
