"""Hatch patterns drawn for the dialogs (ADR 0070 D2): the small pictures of
a list, and one large that turns, grows and is moved with the mouse. The
strokes are the core's, the same a hatch has.

Angles are radians here; the box to type one shows degrees."""

import math
from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from PySide6.QtCore import (
    QLineF,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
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
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import Point
from arqstudiocad.hatch_patterns import HatchPattern, pictured_span, strokes
from arqstudiocad.i18n import tr
from arqstudiocad.ui.dialog_look import NumberField, accent, small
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
#: Shown so many times too large or too small, a pattern is not followed.
LOST = 8.0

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
    wide: float = 1.0,
) -> bool:
    """Fills ``rect`` with ``pattern``, ``span`` of its units from side to
    side around ``middle``, in lines so ``wide``. False when it has too many
    strokes to be told apart: then it is an even tone."""
    if rect.isEmpty() or span <= 0:
        return True
    k = rect.width() / span
    across, tall = span / 2, rect.height() / k / 2
    (x, y) = middle
    window = [
        (x - across, y - tall, 0.0),
        (x + across, y - tall, 0.0),
        (x + across, y + tall, 0.0),
        (x - across, y + tall, 0.0),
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
    painter.setPen(QPen(ink, wide))
    painter.drawLines(dashes)
    painter.setPen(QPen(ink, 2.2 * wide, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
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
        #: The family of lines drawn in the accent's colour, by its place.
        self.hot: int | None = None
        #: The tile shown over it, its width and its height.
        self.tile: tuple[float, float] | None = None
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

    def follow(self, pattern: HatchPattern) -> None:
        """Shows ``pattern``, the one there with something changed, as large
        as it was, for the change to be seen; as suits it when little or
        nothing of it would be."""
        self._pattern = pattern
        natural = pictured_span(pattern.lines) if pattern.lines else self._natural
        if natural / LOST < self.span < natural * LOST:
            self.changed.emit()
            self.update()
        else:
            self._natural = natural
            self.fit()

    @property
    def empty(self) -> bool:
        """Whether it has nothing to show."""
        return self._pattern is None or not self._pattern.lines

    def light(self, hot: int | None) -> None:
        """Draws the family in place ``hot`` in the accent's colour."""
        self.hot = hot
        self.update()

    def show_tile(self, tile: tuple[float, float] | None) -> None:
        """Shows a tile so wide and so high from 0,0, or none."""
        self.tile = tile
        self.update()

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
            whole = self._paint(painter, self._pattern, palette.text().color())
            if whole and self.hot is not None:
                hot = replace(self._pattern, lines=(self._pattern.lines[self.hot],))
                self._paint(painter, hot, accent(palette), 1.8)
            if whole != self.whole:
                self.whole = whole
                self.changed.emit()
        if self.tile is not None:
            self._paint_tile(painter, *self.tile)
        painter.setPen(QPen(palette.mid().color(), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def _paint(
        self, painter: QPainter, pattern: HatchPattern, ink: QColor, wide: float = 1.0
    ) -> bool:
        return paint_pattern(
            painter,
            self.rect(),
            pattern,
            self.span,
            ink,
            angle=self.angle,
            scale=self.scale,
            middle=self._middle,
            wide=wide,
        )

    def _paint_tile(self, painter: QPainter, width: float, height: float) -> None:
        k, (x, y) = self.width() / self.span, self._middle
        corner = QRectF(self.rect()).center() + QPointF(-x * k, y * k)
        painter.setPen(QPen(accent(self.palette()), 1.2, Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(corner.x(), corner.y() - height * k, width * k, height * k))


class PatternView(QWidget):
    """A :class:`PatternPicture` over how much of it is seen and the buttons
    that zoom it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.picture = PatternPicture(self)
        self.span = QLabel(self)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(self.span, 1)
        for text, name, act in (
            ("\N{MINUS SIGN}", tr("Zoom out"), lambda: self.picture.zoom(WHEEL_ZOOM)),
            ("+", tr("Zoom in"), lambda: self.picture.zoom(1 / WHEEL_ZOOM)),
            ("⤢", tr("As at first"), self.picture.fit),
        ):
            button = QPushButton(text, self)
            button.setAccessibleName(name)
            button.setToolTip(name)
            button.setAutoDefault(False)
            small(button, 28, 24)
            button.clicked.connect(lambda _on=False, act=act: act())
            row.addWidget(button)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.addWidget(self.picture, 1)
        column.addLayout(row)
        self.picture.changed.connect(self._show_span)

    def _show_span(self) -> None:
        span = self.picture.span
        if self.picture.empty:
            self.span.clear()
        elif not self.picture.whole:
            self.span.setText(tr("Too fine to be seen at this size"))
        elif span >= 1000:
            self.span.setText(tr("{size} m seen", size=format_number(round(span / 1000, 2))))
        else:
            self.span.setText(tr("{size} mm seen", size=format_number(round(span, 1))))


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


class Named(Protocol):
    """What a gallery shows: known by its name."""

    @property
    def name(self) -> str: ...


class _Cards(QStyledItemDelegate):
    """A pattern of the gallery: its picture, what it is under it, and why
    it was found when it is not by its name."""

    def __init__(self, gallery: "PatternGallery") -> None:
        super().__init__(gallery)
        self._gallery = gallery
        # With what it shows, so that no other has its id while it is kept.
        self._pictures: dict[tuple[object, ...], tuple[object, QPixmap]] = {}

    def sizeHint(  # noqa: N802 (Qt's name)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        side = self._gallery.side
        return QSize(side + GAP, side + 2 * option.fontMetrics.height() + GAP + 4)

    def _picture(self, thing: object, palette: QPalette, ratio: float) -> QPixmap:
        gallery, base = self._gallery, palette.base().color()
        key = (id(thing), gallery.picture_key(thing), base.rgb(), round(ratio * 100))
        if key not in self._pictures:
            side = QSize(gallery.side, gallery.side)
            self._pictures[key] = thing, gallery.picture(thing, side, palette, ratio)
        return self._pictures[key][1]

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        side = self._gallery.side
        palette, view = option.palette, option.widget
        ratio = view.devicePixelRatioF() if isinstance(view, QWidget) else 1.0
        cell: QRect = option.rect
        picture = QRect(cell.left() + GAP // 2, cell.top() + 2, side, side)
        painter.save()
        painter.drawPixmap(picture.topLeft(), self._picture(index.data(_PATTERN), palette, ratio))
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
        under = QRect(picture.left(), picture.bottom() + 4, side, 2 * option.fontMetrics.height())
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        painter.drawText(under, flags, index.data(Qt.ItemDataRole.DisplayRole))
        painter.restore()


class PatternGallery(QListWidget):
    """Patterns as pictures, in rows, one of them chosen."""

    def __init__(self, parent: QWidget | None = None, side: int = THUMBNAIL) -> None:
        """Its pictures are ``side`` pixels wide."""
        super().__init__(parent)
        self.side = side
        self.setItemDelegate(_Cards(self))
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setUniformItemSizes(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setMinimumWidth(2 * (side + GAP) + 30)

    def picture_key(self, thing: object) -> object:
        """What the picture of ``thing`` depends on, besides itself."""
        return None

    def picture(self, thing: object, size: QSize, palette: QPalette, ratio: float) -> QPixmap:
        """``thing``, one of those shown, drawn in ``size``."""
        assert isinstance(thing, HatchPattern)
        picture = QPixmap(size * ratio)
        picture.setDevicePixelRatio(ratio)
        picture.fill(palette.base().color())
        painter = QPainter(picture)
        span = pictured_span(thing.lines) * THUMBNAIL_PART
        rect = QRect(QPoint(0, 0), size)
        paint_pattern(painter, rect, thing, span, palette.text().color())
        painter.end()
        return picture

    def show_patterns(
        self, patterns: Sequence[tuple[HatchPattern, str, str]], chosen: str | None
    ) -> None:
        """Shows ``patterns``, each with what it is and its badge, if any;
        the one named ``chosen`` chosen, or none."""
        self.show_things(patterns, next((p for p, *_ in patterns if p.name == chosen), None))

    def show_things(self, things: Sequence[tuple[Named, str, str]], chosen: object) -> None:
        """The same, for whatever :meth:`picture` draws."""
        self.blockSignals(True)
        self.clear()
        for thing, says, badge in things:
            item = QListWidgetItem(says)
            item.setData(_PATTERN, thing)
            item.setData(_BADGE, badge)
            item.setToolTip(thing.name)
            self.addItem(item)
            if thing is chosen:
                self.setCurrentItem(item)
        self.blockSignals(False)
        if self.currentItem() is not None:
            self.scrollToItem(self.currentItem())

    def pattern(self) -> HatchPattern | None:
        """The one chosen."""
        thing = self.thing()
        return thing if isinstance(thing, HatchPattern) else None

    def thing(self) -> object:
        """The one chosen, whatever it is; None if none is."""
        item = self.currentItem()
        return None if item is None else item.data(_PATTERN)

    def mark(self, thing: object) -> None:
        """Shows ``thing`` as the one chosen, or none, without telling."""
        self.blockSignals(True)
        rows = range(self.count())
        self.setCurrentRow(next((r for r in rows if self.item(r).data(_PATTERN) is thing), -1))
        self.blockSignals(False)
        self.viewport().update()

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
