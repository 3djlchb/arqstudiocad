"""The preview of Palette Layout (ADR 0058 D4): the window drawn small, as
it is now, the ribbon, the viewport and each side's palettes, as tabs or
one after another, and the floating ones over the viewport. It follows the
window as it changes, and it edits it: dragging a side's inner edge sets
that side's thickness, a floating palette's corner its width and height,
its title its place."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QDockWidget, QMainWindow, QSizePolicy, QWidget

from arqstudiocad.i18n import tr
from arqstudiocad.ui.auto_hide import PanelTitleBar
from arqstudiocad.ui.palette_layout import (
    BOTTOM,
    LEFT,
    LOCATIONS,
    RIGHT,
    TOP,
    docked_at,
)

#: How near, in the preview's pixels, a drag must start to an edge or a
#: corner to take it.
GRAB = 5
#: The accent the edges and corners that may be dragged are drawn in.
ACCENT = QColor("#FF8A1F")
#: A floating palette's title, in the window's pixels.
TITLE = 22


@dataclass
class _Drag:
    """A drag under way: what it changes and where it started."""

    kind: str  # "edge", "corner" or "title"
    start: QPointF
    side: str | None = None
    size: int = 0
    dock: QDockWidget | None = None
    rect: QRect | None = None


class PalettePreview(QWidget):
    """The window in small (see the module)."""

    def __init__(
        self,
        window: QMainWindow,
        docks: Callable[[], list[QDockWidget]],
        side_size: Callable[[str], int | None],
        set_side_size: Callable[[str, int], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("palette-preview")
        self.setMouseTracking(True)
        self.setMinimumSize(QSize(320, 220))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._window = window
        self._docks = docks
        self._side_size = side_size
        self._set_side_size = set_side_size
        self._drag: _Drag | None = None
        window.installEventFilter(self)
        for dock in docks():
            dock.installEventFilter(self)

    # The window, in small

    def scale(self) -> float:
        size = self._window.size()
        if size.width() <= 0 or size.height() <= 0:
            return 1.0
        return min(
            (self.width() - 8) / size.width(),
            (self.height() - 8) / size.height(),
        )

    def _origin(self) -> QPointF:
        size = self._window.size() * self.scale()
        return QPointF((self.width() - size.width()) / 2, (self.height() - size.height()) / 2)

    def to_preview(self, rect: QRect) -> QRectF:
        """A rectangle of the window, in the preview."""
        scale = self.scale()
        origin = self._origin()
        return QRectF(
            origin.x() + rect.x() * scale,
            origin.y() + rect.y() * scale,
            rect.width() * scale,
            rect.height() * scale,
        )

    def floating_rect(self, dock: QDockWidget) -> QRect:
        """A floating palette's place, in the window's pixels."""
        return dock.frameGeometry().translated(-self._window.geometry().topLeft())

    def floating(self) -> list[QDockWidget]:
        return [d for d in self._docks() if d.isFloating() and d.isVisible()]

    def central_rect(self) -> QRect:
        central = self._window.centralWidget()
        return central.geometry() if central is not None else self._window.rect()

    def ribbon_rect(self) -> QRect:
        """The menu, the toolbars and the ribbon: above the viewport and
        the palettes."""
        tops = [self.central_rect().top()]
        for side in LOCATIONS:
            tops += [d.geometry().top() for d in docked_at(self._window, side)]
        return QRect(0, 0, self._window.width(), max(0, min(tops)))

    def edge(self, side: str) -> QRectF | None:
        """The inner edge of ``side``, the one that sets its thickness, in
        the preview; None when nothing is docked there."""
        docks = docked_at(self._window, side)
        if not docks:
            return None
        bounds = QRect()
        for dock in docks:
            bounds = bounds.united(dock.geometry())
        area = self.to_preview(bounds)
        if side == RIGHT:
            return QRectF(area.left() - GRAB, area.top(), 2 * GRAB, area.height())
        if side == LEFT:
            return QRectF(area.right() - GRAB, area.top(), 2 * GRAB, area.height())
        if side == TOP:
            return QRectF(area.left(), area.bottom() - GRAB, area.width(), 2 * GRAB)
        return QRectF(area.left(), area.top() - GRAB, area.width(), 2 * GRAB)

    def corner(self, dock: QDockWidget) -> QRectF:
        """A floating palette's corner that sizes it, in the preview."""
        area = self.to_preview(self.floating_rect(dock))
        return QRectF(area.right() - 2 * GRAB, area.bottom() - 2 * GRAB, 2 * GRAB, 2 * GRAB)

    def title(self, dock: QDockWidget) -> QRectF:
        """A floating palette's title that moves it, in the preview."""
        area = self.to_preview(self.floating_rect(dock))
        return QRectF(area.left(), area.top(), area.width(), self.band_height())

    def band_height(self) -> float:
        """A title band's height in the preview: the window's, scaled, yet
        tall enough for its small text."""
        return max(TITLE * self.scale(), self.fontMetrics().height() * 0.8 + 2)

    # Drawing

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.palette()
        line = colors.mid().color()
        text = colors.text().color()
        painter.fillRect(self.rect(), colors.window())
        painter.setPen(QPen(line, 1))
        painter.setBrush(colors.button())
        painter.drawRect(self.to_preview(self._window.rect()))
        ribbon = self.to_preview(self.ribbon_rect())
        painter.setBrush(colors.alternateBase())
        painter.drawRect(ribbon)
        viewport = self.to_preview(self.central_rect())
        painter.setBrush(colors.base())
        painter.drawRect(viewport)
        painter.setPen(colors.placeholderText().color())
        painter.drawText(viewport, Qt.AlignmentFlag.AlignCenter, tr("Viewport"))
        font = painter.font()
        font.setPointSizeF(max(5.0, font.pointSizeF() * 0.8))
        painter.setFont(font)
        for side in LOCATIONS:
            for dock in docked_at(self._window, side):
                self._draw_place(painter, dock, text, line)
            edge = self.edge(side)
            if edge is not None:
                painter.setPen(QPen(ACCENT, 2, Qt.PenStyle.DashLine))
                middle = edge.center()
                if side in (RIGHT, LEFT):
                    painter.drawLine(
                        QPointF(middle.x(), edge.top()), QPointF(middle.x(), edge.bottom())
                    )
                else:
                    painter.drawLine(
                        QPointF(edge.left(), middle.y()), QPointF(edge.right(), middle.y())
                    )
        for dock in self.floating():
            self._draw_place(painter, dock, text, line, floating=True)

    def _draw_place(
        self,
        painter: QPainter,
        dock: QDockWidget,
        text: QColor,
        line: QColor,
        floating: bool = False,
    ) -> None:
        """One place: its title band, and its tabs' names along the
        bottom when it holds several."""
        colors = self.palette()
        area = self.to_preview(self.floating_rect(dock) if floating else dock.geometry())
        painter.setPen(QPen(colors.highlight().color() if floating else line, 1))
        painter.setBrush(colors.window())
        painter.drawRect(area)
        band = QRectF(area.left(), area.top(), area.width(), self.band_height())
        painter.fillRect(band, colors.button())
        painter.setPen(text)
        title = dock.windowTitle()
        title_bar = dock.titleBarWidget()
        if isinstance(title_bar, PanelTitleBar) and not title_bar.fold.isHidden():
            title = f"▾ {title}"
        painter.drawText(band.adjusted(3, 0, -3, 0), Qt.AlignmentFlag.AlignVCenter, title)
        tabs = [dock, *(d for d in self._window.tabifiedDockWidgets(dock) if not d.isHidden())]
        if len(tabs) > 1 and not floating:
            width = area.width() / len(tabs)
            for index, each in enumerate(tabs):
                cell = QRectF(
                    area.left() + index * width, area.bottom() - band.height(), width, band.height()
                )
                painter.fillRect(cell, colors.highlight() if each is dock else colors.button())
                painter.setPen(colors.highlightedText().color() if each is dock else text)
                painter.drawText(
                    cell.adjusted(2, 0, -2, 0), Qt.AlignmentFlag.AlignCenter, each.windowTitle()
                )
        if floating:
            corner = self.corner(dock)
            painter.setPen(QPen(ACCENT, 2))
            painter.drawLine(corner.bottomLeft(), corner.topRight())
            painter.drawLine(
                QPointF(corner.center().x(), corner.bottom()),
                QPointF(corner.right(), corner.center().y()),
            )

    # Dragging

    def target(self, point: QPointF) -> _Drag | None:
        """What a drag from ``point`` changes: a floating palette's corner
        or title first, those over the rest, then a side's edge."""
        for dock in reversed(self.floating()):
            if self.corner(dock).contains(point):
                return _Drag("corner", point, dock=dock, rect=self.floating_rect(dock))
            if self.title(dock).contains(point):
                return _Drag("title", point, dock=dock, rect=self.floating_rect(dock))
        for side in LOCATIONS:
            edge = self.edge(side)
            size = self._side_size(side)
            if edge is not None and size is not None and edge.contains(point):
                return _Drag("edge", point, side=side, size=size)
        return None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = self.target(event.position())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        drag = self._drag
        if drag is None:
            self._hover(event.position())
            return
        scale = self.scale() or 1.0
        dx = round((event.position().x() - drag.start.x()) / scale)
        dy = round((event.position().y() - drag.start.y()) / scale)
        if drag.kind == "edge" and drag.side is not None:
            change = {RIGHT: -dx, LEFT: dx, TOP: dy, BOTTOM: -dy}[drag.side]
            self._set_side_size(drag.side, max(40, drag.size + change))
        elif drag.dock is not None and drag.rect is not None:
            if drag.kind == "corner":
                drag.dock.resize(
                    max(120, drag.rect.width() + dx),
                    max(80, drag.rect.height() + dy),
                )
            else:
                origin = self._window.geometry().topLeft()
                drag.dock.move(drag.rect.topLeft() + origin + QPoint(dx, dy))
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        self._drag = None
        super().mouseReleaseEvent(event)

    def _hover(self, point: QPointF) -> None:
        """The cursor of what a drag from ``point`` would change."""
        target = self.target(point)
        if target is None:
            self.unsetCursor()
        elif target.kind == "corner":
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif target.kind == "title":
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        elif target.side in (RIGHT, LEFT):
            self.setCursor(Qt.CursorShape.SplitHCursor)
        else:
            self.setCursor(Qt.CursorShape.SplitVCursor)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() in (
            QEvent.Type.Resize,
            QEvent.Type.Move,
            QEvent.Type.Show,
            QEvent.Type.Hide,
            QEvent.Type.LayoutRequest,
        ):
            self.update()
        return super().eventFilter(watched, event)
