"""Dimensional input's fields (ADR 0062 D3, delivery 2), as AutoCAD's: the
rubber band's length on a dotted dimension line beside it, and its angle on
a dotted arc from ANGBASE's axis, the two on opposite sides of the band.
Where the band is too short for them, or they would cover each other or
the cursor, they go beside the cursor as pointer input's do.

Only where things go, in logical pixels (Y down); drawn by
:mod:`arqstudiocad.ui.pointer_fields`."""

import math
from dataclasses import dataclass, field

type XY = tuple[float, float]
#: ``(x, y, width, height)``.
type Box = tuple[float, float, float, float]

#: How far the dimension line is from the rubber band, and how far its
#: extension lines go past it.
LINE_OFFSET = 30.0
LINE_PAST = 4.0
#: The arc's longest radius, so a long band's stays in sight.
MAX_RADIUS = 160.0
#: The shortest band whose fields go on it.
MIN_BAND = 70.0
#: Between the arc and its field.
ARC_GAP = 6.0
#: Kept clear round the cursor.
CURSOR_ROOM = 12.0
#: The arc's steps.
ARC_STEP = math.pi / 36


@dataclass
class DimensionLayout:
    """The fields' boxes, and the dotted lines that say what they measure."""

    boxes: list[Box] = field(default_factory=list)
    lines: list[tuple[XY, ...]] = field(default_factory=list)


def dimension_layout(
    base: XY,
    to: XY,
    sizes: dict[str, tuple[float, float]],
    sweep: tuple[float, float],
    view: tuple[float, float],
) -> DimensionLayout | None:
    """Where the fields of the band ``base``-``to`` go: ``sizes`` their
    width and height by kind (``"distance"``, ``"angle"``), ``sweep`` the
    angle's arc, from and how far, in radians counterclockwise as seen.
    None where they do not fit."""
    dx, dy = to[0] - base[0], to[1] - base[1]
    length = math.hypot(dx, dy)
    if not MIN_BAND <= length < math.inf:
        return None
    out = DimensionLayout()
    ux, uy = dx / length, dy / length
    # The band's left as seen, Y down; the arc is there when it comes
    # clockwise to the band, so the length goes to the other side.
    side = 1.0 if sweep[1] >= 0.0 else -1.0
    nx, ny = uy * side, -ux * side
    for kind, (width, height) in sizes.items():
        if kind == "distance":
            ax, ay = base[0] + nx * LINE_OFFSET, base[1] + ny * LINE_OFFSET
            bx, by = to[0] + nx * LINE_OFFSET, to[1] + ny * LINE_OFFSET
            past = 1.0 + LINE_PAST / LINE_OFFSET
            out.lines.append(((ax, ay), (bx, by)))
            for x, y in (base, to):
                end = (x + nx * LINE_OFFSET * past, y + ny * LINE_OFFSET * past)
                out.lines.append(((x, y), end))
            middle = ((ax + bx) / 2, (ay + by) / 2)
        else:
            radius = min(length, MAX_RADIUS)
            start, turn = sweep
            steps = max(1, math.ceil(abs(turn) / ARC_STEP))
            arc = tuple(_around(base, radius, start + turn * i / steps) for i in range(steps + 1))
            out.lines.append((base, arc[0]))
            if abs(turn) > 1e-9:
                out.lines.append(arc)
            # Outside the arc, clear of it whatever way it faces.
            half = start + turn / 2
            reach = abs(math.cos(half)) * width / 2 + abs(math.sin(half)) * height / 2
            middle = _around(base, radius + ARC_GAP + reach, half)
        x = min(max(middle[0] - width / 2, 0.0), view[0] - width)
        y = min(max(middle[1] - height / 2, 0.0), view[1] - height)
        out.boxes.append((x, y, width, height))
    room = CURSOR_ROOM
    cursor = (to[0] - room, to[1] - room, 2 * room, 2 * room)
    taken = [cursor, *out.boxes]
    if any(boxes_meet(a, b) for i, a in enumerate(taken) for b in taken[i + 1 :]):
        return None
    return out


def _around(center: XY, radius: float, angle: float) -> XY:
    """The point at ``angle``, counterclockwise as seen, Y down."""
    return center[0] + radius * math.cos(angle), center[1] - radius * math.sin(angle)


def boxes_meet(a: Box, b: Box) -> bool:
    """Whether two boxes overlap."""
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]
