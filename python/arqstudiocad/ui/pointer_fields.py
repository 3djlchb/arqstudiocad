"""Dynamic Input's fields. Dimensional input's are on the rubber band
(:mod:`arqstudiocad.ui.dimension_fields`) where they fit. Pointer input's
are beside the cursor (ADR 0062 D2, delivery 1),
drawn as an overlay over the drawing as tracking's tooltip is (ADR 0050):
one box a field, side by side, above and to the right of the cursor, so
AutoSnap's tooltip keeps its place below. The current field in the theme's
selection colors; the others in its tooltip colors; a locked one with a
padlock. A field shows what is typed in it, else the cursor's value.
The command's prompt goes before them (delivery 3), with an arrow when it
has options."""

from typing import NamedTuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPalette

from arqstudiocad.dynamic_input import PointerInput
from arqstudiocad.ui.dimension_fields import Box, boxes_meet, dimension_layout
from arqstudiocad.ui.overlay import (
    RGBA,
    Fill,
    Label,
    Overlay,
    Polygon,
    Stroke,
    rectangle,
    rgba,
    sized_font,
)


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
#: The options' arrow, and its room after the prompt.
ARROW_WIDTH = 8.0
ARROW_ROOM = ARROW_WIDTH + 5.0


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


class PromptTip(NamedTuple):
    """The command's prompt beside the cursor (``DYNPROMPT``); with
    ``options``, an arrow says the Down key opens them."""

    text: str
    options: bool = False


class TooltipLook:
    """How the drafting tooltips are drawn: the theme's colors, the text
    ``size`` points larger than ``font`` and the background transparent,
    percent (``TOOLTIPSIZE``, ``TOOLTIPTRANSPARENCY``). The text stays
    opaque, so it can always be read."""

    def __init__(self, font: QFont, palette: QPalette, size: int = 0, transparency: int = 0):
        self.size = size
        self.metrics = QFontMetricsF(sized_font(font, size))
        self.border = self.ink = rgba(palette.toolTipText().color())
        self.back = _seen_through(palette.toolTipBase().color(), transparency)
        self.current_ink = rgba(palette.highlightedText().color())
        self.current_back = _seen_through(palette.highlight().color(), transparency)


def _seen_through(color: QColor, transparency: int) -> RGBA:
    red, green, blue, alpha = rgba(color)
    return red, green, blue, round(alpha * (100 - transparency) / 100)


def tooltip_box(
    out: Overlay, look: TooltipLook, box: Box, text: str, current: bool = False
) -> None:
    """One tooltip: ``text`` in ``box``, bordered."""
    x, y, width, height = box
    corners = ((x, y), (x + width, y + height))
    out.items.append(Fill(*corners, look.current_back if current else look.back))
    out.items.append(Stroke(rectangle(*corners), look.border, 1.0, closed=True, crisp=True))
    baseline = (x + FIELD_PADDING, y + FIELD_PADDING + look.metrics.ascent())
    out.labels.append(Label(baseline, text, look.current_ink if current else look.ink, look.size))


def dynamic_input_items(
    out: Overlay,
    look: TooltipLook,
    anchor: tuple[float, float],
    view: tuple[float, float],
    prompt: PromptTip | None = None,
    pointer: PointerInput | None = None,
    live: tuple[str, ...] = (),
    degrees: bool = False,
    band: Band | None = None,
) -> Box | None:
    """The prompt and the fields into ``out``: the fields on ``band``,
    dimensional input's, if they fit there; the rest in a row beside the
    cursor, the prompt first. The prompt's box, if it is shown."""
    pad = FIELD_PADDING
    height = look.metrics.height() + 2 * pad
    texts = field_texts(pointer, live, degrees) if pointer is not None else []
    locked = pointer.locked if pointer is not None else []
    widths = [
        max(FIELD_MIN_WIDTH, look.metrics.horizontalAdvance(text) + 2 * pad)
        + (LOCK_ROOM if lock else 0.0)
        for text, lock in zip(texts, locked, strict=True)
    ]
    boxes: list[Box] | None = None
    if band is not None and pointer is not None:
        sizes: dict[str, tuple[float, float]] = {
            kind: (w, height) for kind, w in zip(pointer.kinds, widths, strict=True)
        }
        layout = dimension_layout(band.base, band.to, sizes, band.sweep, view)
        if layout is not None:
            out.items.extend(Stroke(line, band.color, 1.0, dashed=True) for line in layout.lines)
            boxes = layout.boxes
    box: Box | None = None
    if prompt is not None:
        room = view[0] - (sum(widths) + FIELD_GAP * len(widths) if boxes is None else 0.0)
        arrow = ARROW_ROOM if prompt.options else 0.0
        text = look.metrics.elidedText(
            prompt.text, Qt.TextElideMode.ElideRight, max(0.0, room - 2 * pad - arrow)
        )
        width = look.metrics.horizontalAdvance(text) + 2 * pad + arrow
        if boxes is None:
            box, *boxes = field_boxes([width, *widths], height, anchor, view)
        else:
            box = _clear_of(boxes, (width, height), anchor, view)
        # Never off the view's left: the start is what says most.
        shift = max(0.0, -box[0])
        box = (box[0] + shift, *box[1:])
        tooltip_box(out, look, box, text)
        if prompt.options:
            _arrow(out, box[0] + width - pad - ARROW_WIDTH, box[1] + height / 2, look.ink)
    elif boxes is None:
        boxes = field_boxes(widths, height, anchor, view)
    for i, place in enumerate(boxes):
        current = pointer is not None and i == pointer.index
        tooltip_box(out, look, place, texts[i], current)
        if locked[i]:
            ink = look.current_ink if current else look.ink
            _padlock(out, place[0] + place[2] - pad - LOCK_WIDTH, place[1] + height / 2, ink)
    return box


def _clear_of(
    taken: list[Box],
    size: tuple[float, float],
    anchor: tuple[float, float],
    view: tuple[float, float],
) -> Box:
    """Beside the cursor, off the fields on the band: its upper right, else
    another corner of it; the upper right if every one is taken."""
    first = field_boxes([size[0]], size[1], anchor, view)[0]
    (dx, dy), (width, height) = FIELD_OFFSET, size
    left, up, down = anchor[0] - dx - width, anchor[1] - dy - height, anchor[1] + dy
    corners = [(left, up), (left, down), (anchor[0] + dx, down)]
    for box in (first, *((x, y, width, height) for x, y in corners)):
        inside = box[0] >= 0 and box[1] >= 0
        inside = inside and box[0] + width <= view[0] and box[1] + height <= view[1]
        if inside and not any(boxes_meet(box, other) for other in taken):
            return box
    return first


def _arrow(out: Overlay, left: float, middle: float, color: RGBA) -> None:
    """The Down arrow's sign: a small triangle."""
    right, top = left + ARROW_WIDTH, middle - ARROW_WIDTH / 4
    tip = (left + ARROW_WIDTH / 2, middle + ARROW_WIDTH / 4)
    out.items.append(Polygon(((left, top), (right, top), tip), color))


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
