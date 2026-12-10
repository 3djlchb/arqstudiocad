"""Object snap tracking (OTRACK, F11), the Extension and Parallel snaps
(milestone 02.16) and polar tracking (POLAR, F10, milestone 02.17), as
AutoCAD's. No Qt: the viewport says what the cursor
rests on and where it is; this says what is acquired and where tracking
takes the point.

- A point is **acquired** by pausing the cursor over an object snap point;
  pausing over it again lets it go. At most :data:`MAX_ACQUIRED` are kept,
  the oldest dropped first, until the command ends.
- With OTRACK on, each acquired point gives a horizontal and a vertical
  **alignment path** (AutoCAD's "Track orthogonally only"), or, while
  polar tracking is on and set to, a path at each polar angle ("Track
  using all polar angle settings").
- With Extension, an endpoint acquired at the end of a line or an arc also
  gives the line's extension past it, or the arc's around its circle.
- With Parallel, pausing over a line acquires its direction; once there is
  a last point, the path through it parallel to the line is offered.
- With polar tracking, the last point gives a path at each multiple of
  the increment angle and, when they are used, at each additional angle;
  counted from the X axis, or from the last segment when measured
  relative to it; only the one nearest the cursor's direction is offered.
- A path within the aperture of the cursor takes the point onto it; where
  two paths cross, near the cursor, the point goes to their crossing.

Points are world coordinates in the plan; the aperture is a distance in
world units, as for the object snaps.
"""

import math
from dataclasses import dataclass, field

from arqstudiocad.points import Point

#: The tracking points kept at once, as AutoCAD's.
MAX_ACQUIRED = 7

#: The additional polar angles kept at once, as AutoCAD's.
MAX_ADDITIONAL = 10

#: How close two directions are to be parallel (radians, sine of the angle).
_PARALLEL = 1e-9


@dataclass(frozen=True, slots=True)
class LineExtension:
    """A line's extension past ``end``, away from ``start``."""

    start: Point
    end: Point


@dataclass(frozen=True, slots=True)
class ArcExtension:
    """An arc's circle past its ``end``; the arc runs counterclockwise from
    ``start_angle`` to ``end_angle`` (radians)."""

    center: Point
    radius: float
    start_angle: float
    end_angle: float
    end: Point


@dataclass(frozen=True, slots=True)
class AcquiredPoint:
    """A point acquired on an object snap (``kind``, AutoCAD's key), and
    the extension it gives when it ends a line or an arc."""

    kind: str
    point: Point
    extension: LineExtension | ArcExtension | None = None


@dataclass(frozen=True, slots=True)
class AcquiredParallel:
    """A line's direction, acquired at ``at`` on the segment ``a``-``b``;
    the same segment wherever on it."""

    a: Point
    b: Point
    at: Point = field(compare=False)


type Acquired = AcquiredPoint | AcquiredParallel


@dataclass(frozen=True, slots=True)
class PolarSettings:
    """Polar tracking's angles, as AutoCAD's ``POLARANG``, ``POLARADDANG``
    and ``POLARMODE``, in radians: the ``increment``, whose multiples are
    tracked; the ``additional`` angles, tracked alone, not their multiples,
    when ``use_additional``, but for those ``off``, kept in the list and
    turned off one by one (maintainer, 2026-12-10); whether they are
    measured ``relative`` to the
    last segment rather than the X axis; and whether object snap tracking
    follows them (``track_all``) rather than only the horizontal and the
    vertical."""

    increment: float = math.pi / 2
    additional: tuple[float, ...] = ()
    use_additional: bool = False
    off: tuple[float, ...] = ()
    relative: bool = False
    track_all: bool = False


@dataclass(frozen=True, slots=True)
class LinePath:
    """A straight alignment path from ``origin`` along ``direction`` (a unit
    vector), to the tracked point. ``kind``: what it follows, a snap key
    (OTRACK from that snap's point), ``EXT``, ``PAR``, ``POLAR`` or
    ``RELPOLAR`` (from the last point, measured from the X axis or from the
    last segment). ``reference``: the angle its own is shown from, the last
    segment's for ``RELPOLAR``."""

    kind: str
    origin: Point
    direction: Point
    reference: float = 0.0


@dataclass(frozen=True, slots=True)
class ArcPath:
    """An arc's extension around its circle, from its acquired ``end`` to
    the tracked point."""

    center: Point
    radius: float
    end: Point


type Path = LinePath | ArcPath


@dataclass(frozen=True, slots=True)
class Tracked:
    """Where tracking takes the point, along which paths, and what the
    tooltip says of each: the snap key, the distance from the path's
    origin (None at a crossing) and the angle, in degrees."""

    point: Point
    paths: tuple[Path, ...]
    labels: tuple[tuple[str, float | None, float], ...]


class Tracker:
    """The acquired points and directions of one viewport."""

    def __init__(self) -> None:
        self._acquired: list[Acquired] = []

    @property
    def acquired(self) -> tuple[Acquired, ...]:
        return tuple(self._acquired)

    def toggle(self, item: Acquired) -> None:
        """Acquires ``item``, or lets it go if it is acquired already: the
        same point, or the same segment."""
        for kept in self._acquired:
            if _same(kept, item):
                self._acquired.remove(kept)
                return
        self._acquired.append(item)
        del self._acquired[:-MAX_ACQUIRED]

    def clear(self) -> None:
        self._acquired.clear()

    def track(
        self,
        cursor: Point,
        aperture: float,
        *,
        otrack: bool,
        ext: bool,
        par: bool,
        base: Point | None,
        polar: PolarSettings | None = None,
        segment: tuple[Point, Point] | None = None,
        step: float | None = None,
    ) -> Tracked | None:
        """Where the point goes with the cursor at ``cursor``, or None if no
        path is within ``aperture``. ``base``: the last point, which
        Parallel and polar tracking track from; ``polar``: polar tracking's
        angles, None while it is off; ``segment``: the last segment, which
        relative polar angles are measured from; ``step``: PolarSnap's
        increment (milestone 02.18), the distance along a straight path
        from its origin taken to its nearest multiple, one at least, or
        None while PolarSnap is off. A crossing of two paths is not
        stepped: it is a point of both."""
        near: list[tuple[float, Point, Path]] = []
        for item in self._acquired:
            if isinstance(item, AcquiredPoint):
                if otrack and polar is not None and polar.track_all:
                    found = _polar(item.point, item.kind, polar, None, cursor, aperture)
                    if found is not None:
                        near.append(found)
                elif otrack:
                    for direction in ((1.0, 0.0), (0.0, 1.0)):
                        found = _along(LinePath(item.kind, item.point, direction), cursor, aperture)
                        if found is not None:
                            near.append(found)
                if ext and item.extension is not None:
                    found = _extended(item.extension, cursor, aperture)
                    if found is not None:
                        near.append(found)
            elif par and base is not None:
                parallel = _unit(_sub(item.b, item.a))
                if parallel is not None:
                    found = _along(LinePath("PAR", base, parallel), cursor, aperture)
                    if found is not None:
                        near.append(found)
        # Last, so that a path of the acquired points lying along the polar
        # one is named instead: Extension or Parallel says more.
        if polar is not None and base is not None:
            reference = _segment_angle(segment) if polar.relative else None
            kind = "POLAR" if reference is None else "RELPOLAR"
            found = _polar(base, kind, polar, reference, cursor, aperture)
            if found is not None:
                near.append(found)
        if not near:
            return None
        crossing = _crossing(near, cursor, aperture)
        if crossing is not None:
            return crossing
        _, point, path = min(near, key=lambda n: n[0])
        if step is not None and step > 0.0 and isinstance(path, LinePath):
            (ox, oy), (dx, dy) = path.origin, path.direction
            t = max(1, round(math.hypot(point[0] - ox, point[1] - oy) / step)) * step
            point = (ox + t * dx, oy + t * dy)
        return Tracked(point, (path,), (_label(path, point, with_distance=True),))


def _same(a: Acquired, b: Acquired) -> bool:
    if isinstance(a, AcquiredPoint) and isinstance(b, AcquiredPoint):
        return a.point == b.point
    if isinstance(a, AcquiredParallel) and isinstance(b, AcquiredParallel):
        return {a.a, a.b} == {b.a, b.b}
    return False


def _along(path: LinePath, cursor: Point, aperture: float) -> tuple[float, Point, Path] | None:
    """The cursor taken onto a straight path, if it is within the aperture
    of it, and away from its origin: the origin itself is the snap's."""
    (ox, oy), (dx, dy) = path.origin, path.direction
    t = (cursor[0] - ox) * dx + (cursor[1] - oy) * dy
    off = abs((cursor[0] - ox) * dy - (cursor[1] - oy) * dx)
    if off > aperture or abs(t) <= aperture:
        return None
    if t < 0:  # the path runs the way the cursor went
        path = LinePath(path.kind, path.origin, (-dx, -dy), path.reference)
        t, dx, dy = -t, -dx, -dy
    return off, (ox + t * dx, oy + t * dy), path


def _polar(
    origin: Point,
    kind: str,
    polar: PolarSettings,
    reference: float | None,
    cursor: Point,
    aperture: float,
) -> tuple[float, Point, Path] | None:
    """The cursor taken onto the polar path from ``origin`` nearest its
    direction, if it is within the aperture of it, and away from
    ``origin``. The angles are counted from ``reference``, the X axis when
    None."""
    start = 0.0 if reference is None else reference
    angle = (math.atan2(cursor[1] - origin[1], cursor[0] - origin[0]) - start) % math.tau
    # The multiples on either side, counted counterclockwise up to a turn:
    # past the last one comes 0°, not another multiple, when the increment
    # does not divide the turn.
    increment = polar.increment
    below = math.floor(angle / increment) * increment
    above = min(below + increment, math.tau)
    nearest = below if angle - below <= above - angle else above
    if polar.use_additional:
        for extra in polar.additional:
            if extra not in polar.off and _apart(extra, angle) < _apart(nearest, angle):
                nearest = extra
    direction = _direction(start + nearest)
    dx, dy = direction
    t = (cursor[0] - origin[0]) * dx + (cursor[1] - origin[1]) * dy
    off = abs((cursor[0] - origin[0]) * dy - (cursor[1] - origin[1]) * dx)
    if off > aperture or t <= aperture:
        return None
    path = LinePath(kind, origin, direction, start)
    return off, (origin[0] + t * dx, origin[1] + t * dy), path


def _apart(a: float, b: float) -> float:
    """How far apart two angles are, either way round (radians)."""
    return abs(_signed_angle(a, b))


def _segment_angle(segment: tuple[Point, Point] | None) -> float | None:
    """The direction of the last segment, None without one."""
    if segment is None:
        return None
    (ax, ay), (bx, by) = segment
    if (ax, ay) == (bx, by):
        return None
    return math.atan2(by - ay, bx - ax)


def _direction(angle: float) -> Point:
    """The unit vector at ``angle`` (radians); exact along the axes, so a
    point tracked horizontally or vertically keeps its other coordinate."""
    quarters = angle / (math.pi / 2)
    whole = round(quarters)
    if abs(quarters - whole) < 1e-12:
        return ((1.0, 0.0), (0.0, 1.0), (-1.0, 0.0), (0.0, -1.0))[whole % 4]
    return (math.cos(angle), math.sin(angle))


def _extended(
    extension: LineExtension | ArcExtension, cursor: Point, aperture: float
) -> tuple[float, Point, Path] | None:
    if isinstance(extension, LineExtension):
        direction = _unit(_sub(extension.end, extension.start))
        if direction is None:
            return None
        # Past the end only, not back along the line.
        ahead = (cursor[0] - extension.end[0]) * direction[0] + (
            cursor[1] - extension.end[1]
        ) * direction[1]
        if ahead <= 0.0:
            return None
        return _along(LinePath("EXT", extension.end, direction), cursor, aperture)
    cx, cy = extension.center
    distance = math.hypot(cursor[0] - cx, cursor[1] - cy)
    if distance == 0.0 or abs(distance - extension.radius) > aperture:
        return None
    angle = math.atan2(cursor[1] - cy, cursor[0] - cx)
    if _on_arc(angle, extension.start_angle, extension.end_angle):
        return None
    if math.dist(cursor, extension.end) <= aperture:
        return None  # the end itself is the snap's
    r = extension.radius
    point = (cx + r * math.cos(angle), cy + r * math.sin(angle))
    return abs(distance - r), point, ArcPath(extension.center, r, extension.end)


def _crossing(
    near: list[tuple[float, Point, Path]], cursor: Point, aperture: float
) -> Tracked | None:
    """Two straight paths crossing near the cursor, from different
    origins: the crossing closest to it."""
    best: tuple[float, Point, LinePath, LinePath] | None = None
    lines = [path for _, _, path in near if isinstance(path, LinePath)]
    for i, a in enumerate(lines):
        for b in lines[i + 1 :]:
            if a.origin == b.origin:
                continue
            point = _intersect(a, b)
            if point is None:
                continue
            d = math.dist(point, cursor)
            if d <= aperture * math.sqrt(2.0) and (best is None or d < best[0]):
                best = (d, point, a, b)
    if best is None:
        return None
    _, point, a, b = best
    a, b = _toward(a, point), _toward(b, point)
    return Tracked(
        point,
        (a, b),
        (_label(a, point, with_distance=False), _label(b, point, with_distance=False)),
    )


def _intersect(a: LinePath, b: LinePath) -> Point | None:
    (ax, ay), (adx, ady) = a.origin, a.direction
    (bx, by), (bdx, bdy) = b.origin, b.direction
    denominator = adx * bdy - ady * bdx
    if abs(denominator) <= _PARALLEL:
        return None
    t = ((bx - ax) * bdy - (by - ay) * bdx) / denominator
    return (ax + t * adx, ay + t * ady)


def _toward(path: LinePath, point: Point) -> LinePath:
    """``path`` pointing from its origin to ``point``."""
    (ox, oy), (dx, dy) = path.origin, path.direction
    if (point[0] - ox) * dx + (point[1] - oy) * dy < 0:
        return LinePath(path.kind, path.origin, (-dx, -dy), path.reference)
    return path


def _label(path: Path, point: Point, *, with_distance: bool) -> tuple[str, float | None, float]:
    if isinstance(path, ArcPath):
        # Along the arc from its end, and the angle of the point around
        # its center.
        cx, cy = path.center
        swept = abs(
            _signed_angle(
                math.atan2(path.end[1] - cy, path.end[0] - cx),
                math.atan2(point[1] - cy, point[0] - cx),
            )
        )
        angle = math.degrees(math.atan2(point[1] - cy, point[0] - cx))
        return ("EXT", swept * path.radius if with_distance else None, angle % 360.0)
    distance = math.dist(path.origin, point)
    angle = math.degrees(math.atan2(path.direction[1], path.direction[0]) - path.reference)
    # A multiple of the increment, 22.5° rather than 22.499999999999996°;
    # nothing shown, with ten significant digits, is lost.
    angle = round(angle % 360.0, 9) % 360.0
    return (path.kind, distance if with_distance else None, _tidy(angle))


def _tidy(degrees: float) -> float:
    """An angle in ``[0, 360)``, a whole one when it is one but for
    rounding."""
    rounded = round(degrees)
    value = float(rounded) if abs(degrees - rounded) < 1e-9 else degrees
    return value % 360.0


def _on_arc(angle: float, start: float, end: float) -> bool:
    """Whether ``angle`` is on the counterclockwise arc from ``start`` to
    ``end``."""
    sweep = (end - start) % math.tau
    return (angle - start) % math.tau <= sweep


def _signed_angle(a: float, b: float) -> float:
    return (b - a + math.pi) % math.tau - math.pi


def _sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def _unit(v: Point) -> Point | None:
    length = math.hypot(*v)
    if length == 0.0 or not math.isfinite(length):
        return None
    return (v[0] / length, v[1] / length)
