"""The sheets that are plotted, with a tick each (ADR 0074 D1): unfolded
at the right of the view in the Plot window."""

from collections.abc import Callable, Collection

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.plotting import name_of, sheets_of
from arqstudiocad.ui.dialog_look import Check, Ticks, accent

#: How wide it is, in pixels.
WIDTH = 210


class SheetList(QWidget):
    """The layouts of ``document``, and its model, those of ``ticked`` to be
    plotted and the one of ``seen`` seen; ``said`` tells how each is plotted, and whether
    something of it is missing."""

    #: Another sheet is to be seen: its layout.
    seen_changed = Signal(int)
    #: Others are to be plotted, or in other files.
    changed = Signal()

    def __init__(
        self,
        document: CadDocument,
        ticked: Collection[int],
        seen: int,
        apart: bool,
        said: Callable[[int], tuple[str, bool]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedWidth(WIDTH)
        self._said = said
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(0)
        line = QWidget(self)
        line.setFixedWidth(1)
        line.setAutoFillBackground(True)
        line.setBackgroundRole(QPalette.ColorRole.Mid)
        across.addWidget(line)
        rows = QVBoxLayout()
        across.addLayout(rows, 1)
        rows.setContentsMargins(10, 8, 10, 8)
        rows.setSpacing(8)
        rows.addWidget(QLabel(tr("Sheets to plot"), self))
        self.all = Check(tr("All the sheets"), self)
        self.all.clicked.connect(self._tick_all)
        rows.addWidget(self.all)
        self.list = QListWidget(self)
        self.list.setItemDelegate(Ticks(self.list))
        # Its square is seen on the row that is chosen too.
        self.list.setStyleSheet(
            "QListWidget::item:selected { background: palette(mid); color: palette(text); }"
        )
        self.list.setAccessibleName(tr("Sheets to plot"))
        for each in sheets_of(document):
            item = QListWidgetItem(self.list)
            item.setData(Qt.ItemDataRole.UserRole, each.id)
            item.setData(Qt.ItemDataRole.UserRole + 1, name_of(each))
            item.setData(Qt.ItemDataRole.UserRole + 2, each.is_model)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = each.id in ticked
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            if each.id == seen:
                self.list.setCurrentItem(item)
        rows.addWidget(self.list, 1)
        #: One PDF with a page for each, or one for each.
        self.together = QRadioButton(tr("In one PDF"), self)
        self.apart = QRadioButton(tr("One PDF for each"), self)
        ways = QButtonGroup(self)
        for button, on in ((self.together, not apart), (self.apart, apart)):
            ways.addButton(button)
            button.setChecked(on)
            button.clicked.connect(lambda _on: self.changed.emit())
            rows.addWidget(button)
        self.refresh()
        self.list.itemChanged.connect(self._ticked)
        self.list.currentItemChanged.connect(self._chosen)

    def _items(self) -> list[QListWidgetItem]:
        return [self.list.item(row) for row in range(self.list.count())]

    def _sheets(self) -> list[QListWidgetItem]:
        """The rows of the layouts, without the model's."""
        return [item for item in self._items() if not item.data(Qt.ItemDataRole.UserRole + 2)]

    def _say_all(self) -> None:
        on, sheets = Qt.CheckState.Checked, self._sheets()
        self.all.setChecked(bool(sheets) and all(item.checkState() == on for item in sheets))

    @property
    def ticked(self) -> tuple[int, ...]:
        """The layouts to plot, in their order."""
        on = Qt.CheckState.Checked
        return tuple(
            int(item.data(Qt.ItemDataRole.UserRole))
            for item in self._items()
            if item.checkState() == on
        )

    def refresh(self) -> None:
        """Says again how each is plotted."""
        self.list.blockSignals(True)
        for item in self._items():
            text, wrong = self._said(int(item.data(Qt.ItemDataRole.UserRole)))
            item.setText(f"{item.data(Qt.ItemDataRole.UserRole + 1)}\n{text}")
            item.setToolTip(text)
            brush = accent(self.palette()) if wrong else self.palette().text()
            item.setForeground(brush)
        self.list.blockSignals(False)
        self._say_all()

    def _tick_all(self, on: bool) -> None:
        self.list.blockSignals(True)
        for item in self._sheets():
            item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.list.blockSignals(False)
        self.changed.emit()

    def _ticked(self, _item: QListWidgetItem) -> None:
        self._say_all()
        self.changed.emit()

    def _chosen(self, now: QListWidgetItem | None, _before: QListWidgetItem | None) -> None:
        if now is not None:
            self.seen_changed.emit(int(now.data(Qt.ItemDataRole.UserRole)))


__all__ = ["SheetList"]
