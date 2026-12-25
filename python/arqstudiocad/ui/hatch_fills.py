"""What there is to fill a hatch with, and its picture: the patterns, the
gradients and the colors, the bundled ones and the user's, for the Hatch tab
(ADR 0070 D4) and for the hatch manager (D2)."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette, QPen, QPixmap

from arqstudiocad.core import CadColor, CadDocument, CadLayerInfo, gradient_shades
from arqstudiocad.hatch_patterns import HatchPattern, PatternLine, pictured_span
from arqstudiocad.hatch_settings import GRADIENTS, GradientFill, HatchSettings, SolidFill
from arqstudiocad.i18n import tr
from arqstudiocad.ui.color_picker import color_name
from arqstudiocad.ui.panel_style import steady_icon
from arqstudiocad.ui.pattern_picture import paint_pattern
from arqstudiocad.ui.pattern_texts import BUNDLED, MINE, described, gradient_names

#: How much of what suits a pattern is seen in a card, and in one how wide.
CARD_PART, CARD_WIDTH = 0.4, 58
#: How much of a card a small icon shows at least, and how many pixels each of
#: its own has, for a dense screen.
ICON_PART, ICON_RATIO = 0.7, 2


@dataclass(frozen=True, eq=False)
class Fill:
    """Something to fill with, by its ``name``: a pattern, a gradient's name
    in the files, a color, None for the current one, or one of the user's."""

    name: str
    says: str
    group: str
    value: HatchPattern | SolidFill | GradientFill | str | CadColor | None


def pattern_fills(patterns: Iterable[tuple[str, HatchPattern]]) -> list[Fill]:
    """The ``patterns``, each with its group."""
    return [Fill(p.name, described(p), group, p) for group, p in patterns]


def gradient_fills(mine: Iterable[GradientFill]) -> list[Fill]:
    """The nine gradients, in the hatch's colors, and the user's."""
    names = gradient_names()
    return [Fill(name, names[name], BUNDLED, name) for name in GRADIENTS] + _own(mine)


def solid_fills(colors: Iterable[CadColor | None], mine: Iterable[SolidFill]) -> list[Fill]:
    """The ``colors`` and the user's."""
    return [
        Fill(color_says(color), color_says(color), BUNDLED, color)
        for color in dict.fromkeys(colors)
    ] + _own(mine)


def _own(mine: Iterable[SolidFill | GradientFill]) -> list[Fill]:
    return [Fill(each.name, each.name, MINE, each) for each in mine]


def filled(fills: Sequence[Fill], settings: HatchSettings) -> Fill | None:
    """The one of ``fills`` that ``settings`` have, of the kind they are
    now: the user's before the bundled one it was made from."""
    if settings.kind == "pattern" and settings.pattern is not None:
        name = settings.pattern.name.upper()
        return next(
            (
                fill
                for fill in fills
                if isinstance(fill.value, HatchPattern) and fill.name.upper() == name
            ),
            None,
        )
    if settings.kind not in ("solid", "gradient"):
        return None
    for fill in fills:
        if isinstance(fill.value, SolidFill | GradientFill) and settings.is_with(fill.value):
            return fill
    now = settings.gradient if settings.kind == "gradient" else settings.color
    return next((fill for fill in fills if fill.value == now), None)


def fill_with(settings: HatchSettings, fill: Fill) -> None:
    """Makes ``settings`` fill with ``fill``."""
    if isinstance(fill.value, HatchPattern | SolidFill | GradientFill):
        settings.fill_with(fill.value)
    elif isinstance(fill.value, str):
        settings.kind, settings.gradient = "gradient", fill.value
    else:
        settings.kind, settings.color = "solid", fill.value


def color_says(color: CadColor | None) -> str:
    """The name of a color of the lists; None is the current one."""
    return tr("Current color") if color is None else color_name(color)


def title_of(settings: HatchSettings, now: Fill | None) -> str:
    """What the hatch is filled with, the group's name; ``now`` is the one
    of the gallery."""
    if settings.kind == "gradient":
        says = gradient_names()[settings.gradient] if now is None else now.says
        return tr("Gradient: {name}", name=says)
    if settings.kind == "solid" and settings.color is None:
        return color_says(None)
    if settings.kind == "solid":
        return tr("Color: {name}", name=color_says(settings.color) if now is None else now.says)
    if settings.kind == "lines" or settings.pattern is None:
        return tr("Lines")
    return described(settings.pattern)


def layer_of(settings: HatchSettings, document: CadDocument) -> CadLayerInfo:
    """The layer the hatch goes to."""
    current = document.current_layer
    layers = [] if settings.layer is None else document.get_layers(count_objects=False)
    return next((layer for layer in layers if layer.name == settings.layer), current)


def plain_color(
    color: CadColor | None, settings: HatchSettings, document: CadDocument | None
) -> CadColor:
    """``color`` as the hatch would have it: ByLayer is its layer's. White
    is the one of no drawing."""
    if color is None and document is not None:
        color = document.current_color
    if color is not None and color.kind == "bylayer" and document is not None:
        color = layer_of(settings, document).color
    if color is None or (color.index is None and color.rgb is None):
        return CadColor.from_index(7)
    return color


def seen_color(
    color: CadColor | None, settings: HatchSettings, document: CadDocument | None
) -> QColor:
    """:func:`plain_color`, as it is seen."""
    return QColor(*plain_color(color, settings, document).display_rgb())


def gradient_picture(gradient: GradientFill, size: QSize) -> QImage:
    """``gradient`` in an image of ``size`` pixels."""
    width, height = size.width(), size.height()
    shades = gradient_shades(gradient.figure, gradient.angle, gradient.centered, width, height)
    if shades is None:
        return QImage()
    # Each shade is a place between the two colors: a palette of 256.
    image = QImage(shades, width, height, width, QImage.Format.Format_Indexed8)
    first, second = (color.display_rgb() for color in gradient.colors)

    def between(at: float) -> int:
        red, green, blue = (round(a + (b - a) * at) for a, b in zip(first, second, strict=True))
        return QColor(red, green, blue).rgb()

    image.setColorTable([between(each / 255) for each in range(256)])
    return image.convertToFormat(QImage.Format.Format_RGB32)


def gradient_of(settings: HatchSettings, name: str = "") -> GradientFill:
    """The gradient ``settings`` have, under ``name``."""
    return GradientFill(name, settings.gradient, settings.colors, settings.angle, settings.centered)


def fill_icon(
    settings: HatchSettings, sizes: QSize | tuple[QSize, ...], palette: QPalette
) -> QIcon:
    """What ``settings`` fill with, for a list or a tool, in each of
    ``sizes``: its strokes in the color they say, or in the text's when it is
    the layer's. It is drawn once."""
    given = (settings.kind, settings.pattern, settings.angle, settings.double, settings.gradient)
    colors = (settings.colors, settings.centered, settings.background)
    ink, own = palette.text().color(), settings.color
    if own is not None and (own.rgb is not None or own.index not in (None, 7)):
        ink = QColor(*own.display_rgb())
    each = (sizes,) if isinstance(sizes, QSize) else sizes
    pixels = tuple((size.width(), size.height()) for size in each)
    return _icon(given, colors, pixels, ink.rgb(), palette.base().color().rgb())


@lru_cache(maxsize=1024)
def _icon(given: Any, colors: Any, sizes: Any, ink: int, base: int) -> QIcon:
    return steady_icon(*(_small(given, colors, wide, high, ink, base) for wide, high in sizes))


def _small(given: Any, colors: Any, width: int, height: int, ink: int, base: int) -> QPixmap:
    kind, pattern, angle, double, figure = given
    pair, centered, background = colors
    picture = QPixmap(QSize(width, height) * ICON_RATIO)
    picture.setDevicePixelRatio(ICON_RATIO)
    picture.fill(QColor(base) if background is None else QColor(*background.display_rgb()))
    painter = QPainter(picture)
    rect = QRect(0, 0, width, height)
    if kind == "solid":
        painter.fillRect(rect, QColor(ink))
    elif kind == "gradient":
        shown = GradientFill("", figure, pair, angle, centered)
        painter.drawImage(rect, gradient_picture(shown, picture.size()))
    else:
        if kind == "lines" or pattern is None:
            turns = (0.0, math.pi / 2) if double else (0.0,)
            families = (PatternLine(turn, (0.0, 0.0), 0.0, 1.0) for turn in turns)
            pattern = HatchPattern("", "", tuple(families))
        # As many strokes to the pixel as a card of the tab, with a whole tile.
        part = CARD_PART * max(width / CARD_WIDTH, ICON_PART)
        span = pictured_span(pattern.lines) * part
        paint_pattern(painter, rect, pattern, span, QColor(ink), angle=angle)
    painter.setPen(QPen(QColor(128, 128, 128), 1))
    painter.drawRect(QRect(0, 0, width - 1, height - 1))
    painter.end()
    return picture


def card(
    fill: Fill,
    settings: HatchSettings,
    document: CadDocument | None,
    size: QSize,
    palette: QPalette,
    ratio: float,
) -> QPixmap:
    """The picture of ``fill``: a bundled gradient has the hatch's colors."""
    picture = QPixmap(size * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(palette.base().color())
    painter = QPainter(picture)
    rect, value = QRect(QPoint(0, 0), size), fill.value
    if isinstance(value, str):
        value = GradientFill("", value, settings.colors, 0.0, settings.centered)
    if isinstance(value, HatchPattern):
        span = pictured_span(value.lines) * CARD_PART * size.width() / CARD_WIDTH
        paint_pattern(painter, rect, value, span, palette.text().color())
    elif isinstance(value, GradientFill):
        painter.drawImage(rect, gradient_picture(value, picture.size()))
    else:
        color = value.color if isinstance(value, SolidFill) else value
        painter.fillRect(rect, seen_color(color, settings, document))
    painter.end()
    return picture
