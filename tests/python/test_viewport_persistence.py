"""What each viewport shows is kept with the drawing (ADR 0052,
amendment of 2026-12-13): its view, preset or custom, and its visual
style survive saving and opening again, as DWG and as DXF; changing them
modifies the drawing, as AutoCAD, so closing asks to save them."""

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, InvalidOperationError
from arqstudiocad.ui.main_window import MainWindow


def make_window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    return window


def starred(window: MainWindow, document_id: int) -> bool:
    space = window.model_spaces[document_id]
    return window.tabs.tabText(window.tabs.indexOf(space)).endswith("*")


def test_the_core_keeps_each_viewports_style() -> None:
    document = CadApplication().create_document("estilos")
    current = document.current_viewport
    assert current is not None
    assert document.visual_style_of(current) == "2dwireframe"
    document.set_visual_style_of(current, "wireframe")
    assert document.visual_style_of(current) == "wireframe"
    assert document.is_modified, "not an edit, but the drawing is modified"
    assert not document.can_undo, "no undo step"
    with pytest.raises(InvalidOperationError):
        document.set_visual_style_of(current, "sketchy")


@pytest.mark.parametrize("suffix", ["dwg", "dxf"])
def test_views_and_styles_survive_saving_and_opening(
    qtbot: QtBot, tmp_path: Path, suffix: str
) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    document.add_line((0, 0), (100, 0))
    window.session.apply_viewport_layout(document, "four-equal")
    space = window.model_spaces[document.id]
    panes = space.pane_list()
    assert len(panes) == 4
    qtbot.wait(10)
    views = ("top", "front", "swiso", None)
    for pane, view in zip(panes, views, strict=True):
        if view is not None:
            pane.set_view(view)
    custom = panes[3]
    custom.view.see_from((1.0, -2.0, 1.5))
    custom.zoom(2.0)
    panes[0].zoom(1.25)
    panes[1].set_visual_style("wireframe")
    panes[2].set_visual_style("wireframe")
    shown = {
        pane.viewport_id: (pane.view_name, pane.view.view_direction, pane.view.frame())
        for pane in panes
    }
    styles = {pane.viewport_id: pane.visual_style for pane in panes}
    path = tmp_path / f"vistas.{suffix}"
    window.session.save(document, path)
    window.session.close(document)
    again = window.session.open_document(path)
    assert not again.is_modified, "opening keeps nothing new"
    reopened = window.model_spaces[again.id].pane_list()
    assert {pane.viewport_id for pane in reopened} == set(shown)
    for pane in reopened:
        name, direction, frame = shown[pane.viewport_id]
        assert pane.view_name == name
        assert pane.view.view_direction == pytest.approx(direction)
        assert pane.view.frame()[1] == pytest.approx(frame[1]), "the center"
        assert pane.view.frame()[2] == pytest.approx(frame[2]), "the zoom"
        assert pane.visual_style == styles[pane.viewport_id]
    assert sorted(styles.values()) == ["2dwireframe", "2dwireframe", "wireframe", "wireframe"]


def test_a_view_or_a_style_modifies_the_drawing_and_stars_its_tab(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    document.add_line((0, 0), (100, 0))
    path = tmp_path / "estrella.dwg"
    window.session.save(document, path)
    pane = window.model_spaces[document.id].current
    qtbot.wait(10)
    assert not document.is_modified and not starred(window, document.id)
    pane.zoom(1.5)
    assert document.is_modified, "a zoom, as AutoCAD"
    assert starred(window, document.id)
    assert window.windowTitle().startswith("estrella.dwg*")
    window.session.save(document, path)
    assert not starred(window, document.id)
    pane.set_visual_style("wireframe")
    assert document.is_modified and starred(window, document.id), "a style"
    window.session.save(document, path)
    pane.set_view("front")
    assert document.is_modified and starred(window, document.id), "a view"
    window.session.save(document, path)
    window.session.apply_viewport_layout(document, "two-vertical")
    assert document.is_modified and starred(window, document.id), "the viewports"


def test_a_new_or_opened_drawing_shown_is_not_modified(qtbot: QtBot, tmp_path: Path) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    window.resize(900, 600)
    qtbot.wait(10)
    assert not document.is_modified, "shown and resized, nothing kept"
    document.add_line((0, 0), (100, 0))
    path = tmp_path / "abierto.dxf"
    window.session.save(document, path)
    window.session.close(document)
    again = window.session.open_document(path)
    window.resize(1000, 650)
    qtbot.wait(10)
    assert not again.is_modified
    assert not starred(window, again.id)
