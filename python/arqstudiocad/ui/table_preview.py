"""The preview of a table to be made (TABLE, ADR 0069 D3): the core's
sample of it, in proportion, with the style's fills, borders and colors,
each cell saying its cell style where the name fits. One made from the
drawing's blocks (D9) says its own texts and shows its blocks, as wide as the
preview: what does not fit under it is not seen. A table style's (D6) says
its own texts too, turned as it turns them, whole, with a bar beside the rows
in the cell style being changed."""

import math
from collections.abc import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadColor
from arqstudiocad.tables import RowKind
from arqstudiocad.ui.dialog_look import accent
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
#: What ``CadDocument.block_table_sample`` gives: the same, each text with
#: what it says, the lines of the blocks, each column's edges, and each row:
#: its edges, what it is, which block or group, and the group it is in.
type BlockSample = tuple[
    tuple[float, float],
    list[tuple[Box, CadColor]],
    list[tuple[Box, CadColor, int]],
    list[tuple[RowKind, tuple[float, float], int, float, float, CadColor, str]],
    list[tuple[Box, CadColor]],
    list[tuple[float, float]],
    Sequence[tuple[float, float, str, str, str]],
]

#: Its size, the margin round the table, and the most a small one grows.
SIZE, MARGIN, MOST_SCALE = QSize(558, 340), 12, 2.0
#: A border with no width of its own, and the least readable text, in pixels.
THIN, LEAST_TEXT = 1.0, 5.0
#: From a line of text to the next, in heights of the text, as MTEXT's.
SPACING = 5 / 3
#: The bar beside a table style's rows, and how far from them, in pixels.
BAR, BAR_GAP = 3, 5
#: Linetypes with no dashes.
PLAIN = ("byblock", "bylayer", "continuous", "")


class TablePreview(QWidget):
    """A table's sample, drawn anew with each change."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("table_preview")
        self.setFixedSize(SIZE)
        self.sample: Sample | None = None
        self._name: Callable[[RowKind], str] = str
        # Of one made from the blocks: what its texts say, and its pictures.
        self._says: list[str] | None = None
        self.pictures: list[tuple[Box, CadColor]] = []
        #: Of a table style's: how far each text is turned, in radians, and
        #: each border's linetype.
        self.turns: list[float] = []
        self.linetypes: list[str] = []

    def show_table(self, sample: Sample, name: Callable[[RowKind], str]) -> None:
        """Draws ``sample``, each cell saying ``name`` of its cell style."""
        self.sample, self._name = sample, name
        self._says, self.pictures = None, []
        self.turns, self.linetypes = [], []
        self.update()

    def show_blocks(self, sample: BlockSample) -> None:
        """Draws ``sample``, a table made from the blocks."""
        size, fills, borders, texts, self.pictures = sample[:5]
        self.sample = (size, fills, borders, [text[:6] for text in texts])
        self._says = [text[6] for text in texts]
        self.turns, self.linetypes = [], []
        self.update()

    def placed(self) -> tuple[float, QPointF]:
        """How many pixels a drawing unit takes, and where the table's
        upper left corner is."""
        width, height = self.sample[0] if self.sample else (0.0, 0.0)
        if not (width > 0 and height > 0):
            return 0.0, QPointF()
        room_x, room_y = self.width() - 2 * MARGIN, self.height() - 2 * MARGIN
        scale = self._fit(room_x / width, room_y / height)
        return scale, QPointF(
            (self.width() - width * scale) / 2,
            max((self.height() - height * scale) / 2, MARGIN),
        )

    def _fit(self, across: float, up: float) -> float:
        """The scale, of those that fit its width and its height."""
        scale = min(across, MOST_SCALE)
        return min(scale, up) if self._says is None else scale

    def names(self) -> list[tuple[str, QRectF, float, CadColor]]:
        """What the cells say, where, how tall and in which color; a name
        that would not be read or does not fit in its cell is left out. One
        turned is where it would be if it were not."""
        return [name[:4] for name in self._placed_names()]

    def _placed_names(self) -> list[tuple[str, QRectF, float, CadColor, QPointF, float]]:
        """Each of :meth:`names`, with the point it is turned round and how
        far."""
        if self.sample is None:
            return []
        scale, corner = self.placed()
        found = []
        for at, (kind, (x, y), attachment, width, height, color) in enumerate(self.sample[3]):
            tall, room = height * scale, width * scale + 1
            if tall < LEAST_TEXT:
                continue
            metrics, ratio = self._letters(tall)
            if self._says is None:
                lines = [self._name(kind)]
                if metrics.horizontalAdvance(lines[0]) * ratio > room:
                    continue
            else:
                lines = _wrapped(self._says[at], metrics, room / ratio)
            row, column = divmod(attachment - 1, 3)
            whole = tall * (1 + SPACING * (len(lines) - 1))
            top = corner.y() + y * scale - whole * row / 2
            for index, says in enumerate(lines):
                wide = metrics.horizontalAdvance(says) * ratio
                box = QRectF(
                    corner.x() + x * scale - wide * column / 2,
                    top + index * tall * SPACING,
                    wide,
                    tall,
                )
                anchor = QPointF(corner.x() + x * scale, corner.y() + y * scale)
                turn = self.turns[at] if self.turns else 0.0
                found.append((says, box, ratio, color, anchor, turn))
        return found

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(100)  # drawn scaled: whole pixels would make steps
        return font

    def _letters(self, tall: float) -> tuple[QFontMetricsF, float]:
        """The font's metrics, and how it is scaled for capitals ``tall``."""
        metrics = QFontMetricsF(self._font())
        return metrics, tall / (metrics.capHeight() or 70.0)

    def _filled(self, x: float, y: float) -> bool:
        """Whether a cell with a color of its own is at a point of the
        table."""
        fills = self.sample[1] if self.sample else []
        return any(x0 <= x <= x1 and y0 <= y <= y1 for (x0, y0, x1, y1), _color in fills)

    def _ink(self, color: CadColor, filled: bool = False) -> QColor:
        """``color`` as drawn: ByBlock, ByLayer and what the ground would
        hide, unless it is on a cell ``filled``, as the theme's text."""
        palette = self.palette()
        text = palette.color(QPalette.ColorRole.Text)
        if color in (CadColor.by_block(), CadColor.by_layer()):
            return text
        own, base = QColor(*color.display_rgb()), palette.color(QPalette.ColorRole.Base)
        if filled:
            return own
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
        for at, ((x0, y0, x1, y1), color, weight) in enumerate(borders):
            pen = QPen(self._ink(color), max(THIN, weight * PIXELS))
            if self.linetypes and self.linetypes[at].casefold() not in PLAIN:
                pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            # On whole pixels, as thin lines are even.
            start, end = (
                QPointF(math.floor(p.x()) + 0.5, math.floor(p.y()) + 0.5)
                for p in (seen(x0, y0), seen(x1, y1))
            )
            painter.drawLine(start, end)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for (x0, y0, x1, y1), color in self.pictures:
            painter.setPen(QPen(self._ink(color), THIN))
            painter.drawLine(seen(x0, y0), seen(x1, y1))
        painter.setFont(self._font())
        for says, box, ratio, color, anchor, turn in self._placed_names():
            painter.save()
            spot = (anchor - corner) / scale
            painter.setPen(self._ink(color, self._filled(spot.x(), spot.y())))
            if turn:
                painter.translate(anchor)
                painter.rotate(-math.degrees(turn))
                painter.translate(-anchor)
            painter.translate(box.bottomLeft())
            painter.scale(ratio, ratio)
            painter.drawText(QPointF(0, 0), says)
            painter.restore()
        self._mark(painter)
        painter.end()

    def _mark(self, painter: QPainter) -> None:
        """What goes over the table."""


#: What ``CadDocument.table_style_sample`` gives: the same as one made from
#: the blocks, how far each text is turned, and each border's linetype.
type StyleSample = tuple[BlockSample, list[float], list[str]]


class StylePreview(TablePreview):
    """What a table style draws, whole; a click on a row tells which."""

    #: A row was clicked: its place, the first one 0.
    row_clicked = Signal(int)

    def __init__(self, size: QSize, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size)
        #: Each row's edges, y down from the table's upper left corner.
        self.rows: list[tuple[float, float]] = []
        #: The rows with the bar.
        self.marked: list[int] = []

    def show_style(self, sample: StyleSample, marked: Sequence[int] = ()) -> None:
        """Draws ``sample``, with the bar beside the rows ``marked``."""
        table, turns, linetypes = sample
        self.show_blocks(table)
        self.turns, self.linetypes = turns, linetypes
        self.rows = [(row[0], row[1]) for row in table[6]]
        self.marked = list(marked)

    def _fit(self, across: float, up: float) -> float:
        return min(across, up)

    def bars(self) -> list[QRectF]:
        """The bar beside each row marked."""
        scale, corner = self.placed()
        left = corner.x() - BAR_GAP - BAR
        return [
            QRectF(left, corner.y() + top * scale, BAR, (bottom - top) * scale)
            for top, bottom in (self.rows[row] for row in self.marked)
        ]

    def _mark(self, painter: QPainter) -> None:
        for bar in self.bars():
            painter.fillRect(bar, accent(self.palette()))

    def row_at(self, y: float) -> int | None:
        """The row at ``y`` pixels from its top, None out of them."""
        scale, corner = self.placed()
        if not scale:
            return None
        down = (y - corner.y()) / scale
        found = (at for at, (top, bottom) in enumerate(self.rows) if top <= down < bottom)
        return next(found, None)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        row = self.row_at(event.position().y())
        if row is not None and event.button() == Qt.MouseButton.LeftButton:
            self.row_clicked.emit(row)


def _wrapped(text: str, metrics: QFontMetricsF, room: float) -> list[str]:
    """The lines ``text`` takes in ``room``, broken between words."""
    lines: list[str] = []
    for paragraph in text.split("\n") if text else []:
        line = ""
        for word in paragraph.split():
            longer = f"{line} {word}" if line else word
            if line and metrics.horizontalAdvance(longer) > room:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return lines


__all__ = ["StylePreview", "StyleSample", "TablePreview"]
