"""What the color selector is made of (ADR 0071): a grid of colors, and the
field and the bar an RGB color is taken from. Each is one widget that paints
itself: a button for each of the 255 indexed colors made the dialog slow to
open."""

from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QHelpEvent,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from arqstudiocad.core import CadColor

#: How much is seen of a color the search leaves out.
DIMMED = 0.12
_ARROWS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}


@dataclass(frozen=True)
class Swatch:
    """A color to choose: its name, how it is seen, and what its tip says."""

    color: CadColor
    name: str
    rgb: tuple[int, int, int]
    tip: str = ""
    #: What the list says at its right: where the drawing uses it.
    note: str = ""


class SwatchGrid(QWidget):
    """Colors in rows, one chosen; the arrows go along them."""

    picked = Signal(object)
    #: One was clicked twice: chosen, and the dialog done.
    taken = Signal()

    def __init__(self, columns: int, cell: QSize, gap: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._columns, self._cell, self._gap = columns, cell, gap
        self.swatches: list[Swatch] = []
        self._chosen: CadColor | None = None
        self._dimmed: frozenset[int] = frozenset()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def show_swatches(self, swatches: Sequence[Swatch]) -> None:
        self.swatches = list(swatches)
        self._dimmed = frozenset()
        self.setFixedSize(self.sizeHint())
        self.update()

    def choose(self, color: CadColor | None) -> None:
        """Marks ``color``, if it is here; nothing is heard."""
        self._chosen = color
        at = self.chosen_at()
        self.setAccessibleDescription("" if at is None else self.swatches[at].name)
        self.update()

    def dim(self, left_out: frozenset[int]) -> None:
        """Those of these places are hardly seen, and are not chosen."""
        self._dimmed = left_out
        self.update()

    def is_dimmed(self, at: int) -> bool:
        return at in self._dimmed

    def chosen_at(self) -> int | None:
        colors = (at for at, each in enumerate(self.swatches) if each.color == self._chosen)
        return next(colors, None)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        rows = -(-len(self.swatches) // self._columns)
        shown = min(len(self.swatches), self._columns) if rows == 1 else self._columns
        across, down = self._cell.width() + self._gap, self._cell.height() + self._gap
        # Two pixels around, for the chosen one's frame.
        return QSize(shown * across - self._gap + 4, max(1, rows) * down - self._gap + 4)

    def rect_of(self, at: int) -> QRect:
        row, column = divmod(at, self._columns)
        across, down = self._cell.width() + self._gap, self._cell.height() + self._gap
        return QRect(QPoint(2 + column * across, 2 + row * down), self._cell)

    def at(self, point: QPoint) -> int | None:
        """The place of the color under ``point``; None between two."""
        column = (point.x() - 2) // (self._cell.width() + self._gap)
        row = (point.y() - 2) // (self._cell.height() + self._gap)
        at = row * self._columns + column
        inside = 0 <= column < self._columns and 0 <= at < len(self.swatches)
        return at if inside and self.rect_of(at).contains(point) else None

    def _pick(self, at: int | None) -> bool:
        if at is None or at in self._dimmed:
            return False
        self.choose(self.swatches[at].color)
        self.picked.emit(self.swatches[at].color)
        return True

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._pick(self.at(event.position().toPoint()))

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        left = event.button() == Qt.MouseButton.LeftButton
        if left and self._pick(self.at(event.position().toPoint())):
            self.taken.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        step = _ARROWS.get(Qt.Key(event.key()))
        if step is None or not self.swatches:
            super().keyPressEvent(event)
            return
        place = self.chosen_at()
        if place is None:
            self._pick(next((n for n in range(len(self.swatches)) if n not in self._dimmed), None))
            return
        across, down = step
        # Over those the search leaves out, to the next one it finds.
        while True:
            column = place % self._columns + across
            place += across + down * self._columns
            if not (0 <= column < self._columns and 0 <= place < len(self.swatches)):
                return
            if self._pick(place):
                return

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            at = self.at(event.pos())
            if at is None or at in self._dimmed:
                QToolTip.hideText()
            else:
                QToolTip.showText(event.globalPos(), self.swatches[at].tip, self, self.rect_of(at))
            return True
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        edge = self.palette().color(QPalette.ColorRole.Mid)
        for at, swatch in enumerate(self.swatches):
            rect = self.rect_of(at)
            if not rect.adjusted(-2, -2, 2, 2).intersects(event.rect()):
                continue
            painter.setOpacity(DIMMED if at in self._dimmed else 1.0)
            painter.fillRect(rect, QColor(*swatch.rgb))
            if self._gap > 1:
                painter.setPen(edge)
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
        painter.setOpacity(1.0)
        chosen = self.chosen_at()
        if chosen is not None:
            _frame(painter, self.rect_of(chosen), self.palette())


def _frame(painter: QPainter, rect: QRect, palette: QPalette) -> None:
    """The chosen one's: seen on any color, by its two tones."""
    painter.setPen(palette.color(QPalette.ColorRole.Base))
    painter.drawRect(rect.adjusted(0, 0, -1, -1))
    pen = QPen(palette.color(QPalette.ColorRole.Highlight), 2)
    pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
    painter.setPen(pen)
    painter.drawRect(rect.adjusted(-1, -1, 1, 1))


class ToneField(QWidget):
    """The tones of a hue: more color to the right, more light up."""

    #: Saturation and light, each from 0 to 1.
    changed = Signal(float, float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hue, self._saturation, self._light = 0.0, 0.0, 1.0
        self.setMinimumHeight(120)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)

    def show_tone(self, hue: float, saturation: float, light: float) -> None:
        self._hue, self._saturation, self._light = hue, saturation, light
        self.update()

    def _set(self, saturation: float, light: float) -> None:
        self._saturation = min(1.0, max(0.0, saturation))
        self._light = min(1.0, max(0.0, light))
        self.update()
        self.changed.emit(self._saturation, self._light)

    def _follow(self, at: QPointF) -> None:
        self._set(at.x() / max(1, self.width() - 1), 1 - at.y() / max(1, self.height() - 1))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._follow(event.position())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._follow(event.position())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        step = _ARROWS.get(Qt.Key(event.key()))
        if step is None:
            super().keyPressEvent(event)
            return
        self._set(self._saturation + step[0] / 100, self._light - step[1] / 100)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        across = QLinearGradient(0, 0, self.width(), 0)
        across.setColorAt(0, QColor(Qt.GlobalColor.white))
        across.setColorAt(1, QColor.fromHsvF(self._hue, 1, 1))
        painter.fillRect(self.rect(), across)
        down = QLinearGradient(0, 0, 0, self.height())
        down.setColorAt(0, QColor(0, 0, 0, 0))
        down.setColorAt(1, QColor(0, 0, 0))
        painter.fillRect(self.rect(), down)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(
            self._saturation * (self.width() - 1), (1 - self._light) * (self.height() - 1)
        )
        for color, radius in ((Qt.GlobalColor.black, 6.5), (Qt.GlobalColor.white, 5.0)):
            painter.setPen(QPen(QColor(color), 1.5))
            painter.drawEllipse(center, radius, radius)


class HueBar(QWidget):
    """The hues, from red round to red."""

    #: From 0 to 1, the last one left out: it is the first.
    changed = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._hue = 0.0
        self.setFixedHeight(20)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.SizeHorCursor)

    def show_hue(self, hue: float) -> None:
        self._hue = hue
        self.update()

    def _set(self, hue: float) -> None:
        self._hue = min(0.999, max(0.0, hue))
        self.update()
        self.changed.emit(self._hue)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._set(event.position().x() / max(1, self.width() - 1))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set(event.position().x() / max(1, self.width() - 1))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        step = _ARROWS.get(Qt.Key(event.key()))
        if step is None or not step[0]:
            super().keyPressEvent(event)
            return
        self._set(self._hue + step[0] / 360)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        bar = self.rect().adjusted(0, 2, 0, -2)
        hues = QLinearGradient(0, 0, self.width(), 0)
        for sixth in range(7):
            hues.setColorAt(sixth / 6, QColor.fromHsvF((sixth % 6) / 6, 1, 1))
        painter.fillRect(bar, hues)
        x = round(self._hue * (self.width() - 1))
        mark = QRect(min(max(x - 3, 0), self.width() - 6), 0, 5, self.height() - 1)
        painter.setPen(QColor(Qt.GlobalColor.black))
        painter.drawRect(mark)
        painter.setPen(QColor(Qt.GlobalColor.white))
        painter.drawRect(mark.adjusted(1, 1, -1, -1))
