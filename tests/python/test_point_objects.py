"""Point objects and the point style (ADR 0066, delivery 2): POINT,
MULTIPLE (the ribbon's Multiple Points), PTYPE's Point Style dialog and
its command-line fallback, PDMODE and PDSIZE as AutoCAD's system
variables, and the ways in: Draw > Point, Format > Point Style… and the
slide-out panel of Home's Draw group."""

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_blocks import Harness
from ui_fakes import QuietUi

from arqstudiocad.commands.points import POINT_MODES
from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.point_style_dialog import PointStyleDialog
from arqstudiocad.ui.ribbon import NamePanel, RibbonGroupWidget
from arqstudiocad.workspaces import CAD, RibbonGroup

# The commands


def points_of(h: Harness) -> list[tuple[float, float]]:
    found = []
    for entity in h.document.get_entities():
        if entity.kind == "POINT":
            bounds = entity.bounds
            assert bounds is not None
            found.append((bounds.min[0], bounds.min[1]))
    return found


def test_point_shows_the_style_and_draws_one_point_in_one_undo_step() -> None:
    h = Harness()
    h.run("POINT")
    assert h.messages()[-1] == "Current point modes:  PDMODE=0  PDSIZE=0"
    assert h.prompt().text == "Specify a point:"
    h.run("3,4")
    assert points_of(h) == [(3.0, 4.0)] and h.runner.active is None
    assert h.new_steps() == ["POINT"]
    h.run("", "5,6")
    assert len(points_of(h)) == 2, "Enter repeats it"


def test_multiple_repeats_point_until_esc() -> None:
    h = Harness()
    h.run("MULTIPLE")
    assert h.prompt().text == "Enter command name to repeat:"
    h.run("po", "1,1", "2,2", "3,3")
    assert h.runner.active == "MULTIPLE" and h.prompt().text == "Specify a point:"
    h.runner.cancel()
    assert points_of(h) == [(1.0, 1.0), (2.0, 2.0), (3.0, 3.0)]
    assert h.new_steps() == ["POINT"] * 3, "each point its own step"
    assert h.runner.active is None


def test_multiple_refuses_what_is_no_command_and_stops_one_that_asks_nothing() -> None:
    h = Harness()
    h.run("MULTIPLE", "NOSUCH")
    assert h.runner.active is None
    assert any(isinstance(e, CommandCancelled) for e in h.events)
    h.run("MULTIPLE", "MULTIPLE")
    assert h.runner.active is None, "not itself"
    # PTYPE with a dialog asks nothing at the command line: it runs once,
    # where it would otherwise open the dialog forever.
    ui = QuietUi(point_style_dialog=[(3, 2.0), (4, 1.0)])
    h = Harness(ui)
    h.run("MULTIPLE", "PTYPE")
    assert h.document.point_style() == (3, 2.0)
    assert len(ui.point_style_shown) == 1 and h.runner.active is None


def test_ptype_sets_what_the_dialog_holds_in_one_undo_step() -> None:
    ui = QuietUi(point_style_dialog=[(35, -7.5)])
    h = Harness(ui)
    h.run("DDPTYPE")
    assert ui.point_style_shown == [(0, 0.0)], "the drawing's style"
    assert h.document.point_style() == (35, -7.5) and h.new_steps() == ["PTYPE"]
    h.document.undo()
    assert h.document.point_style() == (0, 0.0)


def test_ptype_cancelled_or_unchanged_changes_nothing() -> None:
    ui = QuietUi()
    h = Harness(ui)
    h.run("PTYPE")
    assert any(isinstance(e, CommandCancelled) for e in h.events)
    ui.point_style_dialog = [(0, 0.0)]
    h.run("PTYPE")
    assert h.new_steps() == [], "the same style makes no undo step"


def test_without_an_interface_ptype_asks_pdmode_and_pdsize() -> None:
    h = Harness()
    h.run("PTYPE")
    assert h.prompt().text == "Enter new value for PDMODE <0>:"
    h.run("5")
    assert h.messages()[-1] == "PDMODE is 0 to 4, plus 32, 64 or 96."
    h.run("98")
    assert h.prompt().text == "Enter new value for PDSIZE <0>:"
    h.run("-10")
    assert h.document.point_style() == (98, -10.0)
    assert h.new_steps() == ["PTYPE", "PTYPE"]


def test_pdmode_and_pdsize_are_system_variables() -> None:
    h = Harness()
    h.run("PDSIZE", "0.25")
    h.run("PDMODE", "")
    assert h.document.point_style() == (0, 0.25), "Enter keeps the mode"
    h.run("PDMODE", "66")
    assert h.document.point_style() == (66, 0.25)
    h.run("POINT")
    assert h.messages()[-1] == "Current point modes:  PDMODE=66  PDSIZE=0.25"


def test_the_commands_have_spanish_names() -> None:
    h = Harness(QuietUi())
    set_language("es")
    try:
        found = {n: h.runner.registry.find(n) for n in ("PUNTO", "TIPOPUNTO", "MULTIPLE")}
        assert {n: c.name if c else None for n, c in found.items()} == {
            "PUNTO": "POINT",
            "TIPOPUNTO": "PTYPE",
            "MULTIPLE": "MULTIPLE",
        }
    finally:
        set_language("en")


# The dialog


def test_the_dialog_offers_autocad_s_twenty_figures(qtbot: QtBot) -> None:
    dialog = PointStyleDialog(35, -7.5)
    qtbot.addWidget(dialog)
    assert (*range(5), *range(32, 37), *range(64, 69), *range(96, 101)) == POINT_MODES
    assert dialog.figure_button(35).isChecked()
    assert dialog.relative.isChecked() and dialog.size_field.value() == 7.5
    assert dialog.chosen() == (35, -7.5)
    dialog.figure_button(66).click()
    dialog.absolute.click()
    dialog.size_field.setValue(0.5)
    assert dialog.chosen() == (66, 0.5)
    assert not dialog.figure_button(35).isChecked(), "one figure at a time"


@pytest.mark.parametrize(
    ("size", "relative", "shown"), [(0.0, True, 5.0), (-12.0, True, 12.0), (2.5, False, 2.5)]
)
def test_the_dialog_reads_pdsize_s_sign(
    qtbot: QtBot, size: float, relative: bool, shown: float
) -> None:
    dialog = PointStyleDialog(0, size)
    qtbot.addWidget(dialog)
    assert dialog.relative.isChecked() == relative and dialog.size_field.value() == shown


def test_an_unknown_mode_opens_on_the_dot(qtbot: QtBot) -> None:
    dialog = PointStyleDialog(7, 0.0)
    qtbot.addWidget(dialog)
    assert dialog.chosen() == (0, -5.0)


# The ways in


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    w = MainWindow(ui=QuietUi())
    qtbot.addWidget(w)
    return w


def test_draw_offers_the_point_menu_and_format_the_point_style(window: MainWindow) -> None:
    menu = window._point_menu
    assert menu.menuAction() in window._draw_menu.actions() and menu.title() == "P&oint"
    assert [a.statusTip() for a in menu.actions()] == [
        "POINT",
        "MULTIPLE POINT",
        "",
        "DIVIDE",
        "MEASURE",
    ]
    assert [a.text() for a in menu.actions()][:2] == ["&Single Point", "&Multiple Points"]
    assert window.command_actions["PTYPE"] in window._format_menu.actions()


def draw_group(window: MainWindow) -> RibbonGroupWidget:
    return next(g for g in ribbon_groups(window) if g.group.name == "draw" and g.group.name_panel)


def opened(qtbot: QtBot, window: MainWindow) -> NamePanel:
    panel = draw_group(window).name_panel
    assert panel is not None
    panel.popup(window.mapToGlobal(QPoint(100, 100)))
    qtbot.waitUntil(panel.isVisible)
    return panel


def test_home_draw_s_slide_out_panel_runs_its_commands(qtbot: QtBot, window: MainWindow) -> None:
    draw = next(g for g in CAD.ribbon[0].groups if g.name == "draw")
    assert draw.name_panel == ("MULTIPLE POINT", "DIVIDE", "MEASURE", "PTYPE", "BOUNDARY", "REGION")
    window.session.new_document()
    panel = opened(qtbot, window)
    buttons = panel.commands
    assert list(buttons) == ["MULTIPLE POINT", "DIVIDE", "MEASURE", "PTYPE", "BOUNDARY", "REGION"]
    assert [b.text() for b in buttons.values()] == [
        "Multiple Points",
        "Divide",
        "Measure",
        "Point Style…",
        "Boundary…",
        "Region",
    ]
    buttons["MULTIPLE POINT"].click()
    assert not panel.isVisible(), "a command run closes it"
    assert window.runner.active == "MULTIPLE"
    window.runner.execute("1,2")
    window.runner.execute("3,4")
    assert window.runner.active == "MULTIPLE", "until Esc"
    window.runner.cancel()
    document = window.session.active
    assert document is not None
    assert [e.kind for e in document.get_entities()] == ["POINT", "POINT"]
    opened(qtbot, window).commands["PTYPE"].click()
    assert isinstance(window.ui, QuietUi) and window.ui.point_style_shown == [(0, 0.0)]


def test_a_name_panel_holds_controls_and_commands_not_menus() -> None:
    with pytest.raises(ValueError, match="not a control or a command"):
        RibbonGroup("x", lambda: "X", ("LINE",), name_panel=("menu:x",))
    group = RibbonGroup("x", lambda: "X", ("LINE",), name_panel=("MULTIPLE POINT",))
    assert group.items() == {"LINE", "MULTIPLE POINT"}


def test_the_panel_s_buttons_are_its_own(qtbot: QtBot, window: MainWindow) -> None:
    panel = opened(qtbot, window)
    for button in panel.commands.values():
        assert isinstance(button, QToolButton) and button.defaultAction() is None, (
            "the menu bar's action is shared: it is run, not taken"
        )
