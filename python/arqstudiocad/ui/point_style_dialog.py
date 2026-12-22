"""The Point Style dialog (PTYPE, ADR 0066 D1), AutoCAD's: the twenty
figures PDMODE draws a point as, the point's size, and whether that size
is a percentage of the view's height or in drawing units (PDSIZE's sign).
The style is the drawing's: every point takes it."""

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands.points import POINT_MODES
from arqstudiocad.i18n import tr
from arqstudiocad.ui.number_format import with_cad_numbers

#: The size a figure's button shows it at, in pixels.
FIGURE_PIXELS = 44
#: The percentage of the view's height PDSIZE 0 stands for.
DEFAULT_PERCENT = 5.0
#: The smallest size the field takes, and the most digits it shows.
LEAST_SIZE = 0.0001
DECIMALS = 4


def figure_icon(mode: int, color: QColor) -> QIcon:
    """PDMODE ``mode``'s figure, as the dialog's button shows it."""
    pixmap = QPixmap(FIGURE_PIXELS, FIGURE_PIXELS)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.translate(FIGURE_PIXELS / 2, FIGURE_PIXELS / 2)
    pen = QPen(color)
    pen.setWidthF(1.4)
    painter.setPen(pen)
    half = 14.0
    base = mode & 31
    if base == 0:
        painter.setBrush(pen.color())
        painter.drawEllipse(QPointF(0, 0), 1.6, 1.6)
        painter.setBrush(Qt.BrushStyle.NoBrush)
    elif base == 2:
        painter.drawLine(QPointF(-half, 0), QPointF(half, 0))
        painter.drawLine(QPointF(0, -half), QPointF(0, half))
    elif base == 3:
        d = half * math.sqrt(0.5)
        painter.drawLine(QPointF(-d, -d), QPointF(d, d))
        painter.drawLine(QPointF(d, -d), QPointF(-d, d))
    elif base == 4:
        painter.drawLine(QPointF(0, 0), QPointF(0, -half))
    ring = half * math.sqrt(0.5)
    if mode & 32:
        painter.drawEllipse(QPointF(0, 0), ring, ring)
    if mode & 64:
        painter.drawRect(QRectF(-ring, -ring, 2 * ring, 2 * ring))
    painter.end()
    return QIcon(pixmap)


class PointStyleDialog(QDialog):
    """Twenty figures in AutoCAD's order (a dot, nothing, a cross, an X
    and a tick, each alone or in a circle, a square or both), the point's
    size, and whether it is relative to the screen or absolute."""

    def __init__(self, mode: int, size: float, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Point Style"))
        layout = QVBoxLayout(self)
        grid = QGridLayout()
        grid.setSpacing(6)
        self._figures = QButtonGroup(self)
        self._figures.setExclusive(True)
        color = self.palette().color(self.foregroundRole())
        for index, figure in enumerate(POINT_MODES):
            button = QToolButton(self)
            button.setCheckable(True)
            button.setIcon(figure_icon(figure, color))
            button.setIconSize(QSize(FIGURE_PIXELS, FIGURE_PIXELS))
            button.setFixedSize(QSize(FIGURE_PIXELS + 12, FIGURE_PIXELS + 12))
            button.setAccessibleName(f"PDMODE {figure}")
            button.setToolTip(f"PDMODE {figure}")
            self._figures.addButton(button, figure)
            grid.addWidget(button, index // 5, index % 5)
        layout.addLayout(grid)
        # The figure chosen stands out, as in AutoCAD's dialog.
        self.setStyleSheet(
            "QToolButton:checked { border: 2px solid palette(highlight);"
            " background: palette(dark); }"
        )
        chosen = self._figures.button(mode if mode in POINT_MODES else 0)
        chosen.setChecked(True)

        row = QHBoxLayout()
        label = QLabel(tr("Point Size:"), self)
        self._size = with_cad_numbers(QDoubleSpinBox(self))
        self._size.setDecimals(DECIMALS)
        self._size.setRange(LEAST_SIZE, 1e9)
        label.setBuddy(self._size)
        self._unit = QLabel(self)
        row.addWidget(label)
        row.addWidget(self._size)
        row.addWidget(self._unit)
        row.addStretch(1)
        layout.addLayout(row)

        self._relative = QRadioButton(tr("Set Size Relative to Screen"), self)
        self._absolute = QRadioButton(tr("Set Size in Absolute Units"), self)
        self._relative.toggled.connect(self._show_unit)
        layout.addWidget(self._relative)
        layout.addWidget(self._absolute)
        if size > 0.0:
            self._absolute.setChecked(True)
            self._size.setValue(size)
        else:
            self._relative.setChecked(True)
            self._size.setValue(-size if size < 0.0 else DEFAULT_PERCENT)
        self._show_unit()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _show_unit(self) -> None:
        self._unit.setText("%" if self._relative.isChecked() else tr("Units"))

    def figure_button(self, mode: int) -> QToolButton:
        """The button of PDMODE ``mode``'s figure."""
        button = self._figures.button(mode)
        assert isinstance(button, QToolButton)
        return button

    @property
    def size_field(self) -> QDoubleSpinBox:
        return self._size

    @property
    def relative(self) -> QRadioButton:
        return self._relative

    @property
    def absolute(self) -> QRadioButton:
        return self._absolute

    def chosen(self) -> tuple[int, float]:
        """PDMODE and PDSIZE as the dialog stands: a size relative to the
        screen is a negative PDSIZE."""
        size = self._size.value()
        return self._figures.checkedId(), -size if self._relative.isChecked() else size


def edit_point_style(
    mode: int, size: float, parent: QWidget | None = None
) -> tuple[int, float] | None:
    """Shows the Point Style dialog filled from PDMODE ``mode`` and PDSIZE
    ``size``: the style chosen, or None if it was cancelled."""
    dialog = PointStyleDialog(mode, size, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.chosen()
