"""The ribbon's tab order (RIBBONTABS, the Manage tab's Configuration; maintainer,
2026-12-07): the discipline's tabs in a list, moved up and down with the
buttons or by dragging, or put back in the default order. OK gives the order;
Cancel leaves the ribbon as it was. Contextual tabs (Block Editor) are not
listed: they show only in their context, after the others."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.workspaces import Discipline, RibbonTab, ordered_tabs


def default_order(discipline: Discipline) -> tuple[str, ...]:
    """The tabs' names in the discipline's own order, contextual ones left out."""
    return tuple(tab.name for tab in discipline.ribbon if tab.context is None)


class RibbonTabOrderDialog(QDialog):
    """The tabs of ``discipline`` listed in ``order``."""

    def __init__(
        self, discipline: Discipline, order: Sequence[str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ribbon_tab_order_dialog")
        self.setWindowTitle(tr("Ribbon Tab Order"))
        self._discipline = discipline

        self.tab_list = QListWidget()
        self.tab_list.setObjectName("ribbon_tab_list")
        self.tab_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tab_list.currentRowChanged.connect(self._update_buttons)

        self.up_button = QPushButton(tr("Move &Up"))
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button = QPushButton(tr("Move &Down"))
        self.down_button.clicked.connect(lambda: self._move(1))
        self.default_button = QPushButton(tr("&Default Order"))
        self.default_button.clicked.connect(
            lambda: self._fill(ordered_tabs(discipline, default_order(discipline)))
        )
        side = QVBoxLayout()
        side.addWidget(self.up_button)
        side.addWidget(self.down_button)
        side.addStretch(1)
        side.addWidget(self.default_button)
        self._fill(ordered_tabs(discipline, order))

        row = QHBoxLayout()
        row.addWidget(self.tab_list, 1)
        row.addLayout(side)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("The ribbon's tabs, from left to right:")))
        layout.addLayout(row)
        layout.addWidget(buttons)

    def names(self) -> tuple[str, ...]:
        """The tabs' names in the order shown."""
        found = []
        for row in range(self.tab_list.count()):
            item = self.tab_list.item(row)
            if item is not None:
                found.append(str(item.data(Qt.ItemDataRole.UserRole)))
        return tuple(found)

    def _fill(self, tabs: Sequence[RibbonTab]) -> None:
        self.tab_list.clear()
        for tab in tabs:
            if tab.context is not None:
                continue
            item = QListWidgetItem(tab.title())
            item.setData(Qt.ItemDataRole.UserRole, tab.name)
            self.tab_list.addItem(item)
        self.tab_list.setCurrentRow(0)
        self._update_buttons()

    def _move(self, step: int) -> None:
        row = self.tab_list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.tab_list.count():
            return
        item = self.tab_list.takeItem(row)
        self.tab_list.insertItem(target, item)
        self.tab_list.setCurrentRow(target)

    def _update_buttons(self) -> None:
        row = self.tab_list.currentRow()
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < self.tab_list.count() - 1)


def ask_ribbon_tab_order(
    parent: QWidget | None, discipline: Discipline, order: Sequence[str]
) -> tuple[str, ...] | None:
    """Shows the dialog, modal; the order chosen with OK, None on Cancel."""
    dialog = RibbonTabOrderDialog(discipline, order, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.names()
