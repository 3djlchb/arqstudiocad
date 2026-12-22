"""Wireframe views (ADR 0030): the model seen from AutoCAD's preset views,
through the core's CadView, the -VIEW and PLAN commands, and the window's
menu, ribbon and status bar. Outside the plan, picking, selecting and
grips wait for it, for now."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QToolButton
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_commands import FakeUi, FakeView, harness, regression_drawing
from test_selection import plan
from ui_fakes import QuietUi

import arqstudiocad.commands.views as views
from arqstudiocad.core import CadApplication, CadView
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.ui.viewport_menus import ViewPanel

ATMOS = Path(__file__).resolve().parents[2] / "target/corpus/libredwg/2007/ATMOS-DC22S.dwg"


# The core's view


def test_solids_seen_from_the_front_stand_on_the_ground() -> None:
    document = CadApplication().open_document(regression_drawing(ATMOS))
    view = CadView(document, 400, 300)
    # It opens as it was saved, looking down from the southeast at no
    # preset's angle (ADR 0030 step 5).
    assert view.view == "custom"
    assert view.view_direction == pytest.approx((0.527473, 0.674833, 0.516112), abs=1e-6)
    view.view = "top"
    above = view.bounds
    assert above is not None
    view.view = "front"
    front = view.bounds
    assert view.view == "front" and front is not None
    # Across is X, as in plan; up is Z, from the ground to the tallest
    # solid's top (MASSPROP's bounding box: Z 0 to 1179.515627).
    assert front.min[0] == pytest.approx(above.min[0])
    assert front.max[0] == pytest.approx(above.max[0])
    assert front.min[1] == pytest.approx(0.0, abs=1e-6)
    assert front.max[1] == pytest.approx(1179.515627, rel=1e-3)
    assert view.center == pytest.approx(((front.min[0] + front.max[0]) / 2, front.max[1] / 2))
    view.rebuild()
    assert view.view == "front", "rebuilt in its view"
    view.view = "swiso"
    assert view.shape_count > 0 and view.bounds != front
    with pytest.raises(ValueError, match="unknown view"):
        view.view = "plan"


def test_a_view_keeps_its_direction_through_changes() -> None:
    document = CadApplication().create_document("vista")
    view = CadView(document, 100, 100)
    view.view = "front"
    _, changes = document.add_line((1, 2), (5, 2))
    assert view.update(changes)
    bounds = view.bounds
    assert bounds is not None
    # Its Y runs away from the viewer: on the ground, from x 1 to 5.
    assert (bounds.min, bounds.max) == ((1.0, 0.0), (5.0, 0.0))


# The commands


def test_view_sees_the_model_from_a_preset_view() -> None:
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    h.session.new_document()
    h.run("-VIEW")
    assert h.prompts()[-1] == (
        "Enter an option [?/Delete(D)/Restore(R)/Save(S)/"
        "Top/Bottom/Front/Back/Left/Right/SWiso/SEiso/NEiso/NWiso]:"
    )
    h.run("swiso")
    assert view.views == ["swiso"]
    assert h.messages()[-1] == "Object snaps, ORTHO and grips work in plan only, for now."
    h.run("-V", "nowhere", "front")
    assert h.messages()[-3:] == [
        "Invalid option.",
        "Type points in this view: it sees the XY plane edge on.",
        "Object snaps, ORTHO and grips work in plan only, for now.",
    ]
    h.run("PLAN")
    assert view.views == ["swiso", "front", "top"]


def test_vista_and_planta_in_spanish() -> None:
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    h.session.new_document()
    set_language("es")
    try:
        h.run("-VISTA")
        assert h.prompts()[-1].startswith(
            "Indique una opción [?/Eliminar(D)/Restituir(R)/Guardar(S)/Superior(TOP)/"
        )
        h.run("isoSO", "PLANTA")
    finally:
        set_language("en")
    assert view.views == ["swiso", "top"]


def test_vscurrent_sets_the_visual_style(monkeypatch: pytest.MonkeyPatch) -> None:
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    h.session.new_document()
    h.run("VSCURRENT")
    assert h.prompts()[-1] == (
        "Enter an option [2dwireframe(2)/Wireframe(W)/Hidden(H)/Shaded(S)/"
        "shaded with Edges(E)/X-ray(X)/CUrrent(CU)] <2>:"
    )
    h.run("S")
    assert view.visual_style == "shaded"
    h.run("VS", "CU")
    assert h.messages()[-1] == "Current visual style: Shaded"
    # A style not built yet: refused, the style kept.
    monkeypatch.setattr(views, "BUILT_STYLES", ("2dwireframe", "wireframe", "shaded"))
    h.run("SHADEMODE", "X")
    assert h.messages()[-1] == "The X-Ray visual style is not built yet."
    assert view.visual_style == "shaded"
    monkeypatch.undo()
    # X-Ray, built since ADR 0057 delivery 4.
    h.run("SHADEMODE", "X")
    assert view.visual_style == "xray"
    h.run("SHADEMODE", "2")
    assert view.visual_style == "2dwireframe"
    # Shaded with Edges, built since ADR 0057 delivery 2.
    h.run("VS", "E")
    assert view.visual_style == "shadededges"
    h.run("VS", "CU")
    assert h.messages()[-1] == "Current visual style: Shaded with Edges"
    # Hidden, since ADR 0057 delivery 3.
    h.run("VS", "H")
    assert view.visual_style == "hidden"


def test_estilovisual_in_spanish() -> None:
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    h.session.new_document()
    set_language("es")
    try:
        h.run("ESTILOVISUAL", "S")
        assert view.visual_style == "shaded"
        h.run("EV", "W")
    finally:
        set_language("en")
    assert view.visual_style == "wireframe"


def test_without_a_view_the_view_cannot_change() -> None:
    h = harness(FakeUi())
    h.session.new_document()
    h.run("PLAN")
    assert h.messages()[-1] == "There is no view to change."


# In the window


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


def status(window: MainWindow) -> list[str]:
    return [label.text() for label in window.statusBar().findChildren(QLabel) if label.text()]


def test_the_views_are_in_the_view_menu_and_the_ribbon(window: MainWindow) -> None:
    action = window.command_actions["-VIEW"]
    assert action.text() == "3D &Views"
    views = action.menu()
    assert views is window.command_actions.views_menu
    titles = [a.text() for a in views.actions()]
    assert titles[:3] == ["&Top", "&Bottom", "&Front"] and len(titles) == 10
    menus = {m.title(): m for m in window.menuBar().findChildren(QMenu)}
    assert views.menuAction() in menus["&View"].actions()
    groups = {g.group.name: g for g in ribbon_groups(window)}
    # The ribbon's opens the viewport's view panel instead (ADR 0052 D5).
    (button,) = groups["views"].buttons
    assert button.defaultAction() is None and isinstance(button.menu(), ViewPanel)
    assert button.popupMode() == QToolButton.ToolButtonPopupMode.InstantPopup


def at_pixel(viewport: Viewport, kind: QEvent.Type, pixel: tuple[float, float]) -> None:
    """A mouse event at a pixel (the test screens have ratio 1)."""
    point = QPointF(*pixel)
    move = kind == QEvent.Type.MouseMove
    button = Qt.MouseButton.NoButton if move else Qt.MouseButton.LeftButton
    held = (
        Qt.MouseButton.LeftButton
        if kind == QEvent.Type.MouseButtonPress
        else Qt.MouseButton.NoButton
    )
    event = QMouseEvent(
        kind, point, viewport.mapToGlobal(point), button, held, Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(viewport, event)


def click_at(viewport: Viewport, ground: tuple[float, float]) -> None:
    """A click where the point ``ground`` of the XY plane is seen."""
    pixel = viewport.view.plane_to_screen(*ground)
    at_pixel(viewport, QEvent.Type.MouseButtonPress, pixel)
    at_pixel(viewport, QEvent.Type.MouseButtonRelease, pixel)


def test_selecting_in_an_isometric_view(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, ids = plan(window, tmp_path)
    window.command_actions.view_actions["swiso"].trigger()
    click_at(viewport, (50.0, 0.0))
    assert window.session.selection(document) == (ids[0],), "the line in front"
    window.session.clear_selection(document)
    click_at(viewport, (50.0, 35.0))
    assert window.session.selection(document) == (ids[2],), "the circle's far side"
    # A window around the whole view takes everything, in drawing order.
    corner = QPointF(viewport.width(), viewport.height())
    assert viewport.select_in(QPointF(0, 0), corner) == tuple(ids)
    assert viewport.select_in(QPointF(0, 0), QPointF(1, 1)) == ()


def test_a_picked_point_falls_on_the_xy_plane(window: MainWindow, tmp_path: Path) -> None:
    _, viewport, _ = plan(window, tmp_path)
    window.command_actions.view_actions["neiso"].trigger()
    window.runner.execute("LINE")
    click_at(viewport, (30.0, 50.0))
    prompt = window.runner.prompt
    assert prompt is not None and prompt.base == pytest.approx((30.0, 50.0))
    at_pixel(viewport, QEvent.Type.MouseMove, viewport.view.plane_to_screen(70.0, 20.0))
    assert viewport.target == pytest.approx((70.0, 20.0)) and viewport.snap is None
    # The rubber band runs from where the first point is seen.
    band = viewport.screen_point((30.0, 50.0))
    seen = viewport.view.plane_to_screen(30.0, 50.0)
    assert (band.x(), band.y()) == pytest.approx(seen)
    assert seen != pytest.approx(viewport.view.to_screen(30.0, 50.0))
    assert "70.0000, 20.0000" in status(window), "the cursor's point on the plane"
    window.runner.cancel()
    # From the front the plane is seen edge on: the point is typed.
    window.command_actions.view_actions["front"].trigger()
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda e: said.append(e.text))
    window.runner.execute("LINE")
    at_pixel(viewport, QEvent.Type.MouseButtonPress, (300.0, 200.0))
    prompt = window.runner.prompt
    assert prompt is not None and prompt.message == "Specify first point"
    assert said == ["This view sees the XY plane edge on: type the point."]
    window.runner.cancel()


def test_the_drag_preview_follows_the_plane(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, ids = plan(window, tmp_path)
    window.command_actions.view_actions["swiso"].trigger()
    window.session.select(document, [ids[0]])
    window.runner.execute("ROTATE")
    window.runner.execute("0,0")
    # A quarter turn: (100, 0) goes to (0, 100), where the view shows it.
    at_pixel(viewport, QEvent.Type.MouseMove, viewport.view.plane_to_screen(0.0, 5.0))
    preview = viewport.preview
    assert preview is not None
    turned = preview.map(QPointF(*viewport.view.plane_to_screen(100.0, 0.0)))
    expected = viewport.view.plane_to_screen(0.0, 100.0)
    assert (turned.x(), turned.y()) == pytest.approx(expected, abs=1e-6)
    window.runner.cancel()


def test_grips_and_snaps_wait_for_the_plan(window: MainWindow, tmp_path: Path) -> None:
    document, viewport, ids = plan(window, tmp_path)
    window.session.select(document, [ids[0]])
    QApplication.processEvents()
    grip = viewport.grips[0]
    window.command_actions.view_actions["seiso"].trigger()
    assert (viewport.view_name, viewport.in_plan) == ("seiso", False)
    assert "SE Isometric: snaps, ORTHO and grips in plan only" in status(window)
    assert viewport.grips, "kept for the plan"
    shown = viewport.view.plane_to_screen(*grip.point)
    assert viewport.grip_at(QPointF(*shown)) is None
    window.runner.execute("PLAN")
    assert viewport.in_plan and not any("plan only" in text for text in status(window))
    assert viewport.grip_at(QPointF(*viewport.view.to_screen(*grip.point))) == grip


# The view kept in the drawing (ADR 0030 D2)


def test_a_drawing_opens_in_the_view_it_keeps(tmp_path: Path) -> None:
    app = CadApplication()
    document = app.create_document("vista")
    document.add_line((0, 0), (10, 0))
    view = CadView(document, 200, 100)
    view.view = "swiso"
    # Not an edit: no undo step, and as modified as the line left it.
    modified = document.is_modified
    steps = document.can_undo
    path = tmp_path / "vista.dwg"
    document.save(path)
    assert (document.can_undo, modified) == (steps, True)
    reopened = app.open_document(path)
    assert CadView(reopened, 200, 100).view == "swiso"
    assert not reopened.is_modified
    # Back to the plan, saved as DXF: it opens in plan again.
    CadView(reopened, 200, 100).view = "top"
    reopened.save(tmp_path / "planta.dxf")
    assert CadView(app.open_document(tmp_path / "planta.dxf"), 200, 100).view == "top"


def test_choosing_a_view_modifies_the_drawing_with_no_step(tmp_path: Path) -> None:
    app = CadApplication()
    document = app.create_document("vista")
    document.save(tmp_path / "limpio.dwg")
    assert not document.is_modified
    CadView(document, 200, 100).view = "front"
    assert document.is_modified, "as AutoCAD: closing asks to save it"
    assert not document.can_undo


# Zooms and pans kept in the drawing, and shown on opening (ADR 0030 D2;
# maintainer, 2026-12-04: always, as AutoCAD keeps them)


def corners(view: CadView) -> tuple[tuple[float, float], tuple[float, float]]:
    """What the view shows: its top-left and bottom-right in the model."""
    return view.to_world(0, 0), view.to_world(view.width, view.height)


def near(a: tuple[tuple[float, float], ...], b: tuple[tuple[float, float], ...]) -> bool:
    return all(
        abs(x - y) < 1e-6 * (1 + abs(x))
        for p, q in zip(a, b, strict=True)
        for x, y in zip(p, q, strict=True)
    )


@pytest.mark.parametrize("name", ["top", "seiso"])
def test_a_zoom_and_a_pan_are_kept_and_the_drawing_opens_on_them(tmp_path: Path, name: str) -> None:
    app = CadApplication()
    document = app.create_document("zoom")
    document.add_line((0, 0), (100, 0))
    document.add_line((0, 0), (0, 50))
    path = tmp_path / "zoom.dwg"
    document.save(path)
    steps = list(document.undo_history)
    view = CadView(document, 400, 300)
    view.view = name
    view.zoom_at(120, 80, 3.0)
    view.pan(-25, 10)
    shown = corners(view)
    # Not an edit, no undo step; but the drawing is modified, as AutoCAD.
    assert document.is_modified and list(document.undo_history) == steps
    document.save(path)
    reopened = CadView(app.open_document(path), 400, 300)
    assert reopened.view == name
    assert near(corners(reopened), shown), (corners(reopened), shown)


def test_a_kept_view_showing_none_of_the_drawing_opens_on_all_of_it(tmp_path: Path) -> None:
    app = CadApplication()
    document = app.create_document("lejos")
    document.add_line((0, 0), (10, 0))
    view = CadView(document, 200, 100)
    view.pan(1e6, 0)  # far off the line
    document.save(tmp_path / "lejos.dxf")
    reopened = CadView(app.open_document(tmp_path / "lejos.dxf"), 200, 100)
    (left, _), (right, _) = corners(reopened)
    assert left < 0 and right > 10, "the line in view"


def test_showing_the_kept_view_keeps_nothing(tmp_path: Path) -> None:
    # Opening, and a window finding its size, show the kept view without
    # writing it again: another window size, saved, opens as it was.
    app = CadApplication()
    document = app.create_document("ventana")
    document.add_line((0, 0), (100, 0))
    view = CadView(document, 400, 300)
    view.zoom_at(200, 150, 4.0)
    shown = corners(view)
    path = tmp_path / "ventana.dwg"
    document.save(path)
    other = app.open_document(path)
    wide = CadView(other, 800, 300)
    wide.resize(1000, 300)
    assert wide.zoom_kept()
    other.save(path)
    assert near(corners(CadView(app.open_document(path), 400, 300)), shown)


def test_the_viewport_opens_on_the_kept_view(qtbot: QtBot, tmp_path: Path) -> None:
    app = CadApplication()
    document = app.create_document("ventana")
    document.add_line((0, 0), (100, 0))
    view = CadView(document, 300, 200)
    view.zoom_at(150, 100, 5.0)
    middle = view.to_world(150, 100)
    height = view.to_world(0, 0)[1] - view.to_world(0, 200)[1]
    path = tmp_path / "ventana.dxf"
    document.save(path)
    viewport = Viewport(app.open_document(path))
    qtbot.addWidget(viewport)
    viewport.resize(300, 200)
    viewport.show()
    qtbot.waitExposed(viewport)
    shown = viewport.view
    seen = shown.to_world(shown.width / 2, shown.height / 2)
    assert abs(seen[0] - middle[0]) < 1e-6 and abs(seen[1] - middle[1]) < 1e-6
    # The drawing's height, whatever the screen's pixel ratio.
    seen_height = shown.to_world(0, 0)[1] - shown.to_world(0, shown.height)[1]
    assert abs(seen_height - height) < 1e-6 * height
