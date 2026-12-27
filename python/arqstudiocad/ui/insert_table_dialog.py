"""The Insert Table dialog (TABLE, ADR 0069 D3, delivery 3b), as AutoCAD's:
the table style, the insertion by a point or a window, the columns and rows
with their sizes, and each row's cell style. With a window, one of each pair
is given and the window decides the other, Auto. Or a table made from the
drawing's blocks, by a template (D9): it has its own columns and rows. Its
design can be one of the predefined ones (D6), made from the table style
chosen on OK, and its rows can be numbered and added up. Or a table with the
cells of an Excel or a CSV file (D8), which gives it its columns, as wide as
they are there in proportion, and its data rows.

At its right the table as it will be, in proportion and drawn by the core's
generator, follows each change (the maintainer's choice, 2026-12-23;
AutoCAD's shows only the style). It looks as its approved mockup, the canvas
board "Tabla-insertar" (``dialog_look``). A gear beside the table style opens
the Table Style Manager, and one beside "From the blocks", Configure Block
Table. What comes with later deliveries is not shown."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, Slot
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.block_table_setup import OwnTemplates
from arqstudiocad.budget_export import ExcelUnavailableError
from arqstudiocad.core import CadBlockTable, CadChangeSet, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.table_designs import Design, Kept, LookOptions, TableLook
from arqstudiocad.table_files import read_table
from arqstudiocad.tables import (
    MOST_CELLS,
    MOST_COLUMNS,
    MOST_ROWS,
    RowKind,
    RowKinds,
    TableDialogState,
    TableFile,
)
from arqstudiocad.ui.block_table_dialog import (
    OWN,
    configure_block_table,
    fill_templates,
    template_config,
)
from arqstudiocad.ui.command_icons import group_settings_icon
from arqstudiocad.ui.dialog_look import (
    Check,
    Choice,
    Fieldset,
    NumberField,
    accent,
    dialog_sheet,
    small,
)
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.table_design import DesignGallery
from arqstudiocad.ui.table_preview import TablePreview
from arqstudiocad.ui.theme import Theme

#: Widths in pixels: the style and insertion column at least, the columns
#: and rows one at least, a number, its unit, a cell style.
LEFT, MIDDLE, NUMBER, UNIT, KIND = 246, 286, 82, 50, 142
#: Heights in pixels of the designs and of the preview under them, and the
#: gap between two designs.
DESIGNS, PREVIEW, ACROSS = 136, 260, 12
#: A table has these rows over its data ones, as AutoCAD counts them.
LABEL_ROWS = 2


def kind_name(kind: RowKind) -> str:
    """A cell style as the interface names it."""
    names = {"title": tr("Title"), "header": tr("Header"), "data": tr("Data")}
    return names[kind]


class CountField(NumberField):
    """A whole number from 1 to ``most``, changed one by one."""

    def __init__(self, most: int, parent: QWidget | None = None) -> None:
        super().__init__(least=1, zero=False, parent=parent)
        self.most = most

    def _stepped(self, up: bool) -> float | None:
        value = parse_number(self.lineEdit().text())
        if value is None:
            return None
        stepped = float(min(self.most, max(1, round(value) + (1 if up else -1))))
        return None if stepped == value else stepped


class SizeRow:
    """A row of Columns and Rows: its label, its number and, with a window,
    the button that gives it, or Auto."""

    def __init__(
        self, box: Fieldset, name: str, field: NumberField, unit: str = "", short: str = ""
    ) -> None:
        self.name = name
        #: Its name beside the button, where there is less room.
        self.short = short or name
        self.field = field
        self.give = QRadioButton(box)
        self.give.setAccessibleName(tr("Give: {name}", name=name))
        self.give.setToolTip(tr("Gives this one; the window decides the other."))
        self.label = QLabel(tr("{name}:", name=name), box)
        self.label.setBuddy(field)
        self.auto = QLineEdit(box)
        self.auto.setPlaceholderText(tr("Auto"))  # greyed: nothing to type
        self.auto.setEnabled(False)
        self.auto.setAccessibleName(name)
        field.setAccessibleName(name)
        for widget in (field, self.auto):
            widget.setFixedSize(NUMBER, max(24, field.fontMetrics().height() + 9))
        after = QLabel(unit, box)
        after.setMinimumWidth(UNIT)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.give)
        row.addWidget(self.label, 1)
        row.addWidget(field)
        row.addWidget(self.auto)
        row.addWidget(after)
        box.add(row)

    def show_as(self, window: bool, given: bool, file: bool = False, count: int = 0) -> None:
        """With a window, its button, and Auto unless it is ``given``. Of a
        table made from a ``file`` nothing is chosen: ``count`` is what the
        file gives, 0 for what it does not."""
        self.give.setVisible(window and not file)
        self.label.setText(tr("{name}:", name=self.short if window else self.name))
        given = given and not file
        self.field.setVisible(not count and (given or not window))
        self.auto.setVisible(bool(count) or (window and not given))
        self.auto.setText(format_number(count) if count else "")

    def value(self) -> float | None:
        """Its number, None for one it cannot be."""
        value = parse_number(self.field.lineEdit().text())
        if value is None or value <= 0:
            return None
        if isinstance(self.field, CountField) and not (
            value.is_integer() and value <= self.field.most
        ):
            return None
        return value

    def error(self) -> str:
        """What is wrong with a number that cannot be."""
        if isinstance(self.field, CountField):
            most = self.field.most
            return tr("{name}: a whole number from 1 to {most}.", name=self.name, most=most)
        return tr("{name}: a number greater than 0.", name=self.name)


class InsertTableDialog(QDialog):
    """TABLE's dialog over ``document``, filled from ``state``."""

    def __init__(
        self,
        document: CadDocument,
        state: TableDialogState,
        parent: QWidget | None = None,
        own: OwnTemplates | None = None,
        report: Callable[[CadChangeSet], object] = lambda _changes: None,
        kept: Sequence[Kept] = (),
    ) -> None:
        super().__init__(parent)
        self.setObjectName("insert_table_dialog")
        self._report = report
        self.setWindowTitle(tr("Insert Table"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document = document
        self._own = own if own is not None else OwnTemplates()
        # What the preview shows: the fields' values, the last good one of
        # a field that cannot be what it says.
        self._state = state
        self._kept = kept
        self._look = self._look_of(state.style)
        #: The file chosen, whatever the table is made from now, and what is
        #: wrong with the one asked for after it.
        self.file, self.file_error = state.file, ""
        # The width and the rows' cell styles of one made from a file, and of
        # any other, for when it is chosen again.
        now = (state.column_width, state.row_kinds)
        self._kept_sizes: dict[bool, tuple[float, RowKinds]] = {False: now, True: now}

        columns = QHBoxLayout()
        columns.setSpacing(10)
        for boxes, least in (
            (
                (
                    self._style_box(),
                    self._source_box(),
                    self._insertion_box(),
                    self._look_box(),
                ),
                LEFT,
            ),
            ((self._sizes_box(), self._kinds_box()), MIDDLE),
        ):
            column = QVBoxLayout()
            column.setSpacing(12)
            column.addStrut(least)
            for box in boxes:
                column.addWidget(box)
            column.addStretch(1)
            columns.addLayout(column)
        columns.addLayout(self._preview_column(), 1)

        self.error = QLabel(self)
        self.error.setObjectName("insert_table_error")
        ink = QPalette(self.error.palette())
        ink.setColor(QPalette.ColorRole.WindowText, accent(self.palette()))
        self.error.setPalette(ink)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        foot = QHBoxLayout()
        foot.addWidget(self.error, 1)
        foot.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)
        layout.addLayout(columns, 1)
        layout.addLayout(foot)
        self._changed()
        if state.from_blocks:
            self.template.setFocus()
        else:
            self.columns.field.setFocus()
            self.columns.field.selectAll()

    # Its groups.

    def _style_box(self) -> Fieldset:
        box = Fieldset(tr("Table style"), self)
        self.style_list = Choice("table.style", box)
        self.style_list.setAccessibleName(tr("Table style"))
        self._list_styles()
        self.style_list.activated.connect(self._pick_style)
        self.manage_styles = self._gear(box, "manage_table_styles", tr("Table Style Manager"))
        self.manage_styles.clicked.connect(self._manage_styles)
        line = QHBoxLayout()
        line.setSpacing(6)
        line.addWidget(self.style_list, 1)
        line.addWidget(self.manage_styles)
        box.add(line)
        return box

    def _list_styles(self) -> None:
        """The drawing's table styles, the one chosen too when it has none: it
        is made then. A design to be made on OK is the first one."""
        state, names = self._state, self._document.table_styles()
        self.style_list.clear()
        if state.design is not None:
            self.style_list.addItem(state.design_name, state.design)
        for name in names if state.style in names else [state.style, *names]:
            self.style_list.addItem(name)
        chosen = 0 if state.design is not None else self.style_list.findText(state.style)
        self.style_list.setCurrentIndex(chosen)

    def _look_of(self, style: str) -> TableLook:
        """Which design ``style`` is; none for one not made yet."""
        try:
            return self._document.table_style_look(style)
        except CadError:
            return {"design": None, "base": None, "options": None}

    def _gear(self, box: QWidget, name: str, opens: str) -> QPushButton:
        """A small gear that ``opens`` a window."""
        gear = QPushButton(box)
        theme: Theme = "dark" if self.palette().window().color().lightness() < 128 else "light"
        gear.setIcon(group_settings_icon(theme))
        gear.setIconSize(QSize(16, 16))
        gear.setObjectName(name)
        small(gear, 30, 26)
        gear.setAutoDefault(False)
        gear.setAccessibleName(opens)
        gear.setToolTip(opens)
        return gear

    def _source_box(self) -> Fieldset:
        box = Fieldset(tr("Insert options"), self)
        self.empty = QRadioButton(tr("Start from an empty table"), box)
        self.from_blocks = QRadioButton(tr("From the blocks"), box)
        self.from_blocks.setToolTip(
            tr(
                "A row for each block placed in model space, with its picture, its "
                "data and its quantity. It follows them as they change."
            )
        )
        self.from_file = QRadioButton(tr("From Excel or CSV\u2026"), box)
        self.from_file.setToolTip(
            tr("A copy of the cells of a file: their values, those merged and their widths.")
        )
        self._source = QButtonGroup(self)
        state = self._state
        for button, on in (
            (self.empty, state.file is None and not state.from_blocks),
            (self.from_file, state.file is not None),
            (self.from_blocks, state.from_blocks),
        ):
            self._source.addButton(button)
            button.setChecked(on)
            button.toggled.connect(lambda on: self._changed() if on else None)
        self.from_file.clicked.connect(self._ask_for_file)
        self.configure = self._gear(box, "configure_block_table", tr("Configure Block Table"))
        self.configure.setToolTip(tr("Configure Block Table: fields, rows and pictures"))
        self.configure.clicked.connect(self._configure)
        box.line(self.empty)
        box.line(self.from_file)
        self._file_rows(box)
        line = QHBoxLayout()
        line.setSpacing(6)
        line.addWidget(self.from_blocks, 1)
        line.addWidget(self.configure)
        box.add(line)
        self.template = Choice("table.template", box)
        self.template.setAccessibleName(tr("Template"))
        fill_templates(self.template, self._own, self._state.template)
        self.template.activated.connect(lambda _index: self._pick_template())
        self.template_label = QLabel(tr("{name}:", name=tr("Template")), box)
        self.template_label.setBuddy(self.template)
        row = QHBoxLayout()
        row.setContentsMargins(23, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.template_label)
        row.addWidget(self.template, 1)
        box.add(row)
        return box

    def _file_rows(self, box: Fieldset) -> None:
        """The file's name with a button for another one, its sheet and its
        cells."""
        self.file_name = QLabel(box)
        self.file_name.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.other_file = QPushButton("\u2026", box)
        self.other_file.setObjectName("choose_table_file")
        small(self.other_file, 30, 26)
        self.other_file.setAutoDefault(False)
        self.other_file.setAccessibleName(tr("Choose another file"))
        self.other_file.setToolTip(tr("Choose another file"))
        self.other_file.clicked.connect(self._choose_file)
        self.sheet = Choice("table.sheet", box)
        self.sheet.setAccessibleName(tr("Sheet"))
        self.sheet.activated.connect(lambda _index: self._pick_cells(""))
        self.sheet_label = QLabel(tr("{name}:", name=tr("Sheet")), box)
        self.sheet_label.setBuddy(self.sheet)
        self.range = QLineEdit(box)
        self.range.setAccessibleName(tr("Cells"))
        self.range.setPlaceholderText(tr("All of them"))
        self.range.setToolTip(tr("Which cells of the sheet, as B2:F20."))
        self.range.setFixedHeight(max(24, self.range.fontMetrics().height() + 9))
        self.range.editingFinished.connect(lambda: self._pick_cells(self.range.text()))
        self.range_label = QLabel(tr("{name}:", name=tr("Cells")), box)
        self.range_label.setBuddy(self.range)
        labels = (self.sheet_label, self.range_label)
        wide = max(label.sizeHint().width() for label in labels)
        rows: list[tuple[QWidget, QWidget]] = [
            (self.file_name, self.other_file),
            (self.sheet_label, self.sheet),
            (self.range_label, self.range),
        ]
        for name, field in rows:
            row = QHBoxLayout()
            row.setContentsMargins(23, 0, 0, 0)
            row.setSpacing(8)
            named = name is self.file_name
            row.addWidget(name, int(named))
            row.addWidget(field, int(not named))
            box.add(row)
        for label in labels:
            label.setFixedWidth(wide)

    def _show_file_rows(self, file: TableFile | None) -> None:
        for widget in (self.file_name, self.other_file):
            widget.setVisible(file is not None)
        for of_sheet in (self.sheet_label, self.sheet, self.range_label, self.range):
            of_sheet.setVisible(file is not None and bool(file.sheets))
        if file is not None:
            room = LEFT - 85  # what the group and the button leave it
            elide, letters = Qt.TextElideMode.ElideMiddle, self.file_name.fontMetrics()
            self.file_name.setText(letters.elidedText(file.path.name, elide, room))
            self.file_name.setToolTip(str(file.path))

    def _insertion_box(self) -> Fieldset:
        box = self.insertion_box = Fieldset(tr("Insertion behavior"), self)
        self.by_point = QRadioButton(tr("Specify an insertion point"), box)
        self.by_window = QRadioButton(tr("Specify a window"), box)
        self._insertion = self._pair(self.by_point, self.by_window, not self._state.window)
        for button in (self.by_point, self.by_window):
            box.line(button)
        return box

    def _look_box(self) -> Fieldset:
        box = self.look_box = Fieldset(tr("Design options"), self)
        look = self._state.look
        self.bands = Check(tr("Banded rows"), box)
        self.first = Check(tr("First column"), box)
        self.last = Check(tr("Last column"), box)
        self.bands.setChecked(look["bands"])
        self.first.setChecked(look["first"])
        self.last.setChecked(look["last"])
        for check in (self.bands, self.first, self.last):
            check.toggled.connect(lambda _on: self._changed())
            box.line(check)
        return box

    def _sizes_box(self) -> Fieldset:
        box = self.sizes_box = Fieldset(tr("Columns and rows"), self)
        self.columns = SizeRow(box, tr("Columns"), CountField(MOST_COLUMNS, box))
        self.width_row = SizeRow(
            box, tr("Column width"), NumberField(zero=False, parent=box), short=tr("Width")
        )
        self.rows = SizeRow(box, tr("Data rows"), CountField(MOST_ROWS, box))
        self.lines = SizeRow(box, tr("Row height"), CountField(MOST_ROWS, box), tr("line(s)"))
        state = self._state
        self._columns_or_width = self._pair(
            self.columns.give, self.width_row.give, state.fix_columns
        )
        self._rows_or_height = self._pair(self.rows.give, self.lines.give, state.fix_rows)
        for row, value in zip(
            self._size_rows(),
            (state.columns, state.column_width, state.data_rows, state.row_lines),
            strict=True,
        ):
            row.field.lineEdit().setText(format_number(value))
            row.field.lineEdit().textEdited.connect(lambda _text: self._changed())
        self.total = Check(tr("Total row at the end"), box)
        self.total.setToolTip(tr("A row under the data that adds up each column."))
        self.number = Check(tr("Number the rows (# column)"), box)
        self.number.setToolTip(tr("The first column numbers the rows: 1, 2, 3\u2026"))
        self.total.setChecked(state.total)
        self.number.setChecked(state.number)
        for check in (self.total, self.number):
            check.toggled.connect(lambda _on: self._changed())
            box.line(check)
        return box

    def _kinds_box(self) -> Fieldset:
        box = self.kinds_box = Fieldset(tr("Cell styles"), self)
        self.kinds: list[Choice] = []
        names = (tr("First row:"), tr("Second row:"), tr("All other rows:"))
        for name, kind in zip(names, self._state.row_kinds, strict=True):
            choice = Choice("table.cell_style", box)
            for each in ("title", "header", "data"):
                choice.addItem(kind_name(each), each)
            choice.setCurrentIndex(choice.findData(kind))
            choice.setMinimumWidth(KIND)
            choice.setAccessibleName(name.rstrip(":"))
            choice.activated.connect(lambda _index: self._changed())
            label = QLabel(name, box)
            label.setBuddy(choice)
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label, 1)
            row.addWidget(choice)
            box.add(row)
            self.kinds.append(choice)
        return box

    def _preview_column(self) -> QVBoxLayout:
        self.show_preview = Check(tr("Preview"), self)
        self.show_preview.setChecked(self._state.preview)
        self.show_preview.toggled.connect(lambda _on: self._changed())
        self.note = QLabel(self)
        self.note.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.preview = TablePreview(self)
        self.preview.setFixedHeight(PREVIEW)
        for widget in (self.note, self.preview):
            # The dialog keeps its size without them.
            policy = QSizePolicy(widget.sizePolicy())
            policy.setRetainSizeWhenHidden(True)
            widget.setSizePolicy(policy)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(self.show_preview)
        head.addWidget(self.note, 1)
        column = QVBoxLayout()
        column.setSpacing(10)
        column.addWidget(self._designs_box())
        column.addLayout(head)
        column.addWidget(self.preview)
        column.addStretch(1)
        return column

    def _designs_box(self) -> Fieldset:
        box = Fieldset(tr("Predefined designs"), self)
        self.gallery = DesignGallery(DESIGNS, ACROSS)
        self.gallery.setAccessibleName(tr("Predefined designs"))
        self.gallery.picked.connect(self._pick_design)
        self.gallery.left_below.connect(
            lambda: self.show_preview.setFocus(Qt.FocusReason.TabFocusReason)
        )
        self._show_designs()
        box.add(self.gallery)
        layout = box.layout()  # its scroll bar goes near the side
        assert layout is not None
        margins = layout.contentsMargins()
        margins.setRight(4)
        layout.setContentsMargins(margins)
        return box

    def _pair(self, first: QRadioButton, second: QRadioButton, chosen: bool) -> QButtonGroup:
        """Two buttons of which one is on, the first when ``chosen``."""
        group = QButtonGroup(self)
        for button in (first, second):
            group.addButton(button)
        (first if chosen else second).setChecked(True)
        first.toggled.connect(lambda _on: self._changed())
        return group

    # What it holds.

    def _size_rows(self) -> tuple[SizeRow, SizeRow, SizeRow, SizeRow]:
        return self.columns, self.width_row, self.rows, self.lines

    def _all_rows(self) -> int:
        """How many rows the table has."""
        state = self._state
        file = state.file
        own = state.data_rows + LABEL_ROWS if file is None else file.cells.size[0]
        return own + state.total

    def _pick_style(self) -> None:
        """A style of the list: a design to be made goes, unless it is the
        one chosen."""
        if self.style_list.currentData() is None:
            self._use_style(self.style_list.currentText())

    def _use_style(self, name: str) -> None:
        """Table style ``name``, which brings its rows' cell styles."""
        self._state = replace(self._state, style=name, design=None, design_name="")
        self._look = self._look_of(name)
        self._list_styles()
        self._show_designs()
        own = self._document.table_row_kinds(name)
        if self._state.file is not None:  # its own stay
            self._kept_sizes[False] = (self._kept_sizes[False][0], own)
        else:
            self._show_kinds(own)
        self._changed()

    def _show_kinds(self, kinds: RowKinds) -> None:
        for choice, kind in zip(self.kinds, kinds, strict=True):
            choice.setCurrentIndex(choice.findData(kind))

    def _design(self) -> Design | None:
        """The design the table will have."""
        return self._state.design or self._look["design"]

    def _base(self) -> str:
        """The table style under the design: its name with none."""
        return self._look["base"] or self._state.style

    def _show_designs(self) -> None:
        self.gallery.show_designs(self._kept, self._base(), self._design())

    @Slot(object, str)
    def _pick_design(self, design: Design | None, name: str) -> None:
        """A card: the table style that is that design if the drawing has it,
        or one made on OK; the first card, the style without any."""
        base = self._base()
        if design is None:
            self._use_style(base)
            return
        for style in self._document.table_styles():
            look = self._look_of(style)
            if look["design"] == design and look["base"] == base:
                self._use_style(style)
                return
        self._state = replace(self._state, style=base, design=design, design_name=name)
        self._list_styles()
        self._changed()

    def show_table_styles(self) -> None:
        """The Table Style Manager; replaced in tests."""
        from arqstudiocad.ui.table_styles_dialog import TableStylesDialog

        TableStylesDialog(self._document, self._report, self).exec()

    def _manage_styles(self) -> None:
        """The gear: a style made current there is the one chosen, and one
        no longer there is not."""
        before, chosen = self._document.current_table_style(), self._state.style
        self.show_table_styles()
        current = self._document.current_table_style()
        if current != before or chosen not in self._document.table_styles():
            chosen = current
        elif self._state.design is not None:
            self._pick_design(self._state.design, self._state.design_name)
            return
        self._use_style(chosen)

    # The file

    def ask_file(self) -> Path | None:
        """The file to take the cells from, asked; None when cancelled."""
        folder = self._state.folder if self.file is None else str(self.file.path.parent)
        kinds = [tr("Excel and CSV files (*.xlsx *.xlsm *.csv *.txt)"), tr("All files (*)")]
        chosen, _filter = QFileDialog.getOpenFileName(
            self, tr("Table from a file"), folder, ";;".join(kinds)
        )
        return Path(chosen) if chosen else None

    def _ask_for_file(self) -> None:
        """The table is to be made from a file: from which, if none is
        chosen."""
        if self.file is None:
            self._choose_file()

    def _choose_file(self) -> None:
        path = self.ask_file()
        if path is not None:
            self._read_file(path)
        if self.file is None:
            says = self.error.text()
            self.empty.setChecked(True)
            self.error.setText(says)

    def _pick_cells(self, cells: str) -> None:
        """Another sheet of the file, or others of its cells."""
        file = self.file
        if file is None or not self.from_file.isChecked():
            return
        sheet = self.sheet.currentText()
        if (sheet, cells.strip()) != (file.sheet, file.range) or self.file_error:
            self._read_file(file.path, sheet, cells.strip())

    def _read_file(self, path: Path, sheet: str = "", cells: str = "") -> None:
        """Takes the cells of a file; with an error it stays as it was."""
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            file = read_table(path, sheet, cells)
        except (ValueError, OSError, ExcelUnavailableError) as error:
            why = error.strerror if isinstance(error, OSError) and error.strerror else str(error)
            says = tr("{file} cannot be used: {why}.", file=path.name, why=why.rstrip("."))
            # Another file is not chosen then; another sheet is.
            self.file_error = says if self.file and path == self.file.path and sheet else ""
            self.error.setText(says)
            return
        finally:
            QApplication.restoreOverrideCursor()
        self.file, self.file_error = file, ""
        self.sheet.clear()
        self.sheet.addItems(file.sheets)
        self.sheet.setCurrentText(file.sheet)
        self.range.setText(file.range)
        width = self._document.table_sheet_width(file.cells, self._state.style)
        self._kept_sizes[True] = (float(f"{width:.3g}"), file.row_kinds)
        if self._state.file is not None:
            self._show_sizes(True)
        self._changed()

    def _show_sizes(self, of_file: bool) -> None:
        width, kinds = self._kept_sizes[of_file]
        self.width_row.field.lineEdit().setText(format_number(width))
        self._show_kinds(kinds)

    def _pick_template(self) -> None:
        """A template chosen starts as it is."""
        self._state = replace(self._state, config=None)
        self._changed()

    def _config(self) -> CadBlockTable:
        """How the table made from the blocks is made."""
        state = self._state
        return state.config or template_config(state.template, self._own)

    def _configure(self) -> None:
        """The gear: its fields, rows and pictures."""
        self.from_blocks.setChecked(True)
        state = self._state
        made = configure_block_table(
            self._document, self._config(), self._own, state.template, state.style, parent=self
        )
        # The templates saved stay, whatever else was cancelled.
        chosen = made[1] if made is not None else state.template
        fill_templates(self.template, self._own, chosen)
        if made is not None:
            self._state = replace(state, config=made[0])
        self._changed()

    def _given(self) -> list[SizeRow]:
        """The rows whose number is used: not those left to the window, nor
        what a file gives."""
        if self._state.file is not None:
            one = self.by_window.isChecked()
            return [] if one else [self.width_row, self.lines]
        if not self.by_window.isChecked():
            return list(self._size_rows())
        return [row for row in self._size_rows() if row.give.isChecked()]

    def _changed(self) -> None:
        """A field changed: the others, the preview and its note follow."""
        if not hasattr(self, "error"):
            return  # still being made
        old, window = self._state, self.by_window.isChecked()
        from_blocks = self.from_blocks.isChecked()
        file = self.file if self.from_file.isChecked() else None
        if (file is None) != (old.file is None):
            self._kept_sizes[old.file is not None] = (old.column_width, old.row_kinds)
            self._show_sizes(file is not None)
        for widget in (self.template_label, self.template):
            widget.setVisible(from_blocks)
        self._show_file_rows(file)
        for group in (self.insertion_box, self.sizes_box, self.kinds_box):
            group.setEnabled(not from_blocks)
        self.look_box.setEnabled(
            self._state.design is not None or self._look["options"] is not None
        )
        first, second, others = (choice.currentData() for choice in self.kinds)
        kinds: RowKinds = (first, second, others)
        look: LookOptions = {
            **old.look,
            "bands": self.bands.isChecked(),
            "first": self.first.isChecked(),
            "last": self.last.isChecked(),
        }
        columns, width, rows, lines = (row.value() for row in self._size_rows())
        self._state = replace(
            old,
            row_kinds=kinds,
            columns=old.columns if columns is None else int(columns),
            column_width=old.column_width if width is None else width,
            data_rows=old.data_rows if rows is None else int(rows),
            row_lines=old.row_lines if lines is None else int(lines),
            window=window,
            fix_columns=self.columns.give.isChecked(),
            fix_rows=self.rows.give.isChecked(),
            preview=self.show_preview.isChecked(),
            from_blocks=from_blocks,
            file=file,
            template=self.template.currentData(),
            look=look,
            number=self.number.isChecked(),
            total=self.total.isChecked(),
        )
        counts = (0, 0, 0, 0)
        if file is not None:
            high, across = file.cells.size
            across, high = across + self.number.isChecked(), high - file.cells.labels(kinds)
            self._state = replace(self._state, columns=across, data_rows=high)
            counts = (across, 0, high, 0)
        for row, count in zip(self._size_rows(), counts, strict=True):
            row.show_as(window, row.give.isChecked(), file is not None, count)
        if self._state.template.startswith(OWN):
            # It is the user's: it goes with what it holds.
            self._state = replace(self._state, config=self._config())
        self.error.setText(self.file_error if self.from_file.isChecked() else "")
        self._draw()

    def _draw(self) -> None:
        state = self._state
        for widget in (self.note, self.preview):
            widget.setVisible(state.preview)
        if not state.preview:
            return
        if state.from_blocks:
            self._draw_blocks()
            return
        try:
            sample = self._document.table_sample(
                state.columns,
                state.column_width,
                state.data_rows,
                state.row_lines,
                style=state.style,
                row_kinds=state.row_kinds,
                extras=state.extras(),
                design=state.design,
            )
        except CadError:
            return  # too many cells: the last table stays
        if state.file is None:
            self.preview.show_table(sample, kind_name)
        else:
            # What the file says, as wide as the preview.
            self.preview.show_blocks((*sample, [], [], []))
        rows = self._all_rows()
        size = (
            tr("1 column \u00d7 {rows} rows.", rows=rows)
            if state.columns == 1
            else tr("{columns} columns \u00d7 {rows} rows.", columns=state.columns, rows=rows)
        )
        if state.window:
            more = tr("The window decides what is Auto.")
        else:
            width, height = (format_number(round(value, 4)) for value in sample[0])
            more = tr("Size: {width} \u00d7 {height} units.", width=width, height=height)
        self.note.setText(f"{size} {more}")

    def _draw_blocks(self) -> None:
        """The table made from the blocks as it would be now."""
        state = self._state
        try:
            sample = self._document.block_table_sample(
                self._config(), style=state.style, look=state.look, design=state.design
            )
        except CadError as error:
            self.error.setText(str(error))
            return
        self.preview.show_blocks(sample)
        blocks = len(self._document.block_quantities)
        if not blocks:
            self.note.setText(tr("No block is placed in model space yet."))
            return
        width, height = (format_number(round(value, 4)) for value in sample[0])
        size = tr("Size: {width} \u00d7 {height} units.", width=width, height=height)
        count = tr("1 block.") if blocks == 1 else tr("{count} blocks.", count=blocks)
        self.note.setText(f"{count} {size}")

    def state(self) -> TableDialogState:
        """What the dialog holds now."""
        return self._state

    def problem(self) -> tuple[str, QLineEdit] | None:
        """What stops it from being accepted, and the field it is in."""
        if self._state.from_blocks:
            return None  # it uses none of them
        if self.from_file.isChecked() and (self.file is None or self.file_error):
            return self.file_error or tr("Choose a file."), self.range
        for row in self._given():
            if row.value() is None:
                return row.error(), row.field.lineEdit()
        shape = self._state.shape()
        rows = 1 + LABEL_ROWS + self._state.total if shape.data_rows is None else self._all_rows()
        if (shape.columns or 1) * rows > MOST_CELLS:
            return tr(
                "A table has at most {most} cells.", most=MOST_CELLS
            ), self.rows.field.lineEdit()
        return None

    def accept(self) -> None:
        if (problem := self.problem()) is None:
            super().accept()
            return
        says, field = problem
        self.error.setText(says)
        field.setFocus()
        field.selectAll()


def insert_table(
    document: CadDocument,
    state: TableDialogState,
    parent: QWidget | None = None,
    own: OwnTemplates | None = None,
    report: Callable[[CadChangeSet], object] = lambda _changes: None,
    kept: Sequence[Kept] = (),
) -> TableDialogState | None:
    """Shows the dialog, with the user's ``own`` templates and the designs
    ``kept``; what it held on
    OK, or None if it was cancelled. The changes to the table styles go to
    ``report``."""
    dialog = InsertTableDialog(document, state, parent, own, report, kept)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.state()


__all__ = ["CountField", "InsertTableDialog", "insert_table", "kind_name"]
