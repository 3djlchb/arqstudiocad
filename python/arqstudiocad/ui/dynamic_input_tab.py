"""Drafting Settings' Dynamic Input tab (ADR 0062 D3), as AutoCAD's:
pointer input and dimensional input on or off (DYNMODE's parts) and the
next points' format, polar or Cartesian (DYNPIFORMAT), relative or absolute
(DYNPICOORDS), the command's prompt beside the cursor (DYNPROMPT), and the
drafting tooltips' appearance in a dialog of its own."""

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QGroupBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.dynamic_input import DIMENSIONAL, POINTER, DynamicInput
from arqstudiocad.i18n import tr
from arqstudiocad.ui.tooltip_appearance_dialog import TooltipAppearanceDialog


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

        self.dimension_box = QCheckBox(tr("Enable Dimension Input where possible"))
        self.dimension_box.setChecked(bool(parts & DIMENSIONAL))
        self.prompt_box = QCheckBox(tr("Show command prompting near the cursor"))
        self.prompt_box.setChecked(bool(settings.prompt))
        self.appearance_button = QPushButton(tr("Drafting &Tooltip Appearance…"))
        self.appearance_button.clicked.connect(self._edit_appearance)

        layout = QVBoxLayout(self)
        layout.addWidget(self.pointer_box)
        layout.addWidget(self.format_group)
        layout.addWidget(self.dimension_box)
        layout.addWidget(self.prompt_box)
        layout.addWidget(self.appearance_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch()

    def _edit_appearance(self) -> None:
        """The tooltips' size and transparency: taken with the tab's OK."""
        dialog = TooltipAppearanceDialog(self._settings, self)
        if dialog.exec():
            self._settings = dialog.chosen()

    def chosen(self) -> DynamicInput:
        """The settings as the tab leaves them; whether Dynamic Input is on,
        as it was."""
        chosen = self._settings.with_part(POINTER, self.pointer_box.isChecked())
        chosen = chosen.with_part(DIMENSIONAL, self.dimension_box.isChecked())
        return replace(
            chosen,
            coords=1 if self.absolute_button.isChecked() else 0,
            format=1 if self.cartesian_button.isChecked() else 0,
            prompt=1 if self.prompt_box.isChecked() else 0,
        )
