"""How a sheet is plotted, as fields (ADR 0074 D1): its paper, its table, what
of it, at what scale, where and with what. The Plot window shows them beside
the view of the sheet."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands.plot_styles import outcome_text
from arqstudiocad.core import CadDocument, CadLayout, CadPlottedSheet
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import GivenPaper, paper_name
from arqstudiocad.model_plotting import fitting
from arqstudiocad.plot_sheets import box_of
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import PlotSettings, scale_text
from arqstudiocad.ui.dialog_look import Check, Choice, Fieldset, NumberField, align, small
from arqstudiocad.ui.number_format import format_number, parse_number

#: Our table that plots everything black.
MONOCHROME = "monochrome.ctb"
#: The scales offered: millimeters of paper for each of the sheet.
SCALES = (2.0, 1.0, 0.5, 0.2, 0.1)
#: How wide a field for a number is, and the column of labels, in pixels.
NUMBER, LABELS = 74, 58
#: How two scales, or two sides of a paper, may differ and be the same.
SAME = 1e-6
#: What the list of tables has besides them. No file can be called that.
NEW, MANAGE = "*new", "*manage"
#: How tall a small button is.
BUTTON = 26

type Box = tuple[float, float, float, float]


def area_names() -> dict[str, str]:
    """What of a sheet may be plotted, by its name in the settings."""
    return {
        "layout": tr("Layout"),
        "extents": tr("Extents"),
        "display": tr("Display"),
        "window": tr("Window"),
    }


def paper_names() -> list[str]:
    """The papers offered."""
    return [name for name, _ in CadDocument.papers()]


def scale_names() -> list[str]:
    """The scales offered."""
    return [scale_text(scale) for scale in SCALES]


class PlotFields(QWidget):
    """Fields over :attr:`settings`, changed as they are."""

    #: Something was changed by the user.
    changed = Signal()
    #: The window to plot is to be picked in the drawing.
    pick_wanted = Signal()
    #: A table is to be brought in, or given to every layout.
    bring_wanted, everywhere_wanted = Signal(), Signal()
    #: The table is to be edited, another made, or all of them looked after.
    edit_wanted, new_wanted, manage_wanted = Signal(), Signal(), Signal()

    def __init__(
        self,
        sheet: CadLayout,
        usual: GivenPaper,
        tables: PlotStyleLibrary,
        settings: PlotSettings,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tables = tables
        self.settings = settings
        #: The scales offered for the model, by name, and how one is said;
        #: whose window gives them.
        self.model_scales: Callable[[], list[tuple[str, float]]] = list
        self.model_scale_text: Callable[[float], str] = scale_text
        #: Whether it is known how long the model's unit is, asking for it.
        self.unit_known: Callable[[bool], bool] = lambda _asks: True
        #: What the screen shows of the model.
        self.shown_box: Box | None = None
        #: The sheet's own paper.
        self.own = sheet.paper_size or usual[0]
        self._usual = usual
        self.place(sheet)
        self._extents: Box | None = None
        self._scale = settings.scale or 1.0
        self._papers = dict(CadDocument.papers())
        #: The fields for numbers: one being written is left alone.
        self._numbers: list[NumberField] = []
        #: The columns, for a window to put its own groups in.
        self.columns = (QVBoxLayout(), QVBoxLayout())
        across = QHBoxLayout(self)
        across.setContentsMargins(0, 0, 0, 0)
        across.setSpacing(10)
        for column in self.columns:
            column.setSpacing(2)
            across.addLayout(column, 1)
        left, right = self.columns
        for group in (self._paper_group(), self._table_group()):
            left.addWidget(group)
        for group in (
            self._area_group(),
            self._scale_group(),
            self._offset_group(),
            self._options_group(),
        ):
            right.addWidget(group)
        left.addStretch(1)
        right.addStretch(1)
        self.refresh()

    def show_sheet(self, sheet: CadLayout, usual: GivenPaper, settings: PlotSettings) -> None:
        """Another ``sheet``, plotted like ``settings``; in silence."""
        self._leave()
        self.own = sheet.paper_size or usual[0]
        self.place(sheet)
        self._extents = None
        self.settings, self._scale = settings, settings.scale or 1.0
        self.refresh()

    def take(self, settings: PlotSettings) -> None:
        """Changes all of them, and says so."""
        self._leave()
        self.settings = settings
        self.refresh()
        self.changed.emit()

    def place(self, sheet: CadLayout) -> None:
        """Where the paper of ``sheet`` is on it, and its unit."""
        self._sheet_box = box_of(sheet, self.own)
        self._unit = sheet.unit
        self.of_model = sheet.is_model
        #: What of the page stays free, by itself.
        self.own_margins = self._usual[1] if sheet.paper_size is None else sheet.margins

    def fit_widths(self, window: QWidget, *more: QWidget) -> None:
        """Gives the groups of ``window`` one column of labels, and the fields
        their widths; the lists with long names, and ``more``, take what there
        is."""
        align(window, label_width=LABELS)
        for field in window.findChildren(NumberField):
            field.setFixedWidth(NUMBER)
        for wide in (self.table, self.paper, *more):
            wide.setMinimumWidth(120)
            wide.setMaximumWidth(16_777_215)
            wide.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    # The groups

    def _paper_group(self) -> Fieldset:
        group = Fieldset(tr("Paper"), self)
        self._add_paper(group)
        self._add_ways(group)
        return group

    def _add_paper(self, group: Fieldset) -> None:
        self.paper = Choice("plot.paper", self)
        self.paper.activated.connect(self._choose_paper)
        group.field(tr("Size"), self.paper)

    def _add_ways(self, group: Fieldset) -> None:
        """Which way it lies."""
        self.portrait = QRadioButton(tr("Portrait"), self)
        self.landscape = QRadioButton(tr("Landscape"), self)
        ways = QButtonGroup(self)
        for button, lying in ((self.portrait, False), (self.landscape, True)):
            ways.addButton(button)
            button.clicked.connect(partial(self._turn, lying))
        group.line(self.portrait, self.landscape)
        self.upside_down = self._check(tr("Turn 180°"), "upside_down")
        group.line(self.upside_down)

    def _table_group(self) -> Fieldset:
        group = Fieldset(tr("Plot style table"), self)
        self.table = Choice("plot.table", self)
        self.table.activated.connect(self._choose_table)
        self.edit = self._button(tr("Edit…"), self.edit_wanted.emit)
        group.field(tr("Table"), self.table)
        self.everywhere = self._button(tr("Use in every layout"), self.everywhere_wanted.emit)
        self.bring = self._button(tr("Bring in…"), self.bring_wanted.emit)
        group.line(self.edit, self.bring)
        group.line(self.everywhere)
        #: What the table does, or what was done with it.
        self.note = QLabel(self)
        self.note.setWordWrap(True)
        group.add(self.note)
        return group

    def _area_group(self) -> Fieldset:
        group = Fieldset(tr("Plot area"), self)
        self.area = Choice("plot.area", self)
        self.area.activated.connect(self._choose_area)
        group.field(tr("Plot"), self.area)
        #: The box plotted: from X and Y, to X and Y.
        self.box = [self._number(self._write_box) for _ in range(4)]
        names = (tr("From X"), tr("From Y"), tr("To X"), tr("To Y"))
        for field, name in zip(self.box, names, strict=True):
            field.setAccessibleName(name)
        for label, (x, y) in ((tr("From"), self.box[:2]), (tr("To"), self.box[2:])):
            group.field(label, QLabel("X", self), x, QLabel("Y", self), y)
            group.labels[-1].setBuddy(x)
        self.pick = self._button(tr("Pick in the drawing"), self.pick_wanted.emit)
        group.line(self.pick)
        return group

    def _scale_group(self) -> Fieldset:
        group = Fieldset(tr("Plot scale"), self)
        self.fit = Check(tr("Fit to the paper"), self)
        self.fit.clicked.connect(self._choose_fit)
        group.line(self.fit)
        self.scale = Choice("plot.scale", self)
        self.scale.activated.connect(self._choose_scale)
        group.field(tr("Scale"), self.scale)
        self.each = self._number(self._write_scale)
        self.each.setAccessibleName(tr("Millimeters of the drawing for each of paper"))
        group.field("1 mm =", self.each, QLabel(tr("mm of the drawing"), self))
        return group

    def _offset_group(self) -> Fieldset:
        group = Fieldset(tr("Plot offset"), self)
        self.center = Check(tr("Center on the paper"), self)
        self.center.clicked.connect(self._choose_center)
        group.line(self.center)
        self.offset = [NumberField(None, parent=self) for _ in range(2)]
        for field, name in zip(self.offset, (tr("Offset X"), tr("Offset Y")), strict=True):
            self._listen(field, self._write_offset)
            field.setAccessibleName(name)
        x, y = self.offset
        group.line(QLabel("X", self), x, QLabel("Y", self), y, QLabel("mm", self))
        return group

    def _options_group(self) -> Fieldset:
        group = Fieldset(tr("Plot options"), self)
        self.lineweights = self._check(tr("Lineweights"), "lineweights")
        self.scaled = self._check(tr("Scale lineweights with the sheet"), "scale_lineweights")
        self.styled = self._check(tr("Plot styles"), "styled")
        self.transparency = self._check(tr("Transparency"), "transparency")
        self.options = group
        for check in (self.lineweights, self.scaled, self.styled, self.transparency):
            group.line(check)
        return group

    def _check(self, text: str, name: str) -> Check:
        """A box for the setting ``name``."""
        check = Check(text, self)
        check.setObjectName(f"plot_{name}")
        check.clicked.connect(lambda on: self.change(**{name: on}))
        return check

    def _button(self, text: str, does: Callable[[], object]) -> QPushButton:
        button = QPushButton(text, self)
        button.setAutoDefault(False)
        small(button, button.fontMetrics().horizontalAdvance(text) + 24, BUTTON)
        button.clicked.connect(lambda: does())
        return button

    def _number(self, write: Callable[[], None]) -> NumberField:
        field = NumberField(None, parent=self)
        self._listen(field, write)
        return field

    def _listen(self, field: NumberField, write: Callable[[], None]) -> None:
        """Has ``write`` read ``field`` as it is typed; what is there once it
        is left is what was read."""
        self._numbers.append(field)
        field.lineEdit().textEdited.connect(lambda _text: write())
        field.lineEdit().editingFinished.connect(self._typed)

    # What is chosen

    def change(self, **changes: object) -> None:
        """Changes the settings and says so."""
        self._leave()
        self._write(**changes)

    def _leave(self) -> None:
        """No number is being written any more."""
        for field in self._numbers:
            field.lineEdit().setModified(False)

    def _typed(self) -> None:
        """A number was written, and left: a box from its far corner is
        turned about, and what is no number is what it was."""
        self._write_box(about=True)
        self._leave()
        self.refresh()

    def _write(self, **changes: object) -> None:
        self.settings = replace(self.settings, **changes)  # type: ignore[arg-type]
        self.refresh()
        self.changed.emit()

    @property
    def page(self) -> tuple[float, float]:
        """The paper it is plotted on, as it lies."""
        return self.settings.paper or self.own

    def _give_paper(self, size: tuple[float, float]) -> None:
        same = all(abs(a - b) <= SAME for a, b in zip(size, self.own, strict=True))
        self.change(paper=None if same else size, margins=None)

    def _choose_paper(self, index: int) -> None:
        name = self.paper.itemData(index)
        if name not in self._papers:
            self._give_paper(self.own)
            return
        short, long = self._papers[name]
        lying = self.page[0] > self.page[1]
        size = (long, short) if lying else (short, long)
        # The sheet's own may differ in what does not matter.
        self._give_paper(
            self.own if paper_name(self.own) == name and _lies(self.own) == lying else size
        )

    def _turn(self, lying: bool, _on: bool = False) -> None:
        if _lies(self.page) != lying:
            self._give_paper((self.page[1], self.page[0]))

    def _choose_table(self, index: int) -> None:
        name = self.table.itemData(index)
        if name not in (NEW, MANAGE):
            self.change(plot_styles=name)
            return
        self.refresh()
        (self.new_wanted if name == NEW else self.manage_wanted).emit()

    def _choose_area(self, index: int) -> None:
        key = self.area.itemData(index)
        if key == "window":
            self.refresh()
            self.pick_wanted.emit()
        elif key == "layout" and self.settings.paper is None:
            # Its own paper: as it is.
            self.change(area=key, scale=1.0, offset=(0.0, 0.0))
        else:
            self.change(area=key)

    def _write_box(self, about: bool = False) -> None:
        """The box as it is written; one from its far corner only when it may
        be turned ``about``: half written, 150 is 1."""
        if isinstance(self.settings.area, str):
            return
        values = [parse_number(field.lineEdit().text()) for field in self.box]
        if any(value is None for value in values):
            return
        x0, y0, x1, y1 = (float(value or 0.0) for value in values)
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        as_it_is = x0 < x1 and y0 < y1
        if (as_it_is or (about and x0 != x1 and y0 != y1)) and box != self.settings.area:
            self._write(area=box)

    def _choose_fit(self, on: bool) -> None:
        if on:
            self.change(scale=None, offset=None)
        elif not self.of_model:
            self.change(scale=1.0)
        elif self.unit_known(True):
            best = self.best_scale()
            self.change(scale=self._now() if best is None else best[1])
        else:
            self.refresh()

    def _choose_scale(self, index: int) -> None:
        scale = self.scale.itemData(index)
        if scale is None:
            return
        if self.of_model and not self.unit_known(True):
            self.refresh()
        else:
            self.change(scale=scale)

    def _write_scale(self) -> None:
        each = parse_number(self.each.lineEdit().text())
        if each is not None and each > 0.0:
            self._write(scale=1.0 / each)

    def _choose_center(self, on: bool) -> None:
        self.change(offset=None if on else (0.0, 0.0))

    def _write_offset(self) -> None:
        x, y = (parse_number(field.lineEdit().text()) for field in self.offset)
        if x is not None and y is not None:
            self._write(offset=(x, y))

    # Showing it

    @property
    def plotted_box(self) -> Box | None:
        """The part of the sheet that is plotted, in its units."""
        area = self.settings.area
        if area == "layout":
            return self._sheet_box
        if area == "display" and self.shown_box is not None:
            return self.shown_box
        return self._extents if isinstance(area, str) else area

    @property
    def plotted_size(self) -> tuple[float, float] | None:
        """How large that is, in millimeters of the sheet."""
        box = self.plotted_box
        if box is None:
            return None
        return (box[2] - box[0]) * self._unit, (box[3] - box[1]) * self._unit

    @property
    def room(self) -> tuple[float, float]:
        """How much of the paper a part of a sheet, or the model, has."""
        left, bottom, right, top = self.settings.margins or self.own_margins
        return self.page[0] - left - right, self.page[1] - bottom - top

    def best_scale(self) -> tuple[str, float] | None:
        """The largest scale offered at which the model fits, and its name."""
        size = self.plotted_size
        return None if size is None else fitting(self.model_scales(), size, self.room)

    def show_placed(self, placed: CadPlottedSheet | None, extents: Box | None) -> None:
        """How it came out: the scale it has when it is fitted."""
        self._extents = extents
        self._scale = self._scale if placed is None else placed.scale
        self.refresh()

    def refresh(self) -> None:
        """Shows the settings in the fields."""
        how = self.settings
        self._fill_papers()
        lying = _lies(self.page)
        self.landscape.setChecked(lying)
        self.portrait.setChecked(not lying)
        self.upside_down.setChecked(how.upside_down)
        self._fill_tables()
        window = not isinstance(how.area, str)
        self._fill_areas()
        self.area.setCurrentIndex(self.area.findData("window" if window else how.area))
        box = self.plotted_box
        for number, field in enumerate(self.box):
            show_number(field, None if box is None else box[number])
            field.setEnabled(window)
        self._fill_scales()
        self.fit.setChecked(how.scale is None)
        self.center.setChecked(how.offset is None)
        for field, value in zip(self.offset, how.offset or (0.0, 0.0), strict=True):
            show_number(field, value)
            field.setEnabled(how.offset is not None)
        # As AutoCAD: a table says how wide its lines are.
        self.lineweights.setChecked(how.lineweights or how.styled)
        self.lineweights.setEnabled(not how.styled)
        self.scaled.setChecked(how.scale_lineweights)
        self.scaled.setEnabled(not self.of_model and abs(self._now() - 1.0) > SAME)
        self.styled.setChecked(how.styled)
        self.transparency.setChecked(how.transparency)

    def _now(self) -> float:
        """The scale it comes out at."""
        return self._scale if self.settings.scale is None else self.settings.scale

    def _fill_areas(self) -> None:
        """The model has no sheet, and a sheet is not seen in part."""
        missing = "layout" if self.of_model else "display"
        if self.area.count() and self.area.findData(missing) < 0:
            return
        self.area.clear()
        for key, name in area_names().items():
            if key != missing:
                self.area.addItem(name, key)

    def _fill_papers(self) -> None:
        name = paper_name(self.page)
        own = paper_name(self.own)
        self.paper.clear()
        for each, (short, long) in self._papers.items():
            self.paper.addItem(f"{each} ({short:g} x {long:g} mm)", each)
        if own is None:
            wide, high = (round(side, 1) for side in sorted(self.own))
            self.paper.addItem(f"{tr('Custom')} ({wide:g} x {high:g} mm)", "own")
        self.paper.setCurrentIndex(max(0, self.paper.findData(name or "own")))

    def _fill_tables(self) -> None:
        now = self.settings.plot_styles
        names = self._tables.names()
        self.table.clear()
        self.table.addItem(tr("None: the drawing's colors"), "")
        for each in names:
            self.table.addItem(each, each)
        match self._tables.state(now):
            case "missing":
                self.table.addItem(tr("{name} (missing)", name=now), now)
            case "by_name":
                self.table.addItem(now, now)
            case _:
                pass
        known = {each.casefold(): each for each in names}
        at = self.table.findData(known.get(now.casefold(), now))
        if at < 0:
            # One of other programs that we have by another name.
            self.table.addItem(now, now)
            at = self.table.count() - 1
        self.table.insertSeparator(self.table.count())
        self.table.addItem(tr("New table…"), NEW)
        self.table.addItem(tr("Manage tables…"), MANAGE)
        self.table.setCurrentIndex(at)
        self.everywhere.setEnabled(bool(now))
        self.edit.setEnabled(self._tables.state(now) == "found")

    def say(self, text: str) -> None:
        """Under the table, what came of it."""
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def table_note(self) -> str:
        """What the table does to the colors."""
        match self._tables.state(self.settings.plot_styles):
            case "found" if self.settings.styled:
                return tr("True colors are not changed by the table.")
            case "by_name":
                return tr("Tables of named plot styles are not used yet.")
            case _:
                return tr("Each object comes out in its own color.")

    def _fill_scales(self) -> None:
        now = self._now()
        self.scale.clear()
        if self.of_model:
            offered, said = self.model_scales(), self.model_scale_text
        else:
            offered, said = [(scale_text(scale), scale) for scale in SCALES], scale_text
        listed = [scale for _, scale in offered if abs(scale - now) <= SAME * now]
        if not listed:
            known = not self.of_model or self.unit_known(False)
            self.scale.addItem(said(now) if known else "", None)
        for name, scale in offered:
            self.scale.addItem(name, scale)
        self.scale.setCurrentIndex(self.scale.findData(listed[0]) if listed else 0)
        self.each.setEnabled(not self.of_model or self.unit_known(False))
        show_number(self.each, 1.0 / now)


def bring_tables(
    files: Sequence[Path], tables: PlotStyleLibrary, parent: QWidget
) -> tuple[str | None, str]:
    """Brings ``files`` to the user's tables, asking before one takes the
    place of another; the first that is there now, and what to say."""
    first, said = None, []
    for file in files:
        outcome = tables.bring_in(file)
        if outcome == "taken":
            answer = QMessageBox.question(
                parent,
                tr("Bring in plot styles"),
                tr("You have another table called {name}. Replace it?", name=file.name),
            )
            if answer == QMessageBox.StandardButton.Yes:
                outcome = tables.bring_in(file, replace=True)
        if outcome in ("brought", "same") and first is None:
            first = file.name
        if outcome != "brought":
            said.append(outcome_text(file.name, outcome))
    return first, " ".join(said)


def show_number(field: NumberField, value: float | None) -> None:
    """``value`` in ``field``, unless the user is writing there."""
    text = "" if value is None else format_number(round(value, 4))
    line = field.lineEdit()
    if not line.isModified() and line.text() != text:
        line.setText(text)


def _lies(size: tuple[float, float]) -> bool:
    return size[0] > size[1]
