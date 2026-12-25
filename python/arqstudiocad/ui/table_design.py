"""The Design group of the Table Editor tab (ADR 0069 D6): the gallery of the
predefined designs, which shows on the table the one pointed at, and which
parts of its design the table shows. What changes the table is in
:mod:`arqstudiocad.ui.table_tools`.
"""

from collections.abc import Callable, Sequence
from typing import Protocol

from PySide6.QtCore import QEvent, QRect, QSize, Qt, QTimer, Signal, SignalInstance, Slot
from PySide6.QtGui import QColor, QContextMenuEvent, QKeyEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadColor, CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.table_designs import (
    GROUPS,
    Design,
    Kept,
    TableLook,
    design_name,
    group_designs,
    group_names,
)
from arqstudiocad.ui.help_popup import explain
from arqstudiocad.ui.ribbon import IconMenu

#: The cards of the gallery (the mockup's), and how many go in a row.
CARD = QSize(62, 44)
COLUMNS = 7
GAP = 6
#: How high the cards' list is before it scrolls.
LIST_HEIGHT = 330
#: How long the pointer stays on a card before the table shows it, in ms.
WAIT = 80
#: The color of the card of the design the table has, and of the others.
CHOSEN, EDGE = QColor("#FF8A1F"), QColor("#7A818B")
#: What is drawn on paper in the table's own color.
INK = QColor("#161616")


class Designs(Protocol):
    """What the gallery and the options act on: the table's tools."""

    refreshed: SignalInstance

    @property
    def look(self) -> TableLook | None: ...
    @property
    def has_total(self) -> bool: ...
    def kept_designs(self) -> list[Kept]: ...
    def forget_design(self, kept: Kept) -> None: ...
    def try_design(self, design: Design | None, name: str) -> None: ...
    def stop_trying(self) -> None: ...
    def set_design(self, design: Design | None, name: str = "") -> None: ...
    def show_part(self, part: str, on: bool) -> None: ...


def _color(color: CadColor | None, without: QColor) -> QColor:
    if color is None or color.kind not in ("rgb", "index"):
        return without
    return QColor(*color.display_rgb())


def paint_design(painter: QPainter, rect: QRect, design: Design | None) -> None:
    """``design`` small on paper: a header and four rows; a plain grid for
    None, a table style without one."""
    plain = CadColor.by_block()
    rows: list[tuple[CadColor | None, CadColor, CadColor | None]] = [(None, plain, plain)] * 5
    grid: CadColor | None = plain
    if design is not None:
        rows, grid = CadDocument.table_design_thumb(*design)
    painter.fillRect(rect, Qt.GlobalColor.white)
    high = rect.height() / len(rows)
    for at, (fill, ink, line) in enumerate(rows):
        top = rect.top() + round(at * high)
        row = QRect(rect.left(), top, rect.width(), rect.top() + round((at + 1) * high) - top)
        if fill is not None:
            painter.fillRect(row, _color(fill, INK))
        if line is not None:
            painter.fillRect(QRect(row.left(), top, row.width(), 1), _color(line, INK))
        middle = row.center().y() + 1
        for left in range(row.left() + 3, row.right() - 6, 11):
            painter.fillRect(QRect(left, middle, 6, 1), _color(ink, INK))
    if grid is not None:
        for left in range(rect.left() + 11, rect.right(), 11):
            painter.fillRect(QRect(left, rect.top(), 1, rect.height()), _color(grid, INK))


class DesignCard(QToolButton):
    """A design of the gallery, drawn small. Its arrows and Enter are the
    gallery's."""

    pointed = Signal()
    left = Signal()
    #: A design of the user's is taken out of the gallery.
    forgotten = Signal()

    def __init__(self, design: Design | None, name: str, own: bool = False) -> None:
        super().__init__()
        self.design, self.name, self._own = design, name, own
        self.setCheckable(True)
        self.setFixedSize(CARD)
        self.setToolTip(name)
        self.setAccessibleName(name)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        paint_design(painter, self.rect().adjusted(2, 2, -2, -2), self.design)
        lit = self.isChecked() or self.hasFocus() or self.underMouse()
        painter.setPen(CHOSEN if lit else EDGE)
        wide = 2 if self.isChecked() or self.hasFocus() else 1
        for inset in range(wide):
            painter.drawRect(self.rect().adjusted(inset, inset, -inset - 1, -inset - 1))
        painter.end()

    def event(self, event: QEvent) -> bool:
        # The keyboard points at it as the mouse does.
        if event.type() in (QEvent.Type.Enter, QEvent.Type.FocusIn):
            self.pointed.emit()
        elif event.type() in (QEvent.Type.Leave, QEvent.Type.FocusOut):
            self.left.emit()
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        event.ignore()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt API)
        if not self._own:
            return
        menu = QMenu(self)
        menu.addAction(tr("Remove from My Designs"), self.forgotten.emit)
        menu.exec(event.globalPos())


class _List(QScrollArea):
    """The cards' list: the arrows go over the cards, and it follows."""

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        event.ignore()


class DesignPanel(IconMenu):
    """The gallery: the user's designs, then Light, Medium and Dark. The one
    pointed at is shown on the table; a click gives it."""

    def __init__(self, parent: QWidget, tools: Designs) -> None:
        super().__init__(parent)
        self._tools = tools
        self.setObjectName("table_design_gallery")
        #: The cards, by rows, as the arrows go over them.
        self.rows: list[list[DesignCard]] = []
        self._pointed: DesignCard | None = None
        self._wait = QTimer(self)
        self._wait.setSingleShot(True)
        self._wait.setInterval(WAIT)
        self._wait.timeout.connect(self._try)
        self.aboutToShow.connect(self.refresh)
        self.aboutToHide.connect(self._stop)

    def fill(self) -> QWidget:
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(10, 10, 10, 10)
        column.setSpacing(8)
        self._list = _List()
        self._list.setWidgetResizable(True)
        self._list.setFrameShape(QScrollArea.Shape.NoFrame)
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._list.setFixedHeight(LIST_HEIGHT)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        room = self._list.verticalScrollBar().sizeHint().width() + 8
        self._list.setFixedWidth(COLUMNS * (CARD.width() + GAP) + room)
        column.addWidget(self._list)
        row = QHBoxLayout()
        self.remove_button, self.close_button = QPushButton(), QPushButton()
        self.remove_button.setObjectName("remove_design")
        for button in (self.remove_button, self.close_button):
            button.setAutoDefault(False)
        self.remove_button.clicked.connect(lambda: self._give(None, ""))
        self.close_button.clicked.connect(self.close)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        row.addWidget(self.close_button)
        column.addLayout(row)
        return body

    def refresh(self) -> None:
        """Shows the designs there are, the table's chosen."""
        look = self._tools.look
        now = None if look is None else look["design"]
        self.remove_button.setText(tr("Remove Design"))
        self.remove_button.setEnabled(now is not None)
        self.close_button.setText(tr("Close"))
        self.rows, self.buttons, self._pointed = [], [], None
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        kept = self._tools.kept_designs()
        names = group_names()
        plain = "Standard" if look is None or look["base"] is None else look["base"]
        if kept:
            cards = [self._card(each.design, each.name, now, each) for each in kept]
            self._section(column, tr("My Designs"), cards)
        for group in GROUPS:
            cards = [self._card(None, plain, now)] if group == "light" else []
            self._section(column, names[group], cards) if cards else None
            designs = [self._card(d, design_name(d), now) for d in group_designs(group)]
            self._section(column, "" if cards else names[group], designs)
        column.addStretch(1)
        self._list.setWidget(body)
        body.show()
        chosen = next((card for row in self.rows for card in row if card.isChecked()), None)
        if chosen is not None:
            QTimer.singleShot(0, chosen, lambda: self._list.ensureWidgetVisible(chosen))

    def _card(
        self, design: Design | None, name: str, now: Design | None, kept: Kept | None = None
    ) -> DesignCard:
        card = DesignCard(design, name, kept is not None)
        card.setChecked(design == now)
        card.pointed.connect(lambda: self._point(card))
        card.left.connect(lambda: self._point(None))
        card.clicked.connect(lambda: self._give(design, name))
        if kept is not None:
            card.forgotten.connect(lambda: self._forget(kept))
        self.buttons.append(card)
        return card

    def _section(self, column: QVBoxLayout, title: str, cards: Sequence[DesignCard]) -> None:
        if title:
            label = QLabel(title)
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            column.addWidget(label)
        grid = QGridLayout()
        grid.setHorizontalSpacing(GAP)
        grid.setVerticalSpacing(GAP)
        for at, card in enumerate(cards):
            grid.addWidget(card, at // COLUMNS, at % COLUMNS)
        grid.setColumnStretch(COLUMNS, 1)
        column.addLayout(grid)
        self.rows += [list(cards[at : at + COLUMNS]) for at in range(0, len(cards), COLUMNS)]

    def _forget(self, kept: Kept) -> None:
        self._tools.forget_design(kept)
        self.refresh()

    # The table shows the one pointed at

    def _point(self, card: DesignCard | None) -> None:
        self._pointed = card
        self._wait.start()

    @Slot()
    def _try(self) -> None:
        card = self._pointed
        if card is None or not self.isVisible():
            self._tools.stop_trying()
        else:
            self._tools.try_design(card.design, card.name)

    def _stop(self) -> None:
        self._pointed = None
        self._tools.stop_trying()

    def _give(self, design: Design | None, name: str) -> None:
        self.close()
        self._tools.set_design(design, name)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        """Up and down go to the card over or under it; from the last ones,
        to the buttons."""
        at = self.focusWidget()
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(Qt.Key(event.key()))
        if step is not None and isinstance(at, DesignCard):
            row = next(i for i, cards in enumerate(self.rows) if at in cards)
            to = row + step
            if to >= len(self.rows):
                button = self.remove_button if self.remove_button.isEnabled() else self.close_button
                button.setFocus(Qt.FocusReason.TabFocusReason)
            elif to >= 0:
                beside = self.rows[to]
                card = beside[min(self.rows[row].index(at), len(beside) - 1)]
                card.setFocus(Qt.FocusReason.TabFocusReason)
                self._list.ensureWidgetVisible(card)
            return
        super().keyPressEvent(event)
        if isinstance(now := self.focusWidget(), DesignCard):
            self._list.ensureWidgetVisible(now)


#: The parts a design has, in two columns, by rows; the total is a row of the
#: table and not of its design.
PARTS = ("header", "bands", "first", "total", "columns", "last")


class DesignParts(QWidget):
    """Which parts of its design the table shows, in the panel under the
    group's name."""

    #: The panel gives it its whole width.
    whole = True

    def __init__(self, tools: Designs, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tools = tools
        self.boxes: dict[str, QCheckBox] = {}
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        for at, part in enumerate(PARTS):
            box = self.boxes[part] = QCheckBox()
            box.setObjectName(f"design_{part}")
            box.clicked.connect(self._part(part))
            explain(box, f"table:part_{part}")
            grid.addWidget(box, at // 2, at % 2)
        self.note = QLabel()
        self.note.setWordWrap(True)
        grid.addWidget(self.note, len(PARTS) // 2, 0, 1, 2)
        tools.refreshed.connect(self.refresh)
        self.retranslate()

    def parts(self) -> list[QCheckBox]:
        """What it is made of, each with a text of its own."""
        return list(self.boxes.values())

    def _part(self, part: str) -> Callable[[bool], None]:
        return lambda on: self._tools.show_part(part, on)

    def retranslate(self) -> None:
        for part, name in {
            "header": tr("Header row"),
            "bands": tr("Banded rows"),
            "first": tr("First column"),
            "total": tr("Total row"),
            "columns": tr("Banded columns"),
            "last": tr("Last column"),
        }.items():
            self.boxes[part].setText(name)
            self.boxes[part].setAccessibleName(name)
        self.note.setText(tr("The style of this table has no bands: choose a design first."))
        self.setAccessibleName(tr("Parts of the design"))
        self.refresh()

    @Slot()
    def refresh(self) -> None:
        look = self._tools.look
        options = None if look is None else look["options"]
        for part, box in self.boxes.items():
            if part == "total":
                box.setChecked(self._tools.has_total)
                box.setEnabled(look is not None)
                continue
            box.setEnabled(options is not None)
            shown = {} if options is None else dict(options)
            box.setChecked(bool(shown.get(part, False)))
        self.note.setVisible(look is not None and options is None)


__all__ = ["COLUMNS", "PARTS", "DesignCard", "DesignPanel", "DesignParts", "paint_design"]
