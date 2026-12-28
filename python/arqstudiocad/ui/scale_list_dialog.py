"""The drawing's list of scales (SCALELISTEDIT, ADR 0073 D2): each with its
units of paper and of the drawing and who uses it, one written by its name,
which fills both numbers, and what they really make, said while they are
typed. Its Help, beside it, has how each scale is kept in each unit."""

from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QKeyEvent, QPalette, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, sample_scale, unit_millimetres, usual_scales_in
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import same_scale, unit_names
from arqstudiocad.scale_lists import (
    IMPERIAL_UNITS,
    ScaleListEdit,
    ScaleListError,
    ScaleRow,
    exact_number,
    short_number,
    used_text,
)
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.blocks_panel import units_name
from arqstudiocad.ui.number_format import format_number
from arqstudiocad.ui.scale_unit_dialog import SHORT

#: The table's columns.
NAME, PAPER, DRAWING, USERS, REMOVE = range(5)
#: The units of each family, as the help shows them side by side. A family
#: more is one more here.
FAMILIES = {"metric": (4, 5, 6), "imperial": (1, 2)}


def family_names() -> dict[str, str]:
    return {"metric": tr("Metric"), "imperial": tr("Imperial")}


def _cell(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    return item


def _rows_low(table: QTableWidget) -> None:
    """Rows no taller than they need, and headings over their texts."""
    height = table.fontMetrics().height() + 10
    table.verticalHeader().setMinimumSectionSize(height)
    table.verticalHeader().setDefaultSectionSize(height)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
    )


def _quiet(palette: QPalette) -> QColor:
    """The color of what is chosen, faint, to stand out as a whole column."""
    base, chosen = palette.base().color(), palette.highlight().color()
    return QColor(
        round(0.72 * base.red() + 0.28 * chosen.red()),
        round(0.72 * base.green() + 0.28 * chosen.green()),
        round(0.72 * base.blue() + 0.28 * chosen.blue()),
    )


def _number(text: str) -> float | None:
    """A number above zero, with a point or a comma for its decimals."""
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if 0.0 < value < 1e12 else None


class ScaleHelpDialog(QDialog):
    """How a scale is configured: three steps, and a table that is only read,
    whose headings stay while its rows go up and down."""

    def __init__(self, unit: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scale_help_dialog")
        self.setWindowTitle(tr("Help: How a Scale Is Configured"))
        self.setModal(False)
        self._unit = unit
        steps = QLabel(
            "\n".join(
                (
                    tr("1. Say the unit in Drawing Units, or in the button of the status bar."),
                    tr("2. The usual scales come by themselves, with the units of paper it takes."),
                    tr(
                        "3. If one is missing, write its name, such as 1:15: paper and drawing "
                        "are filled in. Press Add."
                    ),
                )
            )
        )
        steps.setWordWrap(True)
        self.family = Dropdown("scale_help.family")
        for key, name in family_names().items():
            self.family.addItem(name, key)
        choose = QHBoxLayout()
        label = QLabel(tr("Units"))
        label.setBuddy(self.family)
        choose.addWidget(label)
        choose.addWidget(self.family)
        choose.addStretch(1)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.table = QTableWidget()
        self.table.setObjectName("scale_help_table")
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionsClickable(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        _rows_low(self.table)
        buttons = QDialogButtonBox()
        close = buttons.addButton(tr("Close"), QDialogButtonBox.ButtonRole.RejectRole)
        close.setAutoDefault(False)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(steps)
        layout.addLayout(choose)
        layout.addWidget(self.note)
        layout.addWidget(self.table, 1)
        layout.addWidget(buttons)
        self.family.setCurrentIndex(
            self.family.findData("imperial" if unit in IMPERIAL_UNITS else "metric")
        )
        self.family.currentIndexChanged.connect(lambda _index: self._fill())
        self.resize(470, 520)
        self._fill()

    def _fill(self) -> None:
        family = self.family.currentData()
        units = FAMILIES[family]
        names = unit_names()
        paper = tr("inches") if family == "imperial" else "mm"
        own = (
            tr("The unit of this drawing stands out.")
            if self._unit in units
            else tr("This drawing is in: {unit}.", unit=units_name(self._unit))
        )
        each = tr("Each pair is units of paper ({paper}) = units of the drawing.", paper=paper)
        self.note.setText(f"{each} {own}")
        columns = [usual_scales_in(unit) for unit in units]
        self.table.setColumnCount(len(units) + 1)
        for column, title in enumerate([tr("Scale"), *(names[unit] for unit in units)]):
            heading = QTableWidgetItem(title)
            font = heading.font()
            font.setBold(column > 0 and units[column - 1] == self._unit)
            heading.setFont(font)
            self.table.setHorizontalHeaderItem(column, heading)
        self.table.setRowCount(len(columns[0]))
        own_ground = _quiet(self.palette())
        for row, (name, _, _) in enumerate(columns[0]):
            self.table.setItem(row, 0, _cell(name))
            for column, rows in enumerate(columns, 1):
                _, on_paper, drawn = rows[row]
                item = _cell(f"{exact_number(on_paper)} = {exact_number(drawn)}")
                if units[column - 1] == self._unit:
                    item.setBackground(own_ground)
                self.table.setItem(row, column, item)
        self.table.scrollToTop()


class ScaleListDialog(QDialog):
    """Edits the list of scales of ``document``; nothing is written here."""

    def __init__(self, document: CadDocument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("scale_list_dialog")
        self.setWindowTitle(tr("Scales of the Drawing"))
        self._document = document
        self._unit = document.model_unit_code
        self.edited = ScaleListEdit(document)
        #: The scale being changed; None while a new one is written.
        self.changing: ScaleRow | None = None
        #: Its help, once opened.
        self.help: ScaleHelpDialog | None = None
        imperial = self._unit in IMPERIAL_UNITS
        paper = tr("inches") if imperial else "mm"
        unit = SHORT.get(self._unit) or units_name(self._unit).lower()
        self._paper, self._short = paper, unit

        self.header = QLabel(self._header())
        self.header.setWordWrap(True)
        self.help_button = QPushButton(tr("Help"))
        self.help_button.setAutoDefault(False)
        self.help_button.clicked.connect(self.open_help)
        # At the end of what it explains, wherever that ends.
        top = QHBoxLayout()
        top.addWidget(self.header)
        top.addWidget(self.help_button, 0, Qt.AlignmentFlag.AlignTop)
        if self.header.fontMetrics().horizontalAdvance(self.header.text()) < 520:
            self.header.setWordWrap(False)
            top.addStretch(1)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("scale_list_table")
        self.table.setHorizontalHeaderLabels(
            [
                tr("Scale"),
                tr("Paper ({unit})", unit=paper),
                tr("Drawing ({unit})", unit=unit),
                tr("Used by"),
                "",
            ]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionsClickable(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(REMOVE, QHeaderView.ResizeMode.ResizeToContents)
        _rows_low(self.table)
        self.table.itemSelectionChanged.connect(self._row_chosen)

        self.name = QLineEdit()
        self.paper = QLineEdit()
        self.drawing = QLineEdit()
        self.add_button = QPushButton()
        self.add_button.setAutoDefault(False)
        self.add_button.clicked.connect(self.put)
        fields = QGridLayout()
        for column, (text, field) in enumerate(
            (
                (tr("Name"), self.name),
                (tr("Units of paper ({unit})", unit=paper), self.paper),
                (tr("Units of drawing ({unit})", unit=unit), self.drawing),
            )
        ):
            label = QLabel(text)
            label.setBuddy(field)
            fields.addWidget(label, 0, column * 2)
            fields.addWidget(field, 1, column * 2)
            field.textEdited.connect(lambda _text: self._checked())
        fields.addWidget(QLabel("="), 1, 3)
        fields.addWidget(self.add_button, 1, 5)
        self.name.textEdited.connect(self._named)
        #: What the two numbers make.
        self.check = QLabel()
        self.check.setObjectName("scale_check")
        self.check.setWordWrap(True)
        #: What was done last, or why it was not.
        self.said = QLabel(tr("Click a scale to change it."))
        self.said.setObjectName("scale_said")
        self.said.setWordWrap(True)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.usual_button = self.buttons.addButton(
            tr("Back to the Usual Ones"), QDialogButtonBox.ButtonRole.ResetRole
        )
        self.usual_button.setAutoDefault(False)
        self.usual_button.clicked.connect(self.reset)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addLayout(fields)
        layout.addWidget(self.check)
        layout.addWidget(self.said)
        layout.addWidget(self.buttons)
        self.resize(640, 560)
        self._fill()
        self._write("1:15")

    # How it is told

    def _header(self) -> str:
        """The drawing's unit, and how a scale is kept for it."""
        unit = units_name(self._unit).lower()
        measure = exact_number(self.edited.measure)
        if self._unit == 0:
            return tr("This drawing says no units: a scale is kept with its own number.")
        if not self.edited.configured:
            return tr(
                "Drawing in {unit}. Its annotations were sized with {measure} of paper for "
                "each unit, and its scales are kept so: 1:100 as {measure} = 100.",
                unit=unit,
                measure=measure,
            )
        if self._unit in IMPERIAL_UNITS:
            sample = sample_scale(self._unit)
            assert sample is not None
            name, paper, drawn = sample
            return tr(
                "Drawing in {unit}: {scale} is kept as {paper} = {drawing}.",
                unit=unit,
                scale=name,
                paper=exact_number(paper),
                drawing=exact_number(drawn),
            )
        if same_scale(self.edited.measure, 1.0):
            return tr("Drawing in {unit}: a scale is kept with its own number.", unit=unit)
        return tr(
            "Drawing in {unit}: 1 {short} is {measure} mm of paper, so 1:100 is kept as "
            "{measure} = 100.",
            unit=unit,
            short=self._short,
            measure=measure,
        )

    def _shown_name(self, row: ScaleRow) -> str:
        """Its name; and what it is, when it does not say so itself."""
        said = self._document.parse_scale(row.name)
        if said is not None and same_scale(said, row.reduction):
            return row.name
        return f"{row.name}  ({self._document.scale_name(row.reduction)})"

    def _fill(self) -> None:
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(self.edited.rows))
            for at, row in enumerate(self.edited.rows):
                self.table.setItem(at, NAME, _cell(self._shown_name(row)))
                self.table.setItem(at, PAPER, _cell(exact_number(row.paper)))
                self.table.setItem(at, DRAWING, _cell(exact_number(row.drawing)))
                self.table.setItem(at, USERS, _cell(used_text(row)))
                button = QPushButton(tr("Remove"))
                button.setObjectName(f"remove:{row.name}")
                button.setAccessibleName(tr("Remove {name}", name=row.name))
                button.setAutoDefault(False)
                button.setStyleSheet("padding: 0 10px; min-height: 0")
                button.setEnabled(not row.in_use)
                button.clicked.connect(partial(self._remove_row, row))
                self.table.setCellWidget(at, REMOVE, button)
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)

    def _show_row(self, row: ScaleRow) -> None:
        at = next(i for i, each in enumerate(self.edited.rows) if each is row)
        self.table.scrollTo(self.table.model().index(at, NAME))

    # The one written

    def _write(self, name: str) -> None:
        """Leaves the fields for a new scale."""
        self.changing = None
        self.add_button.setText(tr("Add"))
        self.name.setText(name)
        self._named(name)

    def _named(self, name: str) -> None:
        """A name that says a scale fills in both numbers."""
        numbers = self._document.configure_scale(name)
        if numbers is not None and self.changing is None:
            self.paper.setText(format_number(numbers[0]))
            self.drawing.setText(format_number(numbers[1]))
        self._checked()

    def _checked(self) -> None:
        """Says what the two numbers make, and whether the name says so."""
        paper, drawing = _number(self.paper.text()), _number(self.drawing.text())
        if paper is None or drawing is None:
            self._tell(tr("Write both numbers, and what scale they make is said here."), None)
            return
        reduction = self.edited.reduction(paper, drawing)
        scale = self._document.scale_name(reduction)
        text = tr("It is {scale}.", scale=scale)
        length = unit_millimetres(self._unit)
        if length is not None and self.edited.configured:
            foot = self._unit in IMPERIAL_UNITS
            real = (304.8 if foot else 1000.0) / length
            whole = tr("1 foot") if foot else "1 m"
            if not foot and self._unit != 6:
                whole = f"{whole} ({short_number(real)} {self._short})"
            text = tr(
                "{length} measures {size} {unit} on the paper: it is {scale}.",
                length=whole,
                size=short_number(real * paper / drawing),
                unit=self._paper,
                scale=scale,
            )
        name = self.name.text().strip()
        wanted = self._document.parse_scale(name)
        numbers = self._document.configure_scale(name)
        good = wanted is None or numbers is None or same_scale(wanted, reduction)
        if not good and numbers is not None:
            right = f"{exact_number(numbers[0])} = {exact_number(numbers[1])}"
            text = f"{text} {tr('For {name}, write {numbers}.', name=name, numbers=right)}"
        self._tell(text, good)

    def _tell(self, text: str, good: bool | None) -> None:
        dark = self.palette().window().color().lightness() < 128
        inks = {True: "#8fd18f" if dark else "#1e6b1e", False: "#ffb36b" if dark else "#9a4a00"}
        self.check.setText(text)
        self.check.setStyleSheet("" if good is None else f"color: {inks[good]}")
        #: Whether they make what the name says.
        self.good = good

    def put(self) -> None:
        """Adds the scale written, or changes the one chosen."""
        paper, drawing = _number(self.paper.text()), _number(self.drawing.text())
        name = self.name.text()
        old = self.changing
        try:
            numbers = (paper or 0.0, drawing or 0.0)
            row = (
                self.edited.add(name, *numbers)
                if old is None
                else self.edited.change(old, name, *numbers)
            )
        except ScaleListError as error:
            self.said.setText(str(error))
            return
        self._fill()
        self._write("")
        self._show_row(row)
        self.said.setText(
            tr("{name} added.", name=row.name)
            if old is None
            else tr("{name} changed.", name=row.name)
        )

    # The others

    def _row_chosen(self) -> None:
        at = self.table.currentRow()
        if not self.table.selectedItems() or not 0 <= at < len(self.edited.rows):
            return
        self.choose(self.edited.rows[at])

    def choose(self, row: ScaleRow) -> None:
        """Puts ``row`` in the fields, to be changed."""
        if row.in_use:
            self._write("")
            self.said.setText(
                tr(
                    "{name} is in use, by {users}: it stays as it is.",
                    name=row.name,
                    users=used_text(row),
                )
            )
            return
        self.changing = row
        self.add_button.setText(tr("Change"))
        self.name.setText(row.name)
        self.paper.setText(format_number(row.paper))
        self.drawing.setText(format_number(row.drawing))
        self._checked()
        self.said.setText(tr("Changing {name}.", name=row.name))

    def _remove_row(self, row: ScaleRow, _on: bool = False) -> None:
        self.remove(row)

    def remove(self, row: ScaleRow) -> None:
        try:
            self.edited.remove(row)
        except ScaleListError as error:
            self.said.setText(str(error))
            return
        at = self.table.verticalScrollBar().value()
        self._fill()
        self.table.verticalScrollBar().setValue(at)
        if self.changing is row:
            self._write("")
        self.said.setText(tr("{name} removed.", name=row.name))

    def reset(self) -> None:
        """The usual ones again, with those in use."""
        self.edited.reset()
        self._fill()
        self._write("")
        self.said.setText(tr("The list is the usual one again, with the scales in use."))

    # Its help, and the keys

    def open_help(self) -> None:
        """Opens it beside the dialog, or closes it."""
        if self.help is not None and self.help.isVisible():
            self.help.close()
            return
        if self.help is None:
            self.help = ScaleHelpDialog(self._unit, self)
        self.help.show()
        frame, screen = self.frameGeometry(), self.screen().availableGeometry()
        width = self.help.frameGeometry().width()
        # On the right, or on the left where there is more room.
        right = frame.right() + 8
        left = max(screen.left(), frame.left() - width - 8)
        self.help.move(right if right + width <= screen.right() else left, frame.top())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt API)
        fields = (self.name, self.paper, self.drawing)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.focusWidget() in fields:
            self.put()  # Enter in a field adds it; the dialog goes on.
            return
        if event.key() == Qt.Key.Key_Escape and self.help is not None and self.help.isVisible():
            self.help.close()
            return
        if event.key() == Qt.Key.Key_Delete and self.focusWidget() is self.table:
            at = self.table.currentRow()
            if 0 <= at < len(self.edited.rows):
                self.remove(self.edited.rows[at])
            return
        super().keyPressEvent(event)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        self.name.setFocus()
        self.name.selectAll()


def edit_scale_list(document: CadDocument, parent: QWidget | None = None) -> ScaleListEdit | None:
    """The list as it was left; None if it was cancelled."""
    dialog = ScaleListDialog(document, parent)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    return dialog.edited if accepted else None
