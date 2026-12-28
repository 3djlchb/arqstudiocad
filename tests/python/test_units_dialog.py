"""UNITS and -UNITS (ADR 0053 D6): AutoCAD's Drawing Units dialog and its
Direction Control, the command-line prompts, and the ways in: the Format
menu, File > Drawing Utilities and the Manage tab's Drawing group."""

import math

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QDialogButtonBox
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_blocks import Harness
from ui_fakes import QuietUi

from arqstudiocad.core import CadUnits
from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language
from arqstudiocad.ui import units_dialog
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.units_dialog import (
    DirectionDialog,
    UnitsDialog,
    angle_precisions,
    length_precisions,
    sample_lines,
)
from arqstudiocad.workspaces import CAD

# The command, with the dialog's answers decided by the test

ARCHITECTURAL = CadUnits(
    length_type="architectural",
    length_precision=4,
    angle_type="deg_min_sec",
    angle_precision=4,
    clockwise=True,
    insertion_units=1,
    lighting="american",
)


def test_units_sets_what_the_dialog_holds_in_one_undo_step() -> None:
    ui = QuietUi(units_dialog=[("ok", ARCHITECTURAL)])
    h = Harness(ui)
    before = h.document.units
    h.run("UNITS")
    assert ui.units_shown == [(before, False)], "the drawing's units, Direction Control shut"
    assert h.document.units == ARCHITECTURAL
    assert h.new_steps() == ["UNITS"] and h.runner.active is None
    h.document.undo()
    assert h.document.units == before


@pytest.mark.parametrize("typed", ["un", "DDUNITS"])
def test_cancelled_or_unchanged_it_changes_nothing(typed: str) -> None:
    ui = QuietUi()
    h = Harness(ui)
    h.run(typed)
    assert len(ui.units_shown) == 1 and h.new_steps() == [] and h.runner.active is None
    assert any(isinstance(e, CommandCancelled) for e in h.events), "said cancelled"
    ui.units_dialog = [("ok", h.document.units)]
    h.run("UNITS")
    assert h.new_steps() == [], "the same units make no undo step"


def test_pick_an_angle_picks_two_points_then_opens_direction_control_again() -> None:
    chosen = ARCHITECTURAL.replace(angle_type="decimal_degrees")
    ui = QuietUi(units_dialog=[("pick_angle", chosen)])
    h = Harness(ui)
    h.run("UNITS")
    assert h.prompt().text.startswith("Pick angle")
    h.run("2,2")
    assert h.prompt().text.startswith("Specify second point")
    ui.units_dialog = [("ok", ARCHITECTURAL)]
    h.run("2,-3")
    shown, direction = ui.units_shown[-1]
    assert direction, "Direction Control opens again"
    assert shown.angle_type == "decimal_degrees", "with the choices made before"
    assert shown.angle_base == pytest.approx(1.5 * math.pi), "pointing South, kept from 0 to 2π"
    assert h.document.units == ARCHITECTURAL and h.new_steps() == ["UNITS"]


def test_units_without_an_interface_asks_at_the_command_line() -> None:
    h = Harness()
    h.run("UNITS")
    assert h.prompt().text.startswith("Enter choice, 1 to 5")


def test_dash_units_asks_autocads_prompts_with_their_examples() -> None:
    h = Harness()
    h.run("-UNITS")
    messages = h.messages()
    assert messages[-6] == "Report formats:   (Examples)"
    assert messages[-5].split() == ["1.", "Scientific", "1.55E+01"]
    assert messages[-2].split() == ["4.", "Architectural", "1'-3", '1/2"']
    assert messages[-1].split() == ["5.", "Fractional", "15", "1/2"]
    assert h.prompt().text == "Enter choice, 1 to 5 <2>:"
    h.run("6")
    assert h.messages()[-1] == "Enter a whole number from 1 to 5."
    h.run("4")
    assert h.prompt().text.startswith("Enter denominator of smallest fraction")
    assert h.prompt().text.endswith("<16>:"), "LUPREC 4 is 1/16"
    h.run("3")
    assert h.messages()[-1] == "The denominator is 1, 2, 4, 8, 16, 32, 64, 128 or 256."
    h.run("64")
    messages = h.messages()
    assert messages[-6] == "Systems of angle measure:   (Examples)"
    assert messages[-4].split() == ["2.", "Degrees/minutes/seconds", "45d0'0\""]
    assert messages[-1].split() == ["5.", "Surveyor's", "units", "N", "45d0'0\"", "E"]
    assert h.prompt().text == "Enter choice, 1 to 5 <1>:"
    h.run("2")
    assert h.prompt().text.startswith("Enter number of fractional places for display of angles")
    h.run("4.5")
    assert h.messages()[-1] == "Enter a whole number from 0 to 8."
    h.run("4")
    messages = h.messages()
    assert messages[-5] == "Direction for angle 0d0'0\":"
    assert messages[-3].split() == ["North", "12", "o'clock", "=", "90d0'0\""]
    assert h.prompt().text == "Enter direction for angle 0d0'0\" <0d0'0\">:"
    h.run("norte")
    assert h.messages()[-1] == "norte is not an angle."
    h.run("N")
    assert h.prompt().text.startswith("Measure angles clockwise?")
    h.run("Y")
    units = h.document.units
    assert (units.length_type, units.length_precision) == ("architectural", 6)
    assert (units.angle_type, units.angle_precision) == ("deg_min_sec", 4)
    assert units.angle_base == pytest.approx(math.pi / 2) and units.clockwise
    assert h.new_steps() == ["UNITS"] and h.runner.active is None


def test_dash_units_offers_the_drawings_units_and_enter_keeps_them() -> None:
    h = Harness()
    units = ARCHITECTURAL.replace(length_type="fractional", length_precision=5)
    h.session.set_units(h.document, units.replace(angle_base=math.pi))
    h.steps = len(h.document.undo_history)
    h.run("-UNITS")
    assert h.prompt().text.endswith("<5>:"), "fractional is 5"
    h.run("")
    assert h.prompt().text.endswith("<32>:"), "LUPREC 5 is 1/32"
    h.run("", "")
    assert h.prompt().text.endswith("<4>:"), "AUPREC"
    h.run("")
    assert h.prompt().text.endswith("<180d0'0\">:"), "ANGBASE, written in the new type"
    h.run("")
    assert h.prompt().text.endswith("<Y>:"), "measured clockwise"
    h.run("")
    assert h.new_steps() == [] and h.runner.active is None


def test_dash_units_reads_digits_for_decimal_lengths() -> None:
    h = Harness()
    h.run("-UNITS", "1")
    assert h.prompt().text == "Enter number of digits to right of decimal point (0 to 8) <4>:"
    h.run("9")
    assert h.messages()[-1] == "Enter a whole number from 0 to 8."
    h.run("2", "4", "3", "100g", "N")
    units = h.document.units
    assert (units.length_type, units.length_precision) == ("scientific", 2)
    assert (units.angle_type, units.angle_precision) == ("radians", 3)
    assert units.angle_base == pytest.approx(math.pi / 2), "any angle type is read"
    h.run("-UNITS", "")
    assert h.prompt().text.endswith("(0 to 8) <2>:"), "the drawing's LUPREC"


def test_the_commands_have_spanish_names() -> None:
    h = Harness(QuietUi())
    set_language("es")
    try:
        assert h.runner.registry.find("UNIDADES").name == "UNITS"  # type: ignore[union-attr]
        assert h.runner.registry.find("-unidades").name == "-UNITS"  # type: ignore[union-attr]
    finally:
        set_language("en")


# The dialog


def test_the_precision_lists_are_written_in_each_type() -> None:
    assert [t for t, _ in length_precisions("decimal")][:3] == ["0", "0.0", "0.00"]
    assert length_precisions("scientific")[8] == ("0.00000000E+01", 8)
    assert length_precisions("engineering")[2] == ("0'-0.00\"", 2)
    assert [t for t, _ in length_precisions("architectural")][:3] == [
        "0'-0\"",
        "0'-0 1/2\"",
        "0'-0 1/4\"",
    ]
    assert length_precisions("fractional")[8] == ("0 1/256", 8)
    assert angle_precisions("deg_min_sec") == [
        ("0d", 0),
        ("0d00'", 2),
        ("0d00'00\"", 4),
        ("0d00'00.0\"", 5),
        ("0d00'00.00\"", 6),
        ("0d00'00.000\"", 7),
        ("0d00'00.0000\"", 8),
    ]
    assert angle_precisions("surveyor")[1] == ("N 0d00' E", 2)
    assert angle_precisions("grads")[2] == ("0.00g", 2)
    assert angle_precisions("radians")[0] == ("0r", 0)
    assert angle_precisions("decimal_degrees")[8] == ("0.00000000", 8)


def test_the_sample_is_a_point_and_a_polar_point() -> None:
    assert sample_lines(CadUnits()) == ("1.5000,2.0039,0.0000", "3.0000<45")
    assert sample_lines(ARCHITECTURAL)[1] == "0'-3\"<315d0'0\"", "clockwise"


def test_the_dialog_shows_the_units_and_gives_back_what_it_holds(qtbot: QtBot) -> None:
    units = ARCHITECTURAL.replace(angle_base=0.5, unit_mode=1, insertion_units=23)
    dialog = UnitsDialog(units)
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Drawing Units"
    assert dialog.length_type.currentText() == "Architectural"
    assert dialog.length_precision.currentText() == "0'-0 1/16\""
    assert dialog.angle_type.currentText() == "Deg/Min/Sec"
    assert dialog.angle_precision.currentText() == "0d00'00\""
    assert dialog.clockwise.isChecked()
    assert dialog.insertion.currentText() == "US survey yards", "listed when the drawing has it"
    assert dialog.lighting.currentText() == "American"
    assert dialog.chosen() == units, "untouched, the same units, ANGBASE and UNITMODE too"
    dialog.length_type.setCurrentIndex(dialog.length_type.findData("decimal"))
    assert dialog.length_precision.currentText() == "0.0000", "LUPREC kept, written anew"
    dialog.angle_type.setCurrentIndex(dialog.angle_type.findData("grads"))
    assert dialog.angle_precision.currentText() == "0.0000g"
    dialog.clockwise.setChecked(False)
    assert dialog.sample.text().splitlines()[1] == "3.0000<18.1690g", "redrawn, counterclockwise"
    dialog.insertion.setCurrentIndex(dialog.insertion.findData(4))
    dialog.lighting.setCurrentIndex(dialog.lighting.findData("international"))
    assert dialog.sample.text().splitlines()[0] == "1.5000,2.0039,0.0000"
    assert dialog.chosen() == units.replace(
        length_type="decimal",
        angle_type="grads",
        clockwise=False,
        insertion_units=4,
        lighting="international",
    )


def test_the_dialog_lists_autocads_insertion_units(qtbot: QtBot) -> None:
    dialog = UnitsDialog(CadUnits())
    qtbot.addWidget(dialog)
    codes = [dialog.insertion.itemData(i) for i in range(dialog.insertion.count())]
    assert codes == list(range(22)), "US survey inches, yards and miles are Mac only"
    assert dialog.insertion.currentText() == "Unitless"


def test_an_odd_dms_precision_shows_as_the_next_one_listed(qtbot: QtBot) -> None:
    dialog = UnitsDialog(CadUnits(angle_type="deg_min_sec", angle_precision=3))
    qtbot.addWidget(dialog)
    assert dialog.angle_precision.currentData() == 4
    dialog.angle_type.setCurrentIndex(dialog.angle_type.findData("decimal_degrees"))
    assert dialog.angle_precision.currentData() == 4


def test_direction_control_chooses_a_compass_point_or_another_angle(qtbot: QtBot) -> None:
    dialog = DirectionDialog(CadUnits(angle_base=math.pi, clockwise=True))
    qtbot.addWidget(dialog)
    ok = dialog.buttons.button(QDialogButtonBox.StandardButton.Ok)
    assert dialog.base() == math.pi, "West"
    assert not dialog.angle.isEnabled() and not dialog.pick.isEnabled()
    dialog.other.setChecked(True)
    assert dialog.angle.isEnabled() and dialog.pick.isEnabled()
    dialog.angle.setText("30")
    assert dialog.base() == pytest.approx(math.pi / 6), "from East, counterclockwise"
    dialog.angle.setText("-90")
    assert dialog.base() == pytest.approx(1.5 * math.pi)
    dialog.angle.setText("treinta")
    assert dialog.base() is None and not ok.isEnabled()
    dialog.angle.setText("N")
    assert ok.isEnabled() and dialog.base() == pytest.approx(math.pi / 2)


def test_direction_control_shows_another_angle_in_the_drawings_type(qtbot: QtBot) -> None:
    dialog = DirectionDialog(CadUnits(angle_type="grads", angle_precision=1, angle_base=0.5))
    qtbot.addWidget(dialog)
    assert dialog.other.isChecked() and dialog.angle.text() == "31.8g"
    dialog.pick.click()
    assert dialog.picked and dialog.result() == QDialog.DialogCode.Accepted


def test_the_dialog_keeps_direction_controls_angle(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def choose_north(self: DirectionDialog) -> int:
        self._points.button(1).setChecked(True)
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(DirectionDialog, "exec", choose_north)
    dialog = UnitsDialog(CadUnits())
    qtbot.addWidget(dialog)
    dialog.direction.click()
    assert dialog.chosen().angle_base == pytest.approx(math.pi / 2)
    assert dialog.sample.text().splitlines()[1] == "3.0000<315", "measured from North"
    assert dialog.action == "ok" and dialog.result() != QDialog.DialogCode.Accepted


def test_pick_an_angle_closes_the_dialog_to_pick_it(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def pick(self: DirectionDialog) -> int:
        self.pick.setEnabled(True)
        self._pick()
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(DirectionDialog, "exec", pick)
    dialog = UnitsDialog(CadUnits())
    qtbot.addWidget(dialog)
    dialog.length_precision.setCurrentIndex(2)
    dialog.direction.click()
    assert dialog.action == "pick_angle" and dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.chosen().length_precision == 2, "what was chosen goes along"


def test_edit_units_answers_why_it_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []

    def accept(self: UnitsDialog) -> int:
        self.lighting.setCurrentIndex(self.lighting.findData("american"))
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(UnitsDialog, "exec", accept)
    monkeypatch.setattr(QTimer, "singleShot", lambda _ms, f: opened.append("dir"))
    assert units_dialog.edit_units(CadUnits(), False) == (
        "ok",
        CadUnits(lighting="american"),
    )
    assert opened == []
    units_dialog.edit_units(CadUnits(), True)
    assert opened == ["dir"], "Direction Control opens first"

    def pick(self: UnitsDialog) -> int:
        self.action = "pick_angle"
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(UnitsDialog, "exec", pick)
    assert units_dialog.edit_units(CadUnits(), False) == ("pick_angle", CadUnits())
    monkeypatch.setattr(UnitsDialog, "exec", lambda self: QDialog.DialogCode.Rejected.value)
    assert units_dialog.edit_units(CadUnits(), False) is None


# The ways in


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    return w


def test_the_format_menu_follows_insert(window: MainWindow) -> None:
    titles = [a.text() for a in window.menuBar().actions()]
    assert titles[titles.index("&Insert") + 1] == "F&ormat"
    actions = window._format_menu.actions()
    names = [a.statusTip() for a in actions]
    tools = window._layer_tools_menu.menuAction()
    assert actions.index(tools) == 1, "under Layers, as AutoCAD's"
    names.pop(1)
    styles = ["STYLE", "DIMSTYLE", "TABLESTYLE"]
    assert names[:7] == ["LAYER", "LINETYPE", *styles, "HATCHPATTERNS", "RENAME"]
    assert names[7:] == ["", "PTYPE", "UNITS", "SCALELISTEDIT"]
    assert actions[8].isSeparator()
    assert window.command_actions["UNITS"].text() == "&Units…"


def test_file_offers_the_drawing_utilities(window: MainWindow) -> None:
    menu = window._utilities_menu
    assert menu.menuAction() in window._file_menu.actions()
    assert menu.title() == "Drawing &Utilities"
    assert [a.statusTip() for a in menu.actions()] == ["UNITS", "PURGE"]


def test_the_manage_tab_has_a_drawing_group(window: MainWindow) -> None:
    groups = {g.group.name: g for g in ribbon_groups(window)}
    drawing = groups["drawing"]
    assert drawing.group.commands == ("UNITS", "SCALELISTEDIT")
    assert drawing.group.large == {"UNITS"}
    assert [button.defaultAction() for button in drawing.buttons] == [
        window.command_actions[name] for name in drawing.group.commands
    ]


def test_the_manage_tab_has_interface_then_drawing() -> None:
    (manage,) = [t for t in CAD.ribbon if t.name == "manage"]
    assert [g.name for g in manage.groups] == ["interface", "drawing"]


def test_the_menu_item_runs_units(window: MainWindow) -> None:
    window.session.new_document()
    window.command_actions["UNITS"].trigger()
    assert isinstance(window.ui, QuietUi) and len(window.ui.units_shown) == 1
