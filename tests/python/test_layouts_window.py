"""The layouts in the window (ADR 0072, delivery 2): the strip of tabs at the
foot of a drawing and the sheet of the one in front."""

from dataclasses import replace
from pathlib import Path
from typing import Any

from layout_samples import sheet_file
from PySide6.QtCore import QEvent
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from ui_fakes import QuietUi

from arqstudiocad.commands import MODEL_TAB_COMMANDS
from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.events import CommandMessage
from arqstudiocad.i18n import current_language, set_language
from arqstudiocad.ui.layout_tabs import LayoutTabs
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.model_space import ModelSpace


def make_window(qtbot: QtBot) -> MainWindow:
    ui = QuietUi()
    window = MainWindow(ui=ui)
    ui.view_for = window.viewport_for
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    return window


def opened(
    qtbot: QtBot, folder: Path, front: bool = False, **codes: Any
) -> tuple[MainWindow, CadDocument, ModelSpace, LayoutTabs]:
    window = make_window(qtbot)
    document = window.session.open_document(sheet_file(folder, front, **codes))
    space = window.model_spaces[document.id]
    assert space.layout_tabs is not None
    return window, document, space, space.layout_tabs


def said(window: MainWindow) -> list[str]:
    """What the command window is told from now on."""
    lines: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda event: lines.append(event.text))
    return lines


def test_the_strip_has_model_first_and_the_layouts(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path)
    layout = document.layouts[0]
    assert tabs.ids == [None, layout.id]
    assert [tabs.bar.tabText(i) for i in range(tabs.bar.count())] == ["Model", "Layout1"]
    assert tabs.front is None and space.front is None
    assert tabs.geometry().bottom() == space.rect().bottom(), "at the foot"
    assert space.area.bottom() + 1 == tabs.y(), "under the drawing"
    assert not space.sheets, "a sheet is made when it is first shown"
    assert window.viewports[document.id] is space.model_current


def test_a_tab_brings_its_sheet_to_the_front(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path)
    model = space.current
    window.session.select(document, tuple(e.id for e in document.get_entities()))
    tabs.bar.setCurrentIndex(1)
    layout = document.layouts[0].id
    found = space.current
    assert found is not model and found.on_sheet and found.layout_id == layout
    assert window.viewports[document.id] is found
    assert document.front_layout == layout and not document.can_undo
    assert found.isVisible() and not model.isVisible()
    assert found.geometry() == space.area
    assert window.session.selection(document) == (), "one space's selection is not another's"
    tabs.bar.setCurrentIndex(0)
    assert space.current is model and model.isVisible() and not found.isVisible()
    tabs.bar.setCurrentIndex(1)
    assert space.current is found, "kept"


def test_a_drawing_opens_on_the_tab_it_was_saved_on(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path, front=True)
    assert space.front == document.layouts[0].id == tabs.front
    assert space.current.on_sheet and window.viewports[document.id] is space.current
    assert not document.is_modified, "only seen"
    space.current.zoom(2.0)
    assert document.is_modified, "its zoom is kept with it"
    path = tmp_path / "again.dwg"
    window.session.save(document, path)
    again = CadApplication().open_document(path)
    assert again.front_layout is not None


def test_the_keys_go_from_tab_to_tab(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, _ = opened(qtbot, tmp_path)
    keys = {
        shortcut.key().toString(): shortcut
        for shortcut in window.findChildren(QShortcut)
        if "Ctrl+Pg" in shortcut.key().toString()
    }
    assert set(keys) == {"Ctrl+PgUp", "Ctrl+PgDown"}
    keys["Ctrl+PgDown"].activated.emit()
    assert space.front == document.layouts[0].id
    keys["Ctrl+PgDown"].activated.emit()
    assert space.front == document.layouts[0].id, "the last one stays"
    keys["Ctrl+PgUp"].activated.emit()
    assert space.front is None


def test_the_button_lists_them_all(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path)
    tabs.list_button.click()
    assert tabs.menu is not None
    actions = tabs.menu.actions()[:2]
    assert [action.text() for action in actions] == ["Model", "Layout1"]
    more = [window.command_actions[name] for name in ("LAYOUTNEW", "LAYOUT T")]
    assert tabs.menu.actions()[3:] == more
    assert [action.isChecked() for action in actions] == [True, False]
    actions[1].trigger()
    assert space.front == document.layouts[0].id
    tabs.menu.close()


def test_a_command_running_ends_with_its_tab(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, tabs = opened(qtbot, tmp_path)
    window.runner.execute("LINE")
    assert window.runner.active == "LINE"
    tabs.bar.setCurrentIndex(1)
    assert window.runner.active is None


def test_only_the_model_tabs_commands_are_refused(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, tabs = opened(qtbot, tmp_path, front=True)
    lines = said(window)
    viewport = document.layout_viewports(document.layouts[0].id)[0].id
    for entered in (None, viewport):
        window.session.enter_viewport(document, entered)
        for refused in sorted(MODEL_TAB_COMMANDS):
            window.runner.execute(refused)
            assert window.runner.active is None and refused in lines[-1], refused
        for allowed in ("LINE", "ZOOM", "PAN"):
            window.runner.execute(allowed)
            assert window.runner.active == allowed
            window.runner.cancel()
    tabs.bar.setCurrentIndex(0)
    window.runner.execute("PLAN")
    assert "Model tab" not in lines[-1]


def test_a_sheet_has_no_cube_nor_views(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, space, _ = opened(qtbot, tmp_path, front=True)
    found = space.current
    kinds = {hit.target[0] for hit in found._navigation().hits}
    assert "view" not in kinds and "look" not in kinds and "menu" not in kinds
    found.set_view("swiso")
    found.set_visual_style("hidden")
    found.home()
    assert found.in_plan and found.visual_style == "2dwireframe"
    panel = window._ribbon_layouts_panel(window)
    panel.aboutToShow.emit()
    assert not panel.isEnabled(), "model space's viewports"


def test_a_sheet_behind_follows_when_it_comes_back(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = opened(qtbot, tmp_path, front=True, twist=0.0)
    found = space.current
    before = found.view.render()
    tabs.bar.setCurrentIndex(0)
    window.session.edit(document, lambda d: d.add_circle((4.0, 3.0), 2.0)[1])
    assert found.view.render() == before, "not while behind"
    tabs.bar.setCurrentIndex(1)
    assert found.view.render() != before
    assert document.entity_count == 2


def test_a_viewport_in_perspective_says_so(qtbot: QtBot, tmp_path: Path) -> None:
    _, _, space, tabs = opened(qtbot, tmp_path, front=True, flags=0x8001)
    words = "In perspective: not drawn yet"
    assert words in [label.text for label in space.current.overlay().labels]
    tabs.bar.setCurrentIndex(0)
    assert words not in [label.text for label in space.current.overlay().labels]


def test_the_options_lay_the_sheet(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    document = window.session.new_document()
    space = window.model_spaces[document.id]
    assert space.layout_tabs is not None
    space.layout_tabs.bar.setCurrentIndex(1)

    def width() -> float:
        bounds = space.current.view.bounds
        assert bounds is not None
        return bounds.max[0] - bounds.min[0]

    def corner() -> tuple[int, ...]:
        return tuple(space.current.view.render()[:3])

    assert abs(width() - 297.0) < 1e-6, "A4 at first"
    assert corner() == (0x6A, 0x6A, 0x70)
    values = replace(window.options_values(), layout_background="#336699", layout_paper="A3")
    window.apply_options(values)
    assert abs(width() - 420.0) < 1e-6
    assert window.viewports[document.id] is space.current
    assert corner() == (0x33, 0x66, 0x99)
    window.apply_options(replace(values, layout_paper_shown=False))
    assert corner() == (255, 255, 255)
    assert document.layouts[0].paper is None, "the drawing is not changed"


def test_the_preview_is_the_models(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, _ = opened(qtbot, tmp_path, front=True)
    background, view, _style = window._preview_look(document)
    assert background == space.model_current.view.background != (255, 255, 255)
    assert view == "top"


def test_model_is_named_in_the_language(qtbot: QtBot, tmp_path: Path) -> None:
    _, _, _, tabs = opened(qtbot, tmp_path)
    was = current_language()
    try:
        assert set_language("es")
        QApplication.sendEvent(tabs, QEvent(QEvent.Type.LanguageChange))
        assert tabs.bar.tabText(0) == "Modelo"
        assert tabs.bar.tabText(1) == "Layout1", "the drawing's own name"
    finally:
        set_language(was)
