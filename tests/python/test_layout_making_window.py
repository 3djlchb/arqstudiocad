"""Making and changing layouts in the window (ADR 0072 D6; delivery 5): the
strip's +, names, dragging and menus, and the windows of the page and of the
templates."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from layout_samples import sheet_file
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QToolButton
from pytestqt.qtbot import QtBot
from test_layouts_window import opened, said

from arqstudiocad.core import CadApplication, CadDocument
from arqstudiocad.layout_making import PICTURE, GivenPaper, Picture, layout_picture
from arqstudiocad.paths import sheet_template
from arqstudiocad.ui.layout_tabs import LayoutTabs
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.model_space import ModelSpace
from arqstudiocad.ui.page_dialog import PageDialog
from arqstudiocad.ui.template_dialog import TemplateDialog

A4: GivenPaper = ((297.0, 210.0), (5.0, 5.0, 5.0, 5.0))
UNLOCKED: dict[str, Any] = {"flags": 0x8000, "twist": 0.0}


def window_with(
    qtbot: QtBot, folder: Path, *more: str
) -> tuple[MainWindow, CadDocument, ModelSpace, LayoutTabs]:
    """The sample's drawing with layouts called ``more`` after its own."""
    window, document, space, tabs = opened(qtbot, folder, **UNLOCKED)
    document.set_units(document.units.replace(insertion_units=6))
    for name in more:
        window.session.report(document, document.add_layout(name, *A4)[1])
    return window, document, space, tabs


def names(document: CadDocument) -> list[str]:
    return [layout.name for layout in document.layouts]


def shown(tabs: LayoutTabs) -> list[str]:
    return [tabs.bar.tabText(index) for index in range(tabs.bar.count())]


def middle(tabs: LayoutTabs, index: int) -> QPoint:
    return tabs.bar.tabRect(index).center()


def drag(tabs: LayoutTabs, index: int, to: int) -> None:
    """Presses the tab at ``index`` and drops it past the middle of ``to``."""
    bar, start = tabs.bar, middle(tabs, index)
    rect = bar.tabRect(to)
    end = QPoint(rect.right() - 2 if to > index else rect.left() + 2, start.y())
    QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=start)
    for step in range(1, 11):
        at = start + (end - start) * step / 10
        QTest.mouseMove(bar, at)
    QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=end)


def menu_of(window: MainWindow, tabs: LayoutTabs, index: int) -> dict[str, QAction]:
    """The entries of the menu of the tab at ``index``, by what they say."""
    layout = tabs.ids[index] if index < len(tabs.ids) else None
    tabs.menu_wanted.emit(layout, tabs.mapToGlobal(QPoint(5, 5)))
    menu = window.context_menu
    assert menu is not None
    found = {action.text(): action for action in menu.actions() if not action.isSeparator()}
    menu.close()
    return found


# The strip


def test_the_plus_makes_one_in_front(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = window_with(qtbot, tmp_path)
    assert tabs.new_button.x() == tabs.bar.geometry().right() + 1, "beside the last tab"
    tabs.new_button.click()
    assert names(document) == ["Layout1", "Layout2"] == shown(tabs)[1:]
    assert space.front == document.layouts[1].id == tabs.front
    assert space.current.on_sheet
    # Of the paper of the options.
    assert document.layouts[1].paper_size == pytest.approx((297, 210))
    window.runner.execute("U")
    assert shown(tabs) == ["Model", "Layout1"] and space.front is None
    assert len(space.sheets) == 0, "its sheet goes with it"
    window.runner.execute("REDO")
    assert shown(tabs)[1:] == ["Layout1", "Layout2"]


def test_a_double_click_renames(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, tabs = window_with(qtbot, tmp_path, "B")
    lines = said(window)
    QTest.mouseDClick(tabs.bar, Qt.MouseButton.LeftButton, pos=middle(tabs, 0))
    assert tabs.field is None, "Model has its name"
    QTest.mouseDClick(tabs.bar, Qt.MouseButton.LeftButton, pos=middle(tabs, 2))
    field = tabs.field
    assert field is not None and field.text() == "B" == field.selectedText()
    field.clear()
    image = field.grab().toImage()
    middle_row = image.height() // 2
    pixels = {image.pixelColor(x, middle_row).alpha() for x in range(4, image.width() - 4)}
    assert pixels == {255}, "the tab behind does not show"
    qtbot.keyClicks(field, "Roof & walls")
    qtbot.keyClick(field, Qt.Key.Key_Return)
    assert names(document) == ["Layout1", "Roof & walls"] and tabs.field is None
    assert shown(tabs)[2] == "Roof && walls"
    # Esc leaves it, and so does a name that is taken.
    for typed, key in (("Other", Qt.Key.Key_Escape), ("LAYOUT1", Qt.Key.Key_Return)):
        tabs.name(document.layouts[1].id)
        assert tabs.field is not None
        tabs.field.setText(typed)
        qtbot.keyClick(tabs.field, key)
        assert names(document) == ["Layout1", "Roof & walls"] and tabs.field is None
    assert any("LAYOUT1" in line for line in lines)
    window.runner.execute("U")
    assert shown(tabs)[2] == "B"


def test_a_tab_is_dragged_among_the_layouts(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = window_with(qtbot, tmp_path, "B", "C")
    drag(tabs, 1, 3)
    assert names(document) == ["B", "C", "Layout1"] == shown(tabs)[1:]
    assert tabs.ids[1:] == [layout.id for layout in document.layouts]
    assert space.front == document.layouts[2].id == tabs.front, "the press chose it"
    # Before Model it goes after it, and Model is not dragged.
    drag(tabs, 3, 0)
    assert names(document) == ["Layout1", "B", "C"]
    assert shown(tabs) == ["Model", "Layout1", "B", "C"]
    drag(tabs, 0, 2)
    assert shown(tabs) == ["Model", "Layout1", "B", "C"] and tabs.ids[0] is None
    window.runner.execute("U")
    window.runner.execute("U")
    assert shown(tabs) == ["Model", "Layout1", "B", "C"]


def test_dropped_where_it_was_is_no_edit(qtbot: QtBot, tmp_path: Path) -> None:
    _, document, _, tabs = window_with(qtbot, tmp_path, "B")
    steps = document.undo_history
    drag(tabs, 1, 0)
    assert shown(tabs) == ["Model", "Layout1", "B"] and document.undo_history == steps


def test_the_menu_of_a_tab(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = window_with(qtbot, tmp_path, "B")
    menu = menu_of(window, tabs, 1)
    assert [text.replace("&", "") for text in menu] == [
        "New Layout",
        "Layout from Template…",
        "Rename",
        "Duplicate",
        "Delete",
        "Page Setup…",
        "Plot…",
        "Previous Tab",
    ]
    assert not menu["Previous Tab"].isEnabled(), "none yet"
    menu["Duplicate"].trigger()
    assert names(document) == ["Layout1", "Layout1 (2)", "B"]
    assert space.front == document.layouts[1].id
    menu = menu_of(window, tabs, 2)
    assert "Go to Model" in menu
    menu["Delete"].trigger()
    assert names(document) == ["Layout1", "B"] and space.front is None
    menu_of(window, tabs, 2)["Rename"].trigger()
    assert tabs.field is not None and tabs.field.text() == "B"
    tabs.name(None)
    # Of Model's, or beside the tabs: what makes one.
    assert len(menu_of(window, tabs, 0)) == 3 == len(menu_of(window, tabs, 9))


def test_the_last_one_is_not_deleted(qtbot: QtBot, tmp_path: Path) -> None:
    window, _, _, tabs = window_with(qtbot, tmp_path)
    assert not menu_of(window, tabs, 1)["Delete"].isEnabled()


def test_the_tab_before(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, tabs = window_with(qtbot, tmp_path, "B")
    first, second = (layout.id for layout in document.layouts)
    window.session.show_layout(document, first)
    window.session.show_layout(document, second)
    menu_of(window, tabs, 1)["Previous Tab"].trigger()
    assert space.front == first
    menu_of(window, tabs, 1)["Previous Tab"].trigger()
    assert space.front == second
    menu_of(window, tabs, 1)["Go to Model"].trigger()
    assert space.front is None
    window.session.edit(document, lambda d: d.delete_layout(second))
    assert not menu_of(window, tabs, 1)["Previous Tab"].isEnabled(), "it is gone"


def test_the_ribbon_and_the_menus_have_them(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = window_with(qtbot, tmp_path)
    window.session.show_layout(document, document.layouts[0].id)
    menu = [action for action in window._layouts_menu.actions()]
    commands = ("LAYOUTNEW", "LAYOUT T", "PAGESETUP", "ASPLOTTED", "STYLESMANAGER")
    assert menu == [window.command_actions[name] for name in commands]
    ribbon = window.workspaces.widgets("cad")
    assert ribbon is not None and ribbon.ribbon is not None
    group = next(g for g in ribbon.ribbon.groups if g.group.name == "layout_page")
    assert isinstance(group.buttons[0], QToolButton)
    window.command_actions["LAYOUTNEW"].trigger()
    assert names(document)[-1] == "Layout2"


# The sheet behind


def test_the_sheet_follows_its_page(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, space, _ = window_with(qtbot, tmp_path)
    layout = document.layouts[0].id
    window.session.show_layout(document, layout)
    ui: Any = window.ui
    seen = []

    def choose(show: Any) -> bool:
        for size in ((210.0, 297.0), (1189.0, 841.0)):
            show((size, A4[1]))
            view = space.current.view
            box = document.layouts[0].paper
            assert box is not None
            low, high = view.to_screen(*box.min), view.to_screen(*box.max)
            wide, tall = high[0] - low[0], low[1] - high[1]
            seen.append(round(wide / tall, 2))
            assert 0 <= low[0] < high[0] <= view.width and 0 <= high[1] < low[1] <= view.height
        return False

    ui.page_answer = choose
    space.current.zoom(3.0)
    before = space.current.view.frame()
    window.runner.execute("PAGESETUP")
    assert seen == [round(210 / 297, 2), round(1189 / 841, 2)], "whole, as it is chosen"
    assert document.layouts[0].paper_size == pytest.approx((420, 297))
    after = space.current.view.frame()
    assert after[1] == pytest.approx(before[1]) and after[2] == pytest.approx(before[2])


def test_the_palette_says_the_layout(qtbot: QtBot, tmp_path: Path) -> None:
    window, document, _, _ = window_with(qtbot, tmp_path)
    panel = window.properties_panel

    def rows() -> dict[str, str]:
        return dict(dict(panel.grid.sections()).get("Layout", []))

    panel.refresh()
    assert rows() == {}, "in the Model tab"
    window.session.show_layout(document, document.layouts[0].id)
    assert rows()["Name"] == "Layout1" and rows()["Viewports"] == "1"
    assert rows()["Paper"] == "A3, landscape, 420 x 297 mm"
    panel._edit_property("sheet.name", " Plan ")
    assert names(document) == ["Plan"] and rows()["Name"] == "Plan"
    panel._edit_property("sheet.name", "a/b")
    assert names(document) == ["Plan"]


# The window of the page


def page_dialog(qtbot: QtBot, folder: Path) -> tuple[PageDialog, list[GivenPaper]]:
    document = CadApplication().open_document(sheet_file(folder))
    told: list[GivenPaper] = []
    dialog = PageDialog(document.layouts[0], A4, told.append)
    qtbot.addWidget(dialog)
    return dialog, told


def ok(dialog: PageDialog) -> bool:
    return dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def test_the_page_is_shown_and_told_as_it_is_chosen(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, told = page_dialog(qtbot, tmp_path)
    checked = [button.text() for button in dialog.papers.buttons() if button.isChecked()]
    assert checked == ["A3"] and dialog.landscape.isChecked() and not told
    assert [field.value() for field in dialog.margins] == [5, 6, 7, 8]
    dialog.papers.buttons()[2].click()
    assert told[-1] == ((594.0, 420.0), (5.0, 6.0, 7.0, 8.0))
    dialog.portrait.click()
    assert told[-1][0] == (420.0, 594.0) and dialog.portrait.isChecked()
    dialog.portrait.click()
    assert len(told) == 2, "as it is already"
    dialog.others.setCurrentIndex(dialog.others.findData("ANSI B"))
    dialog.others.activated.emit(dialog.others.currentIndex())
    assert told[-1][0] == (279.4, 431.8), "it stays standing"
    assert not any(button.isChecked() for button in dialog.papers.buttons())
    dialog.sides[0].setValue(500.0)
    assert told[-1][0] == (500.0, 431.8) and dialog.landscape.isChecked()
    assert dialog.others.currentData() == "custom"
    dialog.margins[3].setValue(20.0)
    assert told[-1][1] == (5.0, 6.0, 7.0, 20.0)


def test_a_page_that_cannot_be_is_not_told(qtbot: QtBot, tmp_path: Path) -> None:
    dialog, told = page_dialog(qtbot, tmp_path)
    dialog.margins[0].setValue(413.0)
    assert not told and not ok(dialog) and dialog.problem.text()
    dialog.margins[0].setValue(10.0)
    assert len(told) == 1 and ok(dialog) and not dialog.problem.text()


# The window of a template


def picked(dialog: TemplateDialog) -> object:
    return dialog.chosen


def test_the_layouts_of_a_drawing_with_their_picture(qtbot: QtBot, tmp_path: Path) -> None:
    source = CadApplication().open_document(sheet_file(tmp_path))
    source.add_layout("B", *A4)
    asked: list[tuple[int, Callable[[Picture | None], None]]] = []
    dialog = TemplateDialog(source, lambda layout, show: asked.append((layout, show)))
    qtbot.addWidget(dialog)
    assert dialog.list.count() == 2
    assert dialog.list.item(0).text() == "Layout1\nA3, landscape, 420 x 297 mm"
    first, second = (each.id for each in source.layouts)

    def ink(row: int) -> int:
        return dialog.list.item(row).icon().pixmap(*PICTURE).toImage().pixelColor(9, 9).alpha()

    # Open before any picture, which come one after another.
    assert [layout for layout, _ in asked] == [first] and ink(0) == ink(1) == 0
    asked[0][1](layout_picture(source, first, A4, PICTURE))
    assert [layout for layout, _ in asked] == [first, second]
    assert ink(0) == 255 and ink(1) == 0
    asked[1][1](layout_picture(source, second, A4, PICTURE))
    assert ink(1) == 255 and len(asked) == 2
    assert dialog.chosen == [first] and dialog.create_button.isEnabled()
    dialog.list.item(1).setSelected(True)
    assert dialog.chosen == [first, second]
    dialog.list.clearSelection()
    assert not dialog.create_button.isEnabled()
    dialog.list.item(1).setSelected(True)
    assert not dialog.included_button.isHidden()
    dialog.other_button.click()
    assert picked(dialog) == "another" and dialog.result() == QDialog.DialogCode.Accepted
    dialog.included_button.click()
    assert picked(dialog) == "included"


def test_our_sheets_say_no_file(qtbot: QtBot) -> None:
    source = CadApplication().open_document(sheet_template("en"))
    asked: list[tuple[int, Callable[[Picture | None], None]]] = []
    dialog = TemplateDialog(source, lambda layout, show: asked.append((layout, show)))
    qtbot.addWidget(dialog)
    assert dialog.windowTitle() == "Layout from Template"
    assert dialog.included_button.isHidden(), "these are they"
    # One that cannot be drawn does not stop the others; closed, none is asked.
    asked[0][1](None)
    assert len(asked) == 2
    dialog.reject()
    asked[1][1](None)
    assert len(asked) == 2
