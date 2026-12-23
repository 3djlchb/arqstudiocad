"""The preview of a table to be made (TABLE, ADR 0069 D3): the core's
sample of it, in proportion, with the style's fills, borders and colors,
each cell saying its cell style where the name fits."""

import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPaintEvent, QPalette, QPen
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadColor
from arqstudiocad.tables import RowKind
from arqstudiocad.ui.dimension_preview import PIXELS

type Box = tuple[float, float, float, float]
#: What ``CadDocument.table_sample`` gives: the size, the fills, the borders
#: and where each cell's text goes, y down from the upper left corner.
type Sample = tuple[
    tuple[float, float],
    list[tuple[Box, CadColor]],
    list[tuple[Box, CadColor, int]],
    list[tuple[RowKind, tuple[float, float], int, float, float, CadColor]],
]

#: Its size, the margin round the table, and the most a small one grows.
SIZE, MARGIN, MOST_SCALE = QSize(558, 340), 12, 2.0
#: A border with no width of its own, and the least readable text, in pixels.
THIN, LEAST_TEXT = 1.0, 5.0


class TablePreview(QWidget):
    """A table's sample, drawn anew with each change."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("table_preview")
        self.setFixedSize(SIZE)
        self.sample: Sample | None = None
        self._name: Callable[[RowKind], str] = str

    def show_table(self, sample: Sample, name: Callable[[RowKind], str]) -> None:
        """Draws ``sample``, each cell saying ``name`` of its cell style."""
        self.sample, self._name = sample, name
        self.update()

    def placed(self) -> tuple[float, QPointF]:
        """How many pixels a drawing unit takes, and where the table's
        upper left corner is."""
        width, height = self.sample[0] if self.sample else (0.0, 0.0)
        if not (width > 0 and height > 0):
            return 0.0, QPointF()
        room_x, room_y = self.width() - 2 * MARGIN, self.height() - 2 * MARGIN
        scale = min(room_x / width, room_y / height, MOST_SCALE)
        return scale, QPointF(
            (self.width() - width * scale) / 2, (self.height() - height * scale) / 2
        )

    def names(self) -> list[tuple[str, QRectF, float, CadColor]]:
        """What the cells say, where, how tall and in which color; a name
        that would not be read or does not fit in its cell is left out."""
        if self.sample is None:
            return []
        scale, corner = self.placed()
        found = []
        for kind, (x, y), attachment, width, height, color in self.sample[3]:
            says, tall = self._name(kind), height * scale
            metrics, ratio = self._letters(tall)
            wide = metrics.horizontalAdvance(says) * ratio
            if tall < LEAST_TEXT or wide > width * scale + 1:
                continue
            row, column = divmod(attachment - 1, 3)
            box = QRectF(
                corner.x() + x * scale - wide * column / 2,
                corner.y() + y * scale - tall * row / 2,
                wide,
                tall,
            )
            found.append((says, box, ratio, color))
        return found

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(100)  # drawn scaled: whole pixels would make steps
        return font

    def _letters(self, tall: float) -> tuple[QFontMetricsF, float]:
        """The font's metrics, and how it is scaled for capitals ``tall``."""
        metrics = QFontMetricsF(self._font())
        return metrics, tall / (metrics.capHeight() or 70.0)

    def _ink(self, color: CadColor) -> QColor:
        """``color`` as drawn: ByBlock, ByLayer and what the ground would
        hide, as the theme's text."""
        palette = self.palette()
        text = palette.color(QPalette.ColorRole.Text)
        if color in (CadColor.by_block(), CadColor.by_layer()):
            return text
        own, base = QColor(*color.display_rgb()), palette.color(QPalette.ColorRole.Base)
        hidden = abs(own.lightness() - base.lightness()) < 24 and own.saturation() < 24
        return text if hidden else own

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        painter.setPen(QPen(palette.color(QPalette.ColorRole.Mid), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        scale, corner = self.placed()
        if self.sample is None or not scale:
            return

        def seen(x: float, y: float) -> QPointF:
            return QPointF(corner.x() + x * scale, corner.y() + y * scale)

        _size, fills, borders, _texts = self.sample
        for (left, top, right, bottom), color in fills:
            painter.fillRect(
                QRectF(seen(left, top), seen(right, bottom)), QColor(*color.display_rgb())
            )
        for (x0, y0, x1, y1), color, weight in borders:
            painter.setPen(QPen(self._ink(color), max(THIN, weight * PIXELS)))
            # On whole pixels, as thin lines are even.
            start, end = (
                QPointF(math.floor(p.x()) + 0.5, math.floor(p.y()) + 0.5)
                for p in (seen(x0, y0), seen(x1, y1))
            )
            painter.drawLine(start, end)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self._font())
        for says, box, ratio, color in self.names():
            painter.save()
            painter.setPen(self._ink(color))
            painter.translate(box.bottomLeft())
            painter.scale(ratio, ratio)
            painter.drawText(QPointF(0, 0), says)
            painter.restore()
        painter.end()


__all__ = ["TablePreview"]
