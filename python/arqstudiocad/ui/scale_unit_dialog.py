"""What a unit of the model is, asked once when the scales of a layout need it
and the drawing does not say it, or says what cannot be (ADR 0072 D5, P3):
each choice with how large the model would be. What is said is kept for
all that measures paper or a real thing (ADR 0073 D10); the drawing's own
units are not touched, though they may be corrected from here."""

import math
from typing import Literal

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadDocument
from arqstudiocad.i18n import tr
from arqstudiocad.layout_viewports import SCALE_UNITS, unit_names
from arqstudiocad.ui.number_format import format_number

#: How many millimeters each unit is, and how it is written.
SIZES = {4: (1.0, "mm"), 5: (10.0, "cm"), 6: (1000.0, "m"), 2: (304.8, "ft"), 1: (25.4, "in")}
#: How long the plan of a building usually is, in millimeters.
USUAL = 20_000.0


def likely_unit(longest: float) -> int:
    """The unit, of the metric ones, that has a model with this longest side
    nearest to the size of a building."""
    if longest <= 0.0:
        return 4
    return min((6, 5, 4), key=lambda unit: abs(math.log(longest * SIZES[unit][0] / USUAL)))


class ScaleUnitDialog(QDialog):
    """Five units, the likely one chosen."""

    def __init__(self, document: CadDocument, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Unit of the Model"))
        #: Whether the drawing's units are to be corrected instead.
        self.corrects = False
        layout = QVBoxLayout(self)
        question = QLabel(tr("What is one unit of this drawing? The scales need it."), self)
        layout.addWidget(question)
        bounds = document.model_bounds
        size = (0.0, 0.0) if bounds is None else (bounds.width, bounds.height)
        likely = document.scale_unit or likely_unit(max(size))
        grid = QGridLayout()
        self._units = QButtonGroup(self)
        names = unit_names()
        for row, unit in enumerate(SCALE_UNITS):
            button = QRadioButton(names[unit], self)
            button.setChecked(unit == likely)
            self._units.addButton(button, unit)
            grid.addWidget(button, row, 0)
            if max(size) > 0.0:
                across, up = (format_number(round(side, 2)) for side in size)
                short = SIZES[unit][1]
                shown = tr("The model is {size}", size=f"{across} x {up} {short}")
                grid.addWidget(QLabel(shown, self), row, 1)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        note = QLabel(
            tr(
                "It is kept with the drawing, for its scales, hatches and new layouts: "
                "its units do not change."
            ),
            self,
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        #: Opens the drawing's units instead.
        self.units_button = buttons.addButton(
            tr("Drawing Units…"), QDialogButtonBox.ButtonRole.ActionRole
        )
        self.units_button.clicked.connect(self._correct)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _correct(self) -> None:
        self.corrects = True
        self.accept()

    @property
    def unit(self) -> int:
        """The one chosen, as INSUNITS numbers it."""
        return self._units.checkedId()

    def choose(self, unit: int) -> None:
        self._units.button(unit).setChecked(True)


def ask_scale_unit(
    document: CadDocument, parent: QWidget | None = None
) -> int | Literal["units"] | None:
    """The unit chosen; ``"units"`` to correct the drawing's; None for none."""
    dialog = ScaleUnitDialog(document, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return "units" if dialog.corrects else dialog.unit
