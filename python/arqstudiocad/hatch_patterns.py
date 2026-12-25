"""Hatch patterns (ADR 0070): what a pattern is, the ones the application
brings, and `.pat` files read and written. Nothing here is a window.

Angles are radians. The bundled patterns are in millimetres: ours, drawn by
``tools/make_patterns.py``, and those others gave to be shared, each author's
in a file of its own (`THIRD_PARTY.md`)."""

import math
import re
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from arqstudiocad._core import (
    parse_pattern_file,
    pattern_file_text,
    pattern_strokes,
    tiled_pattern_line,
)
from arqstudiocad.core import CadDocument, Point
from arqstudiocad.paths import patterns_dir
from arqstudiocad.product import APP_NAME

MM_PER_INCH = 25.4

#: The comments that say what a pattern's sizes are, and a file's units.
MODEL, DRAFTING = "%TYPE=MODEL", "%TYPE=DRAFTING"
MILLIMETRES, INCHES = "%UNITS=MM", "%UNITS=INCH"

type Segment = tuple[Point, Point]
"""A stroke; a dot has both ends on one point."""

type RawLine = tuple[float, Point, float, float, list[float]]
"""A :class:`PatternLine` as the core takes it."""

type RawPattern = tuple[str, str, list[str], list[RawLine]]
"""A :class:`HatchPattern` as the core takes it."""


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

    def turned(self, angle: float) -> "PatternLine":
        """The same family turned by ``angle`` around 0,0."""
        (x, y), c, s = self.base, math.cos(angle), math.sin(angle)
        return replace(
            self,
            angle=(self.angle + angle) % math.tau,
            base=(x * c - y * s, x * s + y * c),
        )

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
    """A pattern: its name, as a hatch keeps it, what it is and its lines.

    Its ``author``, when known: the product, for those we draw, or whoever
    signed it in the file (``;By somebody`` under its name). ``group`` is
    the part of a bundled file it is in. ``comments`` are those the file has
    under its name, kept when it is written."""

    name: str
    description: str
    lines: tuple[PatternLine, ...]
    author: str = ""
    group: str = ""
    comments: tuple[str, ...] = ()

    @property
    def real(self) -> bool | None:
        """Whether its sizes are those of the thing itself (True) or those
        it has on paper (False), as Revit's files say it; None if unsaid."""
        if MODEL in self.comments:
            return True
        return False if DRAFTING in self.comments else None

    def scaled(self, factor: float) -> "HatchPattern":
        """The same pattern, ``factor`` times as large."""
        return replace(self, lines=tuple(line.scaled(factor) for line in self.lines))

    def raw(self) -> RawPattern:
        """It as the core takes it."""
        return self.name, self.description, list(self.comments), list(map(_raw, self.lines))


@dataclass(frozen=True)
class PatternProblem:
    """Something wrong in a `.pat` file: its line, from 1, and what it is:
    ``name``, ``repeated``, ``empty``, ``loose``, ``short``, ``number`` or
    ``spacing``; and the pattern it is in, if any."""

    line: int
    kind: str
    pattern: str = ""


def _raw(line: PatternLine) -> RawLine:
    return line.angle, line.base, line.along, line.across, list(line.dashes)


def _line(raw: RawLine) -> PatternLine:
    angle, base, along, across, dashes = raw
    return PatternLine(angle, base, along, across, tuple(dashes))


def parse_patterns(text: str) -> tuple[list[HatchPattern], list[PatternProblem]]:
    """The patterns of a `.pat` file's text, and what is wrong in it. A
    pattern with something wrong is left out whole."""
    patterns, problems = parse_pattern_file(text)
    rows = text.splitlines() if problems else []
    return (
        [
            HatchPattern(
                name, about, tuple(map(_line, lines)), _signed(notes), comments=tuple(notes)
            )
            for name, about, notes, lines in patterns
        ],
        [PatternProblem(line, kind, _header_over(rows, line)) for line, kind in problems],
    )


def _signed(comments: Iterable[str]) -> str:
    """Who ``comments`` say drew the pattern; after a comma, with what."""
    return next((c[3:].split(",")[0].strip() for c in comments if c.lower().startswith("by ")), "")


def _header_over(rows: Sequence[str], line: int) -> str:
    """The name of the pattern the file's ``line`` is in."""
    for row in reversed(rows[:line]):
        if row.lstrip("\ufeff \t").startswith("*"):
            return row.split("*", 1)[1].split(",")[0].strip()
    return ""


def read_patterns(path: Path) -> tuple[list[HatchPattern], list[PatternProblem]]:
    """The patterns of the `.pat` file at ``path``; ``OSError`` when it
    cannot be read."""
    return parse_patterns(file_text(path))


def file_text(path: Path) -> str:
    """The text of the file at ``path``, UTF-8 or, as older programs write
    it, Windows's; ``OSError`` when it cannot be read."""
    contents = path.read_bytes()
    try:
        return contents.decode("utf-8-sig")
    except UnicodeDecodeError:
        return contents.decode("cp1252", errors="replace")


def says_inches(text: str) -> bool:
    """Whether a `.pat` file says its sizes are inches."""
    return re.search(rf"^\s*;\s*{INCHES}", text, re.IGNORECASE | re.MULTILINE) is not None


def patterns_text(patterns: Iterable[HatchPattern]) -> str:
    """``patterns`` as the text of a `.pat` file."""
    return pattern_file_text([pattern.raw() for pattern in patterns])


#: The files of patterns the application brings, in millimetres, with the
#: author of each: those we draw are signed with the product's name.
BUNDLED_FILES = (("patterns.pat", APP_NAME), ("hyslop.pat", "John Hyslop"))
#: Where the patterns of others come from, and their licence: a copy says it.
SOURCES = {"John Hyslop": "drawn for QCAD, GPL-3.0-only"}


def bundled_patterns(*, metric: bool = True) -> list[HatchPattern]:
    """The patterns the application brings, ours first, in millimetres or,
    for an imperial drawing, the same sizes in inches."""
    patterns = _bundled(patterns_dir())
    if metric:
        return list(patterns)
    return [pattern.scaled(1 / MM_PER_INCH) for pattern in patterns]


@lru_cache(maxsize=1)
def _bundled(folder: Path) -> tuple[HatchPattern, ...]:
    """Those of ``folder``, read once."""
    patterns: list[HatchPattern] = []
    for name, author in BUNDLED_FILES:
        path = folder / name
        # `; --- Roofs and walls` starts a part of the file.
        _head, *parts = re.split(r"^; --- (.*)$", file_text(path), flags=re.MULTILINE)
        groups = zip(parts[::2], parts[1::2], strict=True) if parts else [(author, _head)]
        for group, text in groups:
            found, problems = parse_patterns(text)
            if problems:
                raise ValueError(f"{path}: {group}: {problems}")
            patterns += [replace(p, author=author, group=group) for p in found]
    return tuple(patterns)


def drawing_patterns(document: CadDocument) -> list[tuple[HatchPattern, int]]:
    """The patterns of ``document``'s hatches, in millimetres, each with how
    many hatches have it. An imperial drawing has its sizes in inches."""
    return [(drawn_pattern(raw, document), uses) for raw, uses in document.hatch_patterns()]


def drawn_pattern(raw: RawPattern, document: CadDocument) -> HatchPattern:
    """The pattern the core gives for one of ``document``'s hatches, in
    millimetres. An imperial drawing has its sizes in inches."""
    name, about, _notes, lines = raw
    factor = 1.0 if document.is_metric() else MM_PER_INCH
    return HatchPattern(name, about, tuple(_line(line).scaled(factor) for line in lines))


def same_lines(one: HatchPattern, other: HatchPattern) -> bool:
    """Whether they draw the same, but for what a file rounds."""

    def alike(a: PatternLine, b: PatternLine) -> bool:
        sizes = (*a.base, a.along, a.across, *a.dashes), (*b.base, b.along, b.across, *b.dashes)
        near = 1e-6 * max(map(abs, sizes[0]))
        return (
            abs(math.remainder(a.angle - b.angle, math.tau)) < 1e-6
            and len(a.dashes) == len(b.dashes)
            and all(abs(x - y) <= near for x, y in zip(*sizes, strict=True))
        )

    lines = one.lines, other.lines
    return len(one.lines) == len(other.lines) and all(map(alike, *lines))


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


def has_strokes(
    lines: Sequence[PatternLine],
    loops: Sequence[Sequence[tuple[float, float, float]]],
    *,
    scale: float,
    rotation: float,
    origin: Point,
) -> bool:
    """Whether any stroke of ``lines`` falls inside ``loops``."""
    found = pattern_strokes(
        list(map(_raw, lines)), loops, scale=scale, rotation=rotation, origin=origin, limit=1
    )
    # More than the limit, or that one.
    return found is None or bool(found)


def ink(lines: Sequence[PatternLine]) -> float:
    """How much a pattern draws: the length of its strokes in one square
    unit, a dot for about half of its distance to the next."""
    return _ink_and_tile(lines)[0]


def pictured_span(lines: Sequence[PatternLine]) -> float:
    """How much of a pattern a picture of it shows, in its own units, so
    that it is told at a glance: some fifteen of its lines and, at least, more
    than the tile it repeats."""
    ink, tile = _ink_and_tile(lines)
    return max(16 / ink, 1.2 * tile) if ink else 3 * tile


def _ink_and_tile(lines: Sequence[PatternLine]) -> tuple[float, float]:
    """:func:`ink`, and about the size of the tile the pattern repeats."""
    ink, tile = 0.0, 0.0
    for line in lines:
        across = abs(line.across)
        period = sum(map(abs, line.dashes))
        if period == 0:
            ink += 1 / across
            tile = max(tile, across)
            continue
        ink += sum(d for d in line.dashes if d > 0) / period / across
        dots = sum(d == 0 for d in line.dashes)
        ink += 0.6 * math.sqrt(dots / (period * across))
        tile = max(tile, math.sqrt(period * across))
    return ink, tile


def copied(
    pattern: HatchPattern, name: str, description: str, *, angle: float = 0.0, scale: float = 1.0
) -> HatchPattern:
    """A copy of ``pattern`` for the user to keep, turned by ``angle`` and
    ``scale`` times as large. One drawn by somebody else goes on saying who
    drew it, where it comes from and under which licence."""
    comments = pattern.comments
    source = SOURCES.get(pattern.author)
    if source and not any(c.startswith("Based on ") for c in comments):
        comments = (*comments, f"Based on {pattern.name}, {source}")
    author = "" if pattern.author == APP_NAME else pattern.author
    lines = tuple(line.turned(angle).scaled(scale) for line in pattern.lines)
    return HatchPattern(name, description, lines, author, comments=comments)


#: A name typed for a pattern is no longer than this, as AutoCAD's.
LONGEST_NAME = 34


def usable_name(name: str) -> bool:
    """Whether ``name`` can be given to a pattern: letters without accents,
    numbers, hyphens and underscores, which every program reads."""
    return len(name) <= LONGEST_NAME and re.fullmatch(r"[A-Za-z0-9_-]+", name) is not None


def free_name(name: str, taken: Container[str]) -> str:
    """``name``, or it with the first number none of ``taken`` has; these
    in capitals."""
    if name.upper() not in taken:
        return name
    number = 2
    while True:
        ending = f"-{number}"
        tried = name[: LONGEST_NAME - len(ending)] + ending
        if tried.upper() not in taken:
            return tried
        number += 1
