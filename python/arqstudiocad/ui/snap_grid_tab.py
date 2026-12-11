"""Drafting Settings' Snap and Grid tab (milestone 02.18), as AutoCAD's.

Left, the snap: on (F9); its X and Y spacing, kept equal if asked; the
polar distance (POLARDIST), for PolarSnap; its type, grid snap,
rectangular or isometric, or PolarSnap. Right, the grid: on (F7); its X
and Y spacing (0 follows the snap's) and a major line every so many; how
it behaves, adaptive and subdividing, beyond the limits, following the
dynamic UCS. AutoCAD's Grid style group (dots in 2D model space, the
block editor, layouts) is left out: the grid is drawn with lines only.

The snap and the grid are the active drawing's, the type and the polar
distance the user's. With no drawing open, only those two can change.
Isometric, the X spacings are not used, as AutoCAD's: they are disabled.
"""

import math
from dataclasses import dataclass

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands.grid import MAJOR_RANGE
from arqstudiocad.core import CadGridSnap
from arqstudiocad.i18n import tr
from arqstudiocad.snapping import SnapType
from arqstudiocad.ui.number_format import number_locale, parse_number


def _text(value: float) -> str:
    """A value as the window shows it: ten significant digits."""
    return number_locale().toString(float(value), "g", 10)


@dataclass(frozen=True, slots=True)
class SnapGridChoice:
    """What the tab's OK gives: the drawing's settings (None with no
    drawing open), and the user's snap type and polar distance."""

    settings: CadGridSnap | None
    snap_type: SnapType
    polar_distance: float


class SnapGridTab(QWidget):
    """The tab, set as ``settings`` (the active drawing's, or None),
    ``snap_type`` and ``polar_distance`` are."""

    def __init__(
        self,
        settings: CadGridSnap | None,
        snap_type: SnapType,
        polar_distance: float,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("snap_grid_tab")
        self._settings = settings
        self._polar_distance = polar_distance
        shown = settings if settings is not None else CadGridSnap()

        def field(name: str, value: float) -> QLineEdit:
            edit = QLineEdit(_text(value))
            edit.setObjectName(name)
            return edit

        # The snap.
        self.snap_box = QCheckBox(tr("Snap On (F9)"))
        self.snap_box.setChecked(shown.snap)
        self.snap_x = field("snap_x", shown.snap_spacing[0])
        self.snap_y = field("snap_y", shown.snap_spacing[1])
        self.equal_box = QCheckBox(tr("Equal X and Y spacing"))
        self.equal_box.setChecked(shown.snap_spacing[0] == shown.snap_spacing[1])
        self.snap_x.textEdited.connect(lambda text: self._keep_equal(self.snap_y, text))
        self.snap_y.textEdited.connect(lambda text: self._keep_equal(self.snap_x, text))
        self.equal_box.toggled.connect(lambda on: self._keep_equal(self.snap_y, self.snap_x.text()))
        snap_spacing = QGroupBox(tr("Snap spacing"))
        form = QFormLayout(snap_spacing)
        form.addRow(tr("Snap X spacing:"), self.snap_x)
        form.addRow(tr("Snap Y spacing:"), self.snap_y)
        form.addRow(self.equal_box)

        self.polar_distance = field("polar_distance", polar_distance)
        polar_spacing = QGroupBox(tr("Polar spacing"))
        polar_form = QFormLayout(polar_spacing)
        polar_form.addRow(tr("Polar distance:"), self.polar_distance)

        self.grid_snap = QRadioButton(tr("Grid snap"))
        self.rectangular = QRadioButton(tr("Rectangular snap"))
        self.isometric = QRadioButton(tr("Isometric snap"))
        self.polar_snap = QRadioButton(tr("PolarSnap"))
        (self.polar_snap if snap_type == "polar" else self.grid_snap).setChecked(True)
        (self.isometric if shown.isometric else self.rectangular).setChecked(True)
        snap_type_box = QGroupBox(tr("Snap type"))
        type_layout = QVBoxLayout(snap_type_box)
        kinds = QButtonGroup(snap_type_box)
        styles = QButtonGroup(snap_type_box)
        for button in (self.grid_snap, self.polar_snap):
            kinds.addButton(button)
        for button in (self.rectangular, self.isometric):
            styles.addButton(button)
        type_layout.addWidget(self.grid_snap)
        for button in (self.rectangular, self.isometric):
            indented = QHBoxLayout()
            indented.addSpacing(20)
            indented.addWidget(button)
            type_layout.addLayout(indented)
        type_layout.addWidget(self.polar_snap)

        left = QVBoxLayout()
        left.addWidget(self.snap_box)
        left.addWidget(snap_spacing)
        left.addWidget(polar_spacing)
        left.addWidget(snap_type_box)
        left.addStretch()

        # The grid.
        self.grid_box = QCheckBox(tr("Grid On (F7)"))
        self.grid_box.setChecked(shown.grid)
        self.grid_x = field("grid_x", shown.grid_spacing[0])
        self.grid_y = field("grid_y", shown.grid_spacing[1])
        self.major = field("grid_major", shown.grid_major)
        grid_spacing = QGroupBox(tr("Grid spacing"))
        grid_form = QFormLayout(grid_spacing)
        grid_form.addRow(tr("Grid X spacing:"), self.grid_x)
        grid_form.addRow(tr("Grid Y spacing:"), self.grid_y)
        grid_form.addRow(tr("Major line every:"), self.major)

        self.adaptive = QCheckBox(tr("Adaptive grid"))
        self.adaptive.setChecked(shown.adaptive)
        self.subdivide = QCheckBox(tr("Allow subdivision below grid spacing"))
        self.subdivide.setChecked(shown.subdivide)
        self.beyond = QCheckBox(tr("Display grid beyond Limits"))
        self.beyond.setChecked(shown.beyond_limits)
        self.follow = QCheckBox(tr("Follow Dynamic UCS"))
        self.follow.setChecked(shown.follow_ucs)
        behavior = QGroupBox(tr("Grid behavior"))
        behavior_layout = QVBoxLayout(behavior)
        behavior_layout.addWidget(self.adaptive)
        indented = QHBoxLayout()
        indented.addSpacing(20)
        indented.addWidget(self.subdivide)
        behavior_layout.addLayout(indented)
        behavior_layout.addWidget(self.beyond)
        behavior_layout.addWidget(self.follow)

        right = QVBoxLayout()
        right.addWidget(self.grid_box)
        right.addWidget(grid_spacing)
        right.addWidget(behavior)
        right.addStretch()

        # What OK found that is not a value the drawing can keep.
        self.problem = QLabel()
        self.problem.setObjectName("snap_grid_problem")
        self.problem.setWordWrap(True)
        self.no_drawing = QLabel(
            tr("Open a drawing for its snap and grid. Snap type and polar distance are yours.")
        )
        self.no_drawing.setWordWrap(True)
        self.no_drawing.setVisible(settings is None)

        columns = QHBoxLayout()
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.addWidget(self.no_drawing)
        layout.addLayout(columns)
        layout.addWidget(self.problem)

        self._drawing_widgets: tuple[QWidget, ...] = (
            self.snap_box,
            snap_spacing,
            self.rectangular,
            self.isometric,
            self.grid_box,
            grid_spacing,
            behavior,
        )
        for button in (self.grid_snap, self.polar_snap, self.rectangular, self.isometric):
            button.toggled.connect(lambda _on: self._enable())
        self.adaptive.toggled.connect(lambda _on: self._enable())
        self._enable()

    def _keep_equal(self, other: QLineEdit, text: str) -> None:
        """Equal X and Y spacing: one typed, the other follows."""
        if self.equal_box.isChecked():
            other.setText(text)

    def _enable(self) -> None:
        """What applies now, as AutoCAD's: the polar distance for
        PolarSnap; the styles for grid snap; the X spacings and Equal for
        a rectangular snap; subdivision for an adaptive grid; and the
        drawing's settings while one is open."""
        drawing = self._settings is not None
        for widget in self._drawing_widgets:
            widget.setEnabled(drawing)
        polar = self.polar_snap.isChecked()
        iso = self.isometric.isChecked()
        self.polar_distance.setEnabled(polar)
        self.rectangular.setEnabled(drawing and not polar)
        self.isometric.setEnabled(drawing and not polar)
        for widget in (self.snap_x, self.equal_box, self.grid_x):
            widget.setEnabled(drawing and not iso)
        self.subdivide.setEnabled(drawing and self.adaptive.isChecked())

    def _number(self, edit: QLineEdit, least: float, above: bool) -> float | None:
        """``edit``'s value, finite and above ``least`` (or at least it);
        None, saying why and focusing it, when it is not."""
        value = parse_number(edit.text().strip())
        good = value is not None and math.isfinite(value)
        if good and value is not None:
            good = value > least if above else value >= least
        if not good or value is None:
            self.problem.setText(
                tr("Type a number greater than zero.")
                if above
                else tr("Type a number zero or greater.")
            )
            edit.setFocus()
            edit.selectAll()
            return None
        return value

    def chosen(self) -> SnapGridChoice | None:
        """The tab's choice; None, saying why, when a value is not one the
        drawing can keep: a snap spacing above 0, a grid spacing and a
        polar distance of 0 or more, a major line every 1 to 100. With grid
        snap, the polar distance, disabled, is kept as it was."""
        self.problem.clear()
        snap_type: SnapType = "polar" if self.polar_snap.isChecked() else "grid"
        # Disabled with grid snap, the polar distance is not read: it stays.
        distance: float | None = self._polar_distance
        if snap_type == "polar":
            distance = self._number(self.polar_distance, 0.0, above=False)
        if distance is None:
            return None
        if self._settings is None:
            return SnapGridChoice(None, snap_type, distance)
        snap_x = self._number(self.snap_x, 0.0, above=True)
        snap_y = None if snap_x is None else self._number(self.snap_y, 0.0, above=True)
        grid_x = None if snap_y is None else self._number(self.grid_x, 0.0, above=False)
        grid_y = None if grid_x is None else self._number(self.grid_y, 0.0, above=False)
        if snap_x is None or snap_y is None or grid_x is None or grid_y is None:
            return None
        low, high = MAJOR_RANGE
        major = parse_number(self.major.text().strip())
        if major is None or not major.is_integer() or not low <= major <= high:
            self.problem.setText(tr("Type a whole number from 1 to 100."))
            self.major.setFocus()
            self.major.selectAll()
            return None
        settings = self._settings.replace(
            snap=self.snap_box.isChecked(),
            snap_spacing=(snap_x, snap_y),
            isometric=self.isometric.isChecked(),
            grid=self.grid_box.isChecked(),
            grid_spacing=(grid_x, grid_y),
            grid_major=int(major),
            adaptive=self.adaptive.isChecked(),
            subdivide=self.subdivide.isChecked() and self.adaptive.isChecked(),
            beyond_limits=self.beyond.isChecked(),
            follow_ucs=self.follow.isChecked(),
        )
        return SnapGridChoice(settings, snap_type, distance)


__all__ = ["SnapGridChoice", "SnapGridTab"]
