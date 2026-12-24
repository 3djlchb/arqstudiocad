"""Hatch patterns (ADR 0070): what a pattern is, the ones the application
brings, and `.pat` files read and written. Nothing here is a window.

Angles are radians. The bundled patterns are in millimetres: ours, drawn by
``tools/make_patterns.py``, and those others gave to be shared, each author's
in a file of its own (`THIRD_PARTY.md`)."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from arqstudiocad._core import (
    parse_pattern_file,
    pattern_file_text,
    pattern_strokes,
    tiled_pattern_line,
)
from arqstudiocad.core import Point
from arqstudiocad.paths import patterns_dir
from arqstudiocad.product import APP_NAME

MM_PER_INCH = 25.4

type Segment = tuple[Point, Point]
"""A stroke; a dot has both ends on one point."""


@dataclass(frozen=True)
class PatternLine:
    """A family of parallel lines: the first goes through ``base`` at
    ``angle``, and each next one is moved ``along`` it and ``across`` it, to
    its left. ``dashes`` repeat from the base: positive a dash, negative a
    gap, 0 a dot; none is a whole line."""

    angle: float
    base: Point
    along: float
    across: float
    dashes: tuple[float, ...] = ()

    def scaled(self, factor: float) -> "PatternLine":
        """The same family, ``factor`` times as large."""
        return PatternLine(
            self.angle,
            (self.base[0] * factor, self.base[1] * factor),
            self.along * factor,
            self.across * factor,
            tuple(d * factor for d in self.dashes),
        )


@dataclass(frozen=True)
class HatchPattern:
    """A pattern: its name, as a hatch keeps it, what it is, its lines, and
    the author of a bundled one; empty for the user's and a drawing's."""

    name: str
    description: str
    lines: tuple[PatternLine, ...]
    author: str = ""


@dataclass(frozen=True)
class PatternProblem:
    """Something wrong in a `.pat` file: its line, from 1, and what it is:
    ``name``, ``repeated``, ``empty``, ``loose``, ``short``, ``number`` or
    ``spacing``."""

    line: int
    kind: str


def _raw(line: PatternLine) -> tuple[float, Point, float, float, list[float]]:
    return line.angle, line.base, line.along, line.across, list(line.dashes)


def _line(raw: tuple[float, Point, float, float, list[float]]) -> PatternLine:
    angle, base, along, across, dashes = raw
    return PatternLine(angle, base, along, across, tuple(dashes))


def parse_patterns(text: str) -> tuple[list[HatchPattern], list[PatternProblem]]:
    """The patterns of a `.pat` file's text, and what is wrong in it. A
    pattern with something wrong is left out whole."""
    patterns, problems = parse_pattern_file(text)
    return (
        [HatchPattern(name, about, tuple(map(_line, lines))) for name, about, lines in patterns],
        [PatternProblem(line, kind) for line, kind in problems],
    )


def read_patterns(path: Path) -> tuple[list[HatchPattern], list[PatternProblem]]:
    """The patterns of the `.pat` file at ``path``, UTF-8 or, as older
    programs write it, Windows's; ``OSError`` when it cannot be read."""
    contents = path.read_bytes()
    try:
        text = contents.decode("utf-8")
    except UnicodeDecodeError:
        text = contents.decode("cp1252", errors="replace")
    return parse_patterns(text)


def patterns_text(patterns: Iterable[HatchPattern]) -> str:
    """``patterns`` as the text of a `.pat` file."""
    return pattern_file_text([(p.name, p.description, list(map(_raw, p.lines))) for p in patterns])


#: The files of patterns the application brings, in millimetres, with the
#: author of each: those we draw are signed with the product's name.
BUNDLED_FILES = (("patterns.pat", APP_NAME), ("hyslop.pat", "John Hyslop"))


def bundled_patterns(*, metric: bool = True) -> list[HatchPattern]:
    """The patterns the application brings, ours first, in millimetres or,
    for an imperial drawing, the same sizes in inches."""
    patterns: list[HatchPattern] = []
    for name, author in BUNDLED_FILES:
        path = patterns_dir() / name
        found, problems = read_patterns(path)
        if problems:
            raise ValueError(f"{path}: {problems}")
        patterns += [replace(p, author=author) for p in found]
    if metric:
        return patterns
    return [
        replace(p, lines=tuple(line.scaled(1 / MM_PER_INCH) for line in p.lines)) for p in patterns
    ]


def tiled(start: Point, end: Point, width: float, height: float) -> tuple[PatternLine, float]:
    """The family that draws a dash from ``start`` to ``end`` in every tile
    of a ``width`` by ``height`` grid, and the angle it had to be turned by
    to repeat in it. A ``start`` on ``end`` is a dot."""
    raw, turned = tiled_pattern_line(start, end, width, height)
    return _line(raw), turned


def strokes(
    lines: Sequence[PatternLine],
    loops: Sequence[Sequence[tuple[float, float, float]]],
    *,
    scale: float = 1.0,
    rotation: float = 0.0,
    origin: Point = (0.0, 0.0),
    limit: int = 100_000,
) -> list[Segment] | None:
    """The strokes of ``lines`` inside ``loops``, each its vertices as
    ``(x, y, bulge)``; None when there are more than ``limit``."""
    return pattern_strokes(
        list(map(_raw, lines)),
        loops,
        scale=scale,
        rotation=rotation,
        origin=origin,
        limit=limit,
    )
