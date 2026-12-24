"""Interface Settings > Custom Lists (ADR 0060 D6): the user's own lists of
values, which the block data's fields take theirs from: those of the drawing
and those of the user's library, for every drawing.

On the left, the lists; in the middle, the values of the one chosen; on the
right, how it behaves, the list it depends on and the fields that use it. It
edits a draft (``list_drafts.ListsDraft``): OK writes it all, the drawing's in
one undo step."""

from collections.abc import Callable, Sequence
from pathlib import Path

from PySide6.QtCore import QAbstractItemModel, QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedLayout,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadDocument, CadValueList
from arqstudiocad.i18n import tr
from arqstudiocad.list_drafts import DraftList, ListsDraft
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.predefined_lists_page import SettingChoices, hint_line
from arqstudiocad.value_list_files import SUFFIXES, read_values, write_values
from arqstudiocad.value_lists import FIELDS, MAX_TEXT, field_name, folded

TEXT, CODE, DESCRIPTION, PARENT, USES = range(5)
#: The value a cell of the PARENT column belongs to; empty for any.
BELONGS = Qt.ItemDataRole.UserRole
#: What to do with a file's values when their list is already there.
MERGE, REPLACE, ANOTHER = "merge", "replace", "another"
#: Where a list is kept.
DRAWING, LIBRARY = "drawing", "library"
#: How many values outside a list its notice names.
NAMED = 5


class _LimitedText(QStyledItemDelegate):
    """Types a cell's text, no longer than the core takes."""

    def createEditor(  # noqa: N802 (Qt API)
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QWidget:
        editor = QLineEdit(parent)
        editor.setMaxLength(MAX_TEXT)
        editor.setFrame(False)
        return editor


class _ParentChoice(QStyledItemDelegate):
    """Chooses the value one belongs to, of the list its own depends on."""

    def __init__(self, table: "ValuesTable") -> None:
        super().__init__(table)
        self._table = table

    def createEditor(  # noqa: N802 (Qt API)
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QWidget:
        editor = Dropdown("custom_lists.belongs", parent)
        editor.addItem(tr("(any)"), "")
        for each in self._table.parents:
            editor.addItem(each, each)
        editor.setCurrentIndex(max(editor.findData(index.data(BELONGS)), 0))
        editor.activated.connect(lambda _row: self._done(editor))
        return editor

    def _done(self, editor: QWidget) -> None:
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QStyledItemDelegate.EndEditHint.NoHint)

    def setEditorData(  # noqa: N802 (Qt API)
        self, editor: QWidget, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        """It was given its value as it was made."""

    def setModelData(  # noqa: N802 (Qt API)
        self,
        editor: QWidget,
        model: QAbstractItemModel,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        assert isinstance(editor, Dropdown)
        model.setData(index, editor.currentData(), BELONGS)


class ValuesTable(QTableWidget):
    """A list's values, a row each; one dragged takes another place."""

    #: The row dragged and where it goes.
    dragged = Signal(int, int)

    def __init__(self) -> None:
        super().__init__(0, 5)
        #: The values of the list this one depends on.
        self.parents: list[str] = []
        self.setObjectName("list_values")
        self.setHorizontalHeaderLabels(
            [tr("Value"), tr("Code"), tr("Description"), tr("Belongs to"), tr("Uses")]
        )
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setItemDelegate(_LimitedText(self))
        self.setItemDelegateForColumn(PARENT, _ParentChoice(self))
        self.setAlternatingRowColors(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDragDropOverwriteMode(False)
        self.verticalHeader().hide()
        header = self.horizontalHeader()
        header.setSectionResizeMode(TEXT, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(DESCRIPTION, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(USES, QHeaderView.ResizeMode.ResizeToContents)

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt API)
        """The page moves the value; Qt would move cells."""
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        place = event.position().toPoint()
        self.drop_at(self.indexAt(place).row(), place.y())

    def drop_at(self, over: int, y: int) -> None:
        """The row chosen dropped at height ``y``, over row ``over`` (-1
        under the last): before it on its upper half, else after it."""
        row = self.currentRow()
        if row < 0:
            return
        to = self.rowCount()
        if over >= 0:
            middle = self.rowViewportPosition(over) + self.rowHeight(over) / 2
            to = over if y < middle else over + 1
        if to > row:  # its own row leaves a place
            to -= 1
        if to != row:
            self.dragged.emit(row, to)


class ReplaceValueDialog(QDialog):
    """Asks which value takes the place of one that leaves its list, which
    ``uses`` blocks have and ``dependents`` values belong to."""

    def __init__(
        self,
        value: str,
        uses: int,
        others: Sequence[str],
        may_empty: bool,
        parent: QWidget | None = None,
        dependents: int = 0,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("replace_value_dialog")
        self.setWindowTitle(tr("Remove value"))
        about = QLabel(
            tr(
                "Blocks that have {value}: {count}. Choose the value they get.",
                value=value,
                count=uses,
            )
        )
        about.setWordWrap(True)
        self.below = QLabel(
            tr(
                "Values that belong to it: {count}. They pass to the one you choose; with "
                "(none), they are removed too.",
                count=dependents,
            )
        )
        self.below.setWordWrap(True)
        self.values = Dropdown("custom_lists.replacement")
        if may_empty:
            self.values.addItem(tr("(none)"), "")
        for each in others:
            self.values.addItem(each, each)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(about)
        if dependents:
            layout.addWidget(self.below)
        layout.addWidget(self.values)
        layout.addWidget(buttons)
        self.resize(380, layout.heightForWidth(380))

    def replacement(self) -> str:
        return str(self.values.currentData())


class CustomListsPage(QWidget):
    """The Custom Lists page, over ``document`` and the lists of the user's
    ``library``; ``field`` is the block data's whose list is shown first."""

    #: The link to how the dropdowns open.
    predefined_asked = Signal()

    def __init__(
        self,
        document: CadDocument | None,
        field: str = "",
        library: Sequence[CadValueList] = (),
    ) -> None:
        super().__init__()
        self.setObjectName("custom_lists_page")
        open_now = document is not None and document.is_open
        self.draft = ListsDraft(document if open_now else None, library)
        self._filling = False
        self._chosen: DraftList | None = None
        layout = QVBoxLayout(self)
        layout.addWidget(
            hint_line(
                tr(
                    "Your own lists of values: the block data's fields that use one are chosen "
                    "from it. All changes are made with OK; one Undo takes back the drawing's, "
                    "not your library's."
                )
            )
        )
        panes = QHBoxLayout()
        panes.setSpacing(14)
        panes.addWidget(self._left())
        panes.addWidget(self._middle(), 1)
        panes.addWidget(self._right())
        layout.addLayout(panes, 1)
        every = [*self.draft.drafts, *self.draft.shelf]
        self.choose(self.draft.user_of(field) or next(iter(every), None))

    # What it holds

    def value_lists(self) -> tuple[list[CadValueList], list[tuple[str, str, str]]] | None:
        """The lists and the values the blocks change, as
        ``CadDocument.set_value_lists`` takes them; None when nothing
        changed."""
        if not self.draft.changed:
            return None
        return self.draft.lists(), self.draft.changes()

    def library(self) -> list[CadValueList] | None:
        """The library's lists; None when nothing changed there."""
        return self.draft.library_lists() if self.draft.library_changed else None

    @property
    def chosen(self) -> DraftList | None:
        return self._chosen

    def choose(self, draft: DraftList | None, row: int = 0) -> None:
        """Shows list ``draft``, the value of ``row`` chosen."""
        self._chosen = draft
        self._show(row)

    # Its parts

    def _left(self) -> QWidget:
        self.lists = QTreeWidget()
        self.lists.setObjectName("custom_lists")
        self.lists.setHeaderLabels([tr("List"), tr("Values")])
        self.lists.setRootIsDecorated(False)
        self.lists.setIndentation(12)
        header = self.lists.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.places: dict[str, QTreeWidgetItem] = {}
        for place, name in ((DRAWING, tr("In this drawing")), (LIBRARY, tr("In my library"))):
            item = QTreeWidgetItem(self.lists, [name])
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
            item.setExpanded(True)
            self.places[place] = item
        self.lists.setItemsExpandable(False)
        self.lists.itemSelectionChanged.connect(self._list_chosen)
        self.new_button = _button(tr("New"), self.new_list)
        self.duplicate_button = _button(tr("Duplicate"), self.duplicate_list)
        self.delete_button = _button(tr("Delete"), self.delete_list)
        self.import_button = _button(tr("Import…"), self.import_list)
        self.export_button = _button(tr("Export…"), self.export_list)
        pane = _pane(self.lists, (self.new_button, self.duplicate_button, self.delete_button), 250)
        files = QHBoxLayout()
        files.setSpacing(4)
        for button in (self.import_button, self.export_button):
            button.setToolTip(tr("CSV or Excel, a row for each value."))
            files.addWidget(button)
        files.addStretch(1)
        column = pane.layout()
        assert isinstance(column, QVBoxLayout)
        column.addLayout(files)
        return pane

    def _middle(self) -> QWidget:
        self.name = QLineEdit()
        self.name.setObjectName("list_name")
        self.name.setMaxLength(MAX_TEXT)
        self.name.setAccessibleName(tr("Name of the list"))
        self.name.editingFinished.connect(self._named)
        title = QHBoxLayout()
        title.addWidget(QLabel(tr("List:")))
        title.addWidget(self.name, 1)

        self.values = ValuesTable()
        self.values.itemChanged.connect(self._value_typed)
        self.values.itemSelectionChanged.connect(self._update_buttons)
        self.values.dragged.connect(self._move_to)
        self.add_button = _button(tr("+ Value"), self.add_value)
        self.remove_button = _button(tr("Remove"), self.remove_value)
        self.up_button = _button(tr("Up"), lambda: self._move(-1))
        self.down_button = _button(tr("Down"), lambda: self._move(1))
        self.problem = QLabel()
        self.problem.setObjectName("list_problem")
        self.problem.setWordWrap(True)

        self.add_outside_button = _button(tr("Add them to the list"), self.add_outside)
        self.outside, self.outside_note = _notice("outside_values", self.add_outside_button)
        self.take_button = _button(tr("Update from my library"), self.take_library)
        self.give_button = _button(tr("Save to my library"), self.give_library)
        self.differs, self.differs_note = _notice(
            "library_differs", self.take_button, self.give_button
        )
        self.differs_note.setText(tr("It is not as in your library."))
        self.note = QLabel()
        self.note.setObjectName("list_note")
        self.note.setWordWrap(True)

        below = QVBoxLayout()
        buttons = (self.add_button, self.remove_button, self.up_button, self.down_button)
        below.addWidget(_pane(self.values, buttons))
        below.setContentsMargins(0, 0, 0, 0)
        listed = QWidget()
        column = QVBoxLayout(listed)
        column.setContentsMargins(0, 0, 0, 0)
        column.addLayout(title)
        column.addLayout(below, 1)
        column.addWidget(self.problem)
        column.addWidget(self.outside)
        column.addWidget(self.differs)
        column.addWidget(
            hint_line(
                tr(
                    "Double-click to edit, drag to order. A value given another name changes in "
                    "every block that has it."
                )
            )
        )
        nothing = hint_line(
            tr("There are no lists yet. New makes one; then choose the fields that use it.")
        )
        nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle = QWidget()
        self._stack = QStackedLayout(middle)
        self._stack.addWidget(listed)
        self._stack.addWidget(nothing)
        pane = QWidget()
        whole = QVBoxLayout(pane)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.addWidget(middle, 1)
        whole.addWidget(self.note)
        return pane

    def _right(self) -> QWidget:
        self.kept = SettingChoices(
            tr("Where it is kept"),
            tr("A field copies the library's to its drawing."),
            [(tr("This drawing"), DRAWING), (tr("My library"), LIBRARY)],
            lambda place: self.keep_in(str(place)),
        )
        self.parent_list = Dropdown("custom_lists.parent")
        self.parent_list.setAccessibleName(tr("Depends on"))
        self.parent_list.activated.connect(self._parent_chosen)
        self.choices = {
            "others": SettingChoices(
                tr("Values"),
                tr("What a field that uses it may have."),
                [(tr("Only the list's"), False), (tr("Others too"), True)],
                self._setter("others"),
            ),
            "alphabetical": SettingChoices(
                tr("Order in the dropdown"),
                tr("As you put them, or from A to Z."),
                [(tr("As the list"), False), (tr("Alphabetical"), True)],
                self._setter("alphabetical"),
            ),
            "required": SettingChoices(
                tr("Empty"),
                tr("Whether a field may be left without a value."),
                [(tr("Allowed"), False), (tr("Required"), True)],
                self._setter("required"),
            ),
        }
        self.settings = QFrame()
        column = QVBoxLayout(self.settings)
        column.setSpacing(8)
        column.addWidget(self.kept)
        depends = QVBoxLayout()
        depends.setSpacing(4)
        depends.addWidget(QLabel(tr("Depends on")))
        depends.addWidget(self.parent_list)
        depends.addWidget(hint_line(tr("Each value then belongs to one of its.")))
        column.addLayout(depends)
        for choices in self.choices.values():
            column.addWidget(choices)
        column.addWidget(QLabel(tr("Used in the block data")))
        boxes = QVBoxLayout()
        boxes.setSpacing(4)
        column.addLayout(boxes)
        self.fields: dict[str, QCheckBox] = {}
        for name in FIELDS:
            box = QCheckBox(field_name(name))
            box.setObjectName(f"list_field_{name}")
            box.toggled.connect(lambda on, name=name: self._assign(name, on))
            self.fields[name] = box
            boxes.addWidget(box)
        column.addWidget(
            hint_line(
                tr("A field uses one list. An empty list takes the values the blocks have there.")
            )
        )
        column.addStretch(1)
        self.link = QLabel(f'<a href="lists">{tr("How the lists open…")}</a>')
        self.link.linkActivated.connect(lambda _to: self.predefined_asked.emit())
        column.addWidget(self.link)
        # On a low screen it scrolls: the window is no taller for it.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(296)
        scroll.setWidget(self.settings)
        return scroll

    def _setter(self, name: str) -> Callable[[object], None]:
        def change(value: object) -> None:
            if self._chosen is not None:
                setattr(self._chosen, name, bool(value))
                self._show(self.values.currentRow())

        return change

    # Changes

    def new_list(self) -> None:
        """A list where the one chosen is; in the library without a drawing."""
        self.choose(self.draft.add(self._in_library()))
        self.name.setFocus()
        self.name.selectAll()

    def _in_library(self) -> bool:
        return not self.draft.has_drawing or (
            self._chosen is not None and self.draft.in_library(self._chosen)
        )

    def duplicate_list(self) -> None:
        if self._chosen is not None:
            self.choose(self.draft.duplicate(self._chosen))

    def delete_list(self) -> None:
        """Takes the list away: until OK, Cancel brings it back."""
        if self._chosen is None:
            return
        place = self.draft.beside(self._chosen)
        at = next(i for i, each in enumerate(place) if each is self._chosen)
        self.draft.delete(self._chosen)
        left = place or [*self.draft.drafts, *self.draft.shelf]
        self.choose(left[min(at, len(left) - 1)] if left else None)

    def keep_in(self, place: str) -> None:
        """The list chosen, in the drawing or in the library: a copy there,
        shown; one of the drawing that nothing uses leaves it."""
        chosen, draft = self._chosen, self.draft
        if chosen is None or draft.in_library(chosen) == (place == LIBRARY):
            self._show(self.values.currentRow())
            return
        if place == LIBRARY:
            kept = draft.copy_to_library(chosen)
            if not chosen.fields and not draft.below(chosen):
                draft.delete(chosen)
        else:
            kept = draft.copy_to_drawing(chosen)
        self.choose(kept)

    def take_library(self) -> None:
        if self._chosen is not None:
            self.draft.take_library(self._chosen)
            self._show()

    def give_library(self) -> None:
        if self._chosen is not None:
            self.draft.give_library(self._chosen)
            self._show(self.values.currentRow())

    def _parent_chosen(self, row: int) -> None:
        if self._chosen is not None:
            parent = self.parent_list.itemData(row)
            every = self.draft.may_depend_on(self._chosen)
            self.draft.depend(self._chosen, None if parent is None else every[parent])
            self._show(self.values.currentRow())

    # Files

    def ask_import_path(self) -> Path | None:
        """The file to import, asked; None when cancelled."""
        chosen, _filter = QFileDialog.getOpenFileName(
            self, tr("Import list"), "", tr("Lists of values (*.xlsx *.csv);;All files (*)")
        )
        return Path(chosen) if chosen else None

    def ask_export_path(self, name: str) -> Path | None:
        """Where to export to, asked; None when cancelled."""
        excel, comma = tr("Excel workbooks (*.xlsx)"), tr("CSV files (*.csv)")
        chosen, kind = QFileDialog.getSaveFileName(
            self, tr("Export list"), f"{name}.xlsx", f"{excel};;{comma}"
        )
        if not chosen:
            return None
        if Path(chosen).suffix.lower() not in SUFFIXES:
            # A name typed without its type takes the chosen filter's.
            chosen += ".csv" if kind == comma else ".xlsx"
        return Path(chosen)

    def ask_how(self, name: str) -> str | None:
        """What to do with a file's values when there is a list ``name``:
        MERGE, REPLACE or ANOTHER; None when cancelled (maintainer,
        2026-12-23)."""
        box = QMessageBox(
            QMessageBox.Icon.Question,
            tr("Import list"),
            tr("There is another list called {name}.", name=name),
            QMessageBox.StandardButton.Cancel,
            self,
        )
        box.setObjectName("import_how")
        role = QMessageBox.ButtonRole.ActionRole
        ways = {
            box.addButton(tr("Add what it lacks"), role): MERGE,
            box.addButton(tr("Replace its values"), role): REPLACE,
            box.addButton(tr("Make another list"), role): ANOTHER,
        }
        box.setDefaultButton(next(iter(ways)))
        box.exec()
        clicked = box.clickedButton()
        return next((way for button, way in ways.items() if button is clicked), None)

    def import_list(self) -> None:
        """The values of a file, in a list with its name."""
        path = self.ask_import_path()
        if path is None:
            return
        try:
            read = read_values(path)
        except (OSError, ValueError, ExcelUnavailableError) as error:
            self._say(
                tr("{file} could not be imported: {reason}", file=path.name, reason=str(error))
            )
            return
        place = self.draft.shelf if self._in_library() else self.draft.drafts
        there = next((each for each in place if folded(each.name) == folded(read.name)), None)
        how = ANOTHER if there is None else self.ask_how(there.name)
        if how is None:
            return
        draft = there
        if draft is None or how == ANOTHER:
            draft = self.draft.add(place is self.draft.shelf, read.name)
        if how != MERGE and any(value.parent for value in read.values):
            parent = self.draft.parent_for(draft, read.above, read.values)
            if parent is not None:
                self.draft.depend(draft, parent)
        alone = self.draft.unplaced(draft, read.values)
        put = self.draft.merge if how == MERGE else self.draft.replace_values
        added, lost = put(draft, read.values)
        self.choose(draft)
        note = tr("Values imported from {file}: {count}.", count=added, file=path.name)
        if lost + read.repeated:
            note += " " + tr("Repeated, left out: {count}.", count=lost + read.repeated)
        if alone:
            note += " " + tr(
                "The value they belong to is not there, so they go with any: {count}.", count=alone
            )
        self._say(note)

    def export_list(self) -> None:
        """The values of the list chosen, to a file."""
        if self._chosen is None:
            return
        path = self.ask_export_path(self._chosen.name)
        if path is None:
            return
        try:
            write_values(self._chosen.as_list(), path)
        except (OSError, ValueError, ExcelUnavailableError) as error:
            self._say(tr("The list could not be exported: {reason}", reason=str(error)))
            return
        self._say(
            tr(
                "Values exported to {file}: {count}.",
                count=len(self._chosen.values),
                file=path.name,
            )
        )

    def _say(self, note: str) -> None:
        self.note.setText(note)
        self.note.setVisible(bool(note))

    def add_value(self) -> None:
        """A new value under the one chosen, belonging to the same, its name
        to be typed."""
        draft, row = self._chosen, self.values.currentRow()
        if draft is None:
            return
        parent = draft.values[row].parent if 0 <= row < len(draft.values) else ""
        name, number = tr("New value"), 2
        text = name
        while self.draft.value_problem(draft, text, parent=parent):
            text, number = f"{name} {number}", number + 1
        row = row + 1 or len(draft.values)
        self.draft.add_value(draft, text, row, parent)
        self._show(row)
        item = self.values.item(row, TEXT)
        if item is not None and self.isVisible():
            self.values.setFocus()
            self.values.editItem(item)

    def remove_value(self) -> None:
        """Takes the value chosen away; when blocks have it, or others belong
        to it, once chosen what they get."""
        draft, row = self._chosen, self.values.currentRow()
        if draft is None or row < 0:
            return
        value, replacement = draft.values[row], ""
        uses, dependents = self.draft.uses(draft, value), self.draft.dependents(draft, row)
        if uses or dependents:
            others = self.draft.replacements(draft, row)
            may_empty = self.draft.may_empty(draft, row)
            if not may_empty and not others:
                self.problem.setText(
                    tr("{value} is in use and the list has no other value.", value=value.text)
                )
                self.problem.setVisible(True)
                return
            asked = ReplaceValueDialog(value.text, uses, others, may_empty, self, dependents)
            if asked.exec() != QDialog.DialogCode.Accepted:
                return
            replacement = asked.replacement()
        self.draft.remove_value(draft, row, replacement)
        self._show(row)

    def add_outside(self) -> None:
        if self._chosen is not None:
            self.draft.add_outside(self._chosen)
            self._show(self.values.currentRow())

    def _move(self, step: int) -> None:
        self._move_to(self.values.currentRow(), self.values.currentRow() + step)

    def _move_to(self, row: int, to: int) -> None:
        if self._chosen is not None and row >= 0:
            self._show(self.draft.move_value(self._chosen, row, to))

    def _assign(self, name: str, used: bool) -> None:
        if self._filling or self._chosen is None:
            return
        # One of the library: its copy, which has the field.
        chosen = self.draft.assign(self._chosen, name, used)
        self.choose(chosen, self.values.currentRow())

    def _named(self) -> None:
        if self._filling or self._chosen is None:
            return
        problem = self.draft.name_problem(self._chosen, self.name.text())
        self.draft.rename(self._chosen, self.name.text())
        self._show(self.values.currentRow(), problem)

    def _value_typed(self, item: QTableWidgetItem) -> None:
        if self._filling or self._chosen is None:
            return
        row, typed, problem = item.row(), item.text(), ""
        if item.column() == TEXT:
            problem = self.draft.value_problem(self._chosen, typed, row)
            self.draft.edit_value(self._chosen, row, text=typed)
        elif item.column() == CODE:
            self.draft.edit_value(self._chosen, row, code=typed)
        elif item.column() == PARENT:
            parent = str(item.data(BELONGS) or "")
            text = self._chosen.values[row].text
            problem = self.draft.value_problem(self._chosen, text, row, parent)
            self.draft.edit_value(self._chosen, row, parent=parent)
        else:
            self.draft.edit_value(self._chosen, row, description=typed)
        self._show(row, problem)

    def _list_chosen(self) -> None:
        if self._filling:
            return
        chosen = self.lists.selectedItems()
        draft = next((d for item, d in self._listed if chosen and item is chosen[0]), None)
        if draft is not None:
            self._say("")
            self.choose(draft)

    # Shown

    def _show(self, row: int = 0, problem: str = "") -> None:
        """Everything, as the draft is now."""
        draft, was = self._chosen, self._filling
        self._filling = True
        try:
            self._show_lists()
            self._stack.setCurrentIndex(0 if draft is not None else 1)
            self.settings.setEnabled(draft is not None)
            self.problem.setText(problem)
            self.problem.setVisible(bool(problem))
            if draft is not None:
                self.name.setText(draft.name)
                self._show_values(draft, row)
            for name, choices in self.choices.items():
                choices.show_value(getattr(draft, name, None), False)
            in_library = draft is not None and self.draft.in_library(draft)
            place = LIBRARY if in_library else DRAWING
            self.kept.show_value(None if draft is None else place, False)
            self.kept.buttons[DRAWING].setEnabled(self.draft.has_drawing)
            self._show_parents(draft)
            self.differs.setVisible(draft is not None and self.draft.differs(draft))
            self.note.setVisible(bool(self.note.text()))
            # A list of the library: the fields of its copy.
            its = self.draft.copy_of(draft) if draft is not None and in_library else draft
            for name, box in self.fields.items():
                user = self.draft.user_of(name)
                box.setEnabled(self.draft.has_drawing)
                box.setChecked(user is not None and user is its)
                shown = field_name(name)
                other = user is not None and user is not its
                box.setText(f"{shown} · {user.name}" if user is not None and other else shown)
        finally:
            self._filling = was
        self._update_buttons()

    def _show_lists(self) -> None:
        self._listed: list[tuple[QTreeWidgetItem, DraftList]] = []
        self.lists.clearSelection()
        for place, drafts in ((DRAWING, self.draft.drafts), (LIBRARY, self.draft.shelf)):
            above = self.places[place]
            above.takeChildren()
            for each in drafts:
                item = QTreeWidgetItem(above, [each.name, str(len(each.values))])
                item.setToolTip(0, each.name)
                item.setTextAlignment(
                    1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
                self._listed.append((item, each))
                if each is self._chosen:
                    self.lists.setCurrentItem(item)
        self.places[DRAWING].setHidden(not self.draft.has_drawing)

    def _show_parents(self, draft: DraftList | None) -> None:
        self.parent_list.clear()
        self.parent_list.addItem(tr("(none)"), None)
        for at, each in enumerate(self.draft.may_depend_on(draft) if draft is not None else []):
            self.parent_list.addItem(each.name, at)
            if draft is not None and each is draft.parent:
                self.parent_list.setCurrentIndex(at + 1)

    def _show_values(self, draft: DraftList, row: int) -> None:
        self.values.setRowCount(len(draft.values))
        self.values.parents = [each.text for each in draft.parent.values] if draft.parent else []
        self.values.setColumnHidden(PARENT, draft.parent is None)
        self.values.setColumnHidden(USES, self.draft.in_library(draft))
        for at, value in enumerate(draft.values):
            uses, belongs = self.draft.uses(draft, value), value.parent or tr("(any)")
            texts = (value.text, value.code, value.description, belongs, str(uses))
            for column, text in enumerate(texts):
                item = QTableWidgetItem(text)
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                flags |= Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled
                if column == USES:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                else:
                    flags |= Qt.ItemFlag.ItemIsEditable
                    item.setToolTip(text)
                if column == PARENT:
                    item.setData(BELONGS, value.parent)
                item.setFlags(flags)
                self.values.setItem(at, column, item)
        if draft.values:
            self.values.setCurrentCell(min(max(row, 0), len(draft.values) - 1), TEXT)
        outside = self.draft.outside(draft)
        self.outside.setVisible(bool(outside))
        self.add_outside_button.setEnabled(bool(self.draft.addable(draft)))
        named = ", ".join(
            f"{f'{value.parent} → ' if value.parent else ''}{value.text} ({uses})"
            for value, uses in outside[:NAMED]
        )
        if len(outside) > NAMED:
            named += ", …"
        self.outside_note.setText(
            tr("Values that blocks have and the list does not: {values}. They stay.", values=named)
        )

    def _update_buttons(self) -> None:
        draft, row = self._chosen, self.values.currentRow()
        for button in (
            self.duplicate_button,
            self.delete_button,
            self.export_button,
            self.add_button,
        ):
            button.setEnabled(draft is not None)
        count = len(draft.values) if draft is not None else 0
        self.remove_button.setEnabled(0 <= row < count)
        self.up_button.setEnabled(0 < row < count)
        self.down_button.setEnabled(0 <= row < count - 1)


def _button(text: str, clicked: Callable[[], object]) -> QPushButton:
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(lambda _checked=False: clicked())
    return button


def _pane(table: QWidget, buttons: Sequence[QPushButton], width: int | None = None) -> QWidget:
    """``table`` over a row of ``buttons``."""
    pane = QWidget()
    if width is not None:
        pane.setFixedWidth(width)
    row = QHBoxLayout()
    row.setSpacing(4)
    for button in buttons:
        row.addWidget(button)
    row.addStretch(1)
    column = QVBoxLayout(pane)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(table, 1)
    column.addLayout(row)
    return pane


def _notice(name: str, *buttons: QPushButton) -> tuple[QFrame, QLabel]:
    """A framed line of text, called ``name``, with ``buttons`` beside it."""
    note = QLabel()
    note.setObjectName(name)
    note.setWordWrap(True)
    frame = QFrame()
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    row = QHBoxLayout(frame)
    row.addWidget(note, 1)
    for button in buttons:
        row.addWidget(button)
    return frame, note
