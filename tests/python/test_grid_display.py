"""The grid in the application (milestone 02.18, delivery 2): drawn under
the drawing by the view, as the drawing's settings say and in colors from
the background; set through the session, no edit of the drawing; the GRID
command, F7, the status bar's switch and the viewport controls' menu."""

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QKeySequence
from pytestqt.qtbot import QtBot
from test_trim import Harness

from arqstudiocad.core import (
    CadApplication,
    CadDocument,
    CadGridSnap,
    CadView,
    InvalidGeometryError,
)
from arqstudiocad.events import GridSnapChanged
from arqstudiocad.ui.grid import grid_colors
from arqstudiocad.ui.main_window import MainWindow

DARK = (33, 40, 48)
MINOR = (90, 10, 10, 255)
MAJOR = (10, 90, 10, 255)


def test_the_colors_are_faint_on_either_background() -> None:
    minor, major = grid_colors(DARK)
    assert all(d < m < j for d, m, j in zip(DARK, minor, major, strict=False)), "lighter"
    assert minor[3] == major[3] == 255
    light = (250, 250, 250)
    minor, major = grid_colors(light)
    assert all(b > m > j for b, m, j in zip(light, minor, major, strict=False)), "darker"
    # Faint: the minor lines a little away, the major about twice as far.
    assert 0 < 250 - minor[0] < 40 and 250 - major[0] > 1.8 * (250 - minor[0])


def pixel(image: bytes, view: CadView, x: int, y: int) -> tuple[int, int, int]:
    i = (y * view.width + x) * 4
    return image[i], image[i + 1], image[i + 2]


def plain_view(doc: CadDocument) -> tuple[CadView, float]:
    """A 200 by 200 view of ``doc`` with its grid 20 pixels apart, not
    adaptive, everywhere; returns it and the spacing."""
    view = CadView(doc, 200, 200)
    view.background = DARK
    across = view.to_screen(1.0, 0.0)[0] - view.to_screen(0.0, 0.0)[0]
    spacing = 20.0 / across
    doc.set_grid_snap(
        CadGridSnap(grid_spacing=(spacing, spacing), adaptive=False, beyond_limits=True)
    )
    return view, spacing


def column(view: CadView, x: float) -> int:
    return math.floor(view.to_screen(x, 0.0)[0])


def test_the_view_draws_the_drawing_s_grid_under_it() -> None:
    doc = CadApplication().create_document("rejilla")
    view, spacing = plain_view(doc)
    row = math.floor(view.to_screen(0.0, spacing / 2)[1])
    at_zero, at_one, between = column(view, 0.0), column(view, spacing), column(view, spacing / 2)
    assert 0 <= at_zero < at_one < 200 and 0 <= row < 200, "on screen"

    image = view.render()
    assert pixel(image, view, at_zero, row) == DARK, "no grid until the view has colors"

    view.grid_colors = (MINOR, MAJOR)
    assert view.grid_colors == (MINOR, MAJOR)
    image = view.render()
    assert pixel(image, view, at_zero, row) == MAJOR[:3], "x = 0, a major line"
    assert pixel(image, view, at_one, row) == MINOR[:3], "the next, a minor one"
    assert pixel(image, view, between, row) == DARK, "between them"

    # Turned off in the drawing: gone at the next drawing of the view.
    doc.set_grid_snap(doc.grid_snap.replace(grid=False))
    assert pixel(view.render(), view, at_one, row) == DARK
    doc.set_grid_snap(doc.grid_snap.replace(grid=True))
    # Ten pixels apart: drawn at a pixel ratio of 1; at 2, five logical
    # pixels, too dense, and not adaptive: none.
    doc.set_grid_snap(doc.grid_snap.replace(grid_spacing=(spacing / 2, spacing / 2)))
    assert pixel(view.render(), view, at_one, row) == MINOR[:3], "10 px apart at 1"
    assert pixel(view.render(2.0), view, at_one, row) == DARK, "too dense at 2"
    view.grid_colors = None
    assert pixel(view.render(), view, at_one, row) == DARK, "no colors, no grid"


def test_a_view_of_a_tiled_viewport_draws_that_viewport_s_grid() -> None:
    """ADR 0052 D2: each viewport has its own grid; the current one's is
    the drawing's ``grid_snap``."""
    doc = CadApplication().create_document("ventanas")
    plain_view(doc)
    _, other = (tile[0] for tile in doc.apply_viewport_layout("two-vertical"))
    second = CadView(doc, 200, 200, other)
    second.background = DARK
    second.grid_colors = (MINOR, MAJOR)
    at_zero = column(second, 0.0)
    row = math.floor(second.to_screen(0.0, 0.0)[1]) - 3
    assert 0 <= at_zero < 200 and 0 <= row < 200, "on screen"
    assert pixel(second.render(), second, at_zero, row) == MAJOR[:3], "its grid, copied"
    doc.set_grid_snap_of(other, doc.grid_snap_of(other).replace(grid=False))
    assert pixel(second.render(), second, at_zero, row) == DARK, "turned off in it"
    assert doc.grid_snap.grid, "not in the current one"


def test_the_session_sets_the_grid_and_says_so_once() -> None:
    h = Harness()
    off = h.document.grid_snap.replace(grid=False)
    h.session.set_grid_snap(h.document, off)
    h.session.set_grid_snap(h.document, off)
    said = [e for e in h.events if isinstance(e, GridSnapChanged)]
    assert said == [GridSnapChanged(h.document.id, off)], "once, as it changed"
    assert h.document.grid_snap == off
    assert h.document.is_modified is False and h.document.undo_history == [], "no edit"
    with pytest.raises(InvalidGeometryError):
        h.session.set_grid_snap(h.document, off.replace(snap_spacing=(0.0, 1.0)))
    assert h.document.grid_snap == off, "kept nothing"


def test_grid_turns_it_on_and_off_and_sets_its_spacing() -> None:
    h = Harness()
    h.run("GRID")
    assert h.prompt().text == (
        "Specify grid spacing(X) or "
        "[ON/OFF/Snap(S)/Major(M)/aDaptive(D)/Limits(L)/Follow(F)/Aspect(A)] <0.5000>:"
    )
    h.run("OFF")
    assert not h.document.grid_snap.grid and h.runner.active is None
    h.run("GRID", "2.5")
    assert h.document.grid_snap.grid, "a spacing turns it on"
    assert h.document.grid_snap.grid_spacing == (2.5, 2.5)
    h.run("GRID", "S")
    assert h.document.grid_snap.grid_spacing == (0.0, 0.0), "follows the snap's"
    h.run("GRID", "A", "1", "3")
    assert h.document.grid_snap.grid_spacing == (1.0, 3.0)
    h.run("GRID", "")
    assert h.document.grid_snap.grid_spacing == (1.0, 1.0), "Enter: the shown spacing"
    assert h.document.undo_history == [] and not h.document.is_modified, "no edit"


def test_grid_s_other_options() -> None:
    h = Harness()
    h.run("GRID", "M", "2.5")
    assert h.messages()[-1] == "Type a whole number from 1 to 100.", "whole"
    h.run("101", "10")
    assert h.document.grid_snap.grid_major == 10 and h.runner.active is None
    h.run("GRID", "D", "Y", "Y")
    assert (h.document.grid_snap.adaptive, h.document.grid_snap.subdivide) == (True, True)
    h.run("GRID", "D", "N")
    assert (h.document.grid_snap.adaptive, h.document.grid_snap.subdivide) == (False, False)
    assert h.runner.active is None, "no subdivision asked when not adaptive"
    h.run("GRID", "L")
    assert h.prompt().text == "Display grid beyond Limits [Yes(Y)/No(N)] <Y>:"
    h.run("N")
    assert not h.document.grid_snap.beyond_limits
    h.run("GRID", "F", "Y")
    assert h.document.grid_snap.follow_ucs
    h.document.set_grid_snap(h.document.grid_snap.replace(isometric=True))
    h.run("GRID", "A")
    assert h.messages()[-1] == ("The Aspect option is not available while the snap is isometric.")
    assert h.runner.active is None


@pytest.fixture
def settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat)


def window_with(qtbot: QtBot, settings: QSettings) -> MainWindow:
    w = MainWindow(settings)
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_f7_and_the_switch_turn_the_active_drawing_s_grid(
    qtbot: QtBot, settings: QSettings
) -> None:
    window = window_with(qtbot, settings)
    switch = window.grid_switch
    assert not switch.action.isEnabled(), "no drawing"
    first = window.session.new_document()
    viewport = window.viewports[first.id]
    assert viewport.view.grid_colors == grid_colors(viewport.view.background)
    assert switch.action.isEnabled() and switch.action.isChecked(), "on, as AutoCAD's"
    viewport._render()
    assert switch.action.shortcut() == QKeySequence(Qt.Key.Key_F7)
    assert switch.action in window.actions(), "F7 anywhere in the window"
    switch.action.trigger()
    assert not first.grid_snap.grid
    assert not switch.action.isChecked()
    assert viewport._dirty, "drawn again"
    # Another drawing keeps its own; the switch shows the active one's.
    second = window.session.new_document()
    assert second.grid_snap.grid and switch.action.isChecked()
    switch.action.trigger()
    assert not second.grid_snap.grid
    window.runner.execute("GRID")
    window.runner.execute("ON")
    assert switch.action.isChecked(), "the command, shown"
    assert not first.grid_snap.grid, "the other drawing's untouched"
    # A new background: the grid's colors follow it.
    viewport.set_background((250, 250, 250))
    assert viewport.view.grid_colors == grid_colors((250, 250, 250))
