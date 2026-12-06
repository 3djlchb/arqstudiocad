"""AutoCAD's Load or Reload Linetypes dialog (maintainer, 2026-12-01): a LIN
file, its linetypes picked from a list, loaded on OK; one already in the
drawing asked to be reloaded, one by one or all at once."""

from collections.abc import Callable
from enum import Enum, auto
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.ui.linetype_files import (
    LinetypeDefinition,
    bundled_catalog,
    in_inches,
    read_lin,
    resolve_shape_numbers,
    unresolved_shapes,
)
from arqstudiocad.ui.shx_shapes import register_shx_search_path

#: Where what an operation changed goes: the session, which redraws.
Report = Callable[[CadChangeSet], object]


class Reload(Enum):
    """The answer about a linetype already in the drawing."""

    RELOAD = auto()
    RELOAD_ALL = auto()
    SKIP = auto()
    SKIP_ALL = auto()


def ask_reload(parent: QWidget, name: str) -> Reload:
    """Asks whether linetype ``name``, already loaded, is loaded again."""
    box = QMessageBox(parent)
    box.setWindowTitle(tr("Reload Linetype"))
    box.setIcon(QMessageBox.Icon.Question)
    box.setText(tr("Linetype {name} is already loaded. Reload it?", name=name))
    buttons = [
        (box.addButton(tr("Reload"), QMessageBox.ButtonRole.YesRole), Reload.RELOAD),
        (box.addButton(tr("Reload All"), QMessageBox.ButtonRole.YesRole), Reload.RELOAD_ALL),
        (box.addButton(tr("Skip"), QMessageBox.ButtonRole.NoRole), Reload.SKIP),
        (box.addButton(tr("Skip All"), QMessageBox.ButtonRole.NoRole), Reload.SKIP_ALL),
    ]
    box.exec()
    clicked = box.clickedButton()
    # Closing the box skips the rest, as Cancel would.
    return next((answer for button, answer in buttons if button is clicked), Reload.SKIP_ALL)


class LoadLinetypesDialog(QDialog):
    """Loads the linetypes picked from a LIN file into ``document``; what
    changed goes to ``report``. ``loaded_names`` lists what was loaded or
    reloaded, for the caller to select."""

    def __init__(self, document: CadDocument, report: Report, parent: QWidget | None = None):
        super().__init__(parent)
        self._document = document
        self._report = report
        self._definitions: list[LinetypeDefinition] = []
        self._path: Path | None = None
        self.loaded_names: list[str] = []
        #: Asks about a linetype already loaded; replaced in tests.
        self.ask_reload: Callable[[QWidget, str], Reload] = ask_reload
        self.setWindowTitle(tr("Load or Reload Linetypes"))
        self.setMinimumSize(480, 380)

        self._choose = QPushButton(tr("File..."), self)
        self._file = QLineEdit(self)
        self._file.setReadOnly(True)
        file_row = QHBoxLayout()
        file_row.addWidget(self._choose)
        file_row.addWidget(self._file, 1)
        self._units = QLabel(self)
        self._units.setWordWrap(True)
        self._units.hide()

        self._available = QTreeWidget(self)
        self._available.setColumnCount(2)
        self._available.setHeaderLabels([tr("Linetype"), tr("Description")])
        self._available.setRootIsDecorated(False)
        self._available.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._available.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._available.customContextMenuRequested.connect(self._menu)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self.load_selected)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(file_row)
        layout.addWidget(self._units)
        layout.addWidget(QLabel(tr("Available Linetypes"), self))
        layout.addWidget(self._available, 1)
        layout.addWidget(buttons)
        self._choose.clicked.connect(self._choose_file)
        self.load_file(bundled_catalog())

    @property
    def in_inches(self) -> bool:
        """Whether the bundled catalog loads in inches here: into a plainly
        imperial drawing, as AutoCAD loads acad.lin rather than acadiso.lin
        (maintainer, 2026-11-29)."""
        return (
            self._path is not None
            and self._path.resolve() == bundled_catalog().resolve()
            and self._document.is_imperial
        )

    def load_file(self, path: Path) -> bool:
        """Lists the linetypes of LIN file ``path``, none selected; False,
        with a message, when it cannot be read."""
        try:
            definitions = read_lin(path)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, tr("Load or Reload Linetypes"), str(error))
            return False
        register_shx_search_path(path.parent)
        self._path = path
        self._definitions = definitions
        self._file.setText(path.name)
        self._file.setToolTip(str(path))
        self._units.setText(tr("Loaded in inches, for this imperial drawing."))
        self._units.setVisible(self.in_inches)
        self._available.clear()
        for name, description, _pattern, _items in definitions:
            item = QTreeWidgetItem([name, description])
            item.setData(0, Qt.ItemDataRole.UserRole, name)
            self._available.addTopLevelItem(item)
        self._available.resizeColumnToContents(0)
        return True

    def select(self, names: list[str]) -> None:
        """Selects the listed linetypes named ``names`` (any case)."""
        wanted = {name.casefold() for name in names}
        for index in range(self._available.topLevelItemCount()):
            item = self._available.topLevelItem(index)
            if item is not None:
                item.setSelected(item.text(0).casefold() in wanted)

    def _menu(self, at: QPoint) -> None:
        menu = QMenu(self)
        menu.addAction(tr("Select All"), self._available.selectAll)
        menu.addAction(tr("Clear All"), self._available.clearSelection)
        menu.exec(self._available.viewport().mapToGlobal(at))

    def _choose_file(self) -> None:
        start = str(self._path or bundled_catalog())
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("Select Linetype File"),
            start,
            tr("Linetype definitions (*.lin);;All files (*)"),
        )
        if path:
            self.load_file(Path(path))

    def load_selected(self) -> None:
        """Loads the selected linetypes, asking about each already loaded,
        in one undo step; closes when done."""
        chosen = {item.text(0) for item in self._available.selectedItems()}
        definitions = [item for item in self._definitions if item[0] in chosen]
        if self.in_inches:
            definitions = [in_inches(item) for item in definitions]
        loaded = {name.casefold() for name in self._document.get_linetypes()}
        new = [item for item in definitions if item[0].casefold() not in loaded]
        again: list[LinetypeDefinition] = []
        answer: Reload | None = None
        for item in definitions:
            if item[0].casefold() not in loaded:
                continue
            if answer not in (Reload.RELOAD_ALL, Reload.SKIP_ALL):
                answer = self.ask_reload(self, item[0])
            if answer in (Reload.RELOAD, Reload.RELOAD_ALL):
                again.append(item)
        if not new and not again:
            self.accept()
            return
        self._document.begin_group("LINETYPE")
        try:
            if new:
                prepared = [resolve_shape_numbers(item) for item in new]
                self._report(self._document.load_linetypes_full(prepared))
            for item in again:
                self._report(self._document.set_linetype_full(resolve_shape_numbers(item)))
        except (CadError, ValueError) as error:
            QMessageBox.warning(self, tr("Load or Reload Linetypes"), str(error))
            return
        finally:
            self._document.end_group()
        self.loaded_names = [item[0] for item in [*new, *again]]
        missing = unresolved_shapes([*new, *again])
        if missing:
            QMessageBox.information(
                self,
                tr("Load or Reload Linetypes"),
                tr(
                    "The linetype was loaded, but these SHX shapes could not be resolved: {files}",
                    files=", ".join(missing),
                ),
            )
        self.accept()
