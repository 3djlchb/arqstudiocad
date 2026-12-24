"""The Boundary Creation dialog (BOUNDARY, ADR 0066 D5, delivery 5b), as
AutoCAD's: Pick Points, and Select Objects as HATCH's (maintainer,
2026-12-22), island detection, the object type and the boundary set, the
current viewport or the existing set, with New to select one.
Boundary retention is always on: BOUNDARY keeps what it makes, so the box
is checked and greyed, as AutoCAD's (only HATCH may leave it off). The
dialog closes to pick the points, select the objects or select the set;
BOUNDARY opens it again after New."""

from dataclasses import replace

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands import BoundaryDialogAction, BoundaryState
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.command_icons import SMALL_ICON, command_icon
from arqstudiocad.ui.theme import THEMES, Theme


class BoundaryDialog(QDialog):
    """BOUNDARY's dialog, filled from ``state``, its icons in ``theme``."""

    def __init__(
        self, state: BoundaryState, theme: Theme = THEMES[0], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("boundary_dialog")
        self.setWindowTitle(tr("Boundary Creation"))
        self._state = state
        #: Why it closed: OK, or to pick on screen.
        self.action: BoundaryDialogAction = "ok"
        icon_size = QSize(SMALL_ICON, SMALL_ICON)

        self.pick_points = QPushButton(command_icon("BOUNDARY", theme), tr("Pick Points"))
        self.pick_points.setIconSize(icon_size)
        self.pick_points.setToolTip(tr("Picks points inside the areas to bound."))
        self.pick_points.clicked.connect(lambda: self._close_for("pick_points"))
        self.select_objects = QPushButton(command_icon("SELECT", theme), tr("Select Objects"))
        self.select_objects.setIconSize(icon_size)
        self.select_objects.setToolTip(tr("Selects closed objects, each one's boundary made."))
        self.select_objects.clicked.connect(lambda: self._close_for("select_objects"))
        self.islands = QCheckBox(tr("Island detection"))
        self.islands.setChecked(state.islands)

        # Boundary retention: always on for BOUNDARY.
        self.retain = QCheckBox(tr("Retain boundaries"))
        self.retain.setChecked(True)
        self.retain.setEnabled(False)
        self.object_type = Dropdown("boundary.object_type")
        self.object_type.addItem(tr("Polyline"), False)
        self.object_type.addItem(tr("Region"), True)
        self.object_type.setCurrentIndex(1 if state.regions else 0)
        retention = QGroupBox(tr("Boundary retention"))
        retention_form = QFormLayout(retention)
        retention_form.addRow(self.retain)
        retention_form.addRow(tr("Object type:"), self.object_type)

        # Boundary set: the current viewport, or the set selected with New.
        self.boundary_set = Dropdown("boundary.set")
        self.boundary_set.addItem(tr("Current viewport"), False)
        if state.has_set:
            self.boundary_set.addItem(tr("Existing set"), True)
        self.boundary_set.setCurrentIndex(1 if state.existing and state.has_set else 0)
        self.new_set = QToolButton()
        self.new_set.setIcon(command_icon("SELECT", theme))
        self.new_set.setIconSize(icon_size)
        self.new_set.setToolTip(tr("New: selects the objects the boundaries are looked for in."))
        self.new_set.setAccessibleName(tr("New boundary set"))
        self.new_set.clicked.connect(lambda: self._close_for("new_set"))
        boundary_set = QGroupBox(tr("Boundary set"))
        set_row = QHBoxLayout(boundary_set)
        set_row.addWidget(self.boundary_set, 1)
        set_row.addWidget(self.new_set)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("OK"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("Cancel"))
        buttons.accepted.connect(lambda: self._close_for("ok"))
        buttons.rejected.connect(self.reject)
        self.buttons = buttons

        layout = QVBoxLayout(self)
        # The two ways in, as HATCH's: points inside, or the objects.
        ways = QVBoxLayout()
        wide = max(b.sizeHint().width() for b in (self.pick_points, self.select_objects))
        for button in (self.pick_points, self.select_objects):
            button.setMinimumWidth(wide)
            ways.addWidget(button)
        ways_row = QHBoxLayout()
        ways_row.addLayout(ways)
        ways_row.addStretch(1)
        layout.addLayout(ways_row)
        layout.addWidget(self.islands)
        layout.addWidget(retention)
        layout.addWidget(boundary_set)
        layout.addWidget(buttons)

    def state(self) -> BoundaryState:
        """What the dialog holds now."""
        return replace(
            self._state,
            islands=self.islands.isChecked(),
            regions=bool(self.object_type.currentData()),
            existing=bool(self.boundary_set.currentData()),
        )

    def _close_for(self, action: BoundaryDialogAction) -> None:
        self.action = action
        self.accept()


def create_boundary(
    state: BoundaryState, theme: Theme = THEMES[0], parent: QWidget | None = None
) -> tuple[BoundaryDialogAction, BoundaryState] | None:
    """Shows the dialog; why it closed and what it held, or None if it was
    cancelled."""
    dialog = BoundaryDialog(state, theme, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.action, dialog.state()
