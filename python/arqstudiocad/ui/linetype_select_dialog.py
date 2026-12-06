"""AutoCAD's Select Linetype dialog (maintainer, 2026-12-01): the drawing's
loaded linetypes, each with its appearance and description, one chosen;
Load... opens Load or Reload Linetypes, and what it loads comes back
selected."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.linetype_load_dialog import LoadLinetypesDialog, Report
from arqstudiocad.ui.linetype_preview import linetype_preview

#: The Appearance column's preview, as linetype_preview draws it.
PREVIEW = QSize(64, 16)

NAME, APPEARANCE, DESCRIPTION = range(3)


def loaded_in_order(document: CadDocument) -> list[str]:
    """The drawing's loaded linetypes as AutoCAD lists them: Continuous
    first, then the others by name."""
    names = document.get_linetypes()
    rest = [name for name in names if name.casefold() != "continuous"]
    return [*(name for name in names if name.casefold() == "continuous"), *rest]


def fill_linetypes(tree: QTreeWidget, document: CadDocument, names: list[str]) -> None:
    """Lists ``names`` in ``tree`` with their appearance and description."""
    details = {
        name.casefold(): (description, pattern, items)
        for name, description, pattern, items in document.get_linetype_definition_details()
    }
    tree.clear()
    for name in names:
        description, pattern, items = details.get(name.casefold(), ("", [], []))
        row = QTreeWidgetItem([name, "", description])
        row.setIcon(APPEARANCE, linetype_preview(tuple(pattern), tuple(items)))
        row.setData(NAME, Qt.ItemDataRole.UserRole, name)
        tree.addTopLevelItem(row)
    tree.resizeColumnToContents(NAME)


def linetype_tree(parent: QWidget) -> QTreeWidget:
    """A list of linetypes in AutoCAD's three columns."""
    tree = QTreeWidget(parent)
    tree.setColumnCount(3)
    tree.setHeaderLabels([tr("Linetype"), tr("Appearance"), tr("Description")])
    tree.setRootIsDecorated(False)
    tree.setIconSize(PREVIEW)
    tree.setColumnWidth(APPEARANCE, PREVIEW.width() + 16)
    return tree


class SelectLinetypeDialog(QDialog):
    """Chooses one of ``document``'s loaded linetypes, ``current`` first
    selected; Load... reports what it loads to ``report``."""

    def __init__(
        self,
        document: CadDocument,
        current: str,
        report: Report,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._document = document
        self._report = report
        self._selected_linetype: str | None = None
        self.setWindowTitle(tr("Select Linetype"))
        self.setMinimumSize(480, 320)
        self._loaded = linetype_tree(self)
        self._load = QPushButton(tr("Load..."), self)
        self._buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self._buttons.addButton(self._load, QDialogButtonBox.ButtonRole.ActionRole)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("Loaded linetypes"), self))
        layout.addWidget(self._loaded, 1)
        layout.addWidget(self._buttons)
        self._load.clicked.connect(self._load_linetypes)
        self._buttons.accepted.connect(self._accept_selection)
        self._buttons.rejected.connect(self.reject)
        self._loaded.itemDoubleClicked.connect(lambda *_args: self._accept_selection())
        self._loaded.currentItemChanged.connect(lambda *_args: self._update_ok())
        self._refresh(current)

    @property
    def selected_linetype(self) -> str | None:
        return self._selected_linetype

    def _refresh(self, selected: str | None = None) -> None:
        fill_linetypes(self._loaded, self._document, loaded_in_order(self._document))
        wanted = (selected or "Continuous").casefold()
        for index in range(self._loaded.topLevelItemCount()):
            item = self._loaded.topLevelItem(index)
            if item is not None and item.text(NAME).casefold() == wanted:
                self._loaded.setCurrentItem(item)
        self._update_ok()

    def _update_ok(self) -> None:
        ok = self._buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(self._current_name() is not None)

    def _current_name(self) -> str | None:
        item = self._loaded.currentItem()
        return None if item is None else str(item.data(NAME, Qt.ItemDataRole.UserRole))

    def _load_linetypes(self) -> None:
        dialog = LoadLinetypesDialog(self._document, self._report, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            loaded = dialog.loaded_names
            self._refresh(loaded[0] if loaded else self._current_name())

    def _accept_selection(self) -> None:
        self._selected_linetype = self._current_name()
        if self._selected_linetype is not None:
            self.accept()


def choose_linetype(
    document: CadDocument, current: str, report: Report, parent: QWidget | None = None
) -> str | None:
    """The linetype chosen in Select Linetype, or None if cancelled."""
    dialog = SelectLinetypeDialog(document, current, report, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.selected_linetype
