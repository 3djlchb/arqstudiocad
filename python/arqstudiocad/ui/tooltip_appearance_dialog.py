"""Drafting Tooltip Appearance (ADR 0062 delivery 3), as AutoCAD's Tooltip
Appearance: the size (TOOLTIPSIZE) and the transparency
(TOOLTIPTRANSPARENCY) of the tooltips beside the cursor, and whether they
are for Dynamic Input's alone or for the snaps' and the tracking's too
(DYNTOOLTIPS), over a preview. The colors are the theme's."""

from dataclasses import replace

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QLabel,
    QRadioButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.dynamic_input import TOOLTIP_SIZES, TOOLTIP_TRANSPARENCIES, DynamicInput
from arqstudiocad.i18n import tr
from arqstudiocad.ui.overlay import Overlay, Stroke, paint, rgba
from arqstudiocad.ui.pointer_fields import PromptTip, TooltipLook, dynamic_input_items


class TooltipPreview(QWidget):
    """A prompt over crossing lines, so the transparency shows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.size_step = 0
        self.transparency = 0
        self.setMinimumSize(QSize(300, 80))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.fillRect(QRectF(self.rect()), self.palette().base())
        width, height = float(self.width()), float(self.height())
        out = Overlay()
        line = rgba(self.palette().text().color())
        for i in range(-4, 24):
            start = i * 20.0
            out.items.append(Stroke(((start, height), (start + height, 0.0)), line, 1.0))
        look = TooltipLook(self.font(), self.palette(), self.size_step, self.transparency)
        tip = PromptTip(tr("Specify next point"), options=True)
        corner = (4.0, height / 2 + look.metrics.height() / 2 + 15.0)
        dynamic_input_items(out, look, corner, (width, height), tip)
        paint(painter, out)
        painter.end()


class TooltipAppearanceDialog(QDialog):
    """The size, the transparency and what they are for."""

    def __init__(self, settings: DynamicInput, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("tooltip_appearance_dialog")
        self.setWindowTitle(tr("Drafting Tooltip Appearance"))
        self._settings = settings
        self.preview = TooltipPreview()
        self.size_box, size_slider = self._number(TOOLTIP_SIZES, settings.size)
        self.transparency_box, transparency_slider = self._number(
            TOOLTIP_TRANSPARENCIES, settings.transparency
        )
        self.transparency_box.setSuffix(" %")

        grid = QGridLayout()
        for row, (text, box, slider) in enumerate(
            (
                (tr("&Size:"), self.size_box, size_slider),
                (tr("T&ransparency:"), self.transparency_box, transparency_slider),
            )
        ):
            label = QLabel(text)
            label.setBuddy(box)
            grid.addWidget(label, row, 0)
            grid.addWidget(box, row, 1)
            grid.addWidget(slider, row, 2)

        apply_group = QGroupBox(tr("Apply to"))
        self.all_button = QRadioButton(tr("&All drafting tooltips"))
        self.own_button = QRadioButton(tr("&Dynamic Input tooltips only"))
        (self.all_button if settings.tooltips else self.own_button).setChecked(True)
        apply_layout = QVBoxLayout(apply_group)
        apply_layout.addWidget(self.all_button)
        apply_layout.addWidget(self.own_button)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.preview, 1)
        layout.addLayout(grid)
        layout.addWidget(apply_group)
        layout.addWidget(self.buttons)
        self._show()

    def _number(self, limits: tuple[int, int], value: int) -> tuple[QSpinBox, QSlider]:
        """A number's box and its slider, moving together."""
        box, slider = QSpinBox(), QSlider(Qt.Orientation.Horizontal)
        for widget in (box, slider):
            widget.setRange(*limits)
            widget.setValue(value)
        box.valueChanged.connect(slider.setValue)
        slider.valueChanged.connect(box.setValue)
        box.valueChanged.connect(self._show)
        return box, slider

    def _show(self) -> None:
        self.preview.size_step = self.size_box.value()
        self.preview.transparency = self.transparency_box.value()
        self.preview.update()

    def chosen(self) -> DynamicInput:
        """The settings as the dialog leaves them, the rest as they were."""
        return replace(
            self._settings,
            size=self.size_box.value(),
            transparency=self.transparency_box.value(),
            tooltips=1 if self.all_button.isChecked() else 0,
        )
