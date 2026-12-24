"""The table of Configure Block Table (ADR 0069 D9, delivery 4c): the sample
of a table made from the drawing's blocks, with a grip above each column and
at the left of each block and group, which carries it to another place, and
its pictures, which a click changes. It shows the table whole, or as wide as
it fits when its texts would not be read, and then it scrolls."""

from collections.abc import Sequence

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import QScrollArea, QToolTip, QWidget

from arqstudiocad.block_table_setup import BlockTableRow, field_label, mates, reach, table_rows
from arqstudiocad.i18n import tr
from arqstudiocad.ui.dialog_look import accent
from arqstudiocad.ui.table_preview import MOST_SCALE, BlockSample, TablePreview

#: What is chosen: a column by its field, a row by what it is and its name.
type Thing = tuple[str, str]
COLUMN = "column"

#: Its size, and the room round the table: grips at the left and above.
WIDTH, HEIGHT, LEFT, TOP, MARGIN = 912, 400, 26, 24, 24
#: How thick a grip is, how far from the table, and how far the mouse goes
#: before it carries it.
GRIP, GAP, DRAG = 15, 2, 4
#: How tall its texts are at least, in pixels, before it scrolls.
READ = 6.5


class BlockTableView(TablePreview):
    """The table, in the scroll area it is given to."""

    #: What was chosen with its grip.
    chosen = Signal(object)
    #: What was carried, and to which gap among those it is moved among.
    moved = Signal(object, int)
    #: The block whose picture was clicked.
    picture = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("block_table_view")
        self.setAccessibleName(tr("The table as it will be"))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setFixedSize(WIDTH, HEIGHT)
        self.fields: list[str] = []
        self.columns: list[tuple[float, float]] = []
        self.rows: list[BlockTableRow] = []
        self.titles: dict[str, str] = {}
        self.picked: Thing | None = None
        self._pressed: tuple[Thing, QPointF] | None = None
        self._gap: int | None = None

    def show_setup(
        self, sample: BlockSample, fields: Sequence[str], titles: dict[str, str]
    ) -> None:
        """Draws ``sample``, its columns those of ``fields``; ``titles`` is
        what its rows are called, by block or group."""
        self.fields, self.columns, self.rows = list(fields), sample[5], table_rows(sample)
        self.titles = titles
        self._pressed = self._gap = None
        self.show_blocks(sample)
        width = WIDTH - 2  # within the scroll area's frame
        if self._height(width) > HEIGHT - 2 and (area := self._area()) is not None:
            width -= area.verticalScrollBar().sizeHint().width()
        self.setFixedSize(width, max(HEIGHT - 2, self._height(width)))

    def _area(self) -> QScrollArea | None:
        parent = self.parentWidget()
        area = parent.parentWidget() if parent is not None else None
        return area if isinstance(area, QScrollArea) else None

    def _scale(self, width: int) -> float:
        """How many pixels a drawing unit takes, ``width`` of them wide."""
        if self.sample is None or not all(self.sample[0]):
            return 0.0
        wide, high = self.sample[0]
        most = min((width - LEFT - MARGIN) / wide, MOST_SCALE)
        text = min((t[4] for t in self.sample[3]), default=0.0)
        whole = (HEIGHT - 2 - TOP - MARGIN) / high
        return max(min(most, whole), min(most, READ / text if text else 0.0))

    def _height(self, width: int) -> int:
        high = self.sample[0][1] if self.sample is not None else 0.0
        return round(TOP + high * self._scale(width) + MARGIN)

    def placed(self) -> tuple[float, QPointF]:
        if self.sample is None:
            return 0.0, QPointF()
        scale = self._scale(self.width())
        room = self.width() - LEFT - MARGIN
        return scale, QPointF(LEFT + (room - self.sample[0][0] * scale) / 2, TOP)

    # Where things are.

    def grips(self) -> list[tuple[Thing, QRectF]]:
        """What can be carried, each with its grip."""
        scale, corner = self.placed()
        above = corner.y() - GRIP - GAP
        found: list[tuple[Thing, QRectF]] = [
            (
                (COLUMN, name),
                QRectF(corner.x() + left * scale, above, (right - left) * scale, GRIP),
            )
            for name, (left, right) in zip(self.fields, self.columns, strict=True)
        ]
        for row in self.rows:
            if mates(self.rows, row):
                top, high = corner.y() + row.top * scale, (row.bottom - row.top) * scale
                box = QRectF(corner.x() - GRIP - GAP, top + 1, GRIP, max(high - 2, 3))
                found.append(((row.kind, row.name), box))
        return found

    def pictures_at(self) -> list[tuple[str, QRectF]]:
        """Each block's picture cell."""
        if "picture" not in self.fields:
            return []
        scale, corner = self.placed()
        left, right = self.columns[self.fields.index("picture")]
        return [
            (
                row.name,
                QRectF(
                    corner.x() + left * scale,
                    corner.y() + row.top * scale,
                    (right - left) * scale,
                    (row.bottom - row.top) * scale,
                ).adjusted(2, 2, -2, -2),
            )
            for row in self.rows
            if row.kind == "block"
        ]

    def row(self, thing: Thing) -> BlockTableRow | None:
        """The row ``thing`` is."""
        return next((row for row in self.rows if (row.kind, row.name) == thing), None)

    def _spans(self, thing: Thing) -> list[tuple[float, float]]:
        """The edges of what ``thing`` is moved among, along the way it
        goes, in pixels."""
        scale, corner = self.placed()
        if thing[0] == COLUMN:
            return [(corner.x() + a * scale, corner.x() + b * scale) for a, b in self.columns]
        row = self.row(thing)
        spans = [reach(self.rows, mate) for mate in mates(self.rows, row)] if row else []
        return [(corner.y() + a * scale, corner.y() + b * scale) for a, b in spans]

    def place(self, thing: Thing) -> tuple[int, int]:
        """Which one ``thing`` is among those it is moved among, and how many
        they are."""
        if thing[0] == COLUMN:
            return self.fields.index(thing[1]), len(self.fields)
        row = self.row(thing)
        found = mates(self.rows, row) if row is not None else []
        return (found.index(row), len(found)) if row in found else (0, 0)

    def _grip_at(self, position: QPointF) -> Thing | None:
        return next((thing for thing, box in self.grips() if box.contains(position)), None)

    def _picture_at(self, position: QPointF) -> str | None:
        found = self.pictures_at()
        return next((name for name, box in found if box.contains(position)), None)

    def mark(self) -> QRectF | None:
        """Where what is being carried would go."""
        if self._pressed is None or self._gap is None or self.sample is None:
            return None
        thing, spans = self._pressed[0], self._spans(self._pressed[0])
        at = spans[self._gap][0] if self._gap < len(spans) else spans[-1][1]
        scale, corner = self.placed()
        wide, high = (side * scale for side in self.sample[0])
        out = GRIP + GAP
        if thing[0] == COLUMN:
            return QRectF(at - 2, corner.y() - out, 4, high + out)
        return QRectF(corner.x() - out, at - 2, wide + out, 4)

    # The mouse and the keys.

    def pick(self, thing: Thing | None) -> None:
        """Chooses ``thing``."""
        self.picked = thing
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        thing = self._grip_at(event.position())
        if thing is not None:
            self._pressed = (thing, event.position())
            self.pick(thing)
            self.chosen.emit(thing)
        elif (name := self._picture_at(event.position())) is not None:
            self.pick(("block", name))
            self.chosen.emit(("block", name))
            self.picture.emit(name)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        position = event.position()
        if self._pressed is None:
            shape = Qt.CursorShape.ArrowCursor
            if self._grip_at(position) is not None:
                shape = Qt.CursorShape.OpenHandCursor
            elif self._picture_at(position) is not None:
                shape = Qt.CursorShape.PointingHandCursor
            self.setCursor(shape)
            return
        thing, start = self._pressed
        across = thing[0] == COLUMN
        now, was = (position.x(), start.x()) if across else (position.y(), start.y())
        if self._gap is None and abs(now - was) < DRAG:
            return
        gap = sum(now > (a + b) / 2 for a, b in self._spans(thing))
        if gap != self._gap:
            self._gap = gap
            self.update()
        if (area := self._area()) is not None and not across:
            area.ensureVisible(0, round(now), 0, 24)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        pressed, gap = self._pressed, self._gap
        self._pressed = self._gap = None
        self.update()
        if pressed is not None and gap is not None:
            at, _count = self.place(pressed[0])
            if gap not in (at, at + 1):
                self.moved.emit(pressed[0], gap)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        """The arrows go from one to the next; Space changes a block."""
        steps = {
            Qt.Key.Key_Left: (True, -1),
            Qt.Key.Key_Right: (True, 1),
            Qt.Key.Key_Up: (False, -1),
            Qt.Key.Key_Down: (False, 1),
        }
        step = steps.get(Qt.Key(event.key()))
        if step is None:
            if event.key() == Qt.Key.Key_Space and self.picked and self.picked[0] == "block":
                self.picture.emit(self.picked[1])
                return
            super().keyPressEvent(event)
            return
        across, by = step
        things = [thing for thing, _box in self.grips() if (thing[0] == COLUMN) == across]
        if not things:
            return
        if self.picked in things:
            thing = things[max(0, min(len(things) - 1, things.index(self.picked) + by))]
        else:
            thing = things[0 if by > 0 else -1]
        self.pick(thing)
        self.chosen.emit(thing)
        if (area := self._area()) is not None:
            box = dict(self.grips())[thing].center()
            area.ensureVisible(round(box.x()), round(box.y()), 0, 40)

    def tip_at(self, position: QPointF) -> str:
        """What the thing under the mouse is, and what it does."""
        if (thing := self._grip_at(position)) is not None:
            name = field_label(thing[1]) if thing[0] == COLUMN else self.titles.get(thing[1], "")
            return tr("{name}: drag it to another place", name=name)
        if (block := self._picture_at(position)) is not None:
            return tr("Change block {name}", name=self.titles.get(block, block))
        return ""

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            QToolTip.showText(event.globalPos(), self.tip_at(QPointF(event.pos())), self)
            return True
        return super().event(event)

    # Drawing.

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        painter = QPainter(self)
        palette = self.palette()
        orange = accent(palette)
        dashed = QPen(orange, 1, Qt.PenStyle.DashLine)
        for _name, box in self.pictures_at():
            painter.setPen(dashed)
            painter.drawRect(box.toAlignedRect())
        for thing, box in self.grips():
            on = thing == self.picked
            painter.fillRect(box, orange if on else palette.button().color())
            painter.setPen(palette.color(QPalette.ColorRole.Mid))
            painter.drawRect(box.toRect().adjusted(0, 0, -1, -1))
            ink = QPalette.ColorRole.Base if on else QPalette.ColorRole.ButtonText
            _dots(painter, box, palette.color(ink))
        if (mark := self.mark()) is not None:
            painter.fillRect(mark, orange)
        painter.end()


def _dots(painter: QPainter, box: QRectF, color: QColor) -> None:
    """The six dots of a grip, as many as it has room for."""
    center = box.center()
    rows = (-4, 0, 4) if box.height() >= 12 else (0,)
    for x in (-2, 2) if box.width() >= 8 else ():
        for y in rows:
            painter.fillRect(QRectF(center.x() + x - 1, center.y() + y - 1, 2, 2), color)


__all__ = ["COLUMN", "BlockTableView", "Thing"]
