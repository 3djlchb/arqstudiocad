"""Configure Block Table (ADR 0069 D9, delivery 4c): the fields, the rows
and the pictures of a table made from the drawing's blocks. It opens from the
gear of Insert Table, for the table to be placed, and with BLOCKTABLE for one
there is. The table itself is its preview, where columns, rows and groups are
dragged to their place and a click on a picture changes its block. It looks
as its approved mockup, the canvas board "Tabla-insertar"
(``dialog_look``)."""

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.block_table_setup import (
    BLOCK_FIELDS,
    COSTLESS_PLACES,
    GROUPINGS,
    ORDERS,
    TABLE_FIELDS,
    OwnTemplates,
    block_facts,
    blocks_in,
    categories,
    changed,
    costless_label,
    field_label,
    fields_of,
    grouping_label,
    move_column,
    move_row,
    order_label,
    swapped,
    taken_out,
    with_block_back,
    with_category,
    with_column,
    with_field,
    with_free_column,
    without_block,
    without_field,
)
from arqstudiocad.block_tables import TEMPLATES, template_name, template_table
from arqstudiocad.core import CadBlockData, CadBlockTable, CadDocument, CadError
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.block_table_view import COLUMN, HEIGHT, WIDTH, BlockTableView, Thing
from arqstudiocad.ui.choose_block_dialog import ChooseBlockDialog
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
from arqstudiocad.ui.table_preview import BlockSample
from arqstudiocad.ui.tool_palette_view import FlowLayout

#: The fields' column, a heading, a number, a row's name, and how high the lines of
#: categories and of blocks taken out get before they scroll.
LEFT, HEADING, NUMBER, TITLE, MOST_LINES = 310, 170, 82, 380, 84
#: How long after the last letter the table is drawn, in milliseconds.
TYPING = 120
#: How an own template is told from the application's, in what a dropdown
#: holds.
OWN = "own:"


def fill_templates(choice: Dropdown, own: OwnTemplates, chosen: str) -> None:
    """The templates in ``choice``, the user's after a line, at ``chosen``."""
    choice.clear()
    for template in TEMPLATES:
        choice.addItem(template_name(template), template)
    if own.tables:
        choice.insertSeparator(choice.count())
    for name in own.names():
        choice.addItem(name, OWN + name)
    choice.setCurrentIndex(max(choice.findData(chosen), 0))


def template_config(template: str, own: OwnTemplates) -> CadBlockTable:
    """How the table of ``template`` is made; the budget's, for one that is
    no longer there."""
    if (found := own.tables.get(template.removeprefix(OWN))) and template.startswith(OWN):
        return found
    known = [each for each in TEMPLATES if each == template]
    return template_table(known[0] if known else TEMPLATES[0])


class _Lines(QScrollArea):
    """Small things one after another, on as many lines as they take; they
    scroll once those are many."""

    def __init__(self, width: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._width = width
        self.things: list[QWidget] = []

    def fill(self, make: Callable[[QWidget], list[QWidget]]) -> None:
        """What ``make`` makes, in place of what there was."""
        old = self.takeWidget()
        if old is not None:
            # Later: it may be one of its things that asks for this.
            old.hide()
            old.deleteLater()
        within = QWidget()
        flow = FlowLayout(within, 8)
        self.things = make(within)
        for thing in self.things:
            flow.addWidget(thing)
        self.setWidget(within)
        for thing in self.things:
            thing.ensurePolished()
        high = flow.heightForWidth(self._width)
        room = self._width
        if high > MOST_LINES:
            room -= self.verticalScrollBar().sizeHint().width()
            high = flow.heightForWidth(room)
        within.setFixedSize(room, high)
        self.setFixedSize(self._width, min(high, MOST_LINES))


class BlockTableDialog(QDialog):
    """How a table made from ``document``'s blocks is made, from ``config``:
    the one ``template`` gives in ``style``, or ``table``, one there is."""

    def __init__(
        self,
        document: CadDocument,
        config: CadBlockTable,
        own: OwnTemplates,
        template: str = "",
        style: str | None = None,
        table: int | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("block_table_dialog")
        self.setWindowTitle(tr("Configure Block Table"))
        self.setStyleSheet(dialog_sheet(self.palette(), self.fontMetrics().height()))
        self._document = document
        self.config = config
        self.own = own
        #: The template it comes from, as the dropdown holds it.
        self.template = template or TEMPLATES[0]
        self._style, self._table = style, table
        self._labels = {block.name: block for block in block_facts(document)}
        self._ticked: list[str] = []
        self._categories: list[str] | None = None
        #: Draws the table once a text has been typed, not at each letter: a
        #: large drawing's takes a while.
        self.typing = QTimer(self)
        self.typing.setSingleShot(True)
        self.typing.setInterval(TYPING)
        self.typing.timeout.connect(self._typed)

        left = QVBoxLayout()
        left.setSpacing(12)
        for box in (self._template_box(), self._fields_box(), self._rows_box()):
            box.setFixedWidth(LEFT)
            left.addWidget(box)
        left.addStretch(1)

        self.categories = _Lines(WIDTH - 90, self)
        label = QLabel(tr("Categories:"), self)
        label.setAlignment(Qt.AlignmentFlag.AlignTop)
        line = QHBoxLayout()
        line.setSpacing(12)
        line.addWidget(label)
        line.addWidget(self.categories)
        line.addStretch(1)
        self.view = BlockTableView()
        self.view.chosen.connect(lambda _thing: self._show_bar())
        self.view.moved.connect(self._moved)
        self.view.picture.connect(self.change_block)
        self.area = QScrollArea(self)
        self.area.setObjectName("block_table_area")
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setFixedSize(WIDTH, HEIGHT)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.setWidget(self.view)
        self.empty = QLabel(
            tr("No block is in the table: tick a category or add a row."), self.area
        )
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.empty.setGeometry(0, HEIGHT - 60, WIDTH, 40)

        self.add_row = QPushButton(tr("+ Row with a block…"), self)
        self.add_row.setToolTip(
            tr("A row for a block that is not in the drawing yet, or that you took out")
        )
        self.add_row.clicked.connect(lambda: self.change_block(None))
        self.out_label = QLabel(tr("Taken out (click to put back):"), self)
        self.out_label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        self.out = _Lines(WIDTH - 340, self)
        under = QHBoxLayout()
        under.setSpacing(8)
        top = Qt.AlignmentFlag.AlignTop
        under.addWidget(self.add_row, 0, top)
        under.addWidget(self.out_label, 0, top)
        under.addWidget(self.out, 0, top)
        under.addStretch(1)

        # Whatever it holds, the window keeps its size.
        beside = QWidget(self)
        beside.setFixedWidth(WIDTH)
        right = QVBoxLayout(beside)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        right.addLayout(line)
        right.addWidget(self.area)
        right.addWidget(self._bar())
        right.addLayout(under)
        right.addStretch(1)
        columns = QHBoxLayout()
        columns.setSpacing(12)
        columns.addLayout(left)
        columns.addWidget(beside)

        self.note = QLabel(self)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        foot = QHBoxLayout()
        foot.addWidget(self.note, 1)
        foot.addWidget(self.buttons)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)
        layout.addLayout(columns, 1)
        layout.addLayout(foot)
        for button in self.findChildren(QPushButton):
            if button.parent() is not self.buttons:
                button.setAutoDefault(False)
        self._draw(config)
        self._refresh()
        self.title.setFocus()

    # Its groups.

    def _template_box(self) -> Fieldset:
        box = Fieldset(tr("Template"), self)
        self.templates = Choice("block_table.template", box)
        self.templates.setAccessibleName(tr("Template"))
        fill_templates(self.templates, self.own, self.template)
        self.templates.activated.connect(lambda _index: self._pick_template())
        self.save = QPushButton(tr("Save"), box)
        self.save.setToolTip(
            tr("Saves these fields and rows as a template of your own, named as the title")
        )
        self.save.clicked.connect(self._save)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.templates, 1)
        row.addWidget(self.save)
        box.add(row)
        self.title = QLineEdit(box)
        self.title.textEdited.connect(lambda text: self._type(changed(self.config, title=text)))
        label = QLabel(tr("{name}:", name=tr("Title")), box)
        label.setBuddy(self.title)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(label)
        row.addWidget(self.title, 1)
        box.add(row)
        return box

    def _fields_box(self) -> Fieldset:
        box = Fieldset(tr("Fields (columns): tick those you want"), self)
        self.fields: dict[str, Check] = {}
        for title, names in (
            (tr("Data of the block"), BLOCK_FIELDS),
            (tr("Of the table"), TABLE_FIELDS),
        ):
            label = QLabel(title, box)
            label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
            box.add(label)
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(4)
            for at, name in enumerate(names):
                check = Check(field_label(name), box)
                check.clicked.connect(lambda on, name=name: self._tick(name, on))
                grid.addWidget(check, at // 2, at % 2)
                self.fields[name] = check
            box.add(grid)
        #: The free columns, below the table's own fields.
        self._free = QVBoxLayout()
        self._free.setSpacing(4)
        box.add(self._free)
        self.add_text = QPushButton(tr("+ Free text column"), box)
        self.add_text.setToolTip(tr("A column you write in: notes, a finish, a brand"))
        self.add_text.clicked.connect(self._add_text)
        box.add(self.add_text)
        return box

    def _rows_box(self) -> Fieldset:
        box = Fieldset(tr("Rows"), self)
        self.grouping = Choice("block_table.grouping", box)
        self.order = Choice("block_table.order", box)
        self.costless = Choice("block_table.costless", box)
        for choice, title, names, label in (
            (self.grouping, tr("Group by"), GROUPINGS, grouping_label),
            (self.order, tr("Order by"), ORDERS, order_label),
            (self.costless, tr("Without cost"), COSTLESS_PLACES, costless_label),
        ):
            for name in names:
                choice.addItem(label(name), name)
            choice.setAccessibleName(title)
            says = QLabel(tr("{name}:", name=title), box)
            says.setBuddy(choice)
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(says, 1)
            row.addWidget(choice)
            box.add(row)
        choices = (self.grouping, self.order, self.costless)
        for choice in choices:
            choice.ensurePolished()
        widest = max(choice.sizeHint().width() for choice in choices)
        for choice in choices:
            choice.setFixedWidth(widest)
        self.grouping.activated.connect(
            lambda _index: self._set(
                # Another grouping's groups have no order yet.
                changed(self.config, grouping=self.grouping.currentData(), groups=[])
            )
        )
        self.order.activated.connect(lambda _index: self._pick_order())
        self.costless.activated.connect(
            lambda _index: self._set(changed(self.config, costless=self.costless.currentData()))
        )
        self.headings = Check(tr("Group headings"), box)
        self.subtotals = Check(tr("Subtotals"), box)
        self.total = Check(tr("Total"), box)
        self.headings.clicked.connect(lambda on: self._set(changed(self.config, headings=on)))
        self.subtotals.clicked.connect(lambda on: self._set(changed(self.config, subtotals=on)))
        self.total.clicked.connect(lambda on: self._set(changed(self.config, total=on)))
        for check in (self.headings, self.subtotals, self.total):
            box.line(check)
        return box

    def _bar(self) -> QWidget:
        """What can be done with the column, the row or the group chosen."""
        bar = QWidget(self)
        self.what = QLabel(bar)
        self.heading = QLineEdit(bar)
        self.heading.setFixedWidth(HEADING)
        self.heading.textEdited.connect(self._write_heading)
        self.width_field = NumberField(zero=False, parent=bar)
        self.width_field.lineEdit().textEdited.connect(self._write_width)
        self.height_field = NumberField(zero=False, parent=bar)
        self.height_field.lineEdit().textEdited.connect(self._write_height)
        self.turn = Choice("block_table.turn", bar)
        for quarters in range(4):
            self.turn.addItem(f"{90 * quarters}°", quarters)
        self.turn.activated.connect(
            lambda _index: self._set(changed(self.config, turn=self.turn.currentData()))
        )
        self.back = QPushButton("◀", bar)
        self.forward = QPushButton("▶", bar)
        self.up = QPushButton(tr("▲ Up"), bar)
        self.down = QPushButton(tr("▼ Down"), bar)
        self.change = QPushButton(tr("Change block…"), bar)
        self.remove_column = QPushButton(tr("Remove"), bar)
        self.remove_row = QPushButton(tr("Remove row"), bar)
        self.back.setAccessibleName(tr("Move left"))
        self.forward.setAccessibleName(tr("Move right"))
        for button in (self.back, self.forward):
            small(button, 34, max(26, self.fontMetrics().height() + 11))
        for button in (self.back, self.up):
            button.clicked.connect(lambda: self._step(-1))
        for button in (self.forward, self.down):
            button.clicked.connect(lambda: self._step(1))
        self.change.clicked.connect(self._change_chosen)
        self.remove_column.clicked.connect(self._remove)
        self.remove_row.clicked.connect(self._remove)
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(self.what)

        def named(title: str, widget: QWidget) -> QWidget:
            label = QLabel(title, bar)
            label.setBuddy(widget)
            widget.setAccessibleName(title)
            pair = QWidget(bar)
            line = QHBoxLayout(pair)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            line.addWidget(label)
            line.addWidget(widget)
            row.addWidget(pair)
            return pair

        high = max(24, self.fontMetrics().height() + 9)
        for number in (self.width_field, self.height_field):
            number.setFixedSize(NUMBER, high)
        self._of_column: tuple[QWidget, ...] = (
            named(tr("Heading"), self.heading),
            named(tr("Width"), self.width_field),
        )
        self._of_picture: tuple[QWidget, ...] = (
            named(tr("Height"), self.height_field),
            named(tr("Turn"), self.turn),
        )
        self._of_column += (self.back, self.forward, self.remove_column)
        self._of_block: tuple[QWidget, ...] = (self.change, self.remove_row)
        self._of_row: tuple[QWidget, ...] = (self.up, self.down)
        for button in (
            *(self.back, self.forward, self.remove_column),
            *(self.up, self.down, self.change, self.remove_row),
        ):
            row.addWidget(button)
        row.addStretch(1)
        # The same with whatever is chosen, so that nothing jumps.
        bar.setFixedHeight(max(QSize(0, high + 4).height(), self.change.sizeHint().height()))
        return bar

    # What changes.

    def _draw(self, config: CadBlockTable) -> bool:
        """The table as ``config`` makes it; whether it can be."""
        try:
            sample = self._document.block_table_sample(config, style=self._style, table=self._table)
        except CadError as error:
            self._say(str(error))
            return False
        self.config = config
        titles = {name: self._title(name) for name in self._labels}
        for row, says in zip(sample[6], _headings(sample), strict=True):
            if row[2] == "heading":
                titles[row[3]] = says
        self.view.show_setup(sample, fields_of(config), titles)
        # What a height of its text measures, for its widths.
        (left, right), (_field, _heading, width) = sample[5][0], config.columns[0]
        self._unit = (right - left) / width
        self._say()
        return True

    def _set(self, config: CadBlockTable, pick: Thing | None = None) -> None:
        """The table is made as ``config`` from now on, unless it cannot;
        ``pick`` is then what is chosen."""
        waiting = self.typing.isActive()
        if config != self.config or waiting:
            self.typing.stop()
            if not self._draw(config):
                if waiting:
                    self.typing.start()
                return
        if pick is not None:
            self.view.pick(pick)
        self._refresh()

    def _type(self, config: CadBlockTable) -> None:
        """The same for what is being typed: the table is drawn a moment
        later."""
        self.config = config
        self.typing.start()

    def _typed(self) -> None:
        self._draw(self.config)
        self._refresh()

    def _refresh(self) -> None:
        """Every field as the configuration says."""
        config, fields = self.config, fields_of(self.config)
        if self.title.text() != config.title:
            self.title.setText(config.title)
        for name, check in self.fields.items():
            check.setChecked(name in fields)
        self._show_free()
        for choice, value in (
            (self.grouping, config.grouping),
            (self.order, config.order),
            (self.costless, config.costless),
            (self.turn, config.turn),
        ):
            choice.setCurrentIndex(choice.findData(value))
        for check, on in (
            (self.headings, config.headings),
            (self.subtotals, config.subtotals),
            (self.total, config.total),
        ):
            check.setChecked(on)
        self.headings.setEnabled(config.grouping != "none" or config.costless == "apart")
        for check in (self.subtotals, self.total):
            check.setVisible("amount" in fields)
        self._show_categories()
        self.empty.setVisible(not blocks_in(self.view.rows))
        out = taken_out(config, self._document)
        self.out.fill(lambda within: [self._out_button(name, within) for name in out])
        self.out_label.setVisible(bool(out))
        self.out.setVisible(bool(out))
        self._show_bar()

    def _show_free(self) -> None:
        """A tick for each free column, by its heading."""
        free = {name: says for name, says, _w in self.config.columns if name.startswith("text")}
        if list(free) != self._ticked:
            for name in self._ticked:
                check = self.fields.pop(name)
                self._free.removeWidget(check)
                check.hide()
                check.deleteLater()
            for name in free:
                check = Check("", self.add_text.parentWidget())
                check.clicked.connect(lambda on, name=name: self._tick(name, on))
                self._free.addWidget(check)
                self.fields[name] = check
            self._ticked = list(free)
        for name, says in free.items():
            label = tr("Text: {name}", name=says)
            metrics = self.fields[name].fontMetrics()
            self.fields[name].setText(
                metrics.elidedText(label, Qt.TextElideMode.ElideRight, LEFT - 60)
            )
            self.fields[name].setChecked(True)

    def _show_categories(self) -> None:
        """A tick for each category; those there are stay, with the focus."""
        found = categories(self.config, self._document)
        names = [name for name, _shown in found]

        def make(within: QWidget) -> list[QWidget]:
            checks: list[QWidget] = []
            for name in names:
                check = Check(name or tr("No category"), within)
                check.clicked.connect(
                    lambda on, name=name: self._set(with_category(self.config, name, on))
                )
                checks.append(check)
            return checks

        if names != self._categories:
            self._categories = names
            self.categories.fill(make)
        for check, (_name, shown) in zip(self.categories.things, found, strict=True):
            assert isinstance(check, Check)
            check.setChecked(shown)

    def _out_button(self, name: str, within: QWidget) -> QWidget:
        button = QPushButton(self._title(name), within)
        button.setAutoDefault(False)
        placed = name in self._document.block_quantities
        button.clicked.connect(
            lambda: self._set(with_block_back(self.config, name, placed), ("block", name))
        )
        return button

    def _title(self, name: str) -> str:
        """A block as the window calls it."""
        block = self._labels.get(name)
        return name if block is None else block.kind()

    def _say(self, problem: str = "") -> None:
        """``problem``, or what is worth knowing."""
        palette = QPalette(self.palette())
        role = QPalette.ColorRole.PlaceholderText
        if problem:
            role = QPalette.ColorRole.WindowText
            palette.setColor(role, accent(palette))
        self.note.setPalette(palette)
        self.note.setForegroundRole(role)
        self.note.setText(problem or tr("The drawing's new blocks enter the table by themselves."))

    # Its template.

    def _pick_template(self) -> None:
        self.template = self.templates.currentData()
        self.view.pick(None)
        self._set(template_config(self.template, self.own))

    def _save(self) -> None:
        """Keeps what the window holds as a template named as the title."""
        name = self.config.title.strip() or tr("My template")
        self.own.save(name, self.config)
        self.template = OWN + name
        fill_templates(self.templates, self.own, self.template)
        self._say()
        self.note.setText(tr("Saved as template “{name}”.", name=name))

    # Its columns.

    def _tick(self, name: str, on: bool) -> None:
        if on:
            self._set(with_field(self.config, name), (COLUMN, name))
        elif len(self.config.columns) > 1:
            self._set(without_field(self.config, name))
        else:
            self.fields[name].setChecked(True)
            self._say(tr("The table needs at least one field."))

    def _add_text(self) -> None:
        config, name = with_free_column(self.config)
        self._set(config, (COLUMN, name))
        self.heading.setFocus()
        self.heading.selectAll()

    def _write_heading(self, text: str) -> None:
        if (thing := self._chosen()) is not None:
            self._type(with_column(self.config, thing[1], says=text))

    def _write_width(self, text: str) -> None:
        width, thing = parse_number(text), self._chosen()
        if width is None or width <= 0 or thing is None:
            self._say(tr("{name}: a number greater than 0.", name=tr("Width")))
            return
        self._type(with_column(self.config, thing[1], width=width / self._unit))
        self._say()

    def _write_height(self, text: str) -> None:
        height = parse_number(text)
        if height is None or height <= 0:
            self._say(tr("{name}: a number greater than 0.", name=tr("Height")))
            return
        self._type(changed(self.config, picture=height / self._unit))
        self._say()

    # Its rows.

    def _pick_order(self) -> None:
        order = self.order.currentData()
        if order == "hand":
            # As they are now.
            blocks = blocks_in(self.view.rows)
            self._set(changed(self.config, order=order, blocks=blocks))
        else:
            self._set(changed(self.config, order=order))

    def _moved(self, thing: Thing, to: int) -> None:
        """``thing`` carried to gap ``to`` among those it is moved among."""
        if thing[0] == COLUMN:
            self._set(move_column(self.config, thing[1], to), thing)
        elif (row := self.view.row(thing)) is not None:
            self._set(move_row(self.config, self.view.rows, row, to), thing)

    def _step(self, by: int) -> None:
        if (thing := self._chosen()) is not None:
            at, _count = self.view.place(thing)
            self._moved(thing, at - 1 if by < 0 else at + 2)

    def _remove(self) -> None:
        thing = self._chosen()
        if thing is None:
            return
        self.view.pick(None)
        if thing[0] == COLUMN:
            self._set(without_field(self.config, thing[1]))
        else:
            self._set(without_block(self.config, thing[1]))

    def _change_chosen(self) -> None:
        if (thing := self._chosen()) is not None:
            self.change_block(thing[1])

    def change_block(self, was: str | None) -> None:
        """Another block for the row of ``was``, or one for a new row: the
        table shows each one picked, and what there was if none stays."""
        before, chosen, rows = self.config, self.view.picked, self.view.rows

        def pick(name: str) -> str:
            data = self._document.block_data(name) or CadBlockData()
            config = swapped(before, rows, was, name, data)
            if config is None:
                return tr("{name} has its row in this table already.", name=self._title(name))
            self._set(config, ("block", name))
            self._reveal(("block", name))
            return "" if self.config == config else self.note.text()

        dialog = ChooseBlockDialog(self._document, was, blocks_in(rows), pick, self)
        # Over the fields, so that the table is seen.
        dialog.move(self.mapToGlobal(self.rect().topLeft()))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self._set(before)
            self.view.pick(chosen)
            self._show_bar()

    def _reveal(self, thing: Thing) -> None:
        """Scrolls to the row of ``thing``."""
        box = dict(self.view.grips()).get(thing)
        if box is not None:
            at = box.center()
            self.area.ensureVisible(round(at.x()), round(at.y()), 0, 60)

    # The bar.

    def _chosen(self) -> Thing | None:
        """The column, block or group chosen, if it is still there."""
        thing = self.view.picked
        if thing is None:
            return None
        here = thing[1] in self.view.fields if thing[0] == COLUMN else self.view.row(thing)
        return thing if here else None

    def _show_bar(self) -> None:
        thing = self._chosen()
        kind = thing[0] if thing is not None else ""
        for widgets, shown in (
            (self._of_column, kind == COLUMN),
            (self._of_picture, thing == (COLUMN, "picture")),
            (self._of_row, kind in ("block", "heading")),
            (self._of_block, kind == "block"),
        ):
            for widget in widgets:
                widget.setVisible(shown)
        self.what.setToolTip("")
        if thing is None:
            self.what.setText(
                tr("Drag the grips to move fields and rows; click a picture to change its block.")
            )
            return
        at, count = self.view.place(thing)
        for button in (self.back, self.up):
            button.setEnabled(at > 0)
        for button in (self.forward, self.down):
            button.setEnabled(at < count - 1)
        name = thing[1]
        if kind != COLUMN:
            title = self.view.titles.get(name, name)
            says = tr("Row {name}:", name=title)
            if kind == "heading":
                says = tr("Group {name}:", name=title)
            elide = Qt.TextElideMode.ElideRight
            self.what.setText(self.fontMetrics().elidedText(says, elide, TITLE))
            self.what.setToolTip(says)
            return
        self.what.setText(tr("{name}:", name=field_label(name)))
        self.remove_column.setEnabled(count > 1)
        _name, says, width = self.config.columns[at]
        if self.heading.text() != says:
            self.heading.setText(says)
        _put(self.width_field, width * self._unit)
        _put(self.height_field, self.config.picture * self._unit)


def _put(field: NumberField, value: float) -> None:
    """``value`` in ``field``, unless it says so already: what is being
    typed stays as typed."""
    line = field.lineEdit()
    said = parse_number(line.text())
    if said is None or abs(said - value) > 1e-6 * max(1.0, abs(value)):
        line.setText(format_number(round(value, 4)))


def _headings(sample: BlockSample) -> list[str]:
    """What each row of ``sample`` says, on one line: a group's heading is
    its number and its name."""
    said = []
    for top, bottom, *_rest in sample[6]:
        texts = [text for text in sample[3] if top <= text[1][1] <= bottom and text[6]]
        said.append(" ".join(text[6].replace("\n", " ") for text in texts))
    return said


def configure_block_table(
    document: CadDocument,
    config: CadBlockTable,
    own: OwnTemplates,
    template: str = "",
    style: str | None = None,
    table: int | None = None,
    parent: QWidget | None = None,
) -> tuple[CadBlockTable, str] | None:
    """Shows the window; on OK, how the table is made and the template it
    comes from, None if it was cancelled."""
    dialog = BlockTableDialog(document, config, own, template, style, table, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.config, dialog.template


__all__ = [
    "OWN",
    "BlockTableDialog",
    "configure_block_table",
    "fill_templates",
    "template_config",
]
