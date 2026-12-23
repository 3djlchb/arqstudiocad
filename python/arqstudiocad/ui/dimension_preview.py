"""The preview of a dimension style (ADR 0059 delivery 8): a shape with its
dimensions, made by the core's generator and drawn here with the style's
colors, lineweights, linetypes and text font, as the values stand.

A color of its own is drawn as it is; ByBlock and ByLayer, which depend on
the dimension, in the house orange, which tells the dimensions from the
shape (the approved mockup's). A linetype is drawn at a sample's scale, as
in the linetype lists: at the drawing's it could be too fine to see. A
TrueType text is drawn in its font, though the drawing's texts keep the
built-in stroke font until milestone 04.7, as in the Text Styles dialog;
an SHX one in the stroke font."""

import math
from collections.abc import Mapping

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadColor, CadDocument, CadError
from arqstudiocad.ui.dialog_look import accent

type SampleLine = tuple[str, str, bool, list[tuple[float, float]]]
type SampleText = tuple[str, tuple[float, float], float, float]

#: The variables with the color and the lineweight of each part of it.
COLORS = {"line": "DIMCLRD", "extension": "DIMCLRE", "text": "DIMCLRT"}
WEIGHTS = {"line": "DIMLWD", "extension": "DIMLWE"}
#: A line with no width of its own, in pixels.
THIN = 1.2
#: AutoCAD's screen, 96 pixels to the inch (ADR 0047 D3), for a width in
#: hundredths of a millimetre.
PIXELS = 96 / 25.4 / 100
#: How long a linetype's pattern is drawn, once through.
PATTERN = 18.0


def dash_pattern(pattern: list[float], width: float) -> list[float]:
    """A linetype's ``pattern`` (dashes above 0, gaps under it, dots 0) as
    a pen ``width`` pixels wide takes it, :data:`PATTERN` pixels long;
    empty when it is continuous."""
    period = sum(abs(length) for length in pattern)
    if period <= 0 or all(length >= 0 for length in pattern):
        return []
    # A pen starts with a dash.
    first = next((i for i, length in enumerate(pattern) if length >= 0), None)
    if first is None:
        return []
    dashes: list[float] = []
    drawing = False
    for length in pattern[first:] + pattern[:first]:
        pixels = max(abs(length) * PATTERN / period, 1.0) / width
        if (length >= 0) == drawing:
            dashes[-1] += pixels
        else:
            dashes.append(pixels)
            drawing = not drawing
    if len(dashes) % 2:  # it ends as it starts: one dash
        dashes[0] += dashes.pop()
    return dashes


class DimensionPreview(QWidget):
    """A style's sample, drawn anew with each value changed."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dimension_style_preview")
        self.setMinimumSize(260, 200)
        self._document: CadDocument | None = None
        self.style_name = ""
        #: Values not set yet, drawn instead of the style's (Modify).
        self.settings: Mapping[str, object] | None = None

    def show_style(
        self,
        document: CadDocument,
        name: str,
        settings: Mapping[str, object] | None = None,
    ) -> None:
        self._document, self.style_name, self.settings = document, name, settings
        self.update()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(320, 240)

    def sample(self) -> tuple[list[SampleLine], list[SampleText]]:
        """What it draws, in its own pixels; nothing without a style."""
        if self._document is None or not self.style_name:
            return [], []
        try:
            return self._document.dimension_style_preview(
                self.style_name,
                self.width(),
                self.height(),
                None if self.settings is None else dict(self.settings),  # type: ignore[arg-type]
            )
        except CadError:
            return [], []

    def lines(self) -> list[list[tuple[float, float]]]:
        """The sample's lines alone."""
        return [points for _part, _linetype, _filled, points in self.sample()[0]]

    def values(self) -> Mapping[str, object]:
        """The style's variables as they are drawn."""
        if self.settings is not None:
            return self.settings
        if self._document is None or not self.style_name:
            return {}
        try:
            return self._document.dimension_style_settings(self.style_name)
        except CadError:
            return {}

    def ink(self, part: str, values: Mapping[str, object]) -> QColor:
        """The color ``part`` of the sample is drawn in."""
        if part not in COLORS:
            return self.palette().color(QPalette.ColorRole.Text)
        color = values.get(COLORS[part])
        if isinstance(color, CadColor) and color not in (CadColor.by_block(), CadColor.by_layer()):
            own = QColor(*color.display_rgb())
            # White on white, black on black: read as the theme's text.
            base = self.palette().color(QPalette.ColorRole.Base)
            if abs(own.lightness() - base.lightness()) < 24 and own.saturation() < 24:
                return self.palette().color(QPalette.ColorRole.Text)
            return own
        return accent(self.palette())

    @staticmethod
    def width_of(part: str, values: Mapping[str, object]) -> float:
        """How thick ``part`` is drawn, in pixels: in proportion to its
        lineweight, so each one is told from the next."""
        weight = values.get(WEIGHTS.get(part, ""))
        if not isinstance(weight, int) or weight < 0:
            return THIN
        return max(1.0, weight * PIXELS)

    def _patterns(self) -> dict[str, list[float]]:
        if self._document is None:
            return {}
        definitions = self._document.get_linetype_definitions()
        return {name.casefold(): pattern for name, _description, pattern in definitions}

    def _text_look(self, values: Mapping[str, object]) -> tuple[str, float, float]:
        """The text style's TrueType family (none: the stroke font), width
        factor and oblique angle."""
        name = values.get("DIMTXSTY")
        if self._document is None or not isinstance(name, str):
            return "", 1.0, 0.0
        style = self._document.text_style(name)
        if style is None:
            return "", 1.0, 0.0
        return style.font_family, style.width_factor, style.oblique

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.setClipRect(self.rect().adjusted(1, 1, -1, -1))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lines, texts = self.sample()
        values = self.values()
        patterns = self._patterns()
        family, width_factor, oblique = self._text_look(values)
        # A text with format codes (a stacked fraction) is laid out by the
        # core alone, in strokes.
        lettered = bool(family) and not any(c in text[0] for text in texts for c in "\\{")
        for part, linetype, filled, points in lines:
            if part == "text" and lettered:
                continue
            ink, width = self.ink(part, values), self.width_of(part, values)
            shape = QPolygonF([QPointF(x, y) for x, y in points])
            if filled:
                painter.setPen(QPen(ink, 0.5))
                painter.setBrush(ink)
                painter.drawPolygon(shape)
                continue
            pen = QPen(ink, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pattern = patterns.get(linetype.casefold(), []) if part in WEIGHTS else []
            if dashes := dash_pattern(pattern, width):
                pen.setDashPattern(dashes)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPolyline(shape)
        if lettered:
            painter.setPen(self.ink("text", values))
            for text in texts:
                letter(painter, text, family, width_factor, oblique)
        painter.end()


def letter(
    painter: QPainter, text: SampleText, family: str, width_factor: float, oblique: float
) -> None:
    """Draws ``text`` in ``family``, its capitals as tall as it says."""
    says, (x, y), height, angle = text
    font = QFont(family)
    font.setPixelSize(100)  # drawn scaled: whole pixels would make steps
    metrics = QFontMetricsF(font)
    capitals = metrics.capHeight() or 70.0
    scale = height / capitals
    if not 0 < scale < math.inf:
        return
    painter.save()
    painter.setFont(font)
    painter.translate(x, y)
    painter.rotate(-math.degrees(angle))
    painter.shear(-math.tan(oblique), 0)
    painter.scale(scale * width_factor, scale)
    painter.drawText(QPointF(-metrics.horizontalAdvance(says) / 2, capitals / 2), says)
    painter.restore()
