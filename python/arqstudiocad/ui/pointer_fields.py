"""Dynamic Input's fields. Dimensional input's are on the rubber band
(:mod:`arqstudiocad.ui.dimension_fields`) where they fit. Pointer input's
are beside the cursor (ADR 0062 D2, delivery 1),
drawn as an overlay over the drawing as tracking's tooltip is (ADR 0050):
one box a field, side by side, above and to the right of the cursor, so
AutoSnap's tooltip keeps its place below. The current field in the theme's
selection colors; the others in its tooltip colors; a locked one with a
padlock. A field shows what is typed in it, else the cursor's value."""

from typing import NamedTuple

from PySide6.QtGui import QFontMetricsF, QPalette

from arqstudiocad.dynamic_input import PointerInput
from arqstudiocad.ui.dimension_fields import dimension_layout
from arqstudiocad.ui.overlay import RGBA, Fill, Label, Overlay, Stroke, rectangle, rgba


class Band(NamedTuple):
    """The rubber band dimensional input measures: its ends in pixels, its
    angle's arc (:func:`arqstudiocad.dynamic_input.angle_sweep`) and the
    color of its dotted lines."""

    base: tuple[float, float]
    to: tuple[float, float]
    sweep: tuple[float, float]
    color: RGBA


#: Where the fields go from the cursor: right, and up past their height.
FIELD_OFFSET = (16.0, 12.0)
#: Inside each box, and between two.
FIELD_PADDING = 3.0
FIELD_GAP = 4.0
#: The narrowest a field is, so it does not jump while typed into.
FIELD_MIN_WIDTH = 56.0
#: The padlock's width, and its room after the text.
LOCK_WIDTH = 7.0
LOCK_ROOM = LOCK_WIDTH + 4.0


def field_texts(pointer: PointerInput, live: tuple[str, ...], degrees: bool) -> list[str]:
    """What each field shows: typed, with the prefix before the first,
    else the cursor's value, an angle in degrees marked so."""
    shown = []
    for i, (kind, typed) in enumerate(zip(pointer.kinds, pointer.texts, strict=True)):
        text = typed or (live[i] if i < len(live) else "")
        if not typed and kind == "angle" and degrees:
            text += "°"
        if i == 0 and pointer.prefix:
            text = pointer.prefix + typed
        shown.append(text)
    return shown


def field_boxes(
    widths: list[float],
    height: float,
    anchor: tuple[float, float],
    view: tuple[float, float],
) -> list[tuple[float, float, float, float]]:
    """Each field's box ``(x, y, width, height)``: side by side from the
    cursor's upper right, the other side where the view ends."""
    total = sum(widths) + FIELD_GAP * (len(widths) - 1)
    dx, dy = FIELD_OFFSET
    x, y = anchor[0] + dx, anchor[1] - dy - height
    if x + total > view[0]:
        x = anchor[0] - dx - total
    if y < 0.0:
        y = anchor[1] + dy
    boxes = []
    for width in widths:
        boxes.append((x, y, width, height))
        x += width + FIELD_GAP
    return boxes


def pointer_field_items(
    out: Overlay,
    pointer: PointerInput,
    live: tuple[str, ...],
    anchor: tuple[float, float],
    view: tuple[float, float],
    metrics: QFontMetricsF,
    palette: QPalette,
    degrees: bool,
    band: Band | None = None,
) -> None:
    """The fields into ``out``: on ``band``, dimensional input's, if they
    fit there; else beside the cursor."""
    texts = field_texts(pointer, live, degrees)
    pad = FIELD_PADDING
    widths = [
        max(FIELD_MIN_WIDTH, metrics.horizontalAdvance(text) + 2 * pad)
        + (LOCK_ROOM if locked else 0.0)
        for text, locked in zip(texts, pointer.locked, strict=True)
    ]
    height = metrics.height() + 2 * pad
    plain = rgba(palette.toolTipBase().color()), rgba(palette.toolTipText().color())
    current = rgba(palette.highlight().color()), rgba(palette.highlightedText().color())
    border = rgba(palette.toolTipText().color())
    layout = None
    if band is not None:
        sizes: dict[str, tuple[float, float]] = {
            kind: (w, height) for kind, w in zip(pointer.kinds, widths, strict=True)
        }
        layout = dimension_layout(band.base, band.to, sizes, band.sweep, view)
    if layout is not None and band is not None:
        out.items.extend(Stroke(line, band.color, 1.0, dashed=True) for line in layout.lines)
        boxes = layout.boxes
    else:
        boxes = field_boxes(widths, height, anchor, view)
    for i, (x, y, width, h) in enumerate(boxes):
        back, ink = current if i == pointer.index else plain
        corners = ((x, y), (x + width, y + h))
        out.items.append(Fill(*corners, back))
        out.items.append(Stroke(rectangle(*corners), border, 1.0, closed=True, crisp=True))
        out.labels.append(Label((x + pad, y + pad + metrics.ascent()), texts[i], ink))
        if pointer.locked[i]:
            _padlock(out, x + width - pad - LOCK_WIDTH, y + h / 2, ink)


def _padlock(out: Overlay, left: float, middle: float, color: tuple[int, int, int, int]) -> None:
    """A small padlock: its body, and its shackle over it."""
    w = LOCK_WIDTH
    out.items.append(Fill((left, middle - 1.0), (left + w, middle + 4.0), color))
    shackle = (
        (left + 1.5, middle - 1.0),
        (left + 1.5, middle - 3.5),
        (left + w / 2, middle - 5.0),
        (left + w - 1.5, middle - 3.5),
        (left + w - 1.5, middle - 1.0),
    )
    out.items.append(Stroke(shackle, color, 1.0))
