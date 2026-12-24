"""The hatch HATCH is making (ADR 0070 D4): what is to be filled, the islands
filled too and what the next click is for. The command changes it by its
prompts; the ribbon's tab, by its buttons, and shows it in the drawing before
it is made. Nothing here is a window: those that show it are told by
:attr:`HatchMaking.heard`."""

import math
import time
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from arqstudiocad.commands import CommandContext
from arqstudiocad.commands.boundary import objects_in_view
from arqstudiocad.core import (
    CadAreaFinder,
    CadBounds2,
    CadDocument,
    CadHatchArea,
    CadHatchLook,
    Point,
    distinct_hatch_areas,
)
from arqstudiocad.hatch_settings import HatchSettings, fitting_scale

#: What a click is for: an area, the closed objects, what is taken out, an
#: island filled or left empty, the pattern's origin, or a hatch to match.
type Mode = Literal["points", "objects", "remove", "island", "origin", "match"]
#: Why a pattern is not told at its scale: a smudge, or none of its lines.
type Trouble = Literal["smudge", "empty"]

#: How many objects out of the view an area is looked for among; and in it,
#: under the cursor, before any click.
MOST_OBJECTS, MOST_UNDER_CURSOR = 20_000, 20_000


@dataclass(frozen=True)
class Pick:
    """A point with the objects its area is made of, or the objects
    selected, or the ``areas`` a hatch has; without those that ``left_out``
    are in."""

    point: Point | None
    ids: tuple[int, ...]
    left_out: tuple[Point, ...] = ()
    areas: tuple[CadHatchArea, ...] = ()


class HatchMaking:
    """What HATCH has so far, in ``document``: the current drawing of
    ``ctx`` unless given."""

    #: It is not one of the drawing's, changed
    #: (:class:`~arqstudiocad.commands.hatch_editing.HatchEditing`).
    editing: Literal[False] = False

    def __init__(
        self,
        ctx: CommandContext,
        settings: HatchSettings,
        document: CadDocument | None = None,
    ) -> None:
        self._ctx = ctx
        self.document = ctx.document() if document is None else document
        self.settings = settings
        self.mode: Mode = "points"
        #: Whether the command is asking something else than a click: an
        #: option's value, or the objects.
        self.asking = False
        self.picks: tuple[Pick, ...] = ()
        #: A point in each of the islands filled too.
        self.filled: tuple[Point, ...] = ()
        #: The area under the cursor, not picked yet.
        self.under: CadHatchArea | None = None
        #: Called after every change.
        self.heard: list[Callable[[], None]] = []
        #: How long the last area looked for took to find, in seconds.
        self.cost = 0.0
        self._before: list[tuple[tuple[Pick, ...], tuple[Point, ...]]] = []
        self._finders: dict[tuple[object, ...], CadAreaFinder] = {}
        self._areas: tuple[object, tuple[CadHatchArea, ...]] | None = None
        self._hovered: tuple[object, tuple[CadHatchArea, ...]] | None = None
        self._shown: tuple[object, object, tuple[CadHatchArea, ...]] | None = None

    def changed(self) -> None:
        """Tells those that show it."""
        for tell in tuple(self.heard):
            tell()

    def go(self, mode: Mode) -> None:
        """The next click is for ``mode``."""
        self.mode, self.under = mode, None
        self.changed()

    # What is filled

    def _how(self) -> tuple[Literal["normal", "outer", "ignore"], bool, float]:
        return self.settings.islands, self.settings.texts, self.settings.gap

    def found(self, pick: Pick) -> tuple[list[CadHatchArea], list[int]]:
        """The areas of a pick, and the objects of it that close none."""
        if pick.point is None:
            areas, rejected = list(pick.areas), list[int]()
            if pick.ids:
                areas, rejected = self.document.hatch_areas_of(pick.ids, *self._how())
            out = pick.left_out
            return [a for a in areas if not any(a.fills(p) for p in out)], rejected
        finder = self._finders.get((pick.ids, *self._how()))
        if finder is None:
            finder = self.document.hatch_area_finder(pick.ids, *self._how())
            self._finders[pick.ids, *self._how()] = finder
        area = finder.at(pick.point)
        return ([] if area is None else [area]), []

    def areas(self) -> Sequence[CadHatchArea]:
        """All of them, what two picks fill counted once, with the islands
        filled too."""
        key = (self.picks, self.filled, self._how())
        if self._areas is None or self._areas[0] != key:
            found = [area for pick in self.picks for area in self.found(pick)[0]]
            self._areas = key, tuple(self._whole(distinct_hatch_areas(found)))
        return self._areas[1]

    def _whole(self, areas: list[CadHatchArea]) -> list[CadHatchArea]:
        if not self.filled or not areas:
            return areas
        return distinct_hatch_areas([area.without_islands(self.filled) for area in areas])

    def shown(self) -> Sequence[CadHatchArea]:
        """Those, and the one under the cursor: the same ones until something
        changes."""
        areas, under = self.areas(), self.hovered()
        if not under:
            return areas
        if self._shown is None or self._shown[0] is not areas or self._shown[1] is not under:
            self._shown = areas, under, (*areas, *under)
        return self._shown[2]

    def painted(self) -> Sequence[CadHatchArea]:
        """Those not in the drawing yet, to be seen in it: all."""
        return self.shown()

    def hovered(self) -> tuple[CadHatchArea, ...]:
        """The one under the cursor, with the islands filled too."""
        key = (self.under, self.filled)
        if self._hovered is None or self._hovered[0] != key:
            found = [] if self.under is None else self._whole([self.under])
            self._hovered = key, tuple(found)
        return self._hovered[1]

    def _set(self, picks: tuple[Pick, ...], filled: tuple[Point, ...]) -> None:
        self._before.append((self.picks, self.filled))
        self.picks, self.filled, self.under = picks, filled, None

    def undo(self) -> None:
        """What was last picked, or taken out, is not."""
        if self._before:
            self.picks, self.filled = self._before.pop()
            self.under = None

    @property
    def undoable(self) -> bool:
        return bool(self._before)

    # Clicks

    def pick(self, point: Point) -> Literal["", "nothing", "filled"]:
        """Fills the area around ``point`` too; or why not: there is none, or
        it is filled already."""
        pick = self._around(point, farther=True)
        if pick is None:
            return "nothing"
        before = sum(area.size for area in self.areas())
        self._set((*self.picks, pick), self.filled)
        if math.isclose(sum(area.size for area in self.areas()), before):
            self.undo()
            return "filled"
        return ""

    def select(self, ids: Sequence[int]) -> list[int]:
        """Fills the closed objects of ``ids`` too; those that close none."""
        pick = Pick(None, tuple(ids))
        areas, rejected = self.found(pick)
        if areas:
            self._set((*self.picks, pick), self.filled)
        return rejected

    def island(self, point: Point) -> Literal["", "filled", "empty"]:
        """Fills the island ``point`` is in, or leaves it empty again: what
        was done, or nothing when it is in none."""
        found = [area for pick in self.picks for area in self.found(pick)[0]]
        areas = [area for area in found if _loops(area, point) < len(area.loops)]
        if not areas:
            return ""
        same = {
            other
            for other in self.filled
            for area in areas
            if _loops(area, other, point) == _loops(area, other) == _loops(area, point)
        }
        if same:
            self._set(self.picks, tuple(p for p in self.filled if p not in same))
            return "empty"
        self._set(self.picks, (*self.filled, point))
        return "filled"

    def remove(self, point: Point) -> Literal["", "island", "area"]:
        """Takes out what ``point`` is in: an island, filled with the area
        around it, or a whole area; nothing when it is in none."""
        for area in self.areas():
            if _loops(area, point) < len(area.loops):
                self._set(self.picks, (*self.filled, point))
                return "island"
        kept: list[Pick] = []
        for pick in self.picks:
            areas = self._whole(self.found(pick)[0])
            inside = [area for area in areas if area.fills(point)]
            if len(inside) < len(areas):
                out = (*pick.left_out, point) if inside else pick.left_out
                kept.append(replace(pick, left_out=out))
        if tuple(kept) == self.picks:
            return ""
        self._set(tuple(kept), self.filled)
        return "area"

    def hatch_at(self, point: Point) -> CadHatchLook | None:
        """How the hatch over any other there is made."""
        there = self.document.hatch_at(point)
        return None if there is None else self.document.hatch_look(there)

    # Before a click

    def aim(self, point: Point | None) -> bool:
        """The cursor is at ``point``, or away: finds the area there; whether
        it is another."""
        before = self.under
        if point is None or self.mode != "points" or self.asking:
            self.under = None
        elif (
            before is None or self.settings.islands == "ignore" or not before.fills(point)
        ) and not any(area.fills(point) for area in self.areas()):
            pick = self._around(point, farther=False)
            found = [] if pick is None else self.found(pick)[0]
            self.under = found[0] if found else None
        elif before is not None and not before.fills(point):
            self.under = None
        return not _alike(before, self.under)

    def _around(self, point: Point, *, farther: bool) -> Pick | None:
        """``point`` with the objects its area is made of; None when nothing
        closed goes round it. They are looked for in the view, as AutoCAD
        does; then ``farther``, as the walls of a room seen from near may all
        be out of it. What the area holds counts whether it is seen or not: a
        column out of the view is an island too."""
        started = time.perf_counter()
        try:
            looked: tuple[int, ...] | None = None
            for ids in self._farther(point, farther):
                if ids == looked:
                    continue
                looked = ids
                found, _none = self.found(Pick(point, ids))
                if not found:
                    continue
                bounds = CadBounds2(*found[0].bounds)
                inside = self.document.select_window(bounds, crossing=True)
                if set(inside) <= set(ids):
                    return Pick(point, ids)
                # More objects can only cut it smaller: once is enough.
                pick = Pick(point, tuple(sorted({*ids, *inside})))
                return pick if self.found(pick)[0] else None
            return None
        finally:
            self.cost = time.perf_counter() - started

    def _farther(self, point: Point, farther: bool) -> Iterator[tuple[int, ...]]:
        """The objects in the view; then those around it, a few times as far;
        then all of them, unless they are too many to look in while a click
        waits."""
        document = self.document
        seen = objects_in_view(self._ctx, document)
        if farther or len(seen) <= MOST_UNDER_CURSOR:
            yield seen
        ui = self._ctx.ui
        view = None if ui is None else ui.view(document)
        everything = document.get_bounds()
        if not farther or view is None or not view.in_plan or everything is None:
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

    # How it is

    def totals(self) -> tuple[int, int, float, str]:
        """How many areas and islands it has, how much is filled, and in what
        unit: square metres, or square feet."""
        areas = self.areas()
        size, unit = filled_size(self.document, areas)
        return len(areas), sum(area.islands for area in areas), size, unit

    def look(self, areas: Sequence[CadHatchArea]) -> CadHatchLook:
        """What ``areas`` are filled with."""
        return self.settings.look(self.document, areas)

    def trouble(self) -> tuple[Trouble, float] | None:
        """Why the pattern would not be told in what is shown, and the scale
        at which it would."""
        areas = self.shown()
        scale = fitting_scale(self.settings, areas, self.document)
        if scale is None:
            return None
        larger = scale > self.settings.scale_in(self.document)
        return ("smudge" if larger else "empty"), scale


def filled_size(document: CadDocument, areas: Iterable[CadHatchArea]) -> tuple[float, str]:
    """How much ``areas`` of ``document`` fill, and in what unit: square
    metres, or square feet."""
    metric = document.is_metric()
    side = (1000.0 if metric else 304.8) / document.millimetres_per_unit()
    return sum(area.size for area in areas) / side**2, "m²" if metric else "ft²"


def _loops(area: CadHatchArea, *points: Point) -> int:
    """How many loops ``area`` has with the islands of ``points`` filled."""
    return len(area.without_islands(points).loops)


def _alike(a: CadHatchArea | None, b: CadHatchArea | None) -> bool:
    if a is None or b is None:
        return a is b
    return a is b or (a.bounds == b.bounds and a.size == b.size)


__all__ = ["HatchMaking", "Mode", "Pick", "Trouble"]
