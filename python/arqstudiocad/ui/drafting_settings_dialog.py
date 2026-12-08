"""Drafting Settings (DSETTINGS), as AutoCAD's, with two of its tabs.

- **Polar Tracking** (milestone 02.17): whether polar tracking is on
  (F10); its increment angle, AutoCAD's eight offered or any typed; the
  additional angles, up to ten, and whether they are used; whether object
  snap tracking follows only the horizontal and the vertical or every
  polar angle; whether angles are measured from the X axis or from the
  last segment.
- **Object Snap** (milestone 02.16): whether the running snaps are on
  (F3), whether object snap tracking is (F11), and which snaps, each with
  its AutoSnap marker, in AutoCAD's two columns, with Select All and Clear
  All.

OK gives the choice to the session's
:class:`~arqstudiocad.drafting.Drafting`; an angle that is not one keeps
the window open, saying which. Cancel leaves everything as it was."""

import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.drafting import POLAR_INCREMENTS, Drafting
from arqstudiocad.i18n import tr
from arqstudiocad.points import SNAP_KEYS
from arqstudiocad.tracking import MAX_ADDITIONAL, PolarSettings
from arqstudiocad.ui.number_format import number_locale, parse_number
from arqstudiocad.ui.snap_menu import marker_icon
from arqstudiocad.ui.viewport import snap_name

#: The first column's snaps, as AutoCAD's; the others go in the second.
FIRST_COLUMN = 8
#: The tabs the window opens at, by name.
POLAR_TAB = "polar"
OBJECT_SNAP_TAB = "object_snap"


def _degrees_text(radians: float) -> str:
    return number_locale().toString(round(math.degrees(radians), 9), "g", 10)


class DraftingSettingsDialog(QDialog):
    """The Polar Tracking and Object Snap tabs, set as ``drafting`` is."""

    def __init__(
        self, drafting: Drafting, parent: QWidget | None = None, tab: str = OBJECT_SNAP_TAB
    ) -> None:
        super().__init__(parent)
        self.setObjectName("drafting_settings_dialog")
        self.setWindowTitle(tr("Drafting Settings"))
        self._drafting = drafting
        polar_page = self._polar_page(drafting)

        self.osnap_box = QCheckBox(tr("Object Snap On (F3)"))
        self.osnap_box.setChecked(drafting.osnap)
        self.otrack_box = QCheckBox(tr("Object Snap Tracking On (F11)"))
        self.otrack_box.setChecked(drafting.otrack)
        switches = QHBoxLayout()
        switches.addWidget(self.osnap_box)
        switches.addWidget(self.otrack_box)

        modes = QGroupBox(tr("Object Snap modes"))
        grid = QGridLayout(modes)
        color = self.palette().text().color()
        ratio = self.devicePixelRatioF()
        self.snap_boxes: dict[str, QCheckBox] = {}
        for k, key in enumerate(SNAP_KEYS):
            box = QCheckBox(snap_name(key))
            box.setObjectName(key)
            box.setIcon(marker_icon(key, color, ratio))
            box.setChecked(key in drafting.snaps)
            self.snap_boxes[key] = box
            column, row = divmod(k, FIRST_COLUMN)
            grid.addWidget(box, row, column)

        self.select_all = QPushButton(tr("Select All"))
        self.select_all.clicked.connect(lambda: self._check_all(True))
        self.clear_all = QPushButton(tr("Clear All"))
        self.clear_all.clicked.connect(lambda: self._check_all(False))
        side = QVBoxLayout()
        side.addWidget(self.select_all)
        side.addWidget(self.clear_all)
        side.addStretch()
        body = QHBoxLayout()
        body.addWidget(modes, 1)
        body.addLayout(side)

        page = QWidget()
        page.setObjectName("object_snap_tab")
        page_layout = QVBoxLayout(page)
        page_layout.addLayout(switches)
        page_layout.addLayout(body)
        self.tabs = QTabWidget()
        # AutoCAD's order: Polar Tracking before Object Snap.
        self.tabs.addTab(polar_page, tr("Polar Tracking"))
        self.tabs.addTab(page, tr("Object Snap"))
        self.tabs.setCurrentWidget(polar_page if tab == POLAR_TAB else page)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(buttons)

    def _polar_page(self, drafting: Drafting) -> QWidget:
        """The Polar Tracking tab, as AutoCAD's."""
        polar = drafting.polar_settings
        self.polar_box = QCheckBox(tr("Polar Tracking On (F10)"))
        self.polar_box.setChecked(drafting.polar)

        self.increment_box = QComboBox()
        self.increment_box.setObjectName("increment_angle")
        self.increment_box.setEditable(True)
        for degrees in POLAR_INCREMENTS:
            self.increment_box.addItem(number_locale().toString(degrees, "g", 10))
        self.increment_box.setCurrentText(_degrees_text(polar.increment))
        self.additional_box = QCheckBox(tr("Additional angles"))
        self.additional_box.setChecked(polar.use_additional)
        self.additional_list = QListWidget()
        self.additional_list.setObjectName("additional_angles")
        for angle in polar.additional:
            self._add_angle(_degrees_text(angle))
        self.new_angle = QPushButton(tr("&New"))
        self.new_angle.clicked.connect(self._new_angle)
        self.delete_angle = QPushButton(tr("&Delete"))
        self.delete_angle.clicked.connect(self._delete_angle)
        self._enable_angle_buttons()

        angles = QGroupBox(tr("Polar Angle Settings"))
        grid = QGridLayout(angles)
        grid.addWidget(QLabel(tr("Increment angle:")), 0, 0)
        grid.addWidget(self.increment_box, 1, 0)
        grid.addWidget(self.additional_box, 2, 0)
        grid.addWidget(self.additional_list, 3, 0, 3, 1)
        grid.addWidget(self.new_angle, 3, 1)
        grid.addWidget(self.delete_angle, 4, 1)
        grid.setRowStretch(5, 1)

        self.orthogonal_only = QRadioButton(tr("Track orthogonally only"))
        self.all_polar = QRadioButton(tr("Track using all polar angle settings"))
        (self.all_polar if polar.track_all else self.orthogonal_only).setChecked(True)
        tracking = QGroupBox(tr("Object Snap Tracking Settings"))
        tracking_layout = QVBoxLayout(tracking)
        tracking_group = QButtonGroup(tracking)
        for button in (self.orthogonal_only, self.all_polar):
            tracking_group.addButton(button)
            tracking_layout.addWidget(button)

        self.absolute = QRadioButton(tr("Absolute"))
        self.relative = QRadioButton(tr("Relative to last segment"))
        (self.relative if polar.relative else self.absolute).setChecked(True)
        measurement = QGroupBox(tr("Polar Angle measurement"))
        measurement_layout = QVBoxLayout(measurement)
        measurement_group = QButtonGroup(measurement)
        for button in (self.absolute, self.relative):
            measurement_group.addButton(button)
            measurement_layout.addWidget(button)

        # What OK found that is not an angle.
        self.problem = QLabel()
        self.problem.setObjectName("polar_problem")
        self.problem.setWordWrap(True)

        side = QVBoxLayout()
        side.addWidget(tracking)
        side.addWidget(measurement)
        side.addStretch()
        body = QHBoxLayout()
        body.addWidget(angles, 1)
        body.addLayout(side, 1)
        page = QWidget()
        page.setObjectName("polar_tracking_tab")
        layout = QVBoxLayout(page)
        layout.addWidget(self.polar_box)
        layout.addLayout(body)
        layout.addWidget(self.problem)
        return page

    def _add_angle(self, text: str) -> QListWidgetItem:
        item = QListWidgetItem(text)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable)
        self.additional_list.addItem(item)
        return item

    def _new_angle(self) -> None:
        """New: an empty angle, edited in place, as AutoCAD's."""
        item = self._add_angle("")
        self.additional_list.setCurrentItem(item)
        self.additional_list.editItem(item)
        self._enable_angle_buttons()

    def _delete_angle(self) -> None:
        row = self.additional_list.currentRow()
        if row >= 0:
            self.additional_list.takeItem(row)
        self._enable_angle_buttons()

    def _enable_angle_buttons(self) -> None:
        count = self.additional_list.count()
        self.new_angle.setEnabled(count < MAX_ADDITIONAL)
        self.delete_angle.setEnabled(count > 0)

    def polar_chosen(self) -> PolarSettings | None:
        """The Polar Tracking tab's choice; None, saying why, when an
        angle is not one: the increment, more than nothing and less than a
        turn, or an additional angle (an empty one is left out)."""
        self.problem.clear()
        increment = parse_number(self.increment_box.currentText().strip())
        if increment is None or not 0.0 < increment < 360.0:
            self.problem.setText(
                tr("The increment angle must be a number of degrees above 0 and below 360.")
            )
            self.tabs.setCurrentIndex(0)
            self.increment_box.setFocus()
            return None
        additional = []
        for row in range(self.additional_list.count()):
            item = self.additional_list.item(row)
            text = item.text().strip()
            if not text:
                continue
            angle = parse_number(text)
            if angle is None or not math.isfinite(angle):
                self.problem.setText(tr("Not an angle: {text}", text=text))
                self.tabs.setCurrentIndex(0)
                self.additional_list.setCurrentItem(item)
                return None
            additional.append(math.radians(angle))
        return PolarSettings(
            math.radians(increment),
            tuple(additional),
            use_additional=self.additional_box.isChecked(),
            relative=self.relative.isChecked(),
            track_all=self.all_polar.isChecked(),
        )

    def chosen(self) -> frozenset[str]:
        return frozenset(key for key, box in self.snap_boxes.items() if box.isChecked())

    def accept(self) -> None:
        """OK: the session's drafting takes the choice, unless an angle is
        not one."""
        polar = self.polar_chosen()
        if polar is None:
            return
        self._drafting.set_polar_settings(polar)
        self._drafting.set_polar(self.polar_box.isChecked())
        self._drafting.set_snaps(self.chosen())
        self._drafting.set_osnap(self.osnap_box.isChecked())
        self._drafting.set_otrack(self.otrack_box.isChecked())
        super().accept()

    def _check_all(self, on: bool) -> None:
        for box in self.snap_boxes.values():
            box.setChecked(on)


def ask_drafting_settings(
    parent: QWidget | None, drafting: Drafting, tab: str = OBJECT_SNAP_TAB
) -> bool:
    """Shows the window, modal, at ``tab``; True if it was closed with OK."""
    dialog = DraftingSettingsDialog(drafting, parent, tab)
    return dialog.exec() == QDialog.DialogCode.Accepted
