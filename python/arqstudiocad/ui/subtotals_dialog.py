"""Subtotals, of the Table Editor tab (ADR 0069 D7): under each group of rows
that say the same in a column, what the others add up to, as a spreadsheet's
dialog of that name."""

from dataclasses import dataclass
from typing import Literal

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.cell_formulas import FIELD_FUNCTIONS
from arqstudiocad.ui.table_editor import column_name

Function = Literal["sum", "average", "count"]

#: How many columns are chosen at first, from the last: as the amounts go.
FEW = 2


@dataclass(frozen=True)
class Subtotals:
    """The subtotals of a table: one at each change in column ``by``, for
    each of ``columns``."""

    by: int
    function: Function
    columns: tuple[int, ...]
    sort: bool = True
    total: bool = True


def function_titles() -> dict[Function, str]:
    """What may be worked out, in the user's language."""
    return {"sum": tr("Sum"), "average": tr("Average"), "count": tr("Count Numbers")}


def column_names(document: CadDocument, table: int) -> list[str]:
    """What each column of a table is called: its heading, or its letter."""
    return [
        " ".join(heading.split()) or tr("Column {name}", name=column_name(column))
        for column, (heading, _numbers) in enumerate(document.table_columns(table))
    ]


def _numbers(document: CadDocument, table: int) -> list[int]:
    return [i for i, (_heading, has) in enumerate(document.table_columns(table)) if has]


def proposed(document: CadDocument, table: int, column: int) -> Subtotals:
    """What the dialog begins with, the cells of ``column`` being selected:
    the subtotals there are, or the last columns of numbers."""
    numbers = _numbers(document, table)
    count = len(document.table_grid(table).columns) - 1
    rows, total = document.table_totals(table)
    if rows:
        texts = [document.table_cell(table, rows[0], each).text for each in range(count)]
        columns = tuple(each for each, text in enumerate(texts) if text.startswith("="))
        by = next((i for i, text in enumerate(texts) if text and i not in columns), 0)
        name = texts[columns[0]][1:].split("(")[0].strip().upper()
        # One given the greatest or the least by hand is not of the dialog's.
        function = dict(zip(FIELD_FUNCTIONS, function_titles(), strict=True)).get(name, "sum")
        return Subtotals(by, function, columns, total=total is not None)
    texts_only = [each for each in range(count) if each not in numbers]
    by = column if column in texts_only or not texts_only else texts_only[0]
    return Subtotals(by, "sum", tuple(each for each in numbers if each != by)[-FEW:])


class SubtotalsDialog(QDialog):
    """Asks how to group a table's rows. Accepted, :meth:`choice` says it;
    ``removed`` is whether they are to be taken out instead."""

    def __init__(
        self,
        names: list[str],
        numbers: list[int],
        start: Subtotals,
        has: bool,
        parent: QWidget | None = None,
    ) -> None:
        """``names`` and ``numbers``: the columns, and those with numbers;
        ``has``: whether the table has totals to take out."""
        super().__init__(parent)
        self.setObjectName("subtotals_dialog")
        self.setWindowTitle(tr("Subtotals"))
        self.removed = False
        self._numbers = frozenset(numbers)
        # What the user ticked: the column that groups is put aside, not lost.
        self._ticked = set(start.columns)

        self.by_box = Dropdown("subtotals.by")
        self.by_box.setObjectName("subtotals_by")
        for column, name in enumerate(names):
            self.by_box.addItem(name, column)
        self.function_box = Dropdown("subtotals.function")
        self.function_box.setObjectName("subtotals_function")
        for key, text in function_titles().items():
            self.function_box.addItem(text, key)
        layout = QVBoxLayout(self)
        for text, box in (
            (tr("At each &change in:"), self.by_box),
            (tr("Use &function:"), self.function_box),
        ):
            label = QLabel(text)
            label.setBuddy(box)
            layout.addWidget(label)
            layout.addWidget(box)

        self.column_boxes: list[QCheckBox] = []
        inside = QWidget()
        ticks = QVBoxLayout(inside)
        for column, name in enumerate(names):
            # An ampersand of the heading's is no shortcut.
            tick = QCheckBox(name.replace("&", "&&"))
            tick.setObjectName(f"subtotals_column_{column}")
            tick.clicked.connect(lambda on, column=column: self._tick(column, on))
            ticks.addWidget(tick)
            self.column_boxes.append(tick)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(inside)
        # Some ten in sight, and the others by scrolling.
        scroll.setMinimumHeight(min(inside.sizeHint().height(), 10 * self._line()))
        group = QGroupBox(tr("Add subtotal to"))
        QVBoxLayout(group).addWidget(scroll)
        layout.addWidget(group, 1)

        self.sort_box = QCheckBox(tr("&Sort by that column first"))
        self.sort_box.setChecked(start.sort)
        self.total_box = QCheckBox(tr("Add the &grand total"))
        self.total_box.setChecked(start.total)
        layout.addWidget(self.sort_box)
        layout.addWidget(self.total_box)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.remove_button = self.buttons.addButton(
            tr("&Remove All"), QDialogButtonBox.ButtonRole.ResetRole
        )
        self.remove_button.setEnabled(has)
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self._remove)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.by_box.setCurrentIndex(start.by)
        self.function_box.setCurrentIndex(self.function_box.findData(start.function))
        self.by_box.currentIndexChanged.connect(self._show)
        self._show()
        self.by_box.setFocus()

    def choice(self) -> Subtotals:
        return Subtotals(
            self.by_box.currentIndex(),
            self.function_box.currentData(),
            tuple(i for i, tick in enumerate(self.column_boxes) if tick.isChecked()),
            self.sort_box.isChecked(),
            self.total_box.isChecked(),
        )

    def _line(self) -> int:
        return self.column_boxes[0].sizeHint().height() + 6 if self.column_boxes else 0

    def _tick(self, column: int, on: bool) -> None:
        (self._ticked.add if on else self._ticked.discard)(column)
        self._show()

    def _show(self) -> None:
        by = self.by_box.currentIndex()
        for column, tick in enumerate(self.column_boxes):
            can = column in self._numbers and column != by
            tick.setEnabled(can)
            tick.setChecked(can and column in self._ticked)
        some = any(tick.isChecked() for tick in self.column_boxes)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(some)

    def _remove(self) -> None:
        self.removed = True
        self.accept()


def ask_subtotals(
    document: CadDocument, table: int, column: int, parent: QWidget | None = None
) -> Subtotals | Literal["remove"] | None:
    """Shows the dialog, modal, for a table with the cells of ``column``
    selected: the subtotals to give it, or that those it has go; None on
    Cancel."""
    rows, total = document.table_totals(table)
    dialog = SubtotalsDialog(
        column_names(document, table),
        _numbers(document, table),
        proposed(document, table, column),
        bool(rows) or total is not None,
        parent,
    )
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return "remove" if dialog.removed else dialog.choice()
