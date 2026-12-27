"""The New and Modify Table Style window (TABLESTYLE, ADR 0069 D6), as
AutoCAD's: which way the table goes, its cell styles, and the General, Text
and Borders of the one chosen, beside previews the core draws with the values
as they stand. It looks as its approved mockup, the canvas board
"Estilos-tabla" (``dialog_look``).

It edits a copy of the style (``CadDocument.table_style_settings``); nothing
reaches the drawing until the manager sets it, on OK."""

import math
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import (
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import (
    CadChangeSet,
    CadColor,
    CadDocument,
    CadError,
    CadNumberFormat,
)
from arqstudiocad.i18n import tr
from arqstudiocad.table_styles import (
    BOTTOM,
    DATA,
    FIXED,
    INSIDE_H,
    INSIDE_V,
    LEFT,
    NEW,
    RIGHT,
    SAMPLE_COLUMNS,
    TOP,
    CellStyle,
    StyleBorder,
    TableStyle,
    cell_name,
    copy_cell,
    copy_style,
    free_name,
    is_of_design,
    sample_rows,
)
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.color_choice import ColorChoice
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.dialog_look import (
    Check,
    Choice,
    Fieldset,
    NumberField,
    accent,
    align,
    dialog_sheet,
    small,
)
from arqstudiocad.ui.dimension_style_editor import lineweight_choices, precision_text
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.table_format import format_at, number_formats
from arqstudiocad.ui.table_preview import StylePreview
from arqstudiocad.ui.table_properties import alignment_name

type Report = Callable[[CadChangeSet], object]

#: The previews, in pixels: the table's and the cell style's.
TABLE_SIZE, CELL_SIZE = QSize(350, 400), QSize(350, 76)
#: The cell style's sample: its columns, in heights of the data's text.
CELL_COLUMNS = (9.0, 9.0)
#: The most decimals a number is shown with.
MOST_DECIMALS = 8
#: The list's entry for a format of another program's.
OTHER = -1
#: The labels' column at least, in pixels.
LABELS = 130
#: The angles offered, in degrees.
ANGLES = (0, 90, 180, 270)


@dataclass(frozen=True)
class Edges:
    """A button of the Borders tab: the borders it draws."""

    name: str
    borders: tuple[int, ...]


def edge_buttons() -> tuple[Edges, ...]:
    """The Borders tab's buttons, in AutoCAD's order; the last one takes
    every border away."""
    return (
        Edges(tr("All Borders"), (TOP, INSIDE_H, BOTTOM, LEFT, INSIDE_V, RIGHT)),
        Edges(tr("Outside Borders"), (TOP, BOTTOM, LEFT, RIGHT)),
        Edges(tr("Inside Borders"), (INSIDE_H, INSIDE_V)),
        Edges(tr("Bottom Border"), (BOTTOM,)),
        Edges(tr("Left Border"), (LEFT,)),
        Edges(tr("Top Border"), (TOP,)),
        Edges(tr("Right Border"), (RIGHT,)),
        Edges(tr("No Borders"), ()),
    )


class EdgeButton(QPushButton):
    """A button that shows the borders it draws, in the house orange."""

    def __init__(self, edges: Edges, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.edges = edges
        self.setAutoDefault(False)
        self.setToolTip(edges.name)
        self.setAccessibleName(edges.name)
        small(self, 34, 32)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt's name)
        super().paintEvent(event)
        side = 16.0
        left, top = (self.width() - side) / 2, (self.height() - side) / 2
        corner, middle = QPointF(left, top), side / 2
        lines = {
            TOP: ((0, 0), (side, 0)),
            INSIDE_H: ((0, middle), (side, middle)),
            BOTTOM: ((0, side), (side, side)),
            LEFT: ((0, 0), (0, side)),
            INSIDE_V: ((middle, 0), (middle, side)),
            RIGHT: ((side, 0), (side, side)),
        }
        painter = QPainter(self)
        faint = self.palette().color(QPalette.ColorRole.PlaceholderText)
        # Those it draws last, over the others' ends.
        for edge in sorted(lines, key=lambda each: each in self.edges.borders):
            drawn = edge in self.edges.borders
            pen = QPen(accent(self.palette()) if drawn else faint, 2 if drawn else 1)
            if not drawn:
                pen.setStyle(Qt.PenStyle.DotLine)
            painter.setPen(pen)
            start, end = (corner + QPointF(*point) for point in lines[edge])
            painter.drawLine(start, end)
        painter.end()


class NameDialog(QDialog):
    """Asks for a name no other has and, with ``likes``, which one of those
    the new one starts as."""

    def __init__(
        self,
        title: str,
        name: str,
        taken: list[str],
        likes: list[str] | None = None,
        like: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._taken = {each.casefold() for each in taken}
        self._names = taken
        box = Fieldset("", self)
        self.name = QLineEdit(name, self)
        self.name.setMinimumWidth(240)
        self.name.selectAll()
        self.name.textChanged.connect(lambda _text: self._changed())
        box.field(tr("Name:"), self.name)
        self.like: Dropdown | None = None
        if likes is not None:
            self.like = Choice("table_styles.start_with", self)
            for each in likes:
                self.like.addItem(each)
            self.like.setCurrentText(like)
            self.like.activated.connect(self._started_with)
            box.field(tr("Start With:"), self.like)
        align(self, label_width=0)
        self._proposed = name
        self.error = QLabel(self)
        self.error.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            tr("OK") if likes is None else tr("Continue")
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.addWidget(box)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)
        self._changed()

    def _started_with(self, _index: int) -> None:
        # A name still the proposal follows the one chosen, as AutoCAD's.
        if self.like is not None and self.name.text() == self._proposed:
            copy = tr("Copy of {name}", name=self.like.currentText())
            self._proposed = free_name(copy, self._names)
            self.name.setText(self._proposed)

    def _changed(self) -> None:
        name = self.name.text().strip()
        taken = name.casefold() in self._taken
        self.error.setText(tr("There is already one with that name.") if taken else "")
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(bool(name) and not taken)

    def chosen(self) -> tuple[str, str]:
        """The name typed, and the one to start with."""
        return self.name.text().strip(), "" if self.like is None else self.like.currentText()


def ask_name(
    title: str,
    name: str,
    taken: list[str],
    likes: list[str] | None = None,
    like: str = "",
    parent: QWidget | None = None,
) -> tuple[str, str] | None:
    """What :class:`NameDialog` was given on OK; None if it was cancelled."""
    dialog = NameDialog(title, name, taken, likes, like, parent)
    return dialog.chosen() if dialog.exec() == QDialog.DialogCode.Accepted else None


class TableStyleEditor(QDialog):
    """Edits ``settings``, those of table style ``name`` or of the one a new
    one starts as; :meth:`values` is what OK sets. ``uses``: how many tables
    are in it. The Text Styles opened from it change the drawing at once,
    through ``report``."""

    def __init__(
        self,
        document: CadDocument,
        name: str,
        settings: TableStyle,
        title: str,
        report: Report,
        uses: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("table_style_editor")
        self._document = document
        self._name = name
        self._style = copy_style(settings)
        self._report = report
        #: The cell style chosen, by its place in the style.
        self._at = next(i for i, c in enumerate(self._style["cells"]) if c["id"] == DATA)
        #: What updates each field from the cell style chosen.
        self._shows: list[Callable[[], None]] = []
        #: The fields that cannot be what they say, by what is wrong.
        self._wrong: dict[QLineEdit, str] = {}
        shown = (b for b in self.cell()["borders"] if b["shown"])
        #: What the borders pressed are given.
        self._pen: StyleBorder = next(shown, self.cell()["borders"][TOP]).copy()
        self._gap = self._pen["double"] or self._usual_gap()
        self.setWindowTitle(title)
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))

        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(self._direction_box())
        left.addWidget(QLabel(tr("Table preview"), self))
        self.preview = StylePreview(TABLE_SIZE, self)
        self.preview.setAccessibleName(tr("Table preview"))
        self.preview.row_clicked.connect(self._pick_row)
        left.addWidget(self.preview)
        note = QLabel(
            tr(
                "The orange bar marks the rows in the cell style. A click on "
                "another row opens its own."
            ),
            self,
        )
        note.setWordWrap(True)
        note.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        left.addWidget(note)
        left.addStretch(1)

        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.pages = QStackedWidget(self)
        for label, page in (
            (tr("General"), self._general_page()),
            (tr("Text"), self._text_page()),
            (tr("Borders"), self._borders_page()),
        ):
            self.tabs.addTab(label)
            self.pages.addWidget(page)
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        for keys, by in ((QKeySequence.StandardKey.NextChild, 1), ("Ctrl+Shift+Tab", -1)):
            QShortcut(QKeySequence(keys), self, lambda by=by: self._turn_page(by))
        self.cell_preview = StylePreview(CELL_SIZE, self)
        self.cell_preview.setAccessibleName(tr("Cell style preview"))
        right = QVBoxLayout()
        right.setSpacing(8)
        right.addWidget(self._cells_box())
        right.addWidget(self.tabs, 0, Qt.AlignmentFlag.AlignLeft)
        right.addWidget(self.pages)
        right.addStretch(1)
        right.addWidget(QLabel(tr("Cell style preview"), self))
        right.addWidget(self.cell_preview)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addLayout(left)
        body.addLayout(right, 1)
        self._hint = ""
        if uses:
            self._hint = (
                tr("OK updates the table in this style, in one undo step.")
                if uses == 1
                else tr(
                    "OK updates the {count} tables in this style, in one undo step.", count=uses
                )
            )
        self.says = QLabel(self)
        self.says.setWordWrap(True)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        foot = QHBoxLayout()
        foot.setSpacing(12)
        foot.addWidget(self.says, 1)
        foot.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(12)
        layout.addLayout(body, 1)
        layout.addLayout(foot)
        self._show_cell()
        align(self, label_width=LABELS)

    # What it edits.

    def values(self) -> TableStyle:
        """The style as the fields stand."""
        return copy_style(self._style)

    def cell(self) -> CellStyle:
        """The cell style chosen."""
        return self._style["cells"][self._at]

    def choose(self, at: int) -> None:
        """Opens the cell style at ``at``."""
        self._at = at
        self._show_cell()

    def _usual_gap(self) -> float:
        """How far apart a double line's two are until it is said: a quarter
        of the data's text."""
        data = next(cell for cell in self._style["cells"] if cell["id"] == DATA)
        return float(f"{data['height'] / 4:.3g}")

    def _show_cell(self) -> None:
        self.cells.clear()
        for cell in self._style["cells"]:
            self.cells.addItem(cell_name(cell))
        self.cells.setCurrentIndex(self._at)
        cell = self.cell()
        own = cell["id"] not in FIXED and not is_of_design(cell, self._style)
        self.rename_cell_button.setEnabled(own)
        self.delete_cell_button.setEnabled(own)
        for show in self._shows:
            show()
        self._changed()

    def _changed(self) -> None:
        """The previews follow, and whether OK would do."""
        says = next(iter(self._wrong.values()), "")
        rows = sample_rows(self._style, self._at)
        marked = [at for at, (cell, _texts) in enumerate(rows) if cell == self._at]
        sample = self._document.table_style_sample
        try:
            self.preview.show_style(sample(self._name, SAMPLE_COLUMNS, rows, self._style), marked)
            one = [(self._at, ["AaBb", "12.50"])]
            self.cell_preview.show_style(sample(self._name, CELL_COLUMNS, one, self._style))
        except CadError as error:
            says = says or str(error)
        wrong = bool(says)
        self.says.setText(says or self._hint)
        ink = QPalette(self.palette())
        muted = ink.color(QPalette.ColorRole.PlaceholderText)
        ink.setColor(QPalette.ColorRole.WindowText, accent(self.palette()) if wrong else muted)
        self.says.setPalette(ink)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(not wrong)

    def _pick_row(self, row: int) -> None:
        rows = sample_rows(self._style, self._at)
        self.choose(rows[row][0])

    def _turn_page(self, by: int) -> None:
        self.tabs.setCurrentIndex((self.tabs.currentIndex() + by) % self.tabs.count())

    # Its cell styles.

    def _direction_box(self) -> Fieldset:
        box = Fieldset(tr("General"), self)
        self.direction = Choice("table_style.direction", box)
        self.direction.addItem(tr("Downwards"), False)
        self.direction.addItem(tr("Upwards"), True)
        self.direction.setCurrentIndex(int(self._style["up"]))
        self.direction.activated.connect(self._set_direction)
        box.field(tr("Table direction:"), self.direction)
        return box

    def _set_direction(self, index: int) -> None:
        self._style["up"] = bool(index)
        self._changed()

    def _cells_box(self) -> Fieldset:
        box = Fieldset(tr("Cell styles"), self)
        self.cells = Choice("table_style.cell_style", box)
        self.cells.setAccessibleName(tr("Cell style"))
        self.cells.activated.connect(self.choose)
        self.new_cell_button = QPushButton(tr("New…"), box)
        self.rename_cell_button = QPushButton(tr("Rename…"), box)
        self.delete_cell_button = QPushButton(tr("Delete"), box)
        for button, run in (
            (self.new_cell_button, self.new_cell),
            (self.rename_cell_button, self.rename_cell),
            (self.delete_cell_button, self.delete_cell),
        ):
            button.setAutoDefault(False)
            button.clicked.connect(run)
        box.add(self.cells)
        row = QHBoxLayout()
        row.setSpacing(6)
        for button in (self.new_cell_button, self.rename_cell_button, self.delete_cell_button):
            button.setStyleSheet("QPushButton { padding: 6px 8px; }")
            row.addWidget(button, len(button.text()))
        box.add(row)
        return box

    def ask(
        self,
        title: str,
        name: str,
        taken: list[str],
        likes: list[str] | None = None,
        like: str = "",
    ) -> tuple[str, str] | None:
        """:func:`ask_name`; replaced in tests."""
        return ask_name(title, name, taken, likes, like, self)

    def _names(self, but: int | None = None) -> list[str]:
        """What no cell style may be named: the others, as they are shown
        and as the drawing keeps them."""
        others = [cell for at, cell in enumerate(self._style["cells"]) if at != but]
        return [cell_name(cell) for cell in others] + [cell["name"] for cell in others]

    def new_cell(self) -> None:
        """A new cell style, as the one chosen to start with."""
        likes = [cell_name(cell) for cell in self._style["cells"]]
        like = likes[self._at]
        name = free_name(tr("Copy of {name}", name=like), self._names())
        chosen = self.ask(tr("Create New Cell Style"), name, self._names(), likes, like)
        if chosen is None:
            return
        name, like = chosen
        cell = copy_cell(self._style["cells"][likes.index(like)])
        cell["id"], cell["name"] = NEW, name
        self._style["cells"].append(cell)
        self.choose(len(self._style["cells"]) - 1)

    def rename_cell(self) -> None:
        """Another name for the cell style chosen, one of the user's."""
        cell = self.cell()
        chosen = self.ask(tr("Rename Cell Style"), cell["name"], self._names(self._at))
        if chosen is not None:
            cell["name"] = chosen[0]
            self._show_cell()

    def delete_cell(self) -> None:
        """Takes away the cell style chosen, one of the user's: the cells in
        it take their row's."""
        del self._style["cells"][self._at]
        self._at = next(i for i, c in enumerate(self._style["cells"]) if c["id"] == DATA)
        self._show_cell()

    # Fields, each kept in step with the cell style chosen.

    def _number(
        self, name: str, zero: bool, get: Callable[[], float], put: Callable[[float], None]
    ) -> NumberField:
        """A number of the cell style: ``name`` says which when it cannot
        be."""
        box = NumberField(0.0, zero, self)
        field = box.lineEdit()
        field.setAccessibleName(name)

        def show() -> None:
            field.setText(format_number(get()))
            self._mark(field, "")

        def edited(text: str) -> None:
            value = parse_number(text)
            good = value is not None and (value > 0 or (zero and value == 0))
            if good and value is not None:
                put(value)
                self._mark(field, "")
            elif zero:
                self._mark(field, tr("{name}: a number not less than 0.", name=name))
            else:
                self._mark(field, tr("{name}: a number greater than 0.", name=name))
            self._changed()

        field.textEdited.connect(edited)
        self._shows.append(show)
        return box

    def _mark(self, field: QLineEdit, wrong: str) -> None:
        self._wrong.pop(field, None)
        if wrong:
            self._wrong[field] = wrong

    def _color(
        self,
        name: str,
        shown: Callable[[], CadColor | None],
        put: Callable[[CadColor | None], None],
        without: str = "",
    ) -> ColorChoice:
        combo = ColorChoice(
            "table_style.color", lambda now: self.pick_color(now), without, parent=self
        )
        combo.setAccessibleName(name)

        def chosen(color: CadColor | None) -> None:
            put(color)
            self._changed()

        combo.chosen.connect(chosen)
        self._shows.append(lambda: combo.show_color(shown()))
        return combo

    def pick_color(self, current: CadColor) -> CadColor | None:
        """A color from the color picker, None if cancelled; replaced in
        tests."""
        picker = ColorPickerDialog(current, document=self._document, parent=self)
        if picker.exec() != ColorPickerDialog.DialogCode.Accepted:
            return None
        return picker.selected_color()

    def _page(self, *parts: QWidget) -> QWidget:
        page = QWidget(self)
        column = QVBoxLayout(page)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        for part in parts:
            column.addWidget(part)
        column.addStretch(1)
        return page

    # General.

    def _general_page(self) -> QWidget:
        box = Fieldset(tr("Properties"), self)
        self.fill = self._color(
            tr("Fill color"),
            lambda: self.cell()["fill"],
            lambda color: self.cell().__setitem__("fill", color),
            tr("None"),
        )
        box.field(tr("Fill color:"), self.fill)
        self.alignment = Choice("table_style.alignment", box)
        for each in range(1, 10):
            self.alignment.addItem(alignment_name(each), each)
        self.alignment.activated.connect(self._set_alignment)
        self._shows.append(lambda: self.alignment.setCurrentIndex(self.cell()["alignment"] - 1))
        box.field(tr("Alignment:"), self.alignment)
        self.format = Choice("table_style.format", box)
        self.format.activated.connect(self._set_format)
        box.field(tr("Format:"), self.format)
        self.decimals = Choice("table_style.decimals", box)
        for each in range(MOST_DECIMALS + 1):
            self.decimals.addItem(precision_text(each), each)
        self.decimals.activated.connect(self._set_decimals)
        box.field(tr("Precision:"), self.decimals)
        self._shows.append(self._show_format)
        self.type = Choice("table_style.type", box)
        self.type.addItem(tr("Data"), True)
        self.type.addItem(tr("Labels"), False)
        self.type.activated.connect(self._set_type)
        self._shows.append(lambda: self.type.setCurrentIndex(0 if self.cell()["data"] else 1))
        box.field(tr("Type:"), self.type)

        margins = Fieldset(tr("Margins"), self)
        self.across = self._number(
            tr("Horizontal margin"),
            True,
            lambda: self.cell()["across"],
            lambda value: self.cell().__setitem__("across", value),
        )
        self.up = self._number(
            tr("Vertical margin"),
            True,
            lambda: self.cell()["up"],
            lambda value: self.cell().__setitem__("up", value),
        )
        margins.field(tr("Horizontal:"), self.across)
        margins.field(tr("Vertical:"), self.up)

        self.merge = Check(tr("Merge cells on row/column creation"), self)
        self.merge.clicked.connect(self._set_merge)
        self._shows.append(lambda: self.merge.setChecked(self.cell()["merge"]))
        return self._page(box, margins, self.merge)

    def _set_alignment(self, index: int) -> None:
        self.cell()["alignment"] = index + 1
        self._changed()

    def _show_format(self) -> None:
        cell = self.cell()
        number = cell["format"]
        at = OTHER if cell["foreign_format"] and number is None else format_at(number)
        self.format.clear()
        for name, _format in number_formats():
            self.format.addItem(name)
        if at == OTHER:
            self.format.addItem(tr("Custom"))
            at = self.format.count() - 1
        self.format.setCurrentIndex(at)
        self.decimals.setEnabled(number is not None)
        self.decimals.setCurrentIndex(0 if number is None else number.decimals)

    def _set_format(self, index: int) -> None:
        offered = number_formats()
        if index < len(offered):  # Custom is what it already has
            cell = self.cell()
            cell["format"], cell["foreign_format"] = offered[index][1], False
        self._show_format()
        self._changed()

    def _set_decimals(self, index: int) -> None:
        now = self.cell()["format"]
        if now is not None:
            self.cell()["format"] = CadNumberFormat(
                now.kind, index, now.thousands, now.before, now.after
            )
        self._changed()

    def _set_type(self, index: int) -> None:
        self.cell()["data"] = index == 0
        self._changed()

    def _set_merge(self, on: bool) -> None:
        self.cell()["merge"] = on
        self._changed()

    # Text.

    def _text_page(self) -> QWidget:
        box = Fieldset(tr("Properties"), self)
        self.text_style = Choice("table_style.text_style", box)
        self.text_style.activated.connect(self._set_text_style)
        self.text_styles_button = QPushButton("…", box)
        small(self.text_styles_button, 30, 26)
        self.text_styles_button.setAutoDefault(False)
        self.text_styles_button.setToolTip(tr("Text Styles"))
        self.text_styles_button.setAccessibleName(tr("Text Styles"))
        self.text_styles_button.clicked.connect(self._open_text_styles)
        box.field(tr("Text style:"), self.text_style, self.text_styles_button)
        self.height_field = self._number(
            tr("Text height"),
            False,
            self._shown_height,
            lambda value: self.cell().__setitem__("height", value),
        )
        self._shows.append(self._show_text_style)
        box.field(tr("Text height:"), self.height_field)
        self.text_color = self._color(
            tr("Text color"),
            lambda: self.cell()["color"],
            lambda color: self.cell().__setitem__("color", color or CadColor.by_block()),
        )
        box.field(tr("Text color:"), self.text_color)
        self.angle = Choice("table_style.angle", box)
        self.angle.activated.connect(self._set_angle)
        self._shows.append(self._show_angle)
        box.field(tr("Text angle:"), self.angle)
        return self._page(box)

    def _fixed_height(self) -> float:
        """The height the text style gives every text; 0, none."""
        style = self._document.text_style(self.cell()["text_style"])
        return 0.0 if style is None else style.height

    def _shown_height(self) -> float:
        return self._fixed_height() or self.cell()["height"]

    def _show_text_style(self) -> None:
        now = self.cell()["text_style"]
        names = self._document.text_styles()
        self.text_style.clear()
        for name in names if now in names else [now, *names]:
            self.text_style.addItem(name)
        self.text_style.setCurrentText(now)
        fixed = self._fixed_height()
        self.height_field.setEnabled(not fixed)
        self.height_field.setToolTip(
            tr("Text height, set by the style {name}", name=now) if fixed else ""
        )

    def _set_text_style(self, _index: int) -> None:
        self.cell()["text_style"] = self.text_style.currentText()
        self._show_cell()

    def open_text_styles(self) -> None:
        """The Text Styles dialog; replaced in tests."""
        from arqstudiocad.ui.text_styles_dialog import TextStylesDialog

        TextStylesDialog(self._document, self._report, self).exec()

    def _open_text_styles(self) -> None:
        before = self._document.text_styles()
        self.open_text_styles()
        names = self._document.text_styles()
        gone = [name for name in before if name not in names]
        new = [name for name in names if name not in before]
        for cell in self._style["cells"]:
            if cell["text_style"] in gone:
                # Renamed there, or deleted: no style of the drawing's uses it.
                one = len(gone) == 1 == len(new)
                cell["text_style"] = new[0] if one else self._document.current_text_style()
        self._show_cell()

    def _show_angle(self) -> None:
        now = math.degrees(self.cell()["turn"]) % 360
        self.angle.clear()
        for each in ANGLES:
            self.angle.addItem(f"{each}°", float(each))
        near = [at for at, each in enumerate(ANGLES) if abs(each - now) < 1e-6]
        if not near:
            self.angle.addItem(f"{format_number(round(now, 6))}°", now)
        self.angle.setCurrentIndex(near[0] if near else self.angle.count() - 1)

    def _set_angle(self, index: int) -> None:
        self.cell()["turn"] = math.radians(self.angle.itemData(index))
        self._changed()

    # Borders.

    def _borders_page(self) -> QWidget:
        box = Fieldset(tr("Properties"), self)
        self.weight = Choice("table_style.lineweight", box)
        for name, value in lineweight_choices():
            self.weight.addItem(name, value)
        found = self.weight.findData(self._pen["weight"])
        self.weight.setCurrentIndex(max(0, found))
        box.field(tr("Lineweight:"), self.weight)
        self.linetype = Choice("table_style.linetype", box)
        self.linetype.addItem(tr("ByBlock"), "ByBlock")
        self.linetype.addItem(tr("ByLayer"), "ByLayer")
        for name in self._document.get_linetypes():
            self.linetype.addItem(name, name)
        self.linetype.setCurrentIndex(max(0, self.linetype.findData(self._pen["linetype"])))
        box.field(tr("Linetype:"), self.linetype)
        self.border_color = ColorChoice(
            "table_style.color", lambda now: self.pick_color(now), parent=self
        )
        self.border_color.setAccessibleName(tr("Border color"))
        self.border_color.show_color(self._pen["color"])
        box.field(tr("Color:"), self.border_color)
        self.double = Check(tr("Double line"), self)
        self.double.setChecked(self._pen["double"] is not None)
        self.gap = self._number(
            tr("Spacing"), False, lambda: self._gap, lambda value: setattr(self, "_gap", value)
        )
        self.gap.setEnabled(self.double.isChecked())
        self.double.toggled.connect(self._set_double)
        gap = QLabel(tr("Spacing:"), box)
        gap.setBuddy(self.gap)
        box.line(self.double, gap, self.gap)
        note = QLabel(tr("Choose the properties and press the borders to apply them to:"), box)
        note.setWordWrap(True)
        box.add(note)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.edge_buttons = [EdgeButton(edges, box) for edges in edge_buttons()]
        for button in self.edge_buttons:
            button.clicked.connect(lambda _on=False, edges=button.edges: self.draw(edges))
            row.addWidget(button)
        row.addStretch(1)
        box.add(row)
        return self._page(box)

    def _set_double(self, on: bool) -> None:
        self.gap.setEnabled(on)
        self.gap.lineEdit().setText(format_number(self._gap))
        self._mark(self.gap.lineEdit(), "")
        self._changed()

    def pen(self) -> StyleBorder:
        """What a border pressed is given."""
        return {
            "shown": True,
            "weight": self.weight.currentData(),
            "linetype": self.linetype.currentData(),
            "color": self.border_color.color() or CadColor.by_block(),
            "double": self._gap if self.double.isChecked() else None,
        }

    def draw(self, edges: Edges) -> None:
        """Gives the borders of ``edges`` the properties chosen; those of
        No Borders, which has none, are no longer drawn."""
        borders = self.cell()["borders"]
        for border in edges.borders:
            borders[border] = self.pen()
        if not edges.borders:
            for each in borders:
                each["shown"] = False
        self._changed()


__all__ = ["NameDialog", "Report", "TableStyleEditor", "ask_name", "edge_buttons"]
