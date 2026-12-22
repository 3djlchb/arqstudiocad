"""Drafting Settings' Dynamic Input tab (ADR 0062 D3, delivery 1), as
AutoCAD's: pointer input on or off (DYNMODE's part) and the next points'
format, polar or Cartesian (DYNPIFORMAT), relative or absolute
(DYNPICOORDS). Dimensional input and the prompts beside the cursor are
shown, not yet offered: they come with deliveries 2 and 3."""

from dataclasses import replace

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QGroupBox,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.dynamic_input import DIMENSIONAL, POINTER, DynamicInput
from arqstudiocad.i18n import tr


class DynamicInputTab(QWidget):
    """The tab, set as ``settings`` are."""

    def __init__(self, settings: DynamicInput, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dynamic_input_tab")
        self._settings = settings
        parts = abs(settings.mode)

        self.pointer_box = QCheckBox(tr("Enable Pointer Input"))
        self.pointer_box.setChecked(bool(parts & POINTER))
        self.format_group = QGroupBox(tr("Format for the next points"))
        self.polar_button = QRadioButton(tr("&Polar format"))
        self.cartesian_button = QRadioButton(tr("&Cartesian format"))
        self.relative_button = QRadioButton(tr("&Relative coordinates"))
        self.absolute_button = QRadioButton(tr("&Absolute coordinates"))
        (self.cartesian_button if settings.format else self.polar_button).setChecked(True)
        (self.absolute_button if settings.coords else self.relative_button).setChecked(True)
        # Two choices of two: each pair its own group.
        for pair in (
            (self.polar_button, self.cartesian_button),
            (self.relative_button, self.absolute_button),
        ):
            group = QButtonGroup(self)
            for button in pair:
                group.addButton(button)
        format_layout = QVBoxLayout(self.format_group)
        for button in (
            self.polar_button,
            self.cartesian_button,
            self.relative_button,
            self.absolute_button,
        ):
            format_layout.addWidget(button)
        self.pointer_box.toggled.connect(self.format_group.setEnabled)
        self.format_group.setEnabled(self.pointer_box.isChecked())

        # Shown as AutoCAD's tab has them, not offered yet.
        self.dimension_box = QCheckBox(tr("Enable Dimension Input where possible"))
        self.dimension_box.setChecked(bool(parts & DIMENSIONAL))
        self.prompt_box = QCheckBox(tr("Show command prompting near the cursor"))
        self.prompt_box.setChecked(True)
        later = []
        for box in (self.dimension_box, self.prompt_box):
            box.setEnabled(False)
            note = QLabel(tr("Coming later"))
            note.setEnabled(False)
            later.append(note)

        layout = QVBoxLayout(self)
        layout.addWidget(self.pointer_box)
        layout.addWidget(self.format_group)
        layout.addWidget(self.dimension_box)
        layout.addWidget(later[0])
        layout.addWidget(self.prompt_box)
        layout.addWidget(later[1])
        layout.addStretch()

    def chosen(self) -> DynamicInput:
        """The settings as the tab leaves them; dimensional input's part,
        and whether Dynamic Input is on, as they were."""
        chosen = self._settings.with_pointer(self.pointer_box.isChecked())
        return replace(
            chosen,
            coords=1 if self.absolute_button.isChecked() else 0,
            format=1 if self.cartesian_button.isChecked() else 0,
        )
