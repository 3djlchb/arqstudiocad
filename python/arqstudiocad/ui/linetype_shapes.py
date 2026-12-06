"""Our own drawings of the shapes the bundled complex linetypes use.

AutoCAD draws them from ``ltypeshp.shx``, which is Autodesk's and cannot be
bundled, and one from QCAD's ``qcadshp.shx``. When the user has the file,
its own shape is drawn (``shx_shapes``); otherwise these, drawn here from
scratch (maintainer, 2026-11-29). Each is in the shape's units, one unit
being the linetype's ``S=`` scale, and sized to fill the gaps its linetype
in ``resources/linetypes/OpenCADStudio.lin`` leaves for it: a shape placed
with ``X=-g`` spans the ``2g`` around it, a shape after a dash spans the
gap that follows.
"""

from __future__ import annotations

import math

Path = list[tuple[float, float]]


def _arc(x0: float, x1: float, height: float, steps: int = 12) -> Path:
    """Half an ellipse from ``(x0, 0)`` to ``(x1, 0)``, ``height`` above
    the line (below when negative)."""
    middle, half = (x0 + x1) / 2, (x1 - x0) / 2
    return [
        (middle - half * math.cos(math.pi * i / steps), height * math.sin(math.pi * i / steps))
        for i in range(steps + 1)
    ]


def _circle(cx: float, cy: float, radius: float, steps: int = 24) -> Path:
    return [
        (cx + radius * math.cos(math.tau * i / steps), cy + radius * math.sin(math.tau * i / steps))
        for i in range(steps + 1)
    ]


#: Triangle of height 1 on a base of 2/√3: POINT1's and POINT2's gap.
_TRIANGLE_BASE = 2 / math.sqrt(3)

#: PLANT's bushes: each fills the gap after it (3.0, 3.15, 4.23, 4.63, 2.5,
#: 4.42 at ``s=1``), a bump of its own height.
_PLANTS = {
    "PLANT1": (3.0, 1.2),
    "PLANT2": (3.15, 1.8),
    "PLANT3": (4.23, 1.4),
    "PLANT4": (4.63, 2.0),
    "PLANT5": (2.5, 1.0),
    "PLANT6": (4.42, 1.6),
}

BUILTIN_SHAPES: dict[str, list[Path]] = {
    # FENCELINE1: a circle across the two gaps around it.
    "CIRC1": [_circle(1.0, 0.0, 1.0)],
    # FENCELINE2: a square across them.
    "BOX": [[(0.0, -1.0), (2.0, -1.0), (2.0, 1.0), (0.0, 1.0), (0.0, -1.0)]],
    # TRACKS: a tie across the rails at each repetition.
    "TRACK1": [[(0.0, -0.5), (0.0, 0.5)]],
    # BATTING: half a loop over two units, the next turned round below it.
    "BAT": [_arc(0.0, 2.0, 1.0)],
    # ZIGZAG: up, down across, back to the line, over two units.
    "ZIG": [[(0.0, 0.0), (0.5, 0.5), (1.5, -0.5), (2.0, 0.0)]],
    # POINT1 and POINT2: a peak over, or a notch under, the gap after a dash.
    "PT1": [[(0.0, 0.0), (_TRIANGLE_BASE / 2, 1.0), (_TRIANGLE_BASE, 0.0)]],
    "PT2": [[(0.0, 0.0), (_TRIANGLE_BASE / 2, -1.0), (_TRIANGLE_BASE, 0.0)]],
    **{name: [_arc(0.0, width, height)] for name, (width, height) in _PLANTS.items()},
    # DRAINAGE ("---->", turned 180°) and DRAINAGE2 ("----<", as it is):
    # an arrowhead, its tip on the line, pointing back along it unturned.
    "RIGHT_ARROW": [[(1.0, 0.35), (0.0, 0.0), (1.0, -0.35)]],
}


def builtin_shape(name: str) -> list[Path] | None:
    """Our drawing of shape ``name`` (any case), or None if we have none."""
    paths = BUILTIN_SHAPES.get(name.upper())
    return [list(path) for path in paths] if paths else None
