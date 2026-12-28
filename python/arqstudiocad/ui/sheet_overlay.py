"""What is drawn over a layout's sheet for its viewports (ADR 0072 D4): the
scale of the one entered and of those selected, the one being placed or
stretched, and, over a viewport maximized, the way back."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage

from arqstudiocad.core import CadDocument
from arqstudiocad.events import Drag
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import scale_text
from arqstudiocad.ui.overlay import (
    RGBA,
    Fill,
    Label,
    Overlay,
    Picture,
    Polygon,
    Stroke,
    rectangle,
    rgba,
)
from arqstudiocad.ui.view_cube import Hit

if TYPE_CHECKING:
    from arqstudiocad.ui.viewport import Viewport

#: The accent of what a viewport says of itself, and the ink over it.
ACCENT: RGBA = (255, 138, 31, 255)
INK: RGBA = (30, 30, 30, 255)
#: The room round a tag's text, across and up, in logical pixels.
PADDING = (6.0, 3.0)
#: How far over its viewport a tag is.
APART = 4.0
#: How wide the border of a viewport maximized is.
BORDER = 3.0
#: How far under its middle the mark that opens a viewport's scales is, out
#: of the way of the one that moves it, and half its width.
SCALES_DROP = 22.0
SCALES_HALF = 8.0


def _box(font: QFont, text: str) -> tuple[float, float, float]:
    """How wide and high a tag with ``text`` is, and where its text goes."""
    metrics = QFontMetricsF(font)
    across, up = PADDING
    width = metrics.horizontalAdvance(text) + 2 * across
    return width, metrics.height() + 2 * up, up + metrics.ascent()


def _tag(out: Overlay, font: QFont, at: tuple[float, float], text: str) -> QRectF:
    """``text`` over the accent, its top left corner at ``at``."""
    width, height, base = _box(font, text)
    x, y = at
    out.items.append(Fill((x, y), (x + width, y + height), ACCENT))
    out.labels.append(Label((x + PADDING[0], y + base), text, INK))
    return QRectF(x, y, width, height)


def scale_tags(view: "Viewport", out: Overlay, shown: set[int]) -> None:
    """The scale of each viewport of ``shown`` over its top left corner, and
    whether it is locked."""
    document, layout = view.document, view.layout_id
    if layout is None or not shown or not document.is_open:
        return  # closed, its view is drawn once more before it goes
    ratio = view.devicePixelRatioF()
    places = {window: box for window, box, _ in view.view.sheet_windows()}
    font = view.font()
    for viewport in document.layout_viewports(layout):
        place = places.get(viewport.id)
        if viewport.id not in shown or place is None:
            continue
        text = scale_text(document, viewport)
        if viewport.locked:
            text = tr("{scale} · locked", scale=text)
        left, top, right, bottom = (side / ratio for side in place)
        if right < 0 or bottom < 0 or left > view.width() or top > view.height():
            continue
        _, height, _ = _box(font, text)
        # Still in sight while the corner is not.
        _tag(out, font, (max(left, 0.0), max(top - height - APART, 0.0)), text)


def maximized_items(view: "Viewport", out: Overlay) -> None:
    """The border of a viewport maximized, and its way back."""
    inset = BORDER / 2
    corners = rectangle((inset, inset), (view.width() - inset, view.height() - inset))
    out.items.append(Stroke(corners, ACCENT, BORDER, closed=True))
    text = tr("Restore Viewport")
    width, _, _ = _box(view.font(), text)
    _tag(out, view.font(), ((view.width() - width) / 2, BORDER), text)


def restore_hit(view: "Viewport", at: QPointF) -> Hit | None:
    """The way back, when ``at`` is on it."""
    text = tr("Restore Viewport")
    width, height, _ = _box(view.font(), text)
    left = (view.width() - width) / 2
    if not QRectF(left, BORDER, width, height).contains(at):
        return None
    corners = rectangle((left, BORDER), (left + width, BORDER + height))
    return Hit(("restore", None), corners, tip=tr("Goes back to the layout."))


def scales_mark(out: Overlay, at: QPointF, hot: bool, edge: RGBA) -> None:
    """The triangle that opens a viewport's scales."""
    x, y, half = at.x(), at.y(), SCALES_HALF
    corners = ((x - half, y - half * 0.6), (x + half, y - half * 0.6), (x, y + half * 0.8))
    color = rgba(QColor(*ACCENT).darker(140)) if hot else ACCENT
    out.items.append(Polygon(corners, color))
    out.items.append(Stroke(corners, edge, 1.0, closed=True))


def as_picture(picture: tuple[int, int, bytes]) -> QImage:
    """What a command keeps of a view, as an image of its own."""
    width, height, pixels = picture
    kind = QImage.Format.Format_RGBA8888_Premultiplied
    return QImage(pixels, width, height, 4 * width, kind).copy()


def placing_items(
    view: "Viewport", out: Overlay, dragged: Drag, target: tuple[float, float] | None
) -> None:
    """The viewport being made: the model framed for it so far; or what it
    shows, as large as it will be, about the cursor, with its scale."""
    if dragged.frame is not None:
        (x0, y0), (x1, y1) = dragged.frame
        corners = [view.screen_point(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        out.items.append(Stroke(tuple((p.x(), p.y()) for p in corners), ACCENT, 2.0, closed=True))
        return
    if dragged.size is None or target is None:
        return
    (x, y), (width, height) = target, dragged.size
    low = view.screen_point((x - width / 2, y - height / 2))
    high = view.screen_point((x + width / 2, y + height / 2))
    left, top, right, bottom = low.x(), high.y(), high.x(), low.y()
    if dragged.picture is not None:
        image = view.placed_picture(dragged.picture)
        out.items.append(Picture(image, (left, top), (right - left, 0.0), (0.0, bottom - top)))
    out.items.append(Stroke(rectangle((left, top), (right, bottom)), ACCENT, 2.0, closed=True))
    if dragged.label:
        _, tall, _ = _box(view.font(), dragged.label)
        _tag(out, view.font(), (left, top - tall - APART), dragged.label)


def stretching_items(
    view: "Viewport", out: Overlay, document: CadDocument, dragged: Drag, point: tuple[float, float]
) -> None:
    """A viewport as its corner's grip would leave it."""
    if dragged.grip is None:
        return
    index, _ = dragged.grip
    low, high = document.viewport_with_corner(dragged.entity_ids[0], index, point)
    a, b = view.screen_point(low), view.screen_point(high)
    out.items.append(Stroke(rectangle((a.x(), a.y()), (b.x(), b.y())), ACCENT, 2.0, closed=True))
