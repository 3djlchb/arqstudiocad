"""A hatch pattern made from objects of the drawing (ADR 0070 D2): which of
those picked, the tile they are repeated in, and the pattern as it comes out.
It closes to pick in the drawing, and opens again with what it had. As the
mockup approved on 2026-12-24."""

import math
from collections.abc import Iterable
from dataclasses import replace
from typing import Literal

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QHelpEvent, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.hatch_patterns import MODEL, HatchPattern
from arqstudiocad.i18n import tr
from arqstudiocad.pattern_drafts import (
    MOST_LINES,
    PatternDraft,
    Stroke,
    Tiling,
    box_of,
    strokes_of,
    tiling,
)
from arqstudiocad.ui.dialog_look import Check, Fieldset, NumberField, accent, dialog_sheet, small
from arqstudiocad.ui.number_format import format_number
from arqstudiocad.ui.pattern_names import NameFields, error_label
from arqstudiocad.ui.pattern_picture import PatternView, number_in, set_number

#: The choices of lines for a whole circle.
PIECES = (8, 16, 32)
#: How near an object the pointer picks it, in pixels.
NEAR = 7.0
MARGIN = 20


class ObjectsPicture(QWidget):
    """The objects picked, over the tile: a click leaves one out, or takes
    it in again."""

    clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._objects: dict[int, list[Stroke]] = {}
        self._out: frozenset[int] = frozenset()
        self._tile: tuple[float, float] | None = None
        self.setMinimumSize(320, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt's name)
        return QSize(410, 410)

    def show_objects(
        self,
        objects: dict[int, list[Stroke]],
        out: frozenset[int],
        tile: tuple[float, float] | None,
    ) -> None:
        """Shows ``objects``, those ``out`` greyed, and the tile from 0,0."""
        self._objects, self._out, self._tile = objects, out, tile
        self.update()

    def _place(self) -> tuple[float, QPointF]:
        """How many pixels a millimetre is, and where 0,0 goes."""
        strokes = [s for each in self._objects.values() for s in each]
        if self._tile is not None:
            strokes.append(((0.0, 0.0), self._tile, False))
        (x0, y0), (x1, y1) = box_of(strokes) or ((0.0, 0.0), (1.0, 1.0))
        room = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        k = min(room.width() / max(x1 - x0, 1e-9), room.height() / max(y1 - y0, 1e-9))
        middle = room.center()
        return k, QPointF(middle.x() - (x0 + x1) / 2 * k, middle.y() + (y0 + y1) / 2 * k)

    def under(self, at: QPointF) -> int | None:
        """The object nearest to ``at``, if it is near."""
        k, zero = self._place()
        best, found = NEAR, None
        for entity, strokes in self._objects.items():
            for (ax, ay), (bx, by), _curved in strokes:
                a = QPointF(zero.x() + ax * k, zero.y() - ay * k)
                away = _distance(at, a, QPointF(zero.x() + bx * k, zero.y() - by * k))
                if away < best:
                    best, found = away, entity
        return found

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt's name)
        entity = self.under(event.position())
        if entity is not None and event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(entity)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and event.type() == QEvent.Type.ToolTip:
            entity = self.under(QPointF(event.pos()))
            if entity is None:
                QToolTip.hideText()
            else:
                out = entity in self._out
                says = tr("Click to take it in") if out else tr("Click to leave it out")
                QToolTip.showText(event.globalPos(), says, self)
            return True
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.base())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        k, zero = self._place()
        if self._tile is not None:
            width, height = self._tile
            painter.setPen(QPen(accent(palette), 1.2, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(zero.x(), zero.y() - height * k, width * k, height * k))
        for entity, strokes in self._objects.items():
            path = QPainterPath()
            dots = []
            for a, b, _curved in strokes:
                start = QPointF(zero.x() + a[0] * k, zero.y() - a[1] * k)
                if a == b:
                    dots.append(start)
                    continue
                if path.currentPosition() != start or path.isEmpty():
                    path.moveTo(start)
                path.lineTo(zero.x() + b[0] * k, zero.y() - b[1] * k)
            ink = palette.mid() if entity in self._out else palette.highlight()
            round_ends = Qt.PenCapStyle.RoundCap
            painter.setPen(QPen(ink.color(), 2, Qt.PenStyle.SolidLine, round_ends))
            painter.drawPath(path)
            painter.setPen(QPen(ink.color(), 5, Qt.PenStyle.SolidLine, round_ends))
            painter.drawPoints(dots)
        if not self._objects:
            painter.setPen(palette.placeholderText().color())
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            says = tr("Select in the drawing the objects of the pattern.")
            painter.drawText(self.rect().adjusted(40, 40, -40, -40), flags, says)
        painter.setPen(QPen(palette.mid().color(), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


def _distance(at: QPointF, a: QPointF, b: QPointF) -> float:
    """From ``at`` to the segment from ``a`` to ``b``."""
    way, to = b - a, at - a
    length = QPointF.dotProduct(way, way)
    along = 0.0 if length == 0 else max(0.0, min(1.0, QPointF.dotProduct(to, way) / length))
    gone = to - way * along
    return math.hypot(gone.x(), gone.y())


class PatternDrawingDialog(QDialog):
    """A new pattern of the user's from objects of ``document``; ``draft``
    is what it had when it closed to pick in the drawing."""

    def __init__(
        self,
        document: CadDocument,
        draft: PatternDraft,
        taken: Iterable[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Make a pattern from a drawing"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document = document
        self._draft = replace(draft, pick=None)
        self._made = Tiling()
        self.names = NameFields(draft.name, draft.description, taken, self)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self.names)
        middle = QHBoxLayout()
        middle.setSpacing(16)
        middle.addLayout(self._objects_column(), 1)
        middle.addLayout(self._choices_column())
        left.addLayout(middle, 1)
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addLayout(left, 1)
        body.addLayout(self._picture_column())
        buttons = QDialogButtonBox(self)
        self.go = buttons.addButton(tr("OK"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addLayout(body, 1)
        layout.addWidget(buttons)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.resize(1160, 700)
        self._place_tile()
        self._refresh(fit=True)
        for field in (self.width_field, self.height_field):
            field.lineEdit().textChanged.connect(lambda _text: self._refresh())
        self.names.changed.connect(self._judge)

    # What it is made of.

    def _objects_column(self) -> QVBoxLayout:
        self.objects = ObjectsPicture(self)
        self.objects.setAccessibleName(tr("The objects picked and the tile"))
        self.objects.clicked.connect(self.turn_out)
        column = QVBoxLayout()
        column.setSpacing(6)
        column.addWidget(QLabel(tr("Objects picked (click one to leave it out):"), self))
        column.addWidget(self.objects, 1)
        column.addWidget(QLabel(tr("In dashes, the tile that is repeated"), self))
        return column

    def _choices_column(self) -> QVBoxLayout:
        pick = Fieldset(tr("Pick in the drawing"), self)
        self.pick_objects = QPushButton(tr("Select Objects"), pick)
        self.pick_objects.clicked.connect(lambda _on=False: self._close_for("objects"))
        self.pick_tile = QPushButton(tr("Mark the tile"), pick)
        self.pick_tile.setToolTip(tr("By two opposite corners. Until then, the objects' own size."))
        self.pick_tile.clicked.connect(lambda _on=False: self._close_for("tile"))
        for button in (self.pick_objects, self.pick_tile):
            pick.add(button)
        tile = Fieldset(tr("The tile that is repeated"), self)
        self.width_field = NumberField(0.0, zero=False, parent=tile)
        self.height_field = NumberField(0.0, zero=False, parent=tile)
        for text, field in (
            (tr("Width, in mm:"), self.width_field),
            (tr("Height, in mm:"), self.height_field),
        ):
            field.setFixedSize(98, max(24, field.fontMetrics().height() + 9))
            field.setAccessibleName(text.rstrip(":"))
            tile.field(text, field)
        wide = max(label.sizeHint().width() for label in tile.labels)
        for label in tile.labels:
            label.setFixedWidth(wide)
        curves = Fieldset(tr("Lines for a whole circle"), self)
        chips = QHBoxLayout()
        chips.setSpacing(5)
        self.pieces: dict[int, QPushButton] = {}
        group = QButtonGroup(self)
        for count in PIECES:
            button = QPushButton(str(count), curves)
            button.setCheckable(True)
            small(button, 44, 26)
            button.setChecked(count == self._draft.pieces)
            button.clicked.connect(lambda _on=False, count=count: self._set_pieces(count))
            group.addButton(button)
            self.pieces[count] = button
            chips.addWidget(button)
        chips.addStretch(1)
        curves.add(chips)
        why = QLabel(
            tr("A pattern has only straight lines. More of them, a rounder and heavier one."),
            curves,
        )
        why.setWordWrap(True)
        curves.add(why)
        self.report = QLabel(self)
        self.report.setWordWrap(True)
        self.warning = error_label(self)
        self.warning.setWordWrap(True)
        column = QVBoxLayout()
        column.setSpacing(12)
        column.addStrut(250)
        for widget in (pick, tile, curves, self.report, self.warning):
            widget.setMaximumWidth(250)
            column.addWidget(widget)
        column.addStretch(1)
        return column

    def _picture_column(self) -> QVBoxLayout:
        self.view = PatternView(self)
        self.view.setFixedWidth(400)
        self.view.picture.setAccessibleName(tr("The pattern being made"))
        self.tile_shown = Check(tr("Show the tile"), self)
        self.tile_shown.setChecked(self._draft.tile_shown)
        self.tile_shown.toggled.connect(lambda _on: self._refresh())
        column = QVBoxLayout()
        column.setSpacing(8)
        column.addWidget(QLabel(tr("Preview, repeated:"), self))
        column.addWidget(self.view, 1)
        column.addWidget(self.tile_shown)
        return column

    # What it holds.

    def _place_tile(self) -> None:
        """The tile the user marked or, until then, the objects' own box."""
        corner, size = self._draft.corner, self._draft.size
        if corner is None:
            unit = self._document.millimetres_per_unit()
            found = strokes_of(self._document, self._draft.ids, self._draft.pieces, (0.0, 0.0))
            box = box_of(s for each in found.values() for s in each)
            if box is not None:
                (x0, y0), (x1, y1) = box
                corner = (x0 / unit, y0 / unit)
                size = size or (round(x1 - x0, 6), round(y1 - y0, 6))
        self._corner = corner or (0.0, 0.0)
        #: The size it has unless the user says another.
        self._own_size = size if self._draft.size is None else None
        for field, value in zip((self.width_field, self.height_field), size or (), strict=False):
            if value > 0:
                set_number(field, value)

    def size_typed(self) -> tuple[float, float] | None:
        """The tile's width and height, in millimetres."""
        width, height = number_in(self.width_field, 0.0), number_in(self.height_field, 0.0)
        return None if width is None or height is None else (width, height)

    def turn_out(self, entity: int) -> None:
        """Leaves an object out, or takes it in again."""
        self._draft = replace(self._draft, out=self._draft.out ^ {entity})
        self._refresh()

    def _set_pieces(self, count: int) -> None:
        self._draft = replace(self._draft, pieces=count)
        self._refresh()

    def _refresh(self, fit: bool = False) -> None:
        draft, size = self._draft, self.size_typed()
        found = strokes_of(self._document, draft.ids, draft.pieces, self._corner)
        self.objects.show_objects(found, draft.out, size)
        inside = {entity: each for entity, each in found.items() if entity not in draft.out}
        self._made = Tiling() if size is None else tiling(inside, *size)
        pattern = HatchPattern("", "", self._made.lines)
        if fit:
            self.view.picture.show_pattern(pattern)
        else:
            self.view.picture.follow(pattern)
        self.view.picture.show_tile(size if self.tile_shown.isChecked() else None)
        self.report.setText(
            tr(
                "Objects: {used} of {count}. Families of lines: {lines}.",
                used=len(inside),
                count=len(found),
                lines=len(self._made.lines),
            )
        )
        self.warning.setText(self._warning(bool(found), bool(inside), size is not None))
        self._judge()

    def _warning(self, any_found: bool, any_inside: bool, sized: bool) -> str:
        if not any_found:
            if self._draft.ids:
                return tr(
                    "Those objects cannot be used: only lines, polylines, arcs, circles, "
                    "ellipses, splines and points, seen in plan."
                )
            return ""
        if not any_inside:
            return tr("Take in one object at least.")
        if not sized:
            return tr("The tile needs a width and a height.")
        if self._made.too_many:
            return tr("Too many lines: a pattern has {count} at most.", count=MOST_LINES)
        degrees = format_number(round(math.degrees(self._made.most), 2))
        if self._made.turned == 1:
            return tr("One line was turned {angle}° to repeat from tile to tile.", angle=degrees)
        if self._made.turned:
            return tr(
                "{count} lines were turned up to {angle}° to repeat from tile to tile.",
                count=self._made.turned,
                angle=degrees,
            )
        return ""

    def _judge(self) -> None:
        self.go.setEnabled(self.names.good() and bool(self._made.lines))

    def draft(self) -> PatternDraft:
        """What it holds now."""
        name, description = self.names.name.text(), self.names.description.text()
        # The objects' own size is not kept: others may be picked.
        size = self.size_typed()
        return replace(
            self._draft,
            name=name,
            description=description,
            size=None if size == self._own_size else size,
            tile_shown=self.tile_shown.isChecked(),
        )

    def _close_for(self, pick: Literal["objects", "tile"]) -> None:
        self._draft = replace(self.draft(), pick=pick)
        self.done(QDialog.DialogCode.Rejected)

    def picking(self) -> PatternDraft | None:
        """What it holds, when it closed to pick in the drawing."""
        return self._draft if self._draft.pick is not None else None

    def pattern(self) -> HatchPattern:
        """The pattern made."""
        name, description = self.names.values()
        return HatchPattern(name, description, self._made.lines, comments=(MODEL,))
