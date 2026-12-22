"""The selection cursor, as AutoCAD's (maintainer, 2026-12-10): while a
command asks to select objects, or to pick one, the cursor is the pick box
alone, whatever the crosshair's type; the crosshair comes back when the
selection ends. The pick box's size is Options > Selection's PICKBOX, which
also sets how far from the cursor a click picks."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QLineF, QPointF, QRectF, QSettings, Qt
from pytestqt.qtbot import QtBot
from test_point_input import mouse, plan
from ui_fakes import QuietUi

from arqstudiocad.dynamic_input import DynamicInput
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.crosshair import Crosshair, crosshair_lines
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import Options, OptionsDialog, save_options, saved_options
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.viewport import PICK_PIXELS, Viewport

AREA = QRectF(0, 0, 1000, 600)
CENTER = QPointF(500, 300)


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    w = MainWindow(ui=ui)
    ui.view_for = w.viewport_for
    qtbot.addWidget(w)
    # The crosshair alone, without the prompt beside it.
    w.session.drafting.set_dynamic_input(DynamicInput(prompt=0))
    w.resize(900, 600)
    w.show()
    qtbot.waitExposed(w)
    return w


def options(window: MainWindow, **changes: Any) -> None:
    window.apply_options(replace(window.options_values(), **changes))


def box(pick: float) -> list[QLineF]:
    x, y = CENTER.x(), CENTER.y()
    return [
        QLineF(x - pick, y - pick, x + pick, y - pick),
        QLineF(x + pick, y - pick, x + pick, y + pick),
        QLineF(x + pick, y + pick, x - pick, y + pick),
        QLineF(x - pick, y + pick, x - pick, y - pick),
    ]


@pytest.mark.parametrize("kind", ["crosshair", "small", "arrow"])
def test_selecting_draws_the_pick_box_alone(kind: Any) -> None:
    style = Crosshair(size=40, type=kind)
    assert crosshair_lines(style, CENTER, AREA, 6, selecting=True) == box(6)
    if kind != "arrow":
        assert len(crosshair_lines(style, CENTER, AREA, 6)) == 8, "the arms besides"


def crosshair_lengths(viewport: Viewport) -> list[float]:
    """The lengths of the crosshair's strokes in the overlay, one pixel wide
    and crisp."""
    return [
        QLineF(*item.points[0], *item.points[1]).length()
        for item in viewport.overlay().items
        if isinstance(item, Stroke) and item.crisp
    ]


def test_select_objects_shows_the_pick_box_until_the_selection_ends(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    # Arms well past the pick box, however small the offscreen pane is.
    viewport.set_crosshair(Crosshair(size=40))
    mouse(viewport, QEvent.Type.MouseMove, (50.0, 80.0))
    assert not viewport.selecting
    assert max(crosshair_lengths(viewport)) > 2 * PICK_PIXELS, "the crosshair at rest"
    window.runner.execute("MOVE")
    assert viewport.selecting
    assert crosshair_lengths(viewport) == [2 * PICK_PIXELS] * 4, "the pick box alone"
    assert viewport.cursor().shape() == Qt.CursorShape.BlankCursor
    window.runner.execute("ALL")
    assert viewport.selecting, "still selecting"
    window.runner.execute("")  # Enter ends the selection: the base point
    assert not viewport.selecting
    assert max(crosshair_lengths(viewport)) > 2 * PICK_PIXELS, "the crosshair back"
    window.runner.cancel()
    assert not viewport.selecting


def test_cancelled_while_selecting_the_crosshair_comes_back(
    window: MainWindow, tmp_path: Path
) -> None:
    viewport = plan(window, tmp_path)
    window.runner.execute("ERASE")
    assert viewport.selecting
    window.runner.cancel()
    assert not viewport.selecting


def test_picking_one_object_shows_the_pick_box(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    window.runner.execute("OFFSET")
    window.runner.execute("5")  # the distance: then "Select object to offset"
    assert viewport.selecting
    window.runner.cancel()
    assert not viewport.selecting


def test_the_arrow_gives_way_to_the_pick_box(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)
    options(window, crosshair_type="arrow")
    assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor
    mouse(viewport, QEvent.Type.MouseMove, (50.0, 80.0))
    assert crosshair_lengths(viewport) == [], "nothing drawn at rest"
    window.runner.execute("ERASE")
    assert viewport.cursor().shape() == Qt.CursorShape.BlankCursor
    assert crosshair_lengths(viewport) == [2 * PICK_PIXELS] * 4
    window.runner.cancel()
    assert viewport.cursor().shape() == Qt.CursorShape.ArrowCursor


def test_the_pickbox_size_draws_and_picks(window: MainWindow, tmp_path: Path) -> None:
    viewport = plan(window, tmp_path)  # a line (0,0)-(100,0)
    options(window, pickbox=12)
    assert viewport.pickbox == 12
    window.runner.execute("ERASE")
    mouse(viewport, QEvent.Type.MouseMove, (50.0, 80.0))
    assert crosshair_lengths(viewport) == [24.0] * 4
    window.runner.cancel()
    # 8 pixels off the line: outside the default box, inside a 12-pixel one.
    x, y = viewport.view.to_screen(50.0, 0.0)
    ratio = viewport.devicePixelRatioF()
    off = QPointF(x / ratio, y / ratio - 8)
    assert viewport.pick_at(off) is not None
    options(window, pickbox=PICK_PIXELS)
    assert viewport.pick_at(off) is None


def test_the_pickbox_is_kept(tmp_path: Path) -> None:
    assert Options().pickbox == PICK_PIXELS
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    save_options(settings, replace(Options(), pickbox=15), ("pickbox",))
    settings.sync()
    again = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    assert saved_options(again).pickbox == 15
    again.setValue("options/pickbox", 99)
    assert saved_options(again).pickbox == PICK_PIXELS, "out of range"


def test_the_selection_page_edits_it(qtbot: QtBot) -> None:
    applied: list[Options] = []
    d = OptionsDialog(Options(), applied.append)
    qtbot.addWidget(d)
    d.sidebar.setCurrentRow(4)
    assert d.section() == "selection"
    d.pickbox_spin.setValue(9)
    assert d.pending.pickbox == 9
    d.apply()
    assert applied[-1].pickbox == 9
    d.reset_section()
    assert d.pending.pickbox == PICK_PIXELS and d.pickbox_spin.value() == PICK_PIXELS


def test_the_selection_page_in_spanish(qtbot: QtBot) -> None:
    try:
        set_language("es")
        d = OptionsDialog(Options(), lambda _values: None)
        qtbot.addWidget(d)
        assert d.sidebar.item(4).text() == "Selección"
        assert d.pickbox_label.text() == "Tamaño del cuadro de selección (PICKBOX)"
    finally:
        set_language("en")
