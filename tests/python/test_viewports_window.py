"""Tiled viewports in the window (ADR 0052, delivery 2): a drawing's tab
shows its viewports where the drawing keeps them, the current one with
the controls and a lit frame; a click elsewhere only makes another
current; the status bar's grid follows the current one."""

from dataclasses import replace

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QFont, QMouseEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import CadDocument
from arqstudiocad.events import GridSnapChanged
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.model_space import ModelSpace
from arqstudiocad.ui.overlay import Stroke
from arqstudiocad.ui.view_cube import BRACKETS_AT, MENUS, State, controls
from arqstudiocad.ui.viewport import FRAME_IDLE, Viewport
from arqstudiocad.ui.viewport_menus import LayoutsPanel, layout_icon, layout_of, layout_titles


def make_window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    return window


def opened(qtbot: QtBot) -> tuple[MainWindow, CadDocument, ModelSpace]:
    window = make_window(qtbot)
    document = window.session.new_document()
    document.add_line((0, 0), (100, 0))
    space = window.model_spaces[document.id]
    return window, document, space


def click(viewport: Viewport, at: tuple[float, float]) -> None:
    point = QPointF(*at)
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        event = QMouseEvent(
            kind,
            point,
            viewport.mapToGlobal(point),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton
            if kind == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(viewport, event)


def test_the_layouts_bracket_opens_the_twelve_and_one_lays_them_out(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    current = space.current
    assert space.pane_list() == [current] and window.viewports[document.id] is current
    hits = [h for h in current._navigation().hits if h.target == ("menu", "vports")]
    assert len(hits) == 1, "the current viewport's fourth bracket"
    window._open_viewport_menu(current, "vports", current.mapToGlobal(current.rect().center()))
    panel = window.viewport_menu
    assert isinstance(panel, LayoutsPanel)
    assert list(panel.buttons) == list(layout_titles())
    assert panel.buttons["single"].isChecked(), "the layout shown"
    panel.buttons["four-left"].click()
    panes = space.pane_list()
    assert len(panes) == 4
    assert panes[0] is current, "the largest keeps the view, current"
    assert window.viewports[document.id] is current
    width, height = space.area.width(), space.area.height()
    left = panes[0].geometry()
    assert left.x() == 0 and left.y() == 0 and left.height() == height
    assert abs(left.width() - round(width * 2 / 3)) <= 1
    assert sum(p.width() * p.height() for p in panes) == width * height, "tiled, no gap"
    assert layout_of([(*lo, *hi) for _, lo, hi in document.viewports]) == "four-left"
    # Y up in the drawing, down on the screen: the wide one above is at the top.
    window.session.apply_viewport_layout(document, "three-above")
    wide = space.current.geometry()
    assert wide.y() == 0 and wide.width() == width
    assert all(p.geometry().y() > 0 for p in space.pane_list()[1:])


def test_only_the_current_one_has_the_controls_and_the_lit_frame(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "two-vertical")
    current, other = space.pane_list()
    assert current.current and not other.current
    assert other.control_at(QPointF(*BRACKETS_AT) + QPointF(4, 4)) is None
    state = other._navigation()
    assert state.hits == [], "nothing to click"
    assert other._controls is not None and other._controls[0].dim
    assert not other._controls[0].cube and not other._controls[0].bar
    frames = [i for i in other.overlay().items if isinstance(i, Stroke) and i.closed]
    assert frames[-1].color == FRAME_IDLE and frames[-1].width == 1.0
    lit = [i for i in current.overlay().items if isinstance(i, Stroke) and i.closed][-1]
    assert lit.width == 2.0 and lit.color != FRAME_IDLE
    # Alone again: no frame.
    window.session.apply_viewport_layout(document, "single")
    (alone,) = space.pane_list()
    assert alone is current and not alone._framed
    assert alone._frame() not in alone.overlay().items


def test_a_click_only_makes_another_current_and_the_prompt_follows(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "two-vertical")
    first, second = space.pane_list()
    window.runner.execute("LINE")
    assert first._asking and not second._asking
    count = document.entity_count
    click(second, (40, 40))
    assert space.current is second and window.viewports[document.id] is second
    assert document.current_viewport == second.viewport_id
    assert second._asking and not first._asking, "the prompt moved"
    assert document.entity_count == count and window.runner.active == "LINE", "no point"
    window.command_window.escape()


def test_the_status_bar_shows_the_current_one_s_grid(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "two-vertical")
    first, second = space.pane_list()
    assert second.viewport_id is not None
    document.set_grid_snap_of(
        second.viewport_id, document.grid_snap_of(second.viewport_id).replace(grid=False)
    )
    window.session.bus.publish(GridSnapChanged(document.id, document.grid_snap))
    assert first._grid_snap.grid and not second._grid_snap.grid, "each draws its own"
    switch = window.grid_switch
    assert switch.action.isChecked(), "the first one's"
    click(second, (40, 40))
    assert not switch.action.isChecked(), "the second one's"
    switch.action.trigger()
    assert document.grid_snap_of(second.viewport_id).grid
    assert first.viewport_id is not None
    assert document.grid_snap_of(first.viewport_id).grid, "the other untouched"


def test_an_edit_shows_in_every_viewport(qtbot: QtBot) -> None:
    window, document, space = opened(qtbot)
    window.session.apply_viewport_layout(document, "three-above")
    before = [pane.view.shape_count for pane in space.pane_list()]
    window.session.report(document, document.add_line((1, 1), (2, 2))[1])
    after = [pane.view.shape_count for pane in space.pane_list()]
    assert all(a > b for a, b in zip(after, before, strict=True))


def test_closing_a_tiled_drawing(qtbot: QtBot) -> None:
    window, document, _ = opened(qtbot)
    window.session.apply_viewport_layout(document, "four-equal")
    window.session.close(document)
    assert document.id not in window.model_spaces and document.id not in window.viewports
    assert window.tabs.count() == 0


def test_the_layouts_bracket_and_pictures(qtbot: QtBot) -> None:
    from arqstudiocad.ui.theme import Theme

    theme: Theme = "dark"
    base = State(
        width=800,
        axes=((1, 0), (0, 1), (0, 0)),
        view="top",
        theme=theme,
        ratio=1.0,
        background=(33, 40, 48),
        cube=False,
        bar=False,
        brackets=("[-]", "[Top · Parallel]", "[2D Wireframe]", ""),
    )
    drawn = controls(base, QFont())
    menus = [h.target[1] for h in reversed(drawn.hits)]
    assert menus == list(MENUS), "the layouts' bracket last"
    dim = controls(replace(base, dim=True, brackets=base.brackets[:3]), QFont())
    assert dim.hits == [] and dim.items, "dimmed words, nothing to click"
    icon = layout_icon("three-right", Qt.GlobalColor.white)  # type: ignore[arg-type]
    assert not icon.isNull()
    assert layout_of([(0.0, 0.0, 1.0, 1.0)]) == "single"
    assert layout_of([(0.0, 0.0, 0.3, 1.0), (0.3, 0.0, 1.0, 1.0)]) is None
