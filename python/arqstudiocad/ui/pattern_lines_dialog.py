"""A hatch pattern written by lines (ADR 0070 D2): a table of families of
parallel lines, each with its angle, origin, spacing, shift and dashes, and
the picture following every change. As the mockup approved on 2026-12-24."""

import math
from collections.abc import Iterable, Sequence

from PySide6.QtCore import (
    QAbstractItemModel,
    QEvent,
    QModelIndex,
    QPersistentModelIndex,
    QSignalBlocker,
    Qt,
)
from PySide6.QtGui import QBrush
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.hatch_patterns import DRAFTING, MODEL, HatchPattern, PatternLine
from arqstudiocad.i18n import tr
from arqstudiocad.ui.dialog_look import Fieldset, accent, dialog_sheet
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.pattern_names import NameFields, error_label
from arqstudiocad.ui.pattern_picture import PatternView

ANGLE, X, Y, SPACING, SHIFT, DASHES, COPY, REMOVE = range(8)
#: AutoCAD reads no more dashes than these in a line.
MOST_DASHES = 6
#: The row a new pattern, and a new row, begin with.
FIRST = ("45", "0", "0", "5", "0", "")
NEXT = ("0", "0", "0", "5", "0", "")


def column_names() -> list[str]:
    """What each column of numbers is."""
    return [
        tr("Angle °"),
        tr("Origin X"),
        tr("Origin Y"),
        tr("Spacing"),
        tr("Shift"),
        tr("Dashes"),
    ]


def row_of(line: PatternLine) -> tuple[str, ...]:
    """``line`` as the table writes it."""
    values = (math.degrees(line.angle), *line.base, line.across, line.along)
    return *map(format_number, values), " ".join(map(format_number, line.dashes))


def line_of(cells: Sequence[str]) -> tuple[PatternLine | None, int, str]:
    """The family a row's ``cells`` write; or None, with the column that is
    wrong and what is wrong in it."""
    values: list[float] = []
    for column in range(DASHES):
        value = parse_number(cells[column].strip())
        if value is None or not math.isfinite(value):
            return None, column, tr("it is not a number")
        values.append(value)
    if values[SPACING] == 0:
        return None, SPACING, tr("it cannot be 0")
    typed = [parse_number(each) for each in cells[DASHES].split()]
    dashes = [each for each in typed if each is not None and math.isfinite(each)]
    if len(dashes) != len(typed):
        return None, DASHES, tr("only numbers, with spaces between them")
    if len(dashes) > MOST_DASHES:
        return None, DASHES, tr("AutoCAD reads {count} at most", count=MOST_DASHES)
    if dashes and not any(dashes):
        return None, DASHES, tr("a gap is missing: a negative number")
    angle, x, y, across, along = values
    return PatternLine(math.radians(angle), (x, y), along, across, tuple(dashes)), -1, ""


class _Cells(QStyledItemDelegate):
    """Writes a cell in the table as it is typed, not when it is left, for
    the picture to follow."""

    def createEditor(  # noqa: N802 (Qt's name)
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QWidget:
        editor = QLineEdit(parent)
        editor.setFrame(False)
        editor.textEdited.connect(lambda _text: self.commitData.emit(editor))
        return editor

    def setEditorData(  # noqa: N802 (Qt's name)
        self, editor: QWidget, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        text = str(index.data(Qt.ItemDataRole.EditRole) or "")
        # Its own text back would take the cursor to the end.
        if isinstance(editor, QLineEdit) and editor.text() != text:
            editor.setText(text)

    def setModelData(  # noqa: N802 (Qt's name)
        self,
        editor: QWidget,
        model: QAbstractItemModel,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        if isinstance(editor, QLineEdit):
            model.setData(index, editor.text())


class PatternLinesDialog(QDialog):
    """A new pattern of the user's written by lines, or ``pattern`` changed."""

    def __init__(
        self,
        pattern: HatchPattern | None,
        name: str,
        taken: Iterable[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pattern = pattern
        #: Its families by what their rows write, shorter than they are: a row
        #: left as it was is the family it was.
        self._exact = {row_of(line): line for line in (() if pattern is None else pattern.lines)}
        self.setWindowTitle(
            tr("Make a pattern by lines")
            if pattern is None
            else tr("Modify pattern: {name}", name=pattern.name)
        )
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        about = tr("My pattern") if pattern is None else pattern.description
        self.names = NameFields(name if pattern is None else pattern.name, about, taken, self)
        self.error = error_label(self)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(self.names)
        left.addWidget(self._table_box(), 1)
        left.addWidget(self._help_box())
        body = QHBoxLayout()
        body.setSpacing(18)
        body.addLayout(left, 1)
        body.addLayout(self._picture_column())
        buttons = QDialogButtonBox(self)
        self.go = buttons.addButton(tr("OK"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("Cancel"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.addLayout(body, 1)
        layout.addWidget(buttons)
        self.resize(1160, 740)
        for button in self.findChildren(QPushButton):
            # Enter ends a cell, and is not a button's.
            button.setAutoDefault(False)
        real = False if pattern is None else pattern.real
        self.on_paper.setChecked(real is False)
        self.is_real.setChecked(real is True)
        self.show_rows([FIRST] if pattern is None else [row_of(line) for line in pattern.lines])
        self.names.changed.connect(self._judge)

    # What it is made of.

    def _table_box(self) -> Fieldset:
        box = Fieldset(tr("Families of parallel lines"), self)
        self.table = QTableWidget(0, 8, box)
        self.table.setItemDelegate(_Cells(self.table))
        self.table.setHorizontalHeaderLabels([*column_names(), "", ""])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.AllEditTriggers)
        self.table.setAccessibleName(tr("Families of parallel lines"))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(DASHES, QHeaderView.ResizeMode.Stretch)
        for column in range(DASHES):
            self.table.setColumnWidth(column, 84)
        for column in (COPY, REMOVE):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, 30)
        self.table.itemChanged.connect(self._typed)
        self.table.currentCellChanged.connect(lambda row, *_rest: self._show_hot(row))
        self.table.cellClicked.connect(self._pressed)
        self.table.installEventFilter(self)
        box.add(self.table)
        self.add_button = QPushButton(tr("Add a row"), box)
        self.add_button.clicked.connect(lambda _on=False: self.add_row())
        foot = QHBoxLayout()
        foot.setSpacing(10)
        foot.addWidget(self.add_button)
        foot.addWidget(self.error, 1)
        box.add(foot)
        return box

    def _help_box(self) -> Fieldset:
        box = Fieldset(tr("How it is written"), self)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setColumnStretch(1, 1)
        for row, (what, says) in enumerate(
            (
                (tr("Spacing"), tr("From one line to the next.")),
                (
                    tr("Shift"),
                    tr("How far each line is moved along from the one before, to stagger dashes."),
                ),
                (
                    tr("Dashes"),
                    tr(
                        "With spaces between them: a positive number is a dash, a negative one "
                        "a gap and 0 a dot. None, a whole line. For example: 8 -4 0 -4"
                    ),
                ),
            )
        ):
            text = QLabel(says, box)
            text.setWordWrap(True)
            grid.addWidget(QLabel(what, box), row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(text, row, 1)
        box.add(grid)
        return box

    def _picture_column(self) -> QVBoxLayout:
        self.view = PatternView(self)
        self.view.picture.setAccessibleName(tr("The pattern being made"))
        self.view.setFixedWidth(400)
        sizes = Fieldset(tr("Measures"), self)
        self.on_paper = QRadioButton(tr("On paper"), sizes)
        self.is_real = QRadioButton(tr("Real ones"), sizes)
        self._sizes = QButtonGroup(self)
        for each in (self.on_paper, self.is_real):
            self._sizes.addButton(each)
        sizes.line(self.on_paper, self.is_real)
        starts = Fieldset(tr("Begin with"), self)
        row = QHBoxLayout()
        row.setSpacing(5)
        self.starts: list[QPushButton] = []
        for text, rows in (
            (tr("Lines at 45°"), [FIRST]),
            (tr("Grid"), [("0", *NEXT[1:]), ("90", *NEXT[1:])]),
            (tr("Staggered dashes"), [("0", "0", "0", "4", "6", "8 -4")]),
            (tr("Dots"), [("0", "0", "0", "4", "2", "0 -4")]),
        ):
            button = QPushButton(text, starts)
            button.setStyleSheet("padding: 4px 8px; min-width: 0px;")
            button.clicked.connect(lambda _on=False, rows=rows: self.show_rows(rows))
            self.starts.append(button)
            row.addWidget(button)
        row.addStretch(1)
        starts.add(row)
        column = QVBoxLayout()
        column.setSpacing(8)
        column.addWidget(QLabel(tr("Preview, with the row chosen in orange:"), self))
        column.addWidget(self.view, 1)
        column.addWidget(sizes)
        column.addWidget(starts)
        return column

    # Its rows.

    def rows(self) -> list[tuple[str, ...]]:
        """What the table has written."""
        return [
            tuple(self._cell(row, column) for column in range(DASHES + 1))
            for row in range(self.table.rowCount())
        ]

    def _cell(self, row: int, column: int) -> str:
        item = self.table.item(row, column)
        return "" if item is None else item.text()

    def show_rows(self, rows: Sequence[Sequence[str]]) -> None:
        """Shows ``rows`` in place of those there, the picture as suits them."""
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
            for row in rows:
                self._insert(self.table.rowCount(), row)
            self.table.setCurrentCell(0, ANGLE)
        self.view.picture.show_pattern(self._draft())
        self._refresh()

    def _insert(self, at: int, cells: Sequence[str]) -> None:
        self.table.insertRow(at)
        for column, text in enumerate(cells):
            self.table.setItem(at, column, QTableWidgetItem(text))
        for column, sign, says in (
            (COPY, "⧉", tr("Duplicate the row")),
            (REMOVE, "✕", tr("Remove the row")),
        ):
            item = QTableWidgetItem(sign)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            item.setToolTip(says)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, says)
            self.table.setItem(at, column, item)

    def add_row(self) -> None:
        """One more row, at the end."""
        self._put(self.table.rowCount(), NEXT)

    def duplicate_row(self, row: int) -> None:
        """The same row again, after it."""
        self._put(row + 1, self.rows()[row])

    def _put(self, at: int, cells: Sequence[str]) -> None:
        with QSignalBlocker(self.table):
            self._insert(at, cells)
            self.table.setCurrentCell(at, ANGLE)
        self._refresh()

    def remove_row(self, row: int) -> None:
        """Takes a row away; the last one stays."""
        if self.table.rowCount() < 2:
            return
        with QSignalBlocker(self.table):
            self.table.removeRow(row)
            self.table.setCurrentCell(min(row, self.table.rowCount() - 1), ANGLE)
        self._refresh()

    def _pressed(self, row: int, column: int) -> None:
        if column == COPY:
            self.duplicate_row(row)
        elif column == REMOVE:
            self.remove_row(row)

    def eventFilter(self, watched: object, event: QEvent) -> bool:  # noqa: N802 (Qt's name)
        """Space or Enter on a row's sign does what it says."""
        if (
            watched is self.table
            and event.type() == QEvent.Type.KeyPress
            and self.table.currentColumn() in (COPY, REMOVE)
            and event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter)  # type: ignore[attr-defined]
        ):
            self._pressed(self.table.currentRow(), self.table.currentColumn())
            return True
        return super().eventFilter(watched, event)  # type: ignore[arg-type]

    # What they make.

    def _draft(self) -> HatchPattern:
        """The pattern of the rows that are right."""
        lines = [
            line
            for row in self.rows()
            if (line := self._exact.get(row) or line_of(row)[0]) is not None
        ]
        return HatchPattern("", "", tuple(lines))

    def _typed(self, item: QTableWidgetItem) -> None:
        if item.column() <= DASHES:
            self._refresh()

    def _refresh(self) -> None:
        """Shows what the rows make, and the first thing wrong in them."""
        wrong = ""
        names = column_names()
        ink = QBrush(accent(self.palette()))
        with QSignalBlocker(self.table):
            for row, cells in enumerate(self.rows()):
                _line, bad, why = line_of(cells)
                for column in range(DASHES + 1):
                    item = self.table.item(row, column)
                    if item is None:
                        continue
                    item.setForeground(ink if column == bad else QBrush())
                    item.setToolTip(why if column == bad else "")
                if why and not wrong:
                    wrong = tr(
                        "Row {row}, {column}: {what}.", row=row + 1, column=names[bad], what=why
                    )
        self.table.viewport().update()
        self.error.setText(wrong)
        self.view.picture.follow(self._draft())
        self._show_hot(self.table.currentRow())
        self._judge()

    def _show_hot(self, row: int) -> None:
        rows = self.rows()
        good = [line_of(cells)[0] is not None for cells in rows]
        hot = sum(good[:row]) if 0 <= row < len(rows) and good[row] else None
        self.view.picture.light(hot)

    def _judge(self) -> None:
        self.go.setEnabled(self.names.good() and not self.error.text())

    def pattern(self) -> HatchPattern:
        """The pattern, as the user leaves it."""
        name, description = self.names.values()
        was = self._pattern
        comments = tuple(
            c for c in (() if was is None else was.comments) if c not in (MODEL, DRAFTING)
        )
        if self.is_real.isChecked():
            comments = (*comments, MODEL)
        elif self.on_paper.isChecked():
            comments = (*comments, DRAFTING)
        author = "" if was is None else was.author
        return HatchPattern(name, description, self._draft().lines, author, comments=comments)
