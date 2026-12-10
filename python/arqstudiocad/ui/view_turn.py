"""The animated change of view (ADR 0050 D3, D7): the direction the model is
seen from turns, over about a third of a second, from where it is to where
a click on the view cube asked. And the orbit (3DORBIT, delivery 5b): a
drag turns the direction about the world's Z, Z kept up.

Here is only the geometry of a turn, a direction at each moment. The
viewport times it, shows each step (`CadView.turn`, which only projects
what the scene keeps in space) and ends it showing all of the model from
the new direction, kept in the drawing. A step too slow to animate (a large
drawing, or the first view other than the plan, which works out the
polylines in space) ends the turn at once.
"""

import math

type Vector = tuple[float, float, float]

#: How long a change of view takes, in seconds (ADR 0050 D3).
TURN_SECONDS = 1 / 3
#: A step that took longer than this, in seconds, ends the turn at once.
SLOW_STEP = 0.1
#: How far an orbit turns for a logical pixel dragged, in radians: half a
#: degree, a turn all round for 720 pixels.
ORBIT_STEP = math.radians(0.5)
#: How high above or below the XY plane an orbit goes, in radians. Short
#: of straight above (the plan), where Z up no longer tells the screen's
#: up and the picture would spin (the core takes Y up there).
ORBIT_HEIGHT = math.radians(87)


def unit(v: Vector) -> Vector:
    """``v`` of length one; ``ValueError`` for one of no length."""
    length = math.sqrt(_dot(v, v))
    if not (math.isfinite(length) and length > 0):
        raise ValueError(f"no direction: {v}")
    return (v[0] / length, v[1] / length, v[2] / length)


def same(a: Vector, b: Vector) -> bool:
    """Whether two directions of length one are the same, to rounding."""
    return _dot(a, b) > 1 - 1e-12


def ease(s: float) -> float:
    """Slow at both ends, ``0`` at ``0`` and ``1`` at ``1``."""
    s = min(1.0, max(0.0, s))
    return s * s * (3 - 2 * s)


def turned(start: Vector, end: Vector, s: float, about: Vector) -> Vector:
    """The direction ``s`` of the way from ``start`` to ``end`` (both of
    length one), turning on the great circle between them at an even pace.
    Between opposite directions there is no one circle: the turn is about
    ``about``, square to ``start`` (the screen's up, so the model spins as
    on a turntable)."""
    cosine = max(-1.0, min(1.0, _dot(start, end)))
    angle = math.acos(cosine)
    if angle < 1e-12:
        return end
    axis = _cross(start, end)
    if math.sqrt(_dot(axis, axis)) < 1e-9:
        # Opposite: about the given axis, made square to start.
        along = _dot(about, start)
        axis = (
            about[0] - along * start[0],
            about[1] - along * start[1],
            about[2] - along * start[2],
        )
    if s >= 1:
        return end
    return _rotated(start, unit(axis), angle * s)


def orbited(direction: Vector, screen_up: Vector, dx: float, dy: float) -> Vector:
    """The direction ``direction`` (of length one) turns to for a drag of
    ``dx``, ``dy`` logical pixels, as AutoCAD's 3DORBIT: the model follows
    the hand. Across, it turns about the world's Z (to the right, the model
    turns counterclockwise seen from above); down, it is seen from higher,
    never past :data:`ORBIT_HEIGHT`. Seen from straight above or below, the
    side it is seen from is the one under the screen's ``screen_up``."""
    x, y, z = direction
    if math.hypot(x, y) < 1e-9:
        # Straight above, the viewer stands opposite the screen's up; below,
        # on its side.
        sign = -1.0 if z > 0 else 1.0
        azimuth = math.atan2(sign * screen_up[1], sign * screen_up[0])
    else:
        azimuth = math.atan2(y, x)
    height = math.asin(max(-1.0, min(1.0, z)))
    azimuth -= dx * ORBIT_STEP
    height = max(-ORBIT_HEIGHT, min(ORBIT_HEIGHT, height + dy * ORBIT_STEP))
    across = math.cos(height)
    return (across * math.cos(azimuth), across * math.sin(azimuth), math.sin(height))


def _rotated(v: Vector, k: Vector, angle: float) -> Vector:
    """``v`` turned by ``angle`` about the unit axis ``k`` (Rodrigues)."""
    c, s = math.cos(angle), math.sin(angle)
    cross = _cross(k, v)
    along = _dot(k, v) * (1 - c)
    return (
        v[0] * c + cross[0] * s + k[0] * along,
        v[1] * c + cross[1] * s + k[1] * along,
        v[2] * c + cross[2] * s + k[2] * along,
    )


def _dot(a: Vector, b: Vector) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vector, b: Vector) -> Vector:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )
