"""AutoCAD's Linetype Manager (LINETYPE, maintainer, 2026-12-01): the
drawing's linetypes, all or those in use, with Load..., Delete and the
details, where the global scale factor (LTSCALE) is set. What AutoCAD's
dialog does not have, kept from before (Create, Edit, Rename, Export,
Reload from a LIN file), is under More and the list's right-click menu."""

import math
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadChangeSet, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.linetype_files import lin_text, read_lin, resolve_shape_numbers
from arqstudiocad.ui.linetype_load_dialog import LoadLinetypesDialog, Report
from arqstudiocad.ui.linetype_select_dialog import (
    NAME,
    fill_linetypes,
    linetype_tree,
    loaded_in_order,
)
from arqstudiocad.ui.number_format import format_number, parse_number


def current_text(name: str) -> str:
    """A current linetype as shown: ByLayer and ByBlock in the user's
    language, a loaded one by its name."""
    return {"bylayer": tr("ByLayer"), "byblock": tr("ByBlock")}.get(name.casefold(), name)


#: Listed first, as AutoCAD lists them, and never deleted or edited.
STANDARD = ("ByLayer", "ByBlock", "Continuous")

ALL, USED = range(2)


class LinetypeManagerDialog(QDialog):
    """Manages ``document``'s linetypes; each change goes to ``report`` at
    once, as one undo step."""

    def __init__(self, document: CadDocument, report: Report, parent: QWidget | None = None):
        super().__init__(parent)
        self._document = document
        self._report = report
        self.setWindowTitle(tr("Linetype Manager"))
        self.setMinimumSize(560, 420)

        self._filter = Dropdown("linetypes.filter", self)
        self._filter.addItem(tr("Show all linetypes"), ALL)
        self._filter.addItem(tr("Show all used linetypes"), USED)
        self._invert = QCheckBox(tr("Invert filter"), self)
        self._load = QPushButton(tr("Load..."), self)
        self._delete = QPushButton(tr("Delete"), self)
        self._make_current = QPushButton(tr("Current"), self)
        self._details_button = QPushButton(tr("Show details"), self)
        self._more = QToolButton(self)
        self._more.setText(tr("More"))
        self._more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._more.setMenu(self._more_menu())

        filters = QGroupBox(tr("Linetype filters"), self)
        filter_row = QHBoxLayout(filters)
        filter_row.addWidget(self._filter, 1)
        filter_row.addWidget(self._invert)
        top = QHBoxLayout()
        top.addWidget(filters, 1)
        actions = QVBoxLayout()
        actions.addWidget(self._load)
        actions.addWidget(self._delete)
        actions.addWidget(self._make_current)
        actions.addWidget(self._details_button)
        actions.addWidget(self._more)
        top.addLayout(actions)

        self._list = linetype_tree(self)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._context_menu)

        self._details = QGroupBox(tr("Details"), self)
        self._name = QLineEdit(self._details)
        self._name.setReadOnly(True)
        self._description = QLineEdit(self._details)
        self._description.setReadOnly(True)
        self._global_scale = QLineEdit(self._details)
        self._object_scale = QLineEdit(self._details)
        form = QFormLayout(self._details)
        form.addRow(tr("Name:"), self._name)
        form.addRow(tr("Description:"), self._description)
        form.addRow(tr("Global scale factor:"), self._global_scale)
        form.addRow(tr("Current object scale:"), self._object_scale)
        self._details.hide()

        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        close.rejected.connect(self.accept)

        layout = QVBoxLayout(self)
        self._current = QLabel(self)
        layout.addLayout(top)
        layout.addWidget(self._current)
        layout.addWidget(self._list, 1)
        layout.addWidget(self._details)
        layout.addWidget(close)

        self._filter.currentIndexChanged.connect(lambda *_args: self.refresh())
        self._invert.toggled.connect(lambda *_args: self.refresh())
        self._load.clicked.connect(self._load_linetypes)
        self._delete.clicked.connect(self.delete_selected)
        self._make_current.clicked.connect(self.make_current)
        self._details_button.clicked.connect(lambda: self.show_details(self._details.isHidden()))
        self._list.itemSelectionChanged.connect(self._selection_changed)
        self._list.currentItemChanged.connect(lambda *_args: self._selection_changed())
        self._global_scale.editingFinished.connect(self._set_global_scale)
        self._object_scale.editingFinished.connect(self._set_object_scale)
        self.refresh()

    # The list.

    def refresh(self, selected: str | None = None) -> None:
        """Lists the linetypes the filter shows, ``selected`` chosen."""
        names = [*STANDARD[:2], *loaded_in_order(self._document)]
        if self._filter.currentData() == USED:
            used = {name.casefold() for name in self._document.used_linetypes()}
            names = [n for n in names if (n.casefold() in used) != self._invert.isChecked()]
        elif self._invert.isChecked():
            names = []
        fill_linetypes(self._list, self._document, names)
        if selected is not None:
            for index in range(self._list.topLevelItemCount()):
                item = self._list.topLevelItem(index)
                if item is not None and item.text(NAME).casefold() == selected.casefold():
                    self._list.setCurrentItem(item)
        self._global_scale.setText(format_number(self._document.global_linetype_scale))
        self._object_scale.setText(format_number(self._document.current_linetype_scale))
        current = self._document.current_linetype
        self._current.setText(tr("Current Linetype: {name}", name=current_text(current)))
        self._selection_changed()

    def names(self) -> list[str]:
        """The linetypes listed, in order."""
        return [
            item.text(NAME)
            for index in range(self._list.topLevelItemCount())
            if (item := self._list.topLevelItem(index)) is not None
        ]

    def select(self, names: list[str]) -> None:
        """Selects the listed linetypes named ``names`` (any case)."""
        wanted = {name.casefold() for name in names}
        for index in range(self._list.topLevelItemCount()):
            item = self._list.topLevelItem(index)
            if item is not None:
                item.setSelected(item.text(NAME).casefold() in wanted)

    def _selected(self) -> list[str]:
        return [item.text(NAME) for item in self._list.selectedItems()]

    def _custom(self, names: list[str]) -> list[str]:
        standard = {name.casefold() for name in STANDARD}
        return [name for name in names if name.casefold() not in standard]

    def _selection_changed(self) -> None:
        self._delete.setEnabled(bool(self._custom(self._selected())))
        self._make_current.setEnabled(len(self._selected()) == 1)
        current = self._list.currentItem()
        self._name.setText("" if current is None else current.text(NAME))
        self._description.setText("" if current is None else current.text(2))

    def show_details(self, shown: bool) -> None:
        """Shows or hides the details, as AutoCAD's button does."""
        self._details.setVisible(shown)
        self._details_button.setText(tr("Hide details") if shown else tr("Show details"))

    # AutoCAD's actions.

    def _apply(self, change: CadChangeSet) -> None:
        self._report(change)

    def _warn(self, error: Exception) -> None:
        QMessageBox.warning(self, tr("Linetype Manager"), str(error))

    def _load_linetypes(self) -> None:
        dialog = LoadLinetypesDialog(self._document, self._report, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            loaded = dialog.loaded_names
            self.refresh(loaded[0] if loaded else None)
            self.select(loaded)

    def delete_selected(self) -> None:
        """Deletes the selected linetypes no layer or entity uses, after
        asking, in one undo step; one in use is left, and said."""
        names = self._custom(self._selected())
        if not names:
            return
        if not self.confirm(tr("Delete the selected linetypes? {names}", names=", ".join(names))):
            return
        used = {name.casefold() for name in self._document.used_linetypes()}
        # The current one too: what is drawn next takes it.
        used.add(self._document.current_linetype.casefold())
        kept = [name for name in names if name.casefold() in used]
        free = [name for name in names if name.casefold() not in used]
        if free:
            self._document.begin_group("LINETYPE")
            try:
                for name in free:
                    self._apply(self._document.delete_linetype(name))
            except CadError as error:
                self._warn(error)
            finally:
                self._document.end_group()
        if kept:
            QMessageBox.information(
                self,
                tr("Linetype Manager"),
                tr(
                    "These linetypes are in use and were not deleted: {names}",
                    names=", ".join(kept),
                ),
            )
        self.refresh()

    def confirm(self, question: str) -> bool:
        """Asks ``question``; replaced in tests."""
        answer = QMessageBox.question(self, tr("Linetype Manager"), question)
        return answer == QMessageBox.StandardButton.Yes

    def make_current(self) -> None:
        """Makes the selected linetype current (CELTYPE): what is drawn
        next takes it, as AutoCAD's Current button does."""
        selected = self._selected()
        if len(selected) != 1:
            return
        try:
            self._apply(self._document.set_current_linetype(selected[0]))
        except CadError as error:
            self._warn(error)
        self.refresh(selected[0])

    def _set_global_scale(self) -> None:
        self._set_scale(
            self._global_scale,
            self._document.global_linetype_scale,
            self._document.set_global_linetype_scale,
        )

    def _set_object_scale(self) -> None:
        self._set_scale(
            self._object_scale,
            self._document.current_linetype_scale,
            self._document.set_current_linetype_scale,
        )

    def _set_scale(
        self, field: QLineEdit, was: float, set_scale: Callable[[float], CadChangeSet]
    ) -> None:
        """Applies the scale typed in ``field``: a number above zero, else
        refused and ``was`` written back."""
        scale = parse_number(field.text())
        if scale is None or not (math.isfinite(scale) and scale > 0):
            QMessageBox.warning(
                self,
                tr("Linetype Manager"),
                tr("The linetype scale must be a number greater than 0."),
            )
            field.setText(format_number(was))
            return
        if scale != was:
            self._apply(set_scale(scale))

    # What AutoCAD's dialog does not have, kept under More.

    def _more_menu(self) -> QMenu:
        menu = QMenu(self)
        menu.addAction(tr("Create..."), lambda: self._edit_definition())
        menu.addAction(tr("Edit..."), self._edit_selected)
        menu.addAction(tr("Rename..."), self._rename_selected)
        menu.addAction(tr("Reload from LIN..."), self._reload_selected)
        menu.addSeparator()
        menu.addAction(tr("Export..."), self._export_definitions)
        return menu

    def _context_menu(self, at: QPoint) -> None:
        menu = self._more_menu()
        menu.addSeparator()
        delete = menu.addAction(tr("Delete"), self.delete_selected)
        delete.setEnabled(self._delete.isEnabled())
        menu.exec(self._list.viewport().mapToGlobal(at))

    def _one_custom(self) -> str | None:
        names = self._custom(self._selected())
        return names[0] if len(names) == 1 else None

    def _edit_selected(self) -> None:
        name = self._one_custom()
        if name is None:
            return
        definition = next(
            (entry for entry in self._document.get_linetype_definitions() if entry[0] == name), None
        )
        if definition is None:
            QMessageBox.information(
                self,
                tr("Linetype Manager"),
                tr("This linetype uses text or shapes and cannot be edited here."),
            )
            return
        self._edit_definition(definition)

    def _edit_definition(self, definition: tuple[str, str, list[float]] | None = None) -> None:
        name, description, pattern = definition or ("", "", [])
        name, accepted = QInputDialog.getText(self, tr("Linetype Manager"), tr("Name"), text=name)
        if not accepted:
            return
        description, accepted = QInputDialog.getText(
            self, tr("Linetype Manager"), tr("Description"), text=description
        )
        if not accepted:
            return
        pattern_text, accepted = QInputDialog.getText(
            self,
            tr("Linetype Manager"),
            tr("Pattern values (positive dash, negative gap, zero dot)"),
            text=",".join(map(str, pattern)),
        )
        if not accepted:
            return
        try:
            values = [float(value.strip()) for value in pattern_text.split(",")]
            self._apply(self._document.set_linetype(name, description, values))
        except (CadError, ValueError) as error:
            self._warn(error)
            return
        self.refresh(name)

    def _rename_selected(self) -> None:
        old_name = self._one_custom()
        if old_name is None:
            return
        new_name, accepted = QInputDialog.getText(
            self, tr("Linetype Manager"), tr("New name"), text=old_name
        )
        if not accepted:
            return
        try:
            self._apply(self._document.rename_linetype(old_name, new_name))
        except (CadError, ValueError) as error:
            self._warn(error)
            return
        self.refresh(new_name)

    def _export_definitions(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Export linetypes"), "", tr("Linetype definitions (*.lin)")
        )
        if not path:
            return
        standard = {name.casefold() for name in STANDARD}
        definitions = [
            item
            for item in self._document.get_linetype_definition_details()
            if item[0].casefold() not in standard
        ]
        if not definitions:
            QMessageBox.information(
                self, tr("Linetype Manager"), tr("There are no custom linetypes to export.")
            )
            return
        try:
            Path(path).write_text(lin_text(definitions), encoding="utf-8")
        except OSError as error:
            self._warn(error)

    def _reload_selected(self) -> None:
        name = self._one_custom()
        if name is None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Reload linetype"), "", tr("Linetype definitions (*.lin)")
        )
        if not path:
            return
        try:
            definition = next(
                (item for item in read_lin(Path(path)) if item[0].casefold() == name.casefold()),
                None,
            )
            if definition is None:
                raise ValueError(tr("The selected linetype is not in this file."))
            self._apply(self._document.set_linetype_full(resolve_shape_numbers(definition)))
        except (CadError, OSError, ValueError) as error:
            self._warn(error)
            return
        self.refresh(name)
