"""A layout as plotted in the window (ADR 0074 D4): the button, the sheet and
Properties."""

from pathlib import Path
from typing import Any

from PySide6.QtGui import QColor
from pytestqt.qtbot import QtBot
from test_layouts_window import make_window
from ui_fakes import QuietUi

from arqstudiocad.core import CadColor, CadDocument, CadPlotStyles
from arqstudiocad.plot_styles import PlotStyleLibrary
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.property_grid import Property
from arqstudiocad.ui.viewport import Viewport
from arqstudiocad.ui.viewport_properties import sheet_section

#: What the Layout tab has to plot.
GROUP = ("PLOT", "PREVIEW", "ASPLOTTED", "STYLESMANAGER")


def with_red_line(qtbot: QtBot) -> tuple[MainWindow, CadDocument, int, Viewport]:
    """A window on a layout with a red line drawn on it."""
    window = make_window(qtbot)
    document = window.session.new_document()
    layout, changes = document.add_layout("A-01", (297.0, 210.0), (5.0,) * 4)
    window.session.report(document, changes)
    window.session.show_layout(document, layout)
    line, _ = document.add_line((20, 100), (280, 100))
    window.session.edit(document, lambda d: d.set_entity_color([line], CadColor.from_index(1)))
    pane = window.viewports[document.id]
    pane.zoom_extents()
    return window, document, layout, pane


def red(pane: Viewport) -> bool:
    """Whether anything red is seen on the sheet."""
    image = pane.grab().toImage()
    middle = image.width() // 2
    for y in range(image.height()):
        color = QColor(image.pixel(middle, y))
        if color.red() - color.green() > 60 and color.red() - color.blue() > 60:
            return True
    return False


def row(window: MainWindow, document: CadDocument) -> Property:
    section = sheet_section(document, window.properties_panel.plot_styles)
    return next(
        each
        for each in section.rows
        if isinstance(each, Property) and each.key == "sheet.plot_styles"
    )


def test_the_button_shows_the_sheet_as_plotted(qtbot: QtBot) -> None:
    window, document, layout, pane = with_red_line(qtbot)
    button = window.command_actions["ASPLOTTED"]
    window.session.edit(document, lambda d: d.set_plot_styles([layout], "monochrome.ctb"))
    assert red(pane) and button.isCheckable() and not button.isChecked()
    button.trigger()
    assert button.isChecked() and not red(pane)
    # What is drawn meanwhile is seen so too.
    line, _ = document.add_line((20, 60), (280, 60))
    window.session.edit(document, lambda d: d.set_entity_color([line], CadColor.from_index(1)))
    assert not red(pane)
    window.session.show_layout(document, None)
    assert not button.isChecked(), "the model is not"
    window.session.show_layout(document, layout)
    assert button.isChecked() and not red(pane)
    window.session.report(document, document.undo())
    window.session.report(document, document.undo())
    window.session.report(document, document.undo())
    assert not button.isChecked() and red(pane)
    button.trigger()
    assert button.isChecked()
    button.trigger()
    assert not button.isChecked() and red(pane)


def test_the_button_is_in_the_layout_tab(qtbot: QtBot) -> None:
    window, _, _, _ = with_red_line(qtbot)
    ribbon = window.workspaces.widgets("cad")
    assert ribbon is not None and ribbon.ribbon is not None
    group = next(g for g in ribbon.ribbon.groups if g.group.name == "layout_plotting")
    actions = [button.defaultAction() for button in group.buttons]
    assert actions == [window.command_actions[n] for n in GROUP]
    assert all(not action.icon().isNull() for action in actions)


def test_properties_choose_the_table(qtbot: QtBot) -> None:
    window, document, layout, pane = with_red_line(qtbot)
    window.runner.execute("ASPLOTTED")
    assert row(window, document).value == "None" and red(pane)
    choices = [choice.value for choice in row(window, document).choices]
    assert choices[:3] == ["", "monochrome.ctb", "grayscale.ctb"]
    window.properties_panel.grid.property_edited.emit("sheet.plot_styles", "monochrome.ctb")
    assert row(window, document).value == "monochrome.ctb" and not red(pane)
    for name, said in (
        ("MONOCHROME.CTB", "monochrome.ctb"),
        ("acad.ctb", "acad.ctb"),
        ("gone.ctb", "gone.ctb (not found)"),
        ("old.stb", "old.stb (not used yet)"),
    ):
        window.session.report(document, document.set_plot_styles([layout], name))
        assert row(window, document).value == said


def test_a_table_brought_in_is_seen_at_once(qtbot: QtBot, tmp_path: Path) -> None:
    window = MainWindow(ui=QuietUi(), plot_styles_folder=tmp_path / "mine")
    qtbot.addWidget(window)
    assert window.runner.context.plot_styles.folder == tmp_path / "mine"
    window, document, layout, pane = with_red_line(qtbot)
    library = PlotStyleLibrary(tmp_path / "mine")
    window.runner.context.plot_styles.folder = library.folder
    window.session.edit(document, lambda d: d.set_plot_styles([layout], "office.ctb"))
    window.runner.execute("ASPLOTTED")
    assert red(pane), "it is not there"
    path = tmp_path / "Office.ctb"
    path.write_bytes(CadPlotStyles.monochrome().file())
    ui: Any = window.ui
    ui.choose_plot_style_files = lambda: [path]
    window.runner.execute("-STYLESMANAGER")
    window.runner.execute("B")
    assert not red(pane)
    assert row(window, document).value == "Office.ctb"
