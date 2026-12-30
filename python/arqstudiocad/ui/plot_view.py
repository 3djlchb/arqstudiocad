"""The view of a sheet as it will be plotted (ADR 0074 D1), on its paper. The
core paints the same marks the PDF gets, on a thread: what is seen meanwhile is
the last picture, moved and scaled with the paper."""

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QWidget

from arqstudiocad.commands import Outcome
from arqstudiocad.core import CadPlotPreview, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.page_setups import Margins
from arqstudiocad.plotting import OtherPage, PlotLook, PlotSettings, draw
from arqstudiocad.ui.background import QtWorker

#: Around the paper, and the paper's shadow.
DESK, SHADOW = QColor("#6A6A70"), QColor("#2B2B2E")
#: The edge of what is printed of it, and its measures.
PRINTED, MEASURES = QColor("#0A7FB8"), QColor("#FFFFFF")
#: Free around the whole paper, in pixels; and how far its shadow falls.
AROUND, FALLS = 20, 4
#: How much a notch of the wheel or a button zooms, and how far.
NOTCH, LEAST, MOST = 1.25, 0.25, 64.0


@dataclass(frozen=True, slots=True)
class _Place:
    """Where the paper is: pixels to a millimeter and its upper left corner."""

    zoom: float
    corner: tuple[float, float]


@dataclass(frozen=True, slots=True)
class _Job:
    """What is to be painted."""

    source: int
    how: PlotSettings
    page: OtherPage | None
    place: _Place
    size: tuple[int, int]
    ratio: float


@dataclass(frozen=True, slots=True)
class _Painted:
    """What the thread gives back."""

    sheet: CadPlotPreview
    extents: tuple[float, float, float, float] | None
    placed: CadPlottedSheet | None
    dots: bytes


class PlotView(QWidget):
    """A sheet on its paper, zoomed with the wheel and moved by dragging."""

    #: How the sheet was placed as it is now, or None when it cannot be.
    placed = Signal(object)

    def __init__(self, look: PlotLook, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("plot_view")
        self.setMinimumSize(QSize(240, 200))
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._look = look
        self._worker = QtWorker(self, workers=1, name="arq-plot-view")
        self._make: Callable[[], CadPlotPreview] | None = None
        self._source = 0
        #: The sheet as the last source made it, and which that was.
        self.sheet: CadPlotPreview | None = None
        self._made = 0
        #: The box around what is drawn on it, in its units; None for nothing.
        self.extents: tuple[float, float, float, float] | None = None
        self._how = PlotSettings()
        self._paper = (297.0, 210.0)
        self._page: OtherPage | None = None
        #: The part of the paper that is marked as printed, by its margins, and
        #: the paper measured; None for neither.
        self.marked: Margins | None = None
        self._zoom, self._moved = 1.0, QPointF()
        self._held: QPointF | None = None
        self._picture: QImage | None = None
        self._pictured: _Job | None = None
        self._running: _Job | None = None
        self._told: tuple[int, PlotSettings] | None = None

    # What is seen

    def show_sheet(self, make: Callable[[], CadPlotPreview]) -> None:
        """Another sheet, or another table: ``make`` makes it, on a thread."""
        self._make = make
        self._source += 1
        self._ask()

    def show_settings(
        self, how: PlotSettings, paper: tuple[float, float], page: OtherPage | None = None
    ) -> None:
        """How it is plotted, and the paper that is; on ``page``, as if it
        were the sheet's."""
        if paper != self._paper:
            self._zoom, self._moved = 1.0, QPointF()
            self._picture = None
        self._how, self._paper, self._page = how, paper, page
        self._ask()
        self.update()

    def zoom_by(self, times: float, at: QPointF | None = None) -> None:
        """Closer or farther, what is ``at`` a point staying there."""
        before = self._place()
        self._zoom = min(MOST, max(LEAST, self._zoom * times))
        at = at or QPointF(self.width() / 2, self.height() / 2)
        now = self._place()
        grown = now.zoom / before.zoom
        for_x = at.x() - (at.x() - before.corner[0]) * grown - now.corner[0]
        for_y = at.y() - (at.y() - before.corner[1]) * grown - now.corner[1]
        self._moved += QPointF(for_x, for_y)
        self._ask()
        self.update()

    def zoom_whole(self) -> None:
        """All of the paper."""
        self._zoom, self._moved = 1.0, QPointF()
        self._ask()
        self.update()

    def close_down(self) -> None:
        """Paints no more; for closing its window."""
        self._worker.shutdown()

    def _place(self) -> _Place:
        wide, high = self._paper
        room = max(10, self.width() - 2 * AROUND), max(10, self.height() - 2 * AROUND)
        zoom = min(room[0] / wide, room[1] / high) * self._zoom
        left = (self.width() - wide * zoom) / 2 + self._moved.x()
        top = (self.height() - high * zoom) / 2 + self._moved.y()
        return _Place(zoom, (left, top))

    # Painting it

    def _ask(self) -> None:
        """Has it painted as it is now, once what is being painted is."""
        if self._make is None or self._running is not None or not self.width():
            return
        ratio = self.devicePixelRatioF()
        size = round(self.width() * ratio), round(self.height() * ratio)
        job = _Job(self._source, self._how, self._page, self._place(), size, ratio)
        if job == self._pictured:
            return
        self._running = job
        make = self._make if self._made != job.source else None
        sheet, look = self.sheet, self._look

        extents = self.extents

        def work() -> _Painted:
            seen = sheet if make is None else make()
            assert seen is not None
            around = extents if make is None else seen.extents
            x, y = job.place.corner
            corner = x * ratio, y * ratio
            try:
                zoom = job.place.zoom * ratio
                placed, dots = draw(seen, job.how, look, size, zoom, corner, job.page)
            except ValueError:
                # Nothing to plot like that: the paper stays blank.
                return _Painted(seen, around, None, b"")
            return _Painted(seen, around, placed, dots)

        self._worker.run(work, self._painted)

    def _painted(self, outcome: Outcome) -> None:
        job, self._running = self._running, None
        assert job is not None
        self._pictured = job
        if outcome.error is not None:
            # The layout is not there any more.
            self._picture = None
            self.placed.emit(None)
            return
        done: _Painted = outcome.value
        self.sheet, self.extents = done.sheet, done.extents
        placed, dots = done.placed, done.dots
        self._made = job.source
        self._picture = None
        if dots:
            wide, high = job.size
            form = QImage.Format.Format_RGBA8888_Premultiplied
            self._picture = QImage(dots, wide, high, wide * 4, form).copy()
        if self._told != (job.source, job.how) or placed is None:
            self._told = (job.source, job.how)
            if job.how == self._how and job.source == self._source:
                self.placed.emit(placed)
        self.update()
        self._ask()

    @property
    def settled(self) -> bool:
        """Whether what is seen is what there is."""
        return self._running is None and self._pictured is not None

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), DESK)
        place = self._place()
        x, y = place.corner
        paper = QRectF(x, y, self._paper[0] * place.zoom, self._paper[1] * place.zoom)
        painter.fillRect(paper.translated(FALLS, FALLS), SHADOW)
        painter.fillRect(paper, Qt.GlobalColor.white)
        if self._picture is not None and self._pictured is not None:
            was = self._pictured.place
            grown = place.zoom / was.zoom
            wide, high = (side / self._pictured.ratio * grown for side in self._pictured.size)
            target = QRectF(x - was.corner[0] * grown, y - was.corner[1] * grown, wide, high)
            if grown != 1.0:
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setClipRect(paper)
            painter.drawImage(target, self._picture)
            painter.setClipping(False)
        if self.marked is not None:
            self._mark(painter, paper, place.zoom, self.marked)
        painter.end()

    def _mark(self, painter: QPainter, paper: QRectF, zoom: float, margins: Margins) -> None:
        """The edge of what is printed, and how large the paper is."""
        left, bottom, right, top = (side * zoom for side in margins)
        inside = paper.adjusted(left, top, -right, -bottom)
        if any(margins) and inside.isValid():
            painter.setPen(QPen(PRINTED, 1.0, Qt.PenStyle.DashLine))
            painter.drawRect(inside)
        painter.setPen(MEASURES)
        middle, high = Qt.AlignmentFlag.AlignCenter, painter.fontMetrics().height()
        wide, tall = (tr("{size} mm", size=f"{round(side, 1):g}") for side in self._paper)
        painter.drawText(QRectF(paper.x(), paper.y() - high - 2, paper.width(), high), middle, wide)
        painter.translate(paper.x() - high / 2 - 2, paper.center().y())
        painter.rotate(-90.0)
        painter.drawText(QRectF(-paper.height(), -high / 2, 2 * paper.height(), high), middle, tall)

    # The mouse

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self._ask()

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802 (Qt API)
        notches = event.angleDelta().y() / 120.0
        if notches:
            self.zoom_by(NOTCH**notches, event.position())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._held = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self._held is not None:
            self._moved += event.position() - self._held
            self._held = event.position()
            self._ask()
            self.update()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        self._held = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, _event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        self.zoom_whole()
