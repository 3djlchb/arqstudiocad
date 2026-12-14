"""Lengths and angles shown in the drawing's units (ADR 0053 D4, 04.2 PR
4b): a prompt's default, the status bar's coordinates, tracking's tooltip
and the Properties panel with the drawing's precision, as AutoCAD; ID and
DIST with ten significant digits, in the drawing's type. What is shown can
be typed back: the Properties panel reads it in the drawing's units."""

import math

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_modify_commands import Harness
from test_panels import property_item
from test_viewport import send_mouse
from ui_fakes import QuietUi

from arqstudiocad.core import CadArc, CadEllipse, CadLine, CadSpline, CadUnits
from arqstudiocad.tracking import Tracked
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.viewport import tracking_label

ARCHITECTURAL = CadUnits(length_type="architectural", length_precision=4)
# Angles from North, clockwise: a compass.
COMPASS = CadUnits(angle_base=math.pi / 2, clockwise=True)
GRADS = CadUnits(angle_type="grads", angle_precision=2)


def harness(units: CadUnits) -> Harness:
    h = Harness()
    h.session.set_units(h.document, units)
    return h


# Prompt defaults


def test_a_distance_default_is_shown_in_feet_and_inches() -> None:
    h = harness(ARCHITECTURAL)
    h.run("CIRCLE", "0,0", "30.07")
    h.run("CIRCLE", "0,0")
    assert h.prompt().text.endswith(" <2'-6 1/16\">:"), 'LUPREC 4: to 1/16"'
    h.run("")
    circles = [e.geometry for e in h.document.get_entities() if e.kind == "CIRCLE"]
    assert circles[-1].radius == 30.07, "Enter takes it exactly"  # type: ignore[union-attr]


def test_an_orientation_default_is_a_direction_from_angbase() -> None:
    h = harness(COMPASS)
    h.run("TEXT", "0,0", "2")
    # East, from North clockwise.
    assert h.prompt().text == "Specify rotation angle of text <90>:"
    h.run("180")  # South
    h.run("Hola", "")
    h.run("TEXT", "5,5", "")
    assert h.prompt().text == "Specify rotation angle of text <180>:", "remembered"


def test_an_amount_default_is_signed_as_angdir_turns() -> None:
    h = harness(COMPASS)
    h.select(h.a)
    h.run("ROTATE", "0,0", "-30")  # clockwise: 30° counterclockwise
    (x, y) = h.line(h.a)[1]
    assert math.degrees(math.atan2(y, x)) == pytest.approx(30.0)
    h.select(h.a)
    h.run("ROTATE", "0,0")
    assert h.prompt().text.endswith(" <-30>:"), "typed back, it turns as much"
    h.run("")
    (x, y) = h.line(h.a)[1]
    assert math.degrees(math.atan2(y, x)) == pytest.approx(60.0)


def test_an_amount_default_in_grads() -> None:
    h = harness(GRADS)
    h.select(h.a)
    h.run("ROTATE", "0,0", "1r")
    h.select(h.a)
    h.run("ROTATE", "0,0")
    assert h.prompt().text.endswith(" <63.66g>:")


# Inquiries


def test_id_and_dist_report_ten_digits_in_the_drawings_units() -> None:
    h = harness(ARCHITECTURAL)
    h.run("ID", "12.5,-24,1'")
    assert h.messages()[-1] == "X = 1'-0 1/2\"     Y = -2'-0\"     Z = 1'-0\""
    h = harness(COMPASS)
    h.run("DIST", "0,0", "3,-4")
    assert h.messages()[-2] == "Distance = 5,  Angle in XY plane = 143.1301024"
    assert h.messages()[-1] == "Delta X = 3,  Delta Y = -4"
    h = harness(GRADS)
    h.run("DIST", "0,0", "0,1")
    assert h.messages()[-2] == "Distance = 1,  Angle in XY plane = 100g"


# Tracking


def test_tracking_labels_follow_the_drawings_units() -> None:
    tracked = Tracked((0.0, 0.0), (), (("POLAR", 30.0, 90.0), ("RELPOLAR", None, 90.0)))
    assert tracking_label(tracked, CadUnits()) == "Polar: 30.0000 < 90°, Relative Polar: < 90°"
    compass = "Polar: 2'-6\" < 0°, Relative Polar: < 90°"
    feet_from_north = ARCHITECTURAL.replace(angle_base=math.pi / 2, clockwise=True)
    assert tracking_label(tracked, feet_from_north) == compass, (
        "a direction from ANGBASE in ANGDIR's sense; a relative angle as it is"
    )
    assert tracking_label(tracked, GRADS) == "Polar: 30.0000 < 100.00g, Relative Polar: < 100.00g"


# The window


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    w.resize(900, 600)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_status_bar_shows_the_drawings_units(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, ARCHITECTURAL)
    viewport = window.viewports[document.id]
    QApplication.processEvents()
    sx, sy = viewport.view.to_screen(30, 12)
    send_mouse(
        viewport, QEvent.Type.MouseMove, (sx, sy), Qt.MouseButton.NoButton, Qt.MouseButton.NoButton
    )
    x, y = viewport.view.to_world(sx, sy)
    assert window._coordinates.text() == (
        f"{ARCHITECTURAL.length_text(x)}, {ARCHITECTURAL.length_text(y)}"
    )
    assert "'-" in window._coordinates.text()


def test_properties_show_and_read_feet_and_inches(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, ARCHITECTURAL)
    line, changes = document.add_line((12, 0), (12, 30))
    window.session.report(document, changes)
    window.session.select(document, [line])
    rows = dict(window.properties_panel.rows())
    assert (rows["Start X"], rows["End Y"], rows["Length"]) == ("1'-0\"", "2'-6\"", "2'-6\"")
    property_item(window, "Start X").setText(1, "2'3\"")
    geometry = document.get_entity(line).geometry
    assert isinstance(geometry, CadLine) and geometry.start == (27.0, 0.0)
    assert dict(window.properties_panel.rows())["Start X"] == "2'-3\""
    property_item(window, "Start X").setText(1, "abc")
    assert document.get_entity(line).geometry == geometry, "refused"


def test_properties_show_an_arcs_directions_and_its_sweep(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, COMPASS)
    arc, changes = document.add_arc((0, 0), 3, 0.0, math.pi / 2)
    window.session.report(document, changes)
    window.session.select(document, [arc])
    rows = dict(window.properties_panel.rows())
    # East and North, from North clockwise; the sweep as it is.
    assert (rows["Start angle"], rows["End angle"], rows["Delta angle"]) == ("90", "0", "90")
    assert rows["Area"] == "7.0686", "decimal units: with LUPREC"
    property_item(window, "Start angle").setText(1, "270")  # West
    geometry = document.get_entity(arc).geometry
    assert isinstance(geometry, CadArc)
    assert geometry.start_angle == pytest.approx(math.pi)


def test_properties_keep_an_ellipses_angles_as_sizes(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, COMPASS)
    ellipse = CadEllipse((0, 0), (5, 0), 0.6, 0.0, math.pi / 2)
    found, changes = document.add_ellipse(ellipse)
    window.session.report(document, changes)
    window.session.select(document, [found])
    rows = dict(window.properties_panel.rows())
    assert (rows["Start angle"], rows["End angle"]) == ("0", "90"), "from the major axis"
    property_item(window, "End angle").setText(1, "30")
    geometry = document.get_entity(found).geometry
    assert isinstance(geometry, CadEllipse)
    (ex, ey) = geometry.points()[-1]
    # 30° counterclockwise from the major axis; not 30° from North.
    assert math.degrees(math.atan2(ey, ex)) == pytest.approx(30.0)


def test_properties_show_a_texts_rotation_as_a_direction(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, COMPASS.replace(length_type="architectural"))
    text, changes = document.add_text("Hola", (0, 0), 6.0, 0.0)
    window.session.report(document, changes)
    window.session.select(document, [text])
    rows = dict(window.properties_panel.rows())
    assert (rows["Height"], rows["Rotation"]) == ("0'-6\"", "90")
    property_item(window, "Rotation").setText(1, "0")  # North
    property_item(window, "Height").setText(1, "1'")
    found = document.get_entity(text).text
    assert found is not None and found.rotation == pytest.approx(math.pi / 2)
    assert found.height == 12.0


def test_the_drawings_extents_are_in_its_units(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, ARCHITECTURAL)
    _, changes = document.add_line((0, 0), (24, 6))
    window.session.report(document, changes)
    rows = dict(window.properties_panel.rows())
    assert rows["Extents"] == "2'-0\" x 0'-6\""
    # A selection of mixed objects shows its extents.
    line, _ = document.add_line((0, 0), (12, 12))
    circle, changes = document.add_circle((6, 6), 6)
    window.session.report(document, changes)
    window.session.select(document, [line, circle])
    rows = dict(window.properties_panel.rows())
    assert rows["Extents"] == "1'-0\" x 1'-0\"", "each the same"


def test_a_splines_point_is_shown_and_read_in_feet_and_inches(window: MainWindow) -> None:
    window.runner.execute("NEW")
    document = window.session.active
    assert document is not None
    window.session.set_units(document, ARCHITECTURAL)
    points = [(0.0, 0.0), (36.0, 48.0), (84.0, 12.0)]
    spline, changes = document.add_spline(CadSpline.through(points, "chord"))
    window.session.report(document, changes)
    window.session.select(document, [spline])
    window.properties_panel.grid.property_edited.emit("spline.point", 1)
    rows = dict(window.properties_panel.rows())
    assert (rows["X"], rows["Y"]) == ("3'-0\"", "4'-0\"")
    property_item(window, "Y").setText(1, "5'")
    moved = document.spline(spline)
    assert moved is not None and moved.fit_points[1] == (36.0, 60.0)
