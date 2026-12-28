"""The crosshair the viewport draws (ADR 0029 D6), in place of the system's
cross cursor, so it has a size, a type and a color.

**Crosshair** is two lines crossing at the cursor. Its four arms are as
long, the size's percent of half the drawing area's shorter side, so it is
a symmetric cross on any screen or pane, wide or tall (maintainer,
2026-12-22); at 100 % the lines cross the whole area (AutoCAD's
CURSORSIZE). **Small cross** is a short
fixed cross. Both have the pick box at the center, the arms broken around
it. **Arrow** is the system arrow: nothing is drawn.

While a command asks to select objects, every type draws the **pick box**
alone, as AutoCAD's (maintainer, 2026-12-10); the chosen type comes back
once the selection ends.

An empty color means automatic contrast: light on a dark background, dark
on a light one. Painting needs no widget, so the Options dialog's preview
paints the same crosshair.
"""

import math
from dataclasses import dataclass
from typing import Literal

from PySide6.QtCore import QLineF, QPointF, QRect, QRectF
from PySide6.QtGui import QColor, QPainter, QPen

from arqstudiocad.ui.overlay import Stroke, rgba

#: The crosshair's shape (the Options dialog's Type).
type CrosshairType = Literal["crosshair", "arrow", "small"]
CROSSHAIR_TYPES: tuple[CrosshairType, ...] = ("crosshair", "arrow", "small")
#: The size's bounds, in percent (AutoCAD's CURSORSIZE).
SIZES = (1, 100)
#: Each arm of the small cross beyond the pick box, in logical pixels.
SMALL_ARM = 8
#: The crosshair's arms level and upright, in radians.
PLAIN = (0.0, math.pi / 2)
#: The automatic colors: on a dark background, on a light one.
ON_DARK = QColor(255, 255, 255)
ON_LIGHT = QColor(0, 0, 0)


@dataclass(frozen=True)
class Crosshair:
    """How the crosshair looks: ``size`` in percent, ``type``, and
    ``color`` as ``#RRGGBB``, or empty for automatic contrast."""

    size: int = 5
    type: CrosshairType = CROSSHAIR_TYPES[0]
    color: str = ""


def crosshair_color(style: Crosshair, background: QColor) -> QColor:
    """The crosshair's color on ``background``: the chosen one, or the
    automatic contrast when it is empty or not a color."""
    chosen = QColor(style.color) if style.color else QColor()
    if chosen.isValid():
        return chosen
    return ON_LIGHT if _is_light(background) else ON_DARK


def ink_on(background: QColor, theme: QColor) -> QColor:
    """The color of what is drawn over the drawing while a command runs, the
    rubber band and the previews: the ``theme``'s text, unless it is as light
    or as dark as ``background`` and would not be seen."""
    if _is_light(theme) != _is_light(background):
        return theme
    return crosshair_color(Crosshair(), background)


def _is_light(color: QColor) -> bool:
    """Relative luminance's midpoint, as the eye judges it, not lightness."""
    return 0.2126 * color.redF() + 0.7152 * color.greenF() + 0.0722 * color.blueF() > 0.5


def crosshair_lines(
    style: Crosshair,
    at: QPointF,
    area: QRectF,
    pick: float,
    selecting: bool = False,
    axes: tuple[float, float] = PLAIN,
) -> list[QLineF]:
    """The lines of the crosshair at ``at`` in ``area``, the pick box's
    half side ``pick`` (logical pixels): the arms, broken at the pick box,
    then the box's four sides. None for the arrow. ``selecting``: the
    box's sides alone, whatever the type. ``axes``: the arms' two
    directions on screen, in radians counterclockwise from the right, as
    the drawing's angles: the snap's turned axes, or the isometric
    plane's (milestone 02.18), every arm as long, as AutoCAD's isometric
    crosshair."""
    if style.type == "arrow" and not selecting:
        return []
    if style.type == "small":
        across = down = pick + SMALL_ARM
    elif style.size >= SIZES[1]:
        # The whole area, wherever the cursor is.
        across = down = max(area.width(), area.height())
    else:
        # Of the shorter side, the same for every arm: a wide area would
        # stretch the arms across, a tall one those up and down.
        size = max(SIZES[0], style.size) / 100
        across = down = max(pick, size * min(area.width(), area.height()) / 2)
    x, y = at.x(), at.y()
    if axes == PLAIN:
        arms = [
            QLineF(x - across, y, x - pick, y),
            QLineF(x + pick, y, x + across, y),
            QLineF(x, y - down, x, y - pick),
            QLineF(x, y + pick, x, y + down),
        ]
    else:
        arms = []
        length = (across + down) / 2
        for angle in axes:
            # Screen Y grows down; an upright arm exactly upright, crisp.
            dx, dy = round(math.cos(angle), 12), round(-math.sin(angle), 12)
            # Leaving the pick box where the arm crosses its side.
            gap = pick / max(abs(dx), abs(dy))
            reach = max(length, gap)
            for sign in (-1.0, 1.0):
                arms.append(
                    QLineF(
                        x + sign * gap * dx,
                        y + sign * gap * dy,
                        x + sign * reach * dx,
                        y + sign * reach * dy,
                    )
                )
    box = QRectF(x - pick, y - pick, 2 * pick, 2 * pick)
    sides = [
        QLineF(box.topLeft(), box.topRight()),
        QLineF(box.topRight(), box.bottomRight()),
        QLineF(box.bottomRight(), box.bottomLeft()),
        QLineF(box.bottomLeft(), box.topLeft()),
    ]
    if selecting:
        return sides
    return [line for line in arms if line.length() > 0] + sides


def crosshair_rects(
    style: Crosshair,
    at: QPointF,
    area: QRectF,
    pick: float,
    selecting: bool = False,
    axes: tuple[float, float] = PLAIN,
) -> list[QRect]:
    """What a repaint must cover to draw or erase the crosshair: one thin
    rectangle per line, never the whole area (ADR 0029 D6); a slanted
    line's, the box around it."""
    return [
        QRectF(line.p1(), line.p2()).normalized().toAlignedRect().adjusted(-2, -2, 2, 2)
        for line in crosshair_lines(style, at, area, pick, selecting, axes)
    ]


def paint_crosshair(
    painter: QPainter,
    style: Crosshair,
    at: QPointF,
    area: QRectF,
    pick: float,
    background: QColor,
) -> None:
    """Paints the crosshair: one crisp logical pixel wide."""
    lines = crosshair_lines(style, at, area, pick)
    if not lines:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setPen(QPen(crosshair_color(style, background), 1))
    painter.drawLines(lines)
    painter.restore()


def crosshair_strokes(
    style: Crosshair,
    at: QPointF,
    area: QRectF,
    pick: float,
    background: QColor,
    selecting: bool = False,
    axes: tuple[float, float] = PLAIN,
) -> list[Stroke]:
    """The crosshair as the viewport's overlay draws it (ADR 0034 D4): one
    crisp logical pixel wide, as :func:`paint_crosshair` paints it; its
    slanted arms antialiased."""
    color = rgba(crosshair_color(style, background))
    return [
        Stroke(
            ((line.x1(), line.y1()), (line.x2(), line.y2())),
            color,
            1.0,
            crisp=line.x1() == line.x2() or line.y1() == line.y2(),
        )
        for line in crosshair_lines(style, at, area, pick, selecting, axes)
    ]
