"""The viewports of a layout in the window (ADR 0072 D4, D5; delivery 4): the
Layout tab, the status bar, their menus, grips and Properties, one maximized,
and the question for the model's unit."""

from pathlib import Path
from typing import Any

import pytest
from layout_samples import sheet_file
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMenu, QToolButton
from pytestqt.qtbot import QtBot
from test_layouts_window import said
from test_layouts_work import INSIDE, PAPER, UNLOCKED, double_click, on_sheet, pixel, shown, wheel

from arqstudiocad.core import CadApplication, CadCircle, CadDocument, CadLayoutViewport
from arqstudiocad.ui.layout_paper import PAPER_COLOR
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Fill, Picture, Polygon, Stroke
from arqstudiocad.ui.property_grid import Property
from arqstudiocad.ui.ribbon import IconList, Ribbon
from arqstudiocad.ui.scale_unit_dialog import ScaleUnitDialog, ask_scale_unit, likely_unit
from arqstudiocad.ui.sheet_overlay import ACCENT, BORDER, SCALES_DROP
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.ui.viewport_properties import viewport_sections
from arqstudiocad.ui.viewport_tools import ScaleControl

#: On the viewport's lower edge.
EDGE = (100.0, 10.0)
#: Its upper right corner.
CORNER = (310.0, 210.0)


def first(document: CadDocument) -> CadLayoutViewport:
    return document.layout_viewports(document.layouts[0].id)[0]


def click(view: Viewport, at: QPointF, button: Qt.MouseButton = Qt.MouseButton.LeftButton) -> None:
    where, none = QPointF(view.mapToGlobal(at.toPoint())), Qt.KeyboardModifier.NoModifier
    for kind, held in (
        (QEvent.Type.MouseMove, Qt.MouseButton.NoButton),
        (QEvent.Type.MouseButtonPress, button),
        (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton),
    ):
        pressed = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else button
        QApplication.sendEvent(view, QMouseEvent(kind, at, where, pressed, held, none))


def hover(view: Viewport, at: QPointF) -> None:
    where, none = QPointF(view.mapToGlobal(at.toPoint())), Qt.MouseButton.NoButton
    QApplication.sendEvent(
        view,
        QMouseEvent(QEvent.Type.MouseMove, at, where, none, none, Qt.KeyboardModifier.NoModifier),
    )


def menu_at(window: MainWindow, view: Viewport, at: QPointF) -> QMenu | None:
    """What a right click there opens."""
    window.context_menu = None
    point = at.toPoint()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, view.mapToGlobal(point))
    QApplication.sendEvent(view, event)
    return window.context_menu


def texts(menu: QMenu) -> list[str]:
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def entry(menu: QMenu, name: str) -> Any:
    return next(a for a in menu.actions() if name in (a.objectName(), a.text()))


def labels(view: Viewport) -> list[str]:
    """What the overlay says, but for the axes' letters."""
    return [label.text for label in view.overlay().labels if label.text not in ("X", "Y", "Z")]


def flat(frame: Any) -> list[float]:
    """A view's frame, its numbers in a row."""
    direction, middle, height, width = frame
    return [*direction, *middle, height, width]


def ribbon(window: MainWindow) -> Ribbon:
    found = window.findChild(Ribbon)
    assert found is not None
    return found


def without_unit(document: CadDocument) -> None:
    document.set_units(document.units.replace(insertion_units=0))


# The Layout tab


def test_the_layout_tab_comes_with_a_sheet_and_goes_with_it(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    bar = ribbon(window)
    assert bar.tabText(bar.currentIndex()) == "Layout"
    window.session.show_layout(document, None)
    assert "Layout" not in [bar.tabText(i) for i in range(bar.count()) if bar.isTabVisible(i)]
    window.session.show_layout(document, document.layouts[0].id)
    assert bar.tabText(bar.currentIndex()) == "Layout"
    window.session.new_document()
    assert bar.tabText(bar.currentIndex()) != "Layout", "another drawing, on its model"


def test_the_tools_act_on_the_one_selected(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    tools, switch = window.viewport_tools, window.viewport_switch
    assert not any(action.isEnabled() for action in tools.actions.values())
    assert switch.isHidden()
    lines = said(window)
    window.session.select(document, (viewport,))
    assert all(action.isEnabled() for action in tools.actions.values())
    assert not switch.isHidden() and switch.scale.text() == "1:50"
    assert switch.lock.text() == "Unlocked"
    tools.actions["viewport:lock"].trigger()
    assert first(document).locked and tools.actions["viewport:lock"].text() == "Unlock View"
    assert switch.lock.text() == "Locked"
    switch.lock.click()
    assert not first(document).locked
    tools.actions["viewport:content"].trigger()
    assert not first(document).on and not tools.actions["viewport:content"].isChecked()
    tools.actions["viewport:content"].trigger()
    assert first(document).on
    assert lines == [
        "View locked: the wheel zooms the sheet.",
        "View unlocked: the wheel changes the scale.",
        "Content hidden; the viewport is still there.",
        "The viewport shows the model again.",
    ]
    window.runner.execute("U")
    assert not first(document).on, "one step each"
    window.runner.execute("LINE")
    tools.actions["viewport:lock"].trigger()
    assert not first(document).locked, "a command waits"
    assert not tools.actions["viewport:lock"].isChecked()


def test_the_ribbon_has_the_scale_in_use_or_typed(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    control = window.findChild(ScaleControl)
    assert control is not None and not control.isEnabled()
    window.session.select(document, (viewport,))
    assert control.isEnabled() and control.currentText() == "1:50"
    lines = said(window)
    index = control.findText("1:100")
    control.setCurrentIndex(index)
    control.activated.emit(index)
    assert first(document).reduction == pytest.approx(100) and first(document).locked
    assert lines == ["Scale 1:100; the view is locked."]
    control.field.setText("1:75")
    control.field.setModified(True)
    control.field.editingFinished.emit()
    assert first(document).reduction == pytest.approx(75) and control.currentText() == "1:75"
    control.field.setText("wide")
    control.field.setModified(True)
    control.field.editingFinished.emit()
    assert lines[-1] == "wide is not a scale." and control.currentText() == "1:75"


def test_the_scales_have_those_in_use_and_the_nearest(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, two=True, **UNLOCKED)
    window.session.select(document, (viewport,))
    tools = window.viewport_tools
    # Zoomed to it: one typed would be in the list from then on.
    window.session.edit(document, lambda d: d.change_viewports([viewport], factor=1000 / 98))
    menu = tools.scale_menu(window)
    assert menu.actions()[0].text() == "From 1:98 to 1:100"
    assert [a.text() for a in menu.actions() if a.font().bold()] == ["1:50"], "the other's"
    assert not any(a.isChecked() for a in menu.actions())
    menu.actions()[0].trigger()
    assert first(document).reduction == pytest.approx(100)
    menu = tools.scale_menu(window)
    assert [a.text() for a in menu.actions() if a.isChecked()] == ["1:100"]
    entry(menu, "scale:other").trigger()
    assert window.runner.active == "VPSCALE"


# Grips


def test_its_corner_stretches_it_at_its_scale(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, (viewport,))
    lines = said(window)
    click(view, pixel(view, CORNER))
    assert window.runner.active is not None
    hover(view, pixel(view, (350.0, 250.0)))
    outline = [i for i in view.overlay().items if isinstance(i, Stroke) and i.color == ACCENT]
    assert len(outline) == 1, "as it would be"
    window.runner.execute("350,250")
    now = first(document)
    assert (now.center, now.width, now.height) == ((180.0, 130.0), 340.0, 240.0)
    assert now.reduction == pytest.approx(50)
    assert "Viewport stretched; its scale does not change." in lines
    window.runner.execute("U")
    assert first(document).width == 300.0


def test_its_triangle_opens_the_scales(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, (viewport,))
    marks = [i for i in view.overlay().items if isinstance(i, Polygon) and i.color == ACCENT]
    assert len(marks) == 1
    window.context_menu = None
    click(view, pixel(view, INSIDE) + QPointF(0, SCALES_DROP))
    menu = window.context_menu
    assert menu is not None and "1:50" in texts(menu) and window.runner.active is None
    menu.close()
    # The one over it moves the viewport.
    click(view, pixel(view, INSIDE))
    window.runner.execute("180,130")
    assert first(document).center == pytest.approx((180.0, 130.0))
    assert first(document).reduction == pytest.approx(50)


# Tags


def test_a_tag_says_the_scale_and_the_lock(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    assert labels(view) == []
    window.session.select(document, (viewport,))
    assert labels(view) == ["1:50"]
    window.viewport_tools.turn_lock()
    assert labels(view) == ["1:50 · locked"]
    window.session.clear_selection(document)
    assert labels(view) == []
    window.session.enter_viewport(document, viewport)
    assert labels(view) == ["1:50 · locked"], "the one entered"
    view.zoom_extents()
    corner = next(i for i in view.overlay().items if isinstance(i, Fill) and i.color == ACCENT)
    assert corner.min[0] >= 0 and corner.min[1] >= 0


def test_a_view_is_still_drawn_once_its_drawing_is_closed(qtbot: QtBot, tmp_path: Path) -> None:
    application = CadApplication()
    document = application.open_document(sheet_file(tmp_path, True, **UNLOCKED))
    view = Viewport(document, viewport=None, layout=document.layouts[0].id)
    qtbot.addWidget(view)
    view.resize(400, 300)
    document.enter_viewport(first(document).id)
    view.follow_space()
    assert labels(view) == ["1:50"]
    application.close_document(document.id)
    assert labels(view) == []


# Maximized


def test_one_maximized_takes_the_window_and_gives_it_back(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    line = document.get_entities()
    steps = document.can_undo
    before, seen = view.view.frame(), shown(document)
    window.session.select(document, (viewport,))
    window.viewport_tools.actions["viewport:maximize"].trigger()
    assert view.maximized and document.entered_viewport == viewport
    assert view.view.background != PAPER_COLOR, "the model's color"
    assert window.viewport_tools.actions["viewport:maximize"].text() == "Restore Viewport"
    border = [i for i in view.overlay().items if isinstance(i, Stroke) and i.width == BORDER]
    assert len(border) == 1 and labels(view) == ["Restore Viewport"]
    # Work on the model; nothing done to the view changes the viewport.
    wheel(view, QPointF(200, 200), 3)
    window.runner.execute("LINE")
    for answer in ("0,1", "10,1", ""):
        window.runner.execute(answer)
    assert document.entity_count == 2 and shown(document) == seen
    click(view, QPointF(view.width() / 2, BORDER + 6))
    assert not view.maximized and document.entered_viewport is None
    assert view.view.background == PAPER_COLOR
    assert flat(view.view.frame()) == pytest.approx(flat(before)), "the sheet where it was"
    assert shown(document) == seen and first(document).reduction == pytest.approx(50)
    assert not steps and len(document.get_entities()) == len(line)


def test_maximizing_changes_nothing_in_the_drawing(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.runner.execute("VPMAX")
    assert view.maximized, "the only one there is"
    lines = said(window)
    window.runner.execute("VPMAX")
    assert lines and view.maximized
    window.runner.execute("VPMIN")
    assert not document.is_modified and not document.can_undo and not view.maximized
    window.runner.execute("VPMIN")
    assert lines[-1] == "No viewport is maximized."
    # Going to another tab or back to the paper ends it.
    window.runner.execute("VPMAX")
    window.runner.execute("PSPACE")
    assert not view.maximized and view.view.background == PAPER_COLOR
    window.runner.execute("VPMAX")
    window.session.show_layout(document, None)
    window.session.show_layout(document, document.layouts[0].id)
    assert not view.maximized and view.view.background == PAPER_COLOR
    assert first(document).id == viewport


# The menus


def test_a_right_click_on_its_edge_selects_it(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    menu = menu_at(window, view, pixel(view, EDGE))
    assert menu is not None and window.session.selection(document) == (viewport,)
    assert texts(menu) == [
        "Maximize",
        "Enter the Model",
        "Scale: 1:50",
        "Lock View",
        "Show Content",
        window.command_actions["ERASE"].text(),
    ]
    assert entry(menu, "Show Content").isChecked()
    entry(menu, "enter").trigger()
    assert document.entered_viewport == viewport
    menu = menu_at(window, view, pixel(view, (0.0, 0.0)))
    assert menu is not None and "Go to the Paper" in texts(menu) and len(texts(menu)) > 6
    entry(menu, "enter").trigger()
    assert document.entered_viewport is None


def test_the_sheet_has_its_own_menu(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    menu = menu_at(window, view, pixel(view, PAPER))
    assert menu is not None and window.session.selection(document) == ()
    names = [text.replace("&", "") for text in texts(menu)]
    assert names[4] == "Zoom to the Sheet" and names[:4] == [
        "New View",
        "Rectangular Viewport",
        "Page Setup…",
        "Plot…",
    ]
    view.zoom(4.0)
    entry(menu, "zoom_sheet").trigger()
    left, top = pixel(view, (0.0, 0.0)).x(), pixel(view, (0.0, 297.0)).y()
    assert left > 0 and top > 0
    window.session.show_layout(document, None)
    model = window._current_pane()
    assert model is not None
    menu = menu_at(window, model, QPointF(20, 60))
    assert menu is not None and "Zoom to the Sheet" not in texts(menu)


# A view being placed


def test_a_view_being_placed_shows_the_model(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.runner.execute("MVIEW")
    window.runner.execute("NE")
    model = window._current_pane()
    assert model is not None and model is not view and document.front_layout is None
    kept, background = model.view.frame(), model.view.background
    window.runner.execute("-1,-1")
    window.runner.execute("9,4")
    accent = [
        i
        for i in model.overlay().items
        if isinstance(i, Stroke) and (i.color, i.width) == (ACCENT, 2)
    ]
    assert len(accent) == 1, "what is framed"
    window.runner.execute("")
    assert model.view.background == background and flat(model.view.frame()) == pytest.approx(
        flat(kept)
    )
    assert window._current_pane() is view
    hover(view, pixel(view, PAPER))
    # The bar's buttons are pictures too, small.
    pictures = [i for i in view.overlay().items if isinstance(i, Picture) and i.image.width() > 100]
    assert len(pictures) == 1 and "1:50" in labels(view)
    image = pictures[0].image
    assert image.width() / image.height() == pytest.approx(2.0, abs=0.05)
    colors = {
        image.pixelColor(x, y).lightness()
        for x in range(0, image.width(), 7)
        for y in range(image.height())
    }
    assert max(colors) == 255 and min(colors) < 128, "the line, dark on the paper"
    menu = menu_at(window, view, pixel(view, PAPER))
    assert menu is not None
    entry(menu, "option:1:100").trigger()
    hover(view, pixel(view, PAPER))
    assert "1:100" in labels(view)
    click(view, pixel(view, PAPER))
    made = document.layout_viewports(document.layouts[0].id)[-1]
    assert made.reduction == pytest.approx(100) and made.width == pytest.approx(100.0)
    assert made.center == pytest.approx(PAPER, abs=1.0)


def test_a_picture_leaves_the_view_as_it_was(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    assert view.picture((0.0, 0.0), (10.0, 5.0)) is None, "only of the model"
    window.session.show_layout(document, None)
    model = window._current_pane()
    assert model is not None
    kept, look = model.view.frame(), (model.view.background, model.view.grid_colors)
    taken = model.picture((0.0, -1.0), (10.0, 4.0))
    assert taken is not None and taken[0] / taken[1] == pytest.approx(2.0, abs=0.05)
    assert flat(model.view.frame()) == pytest.approx(flat(kept))
    assert (model.view.background, model.view.grid_colors) == look
    assert model.picture((1.0, 1.0), (1.0, 4.0)) is None


# Properties


def value(window: MainWindow, title: str) -> str:
    """What the row named ``title`` shows."""
    rows = [row for _, rows in window.properties_panel.grid.sections() for row in rows]
    return dict(rows)[title]


def test_properties_say_and_change_it(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    window.session.select(document, (viewport,))
    panel = window.properties_panel
    assert value(window, "Standard scale") == "1:50"
    assert value(window, "Custom scale") == "1:50"
    assert value(window, "View locked") == "No"
    assert value(window, "View from") == "Top"
    panel._edit_property("viewport.custom", "1:75")
    assert first(document).reduction == pytest.approx(75) and first(document).locked
    assert value(window, "Custom scale") == "1:75"
    panel._edit_property("viewport.scale", 100.0)
    assert first(document).reduction == pytest.approx(100)
    panel._edit_property("viewport.locked", False)
    panel._edit_property("viewport.on", False)
    assert not first(document).locked and not first(document).on
    middle = first(document).center
    panel._edit_property("viewport.width", "200")
    now = first(document)
    assert (now.width, now.center) == (200.0, middle) and now.reduction == pytest.approx(100)
    panel._edit_property("viewport.x", "170")
    assert first(document).center == (170.0, middle[1])
    panel._edit_property("viewport.view", "front")
    assert first(document).view_direction == pytest.approx((0.0, -1.0, 0.0))
    assert first(document).reduction == pytest.approx(100)
    panel._edit_property("viewport.style", "hidden")
    assert first(document).visual_style == "hidden"
    for _ in range(2):
        window.runner.execute("U")
    assert first(document).view_direction == pytest.approx((0.0, 0.0, 1.0))


def test_properties_of_two_say_what_varies(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = on_sheet(qtbot, tmp_path, two=True, **UNLOCKED)
    ids = [v.id for v in document.layout_viewports(document.layouts[0].id)]
    window.session.select(document, (ids[0],))
    window.viewport_tools.scale_to(100.0)
    window.session.select(document, tuple(ids))
    assert value(window, "Standard scale") == "*Varies*"
    assert window.viewport_switch.scale.text() == "*Varies*"
    assert not window.viewport_tools.locked, "one of them"
    assert not window.viewport_tools.actions["viewport:maximize"].isEnabled()
    window.viewport_tools.scale_to(20.0)
    now = document.layout_viewports(document.layouts[0].id)
    assert [v.reduction for v in now] == pytest.approx([20.0, 20.0])
    window.runner.execute("U")
    now = document.layout_viewports(document.layouts[0].id)
    assert [v.reduction for v in now] == pytest.approx([100.0, 50.0]), "one step"


# What a unit of the model is


def test_the_tools_ask_for_the_unit_once(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, viewport = on_sheet(qtbot, tmp_path, **UNLOCKED)
    without_unit(document)
    window.session.select(document, (viewport,))
    ui: Any = window.runner.context.ui
    before = first(document).view_height
    window.viewport_tools.scale_to(100.0)
    assert first(document).view_height == before and ui.asked.count("scale unit") == 1
    ui.scale_unit_answer = 6
    window.viewport_tools.scale_to(100.0)
    assert first(document).reduction == pytest.approx(100) and document.scale_unit == 6
    window.viewport_tools.scale_to(50.0)
    assert ui.asked.count("scale unit") == 2, "known"


@pytest.mark.parametrize(
    ("longest", "unit"),
    [(18.0, 6), (1800.0, 5), (18000.0, 4), (1.0, 6), (0.0, 4), (150.0, 6), (250000.0, 4)],
)
def test_the_likely_unit_is_a_buildings(longest: float, unit: int) -> None:
    assert likely_unit(longest) == unit


def test_the_dialog_says_how_large_the_model_would_be(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, document, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    dialog = ScaleUnitDialog(document)
    qtbot.addWidget(dialog)
    sizes = [w.text() for w in dialog.findChildren(QLabel) if w.text().startswith("The model is")]
    assert len(sizes) == 5 and "The model is 10 x 0 m" in sizes
    assert dialog.unit == 6
    dialog.choose(4)
    assert dialog.unit == 4 and not dialog.corrects
    dialog.units_button.click()
    assert dialog.corrects and dialog.result() == QDialog.DialogCode.Accepted
    answers = iter([QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected])
    monkeypatch.setattr(ScaleUnitDialog, "exec", lambda _self: next(answers))
    assert ask_scale_unit(document) == 6 and ask_scale_unit(document) is None


# Everything named and drawn


def test_the_layout_tab_is_whole(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    page = ribbon(window).currentWidget()
    buttons = {
        (b.defaultAction().text().replace("&", "") if b.defaultAction() else b.text()): b
        for b in page.findChildren(QToolButton)
        if not b.isHidden()
    }
    assert all(not b.icon().isNull() for b in buttons.values()), buttons.keys()
    names = {a.objectName() for a in window._viewports_menu.actions() if not a.isSeparator()}
    assert len(names) == 11


# From an object or an outline (delivery 6)


def test_a_viewport_and_its_edge_are_picked_as_one(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, view, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    circle, changes = document.add_circle((360.0, 60.0), 25.0)
    window.session.report(document, changes)
    made: list[int] = []

    def clip(d: CadDocument) -> Any:
        viewport, done = d.add_clipped_viewport(circle)
        made.append(viewport)
        return done

    window.session.edit(document, clip)
    click(view, pixel(view, (385.0, 60.0)))
    assert set(window.session.selection(document)) == {made[0], circle}
    assert [each.id for each in window.viewport_tools.chosen] == made
    # Properties say the viewport, which goes where its center is put.
    assert value(window, "Clipped") == "Yes" and value(window, "View locked") == "No"
    geometry = viewport_sections(document, window.viewport_tools.chosen)[1]
    free = {row.name: row.editable for row in geometry.rows if isinstance(row, Property)}
    assert free == {"Center X": True, "Center Y": True, "Width": False, "Height": False}
    window.properties_panel._edit_property("viewport.y", "80")
    moved = document.get_entity(circle).geometry
    assert isinstance(moved, CadCircle) and moved.center == (360.0, 80.0)
    window.runner.execute("U")
    menu = menu_at(window, view, pixel(view, (385.0, 60.0)))
    assert menu is not None and "Maximize" in texts(menu)
    # A double click on the edge enters it, as on any viewport's border.
    window.session.clear_selection(document)
    double_click(view, pixel(view, (384.5, 60.0)))
    assert document.entered_viewport == made[0]


def test_the_ribbon_offers_the_three_shapes(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, _ = on_sheet(qtbot, tmp_path, **UNLOCKED)
    page = ribbon(window).currentWidget()
    menus = [b.menu() for b in page.findChildren(QToolButton) if b.menu() is not None]
    offered = [menu.items for menu in menus if isinstance(menu, IconList)]
    wanted = [window.command_actions[name] for name in ("MVIEW", "MVIEW P", "MVIEW O")]
    assert wanted in offered
