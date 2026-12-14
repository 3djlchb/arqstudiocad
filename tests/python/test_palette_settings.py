"""Palette Settings (PALETTES; maintainer, 2026-12-14, approved on the
canvas): the View tab's one Palettes button and its dialog. Each palette
has a box that opens or closes it, a mode (a tab, stacked, floating; the
command line at the bottom or floating) and a place in one order, set by
dragging its row; a stacked palette's title folds it to its title bar."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QDockWidget
from pytestqt.qtbot import QtBot
from test_auto_hide import make_window
from test_commands import FakeUi, harness
from ui_fakes import QuietUi

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.auto_hide import PanelTitleBar
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.palette_layout import (
    BOTTOM,
    FLOAT,
    STACK,
    TAB,
    merged,
    tab_order,
)
from arqstudiocad.ui.palettes_dialog import PaletteSettingsDialog
from arqstudiocad.ui.ribbon import RibbonGroupWidget


def dialog_of(window: MainWindow) -> PaletteSettingsDialog:
    assert window.show_palettes()
    dialog = window.palettes_dialog
    assert dialog is not None
    return dialog


def checked(dialog: PaletteSettingsDialog) -> list[str]:
    return [
        name for name, item in dialog.items.items() if item.checkState(0) == Qt.CheckState.Checked
    ]


def tabs(window: MainWindow) -> list[str]:
    names = {dock: name for name, dock in window.palette_docks().items()}
    return [names[d] for d in tab_order(window, window.panels.values())]


def bar(dock: QDockWidget) -> PanelTitleBar:
    title = dock.titleBarWidget()
    assert isinstance(title, PanelTitleBar)
    return title


# The ribbon


def test_the_view_tab_has_viewports_and_one_palettes_button(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    groups = {g.group.name: g for g in window.findChildren(RibbonGroupWidget)}
    assert groups["viewports"].title.text() == "Viewports"
    (button,) = groups["palettes"].buttons
    action = window.command_actions["PALETTES"]
    assert button.defaultAction() is action and not action.icon().isNull()
    # Layers, Properties and History open at first, and the command line.
    assert action.isChecked() and action.text() == "Active Palettes (4)"
    window.blocks_panel.show()
    assert action.text() == "Active Palettes (5)"
    for dock in window.palette_docks().values():
        dock.close()
    assert not action.isChecked() and action.text() == "Active Palettes (0)"
    set_language("es")
    try:
        window.retranslate()
        assert groups["viewports"].title.text() == "Ventanas gráficas"
        assert action.text() == "Paletas activas (0)"
    finally:
        set_language("en")
        window.retranslate()


def test_the_button_opens_the_dialog_even_when_pressed(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    action = window.command_actions["PALETTES"]
    assert action.isChecked()
    action.trigger()  # pressed: clicking it would unpress it
    assert isinstance(window.ui, QuietUi) and window.ui.palettes_shown == 1
    assert action.isChecked(), "pressed as the palettes are"
    dialog = dialog_of(window)
    assert dialog.isVisible() and not dialog.isModal()


def test_palettes_asks_the_ui_or_says_it_cannot() -> None:
    ui = FakeUi()
    h = harness(ui)
    h.run("PALETTES")
    assert ui.asked == ["palettes"]
    h = harness()
    h.run("PALETTES")
    assert h.of(CommandCancelled) == [
        CommandCancelled("PALETTES", "Palette Settings is not available here.")
    ]


# The list


def test_it_lists_every_palette_with_its_state_and_modes(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    assert dialog.windowTitle() == "Palette Settings"
    assert dialog.order() == [
        "layers",
        "properties",
        "blocks",
        "budget",
        "history",
        "command_line",
    ]
    assert checked(dialog) == ["layers", "properties", "history", "command_line"]
    assert all(not dialog.items[n].icon(0).isNull() for n in dialog.order()), "each its icon"
    assert list(dialog.mode_buttons["layers"]) == [TAB, STACK, FLOAT]
    assert list(dialog.mode_buttons["command_line"]) == [BOTTOM, FLOAT]
    pressed = {
        n: [m for m, b in bs.items() if b.isChecked()] for n, bs in dialog.mode_buttons.items()
    }
    assert pressed == {
        "layers": [TAB],
        "properties": [TAB],
        "blocks": [TAB],
        "budget": [TAB],
        "history": [STACK],
        "command_line": [BOTTOM],
    }
    set_language("es")
    try:
        dialog.retranslate()
        assert dialog.windowTitle() == "Configuración de paletas"
        texts = [b.text() for b in dialog.mode_buttons["layers"].values()]
        assert texts == ["Pestaña", "Apilada", "Flotante"]
        assert dialog.mode_buttons["command_line"][BOTTOM].text() == "Abajo"
    finally:
        set_language("en")


def test_marking_opens_in_front_and_unmarking_passes_the_front(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    item = dialog.items["blocks"]
    item.setCheckState(0, Qt.CheckState.Checked)
    assert not window.blocks_panel.isHidden() and dialog.front == "blocks"
    assert tabs(window)[0] == "layers" and "In front" in item.text(0)
    assert window.blocks_panel.visibleRegion().isEmpty() is False, "raised among its tabs"
    item.setCheckState(0, Qt.CheckState.Unchecked)
    assert window.blocks_panel.isHidden()
    assert dialog.front == "layers", "the first open one takes the front"
    assert "In front" in dialog.items["layers"].text(0)
    assert "In front" not in item.text(0)


def test_a_double_click_brings_a_closed_palette_to_the_front(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.list.itemDoubleClicked.emit(dialog.items["budget"], 0)
    assert not window.budget_panel.isHidden() and dialog.front == "budget"
    assert dialog.items["budget"].checkState(0) == Qt.CheckState.Checked


def test_all_on_and_all_off(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.all_off.click()
    assert checked(dialog) == [] and dialog.front is None
    assert all(d.isHidden() for d in window.palette_docks().values())
    dialog.all_on.click()
    assert checked(dialog) == dialog.order()
    assert dialog.front == "layers"


def test_it_follows_palettes_closed_elsewhere(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    window.properties_panel.close()
    assert "properties" not in checked(dialog)
    window.command_window.close()
    assert "command_line" not in checked(dialog)


# The modes


def test_a_mode_puts_the_palette_there(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    history = window.history_panel
    dialog.set_mode("history", TAB)
    assert window.tabifiedDockWidgets(history) and window.palette_mode(history) == TAB
    assert dialog.mode_buttons["history"][TAB].isChecked()
    dialog.set_mode("layers", FLOAT)
    assert window.layers_panel.isFloating() and window.palette_mode(window.layers_panel) == FLOAT
    dialog.set_mode("layers", STACK)
    assert not window.layers_panel.isFloating() and not window.tabifiedDockWidgets(
        window.layers_panel
    )
    assert window.palette_mode(window.layers_panel) == STACK
    dialog.set_mode("command_line", FLOAT)
    assert window.command_window.isFloating()
    dialog.set_mode("command_line", BOTTOM)
    assert not window.command_window.isFloating()
    assert window.dockWidgetArea(window.command_window) == Qt.DockWidgetArea.BottomDockWidgetArea
    assert not window.blocks_panel.isVisible(), "a closed palette stays closed"


def test_an_unpinned_palette_is_pinned_to_take_its_mode(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    window.auto_hide.unpin(window.history_panel)
    dialog.set_mode("history", TAB)
    assert window.auto_hide.is_pinned(window.history_panel)
    assert window.palette_mode(window.history_panel) == TAB


# Folding a stacked palette


def test_a_stacked_palette_folds_to_its_title_and_stays_open(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    history, layers = window.history_panel, window.layers_panel
    assert not bar(history).fold.isHidden(), "stacked at first: the arrow"
    assert bar(layers).fold.isHidden(), "among tabs: none"
    assert bar(history).fold.toolTip() == "Collapse"
    bar(history).fold.click()
    contents = history.widget()
    assert contents is not None and contents.isHidden()
    assert history.maximumHeight() <= bar(history).sizeHint().height() + 2
    assert bar(history).fold.toolTip() == "Expand"
    assert window.palette_open(history), "folded, still open"
    dialog = dialog_of(window)
    assert "history" in checked(dialog)
    bar(history).fold.click()
    assert not contents.isHidden() and history.maximumHeight() > 1000
    bar(history).fold.click()
    dialog.set_mode("history", TAB)
    assert not contents.isHidden(), "a tab opens again"
    assert bar(history).fold.isHidden()
    dialog.set_mode("layers", STACK)
    assert not bar(layers).fold.isHidden(), "stacked: the arrow"


# The order


def test_dragging_a_row_orders_the_tabs_and_the_stacked_palettes(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    window.blocks_panel.show()
    assert tabs(window) == ["layers", "properties", "blocks"]
    dialog.move_palette("blocks", 0)
    assert dialog.order()[:3] == ["blocks", "layers", "properties"]
    assert tabs(window) == ["blocks", "layers", "properties"], "the tabs left to right"
    # Dropped by the mouse: the rows as Qt left them, then the window.
    item = dialog.list.takeTopLevelItem(dialog.order().index("properties"))
    assert item is not None
    dialog.list.insertTopLevelItem(0, item)
    dialog._dropped()
    assert tabs(window) == ["properties", "blocks", "layers"]
    assert dialog.list.itemWidget(dialog.items["properties"], 1) is not None, "its modes again"
    dialog.set_mode("properties", STACK)
    dialog.move_palette("history", 0)
    qtbot.waitUntil(lambda: window.history_panel.y() != window.properties_panel.y())
    assert window.history_panel.y() < window.properties_panel.y(), "stacked top to bottom"
    dialog.move_palette("history", 5)
    qtbot.waitUntil(lambda: window.history_panel.y() > window.properties_panel.y())


def test_the_window_order_wins_within_its_group() -> None:
    order = ["a", "b", "c", "d"]
    assert merged(order, ["c", "a"]) == ["c", "b", "a", "d"]
    assert merged(order, []) == order


def test_modes_and_order_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    dialog = dialog_of(window)
    dialog.set_mode("history", TAB)
    dialog.move_palette("history", 0)
    again = make_window(qtbot, settings)
    assert again.palette_order()[0] == "history"
    assert again._palette_modes["history"] == TAB


@pytest.mark.parametrize("name", ["history", "command_line"])
def test_the_palettes_without_a_command_have_their_own_icon(qtbot: QtBot, name: str) -> None:
    window = make_window(qtbot)
    (palette,) = [p for p in window.palettes() if p.name == name]
    assert not palette.icon().isNull()
