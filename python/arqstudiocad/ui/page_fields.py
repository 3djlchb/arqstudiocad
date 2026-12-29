"""The fields of a page (ADR 0074 D11, C6): those of the window that plots, but
for a paper that is the sheet's own, its size and its margins with it. A sheet
on its own paper is as it is: it has neither a scale nor an offset."""

from functools import partial

from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QWidget

from arqstudiocad.core import CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import paper_name, valid_page
from arqstudiocad.page_setups import FILING, NONE, NORMAL, Margins, SheetPage
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.plotting import as_the_sheet
from arqstudiocad.ui.dialog_look import Choice, Fieldset, NumberField
from arqstudiocad.ui.number_format import parse_number
from arqstudiocad.ui.plot_fields import SAME, PlotFields, show_number

#: The papers with a button of their own.
BUTTONS = ("A4", "A3", "A2", "A1", "A0")


def margin_names() -> dict[str, tuple[str, Margins]]:
    """The margins offered: the name of each, and how wide they are."""
    return {
        "normal": (tr("Normal: 5 mm"), NORMAL),
        "none": (tr("None: all of the paper"), NONE),
        "filing": (tr("For filing: 25 mm at the left"), FILING),
    }


def margin_choices() -> list[str]:
    """What the list of margins offers."""
    return [*(name for name, _ in margin_names().values()), tr("Custom")]


class PageFields(PlotFields):
    """Fields over :attr:`page_now`, changed as they are."""

    def __init__(
        self,
        sheet: CadLayout,
        page: SheetPage,
        tables: PlotStyleLibrary,
        parent: QWidget | None = None,
    ) -> None:
        self._margins = page.paper[1]
        self._unsaid = page.unsaid
        super().__init__(sheet, page.paper, tables, page.how, parent)
        self.everywhere.hide()
        self.shown.setChecked(page.shown)
        self.own = page.paper[0]
        self.refresh()

    # The groups

    def _paper_group(self) -> Fieldset:
        group = Fieldset(tr("Paper"), self)
        quick = QHBoxLayout()
        quick.setSpacing(4)
        #: The papers most used, a button each.
        self.quick = QButtonGroup(self)
        for name in BUTTONS:
            button = QPushButton(name, self)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setStyleSheet("QPushButton { padding: 4px 0; min-width: 30px; }")
            button.clicked.connect(partial(self._choose_name, name))
            self.quick.addButton(button)
            quick.addWidget(button, 1)
        group.add(quick)
        self._add_paper(group)
        self.sides = [self._number(self._write_sides) for _ in range(2)]
        for field, name in zip(self.sides, (tr("Width"), tr("Height")), strict=True):
            field.setAccessibleName(name)
        wide, high = self.sides
        group.field(tr("Width"), wide, QLabel(tr("Height"), self), high)
        self._add_ways(group)
        self.margin = Choice("page.margins", self)
        for key, (name, _) in margin_names().items():
            self.margin.addItem(name, key)
        self.margin.addItem(tr("Custom"), "custom")
        self.margin.activated.connect(self._choose_margins)
        group.field(tr("Margins"), self.margin)
        #: Left, bottom, right and top.
        self.margins = [self._number(self._write_margins) for _ in range(4)]
        names = (tr("Left margin"), tr("Bottom margin"), tr("Right margin"), tr("Top margin"))
        for field, name in zip(self.margins, names, strict=True):
            field.setAccessibleName(name)
        left, bottom, right, top = self.margins
        # Left and right beside each other, and so are top and bottom.
        for one, first, other, second in (
            (tr("Left"), left, tr("Right"), right),
            (tr("Top"), top, tr("Bottom"), bottom),
        ):
            label = QLabel(other, self)
            label.setMinimumWidth(label.fontMetrics().horizontalAdvance(tr("Bottom")) + 4)
            group.field(one, first, label, second)
        return group

    def _options_group(self) -> Fieldset:
        group = super()._options_group()
        self.over = self._check(tr("Paper's own objects on top"), "paper_on_top")
        self.shown = self._check(tr("Plot styles while working"), "")
        self.shown.clicked.disconnect()
        self.shown.clicked.connect(lambda _on: self.change())
        for check in (self.over, self.shown):
            group.line(check)
        return group

    # What is chosen

    @property
    def page_now(self) -> SheetPage:
        """What is chosen."""
        paper = (self.own, self._margins)
        return SheetPage(paper, self.settings, self.shown.isChecked(), self._unsaid)

    @property
    def possible(self) -> bool:
        """Whether there may be such a page."""
        return valid_page(self.own, self._margins)

    def put(self, page: SheetPage) -> None:
        """Fills them with another page."""
        self.own, self._margins = page.paper
        self._unsaid = page.unsaid
        self.shown.setChecked(page.shown)
        self.settings = page.how
        self.change()

    def sheet_is(self, sheet: CadLayout) -> None:
        """The sheet with this page: its paper on it, and its unit."""
        self.place(sheet)
        self.refresh()

    def _give_paper(self, size: tuple[float, float]) -> None:
        self.own = size
        self.change()

    def _choose_name(self, name: str, _on: bool = False) -> None:
        self.paper.setCurrentIndex(self.paper.findData(name))
        self._choose_paper(self.paper.currentIndex())

    def _write_sides(self) -> None:
        size = _read(self.sides)
        if size is not None and min(size) > 0.0:
            self.own = size[0], size[1]
            self._write()

    def _choose_margins(self, index: int) -> None:
        found = margin_names().get(self.margin.itemData(index))
        if found is not None:
            self._margins = found[1]
            self.change()
            return
        self.margins[0].setFocus()
        self.margins[0].selectAll()

    def _write_margins(self) -> None:
        read = _read(self.margins)
        if read is not None and min(read) >= 0.0 and read != self._margins:
            left, bottom, right, top = read
            self._margins = left, bottom, right, top
            self._write()

    # Showing it

    def refresh(self) -> None:
        super().refresh()
        name = paper_name(self.own)
        self.quick.setExclusive(False)
        for button in self.quick.buttons():
            button.setChecked(button.text() == name)
        self.quick.setExclusive(True)
        values = (*self.own, *self._margins)
        for field, value in zip((*self.sides, *self.margins), values, strict=True):
            show_number(field, value)
        pairs = margin_names().items()
        same = (key for key, (_, wide) in pairs if _near(wide, self._margins))
        self.margin.setCurrentIndex(self.margin.findData(next(same, "custom")))
        self.over.setChecked(self.settings.paper_on_top)
        whole = as_the_sheet(self.settings)
        for widget in (self.fit, self.scale, self.each, self.center):
            widget.setEnabled(not whole)
        if whole:
            for field in self.offset:
                field.setEnabled(False)


def _read(fields: list[NumberField]) -> tuple[float, ...] | None:
    """The numbers in ``fields``; None when one is not."""
    values = [parse_number(field.lineEdit().text()) for field in fields]
    found = tuple(float(value) for value in values if value is not None)
    return found if len(found) == len(values) else None


def _near(one: Margins, other: Margins) -> bool:
    return all(abs(a - b) <= SAME for a, b in zip(one, other, strict=True))


__all__ = ["BUTTONS", "PageFields", "margin_choices", "margin_names"]
