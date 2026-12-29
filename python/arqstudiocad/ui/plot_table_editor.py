"""The editor of a plot style table (ADR 0074 D3, votes T1 to T4): its colors
at the left and, at the right, how those chosen are plotted. It takes the place
of the settings of the window it is in, whose sheet follows each change."""

from collections.abc import Callable, Collection, Mapping, Sequence
from functools import partial

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPaintEvent, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadColor, CadPlotStyle, CadPlotStyles
from arqstudiocad.i18n import tr
from arqstudiocad.plot_style_editing import (
    ALL,
    GRAYS,
    INKED,
    TableEdit,
    chosen_text,
    end_names,
    fill_names,
    join_names,
    linetype_names,
)
from arqstudiocad.plot_styles import PlotStyleLibrary, stem_of
from arqstudiocad.ui.color_picker import ColorPickerDialog
from arqstudiocad.ui.dialog_look import Check, Choice, NumberField, small
from arqstudiocad.ui.number_format import format_number, parse_number
from arqstudiocad.ui.plot_table_dialogs import NameDialog, WidthsDialog, run
from arqstudiocad.ui.plot_table_list import ColorList, width_text

#: What a list has besides values: several of them, and another window.
SEVERAL, MORE = "several", "more"
#: How wide the list of colors and the labels are, and the sample's height and
#: how many times larger than it is it is drawn, in pixels.
LIST, LABELS, SAMPLE, LARGER = 296, 88, 48, 2.0
#: Pixels in a millimeter of a screen.
PIXELS = 96 / 25.4
#: The number of pens a pen plotter has, and of those that pretend to.
PENS, VIRTUAL_PENS = 32, 255


def color_names() -> dict[tuple[int, int, int], str]:
    """The colors offered by name."""
    return {
        (255, 0, 0): tr("Red"),
        (255, 255, 0): tr("Yellow"),
        (0, 255, 0): tr("Green"),
        (0, 255, 255): tr("Cyan"),
        (0, 0, 255): tr("Blue"),
        (255, 0, 255): tr("Magenta"),
        (0, 0, 0): tr("Black"),
    }


class ValueList(Choice):
    """A list of what a table may say of the colors chosen."""

    #: A value was chosen by the user.
    taken = Signal(object)

    def __init__(self, key: str, name: str, parent: QWidget) -> None:
        super().__init__(f"plot.style_{key}", parent)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(80)
        self.values: list[object] = []
        self.activated.connect(self._take)

    def put(self, values: Sequence[tuple[object, str]], said: Sequence[object]) -> None:
        """``values``, with what is ``said`` in front: the one thing, or that
        they are several."""
        listed = list(values)
        if len(said) != 1:
            listed.insert(0, (SEVERAL, tr("Several")))
        self.values = [value for value, _ in listed]
        self.clear()
        self.addItems([text for _, text in listed])
        self.setCurrentIndex(self.values.index(said[0]) if len(said) == 1 else 0)

    @property
    def value(self) -> object:
        return self.values[self.currentIndex()]

    def _take(self, at: int) -> None:
        if self.values[at] != SEVERAL:
            self.taken.emit(self.values[at])


class LineSample(QWidget):
    """A line as the first of the colors chosen is plotted, on paper."""

    def __init__(self, usual: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(SAMPLE)
        self._usual = usual
        self._style: CadPlotStyle | None = None
        self._text = ""

    def follow(self, style: CadPlotStyle | None, text: str) -> None:
        self._style, self._text = style, text
        self.setAccessibleName(text)
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.white)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        half = self.width() / 2
        style = self._style
        if style is not None:
            wide = self._usual if style.width is None else style.width / 100
            pixels = max(1.0, wide * PIXELS * LARGER)
            pen = QPen(QColor(*style.ink), pixels)
            pen.setCapStyle(_CAPS.get(style.end, Qt.PenCapStyle.SquareCap))
            pen.setJoinStyle(_JOINS.get(style.join, Qt.PenJoinStyle.MiterJoin))
            if style.dashes:
                # Qt says them in times the width, and gaps as they are.
                scale = PIXELS * LARGER / pixels
                pen.setDashPattern([max(0.01, abs(dash) * scale) for dash in style.dashes])
            painter.setPen(pen)
            low, high = SAMPLE - 14.0, 14.0
            points = ((16.0, low), (half * 0.35, high), (half * 0.6, low), (half - 12.0, low))
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))
        painter.setPen(QColor(30, 30, 30))
        room = QRectF(half, 0.0, half - 8.0, SAMPLE)
        flags = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap
        painter.drawText(room, flags, self._text)
        painter.end()


_CAPS = {
    0: Qt.PenCapStyle.FlatCap,
    2: Qt.PenCapStyle.RoundCap,
}
_JOINS = {
    1: Qt.PenJoinStyle.BevelJoin,
    2: Qt.PenJoinStyle.RoundJoin,
    3: Qt.PenJoinStyle.BevelJoin,
}


class PlotTableEditor(QWidget):
    """The table ``name`` of ``tables``, edited. One of ours is never changed:
    it is kept as one of the user's. ``users`` are the layouts that name it."""

    #: It is another now: :attr:`table`.
    changed = Signal()
    #: It was kept, by a name.
    saved = Signal(str)
    #: It is done with.
    closed = Signal()

    def __init__(
        self,
        tables: PlotStyleLibrary,
        name: str,
        table: CadPlotStyles,
        users: Sequence[str],
        lineweight_default: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("plot_table_editor")
        self._tables, self._users = tables, users
        self._usual = lineweight_default
        self.name = name
        self._kept = table
        self._ours = tables.whose(name) == "ours"
        self.edit = TableEdit(table)
        self._counts: Mapping[int, int] = {}
        #: The lists and the boxes, by what of the table they are.
        self.lists: dict[str, ValueList] = {}
        self.checks: dict[str, Check] = {}
        self._shows: list[Callable[[], None]] = []
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(6)
        self.title = QLabel(self)
        rows.addWidget(self.title)
        self.tabs = QTabBar(self)
        self.tabs.setDrawBase(False)
        for each in (tr("Colors"), tr("General")):
            self.tabs.addTab(each)
        rows.addWidget(self.tabs)
        self.pages = QStackedWidget(self)
        self.pages.addWidget(self._colors_page())
        self.pages.addWidget(self._general_page())
        self.tabs.currentChanged.connect(self.pages.setCurrentIndex)
        rows.addWidget(self.pages, 1)
        rows.addLayout(self._footer())
        QShortcut(
            QKeySequence.StandardKey.Undo,
            self,
            self._undo,
            context=Qt.ShortcutContext.WidgetWithChildrenShortcut,
        )
        self.show_all(True)
        self._show()

    # The colors

    def _colors_page(self) -> QWidget:
        page = QWidget(self)
        across = QHBoxLayout(page)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(5)
        which = QHBoxLayout()
        which.setSpacing(0)
        #: The colors listed: those of the sheet, or every one.
        self.of_sheet, self.every = QPushButton(self), QPushButton(tr("All 255"), self)
        self.of_sheet.setText(tr("Those of the sheet"))
        group = QButtonGroup(self)
        for button, on in ((self.of_sheet, False), (self.every, True)):
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setStyleSheet("QPushButton { padding: 4px 4px; }")
            button.clicked.connect(partial(self._list_clicked, on))
            group.addButton(button)
            which.addWidget(button, 1)
        left.addLayout(which)
        quick = QHBoxLayout()
        quick.setSpacing(5)
        #: Chooses several at once, by those it chooses.
        self.quick: dict[tuple[int, ...], QPushButton] = {}
        for text, colors in (
            (tr("Every color"), ALL),
            (tr("1 to 249"), INKED),
            (tr("Grays 250 to 255"), GRAYS),
        ):
            button = QPushButton(text, self)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setStyleSheet("QPushButton { padding: 3px 4px; min-width: 30px; }")
            button.clicked.connect(partial(self.choose, colors))
            self.quick[colors] = button
            quick.addWidget(button, 1)
        left.addLayout(quick)
        self.list = ColorList(self.edit.table, self)
        self.list.chosen.connect(self._chosen)
        left.addWidget(self.list, 1)
        hint = QLabel(tr("Shift or Ctrl choose several."), self)
        left.addWidget(hint)
        side = QWidget(page)
        side.setFixedWidth(LIST)
        left.setContentsMargins(0, 0, 0, 0)
        side.setLayout(left)
        across.addWidget(side)
        across.addWidget(self._fields(), 1)
        return page

    def _fields(self) -> QWidget:
        area = QScrollArea(self)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        #: How the colors chosen are plotted.
        self.fields = QWidget(area)
        self._rows = QVBoxLayout(self.fields)
        self._rows.setContentsMargins(0, 0, 6, 0)
        self._rows.setSpacing(6)
        head = QHBoxLayout()
        self.which = QLabel(self)
        font = self.which.font()
        font.setBold(True)
        self.which.setFont(font)
        self.undo = self._button(tr("Undo"), self._undo)
        self.reset = self._button(tr("Clear"), lambda: self._do(self.edit.reset))
        self.reset.setToolTip(tr("Plots the colors chosen as the objects say."))
        head.addWidget(self.which, 1)
        head.addWidget(self.undo)
        head.addWidget(self.reset)
        self._rows.addLayout(head)
        self.sample = LineSample(self._usual, self)
        self._rows.addWidget(self.sample)
        self._color_row()
        self._gray_row()
        self._screening_row()
        self._width_row()
        self._value_row("linetype", tr("Linetype"), linetype_names())
        self._value_row("end", tr("Line ends"), end_names())
        self._value_row("join", tr("Corners"), join_names())
        self.more = QPushButton(self)
        self.more.setCheckable(True)
        self.more.setAutoDefault(False)
        self.more.setFlat(True)
        self.more.setStyleSheet("QPushButton { text-align: left; border: none; padding: 4px 0; }")
        self.more.toggled.connect(self._unfold)
        self._rows.addWidget(self.more)
        #: What is kept in the file and does not change our PDF.
        self.folded = QWidget(self)
        rows, self._rows = self._rows, QVBoxLayout(self.folded)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        note = QLabel(tr("Kept in the table for the plotters that use them."), self)
        note.setWordWrap(True)
        self._rows.addWidget(note)
        self._value_row("fill", tr("Fill"), fill_names())
        self._check_row("adaptive", tr("Fit the linetype"))
        self._check_row("dithering", tr("Dither the colors"))
        automatic = (0, tr("Automatic"))
        self._value_row(
            "pen", tr("Pen no."), (automatic, *((n, str(n)) for n in range(1, PENS + 1)))
        )
        virtual = (automatic, *((n, str(n)) for n in range(1, VIRTUAL_PENS + 1)))
        self._value_row("virtual_pen", tr("Virtual pen"), virtual)
        self._rows = rows
        rows.addWidget(self.folded)
        self._unfold(False)
        rows.addStretch(1)
        area.setWidget(self.fields)
        return area

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        small(button, button.fontMetrics().horizontalAdvance(text) + 20, 26)
        button.clicked.connect(lambda: does())
        return button

    def _row(self, text: str, *widgets: QWidget) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(text, self)
        label.setFixedWidth(max(LABELS, label.sizeHint().width()) if text else LABELS)
        label.setBuddy(widgets[-1])
        row.addWidget(label)
        for widget in widgets:
            row.addWidget(widget, int(isinstance(widget, (ValueList, QSlider))))
        self._rows.addLayout(row)

    def _choice(self, key: str, name: str) -> ValueList:
        self.lists[key] = ValueList(key, name, self)
        return self.lists[key]

    def _value_row(self, what: str, name: str, values: Sequence[tuple[int, str]]) -> None:
        """A list of the numbers a table may say of ``what``."""
        choice = self._choice(what, name)

        def show() -> None:
            choice.put(values, self.edit.shared(lambda style: int(getattr(style, what))))

        choice.taken.connect(partial(self._take, what))
        self._shows.append(show)
        self._row(name, choice)

    def _take(self, what: str, value: object) -> None:
        if isinstance(value, int):
            self._do(lambda: self.edit.set_value(what, value))

    def _check_row(self, what: str, text: str) -> None:
        """A box for what a table says yes or no to, of all the colors."""
        check, some = Check(text, self), QLabel(self)
        check.setObjectName(f"plot_style_{what}")

        def show() -> None:
            said = self.edit.shared(lambda style: bool(getattr(style, what)))
            check.setChecked(said == (True,))
            some.setText(tr("in some") if len(said) > 1 else "")

        def click() -> None:
            # Of those that say both, all of them.
            on = self.edit.shared(lambda style: bool(getattr(style, what))) != (True,)
            self._do(lambda: self.edit.set_value(what, int(on)))

        check.clicked.connect(lambda _on: click())
        self._shows.append(show)
        self.checks[what] = check
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addSpacing(LABELS + 8)
        row.addWidget(check)
        row.addWidget(some)
        row.addStretch(1)
        self._rows.addLayout(row)

    def _color_row(self) -> None:
        #: The first inks the colors chosen come out in.
        self.inks = _Inks(self)
        choice = self._choice("color", tr("Color"))
        choice.taken.connect(self._take_color)
        self._shows.append(self._show_color)
        self._row(tr("Color"), self.inks, choice)

    def _gray_row(self) -> None:
        self._check_row("grayscale", tr("In grayscale"))

    def _show_color(self) -> None:
        said = self.edit.shared(lambda style: style.color)
        names = color_names()
        values: list[tuple[object, str]] = [("own", tr("The object's"))]
        values += [(rgb, name) for rgb, name in names.items()]
        for rgb in said[:1]:
            if len(said) == 1 and rgb is not None and rgb not in names:
                values.append((rgb, tr("RGB {values}", values=", ".join(map(str, rgb)))))
        values.append((MORE, tr("Choose color…")))
        self.lists["color"].put(values, ["own" if rgb is None else rgb for rgb in said])
        self.inks.follow(self.edit.shared(lambda style: style.ink))

    def _take_color(self, value: object) -> None:
        if value == MORE:
            said = self.edit.shared(lambda style: style.color)
            now = CadColor.from_rgb(*(said[0] or (0, 0, 0)))
            picker = ColorPickerDialog(now, allow_special=False, parent=self.window())
            run(picker, lambda: self._picked(picker.selected_color()))
        elif value == "own":
            self._do(lambda: self.edit.set_color(None))
        elif isinstance(value, tuple):
            red, green, blue = value
            self._do(lambda: self.edit.set_color((red, green, blue)))
        self._show()

    def _picked(self, color: CadColor) -> None:
        rgb = color.display_rgb((255, 255, 255))
        self._do(lambda: self.edit.set_color(rgb))

    def _screening_row(self) -> None:
        self.screening = QSlider(Qt.Orientation.Horizontal, self)
        self.screening.setRange(0, 100)
        self.screening.setSingleStep(5)
        self.screening.setPageStep(10)
        self.screening.setMinimumWidth(60)
        self.screening.setAccessibleName(tr("Screening"))
        self.percent = NumberField(0.0, parent=self)
        self.percent.setFixedWidth(64)
        self.percent.setAccessibleName(tr("Screening"))
        unit = QLabel(self)
        unit.setFixedWidth(unit.fontMetrics().horizontalAdvance(tr("several")) + 2)
        line = self.percent.lineEdit()

        def show() -> None:
            said = self.edit.shared(lambda style: style.screening)
            self.screening.blockSignals(True)
            self.screening.setValue(max(said))
            self.screening.blockSignals(False)
            if not line.isModified():
                line.setText(str(said[0]) if len(said) == 1 else "")
            unit.setText("%" if len(said) == 1 else tr("several"))

        def slid(value: int) -> None:
            line.setModified(False)
            self._do(lambda: self.edit.set_value("screening", value, dragged=True))

        def typed(_text: str) -> None:
            value = parse_number(line.text())
            if value is not None and 0 <= value <= 100:
                self._do(lambda: self.edit.set_value("screening", round(value), dragged=True))

        def left() -> None:
            line.setModified(False)
            self.edit.settle()
            self._show()

        self.screening.valueChanged.connect(slid)
        self.screening.sliderReleased.connect(self.edit.settle)
        line.textEdited.connect(typed)
        line.editingFinished.connect(left)
        self._shows.append(show)
        self._row(tr("Screening"), self.screening, self.percent, unit)

    def _width_row(self) -> None:
        choice = self._choice("width", tr("Lineweight"))

        def show() -> None:
            values: list[tuple[object, str]] = [("own", tr("The object's"))]
            values += [(width, width_text(width)) for width in self.edit.table.widths]
            values.append((MORE, tr("Edit widths…")))
            said = self.edit.shared(lambda style: style.width)
            choice.put(values, ["own" if width is None else width for width in said])

        def take(value: object) -> None:
            if value == MORE:
                self._edit_widths()
            elif value == "own":
                self._do(lambda: self.edit.set_width(None))
            elif isinstance(value, int):
                self._do(lambda: self.edit.set_width(value))
            show()

        choice.taken.connect(take)
        self._shows.append(show)
        self._row(tr("Lineweight"), choice)

    def _edit_widths(self) -> None:
        asked = WidthsDialog(self.edit.table.widths, self.edit.widths_used, self.window())
        run(asked, lambda: self._do(lambda: self.edit.set_widths(asked.widths)))

    def _unfold(self, on: bool) -> None:
        self.folded.setVisible(on)
        self.more.setText(f"{'▾' if on else '▸'} {tr('More properties')}")

    # What the table is

    def _general_page(self) -> QWidget:
        page = QWidget(self)
        rows = QVBoxLayout(page)
        rows.setContentsMargins(4, 8, 4, 0)
        rows.setSpacing(8)
        label = QLabel(tr("Description"), self)
        self.description = QLineEdit(self.edit.table.description, self)
        self.description.setMaxLength(255)
        self.description.textEdited.connect(
            lambda text: self._do(lambda: self.edit.set_description(text))
        )
        self.description.editingFinished.connect(self.edit.settle)
        label.setBuddy(self.description)
        rows.addWidget(label)
        rows.addWidget(self.description)
        facts = QGridLayout()
        facts.setHorizontalSpacing(12)
        facts.setVerticalSpacing(6)
        facts.setColumnStretch(1, 1)
        #: What is said of it.
        self.facts: dict[str, QLabel] = {}
        for row, (key, name) in enumerate(
            (
                ("file", tr("File")),
                ("folder", tr("Folder")),
                ("kind", tr("Type")),
                ("users", tr("Used by")),
                ("changed", tr("Changed")),
            )
        ):
            self.facts[key] = QLabel(self)
            self.facts[key].setWordWrap(True)
            facts.addWidget(QLabel(name, self), row, 0, Qt.AlignmentFlag.AlignTop)
            facts.addWidget(self.facts[key], row, 1)
        rows.addLayout(facts)
        scaling = QHBoxLayout()
        scaling.setSpacing(8)
        self.scaled = Check(tr("Scale the linetypes that are not ISO's, by"), self)
        self.scaled.clicked.connect(lambda _on: self._scale())
        self.factor = NumberField(0.0, zero=False, parent=self)
        self.factor.setFixedWidth(74)
        self.factor.setAccessibleName(tr("How many times as long"))
        self.factor.lineEdit().setText(format_number(self.edit.table.linetype_scale or 1.0))
        self.factor.lineEdit().textEdited.connect(lambda _text: self._scale())
        scaling.addWidget(self.scaled)
        scaling.addWidget(self.factor)
        scaling.addStretch(1)
        rows.addLayout(scaling)
        #: What no table changes, and how much of the sheet has it.
        self.true_colors = QLabel(self)
        self.true_colors.setWordWrap(True)
        rows.addWidget(self.true_colors)
        rows.addStretch(1)
        self._say_true_colors(0)
        self._shows.append(self._show_general)
        return page

    def _scale(self) -> None:
        value = parse_number(self.factor.lineEdit().text())
        if not self.scaled.isChecked():
            self._do(lambda: self.edit.set_linetype_scale(None))
        elif value is not None and value > 0.0:
            self._do(lambda: self.edit.set_linetype_scale(value))

    def _show_general(self) -> None:
        table, changed = self.edit.table, self.edit.changed_colors
        if self.description.text() != table.description and not self.description.hasFocus():
            self.description.setText(table.description)
        self.scaled.setChecked(table.linetype_scale is not None)
        self.factor.setEnabled(table.linetype_scale is not None)
        said = {
            "file": self.name,
            "folder": tr("The application's") if self._ours else str(self._tables.folder or ""),
            "kind": tr("By color (.ctb), 255 colors"),
            "users": ", ".join(self._users) or tr("No layout of this drawing"),
            "changed": tr("{count} of 255 colors", count=changed),
        }
        for key, text in said.items():
            self.facts[key].setText(text)

    def _say_true_colors(self, count: int) -> None:
        text = tr("True colors are in no table: they come out in their own color.")
        if count:
            text += " " + tr("Objects of this sheet with one: {count}.", count=count)
        self.true_colors.setText(text)

    # Which are chosen

    def show_colors(self, counts: Mapping[int, int], true_colors: int) -> None:
        """How many objects of the sheet have each color: those are listed
        first now, unless others were chosen meanwhile."""
        self._counts = counts
        self._say_true_colors(true_colors)
        self.show_all(not counts or self.edit.colors != (7,))

    def show_all(self, on: bool) -> None:
        """Lists every color, or those of the sheet."""
        self.of_sheet.setEnabled(bool(self._counts))
        self.every.setChecked(on)
        self.of_sheet.setChecked(not on)
        used = sorted(self._counts, key=lambda color: (-self._counts[color], color))
        listed = ALL if on else used
        self.list.rows.put(listed, self._counts)
        kept = [color for color in self.edit.colors if color in listed]
        self.edit.colors = tuple(kept or listed[:1])
        self.list.choose(self.edit.colors)
        self._show()

    def _list_clicked(self, on: bool, _checked: bool = False) -> None:
        self.show_all(on)

    def choose(self, colors: Collection[int], _checked: bool = False) -> None:
        """Chooses ``colors``, all of which are listed."""
        self.edit.colors = tuple(colors)
        self.edit.settle()
        self.show_all(not all(color in self.list.rows.colors for color in colors) or self.all)

    @property
    def all(self) -> bool:
        """Whether every color is listed."""
        return len(self.list.rows.colors) == len(ALL)

    def _chosen(self) -> None:
        colors = self.list.colors
        if not colors:
            # There is always one.
            self.list.choose(self.edit.colors)
            return
        self.edit.colors = colors
        self.edit.settle()
        self._show()

    # What is changed

    @property
    def table(self) -> CadPlotStyles:
        return self.edit.table

    def _do(self, change: Callable[[], None]) -> None:
        before = self.edit.table
        change()
        self._show()
        if self.edit.table != before:
            self.changed.emit()

    def _undo(self) -> None:
        self._do(self.edit.undo)

    def _show(self) -> None:
        """Shows what the colors chosen say."""
        for show in self._shows:
            show()
        colors = self.edit.colors
        self.which.setText(chosen_text(colors))
        for each, button in self.quick.items():
            button.setChecked(tuple(sorted(colors)) == each)
        self.undo.setEnabled(self.edit.can_undo)
        self.list.rows.follow(self.edit.table)
        style = self.edit.style(colors[0])
        if style.width is None:
            text = tr("{width}, the object's", width=width_text(round(self._usual * 100)))
        else:
            text = width_text(style.width)
        if len(colors) > 1:
            text = tr("The first: {what}", what=text)
        self.sample.follow(style, text)
        self.title.setText(tr("Plot style table: {name}", name=self.name))
        self.note.setText(
            tr("It came with the application: it is kept as yours.") if self._ours else ""
        )

    # Keeping it

    def _footer(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        self.save_as = QPushButton(tr("Save As…"), self)
        self.save_as.clicked.connect(self._save_as)
        #: Where one of ours is kept.
        self.note = QLabel(self)
        self.note.setWordWrap(True)
        self.ok = QPushButton(tr("OK"), self)
        self.ok.clicked.connect(self._accept)
        self.cancel = QPushButton(tr("Cancel"), self)
        self.cancel.clicked.connect(lambda: self.closed.emit())
        for button in (self.save_as, self.cancel):
            button.setAutoDefault(False)
        row.addWidget(self.save_as)
        row.addWidget(self.note, 1)
        row.addWidget(self.ok)
        row.addWidget(self.cancel)
        return row

    def _accept(self) -> None:
        name = self.name
        if self.table != self._kept:
            if self._ours:
                name = self._tables.free_name(tr("{name} mine", name=stem_of(name)))
            if not self._save(name):
                return
        self.closed.emit()

    def _save_as(self) -> None:
        suggested = self._tables.free_name(tr("{name} copy", name=stem_of(self.name)))
        asked = NameDialog(
            tr("Save Plot Style Table As"),
            tr("Save"),
            self._tables,
            suggested,
            parent=self.window(),
        )
        run(asked, lambda: self._save(asked.name))

    def _save(self, name: str) -> bool:
        try:
            self._tables.save(name, self.table)
        except OSError as error:
            QMessageBox.warning(
                self.window(),
                tr("Plot Style Table"),
                tr("{name} could not be written. {reason}", name=name, reason=str(error)),
            )
            return False
        if name != self.name:
            # Another, which nothing names yet.
            self._users = ()
        self.name, self._kept, self._ours = name, self.table, False
        self._show()
        self.saved.emit(name)
        return True


class _Inks(QWidget):
    """The colors something comes out in, side by side."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFixedSize(24, 24)
        self._inks: tuple[tuple[int, int, int], ...] = ()

    def follow(self, inks: tuple[tuple[int, int, int], ...]) -> None:
        self._inks = inks[:5]
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        wide = self.width() / max(1, len(self._inks))
        for at, ink in enumerate(self._inks):
            painter.fillRect(QRectF(at * wide, 0, wide, self.height()), QColor(*ink))
        painter.setPen(self.palette().placeholderText().color())
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


__all__ = ["LineSample", "PlotTableEditor", "ValueList"]
