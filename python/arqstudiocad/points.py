"""Typing points as AutoCAD reads them (ADR 0016 D6), and ORTHO.

Angles are in degrees here, the boundary where people type them (ADR 0010);
counterclockwise from the X axis.

- ``x,y``: absolute; ``#x,y`` too, as AutoCAD's Dynamic Input marks it;
- ``@dx,dy``: relative to the last point; ``@`` alone is the last point;
- ``@distance<angle``: relative polar;
- ``distance<angle``: absolute polar (from the origin), ``#`` allowed;
- ``*`` before the coordinates (``*x,y``, ``@*dx,dy``): in the world
  coordinate system, the only one there is until a UCS;
- a lone ``distance``: that far from the last point toward the cursor
  (direct distance entry).

On the XY plane a Z typed as ``x,y,z`` is dropped; :func:`dropped_z` says
when one was, so the command line can say so.

No Qt here: the command window and the viewport both use it.
"""

import math

from arqstudiocad.core import CadUnits
from arqstudiocad.i18n import tr

type Point = tuple[float, float]

#: None: no object snap for the next point, whatever the running snaps.
NO_SNAP = "NON"

#: The object snaps by AutoCAD's key, as the core names them, in the order
#: AutoCAD lists them.
SNAP_KEYS: tuple[str, ...] = (
    "END",
    "MID",
    "CEN",
    "GCE",
    "NOD",
    "QUA",
    "INT",
    "EXT",
    "INS",
    "PER",
    "TAN",
    "NEA",
    "APP",
    "PAR",
)

#: The snaps object snap tracking finds, from what the cursor acquired
#: (:mod:`arqstudiocad.tracking`), not the core: Extension and Parallel.
TRACKING_SNAPS: frozenset[str] = frozenset({"EXT", "PAR"})

#: The snaps a 3D view finds, by their points in space (ID), and None:
#: Apparent intersection there is where two seem to cross as seen.
SPATIAL_SNAPS: frozenset[str] = frozenset(
    {"END", "MID", "CEN", "GCE", "NOD", "QUA", "INS", "APP", NO_SNAP}
)

#: Point input made of more than one point, as AutoCAD's: From (a base
#: point, then an offset from it) and Mid Between 2 Points, by the keys
#: typed for them.
POINT_HELPERS: dict[str, str] = {"FROM": "FROM", "FRO": "FROM", "M2P": "M2P", "MTP": "M2P"}

#: The running snaps on by default (ADR 0016 D5).
DEFAULT_SNAPS: frozenset[str] = frozenset({"END", "MID", "CEN", "INT"})


class PointSyntaxError(ValueError):
    """What was typed is not a point; the message says why, translated."""


def snap_key(text: str) -> str | None:
    """The snap key typed (``end``, ``MID``…), if it is one; ``NON`` (or
    ``NONE``) for no snap."""
    key = text.strip().upper()
    if key in (NO_SNAP, "NONE"):
        return NO_SNAP
    return key if key in SNAP_KEYS else None


def point_helper_key(text: str) -> str | None:
    """``FROM`` or ``M2P`` when that is what was typed (``fro``, ``mtp``…)."""
    return POINT_HELPERS.get(text.strip().upper())


def parse_point(
    text: str,
    last: Point | None = None,
    toward: Point | None = None,
    units: CadUnits | None = None,
) -> Point:
    """The point ``text`` names. ``last`` is the last point (for ``@`` and a
    lone distance), ``toward`` where the cursor is (for a lone distance).
    Lengths and the angle after ``<`` are read in the drawing's ``units``
    (ADR 0053 D5): feet and inches, degrees, minutes and seconds, a
    bearing; the angle is a direction, from ANGBASE in ANGDIR's sense.
    Without ``units``, AutoCAD's metric defaults: decimals and degrees."""
    units = units or CadUnits()
    s = text.strip().replace(" ", "")
    if not s:
        raise PointSyntaxError(tr("Enter a point."))
    relative = s.startswith("@")
    absolute = s.startswith("#")
    if relative or absolute:
        if relative and last is None:
            raise PointSyntaxError(tr("There is no last point."))
        s = s[1:]
        if relative and not s:
            assert last is not None
            return last
    # World coordinates: the coordinates typed, there being no UCS yet.
    world = s.startswith("*")
    s = s.removeprefix("*")
    if (absolute or world) and "," not in s and "<" not in s:
        raise PointSyntaxError(tr("After # or *, type x,y or distance<angle."))
    base = last if relative and last is not None else (0.0, 0.0)
    if "<" in s:
        distance_text, angle_text = s.split("<", 1)
        if angle_text.startswith("<"):
            # Their meaning waits to be checked against AutoCAD
            # (maintainer, 2026-12-13).
            raise PointSyntaxError(tr("The angle overrides << and <<< are not available yet."))
        distance = _length(distance_text, units)
        radians = units.parse_angle(angle_text)
        if radians is None:
            raise PointSyntaxError(tr("{text} is not an angle.", text=angle_text or "?"))
        return _finite(
            (base[0] + distance * math.cos(radians), base[1] + distance * math.sin(radians))
        )
    if "," in s:
        parts = s.split(",")
        if len(parts) not in (2, 3):
            raise PointSyntaxError(tr("A point is x,y."))
        x, y = _length(parts[0], units), _length(parts[1], units)
        return _finite((base[0] + x, base[1] + y))
    if relative:
        raise PointSyntaxError(tr("After @, type dx,dy or distance<angle."))
    distance = _length(s, units)
    if last is None:
        raise PointSyntaxError(tr("A distance alone needs a last point."))
    if toward is None or toward == last:
        raise PointSyntaxError(tr("Move the cursor to show the direction."))
    dx, dy = toward[0] - last[0], toward[1] - last[1]
    length = math.hypot(dx, dy)
    return _finite((last[0] + dx / length * distance, last[1] + dy / length * distance))


def parse_point3(text: str, units: CadUnits | None = None) -> tuple[float, float, float]:
    """Read-only XYZ input for ID; omitted Z is on the world XY plane.

    Other point prompts retain their existing 2D parsing and drafting rules.
    """
    units = units or CadUnits()
    typed = text.strip().replace(" ", "")
    parts = typed.removeprefix("#").removeprefix("*").split(",")
    if len(parts) > 3:
        raise PointSyntaxError(tr("A point is x,y or x,y,z."))
    if len(parts) == 3 and not typed.startswith("@"):
        return (_length(parts[0], units), _length(parts[1], units), _length(parts[2], units))
    x, y = parse_point(text, units=units)
    return (x, y, 0.0)


def dropped_z(text: str, units: CadUnits | None = None) -> float | None:
    """The Z of a point typed as ``x,y,z`` (or ``@dx,dy,dz``) when it is
    not zero: a point on the XY plane drops it. None otherwise."""
    parts = text.strip().replace(" ", "").split(",")
    if len(parts) != 3 or "<" in text:
        return None
    z = (units or CadUnits()).parse_length(parts[2])
    return z if z is not None and z != 0.0 else None


def ortho(base: Point, point: Point, axes: tuple[float, float] = (0.0, math.pi / 2)) -> Point:
    """``point`` kept on one of ``axes`` through ``base``, the closer
    (ORTHO, ADR 0016 D5): horizontal or vertical, or the snap's turned axes
    or the isometric plane's (milestone 02.18), in radians."""
    dx, dy = point[0] - base[0], point[1] - base[1]
    if axes == (0.0, math.pi / 2):
        # Exactly the point's X or Y.
        return (point[0], base[1]) if abs(dx) >= abs(dy) else (base[0], point[1])
    best: Point = base
    reach = -1.0
    for angle in axes:
        ux, uy = math.cos(angle), math.sin(angle)
        t = dx * ux + dy * uy
        if abs(t) > reach:
            reach, best = abs(t), (base[0] + t * ux, base[1] + t * uy)
    return best


def _length(text: str, units: CadUnits) -> float:
    """A length typed in ``units``: decimal or scientific always, feet and
    inches or fractions as AutoCAD reads them."""
    value = units.parse_length(text)
    if value is None:
        raise PointSyntaxError(tr("{text} is not a number.", text=text or "?"))
    return value


def _finite(point: Point) -> Point:
    if not all(math.isfinite(c) for c in point):
        raise PointSyntaxError(tr("That point is out of range."))
    return point
