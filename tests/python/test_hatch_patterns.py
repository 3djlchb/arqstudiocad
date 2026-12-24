"""The hatch patterns the application brings, and `.pat` files (ADR 0070,
delivery 1)."""

import hashlib
import importlib.util
import math
from collections import Counter
from pathlib import Path
from types import ModuleType

import pytest

from arqstudiocad.hatch_patterns import (
    BUNDLED_FILES,
    HatchPattern,
    PatternLine,
    PatternProblem,
    Segment,
    bundled_patterns,
    parse_patterns,
    patterns_text,
    read_patterns,
    strokes,
    tiled,
)
from arqstudiocad.paths import patterns_dir
from arqstudiocad.product import APP_NAME

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "make_patterns.py"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_patterns", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def square(x: float, y: float, side: float) -> list[tuple[float, float, float]]:
    return [(x, y, 0), (x + side, y, 0), (x + side, y + side, 0), (x, y + side, 0)]


def ours() -> list[HatchPattern]:
    """The bundled patterns drawn by us."""
    return [p for p in bundled_patterns() if p.author == APP_NAME]


def numbers(line: PatternLine) -> list[float]:
    return [line.angle, *line.base, line.along, line.across, *line.dashes]


def test_the_bundled_file_is_what_the_tool_draws(tool: ModuleType) -> None:
    drawn, problems = parse_patterns(tool.pattern_text())
    assert problems == []
    kept = ours()
    assert len(kept) > 80
    assert [(p.name, p.description) for p in kept] == [(p.name, p.description) for p in drawn]
    for one, again in zip(kept, drawn, strict=True):
        assert len(one.lines) == len(again.lines), one.name
        for a, b in zip(one.lines, again.lines, strict=True):
            assert numbers(a) == pytest.approx(numbers(b), abs=1e-7), one.name


#: The names of AutoCAD's and QCAD's patterns, but for those with one of
#: `THEIR_BEGINNINGS`. Ours have none of them (maintainer, 2026-12-23).
THEIR_NAMES = frozenset(
    [
        "ANGLE",
        "BARBWIRE",
        "BLOCKS-01",
        "BLOCKS-02",
        "BOX",
        "BOX-OVERLAP",
        "BOXJOIN-01",
        "BOXJOIN-02",
        "BRASS",
        "BRICK",
        "BRSTONE",
        "CIRCLES",
        "CLAY",
        "CORK",
        "CROSS",
        "DASH",
        "DOLMIT",
        "DOTS",
        "EARTH",
        "ESCHER",
        "EXPLOSION",
        "FLEX",
        "GOST_GLASS",
        "GOST_WOOD",
        "GOST_GROUND",
        "GRASS",
        "GRATE",
        "GRAVEL",
        "HATCH-DOTS",
        "HATCH-SQRS",
        "HEX",
        "HEXAGONS",
        "HOLLY",
        "HONEY",
        "HOUND",
        "INSUL",
        "LINE",
        "LOOPLINKS",
        "MAZE-01",
        "MAZE-02",
        "MUDST",
        "NET",
        "NET3",
        "PLAST",
        "PLASTI",
        "REDBACK",
        "SACNCR",
        "SCAFFOLD",
        "SOLID",
        "SQUARE",
        "STARS",
        "STEEL",
        "SWAMP",
        "TRANS",
        "TRI-OVERLAP",
        "TRIANG",
        "WEATHERBOARD",
        "WEAVING",
        "WIRE-FENCE",
        "ZIGZAG",
    ]
)
#: The lines of numbers of `hyslop.pat`, which nobody is to change.
HYSLOP_NUMBERS = "88d738dc164fce0a127e879a2e61e9111b42e2ffa1bbfb1ca485c2a926b38bf6"
THEIR_BEGINNINGS = ("ANSI", "AR-", "ACAD_", "ISO0", "ISO1", "JIS_", "GOST_", "CELTIC", "LATTICE")


def test_the_patterns_of_others_are_as_they_made_them() -> None:
    """John Hyslop's, from QCAD: signed, and with the author's numbers."""
    theirs = [p for p in bundled_patterns() if p.author != APP_NAME]
    assert {p.author for p in theirs} == {"John Hyslop"}
    assert len(theirs) == 28
    text = (ROOT / "resources" / "patterns" / "hyslop.pat").read_text(encoding="utf-8")
    head, *entries = text.split("\n*")
    assert "SPDX-License-Identifier: GPL-3.0-only" in head and "qcad/qcad" in head
    assert len(entries) == 28
    for entry in entries:
        assert "By John Hyslop" in entry.splitlines()[1], entry.splitlines()[0]
    data = "\n".join(line for line in text.splitlines() if line and line[0] not in ";*")
    assert hashlib.sha256(data.encode()).hexdigest() == HYSLOP_NUMBERS
    credits = (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")
    assert "resources/patterns/hyslop.pat" in credits and "John Hyslop" in credits


def test_every_file_of_patterns_is_offered_and_no_name_is_repeated() -> None:
    files = {f.name for f in (ROOT / "resources" / "patterns").glob("*")}
    assert files == {name for name, _ in BUNDLED_FILES}
    names = Counter(p.name for p in bundled_patterns())
    assert [n for n, count in names.items() if count > 1] == []
    # Ours first.
    authors = [p.author != APP_NAME for p in bundled_patterns()]
    assert authors == sorted(authors)


def test_ours_are_signed_with_the_products_name() -> None:
    bundled = {p.name: p.author for p in bundled_patterns(metric=False)}
    text = (ROOT / "resources" / "patterns" / "patterns.pat").read_text(encoding="utf-8")
    names = [line[1:].split(",")[0] for line in text.splitlines() if line.startswith("*")]
    assert len(names) == 93
    assert {bundled[name] for name in names} == {"ArqStudioCAD"}
    assert text.startswith("; Hatch patterns by ArqStudioCAD,")
    # What a file brings has no author until somebody is told to be it.
    assert {p.author for p in parse_patterns(text)[0]} == {""}


def test_none_of_ours_has_the_name_of_anothers() -> None:
    names = [p.name for p in ours()]
    assert not THEIR_NAMES & set(names)
    assert not [n for n in names if n.startswith(THEIR_BEGINNINGS)]


def test_every_pattern_can_be_read_by_autocad() -> None:
    for pattern in bundled_patterns():
        assert pattern.description and pattern.description.isascii(), pattern.name
        # A hatch keeps a name of 34 characters at most.
        assert pattern.name.isascii() and len(pattern.name) <= 34
        for line in pattern.lines:
            assert line.across
            # Six dashes, gaps and dots at most.
            assert len(line.dashes) <= 6, pattern.name


@pytest.mark.parametrize(
    ("name", "knot"), [("WOOD-KNOTS", (200, 90, 58, 27)), ("PLANKS-GRAIN", (420, 82, 60, 22))]
)
def test_the_grain_stops_at_the_knots(name: str, knot: tuple[float, float, float, float]) -> None:
    x, y, half_length, half_height = knot
    [pattern] = [p for p in bundled_patterns() if p.name == name]
    found = strokes(pattern.lines, [square(0, 0, 600)])
    assert found
    inside = [
        stroke
        for stroke in found
        if any(math.hypot((p[0] - x) / half_length, (p[1] - y) / half_height) < 0.8 for p in stroke)
    ]
    # The two inner rings alone, closed: each end is where another starts.
    assert len(inside) == 12 + 8
    ends = Counter((round(p[0], 6), round(p[1], 6)) for stroke in inside for p in stroke)
    assert set(ends.values()) == {2}


def crosses(a: Segment, b: Segment) -> bool:
    """Whether they cross, more than just touching."""

    def side(p: tuple[float, float], line: Segment) -> float:
        (x, y), (u, v) = line
        return ((u - x) * (p[1] - y) - (v - y) * (p[0] - x)) / math.dist(*line)

    return (
        side(a[0], b) * side(a[1], b) < -1e-6
        and side(b[0], a) * side(b[1], a) < -1e-6
        and min(map(abs, (side(a[0], b), side(a[1], b), side(b[0], a), side(b[1], a)))) > 1e-6
    )


@pytest.mark.parametrize(("name", "ends"), [("FENCE-CHAIN", 0), ("FENCE-CHAIN-LIGHT", 4)])
def test_a_wire_behind_another_is_hidden(name: str, ends: int) -> None:
    [pattern] = [p for p in bundled_patterns() if p.name == name]
    found = strokes(pattern.lines, [square(0, -45, 90)])
    assert found and len(found) > 25
    assert not [(a, b) for i, a in enumerate(found) for b in found[:i] if crosses(a, b)]
    # Around one hook, the ends that touch nothing: a wire drawn with its two
    # sides ends on the one in front, one drawn as a line stops short of it.
    near = [p for stroke in found for p in stroke if math.dist(p, (36, 0)) < 12]
    assert near
    loose = [p for p in near if sum(covered(p, [stroke]) for stroke in found) == 1]
    assert len(loose) == ends


def test_the_insulation_is_one_band() -> None:
    [pattern] = [p for p in bundled_patterns() if p.name == "INSULATION-SOFT"]
    found = strokes(pattern.lines, [square(-1, 0.5, 29)])
    assert found
    band = [s for s in found if s[0][1] != s[1][1] or 1 <= s[0][1] < 29]
    ends = Counter((round(p[0], 4), round(p[1], 4)) for stroke in band for p in stroke)
    # Each piece goes on in the next, but at the sides of the square.
    assert {p for p, n in ends.items() if n != 2 and -0.9 < p[0] < 27.9} == set()


def test_a_line_keeps_only_the_points_it_needs(tool: ModuleType) -> None:
    line = [(0, 0), (1, 0.1), (2, 0), (3, 2), (4, 4.1), (5, 6)]
    assert tool.straightened(line, 0.2) == [(0, 0), (2, 0), (5, 6)]
    assert tool.straightened(line, 0.01) == line
    assert tool.straightened(line, 9) == [(0, 0), (5, 6)]


def test_every_pattern_draws_something() -> None:
    for pattern in bundled_patterns():
        found = strokes(pattern.lines, [square(-200, -200, 500)], limit=1_000_000)
        assert found, pattern.name


def length(found: list[Segment]) -> float:
    return sum(math.dist(a, b) for a, b in found)


def covered(point: tuple[float, float], found: list[Segment]) -> bool:
    """Whether a stroke goes through ``point``."""
    for a, b in found:
        whole = math.dist(a, b)
        if abs(math.dist(a, point) + math.dist(point, b) - whole) < 1e-9 * (whole + 1):
            return True
    return False


def test_a_tile_is_drawn_whole_whatever_way_its_lines_go(tool: ModuleType) -> None:
    # Lines that touch, lie on one another, go back or are on one row with
    # others: each part once, in as few families as there are rows.
    tile = tool.Tile(12, 6)
    tile.line((1, 1), (4, 1)).line((6, 1), (4, 1)).line((5, 1), (7, 1)).line((9, 1), (10, 1))
    tile.line((2, 2), (4, 4)).line((8, 4), (6, 2)).line((4, 4), (3, 3))
    tile.line((11, 5), (11, 8)).line((11, 2), (11, 3))
    tile.dots([(3, 5)])
    lines = tile.lines()
    found = strokes(lines, [square(-120, -120, 240)])
    assert found is not None
    parts = [
        ((1, 1), (7, 1)), ((9, 1), (10, 1)), ((2, 2), (4, 4)), ((6, 2), (8, 4)),
        ((11, 5), (11, 8)), ((11, 2), (11, 3)),
    ]  # fmt: skip
    # The area holds 20 by 40 tiles exactly.
    assert length(found) == pytest.approx(800 * sum(math.dist(a, b) for a, b in parts), rel=1e-3)
    for a, b in parts:
        for k in range(9):
            t = (k + 0.5) / 9
            p = (a[0] + (b[0] - a[0]) * t + 24, a[1] + (b[1] - a[1]) * t - 18)
            assert covered(p, found), (a, b)
    assert ((3, 5), (3, 5)) in [
        ((round(a[0], 9), round(a[1], 9)), (round(b[0], 9), round(b[1], 9))) for a, b in found
    ]
    # Horizontal, slanted (two on rows of their own or one), vertical, dot.
    assert len(lines) <= 5


def test_a_line_across_its_whole_tile_is_not_dashed(tool: ModuleType) -> None:
    halves = tool.Tile(8, 4).line((2, 1), (6, 1)).line((6, 1), (10, 1)).lines()
    assert [line.dashes for line in halves] == [()]
    crossed = tool.Tile(8, 8).line((0, 0), (8, 8), (16, 16)).lines()
    assert [line.dashes for line in crossed] == [()]


def test_a_row_of_many_dashes_is_shared_out(tool: ModuleType) -> None:
    tile = tool.Tile(24, 6)
    for x in (0, 5, 10, 15, 20):
        tile.line((x, 1), (x + 2, 1))
    lines = tile.lines()
    assert [len(line.dashes) for line in lines] == [6, 4]
    found = strokes(lines, [square(0, 0, 24)])
    assert found is not None
    assert sorted({round(a[0], 9) for a, _ in found}) == [0, 5, 10, 15, 20]
    assert length(found) == pytest.approx(4 * 10)


def test_a_drawing_that_does_not_fit_its_tile_is_refused(tool: ModuleType) -> None:
    tile = tool.Tile(10, 10).line((0, 0), (1, math.sqrt(2)))
    with pytest.raises(ValueError, match="does not repeat"):
        tile.lines()


def test_a_dash_is_tiled() -> None:
    line, turned = tiled((2, 3), (5, 3), 10, 4)
    assert turned == 0
    assert line == PatternLine(0, (2, 3), 0, 4, (3, -7))
    assert tiled((2, 3), (2, 3), 10, 4)[0].dashes == (0, -10)
    assert tiled((0, 0), (1, math.sqrt(2)), 10, 10)[1] > 0


def test_an_imperial_drawing_has_them_in_inches() -> None:
    for metric, imperial in zip(bundled_patterns(), bundled_patterns(metric=False), strict=True):
        assert metric.name == imperial.name
        for a, b in zip(metric.lines, imperial.lines, strict=True):
            assert a.angle == b.angle
            assert numbers(a)[1:] == pytest.approx([v * 25.4 for v in numbers(b)[1:]])


def test_what_is_wrong_in_a_file_is_told() -> None:
    patterns, problems = parse_patterns("*A, One\n0,0,0,0,2,1,-1\n*B\n0,0,0,0,0\n*C\n")
    assert patterns == [HatchPattern("A", "One", (PatternLine(0, (0, 0), 0, 2, (1, -1)),))]
    assert problems == [PatternProblem(4, "spacing", "B"), PatternProblem(5, "empty", "C")]


def test_patterns_are_written_and_read_back(tmp_path: Path) -> None:
    kept = bundled_patterns()
    file = tmp_path / "again.pat"
    file.write_text(patterns_text(kept), encoding="utf-8")
    again, problems = read_patterns(file)
    assert problems == []
    assert [p.name for p in again] == [p.name for p in kept]
    for a, b in zip(kept, again, strict=True):
        for one, other in zip(a.lines, b.lines, strict=True):
            assert numbers(one) == pytest.approx(numbers(other), abs=1e-9)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
def test_older_files_are_read(tmp_path: Path, encoding: str) -> None:
    file = tmp_path / "old.pat"
    file.write_bytes("*TEJA, Teja española\r\n0,0,0,0,1\r\n".encode(encoding))
    [pattern], problems = read_patterns(file)
    assert pattern.description == "Teja española"
    assert problems == []


def test_strokes_are_placed_and_counted() -> None:
    lines = [PatternLine(0, (0, 1), 0, 4)]
    found = strokes(lines, [square(-1, 0, 10)], scale=2, rotation=math.pi / 2, origin=(10, 0))
    # Turned a quarter: the first 2 to the left of x = 10, the next 8 more.
    assert found is not None
    assert [round(a[0], 9) for a, _ in found] == [8, 0]
    assert strokes([PatternLine(0, (0, 0), 0, 1e-9)], [square(0, 0, 10)]) is None
    assert strokes(lines, []) == []
    assert strokes(lines, [square(0, 0.5, 10)], limit=3) is not None
    assert strokes(lines, [square(0, 0.5, 10)], limit=2) is None


@pytest.mark.parametrize("degrees", [7.5, 45, 133.7])
def test_every_pattern_turns_by_any_angle(degrees: float) -> None:
    turn = math.radians(degrees)
    cos, sin = math.cos(turn), math.sin(turn)
    for pattern in bundled_patterns():
        # A circle, the same once turned; of a radius at which nothing of a
        # pattern lies just on its edge.
        small = max(abs(line.across) for line in pattern.lines) < 45
        radius = 30.3703701 if small else 708.641969
        circle = [[(radius, 0, 1.0), (-radius, 0, 1.0)]]
        straight = strokes(pattern.lines, circle)
        turned = strokes(pattern.lines, circle, rotation=turn)
        assert straight and turned, pattern.name
        assert len(turned) == len(straight), pattern.name
        assert length(turned) == pytest.approx(length(straight), abs=1e-6), pattern.name
        # Where the strokes are, all together, turned as well.
        x, y = (sum(a[i] + b[i] for a, b in straight) for i in (0, 1))
        found = [sum(a[i] + b[i] for a, b in turned) for i in (0, 1)]
        assert found == pytest.approx([x * cos - y * sin, x * sin + y * cos], abs=1e-3), (
            pattern.name
        )


def test_the_installed_application_has_them() -> None:
    spec = (ROOT / "packaging" / "arqstudiocad.spec").read_text(encoding="utf-8")
    assert '"resources" / "patterns"), "resources/patterns"' in spec
    assert patterns_dir() == ROOT / "resources" / "patterns"
