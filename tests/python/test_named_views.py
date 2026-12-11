"""Named views (ADR 0051): views of model space saved under a name in the
drawing, shown again from the view menu or -VIEW, as AutoCAD's."""

from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QSettings
from PySide6.QtGui import QFont
from pytestqt.qtbot import QtBot
from test_commands import FakeUi, FakeView, harness
from test_view_turn import state, tag
from ui_fakes import QuietUi

from arqstudiocad.core import CadApplication, CadError, CadView
from arqstudiocad.events import CommandMessage
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.overlay import Picture
from arqstudiocad.ui.view_cube import controls
from arqstudiocad.ui.viewport_menus import ViewPanel, bracket_words


def drawing() -> Any:
    document = CadApplication().create_document("vistas")
    document.add_line((0, 0), (100, 0))
    document.add_line((0, 0), (0, 60))
    document.add_circle((50, 30), 20)
    return document


def near(a: tuple[float, ...], b: tuple[float, ...], tolerance: float = 1e-6) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b, strict=True))


def save(document: Any, view: CadView, name: str) -> None:
    direction, center, height, width = view.frame()
    document.save_named_view(name, direction, center, height, width)


# The core's named views


def test_a_view_is_saved_with_its_frame_and_shown_again(tmp_path: Path) -> None:
    document = drawing()
    view = CadView(document, 400, 300)
    view.see_from((-1, -1, 1))
    view.zoom_at(100, 100, 2.5)
    view.pan(30, -12)
    kept = view.frame()
    assert view.named_view is None
    save(document, view, "Oficina")
    assert document.named_views() == ["Oficina"]
    assert view.named_view == "Oficina", "what is shown is that view"
    view.view = "top"
    assert view.named_view is None
    assert view.see_named("oficina"), "names ignore case"
    assert view.view == "swiso" and view.named_view == "Oficina"
    shown = view.frame()
    assert near(shown[1], kept[1]) and near(shown[2:], kept[2:])
    # Kept in the drawing, and in the file.
    path = tmp_path / "vistas.dwg"
    document.save(path)
    reopened = CadApplication().open_document(path)
    assert reopened.named_views() == ["Oficina"]
    other = CadView(reopened, 400, 300)
    assert other.see_named("Oficina") and other.named_view == "Oficina"
    assert not view.see_named("Nada"), "none of that name"


def test_a_view_wider_than_the_window_is_shown_all_across() -> None:
    document = drawing()
    view = CadView(document, 400, 300)
    document.save_named_view("Ancha", (0, 0, 1), (50, 30), 10.0, 200.0)
    assert view.see_named("Ancha")
    _, center, height, width = view.frame()
    assert near(center, (50, 30)) and near((width,), (200.0,)), "its width in sight"
    assert height > 10.0
    assert view.named_view == "Ancha"
    view.pan(40, 0)
    assert view.named_view is None, "panned across, off it"
    assert view.see_named("Ancha")
    view.zoom_at(200, 150, 1.5)
    assert view.named_view is None, "zoomed away from it"


def test_saving_renaming_and_deleting_are_edits_undone_one_by_one() -> None:
    document = drawing()
    view = CadView(document, 400, 300)
    before = len(document.undo_history)
    save(document, view, "Planta")
    document.rename_named_view("Planta", "Sala")
    document.delete_named_view("Sala")
    assert len(document.undo_history) == before + 3
    assert document.named_views() == []
    document.undo()
    assert document.named_views() == ["Sala"]
    document.undo()
    assert document.named_views() == ["Planta"]
    with pytest.raises(CadError, match="already exists"):
        save(document, view, "x")
        document.rename_named_view("x", "Planta")
    with pytest.raises(CadError, match="not a valid view name"):
        save(document, view, "a/b")
    with pytest.raises(CadError, match="no view named"):
        document.delete_named_view("Nada")


# -VIEW's named views


def test_view_saves_restores_lists_and_deletes_named_views() -> None:
    view = FakeView()
    h = harness(FakeUi(the_view=view))
    document = h.session.new_document()
    steps = len(document.undo_history)
    h.run("-VIEW", "S", "Oficina")
    assert document.named_views() == ["Oficina"]
    h.run("-VIEW", "?")
    assert h.messages()[-1] == "Saved model views: Oficina"
    h.run("-VIEW", "R", "oficina")
    assert view.views == ["named:oficina"]
    # Saving under a taken name asks first: No keeps it as it was.
    h.run("-VIEW", "S", "OFICINA")
    assert h.prompts()[-1] == 'View "Oficina" already exists. Replace it? [Yes(Y)/No(N)] <N>:'
    h.run("")
    h.run("-VIEW", "S", "Sala", "-VIEW", "S", "sala", "Y")
    assert document.named_views() == ["Oficina", "Sala"]
    assert len(document.undo_history) == steps + 3, "each save one undo step"
    h.run("-VIEW", "D", "oficina, Sala")
    assert document.named_views() == []
    h.run("-VIEW", "?")
    assert h.messages()[-1] == "Saved model views: none"


def test_view_says_what_it_cannot_find() -> None:
    view = FakeView()
    view.see_named = lambda name: False  # type: ignore[method-assign]
    h = harness(FakeUi(the_view=view))
    h.session.new_document()
    h.run("-VIEW", "R", "Nada")
    assert 'Cannot find view "Nada".' in h.messages()[-1]
    h.run("-VIEW", "D", "Nada")
    assert "no view named" in h.messages()[-1]


# The view panel's custom views


def test_the_panel_lists_the_named_views_and_names_a_new_one(qtbot: QtBot) -> None:
    panel = ViewPanel("custom", named_views=["Oficina", "Sala"])
    qtbot.addWidget(panel)
    combo = panel.views
    assert [combo.itemText(i) for i in range(combo.count())] == ["Not saved", "Oficina", "Sala"]
    assert combo.currentIndex() == 0 and panel.create_button.isEnabled()
    chosen: list[str] = []
    panel.named_chosen.connect(chosen.append)
    combo.activated.emit(2)
    assert chosen == ["Sala"]
    saved: list[str] = []
    panel.save_requested.connect(saved.append)
    assert panel.naming.isHidden()
    panel.create_button.click()
    assert not panel.naming.isHidden() and panel.name.text() == "View1"
    panel.name.setText("sala")
    assert panel.save_button.text() == "Replace", "saving redefines it"
    panel.name.setText("Despacho")
    assert panel.save_button.text() == "Save"
    panel.save_button.click()
    assert saved == ["Despacho"]


def test_the_view_shown_is_already_saved(qtbot: QtBot) -> None:
    panel = ViewPanel("top", named_views=["Planta"], named="Planta")
    qtbot.addWidget(panel)
    assert panel.views.currentText() == "Planta"
    assert not panel.create_button.isEnabled()
    assert panel.create_button.toolTip() == "Already saved"


def test_a_right_click_renames_or_deletes_a_named_view(qtbot: QtBot) -> None:
    panel = ViewPanel("custom", named_views=["Oficina", "Sala"])
    qtbot.addWidget(panel)
    renamed: list[tuple[str, str]] = []
    deleted: list[str] = []
    panel.rename_requested.connect(lambda old, new: renamed.append((old, new)))
    panel.delete_requested.connect(deleted.append)
    menu = panel.named_view_menu("Oficina")
    by = {a.data(): a for a in menu.actions()}
    assert list(by) == ["rename", "delete"]
    by["rename"].trigger()
    assert not panel.naming.isHidden() and panel.name.text() == "Oficina"
    panel.name.setText("sala")
    assert not panel.save_button.isEnabled(), "never another view's name"
    panel.name.setText("OFICINA")
    assert panel.save_button.isEnabled(), "its case alone may change"
    panel.name.setText("Despacho")
    panel.save_button.click()
    assert renamed == [("Oficina", "Despacho")]
    panel.named_view_menu("Sala").actions()[1].trigger()
    assert deleted == ["Sala"]


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    w = MainWindow(QSettings(str(tmp_path / "w.ini"), QSettings.Format.IniFormat), ui=QuietUi())
    qtbot.addWidget(w)
    w.show()
    qtbot.waitExposed(w)
    return w


def test_the_window_saves_shows_renames_and_deletes_named_views(
    qtbot: QtBot, window: MainWindow
) -> None:
    document = window.session.new_document()
    document.add_line((0, 0), (100, 0))
    viewport = window.viewports[document.id]
    viewport.set_view("seiso")

    def panel() -> ViewPanel:
        viewport.menu_requested.emit("view", viewport.mapToGlobal(QPoint(10, 30)))
        menu = window.viewport_menu
        assert isinstance(menu, ViewPanel)
        return menu

    first = panel()
    first.create_button.click()
    first.name.setText("Esquina")
    first.save_button.click()
    assert document.named_views() == ["Esquina"]
    assert viewport.named_view == "Esquina"
    navigation = viewport._navigation()
    assert viewport._controls is not None
    state = viewport._controls[0]
    assert state.named == "Esquina" and "[Esquina · Parallel]" in state.brackets
    assert navigation.items, "the cube, its tag and the brackets drawn"
    viewport.set_view("top")
    assert viewport.named_view is None
    second = panel()
    assert not second.views.currentIndex(), "Not saved: the plan is none of them"
    second.views.activated.emit(1)
    assert viewport.view_name == "seiso" and viewport.named_view == "Esquina"
    panel().named_view_menu("Esquina").actions()[0].trigger()
    window.viewport_menu.close()
    third = panel()
    third.start_renaming("Esquina")
    third.name.setText("Entrada")
    third.save_button.click()
    assert document.named_views() == ["Entrada"]
    panel().named_view_menu("Entrada").actions()[1].trigger()
    assert document.named_views() == []
    document.undo()
    assert document.named_views() == ["Entrada"], "each an undo step"
    # A refused one is said on the command line.
    said: list[str] = []
    window.session.bus.subscribe(CommandMessage, lambda e: said.append(e.text))
    window._edit_named_views(document, lambda d: d.delete_named_view("Nada"))
    assert said == ['Error: no view named "Nada"']


def test_a_named_view_shows_its_name_under_the_cube_and_in_the_bracket(qtbot: QtBot) -> None:
    def pill_width(drawn: Any) -> float:
        (pill,) = tag(drawn)
        xs = [x for x, _ in pill.points]
        return max(xs) - min(xs)

    custom = pill_width(controls(state(view="custom"), QFont()))
    named = controls(state(view="top", named="Planta general de la vivienda"), QFont())
    assert pill_width(named) > custom, "a preset's direction too, with its longer name"
    assert bracket_words("top", "2dwireframe", "Planta")[1] == "[Planta · Parallel]"
    words = bracket_words("top", "2dwireframe", "Planta")
    marked = state(view="top", named="Planta", cube=False, brackets=words)
    marks = [
        i for i in controls(marked, QFont()).items if isinstance(i, Picture) and i.across[0] == 16
    ]
    assert len(marks) == 1, "the custom mark before its name"
