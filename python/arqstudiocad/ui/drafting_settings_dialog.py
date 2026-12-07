"""Drafting Settings (DSETTINGS), as AutoCAD's: this version holds its
Object Snap tab (milestone 02.16): whether the running snaps are on (F3),
whether object snap tracking is (F11), and which snaps, each with its
AutoSnap marker, in AutoCAD's two columns, with Select All and Clear All.
OK gives the choice to the session's
:class:`~arqstudiocad.drafting.Drafting`; Cancel leaves it as it was."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.drafting import Drafting
from arqstudiocad.i18n import tr
from arqstudiocad.points import SNAP_KEYS
from arqstudiocad.ui.snap_menu import marker_icon
from arqstudiocad.ui.viewport import snap_name

#: The first column's snaps, as AutoCAD's; the others go in the second.
FIRST_COLUMN = 8


class DraftingSettingsDialog(QDialog):
    """The Object Snap tab's check boxes, set as ``drafting`` is."""

    def __init__(self, drafting: Drafting, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("drafting_settings_dialog")
        self.setWindowTitle(tr("Drafting Settings"))
        self._drafting = drafting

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
        self.tabs.addTab(page, tr("Object Snap"))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs)
        layout.addWidget(buttons)

    def chosen(self) -> frozenset[str]:
        return frozenset(key for key, box in self.snap_boxes.items() if box.isChecked())

    def accept(self) -> None:
        """OK: the session's drafting takes the choice."""
        self._drafting.set_snaps(self.chosen())
        self._drafting.set_osnap(self.osnap_box.isChecked())
        self._drafting.set_otrack(self.otrack_box.isChecked())
        super().accept()

    def _check_all(self, on: bool) -> None:
        for box in self.snap_boxes.values():
            box.setChecked(on)


def ask_drafting_settings(parent: QWidget | None, drafting: Drafting) -> bool:
    """Shows the window, modal; True if it was closed with OK."""
    dialog = DraftingSettingsDialog(drafting, parent)
    return dialog.exec() == QDialog.DialogCode.Accepted
