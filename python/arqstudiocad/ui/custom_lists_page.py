"""Interface Settings > Custom Lists (ADR 0060 D6): the user's own lists of
values, kept in the drawing, which the block data's fields take theirs from.

On the left, the drawing's lists; in the middle, the values of the one
chosen; on the right, how it behaves and the fields that use it. It edits a
draft (``value_lists.ListsDraft``): OK writes it all, in one undo step."""

from collections.abc import Callable, Sequence

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedLayout,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadValueList
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.predefined_lists_page import SettingChoices, hint_line
from arqstudiocad.value_lists import FIELDS, MAX_TEXT, DraftList, ListsDraft, field_name

TEXT, CODE, DESCRIPTION, USES = range(4)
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


class ValuesTable(QTableWidget):
    """A list's values, a row each; one dragged takes another place."""

    #: The row dragged and where it goes.
    dragged = Signal(int, int)

    def __init__(self) -> None:
        super().__init__(0, 4)
        self.setObjectName("list_values")
        self.setHorizontalHeaderLabels([tr("Value"), tr("Code"), tr("Description"), tr("Uses")])
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setItemDelegate(_LimitedText(self))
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
    """Asks which value takes the place of one that leaves its list and
    ``uses`` blocks have."""

    def __init__(
        self,
        value: str,
        uses: int,
        others: Sequence[str],
        may_empty: bool,
        parent: QWidget | None = None,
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
        layout.addWidget(self.values)
        layout.addWidget(buttons)
        self.resize(380, 0)

    def replacement(self) -> str:
        return str(self.values.currentData())


class CustomListsPage(QWidget):
    """The Custom Lists page, over ``document``; ``field`` is the block
    data's whose list is shown first."""

    #: The link to how the dropdowns open.
    predefined_asked = Signal()

    def __init__(self, document: CadDocument | None, field: str = "") -> None:
        super().__init__()
        self.setObjectName("custom_lists_page")
        open_now = document is not None and document.is_open
        self.draft = ListsDraft(document) if document is not None and open_now else None
        self._filling = False
        self._chosen: DraftList | None = None
        layout = QVBoxLayout(self)
        if self.draft is None:
            self.nothing = hint_line(tr("Open a drawing: its lists of values are kept in it."))
            self.nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(self.nothing, 1)
            return
        layout.addWidget(
            hint_line(
                tr(
                    "Your own lists of values, kept in this drawing. The block data's fields "
                    "that use one are chosen from it. All changes are made with OK, and one "
                    "Undo takes them back."
                )
            )
        )
        panes = QHBoxLayout()
        panes.setSpacing(14)
        panes.addWidget(self._left())
        panes.addWidget(self._middle(), 1)
        panes.addWidget(self._right())
        layout.addLayout(panes, 1)
        self.choose(self.draft.user_of(field) or next(iter(self.draft.drafts), None))

    # What it holds

    def value_lists(self) -> tuple[list[CadValueList], list[tuple[str, str, str]]] | None:
        """The lists and the values the blocks change, as
        ``CadDocument.set_value_lists`` takes them; None when nothing
        changed."""
        if self.draft is None or not self.draft.changed:
            return None
        return self.draft.lists(), self.draft.changes()

    @property
    def chosen(self) -> DraftList | None:
        return self._chosen

    def choose(self, draft: DraftList | None, row: int = 0) -> None:
        """Shows list ``draft``, the value of ``row`` chosen."""
        self._chosen = draft
        self._show(row)

    # Its parts

    def _left(self) -> QWidget:
        self.lists = QTableWidget(0, 2)
        self.lists.setObjectName("custom_lists")
        self.lists.setHorizontalHeaderLabels([tr("In this drawing"), tr("Values")])
        self.lists.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.lists.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.lists.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.lists.setShowGrid(False)
        self.lists.verticalHeader().hide()
        header = self.lists.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.lists.itemSelectionChanged.connect(self._list_chosen)
        self.new_button = _button(tr("New"), self.new_list)
        self.duplicate_button = _button(tr("Duplicate"), self.duplicate_list)
        self.delete_button = _button(tr("Delete"), self.delete_list)
        return _pane(self.lists, (self.new_button, self.duplicate_button, self.delete_button), 250)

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

        self.outside_note = QLabel()
        self.outside_note.setObjectName("outside_values")
        self.outside_note.setWordWrap(True)
        self.add_outside_button = _button(tr("Add them to the list"), self.add_outside)
        self.outside = QFrame()
        self.outside.setFrameShape(QFrame.Shape.StyledPanel)
        outside = QHBoxLayout(self.outside)
        outside.addWidget(self.outside_note, 1)
        outside.addWidget(self.add_outside_button)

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
        column.addWidget(
            hint_line(
                tr(
                    "Double-click to edit, drag to order. A value given another name changes in "
                    "every block that has it."
                )
            )
        )
        nothing = hint_line(
            tr("The drawing has no lists yet. New makes one; then choose the fields that use it.")
        )
        nothing.setAlignment(Qt.AlignmentFlag.AlignCenter)
        middle = QWidget()
        self._stack = QStackedLayout(middle)
        self._stack.addWidget(listed)
        self._stack.addWidget(nothing)
        return middle

    def _right(self) -> QWidget:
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
        self.settings.setFrameShape(QFrame.Shape.StyledPanel)
        self.settings.setFixedWidth(280)
        column = QVBoxLayout(self.settings)
        column.setSpacing(10)
        for choices in self.choices.values():
            column.addWidget(choices)
        column.addWidget(QLabel(tr("Used in the block data")))
        self.fields: dict[str, QCheckBox] = {}
        for name in FIELDS:
            box = QCheckBox(field_name(name))
            box.setObjectName(f"list_field_{name}")
            box.toggled.connect(lambda on, name=name: self._assign(name, on))
            self.fields[name] = box
            column.addWidget(box)
        column.addWidget(
            hint_line(
                tr("A field uses one list. An empty list takes the values the blocks have there.")
            )
        )
        column.addStretch(1)
        self.link = QLabel(f'<a href="lists">{tr("How the lists open…")}</a>')
        self.link.linkActivated.connect(lambda _to: self.predefined_asked.emit())
        column.addWidget(self.link)
        return self.settings

    def _setter(self, name: str) -> Callable[[object], None]:
        def change(value: object) -> None:
            if self._chosen is not None:
                setattr(self._chosen, name, bool(value))
                self._show(self.values.currentRow())

        return change

    # Changes

    def new_list(self) -> None:
        assert self.draft is not None
        self.choose(self.draft.add())
        self.name.setFocus()
        self.name.selectAll()

    def duplicate_list(self) -> None:
        if self.draft is not None and self._chosen is not None:
            self.choose(self.draft.duplicate(self._chosen))

    def delete_list(self) -> None:
        """Takes the list away: until OK, Cancel brings it back."""
        if self.draft is None or self._chosen is None:
            return
        at = next(i for i, each in enumerate(self.draft.drafts) if each is self._chosen)
        self.draft.delete(self._chosen)
        left = self.draft.drafts
        self.choose(left[min(at, len(left) - 1)] if left else None)

    def add_value(self) -> None:
        """A new value under the one chosen, its name to be typed."""
        if self.draft is None or self._chosen is None:
            return
        name, number = tr("New value"), 2
        text = name
        while self.draft.value_problem(self._chosen, text):
            text, number = f"{name} {number}", number + 1
        row = self.values.currentRow() + 1 or len(self._chosen.values)
        self.draft.add_value(self._chosen, text, row)
        self._show(row)
        item = self.values.item(row, TEXT)
        if item is not None and self.isVisible():
            self.values.setFocus()
            self.values.editItem(item)

    def remove_value(self) -> None:
        """Takes the value chosen away; when blocks have it, once chosen
        what they get."""
        draft, row = self._chosen, self.values.currentRow()
        if self.draft is None or draft is None or row < 0:
            return
        text = draft.values[row].text
        uses = self.draft.uses(draft, text)
        replacement = None
        if uses:
            others = [each.text for at, each in enumerate(draft.values) if at != row]
            if draft.required and not others:
                self.problem.setText(
                    tr("{value} is in use and the list has no other value.", value=text)
                )
                self.problem.setVisible(True)
                return
            asked = ReplaceValueDialog(text, uses, others, not draft.required, self)
            if asked.exec() != QDialog.DialogCode.Accepted:
                return
            replacement = asked.replacement()
        self.draft.remove_value(draft, row, replacement)
        self._show(row)

    def add_outside(self) -> None:
        if self.draft is not None and self._chosen is not None:
            self.draft.add_outside(self._chosen)
            self._show(self.values.currentRow())

    def _move(self, step: int) -> None:
        self._move_to(self.values.currentRow(), self.values.currentRow() + step)

    def _move_to(self, row: int, to: int) -> None:
        if self.draft is not None and self._chosen is not None and row >= 0:
            self._show(self.draft.move_value(self._chosen, row, to))

    def _assign(self, name: str, used: bool) -> None:
        if self._filling or self.draft is None or self._chosen is None:
            return
        self.draft.assign(self._chosen, name, used)
        self._show(self.values.currentRow())

    def _named(self) -> None:
        if self._filling or self.draft is None or self._chosen is None:
            return
        problem = self.draft.name_problem(self._chosen, self.name.text())
        self.draft.rename(self._chosen, self.name.text())
        self._show(self.values.currentRow(), problem)

    def _value_typed(self, item: QTableWidgetItem) -> None:
        if self._filling or self.draft is None or self._chosen is None:
            return
        row, typed, problem = item.row(), item.text(), ""
        if item.column() == TEXT:
            problem = self.draft.value_problem(self._chosen, typed, row)
            self.draft.edit_value(self._chosen, row, text=typed)
        elif item.column() == CODE:
            self.draft.edit_value(self._chosen, row, code=typed)
        else:
            self.draft.edit_value(self._chosen, row, description=typed)
        self._show(row, problem)

    def _list_chosen(self) -> None:
        if self._filling or self.draft is None:
            return
        row = self.lists.currentRow()
        if 0 <= row < len(self.draft.drafts):
            self.choose(self.draft.drafts[row])

    # Shown

    def _show(self, row: int = 0, problem: str = "") -> None:
        """Everything, as the draft is now."""
        assert self.draft is not None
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
            for name, box in self.fields.items():
                user = self.draft.user_of(name)
                box.setChecked(user is not None and user is draft)
                shown = field_name(name)
                other = user is not None and user is not draft
                box.setText(f"{shown} · {user.name}" if user is not None and other else shown)
        finally:
            self._filling = was
        self._update_buttons()

    def _show_lists(self) -> None:
        assert self.draft is not None
        self.lists.setRowCount(len(self.draft.drafts))
        for row, each in enumerate(self.draft.drafts):
            name, count = QTableWidgetItem(each.name), QTableWidgetItem(str(len(each.values)))
            name.setToolTip(each.name)
            count.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.lists.setItem(row, 0, name)
            self.lists.setItem(row, 1, count)
            if each is self._chosen:
                self.lists.selectRow(row)
        if self._chosen is None:
            self.lists.clearSelection()

    def _show_values(self, draft: DraftList, row: int) -> None:
        assert self.draft is not None
        self.values.setRowCount(len(draft.values))
        for at, value in enumerate(draft.values):
            uses = self.draft.uses(draft, value.text)
            for column, text in enumerate((value.text, value.code, value.description, str(uses))):
                item = QTableWidgetItem(text)
                flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
                flags |= Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled
                if column == USES:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                else:
                    flags |= Qt.ItemFlag.ItemIsEditable
                    item.setToolTip(text)
                item.setFlags(flags)
                self.values.setItem(at, column, item)
        if draft.values:
            self.values.setCurrentCell(min(max(row, 0), len(draft.values) - 1), TEXT)
        outside = self.draft.outside(draft)
        self.outside.setVisible(bool(outside))
        named = ", ".join(f"{text} ({uses})" for text, uses in outside[:NAMED])
        if len(outside) > NAMED:
            named += ", …"
        self.outside_note.setText(
            tr("Values that blocks have and the list does not: {values}. They stay.", values=named)
        )

    def _update_buttons(self) -> None:
        draft, row = self._chosen, self.values.currentRow()
        for button in (self.duplicate_button, self.delete_button, self.add_button):
            button.setEnabled(draft is not None)
        count = len(draft.values) if draft is not None else 0
        self.remove_button.setEnabled(0 <= row < count)
        self.up_button.setEnabled(0 < row < count)
        self.down_button.setEnabled(0 <= row < count - 1)


def ask_add_to_lists(values: Sequence[tuple[str, str]], parent: QWidget | None) -> bool:
    """Whether to add ``values``, each with its list's name, to the lists
    that lack them."""
    named = "\n".join(f"{text} → {name}" for text, name in values)
    box = QMessageBox(
        QMessageBox.Icon.Question,
        tr("Lists of values"),
        tr("Add to its list what it does not have yet?") + "\n\n" + named,
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        parent,
    )
    return box.exec() == QMessageBox.StandardButton.Yes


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
