"""The choice of the block of a table's row (ADR 0069 D9, delivery 4c), or of
one of its cells (D10): a search in any of the blocks' data, four filters, and the blocks' pictures.
It opens among the blocks like the one there is. A click puts the block in
the table at once, with the window still open: Cancel puts back what there
was."""

from collections.abc import Callable, Collection

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QKeyEvent, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.block_table_setup import (
    FILTERS,
    BlockFacts,
    BlockSearch,
    block_facts,
    category_key,
    field_label,
)
from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.blocks_panel import PreviewCache
from arqstudiocad.ui.dialog_look import Choice, accent, dialog_sheet

#: The window's width, and its blocks': how many in a row, how high the
#: list and a block are, the side of a picture, the gap between two.
WIDTH, ACROSS, LIST, CARD, PICTURE, GAP = 560, 4, 328, 104, 48, 8
#: A block's type, in heights of the text.
SMALL = 0.85
#: Puts a block in the table; what stops it, or nothing.
type Pick = Callable[[str], str]


class _Card(QStyledItemDelegate):
    """A block: its picture, its code or name, and its type."""

    def __init__(self, dialog: "ChooseBlockDialog") -> None:
        super().__init__(dialog)
        self._dialog = dialog

    def sizeHint(  # noqa: N802 (Qt API)
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return self._dialog.list.gridSize()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        dialog = self._dialog
        block: BlockFacts = index.data(Qt.ItemDataRole.UserRole)
        palette = dialog.palette()
        rect: QRect = option.rect.adjusted(0, 0, -GAP, -GAP)
        state: QStyle.StateFlag = option.state
        chosen = block.name == dialog.now
        painter.save()
        painter.fillRect(rect, palette.midlight() if chosen else palette.base())
        focused = bool(state & QStyle.StateFlag.State_HasFocus)
        edge = palette.color(QPalette.ColorRole.Highlight if focused else QPalette.ColorRole.Mid)
        painter.setPen(QPen(accent(palette) if chosen else edge, 1))
        painter.drawRect(rect.adjusted(0, 0, -1, -1))
        if block.name in dialog.taken:
            painter.setOpacity(0.5)
        icon = dialog.previews.icon(
            dialog.document, block.name, PICTURE, palette, dialog.devicePixelRatioF()
        )
        icon.paint(
            painter, QRect(rect.center().x() - PICTURE // 2, rect.top() + 4, PICTURE, PICTURE)
        )
        inner = rect.adjusted(5, PICTURE + 6, -5, -3)
        font = painter.font()
        middle = Qt.AlignmentFlag.AlignHCenter
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.Text))
        metrics = painter.fontMetrics()
        elide = Qt.TextElideMode.ElideRight
        painter.drawText(
            inner,
            middle | Qt.AlignmentFlag.AlignTop,
            metrics.elidedText(block.label, elide, inner.width()),
        )
        font.setBold(False)
        font.setPointSizeF(font.pointSizeF() * SMALL)
        painter.setFont(font)
        painter.setPen(palette.color(QPalette.ColorRole.PlaceholderText))
        # Two lines of it; its tip has it whole.
        small = painter.fontMetrics()
        inner.setTop(inner.top() + metrics.height())
        inner.setHeight(2 * small.lineSpacing())
        painter.setClipRect(rect)
        painter.drawText(
            inner,
            middle | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            small.elidedText(block.type, elide, round(1.8 * inner.width())),
        )
        painter.restore()


class _Blocks(QListWidget):
    """The blocks found, some in each row."""

    def __init__(self, dialog: "ChooseBlockDialog") -> None:
        super().__init__(dialog)
        self._dialog = dialog

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            item = self.currentItem()
            name = item.data(Qt.ItemDataRole.UserRole).name if item is not None else None
            if name is not None and name != self._dialog.now:
                self._dialog.choose(name)
            elif event.key() != Qt.Key.Key_Space:
                self._dialog.accept()
            return
        super().keyPressEvent(event)


class ChooseBlockDialog(QDialog):
    """One of ``document``'s blocks, for the row of ``was`` or a new one, or
    for the ``cell`` that draws ``was``; those ``taken`` have a row already."""

    def __init__(
        self,
        document: CadDocument,
        was: str | None,
        taken: Collection[str],
        pick: Pick,
        parent: QWidget | None = None,
        cell: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("choose_block_dialog")
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self.document = document
        self.previews = PreviewCache()
        self.blocks = block_facts(document)
        self._by_name = {block.name: block for block in self.blocks}
        self.taken = frozenset(taken) - {was}
        #: The block the row has now.
        self.now = was
        self._pick = pick
        self.search = BlockSearch()
        own = self._by_name.get(was) if was is not None else None
        #: Whether the filters are those it opened with: typing drops them.
        self._opening = own is not None
        if own is not None:
            self.search = self.search.filtered("category", category_key(own.category)).filtered(
                "subcategory", category_key(own.subcategory)
            )
        title = tr("The new row's block")
        if cell:
            title = tr("The cell's block")
        elif own is not None:
            title = tr("Another block for the row of {name}", name=own.label)
        self.setWindowTitle(title)

        self.field = QLineEdit(self)
        self.field.setPlaceholderText(tr("Search by code, name, type, model, material…"))
        self.field.setAccessibleName(tr("Search for a block"))
        completer = QCompleter([block.kind() for block in self.blocks], self)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self.field.setCompleter(completer)
        self.field.textChanged.connect(self._typed)
        self.clear = QPushButton(tr("Clear filters"), self)
        self.clear.setAutoDefault(False)
        self.clear.clicked.connect(self._clear)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.field, 1)
        top.addWidget(self.clear)

        self.filters: dict[str, Choice] = {}
        filters = QHBoxLayout()
        filters.setSpacing(8)
        for name in FILTERS:
            choice = Choice(f"choose_block.{name}", self)
            choice.setAccessibleName(tr("Filter by: {name}", name=field_label(name)))
            choice.setMinimumWidth(0)
            choice.setMinimumContentsLength(1)
            choice.setSizeAdjustPolicy(
                Choice.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            choice.activated.connect(lambda _index, own=name: self._filter(own))
            label = QLabel(field_label(name), self)
            label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            label.setBuddy(choice)
            column = QVBoxLayout()
            column.setSpacing(2)
            column.addWidget(label)
            column.addWidget(choice)
            filters.addLayout(column, 1)
            self.filters[name] = choice

        self.list = _Blocks(self)
        self.list.setAccessibleName(tr("Blocks"))
        self.list.setViewMode(QListView.ViewMode.IconMode)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.list.setUniformItemSizes(True)
        self.list.setFixedHeight(LIST)
        self.list.setItemDelegate(_Card(self))
        self.list.setMouseTracking(True)
        self.list.itemClicked.connect(lambda item: self.choose(_block(item).name))
        self.list.itemDoubleClicked.connect(self._keep)

        self.note = QLabel(self)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(2 * self.fontMetrics().lineSpacing())
        self.none = QLabel(
            tr("No block matches. Change the search or press Clear filters."), self.list
        )
        self.none.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.none.setWordWrap(True)
        self.none.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.count = QLabel(self)
        self.count.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        foot = QHBoxLayout()
        foot.addWidget(self.count, 1)
        foot.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addLayout(filters)
        layout.addWidget(self.list)
        layout.addWidget(self.note)
        layout.addLayout(foot)
        self.setFixedWidth(WIDTH)
        bar = self.list.verticalScrollBar().sizeHint().width()
        room = WIDTH - 20 - 2 * self.list.frameWidth() - bar
        self.list.setGridSize(QSize(room // ACROSS, CARD + GAP))
        self.none.setGeometry(20, 0, room - 40, LIST)
        self._show()
        self.field.setFocus()

    # What is left of the blocks.

    def _typed(self, text: str) -> None:
        if self._opening:
            self.search = BlockSearch()
            self._opening = False
        self.search = BlockSearch(text, self.search.filters)
        self._show()

    def _filter(self, name: str) -> None:
        self._opening = False
        self.search = self.search.filtered(name, self.filters[name].currentData())
        self._show()

    def _clear(self) -> None:
        self._opening = False
        self.search = BlockSearch()
        self.field.clear()
        self._show()
        self.field.setFocus()

    def found(self) -> list[BlockFacts]:
        """The blocks shown."""
        return [block for block in self.blocks if self.search.finds(block)]

    def _show(self) -> None:
        """The filters and the blocks, as the search leaves them."""
        for name, choice in self.filters.items():
            every, none = _filter_names(name)
            choice.clear()
            choice.addItem(every, None)
            for value, text in self.search.choices(self.blocks, name):
                choice.addItem(text or none, value)
            own = self.search.filters[FILTERS.index(name)]
            choice.setCurrentIndex(0 if own is None else choice.findData(own))
        found = self.found()
        self.list.clear()
        for block in found:
            item = QListWidgetItem(block.kind())
            item.setData(Qt.ItemDataRole.UserRole, block)
            item.setToolTip(self.tip(block))
            self.list.addItem(item)
            if block.name == self.now:
                self.list.setCurrentItem(item)
                self.list.scrollToItem(item)
        self.none.setVisible(not found)
        self.count.setText(
            tr("{count} of {total} blocks", count=len(found), total=len(self.blocks))
        )
        self._say()

    def tip(self, block: BlockFacts) -> str:
        """What a block says under the mouse."""
        name = f"{block.name} ({block.type})" if block.type else block.name
        if not block.quantity:
            says = tr("{name}: not in the drawing yet", name=name)
        else:
            says = tr("{name}: {count} in the drawing", name=name, count=block.quantity)
        return says + ("; " + tr("it has its row already") if block.name in self.taken else "")

    def _say(self, problem: str = "") -> None:
        """``problem``, or the data of the block there is."""
        block = self._by_name.get(self.now) if self.now is not None else None
        says = problem or tr("Click a block: the table shows it at once.")
        if block is not None and not problem:
            quantity = tr("{count} in the drawing", count=block.quantity)
            parts = (block.kind(), block.model, block.material, block.supplier, block.cost)
            says = " · ".join(part for part in (*parts, quantity) if part)
        palette = QPalette(self.palette())
        if problem:
            palette.setColor(QPalette.ColorRole.WindowText, accent(palette))
        self.note.setPalette(palette)
        self.note.setForegroundRole(
            QPalette.ColorRole.WindowText if problem else QPalette.ColorRole.PlaceholderText
        )
        self.note.setText(says)

    # The choice.

    def choose(self, name: str) -> None:
        """Puts block ``name`` in the table, unless it cannot be."""
        if name == self.now:
            return
        problem = self._pick(name)
        if not problem:
            self.now = name
            self.list.viewport().update()
        self._say(problem)

    def _keep(self, item: QListWidgetItem) -> None:
        if _block(item).name == self.now:
            self.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        """Enter in the search takes the first block found, and once it is
        in the table, ends."""
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if enter and self.focusWidget() is self.field:
            found = self.found()
            first = found[0].name if found else None
            wanted = first if self.search.typed.strip() or self.now is None else self.now
            if wanted is not None and wanted != self.now:
                self.choose(wanted)
            elif self.now is not None:
                self.accept()
            return
        super().keyPressEvent(event)


def _block(item: QListWidgetItem) -> BlockFacts:
    block: BlockFacts = item.data(Qt.ItemDataRole.UserRole)
    return block


def _filter_names(name: str) -> tuple[str, str]:
    """What a filter calls all the blocks, and those without its datum."""
    return {
        "category": (tr("All categories"), tr("No category")),
        "subcategory": (tr("All subcategories"), tr("No subcategory")),
        "material": (tr("All materials"), tr("No material")),
        "supplier": (tr("All suppliers"), tr("No supplier")),
    }[name]


def choose_block(
    document: CadDocument,
    was: str | None,
    taken: Collection[str],
    pick: Pick,
    parent: QWidget | None = None,
    cell: bool = False,
) -> bool:
    """Shows the window; whether what was picked stays."""
    dialog = ChooseBlockDialog(document, was, taken, pick, parent, cell)
    return dialog.exec() == QDialog.DialogCode.Accepted


__all__ = ["ChooseBlockDialog", "Pick", "choose_block"]
