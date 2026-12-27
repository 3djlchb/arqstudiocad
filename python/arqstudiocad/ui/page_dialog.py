"""PAGESETUP's window (ADR 0072 D6): the paper of a layout, which way it lies
and its margins. The sheet behind changes as they are chosen; the printer and
the plot styles are shown as the drawing names them."""

from collections.abc import Callable
from functools import partial

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument, CadLayout
from arqstudiocad.i18n import tr
from arqstudiocad.layout_making import LONGEST, GivenPaper, device_text, paper_name, valid_page
from arqstudiocad.ui.app_style import Dropdown

#: The papers with a button of their own; the others are in a list.
BUTTONS = ("A4", "A3", "A2", "A1", "A0")
#: How far from the corner of the window it is over it opens.
CORNER = 24


class PageDialog(QDialog):
    """The page of ``layout``, or ``usual`` when it has none; ``show`` is told
    each one chosen, already turned."""

    def __init__(
        self,
        layout: CadLayout,
        usual: GivenPaper,
        show: Callable[[GivenPaper], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page_setup")
        self.setWindowTitle(tr("Page Setup: {name}", name=layout.name))
        self._show = show
        self._size, self._margins = usual
        if layout.paper_size is not None:
            self._size, self._margins = layout.paper_size, layout.margins
        #: What the sheet behind shows; None before the first change.
        self.shown: GivenPaper | None = None
        self._filling = False
        self._papers = dict(CadDocument.papers())
        rows = QVBoxLayout(self)
        rows.addWidget(QLabel(tr("Paper"), self))
        rows.addLayout(self._paper_row())
        rows.addWidget(QLabel(tr("Orientation"), self))
        rows.addLayout(self._orientation_row())
        grid = QGridLayout()
        self.sides = [self._field() for _ in range(2)]
        for column, (label, field) in enumerate(
            zip((tr("Width"), tr("Height")), self.sides, strict=True)
        ):
            grid.addWidget(QLabel(label, self), 0, 2 * column)
            grid.addWidget(field, 0, 2 * column + 1)
            field.setAccessibleName(label)
        self.margins = [self._field() for _ in range(4)]
        names = (tr("Left margin"), tr("Bottom margin"), tr("Right margin"), tr("Top margin"))
        # Left and right beside each other, and so are top and bottom.
        for (row, column), label, field in zip(
            ((1, 0), (2, 2), (1, 2), (2, 0)), names, self.margins, strict=True
        ):
            grid.addWidget(QLabel(label, self), row, column)
            grid.addWidget(field, row, column + 1)
            field.setAccessibleName(label)
        rows.addLayout(grid)
        #: Why what is written is not a page, when it is not.
        self.problem = QLabel(self)
        self.problem.setWordWrap(True)
        rows.addWidget(self.problem)
        read = QGridLayout()
        for row, (label, value) in enumerate(
            ((tr("Printer"), layout.printer), (tr("Plot styles"), layout.plot_styles))
        ):
            read.addWidget(QLabel(label, self), row, 0)
            read.addWidget(QLabel(device_text(value), self), row, 1)
        read.setColumnStretch(1, 1)
        rows.addLayout(read)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        rows.addWidget(self.buttons)
        self._refresh()

    def _paper_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.papers = QButtonGroup(self)
        self.papers.setExclusive(True)
        for number, name in enumerate(BUTTONS):
            button = QPushButton(name, self)
            button.setObjectName(f"paper_{name}")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(partial(self._choose_paper, name))
            self.papers.addButton(button, number)
            row.addWidget(button)
        self.others = Dropdown("page.papers", self)
        self.others.setAccessibleName(tr("Other papers"))
        self.others.addItem(tr("Other papers"), None)
        for name in self._papers:
            if name not in BUTTONS:
                self.others.addItem(name, name)
        self.others.addItem(tr("Custom"), "custom")
        self.others.activated.connect(self._choose_other)
        row.addWidget(self.others, 1)
        return row

    def _orientation_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        self.landscape = QPushButton(tr("Landscape"), self)
        self.portrait = QPushButton(tr("Portrait"), self)
        for button, lying in ((self.landscape, True), (self.portrait, False)):
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.clicked.connect(partial(self._turn, lying))
            row.addWidget(button)
        return row

    def _field(self) -> QDoubleSpinBox:
        field = QDoubleSpinBox(self)
        field.setRange(0.0, LONGEST)
        field.setDecimals(2)
        field.setSuffix(" mm")
        field.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        # The sheet follows a value once it is written, not each digit.
        field.setKeyboardTracking(False)
        field.valueChanged.connect(self._written)
        return field

    # What is chosen

    @property
    def page(self) -> GivenPaper:
        """The page as it is chosen now."""
        return self._size, self._margins

    @property
    def lying(self) -> bool:
        """Whether it lies down."""
        return self._size[0] > self._size[1]

    def _choose_paper(self, name: str, _on: bool = False) -> None:
        short, long = self._papers[name]
        self._change((long, short) if self.lying else (short, long), self._margins)

    def _choose_other(self, index: int) -> None:
        name = self.others.itemData(index)
        if name in self._papers:
            self._choose_paper(name)
        elif name == "custom":
            self.sides[0].setFocus()
            self.sides[0].selectAll()
        self._refresh()

    def _turn(self, lying: bool, _on: bool = False) -> None:
        width, height = self._size
        self._change((height, width) if lying != self.lying else (width, height), self._margins)

    def _written(self, _value: float) -> None:
        if self._filling:
            return
        left, bottom, right, top = (field.value() for field in self.margins)
        width, height = (field.value() for field in self.sides)
        self._change((width, height), (left, bottom, right, top))

    def _change(
        self, size: tuple[float, float], margins: tuple[float, float, float, float]
    ) -> None:
        self._size, self._margins = size, margins
        self._refresh()
        if valid_page(size, margins) and self.page != self.shown:
            self.shown = self.page
            self._show(self.page)

    def _refresh(self) -> None:
        """Shows what is chosen, and whether it may be."""
        name = paper_name(self._size)
        self._filling = True
        try:
            values = (*self._size, *self._margins)
            for field, value in zip((*self.sides, *self.margins), values, strict=True):
                field.setValue(value)
        finally:
            self._filling = False
        self.papers.setExclusive(False)
        for button in self.papers.buttons():
            button.setChecked(button.text() == name)
        self.papers.setExclusive(True)
        listed = "custom" if name is None else name
        self.others.setCurrentIndex(max(0, self.others.findData(listed)))
        self.landscape.setChecked(self.lying)
        self.portrait.setChecked(not self.lying)
        good = valid_page(self._size, self._margins)
        self.problem.setText("" if good else tr("The margins leave nothing to print on."))
        self.problem.setVisible(not good)
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(good)


def set_page(
    layout: CadLayout,
    usual: GivenPaper,
    show: Callable[[GivenPaper], None],
    parent: QWidget | None = None,
) -> bool:
    """Shows the window at a corner of ``parent``, the sheet in sight beside
    it; whether the page was accepted."""
    dialog = PageDialog(layout, usual, show, parent)
    if parent is not None:
        size = dialog.sizeHint()
        across = parent.width() - size.width() - CORNER
        dialog.move(parent.mapToGlobal(QPoint(max(0, across), parent.height() // 4)))
    return dialog.exec() == QDialog.DialogCode.Accepted
