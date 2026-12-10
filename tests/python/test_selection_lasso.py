"""Selecting as AutoCAD (maintainer, 2026-12-10): a click in empty space
starts a rectangle the next click ends; pressing and dragging draws a lasso,
a window one to the right and a crossing one to the left, Space cycling
window, crossing and fence; Options > Selection turns the lasso off. Every
"Select objects" takes W, C, WP, CP, F, ALL, L, P typed, Remove and Add, and
Undo for its last operation."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_modify_commands import Harness
from test_selection import click, drag, mouse
from test_selection import plan as drawing
from ui_fakes import QuietUi

from arqstudiocad.core import CadBounds2, CadDocument
from arqstudiocad.events import EventBus
from arqstudiocad.session import Session
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.options_dialog import Options, OptionsDialog, save_options, saved_options
from arqstudiocad.ui.overlay import Stroke, rgba
from arqstudiocad.ui.viewport import CROSSING, SELECTED, Viewport

Point = tuple[float, float]
SHIFT = Qt.KeyboardModifier.ShiftModifier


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


def plan(window: MainWindow, tmp_path: Path) -> tuple[CadDocument, Viewport, list[int]]:
    """test_selection's plan, without the view cube, the navigation bar and
    the viewport controls: they take the clicks that land on them, and
    where they fall over the drawing depends on the window's size, which
    differs between platforms."""
    document, viewport, ids = drawing(window, tmp_path)
    viewport.show_navigation(False, False, False)
    return document, viewport, ids


def options(window: MainWindow, **changes: Any) -> None:
    window.apply_options(replace(window.options_values(), **changes))


def key(viewport: Viewport, which: Qt.Key, text: str = "") -> None:
    event = QKeyEvent(QEvent.Type.KeyPress, which, Qt.KeyboardModifier.NoModifier, text)
    QApplication.sendEvent(viewport, event)


def lasso(
    viewport: Viewport,
    points: list[Point],
    *,
    spaces: int = 0,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> None:
    """Pressed at the first point, dragged through the rest, released at
    the last; ``spaces`` times Space after the first move."""
    mouse(viewport, QEvent.Type.MouseButtonPress, points[0], modifiers=modifiers)
    for index, at in enumerate(points[1:]):
        mouse(viewport, QEvent.Type.MouseMove, at, modifiers=modifiers)
        if index == 0:
            for _ in range(spaces):
                key(viewport, Qt.Key.Key_Space, " ")
    mouse(
        viewport,
        QEvent.Type.MouseButtonRelease,
        points[-1],
        held=Qt.MouseButton.NoButton,
        modifiers=modifiers,
    )


def outline(viewport: Viewport) -> Stroke:
    """The selection rectangle or lasso drawn: blue, or green."""
    colors = (rgba(SELECTED), rgba(CROSSING))
    return [i for i in viewport.overlay().items if isinstance(i, Stroke) and i.color in colors][-1]


def history(window: MainWindow) -> list[str]:
    return window.command_window.history.toPlainText().splitlines()


# The plan: a line (0,0)-(100,0), a line (0,50)-(100,50) and a circle at
# (50,25), radius 10.


def test_a_click_in_empty_space_starts_a_rectangle_the_next_click_ends(
    window: MainWindow, tmp_path: Path
) -> None:
    document, viewport, (bottom, _, circle) = plan(window, tmp_path)
    click(viewport, (35, 10))
    assert window.session.selection(document) == (), "a first corner, nothing yet"
    mouse(viewport, QEvent.Type.MouseMove, (70, 40), held=Qt.MouseButton.NoButton)
    stroke = outline(viewport)
    assert stroke.closed and not stroke.dashed, "a window, drawn solid, follows the cursor"
    assert stroke.color == rgba(SELECTED)
    click(viewport, (70, 40))
    assert window.session.selection(document) == (circle,), "left to right: a window"
    window.session.clear_selection(document)
    click(viewport, (70, 40))
    click(viewport, (35, -5))
    assert window.session.selection(document) == (bottom, circle), "right to left: a crossing"


def test_the_second_corner_on_an_object_still_ends_the_rectangle(
    window: MainWindow, tmp_path: Path
) -> None:
    document, viewport, (_, top, circle) = plan(window, tmp_path)
    click(viewport, (110, 60))
    click(viewport, (50, 50))  # on the top line: the corner, not a pick
    assert window.session.selection(document) == (top,), "a crossing touching the top line"
    assert circle not in window.session.selection(document)


def test_esc_forgets_the_first_corner(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (bottom, _, _) = plan(window, tmp_path)
    click(viewport, (110, 60))
    key(viewport, Qt.Key.Key_Escape)
    click(viewport, (30, 0))
    assert window.session.selection(document) == (bottom,), "a pick, no rectangle"


def test_dragging_to_the_right_draws_a_window_lasso(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (_, _, circle) = plan(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseButtonPress, (35, 10))
    for at in ((70, 10), (70, 40)):
        mouse(viewport, QEvent.Type.MouseMove, at)
    assert viewport.lasso_kind == "window"
    stroke = outline(viewport)
    assert stroke.closed and not stroke.dashed, "a window lasso is drawn solid"
    assert stroke.color == rgba(SELECTED), "blue"
    for at in ((35, 40), (35, 12)):
        mouse(viewport, QEvent.Type.MouseMove, at)
    mouse(viewport, QEvent.Type.MouseButtonRelease, (35, 12), held=Qt.MouseButton.NoButton)
    assert viewport.lasso_kind is None
    assert window.session.selection(document) == (circle,), "only what lies wholly inside"


def test_a_window_lasso_follows_its_path_not_its_bounds(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, _ = plan(window, tmp_path)
    # A triangle over half the circle's box: the rectangle would take it.
    lasso(viewport, [(35, 10), (70, 10), (70, 40)])
    assert window.session.selection(document) == ()


def test_dragging_to_the_left_draws_a_crossing_lasso(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (bottom, _, circle) = plan(window, tmp_path)
    path = [(70, 40), (35, 40), (35, -5), (70, -5), (70, 38)]
    mouse(viewport, QEvent.Type.MouseButtonPress, path[0])
    mouse(viewport, QEvent.Type.MouseMove, path[1])
    assert viewport.lasso_kind == "crossing"
    stroke = outline(viewport)
    assert stroke.closed and stroke.dashed, "a crossing lasso is drawn dashed"
    assert stroke.color == rgba(CROSSING), "green"
    for at in path[2:]:
        mouse(viewport, QEvent.Type.MouseMove, at)
    mouse(viewport, QEvent.Type.MouseButtonRelease, path[-1], held=Qt.MouseButton.NoButton)
    assert window.session.selection(document) == (bottom, circle)
    polygons = window.session.crossing_polygons(document)
    assert {i for i, _ in polygons} == {bottom, circle}, "kept for STRETCH"


def test_space_cycles_the_lasso_window_crossing_fence(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (bottom, top, _) = plan(window, tmp_path)
    mouse(viewport, QEvent.Type.MouseButtonPress, (30, -5))
    mouse(viewport, QEvent.Type.MouseMove, (31, 5))
    kinds = [viewport.lasso_kind]
    for _ in range(3):
        key(viewport, Qt.Key.Key_Space, " ")
        kinds.append(viewport.lasso_kind)
    assert kinds == ["window", "crossing", "fence", "window"]
    key(viewport, Qt.Key.Key_Space, " ")
    key(viewport, Qt.Key.Key_Space, " ")
    stroke = outline(viewport)
    assert stroke.dashed and not stroke.closed, "a fence is open"
    for at in ((30, 20), (31, 40), (30, 55)):
        mouse(viewport, QEvent.Type.MouseMove, at)
    mouse(viewport, QEvent.Type.MouseButtonRelease, (30, 55), held=Qt.MouseButton.NoButton)
    assert window.session.selection(document) == (bottom, top), "what the fence meets"


def test_a_lasso_crossing_itself_is_refused(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, _ = plan(window, tmp_path)
    lasso(viewport, [(20, 10), (60, 40), (60, 10), (20, 40), (20, 12)])
    assert window.session.selection(document) == ()
    assert history(window)[-1] == "The lasso crosses itself: draw it again."


def test_shift_removes_with_a_rectangle_and_a_lasso(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (bottom, top, circle) = plan(window, tmp_path)
    window.session.select(document, [bottom, top, circle])
    mouse(viewport, QEvent.Type.MouseButtonPress, (70, 40), modifiers=SHIFT)
    mouse(viewport, QEvent.Type.MouseButtonRelease, (70, 40), held=Qt.MouseButton.NoButton)
    click(viewport, (35, -5), shift=True)
    assert window.session.selection(document) == (top,), "a crossing removed two"
    # To the left: a crossing lasso, over part of the top line.
    lasso(viewport, [(80, 45), (20, 45), (20, 55), (80, 55), (80, 46)], modifiers=SHIFT)
    assert window.session.selection(document) == ()


def test_with_the_lasso_off_a_drag_draws_a_rectangle(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (_, _, circle) = plan(window, tmp_path)
    options(window, lasso=False)
    viewport.show_navigation(False, False, False)
    assert not viewport.lasso
    lasso(viewport, [(35, 10), (70, 10), (70, 40)])
    assert viewport.lasso_kind is None
    assert window.session.selection(document) == (circle,), "the rectangle's window"
    options(window, lasso=True)
    assert viewport.lasso


def test_a_short_drag_is_still_a_rectangle(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, (_, _, circle) = plan(window, tmp_path)
    drag(viewport, (35, 10), (70, 40))
    assert window.session.selection(document) == (circle,)


def test_the_lasso_option_is_kept_and_edited(qtbot: QtBot, tmp_path: Path) -> None:
    assert Options().lasso is True, "on, as AutoCAD's"
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    save_options(settings, replace(Options(), lasso=False), ("lasso",))
    settings.sync()
    again = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    assert saved_options(again).lasso is False
    applied: list[Options] = []
    d = OptionsDialog(Options(), applied.append)
    qtbot.addWidget(d)
    d.sidebar.setCurrentRow(4)
    assert d.section() == "selection"
    assert d.lasso.text() == "Allow press and drag for Lasso" and d.lasso.isChecked()
    d.lasso.setChecked(False)
    assert d.pending.lasso is False
    d.apply()
    assert applied[-1].lasso is False
    d.reset_section()
    assert d.pending.lasso is True


def test_a_command_s_remove_turns_clicks_and_lassos_into_removing(
    window: MainWindow, tmp_path: Path
) -> None:
    document, viewport, (bottom, top, circle) = plan(window, tmp_path)
    window.runner.execute("ERASE")
    click(viewport, (30, 0))
    click(viewport, (30, 50))
    window.runner.execute("R")
    assert viewport.removing
    click(viewport, (30, 0))
    assert window.session.selection(document) == (top,)
    window.runner.execute("A")
    assert not viewport.removing
    lasso(viewport, [(35, 10), (70, 10), (70, 40), (35, 40), (35, 12)])
    assert window.session.selection(document) == (top, circle)
    window.runner.execute("U")
    assert window.session.selection(document) == (top,), "Undo takes back the lasso"
    window.runner.execute("")
    assert [e.id for e in document.get_entities()] == [bottom, circle]
    assert not viewport.removing, "the prompt is over"


@pytest.mark.parametrize(
    ("option", "color", "dashed", "closed"),
    [("WP", SELECTED, False, True), ("CP", CROSSING, True, True), ("F", CROSSING, True, False)],
)
def test_typed_polygons_and_fences_are_drawn_as_they_select(
    window: MainWindow, tmp_path: Path, option: str, color: Any, dashed: bool, closed: bool
) -> None:
    _, viewport, _ = plan(window, tmp_path)
    window.runner.execute("ERASE")
    window.runner.execute(option)
    window.runner.execute("20,10")
    window.runner.execute("60,10")
    mouse(viewport, QEvent.Type.MouseMove, (60, 40), held=Qt.MouseButton.NoButton)
    stroke = outline(viewport)
    assert (stroke.color, stroke.dashed, stroke.closed) == (rgba(color), dashed, closed)
    window.runner.cancel()


# Typed options, in every "Select objects"


def test_window_and_crossing_typed_draw_their_rectangle() -> None:
    h = Harness()  # lines (0,0)-(10,0) and (0,5)-(10,5)
    h.run("ERASE", "W", "-1,-1")
    prompt = h.prompt()
    assert prompt.drag is not None and prompt.drag.kind == "window"
    h.run("11,1")
    assert h.selection() == (h.a,) and h.messages()[-1] == "1 found"
    h.run("C", "5,4")
    drag = h.prompt().drag
    assert drag is not None and drag.kind == "crossing"
    h.run("6,6")
    assert h.selection() == (h.a, h.b)
    assert {i for i, _ in h.session.crossing_selection(h.document)} == {h.b}


def test_a_window_polygon_takes_what_lies_wholly_inside() -> None:
    h = Harness()
    h.run("ERASE", "WP", "-1,-1", "11,-1")
    assert h.prompt().outline == "window", "drawn blue and solid"
    h.run("11,1", "-1,1", "")
    assert h.selection() == (h.a,)
    h.run("WP", "-1,-1", "11,-1", "")
    assert h.messages()[-1].startswith("Invalid window polygon:")


def test_a_crossing_polygon_and_a_fence() -> None:
    h = Harness()
    h.run("ERASE", "CP", "4,-1", "6,-1")
    assert h.prompt().outline == "crossing"
    h.run("6,1", "")
    assert h.selection() == (h.a,)
    assert h.session.crossing_polygons(h.document), "kept for STRETCH"
    h.session.clear_selection(h.document)
    h.run("F", "2,-1")
    assert h.prompt().text.startswith("Specify next fence point")
    assert h.prompt().outline == "fence"
    h.run("2,2", "U", "8,-1", "")
    assert h.selection() == () and h.messages()[-1] == "0 found", "the undone point is gone"
    h.run("F", "5,-1", "5,6", "")
    assert h.selection() == (h.a, h.b) and h.messages()[-1] == "2 found"


def test_remove_and_add_change_what_typed_options_do() -> None:
    h = Harness()
    h.run("ERASE", "ALL", "R")
    assert h.prompt().text.startswith("Remove objects [") and h.prompt().remove
    h.run("L")
    assert h.selection() == (h.a,), "Last removed"
    h.run("A")
    assert h.prompt().text.startswith("Select objects [") and not h.prompt().remove
    h.run("L")
    assert h.selection() == (h.a, h.b)


def test_undo_takes_back_each_operation_then_says_nothing_is_left() -> None:
    h = Harness()
    h.run("ERASE", "L")
    h.select(h.a)  # a click in the viewport
    h.run("U")
    assert h.selection() == (h.b,)
    h.run("U")
    assert h.selection() == ()
    h.run("U")
    assert h.messages()[-1] == "Nothing to undo."


def test_stretch_and_array_take_the_same_options() -> None:
    h = Harness()
    h.run("STRETCH")
    stretch = h.prompt().text
    h.runner.cancel()
    h.run("ARRAYRECT")
    assert h.prompt().text == stretch


# The session's history


def test_the_selection_history_restores_crossings_and_ends_with_the_prompt() -> None:
    s = Session(EventBus())
    doc = s.new_document()
    a, b = (doc.add_line((i, 0), (i, 1))[0] for i in range(2))
    area = CadBounds2((-1, -1), (0.5, 2))
    s.select(doc, [a])
    s.begin_selection_history(doc)
    s.select(doc, [b], crossing=area)
    s.select(doc, [a])  # nothing changes: no step
    s.deselect(doc, [b])
    assert s.crossing_selection(doc) == []
    assert s.undo_selection(doc) and s.selection(doc) == (a, b)
    assert [i for i, _ in s.crossing_selection(doc)] == [b], "its crossing back"
    assert s.undo_selection(doc) and s.selection(doc) == (a,)
    assert s.crossing_selection(doc) == []
    assert not s.undo_selection(doc), "what came before the prompt stays"
    s.select(doc, [b])
    s.end_selection_history(doc)
    assert not s.undo_selection(doc)
    s.begin_selection_history(doc)
    s.select(doc, [a, b])
    s.deselect(doc, [a])
    s.close(doc)
    assert not s.undo_selection(doc), "a closed drawing keeps no history"
