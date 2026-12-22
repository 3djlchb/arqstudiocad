"""AutoSnap as AutoCAD's (milestone 02.16): the marker, the magnet, the
tooltip and the aperture box, their sizes in Options > Drafting, Tab
stepping through the snaps under the cursor, and Apparent intersection in
the plan and in the 3D views."""

import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QObject, QPointF, QSettings, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_id_xyz import drawing, screen3
from test_point_input import from_origin, history, mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.commands import Command
from arqstudiocad.core import CadApplication, CadDocument, CadView
from arqstudiocad.dynamic_input import DynamicInput
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import Options, OptionsDialog, save_options, saved_options
from arqstudiocad.ui.overlay import Fill, Label, Overlay, Stroke
from arqstudiocad.ui.viewport import TOOLTIP_OFFSET, AutoSnap, Viewport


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


def ask(window: MainWindow) -> None:
    """A point prompt in the plan, from (0,0): it says the point it got."""
    window.runner.registry.register(Command("FROMORIGIN", from_origin))
    window.runner.execute("FROMORIGIN")


def logical(viewport: Viewport, world: tuple[float, float]) -> tuple[float, float]:
    x, y = viewport.view.to_screen(*world)
    ratio = viewport.devicePixelRatioF()
    return (x / ratio, y / ratio)


def pixels(viewport: Viewport, n: float) -> float:
    """``n`` logical pixels in world units, in the plan."""
    return n * viewport.devicePixelRatioF() / viewport.view.scale


def autosnap(window: MainWindow, **changes: Any) -> None:
    window.apply_options(replace(window.options_values(), **changes))


def marker_strokes(viewport: Viewport) -> list[Stroke]:
    color = viewport.marker_color
    wanted = (color.red(), color.green(), color.blue(), color.alpha())
    return [
        item
        for item in viewport.overlay().items
        if isinstance(item, Stroke) and item.color == wanted and item.width == 2.0
    ]


def label(viewport: Viewport, text: str) -> Label | None:
    return next((lab for lab in viewport.overlay().labels if lab.text == text), None)


def key(widget: QObject, which: Qt.Key, text: str = "\t") -> None:
    modifiers = (
        Qt.KeyboardModifier.ShiftModifier
        if which == Qt.Key.Key_Backtab
        else Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, which, modifiers, text))


# Options > Drafting


def test_drafting_options_are_autocads_and_kept(tmp_path: Path) -> None:
    assert Options().autosnap == AutoSnap()
    assert AutoSnap() == AutoSnap(True, True, True, False, 6, 10), "AutoCAD's defaults"
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    changed = replace(
        Options(), autosnap_magnet=False, aperture_box=True, marker_size=9, aperture=25
    )
    save_options(settings, changed, ("autosnap_magnet", "aperture_box", "marker_size", "aperture"))
    settings.sync()
    again = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    assert saved_options(again).autosnap == AutoSnap(True, False, True, True, 9, 25)
    again.setValue("options/aperture", 99)
    again.setValue("options/autosnap_marker", "maybe")
    read = saved_options(again)
    assert read.aperture == 10 and read.autosnap_marker, "out of range or not a switch"


def test_the_drafting_page_edits_autosnap(qtbot: QtBot) -> None:
    applied: list[Options] = []
    d = OptionsDialog(Options(), applied.append)
    qtbot.addWidget(d)
    d.autosnap_magnet.setChecked(False)
    d.aperture_box.setChecked(True)
    d.aperture_spin.setValue(20)
    d.marker_size_spin.setValue(8)
    assert d.pending.autosnap == AutoSnap(True, False, True, True, 8, 20)
    d.apply()
    assert applied[-1].autosnap == d.pending.autosnap
    d.sidebar.setCurrentRow(3)
    assert d.section() == "drafting"
    d.reset_section()
    assert d.pending.autosnap == AutoSnap()
    assert d.aperture_spin.value() == 10 and d.autosnap_magnet.isChecked()


def test_options_reach_every_viewport(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    autosnap(window, autosnap_magnet=False, aperture=25)
    assert viewport.autosnap == AutoSnap(magnet=False, aperture=25)


# The marker, the magnet, the tooltip and the aperture box


def test_the_magnet_locks_the_crosshair_on_the_snap(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0), a circle at (50,40)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    assert viewport.snap is not None and viewport.snap.kind == "END"
    at = viewport.crosshair_at
    assert at is not None and (at.x(), at.y()) == pytest.approx(logical(viewport, (100.0, 0.0)))
    autosnap(window, autosnap_magnet=False)
    at, cursor = viewport.crosshair_at, viewport.cursor_at
    assert at is not None and cursor is not None and at == cursor, "the crosshair stays put"
    assert viewport.target == (100.0, 0.0), "the click still takes the snap"


def test_the_marker_and_the_tooltip_follow_their_switches(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    # AutoSnap's boxes alone: not pointer input's fields (ADR 0062).
    window.session.drafting.set_dynamic_input(DynamicInput(mode=0))
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    (square,) = marker_strokes(viewport)
    xs = [x for x, _ in square.points]
    assert max(xs) - min(xs) == pytest.approx(12.0), "6 pixels each side"
    tip = label(viewport, "Endpoint")
    assert tip is not None
    box = next(
        item
        for item in viewport.overlay().items
        if isinstance(item, Fill) and item.min[0] < tip.at[0] < item.max[0]
    )
    end = logical(viewport, (100.0, 0.0))
    dx, dy = TOOLTIP_OFFSET
    assert box.min[0] == pytest.approx(end[0] + dx), "to the right of the crosshair"
    # Below it, or above where the view ends first.
    below = box.min[1] == pytest.approx(end[1] + dy)
    assert below or box.max[1] == pytest.approx(end[1] - dy)
    autosnap(window, marker_size=10)
    (square,) = marker_strokes(viewport)
    xs = [x for x, _ in square.points]
    assert max(xs) - min(xs) == pytest.approx(20.0)
    autosnap(window, autosnap_marker=False)
    assert not marker_strokes(viewport) and label(viewport, "Endpoint") is not None
    autosnap(window, autosnap_tooltip=False)
    assert label(viewport, "Endpoint") is None
    assert not any(isinstance(item, Fill) for item in viewport.overlay().items)
    assert viewport.target == (100.0, 0.0), "snapping goes on unseen"


def test_a_tooltip_near_the_edge_goes_the_other_way(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    corner = QPointF(viewport.width() - 5.0, viewport.height() - 5.0)
    out = Overlay()
    viewport._tooltip_items(out, corner, "Endpoint")
    (box,) = [item for item in out.items if isinstance(item, Fill)]
    dx, dy = TOOLTIP_OFFSET
    assert box.max == pytest.approx((corner.x() - dx, corner.y() - dy)), "above and to the left"
    out = Overlay()
    viewport._tooltip_items(out, QPointF(5.0, 5.0), "Endpoint")
    (box,) = [item for item in out.items if isinstance(item, Fill)]
    assert box.min == pytest.approx((5.0 + dx, 5.0 + dy)), "below and to the right"


def test_the_aperture_box_shows_the_aperture(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    # AutoSnap's boxes alone: not pointer input's fields (ADR 0062).
    window.session.drafting.set_dynamic_input(DynamicInput(mode=0))
    ask(window)

    def boxes() -> list[Stroke]:
        return [
            item
            for item in viewport.overlay().items
            if isinstance(item, Stroke) and item.crisp and item.closed
        ]

    mouse(viewport, QEvent.Type.MouseMove, (30.0, 20.0))  # nothing near
    assert not boxes(), "off at first, as AutoCAD's APBOX"
    autosnap(window, aperture_box=True, aperture=15)
    (box,) = boxes()
    at = viewport.crosshair_at
    assert at is not None
    xs = [x for x, _ in box.points]
    assert (min(xs), max(xs)) == pytest.approx((at.x() - 15, at.x() + 15))
    window.session.drafting.set_osnap(False)
    assert not boxes(), "not without running snaps"


def test_the_aperture_size_is_how_far_snaps_reach(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    near = (100.0 + pixels(viewport, 14.0), 0.0)
    mouse(viewport, QEvent.Type.MouseMove, near)
    assert viewport.snap is None, "beyond APERTURE's 10 pixels"
    autosnap(window, aperture=20)
    mouse(viewport, QEvent.Type.MouseMove, (near[0], 0.1))
    assert viewport.snap is not None and viewport.target == (100.0, 0.0)


# Tab


def test_tab_steps_through_the_snaps_under_the_cursor(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_snaps({"END", "NEA"})
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    assert [s.kind for s in viewport.snaps] == ["END"], "the rest found only when Tab asks"
    assert viewport.target == (100.0, 0.0)
    key(viewport, Qt.Key.Key_Tab)
    assert [s.kind for s in viewport.snaps] == ["END", "NEA"]
    assert viewport.snap is not None and viewport.snap.kind == "NEA"
    assert viewport.target == pytest.approx((99.0, 0.0))
    assert label(viewport, "Nearest") is not None
    key(viewport, Qt.Key.Key_Backtab)
    assert viewport.target == (100.0, 0.0)
    key(viewport, Qt.Key.Key_Tab)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    assert viewport.target == pytest.approx((99.0, 0.0)), (
        "kept while the cursor rests on the same snaps"
    )
    mouse(viewport, QEvent.Type.MouseButtonPress, (99.0, 1.0))
    assert history(window)[-1] == "got 99,0"


def test_tab_with_one_snap_or_none_is_left_alone(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    assert len(viewport.snaps) == 1
    assert not viewport.cycle_snap()
    window.runner.execute("")  # Enter: the command ends
    assert not viewport.cycle_snap(), "no point is asked for"


def test_tab_on_an_empty_command_line_steps_too(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.session.drafting.set_snaps({"END", "NEA"})
    ask(window)
    mouse(viewport, QEvent.Type.MouseMove, (99.0, 1.0))
    line = window.command_window.input
    line.setText("1")
    key(line, Qt.Key.Key_Tab)
    assert viewport.target == (100.0, 0.0), "not while something is typed"
    line.clear()
    key(line, Qt.Key.Key_Tab)
    assert viewport.target == pytest.approx((99.0, 0.0))


# Apparent intersection


def crossing(tmp_path: Path, name: str = "crossing.dxf") -> Path:
    """A line (0,0,0)-(100,0,0) and one (50,-50,30)-(50,50,30) above it."""
    lines = [
        ("0", "0", "0", "100", "0", "0"),
        ("50", "-50", "30", "50", "50", "30"),
    ]
    codes = ["0", "SECTION", "2", "ENTITIES"]
    for x0, y0, z0, x1, y1, z1 in lines:
        codes += ["0", "LINE", "8", "0", "10", x0, "20", y0, "30", z0]
        codes += ["11", x1, "21", y1, "31", z1]
    codes += ["0", "ENDSEC", "0", "EOF", ""]
    path = tmp_path / name
    path.write_text("\n".join(codes), encoding="ascii")
    return path


def test_apparent_intersection_in_the_plan_is_where_they_cross(
    window: MainWindow, tmp_path: Path
) -> None:
    document = window.session.open_document(crossing(tmp_path))
    QApplication.processEvents()
    viewport = window.viewports[document.id]
    ask(window)
    window.runner.execute("APP")
    mouse(viewport, QEvent.Type.MouseMove, (50.4, 0.3))
    assert viewport.snap is not None and viewport.snap.kind == "APP"
    assert viewport.target == pytest.approx((50.0, 0.0))
    assert len(marker_strokes(viewport)) == 3, "a cross in a square"
    assert label(viewport, "Apparent Intersection") is not None
    mouse(viewport, QEvent.Type.MouseButtonPress, (50.4, 0.3))
    assert history(window)[-1] == "got 50,0"


def test_the_core_lists_every_snap_the_first_as_snap_gives(tmp_path: Path) -> None:
    document = CadApplication().open_document(crossing(tmp_path))
    found = document.snaps((49.0, 1.0), 3.0, ["END", "APP", "NEA"], every=True)
    first = document.snap((49.0, 1.0), 3.0, ["END", "APP", "NEA"])
    assert found and found[0] == first
    assert [s.kind for s in found] == ["APP", "NEA"]
    assert document.snaps((49.0, 1.0), 3.0, ["END", "APP", "NEA"]) == found[:1], "the first kind"
    # Both lines' middles are where they cross: one place, a middle.
    found = document.snaps((49.0, 1.0), 3.0, ["MID", "APP"], every=True)
    assert [s.kind for s in found] == ["MID"]
    assert document.snaps((49.0, 1.0), 3.0, []) == []
    with pytest.raises(ValueError, match="APP"):
        document.snaps((49.0, 1.0), 3.0, ["XYZ"])


def spatial(document: CadDocument, name: str) -> CadView:
    view = CadView(document, 800, 600)
    view.view = name
    view.zoom_extents()
    return view


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # Seen from above they cross at (50,0); the upper one is nearer.
        ("top", (50.0, 0.0, 30.0)),
        # From the south-west at x = 80 on the lower one, (50,-30) on the
        # upper, which is nearer.
        ("swiso", (50.0, -30.0, 30.0)),
    ],
)
def test_apparent_intersection_in_a_3d_view_takes_the_nearer_line(
    tmp_path: Path, name: str, expected: tuple[float, float, float]
) -> None:
    view = spatial(CadApplication().open_document(crossing(tmp_path)), name)
    sx, sy = screen3(view, expected)
    found = view.snap_points3(sx + 2, sy - 1, 10, ["APP"])
    assert len(found) == 1
    kind, point, screen = found[0]
    assert kind == "APP"
    assert point == pytest.approx(expected, abs=1e-9)
    assert screen == pytest.approx((sx, sy), abs=1e-6)
    assert view.snap_point3(sx + 2, sy - 1, 10, ["APP"]) == found[0]


def test_in_a_3d_view_an_endpoint_wins_over_apparent_intersection_at_one_place(
    tmp_path: Path,
) -> None:
    # Seen from above, a line 30 higher crosses the lower one's end: the
    # apparent intersection, on the upper line, is nearer, but the end is
    # a point snap at that very place.
    codes = ["0", "SECTION", "2", "ENTITIES"]
    for x0, y0, z0, x1, y1, z1 in (
        ("0", "0", "0", "100", "0", "0"),
        ("0", "-50", "30", "0", "50", "30"),
    ):
        codes += ["0", "LINE", "8", "0", "10", x0, "20", y0, "30", z0]
        codes += ["11", x1, "21", y1, "31", z1]
    codes += ["0", "ENDSEC", "0", "EOF", ""]
    path = tmp_path / "touching.dxf"
    path.write_text("\n".join(codes), encoding="ascii")
    view = spatial(CadApplication().open_document(path), "top")
    sx, sy = screen3(view, (0.0, 0.0, 0.0))
    assert [k for k, _, _ in view.snap_points3(sx + 1, sy, 10, ["APP"])] == ["APP"]
    found = view.snap_points3(sx + 1, sy, 10, ["END", "APP"])
    assert [(kind, point) for kind, point, _ in found] == [("END", (0.0, 0.0, 0.0))]


def test_id_takes_the_apparent_intersection_in_a_3d_view(
    window: MainWindow, tmp_path: Path
) -> None:
    document = window.session.open_document(crossing(tmp_path))
    QApplication.processEvents()
    viewport = window.viewports[document.id]
    viewport.set_view("swiso")
    window.session.drafting.set_snaps({"APP"})
    window.runner.execute("ID")
    sx, sy = screen3(viewport.view, (50.0, -30.0, 30.0))
    ratio = viewport.devicePixelRatioF()
    at = QPointF(sx / ratio + 2, sy / ratio - 1)
    for kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
        button = (
            Qt.MouseButton.LeftButton
            if kind == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton
        )
        event = QMouseEvent(
            kind,
            at,
            viewport.mapToGlobal(at),
            button,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(viewport, event)
        if kind == QEvent.Type.MouseMove:
            assert viewport.snap is not None and viewport.snap.kind == "APP"
            assert label(viewport, "Apparent Intersection") is not None
            magnet = viewport.crosshair_at
            assert magnet is not None
            assert math.dist((magnet.x(), magnet.y()), (sx / ratio, sy / ratio)) < 1e-6
    assert history(window)[-1] == "X = 50     Y = -30     Z = 30"


def test_tab_steps_through_the_snaps_in_a_3d_view(window: MainWindow, tmp_path: Path) -> None:
    # A circle of radius 5 at (30,20), 7 up: its quadrant under the cursor,
    # its center found only when Tab asks for every snap.
    view = spatial(drawing(tmp_path), "swiso")
    sx, sy = screen3(view, (30.0, 25.0, 7.0))
    quick = view.snap_points3(sx + 1, sy, 10, ["QUA", "CEN"])
    every = view.snap_points3(sx + 1, sy, 10, ["QUA", "CEN"], True)
    assert [k for k, _, _ in quick] == ["QUA"]
    assert [(k, p) for k, p, _ in every] == [("QUA", (30.0, 25.0, 7.0)), ("CEN", (30.0, 20.0, 7.0))]
    document = window.session.open_document(Path(tmp_path / "synthetic-xyz.dxf"))
    QApplication.processEvents()
    viewport = window.viewports[document.id]
    viewport.set_view("swiso")
    window.session.drafting.set_snaps({"QUA", "CEN"})
    window.runner.execute("ID")
    sx, sy = screen3(viewport.view, (30.0, 25.0, 7.0))
    ratio = viewport.devicePixelRatioF()
    at = QPointF(sx / ratio + 1, sy / ratio)
    for kind in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
        if kind == QEvent.Type.MouseButtonPress:
            assert viewport.snap is not None and viewport.snap.kind == "QUA"
            key(viewport, Qt.Key.Key_Tab)
            assert viewport.snap is not None and viewport.snap.kind == "CEN"
            assert label(viewport, "Center") is not None
        button = (
            Qt.MouseButton.LeftButton
            if kind == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton
        )
        event = QMouseEvent(
            kind,
            at,
            viewport.mapToGlobal(at),
            button,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(viewport, event)
    assert history(window)[-1] == "X = 30     Y = 20     Z = 7"
