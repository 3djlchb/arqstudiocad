"""The start page's recent drawings (ADR 0063 D3, D7), in its two views: a
grid of cards with their previews, or a list with columns. One widget draws
both, so the chosen entry, the keyboard and the menus are the same.

Every entry is painted, not made of widgets: a drawing more costs a row of
data, and nothing at start-up.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Literal, get_args

from PySide6.QtCore import (
    QEvent,
    QLocale,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QPointF,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QHelpEvent,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QListView,
    QListWidget,
    QListWidgetItem,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolTip,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.interface_font import fix_height, follow, grown, line_height

View = Literal["thumbnails", "list"]
#: The two views, the first one the default.
VIEWS: tuple[View, ...] = get_args(View)

#: An entry's data: its path, date, type, size, pin, whether its file is
#: there, its picture.
PATH_ROLE = Qt.ItemDataRole.UserRole
DATE_ROLE = PATH_ROLE + 1
TYPE_ROLE = PATH_ROLE + 2
SIZE_ROLE = PATH_ROLE + 3
PINNED_ROLE = PATH_ROLE + 4
FOUND_ROLE = PATH_ROLE + 5
PICTURE_ROLE = PATH_ROLE + 6

#: The narrowest card, the space between cards, a picture's shape.
CARD_WIDTH = 200
GAP = 10
SHAPE = (240, 130)
#: The list's rows, and its columns' widths (the name takes the rest).
ROW_HEIGHT = 40
INDENT, PICTURE, SPACE, DATE, TYPE, SIZE, END = 26, QSize(56, 30), 10, 150, 50, 70, 44
#: A pin's place, square.
PIN = 22

Index = QModelIndex | QPersistentModelIndex


def pin_icon(color: QColor, filled: bool, selected: QColor | None = None) -> QIcon:
    """A drawing pin, outlined or filled, 16 px drawn at twice the size; in
    ``selected`` on the chosen row."""
    icon = QIcon(pin_pixmap(color, filled))
    if selected is not None:
        icon.addPixmap(pin_pixmap(selected, filled), QIcon.Mode.Selected)
    return icon


def pin_pixmap(color: QColor, filled: bool) -> QPixmap:
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = painter.pen()
    pen.setColor(color)
    pen.setWidthF(2.4)
    painter.setPen(pen)
    head = QPainterPath()
    head.moveTo(11, 4)
    head.lineTo(21, 4)
    head.lineTo(19.5, 13)
    head.lineTo(24, 18)
    head.lineTo(24, 20)
    head.lineTo(8, 20)
    head.lineTo(8, 18)
    head.lineTo(12.5, 13)
    head.closeSubpath()
    painter.setBrush(color if filled else Qt.GlobalColor.transparent)
    painter.drawPath(head)
    painter.drawLine(QPointF(16, 20), QPointF(16, 29))
    painter.end()
    return pixmap


def small_font(font: QFont) -> QFont:
    """``font`` a little smaller, for a card's second and third lines."""
    small = QFont(font)
    small.setPointSizeF(max(6.0, font.pointSizeF() * 0.92))
    return small


def strong_font(font: QFont) -> QFont:
    strong = QFont(font)
    strong.setWeight(QFont.Weight.DemiBold)
    return strong


class EntryDelegate(QStyledItemDelegate):
    """Draws an entry as a card or a row."""

    def __init__(self, files: "RecentDrawings") -> None:
        super().__init__(files)
        self._files = files
        self._pins: dict[tuple[int, bool], QPixmap] = {}
        self._reduced: dict[tuple[int, int, int], QPixmap] = {}

    def sizeHint(self, option: QStyleOptionViewItem, index: Index) -> QSize:  # noqa: N802
        return self._files.entry_size()

    def pin_rect(self, entry: QRect) -> QRect:
        """Where ``entry``'s pin is."""
        if self._files.view == "list":
            return QRect(
                entry.right() - 12 - PIN, entry.top() + (entry.height() - PIN) // 2, PIN, PIN
            )
        card = self._card(entry)
        return QRect(card.right() - 4 - PIN, card.bottom() - 5 - PIN, PIN, PIN)

    def helpEvent(  # noqa: N802 (Qt API)
        self,
        event: QHelpEvent,
        view: QAbstractItemView,
        option: QStyleOptionViewItem,
        index: Index,
    ) -> bool:
        if event.type() != QEvent.Type.ToolTip or not index.isValid():
            return False
        if self._files.pin_place(index.row()).contains(event.pos()):
            text = pin_text(bool(index.data(PINNED_ROLE)))
        else:
            text = str(index.data(PATH_ROLE))
        QToolTip.showText(event.globalPos(), text, view)
        return True

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        painter.save()
        if self._files.view == "list":
            self._paint_row(painter, option.rect, index)
        else:
            self._paint_card(painter, self._card(option.rect), index)
        painter.restore()

    @staticmethod
    def _card(entry: QRect) -> QRect:
        half = GAP // 2
        return entry.adjusted(half, half, -half, -half)

    def _colors(self, index: Index) -> tuple[bool, QColor, QColor, QColor]:
        """Whether ``index`` is chosen; its background, name, other text."""
        palette = self._files.palette()
        role = QPalette.ColorRole
        if index == self._files.currentIndex():
            white = palette.color(role.HighlightedText)
            return True, palette.color(QPalette.ColorGroup.Active, role.Highlight), white, white
        return (
            False,
            palette.color(role.Base),
            palette.color(role.Text),
            palette.color(role.PlaceholderText),
        )

    def _paint_card(self, painter: QPainter, card: QRect, index: Index) -> None:
        chosen, back, text, other = self._colors(index)
        mid = self._files.palette().color(QPalette.ColorRole.Mid)
        painter.fillRect(card, back)
        picture = QRect(card.left() + 1, card.top() + 1, card.width() - 2, picture_height(card))
        self._paint_picture(painter, picture, index, 58)
        painter.setPen(back if chosen else mid)
        painter.drawRect(card.adjusted(0, 0, -1, -1))
        font = self._files.font()
        name, small = self._name_font(font, index), small_font(font)
        left, width = card.left() + 8, card.width() - 8 - 30
        top = picture.bottom() + 6
        kind_and_size = (index.data(TYPE_ROLE), index.data(SIZE_ROLE))
        lines = (
            (name, text, str(index.data(Qt.ItemDataRole.DisplayRole))),
            (small, other, str(index.data(DATE_ROLE))),
            (small, other, " · ".join(t for t in kind_and_size if t)),
        )
        for line_font, color, line in lines:
            metrics = QFontMetrics(line_font)
            painter.setFont(line_font)
            painter.setPen(color)
            shown = metrics.elidedText(line, Qt.TextElideMode.ElideRight, width)
            painter.drawText(left, top + metrics.ascent(), shown)
            top += metrics.height() + 1
        self._paint_pin(painter, self.pin_rect(card.adjusted(-5, -5, 5, 5)), index, chosen)

    def _paint_row(self, painter: QPainter, row: QRect, index: Index) -> None:
        chosen, back, text, other = self._colors(index)
        painter.fillRect(row, back)
        if not chosen:
            painter.setPen(self._files.palette().color(QPalette.ColorRole.AlternateBase))
            painter.drawLine(row.bottomLeft(), row.bottomRight())
        font = self._files.font()
        columns = self._files.columns(row.width())
        at = columns[0]
        picture = QRect(QPoint(at[0], row.top() + (row.height() - PICTURE.height()) // 2), PICTURE)
        self._paint_picture(painter, picture, index, 18)
        right = Qt.AlignmentFlag.AlignRight
        left = Qt.AlignmentFlag.AlignLeft
        cells = (
            (self._name_font(font, index), text, Qt.ItemDataRole.DisplayRole, left),
            (font, other, DATE_ROLE, left),
            (font, other, TYPE_ROLE, left),
            (font, other, SIZE_ROLE, right),
        )
        for (cell_font, color, role, side), (start, width) in zip(cells, columns[1:], strict=True):
            painter.setFont(cell_font)
            painter.setPen(color)
            shown = QFontMetrics(cell_font).elidedText(
                str(index.data(role) or ""), Qt.TextElideMode.ElideRight, width
            )
            place = QRect(start, row.top(), width, row.height())
            painter.drawText(place, side | Qt.AlignmentFlag.AlignVCenter, shown)
        self._paint_pin(painter, self.pin_rect(row), index, chosen)

    @staticmethod
    def _name_font(font: QFont, index: Index) -> QFont:
        name = strong_font(font)
        name.setStrikeOut(not index.data(FOUND_ROLE))
        return name

    def _paint_picture(self, painter: QPainter, place: QRect, index: Index, icon: int) -> None:
        """The drawing's picture, whole, on its own background; without one,
        the sheet, ``icon`` pixels tall."""
        picture = index.data(PICTURE_ROLE)
        if not isinstance(picture, QPixmap) or picture.isNull():
            painter.fillRect(place, self._files.palette().color(QPalette.ColorRole.Base))
            sheet = QRect(0, 0, icon, icon)
            sheet.moveCenter(place.center())
            painter.setOpacity(0.6)
            self._files.sheet.paint(painter, sheet)
            painter.setOpacity(1.0)
            return
        painter.fillRect(place, self._files.picture_ground(picture))
        size = picture.size().scaled(place.size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(QPoint(0, 0), size)
        target.moveCenter(place.center())
        painter.drawPixmap(target, self._scaled(picture, size))

    def _scaled(self, picture: QPixmap, size: QSize) -> QPixmap:
        """``picture`` at ``size`` on this screen, reduced once, smoothly."""
        ratio = self._files.devicePixelRatioF()
        pixels = (size.toSizeF() * ratio).toSize()
        key = (picture.cacheKey(), pixels.width(), pixels.height())
        if key not in self._reduced:
            if len(self._reduced) > 64:  # other sizes, while the window is resized
                self._reduced.clear()
            self._reduced[key] = picture.scaled(
                pixels,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return self._reduced[key]

    def _paint_pin(self, painter: QPainter, place: QRect, index: Index, chosen: bool) -> None:
        palette = self._files.palette()
        pinned = bool(index.data(PINNED_ROLE))
        role = QPalette.ColorRole
        color = palette.color(
            QPalette.ColorGroup.Active,
            role.HighlightedText if chosen else role.Highlight if pinned else role.PlaceholderText,
        )
        key = (color.rgba(), pinned)
        if key not in self._pins:
            self._pins[key] = pin_pixmap(color, pinned)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(place.adjusted(3, 3, -3, -3), self._pins[key])


def file_size_text(size: int, locale: QLocale | None = None) -> str:
    """``412 KB``, ``1.6 MB``: traditional units, as Windows and AutoCAD
    show them (maintainer, 2026-12-21), in the locale's decimals."""
    locale = locale or QLocale()
    if size >= 1024 * 1024:
        return f"{locale.toString(size / (1024 * 1024), 'f', 1)} MB"
    return f"{locale.toString(max(1, round(size / 1024)))} KB"


def corner_color(picture: QPixmap) -> QColor:
    """The color around ``picture``: its corner's."""
    return picture.copy(0, 0, 1, 1).toImage().pixelColor(0, 0)


def picture_height(card: QRect) -> int:
    return round((card.width() - 2) * SHAPE[1] / SHAPE[0])


def pin_text(pinned: bool) -> str:
    return tr("Unpin from the list") if pinned else tr("Pin to the list")


class RecentDrawings(QListWidget):
    """The entries: one tab stop. A click or Enter opens; the arrows move,
    up and down by a row of cards; Home and End go to the ends; Delete
    removes; the Menu key or Shift+F10 opens the entry's menu, beside the
    entry (D7). The pins are for the mouse."""

    #: An entry was chosen, its pin clicked, or Delete pressed on it: its path.
    open_requested = Signal(object)
    pin_requested = Signal(object)
    remove_requested = Signal(object)
    #: An entry's menu: its path and where (global).
    menu_requested = Signal(object, QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.view: View = VIEWS[0]
        #: What a drawing without a picture shows.
        self.sheet = QIcon()
        self._entry = QSize(CARD_WIDTH + GAP, 180)
        self._per_row = 1
        self._on_pin = False
        self._grounds: dict[int, QColor] = {}
        self._delegate = EntryDelegate(self)
        self.setItemDelegate(self._delegate)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.clicked.connect(self._clicked)
        self.set_view(self.view)
        follow(self, RecentDrawings.fit)

    # The two views

    def set_view(self, view: View) -> None:
        self.view = view
        cards = view == "thumbnails"
        self.setViewMode(QListView.ViewMode.IconMode if cards else QListView.ViewMode.ListMode)
        # Changing the mode sets these again.
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setWrapping(cards)
        self.setSpacing(0)
        self.fit()

    def entry_size(self) -> QSize:
        return self._entry

    @property
    def per_row(self) -> int:
        """How many entries a row holds: the cards that fit, or one."""
        return self._per_row

    def fit(self) -> None:
        """The cards as wide as fills the rows, or the rows as wide as the
        list; the scroll bar only when they do not all fit."""
        area = self.maximumViewportSize()
        if self.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOn:
            area.setWidth(area.width() + self.verticalScrollBar().sizeHint().width())
        entry, per_row, height = self._measure(area.width())
        policy = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        if height > area.height():
            entry, per_row, height = self._measure(
                area.width() - self.verticalScrollBar().sizeHint().width()
            )
            policy = Qt.ScrollBarPolicy.ScrollBarAlwaysOn
        self._entry, self._per_row = entry, per_row
        self.setVerticalScrollBarPolicy(policy)
        self.setGridSize(entry if self.view == "thumbnails" else QSize())
        self.scheduleDelayedItemsLayout()

    def _measure(self, width: int) -> tuple[QSize, int, int]:
        """An entry's size, the entries a row, and the height of all."""
        if self.view == "list":
            row = line_height(self.fontMetrics(), ROW_HEIGHT)
            return QSize(max(1, width), row), 1, row * self.count()
        width -= 4  # Qt wraps a row that fills the width to its last pixels
        per_row = max(1, width // (CARD_WIDTH + GAP))
        each = max(1, width // per_row)
        name = QFontMetrics(strong_font(self.font())).height()
        small = QFontMetrics(small_font(self.font())).height()
        card = picture_height(QRect(0, 0, each - GAP, 1)) + 2 + 5 + name + 2 * small + 2 + 7
        rows = -(-self.count() // per_row)
        return QSize(each, card + GAP), per_row, rows * (card + GAP)

    def columns(self, width: int) -> list[tuple[int, int]]:
        """The list's columns in ``width``, each its start and width: the
        picture, the name, the date, the type, the size."""
        size_width, type_width, date_width = (
            grown(width, "start_page") for width in (SIZE, TYPE, DATE)
        )
        size = width - END - size_width
        kind = size - SPACE - type_width
        date = kind - SPACE - date_width
        name = INDENT + PICTURE.width() + SPACE
        return [
            (INDENT, PICTURE.width()),
            (name, max(0, date - SPACE - name)),
            (date, date_width),
            (kind, type_width),
            (size, size_width),
        ]

    def picture_ground(self, picture: QPixmap) -> QColor:
        """The color around ``picture``, its corner's."""
        key = picture.cacheKey()
        if key not in self._grounds:
            self._grounds[key] = corner_color(picture)
        return self._grounds[key]

    # The entries

    def paths(self) -> list[Path]:
        return [self.item(i).data(PATH_ROLE) for i in range(self.count())]

    def choose(self, row: int) -> None:
        if self.count():
            self.setCurrentRow(max(0, min(self.count() - 1, row)))

    def pin_place(self, row: int) -> QRect:
        """Where the pin of the entry at ``row`` is, in the viewport."""
        return self._delegate.pin_rect(self.visualItemRect(self.item(row)))

    # The mouse and the keyboard

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt API)
        super().resizeEvent(event)
        self.fit()

    def _pin_at(self, at: QPoint) -> QListWidgetItem | None:
        item = self.itemAt(at)
        if item is None or not self.pin_place(self.row(item)).contains(at):
            return None
        return item

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        item = self._pin_at(event.position().toPoint())
        self._on_pin = item is not None and event.button() == Qt.MouseButton.LeftButton
        if self._on_pin and item is not None:
            self.pin_requested.emit(item.data(PATH_ROLE))
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        # The first click opened it, or set its pin: the second does nothing.
        self._on_pin = True

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt API)
        if self._on_pin:
            self._on_pin = False
            return
        super().mouseReleaseEvent(event)

    def _clicked(self, index: QModelIndex) -> None:
        self.open_requested.emit(index.data(PATH_ROLE))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        item, row, key = self.currentItem(), self.currentRow(), event.key()
        if item is not None and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.open_requested.emit(item.data(PATH_ROLE))
            return
        if item is not None and key == Qt.Key.Key_Delete:
            self.remove_requested.emit(item.data(PATH_ROLE))
            return
        cards = self.view == "thumbnails"
        moves = {
            Qt.Key.Key_Up: row - self._per_row,
            Qt.Key.Key_Down: row + self._per_row,
            Qt.Key.Key_Left: row - 1 if cards else row,
            Qt.Key.Key_Right: row + 1 if cards else row,
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: self.count() - 1,
        }
        target = moves.get(Qt.Key(key))
        if target is not None:
            self.choose(target)
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt API)
        if event.reason() == QContextMenuEvent.Reason.Mouse:
            item = self.itemAt(event.pos())
            at = event.globalPos()
        else:
            # From the keyboard Qt gives the middle of the list, not the entry.
            item = self.currentItem()
            place = self.visualItemRect(item) if item is not None else QRect()
            at = self.viewport().mapToGlobal(place.topLeft() + QPoint(GAP + 12, ROW_HEIGHT))
        if item is not None:
            self.setCurrentItem(item)
            self.menu_requested.emit(item.data(PATH_ROLE), at)


class ListHeadings(QWidget):
    """The list view's headings, over :class:`RecentDrawings`' columns."""

    def __init__(self, files: RecentDrawings, titles: Callable[[], list[str]]) -> None:
        super().__init__()
        self._files = files
        self._titles = titles
        fix_height(self, 24)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        palette = self.palette()
        painter.fillRect(self.rect(), palette.color(QPalette.ColorRole.Window))
        painter.setPen(palette.color(QPalette.ColorRole.Mid))
        painter.drawLine(self.rect().bottomLeft(), self.rect().bottomRight())
        painter.setPen(palette.color(QPalette.ColorRole.WindowText))
        columns = self._files.columns(self._files.viewport().width())
        # The picture's heading is wider than the picture: from the edge.
        first = columns[0]
        columns[0] = (8, first[0] + first[1] - 8)
        for at, ((start, width), title) in enumerate(zip(columns, self._titles(), strict=True)):
            side = Qt.AlignmentFlag.AlignRight if at == 4 else Qt.AlignmentFlag.AlignLeft
            place = QRect(start, 0, width, self.height() - 1)
            painter.drawText(place, side | Qt.AlignmentFlag.AlignVCenter, title)
        painter.end()
