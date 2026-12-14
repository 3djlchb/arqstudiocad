"""The snap (milestone 02.18, delivery 3): the cursor taken to the snap's
points, rectangular or isometric, turned and moved by the snap's angle and
base; PolarSnap stepping along tracking paths; the crosshair and ORTHO
along the isometric plane's axes; F9, F5, the status bar, SNAP, ISODRAFT
and ISOPLANE."""

import math
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, QSettings, Qt
from PySide6.QtGui import QKeySequence
from pytestqt.qtbot import QtBot
from test_point_input import from_origin, mouse, plan, window  # noqa: F401 (fixture)
from test_trim import Harness

from arqstudiocad.commands import Command
from arqstudiocad.core import CadApplication, CadGridSnap
from arqstudiocad.drafting import Drafting
from arqstudiocad.events import DraftingChanged, EventBus
from arqstudiocad.points import ortho
from arqstudiocad.snapping import (
    ISOPLANE_AXES,
    next_isoplane,
    polar_step,
    snap_axes,
    snap_point,
)
from arqstudiocad.tracking import PolarSettings, Tracker
from arqstudiocad.ui.crosshair import Crosshair, crosshair_lines
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.viewport import Viewport

SQRT3 = math.sqrt(3)


def test_a_rectangular_snap_takes_the_nearest_point() -> None:
    plain = CadGridSnap(snap_spacing=(2.0, 5.0))
    assert snap_point((2.9, 2.4), plain) == (2.0, 0.0)
    assert snap_point((3.1, 2.6), plain) == (4.0, 5.0)
    assert snap_point((-3.1, -7.6), plain) == (-4.0, -10.0)
    moved = plain.replace(snap_base=(0.5, 1.0))
    assert snap_point((2.9, 2.4), moved) == (2.5, 1.0), "from the base"
    turned = CadGridSnap(snap_spacing=(1.0, 1.0), snap_angle=math.radians(45))
    x, y = snap_point((0.1, 1.5), turned)
    # (0, √2): one step along the turned X axis, one along the turned Y axis.
    assert (x, y) == pytest.approx((0.0, math.sqrt(2)))


def test_an_isometric_snap_takes_the_triangular_lattice_s_points() -> None:
    iso = CadGridSnap(snap_spacing=(7.0, 10.0), isometric=True)
    # Ten apart along 30°, 90° and 150°: the X spacing is not used.
    assert snap_point((8.0, 4.0), iso) == pytest.approx((5 * SQRT3, 5.0))
    assert snap_point((0.5, 9.0), iso) == pytest.approx((0.0, 10.0))
    assert snap_point((-8.0, 4.5), iso) == pytest.approx((-5 * SQRT3, 5.0))
    # Nearest of the four lattice points around, not the rounded lattice
    # coordinates: (6, -1) rounds to (8.66, 5), 6.6 away, but (8.66, -5)
    # is 4.8 away.
    assert snap_point((6.0, -1.0), iso) == pytest.approx((5 * SQRT3, -5.0))
    # The same lattice on every plane.
    for plane in ("left", "top", "right"):
        assert snap_point((8.0, 4.0), iso.replace(isoplane=plane)) == pytest.approx(
            (5 * SQRT3, 5.0)
        )


def test_the_axes_the_crosshair_and_ortho_follow() -> None:
    assert snap_axes(CadGridSnap()) == (0.0, math.pi / 2)
    turned = CadGridSnap(snap_angle=0.25)
    assert snap_axes(turned) == (0.25, math.pi / 2 + 0.25)
    iso = CadGridSnap(isometric=True)
    assert snap_axes(iso.replace(isoplane="left")) == ISOPLANE_AXES["left"]
    assert [math.degrees(a) for a in snap_axes(iso.replace(isoplane="top"))] == pytest.approx(
        [30, 150]
    )
    assert [math.degrees(a) for a in snap_axes(iso.replace(isoplane="right"))] == pytest.approx(
        [30, 90]
    )
    assert [next_isoplane(p) for p in ("left", "top", "right")] == ["top", "right", "left"]


def test_ortho_keeps_a_point_on_the_closer_axis() -> None:
    assert ortho((1.0, 1.0), (5.0, 2.0)) == (5.0, 1.0), "exactly the point's X"
    assert ortho((1.0, 1.0), (2.0, 5.0)) == (1.0, 5.0)
    top = (math.radians(30), math.radians(150))
    x, y = ortho((0.0, 0.0), (10.0, 4.0), top)
    assert math.degrees(math.atan2(y, x)) == pytest.approx(30.0)
    x, y = ortho((0.0, 0.0), (-10.0, 4.0), top)
    assert math.degrees(math.atan2(y, x)) == pytest.approx(150.0)
    x, y = ortho((0.0, 0.0), (10.0, -6.0), top)
    assert math.degrees(math.atan2(y, x)) == pytest.approx(-30.0), "back along 150°"
    assert math.hypot(x, y) == pytest.approx(abs(10 * math.cos(math.radians(150)) - 6 * 0.5))


def test_polarsnap_steps_along_a_path_from_its_origin() -> None:
    tracker = Tracker()
    polar = PolarSettings(math.radians(90))
    free = tracker.track(
        (7.3, 0.1), 0.5, otrack=False, ext=False, par=False, base=(0.0, 0.0), polar=polar
    )
    assert free is not None and free.point == pytest.approx((7.3, 0.0))
    stepped = tracker.track(
        (7.3, 0.1), 0.5, otrack=False, ext=False, par=False, base=(0.0, 0.0), polar=polar, step=2.0
    )
    assert stepped is not None and stepped.point == pytest.approx((8.0, 0.0))
    assert stepped.labels[0][1] == pytest.approx(8.0), "the tooltip's distance too"
    near = tracker.track(
        (0.6, 0.0), 0.5, otrack=False, ext=False, par=False, base=(0.0, 0.0), polar=polar, step=2.0
    )
    assert near is not None and near.point == pytest.approx((2.0, 0.0)), "one step at least"
    assert polar_step(CadGridSnap(snap_spacing=(0.25, 1.0)), 0.0) == 0.25, "the snap's X"
    assert polar_step(CadGridSnap(), 3.0) == 3.0


def test_the_user_s_snap_type_and_polar_distance() -> None:
    bus = EventBus()
    seen: list[DraftingChanged] = []
    bus.subscribe(DraftingChanged, seen.append)
    d = Drafting(bus)
    assert (d.snap_type, d.polar_distance) == ("grid", 0.0), "AutoCAD's at first"
    d.set_snap_type("polar")
    d.set_snap_type("polar")
    d.set_polar_distance(2.5)
    assert [(e.snap_type, e.polar_distance) for e in seen] == [("polar", 0.0), ("polar", 2.5)]
    with pytest.raises(ValueError, match="snap type"):
        d.set_snap_type("iso")
    for bad in (-1.0, math.inf, math.nan):
        with pytest.raises(ValueError, match="polar distance"):
            d.set_polar_distance(bad)
    assert (d.snap_type, d.polar_distance) == ("polar", 2.5)


def test_the_crosshair_follows_the_isometric_plane() -> None:
    style = Crosshair(size=100)
    area = QRectF(0, 0, 400, 300)
    plain = crosshair_lines(style, QPointF(200, 150), area, 5.0)
    assert {(round(line.angle()) % 180) for line in plain[:4]} == {0, 90}
    left = crosshair_lines(style, QPointF(200, 150), area, 5.0, axes=ISOPLANE_AXES["left"])
    arms = left[:4]
    # Qt's angles count counterclockwise on screen, as the drawing's.
    assert sorted({round(line.angle()) % 180 for line in arms}) == [90, 150]
    upright = [line for line in arms if round(line.angle()) % 180 == 90]
    assert all(line.x1() == line.x2() == 200 for line in upright), "exactly upright"
    # Each arm leaves the pick box where it crosses its side.
    assert all(
        max(abs(line.x1() - 200), abs(line.y1() - 150)) == pytest.approx(5.0) for line in arms
    )
    assert len(left) == 8, "the four arms, then the box's sides"


def test_snap_and_its_options() -> None:
    h = Harness()
    h.run("SNAP")
    assert h.prompt().text == (
        "Specify snap spacing or [ON/OFF/Aspect(A)/Style(S)/Type(T)] <0.5000>:"
    )
    h.run("2")
    assert h.document.grid_snap.snap, "a spacing turns it on"
    assert h.document.grid_snap.snap_spacing == (2.0, 2.0)
    h.run("SNAP", "OFF")
    assert not h.document.grid_snap.snap
    h.run("SNAP", "A", "1", "3")
    assert h.document.grid_snap.snap_spacing == (1.0, 3.0)
    h.run("SNAP", "S", "I", "4")
    settings = h.document.grid_snap
    assert settings.isometric and settings.snap_spacing == (1.0, 4.0)
    h.run("SNAP", "A")
    assert h.messages()[-1] == "The Aspect option is not available while the snap is isometric."
    h.run("SNAP", "S", "S", "A", "0.5", "0.25")
    settings = h.document.grid_snap
    assert not settings.isometric and settings.snap_spacing == (0.5, 0.25)
    h.run("SNAP", "T", "P")
    assert h.session.drafting.snap_type == "polar"
    h.run("SNAP", "0")
    assert h.messages()[-1] == "Type a number greater than zero."
    h.runner.cancel()
    assert h.document.undo_history == [] and not h.document.is_modified, "no edit"


def test_isodraft_and_isoplane() -> None:
    h = Harness()
    h.run("ISODRAFT")
    assert h.prompt().text == ("Enter option [Orthographic(O)/Left(L)/Top(T)/Right(R)] <O>:")
    h.run("T")
    assert (h.document.grid_snap.isometric, h.document.grid_snap.isoplane) == (True, "top")
    h.run("ISOPLANE")
    assert h.messages()[-1] == "Current isometric plane is: Top"
    assert h.prompt().text == "Enter isometric plane setting [Left(L)/Top(T)/Right(R)] <R>:"
    h.run("")
    assert h.document.grid_snap.isoplane == "right", "Enter: the next"
    assert h.messages()[-1] == "Current isometric plane is: Right"
    h.run("ISOPLANE", "L")
    assert h.document.grid_snap == CadGridSnap(isometric=True, isoplane="left")
    h.run("ISODRAFT", "O")
    assert not h.document.grid_snap.isometric
    assert h.document.grid_snap == CadGridSnap(isoplane="left"), "the plane kept"


def snapping(main: MainWindow, tmp_path: Path, **settings: Any) -> Viewport:
    """The plan test drawing, object snaps off, the snap set as given."""
    viewport = plan(main, tmp_path)
    main.drafting_bar.osnap_action.trigger()  # F3: off
    document = viewport.document
    main.session.set_grid_snap(document, document.grid_snap.replace(**settings))
    main.runner.registry.register(Command("FROMORIGIN", from_origin))
    return viewport


def test_the_cursor_and_the_crosshair_go_to_the_snap(
    window: MainWindow,  # noqa: F811 (fixture)
    tmp_path: Path,
) -> None:
    viewport = snapping(window, tmp_path, snap=True, snap_spacing=(5.0, 5.0))
    window.session.drafting.set_polar(False)
    window.runner.execute("FROMORIGIN")
    mouse(viewport, QEvent.Type.MouseMove, (41.3, 13.2))
    assert viewport.target == (40.0, 15.0)
    crosshair = viewport.crosshair_at
    assert crosshair is not None
    assert crosshair.toTuple() == pytest.approx(viewport.screen_point((40.0, 15.0)).toTuple())
    window.drafting_bar.ortho_action.trigger()  # F8
    mouse(viewport, QEvent.Type.MouseMove, (41.3, 3.2))
    assert viewport.target == (40.0, 0.0), "the snapped cursor, kept straight"
    mouse(viewport, QEvent.Type.MouseButtonPress, (41.3, 3.2))
    assert window.command_window.history.toPlainText().splitlines()[-1] == "got 40,0"
    # F9 off: the cursor itself again.
    window.snap_switch.action.trigger()
    window.runner.execute("FROMORIGIN")
    window.drafting_bar.ortho_action.trigger()  # F8 off
    mouse(viewport, QEvent.Type.MouseMove, (41.3, 13.2))
    assert viewport.target == pytest.approx((41.3, 13.2), abs=0.5)
    assert viewport.target != (40.0, 15.0)


def test_isometric_ortho_and_crosshair(
    window: MainWindow,  # noqa: F811 (fixture)
    tmp_path: Path,
) -> None:
    viewport = snapping(window, tmp_path, isometric=True, isoplane="top")
    window.session.drafting.set_ortho(True)
    assert viewport.crosshair_axes == snap_axes(viewport.document.grid_snap)
    window.runner.execute("FROMORIGIN")
    mouse(viewport, QEvent.Type.MouseMove, (40.0, 20.0))
    assert viewport.target is not None
    x, y = viewport.target
    assert math.degrees(math.atan2(y, x)) == pytest.approx(30.0), "along the top plane's 30°"
    # F5: the right plane, 30° and 90°.
    window.isodraft_switch.isoplane_action.trigger()
    assert viewport.document.grid_snap.isoplane == "right"
    assert viewport.crosshair_axes == pytest.approx(ISOPLANE_AXES["right"])
    mouse(viewport, QEvent.Type.MouseMove, (5.0, 30.0))
    assert viewport.target is not None and viewport.target[0] == pytest.approx(0.0)


def test_polarsnap_in_the_viewport(
    window: MainWindow,  # noqa: F811 (fixture)
    tmp_path: Path,
) -> None:
    viewport = snapping(window, tmp_path, snap=True, snap_spacing=(5.0, 5.0))
    drafting = window.session.drafting
    drafting.set_polar(True)
    drafting.set_snap_type("polar")
    drafting.set_polar_distance(7.0)
    window.runner.execute("FROMORIGIN")
    mouse(viewport, QEvent.Type.MouseMove, (30.0, 0.3))
    assert viewport.target == pytest.approx((28.0, 0.0)), "four steps of 7 along 0°"
    # Off the paths, the cursor is free: PolarSnap steps only along them.
    mouse(viewport, QEvent.Type.MouseMove, (30.0, 13.0))
    assert viewport.target == pytest.approx((30.0, 13.0), abs=0.5)


def test_the_status_bar_s_snap_and_isodraft(
    window: MainWindow,  # noqa: F811 (fixture)
    tmp_path: Path,
) -> None:
    snap, iso = window.snap_switch, window.isodraft_switch
    document = window.session.new_document()
    assert snap.action.shortcut() == QKeySequence(Qt.Key.Key_F9)
    assert iso.isoplane_action.shortcut() == QKeySequence(Qt.Key.Key_F5)
    assert snap.action in window.actions() and iso.isoplane_action in window.actions()
    assert not snap.action.isChecked() and not iso.action.isChecked(), "AutoCAD's template"
    snap.action.trigger()
    assert document.grid_snap.snap and snap.action.isChecked()
    # The menu: PolarSnap chosen, which turns the snap on, the user's type.
    snap.action.trigger()
    snap.type_actions["polar"].trigger()
    assert window.session.drafting.snap_type == "polar" and document.grid_snap.snap
    assert snap.type_actions["polar"].isChecked() and not snap.type_actions["grid"].isChecked()
    iso.plane_actions["right"].trigger()
    assert (document.grid_snap.isometric, document.grid_snap.isoplane) == (True, "right")
    assert iso.action.isChecked() and iso.plane_actions["right"].isChecked()
    iso.isoplane_action.trigger()  # F5
    assert document.grid_snap.isoplane == "left" and iso.plane_actions["left"].isChecked()
    iso.action.trigger()
    assert not document.grid_snap.isometric and not iso.plane_actions["left"].isChecked()
    # Another drawing shows its own.
    other = window.session.new_document()
    assert not snap.action.isChecked() and other.grid_snap.isoplane == "left"
    assert document.undo_history == [] and not document.is_modified, "no edit"


def test_a_new_drawing_snaps_nothing() -> None:
    settings = CadApplication().create_document("nueva").grid_snap
    assert not settings.snap and not settings.isometric


def test_the_snap_type_and_polar_distance_are_kept_for_the_next_session(
    qtbot: QtBot, tmp_path: Path
) -> None:
    settings = QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)
    first = MainWindow(settings)
    qtbot.addWidget(first)
    first.session.drafting.set_snap_type("polar")
    first.session.drafting.set_polar_distance(2.5)
    settings.sync()
    again = MainWindow(QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(again)
    assert (again.session.drafting.snap_type, again.session.drafting.polar_distance) == (
        "polar",
        2.5,
    )
    # Something unreadable is left alone: AutoCAD's defaults.
    settings.setValue("snap_type", "iso")
    settings.setValue("polar_distance", "lejos")
    settings.sync()
    third = MainWindow(QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat))
    qtbot.addWidget(third)
    assert (third.session.drafting.snap_type, third.session.drafting.polar_distance) == (
        "grid",
        0.0,
    )
