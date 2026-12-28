"""Working on a layout (ADR 0072, delivery 3): drawing on its paper, entering
a viewport to work on the model through it, and PAPER and MODEL."""

import math
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from test_layouts_window import make_window, opened, said

from arqstudiocad.core import CadApplication, CadDocument, InvalidOperationError
from arqstudiocad.events import DocumentChanged
from arqstudiocad.i18n import current_language, set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.viewport import ENTERED_WIDTH, Viewport

#: On the paper, outside the viewport: it is 300 by 200 about (160, 110).
PAPER = (380.0, 250.0)
#: In the viewport.
INSIDE = (160.0, 110.0)
UNLOCKED: dict[str, Any] = {"flags": 0x8000, "twist": 0.0}


def on_sheet(
    qtbot: QtBot, folder: Path, **codes: Any
) -> tuple[MainWindow, CadDocument, Viewport, int]:
    """The sheet in front, its view, and its viewport."""
    window, document, space, _ = opened(qtbot, folder, front=True, **codes)
    viewport = document.layout_viewports(document.layouts[0].id)[0].id
    return window, document, space.current, viewport


def pixel(view: Viewport, at: tuple[float, float]) -> QPointF:
    """Where the point ``at`` of the current space shows, in the widget."""
    x, y = view.view.plane_to_screen(*at)
    ratio = view.devicePixelRatioF()
    return QPointF(x / ratio, y / ratio)


def double_click(view: Viewport, at: QPointF) -> None:
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    where = QPointF(view.mapToGlobal(at.toPoint()))
    for kind, held in (
        (QEvent.Type.MouseButtonPress, left),
        (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
        (QEvent.Type.MouseButtonDblClick, left),
        (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
    ):
        QApplication.sendEvent(view, QMouseEvent(kind, at, where, left, held, none))


def wheel(view: Viewport, at: QPointF, notches: int = 1) -> None:
    where = QPointF(view.mapToGlobal(at.toPoint()))
    QApplication.sendEvent(
        view,
        QWheelEvent(
            at,
            where,
            QPoint(),
            QPoint(0, 120 * notches),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        ),
    )


def shown(document: CadDocument) -> tuple[tuple[float, float], float]:
    viewport = document.layout_viewports(document.layouts[0].id)[0]
    return viewport.view_center, viewport.view_height


def drawn(document: CadDocument, layout: int | None) -> int:
    """How many objects a space has."""
    was = document.front_layout
    document.bring_to_front(layout)
    count = len(document.get_entities())
    document.bring_to_front(was)
    return count


@pytest.mark.parametrize("name", ["hoja.dwg", "hoja.dxf"])
def test_what_is_drawn_goes_to_the_paper_and_is_saved_there(
    qtbot: QtBot, tmp_path: Path, name: str
) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path)
    layout = document.layouts[0].id
    before = view.view.render()
    window.runner.execute("LINE")
    window.runner.execute("350,250")
    window.runner.execute("400,250")
    window.runner.execute("")
    assert drawn(document, layout) == 2 and drawn(document, None) == 1
    assert document.entity_count == 1, "the model's are counted"
    assert view.view.render() != before
    path = tmp_path / name
    window.session.save(document, path)
    again = CadApplication().open_document(path)
    assert drawn(again, again.layouts[0].id) == 2 and drawn(again, None) == 1
    window.runner.execute("U")
    assert drawn(document, layout) == 1


def test_the_paper_is_picked_erased_and_copied_alone(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path)
    line, _ = document.add_line((350.0, 250.0), (400.0, 250.0))
    view.view.rebuild()
    assert view.pick_at(pixel(view, (380.0, 230.0))) is None
    assert view.pick_at(pixel(view, (380.0, 250.0))) == line
    # The model's line shows there, from (-4, -3) of the viewport's middle.
    assert view.pick_at(pixel(view, (80.0, 50.0))) is None, "the model's, behind glass"
    window.session.select(document, (line,))
    window.runner.execute("COPY")
    for answer in ("0,0", "0,-20", ""):
        window.runner.execute(answer)
    assert drawn(document, document.layouts[0].id) == 3
    window.session.select(document, (line,))
    window.runner.execute("ERASE")
    assert drawn(document, document.layouts[0].id) == 2 and document.entity_count == 1


def test_a_double_click_enters_and_leaves(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)
    inside, outside = pixel(view, (120.0, 60.0)), pixel(view, PAPER)
    window.session.select(document, (viewport,))
    double_click(view, outside)
    assert document.entered_viewport is None
    double_click(view, inside)
    assert document.entered_viewport == viewport == view.view.entered
    assert document.current_layout is None and not document.can_undo
    assert window.session.selection(document) == ()
    x, y = view.view.to_world(*view._physical(inside))
    assert math.dist((x, y), INSIDE) > 100, "pixels are the model's now"
    edited: list[int] = []
    view.entity_double_clicked.connect(edited.append)
    line = document.get_entities()[0]
    double_click(view, pixel(view, (5.0, 0.0)))
    assert edited == [line.id] and window.session.selection(document) == (line.id,)
    double_click(view, inside)
    assert document.entered_viewport == viewport, "inside, nothing changes"
    double_click(view, outside)
    assert document.entered_viewport is None is view.view.entered
    assert document.current_layout == document.layouts[0].id


def test_a_double_click_on_the_papers_text_edits_it(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path)
    circle, _ = document.add_circle((120.0, 60.0), 10.0)
    view.view.rebuild()
    edited: list[int] = []
    view.entity_double_clicked.connect(edited.append)
    double_click(view, pixel(view, (130.0, 60.0)))
    assert document.entered_viewport is None and edited == [circle]
    assert window.session.selection(document) == (circle,)


def test_a_double_click_of_a_command_is_its_own(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path)
    for command in ("LINE", "ERASE"):
        window.runner.execute(command)
        double_click(view, pixel(view, (120.0, 60.0)))
        assert document.entered_viewport is None, command
        window.runner.cancel()


def test_the_border_of_the_one_entered_is_thick(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)

    def thick() -> list[Any]:
        return [i for i in view.overlay().items if getattr(i, "width", 0) == ENTERED_WIDTH]

    corner = pixel(view, (10.0, 210.0))
    assert not thick()
    window.session.enter_viewport(document, viewport)
    (border,) = thick()
    assert len(border.points) == 5
    assert math.dist(border.points[0], (corner.x(), corner.y())) < 1e-6
    window.session.enter_viewport(document, None)
    assert not thick()


def test_through_a_viewport_the_model_is_drawn(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)
    window.session.enter_viewport(document, viewport)
    window.runner.execute("CIRCLE")
    window.runner.execute("4,3")
    window.runner.execute("1")
    assert document.entity_count == 2
    window.session.enter_viewport(document, None)
    assert drawn(document, document.layouts[0].id) == 1
    # Turned 30 degrees and at 1:50, it is picked where it is seen.
    window.session.enter_viewport(document, viewport)
    circle = document.get_entities()[-1].id
    assert view.pick_at(pixel(view, (5.0, 3.0))) == circle


def test_what_the_viewport_does_not_show_is_not_picked(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    # The viewport shows from (-3.5, -2) to (11.5, 8).
    window.session.enter_viewport(document, viewport)
    far, _ = document.add_circle((13.0, 3.0), 0.5)
    view.view.rebuild()
    at = pixel(view, (13.5, 3.0))
    assert view.rect().contains(at.toPoint()), "on the paper beside it"
    assert view.pick_at(at) is None
    a, b = pixel(view, (12.0, 5.0)), pixel(view, (14.0, 1.0))
    ratio = view.devicePixelRatioF()
    box = (a.x() * ratio, a.y() * ratio, b.x() * ratio, b.y() * ratio)
    assert view.view.select_window(*box, True) == []
    assert view.select_in(a, b) == view.select_in(b, a) == ()
    lassoed: list[object] = []
    view.select_requested.connect(lassoed.append)
    view._lasso_kind = "window"
    corners = [(8.0, -1.0), (8.0, 7.0), (15.0, 7.0), (15.0, -1.0)]
    view._finish_lasso([pixel(view, corner) for corner in corners], False)
    assert not lassoed
    window.runner.execute("LINE")
    view._aim(pixel(view, (13.0, 3.05)))
    assert view._snap is None, "nor snapped to"
    window.runner.cancel()
    window.session.select(document, (far,))
    assert view._grips and view._shown_grips() == ()
    assert view.view.outlines([far]) == []
    window.session.clear_selection(document)
    near = document.get_entities()[0].id
    window.session.select(document, (near,))
    assert view._shown_grips() == view._grips != ()


def test_the_wheel_zooms_the_viewport_in_one_step(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    changed: list[DocumentChanged] = []
    window.session.bus.subscribe(DocumentChanged, changed.append)
    before, sheet = shown(document), view.view.sheet_windows()
    at = pixel(view, (6.0, 4.0))
    under = view.view.to_world(*view._physical(at))
    picture = view.view.render()
    for _ in range(3):
        wheel(view, at)
    assert view.view.render() != picture
    assert shown(document)[1] < before[1]
    assert view.view.sheet_windows() == sheet, "the sheet stays"
    assert math.dist(view.view.to_world(*view._physical(at)), under) < 1e-9
    assert [tuple(event.changes.modified) for event in changed] == [(viewport,)] * 3
    assert document.is_modified and document.undo_name == "ZOOM"
    window.runner.execute("U")
    assert shown(document) == before and not document.can_undo
    assert view.view.render() == picture, "and the sheet shows it"


def test_a_pan_is_told_when_the_button_is_let_go(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    changed: list[DocumentChanged] = []
    window.session.bus.subscribe(DocumentChanged, changed.append)
    before, at = shown(document), pixel(view, (4.0, 3.0))
    middle = Qt.MouseButton.MiddleButton

    def mouse(kind: QEvent.Type, dx: float, button: Any, held: Any) -> None:
        where = at + QPointF(dx, 0.0)
        none = Qt.KeyboardModifier.NoModifier
        QApplication.sendEvent(view, QMouseEvent(kind, where, QPointF(where), button, held, none))

    mouse(QEvent.Type.MouseButtonPress, 0.0, middle, middle)
    for step in (10.0, 20.0, 30.0):
        mouse(QEvent.Type.MouseMove, step, Qt.MouseButton.NoButton, middle)
    assert not changed and shown(document)[0][0] < before[0][0]
    mouse(QEvent.Type.MouseButtonRelease, 30.0, middle, Qt.MouseButton.NoButton)
    assert len(changed) == 1 and shown(document)[1] == before[1]
    window.runner.execute("U")
    assert shown(document) == before


def test_a_locked_viewport_moves_the_sheet(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)
    window.session.enter_viewport(document, viewport)
    before, sheet = shown(document), view.view.sheet_windows()
    wheel(view, pixel(view, (4.0, 3.0)))
    assert shown(document) == before and not document.can_undo
    assert view.view.sheet_windows() != sheet


def test_zoom_extents_shows_all_the_model_in_the_viewport(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    document.add_line((100.0, 100.0), (400.0, 150.0))
    view.view.rebuild()
    window.runner.execute("ZOOM")
    window.runner.execute("E")
    assert view.view.shows_at(*view.view.to_screen(0.0, 0.0))
    assert view.view.shows_at(*view.view.to_screen(400.0, 150.0))
    window.session.enter_viewport(document, None)
    window.runner.execute("ZOOM")
    window.runner.execute("E")
    assert document.undo_name == "ZOOM", "the sheet's is no edit"
    window.runner.execute("U")
    assert document.undo_name == "LINE"


def test_zooming_while_a_command_runs_keeps_both(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    before = shown(document)
    window.runner.execute("LINE")
    window.runner.execute("1,1")
    window.runner.execute("2,1")
    wheel(view, pixel(view, (4.0, 3.0)))
    window.runner.execute("2,2")
    window.runner.execute("")
    assert document.entity_count == 3 and shown(document) != before
    window.runner.execute("U")
    assert document.entity_count == 1 and shown(document) != before
    window.runner.execute("U")
    assert shown(document) == before


def test_mspace_pspace_and_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path)
    lines = said(window)
    viewport = document.layout_viewports(document.layouts[0].id)[0].id
    for command in ("MSPACE", "PSPACE"):
        window.runner.execute(command)
        assert "layout" in lines[-1], command
    tabs.bar.setCurrentIndex(1)
    window.runner.execute("PS")
    assert "paper already" in lines[-1]
    window.runner.execute("MS")
    assert document.entered_viewport == viewport == space.current.view.entered
    window.runner.execute("MSPACE")
    assert "already" in lines[-1] and document.entered_viewport == viewport
    window.runner.execute("PSPACE")
    assert document.entered_viewport is None
    window.runner.execute("MSPACE")
    window.runner.execute("MODEL")
    assert space.front is None and document.entered_viewport is None
    tabs.bar.setCurrentIndex(1)
    assert document.entered_viewport is None, "a sheet comes back on its paper"


def test_mspace_needs_a_viewport_that_shows_the_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, flags=0x8001)
    lines = said(window)
    window.runner.execute("MSPACE")
    assert "no viewport" in lines[-1] and document.entered_viewport is None
    double_click(view, pixel(view, (120.0, 60.0)))
    assert document.entered_viewport is None, "in perspective"
    with pytest.raises(InvalidOperationError):
        document.enter_viewport(viewport)


def test_the_status_bar_says_paper_or_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path)
    switch = window.space_switch
    assert switch.button.text() == "MODEL" and switch.button.isEnabled()
    switch.button.click()
    assert space.front == document.layouts[0].id and switch.button.text() == "PAPER"
    switch.button.click()
    assert document.entered_viewport is not None and switch.button.text() == "MODEL"
    switch.button.click()
    assert document.entered_viewport is None and switch.button.text() == "PAPER"
    was = current_language()
    try:
        assert set_language("es")
        window.space_switch.retranslate()
        assert switch.button.text() == "PAPEL"
    finally:
        set_language(was)
    tabs.bar.setCurrentIndex(0)
    window.session.close(document)
    assert not switch.button.isEnabled() or window.session.active is not None


def test_the_viewport_entered_goes_when_erased(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)
    window.session.enter_viewport(document, viewport)
    window.session.edit(document, lambda d: d.delete_entities([viewport]))
    assert document.entered_viewport is None is view.view.entered
    assert window.space_switch.button.text() == "PAPER"


def test_the_axes_show_where_the_viewport_shows_the_origin(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, across=9.0, twist=0.0)

    def axes() -> bool:
        return "X" in [label.text for label in view.overlay().labels]

    assert axes(), "the paper's own"
    window.session.enter_viewport(document, viewport)
    origin = pixel(view, (0.0, 0.0))
    assert view.rect().contains(origin.toPoint()), "it would show on the paper"
    assert not axes(), "the model's origin is out of its sight"


def test_a_new_drawings_sheet_has_nothing_to_enter(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.session.show_layout(document, document.layouts[0].id)
    lines = said(window)
    window.space_switch.button.click()
    assert "no viewport" in lines[-1]


class Spied:
    """The core's view, its updates counted."""

    def __init__(self, view: Any) -> None:
        self._view, self.updates = view, 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._view, name)

    def update(self, changes: Any, *rest: Any) -> bool:
        self.updates += 1
        return bool(self._view.update(changes, *rest))


def test_what_the_view_already_shows_is_not_read_again(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    spied = Spied(view.view)
    view.view = spied  # type: ignore[assignment]
    wheel(view, pixel(view, (4.0, 3.0)))
    assert spied.updates == 0
    window.session.edit(document, lambda d: d.add_circle((4.0, 3.0), 1.0)[1])
    assert spied.updates == 1


def test_zooming_by_dragging_is_told_when_it_ends(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    changed: list[DocumentChanged] = []
    window.session.bus.subscribe(DocumentChanged, changed.append)
    center, height = shown(document)
    window.runner.execute("RTZOOM")
    at = pixel(view, (4.0, 3.0))
    left, none = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    for kind, rise, held in (
        (QEvent.Type.MouseButtonPress, 0.0, left),
        (QEvent.Type.MouseMove, 20.0, left),
        (QEvent.Type.MouseMove, 40.0, left),
        (QEvent.Type.MouseButtonRelease, 40.0, Qt.MouseButton.NoButton),
    ):
        assert not changed
        where = at - QPointF(0.0, rise)
        QApplication.sendEvent(view, QMouseEvent(kind, where, where, left, held, none))
    assert len(changed) == 1
    after = shown(document)
    assert after[1] < height and math.dist(after[0], center) < 1e-9, "about its middle"
    window.runner.cancel()


def test_entering_forgets_what_was_under_the_cursor(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path)
    view._hover = viewport
    window.session.enter_viewport(document, viewport)
    assert view._hover is None


def test_a_tables_cells_out_of_sight_are_not_found(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.enter_viewport(document, viewport)
    document.add_table((10.0, 5.0), 2, 3.0, 2)
    view.view.rebuild()
    assert view.cells._at(pixel(view, (10.5, 4.9))) is not None
    out = pixel(view, (12.0, 4.9))
    assert document.table_cell_at((12.0, 4.9)) is not None
    assert view.cells._at(out) is None


def test_the_last_viewport_and_layout_are_remembered(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path, front=True, two=True)
    layout = document.layouts[0].id
    first, second = (v.id for v in document.layout_viewports(layout))
    window.runner.execute("MSPACE")
    assert document.entered_viewport == first
    for remembered in (second, first):
        window.session.enter_viewport(document, remembered)
        window.runner.execute("PSPACE")
        window.runner.execute("MSPACE")
        assert document.entered_viewport == remembered
    window.runner.execute("PSPACE")
    window.session.select(document, (second,))
    window.runner.execute("MSPACE")
    assert document.entered_viewport == second, "the one selected before the last"
    tabs.bar.setCurrentIndex(0)
    assert space.front is None and space.last_layout == layout
    assert window.session._last_entered
    window.session.close(document)
    assert not window.session._last_entered


def test_a_double_click_goes_from_viewport_to_viewport(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, _ = opened(qtbot, tmp_path, front=True, two=True)
    view = space.current
    view.zoom_extents()
    first, second = (v.id for v in document.layout_viewports(document.layouts[0].id))
    beside = pixel(view, (400.0, 40.0))
    window.session.enter_viewport(document, first)
    double_click(view, beside)
    assert document.entered_viewport == second


def test_blocks_elsewhere_are_said(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, tabs = opened(qtbot, tmp_path)
    lines = said(window)
    document.create_block("SELLO", (0.0, 0.0), [document.get_entities()[0].id])
    tabs.bar.setCurrentIndex(1)
    document.insert_block("SELLO", (5.0, 5.0))
    window.runner.execute("SELECTBLOCK")
    window.runner.execute("SELLO")
    assert lines[-1] == "Not selected: 1 in the model or in other layouts."
    tabs.bar.setCurrentIndex(0)
    window.runner.execute("SELECTBLOCK")
    window.runner.execute("SELLO")
    assert lines[-1] == "Not selected: 1 in layouts."
