"""The colors of a plot style table, a row each (ADR 0074 D3): the color, what
it is plotted in, how wide, and how many objects of the sheet have it."""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import (
    QAbstractListModel,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from arqstudiocad.core import CadColor, CadPlotStyles
from arqstudiocad.i18n import tr
from arqstudiocad.ui.number_format import format_number

type _Index = QModelIndex | QPersistentModelIndex

#: The side of a color, how tall a row is, and the gaps, in pixels.
SWATCH, ROW, GAP = 14, 25, 7
WHITE = (255, 255, 255)


def width_text(width: int) -> str:
    """A width in hundredths of a millimeter, as it is said."""
    return tr("{size} mm", size=format_number(width / 100))


class ColorRows(QAbstractListModel):
    """The colors shown, and what the table says of them."""

    def __init__(self, table: CadPlotStyles, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.table = table
        self.colors: Sequence[int] = ()
        self.counts: Mapping[int, int] = {}

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008, N802 (Qt API)
        return 0 if parent.isValid() else len(self.colors)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        color = self.colors[index.row()]
        return " · ".join([tr("Color {number}", number=color), self.wide(color), self.has(color)])

    def wide(self, color: int) -> str:
        width = self.table.style(color).width
        return tr("the object's") if width is None else width_text(width)

    def has(self, color: int) -> str:
        """How many objects have it."""
        count = self.counts.get(color, 0)
        return tr("{count} obj.", count=count) if count else ""

    def put(self, colors: Sequence[int], counts: Mapping[int, int]) -> None:
        self.beginResetModel()
        self.colors, self.counts = colors, counts
        self.endResetModel()

    def follow(self, table: CadPlotStyles) -> None:
        """The table is now another."""
        self.table = table
        if self.colors:
            self.dataChanged.emit(self.index(0), self.index(len(self.colors) - 1))


class _Row(QStyledItemDelegate):
    """Paints a row: color → what it is plotted in, its width, its count."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        rows = index.model()
        assert isinstance(rows, ColorRows)
        color = rows.colors[index.row()]
        style = rows.table.style(color)
        area: QRect = option.rect
        palette: QPalette = option.palette
        state: QStyle.StateFlag = option.state
        chosen = bool(state & QStyle.StateFlag.State_Selected)
        painter.save()
        if chosen:
            painter.fillRect(area, palette.highlight())
        role = QPalette.ColorRole.HighlightedText if chosen else QPalette.ColorRole.Text
        painter.setPen(palette.color(role))
        metrics = painter.fontMetrics()
        middle = Qt.AlignmentFlag.AlignVCenter
        x = area.left() + GAP
        for text, rgb in (
            (tr("Color {number}", number=color), CadColor.from_index(color).display_rgb(WHITE)),
            ("", style.ink),
        ):
            box = QRect(x, area.center().y() - SWATCH // 2, SWATCH, SWATCH)
            painter.fillRect(box, QColor(*rgb))
            # An edge that is seen on any color.
            painter.save()
            painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawRect(box.adjusted(0, 0, -1, -1))
            painter.restore()
            x += SWATCH + GAP
            if text:
                wide = metrics.horizontalAdvance(tr("Color {number}", number=255)) + GAP
                painter.drawText(QRect(x, area.top(), wide, area.height()), middle, text)
                x += wide
                arrow = metrics.horizontalAdvance("→")
                painter.drawText(QRect(x, area.top(), arrow, area.height()), middle, "→")
                x += arrow + GAP
        rest = QRect(x, area.top(), area.right() - GAP - x, area.height())
        painter.drawText(rest, middle, rows.wide(color))
        painter.drawText(rest, middle | Qt.AlignmentFlag.AlignRight, rows.has(color))
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, _index: _Index) -> QSize:  # noqa: N802 (Qt API)
        metrics = option.fontMetrics
        return QSize(120, max(ROW, metrics.height() + 6))


class ColorList(QListView):
    """The rows: several are chosen with Shift, Ctrl or Ctrl+A."""

    #: Others are chosen, by the user.
    chosen = Signal()

    def __init__(self, table: CadPlotStyles, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("plot_table_colors")
        self.setAccessibleName(tr("Colors of the table"))
        self.rows = ColorRows(table, self)
        self.setModel(self.rows)
        self.setItemDelegate(_Row(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setUniformItemSizes(True)
        self._putting = False
        self.selectionModel().selectionChanged.connect(self._changed)

    @property
    def colors(self) -> tuple[int, ...]:
        """Those chosen, in their order."""
        rows = sorted(index.row() for index in self.selectionModel().selectedIndexes())
        return tuple(self.rows.colors[row] for row in rows)

    def choose(self, colors: Sequence[int]) -> None:
        """Chooses those of ``colors`` that are shown, in silence."""
        wanted = set(colors)
        found = [row for row, color in enumerate(self.rows.colors) if color in wanted]
        chosen = QItemSelection()
        for row in found:
            index = self.rows.index(row)
            chosen.select(index, index)
        self._putting = True
        flags = QItemSelectionModel.SelectionFlag
        model = self.selectionModel()
        model.select(chosen, flags.ClearAndSelect)
        if found:
            model.setCurrentIndex(self.rows.index(found[0]), flags.NoUpdate)
            self.scrollTo(self.rows.index(found[0]))
        self._putting = False

    def _changed(self) -> None:
        if not self._putting:
            self.chosen.emit()


__all__ = ["ColorList", "ColorRows", "width_text"]
