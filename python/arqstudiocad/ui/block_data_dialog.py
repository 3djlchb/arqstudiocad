"""A block's data for budgets (ADR 0027): its code, its mark in the drawing
(D9), its category, subcategory and type, with the values the drawing
already uses suggested, its model, material and supplier, each chosen from
its list when the drawing has one (ADR 0060 D6), and its cost: an
amount typed in its currency's number format (D3a) and one of the drawing's
active currencies, the principal one first.

The fields are one widget, shown by the Block Data dialog (BLOCKDATA, step
4a) and by the Block Definition dialog's Budget data section (step 4b).
They only propose the data: the command writes it, and the core checks it
again."""

from collections.abc import Callable, Mapping, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.block_codes import code_problem, held_data
from arqstudiocad.core import CadBlockData, CadDocument, CadError, CadValueList
from arqstudiocad.currencies import format_amount, parse_amount, register_of
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.currencies_dialog import ok_cancel
from arqstudiocad.ui.list_settings import ordered_rows
from arqstudiocad.value_lists import (
    FIELDS,
    MAX_TEXT,
    data_problem,
    field_above,
    field_name,
    folded,
    lists_by_field,
    misplaced,
    offered,
    value_above,
)

#: What a text field is edited in: typed, or chosen from its list.
type ValueEditor = QLineEdit | QComboBox
#: Opens the lists of values at the one of a field; False when there is no
#: window to show them.
type ListsOpener = Callable[[str], bool]
#: The fields that suggest the values the drawing uses, without a list.
_SUGGESTED = ("category", "subcategory", "type")


def suggestions(document: CadDocument, field: str) -> list[str]:
    """The values the drawing's blocks already give ``field`` (``category``,
    ``subcategory`` or ``type``), each once ignoring case, as the first block
    by name spells it, sorted."""
    found: dict[str, str] = {}
    every = document.blocks_data
    for name in sorted(every, key=str.casefold):
        value = getattr(every[name], field).strip()
        if value:
            found.setdefault(value.casefold(), value)
    return sorted(found.values(), key=str.casefold)


def text_of(editor: ValueEditor) -> str:
    """The value a field's editor holds."""
    if isinstance(editor, QLineEdit):
        return editor.text().strip()
    if editor.isEditable():
        return editor.currentText().strip()
    return str(editor.currentData() or "")


def give_text(editor: ValueEditor, text: str) -> None:
    """Puts value ``text`` in a field's editor; a closed list that lacks it
    gets a row for it, at its end, which says so."""
    if isinstance(editor, QLineEdit):
        editor.setText(text)
    elif editor.isEditable():
        editor.setCurrentText(text)
    else:
        rows = (row for row in range(editor.count()))
        at = next((r for r in rows if folded(editor.itemData(r)) == folded(text)), -1)
        if at < 0 and text:
            editor.addItem(tr("{value} (not in the list)", value=text), text)
            at = editor.count() - 1
        editor.setCurrentIndex(at)


def list_choices(values: CadValueList, above: str | None = None) -> list[tuple[str, str]]:
    """What a dropdown of ``values`` shows and what each row means, in the
    list's order or the alphabet's: first none, unless one is required. Only
    those that go under the value ``above``, if given."""
    texts = [value.text for value in offered(values, above)]
    if values.alphabetical:
        texts = [texts[row] for row in ordered_rows(texts)]
    rows = [(text, text) for text in texts]
    return rows if values.required else [(tr("(none)"), ""), *rows]


class BlockDataFields(QWidget):
    """The fields of a block's data over ``document``, filled from ``data``;
    ``changed`` says when what they hold, or its problem, may differ. The
    code is a main datum: ``with_code`` false leaves its field for the
    dialog to place. ``current`` tells what the block has now: its values
    stay though their lists lack them; with ``empty_keeps``, a field left
    empty keeps its. ``open_lists`` puts beside each text field a button that
    opens its list."""

    changed = Signal()

    def __init__(
        self,
        document: CadDocument,
        data: CadBlockData,
        current: Callable[[], CadBlockData],
        parent: QWidget | None = None,
        with_code: bool = True,
        empty_keeps: bool = False,
        open_lists: ListsOpener | None = None,
    ) -> None:
        super().__init__(parent)
        self._document = document
        self._current = current
        self._empty_keeps, self._open_lists = empty_keeps, open_lists
        self.code = QLineEdit(data.code)
        self.code.setMaxLength(MAX_TEXT)
        self.code.setToolTip(
            tr("Identifies the block in the whole drawing, such as P1: no other block has it.")
        )
        self.code.textChanged.connect(lambda _text: self.changed.emit())
        self.register = register_of(document)
        self.lists = lists_by_field(document)
        self.editors: dict[str, ValueEditor] = {}
        self.list_buttons: dict[str, QToolButton] = {}
        rows: dict[str, QHBoxLayout] = {}
        texts = {name: str(getattr(data, name)) for name in FIELDS}
        for name in FIELDS:
            rows[name] = row = QHBoxLayout()
            self.editors[name] = self._editor(name, texts)
            row.addWidget(self.editors[name], 1)
            if open_lists is not None:
                button = QToolButton()
                button.setObjectName(f"list_of_{name}")
                button.setText("…")
                button.setToolTip(tr("List of values…"))
                button.setAccessibleName(f"{tr('List of values…')} {field_name(name)}")
                button.clicked.connect(lambda _on=False, name=name: self._lists_asked(name))
                self.list_buttons[name] = button
                row.addWidget(button)
        self._rows = rows

        # The cost: an amount and one of the active currencies.
        self.currency = Dropdown("block_data.currency")
        active = [c for c in self.register.currencies if c.is_active]
        active.sort(key=lambda c: c.code != self.register.principal)
        for currency in active:
            self.currency.addItem(
                f"{currency.code} ({currency.symbol})" if currency.symbol else currency.code,
                currency.code,
            )
        if data.currency is not None and self.currency.findData(data.currency) < 0:
            # Not an active currency of the register (ADR 0027 D3).
            self.currency.addItem(tr("{code} (not active)", code=data.currency), data.currency)
        if data.currency is not None:
            self.currency.setCurrentIndex(self.currency.findData(data.currency))
        self._shown_format = self._format()
        self.cost = QLineEdit(
            format_amount(data.cost, *self._shown_format) if data.cost is not None else ""
        )
        self.cost.setPlaceholderText(tr("No cost"))
        cost = QHBoxLayout()
        cost.addWidget(self.cost, 1)
        cost.addWidget(self.currency)

        self.form = QFormLayout(self)
        self.form.setContentsMargins(0, 0, 0, 0)
        if with_code:
            self.form.addRow(tr("Code"), self.code)
        for name, row in rows.items():
            self.form.addRow(field_name(name), row)
        self.form.addRow(tr("Cost"), cost)
        self.cost.textChanged.connect(lambda _text: self._typed())
        self.currency.currentIndexChanged.connect(lambda _i: self._currency_changed())
        self._typed()

    def data(self) -> CadBlockData | None:
        """The data the fields hold, or None while the budget's cannot be
        written; a code another block has is the dialog's to refuse."""
        return None if self.problem() else self._held()

    def _held(self) -> CadBlockData:
        """The data as the fields are; its cost typed right."""
        amount = self._amount()
        return CadBlockData(
            code=self.code.text().strip(),
            **{name: text_of(editor) for name, editor in self.editors.items()},
            cost=amount,
            currency=self.currency.currentData() if amount is not None else None,
        )

    def clear(self) -> None:
        """Empties every field but the code, which is the block's own: OK
        then clears its budget data (maintainer, 2026-10-28)."""
        for editor in self.editors.values():
            give_text(editor, "")
        self.cost.clear()

    def problem(self) -> str:
        """Why the budget's fields cannot be written, or empty."""
        try:
            amount = self._amount()
        except ValueError as error:
            return str(error)
        listed = data_problem(self.lists, self._held(), self._current(), self._empty_keeps)
        if listed or amount is None:
            return listed
        code = self.currency.currentData()
        currency = self.register.get(code)
        if currency is None or not currency.is_active:
            return tr(
                "{code} is not an active currency: activate it in Currencies, or choose another.",
                code=code,
            )
        decimals = len(amount.partition(".")[2])
        if decimals > currency.decimals:
            return tr(
                "A cost in {code} has at most {decimals} decimals.",
                code=code,
                decimals=currency.decimals,
            )
        return ""

    def _editor(self, name: str, texts: Mapping[str, str]) -> ValueEditor:
        """What field ``name`` is edited in, each field having its of
        ``texts``: a dropdown of its list, where another value may be typed
        if the list takes others; without one, the text, with the drawing's
        values suggested in some."""
        values = self.lists.get(name)
        editor: ValueEditor
        if values is None and name not in _SUGGESTED:
            editor = QLineEdit(texts[name])
            editor.setMaxLength(MAX_TEXT)
            editor.textChanged.connect(lambda _text: self.changed.emit())
            editor.editingFinished.connect(lambda: self._chosen(name))
            return editor
        editor = Dropdown(f"block_data.{name}")
        if values is None or values.others:
            editor.setEditable(True)
            editor.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            line = editor.lineEdit()
            assert line is not None
            line.setMaxLength(MAX_TEXT)
            line.editingFinished.connect(lambda: self._chosen(name))
        if values is None:
            editor.addItems(suggestions(self._document, name))
        else:
            self._fill(editor, values, value_above(self.lists, name, texts.__getitem__))
        give_text(editor, texts[name])
        editor.currentTextChanged.connect(lambda _text: self.changed.emit())
        editor.activated.connect(lambda _row: self._chosen(name))
        return editor

    @staticmethod
    def _fill(editor: QComboBox, values: CadValueList, above: str | None) -> None:
        """Puts in a dropdown the rows of its list that go under ``above``."""
        editor.clear()
        if values.others:
            editor.addItems([text for text, value in list_choices(values, above) if value])
        else:
            for text, value in list_choices(values, above):
                editor.addItem(text, value)
            editor.setPlaceholderText(tr("Choose one"))
        for each in offered(values, above):
            row = editor.findText(each.text, Qt.MatchFlag.MatchFixedString)
            about = " — ".join(text for text in (each.code, each.description) if text)
            editor.setItemData(row, about or None, Qt.ItemDataRole.ToolTipRole)

    def _chosen(self, name: str) -> None:
        """Field ``name`` has its value: those whose list depends on it show
        what goes under it, and lose what does not."""
        for each in FIELDS:
            values, editor = self.lists.get(each), self.editors[each]
            if (
                values is None
                or field_above(self.lists, each) != name
                or isinstance(editor, QLineEdit)
            ):
                continue
            above, text = text_of(self.editors[name]), text_of(editor)
            kept = "" if misplaced(values, text, above) else text
            blocked = editor.blockSignals(True)
            self._fill(editor, values, above)
            give_text(editor, kept)
            editor.blockSignals(blocked)
            if kept != text:
                self._chosen(each)
        self.changed.emit()

    def _lists_asked(self, name: str) -> None:
        """Opens the list of field ``name``; the fields are then as the
        drawing's lists are: what was typed stays, and a field nobody
        changed takes what the block has now."""
        assert self._open_lists is not None
        was = self._current()
        if not self._open_lists(name):
            return
        now = self._current()
        self.lists = lists_by_field(self._document)
        texts = {each: text_of(editor) for each, editor in self.editors.items()}
        for each, text in texts.items():
            if folded(text) == folded(getattr(was, each)):
                texts[each] = getattr(now, each)
        for each, old in list(self.editors.items()):
            editor = self._editor(each, texts)
            self._rows[each].replaceWidget(old, editor)
            self.editors[each] = editor
            label = self.form.labelForField(self._rows[each])
            if isinstance(label, QLabel):
                label.setBuddy(editor)
            old.hide()
            old.deleteLater()
        self.changed.emit()

    def _format(self) -> tuple[str, str]:
        return self.register.format_of(self.currency.currentData() or "")

    def _amount(self) -> str | None:
        """The amount typed as the core reads it; None when empty. Raises
        ValueError when it is not an amount in the currency's format."""
        typed = self.cost.text().strip()
        return parse_amount(typed, *self._format()) if typed else None

    def _currency_changed(self) -> None:
        """The amount typed keeps its value, written in the new currency's
        format."""
        typed = self.cost.text().strip()
        if typed:
            try:
                amount = parse_amount(typed, *self._shown_format)
            except ValueError:
                amount = None
            if amount is not None:
                self.cost.setText(format_amount(amount, *self._format()))
        self._shown_format = self._format()
        self._typed()

    def _typed(self) -> None:
        example = format_amount("1250.50", *self._format())
        self.cost.setToolTip(tr("Write it as {example}.", example=example))
        self.changed.emit()


class BlockDataDialog(QDialog):
    """Edits block ``name``'s data for budgets; nothing is written here."""

    def __init__(
        self,
        document: CadDocument,
        name: str,
        parent: QWidget | None = None,
        open_lists: ListsOpener | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("block_data_dialog")
        self.setWindowTitle(tr("Block data: {name}", name=name))
        self._document, self._name = document, name
        self.note = QLabel()
        self.note.setWordWrap(True)
        try:
            data = document.block_data(name) or CadBlockData()
        except CadError:
            data = CadBlockData()
            self.note.setText(tr("The block's data could not be read: saving replaces it."))
        self.note.setVisible(bool(self.note.text()))
        self.fields = BlockDataFields(
            document, data, lambda: held_data(document, name), open_lists=open_lists
        )
        fields = self.fields
        self.code, self.cost, self.currency = fields.code, fields.cost, fields.currency
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        self.buttons = ok_cancel(self)
        # Empties the fields; OK confirms, Cancel keeps the data.
        self.clear_button = self.buttons.addButton(
            tr("Clear data"), QDialogButtonBox.ButtonRole.ResetRole
        )
        self.clear_button.setObjectName("clear_data")
        self.clear_button.setToolTip(tr("Empties every field but the code; OK then clears them."))
        self.clear_button.clicked.connect(fields.clear)
        layout = QVBoxLayout(self)
        layout.addWidget(self.note)
        layout.addWidget(fields)
        layout.addWidget(self.problem)
        layout.addWidget(self.buttons)
        fields.changed.connect(self._show)
        self.resize(420, 0)
        self._show()

    def go_to(self, field: str) -> None:
        """Puts the cursor in ``field``, by its name in ``CadBlockData``,
        with what it holds selected; on the dropdown of a closed list."""
        fields = {"code": self.code, "cost": self.cost, **self.fields.editors}
        editor = fields.get(field)
        if editor is None:
            return
        line = editor if isinstance(editor, QLineEdit) else editor.lineEdit()
        editor.setFocus()
        if line is not None:
            line.setFocus()
            line.selectAll()

    def data(self) -> CadBlockData | None:
        """The data the fields hold, or None while one cannot be written."""
        return None if self._problem() else self.fields.data()

    def _problem(self) -> str:
        code = code_problem(self._document, self.fields.code.text(), self._name)
        return code or self.fields.problem()

    def _show(self) -> None:
        problem = self._problem()
        self.problem.setText(problem)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(not problem)


def edit_block_data(
    document: CadDocument,
    name: str,
    parent: QWidget | None = None,
    field: str = "",
    open_lists: ListsOpener | None = None,
) -> CadBlockData | None:
    """Shows the Block Data dialog for block ``name``, at ``field`` if one
    is given; the data proposed, or None if it was cancelled."""
    dialog = BlockDataDialog(document, name, parent, open_lists)
    dialog.go_to(field)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.data()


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
