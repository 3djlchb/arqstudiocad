"""Dynamic Input (ADR 0062), as AutoCAD's: its settings, and what is typed
in the fields beside the cursor (pointer input, delivery 1) or on the
rubber band (dimensional input, delivery 2). No Qt: the viewport draws the
fields and sends their answer to the command line, which reads it as if it
had been typed there (ADR 0062 D4).

- **The settings** are AutoCAD's system variables, the user's, kept with
  the application's settings, not in the drawing (D1): ``DYNMODE`` (0
  off; 1 pointer input; 2 dimensional input; 3 both, at first; a negative
  value is off but remembers which parts were on, as F12 leaves it),
  ``DYNPICOORDS`` (0 relative next points, at first; 1 absolute) and
  ``DYNPIFORMAT`` (0 polar next points, at first; 1 Cartesian).
- **The fields** (D2): the first point is X and Y; a next point is a
  distance and an angle, or X and Y, as ``DYNPIFORMAT`` says, relative or
  absolute as ``DYNPICOORDS`` says. A comma moves to the next field (Y,
  then Z, a third value), and in polar fields turns them Cartesian; ``<``
  moves to the angle, and in Cartesian fields turns them polar. ``#``,
  ``@`` or ``*`` typed first makes the point absolute, relative or world.
  Tab, once something is typed, locks the field and moves to the next;
  Shift+Tab goes back. A comma or ``<`` locks the value before it too.
  A field left untyped takes the cursor's value, exact, not as shown.
  One value alone is sent as typed, as AutoCAD's: a distance toward the
  cursor, or an option's key that starts with a number (CIRCLE's 3P).
- **Dimensional input** (D3): with a rubber band, the fields are its
  length and its angle, always from the last point; at a distance prompt
  the length alone, at an angle prompt the angle alone. Between two points
  the angle is AutoCAD's, 0 to 180 from ANGBASE's axis, on the side the
  cursor is on (maintainer, 2026-12-22); one typed negative or over 180 is
  the full direction, as on the command line. A comma, ``<`` or a prefix
  leaves them for pointer input's.
- **A locked value** holds the cursor: the length round the last point,
  the angle along its line, an X or a Y (:func:`held_point`).
- **The answer** is the text the command line would have been given, read by
  the same parser (:func:`arqstudiocad.points.parse_point`).
"""

import math
from dataclasses import dataclass, replace
from typing import Literal

from arqstudiocad.core import CadUnits

#: DYNMODE's parts, its bits.
POINTER = 1
DIMENSIONAL = 2
#: DYNMODE's range, and its value at first: both parts on.
DYNMODE_RANGE = (-3, 3)
DYNMODE_DEFAULT = 3
#: TOOLTIPSIZE's and TOOLTIPTRANSPARENCY's ranges.
TOOLTIP_SIZES = (-3, 6)
TOOLTIP_TRANSPARENCIES = (0, 100)

#: What a field holds.
type FieldKind = Literal["x", "y", "z", "distance", "angle"]
#: The keys that start typing into the fields with nothing typed yet: a
#: number, its sign or point, or a prefix. Anything else (an option's
#: key, a snap's) goes to the command line, as before.
STARTS = frozenset("0123456789.-+#@*")
#: The prefixes: absolute, relative, world.
PREFIXES = frozenset("#@*")


@dataclass(frozen=True)
class DynamicInput:
    """``DYNMODE``, ``DYNPICOORDS``, ``DYNPIFORMAT`` and ``DYNPROMPT``
    (ADR 0062 D1), and how the tooltips look: ``TOOLTIPSIZE``,
    ``TOOLTIPTRANSPARENCY`` and ``DYNTOOLTIPS`` (delivery 3)."""

    mode: int = DYNMODE_DEFAULT
    #: 0: next points relative; 1: absolute.
    coords: int = 0
    #: 0: next points polar; 1: Cartesian.
    format: int = 0
    #: 1: the command's prompt beside the cursor, while Dynamic Input is on.
    prompt: int = 1
    #: What the size and the transparency are for: 0, Dynamic Input's
    #: tooltips; 1, the snaps' and the tracking's too.
    tooltips: int = 1
    #: Points larger, or smaller, than the interface's text.
    size: int = 0
    #: Of the tooltips' background, percent: 0, opaque.
    transparency: int = 0

    def __post_init__(self) -> None:
        low, high = DYNMODE_RANGE
        if not low <= self.mode <= high:
            raise ValueError(f"DYNMODE out of range: {self.mode!r}")
        if self.coords not in (0, 1) or self.format not in (0, 1):
            raise ValueError(f"DYNPICOORDS or DYNPIFORMAT not 0 or 1: {self!r}")
        if self.prompt not in (0, 1) or self.tooltips not in (0, 1):
            raise ValueError(f"DYNPROMPT or DYNTOOLTIPS not 0 or 1: {self!r}")
        if not TOOLTIP_SIZES[0] <= self.size <= TOOLTIP_SIZES[1]:
            raise ValueError(f"TOOLTIPSIZE out of range: {self.size!r}")
        if not TOOLTIP_TRANSPARENCIES[0] <= self.transparency <= TOOLTIP_TRANSPARENCIES[1]:
            raise ValueError(f"TOOLTIPTRANSPARENCY out of range: {self.transparency!r}")

    @property
    def on(self) -> bool:
        """Whether Dynamic Input is on (F12, the status bar's DYN)."""
        return self.mode > 0

    @property
    def pointer(self) -> bool:
        """Whether pointer input is on: on, with its part."""
        return self.on and bool(self.mode & POINTER)

    @property
    def dimensional(self) -> bool:
        """Whether dimensional input is on: on, with its part."""
        return self.on and bool(self.mode & DIMENSIONAL)

    @property
    def prompts(self) -> bool:
        """Whether the prompt shows beside the cursor: ``DYNPROMPT``, while
        Dynamic Input is on."""
        return self.on and bool(self.prompt)

    def switched(self, on: bool) -> "DynamicInput":
        """On or off, as F12: off keeps the parts as a negative value; on
        from 0, every part."""
        if on == self.on:
            return self
        if on:
            return replace(self, mode=-self.mode if self.mode else DYNMODE_DEFAULT)
        return replace(self, mode=-self.mode)

    def with_part(self, part: int, on: bool) -> "DynamicInput":
        """``POINTER`` or ``DIMENSIONAL`` set or cleared, as the Drafting
        Settings tab's check boxes; on or off as it was, 0 when no part is
        left."""
        parts = abs(self.mode)
        parts = parts | part if on else parts & ~part
        return replace(self, mode=-parts if self.mode < 0 else parts)


#: What a prompt's point says: itself, its distance from the last point (a
#: radius) or its direction from it (a rotation).
type Measure = Literal["point", "distance", "angle"]
#: Dimensional input's fields for each.
DIMENSIONS: dict[Measure, tuple[FieldKind, ...]] = {
    "point": ("distance", "angle"),
    "distance": ("distance",),
    "angle": ("angle",),
}


def kinds_of(polar: bool, count: int = 2) -> tuple[FieldKind, ...]:
    """The fields' kinds: distance and angle, or X, Y and Z."""
    if polar:
        return ("distance", "angle")
    cartesian: tuple[FieldKind, ...] = ("x", "y", "z")
    return cartesian[:count]


class PointerInput:
    """The fields at one point prompt: what is typed in each, which is
    current, which are locked. ``first``: no last point, so the fields are
    X and Y, absolute. ``band``: a rubber band joins the last point to the
    cursor, so dimensional input has where to go, if it is on; ``measures``
    what the prompt takes from the point, and ``turn``, at an angle prompt,
    what its zero is turned by from ANGBASE, in radians."""

    def __init__(
        self,
        settings: DynamicInput,
        first: bool,
        *,
        band: bool = False,
        measures: Measure = "point",
        turn: float = 0.0,
    ) -> None:
        self.first = first
        self._settings = settings
        self.turn = turn
        #: Dimensional input's fields here; none where it has no place.
        self._dimensions: tuple[FieldKind, ...] = (
            DIMENSIONS[measures] if settings.dimensional and band and not first else ()
        )
        #: Whether the fields are dimensional input's now.
        self.dimension = bool(self._dimensions)
        self.polar = self.dimension or self._polar_format
        self.prefix = ""
        count = len(self._dimensions) or 2
        self.texts = [""] * count
        self.locked = [False] * count
        self.index = 0

    @property
    def _polar_format(self) -> bool:
        return not self.first and self._settings.format == 0

    @property
    def kinds(self) -> tuple[FieldKind, ...]:
        if self.dimension:
            return self._dimensions
        return kinds_of(self.polar, len(self.texts))

    @property
    def relative(self) -> bool:
        """Whether the point is from the last one: always on the rubber
        band; as typed first (``@``, or ``#`` and ``*``, absolute), else as
        ``DYNPICOORDS`` says; never the first point."""
        if self.dimension:
            return True
        if self.prefix:
            return self.prefix == "@"
        return not self.first and self._settings.coords == 0

    @property
    def typing(self) -> bool:
        """Whether anything is typed: then Enter answers with the fields and
        Tab moves between them."""
        return bool(self.prefix) or any(self.texts)

    def text_of(self, kind: FieldKind, locked: bool = False) -> str:
        """What is typed in the ``kind`` field, if there is one; only once
        locked, with ``locked``."""
        if kind not in self.kinds:
            return ""
        i = self.kinds.index(kind)
        return self.texts[i] if self.locked[i] or not locked else ""

    def type(self, text: str) -> bool:
        """A key's text typed: False when nothing is typed yet and it does
        not start a point, so the command line takes it."""
        if not text:
            return False
        if not self.typing and text[0] not in STARTS:
            return False
        for ch in text:
            self._type(ch)
        return True

    def _type(self, ch: str) -> None:
        if ch in PREFIXES and not self.typing:
            self._leave_dimension()
            self.prefix = ch
            self.index = 0
        elif ch in ",<":
            if self.index == 0:
                self._leave_dimension()
                self.locked[0] = bool(self.texts[0])
            self._separate(ch)
        elif ch.isprintable() and not ch.isspace():
            self.texts[self.index] += ch
            self.locked[self.index] = False

    def _leave_dimension(self) -> None:
        """From the rubber band's fields to pointer input's two, keeping
        what is typed in the first."""
        if self.dimension:
            self.dimension = False
            self.polar = self._polar_format
            self.texts = [self.texts[0], ""]
            self.locked = [self.locked[0], False]

    def _separate(self, ch: str) -> None:
        """A comma or ``<``: the next field, of the kind it says."""
        if self.index == 0:
            polar = ch == "<"  # a distance, then its angle; else X, then Y
            if polar != self.polar:
                self.polar = polar
                self.texts[1:], self.locked[1:] = [""], [False]
            self.index = 1
        elif ch == "," and self.index == 1 and not self.polar and len(self.texts) == 2:
            # Z, a third value: dropped on the XY plane, and said.
            self.texts.append("")
            self.locked.append(False)
            self.index = 2

    def backspace(self) -> bool:
        """One character less in the current field, or back to the field
        before when it is empty, or the prefix gone; with nothing left,
        dimensional input's fields again. False with nothing typed."""
        if not self.typing:
            return False
        i = self.index
        if self.texts[i]:
            self.texts[i] = self.texts[i][:-1]
            self.locked[i] = False
        elif i > 0:
            if i == 2:
                del self.texts[2:], self.locked[2:]
            self.index = i - 1
        else:
            self.prefix = ""
        if self._dimensions and not self.dimension and not self.typing:
            count = len(self._dimensions)
            self.dimension = self.polar = True
            self.texts, self.locked, self.index = [""] * count, [False] * count, 0
        return True

    def tab(self, step: int) -> bool:
        """Tab (``step`` 1) or Shift+Tab (-1) once something is typed: the
        value typed in the current field locked, either way, and the next
        field, or the one before; False with nothing typed, so Tab cycles
        the snaps."""
        if not self.typing:
            return False
        if self.texts[self.index]:
            self.locked[self.index] = True
        self.move(step)
        return True

    def move(self, step: int) -> None:
        """The next field, or the one before, current."""
        self.index = (self.index + step) % len(self.texts)

    def answer(self, live: tuple[str, ...]) -> str:
        """The text the command line is given for the fields: a field left
        untyped takes ``live``, the cursor's value in it
        (:func:`exact_values`). One value typed alone is sent as it is, as
        AutoCAD ignores the second field then: the command line reads it as
        a distance toward the cursor, a radius, an angle or an option's key
        (3P); but one locked, by Tab, a comma or ``<``, keeps the other
        field's value, as shown."""
        if self.prefix and not any(self.texts):
            return self.prefix
        typed = [t for t in self.texts if t]
        alone = not self.prefix and typed == [self.texts[0]]
        if alone and (len(self.texts) == 1 or not self.locked[0]):
            return self.texts[0]
        if self.dimension:
            # The angle's side is the cursor's: ``live`` has it worked out.
            return f"@{self.texts[0] or live[0]}<{live[1]}"
        values = [text or live[i] for i, text in enumerate(self.texts[:2])]
        if self.polar:
            body = f"{values[0]}<{values[1]}"
        else:
            body = ",".join(values + [t for t in self.texts[2:] if t])
        if self.prefix:
            return self.prefix + body
        return "@" + body if self.relative else body


def _typed_direction(
    pointer: PointerInput, text: str, cursor: tuple[float, float], units: CadUnits
) -> float | None:
    """The direction, from East, of the angle ``text`` typed; None if it is
    not one. On the rubber band between two points, 0 to 180 is on the side
    of ANGBASE's axis the cursor (from the last point) is on."""
    if pointer.dimension and "distance" in pointer.kinds:
        size = units.parse_angle(text, direction=False)
        if size is not None and 0.0 <= size <= math.pi + 1e-12:
            side = math.remainder(math.atan2(cursor[1], cursor[0]) - units.angle_base, math.tau)
            return units.angle_base + (size if side >= 0.0 else -size)
    direction = units.parse_angle(text)
    return None if direction is None else direction + pointer.turn


def _measured(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
    cursor: tuple[float, float] | None,
    locked: bool = False,
) -> tuple[float, float]:
    """X and Y, or the distance and the direction in radians, from the last
    point when relative, else from the origin: what is typed (once
    ``locked``, with it), else ``point``'s. With an angle typed, the
    distance is ``cursor``'s along it, without ORTHO or tracking, which
    the angle overrides."""
    origin = base if pointer.relative and base is not None else (0.0, 0.0)
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    if not pointer.polar:
        x = units.parse_length(pointer.text_of("x", locked) or "?")
        y = units.parse_length(pointer.text_of("y", locked) or "?")
        return dx if x is None else x, dy if y is None else y
    distance, direction = math.hypot(dx, dy), math.atan2(dy, dx)
    angle = pointer.text_of("angle", locked)
    if angle:
        free = point if cursor is None else cursor
        cx, cy = free[0] - origin[0], free[1] - origin[1]
        turned = _typed_direction(pointer, angle, (cx, cy), units)
        if turned is not None:
            direction = turned
            distance = abs(cx * math.cos(turned) + cy * math.sin(turned))
    length = units.parse_length(pointer.text_of("distance", locked) or "?")
    return distance if length is None else length, direction % math.tau


def held_point(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
    cursor: tuple[float, float] | None = None,
) -> tuple[float, float]:
    """Where the locked values hold the cursor: ``point`` itself with none
    locked. ``cursor`` is it without ORTHO or tracking."""
    if not any(pointer.locked):
        return point
    first, second = _measured(pointer, point, base, units, cursor, locked=True)
    origin = base if pointer.relative and base is not None else (0.0, 0.0)
    if pointer.polar:
        first, second = first * math.cos(second), first * math.sin(second)
    held = (origin[0] + first, origin[1] + second)
    return held if all(map(math.isfinite, held)) else point


def _plain(value: float) -> str:
    """``value`` as text the command line reads back the same, without the
    last digits only rounding leaves (90, not 90.00000000000001)."""
    short = round(value, 9)
    text = repr(short if abs(short - value) <= 4 * math.ulp(value) else value)
    return text.removesuffix(".0")


def exact_values(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
    cursor: tuple[float, float] | None = None,
) -> tuple[str, str]:
    """The values for the answer, as the command line reads them in any
    units, without their precision's rounding: a snapped point stays where
    it is. A length in drawing units; an angle in decimal degrees from
    ANGBASE in ANGDIR's sense, marked ``d``. On the rubber band the angle
    typed, as typed when it says the direction by itself."""
    first, second = _measured(pointer, point, base, units, cursor)
    if not pointer.polar:
        return _plain(first), _plain(second)
    typed = pointer.text_of("angle")
    if pointer.dimension and typed:
        read = units.parse_angle(typed)
        # Not an angle: the command line says so.
        if read is None or abs(math.remainder(read - second, math.tau)) < 1e-12:
            return _plain(first), typed
    turn = units.angle_base - second if units.clockwise else second - units.angle_base
    return _plain(first), f"{_plain(math.degrees(turn % math.tau))}d"


def live_values(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
    cursor: tuple[float, float] | None = None,
) -> tuple[str, ...]:
    """The values as the fields show them, one for each but Z, in the
    drawing's units and precision (ADR 0053): X and Y, or the distance and
    the angle, from the last point when relative, else from the origin. On
    the rubber band between two points, the angle without its side."""
    first, second = _measured(pointer, point, base, units, cursor)
    if not pointer.polar:
        return units.length_text(first), units.length_text(second)
    if not pointer.dimension:
        return units.length_text(first), units.angle_text(second)
    if pointer.kinds == ("distance",):
        return (units.length_text(first),)
    if pointer.kinds == ("angle",):
        return (units.angle_text(second - pointer.turn),)
    size = abs(math.remainder(second - units.angle_base, math.tau))
    return units.length_text(first), units.angle_text(size, direction=False)


def angle_sweep(pointer: PointerInput, direction: float, units: CadUnits) -> tuple[float, float]:
    """The arc the angle's field measures, radians from East: where it
    starts, ANGBASE's axis turned as the prompt says, and how far it goes
    round to ``direction``: the short way between two points; at an angle
    prompt, ANGDIR's sense all the way."""
    start = units.angle_base + pointer.turn
    if "distance" in pointer.kinds:
        return start, math.remainder(direction - start, math.tau)
    if units.clockwise:
        return start, -((start - direction) % math.tau)
    return start, (direction - start) % math.tau
