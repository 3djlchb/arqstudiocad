"""The windows of what another drawing has to bring here: its page setups
(ADR 0074 D11), or its layouts as templates (D12)."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.page_setups import find_setup, summary
from arqstudiocad.ui.dialog_look import Check, Ticks, dialog_sheet


class ImportDialog(QDialog):
    """``entries``, the name of each and what is said of it, to choose among;
    all of them are ticked."""

    def __init__(
        self,
        title: str,
        heading: str,
        entries: Sequence[tuple[str, Sequence[str]]],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_import")
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        rows = QVBoxLayout(self)
        rows.addWidget(QLabel(heading, self))
        self.all = Check(tr("All"), self)
        self.all.setChecked(True)
        self.all.clicked.connect(self._tick_all)
        rows.addWidget(self.all)
        self.list = QListWidget(self)
        self.list.setItemDelegate(Ticks(self.list))
        self.list.setAccessibleName(heading)
        for name, lines in entries:
            item = QListWidgetItem("\n".join(lines), self.list)
            item.setData(Qt.ItemDataRole.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
        self.list.itemChanged.connect(self._refresh)
        rows.addWidget(self.list, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.bring = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.bring.setText(tr("Import"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        rows.addWidget(buttons)
        self.resize(480, 360)

    def _tick_all(self, on: bool) -> None:
        state = Qt.CheckState.Checked if on else Qt.CheckState.Unchecked
        for row in range(self.list.count()):
            self.list.item(row).setCheckState(state)

    def _refresh(self) -> None:
        ticked = len(self.chosen)
        self.all.setChecked(ticked == self.list.count())
        self.bring.setEnabled(ticked > 0)

    @property
    def chosen(self) -> list[str]:
        """The names of those ticked."""
        items = (self.list.item(row) for row in range(self.list.count()))
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() == Qt.CheckState.Checked
        ]


class PageImportDialog(ImportDialog):
    """Those ``setups`` of the drawing called ``name``, to bring to
    ``document``."""

    def __init__(
        self,
        document: CadDocument,
        name: str,
        setups: Sequence[CadLayout],
        parent: QWidget | None = None,
    ) -> None:
        rows = []
        for setup in setups:
            lines = [setup.name, summary(setup)]
            if find_setup(document, setup.name) is not None:
                free = document.free_setup_name(setup.name)
                lines.append(tr("There is one already: it comes in as {name}", name=free))
            rows.append((setup.name, lines))
        heading = tr("Page setups of {name}", name=name)
        super().__init__(tr("Import Page Setups"), heading, rows, parent)
