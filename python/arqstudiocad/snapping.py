"""The snap (milestone 02.18) as AutoCAD's: the points the cursor snaps to,
and the axes the crosshair and ORTHO follow. No Qt: the viewport and the
commands share it.

**Rectangular** (SNAPSTYL 0): points from the snap's base, its X and Y
spacing apart, turned by its angle; the axes, the X and Y axes turned by it.

**Isometric** (SNAPSTYL 1): the triangular lattice of the isometric
drawing, its points the Y spacing apart along 30°, 90° and 150°, whatever
the plane; the axes, the current isometric plane's (SNAPISOPAIR): Left
90° and 150°, Top 30° and 150°, Right 30° and 90°.

**PolarSnap** (SNAPTYPE 1): along a tracking path, the distance from its
origin a multiple of POLARDIST, or of the snap's X spacing where that is
0. It is the user's setting, as AutoCAD keeps it, not the drawing's.
"""

import math
from typing import Literal

from arqstudiocad.core import CadGridSnap
from arqstudiocad.points import Point

#: The snap's type (SNAPTYPE): to the grid's points, or along polar paths.
type SnapType = Literal["grid", "polar"]
SNAP_TYPES: tuple[SnapType, ...] = ("grid", "polar")
#: An isometric plane (SNAPISOPAIR).
type Isoplane = Literal["left", "top", "right"]
#: The isometric planes, in the order F5 steps through them, as AutoCAD's.
ISOPLANES: tuple[Isoplane, ...] = ("left", "top", "right")
#: Each isometric plane's two axes, in radians.
ISOPLANE_AXES = {
    "left": (math.radians(90), math.radians(150)),
    "top": (math.radians(30), math.radians(150)),
    "right": (math.radians(30), math.radians(90)),
}
#: The plain axes: X and Y.
PLAIN_AXES = (0.0, math.pi / 2)


def snap_axes(settings: CadGridSnap) -> tuple[float, float]:
    """The two directions, in radians, the crosshair and ORTHO follow: the
    isometric plane's, or X and Y, turned by the snap's angle."""
    first, second = ISOPLANE_AXES[settings.isoplane] if settings.isometric else PLAIN_AXES
    turn = settings.snap_angle
    return first + turn, second + turn


def next_isoplane(isoplane: str) -> Isoplane:
    """The plane after ``isoplane``, as F5 steps: Left, Top, Right, Left."""
    return ISOPLANES[(ISOPLANES.index(isoplane) + 1) % len(ISOPLANES)]


def _lattice(settings: CadGridSnap) -> tuple[Point, Point]:
    """The snap's two lattice vectors, before its angle."""
    if settings.isometric:
        step = settings.snap_spacing[1]
        return (step * math.cos(math.radians(30)), step * 0.5), (0.0, step)
    across, up = settings.snap_spacing
    return (across, 0.0), (0.0, up)


def snap_point(point: Point, settings: CadGridSnap) -> Point:
    """The snap's point nearest ``point``."""
    (ax, ay), (bx, by) = _lattice(settings)
    cos, sin = math.cos(settings.snap_angle), math.sin(settings.snap_angle)
    ox, oy = settings.snap_base
    # Into the lattice's frame: from the base, turned back.
    dx, dy = point[0] - ox, point[1] - oy
    x, y = dx * cos + dy * sin, -dx * sin + dy * cos
    det = ax * by - ay * bx
    u, v = (x * by - y * bx) / det, (ax * y - ay * x) / det
    # A slanted lattice's nearest point is one of the four around.
    best: tuple[float, float, float] | None = None
    for i in (math.floor(u), math.floor(u) + 1):
        for j in (math.floor(v), math.floor(v) + 1):
            px, py = i * ax + j * bx, i * ay + j * by
            far = (px - x) ** 2 + (py - y) ** 2
            if best is None or far < best[0]:
                best = (far, px, py)
    assert best is not None
    _, px, py = best
    if settings.snap_angle == 0.0:
        return ox + px, oy + py
    return ox + px * cos - py * sin, oy + px * sin + py * cos


def polar_step(settings: CadGridSnap, polar_distance: float) -> float:
    """PolarSnap's increment: POLARDIST, or the snap's X spacing where it
    is 0."""
    return polar_distance if polar_distance > 0.0 else settings.snap_spacing[0]


__all__ = [
    "ISOPLANES",
    "ISOPLANE_AXES",
    "PLAIN_AXES",
    "SNAP_TYPES",
    "Isoplane",
    "SnapType",
    "next_isoplane",
    "polar_step",
    "snap_axes",
    "snap_point",
]
