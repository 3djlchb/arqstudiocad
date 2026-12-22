"""Dynamic Input (ADR 0062), as AutoCAD's: its settings, and what is typed
in pointer input's fields beside the cursor (delivery 1). No Qt: the
viewport draws the fields and sends their answer to the command line,
which reads it as if it had been typed there (ADR 0062 D4).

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
  The answer is the text the command line would have been given, read by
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
    """``DYNMODE``, ``DYNPICOORDS`` and ``DYNPIFORMAT`` (ADR 0062 D1)."""

    mode: int = DYNMODE_DEFAULT
    #: 0: next points relative; 1: absolute.
    coords: int = 0
    #: 0: next points polar; 1: Cartesian.
    format: int = 0

    def __post_init__(self) -> None:
        low, high = DYNMODE_RANGE
        if not low <= self.mode <= high:
            raise ValueError(f"DYNMODE out of range: {self.mode!r}")
        if self.coords not in (0, 1) or self.format not in (0, 1):
            raise ValueError(f"DYNPICOORDS or DYNPIFORMAT not 0 or 1: {self!r}")

    @property
    def on(self) -> bool:
        """Whether Dynamic Input is on (F12, the status bar's DYN)."""
        return self.mode > 0

    @property
    def pointer(self) -> bool:
        """Whether pointer input is on: on, with its part."""
        return self.on and bool(self.mode & POINTER)

    def switched(self, on: bool) -> "DynamicInput":
        """On or off, as F12: off keeps the parts as a negative value; on
        from 0, every part."""
        if on == self.on:
            return self
        if on:
            return replace(self, mode=-self.mode if self.mode else DYNMODE_DEFAULT)
        return replace(self, mode=-self.mode)

    def with_pointer(self, pointer: bool) -> "DynamicInput":
        """Pointer input's part set or cleared, as the Drafting Settings
        tab's check box; on or off as it was, 0 when no part is left."""
        parts = abs(self.mode)
        parts = parts | POINTER if pointer else parts & ~POINTER
        return replace(self, mode=-parts if self.mode < 0 else parts)


def kinds_of(polar: bool, count: int = 2) -> tuple[FieldKind, ...]:
    """The fields' kinds: distance and angle, or X, Y and Z."""
    if polar:
        return ("distance", "angle")
    cartesian: tuple[FieldKind, ...] = ("x", "y", "z")
    return cartesian[:count]


class PointerInput:
    """Pointer input's fields at one point prompt: what is typed in each,
    which is current, which are locked. ``first``: no last point, so the
    fields are X and Y, absolute."""

    def __init__(self, settings: DynamicInput, first: bool) -> None:
        self.first = first
        self._settings = settings
        self.polar = not first and settings.format == 0
        self.prefix = ""
        self.texts = ["", ""]
        self.locked = [False, False]
        self.index = 0

    @property
    def kinds(self) -> tuple[FieldKind, ...]:
        return kinds_of(self.polar, len(self.texts))

    @property
    def relative(self) -> bool:
        """Whether the point is from the last one: as typed first (``@``,
        or ``#`` and ``*``, absolute), else as ``DYNPICOORDS`` says; never
        the first point."""
        if self.prefix:
            return self.prefix == "@"
        return not self.first and self._settings.coords == 0

    @property
    def typing(self) -> bool:
        """Whether anything is typed: then Enter answers with the fields and
        Tab moves between them."""
        return bool(self.prefix) or any(self.texts)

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
            self.prefix = ch
        elif ch in ",<" and self.index == 0 and self.texts[0]:
            self.locked[0] = True
            self._separate(ch)
        elif ch in ",<":
            self._separate(ch)
        elif ch.isprintable() and not ch.isspace():
            self.texts[self.index] += ch
            self.locked[self.index] = False

    def _separate(self, ch: str) -> None:
        """A comma or ``<``: the next field, of the kind it says."""
        if ch == ",":
            if self.index == 0:
                self.polar = False  # a comma means X, then Y
                self.index = 1
            elif self.index == 1 and not self.polar and len(self.texts) == 2:
                # Z, a third value: dropped on the XY plane, and said.
                self.texts.append("")
                self.locked.append(False)
                self.index = 2
        elif self.index == 0:
            self.polar = True  # a distance, then its angle
            del self.texts[2:], self.locked[2:]
            self.index = 1

    def backspace(self) -> bool:
        """One character less in the current field, or back to the field
        before when it is empty, or the prefix gone; False with nothing
        typed."""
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
        return True

    def tab(self, step: int) -> bool:
        """Tab (``step`` 1) or Shift+Tab (-1) once something is typed: the
        value typed in the current field locked, either way, and the next
        field, or the one before; False with nothing typed, so Tab cycles
        the snaps."""
        if not self.typing:
            return False
        i = self.index
        if self.texts[i]:
            self.locked[i] = True
        self.index = (i + (1 if step > 0 else -1)) % len(self.texts)
        return True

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
        if alone and not self.locked[0]:
            return self.texts[0]
        values = [text or live[i] for i, text in enumerate(self.texts[:2])]
        if self.polar:
            body = f"{values[0]}<{values[1]}"
        else:
            body = ",".join(values + [t for t in self.texts[2:] if t])
        if self.prefix:
            return self.prefix + body
        return "@" + body if self.relative else body


def _cursor_values(
    pointer: PointerInput, point: tuple[float, float], base: tuple[float, float] | None
) -> tuple[float, float]:
    """The cursor in the two fields: X and Y, or the distance and the
    direction in radians, from the last point when relative, else from the
    origin."""
    origin = base if pointer.relative and base is not None else (0.0, 0.0)
    dx, dy = point[0] - origin[0], point[1] - origin[1]
    if pointer.polar:
        return math.hypot(dx, dy), math.atan2(dy, dx) % math.tau
    return dx, dy


def exact_values(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
) -> tuple[str, str]:
    """The cursor's values for the answer, as the command line reads them
    in any units, without their precision's rounding: a snapped point stays
    where it is. A length in drawing units; an angle in decimal degrees
    from ANGBASE in ANGDIR's sense, marked ``d``."""
    first, second = _cursor_values(pointer, point, base)
    if not pointer.polar:
        return repr(first), repr(second)
    turn = units.angle_base - second if units.clockwise else second - units.angle_base
    return repr(first), f"{math.degrees(turn % math.tau)!r}d"


def live_values(
    pointer: PointerInput,
    point: tuple[float, float],
    base: tuple[float, float] | None,
    units: CadUnits,
) -> tuple[str, str]:
    """The cursor's values as the two fields show them, in the drawing's
    units and precision (ADR 0053): X and Y, or the distance and the
    angle's direction, from the last point when relative, else from the
    origin."""
    first, second = _cursor_values(pointer, point, base)
    if pointer.polar:
        return units.length_text(first), units.angle_text(second)
    return units.length_text(first), units.length_text(second)
