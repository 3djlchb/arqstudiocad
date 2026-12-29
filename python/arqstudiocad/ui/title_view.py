"""The paper of a title block, where it is drawn (ADR 0074 D13): seen as it
will be plotted, with what is chosen of it and what is being drawn over it."""

from enum import Enum

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from arqstudiocad.core import CadLine
from arqstudiocad.plotting import PlotLook
from arqstudiocad.title_draft import Point, TitleDraft
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.plot_view import PlotView

#: How near an edge or an end takes the pointer, and how near a part is
#: chosen, in pixels.
TAKES, NEAR = 7.0, 5.0
#: A line of the grid every so many millimeters, when they are this far apart
#: in pixels.
GRID, APART = 10.0, 8.0
GRID_COLOR = QColor(10, 127, 184, 40)
#: A line that leans less than this, for its length, is straight.
LEANS = 0.12


class Tool(Enum):
    """What the mouse does."""

    CHOOSE = "choose"
    LINE = "line"
    RECTANGLE = "rectangle"
    TEXT = "text"
    DATUM = "datum"


class TitleView(PlotView):
    """Has the parts of :attr:`draft` chosen, moved and drawn."""

    #: Another part is chosen, or none.
    chose = Signal()
    #: A point was given for a text.
    asked_text = Signal(object)
    #: The draft is not as it was.
    drew = Signal()
    #: What the mouse does is another thing.
    tooled = Signal()

    def __init__(self, look: PlotLook, parent: QWidget | None = None) -> None:
        super().__init__(look, parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.draft: TitleDraft | None = None
        self.tool = Tool.CHOOSE
        self.chosen: int | None = None
        #: Where what is being drawn starts, and where the pointer is.
        self._start: Point | None = None
        self._pointer: Point | None = None
        #: Where the part being moved was taken.
        self._taken: Point | None = None
        self._corners: tuple[list[float], list[float]] = ([0.0], [0.0])
        self.set_tool(Tool.CHOOSE)

    # What it shows

    def show_draft(self, draft: TitleDraft) -> None:
        self.draft = draft
        self.chosen = self._start = self._taken = None
        self.follow()

    def follow(self) -> None:
        """The draft changed."""
        assert self.draft is not None
        self._corners = self.draft.corners()
        if self.chosen is not None and self.draft.part(self.chosen) is None:
            self.chosen = None
        self.update()

    def set_tool(self, tool: Tool) -> None:
        self.tool, self._start = tool, None
        choosing = tool is Tool.CHOOSE
        self.setCursor(Qt.CursorShape.ArrowCursor if choosing else Qt.CursorShape.CrossCursor)
        self.update()
        self.tooled.emit()

    def choose(self, part: int | None) -> None:
        self.chosen = part
        self.update()
        self.chose.emit()

    @property
    def started(self) -> bool:
        """Whether a line or a rectangle waits for its next point."""
        return self._start is not None

    # Where things are

    def point_at(self, at: QPointF) -> Point:
        """Where ``at``, in pixels, is on the paper."""
        place = self._place()
        x, y = (at.x() - place.corner[0]) / place.zoom, (at.y() - place.corner[1]) / place.zoom
        return x, self._paper[1] - y

    def pixel_of(self, point: Point) -> QPointF:
        place = self._place()
        x, y = point[0] * place.zoom, (self._paper[1] - point[1]) * place.zoom
        return QPointF(place.corner[0] + x, place.corner[1] + y)

    def taken_to(self, at: QPointF) -> Point:
        """The point of ``at`` for drawing: on what is near, or else on a whole
        millimeter; always on the paper."""
        zoom = self._place().zoom
        found = []
        sides = zip(self.point_at(at), self._corners, self._paper, strict=True)
        for value, there, most in sides:
            near = min(there, key=lambda each, value=value: abs(each - value))  # type: ignore[misc]
            to = near if abs(near - value) * zoom < TAKES else float(round(value))
            found.append(min(most, max(0.0, to)))
        if self.tool is Tool.LINE and self._start is not None:
            return _straight(self._start, (found[0], found[1]))
        return found[0], found[1]

    # The mouse and the keys

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        draft = self.draft
        if event.button() == Qt.MouseButton.RightButton:
            self._stop()
            return
        if event.button() != Qt.MouseButton.LeftButton or draft is None:
            super().mousePressEvent(event)
            return
        if self.tool is Tool.CHOOSE:
            point = self.point_at(event.position())
            part = draft.at(point, NEAR / self._place().zoom)
            self.choose(part)
            if part is None:
                super().mousePressEvent(event)
            else:
                self._taken = self._pointer = point
            return
        point = self.taken_to(event.position())
        if self.tool in (Tool.TEXT, Tool.DATUM):
            self.asked_text.emit(point)
        elif self._start is None:
            self._start = self._pointer = point
            self.tooled.emit()
        else:
            self._draw(self._start, point)

    def _draw(self, start: Point, end: Point) -> None:
        assert self.draft is not None
        if self.tool is Tool.LINE:
            if start == end:
                return
            self.draft.add_lines([start, end])
            self._start = end
        else:
            (x0, y0), (x1, y1) = start, end
            if x0 == x1 or y0 == y1:
                return
            self.draft.add_lines([start, (x1, y0), end, (x0, y1), start])
            self._start = None
        self.drew.emit()
        self.tooled.emit()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self._taken is not None:
            self._pointer = self.point_at(event.position())
            self.update()
        elif self._held is not None or self.tool is Tool.CHOOSE:
            super().mouseMoveEvent(event)
        else:
            self._pointer = self.taken_to(event.position())
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        by, self._taken = self._moved_by(), None
        if by != (0.0, 0.0) and self.chosen is not None and self.draft is not None:
            self.draft.move(self.chosen, by)
            self.drew.emit()
        self._held = None
        choosing = self.tool is Tool.CHOOSE
        self.setCursor(Qt.CursorShape.ArrowCursor if choosing else Qt.CursorShape.CrossCursor)
        self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        self.mousePressEvent(event)

    def _moved_by(self) -> Point:
        """How far the part that is held was moved, in whole millimeters."""
        if self._taken is None or self._pointer is None:
            return 0.0, 0.0
        x, y = (now - was for now, was in zip(self._pointer, self._taken, strict=True))
        return float(round(x)), float(round(y))

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802 (Qt API)
        super().leaveEvent(event)
        self._pointer = None
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() == Qt.Key.Key_Delete and self.chosen is not None:
            self.remove()
        elif event.key() == Qt.Key.Key_Escape and (self.started or self.tool is not Tool.CHOOSE):
            self._stop()
        else:
            super().keyPressEvent(event)

    def _stop(self) -> None:
        """Ends the line being drawn, or else goes back to choosing."""
        if self.started:
            self._start = None
            self.update()
            self.tooled.emit()
        else:
            self.set_tool(Tool.CHOOSE)

    def remove(self) -> None:
        if self.chosen is not None and self.draft is not None:
            self.draft.remove(self.chosen)
            self.choose(None)
            self.drew.emit()

    # Over the paper

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        if self.draft is None:
            return
        painter = QPainter(self)
        zoom, (wide, high) = self._place().zoom, self._paper
        paper = QRectF(self.pixel_of((0.0, high)), self.pixel_of((wide, 0.0)))
        if GRID * zoom >= APART:
            painter.setPen(QPen(GRID_COLOR, 1.0))
            for x in range(1, int(wide / GRID) + 1):
                across = self.pixel_of((x * GRID, 0.0)).x()
                painter.drawLine(QPointF(across, paper.top()), QPointF(across, paper.bottom()))
            for y in range(1, int(high / GRID) + 1):
                up = self.pixel_of((0.0, y * GRID)).y()
                painter.drawLine(QPointF(paper.left(), up), QPointF(paper.right(), up))
        # Its border, which goes with it to the sheets.
        painter.setPen(QPen(Qt.GlobalColor.black, max(1.0, 0.7 * zoom)))
        painter.drawRect(paper)
        painter.setPen(QPen(accent(self.palette()), 2.0))
        part = None if self.chosen is None else self.draft.part(self.chosen)
        if part is not None:
            by_x, by_y = self._moved_by()
            if isinstance(part.geometry, CadLine):
                ends = (part.geometry.start, part.geometry.end)
                one, other = (self.pixel_of((end[0] + by_x, end[1] + by_y)) for end in ends)
                painter.drawLine(one, other)
            elif part.bounds is not None:
                low, top = part.bounds.min, part.bounds.max
                box = QRectF(
                    self.pixel_of((low[0] + by_x, top[1] + by_y)),
                    self.pixel_of((top[0] + by_x, low[1] + by_y)),
                )
                painter.drawRect(box.adjusted(-3, -3, 3, 3))
        if self._start is not None and self._pointer is not None:
            one, other = self.pixel_of(self._start), self.pixel_of(self._pointer)
            if self.tool is Tool.LINE:
                painter.drawLine(one, other)
            else:
                painter.drawRect(QRectF(one, other).normalized())
        painter.end()


def _straight(start: Point, end: Point) -> Point:
    """``end``, or the nearest point across or upward from ``start`` when it
    hardly leans."""
    x, y = abs(end[0] - start[0]), abs(end[1] - start[1])
    if y < x * LEANS:
        return end[0], start[1]
    if x < y * LEANS:
        return start[0], end[1]
    return end


__all__ = ["TitleView", "Tool"]
