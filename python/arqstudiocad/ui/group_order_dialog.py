"""Group Order, of the Table Editor tab (ADR 0069 D5): its groups from left
to right, moved with the buttons or dragged, and the tab as the ribbon will
show it, with the form of Interface Settings' Ribbon Tabs page (ADR 0055).
Only whole groups move."""

from collections.abc import Mapping

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.i18n import tr
from arqstudiocad.ui.ribbon_preview import TabPreview, button_icon
from arqstudiocad.workspaces import Arrangement, RibbonTab, group_order


class GroupOrderDialog(QDialog):
    """The order of ``tab``'s groups."""

    def __init__(
        self,
        tab: RibbonTab,
        arrangement: Arrangement,
        actions: Mapping[str, QAction],
        parent: QWidget | None = None,
    ) -> None:
        """``arrangement``: the order there is now; empty for the tab's own.
        ``actions``: the ribbon's, for the icons."""
        super().__init__(parent)
        self.setObjectName("group_order_dialog")
        self.setWindowTitle(tr("Order of the Groups"))
        self._tab = tab
        # The fields have no icon to show.
        self._shown = {
            group.name: tuple(
                name for name in group.commands if not button_icon(name, group, actions).isNull()
            )
            for group in tab.groups
        }

        self.group_list = QListWidget()
        self.group_list.setObjectName("group_order_list")
        self.group_list.setAccessibleName(tr("Groups"))
        self.group_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.group_list.currentRowChanged.connect(self._changed)
        self.group_list.model().rowsMoved.connect(lambda *_: self._changed())
        self.up_button = QPushButton(tr("Move &Up"))
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button = QPushButton(tr("Move &Down"))
        self.down_button.clicked.connect(lambda: self._move(1))
        self.default_button = QPushButton(tr("&Default Order"))
        self.default_button.clicked.connect(lambda: self._fill(()))
        side = QVBoxLayout()
        for button in (self.up_button, self.down_button, self.default_button):
            # Enter gives the order, wherever the focus is.
            button.setAutoDefault(False)
            side.addWidget(button)
        side.addStretch(1)
        row = QHBoxLayout()
        row.addWidget(self.group_list, 1)
        row.addLayout(side)
        box = QGroupBox(tr("Groups of the {tab} tab").format(tab=tab.title()))
        inside = QVBoxLayout(box)
        inside.addWidget(QLabel(tr("The groups, from left to right:")))
        inside.addLayout(row)

        self.preview = TabPreview(actions)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.preview)
        note = QLabel(
            tr("The names of the list can be dragged too. Whole groups move here, not buttons.")
        )
        note.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(box)
        layout.addWidget(QLabel(tr("The tab, as the ribbon will show it:")))
        layout.addWidget(scroll, 1)
        layout.addWidget(note)
        layout.addWidget(buttons)
        self._fill(arrangement)
        # The whole tab in sight, where the screen lets it be.
        inner = self.preview.sizeHint()
        scroll.setMinimumHeight(inner.height() + 2 * scroll.frameWidth())
        margins = layout.contentsMargins()
        wide = inner.width() + 2 * scroll.frameWidth() + margins.left() + margins.right()
        self.resize(min(wide, self.screen().availableSize().width() - 80), self.sizeHint().height())
        self.group_list.setFocus()

    def order(self) -> tuple[str, ...]:
        """The groups' names in the order shown."""
        items = [self.group_list.item(row) for row in range(self.group_list.count())]
        return tuple(str(item.data(Qt.ItemDataRole.UserRole)) for item in items if item is not None)

    def _fill(self, arrangement: Arrangement) -> None:
        titles = {group.name: group.title() for group in self._tab.groups}
        self.group_list.clear()
        for name in group_order(self._tab, arrangement):
            item = QListWidgetItem(titles[name])
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.group_list.addItem(item)
        rows = sum(self.group_list.sizeHintForRow(row) for row in range(self.group_list.count()))
        self.group_list.setFixedHeight(rows + 2 * self.group_list.frameWidth() + 4)
        self.group_list.setCurrentRow(0)
        self._changed()

    def _move(self, step: int) -> None:
        row = self.group_list.currentRow()
        if row < 0 or not 0 <= row + step < self.group_list.count():
            return
        item = self.group_list.takeItem(row)
        self.group_list.insertItem(row + step, item)
        self.group_list.setCurrentRow(row + step)

    def _changed(self) -> None:
        row, count = self.group_list.currentRow(), self.group_list.count()
        self.up_button.setEnabled(row > 0)
        self.down_button.setEnabled(0 <= row < count - 1)
        order = self.order()
        self.default_button.setEnabled(order != group_order(self._tab, ()))
        chosen = self.group_list.currentItem()
        self.preview.show_tab(
            self._tab,
            [(name, self._shown[name]) for name in order],
            group=None if chosen is None else str(chosen.data(Qt.ItemDataRole.UserRole)),
        )


def ask_group_order(
    tab: RibbonTab,
    arrangement: Arrangement,
    actions: Mapping[str, QAction],
    parent: QWidget | None = None,
) -> tuple[str, ...] | None:
    """Shows the dialog, modal; the groups' names in the order given with
    OK, None on Cancel."""
    dialog = GroupOrderDialog(tab, arrangement, actions, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.order()
