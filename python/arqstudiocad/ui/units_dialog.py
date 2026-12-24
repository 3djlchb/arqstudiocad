"""The Drawing Units dialog and its Direction Control (UNITS, ADR 0053 D6),
AutoCAD's: the length's type and precision, the angle's type, precision
and sense, the units inserted content is scaled to, a sample written as the
choice stands, and the units of lighting. Direction… chooses the base
angle: a compass point, one typed, or one picked in the drawing."""

import math

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from arqstudiocad.commands import UnitsDialogAction
from arqstudiocad.commands.units import east_counterclockwise
from arqstudiocad.core import AngleType, CadUnits, LengthType, LightingUnits
from arqstudiocad.i18n import tr
from arqstudiocad.ui.app_style import Dropdown
from arqstudiocad.ui.blocks_panel import units_name

#: The INSUNITS codes the dialog lists, AutoCAD's: 22 to 24 (US survey
#: inches, yards and miles) are listed only when the drawing has one.
INSERTION_UNITS = tuple(range(22))
#: AUPREC's values a degrees, minutes and seconds precision list offers, as
#: AutoCAD's: degrees, minutes, seconds, then seconds with 1 to 4 decimals.
DMS_PRECISIONS = (0, 2, 4, 5, 6, 7, 8)
#: The compass points Direction Control offers, by their base angle.
COMPASS = (0.0, math.pi / 2, math.pi, 1.5 * math.pi)
#: Where the sample point and the polar point are, AutoCAD's.
SAMPLE_POINT = (1.5, 2.0039, 0.0)
SAMPLE_POLAR = (3.0, math.pi / 4)


def length_type_names() -> dict[LengthType, str]:
    """The length types, as the dialog lists them: alphabetically, as
    AutoCAD's."""
    return {
        "architectural": tr("Architectural"),
        "decimal": tr("Decimal"),
        "engineering": tr("Engineering"),
        "fractional": tr("Fractional"),
        "scientific": tr("Scientific"),
    }


def angle_type_names() -> dict[AngleType, str]:
    """The angle types, in AutoCAD's order."""
    return {
        "decimal_degrees": tr("Decimal Degrees"),
        "deg_min_sec": tr("Deg/Min/Sec"),
        "grads": tr("Grads"),
        "radians": tr("Radians"),
        "surveyor": tr("Surveyor's Units"),
    }


def length_precisions(kind: LengthType) -> list[tuple[str, int]]:
    """The precisions of ``kind``, each written in it, and its LUPREC."""
    shown = []
    for digits in range(9):
        decimals = "." + "0" * digits if digits else ""
        fraction = f" 1/{2**digits}" if digits else ""
        shown.append(
            {
                "scientific": f"0{decimals}E+01",
                "decimal": f"0{decimals}",
                "engineering": f"0'-0{decimals}\"",
                "architectural": f"0'-0{fraction}\"",
                "fractional": f"0{fraction}",
            }[kind]
        )
    return [(text, digits) for digits, text in enumerate(shown)]


def angle_precisions(kind: AngleType) -> list[tuple[str, int]]:
    """The precisions of ``kind``, each written in it, and its AUPREC."""
    if kind in ("deg_min_sec", "surveyor"):
        texts = ["0d", "0d00'", "0d00'00\""] + [f"0d00'00.{'0' * k}\"" for k in range(1, 5)]
        if kind == "surveyor":
            texts = [f"N {t} E" for t in texts]
        return list(zip(texts, DMS_PRECISIONS, strict=True))
    suffix = {"decimal_degrees": "", "grads": "g", "radians": "r"}[kind]
    return [("0" + ("." + "0" * d if d else "") + suffix, d) for d in range(9)]


def sample_lines(units: CadUnits) -> tuple[str, str]:
    """The sample point and polar point, written in ``units``."""
    point = ",".join(units.length_text(v) for v in SAMPLE_POINT)
    distance, angle = SAMPLE_POLAR
    return point, f"{units.length_text(distance)}<{units.angle_text(angle)}"


class DirectionDialog(QDialog):
    """Direction Control: the base angle, East, North, West, South or
    another typed in the drawing's angle units from East, counterclockwise;
    Pick an Angle closes it to pick two points in the drawing."""

    def __init__(self, units: CadUnits, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("direction_dialog")
        self.setWindowTitle(tr("Direction Control"))
        #: Whether Pick an Angle closed it.
        self.picked = False
        self._absolute = east_counterclockwise(units)
        names = (tr("East"), tr("North"), tr("West"), tr("South"))
        self._points = QButtonGroup(self)
        box = QGroupBox(tr("Base Angle"))
        grid = QGridLayout(box)
        for row, (name, angle) in enumerate(zip(names, COMPASS, strict=True)):
            button = QRadioButton(name)
            self._points.addButton(button, row)
            grid.addWidget(button, row, 0)
            grid.addWidget(QLabel(self._absolute.angle_text(angle)), row, 1)
        self.other = QRadioButton(tr("Other"))
        self._points.addButton(self.other, len(COMPASS))
        grid.addWidget(self.other, len(COMPASS), 0)
        self.angle = QLineEdit(self._absolute.angle_text(units.angle_base))
        self.angle.setObjectName("direction_angle")
        self.pick = QPushButton(tr("Pick an Angle"))
        other = QFormLayout()
        other.addRow(tr("Angle:"), self.angle)
        grid.addLayout(other, len(COMPASS) + 1, 0, 1, 2)
        grid.addWidget(self.pick, len(COMPASS) + 2, 0, 1, 2)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.pick.clicked.connect(self._pick)
        layout = QVBoxLayout(self)
        layout.addWidget(box)
        layout.addWidget(self.buttons)

        compass = [i for i, a in enumerate(COMPASS) if _same_direction(a, units.angle_base)]
        self._points.button(compass[0] if compass else len(COMPASS)).setChecked(True)
        self._points.idToggled.connect(lambda _id, _on: self._show())
        self.angle.textChanged.connect(lambda _text: self._show())
        self._show()

    def base(self) -> float | None:
        """The base angle chosen, in radians from East counterclockwise;
        None while the angle typed is not one."""
        chosen = self._points.checkedId()
        if chosen < len(COMPASS):
            return COMPASS[chosen]
        typed = self._absolute.parse_angle(self.angle.text())
        return None if typed is None else typed % math.tau

    def _show(self) -> None:
        other = self.other.isChecked()
        self.angle.setEnabled(other)
        self.pick.setEnabled(other)
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(self.base() is not None)

    def _pick(self) -> None:
        self.picked = True
        self.accept()


def _same_direction(a: float, b: float) -> bool:
    """Whether angles ``a`` and ``b`` point the same way."""
    return abs(math.remainder(a - b, math.tau)) < 1e-12


class UnitsDialog(QDialog):
    """The Drawing Units dialog, filled from ``units``."""

    def __init__(self, units: CadUnits, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("units_dialog")
        self.setWindowTitle(tr("Drawing Units"))
        self._units = units
        #: Why it closed: OK, or Pick an Angle in Direction Control.
        self.action: UnitsDialogAction = "ok"

        self.length_type = Dropdown("units.length_type")
        for length_kind, name in length_type_names().items():
            self.length_type.addItem(name, length_kind)
        self.length_precision = Dropdown("units.length_precision")
        self.angle_type = Dropdown("units.angle_type")
        for angle_kind, name in angle_type_names().items():
            self.angle_type.addItem(name, angle_kind)
        self.angle_precision = Dropdown("units.angle_precision")
        self.clockwise = QCheckBox(tr("Clockwise"))
        self.insertion = Dropdown("units.insertion")
        codes = list(INSERTION_UNITS)
        if units.insertion_units not in codes:
            codes.append(units.insertion_units)
        for code in codes:
            self.insertion.addItem(units_name(code), code)
        self.lighting = Dropdown("units.lighting")
        lighting: dict[LightingUnits, str] = {
            "international": tr("International"),
            "american": tr("American"),
        }
        for value, name in lighting.items():
            self.lighting.addItem(name, value)
        self.sample = QLabel()
        self.sample.setObjectName("units_sample")

        length = QGroupBox(tr("Length"))
        length_form = QFormLayout(length)
        length_form.addRow(tr("Type:"), self.length_type)
        length_form.addRow(tr("Precision:"), self.length_precision)
        angle = QGroupBox(tr("Angle"))
        angle_form = QFormLayout(angle)
        angle_form.addRow(tr("Type:"), self.angle_type)
        angle_form.addRow(tr("Precision:"), self.angle_precision)
        angle_form.addRow(self.clockwise)
        insertion = QGroupBox(tr("Insertion scale"))
        insertion_layout = QVBoxLayout(insertion)
        insertion_layout.addWidget(QLabel(tr("Units to scale inserted content:")))
        insertion_layout.addWidget(self.insertion)
        sample = QGroupBox(tr("Sample Output"))
        QVBoxLayout(sample).addWidget(self.sample)
        light = QGroupBox(tr("Lighting"))
        light_layout = QVBoxLayout(light)
        light_layout.addWidget(QLabel(tr("Units for specifying the intensity of lighting:")))
        light_layout.addWidget(self.lighting)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.direction = QPushButton(tr("Direction…"))
        self.buttons.addButton(self.direction, QDialogButtonBox.ButtonRole.ActionRole)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.direction.clicked.connect(self.open_direction)

        top = QHBoxLayout()
        top.addWidget(length)
        top.addWidget(angle)
        layout = QVBoxLayout(self)
        layout.addLayout(top)
        layout.addWidget(insertion)
        layout.addWidget(sample)
        layout.addWidget(light)
        layout.addWidget(self.buttons)

        _choose(self.length_type, units.length_type)
        _choose(self.angle_type, units.angle_type)
        self._fill_precisions(units.length_precision, units.angle_precision)
        self.clockwise.setChecked(units.clockwise)
        _choose(self.insertion, units.insertion_units)
        _choose(self.lighting, units.lighting)
        self.length_type.currentIndexChanged.connect(lambda _i: self._retype())
        self.angle_type.currentIndexChanged.connect(lambda _i: self._retype())
        for combo in (self.length_precision, self.angle_precision):
            combo.currentIndexChanged.connect(lambda _i: self._show())
        self.clockwise.toggled.connect(lambda _on: self._show())
        self._show()

    def chosen(self) -> CadUnits:
        """The units as the dialog holds them."""
        return self._units.replace(
            length_type=self.length_type.currentData(),
            length_precision=self.length_precision.currentData(),
            angle_type=self.angle_type.currentData(),
            angle_precision=self.angle_precision.currentData(),
            clockwise=self.clockwise.isChecked(),
            insertion_units=self.insertion.currentData(),
            lighting=self.lighting.currentData(),
        )

    def open_direction(self) -> None:
        """Direction Control over the units chosen: its base angle kept on
        OK; Pick an Angle closes this dialog too, to pick it."""
        dialog = DirectionDialog(self.chosen(), self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.picked:
            self.action = "pick_angle"
            self.accept()
            return
        base = dialog.base()
        if base is not None:
            self._units = self._units.replace(angle_base=base)
            self._show()

    def _fill_precisions(self, length: int, angle: int) -> None:
        """Each precision list written in its type, ``length`` and
        ``angle`` (or the next one listed) chosen."""
        for combo, items, value in (
            (self.length_precision, length_precisions(self.length_type.currentData()), length),
            (self.angle_precision, angle_precisions(self.angle_type.currentData()), angle),
        ):
            combo.blockSignals(True)
            combo.clear()
            for text, digits in items:
                combo.addItem(text, digits)
            # A precision a list leaves out (DMS's odd AUPREC) shows as the
            # next one it has, as AutoCAD rounds it.
            listed = [d for _, d in items if d >= value]
            _choose(combo, listed[0] if listed else items[-1][1])
            combo.blockSignals(False)

    def _retype(self) -> None:
        self._fill_precisions(
            self.length_precision.currentData(), self.angle_precision.currentData()
        )
        self._show()

    def _show(self) -> None:
        self.sample.setText("\n".join(sample_lines(self.chosen())))


def _choose(combo: QComboBox, value: object) -> None:
    """Chooses the item of ``combo`` whose data is ``value``."""
    index = combo.findData(value)
    if index >= 0:
        combo.setCurrentIndex(index)


def edit_units(
    units: CadUnits, direction: bool, parent: QWidget | None = None
) -> tuple[UnitsDialogAction, CadUnits] | None:
    """Shows the Drawing Units dialog filled from ``units``, its Direction
    Control open first when ``direction``: why it closed and the units it
    holds, or None if it was cancelled."""
    dialog = UnitsDialog(units, parent)
    if direction:
        QTimer.singleShot(0, dialog.open_direction)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.action, dialog.chosen()
