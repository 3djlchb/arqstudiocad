"""Drafting Settings (DSETTINGS), as AutoCAD's, with four of its tabs.

- **Snap and Grid** (milestone 02.18): the active drawing's snap and grid,
  and the user's snap type and polar distance
  (:mod:`arqstudiocad.ui.snap_grid_tab`).
- **Polar Tracking** (milestone 02.17): whether polar tracking is on
  (F10); its increment angle, the status bar's nine offered or any typed;
  the additional angles, up to ten, typed in a field and added with Add or
  Enter, shown in degrees, each with its own check box to turn it off and
  on, edited by a double click, removed with Delete, and whether they are
  used, which adding one turns on (maintainer, 2026-12-10); one the POLAR
  menu offers as an increment is refused, so the menu never lists an
  angle twice (maintainer, 2026-12-10); whether object
  snap tracking follows only the horizontal and the vertical or every
  polar angle; whether angles are measured from the X axis or from the
  last segment.
- **Object Snap** (milestone 02.16): whether the running snaps are on
  (F3), whether object snap tracking is (F11), and which snaps, each with
  its AutoSnap marker, in AutoCAD's two columns, with Select All and Clear
  All.
- **Dynamic Input** (ADR 0062): pointer input on or off, and the next
  points' format (:mod:`arqstudiocad.ui.dynamic_input_tab`).

OK gives the choice to the session's
:class:`~arqstudiocad.drafting.Drafting`, and the drawing's snap and grid
to whoever opened the window (:attr:`DraftingSettingsDialog.grid_snap`);
a value that is not one keeps the window open, saying which. Cancel
leaves everything as it was."""

import math

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.core import CadGridSnap
from arqstudiocad.drafting import POLAR_INCREMENTS, Drafting
from arqstudiocad.i18n import tr
from arqstudiocad.points import SNAP_KEYS
from arqstudiocad.tracking import MAX_ADDITIONAL, PolarSettings
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.custom_mark import MarkDelegate
from arqstudiocad.ui.dynamic_input_tab import DynamicInputTab
from arqstudiocad.ui.number_format import number_locale, parse_number
from arqstudiocad.ui.snap_grid_tab import SnapGridTab
from arqstudiocad.ui.snap_menu import marker_icon
from arqstudiocad.ui.viewport import snap_name

#: The first column's snaps, as AutoCAD's; the others go in the second.
FIRST_COLUMN = 8
#: The tabs the window opens at, by name.
SNAP_GRID_TAB = "snap_grid"
POLAR_TAB = "polar"
OBJECT_SNAP_TAB = "object_snap"
DYNAMIC_INPUT_TAB = "dynamic_input"


def _degrees_text(radians: float) -> str:
    return number_locale().toString(round(math.degrees(radians), 9), "g", 10)


def _offered_increment(degrees: float) -> str | None:
    """Why an additional angle is refused when the POLAR menu offers it as
    an increment already, within a turn; None when it does not."""
    within = degrees % 360.0
    for offered in POLAR_INCREMENTS:
        if math.isclose(within, offered, abs_tol=1e-9):
            return tr(
                "{angle}° is an increment the POLAR menu offers already.",
                angle=number_locale().toString(offered, "g", 10),
            )
    return None


def _degrees_from_text(text: str) -> float | None:
    """An angle in degrees as typed or shown in the list, ``33.5`` or
    ``33.5°``; None if it is not a finite number."""
    number = parse_number(text.strip().removesuffix("°").strip())
    return number if number is not None and math.isfinite(number) else None


class DraftingSettingsDialog(QDialog):
    """The Snap and Grid, Polar Tracking, Object Snap and Dynamic Input
    tabs, set as ``drafting`` and ``grid_snap``, the active drawing's (None
    with no drawing open), are."""

    def __init__(
        self,
        drafting: Drafting,
        parent: QWidget | None = None,
        tab: str = OBJECT_SNAP_TAB,
        *,
        grid_snap: CadGridSnap | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("drafting_settings_dialog")
        self.setWindowTitle(tr("Drafting Settings"))
        self._drafting = drafting
        #: The drawing's snap and grid as OK left them; None until then, or
        #: with no drawing open.
        self.grid_snap: CadGridSnap | None = None
        self.snap_grid_page = SnapGridTab(grid_snap, drafting.snap_type, drafting.polar_distance)
        polar_page = self.polar_page = self._polar_page(drafting)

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
        # AutoCAD's order: Snap and Grid, Polar Tracking, Object Snap.
        self.tabs.addTab(self.snap_grid_page, tr("Snap and Grid"))
        self.tabs.addTab(polar_page, tr("Polar Tracking"))
        self.tabs.addTab(page, tr("Object Snap"))
        self.dynamic_input_page = DynamicInputTab(drafting.dynamic_input)
        self.tabs.addTab(self.dynamic_input_page, tr("Dynamic Input"))
        pages = {
            SNAP_GRID_TAB: self.snap_grid_page,
            POLAR_TAB: polar_page,
            DYNAMIC_INPUT_TAB: self.dynamic_input_page,
        }
        self.tabs.setCurrentWidget(pages.get(tab, page))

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

        self.increment_box = Dropdown("drafting.increment")
        self.increment_box.setObjectName("increment_angle")
        self.increment_box.setEditable(True)
        for degrees in POLAR_INCREMENTS:
            self.increment_box.addItem(number_locale().toString(degrees, "g", 10))
        self.increment_box.setCurrentText(_degrees_text(polar.increment))
        self.additional_box = QCheckBox(tr("Use additional angles"))
        self.additional_box.setChecked(polar.use_additional)
        # An angle typed here goes to the list with Add, or Enter.
        self.angle_field = QLineEdit()
        self.angle_field.setObjectName("additional_angle_field")
        self.angle_field.setPlaceholderText(tr("e.g. 33.5"))
        self.angle_field.installEventFilter(self)
        self.angle_field.textChanged.connect(lambda _text: self._enable_angle_buttons())
        self.add_angle = QPushButton(tr("&Add"))
        self.add_angle.setAutoDefault(False)
        self.add_angle.clicked.connect(self._add_typed_angle)
        self.additional_list = QListWidget()
        self.additional_list.setObjectName("additional_angles")
        # Each additional angle is the user's own: the custom mark on its
        # right (ADR 0050 D6).
        self.additional_list.setItemDelegate(MarkDelegate(self.additional_list))
        for angle in polar.additional:
            self._add_angle(angle, angle not in polar.off)
        self.additional_list.itemSelectionChanged.connect(self._enable_angle_buttons)
        self.delete_angle = QPushButton(tr("&Delete"))
        self.delete_angle.setAutoDefault(False)
        self.delete_angle.clicked.connect(self._delete_angle)
        self.angle_count = QLabel()
        self.angle_count.setObjectName("additional_angle_count")
        self._enable_angle_buttons()

        angles = QGroupBox(tr("Polar Angle Settings"))
        grid = QGridLayout(angles)
        grid.addWidget(QLabel(tr("Increment angle:")), 0, 0, 1, 2)
        grid.addWidget(self.increment_box, 1, 0, 1, 2)
        grid.addWidget(self.additional_box, 2, 0, 1, 2)
        typed = QHBoxLayout()
        typed.addWidget(QLabel(tr("Angle:")))
        typed.addWidget(self.angle_field, 1)
        typed.addWidget(QLabel("°"))
        grid.addLayout(typed, 3, 0)
        grid.addWidget(self.add_angle, 3, 1)
        grid.addWidget(self.additional_list, 4, 0, 3, 1)
        grid.addWidget(self.delete_angle, 4, 1)
        grid.addWidget(self.angle_count, 5, 1)
        grid.setRowStretch(6, 1)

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

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        """Enter in the angle field adds the angle, not OK."""
        if (
            watched is self.angle_field
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            self._add_typed_angle()
            return True
        return super().eventFilter(watched, event)

    def _add_angle(self, radians: float, on: bool = True) -> QListWidgetItem:
        """An additional angle in the list, within a turn, in degrees,
        checked while it is tracked; a double click edits it."""
        item = QListWidgetItem(_degrees_text(radians % math.tau) + "°")
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEditable | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.additional_list.addItem(item)
        return item

    def _listed_degrees(self) -> list[float | None]:
        return [
            _degrees_from_text(self.additional_list.item(row).text())
            for row in range(self.additional_list.count())
        ]

    def _add_typed_angle(self) -> None:
        """Add: the angle typed goes to the list, and the additional
        angles are used; the field empties for the next one. One that is
        not an angle, is listed already or past the tenth says why."""
        text = self.angle_field.text()
        if not text.strip():
            self.angle_field.setFocus()
            return
        degrees = _degrees_from_text(text)
        if degrees is None:
            self.problem.setText(tr("Not an angle: {text}", text=text.strip()))
            self.angle_field.selectAll()
            return
        if self.additional_list.count() >= MAX_ADDITIONAL:
            self.problem.setText(tr("Up to {count} additional angles.", count=MAX_ADDITIONAL))
            return
        if (offered := _offered_increment(degrees)) is not None:
            self.problem.setText(offered)
            self.angle_field.selectAll()
            return
        listed = [d % 360.0 for d in self._listed_degrees() if d is not None]
        if any(math.isclose(degrees % 360.0, d, abs_tol=1e-9) for d in listed):
            self.problem.setText(tr("That angle is in the list already."))
            self.angle_field.selectAll()
            return
        self.problem.clear()
        item = self._add_angle(math.radians(degrees))
        self.additional_list.setCurrentItem(item)
        self.additional_box.setChecked(True)
        self.angle_field.clear()
        self.angle_field.setFocus()
        self._enable_angle_buttons()

    def _delete_angle(self) -> None:
        """Delete: the selected angle leaves the list."""
        row = self.additional_list.currentRow()
        if row >= 0 and self.additional_list.currentItem().isSelected():
            self.additional_list.takeItem(row)
        self._enable_angle_buttons()

    def _enable_angle_buttons(self) -> None:
        count = self.additional_list.count()
        self.add_angle.setEnabled(count < MAX_ADDITIONAL and bool(self.angle_field.text().strip()))
        self.delete_angle.setEnabled(bool(self.additional_list.selectedItems()))
        self.angle_count.setText(tr("{count} of {limit}", count=count, limit=MAX_ADDITIONAL))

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
            self.tabs.setCurrentWidget(self.polar_page)
            self.increment_box.setFocus()
            return None
        additional = []
        off = []
        for row in range(self.additional_list.count()):
            item = self.additional_list.item(row)
            text = item.text().strip()
            if not text:
                continue
            angle = _degrees_from_text(text)
            if angle is None:
                self.problem.setText(tr("Not an angle: {text}", text=text))
                self.tabs.setCurrentWidget(self.polar_page)
                self.additional_list.setCurrentItem(item)
                return None
            if (offered := _offered_increment(angle)) is not None:
                self.problem.setText(offered)
                self.tabs.setCurrentWidget(self.polar_page)
                self.additional_list.setCurrentItem(item)
                return None
            additional.append(math.radians(angle))
            if item.checkState() != Qt.CheckState.Checked:
                off.append(math.radians(angle))
        return PolarSettings(
            math.radians(increment),
            tuple(additional),
            use_additional=self.additional_box.isChecked(),
            off=tuple(off),
            relative=self.relative.isChecked(),
            track_all=self.all_polar.isChecked(),
        )

    def chosen(self) -> frozenset[str]:
        return frozenset(key for key, box in self.snap_boxes.items() if box.isChecked())

    def accept(self) -> None:
        """OK: the session's drafting takes the choice, unless an angle is
        not one."""
        snap_grid = self.snap_grid_page.chosen()
        if snap_grid is None:
            self.tabs.setCurrentWidget(self.snap_grid_page)
            return
        polar = self.polar_chosen()
        if polar is None:
            return
        self._drafting.set_snap_type(snap_grid.snap_type)
        self._drafting.set_polar_distance(snap_grid.polar_distance)
        self.grid_snap = snap_grid.settings
        self._drafting.set_polar_settings(polar)
        self._drafting.set_polar(self.polar_box.isChecked())
        self._drafting.set_snaps(self.chosen())
        self._drafting.set_osnap(self.osnap_box.isChecked())
        self._drafting.set_otrack(self.otrack_box.isChecked())
        self._drafting.set_dynamic_input(self.dynamic_input_page.chosen())
        super().accept()

    def _check_all(self, on: bool) -> None:
        for box in self.snap_boxes.values():
            box.setChecked(on)


def ask_drafting_settings(
    parent: QWidget | None,
    drafting: Drafting,
    tab: str = OBJECT_SNAP_TAB,
    grid_snap: CadGridSnap | None = None,
) -> CadGridSnap | bool | None:
    """Shows the window, modal, at ``tab``, the active drawing's snap and
    grid ``grid_snap`` in it. False if it was cancelled; else the drawing's
    snap and grid as chosen, or None with no drawing open."""
    dialog = DraftingSettingsDialog(drafting, parent, tab, grid_snap=grid_snap)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return False
    return dialog.grid_snap
