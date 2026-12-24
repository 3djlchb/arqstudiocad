"""Hatch patterns drawn for the dialogs (ADR 0070 D2): the small pictures of
a list, and one large that turns, grows and is moved with the mouse. The
strokes are the core's, the same a hatch has.

Angles are radians here; the box to type one shows degrees."""

import math

from PySide6.QtCore import (
    QLineF,
    QModelIndex,
    QPersistentModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from arqstudiocad.core import Point
from arqstudiocad.hatch_patterns import HatchPattern, pictured_span, strokes
from arqstudiocad.ui.dialog_look import NumberField, accent
from arqstudiocad.ui.number_format import format_number, parse_number

#: A picture with more strokes than this is drawn as an even tone.
MOST_STROKES = 40_000
#: The small pictures' side, and the text's lines under them, in pixels.
THUMBNAIL, GAP = 108, 10
#: How much of what the large picture shows is in a small one.
THUMBNAIL_PART = 0.6
#: How far a step of the wheel zooms, and how close and far one can go.
WHEEL_ZOOM = 1.2
CLOSEST, FARTHEST = 0.02, 10.0

_PATTERN = Qt.ItemDataRole.UserRole
_BADGE = Qt.ItemDataRole.UserRole + 1


def paint_pattern(
    painter: QPainter,
    rect: QRect,
    pattern: HatchPattern,
    span: float,
    ink: QColor,
    *,
    angle: float = 0.0,
    scale: float = 1.0,
    middle: Point = (0.0, 0.0),
) -> bool:
    """Fills ``rect`` with ``pattern``, ``span`` of its units from side to
    side around ``middle``. False when it has too many strokes to be told
    apart: then it is an even tone."""
    if rect.isEmpty() or span <= 0:
        return True
    k = rect.width() / span
    wide, tall = span / 2, rect.height() / k / 2
    (x, y) = middle
    window = [
        (x - wide, y - tall, 0.0),
        (x + wide, y - tall, 0.0),
        (x + wide, y + tall, 0.0),
        (x - wide, y + tall, 0.0),
    ]
    found = strokes(pattern.lines, [window], scale=scale, rotation=angle, limit=MOST_STROKES)
    painter.save()
    painter.setClipRect(rect)
    if found is None:
        tone = QColor(ink)
        tone.setAlphaF(0.45)
        painter.fillRect(rect, tone)
        painter.restore()
        return False
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    at = QRectF(rect).center()
    dashes, dots = [], []
    for (ax, ay), (bx, by) in found:
        a = QPointF(at.x() + (ax - x) * k, at.y() - (ay - y) * k)
        if (ax, ay) == (bx, by):
            dots.append(a)
        else:
            dashes.append(QLineF(a, QPointF(at.x() + (bx - x) * k, at.y() - (by - y) * k)))
    painter.setPen(QPen(ink, 1.0))
    painter.drawLines(dashes)
    painter.setPen(QPen(ink, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawPoints(dots)
    painter.restore()
    return True


class PatternPicture(QWidget):
    """One pattern, large: the wheel zooms where the pointer is, dragging
    moves it, and a double click puts it back."""

    #: What it shows changed: its zoom, or whether it is drawn whole.
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pattern: HatchPattern | None = None
        self._natural = 1.0
        self.angle, self.scale = 0.0, 1.0
        self._zoom, self._middle = 1.0, (0.0, 0.0)
        self._press: tuple[QPointF, Point] | None = None
        #: Whether its strokes are told apart at this size.
        self.whole = True
        self.setMinimumSize(240, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(340, 290)

    @property
    def span(self) -> float:
        """How many of the pattern's units it shows from side to side."""
        return self._natural * self._zoom

    def show_pattern(self, pattern: HatchPattern | None) -> None:
        """Shows ``pattern`` as large as suits it."""
        self._pattern = pattern
        self._natural = 1.0 if pattern is None else pictured_span(pattern.lines)
        self.fit()

    def place(self, angle: float, scale: float) -> None:
        """Turns it by ``angle`` and makes it ``scale`` times as large."""
        self.angle, self.scale = angle, scale
        self.changed.emit()
        self.update()

    def fit(self) -> None:
        """Back to the size and the place it began with."""
        self._zoom, self._middle = 1.0, (0.0, 0.0)
        self.changed.emit()
        self.update()

    def zoom(self, by: float, at: QPointF | None = None) -> None:
        """Shows ``by`` times as much, what is under ``at`` staying there."""
        zoom = max(CLOSEST, min(FARTHEST, self._zoom * by))
        if at is not None:
            gone = self.span * (1 - zoom / self._zoom) / max(1, self.width())
            x, y = self._middle
            self._middle = (
                x + (at.x() - self.width() / 2) * gone,
                y - (at.y() - self.height() / 2) * gone,
            )
        self._zoom = zoom
        self.changed.emit()
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt's name)
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom(WHEEL_ZOOM**-steps, event.position())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        self._press = (event.position(), self._middle)
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        if self._press is None:
            return
        start, (x, y) = self._press
        gone, unit = event.position() - start, self.span / max(1, self.width())
        self._middle = (x - gone.x() * unit, y + gone.y() * unit)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        self.fit()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        if self._pattern is not None:
            whole = paint_pattern(
                painter,
                self.rect(),
                self._pattern,
                self.span,
                palette.text().color(),
                angle=self.angle,
                scale=self.scale,
                middle=self._middle,
            )
            if whole != self.whole:
                self.whole = whole
                self.changed.emit()
        painter.setPen(QPen(palette.mid().color(), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


class AngleField(NumberField):
    """An angle in degrees, any with its decimals: its arrows and the wheel
    turn it one by one, around the circle."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(None, parent=parent)

    def _stepped(self, up: bool) -> float | None:
        value = parse_number(self.lineEdit().text())
        return None if value is None else around(value + (1 if up else -1))


def around(degrees: float) -> float:
    """``degrees`` between 0 and 360, without the noise of its last digits."""
    turned = round(degrees % 360.0, 9)
    return 0.0 if turned == 360.0 else turned


class AngleDial(QWidget):
    """A circle whose hand is dragged to an angle: whole degrees, fifteen by
    fifteen with Shift."""

    #: The degrees it was turned to.
    turned = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._degrees = 0.0
        self.setFixedSize(64, 64)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def show_angle(self, degrees: float) -> None:
        """Points its hand to ``degrees``."""
        self._degrees = degrees
        self.update()

    def _to(self, event: QMouseEvent) -> None:
        gone = event.position() - QRectF(self.rect()).center()
        if gone.isNull():
            return
        step = 15 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        degrees = math.degrees(math.atan2(-gone.y(), gone.x()))
        self.turned.emit(around(round(degrees / step) * step))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        self._to(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._to(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        palette, middle = self.palette(), QRectF(self.rect()).center()
        painter.setPen(QPen(palette.placeholderText().color(), 1))
        painter.setBrush(palette.base())
        painter.drawEllipse(middle, 30, 30)
        painter.setPen(QPen(palette.placeholderText().color(), 1, Qt.PenStyle.DotLine))
        painter.drawLine(middle, middle + QPointF(24, 0))
        angle = math.radians(self._degrees)
        end = middle + QPointF(24 * math.cos(angle), -24 * math.sin(angle))
        ink = accent(palette)
        painter.setPen(QPen(ink, 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(middle, end)
        painter.setBrush(ink)
        painter.drawEllipse(end, 3, 3)
        painter.end()


class _Cards(QStyledItemDelegate):
    """A pattern of the gallery: its picture, what it is under it, and why
    it was found when it is not by its name."""

    def __init__(self, gallery: "PatternGallery") -> None:
        super().__init__(gallery)
        # With the pattern, so that no other has its id while it is kept.
        self._pictures: dict[tuple[int, int, int], tuple[HatchPattern, QPixmap]] = {}

    def sizeHint(  # noqa: N802 (Qt's name)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(THUMBNAIL + GAP, THUMBNAIL + 2 * option.fontMetrics.height() + GAP + 4)

    def _picture(self, pattern: HatchPattern, palette: QPalette, ratio: float) -> QPixmap:
        base, ink = palette.base().color(), palette.text().color()
        key = (id(pattern), base.rgb(), round(ratio * 100))
        if key not in self._pictures:
            side = QSize(THUMBNAIL, THUMBNAIL)
            picture = QPixmap(side * ratio)
            picture.setDevicePixelRatio(ratio)
            picture.fill(base)
            painter = QPainter(picture)
            span = pictured_span(pattern.lines) * THUMBNAIL_PART
            paint_pattern(painter, QRect(0, 0, THUMBNAIL, THUMBNAIL), pattern, span, ink)
            painter.end()
            self._pictures[key] = pattern, picture
        return self._pictures[key][1]

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        pattern: HatchPattern = index.data(_PATTERN)
        palette, view = option.palette, option.widget
        ratio = view.devicePixelRatioF() if isinstance(view, QWidget) else 1.0
        cell: QRect = option.rect
        picture = QRect(cell.left() + GAP // 2, cell.top() + 2, THUMBNAIL, THUMBNAIL)
        painter.save()
        painter.drawPixmap(picture.topLeft(), self._picture(pattern, palette, ratio))
        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        edge = accent(palette) if chosen else palette.mid().color()
        painter.setPen(QPen(edge, 2 if chosen else 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(picture)
        badge = index.data(_BADGE)
        if badge:
            width = option.fontMetrics.horizontalAdvance(badge) + 8
            box = QRect(picture.topLeft() + QPointF(4, 4).toPoint(), QSize(width, 0))
            box.setHeight(option.fontMetrics.height() + 2)
            painter.fillRect(box, palette.window())
            painter.setPen(accent(palette))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, badge)
        painter.setPen(palette.text().color())
        under = QRect(
            picture.left(), picture.bottom() + 4, THUMBNAIL, 2 * option.fontMetrics.height()
        )
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        painter.drawText(under, flags, index.data(Qt.ItemDataRole.DisplayRole))
        painter.restore()


class PatternGallery(QListWidget):
    """Patterns as pictures, in rows, one of them chosen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setItemDelegate(_Cards(self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMinimumWidth(2 * (THUMBNAIL + GAP) + 30)

    def show_patterns(
        self, patterns: list[tuple[HatchPattern, str, str]], chosen: str | None
    ) -> None:
        """Shows ``patterns``, each with what it is and its badge, if any;
        the one named ``chosen`` chosen, or none."""
        self.blockSignals(True)
        self.clear()
        for pattern, says, badge in patterns:
            item = QListWidgetItem(says)
            item.setData(_PATTERN, pattern)
            item.setData(_BADGE, badge)
            item.setToolTip(pattern.name)
            self.addItem(item)
            if pattern.name == chosen:
                self.setCurrentItem(item)
        self.blockSignals(False)
        if self.currentItem() is not None:
            self.scrollToItem(self.currentItem())

    def pattern(self) -> HatchPattern | None:
        """The one chosen."""
        item = self.currentItem()
        pattern: HatchPattern | None = None if item is None else item.data(_PATTERN)
        return pattern

    def patterns(self) -> list[HatchPattern]:
        """Those shown, in order."""
        return [self.item(row).data(_PATTERN) for row in range(self.count())]

    def choose(self, name: str) -> None:
        """Chooses the one called ``name``, as a click on it."""
        for row in range(self.count()):
            if self.item(row).data(_PATTERN).name == name:
                self.setCurrentRow(row)


def number_in(field: NumberField, least: float | None = None) -> float | None:
    """What ``field`` holds; None when it is no number, or not over
    ``least``."""
    value = parse_number(field.lineEdit().text())
    return None if value is None or (least is not None and value <= least) else value


def set_number(field: NumberField, value: float) -> None:
    """Shows ``value`` in ``field``."""
    field.lineEdit().setText(format_number(value))
