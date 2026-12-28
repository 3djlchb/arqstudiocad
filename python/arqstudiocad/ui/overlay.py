"""What the viewport draws over the drawing, described once (ADR 0034 D4).

The selection, the highlight, the grips, rubber bands, snap markers, the
drop frame, the window, world axes and the crosshair are an :class:`Overlay`: strokes,
fills and labels in logical pixels, in the order they are painted; the
outlines of many entities are one item, which the core makes. The
controls in the viewport's corners (ADR 0050 D5) add filled convex
polygons and pictures: an image Qt painted (a slanted name, an icon) on
the parallelogram an affine map gives. The CPU
path paints it with ``QPainter`` over the rendered image (:func:`paint`);
the GPU path hands it to the view, which draws it with wgpu
(:func:`to_core`). One description, so the two cannot drift apart.
"""

import math
from array import array
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import chain
from typing import Any

import shiboken6
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QTransform,
)

#: A color with straight alpha, each part 0 to 255.
type RGBA = tuple[int, int, int, int]
#: A point in logical pixels, origin top-left, y down.
type XY = tuple[float, float]
#: Segments of a circle drawn as a polygon: a marker is a few pixels wide.
CIRCLE_SEGMENTS = 24
#: How wide the outline round an outlined text's letters is, in logical
#: pixels (ADR 0050 D3).
OUTLINE_WIDTH = 0.6


@dataclass(frozen=True)
class Stroke:
    """A polyline. ``dashed`` is Qt's DashLine: four widths on, two off;
    ``crisp`` draws whole pixels, unsmoothed (the crosshair)."""

    points: tuple[XY, ...]
    color: RGBA
    width: float = 1.0
    dashed: bool = False
    closed: bool = False
    crisp: bool = False


@dataclass(frozen=True)
class Fill:
    """A filled rectangle between two corners."""

    min: XY
    max: XY
    color: RGBA


@dataclass(frozen=True)
class Polygon:
    """A filled convex polygon, its corners in order, unsmoothed (a view
    cube's face, a bar's background)."""

    points: tuple[XY, ...]
    color: RGBA


@dataclass(frozen=True, eq=False)
class Picture:
    """An image on a parallelogram: its top-left corner at ``at``, its top
    edge along ``across`` and its left edge along ``down``, from ``at``.
    The image is in device pixels; the vectors are in logical ones, so a
    picture of a text painted at the screen's pixel ratio keeps it sharp."""

    image: QImage
    at: XY
    across: XY
    down: XY


#: An affine map as ``QTransform`` has it: m11, m12, m21, m22, dx, dy.
type AffineMap = tuple[float, float, float, float, float, float]


@dataclass(frozen=True, eq=False)
class Outlines:
    """The outlines of many entities, too many to be a :class:`Stroke` each:
    the core makes them. The GPU path only names the entities; the CPU path
    lays ``image()`` over the drawing, the whole view's, painted by the core.
    ``moved`` moves them in physical pixels, when they are being dragged."""

    entity_ids: tuple[int, ...]
    color: RGBA
    width: float
    moved: AffineMap | None
    image: Callable[[], QImage]


@dataclass(frozen=True)
class Label:
    """A text whose baseline starts at ``at``, as ``QPainter.drawText``,
    in the view's font, ``size`` points larger (the drafting tooltips')."""

    at: XY
    text: str
    color: RGBA
    size: int = 0


def sized_font(font: QFont, size: int) -> QFont:
    """``font``, ``size`` points larger or smaller, never unreadable."""
    if size == 0:
        return font
    larger = QFont(font)
    if font.pointSizeF() > 0:
        larger.setPointSizeF(max(5.0, font.pointSizeF() + size))
    else:  # a font set in pixels
        larger.setPixelSize(max(7, font.pixelSize() + round(size * 4 / 3)))
    return larger


@dataclass
class Overlay:
    """Strokes and fills in the order they are painted; labels over them."""

    items: list[Stroke | Fill | Polygon | Picture | Outlines] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)


def rgba(color: QColor) -> RGBA:
    """A ``QColor`` as an :data:`RGBA`."""
    return (color.red(), color.green(), color.blue(), color.alpha())


def circle(center: XY, r: float) -> tuple[XY, ...]:
    """A circle of radius ``r`` as a polygon, to draw closed."""
    x, y = center
    return tuple(
        (
            x + r * math.cos(2 * math.pi * i / CIRCLE_SEGMENTS),
            y + r * math.sin(2 * math.pi * i / CIRCLE_SEGMENTS),
        )
        for i in range(CIRCLE_SEGMENTS)
    )


def rectangle(a: XY, b: XY) -> tuple[XY, ...]:
    """The corners of the rectangle between ``a`` and ``b``, to draw closed."""
    (x0, y0), (x1, y1) = a, b
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


def marker(kind: str, at: XY, r: float, color: RGBA, width: float) -> list[Stroke]:
    """AutoCAD's AutoSnap glyph for a snap ``kind``, centred on ``at``."""
    x, y = at

    def line(*points: XY, closed: bool = False) -> Stroke:
        return Stroke(points, color, width, closed=closed)

    if kind == "END":
        return [line(*rectangle((x - r, y - r), (x + r, y + r)), closed=True)]
    if kind == "MID":
        return [line((x, y - r), (x + r, y + r), (x - r, y + r), closed=True)]
    if kind == "CEN":
        return [line(*circle(at, r), closed=True)]
    if kind == "QUA":
        return [line((x, y - r), (x + r, y), (x, y + r), (x - r, y), closed=True)]
    if kind == "INT":
        return [line((x - r, y - r), (x + r, y + r)), line((x - r, y + r), (x + r, y - r))]
    if kind == "APP":
        # Intersection's cross in a square, as AutoCAD's.
        return [
            line(*rectangle((x - r, y - r), (x + r, y + r)), closed=True),
            line((x - r, y - r), (x + r, y + r)),
            line((x - r, y + r), (x + r, y - r)),
        ]
    if kind == "PER":
        return [
            line((x - r, y + r), (x + r, y + r)),
            line((x - r, y + r), (x - r, y - r)),
            line((x - r, y), (x, y), (x, y + r)),
        ]
    if kind == "TAN":
        return [line(*circle(at, r), closed=True), line((x - r, y - r), (x + r, y - r))]
    if kind == "NOD":
        # A circle crossed.
        d = r * math.sqrt(0.5)
        return [
            line(*circle(at, r), closed=True),
            line((x - d, y - d), (x + d, y + d)),
            line((x - d, y + d), (x + d, y - d)),
        ]
    if kind == "GCE":
        # A circle with a cross through its middle.
        return [
            line(*circle(at, r), closed=True),
            line((x - r, y), (x + r, y)),
            line((x, y - r), (x, y + r)),
        ]
    if kind == "INS":
        # Two squares, one over the other's corner.
        h = r / 3
        return [
            line(
                (x - r, y - r),
                (x + h, y - r),
                (x + h, y - h),
                (x + r, y - h),
                (x + r, y + r),
                (x - h, y + r),
                (x - h, y + h),
                (x - r, y + h),
                closed=True,
            )
        ]
    if kind == "EXT":
        # A line running on in dashes, as AutoCAD's.
        return [
            line((x - r, y + r), (x - r / 3, y + r / 3)),
            line((x, y), (x + r / 3, y - r / 3)),
            line((x + 2 * r / 3, y - 2 * r / 3), (x + r, y - r)),
        ]
    if kind == "PAR":
        # Two parallel strokes.
        return [
            line((x - r, y + r / 2), (x + r / 2, y - r)),
            line((x - r / 2, y + r), (x + r, y - r / 2)),
        ]
    # NEA: an hourglass
    return [line((x - r, y - r), (x + r, y - r), (x - r, y + r), (x + r, y + r), closed=True)]


def picture_at(image: QImage, at: XY) -> Picture:
    """``image`` upright with its top-left corner at ``at``, at its own
    size in logical pixels (an icon's pixmap)."""
    size = image.deviceIndependentSize()
    return Picture(image, at, (size.width(), 0.0), (0.0, size.height()))


def text_picture(
    text: str,
    color: RGBA,
    font: QFont,
    ratio: float,
    center: XY,
    across: XY = (1.0, 0.0),
    down: XY = (0.0, 1.0),
    outline: RGBA | None = None,
) -> Picture | None:
    """``text`` painted by Qt at the screen's pixel ``ratio``, centred on
    ``center``, a logical pixel of it along ``across`` and ``down``: an
    affine map that slants and scales it onto a view cube's face. With an
    ``outline``, each letter is ringed in that color, about 0.6 px wide
    (the current face's name, ADR 0050 D3). ``None`` for an empty text."""
    metrics = QFontMetricsF(font)
    width, height = metrics.horizontalAdvance(text), metrics.height()
    if width <= 0 or height <= 0:
        return None
    pad = OUTLINE_WIDTH if outline is not None else 0.0
    width, height = width + 2 * pad, height + 2 * pad
    image = QImage(
        math.ceil(width * ratio),
        math.ceil(height * ratio),
        QImage.Format.Format_RGBA8888_Premultiplied,
    )
    image.fill(Qt.GlobalColor.transparent)
    image.setDevicePixelRatio(ratio)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if outline is None:
        painter.setFont(font)
        painter.setPen(QColor(*color))
        painter.drawText(QPointF(0, metrics.ascent()), text)
    else:
        path = QPainterPath()
        path.addText(QPointF(pad, pad + metrics.ascent()), font, text)
        # A stroke twice the outline's width, half of it under the fill.
        painter.strokePath(path, QPen(QColor(*outline), 2 * OUTLINE_WIDTH))
        painter.fillPath(path, QColor(*color))
    painter.end()
    (ax, ay), (dx, dy) = across, down
    at = (center[0] - (ax * width + dx * height) / 2, center[1] - (ay * width + dy * height) / 2)
    return Picture(image, at, (ax * width, ay * width), (dx * height, dy * height))


def _picture_transform(picture: Picture) -> QTransform:
    """The map from the image's device pixels to logical pixels."""
    w, h = picture.image.width(), picture.image.height()
    (ax, ay), (dx, dy) = picture.across, picture.down
    return QTransform(ax / w, ay / w, dx / h, dy / h, picture.at[0], picture.at[1])


#: shiboken6's view of C++ memory, which also takes a wrapped pointer, a size
#: and whether it is writable; its stub knows only ``VoidPtr(int)``.
_VoidPtr: Any = shiboken6.VoidPtr


def _polygon_by_points(points: tuple[XY, ...]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def _polygon_by_copy(points: tuple[XY, ...]) -> QPolygonF:
    """``points`` copied into the polygon's storage in one block, without a
    ``QPointF`` for each: Qt keeps a polygon's points as consecutive pairs of
    ``qreal``. Making those objects one by one was most of the time a busy
    overlay took to paint (STRETCH's preview of curved polylines)."""
    flat = array("d", chain.from_iterable(points))
    polygon = QPolygonF()
    polygon.resize(len(points))
    # data() wraps the address of the first point; Qt keeps ownership.
    storage = _VoidPtr(polygon.data(), len(flat) * flat.itemsize, True)
    memoryview(storage).cast("B")[:] = memoryview(flat).cast("B")
    return polygon


def _copy_is_exact() -> bool:
    """Whether a copied polygon equals one built point by point here: true
    where ``qreal`` is a double, as on every platform Qt ships for."""
    try:
        points = ((1.5, -2.25), (3e9, 0.1))
        return _polygon_by_copy(points) == _polygon_by_points(points)
    except (TypeError, ValueError):
        return False


_polygon = _polygon_by_copy if _copy_is_exact() else _polygon_by_points


def paint(painter: QPainter, overlay: Overlay) -> None:
    """Paints ``overlay`` with ``painter``, in logical pixels."""
    painter.save()
    style: tuple[RGBA, float, bool, bool] | None = None
    for item in overlay.items:
        if isinstance(item, Fill):
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.fillRect(QRectF(QPointF(*item.min), QPointF(*item.max)), QColor(*item.color))
            style = None
            continue
        if isinstance(item, Polygon):
            if len(item.points) >= 3:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(*item.color))
                painter.drawPolygon(_polygon(item.points))
            style = None
            continue
        if isinstance(item, Picture):
            image = item.image
            if image.width() > 0 and image.height() > 0:
                painter.save()
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.setTransform(_picture_transform(item), True)
                source = QRectF(0, 0, image.width(), image.height())
                painter.drawImage(source, image, source)
                painter.restore()
            style = None
            continue
        if isinstance(item, Outlines):
            painter.drawImage(0, 0, item.image())
            continue
        if len(item.points) < 2:
            continue
        # The painter's state changes only with the style: strokes come in
        # runs of one style (the outlines of a selection, of a preview).
        if style != (item.color, item.width, item.dashed, item.crisp):
            style = (item.color, item.width, item.dashed, item.crisp)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, not item.crisp)
            pen = QPen(QColor(*item.color), item.width)
            if item.dashed:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        polygon = _polygon(item.points)
        if item.closed:
            painter.drawPolygon(polygon)
        else:
            painter.drawPolyline(polygon)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = painter.font()
    for label in overlay.labels:
        painter.setFont(sized_font(font, label.size))
        painter.setPen(QColor(*label.color))
        painter.drawText(QPointF(*label.at), label.text)
    painter.restore()


def to_core(
    overlay: Overlay, font: QFont, ratio: float
) -> tuple[list[tuple[object, ...]], list[tuple[int, int, int, int, bytes]]]:
    """``overlay`` as ``CadView.present`` takes it: the items as tagged
    tuples, the labels painted by Qt into premultiplied images at physical
    pixels, so their text, font and direction stay Qt's."""
    items: list[tuple[object, ...]] = []
    for item in overlay.items:
        if isinstance(item, Fill):
            items.append(("fill", item.min, item.max, item.color))
        elif isinstance(item, Polygon):
            items.append(("polygon", list(item.points), item.color))
        elif isinstance(item, Outlines):
            items.append(("outlines", item.entity_ids, item.color, item.width, item.moved))
        elif isinstance(item, Picture):
            image = item.image.convertToFormat(QImage.Format.Format_RGBA8888_Premultiplied)
            if image.width() > 0 and image.height() > 0:
                items.append(
                    (
                        "picture",
                        image.width(),
                        image.height(),
                        # 32 bits a pixel: Qt's rows carry no padding.
                        bytes(image.constBits()),
                        item.at,
                        item.across,
                        item.down,
                    )
                )
        else:
            items.append(
                (
                    "stroke",
                    list(item.points),
                    item.color,
                    item.width,
                    item.dashed,
                    item.closed,
                    item.crisp,
                )
            )
    labels = [_label_image(label, font, ratio) for label in overlay.labels]
    return items, [label for label in labels if label is not None]


def _label_image(
    label: Label, font: QFont, ratio: float
) -> tuple[int, int, int, int, bytes] | None:
    font = sized_font(font, label.size)
    metrics = QFontMetricsF(font)
    width = math.ceil(metrics.horizontalAdvance(label.text) * ratio) + 2
    height = math.ceil(metrics.height() * ratio)
    if width <= 2 or height <= 0:
        return None
    image = QImage(width, height, QImage.Format.Format_RGBA8888_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    image.setDevicePixelRatio(ratio)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setFont(font)
    painter.setPen(QColor(*label.color))
    painter.drawText(QPointF(0, metrics.ascent()), label.text)
    painter.end()
    x, y = label.at
    return (
        round(x * ratio),
        round((y - metrics.ascent()) * ratio),
        width,
        height,
        bytes(image.constBits()),
    )
